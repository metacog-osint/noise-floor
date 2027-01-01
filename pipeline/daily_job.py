#!/usr/bin/env python3
"""daily_job.py — Phase 2 daily run: process new adsb.lol days and publish the outputs.

For each day (default: the last LOOKBACK UTC days that adsb.lol has published and this repo hasn't):
  1. download the day's archive release (adsblol/globe_history_<YYYY>, tag v<YYYY.MM.DD>-planes-readsb-prod-0; the days
     posted under another tag or in the next year's repository are in tools/adsblol_archive.py)
  2. pnt_daily: per-hex outputs in data/pnt/daily
  3. fetch earlier days' outputs (up to 30 days back) from this repo's releases, for the baselines
  4. pnt_analysis: SBAS flags, anomalies and bursts in data/pnt/analysis
  5. the site's map file for the day, data/pnt/site/<day>.map.json
  6. upload all of it to this repo's release pnt-data-<YYYY-MM> (ODbL 1.0). <day>.map.json goes last and marks
     the day done; the site deploy collects those files.

adsb.lol publishes day D at about 03:30 UTC on D+1. Needs the GitHub CLI signed in, or GH_TOKEN set
(the workflow uses its own token). Days run oldest first, so each day's baselines include the day before.

Usage
  python pipeline/daily_job.py                          # latest missing days (what the schedule runs)
  python pipeline/daily_job.py 2026-10-07:2026-10-20    # a range
  python pipeline/daily_job.py 2026-09-22 --raw-dir data/raw/adsblol --no-upload   # local test: no download, no upload
  python pipeline/daily_job.py 2026-10-07:2026-10-21 --reanalyse    # rerun only the analyses on published days
  python pipeline/daily_job.py 2025-10-09:2025-10-25 --upload-local # publish days already processed on this PC
  python pipeline/daily_job.py 2025-11-01:2025-11-30 --skip-analysis  # backfill phase 1 (.github/workflows/backfill.yml)
  python pipeline/daily_job.py 2026-10-20 --position-loss   # also make and upload <day>.loss.parquet and .loss_daily.parquet
  python pipeline/daily_job.py 2026-10-20 --spoofing        # also run tools/spoof_day.py on the raw archive and upload a
                                                           # small public summary, <day>.spoof.json (the home board's
                                                           # spoofing card), and every spoofed-to cluster,
                                                           # <day>.spoof-targets.json. Never fatal: the day publishes without it.
  python pipeline/daily_job.py 2026-11-07:2026-11-13 --spoof-only  # rerun only the spoofing files on published days
                                                           # (downloads the raw archive again; nothing else changes)
"""
import argparse, json, os, shutil, subprocess, sys, tempfile, time, traceback, urllib.request
from datetime import date, datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import adsblol_archive as AR  # noqa: E402
import pnt_analysis as A  # noqa: E402
import pnt_daily as P  # noqa: E402
from run_days import expand  # noqa: E402

REPO = os.environ.get("GITHUB_REPOSITORY", "metacog-osint/noise-floor")
DAILY, ANALYSIS = A.DAILY, A.OUT
SITE = os.path.join(ROOT, "data", "pnt", "site")
WORK = os.path.join(ROOT, "data", "raw", "daily_job")
SPOOF = os.path.join(ROOT, "data", "spoofing_daily")
NOTES = """GNSS degradation outputs for {month}, one set per UTC day, made automatically by the daily workflow
(`.github/workflows/daily.yml`) from the [adsb.lol](https://www.adsb.lol/) globe_history archive. Not reviewed by a person.

**Licence: ODbL 1.0**, derived from adsb.lol. Aggregates per H3 hex and region only: no aircraft identifiers.

Per day: `<day>.parquet` (per hex), `.hourly.parquet`, `.minute.parquet`, `.summary.json` (run details and method
parameters), `.sbas.json`, `.anomalies.json`, `.bursts.json`, `.hotspots.json` (shares in the named areas) and
`.map.json` (the site's map file); from 17 Nov 2026 `.coverage.json` (feeder coverage per H3 res-2 region and a
`thin` flag; from 17 Dec 2026 version coverage/2: covered / thin / not covered, aircraft-hours and calibration flags,
docs/validation/coverage-flag.md).
Aircraft are graded by an accuracy reading sent within 60 seconds of each report (method version 1.6).
`<day>.unknown.parquet` counts the aircraft heard in each hex that sent no such reading. The other tables leave them out.
Method: [method card](https://github.com/metacog-osint/noise-floor/blob/main/docs/method-card.md)."""


