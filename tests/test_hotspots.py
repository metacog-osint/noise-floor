"""Offline tests for tools/hotspots.py (the map's notable places). Run as a plain script: python tests/test_hotspots.py"""
import json
import os
import shutil
import sys
import tempfile
from datetime import date, timedelta

import h3

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import hotspots as H  # noqa: E402

COLS = ["h3", "aircraft", "bad_live", "bad_raw", "capable", "capable_bad10", "bad_any", "usual", "usual_n"]
A = h3.latlng_to_cell(55.0, 20.0, 2)                     # a region and a neighbour of it
B = sorted(set(h3.grid_disk(A, 1)) - {A})[0]
C = h3.latlng_to_cell(25.0, 55.0, 2)                     # far away
DAYS = [(date(2026, 10, 1) + timedelta(days=k)).isoformat() for k in range(45)]


def quiet(n=200):
    return [n, 1, 0, 8]                                   # 200 aircraft-cells, 0.5% severe, none at jamming scale, 8 cells of 5+


def series(region, today, before=None):
    """{day: {region: summary}}: `before` on every day but the last, `today` on the last."""
    S = {d: {region: list(before or quiet())} for d in DAYS[:-1]}
    S[DAYS[-1]] = {region: list(today)}
    return S


def signals(S, r, spoof=None):
    ds = sorted(S)
    return H.region_signals(r, ds, len(ds) - 1, S, spoof)


def test_summarise():
    cells = [[c, 10, 3, 3, 10, 0, 3, 0, 0] for c in sorted(h3.cell_to_children(A, 4))[:3]]
    cells += [[sorted(h3.cell_to_children(A, 4))[5], 4, 4, 4, 4, 0, 4, 0, 0]]     # under 5 aircraft: not jamming scale
    s = H.summarise({"cols": COLS, "cells": cells})
    assert s == {A: [34, 13, 3, 3]}, s


def test_new():
    sig, f = signals(series(A, [300, 60, 4]), A)
    assert sig.get("new") == 4 and f["days_jammed_prior"] == 0
    # jammed once in the 30 days before: not new
    S = series(A, [300, 60, 4]); S[DAYS[-5]][A] = [300, 60, 3]
    assert "new" not in signals(S, A)[0]
    # a region with no history (fewer than 7 covered days) is not called new
    S = {d: {} for d in DAYS[:-1]}; S[DAYS[-1]] = {A: [300, 60, 4]}
    assert "new" not in signals(S, A)[0]


def test_new_needs_testable_days():
    # 15 of the 30 days before with 3+ cells of 5+ aircraft: new. 14: first seen, with no points and no "growing"
    for heard, want in ((15, True), (14, False)):
        S = series(A, [300, 60, 4, 8])
        for d in DAYS[-31:-1][:30 - heard]:
            S[d][A] = [60, 0, 0, 2]
        sig, f = signals(S, A)
        assert ("new" in sig) is want and f["days_testable"] == heard and "growing" not in sig, (sig, f)
    assert H.reasons({"above": 1}, dict(f, share=20.0, usual=1.0, excess=19.0), [])[0].startswith("First seen:")


def test_above():
    # 20% against a usual 0.5%: 19.5 points over, twice the usual: 2 points
    sig, f = signals(series(A, [300, 60, 0]), A)
    assert sig.get("above") == 2 and f["excess"] == 19.5 and f["usual"] == 0.5, (sig, f)
    assert signals(series(A, [300, 90, 0]), A)[0]["above"] == 3              # 30%: 25+ points
    assert "above" not in signals(series(A, [300, 9, 0]), A)[0]              # under 10 severe aircraft-cells
    # a busy hotspot at its own usual level is not above: 40% against a usual 35%
    assert "above" not in signals(series(A, [300, 120, 9], before=[300, 105, 9]), A)[0]
    # too few aircraft-cells today: no share
    assert "above" not in signals(series(A, [40, 30, 0]), A)[0]


def test_growing():
    S = series(A, [400, 80, 9], before=[400, 60, 5])                         # 9 cells against at most 5
    sig, f = signals(S, A)
    assert sig.get("growing") == 1 and f["jam_cells_prev_max"] == 5
    assert "growing" not in signals(series(A, [400, 80, 7], before=[400, 60, 5]), A)[0]   # by 2 only


