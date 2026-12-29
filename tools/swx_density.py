#!/usr/bin/env python3
"""swx_density.py: the modelled air density at 400 km, for the drag block of the space weather file (key
drag.density_model in contract nf-swx/1).

Called by tools/swx_drag.py at every run. Standard library only.

What it reads. WAM-IPE is NOAA SWPC's whole-atmosphere model, run at NCEP four times a day (00, 06, 12 and 18 UTC), each
run reaching 48 hours past its cycle time. Its `wam05` files carry `den400`, the neutral mass density at 400 km in
kg/m3, on a grid 2 degrees of latitude by 4 degrees of longitude. The files are netCDF classic (version 1 or 2), which
the small reader below parses; a netCDF-4 file would be refused.

What it gives. For one file an hour, from the cycle time to 48 hours after it, the global mean of den400 weighted by
the cosine of latitude (so each cell counts by its area), with the lowest and highest cell. The two pole rows carry the
fill value and are left out. This is A MODEL FORECAST, NOT A MEASUREMENT, and it says nothing about any one object.

What is kept. NOAA's server holds two days of runs. Each run's 49 hourly values are kept once in release
swx-data-YYYY-MM as <cycle>.wam-ipe-den400.json and never overwritten, so a forecast can later be read against what
followed. A run is read only when every hourly file is there; until then the newest kept run is shown.
"""
import glob
import json
import math
import os
import re
import struct
import subprocess
import time
from datetime import datetime, timedelta, timezone

UTC = timezone.utc
REPO = "metacog-osint/noise-floor"
BASE = "https://nomads.ncep.noaa.gov/pub/data/nccf/com/wfs/prod"
PAGE = "https://www.swpc.noaa.gov/products/wam-ipe"
HOURS = 48                 # hours past the cycle time that a run reaches
BACK = 5                   # cycles to look back through (30 hours; the server keeps two days)
BUDGET_S = 75              # seconds one run may spend reading a new cycle
STALE_H = 30               # the newest kept run is older than this: no current reading
KEPT = re.compile(r"^(\d{4}-\d{2}-\d{2}T\d{4}Z)\.wam-ipe-den400\.json$")
CREDIT = "NOAA Space Weather Prediction Center, WAM-IPE model output (run at NCEP; files from NOMADS)"
LABEL = ("WAM-IPE, NOAA SWPC's whole-atmosphere model: neutral mass density at 400 km, global mean. "
         "A model forecast, not a measurement")
METHOD = ("Mean of den400 over the model's grid (2 degrees of latitude by 4 of longitude), each cell weighted by the "
          "cosine of its latitude; the two pole rows carry the fill value and are left out. One file an hour from the "
          "cycle time to 48 hours after it. min and max are the lowest and highest cell.")
NOTE = ("A model's output. Whole-atmosphere models are known to answer some geomagnetic storms too weakly or too "
        "slowly, so the change from one day to the next is a safer reading than the value itself. It is a global "
        "mean: the density over one place, or along one orbit, differs from it.")
_NC = {1: ("b", 1), 2: ("c", 1), 3: ("h", 2), 4: ("i", 4), 5: ("f", 4), 6: ("d", 8)}


def iso(t):
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def ts(s):
    return datetime.fromisoformat(s.rstrip("Z")).replace(tzinfo=UTC)


def sig(x, n=4):
    return float(f"{x:.{n}g}")


# ---- a reader for netCDF classic files (CDF-1 and CDF-2): header, then whole fixed-size variables
def nc3_header(b):
    """-> {"atts": {...}, "vars": {name: {"shape", "atts", "type", "begin"}}}. Raises ValueError on anything else."""
    if b[:3] != b"CDF" or b[3:4] not in (b"\x01", b"\x02"):
        raise ValueError("not a netCDF classic file")
    wide, p = b[3] == 2, [4]

    def u32():
        v = struct.unpack_from(">I", b, p[0])[0]
        p[0] += 4
        return v

    def name():
        n = u32()
        s = b[p[0]:p[0] + n].decode("utf-8", "replace")
        p[0] += (n + 3) & ~3
        return s

    def atts():
        tag, n = u32(), u32()
        if tag not in (0, 12):
            raise ValueError("attribute list expected")
        out = {}
        for _ in range(n):
            k, t, m = name(), u32(), u32()
            if t not in _NC:
                raise ValueError("unknown netCDF type")
            c, size = _NC[t]
            raw = b[p[0]:p[0] + m * size]
            p[0] += (m * size + 3) & ~3
            out[k] = raw.decode("utf-8", "replace").rstrip("\0") if t == 2 else list(struct.unpack(f">{m}{c}", raw))
        return out
    try:
        u32()                                  # number of records: none of these variables use the record dimension
        tag, n = u32(), u32()
        if tag not in (0, 10) or n > 64:
            raise ValueError("dimension list expected")
        dims = [(name(), u32()) for _ in range(n)]
        out = {"atts": atts(), "vars": {}}
        tag, n = u32(), u32()
        if tag not in (0, 11) or n > 256:
            raise ValueError("variable list expected")
        for _ in range(n):
            k = name()
            ids = [u32() for _ in range(u32())]
            a, t = atts(), u32()
            u32()                              # vsize
            begin = struct.unpack_from(">Q", b, p[0])[0] if wide else u32()
            p[0] += 8 if wide else 0
            out["vars"][k] = {"shape": [dims[i][1] for i in ids], "atts": a, "type": t, "begin": begin}
        return out
    except (struct.error, IndexError) as e:
        raise ValueError(f"netCDF header cut short: {e}") from None


