"""Offline tests for the Sea page (tools/sea_ais.py, tools/sea_site.py, collectors/ais_nmea.py,
collectors/openwaters_ais.py) on synthetic data: no network, no land mask download. Plain script, as CI runs it.
Covers the NMEA decoder, a spoofed ship found and a clean ship not, a shared identity left out, identities never in
the output, the window record and the site file built from day files, and sea-1.1's stale filter (S2), coherence
grade (S1), jamming-consistent outages (S3), identity duplication (S4), and the 3 Dec ground-truth fixes (lone speed
reports, a looping convoy)."""
import gzip, json, math, os, shutil, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.join(ROOT, "collectors"))
import ais_nmea  # noqa: E402
import openwaters_ais as OW  # noqa: E402
import sea_ais as S  # noqa: E402
import sea_site  # noqa: E402
import contracts  # noqa: E402

T0 = 1_796_000_000
CLEAN, SPOOF, SHARED = 230000001, 273000002, 244000003


def test_nmea():
    d = ais_nmea.Decoder()
    r = d.feed("!AIVDM,1,1,,A,147u?v002EQIaS@R@nrHf7;h0000,0*71", T0)
    assert r[0] == 276779000 and abs(r[2] - 59.879642) < 1e-5 and abs(r[3] - 19.584173) < 1e-5 and r[4] == 14.9, r
    line = "\\s:2573010,c:1787234980*2E\\!AIVDM,1,1,,A,147u?v002EQIaS@R@nrHf7;h0000,0*71"
    assert ais_nmea.tag_time(line) == 1787234980 and d.feed(line, 0)[0] == 276779000
    d.feed("!AIVDM,1,1,,A,H3n3MCTUCBD:@R2<4pnnn00`:23t,0*69", T0)       # message 24 part B: ship type 37
    assert d.types[258006350] == 37
    assert d.feed("$GPGGA,whatever", T0) is None


def rows():
    out = []
    for i in range(60):                       # a cargo ship at 12 kn heading east
        out.append([CLEAN, T0 + 10 * i, 60.0, 25.0 + i * 0.00065, 12.0, 90.0, 90, 70])
    for i in range(20):                       # trusted, then its receiver jumps 300 km and reports 80 kn
        out.append([SPOOF, T0 + 10 * i, 60.2, 26.0 + i * 0.0006, 12.0, 90.0, 90, 70])
    for i in range(20, 60):
        out.append([SPOOF, T0 + 10 * i, 57.7, 32.5, 80.0, 10.0, 90, 70])
    for i in range(60):                       # two plausible ships on one identity, 200 km apart
        lat = 59.5 if i % 2 else 61.3
        out.append([SHARED, T0 + 10 * i, lat, 22.0 + i * 0.0005, 10.0, 90.0, 90, 70])
    return out


def capture(folder):
    os.makedirs(os.path.join(folder, "openwaters"))
    with gzip.open(os.path.join(folder, "openwaters", "positions.jsonl.gz"), "wt", encoding="utf-8") as f:
        for r in rows():
            f.write(json.dumps(r + ["udp:test"]) + "\n")


def test_detect(tmp):
    cap = os.path.join(tmp, "cap")
    capture(cap)
    rec = S.run(cap, feeds=("openwaters", "kystverket"), status={"kystverket": {"status": "no connection"}})
    assert rec["ships"] == 3, rec["ships"]
    assert rec["affected"] == 1, rec["instances"]
    x = rec["instances"][0]
    assert x["were"] == [60.2, 26.0] and x["shown"] == [57.7, 32.5] and x["km"] > 300, x
    assert x["max_sog"] == 80.0 and x["sources"] == ["openwaters"]
    assert rec["sources"]["kystverket"]["status"] == "no connection"
    text = json.dumps(rec)
    for m in (CLEAN, SPOOF, SHARED):
        assert str(m) not in text, "an identity leaked into the window record"
    return rec


