"""feeder_coverage.py: how well Noisefloor's ADS-B feeders cover each H3 res-2 region on a day, and where a measure is
known to read high or low (docs/validation/coverage-flag.md).

Coverage class of a region-day (file version coverage/2, from 17 Dec 2026):
  not_covered  fewer than 3 of its res-4 cells have 5 or more aircraft. Below that Noisefloor's region test (jamming
               scale, tools/events.py LEVEL_MIN_HEXES at LEVEL_MIN_AIRCRAFT) cannot fire, so a quiet reading there
               means "not seen", never "no interference".
  thin         otherwise, fewer than 10 of its 49 res-4 cells have 3 or more aircraft (the coverage/1 rule).
  covered      the rest.
Every region that holds land (site/data/cell_countries.json) is listed, with every region where aircraft were heard. A
region not listed holds no land and had no aircraft: not covered. The `thin` column keeps its coverage/1 meaning
(fewer than 10 covered cells: true for thin and for not covered alike), so older readers go on working.

Calibration flags, per region-day, where a validation note found a measure reading high or low:
  bad_any_busy_traffic  south-western US and northern Mexico (18-37N, 118-96W): the any-report count `bad_any` reads
                        about 3.5 times GPSJam in busy daytime traffic (docs/validation/bad-any.md). bad_live is not
                        affected.
  position_loss         25% or more of the aircraft heard (300 or more aircraft-cells) sent no GNSS position
                        (tools/position_loss.py): they drop out of every share, so the severe share reads low
                        (docs/validation/position-loss.md).
  sbas                  an SBAS service area had hours flagged as an outage or degraded (<day>.sbas.json): the 10 m
                        measure reads high across the area in those hours (docs/method-card.md, "SBAS outages").

  python tools/feeder_coverage.py DAY.map.json OUT.coverage.json [--hourly H.parquet] [--loss L.parquet] [--sbas S.json]
"""
import json
import os
import sys
from collections import Counter

import h3

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VERSION = "coverage/2"
MIN_CELLS = 10              # thin: fewer than this many res-4 cells with 3+ aircraft
NC_HEXES = 3                # not covered: fewer than this many res-4 cells ...
NC_AIRCRAFT = 5             # ... with this many aircraft (events.py LEVEL_MIN_HEXES, LEVEL_MIN_AIRCRAFT)
LOSS_SHARE = 25.0           # position loss flag: % of aircraft heard that sent no GNSS position ...
LOSS_HEARD = 300            # ... with at least this many aircraft-cells heard in the region
BAD_ANY_BOX = (18.0, 37.0, -118.0, -96.0)
SBAS_AREAS = {              # pipeline/pnt_analysis.py SBAS_AREAS (boxes, not official service polygons); keep equal
    "EGNOS (Europe)": (36.0, 71.0, -10.0, 30.0),
    "WAAS (CONUS)": (25.0, 49.0, -124.0, -67.0),
    "WAAS (Canada)": (49.0, 62.0, -130.0, -55.0),
    "MSAS (Japan)": (30.0, 45.0, 129.0, 146.0),
    "KASS (Korea)": (33.0, 38.5, 125.0, 130.0),
    "GAGAN (India)": (8.0, 32.0, 68.0, 90.0),
    "SouthPAN (Australia/NZ)": (-44.0, -12.0, 113.0, 178.0),
}
LAND = os.path.join(ROOT, "site", "data", "cell_countries.json")
PLACES = os.path.join(ROOT, "site", "data", "places.json")

RULE = (f"thin: fewer than {MIN_CELLS} of a region's 49 H3 res-4 cells have 3 or more aircraft; "
        "a region not listed has none and is thin")
CLASS_RULE = (f"not_covered: fewer than {NC_HEXES} of a region's H3 res-4 cells have {NC_AIRCRAFT} or more aircraft, so "
              "Noisefloor's region test cannot fire there and a quiet reading means not seen; thin: otherwise fewer than "
              f"{MIN_CELLS} of its 49 res-4 cells have 3 or more aircraft; covered: the rest. Every region holding land "
              "is listed; a region not listed holds no land and had no aircraft: not covered.")
