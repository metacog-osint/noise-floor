"""Offline tests for tools/igra_sonde_history.py: reading NCEI's wmo-sonde-history.txt, changes of sonde by launch hour,
and the wind finding a sonde model shows. No network."""
import json
import os
import sys
import tempfile
from datetime import date, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import igra  # noqa: E402
import igra_sonde_history as H  # noqa: E402


def line(sid, b, e, code, bh=0, eh=12):
    b, e = date.fromisoformat(b), date.fromisoformat(e)
    return f"{sid} {b:%Y %m %d} {bh:02d} {e:%Y %m %d} {eh:02d} {code:2d}\n"


def read(sid, lines):
    rs = H.parse(lines, {sid})
    rows, _, _ = H.build([{"id": sid, "name": "X"}], rs)
    return rows[0]


def test_one_change_at_both_hours():
    r = read("LHM00026629", [line("LHM00026629", "2016-01-01", "2025-10-16", 41),
                             line("LHM00026629", "2025-10-17", "2025-12-30", 23)])
    assert r["changes"] == [{"date": "2025-10-17", "from": 41, "to": 23, "hours": ["00", "12"]}]
    assert r["last"] == {"00": 23, "12": 23} and r["inferred"] == "gnss"


def test_hours_read_apart():
    # one variant at 00 and another at 12 UTC, sent as alternating one-sounding records, as Legionowo did in 2025
    sid, out, d = "PLM00012374", [line("PLM00012374", "2024-01-01", "2024-12-31", 41)], date(2025, 1, 1)
    while d <= date(2025, 12, 31):
        out += [line(sid, d.isoformat(), d.isoformat(), 41, 0, 0), line(sid, d.isoformat(), d.isoformat(), 23, 12, 12)]
        d += timedelta(days=1)
    r = read(sid, out)
    assert r["changes"] == [{"date": "2025-01-01", "from": 41, "to": 23, "hours": ["12"]}]
    assert r["last"] == {"00": 41, "12": 23}


def test_short_runs_and_silent_codes_dropped():
    sid = "LOM00011952"
    r = read(sid, [line(sid, "2020-01-01", "2022-09-08", 23), line(sid, "2022-09-13", "2022-10-30", 25),   # 48 days
                   line(sid, "2022-10-31", "2025-08-24", 23), line(sid, "2025-08-25", "2025-08-25", 1),
                   line(sid, "2025-08-26", "2025-12-31", 23)])
    assert r["changes"] == []
    # the last run is cut off by the end of the file, so it needs fewer days; three days are still too few
    a = read(sid, [line(sid, "2020-01-01", "2025-12-18", 41), line(sid, "2025-12-19", "2025-12-31", 23)])
    b = read(sid, [line(sid, "2020-01-01", "2025-12-28", 41), line(sid, "2025-12-29", "2025-12-31", 23)])
    assert [c["date"] for c in a["changes"]] == ["2025-12-19"] and b["changes"] == []


def test_wind_finding_from_the_model():
    sid = "IRM00040848"
    assert read(sid, [line(sid, "2023-03-19", "2025-12-20", 54)])["inferred"] == "gnss"
    assert read(sid, [line(sid, "2023-03-19", "2025-12-20", 62)])["inferred"] == "radar"
    assert read(sid, [line(sid, "2023-03-19", "2025-12-20", 19)])["inferred"] is None           # Polus: either way
    assert read(sid, [line(sid, "2023-03-19", "2025-12-20", 90)])["inferred"] is None           # says nothing
    assert read(sid, [line(sid, "2019-03-12", "2022-09-04", 41)])["inferred"] is None           # too old
    mix = read(sid, [line(sid, "2025-01-01", "2025-07-31", 62), line(sid, "2025-08-01", "2025-12-31", 19)])
    assert mix["inferred"] is None and set(mix["window"]["days"]) == {"19", "62"}
    assert read(sid, [])["inferred"] is None and read(sid, [])["changes"] == []


def test_slots():
    d = date(2025, 8, 25)
    assert H.slot(d, 11) == H.slot(d, 12) == H.slot(d, 6) and H.slot(d, 18) == H.slot(d + timedelta(days=1), 0)
    assert H.slot_day(H.slot(d, 12)) == d


def test_tracked_file_and_readers():
    with open(igra.SONDE_HISTORY, encoding="utf-8") as f:
        d = json.load(f)
    by = {s["igra"]: s for s in d["stations"]}
    codes = {str(c[k]) for s in d["stations"] for c in s["changes"] for k in ("from", "to")}
    assert codes <= set(d["types"]) and not {int(c) for c in codes} & H.SILENT
    assert all(not d["types"][c]["label"].startswith("WMO code") for c in codes)
    # where the soundings' own BUFR says how a station finds winds, the sonde model never says otherwise
    with open(igra.WINDFINDING, encoding="utf-8") as f:
        bufr = {s["igra"]: s["wind_finding"] for s in json.load(f)["stations"]}
    assert all(s["inferred"] in (None, bufr[i]) for i, s in by.items() if bufr[i] in ("gnss", "radar"))
    w = igra.load_wind_finding(igra.WINDFINDING, igra.SONDE_HISTORY)
    assert w["RSM00034009"]["from"] == "bufr" and w["IRM00040848"]["system"] == "gnss"
    assert w["IRM00040848"]["from"] == "sonde" and w["IRM00040848"]["sonde_days"][1] == "2025-12-20"
    assert w["BOM00033008"]["system"] == "unknown"                                  # Brest: nothing recent on file
    s = igra.load_sondes()
    assert s["UKM00003808"]["gps_pressure"] is True and s["GMM00010739"]["gps_pressure"] is False
    assert s["LHM00026629"]["gps_pressure"] is False and s["BOM00033008"]["gps_pressure"] is None


def test_by_sonde():
    d, sid = tempfile.mkdtemp(), "PLM00012374"
    rows = [{"t": "2025-03-01T00", "tt": 15000, "lost": False}, {"t": "2025-03-01T12", "tt": 31000, "lost": True},
            {"t": "2025-03-02T00", "tt": 31000, "lost": False}, {"t": "2026-03-02T00", "tt": 31000, "lost": True}]
    with open(os.path.join(d, sid + ".json"), "w") as f:
        json.dump({"soundings": rows}, f)
    rs = H.parse([line(sid, "2025-03-01", "2025-03-01", 41, 0, 0), line(sid, "2025-03-01", "2025-03-01", 23, 12, 12),
                  line(sid, "2025-03-02", "2025-03-02", 41, 0, 0)], {sid})
    assert H.by_sonde(d, rs) == {41: [2, 0, 1], 23: [1, 1, 0], None: [1, 1, 0]}
    assert H.by_sonde(d, rs, [sid])[(sid, "2025 Jan-Jun", "12", 23)] == [1, 1, 0]


def test_write_round_trip():
    d = tempfile.mkdtemp()
    sid = "LHM00026629"
    doc = H.document([{"id": sid, "name": "KAUNAS"}], H.parse([line(sid, "2021-04-01", "2025-12-30", 41)], {sid}), "x")
    path = os.path.join(d, "h.json")
    H.write(path, doc)
    with open(path, encoding="utf-8") as f:
        assert json.load(f) == doc
    assert doc["types"]["41"]["gps_pressure"] and doc["counts"] == {"gnss": 1}


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
