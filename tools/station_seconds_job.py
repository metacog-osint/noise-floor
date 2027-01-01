#!/usr/bin/env python3
"""station_seconds_job.py: daily one-second GPS signal strengths at 40 US stations (method: tools/station_seconds.py).

Data: the NOAA CORS Network's daily RINEX 2.11 files on NOAA's public S3 bucket, about 85 MB per station and day. NOAA
keeps the one-second version for about 30 days and then replaces it with a 30-second one. The stations are in
registry/station_seconds.csv.

What one run does:
  1. For each day, it reads one station file at a time, keeps the S1, S2 and S5 strengths and deletes the raw file. A
     station with no usable file is listed as "no data" with the reason, never as quiet. It is tried again on every run
     until the day is 25 days old. So is a file that stops short of a full day; it is read again only if it changed.
  2. It scores each station's day against the 16 days before it. A day is scored again when one of those days arrives
     late.
  3. Once a week it searches the last 28 days for events that repeat at the same time of day.

Everything is stored in a PRIVATE repository (STORE), in one release per month of data, station-seconds-YYYY-MM:
  <day>.strength.<n>.zip    <station>.npz files: int16 [S1/S2/S5, satellite, second of the GPS day] in 0.01 dB-Hz. Parts
                            are only added, never replaced; where two parts hold one station, the higher number counts
  <day>.stations.json       every station's state, reason for no data, file facts and score summary
  <day>.events.csv          strict rule
  <day>.sensitive.csv       sensitive rule, for study
  <month>.missing.csv       every station-day with no data
  <day>.repeat.json         the weekly search of the 28 days that end on <day>
  run-<time>.log            what the run did, station by station

Logs of a public repository are public, so this script prints only which day it works on and how long that took. Counts,
station names and results go to the private run log. An error prints its type and place in the code, not its text.

  python tools/station_seconds_job.py                          # yesterday and the 24 days before it
  python tools/station_seconds_job.py 2027-01-01 2026-12-04:2026-12-31
  python tools/station_seconds_job.py 2026-12-30 --store some/folder   # keep the files in a folder instead

GH_TOKEN must be able to write to STORE (in Actions: the secret STATION_ARCHIVE_TOKEN).
"""
import argparse
import csv
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
import urllib.error
import urllib.request
import zipfile
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from multiprocessing import Pool

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import station_seconds as SS  # noqa: E402

STORE = "metacog-osint/noise-floor-archive"
STATIONS = os.path.join(ROOT, "registry", "station_seconds.csv")
URL = "https://noaa-cors-pds.s3.amazonaws.com/rinex/{y}/{doy:03d}/{s}/{s}{doy:03d}0.{yy:02d}o.gz"
RETRY_DAYS = 25         # a day is tried until it is this old
FULL_DAY = 86000        # seconds; a shorter file is looked at again in case NOAA completes it
SEARCH_DAYS = 28
SEARCH_EVERY = 7        # days between two searches


# ---------------------------------------------------------------- logs

class Log:
    """say() goes to the public log, note() only to the private run log."""

    def __init__(self):
        self.lines = []

    def note(self, text):
        self.lines.append(f"{datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ} {text}")

    def say(self, text):
        self.note(text)
        print(text, flush=True)


def error_place(e):
    """An exception's type and place in this repo's code. Its text could name a station, so it is left out."""
    frames = [f for f in traceback.extract_tb(e.__traceback__) if os.path.dirname(f.filename).startswith(ROOT)]
    where = " < ".join(f"{os.path.basename(f.filename)}:{f.lineno}" for f in reversed(frames))
    return f"{type(e).__name__} at {where or 'unknown place'}"


# ---------------------------------------------------------------- storage

class StoreError(Exception):
    """A storage call that failed. Its text is safe to print: the command and GitHub's status only."""


