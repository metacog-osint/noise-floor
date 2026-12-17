#!/usr/bin/env python3
"""source_area_test.py: test the radio-horizon localizer (tools/horizon_fix.py, v3) against interference tests whose
centre or jammer position is published. Method and pass mark: docs/validation/source-areas.md (fixed before the run).

  python tools/source_area_test.py cases               # candidates: FAA GPS test advisories, non-US GNSS test NOTAMs
  python tools/source_area_test.py screen              # which candidate days show degradation (published hourly files)
  python tools/source_area_test.py extract [--day D]   # raw adsb.lol days -> onsets per selected case, raw deleted after
  python tools/source_area_test.py run                 # localizer, bootstrap radius, baselines
  python tools/source_area_test.py score               # pass mark and tables (markdown)

Work files in data/source_area/ (gitignored). The case list is written to docs/validation/source-areas-cases.csv.
Inputs: data/declared/faa_gps_tests.json and the <day>.gnss-notams.json files (release declared-data), the published
<day>.hourly.parquet files (releases pnt-data-YYYY-MM), and the raw adsb.lol archive days (ODbL 1.0). The onset files
keep positions, heights, headings and times only, no aircraft addresses.
"""
import argparse, csv, glob, gzip, json, math, os, re, shutil, sys, urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from multiprocessing import Pool

import h3
import numpy as np
import orjson
import pyarrow.parquet as pq

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
import horizon_fix as HF                    # noqa: E402
import coast                                # noqa: E402

WORK = os.path.join(ROOT, "data", "source_area")
CASES_CSV = os.path.join(ROOT, "docs", "validation", "source-areas-cases.csv")
FAA = os.path.join(ROOT, "data", "declared", "faa_gps_tests.json")
REPO = "metacog-osint/noise-floor"
FIRST_DAY, LAST_DAY = "2025-10-01", "2026-12-16"

# ---- pre-registered settings (docs/validation/source-areas.md, section 3); change only with a new test ----
SCREEN_KM = 400          # cells within this distance of the stated centre form the case's event area
MIN_AIRCRAFT = 3         # a cell-hour counts when it holds at least this many aircraft
DEGRADED_SHARE = 0.20    # ... and at least this share of them (and at least 2) report severe GPS error (bad_nacp_live)
ACTIVE_MIN = 10          # active: at least this many degraded cell-hours in the case's hours
ACTIVE_RATIO = 3.0       # ... and at least this many times (comparison + 1) on the comparison day, same cells and hours
SITE_ROUND = 0.5         # one case per stated centre rounded to this many degrees: its most degraded day
MAX_CASES = 32           # more sites than this: a fixed-seed random sample
SEED = 20261217
GRID_HALF = 3.0          # localizer grid: +-3 degrees of latitude around the event centroid (longitude scaled by 1/cos)
MARGIN = 3.0             # onsets are taken from the grid plus this margin (degrees of latitude, scaled likewise)
STEP = 0.1
MIN_ALT = 20000
MIN_ONSETS = 300         # onsets inside the grid; fewer: not estimated
BOOT = 20
RADIUS_FLOOR = 25.0      # km


def km(a, b, c, d):
    return HF.km(a, b, c, d)


def jdump(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".part", "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, indent=1)
    os.replace(path + ".part", path)


def jload(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def get(url, dest):
    if os.path.exists(dest):
        return dest
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "noise-floor"}), timeout=120) as r, \
                open(dest + ".part", "wb") as f:
            shutil.copyfileobj(r, f, 8 << 20)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise
    os.replace(dest + ".part", dest)
    return dest


def days_between(a, b):
    d, e = date.fromisoformat(a), date.fromisoformat(b)
    while d <= e:
        yield d.isoformat()
        d += timedelta(days=1)


def minutes(iso):
    t = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    return t.date().isoformat(), t.hour * 60 + t.minute


