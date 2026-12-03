"""Offline tests for the Sea page (tools/sea_ais.py, tools/sea_site.py, collectors/ais_nmea.py,
collectors/openwaters_ais.py) on synthetic data: no network, no land mask download. Plain script, as CI runs it.
Covers the NMEA decoder, a spoofed ship found and a clean ship not, a shared identity left out, identities never in
the output, the window record and the site file built from day files."""
import gzip, json, os, shutil, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.join(ROOT, "collectors"))
import ais_nmea  # noqa: E402
import openwaters_ais as OW  # noqa: E402
import sea_ais as S  # noqa: E402
import sea_site  # noqa: E402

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
    out = sea_site.build(sea_site.load_days(rel), os.path.join(ROOT, "site"))
    assert out["period"]["windows"] == 2 and len(out["by_hour"]) == 2 and out["by_day"][0]["affected"] == 2
    assert len(out["instances"]) == 2 and out["areas"][0]["instances"] == 2
    assert out["shown_to"][0]["lat"] == 57.7 and out["latest"]["start"] == "2026-12-02T11:00:00Z"
    assert {s["id"] for s in out["sources"]} == set(S.FEEDS)
    assert sea_site.build([], ROOT) is None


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


def test_pack():
    boxes = [("a", [54.0, 19.0, 55.6, 23.0]), ("fi", [58.5, 24.0, 60.5, 32.0]), ("b", [32.0, 32.0, 36.0, 36.5]),
             ("c", [40.0, 41.0, 43.5, 49.0]), ("d", [24.0, 56.0, 27.0, 60.0])]
    g = OW.pack(boxes)
    flat = [b for grp in g for b in grp]
    assert [58.5, 24.0, 60.5, 32.0] not in flat, "Finnish waters are read from Digitraffic directly"
    assert len(g) == 2 and all(sum((b[2] - b[0]) * (b[3] - b[1]) for b in grp) <= OW.AREA_CAP for grp in g)


def main():
    tmp = tempfile.mkdtemp()
    try:
        test_nmea()
        rec = test_detect(tmp)
        test_site(tmp, rec)
        test_closed(tmp, rec)
        test_pack()
        print("test_sea: ok")
    finally:
        shutil.rmtree(tmp)


if __name__ == "__main__":
    main()
