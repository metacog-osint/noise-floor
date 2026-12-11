"""Offline tests for tools/srb_cn0.py (the network check for solar radio bursts in GPS carrier-to-noise). Synthetic
data only, apart from one test that reads the published result file: no network, no hatanaka, no data/ files. Run
as a plain script: python tests/test_srb_cn0.py"""
import json
import os
import sys
from datetime import datetime, timezone

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import srb_cn0 as B  # noqa: E402

NEP = B.NEP


def unix(y, mo, d, h=0, mi=0):
    return datetime(y, mo, d, h, mi, tzinfo=timezone.utc).timestamp()


def test_rule_constants_are_the_frozen_ones():
    assert B.VERSION == "1.0"
    assert (B.MASK_DEG, B.MIN_SATS, B.EL_BIN) == (30.0, 4, 5.0)
    assert (B.SUN_DAY, B.SUN_NIGHT, B.MIN_SUN, B.MIN_NIGHT) == (20.0, -6.0, 4, 3)
    assert (B.DROP_DB, B.STATION_DROP_DB, B.SHARE, B.NIGHT_FLOOR_DB) == (-1.0, -0.5, 0.75, -0.5)
    assert (B.MIN_RUN, B.MERGE, B.BASE_WIN, B.MIN_BASE) == (2, 10, 361, 60)
    assert (B.UNIT_LO, B.UNIT_HI, B.MAX_STEP_DB, B.TRACKED_SHARE, B.LOSS_DB) == (30.0, 60.0, 1.0, 0.8, -40.0)
    assert "consistent with a solar radio burst" in B.LABEL


def test_sun_elevation():
    # Greenwich at local noon on the June solstice: 90 - 51.48 + 23.44 = 61.96 deg
    e = B.sun_elevation(51.4779, 0.0, unix(2024, 6, 20, 12, 2))
    assert abs(e - 61.96) < 0.1, e
    # the same instant on the other side of the Earth is night
    assert B.sun_elevation(-51.4779, 180.0, unix(2024, 6, 20, 12, 2)) < -60
    # March equinox 2024 (03:06 UT, 20 March): the Sun is overhead on the equator at the sub-solar longitude
    t = unix(2024, 3, 20, 12, 0)
    lons = np.arange(-10, 10, 0.05)
    best = max(float(B.sun_elevation(0.0, lo, t)) for lo in lons)
    assert best > 89.5, best
    # 6 Dec 2006 19:30 UT: day over the Americas, night over Europe
    t = unix(2006, 12, 6, 19, 30)
    assert B.sun_elevation(-16.5, -71.5, t) > 20          # southern Peru
    assert B.sun_elevation(46.9, 7.5, t) < -6             # Switzerland


def test_leap_seconds_and_epoch_times():
    assert [B.leap_seconds(d) for d in ("2003-10-28", "2006-12-06", "2011-09-24", "2015-06-25", "2015-11-04",
                                        "2017-09-06", "2026-12-01")] == [13, 14, 15, 16, 17, 18, 18]
    t = B.epoch_unix("2006-12-06")
    assert t[0] == unix(2006, 12, 6) - 14 and t[1] - t[0] == 30
    assert B.hhmm(unix(2006, 12, 6, 19, 30)) == "2006-12-06T19:30:00Z"


def nav_field(v):
    return f"{v: .12E}".replace("E", "D").rjust(19)


def test_parse_nav2():
    vals = [1e-4, 1e-11, 0.0,                    # clock
            10.0, 12.5, 4.5e-9, 1.25,            # IODE crs dn m0
            1e-6, 0.01, 2e-6, 5153.6,            # cuc e cus sqrta
            244800.0, 1e-7, -1.5, -2e-7,         # toe cic om0 cis
            0.96, 250.0, 0.5, -8e-9,             # i0 crc w omd
            1e-10, 1.0, 357.0, 0.0,              # idot codes week(mod 1024) flag
            2.0, 0.0, -1e-8, 10.0,               # accuracy health tgd iodc
            240000.0, 4.0, 0.0, 0.0]
    rec = [" 7 06 12  6 20  0  0.0" + "".join(nav_field(v) for v in vals[:3])]
    for k in range(7):
        rec.append("   " + "".join(nav_field(v) for v in vals[3 + 4 * k:7 + 4 * k]))
    text = "\n".join(["     2.10           N: GPS NAV DATA                         RINEX VERSION / TYPE",
                      "                                                            END OF HEADER"] + rec)
    eph = B.parse_nav_any(text, "2006-12-06")
    e = eph["G07"][0]
    assert abs(e["sqrta"] - 5153.6) < 1e-6 and abs(e["toe"] - 244800.0) < 1e-6 and abs(e["e"] - 0.01) < 1e-12
    assert e["week"] == 357 + 1024 and e["health"] == 0.0            # 6 Dec 2006 is GPS week 1404
    assert abs(e["crs"] - 12.5) < 1e-9 and abs(e["omd"] + 8e-9) < 1e-18 and abs(e["i0"] - 0.96) < 1e-12


