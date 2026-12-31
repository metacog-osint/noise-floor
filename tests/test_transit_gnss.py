"""Offline tests for tools/transit_gnss.py. Every vehicle here is invented. No network.
Run as a plain script: python tests/test_transit_gnss.py"""
import json
import os
import sys
import tempfile
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
import io

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import transit_gnss as T  # noqa: E402

START = datetime(2026, 1, 5, 20, 7, tzinfo=timezone.utc).timestamp()
SPOTS = [(54.35, 18.65), (54.40, 18.60), (54.36, 18.52), (54.32, 18.62), (54.38, 18.70), (54.35, 18.58)]


def vehicle(n, at, q=3, age=15, route=None, t=START):
    return {"vehicleId": f"ID-SECRET-{n}", "vehicleCode": f"CODE-SECRET-{n}", "tripId": f"TRIP-SECRET-{n}",
            "generated": T.iso(t - age), "routeShortName": route or f"ROUTE-SECRET-{n % 12}", "speed": 20,
            "lat": at[0], "lon": at[1], "gpsQuality": q}


def fleet(n=60, change=None, **k):
    """n vehicles spread over the city; `change(i, vehicle)` edits each one."""
    out = []
    for i in range(n):
        la, lo = SPOTS[i % len(SPOTS)]
        v = vehicle(i, (la + (i // 6) * 0.0005, lo), **k)
        out.append((change(i, v) or v) if change else v)
    return out


def body(vehicles, t=START):
    return json.dumps({"lastUpdate": T.iso(t), "vehicles": vehicles}).encode()


class Feed:
    """A clock and a feed. make(k, t) gives read k's vehicles, a body, or an exception to raise."""

    def __init__(self, make):
        self.t, self.make, self.calls = START, make, []

    def clock(self):
        return self.t

    def sleep(self, s):
        self.t += s

    def get(self):
        k = int((self.t - START) // 60)
        self.calls.append(self.t)
        x = self.make(k, self.t)
        if isinstance(x, Exception):
            raise x
        return x if isinstance(x, bytes) else body(x, self.t)


def window(make, polls=10):
    f = Feed(make)
    return T.run_window(polls, get=f.get, clock=f.clock, sleep=f.sleep), f


def state(w, normal=0.5):
    return T.judge(w, normal)[0]


def no_fix(i, v):
    v.update(gpsQuality=0, lat=0, lon=0)


def test_quiet_window():
    w, f = window(lambda k, t: fleet(t=t))
    assert (w["reads_good"], w["vehicles"], w["low_share_pct"], w["failures"]) == (10, 60, 0, {})
    assert state(w) == "normal" and state(w, None) == "no_data"
    assert [round(b - a) for a, b in zip(f.calls, f.calls[1:])] == [60] * 9
    assert sum(n for _, n, _ in w["areas"]) == 600


def test_mass_loss_of_fix_at_zero():
    """Vehicles that lose their fix mid-window are listed at 0, 0 and still count, in their last good places."""
    w, _ = window(lambda k, t: fleet(t=t, change=lambda i, v: no_fix(i, v) if k >= 3 and i % 4 == 0 else None))
    assert w["low_share_pct"] == 25 and w["low_vehicles"] == 15 and w["low_places"] >= 3
    assert w["quality_totals"]["0"] == 105 and w["damaged_positions"] == 15
    assert state(w) == "degraded"


def test_mass_loss_from_the_first_read():
    """With no earlier position to go by, vehicles count by route."""
    w, _ = window(lambda k, t: fleet(t=t, change=lambda i, v: no_fix(i, v) if i < 12 else None))
    assert w["low_places"] == 12 and state(w) == "degraded"
    one = lambda i, v: (no_fix(i, v), v.update(routeShortName="ONE")) and None if i < 12 else None  # noqa: E731
    w, _ = window(lambda k, t: fleet(t=t, change=one))
    assert w["low_share_pct"] == 20 and w["low_places"] == 1 and state(w) == "normal"


def test_one_place_is_not_enough():
    def lose(i, v):
        if i % 6 == 0:
            v["gpsQuality"] = 1
    w, _ = window(lambda k, t: fleet(t=t, change=lose))
    assert w["low_vehicles"] == 10 and w["low_places"] == 1 and state(w) == "normal"


def test_one_broken_vehicle():
    w, _ = window(lambda k, t: fleet(t=t, change=lambda i, v: no_fix(i, v) if i == 7 else None))
    assert w["low_vehicles"] == 1 and state(w) == "normal"
    w, _ = window(lambda k, t: fleet(12, t=t, change=lambda i, v: no_fix(i, v) if i == 7 else None))
    assert w["low_share_pct"] > 5 and state(w) == "normal"


def test_three_times_normal():
    w, _ = window(lambda k, t: fleet(t=t, change=lambda i, v: no_fix(i, v) if i < 6 else None))
    assert w["low_share_pct"] == 10
    assert state(w, 3.3) == "degraded" and state(w, 3.4) == "normal"


def test_damaged_coordinates():
    for la, lo in ((0, 0), (None, 18.6), (54.36, None), (4.36, 18.6), (54.36, 8.6), (54.36, 0.6), ("x", 18.6),
                   (float("nan"), 18.6), (95, 18.6), (True, 18.6)):
        assert T.position(la, lo) is None, (la, lo)
    assert T.position(54.36, 18.6) and T.position(54.7, 20.5) and T.position(-1.5, 30)

    def cut(i, v):
        if i < 8:
            v["lat"] = v["lat"] - 50
    w, _ = window(lambda k, t: fleet(t=t, change=cut))
    assert w["damaged_positions"] == 8 and w["away_vehicles"] == 0 and state(w) == "normal"


def test_shared_false_place():
    def away(n):
        def f(i, v):
            if i < n:
                v.update(lat=54.89 + i * 0.001, lon=20.59)
        return f
    w, _ = window(lambda k, t: fleet(t=t, change=away(3)))
    assert w["away_vehicles"] == 3 and state(w) == "spoofed" and state(w, None) == "spoofed"
    w, _ = window(lambda k, t: fleet(t=t, change=away(2)))
    assert state(w) == "normal"
    w, _ = window(lambda k, t: fleet(t=t, change=away(3) if k == 4 else None))
    assert w["away_together_reads"] == 1 and w["jumped"] == 0 and state(w) == "normal"        # one read only

    def scattered(i, v):
        if i < 5:
            v.update(lat=55 + i, lon=21)
    w, _ = window(lambda k, t: fleet(t=t, change=scattered))
    assert w["away_vehicles"] == 5 and state(w) == "normal"


def test_shared_offset():
    """Vehicles in different places that move by one vector at once stay apart from each other."""
    def shift(k, n):
        def f(i, v):
            if i < n and k >= 5:
                v.update(lat=v["lat"] + 0.05, lon=v["lon"] + 0.09)
        return f
    w, _ = window(lambda k, t: fleet(t=t, change=shift(k, 4)))
    assert w["jumped_together"] == 4 and state(w) == "spoofed"
    w, _ = window(lambda k, t: fleet(t=t, change=shift(k, 2)))
    assert w["jumped"] == 2 and state(w) == "normal"


def test_jump_and_return_is_ignored():
    def hop(k):
        def f(i, v):
            if i == 0 and k == 5:
                v.update(lat=53.0, lon=18.0)
        return f
    w, _ = window(lambda k, t: fleet(t=t, change=hop(k)))
    assert w["jumped"] == 0 and state(w) == "normal"


def test_a_driving_vehicle_is_not_a_jump():
    """A vehicle silent for some minutes may reappear several km away at an ordinary speed."""
    def drive(k):
        def f(i, v):
            if i < 5:
                v.update(lat=54.35, lon=18.55 if k == 0 else 18.65)
                if 0 < k < 9:
                    no_fix(i, v)
        return f
    w, _ = window(lambda k, t: fleet(t=t, change=drive(k)))
    assert w["jumped"] == 0


def test_old_and_repeated_files():
    w, f = window(lambda k, t: body(fleet(t=t), t - 600))
    assert w["reads_good"] == 0 and w["failures"] == {"old file": 10} and w["low_share_pct"] is None
    assert state(w) == "no_data" and len(f.calls) == 20
    w, _ = window(lambda k, t: body(fleet(), START))
    assert w["reads_good"] == 1 and w["failures"]["same file"] == 1 and state(w) == "no_data"


def test_late_vehicles_are_left_out():
    w, _ = window(lambda k, t: fleet(t=t, change=lambda i, v: v.update(generated=T.iso(t - 300)) if i < 20 else None))
    assert w["vehicles"] == 40 and w["late_vehicles"] == 20


def test_bad_reads():
    def drop(i, v):
        del v["gpsQuality"]
    for make, why in ((lambda k, t: b"<html>", "unreadable"), (lambda k, t: b'{"vehicles": 3}', "unreadable"),
                      (lambda k, t: b"[]", "unreadable"), (lambda k, t: [], "no vehicles"),
                      (lambda k, t: fleet(t=t, change=drop), "fields changed"),
                      (lambda k, t: fleet(t=t, change=lambda i, v: v.update(gpsQuality=9)), "fields changed"),
                      (lambda k, t: OSError("secret address"), "no answer")):
        w, _ = window(make, 2)
        assert w["failures"] == {why: 2}, (why, w["failures"])
    failed = set()

    def once(k, t):
        if k in (2, 3) and k not in failed:
            failed.add(k)
            return OSError()
        return fleet(t=t)
    w, f = window(once)
    assert w["reads_good"] == 10 and len(f.calls) == 12                       # each failure worked on its retry
    w, _ = window(lambda k, t: OSError() if k < 5 else fleet(t=t))
    assert w["reads_good"] == 5 and state(w) == "no_data"


def test_too_few_vehicles():
    w, _ = window(lambda k, t: fleet(9, t=t, change=no_fix))
    assert state(w) == "no_data"


def test_newest_entry_wins():
    old, new = vehicle(1, SPOTS[0], q=0, age=90), vehicle(1, SPOTS[1], q=3, age=5)
    for rows in ([old, new], [new, old]):
        _, v = T.parse(body(rows), START)
        assert len(v) == 1 and v[0][1] == 3


def day_window(day, share, hour=20, good=10):
    t = datetime(2026, 1, 1, hour, 7, tzinfo=timezone.utc) + timedelta(day)
    return {"start": T.iso(t.timestamp()), "reads_good": good, "vehicles": 200, "low_share_pct": share,
            "low_vehicles": share * 2, "low_places": 5, "away_together_reads": 0, "jumped_together": 0}


def test_normal_value():
    past = [day_window(d, 0.4) for d in range(10)]
    assert T.normal_for(day_window(10, 9), past) == 0.4
    assert T.normal_for(day_window(10, 9), past[1:]) is None                  # nine days
    assert T.normal_for(day_window(10, 9, hour=19), past) is None             # another hour
    assert T.normal_for(day_window(37, 9), past) is None                      # one of the ten is 37 days old
    bad = [day_window(d, 0.4, good=5) for d in range(10)]
    assert T.normal_for(day_window(10, 9), bad) is None
    # interference on two nights in three must not become the normal value
    mixed = [day_window(d, 0.4 if d % 3 == 0 else 20) for d in range(28)]
    assert T.normal_for(day_window(28, 20), mixed) == 0.4


def test_records():
    rows = T.records([day_window(d, 0.4) for d in range(10)] + [day_window(11, 12), day_window(10, 0.6)])
    assert [r["state"] for r in rows] == ["no_data"] * 10 + ["normal", "degraded"]
    assert set(rows[-1]) >= {"source", "cell", "place", "time", "measure", "value", "normal", "devices", "state", "licence"}
    assert rows[-1]["normal"] == 0.4 and rows[-1]["devices"] == 200


def test_nothing_private_is_written_or_printed():
    f = Feed(lambda k, t: OSError("ID-SECRET") if k == 1 else fleet(t=t, change=lambda i, v: no_fix(i, v) if i < 9 else None))
    real, out = T.run_window, io.StringIO()
    T.run_window = lambda polls, feed: real(polls, get=f.get, clock=f.clock, sleep=f.sleep, feed=feed)
    try:
        with tempfile.TemporaryDirectory() as d, redirect_stdout(out):
            assert T.main(["window", "--out", d]) == 0
            names = os.listdir(d)
            text = open(os.path.join(d, names[0]), encoding="utf-8").read()
            assert T.main(["records", "--windows", d, "--out", os.path.join(d, "r.json")]) == 0
            text += open(os.path.join(d, "r.json"), encoding="utf-8").read()
    finally:
        T.run_window = real
    assert names == ["20260105T200700Z.gdansk.transit.json"]
    assert "SECRET" not in text and "SECRET" not in out.getvalue()
    assert "share" not in out.getvalue() and "15.0" not in out.getvalue()     # no readings in a public log
    assert "54.3" not in text                                                 # no positions



# ---------- Gdynia ----------
GDYNIA = [(54.50, 18.53), (54.55, 18.50), (54.47, 18.55), (54.52, 18.44), (54.42, 18.57)]


def gdynia_body(k, t, n=50, still=5, change=None, stamp=None):
    """n vehicles that move between reads, except the first `still`, which keep their coordinates."""
    out = []
    for i in range(n):
        la, lo = GDYNIA[i % 5]
        la += i * 0.0001 + (0 if i < still else k * 0.0003)
        v = {"trip": {"trip_id": f"TRIP-SECRET-{i}", "route_id": f"ROUTE-SECRET-{i % 9}"},
             "position": {"latitude": la, "longitude": lo, "bearing": 0.0, "speed": 0.0},
             "timestamp": str(int(stamp or t - 45)), "vehicle": {"id": f"ID-SECRET-{i}", "label": "LABEL-SECRET"}}
        if change:
            change(i, v)
        out.append({"id": f"ENTITY-SECRET-{i}", "vehicle": v})
    return json.dumps({"header": {"timestamp": str(int(stamp or t - 45))}, "entity": out}).encode()


def gdynia(**k):
    f = Feed(lambda j, t: gdynia_body(j, t, **{x: (y(j) if callable(y) and x == "still" else y) for x, y in k.items()}))
    return T.run_window(10, get=f.get, clock=f.clock, sleep=f.sleep, feed="gdynia")


def test_gdynia_quiet_window():
    w = gdynia()
    assert (w["source"], w["reads_good"], w["vehicles"], w["still_share_pct"]) == ("transit:gdynia", 10, 50, 10)
    assert w["low_share_pct"] is None and w["quality_totals"] is None and w["share_by_read"] == []
    assert len(w["still_by_read"]) == 9 and w["gone_vehicles"] == 0
    assert T.judge(w, 10)[0] == "normal" and T.judge(w, None)[0] == "no_data"


def test_gdynia_many_positions_stop():
    w = gdynia(still=20)
    assert w["still_share_pct"] == 40 and w["still_areas"] >= 3
    assert T.judge(w, 15)[0] == "degraded" and T.judge(w, 15.1)[0] == "normal"
    w = gdynia(n=20, still=9)                                                 # 45%, but only nine vehicles
    assert T.judge(w, 10)[0] == "normal"


def test_gdynia_one_place_is_not_enough():
    def together(i, v):
        if i < 20:
            v["position"].update(latitude=54.50 + i * 1e-5, longitude=18.53)
    w = gdynia(still=20, change=together)
    assert w["still_share_pct"] == 40 and w["still_areas"] == 1 and T.judge(w, 10)[0] == "normal"


def test_gdynia_file_that_stops_changing():
    assert T.judge(gdynia(still=50), 10) == ("no_data", "the file stopped changing")
    w = gdynia(stamp=START - 45)
    assert w["reads_good"] < 6 and T.judge(w, 10)[0] == "no_data"


def test_gdynia_false_place_and_damaged_rows():
    def away(i, v):
        if i < 3:
            v["position"].update(latitude=54.89 + i * 0.001, longitude=20.59)
    assert T.judge(gdynia(change=away), None)[0] == "spoofed"

    def zero(i, v):
        if i < 20:
            v["position"].update(latitude=0, longitude=0)
    w = gdynia(change=zero)
    assert w["damaged_positions"] == 20 and w["still_share_pct"] == 0             # zeros are not still positions

    def broken(i, v):
        if i < 30:
            v["vehicle"] = None
    assert gdynia(change=broken)["failures"] == {"fields changed": 10}


def test_vehicles_that_vanish():
    f = Feed(lambda k, t: gdynia_body(k, t, n=50 - 3 * k))
    w = T.run_window(10, get=f.get, clock=f.clock, sleep=f.sleep, feed="gdynia")
    assert w["gone_vehicles"] == 3


def test_each_city_has_its_own_normal_value():
    def g(day, share):
        return {**day_window(day, 0), "low_share_pct": None, "low_vehicles": None, "source": "transit:gdynia", "still_share_pct": share,
                "still_vehicles": 30, "still_areas": 5}
    past = [day_window(d, 0.4) for d in range(10)] + [g(d, 10 + d) for d in range(10)]
    assert T.normal_for(g(10, 60), past) == 14.5 and T.normal_for(day_window(10, 9), past) == 0.4
    rows = T.records(past + [g(10, 60), day_window(10, 0.4)])
    last = {r["source"]: r for r in rows if r["time"].startswith("2026-01-11")}
    assert last["transit:gdynia"]["state"] == "degraded" and last["transit:gdansk"]["state"] == "normal"
    assert last["transit:gdynia"]["measure"] == "share_position_unchanged_pct"


def test_two_cities_in_one_run():
    """Both files are written with no identifier, and an error in one city prints its kind only."""
    real, out = T.run_window, io.StringIO()

    def run(polls, feed):
        if feed == "gdansk" and bad:
            raise KeyError("ID-SECRET-1")
        f = Feed(lambda k, t: gdynia_body(k, t) if feed == "gdynia" else fleet(t=t))
        return real(polls, get=f.get, clock=f.clock, sleep=f.sleep, feed=feed)
    T.run_window = run
    try:
        for bad, code, count in ((False, 0, 2), (True, 1, 1)):
            with tempfile.TemporaryDirectory() as d, redirect_stdout(out):
                assert T.main(["window", "--feed", "gdansk", "--feed", "gdynia", "--out", d]) == code
                assert len(os.listdir(d)) == count
                assert "SECRET" not in "".join(open(os.path.join(d, n), encoding="utf-8").read() for n in os.listdir(d))
    finally:
        T.run_window = real
    assert "SECRET" not in out.getvalue() and "gdansk: window failed (KeyError)" in out.getvalue()


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
