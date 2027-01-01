#!/usr/bin/env python3
"""station_seconds.py: short drops in GPS signal strength at fixed ground stations, from one-second files.

What it measures: a RINEX 2.11 file holds the signal strength (carrier-to-noise density, dB-Hz) of every GPS satellite
on L1, L2 and L5 (observables S1, S2, S5) for every second of a GPS day. Each satellite is compared with its own usual
strength at the same point of its path. A drop that most satellites share in the same second is a measured drop in GPS
L1 strength at that station. One station cannot confirm an event, and nothing here names a cause.

Usual strength: GPS satellites repeat their path about 246 seconds earlier each day. The usual strength of a satellite
is the median of its 30-second means at the same point of its path on the 16 days before the day being scored. At least
5 of those days must cover the point, and the usual strength must be 38 dB-Hz or more. The spread joins the
variation inside the 30 seconds with the variation between the days, and is never taken as less than 0.3 dB.

Strict rule: a second is flagged when at least 4 satellites are expected on L1, their median change is -3 dB or lower
and at least 75% of them are down by 3 dB or more. An expected satellite that is absent counts as 20 dB down.

Sensitive rule: each change is limited to -6..+3 dB and the changes are averaged, steadier satellites counting for
more. The running 30-minute median is taken off, and the rest is divided by its own spread over the day. A second is
flagged at 6 or more spreads below normal when the average is at least 1 dB down and at least 75% of the satellites
are down by 0.5 dB or more. It works less well with earlier days only, so it is for study.

Events: flags up to 30 seconds apart are joined, and an event needs 3 flagged seconds.

Repeat search: the day is divided into one-hour windows that start every 15 minutes, 96 in all. A day is a hit for a
window when a strict event starts in it and at least 90% of its seconds were scored. The chance of the best window is
found by moving each day's events to a random time of day, all together, 20,000 times, and is multiplied by the number
of tests (stations x two sets of days). A repeat event has hits on at least half of the days, a corrected chance below
1% and no window clear of the best one with as many hits. With a low chance and only one of the other two conditions
it is "possible, not confirmed".

This module only calculates. Files, downloads and storage are in tools/station_seconds_job.py.
"""
import gzip
import warnings
from datetime import date, datetime, timedelta, timezone

import numpy as np
from scipy.ndimage import median_filter

DAY = 86400
BANDS = ("S1", "S2", "S5")
NSAT = 33               # index = GPS satellite number, 0 unused
SHIFT = 246             # seconds earlier each day that the GPS sky repeats
LEAP = 18               # GPS time is this many seconds ahead of UTC (since 1 January 2017)
LOST = -20.0            # change given to an expected satellite that is absent, dB
EARLIER = 16            # days before the scored day that give the usual strength
MIN_EARLIER = 5         # of those days, how many must cover a point
MIN_NORMAL = 38.0       # dB-Hz
MIN_EPOCHS = 3600       # a file with fewer seconds than this is not used
JOIN = 31               # flags this many seconds apart or less (30 seconds between them) are one event
MIN_FLAGGED = 3
WINDOWS = 96            # one-hour windows, one every 15 minutes
WINDOW_MIN = 3240       # seconds that must be scored in a window (90%)
SIMULATIONS = 20000
EVENT_FIELDS = ["station", "start_utc", "end_utc", "duration_s", "flagged_s", "weekday", "strongest_drop_db",
                "typical_drop_db", "strongest_spreads", "satellites_expected", "l2_change_db", "l5_change_db"]


class BadFile(Exception):
    """A file that is not the RINEX 2 observation file it should be."""


# ---------------------------------------------------------------- reading

