#!/usr/bin/env python3
"""ground_interference.py: measured drops in GPS L1 signal strength at fixed stations while L5 held (pilot).

What it measures: at an open IGS station, the 5-minute median carrier-to-noise density (C/N0, dB-Hz) of the
1575.42 MHz signals (GPS L1 C/A, Galileo E1) and of the 1176.45 MHz signals (GPS L5, Galileo E5a), each against the
same station's own median of the 7 days before, at the same point of the satellites' daily repeat. A drop at 1575.42
MHz while 1176.45 MHz holds is a sign of interference on the L1 band: a fault in the antenna, its amplifier or the
cable would take both bands down together. It is a measurement at one antenna. It is a lower bound: a ground antenna
only sees emitters within its line of sight, which aircraft at altitude see much farther. It names no cause.

Data: the same daily 30 s RINEX files the ground ROTI layer reads (tools/ground_roti.py), the observables S1C/S1X
(1575.42 MHz) and S5Q/S5X/S5I (1176.45 MHz), and the broadcast ephemeris for elevations.

Rule (version 0.1, pilot; docs/validation/ground-interference.md):
  * per 5-minute bin, constellation (GPS, Galileo) and band: the median C/N0 over every satellite-epoch at or above
    15 deg elevation, and the number of satellites tracked;
  * the reference is the median, bin by bin, of the 7 days before, each shifted by 246 s a day (the GPS sky repeats
    about 246 s earlier each day); a reference bin needs 3 or more of those days;
  * a constellation counts when its reference tracks 4 or more satellites on that band in that bin;
  * a constellation's L1 is down in a bin when its median is 3 dB or more below its reference or it tracks fewer
    than 4 satellites, and normal when within 1 dB; its L5 held when it tracks 4 or more satellites with the median
    less than 1.5 dB below the reference, and down when it tracks fewer than 4 or is 3 dB or more below;
  * a bin is `l1-only` when one constellation's L1 is down while that same constellation's L5 held, and no
    constellation's L1 is normal; `all-bands` when every counted constellation's L1 and L5 are down. Galileo's sky
    does not repeat from day to day as GPS's does, so its reference wanders by 2-3 dB; one constellation that shows
    the signature on its own bands is enough;
  * an episode is 9 or more such bins (45 minutes) with gaps of 2 bins or less: `l1-only` (L1 down, L5 held) or
    `all-bands` (L1 and L5 down: power, antenna or interference, which this can't tell apart, never counted as
    interference).

Commands
  day DAY... --stations A,B      read the files (downloaded as the ROTI job does) and print episodes; reference days
                                 are read the same way (8 files per station)
"""
import argparse
import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import station_cn0 as SC  # noqa: E402

FEED = "ground-interference"
VERSION = "0.1"
LABEL = "A measured drop in GPS L1 signal strength at a fixed station while L5 held"
NEP, STEP = SC.NEP, SC.STEP
BIN = 10                             # epochs of 30 s in a 5-minute bin
NBIN = NEP // BIN                    # 288
MASK_DEG = 15.0
REF_DAYS = 7
REF_MIN_DAYS = 3
SHIFT_S = SC.SHIFT_S                 # 246 s a day (Agnew and Larson 2007)
DROP_DB = 3.0
HOLD_DB = 1.5
NORMAL_DB = 1.0
MIN_SATS = 4
MIN_BINS = 9
MAX_GAP = 2

# band key -> {system: observation codes by preference}
BANDS = {"1": {"G": ["S1C"], "E": ["S1C", "S1X", "S1B"]},
         "5": {"G": ["S5Q", "S5X", "S5I"], "E": ["S5Q", "S5X", "S5I"]}}
WANT = {s: [c for b in BANDS.values() for c in b.get(s, [])] for s in "GE"}
KEYS = [s + b for s in "GE" for b in "15"]          # G1, G5, E1, E5

# The stations read for this layer only (not for ROTI), with the place. Stations that are also ROTI stations
# (tools/ground_roti.py STATIONS) are read once, for both.
STATIONS = {
    "METG00FIN": "Metsähovi, Finland", "MET300FIN": "Metsähovi, Finland", "RIGA00LVA": "Riga, Latvia",
    "VIS000SWE": "Visby, Sweden", "SVTL00RUS": "Svetloe, Russia", "BUCU00ROU": "Bucharest, Romania",
    "ISTA00TUR": "Istanbul, Turkey", "POLV00UKR": "Poltava, Ukraine", "ZECK00RUS": "Zelenchukskaya, Russia",
    "BSHM00ISR": "Haifa, Israel", "NICO00CYP": "Nicosia, Cyprus", "DUBI00ARE": "Dubai, UAE",
    "DJIG00DJI": "Djibouti",
}


