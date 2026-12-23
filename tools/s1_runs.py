"""Sentinel-1 peak-of-run fixes: place a C-band emitter from the runs of RFI-hit bursts it leaves on each pass.

A ground emitter enters a Sentinel-1 IW pass through the antenna sidelobes and lights a run of consecutive bursts in
the subswath that faces it. Across track the emitter is within or near that subswath; along track it is nearest the
run's peak (the bursts with the most affected lines). Each pass gives one box: the subswath across track by a short
stretch around the peak along track. Boxes from different geometries (relative orbit and direction) cross, and the
crossing is the fix. Method and its pre-registered test: docs/validation/s1-peak-of-run.md.

Input: the per-burst rows `bursts.jsonl` that `tools/s1_rfi.py run` writes for an area (positions, private).
Output (private, beside the input): `runs.json` with the runs, the per-pass boxes and the fixes.

Usage
    python tools/s1_runs.py fix --area rostov [--private DIR]        # -> <private>/s1rfi/<area>/runs.json
    python tools/s1_runs.py test --areas rostov negev --refs FILE.json --control control-aus [--private DIR]
    --rule v1|v2 (default v2) picks the stated-error floor: v1 3 km (failed), v2 the 15 km box half-length.
"""
import argparse
import datetime as dt
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import s1_rfi  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Pre-registered rule (docs/validation/s1-peak-of-run.md section 1). Change only with a fresh test.
MIN_RUN = 2            # bursts in a run
GAP_S = 4.0            # consecutive bursts are ~2.76 s apart
HALF_BOX = 0.75        # box half-length along track, in bursts (~15 km)
CELL_DEG = 0.02        # crossing grid
MIN_GEOMS = 2          # geometries whose boxes cover a fix cell
AGREE = 0.75           # ... and at least this share of the geometries covering the cell
MIN_PASSES = 3         # passes whose boxes cover a fix cell
MIN_ERR_KM = 3.0       # rule v1: floor of the stated error (grid cell half-diagonal is ~1.5 km); failed R2
# Rule v2 (docs/validation/s1-peak-of-run-retest.md): the error floor is the box half-length along track, since
# a one-cell crossing core says nothing about how far the emitter sits from the boxes' centres.
BOX_ERR_KM = 15.0
RULES = {"v1": MIN_ERR_KM, "v2": BOX_ERR_KM}


def km(lat1, lon1, lat2, lon2):
    return s1_rfi.km(lat1, lon1, lat2, lon2)


def _t(row):
    t = row["t0"]
    if isinstance(t, (int, float)):
        return float(t)
    s = t.rstrip("Z")[:26]
    fmt = "%Y-%m-%dT%H:%M:%S.%f" if "." in s else "%Y-%m-%dT%H:%M:%S"
    return dt.datetime.strptime(s, fmt).replace(tzinfo=dt.timezone.utc).timestamp()


def _weight(row):
    """How strongly a burst is hit: affected-lines %, else persistent-block % (x10), else 0."""
    td = row.get("td_lines_pct") or 0.0
    pb = row.get("pers_blocks_pct") or 0.0
    return max(td, 10.0 * pb)


def pass_bursts(rows, det=None):
    """Per (pass, swath): bursts in time order, polarisations merged (flagged if either is; weight is the larger)."""
    by = {}
    for r in rows:
        k = (r["pass"], r["swath"])
        t = round(_t(r), 1)
        d = by.setdefault(k, {})
        b = d.get(t)
        f = s1_rfi.flag(r, det)
        w = _weight(r) if f else 0.0
        if b is None:
            d[t] = {"t": _t(r), "poly": r["poly"], "flag": f, "w": w, "pols": {r.get("pol")} if f else set(),
                    "geom": s1_rfi.track_of(r), "pass": r["pass"], "swath": r["swath"], "t0": r["t0"]}
        else:
            b["flag"] = b["flag"] or f
            b["w"] = max(b["w"], w)
            if f:
                b["pols"].add(r.get("pol"))
    return {k: [v[t] for t in sorted(v)] for k, v in by.items()}


