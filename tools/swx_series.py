#!/usr/bin/env python3
"""swx_series.py: the series, episodes and history parts of the space weather file (contract nf-swx/1).

Used by tools/swx_now.py. Standard library only.

  episodes      One record per stretch of time at or above level 1 of a NOAA scale, from NOAA's own series at their own
                cadence: G from the 3-hour planetary Kp, R from the GOES long-channel X-ray flux (1 minute), S from the
                GOES integral proton flux at 10 MeV and above (5 minutes). The rule is RULE below, published in the file.
  three_hour    R and S by the same 3-hour windows as Kp: the highest level and value in each window.
  hourly        GOES protons (>= 10 MeV) and electrons (>= 2 MeV): the highest value in each hour.
  alert_fields  The NOAA scale, level and validity times a NOAA alert, watch or warning states in its own text.
  history       Kp, Ap and F10.7 by day from GFZ Potsdam's index file (CC BY 4.0), and the usual levels worked out
                from it.
"""
import re
from datetime import datetime, timedelta, timezone

UTC = timezone.utc
G_KP = (4.67, 5.67, 6.67, 7.67, 9.0)            # Kp 5-, 6-, 7-, 8-, 9o: the lowest Kp of G1..G5 (9- is still G4)
R_FLUX = (1e-5, 5e-5, 1e-4, 1e-3, 2e-3)         # M1, M5, X1, X10, X20 in W/m2
S_PFU = (10, 100, 1000, 10000, 100000)
S_JOIN = timedelta(hours=3)
RULE = ("An episode opens at the first sample at or above the scale's level-1 threshold and closes at the first sample "
        "below it; end is null while the newest sample is still at or above it. A missing sample neither opens nor "
        "closes an episode. G uses the 3-hour planetary Kp, so its start and end are window bounds and its peak is the "
        "start of the window with the highest Kp. R episodes are never joined. S episodes less than 3 hours apart are "
        "one episode, because proton flux crosses 10 pfu several times as an event fades. start_truncated marks an "
        "episode already under way at the start of NOAA's 7-day series.")
BASIS = {"G": "NOAA planetary Kp at or above 5- (4.67), 3-hour windows",
         "R": "GOES long-channel (0.1-0.8 nm) X-ray flux at or above 1e-5 W/m2 (M1), 1-minute values",
         "S": "GOES integral proton flux at 10 MeV and above, at or above 10 pfu, 5-minute values"}
HISTORY_URL = "https://kp.gfz.de/app/files/Kp_ap_Ap_SN_F107_since_1932.txt"
HISTORY_FROM = "2020-01-01"
HISTORY_CREDIT = ("Matzka, J., Stolle, C., Yamazaki, Y., Bronkalla, O. and Morschhauser, A., 2021. The geomagnetic Kp index and "
                  "derived indices of geomagnetic activity. Space Weather, https://doi.org/10.1029/2020SW002641. F10.7: Dominion "
                  "Radio Astrophysical Observatory and Natural Resources Canada, as distributed in GFZ's file.")


def iso(t):
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if t else None


def ts(s):
    s = re.sub(r"\.\d+$", "", str(s).strip().replace(" ", "T").rstrip("Z"))
    return datetime.fromisoformat(s).replace(tzinfo=UTC)


def level(value, edges):
    return 0 if value is None else sum(1 for b in edges if value >= b * (1 - 1e-9))


def g_level(kp):
    return 0 if kp is None else sum(1 for b in G_KP if kp >= b - 1e-6)


def flare_class(flux):
    """A long-channel flux in W/m2 -> its class, cut (not rounded) to one decimal, so a class never reads above its flux."""
    if flux is None or flux <= 0:
        return None
    for letter, base in (("X", 1e-4), ("M", 1e-5), ("C", 1e-6), ("B", 1e-7), ("A", 1e-8)):
        if flux >= base * (1 - 1e-9) or letter == "A":
            return f"{letter}{int(flux / base * 10 + 1e-6) / 10:.1f}"


def xray_samples(rows):
    """NOAA's GOES X-ray rows -> [(time, long-channel flux)] in time order, bad values left out."""
    out = [(ts(r["time_tag"]), float(r["flux"])) for r in rows or []
           if r.get("energy") == "0.1-0.8nm" and r.get("time_tag") and isinstance(r.get("flux"), (int, float)) and r["flux"] > 0]
    return sorted(out)


def particle_samples(rows, energy):
    out = [(ts(r["time_tag"]), float(r["flux"])) for r in rows or []
           if r.get("energy") == energy and r.get("time_tag") and isinstance(r.get("flux"), (int, float)) and r["flux"] >= 0]
    return sorted(out)


def _stretches(samples, threshold, join=None):
    """[(time, value)] -> [[first index, last index at or above, index of the first sample below or None]]."""
    runs, cur = [], None
    for i, (_, v) in enumerate(samples):
        if v >= threshold * (1 - 1e-9):
            if cur is None:
                cur = [i, i, None]
            cur[1] = i
        elif cur is not None:
            cur[2] = i
            runs.append(cur)
            cur = None
    if cur is not None:
        runs.append(cur)
    if join:
        merged = []
        for r in runs:
            if merged and merged[-1][2] is not None and samples[r[0]][0] - samples[merged[-1][2]][0] < join:
                merged[-1][1:] = r[1:]
            else:
                merged.append(r)
        runs = merged
    return runs