def test_site(tmp, rec):
    rel = os.path.join(tmp, "rel")
    os.makedirs(rel)
    w = {"start": "2026-12-02T10:00:00Z", "end": "2026-12-02T10:10:00Z", "minutes": 10, **rec}
    w2 = {**w, "start": "2026-12-02T11:00:00Z", "end": "2026-12-02T11:10:00Z"}
    json.dump({"day": "2026-12-02", "windows": [w, w2]}, open(os.path.join(rel, "2026-12-02.sea.json"), "w"))
    contracts.check("sea-day", {"day": "2026-12-02", "windows": [w, w2]})
    out = sea_site.build(sea_site.load_days(rel), os.path.join(ROOT, "site"))
    assert out["period"]["windows"] == 2 and len(out["by_hour"]) == 2 and out["by_day"][0]["affected"] == 2
    assert len(out["instances"]) == 2 and out["areas"][0]["instances"] == 2
    assert out["shown_to"][0]["lat"] == 57.7 and out["latest"]["start"] == "2026-12-02T11:00:00Z"
    assert {s["id"] for s in out["sources"]} == set(S.FEEDS)
    contracts.check("sea-page", out)
    assert out["by_area_day"] and all(r["day"] == "2026-12-02" and r["hours"] == 2 for r in out["by_area_day"])
    assert sea_site.build([], ROOT) is None


def test_area_feed():
    """One routine sea item per named sea for the newest complete day; land cells and the unfinished day left out."""
    import h3
    import feed_v2
    from datetime import datetime, timezone
    hormuz, inland = h3.latlng_to_cell(26.4, 56.5, 3), h3.latlng_to_cell(46.9, -96.8, 3)
    w = {"start": "2026-12-14T10:00:00Z", "cells": {hormuz: [120, 9], inland: [3, 0]},
         "sources": {"openwaters": {"status": "ok"}, "digitraffic": {"status": "no data"}}, "position_lost": []}
    rows = sea_site.area_days([w, {**w, "start": "2026-12-15T00:00:00Z"}])
    assert [r["day"] for r in rows] == ["2026-12-14", "2026-12-15"] and rows[0]["ship_windows"] == 120
    assert rows[0]["feeds"] == ["openwaters"]
    sea = {"by_area_day": rows, "sources": [{"id": "openwaters", **sea_site.FEEDS["openwaters"]}],
           "baseline": {"rate_per_1000": 0.18}}
    got = []
    feed_v2.sea_items(sea, lambda g, p: got.append((g, p)), "2026-12-15T01:00:00Z",
                      datetime(2026, 12, 15, 1, tzinfo=timezone.utc))
    assert len(got) == 1
    geom, p = got[0]
    assert p["tier"] == "routine" and "baseline_ref" not in p and p["measure"]["value"] == 9
    assert p["measures"]["ship_windows_heard"] == 120 and "OM" in p["countries"]
    assert geom["type"] == "MultiPolygon" and not {"mmsi", "imo"} & set(p)


def test_closed(tmp, rec):
    """aisstream.io shuts down 31 Dec 2026: the job stops running it, the page calls it closed (not failing), its
    earlier windows stay credited, and Open Waters' relayed aisstream rows get the same label."""
    import sea_job
    assert S.closed_feed("aisstream") == "aisstream" and S.closed_feed("aisstream (aisstream-io-terms)") == "aisstream"
    assert S.closed_feed("digitraffic") is None and S.closed_feed("kystverket (NLOD)") is None
    assert not S.is_closed("aisstream", "2026-12-30T23:59:59Z") and S.is_closed("aisstream", "2026-12-31T00:00:00Z")
    t_close = 1798675200                                               # 2026-12-31T00:00:00Z
    assert not S.is_closed("aisstream", t_close - 1) and S.is_closed("aisstream", t_close)
    run, shut = sea_job.open_feeds(list(S.FEEDS), t_close - 60)
    assert "aisstream" in run and not shut
    run, shut = sea_job.open_feeds(list(S.FEEDS), t_close + 60)
    assert "aisstream" not in run and shut == {"aisstream": {"status": "closed 31 Dec 2026"}} and "openwaters" in run
    rel = os.path.join(tmp, "rel-closed")
    os.makedirs(rel)
    src = {**rec["sources"], "aisstream": {"status": "ok", "ships": 5, "affected": 0},
           "openwaters": {"status": "ok", "ships": 3, "by_source": {"aisstream (aisstream-io-terms)": 40, "kystverket (NLOD)": 9}}}
    before = {**rec, "start": "2026-12-30T23:00:00Z", "end": "2026-12-30T23:10:00Z", "minutes": 10, "sources": src}
    after_src = {k: v for k, v in rec["sources"].items() if k != "aisstream"} | {"aisstream": {"status": "closed 31 Dec 2026"}}
    after = {**rec, "start": "2026-12-31T01:00:00Z", "end": "2026-12-31T01:10:00Z", "minutes": 10, "sources": after_src}
    json.dump({"day": "2026-12-30", "windows": [before]}, open(os.path.join(rel, "2026-12-30.sea.json"), "w"))
    json.dump({"day": "2026-12-31", "windows": [after]}, open(os.path.join(rel, "2026-12-31.sea.json"), "w"))
    out = sea_site.build(sea_site.load_days(rel), os.path.join(ROOT, "site"))
    assert out["latest"]["sources"]["aisstream"]["status"] == "closed 31 Dec 2026"
    row = {s["id"]: s for s in out["sources"]}
    assert row["aisstream"]["is_closed"] and row["aisstream"]["closed_label"] == "closed 31 Dec 2026"
    assert row["aisstream"]["windows_with_data"] == 1                  # the earlier window stays credited
    ow = {r["source"]: r for r in row["openwaters"]["relayed"]}
    assert ow["aisstream (aisstream-io-terms)"]["status"] == "closed 31 Dec 2026" and ow["aisstream (aisstream-io-terms)"]["messages"] == 40
    assert "status" not in ow["kystverket (NLOD)"]
    # a window from before the date: aisstream not closed, relayed rows carry the closing time
    out = sea_site.build([{"windows": [before]}], os.path.join(ROOT, "site"))
    row = {s["id"]: s for s in out["sources"]}
    assert not row["aisstream"]["is_closed"] and out["latest"]["sources"]["aisstream"]["status"] == "ok"
    assert "BarentsWatch" in row["kystverket"]["down_note"]            # says why the row can be empty
    assert row["openwaters"]["relayed"][0]["closes"] == "2026-12-31T00:00:00Z"
    # a window where aisstream is missing altogether after the date still reads closed
    gone = {**after, "sources": {k: v for k, v in after_src.items() if k != "aisstream"}}
    out = sea_site.build([{"windows": [gone]}], os.path.join(ROOT, "site"))
    assert out["latest"]["sources"]["aisstream"]["status"] == "closed 31 Dec 2026"


