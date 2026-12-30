#!/usr/bin/env python3
"""Add the daily map and event files to the site's data and rebuild the day index. Standard library only, except
the coverage block of each map day file (h3, pyarrow: skipped without them).

The 20 validated days are committed in site/data/gnss/ and site/data/events/. Days made by the daily workflow are
stored as assets on this repo's pnt-data-YYYY-MM releases. The deploy job downloads them and runs

  python3 tools/site_days.py DIR [SITE]   # DIR/<day>.map.json -> SITE/data/gnss/<day>.json (with a coverage block),
                                          # rebuild days.json;
                                          # DIR/<day>.{anomalies,bursts,sbas}.json -> SITE/data/events/<day>.json;
                                          # DIR/<day>.hotspots.json (every day) -> SITE/data/trend.json;
                                          # DIR/faa_gps_tests.json -> announced tests in every events file
                                          # then SITE/feed.xml: Atom feed of the latest 30 days' summaries

A committed file wins over a downloaded one for the same day. The index keeps the committed days' notes and
marks every other day "daily": made automatically, not reviewed by a person.
"""
import json
import time
import math
import os
import re
import shutil
import sys
from datetime import date, timedelta
from xml.sax.saxutils import escape

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GNSS = os.path.join(ROOT, "site", "data", "gnss")
EVENTS = os.path.join(ROOT, "site", "data", "events")
MAP_FILE = re.compile(r"^(\d{4}-\d{2}-\d{2})\.map\.json$")
HOT_FILE = re.compile(r"^(\d{4}-\d{2}-\d{2})\.hotspots\.json$")
MEASURE = {"gross": "jam", "capable_10m": "acc"}
MAP_MIN_AIRCRAFT = 3       # aircraft in a cell before the map shows it or an area's share counts it
AREA_MIN_SAMPLE = 50       # aircraft-hexes in an area before its share is given (as pnt_analysis.ANOM_MIN_AIRCRAFT)
AREA_MEASURE = "share of aircraft-hexes worse than 93 m, live, over cells with 3 or more aircraft"
FEED = os.path.join(ROOT, "site", "feed.xml")
PLACES = os.path.join(ROOT, "site", "data", "places.json")
SUN_ALERTS = os.path.join(ROOT, "site", "data", "sun", "alerts.json")   # written at deploy by tools/sun_alerts.py
SITE_URL = "https://noisefloor.theintelligence.company"
TIER = {"major": "Major", "notable": "Notable", "minor": "Minor"}


def stats(obj):
    """Per-day counts for the map's day index and timeline strip:
    hexes      hexes with 5 or more aircraft
    jam_hexes  of those, GPSJam-style share of live bad aircraft >= 10% (the map's top two jamming-scale classes)
    acc_hexes  hexes with 5 or more 10 m-capable aircraft and >= 50% of them below 10 m (top two accuracy classes)"""
    cols = obj["cols"]
    ia, ib, ic, icb = (cols.index(k) for k in ("aircraft", "bad_live", "capable", "capable_bad10"))
    n5 = [c for c in obj["cells"] if c[ia] >= 5]
    return {"hexes": len(n5), "jam_hexes": sum(1 for c in n5 if 100 * max(c[ib] - 1, 0) / c[ia] >= 10),
            "acc_hexes": sum(1 for c in obj["cells"] if c[ic] >= 5 and 100 * max(c[icb] - 1, 0) / c[ic] >= 50)}


def sbas_runs(sbas):
    """Flagged SBAS hours as runs: [{area, start, end, state}] (consecutive hours with the same state)."""
    runs = []
    for area, v in (sbas.get("areas") or {}).items():
        for h in v.get("hours") or []:
            if not h or h["state"].startswith("ok"):
                continue
            last = runs[-1] if runs else None
            if last and last["area"] == area and last["state"] == h["state"] and last["end"] == h["hour"] - 1:
                last["end"] = h["hour"]
            else:
                runs.append({"area": area, "start": h["hour"], "end": h["hour"], "state": h["state"]})
    return runs


