#!/usr/bin/env python3
"""road_machines.py: road maintenance machines in Lithuania and Latvia as a sign of false GPS positions on the ground.

  python tools/road_machines.py window --out DIR                  # ten reads of both countries, a minute apart
  python tools/road_machines.py window --source lithuania --out DIR --polls 3
  python tools/road_machines.py watch --out DIR --hours 36        # look every 30 minutes; take a window when machines work
  python tools/road_machines.py records --windows DIR --out FILE  # every stored window as one record per country

Lithuania: the state road operator's winter map has a layer of the machines working now (points with a machine type,
and no time). Latvia: the state traffic map has a layer of working machines, served as map tiles at zoom 6, which places
a machine to about 100 m. Both layers are empty when no machine is out, so they say something only in winter weather.
Neither gives a GPS quality value, so this tool can show machines reported at a shared false place. It cannot show
jamming.

`window` writes one file a country, <start>.<country>.machines.json, with counts for the window and for areas (H3
resolution 4).

Rule 0.1 (docs/validation/road-machines.md), fixed before any machine was seen:
  1. A window has ten reads, one minute apart. A read fails when the layer does not answer, cannot be read, or was cut
     short by the service. Fewer than six good reads make the window `no_data`.
  2. A window in which no read has 10 or more machines is `no_data`. An empty layer means no machine is out, which says
     nothing about GPS.
  3. A machine is `outside` when its position is not in its own country, with 5 km allowed at the border.
  4. A false point is 3 or more outside machines within 2 km of one place. The window is `spoofed` when a false point is
     seen in 2 or more reads within 2 km of the same place.
  5. Any other window is `not_seen`, which says only that no shared false place was found.
The share of positions that did not change from one read to the next is stored for study and decides nothing.

Privacy and care: the Lithuanian layer also holds a name and a machine number for each machine. This tool asks for the
machine type and the position only, and its requests cannot name another field. That layer also accepts changes from
anyone, so this tool sends read queries only. Latvian tiles carry an id for each machine, which is dropped as the tile
is read. A window file holds counts, the names of the fields a tile carried, and the centre of any false point. It holds
no machine's own position, number or name.

One request at a time. A failed read is tried once more after 20 seconds and then counted as missing.
"""
import argparse
import glob
import json
import math
import os
import sys
import time
import urllib.parse
import urllib.request
from collections import Counter
from statistics import median

import h3

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "doctrine", "kit", "python"))
from tic_doctrine import geo  # noqa: E402

UA = "Noisefloor research reader (noisefloor.theintelligence.company), one request at a time"
SCHEMA = "noisefloor-road-machines/1"
RULE = "0.1"
RES = 4
POLLS, EVERY_S, RETRY_S, TILE_GAP_S = 10, 60, 20, 1
MIN_POLLS, MIN_MACHINES = 6, 10
BORDER_KM, POINT_KM, POINT_MACHINES, POINT_POLLS = 5, 2.0, 3, 2
WATCH_EVERY_S, WINDOW_EVERY_S = 1800, 3600
MAX_BYTES = 20_000_000

LT_LAYER = ("https://services9.arcgis.com/IyTx0reYGdU0dEi2/arcgis/rest/services/Ziemos_darbai_23/FeatureServer/0/query")
LT_FIELDS = "Mechanizmo_tipas"          # the machine type. No other field is ever asked for.
LV_TILES = "https://map.transportdata.gov.lv/gis/pg_tileserv/public.mvt_lau_transportunit/{z}/{x}/{y}.pbf"
LV_ZOOM, LV_XY = 6, ((35, 19), (36, 19), (37, 19), (36, 20))    # the four zoom 6 tiles that cover Latvia
LV_DROP = ("id", "uuid", "guid", "name", "nosaukums", "vards", "numurs", "number", "plate", "driver", "vaditajs")


class BadRead(RuntimeError):
    """A read that cannot be used. The message is one of a few fixed words, so it is safe to print and store."""


def http_get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read(MAX_BYTES)