def split_by_day(t0, t1):
    """[t0, t1) as {day: [(m0, m1)]} in UTC minutes of each day."""
    out = defaultdict(list)
    s, e = datetime.fromisoformat(t0.replace("Z", "+00:00")), datetime.fromisoformat(t1.replace("Z", "+00:00"))
    while s < e:
        nxt = datetime.combine(s.date() + timedelta(days=1), datetime.min.time(), timezone.utc)
        end = min(e, nxt)
        out[s.date().isoformat()].append((s.hour * 60 + s.minute, 1440 if end == nxt else end.hour * 60 + end.minute))
        s = end
    return out


# ---------- cases ----------

PSN_RE = re.compile(r"(?:PSN|POSITION|CENTRED ON|CENTERED ON|CENTRE|CENTER|CENTERED AT|CENTRED AT)\s*:?\s*(?:PSN\s*)?"
                    r"(\d{2})(\d{2})(\d{2})?([NS])\s*(\d{3})(\d{2})(\d{2})?([EW])")
COORD_RE = re.compile(r"^(\d{2})(\d{2})([NS])(\d{3})(\d{2})([EW])$")
TIME_RANGE = re.compile(r"\b(\d{4})\s*-\s*(\d{4})\b")
TEST_RE = re.compile(r"\bTEST(?:S|ING)?\b|\bEXER\b|EXERCISE(?!\s+(?:\w+\s+)?CAUTION)|\bTRIALS?\b|JAMMERS LOCATED|"
                     r"JAMMING RISK|RISK OF GNSS JAMMING|RECEIVERS DISTURBANCE")
US_FIRS = re.compile(r"^(K|Z[A-Z]{2}$|PA|PH|PG|TJ|NSTU)")


def dms(d, m, s, h):
    v = int(d) + int(m) / 60 + int(s or 0) / 3600
    return round(-v if h in "SW" else v, 4)


def notam_windows(n):
    """{day: [(m0, m1)]} from a NOTAM's effective span and, where it can be read, its schedule (D field)."""
    t0, t1 = n.get("effectiveStart"), n.get("effectiveEnd")
    if not t0 or not t1 or t1 == "PERM":
        return {}
    span = split_by_day(t0, t1)
    sched = (n.get("schedule") or "").upper()
    times = TIME_RANGE.findall(sched)
    if not times:
        return dict(span)
    head = sched[:TIME_RANGE.search(sched).start()]
    daynums = {int(x) for x in re.findall(r"\b(\d{1,2})\b", head) if 1 <= int(x) <= 31}
    out = {}
    for day, ws in span.items():
        if daynums and int(day[8:]) not in daynums:
            continue
        keep = []
        for a, b in times:
            m0, m1 = int(a[:2]) * 60 + int(a[2:]), int(b[:2]) * 60 + int(b[2:])
            if m1 <= m0:
                m1 = 1440
            for w0, w1 in ws:
                lo, hi = max(w0, m0), min(w1, m1)
                if hi > lo:
                    keep.append((lo, hi))
        if keep:
            out[day] = keep
    return out


def kind_of(lat, lon, country):
    land = coast.on_land(lat, lon)
    where = "land" if land else "sea"
    if country == "US":
        region = ("Alaska" if lat > 50 else "Hawaii and Pacific" if lon < -150 or lon > 100 else
                  "Caribbean" if lat < 24 and lon > -70 else "contiguous US")
        return f"US test advisory, {region}, {where}"
    return f"non-US test notice, {where}"