def read_rinex(path, day, chunk=32 << 20):
    """Read one gzipped RINEX 2.11 file. Returns (M, info): M int16 (3 bands, 33 satellites, 86400 seconds of the GPS
    day) in 0.01 dB-Hz with 0 for no value, and the facts from the header. Epochs of another date are left out."""
    m = np.zeros((3, NSAT, DAY), np.int16)
    seen = np.zeros(DAY, bool)
    info = {"event_records": 0}
    with gzip.open(path, "rb") as f:
        types = _header(f, info)
        lines_per_sat = (len(types) + 4) // 5
        # where each strength sits: (band, line within the satellite's record, first character)
        pos = [(b, types.index(c) // 5, 16 * (types.index(c) % 5)) for b, c in enumerate(BANDS) if c in types]
        if not pos:
            raise BadFile("no signal strength in the file")
        want = f"{day.year % 100:02d}{day.month:02d}{day.day:02d}"
        tail = b""
        while True:
            raw = f.read(chunk)
            buf = tail + raw
            used = _epochs(buf, types, lines_per_sat, pos, want, m, seen, info)
            tail = buf[used:]
            if not raw:
                break
    e = np.flatnonzero(seen)
    info["epochs"] = int(len(e))
    info["step"] = int(np.median(np.diff(e))) if len(e) > 1 else 0
    return m, info


def _header(f, info):
    types = []
    for raw in f:
        line = raw.decode("latin-1")
        label = line[60:].strip()
        if label == "RINEX VERSION / TYPE":
            info["version"] = line[:9].strip()
            if not info["version"].startswith("2"):
                raise BadFile("not a RINEX 2 file")
        elif label == "# / TYPES OF OBSERV":
            types += line[6:60].split()
        elif label == "INTERVAL":
            info["interval"] = float(line[:10])
        elif label == "REC # / TYPE / VERS":
            info["receiver"] = " ".join(line[20:60].split())
        elif label == "ANT # / TYPE":
            info["antenna"] = line[20:40].strip()
        elif label == "END OF HEADER":
            return types
    raise BadFile("no end of header")


def _epochs(buf, types, lines_per_sat, pos, want, m, seen, info):
    """Read every whole epoch in buf into m. Returns the number of bytes used."""
    b = np.frombuffer(buf, np.uint8)
    ends = np.flatnonzero(b == 10)
    n_lines = len(ends)
    if not n_lines:
        return 0
    starts = np.r_[0, ends[:-1] + 1]
    j = used = 0
    sec_, sat_, line_ = [], [], []
    while j < n_lines:                      # one turn per epoch; the satellite lines are read in bulk below
        line = buf[starts[j]:ends[j]]
        n = int(line[29:32])
        if line[28:29] not in (b"0", b"1"):     # an event record: n lines of notes or header follow
            if j + 1 + n > n_lines:
                break
            changed = []
            for q in range(j + 1, j + 1 + n):
                note = buf[starts[q]:ends[q]].decode("latin-1")
                if note[60:].strip() == "# / TYPES OF OBSERV":
                    changed += note[6:60].split()
            if changed and changed != types:
                raise BadFile("the list of observables changes inside the file")
            j += 1 + n
            used = j
            info["event_records"] += 1
            continue
        more = (n - 1) // 12                # satellite names run on to further lines after 12
        head = j + 1 + more
        if head + n * lines_per_sat > n_lines:
            break
        names = line[32:68].rstrip().ljust(36)
        for q in range(1, more + 1):
            names += buf[starts[j + q]:ends[j + q]][32:68].rstrip().ljust(36)
        sec = int(line[10:12]) * 3600 + int(line[13:15]) * 60 + int(round(float(line[15:26])))
        ymd = f"{int(line[1:3]):02d}{int(line[4:6]):02d}{int(line[7:9]):02d}"
        if sec < DAY and ymd == want:
            seen[sec] = True
            for i in range(n):
                number = names[3 * i + 1:3 * i + 3].strip()
                if names[3 * i] in b"G " and number:        # a blank entry has no number, and its lines are skipped
                    g = int(number)
                    if g < NSAT:
                        sec_.append(sec)
                        sat_.append(g)
                        line_.append(head + i * lines_per_sat)
        j = head + n * lines_per_sat
        used = j
    if line_:
        sec_, sat_, line_ = np.array(sec_), np.array(sat_), np.array(line_)
        padded = np.r_[b, np.zeros(128, np.uint8)]
        for band, row, x in pos:            # F14.3: characters 7-9 are the whole part, 10 the point, 11-13 decimals
            s0 = starts[line_ + row]
            full = ends[line_ + row] - s0 >= x + 14
            c = padded[s0[full][:, None] + x + np.arange(14)]
            k = c[:, 10] == 46
            d = np.where((c[k] >= 48) & (c[k] <= 57), c[k] - 48, 0).astype(np.int32)
            if len(d) and (d[:, 7] > 0).any():
                raise BadFile("a strength of 100 dB-Hz or more")
            m[band, sat_[full][k], sec_[full][k]] = (d[:, 8] * 1000 + d[:, 9] * 100 + d[:, 11] * 10 + d[:, 12]
                                                     + (d[:, 13] >= 5))
    return int(starts[used]) if used < n_lines else int(ends[-1]) + 1


def usable(info):
    """Why a file can't be used, or None when it can."""
    if info["epochs"] < 2:
        return "no observations in the file"
    if info["step"] != 1:
        return f"sampled every {info['step']} seconds"
    if info["epochs"] < MIN_EPOCHS:
        return "less than one hour of data"
    return None


# ---------------------------------------------------------------- usual strength

def bins(m):
    """30-second means and variances (dB) per band and satellite, NaN where fewer than 10 seconds have a value."""
    x = m.reshape(3, NSAT, 2880, 30).astype(np.float32) / 100
    n = (x > 0).sum(3)
    k = np.maximum(n, 1)
    mean = x.sum(3) / k
    var = np.maximum((x * x).sum(3, dtype=np.float64) / k - mean.astype(np.float64) ** 2, 0).astype(np.float32)
    mean[n < 10] = np.nan
    var[n < 10] = np.nan
    return mean, var


def column_median(r):
    """Count and median down the first axis of a 2-D array, leaving NaN out."""
    n = np.isfinite(r).sum(0)
    s = np.sort(r, 0)
    j = np.arange(r.shape[1])
    k = np.maximum(n, 1)
    return n, np.where(n > 0, (s[(k - 1) // 2, j] + s[k // 2, j]) / 2, np.nan)


def _median0(a):
    return column_median(a.reshape(len(a), -1))[1].reshape(a.shape[1:])


def usual(held, day, band):
    """Usual strength and spread (33, 2880) of one band on `day`, from the 16 days before it.
    held: date -> bins() of that day."""
    d = day.toordinal()
    means, variances = [], []
    for r in range(d - EARLIER, d):
        i = np.floor_divide(np.arange(2880) * 30 + SHIFT * (d - r), 30)
        source = r + np.floor_divide(i, 2880)           # the shift can run into the next day
        i %= 2880
        mean = np.full((NSAT, 2880), np.nan, np.float32)
        var = mean.copy()
        for q in np.unique(source):
            b = held.get(date.fromordinal(int(q)))
            if b is not None and q < d:
                k = source == q
                mean[:, k] = b[0][band][:, i[k]]
                var[:, k] = b[1][band][:, i[k]]
        means.append(mean)
        variances.append(var)
    means, variances = np.array(means), np.array(variances)
    n = np.isfinite(means).sum(0)
    level = _median0(means)
    spread = np.sqrt(_median0(variances) + (1.4826 * _median0(np.abs(means - level))) ** 2)
    level[(n < MIN_EARLIER) | (level < MIN_NORMAL)] = np.nan
    return level, np.maximum(spread, 0.3)


def earlier_days(held_days, day):
    """How many of the 16 days before `day` are in held_days."""
    return sum(day - timedelta(k) in held_days for k in range(1, EARLIER + 1))


# ---------------------------------------------------------------- scoring

def change(m, level):
    """Change from the usual strength per satellite and second, NaN where none is expected."""
    x = m.astype(np.float32) / 100
    x[x == 0] = np.nan
    e = np.repeat(level, 30, 1)
    return np.where(np.isfinite(e), np.where(np.isfinite(x), np.maximum(x - e, LOST), LOST), np.nan)


def score(m, normal):
    """Apply both rules to one day. normal: band index -> (usual strength, spread). Returns per-second arrays."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")     # means of empty slices where a station was silent
        on = (m > 0).any((0, 1))
        r = change(m[0], normal[0][0])
        n, drop = column_median(r)
        share3 = np.nansum(r <= -3, 0) / np.maximum(n, 1)
        ok = on & (n >= 4)

        w = np.repeat(1 / normal[0][1] ** 2, 30, 1)
        w[~np.isfinite(r)] = 0
        avg = (w * np.nan_to_num(np.clip(r, -6, 3))).sum(0) / np.maximum(w.sum(0), 1e-9)
        avg[~ok] = np.nan
        share05 = np.nansum(r <= -0.5, 0) / np.maximum(n, 1)
        tens = np.nanmean(avg.reshape(-1, 10), 1)
        g = np.isfinite(tens)
        if g.sum() < 30:
            spreads = avg = np.full(DAY, np.nan)
        else:
            filled = np.interp(np.arange(DAY // 10), np.flatnonzero(g), tens[g])
            avg = avg - np.interp(np.arange(DAY), np.arange(DAY // 10) * 10 + 4.5,
                                  median_filter(filled, 181, mode="nearest"))
            u = avg[ok]
            spreads = avg / (1.4826 * np.median(np.abs(u - np.median(u))))
        out = {"on": on, "ok": ok, "n": n, "drop": drop, "avg": avg, "spreads": spreads,
               "strict": ok & (drop <= -3) & (share3 >= 0.75),
               "sensitive": ok & (spreads <= -6) & (avg <= -1) & (share05 >= 0.75)}
        for band, key in ((1, "l2"), (2, "l5")):
            nn, v = column_median(change(m[band], normal[band][0]))
            out[key] = np.where(nn >= 2, v, np.nan)
    return out


def join_flags(flags):
    """[first second, last second, flagged seconds] for each event."""
    e = []
    for i in np.flatnonzero(flags):
        if e and i - e[-1][1] <= JOIN:
            e[-1][1] = int(i)
            e[-1][2] += 1
        else:
            e.append([int(i), int(i), 1])
    return [x for x in e if x[2] >= MIN_FLAGGED]


def utc(day, sec):
    """UTC text for a second of the GPS day."""
    t = datetime(day.year, day.month, day.day, tzinfo=timezone.utc) + timedelta(seconds=int(sec) - LEAP)
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def event_rows(station, day, s, rule):
    """One row (EVENT_FIELDS) per event of one rule."""
    rows = []
    depth = s["drop"] if rule == "strict" else s["avg"]
    for a, b, k in join_flags(s[rule]):
        i = np.flatnonzero(s[rule][a:b + 1]) + a
        other = [round(float(np.nanmedian(s[q][i])), 1) if np.isfinite(s[q][i]).any() else None for q in ("l2", "l5")]
        rows.append([station, utc(day, a), utc(day, b), b - a + 1, k, day.strftime("%a"),
                     round(float(depth[i].min()), 1), round(float(np.median(depth[i])), 1),
                     round(float(s["spreads"][i].min()), 1), int(np.median(s["n"][i])), *other])
    return rows


def window_ok(ok):
    """For each of the 96 one-hour windows, 1 when at least 90% of its seconds were scored."""
    c = np.r_[0, np.cumsum(np.r_[ok, ok[:3600]])]
    k = np.arange(WINDOWS) * 900
    return ((c[k + 3600] - c[k]) >= WINDOW_MIN).astype(int).tolist()


def score_day(station, day, m, held):
    """Score one station's day. Returns (strict rows, sensitive rows, summary)."""
    s = score(m, {b: usual(held, day, b) for b in range(3)})
    strict, sensitive = (event_rows(station, day, s, r) for r in ("strict", "sensitive"))
    return strict, sensitive, {
        "earlier_days": earlier_days(held, day),
        "seconds_scored": int(s["ok"].sum()),
        "seconds_no_data": int((~s["on"]).sum()),
        "seconds_not_scored": int((s["on"] & (s["n"] < 4)).sum()),
        "strict_flagged_s": int(s["strict"].sum()), "strict_events": len(strict),
        "sensitive_flagged_s": int(s["sensitive"].sum()), "sensitive_events": len(sensitive),
        "median_satellites_expected": float(np.median(s["n"])),
        "windows_ok": "".join(map(str, window_ok(s["ok"])))}


# ---------------------------------------------------------------- repeat search

def window_text(k):
    return f"{k // 4:02d}:{k % 4 * 15:02d}"


def parse_utc(t):
    return datetime.fromisoformat(t.replace("Z", "+00:00"))


def repeat_search(station_days, events, tests, seed=1801, simulations=None):
    """Look for a repeat time of day at one station.
    station_days: date -> windows_ok text; events: start_utc texts of strict events; tests: how many tests are made in
    all. Returns {"weekdays": {...}, "all days": {...}}."""
    simulations = simulations or SIMULATIONS
    days = sorted(station_days)
    index = {d: i for i, d in enumerate(days)}
    ok = np.array([[c == "1" for c in station_days[d]] for d in days], bool).reshape(len(days), WINDOWS)
    hits = np.zeros((len(days), WINDOWS), bool)
    for t in map(parse_utc, events):
        if t.date() in index:
            x = t.hour * 3600 + t.minute * 60 + t.second
            hits[index[t.date()], (x - np.arange(WINDOWS) * 900) % DAY < 3600] = True
    weekday = np.array([d.weekday() < 5 for d in days], bool)
    rng = np.random.default_rng(seed)
    return {name: _best_window(hits[k] & ok[k], ok[k], tests, rng, simulations)
            for name, k in (("weekdays", weekday), ("all days", np.ones(len(days), bool)))}


def _best_window(h, ok, tests, rng, simulations):
    n = len(h)
    total = h.sum(0)
    best = int(total.max()) if n else 0
    if not best:
        return {"days": n, "hits": 0, "result": "no events"}
    k = int(total.argmax())
    reached = 0
    for a in range(0, simulations, 2000):           # each day's events move to a random time of day, all together
        move = rng.integers(0, WINDOWS, (min(2000, simulations - a), n))
        j = (np.arange(WINDOWS)[None, None] + move[:, :, None]) % WINDOWS
        reached += int((h[np.arange(n)[None, :, None], j].sum(1).max(1) >= best).sum())
    chance = (1 + reached) / (1 + simulations)
    other = int(total[[q for q in range(WINDOWS) if 4 <= (q - k) % WINDOWS <= WINDOWS - 4]].max())
    scored = int(ok[:, k].sum())
    half, rare, alone = best * 2 >= scored, chance * tests < 0.01, other < best
    result = ("repeat event" if half and rare and alone else
              "possible, not confirmed" if rare and (half or alone) else "no repeat event")
    return {"days": n, "window_start_utc": window_text(k), "hits": best, "days_scored_in_window": scored,
            "best_other_window_hits": other, "typical_window_hits": float(np.median(total)),
            "corrected_chance": min(1.0, chance * tests), "result": result}


def shared_starts(rows, within=30):
    """Groups of strict events at two or more stations, each starting within `within` seconds of the one before."""
    out, group = [], []
    for r in sorted(rows, key=lambda r: r["start_utc"]) + [None]:
        if group and (r is None or (parse_utc(r["start_utc"])
                                    - parse_utc(group[-1]["start_utc"])).total_seconds() > within):
            if len({g["station"] for g in group}) > 1:
                out.append([{k: g[k] for k in ("station", "start_utc", "duration_s", "strongest_drop_db")}
                            for g in group])
            group = []
        if r:
            group.append(r)
    return out
