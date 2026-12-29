#!/usr/bin/env python3
"""layer_release.py: what a map layer's release already holds, and the working files a layer keeps between runs.

The daily layer jobs (tools/cygnss_daily.py, s6_daily.py, smap_daily.py, s1_daily.py) decide which days to make by
looking for their own day files in data/. Two machines can run them (this PC and GitHub Actions, .github/workflows/
layers.yml), and a runner starts with an empty data/. So before choosing days, each job calls adopt_published(): every
day file its release already holds in the days it would look at is downloaded into its output folder. The job then
skips those days as it always has. A day is made once, by whichever machine gets there first, and a published day is
never replaced with a second copy made later (an explicit --day still remakes and uploads one day).

Layers whose map file covers a window of days (Sentinel-1: 28 days, SMAP: 7) also need each day's working table on
the next run. On a runner those live in the release WORK_TAG of this repository, as <layer>.<day>.parquet:
pull_work() before the run, push_work() after it. Each is a per-day aggregate (for Sentinel-1, per pass and H3 res-4
cell, whether the radar's RFI annotation flagged it; for SMAP, per cell, looks and flagged looks), derived from open
data under the same licence and credit as the layer's map files. CYGNSS keeps each day's grid there too: its map file
covers one day, but other jobs (tools/events.py, tools/sentinel_rfi.py) read the grid, which a machine that copied in
the published day would otherwise not have.

    python tools/layer_release.py list s1-data            names the release holds
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile

REPO = "metacog-osint/noise-floor"
WORK_TAG = "layer-work"
WORK_TITLE = "Map layers: working tables"
WORK_NOTES = ("Per-day working tables of the map layers whose files cover a window of days, kept so GitHub Actions can "
              "make the next day without fetching the whole window again (tools/layer_release.py). "
              "s1.<day>.parquet: per Sentinel-1 pass and H3 res-4 cell, whether the radar's own RFI annotation flagged "
              "it (tools/s1_rfi_global.py); contains modified Copernicus Sentinel data, free for any use with "
              "attribution, read through Microsoft Planetary Computer. smap.<day>.parquet: per SMAP L1C cell, looks "
              "and RFI-flagged looks (tools/smap_rfi.py); NASA SMAP (NSIDC DAAC), NASA open data. swarm.<day>.parquet: per "
              "map cell, steps and summed drop in GPS signal strength on the Swarm satellites (tools/swarm_daily.py); data "
              "provided by the European Space Agency (ESA), © ESA. cygnss.<day>.parquet: per H3 res-3 cell, the CYGNSS "
              "noise-floor excess (tools/cygnss_rfi.py); derived from NASA CYGNSS L1 V3.2, NASA open data. Not a product: "
              "the map files are in s1-data, smap-data, swarm-data and cygnss-data.")


class ReleaseError(RuntimeError):
    pass


def _gh(*args):
    return subprocess.run(["gh", *args], capture_output=True, text=True)


def assets(tag: str, repo: str = REPO, gh=None) -> set[str]:
    """Asset names in the release; an empty set when the release does not exist. ReleaseError if gh can't tell."""
    gh = gh or _gh
    r = gh("release", "view", tag, "-R", repo, "--json", "assets")
    if r.returncode:
        if "release not found" in (r.stderr or "").lower():
            return set()
        raise ReleaseError(f"gh release view {tag}: {(r.stderr or r.stdout).strip()[:300]}")
    return {a["name"] for a in json.loads(r.stdout or "{}").get("assets", [])}


def _download(tag, names, dest, repo, gh):
    gh = gh or _gh
    if not names:
        return
    args = ["release", "download", tag, "-R", repo, "-D", dest, "--skip-existing"]
    for n in names:
        args += ["-p", n]
    r = gh(*args)
    if r.returncode:
        raise ReleaseError(f"gh release download {tag}: {(r.stderr or r.stdout).strip()[:300]}")


