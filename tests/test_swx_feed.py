"""Space weather status items in the feed (tools/swx_feed.py): one per UTC day, per NOAA scale episode and per ICAO
advisory series, read from the space weather file. The values, series and bulletins here are made up; none is real.
Run as a plain script: python tests/test_swx_feed.py"""
import copy
import csv
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.join(ROOT, "doctrine", "kit", "python"))
import feed_history  # noqa: E402
import feed_v2  # noqa: E402
import swx_feed as F  # noqa: E402
import swx_icao as I  # noqa: E402
import swx_now as X  # noqa: E402
import swx_series as SER  # noqa: E402
from kitlint import lint_filled  # noqa: E402
from tic_doctrine import contract, lint, registers  # noqa: E402

T = lambda s: datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)  # noqa: E731
NOW = T("2026-12-11T19:40:00Z")
GEN = "2026-12-11T19:28:43Z"
SCALES = json.load(open(os.path.join(ROOT, "registry", "noaa_scales.json"), encoding="utf-8"))
REGS = registers.ids(Path(ROOT) / "doctrine")
BOARD = {"freshness": {"aircraft_day": "2026-12-10"}, "summary": "No areas with GPS interference on 10 Dec 2026.", "brief": "Quiet."}
SILENT = lambda *a: None  # noqa: E731


def day_row(day, complete=True, g=0, r=0, s=0, kp=2.33, ap=6, f107=119.0):
    return {"day": day, "complete": complete, "g_max": g, "r_max": r, "s_max": s, "kp_max": kp, "ap": ap, "f107": f107,
            "icao_gnss": False}


def day_rec(day, n_kp=8, kind="observed", kp=2.33):
    return {"contract": "nf-swx/1", "rev": 2, "day": day, "complete": n_kp == 8,
            "kp": [{"start": f"{day}T{3 * i:02d}:00:00Z", "kp": kp, "kind": kind, "g": 0} for i in range(n_kp)],
            "kp_max": kp, "flare_max": {"class": "C2.0", "time": f"{day}T08:17:00Z"}, "pfu_10mev_max": 0.362}


def quiet(gen=GEN):
    """A quiet file as tools/swx_now.py writes it, cut to the keys the feed items read."""
    hours = [f"2026-12-09T{h:02d}:00:00Z" for h in (20, 21)] + [f"2026-12-10T{h:02d}:00:00Z" for h in range(0, 18)] \
        + [f"2026-12-11T{h:02d}:00:00Z" for h in range(0, 18)]
    cur = {"contract": "nf-swx/1", "generated": gen, "valid_for_s": 10800,
           "episodes": [], "episodes_rule": SER.RULE, "episodes_series": {"G": True, "R": True, "S": True},
           "advisories": [], "advisories_meta": {"listing_read": gen, "complete_from": "2026-12-09"},
           "scintillation": {"s4_nowcast": {"hourly": [{"valid": h, "global_max": 0.21} for h in hours]}},
           "usual": {"since": "2020-01-01", "kp": {"median": 1.67, "p90": 3.67, "g1_days_pct": 13.5, "g2_days_pct": 4.4,
                                                    "g3_days_pct": 1.8, "g4_days_pct": 0.7}},
           "sources": [{"id": "noaa-swpc", "fetched": gen, "stale": False}, {"id": "esa-swe-scint", "fetched": "2026-12-11T18:56:00Z"},
                       {"id": "gfz-kp", "fetched": "2026-12-11T03:01:23Z"}, {"id": "icao-swx-advisories", "fetched": gen}]}
    index = {"contract": "nf-swx/1", "generated": gen,
             "days": [day_row("2026-12-08"), day_row("2026-12-09"), day_row("2026-12-10"),
                      day_row("2026-12-11", complete=False, kp=3.0, ap=8, f107=None)]}
    days = {"2026-12-08": day_rec("2026-12-08"), "2026-12-09": day_rec("2026-12-09"), "2026-12-10": day_rec("2026-12-10"),
            "2026-12-11": day_rec("2026-12-11", n_kp=7, kind="estimated", kp=3.0)}
    return {"current": cur, "index": index, "days": days, "scales": SCALES}


def put(site, swx):
    """Write the parts as SITE/data/swx files, the way the deploy leaves them."""
    out = os.path.join(site, "data", "swx")
    os.makedirs(os.path.join(out, "days"), exist_ok=True)
    for name, part in (("current.json", swx["current"]), ("index.json", swx["index"]), ("scales.json", swx["scales"])):
        if part is not None:
            json.dump(part, open(os.path.join(out, name), "w", encoding="utf-8"))
    for d, rec in swx["days"].items():
        json.dump(rec, open(os.path.join(out, "days", f"{d}.json"), "w", encoding="utf-8"))


def props(items):
    return {f["properties"]["id"]: f["properties"] for f in items}


def aged(swx, now):
    """The same file, written six minutes before a build at `now`."""
    out = copy.deepcopy(swx)
    out["current"]["generated"] = out["index"]["generated"] = F._z(now - timedelta(minutes=6))
    return out


def fresh(now):
    """A quiet file written six minutes before a build at `now`, with the seven days to `now` in its index as
    tools/swx_now.py marks them: a day is complete six hours after its end."""
    swx = aged(quiet(), now)
    rows, days = [], {}
    for back in range(6, -1, -1):
        d = (now - timedelta(days=back)).date().isoformat()
        done = now >= T(f"{d}T00:00:00Z") + timedelta(days=1, hours=6)
        rows.append(day_row(d, complete=done))
        days[d] = day_rec(d, n_kp=8 if done else 7)
    swx["index"]["days"], swx["days"] = rows, days
    return swx


def covered_until(p, at):
    """How a reader that takes a feed's newest item as the feed's freshness counts one item at time `at`: its
    data_as_of, or the end of its UTC day when it is date-only, never later than `at`."""
    t = T(p["data_as_of"])
    return min(t + timedelta(days=1), at) if p.get("data_as_of_precision") == "day" else t


