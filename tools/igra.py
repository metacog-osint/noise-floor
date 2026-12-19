#!/usr/bin/env python3
"""igra.py: radiosonde history from NOAA NCEI's IGRA2 -> per-station GNSS wind-loss records and monthly summaries.

A Vaisala RS41 radiosonde measures wind from its own GNSS fix, while temperature and pressure come from its sensors.
When the GNSS fix is lost, the winds stop but the temperature keeps coming. IGRA2 (the Integrated Global Radiosonde
Archive v2) holds every station's reported soundings, so it shows, station by station and month by month, how often
winds stopped below the temperature top, and when that began. Method, station mapping and limits:
docs/validation/igra-wind-loss.md.

Limits, named on every output (LIMITS):
  - IGRA2's soundings do not say how winds were measured. Each station's wind_finding comes from
    registry/igra_windfinding.json (tools/oscar_windfinding.py: the tracking technique its soundings reported in BUFR
    on the days named) or, where that is missing, from the sonde model it flew (registry/igra_sonde_history.json,
    tools/igra_sonde_history.py; "from": "sonde").
    Stations that track winds by radar or radio theodolite (most of Russia) show no GNSS effect, so a clean record
    there says nothing about interference; radar also loses balloons at long range, which looks like wind loss.
  - Lost winds depend on the sonde. The RS41 variants that take pressure from GPS height stop reporting when GPS
    fails, so their soundings end early instead and lost winds hardly ever show (sonde.gps_pressure). A change of
    sonde (sonde.changes) can move the share by itself.
  - IGRA2 has no position per level (the header carries the station's position only), so it cannot show spoofing.
  - It runs about 5-6 days behind (files are rebuilt daily from GTS messages), so it is history and baseline, never
    the daily.

Steps:
  1. Stations. The radiosonde watch sites in registry/sonde_sites.json, mapped to IGRA2 ids (the WMO-based id whose
     last five digits are the site's WMO number), plus every station still reporting (last year 2025 or later) in the
     region groups (REGIONS: Russia including Kaliningrad, Belarus, Iran, the Gulf states, Israel, Cyprus, Turkey).
  2. Fetch. For each station, the period-of-record zip (access/data-por/<ID>-data.txt.zip) and this year's zip
     (access/data-y2d/<ID>-data-beg<YEAR>.txt.zip), one at a time with a pause, a User-Agent naming the project, into
     a cache outside git (default data/igra_cache, gitignored). A cached file younger than --max-age-h is reused.
  3. Per sounding from --since (default 2018): the highest level with a wind (wind top), the highest with a
     temperature (temperature top), and the levels with a temperature but no wind. Height is the reported
     geopotential height, else interpolated in log pressure between levels that have one, else ISA.
       lost   wind stops at least LOSS_MIN_M below the temperature top, with at least LOSS_MIN_LEVELS levels above the
              wind top carrying a temperature and no wind
       gap    winds missing over at least GAP_MIN_M inside the sounding (between two wind levels), with a standard
              pressure level in the gap carrying a temperature and no wind (a fix lost and regained)
       stop   the temperature top is exactly 100 hPa (STOP_P), where a TEMP message's first part ends
       low    the temperature stops under MIN_TEMP_TOP_M but above LOW_MIN_M: kept for the cut count only, never in
              the soundings the other measures count
     Written to <out>/stations/<ID>.json (one compact row per sounding).
  4. Summary <out>/summary.json: per station and month, soundings, the share lost, the share with a gap, the median
     wind top and temperature top (km); the station's baseline share (BASELINE_YEARS) and the first month the share
     rose clear of it (ONSET_* rule).
     Lost or cut short ("affected"), which reads the same whatever the sonde does when GPS fails:
       cut       not lost, and either short (under SHORT_FRAC of the station's usual top for the calendar month)
                 without being a 100 hPa stop, or low
       affected  lost + cut, over n_all = soundings + low ones
     Not given for stations that track winds by radar or radio theodolite. A balloon that bursts early counts as cut
     too, so it is read against the station's own baseline.
  5. Compare (--compare START:END): IGRA2 soundings against Noisefloor's SondeHub day files (<day>.sonde.json,
     release sonde-data) by station and nominal sounding, written to <out>/compare-<START>_<END>.json.
  6. Public file <out>/igra-summary.json (public_summary()): the summary with lost winds, inside gaps and the lost or
     cut short share. The plain short count is left out (it mixes in reporting stops), and so is the comparison (it derives from
     SondeHub's CC BY-SA data, while this file derives from public-domain data only). --upload puts it in the release
     igra-data.

Weekly refresh (.github/workflows/igra.yml): a full run with --upload. Quick run by hand (--update): each station's
rows from an earlier run (<out>/stations/) for the years before this one, and this year's soundings from a fresh
current-year file only, so it reads about 70 MB instead of 3.7 GB. A station with no earlier file is fetched whole. The
years before this one are made again only by a full run, which picks up late soundings and corrections.

  python tools/igra.py [--stations watch,regions | ID,ID...] [--since 2018] [--cache DIR] [--out DIR]
                       [--offline] [--max-age-h 20] [--compare 2026-12-08:2026-12-14] [--sonde DIR] [--rebuild]
                       [--update] [--upload] [--once-a-day]

Credit: NOAA NCEI, Integrated Global Radiosonde Archive (IGRA) v2. NOAA data are public domain in the US.
Standard library only.
"""
import argparse
import io
import json
import math
import os
import statistics
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile
from datetime import date, datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = "https://www.ncei.noaa.gov/data/integrated-global-radiosonde-archive"
STATION_LIST = f"{BASE}/doc/igra2-station-list.txt"
REPO = "metacog-osint/noise-floor"
SONDE_RELEASE = f"https://github.com/{REPO}/releases/download/sonde-data"
UA = "noisefloor-igra/1.0 (+https://github.com/metacog-osint/noise-floor)"
VERSION = "igra-2"        # station files from igra-1 have no stop or low soundings
PAUSE_S = 2.0
CREDIT = "NOAA NCEI, Integrated Global Radiosonde Archive (IGRA) v2"
LICENCE = "Public domain (US Government work, NOAA NCEI); credit NOAA NCEI, Integrated Global Radiosonde Archive (IGRA) v2"
METHOD = "tools/igra.py; docs/validation/igra-wind-loss.md"
WINDFINDING = os.path.join(ROOT, "registry", "igra_windfinding.json")
SONDE_HISTORY = os.path.join(ROOT, "registry", "igra_sonde_history.json")
LIMITS = [
    "IGRA2's soundings do not say how winds were measured. Each station's wind_finding (gnss, radar, radiotheodolite, "
    "mixed or unknown) is the tracking technique its soundings reported in BUFR on the days named (from: bufr), or is "
    "inferred from the sonde model it flew over the year named (from: sonde). Stations tracked by radar or radio "
    "theodolite (most of Russia) show no GNSS effect, so a clean record there says nothing about GNSS interference; "
    "radar also loses balloons at long range, which looks like wind loss.",
    "Lost winds depend on the sonde. Vaisala RS41 variants that take their pressure from GPS height (sonde."
    "gps_pressure) stop reporting when GPS fails, so the sounding ends early and lost winds hardly ever show: a low "
    "lost share there says little about interference; read share_affected instead. A change of sonde (sonde.changes, to 31 Dec 2025) can move the share "
    "with no change in interference.",
    "Winds stopping while temperature continues is what a lost GNSS fix looks like on a GNSS-wind sonde (RS41), but "
    "other faults look the same; read it against the station's own earlier years.",
    "Lost or cut short (share_affected) counts soundings whose winds stopped early and soundings whose whole report "
    "ended early, so it compares stations flying different sondes. Ending early has other causes: an early burst, a "
    "bad batch, a reporting change. Soundings that end exactly at 100 hPa are left out as a reporting stop. A rise "
    "alone does not show interference. Not given for radar stations.",
    "A short sounding (temperature top well under the station's usual) is mostly a reporting matter, not the flight: "
    "several stations send only part of each sounding (Tallinn to about 6 km, Sofia's temperatures to 100 hPa), so "
    "short is listed for reading against the station's own record, never as a GNSS measure.",
    "IGRA2 has no position per level, so it cannot show spoofing.",
    "IGRA2 runs about 5-6 days behind; it is history and baseline, not a daily feed.",
]

