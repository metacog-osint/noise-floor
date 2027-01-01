#!/usr/bin/env python3
"""rtgms.py: Poland's RTGMS interference monitoring stations, as daily readings for each station.

  python tools/rtgms.py stations --out DIR                         # the station table, with each station's area
  python tools/rtgms.py daily --out DIR                            # daily receiver measures, every station and year
  python tools/rtgms.py alarms --out DIR --start 2025-06-01        # per-minute spectrum alarm levels, a station-day at a time
  python tools/rtgms.py detail --out DIR --site BRWO --date 2026-01-27   # one station-day of receiver detail
  python tools/rtgms.py records --data DIR --out FILE              # every station-day graded by the rule
  python tools/rtgms.py update --out DIR                           # the daily step: newest days, then every grade

RTGMS (rtgms.pl) is run with Poland's Head Office of Geodesy and Cartography (GUGiK) and the National Institute of
Telecommunications. It has 37 fixed stations. Each station page gives:
  * daily receiver measures for a year: the share of expected observations received, missing epochs, cycle slips and
    multipath (`/api/medium/...`), from 27 September 2025;
  * a spectrum monitor's alarm level for each minute of a day and each band, L1, L2, L5 and E6 (`/api/low/anritsu`):
    0 no disturbances, 1 possible disturbances, 2 disturbances, empty for no data. 24 stations have one;
  * receiver detail for one day at one-minute steps: satellites tracked, DOP and position error (`/api/high/...`).
The service's days and minutes are Polish local time. `alarms` keeps them as given and stores the UTC offset of each day.
Days on which the clocks change are stored like any other and are marked, because one hour of them is ambiguous.

`daily` keeps each answer as received under raw/. `alarms` stores each band's minutes as runs of one level, which loses
nothing. A station-day already stored is not asked for again, except the last three days, which may still be filling.
`update` reads the station table, the year's share of expected observations and the alarm days of the last two weeks
that are not yet stored, and writes DIR/records.jsonl again. That is about 110 requests on an ordinary day.

Rule 0.1 (docs/validation/rtgms.md). A station is one device, so a flagged station-day is a lead and never an event.
  1. Spectrum: the measure is the minutes of a local day at level 2 in any band. Fewer than 720 minutes with a level make
     the day `no_data`. Ten or more minutes at level 2 flag the day.
  2. Receiver: the measure is the share of expected observations received. Its normal value is the median of the
     station's previous 28 days with a value, and fewer than 10 such days make the day `no_data`. A value 5 points or more
     below normal flags the day.
  3. A flagged day is `network_wide` when at least half of the stations with a value for that measure are flagged the same
     day, and at least 5 are. That is a fault or an effect across the country, and it is not local interference.
  4. Any other flagged day is `degraded`. Its reason is `neighbour_agrees` when another station within 150 km is flagged
     on either measure the same day, and `alone` otherwise. A `network_wide` flag there gives no support.
  5. Any other day with a value is `normal`, which says only that this station's measure stayed near its usual level.

One request at a time, with a pause between requests. A failed request is tried once more and then counted as missing.
Twenty failures in a row stop the run.
"""
import argparse
import glob
import json
import math
import os
import sys
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from statistics import median

import h3

BASE = "https://rtgms.pl"
UA = "Noisefloor research reader (noisefloor.theintelligence.company), one request at a time"
CREDIT = ("Station readings: RTGMS (rtgms.pl), Główny Urząd Geodezji i Kartografii and Instytut Łączności. "
          "Daily grades calculated by Noisefloor.")
SCHEMA = "noisefloor-rtgms/1"
RULE = "0.1"
RES = 4
MEASURES = ("obs-ratio", "missing-epochs", "cycle-slips", "multipath")
BANDS = ("L1", "L2", "L5", "E6")
DETAIL = ("sat-num", "dop", "enu")
FIRST_YEAR = 2025
PAUSE_S, RETRY_S, STOP_AFTER = 3.0, 20, 20
REFRESH_DAYS, SAVE_EVERY, CATCH_UP_DAYS = 3, 30, 14
MIN_MINUTES, ALARM_MINUTES = 720, 10
NORMAL_DAYS, NORMAL_MIN, DROP_POINTS = 28, 10, 5.0
WIDE_SHARE, WIDE_MIN, NEAR_KM = 0.5, 5, 150.0
MAX_BYTES = 5_000_000


class Stop(RuntimeError):
    """Too many failures in a row."""


