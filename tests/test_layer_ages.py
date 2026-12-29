"""tools/layer_ages.py: the newest data of balloons, notices, military aircraft and space weather, and the watcher's sources.
No network. Run as a plain script."""
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import board as B  # noqa: E402
import fetch_release_files as F  # noqa: E402
import layer_ages as L  # noqa: E402

NOW = datetime(2026, 12, 23, 21, 0, tzinfo=timezone.utc)
WATCH = {"schema": "noisefloor-watch-status/1", "generated_at": "2026-12-23T20:53Z", "sources": [
    {"id": "noaa-swpc", "name": "NOAA", "status": "ok", "last_ok": "2026-12-23T20:53Z"},
    {"id": "ukmto", "name": "UKMTO", "status": "failing", "last_ok": "2026-12-07T12:00Z"},
    {"id": "nga-msi", "name": "NGA", "status": "failing", "last_ok": None},
    {"id": "navcen-reports", "name": "NAVCEN reports", "status": "closed", "last_ok": None}]}


def put(folder, name, doc):
    os.makedirs(os.path.dirname(os.path.join(folder, name)), exist_ok=True)
    with open(os.path.join(folder, name), "w", encoding="utf-8") as f:
        json.dump(doc, f)


def test_values():
    with tempfile.TemporaryDirectory() as t:
        rel, site = os.path.join(t, "rel"), os.path.join(t, "site")
        assert set(L.values(rel, site).values()) == {None} and set(L.values(None, site).values()) == {None}
        row = lambda n: [n, 1, "", ""]  # noqa: E731
        put(rel, "release-listing.json", {
            "sonde-data": [row("2026-12-23.sonde.json"), row("2026-12-09.sonde.json"), row("notes.txt")],
            "wmo-sonde-data": [row("2026-12-22.wmo-sonde.json")],
            "milair-data-2026": [row("2026-12-21.milair.json"), row("2026-12-22.milair.json")],
            "cosmic2-data": [row("2026-12-22.cosmic2.json")], "swarm-data": [row("2026-12-20.swarm.json")],
            "swx-data-2026-12": [row("2026-12-21.ground-interference.json"), row("2026-12-22T0000Z.swpc-45day.txt"),
                                 row("2026-12-21T0103Z.swpc-27day.txt")],
            "swx-notices-2026-12": [row("sidc-meu_20261222T1231Z.txt"), row("nrcan-swx_20261108T043245Z.xml")]})
        for name in ("2026-12-23T0000Z.swpc-45day.txt", "sidc-meu_20261223T1238Z.txt"):      # kept at this update, after the listing
            put(rel, name, "")
        put(rel, "faa_gps_tests.json", {"updated": "2026-12-23T19:16Z"})
        put(rel, "gnss-notams-index.json", {"days": {"2026-12-21": {}, "2026-12-22": {}}, "checked_at": "2026-12-23T19:00:00Z"})
        put(rel, "igra-summary.json", {"made": "2026-12-21T11:56:12Z"})
        put(rel, "watch-status.json", WATCH)
        cur = {"generated": "2026-12-23T20:00:00Z", "sources": [{"id": "noaa-swpc", "stale": True, "feeds": [
            {"name": "kp", "stale": True}, {"name": "scales", "stale": False}]},
            {"id": "icao-swx-advisories", "stale": False, "fetched": "2026-12-23T20:00:00Z"},
            {"id": "donki-enlil", "stale": False, "fetched": "2026-12-23T20:00:00Z"}],
            "radiation": {"measured_neutron_monitors": {"stations": [
                {"id": "OULU", "time": "2026-12-23T19:58:00Z", "stale": False}, {"id": "DOMC", "time": "2026-12-23T00:00:00Z", "stale": False}]}},
            "geo": {"magnetopause": {"by_satellite": [{"satellite": "GOES-19", "time": "2026-12-23T19:57:00Z", "stale": False},
                                                      {"satellite": None, "role": "secondary", "stale": True}]}}}
        put(site, "data/swx/hf-beacons.json", {"day": "2026-12-22"})
        put(site, "data/swx/aurora-geoelectric/index.json", {"days": [{"day": "2026-12-22"}, {"day": "2026-12-23"}]})
        put(site, "data/sea/ais-off.json", {"window": {"newest_event_end": "2026-12-19T23:59:46Z"}})
        put(site, "data/swx/current.json", cur)
        v = L.values(rel, site)
        assert v == {"gps_tests_updated": "2026-12-23T19:16Z", "notams_day": "2026-12-22", "sonde_day": "2026-12-23",
                     "wmo_sonde_day": "2026-12-22", "igra_made": "2026-12-21T11:56:12Z", "milair_day": "2026-12-22",
                     "swx_generated": "2026-12-23T20:00:00Z", "watch_generated": "2026-12-23T20:53Z",
                     "cosmic2_day": "2026-12-22", "swarm_day": "2026-12-20", "ground_interference_day": "2026-12-21", "hf_beacons_day": "2026-12-22",
                     "icao_read": "2026-12-23T20:00:00Z", "swx_notice_issued": "2026-12-23T12:38Z",
                     "cme_read": "2026-12-23T20:00:00Z", "swpc_45day_issued": "2026-12-23T00:00Z",
                     "swpc_27day_issued": "2026-12-21T01:03Z", "aurora_geoelectric_day": "2026-12-23",
                     "ais_off_newest_end": "2026-12-19T23:59:46Z", "radiation_newest": "2026-12-23T19:58:00Z",
                     "geo_orbit_newest": "2026-12-23T19:57:00Z"}, v
        old, B.LAYERS = B.LAYERS, L.ROWS
        try:
            assert {r["state"] for r in B.layer_freshness(v, rel, NOW)} == {"ok"}
        finally:
            B.LAYERS = old
        cur["sources"][0]["feeds"][1]["stale"] = True                # NOAA down: a new file without a current reading is not fresh
        put(site, "data/swx/current.json", cur)
        cur["sources"][1]["stale"] = cur["radiation"]["measured_neutron_monitors"]["stations"][0]["stale"] = True
        put(site, "data/swx/current.json", cur)
        w = L.values(rel, site)
        assert w["swx_generated"] is w["icao_read"] is None and w["radiation_newest"] == "2026-12-23T00:00:00Z"
        assert all(B._when(x) for x in v.values()), "board.py reads every one of these"


