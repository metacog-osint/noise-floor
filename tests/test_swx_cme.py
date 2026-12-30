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

# a run whose record names no CME cannot have a shock record linked to it, and says so once its window has passed
bare = copy.deepcopy(next(r for r in raw["runs"] if r["simulationID"] == "WSA-ENLIL/49971/1"))
bare.update(simulationID="WSA-ENLIL/40001/1", cmeInputs=[], estimatedShockArrivalTime="2026-12-02T00:00Z")
nc = next(f for f in C.forecasts(raw["runs"] + [bare], raw["shocks"], NOW) if f["id"] == "WSA-ENLIL/40001/1")
assert nc["status"] == C.NO_CME and nc["observed"] is None and nc["cmes"] == []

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
# the three reads run on threads, so they arrive in any order: find each by what it asks for, never by position
runs_url = [u for u in urls if "WSAEnlilSimulations?" in u]
ips_url = [u for u in urls if "IPS?" in u]
assert len(urls) == 3 and len(runs_url) == 1 and len(ips_url) == 1 and C.SWPC_ENLIL in urls and all("kauai" not in u for u in urls)
assert "startDate=2026-11-11&endDate=2026-12-12" in runs_url[0] and "location=Earth" in ips_url[0]
o3, _ = C.block({"runs": raw["runs"]}, {"shocks": "x"}, NOW)
assert "shock records were not read" in o3["state"]

# the reading names the version its figures were read from
assert "121" in out["reading"] and "180" in out["reading"] and "doi.org/10.1051/swsc/2018005" in out["reading_source"]["read_from"]

# ---- the kept record: entries are added and completed, never removed
import contextlib
import io
import tempfile
import urllib.error
LATER = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)
ent = C.record_entries({}, out, NOW)
assert len(ent) == len(out["open"]) + len(out["closed"]) and all(e["first_seen"] == "2026-12-11T04:00:00Z" for e in ent.values())
e = ent["2026-12-10T05:53:00-CME-001"]
assert [r["run"] for r in e["runs"]] == ["WSA-ENLIL/49970/1", "WSA-ENLIL/49971/1"] and e["forecast"]["run"] == "WSA-ENLIL/49971/1"
assert e["first_forecast"]["run"] == "WSA-ENLIL/49970/1" and e["status"] == "open" and e["observed"] is None
h = ent["2026-11-30T05:36:00-CME-001+2026-11-30T10:08:00-CME-001"]
assert h["status"] == "arrival observed" and h["observed"]["observed_minus_forecast_h"] == 2.9
assert h["observed"]["observed_minus_first_forecast_h"] is not None
assert C.record_entries(ent, out, LATER) != ent and all(                      # only the forecast whose window closed changes
    v == ent[k] for k, v in C.record_entries(ent, out, NOW).items())
# a later read: the open forecast gets a newer run, and a shock record; an entry the catalogue no longer returns stays
runs2 = [r for r in copy.deepcopy(raw["runs"]) if "2026-12-06T00:00" not in json.dumps(r.get("cmeInputs"))]
newer = copy.deepcopy(next(r for r in runs2 if r["simulationID"] == "WSA-ENLIL/49971/1"))
newer.update(simulationID="WSA-ENLIL/50001/1", modelCompletionTime="2026-12-12T02:00Z", estimatedShockArrivalTime="2026-12-13T20:00Z")
shock = {"activityID": "2026-12-13T22:30:00-IPS-001", "location": "Earth", "eventTime": "2026-12-13T22:30Z", "link": "https://ccmc.gsfc.nasa.gov/DONKI/view/IPS/1/1",
         "submissionTime": "2026-12-14T03:00Z", "instruments": [{"displayName": "ACE: MAG"}], "linkedEvents": [{"activityID": "2026-12-10T05:53:00-CME-001"}]}
out2, _ = C.block({"runs": runs2 + [newer], "shocks": raw["shocks"] + [shock], "swpc": raw["swpc"]}, {}, LATER)
ent2 = C.record_entries(ent, out2, LATER)
assert set(ent) <= set(ent2) and ent2["2026-12-06T00:00:00-CME-001"] == ent["2026-12-06T00:00:00-CME-001"]
e2 = ent2["2026-12-10T05:53:00-CME-001"]
assert e2["first_seen"] == e["first_seen"] and e2["first_forecast"] == e["first_forecast"] and len(e2["runs"]) == 3
assert e2["forecast"]["predicted_arrival"] == "2026-12-13T20:00:00Z" and e2["status"] == "arrival observed" and e2["updated"] == "2026-12-14T12:00:00Z"
assert e2["observed"]["observed_minus_forecast_h"] == 2.5 and e2["observed"]["observed_minus_first_forecast_h"] == round(
    (C.ts("2026-12-13T22:30Z") - C.ts(e["first_forecast"]["predicted_arrival"])).total_seconds() / 3600, 1)