def gh(*args):
    r = subprocess.run(["gh", *args], capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        raise RuntimeError(f"gh {' '.join(args[:3])}: {(r.stderr or r.stdout).strip()[:400]}")
    return r.stdout


def data_tag(day):
    return f"pnt-data-{day[:7]}"


_ASSETS = {}


def assets(repo, tag):
    """{name: size} of a release's assets, or None if there is no such release (or no such repository yet)."""
    if (repo, tag) not in _ASSETS:
        r = subprocess.run(["gh", "release", "view", tag, "-R", repo, "--json", "assets"],
                           capture_output=True, text=True, encoding="utf-8")
        if r.returncode:
            if not AR.absent(r.stderr):
                raise RuntimeError(f"gh release view {tag} -R {repo}: {r.stderr.strip()[:400]}")
            _ASSETS[(repo, tag)] = None
        else:
            _ASSETS[(repo, tag)] = {a["name"]: a["size"] for a in json.loads(r.stdout)["assets"]}
    return _ASSETS[(repo, tag)]


def download(repo, tag, name, folder, size=None):
    """Fetch a public release asset by its plain download link (not the REST API, so no API rate limit)."""
    os.makedirs(folder, exist_ok=True)
    url, dest = f"https://github.com/{repo}/releases/download/{tag}/{name}", os.path.join(folder, name)
    for attempt in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "noise-floor"}), timeout=120) as r, \
                    open(dest + ".part", "wb") as f:
                shutil.copyfileobj(r, f, 8 << 20)
            if size is not None and os.path.getsize(dest + ".part") != size:
                raise IOError(f"{name}: got {os.path.getsize(dest + '.part')} bytes, release says {size}")
            os.replace(dest + ".part", dest)
            return dest
        except Exception:
            if attempt == 3:
                raise
            time.sleep(10 * (attempt + 1))


def download_raw(day):
    repo, tag, parts = AR.parts(day, assets)
    if not parts:
        return None
    raw = os.path.join(WORK, day)
    for n, size in sorted(parts.items()):
        download(repo, tag, n, raw, size)
    return raw


def fetch_history(day):
    """Earlier days' hourly and minute tables and SBAS flags, from this repo's releases, where not already local."""
    d0, got = date.fromisoformat(day), 0
    for k in range(1, A.BASE_WINDOW + 1):
        d = (d0 - timedelta(days=k)).isoformat()
        for folder, name in ((DAILY, f"{d}.hourly.parquet"), (DAILY, f"{d}.minute.parquet"), (ANALYSIS, f"{d}.sbas.json")):
            have = None if os.path.exists(os.path.join(folder, name)) else (assets(REPO, data_tag(d)) or {})
            if have and name in have:
                download(REPO, data_tag(d), name, folder, have[name])
                got += 1
    return got


def outputs(day):
    return ([os.path.join(DAILY, f"{day}.{k}") for k in ("parquet", "hourly.parquet", "minute.parquet", "summary.json")]
            + [os.path.join(ANALYSIS, f"{day}.{k}") for k in ("sbas.json", "anomalies.json", "bursts.json")])


def extra_tables(day):
    """Tables some days have beside outputs(): distinct aircraft per region-hour (from 17 Nov 2026), and aircraft heard with
    their accuracy unknown (the near reading rule)."""
    return [p for p in (os.path.join(DAILY, f"{day}.{k}.parquet") for k in ("region_hourly", "unknown")) if os.path.exists(p)]


def loss_outputs(day):
    """--position-loss files, if this run made them."""
    return [p for p in (os.path.join(DAILY, f"{day}.{k}") for k in ("loss.parquet", "loss_daily.parquet")) if os.path.exists(p)]


