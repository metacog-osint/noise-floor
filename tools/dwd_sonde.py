#!/usr/bin/env python3
"""dwd_sonde.py: radiosonde soundings from the WMO network (DWD open data, BUFR) -> "winds lost while temperature
continues" flags for one UTC day.

A GNSS-tracked radiosonde gets its wind from its own satellite fixes. When the fix fails, the station's ground system
stops reporting wind (and, in high-resolution BUFR, the sonde's position), while the temperature sensor carries on.
So a sounding whose winds stop well below the top of its temperature profile marks lost GNSS, measured and quality
controlled by the operator, independent of SondeHub's amateur receivers. Method and first results:
docs/validation/radiosonde-wmo.md.

Source: Deutscher Wetterdienst (DWD) open data, opendata.dwd.de/weather/weather_reports/radiosonde/bufr/ (CC BY 4.0,
no registration): radiosonde BUFR relayed from the WMO Global Telecommunication System, a new file every few minutes,
about two days kept. Credit "Deutscher Wetterdienst (DWD), CC BY 4.0" on anything published.

Two steps:
  fetch  List the DWD folder, download each file not seen before, one at a time, decode it with ecCodes and keep only
         the reduced soundings (header and per-level time, pressure, height, temperature, wind, position) under
         --cache as <file>.jsonl.gz. The raw file is not kept. DWD keeps about two days, so fetch must run at least
         daily or days are lost.
  day    For each UTC day named (default: yesterday), read the cache, keep one sounding per station and launch (the
         message with most levels), and write <out>/<day>.wmo-sonde.json. A sounding belongs to the day of its
         nominal time: launch plus 75 minutes, rounded down to 00, 06, 12 or 18Z (as tools/sonde_daily.py).

Eligible soundings: tracked by satellite navigation (WMO common code table C-7, TTSS 8), high resolution (500 levels
or more) with a time on 90% of levels or more, in template 3 09 052 or 3 09 057. Radar-tracked soundings (TTSS 2, 3:
most of Russia) and soundings converted from TEMP (tens of levels, no per-level time, as Saudi Arabia's) are kept and
described but never flagged: their winds do not depend on GNSS, or their levels are too sparse.

Flags on eligible soundings (thresholds set 18 Dec 2026, before any check beyond that day; see the validation note):
  wind_lost   the highest level with a wind is 2 km or more below the highest level with a temperature, and no wind
              returns above it. Onset: geopotential height and pressure of the last level with a wind.
  wind_gap    a stretch of 2 km or more with temperature but no wind, after which winds return.
  jumps       the per-level position moves faster than 150 m/s over 10 s or more, at 3 steps or more (levels in time
              order only: the significant levels some centres append at the end are skipped; displacements beyond
              20 degrees of latitude or 40 of longitude are fill values, such as -90/-180, and are skipped too).
Descent profiles (template 3 09 056, sent apart by some services) are left out.

  python tools/dwd_sonde.py fetch [--cache DIR] [--pause S] [--limit N] [--since YYYY-MM-DD]
  python tools/dwd_sonde.py day [DAY | START:END ...] [--fetch] [--upload] [--force] [--cache DIR] [--out DIR]
                                [--sites PATH]

Daily (.github/workflows/wmo-sonde.yml): `day --fetch --upload` for yesterday, which fetches only the files issued
from 22:00 UTC the day before to 03:00 UTC the day after, and uploads <day>.wmo-sonde.json to the release
wmo-sonde-data (CC BY 4.0). A day already in the release is skipped unless --force.

ecCodes is needed for fetch only: `pip install eccodes` (binary wheels include the library). The day step and the
tests need no ecCodes.
"""
import argparse
import gzip
import json
import math
import os
import re
import sys
import subprocess
import time
import urllib.request
from datetime import date, datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = "https://opendata.dwd.de/weather/weather_reports/radiosonde/bufr/"
UA = "noisefloor/1.0 (+https://github.com/metacog-osint/noise-floor)"
REPO = "metacog-osint/noise-floor"
NF_RELEASES = f"https://github.com/{REPO}/releases/download"
TAG = "wmo-sonde-data"
TITLE = "Radiosonde winds lost (WMO network, DWD open data)"
NOTES = ("Noisefloor's day files from the WMO radiosonde network as relayed by Deutscher Wetterdienst's open data, one per "
         "UTC day: <day>.wmo-sonde.json (contract wmo-sonde-1), one record per station and launch with its tracking "
         "technique and sonde type, and for GNSS-tracked full-resolution soundings the flags wind_lost (winds stop 2 km "
         "or more below the top of the temperature profile), wind_gap and jumps. Method: tools/dwd_sonde.py; "
         "docs/validation/radiosonde-wmo.md. Source: Deutscher Wetterdienst (DWD), CC BY 4.0; radiosonde reports from "
         "the WMO Global Telecommunication System. Licence of these files: CC BY 4.0.")
