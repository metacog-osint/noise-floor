"""HF as observed on the NCDXF/IARU beacons (tools/swx_beacons.py): the day file reader, the usual range and the block.
Every receiver here is made up (RX01, RX02, ...); the day files are built in memory in the Reverse Beacon Network's
CSV layout. Run as a plain script: python tests/test_swx_beacons.py"""
import io
import json
import os
import sys
import tempfile
import zipfile
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import swx_beacons as B  # noqa: E402
import swx_hf as H  # noqa: E402
import fetch_release_files as F  # noqa: E402

UTC = timezone.utc
HEAD = "callsign,de_pfx,de_cont,freq,band,dx,dx_pfx,dx_cont,mode,db,date,speed,tx_mode"
DAY = "2026-12-10"


def spot(rx, pfx, khz, dx, hms, mode="NCDXF B", day=DAY):
    return f"{rx},{pfx},XX,{khz},20m,{dx},XX,XX,{mode},10,{day} {hms},22,CW"


def filler(n=1000):
    """Ordinary spots (not beacons), so the file passes for a whole day's."""
    return [spot(f"RX{50 + i % 5:02d}", "DL", "7010.0", "N0CALL", f"{i % 24:02d}:10:00", "CQ") for i in range(n)]


def day_zip(lines, day=DAY):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(day.replace("-", "") + ".csv", "\n".join([HEAD] + lines) + "\n")
    return buf.getvalue()


def row(d, mhz, a, b):
    return [r for r in d["rows"] if (r["mhz"], r["from"], r["to"]) == (mhz, a, b)][0]


def test_tables():
    beacon, prefix, places = B.tables()
    assert len(beacon) == 18 and sorted(n for n, _ in beacon.values()) == list(range(18))
    want = {"4U1UN": "na", "VE8AT": "na", "W6WX": "na", "KH6RS": "oc", "ZL6B": "oc", "VK6RBP": "oc", "JA2IGY": "ea", "RR9O": "as_n",
            "VR2B": "ea", "4S7B": "me", "ZS6DN": "af", "5Z4B": "af", "4X6TU": "me", "OH2B": "eu", "CS3B": "af", "LU4AA": "sa",
            "OA4B": "sa", "YV5B": "sa"}
    assert dict((c, r) for c, (_, r) in beacon.items()) == want
    assert sum(len(v) for v in places.values()) == 18 and set(places) == set(r[0] for r in H.REGIONS)
    assert all(prefix.values()), [p for p, r in prefix.items() if not r]          # every listed country falls in a box
    for p, r in (("K", "na"), ("DL", "eu"), ("UA", "eu"), ("UA9", "as_n"), ("JA", "ea"), ("VU", "me"), ("VK", "oc"),
                 ("KH6", "oc"), ("PY", "sa"), ("TI", "sa"), ("ZS", "af"), ("EA8", "af"), ("BY", "ea"), ("4X", "me")):
        assert prefix[p] == r, (p, prefix[p])
    lat, lon = B.locator_point("KP20eh")
    assert abs(lat - 60.3) < 0.1 and abs(lon - 24.4) < 0.1


def test_reduce():
    lines = filler() + [
        # the beacon in Finland (number 13) starts on 14.100 MHz 130 s into each three-minute cycle, on 18.110 at 140 s
        spot("RX01", "DL", "14100.0", "OH2B", "00:02:35"),       # sent 00:02:10, hour 0, heard by two receivers in Europe
        spot("RX02", "G", "14100.1", "OH2B", "00:02:37"),
        spot("RX01", "DL", "14100.0", "OH2B", "00:05:33"),       # the next transmission
        spot("RX03", "K", "14100.0", "OH2B", "00:05:36"),        # and the same one in North America
        spot("RX09", "QQ", "14100.0", "OH2B", "00:08:31"),       # a receiver in a country the table does not list
        spot("RX01", "DL", "18110.0", "OH2B", "05:02:45"),       # 17 m, hour 5
        spot("RX01", "DL", "14100.0", "OH2B", "00:00:20"),       # sent 23:59:10 the day before: not this day's
        spot("RX01", "DL", "14105.0", "OH2B", "03:02:35"),       # not a beacon frequency
        spot("RX01", "DL", "14100.0", "N0CALL", "03:02:35"),     # not one of the 18
        # the beacon in California (number 2) starts on 14.100 MHz 20 s into the cycle
        spot("RX03", "K", "14100.0", "W6WX", "01:00:15"),        # sent 00:57:20: counted in hour 0, not hour 1
        spot("RX03", "K", "14100.0", "W6WX", "01:00:45"),        # sent 01:00:20: hour 1
        spot("RX03", "K", "14100.0", "W6WX", "01:00:47"),        # the same transmission reported twice by one receiver
        "a,short,row",
    ]
    d = B.reduce_zip(day_zip(lines))
    assert d["day"] == DAY and d["rule_version"] == "hf-beacon-1" and d["kind"] == "hf-beacons-day"
    assert d["decodes"] == 9 and d["receivers"] == 4 and d["receivers_unplaced"] == 1
    r = row(d, 14, "eu", "eu")
    assert r["heard"][0] == 2 and r["receivers"][0] == 2 and r["decodes"][0] == 3 and r["beacons"][0] == 1 and sum(r["heard"]) == 2
    assert row(d, 14, "eu", "na")["heard"][0] == 1 and row(d, 18, "eu", "eu")["heard"][5] == 1
    r = row(d, 14, "na", "na")
    assert r["heard"][:2] == [1, 1] and r["decodes"][:2] == [1, 2] and r["receivers"][:2] == [1, 1]
    anywhere = dict(((a["mhz"], a["from"]), a["heard"]) for a in d["heard_anywhere"])
    assert anywhere[14, "eu"][0] == 3, "the unplaced receiver's decode still shows the beacon was on the air"
    assert d["receivers_reporting"]["eu"][0] == 7 and d["receivers_reporting"]["na"][1] == 1      # RX01, RX02 and five fillers
    assert len(d["rows"]) == 4 and all(len(r[k]) == 24 for r in d["rows"] for k in ("heard", "beacons", "receivers", "decodes"))
    text = json.dumps(d)
    assert "RX0" not in text and "N0CALL" not in text and "OH2B" not in text, "counts only: no callsign in a day file"
    for bad in (day_zip(filler(10)), day_zip([x.replace(DAY, "2026-12-09") for x in filler()], "2026-12-09")):
        try:
            B.reduce_zip(bad, DAY)
            raise AssertionError("a file with too few rows for the day must raise")
        except ValueError:
            pass
    try:
        B.reduce_rows(iter([["callsign", "freq"], ["x", "1"]]), DAY)
        raise AssertionError("a file without the expected columns must raise")
    except ValueError:
        pass


