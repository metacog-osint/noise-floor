#!/usr/bin/env python3
"""gpsjam_gap.py: why Noisefloor reads far above GPSJam in a few places (rules: docs/validation/gpsjam-gap.md).

  python tools/gpsjam_gap.py day 2025-10-18 [--raw FOLDER] [--pairs | --counts A3+C1]   # every way of counting, one raw day
  python tools/gpsjam_gap.py score first|second [--report FILE]        # one set of days beside GPSJam's
  python tools/gpsjam_gap.py daily [--report FILE]                     # F1 and F2 from the published daily files
  python tools/gpsjam_gap.py verdict FIRST SECOND                      # the outcomes, from two reports
  python tools/gpsjam_gap.py pair FIRST_SET_PAIRS_REPORT PLACE...      # the one combination, from the first set only

`day` never reads GPSJam. It writes Noisefloor's counts in the cells of the places and control regions, with no aircraft
address. `score` and `daily` read GPSJam's daily files and write pooled shares and ratios only, never its cell values.
The days, places, counts and marks are copied from the write-up and must not change after scoring starts.
"""
import argparse
import io
import itertools
import json
import math
import os
import random
import shutil
import sys
import time
from collections import Counter, defaultdict
from multiprocessing import Pool

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import h3  # noqa: E402
import orjson  # noqa: E402
import agreement as AG  # noqa: E402
import pnt_daily as P  # noqa: E402

BASE = os.path.join(ROOT, "data", "gpsjam_gap")
MONTHS = [f"2025-{m:02d}" for m in (10, 11, 12)] + [f"2026-{m:02d}" for m in range(1, 13)]
SETS = {"first": [m + "-18" for m in MONTHS], "second": [m + "-26" for m in MONTHS]}
DAILY_FIRST, DAILY_SPLIT, DAILY_LAST = "2025-10-01", "2026-06-01", "2026-12-29"
REGIONS = {"near Pskov": "821137fffffffff", "near St. Petersburg": "821107fffffffff", "near Batumi": "822c27fffffffff"}
BOXES = {"Southern Black Sea offshore Turkey": (41.3, 42.5, 34.0, 41.0), "Caucasus": (40.0, 43.5, 41.0, 49.0)}
BELOW = {"near Vaasa": "8208d7fffffffff", "near Tampere": "821127fffffffff"}      # reported without a mark
CONTROL = ["820127fffffffff", "821e57fffffffff", "821eeffffffffff", "821f0ffffffffff", "821f2ffffffffff", "821f5ffffffffff",
           "821f67fffffffff", "821f77fffffffff", "822c07fffffffff", "822c47fffffffff", "822d07fffffffff", "822d87fffffffff",
           "823e67fffffffff", "823e6ffffffffff", "824217fffffffff", "824387fffffffff", "82438ffffffffff", "8243b7fffffffff",
           "825347fffffffff", "825367fffffffff", "8264a7fffffffff", "8264affffffffff"]
PLACES = [*REGIONS, *BOXES]
MIN_AC, GAP, FIT, HALF = 300, 2.0, (0.8, 1.25), 0.5
CONTROL_SHARE, CONTROL_BAND, CONTROL_PART, CONTROL_MIN = 1.0, (0.5, 2.0), 0.75, 8
F1_BAND, F2_MIN = (0.8, 1.25), 20
DRAWS, SEED = 2000, 20261230
D2_S, HIGH_FT, GOOD = 1800.0, 10000, 99

# what makes a report severe: (NACp, NIC) -> bool. 0 is the published rule.
SEVERE = [lambda a, c: a < P.NACP_BAD, lambda a, c: a < 7, lambda a, c: a < 5, lambda a, c: a == 0,
          lambda a, c: c < P.NIC_BAD, lambda a, c: c == 0]
NS = len(SEVERE)
PLAIN = dict(sev=0, old=False, low=False, high=False, rule="half", arrived=False, km=None, extra=())
ONE = {"A1": dict(sev=1), "A2": dict(sev=2), "A3": dict(sev=3), "A4": dict(sev=4), "A5": dict(sev=5),
       "B1": dict(rule="all"),
       "C1": dict(extra=("mlat",)), "C2": dict(old=True), "C3": dict(low=True), "C4": dict(extra=("unknown",)),
       "C5": dict(old=True, low=True, extra=("mlat", "unknown", "any")),
       "D1": dict(km=0.0), "D2": dict(arrived=True), "E1": dict(high=True)}
