#!/usr/bin/env python3
"""agreement.py: Noisefloor's jamming readings scored against GPSJam's daily files, by H3 res-2 region and UTC day.

Rules (pre-registered 16 Dec 2026, before the full run): docs/validation/agreement.md. In short:
  cell     H3 res-4, 5+ aircraft; score 100 x max(bad - 1, 0) / aircraft; low < 2, medium 2 to < 10, high >= 10
  covers   a source covers a res-2 region on a day when 10+ of its res-4 cells have 3+ aircraft in that source
  detects  3+ high res-4 cells in the region (the board's "jamming scale", tools/board.py jam_regions)
  scored   region-days both sources cover; hit rate, false-alarm ratio and false-alarm rate over those
  levels   cell-days with 5+ aircraft in both: same level, opposite ends, linearly weighted kappa
  ratio    per region over its scored days, shared cells (5+ aircraft in both): pooled severe share NF / GPSJam
Noisefloor's side is column bad_live (the published measure); bad_any is reported beside it, never scored for the
pass marks. GPSJam is a validation comparison only (registry row gpsjam): nothing from it enters any other file. The
files written here carry statistics about the comparison, never GPSJam's cell values.

  python tools/agreement.py day NF_MAP GJ_CSV                     # one day's region rows, as JSON
  python tools/agreement.py run NF_DIR GJ_DIR OUT_DIR             # every day with both files: month files, index
  python tools/agreement.py site RELEASE_DIR SITE_DIR [CACHE_DIR] # deploy: adds missing GPSJam days (at most
                                                                  # MAX_FETCH a run), writes SITE_DIR/data/agreement/
NF_DIR and RELEASE_DIR hold <day>.map.json; GJ_DIR holds <day>-h3_4.csv. Needs h3.
"""
import csv
import datetime as dt
import gzip
import io
import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

CONTRACT = "nf-agreement/1"
METHOD = "docs/validation/agreement.md"
SCORE_MIN_AIRCRAFT = 5        # cells scored and coloured (the map's rule)
COVER_MIN_AIRCRAFT = 3        # a cell counts towards coverage (coverage.json's rule)
COVER_MIN_CELLS = 10          # a region is covered with this many such cells
HIGH, MEDIUM = 10.0, 2.0      # cell score bands
REGION_HIGH_CELLS = 3         # jamming scale
FIRST_DAY = "2025-10-01"
RATIO_MIN_DAYS = 30           # regions listed in the ratio table
RATIO_MIN_GJ_SHARE = 2.0
TOP_N = 10
NEAR_LO, NEAR_HI = 0.8, 1.25  # "within" for the 50% rule test
PASS = {"hit_rate": (">=", 0.70), "false_alarm_ratio": ("<=", 0.30), "kappa_linear": (">=", 0.40)}
RECENT_DAYS = 30
MAX_FETCH = 40                # GPSJam files fetched in one deploy run, newest first (a cold cache fills over
                              # several runs, so the last 30 days are right from the first)
GJ_URL = "https://gpsjam.org/data/{day}-h3_4.csv"
UA = "noise-floor validation (https://github.com/metacog-osint/noise-floor)"
CREDIT = ("Comparison: GPSJam (gpsjam.org, John Wiseman), built from airplanes.live and ADS-B Exchange data. "
          "Noisefloor's side: ODbL 1.0, derived from adsb.lol.")
TERMS = ("GPSJam states no licence or terms for its site or daily files (FAQ and About pages, read 16 Dec 2026). "
         "These files carry statistics about the comparison only, never GPSJam's cell values.")
PLANNED = "Stanford GPS Lab's RFI data (rfi.stanford.edu, CC BY-NC 4.0): planned third check, not yet scored."
DAY_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})\.map\.json$")

# per-region row of a day: index names
R = ["nf_cov", "gj_cov", "nf_high", "gj_high", "nf_high_any",
     "sh_cells", "sh_nf_ac", "sh_nf_bad", "sh_nf_any", "sh_gj_ac", "sh_gj_bad"]
I = {k: i for i, k in enumerate(R)}


