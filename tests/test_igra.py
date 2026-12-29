"""Offline tests for tools/igra.py: IGRA2 parsing, heights, wind top and temperature top, lost winds and inside gaps,
station mapping, monthly summaries, the onset rule, the cache and the SondeHub comparison. No network."""
import json
import os
import sys
import tempfile
import urllib.error
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import igra as I  # noqa: E402

M = -9999


def head(year=2026, month=11, day=25, hour=12, rel="1141", n=0, sid="LHM00026629"):
    return f"#{sid} {year:4d} {month:02d} {day:02d} {hour:02d} {rel:>4} {n:4d} ncdc-gts {'':8} {548839:7d} {238358:8d}"


def lvl(p, z, temp, wdir=M, wspd=M, etime=M, t1=2, t2=0):
    """A data record at IGRA2's columns. p in Pa, z in m, temp in tenths C, wspd in tenths m/s."""
    return (f"{t1}{t2} {etime:5d} {p:6d}{'B' if p != M else ' '}{z:5d}{'B' if z != M else ' '}"
            f"{temp:5d}{'B' if temp != M else ' '}{M:5d} {M:5d} {wdir:5d} {wspd:5d}")


# Kaunas, 25 Nov 2026 12Z, upper part (IGRA2 y2d file, read 18 Dec 2026): winds stop at 90.6 hPa, temperature goes on
KAUNAS = """#LHM00026629 2026 11 25 12 1141   12 ncdc-gts           548839   238358
21     0 101130B-8888     4B-9999    50    26    30
10   350  85000  1440B  -89B-9999    68    18    67
10  1510  50000  5376B -308B-9999   271    97    77
10  2459  30000  8816B -526B-9999   142    59    62
10  3303  20000 11407B -549B-9999   244   341    64
10  3851  15000 13237B -566B-9999   278   300   110
20  4907   9061 16410B -590B-9999   282   315   174
20  5006   8622 16721B -583B-9999   290 -9999 -9999
10  5414   7000 18024B -608B-9999   272 -9999 -9999
10  6018   5000 20109B -618B-9999   276 -9999 -9999
10  6901   3000 23242B -662B-9999   252 -9999 -9999
20  7318   2319 24808B -637B-9999   274 -9999 -9999
"""


def profile(top_wind_p=None, gap=None, missing_z=False):
    """A synthetic sounding on standard levels to 10 hPa; winds stop above top_wind_p (Pa) or are missing over the
    pressures in gap; geopotential height left out at the variable levels when missing_z."""
    std = [(100000, 110, 150), (85000, 1450, 50), (70000, 3000, -60), (50000, 5600, -250), (30000, 9200, -500),
           (20000, 11800, -550), (10000, 16200, -600), (7000, 18500, -620), (5000, 20600, -600), (3000, 23900, -560),
           (2000, 26500, -530), (1000, 31000, -480)]
    out = []
    for i, (p, z, t) in enumerate(std):
        w = not ((top_wind_p and p < top_wind_p) or (gap and gap[1] <= p <= gap[0]))
        out.append(lvl(p, z, t, 270 if w else M, 150 if w else M, etime=i * 500, t1=1))
        if i + 1 < len(std):  # a significant level between, without height when missing_z
            q = (p + std[i + 1][0]) // 2
            out.append(lvl(q, M if missing_z else (z + std[i + 1][1]) // 2, t, 265 if w else M, 120 if w else M,
                           etime=i * 500 + 250))
    return [I.parse_level(x) for x in out]


def test_parse_kaunas():
    lines = KAUNAS.splitlines()
    h = I.parse_header(lines[0])
    assert (h["id"], h["year"], h["month"], h["day"], h["hour"], h["reltime"], h["numlev"], h["src"]) == \
        ("LHM00026629", 2026, 11, 25, 12, "1141", 12, "ncdc-gts")
    lv = I.parse_level(lines[7])
    assert (lv["t1"], lv["t2"], lv["etime"], lv["p"], lv["z"], lv["temp"], lv["wdir"], lv["wspd"]) == \
        (2, 0, 4907, 9061, 16410, -590, 315, 174)
    sound = list(I.iter_soundings(lines))
    assert len(sound) == 1 and len(sound[0][1]) == 12
    r = I.analyse(*sound[0])
    assert r["t"] == "2026-11-25T12" and r["wt"] == 16410 and r["tt"] == 24808 and r["lost"]
    assert r["wp"] == 90.6 and r["wtm"] == round(49 + 7 / 60, 1) and r["nw"] == [70, 50, 30]
    assert "gap" not in r


