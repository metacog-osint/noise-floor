"""Offline tests for tools/board.py (the home page status board). Run as a plain script: python tests/test_board.py"""
import json
import os
import shutil
import sys
import tempfile
from datetime import datetime, timezone

import h3

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import board as B  # noqa: E402
import contracts  # noqa: E402

COLS = ["h3", "aircraft", "bad_live", "bad_raw", "capable", "capable_bad10", "usual", "usual_n"]


def hexes_in(region, k):
    return sorted(h3.cell_to_children(region, 4))[:k]


def test_jam_regions():
    r = h3.latlng_to_cell(55.0, 20.0, 2)
    cells = [[c, 10, 3, 3, 10, 0, 0, 0] for c in hexes_in(r, 3)]          # score 100 x 2 / 10 = 20: jamming scale
    assert B.jam_regions(cells, COLS) == {r: 3}
    assert B.jam_regions(cells[:2], COLS) == {}                             # 2 hexes: below the region threshold
    weak = [[c, 10, 1, 1, 10, 0, 0, 0] for c in hexes_in(r, 5)]            # score 0
    few = [[c, 4, 4, 4, 4, 0, 0, 0] for c in hexes_in(r, 5)]               # fewer than 5 aircraft
    assert B.jam_regions(weak + few, COLS) == {}


def test_hotspots_and_summary():
    trend = {"days": [f"d{i}" for i in range(31)], "measure": "m", "regions": {
        "A": {"box": [0, 1, 0, 1], "share": [10.0] * 30 + [22.0], "aircraft_hexes": [60] * 31},
        "B": {"box": [0, 1, 0, 1], "share": [None] * 25 + [5.0] * 5 + [4.0]}}}
    h = B.hotspots(trend)
    a = h["areas"][0]
    assert a["name"] == "A" and a["median30"] == 10.0 and a["change"] == 12.0 and len(a["series"]) == 30
    assert h["areas"][1]["median30"] == 5.0 and h["areas"][1]["change"] == -1.0
    assert "unknown" not in a                                              # files made before the count existed
    trend["regions"]["A"]["unknown"] = [None] * 30 + [15]
    trend["regions"]["B"].update(aircraft_hexes=[60] * 30 + [20], unknown=[None] * 30 + [5])
    u = B.hotspots(trend)["areas"]
    assert (u[0]["unknown"], u[0]["unknown_pct"]) == (15, 20.0) and u[0]["today"] == 22.0, u[0]
    assert next(x for x in u if x["name"] == "B")["unknown_pct"] is None    # too few aircraft for a percentage
    line = B.summary_line({"changes": {"regions_today": 7, "day": "2026-10-25", "new_count": 2, "ended_count": 0},
                           "hotspots": h, "loss": {"areas": [{"name": "X", "share": 61.0}]}, "built_utc": "2026-10-26T18:30Z",
                           "scintillation": {"level": "below moderate", "valid_utc": "2026-10-26 17:00Z"}})
    assert line.startswith("7 areas with GPS interference on 25 Oct 2026, 2 new this week;") and "biggest rise: A (+12 points)" in line
    assert "X: 61% of aircraft heard sent no position" in line and line.endswith("scintillation below moderate.")
    stale = B.summary_line({"built_utc": "2026-10-26T21:30Z", "scintillation": {"level": "moderate", "valid_utc": "2026-10-26 17:00Z"},
                            "loss": {"areas": [{"name": "Thin", "share": 90.0, "hexes": 10, "hexes_with_mlat": 2},
                                               {"name": "Y", "share": 40.0, "hexes": 10, "hexes_with_mlat": 9}]}})
    assert "scintillation" not in stale and "Thin" not in stale and "Y: 40%" in stale


def test_easa_parse():
    page = ('<h2 class="center">impacted FIRs in the last 7 days on 14/10/2026</h2><table><tbody>'
            '<tr class="eur-row"><td class="col-rank">1</td><td class="col-region">EUR</td><td class="col-icao">LTAA</td>'
            '<td class="col-name">ANKARA</td><td class="col-spoofing">*</td><td class="col-reported">*</td></tr>'
            '<tr><td class="col-rank">2</td><td class="col-region">EUR</td><td class="col-icao">EETT</td>'
            '<td class="col-name">TALLINN</td><td class="col-spoofing">&nbsp;</td><td class="col-reported">*</td></tr></tbody></table>')
    old = B.fetch
    B.fetch = lambda url, timeout=60: page.encode()
    try:
        e = B.easa_firs()
    finally:
        B.fetch = old
    t = e["tables"][0]
    assert t["days"] == 7 and t["date"] == "2026-10-14" and [f["name"] for f in t["firs"]] == ["Ankara", "Tallinn"]
    assert t["firs"][0]["spoofing"] and not t["firs"][1]["spoofing"] and t["firs"][1]["reported"]


def test_declared_tests_window():
    tmp = tempfile.mkdtemp()
    try:
        tests = {"tests": {"T1": {"id": "T1", "place": "Range", "windows": [["2026-10-26T18:00Z", "2026-10-26T20:00Z"]]},
                           "T2": {"id": "T2", "place": "Far", "windows": [["2026-11-20T18:00Z", "2026-11-20T20:00Z"]]},
                           "T3": {"id": "T3", "place": "Soon", "windows": [["2026-10-29T10:00Z", "2026-10-29T12:00Z"]]}}}
        json.dump(tests, open(os.path.join(tmp, "faa_gps_tests.json"), "w"))
        d = B.declared(tmp, tmp, datetime(2026, 10, 26, 19, 0, tzinfo=timezone.utc))
        f = d["faa_tests"]
        assert f["today"] == 1 and f["next7"] == 2 and [r["id"] for r in f["list"]] == ["T1", "T3"]
        assert "notices" in d and all(n.get("url") for n in d["notices"])     # site_src/official_notices.json
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_cancelled_notices_are_not_counted():
    row = {"day": "2026-12-23", "n": 7, "groups": 4, "counts": {"interference": 2, "other": 2}}
    doc = {"notices": [{"kind": "interference", "text": "GPS PRN 03 U/S", "copies": [{}, {}]},
                       {"kind": "other", "text": "NOTAM CNL.", "copies": []},
                       {"kind": "other", "text": "CNL.", "copies": [{}]},
                       {"kind": "interference", "text": "GPS OPR UNRELIABLE."}]}
    assert B.notam_counts(row, doc) == {"n": 4, "groups": 2, "counts": {"interference": 2, "other": 0}}
    assert B.notam_counts(row, None) == {"n": 7, "groups": 4, "counts": row["counts"]}      # no day file
    assert row["counts"]["other"] == 2                                                       # the index is not changed


def test_build_survives_missing_sources():
    tmp = tempfile.mkdtemp()
    old_fetch = B.fetch

    def no_net(url, timeout=60):
        raise OSError("offline")
    B.fetch = no_net
    try:
        os.makedirs(os.path.join(tmp, "site", "data", "gnss"))
        now = datetime(2026, 10, 26, tzinfo=timezone.utc)
        b = B.build(os.path.join(tmp, "release"), os.path.join(tmp, "site"), now)
        assert "freshness" in b and b["summary"] == ""
        assert any(p.startswith("easa:") for p in b["problems"]) and any(p.startswith("scintillation:") for p in b["problems"])
        # with a day of aircraft data and one release layer, every field other programs read has a value
        with open(os.path.join(tmp, "site", "data", "gnss", "days.json"), "w", encoding="utf-8") as f:
            json.dump([{"day": "2026-10-25", "note": "", "hexes": 1000, "jam_hexes": 10, "daily": True}], f)
        os.makedirs(os.path.join(tmp, "release"))
        with open(os.path.join(tmp, "release", "2026-10-25.s1.json"), "w", encoding="utf-8") as f:
            json.dump({"day": "2026-10-25"}, f)
        contracts.check("board", B.build(os.path.join(tmp, "release"), os.path.join(tmp, "site"), now), unseen=("changes",))
    finally:
        B.fetch = old_fetch
        shutil.rmtree(tmp, ignore_errors=True)


