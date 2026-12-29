"""Offline tests for tools/agreement.py (Noisefloor against GPSJam). Run as a plain script: python tests/test_agreement.py"""
import gzip
import json
import os
import shutil
import sys
import tempfile
from datetime import datetime, timezone

import h3

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import agreement as A  # noqa: E402

COLS = ["h3", "aircraft", "bad_live", "bad_raw", "capable", "capable_bad10", "bad_any"]
GJ_HEAD = "hex,count_good_aircraft,count_bad_aircraft\n"


def kids(region, k):
    return sorted(h3.cell_to_children(region, 4))[:k]


def nf_map(day, cells):
    """cells: [(h3, aircraft, bad_live, bad_any)]"""
    return {"day": day, "cols": COLS, "cells": [[c, a, b, b, a, 0, y] for c, a, b, y in cells]}


def gj_csv(cells):
    """cells: [(h3, aircraft, bad)]"""
    return GJ_HEAD + "".join(f"{c},{a - b},{b}\n" for c, a, b in cells)


def test_score_and_level():
    assert A.score(5, 2) == 20.0 and A.level(20.0) == 2
    assert A.score(10, 2) == 10.0 and A.level(10.0) == 2          # 10 is high (the map's rule)
    assert A.level(9.99) == 1 and A.level(2.0) == 1 and A.level(1.99) == 0
    assert A.score(50, 1) == 0.0 and A.score(0, 0) == 0.0


def test_read_gpsjam():
    g = A.read_gpsjam(GJ_HEAD + "a,1,0\nb,2,1\nc,10,0\n")
    assert g == {"b": (3, 1), "c": (10, 0)}                     # under 3 aircraft dropped
    assert A.read_gpsjam("") is None and A.read_gpsjam("\n") is None    # an empty file is a missing day
    try:
        A.read_gpsjam("x,y,z\n")
        raise AssertionError("bad header accepted")
    except ValueError:
        pass
    assert A.read_gpsjam(A.reduce_gpsjam(GJ_HEAD + "a,1,0\nb,2,1\nc,10,0\n")) == g
    raw = (GJ_HEAD + "b,2,1\n").encode()
    assert A.as_text(gzip.compress(raw)) == A.as_text(raw) == raw.decode()


def test_contingency():
    hit, fa, cov, quiet = (h3.latlng_to_cell(lat, 20.0, 2) for lat in (40.0, 50.0, 60.0, 30.0))
    nf, gj = [], []
    # hit: both cover with 12 cells, 3 high in each
    for i, c in enumerate(kids(hit, 12)):
        nf.append((c, 10, 3 if i < 3 else 0, 3 if i < 3 else 0))
        gj.append((c, 10, 3 if i < 3 else 0))
    # false alarm: NF 3 high on live; GPSJam none high (1 bad of 20 scores 0)
    for i, c in enumerate(kids(fa, 12)):
        nf.append((c, 10, 3 if i < 3 else 0, 3 if i < 3 else 0))
        gj.append((c, 20, 1))
    # coverage miss: GPSJam detects, NF covers only 9 cells
    for i, c in enumerate(kids(cov, 12)):
        gj.append((c, 10, 3 if i < 3 else 0))
        if i < 9:
            nf.append((c, 10, 0, 0))
    # neither, and bad_any catches what bad_live misses
    for i, c in enumerate(kids(quiet, 12)):
        nf.append((c, 10, 0, 3 if i < 3 else 0))
        gj.append((c, 10, 0))
    rows, matrix, any_ok = A.day_rows(A.read_map(nf_map("2026-01-01", nf)), A.read_gpsjam(gj_csv(gj)))
    assert any_ok
    t = A.tally({"2026-01-01": (rows, matrix, any_ok)})
    assert (t["scored"], t["hits"], t["false_alarms"], t["misses"], t["neither"]) == (3, 1, 1, 0, 1), t
    assert t["coverage_misses"] == 1
    assert t["any"]["false_alarms"] == 2                         # fa and quiet on bad_any
    r = A.rates(t)
    assert r["hit_rate"] == 1.0 and r["false_alarm_ratio"] == 0.5 and r["false_alarm_rate"] == 0.5
    # levels over the 36 shared cells (cov's 9 shared cells too)
    assert sum(map(sum, matrix)) == 45
    assert matrix[2][2] == 3 and matrix[2][0] == 3 and matrix[0][2] == 3
    s = A.summary(t)
    assert s["region_days"]["coverage_misses"] == 1 and s["levels"]["cells"] == 45


def test_kappa():
    assert A.kappa_linear([[5, 0, 0], [0, 5, 0], [0, 0, 5]]) == 1.0
    assert A.kappa_linear([[0] * 3] * 3) is None
    k = A.kappa_linear([[10, 2, 0], [3, 5, 2], [0, 1, 7]])
    # by hand: po = (22 + 0.5*8)/30; rows .4 .333 .267, cols .433 .267 .3
    rs, cs = [12 / 30, 10 / 30, 8 / 30], [13 / 30, 8 / 30, 9 / 30]
    w = [[1, .5, 0], [.5, 1, .5], [0, .5, 1]]
    pe = sum(w[i][j] * rs[i] * cs[j] for i in range(3) for j in range(3))
    po = (22 + 0.5 * 8) / 30
    assert abs(k - (po - pe) / (1 - pe)) < 1e-12


