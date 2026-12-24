"""Regional geomagnetic indices in the space weather file (tools/swx_geomag.py, contract nf-swx/1), from the sources'
answers of 11 Dec 2026, 04:17 UTC, cut short. Three of the 14 observatories have a saved answer and one of the three
polar cap files is absent, so the partly-read paths run too. Run as a plain script: python tests/test_swx_geomag.py"""
import contextlib
import io
import json
import os
import re
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import swx_geomag as G  # noqa: E402

FIX = os.path.join(ROOT, "tests", "fixtures", "swx_geomag")
NOW = datetime(2026, 12, 11, 4, 17, tzinfo=timezone.utc)
KEYS = ("hp30", "hp60", "dst_usgs", "usgs_observatories", "zones_canada", "fmi_r", "image_iu_il", "pcn")
IDS = ["gfz-hpo", "usgs-dst", "usgs-obs", "nrcan-zones", "fmi-r-index", "fmi-iuil", "dtu-pc"]
saved = G.file_getter(FIX)

# the requests: five hosts, one try each, and nothing from the World Data Center in Kyoto
jobs = G.urls(NOW)
assert len(jobs) == 7 + 14 + 3 and {u.split("/")[2] for u in jobs.values()} == {
    "kp.gfz.de", "geomag.usgs.gov", "www.spaceweather.gc.ca", "space.fmi.fi", "ftp.space.dtu.dk"}
source = open(G.__file__, encoding="utf-8").read().lower()
assert "kugi" not in source and "kyoto-u" not in source and not any("kyoto" in u.lower() for u in jobs.values())
assert jobs["hp30"] == "https://kp.gfz.de/app/json/?start=2026-12-04T00:00:00Z&end=2026-12-11T23:59:59Z&index=Hp30"
assert "elements=Dst4,Dst3&sampling_period=60" in jobs["dst"] and "starttime=2026-12-04T04:00:00Z&endtime=2026-12-11T04:17:00Z" in jobs["dst"]
assert jobs["pcn_1"].endswith("/pcn20261210q.dat") and "id=GUA&elements=X,Y&type=variation" in jobs["obs_GUA"]
assert G.fixture_name(G.daily_url(NOW)) == "hp30_all.json" and G.fixture_name(jobs["obs_BOU"]) == "usgs_BOU.json"
assert G.ts("2026-12-11T01:56:00.000Z") == G.ts("2026-12-11 01:56:00+00:00") == G.ts("2026-12-11T01:56:00+0000") == datetime(2026, 12, 11, 1, 56, tzinfo=timezone.utc)

block, sources, got = G.collect(NOW, saved)
assert block["generated"] == "2026-12-11T04:17:00Z" and "never a quiet one" in block["reading"]
assert [s["id"] for s in sources] == IDS and not any(s["stale"] or s["error"] for s in sources)
assert all(set(s) == {"id", "publisher", "licence", "credit", "url", "members", "fetched", "stale", "error"} for s in sources)
assert [k for k in block if isinstance(block[k], dict)] == list(KEYS)

# every member says what it is, and what it must not be read as
for k in KEYS:
    m = block[k]
    assert m["scope"].split(":")[0] in ("planetary", "regional", "one observatory"), (k, m["scope"])
    assert isinstance(m["cadence_s"], int) and m["provisional"] is True and m["stale"] is False and m["source"] in IDS
    assert len(m["what"]) > 60 and m["not"].startswith("Not ") and m["unit"] and m["name"] and m["time"] <= block["generated"]
assert [block[k]["scope"].split(":")[0] for k in KEYS] == ["planetary", "planetary", "planetary", "one observatory", "regional",
                                                         "regional", "regional", "one observatory"]

# Hp30 and Hp60: 7 days by interval start, the newest interval's end as the time; never a NOAA G level
hp = block["hp30"]
assert hp["latest"] == {"start": "2026-12-11T03:30:00Z", "end": "2026-12-11T04:00:00Z", "value": 2.333} and hp["time"] == "2026-12-11T04:00:00Z"
assert hp["max_24h"] == {"value": 4.0, "start": "2026-12-11T01:00:00Z"}
assert hp["series"]["start"] == "2026-12-09T00:00:00Z" and hp["series"]["step_s"] == 1800 and len(hp["series"]["values"]) == 104
assert hp["series"]["values"][-1] == 2.333 and block["hp60"]["latest"]["value"] == 2.0 and len(block["hp60"]["series"]["values"]) == 52
for k in ("hp30", "hp60"):
    text = json.dumps({a: b for a, b in block[k].items() if a != "not"})
    assert not re.search(r"\bG[1-5]\b|\"g\"|g_level|\"G\"", text) and "never given a G level" in block[k]["not"]