def test_nav_coverage_and_merge():
    day = "2011-03-07"
    import station_cn0 as SC
    week, t0 = divmod(SC.gps_seconds(day), 604800.0)

    def recs(hours):
        return [{"week": week, "toe": t0 + h * 3600.0, "health": 0.0, "sqrta": 5153.6} for h in hours]
    full = {f"G{i:02d}": recs(range(0, 25, 2)) for i in range(1, 25)}
    half = {f"G{i:02d}": recs(range(0, 11, 2)) for i in range(1, 25)}          # nothing after 10:00
    few = {f"G{i:02d}": recs(range(0, 25, 2)) for i in range(1, 11)}           # 10 satellites only
    assert B.nav_coverage(full, day) == 1.0
    assert 0.45 < B.nav_coverage(half, day) < 0.55
    assert B.nav_coverage(few, day) == 0.0
    late = {f"G{i:02d}": recs(range(12, 25, 2)) for i in range(1, 25)}
    both = B.merge_eph(half, late)
    assert B.nav_coverage(both, day) == 1.0 and len(both["G01"]) == 13
    assert len(B.merge_eph(full, full)["G01"]) == 13                           # the same record is kept once


def test_parse_obs3_gps_matches_the_shared_reader():
    import station_cn0 as SC

    def field(v):
        return f"{v:14.3f}  " if v is not None else " " * 16
    text = "\n".join([
        "     3.04           OBSERVATION DATA    M                   RINEX VERSION / TYPE",
        "TEST00XXX                                                   MARKER NAME",
        "                    SEPT POLARX5        5.5.0               REC # / TYPE / VERS",
        "                    TRM59800.00     NONE                    ANT # / TYPE",
        "  6378137.0000        0.0000        0.0000                  APPROX POSITION XYZ",
        "G    5 C1C L1C S1C S2W S2L                                  SYS / # / OBS TYPES",
        "R    2 C1C S1C                                              SYS / # / OBS TYPES",
        "                                                            END OF HEADER",
        "> 2024 03 20 00 00  0.0000000  0  3",
        "G05" + field(2.2e7) + field(1.1e8) + field(48.25) + field(39.5) + field(None),
        "R07" + field(2.1e7) + field(51.0),
        "G 7" + field(2.3e7) + field(1.2e8) + field(44.0) + field(None) + field(41.75),
        "> 2024 03 20 00 00 15.0000000  0  1",                           # off the 30 s grid
        "G05" + field(1.0) + field(2.0) + field(3.0) + field(4.0) + field(5.0),
        "> 2024 03 20 00 00 30.0000000  4  1",                           # event record
        "GARBAGE COMMENT",
        "> 2024 03 20 00 01  0.0000000  0  1",
        "G05" + field(2.2e7) + field(1.1e8) + field(47.5) + field(38.0) + field(None)])
    hdr, obs, present = B.parse_obs_any(text, "2024-03-20")
    h2, o2, p2 = SC.parse_obs(text, "2024-03-20", keep=B.KEEP)
    assert hdr["xyz"] == h2["xyz"] and hdr["receiver"] == "SEPT POLARX5" and hdr["antenna"].startswith("TRM59800")
    assert (present == p2).all() and present.sum() == 2 and present[0] and present[2]
    assert sorted(obs) == sorted(o2) == ["G05", "G07"]
    for sat in obs:
        assert sorted(obs[sat]) == sorted(o2[sat])
        for c in obs[sat]:
            assert np.array_equal(obs[sat][c], o2[sat][c], equal_nan=True)
    assert obs["G05"]["S1C"][0] == 48.25 and obs["G05"]["S1C"][2] == 47.5 and obs["G07"]["S2L"][0] == 41.75


