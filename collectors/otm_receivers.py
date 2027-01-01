#!/usr/bin/env python3
"""otm_receivers.py: which OpenTrafficMap receiver heard how many senders, by area and UTC hour. Private.

The daily captures (collectors/opentrafficmap.py) leave the receiving node out. The live map's feed names it, so this
script visits the feed for a few seconds at a time and adds up a table for each UTC day.

Source: wss://opentrafficmap.org/ws_tiled, the live map's own feed: no key, undocumented, no terms stated (registry row
opentrafficmap). Everything made here stays on this PC and in the private archive.

One visit
  1. subscribes to the whole-world tile, takes the one snapshot it answers with (about 8 MB compressed) and the node
     list, and closes. The snapshot has one record per sender, with every receiver that heard it and when each heard it
     last. A moving sender leaves the snapshot 15 minutes after its last message, so visits up to 14 minutes apart see
     nearly every pair of sender and receiver, for a small part of what an open connection would transfer.
  2. writes the receptions of the last LOOK_BACK hours to live/visits/. Sender addresses are written only as a keyed hash.
     The key is random and new for each day.
  3. reduces each UTC day that ended over 30 minutes ago, checks that its files read back, then deletes that day's key.
     Visit files are deleted once no unfinished day needs them. After that no sender can be followed or looked up.

Outputs, under data/otm/ (gitignored)
  receivers/<day>.otm-receivers.parquet   one row per receiver, H3 cell (resolution 4), UTC hour and kind of sender
      receiver, h3, hour_utc, kind (car, bus, tram, rsu, traffic_light ...), senders (distinct addresses), us (false)
  receivers/<day>.otm-nodes.parquet       the map's node list: node, name, visits, online (visits marked online), lat, lon
  receivers/<day>.otm-receivers.json      counts, visits in each hour, credit; written last
  us/<day>.otm-receivers-us.parquet, .json     every row of a receiver that heard a position in or near the United
      States, that receiver's name included, labelled `us` and kept out of receivers/
  live/                                   the working files above, and state.json

Reading the table
  - The cell is where the sender was at the visit, not where it was when each receiver heard it (up to a visit apart).
  - `senders` counts addresses. Cars change theirs often, so it is not a count of vehicles.
  - A receiver counts in an hour when a visit saw a reception in that hour. visits_by_hour in the summary shows gaps.
  - Anyone can publish to the source under any receiver name.

  python collectors/otm_receivers.py              one visit, then any day that is ready
  python collectors/otm_receivers.py --reduce     no visit
"""
import argparse
import faulthandler
import gzip
import hashlib
import io
import json
import os
import re
import sys
import time
import traceback
from collections import Counter, defaultdict
from datetime import datetime, timezone

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import otm_cars as OC  # noqa: E402

VERSION = "otm-receivers-1"
URL = "wss://opentrafficmap.org/ws_tiled?gzip=true"
UA = "noise-floor collector (research)"
TILE = "0/0/0"
VISIT_S = 90
MAX_BYTES = 400_000_000                  # one snapshot unpacked was 119 MB on 31 Dec 2026
LOOK_BACK = 3 * 3600
READY_S = 1800
GIVE_UP_S = 20 * 60                      # a run still going then ends itself: a stopped scheduled task leaves it behind
QUIET_S = 3 * 3600                       # no good visit for this long is a failure worth a flag
NAME = 300
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


class FeedError(Exception):
    pass


LOG = None                               # main() sets it. Opened for each line, so one slow run never locks out the next


def log(msg):
    line = f"{datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ} {msg}"
    print(line, flush=True)
    if LOG:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")


def day_of(t):
    return f"{datetime.fromtimestamp(t, timezone.utc):%Y-%m-%d}"


def day_start(day):
    return datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp()


def seconds(text):
    """Unix seconds of a feed time, or None."""
    try:
        t = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return t.timestamp() if t.tzinfo else None
    except (AttributeError, ValueError):
        return None


def clean(name):
    """A receiver or node name as text without control characters, "" when it isn't one."""
    return "".join(c for c in name if c.isprintable())[:NAME] if isinstance(name, str) else ""