class Reader:
    """Asks the service for one answer at a time. `get` returns the parsed answer, or None after two failures."""

    def __init__(self, pause=PAUSE_S, fetch=None, sleep=time.sleep, log=print):
        self.pause, self.sleep, self.log = pause, sleep, log
        self.fetch = fetch or self._fetch
        self.asked = self.failed = self.run_failed = 0

    @staticmethod
    def _fetch(url):
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.read(MAX_BYTES)

    def get(self, path, **params):
        url = BASE + path + ("?" + urllib.parse.urlencode(params) if params else "")
        for attempt in (0, 1):
            if self.asked:
                self.sleep(self.pause if not attempt else RETRY_S)
            self.asked += 1
            try:
                out = json.loads(self.fetch(url))
                self.run_failed = 0
                return out
            except Exception as e:  # noqa: BLE001 - any failure is a missing answer
                err = type(e).__name__
        self.failed += 1
        self.run_failed += 1
        self.log(f"no answer: {path} {params.get('site', '')} {params.get('date', params.get('year', ''))} ({err})")
        if self.run_failed >= STOP_AFTER:
            raise Stop(f"{STOP_AFTER} requests in a row failed")
        return None


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".part", "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.replace(path + ".part", path)


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n"


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def utc_now():
    return datetime.now(timezone.utc)


def stamp(t=None):
    return (t or utc_now()).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---- Polish local time (EU rule: summer time from the last Sunday of March to the last Sunday of October, 01:00 UTC)

def _last_sunday(year, month):
    d = date(year, month, 31)
    return d - timedelta(days=(d.weekday() + 1) % 7)


def offset_hours(day):
    """UTC offset of Polish local time at noon on `day` (a date)."""
    return 2 if _last_sunday(day.year, 3) <= day < _last_sunday(day.year, 10) else 1


def clock_change(day):
    return day in (_last_sunday(day.year, 3), _last_sunday(day.year, 10))


def local_today(now=None):
    now = now or utc_now()
    return (now + timedelta(hours=offset_hours(now.date()))).date()


# ---- stations

def station_table(sites_map, low=(), high=()):
    out = []
    for s in sorted(sites_map, key=lambda s: s["site"]):
        lat, lon = float(s["lat"]), float(s["lon"])
        out.append({"site": s["site"], "city": s["city"], "lat": round(lat, 4), "lon": round(lon, 4),
                    "cell": h3.latlng_to_cell(lat, lon, RES), "spectrum": s["site"] in low,
                    "receiver_detail": s["site"] in high})
    return out


def read_stations(rd, out):
    m = rd.get("/api/stations/map")
    if not m:
        raise SystemExit("the station list did not answer")
    low, high = rd.get("/api/low/sites") or [], rd.get("/api/high/sites") or []
    table = {"schema": SCHEMA, "read": stamp(), "credit": CREDIT, "stations": station_table(m, low, high)}
    write(os.path.join(out, "stations.json"), dump(table))
    status = {"schema": SCHEMA, "read": stamp(), "credit": CREDIT,
              "status": [{"site": s["site"], "low": s.get("status_low"), "high": s.get("status_high"),
                          "bands": {str(b).strip(): v for b, v in s.get("alarm_pairs") or []}} for s in m]}
    write(os.path.join(out, "status", stamp().replace("-", "").replace(":", "") + ".status.json"), dump(status))
    return table


def stations(out):
    return load(os.path.join(out, "stations.json"))["stations"]


# ---- daily receiver measures

def read_daily(rd, out, sites, years, measures=MEASURES):
    got = 0
    for site in sites:
        for year in years:
            for m in measures:
                a = rd.get(f"/api/medium/{m}", site=site, mode="year", year=year)
                if a is None or "dates" not in a:
                    continue
                write(os.path.join(out, "raw", "medium", f"{site}.{m}.{year}.json"), dump({"read": stamp(), "answer": a}))
                got += 1
    return got


def daily_table(out):
    """{site: {day: {measure: value}}} from the stored answers. A value the service left empty is absent."""
    table = {}
    for p in sorted(glob.glob(os.path.join(out, "raw", "medium", "*.json"))):
        site, m, _year = os.path.basename(p).split(".")[:3]
        a = load(p)["answer"]
        for key in [k for k, v in a.items() if isinstance(v, list) and k != "dates"]:
            name = m if key == "values" else f"{m}.{key}"
            for d, v in zip(a["dates"], a[key]):
                if v is not None:
                    table.setdefault(site, {}).setdefault(d, {})[name] = v
    return table


# ---- per-minute spectrum alarm levels

def runs(levels):
    """[[first_minute, last_minute, level], ...] for every run whose level is not 0. None (no data) is level -1."""
    out, start = [], 0
    for i in range(1, len(levels) + 1):
        if i == len(levels) or levels[i] != levels[start]:
            if levels[start] != 0:
                out.append([start, i - 1, -1 if levels[start] is None else levels[start]])
            start = i
    return out