class FolderStore:
    """Releases as sub-folders of one folder (tests and local runs)."""

    def __init__(self, root):
        self.root = root

    def names(self, tag):
        d = os.path.join(self.root, tag)
        return {n: os.path.getsize(os.path.join(d, n)) for n in os.listdir(d)} if os.path.isdir(d) else {}

    def get(self, tag, names, dest):
        for n in names:
            shutil.copyfile(os.path.join(self.root, tag, n), os.path.join(dest, n))

    def put(self, tag, path):
        os.makedirs(os.path.join(self.root, tag), exist_ok=True)
        shutil.copyfile(path, os.path.join(self.root, tag, os.path.basename(path)))


class ReleaseStore:
    """Releases of a private GitHub repository, through the gh command."""

    def __init__(self, repo, waits=(5, 20, 60)):
        self.repo, self.waits = repo, waits
        self.made = set()

    def gh(self, *args, missing_ok=False):
        for wait in (*self.waits, None):
            r = subprocess.run(["gh", *args, "-R", self.repo], capture_output=True, text=True, encoding="utf-8")
            if not r.returncode:
                return r.stdout
            if missing_ok and "release not found" in (r.stderr or "").lower():
                return None
            if wait is not None:
                time.sleep(wait)
        code = re.search(r"HTTP \d{3}", r.stderr or "")
        raise StoreError(f"gh {args[0]} {args[1]} failed ({code.group() if code else 'no HTTP status'})")

    def private(self):
        """True only when GitHub says the repository is private."""
        for wait in (*self.waits, None):
            r = subprocess.run(["gh", "api", f"repos/{self.repo}", "--jq", ".private"], capture_output=True, text=True,
                               encoding="utf-8")
            if not r.returncode:
                return r.stdout.strip() == "true"
            if wait is not None:
                time.sleep(wait)
        code = re.search(r"HTTP \d{3}", r.stderr or "")
        raise StoreError(f"gh api failed ({code.group() if code else 'no HTTP status'})")

    def names(self, tag):
        out = self.gh("release", "view", tag, "--json", "assets", missing_ok=True)
        if out is None:
            return {}
        self.made.add(tag)
        return {a["name"]: a["size"] for a in json.loads(out)["assets"]}

    def get(self, tag, names, dest):
        if names:
            self.gh("release", "download", tag, "-D", dest, "--clobber", *[x for n in names for x in ("-p", n)])

    def put(self, tag, path):
        if tag not in self.made:
            self.names(tag)
        if tag not in self.made:
            self.gh("release", "create", tag, "--latest=false", "--title", tag,
                    "--notes", "One-second GPS signal strengths and scores (tools/station_seconds_job.py of "
                               "noise-floor). Source: NOAA CORS Network.")
            self.made.add(tag)
        self.gh("release", "upload", tag, path, "--clobber")


def tag_of(day):
    return f"station-seconds-{day:%Y-%m}"


# ---------------------------------------------------------------- NOAA

def url_of(station, day):
    return URL.format(y=day.year, yy=day.year % 100, doy=day.timetuple().tm_yday, s=station)


def download(url, path, etag=None, waits=(20, 20, 20), timeout=60):
    """Fetch url to path. Returns ("new", etag), ("same", etag) when it still has that etag, ("missing", None) or
    ("failed", reason)."""
    why = ""
    for wait in (*waits, None):
        head = {"User-Agent": "gnss-research/1.0"}
        if etag:
            head["If-None-Match"] = etag
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=head), timeout=timeout) as r, \
                    open(path, "wb") as f:
                shutil.copyfileobj(r, f, 1 << 20)
                size, tag = r.headers.get("Content-Length"), r.headers.get("ETag")
            if size is None or os.path.getsize(path) == int(size):
                return "new", tag
            why = "the download stopped early"
        except urllib.error.HTTPError as e:
            e.close()
            if e.code == 304:
                return "same", etag
            if e.code == 404:
                return "missing", None
            why = f"HTTP {e.code}"
        except (OSError, urllib.error.URLError) as e:
            why = type(e).__name__
        if wait is not None:
            time.sleep(wait)
    return "failed", why


