#!/usr/bin/env python3
"""swarm_pcode_checks.py: the checks of docs/validation/swarm-pcode.md on the Swarm P(Y) map.

  python tools/swarm_pcode_checks.py [--set used|heldout] [--ref DIR] [--l2c DIR]

The day lists, areas and marks are fixed in that document. REF holds aircraft/<day>.parquet (pnt-data releases) and
s6/<day>.s6.json (s6-data release); L2C holds tools/sentinel_bands.py day files. Prints JSON.
"""
import argparse
import datetime as dt
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import cygnss_checks as K_  # noqa: E402
import cygnss_rfi as C  # noqa: E402
import swarm_checks as W  # noqa: E402
import swarm_pcode as Q  # noqa: E402
import swarm_rfi as S  # noqa: E402


def run_of(first, n=8):
    a = dt.date.fromisoformat(first)
    return [str(a + dt.timedelta(days=i)) for i in range(n)]


HELDOUT = [run_of(d) for d in ("2025-11-14", "2026-03-05", "2026-06-10", "2026-09-12", "2026-10-21", "2026-11-06",
                               "2026-11-25")]
JUDGED = [4, 5, 6]                  # the periods that have Sentinel L2C and Sentinel-6A on every day
STORM = ["2025-11-13", "2026-01-19", "2026-07-04", "2026-10-10"]     # greatest 3-hour Kp 7.0 to 8.7
USED = [W.HELDOUT[i::3] for i in range(3)]
USED_STORM = W.STORM
# (s, n, w, e)
CONTROL = {"Equatorial West Africa": (0, 18, -18, 10), "Southern Africa": (-35, -15, 10, 40),
           "Southern Indian Ocean": (-30, -5, 60, 95), "Australia and Indonesia": (-35, 0, 100, 155)}
EAST_ASIA = (35, 55, 100, 160)
ASIA_PACIFIC = (-40, 75, 85, 165)   # where agreement with other satellites is judged: no quiet side in it
BLOCKS = {"IIR": [2, 13, 16, 19, 20, 22], "IIR-M": [5, 7, 12, 15, 17, 29, 31],
          "IIF": [3, 6, 8, 9, 10, 24, 25, 26, 27, 30, 32], "III": [1, 4, 11, 14, 18, 21, 23, 28]}


def inside(box):
    ll = Q.cells()["ll"]
    return (ll[:, 0] >= box[0]) & (ll[:, 0] <= box[1]) & (ll[:, 1] >= box[2]) & (ll[:, 1] <= box[3])


def s6_up(day, ref):
    p = os.path.join(ref, "s6", f"{day}.s6.json")
    if not os.path.exists(p):
        return None
    ix = Q.cells()["ix"]
    out = np.zeros(len(ix), bool)
    for c in json.load(open(p, encoding="utf-8"))["cells"]:
        if c[0] in ix:
            out[ix[c[0]]] = True
    return out


def l2c_sums(day, folder):
    """The Sentinel-1C, 1D and 2C receivers' GPS L2C index for a day, put through the same steps as the Swarm drop."""
    import pyarrow.parquet as pq
    p = os.path.join(folder, f"{day}.parquet")
    if not os.path.exists(p):
        return None
    t = pq.read_table(p, columns=["lat", "lon", "d_l2c"])
    la, lo, d = (t[c].to_numpy(zero_copy_only=False).astype(float) for c in ("lat", "lon", "d_l2c"))
    ok = np.isfinite(d)
    la, lo = la[ok], lo[ok]
    return Q.cell_sums(la, lo, Q.zeroed(la, lo, d[ok]))


def share(m):
    return round(float(np.mean(m)), 4) if len(m) else None


def spearman(a, b):
    r = [np.unique(x, return_inverse=True, return_counts=True) for x in (a, b)]
    r = [(np.cumsum(c) - (c - 1) / 2)[i] for _, i, c in r]
    return round(float(np.corrcoef(*r)[0, 1]), 3)


