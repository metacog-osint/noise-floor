#!/usr/bin/env python3
"""hotspots.py: the map's "Notable places" layer, one file a day: SITE/data/hotspots/<day>.json and index.json.

  python3 tools/hotspots.py RELEASE_DIR [SITE] [--days N]

Ranks places by how far each moved from its own usual level that day, from measurements the deploy already has:
SITE/data/gnss/<day>.json (aircraft day maps), events/<day>.json (anomaly events), spoof/<day>.json (regional
spoofed share and its level), cosmic2/ and s6/<day>.json (satellite receivers), notams/<day>.json (GNSS NOTAMs) and
sonde/<day>.json (weather balloons, tools/sonde_daily.py from SondeHub; the earlier day files give each launch site's
own record).
Every day the day maps cover gets a file, so past days replay. A per-day summary of each day map is cached in
RELEASE_DIR/hotspots-cache/ (the deploy's release-file cache), so a deploy reads only new or changed day maps.

The rule (RULE below, also written into every file) works on H3 resolution-2 regions (about 300 km across), each
against its own previous 30 days, and gives points:
  new         4  at jamming scale today (3+ cells with 10%+ of 5+ aircraft in severe error) and on none of the
                 previous 30 days, with 7+ of those days covered (50+ aircraft-cells)
  above       1-3  severe-error share at least twice its usual (median of the previous 30 covered days, 7+ needed)
                 and 5, 10 or 25+ points above it, with 10+ severe aircraft-cells
  growing     1  at jamming scale with more such cells than on any of the previous 7 days, by 3 or more (not with new)
  spread      1  at jamming scale today, not yesterday, and next to a region (H3 ring 1) that was at jamming scale
                 yesterday (both days covered by day maps, one calendar day apart)
  spoofing    2  spoofed aircraft-hours above the region's own usual level (spoof file level "above": 2x its median
                 of up to 30 earlier days and 5+ over it); 3 at 3x its usual and 10+ aircraft-hours
  ended       3  the first day the board's "ended" check passes (on 3+ of the 30 days before last week, none of the
                 last 7, steady traffic and a 7-day share of 1% or less)
  agreement   +1 each, at most +2, only with one of the aircraft points above: an anomaly event over the region;
                 the satellites' own receivers (COSMIC-2 or Sentinel-6 rating the region at or above their own
                 threshold the same day; one point for both); a GNSS NOTAM (interference or test) over it; a weather
                 balloon within 300 km of the region's centre (where it really was) that was spoofed onto one of
                 the same days' aircraft spoofing clusters, or that lost its GPS fix at a launch site heard on 7+
                 of its earlier days (up to 30) and losing GPS on under half of them (one point for any balloon)
Neighbouring regions with points join into one place (rising and ended kept apart); a place takes its best region's
points, plus 1 when 3 or more of its regions have points. Places with MIN_SCORE or more are kept, at most TOP, by
points, then by excess over usual.

Hours (HOUR_RULE): on each day with an hour file (SITE/data/hours/index.json, tools/site_hours.py) every UTC hour gets
its own places, written to SITE/data/hotspots/hours/<day>.json. They come from the region_hourly table (distinct
aircraft per region and UTC hour, live severe GPS error; RELEASE_DIR/hours/<day>.region_hourly.parquet, kept there by
tools/site_hours.py for the hour-file days and the 30 days before them). A region-hour counts with 10+ aircraft; its
usual level is the median share of the same UTC hour on up to 30 earlier days that counted (7+ needed):
  new         4  10%+ of its aircraft (3+) with severe GPS error, and no region-hour here at 10%+ (any hour) on any
                 of the previous 30 days, with 7+ of those days counted in this hour
  above       1-3  share at least twice the same hour's usual and 5, 10 or 25+ points above it, with 3+ aircraft
                 with severe GPS error
Places join, score and rank as above (+1 when 3 or more regions take part; MIN_SCORE, TOP). The day's other
measurements are daily, so no agreement points are given by the hour, and the hourly anomaly events are the same
measure, so they don't count as agreement either. It is a ranked list of measurements against each place's own normal: not a
warning, not a prediction and not attribution. Aggregates only; ODbL 1.0 (derived from adsb.lol) with the credits
of the other sources it reads.
"""
import glob
import json
import math
import os
import statistics
import sys
from datetime import date, timedelta

