#!/usr/bin/env python3
"""ground_vehicles.py: false GPS positions reported by buses in Israel, as hourly area totals.

  python tools/ground_vehicles.py day 2026-06-15 --out DIR            # one UTC day, one file an hour
  python tools/ground_vehicles.py day 2026-06-15 --out DIR --step 5   # the same day, one file every five minutes
  python tools/ground_vehicles.py month 2026-06 --out DIR [--upload]  # every ended day of a month, then one zip
  python tools/ground_vehicles.py hours --out DIR [--upload]          # one table of every hour, from the month zips

Source: the Israel Ministry of Transport real-time bus feed (SIRI), kept by Hasadna, the Public Knowledge Workshop, as
one brotli-compressed JSON file per minute (UTC): open-bus-data.hasadna.org.il/stride-siri-requester/YYYY/MM/DD/HH/mm.br
(about 200 KB). Each record gives a bus's position, the time of the report and the bus's next stop, so when the
position is false the next stop still shows roughly where the bus is.

Output <day>.ground-vehicles.json: per UTC hour a state, the buses read, the false points seen and, per H3 resolution 4
cell of the next stop, the buses and how many of them reported a false point.

Rule 0.1 (docs/validation/ground-vehicles.md):
  1. Drop reports dated more than 2 minutes after the file. Keep each bus's newest report. It is live when it is 5
     minutes old or less; an older one repeats an earlier position.
  2. A position outside the bus network (outside()) is a candidate. A false point is 5 or more buses of 2 or more
     operators within 12 km of one place.
  3. An hour is `spoofed` when a false point has 5 or more live buses of 2 or more operators. It is `no_data` when it is
     not spoofed and the file is missing, unreadable or old, no cell holds 20 buses, or more than half of all reports
     are late. Otherwise it is `not_seen`, which says only that no false point was found.
  4. A cell is listed when it holds 20 or more buses, and is `spoofed` with 5 or more false buses, 3 of them live.
The method finds where buses received false signals. It does not locate a transmitter and names no cause.

Privacy: the source files hold vehicle numbers, which are licence plates. They are used in memory to keep one report per
bus and are never written or printed, and no source file is stored. No line, trip or operator number is written either,
only how many operators a false point has. Only ended UTC days are read.

One request at a time. A file that is not there (404) is recorded as no data. Other failures are retried twice, and ten
failures in a row stop the run. Finished days, and months already on the release, are skipped, so a run can be repeated.
"""
import argparse
import csv
import http.client
import io
import json
import math
import os
import sys
import time
import zipfile
from collections import Counter
from datetime import date, datetime, timedelta, timezone

import h3

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

HOST = "open-bus-data.hasadna.org.il"
UA = "read-only research script, one request at a time"
SCHEMA = "noisefloor-ground-vehicles/1"
RULE = "0.1"
RELEASE = "ground-vehicles-data"
CREDIT = ("Bus positions: Israel Ministry of Transport real-time feed (SIRI), archived by Hasadna, the Public Knowledge "
          "Workshop (open-bus-data.hasadna.org.il). Area totals calculated by Noisefloor.")
RES = 4
FUTURE_S = 120
LIVE_S = 300
POINT_KM = 12.0
MIN_BUSES, MIN_OPERATORS = 5, 2
CELL_MIN, CELL_LIVE = 20, 3
LATE_SHARE = 0.5
FILE_AGE_S = 600
POINTS = {"Queen Alia International Airport, Amman": (31.72, 36.00),
          "Rafic Hariri International Airport, Beirut": (33.82, 35.49),
          "Cairo International Airport": (30.11, 31.40)}
CELL_FIELDS = ["cell", "buses", "false_buses", "false_buses_live", "state"]
FIRST_DAY = date(2023, 10, 1)


class Stopped(RuntimeError):
    """Ten requests in a row failed."""


