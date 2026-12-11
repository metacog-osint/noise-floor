"""The current space weather file (tools/swx_now.py, contract nf-swx/1), from saved NOAA SWPC files of 11 Dec 2026.
Run as a plain script: python tests/test_swx_now.py"""
import copy
import json
import os
import sys
import tempfile
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import swx_now as X  # noqa: E402

FIX = os.path.join(ROOT, "tests", "fixtures", "swx_now")
NOW = datetime(2026, 12, 11, 1, 53, 23, tzinfo=timezone.utc)

# NOAA's thresholds
assert [X.g_level(k) for k in (4.33, 4.67, 5.67, 6.67, 7.67, 8.67, 9.0)] == [0, 1, 2, 3, 4, 4, 5]
assert [X.r_level(c) for c in ("C9.9", "M1.0", "M4.9", "M5.0", "X1.0", "X9.9", "X10", "X20", None)] == [0, 1, 1, 2, 3, 3, 4, 5, 0]
assert [X.s_level(p) for p in (None, 9.9, 10, 99, 100, 1000, 10000, 100000, 5e6)] == [0, 0, 1, 1, 2, 3, 4, 5, 5]

raw, meta = X.fetch_all(raw_dir=FIX, now=NOW)
assert not [n for n, m in meta.items() if m["error"]], meta
cur = X.build(raw, meta, NOW)
assert cur["contract"] == "nf-swx/1" and cur["generated"] == "2026-12-11T01:53:23Z" and cur["valid_for_s"] == 10800
G, R, S = (cur["scales"][k] for k in "GRS")
assert (G["now"], R["now"], S["now"]) == (0, 0, 0) and G["text"] == "below G1"
assert G["kp_kind"] in ("observed", "estimated") and G["kp_window_end"] <= "2026-12-11T03:00:00Z", G
assert [d["day"] for d in G["forecast"]] == ["2026-12-11", "2026-12-12", "2026-12-13"] and G["forecast"][2]["kp_max"] == 3.67
assert R["forecast"][0] == {"day": "2026-12-11", "p_r1_r2": 15, "p_r3_plus": 1} and S["forecast"][0]["p_s1_plus"] == 1
kp = cur["indices"]["kp_3h"]
assert all(r["start"] <= cur["generated"] for r in kp) and {r["kind"] for r in kp} <= {"observed", "estimated"}
assert all(f["start"] >= "2026-12-10T23:00:00Z" for f in cur["indices"]["kp_forecast"])   # a forecast never sits in kp_3h
assert cur["indices"]["ap"]["observed"] == {"day": "2026-12-09", "ap": 7} and len(cur["indices"]["ap"]["forecast"]) == 3
assert cur["indices"]["outlook_27d"]["days"][0] == {"day": "2026-12-07", "f107": 135, "ap": 8, "kp_max": 3}
assert cur["solar_wind"]["spacecraft"] == "SOLAR1" and cur["particles"]["satellite"] == "GOES-18"
assert cur["alerts"] and set(cur["alerts"][0]) == {"id", "kind", "code", "issued", "headline", "source_url"}
e = cur["effects"]
assert e["stale"] is False and all(e[k]["level"] == "none" and e[k]["rules"] == [] for k in ("gnss", "hf", "satcom", "spacecraft"))
assert not any(w in json.dumps(e).lower() for w in ("caused", "because of", "explains"))
assert cur["sources"][0]["id"] == "noaa-swpc" and cur["sources"][0]["stale"] is False
assert cur["sources"][1]["stale"] is True          # no ESA nowcast was passed in: never read as quiet

