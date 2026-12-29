#!/usr/bin/env python3
"""standing.py: standing GPS interference, from every published day map (1 Oct 2025 on).

Each region (an H3 res-2 area about 300 km across) is otherwise compared with its own 30-day median, so a region with
GPS interference every day reads "near its usual level" and never shows as a change. This lists those regions against
a fixed background level instead.

Rule (replayed day by day over every map day, so the leave mark needs no stored state):
  listed  when the median of the region's daily severe-error shares over the STANDING_WINDOW map days to that day is
          STANDING_IN % or more, from a median of STANDING_MIN_AIRCRAFT+ aircraft-cells a day and STANDING_MIN_DAYS+
          days that each had AREA_MIN_SAMPLE+ (a day's share counts only on such a day);
  stays   listed until that median is below STANDING_OUT %, or the median aircraft-cells a day below
          STANDING_OUT_AIRCRAFT, so a region near the mark doesn't flap.
  since   the first day of the region's current run. The first day the rule can judge is the 30th map day
          (30 Oct 2025); a run that reaches it may be older ("or earlier").
Thresholds measured on the published day maps, 1 Oct 2025 to 14 Dec 2026, summed to res-2 regions: of the 820 regions
with 50+ aircraft-cells a day, the median region's 30-day median share was 0.0%, the 90th percentile 1.2% and the 95th
3.3%. Entering at 10% and leaving below 8% (or below 40 aircraft-cells a day) gave 14 entries and 13 exits over 120
days, against 23 and 24 with one mark at 10%; 11 to 17 regions were listed on any day.

A region's totals for a day are kept in the deploy's build cache (CACHE_DIR/region-days, keyed by the day map's bytes),
so a deploy reads only new or changed maps in full.

Output: SITE/data/standing.json (contract standing/1)
  regions   the regions listed on the newest day: board-style row facts, the daily shares of the last 30 days
            (`series`, null on days under AREA_MIN_SAMPLE aircraft-cells) and monthly totals (`months`:
            [month, median daily share %, days counted, map days, median aircraft-cells a day, days listed])
  days      every judged day's list: {day: {region: [30-day median share %, listed since]}}
Standard library, plus h3 for the region of each map cell.
"""
import json
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

AREA_MIN_SAMPLE = 50                                   # aircraft-cells a day before a region's share counts (board.py)
STANDING_IN, STANDING_OUT = 10.0, 8.0                  # 30-day median severe-error share, %: enter at, leave below
STANDING_MIN_AIRCRAFT, STANDING_OUT_AIRCRAFT = AREA_MIN_SAMPLE, 40   # median aircraft-cells a day: enter at, leave below
STANDING_MIN_DAYS, STANDING_WINDOW = 20, 30            # days in the window with AREA_MIN_SAMPLE+ aircraft-cells; window
STANDING_REFERENCE = 1.0                               # fixed reference, %: the background level of board.ended_check
CACHE_VERSION = "region-days/1"                        # change when region_totals changes, to rebuild the kept days
RULE = (f"standing interference = an H3 res-2 region whose median daily severe-error share over the {STANDING_WINDOW} "
        f"map days to the day is {STANDING_IN:g}% or more, from a median of {STANDING_MIN_AIRCRAFT}+ aircraft-cells a day "
        f"and {STANDING_MIN_DAYS}+ days with {AREA_MIN_SAMPLE}+; it stays listed until that share is below "
        f"{STANDING_OUT:g}% or the median below {STANDING_OUT_AIRCRAFT} aircraft-cells a day; fixed reference "
        f"{STANDING_REFERENCE:g}% (background)")


def region_totals(cells, cols):
    """{H3 res-2 region: [aircraft-cells, severe-error aircraft-cells]} summed over a day map's res-4 cells."""
    import h3
    i_h, i_a, i_b = cols.index("h3"), cols.index("aircraft"), cols.index("bad_live")
    out = {}
    for c in cells:
        t = out.setdefault(h3.cell_to_parent(c[i_h], 2), [0, 0])
        t[0] += c[i_a]
        t[1] += c[i_b]
    return out


def day_totals(site, days, cache_dir=None):
    """{day: region totals} for every listed day whose map is in SITE/data/gnss, kept in CACHE_DIR/region-days."""
    import build_cache
    store = build_cache.Store(cache_dir, "region-days")
    out = {}
    for d in days:
        p = os.path.join(site, "data", "gnss", f"{d}.json")
        if not os.path.exists(p):
            continue
        with open(p, "rb") as f:
            raw = f.read()
        k = build_cache.key(CACHE_VERSION, raw)
        kept = store.get(k, ".json")
        if kept is not None:
            out[d] = json.loads(kept)
            continue
        m = json.loads(raw)
        if not m.get("cells"):
            continue
        out[d] = region_totals(m["cells"], m["cols"])
        store.put(k, json.dumps(out[d], separators=(",", ":"), sort_keys=True).encode(), ".json")
    store.prune()
    return out


def window_stats(a, s):
    """(median aircraft-cells a day, median daily share or None with under STANDING_MIN_DAYS counted days, counted days)
    for one region's window: a = aircraft-cells per day, s = daily share % or None (under AREA_MIN_SAMPLE)."""
    sh = [x for x in s if x is not None]
    return statistics.median(a), (statistics.median(sh) if len(sh) >= STANDING_MIN_DAYS else None), len(sh)


