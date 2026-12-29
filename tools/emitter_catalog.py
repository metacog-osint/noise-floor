"""Emitter catalog v0: merge per-sensor emitter candidates into one graded table.

One row per candidate emitter: place, band, grades, first and last seen, per-sensor evidence, documented sites
nearby and outside claims. The table and every input that carries a position live under `private/` (gitignored):
this file holds methods only.

Inputs
- SMAP: per-day cell files `data/smap/days/<day>.parquet` (cell, lat, lon, looks, det). `smap` finds cells lit
  above their 100-300 km ring and places each with the 2x2 corner fix (docs/validation/smap-corner-fix.md).
- Sentinel-1: `private/s1rfi/<area>/sites.json` from tools/s1_rfi.py (plus any `--s1` file), and the peak-of-run
  fixes `private/s1rfi/<area>/runs.json` from tools/s1_runs.py (`s1-run` rows; docs/validation/s1-peak-of-run.md).
- NISAR: `sites.geojson` under `private/nisar/` from `python -m nisar_rfi` (where present).
- Seed rows and claims: `private/emitters/seed.jsonl`, entered by hand with their grades.

Grades (place C0-C4, type T0-T2)
- C0 claim only; C1 one sensor, seen; C2 repeats (S-1 or NISAR: >= 3 passes from >= 2 geometries; SMAP: excess on
  >= 3 days across >= 2 ISO weeks); C3 C2 plus a fix that passed its known-answer test, or two sensors in one band
  agreeing within their errors; C4 is given only by hand (a documented site whose published band matches).
- Type is T0 (band only) unless a seed row says otherwise: never typed from one source.

Usage
    python tools/emitter_catalog.py smap [--start D] [--end D]       # -> private/emitters/smap_candidates.jsonl
    python tools/emitter_catalog.py test-corner --sites FILE.json     # known-answer test of the SMAP fix
    python tools/emitter_catalog.py build [--osm] [--s1 FILE ...]     # -> private/emitters/catalog.jsonl

OSM matching (`--osm`) asks the Overpass API for radar objects near each row (data (c) OpenStreetMap contributors,
ODbL) once for the whole world and caches the answer in `private/emitters/osm/radars.json`.
"""
import argparse
import datetime as dt
import glob
import json
import math
import os
import sys
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PRIV = os.path.join(ROOT, "private", "emitters")
SMAP_DAYS = os.path.join(ROOT, "data", "smap", "days")

# EASE-Grid 2.0 global 36 km: 406 rows x 964 columns; `cell` = row * 10000 + col (tools/smap_rfi.py).
NCOLS, NROWS, CELL_KEY = 964, 406, 10000

# Pre-registered SMAP rule (docs/validation/smap-corner-fix.md section 1).
MIN_LOOKS = 30
MIN_SHARE = 0.30
MIN_EXCESS = 0.25
RING_KM = (100.0, 300.0)
MIN_RING = 10
DAY_EXCESS = 0.25        # a day counts for C2 when the 2x2 block's share is this far above that day's ring

# docs/validation/smap-corner-fix.md records a pass (21 Dec 2026): SMAP rows with repeats reach C3.
# The test's busiest ring read 0.049, so C3 also needs the ring at or below SMAP_FIX_MAX_RING; busier rings
# stay C2 until a test covers them.
SMAP_FIX_PASSED = True
SMAP_FIX_MAX_RING = 0.05

ERR_KM = {"s1-burst": 50.0, "nisar": 24.0}   # S-1: location check failed (s1-rfi.md), sites are 10-50 km leads
# S-1 peak-of-run fixes carry their own err_km. Rule v2 passed a same-time known-answer test (a Patriot battery
# reported on Karpathos, Mar-Aug 2026; docs/validation/s1-same-time-karpathos.md), so repeated fixes may reach C3.
S1_RUN_PASSED = True
BANDS = ("vhf", "uhf", "p", "l", "s", "c", "x")
GRADES = ("C0", "C1", "C2", "C3", "C4")
OSM_URL = "https://overpass-api.de/api/interpreter"
UA = {"User-Agent": "noise-floor emitter catalog (github.com/metacog-osint/noise-floor)"}


