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
import contracts  # noqa: E402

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
assert G["kp_kind"] == "observed" and G["kp"] == 1.67 and G["kp_window_end"] == "2026-12-11T00:00:00Z", G
assert [d["day"] for d in G["forecast"]] == ["2026-12-11", "2026-12-12", "2026-12-13"] and G["forecast"][2]["kp_max"] == 3.67
assert [(d["p_active"], d["p_minor"], d["p_moderate"], d["p_strong_extreme"]) for d in G["forecast"]] == [
    (15, 1, 1, 1), (15, 1, 1, 1), (35, 20, 5, 1)] and G["forecast_prob_issued"] == "2026-12-10T22:05:00Z"
for bad in (None, raw["geomag"].split("NOAA Geomagnetic Activity")[0], raw["geomag"].replace("01/01/05", "01/01")):
    g = X.build(dict(raw, geomag=bad), meta, NOW)["scales"]["G"]
    assert "forecast_prob_issued" not in g and all(set(d) == {"day", "max", "kp_max"} for d in g["forecast"]), g
assert R["forecast"][0] == {"day": "2026-12-11", "p_r1_r2": 15, "p_r3_plus": 1} and S["forecast"][0]["p_s1_plus"] == 1
kp = cur["indices"]["kp_3h"]
assert all(r["start"] <= cur["generated"] for r in kp) and {r["kind"] for r in kp} == {"observed"}
assert all(f["start"] >= "2026-12-10T23:00:00Z" for f in cur["indices"]["kp_forecast"])   # a forecast never sits in kp_3h
assert cur["indices"]["ap"]["observed"] == {"day": "2026-12-09", "ap": 7} and len(cur["indices"]["ap"]["forecast"]) == 3
assert cur["indices"]["outlook_27d"]["days"][0] == {"day": "2026-12-07", "f107": 135, "ap": 8, "kp_max": 3}
assert cur["solar_wind"]["spacecraft"] == "SOLAR1" and cur["particles"]["satellite"] == "GOES-18"
assert cur["alerts"] and set(cur["alerts"][0]) == {"id", "kind", "code", "issued", "headline", "source_url",
                                                   "scale", "level", "valid_from", "valid_to"}
assert cur["alerts"][0]["scale"] is None and cur["alerts"][0]["valid_from"] == "2026-12-06T07:05:00Z"   # the alert's Begin Time
e = cur["effects"]
assert e["stale"] is False and all(e[k]["level"] == "none" and e[k]["rules"] == [] for k in ("gnss", "hf", "satcom", "spacecraft"))
assert not any(w in json.dumps(e).lower() for w in ("caused", "because of", "explains"))
assert cur["sources"][0]["id"] == "noaa-swpc" and cur["sources"][0]["stale"] is False
assert cur["sources"][1]["stale"] is True          # no ESA nowcast was passed in: never read as quiet