def score(aircraft, bad):
    return 100.0 * max(bad - 1, 0) / aircraft if aircraft else 0.0


def level(s):
    return 2 if s >= HIGH else 1 if s >= MEDIUM else 0


def as_text(raw):
    """A GPSJam file's bytes as text; the site serves some files gzip-compressed whatever the request asks."""
    return (gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw).decode("utf-8")


def read_gpsjam(text):
    """{res-4 cell: (aircraft, bad)} for cells with COVER_MIN_AIRCRAFT+ aircraft, from a GPSJam daily CSV; None for an
    empty file (GPSJam served one for 15 Apr 2026), which counts as a missing day."""
    if not text.strip():
        return None
    out = {}
    rd = csv.reader(io.StringIO(text))
    head = next(rd, None)
    if not head or head[:3] != ["hex", "count_good_aircraft", "count_bad_aircraft"]:
        raise ValueError(f"unexpected GPSJam header {head}")
    for row in rd:
        if len(row) < 3:
            continue
        good, bad = int(row[1]), int(row[2])
        if good + bad >= COVER_MIN_AIRCRAFT:
            out[row[0]] = (good + bad, bad)
    return out


def reduce_gpsjam(text):
    """The CSV with only the rows read_gpsjam keeps (what the deploy cache holds)."""
    cells = read_gpsjam(text) or {}
    lines = ["hex,count_good_aircraft,count_bad_aircraft"] + [f"{h},{a - b},{b}" for h, (a, b) in sorted(cells.items())]
    return "\n".join(lines) + "\n"


def read_map(doc):
    """{res-4 cell: (aircraft, bad_live, bad_any)} from a Noisefloor <day>.map.json (parsed)."""
    cols = doc["cols"]
    ih, ia, il = cols.index("h3"), cols.index("aircraft"), cols.index("bad_live")
    iy = cols.index("bad_any") if "bad_any" in cols else None
    return {c[ih]: (c[ia], c[il], c[iy] if iy is not None else None)
            for c in doc["cells"] if c[ia] >= COVER_MIN_AIRCRAFT}


def day_rows(nf, gj, parent=None):
    """One day: ({res-2 region: row per R}, 3x3 level matrix [nf][gj] over shared cells, any_present)."""
    if parent is None:
        import h3
        parent = lambda c: h3.cell_to_parent(c, 2)  # noqa: E731
    rows, matrix = {}, [[0] * 3 for _ in range(3)]
    any_ok = all(v[2] is not None for v in nf.values())

    def row(cell):
        r = parent(cell)
        if r not in rows:
            rows[r] = [0] * len(R)
        return rows[r]

    for c, (a, b, y) in nf.items():
        x = row(c)
        x[I["nf_cov"]] += 1
        if a >= SCORE_MIN_AIRCRAFT:
            x[I["nf_high"]] += score(a, b) >= HIGH
            if y is not None:
                x[I["nf_high_any"]] += score(a, y) >= HIGH
    for c, (a, b) in gj.items():
        x = row(c)
        x[I["gj_cov"]] += 1
        if a >= SCORE_MIN_AIRCRAFT:
            x[I["gj_high"]] += score(a, b) >= HIGH
            n = nf.get(c)
            if n and n[0] >= SCORE_MIN_AIRCRAFT:
                x[I["sh_cells"]] += 1
                x[I["sh_nf_ac"]] += n[0]
                x[I["sh_nf_bad"]] += n[1]
                x[I["sh_nf_any"]] += n[2] or 0
                x[I["sh_gj_ac"]] += a
                x[I["sh_gj_bad"]] += b
                matrix[level(score(n[0], n[1]))][level(score(a, b))] += 1
    return rows, matrix, any_ok


# ---------------------------------------------------------------------------------------------- aggregation

def _ratio(n, d):
    return None if not d else n / d


def _r(x, k=3):
    return None if x is None else round(x, k)