def day_file(day, heard, mhz=14, a="eu", b="na", extra=()):
    rows = [{"band": "20 m", "mhz": mhz, "from": a, "to": b, "heard": heard, "beacons": [1] * 24, "receivers": [3] * 24, "decodes": heard}]
    return {"day": day, "rule_version": B.RULE_VERSION, "regions": H.REGION_NAMES, "beacons_by_region": {}, "decodes": sum(heard),
            "receivers": 3, "receivers_unplaced": 0, "rows": rows + list(extra), "heard_anywhere": [], "receivers_reporting": {}, "note": ""}


def test_usual_range():
    past = [16, 18, 15, 17, 19, 14, 16, 18, 20, 15, 17, 16, 18, 15]          # median 16.5, lowest 14
    days = {}
    for n, v in enumerate(past):
        # hour 0: usually heard; hour 1: the same; hour 2: usually heard too; hour 3: usually only 5 (not read)
        days[f"2026-11-{26 + n:02d}" if n < 5 else f"2026-12-{n - 4:02d}"] = day_file("", [v, v, v, 5] + [0] * 20)
    for k in days:
        days[k]["day"] = k
    gone = {"band": "15 m", "mhz": 21, "from": "af", "to": "eu", "heard": [12] * 24, "beacons": [1] * 24, "receivers": [2] * 24}
    days["2026-12-09"]["rows"].append(gone)
    for k in list(days)[:-1]:
        days[k]["rows"].append(dict(gone))
    days[DAY] = day_file(DAY, [12, 13, 16, 0] + [0] * 20)                    # 12: below; 13: under all, not by a quarter; 16: inside
    rd = B.read_day(days, DAY)
    assert rd["usual_days"] == 14 and len(rd["rows"]) == 2
    r = [x for x in rd["rows"] if x["mhz"] == 14][0]
    assert r["hours_read"] == 3 and r["below_hours"] == [0] and r["hours_below"] == 1
    assert r["usual_by_hour"][:4] == [16.5, 16.5, 16.5, None] and r["low_by_hour"][0] == 14 and r["high_by_hour"][0] == 20
    assert r["heard"] == 41 and r["usual"] == 49.5
    g = [x for x in rd["rows"] if x["mhz"] == 21][0]                         # heard on the days before, not at all on this day
    assert g["hours_read"] == 24 and g["hours_below"] == 24 and g["heard"] == 0
    now = datetime(2026, 12, 11, 6, 0, tzinfo=UTC)
    block, hours = B.build(days, now)
    assert block["day"] == DAY and block["day_end"] == "2026-12-11T00:00:00Z" and not block["stale"]
    assert block["kind"] == "measurement" and block["label"].startswith("Observed:") and "not a measurement of absorption" in block["label"]
    assert block["hours_read"] == 27 and block["hours_below"] == 25 and block["rule_version"] == "hf-beacon-1"
    assert block["source"] == "rbn-ncdxf" and block["day_file"].endswith("/swx-data-2026-12/2026-12-10.hf-beacons.json")
    assert all("heard_by_hour" not in x for x in block["rows"]) and all("heard_by_hour" in x for x in hours["rows"])
    assert hours["contract"] == "nf-swx/1" and hours["day"] == DAY
    assert B.build(days, datetime(2026, 12, 12, 6, 1, tzinfo=UTC))[0]["stale"], "a day more than 30 hours past its end is stale"
    few = dict((k, v) for k, v in days.items() if k >= "2026-12-02")         # nine days before: no usual range, nothing read
    block, _ = B.build(few, now)
    assert block["usual_days"] == 8 and block["rows"] == [] and block["reading_note"].startswith("No usual range yet")
    assert B.build({}, now) == (None, None)


