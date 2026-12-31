#!/usr/bin/env python3
"""standing_spoof.py: standing spoofing, the regions where spoofing goes on day after day.

  python tools/standing_spoof.py test FOLDER [--report FILE]   # the marks of docs/validation/standing-spoofing.md

Each region (an H3 res-2 cell about 300 km across) is otherwise compared with its own 30-day median, so a region with
spoofing every day reads "near its usual level". This compares the regions with fixed marks instead. The rule and the
marks it was tested on are in docs/validation/standing-spoofing.md. FOLDER holds the published <day>.spoof.json files.
build() is the board's `standing_spoofing` section (tools/board.py, at deploy) and SITE/data/standing-spoofing.json
(contract standing-spoofing/1):
  regions   the regions listed on the newest day: place names, the medians of the window, the days with any spoofing and the
            daily shares of the window (`series`, %, null on days under DAY_MIN_AH aircraft-hours)
  days      every judged day's list: {day: {region: [median share %, median spoofed aircraft-hours a day, listed since]}}
Standard library, plus h3 for the regions' centres.
"""
import argparse
import glob
import json
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

WINDOW, MIN_DAYS = 30, 20            # published days in the window; days that must have DAY_MIN_AH or more
DAY_MIN_AH = 50                      # aircraft-hours before a day's share counts; also the median needed to enter
SPOOFED_IN, SHARE_IN = 5, 1.0        # median spoofed aircraft-hours a day; median daily share, %
STAY = 0.8                           # stays listed until a median is below this part of its mark
SPLIT = "2026-06-01"                 # part 2 of the test starts here
RULE = (f"standing spoofing = an H3 res-2 region whose medians over the {WINDOW} published days to the day are {SPOOFED_IN} or more "
        f"spoofed aircraft-hours a day, a spoofed share of {SHARE_IN:g}% or more and {DAY_MIN_AH} or more aircraft-hours a day, with "
        f"{MIN_DAYS} or more days of {DAY_MIN_AH} or more; it stays listed until a median is below {100 * STAY:g}% of its mark; "
        "spoofed = in an active episode, counted where the aircraft really were")
UAE = (22.5, 26.5, 51.0, 56.5)
NEXT_DAYS, NEXT_MIN, M2_PASS = 7, 5, 0.8
RUN_DAYS, RUN_MIN, M3_PASS = 14, 4, 0.75
M4_PASS = 0.5
LIST_MIN, LIST_MAX, M6_PASS = 1, 25, 0.95


def stats(window):
    """(median spoofed aircraft-hours, median share % or None, median aircraft-hours, days that count) of a window of
    [aircraft-hours, spoofed] pairs."""
    sh = [100 * k / a for a, k in window if a >= DAY_MIN_AH]
    return (statistics.median(k for _, k in window), statistics.median(sh) if len(sh) >= MIN_DAYS else None,
            statistics.median(a for a, _ in window), len(sh))


def meets(s, share_in=SHARE_IN, part=1.0):
    spoofed, share, ah, _ = s
    return share is not None and spoofed >= part * SPOOFED_IN and share >= part * share_in and ah >= part * DAY_MIN_AH


def replay(sdays, share_in=SHARE_IN):
    """{judged day: {region: facts}} for {day: {region: [aircraft-hours, spoofed]}}, the rule applied to each day in turn.
    facts: spoofed_day, share30_pct, aircraft_hours_day, days_counted, listed_since, since_first_read."""
    ds = sorted(sdays)
    ever = {r for d in ds for r, (_, k) in sdays[d].items() if k}
    series = {r: [sdays[d].get(r, (0, 0)) for d in ds] for r in ever}
    out, on = {}, {}
    for i in range(WINDOW - 1, len(ds)):
        now = {}
        for r, v in series.items():
            w = v[i - WINDOW + 1:i + 1]
            if sum(1 for _, k in w if k) < WINDOW // 2:         # the median of spoofed is 0 or under 1: never listed
                continue
            s = stats(w)
            if meets(s, share_in) or (r in on and meets(s, share_in, STAY)):
                now[r] = {"spoofed_day": s[0], "share30_pct": round(s[1], 2), "aircraft_hours_day": s[2], "days_counted": s[3],
                          "listed_since": on[r]["listed_since"] if r in on else ds[i]}
                now[r]["since_first_read"] = now[r]["listed_since"] == ds[WINDOW - 1]
        out[ds[i]] = on = now
    return out