def read_station(station, day, old, folder, get=download):
    """Try one station's file. Returns its new state and, when there is a better copy than before, its strengths."""
    old = old or {}
    raw = os.path.join(folder, "raw.gz")
    now = f"{datetime.now(timezone.utc):%Y-%m-%dT%H:%MZ}"
    try:
        what, detail = get(url_of(station, day), raw, old.get("etag"))
        new = {**old, "checked": now, "tries": old.get("tries", 0) + 1}
        have = old.get("state") == "collected"
        if what == "same":
            return new, None
        if what in ("missing", "failed"):
            if not have:
                new.pop("etag", None)
                new.update(state="no data", reason="not at NOAA" if what == "missing" else f"download failed: {detail}")
            return new, None
        new["etag"] = detail
        try:
            m, info = SS.read_rinex(raw, day)
            why = SS.usable(info)
        except Exception as e:      # any damaged file: gzip, text or number errors
            m, info, why = None, {}, f"unreadable: {type(e).__name__}"
        if why:
            if not have:
                new.update(state="no data", reason=why, file=info)
            return new, None
        if have and info["epochs"] <= old["file"]["epochs"]:
            return new, None
        new.pop("reason", None)
        new.pop("score", None)      # it has to be scored again
        new.update(state="collected", file=info)
        return new, m
    finally:
        if os.path.exists(raw):
            os.remove(raw)


def wants_reading(entry, day, today):
    if entry and (today - day).days > RETRY_DAYS:
        return entry.get("reason", "").startswith("download failed")    # only reached when the day is asked for
    return not entry or entry["state"] != "collected" or entry["file"]["epochs"] < FULL_DAY


# ---------------------------------------------------------------- the job

