"""Offline tests for collectors/watch.py and collectors/chayka.py: no network, no private config.

Every source is mocked with responses shaped like the live ones (checked 14 and 22 Oct 2026). Names, slots and
channels here are neutral test values, not the private watch lists.
Run: python tests/test_pollers.py
"""
import csv, io, json, os, shutil, sys, tempfile, urllib.error
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "collectors"))
import watch as W  # noqa: E402

try:   # Chayka needs numpy and pillow: in this PC's .venv, not in CI's requirements.txt install
    import numpy as np
    from PIL import Image
    import chayka as C
except ImportError as _e:
    np = Image = C = None
    NO_CHAYKA = str(_e)

NOW = datetime(2026, 10, 7, 7, 0, tzinfo=timezone.utc)

NAVCEN_TEXT = """USCG NAVCEN 2026 GPS TESTING
SCHEDULE
LAST UPDATE 9/28/26
1
GPS Coordinates Range
@
50ft
Range
@
10,000ft
End DateStart DateLocationGPS#Test Name
32-06-58N 106-08-55W92NM120NM01 Oct14 SepTesttown, TX GPS 26-02RANGEA
33-07-14N 106-07-56W180NM226NM29 Sep28 SepPinon, NMGPS 26-46RANGEB
32-36-24N 114-12-05W131 NM191 NM09 Oct06 OctYuma, AZGPS 26-02RANGE_C
"""

def kos_page(rows):
    return "<table>" + "".join(rows) + "</table>"


def chayka_image(h=700, dropout_rows=6, anthorn_on=True, seed=1):
    """Synthetic DL0AO image: noise background, steady bright pulses on 'on' tracks."""
    rng = np.random.default_rng(seed)
    a = rng.integers(0, 25, size=(h, C.BAND * len(C.TRACKS), 3)).astype(np.uint8)
    on = {C.TRACK_IDS.index("Slonim 8000X"): dropout_rows, C.TRACK_IDS.index("Kotelnikovo 5990M"): 0}
    if anthorn_on:
        on.update({C.TRACK_IDS.index("Anthorn 6731M"): 0, C.TRACK_IDS.index("Anthorn 6731Y"): 0})
    for i, off_top in on.items():
        a[off_top:, i * C.BAND + 12: i * C.BAND + 15, :] = 200
    buf = io.BytesIO()
    Image.fromarray(a).save(buf, format="PNG")
    return buf.getvalue()


