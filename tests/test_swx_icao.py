"""ICAO space weather advisories (tools/swx_icao.py) and their place in the space weather file (tools/swx_now.py).
The bulletins written out here are made up in the advisory format. The two files in tests/fixtures/swx_icao/ are real:
ACFJ's HF COM advisories 2026/170 and 2026/171 of 5 Jul 2026, byte for byte as kept in release swx-advisories-2026-07.
Run as a plain script: python tests/test_swx_icao.py"""
import os
import sys
import tempfile
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import contracts  # noqa: E402
import swx_icao as I  # noqa: E402
import swx_now as X  # noqa: E402

T = lambda s: datetime.fromisoformat(s).replace(tzinfo=timezone.utc)  # noqa: E731
NOW = T("2026-12-11T01:53:23")
A1 = """FNXX01 EFKL 100227\r\r\nSWX ADVISORY\r\r\nDTG:              20261210/0227Z\r\r\nSWXC:             PECASUS\r\r\nSWX EFFECT:       GNSS\r\r\n
ADVISORY NR:      2026/201\r\r\nOBS SWX:          10/0216Z SEV S15 W075 - S15 W055 - S30 W055 - S30 W075 - S15 W075\r\r\n
FCST SWX +6 HR:   10/0900Z MOD EQS W075 - W055\r\r\nFCST SWX +12 HR:  10/1500Z NO SWX EXP\r\r\nFCST SWX +18 HR:  10/2100Z NO SWX EXP\r\r\n
FCST SWX +24 HR:  11/0300Z NO SWX EXP\r\r\nRMK:              IONOSPHERIC SCINTILLATION OBSERVED AT\r\r\nLOW LATITUDES.\r\r\n
NXT ADVISORY:     WILL BE ISSUED BY 20261210/0827Z=\r\r\n""".replace("\r\r\n\n", "\r\r\n")
A2 = """FNXX01 EFKL 100629\nSWX ADVISORY\nDTG:              20261210/0627Z\nSWXC:             PECASUS\nSWX EFFECT:       GNSS\n
ADVISORY NR:      2026/202\nNR RPLC:          2026/201\nOBS SWX:          10/0626Z NO SWX EXP\nFCST SWX +6 HR:   10/1300Z NO SWX EXP\n
RMK:              SPACE WEATHER EVENT (IONOSPHERIC\nSCINTILLATION) HAS ENDED.\nNXT ADVISORY:     NO FURTHER ADVISORIES=\n""".replace("\n\n", "\n")
HF = """FNXX02 YMMC 110024\nSWX ADVISORY\nDTG:              20261211/0024Z\nSWXC:             ACFJ\nSWX EFFECT:       HF COM\nADVISORY NR:      2026/300\n
OBS SWX:          11/0024Z MOD HNH MNH EQN E120 - W060\nFCST SWX +6 HR:   11/0700Z NO SWX EXP\nRMK:              SWX EVENT INPR.\n
NXT ADVISORY:     WILL BE ISSUED BY 20261211/0620Z=\n""".replace("\n\n", "\n")
OLD = """FNXX03 UUAG 030800\nSWX ADVISORY\nDTG: 20261003/0800Z\nSWXC: CRC\nSWX EFFECT: RADIATION MOD\nADVISORY NR: 2026/7\n
OBS SWX: 03/0755Z HNH HSH E180 - W180 ABV FL340\nFCST SWX +6 HR: 03/1400Z NOT AVBL\nRMK: NIL\nNXT ADVISORY: WILL BE ISSUED BY 20261003/1400Z=\n""".replace("\n\n", "\n")
TEST = """FNXX01 KWNP 121901\n\nSWX ADVISORY\nDTG: 20261112/1901Z\nSWXC: SWPC\n\nSWX EFFECT: GNSS\nADVISORY NR: 2026/119\nNR RPLC: 2026/118\n
OBS SWX: 13/0100Z  NO SWX EXP \nRMK: TEST TEST TEST. THIS IS A TEST SPACE WEATHER ADVISORY. PLEASE DI\nSREGARD.\nNXT ADVISORY: NO FURTHER ADVISORIES\n"""
FCST = """FNXX01 ZBBB 110100\nSWX ADVISORY\nDTG:20261211/0100Z\nSWXC:CRC\nADVISORY NR:2026/55\nSWX EFFECT:SATCOM\nOBS SWX:11/0100Z NOT AVBL\n
FCST SWX +6 HR:11/0700Z MOD DAYSIDE\nRMK:NIL\nNXT ADVISORY:WILL BE ISSUED BY 20261211/0700Z=\n""".replace("\n\n", "\n")

