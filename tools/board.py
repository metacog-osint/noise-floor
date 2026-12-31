#!/usr/bin/env python3
"""board.py: the home page status board's data, built at deploy: SITE/data/board.json.

  python3 tools/board.py RELEASE_DIR [SITE]

Reads what the deploy already has (SITE/data/gnss/*.json day maps and days.json, trend.json, events/<day>.json,
events-monthly.json, sea/sea.json, places.json; RELEASE_DIR/faa_gps_tests.json, <day>.loss_daily.parquet,
<day>.spoof.json, cygnss/<day>.cygnss.json, <day>.s6.json, <day>.smap.json), the public list of official notices (site_src/official_notices.json), and
two live snapshots taken at build time: EASA's table of FIRs with GNSS interference reports, and ESA's ionospheric
scintillation nowcast. Every section is built on its own: a source that fails leaves its section out and is named in
"problems", and the deploy carries on.

Sections: summary (one line), hotspots (named areas: today, against the 30 days before, 30-day series), changes (H3
res-2 regions at jamming scale: new, fell below, ended, long-running), declared (announced US GPS tests, official notices, EASA
FIRs), loss (aircraft heard by MLAT but sending no position), scintillation, spoofing, cygnss, sentinel6, smap, events (this month's
graded counts), outside_check (agreement with GPSJam by region and day, from tools/agreement.py's
SITE/data/agreement/index.json), freshness. Aggregates only; licences are stated in the file.
"""
import bisect
import glob
import json
import math
import os
import re
import statistics
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import layer_ages  # noqa: E402

UA = {"User-Agent": "noise-floor board (github.com/metacog-osint/noise-floor)"}
JAM_MIN_AIRCRAFT, JAM_SCORE, REGION_HEXES = 5, 10.0, 3        # the map's colouring rule and the events level check
# "Ended" needs more than falling below jamming scale (suite review 15 Nov 2026, Mistake 2; decided 16 Nov):
# coverage on each of the last 7 days (aircraft-cells >= ENDED_MIN_AIRCRAFT and >= half the region's own median over
# the 30 days before) and a pooled 7-day severe-error share at background level. In regions never at jamming scale,
# 95% of 7-day windows with 500+ aircraft-cells a day pooled to 0.92% or less (live day maps 10 Oct-15 Nov 2026).
ENDED_MIN_AIRCRAFT, ENDED_COVER, ENDED_MAX_SHARE = 500, 0.5, 1.0
# "Fell below jamming scale" needs the test to have been able to fire: on this many of the last 7 map days the region had
# REGION_HEXES+ hexes with JAM_MIN_AIRCRAFT+ aircraft (feeder_coverage's "not covered" turned round). Replayed over the
# 446 day maps to 22 Dec 2026: of region-days called "fell below", those with a 7-day severe share of 10%+ went from
# 23.9% to 1.2%; the regions moved out had a median of 9 aircraft-cells a day (1,774 for the rest) and were back at
# jamming scale on 49% of their testable days in the next 14 (13% for the rest).
BELOW_MIN_TESTABLE = 5
# "Started" needs the same of the days before: on this many of the 30 the region could have reached jamming scale.
# Replayed over the 447 day maps to 23 Dec 2026, with each region counted once a week: 163 regions started and 69 were
# only first seen. Aircraft-cells a day in the last 7 days against the 30 before had a median ratio of 0.98 in the
# started regions and 3.02 in the first-seen ones, and 37 of the 59 first-seen regions with any aircraft before already
# had a severe share of 10% or more over those 30 days (1 of the 163).
NEW_MIN_TESTABLE = 15
SHORT_DAY = 0.6                                               # a day under this share of its usual aircraft-cells is short (tools/area_series.py LOW_VOLUME)
LOOKBACK = 60                                                 # days of day maps read for the changes section
FAR_KM = 1000                                                 # a new spoofed-to place this far from its aircraft is named in the summary
LOSS_BOXES = {"Suwałki–Ełk": (53.5, 54.35, 21.6, 23.0)}       # added to the trend's named areas (position-loss write-up)
EASA_URL = "https://www.easa.europa.eu/en/domains/air-operations/global-navigation-satellite-system-outages-and-alterations"
ESA_URL = "https://swe.ssa.esa.int/assets/ism/ism_nowcast/{}_nowcast_grid.xml"
ESA_REC = re.compile(r"<ns2:date>([^<]+)</ns2:date><ns2:stringValue>([^<]+)</ns2:stringValue><ns2:stringValue>([^<]+)"
                     r"</ns2:stringValue><ns2:stringValue>([^<]+)</ns2:stringValue><ns2:stringValue>([^<]+)</ns2:stringValue>")
# date, lon, lat, value, error (the same parse as the data repo's capture script)


def load(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def km(a, b):
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    x = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(b[1] - a[1]) / 2) ** 2
    return 12742 * math.asin(min(1.0, math.sqrt(x)))


class Places:
    def __init__(self, site):
        try:                                  # place names are a nicety: a bad file leaves cards unnamed, not missing
            pl = (load(os.path.join(site, "data", "places.json"), {}) or {}).get("places", [])
            self.pl = [p for p in pl if len(p) > 3 and isinstance(p[3], (int, float)) and p[3] <= 5]
        except Exception:
            self.pl = []

    def _by_lat(self):
        """(list indices sorted by latitude, their latitudes), rebuilt when the list changes."""
        if getattr(self, "_ix_of", None) is not self.pl or self._ix_n != len(self.pl):
            order = sorted(range(len(self.pl)), key=lambda i: self.pl[i][1])
            self._ix, self._ix_of, self._ix_n = (order, [self.pl[i][1] for i in order]), self.pl, len(self.pl)
        return self._ix

    def nearest(self, lat, lon, limit=350):
        """(name, [lat, lon]) of the nearest listed place within `limit` km, or (None, None). Only the places within
        `limit` km of latitude can be nearer than `limit` (a degree of latitude is 111.2 km on km()'s sphere), so only
        they are measured, in list order, which keeps the first of equally near places as before."""
        best, hit = limit, (None, None)
        try:
            order, lats = self._by_lat()
            d = limit / 111.0 + 0.01
            rows = [self.pl[i] for i in sorted(order[bisect.bisect_left(lats, lat - d):bisect.bisect_right(lats, lat + d)])]
        except TypeError:                     # a place without a numeric latitude: measure them all, as before
            rows = self.pl
        for p in rows:
            d = km((lat, lon), (p[1], p[2]))
            if d < best:
                best, hit = d, (p[0], [p[1], p[2]])
        return hit

    def near(self, lat, lon, limit=350):
        return self.nearest(lat, lon, limit)[0]

    def area(self, lat, lon, cells=()):
        """(name, place [lat, lon] or None) for a jamming region or event: a listed place within 150 km in the same
        country, else the country it lies in (tools/area_names.py)."""
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import area_names
        return area_names.area_name(self.pl, lat, lon, cells)

    def area_kind(self, lat, lon, cells=()):
        """area() plus the kind of name ("place", "country", "sea", "offshore" or None) and, for a country or sea, a
        reference such as "220 km W of Tbilisi" (area_names.ref)."""
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import area_names
        return area_names.area_ref(self.pl, lat, lon, cells)

    def where(self, lat, lon, cells=(), event=False, point=False):
        """The full words: 'near Doha', 'in the Baltic Sea, 260 km S of Stockholm', for an event 'across 25
        countries, centred near Zagreb' (area_names.where)."""
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import area_names
        return area_names.where(self.pl, lat, lon, cells, event=event, point=point)

    def label(self, lat, lon, cells=(), event=False, point=False):
        """{"label", "label_where"} for the Today page: 'Doha (Qatar)' and 'near Doha (Qatar)'
        (area_names.page_name)."""
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import area_names
        name, words = area_names.page_name(self.pl, lat, lon, cells, event=event, point=point)
        return {"label": name, "label_where": words}


def _countries(rows):
    return bool(rows) and all(r.get("near_kind") in ("country", "sea") for r in rows)


def fetch(url, timeout=60):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read()


# ---------------------------------------------------------------- GNSS: hotspots and changes
AREA_MIN_SAMPLE = 50     # aircraft-hexes a day before an area's share counts (tools/export_site_data.py)


USUAL_DAYS, USUAL_MIN = 30, 7      # a headline number's usual level: the median of the 30 days before, from 7 or more


def usual(values, nd=0):
    """The median of the up to USUAL_DAYS values before the newest one, or None with fewer than USUAL_MIN of them."""
    prior = [v for v in values[-USUAL_DAYS - 1:-1] if v is not None]
    if len(prior) < USUAL_MIN:
        return None
    m = round(statistics.median(prior), nd)
    return m if nd else int(m)


def unknown_share(unknown, graded):
    """{"unknown", "unknown_pct"}: aircraft-cells heard with no accuracy reading within a minute of any report there, and
    their share of all aircraft-cells heard in the same cells. A severe share leaves them out, so it rests on fewer aircraft
    than were heard. {} when the day's files don't count them; no percentage under AREA_MIN_SAMPLE aircraft-cells."""
    if unknown is None or graded is None:
        return {}
    heard = unknown + graded
    return {"unknown": unknown, "unknown_pct": round(100 * unknown / heard, 1) if heard >= AREA_MIN_SAMPLE else None}


