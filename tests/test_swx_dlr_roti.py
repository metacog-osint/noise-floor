"""DLR IMPC one-minute ROTI reduced to cells (tools/swx_dlr_roti.py), against a made-up file in DLR's shape.
No DLR data is kept in this repository: the file below is invented, with the keys of the real one.
Run as a plain script: python tests/test_swx_dlr_roti.py"""
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import swx_dlr_roti as D  # noqa: E402
import swx_now as X  # noqa: E402

NOW = datetime(2026, 12, 11, 3, 56, tzinfo=timezone.utc)


def link(lon, lat, rcv, sat, roti):
    return {"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, lat]},
            "properties": {"rcv": rcv, "sat": sat, "roti": roti, "azimuth_deg": 90.0, "elevation_deg": 45.0}}


def doc(links, end="2026-12-11T03:54:00"):
    return {"metadata": {"product": "Maps of the rate of TEC index (ROTI) max for Global region", "max_vtec_rate_tecu": 20.0,
                         "temporal_coverage": {"start_time": "2026-12-11T03:53:00", "end_time": end,
                                               "integration_time": "1 minute", "reference_system": "UTC"},
                         "integrated_gnss_stations": {"type": "FeatureCollection", "features": links}},
            "data": []}


LINKS = [
    # cell 10..12 N, 40..42 E: three stations; AAAA is listed under two networks and counts once
    link(40.5, 10.5, "AAAA00XXX0_IGS", "G01", 0.30), link(40.5, 10.5, "AAAA00XXX0_EUREF", "G01", 0.30),
    link(41.0, 11.0, "BBBB_RTCM3_UNAVCO", "G02", 0.50), link(41.5, 11.5, "CCCC00XXX0_IGS", "G03", 0.90),
    # cell 0..2 N, 100..102 E: two stations, one reading high on both its satellites -> the lower station
    link(100.5, 0.5, "NOISY_RTCM3_UNAVCO", "G04", 4.0), link(101.0, 1.0, "NOISY_RTCM3_UNAVCO", "G05", 6.0),
    link(101.5, 1.5, "GOOD00XXX0_IGS", "G04", 0.12),
    # cell 50..52 N, 10..12 E: one station on two satellites -> no value, however high
    link(10.5, 50.5, "SOLO00XXX0_IGS", "G06", 3.0), link(11.0, 51.0, "SOLO00XXX0_IGS", "G07", 3.1),
    # cell -34..-32, -72..-70: a slip above the clip beside a good link -> one station left, no value
    link(-71.0, -33.0, "SLIP00XXX0_IGS", "G08", 534.0), link(-71.5, -33.5, "DDDD00XXX0_IGS", "G08", 0.2),
    # unusable rows: counted, never fatal
    link(0.0, 0.0, "EEEE00XXX0_IGS", "G09", -1.0), {"type": "Feature", "geometry": None, "properties": {}},
    # the grid's edges
    link(180.0, 90.0, "FFFF00XXX0_IGS", "G10", 0.2), link(179.5, 89.5, "GGGG00XXX0_IGS", "G10", 0.4),
]

block, layer = D.reduce(doc(LINKS), NOW, (X.BANDS, X.LONS))
assert block["start"] == "2026-12-11T03:53:00Z" and block["end"] == "2026-12-11T03:54:00Z" and block["fetched"] == "2026-12-11T03:56:00Z"
assert block["kind"] == "measured" and block["stale"] is False and block["valid_for_s"] == 5400
assert block["links_left_out"] == 3 and block["links_listed_twice"] == 1 and block["links"] == 11, block
assert block["stations"] == 9 and block["cells"] == 3 and block["cells_without_value"] == 2, block
cells = {(c[0], c[1]): c for c in layer["cells"]}
assert layer["columns"] == ["lat", "lon", "stations", "roti"] and layer["cell_deg"] == 2
assert cells[(11, 41)] == [11, 41, 3, 0.5]                 # the median station of three; AAAA counted once
assert cells[(1, 101)] == [1, 101, 2, 0.12]                # the lower of two stations: one receiver cannot set a cell
assert (51, 11) not in cells and (-33, -71) not in cells   # one station, or one left after the clip: no value, not quiet
assert cells[(89, 179)] == [89, 179, 2, 0.2]               # 90 N and 180 E fall in the last cell
assert block["max_cell"] == {"roti": 0.5, "stations": 3, "at": [11, 41]}
assert block["median_link"] == 0.5, block["median_link"]     # the middle of the eleven kept links