# the listing: seven offices only, Last-Modified to the minute, and the store name made from both
html = ('<tr><td><a href="fnxx01.efkl..txt">fnxx01.efkl..txt</a></td><td align="right">10-Dec-2026 06:30  </td><td>1</td></tr>'
        '<tr><td><a href="fnxx02.ymmc..txt">fnxx02.ymmc..txt</a></td><td align="right">11-Dec-2026 00:25  </td></tr>'
        '<tr><td><a href="fnxx01.kwbc..txt">fnxx01.kwbc..txt</a></td><td align="right">11-Dec-2026 00:25  </td></tr>')
rows = I.listing(html)
assert [(f, n) for f, n, _ in rows] == [("fnxx01.efkl..txt", "fnxx01.efkl_20261210T0630Z.txt"), ("fnxx02.ymmc..txt", "fnxx02.ymmc_20261211T0025Z.txt")]
assert I.name_time("fnxx01.efkl_20261210T0630Z.txt") == T("2026-12-10T06:30:00") and I.name_time("2026-12-10.swx.json") is None

# one bulletin: fields, wrapped lines, levels and areas
a = I.parse(A1)
assert (a["centre"], a["office"], a["nr"], a["effect"], a["dtg"], a["test"]) == ("PECASUS", "EFKL", "2026/201", "GNSS", "2026-12-10T02:27:00Z", False)
g = a["obs"]["groups"][0]
assert a["obs"]["time"] == "2026-12-10T02:16:00Z" and g["level"] == "SEV" and g["area"]["kind"] == "polygon"
assert g["area"]["lat"] == [-30, -15] and g["area"]["lon"] == [-75, -55] and g["area"]["text"] == "15-30°S, 55-75°W"
assert a["fcst"]["6"]["groups"][0]["level"] == "MOD" and a["fcst"]["12"]["state"] == "NO SWX EXP" and a["next"] == "2026-12-10T08:27:00Z"
assert "LOW LATITUDES" in a["rmk"]
h = I.parse(HF)["obs"]["groups"][0]["area"]
assert h["kind"] == "bands" and h["lat"] == [0, 90] and h["lon"] == [120, -60] and h["text"] == "0-90°N, 120°E to 60°W"
o = I.parse(OLD)
assert o["obs"]["groups"][0]["level"] == "MOD" and o["obs"]["groups"][0]["area"]["text"] == "60-90°N and 60-90°S, all longitudes above FL340"
assert I.parse(TEST)["test"] is True and I.parse("FNXX01 KWNP 1\nnothing") is None
assert I.parse(FCST)["fcst"]["6"]["groups"][0]["area"]["kind"] == "dayside"
# the sunlit and dark halves in both wordings: DAYSIDE and NIGHTSIDE (since Amendment 82), DAYLIGHT SIDE (before it)
assert [I.area(t)["kind"] for t in ("DAYSIDE", "NIGHTSIDE", "DAYLIGHT SIDE", "DAYLIGHT  SIDE", "NIGHT SIDE")] == ["dayside", "nightside", "dayside", "dayside", None]
OLD_DAY = OLD.replace("SWX EFFECT: RADIATION MOD", "SWX EFFECT: HF COM MOD").replace("HNH HSH E180 - W180 ABV FL340", "DAYLIGHT SIDE")
od = I.parse(OLD_DAY)["obs"]["groups"][0]                 # the older format: the level on the SWX EFFECT line, the area alone after the time
assert (od["level"], od["area"]["kind"], od["area"]["raw"], od["area"]["text"]) == ("MOD", "dayside", "DAYLIGHT SIDE", "the dayside")
assert I.area("EQN EQS E090 - E150")["kind"] == "bands"   # a remark's "STRONGER ON THE DAYSIDE" is not part of an area
# two real bulletins (ACFJ, 5 Jul 2026): the advisory that gave the level and area, and the one that ended the event
FX = os.path.join(ROOT, "tests", "fixtures", "swx_icao")
real = [(n, open(os.path.join(FX, n), "rb").read().decode("utf-8")) for n in sorted(os.listdir(FX))]
assert [n for n, _ in real] == ["fnxx01.ymmc_20260705T0025Z.txt", "fnxx02.ymmc_20260705T0236Z.txt"]
r1 = I.parse(real[0][1])
rg = r1["obs"]["groups"][0]
assert (r1["centre"], r1["office"], r1["nr"], r1["effect"], r1["dtg"], r1["test"]) == ("ACFJ", "YMMC", "2026/170", "HF COM", "2026-07-05T00:24:00Z", False)
assert (rg["level"], rg["area"]["raw"], rg["area"]["kind"], rg["area"]["lat"], rg["area"]["lon"]) == ("MOD", "HNH MNH EQN E120-W060", "bands", [0, 90], [120, -60])
assert rg["area"]["text"] == "0-90°N, 120°E to 60°W" and r1["next"] == "2026-07-05T06:20:00Z"
radv, rtests = I.collect(real)
rev = I.events(radv, T("2026-07-05T03:00:00"))
assert len(rev) == 1 and not rtests and rev[0]["advisories"] == ["2026/170", "2026/171"] and rev[0]["status"] == "ended"
assert (rev[0]["level"], rev[0]["area_icao"], rev[0]["valid_from"], rev[0]["valid_to"]) == ("MOD", "HNH MNH EQN E120-W060", "2026-07-05T00:24:00Z", "2026-07-05T02:36:00Z")
assert I.events(I.collect(real[:1])[0], T("2026-07-05T01:00:00"))[0]["status"] == "in force"

