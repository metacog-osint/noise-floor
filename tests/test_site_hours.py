"""Tests for tools/site_hours.py (the map's hour replay files). Run as a plain script."""
import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import site_hours  # noqa: E402


def test_event_day():
    assert not site_hours.is_event_day(None)
    assert not site_hours.is_event_day({"anomalies": [{"tier": "notable"}], "bursts": []})
    assert site_hours.is_event_day({"anomalies": [{"tier": "major"}], "bursts": []})
    assert site_hours.is_event_day({"anomalies": [], "bursts": [{"t0": "01:00"}]})


def test_slim():
    rows = [{"h3": "b", "hour": 3, "aircraft": 7, "bad_nacp_live": 2},
            {"h3": "a", "hour": 3, "aircraft": 2, "bad_nacp_live": 1},     # under the floor: kept, the map hatches it
            {"h3": "c", "hour": 3, "aircraft": 40, "bad_nacp_live": 0},    # no severe error that hour: left out
            {"h3": "a", "hour": 23, "aircraft": 9, "bad_nacp_live": None}]
    reg = [{"h3": "r1", "hour": 3, "aircraft": 50, "bad_live_aircraft": 3},
           {"h3": "r2", "hour": 3, "aircraft": 20, "bad_live_aircraft": 0}]
    d = site_hours.slim("2026-12-14", rows, reg)
    assert d["cols"] == ["h3", "aircraft", "bad_live"] and d["floor"] == 5 and len(d["hours"]) == 24
    assert d["hours"][3] == [["a", 2, 1], ["b", 7, 2]]
    assert d["hours"][23] == [] and d["hours"][0] == []
    assert d["summary"][3] == {"aircraft": 70, "bad": 3, "regions_bad": 1}
    assert d["summary"][4] == {"aircraft": 0, "bad": 0, "regions_bad": 0}
    assert "not live" in d["note"] and d["licence"].startswith("ODbL")
    assert site_hours.slim("2026-11-01", rows, None)["summary"] is None
    text = json.dumps(d)
    for word in ("icao", "hex", "lat", "lon", "flight", "reg"):               # aggregates only
        assert f'"{word}"' not in text


def test_main_window_and_gate():
    tmp = tempfile.mkdtemp()
    try:
        site = os.path.join(tmp, "site")
        os.makedirs(os.path.join(site, "data", "gnss"))
        os.makedirs(os.path.join(site, "data", "events"))
        os.makedirs(os.path.join(site, "data", "hours"))
        days = ["2026-12-10", "2026-12-11", "2026-12-12", "2026-12-13"]
        with open(os.path.join(site, "data", "gnss", "days.json"), "w") as f:
            json.dump([{"day": d} for d in days], f)
        for d, tier in (("2026-12-11", "major"), ("2026-12-12", "notable"), ("2026-12-13", "major")):
            with open(os.path.join(site, "data", "events", f"{d}.json"), "w") as f:
                json.dump({"anomalies": [{"tier": tier}], "bursts": []}, f)
        with open(os.path.join(site, "data", "hours", "2026-11-01.json"), "w") as f:      # left the window: removed
            f.write("{}")
        asked = {}

        def fake_sync(cache, chosen, token, baseline=()):
            asked["days"], asked["baseline"] = list(chosen), list(baseline)
            return {f"{d}.hourly.parquet": "h" for d in chosen}           # no region_hourly: summary None

        def fake_read(path, cols):
            return [{"h3": "x", "hour": 1, "aircraft": 6, "bad_nacp_live": 2}]

        site_hours.sync_sources, site_hours.read_rows = fake_sync, fake_read
        site_hours.main([os.path.join(tmp, "cache"), site, "--days", "3"])
        assert asked["days"] == ["2026-12-11", "2026-12-13"]                # 12-10 outside 3 days; 12-12 no major
        assert asked["baseline"] and asked["baseline"][-1] == "2026-12-10"  # the days before the first hour-file day
        with open(os.path.join(site, "data", "hours", "index.json")) as f:
            idx = json.load(f)
        assert idx["days"] == ["2026-12-11", "2026-12-13"] and idx["window_days"] == 3
        assert sorted(os.listdir(os.path.join(site, "data", "hours"))) == ["2026-12-11.json", "2026-12-13.json", "index.json"]
        with open(os.path.join(site, "data", "hours", "2026-12-13.json")) as f:
            one = json.load(f)
        assert one["hours"][1] == [["x", 6, 2]] and one["summary"] is None
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    test_event_day()
    test_slim()
    test_main_window_and_gate()
    print("site_hours tests passed")
