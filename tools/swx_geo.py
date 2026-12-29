#!/usr/bin/env python3
"""swx_geo.py: conditions at geostationary orbit for the space weather file (contract nf-swx/1, key `geo`).

Called by tools/swx_now.py at every build. It adds `geo` to current.json, a `geo` entry to each day record still being
built, and writes data/swx/geo.json (the series). Standard library only. It never fails the build: a source that
cannot be read is marked stale and its values are left out, so a reader sees "no current reading", never "no crossing"
or "quiet".

What is measured and what is modelled (kept apart in every key):
  measured   geo.magnetopause   GOES magnetometers, 1-minute Hp (the field component along Earth's spin axis). NOAA:
                                "If these data drop to near zero, or less, when the satellite is on the dayside, it may
                                be due to a compression of the Earth's magnetopause into the geosynchronous orbit
                                boundaries" (spaceweather.gov/products/goes-magnetometer, read 11 Dec 2026). A crossing
                                here is a stretch of Hp below zero while the satellite's local time is 06 to 18.
  measured   geo.electrons      GOES electrons at 2 MeV and above (5-minute flux, daily fluence) at each satellite,
                                against NOAA's alert level of 1,000 pfu.
  forecast   geo.forecast       NOAA's Relativistic Electron Forecast Model: the fluence for the next three UTC days,
                                as issued, with NOAA's own performance statistics.
  modelled   geo.modelled       The magnetopause standoff distance from the SWMF real-time run at NASA's CCMC (iSWA).

Limits, stated in the file as well. Each GOES satellite measures at its own longitude and local time, so the absence
of a crossing at two satellites says nothing certain about the rest of the belt. A crossing while the magnetic field
outside the magnetopause points north leaves Hp positive and is not flagged, so the list is a lower bound. On the
night side a low or negative Hp is the stretching of the magnetotail, not a crossing, and is counted apart. The
environment only: nothing here says what happened to any satellite.

Sources (registry/sources.csv): noaa-goes-mag, noaa-goes-electrons, noaa-refm, ccmc-iswa-swmf (and noaa-swpc for the
integral electron flux the main collector already reads).
"""
import csv
import io
import json
import os
import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime, timedelta, timezone

UTC = timezone.utc
SITE_URL = "https://noisefloor.theintelligence.company"
SWPC = "https://services.swpc.noaa.gov/"
HAPI = "https://iswa.ccmc.gsfc.nasa.gov/hapi/data?id=SWMF2023_RT_STANDOFF_P1M"
UA = "noise-floor/1.0 (+https://noisefloor.theintelligence.company)"      # CCMC's server answers 403 to a "name (text)" client string
FEEDS = {   # name: (path under services.swpc.noaa.gov, minutes after which the newest value counts as stale)
    "geo_mag_primary": ("json/goes/primary/magnetometers-7-day.json", 30),
    "geo_mag_secondary": ("json/goes/secondary/magnetometers-7-day.json", 30),
    "geo_electrons_secondary": ("json/goes/secondary/integral-electrons-7-day.json", 60),
    "geo_fluence_primary": ("json/goes/primary/integral-electron-fluence-7-day.json", 2900),
    "geo_fluence_secondary": ("json/goes/secondary/integral-electron-flueuce-7-day.json", 2900),   # NOAA's spelling of the file
    "geo_differential": ("json/goes/primary/differential-electrons-1-day.json", 60),
    "geo_longitudes": ("json/goes/satellite-longitudes.json", None),
    "geo_refm": ("text/relativistic-electron-fluence-tabular.txt", 2900),
    "geo_refm_stats": ("text/relativistic-electron-fluence-statistics.txt", None),
}
STANDOFF = "geo_standoff"        # the one feed that is not NOAA's (CSV from CCMC's HAPI server)
STANDOFF_STALE = timedelta(minutes=60)
TIMEOUT_S, WALL_S = 12, 15       # one try per file, all at once: the deploy never waits longer than this for GEO
LONGITUDES_W = {19: 72.5, 18: 137.0}      # NOAA's satellite-longitudes.json, read 11 Dec 2026; used only if it cannot be read
DAY_LT = (6.0, 18.0)             # "on the dayside": local time at the satellite from 06 to 18
NOON_LT = (9.0, 15.0)            # within three hours of local noon
JOIN = timedelta(minutes=10)     # flagged minutes closer than this are one crossing (the boundary moves in and out)
OPEN = timedelta(minutes=15)
ALERT_PFU = 1000
FLUENCE_72H = 1e9
GEO_RE = 6.6
UNIT_FLUENCE = "electrons/(cm2 sr day)"

LABEL = ("Conditions at geostationary orbit: measured at NOAA's GOES satellites, with one forecast and one model output "
         "kept apart and labelled. The environment only: nothing here says what happened to any satellite.")
MP_RULE = ("A crossing is a stretch of 1-minute Hp below zero at a GOES magnetometer while that satellite's local time is "
           "06 to 18 (the dayside); flagged minutes less than 10 minutes apart are one crossing; start and end are its first "
           "and last flagged minute, and end is null while the newest minute is still flagged. Minutes NOAA marks as "
           "thruster firings (arcjet_flag) are left out. NOAA: \"If these data drop to near zero, or less, when the "
           "satellite is on the dayside, it may be due to a compression of the Earth's magnetopause into the "
           "geosynchronous orbit boundaries\". A lower bound: each satellite measures only at its own longitude and "
           "local time, and a crossing while the field outside the magnetopause points north leaves Hp positive. Hp "
           "below zero on the night side is the stretching of the magnetotail, not a crossing, and is counted apart.")
MP_REF = "https://www.spaceweather.gov/products/goes-magnetometer"
EL_BASIS = ("NOAA: \"Electron Event ALERTS are issued when the >2 MeV electron flux exceeds 1000 particles/(cm2 s sr)\" "
            "(1 pfu is one particle per cm2 per second per steradian), and \"the electron fluxes at geostationary orbit "
            "typically have their highest values near local noon and their lowest values near local midnight\", so a "
            "daily wave in the flux is not a storm. \"The >2 MeV electron data are not valid during significant proton "
            "events.\"")
