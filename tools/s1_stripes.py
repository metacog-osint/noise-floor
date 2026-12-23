"""Sentinel-1 stripe fixes: refine each RFI run's along-track position from the GRD image itself.

A ground C-band emitter shows in Sentinel-1 GRD imagery as a bright stripe across range, at the azimuth lines
recorded while the emitter was in the beam (Bellingcat's Radar Interference Tracker shows these stripes in a monthly
VH maximum composite; it has no location step). This tool adds one:

1. Gate. Only the runs of `tools/s1_runs.py` (consecutive RFI-flagged bursts in one subswath, from the GRD annotation).
2. Image. The pass's VH measurement COG on Microsoft Planetary Computer, read at a 1/32 overview (about 320 m), with
   pixel positions from the product's ground control points.
3. Reference. For each geometry (relative orbit and direction), the per-cell median of all its passes' VH (dB) on a
   0.005 degree grid. A pass's anomaly is its VH minus that median, so terrain cancels and transient brightening stays.
4. Profile. Inside the run's bursts, the median anomaly of each image row (one azimuth time), smoothed over 3 rows.
5. Stripe. The profile's peak row, kept when the peak exceeds the area's null threshold: the 95th percentile of the
   same peak measured in windows of unflagged bursts of the same subswaths and passes, the same length as the run.
6. Band. The stripe row across the run's subswath, widened along track by its half-width (rows within half the peak's
   excess, at least 0.5 km) plus a fixed pointing allowance POINT_KM.
7. Crossing and fix. The bands go through `s1_runs.crossing` on a 0.01 degree grid, with its rule (H >= 2 geometries,
   H >= 0.75 N, P >= 3 passes); the stated error is the core rule there, at least the widest crossing band's half-width.

The method and its pre-registered test are in docs/validation/s1-stripe.md. Outputs carry positions and stay private
(`private/s1rfi/<area>/stripes.json`); the image cache is in data/s1rfi/cache/ovr (gitignored).

    python tools/s1_stripes.py fetch --area negev          # read and cache the overviews (about 3 s a product)
    python tools/s1_stripes.py test --areas rostov negev --control control-aus --refs refs.json --out result.json
"""
import argparse
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import s1_rfi  # noqa: E402
import s1_runs  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OVR = os.path.join(ROOT, "data", "s1rfi", "cache", "ovr")

FACTOR = 32            # overview decimation (about 320 m pixels)
REF_CELL = 0.005       # reference grid, degrees
MIN_REF = 5            # passes per geometry needed for a reference cell
SMOOTH = 3             # rows in the profile's running mean
NULL_PCT = 95          # null threshold percentile
MIN_HALF_KM = 0.5      # floor of the stripe half-width
POINT_KM = 2.0         # pointing allowance added to the half-width (TOPS steering, focusing)
CELL_DEG = 0.01        # crossing grid
NULL_PER_PASS = 4      # null windows per pass and subswath


