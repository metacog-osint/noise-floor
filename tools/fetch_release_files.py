#!/usr/bin/env python3
"""Download the site's files from this repo's pnt-data-*, declared-data and other lane releases (sea-data-* included), fetching only what changed.

  python3 tools/fetch_release_files.py DIR     # uses GH_TOKEN or GITHUB_TOKEN for the asset listing

The asset listing goes through the REST API (a few calls per release). The files themselves come from their
plain download links, which don't count against the API rate limit. DIR/manifest.json remembers each file's
size and update time, so a cached DIR only gets new or changed files, and files no longer in any release are
removed. Standard library only (the deploy job runs it without installing anything).

A release file can be replaced while this runs (the hourly jobs re-upload the current day's file): the size in
the listing then no longer matches the download, or the file is absent for a moment. Such a file is listed
again and fetched once more. If it still cannot be had, the copy from the last run is kept (or the file is left
out) and it is fetched at the next run; the run fails only for a file that did not change and has no copy.
"""
import concurrent.futures
import json
import os
import re
import sys
import time
import urllib.request

FILES = re.compile(r"^(\d{4}-\d{2}-\d{2}\.(map|anomalies|bursts|sbas|hotspots|spoof|spoof-targets|cygnss|nisar|s6|swarm|smap|cosmic2|s1|cosmic2-limb-s4|ground-roti|sonde|milair|sea|swx|swx-aurora-geoelectric|hf-beacons)\.json|\d{4}-\d{2}-\d{2}\.loss_daily\.parquet|events-monthly\.json"
                   r"|faa_gps_tests\.json|swx-history\.json|hp30-daily\.json|dst-offset\.json|fnxx0\d\.[a-z]{4}_\d{8}T\d{4}Z\.txt|\d{4}-\d{2}-\d{2}\.gnss-notams\.json|gnss-notams-index\.json|\d{4}-\d{2}-\d{2}T\d{4}Z\.swpc-(?:45|27)day\.txt|\d{4}-\d{2}-\d{2}T\d{4}Z\.wam-ipe-den400\.json|nrcan-swx_\d{8}T\d{6}Z(-\d)?\.xml|sidc-(meu|presto|quieta)_\d{8}T\d{4}Z(-\d)?\.txt|igra-summary\.json|watch-status\.json)$")
TAGS = ("pnt-data-", "declared-data", "cygnss-data", "nisar-data", "s6-data", "swarm-data", "smap-data", "cosmic2-data", "s1-data", "sonde-data",
        "swx-data-", "swx-advisories-", "milair-data-", "sea-data-", "swx-notices-", "events-data",
        "igra-data")   # daily outputs; announced GPS tests; CYGNSS daily
                                                                     # summaries; NISAR repeat-site snapshots
PNT_FROM = "pnt-data-2025-10"   # the site's first month of aircraft data. Earlier releases are left out while they are being
                                # filled, so no page shows a history with months missing; move it back when they are complete
NEXT = re.compile(r'<([^>]+)>;\s*rel="next"')
RETRY_WAIT = 5      # seconds; times the attempt number between tries of one download or listing page
PER_PAGE = 20       # releases per listing reply; each carries all its assets, so 100 made a reply of about 23 MB
RELIST_WAIT = 20    # seconds before the releases of failed files are listed again


def api_pages(url, token):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "noise-floor"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    while url:
        for attempt in range(4):    # a whole page is read before any of it is used, so a retry repeats nothing
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as r:
                    data, link = json.load(r), r.headers.get("Link") or ""
                break
            except Exception:
                if attempt == 3:
                    raise
                time.sleep(RETRY_WAIT * (attempt + 1))
        yield from data
        m = NEXT.search(link)
        url = m.group(1) if m else None


def fetch(url, dest, size):
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "noise-floor"})
            with urllib.request.urlopen(req, timeout=120) as r, open(dest + ".part", "wb") as f:
                f.write(r.read())
            if os.path.getsize(dest + ".part") != size:
                raise IOError(f"{os.path.basename(dest)}: size {os.path.getsize(dest + '.part')}, release says {size}")
            os.replace(dest + ".part", dest)
            return
        except Exception:
            if attempt == 3:
                if os.path.exists(dest + ".part"):
                    os.remove(dest + ".part")
                raise
            time.sleep(RETRY_WAIT * (attempt + 1))