rows = G.parse_gfz(json.dumps({"datetime": ["2026-12-11T00:30:00Z", "2026-12-11T00:00:00Z", "2026-12-11T01:30:00Z"], "Hp30": [-1.0, 9.667, None]}), "Hp30")
assert [v for _, v in rows] == [9.667, None, None]                  # in time order; -1 and null are missing values
t, v = G.hp_values(rows + [(G.ts("2026-12-11T02:00:00Z"), 10.333)], 1800)
assert v["series"]["values"] == [9.667, None, None, None, 10.333] and v["max_24h"]["value"] == 10.333     # open-ended above 9

# USGS Dst. The saved minutes lie inside the offset that began at 13:21 UTC 10 Dec 2026: on their own they cannot say which
# version moved, so there is no reading; with the offset an earlier run kept, the three-station version is read.
dst = block["dst_usgs"]
assert dst["stale"] is False and dst["latest"] is dst["min_24h"] is dst["last_full_hour"] is dst["version"] is dst["stations"] is None
assert "nothing shows which one moved" in dst["no_reading"] and dst["cross_check"]["fault"] == "unknown" and dst["hourly"]["mean_nt"] == [None] * 5
KEPT = {"version": "Dst4", "since": G.ts("2026-12-10T13:21:00Z"), "step_nt": -39.3}
dst = G.collect(NOW, saved, dst_offset=KEPT)[0]["dst_usgs"]
d = json.load(open(os.path.join(FIX, "usgs_dst.json")))
v3 = [(t, x) for t, x in zip(d["times"], d["values"][1]["values"]) if x is not None]
assert d["values"][1]["metadata"]["element"] == "Dst3" and dst["latest"] == {"time": v3[-1][0][:19] + "Z", "nt": round(v3[-1][1], 1)}
assert dst["version"] == "Dst3" and dst["stations"] == ["Honolulu", "San Juan", "Guam"] and "no_reading" not in dst
assert dst["min_24h"]["nt"] == round(min(x for _, x in v3), 1) > -15 and dst["min_24h"]["version"] == "Dst3"
h3 = [x for t, x in v3 if t.startswith("2026-12-11T03")]
assert dst["last_full_hour"] == {"start": "2026-12-11T03:00:00Z", "mean_nt": round(sum(h3) / len(h3), 1), "minutes": len(h3), "version": "Dst3"}
assert dst["hourly"]["start"] == "2026-12-11T00:00:00Z" and set(dst["hourly"]["version"]) == {"Dst3"} and min(dst["hourly"]["min_nt"]) > -15
cc = dst["cross_check"]
assert (cc["dst4_mean_nt"], cc["dst3_mean_nt"], cc["difference_nt"], cc["disagree"], cc["minutes"]) == (-39.1, 0.6, 39.7, True, 60)
assert (cc["fault"], cc["fault_since"], cc["fault_step_nt"]) == ("Dst4", "2026-12-10T13:21:00Z", -39.3)
assert all(w in dst["not"] for w in ("auroral", "scintillation", "sudden commencement", "Not local"))
T0 = datetime(2026, 12, 11, 0, 0, tzinfo=timezone.utc)
mins = [T0 + timedelta(minutes=i) for i in range(90)]
_, agree = G.dst_values(mins, {"Dst4": [-20.0] * 90, "Dst3": [-30.0] * 80 + [None] * 10})
assert agree["cross_check"]["disagree"] is False and agree["cross_check"]["difference_nt"] == -10.0 and agree["cross_check"]["minutes"] == 50
_, alone = G.dst_values(mins, {"Dst4": [-20.0] * 90, "Dst3": [None] * 90})
assert alone["cross_check"]["disagree"] is None and alone["cross_check"]["dst3_mean_nt"] is None and alone["latest"]["nt"] == -20.0
assert agree["version"] == "Dst4" and agree["stations"][-1] == "Kakioka" and agree["cross_check"]["fault"] is None
# a one-minute spike in Dst4 alone never becomes the lowest value; an hour in which the offset begins is read from Dst3 throughout
spiky = [-20.0] * 90
spiky[40] = -3284.0
_, sp = G.dst_values(mins, {"Dst4": spiky, "Dst3": [-18.0] * 90})
assert sp["min_24h"]["nt"] == -20.0 and sp["hourly"]["min_nt"] == [-20.0, -20.0] and sp["cross_check"]["spikes_left_out"] == 1
_, off = G.dst_values(mins, {"Dst4": [5.0] * 70 + [-34.0] * 20, "Dst3": [4.0] * 90})
assert off["version"] == "Dst3" and off["hourly"]["version"] == ["Dst4", "Dst3"] and off["hourly"]["mean_nt"] == [5.0, 4.0] and off["min_24h"]["nt"] == 4.0

