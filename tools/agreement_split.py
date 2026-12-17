#!/usr/bin/env python3
"""agreement_split.py: why the outside check's hit rate fell from August 2026, split by region, month and cause.

A separate dated test (17 Dec 2026, docs/validation/agreement.md, "Why the hit rate fell"), on the same inputs and
rules as tools/agreement.py. It leaves the published rule and figures alone: every alternative reading here is
reported beside the published one and never scored for the pass marks. Output is statistics about the comparison
only (counts, rates, pooled shares and their ratios), never GPSJam's cell values.

  python tools/agreement_split.py NF_DIR GJ_DIR OUT_JSON [SITE_DIR]

NF_DIR holds <day>.map.json, GJ_DIR <day>-h3_4.csv (as for agreement.py run); SITE_DIR, if given, names regions.

What it measures, over scored region-days (both sources cover the region; agreement.py's rules):
  misses by kind   each region-day GPSJam has at jamming scale and Noisefloor does not, put in the first kind that
                   holds: A Noisefloor has under 5 aircraft in all but two or fewer of GPSJam's high cells; B Noisefloor
                   has 2 high cells (one short of the mark); C Noisefloor's raw count (before post-exposure and
                   suspect removal, column bad_raw) reaches the mark; D Noisefloor has 3+ cells scoring 5 or more;
                   E the rest
  strength         GPSJam's jamming-scale region-days by its number of high cells (3-4, 5-9, 10+), the hit rate in
                   each, and the hit rate the month would have had at each band's rate before the split day
  regions          misses and hits per 30 days before and after the split day, largest rise first
  new regions      region-days from regions scored on fewer than 30 days before the split day
  quiet regions    regions scored on 400+ days and never at jamming scale in either source: pooled severe shares
  Baltic box       53.5-61N 19-31E, where position loss rose from August 2026 (docs/validation/position-loss.md)
  readings         hit rate and false-alarm ratio by month with Noisefloor read as bad_raw, a 2-cell mark, a cell
                   score of 5, and bad_any (days whose map carries it); GPSJam's side unchanged
"""
import collections
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import agreement as A  # noqa: E402

SPLIT = "2026-08-01"
NEW_MIN_DAYS = 30
QUIET_MIN_DAYS = 400
BALTIC = (53.5, 61.0, 19.0, 31.0)       # lat min, lat max, lon min, lon max
TOP = 25
F = ["nf_cov", "gj_cov", "nf_high", "nf_high_raw", "nf_high_any", "nf_s5", "gj_high",
     "sh_nf_ac", "sh_nf_live", "sh_nf_raw", "sh_gj_ac", "sh_gj_bad", "gjh_nf_unscored"]
K = {k: i for i, k in enumerate(F)}
KINDS = {"A": "Noisefloor has under 5 aircraft in most of GPSJam's high cells",
         "B": "Noisefloor one cell short (2 high cells)",
         "C": "Noisefloor's raw count, before post-exposure and suspect removal, at jamming scale",
         "D": "Noisefloor has 3 or more cells scoring 5 to 10",
         "E": "Noisefloor reads lower in the cells it scores (other)"}


def read_nf(doc):
    """{res-4 cell: (aircraft, bad_live, bad_raw, bad_any or None)} for cells with 3+ aircraft."""
    cols = doc["cols"]
    ih, ia, il, ir = (cols.index(x) for x in ("h3", "aircraft", "bad_live", "bad_raw"))
    iy = cols.index("bad_any") if "bad_any" in cols else None
    return {c[ih]: (c[ia], c[il], c[ir], c[iy] if iy is not None else None)
            for c in doc["cells"] if c[ia] >= A.COVER_MIN_AIRCRAFT}


def day_rows(nf, gj, parent):
    """{res-2 region: [F]} for one day, and whether every cell carries bad_any."""
    rows = {}

    def row(c):
        r = parent(c)
        if r not in rows:
            rows[r] = [0] * len(F)
        return rows[r]

    for c, (a, bl, br, by) in nf.items():
        x = row(c)
        x[K["nf_cov"]] += 1
        if a >= A.SCORE_MIN_AIRCRAFT:
            s = A.score(a, bl)
            x[K["nf_high"]] += s >= A.HIGH
            x[K["nf_s5"]] += s >= 5
            x[K["nf_high_raw"]] += A.score(a, br) >= A.HIGH
            if by is not None:
                x[K["nf_high_any"]] += A.score(a, by) >= A.HIGH
    for c, (a, b) in gj.items():
        x = row(c)
        x[K["gj_cov"]] += 1
        if a < A.SCORE_MIN_AIRCRAFT:
            continue
        n = nf.get(c)
        nf_ok = n is not None and n[0] >= A.SCORE_MIN_AIRCRAFT
        if A.score(a, b) >= A.HIGH:
            x[K["gj_high"]] += 1
            x[K["gjh_nf_unscored"]] += not nf_ok
        if nf_ok:
            for k, v in (("sh_nf_ac", n[0]), ("sh_nf_live", n[1]), ("sh_nf_raw", n[2]), ("sh_gj_ac", a), ("sh_gj_bad", b)):
                x[K[k]] += v
    return rows, all(v[3] is not None for v in nf.values())


