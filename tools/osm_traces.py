#!/usr/bin/env python3
"""osm_traces.py: dated counts of GPS traces that sit at one shared false position, from OpenStreetMap's public traces.

  python tools/osm_traces.py read amman --out DIR          # read one area's pages once and store its daily counts
  python tools/osm_traces.py records --data DIR --out FILE # every stored area-day as one record

People upload GPS traces from phones and receivers to OpenStreetMap. A receiver that was fed a false position records it,
so a place that many unrelated traces report on many days, without moving, is a sign of GPS spoofing on the ground. This
is past evidence: a trace is uploaded later, by the few people who record one, and nothing says where the receiver really
was.

Use of the service is kept small. The API exists for editing the map, so this tool reads a short fixed list of small boxes
around places already known as false positions, one request at a time with a minute between requests, and reads each
area once. Any refusal stops the run, and no other route is tried. The website's trace pages are never read.

What is stored: counts for each area and UTC day, and the shared point. No track, coordinate of a trace, trace name,
description, trace number or user name is written or printed. Names are used in memory to count separate uploaders.
While an area is being read, a working file holds one line of totals for each trace segment, with uploaders as salted
hashes; it is deleted when the area is complete.

Rule 0.1 (docs/validation/osm-traces.md):
  1. Only points with a time count. A segment is one `trkseg` of a trace, cut to the box. A second copy of a segment,
     with the same first time, last time and number of points, is dropped as a duplicate upload.
  2. A segment with fewer than 5 points in the box is not counted. A counted segment is `still` when 90% or more of its
     points lie within 150 m of its own middle point.
  3. The area's shared point is the middle point of the still segment that has the most other still segments within
     150 m. It stands only when those segments fall on 5 or more days and come from 3 or more uploaders.
  4. A segment is `at_point` when it is still and its middle is within 150 m of the shared point. Every other counted
     segment is `elsewhere`: a person moving through the box, or waiting somewhere else in it.
  5. A day is `spoofed` when `at_point` segments come from 2 or more uploaders, and `lead` when from one. One device
     never makes an event. A day with only `elsewhere` segments is `not_seen`. A day with no counted segment has no
     record, because no trace is not a sign of anything.
Traces without a user name count together as one uploader a day, so the number of uploaders is a lower bound.
"""
import argparse
import glob
import hashlib
import json
import math
import os
import secrets
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from collections import defaultdict
from statistics import median

import h3

API = "https://api.openstreetmap.org/api/0.6/trackpoints"
UA = "Noisefloor-research/0.1 (https://noisefloor.theintelligence.company; GPS interference history; one small read)"
CREDIT = ("GPS traces: © OpenStreetMap contributors (openstreetmap.org/copyright). "
          "Daily counts calculated by Noisefloor.")
SCHEMA = "noisefloor-osm-traces/1"
RULE = "0.1"
RES = 4
PAGE_POINTS, MAX_PAGES, PAUSE_S = 5000, 15, 60
MAX_BYTES = 40_000_000
MIN_POINTS, STILL_SHARE, NEAR_M = 5, 0.9, 150.0
POINT_DAYS, POINT_UPLOADERS = 5, 3
# Small boxes (west, south, east, north) around airports that aircraft and vehicles have been falsely placed at.
AREAS = {
    "amman": {"place": "Queen Alia International Airport, Amman", "box": (35.96, 31.69, 36.03, 31.75)},
    "beirut": {"place": "Rafic Hariri International Airport, Beirut", "box": (35.475, 33.805, 35.51, 33.84)},
    "cairo": {"place": "Cairo International Airport", "box": (31.38, 30.095, 31.43, 30.14)},
}


class Refused(RuntimeError):
    """The service answered with anything other than a page. The run stops."""


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/gpx+xml, application/xml"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            if r.status != 200:
                raise Refused(f"status {r.status}")
            return r.read(MAX_BYTES)
    except urllib.error.HTTPError as e:
        raise Refused(f"status {e.code}") from None