def test_spoofing_and_cygnss_cards():
    tmp = tempfile.mkdtemp()
    try:
        for d, act in (("2026-10-24", 5), ("2026-10-25", 9)):
            json.dump({"day": d, "version": "0.5", "active": act, "episodes": act + 3, "aircraft_with_episodes": act,
                       "victim_res2_top": [{"region": "822db7fffffffff", "lat": 32.33, "lon": 35.0, "episodes": act}],
                       "spoofed_to_top": [{"lat": 31.7, "lon": 35.97, "episodes": 4}]}, open(os.path.join(tmp, f"{d}.spoof.json"), "w"))
        json.dump({"day": "2026-10-20", "judged_cells": 900, "raised_cells": 40, "cells": [["83abc", 1.5, 40]],
                   "top": [{"lat": 26.5, "lon": 56.2, "med_db": 3.1, "n": 60}]}, open(os.path.join(tmp, "2026-10-20.cygnss.json"), "w"))
        places = B.Places(tmp)
        s = B.spoofing(tmp, places)
        assert s["day"] == "2026-10-25" and s["active"] == 9 and [x["active"] for x in s["series"]] == [5, 9]
        assert s["victims"][0]["episodes"] == 9
        c = B.cygnss(tmp, places)
        assert c["day"] == "2026-10-20" and c["raised_cells"] == 40 and c["top"][0]["med_db"] == 3.1
        assert c["judged_cells"] == 900 and "cells" not in c          # the map list stays out of board.json
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_top_events_all_majors_first():
    """Every major and notable jamming event, majors first (no cap of six), with the named place's coordinates."""
    tmp = tempfile.mkdtemp()
    try:
        os.makedirs(os.path.join(tmp, "data", "events"))
        json.dump({"places": [["Visby", 57.64, 18.3, 3, 0]]}, open(os.path.join(tmp, "data", "places.json"), "w"))
        an = [{"m": "jam", "tier": "notable" if k % 3 else "major", "h0": k, "h1": k, "peak": 20 + k, "excess": 15 + k,
               "lat": 57.5, "lon": 17.5, "cells": ["820897fffffffff"], "hs": 0.1} for k in range(9)]   # the point's own region
        an[0]["near_mark"] = True
        an += [{"m": "jam", "tier": "minor", "lat": 0, "lon": 0}, {"m": "acc", "tier": "major", "lat": 0, "lon": 0}]
        json.dump({"anomalies": an, "bursts": [], "tests": []}, open(os.path.join(tmp, "data", "events", "2026-11-13.json"), "w"))
        te = B.top_events(tmp, "2026-11-13", B.Places(tmp))
        assert len(te["events"]) == 9 and te["majors"] == 3, te
        assert [e["tier"] for e in te["events"]] == ["major"] * 3 + ["notable"] * 6
        assert [e["h0"] for e in te["events"][:3]] == [0, 3, 6]          # each tier keeps the analysis's order
        assert [e.get("near_mark") for e in te["events"][:2]] == [True, None]
        assert te["events"][0]["near"] == "Visby" and te["events"][0]["near_at"] == [57.64, 18.3]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_sentinel6_and_smap_cards():
    tmp = tempfile.mkdtemp()
    try:
        c1 = h3.latlng_to_cell(48.7, 37.6, 2)              # eastern Ukraine
        c2 = h3.latlng_to_cell(49.5, 38.5, 2)              # next door: too close to be a second peak
        c3 = h3.latlng_to_cell(36.3, 50.0, 2)              # northern Iran
        json.dump({"day": "2026-10-24", "raised_cells": 3, "judged_cells": 5862, "threshold": 0.2409,
                   "cells": [[c2, 0.5, 300], [c1, 0.57, 320], [c3, 0.5, 280]]}, open(os.path.join(tmp, "2026-10-24.s6.json"), "w"))
        json.dump({"day": "2026-10-23", "cells": [[c1, 0.3, 300]]}, open(os.path.join(tmp, "2026-10-23.s6.json"), "w"))
        s1 = h3.latlng_to_cell(58.49, -62.59, 4)            # Saglek
        s2 = h3.latlng_to_cell(58.6, -62.3, 4)              # 25 km away: not a second entry
        s3 = h3.latlng_to_cell(70.13, -143.64, 4)           # Barter Island
        json.dump({"day": "2026-10-29", "window": ["2026-10-23", "2026-10-29"],
                   "sources": [[s1, 0.97, 0.95, 40], [s2, 0.9, 0.9, 30], [s3, 0.83, 0.8, 50]], "busy": [["83abc", 0.7, 12]]},
                  open(os.path.join(tmp, "2026-10-29.smap.json"), "w"))
        places = B.Places(tmp)
        s = B.sentinel6(tmp, places)
        assert s["day"] == "2026-10-24" and s["raised_cells"] == 3 and len(s["peaks"]) == 2, s
        assert s["peaks"][0]["score"] == 0.57 and abs(s["peaks"][1]["lat"] - 36.3) < 2
        m = B.smap(tmp, places)
        assert m["day"] == "2026-10-29" and m["sources"] == 3 and m["busy_regions"] == 1
        assert [round(x["lat"]) for x in m["strongest"]] == [59, 70] or [round(x["lat"]) for x in m["strongest"]] == [58, 70], m
        assert "cells" not in s and isinstance(m["sources"], int)       # counts only: the map lists stay out of board.json
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


BRIEF_AREA = lambda n, t, m, c: {"name": n, "today": t, "median30": m, "change": c}  # noqa: E731
BRIEF_NEAR = lambda *xs: [{"near": x} for x in xs]  # noqa: E731
M = "The share of aircraft with severe GPS error was "


def test_brief_live_board():
    """The board of 31 Oct 2026 (aircraft day 30 Oct): both big areas well below their 30-day median."""
    area, near = BRIEF_AREA, BRIEF_NEAR
    b = {"hotspots": {"areas": [area("Kaliningrad and approaches", 26.3, 41.0, -14.7),
                                area("Southern Black Sea offshore Turkey", 21.7, 38.6, -16.9),
                                area("Gulf of Finland / Estonia–Russia border", 12.6, 15.9, -3.3), area("Caucasus", 8.8, 13.7, -4.9),
                                area("Western Black Sea coast", 6.6, 10.9, -4.3), area("Cyprus–Levant", 3.2, 2.5, 0.7),
                                area("Strait of Hormuz / Gulf of Oman", 2.9, 2.0, 0.9), area("High latitude excl. Baltic/Russia", 0.1, 0.2, -0.1)]},
         "changes": {"new": near("Peshawar", "Las Vegas", "Ryazan", "Pskov", "Sakata"), "new_count": 5,
                     "below": near("Tel Aviv", "Doha", "Lviv", "Yerevan", "Tianjin", "Kushiro"), "below_count": 6}}
    assert B.brief(b) == ("GPS interference started in five areas this week, among them Peshawar and Las Vegas; "
                          "it fell below jamming scale in six, including Tel Aviv. "
                          + M + "26.3% over Kaliningrad (Russia), against a usual 41%, and 21.7% over the southern Black Sea, "
                            "against a usual 38.6%."), B.brief(b)


def test_brief_watched_areas():
    """Sentence 1: an area 5 points or more from its 30-day median gives both numbers; small areas say nothing."""
    area = BRIEF_AREA
    held = [area("Kaliningrad and approaches", 37.9, 41.7, -3.8), area("Southern Black Sea offshore Turkey", 37.6, 38.9, -1.2),
            area("Caucasus", 13.4, 13.9, -0.5), area("Cyprus–Levant", 1.6, 2.8, -1.2)]
    one = lambda areas: B.brief({"hotspots": {"areas": areas}})  # noqa: E731
    assert one(held) == M + "near its usual level over Kaliningrad (Russia) and the southern Black Sea."
    assert one([area("Kaliningrad and approaches", 37.9, 41.7, -3.8)]) == M + "near its usual level over Kaliningrad (Russia)."
    assert one([area("Caucasus", 20.0, 13.0, 7.0), area("Cyprus–Levant", 1.6, 2.8, -1.2)]) == \
        M + "20% over the Caucasus, against a usual 13%."
    assert one([area("Caucasus", 18.9, 13.9, 5.0)]) == M + "18.9% over the Caucasus, against a usual 13.9%."     # 5 points exactly counts
    assert one([area("Caucasus", 18.8, 13.9, 4.9)]) == M + "near its usual level over the Caucasus."
    assert one([area("Caucasus", 8.4, 13.4, -5.0)]) == M + "8.4% over the Caucasus, against a usual 13.4%."
    mixed = [area("Kaliningrad and approaches", 48.0, 41.0, 7.0), area("Caucasus", 7.0, 13.0, -6.0), area("Foo", 30.0, 30.0, 0.0)]
    assert one(mixed) == M + "48% over Kaliningrad (Russia), against a usual 41%."    # held and below-normal areas unnamed
    mixed2 = [area("Kaliningrad and approaches", 48.0, 41.0, 7.0), area("Strait of Hormuz / Gulf of Oman", 20.0, 9.0, 11.0),
              area("Caucasus", 7.0, 13.0, -6.0), area("Western Black Sea coast", 6.0, 12.0, -6.0), area("Unlisted", 5.5, 12.0, -6.5)]
    assert one(mixed2) == (M + "48% over Kaliningrad (Russia), against a usual 41%, and 20% over the Strait of Hormuz, "
                           "against a usual 9%."), one(mixed2)
    assert one([area("Cyprus–Levant", 1.6, 2.8, -1.2), area("Strait of Hormuz / Gulf of Oman", 4.9, 2.0, 2.9)]) == ""   # below 5%
    assert one([area("Cyprus–Levant", 1.0, 6.5, -5.5)]) == M + "1% over Cyprus and the Levant, against a usual 6.5%."     # usually 5%+
    assert one([area("Caucasus", None, 13.0, None), {"name": "Caucasus", "today": 9.0, "median30": None, "change": None}]) == ""
    assert B.brief({"hotspots": None}) == B.brief({}) == ""                  # a failed section leaves its sentence out


