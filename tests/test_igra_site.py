"""Offline tests for tools/igra_site.py: the /balloons wind-loss history file from igra-summary.json. No network."""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import igra_site as S  # noqa: E402


def months(spec):
    """{'2025-11': (n, lost)} -> igra-summary month rows."""
    return [{"month": m, "n": n, "lost": lost, "share_lost": round(lost / n, 3) if n else 0, "gap": 0, "share_gap": 0,
             "median_wind_top_km": 20.0, "median_temp_top_km": 28.0} for m, (n, lost) in sorted(spec.items())]


def station(sid, name, groups, site=None, onset=None, spec=None):
    ms = months(spec or {"2018-01": (60, 0)})
    return {"id": sid, "name": name, "lat": 54.9, "lon": 23.9, "groups": groups, "site": site, "record": [1990, 2026],
            "soundings": sum(m["n"] for m in ms), "first": ms[0]["month"] + "-01T00", "last": ms[-1]["month"] + "-12T12",
            "baseline": {"years": [2018, 2021], "n": 60, "share_lost": 0.0, "share_gap": 0.0}, "lost_onset": onset,
            "months": ms}


PUB = {"made": "2026-12-18T03:40:00Z", "credit": "NOAA NCEI, Integrated Global Radiosonde Archive (IGRA) v2",
       "licence": "Derived from public-domain data", "limits": ["radar"], "thresholds": {"loss_min_m": 2000},
       "stations": [
           station("LHM00026629", "KAUNAS (26629-0)", ["watch"], "26629", "2025-10",
                   {"2018-01": (60, 0), "2025-10": (60, 30), "2026-12": (20, 10)}),
           station("RSM00034009", "KURSK", ["russia"], None, "2025-10", {"2025-10": (60, 40)}),
           station("RSM00027612", "MOSKVA", ["russia"], None, None, {"2024-01": (60, 9)}),     # 15% in 2024
           station("RSM00023330", "SALEHARD", ["russia"], None, None, {"2019-01": (60, 30), "2024-01": (60, 1)}),
           station("RSM00023955", "ALEKSANDROVSKOE", ["russia"], None, None, {"2026-01": (2, 2)}),
       ]}
SITES = [{"id": "26629", "name": "Kaunas", "country": "LT", "area": "Baltic", "role": "watch"}]


def test_build():
    d = S.build(PUB, SITES)
    by = {s["id"]: s for s in d["stations"]}
    k = by["LHM00026629"]
    assert k["name"] == "Kaunas" and k["area"] == "Baltic" and k["country"] == "LT" and k["featured"]
    assert k["m0"] == "2018-01" and len(k["n"]) == 9 * 12 and k["n"][0] == 60 and k["lost"][-1] == 10
    assert sum(k["n"]) == 140 and k["onset"] == "2025-10" and k["base"] == 0.0
    assert by["RSM00034009"]["featured"] and by["RSM00034009"]["area"] == "Russia"     # an onset
    assert by["RSM00027612"]["featured"]                                                # 15% in 2024, 60 soundings
    assert not by["RSM00023330"]["featured"]                                            # high only before 2023
    assert not by["RSM00023955"]["featured"]                                            # too few soundings
    assert by["RSM00027612"]["name"] == "Moskva" and d["through"] == "2026-12-12"
    assert d["credit"] == PUB["credit"] and d["limits"] == ["radar"]


