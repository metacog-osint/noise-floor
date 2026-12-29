#!/usr/bin/env python3
"""sonde_daily.py: radiosonde (weather balloon) flights from SondeHub -> GNSS jamming and spoofing flags for one UTC day.

A radiosonde climbs from the surface to about 30 km at a fixed site, usually at 00Z and 12Z, and reports its own GNSS
fix with its temperature and, on some types, pressure. So it carries its own check on where it really is.
Plan: docs/radiosonde-plan.md. Method and validation: docs/validation/radiosonde.md.

For each day (default: yesterday, UTC):
  1. Read. For each launch site in registry/sonde_sites.json, SondeHub's flight summaries (three frames a flight:
     launch, highest, last; about 2 KB) for the flights whose nominal sounding falls on the day. A flight's nominal
     sounding is its launch time plus 75 minutes, rounded down to 00, 06, 12 or 18Z, so the 23:15Z launch belongs to
     the next day's 00Z.
  2. Flag. A flight gets its full track only when its summary shows one of:
       low_sats   RS41 with 5 or fewer satellites at the highest frame (other types count satellites on other scales)
       pressure   GPS altitude more than 3 km, and more than a fifth, from the altitude its own pressure gives (ISA)
       cold_low   -40 C or colder at a GPS altitude under 3 km
       warm_high  0 C or warmer at a GPS altitude over 9 km
       jump       an implied horizontal speed over 150 m/s, over 10 s or more and 5 km or more
       short      highest frame under 12 km
     The full track (SondeHub's archive: one record per frame per receiver) is cut to one record per frame, and every
     receiver field is dropped there: receiver data is never kept or published.
  3. Track tests (one record per frame):
       fix loss   a gap of 30 s or more in an RS41's frames during the climb, entered with 5 or fewer satellites.
                  SondeHub drops frames with fewer than 4 satellites, so a lost fix shows as a gap. Its onset altitude
                  is the pressure altitude of the last frame before the gap where pressure is known, else GPS.
       spoofing   frames failing pressure, cold_low, warm_high or jump, or frozen: the same position and GPS
                  altitude (within 5 m) for 60 s or more above 1 km while the sonde is still in flight. Runs of such
                  frames (gaps under 120 s, 30 frames or more) are episodes. An episode whose false positions stay within
                  5 km of the last trusted fix, with only the height wrong, is held: a spoofer's takeover looks like
                  that at first, but so does a jammed receiver holding its last fix, so it counts as GNSS denial. The
                  rest are spoofed. A spoof point is where a spoofed episode's false positions sat still: a run of 30
                  or more flagged frames within 2 km, at their median position.
  4. Match. Each spoof point is compared with Noisefloor's same-day ADS-B spoofing clusters
     (<day>.spoof-targets.json, release pnt-data-YYYY-MM, and the day before and after): matched when within 1 km of
     a cluster centre or within the cluster's own r90, whichever is larger; of the clusters that match, the one
     nearest in time; with the minutes between the sonde's first false position and the cluster's first episode.
  5. Write data/sonde/<day>.sonde.json. With --upload it goes to the release sonde-data (CC BY-SA 2.0, as SondeHub's
     data: never mixed into the ODbL aircraft files).

Same day. From 13:30 UTC a run with no days given also makes today's file, partial: the flights launched so far that
have landed (a flight heard in the last 20 minutes is still up and is left out, counted as in_flight), so a 1500Z
cutoff gets the day's 00Z, 06Z and 12Z flights. It says "partial": true and "through" (the time it was made). The next
morning's run for that day finds the partial file and makes the whole day in its place; a later same-day start finds
a partial file made after 13:30 and stops. Today's ADS-B clusters are not out yet, so a partial day is matched with
the day before's only.

Classes per flight: spoofed (any spoofed episode), jammed (fix loss or a held episode, and no spoofing), clean, or
unusable (fewer than 300 frames with a fix). A flight's jammed and spoofed fields say which it showed, so a flight can be both. Summary-only flights are clean when no summary test fired.

  python tools/sonde_daily.py [DAY | START:END ...] [--sites PATH] [--out DIR] [--cache DIR] [--targets DIR]
                              [--no-tracks] [--upload] [--force]
"""
import argparse
import gzip
import json
import math
import os
import statistics
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = "metacog-osint/noise-floor"
API = "https://api.v2.sondehub.org"
NF_RELEASES = f"https://github.com/{REPO}/releases/download"
UA = "noisefloor/1.0 (+https://github.com/metacog-osint/noise-floor)"
VERSION = "sonde-1"
SAME_DAY_FROM = (13, 30)  # UTC: from here a run with no days given also makes today's file (the 12Z flights have landed)
LANDED_MIN = 20           # a flight heard this recently is still up: left out of a partial day
RETRY_WAIT_S = 600        # sites refused (HTTP 429) are read once more after this wait, at the end of the run
TAG = "sonde-data"
TITLE = "Radiosonde GNSS checks"
NOTES = ("Noisefloor's radiosonde day files, one per UTC day: <day>.sonde.json, each flight from the launch sites in "
         "registry/sonde_sites.json classed clean, jammed (GNSS fix lost during the climb) or spoofed (positions its own "
         "pressure, temperature or speed rule out), with spoof points matched to Noisefloor's ADS-B spoofing clusters. "
         "Made by tools/sonde_daily.py; method and validation in docs/validation/radiosonde.md. Radiosonde data: "
         "SondeHub (sondehub.org) and its receiver operators, CC BY-SA 2.0. These files are CC BY-SA 2.0. Receiver data "
         "is never published.")