# keeping every bulletin: a second read stores nothing twice; a page that is not an advisory is refused
with tempfile.TemporaryDirectory() as t:
    served = {I.LISTING: html.encode(), I.LISTING + "fnxx01.efkl..txt": A1.encode(), I.LISTING + "fnxx02.ymmc..txt": b"<html>busy</html>"}
    cap = I.capture(t, lambda u: served[u])
    assert cap["new"] == ["fnxx01.efkl_20261210T0630Z.txt"] and len(cap["failed"]) == 1 and cap["listed"] == 2
    assert open(os.path.join(t, cap["new"][0]), "rb").read() == A1.encode()          # byte for byte
    served[I.LISTING + "fnxx02.ymmc..txt"] = HF.encode()
    assert I.capture(t, lambda u: served[u])["new"] == ["fnxx02.ymmc_20261211T0025Z.txt"]
    assert [n for n, _ in I.read_store(t)] == ["fnxx01.efkl_20261210T0630Z.txt", "fnxx02.ymmc_20261211T0025Z.txt"]
    try:
        I.capture(t, lambda u: b"<html>moved</html>")
        raise SystemExit("an empty listing must raise")
    except RuntimeError:
        pass

# events: advisories linked by NR RPLC; observed levels only; tests left out
files = [("fnxx01.efkl_20261210T0228Z.txt", A1), ("fnxx01.efkl_20261210T0630Z.txt", A2), ("fnxx01.egrr_20261210T0631Z.txt", A2),
         ("fnxx02.ymmc_20261211T0025Z.txt", HF), ("fnxx03.uuag_20261003T0800Z.txt", OLD), ("fnxx01.kwnp_20261112T1903Z.txt", TEST),
         ("fnxx01.zbbb_20261211T0100Z.txt", FCST)]