SITE_RULE = CLASS_RULE.split(" Every region holding land")[0] + (" Listed: regions with a cell of 3 or more aircraft; "
                                                                   "a region in no list is not covered.")
FLAGS = {
    "bad_any_busy_traffic": {
        "measure": "bad_any", "direction": "over",
        "text": "In busy daytime traffic here the any-report count (bad_any) reads several times higher than other "
                "sources; the severe GPS error share (bad_live) is not affected.",
        "basis": "docs/validation/bad-any.md"},
    "position_loss": {
        "measure": "bad_live", "direction": "under",
        "text": "Many aircraft here sent no GNSS position, so they drop out of the count: the share with severe GPS "
                "error reads low.",
        "basis": "docs/validation/position-loss.md"},
    "sbas": {
        "measure": "capable_bad10", "direction": "over",
        "text": "The satellite augmentation service (SBAS) over this area had flagged hours: the 10 m accuracy measure "
                "reads high in those hours. The 93 m measure is not affected.",
        "basis": "docs/method-card.md"},
}


def classify(c3, c5):
    """Coverage class from covered cells (3+ aircraft) and cells with 5+ aircraft."""
    return "not_covered" if c5 < NC_HEXES else "thin" if c3 < MIN_CELLS else "covered"


def counts(map_obj):
    """{res-2 region: [cells with 3+ aircraft, cells with 5+]} from a map.json object."""
    ia = map_obj["cols"].index("aircraft")
    out = {}
    for c in map_obj["cells"]:
        n = c[ia]
        if n < 3:
            continue
        t = out.setdefault(h3.cell_to_parent(c[0], 2), [0, 0])
        t[0] += 1
        t[1] += n >= NC_AIRCRAFT
    return out


def regions(map_obj):
    """{res-2 region: covered res-4 cells} (coverage/1)."""
    return Counter({r: t[0] for r, t in counts(map_obj).items()})


def land_regions(path=LAND):
    try:
        with open(path, encoding="utf-8") as f:
            return set(json.load(f)["cells"])
    except (OSError, ValueError, KeyError):
        return set()


def aircraft_hours(path):
    """{res-2 region: distinct aircraft summed over the day's UTC hours} from <day>.region_hourly.parquet."""
    import pyarrow.parquet as pq
    t = pq.read_table(path, columns=["h3", "aircraft"]).to_pydict()
    out = Counter()
    for r, n in zip(t["h3"], t["aircraft"]):
        out[r] += n
    return out


def loss_regions(path):
    """{res-2 region: [aircraft-cells heard, of them heard only by MLAT]} from <day>.loss_daily.parquet."""
    import pyarrow.parquet as pq
    t = pq.read_table(path, columns=["h3", "heard", "mlat_only"]).to_pydict()
    out = {}
    for c, n, m in zip(t["h3"], t["heard"], t["mlat_only"]):
        v = out.setdefault(h3.cell_to_parent(c, 2), [0, 0])
        v[0] += n
        v[1] += m
    return out


def sbas_hours(sbas):
    """{SBAS area: [UTC hours flagged outage or degraded]} from a <day>.sbas.json object."""
    out = {}
    for area, v in ((sbas or {}).get("areas") or {}).items():
        hrs = [h["hour"] for h in v.get("hours") or [] if h and not str(h.get("state", "ok")).startswith("ok")]
        if hrs and area in SBAS_AREAS:
            out[area] = hrs
    return out


def _in(box, lat, lon):
    return box[0] <= lat <= box[1] and box[2] <= lon <= box[3]