LICENCE = "CC BY-SA 2.0; derived from SondeHub radiosonde telemetry"
CREDIT = "Radiosonde data: SondeHub (sondehub.org) and its receiver operators, CC BY-SA 2.0"

# Thresholds (docs/validation/radiosonde.md)
LOW_SATS = 5             # RS41 satellites at or below which the fix is failing
PRESSURE_KM, PRESSURE_FRAC = 3.0, 0.2   # GPS vs pressure altitude: over 3 km and over a fifth of the pressure altitude
                                        # (ISA drifts by several km above 30 km in a cold winter stratosphere)
COLD_C, COLD_BELOW_M = -40.0, 3000
WARM_C, WARM_ABOVE_M = 0.0, 9000
JUMP_MS = 150.0          # horizontal; jet streams stay under about 100 m/s
JUMP_MIN_S, JUMP_MIN_KM = 10, 5.0   # measured over 10 s or more and 5 km or more: frame times jitter below a second
SHORT_M = 12000
GAP_S = 30               # fix-loss gap
BURST_GAP_S = 300        # a gap that starts within 120 s of the burst counts only if this long (frames drop at burst)
ONSET_MIN_M = 1000       # a gap entered below this is the launch, not interference
HELD_KM = 5.0            # false positions within this of where wind could have taken the sonde: held, not displaced
DRIFT_MS = 60.0          # wind drift allowed since the last trusted fix (a strong jet stream)
FROZEN_S, FROZEN_M, FROZEN_ABOVE_M = 60, 5.0, 1000
EPISODE_GAP_S, EPISODE_MIN = 120, 30
POINT_KM, POINT_MIN = 2.0, 30
MATCH_KM = 1.0           # or the cluster's own r90, if larger
MIN_FRAMES = 300
RS41 = ("RS41",)
# Receiver and software fields: dropped as soon as a track is read
DROP = {"uploader_callsign", "uploader_position", "uploader_alt", "uploader_antenna", "user-agent", "software_name",
        "software_version", "time_received", "rssi", "snr", "launch_site_range_estimate", "position", "frequency",
        "tx_frequency", "ref_position", "ref_datetime"}

# ISA layers: base altitude m, base temperature K, lapse K/m, base pressure hPa
ISA = [(0, 288.15, -0.0065, 1013.25), (11000, 216.65, 0.0, 226.321), (20000, 216.65, 0.001, 54.7489),
       (32000, 228.65, 0.0028, 8.68019), (47000, 270.65, 0.0, 1.10906)]
G, R = 9.80665, 287.053