def unpack(frame):
    raw = frame if isinstance(frame, (bytes, bytearray)) else frame.encode()
    if raw[:2] == b"\x1f\x8b":
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as f:
            raw = f.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise FeedError("a frame unpacks to more than the limit")
    return json.loads(raw)


def visit(url=URL, limit=VISIT_S):
    """({sender: record}, [node record], bytes received) from one connection."""
    from websockets.sync.client import connect
    end, points, nodes, size = time.monotonic() + limit, None, None, 0
    with connect(url, max_size=MAX_BYTES, open_timeout=60, close_timeout=5, user_agent_header=UA) as ws:
        ws.send(json.dumps({"type": "subscribe-tiles", "generation": 1, "tiles": [TILE]}))
        while points is None or nodes is None:
            left = end - time.monotonic()
            if left <= 0:
                raise FeedError("no snapshot" if points is None else "no node list")
            frame = ws.recv(timeout=left)
            size += len(frame)
            m = unpack(frame)
            if m.get("type") == "tile-fullstatus" and m.get("tile") == TILE:
                points = m["state"]["points"]
            elif m.get("type") == "management-nodes":
                nodes = m["nodes"]
    return points, nodes, size


def receptions(points, now, key_for):
    """(rows, US receivers, counts) of one snapshot at Unix time `now`. A row is a reception in the last LOOK_BACK seconds:
    (time, sender hash, receiver, kind, h3). A US receiver heard a position in or near the United States at any time the
    snapshot still lists."""
    import h3
    counts, recs = Counter(), []
    for sender, p in points.items():
        try:
            lon, lat = (float(x) for x in p["geometry"]["coordinates"][:2])
            q = p["properties"]
            kind, heard = clean(q.get("kind")) or "unknown", list(q["sourceNodes"])
        except (KeyError, TypeError, ValueError):
            counts["unreadable"] += 1
            continue
        if not (abs(lat) <= 90 and abs(lon) <= 180):
            counts["no_position"] += 1
        elif abs(lat) < OC.TEST_DEG and abs(lon) < OC.TEST_DEG:
            counts["test_units"] += 1
        else:
            recs.append((str(sender), lat, lon, kind, heard))
    counts["senders"] = len(recs)
    in_us = OC.in_us(np.array([r[1] for r in recs]), np.array([r[2] for r in recs])) if recs else []
    listed = [(r, bool(u), clean(n[0]), seconds(n[1])) for r, u in zip(recs, in_us)
              for n in r[4] if isinstance(n, (list, tuple)) and len(n) == 2]
    us_nodes = {node for _, u, node, _ in listed if u}
    rows = []
    for (sender, lat, lon, kind, _), _, node, t in listed:
        if not node or t is None or t > now + 600:
            counts["unreadable_receptions"] += 1
        elif t >= now - LOOK_BACK:
            digest = hashlib.blake2b(sender.encode(), key=key_for(day_of(t)), digest_size=8).hexdigest()
            rows.append((int(t), digest, node, kind, h3.latlng_to_cell(lat, lon, OC.RES)))
    counts["receptions"] = len(rows)
    return rows, sorted(us_nodes), dict(counts)


def node_rows(nodes):
    """[(id, name, status, lat, lon)] from the map's node list. Owners' free-text comments are left out."""
    out = []
    for n in nodes:
        if isinstance(n, dict) and clean(n.get("nodeId")):
            ok = all(isinstance(n.get(k), (int, float)) for k in ("lat", "lon"))
            out.append((clean(n["nodeId"]), clean(n.get("nodeName")), clean(n.get("nodeStatus")),
                        float(n["lat"]) if ok else None, float(n["lon"]) if ok else None))
    return out


def paths(data, day):
    base = os.path.join(data, "receivers", day)
    return {"table": base + ".otm-receivers.parquet", "nodes": base + ".otm-nodes.parquet",
            "meta": base + ".otm-receivers.json",
            "us": os.path.join(data, "us", f"{day}.otm-receivers-us.parquet"),
            "us_meta": os.path.join(data, "us", f"{day}.otm-receivers-us.json")}


def key_path(data, day):
    return os.path.join(data, "live", "keys", day + ".key")


