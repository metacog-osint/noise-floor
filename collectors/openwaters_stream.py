#!/usr/bin/env python3
"""openwaters_stream.py: collect AIS from Open Waters (openwaters.io) all day into per-UTC-day Parquet files.

PRIVATE DATA: AISHub's terms bar passing on its messages and positions, so nothing here is published.

Runs beside collectors/aisstream_ais.py until aisstream.io shuts down on 31 Dec 2026, then alone (collectors/ais_feed.py
starts both). It shares that collector's storage, private-craft rule, stop file, redaction and reconnects, and its message
parser: Open Waters decodes AIS into the same message types and field names. The output columns are the same, plus
`origin` and `license`. The short Sea page capture is a separate script, collectors/openwaters_ais.py.

Source and protocol (https://openwaters.io/api/ais/, read 24 Dec 2026):
  - wss://ais.openwaters.io/v1/stream, the native stream. The aisstream-compatible /v0/stream is not used: its messages
    don't name their source or licence, and it needs a token.
  - The first frame is a welcome with the limits in effect. A subscribe frame lists [minLat, minLon, maxLat, maxLon]
    boxes. A box list over the limit gets an error frame; an invalid token gets a close (1008).
  - Limits, for non-commercial use. No token: 2 connections per address, 20 messages a second and 100 square degrees
    each. Personal token: 2 connections per token, 50 messages a second and 400 square degrees each. Messages over the
    rate are thinned by the server, without a notice.
  - Every request names the app in its User-Agent.
  - Each message names its source and that source's licence. Kept: the licences on openwaters_ais.ALLOWED, plus AISHub's,
    whose terms (https://www.aishub.net/terms, 8 Oct 2026) allow internal use; the Sea page capture still leaves AISHub
    out. The rest are counted by source in status.json `dropped_by_source` and not written.

The token is optional: the OPENWATERS_TOKEN environment variable, or on Windows the user environment. It is sent as an
Authorization header and never printed, logged or written. Without it the collector runs on the smaller limits and
leaves out the areas that don't fit (status.json `areas_left_out`). One token carries 2 connections and this collector
uses both, so another program needs its own token.

Areas are the focus areas in private/watch/maritime.json, as for aisstream; watch configuration never goes into tracked
files. Output: data/ais/openwaters/ (gitignored), laid out as in collectors/aisstream_ais.py.

Usage
  python collectors/openwaters_stream.py --dry-run         # how the areas share the connections; no connection made
  python collectors/openwaters_stream.py --hours 24
"""
import argparse
import json
import os
import signal
import sys
import traceback

import pyarrow as pa

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import aisstream_ais as base  # noqa: E402
from openwaters_ais import ALLOWED  # noqa: E402

OUT = os.path.join(base.ROOT, "data", "ais", "openwaters")
URL = "wss://ais.openwaters.io/v1/stream"
UA = "noisefloor-ais/1.0 (+https://noisefloor.theintelligence.company/sea)"
TOKEN_ENV = "OPENWATERS_TOKEN"
SOURCE = "openwaters"
KEEP = ALLOWED | {"aishub-terms"}        # lower case; AISHub for this private collection only
CONNS = 2
AREA_ANON, AREA_TOKEN = 100.0, 400.0     # square degrees per connection
STALE_S = 3600                           # quiet waters can go long without a message; pings catch a dead connection
MAX_REJECTED = 3                         # subscriptions refused in a row before giving up

EXTRA = [("origin", pa.string()), ("license", pa.string())]
LOC_SCHEMA = pa.schema(list(base.LOC_SCHEMA) + EXTRA)
META_SCHEMA = pa.schema(list(base.META_SCHEMA) + EXTRA)


def get_token():
    """The Open Waters token from the process environment, else (Windows) the user environment; None if not set."""
    t = (os.environ.get(TOKEN_ENV) or "").strip()
    if t or os.name != "nt":
        return t or None
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as h:
            return str(winreg.QueryValueEx(h, TOKEN_ENV)[0]).strip() or None
    except OSError:
        return None


