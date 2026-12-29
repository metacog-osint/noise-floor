#!/usr/bin/env python3
"""srb_cn0.py: a network check for solar radio bursts at GPS L1, from carrier-to-noise at fixed GNSS stations.

What it measures: the carrier-to-noise density (C/N0, dB-Hz) that GPS receivers at fixed stations report for the L1
C/A signal, every 30 s. A strong solar radio burst at L band raises the noise in every antenna that can see the Sun,
so C/N0 falls at the same time on all satellites at every sunlit station, and not at all at stations where the Sun is
below the horizon. The check looks for exactly that pattern. It measures the drop; it does not measure the Sun. A
detection is "a drop consistent with a solar radio burst", never a confirmed burst, and never a flux.

Data: the daily 30 s RINEX observation files of open IGS stations (BKG GNSS Data Center, anonymous HTTPS; NASA CDDIS
when BKG does not hold the file; registry row `cors-igs`) and the IGS broadcast navigation file for satellite
elevations. These are the same station files the ground ROTI day job reads; nothing here runs at site deploy.

The rule (version 1.0, frozen in docs/validation/srb-cn0.md section 1 before any station file was read):
  1. Signal: GPS L1 C/A C/N0 (RINEX 3 `S1C`; RINEX 2 `S1`) decides. GPS L2 (`S2W`, else `S2L`, `S2X`, `S2S`; RINEX
     2 `S2`) goes through the same steps and is reported only.
  2. A station-day is used only if its median L1 value above 30 deg lies between 30 and 60 (so the file carries
     dB-Hz, which RINEX 2 does not guarantee) and its values step by 1 dB or less.
  3. Satellites at 30 deg elevation or higher. Per station-day, an elevation template: the median C/N0 of all GPS
     satellites in 5 deg elevation bins, interpolated; each satellite's own offset is its median difference from the
     template. Residual = C/N0 - template - offset.
  4. A satellite that is normally tracked (C/N0 present on 80 % or more of its epochs above the mask that day) and has
     no value at an epoch the file does carry counts as lost: residual -40 dB (below every threshold).
  5. Station series D: the median residual over satellites, with at least 4. D' = D minus its own centred 3-hour
     running median (at least 30 minutes of values), so only changes shorter than about an hour and a half remain.
  6. Sun elevation at each station from the Astronomical Almanac low-precision formula. Sunlit: 20 deg or higher.
     Night: -6 deg or lower. Stations in between belong to neither group.
  7. An epoch is flagged when at least 4 sunlit and at least 3 night stations have a D' value, the median D' of the
     sunlit stations is -1.0 dB or lower, at least 75 % of the sunlit stations are at -0.5 dB or lower, and the
     median D' of the night stations is above -0.5 dB.
  8. A detection is a run of at least 2 consecutive flagged epochs; runs closer than 5 minutes are one detection.
     An epoch with too few stations on either side is "not checked", never "no burst".

Commands
  stations                          the two station sets
  day DAY [--set O|H|OH] [--out F]  fetch and analyse one UTC day, print or write the day record
  hindcast PLAN.json --out F        run the pre-registered test plan (docs/validation/srb-cn0-plan.json)
Options --cache DIR (parsed station-days, default data/srb/cache) and --workers N.
"""
import argparse
import gzip
import json
import math
import os
import re
import sys
import warnings
from datetime import date, datetime, timedelta, timezone

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import station_cn0 as SC  # noqa: E402

VERSION = "1.0"                    # frozen in docs/validation/srb-cn0.md section 1
LABEL = "A drop in GPS carrier-to-noise at sunlit stations, consistent with a solar radio burst"
OUT = os.path.join(ROOT, "data", "srb")
STEP, NEP = SC.STEP, SC.NEP

MASK_DEG = 30.0                    # satellite elevation mask
EL_BIN = 5.0                       # elevation template bin, deg
MIN_BIN = 20                       # values a template bin needs
MIN_SAT_EPOCHS = 20                # epochs above the mask a satellite needs for an offset
MIN_SATS = 4                       # satellites a station epoch needs
TRACKED_SHARE = 0.8                # a satellite tracked on this share of its epochs above the mask is "normally tracked"
LOSS_DB = -40.0                    # residual of a normally tracked satellite with no value at a present epoch
UNIT_LO, UNIT_HI = 30.0, 60.0      # the station's median L1 value above the mask must lie here (dB-Hz)
MAX_STEP_DB = 1.0                  # coarsest value step a station may have
BASE_WIN = 361                     # 3 h of 30 s epochs, centred running median
MIN_BASE = 60                      # values the running median needs (30 min)
SUN_DAY = 20.0                     # Sun elevation at or above which a station is sunlit, deg
SUN_NIGHT = -6.0                   # Sun elevation at or below which a station is on the night side, deg
MIN_SUN = 4                        # sunlit stations an epoch needs
MIN_NIGHT = 3                      # night stations an epoch needs
DROP_DB = -1.0                     # median D' of the sunlit stations at or below this
STATION_DROP_DB = -0.5             # a sunlit station counts as down at or below this
SHARE = 0.75                       # share of sunlit stations that must be down
NIGHT_FLOOR_DB = -0.5              # median D' of the night stations must be above this
MIN_RUN = 2                        # consecutive flagged epochs
MERGE = 10                         # runs closer than this many epochs (5 min) are one detection

L1_CODES = ["S1C", "S1"]
L2_CODES = ["S2W", "S2L", "S2X", "S2S", "S2"]
KEEP = {"G": L1_CODES + L2_CODES}

