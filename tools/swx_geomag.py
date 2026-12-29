#!/usr/bin/env python3
"""swx_geomag.py: measured geomagnetic indices beyond NOAA's Kp, for the space weather file (contract nf-swx/1).

tools/swx_now.py calls attach() once per run. It adds one top-level key, geomag, to current.json, one entry per source
to sources, and writes data/swx/hp30-daily.json (one row per UTC day since 1 Oct 2025). Standard library only.

Members of geomag, with their source ids (registry/sources.csv):
  hp30, hp60          gfz-hpo      GFZ Potsdam's half-hourly and hourly planetary indices (Hpo family), 7 days. CC BY 4.0.
  dst_usgs            usgs-dst     USGS real-time Dst from low-latitude observatories: newest value, lowest of 24
                                   hours, hourly mean and lowest for 7 days. The four-station version (element Dst4) is
                                   the reading; the three-station one (Dst3) takes its place while Dst4 is at fault
                                   (tools/swx_dst.py), and version says which it is. US public domain.
  usgs_observatories  usgs-obs     For each of 14 USGS observatories: the range of the horizontal field over the newest
                                   60 minutes and its largest minute-to-minute change. Never the field level.
  zones_canada        nrcan-zones  Natural Resources Canada's activity level in its sub-auroral, auroral and polar
                                   zones: now and reviewed over 6 and 24 hours; its forecast under forecast.
  fmi_r               fmi-r-index  The Finnish Meteorological Institute's R-index by station with the station's own
                                   limits, and RX for the hour before; predicted RX under forecast. CC BY 4.0.
  image_iu_il         fmi-iuil     The IMAGE electrojet indicators IU and IL from FMI's stations: newest values, the
                                   24-hour extremes and 10-minute extremes. Derived values only. CC BY 4.0.
  pcn                 dtu-pc       DTU Space's quick-look Polar Cap North index: newest value, highest of 24 hours and
                                   15-minute means for 48 hours. CC BY 4.0.

Rules.
  A measurement and a forecast never share a key: whatever a publisher forecasts sits under a key named forecast.
  Each member says what it is: scope (planetary, regional or one observatory), cadence_s, provisional, what (what it is
  derived from) and not (what it must not be read as).
  Hp30 and Hp60 are never given a NOAA G level: G is defined on the 3-hour Kp only.
  A source that failed, or whose newest value is too old, is marked stale with error and carries no values. Readers treat
  stale as "no current reading", never as "quiet".
  This module never stops the run: every request is tried once with a short timeout, all at the same time, and whatever
  has not answered when the time allowed is over counts as failed.
"""
import json
import math
import os
import re
import subprocess
import threading
import time
import urllib.request
from datetime import date, datetime, timedelta, timezone

import swx_dst as DST

CONTRACT = "nf-swx/1"
UTC = timezone.utc
REPO = "metacog-osint/noise-floor"
SITE_URL = "https://noisefloor.theintelligence.company"
UA = "noise-floor (space weather collector; https://noisefloor.theintelligence.company)"
TIMEOUT = 8          # seconds for one request, tried once
BUDGET = 18          # seconds for all requests together
PER_HOST = 5         # requests open at one host at a time

GFZ = "https://kp.gfz.de/app/json/"
USGS = "https://geomag.usgs.gov/ws/data/"
NRCAN = "https://www.spaceweather.gc.ca/service/forecast/magnetic/level/"
NRCAN_PAGE = "https://www.spaceweather.gc.ca/forecast-prevision/short-court/zone-en.php"
FMI_R = "https://space.fmi.fi/MIRACLE/RWC/data/r_index_latest_en.json"
FMI_RX = "https://space.fmi.fi/MIRACLE/RWC/data/RX_latest_en.json"
IUIL = "https://space.fmi.fi/image/realtime/eurisgic/realtime_iu_il.txt"
PCN = "https://ftp.space.dtu.dk/WDC/indices/pcn/PCN_quicklook/"

DAILY_NAME = "hp30-daily.json"        # kept in release swx-data-history; read again from GFZ when older than DAILY_AGE
DAILY_FROM = "2025-10-01"
DAILY_AGE = timedelta(hours=20)
DAILY_MIN_SHARE = 0.9                 # a series with fewer of the expected days than this is refused
DST_DISAGREE_NT = DST.GAP_NT
DST_NAME = "dst-offset.json"          # kept in release swx-data-history; written when an offset in one version starts or ends
DST_STATIONS = {"Dst4": ["Honolulu", "San Juan", "Hermanus", "Kakioka"], "Dst3": ["Honolulu", "San Juan", "Guam"]}

# The 14 USGS observatories (https://geomag.usgs.gov/ws/observatories/, read 11 Dec 2026): code, name, latitude, longitude.
OBSERVATORIES = (("BRW", "Barrow", 71.322, -156.622), ("DED", "Deadhorse", 70.355, -148.793), ("CMO", "College", 64.874, -147.86),
                 ("SIT", "Sitka", 57.058, -135.325), ("SHU", "Shumagin", 55.348, -160.462), ("NEW", "Newport", 48.265, -117.122),
                 ("BOU", "Boulder", 40.137, -105.237), ("FRD", "Fredericksburg", 38.205, -77.373), ("FRN", "Fresno", 37.091, -119.718),
                 ("TUC", "Tucson", 32.174, -110.733), ("BSL", "Stennis Space Center", 30.35, -89.635), ("HON", "Honolulu", 21.316, -158.0),
                 ("SJG", "San Juan", 18.113, -66.151), ("GUA", "Guam", 13.588, 144.867))
# NRCan's level numbers: 1, 2 and 4 read against NRCan's page at the same minute, 3 and 5 from the page's legend. A number
# that is not here is carried with word null.
ZONE_WORDS = {1: "quiet", 2: "unsettled", 3: "active", 4: "stormy", 5: "major storm"}
ZONES = (("sub", "sub-auroral"), ("aur", "auroral"), ("pol", "polar"))