def test_brief_small_count():
    """The first area's share is given with its aircraft-cells when they are under 500; the second area's never is."""
    area = lambda n, t, m, k: {**BRIEF_AREA(n, t, m, round(t - m, 1)), "aircraft_hexes": k}  # noqa: E731
    say = lambda *xs: B.brief({"hotspots": {"areas": list(xs)}})  # noqa: E731
    sea, cau = "Southern Black Sea offshore Turkey", "Caucasus"
    assert say(area(sea, 50.4, 28.5, 228), area(cau, 17.1, 9.4, 2913)) == \
        M + "50.4% of 228 aircraft-cells over the southern Black Sea, against a usual 28.5%, and 17.1% over the Caucasus, against a usual 9.4%."
    assert " of " not in say(area(sea, 50.4, 28.5, 500)).replace(M, "")                  # 500 is enough
    assert "aircraft-cells" not in say(area(cau, 37.1, 9.4, 2913), area(sea, 20.4, 8.5, 228))
    assert "aircraft-cells" not in say(area(sea, 28.4, 28.5, 228))                       # near its usual level: no share given


def test_brief_started_stopped():
    """Sentence 2: areas where GPS interference started this week (new), fell below jamming scale (below) or ended
    (below, plus enough aircraft and a background-level share: suite review Mistake 2, 16 Nov 2026)."""
    near = BRIEF_NEAR
    two = lambda new, n, ended, m, below=(), k=0: B.brief({"changes": {  # noqa: E731
        "new": new, "new_count": n, "ended": ended, "ended_count": m, "below": list(below), "below_count": k}})
    assert two(near("Malmö", "Ryazan", "Las Vegas"), 5, [], 0, near("Manama", "Lviv"), 4) ==         "GPS interference started in five areas this week, among them Malmö and Ryazan; it fell below jamming scale in four, including Manama."
    assert two(near("Doha"), 1, near("Tel Aviv"), 1, near("Manama", "Sochi", "Lviv"), 3) ==         ("GPS interference started in one area this week, near Doha; it ended in one, near Tel Aviv, and fell below "
         "jamming scale in three, including Manama.")
    assert two(near("Malmö"), 1, near("Tel Aviv"), 1) ==         "GPS interference started in one area this week, near Malmö; it ended in one, near Tel Aviv."
    assert two(near("Malmö", "Ryazan"), 2, [], 0) ==         "GPS interference started in two areas this week, near Malmö and Ryazan; none fell below jamming scale."
    assert two(near("Malmö"), 2, [], 0) ==         "GPS interference started in two areas this week, among them Malmö; none fell below jamming scale."   # one of two unnamed
    assert two([{"near": None}], 1, [], 0) == "GPS interference started in one area this week; none fell below jamming scale."
    assert two([], 0, near("Tel Aviv", "Doha"), 6) ==         "GPS interference ended in six areas, including Tel Aviv; it started in none this week."
    assert two([], 0, [], 0, near("Manama"), 1) ==         "GPS interference fell below jamming scale in one area, near Manama; it started in none this week."
    assert two([], 0, [], 3, [], 2) == "GPS interference ended in three areas and fell below jamming scale in two; it started in none this week."
    assert two(near(*"ABCDEFGH"), 12, [], 0, [], 10) ==         "GPS interference started in 12 areas this week, among them A and B; it fell below jamming scale in 10."
    assert two([], 0, [], 0) == "GPS interference has not started or fallen below jamming scale in any area this week."
    assert B.brief({"changes": {}}) == "" and B.brief({"changes": None}) == ""


def test_brief_order():
    """New or rising interference leads; a below-normal area is named only when nothing is above normal."""
    area, near = BRIEF_AREA, BRIEF_NEAR
    up, flat, down = area("Caucasus", 20.0, 13.0, 7.0), area("Caucasus", 13.0, 13.0, 0.0), area("Caucasus", 7.0, 13.0, -6.0)
    say = lambda a, n: B.brief({"hotspots": {"areas": a},  # noqa: E731
                                "changes": {"new": near("Doha") * n, "new_count": n, "below": near("Manama"), "below_count": 1}})
    started = "GPS interference started in one area this week, near Doha; it fell below jamming scale in one, near Manama."
    none = "GPS interference fell below jamming scale in one area, near Manama; it started in none this week."
    above = M + "20% over the Caucasus, against a usual 13%."
    near_usual = M + "near its usual level over the Caucasus."
    below = M + "7% over the Caucasus, against a usual 13%."
    assert say([up], 1) == f"{above} {started}"             # something above normal: the areas lead
    assert say([up, area("Cyprus–Levant", 7.0, 13.0, -6.0)], 0) == f"{above} {none}"      # the below-normal area is left out
    assert say([down], 1) == f"{started} {below}"           # nothing above: new interference leads
    assert say([flat], 1) == f"{started} {near_usual}"
    assert say([down], 0) == f"{below} {none}"              # nothing above or new: below-normal may lead
    assert say([], 1) == started


def test_ended_check():
    """'Ended' needs 500+ aircraft-cells (and half the usual number) on each of the last 7 days and a pooled share of
    1% or less. The Manama, Sochi and Tel Aviv regions of 9-15 Nov 2026, from the live day maps."""
    r = "825367fffffffff"
    last7 = [f"d{i}" for i in range(7)]
    before = [f"b{i}" for i in range(30)]
    def tot(ac7, bad7, usual):
        t = {d: {r: [a, b]} for d, a, b in zip(last7, ac7, bad7)}
        t.update({d: {r: [usual, 0]} for d in before})
        return t
    manama = tot([5638, 5067, 5669, 5795, 6267, 6381, 5516], [214, 120, 93, 68, 140, 90, 125], 4546)
    assert B.ended_check(r, last7, before, manama) == (False, 2.11, 5067)            # 2.1%: degraded aircraft go on
    sochi = tot([59, 26, 35, 49, 34, 33, 22], [25, 7, 5, 12, 8, 5, 11], 32)
    assert B.ended_check(r, last7, before, sochi)[0] is False                      # 22-59 aircraft-cells: too few to tell
    telaviv = tot([2346, 2072, 2333, 2462, 1961, 1617, 2356], [26, 15, 27, 37, 5, 18, 12], 2533)
    assert B.ended_check(r, last7, before, telaviv) == (True, 0.92, 1617)
    thin = tot([2346, 2072, 2333, 2462, 1961, 1000, 2356], [26, 15, 27, 37, 5, 18, 12], 2533)
    assert B.ended_check(r, last7, before, thin)[0] is False                       # one day under half its usual traffic
    assert B.ended_check(r, last7, before, {})[0:2] == (False, None)                # no aircraft at all: never "ended"


