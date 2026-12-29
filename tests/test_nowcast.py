"""Offline tests for tools/nowcast.py (provisional same-day reading). Run as a plain script: python tests/test_nowcast.py"""
import os
import sys

import h3

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import nowcast as N  # noqa: E402

BASE = (42.0, 30.0)                       # a point in the Black Sea
REGION = h3.latlng_to_cell(*BASE, 2)


def ac(hexid, lat=BASE[0], lon=BASE[1], nacp=9, **kw):
    a = {"hex": hexid, "type": "adsb_icao", "version": 2, "alt_baro": 35000, "nac_p": nacp, "nic": 8,
         "lat": lat, "lon": lon, "seen_pos": 1.0}
    a.update(kw)
    return a


def snap(acs, p=0, t=1_766_000_000.0):
    return {"t": t + 300 * p, "pass": p, "circle": list(BASE), "now": None, "ac": acs}


def test_kept_filters_like_the_daily():
    assert N.kept(ac("abc123"))[2] is False
    assert N.kept(ac("abc123", nacp=7))[2] is True
    for bad in (ac("~abc12"), ac("a", type="mlat"), ac("a", version=0), ac("a", alt_baro="ground"), ac("a", alt_baro=800),
                ac("a", nacp=None), ac("a", nic=None), ac("a", seen_pos=31), ac("a", lat=None)):
        assert N.kept(bad) is None, bad


def test_tally_counts_each_aircraft_once_and_half_rule():
    # x is severe in one pass of two (half: severe), y in neither, z in both; y appears twice in pass 0 (overlap)
    s0 = snap([ac("x", nacp=3), ac("y"), ac("y"), ac("z", nacp=0)], 0)
    s1 = snap([ac("x"), ac("y"), ac("z", nacp=0)], 1)
    t = N.tally([s0, s1])[REGION]
    assert t == {"aircraft": 3, "severe": 2, "post_exposure": 0}, t


def test_post_exposure_needs_far_marker_and_good_peers():
    far = (BASE[0] + 4.0, BASE[1])           # about 445 km north
    peers = [ac(f"p{i}") for i in range(4)]
    t = N.tally([snap([ac("x", nacp=0, gpsOkLat=far[0], gpsOkLon=far[1]), *peers])])[REGION]
    assert t == {"aircraft": 5, "severe": 0, "post_exposure": 1}, t
    near = N.tally([snap([ac("x", nacp=0, gpsOkLat=BASE[0] + 0.5, gpsOkLon=BASE[1]), *peers])])[REGION]
    assert near["post_exposure"] == 0 and near["severe"] == 1
    # peers mostly bad: genuine interference here, so it stays live
    bad_peers = [ac(f"q{i}", nacp=2) for i in range(4)]
    live = N.tally([snap([ac("x", nacp=0, gpsOkLat=far[0], gpsOkLon=far[1]), *bad_peers])])[REGION]
    assert live["post_exposure"] == 0 and live["severe"] == 5


def test_usual_needs_seven_days_and_level_rules():
    assert N.usual([1.0] * 6) is None
    assert N.usual([1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0]) == 4.0
    assert N.level(12.0, 4.0) == "above" and N.level(1.0, 8.0) == "below" and N.level(9.0, 6.0) == "near"
    assert N.level(4.0, 1.0) is None and N.level(None, 4.0) is None


def test_pick_circles_covers_busiest_first_without_overlap():
    a = h3.latlng_to_cell(42.0, 30.0, 2)
    b = h3.latlng_to_cell(42.5, 31.0, 2)          # close to a: inside a's circle
    c = h3.latlng_to_cell(57.0, 36.0, 2)          # far away
    circles = N.pick_circles({a: 50, b: 40, c: 30}, 5)
    assert len(circles) == 2 and N.covered(b, circles) and N.covered(c, circles)
    assert N.pick_circles({a: 50, b: 40, c: 30}, 1) == [tuple(round(v, 3) for v in h3.cell_to_latlng(a))]


