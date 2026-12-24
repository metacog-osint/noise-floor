#!/usr/bin/env python3
"""area_series.py: a day-by-day series for every country, sea and named region, from the daily release files.

  python tools/area_series.py site RELEASE_DIR SITE [CACHE_DIR] [--workers N]     # the deploy: SITE/data/areas/
  python tools/area_series.py get (--box S,W,N,E | --cells FILE | --area ID)... [--start DAY] [--end DAY]
                                  [--dir DIR] [--out FILE.csv]                   # the same columns for your own area
  python tools/area_series.py build                                              # tools/assets/area_cells.json.gz

`get` needs this checkout, h3 and numpy (pyarrow for the no-position columns). It downloads the day files it needs
from the pnt-data-YYYY-MM releases into DIR (about 2 MB a day, kept for the next run). A box whose west edge is greater
than its east edge crosses the 180th meridian: --box 50,160,72,-140. --box, --cells (a text file of H3 cells, res 4 or
coarser, one a line) and --area (an id from index.json) can be repeated; together they make one area.

Method, column meanings and limits: docs/area-series.md. Written at deploy, contract nf-areas/1:
  index.json         every area with its definition, the column meanings and the newest day
  <id>.json          one area, one value per day and column since 1 Oct 2025
  changes.json       each area's last 7 days against the 30 before
  cells.json         each area's H3 cells (compacted: res 4 and coarser)
  area-days.parquet  all areas and days, one row each

Areas
  country-<cc>  the H3 res-4 cells whose centre is in the country (doctrine kit outlines, reaching 5 km past the coast)
  sea-<slug>    the other cells, by the smallest Natural Earth marine area holding the centre (tools/sea_areas.py), so
                a sea leaves out the smaller named waters inside it
  unassigned    cells in neither (a handful, in gaps between the outlines)
  region-<id>   named boxes from the Trends page (export_site_data.DAILY_AREAS), registry/interference_areas.json and
                tools/milair_regions.json
Countries, seas and `unassigned` split the globe: every cell is in exactly one, so their counts add up to the day's
map file. Named regions overlap them. Inputs published only per H3 res-2 region go to an area that holds SHARE_CELLS
or more of the region's cells, or, for an area with no such region, to any it touches; neighbours can share a region, so
those columns don't add up across areas.

A place the feeders don't cover is never written as zero: see values(). Each finished day's counts are kept in CACHE_DIR
(tools/build_cache.py) under a key made of this code, the areas and the size and time of the day's release files, so a
deploy reads only days that are new or changed.
"""
import argparse
import concurrent.futures
import csv
import gzip
import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from statistics import median

import h3
import h3.api.basic_int as h3i
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from feeder_coverage import LOSS_SHARE, MIN_CELLS, NC_AIRCRAFT, NC_HEXES, classify  # noqa: E402

CONTRACT = "nf-areas/1"
LICENCE = "ODbL 1.0; derived from adsb.lol"
CREDIT = "Noisefloor, derived from adsb.lol data (ODbL 1.0). Outlines: Natural Earth (public domain)."
FIRST_DAY = "2025-10-01"
ASSET = os.path.join(HERE, "assets", "area_cells.json.gz")
REL_URL = "https://github.com/metacog-osint/noise-floor/releases/download/pnt-data-{m}/{name}"
REGION_CELLS = 49             # res-4 cells in a res-2 region (41 in the 12 pentagon regions)
SHARE_CELLS = 5               # an area takes a res-2 region when it holds this many of its cells
MIN_SAMPLE = 50               # aircraft-cells before a share is given (export_site_data.AREA_MIN_SAMPLE)
JAM_MIN_AIRCRAFT, JAM_SCORE, JAM_CELLS = 5, 10, 3    # board.py jam_regions
USUAL_DAYS, USUAL_MIN = 30, 7                        # board.py's usual level
NEW_DAYS, OLD_DAYS = 7, 30                           # changes.json windows ...
NEW_MIN, OLD_MIN = 5, 20                             # ... and the days with a share each needs to be compared
LOW_VOLUME = 0.6              # a day whose world aircraft count is under this share of its 30-day median is listed
MAP_FILE = re.compile(r"^(\d{4}-\d{2}-\d{2})\.map\.json$")
INPUTS = ("map.json", "anomalies.json", "spoof.json", "loss_daily.parquet")
MILAIR_SKIP = {"gulf", "levant", "black-sea", "baltic", "korea"}    # interference_areas.json has its own box for these

RAW = ["cells_3", "cells_5", "regions_covered", "regions_thin", "aircraft", "severe", "cells_jam", "regions_jam",
       "anom_severe", "anom_accuracy", "spoof_hours", "spoof_checked", "spoof_cells", "spoof_max",
       "loss_heard", "loss_mlat_only", "loss_mlat_any", "unknown"]
I = {k: i for i, k in enumerate(RAW)}

