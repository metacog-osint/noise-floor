#!/usr/bin/env python3
"""hours_until.py: print the hours from now until the next local HH:MM, for the AIS stream tasks.

The aisstream and BarentsWatch Windows tasks start a stream nightly, at logon, and once an hour as a retry; the task
ignores a new start while a stream is running. A stream therefore has to end just before the nightly start, wherever
it began: a run started at logon after a shutdown, or by the hourly retry after a crash or restart, streams only until
the next 23:00 instead of a fixed 23.75 hours, so the nightly start is never skipped as a duplicate.

If the boundary is less than --min-minutes away, the next day's boundary is used, so a start just before it doesn't
make a stream of a few minutes. Local wall-clock time: on a daylight-saving change day the length is off by an hour
once, which the hourly retry covers.

  python collectors/hours_until.py 23:00        ->  e.g. 15.87
"""
import argparse
import datetime as dt


def hours_until(now, hhmm, min_minutes=10.0):
    h, m = (int(x) for x in hhmm.split(":"))
    if not (0 <= h < 24 and 0 <= m < 60):
        raise ValueError(f"not a time of day: {hhmm}")
    t = now.replace(hour=h, minute=m, second=0, microsecond=0)
    if t - now < dt.timedelta(minutes=min_minutes):
        t += dt.timedelta(days=1)
    return round((t - now).total_seconds() / 3600, 2)


def main(argv=None):
    ap = argparse.ArgumentParser(description="hours from now until the next local HH:MM")
    ap.add_argument("hhmm", nargs="?", default="23:00", help="local time of day (default 23:00)")
    ap.add_argument("--min-minutes", type=float, default=10.0,
                    help="use the next day's boundary when this one is closer than this (default 10)")
    a = ap.parse_args(argv)
    print(f"{hours_until(dt.datetime.now(), a.hhmm, a.min_minutes):.2f}")


if __name__ == "__main__":
    main()