def peak_count(anomalies, e):
    """Aircraft heard in the area and hour that set an event's peak share (the count that share is of), or None.
    An aircraft that crossed two of the area's map cells in the hour counts twice, as it does in the share."""
    cells = set(e.get("cells") or [])
    return max((f["n"] for f in anomalies.get("anomalies") or []
                if f.get("measure") == e["measure"] and f.get("region") in cells and f.get("n") is not None
                and e["start_hour"] <= f["hour"] <= e["end_hour"] and f.get("share") == e["peak_share"]), default=None)


def events(day, anomalies, bursts, sbas):
    """The map page's event file for a day, from pnt_analysis outputs: anomaly events (ranked as the analysis ranks
    them), burst events and SBAS flags. Aggregates and H3 res-2 region ids only."""
    out = {"day": day, "licence": "ODbL 1.0; derived from adsb.lol",
           "baseline_days": len(anomalies.get("baseline_days") or []), "anomaly_note": anomalies.get("error", ""),
           "burst_basis": (bursts.get("events") or [{}])[0].get("basis", ""), "anomalies": [], "bursts": [],
           "sbas": sbas_runs(sbas)}
    for e in anomalies.get("events") or []:
        n = peak_count(anomalies, e)
        out["anomalies"].append({"m": MEASURE[e["measure"]], "tier": e["tier"], "h0": e["start_hour"], "h1": e["end_hour"],
                                 "regions": e["regions"], "rh": e["region_hours"], "peak": e["peak_share"],
                                 "excess": e["peak_excess"], "lat": e["lat"], "lon": e["lon"], "cells": e.get("cells", []),
                                 "hs": e.get("heavy_share"), **({"n": n} if n else {}),
                                 **({"near_mark": True} if e.get("near_mark") else {})})
    for e in bursts.get("events") or []:
        out["bursts"].append({"t0": e["start"], "t1": e["end"], "peak": e["peak_aircraft"], "regions": e["regions"],
                              "lat": e["lat"], "lon": e["lon"], "cells": e.get("cells", []), "hs": e.get("heavy_share")})
    return out


def write_events(day, folder, out_dir):
    """Write out_dir/<day>.json from folder/<day>.{anomalies,bursts,sbas}.json; False if any is missing."""
    src = {k: os.path.join(folder, f"{day}.{k}.json") for k in ("anomalies", "bursts", "sbas")}
    if not all(os.path.exists(p) for p in src.values()):
        return False
    loaded = {}
    for k, p in src.items():
        with open(p, encoding="utf-8") as f:
            loaded[k] = json.load(f)
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, f"{day}.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(events(day, loaded["anomalies"], loaded["bursts"], loaded["sbas"]), f, separators=(",", ":"), ensure_ascii=False)
    return True


def copy_day(src, day, store=None):
    """SRC/<day>.map.json -> GNSS/<day>.json, with a `coverage` block (tools/feeder_coverage.py site_block: the coverage
    class of each region with aircraft and the calibration flags, from the day's sbas.json and loss_daily.parquet when
    the release has them). Blocks are kept in STORE (tools/build_cache.py), keyed by the code and the input bytes.
    Without h3 or on any error the file is copied as it is."""
    path, out = os.path.join(src, f"{day}.map.json"), os.path.join(GNSS, f"{day}.json")
    try:
        here = os.path.dirname(os.path.abspath(__file__))
        sys.path.insert(0, here)
        import build_cache
        with open(path, "rb") as f:
            raw = f.read().rstrip()
        sb, lp = os.path.join(src, f"{day}.sbas.json"), os.path.join(src, f"{day}.loss_daily.parquet")
        extra = [open(p, "rb").read() if os.path.exists(p) else b"" for p in (sb, lp)]
        k = build_cache.key(build_cache.code_hash(os.path.join(here, "feeder_coverage.py")), raw, *extra)
        block = store.get(k, ".json") if store else None
        if block is None:
            import feeder_coverage as C
            obj = json.loads(raw)
            loss = C.loss_regions(lp) if extra[1] else None
            block = json.dumps(C.site_block(obj, loss=loss, sbas=json.loads(extra[0]) if extra[0] else None),
                               separators=(",", ":"), ensure_ascii=False).encode("utf-8")
            if store:
                store.put(k, block, ".json")
        if not raw.endswith(b"}") or b'"coverage":' in raw:
            raise ValueError("unexpected map file shape")
        with open(out, "wb") as f:
            f.write(raw[:-1] + b',"coverage":' + block + b"}\n")
    except Exception as e:  # noqa: BLE001
        print(f"{day}: coverage block skipped ({type(e).__name__}: {str(e)[:120]})")
        shutil.copyfile(path, out)