def clean(items):
    """Every item: the shape the feed's readers expect, and no problem of any kind under the kit's check."""
    for f in items:
        p = f["properties"]
        built = T(p["published_at"])                    # nothing is newer than the start of the build's UTC day
        midnight = built.replace(hour=0, minute=0, second=0)
        assert covered_until(p, built) <= midnight and covered_until(p, built + timedelta(days=9)) <= midnight, p["id"]
        assert f["geometry"] is None and p["precision_class"] == "none" and p["countries"] == [], p["id"]
        assert p["kind"] == "observation" and p["tier"] == "routine" and "baseline_ref" not in p, p["id"]
        assert p["subject_id"] == p["id"] and p["id"].startswith("noisefloor-swx-"), p["id"]
        assert p["requirement_ids"] == ["NF-PIR-3", "NF-EEI-5"] and p["ncf"] == ["provide_pnt"], p["id"]
        assert p["visual"]["url"] == "https://noisefloor.theintelligence.company/space", p["id"]
        assert {s["id"] for s in p["sources"]} <= {"noaa-swpc", "icao-swx-advisories", "esa-swe-scint", "gfz-kp"}, p["id"]
        assert all(s["publisher"] and s["licence"] and s["grade"] and s["accessed_at"] and s["url"] for s in p["sources"]), p["id"]
        assert p["data_as_of"] <= p["published_at"] and p.get("last_change_at", "") <= p["published_at"], p["id"]
        problems = contract.check(f, REGS, rev="2.1")
        assert not problems, (p["id"], problems)
        low = (p["title"] + " " + p["summary"]).lower()
        for word in ("caused", "because of", "explains", "due to", "jamming", "interference"):
            assert word not in low, (p["id"], word)


# ---- a quiet file: one item per UTC day, nothing else
def test_quiet():
    items = F.build(quiet(), NOW, report=SILENT)
    by = props(items)
    assert sorted(by) == ["noisefloor-swx-day-2026-12-09", "noisefloor-swx-day-2026-12-10"], sorted(by)   # finished days only
    clean(items)
    for day in ("2026-12-09", "2026-12-10"):                     # a quiet day: exactly one item, a day item
        assert [i for i in by if day in i] == [f"noisefloor-swx-day-{day}"]
        p = by[f"noisefloor-swx-day-{day}"]
        assert p["data_as_of"] == f"{day}T00:00:00Z" and p["data_as_of_precision"] == "day"
        assert p["event_start"] == p["event_end"] == f"{day}T00:00:00Z" and p["event_time_precision"] == "day"
        assert p["last_change"] == "none" and "last_change_at" not in p and p["status_class"] == "assessed"
        assert "below G1, R1 and S1 on NOAA's scales" in p["title"]
        assert "NOAA's classification" in p["summary"] and "not a departure from a usual level" in p["summary"]
    done = by["noisefloor-swx-day-2026-12-10"]
    assert done["title"] == "Space weather on 10 Dec 2026: below G1, R1 and S1 on NOAA's scales; largest Kp 2.33", done["title"]
    assert "is finished" in done["summary"] and done["coverage_fraction"] == 1.0
    assert "complete" not in done["measures"] and "values_up_to" not in done["measures"]
    assert "F10.7) was 119 sfu" in done["summary"] and "(Ap) was 6" in done["summary"]
    assert "No ICAO space weather advisory is on file for the day." in done["summary"]
    assert "a model output, not a measurement" in done["summary"]
    assert "no cells at or above 0.5 in the 18 captured hours of the day (highest modelled value 0.21)" in done["summary"]
    assert [s["id"] for s in done["sources"]] == ["noaa-swpc", "icao-swx-advisories", "esa-swe-scint", "gfz-kp"]
    assert done["measure"] == {"name": "kp_max", "value": 2.33, "unit": "largest 3-hour planetary Kp of the UTC day (0 to 9), from NOAA"}
    assert done["measures"]["s4_modelled"] == {"hours_captured": 18, "hours_at_or_above_050": 0, "max": 0.21}
    # the day in progress has no item, whatever the file says of it; nor has a day that ended and is not complete yet
    wrong = quiet()
    wrong["index"]["days"][3]["complete"] = True
    assert sorted(props(F.build(wrong, NOW, report=SILENT))) == sorted(by)
    small = T("2026-12-12T03:00:00Z")                            # 11 Dec ended three hours ago: still not complete
    assert sorted(props(F.build(aged(quiet(), small), small, report=SILENT))) == ["noisefloor-swx-day-2026-12-10"]
    morning = T("2026-12-12T06:10:00Z")                          # complete six hours after its end: the item appears
    nxt = F.build(fresh(morning), morning, report=SILENT)
    clean(nxt)
    assert sorted(props(nxt)) == ["noisefloor-swx-day-2026-12-10", "noisefloor-swx-day-2026-12-11"]
    assert props(nxt)["noisefloor-swx-day-2026-12-11"]["data_as_of"] == "2026-12-11T00:00:00Z"
    est = fresh(morning)                                         # a finished day that still rests on NOAA's estimates says so
    est["days"]["2026-12-11"] = day_rec("2026-12-11", kind="estimated")
    assert "NOAA's estimate for some windows" in props(F.build(est, morning, report=SILENT))["noisefloor-swx-day-2026-12-11"]["summary"]
    nof = fresh(morning)
    nof["index"]["days"][-2]["f107"] = None
    assert "No F10.7 value" in props(F.build(nof, morning, report=SILENT))["noisefloor-swx-day-2026-12-11"]["summary"]
    # the oldest carried day: the file holds only its last captured hours, so the modelled S4 is not stated for it
    old = by["noisefloor-swx-day-2026-12-09"]
    assert "ESA's modelled S4 nowcast: not stated for the day" in old["summary"] and old["measures"]["s4_modelled"] is None
    assert "esa-swe-scint" not in [s["id"] for s in old["sources"]]
    # every source is in the source register, cleared for use
    register = {r["id"]: r for r in csv.DictReader(open(os.path.join(ROOT, "registry", "sources.csv"), encoding="utf-8"))}
    assert all(register[s["id"]]["use"] == "ingest" for s in (F.NOAA, F.ESA, F.GFZ, F.ICAO))
    # the same inputs give the same items, byte for byte
    assert json.dumps(items, sort_keys=True) == json.dumps(F.build(quiet(), NOW, report=SILENT), sort_keys=True)
    # a later build of the same day keeps every id
    later = F.build(quiet("2026-12-11T21:31:00Z"), T("2026-12-11T21:35:00Z"), report=SILENT)
    assert sorted(props(later)) == sorted(by)