def fake_station(drop=None, lose=None, seed=0, step=0.25, level=45.0, nsat=12):
    """obs, sky, present for a synthetic station: satellites rising and setting on staggered 6-hour arcs, C/N0 =
    level + gain(elevation) + a per-satellite offset + noise, rounded to `step`. drop: (first, last, dB) common to
    all satellites; lose: (first, last) epochs where every satellite has no value."""
    rng = np.random.default_rng(seed)
    k = np.arange(NEP)
    obs, sky = {}, {}
    for i in range(nsat):
        phase = (k + i * NEP / nsat) % (NEP / 2) / (NEP / 2)            # two passes a day
        el = 85.0 * np.sin(np.pi * phase) - 5.0
        s = level + 8.0 * np.sin(np.radians(np.clip(el, 0, 90))) + (i % 3 - 1) * 1.0 + rng.normal(0, 0.3, NEP)
        if drop:
            s[drop[0]:drop[1] + 1] += drop[2]
        s = np.round(s / step) * step
        s[el < 5] = np.nan
        if lose:
            s[lose[0]:lose[1] + 1] = np.nan
        sat = f"G{i + 1:02d}"
        obs[sat] = {"S1C": s.astype(np.float32)}
        sky[sat] = (np.zeros(NEP), el)
    return obs, sky, np.ones(NEP, bool)


def test_residual_series_and_highpass():
    obs, sky, present = fake_station(drop=(1000, 1019, -3.0))
    r = B.residual_series(obs, sky, present, "S1C")
    assert B.usable(r) == (True, None)
    assert abs(r["step"] - 0.25) < 1e-6 and 45 < r["level"] < 54
    d = B.highpass(r["D"])
    assert np.nanmedian(d[1000:1020]) < -2.6 and np.nanmedian(d[1000:1020]) > -3.4
    quiet = np.r_[d[200:990], d[1030:2600]]
    assert abs(np.nanmedian(quiet)) < 0.1 and np.nanstd(quiet) < 0.3
    assert r["nsat"].min() >= 0 and (r["nsat"][np.isfinite(r["D"])] >= B.MIN_SATS).all()


def test_lost_satellites_count_as_a_drop():
    obs, sky, present = fake_station(lose=(1500, 1509))
    r = B.residual_series(obs, sky, present, "S1C")
    assert (r["D"][1500:1510] == B.LOSS_DB).all() and r["lost"][1500:1510].min() >= B.MIN_SATS
    d = B.highpass(r["D"])
    assert (d[1500:1510] < -30).all() and abs(np.nanmedian(d[1400:1490])) < 0.2
    # an epoch the file does not carry at all is no value, not a loss
    present[1500:1510] = False
    r = B.residual_series(obs, sky, present, "S1C")
    assert np.isnan(r["D"][1500:1510]).all()


def test_unit_and_step_screen():
    obs, sky, present = fake_station(level=5.0)                      # SNR in some other unit
    ok, why = B.usable(B.residual_series(obs, sky, present, "S1C"))
    assert not ok and "not dB-Hz" in why
    obs, sky, present = fake_station(step=6.0)
    ok, why = B.usable(B.residual_series(obs, sky, present, "S1C"))
    assert not ok and "step" in why
    assert B.usable(None)[0] is False


def net_stations(day_drop=None, night_drop=None, n_day=6, n_night=4, t0=1200, t1=1211, noise=0.1, seed=1):
    """Station records on 2024-03-20: sunlit ones near lon 0 and night ones near lon 180 around 10:00 UT."""
    rng = np.random.default_rng(seed)
    st = {}
    for i in range(n_day + n_night):
        day_side = i < n_day
        d = rng.normal(0, noise, NEP).astype(np.float32)
        dr = day_drop if day_side else night_drop
        if dr is not None:
            d[t0:t1 + 1] += dr
        st[f"S{i:02d}{'D' if day_side else 'N'}"] = {
            "usable": True, "D1": d, "lat": -10.0 + 4 * (i % 5), "lon": (0.0 if day_side else 180.0) + 3 * (i % 4)}
    return st