def test_explain():
    g = {"days_gj_cov": 100, "days_scored": 30, "nf_cells": 400, "gj_cells": 2000, "sh": [100, 5, 20, 300, 60],
         "sha": [100, 5, 20, 300, 60],
         "hits": 0, "false_alarms": 0, "misses": 0, "neither": 30, "any_days": 30}
    why = A.explain(g)
    assert why[0].startswith("feeder coverage") and why[1].startswith("fewer aircraft") and len(why) == 3, why
    assert why[2].startswith("method, the 50% rule")          # live 0.25, any 1.0
    g2 = dict(g, nf_cells=2000, days_scored=100, sh=[300, 120, 120, 300, 60], sha=[300, 120, 120, 300, 60])
    assert A.explain(g2) == ["not known (altitude and aircraft mix are untested: neither daily file carries them)"]


def test_passes():
    t = {"hits": 6999, "misses": 3001, "false_alarms": 31, "matrix": [[0] * 3 for _ in range(3)]}
    p = A.passes(t)                     # 0.6999 rounds to 0.700 but fails: judged unrounded
    assert p["hit_rate"]["value"] == 0.7 and p["hit_rate"]["result"] == "fail"
    assert p["false_alarm_ratio"]["result"] == "pass" and p["kappa_linear"]["result"] is None
    assert A.passes(dict(t, hits=7000, misses=3000))["hit_rate"]["result"] == "pass"


def _region_day(region, nf_high, gj_high):
    nf, gj = [], []
    for i, c in enumerate(kids(region, 12)):
        nf.append((c, 10, 3 if i < nf_high else 0, 3 if i < nf_high else 0))
        gj.append((c, 10, 3 if i < gj_high else 0))
    return nf, gj


def test_run_site():
    tmp = tempfile.mkdtemp()
    try:
        rel, site, cache = (os.path.join(tmp, n) for n in ("rel", "site", "cache"))
        os.makedirs(rel)
        os.makedirs(os.path.join(site, "data"))
        region = h3.latlng_to_cell(56.0, 24.0, 2)
        posted = {}
        for d, (n, g) in {"2025-09-30": (3, 3), "2026-01-30": (3, 3), "2026-01-31": (0, 3), "2026-02-01": (3, 0),
                          "2026-02-02": (3, 3)}.items():   # no Noisefloor file 1 Oct 2025 - 29 Jan 2026
            nf, gj = _region_day(region, n, g)
            with open(os.path.join(rel, f"{d}.map.json"), "w") as f:
                json.dump(nf_map(d, nf), f)
            if d != "2026-02-02":
                posted[d] = gj_csv(gj)
        calls = []

        def fetch(d):
            calls.append(d)
            return posted.get(d)

        now = datetime(2026, 2, 20, tzinfo=timezone.utc)
        idx = A.run_site(rel, site, cache, fetch=fetch, now=now)
        assert calls == ["2026-02-02", "2026-02-01", "2026-01-31", "2026-01-30"], calls   # before FIRST_DAY skipped
        c = idx["all"]["region_days"]
        assert (c["hits"], c["misses"], c["false_alarms"]) == (1, 1, 1), c
        out = os.path.join(site, "data", "agreement")
        assert len(os.listdir(out)) == 6 and "2025-10.json" in os.listdir(out)   # Oct 2025 - Feb 2026, index
        assert json.load(open(os.path.join(out, "2025-12.json")))["days_missing"]["2025-12-31"] == "no Noisefloor file"
        feb = json.load(open(os.path.join(out, "2026-02.json")))
        assert feb["days_missing"] == {"2026-02-02": "not posted by GPSJam"} and feb["days_scored"] == ["2026-02-01"]
        assert feb["credit"].startswith("Comparison: GPSJam") and "count_good" not in json.dumps(feb)
        assert idx["line"].startswith("Outside check, GPSJam, 30 Jan 2026 to 1 Feb 2026: Noisefloor had 1 of GPSJam's 2")
        assert os.path.exists(os.path.join(cache, "agreement-gpsjam", "2026-02-02.none"))
        raw = open(os.path.join(cache, "agreement-gpsjam", "2026-01-30.csv.gz"), "rb").read()
        assert gzip.decompress(raw).decode().startswith("hex,")
        # second run: everything from the cache, the unposted day not asked again
        calls.clear()
        idx2 = A.run_site(rel, site, cache, fetch=fetch, now=now)
        assert calls == [] and idx2["all"] == idx["all"]
        # the newest day (today) is never fetched; the cap holds
        calls.clear()
        shutil.rmtree(cache)
        old = A.MAX_FETCH
        A.MAX_FETCH = 2
        try:
            idx3 = A.run_site(rel, site, cache, fetch=fetch, now=datetime(2026, 2, 2, 12, tzinfo=timezone.utc))
        finally:
            A.MAX_FETCH = old
        assert calls == ["2026-02-01", "2026-01-31"], calls
        assert idx3["days_missing"] == 2 + 121
        # the board quotes the line (COP reads it as the lane's outside check)
        import board
        oc = board.outside_check(site)
        assert oc["source"] == "GPSJam" and oc["line"] == idx3["line"] and oc["last_day"] == "2026-02-01"
        assert (oc["all"]["misses"], oc["all"]["false_alarms"]) == (1, 1) and set(oc["pass_marks"]) == {"hit_rate", "false_alarm_ratio", "kappa_linear"}
        os.remove(os.path.join(site, "data", "agreement", "index.json"))
        assert board.outside_check(site) is None
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
