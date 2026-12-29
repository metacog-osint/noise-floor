#!/usr/bin/env python3
"""One-off: fill the SIDC PRESTO and all-quiet messages of the last N days into the swx-notices-YYYY-MM releases.

Walks the SIDC by-date archive one UTC day at a time, one request every few seconds, reuses swx_notices.sidc_messages
and keep, and sends new files with swx_notices.upload. A message already in its month's release is left alone.

    python tools/swx_notices_backfill.py <folder> [--days 400] [--pause 3] [--send]

Without --send the messages are only kept in <folder>. Needs the gh CLI signed in with contents: write for --send.
"""
import json
import os
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import swx_notices as N  # noqa: E402


def release_names(tag):
    r = subprocess.run(["gh", "release", "view", tag, "-R", N.REPO, "--json", "assets"], capture_output=True, text=True, timeout=60)
    return {a["name"] for a in json.loads(r.stdout)["assets"]} if r.returncode == 0 else set()


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "noisefloor-swx-notices-backfill (+https://noisefloor.theintelligence.company)"})
    for k in range(4):
        try:
            return urllib.request.urlopen(req, timeout=30).read()
        except Exception:  # noqa: BLE001
            if k == 3:
                raise
            time.sleep(10 * (k + 1))


def main(argv):
    folder = argv[0]
    days = int(argv[argv.index("--days") + 1]) if "--days" in argv else 400
    pause = float(argv[argv.index("--pause") + 1]) if "--pause" in argv else 3.0
    send = "--send" in argv
    os.makedirs(folder, exist_ok=True)
    today = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    on_release, new = {}, []
    for i in range(days, -1, -1):
        d = today - timedelta(days=i)
        for code in ("presto", "quieta"):
            rows = N.sidc_messages(get(f"{N.SIDC_BASE}{code}/{d.year}/{d.month}/{d.day}"), code)
            for name, data in rows:
                tag = N.tag_of(name)
                if tag not in on_release:
                    on_release[tag] = release_names(tag)
                if name in on_release[tag]:
                    continue
                n = N.keep(folder, name, data)
                if n:
                    new.append(n)
            time.sleep(pause)
        if i % 20 == 0:
            print(f"{d:%Y-%m-%d} read; {len(new)} new so far", flush=True)
    print(f"{len(new)} new messages kept in {folder}", flush=True)
    if send:
        for k in range(0, len(new), 40):
            before = set(os.listdir(folder))
            N.upload(folder, new[k:k + 40], budget=900)
            lost = [n for n in new[k:k + 40] if n not in before or not os.path.exists(os.path.join(folder, n))]
            print(f"sent {k + len(new[k:k + 40])}/{len(new)}; not sent: {len(lost)}", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