def _episode(scale, samples, run, edges, estimated=False, step=None):
    a, b, c = run
    peak = max(range(a, b + 1), key=lambda i: samples[i][1])
    value = samples[peak][1]
    start = samples[a][0]
    end = None if c is None else (samples[b][0] + step if step else samples[c][0])
    ep = {"id": f"{scale}-{start:%Y-%m-%dT%H:%MZ}", "scale": scale, "start": iso(start), "peak": iso(samples[peak][0]),
          "end": iso(end), "level_max": level(value, edges) if scale != "G" else g_level(value),
          "value_max": float(f"{value:.3g}") if scale != "G" else value,
          "unit": {"G": "Kp", "R": "W/m2", "S": "pfu"}[scale], "basis": BASIS[scale], "estimated": bool(estimated)}
    if scale == "R":
        ep["class_max"] = flare_class(value)
    if a == 0:
        ep["start_truncated"] = True
    return ep


def episodes(kp_rows, xray, protons):
    """kp_rows: the file's indices.kp_3h rows; xray, protons: [(time, value)] in time order. -> episodes, newest first."""
    out = []
    kp = [(ts(r["start"]), r["kp"]) for r in kp_rows or []]
    for run in _stretches(kp, G_KP[0] - 1e-6):
        a, b, _ = run
        ep = _episode("G", kp, run, G_KP, estimated=any(kp_rows[i].get("kind") == "estimated" for i in range(a, b + 1)),
                      step=timedelta(hours=3))
        if run[2] is None and len(kp) - 1 == b:
            ep["end"] = None                       # the newest window is still at or above G1
        out.append(ep)
    out += [_episode("R", xray, run, R_FLUX) for run in _stretches(xray, R_FLUX[0])]
    out += [_episode("S", protons, run, S_PFU) for run in _stretches(protons, S_PFU[0], S_JOIN)]
    return sorted(out, key=lambda e: e["start"], reverse=True)


def three_hour(samples, edges, key, now, days=7):
    """The highest value and NOAA level in each 3-hour UTC window with a sample, oldest first."""
    by = {}
    lo = now - timedelta(days=days, hours=3)
    for t, v in samples:
        if t < lo or t > now:
            continue
        w = t.replace(hour=t.hour - t.hour % 3, minute=0, second=0, microsecond=0)
        if w not in by or v > by[w][1]:
            by[w] = (t, v)
    rows = []
    for w in sorted(by):
        t, v = by[w]
        row = {"start": iso(w), "max": level(v, edges), key: float(f"{v:.3g}"), "peak": iso(t)}
        if key == "flux_max":
            row["class_max"] = flare_class(v)
        rows.append(row)
    return rows


def hourly(protons, electrons, now, days=7, protons100=()):
    """GOES protons (>= 10 MeV, and >= 100 MeV when given) and electrons (>= 2 MeV): the highest value in each UTC
    hour, oldest first."""
    by = {}
    lo = now - timedelta(days=days, hours=1)
    for key, samples in (("protons_10mev_max", protons), ("electrons_2mev_max", electrons), ("protons_100mev_max", protons100)):
        for t, v in samples:
            if lo <= t <= now:
                h = t.replace(minute=0, second=0, microsecond=0)
                row = by.setdefault(h, {})
                if key not in row or v > row[key]:
                    row[key] = v
    return [{"start": iso(h), "protons_10mev_max": _sig(by[h].get("protons_10mev_max")),
             "protons_100mev_max": _sig(by[h].get("protons_100mev_max")),
             "electrons_2mev_max": _sig(by[h].get("electrons_2mev_max"))} for h in sorted(by)]


def _sig(v, n=3):
    return None if v is None else float(f"{v:.{n}g}")


def parse_ap_daily(txt):
    """SWPC's daily geomagnetic indices (30 days) -> [{"day", "ap"}]: NOAA's estimated planetary A index by day."""
    out = []
    for line in (txt or "").splitlines():
        m = re.match(r"^(\d{4}) (\d{2}) (\d{2})\s.*?(-?\d+)((?:\s+-?\d+\.\d\d){8})\s*$", line)
        if m and int(m[4]) >= 0:
            out.append({"day": f"{m[1]}-{m[2]}-{m[3]}", "ap": int(m[4])})
    return out


# ---- what a NOAA alert, watch or warning says about its own scale, level and validity
_MON = {m: i + 1 for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split())}


def _msg_time(s):
    m = re.search(r"(\d{4}) (\w{3}) (\d{1,2}) (\d{2})(\d{2}) UTC", s or "")
    return datetime(int(m[1]), _MON[m[2]], int(m[3]), int(m[4]), int(m[5]), tzinfo=UTC) if m and m[2] in _MON else None