EL_REF = "https://www.spaceweather.gov/products/goes-electron-flux"
H72_BASIS = ("The sum of the three newest daily fluences at the primary satellite. NOAA, of the flux alert level: \"An even "
             "more significant threshold is when the cumulative fluence exceeds 10^9 pfu over a 72-hour period.\"")
REFM_REF = "https://www.spaceweather.gov/products/relativistic-electron-forecast-model"
REFM_LABEL = ("Forecast: NOAA's Relativistic Electron Forecast Model (REFM), the 24-hour fluence of electrons at 2 MeV "
              "and above at geostationary orbit for each of the next three UTC days, as NOAA issued it. A model forecast "
              "from the solar wind speed, not a measurement.")
SKILL_NOTE = ("NOAA's own performance statistics for the model. Prediction efficiency: 1 is a perfect forecast, 0 is no "
              "better than the mean of the observations. A skill score below zero means the reference did better than "
              "the model; persistence, one of NOAA's two references, assumes each day equals the last observed day. "
              "These are the usual definitions; NOAA's statistics file does not restate them or define recurrence.")
STANDOFF_LABEL = ("Modelled magnetopause standoff distance (Space Weather Modeling Framework real-time run at NASA's "
                  "Community Coordinated Modeling Center, from iSWA): a model output, not a measurement")
STANDOFF_CREDIT = ("We acknowledge the Community Coordinated Modeling Center (CCMC) at Goddard Space Flight Center for the "
                   "use of ISWA, https://ccmc.gsfc.nasa.gov/tools/ISWA/. Model: Space Weather Modeling Framework (SWMF), "
                   "University of Michigan, real-time run SWMF2023.")
STANDOFF_NOTE = ("The distance from Earth's centre, in Earth radii, of the model's last closed magnetic field line on the "
                 "dayside: at local noon (nose_re) and at its closest point (min_re, at min_local_time_h). Geostationary "
                 "orbit is at 6.6 Earth radii. The model is driven by the solar wind measured upstream of Earth, so its "
                 "time stamps run some minutes ahead of the clock: that is travel time, not a forecast horizon. CCMC: "
                 "real-time outputs \"should be considered only as prototyping quality and in research context\".")
DIFF_NOTE = ("GOES differential electron flux by energy, as NOAA's file gives it; the file states no unit (GOES-R level-2 "
             "products use electrons/(cm2 s sr keV); not confirmed for this file). Hourly means. The lowest energies "
             "here, 79 to 271 keV, are above the 1 to 50 keV electrons that drive surface charging; no public feed of "
             "those was found.")


def iso(t):
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if t else None


def ts(s):
    s = re.sub(r"\.\d+$", "", str(s).strip().replace(" ", "T").rstrip("Z"))
    return datetime.fromisoformat(s).replace(tzinfo=UTC)


def sig(v, n=3):
    return None if v is None else float(f"{float(v):.{n}g}")


def sat_name(n):
    return f"GOES-{int(n)}"


def local_time(t, lon_w):
    """Local solar time in hours at a satellite lon_w degrees west of Greenwich."""
    return (t.hour + t.minute / 60 + t.second / 3600 - lon_w / 15) % 24


def local_noon_utc(lon_w):
    m = round((12 + lon_w / 15) % 24 * 60) % 1440
    return f"{m // 60:02d}:{m % 60:02d}"


def day_text(d):
    d = datetime.fromisoformat(str(d)[:10])
    return f"{d.day} {d:%b %Y}"


def time_text(t):
    return f"{day_text(iso(t))} {t:%H:%M} UTC"


def pow10(v):
    """1.2e8 -> '1.2 x 10^8', for a plain line."""
    m, e = f"{float(v):.1e}".split("e")
    return f"{m} x 10^{int(e)}"


# ---- reading the sources
def _get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=TIMEOUT_S) as r:
        return r.read()


def standoff_url(now, days=7):
    # the model clock runs ahead of the wall clock, so the window ends an hour after now
    return f"{HAPI}&time.min={iso(now - timedelta(days=days))}&time.max={iso(now + timedelta(hours=1))}"


def fetch(now, raw_dir=None, save_dir=None, getter=_get):
    """-> ({name: parsed or text}, {name: {"fetched", "error", "url"}}). With raw_dir, saved files only (no network)."""
    urls = {n: SWPC + p for n, (p, _) in FEEDS.items()}
    urls[STANDOFF] = standoff_url(now)
    ext = {n: (".txt" if u.endswith(".txt") else ".csv" if n == STANDOFF else ".json") for n, u in urls.items()}
    raw, meta = {}, {n: {"fetched": None, "error": "not read", "url": u} for n, u in urls.items()}

    def one(name):
        if raw_dir:
            return open(os.path.join(raw_dir, name + ext[name]), "rb").read()
        return getter(urls[name])
    pool = ThreadPoolExecutor(max_workers=len(urls))
    jobs = {pool.submit(one, n): n for n in urls}
    done, late = wait(jobs, timeout=WALL_S)
    pool.shutdown(wait=False)
    for j in late:
        meta[jobs[j]]["error"] = f"no answer in {WALL_S} s"
    for j in done:
        name = jobs[j]
        try:
            data = j.result()
            if save_dir and not raw_dir:
                os.makedirs(save_dir, exist_ok=True)
                open(os.path.join(save_dir, name + ext[name]), "wb").write(data)
            raw[name] = json.loads(data) if ext[name] == ".json" else data.decode("utf-8", "replace")
            meta[name].update(fetched=iso(now), error=None)
        except Exception as e:  # noqa: BLE001
            meta[name]["error"] = str(e)[:200]
    return raw, meta


