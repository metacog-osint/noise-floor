"""Conditions at geostationary orbit (tools/swx_geo.py, key geo of contract nf-swx/1), from saved NOAA SWPC and CCMC
files of 11 Dec 2026 and from made-up magnetometer rows for the crossing rule. Run as a plain script:
python tests/test_swx_geo.py"""
import copy
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import swx_geo as G  # noqa: E402
import swx_now as X  # noqa: E402

FIX = os.path.join(ROOT, "tests", "fixtures", "swx_geo")
NOW = datetime(2026, 12, 11, 1, 53, 23, tzinfo=timezone.utc)
UTC = timezone.utc

# local time at a satellite: GOES-19 at 72.5 W has local noon at 16:50 UTC, GOES-18 at 137 W at 21:08 UTC
assert G.local_noon_utc(72.5) == "16:50" and G.local_noon_utc(137.0) == "21:08"
assert abs(G.local_time(datetime(2026, 12, 10, 16, 50, tzinfo=UTC), 72.5) - 12.0) < 1e-9
assert G.dayside(datetime(2026, 12, 10, 10, 50, tzinfo=UTC), 72.5) and not G.dayside(datetime(2026, 12, 10, 10, 49, tzinfo=UTC), 72.5)
assert not G.dayside(datetime(2026, 12, 10, 22, 50, tzinfo=UTC), 72.5)          # 18:00 local is night
assert G.pow10(120174487.2) == "1.2 x 10^8" and G.sig(120174487.2) == 120000000.0


# ---- the crossing rule, on made-up rows
def rows(sat, start, values, arc=()):
    return [{"time_tag": G.iso(start + timedelta(minutes=i)), "satellite": sat, "He": 10.0, "Hp": v, "Hn": 1.0, "total": 20.0,
             "arcjet_flag": i in arc} for i, v in enumerate(values)]


noon = datetime(2026, 12, 10, 16, 0, tzinfo=UTC)                 # 11:10 local at GOES-19
# 5 minutes below zero, 4 back above, 3 below again (one crossing: under 10 minutes apart), then 20 above, then 2 below
vals = [40, 20, -5, -30, -12, -1, -3, 8, 15, 9, 4, -2, -8, -1] + [30] * 20 + [-4, -6] + [25] * 5
samples, arc = G.mag_samples(rows(19, noon, vals))
c = G.crossings(samples[19], 19, 72.5, NOW)
assert [x["id"] for x in c] == ["MP-G19-2026-12-10T16:02Z", "MP-G19-2026-12-10T16:34Z"], c
assert c[0]["start"] == "2026-12-10T16:02:00Z" and c[0]["end"] == "2026-12-10T16:13:00Z" and c[0]["minutes_below"] == 8
assert c[0]["hp_min_nt"] == -30.0 and c[0]["hp_min_time"] == "2026-12-10T16:03:00Z" and c[0]["near_noon"] and c[0]["local_time_h"] == 11.2
assert c[1]["minutes_below"] == 2 and c[1]["end"] == "2026-12-10T16:35:00Z"
# the same values at local midnight are tail stretching, not a crossing
night, _ = G.mag_samples(rows(19, datetime(2026, 12, 10, 4, 0, tzinfo=UTC), vals))
assert G.crossings(night[19], 19, 72.5, NOW) == []
# minutes NOAA flags as thruster firings are left out, even when Hp is below zero in them
fired, arc = G.mag_samples(rows(19, noon, [30, -50, -60, 30], arc=(1, 2)))
assert G.crossings(fired[19], 19, 72.5, NOW) == [] and len(arc[19]) == 2 and len(fired[19]) == 2
# a crossing whose last flagged minute is the newest minute is still open: end is null
live, _ = G.mag_samples(rows(18, NOW - timedelta(minutes=6), [20, 10, -3, -9, -15, -20]))      # 16:40 local at GOES-18
c = G.crossings(live[18], 18, 137.0, NOW)
assert len(c) == 1 and c[0]["end"] is None and c[0]["satellite"] == "GOES-18" and not c[0]["near_noon"], c
# exactly zero is not below zero
zero, _ = G.mag_samples(rows(19, noon, [5, 0.0, 0.0, 5]))
assert G.crossings(zero[19], 19, 72.5, NOW) == []

