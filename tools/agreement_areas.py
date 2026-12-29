#!/usr/bin/env python3
"""agreement_areas.py: Noisefloor's watched areas beside GPSJam's reading of the same areas, pooled over 30 days.

The outside check (tools/agreement.py, docs/validation/agreement.md) scores whole regions and says how often the two
maps agree that there is interference. This file says how far apart their shares are in each watched area, which are
latitude and longitude boxes, so the Today page can put that beside its figures.

  share    100 x aircraft with severe GPS error / aircraft, summed over the area's H3 res-4 cells with 3+ aircraft and
           over the days that have both files. Noisefloor's side is bad_live, the measure in the page's table; GPSJam's
           is its own count of bad aircraft, whose rule it does not publish
  ratio    Noisefloor's share / GPSJam's
  shared   the same, over only the cells where both maps have 3+ aircraft, to show whether different coverage
           accounts for the gap
  differs  the ratio is 2 or more, or 1/2 or less, and either share is 2% or more

It measures how far apart two maps are and gives no cause. GPSJam is a comparison only (registry row gpsjam): this file
carries sums over an area and 30 days, never GPSJam's cell values.

  python tools/agreement_areas.py site RELEASE_DIR SITE_DIR CACHE_DIR   # deploy, after agreement.py site: GPSJam days
                                                                        # from its cache, nothing fetched
  python tools/agreement_areas.py run NF_DIR GJ_DIR TREND_JSON OUT_JSON # from folders of both maps' files
Boxes come from SITE_DIR/data/trend.json (tools/export_site_data.py DAILY_AREAS). Needs h3.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import agreement as A  # noqa: E402

CONTRACT = "nf-agreement-areas/1"
DAYS = 30
FACTOR = 2.0              # the page says the maps differ at this ratio, or its inverse
MIN_SHARE = 2.0           # and only where either share reaches this many percent
MIN_DAYS = 15             # days with both files before an area is compared
K = ("nf_ac", "nf_bad", "gj_ac", "gj_bad", "sh_nf_ac", "sh_nf_bad", "sh_gj_ac", "sh_gj_bad")


def latlng(cell, _seen={}):  # noqa: B006 - the same cells come back every day
    if cell not in _seen:
        import h3
        _seen[cell] = h3.cell_to_latlng(cell)
    return _seen[cell]


def in_box(cell, box):
    """The cell's centre is in the box (tools/export_site_data.py in_box)."""
    lat, lon = latlng(cell)
    return box[0] <= lat <= box[1] and box[2] <= lon <= box[3]


def day_sums(nf, gj, boxes):
    """{area: sums in the order of K} for one day. nf: agreement.read_map(); gj: agreement.read_gpsjam(). Both keep
    only cells with 3+ aircraft."""
    out = {}
    for name, box in boxes.items():
        s = dict.fromkeys(K, 0)
        for c, (a, b, _) in nf.items():
            if in_box(c, box):
                s["nf_ac"] += a
                s["nf_bad"] += b
                if c in gj:
                    s["sh_nf_ac"] += a
                    s["sh_nf_bad"] += b
                    s["sh_gj_ac"] += gj[c][0]
                    s["sh_gj_bad"] += gj[c][1]
        for c, (a, b) in gj.items():
            if in_box(c, box):
                s["gj_ac"] += a
                s["gj_bad"] += b
        out[name] = [s[k] for k in K]
    return out


def _share(bad, ac):
    return 100 * bad / ac if ac else None


def differs(nf, gj):
    """The two shares are a factor of FACTOR or more apart and one of them is large enough to matter."""
    if nf is None or gj is None or max(nf, gj) < MIN_SHARE:
        return False
    return max(nf, gj) >= FACTOR * min(nf, gj)


def area_row(name, box, sums, days):
    s = dict(zip(K, sums))
    nf, gj = _share(s["nf_bad"], s["nf_ac"]), _share(s["gj_bad"], s["gj_ac"])
    snf, sgj = _share(s["sh_nf_bad"], s["sh_nf_ac"]), _share(s["sh_gj_bad"], s["sh_gj_ac"])
    return {"name": name, "box": box, "days": days,
            "noisefloor_share": A._r(nf, 2), "gpsjam_share": A._r(gj, 2), "ratio": A._r(A._ratio(nf, gj) if nf is not None else None, 2),
            "noisefloor_aircraft_cells": s["nf_ac"], "gpsjam_aircraft_cells": s["gj_ac"],
            "shared_cells": {"noisefloor_share": A._r(snf, 2), "gpsjam_share": A._r(sgj, 2),
                             "ratio": A._r(A._ratio(snf, sgj) if snf is not None else None, 2)},
            "differs": days >= MIN_DAYS and differs(nf, gj)}


def build(days, boxes, out):
    """days: {day: day_sums()}. Writes the file and returns it."""
    use = sorted(days)[-DAYS:]
    rows = [area_row(n, b, [sum(days[d][n][i] for d in use) for i in range(len(K))], len(use)) for n, b in boxes.items()]
    doc = {"contract": CONTRACT, "method": "tools/agreement_areas.py; " + A.METHOD, "credit": A.CREDIT, "terms": A.TERMS,
           "first_day": use[0], "last_day": use[-1], "days": len(use),
           "rule": f"differs: the pooled shares are a factor of {FACTOR:g} or more apart, either is {MIN_SHARE:g}% or more, "
                   f"and {MIN_DAYS} or more days have both files", "areas": rows}
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    A._write(out, doc)
    return doc


def read_boxes(path):
    with open(path, encoding="utf-8") as f:
        return {n: r["box"] for n, r in json.load(f)["regions"].items() if r.get("box")}


def collect(nf_dir, boxes, gpsjam):
    """The newest DAYS days that have both files. gpsjam(day): the CSV's bytes, or None."""
    days = {}
    for d in reversed(A.days_in(nf_dir)):
        if len(days) == DAYS:
            break
        raw = gpsjam(d)
        gj = A.read_gpsjam(A.as_text(raw)) if raw else None
        if gj is None:
            continue
        with open(os.path.join(nf_dir, f"{d}.map.json"), encoding="utf-8") as f:
            days[d] = day_sums(A.read_map(json.load(f)), gj, boxes)
    return days


def _bytes(path):
    if not os.path.exists(path):
        return None
    with open(path, "rb") as f:
        return f.read()


def main(argv):
    if len(argv) == 5 and argv[1] == "site":
        release, site, cache = argv[2:]
        boxes = read_boxes(os.path.join(site, "data", "trend.json"))
        days = collect(release, boxes, lambda d: _bytes(os.path.join(cache, "agreement-gpsjam", f"{d}.csv.gz")))
        out = os.path.join(site, "data", "agreement", "areas.json")
    elif len(argv) == 6 and argv[1] == "run":
        boxes = read_boxes(argv[4])
        days = collect(argv[2], boxes, lambda d: _bytes(os.path.join(argv[3], f"{d}-h3_4.csv")))
        out = argv[5]
    else:
        print(__doc__)
        return 2
    if not days:
        print("agreement by watched area: no day has both files")
        return 0
    doc = build(days, boxes, out)
    print(f"agreement by watched area: {doc['days']} days, {sum(r['differs'] for r in doc['areas'])} of {len(doc['areas'])} areas differ")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