# ---- Lithuania: an ArcGIS point layer

def lt_url():
    q = {"where": "1=1", "outFields": LT_FIELDS, "outSR": 4326, "returnGeometry": "true", "f": "json"}
    return LT_LAYER + "?" + urllib.parse.urlencode(q)


def lt_parse(data):
    try:
        d = json.loads(data)
    except ValueError:
        raise BadRead("unreadable") from None
    if not isinstance(d, dict) or "features" not in d:
        raise BadRead("no_layer")
    if d.get("exceededTransferLimit"):
        raise BadRead("cut_short")
    out = []
    for f in d["features"]:
        g = f.get("geometry") or {}
        try:
            out.append((float(g["y"]), float(g["x"]), str((f.get("attributes") or {}).get(LT_FIELDS) or "unknown")))
        except (KeyError, TypeError, ValueError):
            out.append((None, None, "unknown"))
    return out, set()


def lt_read(get, sleep):
    return lt_parse(get(lt_url()))


# ---- Latvia: Mapbox vector tiles

def _varint(b, i):
    r = n = 0
    while True:
        c = b[i]
        i += 1
        r |= (c & 127) << n
        n += 7
        if c < 128:
            return r, i


def _fields(b):
    i = 0
    while i < len(b):
        k, i = _varint(b, i)
        w = k & 7
        if w == 0:
            v, i = _varint(b, i)
        elif w == 2:
            n, i = _varint(b, i)
            v = b[i:i + n]
            i += n
        elif w == 5:
            v = b[i:i + 4]
            i += 4
        elif w == 1:
            v = b[i:i + 8]
            i += 8
        else:
            raise ValueError("wire type")
        yield k >> 3, v


def _value(b):
    for f, v in _fields(b):
        return v.decode("utf-8", "replace") if f == 1 else v if isinstance(v, int) else v.hex()
    return None


def _packed(b):
    i, out = 0, []
    while i < len(b):
        v, i = _varint(b, i)
        out.append(v)
    return out


def _zz(n):
    return (n >> 1) ^ -(n & 1)


def type_key(keys):
    """The field that holds a machine's kind, by name, or None."""
    for k in keys:
        if any(w in k.lower() for w in ("type", "tips", "veids", "kind", "category")):
            return k
    return None


def lv_parse_tile(data, z, x, y):
    """[(lat, lon, kind)] and the set of field names in one tile. Ids and names are never kept."""
    out, names = [], set()
    try:
        for f, layer in _fields(data):
            if f != 3:
                continue
            keys, vals, feats, ext = [], [], [], 4096
            for g, v in _fields(layer):
                if g == 2:
                    feats.append(v)
                elif g == 3:
                    keys.append(v.decode("utf-8", "replace"))
                elif g == 4:
                    vals.append(_value(v))
                elif g == 5:
                    ext = v
            names.update(keys)
            tk = type_key([k for k in keys if k.lower() not in LV_DROP])
            for feat in feats:
                kind, geom = "unknown", None
                for g, v in _fields(feat):
                    if g == 2 and tk:
                        t = _packed(v)
                        for i in range(0, len(t) - 1, 2):
                            if keys[t[i]] == tk:
                                kind = str(vals[t[i + 1]])
                    elif g == 4:
                        geom = _packed(v)
                if geom and len(geom) >= 3:
                    px, py = x + _zz(geom[1]) / ext, y + _zz(geom[2]) / ext
                    lon = px / 2 ** z * 360 - 180
                    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * py / 2 ** z))))
                    out.append((lat, lon, kind))
    except (ValueError, IndexError, TypeError):
        raise BadRead("unreadable") from None
    return out, names


def lv_read(get, sleep):
    out, names = [], set()
    for i, (x, y) in enumerate(LV_XY):
        if i:
            sleep(TILE_GAP_S)
        pts, ks = lv_parse_tile(get(LV_TILES.format(z=LV_ZOOM, x=x, y=y)), LV_ZOOM, x, y)
        out += pts
        names |= ks
    return out, names


