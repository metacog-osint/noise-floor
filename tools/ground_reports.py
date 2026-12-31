#!/usr/bin/env python3
"""ground_reports.py: dated press and company reports of GPS interference on the ground, as test dates.

  python tools/ground_reports.py check                 # check registry/events/ground_reports.json
  python tools/ground_reports.py records --out FILE    # one record per report, in the fields the ground sources share
  python tools/ground_reports.py dates                 # the dates to test other sources against

The reports say that people, drivers or a regulator noticed an effect at a place and time. They are not measurements by
Noisefloor, so a record's state is always `reported`, its value is empty, and nothing that grades events reads the file.
A report is used to choose days on which to test a ground-level source, and to describe what was said in public.
"""
import argparse
import json
import os
import re
import sys
from datetime import date

import h3

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILE = os.path.join(ROOT, "registry", "events", "ground_reports.json")
RES = 4
EFFECTS = {"false position", "loss of position", "unspecified"}
FIELDS = {"id", "kind", "published", "event_from", "event_to", "date_basis", "countries", "place", "point", "effect",
          "what", "sources", "checked"}


def load(path=FILE):
    with open(path, encoding="utf-8") as f:
        return json.load(f)["reports"]


def problems(reports):
    """Every fault found in the list, as plain sentences. An empty list means the file is sound."""
    out, seen = [], set()
    for r in reports:
        i = r.get("id", "?")
        if set(r) != FIELDS:
            out.append(f"{i}: fields differ from the fixed list")
            continue
        if i in seen or not re.fullmatch(r"\d{4}-\d\d-\d\d-[a-z0-9-]+", i):
            out.append(f"{i}: the id is repeated or badly formed")
        seen.add(i)
        if r["kind"] != "report":
            out.append(f"{i}: kind must be 'report'")
        try:
            pub, to, chk = (date.fromisoformat(r[k]) for k in ("published", "event_to", "checked"))
            frm = date.fromisoformat(r["event_from"]) if r["event_from"] else None
            if to > pub or (frm and frm > to) or chk < pub:
                out.append(f"{i}: the dates are out of order")
        except (TypeError, ValueError):
            out.append(f"{i}: a date is missing or badly formed")
        if r["effect"] not in EFFECTS:
            out.append(f"{i}: unknown effect")
        if not r["sources"] or any(not s.get("publisher") or not str(s.get("url", "")).startswith("https://")
                                   for s in r["sources"]):
            out.append(f"{i}: every report needs a publisher and an https address")
        if not r["countries"] or any(not re.fullmatch(r"[A-Z]{2}", c) for c in r["countries"]):
            out.append(f"{i}: countries must be two-letter codes")
        p = r["point"]
        if p is not None and not (isinstance(p, list) and len(p) == 2 and -90 <= p[0] <= 90 and -180 <= p[1] <= 180):
            out.append(f"{i}: the point must be [lat, lon] or empty")
        if len(r["what"]) < 40 or len(r["date_basis"]) < 40:
            out.append(f"{i}: the summary and the date basis must be full sentences")
    return out


def records(reports):
    out = []
    for r in sorted(reports, key=lambda r: r["id"]):
        cell = h3.latlng_to_cell(r["point"][0], r["point"][1], RES) if r["point"] else None
        out.append({"source": f"report:{r['id']}", "cell": cell, "place": r["place"],
                    "time": f"{r['event_from'] or ''}/{r['event_to']}", "measure": "report_of_" + r["effect"].replace(" ", "_"),
                    "value": None, "normal": None, "devices": None, "state": "reported", "reason": r["what"],
                    "rule": None, "licence": "Reported by " + "; ".join(f"{s['publisher']} ({s['url']})" for s in r["sources"])})
    return out


def test_dates(reports):
    """[(id, first day, last day, place)] for reports whose days are bounded on both sides."""
    return [(r["id"], r["event_from"], r["event_to"], r["place"]) for r in sorted(reports, key=lambda r: r["id"])
            if r["event_from"]]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check")
    sub.add_parser("dates")
    a = sub.add_parser("records")
    a.add_argument("--out", required=True)
    o = ap.parse_args(argv)
    reports = load()
    bad = problems(reports)
    for b in bad:
        print(b, file=sys.stderr)
    if bad:
        return 1
    if o.cmd == "check":
        print(f"{len(reports)} reports, no faults")
    elif o.cmd == "dates":
        for row in test_dates(reports):
            print("  ".join(row))
    else:
        os.makedirs(os.path.dirname(os.path.abspath(o.out)), exist_ok=True)
        with open(o.out, "w", encoding="utf-8", newline="\n") as f:
            for rec in records(reports):
                f.write(json.dumps(rec, ensure_ascii=False, separators=(",", ":")) + "\n")
        print(f"{len(reports)} records")
    return 0


if __name__ == "__main__":
    sys.exit(main())