def km(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 6371.0 * 2 * math.asin(min(1.0, math.sqrt(a)))


def wrap(c):
    return c % NCOLS


# ---------------------------------------------------------------- SMAP

def load_days(days_dir, start=None, end=None):
    """Stack day files into arrays (days x rows x cols) of looks and det, plus cell-centre lat/lon grids."""
    import numpy as np
    import pyarrow.parquet as pq
    files = sorted(glob.glob(os.path.join(days_dir, "*.parquet")))
    days = [os.path.basename(f)[:10] for f in files]
    keep = [(d, f) for d, f in zip(days, files) if (not start or d >= start) and (not end or d <= end)]
    if not keep:
        raise SystemExit(f"no SMAP day files in {days_dir}")
    looks = np.zeros((len(keep), NROWS, NCOLS), np.int32)
    det = np.zeros_like(looks)
    lat = np.full((NROWS, NCOLS), np.nan)
    lon = np.full((NROWS, NCOLS), np.nan)
    for i, (_, f) in enumerate(keep):
        t = pq.read_table(f, columns=["cell", "lat", "lon", "looks", "det"]).to_pydict()
        c = np.asarray(t["cell"], np.int64)
        r, k = c // CELL_KEY, c % CELL_KEY
        looks[i, r, k] = t["looks"]
        det[i, r, k] = t["det"]
        lat[r, k] = t["lat"]
        lon[r, k] = t["lon"]
    # Rows and columns of the grid share one latitude and one longitude each; fill cells never seen.
    with np.errstate(all="ignore"):
        rl = np.nanmean(lat, axis=1)
        cl = np.nanmean(lon, axis=0)
    lat = np.where(np.isnan(lat), rl[:, None], lat)
    lon = np.where(np.isnan(lon), cl[None, :], lon)
    return [d for d, _ in keep], looks, det, lat, lon


def ring_cells(lat, lon, r, c):
    """(rows, cols) of cells whose centres lie RING_KM from cell (r, c)."""
    import numpy as np
    la0, lo0 = lat[r, c], lon[r, c]
    dlat = RING_KM[1] / 111.0
    rows = np.where(np.abs(lat[:, 0] - la0) <= dlat + 1.0)[0]
    span = RING_KM[1] / max(1.0, 111.0 * math.cos(math.radians(min(89.0, abs(la0) + dlat))))
    ncol = min(NCOLS // 2, int(span / (360.0 / NCOLS)) + 2)
    cols = np.array([wrap(c + j) for j in range(-ncol, ncol + 1)])
    rr, cc = np.meshgrid(rows, cols, indexing="ij")
    la, lo = np.radians(lat[rr, cc]), np.radians(lon[rr, cc])
    p0, l0 = math.radians(la0), math.radians(lo0)
    a = np.sin((la - p0) / 2) ** 2 + math.cos(p0) * np.cos(la) * np.sin((lo - l0) / 2) ** 2
    d = 6371.0 * 2 * np.arcsin(np.sqrt(np.clip(a, 0, 1)))
    m = (d >= RING_KM[0]) & (d <= RING_KM[1])
    return rr[m], cc[m]


def local_en(lat0, lon0, lat, lon):
    """East and north km of (lat, lon) from (lat0, lon0) on a local flat plane."""
    dlon = (lon - lon0 + 180.0) % 360.0 - 180.0
    return dlon * 111.32 * math.cos(math.radians(lat0)), (lat - lat0) * 110.57


def en_to_latlon(lat0, lon0, e, n):
    lat = lat0 + n / 110.57
    lon = lon0 + e / (111.32 * math.cos(math.radians(lat0)))
    return lat, (lon + 180.0) % 360.0 - 180.0


def corner_fix(share, ring_of, lat, lon, r, c):
    """2x2 corner fix around candidate (r, c): excess-weighted mean of the best block's four centres."""
    best = None
    for dr in (-1, 0):
        for dc in (-1, 0):
            cells = [(r + dr + i, wrap(c + dc + j)) for i in (0, 1) for j in (0, 1)]
            if any(not 0 <= a < NROWS for a, _ in cells):
                continue
            w = [max(0.0, (share[a, b] if share[a, b] == share[a, b] else 0.0) - ring_of(a, b)) for a, b in cells]
            if best is None or sum(w) > best[0]:
                best = (sum(w), cells, w)
    _, cells, w = best
    la0, lo0 = lat[r, c], lon[r, c]
    tot = sum(w)
    e = sum(wi * local_en(la0, lo0, lat[a, b], lon[a, b])[0] for wi, (a, b) in zip(w, cells)) / tot
    n = sum(wi * local_en(la0, lo0, lat[a, b], lon[a, b])[1] for wi, (a, b) in zip(w, cells)) / tot
    fla, flo = en_to_latlon(la0, lo0, e, n)
    # Stated error: half the diagonal between neighbouring cell centres here.
    rn = min(NROWS - 1, r + 1) if r + 1 < NROWS else r - 1
    dx = km(la0, lon[r, c], la0, lon[r, wrap(c + 1)])
    dy = km(lat[r, c], lo0, lat[rn, c], lo0)
    return fla, flo, 0.5 * math.hypot(dx, dy), cells


def smap_candidates(days, looks, det, lat, lon):
    """Candidates by the pre-registered rule, each with its fix, baseline centre and per-day evidence."""
    import numpy as np
    L, D = looks.sum(0), det.sum(0)
    with np.errstate(all="ignore"):
        share = np.where(L >= MIN_LOOKS, D / np.maximum(L, 1), np.nan)
    cache = {}

    def ring_of(a, b):
        if (a, b) not in cache:
            rr, cc = ring_cells(lat, lon, a, b)
            v = share[rr, cc]
            v = v[~np.isnan(v)]
            cache[(a, b)] = (float(np.median(v)) if v.size >= MIN_RING else float("nan"), (rr, cc))
        return cache[(a, b)][0]

    # Local maxima over the 8 neighbours first (cheap), then the ring rule.
    s = np.where(np.isnan(share), -1.0, share)
    ismax = s >= MIN_SHARE
    for dr in (-1, 0, 1):
        for dc in (-1, 0, 1):
            if dr == 0 and dc == 0:
                continue
            nb = np.roll(np.roll(s, -dr, 0), -dc, 1)
            if dr == -1:
                nb[0, :] = -1.0
            if dr == 1:
                nb[-1, :] = -1.0
            ismax &= s >= nb
    out = []
    for r, c in zip(*np.where(ismax)):
        r, c = int(r), int(c)
        ring = ring_of(r, c)
        if ring != ring or share[r, c] - ring < MIN_EXCESS:
            continue
        fla, flo, err, cells = corner_fix(share, ring_of, lat, lon, r, c)
        rr, cc = cache[(r, c)][1]
        hit = []
        for i, d in enumerate(days):
            bl = sum(int(looks[i, a, b]) for a, b in cells)
            if bl == 0:
                continue
            bs = sum(int(det[i, a, b]) for a, b in cells) / bl
            with np.errstate(all="ignore"):
                ds = det[i, rr, cc] / looks[i, rr, cc]
            ds = ds[looks[i, rr, cc] > 0]
            if ds.size >= MIN_RING and bs - float(np.median(ds)) >= DAY_EXCESS:
                hit.append(d)
        covered = sum(1 for i in range(len(days)) if sum(int(looks[i, a, b]) for a, b in cells) > 0)
        out.append({
            "lat": round(float(fla), 4), "lon": round(float(flo), 4), "err_km": round(float(err), 1),
            "centre": [round(float(lat[r, c]), 4), round(float(lon[r, c]), 4)],
            "share": round(float(share[r, c]), 3), "ring": round(ring, 3), "excess": round(float(share[r, c]) - ring, 3),
            "days_hit": hit, "days_covered": covered, "window": [days[0], days[-1]],
        })
    # Tied neighbours are all local maxima and pick the same block: keep one candidate per fix (within 1 km).
    out.sort(key=lambda x: -x["excess"])
    kept = []
    for x in out:
        if not any(km(x["lat"], x["lon"], k["lat"], k["lon"]) <= 1.0 for k in kept):
            kept.append(x)
    return kept


def smap_grade(cand):
    weeks = {dt.date.fromisoformat(d).isocalendar()[:2] for d in cand["days_hit"]}
    if len(cand["days_hit"]) >= 3 and len(weeks) >= 2:
        return "C3" if SMAP_FIX_PASSED and cand["ring"] <= SMAP_FIX_MAX_RING else "C2"
    return "C1"


def smap_pattern(cand):
    if not cand["days_covered"]:
        return None
    f = len(cand["days_hit"]) / cand["days_covered"]
    return "steady" if f >= 0.8 else "intermittent"


# ---------------------------------------------------------------- known-answer test

def test_corner(cands, sites, match_km=100.0):
    """Per site: nearest candidate fix within match_km, its error, the baseline (cell-centre) error, err_km."""
    rows = []
    for s in sites:
        best = None
        for c in cands:
            d = km(s["lat"], s["lon"], c["lat"], c["lon"])
            if d <= match_km and (best is None or d < best[0]):
                best = (d, c)
        if best is None:
            rows.append({"id": s["id"], "found": False})
            continue
        d, c = best
        rows.append({"id": s["id"], "found": True, "fix_err_km": round(d, 1),
                     "centre_err_km": round(km(s["lat"], s["lon"], *c["centre"]), 1),
                     "err_km": c["err_km"], "within": d <= c["err_km"], "share": c["share"], "ring": c["ring"]})
    found = [r for r in rows if r["found"]]

    def med(xs):
        xs = sorted(xs)
        n = len(xs)
        return None if not n else (xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2)

    k1 = len(found)
    k2 = med([r["fix_err_km"] for r in found])
    kb = med([r["centre_err_km"] for r in found])
    k4 = (sum(r["within"] for r in found) / k1) if k1 else None
    v = {
        "K1": "holds" if k1 >= 8 else ("fails" if k1 <= 4 else "weakened"),
        "K2": None if k2 is None else ("holds" if k2 <= 20 else ("fails" if k2 > 35 else "weakened")),
        "K3": None if k2 is None else ("holds" if k2 < kb else "fails"),
        "K4": None if k4 is None else ("holds" if k4 >= 0.7 else ("fails" if k4 < 0.5 else "weakened")),
    }
    passed = all(v[k] == "holds" for k in ("K1", "K2", "K3", "K4"))
    return {"sites": rows, "found": k1, "of": len(sites), "median_fix_km": k2, "median_centre_km": kb,
            "within_share": k4, "verdicts": v, "passed": passed}


# ---------------------------------------------------------------- other lanes

def s1_rows(paths):
    out = []
    for p in paths:
        d = json.load(open(p, encoding="utf-8"))
        for s in d.get("sites", []):
            grade = "C2" if s.get("n_passes", 0) >= 3 and s.get("n_tracks", 0) >= 2 else "C1"
            out.append(row(s["lat"], s["lon"], ERR_KM["s1-burst"], "c", "s1-burst", grade,
                           first=s.get("first_seen", "")[:10], last=s.get("last_seen", "")[:10],
                           evidence=[{"method": "s1-burst", "area": d.get("area"), "role": d.get("role"), "site": s.get("id"),
                                      "passes": s.get("n_passes"), "covered": s.get("n_cover"),
                                      "tracks": s.get("tracks"), "pols": s.get("pols")}],
                           active={"s1-burst": [s.get("n_passes"), s.get("n_cover")]},
                           pattern="pulsed" if (s.get("max_td_lines_pct") or 0) > 0 else None))
    return out


def s1_run_rows(paths):
    out = []
    for p in paths:
        d = json.load(open(p, encoding="utf-8"))
        for i, f in enumerate(d.get("fixes", [])):
            rep_ = f.get("passes", 0) >= 3 and len(f.get("geoms_hit", [])) >= 2
            grade = ("C3" if S1_RUN_PASSED else "C2") if rep_ else "C1"
            out.append(row(f["lat"], f["lon"], f["err_km"], "c", "s1-run", grade,
                           first=(d.get("first_seen") or "")[:10], last=(d.get("last_seen") or "")[:10],
                           evidence=[{"method": "s1-run", "area": d.get("area"), "fix": i,
                                      "passes": f.get("passes"), "geoms_hit": f.get("geoms_hit"),
                                      "geoms_cover": f.get("geoms_cover")}],
                           active={"s1-run": [len(f.get("geoms_hit", [])), len(f.get("geoms_cover", []))]},
                           pattern="pulsed"))
    return out


def nisar_rows(paths):
    out = []
    for p in paths:
        g = json.load(open(p, encoding="utf-8"))
        for f in g.get("features", []):
            pr = f.get("properties") or {}
            lon, lat = f["geometry"]["coordinates"][:2]
            dets = pr.get("detections") or []
            geoms = {x.get("track") or x.get("geometry") for x in dets if isinstance(x, dict)} - {None}
            grade = "C2" if len(dets) >= 3 and len(geoms) >= 2 else "C1"
            out.append(row(lat, lon, ERR_KM["nisar"], "l", "nisar", grade,
                           first=str(pr.get("first_seen", ""))[:10], last=str(pr.get("last_seen", ""))[:10],
                           evidence=[{"method": "nisar", "file": os.path.basename(os.path.dirname(os.path.dirname(p))),
                                      "site": pr.get("id"),
                                      "detections": len(dets), "status": pr.get("status")}],
                           active={"nisar": [len(dets), None]}))
    return out


def smap_rows(cands):
    return [row(c["lat"], c["lon"], c["err_km"], "l", "smap-corner", smap_grade(c),
                first=(c["days_hit"] or [""])[0], last=(c["days_hit"] or [""])[-1],
                evidence=[{"method": "smap-corner", "days": c["days_hit"], "share": c["share"], "ring": c["ring"],
                           "window": c["window"]}],
                active={"smap-corner": [len(c["days_hit"]), c["days_covered"]]}, pattern=smap_pattern(c))
            for c in cands]


def row(lat, lon, err, band, method, grade, first="", last="", evidence=None, active=None, pattern=None):
    return {"id": None, "lat": round(lat, 4), "lon": round(lon, 4), "err_km": err, "band": band, "freq_mhz": None,
            "methods": [method], "place_grade": grade, "type_grade": "T0", "type_guess": None, "type_basis": None,
            "pattern": pattern, "first_seen": first or None, "last_seen": last or None, "active": active or {},
            "evidence": evidence or [], "site_match": [], "claims": [], "notes": "", "public": False}


# ---------------------------------------------------------------- merge and grade

def merge(rows):
    """Merge rows of one band whose centres lie within the larger of their errors. Seeds keep their place."""
    out = []
    for r in sorted(rows, key=lambda x: (not x.get("seed"), -GRADES.index(x["place_grade"]))):
        tgt = None
        for o in out:
            if o["band"] == r["band"] and km(o["lat"], o["lon"], r["lat"], r["lon"]) <= max(o["err_km"], r["err_km"]):
                tgt = o
                break
        if tgt is None:
            out.append(dict(r))
            continue
        before = set(tgt["methods"])
        for k in ("methods",):
            tgt[k] = sorted(set(tgt[k]) | set(r[k]))
        for k in ("evidence", "site_match", "claims"):
            tgt[k] = tgt[k] + [x for x in r[k] if x not in tgt[k]]
        tgt["active"] = {**r["active"], **tgt["active"]}
        tgt["first_seen"] = min(filter(None, [tgt["first_seen"], r["first_seen"]]), default=None)
        tgt["last_seen"] = max(filter(None, [tgt["last_seen"], r["last_seen"]]), default=None)
        if not tgt.get("seed") and r["err_km"] < tgt["err_km"]:
            tgt.update(lat=r["lat"], lon=r["lon"], err_km=r["err_km"])
        g = max(GRADES.index(tgt["place_grade"]), GRADES.index(r["place_grade"]))
        if (before - {"claim"}) and (set(r["methods"]) - {"claim"} - before) and g >= GRADES.index("C2"):
            g = max(g, GRADES.index("C3"))       # C2 plus a second sensor in the same band, within the errors
        tgt["place_grade"] = GRADES[g]
        tgt["pattern"] = tgt["pattern"] or r["pattern"]
    for r in out:
        r["id"] = r.get("id") or f"em-{r['band']}-{r['lat']:+08.3f}{r['lon']:+09.3f}"
        r.pop("seed", None)
    return out


def load_seed(path):
    rows = []
    if not os.path.exists(path):
        return rows
    for ln in open(path, encoding="utf-8"):
        ln = ln.strip()
        if not ln or ln.startswith("#"):
            continue
        s = json.loads(ln)
        assert s["band"] in BANDS and s["place_grade"] in GRADES, s.get("id")
        base = row(s["lat"], s["lon"], s["err_km"], s["band"], s.get("methods", ["claim"])[0], s["place_grade"])
        base.update({k: v for k, v in s.items() if k in base})
        base["seed"] = True
        rows.append(base)
    return rows


# ---------------------------------------------------------------- OSM

def osm_radars(cache_dir, refresh=False):
    """Every OSM radar object worldwide (one Overpass query, cached): military=radar, tower:type=radar,
    man_made=radar. Returns [(lat, lon, ref, name, tags)]."""
    cp = os.path.join(cache_dir, "radars.json")
    if refresh or not os.path.exists(cp):
        q = ('[out:json][timeout:600];(nwr["military"="radar"];nwr["tower:type"="radar"];nwr["man_made"="radar"];);'
             'out center tags;')
        req = urllib.request.Request(OSM_URL, data=urllib.parse.urlencode({"data": q}).encode(), headers=UA)
        with urllib.request.urlopen(req, timeout=700) as f:
            data = json.load(f)
        os.makedirs(cache_dir, exist_ok=True)
        data["fetched"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
        json.dump(data, open(cp, "w", encoding="utf-8"))
    data = json.load(open(cp, encoding="utf-8"))
    out = []
    for e in data.get("elements", []):
        la = e.get("lat", (e.get("center") or {}).get("lat"))
        lo = e.get("lon", (e.get("center") or {}).get("lon"))
        if la is None:
            continue
        tg = e.get("tags", {})
        out.append((la, lo, f"{e['type']}/{e['id']}", tg.get("name"),
                    {k: tg[k] for k in ("military", "tower:type", "man_made", "operator") if k in tg}))
    return out


def osm_match(r, radars, pad_km=10.0):
    """OSM radar objects within the row's error plus pad_km, nearest first."""
    lim = r["err_km"] + pad_km
    dl = lim / 111.0 + 0.01
    out = []
    for la, lo, ref, name, tags in radars:
        if abs(la - r["lat"]) > dl:
            continue
        d = km(r["lat"], r["lon"], la, lo)
        if d <= lim:
            out.append({"source": "osm", "ref": ref, "name": name, "tags": tags, "km": round(d, 1),
                        "licence": "ODbL (c) OpenStreetMap contributors"})
    return sorted(out, key=lambda x: x["km"])


# ---------------------------------------------------------------- CLI

def write_jsonl(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("smap")
    a.add_argument("--days", default=SMAP_DAYS)
    a.add_argument("--start")
    a.add_argument("--end")
    a.add_argument("--out", default=os.path.join(PRIV, "smap_candidates.jsonl"))
    t = sub.add_parser("test-corner")
    t.add_argument("--sites", required=True, help="JSON list of {id, lat, lon}")
    t.add_argument("--cands", default=os.path.join(PRIV, "smap_candidates.jsonl"))
    t.add_argument("--out")
    b = sub.add_parser("build")
    b.add_argument("--private", default=os.path.join(ROOT, "private"),
                   help="private folder to read lanes from and write to (default: this checkout's)")
    b.add_argument("--seed")
    b.add_argument("--cands")
    b.add_argument("--s1", nargs="*", default=None, help="extra s1_rfi sites.json files")
    b.add_argument("--osm", action="store_true", help="match OSM radar objects (one Overpass query, cached)")
    b.add_argument("--osm-refresh", action="store_true", help="fetch the OSM radar list again")
    b.add_argument("--out")
    args = ap.parse_args(argv)

    if args.cmd == "smap":
        days, looks, det, lat, lon = load_days(args.days, args.start, args.end)
        cands = smap_candidates(days, looks, det, lat, lon)
        write_jsonl(args.out, cands)
        print(json.dumps({"days": [days[0], days[-1], len(days)], "candidates": len(cands), "out": args.out}))
    elif args.cmd == "test-corner":
        cands = [json.loads(x) for x in open(args.cands, encoding="utf-8") if x.strip()]
        res = test_corner(cands, json.load(open(args.sites, encoding="utf-8")))
        s = json.dumps(res, indent=1)
        if args.out:
            open(args.out, "w", encoding="utf-8").write(s)
        print(s)
    else:
        pv = args.private
        pe = os.path.join(pv, "emitters")
        args.seed = args.seed or os.path.join(pe, "seed.jsonl")
        args.cands = args.cands or os.path.join(pe, "smap_candidates.jsonl")
        args.out = args.out or os.path.join(pe, "catalog.jsonl")
        rows = load_seed(args.seed)
        if os.path.exists(args.cands):
            rows += smap_rows([json.loads(x) for x in open(args.cands, encoding="utf-8") if x.strip()])
        s1 = sorted(glob.glob(os.path.join(pv, "s1rfi", "*", "sites.json"))) + (args.s1 or [])
        rows += s1_rows(s1)
        s1r = sorted(glob.glob(os.path.join(pv, "s1rfi", "*", "runs.json")))
        rows += s1_run_rows(s1r)
        rows += nisar_rows(sorted(glob.glob(os.path.join(pv, "nisar", "**", "sites.geojson"),
                                            recursive=True)))
        cat = merge(rows)
        if args.osm:
            try:
                radars = osm_radars(os.path.join(pe, "osm"), refresh=args.osm_refresh)
            except Exception as e:                            # network trouble only skips the match
                print(f"osm: {e}", file=sys.stderr)
                radars = []
            for r in cat:
                have = {m.get("ref") for m in r["site_match"]}
                r["site_match"] += [m for m in osm_match(r, radars) if m["ref"] not in have]
        cat.sort(key=lambda r: (-GRADES.index(r["place_grade"]), r["band"], r["lat"]))
        write_jsonl(args.out, cat)
        by = {}
        for r in cat:
            by[r["place_grade"]] = by.get(r["place_grade"], 0) + 1
        print(json.dumps({"rows": len(cat), "by_grade": by, "s1_files": len(s1), "s1_run_files": len(s1r), "out": args.out}))


if __name__ == "__main__":
    main()
