#!/usr/bin/env python3
"""transit_gnss.py: signs of lost GPS on buses and trams in Gdansk and Gdynia, as city totals.

  python tools/transit_gnss.py window --out DIR                 # read Gdansk once a minute for ten minutes
  python tools/transit_gnss.py window --feed gdansk --feed gdynia --out DIR   # both cities side by side
  python tools/transit_gnss.py window --out DIR --polls 3       # a shorter window, for a quick look
  python tools/transit_gnss.py records --windows DIR --out FILE # grade every stored window by the rule

Gdansk: the city's open position file (gpsPositions, version 2) gives each vehicle's position, the time it was made and
a GPS quality code: 0 no signal, 1 too few satellites for a 2D fix, 2 a 2D fix, 3 a 3D fix.
Gdynia: the city's open position file (gdynia-vehiclePositions) gives each vehicle's position. One time covers the whole
file and it has no quality code, so it shows only positions that stop changing, vehicles that vanish and false places.
It comes from a separate system beside Gdansk, so it helps tell interference from a fault in Gdansk's own system.

`window` writes one file a city, <start>.<city>.transit.json, with counts for the whole window and for areas of about
36 sq km (H3 resolution 6). `records` compares each window with the same hour on earlier days and writes one record a window.

Rule 0.1 for Gdansk (docs/validation/transit-gnss.md):
  1. A window has ten reads, one minute apart. A read fails when the file is missing, unreadable, more than 2 minutes
     old, the same as the one before, or lacks its usual fields. Fewer than six good reads make the window `no_data`.
  2. Active vehicles are those whose position was made in the last 2 minutes. Fewer than ten make it `no_data`.
  3. The measure is the share of active vehicles with quality 0, 1 or 2: the middle value of the good reads.
  4. The normal value is the lower quartile of the same UTC hour over the previous 28 days. Fewer than ten such days
     make the window `no_data`.
  5. `degraded`: the share is at least 5% and three times the normal value, with at least five vehicles in at least
     three places. A vehicle with no position counts by its route in place of its area.
  6. `spoofed`: three or more vehicles report one place outside the service area, or jump by the same distance and
     direction, more than 5 km. Either must last for two or more reads. This needs no normal value.
  7. Any other window is `normal`, which says only that the vehicles kept their fix.
Rule 0.1 for Gdynia: points 1, 2, 6 and 7 are the same. The measure is the share of vehicles at exactly the same
coordinates as one read earlier. Its normal value is the median of the same UTC hour, with ten days needed. It is
`degraded` when the share is at least 25 points above normal, with at least ten such vehicles in at least three areas.
A share of 95% or more means the file itself stopped changing, which is `no_data`.
Quality codes are counted before positions are checked, because a vehicle with no fix is usually listed at 0, 0.
Positions at zero, missing, or with their leading digits cut off are never used as places.

Privacy: vehicle, trip and route numbers are used in memory during one window and are never written or printed. The
log shows how many reads worked and no readings.

One request at a time to each city. A failed read is retried once after 30 seconds and then counted as missing.
"""
import argparse
import glob
import json
import math
import os
import sys
import threading
import time
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from statistics import median

import h3

UA = "read-only research script, one request a minute"
SCHEMA = "noisefloor-transit-window/1"
RULE = "0.1"
CELL = "841f725ffffffff"     # the H3 resolution 4 cell that holds both cities

