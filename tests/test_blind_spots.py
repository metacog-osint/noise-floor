"""Offline tests for tools/blind_spots.py. Run as a plain script: python tests/test_blind_spots.py"""
import csv
import gzip
import json
import os
import shutil
import sys
import tempfile

import h3

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import agreement as A  # noqa: E402
import blind_spots as B  # noqa: E402

COLS = ["h3", "aircraft", "bad_live", "bad_raw", "capable", "capable_bad10", "bad_any"]
GJ_HEAD = "hex,count_good_aircraft,count_bad_aircraft\n"
# Riga region (Baltic: pico area, NISAR area) and one in the open South Pacific (nothing near)
RIGA = h3.latlng_to_cell(56.95, 24.1, 2)
PACIFIC = h3.latlng_to_cell(-40.0, -130.0, 2)


def kids(region, k):
    return sorted(h3.cell_to_children(region, 4))[:k]


def nf_map(day, cells):
    return {"day": day, "cols": COLS, "cells": [[c, a, b, b, a, 0, b] for c, a, b in cells]}


def gj_csv(cells):
    return GJ_HEAD + "".join(f"{c},{a - b},{b}\n" for c, a, b in cells)


def jammed(region):
    """GPSJam cells: 12 covered, 3 high."""
    return [(c, 20, 10 if i < 3 else 0) for i, c in enumerate(kids(region, 12))]


def test_day_blind_classes():
    gj = A.read_gpsjam(gj_csv(jammed(RIGA) + jammed(PACIFIC)))
    # Riga: 9 cells with 3+ aircraft, 4 of them 5+ -> thin; Pacific: nothing -> not covered
    nf = A.read_map(nf_map("2026-12-01", [(c, 6 if i < 4 else 3, 0) for i, c in enumerate(kids(RIGA, 9))]))
    assert B.day_blind(nf, gj) == sorted([[RIGA, "thin"], [PACIFIC, "not_covered"]])
    # Riga covered (10 cells): no longer blind; the rule matches agreement.py's coverage_misses
    nf = A.read_map(nf_map("2026-12-01", [(c, 6, 0) for c in kids(RIGA, 10)]))
    assert B.day_blind(nf, gj) == [[PACIFIC, "not_covered"]]
    rows, _, _ = A.day_rows(nf, gj)
    t = A.tally({"2026-12-01": (rows, [[0] * 3 for _ in range(3)], True)})
    assert t["coverage_misses"] == 1
    # GPSJam with only 2 high cells: not jamming scale, not blind
    gj2 = A.read_gpsjam(gj_csv([(c, 20, 10 if i < 2 else 0) for i, c in enumerate(kids(PACIFIC, 12))]))
    assert B.day_blind(nf, gj2) == []


def test_build_sensors_and_files():
    tmp = tempfile.mkdtemp()
    try:
        lay = os.path.join(tmp, "layers")
        os.makedirs(lay)
        with open(os.path.join(lay, "2026-12-02.s6.json"), "w") as f:
            json.dump({"cells": [[RIGA, 0.3, 5]]}, f)
        with open(os.path.join(lay, "2026-12-01.s6.json"), "w") as f:
            json.dump({"cells": []}, f)
        child3 = sorted(h3.cell_to_children(PACIFIC, 3))[0]
        with open(os.path.join(lay, "2026-12-01.cygnss.json"), "w") as f:
            json.dump({"cells": [[child3, 2.0, 30]]}, f)
        with open(os.path.join(lay, "2026-12-03.nisar.json"), "w") as f:
            json.dump({"areas": [{"name": "Baltic and Nordic region", "bbox": [9.0, 53.0, 31.0, 66.0]}], "sites": []}, f)
        blind = {"2026-12-01": [[RIGA, "thin"], [PACIFIC, "not_covered"]], "2026-12-02": [[RIGA, "not_covered"]],
                 "2026-12-03": []}
        out = os.path.join(tmp, "out")
        idx = B.build(blind, out, lay, namer=lambda r: "R" + r[:4])
        assert idx["totals"] == {"blind_region_days": 3, "regions": 2, "regions_no_sensor": 0,
                                 "blind_region_days_no_sensor": 0, "regions_region_scale_only": 1,
                                 "blind_region_days_region_scale_only": 1, "not_covered_days": 2, "thin_days": 1}
        riga, pac = idx["top"]
        assert riga["h3_2"] == RIGA and riga["rank"] == 1 and riga["blind_days"] == 2
        kinds = {s["kind"]: s for s in riga["sensors"]}
        assert kinds["s6"]["raised_days"] == 1 and kinds["s6"]["days_with_file"] == 2
        assert "pico" in kinds and kinds["pico"]["balloon_days"] == 22 and "nisar" in kinds
        assert "radiosonde" in kinds                     # Riga launches radiosondes (IGRA2 / SondeHub)
        assert [s["kind"] for s in pac["sensors"]] == ["cygnss"]
        assert pac["region_scale_only"] and not riga["region_scale_only"]
        assert idx["region_scale_only_top"][0]["h3_2"] == PACIFIC
        # without the CYGNSS hit the Pacific region has no sensor
        os.remove(os.path.join(lay, "2026-12-01.cygnss.json"))
        idx = B.build(blind, out, lay)
        assert idx["top"][1]["no_noisefloor_sensor"] and idx["totals"]["regions_no_sensor"] == 1
        assert idx["no_sensor_top"][0]["h3_2"] == PACIFIC
        with open(os.path.join(out, "blind-spots.csv"), encoding="utf-8") as f:
            lines = f.read().splitlines()
        assert lines[0].startswith("# Comparison: GPSJam")
        rows = list(csv.DictReader(lines[1:]))
        assert [r["h3_2"] for r in rows] == [RIGA, PACIFIC] and rows[1]["no_noisefloor_sensor"] == "yes"
        # no GPSJam cell values: nothing per res-4 cell is written
        text = open(os.path.join(out, "index.json"), encoding="utf-8").read()
        assert not any(c in text for c in kids(RIGA, 12))
    finally:
        shutil.rmtree(tmp)


def test_run_site_reads_agreement_cache():
    tmp = tempfile.mkdtemp()
    try:
        rel, site, cache = (os.path.join(tmp, n) for n in ("rel", "site", "cache"))
        os.makedirs(rel)
        os.makedirs(os.path.join(cache, "agreement-gpsjam"))
        for d in ("2026-12-01", "2026-12-02"):
            with open(os.path.join(rel, f"{d}.map.json"), "w") as f:
                json.dump(nf_map(d, []), f)
        raw = gzip.compress(A.reduce_gpsjam(gj_csv(jammed(PACIFIC))).encode(), mtime=0)
        with open(os.path.join(cache, "agreement-gpsjam", "2026-12-01.csv.gz"), "wb") as f:
            f.write(raw)
        idx = B.run_site(rel, site, cache)
        assert idx["days"] == 1 and idx["totals"]["blind_region_days"] == 1
        assert os.path.exists(os.path.join(site, "data", "blind-spots", "blind-spots.csv"))
        assert len(os.listdir(os.path.join(cache, "blind-spots"))) == 1
        idx2 = B.run_site(rel, site, cache)               # second run from the kept rows
        assert idx2["totals"] == idx["totals"]
        assert os.listdir(os.path.join(cache, "agreement-gpsjam")) == ["2026-12-01.csv.gz"]   # never pruned here
    finally:
        shutil.rmtree(tmp)


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