# ---- parsing
def longitudes(rows):
    """NOAA's satellite-longitudes.json -> {satellite number: degrees west}, and whether the file was read."""
    out = {}
    for r in rows or []:
        try:
            if r.get("longitude") is not None:
                out[int(r["satellite"])] = float(r["longitude"])
        except Exception:  # noqa: BLE001
            pass
    return (out, True) if out else (dict(LONGITUDES_W), False)


def mag_samples(rows):
    """-> ({satellite: [(time, Hp, He, Hn, total)] oldest first}, {satellite: [times NOAA flags as thruster firings]})."""
    out, arc = {}, {}
    for r in rows or []:
        try:
            sat, t = int(r["satellite"]), ts(r["time_tag"])
            if r.get("arcjet_flag"):
                arc.setdefault(sat, []).append(t)
            elif isinstance(r.get("Hp"), (int, float)):
                out.setdefault(sat, []).append((t, float(r["Hp"]), r.get("He"), r.get("Hn"), r.get("total")))
        except Exception:  # noqa: BLE001
            pass
    return {s: sorted(v, key=lambda x: x[0]) for s, v in out.items()}, arc


def dayside(t, lon_w, window=DAY_LT):
    return window[0] <= local_time(t, lon_w) < window[1]


def crossings(samples, sat, lon_w, now):
    """Stretches of Hp below zero on the dayside at one satellite (MP_RULE) -> rows, oldest first."""
    flagged = [(t, hp) for t, hp, *_ in samples if hp < 0 and dayside(t, lon_w)]
    runs = []
    for t, hp in flagged:
        if runs and t - runs[-1][-1][0] < JOIN:
            runs[-1].append((t, hp))
        else:
            runs.append([(t, hp)])
    newest = samples[-1][0] if samples else None
    out = []
    for run in runs:
        low = min(run, key=lambda x: x[1])
        still = run[-1][0] == newest and now - newest < OPEN
        lt = local_time(run[0][0], lon_w)
        out.append({"id": f"MP-G{sat}-{run[0][0]:%Y-%m-%dT%H:%MZ}", "satellite": sat_name(sat), "longitude_w": lon_w,
                    "start": iso(run[0][0]), "end": None if still else iso(run[-1][0]), "minutes_below": len(run),
                    "hp_min_nt": round(low[1], 1), "hp_min_time": iso(low[0]), "local_time_h": round(lt, 1),
                    "near_noon": NOON_LT[0] <= lt < NOON_LT[1]})
    return out


def electron_samples(rows):
    """NOAA's integral electron rows -> [(time, pfu, satellite)] at 2 MeV and above, oldest first; the satellite is each row's own."""
    out = []
    for r in rows or []:
        try:
            if r.get("energy") == ">=2 MeV" and isinstance(r.get("flux"), (int, float)) and r["flux"] >= 0:
                out.append((ts(r["time_tag"]), float(r["flux"]), int(r["satellite"])))
        except Exception:  # noqa: BLE001
            pass
    return sorted(out)


def satellite_spans(samples):
    """[(time, value, satellite)] -> [{"satellite", "from", "to"}]: which satellite each stretch of a series came from."""
    out = []
    for t, _, sat in samples:
        if out and out[-1]["satellite"] == sat_name(sat):
            out[-1]["to"] = iso(t)
        else:
            out.append({"satellite": sat_name(sat), "from": iso(t), "to": iso(t)})
    return out


def fluence_rows(rows, role, today):
    """NOAA's daily fluence file -> [{"day", "fluence", "satellite", "role"}]; the time tag is the start of the UTC day."""
    out = []
    for r in rows or []:
        try:
            day = str(r["time_tag"])[:10]
            if r.get("energy") == ">=2 MeV" and isinstance(r.get("fluence"), (int, float)) and r["fluence"] >= 0 and day < today:
                out.append({"day": day, "fluence": sig(r["fluence"]), "satellite": sat_name(r["satellite"]), "role": role})
        except Exception:  # noqa: BLE001
            pass
    return sorted(out, key=lambda x: x["day"])


def _created(txt):
    m = re.search(r":Created:\s+(\d{4}) (\w{3}) (\d+) (\d{4}) UTC", txt or "")
    return datetime.strptime(f"{m[1]} {m[2]} {m[3]} {m[4]}", "%Y %b %d %H%M").replace(tzinfo=UTC) if m else None


def parse_refm(txt):
    """NOAA's REFM table -> {"issued", "input_note", "runs": [{"day", "observed", "wind_speed_km_s", "forecast": [d1, d2, d3]}]}.
    The table's own columns are used (Forecast Day 1, 2, 3 after the observed day); missing values are null."""
    runs = []
    for y, mo, d, obs, spd, f1, f2, f3 in re.findall(
            r"^(\d{4}) (\d\d) (\d\d)\s+(\S+)\s+(-?\d+)\s+(\S+)\s+(\S+)\s+(\S+)\s*$", txt or "", re.M):
        def val(s):
            try:
                v = float(s)
            except ValueError:
                return None
            return v if v > 0 else None
        runs.append({"day": f"{y}-{mo}-{d}", "observed": val(obs), "wind_speed_km_s": int(spd) if int(spd) > 0 else None,
                     "forecast": [val(f1), val(f2), val(f3)]})
    if not runs:
        return None
    m = re.search(r"#\s*(Based on observed solar wind speed[^\n]*)", txt)
    return {"issued": iso(_created(txt)), "input_note": " ".join(m[1].split()) if m else None,
            "runs": sorted(runs, key=lambda r: r["day"])}