def calibration(r, cols, loss=None, sbas=None):
    """Calibration flags for one region: [{id, ...}] (empty when none applies)."""
    lat, lon = h3.cell_to_latlng(r)
    out = []
    if "bad_any" in cols and _in(BAD_ANY_BOX, lat, lon):
        out.append({"id": "bad_any_busy_traffic"})
    v = (loss or {}).get(r)
    if v and v[0] >= LOSS_HEARD and 100.0 * v[1] / v[0] >= LOSS_SHARE:
        out.append({"id": "position_loss", "share": round(100.0 * v[1] / v[0], 1), "heard": v[0]})
    for area, hrs in (sbas or {}).items():
        if _in(SBAS_AREAS[area], lat, lon):
            out.append({"id": "sbas", "area": area, "hours": hrs})
    return out


def coverage(map_obj, land=None, hours=None, loss=None, sbas=None):
    """The coverage/2 object for one day. land: regions holding land (default: site/data/cell_countries.json);
    hours: aircraft_hours(); loss: loss_regions(); sbas: a <day>.sbas.json object."""
    cnt = counts(map_obj)
    land = land_regions() if land is None else land
    sb = sbas_hours(sbas)
    cols = map_obj.get("cols") or []
    rows, cal = [], {}
    for r in sorted(set(cnt) | set(land) | {r for r, n in (hours or {}).items() if n}):
        c3, c5 = cnt.get(r, (0, 0))
        flags = calibration(r, cols, loss, sb)
        if flags:
            cal[r] = flags
        rows.append([r, c3, c3 < MIN_CELLS, c5, classify(c3, c5), None if hours is None else int(hours.get(r, 0)),
                     [f["id"] for f in flags] or None])
    by = Counter(row[4] for row in rows)
    used = sorted({f["id"] for v in cal.values() for f in v})
    return {"version": VERSION, "day": map_obj["day"], "licence": map_obj.get("licence", "ODbL 1.0; derived from adsb.lol"),
            "rule": RULE, "class_rule": CLASS_RULE, "min_cells": MIN_CELLS, "nc_min_cells": NC_HEXES,
            "nc_min_aircraft": NC_AIRCRAFT,
            "cols": ["h3_2", "covered", "thin", "cells_5", "class", "aircraft_hours", "calibration"],
            "regions": rows, "thin": sum(1 for row in rows if row[1] and row[2]), "listed": len(rows),
            "classes": {k: by.get(k, 0) for k in ("covered", "thin", "not_covered")},
            "aircraft_hours_from": None if hours is None else "region_hourly.parquet (distinct aircraft per region and UTC hour)",
            "calibration_flags": {k: dict(FLAGS[k], regions=sum(1 for v in cal.values() if any(f["id"] == k for f in v)))
                                  for k in used},
            "calibration": cal}


def site_block(map_obj, loss=None, sbas=None):
    """The `coverage` block of the site's map day file (site/data/gnss/<day>.json): the regions with aircraft (3+ in a
    cell) by class, and the calibration flags. A region in none of the three lists had no such cell: not covered."""
    cov = coverage(map_obj, land=set(), loss=loss, sbas=sbas)
    i = cov["cols"].index("class")
    return {"version": VERSION, "rule": SITE_RULE,
            "not_covered": [row[0] for row in cov["regions"] if row[i] == "not_covered"],
            "thin": [row[0] for row in cov["regions"] if row[i] == "thin"],
            "covered": [row[0] for row in cov["regions"] if row[i] == "covered"],
            "flags": cov["calibration_flags"], "calibration": cov["calibration"]}


def read_block(path):
    """The `coverage` block of a site map day file, without parsing its cells when site_days.copy_day appended it last;
    None when the file has none."""
    try:
        with open(path, "rb") as f:
            raw = f.read().rstrip()
        i = raw.rfind(b',"coverage":')
        if i > 0 and raw.endswith(b"}"):
            try:
                return json.loads(raw[i + 12:-1])
            except ValueError:
                pass
        return json.loads(raw).get("coverage")          # written some other way: read it all
    except (OSError, ValueError, AttributeError):
        return None


