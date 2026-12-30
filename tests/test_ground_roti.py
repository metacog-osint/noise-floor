"""Offline tests for tools/ground_roti.py (ROTI, a measured TEC fluctuation index at fixed stations), the day job
tools/ground_roti_job.py and the check tools/ground_roti_check.py. Synthetic data only: no network, no hatanaka, no
data/ files. Run as a plain script: python tests/test_ground_roti.py"""
import gzip
import math
import os
import sys
import json
import tempfile
from datetime import datetime, timezone
from types import SimpleNamespace

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import cosmic2_job as J  # noqa: E402
import ground_roti as R  # noqa: E402
import contracts  # noqa: E402
import ground_roti_check as K  # noqa: E402
import ground_roti_job as GJ  # noqa: E402

DAY = "2026-11-13"
F1, F2 = R.SIGNALS["G"][0], R.SIGNALS["G"][2]


def synth_sat(tec, rho=None, f1=F1, f2=F2, a1="1C", a2="2L"):
    """Carrier phases (cycles) and codes (m) for a slant TEC series (TECU) and a range; MW is then exactly 0."""
    k = np.arange(R.NEP, dtype=float)
    rho = 2.2e7 + 300.0 * k if rho is None else rho
    i1, i2 = 40.308e16 * tec / f1 ** 2, 40.308e16 * tec / f2 ** 2
    return {"L" + a1: (rho - i1) / (R.C / f1), "L" + a2: (rho - i2) / (R.C / f2),
            "C" + a1: rho + i1, "C" + a2: rho + i2}


def test_label_and_scale():
    assert R.LABEL == "ROTI, a measured TEC fluctuation index at fixed stations"
    assert abs(R.stec_scale(F1, F2) - 0.10507) < 2e-4                      # metres of L1-L2 per TECU
    fe1, fe5 = R.SIGNALS["E"][0], R.SIGNALS["E"][2]
    assert abs(R.stec_scale(fe1, fe5) - 0.12883) < 2e-4


def test_parse_obs_float64_lli_and_grid():
    def field(v, lli=" "):
        return f"{v:14.3f}{lli} " if v is not None else " " * 16
    hdr = [
        "     4.02           OBSERVATION DATA    M                   RINEX VERSION / TYPE",
        "TEST00XXX                                                   MARKER NAME",
        "  6378137.0000        0.0000        0.0000                  APPROX POSITION XYZ",
        "G    4 C1C L1C C2L L2L                                      SYS / # / OBS TYPES",
        "E    4 C1X L1X C5X L5X                                      SYS / # / OBS TYPES",
        "                                                            END OF HEADER"]
    body = [
        "> 2026 11 13 00 00  0.0000000  0  2",
        "G05" + field(22000000.123) + field(115612345.678) + field(22000003.5) + field(90087654.321, "1"),
        "E11" + field(23000000.0) + field(120000000.5) + field(None) + field(89000000.25),
        "> 2026 11 13 00 00 15.0000000  0  1",                                 # off the 30 s grid: ignored
        "G05" + field(1.0) + field(2.0) + field(3.0) + field(4.0),
        "> 2026 11 13 00 00 30.0000000  4  1",                                 # event record: skipped
        "COMMENT LINE",
        "> 2026 11 13 00 01  0.0000000  0  1",
        "G05" + field(22000300.0) + field(115613922.0) + field(22000303.0) + field(90088883.0)]
    h, vals, lli, present = R.parse_obs("\n".join(hdr + body), DAY)
    assert h["version"] == "4.02" and h["marker"] == "TEST00XXX"
    assert present[0] and present[2] and present.sum() == 2
    assert vals["G05"]["L1C"].dtype == np.float64
    assert vals["G05"]["L1C"][0] == 115612345.678                         # float64 keeps the millicycles
    assert lli["G05"]["L2L"][0] == 1 and "L1C" not in lli["G05"]
    assert np.isnan(vals["E11"].get("C5X", np.full(R.NEP, np.nan))[0]) and vals["E11"]["L5X"][0] == 89000000.25
    assert vals["G05"]["C1C"][2] == 22000300.0 and np.isnan(vals["G05"]["C1C"][1])


def test_rinex_text_plain_gzip():
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "BRDC00IGS_R_20263170000_01D_MN.rnx.gz")
        with gzip.open(p, "wb") as f:
            f.write(b"hello")
        assert R.rinex_text(p) == ("hello", None)


