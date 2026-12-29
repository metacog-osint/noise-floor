#!/usr/bin/env python3
"""swarm_daily.py: the last 8 days of Swarm A, B and C receiver data -> one small public map file.

The map of added noise in the GPS bands from tools/swarm_pcode.py, tested in docs/validation/swarm-pcode.md. ESA posts
whole days about three days late. For each day not yet done (looking back LOOKBACK days) it fetches the receiver and
orbit files, keeps the day's sums per map cell in data/swarm/sums/, averages the 8 days that end on it, writes
data/swarm/daily/<day>.swarm.json and uploads it to this repo's release `swarm-data`, which the site deploy reads
(tools/site_layers.py). No key is needed.

Each cell in the file is [h3, drop in dB, kind]: kind 1 raised (3 dB or more), 2 closer than 1,500 km to a strong cell,
so it can't be judged, 3 strong (10 dB or more). Aggregates only: no receiver data.

  python tools/swarm_daily.py [--day 2026-12-20] [--no-upload] [--work]

--work also keeps the days' sums in the release layer-work, for a machine that starts with an empty data/ folder.
"""
import argparse
import json
import os
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import layer_release as LR  # noqa: E402
import swarm_pcode as Q  # noqa: E402
import swarm_rfi as S  # noqa: E402

OUT = os.path.join(S.DATA, "daily")
SUMS = os.path.join(S.DATA, "sums")
REPO, TAG = "metacog-osint/noise-floor", "swarm-data"
WINDOW, MIN_DAYS = 8, 6             # days averaged; fewer than MIN_DAYS makes no file
LOOKBACK, MIN_AGE_DAYS = 10, 2
FULL_AGE_DAYS = 6                   # after this a day is made with two satellites if the third has no files
CREDIT = ["Data provided by the European Space Agency (ESA)", "© ESA {year}", "Broadcast navigation: IGS via BKG",
          "Processed by Noisefloor"]
LICENCE = ("Derived from ESA Swarm Level 1b data under ESA's Terms and Conditions for Earth observation data "
           "(ESA-EOPG-PDGS-PR-1): results may be published with credit")
NOTES = ("Maps of added noise in the GPS bands heard by the GPS receivers of ESA's Swarm satellites, by region (H3 "
         "res 2), each the average of 8 days, made by tools/swarm_daily.py. Aggregates only. Method and test: "
         "docs/validation/swarm-pcode.md. " + "; ".join(c.format(year="(year of the day shown)") for c in CREDIT) + ".")
KIND = {1: "raised", 2: "cannot tell", 3: "strong"}


def window(day):
    d = date.fromisoformat(day)
    return [str(d - timedelta(days=k)) for k in range(WINDOW - 1, -1, -1)]


def sums_path(day):
    return os.path.join(SUMS, f"{day}.parquet")


def write_sums(day):
    """The day's steps and summed drop per cell, kept so the next seven files need not fetch the day again."""
    import pyarrow as pa
    import pyarrow.parquet as pq
    s = Q.day_sums(day)
    if s is None:
        return False
    i = np.nonzero(s[0])[0]
    ids = Q.cells()["ids"]
    os.makedirs(SUMS, exist_ok=True)
    sats = "".join(x for x in S.SATS if os.path.exists(Q.links_path(day, x)))
    t = pa.table({"h3": [ids[j] for j in i], "steps": s[0][i].astype(np.int32), "drop_sum": s[1][i]})
    pq.write_table(t.replace_schema_metadata({"satellites": sats}), sums_path(day) + ".part", compression="zstd")
    os.replace(sums_path(day) + ".part", sums_path(day))
    return True


def read_sums(day):
    import pyarrow.parquet as pq
    if not os.path.exists(sums_path(day)):
        return None
    t = pq.read_table(sums_path(day))
    ix = Q.cells()["ix"]
    n, z = np.zeros(len(ix), np.float32), np.zeros(len(ix), np.float32)
    j = [ix[h] for h in t["h3"].to_pylist()]
    n[j], z[j] = t["steps"].to_numpy(), t["drop_sum"].to_numpy()
    return n, z


def ready(files, day, today):
    """Which satellites have both kinds of file for the day, and whether that is enough to make it."""
    d = date.fromisoformat(day)
    sats = [s for s in S.SATS if S.for_day(files["GPS", s], d) and S.for_day(files["MOD", s], d)]
    age = (today - d).days
    return sats, age >= MIN_AGE_DAYS and (len(sats) == 3 or (age >= FULL_AGE_DAYS and len(sats) == 2))


def make_days(days, today, procs):
    """Fetch and sum every day of `days` that has no sums yet and whose files are complete."""
    todo = [d for d in days if not os.path.exists(sums_path(d))]
    need = [d for d in todo if not all(os.path.exists(Q.links_path(d, s)) for s in S.SATS)]
    go = []
    if need:
        files = {(k, s): S.listing(k, s) for s in S.SATS for k in ("GPS", "MOD")}
        for d in need:
            sats, ok = ready(files, d, today)
            print(f"{d}: files for satellites {''.join(sats) or 'none'}" + ("" if ok else ", not complete"))
            go += [d] if ok else []
        if go:
            Q.links(go, procs)
    for d in todo:                              # never a day left half fetched by a run that was cut short
        if d not in need or d in go:
            write_sums(d)