def area_shares(day_map, boxes, inside=None):
    """{area: {"share", "aircraft_hexes", "bad_live"}}, with "unknown" (aircraft heard in the same cells whose accuracy is not
    known) when the file has it, from a day's map file, whose cells had MAP_MIN_AIRCRAFT or more aircraft: the rule of the map and of the area files (tools/area_series.py). `inside` ({cell: its areas}) saves
    work over many days with the same boxes."""
    import h3
    inside = {} if inside is None else inside
    i_h, i_a, i_b = (day_map["cols"].index(k) for k in ("h3", "aircraft", "bad_live"))
    i_u = day_map["cols"].index("unknown") if "unknown" in day_map["cols"] else None
    tot = {name: [0, 0, 0] for name in boxes}
    for c in day_map["cells"]:
        names = inside.get(c[i_h])
        if names is None:
            lat, lon = h3.cell_to_latlng(c[i_h])
            names = inside[c[i_h]] = [n for n, b in boxes.items() if b[0] <= lat <= b[1] and b[2] <= lon <= b[3]]
        for name in names:
            tot[name][0] += c[i_a]
            tot[name][1] += c[i_b]
            if i_u is not None:
                tot[name][2] += c[i_u]
    return {name: {"share": round(100 * bad / ac, 1) if ac >= AREA_MIN_SAMPLE else None, "aircraft_hexes": ac, "bad_live": bad,
                   **({} if i_u is None else {"unknown": unk})}
            for name, (ac, bad, unk) in tot.items()}


def one_rule(found, maps, cache=None):
    """Work every day's shares out again from its map file, so that the whole series follows one rule. A release
    file without min_aircraft counts cells that only one or two aircraft crossed as well, and is left as it was published. A
    day with neither a map file nor min_aircraft keeps no share. Finished days are kept in the deploy's build cache."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import build_cache
    store = build_cache.Store(cache, "area_shares")
    code = build_cache.code_hash(os.path.abspath(__file__))
    inside = {}                                            # per set of boxes: {cell: its areas}
    for day, regions in found.items():
        p = os.path.join(maps, f"{day}.json")
        boxes = {name: r["box"] for name, r in regions.items() if r.get("box")}
        if os.path.exists(p):
            with open(p, "rb") as f:
                raw = f.read()
            b = json.dumps(boxes, sort_keys=True)
            k = build_cache.key(code, raw, b.encode("utf-8"))
            kept = store.get(k, ".json")
            shares = json.loads(kept) if kept else area_shares(json.loads(raw), boxes, inside.setdefault(b, {}))
            if not kept:
                store.put(k, json.dumps(shares, ensure_ascii=False).encode("utf-8"), ".json")
            for name, s in shares.items():
                regions[name].update(s)
        else:
            for r in regions.values():
                if r.get("min_aircraft") != MAP_MIN_AIRCRAFT:
                    r.update(share=None, aircraft_hexes=None)
    store.prune()


def write_trend(days, folder, path, maps=None, cache=None):
    """The Trends page's daily series for the named areas from folder/<day>.hotspots.json, with the shares worked out from
    the day maps in `maps` when it is given (one_rule). Returns the number of days found."""
    found = {}
    for day in days:
        p = os.path.join(folder, f"{day}.hotspots.json")
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                found[day] = json.load(f)["regions"]
    if not found:
        return 0
    if maps:
        one_rule(found, maps, cache)
    first, last = date.fromisoformat(min(found)), date.fromisoformat(max(found))
    order = [(first + timedelta(days=k)).isoformat() for k in range((last - first).days + 1)]   # missing days are gaps
    names = list(found[max(found)])                       # the newest day's areas, in its order
    regions = {}
    for name in names:
        r = [(found.get(d) or {}).get(name) or {} for d in order]
        regions[name] = {"box": next((x["box"] for x in r if x.get("box")), None),
                         "share": [x.get("share") for x in r], "aircraft_hexes": [x.get("aircraft_hexes") for x in r]}
        if any(x.get("unknown") is not None for x in r):   # heard in the same cells, accuracy not known: not in the share
            regions[name]["unknown"] = [x.get("unknown") for x in r]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"licence": "ODbL 1.0; derived from adsb.lol", "measure": AREA_MEASURE, "min_aircraft": MAP_MIN_AIRCRAFT,
                   "days": order, "regions": regions}, f, separators=(",", ":"), ensure_ascii=False)
    return len(found)


def km(a, b):
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(b[1] - a[1]) / 2) ** 2
    return 12742 * math.asin(min(1.0, math.sqrt(h)))


def reach_nm(test):
    """Widest radius in an advisory (the FL400 one): aircraft at cruise are affected farthest out."""
    return max(test.get("radii_nm", {}).values() or [0])


def tests_on(tests, day):
    """Announced tests with a window overlapping the UTC day, trimmed to that day's windows."""
    d0, d1, out = f"{day}T00:00Z", f"{day}T23:59Z", []
    for t in tests:
        w = [x for x in t["windows"] if x[0] <= d1 and x[1] >= d0]
        if w:
            out.append({"id": t["id"], "place": t.get("place", ""), "centre": t["centre"], "radii_nm": t.get("radii_nm", {}),
                        "windows": w, "url": t.get("notice_url", "")})
    return out