def hotspots(trend):
    out = []
    days = trend["days"]
    for name, r in trend["regions"].items():
        n = r.get("aircraft_hexes")         # files made before the floor carry small-sample shares: mask them here
        sh = [None if v is None or (n and i < len(n) and n[i] is not None and n[i] < AREA_MIN_SAMPLE) else v
              for i, v in enumerate(r["share"])]
        today = sh[-1]
        prior = [v for v in sh[-31:-1] if v is not None]
        med = statistics.median(prior) if prior else None
        out.append({"name": name, "label": SHORT.get(name, name), "box": r.get("box"), "today": today, "median30": None if med is None else round(med, 1),
                    "change": None if today is None or med is None else round(today - med, 1),
                    "series": sh[-30:], "aircraft_hexes": (r.get("aircraft_hexes") or [None])[-1],
                    **unknown_share((r.get("unknown") or [None])[-1], (r.get("aircraft_hexes") or [None])[-1])})
    out.sort(key=lambda x: -(x["today"] or 0))
    return {"day": days[-1], "measure": trend.get("measure"), "areas": out}


def jam_regions(cells, cols):
    """H3 res-2 regions with at least REGION_HEXES res-4 hexes at jamming scale (hex score 100 x max(bad - 1, 0) /
    aircraft >= JAM_SCORE with >= JAM_MIN_AIRCRAFT aircraft), as {region: hexes}."""
    import h3
    i_h, i_a, i_b = cols.index("h3"), cols.index("aircraft"), cols.index("bad_live")
    count = {}
    for c in cells:
        a = c[i_a]
        if a >= JAM_MIN_AIRCRAFT and 100 * max(c[i_b] - 1, 0) / a >= JAM_SCORE:
            r = h3.cell_to_parent(c[i_h], 2)
            count[r] = count.get(r, 0) + 1
    return {r: n for r, n in count.items() if n >= REGION_HEXES}


def region_totals(cells, cols):
    """{H3 res-2 region: [aircraft-cells, severe-error aircraft-cells]} summed over its res-4 cells."""
    import h3
    i_h, i_a, i_b = cols.index("h3"), cols.index("aircraft"), cols.index("bad_live")
    out = {}
    for c in cells:
        t = out.setdefault(h3.cell_to_parent(c[i_h], 2), [0, 0])
        t[0] += c[i_a]
        t[1] += c[i_b]
    return out


def ended_check(r, last7, before, totals):
    """The 'ended' gate for a region that fell below jamming scale: (passed, 7-day share %, fewest aircraft-cells)."""
    ac = [totals.get(d, {}).get(r, [0, 0])[0] for d in last7]
    bad = sum(totals.get(d, {}).get(r, [0, 0])[1] for d in last7)
    usual = statistics.median([totals.get(d, {}).get(r, [0, 0])[0] for d in before]) if before else 0
    share = round(100 * bad / sum(ac), 2) if sum(ac) else None
    covered = min(ac) >= max(ENDED_MIN_AIRCRAFT, ENDED_COVER * usual)
    return covered and share is not None and share <= ENDED_MAX_SHARE, share, min(ac)


def testable_regions(cells, cols):
    """The H3 res-2 regions where jam_regions() could fire: REGION_HEXES+ hexes with JAM_MIN_AIRCRAFT+ aircraft."""
    import h3
    i_h, i_a = cols.index("h3"), cols.index("aircraft")
    count = {}
    for c in cells:
        if c[i_a] >= JAM_MIN_AIRCRAFT:
            r = h3.cell_to_parent(c[i_h], 2)
            count[r] = count.get(r, 0) + 1
    return {r for r, n in count.items() if n >= REGION_HEXES}


def below_check(r, last7, before, totals, testable):
    """Whether a region with no jamming-scale day in the last 7 can be said to have fallen below jamming scale:
    (None or the reason it can't, days of the 7 on which the test could fire, severe share % over the 30 before)."""
    n = sum(1 for d in last7 if r in testable.get(d, ()))
    a7, b7, a30, b30 = (sum(totals.get(d, {}).get(r, [0, 0])[k] for d in ds) for ds in (last7, before) for k in (0, 1))
    share30 = round(100 * b30 / a30, 2) if a30 else None
    if n < BELOW_MIN_TESTABLE:
        return "few_aircraft", n, share30
    return (None if a7 and a30 and b7 / a7 < b30 / a30 else "share_not_lower"), n, share30


def short_day(day, cells):
    """The newest day against the median of the 30 days before when far fewer aircraft were heard on it (under SHORT_DAY),
    else None. `cells` is each day's worldwide aircraft-cells, oldest first. The day's counts stand as they are."""
    med = usual(cells)
    if not med or cells[-1] >= SHORT_DAY * med:
        return None
    pct = round(100 * cells[-1] / med)
    return {"day": day, "pct_of_usual": pct, "note": f"Far fewer aircraft than usual were heard on {_dayname(day)}, about {pct}% of "
            "the usual number, so the counts for that day are likely to read low."}


def changes(site, days, places):
    import h3
    recent = [d["day"] for d in days][-LOOKBACK:]
    per_day, totals, testable, unknown = {}, {}, {}, {}
    for day in recent:
        m = load(os.path.join(site, "data", "gnss", f"{day}.json"))
        if m and m.get("cells"):
            per_day[day] = jam_regions(m["cells"], m["cols"])
            totals[day] = region_totals(m["cells"], m["cols"])
            if "unknown" in m["cols"]:
                unknown[day] = sum(c[m["cols"].index("unknown")] for c in m["cells"])
            testable[day] = testable_regions(m["cells"], m["cols"])
    ds = sorted(per_day)
    if len(ds) < 14:
        raise ValueError(f"only {len(ds)} day maps")
    last7, before = ds[-7:], ds[-37:-7]
    seen7 = set().union(*(per_day[d] for d in last7))
    seen_before = {}
    for d in before:
        for r in per_day[d]:
            seen_before[r] = seen_before.get(r, 0) + 1
    today = per_day[ds[-1]]

    def row(r, extra):
        la, lo = h3.cell_to_latlng(r)
        name, at, kind, ref = places.area_kind(la, lo, [r])
        return {"region": r, "lat": round(la, 2), "lon": round(lo, 2), "near": name, "near_at": at,
                "near_kind": kind, "near_ref": ref, "where": places.where(la, lo, [r]), **places.label(la, lo, [r]), **extra}

    new, first_seen = [], []            # started, or only first seen because too few aircraft were heard before
    for r in seen7:
        if r not in seen_before:
            n = sum(1 for d in before if r in testable[d])
            (new if n >= NEW_MIN_TESTABLE else first_seen).append(
                row(r, {"days_in_last7": sum(1 for d in last7 if r in per_day[d]), "testable_before": n}))
    ended, below, unclear = [], [], []
    for r, n in seen_before.items():
        if n >= 3 and r not in seen7:
            ok, share, fewest = ended_check(r, last7, before, totals)
            why, seen, share30 = below_check(r, last7, before, totals, testable)
            x = row(r, {"days_in_prior30": n, "share7_pct": share, "min_aircraft": fewest, "share30_pct": share30,
                        "testable_days": seen})
            if ok or not why:
                (ended if ok else below).append(x)
            else:
                unclear.append({**x, "reason": why})
    span = ds[-LOOKBACK:]
    long_running = [r for r in set().union(*(per_day[d] for d in span))
                    if sum(1 for d in span if r in per_day[d]) >= 0.9 * len(span)]
    # Ties break on the region id, so the same week names the same places on every build (new regions came from a
    # set, and Doha and Pavlodar became Doha and Beijing between two builds on 15 Nov 2026).
    new.sort(key=lambda x: (-x["days_in_last7"], x["region"]))
    first_seen.sort(key=lambda x: (-x["days_in_last7"], x["region"]))
    ended.sort(key=lambda x: (-x["days_in_prior30"], x["region"]))
    below.sort(key=lambda x: (-x["days_in_prior30"], x["region"]))
    unclear.sort(key=lambda x: (-x["days_in_prior30"], x["region"]))
    few, flat = ([x for x in unclear if x["reason"] == k] for k in ("few_aircraft", "share_not_lower"))
    # All map cells together: the share of aircraft with severe GPS error, worldwide, and its usual level.
    world = [[sum(t[k] for t in totals[d].values()) for k in (0, 1)] for d in ds]
    shares = [round(100 * bad / n, 2) if n else None for n, bad in world]
    # The windows count map days, so a day the source never posted stretches them: `last7` says which dates they cover.
    return {"day": ds[-1], "last7": {"from": last7[0], "to": last7[-1], "calendar_days": _days_between(last7[0], last7[-1]) + 1},
            "regions_today": len(today), "regions_usual": usual([len(per_day[d]) for d in ds]),
            "world": {"share": shares[-1], "usual": usual(shares, 2), "aircraft_hexes": world[-1][0],
                      "aircraft_hexes_usual": usual([n for n, _ in world]), **unknown_share(unknown.get(ds[-1]), world[-1][0])},
            "short_day": short_day(ds[-1], [n for n, _ in world]), "new": new[:8], "new_count": len(new),
            "first_seen": first_seen[:8], "first_seen_count": len(first_seen),
            "below": below[:8], "below_count": len(below), "ended": ended[:8], "ended_count": len(ended),
            "unclear": few[:8] + flat[:8], "unclear_count": len(unclear),
            "unclear_reasons": {"few_aircraft": len(few), "share_not_lower": len(flat)},
            "long_running": len(long_running), "long_running_days": len(span),
            "rule": f"an H3 res-2 region with {REGION_HEXES}+ hexes at jamming scale; new = in the last 7 days and none of "
                    f"the 30 before, with {REGION_HEXES}+ hexes of {JAM_MIN_AIRCRAFT}+ aircraft on {NEW_MIN_TESTABLE}+ of those 30 (so the test "
                    "could fire); first seen = the same, but on fewer of those 30, so it may not be new; fell below jamming scale = on 3+ of those 30 days and none of the last 7, with "
                    f"{REGION_HEXES}+ hexes of {JAM_MIN_AIRCRAFT}+ aircraft on {BELOW_MIN_TESTABLE}+ of the last 7 (so the test could fire) and a 7-day "
                    "severe-error share lower than over the 30 before; unclear = the same, but without enough aircraft "
                    "(few_aircraft) or without a lower share (share_not_lower); ended = "
                    f"on 3+ of those 30 days and none of the last 7, with {ENDED_MIN_AIRCRAFT}+ aircraft-hexes (and half the region's usual number) on each "
                    f"of the last 7 days and a 7-day severe-error share of {ENDED_MAX_SHARE:g}% or less (background); "
                    f"long-running = 90% of the days read ({len(span)})"}