def test_spread():
    # A at jamming scale today, not yesterday; its neighbour B was yesterday
    S = {d: {A: quiet(), B: quiet()} for d in DAYS}
    S[DAYS[-2]][B] = [300, 60, 4]
    S[DAYS[-1]][A] = [300, 60, 4]
    S[DAYS[-5]][A] = [300, 60, 3]                          # jammed once before: not new, so spread is the news
    sig, f = signals(S, A)
    assert sig.get("spread") == 1 and f["spread_from"] == 1 and "new" not in sig, (sig, f)
    assert H.score_region(sig, []) >= 1
    # A was jammed yesterday too: not spread
    S2 = {d: dict(v) for d, v in S.items()}; S2[DAYS[-2]] = {A: [300, 60, 3], B: [300, 60, 4]}
    assert "spread" not in signals(S2, A)[0]
    # the neighbour's day is not the calendar day before (a gap): not spread
    S3 = {d: v for d, v in S.items() if d != DAYS[-2]}
    S3[DAYS[-3]] = {A: quiet(), B: [300, 60, 4]}
    assert "spread" not in signals(S3, A)[0]
    # a far region jammed yesterday does not count
    S4 = {d: {A: quiet(), C: quiet()} for d in DAYS}
    S4[DAYS[-2]][C] = [300, 60, 4]; S4[DAYS[-1]][A] = [300, 60, 4]
    assert "spread" not in signals(S4, A)[0]
    r = H.reasons(sig, f, [])
    assert any(x.startswith("Spread: at jamming scale today but not yesterday, next to 1 neighbouring area ") for x in r), r
    assert H.unusual({"spread": 1}, f).startswith("At jamming scale today")


def test_spoofing():
    sig, f = signals(series(A, quiet()), A, {A: [3.0, "above", 8]})
    assert sig.get("spoofing") == 2 and f["spoofed_ah"] == 8
    assert signals(series(A, quiet()), A, {A: [3.0, "above", 12]})[0]["spoofing"] == 3   # 3x its usual and 10+
    assert signals(series(A, quiet()), A, {A: [0, "above", 10]})[0]["spoofing"] == 3     # from a usual of zero
    assert "spoofing" not in signals(series(A, quiet()), A, {A: [3.0, "near", 5]})[0]


def test_ended_first_day_only():
    jam, calm = [800, 200, 6], [800, 2, 0]
    S = {}
    for k, d in enumerate(DAYS):
        S[d] = {A: list(jam if k < len(DAYS) - 7 else calm)}               # jammed, then 7 calm days
    ds = sorted(S)
    i = len(ds) - 1
    sig, f = H.region_signals(A, ds, i, S)
    assert sig == {"ended": 3} and f["days_jammed_before"] >= 3, (sig, f)
    S[ds[-1]] = {A: list(calm)}; S2 = dict(S); S2[DAYS[-8]] = {A: list(calm)}    # one more calm day: no longer the first
    assert "ended" not in H.region_signals(A, ds, i, S2)[0]
    # a thin last week (fewer than 500 aircraft-cells) is not called ended
    S3 = {d: {A: list(jam if k < len(DAYS) - 7 else [100, 0, 0])} for k, d in enumerate(DAYS)}
    assert "ended" not in H.region_signals(A, ds, i, S3)[0]


def test_agreement_and_rank():
    per = {A: ({"above": 1}, {"aircraft": 300, "excess": 6}), C: ({"new": 4}, {"aircraft": 300, "excess": 0})}
    # each measurement that agrees adds 1, and agreement stops at 2
    assert H.score_region({"above": 1}, ["event"]) == 2
    assert H.score_region({"above": 1}, ["event", "notam", "sonde"]) == 3
    assert H.score_region({"ended": 3}, ["event"]) == 3                       # agreement only for rising places
    places = H.rank(per, {A: ["event", "notam"]})
    assert [p["best"] for p in places] == [C, A] and [p["score"] for p in places] == [4, 3]
    # under 3 points: left out
    assert H.rank({A: ({"above": 1}, {"aircraft": 300})}, {}) == []


def test_neighbours_join():
    D = sorted(set(h3.grid_disk(A, 1)) - {A, B})
    per = {r: ({"above": 2}, {"aircraft": 300, "excess": 12}) for r in (A, B, D[0])}
    per[C] = ({"above": 3}, {"aircraft": 300, "excess": 30})
    places = H.rank(per, {})
    assert len(places) == 2
    wide = [p for p in places if len(p["regions"]) == 3][0]
    assert wide["score"] == 3 and set(wide["regions"]) == {A, B, D[0]}        # 2, plus 1 for three areas
    # rising and ended places never join
    per2 = {A: ({"new": 4}, {"aircraft": 300}), B: ({"ended": 3}, {"aircraft": 900})}
    assert len(H.rank(per2, {})) == 2