def pressure_alt(p):
    """ISA altitude (m) for a pressure in hPa; None for missing or impossible values."""
    if p is None or not (3 <= p <= 1100):          # under 3 hPa (about 40 km) sonde pressure is too noisy to use
        return None
    for h0, t0, lapse, p0 in reversed(ISA):
        if p <= p0 or h0 == 0:
            if lapse == 0:
                return h0 + (R * t0 / G) * math.log(p0 / p)
            return h0 + (t0 / lapse) * ((p / p0) ** (-R * lapse / G) - 1)
    return None


def km(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 12742.0 * math.asin(min(1.0, math.sqrt(a)))


def ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def nominal(launch_iso):
    """(day, hour) of the nominal sounding for a launch time."""
    t = datetime.fromisoformat(launch_iso.replace("Z", "+00:00")) + timedelta(minutes=75)
    return t.date().isoformat(), (t.hour // 6) * 6


def is_rs41(f):
    return str(f.get("type") or "").upper().startswith(RS41)


def physics(f):
    """Physical tests on one frame -> list of kinds."""
    out = []
    alt, p, t = f.get("alt"), f.get("pressure"), f.get("temp")
    if alt is None:
        return out
    pa = pressure_alt(p)
    if pa is not None and abs(alt - pa) > max(PRESSURE_KM * 1000, PRESSURE_FRAC * pa):
        out.append("pressure")
    if t is not None and t <= COLD_C and alt < COLD_BELOW_M:
        out.append("cold_low")
    if t is not None and t >= WARM_C and alt > WARM_ABOVE_M:
        out.append("warm_high")
    return out


def speed(a, b):
    """Horizontal speed (m/s) from a to b, or None if they are under JUMP_MIN_S or JUMP_MIN_KM apart."""
    dt = ts(b["datetime"]) - ts(a["datetime"])
    d = km(a["lat"], a["lon"], b["lat"], b["lon"])
    if dt < JUMP_MIN_S or d < JUMP_MIN_KM:
        return None
    return d * 1000 / dt


# ---------------------------------------------------------------- reading
def get(url, tries=5, timeout=180, sleep=time.sleep):
    """GET url (following redirects) -> parsed JSON; gzip bodies are unpacked. Rate limits (HTTP 429) wait for
    Retry-After, else 30 s more each try."""
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "gzip"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                body = r.read()
            if body[:2] == b"\x1f\x8b":
                body = gzip.decompress(body)
            return json.loads(body) if body.strip() else None
        except urllib.error.HTTPError as e:
            last = e
            if e.code == 404 or i == tries - 1:
                break
            ra = e.headers.get("Retry-After") if e.headers else None
            sleep(float(ra) if ra and ra.isdigit() else 30 * (i + 1) if e.code == 429 else 5 * (i + 1))
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
            last = e
            if i < tries - 1:
                sleep(5 * (i + 1))
    raise RuntimeError(f"{url}: {last}")


def summaries(site, day, fetch=get):
    """{serial: summary record} for flights from a site whose nominal sounding is on day."""
    d0 = datetime.fromisoformat(day).replace(tzinfo=timezone.utc)
    q = urllib.parse.urlencode({"launchsite": site, "from": (d0 - timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                                "to": (d0 + timedelta(hours=27)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                                "predictions_only": "false"})
    doc = fetch(f"{API}/sondes/summary?{q}") or {}
    out = {}
    for serial, v in (doc.get("radiosondes") or {}).items():
        s = [f for f in v.get("summary") or [] if f.get("datetime") and f.get("lat") is not None]
        if s and nominal(s[0]["datetime"])[0] == day:
            out[serial] = {"summary": s, "launchsite": str(v.get("launchsite") or site)}
    return out


def reduce_track(records):
    """Archive records (one per frame per receiver) -> one record per frame, receiver fields dropped, in frame order."""
    by = {}
    for r in records or []:
        k = r.get("frame")
        if k is None or r.get("lat") is None or r.get("alt") is None or not r.get("datetime"):
            continue
        old = by.get(k)
        if old is None:
            by[k] = {x: y for x, y in r.items() if x not in DROP}
        else:                                   # another receiver's copy: keep what the first copy lacks
            for x, y in r.items():
                if x not in DROP and old.get(x) is None and y is not None:
                    old[x] = y
    return [by[k] for k in sorted(by)]


def track(serial, cache=None, fetch=get):
    path = os.path.join(cache, f"{serial}.json.gz") if cache else None
    if path and os.path.exists(path):
        with gzip.open(path, "rt", encoding="utf-8") as f:
            return json.load(f)
    frames = reduce_track(fetch(f"{API}/sonde/{urllib.parse.quote(serial)}", timeout=600))
    if path:
        os.makedirs(cache, exist_ok=True)
        with gzip.open(path, "wt", encoding="utf-8") as f:
            json.dump(frames, f, separators=(",", ":"))
    return frames


def adsb_clusters(day, targets_dir=None, fetch=get):
    """Noisefloor ADS-B spoofing clusters for day-1, day and day+1 -> list of dicts with day."""
    out, problems = [], []
    d = date.fromisoformat(day)
    for dd in (d - timedelta(1), d, d + timedelta(1)):
        name = f"{dd.isoformat()}.spoof-targets.json"
        try:
            if targets_dir and os.path.exists(os.path.join(targets_dir, name)):
                with open(os.path.join(targets_dir, name), encoding="utf-8") as f:
                    doc = json.load(f)
            else:
                doc = fetch(f"{NF_RELEASES}/pnt-data-{dd:%Y-%m}/{name}", tries=1, timeout=60)
        except Exception as e:                      # the next day is often not out yet
            if dd <= d:
                problems.append(f"ADS-B spoofing clusters {name}: {str(e)[:120]}")
            continue
        for c in (doc or {}).get("clusters") or []:
            if c.get("lat") is not None:
                out.append({"day": dd.isoformat(), "lat": c["lat"], "lon": c["lon"], "first": c.get("first"),
                            "last": c.get("last"), "episodes": c.get("episodes"), "aircraft": c.get("aircraft"),
                            "r90_km": c.get("r90_km")})
    return out, problems


# ---------------------------------------------------------------- tests
def summary_flags(s):
    flags = []
    top = max(s, key=lambda f: f.get("alt") or -1e9)
    if is_rs41(top) and top.get("sats") is not None and top["sats"] <= LOW_SATS:
        flags.append("low_sats")
    for f in s:
        flags += physics(f)
    for a, b in zip(s, s[1:]):
        v = speed(a, b)
        if v is not None and v > JUMP_MS:
            flags.append("jump")
    if (top.get("alt") or 0) < SHORT_M:
        flags.append("short")
    return sorted(set(flags))


def climb_end(frames):
    """Index of the burst: the highest frame by pressure altitude where 10 or more frames carry pressure (GPS can be
    the thing that is wrong), else by GPS altitude."""
    pa = [pressure_alt(f.get("pressure")) for f in frames]
    if sum(x is not None for x in pa) >= 10:
        return max(range(len(frames)), key=lambda i: pa[i] if pa[i] is not None else -1e9)
    return max(range(len(frames)), key=lambda i: frames[i]["alt"])


def fix_losses(frames):
    if not frames or not is_rs41(frames[0]):
        return []
    end = climb_end(frames)
    out = []
    for i in range(1, min(end + 2, len(frames))):   # a gap that starts at the highest frame counts
        a, b = frames[i - 1], frames[i]
        dt = ts(b["datetime"]) - ts(a["datetime"])
        if dt >= GAP_S and a.get("sats") is not None and a["sats"] <= LOW_SATS:
            pa = pressure_alt(a.get("pressure"))
            onset = pa if pa is not None else a["alt"]
            near_burst = ts(frames[end]["datetime"]) - ts(a["datetime"]) <= 120
            if onset < ONSET_MIN_M or (near_burst and dt < BURST_GAP_S):
                continue
            out.append({"start": a["datetime"][:19] + "Z", "seconds": round(dt),
                        "onset_alt_m": round(onset),
                        "onset_from": "pressure" if pa is not None else "gps",
                        "at": [round(a["lat"], 4), round(a["lon"], 4)], "sats_before": a["sats"]})
    return out


def frame_kinds(frames):
    """Per frame, the spoofing kinds it fails."""
    kinds = [physics(f) for f in frames]
    j = 0
    for i in range(1, len(frames)):              # against the newest frame at least JUMP_MIN_S earlier
        while j + 1 < i and ts(frames[i]["datetime"]) - ts(frames[j + 1]["datetime"]) >= JUMP_MIN_S:
            j += 1
        v = speed(frames[j], frames[i])
        if v is not None and v > JUMP_MS:
            kinds[i].append("jump")
    # frozen: same position and GPS altitude for FROZEN_S or more, above FROZEN_ABOVE_M
    i = 0
    while i < len(frames):
        j = i
        while (j + 1 < len(frames) and km(frames[i]["lat"], frames[i]["lon"], frames[j + 1]["lat"],
                                          frames[j + 1]["lon"]) * 1000 <= FROZEN_M
               and abs(frames[j + 1]["alt"] - frames[i]["alt"]) <= FROZEN_M):
            j += 1
        if (j > i and frames[i]["alt"] > FROZEN_ABOVE_M
                and ts(frames[j]["datetime"]) - ts(frames[i]["datetime"]) >= FROZEN_S):
            for k in range(i, j + 1):
                kinds[k].append("frozen")
        i = j + 1
    return kinds


def runs(idx, frames, gap_s):
    """Split flagged frame indices into runs with gaps under gap_s."""
    out, cur = [], []
    for i in idx:
        if cur and ts(frames[i]["datetime"]) - ts(frames[cur[-1]]["datetime"]) >= gap_s:
            out.append(cur)
            cur = []
        cur.append(i)
    if cur:
        out.append(cur)
    return out


def spoof_points(run, frames):
    """Stationary stretches of false positions within a run -> [(lat, lon, first index, n)]."""
    pts, cur = [], []
    for i in run:
        if cur and km(frames[cur[0]]["lat"], frames[cur[0]]["lon"], frames[i]["lat"], frames[i]["lon"]) > POINT_KM:
            if len(cur) >= POINT_MIN:
                pts.append(cur)
            cur = []
        cur.append(i)
    if len(cur) >= POINT_MIN:
        pts.append(cur)
    return [(statistics.median(frames[i]["lat"] for i in p), statistics.median(frames[i]["lon"] for i in p), p)
            for p in pts]


def rng(vals, nd=0):
    v = [x for x in vals if x is not None]
    return [round(min(v), nd), round(max(v), nd)] if v else None


def episodes(frames):
    kinds = frame_kinds(frames)
    flagged = [i for i, k in enumerate(kinds) if k]
    out = []
    eps = [r for r in runs(flagged, frames, EPISODE_GAP_S) if len(r) >= EPISODE_MIN]
    # the last trusted fix: the newest unflagged frame before the flight's first episode. Unflagged frames between
    # episodes can be false positions no rule caught, so later episodes are measured from here too.
    before = next((frames[i] for i in range(eps[0][0] - 1, -1, -1) if not kinds[i]), None) if eps else None
    allow = (lambda i: HELD_KM + DRIFT_MS * max(0.0, ts(frames[i]["datetime"]) - ts(before["datetime"])) / 1000)
    temp = {"cold_low", "warm_high"}
    for run in eps:
        flat, flon = statistics.median(frames[i]["lat"] for i in run), statistics.median(frames[i]["lon"] for i in run)
        disp = km(before["lat"], before["lon"], flat, flon) if before else None
        pts = spoof_points(run, frames)
        kc = {}
        for i in run:
            for k in set(kinds[i]):
                kc[k] = kc.get(k, 0) + 1
        out.append({
            "first": frames[run[0]]["datetime"][:19] + "Z", "last": frames[run[-1]]["datetime"][:19] + "Z",
            "frames": len(run), "kinds": dict(sorted(kc.items())),
            "gps_alt_m": rng(frames[i]["alt"] for i in run),
            "pressure_alt_m": rng(pressure_alt(frames[i].get("pressure")) for i in run),
            "temp_c": rng((frames[i].get("temp") for i in run), 1),
            "before": [round(before["lat"], 4), round(before["lon"], 4)] if before else None,
            "false_at": [round(flat, 4), round(flon, 4)],
            "displacement_km": round(disp, 1) if disp is not None else None,
            "points": [{"lat": round(la, 4), "lon": round(lo, 4), "first": frames[ix[0]]["datetime"][:19] + "Z",
                        "frames": len(ix), "gps_alt_m": round(frames[ix[0]]["alt"])} for la, lo, ix in pts],
        })
        e = out[-1]
        # held: the false positions stay near the last trusted fix and only the height is wrong. A spoofer taking the
        # receiver over looks like this at first, but so does a receiver holding its last fix while jammed, so a held
        # episode counts as GNSS denial, not spoofing. Displaced, or a temperature that rules out the GPS height: spoofed.
        # A point whose own frames show a temperature that rules out its GPS height is never held.
        for p, (_, _, ix) in zip(e["points"], pts):
            p["held"] = (bool(before) and not any(temp & set(kinds[i]) for i in ix)
                         and km(before["lat"], before["lon"], p["lat"], p["lon"]) <= allow(ix[0]))
        e["type"] = ("spoofed" if (disp is None or disp > allow(run[len(run) // 2]) or temp & set(kc)
                                   or any(not p["held"] for p in e["points"])) else "held")
        # an episode can hold a frozen stretch and a displaced one; its median then sits on the frozen part, so the
        # displacement reported is the farthest point not held (the median only when there is no such point).
        far = [km(before["lat"], before["lon"], p["lat"], p["lon"]) for p in e["points"] if not p["held"]] if before else []
        if far:
            e["displacement_km"] = round(max(far), 1)
    return out


def gap_min(t, c):
    """Minutes from t to the cluster's [first, last] span (0 inside it); large when the cluster has no times."""
    if not c.get("first"):
        return 1e9
    a, b = ts(c["first"]), ts(c.get("last") or c["first"])
    return 0 if a <= t <= b else min(abs(t - a), abs(t - b)) / 60


def match(point, clusters):
    """The cluster within MATCH_KM nearest in time to the point (the same place can hold a cluster on several days),
    else the nearest cluster."""
    if not clusters:
        return None
    t = ts(point["first"])
    near = [(gap_min(t, c), km(point["lat"], point["lon"], c["lat"], c["lon"]), c) for c in clusters]
    within = [x for x in near if x[1] <= max(MATCH_KM, x[2].get("r90_km") or 0)]
    _, d, c = min(within, key=lambda x: (x[0], x[1])) if within else min(near, key=lambda x: x[1])
    m = {"dist_km": round(d, 2), "matched": d <= max(MATCH_KM, c.get("r90_km") or 0), "cluster": [c["lat"], c["lon"]],
         "cluster_r90_km": c.get("r90_km"), "cluster_day": c["day"],
         "cluster_first": c.get("first"), "cluster_episodes": c.get("episodes"), "cluster_aircraft": c.get("aircraft")}
    if c.get("first"):
        m["lead_min"] = round((ts(c["first"]) - t) / 60)     # positive: the balloon was there first
    return m


def flight_record(serial, rec, site, frames=None, clusters=()):
    s = rec["summary"]
    top = max(s, key=lambda f: f.get("alt") or -1e9)
    flags = summary_flags(s)
    out = {"serial": serial, "type": s[0].get("type"), "subtype": s[0].get("subtype"), "site": site["id"],
           "site_name": site["name"], "country": site.get("country"), "area": site["area"], "role": site["role"],
           "launch": s[0]["datetime"][:19] + "Z", "sounding": "%s %02dZ" % nominal(s[0]["datetime"]),
           "launch_at": [round(s[0]["lat"], 4), round(s[0]["lon"], 4)], "max_alt_m": round(top.get("alt") or 0),
           "top_sats": top.get("sats"), "summary_flags": flags, "track": frames is not None}
    if frames is None:
        out["class"] = "clean" if not flags else "flagged"   # flagged: the track could not be read
        return out
    ok = [f for f in frames if f.get("sats") is None or f["sats"] >= 4]
    out["frames"] = len(frames)
    if len(ok) < MIN_FRAMES:
        out["class"] = "unusable"
        return out
    out["fix_loss"] = fix_losses(frames)
    out["spoofing"] = episodes(frames)
    for e in out["spoofing"]:
        if e["type"] != "spoofed":
            continue
        for p in e["points"]:
            if not p["held"]:
                p["adsb"] = match(p, clusters)
        if not e["points"]:                                # false positions that kept moving: match their median
            e["adsb"] = match({"lat": e["false_at"][0], "lon": e["false_at"][1], "first": e["first"]}, clusters)
    out["spoofed"] = any(e["type"] == "spoofed" for e in out["spoofing"])
    out["jammed"] = bool(out["fix_loss"]) or any(e["type"] == "held" for e in out["spoofing"])
    out["class"] = "spoofed" if out["spoofed"] else "jammed" if out["jammed"] else "clean"
    return out


# ---------------------------------------------------------------- the day
def load_sites(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)["sites"]


def run_day(day, sites, a, fetch=get, log=print, now=None):
    now = now or datetime.now(timezone.utc)
    partial = day == now.date().isoformat()          # today: the flights launched so far that have landed
    up_after = (now - timedelta(minutes=LANDED_MIN)).strftime("%Y-%m-%dT%H:%M:%S")
    in_flight = 0
    problems = []
    clusters, p = adsb_clusters(day, a.targets, fetch)
    problems += p
    flights, per_site, failed = [], [], []

    def read_site(site):
        nonlocal in_flight
        recs = summaries(site["id"], day, fetch)
        n = 0
        for serial, rec in sorted(recs.items(), key=lambda x: x[1]["summary"][0]["datetime"]):
            if partial and rec["summary"][-1]["datetime"][:19] > up_after:
                in_flight += 1
                continue
            frames = None
            if summary_flags(rec["summary"]) and not a.no_tracks:
                try:
                    frames = track(serial, a.cache, fetch)
                except Exception as e:
                    problems.append(f"track {serial}: {str(e)[:160]}")
            flights.append(flight_record(serial, rec, site, frames, clusters))
            n += 1
        return {"id": site["id"], "name": site["name"], "area": site["area"], "role": site["role"], "flights": n}

    for site in sites:
        try:
            per_site.append(read_site(site))
        except Exception as e:
            failed.append((len(per_site), site, str(e)[:160]))
            per_site.append({"id": site["id"], "name": site["name"], "area": site["area"], "role": site["role"],
                             "flights": None})
        time.sleep(a.pause)
    if failed:      # SondeHub's rate limit blocks for about 10 minutes: wait it out and try each failed site once more
        time.sleep(getattr(a, "retry_wait", RETRY_WAIT_S))
    for i, site, err in failed:
        try:
            per_site[i] = read_site(site)
        except Exception as e:
            problems.append(f"site {site['id']} {site['name']}: {err}; again after a wait: {str(e)[:160]}")
        time.sleep(a.pause)
    counts = {}
    for f in flights:
        counts[f["class"]] = counts.get(f["class"], 0) + 1
    pts = [p for f in flights for e in f.get("spoofing", []) if e["type"] == "spoofed" for p in e["points"] if not p["held"]]
    doc = {"day": day, "version": VERSION, "licence": LICENCE, "credit": CREDIT,
           "method": "tools/sonde_daily.py; docs/validation/radiosonde.md",
           "made": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "counts": {"flights": len(flights), **counts, "with_fix_loss": sum(1 for f in flights if f.get("jammed")),
                      "with_spoofing": sum(1 for f in flights if f.get("spoofed")),
                      "spoof_points": len(pts),
                      "spoof_points_matched": sum(1 for p in pts if (p.get("adsb") or {}).get("matched")),
                      "adsb_clusters_read": len(clusters), "in_flight": in_flight},
           "partial": partial, "through": now.strftime("%Y-%m-%dT%H:%M:%SZ") if partial else None,
           "sites": per_site, "flights": flights, "problems": problems}
    log(f"{day}{' (partial, to ' + doc['through'][11:16] + 'Z)' if partial else ''}: {len(flights)} flights {counts}; spoof points {len(pts)}, "
        f"{doc['counts']['spoof_points_matched']} within {MATCH_KM:g} km of ADS-B clusters; "
        f"{len(problems)} problem(s)")
    return doc


def days_from(args, today, now=None):
    """Days named (YYYY-MM-DD or START:END); none named: yesterday, and today too from SAME_DAY_FROM (UTC)."""
    if not args:
        out = [(today - timedelta(1)).isoformat()]
        if now is not None and (now.hour, now.minute) >= SAME_DAY_FROM:
            out.append(today.isoformat())
        return out
    out = []
    for x in args:
        if ":" in x:
            s, e = (date.fromisoformat(y) for y in x.split(":"))
            out += [(s + timedelta(i)).isoformat() for i in range((e - s).days + 1)]
        else:
            out.append(date.fromisoformat(x).isoformat())
    return out


def gh(*args, check=True):
    r = subprocess.run(["gh", *args], capture_output=True, text=True)
    if check and r.returncode:
        raise RuntimeError(f"gh {' '.join(args[:2])}: {r.stderr.strip()[:300]}")
    return r


def published(name):
    """The day file as published (dict), or None when it is not in the release or cannot be read."""
    try:
        req = urllib.request.Request(f"{NF_RELEASES}/{TAG}/{name}", headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())
    except Exception:
        return None


def done(pub, day, today):
    """Whether a published day file needs no new run: a whole day, or today's partial file made after SAME_DAY_FROM.
    A partial file for any earlier day is made again, whole."""
    if not pub:
        return False
    if not pub.get("partial"):
        return True
    t = pub.get("through") or ""
    return day == today.isoformat() and t[:10] == day and t[11:16] >= "%02d:%02d" % SAME_DAY_FROM


def upload(path):
    if gh("release", "view", TAG, "-R", REPO, "--json", "tagName", check=False).returncode:
        gh("release", "create", TAG, "-R", REPO, "--title", TITLE, "--notes", NOTES, "--latest=false")
    gh("release", "upload", TAG, "-R", REPO, "--clobber", path)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("days", nargs="*")
    ap.add_argument("--sites", default=os.path.join(ROOT, "registry", "sonde_sites.json"))
    ap.add_argument("--out", default=os.path.join(ROOT, "data", "sonde"))
    ap.add_argument("--cache", default=os.path.join(ROOT, "data", "sonde_cache"),
                    help="reduced tracks (one record per frame, no receiver fields); empty string: none")
    ap.add_argument("--targets", default=None, help="folder with <day>.spoof-targets.json (default: the releases)")
    ap.add_argument("--no-tracks", action="store_true", help="summaries only")
    ap.add_argument("--upload", action="store_true", help=f"upload to the release {TAG}")
    ap.add_argument("--force", action="store_true", help="remake days already in the release (with --upload)")
    ap.add_argument("--pause", type=float, default=2.0, help="seconds between sites (SondeHub rate limits)")
    a = ap.parse_args(argv)
    a.cache = a.cache or None
    sites = load_sites(a.sites)
    os.makedirs(a.out, exist_ok=True)
    failed = []
    now = datetime.now(timezone.utc)
    for day in days_from(a.days, now.date(), now):
        name = f"{day}.sonde.json"
        if a.upload and not a.force and done(published(name), day, now.date()):
            print(f"{day}: {name} is already in {TAG}; nothing to do")
            continue
        try:
            doc = run_day(day, sites, a, now=now)
            path = os.path.join(a.out, name)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(doc, f, separators=(",", ":"))
            if a.upload:
                upload(path)
                print(f"{day}: uploaded {name} to {TAG}")
        except Exception as e:                          # one bad day must not stop the others
            print(f"{day}: FAILED {e}")
            failed.append(day)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