def test_rot_slips_lli_gaps_and_mask():
    k = np.arange(R.NEP, dtype=float)
    tec = 20.0 + 0.01 * k                                                  # 0.01 TECU per 30 s = 0.02 TECU/min
    obs = synth_sat(tec)
    el = np.full(R.NEP, 60.0)
    rot, brk, sig = R.rot_series(obs, {}, "G", el)
    assert sig == "G:L1C+L2L"
    assert np.isnan(rot[0]) and np.allclose(rot[1:], 0.02, atol=1e-6)
    assert not brk.any()
    # an L1 slip of 5 cycles at epoch 100: MW jumps 5 wide-lane cycles -> no ROT there, ROT fine after it
    obs2 = {c: v.copy() for c, v in obs.items()}
    obs2["L1C"][100:] += 5
    rot2, brk2, _ = R.rot_series(obs2, {}, "G", el)
    assert np.isnan(rot2[100]) and brk2[100] and brk2.sum() == 1
    assert np.allclose(rot2[101:], 0.02, atol=1e-6)
    # a slip on both carriers by the same number of cycles is invisible to MW (documented limit): ROT spikes
    obs3 = {c: v.copy() for c, v in obs.items()}
    obs3["L1C"][200:] += 1
    obs3["L2L"][200:] += 1
    rot3, brk3, _ = R.rot_series(obs3, {}, "G", el)
    assert not brk3.any() and abs(rot3[200] - 0.02 - (R.C / F1 - R.C / F2) / R.stec_scale(F1, F2) / 0.5) < 1e-6
    # loss-of-lock indicator bit 0 at epoch 300; bit 1 alone (half-cycle) is not a break
    lli = {"L2L": np.zeros(R.NEP, np.int8)}
    lli["L2L"][300] = 1
    lli["L2L"][301] = 2
    rot4, brk4, _ = R.rot_series(obs, lli, "G", el)
    assert np.isnan(rot4[300]) and brk4[300] and np.isfinite(rot4[301])
    # gap at epoch 400: no ROT at 400 or 401 (no consecutive pair), and not counted as a break
    obs5 = {c: v.copy() for c, v in obs.items()}
    obs5["C2L"][400] = np.nan
    rot5, brk5, _ = R.rot_series(obs5, {}, "G", el)
    assert np.isnan(rot5[400]) and np.isnan(rot5[401]) and np.isfinite(rot5[402]) and not brk5.any()
    # below the mask
    el2 = el.copy()
    el2[500:510] = 29.9
    rot6, _, _ = R.rot_series(obs, {}, "G", el2)
    assert np.isnan(rot6[500:510]).all() and np.isfinite(rot6[510])
    # the band-2 signal with more epochs wins; ties go to the preference order
    obs7 = dict(obs)
    obs7.update({"L2W": obs["L2L"].copy(), "C2W": obs["C2L"].copy()})
    assert R.pick(obs7, R.SIGNALS["G"][3]) == "2L"
    obs7["L2L"] = obs7["L2L"].copy()
    obs7["L2L"][:10] = np.nan
    assert R.pick(obs7, R.SIGNALS["G"][3]) == "2W"


def test_roti_windows():
    rot = np.full(R.NEP, np.nan)
    rot[10:20] = np.tile([1.0, -1.0], 5)                                   # window 1: std 1
    rot[20:28] = 3.0                                                        # window 2: 8 values, std 0
    rot[30:37] = np.arange(7.0)                                             # window 3: 7 values, not enough
    out, cnt = R.roti_windows(rot)
    assert out.shape == (288,) and abs(out[1] - 1.0) < 1e-12 and out[2] == 0.0
    assert np.isnan(out[3]) and cnt[3] == 7 and np.isnan(out[0])


def test_pierce():
    la, lo = R.pierce(10.0, 20.0, 0.0, 90.0)
    assert abs(la - 10.0) < 1e-9 and abs(lo - 20.0) < 1e-9
    la, lo = R.pierce(0.0, 0.0, 0.0, 30.0)                                  # due north at 30 deg
    psi = 60.0 - math.degrees(math.asin(6371.0 / 6721.0 * math.cos(math.radians(30))))
    assert abs(la - psi) < 1e-9 and abs(lo) < 1e-9 and 4.7 < la < 4.9      # about 535 km north
    la, lo = R.pierce(0.0, 179.9, 90.0, 30.0)                               # due east across the date line
    assert lo < -170