def test_day_values():
    """Levels in NOAA's words, a scale with no value, modelled S4 at or above 0.5, advisories before the record began."""
    swx = quiet()
    swx["index"]["days"][2] = day_row("2026-12-10", g=3, r=1, s=None, kp=7.33)
    swx["current"]["scintillation"]["s4_nowcast"]["hourly"][3]["global_max"] = 0.505        # 10 Dec 01:00
    swx["current"]["advisories_meta"]["complete_from"] = "2026-12-11"
    items = F.build(swx, NOW, report=SILENT)
    clean(items)
    p = props(items)["noisefloor-swx-day-2026-12-10"]
    assert p["title"] == ("Space weather on 10 Dec 2026: highest levels on NOAA's scales G3 (strong), R1 (minor), no reading; "
                          "largest Kp 7.33"), p["title"]
    assert "geomagnetic storms G3 (strong) (largest 3-hour planetary Kp 7.33)" in p["summary"]
    assert "solar radiation storms no reading" in p["summary"] and "below S1" not in p["summary"]      # never quiet for no value
    assert "had cells at or above 0.5 in 1 of the 18 captured hours of the day (highest modelled value 0.505)" in p["summary"]
    assert "not known for the day (the file keeps the centres' advisories from 11 Dec 2026)" in p["summary"]
    assert "icao-swx-advisories" not in [s["id"] for s in p["sources"]] and p["measures"]["icao_advisories_on_file"] is None
    assert p["tier"] == "routine" and "baseline_ref" not in p                                # G3 is still routine
    swx["index"]["days"][2] = {"day": "2026-12-10", "complete": True, "g_max": None, "r_max": None, "s_max": None}
    assert "noisefloor-swx-day-2026-12-10" not in props(F.build(swx, NOW, report=SILENT))     # nothing read: no item


# ---- NOAA scale episodes
def episodes():
    kp = [{"start": f"2026-12-10T{h:02d}:00:00Z", "kp": k, "kind": "observed"} for h, k in
          ((0, 2.0), (3, 5.33), (6, 7.33), (9, 6.0), (12, 4.33), (15, 2.0))]
    kp += [{"start": "2026-12-11T15:00:00Z", "kp": 2.0, "kind": "observed"}, {"start": "2026-12-11T18:00:00Z", "kp": 5.0, "kind": "estimated"}]
    xr = [(T("2026-12-11T14:30:00Z") + timedelta(minutes=i), v) for i, v in enumerate((2e-6, 1.2e-5, 2.3e-5, 1.1e-5, 4e-6))]
    return SER.episodes(kp, xr, [])


def test_episodes():
    swx = quiet()
    swx["current"]["episodes"] = episodes()
    assert [(e["id"], e["end"]) for e in swx["current"]["episodes"]] == [
        ("G-2026-12-11T18:00Z", None), ("R-2026-12-11T14:31Z", "2026-12-11T14:34:00Z"), ("G-2026-12-10T03:00Z", "2026-12-10T12:00:00Z")]
    items = F.build(swx, NOW, report=SILENT)
    clean(items)
    by = props(items)
    eps = sorted(i for i in by if "-episode-" in i)
    assert eps == ["noisefloor-swx-episode-g-20261210T0300Z"], eps   # the one that ended before the day in progress
    g = by["noisefloor-swx-episode-g-20261210T0300Z"]
    assert g["title"] == "G3 (strong) geomagnetic storm on NOAA's scale, from 03:00 UTC on 10 Dec 2026", g["title"]
    assert "NOAA's space weather scales class this as G3 (strong), the highest level reached in a spell at G1 or above" in g["summary"]
    assert "reached 7.33" in g["summary"]
    assert "Start: 03:00 UTC on 10 Dec 2026. Peak: the 3 hours from 06:00 UTC on 10 Dec 2026. End: 12:00 UTC on 10 Dec 2026." in g["summary"]
    noaa = " ".join(f"{e['label']} {e['text']}" for e in SCALES["levels"]["G3"]["effects"])
    assert f"NOAA's description of G3 (Strong), in NOAA's words: \"{noaa}\"" in g["summary"]     # word for word, as NOAA's
    assert f"\"{SCALES['levels']['G3']['frequency']}\"" in g["summary"] and "none of it was measured here" in g["summary"]
    assert "1.8% of UTC days since 1 Jan 2020 had a highest Kp at G3 or above (GFZ Potsdam's Kp index)" in g["summary"]
    assert [s["id"] for s in g["sources"]] == ["noaa-swpc", "gfz-kp"] and g["status_class"] == "assessed"
    assert g["data_as_of"] == "2026-12-10T12:00:00Z" and "data_as_of_precision" not in g
    assert g["event_start"] == "2026-12-10T03:00:00Z" and g["event_end"] == "2026-12-10T12:00:00Z" and "event_time_precision" not in g
    assert g["last_change"] == "ended" and g["last_change_at"] == "2026-12-10T12:00:00Z"
    assert g["measure"]["value"] == 3 and g["measures"]["value_max"] == 7.33 and g["measures"]["scale"] == "G"
    # an episode that ended in the day in progress waits for the next UTC day; one still open has no item at all
    last, first = T("2026-12-11T23:59:59Z"), T("2026-12-12T00:00:00Z")
    assert sorted(i for i in props(F.build(aged(swx, last), last, report=SILENT)) if "-episode-" in i) == eps
    after = F.build(aged(swx, first), first, report=SILENT)
    clean(after)
    assert sorted(i for i in props(after) if "-episode-" in i) == eps + ["noisefloor-swx-episode-r-20261211T1431Z"]
    r = props(after)["noisefloor-swx-episode-r-20261211T1431Z"]
    assert r["title"] == "R1 (minor) radio blackout on NOAA's scale, from 14:31 UTC on 11 Dec 2026", r["title"]
    assert "reached 2.3e-05 W/m2, a class M2.3 solar flare" in r["summary"] and "Peak: 14:32 UTC on 11 Dec 2026." in r["summary"]
    assert [s["id"] for s in r["sources"]] == ["noaa-swpc"]
    assert r["data_as_of"] == r["event_end"] == r["last_change_at"] == "2026-12-11T14:34:00Z" and r["last_change"] == "ended"
    days_on = T("2026-12-14T09:00:00Z")                          # the open one: no item, however long it runs
    assert not [i for i in props(F.build(aged(swx, days_on), days_on, report=SILENT)) if "-episode-g-20261211" in i]
    # one that ended on the stroke of midnight is of the finished day, and rests on NOAA's estimates in words
    kp = [{"start": "2026-12-11T15:00:00Z", "kp": 2.0, "kind": "observed"}, {"start": "2026-12-11T18:00:00Z", "kp": 5.0, "kind": "observed"},
          {"start": "2026-12-11T21:00:00Z", "kp": 5.33, "kind": "estimated"}, {"start": "2026-12-12T00:00:00Z", "kp": 3.0, "kind": "estimated"}]
    mid = quiet()
    mid["current"]["episodes"] = SER.episodes(kp, [], [])
    edge = F.build(aged(mid, first + timedelta(minutes=5)), first + timedelta(minutes=5), report=SILENT)
    clean(edge)
    e = props(edge)["noisefloor-swx-episode-g-20261211T1800Z"]
    assert e["data_as_of"] == "2026-12-12T00:00:00Z" and "NOAA's estimates, which NOAA may revise" in e["summary"]
    assert "the highest level reached in a spell at G1 or above" in e["summary"] and "End: 00:00 UTC on 12 Dec 2026." in e["summary"]
    # the same inputs give the same ids and items
    assert json.dumps(items, sort_keys=True) == json.dumps(F.build(swx, NOW, report=SILENT), sort_keys=True)
    # an ended episode leaves 72 hours after its end; one under way before NOAA's series began has no start, so no item
    kept, late = T("2026-12-13T12:00:00Z"), T("2026-12-13T12:00:01Z")
    assert "noisefloor-swx-episode-g-20261210T0300Z" in props(F.build(aged(swx, kept), kept, report=SILENT))
    assert "noisefloor-swx-episode-g-20261210T0300Z" not in props(F.build(aged(swx, late), late, report=SILENT))
    swx["current"]["episodes"][2]["start_truncated"] = True
    assert "noisefloor-swx-episode-g-20261210T0300Z" not in props(F.build(swx, NOW, report=SILENT))
    # without the scales text the item still stands, with no quotation
    bare = dict(aged(swx, first), scales=None)
    assert "NOAA's description" not in props(F.build(bare, first, report=SILENT))["noisefloor-swx-episode-r-20261211T1431Z"]["summary"]