def unrun(rs, n=1440):
    levels = [0] * n
    for a, b, v in rs:
        levels[a:b + 1] = [None if v == -1 else v] * (b - a + 1)
    return levels


def reduce_alarms(answer, day):
    """One stored line for a station-day: each band's minutes as runs, and the service's own overall level."""
    z = answer["z"]
    if len(z) != 24 or any(len(r) != 60 for r in z):
        raise ValueError("not a 24 by 60 table")
    cells = answer.get("signalsByCell") or {}
    flat = [v if v in (0, 1, 2) else None for row in z for v in row]
    bands = {}
    for b in BANDS:
        lv = []
        for h in range(24):
            for m in range(60):
                v = (cells.get(f"{h}:{m}") or {}).get(b)
                lv.append(v if v in (0, 1, 2) else None)
        bands[b] = runs(lv)
    return {"date": day.isoformat(), "utc_offset_h": offset_hours(day), "clock_change": clock_change(day),
            "read": stamp(), "any": runs(flat), "bands": bands}


def alarm_path(out, site):
    return os.path.join(out, "alarms", f"{site}.jsonl")


def alarm_days(out, site):
    p, days = alarm_path(out, site), {}
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    r = json.loads(line)
                    days[r["date"]] = r
    return days


def read_alarms(rd, out, sites, start, end, today=None):
    today = today or local_today()
    end = min(end, today)
    got = 0
    for site in sites:
        have = alarm_days(out, site)
        new = {}
        d = start
        try:
            while d <= end:
                if d.isoformat() not in have or (today - d).days < REFRESH_DAYS:
                    a = rd.get("/api/low/anritsu", site=site, date=d.isoformat())
                    if a is not None:
                        try:
                            new[d.isoformat()] = reduce_alarms(a, d)
                        except (ValueError, KeyError, TypeError):
                            rd.log(f"unreadable answer: {site} {d}")
                    if len(new) >= SAVE_EVERY:
                        got += _save_alarms(out, site, have, new)
                d += timedelta(days=1)
        finally:
            got += _save_alarms(out, site, have, new)
    return got


def _save_alarms(out, site, have, new):
    n = len(new)
    if n:
        have.update(new)
        new.clear()
        write(alarm_path(out, site), "".join(dump(have[k]) for k in sorted(have)))
    return n


def alarm_minutes(rec):
    """(minutes with a level, minutes at level 1, minutes at level 2) for one stored station-day."""
    lv = unrun(rec["any"])
    return sum(v is not None for v in lv), lv.count(1), lv.count(2)


# ---- one station-day of receiver detail

def read_detail(rd, out, site, day):
    for m in DETAIL:
        a = rd.get(f"/api/high/{m}", site=site, mode="arch", win="24h", date=day.isoformat())
        if a is not None:
            write(os.path.join(out, "raw", "high", f"{site}.{day.isoformat()}.{m}.json"), dump({"read": stamp(), "answer": a}))


# ---- records

