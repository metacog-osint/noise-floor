#!/usr/bin/env python3
"""mlat_check.py: MLAT against ADS-B, a spoofing check that doesn't use GNSS. Rules and results:
docs/validation/mlat-check.md.

An MLAT pair is an MLAT position within 30 s of one of the aircraft's ADS-B positions (spoof_day.py, indicator mlat);
it disagrees when the two are 20 km or more apart. MLAT positions come from ground receivers' timing, not from the
aircraft's GNSS receiver, so a disagreeing pair shows a false ADS-B position.

  episode_confirmed(e)     rule E: an ADS-B episode with >= 2 disagreeing pairs that are at least half its pairs
                           (MLAT speed episodes are MLAT detections already and are left out)
  region_rows(events)      per H3 res-2 region: aircraft with a testable active episode there and aircraft with a
                           confirmed one; a region is MLAT-confirmed with >= 2 confirmed aircraft (ROW_MIN_AIRCRAFT)
  mlat2(events)            the rows above as [[region, testable aircraft, confirmed aircraft]]

The rule failed two of its four pre-registered marks on the held-out days (17 Dec 2026), so nothing on the site or in
the feed uses it; it stays a back-test tool.

Back-test (local, from the saved day caches; the caches and events hold ICAO addresses and stay private):
  python tools/mlat_check.py rerun 2024-02-20 ... --cache CACHE_ROOT --out DIR    # spoof_day defaults + MLAT stats
  python tools/mlat_check.py score 2024-02-20 ... --out DIR                       # pass marks M1-M4 and the reports
"""
import argparse
import gzip
import json
import os
import sys
import time
from collections import Counter, defaultdict

MLAT_KM = 20.0              # spoof_day.MLAT_KM: a pair disagrees at this distance or more
EP_MIN_DIS = 2              # rule E: at least this many disagreeing pairs ...
EP_MIN_SHARE = 0.5          # ... and at least this share of the episode's pairs
ROW_MIN_AIRCRAFT = 2        # a region or a spoofed-to place needs this many distinct aircraft confirmed
FAR_CONTROLS = ("us_east", "us_west", "canada", "australia")
SPOOF_GROUPS = ("Middle East", "Black Sea", "Baltic and W Russia")
MARKS = {"M1": 0.02, "M2": 0.75, "M3": 0.75, "M4": 1}


def meets_rule(pairs, dis):
    """Rule E on counts: >= EP_MIN_DIS disagreeing pairs that are at least EP_MIN_SHARE of all pairs."""
    return dis >= EP_MIN_DIS and dis >= EP_MIN_SHARE * pairs


def is_adsb_episode(e):
    return "speed" not in (e.get("kinds") or [])


def episode_testable(e):
    return is_adsb_episode(e) and (e.get("mlat_pairs") or 0) >= 1


def episode_confirmed(e):
    return is_adsb_episode(e) and meets_rule(e.get("mlat_pairs") or 0, e.get("mlat_dis") or 0)


def region_rows(events):
    """{res-2 region: [aircraft with a testable active episode there, aircraft with a confirmed one]} (victim cells:
    where the aircraft really were)."""
    import h3
    test, conf = defaultdict(set), defaultdict(set)
    for e in events:
        if e.get("class") != "active" or not episode_testable(e):
            continue
        regs = {h3.cell_to_parent(c, 2) for c in e.get("victim_cells") or []}
        for g in regs:
            test[g].add(e.get("icao"))
            if episode_confirmed(e):
                conf[g].add(e.get("icao"))
    return {g: [len(test[g]), len(conf[g])] for g in test}


def mlat2(events):
    """[[res-2 region, aircraft MLAT could test, aircraft MLAT confirmed]] sorted by region: the spoof.json field."""
    return sorted([g, t, c] for g, (t, c) in region_rows(events).items())


def row_confirmed(confirmed_aircraft):
    return (confirmed_aircraft or 0) >= ROW_MIN_AIRCRAFT


def place_counts(eps):
    """(aircraft MLAT could test, aircraft MLAT confirmed) for one spoofed-to cluster's episodes."""
    t = {e.get("icao") for e in eps if episode_testable(e)}
    c = {e.get("icao") for e in eps if episode_confirmed(e)}
    return len(t), len(c)


# ---------------------------------------------------------------- back-test
def _tools():
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    import spoof_day as S
    return S