POLLS, EVERY_S, RETRY_S = 10, 60, 30
OLD_S = 120                  # a file, or one vehicle's position, older than this is not current
MIN_POLLS, MIN_VEHICLES = 6, 10
LOW_SHARE, LOW_VEHICLES, LOW_PLACES, LOW_TIMES = 5.0, 5, 3, 3.0
NORMAL_DAYS, NORMAL_MIN = 28, 10
FAR_KM, SAME_PLACE_KM, SAME_JUMP_KM, SPOOF_VEHICLES, SPOOF_POLLS = 5.0, 2.0, 1.0, 3, 2
JUMP_KMH = 200               # a faster move than this between two reads is a jump, not a drive
STILL_POINTS, STILL_VEHICLES, STILL_ALL = 25.0, 10, 95.0
AREA_RES = 6
# The H3 resolution 6 cells that hold a stop in each city's published timetable (31 Dec 2026).
FEEDS = {
    "gdansk": {
        "url": "https://ckan2.multimediagdansk.pl/gpsPositions?v=2", "place": "Gdansk, Poland",
        "measure": "share_below_3d_fix_pct", "value": "low_share_pct",
        "credit": ("Vehicle positions: Zarząd Transportu Miejskiego w Gdańsku, Otwarte dane ZTM w Gdańsku "
                   "(ckan.multimediagdansk.pl), CC BY. City totals calculated by Noisefloor."),
        "stops": """861f09b27ffffff 861f7248fffffff 861f09b37ffffff 861f7249fffffff 861f72487ffffff 861f72497ffffff
861f724b7ffffff 861f0986fffffff 861f09b17ffffff 861f09b2fffffff 861f724d7ffffff 861f09b1fffffff 861f724a7ffffff
861f7259fffffff 861f724afffffff 861f724dfffffff 861f09b67ffffff 861f09b77ffffff 861f0994fffffff 861f09b47ffffff
861f09b07ffffff 861f09867ffffff 861f09847ffffff"""},
    "gdynia": {
        "url": "https://api.zdiz.gdynia.pl/pt/gdynia-vehiclePositions", "place": "Gdynia, Poland",
        "measure": "share_position_unchanged_pct", "value": "still_share_pct",
        "credit": ("Vehicle positions: Otwarte Dane Gdynia (otwartedane.gdynia.pl), CC BY. "
                   "City totals calculated by Noisefloor."),
        "stops": """861f7258fffffff 861f725afffffff 861f725a7ffffff 861f724a7ffffff 861f7259fffffff 861f72587ffffff
861f72517ffffff 861f0996fffffff 861f72437ffffff 861f72487ffffff 861f724b7ffffff 861f72597ffffff 861f0d25fffffff
861f724afffffff 861f72417ffffff 861f09867ffffff 861f0994fffffff 861f09967ffffff 861f0d257ffffff 861f0d2cfffffff
861f72507ffffff 861f7251fffffff 861f0d24fffffff"""},
}
# each city's cells and the ring of cells around them
SERVICE = {f: {n for c in v["stops"].split() for n in h3.grid_disk(c, 1)} for f, v in FEEDS.items()}


def source(feed):
    return f"transit:{feed}"


class BadRead(RuntimeError):
    """A read that cannot be used. The message is one of a few fixed words, so it is safe to print and store."""


# ---------- one read ----------
def fetch(feed="gdansk", timeout=25):
    ask = urllib.request.Request(FEEDS[feed]["url"], headers={"User-Agent": UA})
    with urllib.request.urlopen(ask, timeout=timeout) as r:
        return r.read()


