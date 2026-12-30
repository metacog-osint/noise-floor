#!/usr/bin/env python3
"""swx_now.py: the current space weather file for the site and for other programs (contract nf-swx/1).

  python3 tools/swx_now.py RELEASE_DIR SITE_DIR [--raw DIR] [--save-raw DIR] [--upload]

Writes SITE_DIR/data/swx/current.json (what is true now), days/<YYYY-MM-DD>.json (one record per UTC day) and
index.json (the days). Every run reads the sources afresh and rebuilds the last seven days from NOAA's own 7-day
series, so a missed run loses nothing; older days come from the swx-data-YYYY-MM releases (<day>.swx.json), where
--upload keeps each day until it is complete. Standard library only: the deploy job runs it before installing anything.

Sources (registry/sources.csv):
  noaa-swpc      NOAA Space Weather Prediction Center, services.swpc.noaa.gov (US Government work, public domain):
                 the NOAA scales now, in the last 24 hours and forecast; planetary Kp observed, estimated and forecast;
                 the 3-Day Forecast; alerts, warnings, watches and summaries; GOES X-ray flares; GOES protons and
                 electrons; real-time solar wind at L1; F10.7; Ap; the 27-day outlook.
  esa-swe-scint  ESA's modelled S4 nowcast, read from the hourly capture this project already keeps (the public data
                 repo), never fetched twice. Published here only as derived values by sector. Always labelled
                 modelled: it is a model output, not a measurement.
  Limb S4 and ROTI day files are this project's own (tools/swx_site.py); their labels are kept word for word.
  icao-swx-advisories  The ICAO space weather advisories of SWPC, PECASUS, ACFJ and CRC from NOAA's bulletin server
                 (tools/swx_icao.py): every bulletin is kept in release swx-advisories-YYYY-MM, and the file carries
                 what each centre stated (effect, level, area, times), credited to the centre.

Rules.
  Levels are NOAA's: scales.G/R/S come from NOAA's own scales file; when it is missing they are worked out from NOAA's
  thresholds (G1-G5 from Kp 5-, 6-, 7-, 8-, 9o = 4.67, 5.67, 6.67, 7.67, 9.0, as the 3-Day Forecast prints "4.67 (G1)";
  R1-R5 from flare class M1, M5, X1, X10, X20; S1-S5 from >= 10 MeV protons at 10, 100, 1,000, 10,000, 100,000 pfu).
  A forecast is always under a key named forecast and never mixed with observed values. NOAA's Kp forecast file marks
  the rest of the current UTC day "estimated", and those rows repeat the 3-Day Forecast's table, so they are forecasts
  here. indices.kp_3h holds observed values only. NOAA's running estimate is scales.G.kp_estimated_now.
  A forecast day is the whole UTC day, midnight to midnight: its highest Kp counts the windows that have ended too, its
  G level is never below that Kp's level, and its R and S percentages are the 3-Day Forecast's own where it has the day.
  effects: one line each for gnss, hf, satcom and spacecraft, written by rule from the levels, following NOAA's scale
  descriptions (https://www.swpc.noaa.gov/noaa-scales-explanation, read 10 Dec 2026). They state what NOAA says a
  level does; they never say space weather caused anything measured elsewhere on this site.
  A source that failed or is old is marked stale, and its values are left out rather than carried forward. Readers
  treat a stale source, or a file older than valid_for_s, as "no current reading", never as "quiet".
"""
import csv
import glob
import gzip
import io
import json
import math
import os
import re
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import swx_series as SER  # noqa: E402
import swx_icao as ICAO  # noqa: E402
import swx_radiation as RAD  # noqa: E402
import swx_ground as GROUND  # noqa: E402
import swx_drag as DRAG  # noqa: E402
import swx_hf as HF  # noqa: E402
import swx_geo as GEO  # noqa: E402
import swx_notices as NOTICES  # noqa: E402

CONTRACT = "nf-swx/1"
UTC = timezone.utc
REPO = "metacog-osint/noise-floor"
SITE_URL = "https://noisefloor.theintelligence.company"
SWPC = "https://services.swpc.noaa.gov/"
ISM = "https://raw.githubusercontent.com/metacog-osint/noise-floor-data/main/ism/"
UA = "noise-floor (space weather collector; https://noisefloor.theintelligence.company)"
VALID_S = 10800
FEEDS = {   # name: (path, minutes after which the newest value counts as stale)
    "scales": ("products/noaa-scales.json", 90), "kp": ("products/noaa-planetary-k-index.json", 400),
    "kp_forecast": ("products/noaa-planetary-k-index-forecast.json", 1500), "kp_1m": ("json/planetary_k_index_1m.json", 60),
    "forecast_3day": ("text/3-day-forecast.txt", 1500), "geomag": ("text/3-day-geomag-forecast.txt", 1800),
    "alerts": ("products/alerts.json", None), "flares": ("json/goes/primary/xray-flares-7-day.json", None),
    "flare_latest": ("json/goes/primary/xray-flares-latest.json", 60),
    "protons": ("json/goes/primary/integral-protons-7-day.json", 60),
    "electrons": ("json/goes/primary/integral-electrons-7-day.json", 60),
    "wind": ("json/rtsw/rtsw_wind_1m.json", 60), "mag": ("json/rtsw/rtsw_mag_1m.json", 60),
    "f107": ("json/f107_cm_flux.json", 2200), "outlook_27d": ("text/27-day-outlook.txt", 12000),
    "xrays": ("json/goes/primary/xrays-7-day.json", 60), "ap_daily": ("text/daily-geomagnetic-indices.txt", 2900),
}
DAY_REV = 2      # day records: 2 adds ap and episodes; a completed day in the release at a lower rev is rebuilt once
G_KP = (4.67, 5.67, 6.67, 7.67, 9.0)
ICAO_NAMES = {"gnss": "GNSS", "hf": "HF radio", "satcom": "SATCOM"}
R_FLUX = (1e-5, 5e-5, 1e-4, 1e-3, 2e-3)
NAMES = ("none", "minor", "moderate", "strong", "severe", "extreme")
S4_LABEL = "Modelled S4 nowcast (ESA Space Weather Service, ISM model): a model output, not a measurement"
S4_CREDIT = "Data provided by the European Space Agency (ESA) as part of its Space Safety Programme (S2P). (c) ESA"
S4_MOD, S4_SEV = 0.5, 0.8     # ICAO's moderate and severe amplitude-scintillation thresholds, for counting cells only
BANDS = (("high north", 60, 90), ("mid north", 30, 60), ("low north", 0, 30), ("low south", -30, 0),
         ("mid south", -60, -30), ("high south", -90, -60))
LONS = (("Americas", -130, -30), ("Europe and Africa", -30, 60), ("Asia and Pacific", 60, 230))
NOAA_SCALES = "https://www.swpc.noaa.gov/noaa-scales-explanation"
SCALES_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "registry", "noaa_scales.json")
HISTORY_NAME = "swx-history.json"          # kept in release swx-data-history; rebuilt when older than HISTORY_AGE
HISTORY_AGE = timedelta(hours=20)
ICAO_SINCE = "2026-12-11"       # the first UTC day on which every run kept the centres' bulletins
ICAO_NOTE = ("What each ICAO space weather centre stated, from its advisories on NOAA's bulletin server, tests left out. The "
             "server keeps only the latest bulletin per office and this file reads it at each run, so an advisory replaced "
             "between two runs is missing; status 'no later advisory on file' marks an event whose next advisory was due and "
             "was not kept. A level is one the centre observed; forecast_level is a forecast and is never shown as observed.")