VERSION = "wmo-sonde-1"
LICENCE = "CC BY 4.0"
CREDIT = "Deutscher Wetterdienst (DWD), CC BY 4.0; radiosonde reports from the WMO Global Telecommunication System"

MIN_LEVELS = 500        # high resolution: converted TEMP reports have tens of levels
TIME_SHARE = 0.9        # share of levels with a time
WIND_LOST_KM = 2.0      # wind top this far below the temperature top
GAP_KM = 2.0            # a mid-flight stretch without wind
JUMP_MS = 150.0         # implied horizontal speed between per-level positions
JUMP_MIN_S = 10.0       # over at least this many seconds
JUMP_MIN_STEPS = 3      # one fast step alone is a glitch (a bad level), not a moved position
FILL_DEG = (20.0, 40.0) # a displacement beyond this (lat, lon degrees) is a fill value such as -90/-180, not a position
DESCENT = 309056        # descent profiles (sent by some services as separate messages): left out
TEMPLATES = (309052, 309057)
TRACKING = {0: "no wind finding", 1: "optical direction finding", 2: "radio direction finding", 3: "radar ranging",
            5: "VLF-Omega", 6: "Loran-C", 7: "wind profiler", 8: "satellite navigation", 19: "not specified"}
GNSS = 8

LEVEL_KEYS = {"t": "timePeriod", "p": "pressure", "z": "nonCoordinateGeopotentialHeight",
              "dlat": "latitudeDisplacement", "dlon": "longitudeDisplacement", "T": "airTemperature",
              "wd": "windDirection", "ws": "windSpeed"}
HEAD_KEYS = {"block": "blockNumber", "number": "stationNumber", "sonde_type": "radiosondeType",
             "tracking": "trackingTechniqueOrStatusOfSystem", "termination": "reasonForTermination",
             "year": "year", "month": "month", "day": "day", "hour": "hour", "minute": "minute", "second": "second",
             "lat": "latitude", "lon": "longitude", "elevation": "heightOfStationGroundAboveMeanSeaLevel"}
FILE_RE = re.compile(r'href="(Z__C_EDZW_(\d{14})_[^"]*?\.bin)"')


# ---------------------------------------------------------------- listing, fetch and decode (network, ecCodes)

def listing(html):
    """(href, issued 'YYYYMMDDhhmmss') for each dated file in the DWD folder listing; the 'latest' alias is skipped."""
    return [(m.group(1), m.group(2)) for m in FILE_RE.finditer(html)]


def local_name(href):
    return urllib.request.unquote(href)


def get(url, tries=4, timeout=120, sleep=time.sleep):
    err = None
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001
            err = e
            sleep(10 * (k + 1))
    raise RuntimeError(f"{url}: {err}")


def _clean(v, missing):
    if v is None:
        return None
    if isinstance(v, float) and (v != v or v == missing or abs(v) > 1e90):
        return None
    if isinstance(v, int) and abs(v) >= 2147483647:
        return None
    return v