def test_brief_standing():
    """Standing interference closes the brief: it 'went on', never 'rose', and names up to two areas."""
    rows = [{"near": "Tver", "label": "Tver (Russia)", "near_kind": "place", "share30_pct": 65.1},
            {"near": "Kaliningrad", "label": "Kaliningrad (Russia)", "near_kind": "place", "share30_pct": 15.2},
            {"near": "Samsun", "share30_pct": 8.1}]                   # held by the 8% leave mark: the range says so
    s = B.brief({"changes": {"new": [], "new_count": 0}, "standing": {"count": 3, "enter_pct": 10.0, "rows": rows}})
    assert s.endswith("Standing GPS interference went on in three areas, among them Tver (Russia) and Kaliningrad "
                      "(Russia): a median of 8.1% to 65.1% of aircraft there had severe GPS error over the last 30 days."), s
    one = B.brief({"standing": {"count": 1, "rows": rows[1:2]}})
    assert one == ("Standing GPS interference went on in one area, near Kaliningrad (Russia): a median of 15.2% of "
                   "aircraft there had severe GPS error over the last 30 days."), one
    assert "rose" not in s and B.brief({"standing": {"count": 0, "rows": []}}) == ""


def _places(tmp, rows):
    os.makedirs(os.path.join(tmp, "data"), exist_ok=True)
    json.dump({"places": rows}, open(os.path.join(tmp, "data", "places.json"), "w", encoding="utf-8"))
    return B.Places(tmp)


def test_area_names():
    """A region or event takes a listed place within 150 km in its own country, else the country it lies in, with no
    place coordinates (so the feed tags no borrowed city). The 15 Nov 2026 Turkish-coast majors were "near Sochi"."""
    tmp = tempfile.mkdtemp()
    try:
        p = _places(tmp, [["Sochi", 43.6, 39.73, 3, 0], ["Gjirokaster", 40.08, 20.14, 5, 0], ["Visby", 57.64, 18.3, 3, 0]])
        # Sochi is 281 km away; Batumi (rank 6, places.json) is 70 km off and the cells reach Georgia (18 Nov 2026)
        assert p.area(41.26, 41.05, ["822c27fffffffff"]) == ("Batumi", [41.6, 41.63])
        assert p.area(39.68, 20.68, []) == ("Greece", None)                           # Albanian town, 63 km, across a border
        assert p.area(57.5, 17.5, []) == ("Visby", [57.64, 18.3])                     # at sea, 50 km: the place
        p = _places(tmp, [["Ioannina", 39.66, 20.85, 4, 0]])
        assert p.area(39.68, 20.68, []) == ("Ioannina", [39.66, 20.85])               # same country, 15 km
        assert p.area(-10.0, -30.0, []) == ("the South Atlantic Ocean", None)          # mid-ocean: its sea
        p = _places(tmp, [["Doha", 25.29, 51.53, 2, 0], ["Yalta", 44.5, 34.17, 5, 0]])
        assert p.area(23.35, 51.33, ["82534ffffffffff"]) == ("Saudi Arabia", None)    # Doha is 217 km off; the land is Saudi
        # a reference across the border names its country (18 Nov 2026 evening CST)
        assert p.area_kind(23.35, 51.33, ["82534ffffffffff"])[3] == "220 km S of Doha, Qatar"
        assert p.where(23.35, 51.33, ["82534ffffffffff"]) == "in Saudi Arabia, 220 km S of Doha, Qatar"
        assert p.area(43.0, 34.0, []) == ("the Black Sea", None)                      # open sea: its sea (18 Nov 2026)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_area_point_first_and_seas():
    """Decided 18 Nov 2026, on 17 Nov 2026's events: a point on land takes its own country; a point at sea takes
    a country only when half its cells' sample points are land, else its Natural Earth sea; countries read as in a
    sentence; an event over 5+ countries says so."""
    import area_names as A
    tmp = tempfile.mkdtemp()
    try:
        pl = [["Budapest", 47.5, 19.08, 1, 1], ["Marseille", 43.29, 5.37, 2, 0], ["Memphis", 35.12, -89.98, 2, 0],
              ["Zagreb", 45.8, 15.98, 2, 1]]
        p = _places(tmp, pl)
        burst = ["821e07fffffffff", "821e0ffffffffff", "821e1ffffffffff", "821e77fffffffff", "821ef7fffffffff"]
        assert p.area_kind(47.08, 21.13, burst) == ("Hungary", None, "country", "160 km E of Budapest")   # was Ukraine
        assert p.area_kind(40.51, 6.47, ["82394ffffffffff"]) == ("the Mediterranean Sea", None, "sea",
                                                                "320 km S of Marseille")                # was Italy
        us = h3.latlng_to_cell(33.7, -90.0, 2)
        assert p.where(33.7, -90.0, [us]) == "in the United States, 160 km S of Memphis", p.where(33.7, -90.0, [us])
        assert p.where(40.51, 6.47, ["82394ffffffffff"]) == "in the Mediterranean Sea, 320 km S of Marseille"
        wide = ["82184ffffffffff", "82186ffffffffff", "821e07fffffffff", "821e0ffffffffff", "821e17fffffffff",
                "821e1ffffffffff", "821e27fffffffff", "821e2ffffffffff", "821e37fffffffff", "821e57fffffffff"]
        n = A.spread(wide)
        assert n >= A.SPREAD_MIN, n
        assert p.where(46.29, 16.76, wide, event=True) == f"across {n} countries, centred near Zagreb"
        assert p.where(46.29, 16.76, wide) == "near Zagreb"                             # a region, not an event
        assert A.spread(wide[:5]) >= A.SPREAD_MIN                                       # 5 regions over 5+ countries...
        assert p.where(46.29, 16.76, wide[:5], event=True) == "near Zagreb"             # ... too few regions: no spread
        b = {"changes": {"new": [{"near": "the Baltic Sea", "near_kind": "sea", "near_ref": "260 km S of Stockholm"}],
                         "new_count": 1, "ended_count": 0, "below_count": 0}}
        import feed_v2 as F
        assert F._spot({"where": "in Oman, 330 km W of Muscat", "near": None, "lat": 22.7, "lon": 55.5}) == "in Oman, 330 km W of Muscat"
        assert F._spot({"near": None, "lat": 22.7, "lon": 55.5}) == "at 22.7°N, 55.5°E"
        assert F._spot({"near": "Doha", "lat": 25.3, "lon": 51.5}) == "near Doha"
        assert B.brief(b) == "GPS interference started in one area this week, in the Baltic Sea (260 km S of Stockholm); none fell below jamming scale.", B.brief(b)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_area_reference():
    """A country name carries "220 km S of Doha" (option B, 18 Nov 2026): the nearest listed place, preferring
    one in the named country unless a place elsewhere is closer by more than 1.5 times. A place name carries none."""
    tmp = tempfile.mkdtemp()
    try:
        p = _places(tmp, [["Doha", 25.29, 51.53, 2, 0], ["Riyadh", 24.69, 46.72, 1, 0]])
        name, at, kind, ref = p.area_kind(23.35, 51.33, ["82534ffffffffff"])
        assert (name, at, kind, ref) == ("Saudi Arabia", None, "country", "220 km S of Doha, Qatar"), ref   # Riyadh 490 km; Doha named with its country
        p = _places(tmp, [["Pavlodar", 52.3, 76.95, 4, 0], ["Omsk", 54.99, 73.4, 4, 0]])
        assert p.area_kind(54.52, 77.51, ["82214ffffffffff"])[2:] == ("country", "270 km E of Omsk")  # Pavlodar (KZ) 250 km
        p = _places(tmp, [["Ioannina", 39.66, 20.85, 4, 0]])
        assert p.area_kind(39.68, 20.68, []) == ("Ioannina", [39.66, 20.85], "place", None)
        p = _places(tmp, [])
        assert p.area_kind(23.35, 51.33, ["82534ffffffffff"])[2:] == ("country", None)                # nothing in reach
        b = {"changes": {"new": [{"near": "Saudi Arabia", "near_kind": "country", "near_ref": "330 km W of Abu Dhabi"},
                                 {"near": "Russia", "near_kind": "country", "near_ref": "270 km E of Omsk"}],
                         "new_count": 3, "ended_count": 0,
                         "below": [{"near": "Saudi Arabia", "near_kind": "country", "near_ref": "210 km NW of Manama"}],
                         "below_count": 3}}
        assert B.brief(b) == ("GPS interference started in three areas this week, among them Saudi Arabia (330 km W of "
                              "Abu Dhabi) and Russia (270 km E of Omsk); it fell below jamming scale in three, including "
                              "Saudi Arabia (210 km NW of Manama)."), B.brief(b)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_changes_ties_break_on_region():
    """New regions with the same day count come out in region order, the same on every build."""
    tmp = tempfile.mkdtemp()
    try:
        places = _places(tmp, [])
        os.makedirs(os.path.join(tmp, "data", "gnss"))
        regions = sorted({h3.latlng_to_cell(la, lo, 2) for la, lo in ((25.3, 51.5), (52.3, 76.9), (39.9, 116.4), (55.0, 20.0))})
        days = [{"day": f"2026-11-{d:02d}"} for d in range(1, 31)]
        for i, d in enumerate(days):
            bad = 3 if i == len(days) - 1 else 0
            cells = [[c, 10, bad, bad, 10, 0, 0, 0] for r in regions for c in hexes_in(r, 3)]
            json.dump({"cols": COLS, "cells": cells or [[hexes_in(h3.latlng_to_cell(0.0, 0.0, 2), 1)[0], 10, 0, 0, 10, 0, 0, 0]]},
                      open(os.path.join(tmp, "data", "gnss", f"{d['day']}.json"), "w"))
        c = B.changes(tmp, days, places)
        assert [r["region"] for r in c["new"]] == regions and c["new_count"] == 4, c["new"]
        assert c["first_seen"] == [] and c["first_seen_count"] == 0, c["first_seen"]
        assert "unknown" not in c["world"], c["world"]
        p = os.path.join(tmp, "data", "gnss", f"{days[-1]['day']}.json")        # the newest day counts unknown accuracy
        m = json.load(open(p))
        m["cols"].append("unknown")
        for x in m["cells"]:
            x.append(1)
        json.dump(m, open(p, "w"))
        w = B.changes(tmp, days, places)["world"]
        assert w["unknown"] == 12 and w["unknown_pct"] == 9.1 and w["share"] == c["world"]["share"], w
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_started_needs_a_test():
    """Interference started only where 3+ cells of 5+ aircraft were heard on 15+ of the 30 days before; elsewhere it was
    first seen. A region at jamming scale on one of those 30 days is neither."""
    tmp = tempfile.mkdtemp()
    try:
        places = _places(tmp, [])
        os.makedirs(os.path.join(tmp, "data", "gnss"))
        always, just15, only14, thin, unseen, before = [h3.latlng_to_cell(la, lo, 2) for la, lo in (
            (25.3, 51.5), (52.3, 76.9), (39.9, 116.4), (55.0, 49.0), (55.0, 20.0), (22.0, 96.0))]
        days = [{"day": f"2026-10-{d:02d}"} for d in range(1, 32)] + [{"day": f"2026-11-{d:02d}"} for d in range(1, 7)]
        assert len(days) == 37
        for i, d in enumerate(days):
            cells = [[hexes_in(h3.latlng_to_cell(0.0, 0.0, 2), 1)[0], 10, 0, 0, 10, 0, 0, 0]]
            def put(r, n, aircraft, bad):
                cells.extend([c, aircraft, bad, bad, aircraft, 0, 0, 0] for c in hexes_in(r, n))
            if i < 30:
                put(always, 3, 5, 0)
                put(just15, 3 if i < 15 else 2, 5, 0)
                put(only14, 3, 5 if i < 14 else 4, 0)
                put(thin, 2, 40, 20)                                # many aircraft, but in too few cells
                put(before, 3, 10, 3 if i == 0 else 0)
            elif i == 36:
                for r in (always, just15, only14, thin, unseen, before):
                    put(r, 3, 10, 3)
            json.dump({"cols": COLS, "cells": cells}, open(os.path.join(tmp, "data", "gnss", f"{d['day']}.json"), "w"))
        c = B.changes(tmp, days, places)
        got = lambda k: {r["region"]: r["testable_before"] for r in c[k]}  # noqa: E731
        assert got("new") == {always: 30, just15: 15} and c["new_count"] == 2, c["new"]
        assert got("first_seen") == {only14: 14, thin: 0, unseen: 0} and c["first_seen_count"] == 3, c["first_seen"]
        assert "first seen" in c["rule"]
        contracts.check("board", {"changes": c}, only=("changes",), unseen=("changes.short_day",))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_short_day():
    """A newest day under 60% of its usual aircraft-cells is named in the problems, the brief and the summary line, and no
    count changes; a day at 60% is an ordinary one."""
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import area_series
    assert B.SHORT_DAY == area_series.LOW_VOLUME
    assert B.short_day("2026-06-11", [100] * 30 + [60]) is None and B.short_day("2026-06-11", [100] * 6 + [10]) is None
    note = ("Far fewer aircraft than usual were heard on 11 Jun 2026, about 59% of the usual number, so the counts for that day are "
            "likely to read low.")
    assert B.short_day("2026-06-11", [100] * 30 + [59]) == {"day": "2026-06-11", "pct_of_usual": 59, "note": note}
    tmp, old_fetch = tempfile.mkdtemp(), B.fetch

    def no_net(url, timeout=60):
        raise OSError("offline")
    B.fetch = no_net
    try:
        _places(tmp, [])
        os.makedirs(os.path.join(tmp, "data", "gnss"))
        r = h3.latlng_to_cell(25.3, 51.5, 2)
        days = [{"day": f"2026-11-{d:02d}", "note": "", "hexes": 9, "jam_hexes": 3, "daily": True} for d in range(1, 21)]
        json.dump(days, open(os.path.join(tmp, "data", "gnss", "days.json"), "w"))
        docs = []
        for last in (6, 5):                                         # aircraft in each cell on the newest day; 10 before
            for d in days:
                n = last if d is days[-1] else 10
                json.dump({"cols": COLS, "cells": [[c, n, 3, 3, n, 0, 0, 0] for c in hexes_in(r, 4)]},
                          open(os.path.join(tmp, "data", "gnss", f"{d['day']}.json"), "w"))
            docs.append(B.build(os.path.join(tmp, "none"), tmp, datetime(2026, 11, 21, tzinfo=timezone.utc)))
        full, short = docs
        assert full["changes"]["short_day"] is None and not any("short day" in p for p in full["problems"]), full["problems"]
        assert "Far fewer" not in full["brief"] and "usual aircraft" not in full["summary"]
        assert "short day: 2026-11-20 has 50% of its usual aircraft-cells, so its counts are likely to read low" in short["problems"]
        assert short["brief"].startswith("Far fewer aircraft than usual were heard on 20 Nov 2026, about 50%"), short["brief"]
        assert "1 areas with GPS interference on 20 Nov 2026 (when only 50% of the usual aircraft were heard)" in short["summary"]
        assert short["changes"]["regions_today"] == full["changes"]["regions_today"] == 1
        contracts.check("board", {"changes": short["changes"]}, only=("changes.short_day",))
    finally:
        B.fetch = old_fetch
        shutil.rmtree(tmp, ignore_errors=True)


