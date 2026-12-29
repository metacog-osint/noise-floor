#!/usr/bin/env python3
"""events_site.py: at deploy, put the newest graded-event counts on the site.

  python3 tools/events_site.py RELEASE_DIR [SITE_DIR]

The PC's daily task builds new days into the events register and puts events-monthly.json in release events-data
(tools/events.py daily --upload). The deploy fetches it into RELEASE_DIR (tools/fetch_release_files.py). When that copy
has the same version as the site's committed file and a later last day, it replaces site/data/events-monthly.json and
every page that shows the counts (Trends) is rendered again from it with tools/build_site.py. Otherwise the committed
file stays. Standard library only.
"""
import json
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAME = "events-monthly.json"


def newer(release_copy, site_copy):
    """True when the release copy should replace the site's: same version, a later last_day, and months present."""
    if not release_copy or not release_copy.get("months"):
        return False
    if site_copy and release_copy.get("version") != site_copy.get("version"):
        return False
    return (release_copy.get("last_day") or "") > ((site_copy or {}).get("last_day") or "")


def pages(src):
    """The pages in site_src that show the counts: those with a {{TABLE:events_...}} or {{EVENTS_...}} placeholder."""
    out = []
    for name in sorted(os.listdir(src)):
        if name.endswith(".html"):
            with open(os.path.join(src, name), encoding="utf-8") as f:
                text = f.read()
            if "{{TABLE:events_" in text or "{{EVENTS_" in text:
                out.append(name)
    return out


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def main():
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__)
    release = sys.argv[1]
    site = sys.argv[2] if len(sys.argv) == 3 else os.path.join(ROOT, "site")
    src, dst = os.path.join(release, NAME), os.path.join(site, "data", NAME)
    rel, cur = load(src), load(dst)
    if not newer(rel, cur):
        print(f"events: site copy kept (last day {(cur or {}).get('last_day')}; release copy "
              f"{(rel or {}).get('last_day') if rel else 'missing'})")
        return
    shutil.copyfile(src, dst)
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import build_site
    if os.path.abspath(site) != os.path.abspath(build_site.OUT):
        sys.exit(f"build_site writes to {build_site.OUT}, not {site}")
    show = pages(build_site.SRC)
    if not show:
        sys.exit("no page in site_src shows the event counts")
    build_site.main(show)
    print(f"events: counts to {rel['last_day']} from release events-data (site copy ended {(cur or {}).get('last_day')})")


if __name__ == "__main__":
    main()