ICAO_EFFECT_KEY = {"GNSS": "gnss", "HF COM": "hf", "SATCOM": "satcom"}

# What NOAA's scale descriptions say each level does, shortened. Levels that name nothing for a user group are absent.
GNSS_G = {3: "intermittent satellite navigation problems may occur", 4: "satellite navigation may be degraded for hours",
          5: "satellite navigation may be degraded for days"}
GNSS_S = {2: "navigation at polar cap locations may be affected", 3: "navigation position errors are likely",
          4: "increased navigation errors over several days are likely", 5: "navigation becomes extremely difficult"}
GNSS_R = {4: "minor satellite navigation disruptions are possible on the sunlit side of Earth",
          5: "satellite navigation errors increase for several hours on the sunlit side of Earth"}
HF_R = {1: "weak or minor degradation of HF radio on the sunlit side", 2: "limited HF radio blackout on the sunlit side for tens of minutes",
        3: "wide-area HF radio blackout on the sunlit side for about an hour",
        4: "HF radio blackout on most of the sunlit side for one to two hours",
        5: "complete HF radio blackout on the whole sunlit side for a number of hours"}
HF_S = {1: "minor effects on HF radio in the polar regions", 2: "small effects on HF radio through the polar regions",
        3: "degraded HF radio through the polar regions", 4: "HF radio blackout through the polar regions",
        5: "complete HF radio blackout possible through the polar regions"}
HF_G = {2: "HF radio can fade at higher latitudes", 3: "HF radio may be intermittent", 4: "HF radio propagation is sporadic",
        5: "HF radio may be impossible in many areas for one to two days"}
SC_G = {1: "minor effects on satellite operations are possible",
        2: "ground control may need to correct satellite orientation, and drag changes affect orbit predictions",
        3: "surface charging may occur, drag may increase on low-Earth-orbit satellites and orientation may need correcting",
        4: "satellites may see surface charging and tracking problems, and orientation may need correcting",
        5: "satellites may see extensive surface charging and problems with orientation, uplink and downlink, and tracking"}
SC_S = {2: "infrequent single-event upsets are possible", 3: "single-event upsets, noise in imaging systems and a slight loss of solar panel efficiency are likely",
        4: "memory device problems, imaging noise, star-tracker problems and degraded solar panels are possible",
        5: "satellites may be rendered useless, with loss of control, serious imaging noise and permanent solar panel damage possible"}


def iso(t):
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if t else None


def ts(s):
    """NOAA's time strings ('2026-12-10T21:00:00', '2026-12-10 08:34:00.077', '...Z') -> aware UTC datetime."""
    s = re.sub(r"\.\d+$", "", str(s).strip().replace(" ", "T").rstrip("Z"))
    return datetime.fromisoformat(s).replace(tzinfo=UTC)


def g_level(kp):
    return 0 if kp is None else sum(1 for b in G_KP if kp >= b - 1e-6)


def flare_flux(cls):
    m = re.match(r"^\s*([ABCMX])\s*([\d.]+)", cls or "")
    return {"A": 1e-8, "B": 1e-7, "C": 1e-6, "M": 1e-5, "X": 1e-4}[m[1]] * float(m[2]) if m else None


def r_level(cls):
    f = flare_flux(cls)
    return 0 if f is None else sum(1 for b in R_FLUX if f >= b * (1 - 1e-9))


def s_level(pfu):
    return 0 if pfu is None or pfu < 10 else min(5, int(math.floor(math.log10(pfu) + 1e-9)))


def scale_text(letter, n):
    return f"{letter}{n} ({NAMES[n]})" if n else f"below {letter}1"


# ---- reading the sources
def get(url, tries=3, timeout=90):
    last = None
    for k in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=timeout) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(2 * (k + 1))
    raise RuntimeError(f"{url}: {last}")


def fetch_all(raw_dir=None, save_dir=None, now=None):
    """-> ({name: parsed}, {name: {"fetched", "error"}}). With raw_dir, reads saved files (name.json / name.txt)."""
    raw, meta = {}, {}
    for name, (path, _) in FEEDS.items():
        ext = ".txt" if path.endswith(".txt") else ".json"
        try:
            if raw_dir:
                data = open(os.path.join(raw_dir, name + ext), "rb").read()
            else:
                data = get(SWPC + path)
                if save_dir:
                    os.makedirs(save_dir, exist_ok=True)
                    open(os.path.join(save_dir, name + ext), "wb").write(data)
            raw[name] = data.decode("utf-8", "replace") if ext == ".txt" else json.loads(data)
            meta[name] = {"fetched": iso(now or datetime.now(UTC)), "error": None}
        except Exception as e:  # noqa: BLE001
            meta[name] = {"fetched": None, "error": str(e)[:200]}
    return raw, meta


def parse_3day(txt):
    """SWPC's 3-Day Forecast -> issued, the Kp table by 3-hour window, R1-R2, R3+ and S1+ percentages by day."""
    out = {"issued": None, "kp": {}, "r1r2": {}, "r3": {}, "s1": {}}
    m = re.search(r":Issued:\s+(\d{4}) (\w{3}) (\d+) (\d{4}) UTC", txt or "")
    if not m:
        return out
    issued = datetime.strptime(f"{m[1]} {m[2]} {m[3]} {m[4]}", "%Y %b %d %H%M").replace(tzinfo=UTC)
    out["issued"] = iso(issued)
    m = re.search(r"NOAA Kp index breakdown (\w{3}) (\d+)-(\w{3}) (\d+) (\d{4})", txt)
    if not m:
        return out
    cand = []
    for y in (issued.year - 1, issued.year, issued.year + 1):   # the printed year may be the end day's
        try:
            cand.append(datetime.strptime(f"{y} {m[1]} {m[2]}", "%Y %b %d").date())
        except ValueError:
            pass
    d0 = min(cand, key=lambda d: abs((d - issued.date()).days))
    days = [d0 + timedelta(days=i) for i in range(3)]
    for line in txt.splitlines():
        mm = re.match(r"(\d\d)-(\d\d)UT\s+(.*)", line.strip())
        if mm:
            for d, v in zip(days, re.findall(r"(\d\.\d\d)", mm[3])):
                out["kp"][f"{d.isoformat()}T{mm[1]}:00:00Z"] = float(v)
    for key, pat in (("r1r2", r"R1-R2\s+(.*)"), ("r3", r"R3 or greater\s+(.*)"), ("s1", r"S1 or greater\s+(.*)")):
        mm = re.search(pat, txt)
        if mm:
            out[key] = {d.isoformat(): int(p) for d, p in zip(days, re.findall(r"(\d+)%", mm[1]))}
    return out


def parse_ap(txt):
    """SWPC's Geomagnetic Forecast -> observed, estimated and predicted Ap with their days."""
    m = re.search(r":Issued:\s+(\d{4}) (\w{3}) (\d+)", txt or "")
    if not m:
        return None
    ref = datetime.strptime(f"{m[1]} {m[2]} {m[3]}", "%Y %b %d").date()

    def day(d, mon):
        c = [datetime.strptime(f"{y} {mon} {d}", "%Y %b %d").date() for y in (ref.year - 1, ref.year, ref.year + 1)]
        return min(c, key=lambda x: abs((x - ref).days)).isoformat()
    out = {"observed": None, "estimated": None, "forecast": []}
    for key in ("Observed", "Estimated"):
        mm = re.search(rf"{key} Ap (\d+) (\w{{3}}) (\d+)", txt)
        if mm:
            out[key.lower()] = {"day": day(mm[1], mm[2]), "ap": int(mm[3])}
    mm = re.search(r"Predicted Ap (\d+) (\w{3})-(\d+) (\w{3}) ([\d-]+)", txt)
    if mm:
        d0 = datetime.fromisoformat(day(mm[1], mm[2])).date()
        out["forecast"] = [{"day": (d0 + timedelta(days=i)).isoformat(), "ap": int(v)} for i, v in enumerate(mm[5].split("-"))]
    return out