def profile(vals, sky):
    """Parsed observations ({sat: {code: float[NEP]}}) and sky ({sat: (az, el)}) -> {key: (median float[NBIN],
    satellites int[NBIN])} for G1, G5, E1, E5; NaN median where nothing was tracked. The code used per satellite is the
    first in BANDS's preference order that the satellite has."""
    out = {}
    for sysc in "GE":
        for b, by in BANDS.items():
            rows, ids = [], []
            for sat in sorted(vals):
                if sat[0] != sysc or sat not in sky:
                    continue
                code = next((c for c in by[sysc] if c in vals[sat]), None)
                if code is None:
                    continue
                v = vals[sat][code].copy()
                el = sky[sat][1]
                v[~(np.isfinite(el) & (el >= MASK_DEG))] = np.nan
                v[v <= 0] = np.nan
                if np.isfinite(v).any():
                    rows.append(v)
            if not rows:
                out[sysc + b] = (np.full(NBIN, np.nan), np.zeros(NBIN, int))
                continue
            a = np.array(rows).reshape(len(rows), NBIN, BIN)
            fin = np.isfinite(a)
            sats = fin.any(axis=2).sum(axis=0)
            flat = a.transpose(1, 0, 2).reshape(NBIN, -1)
            import warnings
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)
                med = np.nanmedian(flat, axis=1)
            out[sysc + b] = (med, sats.astype(int))
    return out


def shifted(arr, days_back):
    """A previous day's per-bin array, moved so that bin b lines up with bin b of the day: the sky that day was the
    same days_back * 246 s later in the UTC day. Bins shifted past the end are NaN (no wrap: that is another day)."""
    k = int(round(days_back * SHIFT_S / (BIN * STEP)))
    out = np.full(NBIN, np.nan)
    if k < NBIN:
        out[:NBIN - k] = np.asarray(arr, float)[k:]
    return out


def reference(prev):
    """prev: [(days_back, profile)] -> {key: (median float[NBIN], satellites float[NBIN], days int[NBIN])}."""
    import warnings
    ref = {}
    for key in KEYS:
        m = np.array([shifted(p[key][0], k) for k, p in prev if key in p]) if prev else np.empty((0, NBIN))
        s = np.array([shifted(np.where(np.isfinite(p[key][0]), p[key][1], np.nan), k) for k, p in prev if key in p]) \
            if prev else np.empty((0, NBIN))
        if not len(m):
            ref[key] = (np.full(NBIN, np.nan), np.full(NBIN, np.nan), np.zeros(NBIN, int))
            continue
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            ref[key] = (np.nanmedian(m, axis=0), np.nanmedian(s, axis=0), np.isfinite(m).sum(axis=0))
    return ref