def cmd_cases(a):
    if not os.path.exists(FAA):
        os.makedirs(os.path.dirname(FAA), exist_ok=True)
        os.system(f'gh release download declared-data -R {REPO} -p faa_gps_tests.json -D "{os.path.dirname(FAA)}"')
    cands, listed = [], []
    for t in jload(FAA)["tests"].values():
        per = defaultdict(list)
        for w0, w1 in t.get("windows") or []:
            for day, ws in split_by_day(w0, w1).items():
                per[day] += ws
        for day, ws in per.items():
            if FIRST_DAY <= day <= LAST_DAY:
                cands.append({"key": f"{t['id']}|{day}", "test": t["id"], "day": day, "windows": ws,
                              "lat": t["centre"][0], "lon": t["centre"][1], "place": t["place"],
                              "source": f"FAA SPANS flight advisory {t['id']}", "url": t.get("pdf_url") or t.get("notice_url"),
                              "precision": "test centre stated to 1 arc-second; emitter positions not stated",
                              "kind": kind_of(*t["centre"], "US")})
    ndir = os.path.join(WORK, "notams")
    os.makedirs(ndir, exist_ok=True)
    os.system(f'gh release download declared-data -R {REPO} -p "*.gnss-notams.json" -D "{ndir}" --skip-existing')
    seen = set()
    for f in sorted(glob.glob(os.path.join(ndir, "*.gnss-notams.json"))):
        for x in jload(f)["notices"]:
            n = x["notam"]
            txt = re.sub(r"\s+", " ", (n.get("text") or "").upper())
            fir = n.get("affectedFir") or ""
            if US_FIRS.match(fir) or n["id"] in seen or not re.search(r"GNSS|GPS", txt):
                continue
            seen.add(n["id"])
            reported = re.search(r"REPORTED|UNKNOWN ORIGIN|HAZARDOUS SITUATION", txt)
            # a test notice names a test, exercise, trial or jammer activity; warnings of interference that "may occur"
            # in a FIR or near an aerodrome give no source and are listed, not scored (section 2)
            test = TEST_RE.search(txt)
            if not test and not reported:
                if re.search(r"JAM|INTERFERENCE|SPOOF", txt):
                    c = COORD_RE.match(n.get("coordinates") or "")
                    if c:
                        listed.append({"test": f"NOTAM {n.get('number')} ({fir})", "lat": dms(c.group(1), c.group(2), 0, c.group(3)),
                                       "lon": dms(c.group(4), c.group(5), 0, c.group(6)), "place": n.get("location") or fir,
                                       "source": f"NOTAM {n.get('number')}, FIR {fir}, issued {(n.get('issued') or '')[:10]}",
                                       "url": f"release declared-data, {os.path.basename(f)}",
                                       "precision": "notice reference point (Q line)", "kind": "non-US warning notice",
                                       "day": (n.get("effectiveStart") or "")[:10],
                                       "note": "warning that interference may occur, no stated source: listed, not scored"})
                continue
            m = PSN_RE.search(txt)
            if m:
                lat, lon = dms(*m.group(1, 2, 3, 4)), dms(*m.group(5, 6, 7, 8))
                prec = ("jammer position stated within 1 NM" if "JAMMERS LOCATED" in txt else
                        "area centre stated to 1 arc-second" if m.group(3) else "area centre stated to 1 arc-minute")
            else:
                c = COORD_RE.match(n.get("coordinates") or "")
                if not c:
                    continue
                lat, lon = dms(c.group(1), c.group(2), 0, c.group(3)), dms(c.group(4), c.group(5), 0, c.group(6))
                prec = "notice reference point (Q line), stated to 1 arc-minute"
            row = {"test": f"NOTAM {n.get('number')} ({fir})", "lat": lat, "lon": lon, "place": n.get("location") or fir,
                   "source": f"NOTAM {n.get('number')}, FIR {fir}, issued {(n.get('issued') or '')[:10]}",
                   "url": f"release declared-data, {os.path.basename(f)}", "precision": prec,
                   "kind": kind_of(lat, lon, "")}
            if reported:
                listed.append({**row, "day": (n.get("effectiveStart") or "")[:10],
                               "note": "reported interference area, not a stated source: listed, not scored"})
                continue
            for day, ws in notam_windows(n).items():
                if FIRST_DAY <= day <= LAST_DAY:
                    cands.append({**row, "key": f"{row['test']}|{day}", "day": day, "windows": ws})
    jdump(os.path.join(WORK, "candidates.json"), {"candidates": cands, "listed": listed})
    print(json.dumps({"candidates": len(cands), "tests": len({c["test"] for c in cands}),
                      "days": len({c["day"] for c in cands}), "listed_unscored": len(listed)}))


