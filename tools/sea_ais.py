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
RULES_VERSION = "sea-1.0 (2026-12-02), on ais_detect " + A.RULES_VERSION
INLAND_KM = 20.0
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
    """(flagged mask, dirty ships): impossible implied speed, impossible reported speed, deep inland (for ships that
    were also at sea)."""
    stats = {}
    _, suspect, per = A.d7_speed(L, meta, stats)
    _, rs = A.d7_reported_speed(L, meta)
    flagged = suspect | rs
    if land is not None and len(L["mmsi"]):
        inl = land.inland(L["lat"], L["lon"])
        if inl.any():
            for m, s, e in A.vessel_slices(L["mmsi"]):
                # a ship also at sea, or one already failing the speed tests (a receiver spoofed the whole
                # capture sits inland from start to end); river and canal traffic fails neither
                if inl[s:e].any() and (not inl[s:e].all() or flagged[s:e].any()):
                    flagged[s:e] |= inl[s:e]
    dirty = {m for m, v in per.items() if v["excursions"]} | {int(m) for m in np.unique(L["mmsi"][rs])}
    return flagged, dirty


def instances(L, meta, land=None):
    """{mmsi: instance} for ships read as 'GNSS interference likely'. MMSIs are keys for merging only."""
    if L is None or not len(L["mmsi"]):
        return {}
    flagged, dirty = flags(L, meta, land)
    out = {}
    for v in A.spoof_victims(L, meta, flagged, dirty):
        if v["reading"] != "GNSS interference likely":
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
    return out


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


def cell_of(lat, lon, res=3):
    import h3
    return h3.latlng_to_cell(float(lat), float(lon), res)


def run(cap, t0=None, t1=None, feeds=FEEDS, land=None, status=None):
    """Detect over one capture folder. Returns the window record (no identities):
      {sources: {feed: {status, ships, positions, affected, position_lost}}, ships, affected, instances: [...],
       position_lost: [...], cells: {h3 res-3: [ships heard, ships affected]}}"""
    status = status or {}
    per_feed, heard, inst, lost = {}, {}, {}, {}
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
        found = instances(L, meta, land)
        pl = position_lost(L, un)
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
                          "affected": len(found), "position_lost": len(pl),
                          "first": A.iso(int(L["time"].min())), "last": A.iso(int(L["time"].max()))}
    cells = {}
    for m, (la, lo) in heard.items():
        c = cell_of(*((inst[m]["were"] or (la, lo)) if m in inst else (la, lo)))
        cells.setdefault(c, [0, 0])[0] += 1
        if m in inst:
            cells[c][1] += 1
    rows = sorted(inst.values(), key=lambda r: (r["_t"] or 0))
    for r in rows:
        r.pop("_t", None)
    return {"rules_version": RULES_VERSION, "sources": per_feed, "ships": len(heard), "affected": len(inst),
            "instances": rows, "position_lost": sorted(lost.values(), key=lambda r: r["t"]), "cells": cells}


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Run the Sea detector on one capture folder and print the window record")
    ap.add_argument("cap")
    ap.add_argument("--no-land", action="store_true")
    a = ap.parse_args()
    rec = run(a.cap, land=None if a.no_land else Inland())
    print(json.dumps({k: v for k, v in rec.items() if k != "cells"}, indent=1)[:6000])
