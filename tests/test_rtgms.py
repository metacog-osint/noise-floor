"""Offline tests for tools/rtgms.py. Every station answer here is invented. No network.
Run as a plain script: python tests/test_rtgms.py"""
import json
import os
import sys
import tempfile
from datetime import date, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import rtgms as R  # noqa: E402

# Ten invented stations: two close together in the north, the rest spread to the south.
SITES = [{"site": "NRTH", "city": "North", "lat": 54.3, "lon": 19.8, "alarm_pairs": [["L1 ", 0], ["E6 ", 1]],
          "status_low": 1, "status_high": 0},
         {"site": "NEAR", "city": "Near", "lat": 54.2, "lon": 20.8, "status_low": 0, "status_high": 0}]
SITES += [{"site": f"S{i:03d}", "city": f"South {i}", "lat": 50.0 + i * 0.1, "lon": 16.0 + i, "status_low": 0,
           "status_high": 0} for i in range(8)]
DAY = date(2026, 3, 10)


def grid(level_at=None, missing=()):
    """An alarm answer: `level_at` is {minute of day: {band: level}}, `missing` the minutes with no data."""
    level_at = level_at or {}
    z = [[0] * 60 for _ in range(24)]
    cells = {}
    for m in range(1440):
        if m in missing:
            z[m // 60][m % 60] = None
            continue
        bands = {b: 0 for b in R.BANDS}
        bands.update(level_at.get(m, {}))
        z[m // 60][m % 60] = max(bands.values())
        cells[f"{m // 60}:{m % 60}"] = bands
    return {"z": z, "signalsByCell": cells}


class Service:
    """Stands in for the service: answers from a table and records every address asked for."""

    def __init__(self, alarms=None, fail=()):
        self.alarms, self.fail, self.asked = alarms or {}, set(fail), []

    def __call__(self, url):
        self.asked.append(url)
        path, _, q = url[len(R.BASE):].partition("?")
        p = dict(kv.split("=") for kv in q.split("&")) if q else {}
        if any(f in url for f in self.fail):
            raise OSError("down")
        if path == "/api/stations/map":
            return json.dumps(SITES)
        if path == "/api/low/sites":
            return json.dumps(["NRTH", "NEAR"])
        if path == "/api/high/sites":
            return json.dumps(["NRTH"])
        if path == "/api/low/anritsu":
            return json.dumps(self.alarms.get((p["site"], p["date"]), grid()))
        if path.startswith("/api/medium/"):
            d = [f"{p['year']}-01-0{i}" for i in (1, 2, 3)]
            if path.endswith("cycle-slips"):
                return json.dumps({"dates": d, "gps": [5.0, None, 7.0], "gal": [1.0, 1.0, 1.0], "last_date": d[-1]})
            return json.dumps({"dates": d, "values": [100.0, None, 91.5], "threshold": 100.0, "last_date": d[-1]})
        if path.startswith("/api/high/"):
            return json.dumps({"t": ["2026-03-10T00:00:00+01:00"], "gps": [12.0]})
        raise OSError("unknown")


def reader(svc):
    return R.Reader(fetch=svc, sleep=lambda s: None, log=lambda m: None)


def test_local_time():
    assert R.offset_hours(date(2026, 1, 27)) == 1 and R.offset_hours(date(2026, 7, 1)) == 2
    assert R.offset_hours(date(2026, 3, 28)) == 1 and R.offset_hours(date(2026, 3, 29)) == 2
    assert R.offset_hours(date(2026, 10, 24)) == 2 and R.offset_hours(date(2026, 10, 25)) == 1
    assert R.clock_change(date(2026, 3, 29)) and R.clock_change(date(2025, 10, 26)) and not R.clock_change(DAY)


def test_runs_lose_nothing():
    lv = [0] * 1440
    lv[0:14] = [None] * 14
    lv[100:103] = [1, 2, 2]
    lv[1439] = 2
    rs = R.runs(lv)
    assert rs == [[0, 13, -1], [100, 100, 1], [101, 102, 2], [1439, 1439, 2]] and R.unrun(rs) == lv
    assert R.runs([0] * 1440) == [] and R.unrun([]) == [0] * 1440


def test_reduce_alarms():
    a = grid({m: {"L1": 2} for m in range(600, 612)} | {700: {"E6": 1}}, missing=range(0, 30))
    r = R.reduce_alarms(a, DAY)
    assert r["date"] == "2026-03-10" and r["utc_offset_h"] == 1 and not r["clock_change"]
    assert r["bands"]["L1"] == [[0, 29, -1], [600, 611, 2]] and r["bands"]["E6"] == [[0, 29, -1], [700, 700, 1]]
    assert R.alarm_minutes(r) == (1410, 1, 12)
    try:
        R.reduce_alarms({"z": [[0] * 60] * 23}, DAY)
        raise AssertionError("a short table must be refused")
    except ValueError:
        pass


def test_stations_and_status():
    with tempfile.TemporaryDirectory() as d:
        t = R.read_stations(reader(Service()), d)
        st = {s["site"]: s for s in R.stations(d)}
        assert len(st) == 10 and st["NRTH"]["spectrum"] and st["NRTH"]["receiver_detail"] and not st["S000"]["spectrum"]
        assert st["NRTH"]["cell"] == R.h3.latlng_to_cell(54.3, 19.8, 4) and t["credit"] == R.CREDIT
        status = R.load(os.path.join(d, "status", os.listdir(os.path.join(d, "status"))[0]))["status"]
        assert status[0] == {"site": "NRTH", "low": 1, "high": 0, "bands": {"L1": 0, "E6": 1}}


def test_daily_keeps_answers_and_empty_values():
    with tempfile.TemporaryDirectory() as d:
        svc = Service()
        assert R.read_daily(reader(svc), d, ["NRTH"], [2026]) == 4
        assert all("mode=year" in u and "year=2026" in u for u in svc.asked)
        t = R.daily_table(d)["NRTH"]
        assert t["2026-01-01"] == {"obs-ratio": 100.0, "missing-epochs": 100.0, "multipath": 100.0,
                                   "cycle-slips.gps": 5.0, "cycle-slips.gal": 1.0}
        assert "obs-ratio" not in t["2026-01-02"] and t["2026-01-02"] == {"cycle-slips.gal": 1.0}, "empty stays empty"
        raw = R.load(os.path.join(d, "raw", "medium", "NRTH.obs-ratio.2026.json"))["answer"]
        assert raw["values"] == [100.0, None, 91.5], "the answer is kept as received"


def test_alarms_are_asked_for_once():
    with tempfile.TemporaryDirectory() as d:
        svc = Service({("NRTH", "2026-03-10"): grid({m: {"L2": 2} for m in range(60)})})
        today = date(2026, 3, 20)
        assert R.read_alarms(reader(svc), d, ["NRTH"], date(2026, 3, 9), date(2026, 3, 11), today) == 3
        assert R.alarm_minutes(R.alarm_days(d, "NRTH")["2026-03-10"]) == (1440, 0, 60)
        n = len(svc.asked)
        assert R.read_alarms(reader(svc), d, ["NRTH"], date(2026, 3, 9), date(2026, 3, 11), today) == 0
        assert len(svc.asked) == n, "a stored station-day is not asked for again"
        assert R.read_alarms(reader(svc), d, ["NRTH"], date(2026, 3, 9), date(2026, 3, 25), date(2026, 3, 12)) == 3
        assert len(svc.asked) == n + 3, "the last three days are read again, and no day after today is asked for"


def test_failures_are_missing_and_a_long_run_stops():
    with tempfile.TemporaryDirectory() as d:
        svc = Service(fail=["date=2026-03-10"])
        rd = reader(svc)
        assert R.read_alarms(rd, d, ["NRTH"], date(2026, 3, 9), date(2026, 3, 11), date(2026, 4, 1)) == 2
        assert "2026-03-10" not in R.alarm_days(d, "NRTH") and rd.failed == 1, "a failed day is absent, never quiet"
        rd = reader(Service(fail=["anritsu"]))
        try:
            R.read_alarms(rd, d, ["NEAR"], date(2026, 1, 1), date(2026, 3, 1), date(2026, 4, 1))
            raise AssertionError("twenty failures in a row must stop the run")
        except R.Stop:
            assert rd.failed == R.STOP_AFTER


def table(drop=None):
    """28 quiet days then one day; `drop` is {site: value on the last day}."""
    drop = drop or {}
    days = [(DAY - timedelta(days=i)).isoformat() for i in range(28, -1, -1)]
    return {s["site"]: {d: {"obs-ratio": drop.get(s["site"], 99.8) if d == days[-1] else 99.8} for d in days}
            for s in SITES}


def recs(tbl, alarms):
    sts = R.station_table(SITES, ["NRTH", "NEAR"], [])
    return {(r["station"], r["measure"]): r for r in R.records(sts, tbl, alarms) if r["time"] == DAY.isoformat()}


def stored(level_at=None, missing=()):
    return {DAY.isoformat(): R.reduce_alarms(grid(level_at, missing), DAY)}


def test_rule():
    loud = {m: {"L1": 2} for m in range(300, 340)}
    out = recs(table({"NRTH": 80.0}), {"NRTH": stored(loud), "NEAR": stored({5: {"L1": 2}})})
    a = out[("NRTH", "minutes_at_disturbance_level")]
    assert (a["state"], a["reason"], a["value"], a["normal"], a["devices"]) == ("degraded", "alone", 40, 0, 1)
    b = out[("NRTH", "observed_of_expected_pct")]
    assert (b["state"], b["value"], b["normal"]) == ("degraded", 80.0, 99.8)
    assert out[("NEAR", "minutes_at_disturbance_level")]["state"] == "normal", "9 minutes or fewer is not a flag"
    assert out[("S003", "observed_of_expected_pct")]["state"] == "normal"
    assert set(a) == {"source", "cell", "place", "station", "time", "measure", "value", "normal", "devices", "state",
                      "reason", "rule", "licence"}
    assert a["source"] == "ground:rtgms" and a["place"] == "North, Poland" and a["rule"] == "0.1"

    out = recs(table({"NEAR": 90.0}), {"NRTH": stored(loud)})
    assert out[("NRTH", "minutes_at_disturbance_level")]["reason"] == "neighbour_agrees"
    assert out[("NEAR", "observed_of_expected_pct")]["reason"] == "neighbour_agrees"


def test_a_drop_across_the_country_is_not_local():
    drop = {s["site"]: 60.0 for s in SITES[:6]}
    out = recs(table(drop), {"NRTH": stored()})
    assert out[("NRTH", "observed_of_expected_pct")]["state"] == "network_wide"
    assert out[("S007", "observed_of_expected_pct")]["state"] == "normal"
    assert out[("NRTH", "minutes_at_disturbance_level")]["state"] == "normal"
    # A station flagged by its spectrum monitor on that day gets no support from the country-wide drop.
    out = recs(table(drop), {"NRTH": stored({m: {"L5": 2} for m in range(20)})})
    assert out[("NRTH", "minutes_at_disturbance_level")]["reason"] == "alone"


def test_missing_is_no_data():
    out = recs(table(), {"NRTH": stored({m: {"L1": 2} for m in range(900, 960)}, missing=range(0, 800))})
    a = out[("NRTH", "minutes_at_disturbance_level")]
    assert (a["state"], a["value"], a["reason"]) == ("no_data", None, "too_few_minutes")
    short = {s: dict(list(days.items())[-6:]) for s, days in table({"NRTH": 50.0}).items()}
    b = recs(short, {})[("NRTH", "observed_of_expected_pct")]
    assert (b["state"], b["normal"], b["reason"]) == ("no_data", None, "too_few_earlier_days")
    assert ("NEAR", "minutes_at_disturbance_level") not in recs(table(), {}), "a day never read has no record"


def test_command_line():
    with tempfile.TemporaryDirectory() as d:
        R.read_stations(reader(Service()), d)
        R.read_daily(reader(Service()), d, ["NRTH"], [2026])
        R.read_alarms(reader(Service()), d, ["NRTH"], DAY, DAY, date(2026, 4, 1))
        R.read_detail(reader(Service()), d, "NRTH", DAY)
        assert os.path.exists(os.path.join(d, "raw", "high", "NRTH.2026-03-10.sat-num.json"))
        out = os.path.join(d, "records.jsonl")
        assert R.main(["records", "--data", d, "--out", out]) == 0
        lines = [json.loads(x) for x in open(out, encoding="utf-8")]
        assert len(lines) == 3 and {x["state"] for x in lines} == {"normal", "no_data"}


def test_update_reads_the_newest_days_and_grades_again():
    with tempfile.TemporaryDirectory() as d:
        svc, today = Service(), date(2026, 3, 20)
        n, a, r = R.update(reader(svc), d, today)
        medium = [u for u in svc.asked if "/api/medium/" in u]
        assert n == 10 and len(medium) == 10 and all("obs-ratio" in u and "year=2026" in u for u in medium)
        assert a == 2 * (R.CATCH_UP_DAYS + 1) == sum("/api/low/anritsu" in u for u in svc.asked), "two monitors"
        with open(os.path.join(d, "records.jsonl"), encoding="utf-8") as f:
            assert r == len(f.readlines()) > 0
        k = len(svc.asked)
        assert R.update(reader(svc), d, today)[1] == 2 * R.REFRESH_DAYS
        assert len(svc.asked) - k == 3 + 10 + 2 * R.REFRESH_DAYS, "a second run asks only for what may have changed"
        svc = Service()
        R.update(reader(svc), d, date(2027, 1, 3))
        years = {u.split("year=")[1] for u in svc.asked if "/api/medium/" in u}
        assert years == {"2026", "2027"}, "early in January the old year is read as well"


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
            print("ok", name)