ROOT = os.path.dirname(os.path.abspath(__file__))
VERSION = "hotspots-1.3"
JAM_MIN_AIRCRAFT, JAM_SCORE, REGION_HEXES = 5, 10.0, 3      # as tools/board.py (the map's colouring rule)
AREA_MIN_SAMPLE = 50          # aircraft-cells a day before a region's share counts (tools/board.py)
USUAL_DAYS, USUAL_MIN = 30, 7
ABOVE_RATIO, ABOVE_STEPS, ABOVE_MIN_BAD = 2.0, (5.0, 10.0, 25.0), 10
GROW_DAYS, GROW_BY = 7, 3
ENDED_MIN_AIRCRAFT, ENDED_COVER, ENDED_MAX_SHARE, ENDED_MIN_DAYS = 500, 0.5, 1.0, 3   # tools/board.py ended_check
POINTS = {"new": 4, "spoofing": 2, "ended": 3, "growing": 1, "spread": 1}
SPOOF_MORE_TIMES, SPOOF_MORE_MIN = 3, 10   # spoofing earns 1 more at 3x its usual (or from a usual of 0) and 10+ aircraft-hours
AGREE_MAX, WIDE_REGIONS, MIN_SCORE, TOP = 2, 3, 3, 12
SONDE_KM = 300                # a balloon agrees with a region whose centre is within this of where it really was
SONDE_RECORD_DAYS, SONDE_RECORD_MIN, SONDE_RECORD_SHARE = 30, 7, 0.5   # a launch site's own record: earlier days
                              # read, days heard needed, and the share of those with a lost fix it must stay under
RULE = ("Each area about 300 km across against its own previous 30 days. Points: new GPS interference (none in the "
        "previous 30 days) 4; severe GPS error at least twice its usual share and 5, 10 or 25+ points above it 1, 2 or 3; "
        "more cells at jamming scale than on any of the previous 7 days 1; at jamming scale today next to an area that "
        "was yesterday (spread) 1; spoofing above its usual level 2, or 3 at "
        "three times its usual; interference ended 3; each other measurement that agrees (an anomaly event, the "
        "COSMIC-2 or Sentinel-6 satellites' receivers, a GNSS NOTAM, a weather balloon spoofed onto an aircraft spoofing "
        "cluster or losing GPS more often than its launch site's own record) 1, at most 2; 1 more when 3 or more neighbouring "
        "areas take part. Shown: 3 points or more, at most 12 places. A ranked list of measurements, not a warning or "
        "a prediction.")
HOUR_MIN_AIRCRAFT, HOUR_MIN_BAD, HOUR_JAM_PCT = 10, 3, 10.0   # tools/nowcast.py MIN_AIRCRAFT, event_floor FLOOR,
                              # nowcast INTERFERENCE_PCT (an "interference hour")
HOUR_RULE = ("Each area about 300 km across in one UTC hour against the same hour on its own previous 30 days (an hour counts "
             "with 10 or more aircraft, each counted once). Points: new GPS interference (10% or more of aircraft with severe "
             "GPS error, at least 3, and no hour like it here in the previous 30 days) 4; severe GPS error at least twice the "
             "same hour's usual share and 5, 10 or 25+ points above it 1, 2 or 3; 1 more when 3 or more neighbouring areas "
             "take part. Shown: 3 points or more, at most 12 places. Other measurements are daily and give no points by the "
             "hour. A ranked list of measurements, not a warning or a prediction.")
MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def load(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def fmt_day(d):
    return f"{int(d[8:10])} {MON[int(d[5:7]) - 1]} {d[:4]}"


def pct(x):
    return f"{x:.1f}%" if x < 10 else f"{x:.0f}%"


# ---------- day summaries: {region: [aircraft-cells, severe aircraft-cells, cells at jamming scale]}
_PARENT = {}


def summarise(doc):
    import h3
    cols = doc["cols"]
    i_h, i_a, i_b = cols.index("h3"), cols.index("aircraft"), cols.index("bad_live")
    out = {}
    for c in doc.get("cells") or []:
        h = c[i_h]
        r = _PARENT.get(h)
        if r is None:
            r = _PARENT[h] = h3.cell_to_parent(h, 2)
        t = out.get(r)
        if t is None:
            t = out[r] = [0, 0, 0]
        a, b = c[i_a], c[i_b]
        t[0] += a
        t[1] += b
        if a >= JAM_MIN_AIRCRAFT and 100 * max(b - 1, 0) / a >= JAM_SCORE:
            t[2] += 1
    return out


def summaries(site, cache_dir=None, days=None):
    """{day: summary} for every day map (or the listed days), reading a day map only when its cache entry is missing
    or was made from a file of another size."""
    out = {}
    if cache_dir:
        os.makedirs(cache_dir, exist_ok=True)
    for path in sorted(glob.glob(os.path.join(site, "data", "gnss", "????-??-??.json"))):
        day = os.path.basename(path)[:10]
        if days is not None and day not in days:
            continue
        size = os.path.getsize(path)
        cpath = os.path.join(cache_dir, f"{day}.json") if cache_dir else None
        c = load(cpath) if cpath else None
        if c and c.get("size") == size and c.get("v") == 1:
            out[day] = c["regions"]
            continue
        doc = load(path)
        if not doc or not doc.get("cells"):
            continue
        out[day] = summarise(doc)
        if cpath:
            with open(cpath, "w", encoding="utf-8") as f:
                json.dump({"v": 1, "size": size, "regions": out[day]}, f, separators=(",", ":"))
    return out


# ---------- the rule, on summaries (pure: tests/test_hotspots.py)
def share(t):
    return 100.0 * t[1] / t[0] if t and t[0] >= AREA_MIN_SAMPLE else None


def jammed(t):
    return bool(t) and t[2] >= REGION_HEXES


def ended_first(r, ds, i, S):
    """The board's ended check on day ds[i], and that it did not pass the day before."""
    def check(k):
        if k < 37:
            return False
        last7, before = ds[k - 6:k + 1], ds[max(0, k - 36):k - 6]
        if sum(1 for d in before if jammed(S[d].get(r))) < ENDED_MIN_DAYS or any(jammed(S[d].get(r)) for d in last7):
            return False
        ac = [S[d].get(r, [0, 0, 0])[0] for d in last7]
        bad = sum(S[d].get(r, [0, 0, 0])[1] for d in last7)
        usual = statistics.median([S[d].get(r, [0, 0, 0])[0] for d in before])
        if min(ac) < max(ENDED_MIN_AIRCRAFT, ENDED_COVER * usual) or not sum(ac):
            return False
        return 100 * bad / sum(ac) <= ENDED_MAX_SHARE
    return check(i) and not check(i - 1)


def next_day(a, b):
    return date.fromisoformat(b) - date.fromisoformat(a) == timedelta(days=1)


def region_signals(r, ds, i, S, spoof=None):
    """Points and facts for region r on day ds[i]. S is {day: summary}; spoof is {region: [usual, level, today]}."""
    today = S[ds[i]].get(r)
    prior = ds[max(0, i - USUAL_DAYS):i]
    shares = [share(S[d].get(r)) for d in prior]
    covered = [s for s in shares if s is not None]
    usual = statistics.median(covered) if len(covered) >= USUAL_MIN else None
    sh = share(today)
    days_jammed = sum(1 for d in prior if jammed(S[d].get(r)))
    sig, facts = {}, {"aircraft": today[0] if today else 0, "bad": today[1] if today else 0,
                      "jam_cells": today[2] if today else 0, "share": None if sh is None else round(sh, 1),
                      "usual": None if usual is None else round(usual, 1), "days_jammed_prior": days_jammed,
                      "days_prior": len(prior), "days_covered": len(covered)}
    if jammed(today) and days_jammed == 0 and len(covered) >= USUAL_MIN:
        sig["new"] = POINTS["new"]
    if sh is not None and usual is not None and today[1] >= ABOVE_MIN_BAD and sh >= ABOVE_RATIO * usual:
        step = sum(1 for s in ABOVE_STEPS if sh - usual >= s)
        if step:
            sig["above"] = step
            facts["excess"] = round(sh - usual, 1)
    if jammed(today) and i >= GROW_DAYS and "new" not in sig:     # new already says it
        prev = [S[d].get(r, [0, 0, 0])[2] for d in ds[i - GROW_DAYS:i]]
        if today[2] >= max(prev) + GROW_BY:
            sig["growing"] = POINTS["growing"]
            facts["jam_cells_prev_max"] = max(prev)
    if jammed(today) and i >= 1 and next_day(ds[i - 1], ds[i]) and not jammed(S[ds[i - 1]].get(r)):
        src = sorted(n for n in neighbours(r) if jammed(S[ds[i - 1]].get(n)))
        if src:
            sig["spread"] = POINTS["spread"]
            facts["spread_from"] = len(src)
    if spoof and spoof.get(r) and spoof[r][1] == "above":
        u, t = spoof[r][0], spoof[r][2]
        sig["spoofing"] = POINTS["spoofing"] + (1 if t >= SPOOF_MORE_MIN and t >= SPOOF_MORE_TIMES * u else 0)
        facts["spoof_usual"], facts["spoofed_ah"] = u, t
    if not sig and ended_first(r, ds, i, S):
        sig["ended"] = POINTS["ended"]
        facts["days_jammed_before"] = sum(1 for d in ds[max(0, i - 36):i - 6] if jammed(S[d].get(r)))
    return sig, facts


def neighbours(r):
    import h3
    return set(h3.grid_disk(r, 1)) - {r}


def cluster(regions):
    """Groups of neighbouring regions, each a sorted list, in a stable order."""
    left, groups = set(regions), []
    for r in sorted(regions):
        if r not in left:
            continue
        group, todo = [], [r]
        left.discard(r)
        while todo:
            x = todo.pop()
            group.append(x)
            for n in neighbours(x):
                if n in left:
                    left.discard(n)
                    todo.append(n)
        groups.append(sorted(group))
    return groups


def score_region(sig, agree):
    base = sum(sig.values())
    if not base:
        return 0
    rising = any(k in sig for k in ("new", "above", "growing", "spread", "spoofing"))
    lanes = {"satellite" if a in ("cosmic2", "s6") else a for a in agree}     # the two satellites count once
    return base + (min(AGREE_MAX, len(lanes)) if rising else 0)


def rank(per_region, agree_by_region):
    """per_region: {region: (signals, facts)}; agree_by_region: {region: [lane, ...]}. Places, ranked."""
    scored = {r: score_region(s, agree_by_region.get(r, [])) for r, (s, f) in per_region.items()}
    places = []
    for kind in ("rising", "ended"):
        regs = [r for r, (s, f) in per_region.items() if scored[r] and (("ended" in s) == (kind == "ended"))]
        for g in cluster(regs):
            best = max(g, key=lambda r: (scored[r], per_region[r][1].get("excess") or 0, per_region[r][1]["aircraft"], r))
            score = scored[best] + (1 if len(g) >= WIDE_REGIONS else 0)
            lanes = sorted({a for r in g for a in agree_by_region.get(r, [])})
            places.append({"score": score, "regions": g, "best": best, "agree": lanes,
                           "excess": per_region[best][1].get("excess") or 0})
    places = [p for p in places if p["score"] >= MIN_SCORE]
    places.sort(key=lambda p: (-p["score"], -p["excess"], -per_region[p["best"]][1]["aircraft"], p["best"]))
    return places[:TOP]


# ---------- other measurements on the day
def event_regions(ev):
    """{region: (tier, excess, h0, h1)} of the day's major and notable 93 m anomaly events."""
    out = {}
    for e in (ev or {}).get("anomalies") or []:
        if e.get("m") != "jam" or e.get("tier") not in ("major", "notable"):
            continue
        for r in e.get("cells") or []:
            if r not in out or (e.get("excess") or 0) > (out[r][1] or 0):
                out[r] = (e["tier"], e.get("excess"), e.get("h0"), e.get("h1"))
    return out


def raised_regions(doc):
    """Regions a satellite-receiver file (cosmic2, s6) rates at or above its own threshold."""
    if not doc or doc.get("res") != 2:
        return {}
    th = doc.get("threshold") or 0
    return {c[0]: c[1] for c in doc.get("cells") or [] if c[1] >= th}


def km(a, b):
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    x = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(b[1] - a[1]) / 2) ** 2
    return 12742 * math.asin(min(1.0, math.sqrt(x)))


