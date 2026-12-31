#!/usr/bin/env python3
"""opentrafficmap.py: collect OpenTrafficMap's daily captures of car messages and reduce each day. Private.

Source: data.opentrafficmap.org, one packet capture a day per message type, listed in catalog.json. A day is
Europe/Vienna time and appears one to two days later. The source states no terms (registry row opentrafficmap), so the
files and everything made from them stay on this PC and in the private archive: nothing here uploads or publishes.

Each run
  1. reads the catalogue once and lists the days not held, from the start day on. The first run sets the start day to
     the newest day listed; --since moves it back (or forward) and is remembered, so a gap is filled when the PC
     has been off.
  2. downloads at most --max-days of them, newest first, one request at a time. A broken download resumes where it
     stopped, on this run or the next. A file counts as held only when its size matches the catalogue.
  3. makes the product (tools/otm_cars.py) for up to --max-days held days that lack one.
  4. deletes a car capture KEEP_DAYS (7) days after it was downloaded and reduced, whichever is later. Only when the
     product reads back in full and agrees with its summary, the download is recorded, and the catalogue read in this
     run still lists the day at the size held. Otherwise the file stays and the run says why. Other types stay.
It stops starting work after --max-minutes. Running it again does only what is missing; a day whose capture was deleted
is not fetched again unless asked for with --day and --refetch.

If the catalogue lists another size for a held file, the run says so and keeps the file it has.

Outputs, under data/otm/ (gitignored)
  raw/<day>/<type>.pcap.gz     about 0.4-0.9 GB a day for cars
  raw/index.jsonl, raw/deleted.jsonl     each download and each deletion: source, size, SHA-256, time. Kept for good
  daily/<day>.otm-cars.parquet and .json     the product: no vehicle identifiers
  us/<day>.otm-cars-us.parquet and .json     the same for messages positioned in or near the United States
  state.json (the start day)
A run with a failure exits 1 and writes data/logs/OTM_FAILED.txt, which the next good run removes.

  python collectors/opentrafficmap.py [--types cam_car] [--max-days 3] [--max-minutes 60]
  python collectors/opentrafficmap.py --since 2026-12-01      start day, remembered
  python collectors/opentrafficmap.py --day 2026-12-29        this day only; the start day stays
  python collectors/opentrafficmap.py --day 2026-12-29 --refetch     fetch a deleted day again
  python collectors/opentrafficmap.py --dry-run               what a run would fetch
"""
import argparse
import calendar
import hashlib
import json
import os
import re
import shutil
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import otm_cars as OC  # noqa: E402

BASE = "https://data.opentrafficmap.org"
UA = "noise-floor collector (research)"
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
TYPE = re.compile(r"[a-z][a-z0-9_-]{0,39}")
PRODUCT_TYPE = "cam_car"
CHUNK = 1 << 20
TRIES, TIMEOUT = 5, 60
KEEP_DAYS = 7
KEEP_FREE = 50 * 10 ** 9                 # never fill the drive: other collectors write to it


class FetchError(Exception):
    pass


def log(msg):
    print(f"{datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ} {msg}", flush=True)


def request(url, headers=None):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA, **(headers or {})}),
                                  timeout=TIMEOUT)


def read_catalog(opener=request, base=BASE):
    """{day: {type: bytes}} from catalog.json. Its URLs aren't used: they are built from the day and type, and an entry
    whose day, type or size isn't well formed is left out."""
    with opener(f"{base}/catalog.json") as r:
        doc = json.loads(r.read(50_000_000))
    out = {}
    for d in doc["days"]:
        day = d.get("day")
        if isinstance(day, str) and DAY.fullmatch(day):
            out[day] = {t: f["bytes"] for t, f in (d.get("files") or {}).items()
                        if TYPE.fullmatch(t) and isinstance(f.get("bytes"), int) and f["bytes"] > 0}
    if not out:
        raise FetchError("the catalogue lists no days")
    return out