HOLD_DAYS = 3        # a day missing a part keeps its done marker off for this many days, so later runs redo it


def hold_marker(day, missing, today=None):
    """True when a day's done marker (<day>.map.json) should stay off: a part is missing (spoofing, coverage) and the
    day is at most HOLD_DAYS old, so the next daily run redoes it. Older days (backfill, or a part that keeps failing)
    publish without the part, so the map is never held back for good, and the run ends as failed (published_short)."""
    if not missing:
        return False
    today = today or datetime.now(timezone.utc).date()
    return (today - date.fromisoformat(day)).days <= HOLD_DAYS


REDO = "To fill the gap, run the daily workflow for this day with force on."


def published_short(result):
    """True for a day published without one of its parts (older than HOLD_DAYS, see hold_marker). Its done marker is set,
    so no later run looks at it again: the run ends as failed, after the upload, so that someone reruns the day."""
    return result.get("status") == "published" and bool(result.get("missing"))


def upload(day, with_analysis=True, extra=(), done=True):
    tag = data_tag(day)
    if assets(REPO, tag) is None:
        gh("release", "create", tag, "-R", REPO, "--title", f"GNSS degradation data, {day[:7]}",
           "--notes", NOTES.format(month=day[:7]), "--latest=false")
        _ASSETS[(REPO, tag)] = {}
    files = outputs(day) if with_analysis else outputs(day)[:4]
    files += extra_tables(day)
    keep_old_versions(tag, [*files, *extra, os.path.join(SITE, f"{day}.hotspots.json"), os.path.join(SITE, f"{day}.map.json")])
    gh("release", "upload", tag, "-R", REPO, "--clobber", *files, *extra, os.path.join(SITE, f"{day}.hotspots.json"))
    if done:
        gh("release", "upload", tag, "-R", REPO, "--clobber", os.path.join(SITE, f"{day}.map.json"))   # last: marks done
    _ASSETS.pop((REPO, tag), None)


def keep_old_versions(tag, paths):
    """Before an upload replaces a day's outputs (a forced rerun, --reanalyse, --spoof-only), keep the earlier ones as
    `<name>.v<n>.json` or `<name>.v<n>.parquet` on the same release (retention rule, 18 Nov 2026; tables from 24 Dec). Skipped when the old asset is byte-for-byte
    the new file. The `.v<n>` names match no reader's pattern. Raises on any failure, so the overwrite does not go ahead."""
    have = assets(REPO, tag) or {}
    kept = []
    for p in paths:
        name = os.path.basename(p)
        ext = os.path.splitext(name)[1]
        if ext not in (".json", ".parquet") or name not in have or not os.path.exists(p):
            continue
        with tempfile.TemporaryDirectory() as tmp:
            old = download(REPO, tag, name, tmp, have[name])
            if open(old, "rb").read() == open(p, "rb").read():
                continue
            stem = name[:-len(ext)]
            n = 1
            while f"{stem}.v{n}{ext}" in have:
                n += 1
            dst = os.path.join(tmp, f"{stem}.v{n}{ext}")
            os.replace(old, dst)
            gh("release", "upload", tag, "-R", REPO, dst)          # no --clobber: a unique name
            have[os.path.basename(dst)] = os.path.getsize(dst) if os.path.exists(dst) else 0
            kept.append(os.path.basename(dst))
    if kept:
        _ASSETS.pop((REPO, tag), None)
        print(f"kept earlier versions: {', '.join(kept)}", flush=True)
    return kept


def analyse(day):
    """pnt_analysis for one day, with earlier days fetched for the baselines. Returns (files fetched, its summary)."""
    hist = fetch_history(day)
    for p in outputs(day)[4:]:            # a rerun must not reuse the day's old SBAS flags
        if os.path.exists(p):
            os.remove(p)
    cmd = [sys.executable, os.path.join(HERE, "pnt_analysis.py"), day]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        raise RuntimeError(f"pnt_analysis {day}: {r.stderr.strip()[-600:]}")
    return hist, json.loads(r.stdout.strip().splitlines()[-1])