def decode(path):
    """Every message in a BUFR file as a reduced sounding dict (see HEAD_KEYS, LEVEL_KEYS). Needs ecCodes."""
    import eccodes as ec  # only fetch needs it

    missing = ec.CODES_MISSING_DOUBLE

    def val(h, key):
        try:
            n = ec.codes_get_size(h, key)
        except Exception:  # noqa: BLE001
            return None
        try:
            if n > 1:
                return [_clean(x.item() if hasattr(x, "item") else x, missing) for x in ec.codes_get_array(h, key)]
            v = ec.codes_get(h, key)
            return _clean(v.item() if hasattr(v, "item") else v, missing)
        except Exception:  # noqa: BLE001
            return None

    out = []
    with open(path, "rb") as fh:
        while True:
            try:
                h = ec.codes_bufr_new_from_file(fh)
            except Exception:  # noqa: BLE001  (a truncated last message)
                break
            if h is None:
                break
            try:
                ec.codes_set(h, "unpack", 1)
                nsub = ec.codes_get(h, "numberOfSubsets")
                if nsub > 1 and ec.codes_get(h, "compressedData"):
                    continue  # compressed multi-station messages: not seen in this feed's soundings
                desc = [int(x) for x in ec.codes_get_array(h, "unexpandedDescriptors")]
                for s in range(1, nsub + 1):
                    pre = "" if nsub == 1 else f"/subsetNumber={s}/"  # bulletins converted from TEMP: one per subset
                    rec = {"desc": desc}
                    for k, key in HEAD_KEYS.items():
                        v = val(h, pre + key)
                        rec[k] = v[0] if isinstance(v, list) else v
                    for k, key in LEVEL_KEYS.items():
                        v = val(h, pre + key)
                        rec[k] = v if isinstance(v, list) else ([] if v is None else [v])
                    out.append(rec)
            except Exception:  # noqa: BLE001  (one bad message must not stop the file)
                continue
            finally:
                ec.codes_release(h)
    return out


def _decode_to_cache(job):
    """Decode one downloaded file into its cache file and remove the download (a worker in fetch's pool)."""
    raw, dest = job
    try:
        recs = decode(raw)
    finally:
        os.remove(raw)
    with gzip.open(dest + ".part", "wt", encoding="utf-8") as f:
        for r in recs:
            f.write(json.dumps(r, separators=(",", ":")) + "\n")
    os.replace(dest + ".part", dest)
    return len(recs)


def in_window(issued, since=None, until=None):
    """Whether a file issued at 'YYYYMMDDhhmmss' falls in [since, until); bounds are prefixes of any length."""
    return (not since or issued[:len(since)] >= since) and (not until or issued[:len(until)] < until)


def fetch(cache, pause=1.0, limit=None, since=None, until=None, workers=None, log=print):
    """Download each DWD file not seen before (issued in [since, until) when given, as 'YYYYMMDD' or 'YYYYMMDDhh'),
    one at a time; then decode them with ecCodes, in parallel, into the cache. Returns the number of new files."""
    import multiprocessing as mp

    os.makedirs(cache, exist_ok=True)
    files = listing(get(BASE).decode("utf-8", "replace"))
    jobs = []
    for href, issued in files:
        if not in_window(issued, since, until):
            continue
        name = local_name(href)
        dest = os.path.join(cache, name + ".jsonl.gz")
        if os.path.exists(dest):
            continue
        raw = os.path.join(cache, name + ".bin.part")
        with open(raw, "wb") as f:
            f.write(get(BASE + href))
        jobs.append((raw, dest))
        if limit and len(jobs) >= limit:
            break
        time.sleep(pause)
    if jobs:
        with mp.Pool(workers or os.cpu_count() or 2) as pool:
            msgs = sum(pool.map(_decode_to_cache, jobs))
    else:
        msgs = 0
    log(f"fetch: {len(files)} files listed, {len(jobs)} new, {msgs} messages")
    return len(jobs)


def fetch_window(day):
    """The files that carry a day's soundings: issued from 22:00 UTC the day before (the 00Z launches) to 03:00 UTC
    the day after (late 18Z bulletins)."""
    d0 = date.fromisoformat(day)
    return (d0 - timedelta(1)).strftime("%Y%m%d") + "22", (d0 + timedelta(1)).strftime("%Y%m%d") + "03"


def published(name):
    """The day file as published in the release (dict), or None when it is not there or cannot be read."""
    try:
        req = urllib.request.Request(f"{NF_RELEASES}/{TAG}/{name}", headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())
    except Exception:  # noqa: BLE001
        return None


def gh(*args, check=True):
    r = subprocess.run(["gh", *args], capture_output=True, text=True)
    if check and r.returncode:
        raise RuntimeError(f"gh {' '.join(args[:2])}: {r.stderr.strip()[:300]}")
    return r


