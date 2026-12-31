"""Offline tests for tools/ground_vehicles.py. Every record here is invented. No network.
Run as a plain script: python tests/test_ground_vehicles.py"""
import io
import json
import os
import sys
import tempfile
from contextlib import redirect_stdout
from datetime import date, datetime, timedelta, timezone

import brotli

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import ground_vehicles as G  # noqa: E402

T = datetime(2026, 1, 5, 8, 0, tzinfo=timezone.utc)
HAIFA, TIBERIAS, TEL_AVIV = (32.80, 35.00), (32.79, 35.53), (32.07, 34.79)
STOPS_TXT = "\ufeffstop_id,stop_code,stop_name,stop_lat,stop_lon\n1,101,\"A, street\",32.80,35.00\n2,102,B,32.79,35.53\n3,103,C,32.07,34.79\n4,104,Elsewhere,0,0\n"
STOPS = G.parse_stops(STOPS_TXT)
AMMAN = (31.717, 35.999)


def bus(n, at, stop, age=30, op="3", plate=None):
    p = {"Latitude": str(at[0]), "Longitude": str(at[1])} if at else {}
    local = (T - timedelta(seconds=age)).astimezone(timezone(timedelta(hours=2)))
    return {"RecordedAtTime": local.isoformat(),
            "MonitoredVehicleJourney": {"LineRef": "LINE-SECRET", "OperatorRef": f"OP-SECRET-{op}",
                                        "FramedVehicleJourneyRef": {"DatedVehicleJourneyRef": "TRIP-SECRET"},
                                        "VehicleLocation": p, "Velocity": "0", "VehicleRef": plate or f"PLATE-SECRET-{n}",
                                        "MonitoredCall": {"StopPointRef": stop}}}


def doc(buses, t=T):
    return {"Siri": {"ServiceDelivery": {"ResponseTimestamp": t.isoformat(),
                                         "StopMonitoringDelivery": [{"MonitoredStopVisit": buses}]}}}


def true_buses(n, start=0, **k):
    return [bus(start + i, HAIFA, "101", **k) for i in range(n)]


def test_stops():
    assert set(STOPS) == {"101", "102", "103"}


def test_quiet_hour():
    s = G.reduce_file(doc(true_buses(30)), STOPS, T.timestamp())
    assert s["state"] == "not_seen" and s["buses"] == 30 and s["false_points"] == []
    assert s["cells"] == [[STOPS["101"], 30, 0, 0, "not_seen"]]


def test_spoofed_hour():
    false = [bus(100 + i, (AMMAN[0] + i / 1000, AMMAN[1]), "102", op=str(i % 2)) for i in range(8)]
    old = [bus(200 + i, AMMAN, "102", age=1200, op="1") for i in range(4)]
    s = G.reduce_file(doc(true_buses(30) + false + old + [bus(300 + i, TIBERIAS, "102") for i in range(10)]), STOPS)
    p, = s["false_points"]
    assert s["state"] == "spoofed" and p["place"].endswith("Amman") and p["live"]
    assert (p["buses"], p["live_buses"], p["operators"]) == (12, 8, 2)
    cells = {c[0]: c[1:] for c in s["cells"]}
    assert cells[STOPS["102"]] == [22, 12, 8, "spoofed"] and cells[STOPS["101"]] == [30, 0, 0, "not_seen"]


def test_too_few_or_one_operator_is_not_a_false_point():
    for k, ops in ((4, 2), (9, 1)):
        false = [bus(100 + i, AMMAN, "102", op=str(i % ops)) for i in range(k)]
        s = G.reduce_file(doc(true_buses(30) + false), STOPS)
        assert s["state"] == "not_seen" and s["false_points"] == [], (k, ops)


def test_old_reports_alone_are_not_spoofing_now():
    false = [bus(100 + i, AMMAN, "102", age=900, op=str(i % 2)) for i in range(9)]
    s = G.reduce_file(doc(true_buses(30) + false), STOPS)
    assert s["state"] == "not_seen" and s["false_points"][0]["live"] is False and s["false_points"][0]["live_buses"] == 0


def test_a_point_nobody_listed():
    false = [bus(100 + i, (33.9, 34.2), "101", op=str(i % 2)) for i in range(6)]
    s = G.reduce_file(doc(true_buses(30) + false), STOPS)
    assert s["state"] == "spoofed" and s["false_points"][0]["place"] is None
    assert (s["false_points"][0]["lat"], s["false_points"][0]["lon"]) == (33.9, 34.2)


def test_newest_report_counts_once_and_future_reports_are_dropped():
    two = [bus(0, AMMAN, "102", age=200, plate="X"), bus(0, HAIFA, "101", age=10, plate="X")]
    future = [bus(100 + i, AMMAN, "102", age=-300, op=str(i % 2)) for i in range(9)]
    s = G.reduce_file(doc(true_buses(30) + two + future), STOPS)
    assert s["buses"] == 31 and s["false_points"] == []


def test_unknown_position():
    s = G.reduce_file(doc(true_buses(30) + [bus(100 + i, (-1, -1), "102", op=str(i % 2)) for i in range(9)]
                          + [bus(200, None, "102")]), STOPS)
    assert s["buses"] == 40 and s["false_points"] == [] and s["state"] == "not_seen"


