#!/usr/bin/env python3
"""swarm_rfi.py: GPS interference heard by the GPS receivers of ESA's Swarm A, B and C satellites.

Swarm A and C fly near 420 km and B near 490 km, in near-polar orbits (87 to 88 deg inclination). ESA publishes the
receivers' own tracking data as RINEX 3 (GPSx_RO, 1 Hz, GPS S1C in dB-Hz) and the satellites' orbits as SP3 (MODx_SC),
by anonymous HTTPS from swarm-diss.eo.esa.int: whole days about three days behind (Level1b/Latest_baselines), and fast
files of 6 to 11 hours within about 30 minutes of each file's end (Fast/Level1b).

The index is tools/rx_rfi.py (each link against the receiver's own median for its elevation bin, then the median over
the links in view); the map is the back-projection of tools/cosmic2_rfi.py. A ground jammer in view lowers every link
at once, so a cell scores high when the satellites lose signal strength whenever they could see it. The score places a
region about 2,000 km wide, never a site. Not published as a layer: on held-out days it flagged only one region
(docs/validation/swarm.md).

Commands
  index DAY... [--stream day|fast] [--procs N]   -> data/swarm/idx/<day>.<sat>.parquet (t in GPS time as Unix seconds,
                                                    lat, lon, idx, n); receiver files are read in memory and not kept
  grid DAY...                                    -> data/swarm/grid/<day>.r2.k2350.parquet

Data: ESA Swarm Level 1b, regulated by ESA's data policy and terms (registry row `swarm-gpsr`); broadcast navigation IGS via BKG.
"""
import argparse
import datetime as dt
import gzip
import io
import json
import os
import re
import ssl
import sys
import time
import urllib.parse
import urllib.request
import zipfile

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(ROOT, "tools")
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)

DATA = os.environ.get("SWARM_DATA") or os.path.join(ROOT, "data", "swarm")
IDX_DIR = os.path.join(DATA, "idx")
GRID_DIR = os.path.join(DATA, "grid")
HOST = "https://swarm-diss.eo.esa.int/"
UA = "noisefloor/1.0 (+https://github.com/metacog-osint/noise-floor)"
SATS = "ABC"
PATHS = {"day": "swarm/Level1b/Latest_baselines", "fast": "swarm/Fast/Level1b"}
NAME = re.compile(r"^SW_(OPER|FAST)_(GPS|MOD)([ABC])_(RO|SC)_1B_(\d{8}T\d{6})_(\d{8}T\d{6})_(\d{4})\.ZIP$")
GPS_UNIX = 315964800                # GPS epoch (6 Jan 1980) in Unix seconds
STEP_S = 5                          # one epoch in five is read (1 Hz data, 10 s bins)
DROP_DB = 2.0                       # an epoch is "down" at -2 dB, as in tools/s6_rfi.py
RADIUS_KM = 2350.0                  # the horizon from 460 km


# ------------------------------------------------------------------------------------------------ files

def tls():
    """Normal certificate checks, plus the intermediate certificate ESA's server leaves out of its reply (Sectigo Public
    Server Authentication CA OV R36, valid to 21 Mar 2036). Windows finds it by itself; Linux needs it here."""
    c = ssl.create_default_context()
    c.load_verify_locations(os.path.join(TOOLS, "certs", "sectigo-ov-r36.pem"))
    return c


def _get(url, timeout=180, tries=4):
    for k in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=timeout,
                                        context=tls()) as r:
                return r.read()
        except OSError:
            if k == tries - 1:
                raise
            time.sleep(10 * (k + 1))


def parse_listing(j):
    """The server's folder listing -> [dict(name, kind, sat, start, end, version, size, mtime)], oldest first."""
    out = []
    for r in j.get("results", []):
        m = NAME.match(r["name"])
        if m:
            s, e = (dt.datetime.strptime(m[k], "%Y%m%dT%H%M%S").replace(tzinfo=dt.timezone.utc) for k in (5, 6))
            out.append({"name": r["name"], "kind": m[2], "sat": m[3], "start": s, "end": e, "version": m[7],
                        "size": r["size"], "mtime": r["mtime"]})
    return sorted(out, key=lambda x: (x["start"], x["version"]))


def listing(kind, sat, stream="day"):
    """Files of one satellite: kind GPS (receiver) or MOD (orbit)."""
    folder = f"{PATHS[stream]}/{'GPSx_RO' if kind == 'GPS' else 'MODx_SC'}/Sat_{sat}"
    q = urllib.parse.urlencode({"do": "list", "maxfiles": 20000, "pos": 0, "file": folder})
    return parse_listing(json.loads(_get(f"{HOST}?{q}")))


def for_day(files, day):
    """The files that touch a UTC day; where two cover the same start, the newest version."""
    a = dt.datetime.combine(day, dt.time(), dt.timezone.utc)
    b = a + dt.timedelta(days=1)
    keep = {}
    for f in files:
        if f["start"] < b and f["end"] > a + dt.timedelta(minutes=1):
            keep[f["start"]] = f
    return [keep[k] for k in sorted(keep)]