def test_collect_and_attach():
    now = datetime(2026, 12, 11, 0, 30, tzinfo=UTC)
    assert B.due_day(now) == DAY and B.due_day(datetime(2026, 12, 11, 0, 5, tzinfo=UTC)) == "2026-12-09"
    calls, sent = [], []

    def fetcher(url, seconds):
        calls.append(url)
        ymd = url.rsplit("/", 1)[1][:8]
        return day_zip([spot("RX01", "DL", "14100.0", "OH2B", "00:02:35", day=f"{ymd[:4]}-{ymd[4:6]}-{ymd[6:]}")]
                       + [x.replace(DAY, f"{ymd[:4]}-{ymd[4:6]}-{ymd[6:]}") for x in filler()], f"{ymd[:4]}-{ymd[4:6]}-{ymd[6:]}")

    with tempfile.TemporaryDirectory() as tmp:
        got, err = B.collect(tmp, now, True, fetcher, lambda p: sent.append(os.path.basename(p)))
        assert got == [DAY, "2026-12-09"] and err is None, "the newest due day, then one missing day of the 14 before"
        assert calls == [B.ZIP_URL.format(ymd="20261210"), B.ZIP_URL.format(ymd="20261209")]
        assert sent == ["2026-12-09.hf-beacons.json", "2026-12-10.hf-beacons.json"]
        json.dump({"2026-12-10.hf-beacons.json": [1, "t"]}, open(os.path.join(tmp, "manifest.json"), "w"))
        del calls[:], sent[:]
        got, err = B.collect(tmp, now, True, fetcher, lambda p: sent.append(os.path.basename(p)))
        assert got == ["2026-12-08"] and len(calls) == 1, "a day in hand is not fetched again"
        assert sent == ["2026-12-08.hf-beacons.json", "2026-12-09.hf-beacons.json"], "a day not yet in the release listing is sent again"

        def broken(url, seconds):
            raise OSError("no route")
        obs = {}
        site = os.path.join(tmp, "site")
        src = B.attach(obs, tmp, site, datetime(2026, 12, 12, 0, 30, tzinfo=UTC), False, broken)
        assert obs["beacons"]["day"] == DAY and not obs["beacons"]["stale"], "the newest day in hand is shown while it is fresh"
        assert src["id"] == "rbn-ncdxf" and src["kind"] == "measurement" and src["error"] == "no route" and not src["stale"]
        assert src["data_day"] == DAY
        h = json.load(open(os.path.join(site, "data", "swx", B.HOURS_NAME), encoding="utf-8"))
        assert h["day"] == DAY and "receivers_reporting" in h
        src = B.attach({}, tmp, None, datetime(2026, 12, 13, 12, 0, tzinfo=UTC), False, broken)
        assert src["stale"] and src["error"], "past 30 hours with no newer day the source is stale"
    with tempfile.TemporaryDirectory() as tmp:
        obs = {}
        src = B.attach(obs, tmp, None, now, False, broken)               # nothing in hand and nothing fetched: no block, no exception
        assert obs == {} and src["stale"] and src["error"] == "no route" and src["fetched"] is None
        src = B.attach(obs, tmp, None, now, False, lambda u, s: b"not a zip")
        assert obs == {} and src["stale"] and src["error"]


def test_in_the_hf_block():
    assert F.FILES.match("2026-12-10.hf-beacons.json")
    drap = open(os.path.join(ROOT, "tests", "fixtures", "swx_hf", "drap.txt"), encoding="ascii").read().encode()

    def getter(url, timeout=20):
        if url == H.DRAP_URL:
            return drap
        return json.dumps({"meta": [], "data": []}).encode()
    keep = B.fetch_zip
    B.fetch_zip = lambda url, seconds: (_ for _ in ()).throw(OSError("offline in the test"))
    try:
        with tempfile.TemporaryDirectory() as tmp:
            hf, src = H.block(datetime(2026, 12, 11, 4, 5, tzinfo=UTC), getter, release_dir=tmp)
            assert [s["id"] for s in src] == ["swpc-drap", "wspr-live", "rbn-ncdxf"] and src[2]["stale"]
            assert "beacons" not in hf["observed"] and "drap" in hf["modelled"]
        hf, src = H.block(datetime(2026, 12, 11, 4, 5, tzinfo=UTC), getter)
        assert [s["id"] for s in src] == ["swpc-drap", "wspr-live"], "without a folder for day files the beacon count is not built"
    finally:
        B.fetch_zip = keep


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
    print("test_swx_beacons: all passed")