COLUMNS = {   # name: (unit, meaning)
    "coverage": ("class", f"covered: 3 or more aircraft in at least {MIN_CELLS} of every {REGION_CELLS} of the area's cells; "
                 "partly: fewer, but at least one of its regions reads covered; thin: fewer, and none does; not_covered: "
                 f"fewer than {NC_HEXES} of its cells have {NC_AIRCRAFT} or more aircraft (all of them for an area of under "
                 f"{NC_HEXES} cells), so a quiet reading there means not seen; no_data: no file for the day, or an empty one"),
    "cells_3": ("cells", "the area's H3 res-4 cells with 3 or more aircraft"),
    "cells_5": ("cells", "the area's cells with 5 or more aircraft"),
    "regions_covered": ("H3 res-2 regions", "the area's regions that read covered (tools/feeder_coverage.py)"),
    "regions_thin": ("H3 res-2 regions", "the area's regions that read thin"),
    "regions_not_covered": ("H3 res-2 regions", "the area's regions that read not covered"),
    "aircraft_cells": ("aircraft-cells", "aircraft graded, each counted once in every cell it crossed that day; cells with "
                       "under 3 aircraft are not in the source file, so an empty area is null, not zero"),
    "severe_aircraft_cells": ("aircraft-cells", "of those, with severe GPS error (worse than 93 m)"),
    "severe_share_pct": ("%", f"severe_aircraft_cells / aircraft_cells; null under {MIN_SAMPLE} aircraft-cells and where "
                         "not covered. Aircraft that stop sending a position drop out of both, so it reads low under "
                         "strong jamming: read no_position_share_pct beside it"),
    "unknown_aircraft_cells": ("aircraft-cells", "aircraft heard in the same cells that sent no accuracy reading within a minute "
                               "of any report there, so they are neither good nor bad and are not in aircraft_cells"),
    "unknown_share_pct": ("%", "unknown_aircraft_cells / (aircraft_cells + unknown_aircraft_cells): where it is high, "
                          f"severe_share_pct rests on fewer aircraft than were heard; null under {MIN_SAMPLE} aircraft-cells"),
    "severe_share_median30_pct": ("%", f"median of severe_share_pct on the {USUAL_DAYS} days before, from {USUAL_MIN} or "
                                  "more days with a share"),
    "median30_days": ("days", "days behind that median"),
    "cells_jamming_scale": ("cells", f"the area's cells with {JAM_MIN_AIRCRAFT} or more aircraft and 100 x (severe - 1) / "
                            f"aircraft of {JAM_SCORE} or more"),
    "regions_jamming_scale": ("H3 res-2 regions", f"regions with {JAM_CELLS} or more such cells, at least one of them in "
                              "this area"),
    "anomaly_severe_region_hours": ("region-hours", "region-hours whose severe-error share stood above the region's own "
                                    "earlier days; tested only where 50 or more aircraft-cells were heard in the hour, and "
                                    "null for the first days, which had no earlier days to test against"),
    "anomaly_accuracy_region_hours": ("region-hours", "the same for the 10 m accuracy measure, which also reads high when "
                                      "a satellite augmentation service (SBAS) has an outage"),
    "spoof_aircraft_hours": ("aircraft-hours", "aircraft-hours in active spoofing episodes, where the aircraft really were; "
                             "regions under 10 aircraft-hours are not in the source file"),
    "spoof_checked_aircraft_hours": ("aircraft-hours", "all aircraft-hours checked for spoofing in those regions"),
    "spoof_episode_cells": ("episode-cells", "active spoofing episodes summed over the area's cells: an episode counts in "
                            "every cell it crossed, so this is above the number of episodes"),
    "spoof_episodes_at_least": ("episodes", "the most active episodes in any one of the area's cells: a lower bound on the "
                                "number of episodes"),
    "loss_heard": ("aircraft-cells", "aircraft heard at 10,000 ft or higher by any means, once per cell; daily files start "
                   "in October 2026"),
    "loss_no_position": ("aircraft-cells", "of those, placed only by ground multilateration (MLAT): heard, but sending no "
                         "GNSS position; null where MLAT placed no aircraft that day, since it could not have shown any"),
    "no_position_share_pct": ("%", f"loss_no_position / loss_heard, a lower bound; null under {MIN_SAMPLE} aircraft-cells"),
}
SHARED = ["regions_covered", "regions_thin", "regions_not_covered", "regions_jamming_scale", "anomaly_severe_region_hours",
          "anomaly_accuracy_region_hours", "spoof_aircraft_hours", "spoof_checked_aircraft_hours"]
HOURLY = {"anomaly_severe_by_hour": "anomaly_severe_region_hours by UTC hour: {day: {hour: region-hours}}, flagged hours only; "
                                    "read a day not listed from its daily total (zero or null)",
          "anomaly_accuracy_by_hour": "anomaly_accuracy_region_hours in the same form"}
NULLS = ("Null means not measured, never zero. In a not_covered area a count of zero is written as null and a count above "
         "zero is kept, since it was seen. On a no_data day every column is null. A missing input file nulls only its own "
         "columns.")


# ---------------------------------------------------------------------------------------------- areas

def parent2(cells):
    """H3 res-2 parents of an array of res-4 cells (uint64)."""
    c = cells.astype(np.uint64)
    return (c & ~np.uint64(0xF << 52)) | np.uint64((2 << 52) | (7 << 36) | (7 << 33))


def all_cells():
    """Every H3 res-4 cell, sorted (uint64)."""
    return np.sort(np.fromiter((c for r in h3i.get_res0_cells() for c in h3i.cell_to_children(r, 4)), np.uint64))


def centres(cells):
    ll = np.array([h3i.cell_to_latlng(int(c)) for c in cells])
    return ll[:, 0], ll[:, 1]


def in_box(lat, lon, box):
    """Mask of points in (south, west, north, east); west > east crosses the 180th meridian."""
    s, w, n, e = box
    across = (lon >= w) & (lon <= e) if w <= e else (lon >= w) | (lon <= e)
    return (lat >= s) & (lat <= n) & across


def slug(name):
    import unicodedata
    n = unicodedata.normalize("NFKD", re.sub("[\u2010-\u2015]", "-", name)).encode("ascii", "ignore").decode().lower().replace("'", "")
    return re.sub(r"[^a-z0-9]+", "-", n).strip("-")


def named_boxes():
    """[{id, name, boxes: [[south, west, north, east]], defined_in}] from the boxes the repo already publishes."""
    import ast
    out = []
    with open(os.path.join(HERE, "export_site_data.py"), encoding="utf-8") as f:
        src = f.read()
    with open(os.path.join(HERE, "validate_phase1.py"), encoding="utf-8") as f:
        sub = ast.literal_eval(re.search(r"^SUBREGIONS = (\{.*?^\})", f.read(), re.M | re.S).group(1))
    extra = re.search(r'"(Strait of Hormuz / Gulf of Oman)": (\([^)]*\))', src)     # DAILY_AREAS' one addition
    boxes = {**sub, extra.group(1): ast.literal_eval(extra.group(2))}
    for name, (s, n, w, e) in boxes.items():
        out.append({"id": "region-" + slug(name), "name": name, "boxes": [[s, w, n, e]],
                    "defined_in": "tools/export_site_data.py DAILY_AREAS (Trends page)"})
    with open(os.path.join(ROOT, "registry", "interference_areas.json"), encoding="utf-8") as f:
        for a in json.load(f)["areas"]:
            out.append({"id": "region-wide-" + a["id"], "name": a["name"], "boxes": [a["box"]],
                        "defined_in": "registry/interference_areas.json (wide boxes)"})
    with open(os.path.join(HERE, "milair_regions.json"), encoding="utf-8") as f:
        for a in json.load(f)["regions"]:
            if a["id"] not in MILAIR_SKIP:
                name = a["name"][0].upper() + a["name"][1:]
                out.append({"id": "region-wide-" + a["id"], "name": name, "defined_in": "tools/milair_regions.json (wide boxes)",
                            "boxes": [[s, w, n, e] for w, s, e, n in a["boxes"]]})
    return out


