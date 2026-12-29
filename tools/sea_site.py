#!/usr/bin/env python3
"""sea_site.py: the Sea page's data, site/data/sea/sea.json, from the day files on the sea-data-YYYY-MM releases.

    python3 tools/sea_site.py RELEASE_DIR SITE      # deploy-site.yml, after tools/fetch_release_files.py

Reads RELEASE_DIR/<day>.sea.json (tools/sea_job.py) for the newest DAYS days and writes one file with:
  latest     the newest capture window: when, ships heard, ships affected, each feed's status
  by_hour    per UTC hour: capture windows, ships heard, ships with false positions, ships that lost position
  by_day     the same per UTC day
  areas      where affected ships were (their last trusted position), named with tools/area_names.py
  shown_to   where their receivers put them, rounded to 0.1 degree, named the same way
  instances  every spoofing instance in the period: times, where the ship was and where it was shown, how far apart,
             top reported speed, which feeds heard it. No vessel identities: those are in Wake.
  cells      H3 res-3 cells: ships heard and ships affected, summed over the windows (the map's coverage layer)
  by_area_day  per named sea (Natural Earth marine areas) and UTC day: ship-windows heard and affected (one ship in
             one capture window is one ship-window), position-lost reports, hours of the day with data, and the res-3
             cells the affected ships were in (else the busiest heard cell). Land cells are left out.
  sources    each feed: name, credit line, licence, windows with data
  baseline   the detector's false-alarm rate on a quiet US day (docs/validation/sea-baseline.json, written by
             tools/sea_baseline.py): ship-windows counted, hits, hits per 1,000 ship-windows and its 95% interval
No file is written when there are no day files (the page then says so).
"""
import glob
import json
import os
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sea_ais  # noqa: E402  (closed feeds only; the detector is not run here)

DAYS = 14
VERSION = "sea-site/1"
FEEDS = {
    "digitraffic": {"short": "Finland's shore stations (Digitraffic)", "name": "Digitraffic (Fintraffic, Finland)", "licence": "CC BY 4.0",
                    "credit": "Source: Fintraffic / digitraffic.fi, license CC 4.0 BY",
                    "url": "https://www.digitraffic.fi/en/marine-traffic/",
                    "coverage": "Finnish waters, the Gulf of Finland and the northern Baltic, from shore stations"},
    "barentswatch": {"short": "BarentsWatch", "name": "BarentsWatch live AIS (Norway)", "licence": "NLOD 2.0",
                     "credit": "Data delivered by BarentsWatch; data owner Kystverket (Norwegian Coastal Administration), "
                               "Norwegian licence for Open Government data (NLOD)",
                     "url": "https://www.barentswatch.no/en/",
                     "coverage": "Norway's economic zone, Svalbard and Jan Mayen, from shore stations and Norwegian satellites"},
    "kystverket": {"short": "Kystverket", "name": "Kystverket open AIS (Norway)", "licence": "NLOD 2.0",
                   "credit": "Contains data under the Norwegian licence for Open Government data (NLOD) distributed by Kystverket",
                   "url": "https://www.kystverket.no/en/sea-transport-and-ports/ais/access-to-ais-data/",
                   "coverage": "The Norwegian coast, from shore stations",
                   "down_note": "This open port did not answer when tried in Oct and Dec 2026; the same Kystverket data "
                                "reach this page through BarentsWatch."},
    "openwaters": {"short": "Open Waters receivers", "name": "Open Waters AIS (volunteer receivers worldwide)", "licence": "ODbL 1.0 (aggregate); CC0 receptions",
                   "credit": "Open Waters AIS (https://openwaters.io/ais/), ODbL",
                   "url": "https://openwaters.io/ais/",
                   "coverage": "Volunteer receivers, read over the areas where this site's aircraft map shows GPS interference"},
    "aisstream": {"short": "aisstream.io", "name": "aisstream.io (worldwide volunteer network)", "licence": "No published terms",
                  "credit": "aisstream.io", "url": "https://aisstream.io/",
                  "coverage": "Worldwide shore receivers; the service closes on 31 Dec 2026 (also relayed by Open Waters until then)"},
}


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASELINE = os.path.join(ROOT, "docs", "validation", "sea-baseline.json")
NOTE_URL = "https://github.com/metacog-osint/noise-floor/blob/main/docs/validation/sea-baseline.md"


