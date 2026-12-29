"""Offline tests for tools/swx_storm_check.py (were the daily aircraft series different on geomagnetic storm days?).
Synthetic series only, apart from the tests that read the committed plan file and the published result file: no
network, no data/ files. Run as a plain script: python tests/test_swx_storm_check.py"""
import json
import os
import random
import sys
from datetime import date, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import swx_storm_check as S  # noqa: E402

PLAN = json.load(open(S.PLAN, encoding="utf-8"))
CMP, TEST = PLAN["comparison"], PLAN["test"]
FAST = {**TEST, "draws": 2000}
D0 = date(2024, 1, 1)                       # a Monday


def day(k):
    return (D0 + timedelta(days=k)).isoformat()


def series(n_days=420, level=1.0, noise=0.05, weekday=(0, 0, 0, 0, 0, 0.08, 0.04), trend=0.0, seed=1, count=200000):
    """{day: (count, bad)}: a share of `level` percent with a weekday pattern, a slow trend and day-to-day noise."""
    rng = random.Random(seed)
    out = {}
    for k in range(n_days):
        share = level + weekday[k % 7] + trend * k + rng.gauss(0, noise)
        out[day(k)] = (count, max(0, round(count * share / 100)))
    return out


def shift(counts, days, points):
    out = dict(counts)
    for d in days:
        n, bad = out[d]
        out[d] = (n, bad + round(n * points / 100))
    return out


# eight episodes, three of them longer than a day, spread over the series and over the weekdays
STORM = [day(k) for k in (40, 83, 84, 131, 170, 171, 172, 222, 263, 301, 302, 350)]


def test_plan_is_the_frozen_one():
    assert PLAN["name"] == "swx-storm-days check 1.0" and PLAN["written"] == "2026-12-11"
    assert PLAN["span"] == {"from": "2025-10-01", "to": "2026-12-10"}
    assert {k: CMP[k] for k in ("step_days", "window_days", "min_ref_each_side", "buffer_days", "episode_gap_days",
                                "statistic")} == {"step_days": 7, "window_days": 28, "min_ref_each_side": 2,
                                                  "buffer_days": 2, "episode_gap_days": 2, "statistic": "median"}
    assert {k: TEST[k] for k in ("draws", "seed", "alpha", "placebo_window_days")} == {
        "draws": 10000, "seed": 20261211, "alpha": 0.025, "placebo_window_days": 56}
    assert PLAN["minimum_episodes"] == 7
    g = PLAN["gaps"]
    assert sorted(g["drop_days"]) == ["2025-12-31", "2026-05-05", "2026-05-06", "2026-05-07"]
    assert (g["low_count_region"], g["low_count_window_days"], g["low_count_frac"], g["min_count"]) == ("global", 14, 0.7, 50)


def test_plan_lists_and_measures():
    lists = {sl["id"]: sl for sl in PLAN["storm_lists"]}
    assert lists["g3"]["days"] == ["2025-10-02", "2025-11-06", "2025-11-12", "2025-11-13", "2025-12-03", "2026-01-19",
                                   "2026-01-20", "2026-01-21", "2026-03-21", "2026-03-22", "2026-07-04", "2026-10-10"]
    assert lists["g3"]["role"] == "primary" and lists["g3"]["g_min"] == 3
    assert lists["icao_gnss"]["days"] == [] and lists["icao_gnss"]["role"] == "primary"
    assert lists["g2"]["role"] == "reported only" and len(lists["g2"]["days"]) == 33
    assert set(lists["g3"]["days"]) <= set(lists["g2"]["days"])
    assert lists["g2"]["measures"] == ["severe_global", "severe_high_latitude"]
    ms = {m["id"]: m for m in PLAN["measures"]}
    primary = sorted(k for k, m in ms.items() if m["role"] == "primary")
    assert primary == ["loss_global", "loss_high_latitude", "severe_global", "severe_high_latitude"]
    assert all(ms[k]["min_shift"] == 0.1 for k in primary)
    assert all("min_shift" not in m for m in ms.values() if m["role"] != "primary")
    assert PLAN["regions"]["global"] is None and PLAN["regions"]["high_latitude"] == [60.0, 72.0, -30.0, 20.0]
    assert all(m["region"] in PLAN["regions"] and m["data"] in PLAN["data"] for m in ms.values())
    assert PLAN["data"]["severe"]["bad"] == "bad_live" and PLAN["data"]["loss"]["bad"] == "mlat_only"
    for sl in lists.values():
        assert all(PLAN["span"]["from"] <= d <= PLAN["span"]["to"] for d in sl["days"])
        assert all(m in ms for m in sl["measures"])