def test_rows():
    old, B.LAYERS = B.LAYERS, L.ROWS
    try:
        have = {src: "2026-12-22" if unit == "days" else "2026-12-23T20:00Z" for _, _, src, unit, _ in L.ROWS}
        assert {r["state"] for r in B.layer_freshness(have, "", NOW)} == {"ok"}
        assert {r["state"] for r in B.layer_freshness({}, "", NOW)} == {"missing"}
        late = {k: "2026-12-01" for k in have}
        assert {r["state"] for r in B.layer_freshness(late, "", NOW)} == {"stale"}
    finally:
        B.LAYERS = old
    assert len({r[0] for r in L.ROWS}) == len(L.ROWS) and set(r[2] for r in L.ROWS) == set(L.values("", ""))


def test_watch_rows():
    assert F.FILES.match("watch-status.json")
    with tempfile.TemporaryDirectory() as t:
        assert L.watch_rows(t, NOW, B._when) == []
        put(t, "watch-status.json", WATCH)
        rows = {r["key"]: r for r in L.watch_rows(t, NOW, B._when)}
        assert {k: r["state"] for k, r in rows.items()} == {"watch-noaa-swpc": "ok", "watch-ukmto": "stale", "watch-nga-msi": "missing"}
        assert set(rows["watch-ukmto"]) == {"key", "name", "newest", "unit", "allowed", "age", "state"} and rows["watch-ukmto"]["age"] == 393
        assert {r["state"] for r in L.watch_rows(t, NOW + timedelta(hours=49), B._when)} == {"stale"}      # the watcher stopped


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
