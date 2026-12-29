#!/usr/bin/env python3
"""swx_storm_check.py: were Noisefloor's daily aircraft series different on geomagnetic storm days? One check, with
its rule fixed before the result was looked at (docs/validation/swx-storm-days.md).

  python tools/swx_storm_check.py series [--plan P] [--cache DIR]      # fetch the day files, keep only daily counts
  python tools/swx_storm_check.py run    [--plan P] [--cache DIR] [--out RESULT.json]
  python tools/swx_storm_check.py plot   [--result RESULT.json] [--out PNG]

Every parameter comes from the plan file (docs/validation/swx-storm-days-plan.json): the measures, the storm-day
lists, the comparison, the test, the pass marks and the minimum number of storm episodes. This file holds no
constant of the check.

What is compared. A measure is a daily share: 100 x (aircraft-cells counted as bad) / (aircraft-cells), where an
aircraft-cell is one aircraft in one H3 resolution-4 cell on one UTC day. For the severe share the bad ones report
a position error of 93 m or worse (NACp below 8, live); for position loss they are heard by multilateration and
send no GNSS position. For each storm day, the measure's value minus the median of the ordinary days `step_days`,
2 x `step_days`, ... up to `window_days` before and after it (with a step of 7, the same weekday), leaving out
every storm day and the `buffer_days` around each. Storm days at most `episode_gap_days` apart form one episode,
whose value is the mean over its days. The statistic is the median over the episodes. It is compared with the same
statistic on episodes of the same shape placed at random on ordinary days near each real one, a whole number of
steps away (`draws` placements, fixed `seed`).

It measures whether the series were different on those days. It cannot say why.

Sources: this repo's pnt-data-YYYY-MM releases (derived from adsb.lol, ODbL 1.0) and the site's space weather files
(Kp from GFZ Potsdam, CC BY 4.0). The network is used only by `series` and `run`; everything else is plain
arithmetic on daily counts. Standard library, plus h3 and pyarrow when day files are read.
"""
import argparse
import bisect
import hashlib
import json
import math
import os
import random
import statistics
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLAN = os.path.join(ROOT, "docs", "validation", "swx-storm-days-plan.json")
RESULT = os.path.join(ROOT, "docs", "validation", "swx-storm-days-result.json")
FIGURE = os.path.join(ROOT, "docs", "validation", "img", "swx_storm_days.png")
CACHE = os.path.join(ROOT, "data", "swx_storm_check")          # /data/ is not tracked
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/131.0 Safari/537.36"}

TOO_FEW, MOVED, NOT_MOVED = "too few storm days to say", "moved", "did not move"


# ---------------------------------------------------------------- dates
def d2o(day):
    return date.fromisoformat(day).toordinal()


def o2d(o):
    return date.fromordinal(o).isoformat()


def day_range(first, last):
    return [o2d(o) for o in range(d2o(first), d2o(last) + 1)]


# ---------------------------------------------------------------- the comparison (no network, no plan constants)
def low_count_days(total, window, frac):
    """Days whose count is under `frac` of the median count of the other days within `window` days: a source gap.
    `total` is {ordinal: count} for the whole data set (all cells), so one rule serves every region."""
    out = set()
    for o, n in total.items():
        near = [total[r] for r in range(o - window, o + window + 1) if r != o and r in total]
        if near and n < frac * statistics.median(near):
            out.add(o)
    return out


def usable_values(counts, drop, min_count, ratio=False):
    """{ordinal: value} from {ordinal: (count, bad)}: the share in percent, or the count itself when `ratio`.
    Days in `drop` and days with fewer than `min_count` aircraft-cells have no value."""
    out = {}
    for o, (n, bad) in counts.items():
        if o in drop or n < min_count or n <= 0:
            continue
        out[o] = float(n) if ratio else 100.0 * bad / n
    return out


def excluded_days(storm, buffer):
    """Storm days and the `buffer` days each side of every one: never used as an ordinary day."""
    return {o + k for o in storm for k in range(-buffer, buffer + 1)}


