#!/usr/bin/env python3
"""sea_baseline.py: the Sea detector's false-alarm rate in quiet US waters, from one day of NOAA/BOEM MarineCadastre AIS.

    python tools/sea_baseline.py                    # default day (DEFAULT_DAY), download if not cached, write results
    python tools/sea_baseline.py --day 2026-06-30 --no-land

The Sea page (tools/sea_ais.py) flags ships whose AIS positions show a spoofed GNSS receiver. In US coastal waters no
GNSS interference is expected on an ordinary day, so whatever the detector flags there is, as far as anyone can tell, a
false alarm: a faulty transponder, a data error, or a real but unannounced event. This tool runs one published US day
through the same detector, cut into the same 10-minute windows the hourly capture uses, and counts:

  ship-windows   a ship (MMSI 200000000-799999999 with at least one valid position) heard in one 10-minute window;
                 a ship heard all day counts up to 144 times
  hits           ship-windows the detector reads as "GNSS interference likely" (sea_ais.instances)
  rate           hits per 1,000 ship-windows, with a 95% Wilson interval

Data: MarineCadastre daily broadcast points (CSV, zstd), CC0 1.0. The raw file goes to data/cache/marinecadastre/
(git-ignored; never committed). Results go to docs/validation/sea-baseline.json, which tools/sea_site.py adds to the
Sea page's data; the method and findings are written up in docs/validation/sea-baseline.md. Hit records keep no vessel
identities: window, where the ship was and was shown (0.1 degree), distance, top reported speed and class of ship.
"""
import argparse
import json
import math
import os
import sys
import time
import urllib.request
from datetime import datetime, timezone

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, "data", "cache", "marinecadastre")
OUT = os.path.join(ROOT, "docs", "validation", "sea-baseline.json")
URL = "https://noaaocm.blob.core.windows.net/ais/csv2/csv{year}/ais-{day}.csv.zst"
INDEX = "https://noaaocm.blob.core.windows.net/ais/csv2/csv{year}/index.html"
DEFAULT_DAY = "2026-06-30"           # newest day in the 2026 daily points when this was run (index read 3 Dec 2026)
WINDOW_S = 600                       # the hourly capture's window: about 10 minutes (tools/sea_job.py)
VERSION = "sea-baseline/1"
SOURCE = {"id": "noaa-marinecadastre", "name": "NOAA/BOEM MarineCadastre AIS, daily broadcast points",
          "licence": "CC0 1.0",
          "licence_quote": "All content is licensed under the CC0 1.0 Universal public domain dedication.",
          "licence_url": "https://github.com/NOAA-OCM/ocm-marinecadastre-ais-vessel-traffic/blob/main/LICENSE.md",
          "metadata_url": "https://www.fisheries.noaa.gov/inport/item/80362",
          "credit": "AIS data: U.S. Coast Guard Nationwide AIS, via NOAA Office for Coastal Management and BOEM "
                    "MarineCadastre (CC0 1.0)"}
# MarineCadastre column names (2025 on: lower case) -> the detector's
COLS = {"mmsi": "mmsi", "base_date_time": "time", "latitude": "lat", "longitude": "lon", "sog": "sog", "cog": "cog",
        "heading": "heading", "vessel_type": "type", "status": "navStat"}


# ----------------------------------------------------------------------------------------------- maths
def window_index(t, day0, size=WINDOW_S):
    """Window number of each epoch second t on the UTC day starting at day0: 0 for [day0, day0+size), and so on.
    Times outside the day get -1."""
    t = np.asarray(t, dtype=np.int64)
    w = (t - day0) // size
    n = 86400 // size
    return np.where((t >= day0) & (w < n), w, -1)


def ship_windows(mmsi, win):
    """Number of distinct (ship, window) pairs among positions with a window number >= 0."""
    mmsi, win = np.asarray(mmsi, dtype=np.int64), np.asarray(win, dtype=np.int64)
    keep = win >= 0
    if not keep.any():
        return 0
    return int(len(np.unique(mmsi[keep] * 1000 + win[keep])))


def rate_per_1000(hits, n):
    """Hits per 1,000 ship-windows (None when nothing was counted)."""
    return None if not n else 1000.0 * hits / n


def wilson_per_1000(hits, n, z=1.96):
    """95% Wilson score interval of hits/n, per 1,000. [None, None] when n is 0."""
    if not n:
        return [None, None]
    p = hits / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [1000.0 * max(0.0, c - h), 1000.0 * min(1.0, c + h)]