def test_full_winds_not_lost():
    r = I.analyse(I.parse_header(head()), profile())
    assert not r["lost"] and r["wt"] == r["tt"] == 31000 and "nw" not in r and "gap" not in r


def test_lost_and_gap():
    r = I.analyse(I.parse_header(head()), profile(top_wind_p=10000))      # winds stop at 100 hPa
    assert r["lost"] and r["wt"] == 17350 and r["tt"] == 31000 and r["nw"] == [70, 50, 30, 20, 10]
    r = I.analyse(I.parse_header(head()), profile(top_wind_p=2000))       # last level only: under 2 km short of top
    assert not r["lost"]
    r = I.analyse(I.parse_header(head()), profile(gap=(70000, 20000)))    # lost 700-200 hPa, back above
    assert not r["lost"] and r["gap"] == [2225, 16200] and r["nw"] == [700, 500, 400, 300, 250, 200, 150]
    r = I.analyse(I.parse_header(head()), profile(gap=(85000, 85000)))    # one standard level: 2.2 km, under 3
    assert "gap" not in r and not r["lost"]


def test_no_winds_at_all():
    r = I.analyse(I.parse_header(head()), profile(top_wind_p=200000))
    assert r["wt"] is None and r["lost"]


def test_heights_interpolated():
    lv = profile(missing_z=True)
    zs = I.heights(lv)
    assert all(z is not None for z in zs)
    # the level between 500 and 300 hPa sits between their heights
    k = [i for i, x in enumerate(lv) if x["p"] == 40000][0]
    assert 5600 < zs[k] < 9200
    # ISA alone when no level has a height
    z = I.heights([{"p": 22632, "z": M}])[0]
    assert abs(z - 11000) < 50
    assert abs(I.isa_alt(54.7489) - 20000) < 1


def test_low_and_stop():
    ground, low = I.parse_level(lvl(100000, 100, 100, 0, 10)), I.parse_level(lvl(70000, 3000, -50, 0, 10))
    assert I.analyse(I.parse_header(head()), [ground]) is None                     # a surface report
    r = I.analyse(I.parse_header(head()), [ground, low])                           # under 5 km: for the cut count only
    assert r["low"] and r["tt"] == 3000 and not r["lost"] and "wt" not in r
    no_p = dict(low, p=M)
    assert I.analyse(I.parse_header(head()), [ground, no_p]) is None
    to100 = [x for x in profile() if x["p"] >= 10000]
    assert I.analyse(I.parse_header(head()), to100)["stop"] and "stop" not in I.analyse(I.parse_header(head()), profile())


def sounding(t, tt=30000, **kw):
    return dict({"t": t, "wt": tt, "tt": tt, "lost": False}, **kw)


def test_affected():
    tops = {1: 30000}
    assert I.is_cut(sounding("2026-01-01T00", 15000), tops) and not I.is_cut(sounding("2026-01-01T00"), tops)
    assert not I.is_cut(sounding("2026-01-01T00", 16200, stop=True), tops)         # the 100 hPa reporting stop
    assert not I.is_cut(sounding("2026-01-01T00", 15000, lost=True), tops)         # counted as lost, once
    assert I.is_cut({"t": "2026-01-01T00", "tt": 2500, "lost": False, "low": True}, tops)
    assert I.is_cut(sounding("2026-02-01T00", 15000), tops) is None                # no baseline for the month
    rs = [sounding(f"{y}-01-{d:02d}T{h}") for y in (2018, 2019, 2020) for d in range(1, 26) for h in ("00", "12")]
    # 2024: cut short; 2025: the sonde changed and the winds go instead; 2026: under 5 km only
    for d in range(1, 21):
        rs += [sounding(f"2024-01-{d:02d}T00", 12000), sounding(f"2025-01-{d:02d}T00", wt=9000, lost=True),
               {"t": f"2026-01-{d:02d}T00", "tt": 2500, "lost": False, "low": True}]
    rs.sort(key=lambda r: r["t"])
    ms = I.monthly(rs)
    by = {m["month"]: m for m in ms}
    assert by["2024-01"]["cut"] == 20 and by["2024-01"]["lost"] == 0 and by["2025-01"]["lost"] == 20
    assert [by[f"{y}-01"]["share_affected"] for y in (2020, 2024, 2025, 2026)] == [0.0, 1.0, 1.0, 1.0]
    assert by["2026-01"]["n"] == 0 and by["2026-01"]["n_all"] == 20 and by["2026-01"]["share_lost"] is None
    b = I.baseline(ms)
    assert b["n"] == 150 and b["share_affected"] == 0.0
    assert I.onset(ms, b["share_lost"]) == "2025-01" and I.affected_onset(ms, b["share_affected"]) == "2024-01"
    assert I.filled_tops(tops) == tops                                             # one month is too few to fill from
    f = I.filled_tops({m: 30000 + m for m in range(4, 13)})
    assert len(f) == 12 and f[1] == 30008 and f[4] == 30004
    assert I.affected_onset(ms[:-2], 0.0) is None                                  # no later month to confirm it
    assert I.affected_onset(ms, 0.6) is None and I.affected_onset(ms, None) is None
    ms2, b2 = I.without_affected(ms, b)
    assert b2["share_affected"] is None and ms2[3]["share_affected"] is None and ms2[3]["cut"] is None
    assert b["share_affected"] == 0.0 and I.affected_onset(ms2, b2["share_affected"]) is None