def test_a_planted_shift_is_found():
    r = S.analyse(shift(series(), STORM, 0.3), STORM, CMP, FAST, 7, min_shift=0.1)
    assert r["verdict"] == S.MOVED, r
    assert r["episodes_used"] == 8 and r["storm_days_used"] == 12
    assert abs(r["statistic"] - 0.3) < 0.06, r["statistic"]
    assert r["p"] <= 0.025 and r["limit"] < 0.1
    assert r["sign"] == {"above": 8, "below": 0, "p": 0.0078}


def test_no_shift_is_not_called():
    r = S.analyse(series(), STORM, CMP, FAST, 7, min_shift=0.1)
    assert r["verdict"] == S.NOT_MOVED, r
    assert r["p"] > 0.025 and abs(r["statistic"]) < r["limit"] < 0.1
    assert "note" not in r and "limit_note" not in r
    # a planted fall is found as well: the test is two-sided
    r = S.analyse(shift(series(), STORM, -0.3), STORM, CMP, FAST, 7, min_shift=0.1)
    assert r["verdict"] == S.MOVED and r["statistic"] < -0.2


def test_a_real_but_small_shift_is_not_a_move():
    r = S.analyse(shift(series(noise=0.004), STORM, 0.05), STORM, CMP, FAST, 7, min_shift=0.1)
    assert r["p"] <= 0.025 and abs(r["statistic"] - 0.05) < 0.02
    assert r["verdict"] == S.NOT_MOVED and r["note"] == "a difference was found, smaller than the mark"


def test_a_noisy_series_says_what_it_could_not_see():
    r = S.analyse(series(noise=0.6), STORM, CMP, FAST, 7, min_shift=0.1)
    assert r["limit"] > 0.1 and r["limit_note"] == "the test could not have seen a shift as small as the mark"


def test_too_few_storm_days():
    few = STORM[:5]                               # days 40, 83, 84, 131, 170: four episodes
    r = S.analyse(shift(series(), few, 0.5), few, CMP, FAST, 7, min_shift=0.1)
    assert r["verdict"] == S.TOO_FEW and r["episodes_used"] == 4 and r["storm_days_used"] == 5
    assert "p" not in r and "statistic" not in r and "limit" not in r
    assert [d["day"] for d in r["days"]] == few and all("difference" in d for d in r["days"])
    none = S.analyse(series(), [], CMP, FAST, 7, min_shift=0.1)
    assert none["verdict"] == S.TOO_FEW and none["episodes_used"] == 0 and none["days"] == []


def test_storm_days_outside_the_series_are_too_few():
    r = S.analyse(series(n_days=60), STORM, CMP, FAST, 7, min_shift=0.1)       # only day 40 is inside
    assert r["verdict"] == S.TOO_FEW
    assert sum(1 for d in r["days"] if d.get("left_out") == "outside the days this series covers") == 11