def region_row(places, r, extra):
    """A region's board row: its centre and place names (as changes() writes them), plus `extra`."""
    import h3
    la, lo = h3.cell_to_latlng(r)
    name, at, kind, ref = places.area_kind(la, lo, [r])
    return {"region": r, "lat": round(la, 2), "lon": round(lo, 2), "near": name, "near_at": at,
            "near_kind": kind, "near_ref": ref, "where": places.where(la, lo, [r]), **places.label(la, lo, [r]), **extra}


def standing_section(release, site, days, places):
    """Standing interference (tools/standing.py): regions whose 30-day median severe-error share stays high, which
    read "near their usual level" against their own median. Replayed over every map day since 1 Oct 2025, with each
    day's region totals kept in the deploy's build cache; also writes site/data/standing.json."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import standing
    cache = os.path.join(release, "build-cache") if release and os.path.isdir(release) else None
    return standing.build(site, [d["day"] for d in days], cache, row=lambda r, f: region_row(places, r, f))


def standing_spoofing_section(release, site, places):
    """Standing spoofing (tools/standing_spoof.py): regions where aircraft are spoofed day after day, which read "near" against
    their own median. Replayed over every published spoofing day; also writes site/data/standing-spoofing.json."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import standing_spoof
    files = sorted(glob.glob(os.path.join(release, "*.spoof.json"))) if release else []
    return standing_spoof.build(site, files, row=lambda r, f: region_row(places, r, f))


COVER_NAMED = 6            # countries named in the coverage line; the rest are counted (all are in the lists)
COVER_DAYS = 30            # map days read for "nearest to interference"
COVER_CITY_RANK = 1        # places.json rank (Natural Earth scale rank) of the big cities named when not covered


def _list(names, n=COVER_NAMED, more="more"):
    names = list(names)
    if len(names) <= n:
        return _and(names)
    return ", ".join(names[:n]) + f" and {len(names) - n} {more}"


def coverage(site, day, places, days=()):
    """Where Noisefloor could not see on the newest map day (tools/feeder_coverage.py, coverage/2): countries whose
    listed cities all lie in not-covered regions, countries with no city in a covered region (thin), big cities
    without coverage elsewhere, and the day's calibration flags with where they apply. Countries are named nearest
    first to a region at jamming scale on any of the last COVER_DAYS map days (Noisefloor's own readings), so the
    blind spots beside known interference lead; Antarctica is left out."""
    import h3
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import feeder_coverage as C
    import area_names as A
    m = load(os.path.join(site, "data", "gnss", f"{day}.json"))
    if not m or not m.get("cells"):
        raise ValueError(f"no map file for {day}")
    blk = m.get("coverage") or C.site_block(m)
    cls = C.class_of(blk)
    cs = C.countries(cls, os.path.join(site, "data", "places.json"))
    cs.pop("AQ", None)
    jam = set()
    for d in [x["day"] for x in days][-COVER_DAYS:]:
        dm = load(os.path.join(site, "data", "gnss", f"{d}.json"))
        if dm and dm.get("cells"):
            jam |= set(jam_regions(dm["cells"], dm["cols"]))
    centres = [h3.cell_to_latlng(r) for r in sorted(jam)]
    pl = [p for p in (load(os.path.join(site, "data", "places.json"), {}) or {}).get("places", []) if len(p) > 3]
    where_cc = {}
    for p in pl:
        cc = A._place_country(p[1], p[2])
        if cc:
            where_cc.setdefault(cc, []).append(p)

    def dist(cc):
        ds = [km((p[1], p[2]), c) for p in where_cc.get(cc, []) for c in centres]
        return round(min(ds)) if ds else None

    order = sorted(cs.items(), key=lambda kv: (dist(kv[0]) if dist(kv[0]) is not None else 1e9, -kv[1]["places"], kv[1]["name"]))
    nc = [{"cc": cc, "name": c["name"], "cities": c["not_covered"], "km_to_interference": dist(cc)}
          for cc, c in order if c["class"] == "not_covered"]
    thin = [{"cc": cc, "name": c["name"], "cities_not_covered": c["not_covered"], "cities_thin": c["thin"],
             "km_to_interference": dist(cc)} for cc, c in order if c["class"] == "thin"]
    gone = {x["cc"] for x in nc} | {x["cc"] for x in thin} | {"AQ"}
    cities = []
    for cc, ps in where_cc.items():
        for p in ps:
            if cc not in gone and isinstance(p[3], (int, float)) and p[3] <= COVER_CITY_RANK and \
                    cls.get(h3.latlng_to_cell(p[1], p[2], 2), "not_covered") == "not_covered":
                ds = [km((p[1], p[2]), c) for c in centres]
                cities.append({"name": p[0], "cc": cc, "country": cs.get(cc, {}).get("name") or A.country_name(cc),
                               "km_to_interference": round(min(ds)) if ds else None})
    cities.sort(key=lambda c: (c["km_to_interference"] if c["km_to_interference"] is not None else 1e9, c["name"]))
    cal = []
    for fid, f in (blk.get("flags") or {}).items():
        hit = {r: next(x for x in v if x.get("id") == fid) for r, v in (blk.get("calibration") or {}).items()
               if any(x.get("id") == fid for x in v)}
        regs = sorted(hit, key=lambda r: (-(hit[r].get("share") or 0), r))      # position loss: highest share first
        names = []
        for r in regs:
            la, lo = h3.cell_to_latlng(r)
            nm = places.area(la, lo, [r])[0]
            if nm and nm not in names:
                names.append(nm)
        row = {"id": fid, "measure": f["measure"], "direction": f["direction"], "text": f["text"], "basis": f["basis"],
               "regions": regs, "where": names}
        if fid == "sbas":
            row["areas"] = sorted({x["area"] for r in regs for x in blk["calibration"][r] if x.get("id") == "sbas"})
        cal.append(row)
    parts = []
    if nc:
        parts.append(f"No aircraft data over {_list([x['name'] for x in nc], more='more countries and territories')}: "
                     "Noisefloor can't see interference there.")
    if thin:
        parts.append(f"Few aircraft heard over {_list([x['name'] for x in thin])}: a quiet reading there is not a clear one.")
    if cities:
        parts.append(f"No aircraft data either near {_list([c['name'] + ' (' + c['country'] + ')' for c in cities], 8)}.")
    return {"day": day, "version": C.VERSION, "rule": blk.get("rule") or C.SITE_RULE,
            "country_rule": "a country is not covered when every one of its listed cities (Natural Earth populated "
                            "places) lies in a not-covered region, and thin when none lies in a covered one",
            "classes": {k: len(blk.get(k) or []) for k in ("covered", "thin", "not_covered")},
            "not_covered": nc, "thin": thin, "cities_not_covered": cities, "calibration": cal,
            "order": f"nearest first to a region at jamming scale on any of the last {COVER_DAYS} map days",
            "line": " ".join(parts), "file": f"/data/gnss/{day}.json"}