def rerun_day(day, cache_dir, out_dir, workers):
    """spoof_day.rerun() at the defaults, keeping the per-aircraft records to write <day>.mlat-stats.json.gz:
    per aircraft (no identifiers), whether it had episodes, its MLAT pair counts and its MLAT cells."""
    S = _tools()
    from datetime import datetime, timezone
    from multiprocessing import Pool
    meta = json.load(open(os.path.join(cache_dir, "meta.json")))
    fmt = meta.get("format", 1)
    day0 = int(datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp())
    airspeed, v06, a2 = meta["airspeed"], meta["v06"], S.SLOW_HI_A2_FT
    t0, cpu0 = time.time(), time.process_time()
    recs = S.load_records(cache_dir, fmt)

    def batches():
        cur = []
        for raw in (S.parsed_shards(cache_dir) if fmt >= 2 else S.cache_shards(cache_dir)):
            cur.append(raw)
            if len(cur) >= S.P.BATCH:
                yield (cur, day0, airspeed, v06, a2, None); cur = []
        if cur:
            yield (cur, day0, airspeed, v06, a2, None)
    cpu_w = 0.0
    with Pool(workers) as pool:
        for r, st in pool.imap_unordered(S.work, batches(), chunksize=1):
            recs.extend(r); cpu_w += st.get("cpu", 0.0)
    t_read = time.time() - t0
    s = S.write_day(day, out_dir, recs, meta["info"], t0, t_read, workers, airspeed, v06, a2, cpu=(cpu0, cpu_w))
    json.dump(s, open(os.path.join(out_dir, f"{day}.summary.json"), "w"), indent=1, default=list)
    import h3
    stats = []
    for r in recs:
        ad_cells = sorted({h3.int_to_str(hx) for (hx, _h) in (r.get("cells") or {})})
        mc = [[h3.int_to_str(hx), h, n, dis, dtr] for (hx, h), (n, dis, dtr) in (r.get("mlat_cells") or {}).items()]
        stats.append({"ep": len(r.get("episodes") or []), "mlat": r.get("mlat"), "adsb_cells": ad_cells, "mlat_cells": mc})
    with gzip.open(os.path.join(out_dir, f"{day}.mlat-stats.json.gz"), "wt", encoding="utf-8") as f:
        json.dump(stats, f, separators=(",", ":"))
    return s


def _group_of(region_name):
    S = _tools()
    for g, names in S.GROUPS.items():
        if region_name in names:
            return g
    return None