READING = ("Measured geomagnetic indices from sources other than NOAA. Each member carries scope (planetary, regional or one "
           "observatory), cadence_s, provisional, what (what it is derived from) and not (what it must not be read as). "
           "stale true means no current reading from that source, never a quiet one: its values are left out and error says "
           "why. provisional true means the publisher may still revise the values. Anything forecast sits under a key named "
           "forecast and is never mixed with measured values. time is when the newest value was measured (for an index over "
           "an interval, the interval's end). A series is given as start, step_s and lists: item i belongs to the interval "
           "that starts at start plus i times step_s, and null is a missing value.")

HPO_CREDIT = ("GFZ German Research Centre for Geosciences, Hpo index: Yamazaki, Y., Matzka, J., da Silva, M.V., Kervalishvili, G., "
              "Korte, M., Rauberg, J., 2024. Assessment of geomagnetic activity for the Kp=9 \"Gannon Storm\" in May 2024 based on "
              "version 3.0 Hpo Indices. ESS Open Archive, https://doi.org/10.22541/essoar.171838396.68563140/v1. Data: Matzka, J., "
              "Bronkalla, O., da Silva, M.V., Kervalishvili, G., Rauberg, J., Korte, M. and Yamazaki, Y., 2024. Geomagnetic Hpo "
              "index. V. 3.0. GFZ Data Services, https://doi.org/10.5880/Hpo.0003")
NRCAN_TITLE = "Magnetic Activity Review and Forecast"
NRCAN_AUTHOR = "Natural Resources Canada (NRCan)"
NRCAN_COPY = f"This is a copy of the version available at {NRCAN_PAGE}"
_HP_NOT = ("Not a local measure: it says nothing about one place. Not NOAA's G scale: G levels are defined on the 3-hour Kp "
           "only, so a value here is never given a G level, and the index is open-ended above 9. These are GFZ's nowcast "
           "values, which GFZ revises as more data arrive.")

# Each member's fixed part. limit_min: the newest value may be this many minutes old before the member counts as stale.
MEMBERS = {
    "hp30": {"limit_min": 180, "needs": ("hp30",), "base": {
        "name": "Hp30 (GFZ Potsdam, Hpo index family)", "scope": "planetary", "cadence_s": 1800, "provisional": True,
        "unit": "index, in Kp units and open-ended above 9",
        "what": "Half-hourly planetary geomagnetic index from GFZ Potsdam, derived from the same 13 observatories as Kp at "
                "30-minute steps instead of 3-hour ones.",
        "not": _HP_NOT, "source": "gfz-hpo"}},
    "hp60": {"limit_min": 240, "needs": ("hp60",), "base": {
        "name": "Hp60 (GFZ Potsdam, Hpo index family)", "scope": "planetary", "cadence_s": 3600, "provisional": True,
        "unit": "index, in Kp units and open-ended above 9",
        "what": "Hourly planetary geomagnetic index from GFZ Potsdam, derived from the same 13 observatories as Kp at "
                "60-minute steps instead of 3-hour ones.",
        "not": _HP_NOT, "source": "gfz-hpo"}},
    "dst_usgs": {"limit_min": 120, "needs": ("dst",), "base": {
        "name": "USGS real-time Dst",
        "scope": "planetary: the ring current, seen from four low-latitude observatories (Honolulu, San Juan, Hermanus, Kakioka), "
                 "or from three (Honolulu, San Juan, Guam) while the four-station version is at fault",
        "cadence_s": 60, "provisional": True, "unit": "nT",
        "what": "The U.S. Geological Survey's real-time disturbance storm-time index: the average disturbance of the "
                "horizontal magnetic field at low-latitude observatories, a measure of the ring current around Earth. "
                "One-minute values (data type adjusted); the hourly means are made here. version says which of the "
                "service's two series was read: Dst4 (four stations), or Dst3 (three) while Dst4 is at fault.",
        "not": "Not local disturbance at any place, not auroral activity and not a proxy for ionospheric scintillation. Not "
               "the definitive Dst and not the Dst of the World Data Center for Geomagnetism, Kyoto: this is USGS's own "
               "real-time series. A positive jump is a sudden commencement, the start of a disturbance, not a quiet reading.",
        "source": "usgs-dst"}},
    "usgs_observatories": {"limit_min": 90, "needs": (), "base": {
        "name": "USGS observatories: magnetic field range in the newest hour",
        "scope": "one observatory: each row describes one USGS magnetic observatory and nothing beyond it",
        "cadence_s": 60, "provisional": True, "unit": "nT",
        "what": "For each USGS observatory, from its one-minute variation data: range_nt, the larger of the ranges of the "
                "north (X) and east (Y) components over the newest 60 minutes, and max_change_nt_per_min, the largest change "
                "of the horizontal field between two neighbouring minutes in that hour.",
        "not": "Not a K index and not a field level. Variation data are raw and unchecked, so a spike or a step can be an "
               "instrument fault and not the field. One row never stands for a region.",
        "source": "usgs-obs"}},
    "zones_canada": {"limit_min": 60, "needs": ("nrcan",), "base": {
        "name": NRCAN_TITLE + " (zonal)", "title": NRCAN_TITLE, "author": NRCAN_AUTHOR, "copy_of": NRCAN_COPY,
        "scope": "regional: Canada's sub-auroral, auroral and polar zones", "cadence_s": 900, "provisional": True,
        "unit": "NRCan's activity level (1 quiet, 2 unsettled, 3 active, 4 stormy, 5 major storm)",
        "what": "Natural Resources Canada's activity level in each of three zones of Canada, from the measured hourly range "
                "of the magnetic field in that zone: current is the level now, review_6h and review_24h the mean and the "
                "highest level of the last 6 and 24 hours.",
        "not": "Not a planetary index, not Kp and not NOAA's G scale. Levels do not compare across zones: the same level "
               "stands for a different range in nT in each zone. NRCan's forecast is under forecast and is not a measurement.",
        "source": "nrcan-zones",
        "levels": [{"level": n, "word": w} for n, w in sorted(ZONE_WORDS.items())],
        "levels_note": "The words for levels 1, 2 and 4 were read against NRCan's page at the same minute and 3 and 5 are from the "
                       "page's legend; a level outside this list is carried with word null."}},
    "fmi_r": {"limit_min": 60, "needs": ("fmi_r",), "base": {
        "name": "FMI R-index by station",
        "scope": "regional: Finland and its neighbours, one value per station of the Finnish Meteorological Institute",
        "cadence_s": 300, "provisional": True, "unit": "FMI's R-index (FMI's formula for R and RX was not found on a public page)",
        "what": "The Finnish Meteorological Institute's R-index, which FMI calls an auroral activity index, worked out by FMI "
                "for each of its magnetometer stations over the 10 minutes to the row's time, with FMI's own two limits for "
                "that station and FMI's class in words; rx_previous_hour is FMI's RX for the hour before.",
        "not": "Not comparable between stations or with any other index: each value is read only against its own station's "
               "limits. Not a planetary index. The RX values FMI predicts for the next hour are under forecast and are not "
               "measurements.",
        "source": "fmi-r-index"}},
    "image_iu_il": {"limit_min": 60, "needs": ("iuil",), "base": {
        "name": "IMAGE electrojet indicators IU and IL (FMI stations, real time)",
        "scope": "regional: Fennoscandia's longitude sector, from FMI's magnetometer stations between 58 and 70 degrees north",
        "cadence_s": 60, "provisional": True, "unit": "nT",
        "what": "IU is the largest and IL the smallest disturbance of the north component of the magnetic field among FMI's "
                "stations of the IMAGE network at each minute: the strength of the eastward and westward auroral "
                "electrojets over Fennoscandia. Given here as newest values, 24-hour extremes and 10-minute extremes.",
        "not": "Not the worldwide auroral electrojet indices AU, AL and AE: it sees only Fennoscandia's longitude sector, so "
               "a substorm elsewhere does not show in it. Real-time values that FMI does not check by hand.",
        "source": "fmi-iuil"}},
    "pcn": {"limit_min": 120, "needs": (), "base": {
        "name": "Polar Cap North index (PCN), quick-look",
        "scope": "one observatory: Qaanaaq (Thule, THL) in Greenland, 77.47 N 69.23 W, near the north magnetic pole",
        "cadence_s": 60, "provisional": True, "unit": "mV/m",
        "what": "The Polar Cap North index from DTU Space, derived from the magnetometer at Qaanaaq: a measure, in mV/m, of "
                "how strongly the solar wind's electric field is driving the polar cap. Quick-look values by the minute; "
                "the 15-minute means are made here.",
        "not": "Not a mid-latitude or planetary measure and not a definitive value. It is one station near the pole and "
               "tends to rise before Dst and Kp respond, so a high value is not by itself a storm at lower latitudes.",
        "source": "dtu-pc"}},
}