GEOMAG_PROB = (("p_active", "Active"), ("p_minor", "Minor storm"), ("p_moderate", "Moderate storm"),
               ("p_strong_extreme", "Strong-Extreme storm"))


def parse_geomag_prob(txt):
    """SWPC's Geomagnetic Forecast -> (issued, {day: {p_active, p_minor, p_moderate, p_strong_extreme}}), the
    percentages as printed. (None, {}) if the issue time or any part of the block is missing or malformed."""
    m = re.search(r":Issued:\s+(\d{4} \w{3} \d+ \d{4}) UTC", txt or "")
    h = re.search(r"NOAA Geomagnetic Activity Probabilities\s+(\d+) (\w{3})-", txt or "")
    if not (m and h):
        return None, {}
    try:
        issued = datetime.strptime(m[1], "%Y %b %d %H%M").replace(tzinfo=UTC)
        d0 = min((datetime.strptime(f"{y} {h[2]} {h[1]}", "%Y %b %d").date()
                  for y in (issued.year - 1, issued.year, issued.year + 1)), key=lambda d: abs((d - issued.date()).days))
    except ValueError:
        return None, {}
    days = [(d0 + timedelta(days=i)).isoformat() for i in range(3)]
    out = {d: {} for d in days}
    for key, label in GEOMAG_PROB:
        row = re.search(rf"^{label}[ \t]+(\d{{1,3}})/(\d{{1,3}})/(\d{{1,3}})[ \t\r]*$", txt[h.end():], re.M)
        if not row or any(int(v) > 100 for v in row.groups()):
            return None, {}
        for d, v in zip(days, row.groups()):
            out[d][key] = int(v)
    return iso(issued), out


def parse_27day(txt):
    m = re.search(r":Issued:\s+(\d{4}) (\w{3}) (\d+) (\d{4}) UTC", txt or "")
    rows = [{"day": datetime.strptime(f"{a} {b} {c}", "%Y %b %d").date().isoformat(), "f107": int(d), "ap": int(e), "kp_max": int(f)}
            for a, b, c, d, e, f in re.findall(r"^(\d{4}) (\w{3}) (\d{2})\s+(\d+)\s+(\d+)\s+(\d+)\s*$", txt or "", re.M)]
    if not rows:
        return None
    issued = datetime.strptime(f"{m[1]} {m[2]} {m[3]} {m[4]}", "%Y %b %d %H%M").replace(tzinfo=UTC) if m else None
    return {"issued": iso(issued), "days": rows}


def alert_row(a):
    msg = a.get("message") or ""
    code = re.search(r"Message Code:\s*(\S+)", msg)
    serial = re.search(r"Serial Number:\s*(\d+)", msg)
    head = re.search(r"^(ALERT|WARNING|WATCH|SUMMARY|EXTENDED WARNING|CONTINUED ALERT|CANCEL \w+):\s*(.*)$", msg, re.M)
    kind = (head[1] if head else "message").lower()
    code = code[1] if code else a.get("product_id")
    row = {"id": f"{code}-{serial[1]}" if serial else f"{code}-{a.get('issue_datetime')}", "kind": kind, "code": code,
           "issued": iso(ts(a["issue_datetime"])),
           "headline": " ".join(f"{head[1]}: {head[2]}".split()) if head else " ".join(msg.split())[:120],
           "source_url": "https://www.swpc.noaa.gov/products/alerts-watches-and-warnings"}
    row.update(SER.alert_fields(msg, ts(a["issue_datetime"])))     # scale, level, valid_from, valid_to (and a watch's by_day)
    return row


def latest(rows, key="time_tag", ok=lambda r: True):
    rows = [r for r in rows or [] if r.get(key) and ok(r)]
    return max(rows, key=lambda r: r[key]) if rows else None


def _num(v, nd=2):
    return None if v is None else round(float(v), nd)


# ---- ESA's modelled S4 nowcast, from the hourly capture this project keeps
def s4_nowcast(now, getter=get):
    """The newest captured hour by sector -> dict, or raises. Values are derived (sector maxima and cell counts)."""
    rows = list(csv.DictReader(io.StringIO(getter(ISM + "summary.csv").decode())))[-48:]
    last = rows[-1]
    valid = datetime.strptime(last["valid_utc"], "%Y-%m-%dT%H:%MZ").replace(tzinfo=UTC)
    grid = list(csv.reader(io.StringIO(getter(ISM + "grid.csv").decode())))[1:]
    data = gzip.decompress(getter(f"{ISM}{valid:%Y/%m}/ism_{valid:%Y%m%dT%H}Z.csv.gz")).decode().splitlines()[1:]
    cells = [(float(g[1]), float(g[0]), int(d.split(",")[0]) / 1000) for g, d in zip(grid, data)]   # lat, lon, S4
    sectors = []
    for bname, lo, hi in BANDS:
        for lname, w, e in LONS:
            inside = [c for c in cells if lo <= c[0] <= hi and (w <= c[1] < e or w <= c[1] + 360 < e)]
            if inside:
                top = max(inside, key=lambda c: c[2])
                sectors.append({"sector": f"{lname}, {bname} latitudes", "lat": [lo, hi], "lon": [w, e if e <= 180 else e - 360],
                                "max_s4": round(top[2], 3), "at": [top[0], top[1]],
                                "cells_050": sum(c[2] >= S4_MOD for c in inside), "cells_080": sum(c[2] >= S4_SEV for c in inside)})
    day = [r for r in rows if r["valid_utc"] >= f"{valid - timedelta(hours=23):%Y-%m-%dT%H:%MZ}"]
    return {"label": S4_LABEL, "credit": S4_CREDIT, "valid": iso(valid), "captured": last["captured_utc"].replace("Z", ":00Z"),
            "global_max": float(last["global_max_s4"]),
            "cells_050": int(last["n_s4_mod"]), "cells_080": int(last["n_s4_sev"]),
            "max_24h": max(float(r["global_max_s4"]) for r in day), "hours_24h": len(day),
            "thresholds_note": "0.5 and 0.8 are ICAO's moderate and severe thresholds for amplitude scintillation; counts of "
                               "model cells at or above them, not a measured effect",
            "sectors": sectors, "stale": (now - valid) > timedelta(hours=5),
            "hourly": [{"valid": r["valid_utc"].replace("Z", ":00Z"), "global_max": float(r["global_max_s4"])} for r in rows]}


def own_day_files(release_dir):
    """The newest limb S4 and ROTI day files in the release cache -> their day, label and file link."""
    out = {}
    for key, kind, label in (("limb_s4", "cosmic2-limb-s4", None), ("roti", "ground-roti", None)):
        names = sorted(glob.glob(os.path.join(release_dir or "", f"*.{kind}.json")))
        if not names:
            continue
        try:
            import swx_site
            label = swx_site.LIMB_LABEL if key == "limb_s4" else swx_site.ROTI_LABEL
            note = swx_site.LIMB_NOT_GROUND if key == "limb_s4" else swx_site.ROTI_NOT_S4
        except Exception:  # noqa: BLE001
            continue
        day = os.path.basename(names[-1])[:10]
        out[key] = {"day": day, "label": label, "note": note,
                    "file": f"https://github.com/{REPO}/releases/download/swx-data-{day[:7]}/{day}.{kind}.json",
                    "map": f"{SITE_URL}/data/{'limbs4' if key == 'limb_s4' else 'roti'}/{day}.json"}
        if key == "roti":
            cov = roti_coverage(names[-1])
            if cov:
                out[key]["coverage"] = cov
    return out