def baseline(o, vals, excluded, window, min_side, step=1):
    """The median of the ordinary days a whole number of `step` days from day `o`, up to `window` days each way
    (not `o` itself), or None when fewer than `min_side` of them lie before it or after it.
    Returns (median, days before, days after)."""
    offsets = range(step, window + 1, step)
    before = [vals[o - k] for k in offsets if o - k in vals and o - k not in excluded]
    after = [vals[o + k] for k in offsets if o + k in vals and o + k not in excluded]
    if len(before) < min_side or len(after) < min_side:
        return None, len(before), len(after)
    return statistics.median(before + after), len(before), len(after)


def deviation(value, base, ratio):
    """Share: the difference in percentage points. Count: the difference in percent of the baseline."""
    return 100.0 * (value / base - 1.0) if ratio else value - base


def group_episodes(days, gap):
    """Sorted ordinals -> runs in which neighbours are at most `gap` days apart."""
    out = []
    for o in sorted(days):
        if out and o - out[-1][-1] <= gap:
            out[-1].append(o)
        else:
            out.append([o])
    return out


def sign_test(values):
    """Exact two-sided sign test on the non-zero values: (above zero, below zero, p)."""
    pos, neg = sum(1 for v in values if v > 0), sum(1 for v in values if v < 0)
    n, k = pos + neg, max(pos, neg)
    if n == 0:
        return pos, neg, None
    tail = sum(math.comb(n, i) for i in range(k, n + 1)) / 2 ** n
    return pos, neg, min(1.0, 2 * tail)


def stat(values, kind):
    return statistics.median(values) if kind == "median" else statistics.fmean(values)


