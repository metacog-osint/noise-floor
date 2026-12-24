#!/usr/bin/env python3
"""blind_spots.py: where GPSJam had GPS interference at jamming scale and Noisefloor's aircraft data could not score it,
ranked by how often, with the other Noisefloor measurements that cover each place.

A blind region-day is an H3 res-2 region and UTC day where GPSJam's daily map is at jamming scale (3 or more res-4 cells
with 5+ aircraft scoring 10 or more, tools/agreement.py) and Noisefloor does not cover the region (fewer than 10 of its
res-4 cells have 3+ aircraft: agreement.py's coverage rule). These are agreement.py's `coverage_misses`, read from the
same inputs: Noisefloor's <day>.map.json and GPSJam's <day>-h3_4.csv. Each blind region-day also carries the class
tools/feeder_coverage.py gives it (`not_covered` or `thin`), worked out from the same map file.

Other measurements, per region (centre = the H3 res-2 cell centre):
  radiosonde   a launching radiosonde site (site/data/sonde-sites.json, the /balloons ranking) within SONDE_KM
  pico         the region's centre inside an area of the 90-day pico-balloon read (docs/validation/pico.md)
  igs          an IGS station Noisefloor reads every day (tools/ground_roti.py STATIONS: ROTI, and the L1-drop pilot
               on the same files) within IGS_KM
  nisar        the region's centre inside a public NISAR watch area (the newest <day>.nisar.json)
  s6, cygnss, cosmic2
               the layer raised the region (its own frozen threshold; CYGNSS's res-3 cells by their res-2 parent) on
               one or more of the region's blind days; days the layer has no file for are not counted. These satellites
               cover most of the globe at region scale, so they are named only where they raised the region.
A region with none of these is marked "no Noisefloor sensor"; one with only the satellite layers is
`region_scale_only` (they read areas about 2,000 km across, so they can't place the interference in the region).

GPSJam is a validation comparison only (registry row gpsjam): the files written here carry counts of region-days,
never GPSJam's cell values.

  python tools/blind_spots.py run NF_DIR GJ_DIR LAYER_DIR OUT_DIR [SITE]   # local: map files, GPSJam CSVs, layer files
  python tools/blind_spots.py site RELEASE_DIR SITE_DIR CACHE_DIR         # deploy, after agreement.py site: GPSJam days
                                                                          # from agreement.py's cache, nothing fetched
Writes OUT_DIR (deploy: SITE_DIR/data/blind-spots/) index.json and blind-spots.csv. Needs h3.
"""
import csv
import datetime as dt
import glob
import gzip
import io
import json
import math
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import agreement as A  # noqa: E402
import feeder_coverage as FC  # noqa: E402

CONTRACT = "nf-blind-spots/1"
METHOD = "tools/blind_spots.py; docs/validation/agreement.md (jamming scale, coverage); docs/validation/coverage-flag.md"
SONDE_KM = 300.0              # sonde_site_rank.py's aircraft-cover radius
IGS_KM = 200.0                # about one res-2 region's reach from its centre
RECENT_DAYS = 90
TOP_N = 25                    # rows the page shows; the CSV and JSON hold every region
SATS = {"s6": ("Sentinel-6A", 2), "cygnss": ("CYGNSS", 3), "cosmic2": ("COSMIC-2", 2)}
SONDE_FILE = os.path.join(ROOT, "site", "data", "sonde-sites.json")
# The pico-balloon read (docs/validation/pico.md, 17 Sep - 16 Dec 2026): area -> (balloon-days at float, repeated and
# single false-position episodes). Area boxes from tools/pico_check.py; the open North Atlantic control is left out.
PICO_READ = "17 Sep – 16 Dec 2026"
PICO = {"libya": (74, 0, 0), "levant-iraq": (70, 3, 4), "east-med": (67, 1, 3), "iran": (64, 2, 4),
        "black-sea": (36, 6, 19), "sahel": (34, 0, 0), "caucasus": (26, 4, 2), "gulf": (24, 1, 3),
        "baltic": (22, 5, 7), "sudan": (14, 1, 0), "myanmar": (10, 2, 5), "korea": (9, 0, 2), "horn": (4, 0, 0)}