def reanalyse(day, a):
    """Rerun only the analyses on a published day (after the analysis code changes): no adsb.lol download."""
    t0, tag = time.time(), data_tag(day)
    import export_site_data as E
    if day in E.DAYS and not a.force:     # the validated days keep the results the validation report describes
        return {"day": day, "status": "validated day kept"}
    have = assets(REPO, tag) or {}
    if f"{day}.map.json" not in have:
        return {"day": day, "status": "not published; nothing to reanalyse"}
    for name in (f"{day}.hourly.parquet", f"{day}.minute.parquet"):
        if not os.path.exists(os.path.join(DAILY, name)):
            download(REPO, tag, name, DAILY, have.get(name))
    hist, an = analyse(day)
    if not a.no_upload:
        keep_old_versions(tag, outputs(day)[4:])
        gh("release", "upload", tag, "-R", REPO, "--clobber", *outputs(day)[4:])
        _ASSETS.pop((REPO, tag), None)
    return {"day": day, "status": "reanalysed" if not a.no_upload else "reanalysed (not uploaded)", "history_files": hist,
            "baseline_days": an.get("baseline_days"), "anomaly_region_hours": an.get("anomaly_region_hours"),
            "burst_events": an.get("burst_events"), "total_s": round(time.time() - t0)}


def upload_local(day, a):
    """Publish a day already processed and analysed here (data/pnt): site files, then the release upload."""
    missing = [p for p in outputs(day) if not os.path.exists(p)]
    if missing:
        return {"day": day, "status": f"missing local outputs: {', '.join(os.path.basename(p) for p in missing)}"}
    import export_site_data as E
    E.map_day(day, os.path.join(SITE, f"{day}.map.json"))
    E.hotspot_day(day, os.path.join(SITE, f"{day}.hotspots.json"))
    if a.no_upload:
        return {"day": day, "status": "done (not uploaded)"}
    upload(day)
    return {"day": day, "status": "published"}


def spoof_summary(day, raw, workers):
    """Spoofing indicators for the day (tools/spoof_day.py, its default version) -> SITE/<day>.spoof.json and
    SITE/<day>.spoof-targets.json, made by tools/spoof_summary.py: counts by class, the H3 res-4 hexes (the map layer) and
    res-2 regions where aircraft really were during active episodes, the top places receivers were spoofed to, and every
    spoofed-to cluster with where its aircraft really were. Aggregates only (ODbL 1.0). Returns the list of files, or []
    if the run failed (the day publishes anyway)."""
    import tempfile
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    tmp = tempfile.mkdtemp(prefix="spoof-cache-")
    try:
        import spoof_shadow
        due = spoof_shadow.variants(day)
        cmd = [sys.executable, os.path.join(ROOT, "tools", "spoof_day.py"), "run", day, "--raw", raw, "--out", SPOOF,
               "--workers", str(workers)] + (["--cache", tmp] if due else [])
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", timeout=5400)
        if r.returncode:
            print(f"spoofing {day}: spoof_day failed: {r.stderr.strip()[-400:]}", file=sys.stderr)
            return []
        import spoof_summary
        p, _, pt = spoof_summary.write(SPOOF, day, SITE)
        files = [p, pt]
        if due:
            files += shadow(day, tmp, due, workers)
        return files
    except Exception as e:                # never fatal
        print(f"spoofing {day}: skipped ({type(e).__name__}: {e})", file=sys.stderr)
        return []
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def shadow(day, cache_root, due, workers):
    """Shadow variants (tools/spoof_shadow.json) rerun from the day cache and compared with the default ->
    SITE/<day>.spoof-shadow.json (aggregates only). Returns [path] or [] (never fatal)."""
    import spoof_shadow
    results = []
    for v in due:
        out = os.path.join(cache_root, "shadow-" + "".join(c if c.isalnum() else "_" for c in v["name"]))
        cmd = [sys.executable, os.path.join(ROOT, "tools", "spoof_day.py"), "rerun", day, "--cache", cache_root,
               "--out", out, "--workers", str(workers), "--label", v["name"]]
        for k, val in (v.get("set") or {}).items():
            cmd += ["--set", f"{k}={json.dumps(val)}"]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", timeout=3600)
            if r.returncode:
                print(f"shadow {v['name']} {day}: failed: {r.stderr.strip()[-300:]}", file=sys.stderr)
                continue
            results.append(spoof_shadow.diff(day, SPOOF, out, v["name"], v.get("set")))
        except Exception as e:
            print(f"shadow {v['name']} {day}: skipped ({type(e).__name__}: {e})", file=sys.stderr)
    return [spoof_shadow.write(day, SPOOF, results, SITE)] if results else []


