"""Offline tests for tools/agreement_areas.py and the board's use of it. Run: python tests/test_agreement_areas.py"""
import gzip
import json
import os
import sys
import tempfile

import h3

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import agreement_areas as G  # noqa: E402
import board as B  # noqa: E402

BOX = [41.0, 43.0, 34.0, 41.0]
IN = [h3.latlng_to_cell(42.0, 35.0 + i, 4) for i in range(4)]
OUT = h3.latlng_to_cell(50.0, 10.0, 4)


def test_day_sums():
    nf = {IN[0]: (10, 5, 5), IN[1]: (20, 0, 1), OUT: (100, 100, 100)}
    gj = {IN[0]: (40, 4), IN[2]: (10, 1), OUT: (100, 0)}
    s = dict(zip(G.K, G.day_sums(nf, gj, {"A": BOX})["A"]))
    assert (s["nf_ac"], s["nf_bad"], s["gj_ac"], s["gj_bad"]) == (30, 5, 50, 5)          # nothing from outside the box
    assert (s["sh_nf_ac"], s["sh_nf_bad"], s["sh_gj_ac"], s["sh_gj_bad"]) == (10, 5, 40, 4)


def test_differs():
    assert G.differs(29.0, 8.3) and G.differs(4.0, 8.0) and G.differs(4.0, 2.0)          # either way, and at the mark
    assert not G.differs(3.99, 2.0) and not G.differs(1.9, 0.1)                          # close, or both small
    assert G.differs(5.0, 0.0) and not G.differs(None, 5.0)
    few = G.area_row("A", BOX, [100, 50, 100, 5, 0, 0, 0, 0], G.MIN_DAYS - 1)
    assert few["ratio"] == 10.0 and not few["differs"] and few["shared_cells"]["ratio"] is None


def test_site_and_board():
    with tempfile.TemporaryDirectory() as tmp:
        rel, site, cache = (os.path.join(tmp, x) for x in ("rel", "site", "cache"))
        for p in (rel, os.path.join(site, "data"), os.path.join(cache, "agreement-gpsjam")):
            os.makedirs(p)
        days = [f"2026-11-{d:02d}" for d in range(1, 31)] + ["2026-12-01", "2026-12-02"]
        for d in days:
            with open(os.path.join(rel, f"{d}.map.json"), "w") as f:
                json.dump({"cols": ["h3", "aircraft", "bad_live"], "cells": [[IN[0], 10, 5]]}, f)
            if d != "2026-12-02":                                                        # GPSJam's newest day is not kept yet
                with open(os.path.join(cache, "agreement-gpsjam", f"{d}.csv.gz"), "wb") as f:
                    f.write(gzip.compress(f"hex,count_good_aircraft,count_bad_aircraft\n{IN[0]},18,2\n".encode()))
        with open(os.path.join(site, "data", "trend.json"), "w") as f:
            json.dump({"regions": {"Caucasus": {"box": BOX}}}, f)
        assert G.main(["x", "site", rel, site, cache]) == 0
        with open(os.path.join(site, "data", "agreement", "areas.json"), encoding="utf-8") as f:
            text = f.read()
        doc = json.loads(text)
        a = doc["areas"][0]
        assert (doc["first_day"], doc["last_day"], doc["days"]) == ("2026-11-02", "2026-12-01", 30)
        assert (a["noisefloor_share"], a["gpsjam_share"], a["ratio"], a["differs"]) == (50.0, 10.0, 5.0, True)
        assert IN[0] not in text                                                         # sums only, no cell
        areas = [{"name": "Caucasus"}, {"name": "Elsewhere"}]
        B.outside_areas(site, areas)
        assert areas[0]["gpsjam"]["differs"] and areas[0]["gpsjam"]["last_day"] == "2026-12-01" and "gpsjam" not in areas[1]
        B.outside_areas(tmp, areas[1:])                                                  # not built: nothing added
        assert areas[1] == {"name": "Elsewhere"}


if __name__ == "__main__":
    for k, v in list(globals().items()):
        if k.startswith("test_"):
            v()
            print("ok", k)