def g(x, k):
    return x[K[k]]


def scored(x):
    return g(x, "nf_cov") >= A.COVER_MIN_CELLS and g(x, "gj_cov") >= A.COVER_MIN_CELLS


def gj_det(x):
    return g(x, "gj_high") >= A.REGION_HIGH_CELLS


def nf_det(x, k="nf_high", mark=A.REGION_HIGH_CELLS):
    return g(x, k) >= mark


def miss_kind(x):
    if g(x, "gj_high") - g(x, "gjh_nf_unscored") < A.REGION_HIGH_CELLS:
        return "A"
    if g(x, "nf_high") == A.REGION_HIGH_CELLS - 1:
        return "B"
    if nf_det(x, "nf_high_raw"):
        return "C"
    if nf_det(x, "nf_s5"):
        return "D"
    return "E"


def band(n):
    return "3-4" if n <= 4 else "5-9" if n <= 9 else "10+"


def _r(x, k=3):
    return None if x is None else round(x, k)


def _q(n, d, k=3):
    return _r(n / d, k) if d else None


def share(b, a):
    return 100 * b / a if a else None


def report(days, latlng=None, namer=None, split=SPLIT):
    """days: {day: (rows, any_ok)}. latlng(region) -> (lat, lon) for the Baltic box; namer(region) -> name."""
    months = sorted({d[:7] for d in days})
    after = lambda d: d >= split  # noqa: E731
    n_days = collections.Counter("after" if after(d) else "before" for d in days)
    scored_before = collections.Counter()
    ever = collections.Counter()
    for d, (rows, _) in days.items():
        for r, x in rows.items():
            if scored(x):
                ever[r, "n"] += 1
                ever[r, "det"] += gj_det(x) or nf_det(x)
                if not after(d):
                    scored_before[r] += 1
    quiet = {r for (r, k), v in ever.items() if k == "n" and v >= QUIET_MIN_DAYS and not ever[r, "det"]}
    baltic = set()
    if latlng:
        lo, hi, w, e = BALTIC
        baltic = {r for rows, _ in days.values() for r in rows if lo <= latlng(r)[0] <= hi and w <= latlng(r)[1] <= e}

    M = collections.defaultdict(collections.Counter)
    per_region = collections.defaultdict(collections.Counter)
    for d, (rows, any_ok) in days.items():
        m, p = d[:7], ("after" if after(d) else "before")
        c = M[m]
        c["days"] += 1
        for r, x in rows.items():
            q = "quiet" if r in quiet else None
            for k in ("sh_nf_ac", "sh_nf_live", "sh_gj_ac", "sh_gj_bad"):
                c["world_" + k] += g(x, k)
                if q:
                    c["quiet_" + k] += g(x, k)
            c["nf_cells"] += g(x, "nf_cov")
            c["gj_cells"] += g(x, "gj_cov")
            if r in baltic:
                for k in ("sh_nf_ac", "sh_nf_live", "sh_nf_raw", "sh_gj_ac", "sh_gj_bad"):
                    c["baltic_" + k] += g(x, k)
            if not scored(x):
                continue
            c["regions_scored"] += 1
            gd = gj_det(x)
            for name, nd in (("published", nf_det(x)), ("raw", nf_det(x, "nf_high_raw")),
                             ("two_cells", nf_det(x, mark=2)), ("score5", nf_det(x, "nf_s5"))) + \
                    ((("bad_any", nf_det(x, "nf_high_any")),) if any_ok else ()):
                c[name + "_" + ("hit" if nd and gd else "fa" if nd else "miss" if gd else "neither")] += 1
            if r in baltic:
                c["baltic_hit"] += gd and nf_det(x)
                c["baltic_miss"] += gd and not nf_det(x)
            if not gd:
                continue
            b = band(g(x, "gj_high"))
            c["band_" + b] += 1
            c["band_" + b + "_hit"] += nf_det(x)
            new = scored_before[r] < NEW_MIN_DAYS
            per_region[r][p + "_" + ("hit" if nf_det(x) else "miss")] += 1
            for k in ("sh_nf_ac", "sh_nf_live", "sh_gj_ac", "sh_gj_bad"):
                per_region[r][p + "_" + k] += g(x, k)
                c["det_" + k] += g(x, k)
            if nf_det(x):
                c["new_hit" if new else "old_hit"] += 1
            else:
                c["new_miss" if new else "old_miss"] += 1
                c["kind_" + miss_kind(x)] += 1
                if any_ok:
                    c["any_days_miss"] += 1
                    c["any_days_miss_any_detects"] += nf_det(x, "nf_high_any")
                    c["any_days_miss_raw_detects"] += nf_det(x, "nf_high_raw")

    bands = ("3-4", "5-9", "10+")
    base = {b: _q(sum(M[m]["band_" + b + "_hit"] for m in months if m < split[:7]),
                  sum(M[m]["band_" + b] for m in months if m < split[:7]), 6) for b in bands}

    def rates(c, name):
        h, mi, fa = c[name + "_hit"], c[name + "_miss"], c[name + "_fa"]
        return {"hit_rate": _q(h, h + mi), "false_alarm_ratio": _q(fa, h + fa)} if h + mi else None

    out_months = []
    for m in months:
        c = M[m]
        n_det = sum(c["band_" + b] for b in bands)
        known = all(base[b] is not None for b in bands if c["band_" + b])
        exp = sum(c["band_" + b] * (base[b] or 0) for b in bands) / n_det if n_det and known else None
        ratio = lambda p: _r(share(c[p + "sh_nf_live"], c[p + "sh_nf_ac"]) / share(c[p + "sh_gj_bad"], c[p + "sh_gj_ac"]), 2) \
            if c[p + "sh_gj_bad"] and c[p + "sh_nf_ac"] else None  # noqa: E731
        out_months.append({
            "month": m, "days": c["days"],
            "hits": c["published_hit"], "misses": c["published_miss"], "hit_rate": rates(c, "published")["hit_rate"]
            if rates(c, "published") else None,
            "misses_by_kind": {k: c["kind_" + k] for k in KINDS},
            "by_strength": {b: {"region_days": c["band_" + b], "hit_rate": _q(c["band_" + b + "_hit"], c["band_" + b])} for b in bands},
            "hit_rate_from_mix_alone": _r(exp),
            "new_regions": {"hits": c["new_hit"], "misses": c["new_miss"]},
            "hit_rate_old_regions": _q(c["old_hit"], c["old_hit"] + c["old_miss"]),
            "coverage": {"nf_cells_per_day": round(c["nf_cells"] / c["days"]), "gj_cells_per_day": round(c["gj_cells"] / c["days"]),
                         "nf_to_gj_cells": _q(c["nf_cells"], c["gj_cells"]),
                         "nf_to_gj_aircraft_shared_cells": _q(c["world_sh_nf_ac"], c["world_sh_gj_ac"]),
                         "regions_scored_per_day": round(c["regions_scored"] / c["days"])},
            "gj_detected_days_shares_pct": {"nf": _r(share(c["det_sh_nf_live"], c["det_sh_nf_ac"]), 2),
                                            "gj": _r(share(c["det_sh_gj_bad"], c["det_sh_gj_ac"]), 2)},
            "shares_pct": {"world_nf": _r(share(c["world_sh_nf_live"], c["world_sh_nf_ac"])),
                           "world_gj": _r(share(c["world_sh_gj_bad"], c["world_sh_gj_ac"])),
                           "quiet_nf": _r(share(c["quiet_sh_nf_live"], c["quiet_sh_nf_ac"])),
                           "quiet_gj": _r(share(c["quiet_sh_gj_bad"], c["quiet_sh_gj_ac"]))},
            "baltic": {"nf_to_gj_aircraft": _q(c["baltic_sh_nf_ac"], c["baltic_sh_gj_ac"], 2),
                       "share_ratio_live": ratio("baltic_"),
                       "share_ratio_raw": _r(share(c["baltic_sh_nf_raw"], c["baltic_sh_nf_ac"]) /
                                             share(c["baltic_sh_gj_bad"], c["baltic_sh_gj_ac"]), 2)
                       if c["baltic_sh_gj_bad"] and c["baltic_sh_nf_ac"] else None,
                       "gj_share_pct": _r(share(c["baltic_sh_gj_bad"], c["baltic_sh_gj_ac"]), 1),
                       "hits": c["baltic_hit"], "misses": c["baltic_miss"]} if baltic else None,
            "readings": {k: rates(c, k) for k in ("published", "raw", "two_cells", "score5", "bad_any")},
            "misses_on_bad_any_days": {"misses": c["any_days_miss"], "bad_any_detects": c["any_days_miss_any_detects"],
                                       "bad_raw_detects": c["any_days_miss_raw_detects"]} if c["any_days_miss"] else None})

    rise = []
    for r, c in per_region.items():
        mb, ma = 30 * c["before_miss"] / max(1, n_days["before"]), 30 * c["after_miss"] / max(1, n_days["after"])
        hb, ha = 30 * c["before_hit"] / max(1, n_days["before"]), 30 * c["after_hit"] / max(1, n_days["after"])
        sh = [share(c[p + "_sh_gj_bad"], c[p + "_sh_gj_ac"]) for p in ("before", "after")]
        rt = [_r(share(c[p + "_sh_nf_live"], c[p + "_sh_nf_ac"]) / s, 2) if s and c[p + "_sh_nf_ac"] else None
              for p, s in zip(("before", "after"), sh)]
        rise.append({"h3_2": r, "name": namer(r) if namer else None, "misses_per_30d": [_r(mb, 1), _r(ma, 1)],
                     "hits_per_30d": [_r(hb, 1), _r(ha, 1)],
                     "gj_detected_days": {"gj_share_pct": [_r(v, 1) for v in sh], "nf_to_gj_share": rt},
                     "_d": ma - mb})
    rise.sort(key=lambda z: -z["_d"])
    total_rise = sum(z["_d"] for z in rise if z["_d"] > 0)
    net = sum(z["_d"] for z in rise)
    top10 = {z["h3_2"] for z in rise[:10]}
    for z in rise:
        z.pop("_d")
    without = []
    for m in months:
        h = mi = 0
        for d, (rows, _) in days.items():
            if d[:7] != m:
                continue
            for r, x in rows.items():
                if r in top10 or not scored(x) or not gj_det(x):
                    continue
                h += nf_det(x)
                mi += not nf_det(x)
        without.append({"month": m, "hit_rate": _q(h, h + mi)})
    return {"split": split, "days": {"before": n_days["before"], "after": n_days["after"]},
            "kinds": KINDS, "strength_base_hit_rates": {b: _r(v) for b, v in base.items()},
            "quiet_regions": len(quiet), "baltic_regions": len(baltic), "baltic_box": BALTIC,
            "months": out_months,
            "regions": {"misses_per_30d_rise_sum": _r(total_rise, 1), "misses_per_30d_net": _r(net, 1),
                        "top10_share_of_rise": _q(sum(max(0, 30 * per_region[r]["after_miss"] / max(1, n_days["after"]) -
                                                         30 * per_region[r]["before_miss"] / max(1, n_days["before"]))
                                                      for r in top10), total_rise, 2),
                        "largest_rise": rise[:TOP], "hit_rate_without_top10": without},
            "credit": A.CREDIT, "terms": A.TERMS}


def load(nf_dir, gj_dir):
    import h3
    par = {}

    def parent(c):
        p = par.get(c)
        if p is None:
            p = par[c] = h3.cell_to_parent(c, 2)
        return p

    days = {}
    for d in A.days_in(nf_dir):
        p = os.path.join(gj_dir, f"{d}-h3_4.csv")
        if not os.path.exists(p):
            continue
        with open(p, "rb") as f:
            gj = A.read_gpsjam(A.as_text(f.read()))
        if gj is None:
            continue
        with open(os.path.join(nf_dir, f"{d}.map.json"), encoding="utf-8") as f:
            days[d] = day_rows(read_nf(json.load(f)), gj, parent)
    return days


def main(argv):
    if len(argv) not in (4, 5):
        print(__doc__)
        return 2
    import h3
    days = load(argv[1], argv[2])
    rep = report(days, latlng=h3.cell_to_latlng, namer=A.namer_for(argv[4]) if len(argv) == 5 else None)
    with open(argv[3], "w", encoding="utf-8", newline="\n") as f:
        json.dump(rep, f, ensure_ascii=False, indent=1)
    for m in rep["months"]:
        print(m["month"], m["hit_rate"], m["hit_rate_from_mix_alone"], m["misses_by_kind"])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