def test_licence(tmp, rec):
    """Open Waters' relayed messages count only when their licence is on the allow-list; the rest (AISHub's) are
    counted by source as dropped, never written, and the Sea page lists them as left out."""
    import asyncio, types
    assert OW.allowed({"license": "CC0-1.0"}) and OW.allowed({"license": "ODbL-1.0"})
    assert OW.allowed({"license": "aisstream-io-terms"}) and OW.allowed({"license": " cc0 "})
    assert not OW.allowed({"license": "aishub-terms"}) and not OW.allowed({}) and not OW.allowed({"license": "CC-BY-NC"})

    def ev(mmsi, src, lic):
        return json.dumps({"type": "event", "msg_type": "PositionReport", "mmsi": mmsi, "lat": 60.0, "lon": 25.0,
                           "time": "2026-12-03T04:14:00", "source": src, "license": lic,
                           "message": {"Sog": 10.0, "Cog": 90.0, "TrueHeading": 90}})
    frames = [json.dumps({"type": "welcome", "limits": {}}), ev(1, "udp:x", "CC0-1.0"), ev(2, "aishub", "aishub-terms"),
              ev(3, "aisstream", "aisstream-io-terms"), ev(4, "aishub", "aishub-terms")]

    class WS:
        async def __aenter__(self):
            return self
        async def __aexit__(self, *a):
            return False
        async def send(self, m):
            pass
        async def recv(self):
            if not frames:
                await asyncio.sleep(0.05)
                raise asyncio.TimeoutError
            return frames.pop(0)
    sys.modules["websockets"] = types.SimpleNamespace(connect=lambda *a, **k: WS())
    st = {"connections": 0, "events": 0, "positions": 0, "by_source": {}, "dropped": 0, "dropped_by_source": {},
          "errors": []}
    out = []

    class F:
        def write(self, line):
            out.append(json.loads(line))
    asyncio.run(OW._one([[59.0, 24.0, 61.0, 26.0]], __import__("time").time() + 0.5, F(), st, {}))
    del sys.modules["websockets"]
    assert st["events"] == 4 and st["dropped"] == 2 and st["positions"] == 2, st
    assert st["dropped_by_source"] == {"aishub (aishub-terms)": 2}
    assert set(st["by_source"]) == {"udp:x (CC0-1.0)", "aisstream (aisstream-io-terms)"}
    assert sorted(r[0] for r in out) == [1, 3] and all(r[8] != "aishub" for r in out)
    src = {**rec["sources"], "openwaters": {"status": "ok", "ships": 2, "by_source": st["by_source"],
                                            "dropped_by_source": st["dropped_by_source"]}}
    w = {**rec, "start": "2026-12-03T04:14:00Z", "end": "2026-12-03T04:24:00Z", "minutes": 10, "sources": src}
    page = sea_site.build([{"windows": [w]}], os.path.join(ROOT, "site"))
    row = {s["id"]: s for s in page["sources"]}["openwaters"]
    assert row["left_out"] == [{"source": "aishub (aishub-terms)", "messages": 2}]
    assert "aishub (aishub-terms)" not in {r["source"] for r in row["relayed"]}