def test_build_is_provisional_and_names_window_and_hour():
    acs = [ac(f"s{i}", nacp=1) for i in range(4)] + [ac(f"g{i}") for i in range(8)]
    snaps = [snap(acs, 0, 1_766_000_000.0), snap(acs, 1, 1_766_000_000.0)]
    hour = 19                                     # 1_766_000_300 is 19:38 UTC on 17 Dec 2025
    shares = {(REGION, hour): [2.0] * 10}
    circles = [BASE]
    nc = N.build(snaps, circles, shares, ["2025-11-17", "2025-12-16"], "2025-12-17", 2, None)
    assert nc["provisional"] is True and nc["replaced_by"] == "pnt-data-2025-12/2025-12-17.map.json"
    assert nc["window"]["usual_hour_utc"] == hour and nc["window"]["label"] == "19:33–19:38 UTC", nc["window"]
    assert nc["label"].startswith("Provisional: live snapshots 19:33–19:38 UTC on 17 Dec 2025.")
    r = nc["regions"][0]
    assert (r["aircraft"], r["severe"], r["share_pct"], r["usual_pct"], r["level"]) == (12, 4, 33.3, 2.0, "above"), r
    assert nc["counts"]["above"] == 1 and "ODbL" in nc["source"]["attribution"]


def test_small_samples_get_no_share():
    nc = N.build([snap([ac("a", nacp=0), ac("b")])], [BASE], {}, [], "2025-12-17", 1, None)
    assert nc["regions"][0]["share_pct"] is None and nc["regions"][0]["level"] is None


def test_take_snapshots_paces_waits_once_and_stops():
    calls, slept = [], []

    def fake(la, lo, key=None):
        calls.append((la, lo))
        if len(calls) in (3, 5, 6):
            raise N.QuotaStop("429 from the API; Retry-After 50", 50.0)
        return {"now": 1, "ac": []}
    real = N.read_circle
    N.read_circle = fake
    try:
        # 3rd call: 429, waited out, retried (4th call ok); 5th: 429 again, waited; 6th: 429 straight after: stop
        out, used, stop = N.take_snapshots([(1, 1), (2, 2), (3, 3), (4, 4)], 1, 0, 20, sleep=slept.append, pace=5)
        assert len(out) == 3 and used == 6 and stop.startswith("429"), (len(out), used, stop)
        assert slept == [5, 5, 51, 5, 51], slept
        calls.clear()
        slept.clear()
        out, used, stop = N.take_snapshots([(1, 1), (2, 2)], 3, 60, 2, sleep=slept.append, pace=5)
        assert used == 2 and stop == "stopped at --max-requests 2" and slept == [5, 60], (stop, slept)
        calls.clear()

        def long_wait(la, lo, key=None):
            raise N.QuotaStop("429 from the API; Retry-After 3600", 3600.0)
        N.read_circle = long_wait
        out, used, stop = N.take_snapshots([(1, 1)], 1, 0, 5, sleep=slept.append)
        assert used == 1 and out == [] and "3600" in stop
    finally:
        N.read_circle = real


def test_a_refused_key_ends_the_run():
    """An expired key must fail the run. Without a key the same reply is an ordinary failed read of one circle."""
    import urllib.error
    real = N.fetch

    def refuse(url, **k):
        raise urllib.error.HTTPError(url, 401, "Unauthorized", {}, None)
    N.fetch = refuse
    try:
        try:
            N.take_snapshots([(1, 2)], 1, 0, 5, key="k", log=lambda *a: None, pace=0)
            raise AssertionError("a refused key did not end the run")
        except SystemExit as e:
            assert "expired" in str(e) and "401" in str(e)
        assert N.take_snapshots([(1, 2)], 1, 0, 5, log=lambda *a: None, pace=0) == ([], 1, None)
    finally:
        N.fetch = real


def test_slim_drops_identifiers_and_keeps_what_kept_reads():
    a = ac("4ca87c", nacp=3, flight="EIN123", r="EI-ABC", t="A320", gpsOkLat=1.0, gpsOkLon=2.0)
    s1, s2 = N.slim(a, b"one"), N.slim(a, b"two")
    assert s1["hex"] != "4ca87c" and s1["hex"] != s2["hex"] and len(s1["hex"]) == 12
    assert not {"flight", "r", "t"} & set(s1) and N.kept(s1) == N.kept(a)
    assert N.slim(ac("~abc12"), b"x")["hex"].startswith("~") and N.kept(N.slim(ac("~abc12"), b"x")) is None


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
