#!/usr/bin/env python3
"""pc_archive.py: daily copy of the PC-only data into TIC's PRIVATE archive (metacog-osint/tic-archive).

Rule (18 Nov 2026): no program loses data. These kinds of Noisefloor data exist only on this PC's D: drive
(D: drops on sleep) and may not go public (watch configuration, private areas, licence terms):

  nisar       private/nisar: every detection, including LOW, widespread, ignored and private-area ones that
              the public gate (nisar/nisar_rfi/public.py) never publishes; per-site coverage; processed-granule
              records. sites.prune() drops detections older than keep_days (60) from about 20 Dec 2026, so a
              daily snapshot keeps every row before it is pruned. Left out: the */cache/*.npz granule tables
              (about 40 GB, re-derived from the NISAR archive).
  collectors  the collectors' raw replies and outputs: raw Bluesky, RSS and watch-poller replies, community and
              watch digests and alerts.jsonl, the NGA navigational-warnings archive, private AIS records and
              vessel tables, Sentinel receiver tables and private area products, the private watch config, and
              the OpenTrafficMap area-and-hour and receiver tables (no vehicle identifiers), and the ground
              sources read by hand into data/ground (Polish station readings, counts of OpenStreetMap traces at
              false positions, road machine windows, the Hel Peninsula episodes; no identifiers).
              Left out: raw ESA ISM (its own store, the nf-ism Worker's R2 bucket), the downloaded Sentinel
              navigation products in data/sentinel_gnss/raw/<year>/ (Copernicus open data, re-fetchable) and the
              OpenTrafficMap captures in data/otm/raw (0.4-0.9 GB a day, kept for 7 days; they hold vehicle
              messages, and the source lists every day since 18 Apr 2026).
  baltico     daily copies of the Swedish Maritime Administration's Baltic warnings page and its parsed warnings
              (tools/notice_capture.py). The page states no terms, so new copies stay out of the public data repo.
  sensors     DWD radar (not re-fetchable), the spoofing cache, the Sentinel-6 and COSMIC-2 working grids, and the
              raw radiosonde files DWD sent on 16 to 18 December 2026 (418 files, 242 MB). DWD keeps them about two
              days, so they cannot be fetched again.
  science     the day files this PC publishes to cygnss-data, smap-data and s1-data, which a remake replaces
              there; a second copy of each version (about 32 MB on 27 Nov 2026).

Sizes measured 19 Nov 2026: nisar about 270 MB kept of 40.8 GB; collectors about 3.6 GB (AIS 1.4 GB, Sentinel
tables 2.1 GB, raw Bluesky 194 MB). First run uploads all of it; later runs upload what changed, about 100 MB a day.

Each lane is one snapshot a day (tools/tic_archive.py): only content new since the previous snapshot is uploaded,
and every snapshot can be restored. Uses this PC's gh login. Run last in collectors/run_daily.cmd, so nothing
waits on it; any failure exits 1 (the scheduled task's Last Run Result shows it) and writes
data/logs/ARCHIVE_FAILED.txt, removed again by the next good run. A missing folder is a failure unless it is in
OPTIONAL (made only by tools run by hand, or not yet), which is logged and skipped.

    python tools/pc_archive.py              all lanes
    python tools/pc_archive.py --lane nisar --dry-run
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import tic_archive as ta  # noqa: E402

PROGRAM = "noisefloor"

# lane -> (sources [(name, path relative to ROOT)], exclude globs on the archived path)
LANES = {
    "nisar": ([("nisar", "private/nisar")],
              ["nisar/cache/*", "nisar/*/cache/*", "*.npz.tmp", "*.partial"]),
    "collectors": ([("raw-bluesky", "data/raw/bluesky"),
                    ("raw-feeds", "data/raw/feeds"),
                    ("raw-watch", "data/raw/watch"),
                    ("community", "data/community"),
                    ("watch", "data/watch"),
                    ("navwarn", "data/declared/navwarn"),
                    ("ais", "data/ais"),
                    ("vessels", "data/vessels"),
                    ("sentinel-gnss", "data/sentinel_gnss"),
                    ("sentinel-private", "private/sentinel"),
                    ("watch-config", "private/watch"),
                    ("otm-daily", "data/otm/daily"),
                    ("otm-receivers", "data/otm/receivers"),
                    ("ground", "data/ground")],
                   ["*.tmp", "*.partial", "*.lock", "*.part",
                    # Files downloaded as published (the Hel Peninsula archive, 22 MB, on Zenodo).
                    "ground/*/download/*",
                    # Copernicus Sentinel navigation products as downloaded (12.8 GB on 19 Nov 2026), open data
                    # kept in the Copernicus archive; the derived tables and raw/index.jsonl are kept.
                    "sentinel-gnss/raw/20*"]),
    "baltico": ([("baltico", "data/notices/baltico")], ["*.tmp", "*.partial"]),
    # DWD radar and raw radiosonde files cannot be fetched again; the others are costly to rebuild (23 Nov 2026; 7.1 GB first run).
    "sensors": ([("radar", "data/radar"),
                 ("spoof-cache", "data/spoof_cache"),
                 ("s6rfi", "data/s6rfi"),
                 ("cosmic2", "data/cosmic2"),
                 ("dwd-sonde-raw", "data/cache/dwd_sonde/raw"),        # 17 Dec 2026
                 ("dwd-sonde-raw18", "data/cache/dwd_sonde/raw18")],   # 16 and 18 Dec 2026
                ["*.tmp", "*.partial", "*.lock"]),
    # The PC's other public releases are copied by the lanes above: nisar-data from private/nisar/public (nisar),
    # s6-data and cosmic2-data from data/s6rfi and data/cosmic2 (sensors).
    "science": ([("cygnss", "data/cygnss/daily"),
                 ("smap", "data/smap/daily"),
                 ("s1", "data/s1rfi/global/daily")],
                ["*.tmp", "*.partial", "*.lock"]),
}

# Folders that only exist once a tool that does not run every day has written them. A missing one is logged and
# skipped; any other missing folder still fails the run, since it may mean the drive dropped or a lane stopped.
OPTIONAL = {
    "data/vessels": "made by tools/vessels_build.py and tools/sanctions.py, run by hand",
    "data/radar": "made by tools/radar_spokes.py, run by hand",
    "data/spoof_cache": "a local working copy; the caches themselves live in a private release",
    "data/cache/dwd_sonde/raw": "raw radiosonde files kept from December 2026; no daily tool writes them",
    "data/cache/dwd_sonde/raw18": "raw radiosonde files kept from December 2026; no daily tool writes them",
    "data/otm/daily": "made by collectors/opentrafficmap.py once it has collected a day",
    "data/otm/receivers": "made by collectors/otm_receivers.py once it has finished a day",
    "data/ground": "made by tools/rtgms.py, osm_traces.py, road_machines.py and hel_episodes.py, run by hand",
    "data/s1rfi/global/daily": "tools/s1_daily.py writes no day file until 21 of its 28 window days are held",
}


def flag_path(root: Path) -> Path:
    return root / "data" / "logs" / "ARCHIVE_FAILED.txt"


def run(lanes, root: Path = ROOT, store=None, dry_run=False, now=None) -> int:
    store = store or ta.GhStore()
    problems = []
    if store.__class__ is ta.GhStore and not shutil.which("gh"):
        problems.append("the gh CLI is not on PATH")
        lanes = []
    for lane in lanes:
        sources, exclude = LANES[lane]
        present = [(n, root / p) for n, p in sources if (root / p).is_dir()]
        missing = [p for n, p in sources if not (root / p).is_dir()]
        for p in missing:
            if p in OPTIONAL:
                ta.log(f"{lane}: {p} not on this PC, skipped ({OPTIONAL[p]})")
        missing = [p for p in missing if p not in OPTIONAL]
        if missing:
            # Archive what is there, then fail: a missing folder may mean the drive dropped or a lane stopped.
            problems.append(f"{lane}: missing folder(s) {', '.join(missing)}")
        if not present:
            continue
        try:
            ta.Archive(store, PROGRAM, lane).put(present, exclude=exclude, dry_run=dry_run, now=now)
        except (ta.ArchiveError, OSError) as e:
            problems.append(f"{lane}: {e}")
    flag = flag_path(root)
    if problems:
        for p in problems:
            ta.error(p)
        if not dry_run:
            flag.parent.mkdir(parents=True, exist_ok=True)
            stamp = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")
            flag.write_text(f"{stamp} private archive failed:\n" + "\n".join(problems) + "\n", encoding="utf-8")
        return 1
    if not dry_run and flag.exists():
        flag.unlink()
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--lane", choices=sorted(LANES), action="append")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    return run(a.lane or list(LANES), dry_run=a.dry_run)


if __name__ == "__main__":
    sys.exit(main())