def analyse(counts, storm_days, cmp, test, minimum, min_shift=None, drop=(), min_count=0, ratio=False):
    """One measure against one storm-day list. `counts` {day: (count, bad)}; `storm_days` iterable of days;
    `cmp` and `test` are the plan's comparison and test blocks; `drop` days with no value (source gaps).
    Returns the record that is published, verdict included."""
    W, B, K, S = cmp["window_days"], cmp["buffer_days"], cmp["min_ref_each_side"], cmp["step_days"]
    kind = cmp["statistic"]
    cn = {d2o(d): tuple(v) for d, v in counts.items()}
    dropped = {d2o(d) for d in drop}
    vals = usable_values(cn, dropped, min_count, ratio)
    span = (min(cn), max(cn)) if cn else (0, -1)
    storm = sorted(d2o(d) for d in storm_days)
    excl = excluded_days(storm, B)

    rows, usable = [], {}
    for o in storm:
        row = {"day": o2d(o)}
        if not span[0] <= o <= span[1]:
            row["left_out"] = "outside the days this series covers"
        elif o in dropped:
            row["left_out"] = "source gap"
        elif o not in vals:
            row["left_out"] = "no value that day (no day file, or too few aircraft-cells)"
        else:
            base, nb, na = baseline(o, vals, excl, W, K, S)
            row.update({"count": cn[o][0], "ordinary_days_before": nb, "ordinary_days_after": na})
            if base is None:
                row["left_out"] = f"fewer than {K} ordinary days to compare with on one side within {W} days"
            else:
                usable[o] = deviation(vals[o], base, ratio)
                row.update({"value": round(vals[o], 4), "baseline": round(base, 4), "difference": round(usable[o], 4)})
        rows.append(row)

    eps = []
    for run in group_episodes(storm, cmp["episode_gap_days"]):
        used = [o for o in run if o in usable]
        if used:
            eps.append({"days": [o2d(o) for o in used], "anchor": used[0], "shape": tuple(o - used[0] for o in used),
                        "value": statistics.fmean(usable[o] for o in used)})
    out = {"storm_days_listed": len(storm), "storm_days_used": len(usable), "episodes_used": len(eps),
           "minimum_episodes": minimum, "days_with_a_value": len(vals),
           "first_day": o2d(min(vals)) if vals else None, "last_day": o2d(max(vals)) if vals else None,
           "unit": "percent of the baseline count" if ratio else "percentage points", "days": rows,
           "episodes": [{"days": e["days"], "difference": round(e["value"], 4)} for e in eps]}
    if len(eps) < minimum:
        out["verdict"] = TOO_FEW
        return out

    ev = [e["value"] for e in eps]
    T = stat(ev, kind)
    pos, neg, sp = sign_test(ev)
    out.update({"statistic": round(T, 4), "statistic_kind": f"{kind} of the episode differences",
                "mean_of_episodes": round(statistics.fmean(ev), 4),
                "without_each_episode": [round(stat(ev[:i] + ev[i + 1:], kind), 4) for i in range(len(ev))],
                "sign": {"above": pos, "below": neg, "p": None if sp is None else round(sp, 4)}})

    # Placebo episodes: the same shape on ordinary days within placebo_window_days of the real one.
    cache = {}

    def placebo(anchor, shape):
        key = (anchor, shape)
        if key not in cache:
            days = [anchor + k for k in shape]
            own = excl | excluded_days(days, B)
            devs = []
            for o in days:
                if o not in vals or o in excl:
                    devs = None
                    break
                base, _, _ = baseline(o, vals, own, W, K, S)
                if base is None:
                    devs = None
                    break
                devs.append(deviation(vals[o], base, ratio))
            cache[key] = (statistics.fmean(devs), frozenset(days)) if devs else None
        return cache[key]

    P = test["placebo_window_days"]
    pools = []
    for e in eps:
        pool = [a for a in range(e["anchor"] - P, e["anchor"] + P + 1)
                if (a - e["anchor"]) % S == 0 and placebo(a, e["shape"])]
        if not pool:
            out.update({"verdict": TOO_FEW, "note": "no ordinary days to place a comparison episode on"})
            return out
        pools.append(pool)
    out["placements_to_draw_from"] = [len(pool) for pool in pools]
    rng = random.Random(test["seed"])
    null = []
    for _ in range(test["draws"]):
        taken, picked = set(), []
        for e, pool in zip(eps, pools):
            for _try in range(200):
                v, days = placebo(rng.choice(pool), e["shape"])
                if not days & taken:
                    break
            taken |= days
            picked.append(v)
        null.append(abs(stat(picked, kind)))
    null.sort()
    N = len(null)
    p = (1 + N - bisect.bisect_left(null, abs(T) - 1e-12)) / (1 + N)
    k = int(test["alpha"] * (N + 1)) - 1                 # placebo values allowed at or above the limit
    limit = null[N - 1 - k] if 0 <= k < N else None
    out.update({"p": round(p, 4), "alpha": test["alpha"], "draws": N,
                "limit": None if limit is None else round(limit, 4),
                "placebo_typical": round(statistics.median(null), 4)})
    if min_shift is not None:
        out["mark"] = min_shift
        moved = p <= test["alpha"] and abs(T) >= min_shift
        out["verdict"] = MOVED if moved else NOT_MOVED
        if not moved and p <= test["alpha"]:
            out["note"] = "a difference was found, smaller than the mark"
        if limit is not None and limit > min_shift:
            out["limit_note"] = "the test could not have seen a shift as small as the mark"
    return out


# ---------------------------------------------------------------- daily counts from the day files
def in_box(lat, lon, box):
    return box[0] <= lat <= box[1] and box[2] <= lon <= box[3]


def reduce_cells(cells, regions):
    """[(h3 cell, count, bad)] -> {region: [count, bad]}; a region is a box [lat0, lat1, lon0, lon1] on the cell
    centre, or None for every cell."""
    import h3
    out = {name: [0, 0] for name in regions}
    boxes = {name: box for name, box in regions.items() if box}
    for cell, n, bad in cells:
        for name, box in regions.items():
            if box is None:
                out[name][0] += n
                out[name][1] += bad
        if boxes:
            lat, lon = h3.cell_to_latlng(cell)
            for name, box in boxes.items():
                if in_box(lat, lon, box):
                    out[name][0] += n
                    out[name][1] += bad
    return out