# NOAA's "estimated" rows are its forecast for the rest of today: never a reading, and a day's forecast is the whole day
late = NOW.replace(hour=3, minute=30)                                         # 00-03 UTC has ended and is not observed yet
am = copy.deepcopy(raw)
am["forecast_3day"] = am["forecast_3day"].replace("00-03UT       1.67 ", "00-03UT       4.67 (G1) ")
am["scales"]["0"]["TimeStamp"], am["flare_latest"][0]["time_tag"] = "03:29:00", "2026-12-11T03:28:00Z"
am["protons"] += [dict(r, time_tag="2026-12-11T03:25:00Z") for r in am["protons"][-12:]]
c = X.build(am, meta, late)
g0 = c["scales"]["G"]["forecast"][0]
assert (g0["day"], g0["kp_max"], g0["max"]) == ("2026-12-11", 4.67, 1), g0     # the highest window has passed; the scales file says 0
assert c["indices"]["kp_3h"][-1]["start"] == "2026-12-10T21:00:00Z" and c["indices"]["kp_forecast"][0]["start"] == "2026-12-11T03:00:00Z"
assert c["episodes"] == [] and c["effects"]["spacecraft"]["level"] == "none"   # a forecast opens no episode
assert "NOAA expects" not in json.dumps(c["effects"])                          # an effect line looks ahead only
early = X.build(dict(am, scales=raw["scales"]), meta, NOW)["effects"]["spacecraft"]["text"]
assert "Forecast: NOAA expects G1 on 11 Dec 2026" in early, early
no_table = X.build(dict(raw, forecast_3day=None), meta, late)                  # the Kp forecast file alone
assert [f["start"] for f in no_table["indices"]["kp_forecast"]][:2] == ["2026-12-11T03:00:00Z", "2026-12-11T06:00:00Z"]
part = dict(raw, forecast_3day=None, kp_forecast=[r for r in raw["kp_forecast"] if r["time_tag"] >= "2026-12-11T03"])
g0 = X.build(part, meta, late)["scales"]["G"]["forecast"][0]
assert g0["kp_max"] is None and g0["max"] == 0, g0                             # part of a day never stands for the day
low = copy.deepcopy(raw)                                                       # the two NOAA products disagree
for k in "123":
    low["scales"][k]["R"].update(MinorProb="5", MajorProb="9")
    low["scales"][k]["S"]["Prob"] = "9"
c = X.build(low, meta, NOW)["scales"]
assert [(d["p_r1_r2"], d["p_r3_plus"]) for d in c["R"]["forecast"]] == [(15, 1)] * 3 and [d["p_s1_plus"] for d in c["S"]["forecast"]] == [1] * 3
c = X.build(dict(low, forecast_3day=None), meta, NOW)["scales"]                # no 3-Day Forecast: the scales file stands in
assert [(d["p_r1_r2"], d["p_r3_plus"]) for d in c["R"]["forecast"]] == [(5, 9)] * 3 and c["S"]["forecast"][0]["p_s1_plus"] == 9

# additions under nf-swx/1: G on every Kp row, the edges, R and S by 3-hour window, hourly GOES values, Ap by day
assert all(r["g"] == X.g_level(r["kp"]) for r in kp + cur["indices"]["kp_forecast"])
assert [e["kp_min"] for e in G["kp_edges"]] == [4.67, 5.67, 6.67, 7.67, 9.0]
r3, s3 = cur["indices"]["r_3h"], cur["indices"]["s_3h"]
assert r3 and all(set(r) == {"start", "max", "flux_max", "peak", "class_max"} and r["start"][11:13] in "00 03 06 09 12 15 18 21" for r in r3)
assert max(r["max"] for r in r3) == 0 and max(r["max"] for r in s3) == 0 and "pfu_max" in s3[0]
assert r3[-1]["start"] == "2026-12-11T00:00:00Z" and r3[-1]["class_max"].startswith("B")
ser = cur["particles"]["series"]
assert ser[-1]["start"] == "2026-12-11T01:00:00Z" and ser[-1]["electrons_2mev_max"] > 100 and ser[-1]["protons_10mev_max"] < 10
assert "protons_100mev_max" in ser[-1] and set(ser[-1]) == {"start", "protons_10mev_max", "protons_100mev_max", "electrons_2mev_max"}, ser[-1]
assert cur["indices"]["ap"]["daily"][-1] == {"day": "2026-12-10", "ap": 6} and len(cur["indices"]["ap"]["daily"]) == 29
assert cur["episodes"] == [] and cur["episodes_series"] == {"G": True, "R": True, "S": True} and "opens at the first sample" in cur["episodes_rule"]
assert cur["scale_text"].endswith("/data/swx/scales.json") and "usual" not in cur
assert not X._stale("ap_daily", raw, meta, NOW) and not X._stale("xrays", raw, meta, NOW)