# observatories: a range and a largest change over the newest hour, never the level; a missing one is stale by itself
obs = block["usgs_observatories"]
by = {r["id"]: r for r in obs["observatories"]}
assert obs["observatories_read"] == 3 and len(by) == 14 and [k for k, r in by.items() if not r["stale"]] == ["CMO", "BOU", "HON"]
assert by["CMO"] == {"id": "CMO", "name": "College", "lat": 64.874, "lon": -147.86, "stale": False, "time": "2026-12-11T04:14:00Z",
                     "minutes": 60, "range_nt": 62.9, "range_x_nt": 62.9, "range_y_nt": 25.8, "max_change_nt_per_min": 18.5}
assert by["GUA"]["stale"] is True and by["GUA"]["error"] and set(by["GUA"]) == {"id", "name", "lat", "lon", "stale", "error"}
assert max(r["range_nt"] for r in by.values() if not r["stale"]) < 1000      # ranges in nT; the field level is tens of thousands
ramp = [T0 + timedelta(minutes=i) for i in range(70)]
_, row = G.observatory_row(ramp, {"X": [20000.0 + i for i in range(70)], "Y": [3000.0] * 35 + [3004.0] * 35})
assert (row["minutes"], row["range_x_nt"], row["range_y_nt"], row["range_nt"], row["max_change_nt_per_min"]) == (60, 59.0, 4.0, 59.0, 4.1)
try:
    G.observatory_row(ramp[:20], {"X": [1.0] * 20, "Y": [1.0] * 20})
    raise AssertionError("20 minutes are too few for an hour's range")
except ValueError:
    pass

# NRCan's zones: measured levels and the forecast apart, with the title, the author and the copy-of line
z = block["zones_canada"]
assert z["title"] == "Magnetic Activity Review and Forecast" and z["author"] == "Natural Resources Canada (NRCan)"
assert z["copy_of"].endswith("https://www.spaceweather.gc.ca/forecast-prevision/short-court/zone-en.php") and z["time"] == "2026-12-11T04:02:00Z"
aur = z["zones"][1]
assert aur == {"key": "aur", "zone": "auroral", "current": {"level": 2, "word": "unsettled"},
               "review_6h": {"mean": {"level": 1, "word": "quiet"}, "max": {"level": 2, "word": "unsettled"}},
               "review_24h": {"mean": {"level": 1, "word": "quiet"}, "max": {"level": 4, "word": "stormy"}}}
assert z["forecast"]["zones"][1]["next_24h"]["max"] == {"level": 2, "word": "unsettled"} and z["forecast"]["warning_next_6h"] is False
_, odd = G.zones_values(json.dumps({"datetime": "2026-12-11 04:02", "current": {"sub": 6, "aur": 3, "pol": 5}}))
assert odd["zones"][0]["current"] == {"level": 6, "word": None} and odd["zones"][1]["current"]["word"] == "active" and odd["forecast"] is None
assert odd["zones"][2]["current"] == {"level": 5, "word": "major storm"}

