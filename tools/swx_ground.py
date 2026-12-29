#!/usr/bin/env python3
"""swx_ground.py: what a geomagnetic storm does near the ground, for the space weather file (contract nf-swx/1).

Two NOAA model products, read at every run of tools/swx_now.py and published only in reduced form:

  swpc-ovation      OVATION Prime, NOAA's aurora model. An empirical model of particle precipitation driven by the solar
                    wind and interplanetary magnetic field measured at L1. It says where aurora should be given that
                    solar wind; it is not an observation of aurora and knows nothing of cloud, daylight or moonlight.
                    Published here: hemispheric power (GW, north and south), and for each hemisphere the highest cell
                    and the equatorward and poleward edge of the model's oval by 5 degrees of longitude. Never the grid.
  swpc-geoelectric  NOAA's geoelectric field maps: the field at the ground in mV/km, calculated from ground magnetic
                    field measured at USGS and Natural Resources Canada observatories and a model of Earth's
                    conductivity. A model output, not a measured field and not a current in any power line. NOAA
                    publishes it only for the lower 48 United States and Canada up to 60 N (1-D model) and for the
                    contiguous United States where magnetotelluric surveys exist (3-D model); there is no value
                    anywhere else. Published here: each map's highest cell with its place, a high percentile, and the
                    highest value by 5-degree block. Never the 0.5-degree maps.

Keys added to current.json: "aurora" and "geoelectric", and two entries in "sources". Day files of its own:
SITE/data/swx/aurora-geoelectric/<day>.json and index.json, kept between runs as <day>.swx-aurora-geoelectric.json in
release swx-data-YYYY-MM.

Rules.
  Solar wind gaps. NOAA's 1-minute real-time solar wind files (the 24 hours swx_now.py already reads) are checked for
  minutes with no active row carrying a speed, and none carrying Bz. It is a second, independent sign that the model's
  input may have dropped out. While a gap of GAP_MIN minutes or more is open, the header lines of NOAA's text form of
  the model run are kept too.
  Kp fallback. When NOAA's solar wind input fails, OVATION is driven by Kp and has no lead time. NOAA's file carries no
  flag for this, so it is read from the file's two times: a forecast time less than KP_FALLBACK_MIN minutes after the
  observation time is the fallback (no solar wind speed gives a travel time from L1 that short).
  Geoelectric sampling. Every run reads the newest map of each model. Around 3-hour windows with Kp 5- (4.67) or more,
  from 3 hours before the window to 3 hours after it, every 1-minute map NOAA still lists (about 12 hours) is read,
  the 5-minute marks first, within a time budget; what is left is read at the next run. The day file says how many
  maps were read, so a day's highest value is the highest of the maps read, never more. A day file closes 13 hours
  after its day ended, when NOAA no longer lists any of its maps, and is not changed after that.
  A source that failed or is old is marked stale and its values are left out, never carried forward.
  Nothing here fails the build: add() catches everything and records the error in the source entry.
Standard library only.
"""
import concurrent.futures
import glob
import gzip
import json
import math
import os
import re
import subprocess
import time
import urllib.request
from datetime import datetime, timedelta, timezone

CONTRACT = "nf-swx/1"
UTC = timezone.utc
REPO = "metacog-osint/noise-floor"
SITE_URL = "https://noisefloor.theintelligence.company"
SWPC = "https://services.swpc.noaa.gov"
UA = "noise-floor (space weather collector; https://noisefloor.theintelligence.company)"
OVATION_URL = SWPC + "/json/ovation_aurora_latest.json"
HEMI_URL = SWPC + "/text/aurora-nowcast-hemi-power.txt"
ASSET = "swx-aurora-geoelectric"            # <day>.<ASSET>.json in release swx-data-YYYY-MM
SITE_DIR = "aurora-geoelectric"            # under SITE/data/swx/
DAY_REV = 1
OVATION_TXT_URL = SWPC + "/text/ovation_latest_aurora_n.txt"
GAP_MIN = 10                                # minutes: a gap this long is listed, and an open one saves the model header
GAP_LOOKBACK = timedelta(hours=23)          # NOAA's files hold about 24 hours
GAP_SETTLE = timedelta(minutes=10)          # the newest minutes may not have arrived yet (seen: speed 5 minutes behind)
RTSW_KEYS = {"speed": "proton_speed", "bz": "bz_gsm"}
HEADER_RE = re.compile(r"^(Model_Run Time|Observation Time|Forecast Time|Forecast Kp):\s*(.*?)\s*$")
DAY_CLOSES = timedelta(hours=13)            # after the day's end: NOAA lists about 12 hours of maps, so a storm can still be read
KP_FALLBACK_MIN = 10                        # L1 is about 1.5 million km upstream: 10 minutes would need 2,500 km/s
AURORA_STALE = timedelta(minutes=60)        # NOAA runs the model every 5 minutes
EFIELD_STALE = timedelta(minutes=45)        # NOAA posts a map every minute, about 7 minutes behind
THRESHOLDS = (10, 50)                       # two of the three steps NOAA marks on its own map (10%, 50%, 90%)
LON_STEP = 5
STORM_KP = 4.67                             # Kp 5-, NOAA's G1
STORM_PAD = timedelta(hours=3)
BUDGET_S = 14                               # network time for the storm maps of one run
NET_BUDGET_S = 24                           # network time for the whole run; past it every read fails at once
MAX_STORM_MAPS = 300                        # per run, both models together
LAT_EDGES = list(range(25, 61, 5))          # 5-degree blocks over the area NOAA's maps cover
LON_EDGES = list(range(-140, -49, 5))
MODELS = {
    "us_canada_1d": {
        "name": "US-Canada-1D", "list": SWPC + "/json/lists/rgeojson/rgeojson_US-Canada-1D.json",
        "covers": "the lower 48 United States and Canada up to 60 N",
        "method": "1-D conductivity models by physiographic region (EPRI 2020 for the United States, Trichtchenko et al. "
                  "2019 for Canada)"},
    "conus_3d_emtf": {
        "name": "Empirical EMTF 3-D", "list": SWPC + "/json/lists/rgeojson/rgeojson.json",
        "covers": "the contiguous United States where magnetotelluric surveys have been published",
        "method": "measured magnetotelluric transfer functions (EarthScope), which carry the 3-D structure of the ground; "
                  "NOAA recommends it over the 1-D model inside its coverage"},
}
AURORA_LABEL = ("Modelled auroral precipitation (NOAA SWPC, OVATION Prime model): a model output driven by the solar wind "
                "measured at L1, not an observation of aurora")
