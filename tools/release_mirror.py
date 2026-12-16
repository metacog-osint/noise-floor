#!/usr/bin/env python3
"""release_mirror.py: copy the public releases whose files are replaced in place into a folder, for the private archive.

Some of this repo's releases hold files that each run replaces (gh release upload --clobber), so the release keeps only
the newest version:
  sea   sea-data-YYYY-MM     <day>.sea.json, rewritten by every hourly sea.yml run (tools/sea_job.py) as the day's
                             windows are added
  swx   swx-data-YYYY-MM     <day>.swx.json until the day is complete (tools/swx_now.py), and the day files of the HF
                             beacons, aurora and geoelectric field, limb S4 and ground ROTI, which a refresh replaces
        swx-data-history     swx-history.json, hp30-daily.json, dst-offset.json and cme-forecasts.json, rebuilt daily
Not here, because no file in them is ever replaced: swx-notices-YYYY-MM and swx-advisories-YYYY-MM (one file per notice
or bulletin, named for its issue time) and sun-alerts-YYYY (append-only history, tools/release_archive.py).

`mirror` downloads every asset of a lane's releases, this month's and last month's, into DEST/<tag>/<name>. daily.yml
then puts DEST into the private archive (tools/tic_archive.py, lane sea or swx): only content not already stored is
uploaded and an unchanged snapshot is skipped, so each snapshot keeps the release as it was at that moment, and a file
that a later run replaces stays restorable from the snapshot that held it.

Logs of public repos are public: this prints counts and bytes only.

    python tools/release_mirror.py --lane swx --dest "$RUNNER_TEMP/mirror/swx"
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

REPO = os.environ.get("GITHUB_REPOSITORY", "metacog-osint/noise-floor")
LANES = {
    "sea": ("sea-data-{month}",),
    "swx": ("swx-data-{month}", "swx-data-history"),
}
WAITS = (5, 20)        # seconds between tries of a gh call that failed


def months(now: datetime) -> list[str]:
    """This month and last month, YYYY-MM: last month's final days are replaced into the first days of this one."""
    prev = (now.year - 1, 12) if now.month == 1 else (now.year, now.month - 1)
    return [f"{now.year:04d}-{now.month:02d}", f"{prev[0]:04d}-{prev[1]:02d}"]


def tags(lane: str, now: datetime) -> list[str]:
    out = []
    for pattern in LANES[lane]:
        for t in ([pattern.format(month=m) for m in months(now)] if "{month}" in pattern else [pattern]):
            if t not in out:
                out.append(t)
    return out


def gh(args: list[str], runner=subprocess.run, sleep=time.sleep) -> subprocess.CompletedProcess:
    """Run gh, trying again after each of WAITS; a release that does not exist comes back at once."""
    r = None
    for wait in (*WAITS, None):
        r = runner(["gh", *args], capture_output=True, text=True)
        if r.returncode == 0 or "not found" in (r.stderr or "").lower() or wait is None:
            return r
        sleep(wait)
    return r


def assets(tag: str, runner=subprocess.run, sleep=time.sleep) -> dict[str, int] | None:
    """{name: bytes} of a release's assets, or None when the release does not exist."""
    r = gh(["release", "view", tag, "-R", REPO, "--json", "assets"], runner, sleep)
    if r.returncode:
        if "not found" in (r.stderr or "").lower():
            return None
        raise RuntimeError(f"release {tag} not read: {(r.stderr or '').strip()[:200]}")
    return {a["name"]: a["size"] for a in json.loads(r.stdout)["assets"]}


def mirror(lane: str, dest: Path, now: datetime | None = None, runner=subprocess.run, sleep=time.sleep) -> dict:
    """Download every asset of the lane's releases into dest/<tag>/. Raises on any failure. A file whose size differs
    from the release's listing was replaced while it was read: the copy read is kept, with a warning, and the newer
    version is caught by the next run."""
    now = now or datetime.now(timezone.utc)
    done = {"lane": lane, "releases": 0, "files": 0, "bytes": 0}
    for tag in tags(lane, now):
        have = assets(tag, runner, sleep)
        if not have:
            continue                       # no such release (yet), or one with no file
        folder = dest / tag
        folder.mkdir(parents=True, exist_ok=True)
        r = gh(["release", "download", tag, "-R", REPO, "-D", str(folder), "--clobber"], runner, sleep)
        if r.returncode:
            raise RuntimeError(f"release {tag} not downloaded: {(r.stderr or '').strip()[:200]}")
        for name, size in have.items():
            p = folder / name
            if not p.is_file():
                raise RuntimeError(f"release {tag}: a listed file was not downloaded")
            got = p.stat().st_size
            if got != size:
                print(f"::warning::release_mirror: release {tag}: a file changed size while it was read "
                      f"({size} listed, {got} read); the copy read is kept")
            done["files"] += 1
            done["bytes"] += got
        done["releases"] += 1
    return done


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--lane", required=True, choices=sorted(LANES))
    ap.add_argument("--dest", required=True, type=Path)
    a = ap.parse_args(argv)
    try:
        print(json.dumps(mirror(a.lane, a.dest)), flush=True)
    except Exception as e:  # noqa: BLE001
        print(f"::error::release_mirror: {a.lane}: {e}", file=sys.stderr, flush=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