def test_load_rows_old_version():
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, "stations"))
    with open(os.path.join(d, "stations", "X.json"), "w") as f:
        json.dump({"version": "igra-1", "soundings": []}, f)
    got, problem = I.load_rows(d, "X")
    assert got is None and "igra-1" in problem


STATIONS = """LHM00026629  54.8839   23.8358   76.1    KAUNAS (26629-0)               1947 2026  48088
RSM00026708  54.6964   20.7658   14.1    KALININGRAD (NIZOV'E)          2020 2026   4387
RSM00026702  54.7264   20.5583   19.0    KALININGRAD                    1939 2020  46911
ISM00040179  32.0000   34.8167   30.0    BET DAGAN                      1963 2010  49658
IRM00040754  35.6833   51.3500 1191.0    TEHRAN-MEHRABAD                1960 2026  50000
UKM00003808  50.2178   -5.3275   87.0    CAMBORNE                       1958 2026  60000
UKXUA003808  50.2178   -5.3275   87.0    CAMBORNE OLD                   1940 2027      1
"""


def test_stations_and_mapping():
    st = I.parse_station_list(STATIONS)
    assert len(st) == 7 and st[0]["id"] == "LHM00026629" and st[0]["last"] == 2026 and st[1]["name"].startswith("KALI")
    sites = [{"id": "26629"}, {"id": "03808"}, {"id": "40179"}, {"id": "41218"}, {"id": "-100"}]
    m, un = I.map_sites(sites, st)
    assert m["26629"]["id"] == "LHM00026629" and m["03808"]["id"] == "UKM00003808"   # WMO-based id, not UKX
    assert m["40179"]["last"] == 2010 and un == ["41218", "-100"]
    reg = I.region_stations(st)
    assert set(reg) == {"RSM00026708", "IRM00040754"} and reg["IRM00040754"][0] == "iran"
    assert set(I.region_stations(st, {"russia"})) == {"RSM00026708"}


def rows(month_shares):
    """Rows with the given lost share per month (20 soundings a month)."""
    out = []
    for m, share in month_shares.items():
        k = round(share * 20)
        for d in range(20):
            out.append({"t": f"{m}-{d + 1:02d}T12", "wt": 10000 if d < k else 30000, "tt": 30000 if d % 5 else 15000,
                        "lost": d < k})
    return out


def test_monthly_baseline_onset():
    shares = {f"{y}-{mo:02d}": 0.0 for y in (2018, 2019, 2020, 2021) for mo in (1, 6)}
    shares.update({"2023-01": 0.1, "2023-06": 0.5, "2024-01": 0.05, "2024-06": 0.1, "2025-01": 0.7, "2025-06": 0.8})
    rs = rows(shares)
    months = I.monthly(rs)
    assert months[0]["n"] == 20 and months[0]["share_lost"] == 0.0 and months[0]["median_wind_top_km"] == 30.0
    # every fifth sounding tops out at 15 km: under 0.7 of the 30 km baseline median, so short
    assert months[0]["short"] == 4 and months[0]["share_short"] == 0.2
    b = I.baseline(months)
    assert b["share_lost"] == 0.0 and b["share_short"] == 0.2 and b["n"] == 160
    # 2023-06 rises but only one of the next three counted months is above 0.2; 2025-01 holds (one month left)
    assert I.onset(months, b["share_lost"]) == "2025-01"
    assert I.onset(months, None) is None
    assert I.onset(months, b["share_short"], "share_short") is None
    # a calendar month with no baseline: short is not judged
    m2 = I.monthly(rows({"2018-01": 0.0, "2024-03": 0.5}))
    assert m2[1]["short"] is None and m2[1]["share_short"] is None