FROM_DAILY = ("F1", "F2")


def setting(code):
    """'published', 'A3' or a pair 'A3+C1' -> its full setting."""
    s = dict(PLAIN)
    for k in ([] if code == "published" else code.split("+")):
        s.update(ONE[k])
    return s


def pairs():
    return [f"{a}+{b}" for a, b in itertools.combinations(ONE, 2) if a[0] != b[0]]


def sample_key(s):
    return s["old"], s["low"], s["high"]


def place_cells():
    """{place or region id: set of H3 res-4 cells as int}."""
    out = {n: {h3.str_to_int(c) for c in h3.cell_to_children(r, P.RES)} for n, r in {**REGIONS, **BELOW}.items()}
    for r in CONTROL:
        out[r] = {h3.str_to_int(c) for c in h3.cell_to_children(r, P.RES)}
    for n, (la0, la1, lo0, lo1) in BOXES.items():
        poly = h3.LatLngPoly([(la0 - 1, lo0 - 1), (la0 - 1, lo1 + 1), (la1 + 1, lo1 + 1), (la1 + 1, lo0 - 1)])
        out[n] = {h3.str_to_int(c) for c in h3.polygon_to_cells(poly, P.RES)
                  if la0 <= h3.cell_to_latlng(c)[0] <= la1 and lo0 <= h3.cell_to_latlng(c)[1] <= lo1}
    return out


def near(rs, k, t):
    """pnt_daily.reading_near, also for a report with no reading before it."""
    if k:
        return P.reading_near(rs, k, t)
    return rs[0][1] if rs and rs[0][0] - t <= P.READING_MAX_S else None


