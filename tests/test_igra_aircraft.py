"""Offline tests for tools/igra_aircraft.py. No network, no h3."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import igra_aircraft as A  # noqa: E402


def station(sid, lat, lon, base, n, hit):
    return {"id": sid, "name": sid, "lat": lat, "lon": lon, "baseline": {"share_affected": base},
            "months": [{"month": "2026-01", "n_all": n, "lost": hit, "cut": 0 if base is not None else None},
                       {"month": "2025-01", "n_all": 99, "lost": 99, "cut": 0}]}


def test_rises_and_aircraft():
    st = A.rises({"stations": [station("A", 55, 24, 0.1, 60, 36), station("R", 55, 24, None, 60, 60),
                               station("S", 55, 24, 0.0, 10, 10)]}, 2026)
    assert list(st) == ["A"] and abs(st["A"][5] - 0.5) < 1e-9       # radar (no share) and too few soundings left out
    at = {"near": (55.5, 24.5), "far": (40.0, 24.0), "edge": (55.0, 28.5)}
    day = {"cols": ["h3", "aircraft", "bad_live"], "cells": [["near", 10, 4], ["far", 50, 50], ["edge", 7, 7]]}
    assert A.aircraft([day, day], st, 250, at.get) == {"A": [20, 8]}        # edge is about 287 km away
    assert A.near(0, 179.5, 0, -179.5, 120)                                 # across the date line


def test_spearman():
    assert A.ranks([3, 1, 1, 2]) == [4, 1.5, 1.5, 3]
    assert abs(A.spearman([1, 2, 3], [10, 20, 30]) - 1) < 1e-9 and abs(A.spearman([1, 2, 3], [3, 2, 1]) + 1) < 1e-9


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