def zipped(text, d, name):
    p = os.path.join(d, name)
    with zipfile.ZipFile(p, "w") as z:
        z.writestr(name.replace(".zip", ""), text)
    return p


def sounding_text(year, month, day, hour, top_wind_p=None):
    lv = profile(top_wind_p=top_wind_p)
    raw = [lvl(x["p"], x["z"], x["temp"], x["wdir"], x["wspd"], x["etime"], x["t1"]) for x in lv]
    return "\n".join([head(year, month, day, hour, n=len(raw))] + raw) + "\n"


def test_station_rows_dedupe_and_since():
    d = tempfile.mkdtemp()
    por = zipped(sounding_text(2017, 5, 1, 0) + sounding_text(2026, 12, 1, 12), d, "por.txt.zip")
    y2d = zipped(sounding_text(2026, 12, 1, 12, top_wind_p=10000) + sounding_text(2026, 12, 2, 12), d, "y2d.txt.zip")
    rs = I.station_rows([por, y2d], 2018)
    assert [r["t"] for r in rs] == ["2026-12-01T12", "2026-12-02T12"]
    assert rs[0]["lost"] and not rs[1]["lost"]          # the current-year copy wins


def test_cached():
    d = tempfile.mkdtemp()
    calls = []

    def fetch(url):
        calls.append(url)
        if "missing" in url:
            raise urllib.error.HTTPError(url, 404, "nf", None, None)
        return b"abc"
    p = os.path.join(d, "a", "f.zip")
    assert I.cached("u/f", p, 1, fetch=fetch, pause=0) == p and open(p, "rb").read() == b"abc"
    assert I.cached("u/f", p, 1, fetch=fetch, pause=0) == p and len(calls) == 1          # fresh copy reused
    assert I.cached("u/f", p, 0, fetch=fetch, pause=0) == p and len(calls) == 2          # stale: fetched again
    assert I.cached("u/missing", os.path.join(d, "m.zip"), 1, fetch=fetch, pause=0) is None
    assert I.cached("u/g", os.path.join(d, "g.zip"), 1, offline=True, fetch=fetch, pause=0) is None
    assert len(calls) == 3
    paths = I.station_files("XXM00012345", d, 2026, 1, fetch=fetch, pause=0)
    assert [os.path.basename(x) for x in paths] == ["XXM00012345-data.txt.zip", "XXM00012345-data-beg2026.txt.zip"]
    assert calls[-1].endswith("/access/data-y2d/XXM00012345-data-beg2026.txt.zip")


def test_load_rows_and_main_rebuild():
    d = tempfile.mkdtemp()
    assert I.load_rows(d, "LHM00026629") == (None, "rebuild: no earlier station file")
    os.makedirs(os.path.join(d, "out", "stations"))
    with open(os.path.join(d, "out", "stations", "LHM00026629.json"), "w") as f:
        json.dump({"version": I.VERSION, "soundings": rows({"2018-01": 0.0, "2026-01": 0.9})}, f)
    with open(os.path.join(d, "igra2-station-list.txt"), "w") as f:
        f.write(STATIONS)
    with open(os.path.join(d, "sites.json"), "w") as f:
        json.dump({"sites": [{"id": "26629", "name": "Kaunas", "country": "LT"}, {"id": "40179", "name": "Bet Dagan"}]}, f)
    assert I.main(["--rebuild", "--offline", "--stations", "watch,RSM00026708", "--cache", d,
                   "--out", os.path.join(d, "out"), "--sites", os.path.join(d, "sites.json")]) == 0
    with open(os.path.join(d, "out", "summary.json")) as f:
        sm = json.load(f)
    assert [s["id"] for s in sm["stations"]] == ["LHM00026629"]          # Bet Dagan stopped in 2010: mapping only
    assert sm["problems"] == [{"station": "RSM00026708", "problem": "rebuild: no earlier station file"}]
    assert sm["site_mapping"][1]["igra_last"] == 2010 and sm["credit"] == I.CREDIT and sm["limits"] == I.LIMITS
    with open(os.path.join(d, "out", "stations", "LHM00026629.json")) as f:
        assert json.load(f)["limits"] == I.LIMITS                           # rewritten with the current header