# a storm: NOAA's file says G3 now, R2 in the last 24 hours, S2 now, and G4 forecast
storm = copy.deepcopy(raw)
storm["scales"]["0"]["G"]["Scale"], storm["scales"]["0"]["S"]["Scale"] = "3", "2"
storm["scales"]["-1"]["R"]["Scale"], storm["scales"]["2"]["G"]["Scale"] = "2", "4"
e = X.build(storm, meta, NOW)["effects"]
assert e["gnss"]["rules"] == ["g3", "s2"] and "ntermittent satellite navigation problems may occur (NOAA G3)" in e["gnss"]["text"]
assert "Forecast: NOAA expects G4 on 12 Dec 2026, when" in e["gnss"]["text"]
assert e["hf"]["rules"] == ["r2", "s2", "g3"] and "NOAA R2, reached in the last 24 hours" in e["hf"]["text"]
assert e["spacecraft"]["rules"] == ["g3", "s2"] and e["satcom"]["level"] == "none"

# sources missing: no current reading, never "below"
gone = {k: v for k, v in raw.items() if k not in ("scales", "flare_latest", "protons")}
c = X.build(gone, {**meta, "scales": {"fetched": None, "error": "HTTP 503"}}, NOW)
assert c["effects"]["stale"] is True and c["effects"]["gnss"]["text"] == "No current reading."
assert c["sources"][0]["stale"] is True and c["scales"]["R"]["now"] is None

# day records and the site files; a completed day in the release is kept as it is
days = X.day_records(raw, NOW, cur)
assert days["2026-12-09"]["complete"] is True and days["2026-12-11"]["complete"] is False
assert len(days["2026-12-09"]["kp"]) == 8 and days["2026-12-09"]["g_max"] == 0
with tempfile.TemporaryDirectory() as t:
    rel, site = os.path.join(t, "rel"), os.path.join(t, "site")
    os.makedirs(rel)
    json.dump({"day": "2026-12-09", "complete": True, "kp_max": 9.0, "g_max": 5, "marker": "release"},
              open(os.path.join(rel, "2026-12-09.swx.json"), "w"))
    json.dump({"day": "2026-11-01", "complete": True, "kp_max": 2.0, "g_max": 0}, open(os.path.join(rel, "2026-11-01.swx.json"), "w"))
    out, send = X.write_site(rel, site, cur, days)
    idx = json.load(open(os.path.join(out, "index.json")))
    assert idx["days"][0]["day"] == "2026-11-01" and "2026-12-09" not in send and "2026-12-11" in send
    assert json.load(open(os.path.join(out, "days", "2026-12-09.json")))["marker"] == "release"
    assert json.load(open(os.path.join(out, "current.json")))["contract"] == "nf-swx/1"

# the ESA nowcast reader: derived sector values only, always labelled modelled
grid = "lon,lat\n" + "".join(f"{lon},{lat}\n" for lat in (-45.0, 10.0, 65.0) for lon in (-100.0, 20.0, 120.0))
vals = [120, 30, 40, 50, 610, 70, 80, 90, 850]
hour = "s4,s4_err,sigma_phi,sigma_phi_err,tec,tec_err\n" + "".join(f"{v},1,1,1,1,1\n" for v in vals)
summ = ("valid_utc,captured_utc,global_max_s4,global_max_sigma_phi,n_s4_mod,n_s4_sev,n_sp_mod,n_sp_sev\n"
        "2026-12-10T23:00Z,2026-12-11T00:56Z,0.850,0.1,2,1,0,0\n")
import gzip  # noqa: E402
files = {"summary.csv": summ.encode(), "grid.csv": grid.encode(), "2026/12/ism_20261210T23Z.csv.gz": gzip.compress(hour.encode())}
n = X.s4_nowcast(NOW, getter=lambda u: files[u[len(X.ISM):]])
assert n["label"].startswith("Modelled S4 nowcast") and n["stale"] is False and n["valid"] == "2026-12-10T23:00:00Z"
by = {s["sector"]: s for s in n["sectors"]}
assert by["Asia and Pacific, high north latitudes"]["max_s4"] == 0.85 and by["Asia and Pacific, high north latitudes"]["cells_080"] == 1
assert by["Europe and Africa, low north latitudes"]["cells_050"] == 1 and len(by) == 9
print("test_swx_now: ok")