def fetch_all(names, want, out):
    """Fetch each named file; returns {name: error} for the ones that failed, instead of raising."""
    def one(n):
        try:
            fetch(want[n][2], os.path.join(out, n), want[n][0])
        except Exception as e:  # noqa: BLE001 - every failure gets the second look in main()
            return n, e
        return n, None
    with concurrent.futures.ThreadPoolExecutor(8) as ex:
        return {n: e for n, e in ex.map(one, names) if e is not None}


def list_assets(repo, token, rel_id):
    return {a["name"]: [a["size"], a["updated_at"], a["browser_download_url"], rel_id]
            for a in api_pages(f"https://api.github.com/repos/{repo}/releases/{rel_id}/assets?per_page=100", token)
            if FILES.match(a["name"])}


def second_look(failed, want, manifest, out, repo, token):
    """Files that failed: list their releases again and fetch what the new listing says.

    Returns the names still not fetched. A file whose listing changed, or that has a copy from the last run, is
    tolerated (the copy is kept and the manifest entry left as it was, so the next run fetches it); anything
    else raises its first error."""
    time.sleep(RELIST_WAIT)
    fresh = {}
    for rel_id in sorted({want[n][3] for n in failed}):
        fresh.update(list_assets(repo, token, rel_id))
    changed = {n for n in failed if fresh.get(n, [None, None])[:2] != want[n][:2]}
    for n in failed:
        if n in fresh:
            want[n] = fresh[n]
    still = fetch_all([n for n in failed if n in fresh], want, out)
    still.update({n: failed[n] for n in failed if n not in fresh})
    for n in sorted(still):
        kept = os.path.exists(os.path.join(out, n))
        if n not in changed and not kept:
            raise still[n]
        print(f"::warning::{n}: not fetched ({still[n]}); "
              + ("kept the copy from the last run" if kept else "left out of this run"))
        if n in manifest and kept:
            want[n] = list(manifest[n]) + want[n][2:]
        else:
            del want[n]
            manifest.pop(n, None)   # so it is not counted as removed from the releases
    return sorted(still)


def on_site(tag):
    """False for a release of aircraft data from before the site's first month."""
    return not (tag.startswith("pnt-data-") and tag < PNT_FROM)


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    out = sys.argv[1]
    repo = os.environ.get("GITHUB_REPOSITORY", "metacog-osint/noise-floor")
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    os.makedirs(out, exist_ok=True)
    mpath = os.path.join(out, "manifest.json")
    manifest = {}
    if os.path.exists(mpath):
        with open(mpath, encoding="utf-8") as f:
            manifest = json.load(f)
    want = {}
    releases = [rel for rel in api_pages(f"https://api.github.com/repos/{repo}/releases?per_page={PER_PAGE}", token)
                if on_site(rel["tag_name"])]
    rels = [rel["id"] for rel in releases if rel["tag_name"].startswith(TAGS)]
    # every file of every release with its size and times, for the data catalog (tools/catalog.py); the listing of
    # releases already carries them, so this costs no request
    with open(os.path.join(out, "release-listing.json"), "w", encoding="utf-8") as f:
        json.dump({rel["tag_name"]: [[a["name"], a["size"], a["created_at"], a["updated_at"]] for a in rel.get("assets") or []]
                   for rel in releases}, f, separators=(",", ":"))
    with concurrent.futures.ThreadPoolExecutor(8) as ex:     # one listing per release, side by side, kept in order
        for assets in ex.map(lambda i: list_assets(repo, token, i), rels):
            want.update(assets)
    todo = [n for n, w in want.items() if manifest.get(n) != w[:2] or not os.path.exists(os.path.join(out, n))]
    failed = fetch_all(todo, want, out)
    missed = second_look(failed, want, manifest, out, repo, token) if failed else []
    gone = [n for n in manifest if n not in want]
    for n in gone:
        if os.path.exists(os.path.join(out, n)):
            os.remove(os.path.join(out, n))
    with open(mpath, "w", encoding="utf-8") as f:
        json.dump({n: w[:2] for n, w in want.items()}, f)
    print(f"release files: {len(want)}; downloaded {len(todo) - len(missed)}; removed {len(gone)}"
          + (f"; not fetched {len(missed)}" if missed else ""))
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            f.write(f"changed={'true' if todo or gone else 'false'}\n")


if __name__ == "__main__":
    main()
