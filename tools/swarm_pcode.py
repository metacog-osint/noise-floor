#!/usr/bin/env python3
"""swarm_pcode.py: added noise in the GPS bands, from the P(Y) signal strength of ESA's Swarm A, B and C receivers.

The receiver files that tools/swarm_rfi.py reads for the civil signal (S1C) also give the strength of the encrypted
P(Y) signal (S2W). The receiver tracks it without the code, on L1 and L2 together, so it weakens much sooner than the
civil signal when noise rises in either band. Nothing in this file can tell L1 noise from L2 noise, or a jammer from a
radar: a high value means more noise than usual reached the receiver.

Method, for one day
  1. Links at 10 deg elevation or more, every fifth second. A link whose P(Y) signal is lost counts as 0 dB-Hz.
  2. Each link against the median of the same receiver, GPS satellite and 5 deg elevation bin over the day.
  3. The mid value of the links in each 10 s step (at least 8 links), against the median of the same 5 deg latitude
     band over the Americas, the Atlantic and the Pacific (165 E to 20 W), where no lasting interference is known.
A map cell (H3 res 2) holds the mean drop in dB of the steps with the satellite within 1,000 km, over a period of days.

Three kinds of cell
  block     10 dB or more
  reach     closer than 1,500 km to a block cell: the drop there can't be told from the block's
  apart     everything else; "raised" at 3 dB or more

Commands
  links DAY... [--procs N]     -> data/swarm/links/<day>.<sat>.parquet (receiver files are read in memory and not kept)

Tests: docs/validation/swarm-pcode.md. Data: ESA Swarm Level 1b (registry row `swarm-gpsr`).
"""
import argparse
import datetime as dt
import gzip
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(ROOT, "tools")
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)
import cosmic2_rfi as C2  # noqa: E402
import swarm_rfi as S  # noqa: E402

LINKS = os.path.join(S.DATA, "links")
MIN_EL, EL_BIN, BIN_S, MIN_LINKS = 10.0, 5, 10, 8
LAT_BAND = 5
RADIUS_KM = 1000.0
MIN_STEPS = 20                      # steps a cell needs per day of the period
BLOCK_DB, REACH_KM, RAISED_DB = 10.0, 1500.0, 3.0
EARTH_KM = 6371.0


def quiet_side(lon):
    """The longitudes the zero level is taken from."""
    return (lon < -20) | (lon > 165)


def parse_links(lines, step=S.STEP_S):
    """RINEX 3 -> t, GPS satellite number, S1C and S2W (dB-Hz; 0 where the P(Y) signal is lost)."""
    T, P, A, B, a, b, hdr, keep, t = [], [], [], [], None, None, True, False, None
    for ln in lines:
        if hdr:
            if "SYS / # / OBS TYPES" in ln and ln[0] == "G":
                o = ln[6:60].split()
                a, b = 3 + 16 * o.index("S1C"), 3 + 16 * o.index("S2W")
            hdr = "END OF HEADER" not in ln
            continue
        if ln[:1] == ">":
            t = S._unix(ln[1:].split())
            keep = round(t) % step == 0
        elif keep and ln[:1] == "G":
            x, y = ln[a:a + 14].strip(), ln[b:b + 14].strip()
            if x and float(x) > 0:
                T.append(t)
                P.append(int(ln[1:3]))
                A.append(float(x))
                B.append(float(y) if y else 0.0)
    return np.array(T), np.array(P, int), np.array(A), np.array(B)


def links_path(day, sat):
    return os.path.join(LINKS, f"{day}.{sat}.parquet")


def links_one(args):
    import pyarrow as pa
    import pyarrow.parquet as pq
    import sentinel_gnss as G
    import station_cn0 as SC
    day, sat, gps, mod, nav = args
    p = links_path(day, sat)
    if os.path.exists(p):
        return f"{day} {sat}: have it"
    if not gps or not mod:
        return f"{day} {sat}: no {'receiver' if not gps else 'orbit'} files"
    L = [parse_links(S.product_lines(S.download(f, "day"))) for f in gps]
    O = [S.parse_orbit(S.product_lines(S.download(f, "day"))) for f in mod]
    t, prn, s1, s2 = (np.concatenate([x[i] for x in L]) for i in range(4))
    ot, ox = (np.concatenate([x[i] for x in O]) for i in range(2))
    o = np.unique(ot, return_index=True)[1]
    pos = np.stack([np.interp(t, ot[o], ox[o][:, i]) for i in range(3)], 1)
    with gzip.open(nav, "rt", encoding="latin-1") as f:
        eph = SC.parse_nav(f.read())
    up = pos / np.linalg.norm(pos, axis=1, keepdims=True)
    los = G.gnss_positions(eph, np.array([f"G{x:02d}" for x in prn]), t - S.GPS_UNIX) - pos
    el = np.degrees(np.arcsin(np.clip((los / np.linalg.norm(los, axis=1, keepdims=True) * up).sum(1), -1, 1)))
    f4 = np.float32
    tab = pa.table({"t": t, "prn": prn.astype(np.int16), "s1c": s1.astype(f4), "s2w": s2.astype(f4),
                    "el": el.astype(f4), "lat": np.degrees(np.arcsin(up[:, 2])).astype(f4),
                    "lon": np.degrees(np.arctan2(up[:, 1], up[:, 0])).astype(f4)})
    os.makedirs(LINKS, exist_ok=True)
    pq.write_table(tab, p + ".part", compression="zstd")
    os.replace(p + ".part", p)
    return f"{day} {sat}: {len(t)} links"