SOURCES = {
    "gfz-hpo": {"publisher": "GFZ Helmholtz Centre for Geosciences, Geomagnetic Observatory Niemegk", "licence": "CC BY 4.0",
                "credit": HPO_CREDIT, "url": "https://kp.gfz.de/en/hp30-hp60"},
    "usgs-dst": {"publisher": "U.S. Geological Survey, Geomagnetism Program", "licence": "US Government work, public domain",
                 "credit": "Credit: U.S. Geological Survey", "url": "https://geomag.usgs.gov/ws/docs"},
    "usgs-obs": {"publisher": "U.S. Geological Survey, Geomagnetism Program", "licence": "US Government work, public domain",
                 "credit": "Credit: U.S. Geological Survey", "url": "https://geomag.usgs.gov/ws/observatories/"},
    "nrcan-zones": {"publisher": NRCAN_AUTHOR + ", Canadian Space Weather Forecast Centre",
                    "licence": "Government of Canada terms: reproduction for non-commercial purposes with the title, the author "
                               "and a link to the original",
                    "credit": f"{NRCAN_TITLE}, {NRCAN_AUTHOR}. {NRCAN_COPY}", "url": NRCAN_PAGE},
    "fmi-r-index": {"publisher": "Finnish Meteorological Institute (FMI)", "licence": "CC BY 4.0",
                    "credit": "Copyright Finnish Meteorological Institute. Licensed under Creative Commons BY 4.0 "
                              "(https://creativecommons.org/licenses/by/4.0/)", "url": "https://space.fmi.fi/MIRACLE/RWC/"},
    "fmi-iuil": {"publisher": "Finnish Meteorological Institute (FMI), IMAGE magnetometer network", "licence": "CC BY 4.0",
                 "credit": "IMAGE electrojet indicators, based on FMI magnetometer data, Finnish Meteorological Institute, CC BY 4.0",
                 "url": "https://space.fmi.fi/image/realtime/UT/"},
    "dtu-pc": {"publisher": "DTU Space, Technical University of Denmark", "licence": "CC BY 4.0",
               "credit": "Polar Cap North (PCN) index, quick-look values from the Qaanaaq (THL) observatory, DTU Space, CC BY 4.0",
               "url": PCN},
}


def iso(t):
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if t else None


def ts(s):
    """'2026-12-11T03:30:00Z', '2026-12-11T01:56:00.000Z' or '2026-12-11 03:50:00+00:00' -> aware UTC datetime."""
    s = re.sub(r"(\.\d+)?(Z|[+-]\d\d:?\d\d)?$", "", str(s).strip().replace(" ", "T"))
    return datetime.fromisoformat(s).replace(tzinfo=UTC)


def _r(v, nd=1):
    return None if v is None else round(float(v), nd)


def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None


# ---- reading the sources
def fetch(url, timeout=TIMEOUT):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=timeout) as r:
        return r.read()