# ----------------------------------------------------------------------------------------------- data
def download(day, folder=CACHE):
    """Path of the day's .csv.zst in the cache, downloading it first if needed (written to .part, then renamed)."""
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"ais-{day}.csv.zst")
    if os.path.exists(path):
        return path
    url = URL.format(year=day[:4], day=day)
    req = urllib.request.Request(url, headers={"User-Agent": "noisefloor-sea-baseline"})
    with urllib.request.urlopen(req, timeout=120) as r, open(path + ".part", "wb") as f:
        while True:
            b = r.read(1 << 20)
            if not b:
                break
            f.write(b)
    os.replace(path + ".part", path)
    return path


def read_day(path):
    """The day's positions as numpy arrays keyed as the detector wants, plus {mmsi: {'type': t}}."""
    import pyarrow as pa
    import pyarrow.compute as pc
    from pyarrow import csv as pacsv

    stream = pa.input_stream(path, compression="zstd" if path.endswith(".zst") else None)
    head = pacsv.open_csv(stream, read_options=pacsv.ReadOptions(block_size=1 << 20))
    names = [n for n in head.schema.names]
    stream.close()
    lower = {n.lower(): n for n in names}
    use = {lower[k]: v for k, v in COLS.items() if k in lower}
    missing = {"mmsi", "time", "lat", "lon"} - set(use.values())
    if missing:
        raise SystemExit(f"sea_baseline: columns not found: {sorted(missing)} in {names}")
    types = {c: (pa.string() if v == "time" else pa.float64()) for c, v in use.items()}
    t = pacsv.read_csv(pa.input_stream(path, compression="zstd" if path.endswith(".zst") else None),
                       read_options=pacsv.ReadOptions(block_size=1 << 24),
                       convert_options=pacsv.ConvertOptions(include_columns=list(use), column_types=types))
    d = {}
    for c, v in use.items():
        col = t.column(c)
        if v == "time":
            # "2026-06-30 00:00:02" (UTC); an ISO "T" separator is read the same way
            s = pc.replace_substring(pc.utf8_slice_codeunits(col, 0, 19), "T", " ")
            ts = pc.strptime(s, format="%Y-%m-%d %H:%M:%S", unit="s", error_is_null=True)
            d[v] = ts.cast(pa.int64()).to_numpy(zero_copy_only=False).astype(float)
        else:
            d[v] = col.to_numpy(zero_copy_only=False).astype(float)
    del t
    return to_positions(d)


def to_positions(d):
    """Columns (mmsi, time, lat, lon and any of sog, cog, heading, type, navStat; NaN where missing) -> the detector's
    position arrays and ship types. Rows without mmsi, time or position are dropped."""
    import ais_detect as A
    ok = ~(np.isnan(d["mmsi"]) | np.isnan(d["lat"]) | np.isnan(d["lon"]))
    tt = np.asarray(d["time"], dtype=float)
    ok &= ~np.isnan(tt)
    n = int(ok.sum())

    def col(k, fill):
        v = np.asarray(d[k], dtype=float)[ok] if k in d else np.full(n, np.nan)
        return np.where(np.isnan(v), fill, v)
    sog = col("sog", A.SOG_NA + 0.05)
    cog = col("cog", 360.0)
    hdg = col("heading", 511.0)
    L = {"mmsi": np.asarray(d["mmsi"])[ok].astype(np.int64), "time": tt[ok].astype(np.int64),
         "lat": np.asarray(d["lat"], float)[ok], "lon": np.asarray(d["lon"], float)[ok],
         "sog": np.where(sog < 0, A.SOG_NA + 0.05, sog), "cog": np.where((cog < 0) | (cog >= 360), 360.0, cog),
         "heading": np.where((hdg < 0) | (hdg > 359), 511, hdg).astype(np.int16),
         "navStat": col("navStat", 15).astype(np.int8), "posAcc": np.zeros(n, bool), "raim": np.zeros(n, bool)}
    L["rx_ms"] = L["time"] * 1000
    meta = {}
    if "type" in d:
        ty = np.asarray(d["type"], float)[ok]
        good = ~np.isnan(ty) & (ty > 0)
        if good.any():
            m, i = np.unique(L["mmsi"][good], return_index=True)
            meta = {int(a): {"type": int(b)} for a, b in zip(m, ty[good][i])}
    return L, meta


