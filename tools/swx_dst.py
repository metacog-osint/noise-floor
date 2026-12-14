#!/usr/bin/env python3
"""swx_dst.py: which of USGS's two real-time Dst versions can be read, minute by minute.

USGS works Dst out from four stations (element Dst4: Honolulu, San Juan, Hermanus, Kakioka) and from three (Dst3:
Honolulu, San Juan, Guam). Dst4 is the reading unless it is the one at fault. Standard library only; tools/swx_geomag.py
uses it for geomag.dst_usgs.

Both versions from 19 Jul 2026 (the oldest minute USGS's service had on 14 Dec 2026) to 14 Dec 2026 were compared:
  - A real disturbance moves both at once. The largest shared jump was 46.3 nT (Dst4) and 45.9 nT (Dst3), 15:14 UTC
    10 Oct; in that storm the two never jumped apart by as much as 10 nT.
  - They can still drift apart slowly, by up to 28 nT in an hour's mean for a few hours at a time: the ring current is
    not the same at every longitude. That is not a fault, so a gap alone does not withhold the reading.
  - Faults come in one version only. Spikes: nine times Dst4 read about -3,280 nT for a minute or two. Offsets: from
    13:21 UTC 10 Dec Dst4 sat about 37 nT below Dst3, and for some hours from 20:28 UTC 21 Oct each version jumped alone.

So:
  spike     a minute at which the gap between the versions is 15 nT or more away from its median over the 10 minutes on
            each side: that minute is left out of the version that moved.
  offset    a jump of 15 nT or more in the gap, from the median of 5 minutes to the median of the next 5, that one version
            accounts for: from that minute that version is at fault, until a jump closes the gap or the gap has stayed
            under 15 nT for 6 hours. The other version is the reading meanwhile.
  unknown   a gap of 15 nT or more for 12 hours in a row, or for as long as there is data, with no jump that says which
            version moved: there is no reading.
A fault at a station both versions use (Honolulu or San Juan) moves both alike and is not found.
"""
from datetime import timedelta
from statistics import median

GAP_NT = 15
SPIKE_SIDE = 10                        # minutes on each side
ALONE_SPIKE_NT = 100                   # for a minute only one version has: away from that version's own median
STEP_SIDE = 5                          # minutes on each side
STEP_SPAN = timedelta(minutes=20)      # the minutes compared lie within this; a jump across a longer break is not judged
CLEAR_AFTER = timedelta(hours=6)
UNKNOWN_AFTER = timedelta(hours=12)
VERSIONS = ("Dst4", "Dst3")


def drop_spikes(rows):
    """[(time, Dst4 or None, Dst3 or None)] -> (the same without the spikes, [(time, version, value)] left out)."""
    out, dropped = [list(r) for r in rows], []
    for i, (t, a, b) in enumerate(rows):
        if a is None and b is None:
            continue
        near = rows[max(0, i - SPIKE_SIDE):i + SPIKE_SIDE + 1]
        if a is not None and b is not None:
            both = [(p[1], p[2]) for p in near if p[1] is not None and p[2] is not None]
            if len(both) < 5 or abs((a - b) - median(x - y for x, y in both)) < GAP_NT:
                continue
            k = 1 if abs(a - median(x for x, _ in both)) >= abs(b - median(y for _, y in both)) else 2
        else:
            k = 1 if a is not None else 2
            own = [p[k] for p in near if p[k] is not None]
            if len(own) < 5 or abs(rows[i][k] - median(own)) < ALONE_SPIKE_NT:
                continue
        out[i][k] = None
        dropped.append((t, VERSIONS[k - 1], rows[i][k]))
    return [tuple(r) for r in out], dropped


def find_steps(pairs):
    """[(time, Dst4, Dst3)] with both values -> {index: (version or None, step in nT)} of each one-sided jump."""
    marks = []
    for i in range(STEP_SIDE, len(pairs) - STEP_SIDE + 1):
        if pairs[i + STEP_SIDE - 1][0] - pairs[i - STEP_SIDE][0] > STEP_SPAN:
            continue
        before, after = pairs[i - STEP_SIDE:i], pairs[i:i + STEP_SIDE]
        a = median(p[1] for p in after) - median(p[1] for p in before)
        b = median(p[2] for p in after) - median(p[2] for p in before)
        if abs(a - b) >= GAP_NT:
            marks.append((i, a, b, median(p[1] - p[2] for p in before)))
    steps, group = {}, []
    for m in marks + [None]:
        if m and (not group or m[0] - group[-1][0] <= STEP_SIDE):
            group.append(m)
            continue
        if group:
            _, a, b, _ = max(group, key=lambda g: abs(g[1] - g[2]))
            base, half = group[0][3], abs(a - b) / 2
            # the first minute that is already more than half way
            first = next((j for j in range(group[0][0], min(group[-1][0] + STEP_SIDE, len(pairs)))
                          if abs(pairs[j][1] - pairs[j][2] - base) > half), group[0][0])
            big, small = (a, b) if abs(a) >= abs(b) else (b, a)
            who = VERSIONS[0] if big is a else VERSIONS[1]
            steps[first] = (who if abs(small) < abs(big) / 2 else None, big)
        group = [m] if m else []
    return steps


def review(rows, kept=None):
    """rows: [(time, Dst4 or None, Dst3 or None)] in time order. kept: an offset found by an earlier run that began before
    these rows or too near their start to be found again, {"version", "since", "step_nt"}. -> {"rows": rows without spikes, "fault": [None, "Dst4", "Dst3" or
    "unknown" for each row], "now": {"version", "since", "step_nt"} or None, "spikes": [...]}"""
    clean, spikes = drop_spikes(rows)
    at = [i for i, r in enumerate(clean) if r[1] is not None and r[2] is not None]
    pairs = [clean[i] for i in at]
    steps = find_steps(pairs)
    now = dict(kept) if kept and rows and kept["since"] < rows[0][0] + STEP_SPAN else None
    fault, wide, wide_at, narrow = [None] * len(clean), None, None, None
    last = 0

    def fill(upto, value):
        nonlocal last
        for j in range(last, upto):
            fault[j] = value
        last = upto
    for n, (i, (t, a, b)) in enumerate(zip(at, pairs)):
        gap = abs(a - b) >= GAP_NT
        step = steps.get(n)
        if step:
            fill(i, now["version"] if now else None)
            rest = pairs[n:n + STEP_SIDE]
            if abs(median(p[1] - p[2] for p in rest)) < GAP_NT:
                now = None
            else:
                who = step[0] or "unknown"
                if now and now["version"] != who:
                    who = "unknown"                # both versions have moved
                now = {"version": who, "since": t, "step_nt": step[1]}
            wide = narrow = None
        if gap:
            narrow = None
            if wide is None:
                wide, wide_at = t, n
        else:
            wide = None
            narrow = narrow or t
        if now and narrow and t - narrow >= CLEAR_AFTER:
            fill(i, now["version"])
            now = None
        if not now and wide and (t - wide >= UNKNOWN_AFTER or (wide_at == 0 and n == len(pairs) - 1)):
            fill(at[wide_at] if wide_at else 0, None)     # minutes before the first pair are no better known
            now = {"version": "unknown", "since": wide, "step_nt": None}
    fill(len(clean), now["version"] if now else None)
    return {"rows": clean, "fault": fault, "now": now, "spikes": spikes}


def reading(row, fault):
    """One row and its fault -> (value or None, version it comes from or None)."""
    version = {None: "Dst4", "Dst3": "Dst4", "Dst4": "Dst3"}.get(fault)
    value = row[VERSIONS.index(version) + 1] if version else None
    return value, version if value is not None else None