def notes(blk, regions, measure="bad_live"):
    """Coverage class and calibration notes for a set of regions (a notable place, an event) from a day's block:
    ({class: worst class among them}, [{id, text, affects}]). `affects` says whether the flag touches `measure`."""
    cls = class_of(blk or {})
    order = ("not_covered", "thin", "covered")
    worst = min((cls.get(r, "not_covered") for r in regions), key=order.index, default="not_covered")
    seen, out = set(), []
    for r in regions:
        for f in ((blk or {}).get("calibration") or {}).get(r, []):
            if f["id"] in seen or f["id"] not in FLAGS:
                continue
            seen.add(f["id"])
            out.append({"id": f["id"], "text": FLAGS[f["id"]]["text"], "affects": FLAGS[f["id"]]["measure"] == measure})
    return worst, out


def class_of(cov):
    """{region: class} from a coverage/2 object (or the map day file's `coverage` block)."""
    if "regions" in cov and "class" in (cov.get("cols") or []):
        i = cov["cols"].index("class")
        return {row[0]: row[i] for row in cov["regions"]}
    out = {r: "not_covered" for r in cov.get("not_covered") or []}      # a map day file's block: the rest with
    out.update({r: "thin" for r in cov.get("thin") or []})              # aircraft are covered (see site_block)
    out.update({r: "covered" for r in cov.get("covered") or []})
    return out


def countries(cls, places_path=PLACES):
    """Per country, the class of each listed city (site/data/places.json: Natural Earth populated places) by the class
    of its res-2 region. A country is not_covered when every listed city is; thin when none is covered; partly when
    some are covered and some not covered; covered otherwise. {cc: {name, class, places, not_covered: [names], thin: [..]}}"""
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import area_names as A
    with open(places_path, encoding="utf-8") as f:
        places = json.load(f)["places"]
    out = {}
    for name, lat, lon, *_ in places:
        cc = A._place_country(lat, lon)
        if not cc:
            continue
        k = cls.get(h3.latlng_to_cell(lat, lon, 2), "not_covered")
        c = out.setdefault(cc, {"name": A.country_name(cc), "places": 0, "covered": [], "thin": [], "not_covered": []})
        c["places"] += 1
        c[k].append(name)
    for c in out.values():
        n, nc, cv = c["places"], len(c["not_covered"]), len(c["covered"])
        c["class"] = "not_covered" if nc == n else "thin" if cv == 0 else "partly" if nc else "covered"
        del c["covered"]
    return out


def write(map_path, out_path, hours_path=None, loss_path=None, sbas_path=None):
    with open(map_path, encoding="utf-8") as f:
        m = json.load(f)
    hours = aircraft_hours(hours_path) if hours_path and os.path.exists(hours_path) else None
    loss = loss_regions(loss_path) if loss_path and os.path.exists(loss_path) else None
    sbas = None
    if sbas_path and os.path.exists(sbas_path):
        with open(sbas_path, encoding="utf-8") as f:
            sbas = json.load(f)
    obj = coverage(m, hours=hours, loss=loss, sbas=sbas)
    try:                                       # the country summary is an extra; the regions are the file
        obj["countries"] = countries(class_of(obj))
    except Exception as e:  # noqa: BLE001
        print(f"{m['day']}: country summary skipped: {type(e).__name__}: {e}", flush=True)
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, separators=(",", ":"), ensure_ascii=False)
    return obj


def _opt(argv, flag):
    return argv[argv.index(flag) + 1] if flag in argv else None


if __name__ == "__main__":
    a = sys.argv[1:]
    o = write(a[0], a[1], _opt(a, "--hourly"), _opt(a, "--loss"), _opt(a, "--sbas"))
    print(f"{o['day']}: {o['listed']} regions listed: {o['classes']}; calibration flags {o['calibration_flags'] and {k: v['regions'] for k, v in o['calibration_flags'].items()}}")