def find_runs(rows, det=None, min_len=MIN_RUN, gap_s=GAP_S):
    """Runs of consecutive flagged bursts per pass and subswath."""
    out = []
    for (ps, sw), L in sorted(pass_bursts(rows, det).items()):
        cur = []
        for b in L + [None]:
            if b is not None and b["flag"] and (not cur or b["t"] - cur[-1]["t"] < gap_s):
                cur.append(b)
                continue
            if len(cur) >= min_len:
                out.append(make_run(cur))
            cur = [b] if (b is not None and b["flag"]) else []
    return out


def _edge(b, lead=True):
    """The burst's leading (first line) or trailing edge as (near, far) points; poly = t0p0, t0p1, t1p1, t1p0."""
    p = b["poly"]
    return (p[0], p[1]) if lead else (p[3], p[2])


def _lerp(a, b, f):
    return [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f]


def _edge_at(run_bursts, s):
    """Across-track edge at along-track position s, in burst units from the run's first burst (0 = its first line)."""
    n = len(run_bursts)
    i = min(max(int(math.floor(s)), 0), n - 1)
    f = s - i
    a0, a1 = _edge(run_bursts[i], True)       # f outside 0-1 extrapolates along the end burst's own length
    b0, b1 = _edge(run_bursts[i], False)
    return _lerp(a0, b0, f), _lerp(a1, b1, f)


def make_run(bursts):
    w = [b["w"] for b in bursts]
    ip = max(range(len(bursts)), key=lambda i: w[i])
    lo, hi = max(ip - 1, 0), min(ip + 1, len(bursts) - 1)
    ws = sum(w[lo:hi + 1]) or 1.0
    sc = sum(w[i] * (i + 0.5) for i in range(lo, hi + 1)) / ws
    s0, s1 = sc - HALF_BOX, sc + HALF_BOX
    n0, f0 = _edge_at(bursts, s0)
    n1, f1 = _edge_at(bursts, s1)
    box = [n0, f0, f1, n1]
    cn, cf = _edge_at(bursts, sc)
    centre = [(cn[0] + cf[0]) / 2, (cn[1] + cf[1]) / 2]
    pk = bursts[ip]
    return {"pass": pk["pass"], "geom": pk["geom"], "swath": pk["swath"], "n": len(bursts),
            "t_first": bursts[0]["t0"], "t_last": bursts[-1]["t0"], "peak_t": pk["t0"], "peak_w": round(w[ip], 2),
            "pols": sorted(set().union(*[b["pols"] for b in bursts]) - {None}),
            "s_peak": round(sc, 3), "centre": [round(centre[0], 5), round(centre[1], 5)],
            "box": [[round(a, 5), round(o, 5)] for a, o in box]}


# ------------------------------------------------------------------------------------------------- crossing
def _grid(bbox, cell=CELL_DEG):
    import numpy as np
    w, s, e, n = bbox
    lats = np.arange(s + cell / 2, n, cell)
    lons = np.arange(w + cell / 2, e, cell)
    return lats, lons


def _paint(mask, lats, lons, poly):
    """Set mask True inside poly (list of [lat, lon]), touching only the poly's bounding window."""
    import numpy as np
    pl = [p[0] for p in poly]
    po = [p[1] for p in poly]
    i0, i1 = np.searchsorted(lats, min(pl)), np.searchsorted(lats, max(pl))
    j0, j1 = np.searchsorted(lons, min(po)), np.searchsorted(lons, max(po))
    if i1 <= i0 or j1 <= j0:
        return
    LA, LO = np.meshgrid(lats[i0:i1], lons[j0:j1], indexing="ij")
    mask[i0:i1, j0:j1] |= s1_rfi._in_poly(LA, LO, poly)