class Areas:
    """A list of areas and the arrays that turn a day's per-cell values into per-area sums."""

    def __init__(self, meta, members, cells=None):
        """meta: [{id, kind, name, ...}]; members: for each, a sorted array of positions in the cell list."""
        self.cells = all_cells() if cells is None else cells
        self.meta = meta
        self.n = len(meta)
        self.pos = np.concatenate(members) if members else np.zeros(0, int)
        self.area = np.repeat(np.arange(self.n), [len(m) for m in members])
        self.size = np.bincount(self.area, minlength=self.n)
        self.regions, self.region_of = np.unique(parent2(self.cells), return_inverse=True)
        # (area, region) pairs the areas touch, and which of them the area takes
        key, self.pair_of, held = np.unique(self.area.astype(np.int64) * len(self.regions) + self.region_of[self.pos],
                                            return_inverse=True, return_counts=True)
        self.pair_area, self.pair_region = key // len(self.regions), key % len(self.regions)
        some = np.bincount(self.pair_area, weights=held >= SHARE_CELLS, minlength=self.n) > 0
        self.takes = (held >= SHARE_CELLS) | ~some[self.pair_area]
        self.n_regions = np.bincount(self.pair_area[self.takes], minlength=self.n)
        self.by_region = {}
        for a, r in zip(self.pair_area[self.takes].tolist(), self.pair_region[self.takes].tolist()):
            self.by_region.setdefault(r, []).append(a)

    def find(self, cells, table=None):
        """Positions of H3 cells (hex strings or ints) in the sorted table (default: the res-4 cells)."""
        table = self.cells if table is None else table
        c = np.array([int(x, 16) if isinstance(x, str) else x for x in cells], np.uint64)
        p = np.minimum(np.searchsorted(table, c), len(table) - 1)
        if len(c) and not (table[p] == c).all():
            raise ValueError(f"not in the cell list: {[hex(int(x)) for x in c[table[p] != c][:3]]}")
        return p

    def sum(self, dense):
        return np.bincount(self.area, weights=dense[self.pos], minlength=self.n)

    def sum2(self, dense):
        """The same for a value per res-2 region, over the regions each area takes."""
        t = self.takes
        return np.bincount(self.pair_area[t], weights=dense[self.pair_region[t]], minlength=self.n)

    def positions(self, k):
        return self.pos[self.area == k]

    def compacted(self, k):
        return sorted(h3.compact_cells([h3.int_to_str(int(c)) for c in self.cells[self.positions(k)]]))


def load_areas(asset=ASSET):
    """The published areas: countries, seas and unassigned from the asset, then the named boxes."""
    with gzip.open(asset, "rt", encoding="utf-8") as f:
        doc = json.load(f)
    cells = all_cells()
    meta, members = [], []
    for a in doc["areas"]:
        c = np.fromiter((int(x, 16) for x in h3.uncompact_cells(a["cells"], 4)), np.uint64)
        meta.append({k: v for k, v in a.items() if k != "cells"})
        members.append(np.sort(np.searchsorted(cells, c)))
    lat, lon = centres(cells)
    for r in named_boxes():
        mask = np.zeros(len(cells), bool)
        for b in r["boxes"]:
            mask |= in_box(lat, lon, b)
        meta.append({"id": r["id"], "kind": "region", "name": r["name"], "boxes": r["boxes"], "defined_in": r["defined_in"]})
        members.append(np.flatnonzero(mask))
    out = Areas(meta, members, cells)
    out.omitted = doc["omitted"]
    return out


def _inside(x, y, order, ys, ring):
    """Even-odd test of points against one ring; `order` sorts the points by y, ys = y[order]."""
    odd = np.zeros(len(x), bool)
    for (x0, y0), (x1, y1) in zip(ring, ring[1:] + ring[:1]):
        if y0 == y1:
            continue
        lo, hi = np.searchsorted(ys, (min(y0, y1), max(y0, y1)))     # min <= y < max, as (yi > y) != (yj > y)
        p = order[lo:hi]
        odd[p[x[p] < (x1 - x0) * (y[p] - y0) / (y1 - y0) + x0]] ^= True
    return odd


def _near_country(lat, lon, order, ys, want, km):
    """{cell position: country} for the wanted points within km of a country's outline, nearest first: what the kit's
    geo._nearest_country gives, for all points at once."""
    import feed_v2
    best = {}
    for c in feed_v2.geo._countries():
        for ring in c["rings"]:
            for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
                lo, hi = np.searchsorted(ys, (min(y1, y2) - km / 111.32, max(y1, y2) + km / 111.32))
                p = order[lo:hi]
                p = p[want[p]]
                if not len(p):
                    continue
                kx = 111.32 * np.maximum(np.cos(np.radians(lat[p])), 0.01)
                ax, ay, bx, by = (x1 - lon[p]) * kx, (y1 - lat[p]) * 111.32, (x2 - lon[p]) * kx, (y2 - lat[p]) * 111.32
                ex, ey = bx - ax, by - ay
                q = ex * ex + ey * ey
                t = np.clip(-(ax * ex + ay * ey) / np.where(q > 0, q, 1), 0, 1)
                d = np.hypot(ax + t * ex, ay + t * ey)
                for i in np.flatnonzero(d <= km):
                    if d[i] <= best.get(p[i], (km,))[0]:
                        best[p[i]] = (d[i], c["cc"])
    return {i: v[1] for i, v in best.items()}