def parse_refm_stats(txt):
    """NOAA's REFM statistics file -> {"created", "period", "leads": [...]}: the last year and the last 30 days per lead."""
    leads = []
    for row in re.findall(r"^\s*\+\s*(\d)\s+(-?[\d.]+)\s+(-?[\d.]+)\s+(-?[\d.]+)\s+(-?[\d.]+)\s+(-?[\d.]+)\s+(-?[\d.]+)\s*$", txt or "", re.M):
        v = [None if float(x) == -9.99 else float(x) for x in row[1:]]
        leads.append({"lead_days": int(row[0]), "prediction_efficiency": v[0], "skill_vs_persistence": v[1],
                      "skill_vs_recurrence": v[2], "last_30_days": {"prediction_efficiency": v[3], "skill_vs_persistence": v[4],
                                                                    "skill_vs_recurrence": v[5]}})
    if not leads:
        return None
    m = re.search(r"REFM output from:\s*(\d\d)/(\d\d)/(\d{4})\s*-\s*(\d\d)/(\d\d)/(\d{4})", txt)
    return {"created": iso(_created(txt)), "period": {"from": f"{m[3]}-{m[1]}-{m[2]}", "to": f"{m[6]}-{m[4]}-{m[5]}"} if m else None,
            "leads": leads}


def standoff_samples(txt):
    """CCMC's HAPI CSV -> [(time, nose Re, closest Re, local time of the closest point)] oldest first."""
    out = []
    for r in csv.reader(io.StringIO(txt or "")):
        try:
            nose, low = float(r[1]), float(r[2])
            if 0 < low < 100 and 0 < nose < 100:
                out.append((ts(r[0]), nose, low, float(r[3])))
        except Exception:  # noqa: BLE001
            pass
    return sorted(out)


def hourly(samples, lo, hi, key=lambda s: s[1]):
    """[(time, ...)] -> {hour start: [values]} for samples from lo to hi."""
    by = {}
    for s in samples:
        if lo <= s[0] <= hi:
            by.setdefault(s[0].replace(minute=0, second=0, microsecond=0), []).append(key(s))
    return by


# ---- the block
def _stale(name, raw, meta, newest, now):
    if name not in raw or newest is None:
        return True
    limit = FEEDS[name][1]
    return limit is not None and now - newest > timedelta(minutes=limit)


