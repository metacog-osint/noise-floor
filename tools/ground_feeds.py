#!/usr/bin/env python3
"""ground_feeds.py: false GPS positions reported by vehicles in open live feeds, as hourly area totals.

  python tools/ground_feeds.py window cyprus --out DIR             # one hour's reading: ten reads, a minute apart
  python tools/ground_feeds.py window cyprus --out DIR --polls 3   # a shorter window, for a quick look
  python tools/ground_feeds.py records --windows DIR --out FILE    # every stored window as one record per area and hour
  python tools/ground_feeds.py stops cyprus --gtfs DIR             # rebuild the stop table from the timetables

Source `cyprus`: Cyprus's national bus feed (GTFS-Realtime), with each bus's position, the time it was made, its route and
the stops ahead of it. A bus with a false position is still placed by its next stop. No archive of the feed was found.

`window` writes one file, <start>.<source>.ground.json, with totals by area (H3 resolution 4).

Rule 0.1 for Cyprus (docs/validation/ground-feeds.md):
  1. A window has ten reads, one minute apart. A read fails when the feed does not answer, cannot be read, holds no
     position, or its newest position is more than 10 minutes old.
  2. Drop reports dated more than 2 minutes after the file. Keep each bus's newest. It is live when it is 5 minutes old
     or less.
  3. A false point is 5 or more buses, on 2 or more lines, that report places within 12 km of one point outside the area
     with bus stops. The airports at Amman, Beirut and Cairo are tried first.
  4. The hour is `spoofed` when 2 or more reads have a false point with 5 or more live buses on 2 or more lines, within
     12 km of the same place. Otherwise it is `no_data` with fewer than 6 good reads, fewer than 20 live buses, or more
     than half of all reports late. Any other hour is `not_seen`, which says only that no false point was found.
  5. A bus counts once an hour, in the area of its own position when that is inside the bus area, or else of its next
     stop, or else of its last true position in the window. An area is listed with 10 or more buses. It is `spoofed`
     when the hour is, with 5 or more false buses there, 3 of them live.
The method finds where vehicles received false signals. It does not locate a transmitter and names no cause.

Privacy: vehicle, trip, route and stop numbers are used in memory during one window and are never written or printed. No
source file is stored. The log shows how many reads worked and no readings.

One request at a time. A failed read is tried once more after 20 seconds and then counted as missing.
"""
import argparse
import csv
import glob
import io
import json
import math
import os
import struct
import sys
import time
import urllib.request
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from statistics import median
from typing import Callable

import h3

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ground_vehicles import FUTURE_S, LATE_SHARE, POINT_KM, POINTS, RES, km, write  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UA = "read-only research script, one request at a time"
SCHEMA = "noisefloor-ground-window/1"
RETRY_S = 20
OLD_FEED_S = 600             # a feed whose newest position is older than this is not live
MAX_BYTES = 20_000_000


class BadRead(RuntimeError):
    """A read that cannot be used. The message is one of a few fixed words, so it is safe to print and store."""


@dataclass(frozen=True)
class Source:
    name: str
    place: str
    credit: str
    url: str
    parse: Callable          # (body, now, source) -> (file time, [Report])
    table: str               # registry file with the stops of each area
    rule: str = "0.1"
    polls: int = 10
    every: int = 60
    min_reads: int = 6
    false_reads: int = 2     # reads that must agree on a false point
    live_s: int = 300
    fleet_min: int = 20      # live vehicles needed to grade an hour
    false_min: int = 5
    line_min: int = 2
    cell_min: int = 10
    cell_live: int = 3


@dataclass
class Report:
    """One vehicle in one read. `key` and `line` stay in memory."""
    key: str
    age: float
    pos: tuple | None        # None when missing or zero
    line: str | None
    stop_cell: str | None    # the area of the vehicle's next stop


# ---------- GTFS-Realtime ----------
def pb(b):
    """(field number, value) for each field of one protobuf message. Values are ints or bytes."""
    i, n = 0, len(b)

    def varint():
        nonlocal i
        r = s = 0
        while True:
            c = b[i]
            i += 1
            r |= (c & 127) << s
            s += 7
            if c < 128:
                return r
            if s > 63:
                raise ValueError("varint")
    while i < n:
        k = varint()
        w = k & 7
        if w == 0:
            yield k >> 3, varint()
            continue
        size = {1: 8, 5: 4}.get(w) or (varint() if w == 2 else None)
        if size is None or i + size > n:
            raise ValueError("field")
        yield k >> 3, b[i:i + size]
        i += size