def test_brief_first_seen():
    """A first-seen area is never said to have started, and beside one the brief never says that none started."""
    near = BRIEF_NEAR
    say = lambda n, below, first, few=0: B.brief({"changes": {  # noqa: E731
        "new": near("Doha")[:n], "new_count": n, "below": near("Manama")[:below], "below_count": below,
        "first_seen": near("Smolensk", "Sittwe", "Riga")[:first], "first_seen_count": first,
        "unclear_reasons": {"few_aircraft": few}}})
    why = ", but too few aircraft were heard there before then to tell whether it is new."
    assert say(1, 1, 1) == ("GPS interference started in one area this week, near Doha; it fell below jamming scale in one, near "
                            "Manama. It was first seen in one area this week, near Smolensk" + why), say(1, 1, 1)
    assert say(0, 1, 2) == ("GPS interference fell below jamming scale in one area, near Manama. It was first seen in two areas "
                            "this week, near Smolensk and Sittwe" + why), say(0, 1, 2)
    assert say(0, 0, 3) == ("GPS interference was first seen in three areas this week, among them Smolensk and Sittwe" + why), say(0, 0, 3)
    assert say(1, 0, 1).startswith("GPS interference started in one area this week, near Doha; none fell below jamming scale. It was")
    assert say(0, 1, 1, 2).endswith("whether it is new. In two areas with recent interference, too few aircraft were heard to "
                                    "tell whether it goes on."), say(0, 1, 1, 2)
    line = B.summary_line({"changes": {"regions_today": 7, "day": "2026-10-25", "new_count": 0, "first_seen_count": 2}})
    assert line == "7 areas with GPS interference on 25 Oct 2026, 2 first seen this week where few aircraft were heard before.", line