# episodes: one per stretch at or above level 1, from NOAA's series at their own cadence
import swx_series as SER  # noqa: E402
T = lambda s: datetime.fromisoformat(s).replace(tzinfo=timezone.utc)  # noqa: E731
kps = [{"start": f"2026-12-0{d}T{h:02d}:00:00Z", "kp": k, "kind": kind} for d, h, k, kind in (
    (8, 18, 3.0, "observed"), (8, 21, 4.67, "observed"), (9, 0, 7.0, "observed"), (9, 3, 5.33, "estimated"), (9, 6, 4.33, "estimated"),
    (9, 9, 2.0, "estimated"), (9, 12, 8.67, "estimated"))]
xr = [(T(f"2026-12-09T10:{m:02d}:00"), f) for m, f in ((0, 4e-6), (1, 1.0e-5), (2, 1.26e-4), (3, 6e-5), (4, 9.9e-6), (5, 2e-5), (6, 8e-6))]
pr = [(T("2026-12-09T12:00:00"), 0.3), (T("2026-12-09T12:05:00"), 12.0), (T("2026-12-09T12:10:00"), 150.0), (T("2026-12-09T12:15:00"), 9.0),
      (T("2026-12-09T13:00:00"), 11.0), (T("2026-12-09T13:05:00"), 4.0), (T("2026-12-09T18:00:00"), 30.0)]
eps = {e["id"]: e for e in SER.episodes(kps, xr, pr)}
g = eps["G-2026-12-08T21:00Z"]
assert (g["start"], g["peak"], g["end"]) == ("2026-12-08T21:00:00Z", "2026-12-09T00:00:00Z", "2026-12-09T06:00:00Z")
assert (g["level_max"], g["value_max"], g["estimated"], g["unit"]) == (3, 7.0, True, "Kp")
g2 = eps["G-2026-12-09T12:00Z"]
assert g2["end"] is None and g2["level_max"] == 4 and g2["estimated"] is True         # 9- is G4; the newest window is still up
r1 = eps["R-2026-12-09T10:01Z"]
assert (r1["peak"], r1["end"], r1["level_max"], r1["class_max"], r1["value_max"]) == ("2026-12-09T10:02:00Z", "2026-12-09T10:04:00Z", 3, "X1.2", 1.26e-4)
assert eps["R-2026-12-09T10:05Z"]["level_max"] == 1 and eps["R-2026-12-09T10:05Z"]["end"] == "2026-12-09T10:06:00Z"   # R is never joined
s1 = eps["S-2026-12-09T12:05Z"]
assert (s1["end"], s1["level_max"], s1["value_max"], s1["peak"]) == ("2026-12-09T13:05:00Z", 2, 150.0, "2026-12-09T12:10:00Z")   # joined across 45 min
assert eps["S-2026-12-09T18:00Z"]["end"] is None and len(eps) == 6 and "start_truncated" not in g
assert SER.episodes([dict(kps[1])], [], [])[0]["start_truncated"] is True
assert [SER.flare_class(f) for f in (1.26e-4, 9.96e-5, 1e-5, 5.5e-7, 2.19e-3)] == ["X1.2", "M9.9", "M1.0", "B5.5", "X21.9"]
w = SER.three_hour(xr, X.R_FLUX, "flux_max", T("2026-12-09T12:00:00"))
assert w == [{"start": "2026-12-09T09:00:00Z", "max": 3, "flux_max": 1.26e-4, "peak": "2026-12-09T10:02:00Z", "class_max": "X1.2"}]
# a day record carries every episode that overlaps it
c2 = X.build(raw, meta, NOW)
c2["episodes"] = list(eps.values())
d2 = X.day_records(raw, NOW, c2)
assert {e["id"] for e in d2["2026-12-08"]["episodes"]} == {"G-2026-12-08T21:00Z"} and len(d2["2026-12-09"]["episodes"]) == 6
assert d2["2026-12-10"]["episodes"] and all(e["end"] is None for e in d2["2026-12-10"]["episodes"]) and d2["2026-12-10"]["ap"] == 6
assert d2["2026-12-09"]["rev"] == X.DAY_REV