def partition():
    """Assign every res-4 cell to a country, a sea or neither: (cells, country code or None, sea name or None)."""
    import feed_v2
    import sea_areas
    geo = feed_v2.geo
    cells = all_cells()
    lat, lon = centres(cells)
    order = np.argsort(lat, kind="stable")
    ys = lat[order]
    cc = np.full(len(cells), None, object)
    # the smallest country holding the point: the outlines have no holes, so South Africa's also holds Lesotho
    for c in sorted(geo._countries(), key=lambda c: (c["bbox"][2] - c["bbox"][0]) * (c["bbox"][3] - c["bbox"][1])):
        hit = np.zeros(len(cells), bool)
        for r in c["rings"]:
            hit |= _inside(lon, lat, order, ys, [tuple(p) for p in r])
        b = c["bbox"]
        hit &= (lon >= b[0]) & (lon <= b[2]) & (lat >= b[1]) & (lat <= b[3]) & (cc == None)  # noqa: E711
        cc[hit] = c["cc"]
    with open(os.path.join(ROOT, "site", "data", "cell_countries.json"), encoding="utf-8") as f:
        land = np.array([int(c, 16) for c in json.load(f)["cells"]], np.uint64)
    near = _near_country(lat, lon, order, ys, np.isin(parent2(cells), land) & (cc == None), 5)  # noqa: E711
    cc[list(near)] = list(near.values())
    rlat, rlon = np.round(lat, 2), np.round(lon, 2)
    rorder = np.argsort(rlat, kind="stable")
    rys = rlat[rorder]
    sea, size = np.full(len(cells), None, object), np.full(len(cells), np.inf)
    for s in sea_areas._seas():                                      # the smallest sea holding the point, as sea_at
        odd = np.zeros(len(cells), bool)
        for r in s["rings"]:
            odd ^= _inside(rlon, rlat, rorder, rys, [tuple(p) for p in r])
        b = s["bbox"]
        a = (b[2] - b[0]) * (b[3] - b[1])
        hit = odd & (rlon >= b[0]) & (rlon <= b[2]) & (rlat >= b[1]) & (rlat <= b[3]) & (a < size)
        sea[hit], size[hit] = s["name"], a
    vert = [(y, x, s["name"]) for s in sea_areas._seas() for r in s["rings"] for x, y in r]
    vert.sort(key=lambda v: v[0])
    vy, vx = np.array([v[0] for v in vert]), np.array([v[1] for v in vert])
    for i in np.flatnonzero((sea == None) & (cc == None)):  # noqa: E711   # else the nearest outline, as sea_at
        lo, hi = np.searchsorted(vy, (rlat[i] - sea_areas.NEAR_KM / 110, rlat[i] + sea_areas.NEAR_KM / 110))
        if lo == hi:
            continue
        a, b = np.radians(vy[lo:hi]), np.radians(rlat[i])
        q = np.sin((a - b) / 2) ** 2 + np.cos(a) * np.cos(b) * np.sin(np.radians(vx[lo:hi] - rlon[i]) / 2) ** 2
        k = int(np.argmin(q))
        if 12742 * np.arcsin(np.sqrt(q[k])) <= sea_areas.NEAR_KM:
            sea[i] = vert[lo + k][2]
    sea[cc != None] = None  # noqa: E711
    return cells, cc, sea


def build(path=ASSET):
    """Write the asset: every country and sea with its compacted cells."""
    import feed_v2
    geo = feed_v2.geo
    cells, cc, sea = partition()
    at = {int(c): i for i, c in enumerate(cells)}
    names, omitted = {c["cc"]: c["name"] for c in geo._countries()}, []
    have = set(cc[cc != None])  # noqa: E711
    for code in sorted(set(names) - have):       # too small to hold a cell centre: the sea cell its label point lies in
        pt = geo.point(code)
        i = at[h3i.latlng_to_cell(pt[0], pt[1], 4)] if pt else None
        if i is not None and cc[i] is None:
            cc[i], sea[i] = code, None
        else:
            omitted.append({"cc": code, "name": names[code]})
    out = []

    def add(mask, **meta):
        out.append({**meta, "cells": sorted(h3.compact_cells([h3.int_to_str(int(c)) for c in cells[mask]]))})

    for code in sorted(set(cc[cc != None])):  # noqa: E711
        add(cc == code, id=f"country-{code.lower()}", kind="country", name=names[code], cc=code)
    seas = {}
    for n in sorted(set(sea[sea != None])):  # noqa: E711
        seas.setdefault(slug(n), []).append(n)
    for s, ns in sorted(seas.items()):
        add(np.isin(sea.astype(str), ns), id=f"sea-{s}" if s else "sea-unnamed", kind="sea", name=ns[0] or "Unnamed waters")
    rest = (cc == None) & (sea == None)  # noqa: E711
    if rest.any():
        add(rest, id="unassigned", kind="other", name="In no country or named sea")
    doc = {"source": "tools/area_series.py build: H3 res-4 cell centres against the doctrine kit's country outlines and "
                     "site/data/seas.json (both Natural Earth, public domain)", "omitted": omitted, "areas": out}
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(gzip.compress(json.dumps(doc, separators=(",", ":"), ensure_ascii=False).encode("utf-8"), 9, mtime=0))
    return len(out), omitted


# ---------------------------------------------------------------------------------------------- one day

def _json(path):
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def day_counts(areas, folder, day):
    """One day's raw counts per area from its release files: {have, meta, rows: {area index: [RAW]}, hours: {measure:
    {area index: {hour: n}}}}. An area with nothing but zeros has no row. None without a map file, or with an empty one."""
    a, nc, nr = areas, len(areas.cells), len(areas.regions)
    m = _json(os.path.join(folder, f"{day}.map.json"))
    if m is None or not m["cells"]:                 # an empty file is a day the source has nothing for (5 May 2026)
        return None
    raw, have, meta = np.zeros((len(RAW), a.n)), ["map"], {}
    ih, ia, ib = (m["cols"].index(k) for k in ("h3", "aircraft", "bad_live"))
    p = a.find([c[ih] for c in m["cells"]])
    n, b = np.array([c[ia] for c in m["cells"]], float), np.array([c[ib] for c in m["cells"]], float)
    ac, bad = np.zeros(nc), np.zeros(nc)
    ac[p], bad[p] = n, b
    c3, c5 = ac >= 3, ac >= NC_AIRCRAFT
    jam = (ac >= JAM_MIN_AIRCRAFT) & (100 * np.maximum(bad - 1, 0) >= JAM_SCORE * ac)
    raw[I["cells_3"]], raw[I["cells_5"]] = a.sum(c3), a.sum(c5)
    raw[I["aircraft"]], raw[I["severe"]], raw[I["cells_jam"]] = a.sum(ac), a.sum(bad), a.sum(jam)
    r3, r5, rj = (np.bincount(a.region_of, weights=x, minlength=nr) for x in (c3, c5, jam))
    cls = np.array([classify(x, y) for x, y in zip(r3, r5)])
    raw[I["regions_covered"]], raw[I["regions_thin"]] = a.sum2(cls == "covered"), a.sum2(cls == "thin")
    own = np.bincount(a.pair_of, weights=jam[a.pos], minlength=len(a.pair_area)) > 0
    raw[I["regions_jam"]] = np.bincount(a.pair_area, weights=own & (rj[a.pair_region] >= JAM_CELLS), minlength=a.n)
    meta["world_aircraft_cells"] = int(n.sum())
    if "unknown" in m["cols"]:
        iu, unk = m["cols"].index("unknown"), np.zeros(nc)
        unk[p] = [c[iu] for c in m["cells"]]
        raw[I["unknown"]] = a.sum(unk)
        have.append("unknown")

    an = _json(os.path.join(folder, f"{day}.anomalies.json"))
    hours = {}
    if an is not None and not an.get("error") and "anomalies" in an:
        have.append("anomalies")
        found = an["anomalies"]
        pos = a.find([x["region"] for x in found], a.regions).tolist()
        for x, r in zip(found, pos):
            k = {"gross": "anom_severe", "capable_10m": "anom_accuracy"}[x["measure"]]
            for area in a.by_region.get(r, ()):
                raw[I[k], area] += 1
                h = hours.setdefault(k, {}).setdefault(str(area), {})
                h[str(x["hour"])] = h.get(str(x["hour"]), 0) + 1

    sp = _json(os.path.join(folder, f"{day}.spoof.json"))
    if sp is not None:
        have.append("spoof")
        meta["spoof_version"] = sp.get("version")
        ep = np.zeros(nc)
        ep[a.find([c for c, _ in sp["cells"]])] = [k for _, k in sp["cells"]]
        raw[I["spoof_cells"]] = a.sum(ep)
        np.maximum.at(raw[I["spoof_max"]], a.area, ep[a.pos])
        if "share2" in sp:
            have.append("share2")
            tot, act = np.zeros(nr), np.zeros(nr)
            q = a.find([x[0] for x in sp["share2"]], a.regions)
            tot[q], act[q] = [x[1] for x in sp["share2"]], [x[2] for x in sp["share2"]]
            raw[I["spoof_checked"]], raw[I["spoof_hours"]] = a.sum2(tot), a.sum2(act)

    lp = os.path.join(folder, f"{day}.loss_daily.parquet")
    if os.path.exists(lp):
        import pyarrow.parquet as pq
        have.append("loss")
        t = pq.read_table(lp, columns=["h3", "heard", "mlat_only", "mlat_any"]).to_pydict()
        q = a.find(t["h3"])
        for k, col in (("loss_heard", "heard"), ("loss_mlat_only", "mlat_only"), ("loss_mlat_any", "mlat_any")):
            v = np.zeros(nc)
            v[q] = t[col]
            raw[I[k]] = a.sum(v)
    some = np.flatnonzero(raw.any(axis=0)).tolist()
    rows = raw[:, some].astype(int).T.tolist()
    return {"have": have, "meta": meta, "rows": {str(k): r for k, r in zip(some, rows)}, "hours": hours}