def replay(ds, totals):
    """Every judged day's list, {day: {region: facts}}, the rule applied to each day in turn (ds sorted, oldest first).
    facts: share30_pct, aircraft_day, days_counted, listed_since, since_first_read."""
    out = {}
    if len(ds) < STANDING_WINDOW:
        return out
    series = {}                                       # region -> ([aircraft-cells], [share or None]) over ds
    for i, d in enumerate(ds):
        for r, (a, b) in totals.get(d, {}).items():
            if a >= AREA_MIN_SAMPLE and 100 * b / a >= STANDING_OUT and r not in series:
                series[r] = None
    for r in series:
        v = [totals.get(d, {}).get(r, [0, 0]) for d in ds]
        series[r] = ([a for a, _ in v], [100 * b / a if a >= AREA_MIN_SAMPLE else None for a, b in v])
    first = ds[STANDING_WINDOW - 1]
    on, start = set(), {}
    for i in range(STANDING_WINDOW - 1, len(ds)):
        lo = i - STANDING_WINDOW + 1
        now = {}
        for r, (a, s) in series.items():
            ac, sh, n = window_stats(a[lo:i + 1], s[lo:i + 1])
            if sh is not None and ((sh >= STANDING_IN and ac >= STANDING_MIN_AIRCRAFT)
                                   or (r in on and sh >= STANDING_OUT and ac >= STANDING_OUT_AIRCRAFT)):
                now[r] = (ac, sh, n)
        for r in now:
            if r not in on:
                start[r] = ds[i]
        on = set(now)
        out[ds[i]] = {r: {"share30_pct": round(sh, 1), "aircraft_day": int(ac), "days_counted": n,
                          "listed_since": start[r], "since_first_read": start[r] == first}
                      for r, (ac, sh, n) in now.items()}
    return out


def recent(r, ds, totals):
    """The newest window's daily shares (1 decimal, None under AREA_MIN_SAMPLE) and the days at STANDING_IN % or more."""
    v = [totals.get(d, {}).get(r, [0, 0]) for d in ds[-STANDING_WINDOW:]]
    sh = [round(100 * b / a, 1) if a >= AREA_MIN_SAMPLE else None for a, b in v]
    return sh, sum(1 for x in sh if x is not None and x >= STANDING_IN)


def months(r, ds, totals, hist):
    """Monthly totals for one region: [month, median daily share % (None under STANDING_MIN_DAYS // 2 counted days),
    days counted, map days, median aircraft-cells a day, days listed]."""
    by = {}
    for d in ds:
        by.setdefault(d[:7], []).append(d)
    out = []
    for m, mds in sorted(by.items()):
        v = [totals.get(d, {}).get(r, [0, 0]) for d in mds]
        sh = [100 * b / a for a, b in v if a >= AREA_MIN_SAMPLE]
        out.append([m, round(statistics.median(sh), 1) if len(sh) >= STANDING_MIN_DAYS // 2 else None, len(sh), len(mds),
                    int(statistics.median(a for a, _ in v)), sum(1 for d in mds if r in hist.get(d, {}))])
    return out


def build(site, days, cache_dir=None, row=None):
    """The board's `standing` section, and SITE/data/standing.json. `row(region, facts)` adds the board's place names
    (board.region_row); without it a row holds only the region and the facts."""
    totals = day_totals(site, days, cache_dir)
    ds = sorted(totals)
    hist = replay(ds, totals)
    if not hist:
        raise ValueError(f"only {len(ds)} day maps; the rule needs {STANDING_WINDOW}")
    day = ds[-1]
    rows = []
    for r, f in sorted(hist[day].items(), key=lambda kv: (-kv[1]["share30_pct"], kv[0])):
        series, over = recent(r, ds, totals)
        f = dict(f, days_over=over, window_days=len(series), series=series)
        rows.append(row(r, f) if row else dict(region=r, **f))
    sec = {"day": day, "count": len(rows), "reference_pct": STANDING_REFERENCE, "enter_pct": STANDING_IN,
           "leave_pct": STANDING_OUT, "first_day": ds[0], "first_judged": ds[STANDING_WINDOW - 1], "rule": RULE,
           "rows": rows}
    out = {"version": "standing/1", "rule": RULE, "reference_pct": STANDING_REFERENCE, "first_day": ds[0],
           "first_judged": ds[STANDING_WINDOW - 1], "day": day,
           "licence": "ODbL 1.0, derived from adsb.lol",
           "regions": [dict(x, months=months(x["region"], ds, totals, hist)) for x in rows],
           "days": {d: {r: [f["share30_pct"], f["listed_since"]] for r, f in sorted(v.items())} for d, v in hist.items()}}
    path = os.path.join(site, "data", "standing.json")
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(out, fh, separators=(",", ":"), ensure_ascii=False)
    return sec


if __name__ == "__main__":
    site = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "site")
    days = [d["day"] for d in json.load(open(os.path.join(site, "data", "gnss", "days.json"), encoding="utf-8"))]
    s = build(site, days, sys.argv[2] if len(sys.argv) > 2 else None)
    print(f"standing: {s['count']} regions on {s['day']}")
