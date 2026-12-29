"""Tests of tools/swarm_pcode.py on made-up links: parsing, the drop of a jammed area, and the kinds of cell."""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
import swarm_pcode as Q  # noqa: E402

HEAD = ["G    8 C1C L1C S1C C1W S1W C2W L2W S2W                      SYS / # / OBS TYPES ", "END OF HEADER"]


def obs(prn, s1c, s2w):
    v = [2.2e7, 5.6e8, s1c, 2.2e7, s2w, 2.2e7, 2.0e8, s2w]
    return f"G{prn:02d}" + "".join(f"{x:14.3f}  " if x is not None else " " * 16 for x in v)


def test_parse():
    L = HEAD + ["> 2026 03 02 00 00 20.0000000  0  2", obs(4, 44.66, 24.43), obs(31, 47.33, None),
                "> 2026 03 02 00 00 21.0000000  0  1", obs(4, 44.0, 24.0)]
    t, p, a, b = Q.parse_links(L)
    assert p.tolist() == [4, 31] and a.tolist() == [44.66, 47.33] and b.tolist() == [24.43, 0.0]


def test_median():
    k, m, n = Q.group_median(np.array([2, 1, 2, 2, 1]), np.array([5.0, 1.0, 9.0, 7.0, 3.0]))
    assert k.tolist() == [1, 2] and m.tolist() == [2.0, 7.0] and n.tolist() == [2, 3]


def test_drop_and_classes():
    # one satellite row every 2 deg of longitude along each latitude; every link 12 dB down near 50 N 40 E
    G = Q.cells()
    la, lo = (x.ravel() for x in np.meshgrid(np.arange(-84, 85, 2.0), np.arange(-180, 180, 2.0)))
    n = len(la)
    d = np.degrees(np.arccos(np.clip(Q.C2.unit_ll(la, lo) @ Q.C2.unit_ll(50, 40), -1, 1)))
    drop = np.where(d < 15, 12.0, 0.0)
    q = {"prn": np.tile(np.arange(1, 9), n), "el": np.full(8 * n, 42.0), "t": np.repeat(np.arange(n) * 10.0, 8),
         "s2w": np.repeat(35.0 - drop, 8), "lat": np.repeat(la, 8), "lon": np.repeat(lo, 8)}
    a, o, f = Q.steps(q)
    assert len(f) == n
    z = Q.zeroed(a, o, f)
    assert abs(z[d < 15].mean() - 12) < 1e-6 and abs(z[d >= 15]).max() < 1e-6
    db = Q.field([Q.cell_sums(a, o, z)])
    k = Q.classes(db)
    at = lambda y, x: k[(G["cen"] @ Q.C2.unit_ll(y, x)).argmax()]
    assert at(50, 40) == 3 and at(-25, 135) == 0 and at(50, 75) == 2 and (k == 1).sum() == 0


def test_lost_links_count_as_weak():
    q = {"prn": np.arange(1, 9), "el": np.full(8, 42.0), "t": np.zeros(8), "s2w": np.zeros(8),
         "lat": np.zeros(8), "lon": np.zeros(8)}
    assert len(Q.steps(q)[2]) == 1 and len(Q.steps(q, min_links=9)[2]) == 0


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"):
            f()
    print("ok")