def spoof_only(day, a):
    """--spoof-only: rerun the spoofing files of a published day (after spoof_day or spoof_summary changes). Downloads
    the raw archive again, since the detector reads raw traces; the day's other files are left as they are."""
    t0, tag = time.time(), data_tag(day)
    if f"{day}.map.json" not in (assets(REPO, tag) or {}) and not a.no_upload:
        return {"day": day, "status": "not published; nothing to redo"}
    raw = a.raw_dir or download_raw(day)
    if raw is None:
        return {"day": day, "status": "no adsb.lol archive"}
    try:
        os.makedirs(SITE, exist_ok=True)
        files = spoof_summary(day, raw, a.workers)
    finally:
        if not a.raw_dir and not a.keep_raw:
            shutil.rmtree(raw, ignore_errors=True)
    if not files:
        return {"day": day, "status": "ERROR spoofing failed", "total_s": round(time.time() - t0)}
    if not a.no_upload:
        keep_old_versions(tag, files)
        gh("release", "upload", tag, "-R", REPO, "--clobber", *files)
        _ASSETS.pop((REPO, tag), None)
    return {"day": day, "status": "spoofing republished" if not a.no_upload else "spoofing done (not uploaded)",
            "files": [os.path.basename(f) for f in files], "total_s": round(time.time() - t0)}