# ---- ICAO advisories
A1 = """FNXX01 EFKL 100227\nSWX ADVISORY\nDTG:              20261210/0227Z\nSWXC:             PECASUS\nSWX EFFECT:       GNSS\n
ADVISORY NR:      2026/201\nOBS SWX:          10/0216Z SEV S15 W075 - S15 W055 - S30 W055 - S30 W075 - S15 W075\n
FCST SWX +6 HR:   10/0900Z MOD EQS W075 - W055\nRMK:              IONOSPHERIC SCINTILLATION OBSERVED AT\nLOW LATITUDES.\n
NXT ADVISORY:     WILL BE ISSUED BY 20261210/0827Z=\n""".replace("\n\n", "\n")
A2 = """FNXX01 EFKL 100629\nSWX ADVISORY\nDTG:              20261210/0627Z\nSWXC:             PECASUS\nSWX EFFECT:       GNSS\n
ADVISORY NR:      2026/202\nNR RPLC:          2026/201\nOBS SWX:          10/0626Z NO SWX EXP\nFCST SWX +6 HR:   10/1300Z NO SWX EXP\n
RMK:              SPACE WEATHER EVENT (IONOSPHERIC\nSCINTILLATION) HAS ENDED.\nNXT ADVISORY:     NO FURTHER ADVISORIES=\n""".replace("\n\n", "\n")
HF = """FNXX02 YMMC 111624\nSWX ADVISORY\nDTG:              20261211/1624Z\nSWXC:             ACFJ\nSWX EFFECT:       HF COM\nADVISORY NR:      2026/300\n
OBS SWX:          11/1624Z MOD HNH MNH EQN E120 - W060\nFCST SWX +6 HR:   11/2300Z NO SWX EXP\nRMK:              SWX EVENT INPR.\n
NXT ADVISORY:     WILL BE ISSUED BY 20261211/2220Z=\n""".replace("\n\n", "\n")
FCST = """FNXX01 ZBBB 111700\nSWX ADVISORY\nDTG:20261211/1700Z\nSWXC:CRC\nADVISORY NR:2026/55\nSWX EFFECT:SATCOM\nOBS SWX:11/1700Z NOT AVBL\n
FCST SWX +6 HR:11/2300Z MOD DAYSIDE\nRMK:NIL\nNXT ADVISORY:WILL BE ISSUED BY 20261211/2300Z=\n""".replace("\n\n", "\n")


def advisories(now=None):
    """The file's `advisories` from made-up bulletins, through the code that writes the file."""
    now = now or T(GEN)
    files = [("fnxx01.efkl_20261210T0230Z.txt", A1), ("fnxx01.efkl_20261210T0630Z.txt", A2),
             ("fnxx02.ymmc_20261211T1625Z.txt", HF), ("fnxx01.zbbb_20261211T1701Z.txt", FCST)]
    adv, tests = I.collect(files)
    icao = {"events": I.events(adv, now), "tests": len(tests), "bulletins": len(adv), "error": None, "new": []}
    return X.advisories_block(icao, now)[0]