PICO_NAMES = {"sudan": "Sudan", "iran": "Iran"}
CREDIT = (A.CREDIT + " Radiosonde sites: NOAA NCEI IGRA2 station list and SondeHub (sondehub.org), CC BY-SA 2.0. "
          "Pico balloons: SondeHub Amateur, CC BY-SA 2.0. Stations: IGS (BKG GNSS Data Center). Sentinel-6A: Copernicus "
          "(PO.DAAC). CYGNSS: NASA open data. COSMIC-2: UCAR CDAAC, CC BY 4.0. NISAR: NASA-ISRO, CC0.")
LICENCE = "CC BY-SA 2.0 (it carries radiosonde-site and pico-balloon fields derived from SondeHub)"
DAY_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})\.(s6|cygnss|cosmic2|nisar)\.json$")
CSV_COLS = ["rank", "h3_2", "name", "lat", "lon", "blind_days", "not_covered_days", "thin_days", "recent_days",
            "first_day", "last_day", "sensors", "no_noisefloor_sensor", "region_scale_only"]


def km(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 12742.0 * math.asin(min(1.0, math.sqrt(a)))


# ---------------------------------------------------------------------------------------------- one day

def day_blind(nf, gj, parent=None):
    """[[region, class]] for one day: GPSJam at jamming scale, Noisefloor below agreement.py's coverage rule.
    nf: agreement.read_map(); gj: agreement.read_gpsjam()."""
    if parent is None:
        import h3
        parent = lambda c: h3.cell_to_parent(c, 2)  # noqa: E731
    gj_high, nf_cnt = {}, {}
    for c, (a, b) in gj.items():
        if a >= A.SCORE_MIN_AIRCRAFT and A.score(a, b) >= A.HIGH:
            r = parent(c)
            gj_high[r] = gj_high.get(r, 0) + 1
    for c, (a, _b, _y) in nf.items():          # read_map keeps cells with 3+ aircraft
        t = nf_cnt.setdefault(parent(c), [0, 0])
        t[0] += 1
        t[1] += a >= FC.NC_AIRCRAFT
    out = []
    for r, n in sorted(gj_high.items()):
        if n < A.REGION_HIGH_CELLS:
            continue
        c3, c5 = nf_cnt.get(r, (0, 0))
        if c3 >= A.COVER_MIN_CELLS:
            continue
        out.append([r, FC.classify(c3, c5)])
    return out


# ---------------------------------------------------------------------------------------------- other sensors

def sonde_sites(path=SONDE_FILE):
    """[(name, country, lat, lon, rank)] of the launching radiosonde sites."""
    try:
        with open(path, encoding="utf-8") as f:
            fs = json.load(f)["features"]
    except (OSError, ValueError, KeyError):
        return []
    out = []
    for x in fs:
        p = x["properties"]
        if p.get("launching"):
            lon, lat = x["geometry"]["coordinates"][:2]
            out.append((p.get("name"), p.get("country"), lat, lon, p.get("rank")))
    return out


def pico_areas():
    """{area id: (name, box s,w,n,e)} for the areas of the pico read."""
    try:
        with open(os.path.join(ROOT, "registry", "interference_areas.json"), encoding="utf-8") as f:
            reg = {a["id"]: (a["name"], a["box"]) for a in json.load(f)["areas"]}
    except (OSError, ValueError, KeyError):
        reg = {}
    try:
        import pico_check
        extra = pico_check.EXTRA
    except Exception:  # noqa: BLE001 - the boxes are copied below as a fallback
        extra = {"sudan": [8.0, 22.0, 23.0, 38.5], "iran": [25.0, 50.0, 40.0, 63.0]}
    for k, box in extra.items():
        if k in PICO:
            reg[k] = (PICO_NAMES.get(k, k), box)
    return {k: v for k, v in reg.items() if k in PICO}


def igs_stations():
    """[(id, name, lat, lon)] of the IGS stations Noisefloor reads daily."""
    try:
        import ground_roti
        return [(k, v[0], v[1], v[2]) for k, v in ground_roti.STATIONS.items()]
    except Exception:  # noqa: BLE001 - numpy missing: no stations named, said in the file
        return []


def nisar_areas(layer_dir):
    """[(name, w, s, e, n)] from the newest <day>.nisar.json's public areas."""
    files = sorted(glob.glob(os.path.join(layer_dir, "*.nisar.json")))
    for p in reversed(files):
        try:
            with open(p, encoding="utf-8") as f:
                areas = json.load(f).get("areas") or []
        except (OSError, ValueError):
            continue
        if areas:
            return [(a["name"], *a["bbox"]) for a in areas if a.get("bbox")]
    return []


def layer_raised(layer_dir, kinds=SATS):
    """{kind: (days with a file, {(day, res-2 region)} raised)} from <day>.<kind>.json files."""
    import h3
    out = {k: (set(), set()) for k in kinds}
    for p in glob.glob(os.path.join(layer_dir, "*.json")):
        m = DAY_RE.match(os.path.basename(p))
        if not m or m.group(2) not in kinds:
            continue
        day, kind = m.groups()
        try:
            with open(p, encoding="utf-8") as f:
                cells = json.load(f).get("cells") or []
        except (OSError, ValueError):
            continue
        days, raised = out[kind]
        days.add(day)
        res = kinds[kind][1]
        for c in cells:
            h = c[0]
            raised.add((day, h if res == 2 else h3.cell_to_parent(h, 2)))
    return out


def in_box_sw(lat, lon, box):
    s, w, n, e = box
    return s <= lat <= n and w <= lon <= e


def sensors_for(region, lat, lon, days, ctx):
    """The other Noisefloor measurements covering one region: [{kind, text, ...}]."""
    out = []
    near = sorted(((km(lat, lon, s[2], s[3]), s) for s in ctx["sonde"]), key=lambda x: x[0])
    near = [x for x in near if x[0] <= SONDE_KM]
    if near:
        d, (name, cc, _, _, rank) = near[0]
        more = f", and {len(near) - 1} more site{'s' if len(near) > 2 else ''}" if len(near) > 1 else ""
        ranked = f", number {rank} in the ranking of launch sites" if rank else ""
        out.append({"kind": "radiosonde", "sites": len(near), "nearest": name, "km": round(d), "rank": rank,
                    "text": f"weather balloon (radiosonde) launch site {name}, {round(d)} km away{ranked}{more}"})
    for k, (name, box) in ctx["pico"].items():
        if in_box_sw(lat, lon, box):
            bd, rep, sgl = PICO[k]
            out.append({"kind": "pico", "area": name, "balloon_days": bd, "episodes": rep + sgl,
                        "text": f"inside the {name} area of the amateur pico-balloon read ({PICO_READ}: {bd} "
                                f"balloon-days, {rep + sgl} false-position episodes)"})
    st = sorted(((km(lat, lon, s[2], s[3]), s) for s in ctx["igs"]), key=lambda x: x[0])
    st = [x for x in st if x[0] <= IGS_KM]
    if st:
        d, (sid, name, _, _) = st[0]
        out.append({"kind": "igs", "station": sid[:4], "name": name, "km": round(d),
                    "text": f"IGS ground station {sid[:4]} ({name}), {round(d)} km away"})
    for name, w, s, e, n in ctx["nisar"]:
        if s <= lat <= n and w <= lon <= e:
            out.append({"kind": "nisar", "area": name, "text": f"inside NISAR's {name} watch area"})
    for kind, (have, raised) in ctx["layers"].items():
        with_file = [d for d in days if d in have]
        hit = sum((d, region) in raised for d in with_file)
        if hit:
            out.append({"kind": kind, "raised_days": hit, "days_with_file": len(with_file),
                        "text": f"{SATS[kind][0]} flagged the area on {hit} of the {len(with_file)} blind days it "
                                "has data for"})
    return out


# ---------------------------------------------------------------------------------------------- the list

def build(blind, out_dir, layer_dir, namer=None, days_read=None, today=None):
    """blind: {day: [[region, class]]}. Write index.json and blind-spots.csv; return the index."""
    import h3
    reg = {}
    for d, rows in blind.items():
        for r, cls in rows:
            reg.setdefault(r, []).append((d, cls))
    last = max(blind) if blind else None
    cut = (dt.date.fromisoformat(last) - dt.timedelta(days=RECENT_DAYS - 1)).isoformat() if last else None
    ctx = {"sonde": sonde_sites(), "pico": pico_areas(), "igs": igs_stations(), "nisar": nisar_areas(layer_dir),
           "layers": layer_raised(layer_dir)}
    rows = []
    for r, ds in reg.items():
        days = sorted(d for d, _ in ds)
        lat, lon = h3.cell_to_latlng(r)
        sens = sensors_for(r, lat, lon, days, ctx)
        rows.append({"h3_2": r, "name": namer(r) if namer else None, "lat": round(lat, 2), "lon": round(lon, 2),
                     "blind_days": len(days), "not_covered_days": sum(c == "not_covered" for _, c in ds),
                     "thin_days": sum(c == "thin" for _, c in ds), "recent_days": sum(d >= cut for d in days),
                     "first_day": days[0], "last_day": days[-1], "sensors": sens, "no_noisefloor_sensor": not sens,
                     "region_scale_only": bool(sens) and all(x["kind"] in SATS for x in sens)})
    rows.sort(key=lambda x: (-x["blind_days"], -x["recent_days"], x["h3_2"]))
    for i, x in enumerate(rows):
        x["rank"] = i + 1
    total = sum(x["blind_days"] for x in rows)
    none = [x for x in rows if x["no_noisefloor_sensor"]]
    sat_only = [x for x in rows if x["region_scale_only"]]
    top = rows[:TOP_N]
    idx = {"contract": CONTRACT, "method": METHOD, "credit": CREDIT, "terms": A.TERMS, "licence": LICENCE,
           "first_day": min(blind) if blind else None, "last_day": last, "days": len(blind),
           "days_read": days_read if days_read is not None else len(blind),
           "rule": ("A blind region-day: GPSJam's map has the region (H3 res-2, about 87,000 km2) at jamming scale (3 or "
                    "more cells of about 1,770 km2 with 5 or more aircraft, more than about 1 in 10 with severe GPS "
                    "error) and fewer than 10 of the region's 49 cells have 3 or more aircraft in Noisefloor's data. "
                    "Class: not_covered when fewer than 3 cells have 5 or more aircraft, else thin."),
           "sensor_rule": (f"radiosonde: a launching site within {SONDE_KM:g} km of the region centre; pico: the centre "
                           f"inside an area of the pico-balloon read ({PICO_READ}); igs: an IGS station Noisefloor reads "
                           f"daily within {IGS_KM:g} km; nisar: the centre inside a public NISAR area; s6, cygnss, "
                           "cosmic2: the layer raised the region on one or more of its blind days. None: no Noisefloor "
                           "sensor."),
           "totals": {"blind_region_days": total, "regions": len(rows), "regions_no_sensor": len(none),
                      "blind_region_days_no_sensor": sum(x["blind_days"] for x in none),
                      "regions_region_scale_only": len(sat_only),
                      "blind_region_days_region_scale_only": sum(x["blind_days"] for x in sat_only),
                      "not_covered_days": sum(x["not_covered_days"] for x in rows),
                      "thin_days": sum(x["thin_days"] for x in rows)},
           "sensor_inputs": {"radiosonde_sites": len(ctx["sonde"]), "pico_areas": len(ctx["pico"]),
                             "igs_stations": len(ctx["igs"]), "nisar_areas": len(ctx["nisar"]),
                             **{f"{k}_days": len(v[0]) for k, v in ctx["layers"].items()}},
           "top": top, "no_sensor_top": none[:TOP_N], "region_scale_only_top": sat_only[:TOP_N],
           "csv": "blind-spots.csv",
           "built": today or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    os.makedirs(out_dir, exist_ok=True)
    A._write(os.path.join(out_dir, "index.json"), idx)
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(CSV_COLS)
    for x in rows:
        w.writerow([x["rank"], x["h3_2"], x["name"] or "", x["lat"], x["lon"], x["blind_days"], x["not_covered_days"],
                    x["thin_days"], x["recent_days"], x["first_day"], x["last_day"],
                    "; ".join(s["text"] for s in x["sensors"]), "yes" if x["no_noisefloor_sensor"] else "no",
                    "yes" if x["region_scale_only"] else "no"])
    with open(os.path.join(out_dir, "blind-spots.csv.part"), "w", encoding="utf-8", newline="") as f:
        f.write(f"# {CREDIT} {A.TERMS} Licence: {LICENCE}.\n")
        f.write(buf.getvalue())
    os.replace(os.path.join(out_dir, "blind-spots.csv.part"), os.path.join(out_dir, "blind-spots.csv"))
    return idx


# ---------------------------------------------------------------------------------------------- commands

def run_local(nf_dir, gj_dir, layer_dir, out_dir, site=None):
    blind, read = {}, 0
    for d in A.days_in(nf_dir):
        p = os.path.join(gj_dir, f"{d}-h3_4.csv")
        if not os.path.exists(p):
            continue
        with open(p, "rb") as f:
            gj = A.read_gpsjam(A.as_text(f.read()))
        if gj is None:
            continue
        with open(os.path.join(nf_dir, f"{d}.map.json"), encoding="utf-8") as f:
            nf = A.read_map(json.load(f))
        read += 1
        blind[d] = day_blind(nf, gj)
    return build(blind, out_dir, layer_dir, A.namer_for(site) if site else None, read)


def run_site(release_dir, site, cache_dir):
    """Deploy: the GPSJam days agreement.py kept (CACHE_DIR/agreement-gpsjam; this never fetches or prunes them), each
    day's blind rows in CACHE_DIR/blind-spots."""
    import build_cache
    gjs = build_cache.Store(cache_dir, "agreement-gpsjam")
    mine = build_cache.Store(cache_dir, "blind-spots")
    code = build_cache.code_hash(os.path.abspath(__file__), os.path.join(HERE, "agreement.py"),
                                 os.path.join(HERE, "feeder_coverage.py"))
    blind = {}
    for d in A.days_in(release_dir):
        if not gjs.has(d, ".csv.gz"):
            continue
        with open(gjs.path(d, ".csv.gz"), "rb") as f:
            raw = f.read()
        with open(os.path.join(release_dir, f"{d}.map.json"), "rb") as f:
            nf_bytes = f.read()
        k = build_cache.key(code, nf_bytes, raw)
        kept = mine.get(k, ".json")
        if kept is not None:
            blind[d] = json.loads(kept)
            continue
        gj = A.read_gpsjam(gzip.decompress(raw).decode())
        if gj is None:
            continue
        blind[d] = day_blind(A.read_map(json.loads(nf_bytes)), gj)
        mine.put(k, json.dumps(blind[d], separators=(",", ":")).encode(), ".json")
    mine.prune()
    print(f"blind spots: {len(blind)} days with both files")
    if not blind:
        return None
    return build(blind, os.path.join(site, "data", "blind-spots"), release_dir, A.namer_for(site))


def main(argv):
    if len(argv) in (6, 7) and argv[1] == "run":
        idx = run_local(argv[2], argv[3], argv[4], argv[5], argv[6] if len(argv) == 7 else None)
    elif len(argv) == 5 and argv[1] == "site":
        idx = run_site(argv[2], argv[3], argv[4])
    else:
        print(__doc__)
        return 2
    if idx:
        print(json.dumps({k: idx[k] for k in ("first_day", "last_day", "days", "totals", "sensor_inputs")}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
