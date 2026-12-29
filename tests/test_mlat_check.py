"""tools/mlat_check.py: rule E, region rows and place counts on synthetic episodes. Run as a plain script."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import h3  # noqa: E402
import mlat_check as M  # noqa: E402

CELL = h3.latlng_to_cell(33.8, 35.5, 4)          # near Beirut
OTHER = h3.latlng_to_cell(-33.9, 151.2, 4)       # Sydney


def ep(icao, pairs, dis, cls="active", kinds=("slow",), cells=(CELL,)):
    return {"icao": icao, "mlat_pairs": pairs, "mlat_dis": dis, "class": cls, "kinds": list(kinds),
            "victim_cells": list(cells)}


# rule E: >= 2 disagreeing pairs, at least half of the pairs
assert not M.episode_confirmed(ep("a", 1, 1))                 # one pair is never enough
assert M.episode_confirmed(ep("a", 2, 2))
assert M.episode_confirmed(ep("a", 4, 2))                     # exactly half
assert not M.episode_confirmed(ep("a", 5, 2))                 # under half
assert not M.episode_confirmed(ep("a", 0, 0))
assert not M.episode_testable(ep("a", 0, 0))
assert M.episode_testable(ep("a", 1, 0))
# MLAT speed episodes are MLAT detections already: neither testable nor confirmed
assert not M.episode_testable(ep("a", 3, 3, kinds=("speed",)))
assert not M.episode_confirmed(ep("a", 3, 3, kinds=("speed",)))

# region rows: distinct aircraft, active episodes only, by res-2 parent of the victim cells
evs = [ep("a", 3, 3), ep("a", 2, 2),                          # one aircraft twice: counts once
       ep("b", 2, 0),                                         # testable, not confirmed
       ep("c", 2, 2, cls="post"),                             # not active: left out
       ep("d", 0, 0),                                         # not testable
       ep("e", 2, 2, cells=(OTHER,))]
rows = M.region_rows(evs)
r2 = h3.cell_to_parent(CELL, 2)
assert rows[r2] == [2, 1], rows
assert rows[h3.cell_to_parent(OTHER, 2)] == [1, 1]
assert not M.row_confirmed(rows[r2][1])                       # one confirmed aircraft: not a confirmed row
evs.append(ep("f", 6, 4))
rows = M.region_rows(evs)
assert rows[r2] == [3, 2] and M.row_confirmed(rows[r2][1])
assert M.mlat2(evs) == sorted([[r2, 3, 2], [h3.cell_to_parent(OTHER, 2), 1, 1]])

# places: any class but replay is passed in by the caller; distinct aircraft
assert M.place_counts([ep("a", 2, 2, cls="post"), ep("a", 3, 2), ep("b", 1, 0)]) == (2, 1)

print("test_mlat_check: ok")