def kappa_linear(m):
    """Cohen's kappa with linear weights for a k x k matrix (rows one rater, columns the other)."""
    k = len(m)
    n = sum(map(sum, m))
    if not n:
        return None
    w = [[1 - abs(i - j) / (k - 1) for j in range(k)] for i in range(k)]
    rs = [sum(m[i]) / n for i in range(k)]
    cs = [sum(m[i][j] for i in range(k)) / n for j in range(k)]
    po = sum(w[i][j] * m[i][j] / n for i in range(k) for j in range(k))
    pe = sum(w[i][j] * rs[i] * cs[j] for i in range(k) for j in range(k))
    return None if pe >= 1 else (po - pe) / (1 - pe)


SH = ("sh_nf_ac", "sh_nf_bad", "sh_nf_any", "sh_gj_ac", "sh_gj_bad")


def tally(days):
    """Contingency and level counts over {day: (rows, matrix, any_ok)}."""
    t = {"days": len(days), "scored": 0, "hits": 0, "false_alarms": 0, "misses": 0, "neither": 0,
         "coverage_misses": 0, "nf_only_gj_uncovered": 0,
         "any": {"days": 0, "hits": 0, "false_alarms": 0, "misses": 0, "neither": 0},
         "matrix": [[0] * 3 for _ in range(3)], "sh": [0, 0, 0, 0, 0], "sha": [0, 0, 0, 0, 0]}
    for rows, matrix, any_ok in days.values():
        if any_ok:
            t["any"]["days"] += 1
        for i in range(3):
            for j in range(3):
                t["matrix"][i][j] += matrix[i][j]
        for x in rows.values():
            nfc, gjc = x[I["nf_cov"]] >= COVER_MIN_CELLS, x[I["gj_cov"]] >= COVER_MIN_CELLS
            nfd, gjd = x[I["nf_high"]] >= REGION_HIGH_CELLS, x[I["gj_high"]] >= REGION_HIGH_CELLS
            if gjd and not nfc:
                t["coverage_misses"] += 1
            if nfd and not gjc:
                t["nf_only_gj_uncovered"] += 1
            if not (nfc and gjc):
                continue
            t["scored"] += 1
            t[_cell(nfd, gjd)] += 1
            if any_ok:
                t["any"][_cell(x[I["nf_high_any"]] >= REGION_HIGH_CELLS, gjd)] += 1
            for k, f in enumerate(SH):
                t["sh"][k] += x[I[f]]
                if any_ok:                    # bad_any is compared only on days whose map carries it
                    t["sha"][k] += x[I[f]]
    return t


def _cell(nfd, gjd):
    return "hits" if nfd and gjd else "false_alarms" if nfd else "misses" if gjd else "neither"


def rates(c):
    return {"hit_rate": _r(_ratio(c["hits"], c["hits"] + c["misses"])),
            "false_alarm_ratio": _r(_ratio(c["false_alarms"], c["hits"] + c["false_alarms"])),
            "false_alarm_rate": _r(_ratio(c["false_alarms"], c["false_alarms"] + c["neither"]), 4)}


def summary(t):
    """The published block for a tally: counts, rates, levels and the world pooled shares."""
    m = t["matrix"]
    n = sum(map(sum, m))
    nf_ac, nf_bad, nf_any, gj_ac, gj_bad = t["sh"]
    nf_s, gj_s = _ratio(100 * nf_bad, nf_ac), _ratio(100 * gj_bad, gj_ac)
    out = {"days": t["days"],
           "region_days": {k: t[k] for k in ("scored", "hits", "false_alarms", "misses", "neither",
                                             "coverage_misses", "nf_only_gj_uncovered")},
           "rates": rates(t),
           "levels": {"cells": n,
                      "same": _r(_ratio(sum(m[i][i] for i in range(3)), n)),
                      "opposite": _r(_ratio(m[0][2] + m[2][0], n), 4),
                      "kappa_linear": _r(kappa_linear(m)),
                      "matrix_nf_rows_gpsjam_cols": m},
           "severe_share_shared_cells": {"noisefloor": _r(nf_s), "gpsjam": _r(gj_s),
                                         "ratio": _r(_ratio(nf_s, gj_s)),
                                         **any_shares(t["sha"])}}
    if t["any"]["days"]:
        out["bad_any"] = {"days": t["any"]["days"], **{k: t["any"][k] for k in ("hits", "false_alarms", "misses", "neither")},
                          "rates": rates(t["any"])}
    return out