adv, tests = I.collect(files)
assert len(adv) == 5 and len(tests) == 1                         # the copy sent by a second office counts once
ev = {e["id"]: e for e in I.events(adv, NOW)}
p = ev["PECASUS-2026/201"]
assert (p["level"], p["status"], p["valid_from"], p["valid_to"], p["observed"]) == ("SEV", "ended", "2026-12-10T02:16:00Z", "2026-12-10T06:26:00Z", True)
assert p["advisories"] == ["2026/201", "2026/202"] and p["area_box"] == {"lat": [-30, -15], "lon": [-75, -55], "kind": "polygon"}
assert p["text"] == ("PECASUS observed severe (SEV) GNSS effects over 15-30°S, 55-75°W from 02:16 UTC 10 Dec 2026, "
                     "ended 06:26 UTC 10 Dec 2026 (advisories 2026/201 and 2026/202).")
assert ev["ACFJ-2026/300"]["status"] == "in force" and ev["ACFJ-2026/300"]["valid_to"] is None
c = ev["CRC-2026/7"]
assert c["status"] == "no later advisory on file" and c["next_due"] == "2026-10-03T14:00:00Z" and "one was due by 14:00 UTC 3 Oct 2026" in c["text"]
f = ev["CRC-2026/55"]
assert f["level"] is None and f["forecast_level"] == "MOD" and f["observed"] is False and "forecast moderate (MOD) SATCOM effects" in f["text"]
assert I.overlaps(p, T("2026-12-10T00:00:00"), T("2026-12-11T00:00:00"), NOW) and not I.overlaps(p, T("2026-12-11T00:00:00"), T("2026-12-12T00:00:00"), NOW)
assert not I.overlaps(c, T("2026-12-10T00:00:00"), T("2026-12-11T00:00:00"), NOW)       # a lapsed event is not carried forward

# in the space weather file: seven days of events, effect lines quote the centre, and silence is never "none in force"
FIX = os.path.join(ROOT, "tests", "fixtures", "swx_now")
raw, meta = X.fetch_all(raw_dir=FIX, now=NOW)
icao = {"events": I.events(adv, NOW), "tests": 1, "bulletins": 6, "error": None, "new": []}
cur = X.build(raw, meta, NOW, icao=icao)
ids = [a["id"] for a in cur["advisories"]]
assert set(ids) == {"PECASUS-2026/201", "ACFJ-2026/300", "CRC-2026/55"} and "advisories_state" not in cur     # the October event is older than 7 days
assert cur["advisories_meta"]["tests_left_out"] == 1 and cur["advisories_meta"]["complete_from"] == "2026-12-11"
assert cur["advisories"][0]["files"][0].startswith("https://github.com/metacog-osint/noise-floor/releases/download/swx-advisories-2026-12/fnxx0")
e = cur["effects"]
assert e["hf"]["level"] == "icao" and e["hf"]["rules"] == ["icao_hf_mod"]
assert e["hf"]["text"].endswith("ACFJ reports moderate (MOD) HF radio effects over 0-90°N, 120°E to 60°W (ICAO advisory 2026/300).")
assert e["gnss"]["level"] == "none" and e["gnss"]["text"].endswith("No ICAO space weather centre has a GNSS advisory in force.")
assert e["satcom"]["text"].endswith("No ICAO space weather centre has a SATCOM advisory in force.")     # a forecast is not an observed effect
assert "ICAO" not in e["spacecraft"]["text"]
assert [s["id"] for s in cur["sources"]][-1] == "icao-swx-advisories" and cur["sources"][-1]["stale"] is False
contracts.check("swx-current", cur, only=("advisories",))
lost = X.build(raw, meta, NOW, icao=dict(icao, error="HTTP 503"))
assert "not read this run" in lost["advisories_state"] and "ICAO" not in lost["effects"]["gnss"]["text"] and lost["sources"][-1]["stale"] is True
none = X.build(raw, meta, NOW)
assert none["advisories"] == [] and none["advisories_state"] == "not collected this run" and "ICAO" not in none["effects"]["hf"]["text"]
print("test_swx_icao: ok")
