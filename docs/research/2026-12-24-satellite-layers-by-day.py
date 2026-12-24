"""Mean layer score in six areas on each test day, beside the jammed cells aircraft saw there.

Written after the results of docs/validation/satellite-layers-day-check.md were seen, so nothing here is a check.
  python docs/research/2026-12-24-satellite-layers-by-day.py s6|cosmic2 AIRCRAFT_DIR GRID_DIR [GRID_DIR ...]
"""
import os
import sys

import numpy as np
import pyarrow.parquet as pq

sys.path.insert(0, os.path.join(os.getcwd(), "tools"))
import cygnss_rfi as C  # noqa: E402
import day_checks as D  # noqa: E402

AREAS = [("Gulf", 22, 31, 49, 62), ("Myanmar", 12, 23, 94, 98), ("India-Pak.", 30, 33.9, 72, 78),
         ("Sudan", 15, 30, 30, 40), ("E Med", 32, 38, 30, 40), ("Belarus", 50, 56, 24, 34)]
layer, C.AIRCRAFT_DIR, dirs = sys.argv[1], sys.argv[2], sys.argv[3:]
for name, (days, _) in D.SETS.items():
    print(f"{name}: mean score, jammed cells of cells with 20+ aircraft\n" + " " * 10 + "".join(f"{a[0]:>16s}" for a in AREAS))
    for d in days:
        p = [x for x in (os.path.join(g, D.NAME[layer].format(d)) for g in dirs) if os.path.exists(x)]
        if not p:
            continue
        g, a, row = pq.read_table(p[0]).to_pylist(), C.aircraft(d, 2), []
        for _, s, n, w, e in AREAS:
            c = [r for r in g if s <= r["lat"] <= n and w <= r["lon"] <= e]
            j = [a[r["h3"]] for r in c if a.get(r["h3"], [0])[0] >= 20]
            m = np.mean([r["score"] for r in c]) if c else np.nan
            row.append(f"{m:9.3f} {sum(100 * x[1] / x[0] >= 10 for x in j):2d}/{len(j):<3d}")
        print(d + "".join(row))