def metres(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 12_742_000.0 * math.asin(math.sqrt(h))


def _tag(el):
    return el.tag.rsplit("}", 1)[-1]


def parse_page(data, box, salt):
    """(points on the page, points without a time, [segment totals]) from one GPX page. A segment's totals are
    [uploader hash or None, first time, last time, points, middle lat, middle lon, share near the middle, UTC hours]."""
    w, s, e, n = box
    root = ET.fromstring(data)
    if _tag(root) != "gpx":
        raise Refused("not a GPX page")
    total = untimed = 0
    segs = []
    for trk in root:
        if _tag(trk) != "trk":
            continue
        who = None
        for c in trk:
            if _tag(c) == "url" and c.text and "/user/" in c.text:
                name = c.text.split("/user/", 1)[1].split("/", 1)[0]
                who = hashlib.sha256((salt + name).encode("utf-8")).hexdigest()[:10]
        for seg in trk:
            if _tag(seg) != "trkseg":
                continue
            pts = []
            for p in seg:
                if _tag(p) != "trkpt":
                    continue
                total += 1
                t = next((c.text for c in p if _tag(c) == "time" and c.text), None)
                if not t:
                    untimed += 1
                    continue
                try:
                    lat, lon = float(p.get("lat")), float(p.get("lon"))
                except (TypeError, ValueError):
                    continue
                if s <= lat <= n and w <= lon <= e:
                    pts.append((t.strip()[:19], lat, lon))
            if not pts:
                continue
            pts.sort()
            mid = (median(p[1] for p in pts), median(p[2] for p in pts))
            near = sum(metres(mid, (p[1], p[2])) <= NEAR_M for p in pts) / len(pts)
            hours = sorted({p[0][:13] for p in pts})
            segs.append([who, pts[0][0], pts[-1][0], len(pts), round(mid[0], 5), round(mid[1], 5), round(near, 3), hours])
    return total, untimed, segs


def shared_point(still):
    """The middle of the still segment with the most still segments within NEAR_M, if it stands by point 3."""
    best = None
    for s in still:
        close = [o for o in still if metres((s[4], s[5]), (o[4], o[5])) <= NEAR_M]
        if best is None or len(close) > len(best[1]):
            best = (s, close)
    if not best:
        return None
    s, close = best
    days = {o[1][:10] for o in close}
    who = {o[0] or "?" for o in close}
    if len(days) < POINT_DAYS or len(who) < POINT_UPLOADERS:
        return None
    return {"lat": round(median(o[4] for o in close), 4), "lon": round(median(o[5] for o in close), 4),
            "segments": len(close), "days": len(days), "uploaders": len(who)}


def summarise(area, segs, pages, total, untimed, truncated, read):
    """The stored product for one area: counts by UTC day, and the shared point. No trace can be rebuilt from it."""
    seen, kept, dup = set(), [], 0
    for s in segs:
        key = (s[1], s[2], s[3])
        if key in seen:
            dup += 1
            continue
        seen.add(key)
        kept.append(s)
    counted = [s for s in kept if s[3] >= MIN_POINTS]
    still = [s for s in counted if s[6] >= STILL_SHARE]
    point = shared_point(still)
    days = defaultdict(lambda: {"at_point": 0, "elsewhere": 0, "who": set(), "hours": set()})
    for s in counted:
        d = days[s[1][:10]]
        at = bool(point) and s[6] >= STILL_SHARE and metres((s[4], s[5]), (point["lat"], point["lon"])) <= NEAR_M
        if at:
            d["at_point"] += 1
            d["who"].add(s[0] or "?")
            d["hours"].update(int(h[11:13]) for h in s[7] if h[:10] == s[1][:10])
        else:
            d["elsewhere"] += 1
    out_days = {k: {"at_point": v["at_point"], "elsewhere": v["elsewhere"], "uploaders_at_point": len(v["who"]),
                    "hours_at_point": sorted(v["hours"])} for k, v in sorted(days.items())}
    a = AREAS[area]
    return {"schema": SCHEMA, "rule": RULE, "area": area, "place": a["place"], "box": list(a["box"]), "read": read,
            "pages": pages, "truncated": truncated, "points": total, "points_without_time": untimed,
            "segments": len(kept), "segments_counted": len(counted), "duplicates_dropped": dup,
            "shared_point": point, "days": out_days, "credit": CREDIT}


def write(path, text):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path + ".part", "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.replace(path + ".part", path)


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n"


def read_area(area, out, get=fetch, sleep=time.sleep, max_pages=MAX_PAGES, log=print, first=True):
    """Read one area's pages and store its counts. Returns the summary, or None when it was already stored."""
    final = os.path.join(out, f"{area}.osm-traces.json")
    if os.path.exists(final):
        log(f"{area}: already stored, not read again")
        return None
    work = os.path.join(out, f"{area}.working.json")
    if os.path.exists(work):
        with open(work, encoding="utf-8") as f:
            st = json.load(f)
    else:
        st = {"salt": secrets.token_hex(16), "pages": 0, "points": 0, "untimed": 0, "segs": [], "done": False}
    box = AREAS[area]["box"]
    while not st["done"] and st["pages"] < max_pages:
        if not first:
            sleep(PAUSE_S)
        first = False
        url = f"{API}?bbox={','.join(str(v) for v in box)}&page={st['pages']}"
        try:
            total, untimed, segs = parse_page(get(url), box, st["salt"])
        except ET.ParseError:
            raise Refused("unreadable page") from None
        st["pages"] += 1
        st["points"] += total
        st["untimed"] += untimed
        st["segs"] += segs
        st["done"] = total < PAGE_POINTS
        write(work, dump(st))
        log(f"{area}: page {st['pages']} read, {total} points")
    read = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    summary = summarise(area, st["segs"], st["pages"], st["points"], st["untimed"], not st["done"], read)
    write(final, dump(summary))
    if os.path.exists(work):
        os.remove(work)
    return summary


def records(summaries):
    """One record per area and day, in the fields that the ground-level sources share."""
    out = []
    for s in sorted(summaries, key=lambda s: s["area"]):
        p = s["shared_point"]
        b = s["box"]
        cell = h3.latlng_to_cell(p["lat"], p["lon"], RES) if p else h3.latlng_to_cell((b[1] + b[3]) / 2, (b[0] + b[2]) / 2, RES)
        for day, d in s["days"].items():
            n = d["uploaders_at_point"]
            state = "spoofed" if n >= 2 else "lead" if n == 1 else "not_seen"
            out.append({"source": "ground:osm-traces", "cell": cell, "place": f"false position at {s['place']}",
                        "time": day, "measure": "trace_segments_at_shared_point", "value": d["at_point"], "normal": 0,
                        "devices": n, "state": state, "reason": "one_device" if n == 1 else None, "rule": s["rule"],
                        "licence": s["credit"]})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("read")
    a.add_argument("area", nargs="+", choices=sorted(AREAS))
    a.add_argument("--out", required=True)
    a.add_argument("--max-pages", type=int, default=MAX_PAGES)
    b = sub.add_parser("records")
    b.add_argument("--data", required=True)
    b.add_argument("--out", required=True)
    o = ap.parse_args(argv)
    if o.cmd == "records":
        recs = records([json.load(open(p, encoding="utf-8")) for p in sorted(glob.glob(os.path.join(o.data, "*.osm-traces.json")))])
        write(o.out, "".join(dump(r) for r in recs))
        print(f"{len(recs)} records")
        return 0
    first = True
    for area in o.area:
        try:
            s = read_area(area, o.out, max_pages=o.max_pages, first=first)
        except Refused as e:
            print(f"stopped: the service refused ({e}). Nothing more was asked for.", file=sys.stderr)
            return 3
        except OSError as e:
            print(f"stopped: no answer ({type(e).__name__}). Run again later to continue.", file=sys.stderr)
            return 1
        if s:
            first = False
            p = s["shared_point"]
            print(f"{area}: {s['pages']} pages, {s['segments_counted']} counted segments, {len(s['days'])} days, "
                  f"shared point {'found' if p else 'not found'}{', more pages exist' if s['truncated'] else ''}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