def adopt_published(tag: str, out_dir: str, suffix: str, days, repo: str = REPO, gh=None, log=print) -> list[str]:
    """Download every <day><suffix> the release holds for `days` that out_dir lacks. Returns the days adopted.
    Raises ReleaseError when the release can't be read: the caller stops rather than remake published days."""
    have = assets(tag, repo, gh)
    want = [d for d in days if f"{d}{suffix}" in have and not os.path.exists(os.path.join(out_dir, f"{d}{suffix}"))]
    if want:
        os.makedirs(out_dir, exist_ok=True)
        _download(tag, [f"{d}{suffix}" for d in want], out_dir, repo, gh)
        log(f"{', '.join(want)}: already in release {tag}, kept, not made again")
    return want


def adopt_or_stop(tag: str, out_dir: str, suffix: str, days, log=print) -> bool:
    """adopt_published(), or False (with the reason logged) when the release can't be read."""
    try:
        adopt_published(tag, out_dir, suffix, days, log=log)
        return True
    except ReleaseError as e:
        log(f"release {tag} could not be read, so no day was made this run: {e}")
        return False


def pull_work(layer: str, work_dir: str, days, repo: str = REPO, tag: str = WORK_TAG, gh=None, log=print,
              ext: str = ".parquet") -> list[str]:
    """Copy <layer>.<day>.parquet from the work release to work_dir/<day><ext> for each of `days` missing there."""
    have = assets(tag, repo, gh)
    want = [d for d in days
            if f"{layer}.{d}.parquet" in have and not os.path.exists(os.path.join(work_dir, f"{d}{ext}"))]
    if not want:
        return []
    os.makedirs(work_dir, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        _download(tag, [f"{layer}.{d}.parquet" for d in want], td, repo, gh)
        for d in want:
            shutil.move(os.path.join(td, f"{layer}.{d}.parquet"), os.path.join(work_dir, f"{d}{ext}"))
    log(f"{layer}: {len(want)} working day(s) from release {tag}")
    return want


def push_work(layer: str, work_dir: str, days, repo: str = REPO, tag: str = WORK_TAG, gh=None, log=print,
              ext: str = ".parquet") -> list[str]:
    """Upload work_dir/<day><ext> as <layer>.<day>.parquet for each of `days` present there and not yet in the
    work release (a working day is written once; nothing is replaced)."""
    gh = gh or _gh
    have = assets(tag, repo, gh)
    todo = [d for d in days if os.path.exists(os.path.join(work_dir, f"{d}{ext}"))
            and f"{layer}.{d}.parquet" not in have]
    if not todo:
        return []
    if not have and gh("release", "view", tag, "-R", repo, "--json", "tagName").returncode:
        r = gh("release", "create", tag, "-R", repo, "--title", WORK_TITLE, "--notes", WORK_NOTES, "--latest=false")
        if r.returncode:
            raise ReleaseError(f"gh release create {tag}: {(r.stderr or r.stdout).strip()[:300]}")
    with tempfile.TemporaryDirectory() as td:
        paths = []
        for d in todo:
            p = os.path.join(td, f"{layer}.{d}.parquet")
            shutil.copyfile(os.path.join(work_dir, f"{d}{ext}"), p)
            paths.append(p)
        for k in range(0, len(paths), 50):
            r = gh("release", "upload", tag, "-R", repo, *paths[k:k + 50])
            if r.returncode:
                raise ReleaseError(f"gh release upload {tag}: {(r.stderr or r.stdout).strip()[:300]}")
    log(f"{layer}: {len(todo)} working day(s) to release {tag}")
    return todo


def main(argv=None) -> int:
    a = argv if argv is not None else sys.argv[1:]
    if len(a) == 2 and a[0] == "list":
        for n in sorted(assets(a[1])):
            print(n)
        return 0
    print(__doc__.strip().splitlines()[-1].strip())
    return 2


if __name__ == "__main__":
    sys.exit(main())
