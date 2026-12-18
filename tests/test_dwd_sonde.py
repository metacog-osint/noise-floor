"""Offline tests for tools/dwd_sonde.py: the folder listing, nominal time, eligibility, wind lost and wind gaps,
position jumps, one record per launch and the day file. No network and no ecCodes."""
import gzip
import json
import math
import os
import sys
import tempfile
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import dwd_sonde as D  # noqa: E402


def pressure(z):
    """ISA pressure (Pa) for a height (m), the inverse of D.std_height."""
    if z <= 11000:
        return 101325 * (1 - z / 44330.8) ** (1 / 0.190263)
    return 22632 * math.exp(-(z - 11000) / 6341.6)


def sounding(n=3000, rate=5.0, wind_until=None, wind_from=None, pos_until=None, tracking=8, desc=(309052,),
             jump_at=None, station=(12, 374), launch=(2026, 12, 16, 23, 16), times=True):
    """A climb of n one-second levels at rate m/s, drifting east at 10 m/s. Wind (and position) missing above
    wind_until m, or between wind_until and wind_from m when wind_from is given."""
    rec = {"desc": list(desc), "block": station[0], "number": station[1], "sonde_type": 123, "tracking": tracking,
           "termination": 1, "year": launch[0], "month": launch[1], "day": launch[2], "hour": launch[3],
           "minute": launch[4], "second": 0, "lat": 52.4, "lon": 20.96, "elevation": 96}
    cols = {k: [] for k in D.LEVEL_KEYS}
    c = math.cos(math.radians(52.4))
    for i in range(n):
        z = 100 + rate * i
        lost = wind_until is not None and z > wind_until and (wind_from is None or z < wind_from)
        cols["t"].append(i if times else None)
        cols["p"].append(pressure(z))
        cols["z"].append(z)
        cols["T"].append(15 - 0.0065 * min(z, 11000))
        cols["ws"].append(None if lost else 10.0)
        cols["wd"].append(None if lost else 270)
        east = 10.0 * i + (200000 if jump_at is not None and i >= jump_at else 0)
        nopos = lost if pos_until is None else z > pos_until
        cols["dlat"].append(None if nopos else 0.0)
        cols["dlon"].append(None if nopos else east / (111195.0 * c))
    rec.update(cols)
    return rec


def test_listing():
    html = ('<a href="Z__C_EDZW_20261217000103_bda01%2Ctemp_bufr_999999_999999__MW_495.bin">x</a>\n'
            '<a href="Z__C_EDZW_latest_bda01%2Ctemp_bufr_999999_999999__MW_XXX.bin">x</a>')
    got = D.listing(html)
    assert got == [("Z__C_EDZW_20261217000103_bda01%2Ctemp_bufr_999999_999999__MW_495.bin", "20261217000103")]
    assert D.local_name(got[0][0]) == "Z__C_EDZW_20261217000103_bda01,temp_bufr_999999_999999__MW_495.bin"


def test_nominal():
    t = datetime(2026, 12, 16, 23, 16, tzinfo=timezone.utc)
    assert D.nominal(t) == datetime(2026, 12, 17, 0, 0, tzinfo=timezone.utc)
    assert D.nominal(datetime(2026, 12, 17, 11, 30, tzinfo=timezone.utc)).hour == 12
    assert D.nominal(datetime(2026, 12, 17, 10, 30, tzinfo=timezone.utc)).hour == 6


def test_std_height():
    assert abs(D.std_height(101325)) < 1
    assert abs(D.std_height(22632) - 11000) < 2
    assert abs(D.std_height(pressure(20000)) - 20000) < 2
    assert D.std_height(None) is None and D.std_height(0) is None


def test_clean_sounding():
    s = D.summarise(sounding())
    assert s["eligible"] and s["wind_lost"] is None and s["wind_gap"] is None and s["jumps"] is None
    assert s["station"] == "12374" and s["sounding"] == "2026-12-17 00Z"
    assert s["top_km"] == s["wind_top_km"] == 15.1


def test_wind_lost():
    # Legionowo, 17 Dec 2026 00Z: wind and position stop at 6.5 km, temperature goes on to 31 km
    s = D.summarise(sounding(n=6200, wind_until=6500))
    w = s["wind_lost"]
    assert s["eligible"] and w and abs(w["at_km"] - 6.5) < 0.01 and abs(w["below_top_km"] - 24.59) < 0.01
    assert 440 < w["at_hpa"] < 450 and w["time_s"] == 1280
    assert s["levels_with_position"] < s["levels"]


def test_wind_lost_needs_2km():
    s = D.summarise(sounding(n=6200, wind_until=29500))       # stops 1.6 km below the top: burst-like, not flagged
    assert s["wind_lost"] is None
    s = D.summarise(sounding(n=6200, wind_until=28000))       # 3.1 km below the top
    assert s["wind_lost"] and s["wind_lost"]["below_top_km"] == 3.1


def test_wind_gap():
    s = D.summarise(sounding(n=6200, wind_until=19000, wind_from=22000))
    assert s["wind_lost"] is None
    assert s["wind_gap"] == {"from_km": 19.0, "to_km": 22.0}
    s = D.summarise(sounding(n=6200, wind_until=19000, wind_from=20500))   # 1.5 km: not a gap
    assert s["wind_gap"] is None


