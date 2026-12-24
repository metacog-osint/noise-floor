#!/usr/bin/env python3
"""swarm_checks.py: checks of the Swarm layer against aircraft, Sentinel-6A and natural-cause control areas.

  python tools/swarm_checks.py [--set used|heldout] [--ref DIR]

The checks, their marks and the day lists are fixed in docs/validation/swarm.md. REF holds aircraft/<day>.parquet (the
daily H3 res-4 tables of the pnt-data releases) and s6/<day>.s6.json (the s6-data release). Prints JSON.
"""
import argparse
import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import cosmic2_rfi as C2  # noqa: E402
import cygnss_checks as K  # noqa: E402
import cygnss_rfi as C  # noqa: E402
import swarm_rfi as S  # noqa: E402

THRESHOLD = 0.447                   # T: clean cells' 95th-percentile score on the setting days, 8 and 12 Dec 2026
SETTING = ["2026-12-08", "2026-12-12"]
FIRST = ["2026-12-10", "2026-12-14", "2026-12-16", "2026-12-18", "2026-12-20"]
HELDOUT = ["2025-10-01", "2025-10-20", "2025-11-08", "2025-11-27", "2025-12-16", "2026-01-04", "2026-01-23",
           "2026-02-11", "2026-03-02", "2026-03-21", "2026-04-09", "2026-04-28", "2026-05-17", "2026-06-05",
           "2026-06-24", "2026-07-13", "2026-08-01", "2026-08-20", "2026-09-08", "2026-09-27", "2026-10-16"]
STORM = ["2025-11-12", "2026-01-20", "2026-03-22"]
# Natural-cause control areas: ionospheric flicker is strong here and no GPS interference is known. (s, n, w, e)
NATURAL = {"Equatorial South America and Atlantic": (-35.0, -12.0, -80.0, -20.0),
           "Equatorial Pacific": (-20.0, 20.0, -170.0, -130.0),
           "Arctic North America": (60.0, 82.0, -165.0, -45.0),
           "Southern Ocean and Antarctica": (-85.0, -52.0, -180.0, 180.0)}
SPRING = ["2026-03-02", "2026-03-21", "2026-04-09", "2026-04-28", "2026-05-17"]
PLACES = {"Angarsk": (52.7, 102.3), "Ulan-Ude": (51.8, 106.5), "Kabul": (34.5, 69.2), "Atyrau": (45.0, 51.5),
          "Andaman Sea": (15.3, 96.6), "Minsk": (53.7, 29.1), "Tbilisi": (42.5, 44.3), "Kirov": (60.2, 45.3),
          "Addis Ababa": (9.0, 38.7), "Khartoum": (15.6, 32.5), "Tripoli": (32.5, 13.5), "Bamako": (14.0, -6.0),
          "Sanaa": (15.4, 44.2), "Pyongyang": (39.0, 125.8), "Barents Sea": (72.0, 38.0), "Sea of Okhotsk": (54.0, 150.0)}


def rate(v, t=THRESHOLD):
    return round(float(np.mean(np.asarray(v) >= t)), 4) if len(v) else None


def auc(a, b):
    v = C.auc(a, b)
    return None if v is None else round(float(v), 3)


def boxed(grids, days, box):
    return [r["score"] for d in days if d in grids for r in grids[d].values() if C.in_box(r["lat"], r["lon"], box)]


def pairs(grids, days):
    P = C2.pairs_for([d for d in days if d in grids], 2, S.RADIUS_KM, False, lambda d, *a, **k: grids.get(d))
    return [{"day": p[5], "h3": p[6], "lat": p[3], "lon": p[4], "med_db": p[0], "share": p[1]} for p in P]


def sentinel6(grids, days, ref):
    """Scores where Sentinel-6A raised the cell and where it did not: over all cells, and where aircraft can't judge."""
    out = {"all": ([], []), "blind": ([], [])}
    for d in days:
        p = os.path.join(ref, "s6", f"{d}.s6.json")
        if d not in grids or not os.path.exists(p):
            continue
        up = {c[0] for c in json.load(open(p, encoding="utf-8"))["cells"]}
        ac = C.aircraft(d, 2) or {}
        for h, r in grids[d].items():
            i = 0 if h in up else 1
            out["all"][i].append(r["score"])
            if ac.get(h, [0])[0] < C.PAIR_MIN_AIRCRAFT:
                out["blind"][i].append(r["score"])
    return out