def score(days, out_dir):
    """Pass marks M1-M4 and the unmarked reports over the days' rerun outputs in out_dir."""
    S = _tools()
    import h3
    box2 = {}

    def box(c):                                  # region box of an H3 cell's centre (any resolution)
        if c not in box2:
            box2[c] = S.region_of(c)
        return box2[c]

    m1 = Counter()                               # far-control aircraft-hours: units, meeting rule E
    m1_by = defaultdict(Counter)
    ep = defaultdict(Counter)                    # group -> active ADS-B episodes, testable, confirmed, any-dis
    rows = defaultdict(Counter)                  # group -> region-days with active episodes, testable rows, confirmed
    far_rows, other_ctl_rows, per_day = [], [], []
    both = defaultdict(Counter)                  # group -> aircraft with ADS-B positions there, with an MLAT pair there
    pairs = defaultdict(lambda: [0, 0, 0, 0])    # group -> trusted pairs, disagreeing, flagged-false pairs, disagreeing
    for day in days:
        with gzip.open(os.path.join(out_dir, f"{day}.events.json.gz"), "rt", encoding="utf-8") as f:
            ev = json.load(f)
        with gzip.open(os.path.join(out_dir, f"{day}.mlat-stats.json.gz"), "rt", encoding="utf-8") as f:
            st = json.load(f)
        dayrow = {"day": day, "testable_rows": 0, "confirmed_rows": 0, "testable_episodes": 0, "confirmed_episodes": 0}
        for e in ev:
            if e.get("class") != "active" or not is_adsb_episode(e):
                continue
            gs = {_group_of(box(c)) for c in e.get("victim_cells") or []} - {None}
            for g in gs:
                ep[g]["active"] += 1
                if episode_testable(e):
                    ep[g]["testable"] += 1
                    ep[g]["confirmed"] += episode_confirmed(e)
                    ep[g]["any_dis"] += (e.get("mlat_dis") or 0) >= 1
            if episode_testable(e):
                dayrow["testable_episodes"] += 1
                dayrow["confirmed_episodes"] += episode_confirmed(e)
        act_regions = {h3.cell_to_parent(c, 2) for e in ev if e.get("class") == "active" and is_adsb_episode(e)
                       for c in e.get("victim_cells") or []}
        rr = region_rows(ev)
        for g2 in act_regions:
            name = box(g2)
            grp = _group_of(name) or "Elsewhere"
            t, c = rr.get(g2, [0, 0])
            rows[grp]["active_rows"] += 1
            if t >= ROW_MIN_AIRCRAFT:
                rows[grp]["testable"] += 1
                rows[grp]["confirmed"] += row_confirmed(c)
                dayrow["testable_rows"] += 1
                dayrow["confirmed_rows"] += row_confirmed(c)
            if row_confirmed(c):
                la, lo = h3.cell_to_latlng(g2)
                item = {"day": day, "region": g2, "lat": round(la, 2), "lon": round(lo, 2), "box": name,
                        "testable": t, "confirmed": c}
                if name in FAR_CONTROLS:
                    far_rows.append(item)
                elif name in ("c_europe", "uk_ie"):
                    other_ctl_rows.append(item)
        per_day.append(dayrow)
        for a in st:
            ad_g = {_group_of(box(c)) or "Elsewhere" for c in a["adsb_cells"]}
            ml_g = {_group_of(box(c)) or "Elsewhere" for c, *_ in a["mlat_cells"]}
            for g in ad_g:
                both[g]["adsb"] += 1
                both[g]["with_pair"] += g in ml_g
            if a["mlat"]:
                tr, trd, fa, fad = a["mlat"]
                gs = ml_g or {"Elsewhere"}
                for g in gs:                     # an aircraft's pairs are counted once in each group it was paired in
                    p = pairs[g]
                    p[0] += tr; p[1] += trd; p[2] += fa; p[3] += fad
            if a["ep"]:
                continue
            for c, h, n, dis, dtr in a["mlat_cells"]:
                if n < 2:
                    continue
                name = box(c)
                if name in FAR_CONTROLS:
                    m1["units"] += 1
                    m1["meet"] += meets_rule(n, dis)
                    m1_by[name]["units"] += 1
                    m1_by[name]["meet"] += meets_rule(n, dis)
    spoof_ep = Counter()
    for g in SPOOF_GROUPS:
        spoof_ep.update(ep[g])
    spoof_rows = Counter()
    for g in SPOOF_GROUPS:
        spoof_rows.update(rows[g])
    res = {
        "M1": {"units": m1["units"], "meet": m1["meet"], "share": m1["meet"] / m1["units"] if m1["units"] else None,
               "by_box": {k: dict(v) for k, v in sorted(m1_by.items())}},
        "M2": {"testable": spoof_ep["testable"], "confirmed": spoof_ep["confirmed"], "any_dis": spoof_ep["any_dis"],
               "share": spoof_ep["confirmed"] / spoof_ep["testable"] if spoof_ep["testable"] else None},
        "M3": {"testable": spoof_rows["testable"], "confirmed": spoof_rows["confirmed"],
               "share": spoof_rows["confirmed"] / spoof_rows["testable"] if spoof_rows["testable"] else None},
        "M4": {"rows": far_rows, "count": len(far_rows)},
        "episodes_by_group": {g: dict(v) for g, v in sorted(ep.items())},
        "rows_by_group": {g: dict(v) for g, v in sorted(rows.items())},
        "other_control_rows": other_ctl_rows,
        "both_positions_by_group": {g: dict(v) for g, v in sorted(both.items())},
        "pairs_by_group": {g: {"trusted": v[0], "trusted_dis": v[1], "flagged": v[2], "flagged_dis": v[3]}
                           for g, v in sorted(pairs.items())},
        "per_day": per_day, "days": list(days),
        "rules": {"MLAT_KM": MLAT_KM, "EP_MIN_DIS": EP_MIN_DIS, "EP_MIN_SHARE": EP_MIN_SHARE,
                  "ROW_MIN_AIRCRAFT": ROW_MIN_AIRCRAFT, "marks": MARKS},
    }
    res["pass"] = {
        "M1": res["M1"]["share"] is not None and res["M1"]["share"] <= MARKS["M1"],
        "M2": res["M2"]["share"] is not None and res["M2"]["share"] >= MARKS["M2"],
        "M3": res["M3"]["share"] is not None and res["M3"]["share"] >= MARKS["M3"],
        "M4": res["M4"]["count"] <= MARKS["M4"],
    }
    res["pass"]["all"] = all(res["pass"].values())
    return res


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["rerun", "score"])
    ap.add_argument("days", nargs="+")
    ap.add_argument("--cache", help="rerun: day cache root (<CACHE>/<day>/)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    if a.cmd == "rerun":
        _tools()
        import heavy_lock
        with heavy_lock.hold(f"mlat_check rerun {a.days[0]}..{a.days[-1]}"):
            for d in a.days:
                t = time.time()
                s = rerun_day(d, os.path.join(a.cache, d), a.out, a.workers)
                print(f"{d}: version {s.get('version')}, {s.get('episodes')} episodes, {time.time() - t:.0f} s",
                      flush=True)
    else:
        res = score(a.days, a.out)
        json.dump(res, open(os.path.join(a.out, "mlat-check-result.json"), "w"), indent=1)
        print(json.dumps({k: res[k] for k in ("M1", "M2", "M3", "pass")}, indent=1))
        print("M4", res["M4"]["count"], res["M4"]["rows"])


if __name__ == "__main__":
    main()
