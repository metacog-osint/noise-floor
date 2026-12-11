#!/usr/bin/env python3
"""swx_dlr_roti.py: DLR IMPC's global one-minute ROTI, reduced to cells for the space weather file (nf-swx/1).

  python3 tools/swx_dlr_roti.py [--file SAVED.json] [--out DIR]

Source (registry/sources.csv, row dlr-impc-roti): the Ionosphere Monitoring and Prediction Center (IMPC), operated by
the German Aerospace Center (DLR) at Neustrelitz. Its "latest" file is replaced every minute and is about two minutes
old when read. It holds, for each receiver-to-satellite link, ROTI (the spread of the rate of change of TEC, total
electron content, over a sliding minute of 1-second GPS data), placed at the point where the path crosses a thin
shell at 400 km (the pierce point), with the path's elevation (20 degrees and above).

What this is and is not.
  Measured: an index worked out from measured GPS carrier phase, link by link. It is not a model.
  ROTI is a proxy for ionospheric irregularities. It is not an S4 value and is never read against S4 alert levels.
  It comes from 1-second data. The ROTI at fixed stations elsewhere on this site comes from 30-second data, and the
  two do not compare: the same sky gives different numbers. DLR's file states no unit for ROTI.
  GPS satellites only, and only where a station streams 1-second data in real time: most of the oceans, Africa and
  Asia have few links or none.

Reduction (Noisefloor's own rules; the result is not an official DLR product).
  1. A link is left out, and counted, when its ROTI is missing, negative or above CLIP. CLIP is 20, the cap the file
     itself states for the TEC rate (max_vtec_rate_tecu, read 11 Dec 2026). Higher values were seen in the files (534
     and 1,330 on 11 Dec 2026) and are taken as cycle slips or receiver faults. This is a quality choice, not a
     threshold from DLR.
  2. A station is its four-character site code. The file lists one station under each network that relays it
     (MAR700SWE0_IGS, MAR700SWE0_EUREF and MAR700SWE0_ASI are one receiver at Maartsbo, with the same values), so a
     station's link to a satellite is counted once (the lowest value when the copies differ).
  3. Links are binned by pierce point into 2 x 2 degree cells. Inside a cell each station counts once, with the median
     of its links there. Some receivers read high on every satellite at once (in the file of 03:54 UTC 11 Dec 2026 one
     mid-latitude station had a median of 2.2 over eight satellites while the median link was 0.15), which is the
     receiver and not the sky, so a cell gets a value only with at least two stations (MIN_STATIONS). A cell with
     fewer has no value, which means no reading there, never quiet.
  4. A cell's value is the median station (the lower middle one when the count is even), so with two stations it is
     the lower: at least half the stations read this or more, and no single station sets it. A disturbance that only
     a minority of a cell's stations see does not show.
  5. Only cell values, counts and sector summaries leave this module. The per-link points are DLR's data and are
     not passed on.
A file whose window ended more than STALE_MIN minutes before the read is stale: the source is marked stale and no
values are published. Standard library only.
"""
import json
import math
import os
import statistics
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

UTC = timezone.utc
SOURCE_ID = "dlr-impc-roti"
URL = ("https://data.impc.dlr.de/roti/DLR_GNSS_GCG_L3_ROTI-MAX_NC_GLOBAL/latest/"
       "DLR_GNSS_GCG_L3_ROTI-MAX_NC_GLOBAL_latest_D.json")
PRODUCT_PAGE = ("https://impc.dlr.de/products/ionospheric-perturbations/rate-of-change-of-tec-index/"
                "one-minute-maximum-roti-global")
LICENCE_URL = "https://impc.dlr.de/about/license-agreement"
UA = "noise-floor (space weather collector; https://noisefloor.theintelligence.company)"
TIMEOUT_S = 20           # one try: the deploy never waits longer than this on DLR
CLIP = 20.0              # links above this are left out (rule 1)
MIN_STATIONS = 2         # a cell needs this many stations (rule 3)
CELL_DEG = 2
STALE_MIN = 15           # DLR's newest window older than this at the read: stale
VALID_S = 5400           # readers show the window's own time, and no current reading once it is older than this
MAP_NAME = "roti_1hz.json"
LABEL = "1 Hz ROTI, a measured TEC fluctuation index along receiver-to-satellite paths (DLR IMPC), one-minute window"
NOTE = ("A proxy for ionospheric irregularities from TEC fluctuations. It is not an S4 value and is never read against S4 "
        "alert levels. It comes from 1-second GPS data, so its numbers do not compare with the 30-second ROTI at fixed "
        "stations. A cell without a value was seen by fewer than two stations: no reading there, not quiet.")