# ---------------------------------------------------------------------------------------------- the series

def coverage_class(cells3, cells5, regions_covered, size):
    if cells5 < min(NC_HEXES, size):
        return "not_covered"
    if cells3 * REGION_CELLS >= MIN_CELLS * size:
        return "covered"
    return "partly" if regions_covered else "thin"


def pct(a, b):
    return round(100 * a / b, 2)


def values(counts, k, size, n_regions):
    """One area-day as {column: value} (without the median columns), nulls as NULLS says; and its hours."""
    out = dict.fromkeys(COLUMNS)
    if counts is None:
        out["coverage"] = "no_data"
        return out, {}
    have, r = set(counts["have"]), counts["rows"].get(str(k)) or [0] * len(RAW)
    g = lambda c: r[I[c]]  # noqa: E731
    cls = coverage_class(g("cells_3"), g("cells_5"), g("regions_covered"), size)
    seen = cls != "not_covered"
    nz = lambda v: v if v or seen else None  # noqa: E731
    out.update(coverage=cls, cells_3=g("cells_3"), cells_5=g("cells_5"), regions_covered=g("regions_covered"),
               regions_thin=g("regions_thin"), regions_not_covered=n_regions - g("regions_covered") - g("regions_thin"),
               aircraft_cells=g("aircraft") or None, severe_aircraft_cells=nz(g("severe")),
               cells_jamming_scale=nz(g("cells_jam")), regions_jamming_scale=nz(g("regions_jam")))
    if seen and g("aircraft") >= MIN_SAMPLE:
        out["severe_share_pct"] = pct(g("severe"), g("aircraft"))
    if "unknown" in have:
        out["unknown_aircraft_cells"] = nz(g("unknown"))
        if g("aircraft") + g("unknown") >= MIN_SAMPLE:
            out["unknown_share_pct"] = pct(g("unknown"), g("aircraft") + g("unknown"))
    hrs = {}
    if "anomalies" in have:
        out.update(anomaly_severe_region_hours=nz(g("anom_severe")), anomaly_accuracy_region_hours=nz(g("anom_accuracy")))
        for c, src in (("anomaly_severe_by_hour", "anom_severe"), ("anomaly_accuracy_by_hour", "anom_accuracy")):
            h = counts["hours"].get(src, {}).get(str(k))
            if h:
                hrs[c] = dict(sorted(h.items(), key=lambda x: int(x[0])))
    if "spoof" in have:
        out.update(spoof_episode_cells=nz(g("spoof_cells")), spoof_episodes_at_least=nz(g("spoof_max")))
    if "share2" in have and g("spoof_checked"):
        out.update(spoof_aircraft_hours=nz(g("spoof_hours")), spoof_checked_aircraft_hours=g("spoof_checked"))
    if "loss" in have:
        out["loss_heard"] = g("loss_heard") or None
        if g("loss_mlat_any"):
            out["loss_no_position"] = g("loss_mlat_only")
            if g("loss_heard") >= MIN_SAMPLE:
                out["no_position_share_pct"] = pct(g("loss_mlat_only"), g("loss_heard"))
    return out, hrs


def series(areas, k, days, counts):
    """One area's columns over `days` (consecutive): {column: [value per day]}, {hourly column: {day: {hour: n}}}."""
    cols, hours = {c: [] for c in COLUMNS}, {c: {} for c in HOURLY}
    size, nreg, empty = int(areas.size[k]), int(areas.n_regions[k]), {}
    for d in days:
        n = counts.get(d)
        if n is None or str(k) not in n["rows"]:         # nothing heard: the same row for every such day
            f = n and tuple(n["have"])
            if f not in empty:
                empty[f] = values(n, k, size, nreg)
            v, h = empty[f]
        else:
            v, h = values(n, k, size, nreg)
        for c in COLUMNS:
            cols[c].append(v[c])
        for c, x in h.items():
            hours[c][d] = x
    s = cols["severe_share_pct"]
    for i, d in enumerate(days):
        if counts.get(d) is None:
            continue
        prior = [x for x in s[max(0, i - USUAL_DAYS):i] if x is not None]
        cols["median30_days"][i] = len(prior)
        if len(prior) >= USUAL_MIN:
            cols["severe_share_median30_pct"][i] = round(median(prior), 2)
    return cols, hours