SOURCES = {
    "lithuania": {"read": lt_read, "cc": "LT", "place": "Lithuania, state roads",
                  "credit": ("Machine positions: AB Kelių priežiūra, winter road map (ziema.keliuprieziura.lt). "
                             "Counts calculated by Noisefloor.")},
    "latvia": {"read": lv_read, "cc": "LV", "place": "Latvia, state roads",
               "credit": ("Machine positions: Latvian State Roads traffic map (map.transportdata.gov.lv). "
                          "Counts calculated by Noisefloor.")},
}


# ---- a window

def km(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 12742.0 * math.asin(math.sqrt(h))


def is_outside(lat, lon, cc):
    return geo.country_at(lat, lon, within_km=BORDER_KM) != cc


def false_points(outside):
    """[(lat, lon, machines)] for each group of POINT_MACHINES or more outside positions within POINT_KM of one place."""
    left, out = list(outside), []
    while left:
        best = max(left, key=lambda p: sum(km(p, q) <= POINT_KM for q in left))
        group = [q for q in left if km(best, q) <= POINT_KM]
        if len(group) < POINT_MACHINES:
            break
        out.append((median(p[0] for p in group), median(p[1] for p in group), len(group)))
        left = [q for q in left if q not in group]
    return out


def summarise(name, start, asked, reads, failures):
    """The window file for one country, from its good reads: [(positions, field names)]."""
    src = SOURCES[name]
    counts, kinds, cells, outside_n, unchanged, names = [], Counter(), [], [], [], set()
    points_seen = []                       # for each read, its false points
    prev = None
    for pts, ks in reads:
        names |= ks
        placed = [(la, lo) for la, lo, _ in pts if la is not None and not (la == 0 and lo == 0)]
        counts.append(len(pts))
        for k, n in Counter(k for _, _, k in pts).items():
            kinds[k] = max(kinds[k], n)
        out = [p for p in placed if is_outside(p[0], p[1], src["cc"])]
        outside_n.append(len(out))
        cells.append(Counter(h3.latlng_to_cell(p[0], p[1], RES) for p in placed if p not in out))
        points_seen.append(false_points(out))
        now = {(round(p[0], 5), round(p[1], 5)) for p in placed}
        if prev is not None and now:
            unchanged.append(round(100.0 * len(now & prev) / len(now), 1))
        prev = now
    shared = []
    for i, found in enumerate(points_seen):
        for la, lo, n in found:
            n_reads = sum(any(km((la, lo), (a, b)) <= POINT_KM for a, b, _ in other) for other in points_seen)
            if n_reads >= POINT_POLLS and not any(km((la, lo), (s["lat"], s["lon"])) <= POINT_KM for s in shared):
                shared.append({"lat": round(la, 3), "lon": round(lo, 3), "machines": n, "reads": n_reads,
                               "country": geo.country_at(la, lo, within_km=BORDER_KM)})
    most = max(counts, default=0)
    if len(reads) < min(MIN_POLLS, asked):
        state, reason = "no_data", "too_few_reads"
    elif most < MIN_MACHINES:
        state, reason = "no_data", "too_few_machines"
    elif shared:
        state, reason = "spoofed", None
    else:
        state, reason = "not_seen", None
    all_cells = sorted({c for cs in cells for c in cs})
    return {"schema": SCHEMA, "rule": RULE, "source": name, "place": src["place"], "start": start,
            "reads_asked": asked, "reads_good": len(reads), "failures": dict(failures),
            "machines": counts, "machines_by_kind": dict(sorted(kinds.items())), "outside": outside_n,
            "false_points": shared, "unchanged_pct": unchanged, "fields_seen": sorted(names),
            "cells": [[c, int(median(cs.get(c, 0) for cs in cells))] for c in all_cells],
            "state": state, "reason": reason, "credit": src["credit"]}


def run_window(names, polls=POLLS, get=http_get, sleep=time.sleep, now=time.time, log=print):
    start = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now()))
    reads = {n: [] for n in names}
    failures = {n: Counter() for n in names}
    for i in range(polls):
        if i:
            sleep(EVERY_S)
        for n in names:
            for attempt in (0, 1):
                try:
                    reads[n].append(SOURCES[n]["read"](get, sleep))
                    break
                except BadRead as e:
                    why = str(e)
                except Exception:  # noqa: BLE001 - any network failure is a missing read
                    why = "no_answer"
                if attempt:
                    failures[n][why] += 1
                else:
                    sleep(RETRY_S)
    out = [summarise(n, start, polls, reads[n], failures[n]) for n in names]
    for w in out:
        log(f"{w['source']}: {w['reads_good']} of {polls} reads worked; most machines in a read {max(w['machines'], default=0)}")
    return out