def map_cells(raw, spec):
    obj = json.loads(raw)
    cols = obj["cols"]
    ih, ia, ib = cols.index("h3"), cols.index(spec["count"]), cols.index(spec["bad"])
    return [(c[ih], c[ia], c[ib]) for c in obj["cells"]]


def parquet_cells(raw, spec):
    import io
    import pyarrow.parquet as pq
    t = pq.read_table(io.BytesIO(raw), columns=["h3", spec["count"], spec["bad"]]).to_pydict()
    return list(zip(t["h3"], t[spec["count"]], t[spec["bad"]]))


def get(url, timeout=120):
    """The bytes at `url`, or None when the server says there is no such file."""
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if attempt == 2:
                raise
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if attempt == 2:
                raise
    return None


def build_series(plan, cache, log=print):
    """{data set: {day: {region: [count, bad]}}} for every day of each data set's span, from the day files.
    Kept in `cache`/series.json with each file's SHA-256, so a second run reads nothing from the network."""
    os.makedirs(cache, exist_ok=True)
    path = os.path.join(cache, "series.json")
    store = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {}
    regions = plan["regions"]
    key = hashlib.sha256(json.dumps([regions, plan["data"]], sort_keys=True).encode()).hexdigest()[:16]
    if store.get("key") != key:
        store = {"key": key, "sets": {}}
    for name, spec in plan["data"].items():
        got = store["sets"].setdefault(name, {})
        todo = [d for d in day_range(spec["from"], spec["to"]) if d not in got]
        if not todo:
            continue
        log(f"{name}: fetching {len(todo)} day files")
        read = parquet_cells if spec["url"].endswith(".parquet") else map_cells

        def one(day, spec=spec, read=read):
            raw = get(spec["url"].format(month=day[:7], day=day))
            if raw is None:
                return day, {"missing": True}
            return day, {"sha256": hashlib.sha256(raw).hexdigest(), "regions": reduce_cells(read(raw, spec), regions)}
        with ThreadPoolExecutor(6) as ex:
            for i, (day, rec) in enumerate(ex.map(one, todo), 1):
                got[day] = rec
                if i % 50 == 0 or i == len(todo):
                    log(f"  {i}/{len(todo)}")
                    with open(path, "w", encoding="utf-8", newline="\n") as f:
                        json.dump(store, f, separators=(",", ":"))
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(store, f, separators=(",", ":"))
    return store["sets"]


def region_counts(day_recs, region):
    return {d: tuple(r["regions"][region]) for d, r in day_recs.items() if not r.get("missing")}


# ---------------------------------------------------------------- the storm-day lists, checked against the live files
def list_check(plan, log=print):
    """Recompute each storm-day list from the site's space weather files and say whether it still matches the
    plan. The run always uses the plan's lists; a difference is reported, never applied."""
    out = {}
    hist = idx = None
    try:
        hist = json.loads(get(plan["sources"]["swx_history"]))
        idx = json.loads(get(plan["sources"]["swx_index"]))
    except Exception as e:  # noqa: BLE001
        log(f"space weather files not read: {e}")
    for sl in plan["storm_lists"]:
        rec = {"days_in_plan": len(sl["days"])}
        if "g_min" in sl and hist:
            now = sorted(r["day"] for r in hist["days"]
                         if plan["span"]["from"] <= r["day"] <= plan["span"]["to"] and (r.get("g_max") or 0) >= sl["g_min"])
            rec.update({"file_generated": hist.get("generated"), "same_as_plan": now == sorted(sl["days"]),
                        "only_in_plan": sorted(set(sl["days"]) - set(now)), "only_in_file": sorted(set(now) - set(sl["days"]))})
        elif sl.get("field") and idx:
            rows = [r for r in idx["days"] if plan["span"]["from"] <= r["day"] <= plan["span"]["to"]]
            now = sorted(r["day"] for r in rows if r.get(sl["field"]) is True)
            rec.update({"file_generated": idx.get("generated"), "same_as_plan": now == sorted(sl["days"]),
                        "days_with_a_recorded_answer": sum(1 for r in rows if r.get(sl["field"]) is not None),
                        "only_in_plan": sorted(set(sl["days"]) - set(now)), "only_in_file": sorted(set(now) - set(sl["days"]))})
        out[sl["id"]] = rec
    return out