def any_shares(sha):
    """Pooled shares on the days whose map carries bad_any (from 2 Nov 2026): both Noisefloor columns and GPSJam."""
    nf_ac, nf_bad, nf_any, gj_ac, gj_bad = sha
    gj_s = _ratio(100 * gj_bad, gj_ac)
    live, anyv = _ratio(100 * nf_bad, nf_ac), _ratio(100 * nf_any, nf_ac)
    return {"bad_any_days": {"noisefloor_bad_live": _r(live), "noisefloor_bad_any": _r(anyv), "gpsjam": _r(gj_s),
                             "ratio_bad_live": _r(_ratio(live, gj_s)), "ratio_bad_any": _r(_ratio(anyv, gj_s))}}


def passes(t):
    """Each pass mark, judged on the unrounded value."""
    c = t
    vals = {"hit_rate": _ratio(c["hits"], c["hits"] + c["misses"]),
            "false_alarm_ratio": _ratio(c["false_alarms"], c["hits"] + c["false_alarms"]),
            "kappa_linear": kappa_linear(t["matrix"])}
    out = {}
    for k, (op, mark) in PASS.items():
        v = vals[k]
        ok = None if v is None else (v >= mark if op == ">=" else v <= mark)
        out[k] = {"value": _r(v), "mark": f"{op} {mark}", "result": None if ok is None else ("pass" if ok else "fail")}
    return out


def regions(days):
    """Per res-2 region over all days: sums for the ratio table and the explanation tests."""
    reg = {}
    for rows, _, any_ok in days.values():
        for r, x in rows.items():
            g = reg.setdefault(r, {"days_gj_cov": 0, "days_scored": 0, "nf_cells": 0, "gj_cells": 0,
                                   "hits": 0, "false_alarms": 0, "misses": 0, "neither": 0,
                                   "sh": [0, 0, 0, 0, 0], "sha": [0, 0, 0, 0, 0], "any_days": 0})
            nfc, gjc = x[I["nf_cov"]] >= COVER_MIN_CELLS, x[I["gj_cov"]] >= COVER_MIN_CELLS
            g["nf_cells"] += x[I["nf_cov"]]
            g["gj_cells"] += x[I["gj_cov"]]
            g["days_gj_cov"] += gjc
            if nfc and gjc:
                g["days_scored"] += 1
                g[_cell(x[I["nf_high"]] >= REGION_HIGH_CELLS, x[I["gj_high"]] >= REGION_HIGH_CELLS)] += 1
                g["any_days"] += any_ok
                for k, f in enumerate(SH):
                    g["sh"][k] += x[I[f]]
                    if any_ok:
                        g["sha"][k] += x[I[f]]
    return reg


def explain(g):
    """The pre-registered explanation tests for one region, in order; every one that holds."""
    nf_ac, nf_bad, nf_any, gj_ac, gj_bad = g["sh"]
    a = g["sha"]                       # the 50% rule test: both columns on the days whose map carries bad_any
    live = _ratio(_ratio(a[1], a[0]), _ratio(a[4], a[3]))
    anyr = _ratio(_ratio(a[2], a[0]), _ratio(a[4], a[3]))
    out = []
    if g["nf_cells"] < 0.5 * g["gj_cells"] or g["days_scored"] < 0.5 * g["days_gj_cov"]:
        out.append(f"feeder coverage: Noisefloor covers {g['nf_cells']:,} cell-days against GPSJam's "
                   f"{g['gj_cells']:,}, and the region is scored on {g['days_scored']} of the {g['days_gj_cov']} days "
                   "GPSJam covers it")
    if gj_ac and nf_ac < 0.5 * gj_ac:
        out.append(f"fewer aircraft per cell: in shared cells Noisefloor counts {nf_ac / gj_ac:.0%} of GPSJam's aircraft")
    if (live is not None and anyr is not None and NEAR_LO <= anyr <= NEAR_HI
            and not NEAR_LO <= live <= NEAR_HI):
        out.append(f"method, the 50% rule: counting an aircraft bad on any report gives a ratio of {anyr:.2f}, "
                   f"against {live:.2f} for the published measure")
    if not out:
        out.append("not known (altitude and aircraft mix are untested: neither daily file carries them)")
    return out


