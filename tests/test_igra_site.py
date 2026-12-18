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


def test_wind_finding():
    wind = {"days": ["2026-12-17", "2026-12-18"], "credit": "DWD", "stations": [
        {"igra": "RSM00034009", "wind_finding": "radar"}, {"igra": "LHM00026629", "wind_finding": "gnss"}]}
    d = S.build(PUB, SITES, wind)
    by = {s["id"]: s["wind"] for s in d["stations"]}
    assert by["RSM00034009"] == "radar" and by["LHM00026629"] == "gnss" and by["RSM00027612"] == "unknown"
    assert d["wind_days"] == wind["days"] and d["wind_credit"] == "DWD"
    assert {s["wind"] for s in S.build(PUB, SITES)["stations"]} == {"unknown"}          # no file: nothing is claimed
    with open(S.WINDFINDING, encoding="utf-8") as f:                                     # the tracked file's own shape
        real = {s["id"]: s["wind"] for s in S.build(PUB, SITES, json.load(f))["stations"]}
    assert real["RSM00034009"] == "radar" and real["LHM00026629"] == "gnss"


def test_nice_and_series():
    assert S.nice("KAUNAS (26629-0)") == "Kaunas" and S.nice("TEHRAN-MEHRABAD") == "Tehran-Mehrabad"
    assert S.series([]) == (None, [], [])
    assert S.series(months({"2025-12": (3, 1), "2026-02": (4, 2)})) == ("2025-12", [3, 0, 4], [1, 0, 2])


def test_main_writes_and_tolerates_missing():
    d = tempfile.mkdtemp()
    rel, site = os.path.join(d, "rel"), os.path.join(d, "site")
    os.makedirs(rel)
    assert S.main([rel, site]) == 0 and not os.path.exists(os.path.join(site, "data", "igra"))   # no file: nothing
    with open(os.path.join(rel, S.NAME), "w") as f:
        json.dump(PUB, f)
    assert S.main([rel, site]) == 0
    with open(os.path.join(site, "data", "igra", "history.json")) as f:
        assert len(json.load(f)["stations"]) == 5


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