def split(b):
    """[lat0, lat1, lon0, lon1] -> Open Waters boxes; a box across the antimeridian becomes two."""
    return [[c[0][0], c[0][1], c[1][0], c[1][1]] for c in base.corners(b)]


def size(b):
    return sum((n - s) * (e - w) for s, w, n, e in split(b))


def pack(areas, cap, conns=CONNS):
    """Share [(id, box), ...] between the connections: ([[(id, box), ...], ...], [ids left out]).

    Each area goes to the connection with the most room, largest first. If that leaves any out, smallest first is used
    instead, which keeps the most areas."""
    def fill(order):
        groups, room, out = [[] for _ in range(conns)], [cap] * conns, []
        for a in order:
            i = max(range(conns), key=lambda i: room[i])
            if size(a[1]) <= room[i]:
                groups[i].append(a)
                room[i] -= size(a[1])
            else:
                out.append(a[0])
        return [g for g in groups if g], out
    by_size = sorted(areas, key=lambda a: size(a[1]))
    groups, out = fill(by_size[::-1])
    return (groups, out) if not out else fill(by_size)


def parse_event(ev, rx_ms):
    """One Open Waters event -> the result aisstream_ais.parse_message gives, its rows extended with origin and license."""
    mt = ev.get("msg_type")
    res = base.parse_message({"MessageType": mt, "Message": {mt: ev.get("message")},
                              "MetaData": {"MMSI": ev.get("mmsi"), "time_utc": ev.get("time"),
                                           "Latitude": ev.get("lat"), "Longitude": ev.get("lon")}}, rx_ms)
    tail = (SOURCE, ev.get("source"), ev.get("license"))
    for k in ("loc", "meta"):
        if res.get(k):
            res[k] = res[k][:-1] + tail          # `source` is the last column of both layouts
    return res


class Collector(base.Collector):
    loc_keys, loc_schema = [f.name for f in LOC_SCHEMA], LOC_SCHEMA
    meta_keys, meta_schema = [f.name for f in META_SCHEMA], META_SCHEMA
    source_note = "Open Waters AIS (https://openwaters.io/ais/), PRIVATE: includes AISHub rows, never publish; each row names its licence"
    unconfirmed_hint = f"check the network and, if {TOKEN_ENV} is set, the token"

    def __init__(self, args, token, streams, left_out=(), connect=None):
        super().__init__(args, token, streams, connect=connect)
        self.left_out = list(left_out)
        self.counts["dropped_licence"] = 0
        self.by_source, self.dropped_by_source, self.limits, self.rejected = {}, {}, None, 0

    def _connect(self, url):
        if self.connect_fn:
            return self.connect_fn(url)
        from websockets.sync.client import connect
        return connect(url, compression="deflate", open_timeout=20, ping_interval=20, ping_timeout=30, close_timeout=5,
                       max_size=2 ** 22, max_queue=4096, user_agent_header=UA,
                       additional_headers={"Authorization": f"Bearer {self._key}"} if self._key else None)

    def subscribe(self, s):
        s.ws.send(json.dumps({"type": "subscribe", "bbox": [x for b in s.boxes for x in split(b)]}))

    def handle(self, s, frame):
        rx = int(base.time.time() * 1000)
        s.last_msg = rx / 1000
        try:
            ev = base.decode_frame(frame)
            kind = ev.get("type")
        except Exception:
            self.counts["bad"] += 1
            return
        if kind == "welcome":
            self.counts["confirm"] += 1
            self.limits = ev.get("limits")
            s.confirmed = s.ever_confirmed = True
            s.unconfirmed = 0
            base.log(f"{s.name}: welcome as {ev.get('role')}; limits {json.dumps(self.limits)}")
        elif kind == "error":
            self.counts["error"] += 1
            self.rejected += 1
            if self.rejected >= MAX_REJECTED:
                self.fatal = f"{s.name}: subscription refused {self.rejected} times in a row: {str(ev.get('error'))[:200]}"
            self.retry_later(s, f"server error: {str(ev.get('error'))[:200]}")
        elif kind == "event":
            self.rejected = 0
            name = f"{ev.get('source')} ({ev.get('license')})"
            if str(ev.get("license") or "").strip().lower() not in KEEP:
                self.counts["dropped_licence"] += 1
                self.dropped_by_source[name] = self.dropped_by_source.get(name, 0) + 1
                return
            self.by_source[name] = self.by_source.get(name, 0) + 1
            try:
                res = parse_event(ev, rx)
            except Exception:
                self.counts["bad"] += 1
                return
            self.accept(s, res, rx)

    def status_extra(self):
        return {"token": bool(self._key), "limits": self.limits, "areas_left_out": self.left_out,
                "by_source": self.by_source, "dropped_by_source": self.dropped_by_source}