# FMI's R-index: each station with its own limits; predicted RX only under forecast
f = block["fmi_r"]
st = {r["id"]: r for r in f["stations"]}
assert f["stations_with_value"] == 10 and st["KEV"]["r"] == 63 and (st["KEV"]["limit_lower"], st["KEV"]["limit_higher"]) == (55, 165)
assert st["MUO"]["r"] is None and st["MUO"]["rx_previous_hour"] == {"value": None, "level": None} and st["KEV"]["rx_previous_hour"]["value"] == 60
assert st["MAS"]["r"] is None and st["MAS"]["lat"] is None and "rx_previous_hour" not in st["RAN"]      # stations in one file only
fc = {r["id"]: r for r in f["forecast"]["stations"]}
assert f["forecast"]["issued"] == "2026-12-11T04:15:10Z" and fc["KEV"]["rx_max"] == {"value": 61, "level": "low"} and "rx_error" not in f
assert "not found on a public page" in f["unit"] and "own station's" in f["not"]

# IU and IL: derived values only
iu = block["image_iu_il"]
assert iu["latest"] == {"time": "2026-12-11T04:09:20Z", "iu_nt": 13.4, "il_nt": -1.7, "stations_used": 11} and len(iu["stations"]) == 11
assert iu["il_min_24h"] == {"nt": -43.6, "time": "2026-12-11T03:18:20Z"} and iu["by_10min"]["start"] == "2026-12-11T02:30:00Z"
assert iu["by_10min"]["il_min_nt"][4] == -43.6 and len(iu["by_10min"]["iu_max_nt"]) == 10 and iu["cadence_s"] == 60

# PCN: two day files joined, the third absent; quarter hours with too few minutes are null
p = block["pcn"]
assert p["latest"] == {"time": "2026-12-11T04:08:00Z", "value": 0.22} and p["max_24h"] == {"value": 1.32, "time": "2026-12-10T23:35:00Z"}
assert p["by_15min"]["start"] == "2026-12-10T23:15:00Z" and p["by_15min"]["mean"][:4] == [0.88, 1.18, 0.83, None] and len(p["by_15min"]["mean"]) == 20
assert G.parse_pcn("DATE       TIME         DOY       PCN   |\r\n2026-12-11 00:00:00.000 345        0.99\r\n2026-12-11 00:01:00.000 345    99999.00\r\n"
                   "2026-12-11 00:02:00.000 345       -0.40\r\n") == [(T0, 0.99), (T0 + timedelta(minutes=2), -0.4)]


# a forecast is only ever under a key named forecast
def paths(o, at=()):
    if isinstance(o, dict):
        for k, v in o.items():
            yield at + (k,)
            yield from paths(v, at + (k,))
    elif isinstance(o, list):
        for v in o:
            yield from paths(v, at)


FORECAST = {"next_6h", "next_24h", "warning_next_6h", "warning_next_24h", "rx_min", "rx_max", "forecast_6", "forecast_24", "RXmin", "RXmax"}
seen = [p for p in paths(block) if p[-1] in FORECAST]
assert seen and all("forecast" in p[:-1] for p in seen) and {p[0] for p in paths(block) if "forecast" in p} == {"zones_canada", "fmi_r"}

# nothing answers: every member is stale with its error and no values, and nothing is raised
def down(url):
    raise OSError("HTTP Error 503: Service Unavailable")


b0, s0, g0 = G.collect(NOW, down)
assert g0 == {} and all(s["stale"] and s["error"] and s["fetched"] is None for s in s0)
for k in KEYS:
    assert b0[k]["stale"] is True and "503" in b0[k]["error"] and b0[k]["time"] is None
    assert set(b0[k]) == set(G.MEMBERS[k]["base"]) | {"time", "stale", "error"}, k
bad, _, _ = G.collect(NOW, lambda url: b"<html>temporarily unavailable</html>")
assert all(bad[k]["stale"] and bad[k]["error"] and "latest" not in bad[k] and "zones" not in bad[k] for k in KEYS)

# answers too old: stale, the values left out, the newest value's time kept
late = NOW + timedelta(hours=7)
b1, s1, _ = G.collect(late, saved)
assert all(b1[k]["stale"] and "old" in b1[k]["error"] for k in KEYS if k != "usgs_observatories") and all(s["stale"] for s in s1)
assert b1["hp30"]["time"] == "2026-12-11T04:00:00Z" and "latest" not in b1["hp30"] and "series" not in b1["hp30"]
assert b1["usgs_observatories"]["stale"] and b1["usgs_observatories"]["error"].startswith("no observatory has a current reading: BRW ")
assert "observatories" not in b1["usgs_observatories"]