def day_key(data, day):
    """The random key for the senders heard on `day`, made on first use."""
    path = key_path(data, day)
    try:
        with open(path, "rb") as f:
            return f.read()
    except FileNotFoundError:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        key = os.urandom(32)
        with open(path, "xb") as f:
            f.write(key)
        return key


def write_json(path, doc):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
    os.replace(path + ".tmp", path)


def read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def visit_files(data):
    """[(Unix time, path)] of the kept visits, oldest first."""
    d = os.path.join(data, "live", "visits")
    return sorted((int(f[:-5]), os.path.join(d, f)) for f in os.listdir(d)
                  if re.fullmatch(r"\d+\.json", f)) if os.path.isdir(d) else []


def write_table(path, rows, schema):
    import pyarrow as pa
    import pyarrow.parquet as pq
    os.makedirs(os.path.dirname(path), exist_ok=True)
    pq.write_table(pa.Table.from_pylist(rows, schema=pa.schema(schema)), path + ".tmp", compression="zstd")
    os.replace(path + ".tmp", path)


def reduce_day(visits, day):
    """(rows, us rows, node rows, visits by hour) for a UTC day, from its visits [(time, visit)]."""
    start = day_start(day)
    senders, us_nodes, by_hour = defaultdict(set), set(), [0] * 24
    nodes, online, seen = {}, Counter(), Counter()
    for t, v in visits:
        us_nodes.update(v["us"])
        for ts, digest, node, kind, cell in v["receptions"]:
            if start <= ts < start + 86400:
                senders[node, cell, int(ts - start) // 3600, kind].add(digest)
        if start <= t < start + 86400:
            by_hour[int(t - start) // 3600] += 1
            for i, name, status, lat, lon in v["nodes"]:
                nodes[i] = (name, lat, lon)
                seen[i] += 1
                online[i] += status == "online"
    out = {False: [], True: []}
    for (node, cell, hour, kind), who in sorted(senders.items()):
        us = node in us_nodes
        out[us].append({"receiver": node, "h3": cell, "hour_utc": datetime.fromtimestamp(start + hour * 3600, timezone.utc),
                        "kind": kind, "senders": len(who), "us": us})
    listed = [{"node": i, "name": n, "visits": seen[i], "online": online[i], "lat": lat, "lon": lon}
              for i, (n, lat, lon) in sorted(nodes.items()) if i not in us_nodes]
    return out[False], out[True], listed, by_hour


def build(data, day):
    """Write a day's files from the kept visits; returns its summary."""
    import pyarrow as pa
    start = day_start(day)
    visits = []
    for t, path in visit_files(data):
        if start <= t < start + 86400 + LOOK_BACK:
            with open(path, encoding="utf-8") as f:
                visits.append((t, json.load(f)))
    rows, us, nodes, by_hour = reduce_day(visits, day)
    p = paths(data, day)
    table = [("receiver", pa.string()), ("h3", pa.string()), ("hour_utc", pa.timestamp("s", tz="UTC")),
             ("kind", pa.string()), ("senders", pa.int32()), ("us", pa.bool_())]
    write_table(p["table"], rows, table)
    write_table(p["nodes"], nodes, [("node", pa.string()), ("name", pa.string()), ("visits", pa.int32()),
                                    ("online", pa.int32()), ("lat", pa.float64()), ("lon", pa.float64())])
    s = {"version": VERSION, "day": day, "made_at": f"{datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ}",
         "private": True, "credit": OC.CREDIT, "licence": OC.LICENCE, "resolution": OC.RES}
    if us:
        write_table(p["us"], us, table)
        write_json(p["us_meta"], {**s, "us": True, "rows": len(us), "receivers": len({r["receiver"] for r in us})})
    s.update(rows=len(rows), receivers=len({r["receiver"] for r in rows}), nodes=len(nodes), set_apart_us=len(us),
             visits=sum(by_hour), visits_by_hour=by_hour)
    write_json(p["meta"], s)
    return s


def complete(data, day):
    """"" when the day's files read back and agree with their summary, else what is wrong."""
    import pyarrow.parquet as pq
    p = paths(data, day)
    try:
        s = read_json(p["meta"])
        if s.get("version") != VERSION or s.get("day") != day:
            return "no summary in this version"
        for name, n in (("table", s["rows"]), ("nodes", s["nodes"])) + ((("us", s["set_apart_us"]),) if s["set_apart_us"] else ()):
            if pq.read_table(p[name]).num_rows != n:
                return f"the {name} file disagrees with its summary"
    except (OSError, ValueError, KeyError) as ex:
        return f"{ex.__class__.__name__}: {ex}"
    return ""


def finish_days(data, now):
    """Reduce the days that are over, then drop their keys and the visits no later day needs. Returns problems."""
    problems = []
    kept = visit_files(data)
    days = sorted({day_of(t) for t, _ in kept})
    done = [d for d in days if now >= day_start(d) + 86400 + READY_S]
    for day in done:
        if complete(data, day):                           # not made yet, or made badly
            s = build(data, day)
            why = complete(data, day)
            if why:
                problems.append(f"{day}: {why}")
                break                                     # later days' visits may still be needed for this one
            log(f"{day}: {s['visits']} visits, {s['receivers']} receivers, {s['rows']} rows, {s['set_apart_us']} set apart")
        for t, path in kept:
            if day_of(t) == day:
                os.remove(path)
    waiting = {day_of(t) for t, _ in visit_files(data)}
    folder = os.path.dirname(key_path(data, "x"))
    for f in os.listdir(folder) if os.path.isdir(folder) else []:
        day = f[:-4]
        if f.endswith(".key") and DAY.fullmatch(day) and day not in waiting and now >= day_start(day) + 86400 + READY_S:
            os.remove(os.path.join(folder, f))
    return problems


def run(data, now=None, get=visit, reduce_only=False):
    """One run; returns the list of problems."""
    now = time.time() if now is None else now
    problems, state_path = [], os.path.join(data, "live", "state.json")
    state = read_json(state_path)
    if not reduce_only:
        try:
            points, nodes, size = get()
            rows, us, counts = receptions(points, now, lambda day: day_key(data, day))
            if not counts["senders"]:
                raise FeedError("the snapshot lists no senders")
            write_json(os.path.join(data, "live", "visits", f"{int(now)}.json"),
                       {"receptions": rows, "us": us, "nodes": node_rows(nodes)})
            state = {"last_good": now}
            write_json(state_path, state)
            log(f"visit: {size / 1e6:.1f} MB, {json.dumps(counts)}, {len(nodes)} nodes")
        except Exception as ex:                           # the next visit tries again
            log(f"visit failed: {ex.__class__.__name__}: {ex}")
            if not state:
                state = {"last_good": now}                # start the clock
                write_json(state_path, state)
            if now - state["last_good"] >= QUIET_S:
                problems.append(f"no good visit since {datetime.fromtimestamp(state['last_good'], timezone.utc):%Y-%m-%dT%H:%MZ}: "
                                f"{ex.__class__.__name__}: {ex}")
    return problems + finish_days(data, now)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--reduce", action="store_true", help="make no visit; only reduce days that are over")
    ap.add_argument("--data", default=os.path.join(ROOT, "data", "otm"))
    a = ap.parse_args(argv)
    global LOG
    logs = os.path.join(os.path.dirname(os.path.abspath(a.data)), "logs")
    os.makedirs(logs, exist_ok=True)
    LOG, flag = os.path.join(logs, "otm_receivers.log"), os.path.join(logs, "OTM_RECEIVERS_FAILED.txt")
    log("start")
    with open(os.path.join(logs, "otm_receivers_stuck.txt"), "a", encoding="utf-8") as stuck:
        faulthandler.dump_traceback_later(GIVE_UP_S, exit=True, file=stuck)
        try:
            problems = run(a.data, reduce_only=a.reduce)
        except Exception:
            problems = [traceback.format_exc()]
        finally:
            faulthandler.cancel_dump_traceback_later()
    for p in problems:
        log(f"FAILED {p}")
    if problems:
        with open(flag, "w", encoding="utf-8") as f:
            f.write("\n".join(problems) + "\n")
    elif os.path.exists(flag):
        os.remove(flag)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