def test_brief_old_data():
    """More than 2 UTC days after the newest aircraft day, the brief opens with that day and never says "this week"."""
    area, near = BRIEF_AREA, BRIEF_NEAR
    def board(built, day="2026-12-30", new=2, below=1, span=7, first="2026-12-24"):
        return {"built_utc": built, "freshness": {"aircraft_day": day}, "hotspots": {"areas": [area("Caucasus", 20.0, 13.0, 7.0)]},
                "changes": {"day": day, "regions_today": 9, "last7": {"from": first, "to": day, "calendar_days": span}, "new": near("Doha", "Riga")[:new],
                            "new_count": new, "below": near("Manama")[:below], "below_count": below},
                "standing": {"count": 1, "rows": [{"near": "Tver", "share30_pct": 20.0}]}}
    for built in ("2026-12-31T05:00Z", "2027-01-01T23:59Z"):                       # 1 and 2 days old: as every day
        s = B.brief(board(built))
        assert s.startswith(M) and "this week" in s and "No new aircraft data" not in s, s
    for built in ("2027-01-02T00:00Z", "2027-01-05T12:00Z", "2027-01-11T12:00Z"):  # 3, 6 and 12 days old
        s = B.brief(board(built))
        assert s == ("No new aircraft data since 30 Dec 2026, so this describes that day and the days before it. "
                     + M + "20% over the Caucasus, against a usual 13%. GPS interference started in two areas in the week to "
                     "30 Dec 2026, near Doha and Riga; it fell below jamming scale in one, near Manama. Standing GPS "
                     "interference went on in one area, near Tver: a median of 20% of aircraft there had severe GPS error "
                     "over the 30 days to 30 Dec 2026."), s
        for new, below in ((0, 0), (0, 1), (1, 0)):
            b = board(built, new=new, below=below)
            assert B.brief(b).startswith("No new aircraft data since 30 Dec 2026") and "this week" not in B.brief(b) + B.summary_line(b)
        assert "2 new in the week to 30 Dec 2026" in B.summary_line(board(built))
    # the source resumes on 12 Jan with 31 Dec to 11 Jan still missing: current, but the 7 map days span 19 dates
    s = B.brief(board("2027-01-13T06:00Z", day="2027-01-12", first="2026-12-25", span=19))
    assert s.startswith(M) and "started in two areas in the last 7 days with data (25 Dec 2026 to 12 Jan 2027), near Doha" in s, s
    assert "this week" not in s
    b = board("2027-01-11T12:00Z")
    b["hotspots"] = b["changes"] = b["standing"] = None
    assert B.brief(b) == ""                                                        # nothing to describe


def test_changes_dates_its_week():
    """changes() says which dates its 7 map days cover: a 12-day gap from 31 Dec to 11 Jan is inside them."""
    tmp = tempfile.mkdtemp()
    try:
        places = _places(tmp, [])
        os.makedirs(os.path.join(tmp, "data", "gnss"))
        days = [{"day": f"2026-12-{d:02d}"} for d in range(11, 31)]
        for d in days + [{"day": "2027-01-12"}]:
            json.dump({"cols": COLS, "cells": [[hexes_in(h3.latlng_to_cell(0.0, 0.0, 2), 1)[0], 10, 0, 0, 10, 0, 0, 0]]},
                      open(os.path.join(tmp, "data", "gnss", f"{d['day']}.json"), "w"))
        assert B.changes(tmp, days, places)["last7"] == {"from": "2026-12-24", "to": "2026-12-30", "calendar_days": 7}
        assert B.changes(tmp, days + [{"day": "2027-01-12"}], places)["last7"] == \
            {"from": "2026-12-25", "to": "2027-01-12", "calendar_days": 19}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_below_needs_a_test():
    """A region fell below jamming scale only when the 3-cell test could have fired on 5+ of the last 7 days and its
    share is lower than before; the rest are counted apart, with the reason."""
    tmp = tempfile.mkdtemp()
    try:
        places = _places(tmp, [])
        os.makedirs(os.path.join(tmp, "data", "gnss"))
        lower, few4, just5, unseen, flat = [h3.latlng_to_cell(la, lo, 2) for la, lo in
                                            ((25.3, 51.5), (52.3, 76.9), (39.9, 116.4), (55.0, 49.0), (55.0, 20.0))]
        assert len({lower, few4, just5, unseen, flat}) == 5
        days = [{"day": f"2026-11-{d:02d}"} for d in range(1, 21)]
        for i, d in enumerate(days):
            k = i - 13                                              # 0 to 6 on the last 7 days, negative before
            cells = [[hexes_in(h3.latlng_to_cell(0.0, 0.0, 2), 1)[0], 10, 0, 0, 10, 0, 0, 0]]
            def put(r, n, aircraft, bad):
                cells.extend([c, aircraft, bad, bad, aircraft, 0, 0, 0] for c in hexes_in(r, n))
            for r in (lower, few4, just5, unseen, flat):
                if k < 0:
                    put(r, 3, 10, 3 if k >= -4 else 0)              # at jamming scale on 4 of the days before
            if k >= 0:
                put(lower, 3, 10, 0)
                put(few4, 3, 10 if k < 4 else 4, 0)                 # 4 testable days, then 3 cells of 4 aircraft
                put(just5, 3 if k < 5 else 2, 10, 0)                # 5 testable days, then 2 cells of 10
                put(flat, 3, 10, 1)                                 # 10% severe, no cell at jamming scale; 9.2% before
            json.dump({"cols": COLS, "cells": cells}, open(os.path.join(tmp, "data", "gnss", f"{d['day']}.json"), "w"))
        c = B.changes(tmp, days, places)
        assert {r["region"] for r in c["below"]} == {lower, just5} and c["below_count"] == 2, c["below"]
        assert {r["region"]: (r["reason"], r["testable_days"]) for r in c["unclear"]} == \
            {few4: ("few_aircraft", 4), unseen: ("few_aircraft", 0), flat: ("share_not_lower", 7)}, c["unclear"]
        assert c["unclear_count"] == 3 and c["unclear_reasons"] == {"few_aircraft": 2, "share_not_lower": 1}
        row = next(r for r in c["below"] if r["region"] == lower)
        assert row["share7_pct"] == 0 and row["share30_pct"] == 9.23 and c["ended_count"] == 0, row
        assert "it fell" not in B.brief({"changes": {**c, "below": [], "below_count": 0}})
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_brief_too_few_aircraft():
    """Areas with too few aircraft to test get a sentence of their own; an area whose share did not drop gets none."""
    near = BRIEF_NEAR
    say = lambda new, below, few, flat=0: B.brief({"changes": {  # noqa: E731
        "new": near("Doha") * new, "new_count": new, "below": near("Manama") * below, "below_count": below,
        "unclear_count": few + flat, "unclear_reasons": {"few_aircraft": few, "share_not_lower": flat}}})
    tail = " In {} with recent interference, too few aircraft were heard to tell whether it goes on."
    assert say(1, 1, 5) == ("GPS interference started in one area this week, near Doha; it fell below jamming scale in one, "
                            "near Manama." + tail.format("five areas"))
    assert say(0, 0, 1) == "GPS interference has not started or fallen below jamming scale in any area this week." + tail.format("one area")
    assert "too few" not in say(1, 1, 0, 3)


def test_brief_country_names():
    """A country name reads 'in Turkey'; a place keeps 'near Tel Aviv'."""
    s = B.brief({"changes": {"new": [], "new_count": 0,
                             "ended": [{"near": "Tel Aviv", "near_kind": "place"}], "ended_count": 1,
                             "below": [{"near": "Turkey", "near_kind": "country"}], "below_count": 1}})
    assert "ended in one area, near Tel Aviv" in s and "fell below jamming scale in one, in Turkey" in s, s