def test_no_data():
    assert G.reduce_file(doc(true_buses(19)), STOPS)["reason"] == "too_few_buses"
    assert G.reduce_file(doc([]), STOPS)["reason"] == "too_few_buses"
    late = G.reduce_file(doc(true_buses(15) + true_buses(16, 100, age=400)), STOPS)
    assert (late["state"], late["reason"], late["cells"]) == ("no_data", "feed_late", [])
    assert G.reduce_file(doc(true_buses(30)), STOPS, T.timestamp() + 3600)["reason"] == "old_file"


class Fake:
    """Answers for a day: a file for each hour in `files`, 404 for the rest."""
    bytes = requests = 0

    def __init__(self, files):
        self.files = files

    def get(self, path, method="GET", **h):
        b = self.files.get(path)
        return (404, b"", {}) if b is None else (200, b, {})


def make(files):
    return G.make_day(T.date(), Fake({f"/stride-siri-requester/2026/01/05/{k}.br": v for k, v in files.items()}), STOPS,
                      "2026-01-15")


def packed(buses, hour=8):
    t = T.replace(hour=hour)
    d = doc(buses, t)
    for b in d["Siri"]["ServiceDelivery"]["StopMonitoringDelivery"][0]["MonitoredStopVisit"]:
        b["RecordedAtTime"] = (t - timedelta(seconds=30)).isoformat()
    return brotli.compress(json.dumps(d).encode())


def test_day_has_every_hour_and_no_vehicle_number():
    false = [bus(100 + i, AMMAN, "102", op=str(i % 2)) for i in range(25)]
    broken = brotli.compress(b'{"VehicleRef": "PLATE-SECRET-9"')
    said = io.StringIO()
    with redirect_stdout(said):
        d = make({"08/00": packed(true_buses(30) + false), "09/00": packed(true_buses(30), 9), "10/00": broken,
                  "11/00": b"PLATE-SECRET-10 is not brotli"})
    text = json.dumps(d, ensure_ascii=False)
    assert "SECRET" not in text + said.getvalue(), "a vehicle, line, trip or operator number reached the output"
    st = {h["hour"][11:13]: (h["state"], h["reason"]) for h in d["hours"]}
    assert len(st) == 24 and st["08"] == ("spoofed", None) and st["09"] == ("not_seen", None)
    assert st["10"] == st["11"] == ("no_data", "unreadable") and st["12"] == ("no_data", "no_file")
    assert (d["hours_spoofed"], d["hours_not_seen"], d["hours_no_data"]) == (1, 1, 22)
    assert d["credit"] == G.CREDIT and "Hasadna" in d["credit"]
    # only these keys may appear, so a new field has to be looked at here first
    assert set(d["hours"][8]) == {"hour", "state", "reason", "samples", "samples_with_data", "samples_spoofed", "buses",
                                  "false_points", "cells"}
    assert set(d["hours"][8]["false_points"][0]) == {"place", "lat", "lon", "buses", "live_buses", "operators", "live"}


def test_hour_takes_the_sample_with_the_false_point():
    quiet = G.reduce_file(doc(true_buses(60)), STOPS)
    hit = G.reduce_file(doc(true_buses(30) + [bus(100 + i, AMMAN, "102", op=str(i % 2)) for i in range(6)]), STOPS)
    h = G.hour_record("x", [quiet, hit, G.no_data("no_file")])
    assert (h["state"], h["samples"], h["samples_with_data"], h["samples_spoofed"], h["buses"]) == ("spoofed", 3, 2, 1, 36)


def test_month_zip_and_hour_table():
    d = make({"08/00": packed(true_buses(30) + [bus(100 + i, AMMAN, "102", op=str(i % 2)) for i in range(6)])})
    with tempfile.TemporaryDirectory() as out:
        G.write(G.day_path(out, "2026-01-05"), json.dumps(d))
        _, n = G.make_month("2026-01", out)
        p, rows = G.make_hours(out)
        assert n == 1 and len(rows) == 24
        assert rows[8] == ["2026-01-05T08:00Z", "spoofed", "", 36, 6, 6, 0, 0, 0, 0, 0, 0, 0]
        assert rows[9][:5] == ["2026-01-05T09:00Z", "no_data", "no_file", "", ""]
        assert len(open(p, encoding="utf-8").read().splitlines()) == 25


def test_only_ended_days():
    now = datetime.now(timezone.utc).date()
    assert all(d < now for d in G.month_days(now.strftime("%Y-%m")))
    assert len(G.month_days("2024-02")) == 29 and G.month_days("2024-02")[0] == date(2024, 2, 1)


def test_ten_failures_stop_the_run():
    r = G.Reader(pause=0)
    calls = []

    def fail(*a):
        calls.append(a)
        raise OSError("down")
    r.once, sleep, G.time.sleep = fail, G.time.sleep, lambda s: None
    try:
        for _ in range(3):
            assert r.get("/x")[0] == 0
        try:
            r.get("/x")
            raise AssertionError("did not stop")
        except G.Stopped:
            pass
    finally:
        G.time.sleep = sleep
    assert len(calls) == 10


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
            print("ok", name)