def any_ratios(a):
    """Both Noisefloor columns against GPSJam on the days whose map carries bad_any, from unrounded sums."""
    gj = _ratio(a[4], a[3])
    return {"ratio_bad_live_on_bad_any_days": _r(_ratio(_ratio(a[1], a[0]), gj), 2),
            "ratio_bad_any_on_bad_any_days": _r(_ratio(_ratio(a[2], a[0]), gj), 2)}


def ratio_table(reg, namer=None):
    rows = []
    for r, g in reg.items():
        nf_ac, nf_bad, nf_any, gj_ac, gj_bad = g["sh"]
        nf_s, gj_s = _ratio(100 * nf_bad, nf_ac), _ratio(100 * gj_bad, gj_ac)
        if g["days_scored"] < RATIO_MIN_DAYS or gj_s is None or gj_s < RATIO_MIN_GJ_SHARE:
            continue
        ratio = _ratio(nf_s, gj_s)
        rows.append({"h3_2": r, "name": namer(r) if namer else None, "days_scored": g["days_scored"],
                     "hits": g["hits"], "false_alarms": g["false_alarms"], "misses": g["misses"],
                     "noisefloor_share": _r(nf_s, 2), "gpsjam_share": _r(gj_s, 2), "ratio": _r(ratio, 2),
                     "bad_any_days": g["any_days"], **any_ratios(g["sha"]),
                     "_abs_log": abs(math.log(ratio)) if ratio else float("inf")})
    rows.sort(key=lambda x: -x["_abs_log"])
    for i, x in enumerate(rows):
        if i < TOP_N:
            x["why"] = explain(reg[x["h3_2"]])
        x.pop("_abs_log")
    return rows


def month_doc(month, days, missing, namer=None):
    """The downloadable file for one month."""
    s = summary(tally(days))
    reg = regions(days)
    per = []
    for r, g in sorted(reg.items()):
        if g["hits"] + g["false_alarms"] + g["misses"] == 0:
            continue
        nf_ac, nf_bad, _, gj_ac, gj_bad = g["sh"]
        nf_s, gj_s = _ratio(100 * nf_bad, nf_ac), _ratio(100 * gj_bad, gj_ac)
        per.append({"h3_2": r, "name": namer(r) if namer else None, "days_scored": g["days_scored"],
                    "hits": g["hits"], "false_alarms": g["false_alarms"], "misses": g["misses"],
                    "noisefloor_share": _r(nf_s, 2), "gpsjam_share": _r(gj_s, 2), "ratio": _r(_ratio(nf_s, gj_s), 2)})
    return {"contract": CONTRACT, "month": month, "method": METHOD, "credit": CREDIT, "terms": TERMS,
            "days_scored": sorted(days), "days_missing": missing,
            **s, "regions_with_detections": per,
            "notes": ["Region: H3 res-2. Detects: 3+ res-4 cells with 5+ aircraft scoring 10 or more "
                      "(100 x max(bad - 1, 0) / aircraft). Scored: region-days both sources cover (10+ cells with "
                      "3+ aircraft). Shares are pooled over cells with 5+ aircraft in both sources.",
                      "Noisefloor's side is bad_live, the published measure; bad_any is shown beside it."]}