def test_advisories():
    swx = quiet()
    swx["current"]["advisories"] = advisories()
    items = F.build(swx, NOW, report=SILENT)
    clean(items)
    by = props(items)
    adv = sorted(i for i in by if "-advisory-" in i)
    assert adv == ["noisefloor-swx-advisory-pecasus-2026-201"], adv     # the ended series; the two in force have no item
    p = by["noisefloor-swx-advisory-pecasus-2026-201"]                                     # two advisories, one item
    assert p["title"] == "ICAO space weather advisory 2026/201 from PECASUS: severe (SEV) GNSS effects observed, ended", p["title"]
    assert "PECASUS observed severe (SEV) GNSS effects over" in p["summary"] and "ended 06:26 UTC 10 Dec 2026" in p["summary"]
    assert "As the centre coded it: effect GNSS; area S15 W075 - S15 W055 - S30 W055 - S30 W075 - S15 W075." in p["summary"]
    assert "Advisories in this series: 2026/201, 2026/202; the latest was issued 06:27 UTC on 10 Dec 2026." in p["summary"]
    assert "the classification of the issuing centre (PECASUS consortium" in p["summary"] and "Noisefloor measured none of it" in p["summary"]
    assert p["status_class"] == "reported" and [s["id"] for s in p["sources"]] == ["icao-swx-advisories"]
    assert p["sources"][0]["publisher"].startswith("PECASUS consortium") and p["sources"][0]["independence_group"] == "icao-pecasus"
    assert p["data_as_of"] == "2026-12-10T06:27:00Z" and p["event_start"] == "2026-12-10T02:16:00Z" and p["event_end"] == "2026-12-10T06:26:00Z"
    assert p["last_change"] == "ended" and p["last_change_at"] == "2026-12-10T06:26:00Z"
    assert p["archive_url"].endswith("/swx-advisories-2026-12/fnxx01.efkl_20261210T0630Z.txt"), p["archive_url"]
    assert p["measures"]["level"] == "SEV" and p["measures"]["advisories"] == ["2026/201", "2026/202"]
    # a series in force has no item, also in the first hours of the next UTC day, when its newest advisory is of a finished day
    first = T("2026-12-12T00:10:00Z")
    assert sorted(i for i in props(F.build(aged(swx, first), first, report=SILENT)) if "-advisory-" in i) == adv
    # the next morning the two series have no later advisory on file though one was due: each is carried as that
    morning = T("2026-12-12T08:00:00Z")
    nxt = fresh(morning)
    nxt["current"]["advisories"] = advisories(morning)
    later = F.build(nxt, morning, report=SILENT)
    clean(later)
    by2 = props(later)
    assert sorted(i for i in by2 if "-advisory-" in i) == ["noisefloor-swx-advisory-acfj-2026-300", "noisefloor-swx-advisory-crc-2026-55",
                                                         "noisefloor-swx-advisory-pecasus-2026-201"]      # one item per series
    hf = by2["noisefloor-swx-advisory-acfj-2026-300"]
    assert hf["title"] == ("ICAO space weather advisory 2026/300 from ACFJ: moderate (MOD) HF radio effects observed, "
                           "no later advisory on file"), hf["title"]
    assert hf["data_as_of"] == "2026-12-11T16:24:00Z" and "one was due by 22:20 UTC 11 Dec 2026" in hf["summary"]
    assert hf["last_change"] == "new" and hf["last_change_at"] == "2026-12-11T16:24:00Z" and "event_end" not in hf
    # a level the centre only forecast is called a forecast, and the item stays an observation of what the centre stated
    fc = by2["noisefloor-swx-advisory-crc-2026-55"]
    assert fc["title"] == ("ICAO space weather advisory 2026/55 from CRC: moderate (MOD) SATCOM effects forecast, none observed, "
                           "no later advisory on file"), fc["title"]
    assert "The level is the centre's forecast, not an observation." in fc["summary"] and fc["kind"] == "observation"
    assert fc["measures"]["level"] is None and fc["measures"]["forecast_level"] == "MOD" and fc["data_as_of"] == "2026-12-11T17:00:00Z"
    # the day items name the series in force in each day, with the level as the highest of the whole series
    assert "1 ICAO space weather advisory series on file for the day" in by["noisefloor-swx-day-2026-12-10"]["summary"]
    assert "the highest level of the whole series, which can run past the day: PECASUS 2026/201 (GNSS, severe (SEV) observed)" \
        in by["noisefloor-swx-day-2026-12-10"]["summary"]
    day = by2["noisefloor-swx-day-2026-12-11"]
    assert "2 ICAO space weather advisory series on file for the day" in day["summary"] and day["measures"]["icao_advisories_on_file"] == 2
    assert "CRC 2026/55 (SATCOM, moderate (MOD) forecast, none observed)" in day["summary"]
    # the id holds as the series gains an advisory
    assert json.dumps(items, sort_keys=True) == json.dumps(F.build(swx, NOW, report=SILENT), sort_keys=True)
    # when the centres' list was not read, nothing is said of a series that has not ended; the ended one stays
    nxt["current"]["advisories_state"] = "NOAA's listing was not read this run; the list comes from the bulletins kept earlier"
    kept = props(F.build(nxt, morning, report=SILENT))
    assert sorted(i for i in kept if "-advisory-" in i) == ["noisefloor-swx-advisory-pecasus-2026-201"]
    assert "not known for the day (the centres' list was not read for this file)" in kept["noisefloor-swx-day-2026-12-11"]["summary"]
    # an ended series waits for the UTC day after its last advisory, and leaves 72 hours after its end
    for t, there in (("2026-12-10T23:59:59Z", False), ("2026-12-11T00:00:00Z", True), ("2026-12-13T06:26:00Z", True), ("2026-12-13T06:26:01Z", False)):
        got = props(F.build(aged(swx, T(t)), T(t), report=SILENT))
        assert ("noisefloor-swx-advisory-pecasus-2026-201" in got) is there, t