def calendar(first, last):
    a, b = date.fromisoformat(first), date.fromisoformat(last)
    return [(a + timedelta(days=i)).isoformat() for i in range((b - a).days + 1)]


# ---------------------------------------------------------------------------------------------- last 7 days against 30

def _pool(cols, num, den, share, idx):
    """Pooled share over the days in idx that have one, and how many do."""
    use = [i for i in idx if cols[share][i] is not None]
    n, d = sum(cols[num][i] for i in use), sum(cols[den][i] for i in use)
    return (pct(n, d) if d else None), len(use)


def _mean(cols, c, idx):
    v = [cols[c][i] for i in idx if cols[c][i] is not None]
    return (round(sum(v) / len(v), 2) if v else None), len(v)


CHANGE = [   # (measure, unit, how, columns)
    ("severe_share_pct", "%", "pool", ("severe_aircraft_cells", "aircraft_cells", "severe_share_pct")),
    ("no_position_share_pct", "%", "pool", ("loss_no_position", "loss_heard", "no_position_share_pct")),
    ("aircraft_cells", "per day", "mean", ("aircraft_cells",)),
    ("cells_3", "per day", "mean", ("cells_3",)),
    ("cells_jamming_scale", "per day", "mean", ("cells_jamming_scale",)),
    ("regions_jamming_scale", "per day", "mean", ("regions_jamming_scale",)),
    ("anomaly_severe_region_hours", "per day", "mean", ("anomaly_severe_region_hours",)),
    ("spoof_aircraft_hours", "per day", "mean", ("spoof_aircraft_hours",)),
]


def change(cols, n):
    """The last NEW_DAYS of n days against the OLD_DAYS before: {measure: {last7, prior30, change, days7, days30}}, and
    whether the severe share can be compared (NEW_MIN and OLD_MIN days with a share)."""
    new, old = range(max(0, n - NEW_DAYS), n), range(max(0, n - NEW_DAYS - OLD_DAYS), max(0, n - NEW_DAYS))
    out = {}
    for name, _, how, c in CHANGE:
        f = (lambda ix: _pool(cols, *c, ix)) if how == "pool" else (lambda ix: _mean(cols, c[0], ix))
        (a, na), (b, nb) = f(new), f(old)
        if na or nb:
            out[name] = {"last7": a, "prior30": b, "change": None if a is None or b is None else round(a - b, 2),
                         "days7": na, "days30": nb}
    s = out.get("severe_share_pct") or {"days7": 0, "days30": 0}
    cov = {w: {k: sum(1 for i in ix if cols["coverage"][i] == k) for k in ("covered", "partly", "thin", "not_covered", "no_data")
               if any(cols["coverage"][i] == k for i in ix)} for w, ix in (("last7", new), ("prior30", old))}
    return {"comparable": s["days7"] >= NEW_MIN and s["days30"] >= OLD_MIN, "coverage_days": cov, "measures": out}


def _span(a, b):
    f = lambda d, y: f"{d.day} {d:%b}" + (f" {d.year}" if y else "")  # noqa: E731
    x, y = date.fromisoformat(a), date.fromisoformat(b)
    return f"{f(x, x.year != y.year)} to {f(y, True)}"


def change_text(ch, days):
    """One or two plain sentences of measurements, or why there are none."""
    new, old = days[-NEW_DAYS:], days[-NEW_DAYS - OLD_DAYS:-NEW_DAYS]
    m = ch["measures"]
    s = m.get("severe_share_pct")
    if not ch["comparable"]:
        return (f"Not enough coverage to compare: {s['days7'] if s else 0} of the last {len(new)} days and {s['days30'] if s else 0} "
                f"of the {len(old)} before had enough aircraft for a share.")
    t = (f"Severe GPS error: {s['last7']:g}% of aircraft-cells over {_span(new[0], new[-1])}, against {s['prior30']:g}% over the "
         f"{OLD_DAYS} days before ({s['change']:+g} points).")
    q = m.get("no_position_share_pct") or {}
    if (q.get("last7") or 0) >= LOSS_SHARE:              # these drop out of the severe share (docs/validation/position-loss.md)
        t += (f" At least {q['last7']:g}% of aircraft-cells heard at 10,000 ft or higher sent no GNSS position"
              + (f", against {q['prior30']:g}%" if q["days30"] >= OLD_MIN else "") + ", so the severe share reads low.")
    a = m["aircraft_cells"]
    if a["last7"] and a["prior30"]:
        t += f" Aircraft heard: {100 * a['last7'] / a['prior30']:.0f}% of the earlier daily average."
    return t


# ---------------------------------------------------------------------------------------------- the deploy

def _write(path, obj):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False))    # dumps: the fast encoder


_W = {}


def _work(args):
    folder, day = args
    if "areas" not in _W:
        _W["areas"] = load_areas()
    c = day_counts(_W["areas"], folder, day)
    return day, json.dumps(c, separators=(",", ":")).encode()


def all_counts(areas, folder, cache_dir=None, workers=1):
    """{day: counts} for every day with a map file, from the cache where the day's files have not changed."""
    import build_cache
    store = build_cache.Store(cache_dir, "area-days")
    man = _json(os.path.join(folder, "manifest.json")) or {}
    here = [ASSET] + [os.path.join(HERE, f) for f in ("area_series.py", "feeder_coverage.py", "export_site_data.py",
                                                      "validate_phase1.py", "milair_regions.json")]
    base = build_cache.code_hash(*here, os.path.join(ROOT, "registry", "interference_areas.json"))
    days = sorted(m.group(1) for m in map(MAP_FILE.match, os.listdir(folder)) if m and m.group(1) >= FIRST_DAY)
    keys, out, todo = {}, {}, []
    for d in days:
        stamp = []
        for k in INPUTS:
            p = os.path.join(folder, f"{d}.{k}")
            st = os.stat(p) if os.path.exists(p) else None       # no manifest (a local run): the file's own size and time
            stamp.append(None if st is None else man.get(f"{d}.{k}") or [st.st_size, st.st_mtime_ns])
        keys[d] = build_cache.key(base, d, stamp)
        kept = store.get(keys[d], ".json")
        if kept is None:
            todo.append(d)
        else:
            out[d] = json.loads(kept)
    if workers > 1 and len(todo) > 8:
        with concurrent.futures.ProcessPoolExecutor(workers) as ex:
            got = list(ex.map(_work, [(folder, d) for d in todo], chunksize=4))
    else:
        _W["areas"] = areas
        got = [_work((folder, d)) for d in todo]
    for d, b in got:
        store.put(keys[d], b, ".json")
        out[d] = json.loads(b)
    store.prune()
    print(f"areas: {len(days)} days, {len(todo)} read, {len(days) - len(todo)} kept")
    return {d: c for d, c in out.items() if c is not None}