# ---------- reading ----------
class Reader:
    """One connection, one request at a time, with a pause after each."""

    def __init__(self, pause=0.15, timeout=40):
        self.c, self.pause, self.timeout, self.bad, self.bytes, self.requests = None, pause, timeout, 0, 0, 0

    def once(self, method, path, headers):
        if self.c is None:
            self.c = http.client.HTTPSConnection(HOST, timeout=self.timeout)
        try:
            self.c.request(method, path, headers={"User-Agent": UA, **headers})
            r = self.c.getresponse()
            body = r.read()
            return r.status, body, dict((k.lower(), v) for k, v in r.getheaders())
        except (OSError, http.client.HTTPException):
            self.c.close()
            self.c = None
            raise

    def get(self, path, method="GET", **headers):
        """(status, body, headers); status 0 when it failed three times."""
        for a in range(3):
            try:
                s, b, h = self.once(method, path, headers)
                self.requests += 1
                self.bytes += len(b)
                time.sleep(self.pause)
                if s in (200, 206, 404):
                    self.bad = 0
                    return s, b, h
            except (OSError, http.client.HTTPException):
                pass
            self.bad += 1
            if self.bad >= 10:
                raise Stopped("ten requests in a row failed")
            time.sleep(5 * (a + 1))
        return 0, b"", {}


class RangeFile(io.RawIOBase):
    """A remote file read by byte ranges, so one member of a large zip can be read without the rest."""

    def __init__(self, reader, path, size):
        self.r, self.path, self.n, self.p = reader, path, size, 0

    def seekable(self):
        return True

    def readable(self):
        return True

    def tell(self):
        return self.p

    def seek(self, o, w=0):
        self.p = o if w == 0 else self.p + o if w == 1 else self.n + o
        return self.p

    def readinto(self, b):
        n = min(len(b), self.n - self.p)
        if n <= 0:
            return 0
        s, d, _ = self.r.get(self.path, Range=f"bytes={self.p}-{self.p + n - 1}")
        if s != 206:
            raise OSError(f"range request answered {s}")
        b[:len(d)] = d
        self.p += len(d)
        return len(d)


def parse_stops(text):
    """{stop code: H3 cell} from a GTFS stops.txt."""
    out = {}
    for r in csv.DictReader(io.StringIO(text.lstrip("\ufeff"))):
        try:
            la, lo = float(r["stop_lat"]), float(r["stop_lon"])
        except (KeyError, TypeError, ValueError):
            continue
        if 29 < la < 34 and 34 < lo < 36:
            out[r["stop_code"]] = h3.latlng_to_cell(la, lo, RES)
    return out


def load_stops(reader, day):
    """The stops table of the timetable archive nearest to `day`, looking up to 60 days either side."""
    for off in [0] + [s * k for k in (1, 2, 3, 5, 8, 13, 20, 30, 45, 60) for s in (-1, 1)]:
        d = day + timedelta(off)
        p = f"/gtfs_archive/{d:%Y/%m/%d}/israel-public-transportation.zip"
        s, _, h = reader.get(p, "HEAD")
        if s == 200 and int(h.get("content-length") or 0) > 1000:
            z = zipfile.ZipFile(io.BufferedReader(RangeFile(reader, p, int(h["content-length"])), 1 << 20))
            stops = parse_stops(z.read("stops.txt").decode("utf-8"))
            if len(stops) > 10000:
                return stops, d.isoformat()
    raise RuntimeError(f"no stops table within 60 days of {day}")


def unpack(body):
    import brotli
    try:
        import orjson
        return orjson.loads(brotli.decompress(body))
    except ImportError:
        return json.loads(brotli.decompress(body))


# ---------- one file ----------
def ts(s):
    try:
        return datetime.fromisoformat(s).timestamp()
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def km(a, b, c, d):
    x = math.radians(d - b) * math.cos(math.radians((a + c) / 2))
    return 6371 * math.hypot(x, math.radians(c - a))


def outside(la, lo):
    """Outside the area the bus network serves (straight-line limits, a few km beyond the outermost stops)."""
    return (la > 33.36 or la < 29.4 or lo > 35.93 or lo < 34.15 or (lo > 35.62 and la < 32.6)
            or (la > 33.12 and lo < 35.4))


