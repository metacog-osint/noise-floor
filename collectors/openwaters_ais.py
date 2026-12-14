#!/usr/bin/env python3
"""openwaters_ais.py: capture Open Waters AIS (openwaters.io) for a few minutes over the areas where Noisefloor's
aircraft map shows GPS interference.

Source: wss://ais.openwaters.io/v1/stream, read without a token (anonymous limits, announced in the welcome frame on
2 Dec 2026: 2 connections, 20 messages a second each, 100 square degrees of boxes). Volunteer receptions are CC0 and
the aggregate is ODbL (openwaters.io/license); each event names the source it came from and that source's licence,
which are counted in status.json. Only events whose licence is on ALLOWED (CC0, ODbL, and the aisstream.io rows the
register already takes directly) are kept; the rest, such as AISHub's relayed rows (registry/sources.csv `aishub`:
exclude), are counted by source in status.json `dropped_by_source` and not written. Credit "Open Waters AIS (https://openwaters.io/ais/)". Requests carry a User-Agent
naming this app, as Open Waters asks.

Areas: the trend areas on Noisefloor's own status board (site data/board.json `hotspots`, already public), highest
share of aircraft with severe GPS error first, packed into the two connections' area allowance. --box adds or
replaces them.

Output: <out>/positions.jsonl.gz (compact rows [mmsi, epoch s, lat, lon, sog, cog, heading, type or null, source])
and <out>/status.json.

    python collectors/openwaters_ais.py --minutes 10 --out data/sea/cap/openwaters
"""
import argparse
import asyncio
import gzip
import json
import os
import sys
import time
import urllib.request
from datetime import datetime

URL = "wss://ais.openwaters.io/v1/stream"
BOARD = "https://noisefloor.theintelligence.company/data/board.json"
UA = "noisefloor-sea/1.0 (+https://noisefloor.theintelligence.company/sea)"
AREA_CAP, CONNS, MAX_BOX = 100.0, 2, 60.0
# [minLat, minLon, maxLat, maxLon] of the feeds taken directly (their published coverage)
DIRECT = ([58.5, 19.0, 66.0, 32.5], [57.5, 4.0, 81.0, 35.0])
# Licences of relayed sources Noisefloor may count (registry/sources.csv rows openwaters-ais and aisstream), lower
# case. Anything else is dropped and counted, so a new relay never reaches the page before the register allows it.
ALLOWED = {"cc0", "cc0-1.0", "odbl", "odbl-1.0", "aisstream-io-terms"}
POSITION_TYPES = {"PositionReport", "StandardClassBPositionReport", "ExtendedClassBPositionReport"}


def board_boxes(url=BOARD):
    """[(name, [minLat, minLon, maxLat, maxLon]), ...] from the board's trend areas, highest share today first."""
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        areas = (json.load(r).get("hotspots") or {}).get("areas") or []
    out = []
    for a in sorted(areas, key=lambda a: -(a.get("today") or 0)):
        b = a.get("box")
        if not b or len(b) != 4:
            continue
        la0, la1, lo0, lo1 = b
        if (la1 - la0) * (lo1 - lo0) <= MAX_BOX:
            out.append((a.get("name") or "area", [la0, lo0, la1, lo1]))
    return out


def direct(b):
    """True when a box lies inside a feed Noisefloor takes directly (Digitraffic's Finnish waters, or Norway's coast
    and Barents Sea from BarentsWatch and Kystverket), so Open Waters' allowance goes elsewhere."""
    return any(b[0] >= c[0] and b[1] >= c[1] and b[2] <= c[2] and b[3] <= c[3] for c in DIRECT)


def pack(boxes, conns=CONNS, cap=AREA_CAP):
    """Boxes in order, each to the connection with the most room left that can take it (the rate limit is per
    connection, so busy areas are spread). Returns [[box, ...], ...]."""
    groups, room = [[] for _ in range(conns)], [cap] * conns
    for _, b in boxes:
        if direct(b):
            continue
        a = (b[2] - b[0]) * (b[3] - b[1])
        for i in sorted(range(conns), key=lambda i: -room[i]):
            if a <= room[i]:
                groups[i].append(b)
                room[i] -= a
                break
    return [g for g in groups if g]


def allowed(ev):
    """True when the event's licence is one the register allows."""
    return str(ev.get("license") or "").strip().lower() in ALLOWED