def top_events(site, day, places):
    ev = load(os.path.join(site, "data", "events", f"{day}.json"))
    if not ev:
        return None
    rows = []
    for e in ev.get("anomalies", []):
        if e.get("m") == "jam" and e.get("tier") in ("major", "notable"):
            name, at, kind, ref = places.area_kind(e["lat"], e["lon"], e.get("cells") or [])
            rows.append({"tier": e["tier"], "peak": e.get("peak"), "excess": e.get("excess"), "h0": e.get("h0"),
                         "h1": e.get("h1"), "lat": e["lat"], "lon": e["lon"], "near": name, "near_at": at,
                         "near_kind": kind, "near_ref": ref,
                         "where": places.where(e["lat"], e["lon"], e.get("cells") or [], event=True),
                         **places.label(e["lat"], e["lon"], e.get("cells") or [], event=True), "aircraft": e.get("n"),
                         "cells": e.get("cells") or [], "heavy_share": e.get("hs"), "test": e.get("test"),
                         **({"near_mark": True} if e.get("near_mark") else {})})
    try:                                # calibration flags where an event lies (tools/feeder_coverage.py)
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import feeder_coverage as C
        blk = C.read_block(os.path.join(site, "data", "gnss", f"{day}.json"))
        for r in rows if blk else []:
            cal = C.notes(blk, r["cells"])[1]
            if cal:
                r["calibration"] = cal
    except Exception:  # noqa: BLE001      # a note, not the event
        pass
    rows.sort(key=lambda r: r["tier"] != "major")    # majors first, each tier in the analysis's own order (stable)
    # Every major and notable event, not the first six: a cap of six fired exactly six event items a day, 31 Oct to
    # 13 Nov, and cut a Baltic event (suite review 15 Nov 2026, Mistake 3). The feed tiers them; the page shows six.
    return {"day": day, "events": rows, "majors": sum(1 for r in rows if r["tier"] == "major"),
            "bursts": len(ev.get("bursts") or []), "tests": len(ev.get("tests") or [])}


# ---------------------------------------------------------------- declared and official
NOTAM_CANCEL = re.compile(r"^\s*(NOTAM\s+)?CNL\s*\.?\s*$", re.I)   # the same rule as site_src/map-notams.js


def notam_counts(index_row, doc):
    """The day's counts without the notices whose whole text only cancels another one. The day file keeps them.
    n counts every notice with its copies, groups and counts count copies once. Without the day file the index row's
    own counts stand."""
    n, groups, counts = index_row["n"], index_row["groups"], dict(index_row.get("counts") or {})
    for r in (doc or {}).get("notices") or []:
        if NOTAM_CANCEL.match(r.get("text") or ""):
            n -= 1 + len(r.get("copies") or [])
            groups -= 1
            if counts.get(r.get("kind")):
                counts[r["kind"]] -= 1
    return {"n": n, "groups": groups, "counts": counts}


def declared(release, site, now):
    out = {}
    tests = load(os.path.join(release, "faa_gps_tests.json"))
    if tests:
        t0, t7 = now.strftime("%Y-%m-%dT%H:%MZ"), (now + timedelta(days=7)).strftime("%Y-%m-%dT%H:%MZ")
        end_day = now.strftime("%Y-%m-%d") + "T23:59Z"
        rows = []
        for t in tests.get("tests", {}).values():
            w = [x for x in t.get("windows", []) if x[1] >= t0 and x[0] <= t7]
            if w:
                rows.append({"id": t["id"], "place": t.get("place", ""), "next": min(x[0] for x in w),
                             "today": any(x[0] <= end_day for x in w), "url": t.get("notice_url") or t.get("url", "")})
        rows.sort(key=lambda r: r["next"])
        out["faa_tests"] = {"today": sum(1 for r in rows if r["today"]), "next7": len(rows), "list": rows[:8],
                            "source": "FAA SPANS flight advisories (US public domain)"}
    notices = load(os.path.join(ROOT, "site_src", "official_notices.json"))
    if notices:
        out["notices"] = [n for n in notices.get("notices", []) if not n.get("valid_to_utc") or n["valid_to_utc"] >= now.strftime("%Y-%m-%dT%H:%MZ")]
    nt = load(os.path.join(site, "data", "notams", "index.json"))    # pipeline/gnss_notams.py site, run before the board
    if nt and nt.get("days"):
        d = nt["days"][-1]
        out["notams"] = {"day": d["day"], **notam_counts(d, load(os.path.join(site, "data", "notams", d["day"] + ".json"))),
                         "source_note": nt.get("source_note")}
    return out


def easa_firs():
    """EASA's 7-day and 30-day tables of FIRs with GNSS interference (spoofing column, reported column)."""
    return easa_parse(fetch(EASA_URL).decode("utf-8", "replace"))


def easa_parse(s, url=EASA_URL):
    """The FIR tables in a copy of EASA's page (live, or an Internet Archive capture: tools/easa_history.py)."""
    import html as H
    tables = []
    for m in re.finditer(r"<h2[^>]*>\s*impacted FIRs in the last (\d+) days on ([0-9/]+)\s*</h2>(.*?)</table>", s, re.S | re.I):
        rows = []
        for tr in re.finditer(r"<tr[^>]*>(.*?)</tr>", m.group(3), re.S):
            cells = {c: H.unescape(re.sub(r"<[^>]+>", "", v)).strip()
                     for c, v in re.findall(r'<td class="col-(\w+)"[^>]*>(.*?)</td>', tr.group(1), re.S)}
            if cells.get("name"):
                rows.append({"rank": cells.get("rank"), "region": cells.get("region"), "icao": cells.get("icao"),
                             "name": cells["name"].title(), "spoofing": cells.get("spoofing") == "*",
                             "reported": cells.get("reported") == "*"})
        d, mo, y = m.group(2).split("/")
        tables.append({"days": int(m.group(1)), "date": f"{y}-{mo}-{d}", "firs": rows})
    if not tables:
        raise ValueError("FIR tables not found on the EASA page")
    return {"url": url, "tables": tables, "credit": "Source: EASA (European Union Aviation Safety Agency), "
            "GNSS outages and alterations: impacted FIRs (ADS-B data and reports)"}


# ---------------------------------------------------------------- phase B: position loss and scintillation
LOSS_MIN_HEARD = 50      # aircraft heard in an area on a day before its share counts towards the usual level


def loss_areas(path, boxes):
    """One day's position loss by named area: rows of name, aircraft heard, heard only by MLAT, share and cells."""
    import pyarrow.parquet as pq
    t = pq.read_table(path, columns=["lat", "lon", "heard", "mlat_only", "mlat_any"]).to_pydict()
    rows = []
    for name, (a0, a1, o0, o1) in boxes.items():
        idx = [i for i, la in enumerate(t["lat"]) if a0 <= la <= a1 and o0 <= t["lon"][i] <= o1]
        heard = sum(t["heard"][i] for i in idx)
        mo = sum(t["mlat_only"][i] for i in idx)
        mlat_hexes = sum(1 for i in idx if t["mlat_any"][i] > 0)
        if heard:
            rows.append({"name": name, "label": SHORT.get(name, name), "heard": heard, "mlat_only": mo,
                         "share": round(100 * mo / heard, 1), "hexes": len(idx), "hexes_with_mlat": mlat_hexes})
    return rows


def position_loss(release, trend):
    files = sorted(glob.glob(os.path.join(release, "*.loss_daily.parquet")))
    if not files:
        raise ValueError("no loss_daily files")
    path = files[-1]
    boxes = {n: r["box"] for n, r in trend["regions"].items()}
    boxes.update(LOSS_BOXES)
    rows = loss_areas(path, boxes)
    first = (datetime.strptime(os.path.basename(path)[:10], "%Y-%m-%d") - timedelta(days=USUAL_DAYS)).strftime("%Y-%m-%d")
    before = {}
    for f in files[-USUAL_DAYS - 1:-1]:
        if os.path.basename(f)[:10] < first:
            continue
        try:
            for r in loss_areas(f, boxes):
                if r["heard"] >= LOSS_MIN_HEARD:
                    before.setdefault(r["name"], []).append(r["share"])
        except Exception:                # one unreadable older day only thins the usual level
            continue
    for r in rows:
        r["usual"] = usual(before.get(r["name"], []) + [None], 1)
    rows.sort(key=lambda r: -r["share"])
    return {"day": os.path.basename(path)[:10], "areas": rows, "definition": "aircraft heard by MLAT but sending no GNSS "
            "position, of all aircraft heard in the area (aircraft-hexes); a lower bound, and only where MLAT reaches"}


def esa_credit(now=None):
    """ESA asks for the year its data were received, which is the year of the build that fetched them."""
    year = (now or datetime.now(timezone.utc)).year
    return ("Data provided by the European Space Agency (ESA) as part of its Space Safety Programme (S2P). "
            f"© ESA {year}. Derived summary of the ISM nowcast (CLS).")


def scintillation():
    """A derived snapshot of ESA's current nowcast: highest S4 and sigma-phi, cells at ICAO moderate or worse."""
    vals, when = {}, set()
    for name in ("s4", "sigma_phi"):
        recs = ESA_REC.findall(fetch(ESA_URL.format(name), timeout=90).decode("utf-8", "replace"))
        if len(recs) < 10000:
            raise ValueError(f"{name}: only {len(recs)} cells")
        when |= {r[0][:16] for r in recs}
        vals[name] = [(float(r[1]), float(r[2]), float(r[3])) for r in recs]   # lon, lat, value
    out = {"valid_utc": min(when).replace("T", " ") + "Z" if when else None}
    for name, thr in (("s4", (0.5, 0.8)), ("sigma_phi", (0.4, 0.7))):
        v = vals[name]
        top = max(v, key=lambda x: x[2])
        out[name] = {"max": round(top[2], 2), "at": [round(top[1], 1), round(top[0], 1)],
                     "moderate_cells": sum(1 for x in v if x[2] >= thr[0]), "severe_cells": sum(1 for x in v if x[2] >= thr[1])}
    out["level"] = ("severe" if out["s4"]["severe_cells"] or out["sigma_phi"]["severe_cells"] else
                    "moderate" if out["s4"]["moderate_cells"] or out["sigma_phi"]["moderate_cells"] else "below moderate")
    out["thresholds"] = "ICAO GNSS scintillation categories: S4 0.5/0.8, sigma-phi 0.4/0.7 rad (moderate/severe)"
    out["credit"] = esa_credit()
    return out