def raw_path(data, day, kind):
    return os.path.join(data, "raw", day, f"{kind}.pcap.gz")


def records(data, name):
    """The rows of raw/index.jsonl or raw/deleted.jsonl, oldest first."""
    path = os.path.join(data, "raw", name)
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def to_fetch(catalog, data, types, since, refetch=False):
    """[(day, type, bytes)] listed from `since` on and neither held nor deleted after use, newest day first."""
    gone = set() if refetch else {(r["day"], r["type"]) for r in records(data, "deleted.jsonl")}
    return [(day, t, catalog[day][t]) for day in sorted(catalog, reverse=True) if day >= since
            for t in types if t in catalog[day] and (day, t) not in gone and not os.path.exists(raw_path(data, day, t))]


def why_keep(data, day, catalog, now):
    """"" when the day's car capture may be deleted at Unix time `now`; else the reason to keep it (None: too young)."""
    path, daily = raw_path(data, day, PRODUCT_TYPE), os.path.join(data, "daily")
    size, made = os.path.getsize(path), json.loads(_read(OC.paths(daily, day)[1]) or "{}").get("made_at")
    if not made:
        return None                                       # not reduced yet
    ready = max(calendar.timegm(time.strptime(made, "%Y-%m-%dT%H:%M:%SZ")), os.path.getmtime(path))
    if now - ready < KEEP_DAYS * 86400:
        return None
    listed = catalog.get(day, {}).get(PRODUCT_TYPE)
    if listed != size:
        return f"the catalogue lists {listed} bytes, {size} held" if listed else "the catalogue no longer lists it"
    if not any((r["day"], r["type"], r["bytes"]) == (day, PRODUCT_TYPE, size) for r in records(data, "index.jsonl")):
        return "its download is not recorded"
    return OC.complete(daily, day)


def delete_old(data, catalog, now):
    """Delete the car captures that why_keep clears, each recorded first."""
    raw = os.path.join(data, "raw")
    for day in sorted(d for d in os.listdir(raw) if DAY.fullmatch(d)) if os.path.isdir(raw) else []:
        path = raw_path(data, day, PRODUCT_TYPE)
        if not os.path.exists(path):
            continue
        why = why_keep(data, day, catalog, now)
        if why:
            log(f"note: {day} {PRODUCT_TYPE} is past {KEEP_DAYS} days and stays: {why}")
        if why != "":
            continue
        entry = [r for r in records(data, "index.jsonl") if (r["day"], r["type"]) == (day, PRODUCT_TYPE)][-1]
        with open(os.path.join(raw, "deleted.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps({**entry, "deleted_at": f"{datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ}",
                                "product": OC.VERSION}) + "\n")
        os.remove(path)
        if not os.listdir(os.path.dirname(path)):
            os.rmdir(os.path.dirname(path))
        log(f"{day} {PRODUCT_TYPE}: capture deleted, its table is complete")


def changed(catalog, data, types):
    """[(day, type, held size, listed size)] for held files whose size is no longer the one listed."""
    out = []
    for day, files in sorted(catalog.items()):
        for t in types:
            p = raw_path(data, day, t)
            if t in files and os.path.exists(p) and os.path.getsize(p) != files[t]:
                out.append((day, t, os.path.getsize(p), files[t]))
    return out


def _size(path):
    return os.path.getsize(path) if os.path.exists(path) else 0