# what a NOAA message says about its own scale, level and validity
ISS = T("2026-12-30T22:10:00")
f = SER.alert_fields("Space Weather Message Code: WARK05\r\nSerial Number: 2053\r\nIssue Time: 2026 Dec 30 2210 UTC\r\n\r\n"
                     "WARNING: Geomagnetic K-index of 5 expected\nValid From: 2026 Dec 30 2215 UTC\nValid To: 2026 Dec 31 0900 UTC\n"
                     "Warning Condition: Onset\nNOAA Scale: G1 - Minor\n", ISS)
assert f == {"scale": "G", "level": 1, "valid_from": "2026-12-30T22:15:00Z", "valid_to": "2026-12-31T09:00:00Z"}
f = SER.alert_fields("EXTENDED WARNING: Proton 10MeV Integral Flux above 10pfu expected\nExtension to Serial Number: 600\n"
                     "Valid From: 2026 Dec 29 0100 UTC\nNow Valid Until: 2026 Dec 31 1200 UTC\nWarning Condition: Persistence\n"
                     "Predicted NOAA Scale: S1 - Minor\n", ISS)
assert (f["scale"], f["level"], f["valid_to"]) == ("S", 1, "2026-12-31T12:00:00Z")
f = SER.alert_fields("WATCH: Geomagnetic Storm Category G2 Predicted\n\nHighest Storm Level Predicted by Day:\n"
                     "Dec 31:  None (Below G1)   Jan 01:  G2 (Moderate)   Jan 02:  G1 (Minor)\n\nTHIS SUPERSEDES ANY/ALL PRIOR WATCHES IN EFFECT\n", ISS)
assert (f["scale"], f["level"], f["valid_from"], f["valid_to"]) == ("G", 2, "2027-01-01T00:00:00Z", "2027-01-03T00:00:00Z")
assert f["by_day"] == [{"day": "2026-12-31", "level": 0}, {"day": "2027-01-01", "level": 2}, {"day": "2027-01-02", "level": 1}]
f = SER.alert_fields("SUMMARY: X-ray Event exceeded X1\nBegin Time: 2026 Dec 30 2101 UTC\nMaximum Time: 2026 Dec 30 2110 UTC\n"
                     "End Time: 2026 Dec 30 2120 UTC\nX-ray Class: X1.2\nNOAA Scale: R3 - Strong\n", ISS)
assert f == {"scale": "R", "level": 3, "valid_from": "2026-12-30T21:01:00Z", "valid_to": "2026-12-30T21:20:00Z"}
assert SER.alert_fields("ALERT: Type II Radio Emission\nBegin Time: 2026 Dec 30 2101 UTC\n", ISS)["scale"] is None

