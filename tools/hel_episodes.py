#!/usr/bin/env python3
"""hel_episodes.py: the Hel Peninsula Observatory's 2025 episodes of weak GPS signal, as records.

  python tools/hel_episodes.py records --csv epizody_2025_v2.csv --out FILE

The dataset (Przyborski, 2026, doi:10.5281/zenodo.22092085, CC BY 4.0) lists 229 episodes in 2025 when the GPS L1 signal
level at one or both of the observatory's two receivers fell well below the same satellites' level on nearby days. The
station is on the Polish Baltic coast at 54.6034 N, 18.8136 E. The authors state that the list "is not a list of
confirmed interference events": signal dips there follow a strong seasonal cycle that fits radio ducting over the sea.
So every record's state is `candidate`, and a record never counts as interference alone.

The file's times are GPS time, which was 18 seconds ahead of UTC in 2025; records are in UTC. `devices` is 2 when both
receivers have an episode that overlaps in time, and 1 otherwise. An episode that ends before it starts ran past
midnight.
"""
import argparse
import csv
import json
import os
import sys
from datetime import datetime, timedelta, timezone

import h3

LAT, LON, RES, YEAR, GPS_AHEAD_S = 54.6034, 18.8136, 4, 2025, 18
CREDIT = ("Episodes: Przyborski, M. (2026), Derived GNSS interference datasets from the Hel Peninsula Observatory, 2025, "
          "Zenodo, doi:10.5281/zenodo.22092085, CC BY 4.0. Institute of Geophysics, Polish Academy of Sciences.")


def parse(rows):
    """[(station, start, end, lowest dB, median dB)] with UTC datetimes. A row that cannot be read raises ValueError."""
    out = []
    for r in rows:
        day = datetime(YEAR, 1, 1, tzinfo=timezone.utc) + timedelta(days=int(r["doy"]) - 1)
        (h1, m1), (h2, m2) = (map(int, r[k].split(":")) for k in ("start", "end"))
        start = day + timedelta(hours=h1, minutes=m1, seconds=-GPS_AHEAD_S)
        end = day + timedelta(hours=h2, minutes=m2, seconds=-GPS_AHEAD_S)
        if end < start:
            end += timedelta(days=1)
        out.append((r["station"], start, end, float(r["depth_min_db"]), float(r["depth_median_db"])))
    return out


def records(episodes):
    cell = h3.latlng_to_cell(LAT, LON, RES)
    out = []
    for st, start, end, low, mid in sorted(episodes, key=lambda e: (e[1], e[0])):
        both = any(o[0] != st and o[1] <= end and start <= o[2] for o in episodes)
        out.append({"source": "ground:hel-peninsula", "cell": cell, "place": "Hel Peninsula Observatory, Poland",
                    "station": st, "time": start.strftime("%Y-%m-%dT%H:%M:%SZ"), "end": end.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "measure": "gps_l1_signal_dip_db", "value": low, "normal": 0, "devices": 2 if both else 1,
                    "state": "candidate", "reason": "natural_seasonal_dips_occur_here", "rule": "source's own, 3.5 sigma",
                    "licence": CREDIT})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("records")
    a.add_argument("--csv", required=True)
    a.add_argument("--out", required=True)
    o = ap.parse_args(argv)
    with open(o.csv, encoding="utf-8", newline="") as f:
        recs = records(parse(csv.DictReader(f)))
    os.makedirs(os.path.dirname(os.path.abspath(o.out)), exist_ok=True)
    with open(o.out, "w", encoding="utf-8", newline="\n") as f:
        for r in recs:
            f.write(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n")
    print(f"{len(recs)} records, {sum(r['devices'] == 2 for r in recs)} seen by both receivers")
    return 0


if __name__ == "__main__":
    sys.exit(main())