# ---------------------------------------------------------------- phase C: spoofing and CYGNSS
def spoofing(release, places, made=None):
    """The spoofing card. made: site/data/spoof/history.json as tools/spoof_site.py wrote it at this deploy, whose
    `new`, `targets` and `regions` are the same values new_targets(), track() and regions_now() return here, so the
    board reads them instead of working them out again; None works them out."""
    files = sorted(glob.glob(os.path.join(release, "*.spoof.json")))
    if not files:
        raise ValueError("no spoofing summaries yet")
    days = []
    for f in files[-USUAL_DAYS - 1:]:
        s = load(f)
        if s:
            days.append(s)
    last = days[-1]
    vic = []
    for r in (last.get("victim_res2_top") or [])[:6]:
        la, lo = r.get("lat"), r.get("lon")
        vic.append({**r, "near": places.near(la, lo) if la is not None else None,
                    **(places.label(la, lo, [r["region"]] if r.get("region") else []) if la is not None else {})})
    out = {"day": last["day"], "version": last.get("version"), "active": last.get("active"),
            "active_usual": usual([s.get("active") for s in days]),
            "episodes": last.get("episodes"), "aircraft": last.get("aircraft_with_episodes"), "victims": vic,
            "spoofed_to": [p for p in (last.get("spoofed_to_top") or [])        # 0°, 0° is a default, not a place
                           if not _at_zero(p)][:5],
            "series": [{"day": s["day"], "active": s.get("active")} for s in days[-30:]],
            "new_places": made["new"] if made else _new_places(release, places),
            "place_levels": _place_levels(release, places, made["targets"] if made else None),
            "region_levels": made["regions"] if made else _region_levels(files, places),
            "note": "Where receivers were, not where a transmitter is. Offset tracks with no jump are missed."}
    for r in (out["region_levels"] or {}).get("above") or []:
        r.update(places.label(r["lat"], r["lon"], [r["region"]]))
    for r in (out["new_places"] or {}).get("new") or []:
        r.update(places.label(r["lat"], r["lon"], point=True))
    out["line"] = spoof_line(out)
    return out


def _region_levels(files, places):
    """Regions (where aircraft really were) above their own usual level on the newest day with regional shares, and
    all regions together (tools/spoof_site.py regions_now(), with the announced US GPS tests in the same release
    folder); None without such a day."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import spoof_site
        tests = spoof_site.load_tests(os.path.dirname(files[-1])) if files else []
        return spoof_site.regions_now(spoof_site.share_days(files), places, tests)
    except Exception:                    # a nicety on the card: never stop the spoofing section
        return None


LEVEL_WORD = {"above": "above", "near": "near", "below": "below"}


def spoof_line(sp):
    """One plain sentence for the Today page from the board's spoofing section: the newest day's regions against their
    usual level, else the active episodes. Fixed rules, no forecast words."""
    if not sp:
        return None
    rl = sp.get("region_levels") or {}
    day = rl.get("day") or sp.get("day")
    when = _dayname(day) if day else ""
    tot = rl.get("total") or {}
    if rl and tot.get("level"):
        n = rl.get("above_count") or 0
        names = list(dict.fromkeys(a.get("label") or a["near"] for a in rl.get("above") or [] if a.get("near") or a.get("label")))[:3]
        if n:
            head = (f"Spoofing on {when} was above its usual level in {_num(n)} region{'' if n == 1 else 's'}"
                    + (f", furthest above it in {_and(names)}" if names else ""))
            k = rl.get("above_in_tests") or 0
            if k:
                head += (" (inside an announced US GPS test area)" if k == n else
                         f" ({_num(k)} of them inside an announced US GPS test area)")
        else:
            head = f"Spoofing on {when} was not above its usual level in any region"
        return head + f"; all regions together were {LEVEL_WORD[tot['level']]} their usual level."
    if sp.get("active") is not None:
        return f"{sp['active']} active spoofing episodes on {when}; no usual level yet (too few earlier days)."
    return None


def _at_zero(p):
    """A point at 0°, 0°: the spoofed-to map's own test (tools/spoof_site.py is_zero(), within ZERO_KM), so the card
    and the map drop the same points. A point with no position is dropped too, as before: there is nothing to show."""
    if p.get("lat") is None or p.get("lon") is None:
        return True
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import spoof_site
    return spoof_site.is_zero(p)


def _new_places(release, places):
    """Spoofed-to places new on the newest targets day (tools/spoof_site.py new_targets()); None without files."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import spoof_site
        return spoof_site.new_targets(release, places)
    except Exception:                    # a nicety on the card: never stop the spoofing section
        return None


def _place_levels(release, places, t=None):
    """Spoofed-to places above their own usual level on the newest targets day, and all places together
    (tools/spoof_site.py track(), or t, its result as spoof_site.py wrote it); None without files."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import spoof_site
        import h3
        t = t if t is not None else spoof_site.track(spoof_site.target_days(release), places)
        if not t.get("to"):
            return None
        above = []
        for r in t["above"]:
            regs = []
            for reg, n in r.get("regions") or []:
                la, lo = h3.cell_to_latlng(reg)
                regs.append({"region": reg, "episodes": n, "near": places.near(la, lo) if places else None})
            above.append({k: r[k] for k in ("lat", "lon", "near", "latest", "usual", "first", "days")} | {"regions": regs})
        return {"day": t["to"], "earlier_days": t["earlier_days"], "above": above, "above_count": t["above_count"],
                "total": t["total"], "rule": t["level_rule"]}
    except Exception:                    # a nicety on the card: never stop the spoofing section
        return None


def cygnss(release, places):
    files = sorted(glob.glob(os.path.join(release, "*.cygnss.json")))
    if not files:
        raise ValueError("no CYGNSS summaries yet")
    s = load(files[-1])
    top = []
    for r in (s.get("top") or [])[:6]:
        top.append({**r, "near": places.near(r["lat"], r["lon"], limit=500)})
    return {"day": s["day"], "judged_cells": s.get("judged_cells"), "raised_cells": s.get("raised_cells"), "top": top,
            "note": "Noise floor of GPS reflections seen from orbit; the beam is a few hundred km wide, so this is "
                    "exposure, not a transmitter site. About 38°N to 38°S."}


def swx_card(release, places):
    """Limb S4 and ground ROTI, the newest day of each (tools/swx_site.py card): measurements with no baseline."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import swx_site
    return swx_site.card(release, places)


def _latlng(cell):
    import h3
    return h3.cell_to_latlng(cell)


def sentinel6(release, places, spacing_km=1500.0, top=3):
    """The newest Sentinel-6A day: its raised cells and the strongest regions, at least spacing_km apart."""
    files = sorted(glob.glob(os.path.join(release, "*.s6.json")))
    if not files:
        raise ValueError("no Sentinel-6 files yet")
    s = load(files[-1])
    if s.get("peaks"):                         # named at source (tools/s6_daily.py, the NISAR lane's gazetteer)
        return {"day": s["day"], "raised_cells": s.get("raised_cells"), "judged_cells": s.get("judged_cells"),
                "threshold": s.get("threshold"), "peaks": [{**p, "near": p.get("where"), **places.label(p["lat"], p["lon"], point=True)} for p in s["peaks"][:top]],
                "note": "Sentinel-6A's own GPS receiver: regions where it lost signal strength on all its links at once; "
                        "each cell draws on everything within 3,800 km, so these are regions, not transmitter sites."}
    peaks = []
    for c, score, _ in sorted(s.get("cells") or [], key=lambda r: -r[1]):
        la, lo = _latlng(c)
        if all(km((la, lo), (p["lat"], p["lon"])) >= spacing_km for p in peaks):
            peaks.append({"lat": round(la, 2), "lon": round(lo, 2), "score": score, "near": places.near(la, lo, limit=500),
                          **places.label(la, lo, point=True)})
        if len(peaks) == top:
            break
    return {"day": s["day"], "raised_cells": s.get("raised_cells"), "judged_cells": s.get("judged_cells"),
            "threshold": s.get("threshold"), "peaks": peaks,
            "note": "Sentinel-6A's own GPS receiver: regions where it lost signal strength on all its links at once; each "
                    "cell draws on everything within 3,800 km, so these are regions, not transmitter sites."}