def notam_circles(doc):
    """(lat, lon, radius km, number) of the day's interference and test NOTAMs that have a circle under 999 NM."""
    out = []
    for n in (doc or {}).get("notices") or []:
        if n.get("kind") in ("interference", "test") and n.get("lat") is not None and (n.get("radius_nm") or 999) < 999:
            out.append((n["lat"], n["lon"], n["radius_nm"] * 1.852, n.get("number")))
    return out


def spoof_levels(doc):
    """{region: [usual spoofed aircraft-hours, level, spoofed aircraft-hours today]} from a spoof day file."""
    if not doc or not doc.get("level2"):
        return {}
    today = {r[0]: r[2] for r in doc.get("share2") or []}
    return {r: [v[0], v[1], today.get(r, 0)] for r, v in doc["level2"].items()}


def near_file(site, kind, day, back):
    for k in range(back + 1):
        d = (date.fromisoformat(day) - timedelta(days=k)).isoformat()
        doc = load(os.path.join(site, "data", kind, f"{d}.json"))
        if doc:
            return doc
    return None


# ---------- weather balloons (sonde/<day>.json): what a day's balloons say, and each launch site's own record
def sonde_summary(doc):
    """One sonde day file -> {"spoof": [(lat, lon, site name)], "sites": {id: [name, flights, lost, lat, lon]}}.
    spoof: each balloon spoofed onto an aircraft spoofing cluster, placed where it really was (its last trusted fix,
    else its launch site). sites: flights heard (not counting unusable ones), how many lost their GPS fix or were
    spoofed, and where the first lost fix was (else the launch site)."""
    out = {"spoof": [], "sites": {}}
    for f in (doc or {}).get("flights") or []:
        sid, name, home = f.get("site"), f.get("site_name") or f.get("site"), f.get("launch_at")
        if f.get("class") == "unusable" or not sid or not home:
            continue
        s = out["sites"].setdefault(sid, [name, 0, 0, home[0], home[1]])
        s[1] += 1
        if f.get("jammed") or f.get("spoofed"):
            s[2] += 1
            loss = (f.get("fix_loss") or [{}])[0].get("at")
            if loss and s[2] == 1:
                s[3], s[4] = loss[0], loss[1]
        for e in f.get("spoofing") or []:
            if e.get("type") != "spoofed":
                continue
            pts = [p for p in e.get("points") or [] if not p.get("held")]
            hit = any((p.get("adsb") or {}).get("matched") for p in pts) or (not pts and (e.get("adsb") or {}).get("matched"))
            if hit:
                at = e.get("before") or home
                out["spoof"].append((at[0], at[1], name))
    return out