def ts(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except (ValueError, OverflowError):
        return None


def number(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None


def position(la, lo):
    """(lat, lon), or None for a damaged pair: missing, zero, out of range, or a Gdansk coordinate that has lost its
    leading digit (4.36 for 54.36, 8.60 for 18.60)."""
    la, lo = number(la), number(lo)
    if la is None or lo is None or abs(la) < 1 or abs(lo) < 1 or abs(la) > 90 or abs(lo) > 180:
        return None
    if 4.0 <= la < 5.0 or 8.2 <= lo < 9.1:
        return None
    return la, lo


def gdansk_rows(doc):
    """(file time, rows, a function that turns one row into (id, time, quality, lat, lon, route) or raises)."""
    def row(v):
        q, g = v["gpsQuality"], ts(v["generated"])
        if g is None or q not in (0, 1, 2, 3) or isinstance(q, bool):
            raise ValueError
        return v["vehicleId"], g, q, v["lat"], v["lon"], v.get("routeShortName")
    return ts(doc["lastUpdate"]), doc["vehicles"], row


def gdynia_rows(doc):
    """As gdansk_rows. There is no quality code, so quality is None."""
    def row(e):
        v = e["vehicle"]
        return (v["vehicle"]["id"], float(v["timestamp"]), None, v["position"]["latitude"], v["position"]["longitude"],
                (v.get("trip") or {}).get("route_id"))
    return float(doc["header"]["timestamp"]), doc["entity"], row


ROWS = {"gdansk": gdansk_rows, "gdynia": gdynia_rows}


def parse(body, now, last=None, feed="gdansk"):
    """(file time, [vehicle]) from one read. A vehicle is (id, quality, position or None, route, seconds old)."""
    try:
        t, rows, read = ROWS[feed](json.loads(body))
    except (ValueError, KeyError, TypeError):
        raise BadRead("unreadable")
    if not isinstance(rows, list) or t is None:
        raise BadRead("unreadable")
    if abs(now - t) > OLD_S:
        raise BadRead("old file")
    if last is not None and t <= last:
        raise BadRead("same file")
    if not rows:
        raise BadRead("no vehicles")
    newest = {}
    bad = 0
    for v in rows:
        try:
            i, g, q, la, lo, route = read(v)
        except (KeyError, TypeError, ValueError, AttributeError):
            bad += 1
            continue
        if i not in newest or g > newest[i][0]:
            newest[i] = (g, q, position(la, lo), route)
    if bad > 0.2 * len(rows):
        raise BadRead("fields changed")
    return t, [(i, q, p, r, t - g) for i, (g, q, p, r) in newest.items()]


# ---------- one window ----------
def offset(a, b):
    """(km east, km north) from a to b."""
    return (6371 * math.radians(b[1] - a[1]) * math.cos(math.radians((a[0] + b[0]) / 2)),
            6371 * math.radians(b[0] - a[0]))


def largest_group(points, km):
    """The most points lying within `km` of any one of them. Points are (x, y) in km."""
    return max((sum(math.hypot(x - a, y - b) <= km for a, b in points) for x, y in points), default=0)


class Window:
    """Adds reads one at a time. Vehicle and route numbers live only in this object."""

    def __init__(self, feed="gdansk"):
        self.feed, self.service, self.before = feed, SERVICE[feed], None
        self.reads, self.failures, self.quality = [], Counter(), Counter()
        self.last_good, self.jumps = {}, {}
        self.areas = defaultdict(lambda: [0, 0])

    def fail(self, why):
        self.failures[why] += 1

    def add(self, t, vehicles):
        active = [v for v in vehicles if abs(v[4]) <= OLD_S]
        places, routes, away, damaged, low = set(), set(), [], 0, 0
        for i, q, p, route, _ in active:
            self.quality[q] += 1
            lost = q is not None and q < 3
            damaged += p is None
            before = self.last_good.get(i)
            if lost:
                low += 1
                at = p if p and h3.latlng_to_cell(*p, AREA_RES) in self.service else before and before[1]
                if at:
                    places.add(h3.latlng_to_cell(*at, AREA_RES))
                else:
                    routes.add(route)
            if p is None:
                continue
            cell = h3.latlng_to_cell(*p, AREA_RES)
            if cell in self.service:
                self.areas[cell][0] += 1
                self.areas[cell][1] += lost
            else:
                away.append(p)
            if before:
                d = offset(before[1], p)
                km = math.hypot(*d)
                if i in self.jumps:                                # still displaced by about the same amount?
                    e = self.jumps[i]
                    e[1] += math.hypot(d[0] - e[0][0], d[1] - e[0][1]) <= SAME_PLACE_KM
                elif km > FAR_KM and km / max(t - before[0], 1) * 3600 > JUMP_KMH:
                    self.jumps[i] = [d, 1]                         # last_good stays at the place it jumped from
            if cell in self.service and q in (3, None) and i not in self.jumps:
                self.last_good[i] = (t, p)
        here = {v[0]: v[2] for v in active}
        both = [i for i in here if self.before and i in self.before and here[i] and self.before[i]]
        still = [here[i] for i in both if here[i] == self.before[i]]
        gone = len(self.before.keys() - here.keys()) if self.before is not None else None
        self.before = here
        xy = [offset((54.36, 18.6), p) for p in away]
        self.reads.append({"active": len(active), "late": len(vehicles) - len(active), "low": low,
                           "share": 100 * low / len(active) if active else 0.0, "places": len(places) + len(routes),
                           "damaged": damaged, "away": len(away), "away_together": largest_group(xy, SAME_PLACE_KM),
                           "still": len(still), "still_share": 100 * len(still) / len(both) if both else None,
                           "still_areas": len({h3.latlng_to_cell(*p, AREA_RES) for p in still}), "gone": gone})

    def result(self, start, end, asked):
        R = self.reads

        jumps = [d for d, n in self.jumps.values() if n >= SPOOF_POLLS]

        def mid(k, rows=R):
            return round(median(r[k] for r in rows), 2) if rows else None
        pairs = [r for r in R if r["still_share"] is not None]        # reads that can be set against the one before
        coded = R if self.feed == "gdansk" else []                    # only Gdansk states quality
        return {"schema": SCHEMA, "rule": RULE, "source": source(self.feed), "place": FEEDS[self.feed]["place"],
                "cell": CELL,
                "start": iso(start), "end": iso(end), "reads_asked": asked, "reads_good": len(R),
                "failures": dict(sorted(self.failures.items())),
                "vehicles": mid("active"), "low_share_pct": mid("share", coded), "low_vehicles": mid("low", coded),
                "low_places": mid("places", coded), "late_vehicles": mid("late"), "damaged_positions": mid("damaged"),
                "quality_totals": {str(q): self.quality.get(q, 0) for q in range(4)} if self.feed == "gdansk" else None,
                "still_share_pct": mid("still_share", pairs), "still_vehicles": mid("still", pairs),
                "still_areas": mid("still_areas", pairs), "gone_vehicles": mid("gone", pairs),
                "away_vehicles": mid("away"),
                "away_together_reads": sum(r["away_together"] >= SPOOF_VEHICLES for r in R),
                "away_together_most": max((r["away_together"] for r in R), default=0),
                "jumped": len(jumps), "jumped_together": largest_group(jumps, SAME_JUMP_KM),
                "share_by_read": [round(r["share"], 2) for r in coded],
                "still_by_read": [round(r["still_share"], 2) for r in pairs],
                "areas": [[c, n, low] for c, (n, low) in sorted(self.areas.items())],
                "credit": FEEDS[self.feed]["credit"]}


def iso(t):
    return datetime.fromtimestamp(int(t), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def run_window(polls=POLLS, every=EVERY_S, get=None, clock=time.time, sleep=time.sleep, feed="gdansk"):
    get = get or (lambda: fetch(feed))
    w, start, last = Window(feed), clock(), None
    for k in range(polls):
        wait = start + k * every - clock()
        if wait > 0:
            sleep(wait)
        for attempt in (0, 1):
            try:
                try:
                    body = get()
                except OSError:                                    # URLError, timeouts and resets are all OSError
                    raise BadRead("no answer")
                last, vehicles = parse(body, clock(), last, feed)
                w.add(last, vehicles)
                break
            except BadRead as e:
                if attempt == 0:
                    sleep(RETRY_S)
                else:
                    w.fail(str(e))
    return w.result(start, clock(), polls)


# ---------- the rule ----------
def city(w):
    return w.get("source", source("gdansk")).split(":")[1]


def judge(w, normal):
    """(state, reason) for one window. `normal` is the usual share for that hour, or None."""
    if w["reads_good"] < MIN_POLLS:
        return "no_data", "fewer than six good reads"
    if w["vehicles"] < MIN_VEHICLES:
        return "no_data", "fewer than ten active vehicles"
    if city(w) == "gdynia" and (w["still_share_pct"] is None or w["still_share_pct"] >= STILL_ALL):
        return "no_data", "the file stopped changing"
    if w["away_together_reads"] >= SPOOF_POLLS:
        return "spoofed", "vehicles share a place outside the service area"
    if w["jumped_together"] >= SPOOF_VEHICLES:
        return "spoofed", "vehicles jumped by the same distance and direction"
    if normal is None:
        return "no_data", "no normal value yet"
    if city(w) == "gdynia":
        if (w["still_share_pct"] >= normal + STILL_POINTS and w["still_vehicles"] >= STILL_VEHICLES
                and w["still_areas"] >= LOW_PLACES):
            return "degraded", "many positions stopped changing in several areas"
        return "normal", "positions kept changing"
    if (w["low_share_pct"] >= LOW_SHARE and w["low_share_pct"] >= LOW_TIMES * normal
            and w["low_vehicles"] >= LOW_VEHICLES and w["low_places"] >= LOW_PLACES):
        return "degraded", "many vehicles without a 3D fix in several places"
    return "normal", "vehicles kept their fix"


def quartile(values):
    v = sorted(values)
    x = (len(v) - 1) * 0.25
    i = int(x)
    return v[i] + (v[min(i + 1, len(v) - 1)] - v[i]) * (x - i)


def normal_for(w, windows):
    """The usual value for the same city and UTC hour over the previous 28 days, one window a day, or None: the lower
    quartile for Gdansk, the median for Gdynia."""
    key = FEEDS[city(w)]["value"]
    t = datetime.fromisoformat(w["start"].replace("Z", "+00:00"))
    days = {}
    for o in windows:
        u = datetime.fromisoformat(o["start"].replace("Z", "+00:00"))
        if (city(o) == city(w) and u.hour == t.hour and timedelta(0) < t.date() - u.date() <= timedelta(NORMAL_DAYS)
                and o["reads_good"] >= MIN_POLLS and o["vehicles"] >= MIN_VEHICLES
                and o.get(key) is not None):
            days.setdefault(u.date(), o[key])
    usual = median if city(w) == "gdynia" else quartile
    return round(usual(days.values()), 2) if len(days) >= NORMAL_MIN else None


def records(windows):
    windows = sorted(windows, key=lambda w: w["start"])
    out = []
    for w in windows:
        n = normal_for(w, windows)
        state, why = judge(w, n)
        f = FEEDS[city(w)]
        out.append({"source": source(city(w)), "cell": CELL, "place": f["place"], "time": w["start"],
                    "measure": f["measure"], "value": w[f["value"]], "normal": n,
                    "devices": None if w["vehicles"] is None else int(w["vehicles"]), "state": state, "reason": why,
                    "rule": RULE, "licence": f["credit"]})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("window")
    a.add_argument("--out", required=True)
    a.add_argument("--polls", type=int, default=POLLS)
    a.add_argument("--feed", action="append", choices=sorted(FEEDS), help="a city to read (repeat); default gdansk")
    b = sub.add_parser("records")
    b.add_argument("--windows", required=True, help="folder of window files (searched with its subfolders)")
    b.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "window":
        feeds, done = list(dict.fromkeys(a.feed or ["gdansk"])), {}

        def read(f):
            try:
                done[f] = run_window(a.polls, feed=f)
            except Exception as e:                       # print the kind of error only: its text could hold feed data
                print(f"{f}: window failed ({type(e).__name__})")
        threads = [threading.Thread(target=read, args=(f,)) for f in feeds]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        os.makedirs(a.out, exist_ok=True)
        for f in feeds:
            if f not in done:                                          # its thread failed and printed why
                continue
            w = done[f]
            name = f"{w['start'].replace('-', '').replace(':', '')}.{f}.transit.json"
            with open(os.path.join(a.out, name), "w", encoding="utf-8") as out:
                json.dump(w, out, ensure_ascii=False, separators=(",", ":"))
            print(f"{name}: {w['reads_good']} of {w['reads_asked']} reads worked; failures {w['failures'] or 'none'}")
        return 0 if len(done) == len(feeds) else 1
    paths = glob.glob(os.path.join(a.windows, "**", "*.transit.json"), recursive=True)
    rows = records({(city(w), w["start"]): w for w in (json.load(open(p, encoding="utf-8")) for p in paths)}.values())
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)
    print(f"{len(rows)} windows: {dict(Counter(r['state'] for r in rows))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