# ---------- screen ----------

def hourly(day):
    p = os.path.join(WORK, "hourly", f"{day}.hourly.parquet")
    return get(f"https://github.com/{REPO}/releases/download/pnt-data-{day[:7]}/{day}.hourly.parquet", p)


_CELL = {}


def centre_of(cell):
    if cell not in _CELL:
        _CELL[cell] = h3.cell_to_latlng(cell)
    return _CELL[cell]


_DAY = {}


def day_table(day):
    """One day's degraded cell-hours {hour: [(cell, lat, lon, aircraft, bad)]} and, per res-2 region, the res-4 cells
    with MIN_AIRCRAFT or more aircraft in some hour; None when the file is missing."""
    if day not in _DAY:
        p = hourly(day)
        if p is None:
            _DAY[day] = None
        else:
            t = pq.read_table(p, columns=["h3", "hour", "aircraft", "bad_nacp_live"]).to_pydict()
            deg, busy = defaultdict(list), set()
            for c, h, n, b in zip(t["h3"], t["hour"], t["aircraft"], t["bad_nacp_live"]):
                if n >= MIN_AIRCRAFT:
                    busy.add(c)
                    if b >= max(2, DEGRADED_SHARE * n):
                        deg[int(h)].append((c, *centre_of(c), n, b))
            cov = defaultdict(set)
            for c in busy:
                cov[h3.cell_to_parent(c, 2)].add(c)
            _DAY[day] = {"deg": deg, "cov": cov}
        if len(_DAY) > 60:
            _DAY.pop(next(iter(_DAY)))
    return _DAY[day]