def classify(prof, ref):
    """-> (state per bin: '' (nothing), 'l1-only', 'all-bands' or '?' (L1 down, L5 neither held nor down);
    per-bin dict of values for the episode summary: d1 and d5 are the changes of the constellation that decided the
    bin (the lower one when none did), n1 and n5 the satellites tracked on each band, all constellations).

    Each constellation is judged on its own bands only: an L1 drop counts as `l1-only` only when the same
    constellation's L5 held. Mixing them gave a false alarm at Cape Verde on 13 Dec 2026, when Galileo's E1 and E5a
    both sagged 3-5 dB at midday while GPS L1 was 1.5 dB down and GPS L5 held."""
    state = np.array([""] * NBIN, dtype=object)
    info = {k: np.full(NBIN, np.nan) for k in ("d1", "d5", "n1", "n5")}
    for b in range(NBIN):
        per, n1, n5 = {}, 0, 0
        for c in "GE":
            m1, s1 = prof[c + "1"][0][b], prof[c + "1"][1][b]
            r1, rs1, rd1 = (x[b] for x in ref[c + "1"])
            m5, s5 = prof[c + "5"][0][b], prof[c + "5"][1][b]
            r5, rs5, rd5 = (x[b] for x in ref[c + "5"])
            n1 += int(s1)
            n5 += int(s5)
            if not (rd1 >= REF_MIN_DAYS and np.isfinite(r1) and rs1 >= MIN_SATS):
                continue
            d1 = m1 - r1 if np.isfinite(m1) else np.nan
            l1 = "down" if s1 < MIN_SATS or d1 <= -DROP_DB else "normal" if d1 > -NORMAL_DB else "?"
            l5, d5 = None, np.nan
            if rd5 >= REF_MIN_DAYS and np.isfinite(r5) and rs5 >= MIN_SATS:
                d5 = m5 - r5 if np.isfinite(m5) else np.nan
                if s5 >= MIN_SATS and np.isfinite(d5) and d5 > -HOLD_DB:
                    l5 = "held"
                elif s5 < MIN_SATS or d5 <= -DROP_DB:
                    l5 = "down"
                else:
                    l5 = "?"
            per[c] = (l1, l5, d1, d5)
        info["n1"][b], info["n5"][b] = n1, n5
        if not per:
            continue
        d1s = [v[2] for v in per.values() if np.isfinite(v[2])]
        d5s = [v[3] for v in per.values() if np.isfinite(v[3])]
        info["d1"][b] = min(d1s) if d1s else np.nan
        info["d5"][b] = min(d5s) if d5s else np.nan
        if any(v[0] == "normal" for v in per.values()) or not any(v[0] == "down" for v in per.values()):
            continue
        only = [c for c, v in per.items() if v[0] == "down" and v[1] == "held"]
        if only:
            state[b] = "l1-only"
            info["d1"][b], info["d5"][b] = per[only[0]][2], per[only[0]][3]
        elif all(v[0] == "down" for v in per.values()) and all(v[1] == "down" for v in per.values()
                                                                 if v[1] is not None) \
                and any(v[1] is not None for v in per.values()):
            state[b] = "all-bands"
        else:
            state[b] = "?"
    return state, info


def episodes(state, info, day, min_bins=MIN_BINS, max_gap=MAX_GAP):
    """Runs of one class -> [{class, start, end, bins, l1_drop_db, l5_change_db, l1_sats, l5_sats}]. A run is
    min_bins or more bins of the class with gaps of max_gap bins or less."""
    out = []
    for cls in ("l1-only", "all-bands"):
        idx = np.flatnonzero(state == cls)
        if not len(idx):
            continue
        runs, cur = [], [idx[0]]
        for i in idx[1:]:
            if i - cur[-1] <= max_gap + 1:
                cur.append(i)
            else:
                runs.append(cur)
                cur = [i]
        runs.append(cur)
        for r in runs:
            if len(r) < min_bins:
                continue
            sel = np.array(r)

            def med(k):
                v = info[k][sel]
                v = v[np.isfinite(v)]
                return round(float(np.median(v)), 1) if len(v) else None
            t0, t1 = r[0] * BIN * STEP, (r[-1] + 1) * BIN * STEP
            out.append({"class": cls, "start": f"{day}T{t0 // 3600:02d}:{t0 % 3600 // 60:02d}Z",
                        "end": f"{day}T{t1 // 3600:02d}:{t1 % 3600 // 60:02d}Z" if t1 < 86400 else f"{day}T24:00Z",
                        "bins": len(r), "l1_drop_db": med("d1"), "l5_change_db": med("d5"),
                        "l1_sats": med("n1"), "l5_sats": med("n5")})
    return sorted(out, key=lambda e: e["start"])


# ---------------------------------------------------------------------------------------------- compact storage

def pack(prof):
    """Profile -> JSON-ready {key: [median x10 as int or None, ...], key + 'n': [satellites, ...]}."""
    out = {}
    for key, (m, s) in prof.items():
        out[key] = [None if not np.isfinite(v) else int(round(v * 10)) for v in m]
        out[key + "n"] = [int(v) for v in s]
    return out


def unpack(d):
    prof = {}
    for key in KEYS:
        if key in d:
            m = np.array([np.nan if v is None else v / 10.0 for v in d[key]])
            prof[key] = (m, np.array(d.get(key + "n") or [0] * NBIN, int))
    return prof


def bands_present(vals):
    """Which bands the file has for each system, e.g. ['E1', 'E5', 'G1', 'G5']."""
    got = set()
    for sat, obs in vals.items():
        for b, by in BANDS.items():
            if any(c in obs for c in by.get(sat[0], [])):
                got.add(sat[0] + b)
    return sorted(got)