def build(raw, meta, now, swpc_raw=None, cur=None):
    """Everything read this run -> state: {"geo": the block for current.json, "series": geo.json, and the samples the day
    records need}. swpc_raw is the main collector's raw dict (its "electrons" feed is the primary satellite's flux)."""
    swpc_raw, cur = swpc_raw or {}, cur or {}
    lon, lon_read = longitudes(raw.get("geo_longitudes"))
    day0, lo7, lo24 = now.date().isoformat(), now - timedelta(days=7, hours=1), now - timedelta(hours=24)
    roles = {}                       # satellite number -> {"magnetometer": role, "electrons": role}

    # measured: the magnetometers
    mag, arc, mp_sat, all_cross = {}, {}, [], []
    for role in ("primary", "secondary"):
        name = f"geo_mag_{role}"
        got, flagged = mag_samples(raw.get(name))
        newest = max((v[-1][0] for v in got.values()), default=None)
        stale = _stale(name, raw, meta, newest, now)
        if not got:
            mp_sat.append({"satellite": None, "role": role, "stale": True})
            continue
        sat = max(got, key=lambda s: got[s][-1][0])         # the satellite of the newest row
        for s, v in got.items():
            mag.setdefault(s, []).extend(v)
            arc.setdefault(s, []).extend(flagged.get(s, []))
        roles.setdefault(sat, {})["magnetometer"] = role
        if sat not in lon:
            mp_sat.append({"satellite": sat_name(sat), "role": role, "stale": True, "note": "NOAA gives no longitude for this satellite"})
            continue
        v, w = got[sat], lon[sat]
        last = v[-1]
        d24 = [x for x in v if x[0] > lo24]
        day24 = [x for x in d24 if dayside(x[0], w)]
        low = min(day24, key=lambda x: x[1]) if day24 else None
        mp_sat.append({
            "satellite": sat_name(sat), "role": role, "longitude_w": w, "time": iso(last[0]), "hp_nt": round(last[1], 1),
            "he_nt": sig(last[2], 4), "hn_nt": sig(last[3], 4), "total_nt": sig(last[4], 4),
            "local_time_h": round(local_time(last[0], w), 1), "dayside": dayside(last[0], w),
            "minutes_read_24h": len(d24), "minutes_dayside_24h": len(day24),
            "hp_min_dayside_24h": {"nt": round(low[1], 1), "time": iso(low[0])} if low else None,
            "minutes_below_zero_dayside_24h": sum(1 for x in day24 if x[1] < 0),
            "minutes_below_zero_nightside_24h": sum(1 for x in d24 if x[1] < 0 and not dayside(x[0], w)),
            "thruster_minutes_left_out_24h": sum(1 for t in flagged.get(sat, []) if t > lo24), "stale": stale})
    for s in mag:
        mag[s] = sorted(set(mag[s]), key=lambda x: x[0])
        if s in lon:
            all_cross += crossings([x for x in mag[s] if x[0] >= lo7], s, lon[s], now)
    all_cross.sort(key=lambda c: c["start"], reverse=True)
    read = [m for m in mp_sat if not m["stale"]]
    mp = {"kind": "measured", "quantity": "Hp, the magnetic field component along Earth's spin axis, 1-minute averages (nT)",
          "rule": MP_RULE, "reference": MP_REF, "by_satellite": mp_sat, "crossings": all_cross,
          "crossings_24h": sum(1 for c in all_cross if (c["end"] or iso(now)) > iso(lo24)) if read else None,
          "in_progress": any(c["end"] is None for c in all_cross) if read else None,
          "stale": not read, "text": mp_text(mp_sat, all_cross, lo24, now)}

    # measured: electrons at 2 MeV and above
    el = {"primary": electron_samples(swpc_raw.get("electrons")), "secondary": electron_samples(raw.get("geo_electrons_secondary"))}
    el_sat = []
    for role, v in el.items():
        if not v:
            el_sat.append({"satellite": None, "role": role, "stale": True})
            continue
        t, pfu, sat = v[-1]
        roles.setdefault(sat, {})["electrons"] = role
        d24 = [x for x in v if x[0] > lo24 and x[2] == sat]
        top = max(d24, key=lambda x: x[1]) if d24 else None
        tail = [x[1] for x in v[-4:]]
        el_sat.append({
            "satellite": sat_name(sat), "role": role, "longitude_w": lon.get(sat), "pfu": sig(pfu, 4), "time": iso(t),
            "local_time_h": round(local_time(t, lon[sat]), 1) if sat in lon else None, "above_alert": pfu > ALERT_PFU,
            # NOAA alerts when the flux "exceeds 10^3 pfu for more than three consecutive five-minute periods"
            "alert_criterion_met": len(tail) == 4 and all(x > ALERT_PFU for x in tail),
            "max_24h_pfu": sig(top[1], 4) if top else None, "max_24h_time": iso(top[0]) if top else None,
            "minutes_above_alert_24h": 5 * sum(1 for x in d24 if x[1] > ALERT_PFU), "stale": now - t > timedelta(minutes=60)})
    today = now.date().isoformat()
    flu = fluence_rows(raw.get("geo_fluence_primary"), "primary", today) + fluence_rows(raw.get("geo_fluence_secondary"), "secondary", today)
    prim = [f for f in flu if f["role"] == "primary"]
    h72 = None
    if len(prim) >= 3:
        last3 = prim[-3:]
        d = [datetime.fromisoformat(f["day"]) for f in last3]
        if d[2] - d[0] == timedelta(days=2) and len({f["satellite"] for f in last3}) == 1:
            total = sum(f["fluence"] for f in last3)
            h72 = {"fluence": sig(total), "days": [f["day"] for f in last3], "satellite": last3[0]["satellite"],
                   "threshold": FLUENCE_72H, "above": total > FLUENCE_72H, "unit": "electrons/(cm2 sr) over 72 hours", "basis": H72_BASIS}
    s_now = ((cur.get("scales") or {}).get("S") or {}).get("now")
    el_read = [e for e in el_sat if not e["stale"]]
    electrons = {
        "kind": "measured", "quantity": "GOES integral electron flux at 2 MeV and above (5-minute averages, pfu) and its daily fluence",
        "alert_pfu": ALERT_PFU, "basis": EL_BASIS, "reference": EL_REF, "by_satellite": el_sat,
        "noaa_alerts": [a["id"] for a in cur.get("alerts") or [] if str(a.get("code", "")).startswith("ALTEF")],
        "noaa_alerts_note": "ids in alerts[] of NOAA's own electron alerts from the last 72 hours; alert_criterion_met is "
                            "worked out here from the measured flux and is not a NOAA alert",
        # NOAA: the channel is not valid during significant proton events; true when NOAA's S scale is at 1 or above
        "proton_event": None if s_now is None else s_now >= 1,
        "fluence": {"unit": UNIT_FLUENCE, "unit_note": "NOAA's table prints the unit as electrons/cm2-da-sr; a day is the UTC day",
                    "days": flu, "latest": prim[-1] if prim else None, "h72": h72,
                    "stale": _stale("geo_fluence_primary", raw, meta, ts(prim[-1]["day"]) + timedelta(days=1) if prim else None, now)},
        "stale": not el_read, "text": electron_text(el_sat, prim, h72, s_now)}

    # forecast: REFM
    refm, stats = parse_refm(raw.get("geo_refm")), parse_refm_stats(raw.get("geo_refm_stats"))
    forecast = {"kind": "forecast", "label": REFM_LABEL, "model": "Relativistic Electron Forecast Model (NOAA SWPC)",
                "reference": REFM_REF, "unit": UNIT_FLUENCE, "stale": True, "text": "No current forecast."}
    if refm and refm["issued"]:
        run = next((r for r in reversed(refm["runs"]) if any(f is not None for f in r["forecast"])), None)
        issued = ts(refm["issued"])
        if run:
            d0 = datetime.fromisoformat(run["day"])
            days = [{"day": (d0 + timedelta(days=i + 1)).date().isoformat(), "lead_days": i + 1, "fluence": f} for i, f in enumerate(run["forecast"])]
            total = sum(d["fluence"] for d in days) if all(d["fluence"] is not None for d in days) else None
            # a run is current while its first forecast day is today or later
            stale = now - issued > timedelta(minutes=FEEDS["geo_refm"][1]) or days[0]["day"] < today
            forecast.update(
                issued=refm["issued"], input_note=refm["input_note"],
                observed={"day": run["day"], "fluence": run["observed"], "wind_speed_km_s": run["wind_speed_km_s"]},
                days=days, h72={"fluence": sig(total), "threshold": FLUENCE_72H, "above": total > FLUENCE_72H,
                                "note": "the sum of the three forecast days, a forecast"} if total is not None else None,
                stale=stale)
    forecast["skill"] = dict(stats, note=SKILL_NOTE, summary=skill_summary(stats),
                             source=SWPC + FEEDS["geo_refm_stats"][0]) if stats else None
    if not forecast["stale"]:
        forecast["text"] = forecast_text(forecast)

    # modelled: the magnetopause standoff distance
    so = standoff_samples(raw.get(STANDOFF))
    standoff = {"kind": "modelled", "label": STANDOFF_LABEL, "credit": STANDOFF_CREDIT, "note": STANDOFF_NOTE,
                "geo_re": GEO_RE, "stale": True, "text": "No current model output."}
    if so:
        t, nose, low, lt = so[-1]
        d24 = [x for x in so if x[0] > lo24]
        least = min(d24, key=lambda x: x[2]) if d24 else None
        standoff.update(time=iso(t), nose_re=round(nose, 2), min_re=round(low, 2), min_local_time_h=lt, inside_geo=low <= GEO_RE,
                        min_24h={"re": round(least[2], 2), "time": iso(least[0])} if least else None,
                        samples_24h=len(d24), samples_inside_geo_24h=sum(1 for x in d24 if x[2] <= GEO_RE),
                        stale=now - t > STANDOFF_STALE)
        if not standoff["stale"]:
            standoff["text"] = standoff_text(standoff)

    sats = [{"satellite": sat_name(s), "longitude_w": lon.get(s), "local_noon_utc": local_noon_utc(lon[s]) if s in lon else None,
             "magnetometer": r.get("magnetometer"), "electrons": r.get("electrons")} for s, r in sorted(roles.items(), key=lambda x: -x[0])]
    geo = {"label": LABEL, "generated": iso(now), "satellites": sats,
           "satellites_note": "Longitude in degrees west from NOAA's satellite-longitudes.json" + ("" if lon_read else
                              " (not read this run: the values of 11 Dec 2026 are used)") + "; primary and secondary are NOAA's "
                              "roles for each instrument, read from the rows themselves. Local noon at the satellite is 12 hours "
                              "plus its west longitude over 15.",
           "magnetopause": mp, "electrons": electrons, "forecast": forecast, "modelled": {"standoff": standoff},
           "series_file": f"{SITE_URL}/data/swx/geo.json",
           "sources": ["noaa-swpc", "ccmc-iswa-swmf"]}

    # the series file
    hp_rows = []
    for s in sorted(mag, reverse=True):
        by = hourly(mag[s], lo7, now)
        hp_rows += [{"start": iso(h), "satellite": sat_name(s), "hp_min": round(min(v), 1), "hp_mean": round(sum(v) / len(v), 1),
                     "minutes": len(v), "local_time_h": round(local_time(h + timedelta(minutes=30), lon[s]), 1) if s in lon else None}
                    for h, v in sorted(by.items())]
    el_rows = []
    for role, v in el.items():
        for sat in sorted({x[2] for x in v}, reverse=True):
            by = hourly([x for x in v if x[2] == sat], lo7, now)
            el_rows += [{"start": iso(h), "satellite": sat_name(sat), "role": role, "max": sig(max(x)), "mean": sig(sum(x) / len(x))}
                        for h, x in sorted(by.items())]
    by_so = hourly(so, lo7, now + timedelta(hours=1), key=lambda s: (s[1], s[2]))
    series = {
        "contract": "nf-swx/1", "generated": iso(now), "label": LABEL, "satellites": sats,
        "magnetopause": {"kind": "measured", "rule": MP_RULE, "crossings": all_cross,
                         "hp_hourly": hp_rows, "hp_hourly_note": "Hp by UTC hour at each GOES magnetometer, 7 days: the lowest and "
                         "the mean 1-minute value (nT), the minutes read, and the satellite's local time at the middle of the hour"},
        "electrons": {"kind": "measured", "alert_pfu": ALERT_PFU, "basis": EL_BASIS,
                      "hourly": el_rows, "hourly_note": "Electrons at 2 MeV and above by UTC hour at each GOES satellite, 7 days: the "
                      "highest and the mean 5-minute flux (pfu). The primary satellite's hourly maximum is also particles.series in current.json",
                      "satellites": {role: satellite_spans(v) for role, v in el.items()},
                      "fluence_days": flu, "fluence_unit": UNIT_FLUENCE, "differential": differential(raw.get("geo_differential"), now)},
        "forecast": {"kind": "forecast", "label": REFM_LABEL, "unit": UNIT_FLUENCE, "issued": refm["issued"] if refm else None,
                     "input_note": refm["input_note"] if refm else None,
                     "runs": refm["runs"] if refm else [], "runs_note": "NOAA's table as issued: one run per UTC day, about 60 days. "
                     "day is the observed day; forecast holds the fluence for the next one, two and three days; null is NOAA's missing value",
                     "skill": forecast["skill"]},
        "modelled": {"standoff": {"kind": "modelled", "label": STANDOFF_LABEL, "credit": STANDOFF_CREDIT, "note": STANDOFF_NOTE,
                                  "geo_re": GEO_RE, "hourly": [{"start": iso(h), "nose_min_re": round(min(x[0] for x in v), 2),
                                                                "min_re": round(min(x[1] for x in v), 2), "samples": len(v)}
                                                               for h, v in sorted(by_so.items())]}},
        "sources": list(source_entries(raw, meta, now, so).values())}
    return {"geo": geo, "source_entries": source_entries(raw, meta, now, so), "series": series, "mag": mag, "lon": lon, "crossings": all_cross, "electrons": el, "fluence": flu,
            "refm": refm, "standoff": so, "now": now}