def annotate(ev, tests):
    """Add the day's announced tests to an events file, and tag each anomaly or burst that overlaps one in time and
    lies within its widest radius. A tag means "consistent with an announced test", not proof."""
    day = ev["day"]
    ev["tests"] = tests_on(tests, day)
    for e in ev.get("anomalies", []) + ev.get("bursts", []):
        if "t0" in e:
            s, f = f"{day}T{e['t0'][:5]}Z", f"{day}T{e['t1'][:5]}Z"
        else:
            s, f = f"{day}T{e['h0']:02d}:00Z", f"{day}T{e['h1']:02d}:59Z"
        e.pop("test", None)
        for t in ev["tests"]:
            if any(w[0] <= f and w[1] >= s for w in t["windows"]) and km((e["lat"], e["lon"]), t["centre"]) <= reach_nm(t) * 1.852:
                e["test"] = t["id"]
                break
    return ev


def annotate_all(events_dir, tests_path):
    """Annotate every events file (committed and daily) with the announced tests. Returns (files, tagged events)."""
    if not os.path.exists(tests_path) or not os.path.isdir(events_dir):
        return 0, 0
    with open(tests_path, encoding="utf-8") as f:
        tests = list(json.load(f).get("tests", {}).values())
    files = tagged = 0
    for name in sorted(os.listdir(events_dir)):
        if not name.endswith(".json"):
            continue
        p = os.path.join(events_dir, name)
        with open(p, encoding="utf-8") as f:
            ev = annotate(json.load(f), tests)
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            json.dump(ev, f, separators=(",", ":"), ensure_ascii=False)
        files += 1
        tagged += sum(1 for e in ev.get("anomalies", []) + ev.get("bursts", []) if e.get("test"))
    return files, tagged


NAME_BUDGET_S = 240     # seconds of new naming per deploy (the job's limit is 15 minutes; a cold cache needs ~13)


