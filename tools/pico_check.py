#!/usr/bin/env python3
"""pico_check.py: amateur pico balloons from SondeHub Amateur -> GNSS spoofing episodes over a window (research tool).

Amateur pico balloons float at about 10-15 km for days to weeks and report their own GPS fix by APRS or WSPR, relayed
to SondeHub Amateur (amateur.sondehub.org; data CC BY-SA 2.0). They cross places where Noisefloor's aircraft are thin
(Iran, Libya, the Sahel). This reads a window once, finds the episodes where a balloon reported a position it cannot
have been at, and matches them to Noisefloor's ADS-B spoofing clusters. Method and results: docs/validation/pico.md.

It is a one-time research reader, not a daily lane: SondeHub asks clients not to poll its API, so a window is read
once and cached (one world summary per 3 days, then one track query per balloon that crossed an area, paced).

Rules (pico-1 frozen before the control area was scored; pico-1.1 added the two artefact rules marked * after the
first full run, see docs/validation/pico.md):
  float      a frame at 8,000 m or higher.
  false      a frame that is not float and lies 50 km or more from both of its float neighbours, where the float
             frame before is at most 24 h earlier (solar trackers are silent at night) and the float frame after is
             at most 3 h later. A pico balloon can't come down below 8 km and climb back within 3 h, and the 50 km
             keeps launches, landings and default positions out.
           * not at 0, 0 (a tracker with no fix sends zeros), and not more than 3,000 km from the float frame before
             (a second transmitter using the same callsign, or a relay error; a spoofed point that far is not
             plausible for a balloon this lane can read).
  episode    consecutive false frames. "repeated" when 2 or more frames sit within 10 km of each other (a frozen
             false point); "single" otherwise. A single frame can be a decoding or relay error (one was found 6,900 km
             from a balloon over Japan), so single episodes are listed and never counted as findings alone.
  cold start the episode's first frame is the balloon's first frame after 6 h or more of silence.
  match      the nearest Noisefloor ADS-B spoofing cluster (<day>.spoof-targets.json, release pnt-data-YYYY-MM) on the
             same day or the day either side, within 6 km or the cluster's own r90, whichever is larger. WSPR
             positions come as 6-character grid squares, about 8 x 4.6 km at 30 N, so 6 km is about the square's
             half-diagonal.

Payload callsigns are amateur radio callsigns: they are never written to the output. Balloons are numbered per run.

  python tools/pico_check.py --start 2026-09-17 --end 2026-12-16 [--cache DIR] [--out FILE] [--areas a,b,...]
"""
import argparse
import gzip
import json
import math
import os
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
API = "https://api.v2.sondehub.org/amateur/telemetry"
NF_RELEASES = "https://github.com/metacog-osint/noise-floor/releases/download"
UA = "noisefloor/1.0 (+https://github.com/metacog-osint/noise-floor)"
VERSION = "pico-1.1"
CREDIT = "Balloon positions: SondeHub Amateur (amateur.sondehub.org) and its contributors, CC BY-SA 2.0"
FLOAT_M, LOW_M = 8000, 8000
AWAY_KM = 50.0
FAR_KM = 3000.0
BEFORE_S, AFTER_S = 24 * 3600, 3 * 3600
REPEAT_KM = 10.0
COLD_S = 6 * 3600
MATCH_KM = 6.0
PAUSE_S = 12
# Areas: Noisefloor's suspected boxes (registry/interference_areas.json) plus Sudan and Iran, and a control far from
# known interference: the open North Atlantic.
EXTRA = {"sudan": [8.0, 22.0, 23.0, 38.5], "iran": [25.0, 50.0, 40.0, 63.0], "control-atlantic": [30.0, -60.0, 50.0, -20.0]}


