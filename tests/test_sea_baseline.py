"""Offline tests for tools/sea_baseline.py (the Sea detector's false-alarm rate on a quiet day): windowing, ship-window
counting, the rate and its interval, column handling, and a synthetic day through the detector. No network, no land
mask. Plain script, as CI runs it."""
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import sea_baseline as B  # noqa: E402

DAY = "2026-06-30"
D0 = 1_782_777_600                       # 2026-06-30T00:00:00Z


def test_window_index():
    assert B.window_index([D0, D0 + 599, D0 + 600, D0 + 86399], D0).tolist() == [0, 0, 1, 143]
    assert B.window_index([D0 - 1, D0 + 86400], D0).tolist() == [-1, -1]           # outside the day
    assert B.window_index([D0 + 3599, D0 + 3600], D0, size=3600).tolist() == [0, 1]


def test_ship_windows():
    m = [1, 1, 1, 2, 2, 3]
    w = [0, 0, 1, 0, 5, -1]                  # ship 1 in windows 0 and 1, ship 2 in 0 and 5, ship 3 outside the day
    assert B.ship_windows(m, w) == 4
    assert B.ship_windows([], []) == 0
    assert B.ship_windows([7], [-1]) == 0


def test_rate():
    assert B.rate_per_1000(3, 3000) == 1.0
    assert B.rate_per_1000(0, 500) == 0.0
    assert B.rate_per_1000(1, 0) is None
    lo, hi = B.wilson_per_1000(0, 1000)
    assert lo == 0.0 and 3.0 < hi < 4.5, (lo, hi)                      # zero hits still bounds the rate
    lo, hi = B.wilson_per_1000(10, 10000)
    assert lo < 1.0 < hi and 0.4 < lo < 0.6 and 1.7 < hi < 2.0, (lo, hi)
    assert B.wilson_per_1000(5, 0) == [None, None]


def test_to_positions():
    nan = float("nan")
    d = {"mmsi": np.array([230000001, nan, 230000002]), "time": np.array([D0, D0, nan]),
         "lat": np.array([40.0, 41.0, 42.0]), "lon": np.array([-70.0, -71.0, -72.0]),
         "sog": np.array([nan, 5.0, 5.0]), "cog": np.array([360.0, 10.0, 10.0]), "heading": np.array([511, 90, 90.0]),
         "type": np.array([70, 70, 70.0])}
    L, meta = B.to_positions(d)
    assert L["mmsi"].tolist() == [230000001]                          # rows without mmsi or time dropped
    assert L["sog"][0] > 102.2 and L["cog"][0] == 360.0 and L["heading"][0] == 511
    assert meta == {230000001: {"type": 70}}


def day_rows():
    """Three windows' worth: a clean cargo ship heard in windows 0-2, a second clean ship in window 1, and a ship whose
    receiver jumps 300 km and reports 80 kn in window 2."""
    rows = []
    for i in range(180):                                               # 30 min at one report each 10 s, 12 kn east
        rows.append([230000001, D0 + 10 * i, 40.0, -70.0 + i * 0.00087, 12.0, 90.0, 90, 70])
    for i in range(60):
        rows.append([230000002, D0 + 600 + 10 * i, 38.0, -74.0 + i * 0.00087, 12.0, 90.0, 90, 70])
    for i in range(20):
        rows.append([273000002, D0 + 1200 + 10 * i, 37.0, -75.0 + i * 0.0008, 12.0, 90.0, 90, 70])
    for i in range(20, 60):
        rows.append([273000002, D0 + 1200 + 10 * i, 34.4, -75.0, 80.0, 10.0, 90, 70])
    a = np.array(rows, dtype=float)
    keys = ("mmsi", "time", "lat", "lon", "sog", "cog", "heading", "type")
    return B.to_positions({k: a[:, i] for i, k in enumerate(keys)})


def test_run():
    L, meta = day_rows()
    rec = B.run(L, meta, DAY, land=None)
    assert rec["windows"] == 144 and rec["windows_with_data"] == 3, rec["windows_with_data"]
    assert rec["ship_windows"] == 5, rec["ship_windows"]               # ship 1 x3, ship 2 x1, spoofed ship x1
    assert rec["ships"] == 3
    assert rec["hits"] == 1, rec["hits_list"]
    assert rec["ships_with_hits"] == 1 and rec["by_class"]["cargo"]["hits"] == 1
    assert rec["rate_per_1000"] == round(1000 / 5, 3)
    h = rec["hits_list"][0]
    assert h["window_start"] == "2026-06-30T00:20:00Z" and h["class"] == "cargo" and h["km"] > 250
    assert "mmsi" not in h and all("2730" not in str(v) for v in h.values())      # no identities in the output


def test_site_summary():
    import json
    import tempfile
    import sea_site
    with tempfile.TemporaryDirectory() as tmp:
        p = os.path.join(tmp, "b.json")
        assert sea_site.baseline(p) is None                            # missing file: no line on the page
        L, meta = day_rows()
        rec = B.run(L, meta, DAY)
        json.dump({**rec, "source": B.SOURCE, "rules_version": "x"}, open(p, "w", encoding="utf-8"))
        out = {**rec, "source": B.SOURCE, "rules_version": "x"}
        B.write(out, p)                                                # one hit per line, same content
        assert json.load(open(p, encoding="utf-8")) == json.loads(json.dumps(out))
        s = sea_site.baseline(p)
        assert s["ship_windows"] == 5 and s["hits"] == 1 and s["rate_per_1000"] == 200.0 and s["licence"] == "CC0 1.0"
        assert s["note"].endswith("docs/validation/sea-baseline.md") and "hits_list" not in s


def test_run_s2_s3_s4():
    """The stale filter runs before the detector, and the S3 and S4 counts come out without identities."""
    L, meta = day_rows()
    rows = []
    for i in range(60):                                                # a moving ship repeating one report (S2)
        rows.append([230000003, D0 + 10 * i, 36.0, -76.0, 12.0, 45.0, 45, 70])
    a = np.array(rows, dtype=float)
    keys = ("mmsi", "time", "lat", "lon", "sog", "cog", "heading", "type")
    L2, m2 = B.to_positions({k: a[:, i] for i, k in enumerate(keys)})
    L = {k: np.concatenate([L[k], L2[k]]) for k in L}
    rec = B.run(L, {**meta, **m2}, DAY, land=None)
    assert rec["stale"]["stale_dropped"] == 59 + 39, rec["stale"]            # and the spoofed ship's 40 fixed reports
    assert rec["hits"] == 1 and rec["ship_windows"] == 6
    assert set(rec["outages"]) >= {"groups", "per_1000", "outage_ships", "silence_only_groups", "groups_list"}
    assert rec["duplication"]["duplicated"] == 0 and rec["duplication"]["duplicated_per_1000"] == 0.0
    assert len(rec["per_window"][0]) == 4 and rec["report_interval_s"]["median"] == 10.0


def main():
    test_window_index()
    test_ship_windows()
    test_rate()
    test_to_positions()
    test_run()
    test_run_s2_s3_s4()
    test_site_summary()
    print("test_sea_baseline: ok")


if __name__ == "__main__":
    main()