def sonde_evidence(today, earlier):
    """[(lat, lon, sentence)] from one day's sonde summary and the summaries of the days before it (up to
    SONDE_RECORD_DAYS): balloons spoofed onto an aircraft cluster, and launch sites that lost GPS against their own
    record (heard on SONDE_RECORD_MIN+ earlier days, with a lost fix on under SONDE_RECORD_SHARE of them)."""
    out = []
    if not today:
        return out
    for lat, lon, name in today["spoof"]:
        out.append((lat, lon, f"a weather balloon from {name} was spoofed, and its false position sat on one of the "
                              "same days' aircraft spoofing clusters"))
    earlier = earlier[-SONDE_RECORD_DAYS:]
    for sid, (name, n, lost, lat, lon) in sorted(today["sites"].items()):
        if not lost:
            continue
        heard = [e["sites"][sid] for e in earlier if e and sid in e["sites"] and e["sites"][sid][1]]
        bad = sum(1 for s in heard if s[2])
        if len(heard) >= SONDE_RECORD_MIN and bad < SONDE_RECORD_SHARE * len(heard):
            out.append((lat, lon, f"weather balloons from {name} lost their GPS fix or were spoofed ({lost} of {n} flights), against "
                                  f"{bad} of the {len(heard)} earlier days the site was heard with either"))
    return out


def sonde_summaries(site):
    """{day: sonde summary} for every sonde day file on the site."""
    out = {}
    for path in sorted(glob.glob(os.path.join(site, "data", "sonde", "????-??-??.json"))):
        doc = load(path)
        if doc and isinstance(doc.get("flights"), list):
            out[os.path.basename(path)[:10]] = sonde_summary(doc)
    return out


# ---------- words
LANE = {"aircraft": "Aircraft GPS reports (ADS-B)", "spoofing": "Aircraft spoofing reports (ADS-B)",
        "event": "An hourly anomaly event", "cosmic2": "COSMIC-2 satellites' GPS receivers",
        "s6": "Sentinel-6 satellite's GPS receiver", "notam": "A GNSS notice to airmen (NOTAM)",
        "sonde": "Weather balloons' own GPS (SondeHub)"}


def reasons(sig, f, agree, ev=None, sat=None, nt=None, sonde=None):
    """Plain sentences for a place, the strongest first."""
    out = []
    if "new" in sig:
        out.append(f"New: GPS interference at jamming scale ({f['jam_cells']} cells where 10% or more of aircraft had "
                   f"severe GPS error), and none here on any of the previous {f['days_prior']} days.")
    if "above" in sig:
        out.append(f"{pct(f['share'])} of aircraft here had severe GPS error (worse than 93 m), against a usual "
                   f"{pct(f['usual'])}: {f['excess']:.0f} points above this area's own median of the previous "
                   f"{f['days_covered']} days.")
    if "growing" in sig:
        out.append(f"Growing: {f['jam_cells']} cells at jamming scale, more than on any of the previous 7 days "
                   f"(at most {f['jam_cells_prev_max']}).")
    if "spread" in sig:
        out.append(f"Spread: at jamming scale today but not yesterday, next to {f['spread_from']} "
                   f"neighbouring area{'s' if f['spread_from'] != 1 else ''} at jamming scale yesterday.")
    if "spoofing" in sig:
        out.append(f"Spoofing above its usual level: {f['spoofed_ah']:g} aircraft-hours spent in spoofing episodes, "
                   f"against a usual {f['spoof_usual']:g} (median of up to 30 earlier days).")
    if "ended" in sig:
        out.append(f"Ended: GPS interference here on {f['days_jammed_before']} of the 30 days before last week, none at "
                   f"jamming scale in the last 7 days, with steady traffic and severe GPS error back at background level.")
    if ev:
        hours = f", {ev[2]:02d}:00 to {ev[3]:02d}:59 UTC" if ev[2] is not None and ev[3] is not None else ""
        out.append(f"An hourly anomaly event ({ev[0]}) covered it{hours}, up to {ev[1]:.0f} points above that hour's "
                   "usual share.")
    if sat:
        out.append("Satellite receivers flagged the same area: " + ", ".join(sat) + ".")
    if nt:
        out.append(f"A GNSS NOTAM (interference or test) covered it: {', '.join(nt[:3])}.")
    if sonde:
        s = "; ".join(sonde[:2]) + (f"; and {len(sonde) - 2} more" if len(sonde) > 2 else "")
        out.append("Weather balloons agree: " + s[0].lower() + s[1:] + ".")
    return out


