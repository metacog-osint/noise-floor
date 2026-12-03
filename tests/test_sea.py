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
        test_pack()
        print("test_sea: ok")
    finally:
        shutil.rmtree(tmp)


if __name__ == "__main__":
    main()