def test_weekday_pattern_and_trend_cancel():
    # no noise: a weekday pattern and a straight trend leave exactly nothing on the same weekday before and after
    flat = series(noise=0, weekday=(0, 0, 0, 0, 0, 0.5, 0.3), trend=0.001, count=10 ** 9)
    r = S.analyse(flat, STORM, CMP, FAST, 7, min_shift=0.1)
    assert all(abs(d["difference"]) < 1e-4 for d in r["days"]), r["days"]
    # the same days against every day around them would carry the weekday pattern: the reason for the 7-day step
    sat = [day(k) for k in (40, 82, 131, 173, 222, 264, 299, 348) if (k % 7) == 5]
    every = {**CMP, "step_days": 1, "window_days": 14, "min_ref_each_side": 5}
    assert sat and all(d["difference"] > 0.3 for d in S.analyse(flat, sat, every, FAST, 1)["days"])
    assert all(abs(d["difference"]) < 1e-4 for d in S.analyse(flat, sat, CMP, FAST, 1)["days"])


def test_baseline_leaves_out_storm_days_and_their_buffer():
    vals = {o: 1.0 for o in range(100, 200)}
    vals[150 - 7] = 50.0                          # a storm day one week before day 150
    excl = S.excluded_days([150 - 7], 2)
    assert excl == {141, 142, 143, 144, 145}
    assert S.baseline(150, vals, excl, 28, 2, 7) == (1.0, 3, 4)
    assert S.baseline(150, vals, set(), 28, 2, 7)[1:] == (4, 4)
    assert S.baseline(150, vals, set(), 14, 5, 1)[1:] == (14, 14)
    # too few on one side: no baseline, and the counts say which side
    assert S.baseline(107, vals, set(), 28, 2, 7) == (None, 1, 4)
    assert S.baseline(195, vals, set(), 28, 2, 7) == (None, 4, 0)


def test_a_storm_day_at_the_start_of_the_series_is_left_out_by_name():
    days = [day(3)] + STORM
    r = S.analyse(series(), days, CMP, FAST, 7, min_shift=0.1)
    first = r["days"][0]
    assert first["day"] == day(3) and "difference" not in first
    assert first["left_out"] == "fewer than 2 ordinary days to compare with on one side within 28 days"
    assert r["storm_days_listed"] == 13 and r["storm_days_used"] == 12


def test_source_gaps():
    total = {S.d2o(day(k)): 1000 for k in range(60)}
    total[S.d2o(day(30))] = 650                   # under 70% of its neighbours
    total[S.d2o(day(31))] = 720
    assert S.low_count_days(total, 14, 0.7) == {S.d2o(day(30))}
    c = series()
    gap, thin = STORM[0], STORM[4]
    c[thin] = (40, 1)                             # under the 50 aircraft-cell floor
    r = S.analyse(c, STORM, CMP, FAST, 7, min_shift=0.1, drop=[gap], min_count=50)
    left = {d["day"]: d["left_out"] for d in r["days"] if "left_out" in d}
    assert left == {gap: "source gap", thin: "no value that day (no day file, or too few aircraft-cells)"}
    assert r["episodes_used"] == 7 and r["storm_days_used"] == 10       # day 170 leaves a two-day episode
    assert [len(e["days"]) for e in r["episodes"]] == [2, 1, 2, 1, 1, 2, 1]
    # a dropped day is never a comparison day either
    vals = S.usable_values({S.d2o(d): v for d, v in c.items()}, {S.d2o(gap)}, 50)
    assert S.d2o(gap) not in vals and S.d2o(thin) not in vals


def test_episodes():
    o = [S.d2o(d) for d in ("2025-11-06", "2025-11-12", "2025-11-13", "2026-01-19", "2026-01-21", "2026-01-24")]
    eps = S.group_episodes(o, 2)
    assert [[S.o2d(x) for x in e] for e in eps] == [["2025-11-06"], ["2025-11-12", "2025-11-13"],
                                                    ["2026-01-19", "2026-01-21"], ["2026-01-24"]]
    r = S.analyse(shift(series(), STORM, 0.3), STORM, CMP, FAST, 7)
    assert [len(e["days"]) for e in r["episodes"]] == [1, 2, 1, 3, 1, 1, 2, 1]
    assert len(r["without_each_episode"]) == 8 and "verdict" not in r     # no mark, no verdict