def km(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 12742.0 * math.asin(math.sqrt(h))


def grade(table, alarms):
    """{(site, day, measure): [value, normal, flagged or None for no data, reason]} by points 1 and 2 of the rule."""
    out = {}
    for site, days in alarms.items():
        for d, rec in days.items():
            n, _possible, bad = alarm_minutes(rec)
            if n < MIN_MINUTES:
                out[(site, d, "spectrum")] = [None, None, None, "too_few_minutes"]
            else:
                out[(site, d, "spectrum")] = [bad, 0, bad >= ALARM_MINUTES, None]
    for site, days in table.items():
        vals = sorted((d, v["obs-ratio"]) for d, v in days.items() if "obs-ratio" in v)
        for i, (d, v) in enumerate(vals):
            first = (date.fromisoformat(d) - timedelta(days=NORMAL_DAYS)).isoformat()
            before = [x for dd, x in vals[max(0, i - NORMAL_DAYS):i] if dd >= first]
            if len(before) < NORMAL_MIN:
                out[(site, d, "receiver")] = [v, None, None, "too_few_earlier_days"]
            else:
                normal = median(before)
                out[(site, d, "receiver")] = [v, round(normal, 1), v <= normal - DROP_POINTS, None]
    return out


MEASURE_NAME = {"spectrum": "minutes_at_disturbance_level", "receiver": "observed_of_expected_pct"}


def records(sts, table, alarms):
    """One record per station, day and measure, in the fields that the ground-level sources share."""
    g = grade(table, alarms)
    where = {s["site"]: s for s in sts}
    by_day = {}
    for (site, d, m), v in g.items():
        by_day.setdefault((d, m), {})[site] = v
    wide, flagged = set(), {}
    for (d, m), sites in by_day.items():
        graded = [s for s, v in sites.items() if v[2] is not None]
        bad = [s for s in graded if sites[s][2]]
        if len(bad) >= WIDE_MIN and len(bad) >= WIDE_SHARE * len(graded):
            wide.add((d, m))
        else:
            for s in bad:
                flagged.setdefault(d, set()).add(s)
    out = []
    for (site, d, m) in sorted(g, key=lambda k: (k[1], k[0], k[2])):
        if site not in where:
            continue
        value, normal, flag, reason = g[(site, d, m)]
        s = where[site]
        if flag is None:
            state = "no_data"
        elif not flag:
            state = "normal"
        elif (d, m) in wide:
            state, reason = "network_wide", "half_or_more_stations_flagged"
        else:
            near = [o for o in flagged.get(d, ()) if o != site and o in where
                    and km((s["lat"], s["lon"]), (where[o]["lat"], where[o]["lon"])) <= NEAR_KM]
            state, reason = "degraded", "neighbour_agrees" if near else "alone"
        out.append({"source": "ground:rtgms", "cell": s["cell"], "place": f"{s['city']}, Poland", "station": site,
                    "time": d, "measure": MEASURE_NAME[m], "value": value, "normal": normal, "devices": 1,
                    "state": state, "reason": reason, "rule": RULE, "licence": CREDIT})
    return out


def update(rd, out, today=None):
    """The daily step. Returns (receiver answers stored, alarm station-days stored, records written)."""
    today = today or local_today()
    sts = read_stations(rd, out)["stations"]
    first = today - timedelta(days=CATCH_UP_DAYS)
    n = read_daily(rd, out, [s["site"] for s in sts], sorted({first.year, today.year}), measures=("obs-ratio",))
    a = read_alarms(rd, out, [s["site"] for s in sts if s["spectrum"]], first, today, today)
    recs = records(sts, daily_table(out), load_alarms(out))
    write(os.path.join(out, "records.jsonl"), "".join(dump(x) for x in recs))
    return n, a, len(recs)


def load_alarms(out):
    return {os.path.basename(p)[:-6]: alarm_days(out, os.path.basename(p)[:-6])
            for p in sorted(glob.glob(os.path.join(out, "alarms", "*.jsonl")))}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("stations", "daily", "alarms", "detail", "update"):
        p = sub.add_parser(name)
        p.add_argument("--out", required=True)
        p.add_argument("--pause", type=float, default=PAUSE_S)
        if name in ("daily", "alarms"):
            p.add_argument("--site", action="append", help="one station code; repeat for more (default: all)")
        if name == "daily":
            p.add_argument("--year", action="append", type=int)
        if name == "alarms":
            p.add_argument("--start", required=True)
            p.add_argument("--end")
        if name == "detail":
            p.add_argument("--site", required=True)
            p.add_argument("--date", required=True)
    r = sub.add_parser("records")
    r.add_argument("--data", required=True)
    r.add_argument("--out", required=True)
    o = ap.parse_args(argv)
    if o.cmd == "records":
        recs = records(stations(o.data), daily_table(o.data), load_alarms(o.data))
        write(o.out, "".join(dump(x) for x in recs))
        print(f"{len(recs)} records")
        return 0
    rd = Reader(pause=o.pause)
    try:
        if o.cmd == "stations":
            print(f"{len(read_stations(rd, o.out)['stations'])} stations")
        elif o.cmd == "daily":
            sites = o.site or [s["site"] for s in stations(o.out)]
            years = o.year or list(range(FIRST_YEAR, local_today().year + 1))
            print(f"{read_daily(rd, o.out, sites, years)} answers stored")
        elif o.cmd == "update":
            n, a, r = update(rd, o.out)
            print(f"{n} receiver answers and {a} alarm station-days stored; {r} records")
        elif o.cmd == "alarms":
            sites = o.site or [s["site"] for s in stations(o.out) if s["spectrum"]]
            end = date.fromisoformat(o.end) if o.end else local_today()
            print(f"{read_alarms(rd, o.out, sites, date.fromisoformat(o.start), end)} station-days stored")
        else:
            read_detail(rd, o.out, o.site, date.fromisoformat(o.date))
    except Stop as e:
        print(f"stopped: {e}", file=sys.stderr)
        return 1
    finally:
        print(f"{rd.asked} requests, {rd.failed} without an answer")
    return 0


if __name__ == "__main__":
    sys.exit(main())