def alert_fields(msg, issued):
    """-> {"scale", "level", "valid_from", "valid_to"} as the message states them; None where it states nothing.

    A warning gives 'Valid From' and 'Valid To' (or 'Now Valid Until'); an alert gives 'Threshold Reached' or 'Begin Time';
    a summary gives 'Begin Time' and 'End Time'; a geomagnetic storm watch gives the highest level by day, so its validity
    is the first to the last UTC day it names at G1 or above. 'NOAA Scale: G1 - Minor' (or 'Predicted NOAA Scale') gives
    the scale and level."""
    msg = (msg or "").replace("\r", "")
    out = {"scale": None, "level": None, "valid_from": None, "valid_to": None}

    def field(label):
        m = re.search(rf"^{label}:\s*(.*)$", msg, re.M)
        return _msg_time(m[1]) if m else None
    m = re.search(r"NOAA Scale:\s*([GRS])(\d)", msg)
    if m:
        out["scale"], out["level"] = m[1], int(m[2])
    start = field("Valid From") or field("Threshold Reached") or field("Begin Time")
    end = field("Now Valid Until") or field("Valid To") or field("End Time")
    days = re.search(r"Highest Storm Level Predicted by Day:\s*\n(.*?)(?:\n\s*\n|\Z)", msg, re.S)
    if days:
        named = []
        for mon, d, lvl in re.findall(r"(\w{3}) (\d{1,2}):\s+(G\d|None)", days[1]):
            if mon not in _MON:
                continue
            cand = [datetime(y, _MON[mon], int(d), tzinfo=UTC) for y in (issued.year - 1, issued.year, issued.year + 1)
                    if not (_MON[mon] == 2 and int(d) == 29 and y % 4)]
            named.append((min(cand, key=lambda t: abs(t - issued)), int(lvl[1]) if lvl != "None" else 0))
        hit = [(t, n) for t, n in named if n >= 1]
        if hit:
            out["scale"], out["level"] = "G", max(n for _, n in hit)
            start, end = min(t for t, _ in hit), max(t for t, _ in hit) + timedelta(days=1)
            out["by_day"] = [{"day": t.date().isoformat(), "level": n} for t, n in named]
    out["valid_from"], out["valid_to"] = iso(start), iso(end)
    return out


# ---- history from GFZ's index file, and the usual levels
def parse_history(txt, start=HISTORY_FROM):
    """GFZ's 'Kp_ap_Ap_SN_F107_since_1932.txt' -> one row per UTC day from `start`: the eight Kp values, Ap, F10.7
    (observed, sfu) and whether Kp is definitive. Missing values (-1) become null."""
    rows = []
    for line in (txt or "").splitlines():
        if line.startswith("#") or len(line) < 100:
            continue
        p = line.split()
        day = f"{p[0]}-{p[1]}-{p[2]}"
        if day < start or len(p) < 28:
            continue
        kp = [None if float(x) < 0 else round(float(x), 2) for x in p[7:15]]
        ap, f107, d = int(p[23]), float(p[25]), int(p[27])
        have = [k for k in kp if k is not None]
        rows.append({"day": day, "kp": kp, "ap": ap if ap >= 0 else None, "f107": f107 if f107 >= 0 else None,
                     "definitive": d >= 1, "kp_max": max(have) if have else None, "g_max": g_level(max(have)) if have else None})
    return rows


def _pct(vals, q):
    vals = sorted(vals)
    if not vals:
        return None
    k = (len(vals) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(vals) - 1)
    return round(vals[lo] + (vals[hi] - vals[lo]) * (k - lo), 2)


def usual(rows):
    """The usual levels over the history rows: Kp over every 3-hour window, the share of days by highest G level,
    and F10.7 over the whole span and its last 365 days."""
    if not rows:
        return None
    windows = [k for r in rows for k in r["kp"] if k is not None]
    days = [r for r in rows if r["g_max"] is not None]
    f = [r["f107"] for r in rows if r["f107"] is not None]
    f365 = [r["f107"] for r in rows[-365:] if r["f107"] is not None]
    share = lambda n: round(100 * sum(1 for r in days if r["g_max"] >= n) / len(days), 1) if days else None  # noqa: E731
    return {"since": rows[0]["day"], "to": rows[-1]["day"],
            "kp": {"median": _pct(windows, 0.5), "p90": _pct(windows, 0.9), "windows": len(windows),
                   "g1_days_pct": share(1), "g2_days_pct": share(2), "g3_days_pct": share(3), "g4_days_pct": share(4),
                   "days": len(days),
                   "basis": "Every 3-hour Kp window in the span (median and 90th percentile), and the share of UTC days "
                            "whose highest Kp reached each G level; GFZ Potsdam Kp, the newest days preliminary"},
            "f107": {"median": _pct(f, 0.5), "median_365d": _pct(f365, 0.5), "days": len(f),
                     "basis": "Median of the daily observed F10.7 over the span and over its last 365 days (sfu)"},
            "source": "gfz-kp"}