def smap(release, places, spacing_km=500.0, top=3):
    """The newest SMAP 7-day window: stand-out emitter cells (count and the strongest few, apart) and busy regions."""
    files = sorted(glob.glob(os.path.join(release, "*.smap.json")))
    if not files:
        raise ValueError("no SMAP files yet")
    s = load(files[-1])
    strongest = [{**p, "near": p.get("where"), **places.label(p["lat"], p["lon"], point=True)} for p in (s.get("strongest") or [])[:top]]
    for c, share, contrast, looks in ([] if strongest else sorted(s.get("sources") or [], key=lambda r: (-r[2], -r[1], -r[3]))):
        la, lo = _latlng(c)
        if all(km((la, lo), (p["lat"], p["lon"])) >= spacing_km for p in strongest):
            strongest.append({"lat": round(la, 2), "lon": round(lo, 2), "share": share, "contrast": contrast,
                              "near": places.near(la, lo, limit=500), **places.label(la, lo, point=True)})
        if len(strongest) == top:
            break
    return {"day": s["day"], "window": s.get("window"), "sources": len(s.get("sources") or []),
            "busy_regions": len(s.get("busy") or []), "strongest": strongest,
            "note": "Interference in the protected 1400-1427 MHz band flagged by NASA's SMAP: single emitters standing out "
                    "of a quiet background, many likely L-band radars. Not GPS jammers."}


# ---------------------------------------------------------------- the board
SHORT = {   # watched-area names as they read inside a sentence, and (with a capital) in the page's table
    "Kaliningrad and approaches": "Kaliningrad (Russia)", "Suwałki–Ełk": "Suwałki and Ełk (Poland)", "Southern Black Sea offshore Turkey": "the southern Black Sea",
    "Caucasus": "the Caucasus", "Gulf of Finland / Estonia–Russia border": "the Gulf of Finland",
    "Western Black Sea coast": "the western Black Sea", "Cyprus–Levant": "Cyprus and the Levant",
    "Strait of Hormuz / Gulf of Oman": "the Strait of Hormuz", "High latitude excl. Baltic/Russia": "high latitudes (outside the Baltic and Russia)",
}
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _dayname(d):
    """'2026-10-26' -> '26 Oct 2026' (the site's date style)."""
    return f"{int(d[8:10])} {MONTHS[int(d[5:7]) - 1]} {d[:4]}"


def _days_between(a, b):
    """Calendar days from day a to day b ('YYYY-MM-DD')."""
    return (datetime.strptime(b[:10], "%Y-%m-%d") - datetime.strptime(a[:10], "%Y-%m-%d")).days


def old_day(b):
    """The newest aircraft day when it is older than the aircraft layer's allowed age (LAYERS: 2 UTC days before the
    build), else None."""
    day = (b.get("freshness") or {}).get("aircraft_day") or (b.get("changes") or {}).get("day") \
        or (b.get("hotspots") or {}).get("day")
    if not day or not b.get("built_utc"):
        return None
    return day if _days_between(day, b["built_utc"]) > next(r[4] for r in LAYERS if r[0] == "aircraft") else None


def week_words(c, old):
    """What the brief calls the last 7 map days: "this week" only when they are current and run without a gap."""
    w = c.get("last7") or {}
    if w.get("calendar_days", 7) > 7:
        return f"in the last 7 days with data ({_dayname(w['from'])} to {_dayname(w['to'])})"
    return f"in the week to {_dayname(old)}" if old else "this week"


WORDS = ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine"]


def _and(xs):
    xs = [x for x in xs if x]
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1] if xs else ""


def _num(n):
    """A count inside a sentence: 'one', 'six', '12'."""
    return WORDS[n].lower() if n < len(WORDS) else str(n)


def _brief_name(r):
    """A named area in the brief: the board's label ('Chandigarh (India)', 'Saudi Arabia (330 km W of Abu Dhabi)',
    area_names.page_name); a row made before labels falls back to its name and reference."""
    if r.get("label"):
        return r["label"]
    return (f"{r['near']} ({r['near_ref']})" if r.get("near_kind") in ("country", "sea") and r.get("near_ref")
            else r["near"])


def _named(names, n, some, countries=False):
    """', near A and B' (', in A and B' when every name is a country) when the names cover all n areas; otherwise
    `some` (', among them ') and the names."""
    return (((", in " if countries else ", near ") if len(names) == n else some) + _and(names)) if names else ""


BRIEF_SMALL = 500        # aircraft-cells: a lead share resting on fewer is given with its count
BRIEF_MEASURE = "The share of aircraft with severe GPS error was "   # the site's name for NACp below 8 (93 m or worse)


def brief(b):
    """The home page's bottom line, by fixed rules (not written by a person), in up to two sentences. It is also the
    headline other sites quote, so it names what it measures for a reader who has never seen Noisefloor.

    Order: new or rising interference comes first. The watched-area sentence (1) leads when an area is above its
    usual level, or when no interference started this week; otherwise the interference sentence (2) leads. An area
    below its usual level is named only when no area is above its own.

    1. The watched areas: today's share of aircraft with severe GPS error (NACp below 8: the aircraft reports its
       position could be off by 93 m or more) against its median over the 30 days before, "its usual level". Areas
       below 5% both today and usually are left out. An area 5 points or more from its median is given as the two
       numbers, "44.3% over Kaliningrad (Russia), against a usual 52.3%", with no word for the size of the gap (the first area named also
       gives its count when that is under BRIEF_SMALL aircraft-cells, "50.4% of 228 aircraft-cells over ..."): in
       some areas the share moves that far on most days. Anything less is "near its usual level". It never says
       "rose" or "fell": the comparison is with the month before, and a lower share can mean jammed aircraft stopped
       reporting a position at all, which the page's position-loss row shows.
    2. GPS interference by area (changes(): H3 res-2 regions with 3+ cells at jamming scale): it "started this week"
       in a region seen on any of the last 7 days and none of the 30 before, when the test could have fired on 15+
       of the 30 (NEW_MIN_TESTABLE). With fewer such days it was only "first seen", which a sentence of its own says
       with the reason, and then the brief never says that interference started in none. A region seen on 3+ of those 30 days and
       none of the last 7 "fell below jamming scale" when the test could have fired on 5+ of the 7 days and its share
       of aircraft with severe error is lower than over the 30 (below_check()). Where too few aircraft were heard for
       that, the brief gives their number in a sentence of its own and claims nothing. It "ended" only when it also passes ended_check() (enough
       aircraft on each of the last 7 days and a background-level severe-error share), because a region can drop
       under the 3-cell mark while degraded aircraft and graded events go on (suite review 15 Nov 2026, Mistake 2;
       it replaced "has stopped" on 16 Nov). "Fell" appears only in "fell below jamming scale". Neither says "this
       week", since it may have happened before the week began. Up to two new areas and one area of each other kind
       are named by tools/area_names.py: a listed place within 150 km, else the country most of the area lies in
       ("in Turkey" when every name is a country, "near Doha" otherwise); a country carries its reference in
       brackets, "Saudi Arabia (330 km W of Abu Dhabi)" (area_names.ref, 18 Nov 2026), and a city its country,
       "Doha (Qatar)" (area_names.page_name, 14 Dec 2026).
    3. Standing interference (standing_section, tools/standing.py), last: the regions whose median share of aircraft
       with severe GPS error over the last 30 days reached 10% and has not dropped below 8%, which read "near their
       usual level" in (1) and (2). "Went on", never "rose": it says the level held. Up to two are named, highest
       share first, and the sentence gives the range of the listed areas' medians (an area held by the 8% mark is
       under 10%).
    When far fewer aircraft than usual were heard on the newest day (short_day()), the brief opens by saying so.
    When the newest aircraft day is more than 2 UTC days old, the brief opens by naming it, and no sentence says "this
    week" or "the last 30 days": they give the dates they cover. A gap inside the last 7 map days is dated the same way.
    A section that is missing leaves its sentence out."""
    out = []
    old = old_day(b)
    areas = [a for a in ((b.get("hotspots") or {}).get("areas") or [])
             if a.get("today") is not None and a.get("median30") is not None and a.get("change") is not None]
    big = sorted((a for a in areas if max(a["today"], a["median30"]) >= 5), key=lambda a: -a["today"])
    name = lambda a: SHORT.get(a["name"], a["name"])  # noqa: E731
    # the first area's share says how many aircraft-cells it rests on when they are few
    count = lambda a, i: f" of {a['aircraft_hexes']:,} aircraft-cells" if i == 0 and (a.get("aircraft_hexes") or BRIEF_SMALL) < BRIEF_SMALL else ""  # noqa: E731
    up = [a for a in big if a["change"] >= 5][:2]
    down = [a for a in big if a["change"] <= -5][:2]
    if up or down:
        out.append(BRIEF_MEASURE + ", and ".join(f"{a['today']:g}%{count(a, i)} over {name(a)}, against a usual {a['median30']:g}%"
                                                 for i, a in enumerate(up or down)) + ".")
    elif big:
        out.append(f"{BRIEF_MEASURE}near its usual level over {_and([name(a) for a in big[:2]])}.")
    c = b.get("changes")
    started_first = not up and bool(c and c.get("new_count"))
    if c:
        rows = [r for r in c.get("new") or [] if r.get("near")][:2]
        new = [_brief_name(r) for r in rows]
        n = c.get("new_count") or 0
        week = week_words(c, old)
        started = f"started in {_num(n)} area{'' if n == 1 else 's'} {week}{_named(new, n, ', among them ', _countries(rows))}"
        tails = []
        for key, verb in (("ended", "ended in"), ("below", "fell below jamming scale in")):
            k = c.get(f"{key}_count") or 0
            if k:
                rows = [r for r in c.get(key) or [] if r.get("near")][:1]
                areas = "" if n or tails else f" area{'' if k == 1 else 's'}"
                tails.append(f"{verb} {_num(k)}{areas}{_named([_brief_name(r) for r in rows], k, ', including ', _countries(rows))}")
        fn = c.get("first_seen_count") or 0
        rows = [r for r in c.get("first_seen") or [] if r.get("near")][:2]
        first = (f"was first seen in {_num(fn)} area{'' if fn == 1 else 's'} {week}"
                 f"{_named([_brief_name(r) for r in rows], fn, ', among them ', _countries(rows))}, but too few aircraft were heard "
                 f"there before then to tell whether it is new.") if fn else ""
        tail = (", and " if "," in tails[0] else " and ").join(tails) if tails else ""
        if n and tails:
            out.append(f"GPS interference {started}; it {tail}.")
        elif n:
            out.append(f"GPS interference {started}; none fell below jamming scale.")
        elif tails:
            out.append(f"GPS interference {tail}" + ("." if fn else f"; it started in none {week}."))
        elif fn:
            out.append(f"GPS interference {first}")
        elif week == "this week":
            out.append("GPS interference has not started or fallen below jamming scale in any area this week.")
        else:
            out.append(f"GPS interference did not start or fall below jamming scale in any area {week}.")
        if fn and (n or tails):
            out[-1] += f" It {first}"
        k = (c.get("unclear_reasons") or {}).get("few_aircraft") or 0
        if k:
            out[-1] += (f" In {_num(k)} area{'' if k == 1 else 's'} with recent interference, too few aircraft were heard "
                        "to tell whether it goes on.")
    if started_first:
        out.insert(0, out.pop())
    st = b.get("standing") or {}
    k = st.get("count") or 0
    if k:
        rows = [r for r in st.get("rows") or [] if r.get("near")][:2]
        sh = [r["share30_pct"] for r in st.get("rows") or [] if r.get("share30_pct") is not None]
        span = (f"{min(sh):g}%" if min(sh) == max(sh) else f"{min(sh):g}% to {max(sh):g}%") if sh else ""
        out.append(f"Standing GPS interference went on in {_num(k)} area{'' if k == 1 else 's'}"
                   f"{_named([_brief_name(r) for r in rows], k, ', among them ', _countries(rows))}"
                   + (f": a median of {span} of aircraft there had severe GPS error over the "
                      f"{'30 days to ' + _dayname(old) if old else 'last 30 days'}." if span else "."))
    if out and (c or {}).get("short_day"):
        out.insert(0, c["short_day"]["note"])
    if old and out:
        out.insert(0, f"No new aircraft data since {_dayname(old)}, so this describes that day and the days before it.")
    return " ".join(out)


