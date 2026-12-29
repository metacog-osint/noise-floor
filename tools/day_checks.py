#!/usr/bin/env python3
"""day_checks.py: does a daily satellite layer say anything about the day, or only where interference usually is?

Two checks, for a layer that scores H3 res-2 cells each day, against the aircraft map (jammed at 10% or more, clean
under 2%, 20 or more aircraft). The marks, days and regions are fixed in docs/validation/satellite-layers-day-check.md.

  D1  the share of jammed cell-days outside the largest jammed region that the layer flags
  D2  the AUC of the day's own scores minus the AUC of each cell's mean score over the other days

Reported beside them, without a mark: how often clean cell-days in the same cells are flagged, and the same-cell score
(D3): for one cell, the chance that a jammed day scores above a clean day, over every such pair of days.

Intervals resample whole days (--block 1), or runs of consecutive days (--block 5) when the days are consecutive.

  python tools/day_checks.py s6|cosmic2 --set year|daily --grids DIR --aircraft DIR
"""
import argparse
import datetime as dt
import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

T = {"s6": 0.2409, "cosmic2": 0.23}                      # each layer's published threshold
NAME = {"s6": "{}.r2.k3800.parquet", "cosmic2": "{}.r2.k2500h.parquet"}
RADIUS_KM = {"s6": 3800.0, "cosmic2": 2500.0}
PARTIAL = {"2026-05-07"}                                 # the aircraft archive holds about 6 hours
YEAR = [d for d in (str(dt.date(2025, 10, 10) + dt.timedelta(19 * i)) for i in range(24)) if d not in PARTIAL]
DAILY = [d for d in (str(dt.date(2026, 11, 24) + dt.timedelta(i)) for i in range(30)) if d not in YEAR]
SETS = {"year": (YEAR, 1), "daily": (DAILY, 5)}
REPS, SEED = 4000, 1496
HOLD, FAIL = 0.50, 0.25                                  # D1
GAIN = 0.01                                              # D2: a smaller gain is no practical gain
MIN_JAM, MIN_DAYS = 20, 5                                # D1 is not judged on fewer


def region(lat, lon):
    """The regions, fixed from the aircraft map before any layer score was read. "main" is the largest one."""
    if lat >= 32 and 10 <= lon <= 65:
        return "main"
    if 10 <= lat < 32 and 25 <= lon < 44:
        return "Red Sea and Sinai"
    if 15 <= lat < 32 and 44 <= lon <= 65:
        return "Gulf"
    if 20 <= lat < 40 and 65 < lon <= 80:
        return "India-Pakistan border"
    if 5 <= lat < 30 and 90 <= lon <= 105:
        return "Myanmar"
    if lat > 50 and 65 < lon <= 100:
        return "Western Siberia"
    return "elsewhere"