def test_sign_test():
    assert S.sign_test([1, 2, 3, 4, 5, 6]) == (6, 0, 0.03125)
    assert S.sign_test([1, 1, 1, -1, -1, -1]) == (3, 3, 1.0)
    assert S.sign_test([1, 1, 1, 1, 1, 1, -1]) == (6, 1, 0.125)
    assert S.sign_test([0, 0]) == (0, 0, None)


def test_same_seed_same_answer():
    c = shift(series(), STORM, 0.02)
    a, b = S.analyse(c, STORM, CMP, FAST, 7, min_shift=0.1), S.analyse(c, STORM, CMP, FAST, 7, min_shift=0.1)
    assert a == b
    other = S.analyse(c, STORM, CMP, {**FAST, "seed": 7}, 6, min_shift=0.1)
    assert other["statistic"] == a["statistic"] and other["verdict"] == a["verdict"]


def test_counts_in_percent_of_baseline():
    c = series()
    fewer = {d: ((int(n * 0.9), bad) if d in STORM else (n, bad)) for d, (n, bad) in c.items()}
    r = S.analyse(fewer, STORM, CMP, FAST, 7, ratio=True)
    assert abs(r["statistic"] + 10.0) < 0.01 and r["unit"] == "percent of the baseline count" and r["p"] <= 0.025


def test_cells_to_regions():
    import h3
    north = h3.latlng_to_cell(65.0, -10.0, 4)     # inside the high-latitude box
    south = h3.latlng_to_cell(40.0, -10.0, 4)
    east = h3.latlng_to_cell(65.0, 25.0, 4)       # same latitudes, east of the box
    got = S.reduce_cells([(north, 10, 2), (south, 100, 1), (east, 7, 7)], {"global": None, "hl": [60.0, 72.0, -30.0, 20.0]})
    assert got == {"global": [117, 10], "hl": [10, 2]}
    raw = json.dumps({"cols": ["h3", "aircraft", "bad_live", "bad_raw"], "cells": [[north, 10, 2, 3], [south, 100, 1, 1]]})
    assert S.map_cells(raw, {"count": "aircraft", "bad": "bad_live"}) == [(north, 10, 2), (south, 100, 1)]


def mini_plan():
    return {"regions": {"global": None, "box": [0, 1, 0, 1]}, "comparison": CMP, "test": FAST, "minimum_episodes": 7,
            "gaps": {"drop_days": {day(200): "gap"}, "low_count_region": "global", "low_count_window_days": 14,
                     "low_count_frac": 0.7, "min_count": 50},
            "measures": [{"id": "a", "data": "x", "region": "global", "role": "primary", "min_shift": 0.1},
                         {"id": "b", "data": "x", "region": "box", "role": "reported only"},
                         {"id": "c", "data": "y", "region": "global", "role": "primary", "min_shift": 0.1}],
            "storm_lists": [{"id": "main", "role": "primary", "days": STORM, "measures": ["a", "b", "c"]},
                            {"id": "wide", "role": "reported only", "days": STORM + [day(380)], "measures": ["a"]},
                            {"id": "empty", "role": "primary", "days": [], "measures": ["a"]}]}