# ---- NOAA's files as saved
raw, meta = G.fetch(NOW, raw_dir=FIX)
assert not [n for n, m in meta.items() if m["error"]], meta
swpc, _ = X.fetch_all(raw_dir=os.path.join(ROOT, "tests", "fixtures", "swx_now"), now=NOW)
cur = X.build(swpc, _, NOW)
st = G.build(raw, meta, NOW, swpc, cur)
geo = st["geo"]
json.dumps(geo), json.dumps(st["series"])                         # both are plain JSON
assert geo["satellites"] == [
    {"satellite": "GOES-19", "longitude_w": 72.5, "local_noon_utc": "16:50", "magnetometer": "primary", "electrons": "primary"},
    {"satellite": "GOES-18", "longitude_w": 137.0, "local_noon_utc": "21:08", "magnetometer": "secondary", "electrons": "secondary"}], geo["satellites"]

mp = geo["magnetopause"]
assert mp["kind"] == "measured" and mp["crossings"] == [] and mp["crossings_24h"] == 0 and mp["in_progress"] is False and not mp["stale"]
a, b = mp["by_satellite"]
assert (a["satellite"], a["role"], b["satellite"], b["role"]) == ("GOES-19", "primary", "GOES-18", "secondary")
assert a["time"] == "2026-12-11T01:53:00Z" and a["hp_nt"] > 0 and not a["dayside"] and a["minutes_dayside_24h"] == 179   # the fixture keeps 15:30 to 18:29 UTC
assert a["hp_min_dayside_24h"]["nt"] > 0 and a["minutes_below_zero_dayside_24h"] == 0 and b["dayside"]                  # 16:43 local at GOES-18
assert a["thruster_minutes_left_out_24h"] == 0
assert mp["text"].startswith("No magnetopause crossing was measured at GOES-19 (72.5 W) or GOES-18 (137 W) in the last 24 hours"), mp["text"]
assert "NOAA" in mp["rule"] and "lower bound" in mp["rule"]

el = geo["electrons"]
p, s = el["by_satellite"]
assert el["kind"] == "measured" and el["alert_pfu"] == 1000 and (p["satellite"], s["satellite"]) == ("GOES-19", "GOES-18")
assert p["pfu"] == 590.0 and p["time"] == "2026-12-11T01:45:00Z" and p["above_alert"] is False and p["alert_criterion_met"] is False
# the two satellites differ with local time: GOES-18, in its afternoon, was over the alert level for four samples running
assert s["pfu"] == 1029.0 and s["above_alert"] is True and s["alert_criterion_met"] is True and s["local_time_h"] == 16.7
assert s["max_24h_pfu"] == 4595.0 and s["minutes_above_alert_24h"] == 705 and p["local_time_h"] == 20.9
assert el["proton_event"] is False and el["noaa_alerts"] == [x["id"] for x in cur["alerts"] if x["code"].startswith("ALTEF")]
fl = el["fluence"]
assert fl["latest"] == {"day": "2026-12-10", "fluence": 120000000.0, "satellite": "GOES-19", "role": "primary"}
assert [f["day"] for f in fl["days"] if f["role"] == "primary"] == [f"2026-12-{d:02d}" for d in range(5, 11)]
assert {f["satellite"] for f in fl["days"] if f["role"] == "secondary"} == {"GOES-18"}
assert fl["h72"]["days"] == ["2026-12-08", "2026-12-09", "2026-12-10"] and fl["h72"]["fluence"] == 494000000.0 and fl["h72"]["above"] is False
assert "590 pfu at GOES-19 at 11 Dec 2026 01:45 UTC (under NOAA's alert level of 1,000 pfu" in el["text"] and "1,029 pfu at GOES-18 at " in el["text"] and "(over NOAA's alert level" in el["text"] and "1.2 x 10^8" in el["text"] and "under the 10^9" in el["text"]