def regions(db, kind):
    """Groups of raised or strong cells: size and strongest cell, to the whole degree, strongest first. No place names:
    a name would suggest a site, and a cell draws on passes up to 1,000 km away."""
    import cygnss_checks as K
    ll, out = Q.cells()["ll"], []
    for v in (3, 1):
        i = np.nonzero(kind == v)[0]
        if not len(i):
            continue
        lab = np.asarray(K.single_linkage(ll[i, 0].tolist(), ll[i, 1].tolist(), 500.0))
        for g in np.unique(lab):
            m = i[lab == g]
            p = m[db[m].argmax()]
            la, lo = (int(round(float(x))) for x in ll[p])
            out.append({"kind": KIND[v], "cells": int(len(m)), "db": round(float(db[p]), 1), "lat": la, "lon": lo})
    return sorted(out, key=lambda r: -r["db"])


def summarise(day):
    """The map file of the 8 days ending on `day`, or None when too few of them have data."""
    have = {d: s for d in window(day) for s in [read_sums(d)] if s is not None}
    if day not in have or len(have) < MIN_DAYS:
        return None
    db = Q.field(list(have.values()))
    k = Q.classes(db)
    ids = Q.cells()["ids"]
    return {"day": day, "first_day": min(have), "days": sorted(have), "licence": LICENCE,
            "credit": [c.format(year=day[:4]) for c in CREDIT], "res": 2, "radius_km": Q.RADIUS_KM,
            "raised_db": Q.RAISED_DB, "strong_db": Q.BLOCK_DB, "reach_km": Q.REACH_KM,
            "judged_cells": int(np.isin(k, (0, 1, 3)).sum()), "raised_cells": int((k == 1).sum()),
            "cannot_tell_cells": int((k == 2).sum()), "strong_cells": int((k == 3).sum()),
            "cells": [[ids[i], round(float(db[i]), 1), int(k[i])] for i in np.nonzero(k > 0)[0]],
            "regions": regions(db, k), "method": "tools/swarm_pcode.py; docs/validation/swarm-pcode.md"}


def gh(*args, check=True):
    r = subprocess.run(["gh", *args], capture_output=True, text=True)
    if check and r.returncode:
        raise RuntimeError(f"gh {' '.join(args[:2])}: {r.stderr.strip()[:300]}")
    return r


def write(day, no_upload):
    s = summarise(day)
    if s is None:
        print(f"{day}: too few days with data, no file")
        return None
    os.makedirs(OUT, exist_ok=True)
    out = os.path.join(OUT, f"{day}.swarm.json")
    with open(out + ".part", "w", encoding="utf-8", newline="\n") as f:
        json.dump(s, f, ensure_ascii=False, separators=(",", ":"))
    print(f"{day}: {s['strong_cells']} strong, {s['raised_cells']} raised and {s['cannot_tell_cells']} cells that can't "
          f"be judged, from {len(s['days'])} days")
    if not no_upload:                           # kept as <day>.swarm.json only once uploaded: a failed upload retries
        if gh("release", "view", TAG, "-R", REPO, check=False).returncode:
            gh("release", "create", TAG, "-R", REPO, "--title", "Swarm receiver maps, 8-day averages", "--notes", NOTES,
               "--latest=false")
        os.replace(out + ".part", out)
        try:
            gh("release", "upload", TAG, "-R", REPO, "--clobber", out)
        except Exception:
            os.replace(out, out + ".part")
            raise
        print(f"{day}: uploaded to release {TAG}")
    else:
        os.replace(out + ".part", out)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--day", action="append", help="this day (default: the days of the last LOOKBACK not yet done)")
    ap.add_argument("--no-upload", action="store_true")
    ap.add_argument("--work", action="store_true", help="share the days' sums through the release layer-work")
    ap.add_argument("--procs", type=int, default=3)
    a = ap.parse_args(argv)
    now = datetime.now(timezone.utc)
    print(f"=== swarm_daily {now:%Y-%m-%dT%H:%MZ}")
    today = now.date()
    days = sorted(a.day) if a.day else [str(today - timedelta(days=k)) for k in range(LOOKBACK, MIN_AGE_DAYS - 1, -1)]
    if not a.day and not LR.adopt_or_stop(TAG, OUT, ".swarm.json", days):
        return 1
    days = [d for d in days if a.day or not os.path.exists(os.path.join(OUT, f"{d}.swarm.json"))]
    need = sorted({w for d in days for w in window(d)})
    if a.work and need:
        LR.pull_work("swarm", SUMS, need)
    make_days(need, today, a.procs)
    if a.work and need and not a.no_upload:
        LR.push_work("swarm", SUMS, need)
    for d in days:
        if os.path.exists(sums_path(d)):
            write(d, a.no_upload)
    return 0


if __name__ == "__main__":
    sys.exit(main())