def upload(path):
    if gh("release", "view", TAG, "-R", REPO, "--json", "tagName", check=False).returncode:
        gh("release", "create", TAG, "-R", REPO, "--title", TITLE, "--notes", NOTES, "--latest=false")
    gh("release", "upload", TAG, "-R", REPO, "--clobber", path)


# ---------------------------------------------------------------- per-sounding tests (pure)

def std_height(p_pa):
    """ICAO standard-atmosphere height (m) for a pressure in Pa; for levels that give no height."""
    if p_pa is None or p_pa <= 0:
        return None
    p = p_pa / 100.0
    if p > 226.32:
        return 44330.8 * (1 - (p / 1013.25) ** 0.190263)
    return 11000 + 6341.6 * math.log(226.32 / p)


def station_id(rec):
    if rec.get("block") is None or rec.get("number") is None:
        return None
    return f"{int(rec['block']):02d}{int(rec['number']):03d}"


def launch_time(rec):
    try:
        return datetime(int(rec["year"]), int(rec["month"]), int(rec["day"]), int(rec["hour"]), int(rec["minute"]),
                        int(rec.get("second") or 0), tzinfo=timezone.utc)
    except (TypeError, ValueError, KeyError):
        return None


def nominal(launch):
    """The synoptic time a launch reports for: launch + 75 min, rounded down to 00, 06, 12 or 18Z."""
    t = launch + timedelta(minutes=75)
    return t.replace(hour=t.hour - t.hour % 6, minute=0, second=0, microsecond=0)


def _col(rec, k, n):
    v = rec.get(k) or []
    if len(v) == 1 and n > 1:
        v = v * n  # a value packed once for all levels
    return (list(v) + [None] * n)[:n]


def levels(rec):
    """Per-level dicts with a height (geopotential, else from pressure), in message order."""
    n = len(rec.get("p") or [])
    cols = {k: _col(rec, k, n) for k in LEVEL_KEYS}
    out = []
    for i in range(n):
        z = cols["z"][i] if cols["z"][i] is not None else std_height(cols["p"][i])
        out.append({k: cols[k][i] for k in LEVEL_KEYS} | {"h": z})
    return out


def wind_profile(levs):
    """wind_lost and wind_gap from the levels with a temperature and a height, ordered by height."""
    tl = sorted((lv for lv in levs if lv["T"] is not None and lv["h"] is not None), key=lambda lv: lv["h"])
    if not tl:
        return None, None, None, None
    t_top = tl[-1]["h"]
    winds = [lv for lv in tl if lv["ws"] is not None]
    w_top = winds[-1] if winds else None
    lost = None
    if w_top is None:
        if t_top - tl[0]["h"] >= WIND_LOST_KM * 1000:
            lost = {"at_km": round(tl[0]["h"] / 1000, 2), "at_hpa": _hpa(tl[0]["p"]),
                    "below_top_km": round((t_top - tl[0]["h"]) / 1000, 2), "no_wind": True}
    elif t_top - w_top["h"] >= WIND_LOST_KM * 1000:
        lost = {"at_km": round(w_top["h"] / 1000, 2), "at_hpa": _hpa(w_top["p"]),
                "below_top_km": round((t_top - w_top["h"]) / 1000, 2), "time_s": w_top["t"]}
    gap = None
    last = None
    for lv in tl:
        if lv["ws"] is None:
            continue
        if last is not None and lv["h"] - last["h"] >= GAP_KM * 1000 and (gap is None or
                                                                          lv["h"] - last["h"] > gap["_d"]):
            gap = {"from_km": round(last["h"] / 1000, 2), "to_km": round(lv["h"] / 1000, 2), "_d": lv["h"] - last["h"]}
        last = lv
    if gap:
        gap.pop("_d")
    return round(t_top / 1000, 2), (round(w_top["h"] / 1000, 2) if w_top else None), lost, gap


def _hpa(p):
    return None if p is None else round(p / 100, 1)