def fetch_many(jobs, getter=fetch, budget=BUDGET):
    """{name: url} -> ({name: bytes}, {name: error}). Every request starts at once in its own thread (PER_HOST at a time
    at one host) and is tried once; one that has not answered when the budget is over counts as failed."""
    got, bad = {}, {}
    gates = {u.split("/")[2]: threading.Semaphore(PER_HOST) for u in jobs.values()}
    end = time.monotonic() + budget

    def run(name, url):
        try:
            with gates[url.split("/")[2]]:
                if time.monotonic() >= end:
                    raise TimeoutError("not started in the time allowed")
                data = getter(url)
            got[name] = data
        except Exception as e:  # noqa: BLE001
            bad[name] = (str(e) or type(e).__name__)[:200]
    threads = [threading.Thread(target=run, args=kv, daemon=True) for kv in jobs.items()]
    for t in threads:
        t.start()
    for t in threads:
        t.join(max(0.0, end - time.monotonic()))
    got, bad = dict(got), dict(bad)
    for name in jobs:
        if name not in got:
            bad.setdefault(name, f"no answer within {budget:g} s")
    return got, bad


def urls(now):
    """Every request of one run -> {name: url}."""
    d0, d1 = f"{now - timedelta(days=7):%Y-%m-%d}T00:00:00Z", f"{now:%Y-%m-%d}T23:59:59Z"
    h0, n1 = f"{now - timedelta(days=7):%Y-%m-%dT%H}:00:00Z", f"{now:%Y-%m-%dT%H:%M}:00Z"
    o0 = f"{now - timedelta(minutes=150):%Y-%m-%dT%H:%M}:00Z"
    jobs = {"hp30": f"{GFZ}?start={d0}&end={d1}&index=Hp30", "hp60": f"{GFZ}?start={d0}&end={d1}&index=Hp60",
            "dst": f"{USGS}?id=USGS&elements=Dst4,Dst3&sampling_period=60&format=json&starttime={h0}&endtime={n1}",
            "nrcan": NRCAN, "fmi_r": FMI_R, "fmi_rx": FMI_RX, "iuil": IUIL}
    for code, *_ in OBSERVATORIES:
        jobs[f"obs_{code}"] = f"{USGS}?id={code}&elements=X,Y&type=variation&sampling_period=60&format=json&starttime={o0}&endtime={n1}"
    for i in range(3):                      # today's, yesterday's and the day before's file: at least 48 hours
        jobs[f"pcn_{i}"] = f"{PCN}pcn{now - timedelta(days=i):%Y%m%d}q.dat"
    return jobs


def daily_url(now):
    return f"{GFZ}?start={DAILY_FROM}T00:00:00Z&end={now:%Y-%m-%d}T23:59:59Z&index=Hp30"


def fixture_name(url):
    """The file name a saved copy of this request goes by (tests, and swx_now's --raw DIR/swx_geomag/)."""
    if url.startswith(GFZ):
        return "hp60.json" if "index=Hp60" in url else ("hp30_all.json" if f"start={DAILY_FROM}" in url else "hp30.json")
    if url.startswith(USGS):
        code = re.search(r"[?&]id=(\w+)", url)[1]
        return "usgs_dst.json" if code == "USGS" else f"usgs_{code}.json"
    if url.startswith(PCN):
        return url.rsplit("/", 1)[1]
    return {NRCAN: "nrcan.json", FMI_R: "fmi_r.json", FMI_RX: "fmi_rx.json", IUIL: "iuil.txt"}[url]


def file_getter(folder):
    return lambda url: open(os.path.join(folder, fixture_name(url)), "rb").read()


# ---- parsers
def parse_gfz(data, index):
    """GFZ's JSON ({"datetime": [interval starts], index: [values]}) -> [(start, value or None)] in time order."""
    d = json.loads(data)
    rows = []
    for t, v in zip(d["datetime"], d[index]):
        v = _num(v)
        rows.append((ts(t), None if v is None or v < 0 else v))
    return sorted(rows, key=lambda r: r[0])


def parse_usgs(data):
    """The USGS web service's JSON -> ([times], {element: [values or None]})."""
    d = json.loads(data)
    return [ts(t) for t in d["times"]], {v["metadata"]["element"]: [_num(x) for x in v["values"]] for v in d["values"]}


def parse_iuil(text):
    """FMI's IU/IL file -> ([station codes named in its header], [(time, IU, IL, stations)])."""
    stations, rows = re.findall(r"^%\s*([A-Z]{3})\s*\(", text, re.M), []
    for line in text.splitlines():
        p = line.split()
        if len(p) < 8 or line.lstrip().startswith("%"):
            continue
        try:
            t = datetime(*(int(float(x)) for x in p[:6]), tzinfo=UTC)
            iu, il = float(p[6]), float(p[7])
        except ValueError:
            continue
        if math.isfinite(iu) and math.isfinite(il) and abs(iu) < 90000 and abs(il) < 90000:
            rows.append((t, iu, il, int(float(p[8])) if len(p) > 8 else None))
    return stations, sorted(rows, key=lambda r: r[0])


def parse_pcn(text):
    """DTU's IAGA-2002 quick-look file -> [(time, PCN)]; 99999 is a missing value."""
    rows = []
    for m in re.finditer(r"^(\d{4}-\d\d-\d\d) (\d\d:\d\d:\d\d)\.\d+\s+\d+\s+(-?[\d.]+)\s*$", text, re.M):
        v = float(m[3])
        if abs(v) < 90000:
            rows.append((ts(f"{m[1]}T{m[2]}"), v))
    return rows


