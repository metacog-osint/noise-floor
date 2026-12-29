"""Other authorities' space weather notices (tools/swx_notices.py): Space Weather Canada's alert feed and SIDC's messages.
The notices here are made up in each authority's format; none is a real notice.
Run as a plain script: python tests/test_swx_notices.py"""
import json
import os
import sys
import tempfile
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import contracts  # noqa: E402
import swx_notices as N  # noqa: E402
import fetch_release_files as F  # noqa: E402

T = lambda s: datetime.fromisoformat(s).replace(tzinfo=timezone.utc)  # noqa: E731
GLOSS = '&lt;a href="https://www.spaceweather.gc.ca/info-gen/glossa-en.php"&gt;'


def entry(ident, updated, content):
    return (f"  <entry>\n    <author>\n      <name>Space Weather Canada</name>\n    </author>\n    <content type=\"html\">{content}</content>\n"
            f"    <id>https://www.spaceweather.gc.ca/?atom={ident}</id>\n    <title>Alert</title>\n    <updated>{updated}</updated>\n  </entry>\n")


E1 = entry("1003", "2031-03-02T16:04:28-05:00",
           f"&lt;p&gt;A {GLOSS}major geomagnetic storm WARNING&lt;/a&gt; is in effect for the auroral zone from 02 MAR 2031 16:00 EST to "
           f"02 MAR 2031 18:00 EST. A {GLOSS}major geomagnetic storm WATCH&lt;/a&gt; is in effect from 02 MAR 2031 12:00 EST to 03 MAR 2031 "
           "10:00 EST.&lt;/p&gt;\n&lt;p&gt;An ejection of the Sun's material (coronal mass ejection) was observed on 28 FEB 2031.&lt;/p&gt;")
E2 = entry("1002", "2031-03-02T13:34:25-05:00",
           f"&lt;p&gt;A {GLOSS}major geomagnetic storm WARNING&lt;/a&gt; is in effect from 02 MAR 2031 13:00 EST to DD MMM YYYY 15:00 EST. "
           f"A {GLOSS}major geomagnetic storm WATCH&lt;/a&gt; is in effect from 02 MAR 2031 12:00 EST to 03 MAR 2031 10:00 EST.&lt;/p&gt;")
E3 = entry("1001", "2030-07-04T17:00:53-04:00",
           "&lt;p&gt;A solar flare erupted on 04 JUL 2030 16:34 EDT. Solar flares can temporarily affect ionospheric conditions.&lt;/p&gt;\n"
           f"&lt;p&gt;A {GLOSS}major geomagnetic storm WARNING&lt;/a&gt; was in effect for the sub-auroral zone from 04 JUL 2030 01:00 EDT to "
           "04 JUL 2030 03:00 EDT&lt;/p&gt;")
FEED = ('<?xml version="1.0" encoding="UTF-8"?>\n<feed xmlns="http://www.w3.org/2005/Atom" xml:lang="en-CA">\n  <id>https://www.spaceweather.gc.ca/</id>\n'
        '  <title>Space Weather Alerts</title>\n  <updated>2031-03-03T03:55:02Z</updated>\n' + E1 + E2 + E3 + "</feed>\n").encode()
BOX = ("#--------------------------------------------------------------------#\n"
       "# Solar Influences Data analysis Center - RWC Belgium                #\n"
       "# Royal Observatory of Belgium                                       #\n"
       "#--------------------------------------------------------------------#\n")


def sidc(code, issued, title, body):
    return (f":Issued: {issued} UTC\n:Product: documentation at http://www.sidc.be/products/{code}\n"
            "#--------------------------------------------------------------------#\n" + title +
            "#--------------------------------------------------------------------#\n" + body + BOX)


PRESTO = sidc("presto", "2031 Mar 02 0810", "# FAST WARNING 'PRESTO' MESSAGE  from the SIDC (RWC-Belgium)         #\n",
              "A made-up storm was observed during the 18:00–21:00 UTC interval\non 1 March 2031 (NOAA Kp = 6).\n")
Q_START = sidc("quieta", "2031 Mar 05 1242", '# From the SIDC (RWC-Belgium): "ALL QUIET" ALERT                     #\n',
               "START OF ALL QUIET ALERT\n........................\nThe SIDC - RWC Belgium expects quiet Space Weather conditions for\n"
               "the next 48 hours or until further notice.\n")