def download(f, stream):
    folder = f"{PATHS[stream]}/{'GPSx_RO' if f['kind'] == 'GPS' else 'MODx_SC'}/Sat_{f['sat']}"
    q = urllib.parse.urlencode({"do": "download", "file": f"{folder}/{f['name']}"})
    buf = _get(f"{HOST}?{q}", timeout=600)
    if buf[:2] != b"PK":
        raise ValueError(f"{f['name']}: not a zip file")
    return buf


def product_lines(buf):
    """The product inside an ESA zip (its one file that is not the .HDR header), as text lines."""
    z = zipfile.ZipFile(io.BytesIO(buf))
    n = [i.filename for i in z.infolist() if not i.filename.upper().endswith(".HDR")][0]
    return z.read(n).decode("latin1").splitlines()


# ------------------------------------------------------------------------------------------------ parse

def _unix(v):
    return (dt.datetime(int(v[0]), int(v[1]), int(v[2]), int(v[3]), int(v[4]))
            - dt.datetime(1970, 1, 1)).total_seconds() + float(v[5])


def parse_orbit(lines):
    """SP3 -> t (GPS time as Unix seconds), Earth-fixed position (m)."""
    T, X, t = [], [], None
    for ln in lines:
        if ln[:1] == "*":
            t = _unix(ln[1:].split())
        elif ln[:1] == "P" and t is not None:
            X.append([float(x) for x in ln[4:46].split()[:3]])
            T.append(t)
    return np.array(T), np.array(X).reshape(-1, 3) * 1000.0


def parse_links(lines, step=STEP_S):
    """RINEX 3 -> t (GPS time as Unix seconds), GPS satellite, S1C (dB-Hz), for every `step`-th second."""
    T, S, V, k, hdr, keep, t = [], [], [], None, True, False, None
    for ln in lines:
        if hdr:
            if "SYS / # / OBS TYPES" in ln and ln[0] == "G":
                k = 3 + 16 * ln[6:60].split().index("S1C")
            hdr = "END OF HEADER" not in ln
            continue
        if ln[:1] == ">":
            t = _unix(ln[1:].split())
            keep = round(t) % step == 0
        elif keep and ln[:1] == "G":
            x = ln[k:k + 14].strip()
            if x and float(x) > 0:
                T.append(t)
                S.append(ln[:3])
                V.append(float(x))
    return np.array(T), np.array(S), np.array(V)


# ------------------------------------------------------------------------------------------------ index

def epochs(sat, t, s, v, ot, ox, eph):
    """Links and orbit -> the receiver's index per epoch: dict of t, idx, n, lat, lon, and a small summary."""
    import rx_rfi as R
    import sentinel_gnss as G
    pos = np.stack([np.interp(t, ot, ox[:, i]) for i in range(3)], 1)
    pos[(t < ot[0]) | (t > ot[-1])] = np.nan
    up = pos / np.linalg.norm(pos, axis=1, keepdims=True)
    los = G.gnss_positions(eph, s, t - GPS_UNIX) - pos
    r = np.linalg.norm(los, axis=1, keepdims=True)
    el = np.degrees(np.arcsin(np.clip((los / r * up).sum(1), -1, 1)))
    ep = R.epoch_index(t, np.full(len(t), sat), s, el, v, drop_db=DROP_DB)
    p = pos[np.searchsorted(t, ep["t"])]
    lat = np.degrees(np.arctan2(p[:, 2], np.hypot(p[:, 0], p[:, 1])))
    lon = np.degrees(np.arctan2(p[:, 1], p[:, 0]))
    ok = np.isfinite(lat)
    out = {"t": ep["t"][ok], "idx": ep["idx"][ok], "n": ep["n"][ok], "lat": lat[ok], "lon": lon[ok]}
    return out, {"links": int(len(t)), "epochs": int(ok.sum()), "no_geometry": round(float(np.isnan(el).mean()), 3),
                 "median_db": round(float(np.median(out["idx"])), 2),
                 "down": round(float(np.mean(out["idx"] <= -DROP_DB)), 4),
                 "alt_km": round(float(np.nanmedian(np.linalg.norm(pos, axis=1))) / 1000 - 6371)}


def idx_path(day, sat):
    return os.path.join(IDX_DIR, f"{day}.{sat}.parquet")