def unusual(sig, f):
    """One line: how unusual the day is against this place's own normal."""
    if "new" in sig:
        return f"Not seen here on any of the previous {f['days_prior']} days."
    if "above" in sig:
        times = f["share"] / f["usual"] if f["usual"] else None
        return (f"{times:.0f} times its usual share" if times and times < 100 else "Far above its usual share, which is near zero") + \
               f" ({pct(f['share'])} against {pct(f['usual'])})."
    if "spoofing" in sig:
        u = f["spoof_usual"]
        return (f"{f['spoofed_ah'] / u:.0f} times its usual spoofing" if u else "Spoofing where there usually is none") + \
               f" ({f['spoofed_ah']:g} against {u:g} aircraft-hours)."
    if "spread" in sig:
        return "At jamming scale today but not yesterday, next to an area that was."
    if "growing" in sig:
        return f"Larger than on any of the previous 7 days ({f['jam_cells']} cells against at most {f['jam_cells_prev_max']})."
    if "ended" in sig:
        return f"Interference here on {f['days_jammed_before']} of the 30 days before last week; quiet for the last 7."
    return ""


def build_day(day, ds, S, site, places=None, sondes=None):
    import h3
    i = ds.index(day)
    spoof = spoof_levels(load(os.path.join(site, "data", "spoof", f"{day}.json")))
    # only regions that could earn a point: at jamming scale or with 10+ severe aircraft-cells today, spoofing above
    # its usual, or at jamming scale on a day of the window the "ended" check reads
    regions = {r for r, t in S[day].items() if t[2] >= REGION_HEXES or (t[1] >= ABOVE_MIN_BAD and t[0] >= AREA_MIN_SAMPLE)}
    regions |= {r for r, v in spoof.items() if v[1] == "above"}
    for d in ds[max(0, i - 36):max(0, i - 6)]:
        regions |= {r for r, t in S[d].items() if t[2] >= REGION_HEXES}
    per = {}
    for r in sorted(regions):
        if r not in S[day]:
            S[day][r] = [0, 0, 0]
        sig, f = region_signals(r, ds, i, S, spoof)
        if sig:
            per[r] = (sig, f)
    evs = event_regions(load(os.path.join(site, "data", "events", f"{day}.json")))
    c2 = raised_regions(near_file(site, "cosmic2", day, 0))
    s6 = raised_regions(near_file(site, "s6", day, 0))
    circles = notam_circles(load(os.path.join(site, "data", "notams", f"{day}.json")))
    sd = sondes or {}
    balloons = sonde_evidence(sd.get(day), [sd[d] for d in sorted(sd) if d < day])
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import feeder_coverage as C
    blk = C.read_block(os.path.join(site, "data", "gnss", f"{day}.json"))
    agree, detail = {}, {}
    for r in per:
        a, d = [], {}
        if r in evs:
            a.append("event"); d["event"] = evs[r]
        if r in c2:
            a.append("cosmic2"); d.setdefault("sat", []).append(f"COSMIC-2 (score {c2[r]:.2f})")
        if r in s6:
            a.append("s6"); d.setdefault("sat", []).append(f"Sentinel-6 (score {s6[r]:.2f})")
        if circles:
            ll = h3.cell_to_latlng(r)
            hit = [c[3] for c in circles if km(ll, (c[0], c[1])) <= c[2] + 150]
            if hit:
                a.append("notam"); d["notam"] = hit
        if balloons:
            ll = h3.cell_to_latlng(r)
            hit = [b[2] for b in balloons if km(ll, (b[0], b[1])) <= SONDE_KM]
            if hit:
                a.append("sonde"); d["sonde"] = hit
        agree[r], detail[r] = a, d
    out = []
    for n, p in enumerate(rank(per, agree), 1):
        sig, f = per[p["best"]]
        d = detail.get(p["best"], {})
        lat, lon = h3.cell_to_latlng(p["best"])
        lanes = (["spoofing"] if "spoofing" in sig and len(sig) == 1 else ["aircraft"] + (["spoofing"] if "spoofing" in sig else []))
        lanes += [a for a in p["agree"] if a not in lanes]
        row = {"rank": n, "score": p["score"], "lat": round(lat, 2), "lon": round(lon, 2), "regions": p["regions"],
               "kinds": [k for k in ("new", "above", "growing", "spread", "spoofing", "ended") if k in {k for r in p["regions"] for k in per[r][0]}],
               "lanes": [LANE[x] for x in lanes], "reasons": reasons(sig, f, p["agree"], d.get("event"), d.get("sat"), d.get("notam"), d.get("sonde")),
               "unusual": unusual(sig, f), "facts": f, "wide": len(p["regions"]) >= WIDE_REGIONS}
        if blk is not None:                     # the day's coverage and calibration where this place lies
            worst, cal = C.notes(blk, p["regions"])
            row["coverage"] = worst
            if cal:
                row["calibration"] = cal
        if places is not None:
            try:
                row.update(places.label(lat, lon, p["regions"], event=len(p["regions"]) >= WIDE_REGIONS))
                row["where"] = places.where(lat, lon, p["regions"], event=len(p["regions"]) >= WIDE_REGIONS)
            except Exception:                   # a name is a nicety; the place stays
                pass
        spread = [r for r in p["regions"] if r != p["best"] and "spread" in per[r][0]]
        if spread and "spread" not in sig:      # the best area's sentences don't say it; the place does
            row["reasons"].append(f"Spread: {len(spread)} of its areas {'are' if len(spread) > 1 else 'is'} at jamming "
                                  "scale today but not yesterday, next to an area that was.")
        out.append(row)
    return {"day": day, "version": VERSION, "rule": RULE,
            "note": "A ranked list of measurements against each place's own usual level: not a warning, not a prediction "
                    "and not attribution.",
            "licence": "ODbL 1.0; derived from adsb.lol, with UCAR COSMIC-2 (CC BY 4.0), Copernicus Sentinel-6, GNSS "
                       "NOTAMs and SondeHub radiosonde telemetry (CC BY-SA 2.0; credit SondeHub and its receiver operators) "
                       "as credited on the map",
            "baseline_days": min(i, USUAL_DAYS), "places": out}