def reports(doc, stops):
    """(file time, [report]) with one report per bus. A report is (age s, lat, lon, operator, stop cell); lat is None
    when the position is missing. The vehicle number is only the key that keeps the newest report."""
    sd = doc["Siri"]["ServiceDelivery"]
    t0 = ts(sd.get("ResponseTimestamp"))
    if t0 is None:
        raise ValueError("no file time")
    newest = {}
    for dl in (sd.get("StopMonitoringDelivery") or [])[:1]:
        for m in dl.get("MonitoredStopVisit") or []:
            j = m.get("MonitoredVehicleJourney") or {}
            t = ts(m.get("RecordedAtTime"))
            v = j.get("VehicleRef")
            if t is None or not v or t - t0 > FUTURE_S:
                continue
            if v in newest and newest[v][0] >= t:
                continue
            p = j.get("VehicleLocation") or {}
            try:
                la, lo = float(p["Latitude"]), float(p["Longitude"])
            except (KeyError, TypeError, ValueError):
                la = lo = None
            if la is not None and not la > 1:           # -1, -1 means that the position is unknown
                la = lo = None
            newest[v] = (t, la, lo, j.get("OperatorRef"), stops.get((j.get("MonitoredCall") or {}).get("StopPointRef")))
    return t0, [(t0 - t, *rest) for t, *rest in newest.values()]


