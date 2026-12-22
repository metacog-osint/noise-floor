#!/usr/bin/env python3
"""site_hours.py: the map page's hour replay files, at deploy.

  python3 tools/site_hours.py CACHE_DIR [SITE] [--days N]    # needs pyarrow; GH_TOKEN or GITHUB_TOKEN for the listing

For each of the last N days (default 30) in SITE/data/gnss/days.json whose event file (SITE/data/events/<day>.json)
has a major anomaly event or a burst event, writes SITE/data/hours/<day>.json from that day's `<day>.hourly.parquet`
and `<day>.region_hourly.parquet` (release pnt-data-YYYY-MM, ODbL, derived from adsb.lol), and SITE/data/hours/
index.json listing the days that have one. The two parquet files are kept in CACHE_DIR/hours/ between deploys and
fetched again only when the release's copy changes. The region_hourly tables of the BASELINE_DAYS days before the
window are kept there too: tools/hotspots.py ranks each hour against the same hour on those days.

A day's file holds, for each UTC hour, the res-4 cells where at least one aircraft had live severe GPS error
(worse than 93 m) that hour: [h3, aircraft, bad_live]. Cells without one are left out, as quiet. Each hour also
carries a summary from region_hourly: aircraft and aircraft with severe GPS error, each counted once in every
res-2 region it flew through (an aircraft crossing two regions counts in both). Aggregates only: no aircraft
identifiers, positions or tracks. Replay of a finished UTC day, never live.
"""
import json
import os
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

REPO = os.environ.get("GITHUB_REPOSITORY", "metacog-osint/noise-floor")
DAYS = 30           # how many recent days get an hour file
BASELINE_DAYS = 30  # region_hourly tables kept for the days before them (tools/hotspots.py USUAL_DAYS)
FLOOR = 5           # the map's aircraft floor: a cell-hour under it is hatched, not coloured
LICENCE = "ODbL 1.0; derived from adsb.lol"


def is_event_day(ev):
    """A day with a major anomaly event or a burst event (11-14 Dec 2026: every day had both)."""
    if not ev:
        return False
    return any(a.get("tier") == "major" for a in ev.get("anomalies") or []) or bool(ev.get("bursts"))


def slim(day, hourly_rows, region_rows):
    """The day's hour file from the hourly table's rows (dicts with h3, hour, aircraft, bad_nacp_live) and the
    region_hourly rows (h3, hour, aircraft, bad_live_aircraft), or None for region_rows before 17 Nov 2026."""
    hours = [[] for _ in range(24)]
    for r in hourly_rows:
        bad = r.get("bad_nacp_live") or 0
        if bad > 0 and 0 <= r["hour"] < 24:
            hours[r["hour"]].append([r["h3"], int(r["aircraft"]), int(bad)])
    for rows in hours:
        rows.sort()
    summary = None
    if region_rows is not None:
        summary = [{"aircraft": 0, "bad": 0, "regions_bad": 0} for _ in range(24)]
        for r in region_rows:
            h = r["hour"]
            if not 0 <= h < 24:
                continue
            s, bad = summary[h], int(r.get("bad_live_aircraft") or 0)
            s["aircraft"] += int(r.get("aircraft") or 0)
            s["bad"] += bad
            s["regions_bad"] += 1 if bad else 0
    return {"day": day, "licence": LICENCE, "floor": FLOOR, "cols": ["h3", "aircraft", "bad_live"],
            "note": "Replay of a finished UTC day, not live. Each hour lists the cells where at least one aircraft had "
                    "severe GPS error (worse than 93 m) that hour; aircraft counts are per cell, and the hour totals "
                    "count each aircraft once in every region (H3 resolution 2) it flew through.",
            "hours": hours, "summary": summary}


def read_rows(path, cols):
    import pyarrow.parquet as pq
    return pq.read_table(path, columns=cols).to_pylist()