def write(path, text):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path + ".part", "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.replace(path + ".part", path)


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n"


def save_windows(windows, out):
    for w in windows:
        name = f"{w['start'].replace('-', '').replace(':', '')}.{w['source']}.machines.json"
        write(os.path.join(out, name), dump(w))


def watch(names, out, hours, get=http_get, sleep=time.sleep, now=time.time, log=print):
    """Look once every 30 minutes. When a country has enough machines out, take a full window, at most one an hour."""
    end, last_window, taken = now() + hours * 3600, 0.0, 0
    while now() < end:
        seen = {}
        for n in names:
            try:
                seen[n] = len(SOURCES[n]["read"](get, sleep)[0])
            except Exception:  # noqa: BLE001
                seen[n] = None
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now()))
        with open(os.path.join(out, "looks.jsonl"), "a", encoding="utf-8", newline="\n") as f:
            f.write(dump({"time": stamp, "machines": seen}))
        busy = [n for n in names if (seen[n] or 0) >= MIN_MACHINES]
        if busy and now() - last_window >= WINDOW_EVERY_S:
            sleep(EVERY_S)
            save_windows(run_window(busy, get=get, sleep=sleep, now=now, log=log), out)
            last_window, taken = now(), taken + 1
        sleep(WATCH_EVERY_S)
    return taken


def records(windows):
    """One record per country and window, in the fields that the ground-level sources share. A machine at a false place
    cannot be tied to the area it was really in, so the record covers the country and has no cell."""
    out = []
    for w in sorted(windows, key=lambda w: (w["source"], w["start"])):
        ok = w["state"] != "no_data"
        out.append({"source": f"ground:road-machines-{w['source']}", "cell": None, "place": w["place"], "time": w["start"],
                    "measure": "machines_at_false_point",
                    "value": sum(p["machines"] for p in w["false_points"]) if ok else None, "normal": 0 if ok else None,
                    "devices": max(w["machines"], default=0) if ok else None, "state": w["state"],
                    "reason": w["reason"], "rule": w["rule"], "licence": w["credit"]})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("window", "watch"):
        p = sub.add_parser(name)
        p.add_argument("--out", required=True)
        p.add_argument("--source", action="append", choices=sorted(SOURCES))
        if name == "window":
            p.add_argument("--polls", type=int, default=POLLS)
        else:
            p.add_argument("--hours", type=float, default=36)
    r = sub.add_parser("records")
    r.add_argument("--windows", required=True)
    r.add_argument("--out", required=True)
    o = ap.parse_args(argv)
    if o.cmd == "records":
        ws = [json.load(open(p, encoding="utf-8")) for p in sorted(glob.glob(os.path.join(o.windows, "*.machines.json")))]
        write(o.out, "".join(dump(x) for x in records(ws)))
        print(f"{len(ws)} records")
        return 0
    names = o.source or sorted(SOURCES)
    os.makedirs(o.out, exist_ok=True)
    if o.cmd == "window":
        save_windows(run_window(names, o.polls), o.out)
    else:
        print(f"{watch(names, o.out, o.hours)} windows taken")
    return 0


if __name__ == "__main__":
    sys.exit(main())
