"""Offline test for tools/feeder_coverage.py (coverage classes and calibration flags). Run as a plain script."""
import json
import os
import sys
import tempfile

import h3

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import feeder_coverage as C  # noqa: E402
import contracts  # noqa: E402

COLS = ["h3", "aircraft", "bad_live", "bad_raw", "capable", "capable_bad10", "bad_any"]


def kids(lat, lon, n):
    return sorted(h3.cell_to_children(h3.latlng_to_cell(lat, lon, 2), 4))[:n]


def day(cells, d="2026-12-14", cols=COLS):
    return {"day": d, "licence": "ODbL 1.0; derived from adsb.lol", "cols": cols, "cells": cells}


def test_classes():
    busy = h3.latlng_to_cell(55.0, 37.0, 2)            # 12 covered cells, all 5+: covered
    sparse = h3.latlng_to_cell(9.0, 39.0, 2)           # 9 covered cells, 4 with 5+: thin
    blind = h3.latlng_to_cell(52.0, 50.0, 2)           # 4 covered cells, 2 with 5+: not covered
    cells = [[k, 5, 0, 0, 3, 0, 1] for k in kids(55.0, 37.0, 12)]
    cells += [[k, 6 if i < 4 else 3, 0, 0, 1, 0, 0] for i, k in enumerate(kids(9.0, 39.0, 9))]
    cells += [[k, 5 if i < 2 else 4, 0, 0, 1, 0, 0] for i, k in enumerate(kids(52.0, 50.0, 4))]
    cells.append([h3.latlng_to_cell(30.0, 30.0, 4), 2, 0, 0, 1, 0, 0])   # under 3 aircraft: never counted
    land = {h3.latlng_to_cell(0.0, 20.0, 2)}           # a land region with no aircraft: listed, not covered
    obj = C.coverage(day(cells), land=land)
    rows = {r[0]: r for r in obj["regions"]}
    assert obj["cols"][:3] == ["h3_2", "covered", "thin"], obj["cols"]      # coverage/1 columns keep their place
    assert rows[busy][:5] == [busy, 12, False, 12, "covered"], rows[busy]
    assert rows[sparse][:5] == [sparse, 9, True, 4, "thin"], rows[sparse]
    assert rows[blind][:5] == [blind, 4, True, 2, "not_covered"], rows[blind]
    assert rows[next(iter(land))][1:5] == [0, True, 0, "not_covered"]
    assert obj["classes"] == {"covered": 1, "thin": 1, "not_covered": 2}, obj["classes"]
    assert obj["thin"] == 2 and obj["version"] == "coverage/2"          # coverage/1 count: listed with cells, under 10
    assert rows[busy][5] is None                                         # no region_hourly given
    assert C.classify(10, 3) == "covered" and C.classify(9, 3) == "thin" and C.classify(40, 2) == "not_covered"


def test_aircraft_hours_and_flags():
    import pyarrow as pa
    import pyarrow.parquet as pq
    tmp = tempfile.mkdtemp()
    phx = h3.latlng_to_cell(33.4, -112.0, 2)           # inside the bad_any box
    kal = h3.latlng_to_cell(54.7, 20.5, 2)
    pq.write_table(pa.table({"h3": [phx, phx, kal], "hour": [1, 2, 1], "aircraft": [10, 20, 7]}),
                   os.path.join(tmp, "rh.parquet"))
    lk = kids(54.7, 20.5, 3)
    pq.write_table(pa.table({"h3": lk, "heard": [200, 100, 50], "mlat_only": [80, 20, 0]}), os.path.join(tmp, "l.parquet"))
    sbas = {"areas": {"EGNOS (Europe)": {"hours": [{"hour": 3, "state": "outage"}, {"hour": 4, "state": "ok"}]},
                      "WAAS (CONUS)": {"hours": [{"hour": 1, "state": "ok"}]}}}
    cells = [[k, 5, 0, 0, 3, 0, 1] for k in kids(33.4, -112.0, 12) + lk]
    obj = C.coverage(day(cells), land=set(), hours=C.aircraft_hours(os.path.join(tmp, "rh.parquet")),
                     loss=C.loss_regions(os.path.join(tmp, "l.parquet")), sbas=sbas)
    rows = {r[0]: r for r in obj["regions"]}
    assert rows[phx][5] == 30 and rows[kal][5] == 7
    assert rows[phx][6] == ["bad_any_busy_traffic"], rows[phx]
    assert rows[kal][6] == ["position_loss", "sbas"], rows[kal]           # 100 of 350 heard = 28.6%, inside EGNOS
    pl = obj["calibration"][kal][0]
    assert pl == {"id": "position_loss", "share": 28.6, "heard": 350}, pl
    assert obj["calibration"][kal][1] == {"id": "sbas", "area": "EGNOS (Europe)", "hours": [3]}
    assert set(obj["calibration_flags"]) == {"bad_any_busy_traffic", "position_loss", "sbas"}
    assert obj["calibration_flags"]["position_loss"]["direction"] == "under"
    # under the floor of heard aircraft-cells: no position loss flag; a day before bad_any: no bad_any flag
    small = C.coverage(day(cells, cols=COLS[:-1]), land=set(), loss={kal: [299, 290]})
    assert kal not in small["calibration"] and phx not in small["calibration"]