def low_volume(days, counts):
    """Days whose world aircraft count is under LOW_VOLUME of the median of the 30 days before: a short source day."""
    out, w = [], {d: c["meta"]["world_aircraft_cells"] for d, c in counts.items()}
    for i, d in enumerate(days):
        prior = [w[x] for x in days[max(0, i - USUAL_DAYS):i] if x in w]
        if d in w and len(prior) >= USUAL_MIN and w[d] < LOW_VOLUME * median(prior):
            out.append({"day": d, "aircraft_cells_pct_of_median30": round(100 * w[d] / median(prior))})
    return out


def versions(days, counts):
    """[{version, first_day, last_day}] of the spoofing detector over the series."""
    out = []
    for d in days:
        v = (counts.get(d) or {"meta": {}})["meta"].get("spoof_version")
        if v and (not out or out[-1]["version"] != v):
            out.append({"version": v, "first_day": d, "last_day": d})
        elif v:
            out[-1]["last_day"] = d
    return out


def parquet(path, areas, days, data):
    import pyarrow as pa
    import pyarrow.parquet as pq
    n, index = len(days), {d: i for i, d in enumerate(days)}
    kinds = {"coverage": pa.string(), "severe_share_pct": pa.float32(), "severe_share_median30_pct": pa.float32(),
             "no_position_share_pct": pa.float32()}
    t = {"area": pa.array([m["id"] for m in areas.meta for _ in range(n)]).dictionary_encode(),
         "kind": pa.array([m["kind"] for m in areas.meta for _ in range(n)]).dictionary_encode(),
         "day": pa.array([date.fromisoformat(d) for d in days] * areas.n, pa.date32())}
    for c in COLUMNS:
        t[c] = pa.array([v for cols, _ in data for v in cols[c]], kinds.get(c, pa.int32()))
    for c, tot in (("anomaly_severe_by_hour", "anomaly_severe_region_hours"), ("anomaly_accuracy_by_hour", "anomaly_accuracy_region_hours")):
        known = np.array([v is not None for cols, _ in data for v in cols[tot]])     # null: no list; else 24 values
        at = np.cumsum(known) - 1
        flat = np.zeros((int(known.sum()), 24), np.int16)
        for k, (_, hrs) in enumerate(data):
            for d, h in hrs[c].items():
                for x, v in h.items():
                    flat[at[k * n + index[d]], int(x)] = v
        offsets = pa.array(np.append(np.concatenate(([0], np.cumsum(known)[:-1])) * 24, known.sum() * 24).astype(np.int32),
                           mask=np.append(~known, False))
        t[c] = pa.ListArray.from_arrays(offsets, pa.array(flat.ravel()))
    tab = pa.table(t).replace_schema_metadata({"contract": CONTRACT, "licence": LICENCE, "nulls": NULLS})
    pq.write_table(tab, path, compression="zstd", row_group_size=64 * 1024)
    return tab.num_rows


def run_site(folder, site, cache_dir=None, workers=1, areas=None):
    areas = areas or load_areas()
    counts = all_counts(areas, folder, cache_dir, workers)
    if not counts:
        print("areas: no day files")
        return None
    days = calendar(FIRST_DAY, max(counts))
    out = os.path.join(site, "data", "areas")
    os.makedirs(out, exist_ok=True)
    head = {"contract": CONTRACT, "licence": LICENCE, "credit": CREDIT}
    built = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    data, listed, changes, cells = [], [], {}, {}
    for k, m in enumerate(areas.meta):
        cols, hrs = series(areas, k, days, counts)
        data.append((cols, hrs))
        size = {"cells": int(areas.size[k]), "regions": int(areas.n_regions[k])}
        _write(os.path.join(out, m["id"] + ".json"), {**head, **m, **size, "first_day": days[0], "last_day": days[-1],
                                                      "meanings": "index.json", "day": days, **cols, **hrs})
        cov = cols["coverage"]
        ch = change(cols, len(days))
        listed.append({**m, **size, "file": m["id"] + ".json", "newest": {c: cols[c][-1] for c in (
                           "coverage", "aircraft_cells", "severe_share_pct", "severe_share_median30_pct")},
                       "days": {c: cov.count(c) for c in ("covered", "partly", "thin", "not_covered", "no_data") if c in cov}})
        if ch["measures"]:
            changes[m["id"]] = {"name": m["name"], "kind": m["kind"], "text": change_text(ch, days), **ch}
        cells[m["id"]] = areas.compacted(k)
    rows = parquet(os.path.join(out, "area-days.parquet"), areas, days, data)
    _write(os.path.join(out, "cells.json"), {**head, "note": "H3 cells of each area, compacted: a cell coarser than res 4 stands "
                                             "for all its res-4 children", "areas": cells})
    new, old = days[-NEW_DAYS:], days[-NEW_DAYS - OLD_DAYS:-NEW_DAYS]
    _write(os.path.join(out, "changes.json"), {
        **head, "built": built, "last7": [new[0], new[-1]], "prior30": [old[0], old[-1]] if old else None,
        "note": "Measurements, not judgements. Shares are pooled over the days that have one; the other measures are daily "
                "averages over the days that have a value (days7, days30). comparable: at least "
                f"{NEW_MIN} of the last {NEW_DAYS} days and {OLD_MIN} of the {OLD_DAYS} before have a severe share. Read "
                "aircraft_cells and cells_3 first: when coverage changed, a change in the counts may be only that. An area "
                "not listed had nothing measured in either window: not covered.",
        "units": {n: u for n, u, _, _ in CHANGE}, "areas": changes})
    idx = {**head, "built": built, "first_day": days[0], "last_day": days[-1],
           "missing_days": [d for d in days if d not in counts], "short_days": low_volume(days, counts),
           "short_days_note": f"the source heard under {LOW_VOLUME:.0%} of the usual aircraft worldwide on these days, so "
                              "counts are low everywhere",
           "spoof_versions": versions(days, counts),
           "definitions": {
               "country": "H3 res-4 cells whose centre is in the country (outlines reach 5 km past the coast): airspace over land",
               "sea": "the other cells, by the smallest Natural Earth marine area holding the centre; a sea leaves out smaller "
                      "named waters inside it",
               "other": "cells in no country and no named sea",
               "region": "named boxes [south, west, north, east], cells whose centre is inside; they overlap countries, seas "
                         "and each other",
               "adds_up": "every cell is in exactly one country, sea or `unassigned`, so per-cell columns add up to the "
                          "world. These columns come from H3 res-2 regions, which neighbours can share, and don't add up: "
                          + ", ".join(SHARED) + ". An area takes a region when it holds "
                          f"{SHARE_CELLS} or more of its {REGION_CELLS} cells, or, with no such region, any it touches."},
           "nulls": NULLS, "columns": {c: {"unit": u, "meaning": t} for c, (u, t) in COLUMNS.items()}, "hourly": HOURLY,
           "parquet": {"file": "area-days.parquet", "rows": rows,
                       "note": "one row per area and day; the hourly columns are lists of 24 values"},
           "changes": "changes.json", "cells": "cells.json", "omitted_countries": areas.omitted, "areas": listed}
    _write(os.path.join(out, "index.json"), idx)
    print(f"areas: {areas.n} areas, {days[0]} to {days[-1]}, {rows} rows")
    return idx