def position_jumps(levs, lat0):
    """Steps between per-level positions faster than JUMP_MS over JUMP_MIN_S or more; levels in time order only."""
    c = math.cos(math.radians(lat0 or 0))
    pts = []
    tmax = None
    bad = 0
    for lv in levs:
        if lv["t"] is None or lv["dlat"] is None or lv["dlon"] is None:
            continue
        if abs(lv["dlat"]) > FILL_DEG[0] or abs(lv["dlon"]) > FILL_DEG[1]:
            bad += 1
            continue
        if tmax is not None and lv["t"] < tmax:
            continue  # appended significant levels out of time order
        tmax = lv["t"]
        pts.append((lv["t"], lv["dlat"] * 111195.0, lv["dlon"] * 111195.0 * c))
    if len(pts) < 2:
        return None
    steps, vmax, far = 0, 0.0, 0.0
    j = 0
    for i in range(1, len(pts)):
        far = max(far, math.hypot(pts[i][1], pts[i][2]))
        while j + 1 < i and pts[i][0] - pts[j + 1][0] >= JUMP_MIN_S:
            j += 1
        dt = pts[i][0] - pts[j][0]
        if dt < JUMP_MIN_S:
            continue
        v = math.hypot(pts[i][1] - pts[j][1], pts[i][2] - pts[j][2]) / dt
        vmax = max(vmax, v)
        if v > JUMP_MS:
            steps += 1
    return {"steps": steps, "max_ms": round(vmax, 1), "farthest_km": round(far / 1000, 1), "fill_values": bad}


def summarise(rec, names=None):
    """One sounding record for the day file, or None when it has no station or launch time."""
    st = station_id(rec)
    launch = launch_time(rec)
    if st is None or launch is None or DESCENT in (rec.get("desc") or []):
        return None
    levs = levels(rec)
    n = len(levs)
    template = next((t for t in TEMPLATES if t in (rec.get("desc") or [])), None)
    with_time = sum(1 for lv in levs if lv["t"] is not None)
    with_pos = sum(1 for lv in levs if lv["dlat"] is not None and lv["dlon"] is not None)
    tracking = rec.get("tracking")
    why = None
    if tracking != GNSS:
        why = "not GNSS-tracked" if tracking is not None else "tracking not given"
    elif template is None:
        why = "template not 3 09 052/057"
    elif n < MIN_LEVELS or with_time < TIME_SHARE * n:
        why = "low resolution (converted TEMP)"
    t_top, w_top, lost, gap = wind_profile(levs)
    jumps = position_jumps(levs, rec.get("lat")) if with_pos else None
    out = {
        "station": st, "name": (names or {}).get(st),
        "lat": None if rec.get("lat") is None else round(rec["lat"], 4),
        "lon": None if rec.get("lon") is None else round(rec["lon"], 4),
        "launch": launch.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "sounding": nominal(launch).strftime("%Y-%m-%d %HZ"),
        "tracking": tracking, "tracking_name": TRACKING.get(tracking), "sonde_type": rec.get("sonde_type"),
        "template": template, "levels": n, "levels_with_time": with_time, "levels_with_position": with_pos,
        "top_km": t_top, "wind_top_km": w_top, "termination": rec.get("termination"),
        "eligible": why is None, "why_not": why,
        "wind_lost": lost if why is None else None, "wind_gap": gap if why is None else None,
        "jumps": jumps if why is None and jumps and jumps["steps"] >= JUMP_MIN_STEPS else None,
    }
    return out


def best_per_launch(rows):
    """One record per station and launch: the one with most levels (DWD relays parts and repeats)."""
    best = {}
    for r in rows:
        k = (r["station"], r["launch"])
        if k not in best or r["levels"] > best[k]["levels"]:
            best[k] = r
    return sorted(best.values(), key=lambda r: (r["station"], r["launch"]))


# ---------------------------------------------------------------- day files

def load_names(path):
    try:
        with open(path, encoding="utf-8") as f:
            return {s["id"]: s["name"] for s in json.load(f)["sites"]}
    except (OSError, ValueError, KeyError):
        return {}


def read_cache(cache, day):
    """Reduced soundings from cached files issued from the day before to two days after (late bulletins)."""
    d0 = date.fromisoformat(day)
    stamps = {(d0 + timedelta(k)).strftime("%Y%m%d") for k in (-1, 0, 1, 2)}
    for name in sorted(os.listdir(cache)) if os.path.isdir(cache) else []:
        m = re.match(r"Z__C_EDZW_(\d{8})", name)
        if not name.endswith(".jsonl.gz") or not m or m.group(1) not in stamps:
            continue
        with gzip.open(os.path.join(cache, name), "rt", encoding="utf-8") as f:
            for line in f:
                yield json.loads(line)