def crossing(rows, runs, bbox=None, cell=CELL_DEG, min_err_km=BOX_ERR_KM):
    """Fixes where boxes from several geometries cross. Returns (fixes, grid facts)."""
    import numpy as np
    if bbox is None:
        pts = [p for r in rows for p in r["poly"]]
        bbox = (min(p[1] for p in pts), min(p[0] for p in pts), max(p[1] for p in pts), max(p[0] for p in pts))
    lats, lons = _grid(bbox, cell)
    shape = (len(lats), len(lons))
    geoms = sorted({s1_rfi.track_of(r) for r in rows})
    cover = {g: np.zeros(shape, bool) for g in geoms}
    hit = {g: np.zeros(shape, bool) for g in geoms}
    passes = np.zeros(shape, np.int32)
    seen = set()
    for r in rows:                                     # coverage: every burst of the geometry, flagged or not
        k = (r["pass"], r["swath"], round(_t(r), 1))
        if k in seen:
            continue
        seen.add(k)
        _paint(cover[s1_rfi.track_of(r)], lats, lons, r["poly"])
    by_pass = {}
    for ru in runs:
        by_pass.setdefault(ru["pass"], []).append(ru)
        _paint(hit[ru["geom"]], lats, lons, ru["box"])
    for ps, L in by_pass.items():
        m = np.zeros(shape, bool)
        for ru in L:
            _paint(m, lats, lons, ru["box"])
        passes += m
    H = sum(hit[g].astype(np.int32) for g in geoms) if geoms else np.zeros(shape, np.int32)
    N = sum(cover[g].astype(np.int32) for g in geoms) if geoms else np.zeros(shape, np.int32)
    ok = (H >= MIN_GEOMS) & (H >= AGREE * N) & (passes >= MIN_PASSES)
    fixes = []
    for comp in _components(ok):
        hv = max(H[i, j] for i, j in comp)
        core = [(i, j) for i, j in comp if H[i, j] == hv]
        pv = max(passes[i, j] for i, j in core)
        core = [(i, j) for i, j in core if passes[i, j] == pv]
        wsum = float(len(core))
        lat0 = sum(lats[i] for i, j in core) / wsum
        lon0 = sum(lons[j] for i, j in core) / wsum
        err = max([km(lat0, lon0, lats[i], lons[j]) for i, j in core] + [0.0]) + cell * 111.0 / 2
        gs = [g for g in geoms if any(hit[g][i, j] for i, j in core)]
        cov = [g for g in geoms if any(cover[g][i, j] for i, j in core)]
        fixes.append({"lat": round(float(lat0), 4), "lon": round(float(lon0), 4),
                      "err_km": round(max(err, min_err_km), 1), "geoms_hit": gs, "geoms_cover": cov,
                      "passes": int(pv), "cells": len(core), "region_cells": len(comp)})
    fixes.sort(key=lambda f: (-len(f["geoms_hit"]), -f["passes"], f["err_km"]))
    facts = {"bbox": list(bbox), "cell_deg": cell, "geoms": geoms, "covered_cells": int((N > 0).sum()),
             "lats": lats, "lons": lons, "N": N}
    return fixes, facts


def _components(mask):
    """8-connected components of a boolean grid, as lists of (i, j)."""
    seen = set()
    nr, nc = mask.shape
    out = []
    for i0, j0 in zip(*mask.nonzero()):
        if (i0, j0) in seen:
            continue
        st, comp = [(int(i0), int(j0))], []
        seen.add((int(i0), int(j0)))
        while st:
            i, j = st.pop()
            comp.append((i, j))
            for di in (-1, 0, 1):
                for dj in (-1, 0, 1):
                    a, b = i + di, j + dj
                    if 0 <= a < nr and 0 <= b < nc and mask[a, b] and (a, b) not in seen:
                        seen.add((a, b))
                        st.append((a, b))
        out.append(comp)
    return out


def chance_rate(fixes, facts, radius_km=30.0):
    """Share of covered cells within radius_km of any fix."""
    import numpy as np
    lats, lons, N = facts["lats"], facts["lons"], facts["N"]
    if not fixes:
        return 0.0
    LA, LO = np.meshgrid(lats, lons, indexing="ij")
    near = np.zeros(N.shape, bool)
    for f in fixes:
        dy = (LA - f["lat"]) * 111.2
        dx = (LO - f["lon"]) * 111.2 * math.cos(math.radians(f["lat"]))
        near |= (dx * dx + dy * dy) <= radius_km ** 2
    cov = N > 0
    return float((near & cov).sum()) / max(int(cov.sum()), 1)