def test_pack():
    boxes = [("a", [54.0, 19.0, 55.6, 23.0]), ("fi", [58.5, 24.0, 60.5, 32.0]), ("b", [32.0, 32.0, 36.0, 36.5]),
             ("c", [40.0, 41.0, 43.5, 49.0]), ("d", [24.0, 56.0, 27.0, 60.0])]
    g = OW.pack(boxes)
    flat = [b for grp in g for b in grp]
    assert [58.5, 24.0, 60.5, 32.0] not in flat, "Finnish waters are read from Digitraffic directly"
    assert len(g) == 2 and all(sum((b[2] - b[0]) * (b[3] - b[1]) for b in grp) <= OW.AREA_CAP for grp in g)


def write_cap(folder, rs):
    os.makedirs(os.path.join(folder, "openwaters"))
    with gzip.open(os.path.join(folder, "openwaters", "positions.jsonl.gz"), "wt", encoding="utf-8") as f:
        for r in rs:
            f.write(json.dumps(r + ["udp:test"]) + "\n")


def run_rows(tmp, name, rs):
    cap = os.path.join(tmp, name)
    write_cap(cap, rs)
    rec = S.run(cap, feeds=("openwaters",))
    text = json.dumps(rec)
    for m in {r[0] for r in rs}:
        assert str(m) not in text, "an identity leaked into the window record"
    return rec


def test_stale(tmp):
    """S2: a moving ship's rebroadcast tuples are dropped and it is not an instance; a ship at 0.3 kn repeating its
    fix is kept and counted as frozen; exact duplicates are still removed by tidy."""
    m, slow = 230000010, 230000011
    rs = [[m, T0 + 10 * i, 60.0, 25.0 + i * 0.00065, 12.0, 90.0, 90, 70] for i in range(60)]
    rs += [[m, T0 + 10 * i + 5, 60.0, 25.0 + (i - 30) * 0.00065, 12.0, 90.0, 90, 70] for i in range(30, 40)]
    rs += [[slow, T0 + 10 * i, 60.1, 25.5, 0.3, 45.0, 45, 70] for i in range(30)]
    rs += [[slow, T0, 60.1, 25.5, 0.3, 45.0, 45, 70]]                  # an exact duplicate (time and position)
    rec = run_rows(tmp, "cap-stale", rs)
    src = rec["sources"]["openwaters"]
    assert src["stale_dropped"] == 10 and src["frozen"] == 1, src
    assert src["positions"] == 60 + 30, src
    assert rec["affected"] == 0 and rec["coherent"] == [], rec["instances"]
    assert S.RULES_VERSION.startswith("sea-1.1")
    cap = os.path.join(tmp, "cap-stale")
    old = S.run(cap, feeds=("openwaters",), rules="sea-1.0")             # sea-1.0 stays reproducible
    assert old["rules_version"].startswith("sea-1.0") and old["sources"]["openwaters"]["positions"] == 100
    assert "stale_dropped" not in old["sources"]["openwaters"] and "coherent" not in old


def jumpers(base, n, to, spread=0.02):
    """n ships at sea whose receivers jump to points near `to` and report 80 kn."""
    rs = []
    for k in range(n):
        m = base + k
        for i in range(20):
            rs.append([m, T0 + 10 * i, 59.0 + 0.2 * k, 20.0 + i * 0.0006, 12.0, 90.0, 90, 70])
        for i in range(20, 60):
            rs.append([m, T0 + 10 * i, to[0] + spread * k + 0.0001 * i, to[1] + 0.0001 * i, 80.0, 10.0, 90, 70])
    return rs


