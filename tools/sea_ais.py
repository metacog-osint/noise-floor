#!/usr/bin/env python3
"""sea_ais.py: GNSS interference at sea from AIS, with no vessel identities (the Sea page's detector).

AIS positions come from each ship's own GNSS receiver. When that receiver is spoofed, the ship reports positions it
could not have reached, speeds it cannot make, or places far inland. This module reads short captures from several
open AIS feeds, runs tools/ais_detect.py's spoofing tests on each feed's positions, and returns interference
instances: where the ship was (its last trusted position) and where its receiver put it, with times, the feeds that
heard it and counts. MMSIs are used only inside one run to group positions by ship and to count a ship heard by two
feeds once; they never leave this module. Vessel identities belong to Wake (wake.theintelligence.company).

Feeds (registry/sources.csv) and their capture files (written by tools/sea_capture.py):
  digitraffic   <cap>/digitraffic/<day>/locations*.parquet, metadata*.parquet   collectors/digitraffic_ais.py
  aisstream     <cap>/aisstream/<day>/locations*.parquet, metadata*.parquet     collectors/aisstream_ais.py
  barentswatch  <cap>/barentswatch/<day>/stream_*.jsonl.gz                       collectors/barentswatch_ais.py
  kystverket    <cap>/kystverket/positions.jsonl.gz                              collectors/kystverket_ais.py
  openwaters    <cap>/openwaters/positions.jsonl.gz                              collectors/openwaters_ais.py
The last two hold one compact row per position report: [mmsi, epoch s, lat, lon, sog, cog, heading, type or null].

Rules (RULES_VERSION), all from ais_detect (validated on Finnish AIS, docs/validation/ais-baltic.md):
  - impossible implied speed between a ship's positions (1.5 x its class's top speed, and at least 10 kn more);
  - reported speed over ground above that limit (AIS SOG comes from the GNSS receiver);
  - a position 20 km or more inland, counted only for a ship that also reported positions at sea in the capture
    or one already failing the speed tests (river and canal traffic is inland the whole time and fails neither);
  - a ship counts as an instance only when ais_detect.spoof_victims reads it as "GNSS interference likely": most of
    its flagged reports carry an impossible speed over ground, or a course detached from its heading. Two ships
    sharing one MMSI give two plausible tracks and are not counted.
Positions reported as "not available" (latitude 91, longitude 181) after a valid one are counted per ship as
"position lost", a sign of jamming or a receiver fault; they are kept apart from the spoofing instances.

sea-1.1 (docs/sea-method-plan.md, S2 and S1):
  - stale retransmissions (S2, Park et al. Alg. 2): a report repeating an earlier report of the same ship in the window
    (same latitude, longitude, SOG and COG) is dropped while its SOG is VSTALE_KN or more; slow repeats are kept and
    the ship counted as "frozen". Exact time-and-position duplicates are still removed by tidy;
  - coherence (S1): ships with flagged positions (instances and ships that failed the reading rule) are grouped when
    their receivers put them together: shown positions within COHERENT_KM in the window, at least COHERENT_MIN ships;
    or CLUSTER_MIN ships within CLUSTER_M in one CLUSTER_BIN_S bin with at least two of them flagged (ais_detect's
    d7_clusters values, done here in numpy because the Sea job does not install scipy or pyproj). Each instance gets
    `coherent` and a window-local `group` id; the window lists the groups with ship counts. Instances are counted as
    before. Shared-centre circling (ais_detect.d7_circles) is not used yet: it projects to the Finnish grid.
  - jamming-consistent outages (S3, Park et al. 3.3.2 and 3.4): an outage cue is a gap inside the window between two
    reports of one ship longer than max(GAP_MIN_S, GAP_X x the ship's median interval while underway), placed at the
    last valid position before it, or a 'not available' (91/181) report, placed at the nearest valid position. Cues
    from different ships in one feed join when they lie within OUTAGE_KM and overlap in time. A group is kept when it
    holds OUTAGE_MIN or more ships and OUTAGE_SHARE or more of the ships that feed heard within OUTAGE_KM of its
    centre, and when the feed kept delivering nearby: during every gap in the group at least ALIVE_MIN other ships
    within ALIVE_KM of its centre were heard (a 91/181 report is itself proof the feed was alive). The local check
    keeps out areas where a feed hears ships only now and then, such as satellite passes over remote water. A silence of over FEED_GAP_S with no report from any
    ship in the feed is a receiver-level gap: it is listed in the feed's `feed_gaps`, and a cue half or more inside
    such gaps never joins a group. The window lists the groups (`outages`, ids o1, o2, ...) with ship counts and no
    identities; per-feed `outage_ships` keeps the per-ship count. A gap is measured only between two reports
    inside the window, so a ship already silent when the window opens is not seen. A group is `silence_only` when no
    ship in it sent a 91/181 report: on both test days (docs/validation/sea-baseline.md) every group was, and such
    groups came from radio coverage (island shadowing near 59.4N 18.7E) and a receiver-network dropout, not from GNSS
    loss, so a silence-only group is not evidence of jamming on its own.
  - identity duplication (S4, Park et al. Alg. 1): each ship's reports in a feed are split into sub-tracks, a report
    joining the sub-track whose last report is nearest within SUB_M and SUB_S; sub-tracks of SUB_MIN_N reports and
    SUB_MIN_S seconds or more are kept. A ship with two kept sub-tracks overlapping in time is a duplication
    candidate. Candidates from two or more ships whose sub-tracks lie within DUP_KM and DUP_S of each other are kept
    as possible interference and passed to the coherence grade (test "shared duplication"); an isolated candidate is
    two transmitters on one identity, not an instance, and is counted per feed as `duplicated`. The plan's 20 reports
    and 300 s minimums are cut to fit a 10-minute window.
  - a lone speed report (3 Dec 2026 ground-truth check, docs/validation/sea-ground-truth-2026-12-03.md): a ship read
    as "GNSS interference likely" is an instance only with LONE_MIN or more flagged reports, a position jump or a
    deep-inland position. One report at an impossible reported speed (4 of 11 instances on 3 Dec were one report at
    the 102.2 kn code in quiet waters) stays a flagged ship for the coherence grade but is not counted.
  - injected-target screen (S5): a ship has no earlier track in a feed when it is first heard NEW_S or more after the
    feed's first report and that first report already fails a test. An instance with no earlier track that only one
    feed heard is marked `uncorroborated`; it is still counted. `bursts` lists the res-3 cells where BURST_MIN or more
    ships appeared this way in the window.
  VSTALE_KN, COHERENT_KM, COHERENT_MIN, NEW_S, BURST_MIN and the S3 and S4 values are the plan's starting values, provisional until the
  quiet-water baseline sets them (S6).
"""
import glob
import gzip
import json
import math
import os
import sys
from datetime import datetime, timezone

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ais_detect as A  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RULES_VERSION = "sea-1.1 (2026-12-04, S1-S5 target screen, lone speed reports), on ais_detect " + A.RULES_VERSION
RULES_VERSION_1_0 = "sea-1.0 (2026-12-02), on ais_detect " + A.RULES_VERSION
INLAND_KM = 20.0
VSTALE_KN = 1.0                 # S2, Park et al. Table 2 (provisional)
COHERENT_KM, COHERENT_MIN = 10.0, 3                      # S1 shown-position groups (provisional)
CLUSTER_M, CLUSTER_MIN, CLUSTER_BIN_S = 50.0, 4, 600     # S1 clusters, ais_detect.d7_clusters' values
GAP_MIN_S, GAP_X, UNDERWAY_KN = 60, 3.0, 1.0             # S3 outage cue, Park et al. Eqs. 3-4 (provisional)
OUTAGE_KM, OUTAGE_MIN, OUTAGE_SHARE = 10.0, 3, 0.6       # S3 grouping, Park et al. Table 2 (provisional)
SUB_M, SUB_S, SUB_MIN_N, SUB_MIN_S = 3600.0, 900, 10, 120  # S4 sub-tracks, Park et al. Table 2 (minimums cut)
LONE_MIN = 2                                               # flagged reports needed without a jump or inland
NEW_S, BURST_MIN = 60, 5                                 # S5 target screen (provisional)
DUP_KM, DUP_S = 10.0, 1800                                 # S4 neighbourhood, Park et al. Table 2 (provisional)
ALIVE_MIN, ALIVE_KM, FEED_GAP_S = 5, 150.0, 60          # S3 feed-alive check, Park et al. 5.3.2 (provisional)
LAND_CACHE = os.path.join(ROOT, "data", "cache", "sea_inland_v1.wkb")
FEEDS = ("digitraffic", "barentswatch", "kystverket", "openwaters", "aisstream")
# Feeds that have shut down: from this time on the hourly job no longer runs them and the page shows them as closed
# (not failing). Their earlier windows stay in the day files and stay credited. A feed relayed by another feed (Open
# Waters relays aisstream.io rows, named "aisstream (...)" in its by_source counts) closes at the same time.
CLOSED = {"aisstream": "2026-12-31T00:00:00Z"}
CLOSED_LABEL = {"aisstream": "closed 31 Dec 2026"}
KEYS = ("mmsi", "time", "lat", "lon", "sog", "cog", "heading", "navStat", "posAcc", "raim", "rx_ms")