def test_network_flags_a_sunlit_only_drop():
    rec, net = B.day_record(net_stations(day_drop=-3.0), "2024-03-20")
    assert len(rec["detections"]) == 1
    d = rec["detections"][0]
    assert d["start"] <= "2024-03-20T10:00:00Z" <= d["end"]
    assert -3.5 < d["sunlit_median_db"] < -2.5 and abs(d["night_median_db"]) < 0.3
    assert d["sunlit_stations"] == 6 and d["night_stations"] == 4 and d["share_down"] == 1.0
    assert d["epochs"] == 12 and d["depth"].endswith("dB")
    assert {s["side"] for s in d["stations"]} == {"sunlit", "night"}
    assert rec["label"] == B.LABEL and rec["version"] == "1.0"


def test_network_refuses_a_drop_on_both_sides():
    rec, _ = B.day_record(net_stations(day_drop=-3.0, night_drop=-3.0), "2024-03-20")
    assert rec["detections"] == []
    rec, _ = B.day_record(net_stations(), "2024-03-20")
    assert rec["detections"] == []
    rec, _ = B.day_record(net_stations(day_drop=-0.8), "2024-03-20")           # under 1 dB
    assert rec["detections"] == []
    rec, _ = B.day_record(net_stations(night_drop=-5.0), "2024-03-20")         # night side only
    assert rec["detections"] == []


def test_network_needs_enough_stations_on_both_sides():
    rec, net = B.day_record(net_stations(day_drop=-3.0, n_day=3), "2024-03-20")
    assert rec["detections"] == [] and not net["checked"][1205]
    rec, net = B.day_record(net_stations(day_drop=-3.0, n_night=2), "2024-03-20")
    assert rec["detections"] == [] and not net["checked"][1205]
    rec, net = B.day_record(net_stations(day_drop=-3.0), "2024-03-20")
    assert net["checked"][1205] and 0 < rec["checked_share"] <= 1 and len(rec["checked_by_hour"]) == 24


def test_share_rule_and_single_epoch():
    st = net_stations(day_drop=-3.0)
    for s in ("S00D", "S01D"):                                       # 2 of 6 sunlit stations do not drop: 67 %
        st[s]["D1"][1200:1212] += 3.0
    rec, _ = B.day_record(st, "2024-03-20")
    assert rec["detections"] == []
    rec, _ = B.day_record(net_stations(day_drop=-3.0, t0=1200, t1=1200), "2024-03-20")   # one epoch only
    assert rec["detections"] == []


def test_runs_merge():
    f = np.zeros(100, bool)
    f[10:12] = True
    f[15:20] = True            # 3 clear epochs after the first run: joined
    f[40] = True               # single epoch: dropped
    f[60:63] = True
    assert B.runs(f) == [(10, 19), (60, 62)]
    assert B.depth_text(-2.34) == "2.3 dB" and "lost" in B.depth_text(-40.0)


def test_station_sets():
    o = B.station_set("O")
    assert len(o) == 17 and "NKLG" in o and all(len(s) == 4 for s in o)
    assert len(B.SET_H) == 46 and len(set(B.SET_H)) == 46
    both = B.station_set("OH")
    assert both[:17] == o and len(both) == len(set(both)) and "MKEA" in both


def test_evaluate_event():
    st = net_stations(day_drop=-3.0)
    rec, net = B.day_record(st, "2024-03-20")
    ev = {"day": "2024-03-20", "class": "strong", "set": "H", "rows": [["0958", "1003", "1010", "SVI", 1415, 60000]],
          "other_rows": []}
    r = B.evaluate_event(ev, rec, net)
    assert r["testable"] and r["detected"] and r["outside"] == []
    assert r["bursts"][0]["sunlit_at_max"] == 6 and r["bursts"][0]["deepest_sunlit_median_db"] < -2.5
    ev["rows"] = [["1500", "1505", "1510", "SVI", 1415, 60000]]
    r = B.evaluate_event(ev, rec, net)
    assert not r["detected"] and len(r["outside"]) == 1
    assert B.window("2005-01-15", ["2227", "2307", "0043"], 0)[1] - B.window("2005-01-15", ["2227", "2307", "0043"], 0)[0] == 8160
    assert B._t("2006-12-06", "U1956") == unix(2006, 12, 6, 19, 56)