class Job:
    def __init__(self, store, stations, work, log, today=None, get=download, workers=None, deadline=None):
        self.store, self.stations, self.work, self.log = store, stations, work, log
        self.today = today or datetime.now(timezone.utc).date()
        self.get, self.deadline = get, deadline
        self.workers = workers or min(4, os.cpu_count() or 1)
        self.listing = {}           # tag -> names in the store
        self.states = {}            # day -> {station: state}

    # files
    def path(self, name):
        return os.path.join(self.work, name)

    def names(self, tag):
        if tag not in self.listing:
            self.listing[tag] = self.store.names(tag)
        return self.listing[tag]

    def put(self, tag, name, text=None):
        p = self.path(name)
        if text is not None:
            with open(p, "w", encoding="utf-8", newline="") as f:
                f.write(text)
        self.names(tag)
        self.store.put(tag, p)
        self.listing[tag][name] = os.path.getsize(p)

    def read_text(self, tag, name):
        if name not in self.names(tag):
            return None
        self.store.get(tag, [name], self.work)
        with open(self.path(name), encoding="utf-8", newline="") as f:
            return f.read()

    def load_states(self, days):
        """States of these days, one download per month."""
        by_tag = defaultdict(list)
        for d in days:
            if d not in self.states:
                by_tag[tag_of(d)].append(d)
        for tag, ds in by_tag.items():
            here = [d for d in ds if f"{d}.stations.json" in self.names(tag)]
            self.store.get(tag, [f"{d}.stations.json" for d in here], self.work)
            for d in ds:
                self.states[d] = {}
                if d in here:
                    with open(self.path(f"{d}.stations.json"), encoding="utf-8") as f:
                        self.states[d] = json.load(f)["stations"]

    def held(self, station):
        return {d for d, s in self.states.items() if s.get(station, {}).get("state") == "collected"}

    def npz(self, station, day):
        return os.path.join(self.work, str(day), f"{station}.npz")

    def fetch_strengths(self, days):
        """Put every collected station of these days in the work folder."""
        by_tag = defaultdict(list)
        for d in days:
            if any(e["state"] == "collected" and not os.path.exists(self.npz(s, d)) for s, e in self.states[d].items()):
                by_tag[tag_of(d)].append(d)
        for tag, ds in by_tag.items():
            parts = sorted((d, int(n.split(".")[2]), n) for d in ds for n in self.names(tag)
                           if re.fullmatch(rf"{d}\.strength\.\d+\.zip", n))
            for d, _, n in parts:
                self.store.get(tag, [n], self.work)
                with zipfile.ZipFile(self.path(n)) as z:
                    for member in z.namelist():
                        if not re.fullmatch(r"[a-z0-9]{4}\.npz", member):
                            raise ValueError("unexpected file in a strength part")
                        z.extract(member, os.path.join(self.work, str(d)))
                os.remove(self.path(n))

    def out_of_time(self):
        return self.deadline is not None and time.monotonic() > self.deadline

    # steps
    def collect(self, day):
        """Read the day's files that are still wanted, one at a time, and store the new strengths as one part."""
        self.load_states([day])
        states = self.states[day]
        fresh = []
        for s in self.stations:
            if not wants_reading(states.get(s), day, self.today) or self.out_of_time():
                continue
            t = time.monotonic()
            states[s], m = read_station(s, day, states.get(s), self.work, self.get)
            if m is not None:
                os.makedirs(os.path.dirname(self.npz(s, day)), exist_ok=True)
                np.savez_compressed(self.npz(s, day), M=m, info=json.dumps(states[s]["file"]))
                fresh.append(s)
            self.log.note(f"{day} {s} {states[s]['state']} {states[s].get('reason', '')} "
                          f"{time.monotonic() - t:.1f} s")
        if fresh:
            tag = tag_of(day)
            used = [int(n.split(".")[2]) for n in self.names(tag) if n.startswith(f"{day}.strength.")]
            name = f"{day}.strength.{max(used, default=0) + 1}.zip"
            with zipfile.ZipFile(self.path(name), "w", zipfile.ZIP_STORED) as z:
                for s in fresh:
                    z.write(self.npz(s, day), f"{s}.npz")
            size = os.path.getsize(self.path(name))
            self.put(tag, name)
            if self.store.names(tag).get(name) != size:
                raise StoreError("a stored part has the wrong size")
            os.remove(self.path(name))

    def save_states(self, day):
        """Write the day's stations.json."""
        doc = {"day": str(day), "time_base": "GPS day; event times are UTC", "stations": self.states[day]}
        self.put(tag_of(day), f"{day}.stations.json", json.dumps(doc, indent=1, sort_keys=True))

    def to_score(self, day, remake=False):
        """Stations whose day is not scored yet, or was scored with fewer earlier days than are held now."""
        out = []
        for s, e in sorted(self.states[day].items()):
            if e["state"] != "collected":
                continue
            n = SS.earlier_days(self.held(s), day)
            if remake or "score" not in e or n > e["score"]["earlier_days"]:
                out.append(s)
        return out

    def score(self, day, remake=False):
        before = [day - timedelta(k) for k in range(1, SS.EARLIER + 1)]
        self.load_states([day, *before])
        todo = self.to_score(day, remake)
        if not todo:
            return []
        self.fetch_strengths([d for d in [day, *before] if any(d in self.held(s) for s in todo)])
        tasks = [(s, day, self.npz(s, day), {d: self.npz(s, d) for d in before if d in self.held(s)}) for s in todo]
        if self.workers > 1 and len(tasks) > 1:
            with Pool(self.workers) as pool:
                results = pool.map(score_task, tasks, chunksize=1)
        else:
            results = [score_task(t) for t in tasks]
        for s, (strict, sensitive, summary) in zip(todo, results):
            self.states[day][s]["score"] = summary
            self.log.note(f"{day} {s} scored with {summary['earlier_days']} earlier days, "
                          f"{summary['seconds_scored']} s scored, {len(strict)} strict, {len(sensitive)} sensitive")
        for name, k in (("events", 0), ("sensitive", 1)):
            old = self.read_text(tag_of(day), f"{day}.{name}.csv")
            rows = [r for r in csv.reader(io.StringIO(old))][1:] if old else []
            rows = [r for r in rows if r[0] not in todo] + [r for x in results for r in x[k]]
            self.put(tag_of(day), f"{day}.{name}.csv", csv_text(SS.EVENT_FIELDS, sorted(rows, key=lambda r: r[:2])))
        return todo

    def missing_list(self, month):
        """Every station-day of a month with no data. Days nobody has tried yet are not in it."""
        days = [d for d in month_days(month) if f"{d}.stations.json" in self.names(tag_of(d)) or self.states.get(d)]
        self.load_states(days)
        rows = []
        for d in days:
            rows += [[d, s, "no data", e["reason"], e["tries"], d + timedelta(RETRY_DAYS)]
                     for s, e in sorted(self.states[d].items()) if e["state"] != "collected"]
        self.put(tag_of(month), f"{month:%Y-%m}.missing.csv",
                 csv_text(["gps_day", "station", "state", "reason", "tries", "tried_until"], rows))

    def last_search(self):
        """The newest day a weekly search ended on, in this month's or last month's release."""
        first = self.today.replace(day=1)
        found = [n[:10] for t in {tag_of(first), tag_of(first - timedelta(1))} for n in self.names(t)
                 if n.endswith(".repeat.json")]
        return date.fromisoformat(max(found)) if found else None

    def search(self, last):
        """Search the 28 days that end on `last` for repeat events under the strict rule."""
        days = [last - timedelta(k) for k in range(SEARCH_DAYS)][::-1]
        self.load_states(days)
        events = []
        for d in days:
            text = self.read_text(tag_of(d), f"{d}.events.csv")
            events += list(csv.DictReader(io.StringIO(text))) if text else []
        tests = 2 * len(self.stations)
        out = {}
        for s in self.stations:
            windows = {d: self.states[d][s]["score"]["windows_ok"] for d in days
                       if "score" in self.states[d].get(s, {})}
            mine = [e["start_utc"] for e in events if e["station"] == s]
            out[s] = {"days_scored": len(windows), "strict_events": len(mine),
                      **SS.repeat_search(windows, mine, tests)}
        doc = {"first_day": str(days[0]), "last_day": str(last), "rule": "strict", "tests": tests, "stations": out,
               "shared_starts": SS.shared_starts(events)}
        self.put(tag_of(last), f"{last}.repeat.json", json.dumps(doc, indent=1))

    def run(self, days, mode="both", remake=False, search="auto"):
        """Collect the days, then score them in order, then search when a week has passed."""
        months = set()
        for d in sorted(days):
            if self.out_of_time():
                self.log.say("time limit reached; the next run goes on from here")
                break
            t = time.monotonic()
            if mode != "score":
                before = json.dumps(self.states_of(d), sort_keys=True)
                self.collect(d)
                if json.dumps(self.states[d], sort_keys=True) != before:
                    self.save_states(d)
                    months.add(d.replace(day=1))
            if mode != "collect" and self.score(d, remake):
                self.save_states(d)
            self.drop_before(d - timedelta(SS.EARLIER))
            self.log.say(f"{d} done in {(time.monotonic() - t) / 60:.1f} min")
        for m in sorted(months):
            self.missing_list(m)
        if mode != "collect" and search != "no" and not self.out_of_time():
            last = max(days)
            done = self.last_search()
            if search == "yes" or done is None or (last - done).days >= SEARCH_EVERY:
                t = time.monotonic()
                self.search(last)
                self.log.say(f"weekly search done in {(time.monotonic() - t) / 60:.1f} min")

    def states_of(self, day):
        self.load_states([day])
        return self.states[day]

    def drop_before(self, day):
        """Delete strengths from the work folder that no later day of this run needs."""
        for d in [d for d in os.listdir(self.work) if re.fullmatch(r"\d{4}-\d\d-\d\d", d)]:
            if date.fromisoformat(d) < day:
                shutil.rmtree(os.path.join(self.work, d))