# Public file (step 6)
PUBLIC_NAME = "igra-summary.json"
PUBLIC_VERSION = "igra-summary-1"
PUBLIC_LICENCE = ("Derived from public-domain data (US Government work, NOAA NCEI); the source sets no restriction. "
                  "Credit: NOAA NCEI, Integrated Global Radiosonde Archive (IGRA) v2, processed by Noisefloor. "
                  "A wind_finding with from: bufr, and sonde.gps_pressure, derive from Deutscher Wetterdienst (DWD) "
                  "open data, CC BY 4.0.")
PUBLIC_METHOD = ("https://github.com/metacog-osint/noise-floor/blob/main/docs/validation/igra-wind-loss.md; "
                 "code https://github.com/metacog-osint/noise-floor/blob/main/tools/igra.py")
PUBLIC_LIMITS = [x for x in LIMITS if not x.startswith("A short sounding")] + [
    "Counts of all short soundings are not in this file: many stations send only part of each sounding."]
PUBLIC_MONTH = ("month", "n", "lost", "share_lost", "gap", "share_gap", "median_wind_top_km", "median_temp_top_km",
                "n_all", "cut", "share_affected")
PUBLIC_STATION = ("id", "name", "lat", "lon", "groups", "site", "record", "soundings", "first", "last",
                  "wind_finding", "sonde")
PUBLIC_THRESHOLDS = ("loss_min_m", "loss_min_levels", "gap_min_m", "min_temp_top_m", "baseline_years", "onset_min_n",
                     "onset_rise", "onset_hold", "short_frac", "low_min_m", "stop_hpa")
TAG = "igra-data"
TITLE = "Radiosonde wind-loss history (IGRA2)"
NOTES = ("Noisefloor's history of radiosonde winds lost while temperature continues (the footprint of a GNSS-wind "
         "sonde losing or distrusting its GNSS fix), per station and month from 2018, from NOAA NCEI's Integrated "
         "Global Radiosonde Archive v2 (IGRA2). File: " + PUBLIC_NAME + ". Credit: NOAA NCEI, Integrated Global "
         "Radiosonde Archive (IGRA) v2, processed by Noisefloor. Source data are public domain (US Government work). "
         "Stations that track winds by radar show no GNSS effect, so a clean record there says nothing about "
         "interference; each station's wind_finding says how it tracks winds (from Deutscher "
         "Wetterdienst (DWD) open data, CC BY 4.0, or the sonde model in NCEI's station history). Method and limits: "
         "docs/validation/igra-wind-loss.md.")

# Region groups: IGRA2 ids start with the FIPS country code
REGIONS = {
    "russia": ["RS"], "belarus": ["BO"], "iran": ["IR"],
    "gulf": ["SA", "QA", "AE", "BA", "KU", "MU", "IZ"],
    "israel": ["IS"], "cyprus": ["CY"], "turkey": ["TU"],
}
ACTIVE_FROM = 2025         # a region station counts when its record runs to this year or later

# Thresholds
LOSS_MIN_M = 2000          # wind top at least this far below the temperature top
LOSS_MIN_LEVELS = 2        # levels above the wind top with a temperature and no wind
GAP_MIN_M = 3000           # an inside gap in the winds at least this deep
MIN_TEMP_TOP_M = 5000      # soundings whose temperature stops below this are left out (failed or partial reports)
LOW_MIN_M = 500            # ... but down to this they count as cut short (below it: wind-only or surface reports)
STOP_P = 10000             # Pa: a temperature top exactly here is a reporting stop (TEMP parts A and B), not a cut
CUT_MIN_BASE_MONTHS = 6    # calendar months with a baseline before the others are filled in, for cut only
AFFECTED_MIN_BASE_N = 100  # baseline soundings needed for a lost-or-cut baseline
AFFECTED_MAX_BASE = 0.5    # a baseline share over this is a station habit: no onset is given
SHORT_FRAC = 0.7           # short: temperature top under this fraction of the station's baseline median for the month
SHORT_MIN_BASE_N = 10      # baseline soundings a calendar month needs before short is judged
BASELINE_YEARS = (2018, 2021)
ONSET_MIN_N = 15           # soundings a month needs to count
ONSET_RISE = 0.20          # share above the baseline share
ONSET_HOLD = (2, 3)        # and again in at least 2 of the next 3 counted months
STD_P = {100000, 92500, 85000, 70000, 50000, 40000, 30000, 25000, 20000, 15000, 10000, 7000, 5000, 3000, 2000, 1000,
         700, 500, 300, 200, 100}
