"""Tests for tools/s1_runs.py on synthetic passes (no positions from real data)."""
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import s1_runs as sr  # noqa: E402

LAT0, LON0 = 10.0, 20.0
BURST_DEG = 0.18        # ~20 km along track
SWATH_DEG = 0.8         # ~85 km across track


def iso(t):
    s = 1_700_000_000 + t
    import datetime as dt
    return dt.datetime.fromtimestamp(s, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def pass_rows(pid, rel, direction, heading_deg, offset_deg, emitter, n_bursts=24, hit_bursts=2.2, t0=0.0):
    """One pass of 3 subswaths. Along-track unit vector from heading; across track to the right.

    The emitter lights the subswath containing it, on bursts whose centre lies within hit_bursts of it along track,
    with affected lines falling off with distance."""
    h = math.radians(heading_deg)
    ua = (math.cos(h), math.sin(h))                  # (dlat, dlon) along track
    uc = (-math.sin(h), math.cos(h))                 # across track (east-ish for a northbound pass)
    rows = []
    elat, elon = emitter
    # emitter's along/across coordinates relative to the pass origin
    dy, dx = elat - LAT0, elon - LON0
    ea = dy * ua[0] + dx * ua[1]
    ec = dy * uc[0] + dx * uc[1] - offset_deg
    for sw in range(3):
        c0, c1 = sw * SWATH_DEG - 1.2, (sw + 1) * SWATH_DEG - 1.2
        for k in range(n_bursts):
            a0, a1 = (k - n_bursts / 2) * BURST_DEG, (k + 1 - n_bursts / 2) * BURST_DEG

            def pt(a, c):
                c = c + offset_deg
                return [LAT0 + a * ua[0] + c * uc[0], LON0 + a * ua[1] + c * uc[1]]
            poly = [pt(a0, c0), pt(a0, c1), pt(a1, c1), pt(a1, c0)]
            ctr = (a0 + a1) / 2
            dist = abs(ctr - ea) / BURST_DEG
            lit = c0 <= ec < c1 and dist < hit_bursts
            td = max(0.0, 80.0 * (1 - dist / hit_bursts)) if lit else 0.0
            rows.append({"pass": pid, "rel_orbit": rel, "direction": direction, "swath": "IW%d" % (sw + 1),
                         "pol": "VV", "t0": iso(t0 + k * 2.758), "td_lines_pct": td if td >= 10 else 2.0,
                         "pers_blocks_pct": 0.0, "poly": poly,
                         "lat": sum(p[0] for p in poly) / 4, "lon": sum(p[1] for p in poly) / 4})
    return rows


def scene(emitter, extra=()):
    rows = []
    geoms = [(44, "ascending", -12.0, 0.0), (51, "descending", 192.0, 0.3), (117, "ascending", -12.0, 0.6),
             (153, "descending", 192.0, -0.4)]
    for gi, (rel, d, hd, off) in enumerate(geoms):
        for rep in range(3):
            rows += pass_rows("P%d_%d" % (rel, rep), rel, d, hd, off, emitter, t0=gi * 1e5 + rep * 1e6)
    return rows


def test_runs_found_per_pass():
    em = (10.05, 20.1)
    rows = scene(em)
    runs = sr.find_runs(rows)
    assert len(runs) == 12, len(runs)                      # one run per pass
    for r in runs:
        assert r["n"] >= 2
        assert sr.km(r["centre"][0], r["centre"][1], *em) < 60.0, r


def test_crossing_finds_the_emitter_within_its_error():
    em = (10.05, 20.1)
    rows = scene(em)
    fixes, facts = sr.crossing(rows, sr.find_runs(rows))
    assert fixes, "no fix"
    f = fixes[0]
    d = sr.km(f["lat"], f["lon"], *em)
    assert d <= f["err_km"], (d, f)
    assert len(f["geoms_hit"]) == 4, f
    assert f["err_km"] < 60.0, f


def test_quiet_scene_has_no_fix():
    rows = scene((40.0, 40.0))                             # emitter far outside every pass
    runs = sr.find_runs(rows)
    assert runs == []
    fixes, _ = sr.crossing(rows, runs)
    assert fixes == []


def test_judge_marks():
    em = (10.05, 20.1)
    rows = scene(em)
    fixes, facts = sr.crossing(rows, sr.find_runs(rows))
    j = sr.judge(fixes, facts, {"id": "x", "lat": em[0], "lon": em[1]})
    assert j["R1"] and j["nearest_km"] <= 30.0, j
    far = sr.judge(fixes, facts, {"id": "y", "lat": 11.5, "lon": 20.1})
    assert not far["R1"] and not far["passed"]



def test_rule_floors():
    em = (10.05, 20.1)
    rows = scene(em)
    runs = sr.find_runs(rows)
    v1, _ = sr.crossing(rows, runs, min_err_km=sr.RULES["v1"])
    v2, _ = sr.crossing(rows, runs)
    assert all(f["err_km"] >= 3.0 for f in v1)
    assert all(f["err_km"] >= 15.0 for f in v2)
    assert [(f["lat"], f["lon"]) for f in v1] == [(f["lat"], f["lon"]) for f in v2]   # same fixes, wider error

if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f()
    print("ok")