# ------------------------------------------------------------------------------------------------- image
def read_overview(pc, prod, factor=FACTOR):
    """VH overview (uint16 amplitude) and the GCPs as [row, col, lat, lon] in full-resolution pixels."""
    import rasterio
    from rasterio.env import Env
    names = pc.list(prod["base"], prefix="measurement/")
    vh = [n for n in names if "-vh" in n]
    if not vh:
        return None
    href = prod["base"] + "/" + vh[0]
    acc, con, _ = pc.split(href)
    with Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tiff"):
        with rasterio.open("/vsicurl/" + href + "?" + pc.sas(acc, con)) as ds:
            a = ds.read(1, out_shape=(ds.height // factor, ds.width // factor))
            g = [[p.row, p.col, p.y, p.x] for p in ds.gcps[0]]
            return {"dn": a, "gcp": g, "H": ds.height, "W": ds.width}


def cache_path(pid):
    return os.path.join(OVR, pid + ".npz")


def load_overview(pid):
    import numpy as np
    p = cache_path(pid)
    if not os.path.exists(p):
        return None
    z = np.load(p)
    return {"dn": z["dn"], "gcp": z["gcp"].tolist(), "H": int(z["H"]), "W": int(z["W"])}


def pixel_latlon(ov):
    """Latitude and longitude of every overview pixel centre, interpolated linearly from the GCP grid."""
    import numpy as np
    from scipy.interpolate import griddata
    h, w = ov["dn"].shape
    g = np.asarray(ov["gcp"], float)
    rr = (np.arange(h) + 0.5) * ov["H"] / h
    cc = (np.arange(w) + 0.5) * ov["W"] / w
    R, C = np.meshgrid(rr, cc, indexing="ij")
    pts = (R.ravel(), C.ravel())
    lat = griddata(g[:, :2], g[:, 2], pts, method="linear").reshape(h, w)
    lon = griddata(g[:, :2], g[:, 3], pts, method="linear").reshape(h, w)
    return lat, lon


def to_db(dn):
    import numpy as np
    a = dn.astype(float)
    a[a <= 0] = np.nan
    return 20.0 * np.log10(a)


# ------------------------------------------------------------------------------------------------- reference
class RefGrid:
    def __init__(self, bbox, cell=REF_CELL):
        self.lon0, self.lat0, self.lon1, self.lat1 = bbox
        self.cell = cell
        self.nr = int(math.ceil((self.lat1 - self.lat0) / cell))
        self.nc = int(math.ceil((self.lon1 - self.lon0) / cell))

    def index(self, lat, lon):
        import numpy as np
        i = np.floor((lat - self.lat0) / self.cell)
        j = np.floor((lon - self.lon0) / self.cell)
        ok = np.isfinite(i) & np.isfinite(j) & (i >= 0) & (i < self.nr) & (j >= 0) & (j < self.nc)
        return np.where(ok, i, -1).astype(int), np.where(ok, j, -1).astype(int), ok

    def bin(self, db, lat, lon):
        """Mean dB per cell (NaN where empty)."""
        import numpy as np
        i, j, ok = self.index(lat, lon)
        ok &= np.isfinite(db)
        s = np.zeros((self.nr, self.nc))
        n = np.zeros((self.nr, self.nc))
        np.add.at(s, (i[ok], j[ok]), db[ok])
        np.add.at(n, (i[ok], j[ok]), 1)
        with np.errstate(invalid="ignore"):
            return np.where(n > 0, s / np.maximum(n, 1), np.nan)


def reference(stack, min_n=MIN_REF):
    """Per-cell median over passes, where at least min_n passes have the cell."""
    import numpy as np
    A = np.stack(stack)
    n = np.isfinite(A).sum(axis=0)
    with np.errstate(all="ignore"):
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            m = np.nanmedian(A, axis=0)
    m[n < min_n] = np.nan
    return m


# ------------------------------------------------------------------------------------------------- profile
def in_polys(lat, lon, polys):
    import numpy as np
    from matplotlib.path import Path
    pts = np.column_stack([lat.ravel(), lon.ravel()])
    ok = np.isfinite(pts).all(axis=1)
    m = np.zeros(len(pts), bool)
    for p in polys:
        m[ok] |= Path(p).contains_points(pts[ok])
    return m.reshape(lat.shape)


def row_profile(anom, mask, min_px=5):
    """Median anomaly per row inside the mask, smoothed over SMOOTH rows; NaN for rows with too few pixels."""
    import numpy as np
    import warnings
    a = np.where(mask, anom, np.nan)
    n = np.isfinite(a).sum(axis=1)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        p = np.nanmedian(a, axis=1)
    p[n < min_px] = np.nan
    k = SMOOTH // 2
    out = np.full_like(p, np.nan)
    for i in range(len(p)):
        w = p[max(i - k, 0):i + k + 1]
        if np.isfinite(p[i]) and np.isfinite(w).any():
            out[i] = np.nanmean(w)
    return out


def peak(profile):
    """(row, value, half-width in rows) of the profile's maximum, or None."""
    import numpy as np
    if not np.isfinite(profile).any():
        return None
    i = int(np.nanargmax(profile))
    v = float(profile[i])
    half = v / 2.0
    lo = i
    while lo - 1 >= 0 and np.isfinite(profile[lo - 1]) and profile[lo - 1] >= half:
        lo -= 1
    hi = i
    while hi + 1 < len(profile) and np.isfinite(profile[hi + 1]) and profile[hi + 1] >= half:
        hi += 1
    return i, v, (hi - lo + 1) / 2.0


def band(lat, lon, mask, row, half_rows, point_km=POINT_KM):
    """Band polygon [[lat, lon] x4] around the stripe row across the masked pixels, and its half-width in km."""
    import numpy as np
    cols = np.nonzero(mask[row] & np.isfinite(lat[row]))[0]
    if len(cols) < 2:
        return None, None
    c0, c1 = int(cols[0]), int(cols[-1])
    r2 = row + 1 if row + 1 < lat.shape[0] else row - 1
    near, far = (lat[row, c0], lon[row, c0]), (lat[row, c1], lon[row, c1])
    dlat, dlon = lat[r2, c0] - lat[row, c0], lon[r2, c0] - lon[row, c0]
    if not (np.isfinite(dlat) and np.isfinite(dlon)):
        return None, None
    step_km = s1_rfi.km(lat[row, c0], lon[row, c0], lat[r2, c0], lon[r2, c0])
    if step_km <= 0:
        return None, None
    hw = max(half_rows * step_km, MIN_HALF_KM) + point_km
    f = hw / step_km                                     # in units of one row step
    ua, uo = dlat * f, dlon * f
    poly = [[near[0] - ua, near[1] - uo], [far[0] - ua, far[1] - uo],
            [far[0] + ua, far[1] + uo], [near[0] + ua, near[1] + uo]]
    return [[round(float(a), 5), round(float(o), 5)] for a, o in poly], round(hw, 2)


# ------------------------------------------------------------------------------------------------- area
def area_products(area, private):
    p = os.path.join(private, "s1rfi", area, "products.json")
    return json.load(open(p, encoding="utf-8"))["products"]


def product_of(prods, pass_id, t):
    pl, ab = pass_id.split("_")
    c = [p for p in prods if p["platform"] == pl and int(p["abs_orbit"]) == int(ab)
         and p["start"][:23] <= t[:23] <= (p["end"] or "9")[:23]]
    return c[0] if c else None


def cmd_fetch(area, private, workers=4):
    import numpy as np
    from concurrent.futures import ThreadPoolExecutor
    os.makedirs(OVR, exist_ok=True)
    prods = [p for p in area_products(area, private) if p.get("source") == "pc"]
    todo = [p for p in prods if not os.path.exists(cache_path(p["id"]))]
    pc = s1_rfi.PC()
    done, fail = 0, 0

    def one(p):
        ov = read_overview(pc, p)
        if ov is None:
            return False
        np.savez_compressed(cache_path(p["id"]), dn=ov["dn"], gcp=np.asarray(ov["gcp"]), H=ov["H"], W=ov["W"])
        return True

    with ThreadPoolExecutor(workers) as ex:
        for ok in ex.map(lambda p: _safe(one, p), todo):
            done += bool(ok)
            fail += not ok
    return {"area": area, "products": len(prods), "read": done, "failed": fail,
            "cached": len(prods) - len(todo)}


def _safe(fn, p):
    try:
        return fn(p)
    except Exception as ex:  # one product's read failure is counted, never fatal; never echo the URL
        print("read failed:", p["id"], s1_rfi.scrub(ex), file=sys.stderr)
        return False


def run_area(area, private, seed=0):
    """Stripes for every run of the area, the area's null threshold, the bands and the crossing fixes."""
    import numpy as np
    rows = s1_runs.load_rows(area, private)
    runs = s1_runs.find_runs(rows)
    prods = area_products(area, private)
    pts = [p for r in rows for p in r["poly"]]
    bbox = (min(p[1] for p in pts), min(p[0] for p in pts), max(p[1] for p in pts), max(p[0] for p in pts))
    G = RefGrid(bbox)
    pb = s1_runs.pass_bursts(rows)

    # one image per product: dB and positions
    imgs = {}
    for p in prods:
        ov = load_overview(p["id"])
        if ov is None:
            continue
        lat, lon = pixel_latlon(ov)
        imgs[p["id"]] = (to_db(ov["dn"]), lat, lon, p)
    geom_of = {p["id"]: "%d%s" % (int(p["rel_orbit"]), (p["direction"] or "?")[0].upper()) for p in prods}
    stacks = {}
    binned = {}
    for pid, (db, lat, lon, p) in imgs.items():
        binned[pid] = G.bin(db, lat, lon)
    by_pass = {}
    for pid in imgs:                                   # a pass's products are binned together into one layer
        p = imgs[pid][3]
        by_pass.setdefault((geom_of[pid], p["platform"], p["abs_orbit"]), []).append(pid)
    for (g, _, _), pids in by_pass.items():
        layer = binned[pids[0]].copy()
        for q in pids[1:]:
            layer = np.where(np.isfinite(layer), layer, binned[q])
        stacks.setdefault(g, []).append(layer)
    refs = {g: reference(L) for g, L in stacks.items()}

    def anomaly(pid):
        db, lat, lon, p = imgs[pid]
        i, j, ok = G.index(lat, lon)
        ref = refs.get(geom_of[pid])
        if ref is None:
            return None
        r = np.full(db.shape, np.nan)
        r[ok] = ref[i[ok], j[ok]]
        return db - r

    anoms = {}

    def measure(pass_id, t, polys):
        pr = product_of(prods, pass_id, t)
        if pr is None or pr["id"] not in imgs:
            return None
        pid = pr["id"]
        if pid not in anoms:
            anoms[pid] = anomaly(pid)
        an = anoms[pid]
        if an is None:
            return None
        db, lat, lon, _ = imgs[pid]
        m = in_polys(lat, lon, polys)
        pk = peak(row_profile(an, m))
        if pk is None:
            return None
        return {"pid": pid, "row": pk[0], "value": pk[1], "half_rows": pk[2], "mask": m}

    # null: windows of unflagged bursts, the median run length
    rng = np.random.default_rng(seed)
    L = int(np.median([r["n"] for r in runs])) if runs else 3
    null = []
    for (ps, sw), B in sorted(pb.items()):
        starts = [i for i in range(len(B) - L + 1)
                  if not any(b["flag"] for b in B[i:i + L])
                  and all(B[k + 1]["t"] - B[k]["t"] < s1_runs.GAP_S for k in range(i, i + L - 1))]
        for i in rng.permutation(starts)[:NULL_PER_PASS] if starts else []:
            w = B[int(i):int(i) + L]
            mm = measure(ps, w[len(w) // 2]["t0"], [b["poly"] for b in w])
            if mm is not None:
                null.append(mm["value"])
    thr = float(np.percentile(null, NULL_PCT)) if len(null) >= 20 else None

    # stripes for runs
    stripes = []
    bursts_of = {}
    for (ps, sw), B in pb.items():
        bursts_of[(ps, sw)] = B
    for ru in runs:
        B = [b for b in bursts_of[(ru["pass"], ru["swath"])] if ru["t_first"] <= b["t0"] <= ru["t_last"]]
        mm = measure(ru["pass"], ru["peak_t"], [b["poly"] for b in B])
        if mm is None:
            continue
        keep = thr is not None and mm["value"] > thr
        rec = {"pass": ru["pass"], "geom": ru["geom"], "swath": ru["swath"], "n": ru["n"], "peak_t": ru["peak_t"],
               "excess_db": round(mm["value"], 2), "stripe": keep}
        if keep:
            db, lat, lon, _ = imgs[mm["pid"]]
            poly, hw = band(lat, lon, mm["mask"], mm["row"], mm["half_rows"])
            if poly is None:
                rec["stripe"] = False
            else:
                rec.update({"box": poly, "half_km": hw,
                            "centre": [round(float(np.mean([p[0] for p in poly])), 5),
                                       round(float(np.mean([p[1] for p in poly])), 5)]})
        stripes.append(rec)
    bands = [s for s in stripes if s["stripe"]]
    fixes, facts = s1_runs.crossing(rows, bands, bbox, cell=CELL_DEG)
    for f in fixes:                                    # error at least the widest crossing band's half-width
        hws = [s["half_km"] for s in bands if s["geom"] in f["geoms_hit"]
               and _inside(f["lat"], f["lon"], s["box"])]
        if hws:
            f["err_km"] = round(max(f["err_km"], max(hws)), 1)
    return {"rows": rows, "runs": runs, "stripes": stripes, "null": null, "threshold": thr,
            "fixes": fixes, "facts": facts, "images": len(imgs), "products": len(prods)}


def _inside(lat, lon, poly):
    from matplotlib.path import Path
    return bool(Path(poly).contains_point((lat, lon)))


def write_out(area, private, res):
    out = {"area": area, "method": "s1-stripe",
           "rule": {"factor": FACTOR, "ref_cell": REF_CELL, "min_ref": MIN_REF, "smooth": SMOOTH,
                    "null_pct": NULL_PCT, "point_km": POINT_KM, "cell_deg": CELL_DEG},
           "images": res["images"], "products": res["products"], "threshold_db": res["threshold"],
           "null_n": len(res["null"]), "runs": len(res["runs"]), "stripes": res["stripes"], "fixes": res["fixes"]}
    p = os.path.join(private, "s1rfi", area, "stripes.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1)
    return p


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch")
    f.add_argument("--area", required=True)
    f.add_argument("--private", default=os.path.join(ROOT, "private"))
    a = sub.add_parser("fix")
    a.add_argument("--area", required=True)
    a.add_argument("--private", default=os.path.join(ROOT, "private"))
    t = sub.add_parser("test")
    t.add_argument("--areas", nargs="+", required=True)
    t.add_argument("--refs", required=True, help="JSON {area: {id, lat, lon}}")
    t.add_argument("--control", nargs="*", default=[])
    t.add_argument("--private", default=os.path.join(ROOT, "private"))
    t.add_argument("--out")
    args = ap.parse_args(argv)
    if args.cmd == "fetch":
        print(json.dumps(cmd_fetch(args.area, args.private)))
        return
    if args.cmd == "fix":
        res = run_area(args.area, args.private)
        p = write_out(args.area, args.private, res)
        print(json.dumps({"area": args.area, "stripes": sum(s["stripe"] for s in res["stripes"]),
                          "runs": len(res["runs"]), "threshold_db": res["threshold"], "fixes": len(res["fixes"]),
                          "out": p}))
        return
    refs = json.load(open(args.refs, encoding="utf-8"))
    out = {"areas": {}, "control": {}}
    for ar in args.areas + args.control:
        res = run_area(ar, args.private)
        write_out(ar, args.private, res)
        info = {"images": res["images"], "products": res["products"], "runs": len(res["runs"]),
                "stripes": sum(s["stripe"] for s in res["stripes"]), "threshold_db": res["threshold"],
                "null_n": len(res["null"]),
                "median_err_km": sorted(f["err_km"] for f in res["fixes"])[len(res["fixes"]) // 2]
                if res["fixes"] else None}
        if ar in args.control:
            info.update({"fixes": len(res["fixes"]), "passed": len(res["fixes"]) == 0})
            out["control"][ar] = info
        else:
            j = s1_runs.judge(res["fixes"], res["facts"], refs[ar]) if ar in refs else {"fixes": len(res["fixes"])}
            j.update(info)
            out["areas"][ar] = j
    s = json.dumps(out, indent=1, default=str)
    if args.out:
        open(args.out, "w", encoding="utf-8").write(s)
    print(s)


if __name__ == "__main__":
    main()
