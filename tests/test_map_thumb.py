"""Offline test for tools/map_thumb.py (the home page's map of the latest day). Run as a plain script."""
import json
import os
import shutil
import subprocess
import sys
import tempfile

import h3

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import map_thumb as M  # noqa: E402


def test_thumbnail():
    tmp = tempfile.mkdtemp()
    try:
        g = os.path.join(tmp, "data", "gnss")
        os.makedirs(g)
        json.dump([{"day": "2026-10-25", "daily": True}, {"day": "2026-10-26", "daily": True}], open(os.path.join(g, "days.json"), "w"))
        cols = ["h3", "aircraft", "bad_live", "bad_raw", "capable", "capable_bad10", "usual", "usual_n"]
        cells = [[h3.latlng_to_cell(55.0, 20.5, 4), 20, 11, 11, 20, 12, 0, 3],     # 50%: the darkest class
                 [h3.latlng_to_cell(45.0, 30.0, 4), 20, 2, 2, 20, 3, 0, 3],      # 5%: second class
                 [h3.latlng_to_cell(48.0, 10.0, 4), 20, 0, 0, 20, 0, 0, 3],      # quiet
                 [h3.latlng_to_cell(48.5, 11.0, 4), 3, 3, 3, 3, 3, 0, 3],        # under 5 aircraft: not drawn
                 [h3.latlng_to_cell(40.0, -100.0, 4), 20, 15, 15, 20, 15, 0, 3]]  # outside the view
        json.dump({"day": "2026-10-26", "cols": cols, "cells": cells}, open(os.path.join(g, "2026-10-26.json"), "w"))
        land = {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {}, "geometry": {
            "type": "Polygon", "coordinates": [[[0, 40], [30, 40], [30, 60], [0, 60], [0, 40]]]}}]}
        json.dump(land, open(os.path.join(tmp, "data", "land.json"), "w"))
        json.dump({"source": "x", "lines": [[0, [[50, 10], [52, 12]]], [1, [[50, 20], [52, 22]]], [0, [[40, -100], [41, -99]]]]},
                  open(os.path.join(tmp, "data", "borders.json"), "w"))
        r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "map_thumb.py"), tmp], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        assert "2 hexes at 2% or more, 1 quieter" in r.stdout, r.stdout
        light = open(os.path.join(tmp, "data", "today-map.svg"), encoding="utf-8").read()
        dark = open(os.path.join(tmp, "data", "today-map-dark.svg"), encoding="utf-8").read()
        assert "<title>Aircraft GPS loss, 2026-10-26 (UTC)</title>" in light
        assert 'fill="#6e2c0f"' in light and 'fill="#c85f2a"' in light and 'fill="#e3824c"' not in light
        assert light.count('stroke="#66707d"') == 2 and light.count("stroke-dasharray") == 1     # settled and disputed
        assert "M%g,%g" % M.xy(10, 50) in light and "M%g,%g" % M.xy(20, 50) in light     # borders.json is [lat, lon]
        assert "M-" not in light.split('stroke="#66707d"')[0].rsplit("<path", 1)[1]                # no line from outside the view
        assert light.count("<text") == dark.count("<text") == len(M.LABELS) and ">Turkey</text>" in light
        assert 'fill="#ffbd8a"' in dark and 'fill="#0b0e12"' in dark
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_labels_clear():
    """Map labels stay inside the frame with a margin and keep clear of one another."""
    boxes = [(n, M.label_box(n, lon, lat)) for n, lon, lat, _ in M.LABELS]
    for i, (n, a) in enumerate(boxes):
        assert a[0] >= 4 and a[1] >= 4 and a[2] <= M.W - 4 and a[3] <= M.H - 4, (n, a)
        for m, b in boxes[i + 1:]:
            assert a[2] + 4 < b[0] or b[2] + 4 < a[0] or a[3] + 4 < b[1] or b[3] + 4 < a[1], (n, m)


def test_real_borders_follow_land():
    """The committed border lines, read in their own order, run over land in the committed coastline."""
    site = os.path.join(ROOT, "site", "data")
    lines = json.load(open(os.path.join(site, "borders.json"), encoding="utf-8"))["lines"]
    rings = [r for f in json.load(open(os.path.join(site, "land.json"), encoding="utf-8"))["features"]
             for p in ([f["geometry"]["coordinates"]] if f["geometry"]["type"] == "Polygon" else f["geometry"]["coordinates"])
             for r in p[:1]]

    def land(lo, la):
        hit = False
        for r in rings:
            for (x0, y0), (x1, y1) in zip(r, r[1:] + r[:1]):
                if (y0 > la) != (y1 > la) and lo < (x1 - x0) * (la - y0) / (y1 - y0) + x0:
                    hit = not hit
        return hit
    mids = [ln[len(ln) // 2] for cls, ln in lines if cls == 0 and len(ln) > 20]
    assert sum(land(lo, la) for la, lo in mids) >= 0.9 * len(mids) > 10, len(mids)


def main():
    test_thumbnail()
    test_labels_clear()
    test_real_borders_follow_land()
    print("test_map_thumb: ok (3 tests)")


if __name__ == "__main__":
    main()