Q_END = sidc("quieta", "2031 Mar 06 0916", '# From the SIDC (RWC-Belgium): "ALL QUIET" ALERT                     #\n',
             "END OF ALL QUIET ALERT\n        ......................\n        The SIDC - RWC Belgium expects solar or geomagnetic activity to\n"
             "        increase. This may end quiet Space Weather conditions.\n")
MEU = sidc("meu", "2031 Mar 02 1231", "# DAILY BULLETIN ON SOLAR AND GEOMAGNETIC ACTIVITY from the SIDC     #\n# (RWC Belgium)"
           "                                                      #\n",
           "SIDC URSIGRAM 10302\nSIDC SOLAR BULLETIN 02 Mar 2031, 1230UT\nSIDC FORECAST \nSOLAR FLARES  : M-class flares expected, (probability >=50%)\n"
           "GEOMAGNETISM  : Active conditions expected (A>=20 or K=4)\nSOLAR PROTONS : Quiet\n"
           "PREDICTIONS FOR 02 Mar 2031  10CM FLUX: 140 / AP: 025\nPREDICTIONS FOR 03 Mar 2031  10CM FLUX: 138 / AP: 018\n"
           "PREDICTIONS FOR 04 Mar 2031  10CM FLUX: /// / AP: 008\n\nGeomagnetism: made-up text.\n\nTODAY'S ESTIMATED ISN  : 062, BASED ON 08 STATIONS.\n\n"
           "SOLAR INDICES FOR 01 Mar 2031\nWOLF NUMBER CATANIA    : 054\n10CM SOLAR FLUX        : 139\nAK CHAMBON LA FORET    : ///\n"
           "ESTIMATED AP           : 027\nESTIMATED ISN          : 045, BASED ON 12 STATIONS.\n\nBT\n\n")

# ---- store names: issue time in UTC and the authority's own id; the release fetcher brings the same names back
rows = N.nrcan_entries(FEED)
assert [n for n, _ in rows] == ["nrcan-swx_20310302T210428Z.xml", "nrcan-swx_20310302T183425Z.xml", "nrcan-swx_20300704T210053Z.xml"]
assert rows[0][1] == E1.strip().encode() and rows[0][1].startswith(b"<entry>") and rows[0][1].endswith(b"</entry>")   # the entry's own bytes
assert N.name_time("nrcan-swx_20310302T210428Z.xml") == T("2031-03-02T21:04:28") and N.name_time("2026-12-10.swx.json") is None
assert N.tag_of("sidc-presto_20310302T0810Z.txt") == "swx-notices-2031-03"
for name in ("nrcan-swx_20310302T210428Z.xml", "sidc-meu_20310302T1231Z.txt", "sidc-quieta_20310305T1242Z-2.txt"):
    assert N.name_time(name) and F.FILES.match(name), name
assert not N.name_time("sidc-xut_20310302T1231Z.txt")
try:
    N.nrcan_entries(b"<html>Service unavailable</html>")
    raise AssertionError("a page that is not the feed must not read as an empty feed")
except RuntimeError:
    pass

# a day's answer from SIDC's archive holds every message of the day, sometimes twice: each is cut out byte for byte
day = (Q_START + Q_START + Q_END.replace("2031 Mar 06 0916", "2031 Mar 05 1316")).encode()
got = N.sidc_messages(day, "quieta")
assert [n for n, _ in got] == ["sidc-quieta_20310305T1242Z.txt", "sidc-quieta_20310305T1242Z.txt", "sidc-quieta_20310305T1316Z.txt"]
assert got[0][1] == Q_START.encode() and b"".join(d for _, d in got) == day
assert N.sidc_messages(b"\n", "presto") == [] and N.sidc_messages(PRESTO.encode(), "meu") == []      # an empty day; the wrong product

# ---- one NRCan entry: the words as issued, Eastern time read to UTC, nothing guessed
n = N.nrcan_parse(rows[0][1])
assert (n["id"], n["issuer"], n["author"], n["title"], n["issued"], n["issued_as_written"]) == \
    ("NRCAN-20310302T210428Z", "NRCAN", "Space Weather Canada", "Alert", "2031-03-02T21:04:28Z", "2031-03-02T16:04:28-05:00")
assert n["text"].split("\n")[1] == "An ejection of the Sun's material (coronal mass ejection) was observed on 28 FEB 2031."
assert "<" not in n["text"] and n["credit"].endswith(N.NRCAN_FEED) and "notice_url" not in n
w, v = n["statements"]
assert (w["type"], w["phenomenon"], w["stated"], w["zone"], w["valid_from"], w["valid_to"]) == \
    ("warning", "major geomagnetic storm", "is in effect", "auroral", "2031-03-02T21:00:00Z", "2031-03-02T23:00:00Z")      # EST is UTC-5