def index_one(args):
    """One satellite-day -> its index file. Returns a one-line summary (the reason, when there are no files)."""
    import pyarrow as pa
    import pyarrow.parquet as pq
    import station_cn0 as SC
    day, sat, stream, gps, mod, nav = args
    if os.path.exists(idx_path(day, sat)):
        return f"{day} {sat}: have it"
    if not gps or not mod:
        return f"{day} {sat}: no {'receiver' if not gps else 'orbit'} files"
    L = [parse_links(product_lines(download(f, stream))) for f in gps]
    O = [parse_orbit(product_lines(download(f, stream))) for f in mod]
    t, s, v = (np.concatenate([x[i] for x in L]) for i in range(3))
    ot, ox = (np.concatenate([x[i] for x in O]) for i in range(2))
    a = dt.datetime.combine(dt.date.fromisoformat(day), dt.time(), dt.timezone.utc).timestamp()
    m = (t >= a) & (t < a + 86400)
    t, s, v = t[m], s[m], v[m]
    key = np.unique(t * 100 + np.array([int(x[1:]) for x in s]), return_index=True)[1]    # fast files may overlap
    t, s, v = t[key], s[key], v[key]
    o = np.unique(ot, return_index=True)[1]
    with gzip.open(nav, "rt", encoding="latin-1") as f:
        eph = SC.parse_nav(f.read())
    e, info = epochs(sat, t, s, v, ot[o], ox[o], eph)
    os.makedirs(IDX_DIR, exist_ok=True)
    tab = pa.table({"t": e["t"], "idx": e["idx"].astype(np.float32), "n": e["n"].astype(np.int16),
                    "lat": e["lat"].astype(np.float32), "lon": e["lon"].astype(np.float32)})
    tmp = idx_path(day, sat) + f".{os.getpid()}.part"
    pq.write_table(tab.replace_schema_metadata({"info": json.dumps(info), "files": json.dumps([f["name"] for f in gps])}),
                   tmp, compression="zstd")
    os.replace(tmp, idx_path(day, sat))
    return f"{day} {sat}: {info}"


def index(days, stream="day", procs=1):
    import concurrent.futures as cf
    import sentinel_gnss as G
    G_files = {(k, s): listing(k, s, stream) for s in SATS for k in ("GPS", "MOD")}
    jobs = []
    for day in days:
        d = dt.date.fromisoformat(day)
        nav = G.held_nav(d) or G.fetch_nav(d)
        jobs += [(day, s, stream, for_day(G_files["GPS", s], d), for_day(G_files["MOD", s], d), nav) for s in SATS]
    if procs == 1:
        for j in jobs:
            print(index_one(j), flush=True)
        return
    with cf.ProcessPoolExecutor(procs) as x:
        for r in x.map(index_one, jobs):
            print(r, flush=True)


# ------------------------------------------------------------------------------------------------ grid

def read_idx(day):
    """The day's index rows of every satellite that has them, or None: dict of arrays with `sat` as 1, 2, 3."""
    import pyarrow.parquet as pq
    parts = []
    for i, s in enumerate(SATS, 1):
        if os.path.exists(idx_path(day, s)):
            t = pq.read_table(idx_path(day, s))
            parts.append({**{c: t[c].to_numpy() for c in ("t", "idx", "n", "lat", "lon")}, "sat": np.full(len(t), i)})
    return {c: np.concatenate([p[c] for p in parts]) for c in parts[0]} if parts else None


def score_cells(e):
    """Index rows -> (rows per judged H3 res-2 cell, bins, share of bins down)."""
    import cosmic2_rfi as C2
    b = C2.bins(e["t"].astype(np.int64), e["sat"], np.zeros(len(e["t"]), int), -e["idx"].astype(float), e["lat"],
                e["lon"], thr=DROP_DB)
    ids, ll, cen = C2.cells(2, max_lat=85.0)
    n, s = C2.backproject(b["pos"], b["f"], cen, RADIUS_KM)
    c = C2.corr_score(n, s, b["f"])
    return ([{"h3": h, "lat": float(p[0]), "lon": float(p[1]), "n_vis": int(k), "score": float(v)}
             for h, p, k, v in zip(ids, ll, n, c) if k >= C2.MIN_VIS], len(b["f"]), float(b["f"].mean()))


def grid_name(day):
    return os.path.join(GRID_DIR, f"{day}.r2.k{int(RADIUS_KM)}.parquet")


def grid(day):
    import pyarrow as pa
    import pyarrow.parquet as pq
    e = read_idx(day)
    if e is None:
        print(f"{day}: no index files")
        return None
    rows, nb, share = score_cells(e)
    os.makedirs(GRID_DIR, exist_ok=True)
    pq.write_table(pa.Table.from_pylist(rows), grid_name(day), compression="zstd")
    print(f"{day}: {len(rows)} cells scored, {nb} bins, {share:.4f} down, satellites "
          f"{''.join(SATS[i - 1] for i in sorted(set(e['sat'].tolist())))}", flush=True)
    return rows


def read_grid(day, res=2, radius_km=RADIUS_KM, halves=False):
    import pyarrow.parquet as pq
    return {r["h3"]: r for r in pq.read_table(grid_name(day)).to_pylist()} if os.path.exists(grid_name(day)) else None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("index")
    i.add_argument("days", nargs="+")
    i.add_argument("--stream", choices=sorted(PATHS), default="day")
    i.add_argument("--procs", type=int, default=1)
    g = sub.add_parser("grid")
    g.add_argument("days", nargs="+")
    a = ap.parse_args(argv)
    if a.cmd == "index":
        index(a.days, a.stream, a.procs)
    else:
        for d in a.days:
            grid(d)


if __name__ == "__main__":
    main()
