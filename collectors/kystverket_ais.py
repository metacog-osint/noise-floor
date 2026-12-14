#!/usr/bin/env python3
"""kystverket_ais.py: capture Kystverket's open AIS feed (Norwegian Coastal Administration) for a few minutes.

Source: raw NMEA (IEC 62320-1) over TCP at 153.44.253.27:5631, no registration (registry row `kystverket-ais`, NLOD
2.0; credit "Contains data under the Norwegian licence for Open Government data (NLOD) distributed by Kystverket").
The feed sends sentences as its base stations hear them; this reads them for --minutes, decodes position reports
(collectors/ais_nmea.py) and writes compact rows for tools/sea_ais.py. The raw sentences are not kept.

Output: <out>/positions.jsonl.gz (one row per position: [mmsi, epoch s, lat, lon, sog, cog, heading, type or null])
and <out>/status.json (connection result, counts). A feed that does not answer leaves status "no connection"
after three failed attempts (about 90 s). Since at least 2026-10-28 the port has not answered (connection attempts
time out with no reply, from the project PC and from GitHub's runners); the same Kystverket data come through
collectors/barentswatch_ais.py, so the registry row records the port as closed to these clients.

    python collectors/kystverket_ais.py --minutes 10 --out data/sea/cap/kystverket
"""
import argparse
import gzip
import json
import os
import socket
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ais_nmea import Decoder, tag_time  # noqa: E402

HOST, PORT = "153.44.253.27", 5631


def capture(minutes, out, host=HOST, port=PORT, connect_timeout=20, clock=time.time):
    os.makedirs(out, exist_ok=True)
    end = clock() + minutes * 60
    st = {"feed": "kystverket", "status": "no connection", "connections": 0, "lines": 0, "positions": 0, "errors": []}
    dec = Decoder()
    with gzip.open(os.path.join(out, "positions.jsonl.gz"), "wt", encoding="utf-8") as f:
        while clock() < end:
            try:
                s = socket.create_connection((host, port), timeout=connect_timeout)
            except OSError as e:
                st["errors"].append(f"connect: {type(e).__name__}")
                if st["connections"] == 0 and len(st["errors"]) >= 3:
                    break                                      # three refusals in a row: the feed is not answering
                time.sleep(10)
                continue
            st["connections"] += 1
            s.settimeout(30)
            buf = b""
            try:
                while clock() < end:
                    chunk = s.recv(65536)
                    if not chunk:
                        break
                    buf += chunk
                    *lines, buf = buf.split(b"\n")
                    now = int(clock())
                    for raw in lines:
                        line = raw.decode("ascii", "replace")
                        st["lines"] += 1
                        row = dec.feed(line, tag_time(line) or now)
                        if row:
                            f.write(json.dumps(row, separators=(",", ":")) + "\n")
                            st["positions"] += 1
            except OSError as e:
                st["errors"].append(f"read: {type(e).__name__}")
            finally:
                s.close()
    st["status"] = "ok" if st["positions"] else ("connected, no positions" if st["connections"] else "no connection")
    st["errors"] = st["errors"][-10:]
    json.dump(st, open(os.path.join(out, "status.json"), "w", encoding="utf-8"), indent=1)
    print(f"kystverket: {st['status']}, {st['lines']} lines, {st['positions']} positions", file=sys.stderr)
    return st


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--minutes", type=float, default=10)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    capture(a.minutes, a.out)


if __name__ == "__main__":
    main()