def run(periods, storm, ref, l2c_dir, judged, wave):
    """judged: the periods with Sentinel L2C and Sentinel-6A days; wave: the period of the satellite-generation check."""
    G = Q.cells()
    days = [d for p in periods for d in p]
    with ThreadPoolExecutor(3) as x:
        D = {d: s for d, s in zip(days + storm, x.map(Q.day_sums, days + storm)) if s is not None}
    have = [[d for d in p if d in D] for p in periods]
    F = [Q.field([D[d] for d in p]) for p in have]
    K = [Q.classes(f) for f in F]
    out = {"missing": [d for d in days + storm if d not in D],
           "cells": [{n: int((k == v).sum()) for v, n in ((0, "not raised"), (1, "raised"), (2, "reach"), (3, "block"))}
                     for k in K]}

    def over(b, fs):
        return share(np.concatenate([f[inside(b) & np.isfinite(f)] >= Q.RAISED_DB for f in fs]))

    out["C1 control"] = {n: over(b, F) for n, b in CONTROL.items()}
    out["C2 zero areas"] = {n: over(b, F) for n, b in W.NATURAL.items()}
    ea = inside(EAST_ASIA)
    out["C3 East Asia"] = [{"first_day": p[0], "mean_db": round(float(np.nanmean(f[ea])), 2),
                            "raised": int((ea & (k == 1)).sum()), "cells": int(ea.sum())} for p, f, k in zip(have, F, K)]
    # C4, C5: Sentinel L2C over Asia and the Pacific, outside the block and its reach
    box = inside(ASIA_PACIFIC)
    c4, sw, l2, own = [], [], [], []
    for i in judged:
        L = {d: s for d in have[i] for s in [l2c_sums(d, l2c_dir)] if s is not None}
        if not L:
            continue
        g = Q.field(list(L.values()))
        m = box & np.isin(K[i], (0, 1)) & np.isfinite(g)
        c4.append({"first_day": have[i][0], "days": len(L), "cells": int(m.sum()), "spearman": spearman(F[i][m], g[m]),
                   "east_asia_l2c_db": round(float(np.nanmean(g[ea])), 2)})
        for d in L:
            sw.append(float(np.nanmean(Q.field([D[d]])[ea])))
            l2.append(float(np.nanmean(Q.field([L[d]])[ea])))
            own.append(d)
    out["C4 Sentinel L2C, place"] = c4
    out["C5 Sentinel L2C, day by day"] = {"days": len(own), "spearman": spearman(sw, l2) if len(own) > 2 else None,
                                          "rows": [[d, round(a, 2), round(b, 2)] for d, a, b in zip(own, sw, l2)]}
    # C6: the same drop on every generation of GPS satellite, so not a change of transmit power
    gen = {}
    for n, prn in BLOCKS.items():
        with ThreadPoolExecutor(3) as x:
            f = Q.field(list(x.map(lambda d: Q.day_sums(d, prn, 2), have[wave])))
        gen[n] = round(float(np.nanmean(f[ea])), 2)
    out["C6 generations"] = gen
    fs = [Q.field([D[d]]) for d in storm if d in D]
    out["C7 storm"] = {n: [over(b, [f]) for f in fs] for n, b in {**CONTROL, **W.NATURAL}.items()}
    # reported without a mark: aircraft and Sentinel-6A, outside the block and its reach
    jam, clean, hit, pos, neg = [], [], [], [], []
    for i, (p, f, k) in enumerate(zip(have, F, K)):
        a = {}
        for d in p:
            for h, (n, bad, _) in (C.aircraft(d, 2) or {}).items():
                o = a.setdefault(h, [0, 0])
                o[0] += n
                o[1] += bad
        for h, (n, bad) in a.items():
            c = G["ix"].get(h)
            if c is None or n < C.PAIR_MIN_AIRCRAFT * len(p) or k[c] not in (0, 1):
                continue
            if 100.0 * bad / n >= C.JAM_SHARE:
                jam.append(float(f[c]))
                hit.append([round(float(x), 1) for x in G["ll"][c]] + [round(float(f[c]), 2), p[0]])
            elif 100.0 * bad / n < C.CLEAN_SHARE:
                clean.append(float(f[c]))
        U = [u for u in (s6_up(d, ref) for d in p) if u is not None]
        if i in judged and U:
            m, u = box & np.isin(k, (0, 1)), np.mean(U, 0)
            pos += f[m & (u >= 0.5)].tolist()
            neg += f[m & (u <= 0.1)].tolist()
    out["aircraft"] = {"jammed": len(jam), "clean": len(clean), "auc": W.auc(jam, clean),
                       "jammed_raised": W.rate(jam, Q.RAISED_DB), "clean_raised": W.rate(clean, Q.RAISED_DB),
                       "jammed_cells": hit}
    out["Sentinel-6A"] = {"raised": len(pos), "not": len(neg), "auc": W.auc(pos, neg)}
    out["raised regions"] = []
    for p, f, k in zip(have, F, K):
        r = np.nonzero(k == 1)[0]
        lab = (np.asarray(K_.single_linkage(G["ll"][r, 0].tolist(), G["ll"][r, 1].tolist(), 500.0)) if len(r)
               else np.array([], int))
        out["raised regions"].append({"first_day": p[0], "regions": [
            {"cells": int((lab == j).sum()), "peak_db": round(float(f[r[lab == j]].max()), 1),
             "peak_at": G["ll"][r[lab == j][f[r[lab == j]].argmax()]].round().tolist()} for j in np.unique(lab)]})
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--set", choices=("used", "heldout"), default="used")
    ap.add_argument("--ref", default=os.path.join(S.DATA, "ref"))
    ap.add_argument("--l2c", default=os.path.join(ROOT, "data", "sentinel_gnss", "bands"))
    a = ap.parse_args()
    C.AIRCRAFT_DIR = os.path.join(a.ref, "aircraft")
    if a.set == "used":
        out = run(USED, USED_STORM, a.ref, a.l2c, [0, 1, 2], 0)
    else:
        out = run(HELDOUT, STORM, a.ref, a.l2c, JUDGED, 3)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
