#!/usr/bin/env python3
"""rebuild_days.py: remake published days under a changed method, beside the live releases, then swap them in one step.

Run by .github/workflows/rebuild.yml, one step at a time:

  collect RUNS       bring in the artifacts of earlier runs of the workflow
  archive MONTH      zip the month's published files into release `superseded`, with their SHA-256 values, then download the
                     zip again and compare every file in it with the SHA-256 GitHub gives for the published one
  build DAYS         read each raw day once and make both table sets (pnt_daily near and carried rules). The near set is
                     kept. The carried set is the control: it must equal the published daily table. Also writes the day's
                     map and area files, and a comparison of old and new
  spoofing DAYS      remake the spoofing files of the days in SHORT_SPOOF, with the detector version of the published ones. Any other
                     day given is a control: its files, made the same way, must equal the published ones
  sbas DAYS          SBAS flags for every day, in date order (each day reads the days before it)
  analyse DAYS       anomalies, bursts and coverage files
  control DAYS       the same analyses on the published tables, compared with the published files, so that differences made
                     by later changes of the analysis code aren't blamed on the method
  stage MONTH        put the new files and the month's unchanged ones into release staging-pnt-MONTH, which no deploy reads
  check MONTH        read the staging release back: every name present, unchanged files identical, no field lost
  swap MONTHS        rename pnt-data-MONTH to superseded-pnt-MONTH and staging-pnt-MONTH to pnt-data-MONTH
  unswap MONTHS      the reverse
  report             the comparison of every day, as Markdown and CSV

No published file is deleted at any step. Each step can be run again: finished files are skipped.
"""
import argparse
import csv
import hashlib
import json
import os
import shutil
import statistics
import subprocess
import sys
import time
import zipfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import daily_job as J  # noqa: E402
from run_days import expand  # noqa: E402

BASE = os.path.join(ROOT, "data", "rebuild")
NEW = os.path.join(BASE, "new")            # the remade files, flat: <day>.<kind>
CMP = os.path.join(BASE, "compare")        # one JSON per day and step
ARCHIVE = "superseded"
REMADE = ("parquet", "hourly.parquet", "minute.parquet", "region_hourly.parquet", "summary.json", "sbas.json", "anomalies.json",
          "bursts.json", "hotspots.json", "map.json", "coverage.json")       # what depends on the reading rule
ADDED = ("unknown.parquet",)
SPOOF = ("spoof.json", "spoof-targets.json")
SHORT_SPOOF = ("2026-04-30", "2026-05-04")     # published from a read that stopped at a damaged stretch of the archive
MONTH_NOTES = {   # days whose files also changed for a reason other than the reading rule
    "2025-10": "9 to 22 October are now compared with up to 14 days before each of them. When they were first published, not "
               "all of those days existed. 9 to 13 October had no event list before.",
    "2025-11": "11 and 12 November are now compared with the 14 days just before them. They were first compared with days in October.",
    "2026-01": "1 to 14 January are now compared with days that include 31 December 2025, which was first published on 28 December 2026.",
    "2026-04": "30 April was first published from a read that stopped at a damaged part of the archive. It now holds 50,699 aircraft "
               "instead of 23,324, and its spoofing files were made again too.",
    "2026-05": "4 May was first published from a read that stopped at a damaged part of the archive. It now holds 50,326 aircraft "
               "instead of 41,078, and its spoofing files were made again too.",
    "2026-09": "22 September had no event list before, because it was made without earlier days to compare it with."}
DATA_KEYED = ("post_exposure_types", "type_counts_all", "calibration", "calibration_flags")   # keys are data, not fields
REVIEW_UNKNOWN_PCT, REVIEW_SHARE_CHANGE = 2.0, 0.10


def live_tag(month):
    return f"pnt-data-{month}"


def staging_tag(month):
    return f"staging-pnt-{month}"