def test_station_day_and_hour_rows():
    rng = np.random.default_rng(1)
    k = np.arange(R.NEP, dtype=float)
    vals, sky = {}, {}
    for i, sat in enumerate(["G01", "G02", "E03"]):
        tec = 15.0 + np.cumsum(rng.normal(0, 0.02 if i else 0.2, R.NEP))   # G01 fluctuates ten times more
        if sat[0] == "E":
            vals[sat] = synth_sat(tec, f1=R.SIGNALS["E"][0], f2=R.SIGNALS["E"][2], a1="1C", a2="5Q")
        else:
            vals[sat] = synth_sat(tec)
        sky[sat] = (np.full(R.NEP, 45.0), np.where(k < 1440, 50.0, 10.0))  # up for the first 12 hours
    rows, nbrk, used = R.station_day(vals, {}, sky, 5.0, -1.0)
    assert used == {"G01": "G:L1C+L2L", "G02": "G:L1C+L2L", "E03": "E:L1C+L5Q"}
    assert len(rows) == 3 * 144 - 0 and not nbrk.any()                      # window 0 has 9 ROT values: enough
    hours = R.hour_rows("TEST00XXX", rows, nbrk, 5.0, -1.0)
    assert set(hours) == set(range(12))
    r = hours[3]
    assert R.COLUMNS == ["station", "lat", "lon", "n", "sats", "p95", "max", "max_lat", "max_lon", "lst", "breaks"]
    assert r[0] == "TEST00XXX" and r[3] == 36 and r[4] == 3 and r[5] is not None
    g01 = [v for w, s, v, _, _ in rows if s == "G01" and w // 12 == 3]
    assert r[6] == round(max(g01), 3) and abs(r[9] - ((3.5 - 1 / 15) % 24)) < 0.01
    assert abs(r[7] - R.pierce(5.0, -1.0, 45.0, 50.0)[0]) < 0.01
    few = R.hour_rows("TEST00XXX", rows[:10], nbrk, 5.0, -1.0)
    assert few[0][3] == 10 and few[0][5] is None                            # p95 needs 20 values


def test_build_day_file():
    rows = [(w, "G01", 0.05 + 0.001 * w, 5.0, 0.0) for w in range(288)]
    hrs = R.hour_rows("ACRG00GHA", rows, np.zeros(R.NEP, int), 5.6, -0.2)
    info = {"id": "ACRG00GHA", "place": "Ghana", "lat": 5.6, "lon": -0.2, "file": "ACRG.crx.gz", "windows": 288,
            "satellites": 1, "partner": "lag0p", "note": "compact RINEX 3.1 read as 3.0"}
    doc = R.build(DAY, {"ACRG00GHA": (hrs, info)}, ["CPVG00CPV"], {"NKLG00GAB": "SourceError: bad"},
                  "BRDC00IGS_R_20263170000_01D_MN.rnx.gz", now=datetime(2026, 11, 14, 9, 30, tzinfo=timezone.utc),
                  posted={"ACRG.crx.gz": "2026-11-14 00:05"})
    assert doc["feed"] == "ground-roti" and doc["version"] == R.VERSION and doc["as_of"] == "2026-11-14T09:30:00Z"
    assert doc["measure"] == R.LABEL and "not an S4 value" in doc["not_s4"] and doc["units"] == "TECU/min"
    assert doc["sources"] == ["cors-igs"] and doc["licence"].startswith("CC BY 4.0")
    assert doc["missing"] == ["CPVG00CPV"] and doc["failed"] == {"NKLG00GAB": "SourceError: bad"}
    assert len(doc["hours"]) == 24 and doc["hours"][5]["stations"][0][0] == "ACRG00GHA"
    assert doc["counts"] == {"stations": 1, "station_hours": 24, "with_p95": 0, "values": 288}
    assert doc["stations"][0]["posted"] == "2026-11-14 00:05 UTC"
    contracts.check("ground-roti", doc)
    assert any("not posted" in p and "CPVG00CPV" in p for p in doc["problems"])
    assert any(p.startswith("NKLG00GAB") for p in doc["problems"]) and any("3.1" in p for p in doc["problems"])
    # a day made from a navigation file that is not complete says so first
    assert not any("navigation" in p for p in doc["problems"])
    short = R.build(DAY, {"ACRG00GHA": (hrs, info)}, [], {}, "BRDC00IGS_R_20263170000_01D_MN.rnx.gz",
                    nav_lacks="GPS orbits in 0 of 24 hours, Galileo in 11 of 24")
    assert short["problems"][0].startswith("no complete broadcast navigation file was posted: BRDC00IGS_R_20263170000"
                                           "_01D_MN.rnx.gz has GPS orbits in 0 of 24 hours, Galileo in 11 of 24 (")
    contracts.check("ground-roti", short)


def test_station_table():
    assert len(R.STATIONS) == 33 and all(len(s) == 9 for s in R.STATIONS)
    assert len(R.VALIDATED) == 17 and "NTUS00SGP" not in R.VALIDATED and "HUMG00VNM" in R.VALIDATED
    assert set(R.REGION_OF) == set(R.STATIONS) and sum(len(v) for v in R.REGIONS.values()) == len(R.STATIONS)
    for s in ("CPVG00CPV", "ACRG00GHA", "NKLG00GAB", "ASCG00SHN", "DJIG00DJI", "SEY200SYC", "VOIM00MDG", "DGAR00GBR"):
        assert s in R.STATIONS
    assert len(K.PARTNERS) == 10 and K.PARTNERS["mal0p"] == "MAL200KEN"
    import cosmic2_s4_check as G
    for code, sta in K.PARTNERS.items():                                   # every pair within 500 km
        assert R.km(*G.STATIONS[code][1:3], *R.STATIONS[sta][1:3]) < 500
    assert sorted(K.far_pairs()) == [("DJIG00DJI", "mal0p"), ("DJIG00DJI", "nai0p"), ("NKLG00GAB", "lag0p")]


def test_kept_and_cddis_fallback():
    doc = R.build(DAY, {"ACRG00GHA": ({3: ["ACRG00GHA", 5.6, -0.2, 30, 8, 0.1, 0.2, 5.0, 0.0, 3.5, 0]},
                                       {"id": "ACRG00GHA", "file": "f"})}, ["CPVG00CPV"], {}, "nav")
    k = R.kept(doc)
    assert list(k) == ["ACRG00GHA"] and k["ACRG00GHA"][0][3][3] == 30 and R.kept(None) == {}
    real = (R.bkg_listing, R.SC.cddis_headers, R.SC.cddis_obs_url)
    R.bkg_listing = lambda day, kind="obs": ({"ACRG00GHA_R_20263170000_01D_30S_MO.crx.gz": ""} if kind == "obs" else
                                             {"BRDC00IGS_R_20263170000_01D_MN.rnx.gz": ""})
    try:
        R.SC.cddis_headers = lambda: None
        have, nav, _ = R.available(DAY, ["ACRG00GHA", "MOIU00KEN"])
        assert list(have) == ["ACRG00GHA"] and nav                      # no token: BKG only
        R.SC.cddis_headers = lambda: {"Authorization": "x"}
        R.SC.cddis_obs_url = lambda s, d: f"{R.SC.CDDIS}/2026/317/26d/{s}_R_x.crx.gz" if s == "MOIU00KEN" else None
        have, _, _ = R.available(DAY, ["ACRG00GHA", "MOIU00KEN", "CPVG00CPV"])
        assert have["MOIU00KEN"].startswith(R.SC.CDDIS) and "CPVG00CPV" not in have
    finally:
        R.bkg_listing, R.SC.cddis_headers, R.SC.cddis_obs_url = real


def test_space_page_coverage():
    import swx_now
    doc = R.build(DAY, {"ACRG00GHA": ({}, {"id": "ACRG00GHA", "file": "f"}),
                        "NTUS00SGP": ({}, {"id": "NTUS00SGP", "file": "f"})}, ["MOIU00KEN"], {}, "nav")
    path = os.path.join(tempfile.gettempdir(), f"{DAY}.ground-roti.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f)
    c = swx_now.roti_coverage(path)
    assert c["stations"] == 2 and c["missing"] == ["Eldoret, Kenya"]
    assert c["regions"] == [{"region": "West Africa and the Atlantic", "places": ["Ghana"]},
                            {"region": "Southeast Asia and Taiwan", "places": ["Singapore"]}]
    assert swx_now.roti_coverage(path + ".nope") is None


def bkg_html(names):
    return "".join(f'<tr><td><a href="{n}">{n}</a></td><td align="right">2026-11-14 09:05  </td></tr>' for n in names)


def listing(html, kind="obs"):
    """R.bkg_listing of a page, with no network."""
    import urllib.request

    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return html.encode()
    real = urllib.request.urlopen
    urllib.request.urlopen = lambda *a, **k: Resp()
    try:
        return R.bkg_listing(DAY, kind)
    finally:
        urllib.request.urlopen = real


def test_listing_parse():
    lst = listing(bkg_html(["ACRG00GHA_R_20263170000_01D_30S_MO.crx.gz", "BRDC00IGS_R_20263170000_01D_MN.rnx.gz"]))
    assert lst["ACRG00GHA_R_20263170000_01D_30S_MO.crx.gz"] == "2026-11-14 09:05"
    assert R.obs_file(lst, "ACRG00GHA", DAY) == "ACRG00GHA_R_20263170000_01D_30S_MO.crx.gz"
    assert R.obs_file(lst, "CPVG00CPV", DAY) is None
    assert lst.sizes == {}                                                  # a page whose rows give no size
    assert R.nav_file(lst, DAY) == "BRDC00IGS_R_20263170000_01D_MN.rnx.gz"


def nav_name(pre):
    d = R.SC.pday(DAY)
    return f"{pre}_{d.year}{d.timetuple().tm_yday:03d}0000_01D_MN.rnx.gz"


IGS, WRD_S, WRD_R, DLR = (nav_name(p) for p in R.NAV_FILES)


def test_listing_sizes():
    # rows as BKG's directory page writes them, with its header and parent-directory rows
    row = ('<tr><td valign="top"><img src="/icons/compressed.gif" alt="[   ]"></td><td><a href="{0}">{0}</a>       '
           '</td><td align="right">2026-11-14 01:24  </td><td align="right">{1}</td><td>RINEX nav. mixed</td></tr>')
    html = "\n".join(
        ['<tr><th valign="top"><img src="/icons/blank.gif" alt="[ICO]"></th><th><a href="?C=N;O=D">Name</a></th>'
         '<th><a href="?C=M;O=A">Last modified</a></th><th><a href="?C=S;O=A">Size</a></th></tr>',
         '<tr><td valign="top"><img src="/icons/back.gif" alt="[PARENTDIR]"></td><td><a href="/root_ftp/IGS/BRDC/'
         '2026/">Parent Directory</a>       </td><td>&nbsp;</td><td align="right">  - </td><td>&nbsp;</td></tr>']
        + [row.format(f, s) for f, s in ((IGS, "108K"), (WRD_S, "1.2M"), (WRD_R, "7.7K"), (DLR, "512"))])
    lst = listing(html, "nav")
    assert list(lst) == [IGS, WRD_S, WRD_R, DLR] and lst[IGS] == "2026-11-14 01:24"
    assert lst.sizes == {IGS: 108 * 1024, WRD_S: int(1.2 * 1024 ** 2), WRD_R: int(7.7 * 1024), DLR: 512}


def test_nav_candidates_by_listed_size():
    lst = R.Listing({f: "" for f in (DLR, WRD_R, WRD_S, IGS)})
    # no sizes: the order of preference, as before
    assert R.nav_candidates(lst, DAY) == [(IGS, ""), (WRD_S, ""), (WRD_R, ""), (DLR, "")]
    assert R.nav_candidates({IGS: "", WRD_S: ""}, DAY) == [(IGS, ""), (WRD_S, "")]      # a plain dict has none either
    # every file of the usual size: the same
    lst.sizes = {IGS: 1363148, WRD_S: 1363148, WRD_R: 1258291, DLR: 1363148}
    assert [f for f, _ in R.nav_candidates(lst, DAY)] == [IGS, WRD_S, WRD_R, DLR] and R.nav_file(lst, DAY) == IGS
    # 28 Dec 2026: the first choice listed at 108K beside files of 1.2M and 1.3M goes last, and its note says why
    lst.sizes[IGS] = 108 * 1024
    assert R.nav_candidates(lst, DAY) == [
        (WRD_S, ""), (WRD_R, ""), (DLR, ""), (IGS, "listed at 108 KB against 1,331 KB for the largest candidate")]
    assert R.nav_file(lst, DAY) == WRD_S
    # a size the page does not give is no evidence against a file
    del lst.sizes[IGS]
    assert R.nav_file(lst, DAY) == IGS
    # one candidate, however small, is the only choice; no candidate is None
    one = R.Listing({WRD_R: "", "BRD400DLR_S_20263170000_01D_MN.rnx.gz": ""})
    one.sizes = {WRD_R: 7884, "BRD400DLR_S_20263170000_01D_MN.rnx.gz": 1800000}
    assert R.nav_candidates(one, DAY) == [(WRD_R, "")] and R.nav_file(one, DAY) == WRD_R
    assert R.nav_candidates({}, DAY) == [] and R.nav_file({"BRD400DLR_S_20263170000_01D_MN.rnx.gz": ""}, DAY) is None


GPS = [f"G{k:02d}" for k in range(1, R.NAV_MIN_SATS + 1)]
GAL = [f"E{k:02d}" for k in range(1, R.NAV_MIN_SATS + 1)]


def nav_gz(folder, name, sats, hours):
    """A gzipped RINEX 3 navigation file: one healthy record per satellite every 2 h from 00:00 to `hours` h of DAY,
    which gives each satellite a usable orbit through hour `hours` + 2."""
    t0 = R.SC.gps_seconds(DAY)

    def row(*v):
        return "    " + "".join(f"{x:19.12E}" for x in v)
    lines = [" " * 60 + "END OF HEADER"]
    for sat in sats:
        for toe in range(0, hours * 3600 + 1, 7200):
            lines += [f"{sat} 2026 11 13 00 00 00" + "".join(f"{x:19.12E}" for x in (0.0, 0.0, 0.0)),
                      row(1.0, 0.0, 4.5e-9, 0.5),                          # IODE, crs, delta n, M0
                      row(0.0, 0.01, 0.0, 5153.6),                         # cuc, e, cus, sqrt(a)
                      row(t0 % 604800 + toe, 0.0, 1.0, 0.0),               # toe, cic, OMEGA0, cis
                      row(0.96, 0.0, 0.5, -8.0e-9),                        # i0, crc, omega, OMEGA dot
                      row(0.0, 0.0, t0 // 604800, 0.0),                    # idot, codes, week, flag
                      row(2.0, 0.0, 0.0, 1.0),                             # accuracy, health, TGD, IODC
                      row(t0 % 604800 + toe, 4.0)]                         # transmission time, fit interval
    path = os.path.join(folder, name)
    with gzip.open(path, "wb") as f:
        f.write("\n".join(lines).encode())
    return path


def read_nav(folder, lst):
    """R.read_nav on the files in `folder`, with no network: (its result, the log lines, the files it fetched)."""
    logs, fetched = [], []

    def fake_fetch(url, dest_dir, cddis_url, log=print):
        fetched.append(url.rsplit("/", 1)[1])
        if not os.path.exists(os.path.join(folder, fetched[-1])):
            raise TimeoutError("timed out")
        return os.path.join(folder, fetched[-1]), "BKG"
    real = R.fetch
    R.fetch = fake_fetch
    try:
        return R.read_nav(DAY, R.nav_candidates(lst, DAY), folder, logs.append), logs, fetched
    finally:
        R.fetch = real


def test_nav_hours():
    with tempfile.TemporaryDirectory() as d:
        def hours(sats, to):
            with gzip.open(nav_gz(d, IGS, sats, to), "rb") as f:
                return R.nav_hours(R.SC.parse_nav(f.read().decode("latin-1")), DAY)
        assert hours(GPS + GAL, 24) == {"G": 24, "E": 24}
        assert hours(GPS + GAL, 8) == {"G": 10, "E": 10}                    # records to 08:00 serve to 10:00
        assert hours(GPS[1:] + GAL, 24) == {"G": 0, "E": 24}                # one satellite under NAV_MIN_SATS
        assert hours(GAL[:12], 8) == {"G": 0, "E": 0} and R.nav_hours({}, DAY) == {"G": 0, "E": 0}


def test_read_nav_takes_the_first_complete_file():
    full = "GPS orbits in 24 of 24 hours, Galileo in 24 of 24"
    with tempfile.TemporaryDirectory() as d:
        nav_gz(d, IGS, GPS + GAL, 24)
        nav_gz(d, WRD_S, GPS + GAL, 24)
        # the first choice is complete: it is used, as before, and no other file is fetched
        (name, eph, src, lacks), logs, fetched = read_nav(d, {IGS: "", WRD_S: ""})
        assert (name, src, lacks) == (IGS, "BKG", "") and fetched == [IGS] and sorted(eph) == sorted(GPS + GAL)
        assert logs == [f"{DAY}: broadcast navigation file {IGS} used: {full}"]
        # the first choice holds the start of the day only (28 and 29 Dec 2026), and the page gives no sizes: it is
        # read, found short and passed over for the complete second choice
        nav_gz(d, IGS, GAL[:12], 8)
        (name, _, _, lacks), logs, fetched = read_nav(d, {IGS: "", WRD_S: ""})
        assert (name, lacks) == (WRD_S, "") and fetched == [IGS, WRD_S]
        assert logs == [f"{DAY}: broadcast navigation file {WRD_S} used: {full}; passed over: {IGS} (GPS orbits in 0 "
                        "of 24 hours, Galileo in 0 of 24)"]
        # with the listed sizes the short file is tried last, so it is not fetched at all, and the log still names it
        lst = R.Listing({IGS: "", WRD_S: ""})
        lst.sizes = {IGS: 108 * 1024, WRD_S: 1258291}
        (name, _, _, lacks), logs, fetched = read_nav(d, lst)
        assert (name, lacks) == (WRD_S, "") and fetched == [WRD_S]
        assert logs == [f"{DAY}: broadcast navigation file {WRD_S} used: {full}; passed over: {IGS} (listed at 108 KB "
                        "against 1,229 KB for the largest candidate)"]
        # a file cut off inside its gzip stream, and one that can't be fetched, are passed over too
        with open(os.path.join(d, WRD_S), "rb") as f:
            raw = f.read()
        with open(os.path.join(d, IGS), "wb") as f:
            f.write(raw[:len(raw) // 2])
        (name, _, _, _), logs, _ = read_nav(d, {IGS: "", WRD_S: ""})
        assert name == WRD_S and f"passed over: {IGS} (EOFError: " in logs[0]
        os.remove(os.path.join(d, IGS))
        (name, _, _, _), logs, _ = read_nav(d, {IGS: "", WRD_S: ""})
        assert name == WRD_S and logs[0].endswith(f"passed over: {IGS} (TimeoutError: timed out)")


def test_read_nav_without_a_complete_file():
    with tempfile.TemporaryDirectory() as d:
        # the only candidate is short: it is used, and the log and the last value say what it lacks
        nav_gz(d, IGS, GPS + GAL, 8)
        (name, eph, _, lacks), logs, fetched = read_nav(d, {IGS: ""})
        assert name == IGS and fetched == [IGS] and len(eph) == 2 * R.NAV_MIN_SATS
        assert lacks == "GPS orbits in 10 of 24 hours, Galileo in 10 of 24"
        assert logs == [f"{DAY}: WARNING no complete broadcast navigation file; {IGS} used: {lacks}"]
        # two short files: the one with orbits in more hours is used, the first choice on a tie
        nav_gz(d, WRD_S, GPS + GAL, 14)
        (name, _, _, lacks), logs, _ = read_nav(d, {IGS: "", WRD_S: ""})
        assert name == WRD_S and lacks == "GPS orbits in 16 of 24 hours, Galileo in 16 of 24"
        assert logs == [f"{DAY}: WARNING no complete broadcast navigation file; {WRD_S} used: {lacks}; passed over: "
                        f"{IGS} (GPS orbits in 10 of 24 hours, Galileo in 10 of 24)"]
        nav_gz(d, WRD_S, GPS + GAL, 8)
        assert read_nav(d, {IGS: "", WRD_S: ""})[0][0] == IGS
        # one short file and one that can't be fetched, which may be the complete one: the day is not made, so the
        # next start tries again
        os.remove(os.path.join(d, WRD_S))
        try:
            read_nav(d, {IGS: "", WRD_S: ""})
            raise AssertionError("expected a file that can't be fetched to stop the day")
        except R.SourceError as e:
            assert str(e) == (f"no complete broadcast navigation file could be read for {DAY}; passed over: {IGS} "
                              f"(GPS orbits in 10 of 24 hours, Galileo in 10 of 24); {WRD_S} (TimeoutError: timed out)")
        # no file can be read: the same
        os.remove(os.path.join(d, IGS))
        try:
            read_nav(d, {IGS: "", WRD_S: ""})
            raise AssertionError("expected no navigation file to stop the day")
        except R.SourceError as e:
            assert f"no complete broadcast navigation file could be read for {DAY}; passed over: {IGS} (" in str(e)


def test_read_nav_when_cddis_answers_for_another_file():
    """NASA CDDIS holds BRDC00IGS_R only: when it answers for a file BKG did not deliver, the file read is named."""
    full = "GPS orbits in 24 of 24 hours, Galileo in 24 of 24"
    logs = []

    def cddis_for(folder, down):
        def fake_fetch(url, dest_dir, cddis_url, log=print):
            name = url.rsplit("/", 1)[1]
            if name in down:                                               # BKG fails; CDDIS serves its BRDC00IGS_R
                return os.path.join(folder, "cddis", IGS), "CDDIS"
            return os.path.join(folder, name), "BKG"
        return fake_fetch
    real = R.fetch
    with tempfile.TemporaryDirectory() as d:
        os.mkdir(os.path.join(d, "cddis"))
        nav_gz(d, WRD_R, GPS + GAL, 24)
        try:
            # its copy is complete: used under its own name, and the file BKG did not deliver is named
            nav_gz(os.path.join(d, "cddis"), IGS, GPS + GAL, 24)
            R.fetch = cddis_for(d, {WRD_S})
            name, _, src, lacks = R.read_nav(DAY, [(WRD_S, ""), (WRD_R, "")], d, logs.append)
            assert (name, src, lacks) == (IGS, "CDDIS", "")
            assert logs[-1] == (f"{DAY}: broadcast navigation file {IGS} used: {full}; passed over: {WRD_S} (not "
                                "fetched from BKG)")
            # its copy is short: read once, and the next file BKG delivers is used
            nav_gz(os.path.join(d, "cddis"), IGS, GAL[:12], 8)
            name, _, src, lacks = R.read_nav(DAY, [(WRD_S, ""), (WRD_R, "")], d, logs.append)
            assert (name, src, lacks) == (WRD_R, "BKG", "")
            assert logs[-1] == (f"{DAY}: broadcast navigation file {WRD_R} used: {full}; passed over: {WRD_S} (not "
                                f"fetched from BKG); {IGS} (GPS orbits in 0 of 24 hours, Galileo in 0 of 24, NASA "
                                "CDDIS's copy)")
            # BKG delivers no complete file and CDDIS's copy is short: the day is not made from it
            R.fetch = cddis_for(d, {WRD_S, WRD_R})
            try:
                R.read_nav(DAY, [(WRD_S, ""), (WRD_R, "")], d, logs.append)
                raise AssertionError("expected files BKG did not deliver to stop the day")
            except R.SourceError as e:
                assert str(e) == (f"no complete broadcast navigation file could be read for {DAY}; passed over: "
                                  f"{WRD_S} (not fetched from BKG); {IGS} (GPS orbits in 0 of 24 hours, Galileo in 0 "
                                  f"of 24, NASA CDDIS's copy); {WRD_R} (not fetched from BKG)")
        finally:
            R.fetch = real


def test_make_day_with_a_short_navigation_file():
    """make_day on a day with no station posted: which navigation file the day file names, and what it and the L1-drop
    pilot do when only a short one is there."""
    logs, pilots, state = [], [], {"nav": {}}
    saved = (R.available, R.fetch, R.write, R.GI.write)
    with tempfile.TemporaryDirectory() as d:
        R.available = lambda day, stations, cddis=True: ({}, R.nav_candidates(state["nav"], day), {})
        R.fetch = lambda url, dest_dir, cddis_url, log=print: (os.path.join(d, url.rsplit("/", 1)[1]), "BKG")
        R.write = lambda doc: "written"
        R.GI.write = lambda doc: pilots.append(doc["day"])
        try:
            def make():
                return R.make_day(DAY, ["ACRG00GHA"], log=logs.append, interference={"prev": {}, "keep": None})[0]
            try:                                                           # no candidate at all: as before
                make()
                raise AssertionError("expected a day without a navigation file to stop")
            except R.SourceError as e:
                assert str(e) == f"no broadcast navigation file at BKG for {DAY}"
            nav_gz(d, IGS, GAL[:12], 8)
            nav_gz(d, WRD_S, GPS + GAL, 24)
            state["nav"] = {IGS: "", WRD_S: ""}
            doc = make()
            assert doc["source"]["nav"].endswith("/" + WRD_S) and pilots == [DAY]
            assert doc["problems"] == ["not posted at BKG when this file was made: ACRG00GHA"]
            state["nav"] = {IGS: ""}
            doc = make()
            assert doc["source"]["nav"].endswith("/" + IGS) and pilots == [DAY]         # no pilot from a short file
            assert doc["problems"][0] == (
                f"no complete broadcast navigation file was posted: {IGS} has GPS orbits in 0 of 24 hours, Galileo "
                f"in 0 of 24 (an hour counts with {R.NAV_MIN_SATS} or more satellites), and an hour without orbits "
                "gives no ROTI values")
            assert logs[-1] == (f"{DAY}: L1-drop pilot not made: no complete broadcast navigation file (GPS orbits in "
                                "0 of 24 hours, Galileo in 0 of 24)")
        finally:
            R.available, R.fetch, R.write, R.GI.write = saved


def args(**kw):
    a = dict(force=False, no_upload=False, wait_minutes=30, publish_hour=9, deadline_hour=13, refresh_days=2,
             pilot=False)
    a.update(kw)
    return SimpleNamespace(**a)


def test_job_decide():
    a = args()
    full = {f"S{i}": "f" for i in range(17)}
    some = {"S1": "f"}
    assert GJ.decide({"missing": []}, full, 17, True, 10, a, 0) == "skip"
    assert GJ.decide({"missing": ["S1"]}, some, 17, True, 10, a, 0) == "refresh"
    assert GJ.decide({"missing": ["S2"]}, some, 17, True, 10, a, 0) == "skip"
    assert GJ.decide({"missing": ["S1"]}, some, 17, False, 10, a, 3) == "skip"   # too old to refresh
    # a station whose download failed is tried again; one whose file could not be read is not
    assert GJ.decide({"missing": [], "failed": {"S1": "URLError: <urlopen error timed out>"}}, some, 17, False,
                     10, a, 1) == "refresh"
    assert GJ.decide({"missing": [], "failed": {"S1": "TimeoutError: timed out"}}, some, 17, False, 10, a, 1) \
        == "refresh"
    assert GJ.decide({"missing": [], "failed": {"S1": "ValueError: bad header"}}, some, 17, False, 10, a, 1) \
        == "skip"
    assert GJ.decide({"missing": [], "failed": {"S1": "URLError: x"}}, some, 17, False, 10, a, 3) == "skip"
    assert GJ.retry_set({"missing": ["S2"], "failed": {"S1": "URLError: x", "S3": "KeyError: 'L1'"}}) == {"S1", "S2"}
    assert GJ.decide(None, {}, 17, True, 5, a, 0) == "waiting"
    assert GJ.decide(None, {}, 17, True, 13, a, 0) == "late"
    assert GJ.decide(None, {}, 17, False, 13, a, 4) == "waiting"
    assert GJ.decide(None, full, 17, True, 2, a, 0) == "publish"
    assert GJ.decide(None, some, 17, True, 8, a, 0) == "waiting"
    assert GJ.decide(None, some, 17, True, 9, a, 0) == "wait"
    assert GJ.decide(None, some, 17, False, 2, a, 5) == "publish"
    assert GJ.decide({"missing": []}, full, 17, True, 10, args(force=True), 0) == "publish"
    from datetime import date
    assert GJ.default_days(date(2026, 11, 15), 2) == ["2026-11-12", "2026-11-13", "2026-11-14"]


def test_job_run_day():
    calls = []
    saved = (GJ.published_doc, R.available, R.make_day, J.upload)
    state = {"doc": None, "have": {"ACRG00GHA": "f"}}

    def fake_make(day, stations, log=print, keep=None):
        calls.append(("keep", day, keep is not None))
        doc = {"counts": {"stations": len(state["have"]), "station_hours": 24, "with_p95": 20},
               "missing": [s for s in stations if s not in state["have"]], "failed": {}, "problems": []}
        calls.append(("make", day))
        return doc, os.path.join(tempfile.gettempdir(), f"{day}.ground-roti.json")
    GJ.published_doc = lambda tag, name: state["doc"]
    R.available = lambda day, stations: (dict(state["have"]), "nav", {})
    R.make_day = fake_make
    J.upload = lambda tag, path, title, notes: calls.append(("upload", tag, os.path.basename(path)))
    try:
        now = datetime(2026, 11, 14, 3, 0, tzinfo=timezone.utc)
        # newest day, an old (backfill) day, and the sleep loop: use a fixed clock through decide's `hour`
        assert GJ.run_day("2026-10-20", args(), now) == "published"
        assert ("keep", "2026-10-20", False) in calls                    # a first publish reads every station
        assert calls[-1] == ("upload", "swx-data-2026-10", "2026-10-20.ground-roti.json")
        state["doc"] = {"missing": []}
        assert GJ.run_day("2026-10-20", args(), now) == "skipped"
        state["doc"] = {"missing": ["ACRG00GHA"]}
        assert GJ.run_day("2026-11-13", args(), now) == "refreshed"
        # a station whose download failed is tried again; a remade file with fewer stations is not uploaded
        state["doc"] = {"missing": [], "failed": {"ACRG00GHA": "URLError: <urlopen error timed out>"},
                        "counts": {"stations": 1}}
        assert GJ.run_day("2026-11-13", args(), now) == "refreshed"
        state["doc"]["counts"]["stations"] = 5
        n = len(calls)
        assert GJ.run_day("2026-11-13", args(), now) == "skipped"
        assert calls[n:] == [("keep", "2026-11-13", True), ("make", "2026-11-13")]   # remade, not uploaded
        # BKG unreachable: a complete or too-old published day asks BKG nothing; one with missing stations keeps
        # its file and is skipped with a warning; a day not yet published still fails
        def down(day, stations):
            raise RuntimeError("BKG listing https://example/320/: <urlopen error timed out>")
        R.available = down
        state["doc"] = {"missing": []}
        assert GJ.run_day("2026-11-13", args(), now) == "skipped"
        state["doc"] = {"missing": ["ACRG00GHA"]}
        assert GJ.run_day("2026-10-20", args(), now) == "skipped"         # older than --refresh-days
        n = len(calls)
        assert GJ.run_day("2026-11-13", args(), now) == "skipped" and len(calls) == n
        state["doc"] = None
        try:
            GJ.run_day("2026-11-13", args(), now)
            raise AssertionError("expected an unpublished day to fail when BKG is down")
        except RuntimeError as e:
            assert "timed out" in str(e)
        R.available = lambda day, stations: (dict(state["have"]), "nav", {})
        state["doc"] = None
        slept = []

        def fake_sleep(s):
            slept.append(s)
            state["have"] = {s: "f" for s in R.STATIONS}
        assert GJ.run_day("2026-11-13", args(publish_hour=0), now, sleep=fake_sleep) == "published"
        assert slept == [GJ.POLL_S]
        state["have"] = {}
        assert GJ.run_day("2026-11-13", args(deadline_hour=24), now) == "waiting"
        try:
            GJ.run_day("2026-11-13", args(deadline_hour=0), now)
            raise AssertionError("expected a failure past the deadline")
        except RuntimeError as e:
            assert "past 00:00 UTC" in str(e)
    finally:
        GJ.published_doc, R.available, R.make_day, J.upload = saved


def test_check_pairs_and_scores():
    import cosmic2_s4_check as G
    days = [f"2026-10-{d:02d}" for d in range(16, 26)]
    rng = np.random.default_rng(3)
    truth = {}

    def ground(code, day):
        recs = []
        for h in range(24):
            hot = (h in (20, 21, 22)) and rng.random() < 0.5
            truth[(code, day, h)] = hot
            for m in range(310):
                s4 = 0.7 if hot and m < 3 else 0.1
                recs.append({"dt": f"{day} {h:02d}:{m % 60:02d}:00", "svid": 1 + m % 30, "elevation": 45.0,
                             "totals4l1": s4, "corrections4l1": 0.0})
        return recs
    cache = {}

    def ground_c(code, day):
        if (code, day) not in cache:
            cache[(code, day)] = ground(code, day)
        return cache[(code, day)]

    def roti(day):
        hours = []
        for h in range(24):
            rows = []
            for code, sta in K.PARTNERS.items():
                ground_c(code, day)
                v = 1.0 if truth.get((code, day, h)) else 0.05 + 0.01 * rng.random()
                rows.append([sta, 0.0, 0.0, 100, 10, v, v * 2, 0.0, 0.0, 0.0, 0])
            for sta in ("NKLG00GAB", "DJIG00DJI"):
                rows.append([sta, 0.0, 0.0, 100, 10, 0.05, 0.1, 0.0, 0.0, 0.0, 0])
            hours.append({"stations": rows})
        return {"hours": hours, "stations": [{"id": s} for s in R.STATIONS]}
    res = K.check(days, ground_c, roti)
    assert res["R1_auc"] == 1.0 and res["R1"] == "holds" and res["R3"] == "holds" and res["validated"] in (True, False)
    assert res["unpaired"] == 0 and res["disturbed"] > 20
    assert res["far_pairs"]["pairs"] > 0 and res["far_pairs"]["links"]
    assert G.in_night(20.5) and K.verdict("R1", 0.75) == "weakened" and K.verdict("R3", 0.2) == "fails"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