# history (GFZ Potsdam's index file) and the usual levels from it
rows = SER.parse_history(open(os.path.join(FIX, "history_sample.txt"), encoding="ascii").read())
by = {r["day"]: r for r in rows}
assert rows[0]["day"] == "2020-01-01" and len(rows) == 9 and by["2024-05-11"]["g_max"] == 5 and by["2024-05-11"]["kp_max"] == 9.0
assert by["2024-05-10"]["definitive"] is True and by["2026-12-10"]["definitive"] is False and len(by["2024-05-10"]["kp"]) == 8
assert by["2024-05-11"]["ap"] > 200 and by["2024-05-10"]["f107"] > 150
u = SER.usual(rows)
assert u["since"] == "2020-01-01" and u["kp"]["windows"] == 72 and 0 < u["kp"]["g1_days_pct"] <= 100 and u["f107"]["median"] > 60
with tempfile.TemporaryDirectory() as t:
    calls = []
    def gfz(url, timeout=0):
        calls.append(url)
        return open(os.path.join(FIX, "history_sample.txt"), "rb").read()
    X.SER.parse_history, keep = (lambda txt: rows * 120), X.SER.parse_history      # the reader refuses a short file
    h = X.load_history(t, NOW, getter=gfz)
    assert h["from"] == "2020-01-01" and h["source"]["licence"] == "CC BY 4.0" and len(calls) == 1
    contracts.check("kp-history", h)
    assert X.load_history(t, NOW, getter=gfz)["generated"] == h["generated"] and len(calls) == 1      # young enough: not fetched again
    X.SER.parse_history = keep
    assert X.load_history(t, NOW.replace(day=12), getter=gfz)["generated"] == h["generated"] and len(calls) == 2   # 9 days: refused, old copy kept
    c3 = X.build(raw, meta, NOW, history=h)
    assert c3["usual"]["kp"]["median"] is not None and c3["history"]["file"].endswith("/data/swx/history.json")
    assert [s["id"] for s in c3["sources"]] == ["noaa-swpc", "esa-swe-scint", "gfz-kp"]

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
    json.dump({"day": "2026-12-09", "complete": True, "kp_max": 9.0, "g_max": 5, "marker": "release", "rev": X.DAY_REV},
              open(os.path.join(rel, "2026-12-09.swx.json"), "w"))
    json.dump({"day": "2026-12-08", "complete": True, "kp_max": 9.0, "g_max": 5, "marker": "old rev"},       # rebuilt once
              open(os.path.join(rel, "2026-12-08.swx.json"), "w"))
    json.dump({"day": "2026-11-01", "complete": True, "kp_max": 2.0, "g_max": 0}, open(os.path.join(rel, "2026-11-01.swx.json"), "w"))
    out, send = X.write_site(rel, site, cur, days)
    idx = json.load(open(os.path.join(out, "index.json")))
    assert idx["days"][0]["day"] == "2026-11-01" and "2026-12-09" not in send and "2026-12-11" in send
    assert json.load(open(os.path.join(out, "days", "2026-12-09.json")))["marker"] == "release"
    d8 = json.load(open(os.path.join(out, "days", "2026-12-08.json")))
    assert "marker" not in d8 and d8["rev"] == X.DAY_REV and "2026-12-08" in send and d8["episodes"] == [] and d8["ap"] == 5
    assert {"ap", "f107"} <= set(idx["days"][-1])
    contracts.check("swx-index", idx)
    strong = copy.deepcopy(raw)
    strong["flares"][-1]["max_class"] = "M2.3"                          # the saved week had no flare that strong
    contracts.check("swx-days", d8, *X.day_records(strong, NOW, cur).values())
    sc = json.load(open(os.path.join(out, "scales.json"), encoding="utf-8"))
    assert list(sc["levels"]) == [f"{a}{n}" for a in "GSR" for n in range(1, 6)] and sc["levels"]["G1"]["descriptor"] == "Minor"
    assert sc["levels"]["R3"]["effects"][0] == {"label": "HF Radio:", "text": "Wide area blackout of HF radio communication, loss of radio "
                                                 "contact for about an hour on sunlit side of Earth."}
    assert json.load(open(os.path.join(out, "current.json")))["contract"] == "nf-swx/1"
    contracts.check("swx-scales", sc)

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
# the fields other programs read (registry/contracts.json); test_swx_icao and test_swx_notices show the parts left out here.
# An outage must not break the contract either, because a broken file stops the site update.
contracts.check("swx-current", c2, X.build(raw, meta, NOW, nowcast=n), unseen=("advisories", "notices"))
KEEP = contracts.load()
for lost in [(k,) for k in raw] + [tuple(raw), ("scales", "flare_latest", "protons")]:
    c = X.build({k: v for k, v in raw.items() if k not in lost},
                {k: {"fetched": None, "error": "HTTP 503"} if k in lost else v for k, v in meta.items()}, NOW)
    bad = contracts.errors(KEEP["swx-current"], c)
    bad += [e for r in X.day_records({k: v for k, v in raw.items() if k not in lost}, NOW, c).values()
            for e in contracts.errors(KEEP["swx-days"], r)]
    assert not bad, (lost, bad)
print("test_swx_now: ok")