def test_brief_wording():
    """Every case names GPS and never uses the words a new reader can't place, or says interference fell."""
    area, near = BRIEF_AREA, BRIEF_NEAR
    for areas in ([area("Caucasus", 20.0, 13.0, 7.0)], [area("Caucasus", 7.0, 13.0, -6.0)], [area("Caucasus", 13.0, 13.0, 0.0)],
                  [area("Caucasus", 20.0, 13.0, 7.0), area("Kaliningrad and approaches", 30.0, 41.0, -11.0)], []):
        for n, m in ((0, 0), (1, 0), (0, 1), (3, 2)):
            s = B.brief({"hotspots": {"areas": areas},
                         "changes": {"new": near("Malmö") * n, "new_count": n, "ended": near("Tel Aviv") * m, "ended_count": m,
                                     "below": near("Manama") * m, "below_count": m}})
            assert "GPS" in s and "degraded" not in s and "areas started" not in s and "stopped" not in s, s
            assert "rose" not in s and "fell" not in s.replace("fell below jamming scale", "") and "scale this week" not in s and "ended this week" not in s, s
            assert s.count(".") == (2 if areas else 1) and s[0].isupper(), s


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
    print(f"test_board: ok ({len(tests)} tests)")


def test_hotspots_small_sample():
    trend = {"days": [f"d{i}" for i in range(31)], "measure": "m", "regions": {
        "A": {"box": [0, 1, 0, 1], "share": [0.0] * 30 + [25.0], "aircraft_hexes": [60] * 30 + [4]},
        "B": {"box": [0, 1, 0, 1], "share": [50.0] * 15 + [2.0] * 16, "aircraft_hexes": [3] * 15 + [50] * 16}}}
    a, b = sorted(B.hotspots(trend)["areas"], key=lambda x: x["name"])
    assert a["today"] is None and a["change"] is None, a                    # 1 bad of 4 is not "+25 points"
    assert b["median30"] == 2.0 and b["change"] == 0.0, b                   # small-sample days leave the median


def test_spoofed_to_zero_rule_matches_map():
    """The card drops the same 0°, 0° points as the spoofed-to map (100 km of 0°, 0°), not a 0.9° box of its own."""
    tmp = tempfile.mkdtemp()
    try:
        pts = [{"lat": 0.0, "lon": 0.0, "episodes": 9}, {"lat": 0.7, "lon": 0.7, "episodes": 8},     # 0 km; 110 km
               {"lat": 0.5, "lon": 0.5, "episodes": 7}, {"lat": 31.7, "lon": 35.97, "episodes": 4},  # 79 km; a place
               {"lat": None, "lon": None, "episodes": 3}]
        json.dump({"day": "2026-12-08", "version": "0.6", "active": 5, "episodes": 8, "aircraft_with_episodes": 5,
                   "victim_res2_top": [], "spoofed_to_top": pts}, open(os.path.join(tmp, "2026-12-08.spoof.json"), "w"))
        s = B.spoofing(tmp, B.Places(tmp))
        assert [p["episodes"] for p in s["spoofed_to"]] == [8, 4], s["spoofed_to"]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_skipped_builders_reach_problems():
    tmp = tempfile.mkdtemp()
    try:
        p = os.path.join(tmp, "builder-problems.txt")
        with open(p, "w", encoding="utf-8") as f:
            f.write("sea\tShips at sea page data\nmilair\tMilitary air reading\nsea\tShips at sea page data\n")
        sk = B.skipped_builders(p)
        assert sk == [{"key": "sea", "name": "Ships at sea page data"}, {"key": "milair", "name": "Military air reading"}]
        assert B.skipped_builders(os.path.join(tmp, "none.txt")) == [] and B.skipped_builders(None) == []
        site = os.path.join(tmp, "site")
        os.makedirs(os.path.join(site, "data"))
        saved = B.easa_firs, B.scintillation
        B.easa_firs = B.scintillation = lambda: None                  # no network in tests
        b = B.build(tmp, site, now=datetime(2026, 12, 9, tzinfo=timezone.utc), skipped=sk)
        assert [s["key"] for s in b["stale"]] == ["sea", "milair"]
        assert "sea: Ships at sea page data not built at this deploy" in b["problems"]
        assert "milair: Military air reading not built at this deploy" in b["problems"]
        assert B.build(tmp, site, now=datetime(2026, 12, 9, tzinfo=timezone.utc))["stale"] == []
        B.easa_firs, B.scintillation = saved
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_layer_ages_in_the_board():
    """The measurements of tools/layer_ages.py and the watcher's sources have rows; what is late or missing is a problem; a late
    EASA list says that EASA has no newer one; and a fault in reading the ages stops nothing."""
    tmp = tempfile.mkdtemp()
    saved = B.easa_firs, B.scintillation, B.layer_ages.values
    try:
        site = os.path.join(tmp, "site")
        os.makedirs(os.path.join(site, "data"))
        with open(os.path.join(tmp, "watch-status.json"), "w", encoding="utf-8") as f:
            json.dump({"generated_at": "2026-12-23T20:53Z", "sources": [
                {"id": "ukmto", "name": "UKMTO incident reports", "status": "failing", "last_ok": "2026-12-07T12:00Z"},
                {"id": "navcen-reports", "name": "NAVCEN reports", "status": "closed", "last_ok": None}]}, f)
        B.scintillation = lambda: None
        B.easa_firs = lambda: {"tables": [{"days": 7, "date": "2026-12-09", "firs": []}]}
        b = B.build(tmp, site, now=datetime(2026, 12, 24, 6, tzinfo=timezone.utc))
        rows = {r["key"]: r for r in b["freshness_layers"]}
        assert len(rows) == len(b["freshness_layers"]) == len(B.LAYERS) + 1 and rows["watch"]["state"] == "ok", list(rows)
        assert (rows["easa"]["state"], rows["easa"]["age"]) == ("stale", 15) and "no newer list" in rows["easa"]["note"]
        assert (rows["watch-ukmto"]["state"], rows["milair"]["state"], "note" in rows["watch"]) == ("stale", "missing", False)
        say = " | ".join(b["problems"])
        assert "late: UKMTO incident reports, newest 2026-12-07T12:00Z (allowed 48 hours)" in say and "late: Military aircraft, newest none" in say
        assert "newest 2026-12-09 (allowed 14 days); EASA's page was read at this update" in say, say
        assert next(r[4] for r in B.LAYERS if r[0] == "aircraft") == 2                    # old_day() reads this one
        B.easa_firs = lambda: {"tables": [{"days": 7, "date": "2026-12-10", "firs": []}]}

        def broken(*a):
            raise OSError("unreadable")
        B.layer_ages.values = broken
        with open(os.path.join(tmp, "watch-status.json"), "w", encoding="utf-8") as f:
            json.dump({"generated_at": "2026-12-23T20:53Z", "sources": [{"status": "ok"}]}, f)       # a row without its id
        b = B.build(tmp, site, now=datetime(2026, 12, 24, 6, tzinfo=timezone.utc))
        assert any(p.startswith("notice sources: KeyError") for p in b["problems"]) and len(b["freshness_layers"]) == len(B.LAYERS)
        assert "layer ages: OSError: unreadable" in b["problems"] and "note" not in next(r for r in b["freshness_layers"] if r["key"] == "easa")
    finally:
        B.easa_firs, B.scintillation, B.layer_ages.values = saved
        shutil.rmtree(tmp, ignore_errors=True)


def test_usual_levels():
    """Headline numbers carry the median of the 30 days before the newest, from 7 days or more."""
    assert B.usual([100] * 5 + [10, 20, 30] * 10 + [99]) == 20             # only the last 30 before the newest count
    assert B.usual([1, 2, 3, 4, 5, 6, 99]) is None and B.usual([1, 2, 3, 4, 5, 6, 7, 99]) == 4
    assert B.usual([0.5, None] * 7 + [0.6, 9], 2) == 0.5                    # missing days leave the median