def test_coherent(tmp):
    """S1: five ships put at one point form one coherent group; five unrelated spikes do not; four ships moored
    within 50 m with none flagged do not; one ship circling with heading following course does not."""
    rec = run_rows(tmp, "cap-together", jumpers(230000100, 5, (57.7, 32.5)))
    assert rec["affected"] == 5, rec["instances"]
    assert len(rec["coherent"]) == 1 and rec["coherent"][0]["ships"] == 5 and rec["coherent"][0]["instances"] == 5, rec["coherent"]
    assert "shown position" in rec["coherent"][0]["tests"] and rec["coherent"][0]["id"] == "g1"
    assert all(x["coherent"] and x["group"] == "g1" for x in rec["instances"])
    rs = []
    for k, to in enumerate([(57.7, 32.5), (55.0, 15.0), (63.0, 21.0), (54.5, 10.5), (65.5, 35.0)]):
        rs += jumpers(230000200 + 10 * k, 1, to)
    rec = run_rows(tmp, "cap-apart", rs)
    assert rec["affected"] == 5 and rec["coherent"] == [], rec["coherent"]
    assert not any(x["coherent"] for x in rec["instances"]) and all(x["group"] is None for x in rec["instances"])
    rs = [[230000300 + k, T0 + 10 * i, 60.1 + 0.0001 * k, 24.9, 0.0, 360.0, 511, 70] for k in range(4) for i in range(30)]
    rs += [[230000400, T0 + 10 * i, 60.3 + 0.004 * math.sin(i / 6), 24.5 + 0.008 * math.cos(i / 6), 6.0,
            (90 - math.degrees(i / 6)) % 360, int((90 - math.degrees(i / 6)) % 360), 30] for i in range(60)]
    rec = run_rows(tmp, "cap-harbour", rs)
    assert rec["affected"] == 0 and rec["coherent"] == [], rec


def circlers(base, n, centre, moved):
    """n ships circling one centre (about 600 m radius, 3 turns in 6 minutes), course following the circle."""
    rs = []
    for k in range(n):
        for i in range(120):
            a = i * math.pi / 20 + k
            rs.append([base + k, T0 + moved + 3 * i, centre[0] + 0.0054 * math.cos(a),
                       centre[1] + 0.0054 * math.sin(a) / math.cos(math.radians(centre[0])), 60.0,
                       (math.degrees(a) + 90) % 360, 90, 70])
    return rs


def test_circle_unit():
    """S1 circle test: two ships round one centre form a group far from Finland (across the date line too); one ship,
    or two ships round centres 20 km apart, do not."""
    for centre in ((-33.0, 18.0), (10.0, 179.999)):
        L, meta = S.arrays(circlers(230000600, 2, centre, 0))
        L["lon"] = (L["lon"] + 180) % 360 - 180
        assert S.circles(L, meta) == [{230000600, 230000601}], centre
    assert S.circles(*S.arrays(circlers(230000600, 1, (-33.0, 18.0), 0))) == []
    rs = circlers(230000600, 1, (-33.0, 18.0), 0) + circlers(230000601, 1, (-33.2, 18.0), 0)
    assert S.circles(*S.arrays(rs)) == []


def test_cluster_unit():
    """S1 cluster test: four ships within 50 m in one bin, two flagged, form one cluster; one flagged is not enough."""
    import numpy as np
    n = 4
    L = {"mmsi": np.array([230000500 + k for k in range(n)], dtype=np.int64), "time": np.full(n, T0, dtype=np.int64),
         "lat": np.array([60.0, 60.0001, 60.0002, 60.0001]), "lon": np.array([25.0, 25.0001, 25.0, 25.0002])}
    assert S.clusters(L, np.array([True, True, False, False])) == [set(int(x) for x in L["mmsi"])]
    assert S.clusters(L, np.array([True, False, False, False])) == []


def sailing(base, n, lat0, lon0, silent=(), quiet=None, lost=None):
    """n ships at 12 kn heading east, reporting every 10 s for 10 minutes, 0.01 degree of latitude apart. Ships whose
    index is in `silent` send nothing between seconds quiet[0] and quiet[1]; those in `lost` send 91/181 then."""
    rs = []
    for k in range(n):
        for i in range(60):
            t = 10 * i
            if quiet and quiet[0] < t < quiet[1] and k in silent:
                if lost and k in lost:
                    rs.append([base + k, T0 + t, 91.0, 181.0, 12.0, 90.0, 90, 70])
                continue
            rs.append([base + k, T0 + t, lat0 + 0.01 * k, lon0 + i * 0.00065, 12.0, 90.0, 90, 70])
    return rs


