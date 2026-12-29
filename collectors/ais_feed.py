#!/usr/bin/env python3
"""ais_feed.py: run the PC's all-day AIS streams side by side until the next 23:00 local time.

  openwaters   collectors/openwaters_stream.py, always
  aisstream    collectors/aisstream_ais.py, until aisstream.io shuts down on 31 December 2026 at 00:00 UTC (its
               documentation; registry row `aisstream`)

Each collector is a separate process with its own output folder, so one failing doesn't stop the other. A collector that
ends early with an error is started again after RETRY_S for the time that is left; one that ends cleanly (its time is up,
or a STOP file) is not. Used by collectors/run_aisstream.cmd.

  python collectors/ais_feed.py 23:00
  python collectors/ais_feed.py 23:00 --dry-run     # print what would run
"""
import argparse
import datetime as dt
import os
import subprocess
import sys
import time

from hours_until import hours_until

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = {"aisstream": "aisstream_ais.py", "openwaters": "openwaters_stream.py"}
AISSTREAM_CLOSES = dt.datetime(2026, 12, 31, tzinfo=dt.timezone.utc)
MIN_HOURS = 0.1            # don't start a stream for its last few minutes
RETRY_S = 600
NO_KEY = 3                 # aisstream_ais.py: no API key set, so a retry can't help


def feeds(now_utc, hours):
    """{feed: hours} to run from now_utc when the streams end in `hours`."""
    left = round((AISSTREAM_CLOSES - now_utc).total_seconds() / 3600, 2)
    return {**({"aisstream": min(hours, left)} if left >= MIN_HOURS else {}), "openwaters": hours}


def command(feed, hours):
    return [sys.executable, os.path.join(HERE, SCRIPTS[feed]), "--hours", f"{hours:.2f}"]


def say(*a):
    print(dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "ais_feed:", *a, flush=True)


def run(plan, command=command, retry_s=RETRY_S, poll_s=5.0, min_hours=MIN_HOURS):
    """Run every feed in `plan` ({feed: hours}) and wait for them. Returns 0, or the last error code of a feed that failed."""
    t0 = time.time()
    ends = {f: t0 + h * 3600 for f, h in plan.items()}
    start_at, procs, rc = {f: t0 for f in plan}, {}, {}
    while start_at or procs:
        for f in [f for f, t in start_at.items() if time.time() >= t]:
            del start_at[f]
            left = (ends[f] - time.time()) / 3600
            say(f"starting {f} for {left:.2f} h")
            procs[f] = subprocess.Popen(command(f, left))
        for f, p in list(procs.items()):
            code = p.poll()
            if code is None:
                continue
            del procs[f]
            rc[f] = code
            again = code not in (0, NO_KEY) and ends[f] - time.time() - retry_s > min_hours * 3600
            say(f"{f} ended with exit code {code}" + (f"; starting it again in {retry_s:.0f} s" if again else ""))
            if again:
                start_at[f] = time.time() + retry_s
        if start_at or procs:
            time.sleep(poll_s)
    return max((c for c in rc.values() if c != NO_KEY), key=abs, default=0)


def main(argv=None):
    ap = argparse.ArgumentParser(description="run the all-day AIS streams until the next local HH:MM")
    ap.add_argument("hhmm", nargs="?", default="23:00", help="local time of day the streams end (default 23:00)")
    ap.add_argument("--dry-run", action="store_true", help="print the feeds and hours, then exit")
    a = ap.parse_args(argv)
    plan = feeds(dt.datetime.now(dt.timezone.utc), hours_until(dt.datetime.now(), a.hhmm))
    if a.dry_run:
        for f, h in plan.items():
            print(f"{f} {h:.2f}")
        return 0
    return run(plan)


if __name__ == "__main__":
    sys.exit(main())