def build(days, missing, out_dir, namer=None, today=None):
    """Write <month>.json for every month and index.json; return the index."""
    os.makedirs(out_dir, exist_ok=True)
    months = sorted({d[:7] for d in days} | {d[:7] for d in missing})
    for m in months:
        md = {d: v for d, v in days.items() if d.startswith(m)}
        mm = {d: why for d, why in missing.items() if d.startswith(m)}
        _write(os.path.join(out_dir, f"{m}.json"), month_doc(m, md, mm, namer))
    t_all = tally(days)
    s_all = summary(t_all)
    last = sorted(days)[-RECENT_DAYS:]
    s_recent = summary(tally({d: days[d] for d in last}))
    reg = regions(days)
    table = ratio_table(reg, namer)
    idx = {"contract": CONTRACT, "method": METHOD, "credit": CREDIT, "terms": TERMS, "planned": PLANNED,
           "first_day": min(days) if days else None, "last_day": max(days) if days else None,
           "all": s_all, "pass_marks": passes(t_all),
           "recent": {"first_day": last[0] if last else None, "last_day": last[-1] if last else None, **s_recent},
           "ratios": {"rule": f"regions with {RATIO_MIN_DAYS}+ scored days and a GPSJam pooled share of "
                              f"{RATIO_MIN_GJ_SHARE:g}% or more, largest disagreement first; 'why' for the first {TOP_N}",
                      "regions": table},
           "months": [{"month": m, "file": f"{m}.json"} for m in months],
           "days_missing": len(missing), "built": today or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    idx["line"] = board_line(idx)
    _write(os.path.join(out_dir, "index.json"), idx)
    return idx


def board_line(idx):
    """One sentence for the board (COP reads it as the lane's outside check)."""
    s = idx.get("recent") or {}
    c = s.get("region_days") or {}
    if not c.get("scored"):
        return None
    gj = c["hits"] + c["misses"]
    nf = c["hits"] + c["false_alarms"]
    return (f"Outside check, GPSJam, {fmt_day(s['first_day'])} to {fmt_day(s['last_day'])}: Noisefloor had "
            f"{c['hits']} of GPSJam's {gj} region-days at jamming scale (hit rate {_pct(s['rates']['hit_rate'])}); "
            f"{c['false_alarms']} of Noisefloor's {nf} were not at jamming scale in GPSJam "
            f"(false-alarm ratio {_pct(s['rates']['false_alarm_ratio'])}). "
            f"{c['coverage_misses']} more GPSJam region-days fell where adsb.lol's feeders see too little to score.")


def _pct(x):
    return "n/a" if x is None else f"{round(100 * x)}%"


def fmt_day(d):
    t = dt.date.fromisoformat(d)
    return f"{t.day} {t.strftime('%b %Y')}"


def _write(path, doc):
    with open(path + ".part", "w", encoding="utf-8", newline="\n") as f:
        json.dump(doc, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(path + ".part", path)


def namer_for(site):
    """Region names in the board's words ('near Riga', 'in the Baltic Sea, ...'), or None when names can't be had."""
    try:
        import h3
        import board
        pl = board.Places(site)

        def name(r):
            lat, lon = h3.cell_to_latlng(r)
            try:
                return pl.where(lat, lon, [r])
            except Exception:  # noqa: BLE001 - a name is a nicety
                return None
        return name
    except Exception:  # noqa: BLE001
        return None


# ---------------------------------------------------------------------------------------------- commands

def days_in(nf_dir):
    return sorted(m.group(1) for n in os.listdir(nf_dir) if (m := DAY_RE.match(n)) and m.group(1) >= FIRST_DAY)


def nf_gaps(have):
    """{day: why} for the days from FIRST_DAY to the newest map with no Noisefloor map (source gaps)."""
    if not have:
        return {}
    out, d, last, have = {}, dt.date.fromisoformat(FIRST_DAY), dt.date.fromisoformat(max(have)), set(have)
    while d <= last:
        if d.isoformat() not in have:
            out[d.isoformat()] = "no Noisefloor file"
        d += dt.timedelta(days=1)
    return out


def run_local(nf_dir, gj_dir, out_dir, site=None):
    days, missing = {}, nf_gaps(days_in(nf_dir))
    for d in days_in(nf_dir):
        p = os.path.join(gj_dir, f"{d}-h3_4.csv")
        if not os.path.exists(p):
            missing[d] = "no GPSJam file"
            continue
        with open(os.path.join(nf_dir, f"{d}.map.json"), encoding="utf-8") as f:
            nf = read_map(json.load(f))
        with open(p, "rb") as f:
            gj = read_gpsjam(as_text(f.read()))
        if gj is None:
            missing[d] = "GPSJam file empty"
            continue
        days[d] = day_rows(nf, gj)
    return build(days, missing, out_dir, namer_for(site) if site else None)


def fetch_gpsjam(day):
    """The day's GPSJam CSV text, or None when it isn't posted (404)."""
    req = urllib.request.Request(GJ_URL.format(day=day), headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return as_text(r.read())
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def run_site(release_dir, site, cache_dir=None, fetch=fetch_gpsjam, now=None):
    """The deploy step: GPSJam days kept in CACHE_DIR/agreement-gpsjam (reduced CSV, gzip), each day's rows in
    CACHE_DIR/agreement (keyed by this file's code and both inputs), files to SITE/data/agreement/."""
    import build_cache
    gjs = build_cache.Store(cache_dir, "agreement-gpsjam")
    rws = build_cache.Store(cache_dir, "agreement")
    code = build_cache.code_hash(os.path.abspath(__file__))
    today = (now or dt.datetime.now(dt.timezone.utc)).date()
    days, missing, fetched, failed = {}, nf_gaps(days_in(release_dir)), 0, 0
    for d in reversed(days_in(release_dir)):         # newest first: the fetch cap leaves the oldest days
        age = (today - dt.date.fromisoformat(d)).days
        raw = gjs.get(d, ".csv.gz")
        if raw is None and gjs.has(d, ".none") and age > 7:
            gjs.keep(d, ".none")
            missing[d] = "not posted by GPSJam"
            continue
        if raw is None:
            if age < 1 or fetched >= MAX_FETCH or failed >= 3:
                missing[d] = "GPSJam file not fetched yet"
                continue
            try:
                text = fetch(d)
            except Exception as e:  # noqa: BLE001 - a fetch failure leaves the day for the next run
                print(f"agreement: GPSJam {d}: {e}", file=sys.stderr)
                failed += 1
                missing[d] = "GPSJam file not fetched yet"
                continue
            fetched += 1
            time.sleep(0.5)
            if text is None or not text.strip():
                if age > 7:
                    gjs.put(d, b"", ".none")
                missing[d] = "not posted by GPSJam"
                continue
            raw = gzip.compress(reduce_gpsjam(text).encode(), mtime=0)
            gjs.put(d, raw, ".csv.gz")
        with open(os.path.join(release_dir, f"{d}.map.json"), "rb") as f:
            nf_bytes = f.read()
        k = build_cache.key(code, nf_bytes, raw)
        kept = rws.get(k, ".json")
        if kept is not None:
            rows, matrix, any_ok = json.loads(kept)
        else:
            rows, matrix, any_ok = day_rows(read_map(json.loads(nf_bytes)), read_gpsjam(gzip.decompress(raw).decode()))
            rws.put(k, json.dumps([rows, matrix, any_ok], separators=(",", ":")).encode(), ".json")
        days[d] = (rows, matrix, any_ok)
    gjs.prune()
    rws.prune()
    print(f"agreement: {len(days)} days scored, {len(missing)} missing, {fetched} GPSJam files fetched")
    if not days:
        return None
    return build(days, missing, os.path.join(site, "data", "agreement"), namer_for(site))


def main(argv):
    if len(argv) == 4 and argv[1] == "day":
        with open(argv[2], encoding="utf-8") as f:
            nf = read_map(json.load(f))
        with open(argv[3], "rb") as f:
            gj = read_gpsjam(as_text(f.read()))
        rows, matrix, _ = day_rows(nf, gj)
        print(json.dumps({"regions": {r: dict(zip(R, x)) for r, x in rows.items()}, "levels": matrix}))
        return 0
    if len(argv) in (5, 6) and argv[1] == "run":
        idx = run_local(argv[2], argv[3], argv[4], argv[5] if len(argv) == 6 else None)
        print(json.dumps({k: idx[k] for k in ("first_day", "last_day", "all", "pass_marks", "line")}, indent=1))
        return 0
    if len(argv) in (4, 5) and argv[1] == "site":
        idx = run_site(argv[2], argv[3], argv[4] if len(argv) == 5 else None)
        if idx:
            print(idx["line"])
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