def baseline(path=BASELINE):
    """The page's summary of the quiet-water baseline, or None when the file is missing or unreadable."""
    try:
        b = json.load(open(path, encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not b.get("ship_windows"):
        return None
    src = b.get("source") or {}
    return {"day": b["day"], "window_minutes": b.get("window_minutes"), "ship_windows": b["ship_windows"],
            "ships": b.get("ships"), "hits": b["hits"], "rate_per_1000": b.get("rate_per_1000"),
            "ci95_per_1000": b.get("ci95_per_1000"), "rules_version": b.get("rules_version"),
            "source": src.get("name"), "licence": src.get("licence"), "credit": src.get("credit"), "note": NOTE_URL}


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


SEA_NAME_KM = 50     # a ship's area takes a listed place only this close, else its sea or country with a reference:
                     # at 150 km the Solent read "near London" and the Scheldt mouth "near Brussels" (3 Dec 2026)


def namer(site, label=False):
    """(lat, lon) -> words such as 'in the Gulf of Finland, 40 km SE of Kotka' (the board's naming rule); with
    label=True the Today page's, 'in the Gulf of Finland (40 km SE of Kotka, Finland)'."""
    try:
        import area_names
        pl = (json.load(open(os.path.join(site, "data", "places.json"), encoding="utf-8")) or {}).get("places", [])
        pl = tuple(tuple(p) for p in pl if len(p) > 3 and isinstance(p[3], (int, float)) and p[3] <= 5)
    except Exception:
        return lambda lat, lon: None
    cache = {}

    def name(lat, lon):
        k = (round(lat, 1), round(lon, 1))
        if k not in cache:
            try:
                w = (area_names.where(pl, k[0], k[1], point=True, limit=SEA_NAME_KM) if not label else
                     area_names.page_name(pl, k[0], k[1], point=True, limit=SEA_NAME_KM)[1])
            except Exception:
                w = None
            cache[k] = w
        return cache[k]
    return name


def cell_rows(cells):
    """[[lat, lon, ships heard, ships affected], ...] at each H3 res-3 cell's centre (no h3: [])."""
    try:
        import h3
    except ImportError:
        return []
    out = []
    for c, (n, k) in sorted(cells.items()):
        la, lo = h3.cell_to_latlng(c)
        out.append([round(la, 2), round(lo, 2), n, k])
    return out


def area_days(windows, sea_of=None):
    """[{day, sea, ship_windows, affected_windows, lost_reports, hours, affected_hours, feeds, cells}] from the
    windows' res-3 cells ({cell: [heard, affected]}). sea_of(lat, lon) names the sea, default Natural Earth."""
    try:
        import h3
        if sea_of is None:
            import sea_areas
            sea_of = sea_areas.sea_at
    except ImportError:
        return []
    rows = {}
    names = {}

    def name_of(lat, lon):
        k = (round(lat, 2), round(lon, 2))
        if k not in names:
            names[k] = sea_of(*k)
        return names[k]

    def row(day, sea):
        return rows.setdefault((day, sea), {"ship_windows": 0, "affected_windows": 0, "lost_reports": 0,
                                            "hours": set(), "affected_hours": set(), "feeds": set(), "cells": {},
                                            "affected_cells": set()})

    for w in windows:
        day, hour = w["start"][:10], w["start"][11:13]
        ok = [f for f, st in (w.get("sources") or {}).items() if st.get("status") == "ok"]
        for c, (n, k) in (w.get("cells") or {}).items():
            lat, lon = h3.cell_to_latlng(c)
            sea = name_of(lat, lon)
            if not sea:
                continue
            r = row(day, sea)
            r["ship_windows"] += n
            r["affected_windows"] += k
            r["hours"].add(hour)
            r["feeds"].update(ok)
            r["cells"][c] = r["cells"].get(c, 0) + n
            if k:
                r["affected_hours"].add(hour)
                r["affected_cells"].add(c)
        for x in w.get("position_lost") or []:
            at = x.get("at")
            sea = name_of(*at) if at else None
            if sea and (day, sea) in rows:
                rows[(day, sea)]["lost_reports"] += 1

    out = []
    for (day, sea), r in sorted(rows.items()):
        cells = sorted(r["affected_cells"]) or [max(sorted(r["cells"]), key=r["cells"].get)]
        out.append({"day": day, "sea": sea, "ship_windows": r["ship_windows"],
                    "affected_windows": r["affected_windows"], "lost_reports": r["lost_reports"],
                    "hours": len(r["hours"]), "affected_hours": len(r["affected_hours"]),
                    "feeds": sorted(r["feeds"]), "cells": cells[:60]})
    return out


def load_days(folder, days=DAYS):
    files = sorted(glob.glob(os.path.join(folder, "????-??-??.sea.json")))
    if not files:
        return []
    last = os.path.basename(files[-1])[:10]
    first = (datetime.fromisoformat(last) - timedelta(days=days - 1)).date().isoformat()
    out = []
    for p in files:
        if os.path.basename(p)[:10] < first:
            continue
        try:
            out.append(json.load(open(p, encoding="utf-8")))
        except ValueError:
            print(f"sea_site: skipped unreadable {os.path.basename(p)}", file=sys.stderr)
    return out


def source_row(f, meta, windows_with_data, at, relayed, left_out=None):
    """One feed's row: its metadata, windows with data, when it closed (if it has), and for Open Waters the sources
    it relayed, each with "closed 31 Dec 2026" once that source has shut down."""
    row = {"id": f, **meta, "windows_with_data": windows_with_data}
    if f in sea_ais.CLOSED:
        row["closed"] = sea_ais.CLOSED[f]
        row["closed_label"] = sea_ais.CLOSED_LABEL.get(f, "closed")
        row["is_closed"] = sea_ais.is_closed(f, at)
    if f == "openwaters" and relayed:
        row["relayed"] = [{"source": src, "messages": k,
                           **({"status": sea_ais.CLOSED_LABEL.get(sea_ais.closed_feed(src), "closed")}
                              if sea_ais.is_closed(src, at) else
                              {"closes": sea_ais.CLOSED[sea_ais.closed_feed(src)]} if sea_ais.closed_feed(src) else {})}
                          for src, k in relayed.most_common()]
    if f == "openwaters" and left_out:                # relayed rows whose licence the register doesn't allow
        row["left_out"] = [{"source": src, "messages": k} for src, k in left_out.most_common()]
    return row


def build(docs, site):
    windows = sorted((w for d in docs for w in d.get("windows", [])), key=lambda w: w["start"])
    if not windows:
        return None
    name, full_name = namer(site), namer(site, label=True)
    hours = defaultdict(lambda: {"windows": 0, "ships": 0, "affected": 0, "lost": 0, "minutes": 0.0})
    days = defaultdict(lambda: {"windows": 0, "ships": 0, "affected": 0, "lost": 0, "minutes": 0.0})
    cells = defaultdict(lambda: [0, 0])
    feed_windows = Counter()
    instances, areas, shown = [], defaultdict(lambda: {"instances": 0, "days": set(), "first": None, "last": None,
                                                       "lat": 0.0, "lon": 0.0}), Counter()
    for w in windows:
        h = w["start"][:13] + ":00:00Z"
        for bucket in (hours[h], days[w["start"][:10]]):
            bucket["windows"] += 1
            bucket["ships"] += w.get("ships", 0)
            bucket["affected"] += w.get("affected", 0)
            bucket["lost"] += len(w.get("position_lost") or [])
            bucket["minutes"] += w.get("minutes") or 0
        for c, (n, k) in (w.get("cells") or {}).items():
            cells[c][0] += n
            cells[c][1] += k
        for f, st in (w.get("sources") or {}).items():
            if st.get("status") == "ok":
                feed_windows[f] += 1
        for x in w.get("instances") or []:
            were, to = x.get("were"), x.get("shown")
            rec = {"t0": x["t0"], "t1": x["t1"], "were": were, "shown": to, "km": x.get("km"),
                   "max_sog": x.get("max_sog"), "sources": x.get("sources") or [],
                   "were_name": name(*were) if were else None, "shown_name": name(*to) if to else None}
            instances.append(rec)
            if were:
                a = areas[rec["were_name"] or f"{were[0]:.1f}, {were[1]:.1f}"]
            else:
                heard = " and ".join(FEEDS.get(f, {}).get("short", f) for f in rec["sources"][:1]) or "a feed"
                a = areas[f"No trusted position; heard by {heard}"]
            a["instances"] += 1
            a["days"].add(x["t0"][:10])
            a["first"] = min(a["first"] or x["t0"], x["t0"])
            a["last"] = max(a["last"] or x["t1"], x["t1"])
            ref = were or to
            if ref:
                a["lat"] += ref[0]
                a["lon"] += ref[1]
            if to:
                shown[(round(to[0], 1), round(to[1], 1))] += 1
    latest = windows[-1]
    at = latest["start"]
    latest_sources = {f: dict(v) for f, v in (latest.get("sources") or {}).items()}
    for f in FEEDS:                                    # a closed feed reads "closed 31 Dec 2026", not failing
        if sea_ais.is_closed(f, at) and (latest_sources.get(f) or {}).get("status") != "ok":
            latest_sources[f] = {"status": sea_ais.CLOSED_LABEL.get(f, "closed")}
    relayed = Counter()                                # Open Waters' relayed sources over the period
    for w in windows:
        for src, k in (((w.get("sources") or {}).get("openwaters") or {}).get("by_source") or {}).items():
            relayed[src] += k
    left_out = Counter()                               # ... and those left out for their licence
    for w in windows:
        for src, k in (((w.get("sources") or {}).get("openwaters") or {}).get("dropped_by_source") or {}).items():
            left_out[src] += k
    area_rows = []
    for k, a in sorted(areas.items(), key=lambda kv: -kv[1]["instances"]):
        n = a["instances"]
        spot = [round(a["lat"] / n, 2), round(a["lon"] / n, 2)] if not k.startswith("No trusted") else None
        area_rows.append({"name": k, "label_where": full_name(*spot) if spot else None, "instances": n, "days": len(a["days"]),
                          "first": a["first"], "last": a["last"], "at": spot})
    return {
        "version": VERSION,
        "generated": iso(datetime.now(timezone.utc)),
        "rules_version": latest.get("rules_version"),
        "period": {"start": windows[0]["start"], "end": latest.get("end") or latest["start"], "days": len(days),
                   "windows": len(windows)},
        "latest": {k: latest.get(k) for k in ("start", "end", "minutes", "ships", "affected")} |
                  {"position_lost": len(latest.get("position_lost") or []), "sources": latest_sources},
        "by_hour": [{"t": t, **{k: round(v, 1) if k == "minutes" else v for k, v in b.items()}} for t, b in sorted(hours.items())],
        "by_day": [{"day": t, **{k: round(v, 1) if k == "minutes" else v for k, v in b.items()}} for t, b in sorted(days.items())],
        "areas": area_rows,
        "shown_to": [{"lat": la, "lon": lo, "instances": n, "name": name(la, lo)} for (la, lo), n in shown.most_common(40)],
        "instances": instances,
        "cells": cell_rows(cells),
        "by_area_day": area_days(windows),
        "sources": [source_row(f, meta, feed_windows.get(f, 0), at, relayed, left_out) for f, meta in FEEDS.items()],
        "baseline": baseline(),
        "licence": "Derived from the feeds listed in sources, each under its own licence; derived from Open Waters AIS, "
                   "so offered under the Open Database License (ODbL 1.0). No vessel identities.",
    }


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    rel, site = sys.argv[1], sys.argv[2]
    out = build(load_days(rel), site)
    if out is None:
        print("sea_site: no sea day files; the Sea page shows its no-data text")
        return
    os.makedirs(os.path.join(site, "data", "sea"), exist_ok=True)
    with open(os.path.join(site, "data", "sea", "sea.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, separators=(",", ":"))
    print(f"sea_site: {out['period']['windows']} windows over {out['period']['days']} days, "
          f"{len(out['instances'])} instances")


if __name__ == "__main__":
    main()