MISSING = (-9999, -8888)

ISA = [(0, 288.15, -0.0065, 1013.25), (11000, 216.65, 0.0, 226.321), (20000, 216.65, 0.001, 54.7489),
       (32000, 228.65, 0.0028, 8.68019), (47000, 270.65, 0.0, 1.10906)]
G, R = 9.80665, 287.053


def isa_alt(p_hpa):
    """ISA altitude (m) for a pressure in hPa."""
    for h0, t0, lapse, p0 in reversed(ISA):
        if p_hpa <= p0:
            break
    if lapse == 0:
        return h0 - R * t0 / G * math.log(p_hpa / p0)
    return h0 + t0 / lapse * ((p_hpa / p0) ** (-lapse * R / G) - 1)


# ---------------------------------------------------------------------------------------------------------------- #
# Stations
# ---------------------------------------------------------------------------------------------------------------- #

def parse_station_list(text):
    """igra2-station-list.txt -> list of {id, lat, lon, elev, name, first, last, n}."""
    out = []
    for line in text.splitlines():
        if len(line) < 81 or not line[:11].strip():
            continue
        try:
            out.append({"id": line[0:11], "lat": float(line[12:20]), "lon": float(line[21:30]),
                        "elev": float(line[31:37]), "name": line[41:71].strip(), "first": int(line[72:76]),
                        "last": int(line[77:81]), "n": int(line[82:88] or 0)})
        except ValueError:
            continue
    return out


def map_sites(sites, stations):
    """Watch sites (WMO ids) -> IGRA2 ids: the WMO-based id (third letter M) ending in the five-digit WMO number; of
    several, the one reporting most recently. Returns ({site_id: station}, [unmapped site ids])."""
    by_wmo = {}
    for s in stations:
        if s["id"][2] == "M":
            by_wmo.setdefault(s["id"][-5:], []).append(s)
    mapped, unmapped = {}, []
    for site in sites:
        sid = str(site["id"])
        if not sid.isdigit():
            unmapped.append(sid)
            continue
        cands = by_wmo.get(sid.zfill(5), [])
        if not cands:
            unmapped.append(sid)
            continue
        mapped[sid] = max(cands, key=lambda s: (s["last"], s["n"]))
    return mapped, unmapped


def region_stations(stations, groups=None, active_from=ACTIVE_FROM):
    """Stations still reporting in the region groups -> {id: (group, station)}."""
    out = {}
    for g, prefixes in REGIONS.items():
        if groups and g not in groups:
            continue
        for s in stations:
            if s["id"][:2] in prefixes and s["last"] >= active_from:
                out[s["id"]] = (g, s)
    return out


# ---------------------------------------------------------------------------------------------------------------- #
# Fetch
# ---------------------------------------------------------------------------------------------------------------- #

def get(url, timeout=120):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def cached(url, path, max_age_h, offline=False, fetch=get, pause=PAUSE_S):
    """The file at path, fetched from url first unless it is younger than max_age_h. None when missing (404, or
    offline with no copy)."""
    fresh = os.path.exists(path) and (time.time() - os.path.getmtime(path)) < max_age_h * 3600
    if fresh or (offline and os.path.exists(path)):
        return path
    if offline:
        return None
    try:
        data = fetch(url)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return path if os.path.exists(path) else None
        raise
    finally:
        if pause:
            time.sleep(pause)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".part"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)
    return path


def station_files(sid, cache, year, max_age_h, offline=False, fetch=get, pause=PAUSE_S):
    """Period-of-record and current-year zips for one station (paths that exist, in that order)."""
    out = []
    por = cached(f"{BASE}/access/data-por/{sid}-data.txt.zip", os.path.join(cache, "por", f"{sid}-data.txt.zip"),
                 max_age_h, offline, fetch, pause)
    if por:
        out.append(por)
    y2d = cached(f"{BASE}/access/data-y2d/{sid}-data-beg{year}.txt.zip",
                 os.path.join(cache, "y2d", f"{sid}-data-beg{year}.txt.zip"), max_age_h, offline, fetch, pause)
    if y2d:
        out.append(y2d)
    return out


# ---------------------------------------------------------------------------------------------------------------- #
# Parse
# ---------------------------------------------------------------------------------------------------------------- #

def _int(s):
    s = s.strip()
    return int(s) if s and s.lstrip("-").isdigit() else -9999


def parse_header(line):
    return {"id": line[1:12], "year": int(line[13:17]), "month": int(line[18:20]), "day": int(line[21:23]),
            "hour": int(line[24:26]), "reltime": line[27:31].strip(), "numlev": int(line[32:36]),
            "src": (line[37:45].strip() or line[46:54].strip())}


def parse_level(line):
    """One data record -> dict; values in their file units (Pa, m, tenths), MISSING kept."""
    line = line.ljust(51)
    return {"t1": _int(line[0]), "t2": _int(line[1]), "etime": _int(line[3:8]), "p": _int(line[9:15]),
            "z": _int(line[16:21]), "temp": _int(line[22:27]), "wdir": _int(line[40:45]), "wspd": _int(line[46:51])}