# the labels: ROTI keeps Noisefloor's wording, is called measured, and is never an S4 value or a comparable ROTI
assert "ROTI, a measured TEC fluctuation index" in block["label"] and "1 Hz" in block["label"]
assert "not an S4 value" in block["note"] and "do not compare with the 30-second ROTI" in block["note"] and "not quiet" in block["note"]
assert "We thank DLR who is maintaining the IMPC services." in block["credit"] and "not an official DLR product" in block["credit"]
assert "Ionosphere Monitoring and Prediction Center (IMPC)" in block["credit"] and "German Aerospace Center (DLR) at the Neustrelitz location" in block["credit"]
assert block["licence"] == "https://impc.dlr.de/about/license-agreement" == layer["licence"]
# derived values only: no receiver, satellite or link point leaves the module
out = json.dumps([block, layer])
assert not any(w in out for w in ("AAAA", "NOISY", "G04", "azimuth", "elevation_deg", "features"))

# sectors: 18, each with what looked there; none is "quiet" for lack of links
sec = {s["sector"]: s for s in block["sectors"]}
assert len(sec) == 18
af = sec["Europe and Africa, low north latitudes"]
assert af["links"] == 3 and af["stations"] == 3 and af["cells"] == 1 and af["max_cell"] == 0.5 and af["at"] == [11, 41], af
empty = sec["Americas, high north latitudes"]
assert empty["links"] == 0 and empty["median_link"] is None and empty["max_cell"] is None and empty["cells"] == 0
assert sum(s["links"] for s in sec.values()) == block["links"]          # every link falls in exactly one sector

# a stale window, an empty file and a broken read: no values, the source marked stale, never an exception
for bad, word in ((doc(LINKS, end="2026-12-11T03:30:00"), "26 min before"), (doc([]), "no usable links"), ({"metadata": {}}, "start_time")):
    b, l, src = D.collect(NOW, getter=lambda bad=bad: json.dumps(bad).encode())
    assert b is None and l is None and src["stale"] is True and word in src["error"], src


def boom():
    raise OSError("timed out")


b, l, src = D.collect(NOW, getter=boom)
assert b is None and src == {"id": "dlr-impc-roti", "publisher": D.PUBLISHER, "licence": D.LICENCE, "credit": D.CREDIT,
                             "url": D.PRODUCT_PAGE, "licence_url": D.LICENCE_URL, "fetched": None, "stale": True, "error": "timed out"}
b, l, src = D.collect(NOW, getter=lambda: json.dumps(doc(LINKS)).encode())
assert b and src["stale"] is False and src["fetched"] == "2026-12-11T03:56:00Z" and src["error"] is None

# the layer file sits beside current.json and is removed when there is no current reading
with tempfile.TemporaryDirectory() as tmp:
    path = D.write_layer(tmp, layer)
    assert json.load(open(path, encoding="utf-8"))["cells"] == layer["cells"]
    D.write_layer(tmp, None)
    assert not os.path.exists(path)

# in the contract file: under scintillation.roti_1hz, a source row either way, and nothing else moved
raw, meta = X.fetch_all(raw_dir=os.path.join(ROOT, "tests", "fixtures", "swx_now"), now=NOW)
base = X.build(raw, meta, NOW)
assert "roti_1hz" not in base["scintillation"] and not [s for s in base["sources"] if s["id"] == "dlr-impc-roti"]
cur = D.attach(X.build(raw, meta, NOW), D.collect(NOW, (X.BANDS, X.LONS), getter=lambda: json.dumps(doc(LINKS)).encode()), X.SITE_URL)
r = cur["scintillation"]["roti_1hz"]
assert r["cells"] == 3 and r["map"] == "https://noisefloor.theintelligence.company/data/swx/roti_1hz.json" and len(r["sectors"]) == 18
assert [s for s in cur["sources"] if s["id"] == "dlr-impc-roti"][0]["stale"] is False
gone = D.attach(X.build(raw, meta, NOW), D.collect(NOW, getter=boom), X.SITE_URL)
assert D.attach(X.build(raw, meta, NOW), None, X.SITE_URL) == base      # a build from saved files adds nothing
assert "roti_1hz" not in gone["scintillation"] and [s for s in gone["sources"] if s["id"] == "dlr-impc-roti"][0]["stale"] is True
for k in base:
    if k not in ("scintillation", "sources"):
        assert cur[k] == base[k], k
assert cur["effects"] == base["effects"]                   # a measured index feeds no effect line
print("ok")