# ---------------------------------------------------------------- run
def run_plan(plan, sets):
    """Every measure against every storm-day list, from the daily counts in `sets`."""
    g, cmp = plan["gaps"], plan["comparison"]
    low = {}
    for name, recs in sets.items():
        total = {d2o(d): v[0] for d, v in region_counts(recs, g["low_count_region"]).items() if d not in g["drop_days"]}
        low[name] = sorted(o2d(o) for o in low_count_days(total, g["low_count_window_days"], g["low_count_frac"]))
    results = []
    for sl in plan["storm_lists"]:
        for m in plan["measures"]:
            if m["id"] not in sl["measures"]:
                continue
            recs = sets[m["data"]]
            counts = region_counts(recs, m["region"])
            drop = set(g["drop_days"]) | set(low[m["data"]])
            mark = m.get("min_shift") if m["role"] == "primary" and sl["role"] == "primary" else None
            r = analyse(counts, sl["days"], cmp, plan["test"], plan["minimum_episodes"], mark, drop, g["min_count"])
            c = analyse(counts, sl["days"], cmp, plan["test"], plan["minimum_episodes"], None, drop, g["min_count"], ratio=True)
            for k in ("days", "storm_days_listed", "minimum_episodes", "days_with_a_value", "first_day", "last_day"):
                c.pop(k, None)
            if "verdict" in c and c["verdict"] != TOO_FEW:
                c.pop("verdict")
            results.append({"list": sl["id"], "measure": m["id"], "role": "primary" if mark is not None else "reported only",
                            **r, "aircraft_cells": c})
    return {"low_count_days": low, "results": results}


def series_block(plan, sets):
    """The daily counts the result rests on, small enough to publish: {data set: {days, missing, regions}}."""
    out = {}
    for name, recs in sets.items():
        days = sorted(d for d, r in recs.items() if not r.get("missing"))
        out[name] = {"days": days, "no_file": sorted(d for d, r in recs.items() if r.get("missing")),
                     "regions": {reg: {"count": [recs[d]["regions"][reg][0] for d in days],
                                       "bad": [recs[d]["regions"][reg][1] for d in days]} for reg in plan["regions"]}}
    return out


def sets_from_block(block):
    """The inverse of series_block(), so a published result can be recomputed without the network."""
    sets = {}
    for name, b in block.items():
        recs = {d: {"missing": True} for d in b["no_file"]}
        for i, d in enumerate(b["days"]):
            recs[d] = {"regions": {reg: [v["count"][i], v["bad"][i]] for reg, v in b["regions"].items()}}
        sets[name] = recs
    return sets


def write_result(res, series, out_path):
    """The result as indented JSON, with the daily counts (key `series`, last) on one line per data set."""
    head = json.dumps(res, indent=1, ensure_ascii=False)
    assert head.endswith("\n}")
    body = ",\n".join(f'  {json.dumps(k)}: {json.dumps(v, separators=(",", ":"))}' for k, v in series.items())
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(head[:-2] + ',\n "series": {\n' + body + "\n }\n}\n")


def run(plan_path, cache, out_path):
    plan = json.load(open(plan_path, encoding="utf-8"))
    sets = build_series(plan, cache)
    res = {"plan": plan["name"], "plan_sha256": hashlib.sha256(open(plan_path, "rb").read().replace(b"\r\n", b"\n")).hexdigest(),
           "run_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
           "licence": "ODbL 1.0 for the aircraft counts (derived from adsb.lol); Kp from GFZ Potsdam, CC BY 4.0",
           "storm_lists_now": list_check(plan), **run_plan(plan, sets)}
    write_result(res, series_block(plan, sets), out_path)
    for r in res["results"]:
        if r["role"] == "primary":
            print(f"{r['list']:10s} {r['measure']:24s} {r['verdict']:28s} episodes {r['episodes_used']}"
                  + (f"  shift {r['statistic']:+.3f}  p {r['p']:.4f}  limit {r['limit']:.3f}  mark {r['mark']}" if "p" in r else ""))
    return res