# the forecast is NOAA's table as issued: Forecast Day 1, 2 and 3 after the observed day, never mixed with measured values
fc = geo["forecast"]
assert fc["kind"] == "forecast" and fc["label"].startswith("Forecast:") and fc["issued"] == "2026-12-11T00:14:00Z" and not fc["stale"]
assert fc["observed"] == {"day": "2026-12-10", "fluence": 1.2e8, "wind_speed_km_s": 387}
assert fc["days"] == [{"day": "2026-12-11", "lead_days": 1, "fluence": 3.3e7}, {"day": "2026-12-12", "lead_days": 2, "fluence": 6.3e7},
                      {"day": "2026-12-13", "lead_days": 3, "fluence": 2.3e7}], fc["days"]
sk = fc["skill"]
assert sk["period"] == {"from": "2025-12-10", "to": "2026-12-10"}
assert [(x["lead_days"], x["prediction_efficiency"], x["skill_vs_persistence"], x["skill_vs_recurrence"]) for x in sk["leads"]] == [
    (1, 0.25, -0.48, 0.44), (2, -2.0, -1.77, -1.28), (3, -2.1, -1.04, -1.31)]
assert sk["leads"][1]["last_30_days"] == {"prediction_efficiency": -4.46, "skill_vs_persistence": -6.06, "skill_vs_recurrence": -1.8}
assert "-0.48, -1.77 and -1.04 at 1, 2 and 3 days: below zero at every lead" in sk["summary"], sk["summary"]
assert fc["text"].startswith("Forecast (NOAA's REFM model, issued 11 Dec 2026 00:14 UTC)") and sk["summary"] in fc["text"]
assert "fluence" not in {k for e in el["by_satellite"] for k in e} and "forecast" not in el       # measured block holds no forecast

# the model output is under modelled, labelled, credited, and never feeds the crossings
so = geo["modelled"]["standoff"]
assert so["kind"] == "modelled" and "not a measurement" in so["label"] and "CCMC" in so["credit"] and not so["stale"]
assert so["time"] == "2026-12-11T02:09:10Z" or so["time"] > "2026-12-11T01:53:23Z"          # the model clock runs ahead of the wall clock
assert so["inside_geo"] is False and so["min_re"] > 6.6 and so["min_24h"]["re"] > 6.6 and so["samples_inside_geo_24h"] == 0
assert so["text"].startswith("Modelled, not measured:")

# the series file
ser = st["series"]
assert ser["contract"] == "nf-swx/1" and {r["satellite"] for r in ser["magnetopause"]["hp_hourly"]} == {"GOES-19", "GOES-18"}
assert all(set(r) == {"start", "satellite", "hp_min", "hp_mean", "minutes", "local_time_h"} for r in ser["magnetopause"]["hp_hourly"])
assert {(r["satellite"], r["role"]) for r in ser["electrons"]["hourly"]} == {("GOES-19", "primary"), ("GOES-18", "secondary")}
assert ser["electrons"]["satellites"]["primary"][0]["satellite"] == "GOES-19"
d = ser["electrons"]["differential"]
assert d["energies_kev"] == [79, 134, 186, 271, 378, 548, 865, 1509, 2205, 2894] and len(d["latest"]["flux"]) == 10 and "states no unit" in d["note"]
runs = ser["forecast"]["runs"]
assert len(runs) == 60 and runs[0] == {"day": "2026-10-12", "observed": 1.4e7, "wind_speed_km_s": 474, "forecast": [1.3e7, 1.2e9, 7.9e8]}
mod = ser["modelled"]["standoff"]["hourly"]
assert mod[0]["start"] == "2026-12-04T21:00:00Z" and mod[0]["min_re"] == 6.38          # the model went inside 6.6 on 4 Dec; no crossing was measured
assert [x["id"] for x in ser["sources"]] == ["noaa-swpc", "ccmc-iswa-swmf"]

# missing values in NOAA's table are null, and a run with no forecast is not used
txt = raw["geo_refm"].replace("2026 12 10   1.2e+08    387   3.3e+07  6.3e+07  2.3e+07", "2026 12 10  -9.9e+04   -999  -9.9e+04 -9.9e+04 -9.9e+04")
r = G.parse_refm(txt)
assert r["runs"][-1] == {"day": "2026-12-10", "observed": None, "wind_speed_km_s": None, "forecast": [None, None, None]}
st2 = G.build(dict(raw, geo_refm=txt), meta, NOW, swpc, cur)
assert st2["geo"]["forecast"]["observed"]["day"] == "2026-12-09" and st2["geo"]["forecast"]["stale"] is True      # yesterday's run: its day 1 has passed
assert st2["geo"]["forecast"]["text"] == "No current forecast."
assert G.parse_refm_stats(raw["geo_refm_stats"].replace("-0.48", "-9.99"))["leads"][0]["skill_vs_persistence"] is None