def name_all(events_dir, places, cache_path=None, budget_s=NAME_BUDGET_S):
    """Write each event's words ("where", the board's rule) into every events file, so the map's tables say what the
    Today page and the feeds say (18 Nov 2026; map.js falls back to its own nearest-place name). Names are
    kept in cache_path (the deploy's cached release-file folder) under area_names.fingerprint, so a deploy names only
    new events (about 13 ms an event, 400 days). New naming stops after budget_s seconds, newest days first; the
    rest keep map.js's own name until a later deploy reaches them. Returns the number of events named."""
    if not os.path.isdir(events_dir):
        return 0
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import area_names
    fp, cache = area_names.fingerprint(places), {}
    if cache_path and os.path.exists(cache_path):
        try:
            with open(cache_path, encoding="utf-8") as f:
                c = json.load(f)
            cache = c.get("names", {}) if c.get("fingerprint") == fp else {}
        except (OSError, ValueError):
            cache = {}
    n, t0, before = 0, time.time(), len(cache)
    for name in sorted(os.listdir(events_dir), reverse=True):
        if not name.endswith(".json"):
            continue
        p = os.path.join(events_dir, name)
        with open(p, encoding="utf-8") as f:
            ev = json.load(f)
        for e in ev.get("anomalies", []) + ev.get("bursts", []):
            if "lat" in e and "lon" in e:
                k = f"{e['lat']},{e['lon']},{'|'.join(e.get('cells') or [])}"
                if k not in cache and time.time() - t0 < budget_s:
                    cache[k] = where(places, e["lat"], e["lon"], e.get("cells") or [])
                if k in cache:
                    e["where"] = cache[k]
                    n += 1
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            json.dump(ev, f, separators=(",", ":"), ensure_ascii=False)
    if cache_path and (len(cache) != before or not os.path.exists(cache_path)):
        with open(cache_path, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"fingerprint": fp, "names": cache}, f, separators=(",", ":"), ensure_ascii=False)
        if os.environ.get("GITHUB_OUTPUT"):          # new names: the deploy saves the release-file cache
            with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
                f.write("changed=true\n")
    return n


def load_places(path=None):
    """Listed places of rank 5 or better from places.json ([] when missing)."""
    path = path or PLACES
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return [p for p in json.load(f).get("places", []) if p[3] <= 5]


def ll2(lat, lon):
    return f"{abs(lat):.1f}°{'N' if lat >= 0 else 'S'} {abs(lon):.1f}°{'E' if lon >= 0 else 'W'}"


def nearest(places, lat, lon, cells=()):
    """The board's naming rule (tools/area_names.py): a listed place within 150 km in the same country, else the
    country the event lies in."""
    return _area(places, lat, lon, cells)[0]


