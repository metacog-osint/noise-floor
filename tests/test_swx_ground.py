"""The aurora model and the modelled geoelectric field in the space weather file (tools/swx_ground.py, contract nf-swx/1).
The maps here are made up in NOAA's formats; none is a real model output. No network.
Run as a plain script: python tests/test_swx_ground.py"""
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import swx_ground as G  # noqa: E402
import swx_now as X  # noqa: E402

T = lambda s: datetime.fromisoformat(s).replace(tzinfo=timezone.utc)  # noqa: E731
NOW = T("2026-12-11T04:05:00")
assert X.GROUND is G                      # the contract builder calls it


# ---- OVATION: a made-up map in NOAA's layout, [longitude 0-359, latitude -90..90, value 0-100]
def ovation(obs="2026-12-11T03:57:00Z", fc="2026-12-11T05:04:00Z"):
    cells = []
    for lon in range(360):
        for lat in range(-90, 91):
            v = 0
            if 200 <= lon <= 320 and 60 <= lat <= 70:
                v = 12
            if 250 <= lon <= 290 and 65 <= lat <= 67:
                v = 60
            if 100 <= lon <= 160 and -70 <= lat <= -62:
                v = 15
            if lon == 180 and lat == 72:
                v = 11
            cells.append([lon, lat, v])
    return {"Observation Time": obs, "Forecast Time": fc, "Data Format": "[Longitude, Latitude, Aurora]", "coordinates": cells}


red = G.reduce_ovation(ovation())
assert (red["observation_time"], red["forecast_time"], red["lead_min"], red["kp_fallback"]) == \
    ("2026-12-11T03:57:00Z", "2026-12-11T05:04:00Z", 67, False)
