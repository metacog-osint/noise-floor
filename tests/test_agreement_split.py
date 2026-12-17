"""Offline tests for tools/agreement_split.py. Run as a plain script: python tests/test_agreement_split.py"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import agreement_split as S  # noqa: E402


def parent(c):
    return c.split("-")[0]           # synthetic cells "R-n" belong to region "R"


def cells(region, n, start=0):
    return [f"{region}-{i}" for i in range(start, start + n)]


def day(nf_spec, gj_spec):
    """nf_spec: {cell: (aircraft, live, raw, any)}; gj_spec: {cell: (aircraft, bad)}."""
    return S.day_rows(nf_spec, gj_spec, parent)


def test_rows_and_kinds():
    nf, gj = {}, {}
    # region A: GPSJam has 3 high cells where Noisefloor has under 5 aircraft -> kind A
    for c in cells("A", 12):
        nf[c] = (4, 0, 0, 0)
        gj[c] = (10, 3 if c.endswith(("-0", "-1", "-2")) else 0)
    # region B: Noisefloor 2 high, GPSJam 3 -> kind B
    for i, c in enumerate(cells("B", 12)):
        nf[c] = (10, 3 if i < 2 else 0, 3 if i < 2 else 0, None)
        gj[c] = (10, 3 if i < 3 else 0)
    # region C: published reading low, raw at scale -> kind C
    for i, c in enumerate(cells("C", 12)):
        nf[c] = (10, 0, 3 if i < 3 else 0, None)
        gj[c] = (10, 3 if i < 3 else 0)
    # region D: three cells at score 5-10 -> kind D
    for i, c in enumerate(cells("D", 12)):
        nf[c] = (20, 2 if i < 3 else 0, 2 if i < 3 else 0, None)        # 100 * 1 / 20 = 5
        gj[c] = (10, 3 if i < 3 else 0)
    # region E: nothing close -> kind E; region H: a hit
    for i, c in enumerate(cells("E", 12)):
        nf[c] = (10, 0, 0, None)
        gj[c] = (10, 3 if i < 3 else 0)
    for i, c in enumerate(cells("H", 12)):
        nf[c] = (10, 3 if i < 3 else 0, 3 if i < 3 else 0, None)
        gj[c] = (10, 3 if i < 3 else 0)
    rows, any_ok = day(nf, gj)
    assert not any_ok
    assert all(S.scored(rows[r]) for r in "ABCDEH")
    assert [S.miss_kind(rows[r]) for r in "ABCDE"] == ["A", "B", "C", "D", "E"]
    assert S.nf_det(rows["H"]) and S.gj_det(rows["H"])
    assert S.g(rows["A"], "gjh_nf_unscored") == 3 and S.g(rows["A"], "sh_gj_ac") == 0   # 4 aircraft: not shared
    assert S.g(rows["H"], "sh_nf_ac") == 120 and S.g(rows["H"], "sh_gj_bad") == 9


def test_report_split_and_bands():
    nf, gj = {}, {}
    for i, c in enumerate(cells("R", 12)):
        nf[c] = (10, 3 if i < 3 else 0, 3 if i < 3 else 0, 3 if i < 3 else 0)
        gj[c] = (10, 3 if i < 3 else 0)
    hit = day(nf, gj)
    nf2 = {c: (10, 0, 0, 3 if i < 3 else 0) for i, c in enumerate(cells("R", 12))}
    miss = day(nf2, gj)
    assert miss[1] is True
    days = {"2026-07-01": hit, "2026-07-02": hit, "2026-08-01": miss, "2026-08-02": hit}
    rep = S.report(days, latlng=lambda r: (59.0, 25.0))
    jul, aug = rep["months"]
    assert jul["hit_rate"] == 1.0 and aug["hit_rate"] == 0.5
    assert jul["by_strength"]["3-4"] == {"region_days": 2, "hit_rate": 1.0}
    assert aug["hit_rate_from_mix_alone"] == 1.0                          # same band, base rate 1.0
    assert aug["misses_by_kind"]["E"] == 1
    assert aug["misses_on_bad_any_days"] == {"misses": 1, "bad_any_detects": 1, "bad_raw_detects": 0}
    assert aug["readings"]["bad_any"]["hit_rate"] == 1.0
    assert aug["baltic"]["hits"] == 1 and aug["baltic"]["misses"] == 1
    top = rep["regions"]["largest_rise"][0]
    assert top["h3_2"] == "R" and top["misses_per_30d"][0] == 0.0 and top["misses_per_30d"][1] == 15.0
    assert rep["days"] == {"before": 2, "after": 2}


def test_band():
    assert [S.band(n) for n in (3, 4, 5, 9, 10, 40)] == ["3-4", "3-4", "5-9", "5-9", "10+", "10+"]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