def summary_line(b):
    parts = []
    ch = b.get("changes")
    if ch:
        parts.append(f"{ch['regions_today']} areas with GPS interference on {_dayname(ch['day'])}"
                     + (f" (when only {ch['short_day']['pct_of_usual']}% of the usual aircraft were heard)" if ch.get("short_day") else "")
                     + (f", {ch['new_count']} new {week_words(ch, old_day(b))}" if ch["new_count"] else "")
                     + (f", {ch['first_seen_count']} first seen {week_words(ch, old_day(b))} where few aircraft were heard before"
                        if ch.get("first_seen_count") else "")
                     + (f", {ch['ended_count']} ended" if ch.get("ended_count") else "")
                     + (f", {ch['below_count']} below jamming scale" if ch.get("below_count") else ""))
    hs = (b.get("hotspots") or {}).get("areas") or []
    rise = max((a for a in hs if a["change"] is not None), key=lambda a: a["change"], default=None)
    if rise and rise["change"] >= 5:
        parts.append(f"biggest rise: {rise['name']} (+{rise['change']:g} points)")
    lo = [a for a in ((b.get("loss") or {}).get("areas") or []) if not a.get("hexes") or a["hexes_with_mlat"] / a["hexes"] >= 0.5]
    if lo and lo[0]["share"] >= 20:
        parts.append(f"{lo[0]['name']}: {lo[0]['share']:g}% of aircraft heard sent no position")
    sp = b.get("spoofing")
    if sp and sp.get("active") is not None:
        parts.append(f"{sp['active']} active spoofing episodes ({_dayname(sp['day'])})")
        far = [x for x in ((sp.get("new_places") or {}).get("new") or []) if (x.get("km_from_aircraft") or 0) >= FAR_KM]
        if far:
            parts.append(f"aircraft shown at a new far-off false position near {far[0]['near'] or 'an unnamed place'}"
                         + (f" and {len(far) - 1} more" if len(far) > 1 else ""))
    sc = b.get("scintillation")
    if sc and sc.get("valid_utc"):
        try:
            age_h = (datetime.strptime(b["built_utc"], "%Y-%m-%dT%H:%MZ") - datetime.strptime(sc["valid_utc"], "%Y-%m-%d %H:%MZ")).total_seconds() / 3600
        except (KeyError, ValueError):
            age_h = 99
        if age_h <= 3:                    # ESA's nowcast sometimes stops updating; the card shows its time either way
            parts.append(f"scintillation {sc['level']}")
    return "; ".join(parts) + "." if parts else ""


def skipped_builders(path):
    """Deploy builders that failed before the board was made: lines of `key<TAB>name` that deploy-site.yml appends to
    the file named by BUILDER_PROBLEMS. Returns [{"key", "name"}], one per key, in file order ([] with no file)."""
    out, seen = [], set()
    if not path or not os.path.exists(path):
        return out
    with open(path, encoding="utf-8") as f:
        for line in f:
            key, _, name = line.strip().partition("\t")
            if key and key not in seen:
                seen.add(key)
                out.append({"key": key, "name": name.strip() or key})
    return out


def outside_areas(site, areas):
    """Adds to each watched area how its share compares with GPSJam's over the same box and 30 days
    (tools/agreement_areas.py), as "gpsjam". Areas stay as they are when that file was not built at this deploy."""
    doc = load(os.path.join(site, "data", "agreement", "areas.json"))
    rows = {r["name"]: r for r in (doc or {}).get("areas") or []}
    for a in areas:
        r = rows.get(a["name"])
        if r:
            a["gpsjam"] = {"noisefloor_share": r["noisefloor_share"], "gpsjam_share": r["gpsjam_share"], "ratio": r["ratio"],
                           "differs": r["differs"], "days": r["days"], "first_day": doc["first_day"], "last_day": doc["last_day"]}


def outside_check(site):
    """The lane's outside check: tools/agreement.py's last 30 scored days and the whole period, against GPSJam.
    None when the agreement builder did not run at this deploy (its files are not in git)."""
    idx = load(os.path.join(site, "data", "agreement", "index.json"))
    if not idx or not idx.get("line"):
        return None
    rec, al = idx["recent"], idx["all"]
    return {"source": "GPSJam", "line": idx["line"], "first_day": rec["first_day"], "last_day": rec["last_day"],
            "recent": {**rec["rates"], "kappa_linear": rec["levels"]["kappa_linear"], **rec["region_days"]},
            "since": idx["first_day"],
            "all": {**al["rates"], "kappa_linear": al["levels"]["kappa_linear"], **al["region_days"]},
            "pass_marks": {k: v["result"] for k, v in idx["pass_marks"].items()},
            "method": "/validation#agreement", "data": "/data/agreement/index.json", "credit": idx["credit"],
            "planned": idx.get("planned")}


# ---------------------------------------------------------------- freshness by layer
# Each layer's newest data against the lag it normally runs at, so a layer that has stopped is named.
# (key, name, where its newest day or time comes from, unit, allowed age). Days: stale when the newest day is more than
# that many UTC days before today. Hours: stale when the newest time is more than that many hours old. The allowances
# are the usual lag plus about one missed run: the daily job writes day D on D+1 (often hours late); CYGNSS comes
# about 4-6 days late; Sentinel-6, SMAP and Sentinel-1 about 2; the graded events need the PC's daily task after the
# daily job; ships and the scintillation nowcast are read every hour. EASA dates its table weekly and puts it out 2 to 6
# days later (daily copies since 26 Oct 2026), so 13 days at most in a normal week; it also skips weeks (up to 29 days
# between tables), and then the row is late because of EASA. tools/layer_ages.py holds the rows of the other measurements.
LAYERS = [
    ("aircraft", "Aircraft (ADS-B)", "aircraft_day", "days", 2),
    ("spoofing", "Spoofing", "spoofing_day", "days", 2),
    ("events", "Graded events", "events_last_day", "days", 3),
    ("outside_check", "Outside check against GPSJam", "outside_check_day", "days", 3),
    ("cygnss", "CYGNSS raised radio noise", "cygnss_day", "days", 8),
    ("s6", "Sentinel-6 GPS interference from orbit", "s6_day", "days", 4),
    ("smap", "SMAP L-band radars from orbit", "smap_day", "days", 4),
    ("s1", "Sentinel-1 C-band radar activity", "release:s1", "days", 4),
    ("nisar", "NISAR radar interference sites", "release:nisar", "days", 4),
    ("limb_s4", "COSMIC-2 limb S4", "limb_s4_day", "days", 3),
    ("roti", "ROTI at ground stations", "roti_day", "days", 3),
    ("easa", "EASA's list of affected airspace", "easa_table", "days", 14),
    ("ships", "Ships at sea (AIS)", "ships_built", "hours", 6),
    ("scintillation", "ESA scintillation nowcast", "scintillation_valid", "hours", 12),
    *layer_ages.ROWS,
]
# Said beside a late row whose source was read at this very update: the source is behind, not this site.
LATE_NOTES = {"easa": "EASA's page was read at this update and has no newer list"}