AURORA_NOTE = ("NOAA's map gives each 1-degree cell a value from 0 to 100. NOAA's product page: \"An estimate of aurora viewing "
               "probability can be derived by assuming a linear relationship to the intensity of the aurora.\" NOAA's own map "
               "marks 10%, 50% and 90% on that scale; the edges here are drawn at 10 and 50, as display steps and not alert "
               "levels. The model does not include cloud, daylight or moonlight. Latitudes and longitudes are geographic.")
HP_NOTE = ("Hemispheric power is the model's total power carried into one hemisphere's upper atmosphere by precipitating "
           "electrons and protons, in gigawatts. NOAA's map prints the index's range as 5 to 200 GW. NOAA states no levels for "
           "it, and none are applied here.")
KP_RULE = (f"NOAA's file carries no flag for the Kp fallback. It is read as in use when the forecast time is less than "
           f"{KP_FALLBACK_MIN} minutes after the observation time: no solar wind speed gives a travel time from L1 that short. "
           "In the fallback the model is driven by Kp and has no lead time.")
EFIELD_LABEL = ("Modelled geoelectric field (NOAA SWPC with Natural Resources Canada, USGS and NASA CCMC): calculated from "
                "measured ground magnetic field and a model of Earth's conductivity; not a measured field and not a measured "
                "current in any power line")
EFIELD_CREDIT = ("NOAA Space Weather Prediction Center, with Natural Resources Canada, the U.S. Geological Survey and NASA "
                 "CCMC. Magnetic observatories: U.S. Geological Survey and Natural Resources Canada. 1-D conductivity models "
                 "for the United States: Electric Power Research Institute (EPRI Product ID 3002019425). Interpolation "
                 "method (Spherical Elementary Current Systems): Finnish Meteorological Institute")
EFIELD_CAUTION = ("NOAA: \"At this time, we advise caution in the utilization of the Geoelectric Field Maps for operational "
                  "mitigation of geomagnetic hazards without prior investment in a validation study.\" NOAA also says the "
                  "real-time results are not corrected for noise spikes or offsets in the observatory data and \"can, on "
                  "occasion, contain non-physical results\".")
EFIELD_COVER = ("NOAA publishes this field only for the lower 48 United States and Canada up to 60 N (1-D model) and for the "
                "contiguous United States where magnetotelluric surveys exist (3-D model). There is no value for Alaska, "
                "Canada north of 60 N or any other part of the world, and a null block is outside the model, not a zero.")
EFIELD_READ = ("The field strength is what drives geomagnetically induced currents; the current in a line also depends on the "
               "line and the grid, so this is not a current. max is the single highest cell of a map and can be an artefact: "
               "read it beside p99, the 99th percentile of the model's cells, and the cell's distance from the nearest "
               "observatory. quality_flag is NOAA's own value for the cell, whose scale NOAA's files do not define; nothing "
               "is filtered by it. 1 V/km is 1,000 mV/km.")
SAMPLING_RULE = ("Every run reads the newest map of each model. Around 3-hour windows with Kp 5- (4.67) or more, from 3 hours "
                 "before the window to 3 hours after it, every 1-minute map NOAA still lists (about 12 hours) is read, the "
                 "5-minute marks first. A highest value is the highest of the maps read; maps says how many that was.")
NAME_RE = re.compile(r"/(\d{8}T\d{6})-(\d+)-Efield[^/]*\.json$")


def iso(t):
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if t else None


def ts(s):
    return datetime.fromisoformat(str(s).strip().replace(" ", "T").rstrip("Z")).replace(tzinfo=UTC)


def fetch(url, timeout=10, tries=2):
    """One file from NOAA, gzip on the wire (a 1.2 MB map travels as about 85 KB)."""
    last = None
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "gzip"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = r.read()
                return gzip.decompress(data) if r.headers.get("Content-Encoding") == "gzip" else data
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(0.5 * (k + 1))
    raise RuntimeError(f"{url}: {last}")


