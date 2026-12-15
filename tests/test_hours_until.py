"""collectors/hours_until.py: a stream started at any time ends just before the next nightly start.
Run: python tests/test_hours_until.py"""
import datetime as dt
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "collectors"))
from hours_until import hours_until  # noqa: E402

D = dt.datetime(2026, 12, 15)

# Started in the morning after a shutdown: runs until 23:00 the same day.
assert hours_until(D.replace(hour=7, minute=0), "23:00") == 16.0
# The nightly start at 23:05 is past today's boundary: runs until 23:00 tomorrow.
assert hours_until(D.replace(hour=23, minute=5), "23:00") == 23.92
# The hourly retry at 22:05: under an hour, ends before the nightly start.
assert hours_until(D.replace(hour=22, minute=5), "23:00") == 0.92
# Closer than --min-minutes to the boundary: tomorrow's boundary, not a few minutes.
assert hours_until(D.replace(hour=22, minute=55), "23:00") == 24.08
assert hours_until(D.replace(hour=22, minute=55), "23:00", min_minutes=1) == 0.08
# Midnight boundary and seconds.
assert hours_until(D.replace(hour=23, minute=30, second=36), "00:00") == 0.49
for bad in ("24:00", "12:60", "noon"):
    try:
        hours_until(D, bad)
    except ValueError:
        pass
    else:
        raise AssertionError(f"accepted {bad!r}")
print("ok: hours_until")