def test_outages(tmp):
    """S3: five ships within 10 km silent for 5 minutes while 50 others keep reporting form one jamming-consistent
    group; the same five silent while the whole feed stops form none and the feed gap is listed; with the other ships
    all over ALIVE_KM away they form none; one ship silent alone is a per-ship count only; 91/181 reports and silences from different ships in one area combine into one group."""
    quiet = (200, 500)
    others = sailing(230001000, 50, 59.5, 24.0)                       # 60-90 km away, outside the group's 10 km
    rec = run_rows(tmp, "cap-jam", sailing(230000700, 5, 60.0, 25.0, range(5), quiet) + others)
    src = rec["sources"]["openwaters"]
    assert len(rec["outages"]) == 1, rec["outages"]
    o = rec["outages"][0]
    assert o["id"] == "o1" and o["ships"] == 5 and o["share"] == 1.0 and o["alive_ships"] >= S.ALIVE_MIN, o
    assert o["longest_gap_s"] == 300 and o["sources"] == ["openwaters"] and src["outage_ships"] == 5, (o, src)
    assert src["feed_gaps"]["n"] == 0 and rec["affected"] == 0 and o["silence_only"] is True, src
    rs = [r for r in sailing(230000700, 5, 60.0, 25.0) + others if not quiet[0] < r[1] - T0 < quiet[1]]
    rec = run_rows(tmp, "cap-feed-down", rs)
    src = rec["sources"]["openwaters"]
    assert rec["outages"] == [] and src["feed_gaps"]["n"] == 1 and src["feed_gaps"]["longest_s"] == 300, src
    rec = run_rows(tmp, "cap-one", sailing(230000700, 5, 60.0, 25.0, {2}, quiet) + others)
    assert rec["outages"] == [] and rec["sources"]["openwaters"]["outage_ships"] == 1, rec["sources"]
    rec = run_rows(tmp, "cap-mixed", sailing(230000700, 5, 60.0, 25.0, range(5), quiet, lost={0, 1}) + others)
    assert len(rec["outages"]) == 1 and rec["outages"][0]["ships"] == 5 and rec["outages"][0]["lost_ships"] == 2, rec["outages"]
    assert rec["outages"][0]["silence_only"] is False
    assert len(rec["position_lost"]) == 2
    far = sailing(230001000, 50, 58.0, 21.0)                          # others over ALIVE_KM away: not proof
    rec = run_rows(tmp, "cap-remote", sailing(230000700, 5, 60.0, 25.0, range(5), quiet) + far)
    assert rec["outages"] == [], rec["outages"]
    cap = os.path.join(tmp, "cap-jam")
    old = S.run(cap, feeds=("openwaters",), rules="sea-1.0")
    assert "outages" not in old and "outage_ships" not in old["sources"]["openwaters"]


def two_tracks(m, true, off, off_sog=12.0, k=0):
    """One identity sending a true track and, 5 s after each report, a second smooth track starting at `off`."""
    rs = []
    for i in range(60):
        rs.append([m, T0 + 10 * i, true[0] + 0.2 * k, true[1] + i * 0.00065, 12.0, 90.0, 90, 70])
        rs.append([m, T0 + 10 * i + 5, off[0] + 0.0001 * i, off[1] + 0.0001 * i, off_sog, 10.0 if off_sog > 50 else 90.0, 90, 70])
    return rs


def test_duplication(tmp):
    """S4: one identity with two smooth tracks 50 km apart in the same minutes is duplication, not an instance; one
    identity whose second track is displaced and fast, alone, is duplication too (it counted under sea-1.0); two
    identities each with an overlapping off-track sub-track at one displaced point are kept and grouped."""
    rec = run_rows(tmp, "cap-dup", two_tracks(230000800, (60.0, 25.0), (60.45, 25.0)))
    src = rec["sources"]["openwaters"]
    assert src["duplicated"] == 1 and rec["affected"] == 0, (src, rec["instances"])
    rec = run_rows(tmp, "cap-dup-fast", two_tracks(230000801, (60.0, 25.0), (57.7, 32.5), 80.0))
    assert rec["sources"]["openwaters"]["duplicated"] == 1 and rec["affected"] == 0, rec
    old = S.run(os.path.join(tmp, "cap-dup-fast"), feeds=("openwaters",), rules="sea-1.0")
    assert old["affected"] == 1 and "duplicated" not in old["sources"]["openwaters"], old
    rs = two_tracks(230000810, (60.0, 25.0), (57.7, 32.5), 80.0) + two_tracks(230000811, (60.0, 25.0), (57.7, 32.5), 80.0, k=1)
    rec = run_rows(tmp, "cap-dup-pair", rs)
    assert rec["affected"] == 2 and rec["sources"]["openwaters"]["duplicated"] == 0, rec
    assert len(rec["coherent"]) == 1 and "shared duplication" in rec["coherent"][0]["tests"], rec["coherent"]
    assert all(x["coherent"] for x in rec["instances"])
    st = S.subtracks([T0 + 10 * i for i in range(30)], [60.0] * 30, [25.0 + 0.00065 * i for i in range(30)])
    assert len(st) == 1 and st[0][0] == T0 and st[0][1] == T0 + 290