assert (v["type"], v["zone"], v["valid_from"], v["valid_to"], v["times_as_issued"]) == \
    ("watch", None, "2031-03-02T17:00:00Z", "2031-03-03T15:00:00Z", "02 MAR 2031 12:00 EST to 03 MAR 2031 10:00 EST")     # no zone stated: null
assert w["text"] == "A major geomagnetic storm WARNING is in effect for the auroral zone from 02 MAR 2031 16:00 EST to 02 MAR 2031 18:00 EST."
bad = N.nrcan_parse(rows[1][1])["statements"][0]
assert bad["valid_from"] == "2031-03-02T18:00:00Z" and bad["valid_to"] is None and bad["times_unread"] == ["valid_to"]   # "DD MMM YYYY" is kept, not guessed
assert bad["times_as_issued"] == "02 MAR 2031 13:00 EST to DD MMM YYYY 15:00 EST"
f, p = N.nrcan_parse(rows[2][1])["statements"]
assert (f["type"], f["event_time"], f["stated"]) == ("solar flare", "2030-07-04T20:34:00Z", "erupted")                    # EDT is UTC-4
assert (p["stated"], p["zone"], p["valid_from"]) == ("was in effect", "sub-auroral", "2030-07-04T05:00:00Z")
assert N._eastern("04 JUL 2030 16:34 PDT") is None and N._eastern("31 FEB 2030 16:34 EST") is None
assert N.nrcan_parse(b"<entry><title>Alert</title></entry>") is None

# ---- SIDC messages: title from the opening box, the words between the boxes, no level read from prose
s = N.sidc_parse(PRESTO.encode(), "sidc-presto_20310302T0810Z.txt")
assert (s["id"], s["issuer"], s["product"], s["issued"], s["statements"]) == ("SIDC-presto-20310302T0810Z", "SIDC", "presto", "2031-03-02T08:10:00Z", [])
assert s["title"] == "FAST WARNING 'PRESTO' MESSAGE from the SIDC (RWC-Belgium)" and s["text"].startswith("A made-up storm") and "–" in s["text"]
assert "Royal Observatory" not in s["text"] and s["source_url"].endswith("/product/presto/2031/3/2")
q = N.sidc_parse(Q_START.encode(), "sidc-quieta_20310305T1242Z.txt")["statements"][0]
assert (q["type"], q["stated"], q["valid_from"], q["span_as_issued"]) == ("all quiet", "start", "2031-03-05T12:42:00Z", "the next 48 hours or until further notice")
assert N.sidc_parse(Q_END.encode(), "sidc-quieta_20310306T0916Z.txt")["statements"][0]["stated"] == "end"
b = N.sidc_parse(MEU.encode(), "sidc-meu_20310302T1231Z.txt")
assert b["forecast"] == {"solar_flares": "M-class flares expected, (probability >=50%)", "geomagnetism": "Active conditions expected (A>=20 or K=4)",
                         "solar_protons": "Quiet", "days": [{"day": "2031-03-02", "f107": 140, "ap": 25}, {"day": "2031-03-03", "f107": 138, "ap": 18},
                                                            {"day": "2031-03-04", "f107": None, "ap": 8}]}
assert b["observed"] == {"day": "2031-03-01", "f107": 139, "ap_estimated": 27} and b["text"].rstrip().endswith("BT")
assert N.sidc_parse(b"not a message", "sidc-presto_20310302T0810Z.txt") is None

# ---- the capture: every new notice kept once, a failing source named, nothing lost, never an exception
LATEST = {"presto": PRESTO, "quieta": Q_END, "meu": MEU}
calls = []


def getter(url, tries=1, timeout=8, fail=()):
    calls.append(url)
    if any(x in url for x in fail):
        raise RuntimeError("timed out")
    if url == N.NRCAN_FEED:
        return FEED
    code, rest = url[len(N.SIDC_BASE):].split("/", 1)
    if rest == "latest":
        return LATEST[code].encode()
    if (code, rest) == ("quieta", "2031/3/5"):
        return (Q_START + Q_START).encode()
    return {("quieta", "2031/3/6"): Q_END, ("presto", "2031/3/2"): PRESTO, ("meu", "2031/3/2"): MEU}.get((code, rest), "\n").encode()