# ---- a stale, missing or broken file adds no item at all
def test_stale():
    swx = quiet()
    swx["current"]["episodes"] = episodes()
    swx["current"]["advisories"] = advisories()
    fresh = set(props(F.build(swx, NOW, report=SILENT)))
    assert fresh == {"noisefloor-swx-day-2026-12-09", "noisefloor-swx-day-2026-12-10", "noisefloor-swx-episode-g-20261210T0300Z",
                     "noisefloor-swx-advisory-pecasus-2026-201"}, fresh
    assert F.build(swx, T("2026-12-11T22:28:44Z"), report=SILENT) == []  # one second past valid_for_s: nothing, never a quiet item
    assert set(props(F.build(swx, T("2026-12-11T22:28:43Z"), report=SILENT))) == fresh
    assert F.build(swx, T("2026-12-11T19:20:00Z"), report=SILENT) == []  # a file from after the build is not this build's
    flagged = copy.deepcopy(swx)
    flagged["current"]["sources"][0]["stale"] = True                    # NOAA's part marked stale by the file itself
    assert F.build(flagged, NOW, report=SILENT) == []
    unnamed = copy.deepcopy(swx)
    del unnamed["current"]["sources"][0]                                # NOAA's part not in the file
    assert F.build(unnamed, NOW, report=SILENT) == []
    other = copy.deepcopy(swx)
    other["current"]["contract"] = "nf-swx/9"                           # not this contract
    assert F.build(other, NOW, report=SILENT) == []
    assert F.build(dict(swx, current=None), NOW, report=SILENT) == []   # the day index alone is not a reading
    nothing = {"current": None, "index": None, "days": {}, "scales": None}
    assert F.build(nothing, NOW, report=SILENT) == []
    odd = {"current": [1, 2], "index": "x", "days": {}, "scales": 7}
    assert F.build(odd, NOW, report=SILENT) == []
    # an item that fails the contract is left out and named; the others stand
    said = []
    bad = copy.deepcopy(swx)
    bad["current"]["episodes"][2]["peak"] = "not a time"                # tolerated: the item is built without a peak
    assert "Peak:" not in props(F.build(bad, NOW, report=said.append))["noisefloor-swx-episode-g-20261210T0300Z"]["summary"]
    real = F.day_items
    try:
        F.day_items = lambda *a: [{"type": "Feature", "geometry": None, "properties": {"id": "noisefloor-swx-day-x", "title": "x"}}]
        left = F.build(swx, NOW, report=said.append)
        assert "noisefloor-swx-day-x" not in props(left) and any("noisefloor-swx-day-x left out" in s for s in said), said
        assert {i for i in props(left) if "-episode-" in i} == {i for i in fresh if "-episode-" in i}
        F.day_items = lambda *a: 1 / 0
        left = F.build(swx, NOW, report=said.append)
        assert any("skipped: ZeroDivisionError" in s for s in said) and len(left) == 2, (said, len(left))
    finally:
        F.day_items = real


# ---- in the feed: appended, nothing else touched, the kit's linter passes, a broken file never stops the feed
def written(site, now):
    out, n = feed_v2.write(site, copy.deepcopy(BOARD), now)
    return open(out, encoding="utf-8").read(), n


LANES = ("noaa-swpc", "icao-swx-advisories")


def head(text):
    """A written feed's header without the two space weather lanes of its health member, as one string."""
    d = {k: v for k, v in json.loads(text).items() if k != "features"}
    d["health"] = {k: v for k, v in d["health"].items() if k not in LANES}
    return json.dumps(d, separators=(",", ":"), ensure_ascii=False)


def lane_states(text):
    h = json.loads(text)["health"]
    return {k: h[k]["state"] for k in LANES if k in h}


def test_feed():
    swx = quiet()
    swx["current"]["episodes"] = episodes()
    swx["current"]["advisories"] = advisories()
    with tempfile.TemporaryDirectory() as site:
        os.makedirs(os.path.join(site, "data"))
        real = F.extend
        try:                                                             # the feed as it is without the hook
            F.extend = lambda *a, **k: 0
            bare = written(site, NOW)[0]
        finally:
            F.extend = real
        plain, n0 = written(site, NOW)                                   # no space weather file: the feed's own items,
        assert n0 == 1 and "noisefloor-swx-" not in plain                # and the header says the two lanes were not read
        assert head(plain) == head(bare) and lane_states(bare) == {} and json.loads(plain)["features"] == json.loads(bare)["features"]
        assert lane_states(plain) == {"noaa-swpc": "failing", "icao-swx-advisories": "failing"}
        put(site, swx)
        text, n = written(site, NOW)
        feed, before = json.loads(text), json.loads(plain)
        mine = [f for f in feed["features"] if f["properties"]["id"].startswith("noisefloor-swx-")]
        rest = [f for f in feed["features"] if not f["properties"]["id"].startswith("noisefloor-swx-")]
        assert n == 5 and len(mine) == 4, (n, len(mine))
        assert feed["features"][:len(rest)] == rest                      # appended after the feed's own items
        # a reader that takes the newest item as the feed's freshness reads the same time with these items as without
        for at in (NOW, NOW + timedelta(hours=30), NOW + timedelta(days=5)):
            newest = lambda fs: max(covered_until(f["properties"], at) for f in fs)  # noqa: E731
            assert newest(feed["features"]) == newest(before["features"]) == T("2026-12-11T00:00:00Z")
        dump = lambda x: json.dumps(x, separators=(",", ":"), ensure_ascii=False)  # noqa: E731
        assert dump(rest) == dump(before["features"]), "existing items must be byte-identical"
        assert head(text) == head(bare), "the header changes only by the two lanes in its health member"
        assert lane_states(text) == {"noaa-swpc": "fresh", "icao-swx-advisories": "fresh"}
        try:                                                             # the same build with the hook switched off
            F.extend = lambda *a, **k: 0
            assert written(site, NOW)[0] == bare
        finally:
            F.extend = real
        assert written(site, NOW)[0] == text                             # and switched on again: the same file as before
        assert all(f["properties"]["published_at"] == feed["generated_at"] and f["properties"]["method_version"] == feed["method_version"]
                   for f in mine)
        clean(mine)
        assert not feed_v2.check(feed)
        rep = lint_filled(os.path.join(site, "data", "feed.geojson"))
        assert lint.print_report(rep), "the kit's tradecraft linter must pass"
        assert rep["items"] == 5 and not any("noisefloor-swx-" in x or "subject_id shared" in x
                                              for v in rep["standards"].values() for x in v["examples"]), rep["standards"]
        # two builds of the same inputs: the same ids, in the same order
        again = json.loads(written(site, NOW)[0])
        assert [f["properties"]["id"] for f in again["features"]] == [f["properties"]["id"] for f in feed["features"]]
        # broken files: the feed is written with its own items, and nothing is raised
        for name in ("current.json", "index.json", "scales.json", os.path.join("days", "2026-12-11.json")):
            open(os.path.join(site, "data", "swx", name), "w", encoding="utf-8").write('{"contract": "nf-swx/1", "days": [')
        text, n = written(site, NOW)
        assert n == 1 and text == plain, n                               # as with no file at all: both lanes failing
        open(os.path.join(site, "data", "swx", "index.json"), "w", encoding="utf-8").write('{"contract":"nf-swx/1","days":[{"day":5},7,{"day":"2026-12-11"}]}')
        open(os.path.join(site, "data", "swx", "current.json"), "w", encoding="utf-8").write(
            '{"contract":"nf-swx/1","generated":"2026-12-11T19:28:43Z","valid_for_s":10800,"sources":[{"id":"noaa-swpc"}],'
            '"episodes":[7,{"scale":"G"},{"scale":"R","start":"2026-12-11T10:00:00Z","level_max":"2","end":null}],"advisories":[3,{"status":"ended"}]}')
        text, n = written(site, NOW)                                     # a file of this contract with nothing usable in it
        assert n == 1 and head(text) == head(bare) and json.loads(text)["features"] == json.loads(bare)["features"], n
        assert lane_states(text) == {"noaa-swpc": "fresh", "icao-swx-advisories": "fresh"}, lane_states(text)
        real = F.build
        try:                                                             # even a failure inside the module only skips the items
            F.build = lambda *a, **k: 1 / 0
            text, n = written(site, NOW)
            assert n == 1 and text == bare
        finally:
            F.build = real


