"""Tests for tools/emitter_catalog.py on a synthetic grid (no positions from real data)."""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import emitter_catalog as ec  # noqa: E402


def grid():
    lat = np.repeat(np.linspace(84.0, -84.0, ec.NROWS)[:, None], ec.NCOLS, 1)
    lon = np.repeat(((np.arange(ec.NCOLS) + 0.5) * 360.0 / ec.NCOLS - 180.0)[None, :], ec.NROWS, 0)
    return lat, lon


def synthetic(cells, days=21, hit_every=1, base=0.02, lit=0.9):
    """Background share `base` everywhere; `cells` lit at `lit` on every `hit_every`-th day."""
    looks = np.full((days, ec.NROWS, ec.NCOLS), 20, np.int32)
    det = np.full_like(looks, int(round(20 * base)))
    for i in range(days):
        if i % hit_every == 0:
            for r, c in cells:
                det[i, r, c] = int(round(20 * lit))
    names = [f"2026-11-{d:02d}" for d in range(1, days + 1)]
    return names, looks, det


def test_corner_fix_four_equal_cells():
    lat, lon = grid()
    cells = [(200, 500), (200, 501), (201, 500), (201, 501)]
    days, looks, det = synthetic(cells)
    cands = ec.smap_candidates(days, looks, det, lat, lon)
    assert len(cands) == 1, cands
    c = cands[0]
    clat = (lat[200, 500] + lat[201, 500]) / 2
    clon = (lon[200, 500] + lon[200, 501]) / 2
    assert ec.km(c["lat"], c["lon"], clat, clon) < 1.0, (c, clat, clon)
    assert ec.km(*c["centre"], clat, clon) > 10.0      # the baseline is a cell centre, not the corner
    assert len(c["days_hit"]) == 21
    assert ec.smap_grade(c) == "C3"                     # repeats, quiet ring, fix passed its test
    assert ec.smap_pattern(c) == "steady"


def test_lone_cell_fix_is_its_centre_and_intermittent():
    lat, lon = grid()
    days, looks, det = synthetic([(150, 300)], hit_every=3)
    cands = ec.smap_candidates(days, looks, det, lat, lon)
    assert len(cands) == 1
    c = cands[0]
    assert ec.km(c["lat"], c["lon"], lat[150, 300], lon[150, 300]) < 0.5
    assert ec.smap_pattern(c) == "intermittent"


def test_busy_ring_is_not_c3_and_quiet_rule_holds():
    c = {"days_hit": ["2026-11-02", "2026-11-05", "2026-11-12"], "ring": 0.2}
    assert ec.smap_grade(c) == "C2"
    c["ring"] = 0.01
    assert ec.smap_grade(c) == "C3"
    c["days_hit"] = ["2026-11-02", "2026-11-03", "2026-11-04"]   # one ISO week only
    assert ec.smap_grade(c) == "C1"


def test_no_candidate_below_rule():
    lat, lon = grid()
    days, looks, det = synthetic([(100, 100)], lit=0.2)
    assert ec.smap_candidates(days, looks, det, lat, lon) == []


def test_merge_two_sensors_one_band():
    a = ec.row(10.0, 20.0, 25.0, "l", "smap-corner", "C2")
    b = ec.row(10.1, 20.05, 24.0, "l", "nisar", "C2")
    v = ec.row(10.0, 20.0, 5.0, "vhf", "claim", "C0")
    far = ec.row(12.0, 20.0, 25.0, "l", "nisar", "C1")
    out = ec.merge([a, b, v, far])
    assert len(out) == 3
    m = [r for r in out if r["band"] == "l" and len(r["methods"]) == 2][0]
    assert m["place_grade"] == "C3" and m["methods"] == ["nisar", "smap-corner"]
    assert m["err_km"] == 24.0
    assert [r for r in out if r["band"] == "vhf"][0]["place_grade"] == "C0"


def test_merge_same_sensor_stays_c2_and_seed_keeps_place():
    s = ec.row(10.0, 20.0, 25.0, "l", "smap-corner", "C2")
    s["seed"] = True
    c = ec.row(10.02, 20.02, 20.0, "l", "smap-corner", "C2")
    out = ec.merge([c, s])
    assert len(out) == 1 and out[0]["place_grade"] == "C2"
    assert (out[0]["lat"], out[0]["lon"]) == (10.0, 20.0)
    assert "seed" not in out[0] and out[0]["id"]


def test_known_answer_scoring():
    sites = [{"id": f"s{i}", "lat": 60.0 + i, "lon": -100.0} for i in range(10)]
    cands = [{"lat": s["lat"] + 0.05, "lon": s["lon"], "centre": [s["lat"] + 0.3, s["lon"]], "err_km": 30.0,
              "share": 0.9, "ring": 0.01} for s in sites[:9]]
    res = ec.test_corner(cands, sites)
    assert res["found"] == 9 and res["verdicts"] == {"K1": "holds", "K2": "holds", "K3": "holds", "K4": "holds"}
    assert res["passed"]
    res = ec.test_corner(cands[:3], sites)
    assert res["verdicts"]["K1"] == "fails" and not res["passed"]


def test_osm_match_radius():
    r = ec.row(10.0, 20.0, 5.0, "l", "smap-corner", "C2")
    radars = [(10.1, 20.0, "node/1", "a", {}), (10.3, 20.0, "node/2", "b", {})]
    got = ec.osm_match(r, radars)
    assert [g["ref"] for g in got] == ["node/1"]



def test_s1_run_rows_grade_and_error():
    import json
    import tempfile
    d = {"area": "t", "first_seen": "2026-07-20T03:22:15Z", "last_seen": "2026-10-19T03:22:15Z",
         "fixes": [{"lat": 10.0, "lon": 20.0, "err_km": 14.2, "passes": 5, "geoms_hit": ["44A", "51D"],
                    "geoms_cover": ["44A", "51D"]},
                   {"lat": 11.0, "lon": 20.0, "err_km": 30.0, "passes": 3, "geoms_hit": ["44A"],
                    "geoms_cover": ["44A", "51D"]}]}
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "runs.json")
        json.dump(d, open(p, "w"))
        rows = ec.s1_run_rows([p])
    assert [r["place_grade"] for r in rows] == ["C2", "C1"]       # no C3 until a same-time test passes
    assert rows[0]["err_km"] == 14.2 and rows[0]["methods"] == ["s1-run"] and rows[0]["band"] == "c"
    assert rows[0]["first_seen"] == "2026-07-20"


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f()
    print("ok")