def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def download(url, dest, size, deadline, opener=request, sleep=time.sleep):
    """Fetch url to dest, resuming dest.part. The part is only ever continued from the same version of the file
    (If-Range on the server's Last-Modified), and becomes dest only at exactly `size` bytes."""
    part, tag = dest + ".part", dest + ".part.version"
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    why = ""
    for attempt in range(TRIES):
        if attempt:
            sleep(min(60, 5 * 2 ** attempt))
        have, version = _size(part), _read(tag)
        if have and (have > size or not version):
            os.remove(part)                               # can't be continued safely
            have = 0
        if have < size:
            try:
                with opener(url, {"Range": f"bytes={have}-", "If-Range": version} if have else {}) as r:
                    if have and r.status != 206:
                        have = 0                          # the file changed at the source: start again
                    if have and not (r.headers.get("Content-Range") or "").startswith(f"bytes {have}-"):
                        raise FetchError("the server resumed at another place")
                    if not have:
                        with open(tag, "w", encoding="utf-8") as f:
                            f.write(r.headers.get("Last-Modified") or "")
                    with open(part, "ab" if have else "wb") as f:
                        while True:
                            if time.monotonic() > deadline:
                                raise TimeoutError
                            b = r.read(CHUNK)
                            if not b:
                                break
                            f.write(b)
            except TimeoutError:
                if time.monotonic() > deadline:
                    raise FetchError(f"out of time at {_size(part)} of {size} bytes; the next run resumes") from None
                why = "timed out"
                continue
            except urllib.error.HTTPError as ex:
                why = f"HTTP {ex.code}"
                if ex.code in (400, 401, 403, 404, 410, 451):
                    raise FetchError(why) from ex         # asking again won't help
                continue
            except (OSError, FetchError) as ex:           # URLError, reset connections
                why = f"{ex.__class__.__name__}: {ex}"
                continue
            except Exception as ex:                       # http.client.IncompleteRead and its kin
                why = f"{ex.__class__.__name__}: {ex}"
                continue
        if _size(part) == size:
            os.replace(part, dest)
            os.remove(tag)
            return
        why = f"{_size(part)} bytes, the catalogue lists {size}"
    raise FetchError(f"{why} (after {TRIES} tries)")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(CHUNK), b""):
            h.update(b)
    return h.hexdigest()


def start_day(data, catalog, since=None):
    """The day collection starts from: --since when given (and remembered), else the remembered one, else the newest."""
    path = os.path.join(data, "state.json")
    held = None
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            held = json.load(f)["since"]
    day = since or held or max(catalog)
    if day != held:
        os.makedirs(data, exist_ok=True)
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            json.dump({"since": day}, f)
        os.replace(path + ".tmp", path)
    return day


def to_build(data):
    """Held days without a product in the current version, newest first."""
    raw = os.path.join(data, "raw")
    days = [d for d in os.listdir(raw) if DAY.fullmatch(d)] if os.path.isdir(raw) else []
    return [d for d in sorted(days, reverse=True)
            if os.path.exists(raw_path(data, d, PRODUCT_TYPE)) and not OC.done(os.path.join(data, "daily"), d)]