# ---- the feed's history log: a day's reading is standing, an episode comes in as ended, a finished day is not edited
def test_history():
    one = quiet()
    one["current"]["episodes"] = [e for e in episodes() if e["id"] == "G-2026-12-11T18:00Z"]      # open: no item
    later = T("2026-12-12T06:30:00Z")
    two = fresh(later)
    kp = [{"start": "2026-12-11T15:00:00Z", "kp": 2.0, "kind": "observed"}, {"start": "2026-12-11T18:00:00Z", "kp": 5.33, "kind": "observed"},
          {"start": "2026-12-11T21:00:00Z", "kp": 3.0, "kind": "estimated"}]
    two["current"]["episodes"] = SER.episodes(kp, [], [])
    with tempfile.TemporaryDirectory() as site, tempfile.TemporaryDirectory() as tmp:
        os.makedirs(os.path.join(site, "data"))
        put(site, one)
        a = json.loads(written(site, NOW)[0])
        first = feed_history.apply(a, Path(tmp), NOW)
        assert {x["change"] for x in first} == {"new"} and len(first) == 3, [(x["change"], x["id"]) for x in first]
        pa = props(a["features"])
        assert pa["noisefloor-swx-day-2026-12-10"]["last_change"] == "none" and "last_change_at" not in pa["noisefloor-swx-day-2026-12-10"]
        assert not [i for i in pa if "-episode-" in i]
        assert not feed_v2.check(a)
        put(site, two)
        b = json.loads(written(site, later)[0])
        second = feed_history.apply(b, Path(tmp), later)
        pb = props(b["features"])
        ep = pb["noisefloor-swx-episode-g-20261211T1800Z"]                # first seen the day after, already ended
        assert ep["last_change"] == "ended" and ep["last_change_at"] == "2026-12-11T21:00:00Z" and ep["event_end"] == "2026-12-11T21:00:00Z"
        assert pb["noisefloor-swx-day-2026-12-11"]["last_change"] == "none"
        assert pb["noisefloor-swx-day-2026-12-10"]["summary"] == pa["noisefloor-swx-day-2026-12-10"]["summary"]   # a finished day stands
        # the new day and the episode are new lines; the day already carried is not edited; the day that has left the
        # feed is ended, because the header names its lane as read
        assert {(x["change"], x["id"]) for x in second} == {("new", "noisefloor-swx-day-2026-12-11"),
                                                            ("new", "noisefloor-swx-episode-g-20261211T1800Z"),
                                                            ("ended", "noisefloor-swx-day-2026-12-09")}, \
            [(x["change"], x["id"]) for x in second]
        assert not feed_v2.check(b)


