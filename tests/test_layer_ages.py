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
            "milair-data-2026": [row("2026-12-21.milair.json"), row("2026-12-22.milair.json")]})
        put(rel, "faa_gps_tests.json", {"updated": "2026-12-23T19:16Z"})
        put(rel, "gnss-notams-index.json", {"days": {"2026-12-21": {}, "2026-12-22": {}}, "checked_at": "2026-12-23T19:00:00Z"})
        put(rel, "igra-summary.json", {"made": "2026-12-21T11:56:12Z"})
        put(rel, "watch-status.json", WATCH)
        cur = {"generated": "2026-12-23T20:00:00Z", "sources": [{"id": "noaa-swpc", "stale": True, "feeds": [
            {"name": "kp", "stale": True}, {"name": "scales", "stale": False}]}]}
        put(site, "data/swx/current.json", cur)
        v = L.values(rel, site)
        assert v == {"gps_tests_updated": "2026-12-23T19:16Z", "notams_day": "2026-12-22", "sonde_day": "2026-12-23",
                     "wmo_sonde_day": "2026-12-22", "igra_made": "2026-12-21T11:56:12Z", "milair_day": "2026-12-22",
                     "swx_generated": "2026-12-23T20:00:00Z", "watch_generated": "2026-12-23T20:53Z"}, v
        cur["sources"][0]["feeds"][1]["stale"] = True                # NOAA down: a new file without a current reading is not fresh
        put(site, "data/swx/current.json", cur)
        assert L.values(rel, site)["swx_generated"] is None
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