# ---- OVATION: the map reduced to edges by longitude, and hemispheric power
def reduce_ovation(doc):
    """NOAA's [longitude 0-359, latitude, value 0-100] cells -> times, and per hemisphere the highest cell, the cell
    nearest the equator at each threshold, and the equatorward and poleward edge by LON_STEP degrees of longitude."""
    obs, fc = ts(doc["Observation Time"]), ts(doc["Forecast Time"])
    nb = 360 // LON_STEP
    hemi = {}
    for name, sign in (("north", 1), ("south", -1)):
        top, reach = None, {t: None for t in THRESHOLDS}
        eq = {t: [None] * nb for t in THRESHOLDS}
        pol = {t: [None] * nb for t in THRESHOLDS}
        cells = {t: 0 for t in THRESHOLDS}
        for lon, lat, v in doc["coordinates"]:
            if lat * sign <= 0 or v is None:
                continue
            lon = lon - 360 if lon >= 180 else lon
            if top is None or v > top[0]:
                top = (v, lat, lon)
            b, a = int((lon + 180) // LON_STEP), abs(lat)
            for t in THRESHOLDS:
                if v >= t:
                    cells[t] += 1
                    if eq[t][b] is None or a < abs(eq[t][b]):
                        eq[t][b] = lat
                    if pol[t][b] is None or a > abs(pol[t][b]):
                        pol[t][b] = lat
                    if reach[t] is None or a < abs(reach[t][1]) or (a == abs(reach[t][1]) and v > reach[t][0]):
                        reach[t] = (v, lat, lon)
        h = {"max": {"value": top[0], "lat": top[1], "lon": top[2]} if top else None}
        for t in THRESHOLDS:
            h[f"cells_{t}"] = cells[t]
            h[f"reach_{t}"] = {"lat": reach[t][1], "lon": reach[t][2], "value": reach[t][0]} if reach[t] else None
            h[f"edge_{t}"] = {"equatorward": eq[t], "poleward": pol[t]} if reach[t] else None
        hemi[name] = h
    lead = round((fc - obs).total_seconds() / 60)
    return {"observation_time": iso(obs), "forecast_time": iso(fc), "lead_min": lead, "kp_fallback": lead < KP_FALLBACK_MIN, **hemi}


def parse_hemi(txt):
    """The hemispheric power file (the current UTC day, 5-minute rows) -> [(observation, forecast, north GW, south GW)]."""
    rows = []
    for line in (txt or "").splitlines():
        p = line.split()
        if len(p) >= 4 and re.match(r"^\d{4}-\d{2}-\d{2}_\d{2}:\d{2}$", p[0]) and re.match(r"^\d{4}-\d{2}-\d{2}_\d{2}:\d{2}$", p[1]):
            try:
                rows.append((datetime.strptime(p[0], "%Y-%m-%d_%H:%M").replace(tzinfo=UTC),
                             datetime.strptime(p[1], "%Y-%m-%d_%H:%M").replace(tzinfo=UTC), int(float(p[2])), int(float(p[3]))))
            except ValueError:
                pass                    # NOAA writes n/a for a missing value
    return sorted(rows)


# ---- gaps in NOAA's real-time solar wind: minutes with no active row carrying a value
def _runs(minutes):
    """Minute numbers -> [[first, last]] of each unbroken stretch."""
    out = []
    for m in sorted(minutes):
        if out and m == out[-1][1] + 1:
            out[-1][1] = m
        else:
            out.append([m, m])
    return out


def _minutes(spans):
    hm = lambda s: int(s[:2]) * 60 + int(s[3:])   # noqa: E731
    return {m for a, b in spans for m in range(hm(a), hm(b) + 1)}


def _spans(minutes):
    f = lambda m: f"{m // 60:02d}:{m % 60:02d}"   # noqa: E731
    return [[f(a), f(b)] for a, b in _runs(minutes)]


def merge_wind(days, wind, mag, now, touched):
    """Check the minutes NOAA's two files cover and keep, by day, which had no active speed or Bz. A minute read again
    takes the newer answer (NOAA can fill one in late). A file that is missing or has no rows is not checked.
    -> {"speed"|"bz": minutes} of the gaps of GAP_MIN or more still open at the end of the check."""
    start = (now - GAP_LOOKBACK).replace(second=0, microsecond=0)
    end = (now - GAP_SETTLE).replace(second=0, microsecond=0)
    n = int((end - start).total_seconds() // 60) + 1
    window = [start + timedelta(minutes=i) for i in range(n)]
    open_gaps = {}
    for name, rows in (("speed", wind), ("bz", mag)):
        if not rows:
            continue
        key = RTSW_KEYS[name]
        have = {str(r.get("time_tag"))[:16] for r in rows if r.get("active") and r.get(key) is not None}
        gone = [t.strftime("%Y-%m-%dT%H:%M") not in have for t in window]
        tail = 0
        while tail < n and gone[-1 - tail]:
            tail += 1
        if tail >= GAP_MIN:
            open_gaps[name] = tail
        by_day = {}
        for t, g in zip(window, gone):
            by_day.setdefault(t.strftime("%Y-%m-%d"), {})[t.hour * 60 + t.minute] = g
        for d, got in by_day.items():
            if d not in days and d != now.strftime("%Y-%m-%d"):
                continue                # an earlier day not on hand is never started afresh: its file may be in the release
            day = _day(days, datetime.fromisoformat(d).replace(tzinfo=UTC), touched)
            if day is None:
                continue
            rec = day.setdefault("solar_wind", {}).setdefault(name, {"checked": [], "missing": []})
            checked = _minutes(rec["checked"]) | set(got)
            missing = (_minutes(rec["missing"]) - set(got)) | {m for m, g in got.items() if g}
            rec["checked"], rec["missing"] = _spans(checked), _spans(missing)
    return open_gaps


def header_lines(txt):
    """The times and Kp at the head of NOAA's text form of an OVATION run, never the grid."""
    out = {}
    for line in (txt or "").splitlines()[:30]:
        m = HEADER_RE.match(line)
        if m:
            out[m[1]] = m[2]
    return out


def keep_header(days, txt, open_gaps, now, touched):
    head = header_lines(txt)
    day = _day(days, now, touched)
    if not head or day is None:
        return
    kept = day.setdefault("solar_wind", {}).setdefault("ovation_headers", [])
    if any(h.get("Model_Run Time") == head.get("Model_Run Time") for h in kept):
        return
    kept.append({"read": iso(now), "open_gap_min": open_gaps, **head})


def summarise_wind(sw):
    for name in RTSW_KEYS:
        rec = sw.get(name)
        if not rec:
            continue
        miss = _minutes(rec["missing"])
        sw[f"{name}_gap_min"] = len(miss)
        sw[f"{name}_checked_min"] = len(_minutes(rec["checked"]))
        sw[f"{name}_gaps"] = _spans({m for a, b in _runs(miss) if b - a + 1 >= GAP_MIN for m in range(a, b + 1)})
    sw["note"] = (f"Minutes (UTC) with no active row carrying a solar wind speed (speed) or Bz (bz) in NOAA's 1-minute real-time "
                  f"solar wind files, of the minutes checked. Gaps of {GAP_MIN} minutes or more are listed, first and last "
                  "minute. ovation_headers: the head of NOAA's model run, kept when a gap was open.")


# ---- the geoelectric maps: one map -> its highest cell, percentiles and 5-degree blocks
def reduce_efield(doc, when, observatories=None):
    """One of NOAA's 0.5-degree maps (GeoJSON points with Ex north and Ey east in mV/km) -> a small record."""
    nr, nc = len(LAT_EDGES) - 1, len(LON_EDGES) - 1
    grid = [[None] * nc for _ in range(nr)]
    mags, top, flags = [], None, {}
    lats, lons = [], []
    for f in doc.get("features") or []:
        p = f.get("properties") or {}
        try:
            lon, lat = f["geometry"]["coordinates"][:2]
            m = math.hypot(float(p["Ex"]), float(p["Ey"]))
        except (KeyError, TypeError, ValueError):
            continue
        if not math.isfinite(m):
            continue
        mags.append(m)
        lats.append(lat)
        lons.append(lon)
        q = p.get("quality_flag")
        flags[str(q)] = flags.get(str(q), 0) + 1
        if top is None or m > top[0]:
            top = (m, lat, lon, p)
        i, j = math.ceil((lat - LAT_EDGES[0]) / 5) - 1, int((lon - LON_EDGES[0]) // 5)
        if 0 <= i < nr and 0 <= j < nc and (grid[i][j] is None or m > grid[i][j]):
            grid[i][j] = m
    if not mags:
        raise ValueError("no cells with Ex and Ey")
    mags.sort()
    n, p = len(mags), top[3]
    dist = p.get("distance_nearest_station")
    return {"map_time": iso(when), "observatories": observatories, "cells": n,
            "extent": {"lat": [min(lats), max(lats)], "lon": [min(lons), max(lons)]},
            "max": {"mv_km": round(top[0], 1), "lat": top[1], "lon": top[2], "ex_north": p.get("Ex"), "ey_east": p.get("Ey"),
                    "quality_flag": p.get("quality_flag"), "nearest_observatory_km": round(dist) if isinstance(dist, (int, float)) else None},
            "p99_mv_km": round(mags[min(n - 1, int(n * 0.99))], 1), "median_mv_km": round(mags[n // 2], 1),
            "quality_flags": flags,
            "grid": {"lat_edges": LAT_EDGES, "lon_edges": LON_EDGES, "max_mv_km": [[None if v is None else round(v, 1) for v in row] for row in grid]}}


def listed(doc):
    """NOAA's list of maps (not in time order) -> {time: (url, observatories)}."""
    out = {}
    for x in doc or []:
        m = NAME_RE.search(x.get("url") or "")
        if m:
            out[datetime.strptime(m[1], "%Y%m%dT%H%M%S").replace(tzinfo=UTC)] = (SWPC + x["url"], int(m[2]))
    return out


def storm_windows(cur, now):
    """Stretches to read every map for: 3 hours either side of each 3-hour window with Kp 5- or more, and the last 3
    hours while NOAA's 1-minute estimate is at that level. -> merged [(start, end)]."""
    spans = []
    for r in ((cur.get("indices") or {}).get("kp_3h") or []):
        if r.get("kp") is not None and r["kp"] >= STORM_KP - 1e-6:
            s = ts(r["start"])
            spans.append((s - STORM_PAD, s + timedelta(hours=3) + STORM_PAD))
    k1 = ((cur.get("scales") or {}).get("G") or {}).get("kp_estimated_now") or {}
    if k1.get("kp") is not None and k1["kp"] >= STORM_KP - 1e-6:
        spans.append((now - STORM_PAD, now + STORM_PAD))
    out = []
    for s, e in sorted(spans):
        if out and s <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], e))
        else:
            out.append((s, e))
    return out


# ---- the day files: what was read on each UTC day, kept between runs in the month's release
def new_day(day):
    return {"contract": CONTRACT, "file": "aurora and geoelectric field by day", "rev": DAY_REV, "day": day, "generated": None,
            "complete": False,
            "aurora": {"label": AURORA_LABEL, "kind": "model",
                       "hemispheric_power": {"columns": ["observation time (UTC)", "lead_min", "north_gw", "south_gw"], "rows": []},
                       "maps": []},
            "geoelectric": {"label": EFIELD_LABEL, "kind": "model", "unit": "mV/km", "storm_sampled": False,
                            "models": {k: {"columns": ["map time (UTC)", "max_mv_km", "lat", "lon", "p99_mv_km"], "samples": [],
                                           "grid": None} for k in MODELS}},
            "sources": ["swpc-ovation", "swpc-geoelectric"]}


def load_days(release_dir):
    days = {}
    for p in sorted(glob.glob(os.path.join(release_dir or "", f"*.{ASSET}.json"))):
        try:
            d = json.load(open(p, encoding="utf-8"))
            days[d["day"]] = d
        except Exception:  # noqa: BLE001
            pass
    return days


def _day(days, t, touched):
    d = t.strftime("%Y-%m-%d")
    if d not in days:
        days[d] = new_day(d)
    if days[d].get("complete"):
        return None                     # a finished day is never changed
    touched.add(d)
    return days[d]


def merge_hemi(days, rows, touched):
    for obs, fc, n, s in rows:
        day = _day(days, obs, touched)
        if day is None:
            continue
        hp = day["aurora"]["hemispheric_power"]
        key = obs.strftime("%H:%M")
        if not any(r[0] == key for r in hp["rows"]):
            hp["rows"].append([key, round((fc - obs).total_seconds() / 60), n, s])
            hp["rows"].sort()


def merge_map(days, red, touched):
    day = _day(days, ts(red["observation_time"]), touched)
    if day is None or any(m["observation_time"] == red["observation_time"] for m in day["aurora"]["maps"]):
        return
    day["aurora"]["maps"].append({
        "observation_time": red["observation_time"], "lead_min": red["lead_min"], "kp_fallback": red["kp_fallback"],
        **{h: {"max": red[h]["max"]["value"] if red[h]["max"] else None,
               **{f"reach_{t}": ([red[h][f"reach_{t}"]["lat"], red[h][f"reach_{t}"]["lon"]] if red[h][f"reach_{t}"] else None)
                  for t in THRESHOLDS}} for h in ("north", "south")}})
    day["aurora"]["maps"].sort(key=lambda m: m["observation_time"])


def merge_sample(days, key, rec, touched):
    when = ts(rec["map_time"])
    day = _day(days, when, touched)
    if day is None:
        return
    m = day["geoelectric"]["models"].setdefault(key, {"columns": ["map time (UTC)", "max_mv_km", "lat", "lon", "p99_mv_km"],
                                                     "samples": [], "grid": None})
    t = when.strftime("%H:%M:%S")
    if any(s[0] == t for s in m["samples"]):
        return
    m["samples"].append([t, rec["max"]["mv_km"], rec["max"]["lat"], rec["max"]["lon"], rec["p99_mv_km"]])
    m["samples"].sort()
    g = rec["grid"]["max_mv_km"]
    if m["grid"] is None:
        m["grid"] = {"lat_edges": LAT_EDGES, "lon_edges": LON_EDGES, "max_mv_km": [row[:] for row in g]}
    else:
        old = m["grid"]["max_mv_km"]
        m["grid"]["max_mv_km"] = [[b if a is None else a if b is None else max(a, b) for a, b in zip(ra, rb)] for ra, rb in zip(old, g)]


def summarise(day, now):
    """Fill a day's maxima from its rows, and close it once NOAA no longer lists any of its maps."""
    d0 = datetime.fromisoformat(day["day"]).replace(tzinfo=UTC)
    a, hp = day["aurora"], day["aurora"]["hemispheric_power"]
    for k, col in (("north", 2), ("south", 3)):
        best = max(hp["rows"], key=lambda r: r[col], default=None)
        hp[f"{k}_max"] = {"gw": best[col], "observation_time": f"{day['day']}T{best[0]}:00Z"} if best else None
    hp["kp_fallback_rows"] = sum(1 for r in hp["rows"] if r[1] < KP_FALLBACK_MIN)
    hp["rows_of"] = 288
    for h in ("north", "south"):
        for t in THRESHOLDS:
            got = [m for m in a["maps"] if m[h].get(f"reach_{t}")]
            best = min(got, key=lambda m: abs(m[h][f"reach_{t}"][0]), default=None)
            a[f"reach_{t}_{h}"] = ({"lat": best[h][f"reach_{t}"][0], "lon": best[h][f"reach_{t}"][1],
                                    "observation_time": best["observation_time"]} if best else None)
    a["maps_note"] = "One entry per run that read NOAA's map (NOAA makes one every 5 minutes): a reach is the nearest to the equator among the maps read."
    for k, m in day["geoelectric"]["models"].items():
        best = max(m["samples"], key=lambda s: s[1], default=None)
        m["max"] = {"mv_km": best[1], "lat": best[2], "lon": best[3], "map_time": f"{day['day']}T{best[0]}Z"} if best else None
        wide = max(m["samples"], key=lambda s: s[4], default=None)
        m["p99_max"] = {"mv_km": wide[4], "map_time": f"{day['day']}T{wide[0]}Z"} if wide else None
        m["maps"] = len(m["samples"])
        m["maps_of"] = 1440
    if "solar_wind" in day:
        summarise_wind(day["solar_wind"])
    day["generated"] = iso(now)
    day["complete"] = now >= d0 + timedelta(days=1) + DAY_CLOSES


def day_row(day):
    a, g = day["aurora"], day["geoelectric"]
    hp = a["hemispheric_power"]
    return {"day": day["day"], "complete": bool(day.get("complete")),
            "hp_north_max_gw": (hp.get("north_max") or {}).get("gw"), "hp_south_max_gw": (hp.get("south_max") or {}).get("gw"),
            "hp_rows": len(hp["rows"]), "aurora_maps": len(a["maps"]),
            "reach_10_north_lat": (a.get("reach_10_north") or {}).get("lat"), "reach_10_south_lat": (a.get("reach_10_south") or {}).get("lat"),
            "storm_sampled": bool(g.get("storm_sampled")),
            **{f"{k}_gap_min": (day.get("solar_wind") or {}).get(f"{k}_gap_min") for k in RTSW_KEYS},
            "e_max": {k: dict(m["max"], p99_max_mv_km=(m.get("p99_max") or {}).get("mv_km"), maps=m.get("maps")) if m.get("max") else None
                      for k, m in g["models"].items()}}


def by_episode(cur, days):
    """For each G episode in the file (same ids as "episodes"): the highest hemispheric power, the model oval's nearest
    approach to the equator and the highest modelled geoelectric field among what was read while it lasted."""
    aur, geo = [], []
    for ep in cur.get("episodes") or []:
        if ep.get("scale") != "G":
            continue
        s, e = ep["start"], ep.get("end") or cur["generated"]
        hp, maps, samp = [], [], {k: [] for k in MODELS}
        for d in sorted(days):
            if d < s[:10] or d > e[:10]:
                continue
            day = days[d]
            hp += [(f"{d}T{r[0]}:00Z", r[2], r[3]) for r in day["aurora"]["hemispheric_power"]["rows"] if s <= f"{d}T{r[0]}:00Z" < e]
            maps += [m for m in day["aurora"]["maps"] if s <= m["observation_time"] < e]
            for k in MODELS:
                samp[k] += [(f"{d}T{x[0]}Z", x[1], x[2], x[3], x[4]) for x in (day["geoelectric"]["models"].get(k) or {}).get("samples", [])
                            if s <= f"{d}T{x[0]}Z" < e]
        row = {"id": ep["id"], "start": s, "end": ep.get("end"), "hp_rows": len(hp), "maps": len(maps)}
        for name, col in (("north", 1), ("south", 2)):
            best = max(hp, key=lambda r: r[col], default=None)
            row[f"hp_{name}_max"] = {"gw": best[col], "observation_time": best[0]} if best else None
            got = [m for m in maps if m[name].get("reach_10")]
            near = min(got, key=lambda m: abs(m[name]["reach_10"][0]), default=None)
            row[f"reach_10_{name}"] = ({"lat": near[name]["reach_10"][0], "lon": near[name]["reach_10"][1],
                                        "observation_time": near["observation_time"]} if near else None)
        aur.append(row)
        grow = {"id": ep["id"], "start": s, "end": ep.get("end"), "models": {}}
        for k in MODELS:
            best = max(samp[k], key=lambda x: x[1], default=None)
            wide = max(samp[k], key=lambda x: x[4], default=None)
            grow["models"][k] = {"max": {"mv_km": best[1], "lat": best[2], "lon": best[3], "map_time": best[0]} if best else None,
                                 "p99_max": {"mv_km": wide[4], "map_time": wide[0]} if wide else None, "maps": len(samp[k])}
        geo.append(grow)
    return aur, geo


# ---- the two blocks of current.json
def aurora_block(red, hemi_rows, now, errors):
    out = {"label": AURORA_LABEL, "kind": "model", "credit": "NOAA Space Weather Prediction Center", "stale": True,
           "day_files": f"{SITE_URL}/data/swx/{SITE_DIR}/index.json"}
    if red and now - ts(red["observation_time"]) <= AURORA_STALE:
        out.update({"stale": False, "observation_time": red["observation_time"], "forecast_time": red["forecast_time"],
                    "lead_min": red["lead_min"], "kp_fallback": red["kp_fallback"],
                    "driver": "Kp, no lead time (NOAA's fallback when its solar wind input fails)" if red["kp_fallback"]
                    else "solar wind and interplanetary magnetic field measured at L1",
                    "kp_fallback_rule": KP_RULE, "value_note": AURORA_NOTE, "thresholds": list(THRESHOLDS),
                    "lon_start": -180, "lon_step": LON_STEP,
                    "edge_note": f"Each edge list has {360 // LON_STEP} values, one per {LON_STEP} degrees of longitude from "
                                 f"-180 eastward (the first covers -180 to -{180 - LON_STEP}): the latitude of the model cell at or "
                                 "above the threshold nearest the equator (equatorward) and nearest the pole (poleward), null "
                                 "where no cell reaches it.",
                    "north": red["north"], "south": red["south"]})
    elif red:
        errors.append(f"OVATION map is old (observation time {red['observation_time']})")
    last = hemi_rows[-1] if hemi_rows else None
    if last and now - last[0] <= AURORA_STALE:
        today = [r for r in hemi_rows if r[0].date() == last[0].date()]
        lead = round((last[1] - last[0]).total_seconds() / 60)
        out["hemispheric_power"] = {
            "north_gw": last[2], "south_gw": last[3], "observation_time": iso(last[0]), "forecast_time": iso(last[1]),
            "lead_min": lead, "kp_fallback": lead < KP_FALLBACK_MIN, "day": last[0].strftime("%Y-%m-%d"), "rows_today": len(today),
            "north_max_today": {"gw": max(today, key=lambda r: r[2])[2], "observation_time": iso(max(today, key=lambda r: r[2])[0])},
            "south_max_today": {"gw": max(today, key=lambda r: r[3])[3], "observation_time": iso(max(today, key=lambda r: r[3])[0])},
            "note": HP_NOTE}
        if "kp_fallback" not in out:
            out["kp_fallback_rule"] = KP_RULE
    return out


def near(lat, lon):
    """Words for a cell's place ("near Fort Smith, Canada"), by the rule the jamming areas use; None when it can't be
    named. A town carries its country: the list gives names only, and some stand for two towns."""
    try:
        import area_names
        with open(area_names.PLACES, encoding="utf-8") as f:
            places = json.load(f).get("places", [])
        words = area_names.where(places, lat, lon, point=True)
        _, at, kind = area_names.area(places, lat, lon, point=True)
        country = area_names.plain_country(area_names._place_country(at[0], at[1])) if words and kind == "place" and at else None
        return f"{words}, {country}" if country else words
    except Exception as e:  # noqa: BLE001  (a name is a convenience: the value stands without it)
        print(f"swx_ground: no place name for {lat}, {lon}: {str(e)[:100]}")
        return None


def efield_block(now, latest, days, windows, stats, errors):
    models = {}
    since = iso(now - timedelta(hours=24))
    for k, spec in MODELS.items():
        m = {"name": spec["name"], "covers": spec["covers"], "method": spec["method"], "stale": True}
        rec = latest.get(k)
        if rec and now - ts(rec["map_time"]) <= EFIELD_STALE:
            m.update(rec, stale=False)
            m["max"] = {**rec["max"], "near": near(rec["max"]["lat"], rec["max"]["lon"])}
        elif rec:
            errors.append(f"{spec['name']}: newest map is old ({rec['map_time']})")
        got = [(f"{d}T{s[0]}Z", s) for d in sorted(days) for s in (days[d]["geoelectric"]["models"].get(k) or {}).get("samples", [])]
        got = [(t, s) for t, s in got if t >= since]
        best = max(got, key=lambda x: x[1][1], default=None)
        m["max_24h"] = {"mv_km": best[1][1], "lat": best[1][2], "lon": best[1][3], "near": near(best[1][2], best[1][3]),
                        "map_time": best[0], "maps": len(got),
                        "p99_max_mv_km": max(s[4] for _, s in got)} if best else None
        models[k] = m
    return {"label": EFIELD_LABEL, "kind": "model", "unit": "mV/km", "credit": EFIELD_CREDIT, "caution": EFIELD_CAUTION,
            "coverage_note": EFIELD_COVER, "how_to_read": EFIELD_READ,
            "observatories_note": "observatories is the number in the name of NOAA's map file, read as the count of magnetic "
                                  "observatories that fed that map (NOAA's daily files carry such a count as nobs).",
            "grid_note": "grid.max_mv_km has one row per 5 degrees of latitude from south to north (lat_edges) and one value per "
                         "5 degrees of longitude from west to east (lon_edges): the highest cell with lower edge < latitude <= "
                         "upper edge and west edge <= longitude < east edge. null: the model has no cell there.",
            "stale": all(m["stale"] for m in models.values()),
            "sampling": {"storm": bool(windows), "windows": [{"start": iso(s), "end": iso(e)} for s, e in windows],
                         "rule": SAMPLING_RULE, **stats},
            "models": models, "day_files": f"{SITE_URL}/data/swx/{SITE_DIR}/index.json"}


# ---- one run
def read_storm_maps(lists, windows, days, now, touched, getter=fetch, budget=BUDGET_S, cap=MAX_STORM_MAPS):
    """Read the listed maps inside the storm windows that are not on file yet: 5-minute marks first, newest first."""
    todo = []
    for k, avail in lists.items():
        have = {f"{d}T{s[0]}Z" for d in days for s in (days[d]["geoelectric"]["models"].get(k) or {}).get("samples", [])}
        for when, (url, nobs) in avail.items():
            if (days.get(when.strftime("%Y-%m-%d")) or {}).get("complete"):
                continue                # a finished day takes no more maps
            if iso(when) not in have and any(s <= when <= e for s, e in windows):
                todo.append((0 if when.minute % 5 == 0 else 1, -when.timestamp(), k, when, url, nobs))
    todo.sort()
    left, done, t0 = len(todo), 0, time.monotonic()

    def one(item):
        _, _, k, when, url, nobs = item
        return k, reduce_efield(json.loads(getter(url)), when, nobs)
    with concurrent.futures.ThreadPoolExecutor(6) as ex:
        for i in range(0, min(len(todo), cap), 12):
            if time.monotonic() - t0 > budget:
                break
            for fut in [ex.submit(one, it) for it in todo[i:i + 12]]:
                try:
                    k, rec = fut.result()
                    merge_sample(days, k, rec, touched)
                    done += 1
                except Exception:  # noqa: BLE001
                    pass
    return {"maps_this_run": done, "maps_left": left - done}


def upload(release_dir, names):
    for name in names:
        tag = f"swx-data-{name[:7]}"
        try:
            if subprocess.run(["gh", "release", "view", tag, "-R", REPO], capture_output=True).returncode != 0:
                subprocess.run(["gh", "release", "create", tag, "-R", REPO, "--title", f"Space weather day files {name[:7]}",
                                "--notes", "Space weather day files.", "--latest=false"], check=True, capture_output=True)
            subprocess.run(["gh", "release", "upload", tag, os.path.join(release_dir, name), "-R", REPO, "--clobber"],
                           check=True, capture_output=True)
        except Exception as e:  # noqa: BLE001
            print(f"::warning::swx_ground: {name} not uploaded: {e}")


def write_site(site_dir, days, generated):
    out = os.path.join(site_dir, "data", "swx", SITE_DIR)
    os.makedirs(out, exist_ok=True)
    for d, rec in days.items():
        json.dump(rec, open(os.path.join(out, f"{d}.json"), "w", encoding="utf-8", newline="\n"), separators=(",", ":"))
    index = {"contract": CONTRACT, "generated": generated,
             "note": "One row per UTC day of what was read: NOAA's OVATION aurora model (hemispheric power, the model oval's "
                     "nearest approach to the equator at value 10) and NOAA's modelled geoelectric field (highest cell of the "
                     "maps read, by model). Both are model outputs. Day files: <day>.json beside this file.",
             "days": [day_row(days[d]) for d in sorted(days)]}
    json.dump(index, open(os.path.join(out, "index.json"), "w", encoding="utf-8", newline="\n"), separators=(",", ":"))
    return out


def add(cur, release_dir, site_dir, now, do_upload=False, offline=False, getter=fetch, wind=None, mag=None):
    """Add "aurora" and "geoelectric" to the current file, and write the day files. Never raises."""
    if offline:
        return None
    try:
        return _add(cur, release_dir, site_dir, now, do_upload, getter, wind, mag)
    except Exception as e:  # noqa: BLE001
        print(f"::warning::swx_ground: aurora and geoelectric field not added: {str(e)[:200]}")
        return None


def _add(cur, release_dir, site_dir, now, do_upload, source, wind=None, mag=None):
    days, touched = load_days(release_dir), set()
    t_end = time.monotonic() + NET_BUDGET_S

    def getter(url):                     # one try each; a slow or missing NOAA server cannot hold the deploy up
        left = t_end - time.monotonic()
        if left < 1:
            raise RuntimeError("time budget used")
        return source(url, timeout=min(8, left), tries=1)
    a_err, g_err = [], []
    red, hemi_rows = None, []
    try:
        red = reduce_ovation(json.loads(getter(OVATION_URL)))
        merge_map(days, red, touched)
    except Exception as e:  # noqa: BLE001
        a_err.append(f"OVATION map not read: {str(e)[:120]}")
    try:
        hemi_rows = parse_hemi(getter(HEMI_URL).decode("utf-8", "replace"))
        merge_hemi(days, hemi_rows, touched)
    except Exception as e:  # noqa: BLE001
        a_err.append(f"hemispheric power not read: {str(e)[:120]}")
    try:
        open_gaps = merge_wind(days, wind, mag, now, touched)
        if open_gaps:
            keep_header(days, getter(OVATION_TXT_URL).decode("utf-8", "replace"), open_gaps, now, touched)
    except Exception as e:  # noqa: BLE001  (a record for later reading: the aurora block stands without it)
        print(f"swx_ground: solar wind gaps not recorded: {str(e)[:120]}")
    lists, latest = {}, {}
    for k, spec in MODELS.items():
        try:
            lists[k] = listed(json.loads(getter(spec["list"])))
            when = max(lists[k])
            url, nobs = lists[k][when]
            latest[k] = reduce_efield(json.loads(getter(url)), when, nobs)
            merge_sample(days, k, latest[k], touched)
        except Exception as e:  # noqa: BLE001
            g_err.append(f"{spec['name']} not read: {str(e)[:120]}")
    windows = storm_windows(cur, now)
    stats = {"maps_this_run": 0, "maps_left": 0}
    if windows and lists:
        stats = read_storm_maps(lists, windows, days, now, touched, getter, min(BUDGET_S, max(0, t_end - time.monotonic() - 2)))
        for d in touched:
            if any(s.strftime("%Y-%m-%d") <= d <= e.strftime("%Y-%m-%d") for s, e in windows):
                days[d]["geoelectric"]["storm_sampled"] = True
    for d in sorted(days):
        if d in touched or not days[d].get("complete"):
            was = days[d].get("complete")
            summarise(days[d], now)
            if days[d]["complete"] and not was:
                touched.add(d)
    cur["aurora"] = aurora_block(red, hemi_rows, now, a_err)
    cur["geoelectric"] = efield_block(now, latest, days, windows, stats, g_err)
    aur_ep, geo_ep = by_episode(cur, days)
    cur["aurora"]["episodes"] = aur_ep
    cur["geoelectric"]["episodes"] = geo_ep
    cur["aurora"]["episodes_note"] = cur["geoelectric"]["episodes_note"] = (
        "One entry per G episode in this file's episodes list, under the same id: the highest among what was read while the "
        "episode lasted (hp_rows, maps say how much that was). Empty when the last 7 days have no G episode.")
    cur.setdefault("sources", []).extend([
        {"id": "swpc-ovation", "publisher": "NOAA Space Weather Prediction Center (OVATION Prime aurora model)", "kind": "model",
         "licence": "US Government work, public domain", "credit": "NOAA Space Weather Prediction Center",
         "url": "https://www.swpc.noaa.gov/products/aurora-30-minute-forecast", "fetched": iso(now) if red or hemi_rows else None,
         "stale": bool(cur["aurora"]["stale"] or "hemispheric_power" not in cur["aurora"]), "error": "; ".join(a_err) or None},
        {"id": "swpc-geoelectric", "publisher": "NOAA Space Weather Prediction Center with Natural Resources Canada, USGS and "
         "NASA CCMC (geoelectric field models)", "kind": "model",
         "licence": "US Government work, public domain; inputs credited as NOAA credits them", "credit": EFIELD_CREDIT,
         "url": "https://www.swpc.noaa.gov/products/geoelectric-field-models-1-minute", "fetched": iso(now) if latest else None,
         "stale": bool(cur["geoelectric"]["stale"]), "error": "; ".join(g_err) or None}])
    names = []
    if release_dir:
        os.makedirs(release_dir, exist_ok=True)
        for d in sorted(touched):
            names.append(f"{d}.{ASSET}.json")
            json.dump(days[d], open(os.path.join(release_dir, names[-1]), "w", encoding="utf-8", newline="\n"), separators=(",", ":"))
    out = write_site(site_dir, days, iso(now))
    if do_upload and names:
        upload(release_dir, names)
    hp = cur["aurora"].get("hemispheric_power") or {}
    print(f"swx_ground: {out}; hemispheric power N {hp.get('north_gw')} S {hp.get('south_gw')} GW; "
          f"{'storm sampling, ' if windows else ''}{stats['maps_this_run']} storm maps read, {stats['maps_left']} left"
          + (f"; problems: {'; '.join(a_err + g_err)}" if a_err or g_err else ""))
    return out