def test_run_plan_and_the_published_series_round_trip():
    plan = mini_plan()
    moved, flat = shift(series(), STORM, 0.3), series(seed=3)
    short = {d: v for d, v in series(seed=5).items() if d >= day(360)}          # a young series: no storm day in it
    sets = {"x": {d: {"regions": {"global": list(moved[d]), "box": list(flat[d])}} for d in moved},
            "y": {d: {"regions": {"global": list(short[d]), "box": [0, 0]}} for d in short}}
    sets["x"][day(100)] = {"missing": True}
    sets["x"][day(250)]["regions"]["global"][0] //= 2                           # a source gap the rule finds
    out = S.run_plan(plan, sets)
    assert out["low_count_days"] == {"x": [day(250)], "y": []}
    got = {(r["list"], r["measure"]): r for r in out["results"]}
    assert sorted(got) == [("empty", "a"), ("main", "a"), ("main", "b"), ("main", "c"), ("wide", "a")]
    assert got[("main", "a")]["verdict"] == S.MOVED and got[("main", "a")]["role"] == "primary"
    assert got[("main", "b")]["role"] == "reported only" and "verdict" not in got[("main", "b")] and "p" in got[("main", "b")]
    assert got[("wide", "a")]["role"] == "reported only" and "mark" not in got[("wide", "a")]
    assert got[("main", "c")]["verdict"] == S.TOO_FEW and got[("main", "c")]["episodes_used"] == 0
    assert got[("empty", "a")]["verdict"] == S.TOO_FEW and got[("empty", "a")]["storm_days_listed"] == 0
    assert abs(got[("main", "a")]["aircraft_cells"]["statistic"]) < 1e-9        # the counts did not change on storm days
    assert "verdict" not in got[("main", "a")]["aircraft_cells"]
    block = S.series_block(plan, sets)
    assert block["x"]["no_file"] == [day(100)] and len(block["x"]["days"]) == 419
    again = S.run_plan(plan, S.sets_from_block(json.loads(json.dumps(block))))
    assert again == out
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:                                  # the result file is valid JSON
        path = os.path.join(tmp, "r.json")
        S.write_result({"plan": "p", **out}, block, path)
        back = json.load(open(path, encoding="utf-8"))
        assert back["series"] == block and back["results"] == json.loads(json.dumps(out["results"]))
        assert len(open(path, encoding="utf-8").read().splitlines()) < 2000


def test_published_result_recomputes_from_its_own_counts():
    """The committed result file: every result follows from the daily counts it carries and the plan."""
    import hashlib
    res = json.load(open(S.RESULT, encoding="utf-8"))
    assert res["plan"] == PLAN["name"]
    assert res["plan_sha256"] == hashlib.sha256(open(S.PLAN, "rb").read().replace(b"\r\n", b"\n")).hexdigest()
    again = S.run_plan(PLAN, S.sets_from_block(res["series"]))
    assert json.loads(json.dumps(again["results"])) == res["results"]
    assert again["low_count_days"] == res["low_count_days"]
    assert all(v["same_as_plan"] for v in res["storm_lists_now"].values())
    got = {(r["list"], r["measure"]): r for r in res["results"]}
    assert len(got) == 11 + 11 + 2
    world, north = got[("g3", "severe_global")], got[("g3", "severe_high_latitude")]
    assert (world["verdict"], world["episodes_used"], world["storm_days_used"]) == (S.NOT_MOVED, 7, 11)
    assert (world["statistic"], world["p"], world["limit"]) == (0.0092, 0.6397, 0.0429)
    assert (north["verdict"], north["episodes_used"], north["storm_days_used"]) == (S.MOVED, 7, 11)
    assert (north["statistic"], north["p"], north["limit"], north["mark"]) == (0.1795, 0.0128, 0.1601, 0.1)
    assert north["limit_note"] == "the test could not have seen a shift as small as the mark"
    assert north["sign"] == {"above": 5, "below": 2, "p": 0.4531}
    # position loss and the ICAO list had no storm day: published as too few, with no number
    for key, r in got.items():
        if key[0] == "icao_gnss" or key[1].startswith("loss_"):
            assert r["verdict"] == S.TOO_FEW and r["episodes_used"] == 0 and "p" not in r, key
    # only the two severe-share series on the G3 list carried a verdict from a test
    assert sorted(k for k, r in got.items() if r.get("verdict") in (S.MOVED, S.NOT_MOVED)) == [
        ("g3", "severe_global"), ("g3", "severe_high_latitude")]


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
    print("all passed")