def _newest_release_day(release, layer):
    days = [os.path.basename(p)[:10] for p in glob.glob(os.path.join(release or "", f"????-??-??.{layer}.json"))]
    return max(days) if days else None


def _when(v):
    """A freshness value as an aware datetime: 'YYYY-MM-DD', 'YYYY-MM-DDTHH:MM(:SS)Z' or 'YYYY-MM-DD HH:MMZ'."""
    if not v:
        return None
    v = str(v).strip().replace(" ", "T").rstrip("Z")
    try:
        d = datetime.fromisoformat(v)
    except ValueError:
        return None
    return d.replace(tzinfo=timezone.utc) if d.tzinfo is None else d


def layer_freshness(fresh, release, now):
    """One row per layer: newest day or time, the allowed age, its age now and its state ('ok', 'stale', or 'missing'
    when the layer has nothing). Rows that are not ok are named in "problems" by the caller."""
    rows = []
    for key, name, src, unit, allowed in LAYERS:
        newest = _newest_release_day(release, src[8:]) if src.startswith("release:") else (fresh or {}).get(src)
        t = _when(newest)
        if t is None:
            rows.append({"key": key, "name": name, "newest": None, "unit": unit, "allowed": allowed, "age": None,
                         "state": "missing"})
            continue
        age = (now.date() - t.date()).days if unit == "days" else int((now - t).total_seconds() // 3600)
        rows.append({"key": key, "name": name, "newest": newest, "unit": unit, "allowed": allowed, "age": age,
                     "state": "stale" if age > allowed else "ok"})
        if age > allowed and key in LATE_NOTES:
            rows[-1]["note"] = LATE_NOTES[key]
    return rows


def build(release, site, now=None, skipped=None):
    now = now or datetime.now(timezone.utc)
    places = Places(site)
    days = load(os.path.join(site, "data", "gnss", "days.json"), [])
    trend = load(os.path.join(site, "data", "trend.json"))
    board = {"built_utc": now.strftime("%Y-%m-%dT%H:%MZ"), "licence": "ODbL 1.0 for everything derived from adsb.lol; "
             "other sources as credited in each section", "problems": []}

    def section(key, fn, *args):
        try:
            board[key] = fn(*args)
        except Exception as e:          # one failing source must not stop the board or the deploy
            board["problems"].append(f"{key}: {type(e).__name__}: {str(e)[:160]}")

    # Deploy builders that failed: their pages keep no data from this build, so name each one and mark it stale.
    board["stale"] = list(skipped or [])
    for s in board["stale"]:
        board["problems"].append(f"{s['key']}: {s['name']} not built at this deploy")

    if trend:
        section("hotspots", hotspots, trend)
        if board.get("hotspots") and not any(s.get("key") in ("agreement", "agreement-areas") for s in board["stale"]):
            try:
                outside_areas(site, board["hotspots"]["areas"])
            except Exception as e:  # noqa: BLE001 - the areas stand without the comparison
                board["problems"].append(f"watched areas against GPSJam: {type(e).__name__}: {str(e)[:160]}")
    if days:
        section("changes", changes, site, days, places)
        sd = (board.get("changes") or {}).get("short_day")
        if sd:
            board["problems"].append(f"short day: {sd['day']} has {sd['pct_of_usual']}% of its usual aircraft-cells, so its counts are "
                                     "likely to read low")
        section("standing", standing_section, release, site, days, places)
        section("top_events", top_events, site, days[-1]["day"], places)
        section("coverage", coverage, site, days[-1]["day"], places, days)
        cls = {}
        try:                            # each new, first-seen, below, ended and unclear region carries its coverage class on the newest day
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import feeder_coverage as C
            m = load(os.path.join(site, "data", "gnss", f"{days[-1]['day']}.json")) or {}
            cls = C.class_of(m.get("coverage") or C.site_block(m)) if m.get("cells") else {}
        except Exception as e:  # noqa: BLE001
            board["problems"].append(f"coverage classes: {type(e).__name__}: {str(e)[:160]}")
        for key in ("new", "first_seen", "below", "ended", "unclear"):
            for r in ((board.get("changes") or {}).get(key) or []) if cls else []:
                r["coverage"] = cls.get(r["region"], "not_covered")
        for r in ((board.get("standing") or {}).get("rows") or []) if cls else []:
            r["coverage"] = cls.get(r["region"], "not_covered")
    section("declared", declared, release, site, now)
    section("easa", easa_firs)
    if trend:
        section("loss", position_loss, release, trend)
    section("scintillation", scintillation)
    # spoof_site.py's history from this deploy (site/data/spoof is not in git, so the file exists only when it ran);
    # not when that builder failed
    made = None if any(s.get("key") == "spoofing" for s in board["stale"]) else \
        load(os.path.join(site, "data", "spoof", "history.json"))
    made = made if isinstance(made, dict) and all(k in made for k in ("new", "targets", "regions")) else None
    section("spoofing", spoofing, release, places, made)
    section("standing_spoofing", standing_spoofing_section, release, site, places)
    section("cygnss", cygnss, release, places)
    section("sentinel6", sentinel6, release, places)
    section("smap", smap, release, places)
    section("swx", swx_card, release, places)
    em = load(os.path.join(site, "data", "events-monthly.json"))

    def events_card():
        m = em["months"][-1]
        return {"month": m["month"], "days": m["days"], "effect_support": m["effect_support"],
                "effect_verdict": m["effect_verdict"], "version": em.get("version"), "last_day": em.get("last_day")}
    if em and em.get("months"):
        section("events", events_card)
    if not any(s.get("key") == "agreement" for s in board["stale"]):
        section("outside_check", outside_check, site)
    if board.get("outside_check") is None:
        board.pop("outside_check", None)
    sea = load(os.path.join(site, "data", "sea", "sea.json"))
    board["freshness"] = {
        "aircraft_day": days[-1]["day"] if days else None,
        "events_last_day": em.get("last_day") if em else None,
        "ships_built": ((sea or {}).get("latest") or {}).get("start"),
        "scintillation_valid": (board.get("scintillation") or {}).get("valid_utc"),
        "easa_table": ((board.get("easa") or {}).get("tables") or [{}])[0].get("date"),
        "spoofing_day": (board.get("spoofing") or {}).get("day"),
        "cygnss_day": (board.get("cygnss") or {}).get("day"),
        "s6_day": (board.get("sentinel6") or {}).get("day"),
        "smap_day": (board.get("smap") or {}).get("day"),
        "limb_s4_day": ((board.get("swx") or {}).get("limb") or {}).get("day"),
        "roti_day": ((board.get("swx") or {}).get("roti") or {}).get("day"),
        "outside_check_day": (board.get("outside_check") or {}).get("last_day"),
        "board_built": board["built_utc"],
    }
    try:
        board["freshness"].update(layer_ages.values(release, site))
    except Exception as e:  # noqa: BLE001
        board["problems"].append(f"layer ages: {type(e).__name__}: {str(e)[:160]}")
    section("freshness_layers", layer_freshness, board["freshness"], release, now)
    try:
        board["freshness_layers"] += layer_ages.watch_rows(release, now, _when)
    except Exception as e:  # noqa: BLE001
        board["problems"].append(f"notice sources: {type(e).__name__}: {str(e)[:160]}")
    for r in board.get("freshness_layers") or []:
        if r["state"] != "ok":
            board["problems"].append(f"late: {r['name']}, newest {r['newest'] or 'none'} (allowed {r['allowed']} {r['unit']})"
                                     + (f"; {r['note']}" if r.get("note") else ""))
    board["summary"] = summary_line(board)
    board["brief"] = brief(board)
    return board


def main():
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__)
    release = sys.argv[1]
    site = sys.argv[2] if len(sys.argv) == 3 else os.path.join(ROOT, "site")
    b = build(release, site, skipped=skipped_builders(os.environ.get("BUILDER_PROBLEMS")))
    out = os.path.join(site, "data", "board.json")
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(b, f, separators=(",", ":"), ensure_ascii=False)
    print(f"board: {os.path.getsize(out) // 1024} KB; sections {[k for k in b if k not in ('problems',)]}; "
          f"problems {b['problems'] or 'none'}")
    try:                                 # the contract v2 feed for COP is built from the same board; never fatal
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import feed_v2
        path, n = feed_v2.write(site, b)
        print(f"feed_v2: {n} items -> {path}")
    except Exception as e:
        print(f"::warning::contract v2 feed skipped: {type(e).__name__}: {str(e)[:200]}")


if __name__ == "__main__":
    main()
