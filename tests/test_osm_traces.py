"""Offline tests for tools/osm_traces.py. Every trace here is invented. No network.
Run as a plain script: python tests/test_osm_traces.py"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import osm_traces as O  # noqa: E402

BOX = O.AREAS["amman"]["box"]
POINT = (31.7171, 35.9994)
ELSEWHERE = (31.7300, 36.0100)


def seg(day, hour, at=POINT, n=8, step=0.00001, drift=0.0, times=True):
    """One trkseg: n points a second apart near `at`. `drift` moves each point on, to make a drive through the box."""
    pts = []
    for i in range(n):
        t = f"<time>{day}T{hour:02d}:00:{i:02d}Z</time>" if times else ""
        pts.append(f'<trkpt lat="{at[0] + i * (step + drift):.6f}" lon="{at[1] + i * drift:.6f}">{t}</trkpt>')
    return "<trkseg>" + "".join(pts) + "</trkseg>"


def trk(segs, user=None, name="Morning ride"):
    head = (f"<name>{name}</name><desc>secret words</desc><url>https://api.openstreetmap.org/user/{user}/traces/4242</url>"
            if user else "")
    return "<trk>" + head + "".join(segs) + "</trk>"


def page(trks):
    return ('<?xml version="1.0" encoding="UTF-8"?><gpx version="1.0" creator="OpenStreetMap.org" '
            'xmlns="http://www.topografix.com/GPX/1/0">' + "".join(trks) + "</gpx>").encode("utf-8")


def history():
    """Six days with still traces at the point from three named people and one unnamed, one day with two people
    there, a duplicate upload, a drive through the box, a wait somewhere else, and points without a time."""
    t = []
    for i, d in enumerate(["2024-09-01", "2024-09-02", "2024-09-03", "2024-09-05", "2024-09-06"]):
        t.append(trk([seg(d, 7 + i)], user=["anna", "boris", "chen"][i % 3]))
    t.append(trk([seg("2024-09-05", 20)], user="chen"))                  # a second person on 5 September
    t.append(trk([seg("2024-09-08", 3)]))                                # no user name
    t.append(trk([seg("2024-09-01", 7)], user="anna", name="copy"))      # the same upload again
    t.append(trk([seg("2024-09-02", 9, n=40, drift=0.001)], user="dana"))   # a drive
    t.append(trk([seg("2023-05-01", 9, at=ELSEWHERE)], user="dana"))     # waiting elsewhere, before any false point
    t.append(trk([seg("2024-09-09", 9, n=3)], user="erik"))              # too short to count
    t.append(trk([seg("2024-09-09", 1, times=False)]))
    return t


def test_page_totals_carry_no_names():
    total, untimed, segs = O.parse_page(page(history()), BOX, "salt")
    assert total == 8 * 10 + 40 + 3 and untimed == 8 and len(segs) == 11
    text = json.dumps(segs)
    for word in ("anna", "boris", "chen", "dana", "erik", "Morning", "secret", "4242", "copy"):
        assert word not in text, word
    assert segs[0][0] != O.parse_page(page(history()), BOX, "other salt")[2][0][0], "the salt changes every hash"
    drive = next(s for s in segs if s[3] > 8)
    assert drive[6] < 0.9 and 8 < drive[3] < 40, "the drive leaves the box and is cut to it"
    still = segs[0]
    assert still[6] == 1.0 and abs(still[4] - POINT[0]) < 0.001 and still[7] == ["2024-09-01T07"]


def test_refusals():
    for bad in (b"<html><body>blocked</body></html>", b"<osm><error>too many</error></osm>"):
        try:
            O.parse_page(bad, BOX, "s")
            raise AssertionError("anything but a GPX page is a refusal")
        except O.Refused:
            pass


def summary(trks):
    total, untimed, segs = O.parse_page(page(trks), BOX, "salt")
    return O.summarise("amman", segs, 1, total, untimed, False, "2026-12-31T00:00:00Z")


def test_rule():
    s = summary(history())
    p = s["shared_point"]
    assert p and O.metres((p["lat"], p["lon"]), POINT) < 30 and (p["days"], p["uploaders"]) == (6, 4)
    assert s["duplicates_dropped"] == 1 and s["segments"] == 10 and s["segments_counted"] == 9
    d = s["days"]
    assert d["2024-09-01"] == {"at_point": 1, "elsewhere": 0, "uploaders_at_point": 1, "hours_at_point": [7]}
    assert d["2024-09-05"]["uploaders_at_point"] == 2 and d["2024-09-05"]["hours_at_point"] == [10, 20]
    assert d["2024-09-02"] == {"at_point": 1, "elsewhere": 1, "uploaders_at_point": 1, "hours_at_point": [8]}
    assert d["2023-05-01"] == {"at_point": 0, "elsewhere": 1, "uploaders_at_point": 0, "hours_at_point": []}
    assert "2024-09-09" not in d, "a day with no counted segment has no entry"
    text = json.dumps(s)
    assert "salt" not in text and all(len(x) != 10 or not x.isalnum() for x in text.split('"') if x.islower())
    R = {r["time"]: r for r in O.records([s])}
    assert (R["2024-09-05"]["state"], R["2024-09-05"]["devices"], R["2024-09-05"]["value"]) == ("spoofed", 2, 2)
    assert (R["2024-09-01"]["state"], R["2024-09-01"]["reason"]) == ("lead", "one_device")
    assert (R["2023-05-01"]["state"], R["2023-05-01"]["value"]) == ("not_seen", 0)
    assert set(R["2024-09-01"]) == {"source", "cell", "place", "time", "measure", "value", "normal", "devices", "state",
                                    "reason", "rule", "licence"}
    assert R["2024-09-01"]["cell"] == O.h3.latlng_to_cell(*POINT, 4) and "OpenStreetMap contributors" in O.CREDIT


def test_no_shared_point_without_days_and_people():
    few = [trk([seg(d, 7)], user="anna") for d in ("2024-09-01", "2024-09-02", "2024-09-03", "2024-09-04", "2024-09-05")]
    s = summary(few)
    assert s["shared_point"] is None, "one person waiting in one place on five days is not a shared point"
    assert all(v["at_point"] == 0 and v["elsewhere"] == 1 for v in s["days"].values())
    s = summary([trk([seg("2024-09-01", h)], user=u) for h, u in ((1, "a"), (2, "b"), (3, "c"), (4, "d"))])
    assert s["shared_point"] is None, "four people on one day are not enough days"
    assert summary([])["days"] == {} and summary([])["shared_point"] is None


def test_read_once_and_stop_on_refusal():
    with tempfile.TemporaryDirectory() as d:
        asked, slept = [], []
        full = page([trk([seg("2024-09-01", 7, n=O.PAGE_POINTS)], user="anna")])
        pages = [full, page(history())]

        def get(url):
            asked.append(url)
            return pages[len(asked) - 1]

        s = O.read_area("amman", d, get=get, sleep=slept.append, log=lambda m: None)
        assert s["pages"] == 2 and not s["truncated"] and slept == [O.PAUSE_S]
        assert asked[0].endswith("bbox=35.96,31.69,36.03,31.75&page=0") and asked[1].endswith("page=1")
        assert os.listdir(d) == ["amman.osm-traces.json"], "the working file is removed"
        assert O.read_area("amman", d, get=get, sleep=slept.append, log=lambda m: None) is None and len(asked) == 2
        out = os.path.join(d, "r.jsonl")
        assert O.main(["records", "--data", d, "--out", out]) == 0 and len(open(out).read().splitlines()) == len(s["days"])

    with tempfile.TemporaryDirectory() as d:
        calls = []

        def refuse(url):
            calls.append(url)
            if len(calls) == 2:
                raise O.Refused("status 429")
            return full

        try:
            O.read_area("beirut", d, get=refuse, sleep=lambda s: None, log=lambda m: None)
            raise AssertionError("a refusal must stop the run")
        except O.Refused:
            pass
        assert len(calls) == 2 and os.listdir(d) == ["beirut.working.json"]
        work = open(os.path.join(d, "beirut.working.json"), encoding="utf-8").read()
        assert "anna" not in work and '"pages":1' in work
        # A later run goes on from the page after the last one read, and a page cap marks the area as cut short.
        s = O.read_area("beirut", d, get=lambda u: calls.append(u) or full, sleep=lambda s: None, max_pages=3,
                        log=lambda m: None)
        assert [u[-6:] for u in calls[2:]] == ["page=1", "page=2"] and s["truncated"] and s["pages"] == 3


def test_boxes_are_small():
    for a in O.AREAS.values():
        w, s, e, n = a["box"]
        assert 0 < (e - w) * (n - s) <= 0.005, "far below the API's 0.25 square degree limit"


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
            print("ok", name)