def false_points(reps):
    """Clusters of outside positions: the three known points first, then the densest of what is left. Each is
    (name or None, lat, lon, [index])."""
    left = [i for i, r in enumerate(reps) if r[1] is not None and outside(r[1], r[2])]
    out = []

    def take(name, la, lo):
        nonlocal left
        got = [i for i in left if km(reps[i][1], reps[i][2], la, lo) < POINT_KM]
        if len(got) >= MIN_BUSES and len({reps[i][3] for i in got}) >= MIN_OPERATORS:
            mid = lambda k: sorted(reps[i][k] for i in got)[len(got) // 2]      # noqa: E731
            out.append((name, round(mid(1), 3), round(mid(2), 3), got))
            left = [i for i in left if i not in set(got)]
            return True
        return False

    for name, (la, lo) in POINTS.items():
        take(name, la, lo)
    while len(left) >= MIN_BUSES:
        n = {i: sum(km(reps[i][1], reps[i][2], reps[k][1], reps[k][2]) < POINT_KM for k in left) for i in left}
        for s in sorted(left, key=lambda i: -n[i]):
            if n[s] < MIN_BUSES:
                return out
            if take(None, reps[s][1], reps[s][2]):
                break
        else:
            return out
    return out


def reduce_file(doc, stops, want=None):
    """One file as a sample: state, reason, buses, false points and cells. `want` is the minute asked for (epoch s)."""
    t0, reps = reports(doc, stops)
    pts, bad = [], set()
    for name, la, lo, got in false_points(reps):
        live = [i for i in got if reps[i][0] <= LIVE_S]
        pts.append({"place": name, "lat": la, "lon": lo, "buses": len(got), "live_buses": len(live),
                    "operators": len({reps[i][3] for i in got}),
                    "live": len(live) >= MIN_BUSES and len({reps[i][3] for i in live}) >= MIN_OPERATORS})
        bad.update(got)
    cells = {}
    for i, r in enumerate(reps):
        if r[4]:
            c = cells.setdefault(r[4], [0, 0, 0])
            c[0] += 1
            if i in bad:
                c[1] += 1
                c[2] += r[0] <= LIVE_S
    listed = [[c, n, f, fl, "spoofed" if f >= MIN_BUSES and fl >= CELL_LIVE else "not_seen"]
              for c, (n, f, fl) in sorted(cells.items()) if n >= CELL_MIN]
    s = {"state": "not_seen", "reason": None, "buses": len(reps), "false_points": pts, "cells": listed}
    if want is not None and abs(t0 - want) > FILE_AGE_S:
        return {**no_data("old_file")}
    if any(p["live"] for p in pts):
        s["state"] = "spoofed"
    elif not listed:
        s.update(state="no_data", reason="too_few_buses", cells=[])
    elif sum(r[0] > LIVE_S for r in reps) > LATE_SHARE * len(reps):
        s.update(state="no_data", reason="feed_late", cells=[])
    return s


def no_data(reason):
    return {"state": "no_data", "reason": reason, "buses": None, "false_points": [], "cells": []}


# ---------- a day ----------
def hour_record(hour, samples):
    """An hour from its samples: the one with the most live buses at a false point, or else the one with most buses."""
    def rank(s):
        return (s["state"] == "spoofed", s["state"] != "no_data", sum(p["live_buses"] for p in s["false_points"]),
                s["buses"] or 0)
    best = max(samples, key=rank)
    return {"hour": hour, "state": best["state"], "reason": best["reason"], "samples": len(samples),
            "samples_with_data": sum(s["state"] != "no_data" for s in samples),
            "samples_spoofed": sum(s["state"] == "spoofed" for s in samples),
            "buses": best["buses"], "false_points": best["false_points"], "cells": best["cells"]}


def make_day(day, reader, stops, stops_day, step=60):
    hours = []
    for h in range(24):
        ss = []
        for m in range(0, 60, step):
            want = datetime(day.year, day.month, day.day, h, m, tzinfo=timezone.utc)
            s, body, _ = reader.get(f"/stride-siri-requester/{want:%Y/%m/%d/%H/%M}.br")
            if s != 200:
                ss.append(no_data("no_file" if s == 404 else "not_read"))
                continue
            try:
                ss.append(reduce_file(unpack(body), stops, want.timestamp()))
            except Exception:                           # noqa: BLE001  no detail: an error text could quote the file
                ss.append(no_data("unreadable"))
        hours.append(hour_record(f"{day}T{h:02d}:00Z", ss))
    n = Counter(x["state"] for x in hours)
    return {"schema": SCHEMA, "day": day.isoformat(), "rule": RULE, "source": "hasadna-siri", "credit": CREDIT,
            "made_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "measure": "Buses in Israel whose reported position is a false point outside the bus network, by the area "
                       "of their next stop. Shows where false signals were received, not where they were sent from.",
            "minutes_read": list(range(0, 60, step)), "stops_table": stops_day, "h3_resolution": RES,
            "hours_spoofed": n["spoofed"], "hours_not_seen": n["not_seen"], "hours_no_data": n["no_data"],
            "cell_fields": CELL_FIELDS, "hours": hours}


def write(path, text):
    with open(path + ".part", "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.replace(path + ".part", path)


def day_path(out, day):
    return os.path.join(out, f"{day}.ground-vehicles.json")


def run_days(days, out, step=60, force=False, log=print):
    os.makedirs(out, exist_ok=True)
    rd, stops, key = Reader(), None, None
    for day in days:
        p = day_path(out, day)
        if os.path.exists(p) and not force:
            continue
        if key != (day.year, day.month):                # one stops table a month
            stops, sd = load_stops(rd, day.replace(day=15) if day.replace(day=15) <= last_day() else day)
            key = (day.year, day.month)
        t, b = time.time(), rd.bytes
        d = make_day(day, rd, stops, sd, step)
        write(p, json.dumps(d, ensure_ascii=False, separators=(",", ":")) + "\n")
        log(f"{day} spoofed {d['hours_spoofed']} not_seen {d['hours_not_seen']} no_data {d['hours_no_data']} "
            f"{(rd.bytes - b) / 1e6:.1f} MB {time.time() - t:.0f} s", flush=True)
    return rd


# ---------- months and the table ----------
def last_day():
    """The newest UTC day that has ended."""
    return datetime.now(timezone.utc).date() - timedelta(days=1)


def month_days(month):
    y, m = map(int, month.split("-"))
    d, out = date(y, m, 1), []
    while d.month == m and d <= last_day():
        out.append(d)
        d += timedelta(days=1)
    return out


def make_month(month, out):
    """<month>.ground-vehicles.zip of the month's day files, with its number of days."""
    days = [d for d in month_days(month) if os.path.exists(day_path(out, d))]
    p = os.path.join(out, f"{month}.ground-vehicles.zip")
    with zipfile.ZipFile(p + ".part", "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for d in days:
            z.write(day_path(out, d), os.path.basename(day_path(out, d)))
    os.replace(p + ".part", p)
    return p, len(days)


def upload(paths):
    import release_archive as RA
    RA.ensure_release(RELEASE, "False GPS positions reported by buses in Israel, hourly area totals",
                      "Hourly counts of buses in Israel that reported a false position, by H3 resolution 4 cell. One zip "
                      "of day files per month, and one table of every hour. Made by tools/ground_vehicles.py; method "
                      f"and limits in docs/validation/ground-vehicles.md.\n\n{CREDIT}")
    for p in paths:
        RA.gh("release", "upload", RELEASE, p, "-R", RA.REPO, "--clobber")
        time.sleep(1)


def published_days(month, out):
    """How many day files the release's zip for this month holds (0 when there is none)."""
    import release_archive as RA
    name = f"{month}.ground-vehicles.zip"
    if name not in (RA.release_assets(RELEASE) or {}):
        return 0
    os.makedirs(out, exist_ok=True)
    RA.gh("release", "download", RELEASE, "-R", RA.REPO, "-p", name, "-D", out, "--clobber")
    with zipfile.ZipFile(os.path.join(out, name)) as z:
        return len(z.namelist())


HOUR_FIELDS = ["hour_utc", "state", "reason", "buses", "amman_buses", "amman_live", "beirut_buses", "beirut_live",
               "cairo_buses", "cairo_live", "other_buses", "other_live", "cells_spoofed"]


def hour_rows(day):
    names = list(POINTS)
    for h in day["hours"]:
        n = [[0, 0] for _ in range(4)]
        for p in h["false_points"]:
            k = names.index(p["place"]) if p["place"] in names else 3
            n[k][0] += p["buses"]
            n[k][1] += p["live_buses"]
        counts = [x for a in n for x in a] if h["state"] != "no_data" or h["false_points"] else [""] * 8
        yield [h["hour"], h["state"], h["reason"] or "", "" if h["buses"] is None else h["buses"], *counts,
               sum(c[4] == "spoofed" for c in h["cells"]) if h["state"] != "no_data" else ""]


def make_hours(out):
    """ground-vehicles-hours.csv from every month zip in `out`."""
    rows = []
    for f in sorted(os.listdir(out)):
        if f.endswith(".ground-vehicles.zip"):
            with zipfile.ZipFile(os.path.join(out, f)) as z:
                for n in sorted(z.namelist()):
                    rows += hour_rows(json.loads(z.read(n)))
    b = io.StringIO()
    w = csv.writer(b, lineterminator="\n")
    w.writerow(HOUR_FIELDS)
    w.writerows(rows)
    p = os.path.join(out, "ground-vehicles-hours.csv")
    write(p, b.getvalue())
    return p, rows


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("day")
    a.add_argument("days", nargs="+", help="YYYY-MM-DD or START:END")
    a.add_argument("--step", type=int, default=60, choices=[5, 10, 15, 20, 30, 60])
    b = sub.add_parser("month")
    b.add_argument("months", nargs="+", help="YYYY-MM")
    c = sub.add_parser("hours")
    for x in (a, b, c):
        x.add_argument("--out", required=True)
        x.add_argument("--force", action="store_true", help="remake what is already there")
    for x in (b, c):
        x.add_argument("--upload", action="store_true")
    o = ap.parse_args()
    if o.cmd == "day":
        days = []
        for s in o.days:
            x, _, y = s.partition(":")
            x, y = date.fromisoformat(x), date.fromisoformat(y or x)
            days += [x + timedelta(i) for i in range((y - x).days + 1)]
        if any(d > last_day() for d in days):
            raise SystemExit("only ended UTC days can be read")
        run_days(days, o.out, o.step, o.force)
    elif o.cmd == "month":
        for m in o.months:
            want = len(month_days(m))
            if o.upload and not o.force and published_days(m, o.out) >= want:
                print(m, "already published", want, "days", flush=True)
                continue
            rd = run_days(month_days(m), o.out, 60, o.force)
            p, n = make_month(m, o.out)
            print(m, n, "days", rd.requests, "requests", round(rd.bytes / 1e6), "MB", os.path.getsize(p), "bytes", flush=True)
            if o.upload:
                upload([p])
    else:
        if o.upload:
            import release_archive as RA
            os.makedirs(o.out, exist_ok=True)
            RA.gh("release", "download", RELEASE, "-R", RA.REPO, "-p", "*.ground-vehicles.zip", "-D", o.out, "--clobber")
        p, rows = make_hours(o.out)
        print(len(rows), "hours", dict(Counter(r[1] for r in rows)), flush=True)
        if o.upload:
            upload([p])


if __name__ == "__main__":
    try:
        main()
    except Stopped as e:
        print("STOPPED:", e, flush=True)
        sys.exit(2)