def sync_sources(cache, days, token, baseline=()):
    """Fetch <day>.hourly.parquet and <day>.region_hourly.parquet for these days, and <day>.region_hourly.parquet for
    the baseline days, into cache (only new or changed ones); remove cached files for days no longer wanted. Returns
    {name: path} of what is on hand."""
    import fetch_release_files as F
    os.makedirs(cache, exist_ok=True)
    mpath = os.path.join(cache, "manifest.json")
    try:
        with open(mpath, encoding="utf-8") as f:
            manifest = json.load(f)
    except (OSError, ValueError):
        manifest = {}
    names = {f"{d}.{k}.parquet" for d in days for k in ("hourly", "region_hourly")}
    names |= {f"{d}.region_hourly.parquet" for d in baseline}
    want = {}
    for month in sorted({d[:7] for d in list(days) + list(baseline)}):
        try:                                           # a missing month leaves its days out
            req = urllib.request.Request(f"https://api.github.com/repos/{REPO}/releases/tags/pnt-data-{month}",
                                         headers={"Accept": "application/vnd.github+json", "User-Agent": "noise-floor",
                                                  **({"Authorization": f"Bearer {token}"} if token else {})})
            with urllib.request.urlopen(req, timeout=60) as r:
                rel_id = json.load(r)["id"]
            for a in F.api_pages(f"https://api.github.com/repos/{REPO}/releases/{rel_id}/assets?per_page=100", token):
                if a["name"] in names:
                    want[a["name"]] = [a["size"], a["updated_at"], a["browser_download_url"]]
        except Exception as e:  # noqa: BLE001
            print(f"site_hours: no listing for pnt-data-{month}: {e}", flush=True)
    have = {}
    for n, (size, upd, url) in sorted(want.items()):
        dest = os.path.join(cache, n)
        if manifest.get(n) == [size, upd] and os.path.exists(dest) and os.path.getsize(dest) == size:
            have[n] = dest
            continue
        try:
            F.fetch(url, dest, size)
            manifest[n] = [size, upd]
            have[n] = dest
        except Exception as e:  # noqa: BLE001 - the day goes without an hour file this time
            print(f"site_hours: could not fetch {n}: {e}", flush=True)
            if os.path.exists(dest):
                have[n] = dest                      # the copy from the last deploy
    for n in list(manifest):
        if n not in names:
            manifest.pop(n, None)
            p = os.path.join(cache, n)
            if os.path.exists(p):
                os.remove(p)
    with open(mpath, "w", encoding="utf-8") as f:
        json.dump(manifest, f)
    return have


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    n = DAYS
    if "--days" in args:
        i = args.index("--days")
        n = int(args[i + 1])
        del args[i:i + 2]
    if len(args) not in (1, 2):
        sys.exit(__doc__)
    cache = os.path.join(args[0], "hours")
    site = args[1] if len(args) == 2 else os.path.join(ROOT, "site")
    with open(os.path.join(site, "data", "gnss", "days.json"), encoding="utf-8") as f:
        index = json.load(f)
    listed = [d["day"] for d in (index.get("days") if isinstance(index, dict) else index)]
    recent = listed[-n:]
    chosen = []
    for day in recent:
        try:
            with open(os.path.join(site, "data", "events", f"{day}.json"), encoding="utf-8") as f:
                ev = json.load(f)
        except (OSError, ValueError):
            ev = None
        if is_event_day(ev):
            chosen.append(day)
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    first = min(chosen) if chosen else None
    baseline = [d for d in listed if first and d < first][-BASELINE_DAYS:]
    have = sync_sources(cache, chosen, token, baseline)
    out = os.path.join(site, "data", "hours")
    os.makedirs(out, exist_ok=True)
    written, sizes = [], []
    for day in chosen:
        hp, rp = have.get(f"{day}.hourly.parquet"), have.get(f"{day}.region_hourly.parquet")
        if not hp:
            continue
        rows = read_rows(hp, ["h3", "hour", "aircraft", "bad_nacp_live"])
        reg = read_rows(rp, ["h3", "hour", "aircraft", "bad_live_aircraft"]) if rp else None
        path = os.path.join(out, f"{day}.json")
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(slim(day, rows, reg), f, separators=(",", ":"))
        written.append(day)
        sizes.append(os.path.getsize(path))
    for name in os.listdir(out):                       # days that left the window
        if name.endswith(".json") and name != "index.json" and name[:10] not in written:
            os.remove(os.path.join(out, name))
    with open(os.path.join(out, "index.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump({"days": written, "window_days": n, "licence": LICENCE}, f, separators=(",", ":"))
    print(f"site_hours: {len(written)} of {len(recent)} recent days; "
          f"{(sum(sizes) // len(sizes) // 1024) if sizes else 0} KB a day on average", flush=True)


if __name__ == "__main__":
    main()