def iter_soundings(lines, since_year=None):
    """(header, [levels]) per sounding; soundings before since_year are skipped without parsing their levels."""
    head, levels, keep = None, [], False
    for line in lines:
        if line.startswith("#"):
            if head is not None and keep:
                yield head, levels
            head = parse_header(line)
            keep = since_year is None or head["year"] >= since_year
            levels = []
        elif keep and line.strip():
            levels.append(parse_level(line))
    if head is not None and keep:
        yield head, levels


def read_zip(path, since_year=None):
    with zipfile.ZipFile(path) as z:
        name = z.namelist()[0]
        with z.open(name) as raw:
            yield from iter_soundings(io.TextIOWrapper(raw, encoding="latin-1"), since_year)


def heights(levels):
    """Height (m) per level: reported geopotential height, else log-pressure interpolation between levels that have
    one, else ISA from pressure; None when neither is known."""
    known = [(math.log(lv["p"]), lv["z"]) for lv in levels if lv["p"] > 0 and lv["z"] not in MISSING]
    known.sort()
    out = []
    for lv in levels:
        if lv["z"] not in MISSING:
            out.append(float(lv["z"]))
            continue
        if lv["p"] <= 0:
            out.append(None)
            continue
        lp = math.log(lv["p"])
        lo = max((k for k in known if k[0] <= lp), default=None)
        hi = min((k for k in known if k[0] >= lp), default=None)
        if lo and hi and hi[0] > lo[0]:
            f = (lp - lo[0]) / (hi[0] - lo[0])
            out.append(lo[1] + f * (hi[1] - lo[1]))
        elif lo and hi:
            out.append(float(lo[1]))
        else:
            z = isa_alt(lv["p"] / 100.0)
            # shift ISA by the offset at the nearest known level, if any
            near = lo or hi
            if near:
                z += near[1] - isa_alt(math.exp(near[0]) / 100.0)
            out.append(z)
    return out