def differential(rows, now):
    """The primary satellite's differential electrons, last 24 hours -> energies, the newest values and hourly means."""
    by, sats = {}, set()
    for r in rows or []:
        try:
            m = re.match(r"(\d+) keV", r.get("energy") or "")
            if m and isinstance(r.get("flux"), (int, float)) and r["flux"] >= 0:
                by.setdefault(int(m[1]), []).append((ts(r["time_tag"]), float(r["flux"])))
                sats.add(int(r["satellite"]))
        except Exception:  # noqa: BLE001
            pass
    if not by:
        return None
    kev = sorted(by)
    newest = max(v[-1][0] for v in (sorted(x) for x in by.values()))
    hours = sorted({t.replace(minute=0, second=0, microsecond=0) for v in by.values() for t, _ in v})
    rows_out = []
    for h in hours:
        means = []
        for k in kev:
            x = [f for t, f in by[k] if h <= t < h + timedelta(hours=1)]
            means.append(sig(sum(x) / len(x)) if x else None)
        rows_out.append({"start": iso(h), "mean": means})
    return {"kind": "measured", "note": DIFF_NOTE, "satellite": ", ".join(sat_name(s) for s in sorted(sats, reverse=True)),
            "energies_kev": kev, "latest": {"time": iso(newest), "flux": [sig(dict(by[k]).get(newest)) for k in kev]},
            "hourly": rows_out, "stale": now - newest > timedelta(minutes=FEEDS["geo_differential"][1])}