# Station sets. O: the stations the ground ROTI day job reads (tools/ground_roti.py), which is what a daily run
# would use. H: a fixed list of long-running IGS stations spread in longitude, written down before any file was
# read, for the days before the O stations existed; on each day, every listed station whose file an archive holds.
SET_H = ("BRMU CRO1 KOUR BRAZ SANT AREQ GLPS GODE MDO1 PIE1 GOLD UNSA MKEA KOKB THTI GUAM CHAT AUCK ISPA TSKB USUD "
         "SHAO TWTF PIMO NTUS DARW KARR ALIC TOW2 IISC HYDE LHAZ KIT3 DGAR SEY1 NKLG HRAO SUTH MAS1 RABT NICO RAMO "
         "MATE VILL ZIMM MALI").split()


def set_o():
    """The 17 stations the ground ROTI job read when this test was run (R.VALIDATED); stations added to that job
    later (16 Dec 2026) are not part of it."""
    import ground_roti as R
    return [s[:4] for s in R.STATIONS if s in R.VALIDATED]


def station_set(name):
    out = []
    for part in name.upper():
        for s in (set_o() if part == "O" else SET_H if part == "H" else ()):
            if s not in out:
                out.append(s)
    return out


# ---------------------------------------------------------------------------------------------- time and Sun

LEAPS = [("2017-01-01", 18), ("2015-07-01", 17), ("2012-07-01", 16), ("2009-01-01", 15), ("2006-01-01", 14),
         ("1999-01-01", 13)]


def leap_seconds(day):
    """GPS - UTC in seconds on a day (1999 on; no leap second has been added since 1 Jan 2017)."""
    d = SC.iso(day)
    for since, n in LEAPS:
        if d >= since:
            return n
    raise ValueError(f"no leap-second count before 1999 ({d})")


def epoch_unix(day):
    """UTC unix time of each 30 s epoch of a RINEX day (the epochs are GPS time)."""
    return SC.unix_day0(day) + np.arange(NEP) * STEP - leap_seconds(day)


def sun_elevation(lat, lon, unix):
    """Geometric elevation of the Sun's centre (deg) at lat/lon (deg) and UTC unix time(s). Astronomical Almanac
    low-precision formula (good to about 0.01 deg, 1950 to 2050); no refraction."""
    d = np.asarray(unix, float) / 86400.0 - 10957.5            # days from 2000-01-01 12:00 UT
    g = np.radians((357.529 + 0.98560028 * d) % 360.0)
    q = (280.459 + 0.98564736 * d) % 360.0
    lam = np.radians(q + 1.915 * np.sin(g) + 0.020 * np.sin(2 * g))
    eps = np.radians(23.439 - 0.00000036 * d)
    ra = np.arctan2(np.cos(eps) * np.sin(lam), np.cos(lam))
    dec = np.arcsin(np.sin(eps) * np.sin(lam))
    gmst = (18.697374558 + 24.06570982441908 * d) % 24.0
    ha = np.radians(gmst * 15.0 + lon) - ra
    la = math.radians(lat)
    return np.degrees(np.arcsin(np.sin(la) * np.sin(dec) + np.cos(la) * np.cos(dec) * np.cos(ha)))