# ---------- hours: {day: {(region, hour): (aircraft, severe aircraft)}} from region_hourly, region-hours with 10+ aircraft
def hour_table(rows):
    """[(region, hour, aircraft, severe aircraft)] -> {(region, hour): (aircraft, severe)} for the hours that count."""
    return {(r, int(h)): (int(a), int(b or 0)) for r, h, a, b in rows if a and a >= HOUR_MIN_AIRCRAFT and 0 <= int(h) < 24}


def hour_tables(folder, days):
    """{day: hour_table} for the days whose <day>.region_hourly.parquet is in folder (needs pyarrow)."""
    out = {}
    for d in days:
        path = os.path.join(folder, f"{d}.region_hourly.parquet")
        if not os.path.exists(path):
            continue
        try:
            import pyarrow.parquet as pq
            t = pq.read_table(path, columns=["h3", "hour", "aircraft", "bad_live_aircraft"]).to_pydict()
        except Exception:  # noqa: BLE001 - that day goes without
            continue
        out[d] = hour_table(zip(t["h3"], t["hour"], t["aircraft"], t["bad_live_aircraft"]))
    return out


def hour_signals(r, h, ds, i, T, hot_before):
    """Points and facts for region r in UTC hour h of day ds[i]. T is {day: hour_table}; hot_before is the set of
    regions with a region-hour at HOUR_JAM_PCT+ on the previous USUAL_DAYS days."""
    a, b = T[ds[i]][(r, h)]
    prior = [T[d].get((r, h)) for d in ds[max(0, i - USUAL_DAYS):i]]
    shares = [100.0 * x[1] / x[0] for x in prior if x]
    usual = statistics.median(shares) if len(shares) >= USUAL_MIN else None
    sh = 100.0 * b / a
    sig, f = {}, {"aircraft": a, "bad": b, "share": round(sh, 1), "usual": None if usual is None else round(usual, 1),
                  "days_covered": len(shares), "hour": h}
    if usual is None or b < HOUR_MIN_BAD:
        return sig, f
    if sh >= HOUR_JAM_PCT and r not in hot_before:
        sig["new"] = POINTS["new"]
    if sh >= ABOVE_RATIO * usual:
        step = sum(1 for s in ABOVE_STEPS if sh - usual >= s)
        if step:
            sig["above"] = step
            f["excess"] = round(sh - usual, 1)
    return sig, f


def hour_reasons(sig, f):
    hours = f"{f['hour']:02d}:00 to {f['hour']:02d}:59 UTC"
    out = []
    if "new" in sig:
        out.append(f"New: {f['bad']} of {f['aircraft']} aircraft here had severe GPS error in the hour {hours}, and no hour "
                   "had 10% or more here on any of the previous 30 days.")
    if "above" in sig:
        out.append(f"{pct(f['share'])} of aircraft here had severe GPS error (worse than 93 m) in the hour {hours} ({f['bad']} of "
                   f"{f['aircraft']}), against a usual {pct(f['usual'])} in that hour: {f['excess']:.0f} points above this "
                   f"area's own median of the same hour on {f['days_covered']} earlier days.")
    return out


def hour_unusual(sig, f):
    if "new" in sig:
        return "No hour like it here on any of the previous 30 days."
    if "above" in sig:
        times = f["share"] / f["usual"] if f["usual"] else None
        return (f"{times:.0f} times this hour's usual share" if times and times < 100 else
                "Far above this hour's usual share, which is near zero") + f" ({pct(f['share'])} against {pct(f['usual'])})."
    return ""