def source_entries(raw, meta, now, standoff):
    feeds = [{"name": n, "url": meta.get(n, {}).get("url") or SWPC + FEEDS[n][0], "stale": n not in raw,
              "error": meta.get(n, {}).get("error")} for n in FEEDS]
    newest = standoff[-1][0] if standoff else None
    noaa = {"id": "noaa-swpc", "publisher": "NOAA Space Weather Prediction Center", "licence": "US Government work, public domain",
            "credit": "NOAA Space Weather Prediction Center", "url": "https://www.swpc.noaa.gov/", "feeds": feeds}
    return {"noaa": noaa, "ccmc": {
        "id": "ccmc-iswa-swmf", "publisher": "NASA Community Coordinated Modeling Center (CCMC), iSWA: Space Weather Modeling "
        "Framework real-time run (model by the University of Michigan)",
        "licence": "No licence stated. CCMC asks for acknowledgement and says real-time outputs are of prototyping quality, for research context",
        "credit": STANDOFF_CREDIT, "url": "https://ccmc.gsfc.nasa.gov/tools/ISWA/", "fetched": meta.get(STANDOFF, {}).get("fetched"),
        "stale": newest is None or now - newest > STANDOFF_STALE, "error": meta.get(STANDOFF, {}).get("error")}}


# ---- plain lines (consumers quote these; they state conditions and never an effect on any satellite)
def _names(rows):
    n = [f"{r['satellite']} ({r['longitude_w']:g} W)" for r in rows]
    return " or ".join(n) if len(n) < 3 else ", ".join(n[:-1]) + " or " + n[-1]


def mp_text(by_sat, crossings_, lo24, now):
    read = [m for m in by_sat if not m["stale"]]
    if not read:
        return "No current reading."
    recent = [c for c in crossings_ if (c["end"] or iso(now)) > iso(lo24)]
    missing = [m for m in by_sat if m["stale"]]
    tail = " Each satellite measures only at its own longitude and local time."
    if missing:
        tail += f" The {' and '.join(m['role'] for m in missing)} magnetometer was not read."
    if not recent:
        return (f"No magnetopause crossing was measured at {_names(read)} in the last 24 hours: Hp stayed above zero while "
                f"{'each' if len(read) > 1 else 'it'} was on the dayside." + tail)
    c = recent[0]
    if c["end"] is None:
        when = f"since {time_text(ts(c['start']))}"
    else:
        same = c["end"][:10] == c["start"][:10]
        when = f"from {time_text(ts(c['start']))[:-4]} to {ts(c['end']):%H:%M} UTC" if same else f"from {time_text(ts(c['start']))} to {time_text(ts(c['end']))}"
    more = f" It is one of {len(recent)} such stretches in the last 24 hours." if len(recent) > 1 else ""
    return (f"The magnetometer on {c['satellite']} ({c['longitude_w']:g} W) measured Hp below zero on the dayside {when} "
            f"({c['minutes_below']} minute{'s' if c['minutes_below'] != 1 else ''}, lowest {c['hp_min_nt']:g} nT), which NOAA says may "
            f"be due to the magnetopause being pushed inside geostationary orbit.{more}" + tail)


def electron_text(by_sat, prim, h72, s_now):
    read = [e for e in by_sat if not e["stale"]]
    if not read:
        return "No current reading."
    parts = []
    for e in read:
        side = (f"over NOAA's alert level of {ALERT_PFU:,} pfu" if e["above_alert"] else f"under NOAA's alert level of {ALERT_PFU:,} pfu")
        at = f" at {time_text(ts(e['time']))}" if e.get("time") else ""
        parts.append(f"{e['pfu']:,.0f} pfu at {e['satellite']}{at} ({side}; highest in 24 hours {e['max_24h_pfu']:,.0f} pfu)")
    text = "Electrons at 2 MeV and above at geostationary orbit: " + " and ".join(parts) + "."
    if prim:
        f = prim[-1]
        text += f" Fluence on {day_text(f['day'])} at {f['satellite']}: {pow10(f['fluence'])} electrons per cm2 per steradian."
    if h72:
        text += (f" The last three days sum to {pow10(h72['fluence'])}, {'over' if h72['above'] else 'under'} the 10^9 "
                 "that NOAA names as a more significant threshold.")
    if s_now:
        text += " A solar radiation storm is in progress, and NOAA says this electron channel is not valid during significant proton events."
    return text


def skill_summary(stats):
    if not stats:
        return None
    p = [x["skill_vs_persistence"] for x in stats["leads"]]
    if any(v is None for v in p):
        return None
    per = stats.get("period")
    span = f"for {day_text(per['from'])} to {day_text(per['to'])}" if per else "for the last year"
    nums = [f"{v:.2f}" for v in p]
    nums = ", ".join(nums[:-1]) + " and " + nums[-1] if len(nums) > 1 else nums[0]
    if all(v < 0 for v in p):
        return (f"NOAA's own statistics {span} give the model a skill score against persistence of {nums} at 1, 2 and 3 days: "
                "below zero at every lead, so assuming each day equals the last observed day did better than the model.")
    return f"NOAA's own statistics {span} give the model a skill score against persistence of {nums} at 1, 2 and 3 days."


def forecast_text(fc):
    days = [d for d in fc["days"] if d["fluence"] is not None]
    if not days:
        return "No current forecast."
    lst = [f"{pow10(d['fluence'])} on {day_text(d['day'])}" for d in days]
    joined = lst[0] if len(lst) == 1 else ", ".join(lst[:-1]) + " and " + lst[-1]
    text = (f"Forecast (NOAA's REFM model, issued {time_text(ts(fc['issued']))}): electron fluence at 2 MeV and above at "
            f"geostationary orbit of {joined}, in electrons per cm2 per steradian per day.")
    if (fc.get("skill") or {}).get("summary"):
        text += " " + fc["skill"]["summary"]
    return text


def standoff_text(s):
    text = (f"Modelled, not measured: the SWMF real-time run at NASA's CCMC puts the magnetopause {s['min_re']:.1f} Earth radii "
            f"from Earth's centre at its closest dayside point ({'inside' if s['inside_geo'] else 'outside'} geostationary "
            f"orbit at {GEO_RE:g})")
    if s.get("min_24h"):
        text += f"; lowest in 24 hours {s['min_24h']['re']:.1f}"
    return text + "."