# ---------------------------------------------------------------------------------------------- your own area

def fetch_days(days, folder):
    """Download the day files that aren't in `folder` yet; a file the release doesn't have (404) is skipped."""
    os.makedirs(folder, exist_ok=True)

    def one(name):
        p = os.path.join(folder, name)
        if os.path.exists(p):
            return None
        req = urllib.request.Request(REL_URL.format(m=name[:7], name=name), headers={"User-Agent": "noise-floor"})
        try:
            with urllib.request.urlopen(req, timeout=120) as r, open(p + ".part", "wb") as f:
                f.write(r.read())
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return name
            raise
        os.replace(p + ".part", p)
        return None
    with concurrent.futures.ThreadPoolExecutor(8) as ex:
        return [n for n in ex.map(one, [f"{d}.{k}" for d in days for k in INPUTS]) if n]


def own_area(boxes=(), cells=(), ids=(), name="own area"):
    """An Areas object with one area: the union of boxes, H3 cells (res 4 or coarser) and published area ids."""
    table = all_cells()
    mask = np.zeros(len(table), bool)
    if boxes:
        lat, lon = centres(table)
        for b in boxes:
            mask |= in_box(lat, lon, b)
    if ids:
        pub = load_areas()
        known = {m["id"]: k for k, m in enumerate(pub.meta)}
        for i in ids:
            if i not in known:
                raise SystemExit(f"no area {i!r}; the ids are in site/data/areas/index.json")
            mask[pub.positions(known[i])] = True
    if cells:
        c4 = np.fromiter((int(x, 16) for x in {y for c in cells for y in ([c] if h3.get_resolution(c) == 4
                          else h3.cell_to_children(c, 4))}), np.uint64)
        mask[np.searchsorted(table, c4)] = True
    if not mask.any():
        raise SystemExit("the area holds no H3 res-4 cell centre")
    return Areas([{"id": "own", "kind": "own", "name": name}], [np.flatnonzero(mask)], table)


def get(areas, start, end, folder, fetch=True):
    """(days, columns, hours) for a one-area Areas object from `start` to `end`, medians included."""
    first = max(FIRST_DAY, (date.fromisoformat(start) - timedelta(days=USUAL_DAYS)).isoformat())
    days = calendar(first, end)
    if fetch:
        fetch_days(days, folder)
    counts = {d: c for d in days if (c := day_counts(areas, folder, d)) is not None}
    cols, hrs = series(areas, 0, days, counts)
    skip = days.index(max(start, first))
    return days[skip:], {c: v[skip:] for c, v in cols.items()}, {c: {d: x for d, x in v.items() if d >= start} for c, v in hrs.items()}


def write_csv(f, days, cols, hrs):
    w = csv.writer(f, lineterminator="\n")
    w.writerow(["day", *COLUMNS, *HOURLY])
    for i, d in enumerate(days):
        w.writerow([d, *("" if cols[c][i] is None else cols[c][i] for c in COLUMNS),
                    *(" ".join(f"{h}:{n}" for h, n in hrs[c].get(d, {}).items()) for c in HOURLY)])


def parse_box(s):
    v = [float(x) for x in s.split(",")]
    if len(v) != 4 or not (-90 <= v[0] < v[2] <= 90) or not all(-180 <= x <= 180 for x in (v[1], v[3])):
        raise argparse.ArgumentTypeError("south,west,north,east in degrees; west > east crosses the 180th meridian")
    return tuple(v)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    argv = [a if not re.match(r"^-\d", a) else " " + a for a in argv]      # a box may start with a minus sign
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("site")
    s.add_argument("release_dir")
    s.add_argument("site")
    s.add_argument("cache_dir", nargs="?")
    s.add_argument("--workers", type=int, default=1)
    g = sub.add_parser("get")
    g.add_argument("--box", type=parse_box, action="append", default=[])
    g.add_argument("--cells", action="append", default=[])
    g.add_argument("--area", action="append", default=[])
    g.add_argument("--start", default=(datetime.now(timezone.utc).date() - timedelta(days=30)).isoformat())
    g.add_argument("--end", default=(datetime.now(timezone.utc).date() - timedelta(days=1)).isoformat())
    g.add_argument("--dir", default=os.path.join(ROOT, "data", "area_series"))
    g.add_argument("--no-fetch", action="store_true", help="read only the files already in --dir")
    g.add_argument("--out")
    sub.add_parser("build")
    a = ap.parse_args(argv)
    if a.cmd == "build":
        print(build())
        return 0
    if a.cmd == "site":
        return 0 if run_site(a.release_dir, a.site, a.cache_dir, a.workers) else 1
    if not (a.box or a.cells or a.area):
        ap.error("give --box, --cells or --area")
    listed = []
    for p in a.cells:
        with open(p, encoding="utf-8") as f:
            listed += [x for x in re.split(r"[\s,]+", f.read()) if x]
    own = own_area(a.box, listed, a.area)
    days, cols, hrs = get(own, a.start, a.end, a.dir, not a.no_fetch)
    print(f"{int(own.size[0])} cells, {int(own.n_regions[0])} regions, {days[0]} to {days[-1]}", file=sys.stderr)
    if a.out:
        with open(a.out, "w", encoding="utf-8", newline="") as f:
            write_csv(f, days, cols, hrs)
    else:
        write_csv(sys.stdout, days, cols, hrs)
    return 0


if __name__ == "__main__":
    sys.exit(main())