def run(days, ref, first_jam=None):
    grids = {d: g for d in days + (STORM if days == HELDOUT else []) for g in [S.read_grid(d)] if g}
    P = pairs(grids, days)
    reg = K.region_heldout(P)
    jam, clean = [p for p in P if p["share"] >= C.JAM_SHARE], [p for p in P if p["share"] < C.CLEAN_SHARE]
    s6 = sentinel6(grids, days, ref)
    jd = [p["med_db"] for p in jam]
    cd = [p["med_db"] for p in clean]
    out = {"days": [d for d in days if d in grids], "missing": [d for d in days if d not in grids],
           "jam": len(jam), "clean": len(clean), "pooled_auc": reg.get("pooled_auc"),
           "lowest_without_a_region": reg.get("min_judged_auc_without"),
           "jam_flagged": rate(jd), "clean_flagged": rate(cd), "clean_p95": round(float(np.percentile(cd, 95)), 4),
           "control_flagged": rate([v for b in C.BOXES["control"].values() for v in boxed(grids, days, b)]),
           "natural": {n: {"cell_days": len(v), "flagged": rate(v), "p95": round(float(np.percentile(v, 95)), 3)}
                       for n, b in NATURAL.items() for v in [boxed(grids, days, b)]},
           "s6_all_auc": auc(*s6["all"]), "s6_blind_auc": auc(*s6["blind"]),
           "s6_blind_n": [len(x) for x in s6["blind"]], "s6_blind_flagged": [rate(x) for x in s6["blind"]],
           "regions": [{k: r[k] for k in ("jam", "days", "lat", "lon", "boxes", "own_auc", "auc_without", "judged")}
                       for r in reg.get("regions", [])]}
    if first_jam is not None:
        la, lo = (np.array([p[k] for p in first_jam]) for k in ("lat", "lon"))
        new = [p for p in jam if K.km(p["lat"], p["lon"], la, lo).min() > K.REGION_LINK_KM]
        out["new_places"] = {"cell_days": len(new), "days": len({p["day"] for p in new}),
                             "auc": auc([p["med_db"] for p in new], cd), "flagged": rate([p["med_db"] for p in new])}
    if days == HELDOUT:
        out["storm"] = {n: {d: rate(boxed(grids, [d], b)) for d in STORM if d in grids} for n, b in NATURAL.items()}
        g = C.BOXES["known"]["Persian Gulf"]
        w = [d for d in days if d < "2026-03-01"]
        out["gulf_spring_minus_winter"] = round(float(np.mean(boxed(grids, SPRING, g)) - np.mean(boxed(grids, w, g))), 3)
    import h3
    out["places"] = {}
    for n, (la, lo) in PLACES.items():
        h = h3.latlng_to_cell(la, lo, 2)
        v = [grids[d][h]["score"] for d in days if d in grids and h in grids[d]]
        up = sum(any(c[0] == h for c in json.load(open(p, encoding="utf-8"))["cells"]) for d in days
                 for p in [os.path.join(ref, "s6", f"{d}.s6.json")] if os.path.exists(p))
        out["places"][n] = [sum(x >= THRESHOLD for x in v), len(v), round(float(np.median(v)), 3), up]
    return out, jam


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--set", choices=("used", "heldout"), default="used")
    ap.add_argument("--ref", default=os.path.join(S.DATA, "ref"))
    a = ap.parse_args()
    C.AIRCRAFT_DIR = os.path.join(a.ref, "aircraft")
    first, jam = run(FIRST, a.ref)
    if a.set == "used":
        out = {"setting": run(SETTING, a.ref)[0], "first": first}
    else:
        out = run(HELDOUT, a.ref, jam + run(SETTING, a.ref)[1])[0]
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