def run(data, types, since=None, day=None, max_days=3, max_minutes=60, dry_run=False, refetch=False,
        now=None, opener=request, base=BASE):
    """One run; returns the list of problems."""
    deadline = time.monotonic() + max_minutes * 60
    problems = []
    catalog = {}
    try:
        catalog = read_catalog(opener, base)
        log(f"catalogue: {len(catalog)} days, newest {max(catalog)}")
        if day and day not in catalog:
            problems.append(f"{day} is not in the catalogue")
    except Exception as ex:                               # held days can still be reduced
        problems.append(f"catalogue: {ex.__class__.__name__}: {ex}")
    todo = []
    if catalog:
        if day:
            todo = [x for x in to_fetch(catalog, data, types, day, refetch) if x[0] == day]
        elif dry_run:
            state = os.path.join(data, "state.json")
            floor = since or (json.loads(_read(state))["since"] if os.path.exists(state) else max(catalog))
            todo = to_fetch(catalog, data, types, floor)
        else:
            todo = to_fetch(catalog, data, types, start_day(data, catalog, since))
        for d, t, a, b in changed(catalog, data, types):
            log(f"note: {d} {t} is {a} bytes here and {b} in the catalogue now; the held file is kept")
    pick = sorted({d for d, _, _ in todo}, reverse=True)[:max_days]
    log(f"{len(todo)} file(s) not held; this run takes {', '.join(pick) or 'none'}")
    if dry_run:
        return problems
    for d, t, size in (x for x in todo if x[0] in pick):
        if time.monotonic() > deadline:
            log("time is up; the rest waits for the next run")
            break
        dest = raw_path(data, d, t)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        if shutil.disk_usage(os.path.dirname(dest)).free - size < KEEP_FREE:
            problems.append(f"{d} {t}: under {KEEP_FREE // 10 ** 9} GB would be left on the drive")
            break
        url, t0 = f"{base}/export/{d}/{t}.pcap.gz", time.monotonic()
        try:
            download(url, dest, size, deadline, opener)
        except FetchError as ex:
            problems.append(f"{d} {t}: {ex}")
            continue
        with open(os.path.join(data, "raw", "index.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps({"day": d, "type": t, "url": url, "bytes": size, "sha256": sha256(dest),
                                "fetched_at": f"{datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ}"}) + "\n")
        log(f"{d} {t}: {size / 1e6:.0f} MB in {time.monotonic() - t0:.0f} s")
    for d in ([day] if day in to_build(data) else [] if day else to_build(data)[:max_days]):
        if time.monotonic() > deadline:
            log("time is up; the rest waits for the next run")
            break
        t0 = time.monotonic()
        try:
            s = OC.build(raw_path(data, d, PRODUCT_TYPE), d, os.path.join(data, "daily"))
        except (OC.CaptureError, OSError) as ex:
            problems.append(f"{d} product: {ex}")
            continue
        log(f"{d}: {s['decoded']} of {s['packets']} packets decoded, {s['distinct']} distinct messages, {s['rows']} rows "
            f"({s['cells']} cells, {s['hours']} hours), {s['n_30m']} at 30 m or worse, {s['snaps']} snaps, "
            f"{time.monotonic() - t0:.0f} s")
    if catalog:                                           # never on a run that couldn't read what the source holds
        delete_old(data, catalog, time.time() if now is None else now)
    return problems


def day_arg(s):
    if not DAY.fullmatch(s):
        raise argparse.ArgumentTypeError("YYYY-MM-DD")
    datetime.strptime(s, "%Y-%m-%d")
    return s


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--types", default=PRODUCT_TYPE, help="comma-separated message types (default cam_car)")
    ap.add_argument("--since", type=day_arg, help="collect from this day on, and remember it")
    ap.add_argument("--day", type=day_arg, help="this day only")
    ap.add_argument("--refetch", action="store_true", help="with --day: fetch it again after its capture was deleted")
    ap.add_argument("--max-days", type=int, default=3)
    ap.add_argument("--max-minutes", type=float, default=60)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--data", default=os.path.join(ROOT, "data", "otm"))
    a = ap.parse_args(argv)
    if a.refetch and not a.day:
        ap.error("--refetch needs --day")
    types = [t for t in a.types.split(",") if t]
    if not types or not all(TYPE.fullmatch(t) for t in types):
        ap.error("--types: names as the catalogue gives them, comma-separated")
    print(f"=== opentrafficmap {datetime.now(timezone.utc):%Y-%m-%dT%H:%MZ}", flush=True)
    problems = run(a.data, types, a.since, a.day, a.max_days, a.max_minutes, a.dry_run, a.refetch)
    for p in problems:
        log(f"FAILED {p}")
    if not a.dry_run:
        flag = os.path.join(os.path.dirname(os.path.abspath(a.data)), "logs", "OTM_FAILED.txt")
        if problems:
            os.makedirs(os.path.dirname(flag), exist_ok=True)
            with open(flag, "w", encoding="utf-8") as f:
                f.write(f"{datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ} OpenTrafficMap run failed:\n"
                        + "\n".join(problems) + "\n")
        elif os.path.exists(flag):
            os.remove(flag)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