def run_day(day, cache, names=None, log=print):
    rows = []
    for rec in read_cache(cache, day):
        s = summarise(rec, names)
        if s and s["sounding"].startswith(day):
            rows.append(s)
    snd = best_per_launch(rows)
    el = [s for s in snd if s["eligible"]]
    counts = {
        "soundings": len(snd), "stations": len({s["station"] for s in snd}),
        "eligible": len(el), "wind_lost": sum(1 for s in el if s["wind_lost"]),
        "wind_gap": sum(1 for s in el if s["wind_gap"]), "jumps": sum(1 for s in el if s["jumps"]),
        "by_tracking": {str(k): sum(1 for s in snd if s["tracking"] == k)
                        for k in sorted({s["tracking"] for s in snd if s["tracking"] is not None})},
    }
    doc = {"day": day, "version": VERSION, "licence": LICENCE, "credit": CREDIT,
           "source": BASE, "method": "tools/dwd_sonde.py; docs/validation/radiosonde-wmo.md",
           "made": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "thresholds": {"min_levels": MIN_LEVELS, "time_share": TIME_SHARE, "wind_lost_km": WIND_LOST_KM,
                          "gap_km": GAP_KM, "jump_ms": JUMP_MS, "jump_min_s": JUMP_MIN_S,
                          "jump_min_steps": JUMP_MIN_STEPS},
           "counts": counts, "soundings": snd}
    log(f"{day}: {counts['soundings']} soundings from {counts['stations']} stations; {counts['eligible']} eligible; "
        f"wind lost {counts['wind_lost']}, gaps {counts['wind_gap']}, jumps {counts['jumps']}")
    return doc


def days_from(args, today):
    if not args:
        return [(today - timedelta(1)).isoformat()]
    out = []
    for x in args:
        if ":" in x:
            s, e = (date.fromisoformat(y) for y in x.split(":"))
            out += [(s + timedelta(i)).isoformat() for i in range((e - s).days + 1)]
        else:
            out.append(date.fromisoformat(x).isoformat())
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("step", choices=["fetch", "day"])
    ap.add_argument("days", nargs="*")
    ap.add_argument("--cache", default=os.path.join(ROOT, "data", "dwd_sonde"))
    ap.add_argument("--out", default=os.path.join(ROOT, "data", "sonde"))
    ap.add_argument("--sites", default=os.path.join(ROOT, "registry", "sonde_sites.json"))
    ap.add_argument("--pause", type=float, default=1.0, help="seconds between downloads")
    ap.add_argument("--limit", type=int, default=None, help="fetch at most this many new files")
    ap.add_argument("--since", default=None, help="fetch only files issued on or after this day (YYYY-MM-DD)")
    ap.add_argument("--fetch", action="store_true", help="day: first fetch the files that carry each day's soundings")
    ap.add_argument("--upload", action="store_true", help=f"day: upload to the release {TAG}")
    ap.add_argument("--force", action="store_true", help="day: remake days already in the release (with --upload)")
    a = ap.parse_args(argv)
    if a.step == "fetch":
        fetch(a.cache, a.pause, a.limit, a.since.replace("-", "") if a.since else None)
        return 0
    names = load_names(a.sites)
    os.makedirs(a.out, exist_ok=True)
    failed = []
    for day in days_from(a.days, datetime.now(timezone.utc).date()):
        name = f"{day}.wmo-sonde.json"
        if a.upload and not a.force and published(name):
            print(f"{day}: {name} is already in {TAG}; nothing to do")
            continue
        try:
            if a.fetch:
                fetch(a.cache, a.pause, a.limit, *fetch_window(day))
            doc = run_day(day, a.cache, names)
            if doc["counts"]["soundings"] == 0:
                raise RuntimeError("no soundings: DWD no longer holds this day, or nothing was fetched")
            path = os.path.join(a.out, name)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(doc, f, separators=(",", ":"))
            if a.upload:
                upload(path)
                print(f"{day}: uploaded {name} to {TAG}")
        except Exception as e:  # noqa: BLE001  (one bad day must not stop the others)
            print(f"{day}: FAILED {e}")
            failed.append(day)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