def test_loss_usual_level():
    """The position-loss tile: the newest day's share beside the area's own median, thin days left out."""
    import pyarrow as pa
    import pyarrow.parquet as pq
    tmp = tempfile.mkdtemp()
    try:
        for k in range(1, 13):
            heard, lost = (100, 60 + k) if k < 12 else (200, 180)
            if k == 3:
                heard, lost = 10, 10                                         # too few aircraft to count
            pq.write_table(pa.table({"lat": [54.8], "lon": [20.5], "heard": [heard], "mlat_only": [lost], "mlat_any": [heard]}),
                           os.path.join(tmp, f"2026-12-{k:02d}.loss_daily.parquet"))
        p = B.position_loss(tmp, {"regions": {"Kaliningrad and approaches": {"box": [54.0, 55.6, 19.0, 23.0]}}})
        a = p["areas"][0]
        assert p["day"] == "2026-12-12" and a["share"] == 90.0 and a["usual"] == 66.5, a      # 61, 62, 64 to 71
        assert a["label"] == "Kaliningrad (Russia)"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_page_names():
    """One way to name places on the Today page: a city with its country, a country or sea with a distance from a city."""
    import re
    import area_names as A
    pl = B.Places(os.path.join(ROOT, "site"))
    got = {k: pl.label(*v) for k, v in {"city": (30.62, 77.52, ["823d17fffffffff"]), "sea": (23.72, 62.11, ["824217fffffffff"]),
                                        "land": (54.73, 43.05), "point": (25.22, 55.33)}.items()}
    assert got["city"] == {"label": "Chandigarh (India)", "label_where": "near Chandigarh (India)"}, got
    assert re.fullmatch(r"the Arabian Sea \(\d+ km [NSEW]+ of Muscat, Oman\)", got["sea"]["label"]), got
    assert got["point"]["label"] == "Dubai (United Arab Emirates)", got
    for g in got.values():
        assert not re.search(r"\([A-Z]{2}\)", g["label"]) and "(" in g["label"], g      # country names, never codes
    assert A.page_name([["Singapore", 1.35, 103.8, 1]], 1.36, 103.9) == ("Singapore", "near Singapore")     # not said twice
    wide = [h3.latlng_to_cell(la, lo, 2) for la in (44, 47, 50) for lo in (8, 13, 18, 23)]
    assert re.fullmatch(r"across \d+ countries, centred near \S+ \(\S+\)", pl.label(47.7, 16.82, wide, event=True)["label_where"])
    assert B._brief_name({"near": "Chandigarh", "near_kind": "place", **got["city"]}) == "Chandigarh (India)"


def test_event_aircraft_counts():
    """An event's peak share comes with the aircraft count it is a share of (site_days.peak_count)."""
    import site_days
    e = {"measure": "gross", "start_hour": 3, "end_hour": 5, "peak_share": 57.2, "cells": ["r1", "r2"]}
    f = {"measure": "gross", "region": "r1", "hour": 4, "share": 57.2, "n": 68}
    other = [{**f, "hour": 9, "n": 900}, {**f, "region": "r9", "n": 901}, {**f, "measure": "capable_10m", "n": 902},
             {**f, "share": 50.0, "n": 903}]
    assert site_days.peak_count({"anomalies": [f] + other}, e) == 68
    assert site_days.peak_count({"anomalies": other}, e) is None and site_days.peak_count({}, e) is None


def test_coverage_section():
    """Countries with every listed city in a not-covered region are named, nearest to recent interference first;
    calibration flags say where they apply; new, below and ended rows carry their region's class."""
    tmp = tempfile.mkdtemp()
    os.makedirs(os.path.join(tmp, "data", "gnss"))
    _places(tmp, [["Addis Ababa", 9.03, 38.74, 0, 1], ["Dire Dawa", 9.6, 41.87, 3, 0], ["Kyiv", 50.45, 30.52, 0, 1],
                  ["Tehran", 35.7, 51.42, 0, 1], ["Ahvaz", 31.32, 48.67, 3, 0], ["Riyadh", 24.64, 46.77, 0, 1],
                  ["Jeddah", 21.52, 39.22, 1, 0], ["Tucson", 32.2, -110.9, 3, 0]])
    baltic = h3.latlng_to_cell(56.0, 20.0, 2)
    jam = [[c, 10, 3, 3, 10, 0, 0, 0] for c in hexes_in(baltic, 12)]            # covered, at jamming scale
    ahvaz = [[c, 6, 0, 0, 3, 0, 0, 0] for c in hexes_in(h3.latlng_to_cell(31.32, 48.67, 2), 4)]   # thin
    jeddah = [[c, 6, 0, 0, 3, 0, 0, 0] for c in hexes_in(h3.latlng_to_cell(21.52, 39.22, 2), 12)]  # covered
    tucson = [[c, 6, 0, 0, 3, 0, 0, 0] for c in hexes_in(h3.latlng_to_cell(32.2, -110.9, 2), 12)]
    cols = COLS + ["bad_any"]
    days = []
    for d in ("2026-12-13", "2026-12-14"):
        json.dump({"day": d, "cols": cols, "cells": [c + [0] for c in jam + ahvaz + jeddah + tucson]},
                  open(os.path.join(tmp, "data", "gnss", f"{d}.json"), "w"))
        days.append({"day": d})
    c = B.coverage(tmp, "2026-12-14", B.Places(tmp), days)
    assert [x["name"] for x in c["not_covered"]] == ["Ukraine", "Ethiopia"], c["not_covered"]   # Kyiv is nearer the Baltic
    assert c["not_covered"][1]["cities"] == ["Addis Ababa", "Dire Dawa"]
    assert [x["name"] for x in c["thin"]] == ["Iran"] and c["thin"][0]["cities_not_covered"] == ["Tehran"]
    assert [x["name"] for x in c["cities_not_covered"]] == ["Riyadh"], c["cities_not_covered"]
    assert c["line"].startswith("No aircraft data over Ukraine and Ethiopia: Noisefloor can't see interference there."), c["line"]
    assert "Few aircraft heard over Iran" in c["line"] and "Riyadh (Saudi Arabia)" in c["line"], c["line"]
    cal = {x["id"]: x for x in c["calibration"]}
    assert set(cal) == {"bad_any_busy_traffic"} and cal["bad_any_busy_traffic"]["direction"] == "over"
    assert cal["bad_any_busy_traffic"]["regions"] == [h3.latlng_to_cell(32.2, -110.9, 2)]


def test_today_page_wording():
    """The Today page's terms are plain or explained on the page."""
    js = open(os.path.join(ROOT, "site_src", "board.js"), encoding="utf-8").read()
    html = open(os.path.join(ROOT, "site_src", "index.html"), encoding="utf-8").read()
    for gone in ("stand-out emitter", "cells raised", "sensor families", "minute-level", "EASA weeks", "of aircraft degraded",
                 "announced US GPS tests today", '"Heard only by multilateration"', "GNSS NOTAMs"):
        assert gone not in js, gone
    for said in ("<strong>Usual</strong>", "<strong>Jamming scale</strong>", "<strong>Spoofing</strong>", "<strong>Severe GPS error</strong>"):
        assert said in html, said


def test_layer_freshness():
    """Each layer's newest data against its allowed age: a stopped layer is stale, one inside its lag is ok, an absent one
    is missing; Sentinel-1 and NISAR are read from the release files."""
    now = datetime(2026, 12, 17, 22, 0, tzinfo=timezone.utc)
    fresh = {"aircraft_day": "2026-12-16", "events_last_day": "2026-10-25", "cygnss_day": "2026-12-13",
             "ships_built": "2026-12-17T21:15:13Z", "scintillation_valid": "2026-12-17 01:00Z"}
    tmp = tempfile.mkdtemp()
    try:
        for name in ("2026-12-14.s1.json", "2026-12-15.s1.json", "2026-12-01.nisar.json"):
            open(os.path.join(tmp, name), "w").write("{}")
        rows = {r["key"]: r for r in B.layer_freshness(fresh, tmp, now)}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    assert rows["aircraft"]["state"] == "ok" and rows["aircraft"]["age"] == 1
    assert rows["events"]["state"] == "stale" and rows["events"]["age"] == 53 and rows["events"]["allowed"] == 3
    assert rows["cygnss"]["state"] == "ok"                                  # 4 days late is usual for CYGNSS
    assert rows["s1"]["newest"] == "2026-12-15" and rows["s1"]["state"] == "ok"
    assert rows["nisar"]["state"] == "stale"
    assert rows["ships"]["state"] == "ok" and rows["ships"]["unit"] == "hours"
    assert rows["scintillation"]["state"] == "stale" and rows["scintillation"]["age"] == 21
    assert rows["smap"]["state"] == "missing" and rows["smap"]["newest"] is None
    assert [r[0] for r in B.LAYERS] == list(rows)


def test_esa_credit_year():
    from datetime import datetime, timezone
    assert "© ESA 2026." in B.esa_credit(datetime(2026, 12, 31, 23, 59, tzinfo=timezone.utc))
    assert "© ESA 2027." in B.esa_credit(datetime(2027, 1, 1, tzinfo=timezone.utc))


if __name__ == "__main__":
    main()
