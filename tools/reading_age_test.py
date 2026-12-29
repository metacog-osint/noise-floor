#!/usr/bin/env python3
"""reading_age_test.py: the carried accuracy reading against the near rule (docs/validation/reading-age.md).

  python tools/reading_age_test.py day 2026-06-11 [--raw FOLDER]     # both table sets from one read, compared
  python tools/reading_age_test.py score [--report report.json]      # the marks in the write-up, over all compared days

Counts only: no aircraft address leaves a run. Nothing here uploads to the data releases or changes a published table.
The days and marks are copied from the write-up and must not change after scoring starts.
"""
import argparse
import json
import os
import shutil
import sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import h3  # noqa: E402
import pyarrow.parquet as pq  # noqa: E402

BASE = os.path.join(ROOT, "data", "reading_age")
DAYS = ["2025-11-08", "2026-01-08", "2026-03-08", "2026-05-07", "2026-06-11", "2026-08-08", "2026-10-12", "2026-11-20",
        "2026-12-08", "2026-12-21"]
FRESH, OLD = "0-1 min", "1-5 min"
MIN_POINTS, DAYS_NEEDED, MAX_UNKNOWN, MAX_UNKNOWN_AREA, AREA_MIN = 10.0, 9, 2.0, 10.0, 50


def pct(a, b, n=2):
    return round(100 * a / b, n) if b else None


def picture(rows, areas, in_box):
    """What a reader sees of one daily table: hexes with 3+ aircraft, as in the map file."""
    seen = [r for r in rows if r["aircraft"] >= 3]
    jam = {r["h3"] for r in seen if r["aircraft"] >= 5 and 100 * max(r["bad_nacp_live"] - 1, 0) / r["aircraft"] >= 10}
    regions = Counter(h3.cell_to_parent(c, 2) for c in jam)
    n, bad = sum(r["aircraft"] for r in seen), sum(r["bad_nacp_live"] for r in seen)
    out = {"hexes": len(rows), "hexes_3plus": len(seen), "jamming_hexes": len(jam),
           "jamming_regions": sum(v >= 3 for v in regions.values()), "severe_pct": pct(bad, n, 4), "areas": {}}
    for name, box in areas.items():
        sel = [r for r in seen if in_box(r, box)]
        a = sum(r["aircraft"] for r in sel)
        out["areas"][name] = {"aircraft_hexes": a, "severe_pct": pct(sum(r["bad_nacp_live"] for r in sel), a, 1) if a >= AREA_MIN else None}
    return out, jam


def same_as_published(mine, published):
    """Every column both tables have, row for row. Columns added since the day was processed are left out."""
    cols = [c for c in published.schema.names if c in mine.schema.names]
    return mine.num_rows == published.num_rows and all(mine[c].to_pylist() == published[c].to_pylist() for c in cols)