def links(days, procs=1):
    import concurrent.futures as cf
    import sentinel_gnss as G
    files = {(k, s): S.listing(k, s) for s in S.SATS for k in ("GPS", "MOD")}
    jobs = []
    for day in days:
        d = dt.date.fromisoformat(day)
        nav = G.held_nav(d) or G.fetch_nav(d)
        jobs += [(day, s, S.for_day(files["GPS", s], d), S.for_day(files["MOD", s], d), nav) for s in S.SATS]
    with cf.ProcessPoolExecutor(procs) as x:
        for r in x.map(links_one, jobs):
            print(r, flush=True)


# -------------------------------------------------------------------------------------------------- one day

def group_median(key, v):
    """Median of v per key -> sorted keys, medians, counts."""
    o = np.lexsort((v, key))
    k, v = key[o], v[o]
    a = np.r_[0, np.nonzero(np.diff(k))[0] + 1] if len(k) else np.array([], int)
    n = np.diff(np.r_[a, len(k)])
    return k[a], (v[a + (n - 1) // 2] + v[a + n // 2]) / 2, n


def steps(q, prns=None, min_links=MIN_LINKS):
    """One receiver-day of links (dict of arrays) -> lat, lon and drop (dB, positive = weaker) per 10 s step."""
    m = (q["el"] >= MIN_EL) & (np.isin(q["prn"], prns) if prns is not None else True)
    prn, el, t, v = q["prn"][m].astype(np.int64), q["el"][m], q["t"][m], q["s2w"][m].astype(float)
    k = prn * 100 + (el // EL_BIN).astype(np.int64)
    u, med, _ = group_median(k, v)
    b = (t // BIN_S).astype(np.int64)
    _, f, n = group_median(b, v - med[np.searchsorted(u, k)])
    i = np.unique(b, return_index=True)[1]
    ok = n >= min_links
    lat, lon, f = q["lat"][m][i][ok].astype(float), q["lon"][m][i][ok].astype(float), f[ok]
    return lat, lon, f


def zeroed(lat, lon, f):
    """Drop against the quiet side of the same latitude band; steps in a band with no quiet side are left out."""
    band = ((lat + 90) // LAT_BAND).astype(int)
    q = quiet_side(lon)
    out = np.full(len(f), np.nan)
    for b in np.unique(band):
        r = (band == b) & q
        if r.sum() > 10:
            out[band == b] = np.median(f[r]) - f[band == b]
    return out


_CELLS = None


def cells():
    global _CELLS
    if _CELLS is None:
        ids, ll, cen = C2.cells(2, max_lat=85.0)
        c = np.asarray(cen, np.float32)
        _CELLS = {"ids": list(ids), "ix": {h: i for i, h in enumerate(ids)}, "ll": np.array(ll), "cen": c,
                  "near": (c @ c.T > np.cos(RADIUS_KM / EARTH_KM)).astype(np.float32)}
    return _CELLS


def cell_sums(lat, lon, drop):
    """Steps -> per cell below the satellite: number of steps, summed drop."""
    G = cells()
    ok = np.isfinite(drop)
    u = C2.unit_ll(lat[ok], lon[ok]).astype(np.float32)
    j = np.concatenate([(u[a:a + 4000] @ G["cen"].T).argmax(1) for a in range(0, max(len(u), 1), 4000)])
    k = len(G["ids"])
    return np.bincount(j, minlength=k).astype(np.float32), np.bincount(j, drop[ok], k).astype(np.float32)


def day_sums(day, prns=None, min_links=MIN_LINKS):
    """Steps and summed drop per cell below the satellites, all three together: (n, dB sum), or None with no files."""
    import pyarrow.parquet as pq
    P = [links_path(day, s) for s in S.SATS if os.path.exists(links_path(day, s))]
    if not P:
        return None
    la, lo, f = [], [], []
    for p in P:
        t = pq.read_table(p)
        a = steps({c: t[c].to_numpy() for c in t.column_names}, prns, min_links)
        la, lo, f = la + [a[0]], lo + [a[1]], f + [a[2]]
    la, lo, f = np.concatenate(la), np.concatenate(lo), np.concatenate(f)
    return cell_sums(la, lo, zeroed(la, lo, f))


def field(sums):
    """Day sums of a period -> mean drop per cell (dB), NaN where too few steps."""
    W = cells()["near"]
    n, z = W @ np.sum([s[0] for s in sums], 0), W @ np.sum([s[1] for s in sums], 0)
    return np.where(n >= MIN_STEPS * len(sums), z / np.maximum(n, 1), np.nan)


def classes(db):
    """Cell values -> 0 not raised, 1 raised, 2 within reach of the block, 3 block, -1 no data."""
    c = cells()["cen"]
    out = np.where(np.isnan(db), -1, np.where(np.nan_to_num(db) >= RAISED_DB, 1, 0))
    blk = np.nan_to_num(db) >= BLOCK_DB
    if blk.any():
        near = (c @ c[blk].T).max(1) > np.cos(REACH_KM / EARTH_KM)
        out[near & (out >= 0)] = 2
    out[blk] = 3
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("links")
    a.add_argument("days", nargs="+")
    a.add_argument("--procs", type=int, default=1)
    v = ap.parse_args(argv)
    links(v.days, v.procs)


if __name__ == "__main__":
    main()