def test_top_cap():
    regs = [h3.latlng_to_cell(-40 + 7 * k, -170 + 23 * k, 2) for k in range(15)]
    per = {r: ({"new": 4}, {"aircraft": 100 + k, "excess": 0}) for k, r in enumerate(regs)}
    places = H.rank(per, {})
    assert len(places) == H.TOP == 12
    assert places[0]["best"] == regs[-1]                                      # ties: more aircraft first


def test_words():
    f = {"jam_cells": 4, "days_prior": 30, "share": 20.0, "usual": 0.5, "excess": 19.5, "days_covered": 30}
    r = H.reasons({"new": 4, "above": 2}, f, [], ("major", 32.0, 1, 3), ["A1/26"])
    assert r[0].startswith("New: GPS interference") and "20% of aircraft" in r[1] and "01:00 to 03:59 UTC" in r[2]
    assert "A1/26" in r[3]
    assert "COSMIC" not in H.RULE and "Sentinel" not in H.RULE
    assert H.unusual({"new": 4}, f) == "Not seen here on any of the previous 30 days."
    assert H.unusual({"above": 2}, f).startswith("40 times its usual share")
    text = " ".join(r) + H.RULE
    for w in ("warning", "predict"):
        assert w not in " ".join(r).lower(), w
    assert "not a warning or a prediction" in H.RULE


def flight(site, name, home, jammed=False, spoof=None, cls=None, loss_at=None):
    f = {"site": site, "site_name": name, "launch_at": list(home), "jammed": jammed, "spoofed": bool(spoof),
         "class": cls or ("spoofed" if spoof else "jammed" if jammed else "clean"), "fix_loss": [], "spoofing": spoof or []}
    if loss_at:
        f["fix_loss"] = [{"at": list(loss_at), "onset_alt_m": 20000}]
    return f


def test_sonde_summary():
    on = {"type": "spoofed", "before": [55.5, 21.0], "points": [{"lat": 57.0, "lon": 20.0, "held": False, "adsb": {"matched": True}}]}
    off = {"type": "spoofed", "before": [55.5, 21.0], "points": [{"lat": 57.0, "lon": 20.0, "held": False, "adsb": {"matched": False}}]}
    moving = {"type": "spoofed", "before": None, "points": [], "adsb": {"matched": True}}
    held = {"type": "held", "points": [{"lat": 1, "lon": 1, "held": True, "adsb": {"matched": True}}]}
    s = H.sonde_summary({"flights": [
        flight("1", "Kaunas", (54.9, 23.8), spoof=[on]), flight("1", "Kaunas", (54.9, 23.8), spoof=[off]),
        flight("2", "Riga", (56.9, 24.1), spoof=[moving]), flight("3", "Tartu", (58.4, 26.7), jammed=True, spoof=[held], loss_at=(58.6, 26.0)),
        flight("4", "Gone", (50, 10), cls="unusable", jammed=True)]})
    # where the balloon really was: its last trusted fix, else its launch site; only clusters it matched
    assert s["spoof"] == [(55.5, 21.0, "Kaunas"), (56.9, 24.1, "Riga")], s["spoof"]
    assert s["sites"]["1"] == ["Kaunas", 2, 2, 54.9, 23.8]
    assert s["sites"]["3"] == ["Tartu", 1, 1, 58.6, 26.0]                    # the lost fix's place
    assert "4" not in s["sites"]                                             # unusable flights are no reading
    assert H.sonde_summary(None) == {"spoof": [], "sites": {}}


def test_sonde_evidence_against_own_record():
    day = lambda lost, n=2: {"spoof": [], "sites": {"9": ["Jokioinen", n, lost, 60.8, 23.5]}}
    quiet_days = [day(0) for _ in range(9)]
    ev = H.sonde_evidence(day(1), quiet_days)
    assert len(ev) == 1 and ev[0][:2] == (60.8, 23.5) and "1 of 2 flights" in ev[0][2] and "0 of the 9 earlier days" in ev[0][2], ev
    # a site that loses GPS on half or more of its days: today is its own normal
    assert H.sonde_evidence(day(1), [day(1)] * 5 + [day(0)] * 5) == []
    # too short a record (under 7 days heard; days not heard don't count)
    assert H.sonde_evidence(day(1), [day(0)] * 6 + [{"spoof": [], "sites": {}}] * 10) == []
    # nothing lost today: nothing to say
    assert H.sonde_evidence(day(0), quiet_days) == []
    # a balloon spoofed onto an aircraft cluster agrees whatever the site's record
    sp = H.sonde_evidence({"spoof": [(55.5, 21.0, "Kaunas")], "sites": {}}, [])
    assert len(sp) == 1 and "aircraft spoofing clusters" in sp[0][2]
    # only the last 30 earlier days count
    assert H.sonde_evidence(day(1), [day(0)] * 20 + [day(1)] * 30) == []