class Fake:
    """Canned responses by URL; records every request. Unknown URLs fail, so nothing reaches the network."""

    def __init__(self):
        self.calls, self.scenario = [], {"ukmto_new": False, "kos_new": False}

    def __call__(self, url, headers, timeout):
        assert headers.get("User-Agent", "").startswith("noise-floor"), headers
        self.calls.append(url)
        s, d = self.scenario, NOW.date().isoformat()
        if "swpc.noaa.gov" in url:
            return json.dumps([
                {"product_id": "K06A", "issue_datetime": (NOW - timedelta(hours=2)).strftime("%Y-%m-%d %H:%M:%S.000"),
                 "message": "Space Weather Message Code: ALTK06\r\nSerial Number: 1\r\n\r\nALERT: Geomagnetic K-index of 6\r\n"},
                {"product_id": "K05W", "issue_datetime": (NOW - timedelta(hours=3)).strftime("%Y-%m-%d %H:%M:%S.000"),
                 "message": "Space Weather Message Code: WATA50\r\nWATCH: Geomagnetic Storm Category G1 Predicted\r\n"},
                {"product_id": "K04A", "issue_datetime": (NOW - timedelta(days=3)).strftime("%Y-%m-%d %H:%M:%S.000"),
                 "message": "ALERT: Geomagnetic K-index of 4\r\n"}]).encode()
        if "msi.nga.mil" in url:                       # the smaps endpoint, one request per navArea
            if "navArea=4&" in url:
                return json.dumps({"smaps": [
                    {"msgSqncNumber": 1, "subRegion": "11", "createdOn": "051133Z OCT 2026",
                     "msgText": "051133Z OCT 26\nNAVAREA IV 1/26.\nGPS SIGNALS\nUNRELIABLE IN AREA"},
                    {"msgSqncNumber": 2, "createdOn": "051200Z OCT 2026", "msgText": "051200Z OCT 26\nNAVAREA IV 2/26.\nDERELICT VESSEL"},
                ]}).encode()
            if "navArea=12&" in url:
                return json.dumps({"smaps": [
                    {"msgSqncNumber": 3, "createdOn": "051300Z OCT 2026",
                     "msgText": "051300Z OCT 26\nNAVAREA XII 3/26.\nBARRIER MARKED WITH WHITE LIGHTS AND RADAR REFLECTORS"},
                ]}).encode()
            return json.dumps({"smaps": [], "fake_area": url.split("navArea=")[1].split("&")[0]}).encode()   # bodies differ per area, as real ones do
        if url == W.NAVCEN_TESTS:
            return b"%PDF-test"   # pdf_text is replaced in the end-to-end test
        if url == W.UKMTO_API:
            def rec(n, hours):
                t = (NOW - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")
                return {"sitecoreId": f"s-{n}", "incidentIssuer": "UKMTO", "incidentNumber": str(n), "utcDateCreated": t,
                        "utcDateOfIncident": t, "incidentTypeName": "Advisory", "place": "Red Sea",
                        "pdf": f"https://www.ukmto.org/products/advisory_{n}.pdf"}
            return json.dumps(([rec(81, -1)] if s["ukmto_new"] else []) + [rec(79, 30)]).encode()
        if url.startswith(W.KOS):
            path = url[len(W.KOS):]
            assert not any(x in path for x in W.KOS_DISALLOWED), url
            if path == "/removed":
                rows = ['<tr><td>19.2°E</td><td>Testsat 1A</td><td>11034.00</td></tr>',
                        '<tr><td>Old Channel</td><td>x</td><td>x</td><td>x</td><td>1</td><td>2026-01-01</td></tr>']
                if s["kos_new"]:
                    rows += ['<tr><td>19.2°E</td><td>Testsat 1A</td><td>10971.20 MHz H</td></tr>',
                             f'<tr><td>Test Channel News</td><td>X</td><td>News</td><td>-</td><td>101</td><td>{d}</td></tr>',
                             '<tr><td>99.0°E</td><td>Elsewhere 1</td><td>12000.00</td></tr>',
                             f'<tr><td>Other Channel</td><td>X</td><td>News</td><td>-</td><td>7</td><td>{d}</td></tr>']
                return kos_page(rows).encode()
            if path == "/new":
                return kos_page(['<tr><td>26.0°E</td><td>Testsat 2</td><td>11900.00</td></tr>',
                                 f'<tr><td>Test Channel News</td><td>X</td><td>News</td><td>-</td><td>5</td><td>{d}</td></tr>']).encode()
        if url.startswith(W.CF_RADAR):
            assert headers.get("Authorization") == "Bearer test-token", "Radar requests carry the token"
            if "/annotations/outages" in url:
                return json.dumps({"success": True, "result": {"annotations": [
                    {"id": "9001", "startDate": f"{d}T01:00:00Z", "endDate": None, "locations": ["XX"], "asns": [],
                     "locationsDetails": [{"name": "Testland", "code": "XX"}], "asnsDetails": [],
                     "description": "Government-directed shutdown.", "outage": {"outageCause": "GOVERNMENT_DIRECTED"},
                     "linkedUrl": "https://radar.example/a/9001"},
                    {"id": "9002", "startDate": f"{d}T02:00:00Z", "endDate": None, "locations": ["ZZ"], "asns": [],
                     "locationsDetails": [{"name": "Elsewhere", "code": "ZZ"}], "asnsDetails": [],
                     "description": "Power cut.", "outage": {"outageCause": "POWER_OUTAGE"}}]}}).encode()
            if "/traffic_anomalies" in url:
                return json.dumps({"success": True, "result": {"trafficAnomalies": [
                    {"uuid": "u-1", "type": "AS", "status": "UNVERIFIED", "startDate": f"{d}T03:00:00Z", "endDate": None,
                     "asnDetails": {"asn": "64500", "name": "TESTSAT", "location": {"code": "QQ", "name": "Q"}},
                     "locationDetails": None},
                    {"uuid": "u-2", "type": "AS", "status": "UNVERIFIED", "startDate": f"{d}T04:00:00Z", "endDate": None,
                     "asnDetails": {"asn": "65000", "name": "OTHER", "location": {"code": "ZZ", "name": "Z"}},
                     "locationDetails": None}]}}).encode()
        if url == "https://regulator.example/robots.txt":
            return b"User-agent: *\nDisallow: /private/\n"
        if url == "https://regulator.example/doc":       # files not posted until the page_new scenario
            return (b'<a href="/files/summary.pdf">Summary (PDF)</a>' if s.get("page_new") else b"<p>no files yet</p>")
        if url == "https://regulator.example/news":
            links = ['<a href="/news/1">Decision one</a>', '<a href="/news/2">Decision two</a>', '<a href="/about">About</a>']
            if s.get("page_new"):
                links.append('<a href="/news/3">Decision three</a>')
            return ("<html><body>" + "".join(links) + "</body></html>").encode()
        raise AssertionError(f"unexpected request {url}")


def tmp_config(d):
    p = os.path.join(d, "pollers.json")
    json.dump({"kingofsat": {"slots": ["19.2E"], "watch": ["Test Channel"]},
               "watch_countries": {"codes": ["XX"]}, "cfradar": {"asns": ["64500"]},
               "pagewatch": [{"name": "Test regulator", "url": "https://regulator.example/news", "match": "/news/",
                              "grade": "WARNING"},
                             {"name": "Test document", "url": "https://regulator.example/doc", "match": r"\.pdf$",
                              "grade": "WARNING", "allow_empty": True}],
               "sun_transit": {"dish_m": 0.9, "freq_ghz": 11.7, "pairs": [
                   {"receiver": "Tehran", "country": "IR", "lat": 35.6892, "lon": 51.389, "satellite": "Yahsat 1A", "slot": 52.5}]}},
              open(p, "w", encoding="utf-8"))
    return p


def chayka_fetcher(img_bytes, top):
    def f(url, dest):
        open(dest, "wb").write(img_bytes)
        return top, True
    return f


# ---------------- unit tests ----------------
def test_dtg_and_keywords():
    assert W.dtg_iso("101133Z MAY 2024") == "2024-05-10T11:33Z"
    assert W.MSI_KEYWORDS.search("GPS SIGNALS UNRELIABLE") and W.MSI_KEYWORDS.search("RADAR TRIALS IN AREA")
    assert not W.MSI_KEYWORDS.search("LIGHTS AND RADAR REFLECTORS"), "radar reflectors on buoys aren't radar activity"


def test_nga_frozen_feed_is_an_error():
    class Old(Fake):
        def __call__(self, url, headers, timeout):
            if "msi.nga.mil" in url:
                return json.dumps({"smaps": [{"msgSqncNumber": 517, "createdOn": "101542Z MAY 2024",
                                              "msgText": "101542Z MAY 24\nNAVAREA IV 517/24.\nGPS UNRELIABLE"}]}).encode()
            return super().__call__(url, headers, timeout)
    ctx = W.Ctx(NOW, {"health": {}}, None, tempfile.gettempdir(), tempfile.gettempdir(), opener=Old())
    try:
        W.src_nga(ctx)
        raise AssertionError("a feed whose newest warning is 2024 must not pass as OK")
    except ValueError as e:
        assert "frozen" in str(e) and "2024-05-10T15:42Z" in str(e), e


def test_navcen_tests_parse():
    upd, tests = W.navcen_tests_parse(NAVCEN_TEXT)
    assert upd.isoformat() == "2026-09-28" and len(tests) == 3, tests
    a = tests[0]
    assert (a["name"], a["gps"], a["location"], a["start"], a["end"]) == ("RANGEA", "GPS 26-02", "Testtown, TX", "2026-09-14", "2026-10-01"), a
    assert (a["lat"], a["lon"], a["range_nm_50ft"], a["range_nm_10000ft"]) == (32.11611, -106.14861, 92.0, 120.0), a
    assert tests[1]["location"] == "Pinon, NM" and tests[1]["gps"] == "GPS 26-46", "no space before GPS#"
    assert tests[2]["name"] == "RANGE_C" and tests[2]["range_nm_50ft"] == 131.0, "space before NM"
    # schedule updated in December: January dates belong to the next year; a window can cross the new year
    _, t2 = W.navcen_tests_parse("LAST UPDATE 12/20/26\n32-06-58N 106-08-55W10NM20NM05 Jan28 DecX, NMGPS 27-01ABC\n"
                                 "32-06-58N 106-08-55W10NM20NM15 Jan10 JanY, NMGPS 27-02DEF\n")
    assert (t2[0]["start"], t2[0]["end"]) == ("2026-12-28", "2027-01-05") and t2[1]["start"] == "2027-01-10", t2
    try:
        W.navcen_tests_parse("no date here")
        raise AssertionError("missing LAST UPDATE should fail loudly")
    except ValueError:
        pass


def fixture(name):
    return open(os.path.join(ROOT, "tests", "fixtures", "watch", name), encoding="utf-8").read()


def test_navcen_tests_left_to_right_layout_and_none_scheduled():
    upd, tests = W.navcen_tests_parse(fixture("navcen_tests_2026-12-14.txt"))
    assert upd.isoformat() == "2026-12-14" and len(tests) == 1, tests
    t = tests[0]
    assert (t["name"], t["gps"], t["location"], t["start"], t["end"]) == \
        ("YPG_AZ", "GPS 26-24", "Blythe, CA", "2026-12-14", "2026-12-17"), t
    assert (t["lat"], t["lon"], t["range_nm_10000ft"], t["range_nm_50ft"]) == (33.365, -114.335, 6.0, 7.0), t
    none = fixture("navcen_tests_none_2026-12-21.txt")
    assert W.navcen_tests_parse(none)[1] == [] and W.NO_TESTS_RE.search(none)
    try:
        W.navcen_tests_parse("LAST UPDATE 12/14/26\nYPG_AZ GPS 26-24 in some other layout")
        raise AssertionError("a listed test that doesn't parse must fail loudly")
    except ValueError:
        pass


def test_navcen_zero_rows():
    real = W.pdf_text
    tmp = tempfile.mkdtemp()
    try:
        for text, status in ((fixture("navcen_tests_none_2026-12-21.txt"), "OK"), ("LAST UPDATE 12/21/26\n", "ERROR")):
            W.pdf_text = lambda body: text
            out = os.path.join(tmp, status)
            W.run(out=out, raw=os.path.join(tmp, "raw"), config=os.path.join(tmp, "none.json"), now=NOW, opener=Fake(),
                  only={"navcen-tests"})
            h = json.load(open(os.path.join(out, "state.json"), encoding="utf-8"))["health"]["USCG NAVCEN"]
            assert h["status"] == status, h
    finally:
        W.pdf_text = real
        shutil.rmtree(tmp)


def test_ukmto_incident_list():
    doc = fixture("ukmto_all.json")
    class F(Fake):
        def __call__(self, url, headers, timeout):
            return doc.encode() if url == W.UKMTO_API else super().__call__(url, headers, timeout)
    tmp = tempfile.mkdtemp()
    try:
        # state left by the older reader: reports made before its last good run are not new, later ones are
        state = {"health": {"UKMTO": {"last_ok_iso": "2026-12-23T00:00:00+00:00"}}}
        ctx = W.Ctx(datetime(2026, 12, 23, 20, tzinfo=timezone.utc), state, None, tmp, tmp, opener=F())
        got = {t["title"]: t for t in W.src_ukmto(ctx)}
        assert got["UKMTO Advisory: UKMTO 263-26, Gulf of Oman"].get("baseline") is True, list(got)
        new = got["UKMTO Attack: UKMTO 266-26, Northern Arabian Gulf"]
        assert "baseline" not in new and new["url"].startswith("https://www.ukmto.org/") and \
            new["event_time"] == "2026-12-23T16:25Z", new
    finally:
        shutil.rmtree(tmp)


def test_nga_memoranda_when_api_is_down():
    memo = fixture("nga_memo.txt")
    class Down(Fake):
        def __call__(self, url, headers, timeout):
            if "/api/publications/smaps" in url:
                raise urllib.error.HTTPError(url, 503, "Service Unavailable", {}, None)
            if "apology_objects/DailyMem" in url:
                return memo.encode()
            return super().__call__(url, headers, timeout)
    tmp = tempfile.mkdtemp()
    try:
        ctx = W.Ctx(datetime(2026, 12, 23, 20, tzinfo=timezone.utc), {"health": {}}, None, tmp, tmp, opener=Down())
        got = W.src_nga(ctx)
        assert got and all(t["grade"] == "WARNING" and t["event_time"].startswith("2026-") for t in got), got
        assert got[0]["title"].startswith(("HYDROLANT", "HYDROPAC", "NAVAREA", "HYDROARC")), got[0]
        assert "503" in ctx.msgs["NGA MSI"]
        ctx.now += timedelta(days=10)
        try:
            W.src_nga(ctx)
            raise AssertionError("an old memorandum must not pass as current")
        except ValueError as e:
            assert "old" in str(e), e
    finally:
        shutil.rmtree(tmp)


def test_failing_since_and_status_file():
    class Down(Fake):
        up = False
        def __call__(self, url, headers, timeout):
            if url == W.UKMTO_API and not self.up:
                raise urllib.error.HTTPError(url, 400, "Bad Request", {}, None)
            return super().__call__(url, headers, timeout)
    tmp = tempfile.mkdtemp()
    try:
        out, fake = os.path.join(tmp, "out"), Down()

        def go(days):
            r = W.run(out=out, raw=os.path.join(tmp, "raw"), config=os.path.join(tmp, "none.json"),
                      now=NOW + timedelta(days=days), opener=fake, only={"ukmto"})
            st = json.load(open(os.path.join(out, "watch-status.json"), encoding="utf-8"))
            page = open(r["digest"] if os.path.isabs(r["digest"]) else os.path.join(ROOT, r["digest"]),
                        encoding="utf-8").read()
            return st["sources"][0], page

        s, page = go(0)
        assert (s["status"], s["days_failing"], s["note"]) == ("failing", 0, "HTTP 400") and "## Failing" not in page, s
        s, page = go(1)
        assert s["days_failing"] == 1 and "**UKMTO** has failed for 1 day(s)" in page, (s, page)
        fake.up = True
        s, page = go(2)
        assert s["status"] == "ok" and s["failing_since"] is None and "## Failing" not in page, s
        full = W.public_status({"KingOfSat": {"status": "ERROR"}, "Page watch": {"status": "OK"}}, NOW)
        assert full["sources"] == [], "private-watch sources stay out of the public file"
    finally:
        shutil.rmtree(tmp)


def test_kos_parse_and_robots_guard():
    rows = W.kos_parse(kos_page(['<tr><td>13.0°E</td><td>Sat</td><td>10971.20 MHz H</td></tr>',
                                 '<tr><td>Chan</td><td>X</td><td>News</td><td>-</td><td>1</td><td>2026-10-07</td></tr>']))
    assert rows == [{"pos": "13.0E", "sat": "Sat", "freq": "10971.20 H", "name": "Chan", "date": "2026-10-07"}], rows
    ctx = W.Ctx(NOW, {"health": {}}, None, tempfile.gettempdir(), tempfile.gettempdir(), opener=Fake())
    for p in ("/channelhistory.php?cl=1", "/tp.php?tp=1", "/find.php?q=x", "/detail-x.php"):
        try:
            W.kos_get(ctx, p)
            raise AssertionError(f"{p} should be refused")
        except ValueError:
            pass


def test_sun_transit_matches_advisory():
    ws = W.sun_windows([{"receiver": "Tehran", "country": "IR", "lat": 35.6892, "lon": 51.389, "satellite": "Yahsat 1A",
                         "slot": 52.5}], datetime(2026, 10, 1, tzinfo=timezone.utc), hours=24 * 20)
    days = [w["peak"].strftime("%m-%d %H:%M") for w in ws]
    assert days[0].startswith("10-05 08:1") and days[-1].startswith("10-10 08:1") and len(days) == 6, days  # advisory: 5-10 Oct, ~08:17Z


def test_chayka_scoring_and_flags():
    if C is None:
        print(f"SKIP test_chayka_scoring_and_flags: {NO_CHAYKA}")
        return
    d = tempfile.mkdtemp()
    try:
        top = datetime(2026, 10, 7, 15, 0, tzinfo=timezone.utc)
        st = C.run(d, now=top, fetcher=chayka_fetcher(chayka_image(), top))
        assert st["receiver_ok"] is True and st["rows_logged_total"] == 700 and st["new_rows"] == 700, st
        s = st["stations"]
        assert s["Slonim 8000X"]["flag"].startswith("DROPOUT") and s["Slonim 8000X"]["same_hour_baseline_pct"] >= 95, s["Slonim 8000X"]
        assert s["Kotelnikovo 5990M"]["on_now"] and s["Kotelnikovo 5990M"]["flag"] is None
        assert not s["Bryansk 8000M"]["on_now"] and s["Bryansk 8000M"]["on_pct_24h"] == 0
        assert len(os.listdir(os.path.join(d, "archive"))) == 1
        # the next run an hour later logs only the 12 newer rows
        st2 = C.run(d, now=top + timedelta(hours=1), fetcher=chayka_fetcher(chayka_image(), top + timedelta(hours=1)))
        assert st2["new_rows"] == 12 and st2["rows_logged_total"] == 712, (st2["new_rows"], st2["rows_logged_total"])
        # receiver control: Anthorn and most Chayka tracks dark together -> fault suspected, no flags
        rows = list(csv.DictReader(open(os.path.join(d, "chayka_rows.csv"), encoding="utf-8")))
        for r in rows[-3:]:
            r["Anthorn 6731M"] = r["Anthorn 6731Y"] = "0"
        assert C.control_on(rows) is False and C.receiver_ok(rows) is False
        assert all(v["flag"] is None for v in C.summarize(rows, top + timedelta(hours=1)).values())
        # Anthorn dark but the Chayka tracks on: Anthorn's own problem, the receiver is fine
        for r in rows[-3:]:
            r.update({t: "1" for t in C.NEAR_IDS})
        assert C.control_on(rows) is False and C.receiver_ok(rows) is True
    finally:
        shutil.rmtree(d)


def test_chayka_both_layouts():
    if not C:
        return
    assert [t[0] for t in C.layout(1408)].count("Korla") == 1 and len(C.layout(1408)) == 44
    assert len(C.layout(1344)) == 42 and "Korla" not in [t[0] for t in C.layout(1344)]
    try:
        C.layout(1376)
    except ValueError:
        pass
    else:
        raise AssertionError("an unknown width was read")


def test_chayka_chain_outages():
    if not C:
        return
    def rows(hours, on):
        start = datetime(2026, 12, 1, tzinfo=timezone.utc)
        out = []
        for i in range(hours * 12):
            t = start + timedelta(minutes=5 * i)
            r = {"utc": t.strftime("%Y-%m-%dT%H:%MZ")}
            r.update({x: "0" for x in C.ALL_IDS})
            r.update({x: "1" for x in on(i // 12)})
            out.append(r)
        return out
    east = ["Xuancheng 8390M", "Pohang 9930M", "Anthorn 6731M"]
    got = C.outages(rows(96, lambda h: east if h < 24 or h >= 72 else east[1:]))
    assert got == [("8390", "off", "2026-12-02T00:00Z", "Pohang 9930M / Kwang Ju 9930W / Pucheng 6000M received"),
                   ("8390", "on", "2026-12-04T00:00Z", "Pohang 9930M / Kwang Ju 9930W / Pucheng 6000M received")], got
    # the same silence with the path controls dark too says nothing; nor does a night-long fade
    assert [e for e in C.outages(rows(96, lambda h: east if h < 24 else east[2:])) if e[0] == "8390"] == []
    assert C.outages(rows(96, lambda h: east if h % 24 < 6 else east[1:])) == []
    d = tempfile.mkdtemp()
    try:
        p = os.path.join(d, "events.csv")
        r = rows(96, lambda h: east if h < 24 else east[1:])
        assert len(C.log_events(p, r, NOW)) == 1 and C.log_events(p, r, NOW) == []
    finally:
        shutil.rmtree(d)


# ---------------- end to end ----------------
def test_end_to_end():
    tmp = tempfile.mkdtemp()
    real_pdf_text = W.pdf_text
    W.pdf_text = lambda body: NAVCEN_TEXT
    try:
        os.environ["CLOUDFLARE_RADAR_TOKEN"] = "test-token"
        out, raw, cfg = os.path.join(tmp, "out"), os.path.join(tmp, "raw"), tmp_config(tmp)
        fake = Fake()
        img = chayka_image() if C else None
        keys = {k for k, _, _ in W.SOURCES} - (set() if C else {"chayka"})

        def go(now):
            return W.run(only=keys, config=cfg, out=out, raw=raw, now=now, opener=fake,
                         chayka_fetcher=chayka_fetcher(img, now - timedelta(minutes=10)) if C else None)

        r1 = go(NOW)
        alerts = [json.loads(l) for l in open(os.path.join(out, "alerts.jsonl"), encoding="utf-8")]
        srcs = {a["source"] for a in alerts}
        assert srcs == {"NOAA SWPC", "NGA MSI", "USCG NAVCEN", "Cloudflare Radar"}, srcs
        cf = sorted(a["title"] for a in alerts if a["source"] == "Cloudflare Radar")
        assert cf == ["Internet outage: Testland (government directed)", "Traffic anomaly (unverified): AS64500 TESTSAT (QQ)"], cf
        assert len([a for a in alerts if a["source"] == "NOAA SWPC"]) == 1, "alerts only, not watches or old messages"
        nga = [a for a in alerts if a["source"] == "NGA MSI"]
        assert len(nga) == 1 and nga[0]["event_time"] == "2026-10-05T11:33Z", nga
        assert nga[0]["title"].startswith("NAVAREA IV 1/2026 (subregion 11): GPS SIGNALS"), nga
        tests = [a for a in alerts if a["source"] == "USCG NAVCEN"]
        assert len(tests) == 1 and "RANGE_C" in tests[0]["title"], "tests already over when first seen aren't listed"
        # baselined: UKMTO's existing report, two finished tests (KingOfSat: nothing recent)
        assert r1["baselined"] == 3, r1
        h = json.load(open(os.path.join(out, "state.json"), encoding="utf-8"))["health"]
        assert all(v["status"] == "OK" for v in h.values()), h
        page = open(os.path.join(ROOT, out, r1["digest"]) if not os.path.isabs(r1["digest"]) else r1["digest"], encoding="utf-8").read()
        want = ["## New triggers", "## Planned GPS tests", "| RANGE_C (GPS 26-02) | Yuma, AZ | 2026-10-06 to 2026-10-09",
                "## Sun transit, next 48 h", "Yahsat 1A", "## Source health", "Open Government Licence"]
        if C:
            want += ["## Chayka (DL0AO): status, not a trigger", "DROPOUT"]
        for s in want:
            assert s in page, s
        assert len(h) == len(keys), (h, keys)
        assert json.load(open(os.path.join(out, "navcen_gps_tests.json"), encoding="utf-8"))["tests"][0]["name"] == "RANGEA"

        # second run, two hours later, nothing new: dedupe; unchanged bodies are indexed, not stored again
        r2 = go(NOW + timedelta(hours=2))
        assert r2["new_triggers"] == 0, r2
        idx = [json.loads(l) for l in open(os.path.join(raw, NOW.strftime("%Y-%m-%d"), "index.jsonl"), encoding="utf-8")]
        assert any(x.get("unchanged") for x in idx)
        stored = [f for f in os.listdir(os.path.join(raw, NOW.strftime("%Y-%m-%d"))) if f != "index.jsonl"]
        assert len(stored) == len({x["sha256"] for x in idx}), "each distinct body stored once"

        # third run: new UKMTO report, KingOfSat removal, new page links
        fake.scenario.update(ukmto_new=True, kos_new=True, page_new=True)
        r3 = go(NOW + timedelta(hours=4))
        new = [json.loads(l) for l in open(os.path.join(out, "alerts.jsonl"), encoding="utf-8")][len(alerts):]
        kos = [a for a in new if a["source"] == "KingOfSat"]
        assert len(kos) == 1 and kos[0]["title"].startswith("WATCHED · 19.2E") and "26.0E" in kos[0]["detail"], kos
        uk = [a for a in new if a["source"] == "UKMTO"]
        assert len(uk) == 1 and "81-" in uk[0]["title"] and uk[0]["url"].endswith(".pdf"), uk
        pw = sorted((a for a in new if a["source"] == "Page watch"), key=lambda a: a["title"])
        assert len(pw) == 2, pw
        assert "Summary (PDF)" in pw[0]["detail"], "a file appearing on an empty page fires"
        pw = pw[1:]
        assert pw[0]["grade"] == "WARNING" and "Decision three" in pw[0]["detail"], pw
        assert "About" not in pw[0]["detail"], "links outside the page's pattern are ignored"
        assert r3["new_triggers"] == 4, r3

        # a seen id is remembered beyond 14 days (emso-watch pruned at 14 d, so in-force warnings re-fired)
        r4 = go(NOW + timedelta(days=20))
        assert r4["new_triggers"] == 0, r4

        # courtesy throttles: an immediate rerun doesn't refetch UKMTO, KingOfSat or the Chayka image
        n = len(fake.calls)
        go(NOW + timedelta(days=20, minutes=5))
        later = fake.calls[n:]
        assert not any("ukmto" in u or u.startswith(W.KOS) for u in later), later
    finally:
        W.pdf_text = real_pdf_text
        os.environ.pop("CLOUDFLARE_RADAR_TOKEN", None)
        shutil.rmtree(tmp)


def test_robots_rules():
    txt = "User-agent: *\nDisallow: /wp-admin/\nAllow: /wp-admin/admin-ajax.php\n\nUser-agent: OtherBot\nDisallow: /\n"
    r = W.robots_rules(txt)
    assert W.robots_ok(r, "/sdatracker") and not W.robots_ok(r, "/wp-admin/x") and W.robots_ok(r, "/wp-admin/admin-ajax.php")
    mine = W.robots_rules("User-agent: noise-floor\nDisallow: /feeds\nUser-agent: *\nDisallow: /\n")
    assert W.robots_ok(mine, "/news") and not W.robots_ok(mine, "/feeds/x"), "our own group overrides '*'"
    assert not W.robots_ok(W.robots_rules("User-agent: *\nDisallow: /*.pdf$\n"), "/a/b.pdf")
    assert W.robots_ok(W.robots_rules("User-agent: *\nDisallow:\n"), "/anything"), "an empty Disallow allows all"


def test_page_links():
    body = '<a href="/md/R26-RRB26.3-C-0001/en">Doc 1</a> <a href="https://x.example/other">Other</a> <a href="#top">Top</a>'
    got = W.page_links(body, "https://www.itu.int/md/R26-RRB26.3-C/en", r"/md/R26-RRB26\.\d-C-\d+")
    assert got == {"https://www.itu.int/md/R26-RRB26.3-C-0001/en|Doc 1"}, got


def test_missing_config_skips_only_those_sources():
    tmp = tempfile.mkdtemp()
    real_pdf_text = W.pdf_text
    W.pdf_text = lambda body: NAVCEN_TEXT
    try:
        out = os.path.join(tmp, "out")
        W.run(config=os.path.join(tmp, "absent.json"), out=out, raw=os.path.join(tmp, "raw"), now=NOW, opener=Fake(),
              only={"nga", "kingofsat", "sun-transit"})
        h = json.load(open(os.path.join(out, "state.json"), encoding="utf-8"))["health"]
        assert h["NGA MSI"]["status"] == "OK" and h["KingOfSat"]["status"] == "SKIP" and h["Sun transit"]["status"] == "SKIP", h
    finally:
        W.pdf_text = real_pdf_text
        shutil.rmtree(tmp)


if __name__ == "__main__":
    fails = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn(); print(f"PASS {name}")
            except Exception as e:
                fails += 1; print(f"FAIL {name}: {e.__class__.__name__}: {e}")
    sys.exit(1 if fails else 0)