with tempfile.TemporaryDirectory() as tmp:
    now = T("2031-03-06T10:00:00")
    cap = N.capture(tmp, getter, now)
    assert cap["errors"] == {} and cap["read"] == {"nrcan-swx-atom": "2031-03-06T10:00:00Z", "sidc-rwc-products": "2031-03-06T10:00:00Z"}
    assert sorted(cap["new"]) == sorted(os.listdir(tmp)) and len(cap["new"]) == 7           # 3 entries, PRESTO, bulletin, all-quiet end and start
    assert "sidc-quieta_20310305T1242Z.txt" in cap["new"]                                   # found through the day before the newest message
    assert open(os.path.join(tmp, "nrcan-swx_20310302T210428Z.xml"), "rb").read() == E1.strip().encode()
    calls.clear()
    again = N.capture(tmp, getter, now)
    assert again["new"] == [] and len(calls) == 4 and len(os.listdir(tmp)) == 7             # nothing new: the feed and three latest messages only
    reread = N.nrcan_entries(FEED.replace(b"?atom=1003", b"?atom=1004"))                    # the feed gives an entry a new id at every read
    assert reread[0][0] == rows[0][0] and N.keep(tmp, *reread[0]) is None                   # the same entry: kept once
    edited = N.keep(tmp, reread[0][0], reread[0][1].replace(b"18:00 EST", b"19:00 EST"))   # other words at the same issue time: kept beside it
    assert edited == "nrcan-swx_20310302T210428Z-2.xml" and N.collect(N.read_store(tmp), now)[0][-3]["id"] == "NRCAN-20310302T210428Z-2"
    os.remove(os.path.join(tmp, edited))
    assert N.keep(tmp, "sidc-presto_20310302T0810Z.txt", PRESTO.encode() + b"\n") is None   # the same words again
    assert N.keep(tmp, "sidc-presto_20310302T0810Z.txt", PRESTO.replace("Kp = 6", "Kp = 7").encode()) == "sidc-presto_20310302T0810Z-2.txt"
    os.remove(os.path.join(tmp, "sidc-presto_20310302T0810Z-2.txt"))
    down = N.capture(tmp, lambda u, tries=1, timeout=8: getter(u, fail=("spaceweather.gc.ca",)), now)
    assert down["read"]["nrcan-swx-atom"] is None and "timed out" in down["errors"]["nrcan-swx-atom"] and down["read"]["sidc-rwc-products"]
    slow = N.capture(tmp, getter, now, budget=0)
    assert set(slow["errors"]) == set(N.SOURCES) and len(os.listdir(tmp)) == 7              # out of time: both named, the store untouched

    # ---- the order of issue, and what is in force by the authority's own words and window
    files = N.read_store(tmp)
    notices, bulletins = N.collect(files, T("2031-03-02T21:30:00"))
    assert [x["id"] for x in notices] == ["NRCAN-20300704T210053Z", "SIDC-presto-20310302T0810Z", "NRCAN-20310302T183425Z", "NRCAN-20310302T210428Z", "SIDC-quieta-20310305T1242Z", "SIDC-quieta-20310306T0916Z"]
    by = {x["id"]: x for x in notices}
    assert (by["NRCAN-20310302T183425Z"]["follows"], by["NRCAN-20310302T183425Z"]["superseded_by"], by["NRCAN-20310302T183425Z"]["newest"]) == ("NRCAN-20300704T210053Z", "NRCAN-20310302T210428Z", False)
    assert by["NRCAN-20310302T210428Z"]["newest"] and by["NRCAN-20310302T210428Z"]["file"] == "https://github.com/metacog-osint/noise-floor/releases/download/swx-notices-2031-03/nrcan-swx_20310302T210428Z.xml"
    assert [(x["in_force"], x["upcoming"]) for x in by["NRCAN-20310302T210428Z"]["statements"]] == [(True, False), (True, False)]
    assert not any(x["in_force"] or x["upcoming"] for x in by["NRCAN-20310302T183425Z"]["statements"])   # an earlier entry is never in force
    assert not any(x["in_force"] for x in by["NRCAN-20300704T210053Z"]["statements"])                    # "was in effect", and a flare note
    early, _ = N.collect([f for f in files if "T210428Z" not in f[0]], T("2031-03-02T16:00:00"))                                # before the watch window opens, with 1002 the newest
    e2 = {x["id"]: x for x in early}["NRCAN-20310302T183425Z"]["statements"]
    assert (e2[0]["in_force"], e2[0]["upcoming"]) == (False, False)                          # an unreadable end time is never read as in force
    assert (e2[1]["in_force"], e2[1]["upcoming"]) == (False, True)
    late, _ = N.collect(files, T("2031-03-03T15:00:00"))
    assert not any(x["in_force"] or x["upcoming"] for n in late for x in n["statements"])    # the window has closed and the all-quiet has ended
    quiet, _ = N.collect([f for f in files if "0916Z" not in f[0]], T("2031-03-09T00:00:00"))
    assert {x["id"]: x for x in quiet}["SIDC-quieta-20310305T1242Z"]["statements"][0]["in_force"]   # until further notice
    assert [x["id"] for x in bulletins] == ["SIDC-meu-20310302T1231Z"] and bulletins[0]["newest"]

    # ---- the block for the current file and the notices file
    block, doc, srcs = N.build(files, T("2031-03-06T10:00:00"), cap["read"], cap["errors"])
    assert "state" not in block and block["in_force_count"] == 0 and block["file"].endswith("/data/swx/notices.json")
    assert block["on_file"] == {"NRCAN alert": 3, "SIDC presto": 1, "SIDC quieta": 2, "SIDC meu": 1} and block["on_file_from"] == "2030-07-04T21:00:53Z"
    assert [x["id"] for x in block["items"]] == ["SIDC-quieta-20310306T0916Z", "SIDC-quieta-20310305T1242Z", "NRCAN-20310302T210428Z", "NRCAN-20310302T183425Z", "SIDC-presto-20310302T0810Z"]
    assert "text" not in block["bulletins"][0] and block["bulletins"][0]["forecast"]["days"][0]["ap"] == 25
    assert [x["id"] for x in srcs] == list(N.SOURCES) and not any(x["stale"] for x in srcs) and all(x["credit"] and x["licence"] for x in srcs)
    assert doc["contract"] == "nf-swx/1" and doc["state"] is None and len(doc["notices"]) == 6 and doc["bulletins"][0]["text"].startswith("SIDC URSIGRAM")
    assert "copy of the version available at" in doc["sources"][0]["credit"] and "Royal Observatory of Belgium" in doc["sources"][1]["credit"]
    old, _, _ = N.build(files, T("2031-06-01T00:00:00"), cap["read"], {})
    assert [x["id"] for x in old["items"]] == ["SIDC-quieta-20310306T0916Z", "NRCAN-20310302T210428Z", "SIDC-presto-20310302T0810Z"]    # the newest of each stays listed
    block2, doc2, srcs2 = N.build(files, T("2031-03-06T10:00:00"), down["read"], down["errors"])
    assert "Space Weather Canada's feed not read this run" in block2["state"] and srcs2[0]["stale"] and srcs2[0]["error"] and not srcs2[1]["stale"]
    assert doc2["state"] == block2["state"] and len(block2["items"]) == 5                     # the kept notices are still listed

    # ---- run(): adds its own key and sources to the current file, and writes its own file
    cur = {"contract": "nf-swx/1", "alerts": [{"id": "ALTK05-1"}], "sources": [{"id": "noaa-swpc"}]}
    out = N.run(tmp, cur, T("2031-03-06T10:00:00"), False, getter)
    assert cur["alerts"] == [{"id": "ALTK05-1"}] and [x["id"] for x in cur["sources"]] == ["noaa-swpc", "nrcan-swx-atom", "sidc-rwc-products"]
    assert cur["notices"]["items"] and out["notices"]
    contracts.check("swx-current", cur, only=("notices",))
    N.write(tmp, out)
    assert json.load(open(os.path.join(tmp, "notices.json"), encoding="utf-8"))["notices"][0]["id"] == "SIDC-quieta-20310306T0916Z"
    N.write(tmp, None)

    def broken(url, tries=1, timeout=8):
        raise RuntimeError("no network")
    cur = {"sources": []}
    out = N.run(tmp, cur, T("2031-03-06T10:00:00"), False, broken)
    assert "state" in cur["notices"] and all(x["stale"] for x in cur["sources"]) and len(out["notices"]) == 6     # no network: the store still reads
    cur = {}
    assert N.run(os.path.join(tmp, "notices.json"), cur, T("2031-03-06T10:00:00"), False, getter) is None and "notices" not in cur   # a bad folder never raises

print("test_swx_notices: ok")