def build(site, files, row=None):
    """The board's section, and SITE/data/standing-spoofing.json, from the <day>.spoof.json files. `row(region, facts)` adds
    the board's place names (board.region_row)."""
    import spoof_site
    sdays = spoof_site.share_days(files)
    hist = replay(sdays)
    if not hist:
        raise ValueError(f"only {len(sdays)} spoofing days; the rule needs {WINDOW}")
    ds, day = sorted(sdays), max(hist)
    rows = []
    for r, f in sorted(hist[day].items(), key=lambda kv: (-kv[1]["share30_pct"], kv[0])):
        v = [sdays[d].get(r, (0, 0)) for d in ds[-WINDOW:]]
        f = dict(f, days_spoofed=sum(1 for _, k in v if k), window_days=len(v),
                 series=[round(100 * k / a, 2) if a >= DAY_MIN_AH else None for a, k in v])
        rows.append(row(r, f) if row else dict(region=r, **f))
    head = {"day": day, "first_day": ds[0], "first_judged": min(hist), "rule": RULE}
    out = {"version": "standing-spoofing/1", **head, "licence": "ODbL 1.0, derived from adsb.lol", "regions": rows,
           "days": {d: {r: [f["share30_pct"], f["spoofed_day"], f["listed_since"]] for r, f in sorted(v.items())}
                    for d, v in hist.items()}}
    with open(os.path.join(site, "data", "standing-spoofing.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(out, fh, separators=(",", ":"), ensure_ascii=False)
    return {**head, "count": len(rows), "rows": rows}


def runs(hist):
    """Every listing as (region, first judged day, judged days it lasted, still listed on the last day)."""
    ds, out, open_ = sorted(hist), [], {}
    for i, d in enumerate(ds):
        for r in list(open_):
            if r not in hist[d]:
                out.append((r, ds[open_[r]], i - open_.pop(r), False))
        for r in hist[d]:
            open_.setdefault(r, i)
    return sorted(out + [(r, ds[i], len(ds) - i, True) for r, i in open_.items()])


def in_box(r, box):
    import h3
    la, lo = h3.cell_to_latlng(r)
    return box[0] <= la <= box[1] and box[2] <= lo <= box[3]


def part_marks(sdays, hist, days, levels, boxes, last=None):
    """The marks for one part. days: its judged days. levels(day): {region: (usual, level)}. last: the day of M5."""
    ds, judged = sorted(sdays), sorted(hist)
    at = {d: i for i, d in enumerate(ds)}
    listed = [(d, r) for d in days for r in hist[d]]
    control = sorted({r for _, r in listed if any(in_box(r, b) for b, kind in boxes.values() if kind == "control")})
    goes = [sum(1 for e in ds[at[d] + 1:at[d] + 1 + NEXT_DAYS] if sdays[e].get(r, (0, 0))[1]) >= NEXT_MIN
            for d, r in listed if at[d] + NEXT_DAYS < len(ds)]
    k = {d: i for i, d in enumerate(judged)}
    end = k[days[-1]]
    begun = [n for r, d, n, _ in runs(hist) if d in set(days) and d != judged[0] and end - k[d] + 1 >= RUN_DAYS]
    lv = {d: levels(d) for d in days}
    hidden = [(lv[d].get(r) or (None, None))[1] in ("near", "below") for d, r in listed]
    counts = [len(hist[d]) for d in days]
    part = lambda xs: sum(xs) / len(xs) if xs else 0.0
    m = {"M1": {"pass": not control, "regions": control},
         "M2": {"pass": part(goes) >= M2_PASS, "of": len(goes), "share": round(part(goes), 3)},
         "M3": {"pass": part([n >= RUN_DAYS for n in begun]) >= M3_PASS if len(begun) >= RUN_MIN else None,
                "of": len(begun), "share": round(part([n >= RUN_DAYS for n in begun]), 3), "lengths": sorted(begun)},
         "M4": {"pass": part(hidden) >= M4_PASS, "of": len(hidden), "share": round(part(hidden), 3)},
         "M6": {"pass": part([LIST_MIN <= c <= LIST_MAX for c in counts]) >= M6_PASS, "days": len(counts),
                "share": round(part([LIST_MIN <= c <= LIST_MAX for c in counts]), 3),
                "lowest": min(counts), "median": statistics.median(counts), "highest": max(counts)}}
    if last:
        found = {n: sorted(r for r in hist[last] if in_box(r, b))
                 for n, b in (("gulf", boxes["gulf"][0]), ("myanmar", boxes["myanmar"][0]), ("uae", UAE))}
        m["M5"] = {"pass": all(found.values()), "regions": found}
    return m


def decide(parts):
    """Every mark must pass in each part. M3 may be not judged (None) in one part when it passes in the other."""
    m3 = [p["M3"]["pass"] for p in parts]
    return all(x["pass"] for p in parts for n, x in p.items() if n != "M3") and False not in m3 and True in m3


def test_cmd(a):
    import spoof_site as X
    sdays = X.share_days(sorted(glob.glob(os.path.join(a.folder, "*.spoof.json"))))
    boxes = X.regions()[0]
    levels = lambda d: X.region_levels(sdays, d)[1]
    known = [b for b, kind in boxes.values() if kind == "known"]
    out = {"days": [min(sdays), max(sdays), len(sdays)]}
    for name, mark in (("rule", SHARE_IN), ("share 0.5%", 0.5), ("share 2%", 2.0)):
        hist = replay(sdays, mark)
        js = sorted(hist)
        parts = [part_marks(sdays, hist, [d for d in js if d < SPLIT], levels, boxes),
                 part_marks(sdays, hist, [d for d in js if d >= SPLIT], levels, boxes, js[-1])]
        out[name] = {"parts": parts, "passes": decide(parts)}
        if name == "rule":
            out[name]["last_day"] = {"day": js[-1], "regions": hist[js[-1]]}
            out[name]["outside_known"] = {r: [n, sum(1 for d in js if r in hist[d])] for r in sorted({r for d in js for r in hist[d]})
                                          for n in [centre(r)] if not any(in_box(r, b) for b in known)}
            out[name]["runs"] = runs(hist)
    text = json.dumps(out, ensure_ascii=False, indent=1)
    if a.report:
        with open(a.report, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    print(json.dumps({n: {"passes": out[n]["passes"], "marks": [{k: x["pass"] for k, x in p.items()} for p in out[n]["parts"]]}
                      for n in ("rule", "share 0.5%", "share 2%")}))


def centre(r):
    import h3
    return [round(x, 2) for x in h3.cell_to_latlng(r)]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("test"); t.add_argument("folder"); t.add_argument("--report"); t.set_defaults(f=test_cmd)
    a = ap.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