def one(b, field, default=None):
    """The last value of a field, as protobuf readers take it."""
    v = default
    for f, x in pb(b):
        if f == field:
            v = x
    return v


def place(la, lo):
    """(lat, lon), or None when a value is missing, near zero (no fix) or out of range."""
    if la is None or lo is None or not (math.isfinite(la) and math.isfinite(lo)):
        return None
    return (la, lo) if 1 < abs(la) <= 90 and 1 < abs(lo) <= 180 else None


def text(b):
    return b.decode("utf-8", "replace") if isinstance(b, (bytes, bytearray)) and b else None


def parse_gtfs_rt(body, now, src):
    """Vehicle positions, each with the area of its next stop from the vehicle entry or from its trip's stop list."""
    stops, _ = area(src)
    try:
        header, entities = None, []
        for f, v in pb(body):
            if f == 1:
                header = v
            elif f == 2:
                entities.append(v)
        t0 = one(header, 3) if header else None
        ahead, found = {}, []
        for e in entities:
            for f, v in pb(e):
                if f == 3:                                       # TripUpdate: trip 1, stop_time_update 2
                    trip = text(one(one(v, 1, b""), 1))
                    ups = [(one(u, 1, 0), text(one(u, 4))) for g, u in pb(v) if g == 2]
                    if trip and ups:
                        ahead[trip] = min(ups, key=lambda x: x[0])[1]
                elif f == 4:                                     # VehiclePosition: trip 1, position 2, time 5, stop 7
                    d = dict(pb(v))                              # and vehicle 8
                    found.append(d)
        newest = {}
        for d in found:
            trip, car, p = d.get(1, b""), text(one(d.get(8, b""), 1)), dict(pb(d.get(2, b"")))
            t = d.get(5)
            if not car or not isinstance(t, int) or not t0 or t - t0 > FUTURE_S:
                continue
            if car in newest and newest[car][0] >= t:
                continue
            la, lo = (struct.unpack("<f", p[k])[0] if len(p.get(k, b"")) == 4 else None for k in (1, 2))
            route = text(one(trip, 5))
            stop = text(d.get(7)) or ahead.get(text(one(trip, 1)))
            # the last digit of a route number is its direction, so both directions are one line
            newest[car] = (t, Report(car, t0 - t, place(la, lo), route[:-1] if route else None, stops.get(stop)))
    except (ValueError, IndexError, TypeError, AttributeError, struct.error):
        raise BadRead("unreadable") from None
    if t0 is None:
        raise BadRead("unreadable")
    if abs(now - t0) > OLD_FEED_S:
        raise BadRead("old file")
    return t0, [r for _, r in newest.values()]


# ---------- the bus area ----------
_areas = {}


def area(src):
    """({stop number: area cell}, the resolution 5 cells that hold a stop and the cells around them)."""
    if src.table not in _areas:
        with open(os.path.join(ROOT, "registry", src.table), encoding="utf-8") as f:
            d = json.load(f)
        _areas[src.table] = ({s: c for c, ids in d["stops_by_area"].items() for s in ids.split()},
                             {n for c in d["stop_cells_res5"] for n in h3.grid_disk(c, 1)})
    return _areas[src.table]


def inside(p, src):
    return h3.latlng_to_cell(*p, 5) in area(src)[1]


def build_stops(gtfs_dir):
    """The stop table from a folder of GTFS zips: stop numbers by area, with no name and no exact place."""
    at = {}
    for p in sorted(glob.glob(os.path.join(gtfs_dir, "*.zip"))):
        with zipfile.ZipFile(p) as z:
            for r in csv.DictReader(io.StringIO(z.read("stops.txt").decode("utf-8-sig"))):
                at[r["stop_id"]] = (float(r["stop_lat"]), float(r["stop_lon"]))
    by = defaultdict(list)
    for s, p in at.items():
        by[h3.latlng_to_cell(*p, RES)].append(s)
    return {"stops_by_area": {c: " ".join(sorted(v, key=lambda s: (len(s), s))) for c, v in sorted(by.items())},
            "stop_cells_res5": sorted({h3.latlng_to_cell(*p, 5) for p in at.values()})}