def hours_of(ws):
    return sorted({h for m0, m1 in ws for h in range(m0 // 60, (m1 - 1) // 60 + 1)})


def degraded(tab, hours, lat, lon):
    """[(cell, hour, aircraft, bad)] degraded cell-hours within SCREEN_KM of (lat, lon) in the given hours."""
    return [(c, h, n, b) for h in hours for c, la, lo, n, b in tab["deg"].get(h, ())
            if abs(la - lat) < 4 and km(la, lo, lat, lon) <= SCREEN_KM]


def coverage_cells(tab, lat, lon):
    """Res-4 cells in the centre's res-2 region with MIN_AIRCRAFT or more aircraft in some hour of the day (of 49)."""
    return len(tab["cov"].get(h3.cell_to_parent(h3.latlng_to_cell(lat, lon, 4), 2), ()))


def mean_point(pts):
    x = y = z = 0.0
    for la, lo in pts:
        p, l = math.radians(la), math.radians(lo)
        x += math.cos(p) * math.cos(l); y += math.cos(p) * math.sin(l); z += math.sin(p)
    return round(math.degrees(math.atan2(z, math.hypot(x, y))), 4), round(math.degrees(math.atan2(y, x)), 4)


def cmd_screen(a):
    C = jload(os.path.join(WORK, "candidates.json"))
    cands = C["candidates"]
    by_test_day = defaultdict(set)
    for c in cands:
        by_test_day[c["test"]].add(c["day"])
    need = set()
    for c in cands:
        need.add(c["day"])
        d0 = date.fromisoformat(c["day"])
        need.update((d0 - timedelta(days=7 * k)).isoformat() for k in range(1, 5))
    with ThreadPoolExecutor(8) as ex:
        list(ex.map(hourly, sorted(need)))
    rows = []
    for c in sorted(cands, key=lambda c: (c["day"], c["key"])):
        tab = day_table(c["day"])
        if tab is None:
            rows.append({**c, "status": "no published hourly file"}); continue
        hrs = hours_of(c["windows"])
        deg = degraded(tab, hrs, c["lat"], c["lon"])
        comp, ncomp = None, None
        d0 = date.fromisoformat(c["day"])
        for k in range(1, 5):
            cd = (d0 - timedelta(days=7 * k)).isoformat()
            if cd in by_test_day[c["test"]] or day_table(cd) is None:
                continue
            comp, ncomp = cd, len(degraded(day_table(cd), hrs, c["lat"], c["lon"]))
            break
        r = {**c, "hours": hrs, "degraded_cell_hours": len(deg), "comparison_day": comp, "comparison_cell_hours": ncomp,
             "coverage_cells": coverage_cells(tab, c["lat"], c["lon"])}
        if comp is None:
            r["status"] = "no comparison day"
        elif len(deg) >= ACTIVE_MIN and len(deg) >= ACTIVE_RATIO * (ncomp + 1):
            r["status"] = "active"
            r["event_centroid"] = mean_point([centre_of(x[0]) for x in deg])
            per = defaultdict(lambda: [0, 0])
            for x in deg:
                per[x[0]][0] += 1; per[x[0]][1] += x[3]
            r["peak_cell"] = [round(v, 4) for v in centre_of(max(per, key=lambda k: (per[k][0], per[k][1], k)))]
        else:
            r["status"] = "not active"
        rows.append(r)
    active = [r for r in rows if r["status"] == "active"]
    best = {}
    for r in active:
        site = (round(r["lat"] / SITE_ROUND) * SITE_ROUND, round(r["lon"] / SITE_ROUND) * SITE_ROUND)
        if site not in best or (r["degraded_cell_hours"], best[site]["day"]) > (best[site]["degraded_cell_hours"], r["day"]):
            best[site] = r
    picks = sorted(best.values(), key=lambda r: r["key"])
    if len(picks) > MAX_CASES:
        idx = sorted(np.random.default_rng(SEED).choice(len(picks), MAX_CASES, replace=False))
        picks = [picks[i] for i in idx]
    for r in picks:                                    # concurrent active tests: the truth is the nearest stated centre
        r["concurrent"] = [[x["lat"], x["lon"], x["test"]] for x in active if x["day"] == r["day"]
                           and any(m0 < n1 and n0 < m1 for m0, m1 in x["windows"] for n0, n1 in r["windows"])]
    jdump(os.path.join(WORK, "screen.json"), {"rows": rows, "selected": picks, "listed": C["listed"],
                                              "sites_active": len(best)})
    with open(CASES_CSV, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["case", "day", "stated_lat", "stated_lon", "place", "kind", "source", "url", "precision",
                    "windows_utc", "degraded_cell_hours", "comparison_day", "comparison_cell_hours", "status", "selected"])
        sel = {r["key"] for r in picks}
        for r in rows:
            if r["status"] != "active" and r.get("degraded_cell_hours", 0) == 0:
                continue                                   # quiet announced days are counted, not listed
            w.writerow([r["key"], r["day"], r["lat"], r["lon"], r["place"], r["kind"], r["source"], r["url"], r["precision"],
                        " ".join(f"{m0 // 60:02d}{m0 % 60:02d}-{m1 // 60:02d}{m1 % 60:02d}" for m0, m1 in r["windows"]),
                        r.get("degraded_cell_hours", ""), r.get("comparison_day") or "", r.get("comparison_cell_hours", ""),
                        r["status"], "yes" if r["key"] in sel else ""])
        for r in C["listed"]:
            w.writerow([f"{r['test']}|{r['day']}", r["day"], r["lat"], r["lon"], r["place"], r["kind"], r["source"], r["url"],
                        r["precision"], "", "", "", "", r["note"], ""])
    st = defaultdict(int)
    for r in rows:
        st[r["status"]] += 1
    print(json.dumps({"candidate_days": len(rows), **st, "active_sites": len(best), "selected": len(picks),
                      "selected_days": len({r["day"] for r in picks})}))


# ---------- extract ----------

def geom(r):
    """Grid and onset region for a selected case, from its event centroid (never from the stated centre)."""
    la, lo = r["event_centroid"]
    f = 1 / math.cos(math.radians(la))
    grid = (la - GRID_HALF, la + GRID_HALF, lo - GRID_HALF * f, lo + GRID_HALF * f)
    region = (grid[0] - MARGIN, grid[1] + MARGIN, grid[2] - MARGIN * f, grid[3] + MARGIN * f)
    return grid, region, f


def _scan(args):
    """Batch of raw traces -> {case key: [onsets]} for the given cases [(key, region, windows, day0)]."""
    raws, cases = args
    out = defaultdict(list)
    for raw in raws:
        if raw[:2] == b"\x1f\x8b":
            raw = gzip.decompress(raw)
        d = orjson.loads(raw)
        if d.get("icao", "~").startswith("~"):
            continue
        base = float(d.get("timestamp") or 0)
        pts, nacp, nic = [], None, None
        for p in d.get("trace", []):
            det = p[8] if len(p) > 8 else None
            if det:
                nacp = det.get("nac_p", nacp); nic = det.get("nic", nic)
            if p[3] == "ground" or p[3] is None:
                continue
            pts.append([round(base + p[0], 1), p[1], p[2], p[3], "a" if (p[9] if len(p) > 9 else None) == "adsb_icao" else "o",
                        nacp, nic])
        for key, rg, ws, day0 in cases:
            mine = [q for q in pts if rg[0] <= q[1] <= rg[1] and rg[2] <= q[2] <= rg[3]]
            if len(mine) < 3:
                continue
            for e in HF.track_events(mine, MIN_ALT, 0, 30.0, nacp_only=True):
                m = (e[5] - day0) / 60
                if e[4] == "onset" and any(m0 <= m < m1 for m0, m1 in ws):
                    out[key].append([round(e[0], 4), round(e[1], 4), round(e[2], 2), round(e[3], 1), round(e[5], 1)])
    return out


def cmd_extract(a):
    import daily_job as DJ                         # noqa: E402  (the pipeline's raw download)
    import pnt_daily as P                          # noqa: E402
    import heavy_lock
    S = jload(os.path.join(WORK, "screen.json"))
    by_day = defaultdict(list)
    for r in S["selected"]:
        by_day[r["day"]].append(r)
    days = [a.day] if a.day else sorted(by_day)
    odir = os.path.join(WORK, "onsets")
    os.makedirs(odir, exist_ok=True)
    for day in days:
        todo = [r for r in by_day[day] if not os.path.exists(os.path.join(odir, safe(r["key"]) + ".json"))]
        if not todo:
            continue
        with heavy_lock.hold(f"source-area test {day}"):
            DJ.WORK = os.path.join(WORK, "raw")
            raw = DJ.download_raw(day)
            if raw is None:
                print(json.dumps({"day": day, "error": "no raw archive"})); continue
            day0 = datetime.fromisoformat(day + "T00:00:00+00:00").timestamp()
            cases = [(r["key"], geom(r)[1], r["windows"], day0) for r in todo]
            got = defaultdict(list)
            parts = P.day_parts(raw, day)
            chain = P.Chain(parts)

            def batches(size=400):
                import tarfile
                with tarfile.open(fileobj=chain, mode="r|") as tf:
                    cur = []
                    for m in tf:
                        if m.isfile() and "trace_full_" in m.name:
                            cur.append(tf.extractfile(m).read())
                            if len(cur) >= size:
                                yield cur, cases; cur = []
                    if cur:
                        yield cur, cases
            with Pool(a.workers) as pool:
                for res in pool.imap_unordered(_scan, batches(), chunksize=1):
                    for k, v in res.items():
                        got[k] += v
            P.check_input_read(chain, parts)
            for r in todo:
                jdump(os.path.join(odir, safe(r["key"]) + ".json"), {"key": r["key"], "day": day, "onsets": sorted(got[r["key"]], key=lambda e: e[4])})
            shutil.rmtree(raw, ignore_errors=True)
            print(json.dumps({"day": day, **{r["key"]: len(got[r["key"]]) for r in todo}}), flush=True)


def safe(key):
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", key)


# ---------- run ----------

def _run_case(r):
    p = os.path.join(WORK, "onsets", safe(r["key"]) + ".json")
    if not os.path.exists(p):
        return {"key": r["key"], "status": "no onsets file"}
    grid, region, f = geom(r)
    evs = [(e[0], e[1], e[2], e[3], "onset", e[4]) for e in jload(p)["onsets"]]
    in_grid = [e for e in evs if grid[0] <= e[0] <= grid[1] and grid[2] <= e[1] <= grid[3]]
    out = {"key": r["key"], "onsets": len(evs), "onsets_in_grid": len(in_grid)}
    if len(in_grid) < MIN_ONSETS:
        return {**out, "status": "not estimated (under 300 onsets in the grid)"}
    lat, lon, s, k = HF.fit(evs, grid, STEP, 60.0, score="lr", balance=True, lon_factor=f)
    top = HF.peaks(lat, lon, s, n=1)
    if not top:
        return {**out, "status": "not estimated (no peak)"}
    la, lo, _ = top[0]
    i, j = HF.cell_of(lat, lon, la, lo)
    rng, ds = np.random.default_rng(1), []
    for _ in range(BOOT):
        pick = [evs[q] for q in rng.integers(0, len(evs), len(evs))]
        b = HF.peaks(*HF.fit(pick, grid, STEP, 60.0, score="lr", balance=True, lon_factor=f)[:3], n=1)
        ds.append(km(la, lo, b[0][0], b[0][1]) if b else 1e9)
    ds.sort()
    return {**out, "status": "estimated", "estimate": [round(float(la), 3), round(float(lo), 3)], "reach": round(float(k[i, j]), 2),
            "radius_km": round(max(RADIUS_FLOOR, ds[int(0.9 * (len(ds) - 1))]), 1),
            "boot_median_km": round(ds[len(ds) // 2], 1), "onset_centroid": mean_point([(e[0], e[1]) for e in in_grid])}


def cmd_run(a):
    S = jload(os.path.join(WORK, "screen.json"))
    with Pool(a.workers) as pool:
        res = pool.map(_run_case, S["selected"], chunksize=1)
    jdump(os.path.join(WORK, "results.json"), {"results": res})
    for x in res:
        print(json.dumps(x))


# ---------- score ----------

def sign_p(wins, n):
    """One-sided exact binomial p of at least `wins` of n at 0.5 (ties already dropped)."""
    return sum(math.comb(n, k) for k in range(wins, n + 1)) / 2 ** n if n else 1.0


def cmd_score(a):
    S = jload(os.path.join(WORK, "screen.json"))
    R = {x["key"]: x for x in jload(os.path.join(WORK, "results.json"))["results"]}
    rows = []
    for r in S["selected"]:
        x = R.get(r["key"], {"status": "not run"})
        truths = r["concurrent"] or [[r["lat"], r["lon"], r["test"]]]

        def err(pt):
            return min(km(pt[0], pt[1], t[0], t[1]) for t in truths) if pt else None
        cov = r["coverage_cells"]
        row = {"case": r["key"], "kind": r["kind"], "coverage": "dense" if cov >= 40 else "medium" if cov >= 20 else "sparse",
               "coverage_cells": cov, "status": x["status"], "onsets_in_grid": x.get("onsets_in_grid"),
               "loc": err(x.get("estimate")), "radius": x.get("radius_km"), "centroid": err(r["event_centroid"]),
               "peak": err(r["peak_cell"]), "onset_centroid": err(x.get("onset_centroid")),
               "concurrent": len(truths)}
        rows.append(row)
    sc = [r for r in rows if r["status"] == "estimated"]
    med = lambda v: float(np.median(v)) if v else float("nan")
    base = {b: med([r[b] for r in sc]) for b in ("centroid", "peak")}
    bname = min(base, key=base.get) if sc else "centroid"
    wins = sum(r["loc"] < r[bname] for r in sc)
    ties = sum(r["loc"] == r[bname] for r in sc)
    inside = sum(r["loc"] <= r["radius"] for r in sc)
    sel = {x["key"]: x for x in S["selected"]}
    n_sites = len({(round(sel[r["case"]]["lat"] / SITE_ROUND), round(sel[r["case"]]["lon"] / SITE_ROUND)) for r in sc})
    checks = {
        "P1 at least 20 scored cases from at least 8 sites": len(sc) >= 20 and n_sites >= 8,
        "P2 median error at most 40 km": med([r["loc"] for r in sc]) <= 40,
        "P3 median at most 0.75 x the better baseline, sign test p <= 0.05":
            med([r["loc"] for r in sc]) <= 0.75 * base[bname] and sign_p(wins, len(sc) - ties) <= 0.05,
        "P4 stated centre inside the radius on 70% or more, median radius at most 75 km":
            bool(sc) and inside / len(sc) >= 0.70 and med([r["radius"] for r in sc]) <= 75,
    }
    summary = {"selected": len(rows), "scored": len(sc), "sites_scored": n_sites,
               "median_error_km": round(med([r["loc"] for r in sc]), 1),
               "mean_error_km": round(float(np.mean([r["loc"] for r in sc])), 1) if sc else None,
               "baseline_used": bname, "baseline_median_km": {k: round(v, 1) for k, v in base.items()},
               "onset_centroid_median_km": round(med([r["onset_centroid"] for r in sc]), 1),
               "closer_than_baseline": f"{wins} of {len(sc) - ties} (ties {ties})", "sign_p": round(sign_p(wins, len(sc) - ties), 4),
               "inside_radius": f"{inside} of {len(sc)}", "median_radius_km": round(med([r["radius"] for r in sc]), 1),
               "checks": checks, "pass": all(checks.values())}
    jdump(os.path.join(WORK, "score.json"), {"summary": summary, "rows": rows})
    print(json.dumps(summary, indent=1))
    print("\n| Case | Kind | Coverage | Onsets in grid | Localizer | Radius | Event centroid | Peak cell | Onset centroid |")
    print("|---|---|---|---|---|---|---|---|---|")
    f = lambda v: "" if v is None else f"{v:.0f} km"
    for r in rows:
        print(f"| {r['case']} | {r['kind']} | {r['coverage']} ({r['coverage_cells']}) | {r['onsets_in_grid'] or ''} | "
              f"{f(r['loc']) if r['status'] == 'estimated' else r['status']} | {f(r['radius'])} | {f(r['centroid'])} | "
              f"{f(r['peak'])} | {f(r['onset_centroid'])} |")
    for group in ("kind", "coverage"):
        print(f"\nBy {group}:")
        g = defaultdict(list)
        for r in sc:
            g[r[group]].append(r)
        for k, v in sorted(g.items()):
            print(f"  {k}: {len(v)} cases, median {med([r['loc'] for r in v]):.0f} km (event centroid "
                  f"{med([r['centroid'] for r in v]):.0f} km), inside radius {sum(r['loc'] <= r['radius'] for r in v)}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["cases", "screen", "extract", "run", "score"])
    ap.add_argument("--day")
    ap.add_argument("--workers", type=int, default=max(2, (os.cpu_count() or 4) - 2))
    a = ap.parse_args()
    {"cases": cmd_cases, "screen": cmd_screen, "extract": cmd_extract, "run": cmd_run, "score": cmd_score}[a.cmd](a)


if __name__ == "__main__":
    main()