# ---- a source that was not read is stale, never "no crossing" or "quiet"
none = G.build({}, {}, NOW, {}, {})["geo"]
assert none["magnetopause"]["stale"] and none["magnetopause"]["crossings_24h"] is None and none["magnetopause"]["in_progress"] is None
assert none["magnetopause"]["text"] == "No current reading." and none["electrons"]["text"] == "No current reading."
assert none["electrons"]["stale"] and none["electrons"]["proton_event"] is None and none["electrons"]["fluence"]["stale"]
assert none["forecast"]["stale"] and none["forecast"]["text"] == "No current forecast." and none["forecast"]["skill"] is None
assert none["modelled"]["standoff"]["stale"] and none["modelled"]["standoff"]["text"] == "No current model output."
half = G.build({k: v for k, v in raw.items() if k != "geo_mag_secondary"}, meta, NOW, swpc, cur)["geo"]["magnetopause"]
assert not half["stale"] and half["by_satellite"][1] == {"satellite": None, "role": "secondary", "stale": True}
assert "GOES-19 (72.5 W) in the last 24 hours" in half["text"] and "The secondary magnetometer was not read." in half["text"]
# old rows are stale
late = G.build(raw, meta, NOW + timedelta(hours=3), swpc, cur)["geo"]
assert late["magnetopause"]["stale"] and late["electrons"]["stale"] and late["modelled"]["standoff"]["stale"]
# NOAA's longitude file missing: the values of 11 Dec 2026 are used and the note says so
nolon = G.build({k: v for k, v in raw.items() if k != "geo_longitudes"}, meta, NOW, swpc, cur)["geo"]
assert nolon["satellites"][0]["longitude_w"] == 72.5 and "not read this run" in nolon["satellites_note"]

# ---- a crossing in the block: text, 24-hour count, day entry
raw3 = copy.deepcopy(raw)
raw3["geo_mag_primary"] = [r for r in raw3["geo_mag_primary"] if not "2026-12-10T16:00:00Z" <= r["time_tag"] < "2026-12-10T16:40:00Z"] + rows(19, noon, vals)
st3 = G.build(raw3, meta, NOW, swpc, cur)
m3 = st3["geo"]["magnetopause"]
assert [x["id"] for x in m3["crossings"]] == ["MP-G19-2026-12-10T16:34Z", "MP-G19-2026-12-10T16:02Z"] and m3["crossings_24h"] == 2 and not m3["in_progress"]
assert m3["by_satellite"][0]["minutes_below_zero_dayside_24h"] == 10 and m3["by_satellite"][0]["hp_min_dayside_24h"]["nt"] == -30.0
assert m3["text"].startswith("The magnetometer on GOES-19 (72.5 W) measured Hp below zero on the dayside from 10 Dec 2026 16:34 to 16:35 UTC "
                             "(2 minutes, lowest -6 nT), which NOAA says may be due to the magnetopause being pushed inside geostationary orbit. "
                             "It is one of 2 such stretches in the last 24 hours."), m3["text"]
for line in (m3["text"], el["text"], fc["text"], so["text"]):            # conditions only: no effect on any satellite is stated
    assert not any(w in line.lower() for w in ("anomal", "caused", "damage", "failure", "charging"))

days = {"2026-12-10": {"day": "2026-12-10"}, "2026-12-09": {"day": "2026-12-09"}}
G.add_days(days, st3)
e = days["2026-12-10"]["geo"]
assert [x["id"] for x in e["magnetopause"]["crossings"]] == ["MP-G19-2026-12-10T16:34Z", "MP-G19-2026-12-10T16:02Z"]
assert e["magnetopause"]["by_satellite"][0]["hp_min_dayside_nt"] == -30.0 and e["electrons"]["kind"] == "measured"
assert e["electrons"]["fluence"] == [{"day": "2026-12-10", "fluence": 120000000.0, "satellite": "GOES-19", "role": "primary"},
                                     {"day": "2026-12-10", "fluence": 153000000.0, "satellite": "GOES-18", "role": "secondary"}]