CREDIT = ("ROTI data: Ionosphere Monitoring and Prediction Center (IMPC), operated by the German Aerospace Center (DLR) at "
          "the Neustrelitz location. We thank DLR who is maintaining the IMPC services. Reduced to cells by Noisefloor; "
          "not an official DLR product.")
LICENCE = ("IMPC License Agreement: free for scientific use, credit required, commercial use only with written "
           "permission; derived values only, DLR's files and images are not passed on")
RULE = ("Links with ROTI above 20 are left out. A station listed under several networks counts once. Links are binned by "
        "pierce point (400 km shell) into 2 x 2 degree cells, where each station counts once with the median of its links. "
        "A cell has a value only with at least two stations: the median station (the lower middle one when the count "
        "is even).")
PUBLISHER = "German Aerospace Center (DLR), Ionosphere Monitoring and Prediction Center (IMPC)"


def iso(t):
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _time(s):
    """DLR's times are UTC without a zone mark ('2026-12-11T03:53:00')."""
    t = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def fetch(url=URL, timeout=TIMEOUT_S):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=timeout) as r:
        return r.read()


def lower_median(vals):
    v = sorted(vals)
    return v[(len(v) - 1) // 2]


def links_of(doc):
    """-> ([(lat, lon, roti, station)], left_out, copies). Rules 1 and 2."""
    seen, out, copies = {}, 0, 0
    for f in (((doc.get("metadata") or {}).get("integrated_gnss_stations") or {}).get("features") or []):
        try:
            lon, lat = (float(x) for x in f["geometry"]["coordinates"][:2])
            p = f["properties"]
            roti, rcv, sat = float(p["roti"]), str(p["rcv"]).split("_")[0][:4].upper(), str(p["sat"])
        except (KeyError, TypeError, ValueError, IndexError):
            out += 1
            continue
        if not (math.isfinite(roti) and 0 <= roti <= CLIP and -90 <= lat <= 90 and -180 <= lon <= 180):
            out += 1
            continue
        if (rcv, sat) in seen:
            copies += 1
            if roti >= seen[(rcv, sat)][2]:
                continue
        seen[(rcv, sat)] = (lat, lon, roti, rcv)
    return list(seen.values()), out, copies


def cell_of(lat, lon):
    """The south-west corner of the 2-degree cell that holds a point."""
    return (min(90 - CELL_DEG, int(math.floor(lat / CELL_DEG)) * CELL_DEG),
            min(180 - CELL_DEG, int(math.floor(lon / CELL_DEG)) * CELL_DEG))


def reduce(doc, now, sectors=None):
    """One DLR file -> (block for scintillation.roti_1hz, map layer file). Raises when the file cannot be read as
    DLR's shape or its window is stale. sectors: ((band name, lat lo, lat hi), ...), ((region, lon west, lon east), ...)."""
    tc = (doc.get("metadata") or {}).get("temporal_coverage") or {}
    start, end = _time(tc["start_time"]), _time(tc["end_time"])
    age = now - end
    if age > timedelta(minutes=STALE_MIN):
        raise RuntimeError(f"DLR's newest window ended {iso(end)}, {int(age.total_seconds() // 60)} min before the read")
    if age < timedelta(minutes=-5):
        raise RuntimeError(f"DLR's window ends in the future ({iso(end)})")
    links, left_out, copies = links_of(doc)
    if not links:
        raise RuntimeError("no usable links in DLR's file")
    by = {}
    for lat, lon, roti, rcv in links:
        by.setdefault(cell_of(lat, lon), {}).setdefault(rcv, []).append(roti)
    cells, thin = [], 0
    for (lat0, lon0), st in sorted(by.items()):
        if len(st) < MIN_STATIONS:
            thin += 1
            continue
        v = sorted(statistics.median(x) for x in st.values())
        cells.append([lat0 + CELL_DEG // 2, lon0 + CELL_DEG // 2, len(v), round(lower_median(v), 3)])
    top = max(cells, key=lambda c: c[3]) if cells else None
    block = {"label": LABEL, "note": NOTE, "credit": CREDIT, "licence": LICENCE_URL, "kind": "measured",
             "start": iso(start), "end": iso(end), "fetched": iso(now), "valid_for_s": VALID_S, "stale": False,
             "links": len(links), "links_left_out": left_out, "links_listed_twice": copies,
             "stations": len({l[3] for l in links}),
             "cells": len(cells), "cells_without_value": thin,
             "median_link": round(statistics.median(l[2] for l in links), 3),
             "max_cell": {"roti": top[3], "stations": top[2], "at": [top[0], top[1]]} if top else None,
             "rule": RULE, "satellites": "GPS only", "source_page": PRODUCT_PAGE}
    if sectors:
        block["sectors"] = sector_rows(links, cells, *sectors)
    layer = {"layer": SOURCE_ID, "label": LABEL, "note": NOTE, "credit": CREDIT, "licence": LICENCE_URL,
             "start": block["start"], "end": block["end"], "fetched": block["fetched"], "valid_for_s": VALID_S,
             "cell_deg": CELL_DEG, "rule": RULE, "columns": ["lat", "lon", "stations", "roti"],
             "columns_note": "lat and lon are the cell's centre; a cell not listed has no reading, which is not quiet",
             "links": block["links"], "links_left_out": left_out, "cells_without_value": thin, "cells": cells}
    return block, layer


def sector_rows(links, cells, bands, lons):
    """By latitude band and region: how many links and stations looked there, the median link, the highest cell."""
    def inside(lat, lon, lo, hi, w, e):
        return lo <= lat < hi + (hi == 90) and (w <= lon < e or w <= lon + 360 < e)
    rows = []
    for bname, lo, hi in bands:
        for lname, w, e in lons:
            ls = [l for l in links if inside(l[0], l[1], lo, hi, w, e)]
            cs = [c for c in cells if inside(c[0], c[1], lo, hi, w, e)]
            top = max(cs, key=lambda c: c[3]) if cs else None
            rows.append({"sector": f"{lname}, {bname} latitudes", "lat": [lo, hi], "lon": [w, e if e <= 180 else e - 360],
                         "links": len(ls), "stations": len({l[3] for l in ls}), "cells": len(cs),
                         "median_link": round(statistics.median(l[2] for l in ls), 3) if ls else None,
                         "max_cell": top[3] if top else None, "at": [top[0], top[1]] if top else None})
    return rows


def source_row(block, error=None):
    return {"id": SOURCE_ID, "publisher": PUBLISHER, "licence": LICENCE, "credit": CREDIT, "url": PRODUCT_PAGE,
            "licence_url": LICENCE_URL, "fetched": block["fetched"] if block else None, "stale": not block,
            "error": error}


def collect(now, sectors=None, getter=fetch):
    """-> (block or None, layer or None, source row). Never raises: a failed or stale read marks the source stale."""
    try:
        block, layer = reduce(json.loads(getter()), now, sectors)
        return block, layer, source_row(block)
    except Exception as e:  # noqa: BLE001
        return None, None, source_row(None, str(e)[:200])


def attach(cur, result, site_url):
    """Put a collect() result into the current file: scintillation.roti_1hz when there is a reading, and a source row
    either way. With no result (a build from saved files) nothing is added."""
    if not result:
        return cur
    block, _, src = result
    if block:
        cur.setdefault("scintillation", {})["roti_1hz"] = dict(block, map=f"{site_url}/data/swx/{MAP_NAME}")
    cur.setdefault("sources", []).append(src)
    return cur


def write_layer(out_dir, layer):
    """The map layer file beside current.json; removed when there is no current reading, so an old one is never served."""
    path = os.path.join(out_dir, MAP_NAME)
    if layer:
        json.dump(layer, open(path, "w", encoding="utf-8", newline="\n"), separators=(",", ":"))
    elif os.path.exists(path):
        os.remove(path)
    return path


def main(argv):
    opt = {argv[i]: argv[i + 1] for i in range(len(argv) - 1) if argv[i] in ("--file", "--out")}
    now = datetime.now(UTC).replace(microsecond=0)
    if "--file" in opt:
        doc = json.load(open(opt["--file"], encoding="utf-8"))
        now = _time(doc["metadata"]["temporal_coverage"]["end_time"]) + timedelta(minutes=2)
        block, layer = reduce(doc, now)
        src = source_row(block)
    else:
        block, layer, src = collect(now)
    if not block:
        sys.exit(f"swx_dlr_roti: no current reading: {src['error']}")
    if "--out" in opt:
        os.makedirs(opt["--out"], exist_ok=True)
        write_layer(opt["--out"], layer)
    print(json.dumps({k: v for k, v in block.items() if k not in ("note", "credit", "rule")}, indent=1))


if __name__ == "__main__":
    main(sys.argv[1:])