def test_lone_speed(tmp):
    """3 Dec ground-truth fixes: one report at the 102.2 kn code with no jump is not an instance (it was under sea-1.0);
    a tug at the code all window (60 reports) stays one; ships looping at 12 kn for two hours, heading following
    course, give none."""
    m, tug = 230000900, 230000901
    rs = [[m, T0 + 10 * i, 50.9, -1.4 + i * 0.00065, 102.2 if i == 30 else 12.0, 90.0, 90, 70] for i in range(60)]
    rs += [[tug, T0 + 10 * i, 60.44, 27.98 + i * 0.0001, 102.2, 90.0, 90, 52] for i in range(60)]
    rec = run_rows(tmp, "cap-lone", rs)
    assert rec["affected"] == 1, rec["instances"]
    old = S.run(os.path.join(tmp, "cap-lone"), feeds=("openwaters",), rules="sea-1.0")
    assert old["affected"] == 2, old["instances"]
    rs = []
    for k in range(3):                                    # a convoy looping a 2 km circle at 12 kn for two hours
        for i in range(720):
            a = i * 10 * 12 * 0.5144 / 2000 + k * 0.3
            rs.append([230000950 + k, T0 + 10 * i, 60.0 + 0.018 * math.cos(a),
                       24.0 + 0.036 * math.sin(a), 12.0, (math.degrees(a) + 90) % 360, int((math.degrees(a) + 90) % 360), 70])
    rec = run_rows(tmp, "cap-convoy", rs)
    assert rec["affected"] == 0 and rec["coherent"] == [] and rec["outages"] == [], rec


def test_targets(tmp):
    """S5: 20 targets appearing at once at random positions with the 102.2 kn code are all marked uncorroborated; ships
    heard from the window's start are not; targets appearing together in one area are counted as a burst."""
    rng = __import__("random").Random(1)
    tug = 230001100
    rs = [[tug, T0 + 10 * i, 60.44, 27.98 + i * 0.0001, 102.2, 90.0, 90, 52] for i in range(60)]
    for k in range(20):
        la, lo = rng.uniform(-50, 60), rng.uniform(-170, 170)
        rs += [[230001200 + k, T0 + 300 + 10 * i, la, lo + i * 0.0001, 102.2, 90.0, 90, 70] for i in range(5)]
    rec = run_rows(tmp, "cap-inject", rs)
    assert rec["affected"] == 21, rec["affected"]
    assert sum(x["uncorroborated"] for x in rec["instances"]) == 20, rec["instances"]
    assert rec["bursts"] == {}, rec["bursts"]
    rs = rs[:60] + [[230001300 + k, T0 + 300 + 10 * i, 50.9, -1.4 + k * 0.001 + i * 0.0001, 102.2, 90.0, 90, 70]
                    for k in range(6) for i in range(5)]
    rec = run_rows(tmp, "cap-burst", rs)
    assert list(rec["bursts"].values()) == [6], rec["bursts"]
    old = S.run(os.path.join(tmp, "cap-burst"), feeds=("openwaters",), rules="sea-1.0")
    assert "bursts" not in old and "uncorroborated" not in old["instances"][0]