def old_tag(month):
    return f"superseded-pnt-{month}"


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def release(tag):
    """The release's REST record, or None if there is none."""
    r = subprocess.run(["gh", "api", f"repos/{J.REPO}/releases/tags/{tag}"], capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        if "404" in r.stderr + r.stdout:
            return None
        raise RuntimeError(f"release {tag}: {r.stderr.strip()[:300]}")
    return json.loads(r.stdout)


def listing(tag):
    """{name: {"size", "sha256"}} for a release, or None if there is none."""
    rel = release(tag)
    if rel is None:
        return None
    out = J.gh("api", "--paginate", f"repos/{J.REPO}/releases/{rel['id']}/assets?per_page=100", "--jq",
               ".[] | [.name, .size, .digest, .state] | @json")
    got = {}
    for line in out.splitlines():
        name, size, digest, state = json.loads(line)
        if state == "uploaded":
            got[name] = {"size": size, "sha256": (digest or "").removeprefix("sha256:")}
    return got


def fetch(tag, names, folder, want):
    """Download these files of a release and check each one's SHA-256. Files already in folder with it are kept."""
    os.makedirs(folder, exist_ok=True)

    def one(n):
        p = os.path.join(folder, n)
        if not (os.path.exists(p) and sha(p) == want[n]["sha256"]):
            J.download(J.REPO, tag, n, folder, want[n]["size"])
        if sha(p) != want[n]["sha256"]:
            raise IOError(f"{tag}/{n}: SHA-256 differs from the release's")
    with ThreadPoolExecutor(8) as ex:
        list(ex.map(one, names))


def dump(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def collect(runs, only):
    """Artifacts of earlier runs of the workflow into NEW and CMP. A later run's file replaces an earlier one's."""
    os.makedirs(NEW, exist_ok=True)
    os.makedirs(CMP, exist_ok=True)
    n = Counter()
    for run in runs:
        tmp = os.path.join(BASE, "artifacts", run)
        J.gh("run", "download", run, "-R", J.REPO, "-D", tmp, *(x for p in only.split() for x in ("-p", p)))
        for folder, _, names in os.walk(tmp):
            for name in names:
                # a comparison is <step>-<day or month>.json; every other file is a day's
                dest = CMP if name.split("-")[0] in ("build", "archive", "check", "control") else NEW
                os.replace(os.path.join(folder, name), os.path.join(dest, name))
                n[os.path.basename(dest)] += 1
        shutil.rmtree(tmp)
    print(json.dumps(n))
    return True


# ------------------------------------------------------------------------------------------------------- archive

def zip_name(month, n):
    return f"pnt-data-{month}-carried-reading{'' if n == 1 else f'-{n}'}.zip"


def to_archive(live, manifests):
    """The names whose present content is in none of the month's earlier archive zips."""
    kept = {(n, h) for m in manifests for n, h in m["files"].items()}
    return sorted(n for n, a in live.items() if (n, a["sha256"]) not in kept)


def archive(month):
    live = listing(live_tag(month))
    if live is None:
        raise SystemExit(f"no release {live_tag(month)}")
    if any(not a["sha256"] for a in live.values()):
        raise SystemExit("a published file has no SHA-256 to check against")
    work = os.path.join(BASE, "archive", month)
    have = listing(ARCHIVE) or {}
    manifests, n = [], 1
    while zip_name(month, n) in have:
        m = zip_name(month, n)[:-4] + ".sha256.json"
        if m not in have:                                # an upload that stopped halfway: do this one again
            break
        fetch(ARCHIVE, [m], work, have)
        manifests.append(load(os.path.join(work, m)))
        n += 1
    todo = to_archive(live, manifests)
    if todo:
        src = os.path.join(work, "files")
        fetch(live_tag(month), todo, src, live)
        zp = os.path.join(work, zip_name(month, n))
        with zipfile.ZipFile(zp, "w", zipfile.ZIP_STORED, allowZip64=True) as z:
            for name in todo:
                z.write(os.path.join(src, name), name)
        shutil.rmtree(src)
        man = {"release": live_tag(month), "zip": os.path.basename(zp), "zip_sha256": sha(zp),
               "why": "Published files as they were before the accuracy-reading rule changed (docs/validation/reading-age.md)",
               "files": {k: live[k]["sha256"] for k in todo}}
        dump(zp[:-4] + ".sha256.json", man)
        J.gh("release", "upload", ARCHIVE, "-R", J.REPO, "--clobber", zp)
        J.gh("release", "upload", ARCHIVE, "-R", J.REPO, "--clobber", zp[:-4] + ".sha256.json")
        os.remove(zp)
        manifests.append(man)
        have = listing(ARCHIVE)
    # the check: every zip comes back from GitHub, and every file in it is hashed again
    kept = {}
    for man in manifests:
        back = os.path.join(work, "back")
        fetch(ARCHIVE, [man["zip"]], back, have)
        with zipfile.ZipFile(os.path.join(back, man["zip"])) as z:
            for name in z.namelist():
                kept.setdefault(name, set()).add(hashlib.sha256(z.read(name)).hexdigest())
        shutil.rmtree(back)
    bad = sorted(k for k, a in live.items() if a["sha256"] not in kept.get(k, ()))
    out = {"month": month, "published_files": len(live), "archived_now": len(todo), "zips": [m["zip"] for m in manifests],
           "files_checked": sum(len(v) for v in kept.values()), "bytes": sum(a["size"] for a in live.values()), "missing_or_different": bad}
    dump(os.path.join(CMP, f"archive-{month}.json"), out)
    print(json.dumps(out))
    return not bad


# --------------------------------------------------------------------------------------------------------- build

def restore_shape(day, new_map, published_map):
    """The remade map file with the published one's columns and `unknown`. Columns that later code would add to an older
    day are left out, so that the only change is the reading rule's."""
    extra = [c for c in new_map["cols"] if c not in published_map["cols"] and c != "unknown"]
    keep = [i for i, c in enumerate(new_map["cols"]) if c not in extra]
    return {**new_map, "cols": [new_map["cols"][i] for i in keep], "cells": [[c[i] for i in keep] for c in new_map["cells"]]}


def build_day(day, workers):
    import pyarrow.parquet as pq
    import export_site_data as E
    import pnt_daily as P
    import reading_age_test as T
    from validate_phase1 import in_box
    t0 = time.time()
    tag, work = live_tag(day[:7]), os.path.join(BASE, "work", day)
    pub, old, new = (os.path.join(work, k) for k in ("published", "carried", "near"))
    live = J.assets(J.REPO, tag) or {}
    if f"{day}.map.json" not in live:
        return {"day": day, "error": "not published"}
    for k in ("parquet", "summary.json", "map.json"):
        J.download(J.REPO, tag, f"{day}.{k}", pub, live[f"{day}.{k}"])
    raw = J.download_raw(day)
    if raw is None:
        return {"day": day, "error": "no adsb.lol archive"}
    try:
        P.run(day, raw, new, workers, reading="near", other_out=old)
    finally:
        shutil.rmtree(raw, ignore_errors=True)
    s0, s1, sp = load(f"{old}/{day}.summary.json"), load(f"{new}/{day}.summary.json"), load(f"{pub}/{day}.summary.json")
    if "position_loss" in sp:                     # measured from the same raw files; the rule doesn't touch it
        s1["position_loss"] = sp["position_loss"]
        dump(f"{new}/{day}.summary.json", s1)
    if f"{day}.region_hourly.parquet" not in live:
        os.remove(f"{new}/{day}.region_hourly.parquet")
    E.DAILY = new
    E.map_day(day, f"{new}/{day}.map.json")
    E.write(f"{new}/{day}.map.json", restore_shape(day, load(f"{new}/{day}.map.json"), load(f"{pub}/{day}.map.json")))
    E.hotspot_day(day, f"{new}/{day}.hotspots.json")
    published, t_old, t_new = (pq.read_table(f"{f}/{day}.parquet") for f in (pub, old, new))
    p0, j0 = T.picture(published.to_pylist(), E.DAILY_AREAS, in_box)
    p1, j1 = T.picture(t_new.to_pylist(), E.DAILY_AREAS, in_box)
    n1, nu = sum(t_new["aircraft"].to_pylist()), sum(pq.read_table(f"{new}/{day}.unknown.parquet")["unknown"].to_pylist())
    areas = load(f"{new}/{day}.hotspots.json")["regions"]
    out = {"day": day, "control_same_as_published": T.same_as_published(t_old, published),
           "same_raw_files": s1["input_sha256"] == sp["input_sha256"], "aircraft": [sp["aircraft"], s1["aircraft"]],
           "suspects": [s0["avionics_suspects"], s1["avionics_suspects"]], "published": p0, "new": p1,
           "jamming_hexes_leave": len(j0 - j1), "jamming_hexes_join": len(j1 - j0),
           "heard_aircraft_hexes": n1 + nu, "unknown_pct": T.pct(nu, n1 + nu),
           "area_unknown_pct": {k: T.pct(v["unknown"], v["unknown"] + v["aircraft_hexes"], 1) for k, v in areas.items()
                                if v["aircraft_hexes"] >= T.AREA_MIN},
           "seconds": round(time.time() - t0)}
    os.makedirs(NEW, exist_ok=True)
    for name in os.listdir(new):
        os.replace(os.path.join(new, name), os.path.join(NEW, name))
    shutil.rmtree(work)
    dump(os.path.join(CMP, f"build-{day}.json"), out)
    return {k: out.get(k) for k in ("day", "control_same_as_published", "same_raw_files", "unknown_pct", "seconds")}


def build(days, workers):
    ok = True
    for day in days:
        try:
            r = build_day(day, workers)
        except Exception as e:  # noqa: BLE001 - one bad day must not stop the others
            r = {"day": day, "error": f"{type(e).__name__}: {e}"[:300]}
        if r.get("error"):
            ok = False
            dump(os.path.join(CMP, f"build-{day}.json"), r)
        print(json.dumps(r), flush=True)
    return ok


def spoofing_day(day, workers):
    """Version 0.6.1 of the detector (the carried-over rule off), as on every published day before 14 Dec 2026."""
    import spoof_day as S
    import spoof_summary
    t0 = time.time()
    tag, work = live_tag(day[:7]), os.path.join(BASE, "work", f"spoof-{day}")
    live, names = J.assets(J.REPO, tag) or {}, [f"{day}.{k}" for k in SPOOF]
    for n in names:
        J.download(J.REPO, tag, n, os.path.join(work, "published"), live[n])
    raw = J.download_raw(day)
    if raw is None:
        return {"day": day, "error": "no adsb.lol archive"}
    keep, S.CARRY_MAX_S = S.CARRY_MAX_S, 0
    try:
        S.run(day, raw, os.path.join(work, "days"), workers, airspeed=True, v06=True)
        spoof_summary.write(os.path.join(work, "days"), day, os.path.join(work, "new"))
    finally:
        S.CARRY_MAX_S = keep
        shutil.rmtree(raw, ignore_errors=True)
    old, new = ([load(os.path.join(work, k, n)) for n in names] for k in ("published", "new"))
    if old[0]["version"] != new[0]["version"]:
        raise RuntimeError(f"published with version {old[0]['version']}, remade with {new[0]['version']}")
    for d in (old[0], new[0]):                      # cells with the same count are published in no fixed order
        d["cells"] = sorted(d["cells"], key=lambda c: (-c[1], c[0]))
    differs = sorted(k for a, b in zip(old, new) for k in a if k != "method" and a[k] != b.get(k))
    short = day in SHORT_SPOOF
    out = {"day": day, "spoofing": "remade" if short else "control", "version": new[0]["version"], "differs": differs,
           "active": [old[0]["active"], new[0]["active"]], "episodes": [old[0]["episodes"], new[0]["episodes"]],
           "aircraft_with_episodes": [old[0]["aircraft_with_episodes"], new[0]["aircraft_with_episodes"]],
           "seconds": round(time.time() - t0)}
    if short:
        os.makedirs(NEW, exist_ok=True)
        for n in names:
            os.replace(os.path.join(work, "new", n), os.path.join(NEW, n))
    elif differs:
        out["error"] = "a control day differs from the published files"
    shutil.rmtree(work)
    dump(os.path.join(CMP, f"control-spoof-{day}.json"), out)
    return out


def spoofing(days, workers):
    ok = True
    for day in days:
        try:
            r = spoofing_day(day, workers)
        except Exception as e:  # noqa: BLE001 - one bad day must not stop the others
            r = {"day": day, "error": f"{type(e).__name__}: {e}"[:300]}
        ok &= not r.get("error")
        print(json.dumps(r), flush=True)
    return ok


# ------------------------------------------------------------------------------------------------------ analyses

def analysis(days, daily, out, *more):
    r = subprocess.run([sys.executable, os.path.join(ROOT, "pipeline", "pnt_analysis.py"), *days, "--daily", daily, "--out", out, *more],
                       capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        raise RuntimeError(f"pnt_analysis {days[0]}: {r.stderr.strip()[-500:]}")
    return r.stdout.strip()


def coverage_day(day):
    """<day>.coverage.json from the remade map, with the inputs the daily job uses for that day."""
    import feeder_coverage as C
    live = J.assets(J.REPO, live_tag(day[:7])) or {}
    loss = f"{day}.loss_daily.parquet"
    folder = os.path.join(BASE, "loss")
    if loss in live:
        J.download(J.REPO, live_tag(day[:7]), loss, folder, live[loss])
    C.write(f"{NEW}/{day}.map.json", f"{NEW}/{day}.coverage.json", hours_path=f"{NEW}/{day}.region_hourly.parquet",
            loss_path=os.path.join(folder, loss), sbas_path=f"{NEW}/{day}.sbas.json")


def analyse(days, jobs):
    missing = [d for d in days if not os.path.exists(f"{NEW}/{d}.sbas.json")]
    if missing:
        raise SystemExit(f"no SBAS flags for {missing[:5]}: run the sbas step first")
    with ThreadPoolExecutor(jobs) as ex:
        for line in ex.map(lambda d: analysis([d], NEW, NEW), days):
            print(line, flush=True)
    for d in days:
        coverage_day(d)
    return True


def without(obj, *keys):
    if isinstance(obj, dict):
        return {k: without(v, *keys) for k, v in obj.items() if k not in keys}
    return [without(v, *keys) for v in obj] if isinstance(obj, list) else obj


def control(days):
    """The analysis code of today on the published tables, against the published files."""
    import pnt_analysis as A
    from datetime import date, timedelta
    ok = True
    for day in days:
        work = os.path.join(BASE, "control", day)
        prior = [(date.fromisoformat(day) - timedelta(days=k)).isoformat() for k in range(1, A.BASE_WINDOW + 1)]
        for d in [day, *prior]:
            live = J.assets(J.REPO, live_tag(d[:7])) or {}
            for k in ("hourly.parquet", "minute.parquet") + (("sbas.json",) if d != day else ()):
                if f"{d}.{k}" in live:
                    J.download(J.REPO, live_tag(d[:7]), f"{d}.{k}", work, live[f"{d}.{k}"])
        analysis([day], work, work)
        out = {"day": day}
        for k in ("sbas", "anomalies", "bursts"):
            J.download(J.REPO, live_tag(day[:7]), f"{day}.{k}.json", os.path.join(work, "published"))
            a, b = (without(load(p), "heavy_share") for p in (f"{work}/{day}.{k}.json", f"{work}/published/{day}.{k}.json"))
            out[k] = a == b
            if k == "anomalies" and a != b:
                out["baseline_days"] = [len(x.get("baseline_days", [])) for x in (b, a)]
            if k != "sbas":
                out[f"{k}_events"] = [len(x.get("events", [])) for x in (b, a)]
        shutil.rmtree(work)
        dump(os.path.join(CMP, f"control-{day}.json"), out)
        print(json.dumps(out), flush=True)
        ok &= out["sbas"] and out["anomalies"] and out["bursts"]
    return ok


# --------------------------------------------------------------------------------------------- staging and check

def split(name):
    """(day, kind) of a day file's name, or (None, None)."""
    day, kind = name[:10], name[11:]
    return (day, kind) if len(name) > 11 and name[10] == "." and day.count("-") == 2 else (None, None)


def staged_names(live, new):
    """{name: "new" or "same"} for a month's staging release: every published name, plus the added kinds. Raises when a
    file that depends on the rule wasn't remade. new: the names in NEW."""
    out = {}
    for n in live:
        day, kind = split(n)
        if kind in REMADE or (kind in SPOOF and day in SHORT_SPOOF):
            if n not in new:
                raise SystemExit(f"{n} was not remade")
            out[n] = "new"
        else:
            out[n] = "same"
    days = {split(n)[0] for n, w in out.items() if w == "new"}
    out.update({n: "new" for n in new if split(n)[0] in days and split(n)[1] in ADDED})
    lost = sorted(d for d in days if f"{d}.{ADDED[0]}" not in out)
    if lost:
        raise SystemExit(f"no {ADDED[0]} for {lost[:5]}")
    return out


def notes(month):
    return J.NOTES.format(month=month) + """

The files published before 30 Dec 2026, graded with the last reading however old, are in the releases `superseded` and
`superseded-pnt-""" + month + "`." + ("\n\n" + MONTH_NOTES[month] if month in MONTH_NOTES else "")


def stage(month, per_hour, batch=8):
    live, tag = listing(live_tag(month)), staging_tag(month)
    plan = staged_names(live, set(os.listdir(NEW)))
    done = listing(tag)
    if done is None:
        J.gh("release", "create", tag, "-R", J.REPO, "--latest=false", "--title", f"Being prepared: GNSS degradation data, {month}",
             "--notes", "Not in use yet. These files are being checked before they replace the published ones.")
        done = {}
    same = os.path.join(BASE, "same", month)

    def finished(n):
        want = live[n]["sha256"] if plan[n] == "same" else sha(os.path.join(NEW, n))
        return done.get(n, {}).get("sha256") == want
    todo = sorted(n for n in plan if not finished(n))
    print(json.dumps({"month": month, "files": len(plan), "to_upload": len(todo)}), flush=True)
    for i in range(0, len(todo), batch):
        t0, names = time.time(), todo[i:i + batch]
        fetch(live_tag(month), [n for n in names if plan[n] == "same"], same, live)
        paths = [os.path.join(same if plan[n] == "same" else NEW, n) for n in names]
        for attempt in range(6):
            try:
                J.gh("release", "upload", tag, "-R", J.REPO, "--clobber", *paths)
                break
            except RuntimeError as e:
                if attempt == 5:
                    raise
                print(f"  upload held back, trying again: {e}", flush=True)
                time.sleep(60 * 2 ** attempt)
        shutil.rmtree(same, ignore_errors=True)
        time.sleep(max(0.0, 3600 * len(names) / per_hour - (time.time() - t0)))
    return True


def fields(obj, path=""):
    """Every field path of a JSON object; list items share one path, and the keys of DATA_KEYED objects aren't fields."""
    if isinstance(obj, dict):
        out = set()
        for k, v in obj.items():
            out |= {f"{path}/{k}"} | (set() if k in DATA_KEYED else fields(v, f"{path}/{k}"))
        return out
    return set().union(*(fields(v, path + "[]") for v in obj)) | ({path + "[]"} if obj else set()) if isinstance(obj, list) else set()


def lost_fields(old, new):
    """Fields of old that new lacks. A list that is empty in new can't show its items' fields, so those don't count."""
    a, b = fields(old), fields(new)
    out = set()
    for f in a - b:
        parts = f.split("[]")
        parents = ["[]".join(parts[:i]) + "[]" for i in range(1, len(parts))]
        if all(p in b for p in parents):
            out.add(f)
    return sorted(out)


def event_counts(ev):
    c = Counter(e["tier"] for e in ev.get("events", []) if e["measure"] == "gross")
    return {k: c.get(k, 0) for k in ("major", "notable", "minor")}


def check(month):
    """Read both releases from GitHub and compare them."""
    import pyarrow.parquet as pq
    live, st = listing(live_tag(month)), listing(staging_tag(month)) or {}
    a, b = os.path.join(BASE, "check", month, "live"), os.path.join(BASE, "check", month, "staging")
    fetch(live_tag(month), sorted(live), a, live)
    fetch(staging_tag(month), sorted(st), b, st)
    out = {"month": month, "published_files": len(live), "staged_files": len(st), "missing": sorted(set(live) - set(st)),
           "added": sorted(set(st) - set(live)), "changed_though_unaffected": [], "fields_lost": {}, "days": {}}
    out["unexpected"] = [n for n in out["added"] if split(n)[1] not in ADDED]
    for n in sorted(set(live) & set(st)):
        day, kind = split(n)
        if kind not in REMADE and not (kind in SPOOF and day in SHORT_SPOOF):
            if live[n]["sha256"] != st[n]["sha256"]:
                out["changed_though_unaffected"].append(n)
            continue
        p, q = os.path.join(a, n), os.path.join(b, n)
        if n.endswith(".parquet"):
            s0, s1 = pq.read_schema(p), pq.read_schema(q)
            gone = [f"{f.name} ({f.type})" for f in s0 if f.name not in s1.names or s1.field(f.name).type != f.type]
        else:
            o, w = load(p), load(q)
            gone = lost_fields(o, w)
            if kind == "map.json" and [c for c in o["cols"] if c not in w["cols"]] + [c for c in o["cols"] if o["cols"].index(c) != w["cols"].index(c)]:
                gone.append("cols")
            row = out["days"].setdefault(day, {})
            if kind == "anomalies.json":
                row["events"] = [event_counts(o), event_counts(w)]
                row["baseline_days"] = [len(o.get("baseline_days", [])), len(w.get("baseline_days", []))]
            elif kind == "bursts.json":
                row["bursts"] = [len(o.get("events", [])), len(w.get("events", []))]
            elif kind == "sbas.json":
                row["sbas_flagged"] = [sum(v["flagged_hours"] for v in x["areas"].values()) for x in (o, w)]
                row["kp"] = [bool(x.get("kp_source")) for x in (o, w)]
            elif kind == "coverage.json":
                row["coverage"] = [o.get("classes"), w.get("classes")]
        if gone:
            out["fields_lost"][n] = gone
    out["days_staged"] = len({split(n)[0] for n in st if split(n)[1] == "map.json"})
    out["passed"] = not (out["missing"] or out["unexpected"] or out["changed_though_unaffected"] or out["fields_lost"])
    shutil.rmtree(os.path.join(BASE, "check", month))
    dump(os.path.join(CMP, f"check-{month}.json"), out)
    print(json.dumps({k: v for k, v in out.items() if k not in ("days", "added", "fields_lost")} | {"fields_lost": len(out["fields_lost"])}))
    return out["passed"]


# ---------------------------------------------------------------------------------------------------------- swap

def rename(rel, tag, title, body):
    J.gh("api", "-X", "PATCH", f"repos/{J.REPO}/releases/{rel['id']}", "-f", f"tag_name={tag}", "-f", f"name={title}", "-f", f"body={body}",
         "-f", "make_latest=false")


OLD_BODY = "Replaced files, kept for the record. They grade each report with the aircraft's last accuracy reading, however old.\n\n"


def swap(months):
    """All checks first, for every month; then the renames."""
    pairs = []
    for m in months:
        live, st = release(live_tag(m)), release(staging_tag(m))
        if live is None or st is None or release(old_tag(m)) is not None:
            raise SystemExit(f"{m}: needs a live and a staging release, and no {old_tag(m)}")
        missing = set(listing(live_tag(m))) - set(listing(staging_tag(m)))
        if missing:
            raise SystemExit(f"{m}: staging lacks {sorted(missing)[:5]}")
        pairs.append((m, live, st))
    for m, live, st in pairs:
        t0 = time.time()
        rename(live, old_tag(m), f"Superseded: GNSS degradation data, {m} (method 1.4)",
               OLD_BODY + (live["body"] or ""))
        try:
            rename(st, live_tag(m), f"GNSS degradation data, {m}", notes(m))
        except RuntimeError:
            rename(live, live_tag(m), live["name"], live["body"] or "")       # put the month back before stopping
            raise
        print(json.dumps({"month": m, "seconds": round(time.time() - t0, 1)}), flush=True)
    return True


def unswap(months):
    for m in months:
        new, old = release(live_tag(m)), release(old_tag(m))
        if new is None or old is None:
            raise SystemExit(f"{m}: nothing to undo")
        rename(new, staging_tag(m), f"Being prepared: GNSS degradation data, {m}", new["body"] or "")
        rename(old, live_tag(m), f"GNSS degradation data, {m}", (old["body"] or "").removeprefix(OLD_BODY))
        print(json.dumps({"month": m, "undone": True}), flush=True)
    return True


# -------------------------------------------------------------------------------------------------------- report

def usual(values, i, window=30):
    """Median of the up to `window` values before position i, or None with fewer than 5."""
    v = [x for x in values[max(0, i - window):i] if x is not None]
    return round(statistics.median(v), 3) if len(v) >= 5 else None


def report(out_dir):
    names = sorted(os.listdir(CMP))
    built = [load(os.path.join(CMP, n)) for n in names if n.startswith("build-")]
    rows = [r for r in built if not r.get("error")]
    checks = [load(os.path.join(CMP, n)) for n in names if n.startswith("check-")]
    arch = [load(os.path.join(CMP, n)) for n in names if n.startswith("archive-")]
    ctrl = [load(os.path.join(CMP, n)) for n in names if n.startswith("control-")]
    by_day = {d: v for c in checks for d, v in c["days"].items()}
    table = []
    for r in rows:
        o, w = r["published"], r["new"]
        e = by_day.get(r["day"], {}).get("events", [{}, {}])
        table.append({"day": r["day"], "control": r["control_same_as_published"], "same_raw": r["same_raw_files"],
                      "aircraft_old": r["aircraft"][0], "aircraft_new": r["aircraft"][1],
                      "cells_old": o["hexes_3plus"], "cells_new": w["hexes_3plus"], "jam_cells_old": o["jamming_hexes"], "jam_cells_new": w["jamming_hexes"],
                      "leave": r["jamming_hexes_leave"], "join": r["jamming_hexes_join"],
                      "jam_areas_old": o["jamming_regions"], "jam_areas_new": w["jamming_regions"],
                      "severe_pct_old": o["severe_pct"], "severe_pct_new": w["severe_pct"], "unknown_pct": r["unknown_pct"],
                      "major_old": e[0].get("major"), "major_new": e[1].get("major"), "notable_old": e[0].get("notable"), "notable_new": e[1].get("notable")})
    for side in ("old", "new"):
        for col in ("jam_cells", "severe_pct"):
            v = [t[f"{col}_{side}"] for t in table]
            for i, t in enumerate(table):
                t[f"{col}_usual30_{side}"] = usual(v, i)
    for t in table:
        change = abs(t["severe_pct_new"] - t["severe_pct_old"]) / t["severe_pct_old"] if t["severe_pct_old"] else 0
        t["review"] = "; ".join(x for x in ("unknown over 2%" if (t["unknown_pct"] or 0) > REVIEW_UNKNOWN_PCT else "",
                                            "severe share moved over 10%" if change > REVIEW_SHARE_CHANGE else "",
                                            "" if t["control"] else "control differs", "" if t["same_raw"] else "raw files differ") if x)
    os.makedirs(out_dir, exist_ok=True)
    if table:
        with open(os.path.join(out_dir, "days.csv"), "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, list(table[0]), lineterminator="\n")
            w.writeheader()
            w.writerows(table)
    areas = {}
    for r in rows:
        for k in r["new"]["areas"]:
            x, y = r["published"]["areas"][k]["severe_pct"], r["new"]["areas"][k]["severe_pct"]
            if x is not None and y is not None:
                areas.setdefault(k, []).append((r["day"], x, y, r["area_unknown_pct"].get(k)))
    out = {"days": len(table), "errors": [r for r in built if r.get("error")],
           "archive": {"months": len(arch), "files": sum(a["published_files"] for a in arch), "bad": [x for a in arch for x in a["missing_or_different"]]},
           "control_differs": [t["day"] for t in table if not t["control"]], "raw_differs": [t["day"] for t in table if not t["same_raw"]],
           "analysis_control": ctrl, "review": [[t["day"], t["review"]] for t in table if t["review"]],
           "checks_passed": [sum(c["passed"] for c in checks), len(checks)],
           "totals": {c: [sum(t[f"{c}_{s}"] or 0 for t in table) for s in ("old", "new")] for c in ("cells", "jam_cells", "jam_areas")},
           "events": {c: [sum(t[f"{c}_{s}"] or 0 for t in table) for s in ("old", "new")] for c in ("major", "notable")},
           "areas": {k: {"days": len(v), "median_old": round(statistics.median(x[1] for x in v), 1), "median_new": round(statistics.median(x[2] for x in v), 1),
                         "largest_move": max(v, key=lambda x: abs(x[2] - x[1])), "median_unknown_pct": round(statistics.median(x[3] for x in v if x[3] is not None), 1),
                         "days_unknown_over_10": sum((x[3] or 0) > 10 for x in v)} for k, v in areas.items()}}
    dump(os.path.join(out_dir, "report.json"), out)
    print(json.dumps(out, indent=1, ensure_ascii=False))
    return True


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("step", choices=["collect", "archive", "build", "spoofing", "sbas", "analyse", "control", "stage", "check", "swap", "unswap", "report"])
    ap.add_argument("what", nargs="*", help="months (YYYY-MM) or days (YYYY-MM-DD, START:END)")
    ap.add_argument("--workers", type=int, default=os.cpu_count() or 2)
    ap.add_argument("--per-hour", type=float, default=200, help="stage: uploads an hour, for this job alone")
    ap.add_argument("--only", default="*", help="collect: artifact name patterns, space-separated")
    ap.add_argument("--out", default=os.path.join(BASE, "report"))
    a = ap.parse_args()
    if a.step == "report":
        ok = report(a.out)
    elif a.step == "collect":
        ok = collect(a.what, a.only)
    elif a.step in ("build", "spoofing", "sbas", "analyse", "control"):
        days = sorted(set(expand(a.what)))
        if a.step == "sbas":
            days = [d for d in days if os.path.exists(f"{NEW}/{d}.hourly.parquet")]
            print(analysis(days, NEW, NEW, "--sbas-only"))
            ok = True
        elif a.step == "analyse":
            ok = analyse([d for d in days if os.path.exists(f"{NEW}/{d}.hourly.parquet")], max(1, a.workers - 1))
        else:
            ok = control(days) if a.step == "control" else {"build": build, "spoofing": spoofing}[a.step](days, a.workers)
    elif a.step in ("swap", "unswap"):
        ok = (swap if a.step == "swap" else unswap)(a.what)
    else:
        f = {"archive": archive, "check": check, "stage": lambda m: stage(m, a.per_hour)}[a.step]
        ok = all([f(m) for m in a.what])
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