def station_result(sta, prof, prev, day):
    """One station-day: its episodes against the reference made from prev ([(days_back, profile)])."""
    ref = reference(prev)
    state, info = classify(prof, ref)
    eps = episodes(state, info, day)
    for e in eps:
        e["station"] = sta
    return {"episodes": eps, "reference_days": len(prev),
            "bins": {"l1_only": int((state == "l1-only").sum()), "all_bands": int((state == "all-bands").sum()),
                     "unclear": int((state == "?").sum())}}


# ---------------------------------------------------------------------------------------------- the day file

OUT = os.path.join(ROOT, "data", "swx")
WORDING = ("A measured drop in GPS L1 signal strength at a fixed station while L5 held. It is a sign of interference on "
           "the L1 band at that antenna, not a finding of jamming and not its cause. It is a lower bound: a ground "
           "antenna sees an emitter only within its line of sight.")
ALL_BANDS = ("all-bands: L1 and L5 fell together. A power, antenna or cable fault looks the same as interference "
             "across both bands, so these are listed apart and never counted as interference.")
CREDIT = ["GNSS station data: International GNSS Service (IGS) and the station operators, via the BKG GNSS Data "
          "Center (igs.bkg.bund.de) or NASA CDDIS"]
LICENCE = ("CC BY 4.0. Derived from IGS station data (IGS terms of use: open to all users, attribution required); "
           "credit the IGS and the station operators")


def build(day, info, profiles, prev_docs, missing, failed, now=None):
    """The day file. info: {station: {place, lat, lon, receiver, antenna, region}}; profiles: {station: {"profile":
    packed, "bands": [...]}}; prev_docs: {days_back: earlier day file}; missing: stations not posted; failed:
    {station: reason}."""
    from datetime import datetime, timezone
    now = now or datetime.now(timezone.utc)
    stations, eps, problems = [], [], []
    for sta in sorted(profiles):
        pr = profiles[sta]
        row = dict(info.get(sta) or {"id": sta})
        row["id"] = sta
        row["bands"] = pr.get("bands") or []
        prev = [(k, unpack(d["profiles"][sta]["profile"])) for k, d in sorted(prev_docs.items())
                if k <= REF_DAYS and sta in (d.get("profiles") or {})]
        row["reference_days"] = len(prev)
        has5 = any(b.endswith("5") for b in row["bands"])
        has1 = any(b.endswith("1") for b in row["bands"])
        if not (has1 and has5):
            row["checked"] = False
            row["why_not"] = "no L5 or E5a in the file" if has1 else "no L1 or E1 in the file"
        elif len(prev) < REF_MIN_DAYS:
            row["checked"] = False
            row["why_not"] = f"reference needs {REF_MIN_DAYS} of the {REF_DAYS} days before; {len(prev)} available"
        else:
            r = station_result(sta, unpack(pr["profile"]), prev, day)
            row["checked"] = True
            row["bins"] = r["bins"]
            eps += r["episodes"]
        stations.append(row)
    for s, why in sorted(failed.items()):
        problems.append(f"{s}: {why}")
    if missing:
        problems.append(f"not posted when this file was made: {', '.join(sorted(missing))}")
    return {
        "feed": FEED, "version": VERSION, "status": "pilot", "day": day,
        "as_of": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "measure": LABEL, "note": WORDING, "all_bands_note": ALL_BANDS,
        "units": "dB-Hz (C/N0); changes in dB against the station's own reference",
        "sources": ["cors-igs"], "credit": CREDIT, "licence": LICENCE,
        "method": {"tool": "tools/ground_interference.py", "validation": "docs/validation/ground-interference.md",
                   "bands": "1575.42 MHz: GPS L1 C/A (S1C), Galileo E1 (S1C/S1X/S1B); 1176.45 MHz: GPS L5 and "
                            "Galileo E5a (S5Q/S5X/S5I)",
                   "bin_minutes": 5, "elevation_min_deg": MASK_DEG,
                   "reference": f"median of the {REF_DAYS} days before, each moved by {SHIFT_S:g} s a day; "
                                f"{REF_MIN_DAYS} or more days needed",
                   "l1_only": f"one constellation's L1 {DROP_DB:g} dB or more below its reference (or under "
                              f"{MIN_SATS} satellites) while its own L5 tracks {MIN_SATS} or more less than "
                              f"{HOLD_DB:g} dB below; no constellation's L1 within {NORMAL_DB:g} dB of its reference",
                   "all_bands": f"every constellation's L1 and L5 {DROP_DB:g} dB or more below, or under "
                                f"{MIN_SATS} satellites",
                   "episode": f"{MIN_BINS} or more 5-minute bins of one class with gaps of {MAX_GAP} bins or less"},
        "stations": stations, "episodes": sorted(eps, key=lambda e: (e["start"], e["station"])),
        "missing": sorted(missing), "failed": dict(sorted(failed.items())), "problems": problems,
        "counts": {"stations": len(stations), "checked": sum(1 for r in stations if r.get("checked")),
                   "l1_only": sum(1 for e in eps if e["class"] == "l1-only"),
                   "all_bands": sum(1 for e in eps if e["class"] == "all-bands")},
        "profiles_note": "profiles: per station and band (G1, G5, E1, E5), the 288 five-minute median C/N0 values x10 "
                         "(dB-Hz) and, under the key with 'n', the satellites tracked; the next days' reference",
        "profiles": {s: profiles[s] for s in sorted(profiles)},
    }


