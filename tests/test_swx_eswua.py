"""Measured S4 at single ground receivers (tools/swx_eswua.py): the reader, the reading, the stale and failure paths
and the shape of scintillation.ground_s4.

The fixture tests/fixtures/swx_eswua/tuc0p.json holds the web service's own answers for one station (Tucuman) on
11 Dec 2026: the newest 18 minutes of records from 25 degrees elevation with every satellite id (so the reader's own
filters have rows to drop), the two sorted 12-hour answers and the two answers at 0.5 or more. Data: INGV eSWua GNSS
scintillation data, https://doi.org/10.13127/ESWUA/GNSS, CC BY 4.0 (Upper atmosphere physics and radiopropagation
Working Group; Cesaroni, C.; De Franceschi, G.; Marcocci, C.; Pica, E.; Romano, V.; Spogli, L.; INGV, 2020).
Run as a plain script: python tests/test_swx_eswua.py"""
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import swx_eswua as E  # noqa: E402

UTC = timezone.utc
FIX = json.load(open(os.path.join(ROOT, "tests", "fixtures", "swx_eswua", "tuc0p.json"), encoding="utf-8"))
NOW = datetime.strptime(FIX["now"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
TUC = next(s for s in E.STATIONS if s[0] == "tuc0p")


def answer(recs):
    return json.dumps({"records": recs}).encode()


def fixture_getter(calls=None, only="tuc0p", fail=()):
    """The service as the fixture recorded it for one station; every other station answers with no records. `fail` names
    kinds of request ("newest", "top", "minutes") that raise."""
    span_starts = [E._q(a) for a, _ in E.spans(NOW)]

    def getter(url, timeout=None):
        kind = "top" if "&order=" in url else "minutes" if f"{E.FIELD},ge,0.5" in url else "newest"
        if calls is not None:
            calls.append((kind, url, timeout))
        if kind in fail:
            raise OSError("connection refused")
        if f"/ws{only}?" not in url:
            return answer([])
        if kind == "newest":
            return answer(FIX["newest"])
        return answer(FIX[kind][next(i for i, s in enumerate(span_starts) if f"dt,bt,{s}," in url)])
    return getter


def test_urls():
    u = E.newest_url("mal0p", datetime(2026, 12, 11, 19, 55, tzinfo=UTC))
    assert u.startswith("http://ws-eswua.rm.ingv.it/swit/scintillation/records/wsmal0p?")
    assert "filter=dt,bt,2026-12-11%2019:10:00,2026-12-11%2019:55:00" in u and " " not in u
    assert "filter=elevation,ge,30" in u and "filter=svid,nbt,107,145" in u and "filter=svid,lt,187" in u
    assert u.endswith("include=PRN,svid,dt,elevation,s4_l1_slant") and "size=" not in u
    sp = E.spans(NOW)
    assert len(sp) == 2 and sp[0][0] == NOW - timedelta(hours=24) and sp[1][1] == NOW
    assert all(b - a <= timedelta(hours=12) for a, b in sp), "the service's guide asks for spans of 12 hours or less"
    assert sp[0][1] < sp[1][0], "no record is asked for twice"
    t = E.top_url("mal0p", *sp[0])
    assert "order=s4_l1_slant,desc" in t and f"size={E.TOP_N}" in t and "filter=s4_l1_slant,ge,0&" in t
    assert "filter=s4_l1_slant,ge,0.5" in E.minutes_url("mal0p", *sp[0])
    for u in (u, t):
        assert "key" not in u.lower() and "token" not in u.lower()        # the service is open: nothing secret is sent


def test_keep_and_clean():
    for svid, want in ((1, True), (37, True), (38, True), (68, True), (69, False), (70, False), (71, True), (106, True),
                       (107, False), (120, False), (134, False), (141, False), (145, False), (146, True), (177, True),
                       (179, False), (181, True), (186, True), (187, False), (191, False), (198, False), (None, False),
                       ("x", False)):
        assert E.keep_svid(svid) is want, svid
    rows = E.clean(FIX["newest"])
    raw = FIX["newest"]
    assert 0 < len(rows) < len(raw)
    assert all(r[3] >= E.ELEV_MIN for r in rows) and any(r["elevation"] < E.ELEV_MIN for r in raw)
    assert not any(r[1].startswith("S") for r in rows) and any((r["PRN"] or "").startswith("S") for r in raw)
    assert any(r["PRN"] is None for r in raw), "the fixture holds records with no satellite name"
    assert rows == sorted(rows) and len({(r[0], r[1]) for r in rows}) == len(rows)
    want = sum(1 for r in raw if E.keep_svid(r["svid"]) and r["PRN"] and r["elevation"] >= E.ELEV_MIN and r[E.FIELD] is not None)
    assert len(rows) == want
    t = "2026-12-11 19:40:00"
    odd = [{"PRN": "G05", "svid": 5, "dt": t, "elevation": 50, E.FIELD: None},            # no S4: dropped, never 0
           {"PRN": "G06", "svid": 6, "dt": "not a time", "elevation": 50, E.FIELD: 0.2},
           {"PRN": "G07", "svid": 7, "dt": t, "elevation": 29.9, E.FIELD: 0.9},           # under the mask
           {"PRN": "S15", "svid": 134, "dt": t, "elevation": 31.2, E.FIELD: 0.4},         # SBAS
           {"PRN": "Q07", "svid": 187, "dt": t, "elevation": 34.0, E.FIELD: 0.3},         # geostationary QZSS
           {"PRN": "C03", "svid": 143, "dt": t, "elevation": 40.0, E.FIELD: 0.3},         # geostationary BeiDou
           {"PRN": None, "svid": 12, "dt": t, "elevation": 40.0, E.FIELD: 0.3},
           {"PRN": "G08", "svid": 8, "dt": t, "elevation": 45.0, E.FIELD: 0.11},
           {"PRN": "G08", "svid": 8, "dt": t, "elevation": 45.0, E.FIELD: 0.13},          # twice: the higher is kept
           "junk"]
    got = E.clean(odd)
    assert [(r[1], r[2]) for r in got] == [("G08", 0.13)]
    for bad in (b'{"error":"Table, view, or function not found"}', b"[]", b"<html>"):
        try:
            E.records(bad)
            raise AssertionError("an error answer must raise")
        except ValueError:
            pass


def test_reading():
    rows = E.clean(FIX["newest"])
    r = E.newest_reading(rows)
    end = max(x[0] for x in rows)
    assert r["interval_end"] == E.iso(end) and r["interval_start"] == E.iso(end - timedelta(minutes=E.WINDOW_MIN - 1))
    inside = [x for x in rows if x[0] > end - timedelta(minutes=E.WINDOW_MIN)]
    assert len(inside) < len(rows), "the fixture holds more minutes than the reading covers"
    assert r["samples"] == len(inside) and r["satellites"] == len({x[1] for x in inside})
    assert r["measured_s4"] == round(max(x[2] for x in inside), 3) and r["measured_s4_median"] <= r["measured_s4"]
    assert r["interval_start"] <= r["time"] <= r["interval_end"]
    assert r["satellite"][0] in "GREC" and r["constellation"] in ("GPS", "GLONASS", "Galileo", "BeiDou")
    assert r["elevation_deg"] >= E.ELEV_MIN
    assert E.newest_reading([]) is None


def test_station():
    calls = []
    s = E.read_station(TUC, NOW, fixture_getter(calls))
    assert [c[0] for c in calls] == ["newest", "top", "top", "minutes", "minutes"]
    assert all(c[2] and c[2] <= E.TIMEOUT_S for c in calls)
    assert s["id"] == "tuc0p" and s["name"] == "Tucumán" and s["place"] == "Argentina" and (s["lat"], s["lon"]) == (-23.727, -65.23)
    assert s["label"] == "Measured S4 at Tucumán, one receiver" and s["owner"] == "INGV" and s["error"] is None
    assert s["stale"] is False and s["newest"]["measured_s4"] > 0
    h = s["highest_24h"]
    tops = [r for part in FIX["top"] for r in part if E.keep_svid(r["svid"])]
    assert h["measured_s4"] == round(max(r[E.FIELD] for r in tops), 3) >= s["newest"]["measured_s4"]
    assert h["from"] == E.iso(NOW - timedelta(hours=24)) and h["to"] == E.iso(NOW) and h["from"] <= h["time"] <= h["to"]
    mins = [r for part in FIX["minutes"] for r in E.clean(part)]
    assert h["measured_s4"] >= E.S4_MOD, "the fixture's day reached 0.5, so the minutes are counted"
    assert h["minutes_at_050"] == len(mins) > 0 and h["minutes_at_080"] == sum(r[2] >= 0.8 for r in mins)
    assert h["minutes_at_080"] <= h["minutes_at_050"]

    # a quiet day asks for no minutes and counts none
    quiet = [dict(r, **{E.FIELD: min(r[E.FIELD], 0.3)}) for r in FIX["top"][0]]
    calls = []

    def quiet_getter(url, timeout=None):
        calls.append(url)
        return answer(quiet if "&order=" in url else FIX["newest"])
    q = E.read_station(TUC, NOW, quiet_getter)
    assert len(calls) == 3 and q["highest_24h"]["minutes_at_050"] == 0 and q["highest_24h"]["minutes_at_080"] == 0

    # a silent station: stale, no value, never 0
    silent = E.read_station(TUC, NOW, lambda url, timeout=None: answer([]))
    assert silent["stale"] is True and silent["newest"] is None and silent["highest_24h"] is None and silent["error"] is None
    assert "measured_s4" not in silent

    # records, but none in the last 45 minutes: stale, and the earlier highest keeps its own time
    old = E.read_station(TUC, NOW, lambda url, timeout=None: answer(FIX["top"][0] if "&order=" in url and
                                                                    E._q(E.spans(NOW)[0][0]) in url else []))
    assert old["stale"] is True and old["newest"] is None and old["highest_24h"]["time"] < E.iso(NOW - timedelta(hours=11))

    # the newest request fails: stale with the reason, and nothing else is asked for
    calls = []
    f = E.read_station(TUC, NOW, fixture_getter(calls, fail=("newest",)))
    assert f["stale"] is True and f["newest"] is None and f["highest_24h"] is None and "connection refused" in f["error"]
    assert len(calls) == 1
    # the 24-hour request fails: the reading stands, the highest is absent rather than partial
    f = E.read_station(TUC, NOW, fixture_getter(fail=("top",)))
    assert f["stale"] is False and f["newest"] and f["highest_24h"] is None and "24-hour" in f["error"]
    # out of time before the first request
    f = E.read_station(TUC, NOW, fixture_getter(), left=lambda: 0)
    assert f["stale"] is True and "ran out" in f["error"]


def check_shape(v, src):
    assert v["label"].startswith("Measured S4 at single ground receivers") and "not a value for a region" in v["label"]
    assert v["kind"] == "measurement" and v["source"] == "ingv-eswua-scint" and isinstance(v["stale"], bool)
    assert "doi.org/10.13127/ESWUA/GNSS" in v["credit"] and "CC BY 4.0" in v["credit"] and "Cesaroni" in v["credit"]
    for owner in ("INGV", "Italian Space Agency", "Kenya Space Agency", "KNMI", "KL University", "NAVIS", "Czech Academy"):
        assert owner in v["credit"], owner
    assert v["field"] == "s4_l1_slant" and v["path"] == "slant" and v["elevation_min_deg"] == 30 and v["averaging_s"] == 60
    assert v["newest_window_min"] == 15 and v["highest_window_h"] == 24
    for key in ("quantity", "value_note", "satellites_note", "thresholds_note", "one_receiver_note"):
        assert isinstance(v[key], str) and len(v[key]) > 80, key
    assert "ICAO's moderate and severe thresholds for amplitude scintillation" in v["thresholds_note"]
    assert "never drawn as an area" in v["one_receiver_note"]
    assert src["id"] == "ingv-eswua-scint" and src["licence"] == "CC BY 4.0" and src["kind"] == "measurement"
    assert src["stale"] == v["stale"] and src["credit"] == v["credit"] and src["url"].startswith("http://www.eswua.ingv.it/")
    assert [s["id"] for s in v["stations"]] in ([], [s[0] for s in E.STATIONS])
    for s in v["stations"]:
        assert set(s) == {"id", "name", "place", "lat", "lon", "owner", "receiver", "position_note", "label", "stale", "newest",
                          "highest_24h", "error"}
        assert (s["position_note"] is None) == (s["id"] != "tuc0p")
        assert s["position_note"] is None or ("unverified" in s["position_note"] and "as listed" in s["position_note"])
        assert s["label"] == f"Measured S4 at {s['name']}, one receiver" and -90 <= s["lat"] <= 90 and -180 <= s["lon"] <= 180
        assert s["stale"] == (s["newest"] is None), "a stale station carries no value, and a value is never stale"
        for part in (s["newest"], s["highest_24h"]):
            if part:
                assert 0 <= part["measured_s4"] < 5 and part["time"].endswith("Z") and part["satellite"]
        if s["newest"]:
            assert set(s["newest"]) == {"measured_s4", "time", "satellite", "constellation", "elevation_deg", "interval_start",
                                        "interval_end", "measured_s4_median", "satellites", "samples"}
        if s["highest_24h"]:
            assert set(s["highest_24h"]) == {"measured_s4", "time", "satellite", "constellation", "elevation_deg", "from", "to",
                                             "minutes_at_050", "minutes_at_080"}
    # field names say "measured"; nothing in the block is named for a model, a region or a map
    names = set(v) | {k for s in v["stations"] for k in s} | {k for s in v["stations"] for p in (s["newest"], s["highest_24h"]) if p for k in p}
    assert not [k for k in names if any(w in k for w in ("model", "nowcast", "region", "area", "cell", "grid", "level"))]
    json.dumps(v), json.dumps(src)


def test_block():
    v, src = E.block(NOW, fixture_getter())
    check_shape(v, src)
    assert v["stale"] is False and v["stations_reporting"] == 1 and v["stations_read"] == len(E.STATIONS) == 10
    assert src["stale"] is False and src["fetched"] == E.iso(NOW) and src["error"] is None and v["error"] is None
    by = {s["id"]: s for s in v["stations"]}
    assert by["tuc0p"]["stale"] is False and all(s["stale"] for i, s in by.items() if i != "tuc0p")

    # every station silent: the key is there, stale, with every station and no value
    v, src = E.block(NOW, lambda url, timeout=None: answer([]))
    check_shape(v, src)
    assert v["stale"] is True and src["stale"] is True and src["fetched"] is None and len(v["stations"]) == 10
    assert "no station had a record" in v["error"]

    # the service is down: nothing raises, everything is stale and the reason is carried
    def down(url, timeout=None):
        raise OSError("timed out")
    v, src = E.block(NOW, down)
    check_shape(v, src)
    assert v["stale"] is True and src["stale"] is True and "timed out" in src["error"]
    assert all(s["stale"] and s["newest"] is None and s["highest_24h"] is None for s in v["stations"])

    # an answer that is not the service's JSON
    v, src = E.block(NOW, lambda url, timeout=None: b"<html>Bad Gateway</html>")
    check_shape(v, src)
    assert v["stale"] is True and "could be read" in v["error"]


def test_budget():
    """A slow service cannot hold the run: once the time allowed is used, no further request is made."""
    calls = []

    def slow(url, timeout=None):
        calls.append(timeout)
        time.sleep(0.25)
        return answer(FIX["newest"] if "&order=" not in url else FIX["top"][0])
    t = time.monotonic()
    v, src = E.block(NOW, slow, budget=0.9)
    took = time.monotonic() - t
    check_shape(v, src)
    assert took < 3, took
    assert len(calls) < 3 * len(E.STATIONS), "requests stopped when the time ran out"
    assert all(c <= E.TIMEOUT_S for c in calls)
    assert any(s["error"] and "ran out" in s["error"] for s in v["stations"])


def test_attach():
    cur = {"scintillation": {"s4_nowcast": {"label": "kept"}, "limb_s4": {"day": "kept"}}, "sources": [{"id": "noaa-swpc"}]}
    E.attach(cur, NOW, fixture_getter())
    assert cur["scintillation"]["s4_nowcast"] == {"label": "kept"} and cur["scintillation"]["limb_s4"] == {"day": "kept"}
    check_shape(cur["scintillation"]["ground_s4"], cur["sources"][-1])
    assert [s["id"] for s in cur["sources"]] == ["noaa-swpc", "ingv-eswua-scint"]

    def down(url, timeout=None):
        raise RuntimeError("no route to host")
    cur = {}
    E.attach(cur, NOW, down)                                   # no scintillation key yet, and a dead service
    assert cur["scintillation"]["ground_s4"]["stale"] is True and cur["sources"][0]["stale"] is True

    # even a fault inside the collector leaves the key there, stale
    cur, keep = {"sources": []}, E.block
    E.block = lambda *a, **k: 1 / 0
    try:
        E.attach(cur, NOW, down)
    finally:
        E.block = keep
    g = cur["scintillation"]["ground_s4"]
    assert g["stale"] is True and g["stations"] == [] and g["label"] == E.LABEL and g["credit"]
    assert cur["sources"][-1]["id"] == "ingv-eswua-scint" and cur["sources"][-1]["stale"] is True


def test_station_table():
    table = [{"code": c, "name": n, "lat": f"{la:.6f}", "lon": f"{lo:.6f}", "data_owner": ",".join(o), "instrument": r,
              "status": "Active", "active_until": None} for c, n, _, la, lo, o, r in E.STATIONS]
    table[0]["status"] = "Closed"
    rows = E.station_table(lambda url, timeout=None: answer(table[:-1]))
    assert [r["matches"] for r in rows] == [False] + [True] * (len(E.STATIONS) - 2) + [False]
    assert rows[-1]["service"] is None
    for c in {o for s in E.STATIONS for o in s[5]}:
        assert c in E.OWNERS, c


def test_registry_row():
    """The source feeds the file only with its terms quoted in the registry."""
    import csv
    row = next(r for r in csv.DictReader(open(os.path.join(ROOT, "registry", "sources.csv"), encoding="utf-8")) if r["id"] == E.SOURCE_ID)
    assert "CC BY 4.0" in row["licence"] and "distributed under a Creative Commons Attribution 4.0 International" in row["licence"]
    assert "10.13127" in row["notes"] and "Cesaroni" in row["notes"]


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