def closed_feed(name):
    """The CLOSED key a feed id or a relayed-source name ("aisstream (aisstream-io-terms)") belongs to, or None."""
    n = (name or "").strip().lower()
    for f in CLOSED:
        if n == f or n.startswith(f + " ") or n.startswith(f + "("):
            return f
    return None


def is_closed(name, at):
    """True when the feed (or relayed source) `name` had shut down by `at` (UTC ISO string or epoch seconds)."""
    f = closed_feed(name)
    if f is None:
        return False
    if not isinstance(at, str):
        at = datetime.fromtimestamp(int(at), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return at >= CLOSED[f]


# ----------------------------------------------------------------------------------------------- loaders
def empty():
    return {k: np.zeros(0, dtype=np.int64 if k in ("mmsi", "time", "rx_ms") else float) for k in KEYS}


def arrays(rows):
    """Compact rows [mmsi, t, lat, lon, sog, cog, heading, type] -> (positions dict, {mmsi: {'type': t}})."""
    if not rows:
        return empty(), {}
    a = np.array([r[:7] for r in rows], dtype=float)
    a = np.nan_to_num(a, nan=-1.0)
    L = {"mmsi": a[:, 0].astype(np.int64), "time": a[:, 1].astype(np.int64), "lat": a[:, 2], "lon": a[:, 3],
         "sog": np.where(a[:, 4] < 0, A.SOG_NA + 0.05, a[:, 4]), "cog": np.where(a[:, 5] < 0, 360.0, a[:, 5]),
         "heading": np.where(a[:, 6] < 0, 511, a[:, 6]).astype(np.int16)}
    n = len(rows)
    L["navStat"] = np.full(n, 15, np.int8)
    L["posAcc"] = np.zeros(n, bool)
    L["raim"] = np.zeros(n, bool)
    L["rx_ms"] = L["time"] * 1000
    meta = {}
    for r in rows:
        if len(r) > 7 and r[7]:
            meta[int(r[0])] = {"type": int(r[7])}
    return L, meta


def tidy(L):
    """Sort by (mmsi, time), drop exact duplicates; split off positions 'not available' (91/181), out of range or 0/0.
    Returns (positions, unavailable positions)."""
    order = np.lexsort((L["lon"], L["lat"], L["time"], L["mmsi"]))
    L = {k: v[order] for k, v in L.items()}
    n = len(L["mmsi"])
    same = np.zeros(n, bool)
    if n > 1:
        same[1:] = ((L["mmsi"][1:] == L["mmsi"][:-1]) & (L["time"][1:] == L["time"][:-1]) &
                    (L["lat"][1:] == L["lat"][:-1]) & (L["lon"][1:] == L["lon"][:-1]))
    L = {k: v[~same] for k, v in L.items()}
    bad = ((np.abs(L["lat"]) > 90) | (np.abs(L["lon"]) > 180) | np.isnan(L["lat"]) | np.isnan(L["lon"]) |
           ((L["lat"] == 0) & (L["lon"] == 0)))
    ships = (L["mmsi"] >= 200_000_000) & (L["mmsi"] < 800_000_000)        # ITU-R M.585: ship stations only
    return {k: v[~bad & ships] for k, v in L.items()}, {k: v[bad & ships] for k, v in L.items()}


def stale(L):
    """S2: (positions without stale retransmissions, reports dropped, ships with frozen slow repeats). A repeat is a
    report whose latitude, longitude, SOG and COG equal an earlier report of the same ship; it is dropped while the
    SOG is VSTALE_KN or more (and not 'not available'). Keeps L's order."""
    n = len(L["mmsi"])
    if n < 2:
        return L, 0, 0
    o = np.lexsort((L["time"], L["cog"], L["sog"], L["lon"], L["lat"], L["mmsi"]))
    same = np.ones(n - 1, bool)
    for k in ("mmsi", "lat", "lon", "sog", "cog"):
        v = L[k][o]
        same &= v[1:] == v[:-1]
    rep = np.zeros(n, bool)
    rep[o[1:]] = same
    moving = (L["sog"] >= VSTALE_KN) & (L["sog"] < A.SOG_NA)
    drop = rep & moving
    frozen = int(len(np.unique(L["mmsi"][rep & (L["sog"] < VSTALE_KN)])))
    if not drop.any():
        return L, 0, frozen
    return {k: v[~drop] for k, v in L.items()}, int(drop.sum()), frozen


def load_parquet_feed(folder):
    """Positions and ship types from a collector's parquet days (digitraffic, aisstream); (None, {}) if none."""
    days = sorted(os.path.basename(p) for p in glob.glob(os.path.join(folder, "????-??-??")))
    if not days:
        return None, {}
    old = A.AIS_DIR
    A.AIS_DIR = folder
    try:
        t = A.read_kind(days, "locations")
        if t is None:
            return None, {}
        cols = set(t.column_names)
        d = {}
        for k in KEYS:
            if k in cols:
                d[k] = t.column(k).to_numpy(zero_copy_only=False)
        n = t.num_rows
        d["time"] = np.where(d["time"] > 0, d["time"], d["rx_ms"] // 1000).astype(np.int64)
        d["mmsi"] = d["mmsi"].astype(np.int64)
        for k in ("lat", "lon", "sog", "cog"):
            d[k] = np.asarray(d[k], dtype=float)
        d["heading"] = np.nan_to_num(np.asarray(d.get("heading", np.full(n, 511)), dtype=float), nan=511).astype(np.int16)
        d["navStat"] = np.nan_to_num(np.asarray(d.get("navStat", np.full(n, 15)), dtype=float), nan=15).astype(np.int8)
        for k in ("posAcc", "raim"):
            v = d.get(k, np.zeros(n, bool))
            d[k] = np.asarray([bool(x) for x in v]) if v.dtype == object else v.astype(bool)
        meta = {m: {"type": v.get("type")} for m, v in A.load_metadata(days).items() if v.get("type")}
    finally:
        A.AIS_DIR = old
    return d, meta


def load_barentswatch(folder, t0=None, t1=None):
    """BarentsWatch SSE lines (the API's JSON, unchanged) -> compact rows."""
    from datetime import datetime
    rows = []
    for p in sorted(glob.glob(os.path.join(folder, "*", "stream_*.jsonl.gz"))):
        with gzip.open(p, "rt", encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                    t = int(datetime.fromisoformat(r["msgtime"]).timestamp())
                except (ValueError, KeyError, TypeError):
                    continue
                if (t0 and t < t0) or (t1 and t >= t1) or r.get("latitude") is None or r.get("longitude") is None:
                    continue
                rows.append([r.get("mmsi"), t, r["latitude"], r["longitude"], r.get("speedOverGround"),
                             r.get("courseOverGround"), r.get("trueHeading"), r.get("shipType")])
    return rows


def load_compact(path):
    rows = []
    if os.path.exists(path):
        with gzip.open(path, "rt", encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if isinstance(r, list) and len(r) >= 7 and r[0] and r[2] is not None and r[3] is not None:
                    rows.append(r)
    return rows


def load_feed(cap, feed, t0=None, t1=None):
    """(positions, unavailable, meta) for one feed's capture folder; positions None when nothing was captured."""
    folder = os.path.join(cap, feed)
    if feed in ("digitraffic", "aisstream"):
        L, meta = load_parquet_feed(folder)
        if L is None:
            return None, None, {}
        if t0 or t1:
            keep = (L["time"] >= (t0 or 0)) & (L["time"] < (t1 or 2**62))
            L = {k: v[keep] for k, v in L.items()}
    else:
        rows = load_barentswatch(folder, t0, t1) if feed == "barentswatch" else load_compact(
            os.path.join(folder, "positions.jsonl.gz"))
        if t0 or t1:
            rows = [r for r in rows if (t0 or 0) <= r[1] < (t1 or 2**62)]
        if not rows:
            return None, None, {}
        L, meta = arrays(rows)
    L, un = tidy(L)
    return L, un, meta


# ----------------------------------------------------------------------------------------------- land
class Inland:
    """Natural Earth 10m land minus 10m lakes (public domain), shrunk by INLAND_KM, worldwide in degrees. A point inside
    it is at least INLAND_KM inland. The shrink is done per 10-degree latitude band with the band's narrowest
    east-west degree, so it is at least INLAND_KM in every direction. Cached as WKB in data/cache/."""

    def __init__(self, path=LAND_CACHE):
        import shapely
        self.shapely = shapely
        if os.path.exists(path):
            self.geom = shapely.from_wkb(open(path, "rb").read())
        else:
            from shapely.geometry import box, shape
            land = shapely.union_all([shapely.make_valid(shape(f["geometry"]))
                                      for f in A.natural_earth("ne_10m_land")["features"]])
            lakes = shapely.union_all([shapely.make_valid(shape(f["geometry"]))
                                       for f in A.natural_earth("ne_10m_lakes")["features"]])
            land = shapely.simplify(land.difference(lakes), 0.005)
            parts = []
            for lat0 in range(-90, 90, 10):
                band = land.intersection(box(-180, lat0 - 2, 180, lat0 + 12))
                if band.is_empty:
                    continue
                cos = max(math.cos(math.radians(max(abs(lat0), abs(lat0 + 10)))), 0.05)
                deg = INLAND_KM / (111.32 * cos)               # the larger of the lat and lon degrees for INLAND_KM
                parts.append(band.buffer(-deg, quad_segs=2).intersection(box(-180, lat0, 180, lat0 + 10)))
            self.geom = shapely.union_all([p for p in parts if not p.is_empty])
            os.makedirs(os.path.dirname(path), exist_ok=True)
            open(path, "wb").write(shapely.to_wkb(self.geom))
        shapely.prepare(self.geom)

    def inland(self, lat, lon):
        lat, lon = np.asarray(lat, float), np.asarray(lon, float)
        if len(lat) == 0:
            return np.zeros(0, bool)
        key = np.round(lat, 3) * 1000 + np.round(lon, 3) / 1000
        uk, first, inv = np.unique(key, return_index=True, return_inverse=True)
        return self.shapely.contains_xy(self.geom, lon[first], lat[first])[inv.ravel()]


# ----------------------------------------------------------------------------------------------- detection
def flags(L, meta, land=None):
    """(flagged mask, dirty ships, ships with a position jump or a deep-inland position): impossible implied speed,
    impossible reported speed, deep inland (for ships that were also at sea)."""
    stats = {}
    _, suspect, per = A.d7_speed(L, meta, stats)
    _, rs = A.d7_reported_speed(L, meta)
    flagged = suspect | rs
    strong = set()
    if land is not None and len(L["mmsi"]):
        inl = land.inland(L["lat"], L["lon"])
        if inl.any():
            for m, s, e in A.vessel_slices(L["mmsi"]):
                # a ship also at sea, or one already failing the speed tests (a receiver spoofed the whole
                # capture sits inland from start to end); river and canal traffic fails neither
                if inl[s:e].any() and (not inl[s:e].all() or flagged[s:e].any()):
                    flagged[s:e] |= inl[s:e]
                    strong.add(int(m))
    jumps = {m for m, v in per.items() if v["excursions"]}
    dirty = jumps | {int(m) for m in np.unique(L["mmsi"][rs])}
    return flagged, dirty, jumps | strong


def clusters(L, flagged):
    """S1: sets of ships, CLUSTER_MIN or more within CLUSTER_M of a flagged ship in one CLUSTER_BIN_S bin (each ship's
    last position in the bin), at least two of them flagged."""
    out = []
    if not flagged.any():
        return out
    b = L["time"] // CLUSTER_BIN_S
    for bin_ in np.unique(b[flagged]):
        idx = np.flatnonzero(b == bin_)
        last = {}
        for i in idx:
            last[int(L["mmsi"][i])] = i
        idx = np.array(list(last.values()))
        if len(idx) < CLUSTER_MIN:
            continue
        lat, lon, f = L["lat"][idx], L["lon"][idx], flagged[idx]
        parent = list(range(len(idx)))

        def find(a):
            while parent[a] != a:
                parent[a] = parent[parent[a]]
                a = parent[a]
            return a
        for j in np.flatnonzero(f):
            near = np.flatnonzero(A.haversine_km(lat[j], lon[j], lat, lon) * 1000 <= CLUSTER_M)
            for k in near:
                parent[find(int(k))] = find(int(j))
        comps = {}
        for k in range(len(idx)):
            comps.setdefault(find(k), []).append(k)
        for ks in comps.values():
            if len(ks) >= CLUSTER_MIN and int(f[ks].sum()) >= 2:
                out.append({int(L["mmsi"][idx[k]]) for k in ks})
    return out


def circles(L, meta):
    """S1: sets of two or more ships circling one centre at the same time (ais_detect.d7_circles, on any sea). All
    positions are read, including those the speed tests flag: a displaced ship's circle is one of those."""
    ev = A.d7_circles(L, meta, np.zeros(len(L["mmsi"]), bool), local=True)
    return [{int(m) for m in e["mmsi"]} for e in ev if len(e["mmsi"]) > 1]


def instances(L, meta, land=None):
    """{mmsi: instance} for ships read as 'GNSS interference likely'. MMSIs are keys for merging only."""
    return evidence(L, meta, land)[0]


def evidence(L, meta, land=None, lone=False):
    """(instances, flagged ships {mmsi: {shown, t0, t1}}, groups [(test, set of mmsi)]) for one feed's positions.
    With lone=False (sea-1.1) a ship needs LONE_MIN or more flagged reports, a position jump or a deep-inland
    position to be an instance: one report at an impossible reported speed (often the 102.2 kn code) alone is not."""
    if L is None or not len(L["mmsi"]):
        return {}, {}, []
    flagged, dirty, strong = flags(L, meta, land)
    out, cand = {}, {}
    for v in A.spoof_victims(L, meta, flagged, dirty):
        cand[int(v["mmsi"])] = {"shown": tuple(v["flagged_center"]), "t0": v["first_flagged"], "t1": v["last_flagged"]}
        if v["reading"] != "GNSS interference likely":
            continue
        if not lone and v["flagged_reports"] < LONE_MIN and int(v["mmsi"]) not in strong:
            continue
        ref = v.get("before") or v.get("after")
        m = int(v["mmsi"])
        sel = (L["mmsi"] == m) & flagged
        out[m] = {"t0": v["first_flagged"], "t1": v["last_flagged"],
                  "were": [round(ref["lat"], 1), round(ref["lon"], 1)] if ref else None,
                  "shown": [round(v["flagged_center"][0], 2), round(v["flagged_center"][1], 2)],
                  "km": v["displacement_km"], "flagged": v["flagged_reports"], "reports": v["reports"],
                  "max_sog": round(float(np.max(np.where(L["sog"][sel] < A.SOG_NA, L["sog"][sel], 0))), 1) if sel.any() else None,
                  "_t": int(L["time"][sel][0]) if sel.any() else None}
    return out, cand, ([("cluster", g) for g in clusters(L, flagged)] + [("circle", g) for g in circles(L, meta)])


def coherence(inst, cand, groups):
    """S1: ({mmsi: group id} for instances in a coherent group, [group records]). A group joins ships whose shown
    positions lie within COHERENT_KM (at least COHERENT_MIN ships) or that share a cluster or a circling centre; it is kept when it holds
    an instance. Group ids are local to the window; no identity is returned in the records."""
    parent = {}

    def find(a):
        parent.setdefault(a, a)
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(a, b):
        parent[find(a)] = find(b)
    tests = {}
    ms = list(cand)
    if len(ms) >= COHERENT_MIN:
        lat = np.array([cand[m]["shown"][0] for m in ms])
        lon = np.array([cand[m]["shown"][1] for m in ms])
        sub = {m: m for m in ms}

        def sfind(a):
            while sub[a] != a:
                sub[a] = sub[sub[a]]
                a = sub[a]
            return a
        for i, m in enumerate(ms):
            near = np.flatnonzero(A.haversine_km(lat[i], lon[i], lat, lon) <= COHERENT_KM)
            for j in near:
                sub[sfind(ms[int(j)])] = sfind(m)
        comps = {}
        for m in ms:
            comps.setdefault(sfind(m), []).append(m)
        for members in comps.values():
            if len(members) >= COHERENT_MIN:
                for m in members:
                    union(m, members[0])
                tests.setdefault(members[0], set()).add("shown position")
    for test, g in groups:
        g = sorted(g)
        for m in g:
            union(m, g[0])
        tests.setdefault(g[0], set()).add(test)
    comps = {}
    for m in list(parent):
        comps.setdefault(find(m), set()).add(m)
    by_root = {}
    for r, t in tests.items():
        by_root.setdefault(find(r), set()).update(t)
    out, recs = {}, []
    keep = [(r, mem) for r, mem in comps.items() if r in by_root and mem & set(inst)]
    keep.sort(key=lambda x: min(cand[m]["t0"] for m in x[1] if m in cand))
    for k, (r, mem) in enumerate(keep, 1):
        gid = f"g{k}"
        shown = [cand[m]["shown"] for m in mem if m in cand]
        n_inst = 0
        for m in mem:
            if m in inst:
                out[m] = gid
                n_inst += 1
        recs.append({"id": gid, "ships": len(mem), "instances": n_inst, "tests": sorted(by_root[r]),
                     "shown": [round(float(np.mean([x[0] for x in shown])), 2), round(float(np.mean([x[1] for x in shown])), 2)],
                     "t0": min(cand[m]["t0"] for m in mem if m in cand), "t1": max(cand[m]["t1"] for m in mem if m in cand)})
    return out, recs


def position_lost(L, un):
    """{mmsi: {t, at}} for ships that reported 'position not available' after (or before) a valid position in the
    capture; `at` is the nearest valid position, rounded to 0.1 degree."""
    out = {}
    if L is None or un is None or not len(un["mmsi"]):
        return out
    valid = {}
    for m, s, e in A.vessel_slices(L["mmsi"]):
        valid[m] = (L["time"][s:e], L["lat"][s:e], L["lon"][s:e])
    for m in np.unique(un["mmsi"]):
        m = int(m)
        if m not in valid:
            continue
        ts = un["time"][un["mmsi"] == m]
        t, lat, lon = valid[m]
        i = int(np.argmin(np.abs(t - ts[0])))
        out[m] = {"t": A.iso(int(ts[0])), "at": [round(float(lat[i]), 1), round(float(lon[i]), 1)], "reports": int(len(ts))}
    return out


def outage_cues(L, un):
    """S3: ({mmsi: [cue]}, receiver-level gaps [(t0, t1)]) for one feed. A cue is {t0, t1, lat, lon, kind}: kind
    "gap" for a silence inside the window longer than max(GAP_MIN_S, GAP_X x the ship's median interval while
    underway, or its median interval when it never was), "lost" for 91/181 reports (t0..t1 their first and last)."""
    cues = {}
    if L is None or not len(L["mmsi"]):
        return cues, []
    t = np.sort(L["time"])
    feed_gaps = []
    if len(t) > 1:
        d = np.diff(t)
        for i in np.flatnonzero(d > FEED_GAP_S):
            feed_gaps.append((int(t[i]), int(t[i + 1])))
    for m, s, e in A.vessel_slices(L["mmsi"]):
        if e - s < 4:
            continue
        tt = L["time"][s:e]
        d = np.diff(tt)
        sog = L["sog"][s + 1:e]
        under = d[(sog >= UNDERWAY_KN) & (sog < A.SOG_NA) & (d > 0)]
        base = under if len(under) >= 3 else d[d > 0]
        if not len(base):
            continue
        lim = max(GAP_MIN_S, GAP_X * float(np.median(base)))
        for i in np.flatnonzero(d > lim):
            cues.setdefault(int(m), []).append({"t0": int(tt[i]), "t1": int(tt[i + 1]), "lat": float(L["lat"][s + i]),
                                                "lon": float(L["lon"][s + i]), "kind": "gap"})
    if un is not None and len(un["mmsi"]):
        for m, x in position_lost(L, un).items():
            ts = un["time"][un["mmsi"] == m]
            sel = L["mmsi"] == m
            i = int(np.argmin(np.abs(L["time"][sel] - ts[0])))
            cues.setdefault(m, []).append({"t0": int(ts.min()), "t1": int(ts.max()), "lat": float(L["lat"][sel][i]),
                                           "lon": float(L["lon"][sel][i]), "kind": "lost"})
    return cues, feed_gaps


def outage_groups(L, cues, feed_gaps):
    """S3: [(set of mmsi, record)] jamming-consistent outage groups for one feed (see the module notes)."""
    def receiver(c):              # half or more of the silence falls in gaps when the whole feed was silent
        inside = sum(max(0, min(b, c["t1"]) - max(a, c["t0"])) for a, b in feed_gaps)
        return c["kind"] == "gap" and 2 * inside >= c["t1"] - c["t0"]
    pts = [(m, c) for m, cs in cues.items() for c in cs if not receiver(c)]
    if len({m for m, _ in pts}) < OUTAGE_MIN:
        return []
    parent = list(range(len(pts)))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a
    lat = np.array([c["lat"] for _, c in pts])
    lon = np.array([c["lon"] for _, c in pts])
    for i, (m, c) in enumerate(pts):
        near = np.flatnonzero(A.haversine_km(lat[i], lon[i], lat, lon) <= OUTAGE_KM)
        for j in near:
            o = pts[int(j)][1]
            if pts[int(j)][0] != m and o["t0"] <= c["t1"] and c["t0"] <= o["t1"]:
                parent[find(int(j))] = find(i)
    comps = {}
    for i in range(len(pts)):
        comps.setdefault(find(i), []).append(i)
    out = []
    for ks in comps.values():
        ships = {pts[k][0] for k in ks}
        if len(ships) < OUTAGE_MIN:
            continue
        cl, co = float(np.mean(lat[ks])), float(np.mean(lon[ks]))
        t0, t1 = min(pts[k][1]["t0"] for k in ks), max(pts[k][1]["t1"] for k in ks)
        win = L["time"] >= t0 - CLUSTER_BIN_S
        win &= L["time"] <= t1 + CLUSTER_BIN_S
        near = A.haversine_km(cl, co, L["lat"], L["lon"]) <= OUTAGE_KM
        heard = set(int(x) for x in np.unique(L["mmsi"][near & win])) | ships
        if len(ships) < OUTAGE_SHARE * len(heard):
            continue
        others = ~np.isin(L["mmsi"], list(ships)) & (A.haversine_km(cl, co, L["lat"], L["lon"]) <= ALIVE_KM)
        alive = []
        for k in ks:
            c = pts[k][1]
            if c["kind"] == "lost":
                continue
            inside = others & (L["time"] > c["t0"]) & (L["time"] < c["t1"])
            alive.append(len(np.unique(L["mmsi"][inside])))
        if alive and min(alive) < ALIVE_MIN:
            continue
        gaps = [pts[k][1]["t1"] - pts[k][1]["t0"] for k in ks if pts[k][1]["kind"] == "gap"]
        out.append((ships, {"ships": len(ships), "heard": len(heard), "share": round(len(ships) / len(heard), 2),
                            "at": [round(cl, 1), round(co, 1)], "t0": t0, "t1": t1,
                            "longest_gap_s": max(gaps) if gaps else None,
                            "lost_ships": len({pts[k][0] for k in ks if pts[k][1]["kind"] == "lost"}),
                            "silence_only": not any(pts[k][1]["kind"] == "lost" for k in ks),
                            "alive_ships": min(alive) if alive else None}))
    return out


def merge_outages(found):
    """S3: [(feed, set of mmsi, record)] from all feeds -> window records; groups sharing a ship are one (feeds listed)."""
    merged = []
    for feed, ships, r in found:
        for g in merged:
            if g["_m"] & ships:
                g["_m"] |= ships
                g["sources"].append(feed)
                g["ships"] = len(g["_m"])
                g["heard"] = max(g["heard"], r["heard"])
                g["t0"], g["t1"] = min(g["t0"], r["t0"]), max(g["t1"], r["t1"])
                g["silence_only"] = g["silence_only"] and r["silence_only"]
                if r["longest_gap_s"] is not None:
                    g["longest_gap_s"] = max(g["longest_gap_s"] or 0, r["longest_gap_s"])
                break
        else:
            merged.append({**r, "sources": [feed], "_m": set(ships)})
    merged.sort(key=lambda g: g["t0"])
    for k, g in enumerate(merged, 1):
        g.pop("_m")
        g["id"] = f"o{k}"
        g["t0"], g["t1"] = A.iso(g["t0"]), A.iso(g["t1"])
    return merged


def subtracks(t, lat, lon):
    """S4: kept sub-tracks [(t0, t1, mean lat, mean lon)] of one ship's time-sorted reports (Park et al. Alg. 1)."""
    tracks = []                                     # [last t, last lat, last lon, n, t0, sum lat, sum lon]
    for i in range(len(t)):
        best, bd = None, None
        for k, tr in enumerate(tracks):
            if t[i] - tr[0] > SUB_S:
                continue
            d = float(A.haversine_km(tr[1], tr[2], lat[i], lon[i])) * 1000
            if d <= SUB_M and (bd is None or d < bd):
                best, bd = k, d
        if best is None:
            tracks.append([int(t[i]), lat[i], lon[i], 1, int(t[i]), lat[i], lon[i]])
        else:
            tr = tracks[best]
            tr[0], tr[1], tr[2], tr[3] = int(t[i]), lat[i], lon[i], tr[3] + 1
            tr[5] += lat[i]
            tr[6] += lon[i]
    return [(tr[4], tr[0], tr[5] / tr[3], tr[6] / tr[3]) for tr in tracks
            if tr[3] >= SUB_MIN_N and tr[0] - tr[4] >= SUB_MIN_S]


def duplicated(L):
    """S4: {mmsi: kept sub-tracks} for ships with two kept sub-tracks overlapping in time in one feed's positions."""
    out = {}
    if L is None or not len(L["mmsi"]):
        return out
    for m, s, e in A.vessel_slices(L["mmsi"]):
        if e - s < 2 * SUB_MIN_N:
            continue
        st = subtracks(L["time"][s:e], [float(x) for x in L["lat"][s:e]], [float(x) for x in L["lon"][s:e]])
        if any(a[0] < b[1] and b[0] < a[1] for i, a in enumerate(st) for b in st[i + 1:]):
            out[int(m)] = st
    return out


def shared_duplication(dup):
    """S4: (pairs of candidate ships within DUP_KM and DUP_S of each other, isolated candidates)."""
    ms = sorted(dup)
    pairs, linked = [], set()
    for i, a in enumerate(ms):
        for b in ms[i + 1:]:
            if any(abs(x[0] - y[0]) <= DUP_S and float(A.haversine_km(x[2], x[3], y[2], y[3])) <= DUP_KM
                   for x in dup[a] for y in dup[b]):
                pairs.append({a, b})
                linked |= {a, b}
    return pairs, set(ms) - linked


def new_targets(L, flagged):
    """S5: {mmsi: (lat, lon)} for ships with no earlier track in one feed's positions: first heard NEW_S or more after
    the feed's first report, by a report that already fails a test."""
    out = {}
    if L is None or not len(L["mmsi"]):
        return out
    start = int(L["time"].min())
    for m, s, e in A.vessel_slices(L["mmsi"]):
        if L["time"][s] - start >= NEW_S and flagged[s]:
            out[int(m)] = (float(L["lat"][s]), float(L["lon"][s]))
    return out


def cell_of(lat, lon, res=3):
    import h3
    return h3.latlng_to_cell(float(lat), float(lon), res)


def run(cap, t0=None, t1=None, feeds=FEEDS, land=None, status=None, rules="sea-1.1"):
    """Detect over one capture folder. Returns the window record (no identities):
      {sources: {feed: {status, ships, positions, affected, position_lost, stale_dropped, frozen}}, ships, affected,
       instances: [... each with coherent and group], coherent: [groups], position_lost: [...],
       cells: {h3 res-3: [ships heard, ships affected]}}
    and, from S3, outages: [jamming-consistent outage groups] and per-feed outage_ships and feed_gaps.
    rules="sea-1.0" reproduces sea-1.0's counts from the same capture: no stale filter, no coherence grade, no outages."""
    old = rules == "sea-1.0"
    status = status or {}
    per_feed, heard, inst, lost, cand, groups, outs, dup, found_in = {}, {}, {}, {}, {}, [], [], {}, {}
    new, tracked = {}, set()
    for feed in feeds:
        st = status.get(feed, {})
        try:
            L, un, meta = load_feed(cap, feed, t0, t1)
        except Exception as e:                                         # one bad feed never stops the others
            per_feed[feed] = {"status": f"read failed: {type(e).__name__}"}
            continue
        if L is None or not len(L["mmsi"]):
            per_feed[feed] = {"status": st.get("status") or "no data", "ships": 0, "positions": 0}
            continue
        L, dropped, frozen = (L, 0, 0) if old else stale(L)
        found, flagged_ships, cl = evidence(L, meta, land, lone=old)
        for m, x in flagged_ships.items():
            cand.setdefault(m, x)
        groups.extend(cl)
        pl = position_lost(L, un)
        if not old:
            nt = new_targets(L, flags(L, meta, land)[0])
            new.update(nt)
            tracked |= {int(m) for m in np.unique(L["mmsi"])} - set(nt)
            oc, fg = outage_cues(L, un)
            og = outage_groups(L, oc, fg)
            outs.extend((feed, sh, r) for sh, r in og)
            dp = duplicated(L)
            for m, st in dp.items():
                dup.setdefault(m, []).extend(st)
            found_in[feed] = (set(found), set(dp))
        for m, s, e in A.vessel_slices(L["mmsi"]):
            i = s + (e - s) // 2
            heard.setdefault(m, (float(L["lat"][i]), float(L["lon"][i])))
        for m, x in found.items():
            if m in inst:
                inst[m]["sources"].append(feed)
                inst[m]["flagged"] = max(inst[m]["flagged"], x["flagged"])
            else:
                inst[m] = {**x, "sources": [feed]}
        for m, x in pl.items():
            if m not in inst:
                lost.setdefault(m, {**x, "sources": []})["sources"].append(feed)
        per_feed[feed] = {"status": "ok", "ships": int(len(np.unique(L["mmsi"]))), "positions": int(len(L["mmsi"])),
                          "affected": len(found), "position_lost": len(pl), "stale_dropped": dropped, "frozen": frozen,
                          "first": A.iso(int(L["time"].min())), "last": A.iso(int(L["time"].max()))}
        if not old:
            per_feed[feed]["outage_ships"] = len(oc)
            per_feed[feed]["feed_gaps"] = {"n": len(fg), "longest_s": max((b - a for a, b in fg), default=0)}
    if not old and dup:
        pairs, alone = shared_duplication(dup)
        groups.extend(("shared duplication", g) for g in pairs)
        for m in alone:
            inst.pop(m, None)
        for feed, (fm, dm) in found_in.items():
            per_feed[feed]["affected"] = len(fm - alone)
            per_feed[feed]["duplicated"] = len(dm & alone)
    elif not old:
        for feed in found_in:
            per_feed[feed]["duplicated"] = 0
    cells = {}
    for m, (la, lo) in heard.items():
        c = cell_of(*((inst[m]["were"] or (la, lo)) if m in inst else (la, lo)))
        cells.setdefault(c, [0, 0])[0] += 1
        if m in inst:
            cells[c][1] += 1
    gid, coherent = ({}, []) if old else coherence(inst, cand, groups)
    for m, r in inst.items():
        if not old:
            r["coherent"], r["group"] = m in gid, gid.get(m)
            r["uncorroborated"] = m in new and m not in tracked and len(set(r["sources"])) < 2
    rows = sorted(inst.values(), key=lambda r: (r["_t"] or 0))
    for r in rows:
        r.pop("_t", None)
    if old:
        for v in per_feed.values():
            v.pop("stale_dropped", None)
            v.pop("frozen", None)
            v.pop("outage_ships", None)
            v.pop("feed_gaps", None)
            v.pop("duplicated", None)
    rec = {"rules_version": RULES_VERSION_1_0 if old else RULES_VERSION, "sources": per_feed, "ships": len(heard), "affected": len(inst),
            "instances": rows, "coherent": coherent, "position_lost": sorted(lost.values(), key=lambda r: r["t"]), "cells": cells}
    if old:
        rec.pop("coherent")
    else:
        rec["outages"] = merge_outages(outs)
        born = {}
        for m, (la, lo) in new.items():
            if m not in tracked:
                born[cell_of(la, lo)] = born.get(cell_of(la, lo), 0) + 1
        rec["bursts"] = {c: n for c, n in born.items() if n >= BURST_MIN}
    return rec


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Run the Sea detector on one capture folder and print the window record")
    ap.add_argument("cap")
    ap.add_argument("--no-land", action="store_true")
    ap.add_argument("--rules", choices=("sea-1.1", "sea-1.0"), default="sea-1.1")
    a = ap.parse_args()
    rec = run(a.cap, land=None if a.no_land else Inland(), rules=a.rules)
    print(json.dumps({k: v for k, v in rec.items() if k != "cells"}, indent=1)[:6000])
