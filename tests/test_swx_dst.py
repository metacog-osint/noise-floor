"""Which of USGS's two Dst versions is read (tools/swx_dst.py), on made-up minutes shaped like the cases the rule was set on.
Run as a plain script: python tests/test_swx_dst.py"""
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import swx_dst as S  # noqa: E402

T0 = datetime(2026, 12, 10, 0, 0, tzinfo=timezone.utc)


def rows(d4, d3):
    return [(T0 + timedelta(minutes=i), a, b) for i, (a, b) in enumerate(zip(d4, d3))]


def at(i):
    return T0 + timedelta(minutes=i)


def read(r):
    return [S.reading(x, f) for x, f in zip(r["rows"], r["fault"])]


# quiet: Dst4 is the reading
r = S.review(rows([5.0] * 120, [3.0] * 120))
assert r["now"] is None and not r["spikes"] and set(read(r)) == {(5.0, "Dst4")}

# a storm: both jump 46 nT at once, then the two drift 28 nT apart for 5 hours and come back. Every minute is read from Dst4.
fall = [5 + 46.3] * 60 + [51.3 - i * 0.3 for i in range(300)]
part = [5 + 45.9] * 60 + [50.9 - i * 0.3 - min(28, i * 0.4, (300 - i) * 0.4) for i in range(300)]
r = S.review(rows([5.0] * 60 + fall + [-38.0] * 60, [5.0] * 60 + part + [-38.0] * 60))
assert max(abs(a - b) for a, b in zip(fall, part)) >= S.GAP_NT
assert r["now"] is None and not r["spikes"] and not any(r["fault"]) and {v for _, v in read(r)} == {"Dst4"}

# a spike of two minutes in one version is left out, and only there
d4 = [-10.0] * 120
d4[50] = d4[51] = -3284.0
r = S.review(rows(d4, [-8.0] * 120))
assert [(t, v) for t, v, _ in r["spikes"]] == [(at(50), "Dst4"), (at(51), "Dst4")] and r["now"] is None
assert [i for i, x in enumerate(read(r)) if x[0] is None] == [50, 51] and min(v for v, _ in read(r) if v is not None) == -10.0
r = S.review(rows(d4, [None if 40 < i < 60 else -8.0 for i in range(120)]))          # Dst3 absent around it: still left out
assert len(r["spikes"]) == 2
r = S.review(rows([-10.0] * 119 + [-3284.0], [-8.0] * 120))                          # the newest minute
assert len(r["spikes"]) == 1 and read(r)[-1] == (None, None)

# an offset in two minutes, as on 10 Dec 2026: Dst4 is at fault from the first minute of it, and Dst3 is the reading
d4 = [5.1] * 100 + [-21.4] + [-33.9] * 200
r = S.review(rows(d4, [4.8] * 301))
assert r["now"]["version"] == "Dst4" and r["now"]["since"] == at(100) and -40 < r["now"]["step_nt"] < -38 and not r["spikes"]
assert read(r)[99] == (5.1, "Dst4") and read(r)[100] == (4.8, "Dst3") and read(r)[-1] == (4.8, "Dst3")
# it ends with a jump back
r = S.review(rows(d4 + [5.0] * 60, [4.8] * 361))
assert r["now"] is None and read(r)[300][1] == "Dst3" and read(r)[-1] == (5.0, "Dst4")
# or when the gap has stayed small for 6 hours; a shorter lull does not end it
slow = [-33.9 + min(34.0, i * 0.2) for i in range(170)]
r = S.review(rows(d4 + slow + [0.0] * 200, [4.8] * 671))
assert r["now"]["version"] == "Dst4"
r = S.review(rows(d4 + slow + [0.0] * 400, [4.8] * 871))
assert r["now"] is None and read(r)[-1] == (0.0, "Dst4")
# the same in the other version: Dst4 stays the reading
r = S.review(rows([4.8] * 301, d4))
assert r["now"]["version"] == "Dst3" and {v for _, v in read(r)} == {"Dst4"}
# a storm while Dst4 is offset is still read, from Dst3
storm = [4.8 - i * 0.5 for i in range(200)]
r = S.review(rows(d4 + [x - 38.7 for x in storm], [4.8] * 301 + storm))
assert r["now"]["version"] == "Dst4" and read(r)[-1] == (storm[-1], "Dst3")

# an offset that began before the minutes at hand: known only from what an earlier run kept
kept = {"version": "Dst4", "since": T0 - timedelta(days=3), "step_nt": -39.3}
long4, long3 = [-35.0] * 900, [2.0] * 900
r = S.review(rows(long4, long3), kept)
assert r["now"] == kept and set(read(r)) == {(2.0, "Dst3")}
r = S.review(rows(long4, long3))                          # without it nothing says which version moved: no reading
assert r["now"]["version"] == "unknown" and set(read(r)) == {(None, None)}
r = S.review(rows([1.0] * 100 + [1.0 - i * 0.05 for i in range(800)] + [-39.0] * 600, [2.0] * 1500))     # a slow drift, never back
assert r["now"]["version"] == "unknown" and read(r)[0] == (1.0, "Dst4") and read(r)[-1] == (None, None)
# both jump, one after the other, and stay apart: not known which to trust
r = S.review(rows([0.0] * 400, [0.0] * 100 + [-21.0] * 300))
assert r["now"]["version"] == "Dst3"
r = S.review(rows([0.0] * 200 + [30.0] * 200, [0.0] * 100 + [-21.0] * 300))
assert r["now"]["version"] == "unknown" and read(r)[150] == (0.0, "Dst4") and read(r)[-1] == (None, None)

# breaks: a minute or an hour without one version, or without either, stops nothing
d4b = [None if 150 <= i < 190 or i == 20 else x for i, x in enumerate(d4)]
r = S.review(rows(d4b, [None if 180 <= i < 195 else 4.8 for i in range(301)]))
assert r["now"]["version"] == "Dst4" and r["now"]["since"] == at(100) and read(r)[160] == (4.8, "Dst3") and read(r)[185] == (None, None)
assert S.review([])["now"] is None

print("test_swx_dst: ok")