def roti_coverage(path):
    """The stations of a ROTI day file by region, for the Space page: {stations, regions: [{region, places}],
    missing: [places]}; None if the file can't be read."""
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        import ground_roti as R
    except Exception:  # noqa: BLE001
        return None
    read = {s["id"] for s in d.get("stations") or []}
    regions = []
    for region, ids in R.REGIONS.items():
        places = [R.STATIONS[s][0] for s in ids if s in read]
        if places:
            regions.append({"region": region, "places": places})
    other = sorted(s for s in read if s not in R.REGION_OF)
    if other:
        regions.append({"region": "Other", "places": other})
    return {"stations": len(read), "regions": regions,
            "missing": [R.STATIONS[s][0] if s in R.STATIONS else s for s in d.get("missing") or []]}


# ---- the current file
def advisories_block(icao, now):
    """-> (advisories, advisories_state or None, advisories_meta or None, source entry or None) from main()'s capture."""
    if not icao:
        return [], "not collected this run", None, None
    week = now - timedelta(days=7)
    keep = []
    for ev in icao["events"]:
        last = ts(ev["valid_to"] or ev["updated"])
        if ev["status"] == "in force" or last >= week:
            ev = dict(ev, in_force=ev["status"] == "in force",
                      files=[f"https://github.com/{REPO}/releases/download/swx-advisories-{n[12:16]}-{n[16:18]}/{n}" for n in ev["files"]])
            keep.append(ev)
    state = None if not icao.get("error") else "NOAA's listing was not read this run; the list comes from the bulletins kept earlier"
    metab = {"listing_read": None if icao.get("error") else iso(now), "bulletins_on_file": icao["bulletins"],
             "tests_left_out": icao["tests"], "complete_from": ICAO_SINCE, "note": ICAO_NOTE}
    src = {"id": "icao-swx-advisories", "publisher": "ICAO space weather centres (SWPC, PECASUS, ACFJ, CRC), through NOAA's National "
           "Weather Service bulletin server", "licence": "SWPC: US Government work, public domain. PECASUS, ACFJ and CRC: no "
           "terms stated for the advisories; facts credited to the issuing centre",
           "credit": "; ".join(ICAO.CENTRES.values()), "url": ICAO.LISTING,
           "fetched": metab["listing_read"], "stale": bool(icao.get("error")), "error": icao.get("error")}
    return keep, state, metab, src