# an observed arrival once kept is not lost when the catalogue stops listing it
ent3 = C.record_entries(ent2, out, LATER)
assert ent3["2026-12-10T05:53:00-CME-001"]["observed"]["arrival"] == "2026-12-13T22:30:00Z" and len(ent3["2026-12-10T05:53:00-CME-001"]["runs"]) == 3
# a failed catalogue read adds nothing and removes nothing
assert C.record_file(ent2, LATER)["kept_from"] == "2026-12-11T04:00:00Z" and "not a score" in C.record_file(ent2, LATER)["note"]

sent = []
def release(doc, code=None):
    def g(url, timeout=10):
        if url == C.RECORD_URL:
            if code:
                raise urllib.error.HTTPError(url, code, "x", None, None) if code != -1 else OSError("no route")
            return doc
        return {"WSAEnlil": raw["runs"], "IPS?": raw["shocks"], "enlil_time": raw["swpc"]}[next(k for k in ("WSAEnlil", "IPS?", "enlil_time") if k in url)]
    return g
with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):       # the collector's own run lines
    rel, site = os.path.join(d, "rel"), os.path.join(d, "site")
    cur = {"sources": [{"id": "noaa-swpc"}]}
    b = C.attach(cur, rel, site, NOW, True, None, release(None, 404), sent.append)       # first run: no file in the release yet
    assert b is cur["cme_forecasts"] and [s["id"] for s in cur["sources"]][1:] == ["donki-enlil", "donki-events", "swpc-enlil"]
    assert len(sent) == 1 and b["record"]["forecasts"] == len(ent) and b["record"]["file"].endswith("/data/swx/cme-forecasts.json")
    first = json.load(open(os.path.join(site, "data", "swx", "cme-forecasts.json"), encoding="utf-8"))
    assert first == json.load(open(os.path.join(rel, "cme-forecasts.json"), encoding="utf-8")) and len(first["forecasts"]) == len(ent)
    C.attach({}, rel, site, NOW, True, None, release(first), sent.append)                 # nothing changed: nothing sent
    assert len(sent) == 1
    # the release holds an entry the cached copy lacks: both are kept, and the joined record is sent
    old = {"id": "2026-09-01T00:00:00-CME-001", "kind": "forecast", "first_seen": "2026-09-01T12:00:00Z", "status": "no arrival listed",
           "runs": [], "forecast": {"predicted_arrival": "2026-09-04T00:00:00Z", "latest": "2026-09-04T07:00:00Z"}, "observed": None}
    C.attach({}, rel, site, NOW, True, None, release(dict(first, forecasts=first["forecasts"][:2] + [old])), sent.append)
    kept = json.load(open(os.path.join(rel, "cme-forecasts.json"), encoding="utf-8"))
    assert len(sent) == 2 and len(kept["forecasts"]) == len(ent) + 1 and kept["kept_from"] == "2026-09-01T12:00:00Z"
    C.attach({}, rel, site, LATER, True, None, release(None, -1), sent.append)            # release unreadable: nothing sent
    C.attach({}, rel, site, LATER, True, None, release(None, 500), sent.append)
    assert len(sent) == 2
    def none(url, timeout=10):                                                            # every source down: the record stays whole
        raise OSError("no route")
    cur4 = {}
    b4 = C.attach(cur4, rel, site, LATER, True, None, none, sent.append)
    assert "not read" in b4["state"] and b4["record"]["forecasts"] == len(ent) + 1 and len(sent) == 2
    assert C.attach({}, rel, site, NOW, True, "some-raw-folder", none, sent.append) is None   # --raw: the key is left out
    def broken(path):
        raise RuntimeError("gh failed")
    assert C.attach({}, rel, site, LATER, True, None, release(first), broken)["record"]    # a failed send never stops the file
print("test_swx_cme: ok")