def test_lanes():
    """extend() leaves the header alone unless asked. With health=True, as the feed is written, the header gains the
    two lanes, and an item that has left the feed is ended in the history log instead of staying open."""
    one = quiet()
    one["current"]["episodes"] = [e for e in episodes() if e["id"] == "G-2026-12-10T03:00Z"]
    two = quiet("2026-12-14T19:30:00Z")
    two["index"]["days"] += [day_row("2026-12-12"), day_row("2026-12-13"), day_row("2026-12-14", complete=False)]
    far = T("2026-12-14T19:40:00Z")
    gone = {"noisefloor-swx-day-2026-12-09", "noisefloor-swx-day-2026-12-10", "noisefloor-swx-episode-g-20261210T0300Z"}

    def run(health):
        with tempfile.TemporaryDirectory() as site, tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(site, "data"))
            put(site, one)
            a = feed_v2.build(copy.deepcopy(BOARD), [], NOW)
            F.extend(a, site, health=health)
            feed_history.apply(a, Path(tmp), NOW)
            put(site, two)
            b = feed_v2.build(copy.deepcopy(BOARD), [], far)
            F.extend(b, site, health=health)
            lines = feed_history.apply(b, Path(tmp), far)
            state = json.load(open(os.path.join(tmp, "state.json"), encoding="utf-8"))
            return a, b, lines, set(state["open"])
    a, b, lines, still = run(False)
    assert set(a["health"]) == set(b["health"]) == {"adsblol-archive", "spoofing", "cosmic2-ro", "cors-igs", "milair"}
    assert not [x for x in lines if x["change"] == "ended"] and gone <= still          # kept open: the log names no lane for them
    a, b, lines, still = run(True)
    assert set(a["health"]) == {"adsblol-archive", "spoofing", "cosmic2-ro", "cors-igs", "milair", "noaa-swpc", "icao-swx-advisories"}
    assert a["health"]["noaa-swpc"]["state"] == "fresh" and a["health"]["noaa-swpc"]["last_ok"] == a["health"]["noaa-swpc"]["checked_at"]
    assert a["health"]["noaa-swpc"]["data_as_of"] == GEN and a["health"]["icao-swx-advisories"]["state"] == "fresh"
    assert not [x for x in contract.check_header({k: v for k, v in a.items() if k != "features"}) if x[1] == "error"]
    assert {x["id"] for x in lines if x["change"] == "ended"} == gone, [(x["change"], x["id"]) for x in lines]
    assert not gone & still
    # an old file, a list that was not read, no file
    swx = quiet()
    assert F.lanes(swx, T("2026-12-11T23:00:00Z"))["noaa-swpc"]["state"] == "stale"
    assert F.lanes(swx, T("2026-12-11T23:00:00Z"))["noaa-swpc"]["last_ok"] == GEN
    swx["current"]["advisories_state"] = "not read"
    got = F.lanes(swx, NOW)
    assert got["noaa-swpc"]["state"] == "fresh" and got["icao-swx-advisories"]["state"] == "stale"
    none = F.lanes({"current": None}, NOW)
    assert none["noaa-swpc"]["state"] == "failing" and none["noaa-swpc"]["last_ok"] is None
    for h in (got, none):
        assert not contract.check_health(h, strict=True), contract.check_health(h, strict=True)


# ---- freshness: at no build time does an item read as newer than yesterday's aircraft day item would
def test_freshness():
    """Every 35 minutes over five days, with the file as it would stand at each build (bulletins issued by then, a day
    complete six hours after its end): no item's time runs past the start of the build's UTC day, which is where a
    date-only item of yesterday, the aircraft day when it is on time, is counted to."""
    files = [("fnxx01.efkl_20261210T0230Z.txt", A1, "2026-12-10T02:27:00Z"), ("fnxx01.efkl_20261210T0630Z.txt", A2, "2026-12-10T06:27:00Z"),
             ("fnxx02.ymmc_20261211T1625Z.txt", HF, "2026-12-11T16:24:00Z"), ("fnxx01.zbbb_20261211T1701Z.txt", FCST, "2026-12-11T17:00:00Z")]
    seen, now = {}, T("2026-12-10T00:05:00Z")
    while now < T("2026-12-15T00:00:00Z"):
        swx = fresh(now)
        swx["current"]["episodes"] = [e for e in episodes() if T(e["start"]) <= now and (e["end"] is None or T(e["end"]) <= now)]
        adv, tests = I.collect([(n, t) for n, t, dtg in files if T(dtg) <= now])
        icao = {"events": I.events(adv, now), "tests": len(tests), "bulletins": len(adv), "error": None, "new": []}
        swx["current"]["advisories"] = X.advisories_block(icao, now)[0]
        items = F.build(swx, now, report=SILENT)
        clean(items)
        yesterday = {"data_as_of": f"{(now - timedelta(days=1)).date().isoformat()}T00:00:00Z", "data_as_of_precision": "day"}
        for f in items:
            p = f["properties"]
            for at in (now, now + timedelta(hours=36), now + timedelta(hours=72)):
                assert covered_until(p, at) <= covered_until(yesterday, at) == now.replace(hour=0, minute=0, second=0), (p["id"], F._z(now))
            assert p["tier"] == "routine" and "baseline_ref" not in p
            seen.setdefault(p["id"], []).append(now)
        now += timedelta(minutes=35)
    assert set(seen) == {f"noisefloor-swx-day-2026-12-{d:02d}" for d in range(8, 14)} | {
        "noisefloor-swx-episode-g-20261210T0300Z", "noisefloor-swx-episode-r-20261211T1431Z",
        "noisefloor-swx-advisory-pecasus-2026-201", "noisefloor-swx-advisory-acfj-2026-300",
        "noisefloor-swx-advisory-crc-2026-55"}, sorted(seen)                    # the episode still open: never
    # each comes in after the UTC day of its last time: a day item six hours into the next day, the others at its start
    step = timedelta(minutes=35)
    for iid, first, last in (("noisefloor-swx-day-2026-12-11", "2026-12-12T06:00:00Z", "2026-12-14T00:00:00Z"),
                             ("noisefloor-swx-episode-r-20261211T1431Z", "2026-12-12T00:00:00Z", "2026-12-14T14:34:00Z"),
                             ("noisefloor-swx-episode-g-20261210T0300Z", "2026-12-11T00:00:00Z", "2026-12-13T12:00:00Z"),
                             ("noisefloor-swx-advisory-pecasus-2026-201", "2026-12-11T00:00:00Z", "2026-12-13T06:26:00Z"),
                             ("noisefloor-swx-advisory-acfj-2026-300", "2026-12-12T00:00:00Z", "2026-12-14T16:24:00Z"),
                             ("noisefloor-swx-advisory-crc-2026-55", "2026-12-12T00:00:00Z", "2026-12-14T17:00:00Z")):
        assert T(first) <= min(seen[iid]) < T(first) + step, (iid, F._z(min(seen[iid])))
        assert T(last) - step < max(seen[iid]) <= T(last), (iid, F._z(max(seen[iid])))
        assert len(seen[iid]) == round((max(seen[iid]) - min(seen[iid])) / step) + 1, iid      # carried without a gap


def main():
    test_quiet()
    test_day_values()
    test_episodes()
    test_advisories()
    test_stale()
    test_feed()
    test_history()
    test_lanes()
    test_freshness()
    print("test_swx_feed: all passed")


if __name__ == "__main__":
    main()