def build(raw, meta, now, nowcast=None, nowcast_error=None, own=None, history=None, icao=None):
    cur = {"contract": CONTRACT, "generated": iso(now), "valid_for_s": VALID_S,
           "about": f"{SITE_URL}/methods.html", "scale_reference": NOAA_SCALES,
           "scale_text": f"{SITE_URL}/data/swx/scales.json"}
    day0 = now.date()
    fc3 = parse_3day(raw.get("forecast_3day"))
    sc = raw.get("scales") or {}

    def nscale(k, letter):
        v = ((sc.get(k) or {}).get(letter) or {}).get("Scale")
        return int(v) if v not in (None, "") else None

    def prob(k, letter, key):
        v = ((sc.get(k) or {}).get(letter) or {}).get(key)
        return int(v) if v not in (None, "") else None
    fdays = [(k, (sc.get(k) or {}).get("DateStamp")) for k in ("1", "2", "3") if (sc.get(k) or {}).get("DateStamp")]

    # G: Kp
    kp_rows = [{"start": iso(ts(r["time_tag"])), "kp": float(r["Kp"]), "kind": "observed", "g": g_level(float(r["Kp"]))}
               for r in raw.get("kp") or [] if r.get("Kp") is not None]
    # "estimated" rows are the forecast for the rest of today, never a reading (see Rules)
    fut = [{"start": iso(ts(r["time_tag"])), "kp": float(r["kp"])} for r in raw.get("kp_forecast") or []
           if r.get("observed") in ("estimated", "predicted") and r.get("kp") is not None]
    kp_rows.sort(key=lambda r: r["start"])
    kp_rows = [r for r in kp_rows if ts(r["start"]) >= now - timedelta(days=7, hours=3)]
    if fc3["kp"]:                                    # the 3-Day Forecast's own table wins where it has the window
        fut = [{"start": k, "kp": v} for k, v in sorted(fc3["kp"].items())] + [f for f in fut if f["start"] not in fc3["kp"]]
    day_kp = {}                                      # every window of a forecast day, the ones that have ended too
    for f in fut:
        day_kp.setdefault(f["start"][:10], []).append(f["kp"])
    fut = sorted(({"start": f["start"], "kp": f["kp"], "g": g_level(f["kp"])} for f in fut if ts(f["start"]) + timedelta(hours=3) > now),
                 key=lambda f: f["start"])
    last_kp = kp_rows[-1] if kp_rows else None
    k1 = latest(raw.get("kp_1m"))
    kp24 = [r["kp"] for r in kp_rows if ts(r["start"]) + timedelta(hours=3) > now - timedelta(hours=24)]
    g_now = nscale("0", "G")
    if g_now is None and last_kp:
        g_now = g_level(last_kp["kp"])
    g24 = nscale("-1", "G")
    if g24 is None and kp24:
        g24 = g_level(max(kp24))
    gfc, ahead = [], []
    prob_issued, probs = parse_geomag_prob(raw.get("geomag"))
    for k, d in fdays:
        vals = day_kp.get(d) or []
        top = max(vals) if len(vals) == 8 else None              # part of a day never stands for the day
        left = [f["g"] for f in fut if f["start"][:10] == d]     # the windows still to come
        # NOAA's scales file can read below its own table once the day's highest window has passed
        gfc.append({"day": d, "max": max((n for n in (nscale(k, "G"), None if top is None else g_level(top)) if n is not None), default=None),
                    "kp_max": top, **probs.get(d, {})})
        ahead.append({"day": d, "max": max([nscale(k, "G") or 0] + left)})
    G = {"now": g_now, "text": scale_text("G", g_now) if g_now is not None else None,
         "kp": last_kp["kp"] if last_kp else None, "kp_kind": last_kp["kind"] if last_kp else None,
         "kp_window_end": iso(ts(last_kp["start"]) + timedelta(hours=3)) if last_kp else None,
         "kp_estimated_now": {"kp": _num(k1.get("estimated_kp")), "time": iso(ts(k1["time_tag"]))} if k1 else None,
         "max_24h": g24, "kp_max_24h": max(kp24) if kp24 else None,
         "forecast": gfc, "forecast_issued": fc3["issued"],
         **({"forecast_prob_issued": prob_issued} if any("p_active" in r for r in gfc) else {}),
         "kp_edges": [{"g": i + 1, "kp_min": b} for i, b in enumerate(G_KP)],
         "kp_edges_note": "NOAA's G level for a 3-hour Kp: G1 from 5- (4.67), G2 from 6- (5.67), G3 from 7- (6.67), "
                          "G4 from 8- (7.67) up to and including 9- (8.67), G5 at 9o (9.0). The g on each kp_3h row follows it."}

    # R: flares
    fl = [f for f in raw.get("flares") or [] if f.get("max_time") and f.get("max_class")]
    fl24 = [f for f in fl if ts(f["max_time"]) > now - timedelta(hours=24)]
    peak = max(fl24, key=lambda f: flare_flux(f["max_class"]) or 0) if fl24 else None
    fnow = (raw.get("flare_latest") or [None])[0]
    r_now = nscale("0", "R")
    if r_now is None and fnow:
        r_now = r_level(fnow.get("current_class"))
    r24 = nscale("-1", "R")
    if r24 is None and "flares" in raw:
        r24 = r_level(peak["max_class"]) if peak else 0
    R = {"now": r_now, "text": scale_text("R", r_now) if r_now is not None else None,
         "flare": fnow.get("current_class") if fnow else None, "flare_time": iso(ts(fnow["time_tag"])) if fnow else None,
         "flare_peak": {"class": peak["max_class"], "time": iso(ts(peak["max_time"]))} if peak else None,
         "max_24h": r24,
         "forecast": [{"day": d, "p_r1_r2": fc3["r1r2"].get(d, prob(k, "R", "MinorProb")),
                       "p_r3_plus": fc3["r3"].get(d, prob(k, "R", "MajorProb"))} for k, d in fdays]}

    # S: protons
    p10 = [r for r in raw.get("protons") or [] if r.get("energy") == ">=10 MeV" and r.get("flux") is not None]
    pnow = latest(p10)
    p24 = [r["flux"] for r in p10 if ts(r["time_tag"]) > now - timedelta(hours=24)]
    s_now = nscale("0", "S")
    if s_now is None and pnow:
        s_now = s_level(pnow["flux"])
    s24 = nscale("-1", "S")
    if s24 is None and p24:
        s24 = s_level(max(p24))
    S = {"now": s_now, "text": scale_text("S", s_now) if s_now is not None else None,
         "pfu_10mev": _num(pnow["flux"], 3) if pnow else None, "pfu_time": iso(ts(pnow["time_tag"])) if pnow else None,
         "max_24h": s24, "pfu_max_24h": _num(max(p24), 3) if p24 else None,
         "forecast": [{"day": d, "p_s1_plus": fc3["s1"].get(d, prob(k, "S", "Prob"))} for k, d in fdays]}
    cur["scales"] = {"G": G, "R": R, "S": S, "noaa_updated": (f"{sc['0']['DateStamp']}T{sc['0']['TimeStamp']}Z" if sc.get("0") else None)}

    # indices
    f107 = sorted(raw.get("f107") or [], key=lambda x: x["time_tag"])
    noon = [x for x in f107 if x.get("reporting_schedule") == "Noon"] or f107
    xr = SER.xray_samples(raw.get("xrays"))
    pr = SER.particle_samples(raw.get("protons"), ">=10 MeV")
    el = SER.particle_samples(raw.get("electrons"), ">=2 MeV")
    ap = parse_ap(raw.get("geomag"))
    ap_daily = SER.parse_ap_daily(raw.get("ap_daily"))
    if ap_daily:
        ap = dict(ap or {"observed": None, "estimated": None, "forecast": []}, daily=ap_daily,
                  daily_note="NOAA's estimated planetary A index by UTC day, 30 days; the definitive Ap is GFZ Potsdam's (history file)")
    cur["indices"] = {
        "kp_3h": kp_rows, "kp_forecast": fut, "kp_forecast_issued": fc3["issued"],
        "f107": {"sfu": noon[-1]["flux"], "time": iso(ts(noon[-1]["time_tag"])),
                 "daily": [{"day": x["time_tag"][:10], "sfu": x["flux"]} for x in noon[-30:]]} if noon else None,
        "ap": ap, "outlook_27d": parse_27day(raw.get("outlook_27d")),
        # R and S by the same 3-hour windows as Kp (a window's end is its start plus 3 hours): highest level and value
        "r_3h": SER.three_hour(xr, R_FLUX, "flux_max", now) if "xrays" in raw else None,
        "s_3h": SER.three_hour(pr, SER.S_PFU, "pfu_max", now) if "protons" in raw else None}

    # solar wind (the spacecraft NOAA marks active) and particles
    w = latest(raw.get("wind"), ok=lambda r: r.get("active") and r.get("proton_speed") is not None)
    b = latest(raw.get("mag"), ok=lambda r: r.get("active") and r.get("bz_gsm") is not None)
    cur["solar_wind"] = {"speed_km_s": _num(w["proton_speed"], 0), "density_cm3": _num(w.get("proton_density")),
                         "bt_nt": _num(b.get("bt")) if b else None, "bz_nt": _num(b["bz_gsm"]) if b else None,
                         "time": iso(ts(w["time_tag"])), "bz_time": iso(ts(b["time_tag"])) if b else None,
                         "spacecraft": w.get("source")} if w else None
    e2 = latest([r for r in raw.get("electrons") or [] if r.get("energy") == ">=2 MeV" and r.get("flux") is not None])
    cur["particles"] = {"protons_10mev_pfu": S["pfu_10mev"], "protons_time": S["pfu_time"],
                        "electrons_2mev_pfu": _num(e2["flux"], 1) if e2 else None, "electrons_time": iso(ts(e2["time_tag"])) if e2 else None,
                        "electrons_alert_pfu": 1000, "satellite": f"GOES-{(pnow or e2)['satellite']}" if (pnow or e2) else None,
                        # the highest value in each UTC hour of the last 7 days, for a line against NOAA's levels
                        "series": SER.hourly(pr, el, now, protons100=SER.particle_samples(raw.get("protons"), ">=100 MeV")),
                        "series_note": "Highest GOES value in each UTC hour: protons at 10 MeV and above against 10 pfu (S1), "
                                       "protons at 100 MeV and above (the radiation part's rule reads these), "
                                       "electrons at 2 MeV and above against NOAA's alert level"}
    cur["episodes"] = SER.episodes(kp_rows, xr, pr)
    cur["episodes_rule"] = SER.RULE
    cur["episodes_series"] = {"G": "kp" in raw, "R": "xrays" in raw, "S": "protons" in raw}

    al = [alert_row(a) for a in raw.get("alerts") or [] if a.get("issue_datetime") and ts(a["issue_datetime"]) > now - timedelta(hours=72)]
    cur["alerts"] = sorted(al, key=lambda a: a["issued"], reverse=True)
    adv, adv_state, adv_meta, adv_src = advisories_block(icao, now)
    cur["advisories"] = adv
    if adv_state:
        cur["advisories_state"] = adv_state           # while this key is present, an empty list is not "none in force"
    if adv_meta:
        cur["advisories_meta"] = adv_meta
    sci = {}
    if nowcast:
        sci["s4_nowcast"] = nowcast
    sci.update(own or {})
    cur["scintillation"] = sci

    stale = lambda name: _stale(name, raw, meta, now)   # noqa: E731
    # an effect line's "NOAA expects" looks ahead, so it leaves out the windows that have ended
    cur["effects"] = effects(dict(cur["scales"], G=dict(G, forecast=ahead)), cur["particles"], any(stale(n) for n in ("scales", "kp", "flare_latest", "protons")),
                             None if adv_state else adv)
    if history:
        cur["usual"] = history.get("usual")
        cur["history"] = {"file": f"{SITE_URL}/data/swx/history.json", "from": history.get("from"), "to": history.get("to"),
                          "note": "Kp by 3-hour window, Ap and observed F10.7 by UTC day (GFZ Potsdam, CC BY 4.0)"}
    cur["sources"] = [{
        "id": "noaa-swpc", "publisher": "NOAA Space Weather Prediction Center", "licence": "US Government work, public domain",
        "credit": "NOAA Space Weather Prediction Center", "url": "https://www.swpc.noaa.gov/",
        "fetched": max((m["fetched"] for m in meta.values() if m["fetched"]), default=None),
        "stale": any(stale(n) for n in ("scales", "kp")),
        "feeds": [{"name": n, "url": SWPC + FEEDS[n][0], "stale": stale(n), "error": meta.get(n, {}).get("error")} for n in FEEDS]}]
    cur["sources"].append({
        "id": "esa-swe-scint", "publisher": "European Space Agency, Space Weather Service (ISM nowcast)",
        "licence": "ESA S2P Space Weather Data Terms: derived products allowed with credit; raw grids not passed on",
        "credit": S4_CREDIT, "url": "https://swe.ssa.esa.int/", "fetched": nowcast["captured"] if nowcast else None,
        "stale": not nowcast or nowcast["stale"], "error": nowcast_error})
    if history:
        cur["sources"].append({
            "id": "gfz-kp", "publisher": "GFZ Helmholtz Centre for Geosciences, Geomagnetic Observatory Niemegk",
            "licence": "CC BY 4.0", "credit": SER.HISTORY_CREDIT, "url": "https://kp.gfz.de/en/data",
            "fetched": history.get("generated"), "stale": False, "error": None})
    if adv_src:
        cur["sources"].append(adv_src)
    return cur