def main(argv=None):
    base.install_redaction()
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--hours", type=float, default=0, help="stop after N hours (default: run until stopped)")
    ap.add_argument("--flush-min", type=float, default=5, help="minutes between flushes to disk (default 5)")
    ap.add_argument("--areas", help="comma-separated focus-area ids from the private config (default: all but candidates)")
    ap.add_argument("--box", action="append", help="lat0,lat1,lon0,lon1 (repeatable); replaces the config boxes")
    ap.add_argument("--watch-config", default=base.WATCH_CONFIG, help="private maritime config (focus areas, watch list)")
    ap.add_argument("--sanctioned", default=base.SANCTIONED, help="sanctioned-vessel list (exempt from the private-craft drop)")
    ap.add_argument("--url", default=URL, help=argparse.SUPPRESS)          # tests: a local mock server
    ap.add_argument("--dry-run", action="store_true", help="print how the areas share the connections and exit")
    ap.add_argument("--log", default=None, help="log file as well as stderr (default <out>/collector.log; '' for none)")
    ap.add_argument("--out", default=OUT, help="output folder (default data/ais/openwaters)")
    args = ap.parse_args(argv)
    args.out = os.path.abspath(args.out)
    areas = ([(f"box{i + 1}", base.parse_box(b)) for i, b in enumerate(args.box)] if args.box
             else base.load_boxes(args.watch_config, args.areas.split(",") if args.areas else None))
    if not areas:
        raise SystemExit("no bounding boxes: add focus areas to the private maritime config, or pass --box")
    token = get_token()
    if token:
        base.REDACT.add(token)
    cap = AREA_TOKEN if token else AREA_ANON
    groups, left_out = pack(areas, cap)
    if args.dry_run:
        print(f"token: {'found' if token else 'not set'} ({TOKEN_ENV}); {cap:.0f} square degrees per connection")
        for i, g in enumerate(groups, 1):
            print(f"connection {i}: {', '.join(a for a, _ in g)} ({sum(size(b) for _, b in g):.0f} square degrees)")
        print(f"left out: {', '.join(left_out) or 'none'}")
        return 0
    if not groups:
        raise SystemExit("no area fits the connection limits")
    base.LOG_PATH = os.path.join(args.out, "collector.log") if args.log is None else args.log or None
    if base.LOG_PATH:
        os.makedirs(os.path.dirname(os.path.abspath(base.LOG_PATH)), exist_ok=True)
    if left_out:
        base.log(f"{len(left_out)} of {len(areas)} areas don't fit the limits and are left out: {', '.join(left_out)}")
    streams = [base.Stream(f"connection {i}", [b for _, b in g], base.TYPES, stale_s=STALE_S)
               for i, g in enumerate(groups, 1)]
    c = Collector(args, token, streams, left_out)

    def handler(signum, frame):
        base.log(f"signal {signum}: stopping")
        c.stop = True
    for sname in ("SIGINT", "SIGTERM", "SIGBREAK"):
        if hasattr(signal, sname):
            signal.signal(getattr(signal, sname), handler)
    return c.run()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except BaseException as e:            # last line of defence: nothing unredacted reaches the console
        sys.stderr.write(base.REDACT("".join(traceback.format_exception(type(e), e, e.__traceback__))))
        sys.exit(1)