def test_summarise_marks():
    def ev(day, cls, st, testable, detected, flux=60000, outside=()):
        return {"day": day, "class": cls, "set": st, "testable": testable, "detected": detected,
                "outside": list(outside),
                "bursts": [{"noaa": ["0100", "0110", "0120", "PAL", 1415, flux], "testable": testable,
                            "detected": detected}]}

    def quiet(day, st, n=0):
        return {"day": day, "set": st, "record": {"detections": [{}] * n}}
    strong = [ev(f"2020-01-0{i}", "strong", "H", True, True) for i in range(1, 6)]
    res = {"events": strong + [ev("2020-02-01", "moderate", "H", True, False, 12000)],
           "quiet": [quiet("2020-03-01", "H"), quiet("2020-03-02", "O")]}
    s = B.summarise(res)
    assert s["verdict"] == "pass" and s["m1_hits"]["detected"] == 5 and s["moderate_days"]["detected"] == 0
    res["events"][0]["bursts"][0]["detected"] = False               # 4 of 5 is exactly 80 %
    assert B.summarise(res)["m1_hits"]["result"] == "pass"
    res["events"][1]["bursts"][0]["detected"] = False               # 3 of 5
    s = B.summarise(res)
    assert s["m1_hits"]["result"] == "fail" and s["verdict"] == "fail" and len(s["m1_hits"]["missed"]) == 2
    res = {"events": strong[:4], "quiet": []}
    for e in strong[:4]:
        e["bursts"][0]["detected"] = True
    assert B.summarise(res)["verdict"] == "inconclusive"            # under 5 testable strong days
    res = {"events": strong, "quiet": [quiet("2020-03-01", "H", 1)]}
    strong[4]["bursts"][0]["detected"] = True
    s = B.summarise(res)
    assert s["m2_false_detections"]["result"] == "fail" and s["verdict"] == "fail"
    res = {"events": strong + [ev("2020-01-09", "strong", "O", True, False)], "quiet": []}
    assert B.summarise(res)["m3_daily_stations"]["result"] == "fail"
    res = {"events": strong + [ev("2020-01-09", "strong", "O", False, False)], "quiet": [quiet("2020-03-02", "O", 2)]}
    assert B.summarise(res)["m3_daily_stations"]["result"] == "fail"
    # a strong day on a published flux with a NOAA row under 50,000 SFU still counts through its own row
    low = ev("2006-12-06", "strong", "H", True, True, 13000)
    assert B.strong_rows(low) == low["bursts"]


def test_published_result_gives_the_published_marks():
    """The marks stated in docs/validation/srb-cn0.md section 5, recomputed from the result file beside it."""
    with open(os.path.join(ROOT, "docs", "validation", "srb-cn0-result.json"), encoding="utf-8") as f:
        res = json.load(f)
    s = B.summarise(res)
    assert res["version"] == "1.0" and s == res["summary"]
    m1, m2, m3 = s["m1_hits"], s["m2_false_detections"], s["m3_daily_stations"]
    assert s["verdict"] == "fail"
    assert (m1["result"], m1["strong_days"], m1["testable"], m1["detected"]) == ("fail", 8, 8, 6)
    assert m1["missed"] == ["2024-10-09", "2025-11-11"] and m1["not_testable"] == []
    assert m2["result"] == "pass" and (m2["quiet_days"], m2["event_days"]) == (21, 21)
    assert not m2["quiet_days_with_detections"] and not m2["event_days_with_detections_outside_noaa_rows"]
    assert m3["result"] == "pass" and (m3["quiet_days"], m3["event_days"]) == (18, 8)
    assert (m3["strong_days"], m3["testable"], m3["detected"]) == (4, 0, 0)       # nothing testable: an empty pass
    assert not m3["quiet_days_with_detections"] and not m3["event_days_with_detections_outside_noaa_rows"]
    assert s["moderate_days"] == {"days": 11, "testable": 11, "detected": 3}


def main():
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in fns:
        fn()
        print("ok", fn.__name__)
    print(f"{len(fns)} tests passed")


if __name__ == "__main__":
    main()