# ------------------------------------------------------------------------------------------------- test
def judge(fixes, facts, ref, match_km=30.0, max_chance=0.30):
    """Pre-registered marks R1-R3 for one test area (docs/validation/s1-peak-of-run.md)."""
    near = sorted(fixes, key=lambda f: km(f["lat"], f["lon"], ref["lat"], ref["lon"]))
    nf = near[0] if near else None
    d = km(nf["lat"], nf["lon"], ref["lat"], ref["lon"]) if nf else None
    ch = chance_rate(fixes, facts, match_km)
    r1 = d is not None and d <= match_km
    r2 = r1 and d <= nf["err_km"] and nf["err_km"] <= match_km
    r3 = ch <= max_chance
    return {"ref": ref, "fixes": len(fixes), "nearest_km": None if d is None else round(d, 1),
            "nearest": nf, "chance_30km": round(ch, 3), "R1": r1, "R2": r2, "R3": r3, "passed": bool(r1 and r2 and r3)}


def load_rows(area, private):
    p = os.path.join(private, "s1rfi", area, "bursts.jsonl")
    rows = [json.loads(x) for x in open(p, encoding="utf-8") if x.strip()]
    return rows                        # seam repeats are merged by time in pass_bursts and crossing


def run_area(area, private, rule="v2"):
    rows = load_rows(area, private)
    runs = find_runs(rows)
    fixes, facts = crossing(rows, runs, min_err_km=RULES[rule])
    return rows, runs, fixes, facts


def write_runs(area, private, rows, runs, fixes, facts, rule="v2"):
    out = {"area": area, "method": "s1-run", "rule": {"min_run": MIN_RUN, "half_box_bursts": HALF_BOX,
                                                       "cell_deg": CELL_DEG, "min_geoms": MIN_GEOMS, "agree": AGREE,
                                                       "min_passes": MIN_PASSES, "version": rule,
                                                       "min_err_km": RULES[rule]},
           "passes": len({r["pass"] for r in rows}), "geoms": facts["geoms"], "covered_cells": facts["covered_cells"],
           "first_seen": min((r["t_first"] for r in runs), default=None),
           "last_seen": max((r["t_last"] for r in runs), default=None),
           "runs": runs, "fixes": fixes}
    p = os.path.join(private, "s1rfi", area, "runs.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1)
    return p


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("fix")
    a.add_argument("--area", required=True)
    a.add_argument("--private", default=os.path.join(ROOT, "private"))
    a.add_argument("--rule", choices=sorted(RULES), default="v2")
    t = sub.add_parser("test")
    t.add_argument("--areas", nargs="+", required=True)
    t.add_argument("--refs", required=True, help="JSON {area: {id, lat, lon}}")
    t.add_argument("--control", nargs="*", default=[])
    t.add_argument("--private", default=os.path.join(ROOT, "private"))
    t.add_argument("--out")
    t.add_argument("--rule", choices=sorted(RULES), default="v2")
    args = ap.parse_args(argv)
    if args.cmd == "fix":
        rows, runs, fixes, facts = run_area(args.area, args.private, args.rule)
        p = write_runs(args.area, args.private, rows, runs, fixes, facts, args.rule)
        print(json.dumps({"area": args.area, "runs": len(runs), "fixes": len(fixes), "out": p}))
        return
    refs = json.load(open(args.refs, encoding="utf-8"))
    res = {"rule": args.rule, "min_err_km": RULES[args.rule], "areas": {}, "control": {}}
    for ar in args.areas:
        rows, runs, fixes, facts = run_area(ar, args.private, args.rule)
        write_runs(ar, args.private, rows, runs, fixes, facts, args.rule)
        j = judge(fixes, facts, refs[ar]) if ar in refs else {"fixes": len(fixes)}
        j.update({"runs": len(runs), "passes": len({r["pass"] for r in rows}), "geoms": len(facts["geoms"]),
                  "median_err_km": sorted(f["err_km"] for f in fixes)[len(fixes) // 2] if fixes else None})
        res["areas"][ar] = j
    for ar in args.control:
        rows, runs, fixes, facts = run_area(ar, args.private, args.rule)
        write_runs(ar, args.private, rows, runs, fixes, facts, args.rule)
        res["control"][ar] = {"runs": len(runs), "fixes": len(fixes), "passed": len(fixes) == 0}
    s = json.dumps(res, indent=1, default=str)
    if args.out:
        open(args.out, "w", encoding="utf-8").write(s)
    print(s)


if __name__ == "__main__":
    main()