def ship_type(ev):
    msg = ev.get("message") or {}
    if ev.get("msg_type") == "ShipStaticData":
        return msg.get("Type")
    if ev.get("msg_type") == "StaticDataReport":
        return (msg.get("ReportB") or {}).get("ShipType")
    return msg.get("Type")


def row_of(ev, types):
    mt, m = ev.get("msg_type"), ev.get("mmsi")
    if not m:
        return None
    st = ship_type(ev)
    if st:
        types[m] = st
    if mt not in POSITION_TYPES or ev.get("lat") is None or ev.get("lon") is None:
        return None
    try:
        t = int(datetime.fromisoformat(ev["time"][:19] + "+00:00").timestamp())     # whole seconds, UTC
    except (KeyError, ValueError):
        return None
    msg = ev.get("message") or {}
    sog, cog, hd = msg.get("Sog"), msg.get("Cog"), msg.get("TrueHeading")
    return [m, t, round(ev["lat"], 6), round(ev["lon"], 6), None if sog is None or sog >= 102.3 else sog,
            None if cog is None or cog >= 360 else cog, None if hd is None or hd == 511 else hd, types.get(m),
            ev.get("source")]


async def _one(boxes, end, f, st, types):
    import websockets
    backoff = 5
    while time.time() < end:
        try:
            async with websockets.connect(URL, user_agent_header=UA, max_size=2**22, open_timeout=30) as ws:
                st["connections"] += 1
                await ws.send(json.dumps({"type": "subscribe", "bbox": boxes}))
                while time.time() < end:
                    try:
                        frame = await asyncio.wait_for(ws.recv(), timeout=max(1.0, min(60.0, end - time.time())))
                    except asyncio.TimeoutError:
                        continue
                    ev = json.loads(frame)
                    if ev.get("type") == "welcome":
                        st["limits"] = ev.get("limits")
                        continue
                    if ev.get("type") == "error":
                        st["errors"].append(str(ev.get("error"))[:120])
                        break
                    if ev.get("type") != "event":
                        continue
                    st["events"] += 1
                    src = f"{ev.get('source')} ({ev.get('license')})"
                    if not allowed(ev):
                        st["dropped"] += 1
                        st["dropped_by_source"][src] = st["dropped_by_source"].get(src, 0) + 1
                        continue
                    st["by_source"][src] = st["by_source"].get(src, 0) + 1
                    r = row_of(ev, types)
                    if r:
                        f.write(json.dumps(r, separators=(",", ":")) + "\n")
                        st["positions"] += 1
        except Exception as e:                                   # reconnect with backoff until the window ends
            st["errors"].append(f"{type(e).__name__}: {str(e)[:100]}")
        if time.time() < end:
            await asyncio.sleep(min(backoff, max(0, end - time.time())))
            backoff = min(backoff * 2, 60)


def capture(minutes, out, boxes=None):
    os.makedirs(out, exist_ok=True)
    st = {"feed": "openwaters", "status": "no data", "connections": 0, "events": 0, "positions": 0, "by_source": {},
          "dropped": 0, "dropped_by_source": {},
          "errors": [], "areas": []}
    try:
        named = boxes if boxes is not None else board_boxes()
    except Exception as e:
        named = []
        st["errors"].append(f"board: {type(e).__name__}")
    groups = pack(named)
    st["areas"] = [n for n, _ in named][:12]
    st["boxes"] = groups
    if groups:
        end = time.time() + minutes * 60
        types = {}
        with gzip.open(os.path.join(out, "positions.jsonl.gz"), "wt", encoding="utf-8") as f:
            async def all_():
                await asyncio.gather(*[_one(g, end, f, st, types) for g in groups])
            asyncio.run(all_())
    st["status"] = "ok" if st["positions"] else ("no areas" if not groups else "no data")
    st["errors"] = st["errors"][-10:]
    json.dump(st, open(os.path.join(out, "status.json"), "w", encoding="utf-8"), indent=1)
    print(f"openwaters: {st['status']}, {st['events']} events ({st['dropped']} dropped by licence), {st['positions']} positions", file=sys.stderr)
    return st


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--minutes", type=float, default=10)
    ap.add_argument("--out", required=True)
    ap.add_argument("--box", action="append", help="minLat,minLon,maxLat,maxLon (repeatable); replaces the board's areas")
    a = ap.parse_args()
    boxes = [("box", [float(x) for x in b.split(",")]) for b in a.box] if a.box else None
    capture(a.minutes, a.out, boxes)


if __name__ == "__main__":
    main()