def _minutes(etime):
    if etime in MISSING or etime < 0:
        return None
    return round(etime // 100 + (etime % 100) / 60.0, 1)


def analyse(head, levels):
    """One sounding -> compact row, or None when it has no usable temperature profile. A low sounding (temperature top
    between LOW_MIN_M and MIN_TEMP_TOP_M) gives a short row with "low": True."""
    zs = heights(levels)
    rows = []
    for lv, z in zip(levels, zs):
        if z is None:
            continue
        has_t = lv["temp"] not in MISSING
        has_w = lv["wspd"] not in MISSING and lv["wdir"] not in MISSING
        rows.append((z, lv, has_t, has_w))
    rows.sort(key=lambda r: r[0])
    temps = [r for r in rows if r[2]]
    if not temps:
        return None
    tt = temps[-1][0]
    when = f"{head['year']:04d}-{head['month']:02d}-{head['day']:02d}T{head['hour']:02d}"
    if tt < MIN_TEMP_TOP_M:
        if tt < LOW_MIN_M or temps[-1][1]["p"] <= 0:
            return None
        return {"t": when, "tt": round(tt), "lost": False, "low": True}
    winds = [r for r in rows if r[3]]
    wt = winds[-1][0] if winds else None
    wt_lv = winds[-1][1] if winds else None
    above = [r for r in rows if r[2] and not r[3] and (wt is None or r[0] > wt)]
    lost = (wt is None or tt - wt >= LOSS_MIN_M) and len(above) >= LOSS_MIN_LEVELS
    # inside gaps: between consecutive wind levels
    gap = None
    for a, b in zip(winds, winds[1:]):
        depth = b[0] - a[0]
        if depth < GAP_MIN_M:
            continue
        inside = [r for r in rows if a[0] < r[0] < b[0] and r[2] and not r[3]]
        if any(r[1]["p"] in STD_P for r in inside) and (gap is None or depth > gap[1] - gap[0]):
            gap = [round(a[0]), round(b[0])]
    qa = sum(1 for r in rows if r[2] and r[1]["wspd"] == -8888)
    nw = sorted({r[1]["p"] // 100 for r in rows if r[2] and not r[3] and r[1]["p"] in STD_P
                 and r[1]["p"] >= 1000 and (wt is None or r[0] > wt or (gap and gap[0] < r[0] < gap[1]))},
                reverse=True)
    out = {"t": when, "wt": round(wt) if wt is not None else None, "tt": round(tt), "lost": lost}
    if temps[-1][1]["p"] == STOP_P:
        out["stop"] = True
    if wt_lv is not None and wt_lv["p"] > 0:
        out["wp"] = round(wt_lv["p"] / 100.0, 1)
    m = _minutes(wt_lv["etime"]) if wt_lv is not None else None
    if m is not None:
        out["wtm"] = m
    if gap:
        out["gap"] = gap
    if nw:
        out["nw"] = nw
    if qa:
        out["qa"] = qa
    return out


def station_rows(paths, since_year):
    """Rows for one station from its zips; a later file (current year) replaces the same sounding from an earlier one."""
    rows = {}
    for path in paths:
        for head, levels in read_zip(path, since_year):
            r = analyse(head, levels)
            if r:
                key = (r["t"], head["reltime"])
                rows[key] = r
    return [rows[k] for k in sorted(rows)]


# ---------------------------------------------------------------------------------------------------------------- #
# Summaries
# ---------------------------------------------------------------------------------------------------------------- #

def base_tops(rows, years=BASELINE_YEARS, min_n=SHORT_MIN_BASE_N):
    """Median temperature top (m) per calendar month (1-12) over the baseline years; months with too few left out."""
    by = {}
    for r in rows:
        if years[0] <= int(r["t"][:4]) <= years[1] and not r.get("low"):
            by.setdefault(int(r["t"][5:7]), []).append(r["tt"])
    return {m: statistics.median(v) for m, v in by.items() if len(v) >= min_n}


def is_short(row, tops, frac=SHORT_FRAC):
    """Temperature top under frac of the station's baseline median for the calendar month (None: no baseline)."""
    b = tops.get(int(row["t"][5:7]))
    return None if b is None else row["tt"] < frac * b


def filled_tops(tops, min_months=CUT_MIN_BASE_MONTHS):
    """base_tops() with each missing calendar month given the median of the others, when at least min_months have one
    (a record that begins partway through the baseline years). Used for cut only."""
    if len(tops) < min_months:
        return tops
    return {m: tops.get(m, statistics.median(tops.values())) for m in range(1, 13)}


def is_cut(row, tops):
    """The report ended early with its winds still on: low, or short and not at the 100 hPa stop (None: no baseline)."""
    sh = is_short(row, tops)
    if sh is None:
        return None
    return not row["lost"] and bool(row.get("low") or (sh and not row.get("stop")))


def monthly(rows, tops=None):
    """Per month: n, lost, gap, short, their shares, median wind top and temperature top (km); n_all (n plus the low
    soundings), cut and share_affected (lost or cut, over n_all). short and its share are None when the calendar month
    has no baseline; cut and share_affected when it has none after filled_tops(). A month with low soundings only has n 0 and no other shares."""
    tops = base_tops(rows) if tops is None else tops
    cut_tops = filled_tops(tops)
    by = {}
    for r in rows:
        by.setdefault(r["t"][:7], []).append(r)
    out = []
    for m in sorted(by):
        every = by[m]
        rs = [r for r in every if not r.get("low")]
        n = len(rs)
        ct = [is_cut(r, cut_tops) for r in every]
        cut = None if any(x is None for x in ct) else sum(ct)
        lost = sum(1 for r in rs if r["lost"])
        gap = sum(1 for r in rs if r.get("gap"))
        sh = [is_short(r, tops) for r in rs]
        short = None if any(x is None for x in sh) else sum(sh)
        wts = [r["wt"] for r in rs if r["wt"] is not None]
        out.append({"month": m, "n": n, "lost": lost, "gap": gap, "short": short,
                    "share_lost": round(lost / n, 3) if n else None, "share_gap": round(gap / n, 3) if n else None,
                    "share_short": None if short is None or not n else round(short / n, 3),
                    "n_all": len(every), "cut": cut,
                    "share_affected": None if cut is None else round((lost + cut) / len(every), 3),
                    "median_wind_top_km": round(statistics.median(wts) / 1000, 1) if wts else None,
                    "median_temp_top_km": round(statistics.median(r["tt"] for r in rs) / 1000, 1) if rs else None})
    return out


def baseline(months, years=BASELINE_YEARS):
    """Baseline shares over the baseline years: lost, gap, short (over the months that have a baseline) and affected
    (the same, None under AFFECTED_MIN_BASE_N soundings)."""
    rs = [m for m in months if years[0] <= int(m["month"][:4]) <= years[1]]
    n = sum(m["n"] for m in rs)
    rs_s = [m for m in rs if m["short"] is not None]
    n_s = sum(m["n"] for m in rs_s)
    rs_a = [m for m in rs if m.get("cut") is not None]
    n_a = sum(m["n_all"] for m in rs_a)
    return {"years": list(years), "n": n,
            "share_lost": round(sum(m["lost"] for m in rs) / n, 3) if n else None,
            "share_gap": round(sum(m["gap"] for m in rs) / n, 3) if n else None,
            "share_short": round(sum(m["short"] for m in rs_s) / n_s, 3) if n_s else None,
            "share_affected": (round(sum(m["lost"] + m["cut"] for m in rs_a) / n_a, 3)
                               if n_a >= AFFECTED_MIN_BASE_N else None)}


def onset(months, base_share, key="share_lost", min_n=ONSET_MIN_N, rise=ONSET_RISE, hold=ONSET_HOLD, n_key="n",
          follow=0):
    """First month after the baseline years whose share (key) is at least base + rise, with at least hold[0] of the
    next hold[1] counted months also there (fewer at the end of the record, but at least follow of them). None when no
    month qualifies or there is no baseline."""
    if base_share is None:
        return None
    counted = [m for m in months if m[n_key] >= min_n and m.get(key) is not None
               and int(m["month"][:4]) > BASELINE_YEARS[1]]
    bar = base_share + rise
    for i, m in enumerate(counted):
        if m[key] < bar:
            continue
        nxt = counted[i + 1:i + 1 + hold[1]]
        if len(nxt) >= follow and sum(1 for x in nxt if x[key] >= bar) >= min(hold[0], len(nxt)):
            return m["month"]
    return None


def affected_onset(months, base_share):
    """onset() for the lost or cut short share, with a later month to confirm it; None at a station whose baseline is
    already over AFFECTED_MAX_BASE."""
    if base_share is None or base_share > AFFECTED_MAX_BASE:
        return None
    return onset(months, base_share, "share_affected", n_key="n_all", follow=1)


def without_affected(months, base):
    """Months and baseline with no lost or cut short figures (stations whose winds come from radar)."""
    return [dict(m, cut=None, share_affected=None) for m in months], dict(base, share_affected=None)


def read_registry(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def load_wind_finding(path=WINDFINDING, sonde_path=None):
    """IGRA2 id -> how the station finds its winds: {"system", "from", "bufr_days"}, from registry/
    igra_windfinding.json (tools/oscar_windfinding.py). With sonde_path (registry/igra_sonde_history.json), a station
    that file leaves unknown takes what its sonde model shows, "from": "sonde" with "sonde_days". Empty when the file
    is missing."""
    out = {}
    for r in read_registry(path).get("stations", []):
        days = (r.get("bufr") or {}).get("days") or []
        out[r["igra"]] = {"system": r.get("wind_finding"), "from": r.get("wind_finding_from"),
                          "bufr_days": [days[0], days[-1]] if days else None}
    if sonde_path:
        for r in read_registry(sonde_path).get("stations", []):
            if r.get("inferred") and out.get(r["igra"], {}).get("system") in (None, "unknown"):
                out[r["igra"]] = {"system": r["inferred"], "from": "sonde", "bufr_days": None,
                                  "sonde_days": [r["window"]["from"], r["window"]["to"]]}
    return out


def load_sondes(path=SONDE_HISTORY, windfinding=WINDFINDING):
    """IGRA2 id -> {"gps_pressure", "changes"} from registry/igra_sonde_history.json. gps_pressure: the station's latest
    sondes are RS41s that take pressure from GPS height (True, False, or None when not known); the types its soundings
    reported in BUFR count first, then the last type in the history if it runs into the last two years on file.
    changes: [{"date", "from", "to", "hours"}], the types as codes."""
    d = read_registry(path)
    gps = {int(c) for c, t in d.get("types", {}).items() if t.get("gps_pressure")}
    named = {}
    for r in read_registry(windfinding).get("stations", []):
        # BUFR's three-digit code is the two-digit one plus 100; messages converted from TEMP keep the two digits
        codes = {int(c) % 100 for c in (r.get("bufr") or {}).get("sonde_types", {}) if c != "none"} - {90}
        if codes:
            named[r["igra"]] = codes
    since = str(int(d["through"][:4]) - 1) if d.get("through") else ""
    out = {}
    for r in d.get("stations", []):
        codes = named.get(r["igra"])
        if not codes and r.get("last") and r["window"]["to"] >= since:
            codes = set(r["last"].values())
        out[r["igra"]] = {"gps_pressure": codes <= gps if codes else None, "changes": r["changes"]}
    return out


def header(**kw):
    out = {"version": VERSION, "made": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "source": CREDIT, "licence": LICENCE, "credit": CREDIT, "method": METHOD, "limits": LIMITS}
    out.update(kw)
    return out


def public_summary(sm):
    """The public file from a full summary: lost winds, inside gaps and the lost or cut short share by station and
    month, each station's baseline and onsets. The short count and the SondeHub comparison are left out (step 6)."""
    stations = []
    for st in sm["stations"]:
        out = {k: st.get(k) for k in PUBLIC_STATION}
        b = st["baseline"]
        out["baseline"] = {"years": b["years"], "n": b["n"], "share_lost": b["share_lost"], "share_gap": b["share_gap"],
                           "share_affected": b.get("share_affected")}
        out["lost_onset"] = st["onset"]["lost"]
        out["affected_onset"] = st["onset"].get("affected")
        out["months"] = [{k: m[k] for k in PUBLIC_MONTH} for m in st["months"]]
        stations.append(out)
    th = sm.get("thresholds", {})
    hist = read_registry(SONDE_HISTORY)
    return {"version": PUBLIC_VERSION, "made": sm["made"], "source": CREDIT, "credit": CREDIT,
            "licence": PUBLIC_LICENCE, "method": PUBLIC_METHOD, "limits": PUBLIC_LIMITS,
            "measure": ("lost: winds stop at least loss_min_m below the temperature top, with at least loss_min_levels "
                        "levels above the wind top carrying a temperature and no wind. gap: winds missing over at "
                        "least gap_min_m inside the sounding. lost_onset: the first month after the baseline years "
                        "whose lost share is onset_rise over the baseline share, in at least onset_hold[0] of the next "
                        "onset_hold[1] months with onset_min_n or more soundings. cut: winds not lost, but the "
                        "temperature stops under short_frac of the station's median top for that calendar month in the "
                        "baseline years (the median of the other months where that month has none; a stop at exactly "
                        "stop_hpa is not counted), or between low_min_m and "
                        "min_temp_top_m. n_all: n plus the soundings that end between those two heights. "
                        "share_affected: (lost + cut) / n_all, null for radar stations and where there is no baseline. "
                        "affected_onset: the same rule as lost_onset on share_affected and n_all, with at least one "
                        "later month. Heights in km, geopotential."),
            "sonde_history": {"source": hist.get("source"), "through": hist.get("through"),
                              "types": {c: t["label"] for c, t in hist.get("types", {}).items()}},
            "since": sm.get("since"), "thresholds": {k: th[k] for k in PUBLIC_THRESHOLDS if k in th},
            "site_mapping": sm.get("site_mapping", []), "unmapped_sites": sm.get("unmapped_sites", []),
            "stations": stations, "problems": sm.get("problems", [])}


def gh(*args, check=True, run=subprocess.run):
    r = run(["gh", *args], capture_output=True, text=True)
    if check and r.returncode:
        raise RuntimeError(f"gh {' '.join(args[:2])}: {r.stderr.strip()[:300]}")
    return r


def upload(path, run=subprocess.run):
    """Put the public file in the release igra-data, making the release first if it is missing."""
    if gh("release", "view", TAG, "-R", REPO, "--json", "tagName", check=False, run=run).returncode:
        gh("release", "create", TAG, "-R", REPO, "--title", TITLE, "--notes", NOTES, "--latest=false", run=run)
    gh("release", "upload", TAG, "-R", REPO, "--clobber", path, run=run)


# ---------------------------------------------------------------------------------------------------------------- #
# SondeHub comparison
# ---------------------------------------------------------------------------------------------------------------- #

def days(start, end):
    d0, d1 = date.fromisoformat(start), date.fromisoformat(end)
    while d0 <= d1:
        yield d0.isoformat()
        d0 += timedelta(days=1)


def sonde_day(day, sonde_dir=None, fetch=get):
    """Noisefloor's SondeHub day file: from sonde_dir if present there, else the sonde-data release."""
    if sonde_dir:
        p = os.path.join(sonde_dir, f"{day}.sonde.json")
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                return json.load(f)
    try:
        return json.loads(fetch(f"{SONDE_RELEASE}/{day}.sonde.json"))
    except urllib.error.HTTPError:
        return None


def synoptic(t):
    """IGRA2 'YYYY-MM-DDTHH' -> (day, synoptic hour 0/6/12/18), rounding to the nearest; 21Z and later go to the next
    day's 00Z. (None, None) for a missing hour (99)."""
    day, hour = t[:10], int(t[11:13])
    if hour > 23:
        return None, None
    syn = round(hour / 6) * 6
    if syn == 24:
        return (date.fromisoformat(day) + timedelta(days=1)).isoformat(), 0
    return day, syn


def compare(site_map, rows_by_station, start, end, sonde_dir=None, fetch=get):
    """Pairs of (IGRA2 sounding, SondeHub flight) by station and nominal sounding (day and synoptic hour; synoptic())."""
    pairs, sonde_only, igra_only = [], 0, 0
    want = set(days(start, end))
    flights = {}
    for day in sorted(want):
        d = sonde_day(day, sonde_dir, fetch)
        for f in (d or {}).get("flights", []):
            if f.get("site") in site_map and f.get("sounding"):
                key = (f["site"], f["sounding"][:10], int(f["sounding"][11:13]))
                flights.setdefault(key, []).append(f)
    seen = set()
    for site, st in site_map.items():
        for r in rows_by_station.get(st["id"], []):
            day, syn = synoptic(r["t"])
            if day not in want or r.get("low"):
                continue
            fl = flights.get((site, day, syn), [])
            if not fl:
                igra_only += 1
                continue
            seen.add((site, day, syn))
            for f in fl:
                pairs.append({"site": site, "name": st["name"], "station": st["id"], "sounding": f"{day} {syn:02d}Z",
                              "igra": {k: r.get(k) for k in ("wt", "tt", "lost", "gap", "wp")},
                              "sondehub": {"class": f.get("class"), "type": f.get("type"),
                                           "max_alt_m": f.get("max_alt_m"),
                                           "onset_alt_m": min((x.get("onset_alt_m") for x in f.get("fix_loss", [])
                                                               if x.get("onset_alt_m") is not None), default=None)}})
    sonde_only = sum(len(v) for k, v in flights.items() if k not in seen)
    tab = {}
    for p in pairs:
        ig = "lost" if p["igra"]["lost"] else ("gap" if p["igra"]["gap"] else "winds_to_top")
        sh = p["sondehub"]["class"] or "none"
        tab.setdefault(ig, {}).setdefault(sh, 0)
        tab[ig][sh] += 1
    return {"pairs": pairs, "table": tab, "igra_only": igra_only, "sondehub_only": sonde_only}


# ---------------------------------------------------------------------------------------------------------------- #
# Main
# ---------------------------------------------------------------------------------------------------------------- #

def write_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".part"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, separators=(",", ":"), ensure_ascii=False)
    os.replace(tmp, path)


def load_rows(out, sid):
    """(rows, problem) from an earlier run's station file."""
    p = os.path.join(out, "stations", f"{sid}.json")
    if not os.path.exists(p):
        return None, "rebuild: no earlier station file"
    with open(p, encoding="utf-8") as f:
        d = json.load(f)
    if d.get("version") != VERSION:
        return None, f"rebuild: station file made by {d.get('version')}, not {VERSION}; fetch it again"
    return d["soundings"], None


def fetch_rows(sid, cache, year, max_age_h, offline, since, fetch=get, pause=PAUSE_S):
    """(rows, problem) from the archive: fetch (or reuse) the station's files and parse them."""
    try:
        paths = station_files(sid, cache, year, max_age_h, offline, fetch, pause)
    except Exception as e:  # noqa: BLE001 - one station's failure must not stop the run
        return None, f"fetch: {e}"
    if not paths:
        return None, "no files"
    try:
        return station_rows(paths, since), None
    except (zipfile.BadZipFile, OSError, ValueError) as e:
        return None, f"parse: {e}"


def update_rows(sid, out, cache, year, max_age_h, offline=False, since=2018, fetch=get, pause=PAUSE_S):
    """(rows, problem): the earlier run's rows before this year, plus this year's from the current-year file. With no
    earlier station file, the station is fetched whole (fetch_rows)."""
    old, _ = load_rows(out, sid)
    if old is None:
        return fetch_rows(sid, cache, year, max_age_h, offline, since, fetch, pause)
    try:
        y2d = cached(f"{BASE}/access/data-y2d/{sid}-data-beg{year}.txt.zip",
                     os.path.join(cache, "y2d", f"{sid}-data-beg{year}.txt.zip"), max_age_h, offline, fetch, pause)
        new = station_rows([y2d], year) if y2d else None
    except Exception as e:  # noqa: BLE001 - this year's file failing keeps the earlier rows, as they were
        print(f"{sid}: current-year file not read ({e}); earlier rows kept", file=sys.stderr)
        return old, None
    if new is None:             # no current-year file (the station has not reported this year)
        return old, None
    keep = [r for r in old if int(r["t"][:4]) < year and int(r["t"][:4]) >= since]
    return keep + new, None


def made_today(fetch=get, today=None):
    """Whether the published igra-summary.json was made today (UTC); False when it cannot be read."""
    today = today or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    try:
        pub = json.loads(fetch(f"https://github.com/{REPO}/releases/download/{TAG}/{PUBLIC_NAME}"))
    except Exception:  # noqa: BLE001
        return False
    return str(pub.get("made", ""))[:10] == today


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--stations", default="watch,regions",
                    help="watch, regions, a region group name, or IGRA2 ids, comma separated")
    ap.add_argument("--sites", default=os.path.join(ROOT, "registry", "sonde_sites.json"))
    ap.add_argument("--since", type=int, default=2018)
    ap.add_argument("--cache", default=os.path.join(ROOT, "data", "igra_cache"))
    ap.add_argument("--out", default=os.path.join(ROOT, "data", "igra"))
    ap.add_argument("--offline", action="store_true", help="use cached files only")
    ap.add_argument("--max-age-h", type=float, default=20.0)
    ap.add_argument("--compare", help="START:END days to compare with Noisefloor's SondeHub day files")
    ap.add_argument("--sonde", help="folder with <day>.sonde.json files (else the sonde-data release)")
    ap.add_argument("--rebuild", action="store_true",
                    help="read each station's soundings from <out>/stations/ (an earlier run) instead of fetching and "
                         "parsing the archive; summaries, headers and the comparison are made again")
    ap.add_argument("--update", action="store_true",
                    help="years before this one from <out>/stations/ (an earlier run), this year from a fresh "
                         "current-year file; a station with no earlier file is fetched whole")
    ap.add_argument("--upload", action="store_true", help=f"upload {PUBLIC_NAME} to the release {TAG}")
    ap.add_argument("--once-a-day", action="store_true",
                    help=f"end at once when the published {PUBLIC_NAME} was made today (UTC)")
    ap.add_argument("--windfinding", default=WINDFINDING, help="per-station wind finding (tools/oscar_windfinding.py)")
    ap.add_argument("--sonde-history", default=SONDE_HISTORY,
                    help="per-station sonde types and changes (tools/igra_sonde_history.py)")
    a = ap.parse_args(argv)
    if a.once_a_day and made_today():
        print(f"{PUBLIC_NAME} in {TAG} was made today; nothing to do", file=sys.stderr)
        return 0

    lst = cached(STATION_LIST, os.path.join(a.cache, "igra2-station-list.txt"), max(a.max_age_h, 24 * 7), a.offline)
    if not lst:
        sys.exit("no station list")
    with open(lst, encoding="latin-1") as f:
        stations = parse_station_list(f.read())
    by_id = {s["id"]: s for s in stations}
    with open(a.sites, encoding="utf-8") as f:
        sites = json.load(f)["sites"]
    site_map, unmapped = map_sites(sites, stations)

    want = {}   # id -> {"station", "groups", "site"}
    tokens = [t.strip() for t in a.stations.split(",") if t.strip()]
    for t in tokens:
        if t == "watch":
            for sid, st in site_map.items():
                if st["last"] < a.since:    # in IGRA2 once, but nothing since: listed in the mapping only
                    continue
                want.setdefault(st["id"], {"station": st, "groups": set()})["groups"].add("watch")
        elif t == "regions" or t in REGIONS:
            for sid, (g, st) in region_stations(stations, None if t == "regions" else {t}).items():
                want.setdefault(sid, {"station": st, "groups": set()})["groups"].add(g)
        elif t in by_id:
            want.setdefault(t, {"station": by_id[t], "groups": set()})["groups"].add("named")
        else:
            print(f"unknown station or group: {t}", file=sys.stderr)
    site_of = {st["id"]: sid for sid, st in site_map.items()}

    year = datetime.now(timezone.utc).year
    wind = load_wind_finding(a.windfinding, a.sonde_history)
    sondes = load_sondes(a.sonde_history, a.windfinding)
    summary, rows_by_station, problems = [], {}, []
    for i, sid in enumerate(sorted(want), 1):
        st = want[sid]["station"]
        if a.rebuild:
            rows, problem = load_rows(a.out, sid)
        elif a.update:
            rows, problem = update_rows(sid, a.out, a.cache, year, a.max_age_h, a.offline, a.since)
        else:
            rows, problem = fetch_rows(sid, a.cache, year, a.max_age_h, a.offline, a.since)
        if problem:
            problems.append({"station": sid, "problem": problem})
            print(f"[{i}/{len(want)}] {sid} {problem}", file=sys.stderr)
            continue
        rows_by_station[sid] = rows
        months = monthly(rows)
        base = baseline(months)
        if (wind.get(sid) or {}).get("system") in ("radar", "radiotheodolite"):
            months, base = without_affected(months, base)
        info = {"id": sid, "name": st["name"], "lat": st["lat"], "lon": st["lon"], "groups": sorted(want[sid]["groups"]),
                "site": site_of.get(sid), "record": [st["first"], st["last"]], "wind_finding": wind.get(sid),
                "sonde": sondes.get(sid)}
        write_json(os.path.join(a.out, "stations", f"{sid}.json"),
                   header(station=info, since=a.since, soundings=rows))
        on = {"lost": onset(months, base["share_lost"], "share_lost"),
              "short": onset(months, base["share_short"], "share_short"),
              "affected": affected_onset(months, base["share_affected"])}
        rows = [r for r in rows if not r.get("low")]
        first = rows[0]["t"] if rows else None
        last = rows[-1]["t"] if rows else None
        summary.append(dict(info, soundings=len(rows), first=first, last=last, baseline=base, onset=on,
                            months=months))
        print(f"[{i}/{len(want)}] {sid} {st['name']}: {len(rows)} soundings {first}..{last}, baseline lost "
              f"{base['share_lost']} short {base['share_short']}, onset {on}", file=sys.stderr)

    mapping = [{"site": s["id"], "name": s["name"], "country": s.get("country"),
                "igra": site_map[s["id"]]["id"] if s["id"] in site_map else None,
                "igra_name": site_map[s["id"]]["name"] if s["id"] in site_map else None,
                "igra_last": site_map[s["id"]]["last"] if s["id"] in site_map else None} for s in sites]
    sm = header(since=a.since, thresholds={"loss_min_m": LOSS_MIN_M, "loss_min_levels": LOSS_MIN_LEVELS,
                                           "gap_min_m": GAP_MIN_M, "min_temp_top_m": MIN_TEMP_TOP_M,
                                           "short_frac": SHORT_FRAC, "short_min_base_n": SHORT_MIN_BASE_N,
                                           "baseline_years": list(BASELINE_YEARS), "onset_min_n": ONSET_MIN_N,
                                           "onset_rise": ONSET_RISE, "onset_hold": list(ONSET_HOLD),
                                           "low_min_m": LOW_MIN_M, "stop_hpa": STOP_P // 100},
                site_mapping=mapping, unmapped_sites=unmapped, stations=summary, problems=problems)
    write_json(os.path.join(a.out, "summary.json"), sm)
    pub = os.path.join(a.out, PUBLIC_NAME)
    write_json(pub, public_summary(sm))
    if a.upload:
        upload(pub)
        print(f"uploaded {PUBLIC_NAME} to {TAG}", file=sys.stderr)
    if a.compare:
        run_compare(a, site_map, rows_by_station)
    return 0


def run_compare(a, site_map, rows_by_station):
    start, _, end = a.compare.partition(":")
    c = compare({k: v for k, v in site_map.items() if v["id"] in rows_by_station}, rows_by_station, start,
                end or start, a.sonde)
    write_json(os.path.join(a.out, f"compare-{start}_{end or start}.json"),
               header(sondehub_credit="Radiosonde data: SondeHub (sondehub.org) and its receiver operators, "
                                      "CC BY-SA 2.0", start=start, end=end or start, **c))
    print(f"compare: {len(c['pairs'])} pairs, table {c['table']}", file=sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