def test_not_eligible():
    radar = D.summarise(sounding(n=6200, wind_until=6500, tracking=3))
    assert not radar["eligible"] and radar["why_not"] == "not GNSS-tracked" and radar["wind_lost"] is None
    temp = D.summarise(sounding(n=40, rate=400))                 # a converted TEMP: tens of levels
    assert temp["why_not"] == "low resolution (converted TEMP)"
    notime = D.summarise(sounding(times=False))
    assert notime["why_not"] == "low resolution (converted TEMP)"
    other = D.summarise(sounding(desc=(301128, 309050)))
    assert other["why_not"] == "template not 3 09 052/057"
    assert D.summarise(dict(sounding(), block=None)) is None
    assert D.summarise(dict(sounding(), hour=None)) is None


def test_jumps():
    # Leba, 17 Dec 2026 00Z: positions carried on after the wind stopped, then sat ~150 km east
    s = D.summarise(sounding(n=3000, jump_at=1500, wind_until=2900, pos_until=99999))
    j = s["jumps"]
    assert j and j["steps"] >= 1 and j["max_ms"] > 150 and j["farthest_km"] > 200
    assert D.summarise(sounding())["jumps"] is None


def test_fill_values_and_single_glitch():
    rec = sounding(n=3000)
    rec["dlat"][-1], rec["dlon"][-1] = -90.0, -180.0          # a fill value on the last level (seen at 42111)
    s = D.summarise(rec)
    assert s["jumps"] is None
    assert D.position_jumps(D.levels(rec), 52.4)["fill_values"] == 1
    rec = sounding(n=3000)
    rec["dlon"][1500] += 0.05                                   # one bad level: two fast steps, not a moved position
    assert D.summarise(rec)["jumps"] is None


def test_descent_left_out():
    assert D.summarise(sounding(desc=(309056,))) is None


def test_appended_levels_skipped():
    rec = sounding(n=3000)
    # a significant level appended at the end with an earlier time and a far position (as some centres send)
    for k in D.LEVEL_KEYS:
        rec[k] = rec[k] + [rec[k][100]]
    rec["dlon"][-1] = 3.0
    assert D.summarise(rec)["jumps"] is None


def test_best_per_launch_and_day():
    a = D.summarise(sounding(n=1000))
    b = D.summarise(sounding(n=3000))
    other = D.summarise(sounding(n=3000, station=(2, 963), launch=(2026, 12, 17, 11, 30)))
    got = D.best_per_launch([a, b, other])
    assert [r["station"] for r in got] == ["02963", "12374"] and got[1]["levels"] == 3000
    with tempfile.TemporaryDirectory() as d:
        with gzip.open(os.path.join(d, "Z__C_EDZW_20261217010000_x.bin.jsonl.gz"), "wt") as f:
            for rec in (sounding(n=1000), sounding(n=6200, wind_until=6500),
                        sounding(station=(2, 963), launch=(2026, 12, 17, 11, 30)),
                        sounding(station=(3, 808), launch=(2026, 12, 17, 23, 15))):  # next day's 00Z
                f.write(json.dumps(rec) + "\n")
        doc = D.run_day("2026-12-17", d, {"12374": "Legionowo"}, log=lambda *_: None)
    assert doc["version"] == "wmo-sonde-1" and doc["licence"] == "CC BY 4.0" and "DWD" in doc["credit"]
    assert doc["counts"]["soundings"] == 2 and doc["counts"]["wind_lost"] == 1 and doc["counts"]["eligible"] == 2
    leg = [s for s in doc["soundings"] if s["station"] == "12374"][0]
    assert leg["name"] == "Legionowo" and leg["wind_lost"]["at_km"] == 6.5


def test_fetch_window():
    assert D.fetch_window("2026-12-17") == ("2026121622", "2026121803")
    assert D.in_window("20261216221500", "2026121622", "2026121803")
    assert not D.in_window("20261216215900", "2026121622", "2026121803")
    assert D.in_window("20261218025959", "2026121622", "2026121803")
    assert not D.in_window("20261218030000", "2026121622", "2026121803")
    assert D.in_window("20261217000000") and D.in_window("20261217000000", "20261217")


def test_main_gate_and_upload():
    calls = {"fetch": [], "upload": []}
    saved = D.published, D.upload, D.fetch
    with tempfile.TemporaryDirectory() as d:
        cache, out = os.path.join(d, "cache"), os.path.join(d, "out")
        os.makedirs(cache)
        with gzip.open(os.path.join(cache, "Z__C_EDZW_20261217010000_x.bin.jsonl.gz"), "wt") as f:
            f.write(json.dumps(sounding(n=6200, wind_until=6500)) + "\n")
        try:
            D.published = lambda name: {"day": name[:10]} if name.startswith("2026-12-16") else None
            D.upload = lambda path: calls["upload"].append(os.path.basename(path))
            D.fetch = lambda *a, **k: calls["fetch"].append(a[3:5]) or 0
            rc = D.main(["day", "2026-12-16:2026-12-18", "--fetch", "--upload", "--cache", cache, "--out", out])
        finally:
            D.published, D.upload, D.fetch = saved
        assert calls["fetch"] == [("2026121622", "2026121803"), ("2026121722", "2026121903")]   # 16 Dec is published
        assert calls["upload"] == ["2026-12-17.wmo-sonde.json"]
        assert rc == 1                                                     # 18 Dec has no soundings: a failed day
        assert os.listdir(out) == ["2026-12-17.wmo-sonde.json"]


def test_days_from():
    from datetime import date
    assert D.days_from([], date(2026, 12, 18)) == ["2026-12-17"]
    assert D.days_from(["2026-12-16:2026-12-17"], date(2026, 12, 18)) == ["2026-12-16", "2026-12-17"]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