def test_wind_finding_and_sonde():
    wind = {"RSM00034009": {"system": "radar", "from": "bufr"}, "LHM00026629": {"system": "gnss", "from": "sonde"}}
    sondes = {"LHM00026629": {"gps_pressure": False, "changes": [
                  {"date": "2022-03-01", "from": 14, "to": 41, "hours": ["12"]},
                  {"date": "2025-10-17", "from": 41, "to": 23, "hours": ["00", "12"]}]},
              "RSM00034009": {"gps_pressure": False, "changes": [
                  {"date": "2025-10-02", "from": 62, "to": 89, "hours": ["00", "12"]}]}}
    d = S.build(PUB, SITES, wind, sondes, {"23": "RS41"}, "2025-12-31", ["2026-12-17"], "DWD")
    by = {s["id"]: s for s in d["stations"]}
    k = by["LHM00026629"]
    assert k["wind"] == "gnss" and k["wind_from"] == "sonde" and k["gps_pressure"] is False
    assert k["changes"] == [["2022-03-01", 14, 41, "12"], ["2025-10-17", 41, 23, None]] and k["onset_change"]
    assert by["RSM00034009"]["wind"] == "radar" and not by["RSM00034009"]["onset_change"]     # radar: no GPS reading
    assert by["RSM00027612"]["wind"] == "unknown" and by["RSM00027612"]["changes"] == []
    assert d["wind_days"] == ["2026-12-17"] and d["sonde_types"] == {"23": "RS41"} and d["sonde_through"] == "2025-12-31"
    assert {s["wind"] for s in S.build(PUB, SITES)["stations"]} == {"unknown"}          # no files: nothing is claimed


def test_affected_measure():
    # a GPS-pressure station: no lost winds, its reports cut short; one month can't be judged
    st = station("ROM00015420", "BUCURESTI BANEASA", ["watch"], None, None,
                 {"2018-01": (60, 0), "2026-01": (58, 0), "2026-02": (50, 2)})
    for m, n_all, cut in zip(st["months"], (60, 60, None), (2, 30, None)):
        m.update(n_all=n_all, cut=cut)
    st["baseline"]["share_affected"], st["affected_onset"] = 0.03, "2026-01"
    flat = json.loads(json.dumps(st))
    flat.update(id="UKM00003808", affected_onset=None)
    flat["months"][1]["cut"] = 5
    high = json.loads(json.dumps(flat))
    high.update(id="TUM00017351")
    high["months"][1]["cut"] = 25                                        # 25 of 60 in 2026: 20 points over its 3%
    d = S.build(dict(PUB, stations=[st, flat, high, PUB["stations"][0]]), SITES)
    b, f, h, k = d["stations"]
    assert b["measure"] == "affected" and b["onset"] == "2026-01" and b["lost_onset"] is None and b["base"] == 0.03
    assert b["n"][0] == 60 and b["n"][-2:] == [60, 0] and b["cut"][-2:] == [30, 0] and b["lost"][-2:] == [0, 0]
    assert b["featured"] and not f["featured"] and h["featured"]
    assert k["measure"] == "lost" and k["cut"] is None and k["onset"] == "2025-10"       # an older release file


def test_onset_change():
    ch = [{"date": "2025-09-23"}]
    assert S.onset_change("2025-09", ch) and S.onset_change("2025-10", ch)      # the same month, or the one after
    assert not S.onset_change("2025-11", ch) and not S.onset_change("2025-08", ch) and not S.onset_change(None, ch)


def test_nice_and_series():
    assert S.nice("KAUNAS (26629-0)") == "Kaunas" and S.nice("TEHRAN-MEHRABAD") == "Tehran-Mehrabad"
    assert S.series([]) == (None, [], [], None)
    assert S.series(months({"2025-12": (3, 1), "2026-02": (4, 2)})) == ("2025-12", [3, 0, 4], [1, 0, 2], None)


def test_main_writes_and_tolerates_missing():
    d = tempfile.mkdtemp()
    rel, site = os.path.join(d, "rel"), os.path.join(d, "site")
    os.makedirs(rel)
    assert S.main([rel, site]) == 0 and not os.path.exists(os.path.join(site, "data", "igra"))   # no file: nothing
    with open(os.path.join(rel, S.NAME), "w") as f:
        json.dump(PUB, f)
    assert S.main([rel, site]) == 0
    with open(os.path.join(site, "data", "igra", "history.json")) as f:
        d = json.load(f)
    by = {s["id"]: s for s in d["stations"]}                                # with the tracked registry files
    assert len(by) == 5 and by["RSM00034009"]["wind"] == "radar" and by["LHM00026629"]["wind"] == "gnss"
    assert by["LHM00026629"]["onset_change"] and by["LHM00026629"]["gps_pressure"] is False
    assert d["sonde_types"]["41"].startswith("Vaisala RS41") and d["sonde_through"] == "2025-12-31"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