def day_weights(n, reps, block, rng):
    """reps x n counts of how often each day is drawn: whole days, or circular runs of `block` days."""
    k = -(-n // block)
    start = rng.integers(0, n, (reps, k))
    idx = ((start[:, :, None] + np.arange(block)) % n).reshape(reps, -1)[:, :n]
    w = np.zeros((reps, n))
    np.add.at(w, (np.arange(reps)[:, None], idx), 1)
    return w


def wins(a, da, b, db, n):
    """n x n matrices by (day of a, day of b): the sum over pairs of [a > b] + half of [a == b], and the pair count."""
    W, N = np.zeros((n, n)), np.zeros((n, n))
    a, da, b, db = map(np.asarray, (a, da, b, db))
    for j in range(n):
        s = np.sort(b[db == j])
        N[:, j] = np.bincount(da, minlength=n) * len(s)
        if len(s):
            W[:, j] = np.bincount(da, (np.searchsorted(s, a, "left") + np.searchsorted(s, a, "right")) / 2.0, n)
    return W, N


def ratio(W, N, w=None):
    """The AUC from day-pair matrices; with weights w (reps x days), one value per resample."""
    if w is None:
        return float(W.sum() / N.sum()) if N.sum() else None
    den = np.einsum("ri,ij,rj->r", w, N, w)
    num = np.einsum("ri,ij,rj->r", w, W, w)
    return np.divide(num, den, out=np.full(len(den), np.nan), where=den > 0)


def interval(v):
    v = np.asarray(v, float)
    v = v[np.isfinite(v)]
    return [round(float(x), 4) for x in np.percentile(v, [2.5, 97.5])] if len(v) else None


def share_ci(hit, day, n, w):
    """Flagged share of a set of cell-days, with its interval, count and days."""
    hit, day = np.asarray(hit, float), np.asarray(day, int)
    if not len(hit):
        return {"cell_days": 0, "days": 0, "flagged": None, "ci": None}
    k, m = np.bincount(day, hit, n), np.bincount(day, minlength=n)
    den = w @ m
    return {"cell_days": len(hit), "days": int((m > 0).sum()), "flagged": round(float(hit.mean()), 4),
            "ci": interval(np.divide(w @ k, den, out=np.full(len(den), np.nan), where=den > 0))}


def verdict_d1(s):
    if s["cell_days"] < MIN_JAM or s["days"] < MIN_DAYS:
        return "undecided"
    lo, hi = s["ci"]
    if lo < FAIL and hi >= HOLD:
        return "undecided"
    return "holds" if s["flagged"] >= HOLD else "fails" if s["flagged"] < FAIL else "weakened"


def verdict_d2(ci):
    return "holds" if ci[0] > 0 else "fails" if ci[1] < GAIN else "undecided"


def check(grids, aircraft, days, thr, radius_km, block=1, reps=REPS, seed=SEED):
    """grids: {day: {cell: (score, lat, lon)}}; aircraft: {day: {cell: (aircraft, bad)}}. Returns the report."""
    used = [d for d in days if grids.get(d) and aircraft.get(d)]
    n, rng = len(used), np.random.default_rng(seed)
    w = day_weights(n, reps, block, rng)
    tot, cnt = {}, {}
    for d in used:
        for c, r in grids[d].items():
            tot[c], cnt[c] = tot.get(c, 0.0) + r[0], cnt.get(c, 0) + 1
    J, Q = [], []                                        # jammed, clean: (day, cell, score, mean of other days, region)
    for i, d in enumerate(used):
        for c, (sc, la, lo) in grids[d].items():
            a = aircraft[d].get(c)
            if not a or a[0] < 20 or cnt[c] < 2:
                continue
            share = 100.0 * a[1] / a[0]
            row = (i, c, sc, (tot[c] - sc) / (cnt[c] - 1), region(la, lo), la, lo)
            if share >= 10.0:
                J.append(row)
            elif share < 2.0:
                Q.append(row)
    col = lambda R, k: np.array([r[k] for r in R])
    out = {"days": used, "missing": [d for d in days if d not in used], "jam": len(J), "clean": len(Q)}

    # D1
    outside = [r for r in J if r[4] != "main"]
    jc = {r[1] for r in outside}
    sh = lambda R: share_ci([r[2] >= thr for r in R], [r[0] for r in R], n, w)
    out["d1"] = sh(outside)
    out["d1"]["verdict"] = verdict_d1(out["d1"])
    out["d1_same_cells_clean_days"] = sh([r for r in Q if r[1] in jc])
    out["d1_main"] = sh([r for r in J if r[4] == "main"])
    out["d1_clean"] = sh(Q)
    out["d1_regions"] = {g: sh([r for r in outside if r[4] == g]) for g in sorted({r[4] for r in outside})}
    far = []
    for r in outside:
        m = [x for x in J if x[0] == r[0] and x[4] == "main"]
        if not m or _km(r[5], r[6], col(m, 5), col(m, 6)).min() > radius_km:
            far.append(r)
    out["d1_beyond_reach_of_main"] = sh(far)

    # D2
    def own_vs_mean(R):
        W1, N = wins(col(R, 2), col(R, 0), col(Q, 2), col(Q, 0), n)
        W2, _ = wins(col(R, 3), col(R, 0), col(Q, 3), col(Q, 0), n)
        a, b = ratio(W1, N), ratio(W2, N)
        ci = interval(ratio(W1, N, w) - ratio(W2, N, w))
        return {"day": round(a, 4), "mean_of_others": round(b, 4), "gain": round(a - b, 4), "ci": ci}
    out["d2"] = own_vs_mean(J)
    out["d2"]["verdict"] = verdict_d2(out["d2"]["ci"])
    if outside:
        out["d2_outside_main"] = own_vs_mean(outside)

    # D3: same cell, jammed days against clean days
    def same_cell(R):
        W, N, cells = np.zeros((n, n)), np.zeros((n, n)), 0
        by = {}
        for r in Q:
            by.setdefault(r[1], []).append(r)
        for c in {r[1] for r in R} & set(by):
            a, b = [r for r in R if r[1] == c], by[c]
            x, y = wins(col(a, 2), col(a, 0), col(b, 2), col(b, 0), n)
            W, N, cells = W + x, N + y, cells + 1
        v = ratio(W, N)
        return {"cells": cells, "jam_days": sum(r[1] in by for r in R), "pairs": int(N.sum()),
                "auc": None if v is None else round(v, 4), "ci": interval(ratio(W, N, w)) if N.sum() else None}
    out["d3"] = same_cell(J)
    out["d3_main"] = same_cell([r for r in J if r[4] == "main"])
    out["d3_regions"] = {g: same_cell([r for r in outside if r[4] == g]) for g in sorted({r[4] for r in outside})}
    return out


def _km(la, lo, la2, lo2):
    from cygnss_checks import km
    return np.atleast_1d(km(la, lo, la2, lo2))


def main():
    import pyarrow.parquet as pq
    import cygnss_rfi as C
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("layer", choices=T)
    ap.add_argument("--set", choices=SETS, default="year")
    ap.add_argument("--grids", nargs="+", required=True, help="folders searched in order for a day's grid")
    ap.add_argument("--aircraft", required=True, help="folder of <day>.parquet from the pnt-data releases")
    a = ap.parse_args()
    C.AIRCRAFT_DIR = a.aircraft
    days, block = SETS[a.set]
    G, A = {}, {}
    for d in days:
        for g in a.grids:
            p = os.path.join(g, NAME[a.layer].format(d))
            if os.path.exists(p):
                t = pq.read_table(p, columns=["h3", "score", "lat", "lon"]).to_pydict()
                G[d] = {h: (s, x, y) for h, s, x, y in zip(t["h3"], t["score"], t["lat"], t["lon"])}
                break
        A[d] = C.aircraft(d, 2)
    print(json.dumps({"layer": a.layer, "set": a.set, **check(G, A, days, T[a.layer], RADIUS_KM[a.layer], block)}, indent=1))


if __name__ == "__main__":
    main()