def read_trace(d, day0, keys):
    """One parsed trace -> {"type", "samples": {(old, low, high): (graded, unknown cells)}, "mlat": {high: cells}, "any":
    {high: cells}}, or None. graded: [(t, cell, hour, minute, NACp, NIC, altitude)], sampled and graded as in
    pnt_daily's near rule, with older transponders (old) or low aircraft (low) let in."""
    if d.get("icao", "~").startswith("~"):
        return None
    base, trace = float(d.get("timestamp") or 0), d.get("trace", [])
    versioned = any(len(p) > 8 and p[8] and "version" in p[8] for p in trace)
    want = sorted({k[:2] for k in keys})
    last, kept = {w: -1e9 for w in want}, {w: [] for w in want}
    last_src, where = {}, {False: defaultdict(set), True: defaultdict(set)}    # high: cell -> position types
    anywhere = defaultdict(set)
    nacp = nic = ver = None
    rn, ri = [], []
    for p in trace:
        det = p[8] if len(p) > 8 else None
        if det:
            nacp = det.get("nac_p", nacp); nic = det.get("nic", nic); ver = det.get("version", ver)
            if det.get("nac_p") is not None:
                rn.append((p[0], nacp))
            if det.get("nic") is not None:
                ri.append((p[0], nic))
        t, alt, src = p[0], p[3], p[9] if len(p) > 9 else None
        sec = base + t - day0
        hour = int(sec // 3600)
        if not 0 <= hour < 24:
            continue
        cell = None
        if t - last_src.get(src, -1e9) >= P.SAMPLE_S:
            last_src[src] = t
            cell = h3.str_to_int(h3.latlng_to_cell(p[1], p[2], P.RES))
            anywhere[cell].add(src)
            if alt is not None and alt != "ground":
                if alt >= P.MIN_ALT_FT:
                    where[False][cell].add(src)
                if alt >= HIGH_FT:
                    where[True][cell].add(src)
        if src not in P.GOOD_TYPES or alt is None:
            continue
        is_low = alt == "ground" or alt < P.MIN_ALT_FT
        is_old = ver in (0, 1) or not versioned
        ok2 = ver == 2 and nacp is not None and nic is not None
        for w in want:
            if t - last[w] < P.SAMPLE_S or (is_low and not w[1]) or not (ok2 or (is_old and w[0])):
                continue
            last[w] = t
            if cell is None:
                cell = h3.str_to_int(h3.latlng_to_cell(p[1], p[2], P.RES))
            kept[w].append((t, cell, hour, int(sec // 60), -1 if alt == "ground" else alt, is_old and not ok2, len(rn), len(ri)))
    samples = {}
    for w in want:
        graded, heard = [], []
        for t, cell, hour, minute, alt, older, kn, ki in kept[w]:
            if older:
                a, c = near(rn, kn, t) if rn else GOOD, near(ri, ki, t) if ri else GOOD
                c = GOOD if c is None else c
            else:
                a, c = near(rn, kn, t), near(ri, ki, t)
            heard.append((cell, alt))
            if a is not None and c is not None:
                graded.append((t, cell, hour, minute, a, c, alt))
        for high in (False, True):
            if (*w, high) in keys:
                g = [x for x in graded if x[6] >= HIGH_FT] if high else graded
                samples[(*w, high)] = (g, {c for c, alt in heard if not high or alt >= HIGH_FT} - {x[1] for x in g})
    mlat = {h: {c for c, s in where[h].items() if "mlat" in s and anywhere[c] == {"mlat"}} for h in (False, True)}
    return {"type": d.get("t") or "", "samples": samples, "mlat": mlat, "any": {False: set(anywhere), True: set(where[True])}}


def fold(graded):
    """Graded reports -> {(cell, hour): [reports, severe x NS, first severe minute x NS, severe after arriving severe x NS]}."""
    out, at, prev, arrived = {}, None, None, [False] * NS
    for t, cell, hour, minute, a, c, _ in graded:
        sev = [f(a, c) for f in SEVERE]
        if cell != at:                       # a visit begins; it arrived severe if the last report elsewhere was, within 30 min
            arrived = prev[1] if prev and t - prev[0] <= D2_S else [False] * NS
            at = cell
        r = out.get((cell, hour))
        if r is None:
            r = out[(cell, hour)] = [0] * (1 + NS) + [None] * NS + [0] * NS
        r[0] += 1
        for i in range(NS):
            if sev[i]:
                r[1 + i] += 1
                if r[1 + NS + i] is None:
                    r[1 + NS + i] = minute
                r[1 + 2 * NS + i] += arrived[i]
        prev = (t, sev)
    return out


def picture(graded, cells):
    """{cell: (commonest NACp, commonest NIC, altitude band, severe on half or more)} for one aircraft: the unmarked figures."""
    by = defaultdict(list)
    for x in graded:
        if x[1] in cells:
            by[x[1]].append(x)
    out = {}
    for c, xs in by.items():
        alt = sorted(x[6] for x in xs)[len(xs) // 2]
        out[c] = (Counter(x[4] for x in xs).most_common(1)[0][0], Counter(x[5] for x in xs).most_common(1)[0][0],
                  0 if alt < 10000 else 1 if alt < 25000 else 2, 2 * sum(x[4] < P.NACP_BAD for x in xs) >= len(xs))
    return out


def work(args):
    """One batch of traces -> ({sample key: {(cell, hour): [aircraft, bad x NS]}}, [aircraft seen in the cells of interest],
    pnt_daily's own result for the control)."""
    batch, day0, keys, cells = args
    tot, planes = {k: {} for k in keys}, []
    for raw in batch:
        try:
            r = read_trace(orjson.loads(P.gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw), day0, keys)
        except Exception:                    # as pnt_daily: a trace that cannot be read is passed over
            continue
        if r is None:
            continue
        folded = {k: fold(g) for k, (g, _) in r["samples"].items()}
        for k, f in folded.items():
            for key, v in f.items():
                x = tot[k].setdefault(key, [0] * (1 + NS))
                x[0] += 1
                for i in range(1, NS + 1):
                    x[i] += v[i] * 2 >= v[0]
        seen = r["any"][False].union(*({c for c, _ in f} for f in folded.values()))
        if not cells.isdisjoint(seen):
            planes.append((r["type"], folded, {k: u & cells for k, (_, u) in r["samples"].items()},
                           {h: s & cells for h, s in r["mlat"].items()}, {h: s & cells for h, s in r["any"].items()},
                           picture(r["samples"][(False, False, False)][0], cells)))
    return tot, planes, P.work((batch, day0, False, True))


def count(planes, tot, s, cells):
    """{cell: [aircraft, bad]} for one setting, through pnt_daily's own peer tests, and the aircraft left out as faulty."""
    k, i = sample_key(s), s["sev"]
    totals = defaultdict(lambda: [0, 0], {key: [v[0], v[1 + i]] for key, v in tot[k].items()})
    recs = []
    for typ, folded, *_ in planes:
        f = folded[k]
        used, gross = sum(v[0] for v in f.values()), sum(v[1 + i] for v in f.values())
        recs.append(({key: [v[0], v[1 + i], 0, 0] for key, v in f.items()}, (used, gross, 0.0, 0.0, 0, 0, typ, False),
                     [(key[0], v[1 + NS + i]) for key, v in f.items() if v[1 + i]]))
    old = P.POST_MIN_KM
    try:
        P.POST_MIN_KM = old if s["km"] is None else s["km"]
        latched, _ = P.resolve_post_exposure(recs, totals)
    finally:
        P.POST_MIN_KM = old
    drop, _ = P.find_suspects([r if r[1][0] else ({}, (1, *r[1][1:]), []) for r in recs], totals, latched)
    out = defaultdict(lambda: [0, 0])
    for n, (_, folded, unknown, mlat, anywhere, _) in enumerate(planes):
        if n in drop:
            continue
        per = defaultdict(lambda: [0, 0])
        for (cell, hour), v in folded[k].items():
            if cell in cells:
                x = per[cell]
                x[0] += v[0]
                if (cell, hour) not in latched[n]:
                    x[1] += v[1 + i] - (v[1 + 2 * NS + i] if s["arrived"] else 0)
        for cell, (reports, bad) in per.items():
            out[cell][0] += 1
            out[cell][1] += bad == reports if s["rule"] == "all" else bad > 0 and 2 * bad >= reports
        added = set()
        if "unknown" in s["extra"]:
            added |= unknown[k]
        if "mlat" in s["extra"]:
            added |= mlat[s["high"]]
        if "any" in s["extra"]:
            added |= anywhere[s["high"]]
        for cell in added - set(per):
            out[cell][0] += 1
    return dict(out), drop


def run_day(day, raw_dir, workers, codes, out_dir=None):
    """Every count for one raw day. out_dir: where pnt_daily's own tables go, for the control."""
    settings = {c: setting(c) for c in ["published", *codes]}
    keys = {sample_key(s) for s in settings.values()}
    cells = set().union(*place_cells().values())
    parts = P.day_parts(raw_dir, day)
    day0 = int(P.datetime.fromisoformat(day).replace(tzinfo=P.timezone.utc).timestamp())
    t0, tot, planes, st = time.time(), {k: {} for k in keys}, [], defaultdict(int)
    fresh = {"recs": [], "unknown": [], "unknown_only": [], "check": {}}
    stream = io.BufferedReader(P.Chain(parts), buffer_size=8 << 20)
    skipped = {}
    with Pool(workers) as pool:
        for part, pl, own in pool.imap_unordered(work, ((b, d0, keys, cells) for b, d0 in P.batches(stream, day0, skipped))):
            for k, m in part.items():
                for key, v in m.items():
                    x = tot[k].get(key)
                    if x is None:
                        tot[k][key] = v
                    else:
                        for i, n in enumerate(v):
                            x[i] += n
            planes += pl
            for k, v in own[1].items():
                st[k] += v
            for k in ("recs", "unknown", "unknown_only"):
                fresh[k].extend(own[3][k])
            P.add_check(fresh["check"], own[3]["check"])
    chain = stream.raw
    chain.skipped = skipped
    P.check_input_read(chain, parts)
    if out_dir:
        P.finish(day, out_dir, False, fresh["recs"], st, chain, parts, t0, time.time() - t0, workers, fresh=fresh)
    counts = {}
    for code, s in settings.items():
        c, drop = count(planes, tot, s, cells)
        counts[code] = {h3.int_to_str(k): v for k, v in sorted(c.items())}
        if code == "published":
            faulty = drop
    pic = defaultdict(lambda: {"nacp": Counter(), "nic": Counter(), "alt": [[0, 0], [0, 0], [0, 0]]})
    for n, pl in enumerate(planes):
        if n in faulty:
            continue
        for c, (a, i, band, bad) in pl[5].items():
            x = pic[h3.int_to_str(c)]
            x["nacp"][str(a)] += 1; x["nic"][str(i)] += 1; x["alt"][band][0] += 1; x["alt"][band][1] += bad
    return {"day": day, "seconds": round(time.time() - t0), "counts": counts, "picture": pic}


def day_cmd(a):
    import daily_job as J
    import pyarrow.parquet as pq
    from reading_age_test import same_as_published
    codes = pairs() if a.pairs else a.counts.split(",") if a.counts else list(ONE)
    own = os.path.join(BASE, "work", a.day)
    raw = a.raw or J.download_raw(a.day)
    if raw is None:
        raise SystemExit(f"{a.day}: no adsb.lol archive")
    try:
        out = run_day(a.day, raw, a.workers, codes, own)
    finally:
        if not a.raw:
            shutil.rmtree(raw, ignore_errors=True)
    name = f"{a.day}.parquet"
    mine = pq.read_table(os.path.join(own, name))
    out["control_same_as_published"] = same_as_published(mine, pq.read_table(J.download(J.REPO, J.data_tag(a.day), name, os.path.join(own, "pub"))))
    cells = {h3.int_to_str(c) for c in set().union(*place_cells().values())}
    table = {r["h3"]: [r["aircraft"], r["bad_nacp_live"]] for r in mine.select(["h3", "aircraft", "bad_nacp_live"]).to_pylist() if r["h3"] in cells}
    out["control_counts_agree"] = table == out["counts"]["published"]
    shutil.rmtree(own, ignore_errors=True)
    os.makedirs(os.path.join(BASE, "days"), exist_ok=True)
    json.dump(out, open(os.path.join(BASE, "days", f"{a.day}.json"), "w", encoding="utf-8"))
    print(json.dumps({k: out[k] for k in ("day", "seconds", "control_same_as_published", "control_counts_agree")}))


# --- scoring -------------------------------------------------------------------------------------------------------------
def share(bad, n):
    return 100 * bad / n if n else None


def ratio(s):
    """s: [Noisefloor aircraft, bad, GPSJam aircraft, bad] -> Noisefloor's share over GPSJam's, or None."""
    return (s[1] / s[0]) / (s[3] / s[2]) if s[0] and s[2] and s[3] else None


def closed(r, r0):
    """The part of the gap a count closes."""
    if not r or not r0:
        return None
    return 1 - abs(math.log(r)) / abs(math.log(r0)) if r0 != 1 else None


def fixed_cells(nf, gj):
    """Cells with 5 or more aircraft in both maps, by the published count."""
    return {c for c, v in nf.items() if v[0] >= AG.SCORE_MIN_AIRCRAFT and c in gj and gj[c][0] >= AG.SCORE_MIN_AIRCRAFT}


def day_sums(counts, gj, where, use=None):
    """{count: {place: [nf aircraft, bad, gj aircraft, bad]}} for one day over the fixed cells. use: {count: test on
    (nf aircraft, gj aircraft)} for counts that keep only some of the cells."""
    keep = fixed_cells(counts["published"], gj)
    out = {}
    for code, nf in counts.items():
        ok = (use or {}).get(code)
        out[code] = {}
        for name, cells in where.items():
            s = [0, 0, 0, 0]
            for c in keep & cells:
                if ok and not ok(counts["published"][c][0], gj[c][0]):
                    continue
                a, b = nf.get(c, (0, 0))[:2]
                s[0] += a; s[1] += b; s[2] += gj[c][0]; s[3] += gj[c][1]
            out[code][name] = s
    return out


def add(rows):
    return [sum(x) for x in zip(*rows)] if rows else [0, 0, 0, 0]


def spread(rows):
    """5th to 95th percentile of the ratio when days are drawn again."""
    rng, got = random.Random(SEED), []
    for _ in range(DRAWS):
        r = ratio(add([rows[rng.randrange(len(rows))] for _ in rows]))
        if r is not None:
            got.append(r)
    got.sort()
    return [round(got[int(q * (len(got) - 1))], 3) for q in (0.05, 0.95)] if len(got) >= DRAWS / 2 else None


def judge(days, draws=True):
    """days: {day: day_sums()}. One set's figures for every count and place, and whether each count passes the control."""
    order = sorted(days)
    codes = list(days[order[0]])
    out = {"days": order, "places": {}, "control": {}, "below": {}}
    pooled = {c: {n: add([days[d][c][n] for d in order]) for n in days[order[0]][c]} for c in codes}

    def cell(code, n):
        s, base = pooled[code][n], pooled["published"][n]
        r = ratio(s)
        x = {"noisefloor_share": _r(share(s[1], s[0]), 2), "gpsjam_share": _r(share(s[3], s[2]), 2), "ratio": _r(r),
             "gap_closed": _r(closed(r, ratio(base))), "aircraft": [s[0], s[2]]}
        if draws:
            x["range"] = spread([days[d][code][n] for d in order])
        if "2025-10-18" in order:
            x["ratio_without_2025-10-18"] = _r(ratio(add([days[d][code][n] for d in order if d != "2025-10-18"])))
        return x

    for n in PLACES:
        s = pooled["published"][n]
        r = ratio(s)
        out["places"][n] = {"judged": min(s[0], s[2]) >= MIN_AC and r is not None and r >= GAP,
                            "bad_aircraft_ratio": _r(s[1] / s[3] if s[3] else None), "aircraft_ratio": _r(s[0] / s[2] if s[2] else None),
                            "counts": {c: cell(c, n) for c in codes}}
    for n in BELOW:
        out["below"][n] = {c: cell(c, n) for c in codes}
    for c in codes:
        used = {}
        for r in CONTROL:
            s = pooled[c][r]
            if min(pooled["published"][r][0], s[2]) >= MIN_AC and share(s[3], s[2]) >= CONTROL_SHARE:
                used[r] = _r(ratio(s))
        kept = sum(v is not None and CONTROL_BAND[0] <= v <= CONTROL_BAND[1] for v in used.values())
        out["control"][c] = {"used": len(used), "kept": kept, "ratios": used,
                             "passes": len(used) >= CONTROL_MIN and kept >= CONTROL_PART * len(used)}
    return out


def outcome(first, second, place, code):
    a, b = first["places"][place], second["places"][place]
    if not (a["judged"] and b["judged"]):
        return "Not judged"
    if not all(x["control"]["published"]["passes"] for x in (first, second)):
        return "Not judged"
    rs = [x["counts"][code]["ratio"] for x in (a, b)]
    part = [x["counts"][code]["gap_closed"] for x in (a, b)]
    ok = all(x["control"][code]["passes"] for x in (first, second))
    if all(r is not None and FIT[0] <= r <= FIT[1] for r in rs) and ok:
        return "Fits the gap"
    if all(p is not None and p >= HALF for p in part):
        return "Fits part of the gap" if ok else "Fits only these places"
    return "Not supported"


def outcomes(first, second):
    codes = [c for c in first["control"] if c != "published"]
    return {p: {c: outcome(first, second, p, c) for c in codes} for p in PLACES}


def choose_pair(first_pairs, places):
    """The pair that passes the control in the first set and has the smallest mean |ln(ratio)| over the places given."""
    best = None
    for c, k in first_pairs["control"].items():
        if "+" not in c or not k["passes"]:
            continue
        rs = [first_pairs["places"][p]["counts"][c]["ratio"] for p in places]
        if any(not r for r in rs):
            continue
        m = sum(abs(math.log(r)) for r in rs) / len(rs)
        if best is None or m < best[1]:
            best = (c, m)
    return best


def _r(x, k=3):
    return None if x is None else round(x, k)


def where_str():
    return {n: {h3.int_to_str(c) for c in s} for n, s in place_cells().items()}


def gpsjam(day):
    """GPSJam's day, kept in this folder's cache (gitignored, never uploaded)."""
    p = os.path.join(BASE, "gpsjam", f"{day}.csv")
    if not os.path.exists(p):
        os.makedirs(os.path.dirname(p), exist_ok=True)
        text = AG.fetch_gpsjam(day)
        open(p, "w", encoding="utf-8").write(text or "")
        time.sleep(0.3)
    return AG.read_gpsjam(open(p, encoding="utf-8").read())


def score_cmd(a):
    where, days, left_out, pic = where_str(), {}, [], {}
    for d in SETS[a.set]:
        p = os.path.join(BASE, "days", f"{d}.json")
        if not os.path.exists(p):
            raise SystemExit(f"{d}: no counts in {p}")
        doc = json.load(open(p, encoding="utf-8"))
        if not (doc["control_same_as_published"] and doc["control_counts_agree"]):
            left_out.append(d)
            continue
        gj = gpsjam(d)
        days[d] = day_sums(doc["counts"], gj, where)
        keep = fixed_cells(doc["counts"]["published"], gj)
        for n in PLACES:
            x = pic.setdefault(n, {"nacp": Counter(), "nic": Counter(), "alt": [[0, 0], [0, 0], [0, 0]]})
            for c in keep & where[n]:
                y = doc["picture"].get(c)
                if y:
                    x["nacp"].update(y["nacp"]); x["nic"].update(y["nic"])
                    for i in range(3):
                        x["alt"][i][0] += y["alt"][i][0]; x["alt"][i][1] += y["alt"][i][1]
    out = {"set": a.set, "left_out": left_out, **judge(days), "aircraft_by_value": pic}
    write(out, a.report)


def daily_cmd(a):
    import datetime as dt
    import daily_job as J
    from concurrent.futures import ThreadPoolExecutor
    where, folder = where_str(), os.path.join(BASE, "maps")
    d, days = dt.date.fromisoformat(DAILY_FIRST), []
    while d.isoformat() <= DAILY_LAST:
        days.append(d.isoformat()); d += dt.timedelta(days=1)

    def get(day):
        p = os.path.join(folder, f"{day}.map.json")
        try:
            return os.path.exists(p) or bool(J.download(J.REPO, J.data_tag(day), f"{day}.map.json", folder))
        except Exception as e:  # noqa: BLE001 - a missing day is named in the report
            print(f"{day}: no Noisefloor map ({e})")
            return False
    with ThreadPoolExecutor(6) as ex:
        have = dict(zip(days, ex.map(get, days)))
    use = {"F1": lambda n, g: F1_BAND[0] * g <= n <= F1_BAND[1] * g, "F2": lambda n, g: min(n, g) >= F2_MIN}
    got, missing = {}, []
    for day in days:
        gj = gpsjam(day) if have[day] else None
        if gj is None:
            missing.append(day)
            continue
        nf = AG.read_map(json.load(open(os.path.join(folder, f"{day}.map.json"), encoding="utf-8")))
        got[day] = day_sums({"published": nf, "F1": nf, "F2": nf}, gj, where, use)
    out = {"missing": missing, "first": judge({k: v for k, v in got.items() if k < DAILY_SPLIT}),
           "second": judge({k: v for k, v in got.items() if k >= DAILY_SPLIT})}
    out["outcomes"] = outcomes(out["first"], out["second"])
    write(out, a.report)


def verdict_cmd(a):
    first, second = (json.load(open(p, encoding="utf-8")) for p in (a.first, a.second))
    write({"outcomes": outcomes(first, second)}, a.report)


def pair_cmd(a):
    doc = json.load(open(a.pairs_report, encoding="utf-8"))
    places = [p for p in a.places if doc["places"][p]["judged"]]
    print(json.dumps({"places": places, "pair": choose_pair(doc, places) if places else None}, ensure_ascii=False))


def write(doc, path):
    text = json.dumps(doc, ensure_ascii=False, indent=1)
    if path:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        open(path, "w", encoding="utf-8", newline="\n").write(text)
    print(text if len(text) < 60000 else f"written to {path}")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("day"); d.add_argument("day"); d.add_argument("--raw"); d.add_argument("--workers", type=int, default=os.cpu_count() or 2)
    d.add_argument("--pairs", action="store_true", help="every pair of causes instead of the single ones")
    d.add_argument("--counts", help="these only, comma separated (A3 or A3+C1)"); d.set_defaults(f=day_cmd)
    s = sub.add_parser("score"); s.add_argument("set", choices=sorted(SETS)); s.add_argument("--report"); s.set_defaults(f=score_cmd)
    y = sub.add_parser("daily"); y.add_argument("--report"); y.set_defaults(f=daily_cmd)
    v = sub.add_parser("verdict"); v.add_argument("first"); v.add_argument("second"); v.add_argument("--report"); v.set_defaults(f=verdict_cmd)
    q = sub.add_parser("pair"); q.add_argument("pairs_report"); q.add_argument("places", nargs="+"); q.set_defaults(f=pair_cmd)
    a = ap.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