def _stale(name, raw, meta, now):
    """A feed is stale when it failed, or its newest value is older than its limit (FEEDS)."""
    if name not in raw:
        return True
    limit, d = FEEDS[name][1], raw[name]
    if limit is None:
        return False
    try:
        if name == "scales":
            t = ts(f"{d['0']['DateStamp']}T{d['0']['TimeStamp']}")
        elif isinstance(d, str):
            m = re.search(r":Issued:\s+(\d{4}) (\w{3}) (\d+) (\d{4}) UTC", d)
            m2 = re.search(r":Issued:\s+(\d{4}) UT (\d+) (\w{3}) (\d{4})", d)       # the daily geomagnetic data file
            t = datetime.strptime(f"{m[1]} {m[2]} {m[3]} {m[4]}" if m else f"{m2[4]} {m2[3]} {m2[2]} {m2[1]}",
                                  "%Y %b %d %H%M").replace(tzinfo=UTC)
        else:
            t = ts(max(r["time_tag"] for r in d if r.get("time_tag") and r.get("observed") != "predicted"))
    except Exception:  # noqa: BLE001
        return True
    return now - t > timedelta(minutes=limit)


def effects(scales, particles, stale, advisories=None):
    """One line per user group from NOAA's levels now and in the last 24 hours, plus the forecast, in NOAA's words; then
    what an ICAO space weather centre reports in an advisory in force (advisories: the list when it was read this run,
    None when it was not, so that silence is never written as "no advisory")."""
    if stale or any(scales[k]["now"] is None for k in "GRS"):
        none = {"text": "No current reading.", "level": None, "rules": []}
        return {"gnss": none, "hf": none, "satcom": none, "spacecraft": none, "stale": True, "method": f"{SITE_URL}/methods.html"}
    g, r, s = (max(scales[k]["now"], scales[k]["max_24h"] or 0) for k in "GRS")
    gfc = max((d["max"] or 0 for d in scales["G"]["forecast"]), default=0)

    def when(letter, n):
        return f"NOAA {letter}{n}" + ("" if scales[letter]["now"] >= n else ", reached in the last 24 hours")

    def line(parts, quiet, rules, fc=None, key=None):
        text = "; ".join(parts) + "." if parts else quiet
        if fc:
            text += " " + fc
        level = "noaa" if parts else "none"
        if key and advisories is not None:
            mine = [a for a in advisories if a.get("in_force") and a.get("observed") and key in
                    [ICAO_EFFECT_KEY.get(x) for x in a["effect"].split(" and ")]]
            for a in mine:
                text += (f" {a['centre']} reports {a['level_name']} ({a['level']}) {a['effect_name']} effects over {a['area']} "
                         f"(ICAO advisory {a['advisories'][-1]}).")
                rules.append(f"icao_{key}_{a['level'].lower()}")
                level = "icao"
            if not mine:
                text += f" No ICAO space weather centre has {'an' if key == 'hf' else 'a'} {ICAO_NAMES[key]} advisory in force."
        return {"text": text[0].upper() + text[1:], "level": level, "rules": rules}

    def forecast(table, word):
        day = next((d["day"] for d in scales["G"]["forecast"] if (d["max"] or 0) == gfc), None)
        if not (gfc > g and gfc in table and day):
            return None
        d = datetime.fromisoformat(day)
        return f"Forecast: NOAA expects G{gfc} on {d.day} {d:%b %Y}, when {table[gfc]}."
    out = {}
    parts, rules = [], []
    for table, lvl, letter in ((GNSS_G, g, "G"), (GNSS_S, s, "S"), (GNSS_R, r, "R")):
        if lvl in table:
            parts.append(f"{table[lvl]} ({when(letter, lvl)})")
            rules.append(f"{letter.lower()}{lvl}")
    out["gnss"] = line(parts, "NOAA's scales are below the levels at which NOAA names satellite navigation effects (G3, S2 or R4).",
                       rules, forecast(GNSS_G, "gnss"), "gnss")
    parts, rules = [], []
    for table, lvl, letter in ((HF_R, r, "R"), (HF_S, s, "S"), (HF_G, g, "G")):
        if lvl in table:
            parts.append(f"{table[lvl]} ({when(letter, lvl)})")
            rules.append(f"{letter.lower()}{lvl}")
    out["hf"] = line(parts, "NOAA's scales are below the levels at which NOAA names HF radio effects (R1, S1 or G2).", rules, forecast(HF_G, "hf"), "hf")
    parts, rules = ([f"satellites may have uplink and downlink problems ({when('G', 5)})"], ["g5"]) if g >= 5 else ([], [])
    out["satcom"] = line(parts, "NOAA's scales name satellite links only at G5 (uplink and downlink problems), and the level is below it.", rules, None, "satcom")
    parts, rules = [], []
    for table, lvl, letter in ((SC_G, g, "G"), (SC_S, s, "S")):
        if lvl in table:
            parts.append(f"{table[lvl]} ({when(letter, lvl)})")
            rules.append(f"{letter.lower()}{lvl}")
    e = (particles or {}).get("electrons_2mev_pfu")
    if e is not None and e >= 1000:
        parts.append(f"electron flux at 2 MeV and above is {e:,.0f} pfu at geostationary orbit, over NOAA's alert level of 1,000 pfu, "
                     "at which NOAA warns of satellite charging")
        rules.append("electrons_1000")
    out["spacecraft"] = line(parts, "NOAA's scales are below the levels at which NOAA names effects on satellite operations (G1 or S2), "
                             "and electron flux is under NOAA's alert level.", rules, forecast(SC_G, "spacecraft"))
    out.update(stale=False, method=f"{SITE_URL}/methods.html", reference=NOAA_SCALES)
    return out