# ---- one entry per UTC day
def day_entry(day, st):
    """What was read for one UTC day -> the day's geo entry (measured, forecast and modelled kept apart)."""
    t0 = datetime.fromisoformat(day).replace(tzinfo=UTC)
    t1 = t0 + timedelta(days=1)
    lon = st["lon"]
    hp = []
    for s in sorted(st["mag"], reverse=True):
        if s not in lon:
            continue
        v = [x for x in st["mag"][s] if t0 <= x[0] < t1]
        dv = [x for x in v if dayside(x[0], lon[s])]
        if v:
            low = min(dv, key=lambda x: x[1]) if dv else None
            hp.append({"satellite": sat_name(s), "minutes_read": len(v), "minutes_dayside": len(dv),
                       "hp_min_dayside_nt": round(low[1], 1) if low else None, "hp_min_dayside_time": iso(low[0]) if low else None,
                       "minutes_below_zero_nightside": sum(1 for x in v if x[1] < 0 and not dayside(x[0], lon[s]))})
    el = []
    for role, v in st["electrons"].items():
        for sat in sorted({x[2] for x in v}, reverse=True):
            d = [x for x in v if t0 <= x[0] < t1 and x[2] == sat]
            if d:
                top = max(d, key=lambda x: x[1])
                el.append({"satellite": sat_name(sat), "role": role, "max_pfu": sig(top[1], 4), "max_time": iso(top[0]),
                           "minutes_above_alert": 5 * sum(1 for x in d if x[1] > ALERT_PFU), "samples": len(d)})
    issued = []
    for run in (st["refm"] or {}).get("runs", []):
        lead = (t0.date() - datetime.fromisoformat(run["day"]).date()).days
        if 1 <= lead <= 3 and run["forecast"][lead - 1] is not None:
            issued.append({"from_day": run["day"], "lead_days": lead, "fluence": run["forecast"][lead - 1]})
    so = [x for x in st["standoff"] if t0 <= x[0] < t1]
    low = min(so, key=lambda x: x[2]) if so else None
    out = {
        "magnetopause": {"kind": "measured", "crossings": [c for c in st["crossings"] if c["start"] < iso(t1) and (c["end"] or iso(st["now"])) >= iso(t0)],
                         "by_satellite": hp} if hp else None,
        "electrons": {"kind": "measured", "alert_pfu": ALERT_PFU, "by_satellite": el,
                      "fluence": [f for f in st["fluence"] if f["day"] == day], "fluence_unit": UNIT_FLUENCE} if el else None,
        "forecast": {"kind": "forecast", "model": "REFM (NOAA SWPC)", "unit": UNIT_FLUENCE,
                     "issued_for_this_day": sorted(issued, key=lambda x: x["lead_days"])} if issued else None,
        "modelled": {"standoff": {"kind": "modelled", "min_re": round(low[2], 2), "time": iso(low[0]), "samples": len(so),
                                  "samples_inside_geo": sum(1 for x in so if x[2] <= GEO_RE), "geo_re": GEO_RE}} if low else None}
    return {k: v for k, v in out.items() if v} or None


# ---- the three calls tools/swx_now.py makes
def attach(cur, swpc_raw, now, raw_dir=None, save_dir=None):
    """Read the GEO sources and add cur["geo"], the satellite of each particle series and the source entries.
    -> state for add_days() and write(), or None. Never raises."""
    try:
        raw, meta = fetch(now, raw_dir, save_dir)
        st = build(raw, meta, now, swpc_raw, cur)
        cur["geo"] = st["geo"]
        src = st["source_entries"]
        for s in cur.get("sources") or []:
            if s.get("id") == "noaa-swpc" and isinstance(s.get("feeds"), list):
                s["feeds"] += src["noaa"]["feeds"]
        cur.setdefault("sources", []).append(src["ccmc"])
        p = cur.get("particles")
        if p:                                    # NOAA's primary satellite differs by instrument: each series names its own
            pr = [(ts(r["time_tag"]), r["flux"], int(r["satellite"])) for r in swpc_raw.get("protons") or []
                  if r.get("energy") == ">=10 MeV" and r.get("flux") is not None and r.get("satellite") is not None]
            pr.sort()
            el = st["electrons"]["primary"]
            p["protons_satellite"] = sat_name(pr[-1][2]) if pr else None
            p["electrons_satellite"] = sat_name(el[-1][2]) if el else None
            p["series_satellites"] = {"protons_10mev": satellite_spans(pr), "electrons_2mev": satellite_spans(el)}
            p["satellite_note"] = ("NOAA's primary satellite is set per instrument and can differ between protons and electrons: "
                                   "protons_satellite and electrons_satellite are read from the rows themselves, and "
                                   "series_satellites gives the satellite of each stretch of the 7-day series. The older key "
                                   "satellite is the proton satellite when protons were read.")
        bad = [n for n, m in meta.items() if m["error"]]
        if bad:
            print(f"::warning::swx_geo: not read: {', '.join(bad)}")
        return st
    except Exception as e:  # noqa: BLE001
        print(f"::warning::swx_geo: no GEO block this run: {str(e)[:200]}")
        cur["geo"] = {"label": LABEL, "generated": iso(now), "stale": True, "error": str(e)[:200]}
        return None


def add_days(days, st):
    """Add each day's geo entry to the day records being built this run. -> days. Never raises."""
    try:
        for day, rec in (days or {}).items() if st else []:
            entry = day_entry(day, st)
            if entry:
                rec["geo"] = entry
    except Exception as e:  # noqa: BLE001
        print(f"::warning::swx_geo: day entries not written: {str(e)[:200]}")
    return days


def write(out_dir, st):
    """Write geo.json beside current.json. Never raises."""
    try:
        if st:
            json.dump(st["series"], open(os.path.join(out_dir, "geo.json"), "w", encoding="utf-8", newline="\n"), separators=(",", ":"))
    except Exception as e:  # noqa: BLE001
        print(f"::warning::swx_geo: geo.json not written: {str(e)[:200]}")