def test_sonde_agreement_scores_once():
    assert H.score_region({"spoofing": 2}, ["sonde"]) == 3
    assert H.score_region({"spoofing": 2}, ["sonde", "event", "notam"]) == 4              # still at most 2
    r = H.reasons({"spoofing": 2}, {"spoofed_ah": 8, "spoof_usual": 2}, ["sonde"],
                  sonde=["a weather balloon from Kaunas was spoofed, and its false position sat on one of the same days' aircraft spoofing clusters"])
    assert r[-1].startswith("Weather balloons agree: a weather balloon from Kaunas") and r[-1].endswith("clusters."), r
    assert "weather balloon" in H.RULE and H.LANE["sonde"]


def write(path, doc):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f)


def test_build_end_to_end():
    tmp = tempfile.mkdtemp()
    try:
        site, rel = os.path.join(tmp, "site"), os.path.join(tmp, "rel")
        kids = sorted(h3.cell_to_children(A, 4))
        for k, d in enumerate(DAYS):
            cells = [[c, 20, 0, 0, 20, 0, 0, 0, 0] for c in kids[:20]]
            if k == len(DAYS) - 1:
                cells = [[c, 20, 8, 8, 20, 0, 8, 0, 0] for c in kids[:6]] + cells[6:]
            doc = {"day": d, "cols": COLS, "cells": cells}
            if k == len(DAYS) - 1:               # the day's coverage block (tools/feeder_coverage.py site_block)
                doc["coverage"] = {"covered": [A], "thin": [], "not_covered": [], "flags": {},
                                   "calibration": {A: [{"id": "position_loss", "share": 40.0, "heard": 900}]}}
            write(os.path.join(site, "data", "gnss", f"{d}.json"), doc)
        last = DAYS[-1]
        write(os.path.join(site, "data", "events", f"{last}.json"),
              {"anomalies": [{"m": "jam", "tier": "major", "excess": 30.0, "h0": 4, "h1": 6, "cells": [A]}]})
        for k in ("cosmic2", "s6"):              # a satellite flag on the same area must change nothing
            write(os.path.join(site, "data", k, f"{last}.json"), {"res": 2, "threshold": 0.2, "cells": [[A, 0.3, 100]]})
        ca = h3.cell_to_latlng(A)
        sp = {"type": "spoofed", "before": [ca[0] + 1, ca[1]], "points": [{"lat": 0, "lon": 0, "held": False, "adsb": {"matched": True}}]}
        write(os.path.join(site, "data", "sonde", f"{last}.json"), {"flights": [flight("7", "Testsite", ca, spoof=[sp])]})
        w = H.build(rel, site)
        assert w == DAYS
        doc = json.load(open(os.path.join(site, "data", "hotspots", f"{last}.json"), encoding="utf-8"))
        assert doc["version"] == H.VERSION and doc["rule"] == H.RULE
        p = doc["places"][0]
        assert p["rank"] == 1 and p["kinds"] == ["new", "above"] and p["score"] == 4 + 2 + 2, p
        assert H.LANE["event"] in p["lanes"] and not any("COSMIC" in x or "Sentinel" in x for x in p["lanes"] + p["reasons"]) and p["lanes"][0] == H.LANE["aircraft"]
        assert H.LANE["sonde"] in p["lanes"] and any(x.startswith("Weather balloons agree: a weather balloon from Testsite") for x in p["reasons"]), p
        assert p["score"] == 8                                                # agreement still stops at 2
        # a place in a region flagged for calibration says so, and says whether the flag touches its measure
        assert p["coverage"] == "covered" and [c["id"] for c in p["calibration"]] == ["position_loss"], p
        assert p["calibration"][0]["affects"] is True and "reads low" in p["calibration"][0]["text"]
        assert "SondeHub" in doc["licence"]
        assert json.load(open(os.path.join(site, "data", "hotspots", "index.json")))["days"] == DAYS
        # a second run reads the cache: the day maps are not parsed again
        os.remove(os.path.join(site, "data", "gnss", f"{DAYS[0]}.json"))
        assert len(os.listdir(os.path.join(rel, "hotspots-cache"))) == len(DAYS)
        assert len(H.summaries(site, os.path.join(rel, "hotspots-cache"))) == len(DAYS) - 1
    finally:
        shutil.rmtree(tmp)