def nc3_values(b, v):
    n = 1
    for s in v["shape"]:
        if not s:
            raise ValueError("record variables are not read")
        n *= s
    c, size = _NC[v["type"]]
    if v["begin"] + n * size > len(b):
        raise ValueError("netCDF file cut short")
    return struct.unpack_from(f">{n}{c}", b, v["begin"])


def stamp(s):
    """'20261229_120000' -> datetime."""
    return datetime.strptime(s, "%Y%m%d_%H%M%S").replace(tzinfo=UTC)


def global_mean(b):
    """One wam05 file -> {"cycle", "time", "mean_kg_m3", "min_kg_m3", "max_kg_m3"}. Raises ValueError when the file
    is not what the docstring above describes."""
    h = nc3_header(b)
    v = h["vars"]
    if not all(k in v for k in ("lat", "lon", "den400")):
        raise ValueError("lat, lon or den400 missing")
    if v["den400"]["atts"].get("units") != "kg m-3":
        raise ValueError(f"den400 units are {v['den400']['atts'].get('units')!r}, not kg m-3")
    lat, lon, den = nc3_values(b, v["lat"]), nc3_values(b, v["lon"]), nc3_values(b, v["den400"])
    if v["den400"]["shape"] != [len(lat), len(lon)]:
        raise ValueError("den400 is not on the latitude by longitude grid")
    fill = (v["den400"]["atts"].get("_FillValue") or [None])[0]
    sw = s = 0.0
    lo, hi, used, nlon = math.inf, 0.0, 0, len(lon)
    for j, la in enumerate(lat):
        w = math.cos(math.radians(la))
        for x in den[j * nlon:(j + 1) * nlon]:
            if x == fill or not x > 0 or not math.isfinite(x):
                continue
            sw += w
            s += w * x
            used += 1
            lo, hi = min(lo, x), max(hi, x)
    if used < 0.9 * len(den) or sw <= 0:
        raise ValueError(f"only {used} of {len(den)} cells carry a value")
    mean = s / sw
    if not 1e-15 < mean < 1e-9:
        raise ValueError(f"global mean {mean:.3g} kg/m3 is outside any plausible range at 400 km")
    a = h["atts"]
    return {"cycle": iso(stamp(a["init_date"])), "time": iso(stamp(a["fcst_date"])),
            "mean_kg_m3": sig(mean), "min_kg_m3": sig(lo), "max_kg_m3": sig(hi)}


# ---- cycles: which to read, and the kept files
def file_url(cycle, valid):
    return f"{BASE}/wfs.{cycle:%Y%m%d}/{cycle:%H}/wfs.t{cycle:%H}z.wam05.{valid:%Y%m%d_%H%M%S}.nc"


def kept_name(cycle):
    return f"{cycle:%Y-%m-%dT%H%MZ}.wam-ipe-den400.json"


def kept_url(name):
    return f"https://github.com/{REPO}/releases/download/swx-data-{name[:7]}/{name}"


def read_kept(release_dir):
    """-> {cycle iso: kept record} from the release cache."""
    out = {}
    for p in sorted(glob.glob(os.path.join(release_dir or "", "*.wam-ipe-den400.json"))):
        if KEPT.match(os.path.basename(p)):
            try:
                rec = json.load(open(p, encoding="utf-8"))
                if rec.get("hours"):
                    out[rec["cycle"]] = rec
            except (ValueError, KeyError, OSError):
                continue
    return out


def read_cycle(cycle, now, getter, clock=time.monotonic):
    """All 49 hourly files of one cycle -> a record to keep. Raises when any file is missing or wrong."""
    t0, hours = clock(), []
    # the last hour first: it is written last, so a run still being posted costs one request
    for k in [HOURS] + list(range(HOURS)):
        if clock() - t0 > BUDGET_S:
            raise RuntimeError(f"cycle {iso(cycle)} not read within {BUDGET_S} s")
        valid = cycle + timedelta(hours=k)
        data, _ = getter(file_url(cycle, valid), None, 20)
        row = global_mean(data)
        if row.pop("cycle") != iso(cycle) or row["time"] != iso(valid):
            raise ValueError(f"{file_url(cycle, valid)} is for another time")
        hours.append(row)
    return {"source": "wam-ipe-density", "kind": "model forecast", "label": LABEL, "cycle": iso(cycle),
            "altitude_km": 400, "unit": "kg/m3", "method": METHOD, "hours": sorted(hours, key=lambda r: r["time"]),
            "files_from": f"{BASE}/wfs.{cycle:%Y%m%d}/{cycle:%H}/", "page": PAGE, "fetched": iso(now),
            "credit": CREDIT, "licence": "US Government work, public domain"}