# ---------- one read ----------
def false_points(reps, src):
    """Clusters of positions outside the bus area: (name or None, lat, lon, [report]). The three known points come
    first, then the densest place in what is left."""
    left = [r for r in reps if r.pos and not inside(r.pos, src)]
    out = []

    def near(p):
        got = [r for r in left if km(*r.pos, *p) < POINT_KM]
        return got if len(got) >= src.false_min and len({r.line for r in got if r.line}) >= src.line_min else []

    def take(name, got):
        la, lo = (sorted(r.pos[k] for r in got)[len(got) // 2] for k in (0, 1))
        out.append((name, round(la, 3), round(lo, 3), got))
        left[:] = [r for r in left if r not in got]

    for name, p in POINTS.items():
        got = near(p)
        if got:
            take(name, got)
    while True:
        got = max((near(r.pos) for r in left), key=len, default=[])
        if not got:
            return out
        take(None, got)


class Window:
    """Adds reads one at a time. Vehicle numbers live only in this object."""

    def __init__(self, src):
        self.src, self.reads, self.failures = src, [], Counter()
        self.cell, self.false, self.false_live, self.points = {}, set(), set(), []

    def add(self, reps):
        s = self.src
        if not any(r.pos for r in reps):
            raise BadRead("no positions")
        if min(r.age for r in reps) > OLD_FEED_S:
            raise BadRead("old positions")
        found = []
        for name, la, lo, got in false_points(reps, s):
            live = [r for r in got if r.age <= s.live_s]
            is_live = len(live) >= s.false_min and len({r.line for r in live if r.line}) >= s.line_min
            found.append({"place": name, "lat": la, "lon": lo, "vehicles": len(got), "live_vehicles": len(live),
                          "live": is_live})
            self.false.update(r.key for r in got)
            self.false_live.update(r.key for r in live)
        for r in reps:
            if r.pos and inside(r.pos, s):
                self.cell[r.key] = h3.latlng_to_cell(*r.pos, RES)
            elif r.stop_cell or r.key not in self.cell:
                self.cell[r.key] = r.stop_cell
        self.points += [(len(self.reads), p) for p in found]
        away = [r for r in reps if r.pos and not inside(r.pos, s)]
        self.reads.append({"vehicles": len(reps), "live": sum(r.age <= s.live_s for r in reps),
                           "no_position": sum(r.pos is None for r in reps), "outside": len(away)})

    def merged_points(self):
        """The false points of all reads, joined when they lie within 12 km of each other."""
        out = []
        for i, p in self.points:
            m = next((m for m in out if km(m["lat"], m["lon"], p["lat"], p["lon"]) < POINT_KM), None)
            if m is None:
                m = {"place": p["place"], "lat": p["lat"], "lon": p["lon"], "vehicles_most": 0, "live_vehicles_most": 0,
                     "reads": set(), "live_reads": set()}
                out.append(m)
            m["vehicles_most"] = max(m["vehicles_most"], p["vehicles"])
            m["live_vehicles_most"] = max(m["live_vehicles_most"], p["live_vehicles"])
            m["reads"].add(i)
            if p["live"]:
                m["live_reads"].add(i)
        return [{**m, "reads": len(m["reads"]), "live_reads": len(m["live_reads"])} for m in out]

    def result(self, start, end, asked):
        s, R = self.src, self.reads
        points = self.merged_points()
        mid = {k: median(r[k] for r in R) if R else None for k in ("vehicles", "live", "no_position", "outside")}
        late = [1 - r["live"] / r["vehicles"] for r in R if r["vehicles"]]
        state, why = "not_seen", None
        if any(p["live_reads"] >= s.false_reads for p in points):
            state = "spoofed"
        elif len(R) < min(s.min_reads, asked):
            state, why = "no_data", "too_few_reads"
        elif late and median(late) > LATE_SHARE:
            state, why = "no_data", "feed_late"
        elif mid["live"] < s.fleet_min:
            state, why = "no_data", "too_few_vehicles"
        n = defaultdict(lambda: [0, 0, 0])
        for k, c in self.cell.items():
            n[c][0] += 1
            n[c][1] += k in self.false
            n[c][2] += k in self.false_live
        cells = []
        for c, (a, f, fl) in sorted((x for x in n.items() if x[0]), key=lambda x: x[0]):
            if a >= s.cell_min and state != "no_data":
                bad = state == "spoofed" and f >= s.false_min and fl >= s.cell_live
                cells.append([c, a, f, fl, "spoofed" if bad else "not_seen"])
        return {"schema": SCHEMA, "source": s.name, "place": s.place, "rule": s.rule, "credit": s.credit,
                "start": iso(start), "end": iso(end), "reads_asked": asked, "reads_good": len(R),
                "failures": dict(sorted(self.failures.items())), "state": state, "reason": why,
                "vehicles_seen": len(self.cell), "vehicles": mid["vehicles"], "live_vehicles": mid["live"],
                "no_position": mid["no_position"], "outside": mid["outside"], "unplaced": n[None][0],
                "false_points": points, "h3_resolution": RES,
                "cell_fields": ["cell", "vehicles", "false_vehicles", "false_vehicles_live", "state"], "cells": cells}


# ---------- a window ----------
def fetch(url, timeout=25):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=timeout) as r:
        return r.read(MAX_BYTES)


def iso(t):
    return datetime.fromtimestamp(int(t), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def run_window(src, polls=None, get=fetch, clock=time.time, sleep=time.sleep):
    polls = polls or src.polls
    w, start = Window(src), clock()
    for k in range(polls):
        wait = start + k * src.every - clock()
        if wait > 0:
            sleep(wait)
        for attempt in (0, 1):
            try:
                try:
                    body = get(src.url)
                except Exception:                    # noqa: BLE001  any network fault; its text is not shown
                    raise BadRead("no answer") from None
                _, reps = src.parse(body, clock(), src)
                w.add(reps)
                break
            except BadRead as e:
                if attempt == 0:
                    sleep(RETRY_S)
                else:
                    w.failures[str(e)] += 1
    return w.result(start, clock(), polls)


def records(windows):
    """One record per area and hour, in the fields that the ground-level trials share. An area with no graded reading
    is `no_data`."""
    out = []
    for w in sorted(windows, key=lambda w: (w["source"], w["start"])):
        src = SOURCES[w["source"]]
        got = {c[0]: c for c in w["cells"]}
        for cell in sorted(set(area(src)[0].values())):
            c = got.get(cell)
            out.append({"source": f"ground:{src.name}", "cell": cell, "place": src.place, "time": w["start"],
                        "measure": "vehicles_at_false_point", "value": c[2] if c else None, "normal": None,
                        "devices": c[1] if c else None, "state": c[4] if c else "no_data",
                        "reason": None if c else w["reason"] or "too_few_vehicles_in_area", "rule": w["rule"],
                        "licence": w["credit"]})
    return out


SOURCES = {
    "cyprus": Source(
        name="cyprus", place="Cyprus", parse=parse_gtfs_rt, table="cyprus_stops.json",
        url="http://20.19.98.194:8328/Api/api/gtfs-realtime",
        credit="Bus positions and stops: Cyprus public transport open data (motionbuscard.org.cy, listed on Cyprus's "
               "national access point, traffic4cyprus.org.cy). Area totals calculated by Noisefloor."),
}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("window")
    a.add_argument("source", choices=sorted(SOURCES))
    a.add_argument("--out", required=True)
    a.add_argument("--polls", type=int)
    b = sub.add_parser("records")
    b.add_argument("--windows", required=True, help="folder of window files (searched with its subfolders)")
    b.add_argument("--out", required=True)
    c = sub.add_parser("stops")
    c.add_argument("source", choices=sorted(SOURCES))
    c.add_argument("--gtfs", required=True, help="folder of the operators' GTFS zips")
    o = ap.parse_args(argv)
    if o.cmd == "window":
        w = run_window(SOURCES[o.source], o.polls)
        os.makedirs(o.out, exist_ok=True)
        name = f"{w['start'].replace('-', '').replace(':', '')}.{o.source}.ground.json"
        write(os.path.join(o.out, name), json.dumps(w, ensure_ascii=False, separators=(",", ":")) + "\n")
        print(f"{name}: {w['reads_good']} of {w['reads_asked']} reads worked; failures {w['failures'] or 'none'}")
    elif o.cmd == "records":
        paths = glob.glob(os.path.join(o.windows, "**", "*.ground.json"), recursive=True)
        rows = records({(w["source"], w["start"]): w for w in
                        (json.load(open(p, encoding="utf-8")) for p in paths)}.values())
        write(o.out, json.dumps(rows, ensure_ascii=False, indent=1) + "\n")
        print(f"{len(paths)} windows, {len(rows)} records: {dict(Counter(r['state'] for r in rows))}")
    else:
        src = SOURCES[o.source]
        d = {"source": src.name, "credit": src.credit, "made_utc": iso(time.time()), **build_stops(o.gtfs)}
        write(os.path.join(ROOT, "registry", src.table), json.dumps(d, ensure_ascii=False, indent=1) + "\n")
        print(f"{sum(len(v.split()) for v in d['stops_by_area'].values())} stops in {len(d['stops_by_area'])} areas")
    return 0


if __name__ == "__main__":
    sys.exit(main())