# ---------------------------------------------------------------- figure
def span_label(days):
    """['2026-01-19', '2026-01-21'] -> '19 to 21 Jan 2026' (one day: '4 Jul 2026')."""
    a, b = date.fromisoformat(days[0]), date.fromisoformat(days[-1])
    tail = f"{b.day} {b.strftime('%b %Y')}"
    if a == b:
        return tail
    return f"{a.day} to {tail}" if (a.year, a.month) == (b.year, b.month) else f"{a.day} {a.strftime('%b')} to {tail}"


def plot(result_path, out_path, plan_path=PLAN):
    """One panel per primary measure with a test. Each storm episode's difference has a row of its own; below
    them, on rows of their own, the median of the episodes and the range that the same median took for episodes
    placed on ordinary days. No mark shares a row with another, so nothing overlaps."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    res = json.load(open(result_path, encoding="utf-8"))
    plan = json.load(open(plan_path, encoding="utf-8"))
    label = {m["id"]: m["label"] for m in plan["measures"]}
    rows = [r for r in res["results"] if r["role"] == "primary" and "p" in r]
    if not rows:
        print("no primary measure had a test: no figure")
        return None
    fig, axes = plt.subplots(len(rows), 1, figsize=(8.0, 3.5 * len(rows)), squeeze=False)
    for ax, r in zip(axes[:, 0], rows):
        eps = r["episodes"]
        n = len(eps)
        y = [n + 3 - i for i in range(n)]                 # episodes on rows n+3 .. 4; rows 2 and 1 below a gap
        ax.scatter([e["difference"] for e in eps], y, s=34, color="#1f4e79", zorder=3)
        ax.scatter([r["statistic"]], [2.1], s=60, marker="D", color="#c0392b", zorder=3)
        ax.barh([0.8], [2 * r["limit"]], left=[-r["limit"]], height=0.5, color="#9a9a9a", zorder=2)
        ax.set_yticks(y + [2.1, 0.8])
        ax.set_yticklabels([span_label(e["days"]) for e in eps]
                           + ["median of the episodes", f"same median on ordinary days\n({100 * (1 - r['alpha']):g}% of placements)"],
                           fontsize=8)
        ax.set_ylim(0.1, n + 3.7)
        ax.axhline(3.05, color="#bbbbbb", lw=0.6)
        lim = 1.2 * max([abs(e["difference"]) for e in eps] + [r["limit"], abs(r["statistic"])])
        ax.set_xlim(-lim, lim)
        ax.set_xlabel("storm days minus the same weekdays around them, percentage points", fontsize=8)
        ax.set_title(label[r["measure"]].replace(", ", "\n", 1), fontsize=9, loc="left")
        ax.tick_params(axis="x", labelsize=8)
        for sp in ("top", "right"):
            ax.spines[sp].set_visible(False)
    fig.tight_layout(h_pad=2.0)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    fig.savefig(out_path, dpi=110)
    plt.close(fig)
    return out_path


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("cmd", choices=("series", "run", "plot"))
    ap.add_argument("--plan", default=PLAN)
    ap.add_argument("--cache", default=CACHE)
    ap.add_argument("--out")
    ap.add_argument("--result", default=RESULT)
    a = ap.parse_args(argv)
    if a.cmd == "series":
        sets = build_series(json.load(open(a.plan, encoding="utf-8")), a.cache)
        for name, recs in sets.items():
            have = sorted(d for d, r in recs.items() if not r.get("missing"))
            print(f"{name}: {len(have)} days with a file, {len(recs) - len(have)} without; {have[0]} to {have[-1]}")
    elif a.cmd == "run":
        run(a.plan, a.cache, a.out or RESULT)
    else:
        print(plot(a.result, a.out or FIGURE, a.plan))


if __name__ == "__main__":
    sys.exit(main())
