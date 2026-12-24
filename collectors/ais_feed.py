#!/usr/bin/env python3
"""ais_feed.py: print which AIS feed the PC's stream task should run now, and for how many hours.

aisstream.io shuts down on 31 December 2026 at 00:00 UTC (its documentation; registry row `aisstream`). Until then the
task streams aisstream (collectors/aisstream_ais.py), ending no later than the shutdown. From then on it streams Open
Waters AIS (collectors/openwaters_stream.py). The task also starts once an hour, so the change leaves a gap of at most
an hour. The usual end is the next 23:00 local time (collectors/hours_until.py).

  python collectors/ais_feed.py 23:00        ->  e.g. aisstream 15.87
"""
import argparse
import datetime as dt

from hours_until import hours_until

AISSTREAM_CLOSES = dt.datetime(2026, 12, 31, tzinfo=dt.timezone.utc)
MIN_HOURS = 0.1            # don't start aisstream for its last few minutes


def choose(now_utc, hours):
    """(feed, hours) for a stream starting at now_utc that would otherwise run for `hours`."""
    left = (AISSTREAM_CLOSES - now_utc).total_seconds() / 3600
    if left < MIN_HOURS:
        return "openwaters", hours
    return "aisstream", min(hours, round(left, 2))


def main(argv=None):
    ap = argparse.ArgumentParser(description="which AIS feed to stream now, and for how many hours")
    ap.add_argument("hhmm", nargs="?", default="23:00", help="local time of day the stream ends (default 23:00)")
    a = ap.parse_args(argv)
    feed, h = choose(dt.datetime.now(dt.timezone.utc), hours_until(dt.datetime.now(), a.hhmm))
    print(f"{feed} {h:.2f}")


if __name__ == "__main__":
    main()