def write(doc, out_dir=OUT):
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, f"{doc['day']}.{FEED}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, separators=(",", ":"), ensure_ascii=False)
    return path


# ---------------------------------------------------------------------------------------------- command line

def _read(sta, day, eph_cache):
    import ground_roti as R
    d = SC.pday(day)
    listing = R.bkg_listing(day, "obs")
    f = R.obs_file(listing, sta, day)
    sub = R.raw_dir(day)
    if day not in eph_cache:
        nav = R.nav_file(R.bkg_listing(day, "nav"), day)
        p, _ = R.fetch(R.bkg_dir(day, "nav") + nav, sub, lambda: SC.cddis_nav_url(day), print)
        import gzip
        with gzip.open(p, "rb") as g:
            eph_cache[day] = SC.parse_nav(g.read().decode("latin-1"))
    if f:
        p, _ = R.fetch(R.bkg_dir(day, "obs") + f, sub, lambda: SC.cddis_obs_url(sta, day), print)
    else:
        url = SC.cddis_obs_url(sta, day)
        if not url:
            return None
        p = SC.download(url, os.path.join(sub, url.rsplit("/", 1)[1]), headers=SC.cddis_headers())
    text, _ = R.rinex_text(p)
    want = {s: R.WANT.get(s, []) + WANT.get(s, []) for s in "GE"}
    hdr, vals, _, _ = R.parse_obs(text, d, want)
    sky = SC.sky(eph_cache[day], hdr["xyz"], d)
    return profile(vals, sky), bands_present(vals), hdr


def main(argv=None):
    from datetime import timedelta
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("day")
    d.add_argument("days", nargs="+")
    d.add_argument("--stations", required=True)
    d.add_argument("--cache", default=os.path.join(ROOT, "data", "swx", "cn0-profiles"))
    a = ap.parse_args(argv)
    eph = {}
    os.makedirs(a.cache, exist_ok=True)

    def get(sta, day):
        fn = os.path.join(a.cache, f"{sta}_{day}.json")
        if os.path.exists(fn):
            with open(fn) as f:
                j = json.load(f)
            return (unpack(j["profile"]), j["bands"]) if j.get("profile") else None
        try:
            r = _read(sta, day, eph)
        except Exception as e:                       # noqa: BLE001
            print(f"  {sta} {day}: {type(e).__name__}: {str(e)[:100]}")
            r = None
        with open(fn, "w") as f:
            json.dump({"profile": pack(r[0]) if r else None, "bands": r[1] if r else None,
                       "receiver": r[2].get("receiver") if r else None}, f)
        return (r[0], r[1]) if r else None

    for day in a.days:
        d0 = SC.pday(day)
        for sta in a.stations.split(","):
            cur = get(sta, day)
            if not cur:
                print(f"{day} {sta}: no file")
                continue
            prev = []
            for k in range(1, REF_DAYS + 1):
                p = get(sta, (d0 - timedelta(days=k)).isoformat())
                if p:
                    prev.append((k, p[0]))
            r = station_result(sta, cur[0], prev, day)
            print(f"{day} {sta} bands {','.join(cur[1])} ref {r['reference_days']} d bins {r['bins']} "
                  + "; ".join(f"{e['class']} {e['start'][11:]}-{e['end'][11:]} ({e['bins']}) dL1 {e['l1_drop_db']} "
                              f"dL5 {e['l5_change_db']} n {e['l1_sats']}/{e['l5_sats']}" for e in r["episodes"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