def _load_bins(path):
    """30-second bins of a stored day, kept beside it because up to 16 later days need them."""
    kept = path + ".bins.npy"
    if not os.path.exists(kept) or os.path.getmtime(kept) < os.path.getmtime(path):
        with np.load(path) as z:
            np.save(kept, np.stack(SS.bins(z["M"])))
    return np.load(kept)


def score_task(task):
    station, day, path, earlier = task
    with np.load(path) as z:
        m = z["M"]
    return SS.score_day(station, day, m, {d: _load_bins(p) for d, p in earlier.items()})


def csv_text(head, rows):
    f = io.StringIO()
    w = csv.writer(f, lineterminator="\n")
    w.writerow(head)
    w.writerows(rows)
    return f.getvalue()


def month_days(month):
    d = month.replace(day=1)
    while d.month == month.month:
        yield d
        d += timedelta(1)


def read_stations(path=STATIONS):
    with open(path, encoding="utf-8", newline="") as f:
        return [r["station"] for r in csv.DictReader(f)]


def parse_days(texts, today, last_day=None):
    """Days asked for, or yesterday and the days before it that are still tried. Nothing after last_day then."""
    if not texts:
        days = [today - timedelta(k) for k in range(RETRY_DAYS, 0, -1)]
        return [d for d in days if last_day is None or d <= last_day]
    out = set()
    for t in texts:
        a, _, b = t.partition(":")
        a = date.fromisoformat(a)
        b = date.fromisoformat(b) if b else a
        out.update(a + timedelta(k) for k in range((b - a).days + 1))
    if any(d >= today for d in out):
        raise SystemExit("a day must be over before its files can be read")
    return sorted(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("days", nargs="*", help="YYYY-MM-DD or START:END")
    ap.add_argument("--mode", choices=["both", "collect", "score"], default="both")
    ap.add_argument("--remake", action="store_true", help="score the days again")
    ap.add_argument("--search", choices=["auto", "yes", "no"], default="auto", help="auto: once a week")
    ap.add_argument("--last-day", type=date.fromisoformat, help="with no days given, read nothing after this day")
    ap.add_argument("--max-minutes", type=float, help="start nothing new after this time")
    ap.add_argument("--store", help="keep the files in this folder instead of the private repository")
    ap.add_argument("--stations", help="comma-separated; default: all of registry/station_seconds.csv")
    ap.add_argument("--workers", type=int)
    a = ap.parse_args(argv)
    log = Log()
    today = datetime.now(timezone.utc).date()
    days = parse_days(a.days, today, a.last_day)
    if not days:
        log.say("no days left to read")
        return 0
    store = FolderStore(a.store) if a.store else ReleaseStore(STORE)
    failed = False
    with tempfile.TemporaryDirectory() as work:
        try:
            if not a.store and not store.private():
                raise StoreError("the storage repository is not private")
            job = Job(store, a.stations.split(",") if a.stations else read_stations(), work, log, today,
                      workers=a.workers, deadline=time.monotonic() + a.max_minutes * 60 if a.max_minutes else None)
            job.run(days, a.mode, a.remake, a.search)
        except Exception as e:
            failed = True
            log.note(traceback.format_exc())
            print(f"::error::{e if isinstance(e, StoreError) else error_place(e)}", flush=True)
        try:        # the private log goes up even when the run failed
            name = f"run-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.log"
            with open(os.path.join(work, name), "w", encoding="utf-8") as f:
                f.write("\n".join(log.lines) + "\n")
            store.put(tag_of(today), os.path.join(work, name))
        except Exception as e:
            failed = True
            print(f"::error::run log not stored: {e if isinstance(e, StoreError) else error_place(e)}", flush=True)
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