def keep(release_dir, rec, upload=False, run=subprocess.run):
    """Keep one run's values, named for its cycle; never overwritten. -> its name, or None."""
    if not release_dir:
        return None
    name = kept_name(ts(rec["cycle"]))
    path = os.path.join(release_dir, name)
    if os.path.exists(path):
        return name
    os.makedirs(release_dir, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(rec, f, separators=(",", ":"))
    if upload:
        tag = f"swx-data-{name[:7]}"
        try:
            if run(["gh", "release", "view", tag, "-R", REPO], capture_output=True).returncode != 0:
                run(["gh", "release", "create", tag, "-R", REPO, "--title", f"Space weather day files {name[:7]}",
                     "--notes", "Space weather day files.", "--latest=false"], check=True, capture_output=True)
            run(["gh", "release", "upload", tag, path, "-R", REPO], check=True, capture_output=True)
        except Exception as e:  # noqa: BLE001
            print(f"::warning::swx_density: {name} not uploaded: {e}")
            os.remove(path)                    # so the next run reads and keeps it again
            return None
    return name


def collect(release_dir, now, upload=False, getter=None, run=subprocess.run):
    """Find the newest finished cycle, reading and keeping it when it is new. -> {"kept": {cycle: record}, "newest":
    cycle iso or None, "error": text or None}. Never raises."""
    kept, err = read_kept(release_dir), None
    first = now.replace(hour=now.hour - now.hour % 6, minute=0, second=0, microsecond=0)
    for i in range(BACK):
        cycle = first - timedelta(hours=6 * i)
        if iso(cycle) in kept:
            break
        try:
            rec = read_cycle(cycle, now, getter)
        except Exception as e:  # noqa: BLE001   a run not posted yet is the usual case for the newest cycle
            err = err or f"{iso(cycle)}: {str(e)[:160]}"
            continue
        if keep(release_dir, rec, upload, run) or not upload:
            kept[rec["cycle"]] = rec
        break
    newest = max(kept) if kept else None
    # once, on the first day: the run that was newest 24 hours ago, so the change over a day can be given
    day_ago = first - timedelta(hours=24)
    if newest and not any(c <= iso(day_ago) for c in kept):
        try:
            rec = read_cycle(day_ago, now, getter)
            if keep(release_dir, rec, upload, run) or not upload:
                kept[rec["cycle"]] = rec
        except Exception as e:  # noqa: BLE001
            print(f"::warning::swx_density: the run of {iso(day_ago)} was not read: {str(e)[:160]}")
    old = not newest or now - ts(newest) > timedelta(hours=STALE_H)
    return {"kept": kept, "newest": newest, "error": (err or "no run kept") if old else None}


# ---- the block
def _at(rec, t):
    for r in rec["hours"]:
        if r["time"] == t:
            return r
    return None


def block(col, now):
    """-> (the density_model block or None, stale). The reading is for the whole hour nearest now."""
    kept, newest = (col or {}).get("kept") or {}, (col or {}).get("newest")
    if not newest or now - ts(newest) > timedelta(hours=STALE_H):
        return None, True
    rec = kept[newest]
    hour = (now + timedelta(minutes=30)).replace(minute=0, second=0, microsecond=0)
    here = _at(rec, iso(hour))
    if not here:
        return None, True
    out = {"kind": "model forecast", "label": LABEL, "cycle": rec["cycle"], "altitude_km": 400, "unit": "kg/m3",
           "now": dict(here, lead_h=int((hour - ts(rec["cycle"])).total_seconds() // 3600)),
           "day_earlier": None, "change_24h_pct": None,
           "hours": rec["hours"], "method": METHOD, "note": NOTE,
           "file": kept_url(kept_name(ts(rec["cycle"]))), "kept_note": "Every run read is kept once, under its cycle "
           "time, in release swx-data-YYYY-MM (<cycle>.wam-ipe-den400.json).", "page": PAGE}
    # the same model's value for 24 hours earlier, from the run that was newest at that time
    before = iso(hour - timedelta(hours=24))
    for c in sorted(kept, reverse=True):
        r = _at(kept[c], before) if c <= before else None
        if r:
            out["day_earlier"] = dict(r, cycle=c)
            out["change_24h_pct"] = round((here["mean_kg_m3"] / r["mean_kg_m3"] - 1) * 100, 1)
            break
    return out, False


def day_runs(kept, day):
    """The runs whose cycle time falls on one UTC day, for that day's record: each with its value at the cycle time
    and 24 and 48 hours after it."""
    out = []
    for c in sorted(kept):
        if c[:10] != day:
            continue
        t0, h = ts(c), kept[c]["hours"]
        row = {"cycle": c, "file": kept_url(kept_name(t0))}
        for k, key in ((0, "at_cycle_kg_m3"), (24, "plus_24h_kg_m3"), (48, "plus_48h_kg_m3")):
            r = _at(kept[c], iso(t0 + timedelta(hours=k)))
            row[key] = r["mean_kg_m3"] if r else None
        row["hours"] = len(h)
        out.append(row)
    return out
