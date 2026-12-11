"""Forecast CME arrivals (tools/swx_cme.py), from saved NASA DONKI and NOAA SWPC records of 11 Dec 2026, cut down.
Run as a plain script: python tests/test_swx_cme.py"""
import copy
import json
import os
import sys
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import swx_cme as C  # noqa: E402

FIX = os.path.join(ROOT, "tests", "fixtures", "swx_cme")
NOW = datetime(2026, 12, 11, 4, 0, tzinfo=timezone.utc)
raw = {n: json.load(open(os.path.join(FIX, n + ".json"), encoding="utf-8")) for n in ("runs", "shocks", "swpc")}

out, src = C.block(raw, {}, NOW)
assert "forecast" in out["label"].lower() and "not an official forecast" in out["research_note"] and "state" not in out
assert [s["id"] for s in src] == ["donki-enlil", "donki-events", "swpc-enlil"] and not any(s["stale"] for s in src)

# open: the 10 Dec CME, newest run first as the forecast, the earlier run kept; nothing observed is shown
assert len(out["open"]) == 1
f = out["open"][0]
assert f["id"] == "2026-12-10T05:53:00-CME-001" and f["kind"] == "forecast" and f["grade"] == "research"
assert f["predicted_arrival"] == "2026-12-13T16:00:00Z" and f["spread_h"] == 7 and f["impact"] == "minor impact"
assert (f["earliest"], f["latest"]) == ("2026-12-13T09:00:00Z", "2026-12-13T23:00:00Z")
assert f["kp_range"] == {"min": 2, "max": 3, "by_clock_angle_deg": {"90": 2, "135": 3, "180": 3}}
assert f["run"] == "WSA-ENLIL/49971/1" and [r["run"] for r in f["earlier_runs"]] == ["WSA-ENLIL/49970/1"]
assert f["observed"] is None and f["status"] == "open" and f["cmes"][0]["speed_km_s"] == 460.0

# closed: an arrival that NASA's catalogue lists keeps the forecast beside it; one with no shock record says only that
by = {f["id"]: f for f in out["closed"]}
hit = by["2026-11-30T05:36:00-CME-001+2026-11-30T10:08:00-CME-001"]
assert hit["status"] == "arrival observed" and hit["predicted_arrival"] == "2026-12-03T12:00:00Z"
assert hit["observed"]["arrival"] == "2026-12-03T14:55:00Z" and hit["observed"]["observed_minus_forecast_h"] == 2.9
assert hit["observed"]["kind"] == "observed" and hit["observed"]["link"].startswith("https://ccmc.gsfc.nasa.gov/DONKI/view/IPS/")
assert "SOLAR-1: MAG" in hit["observed"]["instruments"]
miss = by["2026-12-06T00:00:00-CME-001"]
assert miss["status"] == "no arrival listed" and miss["observed"] is None and miss["predicted_arrival"] == "2026-12-09T06:00:00Z"
assert not any(f["id"].startswith("2026-12-05T14:36") for f in out["open"] + out["closed"])      # a run with no Earth arrival is no forecast

# a later run that drops the arrival closes the forecast and says so
late = copy.deepcopy(raw["runs"])
x = copy.deepcopy(next(r for r in late if r["simulationID"] == "WSA-ENLIL/49971/1"))
x.update(simulationID="WSA-ENLIL/49999/1", modelCompletionTime="2026-12-11T02:00Z", estimatedShockArrivalTime=None, isEarthMinorImpact=False)
got = C.forecasts(late + [x], raw["shocks"], NOW)
gone = next(f for f in got if f["id"] == "2026-12-10T05:53:00-CME-001")
assert gone["status"] == "latest run gives no arrival at Earth" and gone["predicted_arrival"] is None and len(gone["earlier_runs"]) == 2

# NOAA's run: the saved run has no CME tracer; days from now on only
n = out["noaa_model_run"]
assert n["cme_in_run"] is False and n["cme_tracer_first_at_earth"] is None and n["daily"][0]["day"] == "2026-12-11"
assert all(300 < d["speed_max_km_s"] < 900 for d in n["daily"]) and "not a measurement" in n["note"]
tr = copy.deepcopy(raw["swpc"])
for r in tr:
    r["cloud"] = 0.4 if r["time_tag"] >= "2026-12-13T12" else 0.0
assert C.swpc_run(tr, NOW)["cme_in_run"] is True and C.swpc_run(tr, NOW)["cme_tracer_first_at_earth"][:10] == "2026-12-13"

# a failed read is never an empty forecast list, and never raises
def boom(url, timeout=10):
    raise OSError("no route")
r2, e2 = C.fetch(NOW, boom)
o2, s2 = C.block(r2, e2, NOW)
assert r2 == {} and set(e2) == {"runs", "shocks", "swpc"} and "not read" in o2["state"] and o2["read"] is None
assert all(s["stale"] and s["error"] == "no route" for s in s2) and o2["noaa_model_run"] is None
urls = []
C.fetch(NOW, lambda u, timeout=10: urls.append(u) or [])
assert all("kauai" not in u for u in urls) and "startDate=2026-11-11&endDate=2026-12-12" in urls[0] and "location=Earth" in urls[1]
o3, _ = C.block({"runs": raw["runs"]}, {"shocks": "x"}, NOW)
assert "shock records were not read" in o3["state"]
print("test_swx_cme: ok")