# one source down: only its member is stale; FMI's second file down: the measured rows stay and forecast is null
def partly(url):
    if "spaceweather.gc.ca" in url or "RX_latest" in url or "index=Hp60" in url:
        raise OSError("timed out")
    return saved(url)


b2, s2, _ = G.collect(NOW, partly)
assert [k for k in KEYS if b2[k]["stale"]] == ["hp60", "zones_canada"] and [s["id"] for s in s2 if s["stale"]] == ["gfz-hpo", "nrcan-zones"]
assert s2[0]["fetched"] and s2[0]["error"] == "hp60: timed out" and s2[3]["fetched"] is None
assert b2["fmi_r"]["forecast"] is None and b2["fmi_r"]["rx_error"] == "timed out" and "rx_previous_hour" not in b2["fmi_r"]["stations"][0]

# a source that hangs costs no more than the time allowed
t0 = time.monotonic()
ok, err = G.fetch_many({"slow": "https://a.example/x", "fast": "https://b.example/y"},
                       lambda url: time.sleep(3) if "a.example" in url else b"1", budget=0.4)
assert time.monotonic() - t0 < 2 and ok == {"fast": b"1"} and err == {"slow": "no answer within 0.4 s"}

# Hp30 by UTC day
whole = saved(G.daily_url(NOW))
days = G.daily_rows(G.parse_gfz(whole, "Hp30"))
assert days[0] == {"day": "2025-10-01", "hp30_max": 7.0, "hp30_mean": 4.875, "n": 48} and days[-1] == {"day": "2026-12-11", "hp30_max": 4.0, "hp30_mean": 2.833, "n": 8}
only = G.hp30_daily(None, NOW, recent=G.parse_gfz(got["hp30"], "Hp30"))        # nothing kept and no whole series: the recent days alone
assert (only["from"], only["to"], only["series_read"], len(only["days"])) == ("2026-12-09", "2026-12-11", None, 3)
assert G.hp30_daily(None, NOW) is None

# attach: one new key, seven more sources, the daily file; the whole series is read once and then kept for 20 hours
asked = []


def counting(url):
    asked.append(G.fixture_name(url))
    return saved(url)