def where(places, lat, lon, cells=()):
    """The board's words for an event (area_names.where): 'near Zagreb', 'in Georgia, 220 km W of Tbilisi', 'in the
    Baltic Sea, 260 km S of Stockholm', 'across 25 countries, centred near Zagreb'; None when unnamed. The feed's
    titles use the same words (feed_v2.where)."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import area_names
    return area_names.where(places, lat, lon, cells, event=True)


def _area(places, lat, lon, cells):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import area_names
    return area_names.area(places, lat, lon, cells)


MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _dayname(day):
    """'2026-10-26' -> '26 Oct 2026' (the site's date style)."""
    return f"{int(day[8:10])} {MONTHS[int(day[5:7]) - 1]} {day[:4]}"


def day_summary(d, prior, ev, places):
    """(title, html) for one day: cells with severe GPS error against the 30 days before, the top severe-error events
    with the nearest named place, burst and announced-test counts. Mirrors the home page's "on the map today"."""
    med = sorted(prior)[len(prior) // 2] if prior else None
    top = [e for e in (ev or {}).get("anomalies", []) if e.get("m") == "jam" and e.get("tier") != "minor"][:5]
    n_major = sum(1 for e in (ev or {}).get("anomalies", []) if e.get("m") == "jam" and e.get("tier") == "major")
    title = (f"{_dayname(d['day'])}: {d['jam_hexes']:,} cells with severe GPS error" + (f" (30-day median {med:,})" if med is not None else "")
             + (f", {n_major} major event{'s' if n_major != 1 else ''}" if n_major else ""))
    link = f"{SITE_URL}/map#day={d['day']}&m=jam"
    parts = [f"<p>{d['jam_hexes']:,} cells with severe GPS error" + (f" (30-day median {med:,})" if med is not None else "")
             + f", out of {d['hexes']:,} with 5 or more aircraft." + (f" Note: {escape(d['note'])}." if d.get("note") else "") + "</p>"]
    if ev is None:
        parts.append("<p>No event file for this day.</p>")
    else:
        items = []
        for e in top:
            near = where(places, e["lat"], e["lon"], e.get("cells") or [])
            url = f"{SITE_URL}/map#day={d['day']}&m=jam&v={e['lat']:.2f},{e['lon']:.2f},6"
            hs = e.get("hs")
            items.append(f'<li><a href="{escape(url)}">{TIER.get(e["tier"], e["tier"])}: {e["peak"]:.0f}% of aircraft degraded '
                         + (escape(near) if near else f"around {ll2(e['lat'], e['lon'])}") + "</a>, "
                         f'{e["h0"]:02d}:00–{e["h1"]:02d}:59 UTC, {e["excess"]:.0f} points above usual'
                         + (", close to the major mark" if e.get("near_mark") else "")
                         + (f"; {hs * 100:.0f}% of the degraded aircraft were A350s or A380s" if hs is not None and hs >= 0.5 else "")
                         + (f"; fits announced test {escape(e['test'])}" if e.get("test") else "") + ".</li>")
        if items:
            parts.append("<ul>" + "".join(items) + "</ul>")
        else:
            parts.append("<p>No major or notable anomaly events on the severe-error measure.</p>")
        extra = []
        if ev.get("bursts"):
            extra.append(f"{len(ev['bursts'])} minute-level bursts.")
        if ev.get("tests"):
            extra.append(f"{len(ev['tests'])} announced US GPS tests.")
        if extra:
            parts.append("<p>" + " ".join(extra) + "</p>")
    how = "From the automatic daily run, not reviewed by a person." if d.get("daily") else "One of the validated days, checked by hand."
    parts.append(f'<p><a href="{escape(link)}">Open the map for {_dayname(d["day"])}</a>. {how} Derived from adsb.lol data (ODbL 1.0).</p>')
    return title, "".join(parts)


def write_feed(index, events_dir, path=None, places_path=None, n=30, alerts_path=None):
    """Atom feed of the latest n days, plus the sun-outage and radio-burst alerts in alerts_path (tools/sun_alerts.py).
    Each day entry's updated time is the end of its UTC day and each alert's is its own time, so a redeploy doesn't
    re-announce old entries. Returns the number of entries."""
    path, places_path, alerts_path = path or FEED, places_path or PLACES, alerts_path or SUN_ALERTS
    places = load_places(places_path)
    days = sorted(index, key=lambda d: d["day"])
    entries = []
    for i in range(len(days) - 1, max(-1, len(days) - 1 - n), -1):
        d = days[i]
        prior = [x["jam_hexes"] for x in days[max(0, i - 30):i]]
        ev_path = os.path.join(events_dir, f"{d['day']}.json")
        ev = None
        if os.path.exists(ev_path):
            with open(ev_path, encoding="utf-8") as f:
                ev = json.load(f)
        title, html = day_summary(d, prior, ev, places)
        updated = f"{d['day']}T23:59:59Z"
        entries.append((updated, f"<entry><id>tag:noisefloor.theintelligence.company,2026:gnss-day-{d['day']}</id>"
                       f"<title>{escape(title)}</title><updated>{updated}</updated>"
                       f'<link rel="alternate" type="text/html" href="{escape(SITE_URL + "/map#day=" + d["day"] + "&m=jam")}"/>'
                       f'<content type="html">{escape(html)}</content></entry>'))
    if os.path.exists(alerts_path):
        with open(alerts_path, encoding="utf-8") as f:
            alerts = json.load(f).get("alerts", [])
        titles = {"burst-in-window": "Sun-outage alert: radio burst during predicted outages",
                  "bright-sun": "Sun-outage alert: bright sun during predicted outages",
                  "l-burst": "Radio burst at GNSS frequencies", "report": "Reported satellite outage, checked against sun outages",
                  "aircraft": "Radio burst seen in aircraft GNSS"}
        for a in alerts:
            html = (f"<p>{escape(a.get('text', ''))}</p><p>Predicted from geometry for the public watch list; observed by NOAA SWPC "
                    f'(US public domain). Thresholds are provisional. <a href="{SITE_URL}/sun">How sun outages work</a></p>')
            link = a.get("link") or SITE_URL + "/"
            entries.append((a["t"], f"<entry><id>tag:noisefloor.theintelligence.company,2026:{escape(a['id'])}</id>"
                                    f"<title>{escape(titles.get(a.get('kind'), 'Alert'))}</title><updated>{escape(a['t'])}</updated>"
                                    f'<link rel="alternate" type="text/html" href="{escape(link)}"/>'
                                    f'<content type="html">{escape(html)}</content></entry>'))
    entries.sort(key=lambda e: e[0], reverse=True)
    feed_updated = entries[0][0] if entries else "2026-01-01T00:00:00Z"
    xml = ('<?xml version="1.0" encoding="utf-8"?>\n<feed xmlns="http://www.w3.org/2005/Atom">'
           "<id>tag:noisefloor.theintelligence.company,2026:gnss-daily</id>"
           "<title>Noisefloor: daily GNSS summary and alerts</title>"
           "<subtitle>GNSS degradation seen by aircraft worldwide, one entry per UTC day from the automatic daily run, plus "
           "sun-outage and radio-burst alerts.</subtitle>"
           f'<link rel="self" type="application/atom+xml" href="{SITE_URL}/feed.xml"/>'
           f'<link rel="alternate" type="text/html" href="{SITE_URL}/map"/>'
           f"<updated>{feed_updated}</updated><author><name>Noisefloor</name><uri>{SITE_URL}</uri></author>"
           "<rights>Daily entries derived from adsb.lol data, ODbL 1.0</rights>" + "".join(e[1] for e in entries) + "</feed>\n")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(xml)
    return len(entries)


def entry(day, note="", daily=False):
    path = os.path.join(GNSS, f"{day}.json")
    with open(path, encoding="utf-8") as f:
        obj = json.load(f)
    if obj.get("day") != day:
        sys.exit(f"{path}: holds day {obj.get('day')!r}")
    e = {"day": day, "note": note, **stats(obj), "kb": round(os.path.getsize(path) / 1024)}
    if daily:
        e["daily"] = True
    return e


def main():
    global GNSS, EVENTS, FEED, PLACES
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__)
    src = sys.argv[1]
    if len(sys.argv) == 3:
        GNSS, EVENTS = os.path.join(sys.argv[2], "data", "gnss"), os.path.join(sys.argv[2], "data", "events")
        FEED, PLACES = os.path.join(sys.argv[2], "feed.xml"), os.path.join(sys.argv[2], "data", "places.json")
    index_path = os.path.join(GNSS, "days.json")
    with open(index_path, encoding="utf-8") as f:
        committed = {d["day"]: d for d in json.load(f)}
    added = []
    store = None
    if os.path.isdir(os.path.join(src, "build-cache")):     # the deploy's kept builder results (tools/build_cache.py)
        try:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import build_cache
            store = build_cache.Store(os.path.join(src, "build-cache"), "coverage_block")
        except Exception:  # noqa: BLE001
            store = None
    for name in sorted(os.listdir(src)) if os.path.isdir(src) else []:
        m = MAP_FILE.match(name)
        if not m or m.group(1) in committed:
            continue
        copy_day(src, m.group(1), store)
        added.append(m.group(1))
    if store:
        store.prune()
        print(f"coverage blocks: {store.hits} kept, {store.misses} built")
    with_events = [d for d in added if write_events(d, src, EVENTS)]
    hot_days = sorted(m.group(1) for m in map(HOT_FILE.match, os.listdir(src) if os.path.isdir(src) else []) if m)
    trend = write_trend(hot_days, src, os.path.join(os.path.dirname(GNSS), "trend.json"), maps=GNSS,   # every day, validated too
                        cache=os.path.join(src, "build-cache") if os.path.isdir(os.path.join(src, "build-cache")) else None)
    n_files, n_tagged = annotate_all(EVENTS, os.path.join(src, "faa_gps_tests.json"))
    t0 = time.time()
    n_named = name_all(EVENTS, load_places(), os.path.join(src, "area-names-cache.json") if os.path.isdir(src) else None)
    print(f"events named: {n_named} in {time.time() - t0:.0f} s")
    index = list(committed.values()) + [entry(d, daily=True) for d in added]
    index.sort(key=lambda d: d["day"])
    with open(index_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(index, f, separators=(",", ":"), ensure_ascii=False)
    n_feed = write_feed(index, EVENTS)
    print(f"feed.xml: {n_feed} entries")
    print(f"days.json: {len(committed)} committed + {len(added)} daily"
          + (f" ({added[0]} to {added[-1]}); event files for {len(with_events)}; trend days {trend}" if added else "")
          + (f"; announced tests on {n_files} event files, {n_tagged} events tagged" if n_files else ""))


if __name__ == "__main__":
    main()