def process(day, a):
    t0 = time.time()
    raw = a.raw_dir or download_raw(day)
    if raw is None:
        return {"day": day, "status": "not published yet"}
    t_dl = time.time() - t0
    spoof = []
    try:
        s = P.run(day, raw, DAILY, a.workers, position_loss=a.position_loss)
        if a.spoofing:
            os.makedirs(SITE, exist_ok=True)
            spoof = spoof_summary(day, raw, a.workers)
    finally:
        if not a.raw_dir and not a.keep_raw:
            shutil.rmtree(raw, ignore_errors=True)
    hist, an = (0, {}) if a.skip_analysis else analyse(day)   # backfill: analyses run later, in date order
    import export_site_data as E
    size, st = E.map_day(day, os.path.join(SITE, f"{day}.map.json"))
    hexes, jam = st["hexes"], st["jam_hexes"]
    E.hotspot_day(day, os.path.join(SITE, f"{day}.hotspots.json"))
    cov = []
    try:                                     # per-region feeder coverage (tools/feeder_coverage.py); never fatal
        import feeder_coverage as C
        C.write(os.path.join(SITE, f"{day}.map.json"), os.path.join(SITE, f"{day}.coverage.json"),
                hours_path=os.path.join(DAILY, f"{day}.region_hourly.parquet"),
                loss_path=os.path.join(DAILY, f"{day}.loss_daily.parquet"), sbas_path=os.path.join(ANALYSIS, f"{day}.sbas.json"))
        cov = [os.path.join(SITE, f"{day}.coverage.json")]
    except Exception as e:  # noqa: BLE001
        print(f"{day}: coverage file skipped: {e}", flush=True)
    missing = (["spoofing"] if a.spoofing and not spoof else []) + ([] if cov else ["coverage"])
    hold = hold_marker(day, missing)
    if missing:
        print(f"::warning::{day}: {', '.join(missing)} missing; "
              + ("done marker held, so the next run redoes the day" if hold else "published without it"), flush=True)
    if not a.no_upload:
        upload(day, with_analysis=not a.skip_analysis,
               extra=(loss_outputs(day) if a.position_loss else []) + spoof + cov, done=not hold)
    status = "done (not uploaded)" if a.no_upload else f"held: {', '.join(missing)} missing" if hold else "published"
    return {"day": day, "status": status, "missing": missing,
            "spoofing": "summary made" if spoof else ("failed or skipped" if a.spoofing else "off"),
            "aircraft": s["aircraft"], "hexes_5plus": hexes, "jam_hexes": jam, "history_files": hist,
            "baseline_days": an.get("baseline_days"), "anomaly_region_hours": an.get("anomaly_region_hours"),
            "burst_events": an.get("burst_events"), "download_s": round(t_dl), "process_s": s["seconds"],
            "total_s": round(time.time() - t0)}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("days", nargs="*", help="YYYY-MM-DD or START:END (default: the last --lookback days)")
    ap.add_argument("--lookback", type=int, default=AR.LOOKBACK)
    ap.add_argument("--force", action="store_true", help="redo days that are already published")
    ap.add_argument("--reanalyse", action="store_true", help="rerun only the analyses on published days")
    ap.add_argument("--upload-local", action="store_true", help="publish days already processed on this machine")
    ap.add_argument("--skip-analysis", action="store_true", help="process and publish without the analyses (backfill)")
    ap.add_argument("--min-seconds", type=float, default=0, help="spend at least this long per day (keeps uploads "
                    "under GitHub's content-creation limit in long runs)")
    ap.add_argument("--raw-dir", help="use local adsb.lol files instead of downloading")
    ap.add_argument("--keep-raw", action="store_true")
    ap.add_argument("--no-upload", action="store_true")
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    ap.add_argument("--position-loss", action="store_true",
                    help="also make and upload the position-loss tables (off by default; the daily workflow sets it)")
    ap.add_argument("--spoofing", action="store_true",
                    help="also run tools/spoof_day.py and upload <day>.spoof.json and <day>.spoof-targets.json (off by "
                         "default; the daily workflow sets it)")
    ap.add_argument("--spoof-only", action="store_true",
                    help="redo only the spoofing files of published days (downloads the raw archive; backfill.yml)")
    a = ap.parse_args()
    today = datetime.now(timezone.utc).date()
    days = sorted(set(expand(a.days))) if a.days else [(today - timedelta(days=k)).isoformat() for k in range(a.lookback, 0, -1)]
    results, failed = [], False
    for day in days:
        if not a.force and not a.reanalyse and not a.spoof_only and not a.no_upload and f"{day}.map.json" in (assets(REPO, data_tag(day)) or {}):
            continue
        t_day = time.time()
        try:
            r = (reanalyse(day, a) if a.reanalyse else spoof_only(day, a) if a.spoof_only
                 else upload_local(day, a) if a.upload_local else process(day, a))
        except Exception as e:
            traceback.print_exc()
            r, failed = {"day": day, "status": f"ERROR {e.__class__.__name__}: {e}"[:300]}, True
        print(json.dumps(r), flush=True)
        results.append(r)
        if r["status"].startswith("ERROR"):
            failed = True
        if published_short(r):
            failed = True
            print(f"::error::{day} was published without: {', '.join(r['missing'])}. Later runs skip this day. {REDO}", flush=True)
        if r["status"] in ("published", "reanalysed", "spoofing republished"):
            time.sleep(max(0.0, a.min_seconds - (time.time() - t_day)))
    done = [r["day"] for r in results if r["status"] in ("published", "reanalysed", "spoofing republished")]
    print(json.dumps({"published": done, "checked": len(days)}))
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            f.write(f"changed={'true' if done else 'false'}\npublished={' '.join(done)}\n")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write("| Day | Status | Aircraft | Hexes (5+) | Jamming-scale hexes | Baseline days | Minutes |\n|---|---|---|---|---|---|---|\n")
            for r in results:
                f.write(f"| {r['day']} | {r['status']} | {r.get('aircraft', '')} | {r.get('hexes_5plus', '')} | "
                        f"{r.get('jam_hexes', '')} | {r.get('baseline_days', '')} | {round(r['total_s'] / 60, 1) if 'total_s' in r else ''} |\n")
            if not results:
                f.write(f"| (none) | nothing new in the last {len(days)} days | | | | | |\n")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