def test_site_block_and_notes():
    phx = h3.latlng_to_cell(33.4, -112.0, 2)
    blind = h3.latlng_to_cell(52.0, 50.0, 2)
    cells = [[k, 5, 0, 0, 3, 0, 1] for k in kids(33.4, -112.0, 12)] + [[kids(52.0, 50.0, 1)[0], 4, 0, 0, 1, 0, 0]]
    blk = C.site_block(day(cells))
    assert blk["covered"] == [phx] and blk["not_covered"] == [blind] and blk["thin"] == []
    assert "bad_any_busy_traffic" in blk["flags"] and blk["calibration"][phx] == [{"id": "bad_any_busy_traffic"}]
    assert C.class_of(blk) == {phx: "covered", blind: "not_covered"}
    worst, cal = C.notes(blk, [phx, blind])
    assert worst == "not_covered"
    assert cal == [{"id": "bad_any_busy_traffic", "text": C.FLAGS["bad_any_busy_traffic"]["text"], "affects": False}]
    assert C.notes(blk, [h3.latlng_to_cell(-40.0, 0.0, 2)])[0] == "not_covered"   # no aircraft at all
    # the map day file written by site_days carries the block last, and read_block finds it without the cells
    import site_days as D
    tmp = tempfile.mkdtemp()
    src, gnss = os.path.join(tmp, "rel"), os.path.join(tmp, "gnss")
    os.makedirs(src); os.makedirs(gnss)
    json.dump(day(cells), open(os.path.join(src, "2026-12-14.map.json"), "w"))
    D.GNSS = gnss
    D.copy_day(src, "2026-12-14")
    out = json.load(open(os.path.join(gnss, "2026-12-14.json")))
    assert out["cells"] == cells and out["coverage"] == json.loads(json.dumps(blk))
    assert C.read_block(os.path.join(gnss, "2026-12-14.json")) == out["coverage"]


def test_countries():
    tmp = tempfile.mkdtemp()
    places = {"places": [["Addis Ababa", 9.03, 38.74, 0, 1], ["Dire Dawa", 9.6, 41.87, 3, 0],
                         ["Islamabad", 33.7, 73.17, 0, 1], ["Karachi", 24.86, 67.01, 0, 0]]}
    p = os.path.join(tmp, "places.json")
    json.dump(places, open(p, "w"))
    cls = {h3.latlng_to_cell(33.7, 73.17, 2): "covered"}
    cs = C.countries(cls, p)
    assert cs["ET"]["class"] == "not_covered" and cs["ET"]["not_covered"] == ["Addis Ababa", "Dire Dawa"], cs["ET"]
    assert cs["PK"]["class"] == "partly" and cs["PK"]["not_covered"] == ["Karachi"], cs["PK"]
    cls[h3.latlng_to_cell(24.86, 67.01, 2)] = "thin"
    assert C.countries(cls, p)["PK"]["class"] == "covered"
    del cls[h3.latlng_to_cell(33.7, 73.17, 2)]
    assert C.countries(cls, p)["PK"]["class"] == "thin"


def test_write_roundtrip():
    tmp = tempfile.mkdtemp()
    m = os.path.join(tmp, "d.map.json")
    k = h3.latlng_to_cell(26.0, 52.0, 4)
    json.dump({"day": "2026-11-02", "cols": ["h3", "aircraft"], "cells": [[k, 4]]}, open(m, "w"))
    out = os.path.join(tmp, "out", "d.coverage.json")
    C.write(m, out, hours_path=os.path.join(tmp, "missing.parquet"))
    got = json.load(open(out, encoding="utf-8"))
    rows = {r[0]: r for r in got["regions"]}
    assert rows[h3.cell_to_parent(k, 2)][:5] == [h3.cell_to_parent(k, 2), 1, True, 0, "not_covered"]
    assert got["day"] == "2026-11-02" and got["aircraft_hours_from"] is None
    contracts.check("coverage", got)
    assert len(got["regions"]) > 2000                   # every land region is listed
    assert "QA" in got["countries"] or "AE" in got["countries"]


if __name__ == "__main__":
    test_classes()
    test_aircraft_hours_and_flags()
    test_site_block_and_notes()
    test_countries()
    test_write_roundtrip()
    print("ok")