# ---- one record per UTC day, rebuilt from NOAA's 7-day series
def day_records(raw, now, cur):
    out = {}
    kp = cur["indices"]["kp_3h"]
    fl = [f for f in raw.get("flares") or [] if f.get("max_time") and f.get("max_class")]
    p10 = [r for r in raw.get("protons") or [] if r.get("energy") == ">=10 MeV" and r.get("flux") is not None]
    e2 = [r for r in raw.get("electrons") or [] if r.get("energy") == ">=2 MeV" and r.get("flux") is not None]
    f107 = {x["day"]: x["sfu"] for x in ((cur["indices"]["f107"] or {}).get("daily") or [])}
    alerts = [alert_row(a) for a in raw.get("alerts") or [] if a.get("issue_datetime")]
    ap = {x["day"]: x["ap"] for x in ((cur["indices"]["ap"] or {}).get("daily") or [])}
    for i in range(7):
        d = (now - timedelta(days=i)).date().isoformat()
        end = datetime.fromisoformat(d).replace(tzinfo=UTC) + timedelta(days=1)
        k = [r for r in kp if r["start"][:10] == d]
        f = [x for x in fl if x["max_time"][:10] == d]
        p = [r["flux"] for r in p10 if r["time_tag"][:10] == d]
        e = [r["flux"] for r in e2 if r["time_tag"][:10] == d]
        top = max(f, key=lambda x: flare_flux(x["max_class"]) or 0) if f else None
        if not (k or f or p):
            continue
        out[d] = {
            "contract": CONTRACT, "rev": DAY_REV, "day": d, "generated": iso(now),
            "complete": now >= end + timedelta(hours=6) and len(k) == 8,
            "kp": k, "kp_max": max((r["kp"] for r in k), default=None), "g_max": g_level(max(r["kp"] for r in k)) if k else None,
            "flare_max": {"class": top["max_class"], "time": iso(ts(top["max_time"]))} if top else None,
            "flares_m_plus": [{"class": x["max_class"], "time": iso(ts(x["max_time"]))} for x in f if x["max_class"][0] in "MX"],
            "flare_count": len(f), "r_max": r_level(top["max_class"]) if top else (0 if "flares" in raw else None),
            "pfu_10mev_max": _num(max(p), 3) if p else None, "s_max": s_level(max(p)) if p else None,
            "electrons_2mev_max": _num(max(e), 1) if e else None, "f107": f107.get(d), "ap": ap.get(d),
            # every episode that overlaps this UTC day; one still open when the day was finished has end null here and
            # appears again, under the same id, in the day it ended
            "episodes": [x for x in cur.get("episodes") or [] if x["start"] < iso(end) and (x["end"] is None or x["end"] > f"{d}T00:00:00Z")],
            "alerts": sorted((a for a in alerts if a["issued"][:10] == d), key=lambda a: a["issued"]),
            "sources": ["noaa-swpc"]}
    return out


def write_site(release_dir, site_dir, cur, days, icao_gnss=None):
    """current.json, days/<day>.json (fresh days, then older or completed ones from the releases) and index.json."""
    out = os.path.join(site_dir, "data", "swx")
    os.makedirs(os.path.join(out, "days"), exist_ok=True)
    kept = {}
    for p in sorted(glob.glob(os.path.join(release_dir or "", "*.swx.json"))):
        try:
            d = json.load(open(p, encoding="utf-8"))
            kept[d["day"]] = d
        except Exception:  # noqa: BLE001
            pass
    upload = []
    for d, rec in days.items():
        if kept.get(d, {}).get("complete") and (kept[d].get("rev", 1) >= DAY_REV or not rec.get("complete")):
            continue                       # a completed day in the release is never replaced (but once, for a new rev)
        kept[d] = rec
        upload.append(d)
    for d, rec in kept.items():
        json.dump(rec, open(os.path.join(out, "days", f"{d}.json"), "w", encoding="utf-8", newline="\n"), separators=(",", ":"))
    index = {"contract": CONTRACT, "generated": cur["generated"],
             "days": [{"day": d, "complete": bool(kept[d].get("complete")), "g_max": kept[d].get("g_max"),
                       "r_max": kept[d].get("r_max"), "s_max": kept[d].get("s_max"), "kp_max": kept[d].get("kp_max"),
                       "ap": kept[d].get("ap"), "f107": kept[d].get("f107"),
                       # an ICAO GNSS advisory in force at any time in the day: true or false from ICAO_SINCE, null before
                       "icao_gnss": icao_gnss(d) if icao_gnss and d >= ICAO_SINCE else None} for d in sorted(kept)]}
    json.dump(index, open(os.path.join(out, "index.json"), "w", encoding="utf-8", newline="\n"), separators=(",", ":"))
    json.dump(cur, open(os.path.join(out, "current.json"), "w", encoding="utf-8", newline="\n"), separators=(",", ":"))
    if os.path.exists(SCALES_FILE):        # NOAA's own words for each level, one copy for every reader
        scales = json.load(open(SCALES_FILE, encoding="utf-8"))
        json.dump(scales, open(os.path.join(out, "scales.json"), "w", encoding="utf-8", newline="\n"), ensure_ascii=False, separators=(",", ":"))
    return out, sorted(upload)


def collect_icao(release_dir, now, upload=False, getter=get):
    """Keep every new bulletin from NOAA's listing in the release cache (and, with upload, in release
    swx-advisories-YYYY-MM), then read the whole store. -> {"events", "tests", "bulletins", "error", "new"}."""
    error, new = None, []
    try:
        cap = ICAO.capture(release_dir, getter)
        new = cap["new"]
        if cap["failed"]:
            print(f"::warning::swx_now: ICAO bulletins not kept: {'; '.join(cap['failed'])[:300]}")
    except Exception as e:  # noqa: BLE001
        error = str(e)[:200]
        print(f"::warning::swx_now: ICAO advisory listing not read: {error}")
    if upload:
        made = set()
        for name in new:
            tag = f"swx-advisories-{name[12:16]}-{name[16:18]}"
            try:
                if tag not in made and subprocess.run(["gh", "release", "view", tag, "-R", REPO], capture_output=True).returncode != 0:
                    subprocess.run(["gh", "release", "create", tag, "-R", REPO, "--title", f"ICAO space weather advisories {tag[-7:]}",
                                    "--notes", "ICAO space weather advisories (WMO FNXX) of SWPC, PECASUS, ACFJ and CRC as NOAA's bulletin "
                                    "server (tgftp.nws.noaa.gov/data/raw/fn/) served them, byte for byte, one file per bulletin named "
                                    "for its file and Last-Modified minute.", "--latest=false"], check=True, capture_output=True)
                made.add(tag)
                subprocess.run(["gh", "release", "upload", tag, os.path.join(release_dir, name), "-R", REPO, "--clobber"],
                               check=True, capture_output=True)
            except Exception as e:  # noqa: BLE001
                print(f"::warning::swx_now: {name} not uploaded: {e}")
                os.remove(os.path.join(release_dir, name))        # so the next run keeps it again
    adv, tests = ICAO.collect(ICAO.read_store(release_dir))
    return {"events": ICAO.events(adv, now), "tests": len(tests), "bulletins": len(adv) + len(tests), "error": error, "new": new}