def day_cmd(a):
    import daily_job as J
    import pnt_daily as P
    from export_site_data import DAILY_AREAS
    from validate_phase1 import in_box
    work = os.path.join(BASE, "work", a.day)
    raw = a.raw or J.download_raw(a.day)
    if raw is None:
        raise SystemExit(f"{a.day}: no adsb.lol archive")
    old, new, pub = (os.path.join(work, k) for k in ("carried", "fresh", "published"))
    try:
        s = P.run(a.day, raw, old, a.workers, reading="carried", other_out=new)
    finally:
        if not a.raw:
            shutil.rmtree(raw, ignore_errors=True)
    name = f"{a.day}.parquet"
    published = pq.read_table(J.download(J.REPO, J.data_tag(a.day), name, pub))
    t0, t1 = (pq.read_table(os.path.join(f, name)) for f in (old, new))
    p0, j0 = picture(t0.to_pylist(), DAILY_AREAS, in_box)
    p1, j1 = picture(t1.to_pylist(), DAILY_AREAS, in_box)
    unknown = pq.read_table(os.path.join(new, f"{a.day}.unknown.parquet")).to_pylist()
    s1 = json.load(open(os.path.join(new, f"{a.day}.summary.json"), encoding="utf-8"))
    n1 = sum(t1["aircraft"].to_pylist())
    nu = sum(r["unknown"] for r in unknown)
    judged = {r["h3"]: r["aircraft"] for r in t1.to_pylist()}
    areas = {}
    for k, box in DAILY_AREAS.items():
        u = g = 0
        for r in unknown:
            lat, lon = h3.cell_to_latlng(r["h3"])
            if in_box({"lat": lat, "lon": lon}, box):
                u += r["unknown"]
        for c, v in judged.items():
            lat, lon = h3.cell_to_latlng(c)
            if in_box({"lat": lat, "lon": lon}, box):
                g += v
        areas[k] = {"heard": u + g, "unknown_pct": pct(u, u + g)}
    out = {"day": a.day, "control_same_as_published": same_as_published(t0, published), "seconds": s["seconds"],
           "aircraft": [s["aircraft"], s1["aircraft"]], "suspects": [s["avionics_suspects"], s1["avionics_suspects"]],
           "carried": p0, "fresh": p1, "jamming_hexes_leave": len(j0 - j1), "jamming_hexes_join": len(j1 - j0),
           "heard_aircraft_hexes": [sum(t0["aircraft"].to_pylist()), n1 + nu], "unknown_pct": pct(nu, n1 + nu),
           "unknown_by_area": areas, "reading_age": s1["reading_age"]}
    os.makedirs(os.path.join(BASE, "days"), exist_ok=True)
    json.dump(out, open(os.path.join(BASE, "days", f"{a.day}.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if not a.keep:
        shutil.rmtree(work, ignore_errors=True)
    print(json.dumps({k: out[k] for k in ("day", "control_same_as_published", "aircraft", "unknown_pct")}))


def day_marks(d):
    c = d["reading_age"]["check"]
    conf = {k: pct(c[k][3], c[k][2], 1) for k in (FRESH, OLD) if k in c}
    b = c.get("after_break", [0] * 6)
    r = {"confirmed_fresh_pct": conf.get(FRESH), "confirmed_1_5_min_pct": conf.get(OLD),
         "next_right_pct": pct(b[3], b[2], 1), "old_right_pct": pct(b[5], b[4], 1),
         "next_misses_pct": pct(b[1] - b[3], b[1], 1), "old_misses_pct": pct(b[1] - b[5], b[1], 1)}
    ok = None not in r.values()
    r["control"] = d["control_same_as_published"]
    r["A"] = ok and r["confirmed_fresh_pct"] - r["confirmed_1_5_min_pct"] >= MIN_POINTS
    r["B"] = ok and r["next_right_pct"] - r["old_right_pct"] >= MIN_POINTS and r["next_misses_pct"] < r["old_misses_pct"]
    r["C"] = d["unknown_pct"] <= MAX_UNKNOWN and all(v["unknown_pct"] <= MAX_UNKNOWN_AREA for v in d["unknown_by_area"].values()
                                                       if v["heard"] >= AREA_MIN)
    return r


def score_cmd(a):
    folder = os.path.join(BASE, "days")
    days = [json.load(open(os.path.join(folder, n), encoding="utf-8")) for n in sorted(os.listdir(folder)) if n.endswith(".json")]
    rows = {d["day"]: day_marks(d) for d in days}
    n = {k: sum(bool(r[k]) for r in rows.values()) for k in ("control", "A", "B", "C")}
    done = sorted(rows) == DAYS
    out = {"days": len(rows), "complete": done, "passed_days": n, "by_day": rows,
           "verdict": ({"control": n["control"] == len(DAYS), **{k: n[k] >= DAYS_NEEDED for k in "ABC"}} if done else "incomplete")}
    if a.report:
        json.dump({**out, "results": days}, open(a.report, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps(out, indent=1))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("day"); d.add_argument("day"); d.add_argument("--raw"); d.add_argument("--workers", type=int, default=os.cpu_count() or 2)
    d.add_argument("--keep", action="store_true", help="keep both table sets"); d.set_defaults(f=day_cmd)
    c = sub.add_parser("score"); c.add_argument("--report"); c.set_defaults(f=score_cmd)
    a = ap.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