def test_nofix(tmp):
    """The window's no-fix counts: UTC second 62/63 rows and ships by area, counts only, no identities."""
    import sea_job
    import pyarrow as pa, pyarrow.parquet as pq
    cap = os.path.join(tmp, "cap-nofix")
    assert sea_job.nofix(cap) is None
    day = os.path.join(cap, "digitraffic", "2026-12-04")
    os.makedirs(day)
    rows = [(230000001, 63, 60.0, 29.0, 1), (230000001, 63, 60.0, 29.0, 2), (230000002, 62, 59.5, 32.0, 1),
            (230000003, 15, 60.2, 24.0, 1), (230000004, 30, 55.0, 15.0, 1), (230000005, 60, 57.0, 12.0, 2),
            (230000006, 62, 57.5, 23.5, 1), (230000003, 15, 60.2, 24.0, 1)]   # Gulf of Riga; a repeated row
    cols = list(zip(*rows))
    pq.write_table(pa.table({"mmsi": pa.array(cols[0], pa.int32()), "utc_second": pa.array(cols[1], pa.int8()),
                             "t_ext_ms": pa.array([0] * 8, pa.int64()), "lat": cols[2], "lon": cols[3],
                             "posAcc": [False] * 8, "raim": [False] * 8, "rx_ms": pa.array(cols[4], pa.int64())}),
                   os.path.join(day, "fixflags.parquet"))
    n = sea_job.nofix(cap)
    assert n["polls"] == 2
    g, e, q = (n["areas"][k] for k in ("gulf_of_finland", "eastern_gulf", "elsewhere"))
    assert (g["rows"], g["flagged"], g["s62"], g["s63"], g["ships"], g["ships_flagged"]) == (4, 3, 1, 2, 3, 2)
    assert (e["rows"], e["flagged"], e["ships_flagged"]) == (3, 3, 2)
    assert (q["rows"], q["flagged"], q["ships"]) == (3, 1, 3)       # Riga is outside the Gulf of Finland; the repeat counts once
    assert "230000001" not in json.dumps(n)
    assert "rest_failures" not in n                            # no collector status: nothing claimed
    st = os.path.join(cap, "digitraffic", "status.json")
    json.dump({"counts": {"rest_polls": 2, "rest_failures": 1}}, open(st, "w", encoding="utf-8"))
    n = sea_job.nofix(cap)
    assert (n["polls"], n["rest_tried"], n["rest_failures"]) == (2, 3, 1)
    empty = os.path.join(tmp, "cap-nofix-failed", "digitraffic")    # every poll failed: not a quiet window
    os.makedirs(empty)
    json.dump({"counts": {"rest_polls": 0, "rest_failures": 2}}, open(os.path.join(empty, "status.json"), "w", encoding="utf-8"))
    n = sea_job.nofix(os.path.dirname(empty))
    assert n["polls"] == 0 and n["rest_failures"] == 2 and n["areas"] == {}, n


def test_get_day():
    """NF-E1: only a real 404 starts a new day; a timeout, a 5xx or a 404 for a listed asset never does."""
    import io as _io, urllib.error
    import sea_job

    def http(code):
        def f():
            raise urllib.error.HTTPError("u", code, "x", {}, None)
        return f

    def ok(doc):
        return lambda: _io.BytesIO(json.dumps(doc).encode())

    def boom():
        raise TimeoutError("timed out")

    kw = dict(tries=2, wait=0)
    assert sea_job.get_day("t", "d", opener=ok({"windows": [1]}), **kw) == {"windows": [1]}
    assert sea_job.get_day("t", "d", opener=http(404), lister=lambda t, n: False, **kw) is None
    for opener, lister in ((http(404), lambda t, n: True), (http(404), lambda t, n: None), (http(502), None),
                           (boom, None), (lambda: _io.BytesIO(b'{"windows": ['), None)):
        try:
            sea_job.get_day("t", "d", opener=opener, lister=lister or (lambda t, n: False), **kw)
        except sea_job.DayUnreadable:
            continue
        raise AssertionError("get_day returned instead of refusing")
    calls = []

    def flaky():                                               # one timeout, then the file
        calls.append(1)
        if len(calls) == 1:
            raise TimeoutError("timed out")
        return _io.BytesIO(b'{"windows": [2]}')
    assert sea_job.get_day("t", "d", opener=flaky, **kw) == {"windows": [2]}


def test_publish_refuses(tmp):
    """NF-E1: publish() uploads nothing when the day file can't be read."""
    import sea_job
    seen, real_get, real_gh = [], sea_job.get_day, sea_job.gh

    def unreadable(tag, name):
        raise sea_job.DayUnreadable("HTTP 502")
    sea_job.get_day, sea_job.gh = unreadable, lambda *a, **k: seen.append(a)
    try:
        sea_job.publish({"start": "2026-12-09T10:00:00Z"}, tmp, upload=True)
    except sea_job.DayUnreadable:
        pass
    else:
        raise AssertionError("publish went ahead")
    finally:
        sea_job.get_day, sea_job.gh = real_get, real_gh
    assert seen == [], seen


def main():
    tmp = tempfile.mkdtemp()
    try:
        test_nmea()
        rec = test_detect(tmp)
        test_site(tmp, rec)
        test_area_feed()
        test_closed(tmp, rec)
        test_pack()
        test_licence(tmp, rec)
        test_stale(tmp)
        test_coherent(tmp)
        test_cluster_unit()
        test_circle_unit()
        test_outages(tmp)
        test_duplication(tmp)
        test_lone_speed(tmp)
        test_targets(tmp)
        test_nofix(tmp)
        test_get_day()
        test_publish_refuses(tmp)
        print("test_sea: ok")
    finally:
        shutil.rmtree(tmp)


if __name__ == "__main__":
    main()