n, s = red["north"], red["south"]
assert n["max"]["value"] == 60 and n["max"]["lat"] in (65, 66, 67) and -110 <= n["max"]["lon"] <= -70
assert n["reach_10"]["lat"] == 60 and n["reach_50"]["lat"] == 65 and n["reach_50"]["value"] == 60
assert len(n["edge_10"]["equatorward"]) == len(n["edge_10"]["poleward"]) == 72
b = int((-110 + 180) // 5)                 # the 5-degree step that starts at 110 W
assert n["edge_10"]["equatorward"][b] == 60 and n["edge_10"]["poleward"][b] == 70
assert n["edge_50"]["equatorward"][b] == 65 and n["edge_50"]["poleward"][b] == 67
assert n["edge_10"]["equatorward"][0] == 72        # NOAA's longitude 180 is -180 here: the first step
assert n["edge_10"]["equatorward"][36] is None and n["edge_50"]["equatorward"][0] is None     # null where no cell reaches it
assert s["max"]["value"] == 15 and s["reach_10"]["lat"] == -62 and s["reach_50"] is None and s["edge_50"] is None
assert s["edge_10"]["equatorward"][int((100 + 180) // 5)] == -62 and s["edge_10"]["poleward"][int((100 + 180) // 5)] == -70
assert n["cells_10"] == 121 * 11 + 1 and n["cells_50"] == 41 * 3
# the Kp fallback: NOAA's file has no flag, so it is read from the two times
assert G.reduce_ovation(ovation(fc="2026-12-11T03:57:00Z"))["kp_fallback"] is True
assert G.reduce_ovation(ovation(fc="2026-12-11T04:06:00Z"))["kp_fallback"] is True      # 9 minutes: no solar wind is that fast
assert G.reduce_ovation(ovation(fc="2026-12-11T04:12:00Z"))["kp_fallback"] is False     # 15 minutes: a very fast stream

HEMI = """#Aurora Hemispheric Power Tabular Values
# Product: Ovation Aurora Short Term Forecast    http://services.swpc.noaa.gov/text/aurora-nowcast-hemi-power.txt
# Missing Data:  (n/a)
# Cadence:   5 minutes
# Observation        Forecast            North-Hemispheric-Power-Index    South-Hemispheric-Power-Index-GigaWatts
#------------------------------------------------------------------------------------------------
2026-12-11_00:00    2026-12-11_01:05      40      34
2026-12-11_00:40    2026-12-11_01:45      43      36
2026-12-11_00:45    2026-12-11_01:50     n/a     n/a
2026-12-11_03:55    2026-12-11_04:59      21      19
2026-12-11_04:00    2026-12-11_05:04      20      18
"""
rows = G.parse_hemi(HEMI)
assert len(rows) == 4 and rows[-1] == (T("2026-12-11T04:00:00"), T("2026-12-11T05:04:00"), 20, 18)     # the n/a row is left out


# ---- the geoelectric maps: made-up 0.5-degree points in NOAA's GeoJSON layout
def efield(points):
    return {"time_tag": "2026-12-11", "cadence": 60, "product_version": "US-Canada-1D", "type": "FeatureCollection",
            "features": [{"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, lat]},
                          "properties": {"Ex": ex, "Ey": ey, "quality_flag": q, "distance_nearest_station": d}}
                         for lon, lat, ex, ey, q, d in points]}


PTS = [(-139.0, 60.0, 3.0, 4.0, 5, 390.07), (-84.5, 35.5, 30.0, 40.0, 3, 701.6), (-84.5, 30.0, 6.0, 8.0, 5, 10.0),
       (-84.5, 30.5, 0.6, 0.8, 5, 10.0), (-52.5, 47.5, 0.0, 1.0, 5, 17.55), (-100.0, 45.0, float("nan"), 1.0, 5, 1.0),
       (-100.0, 45.5, None, 1.0, 5, 1.0)]
rec = G.reduce_efield(efield(PTS), T("2026-12-11T03:56:30"), 17)
assert rec["cells"] == 5 and rec["map_time"] == "2026-12-11T03:56:30Z" and rec["observatories"] == 17      # no Ex: not a cell
assert rec["max"] == {"mv_km": 50.0, "lat": 35.5, "lon": -84.5, "ex_north": 30.0, "ey_east": 40.0, "quality_flag": 3,
                      "nearest_observatory_km": 702}
assert rec["p99_mv_km"] == 50.0 and rec["median_mv_km"] == 5.0 and rec["quality_flags"] == {"5": 4, "3": 1}
g = rec["grid"]
assert g["lat_edges"] == [25, 30, 35, 40, 45, 50, 55, 60] and g["lon_edges"][0] == -140 and g["lon_edges"][-1] == -50
assert len(g["max_mv_km"]) == 7 and all(len(r) == 18 for r in g["max_mv_km"])
col = int((-84.5 + 140) // 5)
assert g["max_mv_km"][0][col] == 10.0      # latitude 30.0 belongs to the block 25 < lat <= 30
assert g["max_mv_km"][1][col] == 1.0 and g["max_mv_km"][2][col] == 50.0 and g["max_mv_km"][6][0] == 5.0
assert g["max_mv_km"][3][0] is None        # no model cell: null, never zero
assert rec["extent"] == {"lat": [30.0, 60.0], "lon": [-139.0, -52.5]}

LIST = [{"url": f"/json/lists/rgeojson/US-Canada-1D/{n}-17-Efield-US-Canada.json"} for n in
        ("20261211T035330", "20261210T235830", "20261211T035630", "20261211T035030", "20261211T035530")]
got = G.listed(LIST)
assert max(got) == T("2026-12-11T03:56:30") and got[max(got)][1] == 17 and len(got) == 5       # NOAA's list is not in time order

# storm windows: 3 hours either side of a 3-hour window with Kp 5- or more; NOAA's 1-minute estimate opens one too
quiet = {"indices": {"kp_3h": [{"start": "2026-12-11T00:00:00Z", "kp": 4.33}]}, "scales": {"G": {"kp_estimated_now": {"kp": 3.0}}}}
assert G.storm_windows(quiet, NOW) == []
storm = {"indices": {"kp_3h": [{"start": "2026-12-11T00:00:00Z", "kp": 4.67}, {"start": "2026-12-11T03:00:00Z", "kp": 5.33}]},
         "scales": {"G": {}}}
assert G.storm_windows(storm, NOW) == [(T("2026-12-10T21:00:00"), T("2026-12-11T09:00:00"))]
est = {"indices": {"kp_3h": []}, "scales": {"G": {"kp_estimated_now": {"kp": 5.0}}}}
assert G.storm_windows(est, NOW) == [(NOW - timedelta(hours=3), NOW + timedelta(hours=3))]


# ---- a whole run, from a made-up server
class Server:
    def __init__(self, fail=()):
        self.calls, self.fail = [], fail

    def __call__(self, url, timeout=None, tries=None):
        self.calls.append(url)
        if any(f in url for f in self.fail):
            raise RuntimeError("HTTP 503")
        if url == G.OVATION_URL:
            return json.dumps(ovation()).encode()
        if url == G.HEMI_URL:
            return HEMI.encode()
        if url.endswith("rgeojson_US-Canada-1D.json"):
            return json.dumps(LIST).encode()
        if url.endswith("rgeojson.json"):
            return json.dumps([{"url": "/json/lists/rgeojson/InterMagEarthScope/20261211T035630-17-Efield-empirical-EMTF-2024.07-0.5x0.5.json"}]).encode()
        if "035530" in url:                # one map with a wider, stronger field
            return json.dumps(efield([(lon, lat, 300.0 if lat == 60.0 else 80.0, 0.0, 5, 100.0)
                                      for lon in (-110.5, -110.0, -109.5) for lat in (59.5, 60.0)])).encode()
        if "/US-Canada-1D/" in url or "/InterMagEarthScope/" in url:
            return json.dumps(efield(PTS)).encode()
        raise RuntimeError("unexpected " + url)


def current(kp=5.33):
    return {"contract": "nf-swx/1", "generated": G.iso(NOW), "indices": {"kp_3h": [{"start": "2026-12-11T03:00:00Z", "kp": kp}]},
            "scales": {"G": {"kp_estimated_now": {"kp": kp}}}, "sources": [{"id": "noaa-swpc"}],
            "episodes": [{"id": "G-2026-12-11T03:00Z", "scale": "G", "start": "2026-12-11T03:00:00Z", "end": None},
                         {"id": "R-2026-12-11T01:00Z", "scale": "R", "start": "2026-12-11T01:00:00Z", "end": "2026-12-11T01:09:00Z"}]
            if kp >= 4.67 else []}


with tempfile.TemporaryDirectory() as tmp:
    rel, site = os.path.join(tmp, "rel"), os.path.join(tmp, "site")
    srv, cur = Server(), current()
    assert G.add(cur, rel, site, NOW, getter=srv)
    a, e = cur["aurora"], cur["geoelectric"]
    # every block says it is a model, and neither claims an observation
    assert a["kind"] == e["kind"] == "model" and "not an observation of aurora" in a["label"]
    assert "not a measured field" in e["label"] and "not a measured" in e["label"] and e["unit"] == "mV/km"
    assert a["stale"] is False and a["lead_min"] == 67 and a["kp_fallback"] is False and "L1" in a["driver"]
    assert a["thresholds"] == [10, 50] and (a["lon_start"], a["lon_step"]) == (-180, 5) and a["north"]["reach_10"]["lat"] == 60
    hp = a["hemispheric_power"]
    assert (hp["north_gw"], hp["south_gw"], hp["lead_min"], hp["rows_today"]) == (20, 18, 64, 4)
    assert hp["north_max_today"] == {"gw": 43, "observation_time": "2026-12-11T00:40:00Z"} and "no levels" in hp["note"]
    assert e["stale"] is False and "Alaska" in e["coverage_note"] and "caution" in e["caution"]
    m1, m3 = e["models"]["us_canada_1d"], e["models"]["conus_3d_emtf"]
    assert m1["stale"] is False and m1["map_time"] == "2026-12-11T03:56:30Z" and m1["max"]["mv_km"] == 50.0 and m3["max"]["mv_km"] == 50.0
    # the storm window (Kp 5+ from 03:00, so 00:00 to 09:00): every listed map inside it is read once; yesterday's is outside
    assert e["sampling"]["storm"] is True and e["sampling"]["windows"] == [{"start": "2026-12-11T00:00:00Z", "end": "2026-12-11T09:00:00Z"}]
    assert e["sampling"]["maps_this_run"] == 3 and e["sampling"]["maps_left"] == 0
    assert not any("20261210T235830" in u for u in srv.calls) and len(srv.calls) == 4 + 2 + 3
    assert m1["max"]["near"] == G.near(35.5, -84.5) and "near" not in rec["max"]      # the place in words, in the file only
    assert m1["max_24h"] == {"mv_km": 300.0, "lat": 60.0, "lon": -110.5, "near": G.near(60.0, -110.5), "map_time": "2026-12-11T03:55:30Z", "maps": 4,
                             "p99_max_mv_km": 300.0}
    # the same G episode id as the file's episodes list; an R episode gets no entry
    assert [x["id"] for x in e["episodes"]] == [x["id"] for x in a["episodes"]] == ["G-2026-12-11T03:00Z"]
    assert e["episodes"][0]["models"]["us_canada_1d"] == {"max": {"mv_km": 300.0, "lat": 60.0, "lon": -110.5, "map_time": "2026-12-11T03:55:30Z"},
                                                           "p99_max": {"mv_km": 300.0, "map_time": "2026-12-11T03:55:30Z"}, "maps": 4}
    assert a["episodes"][0]["hp_north_max"] == {"gw": 21, "observation_time": "2026-12-11T03:55:00Z"} and a["episodes"][0]["hp_rows"] == 2
    assert a["episodes"][0]["reach_10_north"] == {"lat": 60, "lon": -160, "observation_time": "2026-12-11T03:57:00Z"}
    ids = [x["id"] for x in cur["sources"]]
    assert ids == ["noaa-swpc", "swpc-ovation", "swpc-geoelectric"] and not any(x.get("stale") for x in cur["sources"][1:])
    assert all(x["kind"] == "model" and x["error"] is None for x in cur["sources"][1:])
    # reduced form only: no grid of NOAA's travels in the current file
    assert len(json.dumps(a)) < 12000 and len(json.dumps(e)) < 16000
    # the day file and the index
    day = json.load(open(os.path.join(site, "data", "swx", "aurora-geoelectric", "2026-12-11.json"), encoding="utf-8"))
    assert day["contract"] == "nf-swx/1" and day["complete"] is False and day["geoelectric"]["storm_sampled"] is True
    assert day["aurora"]["hemispheric_power"]["rows"] == [["00:00", 65, 40, 34], ["00:40", 65, 43, 36], ["03:55", 64, 21, 19], ["04:00", 64, 20, 18]]
    assert day["aurora"]["hemispheric_power"]["north_max"] == {"gw": 43, "observation_time": "2026-12-11T00:40:00Z"}
    assert day["aurora"]["hemispheric_power"]["kp_fallback_rows"] == 0 and len(day["aurora"]["maps"]) == 1
    d1 = day["geoelectric"]["models"]["us_canada_1d"]
    assert [x[0] for x in d1["samples"]] == ["03:50:30", "03:53:30", "03:55:30", "03:56:30"] and d1["maps"] == 4 and d1["maps_of"] == 1440
    assert d1["max"]["mv_km"] == 300.0 and d1["grid"]["max_mv_km"][6][int((-110.5 + 140) // 5)] == 300.0 and d1["grid"]["max_mv_km"][6][0] == 5.0
    index = json.load(open(os.path.join(site, "data", "swx", "aurora-geoelectric", "index.json"), encoding="utf-8"))
    assert [d["day"] for d in index["days"]] == ["2026-12-11"] and index["days"][0]["hp_north_max_gw"] == 43
    assert index["days"][0]["e_max"]["us_canada_1d"]["mv_km"] == 300.0 and index["days"][0]["reach_10_north_lat"] == 60
    assert os.path.exists(os.path.join(rel, "2026-12-11.swx-aurora-geoelectric.json"))

    # the next run: what is on file is not read again; a quiet run reads only the newest maps
    srv2, cur2 = Server(), current()
    G.add(cur2, rel, site, NOW + timedelta(minutes=5), getter=srv2)
    assert cur2["geoelectric"]["sampling"]["maps_this_run"] == 0 and len(srv2.calls) == 6
    assert cur2["geoelectric"]["models"]["us_canada_1d"]["max_24h"]["maps"] == 4
    srv3, cur3 = Server(), current(kp=2.0)
    G.add(cur3, rel, site, NOW + timedelta(minutes=10), getter=srv3)
    assert cur3["geoelectric"]["sampling"] ["storm"] is False and len(srv3.calls) == 6 and cur3["aurora"]["episodes"] == []

    # NOAA unreachable: both blocks are stale with no values, the sources say why, and nothing raises
    down, cur4 = Server(fail=("swpc.noaa.gov",)), current(kp=2.0)
    assert G.add(cur4, rel, site, NOW + timedelta(minutes=15), getter=down)
    assert cur4["aurora"]["stale"] is True and "north" not in cur4["aurora"] and "hemispheric_power" not in cur4["aurora"]
    assert cur4["geoelectric"]["stale"] is True and "max" not in cur4["geoelectric"]["models"]["us_canada_1d"]
    assert all(x["stale"] and "503" in x["error"] for x in cur4["sources"][1:])
    # one model down: the other is still given, and the source is not marked stale for the whole product
    half, cur5 = Server(fail=("InterMagEarthScope",)), current(kp=2.0)
    G.add(cur5, rel, site, NOW + timedelta(minutes=20), getter=half)
    assert cur5["geoelectric"]["models"]["conus_3d_emtf"]["stale"] is True and cur5["geoelectric"]["models"]["us_canada_1d"]["stale"] is False
    assert cur5["geoelectric"]["stale"] is False and "Empirical EMTF 3-D" in cur5["sources"][2]["error"]
    # an old map is not a current reading: its values are left out
    late, cur6 = Server(), current(kp=2.0)
    G.add(cur6, rel, site, NOW + timedelta(hours=3), getter=late)
    assert cur6["aurora"]["stale"] is True and "north" not in cur6["aurora"] and cur6["geoelectric"]["stale"] is True
    # the day closes 13 hours after it ended and is not changed after that
    G.add(current(kp=2.0), rel, site, T("2026-12-12T13:30:00"), getter=Server(fail=("swpc.noaa.gov",)))
    day = json.load(open(os.path.join(rel, "2026-12-11.swx-aurora-geoelectric.json"), encoding="utf-8"))
    assert day["complete"] is True and day["geoelectric"]["models"]["us_canada_1d"]["maps"] == 4
    before = json.dumps(day, sort_keys=True)
    G.add(current(), rel, site, T("2026-12-12T13:40:00"), getter=Server())
    assert json.dumps(json.load(open(os.path.join(rel, "2026-12-11.swx-aurora-geoelectric.json"), encoding="utf-8")), sort_keys=True) == before
    # offline (the builder's --raw mode): nothing is added and nothing is fetched
    off, cur7 = Server(), current()
    assert G.add(cur7, rel, site, NOW, offline=True, getter=off) is None and "aurora" not in cur7 and off.calls == []

# ---- gaps in NOAA's real-time solar wind: made-up 1-minute rows
def rtsw(now, key, drop=(), back=timedelta(hours=24)):
    out, t = [], now - back
    while t <= now:
        gone = any(a <= t <= b for a, b in drop)
        out.append({"time_tag": t.strftime("%Y-%m-%dT%H:%M:00"), "active": not gone, "source": "X", key: 400.0})
        out.append({"time_tag": t.strftime("%Y-%m-%dT%H:%M:00"), "active": False, "source": "Y", key: 400.0})
        t += timedelta(minutes=1)
    return out


HEAD = "OVATION Prime\nModel_Run Time: 2026-12-11 04:00:00\nObservation Time: 2026-12-11 03:40\nForecast Time: 2026-12-11 04:40\n" \
       "Hemispheric Power: 34.1\nForecast Kp: 4\n 1.0e-03 5.0e+01\n"
assert G.header_lines(HEAD) == {"Model_Run Time": "2026-12-11 04:00:00", "Observation Time": "2026-12-11 03:40",
                                "Forecast Time": "2026-12-11 04:40", "Forecast Kp": "4"}


class WindServer(Server):
    def __call__(self, url, timeout=None, tries=None):
        if url == G.OVATION_TXT_URL:
            self.calls.append(url)
            return HEAD.encode()
        return super().__call__(url, timeout, tries)


with tempfile.TemporaryDirectory() as tmp:
    rel, site = os.path.join(tmp, "rel"), os.path.join(tmp, "site")
    path = os.path.join(rel, "2026-12-11.swx-aurora-geoelectric.json")
    read = lambda: json.load(open(path, encoding="utf-8"))["solar_wind"]  # noqa: E731
    # no gap: nothing but the counts, and the model's header is not asked for
    srv = WindServer()
    G.add(current(kp=2.0), rel, site, NOW, getter=srv, wind=rtsw(NOW, "proton_speed"), mag=rtsw(NOW, "bz_gsm"))
    sw = read()
    assert (sw["speed_gap_min"], sw["bz_gap_min"], sw["speed_checked_min"]) == (0, 0, 236) and sw["speed_gaps"] == []
    assert G.OVATION_TXT_URL not in srv.calls and "ovation_headers" not in sw
    assert not os.path.exists(os.path.join(rel, "2026-12-10.swx-aurora-geoelectric.json"))     # no past day started afresh
    # a 9-minute gap that ended is counted and not listed; Bz missing for the last half hour is open: the header is kept
    wind = rtsw(NOW, "proton_speed", drop=[(T("2026-12-11T01:00:00"), T("2026-12-11T01:08:00"))])
    mag = rtsw(NOW, "bz_gsm", drop=[(T("2026-12-11T03:30:00"), NOW)])
    G.add(current(kp=2.0), rel, site, NOW, getter=WindServer(), wind=wind, mag=mag)
    sw = read()
    assert sw["speed_gap_min"] == 9 and sw["speed_gaps"] == [] and sw["speed"]["missing"] == [["01:00", "01:08"]]
    assert sw["bz_gap_min"] == 26 and sw["bz_gaps"] == [["03:30", "03:55"]]
    assert len(sw["ovation_headers"]) == 1 and sw["ovation_headers"][0]["open_gap_min"] == {"bz": 26}
    # filled in late: the newer answer wins, and a missing file is not read as a gap
    G.add(current(kp=2.0), rel, site, NOW + timedelta(minutes=5), getter=WindServer(), mag=rtsw(NOW + timedelta(minutes=5), "bz_gsm"))
    sw = read()
    assert sw["bz_gap_min"] == 0 and sw["speed_gap_min"] == 9 and sw["speed_checked_min"] == 236 and sw["bz_checked_min"] == 241
    index = json.load(open(os.path.join(site, "data", "swx", "aurora-geoelectric", "index.json"), encoding="utf-8"))
    assert (index["days"][-1]["speed_gap_min"], index["days"][-1]["bz_gap_min"]) == (9, 0)

# a broken reply never fails the build
with tempfile.TemporaryDirectory() as tmp:
    cur8 = current()
    assert G.add(cur8, os.path.join(tmp, "r"), os.path.join(tmp, "s"), NOW, getter=lambda url, timeout=None, tries=None: b"<html>") is not None
    assert cur8["aurora"]["stale"] is True and cur8["geoelectric"]["stale"] is True

# the registry rows exist, with the terms quoted, before anything is published
import csv  # noqa: E402
reg = {r["id"]: r for r in csv.DictReader(open(os.path.join(ROOT, "registry", "sources.csv"), encoding="utf-8"))}
for sid in ("swpc-ovation", "swpc-geoelectric"):
    assert "public domain" in reg[sid]["licence"] and "weather.gov/disclaimer" in reg[sid]["licence"] and "model" in reg[sid]["gives"].lower()
print("test_swx_ground: ok")