# the forecasts NOAA issued for 10 Dec, by lead: from the runs of 9, 8 and 7 Dec
assert e["forecast"]["issued_for_this_day"] == [{"from_day": "2026-12-09", "lead_days": 1, "fluence": 1.4e8},
                                                {"from_day": "2026-12-08", "lead_days": 2, "fluence": 5.4e8},
                                                {"from_day": "2026-12-07", "lead_days": 3, "fluence": 3.5e9}], e["forecast"]
assert e["modelled"]["standoff"]["kind"] == "modelled" and "crossings" not in e["modelled"]["standoff"]
assert G.add_days({"2026-12-10": {}}, None) == {"2026-12-10": {}}                    # nothing read: no geo key

# ---- the three calls from swx_now.py: the block, the particle satellites, the sources, the file; and they never raise
cur2 = copy.deepcopy(cur)
n_feeds = len(cur2["sources"][0]["feeds"])
st4 = G.attach(cur2, swpc, NOW, raw_dir=FIX)
assert cur2["geo"]["magnetopause"]["kind"] == "measured" and cur2["sources"][-1]["id"] == "ccmc-iswa-swmf"
assert len(cur2["sources"][0]["feeds"]) == n_feeds + len(G.FEEDS)
pt = cur2["particles"]
assert pt["satellite"] == "GOES-18" and pt["protons_satellite"] == "GOES-18" and pt["electrons_satellite"] == "GOES-19"   # split by instrument
assert pt["series_satellites"]["electrons_2mev"][0]["satellite"] == "GOES-19" and len(pt["series"]) == len(cur["particles"]["series"])
with tempfile.TemporaryDirectory() as tmp:
    G.write(tmp, st4)
    assert json.load(open(os.path.join(tmp, "geo.json"), encoding="utf-8"))["contract"] == "nf-swx/1"
    G.write(os.path.join(tmp, "missing"), st4)                                       # an unwritable place is a warning, not an error
    cur3 = copy.deepcopy(cur)
    assert G.attach(cur3, swpc, NOW, raw_dir=tmp) is not None and cur3["geo"]["magnetopause"]["stale"]     # no saved files: all stale
    assert cur3["geo"]["forecast"]["stale"] and cur3["geo"]["electrons"]["by_satellite"][0]["satellite"] == "GOES-19"
bad = {"alerts": 5}                                                                 # a broken input: no block, no exception
assert G.attach(bad, swpc, NOW, raw_dir=FIX) is None and bad["geo"]["stale"] is True and "error" in bad["geo"]

# ---- the whole builder, offline: current.json, a day record and geo.json
with tempfile.TemporaryDirectory() as tmp:
    for name in os.listdir(FIX):
        open(os.path.join(tmp, name), "wb").write(open(os.path.join(FIX, name), "rb").read())
    for name in os.listdir(os.path.join(ROOT, "tests", "fixtures", "swx_now")):
        open(os.path.join(tmp, name), "wb").write(open(os.path.join(ROOT, "tests", "fixtures", "swx_now", name), "rb").read())
    site = os.path.join(tmp, "site")

    class _FixtureClock(datetime):                                                  # the fixtures' own time, so the
        @classmethod                                                                # 7-day window doesn't age out
        def now(cls, tz=None):
            return NOW if tz else NOW.replace(tzinfo=None)

    real_datetime, X.datetime = X.datetime, _FixtureClock
    try:
        X.main([os.path.join(tmp, "rel"), site, "--raw", tmp])
    finally:
        X.datetime = real_datetime
    out = os.path.join(site, "data", "swx")
    c2 = json.load(open(os.path.join(out, "current.json"), encoding="utf-8"))
    assert c2["contract"] == "nf-swx/1" and c2["geo"]["series_file"].endswith("/data/swx/geo.json") and "scales" in c2
    assert json.load(open(os.path.join(out, "geo.json"), encoding="utf-8"))["forecast"]["kind"] == "forecast"
    day = sorted(os.listdir(os.path.join(out, "days")))[-1]
    assert "geo" in json.load(open(os.path.join(out, "days", day), encoding="utf-8")), day
print("test_swx_geo: ok")