def test_compare():
    d = tempfile.mkdtemp()
    flights = [{"site": "02963", "sounding": "2026-12-10 12Z", "class": "clean", "type": "RS41", "max_alt_m": 28516},
               {"site": "02963", "sounding": "2026-12-11 00Z", "class": "jammed", "type": "RS41",
                "fix_loss": [{"onset_alt_m": 20859}]},
               {"site": "99999", "sounding": "2026-12-10 12Z", "class": "clean"}]
    with open(os.path.join(d, "2026-12-10.sonde.json"), "w") as f:
        json.dump({"flights": flights[:1] + flights[2:]}, f)
    with open(os.path.join(d, "2026-12-11.sonde.json"), "w") as f:
        json.dump({"flights": flights[1:2]}, f)
    st = {"id": "FIM00002963", "name": "JOKIOINEN"}
    rs = {"FIM00002963": [{"t": "2026-12-10T12", "wt": 18541, "tt": 28397, "lost": True},
                          {"t": "2026-12-11T00", "wt": 8835, "tt": 21407, "lost": True},
                          {"t": "2026-12-11T06", "wt": 30000, "tt": 30000, "lost": False}]}

    def nofetch(url):
        raise urllib.error.HTTPError(url, 404, "nf", None, None)
    c = I.compare({"02963": st}, rs, "2026-12-10", "2026-12-11", d, fetch=nofetch)
    assert len(c["pairs"]) == 2 and c["table"] == {"lost": {"clean": 1, "jammed": 1}}
    assert c["pairs"][1]["sondehub"]["onset_alt_m"] == 20859
    assert c["igra_only"] == 1 and c["sondehub_only"] == 0
    assert I.synoptic("2026-12-10T23") == ("2026-12-11", 0) and I.synoptic("2026-12-10T13") == ("2026-12-10", 12)
    assert I.synoptic("2026-12-10T99") == (None, None)


def test_header_names_limits():
    h = I.header(x=1)
    assert h["credit"] == "NOAA NCEI, Integrated Global Radiosonde Archive (IGRA) v2" and h["x"] == 1
    assert any("radar" in s for s in h["limits"]) and any("position" in s for s in h["limits"])
    assert any("behind" in s for s in h["limits"])



def test_load_wind_finding():
    d = tempfile.mkdtemp()
    path = os.path.join(d, "w.json")
    with open(path, "w") as f:
        json.dump({"stations": [{"igra": "RSM00034009", "wind_finding": "radar", "wind_finding_from": "bufr",
                                 "bufr": {"days": ["2026-12-17"]}},
                                {"igra": "IRM00040848", "wind_finding": "unknown", "wind_finding_from": None,
                                 "bufr": None}]}, f)
    w = I.load_wind_finding(path)
    assert w["RSM00034009"] == {"system": "radar", "from": "bufr", "bufr_days": ["2026-12-17", "2026-12-17"]}
    assert w["IRM00040848"] == {"system": "unknown", "from": None, "bufr_days": None}
    assert I.load_wind_finding(os.path.join(d, "missing.json")) == {}


