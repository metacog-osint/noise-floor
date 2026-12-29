"""Offline tests for tools/sonde_site.py: the newest radiosonde day beside each site's own earlier days. No network."""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import sonde_site as S  # noqa: E402

SITES = [{"id": "26629", "name": "Kaunas", "area": "Baltic", "role": "watch"},
         {"id": "41217", "name": "Abu Dhabi", "area": "Gulf", "role": "watch"},
         {"id": "03808", "name": "Camborne", "area": "Control", "role": "control"}]


def fl(site, cls, fix=None, spoof=None):
    return {"site": site, "class": cls, "sounding": "x 12Z", "jammed": cls == "jammed" or bool(fix),
            "spoofed": cls == "spoofed", "fix_loss": fix or [], "spoofing": spoof or []}


SPOOF = [{"type": "spoofed", "displacement_km": 240.0, "pressure_alt_m": [14000, 16000], "temp_c": [-70, -60],
          "points": [{"lat": 25.19, "lon": 56.89, "first": "2026-12-14T12:12:12Z", "gps_alt_m": 0, "held": False,
                      "adsb": {"matched": True, "dist_km": 0.2, "lead_min": -170}},
                     {"lat": 24.4, "lon": 54.6, "first": "2026-12-14T12:00:00Z", "gps_alt_m": 15000, "held": True}]},
         {"type": "held", "points": []}]


def write(d, day, flights, sites=SITES):
    p = os.path.join(d, f"{day}.sonde.json")
    json.dump({"day": day, "sites": sites, "flights": flights, "counts": {"flights": len(flights)}}, open(p, "w"))


def test_build():
    with tempfile.TemporaryDirectory() as d:
        write(d, "2026-12-12", [fl("26629", "jammed", [{"onset_alt_m": 17000}]), fl("03808", "clean")])
        write(d, "2026-12-13", [fl("26629", "clean"), fl("41217", "spoofed", spoof=SPOOF)])
        write(d, "2026-12-14", [fl("26629", "jammed", [{"onset_alt_m": 16420}, {"onset_alt_m": 18000}]),
                                fl("26629", "clean"), fl("41217", "spoofed", spoof=SPOOF)])
        open(os.path.join(d, "notes.txt"), "w").write("x")
        doc = S.build(S.day_files(d), where=lambda lat, lon: f"near {lat}")
    assert doc["day"] == "2026-12-14" and doc["usual_days"] == ["2026-12-12", "2026-12-13"]
    by = {r["id"]: r for r in doc["sites"]}
    k = by["26629"]
    assert k["today"]["flights"] == 2 and k["today"]["jammed"] == 1 and k["today"]["onset_km"] == 16.4
    assert k["usual"] == {"days": 2, "heard": 2, "lost_or_spoofed": 1, "spoofed": 0}
    a = by["41217"]["today"]
    assert a["spoofed"] == 1 and len(a["spoof"]) == 1              # the held point is not a spoof point
    p = a["spoof"][0]
    assert p["where"] == "near 25.19" and p["on_aircraft_cluster"] and p["lead_min"] == -170 and p["km_from_last_fix"] == 240.0
    c = by["03808"]
    assert c["today"]["flights"] == 0 and c["usual"]["heard"] == 1    # not heard today: no flights, not clean
    assert by["41217"]["country"] == "AE"                              # from the registry
    assert [r["area"] for r in doc["sites"]] == ["Baltic", "Gulf", "Control"]
    assert doc["counts"]["sites_heard"] == 2 and doc["counts"]["spoof_points"] == 1 and doc["counts"]["on_aircraft_cluster"] == 1


def test_usual_window():
    with tempfile.TemporaryDirectory() as d:
        for i in range(1, 36):
            write(d, f"2026-11-{i:02d}" if i <= 30 else f"2026-12-{i - 30:02d}", [fl("26629", "clean")])
        doc = S.build(S.day_files(d))
    assert len(doc["usual_days"]) == S.USUAL_DAYS and doc["day"] == "2026-12-05"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
