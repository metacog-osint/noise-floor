"""The radiation part of the space weather file (tools/swx_radiation.py): readers, the usual level, the two labels,
and the failure paths. Every series here is made up; no station's data is in the repo.
Run as a plain script: python tests/test_swx_radiation.py"""
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import swx_radiation as R  # noqa: E402

UTC = timezone.utc
NOW = datetime(2026, 12, 11, 4, 20, tzinfo=UTC)


class Noise:
    """A fixed pseudo-random sequence, so the made-up count rates are the same on every run."""
    def __init__(self, seed):
        self.x = seed

    def __call__(self):                     # roughly normal, mean 0, sd 1
        tot = 0.0
        for _ in range(12):
            self.x = (1103515245 * self.x + 12345) % 2 ** 31
            tot += self.x / 2 ** 31
        return tot - 6.0


def oulu_json(rows):
    return json.dumps({"station": "MADE UP", "data": [{"time:": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "uncorr:": int(v), "corr:": v,
                                                       "pressure:": 1000.0} for t, v in rows]}).encode()


def series(level, sd_min, seed, end, minute_days=4, hour_days=33, bump=None, drop=None, nd=None):
    """Made-up 1-minute and hourly rows ending at `end`. bump: (start, minutes, pct) lifts the minutes; drop:
    (start, pct) lowers every value from `start` on. nd: decimals kept (NEST gives counts per second to three)."""
    rnd = Noise(seed)

    def f(t):
        v = 1.0
        if bump and bump[0] <= t < bump[0] + timedelta(minutes=bump[1]):
            v += bump[2] / 100
        if drop and t >= drop[0]:
            v -= drop[1] / 100
        return v
    t0 = (end - timedelta(days=minute_days)).replace(hour=0, minute=0)
    mins = [(t0 + timedelta(minutes=i), round(level * f(t0 + timedelta(minutes=i)) * (1 + sd_min / 100 * rnd()), nd))
            for i in range(int((end - t0).total_seconds() // 60))]
    h0 = (end - timedelta(days=hour_days)).replace(hour=0, minute=0)
    hours = [(h0 + timedelta(hours=i), round(level * f(h0 + timedelta(hours=i)) * (1 + sd_min / 100 / 7.7 * rnd()), nd))
             for i in range(int((end - h0).total_seconds() // 3600))]
    return mins, hours


def nest_page(a, b):
    """NEST's ASCII page for two stations whose made-up rows share their times."""
    assert [t for t, _ in a] == [t for t, _ in b]
    return ("<html><pre><code>#      STATION: SOPO, THUL\n#\n                       SOPO    THUL\n"
            + "\n".join(f"{t:%Y-%m-%d %H:%M:%S};{x:.3f};{y:.3f}" for (t, x), (_, y) in zip(a, b)) + "\n</code></pre></html>").encode()


def raw_for(oulu, domc, nairas=True, sopo=None, thul=None):
    """The files of one run. South Pole and Thule are quiet unless given (both must end at the same time)."""
    sopo, thul = sopo or SP, thul or TH
    raw = {"rad_OULU_1m.json": oulu_json(oulu[0]), "rad_OULU_1h.json": oulu_json(oulu[1]),
           "rad_DOMC_1m.json": oulu_json(domc[0]), "rad_DOMC_1h.json": oulu_json(domc[1]),
           "rad_nest_1m.txt": nest_page(sopo[0], thul[0]), "rad_nest_1h.txt": nest_page(sopo[1], thul[1])}
    if nairas:
        raw["rad_nairas.json"] = NAIRAS_FILE.encode()
        raw["rad_nairas.name"] = (R.NAIRAS + "2026/12/20261211_020000_MaxValues.json").encode()
    return raw


# ---- readers
rows = R.parse_oulu(b'{"data": [{"time:": "2026-12-11T04:02:00Z", "uncorr:": 6209, "corr:": 6417, "pressure:": 1004.2},'
                    b'{"time:": "2026-12-11T04:01:00Z", "uncorr:": 5823, "corr:": 6018, "pressure:": 1004.19},'
                    b'{"time:": "2026-12-11T04:03:00Z", "uncorr:": 0, "corr:": 0, "pressure:": 0}]}')
assert rows == [(datetime(2026, 12, 11, 4, 1, tzinfo=UTC), 6018.0), (datetime(2026, 12, 11, 4, 2, tzinfo=UTC), 6417.0)], rows
assert "station=DOMC" in R.oulu_url("DOMC", NOW.date(), NOW.date(), 60) and "resolution=60&outputmode=json" in R.oulu_url("DOMC", NOW.date(), NOW.date(), 60)

NEST_PAGE = """<html><pre><code>#      STATION: AAAA, BBBB
# Timestamps always correspond to the beginning of the time interval
#
                       AAAA    BBBB
2026-12-10 01:51:00;154.392;104.609
2026-12-10 01:52:00;null;100.479
2026-12-10 01:53:00;153.264;   null
</code></pre>Total Running Time:0.044 sec</html>"""
nest = R.parse_nest(NEST_PAGE)
assert [v for _, v in nest["AAAA"]] == [154.392, 153.264] and [v for _, v in nest["BBBB"]] == [104.609, 100.479], nest
assert nest["AAAA"][0][0] == datetime(2026, 12, 10, 1, 51, tzinfo=UTC)
assert "stations[]=AAAA&stations[]=BBBB" in R.nest_url(["AAAA", "BBBB"], 1, 3) and "tresolution=1&" in R.nest_url(["AAAA"], 1, 3)
assert "tabchoice=revori" in R.nest_url(["AAAA"], 60, 30) and "tresolution=60&" in R.nest_url(["AAAA"], 60, 30)   # hours from the 1-minute table

# NAIRAS writes two JSON objects one after the other; -999 marks a missing input
NAIRAS_FILE = ('{"altitude": [5, 11, 15, 20, 40], "Ionization": [1, 2, 3, 4, 5], "EffectiveDose": [1.26, 7.39, 13.1, 18.8, 33.7]}'
               '{"Neutron_Monitor": {"LOMNICKY": 1066.06, "THULE": 997.26, "OULU": 760.37, "IZMIRAN": -999.0, "GCRPhi": 1031.6,'
               ' "AVERAGE_VALID_FROM_REALTIME": 1}}')
n = R.parse_nairas(NAIRAS_FILE, "x/20261211_020000_MaxValues.json")
assert n["valid"] == datetime(2026, 12, 11, 2, tzinfo=UTC) and n["missing"] == ["IZMIRAN"], n
assert [r["usv_h"] for r in n["rows"]] == [1.26, 7.39, 13.1, 18.8, 33.7]
assert [r["in_fl250_460"] for r in n["rows"]] == [False, True, False, False, False] and n["rows"][1]["alt_ft"] == 36100
for bad in ('{"altitude": [5, 11], "EffectiveDose": [1.0]}', '{"altitude": [5], "EffectiveDose": [-3]}', '{"x": 1}'):
    try:
        R.parse_nairas(bad, "20261211_020000_MaxValues.json")
        raise AssertionError(f"accepted {bad}")
    except ValueError:
        pass

# ---- a quiet day: nothing labelled, both parts apart, each with its label
O, D = series(6100, 1.9, 7, NOW), series(1045, 3.2, 11, NOW - timedelta(hours=28))
SP, TH = series(281.0, 1.2, 13, NOW, nd=3), series(116.8, 1.6, 17, NOW, nd=3)          # counts per second, as NEST gives them
block, ser, src = R.build(raw_for(O, D), {}, NOW, advisories=[], protons=[])
nm, dose = block["measured_neutron_monitors"], block["modelled_dose"]
assert set(block) == {"notice", "measured_neutron_monitors", "modelled_dose", "icao_radiation_advisories"}
assert nm["kind"] == "measurement" and dose["kind"] == "model" and "not a measurement" in dose["label"] and "not a dose" in nm["label"]
assert "Not health advice and not flight advice" in block["notice"]
ou, dc, sp, th = nm["stations"]
assert [s["id"] for s in nm["stations"]] == ["OULU", "DOMC", "SOPO", "THUL"] and not any(s["stale"] for s in nm["stations"]) and not nm["stale"]
assert 99 < sp["pct_1h"] < 101 and 99 < th["pct_24h"] < 101 and sp["behind_min"] == 0 and sp["source"] == "nmdb-nest", (sp, th)
assert 16500 < sp["usual"]["counts_per_min"] < 17200 and 6900 < th["usual"]["counts_per_min"] < 7100          # per second times 60
assert "University of Wisconsin, River Falls" in sp["credit"] and "Bartol Research Institute" in th["credit"]
assert (sp["alt_m"], sp["cutoff_gv"], th["alt_m"], th["cutoff_gv"]) == (2820, 0.1, 26, 0.3)
assert 99 < ou["pct_1h"] < 101 and 99 < ou["pct_24h"] < 101 and ou["behind_min"] == 0 and ou["usual"]["hours"] == 648, ou
assert dc["behind_min"] == 28 * 60 and dc["time"] == "2026-12-10T00:20:00Z" and dc["cutoff_gv"] == 0.01, dc
assert "Sodankyla Geophysical Observatory" in ou["credit"] and "IPEV program n903" in dc["credit"]
g, fd = nm["possible_gle"], nm["forbush_decrease"]
assert g["flag"] is False and not g["events"] and not g["single_station_rises"] and g["judged_to"] == "2026-12-11T04:20:00Z", g
assert fd["flag"] is False and fd["stations"] == [] and "gle.oulu.fi" in g["rule"] and "not that radiation rose" in fd["rule"]
assert dose["valid"] == "2026-12-11T02:00:00Z" and not dose["stale"] and dose["inputs_missing"] == ["IZMIRAN"]
assert dose["max_effective_dose_rate"][1] == {"alt_km": 11, "alt_ft": 36100, "usv_h": 7.39, "in_fl250_460": True}
assert dose["icao_levels"]["moderate_usv_h"] == 30 and dose["icao_levels"]["severe_usv_h"] == 80
assert block["icao_radiation_advisories"] == {"listing_read": True, "in_force": [], "note": block["icao_radiation_advisories"]["note"]}
assert [s["id"] for s in src] == ["oulu-nm", "nmdb-nest", "nairas-iswa"] and not any(s["stale"] for s in src)
nmdb = src[1]
assert "We acknowledge the NMDB database www.nmdb.eu" in nmdb["credit"] and "River Falls" in nmdb["credit"] and "Bartol" in nmdb["credit"]
assert "principal investigator" in nmdb["conditions"] and "must be told these conditions" in nmdb["conditions"]
assert [s["id"] for s in ser["stations"]] == ["OULU", "DOMC", "SOPO", "THUL"] and ser["contract"] == "nf-swx/1"
assert [s["id"] for s in ser["sources"]] == ["oulu-nm", "nmdb-nest"] and ser["sources"][1]["conditions"] == nmdb["conditions"]
m = ser["stations"][0]["minutes"]
assert m["step_s"] == 60 and len(m["pct"]) == 360 and ser["stations"][0]["hourly"]["step_s"] == 3600
assert len(json.dumps(ser)) < 120000, len(json.dumps(ser))
assert "nairas-iswa" not in [s["id"] for s in ser["sources"]]           # the series file is the measured part only

# ---- a rise at both stations with protons at S1: labelled; without protons: not; too soon to say: not yet judged
T = datetime(2026, 12, 9, 10, 15, tzinfo=UTC)
O2 = series(6100, 1.9, 7, NOW, bump=(T, 180, 8))
D2 = series(1045, 3.2, 11, NOW - timedelta(hours=28), bump=(T + timedelta(minutes=20), 180, 14))
P_HIGH = [{"start": "2026-12-09T11:00:00Z", "protons_10mev_max": 85.0, "protons_100mev_max": 4.2},
          {"start": "2026-12-09T09:00:00Z", "protons_10mev_max": 0.4, "protons_100mev_max": 0.2}]
P_LOW = [{"start": "2026-12-09T11:00:00Z", "protons_10mev_max": 0.6, "protons_100mev_max": 0.2}]
# a radiation storm already under way: protons at 10 MeV and above are over S1, those at 100 MeV and above are not
P_STORM = [{"start": "2026-12-09T11:00:00Z", "protons_10mev_max": 150.0, "protons_100mev_max": 0.23}]
b2, _, _ = R.build(raw_for(O2, D2), {}, NOW, protons=P_HIGH)
g2 = b2["measured_neutron_monitors"]["possible_gle"]
assert g2["flag"] is True and len(g2["events"]) == 1 and g2["text"].startswith("Possible ground level enhancement"), g2["text"]
ev = g2["events"][0]
assert ev["labelled"] is True and ev["goes_protons_at_s1"] is True and ev["goes_protons_10mev_max_pfu"] == 85.0 and ev["near_sea_level_station"]
assert ev["goes_protons_100mev_at_1pfu"] is True and ev["goes_protons_100mev_max_pfu"] == 4.2 and "100 MeV and above up to 4.2 pfu" in g2["text"]
g2s = R.build(raw_for(O2, D2), {}, NOW, protons=P_STORM)[0]["measured_neutron_monitors"]["possible_gle"]
assert g2s["flag"] is False and g2s["events"][0]["labelled"] is False and g2s["events"][0]["goes_protons_at_s1"] is True, g2s
assert g2s["events"][0]["goes_protons_100mev_at_1pfu"] is False and "100 MeV and above stayed under 1 pfu" in g2s["text"], g2s["text"]
old = R.build(raw_for(O2, D2), {}, NOW, protons=[{"start": "2026-12-09T11:00:00Z", "protons_10mev_max": 85.0}])[0]
assert old["measured_neutron_monitors"]["possible_gle"]["flag"] is None      # no 100 MeV values read: never a yes
assert [s["id"] for s in ev["stations"]] == ["OULU", "DOMC"] and ev["start"] == "2026-12-09T10:15:00Z", ev
assert 6 < ev["stations"][0]["peak_pct"] < 11 and 10 < ev["stations"][1]["peak_pct"] < 19, ev
assert "not a confirmed event" in g2["text"] and "icao_radiation_advisories" not in b2      # no advisories passed in
g3 = R.build(raw_for(O2, D2), {}, NOW, protons=P_LOW)[0]["measured_neutron_monitors"]["possible_gle"]
assert g3["flag"] is False and g3["events"][0]["labelled"] is False and "not labelled" in g3["text"], g3["text"]
soon = T + timedelta(hours=2)                                 # two hours after the rise began, protons still low
g4 = R.build(raw_for(series(6100, 1.9, 7, soon, bump=(T, 180, 8)), series(1045, 3.2, 11, soon, bump=(T, 180, 14))), {}, soon,
             protons=P_LOW)[0]["measured_neutron_monitors"]["possible_gle"]
assert g4["flag"] is None and g4["events"][0]["labelled"] is None and g4["text"].startswith("Not yet judged"), g4

# ---- the two polar stations read through NEST: South Pole and Thule alone are enough, because Thule is near sea level;
# South Pole and Dome C are both high, so their pair is listed and not labelled; four stations read as a list
SP2 = series(281.0, 1.2, 13, NOW, nd=3, bump=(T - timedelta(minutes=5), 180, 6))
TH2 = series(116.8, 1.6, 17, NOW, nd=3, bump=(T + timedelta(minutes=10), 180, 5))
g7 = R.build(raw_for(O, D, sopo=SP2, thul=TH2), {}, NOW, protons=P_HIGH)[0]["measured_neutron_monitors"]["possible_gle"]
assert g7["flag"] is True and [s["id"] for s in g7["events"][0]["stations"]] == ["SOPO", "THUL"], g7
assert g7["events"][0]["near_sea_level_station"] is True and "South Pole rose by up to" in g7["text"] and " and Thule rose by up to" in g7["text"]
g8 = R.build(raw_for(O, D2, sopo=SP2), {}, NOW, protons=P_HIGH)[0]["measured_neutron_monitors"]["possible_gle"]
assert g8["flag"] is False and g8["events"][0]["near_sea_level_station"] is False and g8["events"][0]["labelled"] is False, g8
assert "no station near sea level showed it" in g8["text"], g8["text"]
g9 = R.build(raw_for(O2, D2, sopo=SP2, thul=TH2), {}, NOW, protons=P_HIGH)[0]["measured_neutron_monitors"]["possible_gle"]
assert g9["flag"] is True and len(g9["events"]) == 1 and not g9["single_station_rises"], g9
assert [s["id"] for s in g9["events"][0]["stations"]] == ["SOPO", "OULU", "THUL", "DOMC"] and g9["events"][0]["start"] == "2026-12-09T10:10:00Z"
assert g9["text"].count(", ") >= 3 and "the few stations it reads" in g9["text"], g9["text"]
g5 = R.build(raw_for(O2, D2), {}, NOW, protons=None)[0]["measured_neutron_monitors"]["possible_gle"]
assert g5["flag"] is None and "could not be read" in g5["text"], g5["text"]                 # GOES not read: never a yes

# ---- a rise at one station alone is listed, never labelled; a one-minute spike is not a rise
g6 = R.build(raw_for(O2, D), {}, NOW, protons=P_HIGH)[0]["measured_neutron_monitors"]["possible_gle"]
assert g6["flag"] is False and not g6["events"] and len(g6["single_station_rises"]) == 1, g6
assert g6["single_station_rises"][0]["id"] == "OULU" and g6["single_station_rises"][0]["no_rise_at"] == ["DOMC", "SOPO", "THUL"]
late = R.build(raw_for(series(6100, 1.9, 7, NOW, bump=(NOW - timedelta(hours=3), 120, 8)), D), {}, NOW, protons=P_HIGH)[0]
one = late["measured_neutron_monitors"]["possible_gle"]["single_station_rises"]
assert len(one) == 1 and one[0]["not_yet_in"] == ["DOMC"] and one[0]["no_rise_at"] == ["SOPO", "THUL"], one    # Dome C's record lags a day
spike = R.build(raw_for(series(6100, 1.9, 7, NOW, bump=(T, 4, 60)), series(1045, 3.2, 11, NOW - timedelta(hours=28), bump=(T, 4, 60))),
                {}, NOW, protons=P_HIGH)[0]["measured_neutron_monitors"]["possible_gle"]
assert spike["flag"] is False and not spike["events"] and not spike["single_station_rises"], spike

# ---- Forbush decrease: both stations 5% down for three days; one day is "a decrease under way"; one station is not a label
start = NOW - timedelta(days=3)
f1 = R.build(raw_for(series(6100, 1.9, 7, NOW, drop=(start, 5)), series(1045, 3.2, 11, NOW - timedelta(hours=28), drop=(start, 6))),
             {}, NOW)[0]["measured_neutron_monitors"]
assert f1["forbush_decrease"]["flag"] is True and f1["forbush_decrease"]["state"] == "Forbush decrease", f1["forbush_decrease"]
assert [s["id"] for s in f1["forbush_decrease"]["stations"]] == ["OULU", "DOMC"] and 94 < f1["stations"][0]["pct_24h"] < 96
assert f1["stations"][0]["decrease"]["since"][:13] <= "2026-12-08T10" and f1["forbush_decrease"]["days"] >= 1.5
assert f1["possible_gle"]["flag"] is False and not f1["possible_gle"]["single_station_rises"]     # a drop is never a rise
day1 = NOW - timedelta(hours=30)
f2 = R.build(raw_for(series(6100, 1.9, 7, NOW, drop=(day1, 6)), series(1045, 3.2, 11, NOW, drop=(day1, 6))), {}, NOW)[0]
f2 = f2["measured_neutron_monitors"]["forbush_decrease"]
assert f2["flag"] is False and f2["state"] == "a decrease under way" and f2["text"].startswith("A decrease under way"), f2
f3 = R.build(raw_for(series(6100, 1.9, 7, NOW, drop=(start, 5)), D), {}, NOW)[0]["measured_neutron_monitors"]["forbush_decrease"]
assert f3["flag"] is False and f3["state"] is None and len(f3["stations"]) == 1 and "nothing is labelled" in f3["text"], f3
assert f3["text"].startswith("Oulu is ") and "the other 3 stations are not" in f3["text"], f3["text"]
# two stations three days down and a third only since yesterday: labelled, and the days are those the two share
f4 = R.build(raw_for(O, D, sopo=series(281.0, 1.2, 13, NOW, nd=3, drop=(start, 5)), thul=series(116.8, 1.6, 17, NOW, nd=3, drop=(start, 5))),
             {}, NOW)[0]["measured_neutron_monitors"]["forbush_decrease"]
assert f4["flag"] is True and [s["id"] for s in f4["stations"]] == ["SOPO", "THUL"] and f4["text"].startswith("Forbush decrease: South Pole at "), f4
f5 = R.build(raw_for(series(6100, 1.9, 7, NOW, drop=(day1, 6)), D, sopo=series(281.0, 1.2, 13, NOW, nd=3, drop=(start, 5)),
                     thul=series(116.8, 1.6, 17, NOW, nd=3, drop=(start, 5))), {}, NOW)[0]["measured_neutron_monitors"]["forbush_decrease"]
assert f5["flag"] is True and [s["id"] for s in f5["stations"]] == ["OULU", "SOPO", "THUL"] and f5["days"] >= 2, f5
assert R.forbush([], 0, {})["flag"] is None and R.forbush([], 4, {})["flag"] is False

# ---- failures: a source that was not read is stale and says why; nothing is ever shown as quiet
b7, s7, src7 = R.build({}, {"rad_OULU_1m.json": "timed out", "rad_nairas.json": "HTTP Error 403: Forbidden"}, NOW, advisories=[],
                       advisories_read=False)
nm7 = b7["measured_neutron_monitors"]
assert nm7["stale"] and all(s["stale"] for s in nm7["stations"]) and nm7["possible_gle"]["flag"] is None
assert nm7["forbush_decrease"]["flag"] is None and b7["modelled_dose"]["stale"] and b7["modelled_dose"]["max_effective_dose_rate"] == []
assert b7["modelled_dose"]["error"] == "HTTP Error 403: Forbidden" and all(s["stale"] for s in src7)
assert b7["icao_radiation_advisories"]["in_force"] is None and s7["stations"] == []
old = R.build(raw_for(O, D), {}, NOW + timedelta(hours=9))[0]                 # the same files, nine hours on
assert old["measured_neutron_monitors"]["stations"][0]["stale"] and old["modelled_dose"]["stale"]
adv = [{"id": "PECASUS-2026/7", "effect": "RADIATION", "in_force": True}, {"id": "SWPC-2026/3", "effect": "GNSS", "in_force": True},
       {"id": "ACFJ-2026/1", "effect": "RADIATION", "in_force": False}]
assert R.build(raw_for(O, D), {}, NOW, advisories=adv)[0]["icao_radiation_advisories"]["in_force"] == ["PECASUS-2026/7"]


def boom(url, timeout=None):
    raise OSError("no network in this test")


with tempfile.TemporaryDirectory() as tmp:
    cur = {"advisories": [], "sources": [{"id": "noaa-swpc"}], "particles": {"series": []}}
    R.attach(cur, tmp, NOW, getter=boom)                        # every request fails: the file still gets its block
    assert cur["radiation"]["measured_neutron_monitors"]["stale"] and cur["radiation"]["modelled_dose"]["stale"]
    assert [s["id"] for s in cur["sources"]] == ["noaa-swpc", "oulu-nm", "nmdb-nest", "nairas-iswa"]
    assert json.load(open(os.path.join(tmp, "data", "swx", "radiation.json"), encoding="utf-8"))["stations"] == []
    calls = []

    def fake(url, timeout=None):
        calls.append(url)
        if "MaxValues.json" in url:
            return NAIRAS_FILE.encode()
        if "iswa.gsfc.nasa.gov" in url:
            return b'<a href="20261211_010000_MaxValues.json">x</a> <a href="20261211_020000_MaxValues.json">x</a>'
        if "nmdb.eu" in url:
            assert "stations[]=SOPO&stations[]=THUL" in url, url
            return nest_page(SP[0], TH[0]) if "tresolution=1&" in url else nest_page(SP[1], TH[1])
        st = "OULU" if "station=OULU" in url else "DOMC"
        pair = O if st == "OULU" else D
        return oulu_json(pair[0] if "resolution=1&" in url else pair[1])
    cur = {"advisories": [], "advisories_state": "not read", "sources": []}
    R.attach(cur, tmp, NOW, save_dir=os.path.join(tmp, "raw"), getter=fake)
    rad = cur["radiation"]
    assert not rad["measured_neutron_monitors"]["stale"] and rad["modelled_dose"]["valid"] == "2026-12-11T02:00:00Z"
    assert rad["modelled_dose"]["file"].endswith("/2026/12/20261211_020000_MaxValues.json")      # the newest one listed
    assert rad["icao_radiation_advisories"]["listing_read"] is False and len(calls) == 8, calls
    assert sorted(os.listdir(os.path.join(tmp, "raw"))) == ["rad_DOMC_1h.json", "rad_DOMC_1m.json", "rad_OULU_1h.json",
                                                            "rad_OULU_1m.json", "rad_nairas.json", "rad_nairas.name",
                                                            "rad_nest_1h.txt", "rad_nest_1m.txt"]
    cur2 = {"sources": []}
    R.attach(cur2, tmp, NOW, raw_dir=os.path.join(tmp, "raw"), getter=boom)          # from saved files, no network
    assert cur2["radiation"]["measured_neutron_monitors"]["stations"][0]["pct_1h"] == rad["measured_neutron_monitors"]["stations"][0]["pct_1h"]
    R.attach({"sources": None}, os.path.join(tmp, "nope"), NOW, getter=fake)         # a broken caller never raises

# a host that never answers costs no more than the time allowed, and its files count as not read
import time  # noqa: E402


def hang(url, timeout=None):
    if "iswa.gsfc.nasa.gov" in url:
        time.sleep(30)
    raise OSError("refused")


t0 = time.monotonic()
raw_h, err_h = R.collect(NOW, getter=hang, budget=2.5)
assert time.monotonic() - t0 < 8 and not raw_h and err_h["rad_nairas.json"] == "no answer within the time for this part", err_h
assert err_h["rad_OULU_1m.json"] == "refused" and err_h["rad_nest_1m.txt"] == "refused"

# every station listed names the registry row that covers it, and that row exists with use=ingest
import csv  # noqa: E402
reg = {r["id"]: r for r in csv.DictReader(open(os.path.join(ROOT, "registry", "sources.csv"), encoding="utf-8", newline=""))}
for st in R.STATIONS + R.NEST_STATIONS:
    assert reg[st["source"]]["use"] == "ingest", st["id"]
    assert st["name"] in reg[st["source"]]["notes"] or st["name"] in reg[st["source"]]["gives"], f"{st['id']}: not named in its registry row"
assert reg["nairas-iswa"]["use"] == "ingest" and reg["nmdb-nest"]["use"] == "ingest"
for st in R.NEST_STATIONS:                          # the credit each station page asks for is quoted in the row, word for word
    assert st["credit"].rstrip(".") in reg["nmdb-nest"]["notes"], st["id"]
print("test_swx_radiation: ok")