def test_public_summary_lost_only():
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, "out", "stations"))
    with open(os.path.join(d, "out", "stations", "LHM00026629.json"), "w") as f:
        json.dump({"version": I.VERSION, "soundings": rows({"2018-01": 0.0, "2026-01": 0.9, "2026-02": 0.9, "2026-03": 0.9})}, f)
    with open(os.path.join(d, "igra2-station-list.txt"), "w") as f:
        f.write(STATIONS)
    with open(os.path.join(d, "sites.json"), "w") as f:
        json.dump({"sites": [{"id": "26629", "name": "Kaunas", "country": "LT"}]}, f)
    with open(os.path.join(d, "wind.json"), "w") as f:
        json.dump({"stations": [{"igra": "LHM00026629", "wind_finding": "gnss", "wind_finding_from": "bufr",
                                 "bufr": {"days": ["2026-12-17", "2026-12-18"]}}]}, f)
    assert I.main(["--rebuild", "--offline", "--stations", "watch", "--cache", d, "--out", os.path.join(d, "out"),
                   "--sites", os.path.join(d, "sites.json"), "--windfinding", os.path.join(d, "wind.json")]) == 0
    with open(os.path.join(d, "out", I.PUBLIC_NAME)) as f:
        pub = json.load(f)
    data = json.dumps({k: v for k, v in pub.items() if k not in ("limits", "measure", "thresholds")})
    assert "short" not in data and "sondehub" not in data.lower()          # no short reports, no SondeHub data
    assert pub["credit"] == "NOAA NCEI, Integrated Global Radiosonde Archive (IGRA) v2"
    assert "public-domain" in pub["licence"] and "Noisefloor" in pub["licence"]
    assert any("radar" in x for x in pub["limits"]) and any("short soundings are not" in x for x in pub["limits"])
    st = pub["stations"][0]
    assert st["id"] == "LHM00026629" and st["lost_onset"] == "2026-01"
    assert st["wind_finding"] == {"system": "gnss", "from": "bufr", "bufr_days": ["2026-12-17", "2026-12-18"]}
    assert "DWD" in pub["licence"]
    assert set(st["baseline"]) == {"years", "n", "share_lost", "share_gap", "share_affected"}
    assert list(st["months"][0]) == list(I.PUBLIC_MONTH)
    assert st["months"][-1]["share_lost"] == 0.9 and pub["thresholds"]["stop_hpa"] == 100
    assert pub["thresholds"]["loss_min_m"] == I.LOSS_MIN_M and pub["site_mapping"][0]["igra"] == "LHM00026629"


def test_upload_creates_release_once():
    calls = []

    class R:
        def __init__(self, code):
            self.returncode, self.stderr = code, ""

    def run(cmd, **kw):
        calls.append(cmd[1:3])
        return R(1 if cmd[1:3] == ["release", "view"] and len(calls) == 1 else 0)
    I.upload("x.json", run=run)                              # release missing: view, create, upload
    I.upload("x.json", run=run)                              # release there: view, upload
    assert calls == [["release", "view"], ["release", "create"], ["release", "upload"],
                     ["release", "view"], ["release", "upload"]]


def test_update_rows():
    d = tempfile.mkdtemp()
    out, cache = os.path.join(d, "out"), os.path.join(d, "cache")
    os.makedirs(os.path.join(out, "stations"))
    old = [{"t": "2025-11-01T12", "wt": 9000, "tt": 30000, "lost": True},
           {"t": "2026-01-01T12", "wt": 30000, "tt": 30000, "lost": False}]
    with open(os.path.join(out, "stations", "LHM00026629.json"), "w") as f:
        json.dump({"version": I.VERSION, "soundings": old}, f)
    src = zipped(sounding_text(2026, 12, 1, 12, top_wind_p=10000) + sounding_text(2026, 12, 2, 12), d, "y.txt.zip")
    calls = []

    def fetch(url):
        calls.append(url)
        if "data-y2d" in url and "LHM00026629" in url:
            return open(src, "rb").read()
        raise urllib.error.HTTPError(url, 404, "nf", None, None)
    rs, problem = I.update_rows("LHM00026629", out, cache, 2026, 20, fetch=fetch, pause=0)
    assert problem is None and [r["t"] for r in rs] == ["2025-11-01T12", "2026-12-01T12", "2026-12-02T12"]
    assert len(calls) == 1 and "/access/data-y2d/" in calls[0]          # no period-of-record file
    # no current-year file: the earlier rows stay as they were
    with open(os.path.join(out, "stations", "XXM00099999.json"), "w") as f:
        json.dump({"version": I.VERSION, "soundings": old}, f)
    assert I.update_rows("XXM00099999", out, cache, 2026, 20, fetch=fetch, pause=0) == (old, None)
    # no earlier station file: fetched whole, period of record first
    calls.clear()
    assert I.update_rows("YYM00011111", out, cache, 2026, 20, fetch=fetch, pause=0) == (None, "no files")
    assert "/access/data-por/" in calls[0]


def test_made_today():
    assert I.made_today(lambda u: b'{"made": "2026-12-18T03:41:00Z"}', "2026-12-18")
    assert not I.made_today(lambda u: b'{"made": "2026-12-17T03:41:00Z"}', "2026-12-18")

    def nofetch(url):
        raise urllib.error.HTTPError(url, 404, "nf", None, None)
    assert not I.made_today(nofetch, "2026-12-18")

if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