# ---- one member each: -> (time of the newest value, {its values})
def _grid(rows, step_s):
    """[(start, value or None)] -> (first start, [value or None at every step from it to the last start])."""
    start = rows[0][0]
    out = [None] * (int((rows[-1][0] - start).total_seconds() // step_s) + 1)
    for t, v in rows:
        i = (t - start).total_seconds() / step_s
        if i == int(i):
            out[int(i)] = v
    return start, out


def hp_values(rows, step_s):
    good = [(t, v) for t, v in rows if v is not None]
    if not good:
        raise ValueError("no values in the answer")
    step = timedelta(seconds=step_s)
    t, v = good[-1]
    top = max((r for r in good if r[0] + step > t + step - timedelta(hours=24)), key=lambda r: r[1])
    start, values = _grid(good, step_s)
    return t + step, {"latest": {"start": iso(t), "end": iso(t + step), "value": _r(v, 3)},
                      "max_24h": {"value": _r(top[1], 3), "start": iso(top[0])},
                      "series": {"start": iso(start), "step_s": step_s, "values": [_r(x, 3) for x in values]}}


def dst_values(times, el, kept=None):
    """USGS's two Dst versions -> (time of the newest reading, values). swx_dst.review() says minute by minute which version
    can be read. kept: an offset an earlier run found, {"version", "since", "step_nt"} (dst_offset())."""
    d4, d3 = el.get("Dst4") or [], el.get("Dst3") or []
    rows = [(t, d4[i] if i < len(d4) else None, d3[i] if i < len(d3) else None) for i, t in enumerate(times)]
    rows = [r for r in rows if r[1] is not None or r[2] is not None]
    if not any(r[1] is not None for r in rows) and not (kept and kept["version"] == "Dst4"):
        raise ValueError("no Dst4 values in the answer")
    seen = DST.review(rows, kept)
    now, good, hours = seen["now"], [], {}
    for row, fault in zip(seen["rows"], seen["fault"]):
        v, version = DST.reading(row, fault)
        if v is not None:
            good.append((row[0], v, version))
        hours.setdefault(row[0].replace(minute=0, second=0, microsecond=0), []).append((row, fault))
    pairs = [r for r in seen["rows"] if r[1] is not None and r[2] is not None]
    newest = pairs[-1][0] if now and now["version"] == "unknown" and pairs else (good[-1][0] if good else rows[-1][0])

    def hour(cell):                         # an hour is read from one version throughout, never from both
        faults = {f for _, f in cell or [] if f}
        if not cell or "unknown" in faults or len(faults) > 1:
            return [], None
        fault = faults.pop() if faults else None
        got = [DST.reading(r, fault) for r, _ in cell]
        values = [v for v, _ in got if v is not None]
        return values, next((v for _, v in got if v), None)
    start, cells = _grid(sorted(hours.items()), 3600)
    cells = [hour(c) for c in cells]
    steps = [start + timedelta(hours=i) for i in range(len(cells))]
    full = [(h, *c) for h, c in zip(steps, cells) if len(c[0]) >= 54]        # an hour with nine tenths of its minutes
    end = max((r[0] for r in rows if r[1] is not None), default=rows[-1][0])
    last = [r for r in pairs if r[0] > end - timedelta(minutes=60)]
    check = {"name": "USGS real-time Dst from four stations (Honolulu, San Juan, Hermanus, Kakioka; element Dst4) against "
                     "three (Honolulu, San Juan, Guam; element Dst3)",
             "minutes": len(last), "disagree_at_nt": DST_DISAGREE_NT, "dst4_mean_nt": None, "dst3_mean_nt": None,
             "difference_nt": None, "disagree": None,
             "fault": now["version"] if now else None, "fault_since": iso(now["since"]) if now else None,
             "fault_step_nt": _r(now["step_nt"]) if now else None, "spikes_left_out": len(seen["spikes"]),
             "note": "The means are of both versions over the minutes of the newest hour that have both; disagree is true when "
                     "they differ by 15 nT or more, which also happens for a few hours in a real disturbance and is not a "
                     "fault by itself. fault names the version that jumped by 15 nT or more while the other did not "
                     "(fault_since, fault_step_nt) and has not come back; the reading is then the other version. fault is "
                     "unknown when the two have been apart for 12 hours and nothing says which moved; there is then no "
                     "reading. spikes_left_out counts the minutes in this file's 7 days left out because one version alone "
                     "jumped and came straight back."}
    if len(last) >= 10:
        a, b = sum(p[1] for p in last) / len(last), sum(p[2] for p in last) / len(last)
        check.update(dst4_mean_nt=_r(a), dst3_mean_nt=_r(b), difference_nt=_r(b - a), disagree=abs(b - a) >= DST_DISAGREE_NT)
    values = {"version": None, "stations": None, "latest": None, "last_full_hour": None, "min_24h": None}
    if now and now["version"] == "unknown":
        values["no_reading"] = "USGS's two versions have been 15 nT or more apart for hours and nothing shows which one moved."
    elif good:
        version = good[-1][2]
        low = min((r for r in good if r[0] > newest - timedelta(hours=24)), key=lambda r: r[1])
        values.update(version=version, stations=DST_STATIONS[version], latest={"time": iso(newest), "nt": _r(good[-1][1])},
                      min_24h={"nt": _r(low[1]), "time": iso(low[0]), "version": low[2]})
        if full:
            h, c, v = full[-1]
            values["last_full_hour"] = {"start": iso(h), "mean_nt": _r(sum(c) / len(c)), "minutes": len(c), "version": v}
    return newest, {
        **values,
        "hourly": {"start": iso(start), "step_s": 3600,
                   "mean_nt": [_r(sum(c) / len(c)) if c else None for c, _ in cells],
                   "min_nt": [_r(min(c)) if c else None for c, _ in cells],
                   "minutes": [len(c) for c, _ in cells],
                   "version": [v for _, v in cells],
                   "note": "Each UTC hour's mean and lowest one-minute value, with how many minutes it has and which version "
                           "it was read from; the newest hour is still filling"},
        "cross_check": check}


def dst_kept(release_dir):
    """The offset an earlier run kept -> {"version", "since", "step_nt"} or None. An offset can outlast the 7 days read."""
    try:
        o = json.load(open(os.path.join(release_dir or "", DST_NAME), encoding="utf-8"))["offset"]
        return {"version": o["version"], "since": ts(o["since"]), "step_nt": o["step_nt"]} if o["version"] in ("Dst4", "Dst3", "unknown") else None
    except Exception:  # noqa: BLE001
        return None


def keep_dst(release_dir, dst, now, upload=False):
    """Keep this run's offset (or that there is none) beside the other release files; uploaded only when it changed."""
    if not release_dir or dst.get("stale"):
        return
    c, path = dst["cross_check"], os.path.join(release_dir, DST_NAME)
    offset = {"version": c["fault"], "since": c["fault_since"], "step_nt": c["fault_step_nt"]} if c["fault"] else None
    try:
        old = json.load(open(path, encoding="utf-8"))
    except Exception:  # noqa: BLE001
        old = {"offset": None, "uploaded": True}
    if old.get("offset") == offset and old.get("uploaded", True):
        return
    os.makedirs(release_dir, exist_ok=True)
    doc = {"contract": CONTRACT, "generated": iso(now), "offset": offset,
           "note": "The version of USGS's real-time Dst that is offset from the other, since when and by how much "
                   "(tools/swx_dst.py); null when neither is."}

    def write(**more):
        json.dump({**doc, **more}, open(path, "w", encoding="utf-8", newline="\n"), separators=(",", ":"))
    write()
    if upload and not _upload(path):
        write(uploaded=False)                # tried again at the next run


def observatory_row(times, el):
    pts = [(t, x, y) for t, x, y in zip(times, el.get("X") or [], el.get("Y") or []) if x is not None and y is not None]
    if not pts:
        raise ValueError("no values in the answer")
    newest = pts[-1][0]
    win = [p for p in pts if p[0] > newest - timedelta(minutes=60)]
    if len(win) < 30:
        raise ValueError(f"only {len(win)} minutes in the newest hour")
    rx, ry = (max(p[i] for p in win) - min(p[i] for p in win) for i in (1, 2))
    steps = [math.hypot(b[1] - a[1], b[2] - a[2]) for a, b in zip(win, win[1:]) if b[0] - a[0] == timedelta(minutes=1)]
    return newest, {"time": iso(newest), "minutes": len(win), "range_nt": _r(max(rx, ry)), "range_x_nt": _r(rx), "range_y_nt": _r(ry),
                    "max_change_nt_per_min": _r(max(steps)) if steps else None}


def observatories_values(got, bad, now, limit):
    rows, newest = [], None
    for code, name, lat, lon in OBSERVATORIES:
        row = {"id": code, "name": name, "lat": lat, "lon": lon}
        try:
            if f"obs_{code}" not in got:
                raise RuntimeError(bad.get(f"obs_{code}", "not read"))
            t, vals = observatory_row(*parse_usgs(got[f"obs_{code}"]))
            if now - t > limit:
                raise RuntimeError(f"newest value {iso(t)} is too old")
            rows.append({**row, "stale": False, **vals})
            newest = max(newest or t, t)
        except Exception as e:  # noqa: BLE001
            rows.append({**row, "stale": True, "error": (str(e) or type(e).__name__)[:200]})
    if newest is None:
        raise RuntimeError("no observatory has a current reading: " + "; ".join(f"{r['id']} {r['error'][:60]}" for r in rows)[:240])
    return newest, {"observatories_read": sum(not r["stale"] for r in rows), "observatories": rows}


def zones_values(data):
    d = json.loads(data)
    t = datetime.strptime(d["datetime"].strip(), "%Y-%m-%d %H:%M").replace(tzinfo=UTC)

    def level(n):
        return {"level": n, "word": ZONE_WORDS.get(n)} if isinstance(n, int) and not isinstance(n, bool) else None

    def pair(block, key):
        return {"mean": level(((d.get(block) or {}).get(key) or {}).get("mean")), "max": level(((d.get(block) or {}).get(key) or {}).get("max"))}
    zones = [{"key": k, "zone": name, "current": level((d.get("current") or {}).get(k)),
              "review_6h": pair("review_6", k), "review_24h": pair("review_24", k)} for k, name in ZONES]
    if not any(z["current"] for z in zones):
        raise ValueError("no current level in the answer")
    forecast = {"issued": iso(t), "note": "NRCan's forecast of the mean and the highest level in each zone over the next 6 "
                "and 24 hours, with NRCan's own warning flag as given. A forecast, not a measurement.",
                "warning_next_6h": (d.get("forecast_6") or {}).get("warning"), "warning_next_24h": (d.get("forecast_24") or {}).get("warning"),
                "zones": [{"key": k, "zone": name, "next_6h": pair("forecast_6", k), "next_24h": pair("forecast_24", k)} for k, name in ZONES]}
    return t, {"zones": zones, "forecast": forecast if d.get("forecast_6") or d.get("forecast_24") else None}


def fmi_values(r_data, rx_data, rx_error):
    r = json.loads(r_data)["data"]
    rx, issued = {}, None
    if rx_data is not None:
        try:
            doc = json.loads(rx_data)
            rx, issued = doc["data"], ts((doc.get("info") or {}).get("issued")) if (doc.get("info") or {}).get("issued") else None
        except Exception as e:  # noqa: BLE001
            rx_error = (str(e) or type(e).__name__)[:200]

    def val(code, key):
        v = (rx.get(code) or {}).get(key) or {}
        level = v.get("activity level")
        return {"value": _num(v.get("value")), "level": None if level in (None, "Null") else level}
    rows, newest = [], None
    for code in list(r) + [c for c in rx if c not in r]:
        s = r.get(code) or {}
        t = ts(s["Time"]) if s.get("Time") else None
        row = {"id": code, "station": s.get("Station") or (rx.get(code) or {}).get("station"),
               "lat": s.get("Geographic latitude"), "lon": s.get("Geographic longitude"), "time": iso(t), "r": _num(s.get("R-index")),
               "limit_lower": s.get("Limit value lower"), "limit_higher": s.get("Limit value higher"),
               "fmi_class": s.get("Probability of auroras")}
        if code in rx:
            row["rx_previous_hour"] = val(code, "RX")
        rows.append(row)
        if t and row["r"] is not None:
            newest = max(newest or t, t)
    if newest is None:
        raise ValueError("no R-index value in the answer")
    out = {"stations_with_value": sum(x["r"] is not None for x in rows), "stations": rows, "forecast": None}
    if rx:
        out["forecast"] = {"issued": iso(issued), "note": "FMI's lowest and highest predicted RX for the hour after issued, by "
                           "station, with FMI's activity level in words. A forecast, not a measurement.",
                           "stations": [{"id": c, "station": (rx[c] or {}).get("station"), "rx_min": val(c, "RXmin"),
                                         "rx_max": val(c, "RXmax")} for c in rx]}
    if rx_error:
        out["rx_error"] = rx_error
    return newest, out


def iuil_values(text):
    stations, rows = parse_iuil(text)
    if not rows:
        raise ValueError("no rows in the file")
    newest, iu, il, n = rows[-1]
    day = [r for r in rows if r[0] > newest - timedelta(hours=24)]
    hi, lo = max(day, key=lambda r: r[1]), min(day, key=lambda r: r[2])
    bins = {}
    for t, a, b, _ in day:
        bins.setdefault(t.replace(minute=t.minute - t.minute % 10, second=0, microsecond=0), []).append((a, b))
    start, cells = _grid(sorted(bins.items()), 600)
    return newest, {
        "stations": stations, "latest": {"time": iso(newest), "iu_nt": _r(iu), "il_nt": _r(il), "stations_used": n},
        "iu_max_24h": {"nt": _r(hi[1]), "time": iso(hi[0])}, "il_min_24h": {"nt": _r(lo[2]), "time": iso(lo[0])},
        "by_10min": {"start": iso(start), "step_s": 600, "iu_max_nt": [_r(max(x[0] for x in c)) if c else None for c in cells],
                     "il_min_nt": [_r(min(x[1] for x in c)) if c else None for c in cells]}}


def pcn_values(texts):
    rows = sorted({t: v for text in texts for t, v in parse_pcn(text)}.items())
    if not rows:
        raise ValueError("no values in the files")
    newest, last = rows[-1]
    top = max((r for r in rows if r[0] > newest - timedelta(hours=24)), key=lambda r: r[1])
    bins = {}
    for t, v in rows:
        if t > newest - timedelta(hours=48):
            bins.setdefault(t.replace(minute=t.minute - t.minute % 15, second=0, microsecond=0), []).append(v)
    start, cells = _grid(sorted(bins.items()), 900)
    return newest, {"latest": {"time": iso(newest), "value": _r(last, 2)}, "max_24h": {"value": _r(top[1], 2), "time": iso(top[0])},
                    "by_15min": {"start": iso(start), "step_s": 900,
                                 "mean": [_r(sum(c) / len(c), 2) if c and len(c) >= 8 else None for c in cells],
                                 "note": "Mean of each quarter hour's one-minute values; null when fewer than 8 of its 15 "
                                         "minutes have a value"}}


# ---- the block
def collect(now, getter=fetch, also=None, budget=BUDGET, dst_offset=None):
    """Read every source once -> (the geomag block, its entries for sources, {request name: bytes}). also: more requests
    ({name: url}) to make in the same pass. dst_offset: dst_kept(). A member whose source failed or is too old is stale and has no values."""
    got, bad = fetch_many({**urls(now), **(also or {})}, getter, budget)

    def text(name):
        return got[name].decode("utf-8", "replace")
    builders = {
        "hp30": lambda: hp_values(parse_gfz(got["hp30"], "Hp30"), 1800),
        "hp60": lambda: hp_values(parse_gfz(got["hp60"], "Hp60"), 3600),
        "dst_usgs": lambda: dst_values(*parse_usgs(got["dst"]), dst_offset),
        "usgs_observatories": lambda: observatories_values(got, bad, now, timedelta(minutes=MEMBERS["usgs_observatories"]["limit_min"])),
        "zones_canada": lambda: zones_values(got["nrcan"]),
        "fmi_r": lambda: fmi_values(got["fmi_r"], got.get("fmi_rx"), bad.get("fmi_rx")),
        "image_iu_il": lambda: iuil_values(text("iuil")),
        "pcn": lambda: pcn_values([text(n) for n in ("pcn_0", "pcn_1", "pcn_2") if n in got]),
    }
    block = {"generated": iso(now), "reading": READING}
    for key, spec in MEMBERS.items():
        base, newest = dict(spec["base"]), None
        try:
            missing = [n for n in spec["needs"] if n not in got]
            if missing:
                raise RuntimeError("; ".join(bad.get(n, "not read") for n in missing))
            if key == "pcn" and not any(n in got for n in ("pcn_0", "pcn_1", "pcn_2")):
                raise RuntimeError(bad.get("pcn_0", "not read"))
            newest, values = builders[key]()
            if now - newest > timedelta(minutes=spec["limit_min"]):
                raise RuntimeError(f"newest value {iso(newest)} is more than {spec['limit_min']} minutes old")
            block[key] = {**base, "time": iso(newest), "stale": False, **values}
        except Exception as e:  # noqa: BLE001
            block[key] = {**base, "time": iso(newest), "stale": True, "error": (str(e) or type(e).__name__)[:300]}
    sources = []
    for sid, meta in SOURCES.items():
        mine = [k for k, spec in MEMBERS.items() if spec["base"]["source"] == sid]
        errors = [f"{k}: {block[k]['error']}" for k in mine if block[k]["stale"]]
        sources.append({"id": sid, **meta, "members": mine, "fetched": iso(now) if len(errors) < len(mine) else None,
                        "stale": bool(errors), "error": "; ".join(errors)[:400] or None})
    return block, sources, got


# ---- Hp30 by UTC day, for trends
def daily_rows(rows):
    """[(interval start, Hp30 or None)] -> one row per UTC day: the day's highest and mean Hp30 and how many values it has."""
    days = {}
    for t, v in rows:
        if v is not None:
            days.setdefault(t.date().isoformat(), []).append(v)
    return [{"day": d, "hp30_max": round(max(v), 3), "hp30_mean": round(sum(v) / len(v), 3), "n": len(v)} for d, v in sorted(days.items())]


def _cached_daily(release_dir):
    try:
        old = json.load(open(os.path.join(release_dir or "", DAILY_NAME), encoding="utf-8"))
        return old if old["days"] and old["series_read"] else None
    except Exception:  # noqa: BLE001
        return None


def daily_due(release_dir, now):
    """Is the whole series due to be read from GFZ again (no kept copy, or one older than DAILY_AGE)?"""
    old = _cached_daily(release_dir)
    return old is None or now - ts(old["series_read"]) >= DAILY_AGE


def hp30_daily(release_dir, now, whole=None, recent=None, upload=False):
    """The daily Hp30 file -> dict, or None when there is nothing to write. whole: GFZ's answer for the whole series since
    DAILY_FROM (bytes), given when it was read this run; it is then kept in the release cache and, with upload, in
    release swx-data-history. recent: this run's 7-day rows, which replace the same days so the newest days stay current."""
    doc = _cached_daily(release_dir)
    if whole is not None:
        try:
            rows = daily_rows(parse_gfz(whole, "Hp30"))
            expected = (now.date() - date.fromisoformat(DAILY_FROM)).days
            if len(rows) < DAILY_MIN_SHARE * expected:
                raise RuntimeError(f"only {len(rows)} of about {expected} days parsed")
            doc = {"series_read": iso(now), "days": rows}
            if release_dir:
                os.makedirs(release_dir, exist_ok=True)
                path = os.path.join(release_dir, DAILY_NAME)
                json.dump(_daily_doc(doc, now), open(path, "w", encoding="utf-8", newline="\n"), separators=(",", ":"))
                if upload:
                    _upload(path)
        except Exception as e:  # noqa: BLE001
            print(f"::warning::swx_geomag: Hp30 series since {DAILY_FROM} not read: {str(e)[:200]}")
    days = {r["day"]: r for r in (doc or {}).get("days") or []}
    for r in daily_rows(recent or []):
        if r["n"] >= days.get(r["day"], {}).get("n", 0):       # a day only gains values, so fewer means a cut-off answer
            days[r["day"]] = r
    if not days:
        return None
    return _daily_doc({"series_read": (doc or {}).get("series_read"), "days": [days[d] for d in sorted(days)]}, now)


def _daily_doc(doc, now):
    return {"contract": CONTRACT, "generated": iso(now), "series_read": doc["series_read"],
            "from": doc["days"][0]["day"], "to": doc["days"][-1]["day"],
            "source": {"id": "gfz-hpo", **SOURCES["gfz-hpo"]},
            "note": "One row per UTC day: hp30_max and hp30_mean are the highest and the mean of the day's 30-minute Hp30 "
                    "values, n is how many of its 48 values the day has (the newest day is still filling). Hp30 is a "
                    "planetary index in Kp units, open-ended above 9; it is not NOAA's G scale and no G level is derived "
                    "from it. The newest days are GFZ's nowcast values, which GFZ revises. series_read is when the whole "
                    "series was last read from GFZ; the last 7 days are read again at every run.",
            "days": doc["days"]}


def _upload(path):
    tag = "swx-data-history"
    try:
        if subprocess.run(["gh", "release", "view", tag, "-R", REPO], capture_output=True, timeout=60).returncode != 0:
            subprocess.run(["gh", "release", "create", tag, "-R", REPO, "--title", "Space weather history (Kp, Ap, F10.7 by day)",
                            "--notes", "Kp, Ap and F10.7 by UTC day from GFZ Potsdam's index file (CC BY 4.0), rebuilt daily.",
                            "--latest=false"], check=True, capture_output=True, timeout=60)
        subprocess.run(["gh", "release", "upload", tag, path, "-R", REPO, "--clobber"], check=True, capture_output=True, timeout=120)
        return True
    except Exception as e:  # noqa: BLE001
        print(f"::warning::swx_geomag: {os.path.basename(path)} not uploaded: {e}")
        return False


def attach(cur, release_dir, site_dir, now, upload=False, raw=None, getter=None):
    """Add geomag and its sources to the current file's dict, and write data/swx/hp30-daily.json under site_dir.
    -> the geomag block, or None when nothing was added. Never raises. raw: swx_now's --raw folder; the sources are then
    read from its swx_geomag/ folder (file names as fixture_name gives them), and left out when there is none."""
    try:
        t0 = time.monotonic()
        if raw:
            if not os.path.isdir(os.path.join(raw, "swx_geomag")):
                return None
            getter = getter or file_getter(os.path.join(raw, "swx_geomag"))
        also = {"hp30_all": daily_url(now)} if daily_due(release_dir, now) else {}
        block, sources, got = collect(now, getter or fetch, also, dst_offset=dst_kept(release_dir))
        keep_dst(release_dir, block["dst_usgs"], now, upload)
        try:
            recent = parse_gfz(got["hp30"], "Hp30") if "hp30" in got else None
        except Exception:  # noqa: BLE001
            recent = None
        daily = hp30_daily(release_dir, now, got.get("hp30_all"), recent, upload)
        if daily:
            out = os.path.join(site_dir, "data", "swx")
            os.makedirs(out, exist_ok=True)
            json.dump(daily, open(os.path.join(out, DAILY_NAME), "w", encoding="utf-8", newline="\n"), separators=(",", ":"))
            block["hp30_daily"] = {"file": f"{SITE_URL}/data/swx/{DAILY_NAME}", "from": daily["from"], "to": daily["to"],
                                   "note": "Highest and mean Hp30 by UTC day (GFZ Potsdam, CC BY 4.0)"}
        cur["geomag"] = block
        cur.setdefault("sources", []).extend(sources)
        stale = [s["id"] for s in sources if s["stale"]]
        print(f"swx_geomag: {len(sources) - len(stale)} of {len(sources)} sources read in {time.monotonic() - t0:.1f} s"
              + (f"; stale: {', '.join(stale)}" if stale else ""))
        for s in sources:
            if s["stale"]:
                print(f"::warning::swx_geomag: {s['id']}: {s['error']}")
        return block
    except Exception as e:  # noqa: BLE001
        print(f"::warning::swx_geomag: left out of this run: {(str(e) or type(e).__name__)[:200]}")
        return None