said = io.StringIO()
with tempfile.TemporaryDirectory() as t, contextlib.redirect_stdout(said):
    rel, site = os.path.join(t, "rel"), os.path.join(t, "site")
    cur = {"contract": "nf-swx/1", "scales": {"G": {"now": 0}}, "sources": [{"id": "noaa-swpc"}]}
    G.DAILY_MIN_SHARE, keep = 0.01, G.DAILY_MIN_SHARE              # the saved series is a few days of the 14 months
    out = G.attach(cur, rel, site, NOW, getter=counting)
    assert out is cur["geomag"] and set(cur) == {"contract", "scales", "sources", "geomag"} and cur["scales"] == {"G": {"now": 0}}
    assert [s["id"] for s in cur["sources"]] == ["noaa-swpc"] + IDS and asked.count("hp30_all.json") == 1
    daily = json.load(open(os.path.join(site, "data", "swx", "hp30-daily.json"), encoding="utf-8"))
    assert (daily["contract"], daily["from"], daily["to"], daily["series_read"]) == ("nf-swx/1", "2025-10-01", "2026-12-11", "2026-12-11T04:17:00Z")
    assert daily["days"] == days and daily["source"]["id"] == "gfz-hpo" and daily["source"]["licence"] == "CC BY 4.0" and "not NOAA's G scale" in daily["note"]
    assert out["hp30_daily"] == {"file": "https://noisefloor.theintelligence.company/data/swx/hp30-daily.json", "from": "2025-10-01",
                                 "to": "2026-12-11", "note": out["hp30_daily"]["note"]}
    kept = json.load(open(os.path.join(rel, "hp30-daily.json"), encoding="utf-8"))
    assert kept["series_read"] == "2026-12-11T04:17:00Z" and not G.daily_due(rel, NOW + timedelta(hours=19)) and G.daily_due(rel, NOW + timedelta(hours=20))
    cur2 = {"sources": []}
    G.attach(cur2, rel, site, NOW + timedelta(minutes=30), getter=counting)
    assert asked.count("hp30_all.json") == 1 and cur2["geomag"]["hp30"]["stale"] is False and len(cur2["sources"]) == 7
    G.DAILY_MIN_SHARE = keep                                         # a day later the answer is far too short: refused, the kept copy stays
    cur3 = {"sources": []}
    G.attach(cur3, rel, site, NOW + timedelta(hours=21), getter=counting)
    assert asked.count("hp30_all.json") == 2 and json.load(open(os.path.join(rel, "hp30-daily.json")))["series_read"] == "2026-12-11T04:17:00Z"
    assert cur3["geomag"]["hp30"]["stale"] is True and json.load(open(os.path.join(site, "data", "swx", "hp30-daily.json")))["days"] == days
    # a cut-off recent answer never lowers a day's count
    short = [r for r in G.parse_gfz(got["hp30"], "Hp30") if r[0] >= G.ts("2026-12-10T12:00:00Z")]
    assert G.hp30_daily(rel, NOW, recent=short)["days"] == days
    # with swx_now's --raw folder: read from its swx_geomag/ folder, or left out when there is none
    cur4 = {"sources": []}
    assert G.attach(cur4, rel, site, NOW, raw=os.path.join(ROOT, "tests", "fixtures", "swx_now")) is None and cur4 == {"sources": []}
    # an offset is kept beside the release files, read again at the next run, and written only when it changes
    def offset():
        return json.load(open(os.path.join(rel, G.DST_NAME), encoding="utf-8"))["offset"]
    assert offset()["version"] == "unknown"
    sent, real = [], G._upload
    G._upload = lambda path: sent.append(os.path.basename(path)) or len(sent) > 1
    mine = {"cross_check": {"fault": "Dst4", "fault_since": "2026-12-10T13:21:00Z", "fault_step_nt": -39.3}}
    for _ in range(3):                                                # the first upload fails and is tried again once
        G.keep_dst(rel, mine, NOW, upload=True)
    G.keep_dst(rel, {"stale": True}, NOW, upload=True)
    G._upload = real
    assert sent == ["dst-offset.json"] * 2 and offset() == {"version": "Dst4", "since": "2026-12-10T13:21:00Z", "step_nt": -39.3}
    assert G.attach(cur4, rel, site, NOW, raw=os.path.join(ROOT, "tests", "fixtures"))["dst_usgs"]["version"] == "Dst3"
    assert offset()["version"] == "Dst4" and G.dst_kept(rel) == KEPT and G.dst_kept(None) is None
    # nothing here can stop the run
    assert G.attach(None, rel, site, NOW, getter=saved) is None
    assert G.attach({"sources": []}, os.path.join(t, "none"), os.path.join(t, "s2"), NOW, getter=down)["pcn"]["stale"] is True
    assert not os.path.exists(os.path.join(t, "s2", "data", "swx", "hp30-daily.json"))

log = said.getvalue()
assert log.startswith("swx_geomag: 7 of 7 sources read in ") and "::warning::swx_geomag: Hp30 series since 2025-10-01 not read: only 5 of" in log
assert "::warning::swx_geomag: dtu-pc: pcn: HTTP Error 503" in log and "::warning::swx_geomag: left out of this run: " in log

# the space weather file's builder calls it; the release cache keeps the daily file; the registry and the Data page name every part
assert "swx_geomag.attach(" in open(os.path.join(ROOT, "tools", "swx_now.py"), encoding="utf-8").read()
import csv  # noqa: E402
import fetch_release_files  # noqa: E402
assert fetch_release_files.FILES.match(G.DAILY_NAME) and fetch_release_files.FILES.match("swx-history.json")
reg = {r["id"]: r for r in csv.DictReader(open(os.path.join(ROOT, "registry", "sources.csv"), encoding="utf-8", newline=""))}
assert all(reg[i]["use"] == "ingest" and "geomag." in reg[i]["notes"] and "read 2026-12-11" in reg[i]["notes"] for i in IDS)
assert reg["nrcan-zones"]["commercial"] == "no" and all(reg[i]["commercial"] == "yes" for i in IDS if i != "nrcan-zones")
page = open(os.path.join(ROOT, "site_src", "data.html"), encoding="utf-8").read()
assert all(f"<code>geomag.{k}</code>" in page for k in KEYS) and "/data/swx/hp30-daily.json" in page
print("test_swx_geomag: ok")