def hour_series(today_row, before_row=(40, 1), hour=14, region=A):
    """{day: hour_table}: before_row (aircraft, severe) in `hour` on every day but the last, today_row on the last."""
    T = {d: {(region, hour): before_row} for d in DAYS[:-1]}
    T[DAYS[-1]] = {(region, hour): today_row}
    return T


def test_hour_table():
    t = H.hour_table([(A, 3, 9, 5), (A, 4, 10, 0), (B, 24, 50, 5), (C, 5, 20, None)])
    assert t == {(A, 4): (10, 0), (C, 5): (20, 0)}, t                    # under 10 aircraft and bad hours left out


def test_hour_signals():
    T = hour_series((40, 10))                                             # 25% against a usual 2.5%
    ds = sorted(T)
    sig, f = H.hour_signals(A, 14, ds, len(ds) - 1, T, {A})
    assert sig == {"above": 2} and f["usual"] == 2.5 and f["excess"] == 22.5, (sig, f)
    sig, _ = H.hour_signals(A, 14, ds, len(ds) - 1, T, set())             # no 10% hour here before: new as well
    assert sig == {"new": 4, "above": 2}, sig
    sig, _ = H.hour_signals(A, 14, ds, len(ds) - 1, hour_series((10, 2)), set())   # only 2 severe aircraft
    assert sig == {}, sig
    T = {d: v for d, v in hour_series((40, 12)).items() if d >= DAYS[-7]}     # 6 earlier days: no usual level
    sig, f = H.hour_signals(A, 14, sorted(T), len(T) - 1, T, set())
    assert sig == {} and f["usual"] is None, (sig, f)
    T = hour_series((40, 12), hour=14)                                    # another hour's record is not this hour's
    for d in DAYS[:-1]:
        T[d] = {(A, 3): (40, 1)}
    assert H.hour_signals(A, 14, sorted(T), len(T) - 1, T, set())[0] == {}


def test_build_hours():
    T = hour_series((40, 20))                                             # 50% against 2.5%: above 3
    for d in DAYS:
        T[d][(B, 14)] = (40, 1)
        T[d][(C, 9)] = (40, 1)
    T[DAYS[-1]][(B, 14)] = (40, 12)                                       # the neighbour too: above 3
    T[DAYS[-3]][(A, 3)] = T[DAYS[-3]][(B, 3)] = (40, 8)                   # a 20% hour before: not new
    ds = sorted(T)
    doc = H.build_hours(DAYS[-1], ds, T)
    assert doc["rule"] == H.HOUR_RULE and len(doc["hours"]) == 24 and doc["baseline_days"] == 30
    assert all(not doc["hours"][h] for h in range(24) if h != 14), doc
    p = doc["hours"][14][0]
    assert p["rank"] == 1 and p["regions"] == sorted([A, B]) and p["score"] == 3 and p["kinds"] == ["above"], p
    assert "14:00 to 14:59 UTC" in p["reasons"][0] and p["lanes"] == [H.LANE["aircraft"]]
    assert H.build_hours(DAYS[0], ds, {}) is None


def test_build_hour_files():
    tmp, keep = tempfile.mkdtemp(), H.hour_tables
    try:
        site, rel = os.path.join(tmp, "site"), os.path.join(tmp, "rel")
        os.makedirs(os.path.join(site, "data", "hours"))
        os.makedirs(os.path.join(site, "data", "hotspots", "hours"))
        with open(os.path.join(site, "data", "hours", "index.json"), "w") as f:
            json.dump({"days": DAYS[-2:]}, f)
        with open(os.path.join(site, "data", "hotspots", "hours", "2026-01-01.json"), "w") as f:
            f.write("{}")                                                 # left the window: removed
        T = hour_series((40, 20))
        H.hour_tables = lambda folder, days: {d: T[d] for d in days if d in T}
        os.makedirs(os.path.join(rel, "hours"))
        for d in DAYS:
            open(os.path.join(rel, "hours", f"{d}.region_hourly.parquet"), "w").close()
        assert H.build_hour_files(rel, site) == DAYS[-2:]
        assert sorted(os.listdir(os.path.join(site, "data", "hotspots", "hours"))) == [f"{d}.json" for d in DAYS[-2:]]
        doc = json.load(open(os.path.join(site, "data", "hotspots", "hours", f"{DAYS[-1]}.json"), encoding="utf-8"))
        assert doc["hours"][14][0]["score"] == 4 + 3                    # new, and 47.5 points above its usual
    finally:
        H.hour_tables = keep
        shutil.rmtree(tmp)


if __name__ == "__main__":
    n = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            n += 1
    print(f"test_hotspots: {n} tests passed")