def km(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 12742.0 * math.asin(min(1.0, math.sqrt(a)))


def ts(s):
    return datetime.fromisoformat(s[:19]).replace(tzinfo=timezone.utc)


def areas():
    with open(os.path.join(ROOT, "registry", "interference_areas.json"), encoding="utf-8") as f:
        out = {a["id"]: a["box"] for a in json.load(f)["areas"]}
    out.update(EXTRA)
    return out


def in_box(lat, lon, box):
    s, w, n, e = box
    return s <= lat <= n and w <= lon <= e


def frames(tv):
    """SondeHub telemetry {time: record} -> one frame a time, sorted: (datetime, lat, lon, alt, modulation)."""
    out = {}
    for v in tv.values():
        if v.get("lat") is None or v.get("lon") is None:
            continue
        t = v["datetime"][:19]
        out.setdefault(t, (t, float(v["lat"]), float(v["lon"]), float(v.get("alt") or 0), v.get("modulation")))
    return [out[t] for t in sorted(out)]


def episodes(fr):
    """Frames -> list of false episodes (dicts), by the rules in the module docstring."""
    fl = [i for i, f in enumerate(fr) if f[3] >= FLOAT_M]
    false = []
    for i, f in enumerate(fr):
        if f[3] >= LOW_M:
            continue
        before = [j for j in fl if j < i]
        after = [j for j in fl if j > i]
        if not before or not after:
            continue
        b, a = fr[before[-1]], fr[after[0]]
        if (ts(f[0]) - ts(b[0])).total_seconds() > BEFORE_S or (ts(a[0]) - ts(f[0])).total_seconds() > AFTER_S:
            continue
        if km(f[1], f[2], b[1], b[2]) < AWAY_KM or km(f[1], f[2], a[1], a[2]) < AWAY_KM:
            continue
        if (abs(f[1]) < 0.01 and abs(f[2]) < 0.01) or km(f[1], f[2], b[1], b[2]) > FAR_KM:
            continue
        false.append(i)
    eps, run = [], []
    for i in false:
        if run and i != run[-1] + 1:
            eps.append(run)
            run = []
        run.append(i)
    if run:
        eps.append(run)
    out = []
    for run in eps:
        pts = [fr[i] for i in run]
        lat = statistics.median(p[1] for p in pts)
        lon = statistics.median(p[2] for p in pts)
        prev = fr[run[0] - 1] if run[0] > 0 else None
        nxt = fr[next(j for j in fl if j > run[-1])]
        repeated = len(pts) >= 2 and max(km(p[1], p[2], lat, lon) for p in pts) <= REPEAT_KM
        out.append({"first": pts[0][0] + "Z", "last": pts[-1][0] + "Z", "frames": len(pts),
                    "kind": "repeated" if repeated else "single", "false_at": [round(lat, 4), round(lon, 4)],
                    "alt_m": [round(min(p[3] for p in pts)), round(max(p[3] for p in pts))],
                    "cold_start": prev is None or (ts(pts[0][0]) - ts(prev[0])).total_seconds() >= COLD_S,
                    "next_float": {"time": nxt[0] + "Z", "at": [round(nxt[1], 3), round(nxt[2], 3)],
                                   "alt_m": round(nxt[3]), "km": round(km(lat, lon, nxt[1], nxt[2]))},
                    "modulation": pts[0][4]})
    return out


def match(ep, clusters_by_day):
    """Nearest Noisefloor ADS-B spoofing cluster on the day or either side, if within MATCH_KM or its r90."""
    day = date.fromisoformat(ep["first"][:10])
    best = None
    for dd in (-1, 0, 1):
        d = (day + timedelta(days=dd)).isoformat()
        for c in clusters_by_day.get(d) or []:
            if c.get("lat") is None:
                continue
            dist = km(ep["false_at"][0], ep["false_at"][1], c["lat"], c["lon"])
            if dist <= max(MATCH_KM, c.get("r90_km") or 0) and (best is None or (abs(dd), dist) < (abs(best[0]), best[1])):
                best = (dd, dist, d, c)
    if not best:
        return None
    dd, dist, d, c = best
    lead = None
    if dd == 0 and c.get("first"):
        lead = round((ts(c["first"]) - ts(ep["first"])).total_seconds() / 60)
    return {"day": d, "km": round(dist, 2), "lat": c["lat"], "lon": c["lon"], "aircraft": c.get("aircraft"),
            "r90_km": c.get("r90_km"), "first": c.get("first"), "minutes_before_first_aircraft": lead}


# ---------------------------------------------------------------- reading (cached; read once)
def get(url, timeout=180, sleep=time.sleep):
    for i in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "gzip"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                b = r.read()
            return gzip.decompress(b) if b[:2] == b"\x1f\x8b" else b
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code != 429 or i == 3:
                raise
            sleep(60 * (i + 1))


def cached(cache, name, url, pause=PAUSE_S):
    p = os.path.join(cache, name)
    if not os.path.exists(p):
        b = get(url)
        open(p, "wb").write(b if b is not None else b"null")
        time.sleep(pause)
    return json.load(open(p, "rb"))


def window(cache, start, end):
    """World summaries, one per 3 days, ending at end 24:00 -> {callsign: frames} (coarse; used to choose balloons)."""
    out = {}
    t = datetime(end.year, end.month, end.day, tzinfo=timezone.utc) + timedelta(days=1)
    t0 = datetime(start.year, start.month, start.day, tzinfo=timezone.utc)
    while t > t0:
        iso = t.strftime("%Y-%m-%dT%H:%M:%SZ")
        d = cached(cache, f"world-{iso[:13]}.json", f"{API}?" + urllib.parse.urlencode({"duration": "3d", "datetime": iso})) or {}
        for pc, tv in d.items():
            out.setdefault(pc, {}).update(tv)
        t -= timedelta(days=3)
    return out


def track(cache, pc, end_iso, idx):
    q = urllib.parse.urlencode({"duration": "3d", "payload_callsign": pc, "datetime": end_iso})
    d = cached(cache, f"track-{idx}-{end_iso[:13]}.json", f"{API}?{q}") or {}
    out = {}
    for tv in d.values():        # the API wraps the records: {payload_callsign: {time: record}}
        if isinstance(tv, dict):
            out.update(tv)
    return out


def clusters(cache, day):
    name = f"{day}.spoof-targets.json"
    p = os.path.join(cache, name)
    if not os.path.exists(p):
        b = get(f"{NF_RELEASES}/pnt-data-{day[:7]}/{name}")
        open(p, "wb").write(b if b is not None else b"null")
    return (json.load(open(p, "rb")) or {}).get("clusters") or []


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True)
    ap.add_argument("--cache", default=os.path.join(ROOT, "data", "pico_cache"))
    ap.add_argument("--out", default=os.path.join(ROOT, "data", "pico", "pico-check.json"))
    ap.add_argument("--areas", default="", help="comma-separated area ids to read tracks for (default: all)")
    a = ap.parse_args(argv)
    start, end = date.fromisoformat(a.start), date.fromisoformat(a.end)
    os.makedirs(a.cache, exist_ok=True)
    boxes = areas()
    want = set(a.areas.split(",")) if a.areas else set(boxes)
    world = window(a.cache, start, end)
    # balloons at float inside each area (coverage), and the ones to read in full
    cover, chosen = {b: {"balloons": set(), "days": set()} for b in boxes}, {}
    for pc, tv in world.items():
        for f in frames(tv):
            if f[3] < FLOAT_M or not (a.start <= f[0][:10] <= a.end):
                continue
            for b, box in boxes.items():
                if in_box(f[1], f[2], box):
                    cover[b]["balloons"].add(pc)
                    cover[b]["days"].add(f[0][:10])
                    if b in want:
                        chosen.setdefault(pc, set()).add(f[0][:10])
    print(f"{len(world)} balloons in the window; {len(chosen)} crossed the areas read", flush=True)
    ids = {pc: i + 1 for i, pc in enumerate(sorted(chosen))}     # numbered per run; callsigns are never written
    found = []
    for pc, days in sorted(chosen.items()):
        fr = {}
        # one 3-day track query per 3-day block the balloon was in an area, and the block before it (a cold start's
        # float frame before can be the evening before)
        blocks = {(date.fromisoformat(d) - start).days // 3 for d in days}
        blocks |= {k - 1 for k in blocks if k > 0}
        for e in sorted(start + timedelta(days=3 * (k + 1)) for k in blocks):
            for f in frames(track(a.cache, pc, e.isoformat() + "T00:00:00Z", ids[pc])):
                fr[f[0]] = f
        fr = [fr[t] for t in sorted(fr)]
        for ep in episodes(fr):
            if not (a.start <= ep["first"][:10] <= a.end):
                continue
            ep["balloon"] = ids[pc]
            ep["areas"] = sorted(b for b, box in boxes.items() if in_box(*ep["false_at"], box)
                                 or in_box(*ep["next_float"]["at"], box))
            found.append(ep)
    days = sorted({ep["first"][:10] for ep in found})
    cl = {}
    for d in days:
        for dd in (-1, 0, 1):
            k = (date.fromisoformat(d) + timedelta(days=dd)).isoformat()
            if k not in cl:
                cl[k] = clusters(a.cache, k)
    for ep in found:
        ep["adsb"] = match(ep, cl)
    doc = {"version": VERSION, "window": [a.start, a.end], "made": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "credit": CREDIT, "licence": "CC BY-SA 2.0 (derived from SondeHub Amateur telemetry)",
           "method": "tools/pico_check.py; docs/validation/pico.md",
           "coverage": {b: {"balloons_at_float": len(v["balloons"]), "days": len(v["days"]),
                            "read_in_full": sum(1 for pc in chosen if pc in v["balloons"])} for b, v in cover.items()},
           "balloons_read": len(chosen), "episodes": sorted(found, key=lambda e: e["first"])}
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    open(a.out, "w", encoding="utf-8", newline="\n").write(json.dumps(doc, indent=1) + "\n")
    rep = sum(1 for e in found if e["kind"] == "repeated")
    print(f"wrote {a.out}: {len(found)} episodes ({rep} repeated), "
          f"{sum(1 for e in found if e['adsb'])} on an ADS-B spoofing cluster")


if __name__ == "__main__":
    main()