def load_history(release_dir, now, upload=False, getter=get):
    """The Kp, Ap and F10.7 history (GFZ Potsdam) -> dict or None. Read from the release cache; fetched again from GFZ
    only when the cached copy is missing or older than HISTORY_AGE, and then kept in release swx-data-history."""
    path = os.path.join(release_dir or "", HISTORY_NAME)
    old = None
    try:
        old = json.load(open(path, encoding="utf-8"))
        if now - ts(old["generated"]) < HISTORY_AGE:
            return old
    except Exception:  # noqa: BLE001
        pass
    try:
        rows = SER.parse_history(getter(SER.HISTORY_URL, timeout=120).decode("ascii", "replace"))
        if len(rows) < 1000:
            raise RuntimeError(f"only {len(rows)} days parsed")
    except Exception as e:  # noqa: BLE001
        print(f"::warning::swx_now: GFZ history not read: {str(e)[:200]}")
        return old
    hist = {"contract": CONTRACT, "generated": iso(now), "from": rows[0]["day"], "to": rows[-1]["day"],
            "source": {"id": "gfz-kp", "publisher": "GFZ Helmholtz Centre for Geosciences, Geomagnetic Observatory Niemegk",
                       "licence": "CC BY 4.0", "credit": SER.HISTORY_CREDIT, "url": SER.HISTORY_URL},
            "note": "One row per UTC day: kp is the eight 3-hour values (null when missing), ap the daily Ap, f107 the observed "
                    "10.7 cm flux at local noon in sfu, definitive false while GFZ's Kp is still a nowcast value, g_max NOAA's "
                    "G level of the day's highest Kp.",
            "usual": SER.usual(rows), "days": rows}
    if release_dir:
        os.makedirs(release_dir, exist_ok=True)
        json.dump(hist, open(path, "w", encoding="utf-8", newline="\n"), separators=(",", ":"))
        if upload:
            tag = "swx-data-history"
            try:
                if subprocess.run(["gh", "release", "view", tag, "-R", REPO], capture_output=True).returncode != 0:
                    subprocess.run(["gh", "release", "create", tag, "-R", REPO, "--title", "Space weather history (Kp, Ap, F10.7 by day)",
                                    "--notes", "Kp, Ap and F10.7 by UTC day from GFZ Potsdam's index file (CC BY 4.0), rebuilt daily.",
                                    "--latest=false"], check=True, capture_output=True)
                subprocess.run(["gh", "release", "upload", tag, path, "-R", REPO, "--clobber"], check=True, capture_output=True)
            except Exception as e:  # noqa: BLE001
                print(f"::warning::swx_now: history not uploaded: {e}")
    return hist


def upload_days(out, days_to_send):
    """Keep each unfinished day in its month's release (gh CLI; needs GH_TOKEN and contents: write)."""
    for d in days_to_send:
        tag, src = f"swx-data-{d[:7]}", os.path.join(out, "days", f"{d}.json")
        dst = os.path.join(out, f"{d}.swx.json")
        open(dst, "wb").write(open(src, "rb").read())
        try:
            if subprocess.run(["gh", "release", "view", tag, "-R", REPO], capture_output=True).returncode != 0:
                subprocess.run(["gh", "release", "create", tag, "-R", REPO, "--title", f"Space weather day files {d[:7]}",
                                "--notes", "Space weather day files.", "--latest=false"], check=True, capture_output=True)
            subprocess.run(["gh", "release", "upload", tag, dst, "-R", REPO, "--clobber"], check=True, capture_output=True)
        except Exception as e:  # noqa: BLE001
            print(f"::warning::swx_now: {d} not uploaded: {e}")
        finally:
            os.remove(dst)


def main(argv):
    args, opt, i = [], {}, 0
    while i < len(argv):
        if argv[i] in ("--raw", "--save-raw") and i + 1 < len(argv):
            opt[argv[i]] = argv[i + 1]
            i += 1
        elif argv[i].startswith("--"):
            opt[argv[i]] = True
        else:
            args.append(argv[i])
        i += 1
    if len(args) != 2:
        sys.exit(__doc__)
    now = datetime.now(UTC).replace(microsecond=0)
    raw, meta = fetch_all(opt.get("--raw"), opt.get("--save-raw"), now)
    if "scales" not in raw and "kp" not in raw:
        sys.exit("swx_now: NOAA SWPC unreachable (no scales and no Kp); nothing written")
    nowcast = err = None
    try:
        nowcast = s4_nowcast(now)
    except Exception as e:  # noqa: BLE001
        err = str(e)[:200]
        print(f"::warning::swx_now: ESA S4 nowcast capture not read: {err}")
    history = load_history(args[0], now, "--upload" in opt) if not opt.get("--raw") else None
    icao = collect_icao(args[0], now, "--upload" in opt) if not opt.get("--raw") else None
    cur = build(raw, meta, now, nowcast, err, own_day_files(args[0]), history, icao)
    RAD.attach(cur, args[1], now, opt.get("--raw"), opt.get("--save-raw"))     # radiation: neutron monitors, modelled dose
    # drag drivers (tools/swx_drag.py): key "drag", its sources, and every 45-day and 27-day issue kept
    drag = None if opt.get("--raw") else DRAG.collect(args[0], now, raw.get("outlook_27d"), "--upload" in opt)
    DRAG.attach(cur, drag)
    if not opt.get("--raw"):          # measured S4 at single ground receivers (INGV eSWua): scintillation.ground_s4
        import swx_eswua
        swx_eswua.attach(cur, now)    # never stops the run; a failure leaves the key there with stale true
    if not opt.get("--raw"):          # HF radio as modelled (D-RAP) and as observed (WSPR), kept apart: tools/swx_hf.py
        try:
            cur["hf"], hf_src = HF.block(now, release_dir=args[0], site_dir=args[1], upload="--upload" in opt)
            cur["sources"] += hf_src
        except Exception as e:  # noqa: BLE001
            print(f"::warning::swx_now: HF part not built: {str(e)[:200]}")
    geo = GEO.attach(cur, raw, now, opt.get("--raw"), opt.get("--save-raw"))     # conditions at geostationary orbit (key geo)
    GROUND.add(cur, args[0], args[1], now, "--upload" in opt, bool(opt.get("--raw")),
               wind=raw.get("wind"), mag=raw.get("mag"))   # aurora and geoelectric field (NOAA models)
    import swx_geomag            # geomagnetic indices from other sources: the added key geomag; never stops the run
    swx_geomag.attach(cur, args[0], args[1], now, "--upload" in opt, opt.get("--raw"))
    import swx_cme               # forecast CME arrivals (model forecasts) and the kept record: the added key cme_forecasts
    swx_cme.attach(cur, args[0], args[1], now, "--upload" in opt, opt.get("--raw"))
    # other authorities' notices as issued (own key `notices`, own file notices.json); never stops this file
    notices = NOTICES.run(args[0], cur, now, "--upload" in opt, get) if not opt.get("--raw") else None

    def icao_gnss(day):
        t0 = datetime.fromisoformat(day).replace(tzinfo=UTC)
        return any("GNSS" in ev["effect"] and ICAO.overlaps(ev, t0, t0 + timedelta(days=1), now) for ev in icao["events"])
    out, send = write_site(args[0], args[1], cur, GEO.add_days(day_records(raw, now, cur), geo), icao_gnss if icao and not icao["error"] else None)
    GEO.write(out, geo)
    if history:
        json.dump(history, open(os.path.join(out, "history.json"), "w", encoding="utf-8", newline="\n"), separators=(",", ":"))
    DRAG.patch_days(out, send, drag)
    NOTICES.write(out, notices)
    if "--upload" in opt:
        upload_days(out, send)
    bad = [n for n, m in meta.items() if m["error"]]
    print(f"swx_now: {out}/current.json; G{cur['scales']['G']['now']} R{cur['scales']['R']['now']} S{cur['scales']['S']['now']}; "
          f"{len(send)} day files" + (f"; failed feeds: {', '.join(bad)}" if bad else ""))


if __name__ == "__main__":
    main(sys.argv[1:])
