"""Offline tests for tools/sonde_site_rank.py: distances to area boxes, the IGRA2 station list, the join with
SondeHub's sites, the measured-interference cells and the score. No network."""
import json
import os
import sys

import h3

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import sonde_site_rank as R  # noqa: E402

IGRA = """\
AEM00041217  24.4333   54.6500   16.0    ABU DHABI INTERNATIONAL AIRPOR 1983 2026  41351
AEXUAE05467  25.2500   55.3700    4.0    SHARJAH                        1935 1942   2477
ETM00063450   9.0333   38.7500 2354.0    ADDIS ABABA-BOLE               1957 2021  21000
UVM00043243  14.9167    0.0080   17.0    KAVALI                         2019 2026   1609
"""


def test_box_km():
    box = [10.0, 20.0, 20.0, 30.0]
    assert R.box_km(15, 25, box) == 0.0
    assert abs(R.box_km(15, 31, box) - R.km(15, 31, 15, 30)) < 1e-9
    assert abs(R.box_km(21, 25, box) - R.km(21, 25, 20, 25)) < 1e-9
    # across the antimeridian: a box ending at 179 E, a point at 179 W is about 2 degrees away, not 358
    assert R.box_km(0, -179, [-5, 170, 5, 179]) < 250


def test_parse_countries():
    c = R.parse_countries("RS Russia\nKS Korea South\nAE United Arab Emirates\n\n")
    assert c == {"RS": "Russia", "KS": "South Korea", "AE": "United Arab Emirates"}   # RS is Russia here, not Serbia


def test_parse_igra():
    st = R.parse_igra(IGRA)
    assert set(st) == {"41217", "63450", "43243"}            # SHARJAH has no WMO (network M) id
    assert st["41217"]["last_year"] == 2026 and st["41217"]["name"].startswith("Abu Dhabi")
    assert st["63450"]["last_year"] == 2021
    assert st["43243"]["lon"] == 79.99                       # the known IGRA2 position error is fixed


def test_merge_sites():
    st = R.merge_sites(R.parse_igra(IGRA), {
        "41217": {"station_name": "Abu Dhabi", "position": [54.65, 24.43], "rs_types": ["41"]},
        "99999": {"station_name": "Only on SondeHub", "position": [10.0, 50.0]},
        "-12": {"station_name": "Amateur", "position": [0, 0]}})
    assert st["41217"]["sondehub"] and not st["63450"]["sondehub"]
    assert st["99999"]["sondehub"] and st["99999"]["last_year"] is None
    assert "-12" not in st and "00-12" not in st


def test_cell_tables():
    a, b, c = "841f40dffffffff", "841f405ffffffff", "841f401ffffffff"
    days = [([(a, 10, 30.0), (b, 2, 0.0), (c, 6, 5.0)], None) for _ in range(2)]
    days.append(([(a, 10, 30.0)], {"clusters": [{"victim_cells": [[c, 4, 4], [b, 1, 1]]}]}))
    covered, hot = R.cell_tables(days)
    assert covered[a] == 3 and b not in covered and covered[c] == 2
    assert hot == {a}         # a: severe on 3 days; c: spoofed aircraft on one day only; b: one aircraft only
    d = "841f409ffffffff"     # severe on 2 days and spoofed aircraft on a third: 3 days
    days = [([(d, 10, 30.0)], None), ([(d, 10, 30.0)], None), ([(d, 1, 0.0)], {"clusters": [{"victim_cells": [[d, 3, 3]]}]})]
    assert R.cell_tables(days)[1] == {d}
    days = [([], {"clusters": [{"victim_cells": [[c, 3, 3]]}, {"victim_cells": [[c, 5, 5]]}]})] * 2
    assert R.cell_tables(days)[1] == set()   # two clusters on one day count once: 2 days


def test_score_site():
    lat, lon = 30.0, 40.0
    home = h3.latlng_to_cell(lat, lon, 4)
    cells = list(h3.grid_disk(home, 20))
    full = {c: 10 for c in cells}
    areas = [{"id": "x", "box": [29.0, 39.0, 31.0, 41.0]}]
    s = R.score_site(lat, lon, full, [], areas, 10, h3)      # covered every day: no gap
    assert s["gap"] == 0.0 and s["value"] == 0.0
    s = R.score_site(lat, lon, {}, [], areas, 10, h3)        # no aircraft, inside a suspected area
    assert s["gap"] == 1.0 and s["suspected"] == R.SUSPECT_W and s["area"] == "x" and s["value"] == 70.0
    s = R.score_site(lat, lon, {}, [(lat, lon + 0.1)], [], 10, h3)   # measured interference 10 km away
    assert s["measured"] > 0.98 and s["value"] > 98 and s["area"] is None
    s = R.score_site(lat, lon, {}, [(lat + 9, lon)], [], 10, h3)     # past the 700 km horizon
    assert s["measured"] == 0.0 and s["value"] == 0.0


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