def build_hours(day, ds, T, places=None):
    """The day's 24 hours of places, or None when the day has no region_hourly table."""
    import h3
    if day not in T:
        return None
    i = ds.index(day)
    hot_before = {r for d in ds[max(0, i - USUAL_DAYS):i] for (r, _), (a, b) in T[d].items() if 100.0 * b / a >= HOUR_JAM_PCT}
    by_hour = [[] for _ in range(24)]
    for (r, h), (a, b) in T[day].items():
        if b >= HOUR_MIN_BAD:
            by_hour[h].append(r)
    hours, names = [], {}
    for h in range(24):
        per = {}
        for r in sorted(by_hour[h]):
            sig, f = hour_signals(r, h, ds, i, T, hot_before)
            if sig:
                per[r] = (sig, f)
        out = []
        for n, p in enumerate(rank(per, {}), 1):
            sig, f = per[p["best"]]
            lat, lon = h3.cell_to_latlng(p["best"])
            row = {"rank": n, "score": p["score"], "lat": round(lat, 2), "lon": round(lon, 2), "regions": p["regions"],
                   "kinds": [k for k in ("new", "above") if any(k in per[r][0] for r in p["regions"])],
                   "lanes": [LANE["aircraft"]], "reasons": hour_reasons(sig, f), "unusual": hour_unusual(sig, f),
                   "facts": f, "wide": len(p["regions"]) >= WIDE_REGIONS}
            if places is not None:
                key = (p["best"], len(p["regions"]) >= WIDE_REGIONS)
                if key not in names:
                    try:
                        names[key] = dict(places.label(lat, lon, p["regions"], event=key[1]),
                                          where=places.where(lat, lon, p["regions"], event=key[1]))
                    except Exception:           # a name is a nicety; the place stays
                        names[key] = {}
                row.update(names[key])
            out.append(row)
        hours.append(out)
    return {"day": day, "version": VERSION, "rule": HOUR_RULE,
            "note": "Each hour ranked against the same hour's usual level: measurements, not a warning, not a prediction "
                    "and not attribution.",
            "licence": "ODbL 1.0; derived from adsb.lol", "baseline_days": min(i, USUAL_DAYS), "hours": hours}


def build(release, site, only_last=None):
    S = summaries(site, os.path.join(release, "hotspots-cache") if release else None)
    ds = sorted(S)
    out_dir = os.path.join(site, "data", "hotspots")
    os.makedirs(out_dir, exist_ok=True)
    places = None
    try:
        sys.path.insert(0, ROOT)
        import board
        places = board.Places(site)
    except Exception:
        places = None
    sondes = sonde_summaries(site)
    todo = ds[-only_last:] if only_last else ds
    written = []
    for day in todo:
        doc = build_day(day, ds, S, site, places, sondes)
        with open(os.path.join(out_dir, f"{day}.json"), "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, separators=(",", ":"))
        written.append(day)
    have = sorted(os.path.basename(p)[:10] for p in glob.glob(os.path.join(out_dir, "????-??-??.json")))
    hour_days = build_hour_files(release, site, places)
    with open(os.path.join(out_dir, "index.json"), "w", encoding="utf-8") as f:
        json.dump({"days": have, "hour_days": hour_days, "version": VERSION, "rule": RULE, "hour_rule": HOUR_RULE}, f,
                  separators=(",", ":"))
    return written


def build_hour_files(release, site, places=None):
    """SITE/data/hotspots/hours/<day>.json for each day in SITE/data/hours/index.json whose region_hourly table is in
    RELEASE_DIR/hours/; files for days no longer there are removed. Returns the days written."""
    idx = load(os.path.join(site, "data", "hours", "index.json")) or {}
    want = sorted(idx.get("days") or [])
    out_dir = os.path.join(site, "data", "hotspots", "hours")
    written = []
    if want and release:
        folder = os.path.join(release, "hours")
        have = sorted(os.path.basename(p)[:10] for p in glob.glob(os.path.join(folder, "????-??-??.region_hourly.parquet")))
        T = hour_tables(folder, [d for d in have if d <= want[-1]])
        ds = sorted(T)
        os.makedirs(out_dir, exist_ok=True)
        for day in want:
            doc = build_hours(day, ds, T, places)
            if doc is None:
                continue
            with open(os.path.join(out_dir, f"{day}.json"), "w", encoding="utf-8") as f:
                json.dump(doc, f, ensure_ascii=False, separators=(",", ":"))
            written.append(day)
    if os.path.isdir(out_dir):
        for name in os.listdir(out_dir):                # days that left the hour window
            if name.endswith(".json") and name[:10] not in written:
                os.remove(os.path.join(out_dir, name))
    return written


def main():
    argv, n = sys.argv[1:], None
    if "--days" in argv:                    # take --days N out first, so N is not read as SITE
        k = argv.index("--days")
        n = int(argv[k + 1])
        argv = argv[:k] + argv[k + 2:]
    args = [a for a in argv if not a.startswith("--")]
    if not args or len(args) > 2:
        sys.exit(__doc__)
    release = args[0]
    site = args[1] if len(args) > 1 else os.path.join(os.path.dirname(ROOT), "site")
    w = build(release, site, n)
    print(f"hotspots: {len(w)} days written ({w[0] if w else '-'} to {w[-1] if w else '-'})")


if __name__ == "__main__":
    main()