def hhmm(unix):
    return datetime.fromtimestamp(float(unix), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------------------------------------- navigation

def parse_nav2(text, day):
    """RINEX 2 GPS navigation text -> {sat: [ephemeris dict]} with the keys tools/station_cn0.py's sky() uses.
    The week is brought to within half a 1024-week cycle of the day, for files that write it modulo 1024."""
    lines = text.splitlines()
    i = next((k + 1 for k, l in enumerate(lines) if l[60:80].strip() == "END OF HEADER"), 0)
    week_day = int(SC.gps_seconds(day) // 604800)
    eph, n = {}, len(lines)
    while i + 7 < n:
        rec = lines[i:i + 8]
        if not rec[0][:2].strip().isdigit():
            i += 1
            continue
        i += 8
        try:
            v = [SC._f(rec[0][22 + 19 * k:41 + 19 * k]) for k in range(3)]
            for r in rec[1:8]:
                v += [SC._f(r[3 + 19 * k:22 + 19 * k]) for k in range(4)]
        except ValueError:
            continue
        week = v[21]
        while week < week_day - 512:
            week += 1024
        eph.setdefault(f"G{int(rec[0][:2]):02d}", []).append({
            "crs": v[4], "dn": v[5], "m0": v[6], "cuc": v[7], "e": v[8], "cus": v[9], "sqrta": v[10],
            "toe": v[11], "cic": v[12], "om0": v[13], "cis": v[14], "i0": v[15], "crc": v[16], "w": v[17],
            "omd": v[18], "idot": v[19], "week": week, "health": v[24]})
    return eph


def parse_nav_any(text, day):
    first = text[:80]
    if first[:9].strip().startswith("2"):
        return parse_nav2(text, day)
    return SC.parse_nav(text)


# ---------------------------------------------------------------------------------------------- observations

def parse_obs3_gps(text, day, codes=None):
    """RINEX 3/4 observation text -> (header, {sat: {code: float32[NEP]}}, present), GPS signal-strength codes only.
    The same result as tools/station_cn0.py's parse_obs for those codes, read in one pass without holding the
    other constellations' lines (a multi-GNSS daily file is about 100 MB of text)."""
    codes = KEEP["G"] if codes is None else codes
    hdr, types, sysc = {}, {}, None
    it = iter(text.splitlines())
    for line in it:
        label = line[60:80].strip()
        if label == "RINEX VERSION / TYPE":
            hdr["version"] = line[:9].strip()
        elif label == "SYS / # / OBS TYPES":
            if line[0] != " ":
                sysc = line[0]
                types[sysc] = []
            types[sysc] += line[7:58].split()
        elif label == "APPROX POSITION XYZ":
            hdr["xyz"] = [float(line[0:14]), float(line[14:28]), float(line[28:42])]
        elif label == "MARKER NAME":
            hdr["marker"] = line[:60].strip()
        elif label == "REC # / TYPE / VERS":
            hdr["receiver"] = line[20:40].strip()
        elif label == "ANT # / TYPE":
            hdr["antenna"] = line[20:40].strip()
        elif label == "SIGNAL STRENGTH UNIT":
            hdr["ss_unit"] = line[:20].strip()
        elif label == "END OF HEADER":
            break
    if not hdr.get("version", "").startswith(("3", "4")):
        raise ValueError(f"not RINEX 3/4 observation data (version {hdr.get('version')})")
    want = [(c, 3 + 16 * k) for k, c in enumerate(types.get("G", [])) if c in codes]
    d0 = SC.pday(day)
    store, present, ki = {}, np.zeros(NEP, bool), -1
    for line in it:
        c0 = line[:1]
        if c0 == ">":
            ki = -1
            if len(line) > 31 and line[31].isdigit() and int(line[31]) > 1:
                continue                                   # event record: its lines never start with a GPS id
            try:
                sod = ((date(int(line[2:6]), int(line[7:9]), int(line[10:12])) - d0).days * 86400
                       + int(line[13:15]) * 3600 + int(line[16:18]) * 60 + float(line[18:29]))
            except ValueError:
                continue
            k = sod / STEP
            kr = int(round(k))
            if abs(k - kr) < 1e-3 and 0 <= kr < NEP:
                ki = kr
                present[ki] = True
        elif c0 == "G" and ki >= 0 and line[1:3].strip().isdigit():
            sat = line[:3].replace(" ", "0")
            for code, a in want:
                s = line[a:a + 14]
                if s.strip():
                    try:
                        v = float(s)
                    except ValueError:
                        continue
                    arr = store.get((sat, code))
                    if arr is None:
                        arr = store[(sat, code)] = np.full(NEP, np.nan, np.float32)
                    arr[ki] = v
    obs = {}
    for (sat, code), arr in store.items():
        obs.setdefault(sat, {})[code] = arr
    return hdr, obs, present


def parse_obs_any(text, day):
    if text[:9].strip().startswith("2"):
        return SC.parse_obs(text, day, keep=KEEP)
    return parse_obs3_gps(text, day)


# ---------------------------------------------------------------------------------------------- one station-day

def pick_code(obs, codes, el_ok):
    """The code (of `codes`, in order of preference) with the most values above the mask over all satellites; ties
    go to the earlier one. None if none has any."""
    best, best_n = None, 0
    for c in codes:
        n = 0
        for sat, d in obs.items():
            if sat[0] == "G" and c in d and sat in el_ok:
                n += int((np.isfinite(d[c]) & el_ok[sat]).sum())
        if n > best_n:
            best, best_n = c, n
    return best


def template(vals, els):
    """Elevation template from (values, elevations) above the mask: bin centres and medians of the bins with at
    least MIN_BIN values. None when fewer than two bins qualify."""
    edges = np.arange(MASK_DEG, 90.0 + EL_BIN, EL_BIN)
    xs, ys = [], []
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (els >= lo) & (els < hi if hi < 90.0 else els <= hi)
        if int(m.sum()) >= MIN_BIN:
            xs.append((lo + hi) / 2.0)
            ys.append(float(np.median(vals[m])))
    if len(xs) < 2:
        return None
    return np.array(xs), np.array(ys)


def residual_series(obs, sky, present, code):
    """One signal of one station-day -> dict(D float[NEP] (NaN where fewer than MIN_SATS), nsat int[NEP],
    lost int[NEP], median level, value step) or None when no template can be made.

    obs: {sat: {code: array[NEP]}}; sky: {sat: (az, el)}; present: bool[NEP] (the file has the epoch)."""
    sats = [s for s in sorted(obs) if s[0] == "G" and s in sky and code in obs[s]]
    if not sats:
        return None
    S = np.array([obs[s][code] for s in sats], float)
    el = np.array([sky[s][1] for s in sats], float)
    up = np.isfinite(el) & (el >= MASK_DEG)
    ok = up & np.isfinite(S) & (S > 0)
    if int(ok.sum()) < MIN_BIN * 2:
        return None
    level = float(np.median(S[ok]))
    uniq = np.unique(np.round(S[ok], 3))
    step = float(np.min(np.diff(uniq))) if len(uniq) > 1 else float("inf")
    t = template(S[ok], el[ok])
    if t is None:
        return None
    T = np.interp(el, t[0], t[1])
    r = np.full(S.shape, np.nan)
    lost = np.zeros(S.shape, bool)
    for i in range(len(sats)):
        m = ok[i]
        if int(m.sum()) < MIN_SAT_EPOCHS:
            continue
        r[i, m] = S[i, m] - T[i, m] - np.median(S[i, m] - T[i, m])
        expected = up[i] & present
        if m.sum() >= TRACKED_SHARE * max(int(expected.sum()), 1):
            gone = expected & ~m
            r[i, gone] = LOSS_DB
            lost[i, gone] = True
    n = np.isfinite(r).sum(0)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        D = np.nanmedian(r, axis=0)
    D[n < MIN_SATS] = np.nan
    return {"D": D, "nsat": n.astype(int), "lost": lost.sum(0).astype(int), "level": level, "step": step,
            "code": code}


def running_median(x, win=BASE_WIN, min_valid=MIN_BASE):
    """Centred running median over `win` epochs (window cut at the ends of the day); NaN below min_valid values."""
    n, h = len(x), win // 2
    out = np.full(n, np.nan)
    fin = np.isfinite(x)
    for k in range(n):
        lo, hi = max(0, k - h), min(n, k + h + 1)
        f = fin[lo:hi]
        if int(f.sum()) >= min_valid:
            out[k] = np.median(x[lo:hi][f])
    return out


def highpass(D):
    """D' = D minus its centred 3-hour running median. A lost-lock value (LOSS_DB) stays far below every threshold."""
    base = running_median(np.where(D <= LOSS_DB / 2, np.nan, D))
    return D - base


def usable(res):
    """The unit and step screen of rule step 2 -> (bool, reason)."""
    if res is None:
        return False, "no L1 C/A carrier-to-noise values above 30 deg"
    if not UNIT_LO <= res["level"] <= UNIT_HI:
        return False, f"median L1 value {res['level']:.1f} is outside {UNIT_LO:.0f} to {UNIT_HI:.0f} (not dB-Hz)"
    if res["step"] > MAX_STEP_DB + 1e-6:
        return False, f"values step by {res['step']:.2f} dB (coarser than {MAX_STEP_DB:.0f} dB)"
    return True, None


def analyse_station(hdr, obs, present, eph, day):
    """Parsed observations and ephemerides of one station-day -> the station record (arrays as float32)."""
    lat, lon, _ = SC.ecef_to_geodetic(*hdr["xyz"])
    sky = SC.sky(eph, hdr["xyz"], day)
    el_ok = {s: np.isfinite(sky[s][1]) & (sky[s][1] >= MASK_DEG) for s in sky}
    rec = {"lat": round(lat, 3), "lon": round(lon, 3), "receiver": hdr.get("receiver"),
           "antenna": hdr.get("antenna"), "version": hdr.get("version"), "epochs": int(present.sum())}
    c1 = pick_code(obs, L1_CODES, el_ok)
    r1 = residual_series(obs, sky, present, c1) if c1 else None
    ok, why = usable(r1)
    rec.update(usable=ok, reason=why)
    if r1 is not None:
        rec.update(l1_code=c1, level=round(r1["level"], 2), step=round(r1["step"], 3))
    if ok:
        rec["D1"] = highpass(r1["D"]).astype(np.float32)
        rec["nsat"] = r1["nsat"].astype(np.int16)
        rec["lost"] = r1["lost"].astype(np.int16)
    c2 = pick_code(obs, L2_CODES, el_ok)
    r2 = residual_series(obs, sky, present, c2) if c2 else None
    if r2 is not None and UNIT_LO - 15 <= r2["level"] <= UNIT_HI and r2["step"] <= MAX_STEP_DB + 1e-6:
        rec["l2_code"] = c2
        rec["D2"] = highpass(r2["D"]).astype(np.float32)
    return rec


# ---------------------------------------------------------------------------------------------- the network

def network(stations, day):
    """Station records ({name: rec with lat, lon, D1}) of one day -> per-epoch network series and the flags.

    Returns dict(unix, sun_med, night_med, share, n_sun, n_night, checked, flag, l2_sun_med, names, sun_el)."""
    names = [s for s in sorted(stations) if stations[s].get("usable") and "D1" in stations[s]]
    t = epoch_unix(day)
    n = len(names)
    D = np.full((n, NEP), np.nan)
    D2 = np.full((n, NEP), np.nan)
    sun = np.full((n, NEP), np.nan)
    for i, s in enumerate(names):
        D[i] = stations[s]["D1"]
        if "D2" in stations[s]:
            D2[i] = stations[s]["D2"]
        sun[i] = sun_elevation(stations[s]["lat"], stations[s]["lon"], t)
    fin = np.isfinite(D)
    day_m, night_m = fin & (sun >= SUN_DAY), fin & (sun <= SUN_NIGHT)
    n_sun, n_night = day_m.sum(0), night_m.sum(0)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        sun_med = np.nanmedian(np.where(day_m, D, np.nan), axis=0) if n else np.full(NEP, np.nan)
        night_med = np.nanmedian(np.where(night_m, D, np.nan), axis=0) if n else np.full(NEP, np.nan)
        l2 = np.nanmedian(np.where(day_m & np.isfinite(D2), D2, np.nan), axis=0) if n else np.full(NEP, np.nan)
    down = (day_m & (D <= STATION_DROP_DB)).sum(0)
    share = np.where(n_sun > 0, down / np.maximum(n_sun, 1), np.nan)
    checked = (n_sun >= MIN_SUN) & (n_night >= MIN_NIGHT)
    with np.errstate(invalid="ignore"):
        flag = checked & (sun_med <= DROP_DB) & (share >= SHARE) & (night_med > NIGHT_FLOOR_DB)
    return {"unix": t, "sun_med": sun_med, "night_med": night_med, "share": share, "n_sun": n_sun,
            "n_night": n_night, "checked": checked, "flag": flag, "l2_sun_med": l2, "names": names, "sun_el": sun,
            "D": D}


def runs(flag, min_run=MIN_RUN, merge=MERGE):
    """Flagged epochs -> [(first, last)] epoch indices: runs of at least min_run consecutive epochs, then runs
    closer than `merge` epochs joined."""
    out, k, n = [], 0, len(flag)
    while k < n:
        if flag[k]:
            j = k
            while j + 1 < n and flag[j + 1]:
                j += 1
            if j - k + 1 >= min_run:
                out.append([k, j])
            k = j + 1
        else:
            k += 1
    merged = []
    for a, b in out:
        if merged and a - merged[-1][1] - 1 < merge:
            merged[-1][1] = b
        else:
            merged.append([a, b])
    return [tuple(x) for x in merged]


def depth_text(db):
    if db <= LOSS_DB / 2:
        return "more than half of the satellites lost at most sunlit stations"
    return f"{-db:.1f} dB"


def detections(net):
    """The detections of a day, each with its times, depth and the stations behind it."""
    out = []
    for a, b in runs(net["flag"]):
        seg = net["sun_med"][a:b + 1]
        k = a + int(np.nanargmin(seg))
        st = []
        for i, s in enumerate(net["names"]):
            if np.isfinite(net["D"][i, k]):
                side = ("sunlit" if net["sun_el"][i, k] >= SUN_DAY else
                        "night" if net["sun_el"][i, k] <= SUN_NIGHT else "twilight")
                st.append({"station": s, "side": side, "sun_el": round(float(net["sun_el"][i, k]), 1),
                           "d_db": round(float(max(net["D"][i, k], LOSS_DB)), 2)})
        l2 = net["l2_sun_med"][k]
        out.append({
            "start": hhmm(net["unix"][a]), "end": hhmm(net["unix"][b] + STEP), "peak": hhmm(net["unix"][k]),
            "epochs": int(net["flag"][a:b + 1].sum()),
            "sunlit_median_db": round(float(max(net["sun_med"][k], LOSS_DB)), 2),
            "depth": depth_text(float(net["sun_med"][k])),
            "night_median_db": round(float(net["night_med"][k]), 2),
            "sunlit_stations": int(net["n_sun"][k]), "night_stations": int(net["n_night"][k]),
            "share_down": round(float(net["share"][k]), 2),
            "l2_sunlit_median_db": None if not np.isfinite(l2) else round(float(max(l2, LOSS_DB)), 2),
            "stations": st})
    return out


def day_record(stations, day):
    """The public record of one day: coverage, detections, the stations used and those left out."""
    net = network(stations, day)
    hours = []
    for h in range(24):
        sl = slice(h * 120, (h + 1) * 120)
        hours.append(round(float(net["checked"][sl].mean()), 2))
    quiet = net["checked"] & ~net["flag"]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        noise = {
            "sunlit_median_p01_db": None if not quiet.any() else round(float(np.nanpercentile(net["sun_med"][quiet], 1)), 2),
            "sunlit_median_min_db": None if not quiet.any() else round(float(np.nanmin(net["sun_med"][quiet])), 2),
            "sunlit_median_sd_db": None if not quiet.any() else round(float(np.nanstd(net["sun_med"][quiet])), 3)}
    return {
        "feed": "srb-cn0", "version": VERSION, "label": LABEL, "day": SC.iso(day),
        "checked_share": round(float(net["checked"].mean()), 3), "checked_by_hour": hours,
        "detections": detections(net), "noise": noise,
        "stations_used": net["names"],
        "stations_out": {s: r.get("reason") or "no data" for s, r in sorted(stations.items())
                         if not (r.get("usable") and "D1" in r)},
    }, net


# ---------------------------------------------------------------------------------------------- data access

_LIST = {}


def _listing(url, headers=None):
    key = url
    if key not in _LIST:
        try:
            if headers:                                    # CDDIS: plain-text listing
                txt = SC.http_get(url + "*?list", headers=headers).decode("latin-1")
                _LIST[key] = set(re.findall(r"^(\S+)\s", txt, re.M))
            else:
                _LIST[key] = set(re.findall(r'href="([^"?/][^"]*)"', SC.http_get(url).decode("latin-1")))
        except Exception:
            _LIST[key] = set()
    return _LIST[key]


def _match(files, sta, d):
    """The observation file of a 4-character station id in a directory listing: long RINEX 3 name first, then the
    RINEX 2 short name."""
    doy, yy = d.timetuple().tm_yday, d.year % 100
    pat = re.compile(rf"^{sta.upper()}\d\d[A-Z]{{3}}_[RSU]_{d.year}{doy:03d}0000_01D_30S_MO\.crx\.gz$")
    f = next((f for f in sorted(files) if pat.match(f)), None)
    if f:
        return f
    for ext in ("Z", "gz"):
        f = f"{sta.lower()}{doy:03d}0.{yy:02d}d.{ext}"
        if f in files:
            return f
    return None


def obs_url(sta, day):
    """(url, headers) of a station-day's daily observation file: BKG (IGS, then EUREF), then NASA CDDIS."""
    d = SC.pday(day)
    doy = d.timetuple().tm_yday
    for net in ("IGS", "EUREF"):
        url = f"{SC.BKG}/{net}/obs/{d.year}/{doy:03d}/"
        f = _match(_listing(url), sta, d)
        if f:
            return url + f, None
    h = SC.cddis_headers()
    if h:
        url = f"{SC.CDDIS}/{d.year}/{doy:03d}/{d.year % 100:02d}d/"
        f = _match(_listing(url, h), sta, d)
        if f:
            return url + f, h
    return None, None


def _decompress(raw, name):
    import hatanaka
    if name.endswith((".crx.gz", "d.Z", "d.gz")):
        try:
            return hatanaka.decompress(raw).decode("latin-1")
        except Exception:
            body = gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw
            if body[:3] == b"3.1":                      # compact RINEX 3.1 read as 3.0 (as tools/ground_roti.py)
                return hatanaka.decompress(b"3.0" + body[3:]).decode("latin-1")
            raise
    if name.endswith(".Z"):
        import ncompress
        return ncompress.decompress(raw).decode("latin-1")
    return gzip.decompress(raw).decode("latin-1")


NAV_FULL = 0.98                    # share of the day's epochs with ephemerides for 20 or more GPS satellites
NAV_SATS = 20


def nav_urls(day):
    """Candidate broadcast navigation files of a day, in order: BKG's IGS file, then NASA CDDIS's."""
    d = SC.pday(day)
    doy, yy = d.timetuple().tm_yday, d.year % 100
    out = []
    url = f"{SC.BKG}/IGS/BRDC/{d.year}/{doy:03d}/"
    files = _listing(url)
    for f in (f"BRDC00IGS_R_{d.year}{doy:03d}0000_01D_MN.rnx.gz", f"brdc{doy:03d}0.{yy:02d}n.Z",
              f"brdc{doy:03d}0.{yy:02d}n.gz", f"BRDC00WRD_S_{d.year}{doy:03d}0000_01D_MN.rnx.gz",
              f"BRDC00WRD_R_{d.year}{doy:03d}0000_01D_MN.rnx.gz"):
        if f in files:
            out.append((url + f, None))
            break
    h = SC.cddis_headers()
    if h:
        url = f"{SC.CDDIS}/{d.year}/{doy:03d}/{yy:02d}n/"
        files = _listing(url, h)
        for f in (f"brdc{doy:03d}0.{yy:02d}n.Z", f"brdc{doy:03d}0.{yy:02d}n.gz"):
            if f in files:
                out.append((url + f, h))
                break
    return out


def nav_coverage(eph, day, max_age=7200.0):
    """Share of the day's epochs at which at least NAV_SATS healthy GPS satellites have an ephemeris within
    max_age seconds (the age tools/station_cn0.py's sky() accepts). A file with gaps scores low."""
    t = SC.gps_seconds(day) + np.arange(NEP) * STEP
    n = np.zeros(NEP, int)
    for sat, recs in eph.items():
        if sat[0] != "G":
            continue
        toe = np.array([r["week"] * 604800.0 + r["toe"] for r in recs if r["health"] == 0 and r["sqrta"] > 1000])
        if len(toe):
            n += np.abs(t[:, None] - toe[None, :]).min(1) <= max_age
    return float((n >= NAV_SATS).mean())


def merge_eph(a, b):
    """Ephemerides of two files joined; a record with the same satellite, week and time of ephemeris is kept once."""
    out = {s: list(r) for s, r in a.items()}
    for s, recs in b.items():
        seen = {(r["week"], r["toe"]) for r in out.get(s, [])}
        out.setdefault(s, []).extend(r for r in recs if (r["week"], r["toe"]) not in seen)
    return out


def load_nav(day, cache):
    """GPS ephemerides of a day: the first candidate file, joined with the next one when it has gaps (some older
    BKG files do). Cached as JSON with the files used and the coverage."""
    p = os.path.join(cache, f"nav_{SC.iso(day)}.json.gz")
    if not os.path.exists(p):
        eph, used = {}, []
        for url, h in nav_urls(day):
            try:
                text = _decompress(SC.http_get(url, headers=h), url.rsplit("/", 1)[1])
                got = {s: r for s, r in parse_nav_any(text, day).items() if s[0] == "G"}
            except Exception:
                continue
            eph = merge_eph(eph, got)
            used.append(("CDDIS " if h else "BKG ") + url.rsplit("/", 1)[1])
            if nav_coverage(eph, day) >= NAV_FULL:
                break
        if not eph:
            return None
        os.makedirs(cache, exist_ok=True)
        tmp = f"{p}.{os.getpid()}.part"
        with gzip.open(tmp, "wt", encoding="utf-8") as f:
            json.dump({"files": used, "coverage": round(nav_coverage(eph, day), 4), "eph": eph}, f)
        os.replace(tmp, p)
    with gzip.open(p, "rt", encoding="utf-8") as f:
        return json.load(f)["eph"]


ARRAYS = ("D1", "D2", "nsat", "lost")


def load_station(sta, day, cache, fetch=True):
    """One station-day record from the cache, else fetched and analysed; a failure is a record with `reason`."""
    p = os.path.join(cache, f"{sta}_{SC.iso(day)}.npz")
    if os.path.exists(p):
        z = np.load(p, allow_pickle=False)
        rec = json.loads(str(z["meta"]))
        for k in ARRAYS:
            if k in z.files:
                rec[k] = z[k]
        return rec
    if not fetch:
        return None
    rec = {"usable": False}
    try:
        url, h = obs_url(sta, day)
        if not url:
            rec["reason"] = "no file at BKG or CDDIS"
        else:
            eph = load_nav(day, cache)
            if not eph:
                rec["reason"] = "no broadcast navigation file"
            else:
                text = _decompress(SC.http_get(url, timeout=300, headers=h), url.rsplit("/", 1)[1])
                hdr, obs, present = parse_obs_any(text, day)
                del text
                rec = analyse_station(hdr, obs, present, eph, day)
                rec["file"] = url.rsplit("/", 1)[1]
                rec["archive"] = "CDDIS" if h else "BKG"
    except Exception as e:                                 # a bad file leaves the station out; the day goes on
        rec = {"usable": False, "reason": f"not readable: {type(e).__name__}: {str(e)[:100]}"}
    os.makedirs(cache, exist_ok=True)
    arrays = {k: rec[k] for k in ARRAYS if k in rec}
    meta = {k: v for k, v in rec.items() if k not in ARRAYS}
    tmp = f"{p}.{os.getpid()}.part.npz"
    np.savez_compressed(tmp, meta=json.dumps(meta), **arrays)
    os.replace(tmp, p)
    return rec


def _load_one(args):
    sta, day, cache = args
    return sta, load_station(sta, day, cache)


def load_day(day, stations, cache, workers=1):
    jobs = [(s, SC.iso(day), cache) for s in stations]
    if workers > 1:
        load_nav(day, cache)                               # once, before the workers start
        from multiprocessing import Pool
        with Pool(workers) as pool:
            return dict(pool.imap_unordered(_load_one, jobs))
    return dict(_load_one(j) for j in jobs)


# ---------------------------------------------------------------------------------------------- the hindcast

def _t(day, hm):
    """'2006-12-06', '1841' -> UTC unix; letters NOAA puts before a time (B, U, A) are dropped."""
    hm = re.sub(r"[^0-9]", "", hm)
    d = SC.pday(day)
    return datetime(d.year, d.month, d.day, int(hm[:2]), int(hm[2:]), tzinfo=timezone.utc).timestamp()


def overlaps(det, lo, hi):
    a = datetime.strptime(det["start"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
    b = datetime.strptime(det["end"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
    return a <= hi and b >= lo


def window(day, row, pad_s):
    """A NOAA row [begin, max, end, ...] on a day -> (lo, hi) unix with the pad; an end before the begin is next day."""
    lo, hi = _t(day, row[0]), _t(day, row[2])
    if hi < lo:
        hi += 86400
    return lo - pad_s, hi + pad_s


def evaluate_event(ev, rec, net, pad_s=120, other_pad_s=300):
    """One event day of the plan against its day record -> the result row (see docs/validation/srb-cn0.md 2-3)."""
    day = ev["day"]
    out = {"day": day, "class": ev["class"], "set": ev.get("set"), "bursts": []}
    hit_any, testable_any = False, False
    for row in ev["rows"]:
        k = int(round((_t(day, row[1]) - net["unix"][0]) / STEP))
        k = min(max(k, 0), NEP - 1)
        testable = bool(net["checked"][k])
        lo, hi = window(day, row, pad_s)
        dets = [d for d in rec["detections"] if overlaps(d, lo, hi)]
        m = (net["unix"] >= lo) & (net["unix"] <= hi)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            deepest = float(np.nanmin(net["sun_med"][m])) if np.isfinite(net["sun_med"][m]).any() else None
        out["bursts"].append({
            "noaa": row, "testable": testable, "sunlit_at_max": int(net["n_sun"][k]),
            "night_at_max": int(net["n_night"][k]), "detected": bool(dets),
            "deepest_sunlit_median_db": None if deepest is None else round(max(deepest, LOSS_DB), 2),
            "detections": [{k2: d[k2] for k2 in ("start", "end", "peak", "depth", "sunlit_median_db",
                                                  "night_median_db", "sunlit_stations", "night_stations",
                                                  "l2_sunlit_median_db")} for d in dets]})
        testable_any |= testable
        hit_any |= bool(dets)
    out["testable"], out["detected"] = testable_any, hit_any
    wins = [window(day, r, other_pad_s) for r in ev["rows"] + ev.get("other_rows", [])]
    out["outside"] = [d for d in rec["detections"] if not any(overlaps(d, lo, hi) for lo, hi in wins)]
    out["checked_share"] = rec["checked_share"]
    out["stations_used"] = len(rec["stations_used"])
    return out


def run_hindcast(plan, cache, workers=1, log=print):
    res = {"version": VERSION, "plan": plan.get("name"), "events": [], "quiet": []}
    for ev in plan["events"]:
        st = load_day(ev["day"], station_set(ev["set"]), cache, workers)
        rec, net = day_record(st, ev["day"])
        row = evaluate_event(ev, rec, net)
        row["record"] = rec
        res["events"].append(row)
        log(f"event {ev['day']} {ev['class']}: testable={row['testable']} detected={row['detected']} "
            f"outside={len(row['outside'])} stations={row['stations_used']}")
    for q in plan["quiet"]:
        st = load_day(q["day"], station_set(q["set"]), cache, workers)
        rec, net = day_record(st, q["day"])
        res["quiet"].append({"day": q["day"], "set": q["set"], "for": q.get("for"), "record": rec})
        log(f"quiet {q['day']} set {q['set']}: detections={len(rec['detections'])} "
            f"checked={rec['checked_share']} stations={len(rec['stations_used'])}")
    return res


STRONG_SFU = 50000                 # a NOAA 1415 MHz row at or above this makes a strong burst
HIT_SHARE = 0.8                    # share of testable strong days that must be detected
MIN_TESTABLE = 5                   # testable strong days the hit mark needs


def strong_rows(ev):
    """The bursts of a strong day that the hit mark is about: rows of STRONG_SFU or more, or, when NOAA's row is
    below it and the day is strong on a published flux (see the plan's note), every row."""
    big = [b for b in ev["bursts"] if b["noaa"][5] >= STRONG_SFU]
    return big or ev["bursts"]


def summarise(res):
    """Hindcast results -> the three pre-registered marks (docs/validation/srb-cn0.md section 3) and the verdict."""
    def hits(sets):
        days = [e for e in res["events"] if e["class"] == "strong" and e["set"] in sets]
        testable = [e for e in days if any(b["testable"] for b in strong_rows(e))]
        got = [e for e in testable if any(b["testable"] and b["detected"] for b in strong_rows(e))]
        return days, testable, got

    def false(sets):
        q = [x for x in res["quiet"] if x["set"] in sets]
        fq = [(x["day"], x["set"], len(x["record"]["detections"])) for x in q if x["record"]["detections"]]
        ev = [e for e in res["events"] if e["set"] in sets]
        fe = [(e["day"], e["set"], len(e["outside"])) for e in ev if e["outside"]]
        return len(q), fq, len(ev), fe

    days, testable, got = hits(("H", "OH"))
    m1 = ("inconclusive" if len(testable) < MIN_TESTABLE else
          "pass" if len(got) >= HIT_SHARE * len(testable) else "fail")
    nq, fq, ne, fe = false(("H", "OH"))
    m2 = "pass" if not fq and not fe else "fail"
    odays, otest, ogot = hits(("O",))
    noq, foq, noe, foe = false(("O",))
    m3 = "fail" if (foq or foe or (otest and len(ogot) < HIT_SHARE * len(otest))) else "pass"
    verdict = "pass" if (m1, m2, m3) == ("pass", "pass", "pass") else \
        "inconclusive" if m1 == "inconclusive" and "fail" not in (m2, m3) else "fail"
    mod = [e for e in res["events"] if e["class"] == "moderate" and e["set"] in ("H", "OH")]
    return {
        "verdict": verdict,
        "m1_hits": {"result": m1, "strong_days": len(days), "testable": len(testable), "detected": len(got),
                    "missed": [e["day"] for e in testable if e not in got],
                    "not_testable": [e["day"] for e in days if e not in testable]},
        "m2_false_detections": {"result": m2, "quiet_days": nq, "quiet_days_with_detections": fq,
                                "event_days": ne, "event_days_with_detections_outside_noaa_rows": fe},
        "m3_daily_stations": {"result": m3, "quiet_days": noq, "quiet_days_with_detections": foq,
                              "event_days": noe, "event_days_with_detections_outside_noaa_rows": foe,
                              "strong_days": len(odays), "testable": len(otest), "detected": len(ogot),
                              "missed": [e["day"] for e in otest if e not in ogot]},
        "moderate_days": {"days": len(mod), "testable": sum(e["testable"] for e in mod),
                          "detected": sum(e["testable"] and e["detected"] for e in mod)},
    }


def plot_days(items, cache, path, pad_min=45):
    """One panel per (day, set, NOAA row or None, title): the sunlit and night medians of D' around the row (or the
    whole day), NOAA's begin-to-end window shaded, detections marked. Reads the cache only."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    n = len(items)
    cols = 2 if n > 1 else 1
    nrows = (n + cols - 1) // cols
    fig, axes = plt.subplots(nrows, cols, figsize=(6.4 * cols, 2.9 * nrows), squeeze=False)
    for ax in axes.flat[n:]:
        ax.axis("off")
    for ax, (day, sset, row, title) in zip(axes.flat, items):
        st = {s: r for s in station_set(sset) for r in [load_station(s, day, cache, fetch=False)] if r}
        rec, net = day_record(st, day)
        h = (net["unix"] - SC.unix_day0(day)) / 3600.0
        if row:
            lo, hi = window(day, row, 0)
            lo, hi = (lo - SC.unix_day0(day)) / 3600.0, (hi - SC.unix_day0(day)) / 3600.0
            ax.axvspan(lo, min(hi, 24.0), color="#f2c14e", alpha=0.25, lw=0, label="NOAA 1415 MHz burst, begin to end")
            x0, x1 = max(0.0, lo - pad_min / 60.0), min(24.0, hi + pad_min / 60.0)
        else:
            x0, x1 = 0.0, 24.0
        ck = net["checked"]
        ax.plot(h, np.where(ck, np.maximum(net["night_med"], -30), np.nan), color="#5b6770", lw=1.0,
                label="night stations, median")
        ax.plot(h, np.where(ck, np.maximum(net["sun_med"], -30), np.nan), color="#c8102e", lw=1.3,
                label="sunlit stations, median")
        for a, b in runs(net["flag"]):
            ax.plot([h[a], h[b]], [2.0, 2.0], color="#1f1f1f", lw=3, solid_capstyle="butt")
        ax.axhline(DROP_DB, color="#c8102e", lw=0.6, ls=":")
        ax.set_xlim(x0, x1)
        seg = net["sun_med"][(h >= x0) & (h <= x1) & ck]
        low = float(np.nanmin(seg)) if np.isfinite(seg).any() else -2.0
        ax.set_ylim(max(min(low * 1.15, -2.5), -32), 2.6)
        ax.set_title(title, fontsize=9, loc="left")
        ax.set_xlabel("hour UTC", fontsize=8)
        ax.set_ylabel("C/N0 change, dB", fontsize=8)
        ax.tick_params(labelsize=8)
        ax.grid(alpha=0.25, lw=0.5)
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch
    keys = [Line2D([], [], color="#c8102e", lw=1.3, label="sunlit stations, median"),
            Line2D([], [], color="#5b6770", lw=1.0, label="night stations, median"),
            Patch(color="#f2c14e", alpha=0.25, lw=0, label="NOAA 1415 MHz burst, begin to end"),
            Line2D([], [], color="#1f1f1f", lw=3, label="detection"),
            Line2D([], [], color="#c8102e", lw=0.6, ls=":", label=f"{DROP_DB:.1f} dB line of the rule")]
    fig.legend(handles=keys, fontsize=8, loc="lower center", ncol=len(keys), frameon=False)
    fig.tight_layout(rect=(0, 0.05, 1, 1))
    fig.savefig(path, dpi=110)
    plt.close(fig)


# ---------------------------------------------------------------------------------------------- commands

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("stations")
    p = sub.add_parser("day")
    p.add_argument("day")
    p.add_argument("--set", default="O")
    p.add_argument("--out")
    p = sub.add_parser("hindcast")
    p.add_argument("plan")
    p.add_argument("--out", required=True)
    for q in sub.choices.values():
        q.add_argument("--cache", default=os.path.join(OUT, "cache"))
        q.add_argument("--workers", type=int, default=1)
    a = ap.parse_args(argv)
    if a.cmd == "stations":
        print(json.dumps({"O": set_o(), "H": SET_H}, indent=1))
        return 0
    if a.cmd == "day":
        st = load_day(a.day, station_set(a.set), a.cache, a.workers)
        rec, _ = day_record(st, a.day)
        text = json.dumps(rec, indent=1)
        if a.out:
            with open(a.out, "w", encoding="utf-8") as f:
                f.write(text + "\n")
        else:
            print(text)
        return 0
    with open(a.plan, encoding="utf-8") as f:
        plan = json.load(f)
    res = run_hindcast(plan, a.cache, a.workers)
    res["summary"] = summarise(res)
    print(json.dumps(res["summary"], indent=1))
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(res, f, indent=1)
        f.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
