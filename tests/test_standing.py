"""Offline tests for tools/standing.py (standing GPS interference). Run as a plain script: python tests/test_standing.py"""
import json
import os
import shutil
import sys
import tempfile

import h3

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import standing as S  # noqa: E402

COLS = ["h3", "aircraft", "bad_live", "bad_raw", "capable", "capable_bad10", "usual", "usual_n"]
DS = [f"2026-10-{d:02d}" for d in range(1, 32)] + [f"2026-11-{d:02d}" for d in range(1, 30)]   # 60 days


def run(ac, pct):
    """One region's totals over DS: aircraft-cells and severe share, each a list over DS or a constant."""
    ac = ac if isinstance(ac, list) else [ac] * len(DS)
    pct = pct if isinstance(pct, list) else [pct] * len(DS)
    return [[a, round(a * p / 100)] for a, p in zip(ac, pct)]


def test_replay_rule():
    """Enter at a 30-day median share of 10%, stay until below 8% (or below 40 aircraft-cells a day); thin regions
    and regions just under the mark are never listed."""
    regions = {"high": run(500, 15), "under": run(500, 9), "thin": run(30, 40),
               "dips": run(500, [12] * 40 + [9] * 20),          # entered at 12%, then 9%: held by the 8% leave mark
               "drops": run(500, [12] * 30 + [3] * 30),        # entered, then 3% for 30 days: left
               "late": run(500, [0] * 30 + [20] * 30),         # 20% from 31 Oct: listed once the median reaches 10%
               "gaps": run([500] * 50 + [20] * 10, 30)}        # 10 thin days of the last 30: 20 still counted
    totals = {d: {r: v[i] for r, v in regions.items()} for i, d in enumerate(DS)}
    hist = S.replay(DS, totals)
    assert sorted(hist) == DS[29:], "one list for every judged day, from the 30th map day"
    st = hist[DS[-1]]
    assert set(st) == {"high", "dips", "late", "gaps"}, st
    assert st["high"]["since_first_read"] and st["high"]["listed_since"] == "2026-10-30", st["high"]
    assert st["high"]["share30_pct"] == 15.0 and st["high"]["aircraft_day"] == 500
    assert not st["late"]["since_first_read"] and st["late"]["listed_since"] == "2026-11-14", st["late"]
    assert st["gaps"]["days_counted"] == 20 and st["gaps"]["aircraft_day"] == 500, st["gaps"]
    assert "drops" in hist["2026-10-30"] and "drops" not in st                     # listed, then left
    assert S.replay(DS[:29], totals) == {}                                          # under 30 days: nothing to judge
    thin = {d: {"x": [500 if i < 45 else 30, 100 if i < 45 else 15]} for i, d in enumerate(DS)}
    assert "x" in S.replay(DS[:55], thin)[DS[54]] and "x" not in S.replay(DS, thin)[DS[-1]]   # 15 thin days: under 20


def test_since_reaches_back():
    """A run that starts after a break dates from the day it came back, however long ago."""
    ds = [f"2025-{m:02d}-{d:02d}" for m in (10, 11, 12) for d in range(1, 29)]       # 84 days
    v = [[400, 80]] * 20 + [[400, 0]] * 30 + [[400, 80]] * 34                     # 20%, a 30-day break, 20% again
    totals = {d: {"r": v[i]} for i, d in enumerate(ds)}
    hist = S.replay(ds, totals)
    last = hist[ds[-1]]["r"]
    assert not last["since_first_read"] and last["listed_since"] == ds[50 + 14], last   # median back to 10% on day 15
    assert "r" not in hist[ds[45]]                                                 # the break left it off the list
    sh, over = S.recent("r", ds, totals)
    assert len(sh) == 30 and over == 30 and sh[-1] == 20.0
    m = S.months("r", ds, totals, hist)
    assert [x[0] for x in m] == ["2025-10", "2025-11", "2025-12"] and m[0][3] == 28, m
    assert m[2][1] == 20.0 and m[2][5] == 20 and m[1][5] == 6, m                   # listed 6 days in Nov, 20 in Dec


def _site(tmp, days):
    """Day maps for `days`: region R at 20% with 100 aircraft-cells a day, region Q quiet."""
    r, q = h3.latlng_to_cell(54.7, 20.5, 2), h3.latlng_to_cell(48.0, 2.0, 2)
    cr, cq = sorted(h3.cell_to_children(r, 4))[0], sorted(h3.cell_to_children(q, 4))[0]
    os.makedirs(os.path.join(tmp, "data", "gnss"), exist_ok=True)
    for d in days:
        json.dump({"cols": COLS, "cells": [[cr, 100, 20, 20, 0, 0, 0, 0], [cq, 300, 0, 0, 0, 0, 0, 0]]},
                  open(os.path.join(tmp, "data", "gnss", f"{d}.json"), "w", encoding="utf-8"))
    return r, q


def test_build_and_cache():
    """build() writes the section and standing.json; a second run reads the kept day totals, not the maps."""
    tmp = tempfile.mkdtemp()
    try:
        r, q = _site(tmp, DS[:40])
        cache = os.path.join(tmp, "cache")
        sec = S.build(tmp, DS[:40], cache)
        assert sec["count"] == 1 and sec["rows"][0]["region"] == r and sec["first_day"] == DS[0], sec
        row = sec["rows"][0]
        assert row["since_first_read"] and row["listed_since"] == DS[29] and row["days_over"] == 30, row
        assert row["window_days"] == 30 and row["series"][-1] == 20.0 and sec["day"] == DS[39]
        out = json.load(open(os.path.join(tmp, "data", "standing.json"), encoding="utf-8"))
        assert out["version"] == "standing/1" and out["first_judged"] == DS[29] and len(out["days"]) == 11, out.keys()
        assert out["days"][DS[39]] == {r: [20.0, DS[29]]} and out["regions"][0]["months"][0][0] == "2026-10"
        kept = os.listdir(os.path.join(cache, "region-days"))
        assert len(kept) == 1, kept                    # identical day maps share one key: the bytes are the key
        os.remove(os.path.join(tmp, "data", "gnss", f"{DS[0]}.json"))
        assert S.build(tmp, DS[:40], cache)["first_day"] == DS[1]                  # a missing map is skipped
        labelled = S.build(tmp, DS[:40], None, row=lambda reg, f: dict(f, region=reg, near="Kaliningrad"))
        assert labelled["rows"][0]["near"] == "Kaliningrad"
        try:
            S.build(tmp, DS[:20], None)
            raise AssertionError("fewer than 30 day maps must raise")
        except ValueError:
            pass
    finally:
        shutil.rmtree(tmp)


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
    print(f"test_standing: {len(tests)} tests passed")


if __name__ == "__main__":
    main()