# ----------------------------------------------------------------------------------------------- run
def run(L, meta, day, land=None, size=WINDOW_S, progress=False):
    """Cut the day into windows of `size` seconds and run sea_ais on each. Returns the result record."""
    import ais_detect as A
    import sea_ais as S
    day0 = int(datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp())
    L, _ = S.tidy(L)                                   # ship stations only, valid positions, no exact duplicates
    win = window_index(L["time"], day0, size)
    order = np.argsort(win, kind="stable")
    L = {k: v[order] for k, v in L.items()}
    win = win[order]
    bounds = np.searchsorted(win, np.arange(-1, 86400 // size + 1))
    n_sw, hits, per_window, positions, hit_ships = 0, [], [], 0, set()
    t_start = time.time()
    for w in range(86400 // size):
        s, e = bounds[w + 1], bounds[w + 2]
        if e <= s:
            per_window.append([0, 0])
            continue
        Lw = {k: v[s:e] for k, v in L.items()}
        o = np.lexsort((Lw["time"], Lw["mmsi"]))
        Lw = {k: v[o] for k, v in Lw.items()}
        ships = int(len(np.unique(Lw["mmsi"])))
        found = S.instances(Lw, meta, land)
        n_sw += ships
        positions += e - s
        per_window.append([ships, len(found)])
        for m, x in found.items():
            hit_ships.add(m)                           # counted only; identities never leave this function
            hits.append({"window_start": A.iso(day0 + w * size), "were": x["were"],
                         "shown": [round(x["shown"][0], 1), round(x["shown"][1], 1)], "km": x["km"],
                         "max_sog": x["max_sog"], "flagged": x["flagged"], "reports": x["reports"],
                         "class": A.vessel_class((meta.get(m) or {}).get("type"))[0]})
        if progress and w % 12 == 11:
            print(f"  {A.iso(day0 + (w + 1) * size)[11:16]} UTC: {n_sw:,} ship-windows, {len(hits)} hits "
                  f"({time.time() - t_start:.0f} s)", file=sys.stderr)
    assert n_sw == ship_windows(L["mmsi"], win), "per-window ship counts disagree with the ship-window count"
    r = rate_per_1000(len(hits), n_sw)
    lo, hi = wilson_per_1000(len(hits), n_sw)
    ships_day = int(len(np.unique(L["mmsi"][win >= 0])))
    return {"day": day, "window_minutes": size / 60, "windows": 86400 // size,
            "windows_with_data": sum(1 for a, _ in per_window if a), "positions": int(positions), "ships": ships_day,
            "ship_windows": n_sw, "hits": len(hits), "ships_with_hits": len(hit_ships),
            "by_class": summarise(hits),
            "rate_per_1000": None if r is None else round(r, 3),
            "ci95_per_1000": [None if lo is None else round(lo, 3), None if hi is None else round(hi, 3)],
            "land_test": land is not None, "hits_list": hits, "per_window": per_window}


def summarise(hits):
    """{class: {hits, median km apart, median top reported speed}} for the hit list, largest first."""
    out = {}
    for h in hits:
        out.setdefault(h["class"], []).append(h)
    res = {}
    for c, hs in sorted(out.items(), key=lambda kv: -len(kv[1])):
        km = [h["km"] for h in hs if h["km"] is not None]
        sog = [h["max_sog"] for h in hs if h["max_sog"] is not None]
        res[c] = {"hits": len(hs), "no_trusted_position": sum(1 for h in hs if h["were"] is None),
                  "median_km": round(float(np.median(km)), 1) if km else None,
                  "median_top_sog_kn": round(float(np.median(sog)), 1) if sog else None}
    return res


def write(out, path):
    """The result file: top-level keys one per line, one hit per line (small diffs, readable)."""
    hits = out.get("hits_list") or []
    body = json.dumps({k: v for k, v in out.items() if k != "hits_list"}, indent=1)
    rows = ",\n".join("  " + json.dumps(h, separators=(",", ":")) for h in hits)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(body[:-2] + ',\n "hits_list": [\n' + rows + "\n ]\n}\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--day", default=DEFAULT_DAY, help="UTC day of MarineCadastre daily points (YYYY-MM-DD)")
    ap.add_argument("--no-land", action="store_true", help="skip the 20 km inland test (no Natural Earth download)")
    ap.add_argument("--out", default=OUT)
    a = ap.parse_args()
    import sea_ais as S
    path = download(a.day)
    print(f"sea_baseline: reading {os.path.basename(path)} ({os.path.getsize(path) / 1e6:.0f} MB)", file=sys.stderr)
    L, meta = read_day(path)
    print(f"sea_baseline: {len(L['mmsi']):,} positions, {len(meta):,} ships with a type", file=sys.stderr)
    rec = run(L, meta, a.day, land=None if a.no_land else S.Inland(), progress=True)
    out = {"version": VERSION, "generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "rules_version": S.RULES_VERSION, "source": SOURCE | {"file": URL.format(year=a.day[:4], day=a.day),
                                                                 "file_bytes": os.path.getsize(path)},
           "note": "docs/validation/sea-baseline.md",
           **{k: v for k, v in rec.items() if k != "per_window"}}
    write(out, a.out)
    print(f"sea_baseline: {rec['ship_windows']:,} ship-windows, {rec['hits']} hits, "
          f"{rec['rate_per_1000']} per 1,000 (95% {rec['ci95_per_1000']}) -> {a.out}")


if __name__ == "__main__":
    main()
