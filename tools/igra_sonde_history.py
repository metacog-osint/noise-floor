#!/usr/bin/env python3
"""igra_sonde_history.py: which radiosonde each IGRA2 station flew, and when it changed, from NOAA NCEI's own file ->
registry/igra_sonde_history.json.

NCEI keeps the two-digit radiosonde code (WMO Common Code Table C-2, once table 3685) that each sounding's TEMP
message carried, as periods of unbroken use per station: history/wmo-sonde-history.txt, 2000 to 31 Dec 2025. Two uses:

  1. How a station finds its winds, where its soundings' own BUFR messages don't say (registry/igra_windfinding.json).
     A sonde model built for GNSS winds means gnss; a ground radar named in the code (AVK, MARL-A, Vektor-M) means
     radar. This is inferred from the model, not reported.
  2. When a station changed sonde. A change can move the lost-wind share by itself: an RS41 whose pressure is derived
     from GPS height stops reporting altogether when GPS fails (a short sounding), while an RS41 with its own
     pressure sensor keeps reporting temperature without winds (lost winds). docs/validation/igra-wind-loss.md.

Reading a station's record, from SINCE:
  - Two-digit codes were reused: a code means its new sonde from the date the new one was assigned.
  - Codes that name no sonde (SILENT: 0, 1, 9, 90, 91, 92, 96, -1 and the non-sonde codes) are skipped.
  - The 00 and 12 UTC launches are read apart, because a station can fly one variant at each (Legionowo in 2025).
    Other launch hours count with the nearer of the two (06 with 12, 18 with the next 00).
  - Runs of one code are joined; a run shorter than MIN_RUN_DAYS is dropped as a trial, a mix or an error, shortest
    first. The last run before the file ends needs only MIN_LAST_DAYS, since it is cut off.
  - A change is dated by the first day of the new run. The same change at both hours within SAME_CHANGE_DAYS is one.
  - Wind finding: over the last WINDOW_DAYS of the station's readable record, one family must hold at least MIN_SHARE
    of the days, and the record must run to USE_FROM or later. Polus-MRZ-N1 (code 19) is no evidence either way: it
    flies at stations that report satellite tracking and at stations that also fly radar sondes.

  python tools/igra_sonde_history.py [--history FILE] [--summary data/igra/summary.json] [--out FILE]
  python tools/igra_sonde_history.py --by-sonde data/igra/stations [--only PLM00012374,...] [--history FILE]

--by-sonde writes nothing: it prints, from tools/igra.py's per-sounding files, how many soundings flown on each sonde
type lost their winds and how many ended under CUT_KM, over all stations or, with --only, by station, half year and
launch hour.

Without --history the file is fetched into data/igra_cache/history/. Source: NOAA NCEI, Integrated Global Radiosonde
Archive (IGRA) v2, US Government work, public domain. NCEI has not checked the codes ("no attempt has been made to
check the supplied codes for accuracy"). Standard library only.
"""
import argparse
import json
import os
import sys
import urllib.request
from datetime import date, datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
URL = "https://www.ncei.noaa.gov/pub/data/igra/history/wmo-sonde-history.txt"
UA = "noisefloor-igra/1.0 (+https://github.com/metacog-osint/noise-floor)"
VERSION = "igra-sonde-history-1"
CREDIT = "NOAA NCEI, Integrated Global Radiosonde Archive (IGRA) v2, station history; processed by Noisefloor"
LICENCE = "Public domain (US Government work, NOAA NCEI)"
SINCE = date(2018, 1, 1)
MIN_RUN_DAYS = 90
MIN_LAST_DAYS = 10
SAME_CHANGE_DAYS = 30
WINDOW_DAYS = 365
MIN_SHARE = 0.8
USE_FROM = date(2024, 1, 1)
CUT_KM = 22

SILENT = {-1, 0, 1, 3, 5, 6, 7, 9, 90, 91, 92, 96}
# code -> (assigned to this sonde from, label, family: how the model finds winds)
# Labels shortened from WMO Common Code Table C-2 (github.com/wmo-im/CCT).
TYPES = {
    14: ("2011-11-03", "Vaisala RS92 (MW41)", "gnss"), 17: ("2012-05-02", "Graw DFM-09", "gnss"),
    19: ("2019-05-15", "Polus-MRZ-N1", None), 21: ("2015-05-06", "Jin Yang 1524LA", None),
    23: ("2011-11-03", "Vaisala RS41 with its own pressure sensor (MW41)", "gnss"),
    24: ("2011-11-03", "Vaisala RS41 with its own pressure sensor (AUTOSONDE)", "gnss"),
    25: ("2011-11-03", "Vaisala RS41 with its own pressure sensor (MW32)", "gnss"),
    27: (None, "AVK radar, MRZ sonde", "radar"), 28: ("2011-09-15", "AVK radar, AK2-02 sonde", "radar"),
    29: ("2011-09-15", "MARL-A or Vektor-M radar, AK2-02 sonde", "radar"),
    35: ("2014-05-07", "Meisei iMS-100", "gnss"), 38: ("2022-03-21", "Weathex WxR-301D", "gnss"),
    41: ("2011-11-03", "Vaisala RS41 with pressure from GPS (MW41)", "gnss"),
    42: ("2011-11-03", "Vaisala RS41 with pressure from GPS (AUTOSONDE)", "gnss"),
    45: ("2014-05-07", "Beijing Changfeng CF-06", None), 50: ("2016-11-02", "Meteolabor SRS-C50", "gnss"),
    53: ("2015-05-06", "AVK radar, I-2012 sonde", "radar"), 54: ("2019-05-15", "Graw DFM-17", "gnss"),
    57: (None, "Modem M2K2-DC", "gnss"), 58: (None, "AVK radar, BAR sonde", "radar"),
    60: ("2015-05-06", "MARL-A or Vektor-M radar, I-2012 sonde", "radar"),
    62: ("2015-05-06", "MARL-A or Vektor-M radar, MRZ-3MK sonde", "radar"),
    63: ("2018-11-07", "Modem M20", "gnss"), 65: ("2022-05-15", "Meteosis MTS-01", "gnss"),
    68: (None, "AVK radar, RZM-2 sonde", "radar"), 69: (None, "MARL-A or Vektor-M radar, RZM-2 sonde", "radar"),
    75: (None, "AVK radar, MRZ-ARMA sonde", "radar"), 77: ("2010-03-15", "Modem M10", "gnss"),
    80: (None, "Vaisala RS92 (DigiCORA III)", "gnss"), 84: ("2019-11-06", "iMet-54", "gnss"),
    88: (None, "MARL-A or Vektor-M radar, MRZ sonde", "radar"),
    89: (None, "MARL-A or Vektor-M radar, BAR sonde", "radar"),
}
GPS_PRESSURE = {41, 42}      # RS41 variants whose report ends when GPS fails

NOTE = ("inferred: gnss or radar, from the sonde model the station flew over its last %d days on file; null where the "
        "codes don't settle it. changes: the first day of each new sonde, for the 00 and 12 UTC launches (hours: the "
        "launches it holds for). gps_pressure types: the RS41 variants that take pressure from GPS height, whose "
        "reports end when GPS fails instead of going on without winds." % WINDOW_DAYS)
LIMITS = [
    "The file ends on 31 Dec 2025: a change of sonde after that is not here.",
    "The codes are as each station sent them and NCEI has not checked them. Runs under %d days are left out (%d days "
    "for the last run on file)." % (MIN_RUN_DAYS, MIN_LAST_DAYS),
    "Some stations began sending the code for a new sonde before or after the code was officially assigned.",
    "Polus-MRZ-N1 does not tell satellite from radar tracking, so it settles nothing on its own.",
]


def slot(d, hour):
    """Half-days since 1 Jan 1970: the nearer of 00 and 12 UTC (06 counts as 12, 18 as the next 00)."""
    return (d - date(1970, 1, 1)).days * 2 + (hour + 6) // 12


def slot_day(s):
    return date(1970, 1, 1) + timedelta(days=s // 2)


def parse(lines, want):
    """{station: [(first slot, last slot, code)]} from wmo-sonde-history.txt, for the stations wanted, from SINCE."""
    out = {}
    first = slot(SINCE, 0)
    for line in lines:
        sid = line[:11]
        if sid not in want:
            continue
        p = line[11:].split()
        if len(p) != 9:
            continue
        b, e = slot(date(*map(int, p[:3])), int(p[3])), slot(date(*map(int, p[4:7])), int(p[7]))
        if e >= first:
            out.setdefault(sid, []).append((max(b, first), e, int(p[8])))
    return out


def at_hour(records, half):
    """The records that hold at 00 (half 0) or 12 UTC (half 1), cut to that hour's launches, silent codes left out."""
    out = []
    for b, e, code in sorted(records):
        if code in SILENT:
            continue
        b, e = b + (b % 2 != half), e - (e % 2 != half)
        if b <= e:
            out.append([b, e, code])
    return out


def join(runs):
    out = []
    for b, e, code in runs:
        if out and out[-1][2] == code:
            out[-1][1] = max(out[-1][1], e)
        else:
            out.append([b, e, code])
    return out


def length(run):
    return (run[1] - run[0]) // 2 + 1


def smooth(runs, end):
    """Join runs of one code and drop the short ones, shortest first. A run reaching the file's last month is cut off
    by the file, so it needs only MIN_LAST_DAYS."""
    runs = join(runs)
    while runs:
        short = [(length(r), i) for i, r in enumerate(runs)
                 if length(r) < (MIN_LAST_DAYS if i == len(runs) - 1 and end - r[1] <= 62 else MIN_RUN_DAYS)]
        if not short:
            return runs
        i = min(short)[1]
        runs = join(runs[:i] + runs[i + 1:])
    return runs


def changes(by_hour):
    """Changes of sonde over both launch hours, one row for the same change within SAME_CHANGE_DAYS."""
    out = []
    for hour, runs in by_hour.items():
        for a, b in zip(runs, runs[1:]):
            out.append({"slot": b[0], "from": a[2], "to": b[2], "hours": [hour]})
    out.sort(key=lambda c: c["slot"])
    rows = []
    for c in out:
        twin = next((r for r in rows if (r["from"], r["to"]) == (c["from"], c["to"]) and c["hours"][0] not in r["hours"]
                     and (c["slot"] - r["slot"]) // 2 <= SAME_CHANGE_DAYS), None)
        if twin:
            twin["hours"] += c["hours"]
        else:
            rows.append(c)
    return [{"date": slot_day(c["slot"]).isoformat(), "from": c["from"], "to": c["to"], "hours": sorted(c["hours"])}
            for c in rows]


def infer(records):
    """(family or None, {"from", "to", "days": {code: days}}) over the last WINDOW_DAYS of the readable record."""
    runs = [r for r in records if r[2] not in SILENT]
    if not runs:
        return None, None
    end = max(r[1] for r in runs)
    start = end - 2 * WINDOW_DAYS + 1
    n, fam = {}, {}
    for b, e, code in runs:
        k = e - max(b, start) + 1
        if k > 0:
            n[code] = n.get(code, 0) + k
    for code, k in n.items():
        f = TYPES[code][2] if code in TYPES else None
        fam[f] = fam.get(f, 0) + k
    best = max((f for f in fam if f), key=lambda f: fam[f], default=None)
    ok = best and fam[best] >= MIN_SHARE * sum(fam.values()) and slot_day(end) >= USE_FROM
    first = min(max(b, start) for b, e, code in runs if e >= start)
    return best if ok else None, {"from": slot_day(first).isoformat(), "to": slot_day(end).isoformat(),
                                  "days": {str(c): -(-k // 2) for c, k in sorted(n.items())}}


def build(stations, records):
    rows, seen = [], set()
    end = max((r[1] for rs in records.values() for r in rs), default=0)
    for s in stations:
        rs = records.get(s["id"], [])
        by_hour = {h: smooth(at_hour(rs, half), end) for h, half in (("00", 0), ("12", 1))}
        family, window = infer(rs)
        ch = changes(by_hour)
        last = {h: r[-1][2] for h, r in by_hour.items() if r}
        seen |= {c["from"] for c in ch} | {c["to"] for c in ch} | set(last.values())
        seen |= {int(c) for c in (window or {"days": {}})["days"]}
        rows.append({"igra": s["id"], "name": s["name"], "inferred": family, "window": window,
                     "last": last or None, "changes": ch})
    return rows, sorted(seen), slot_day(end).isoformat() if end else None


def document(stations, records, made=None):
    rows, seen, through = build(stations, records)
    n = {}
    for r in rows:
        n[r["inferred"] or "not settled"] = n.get(r["inferred"] or "not settled", 0) + 1
    return {"version": VERSION, "made": made or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "source": URL, "credit": CREDIT, "licence": LICENCE, "since": SINCE.isoformat(), "through": through,
            "method": "tools/igra_sonde_history.py; docs/validation/igra-wind-loss.md", "note": NOTE, "limits": LIMITS,
            "types": {str(c): {"label": TYPES[c][1] if c in TYPES else f"WMO code {c}",
                               "family": TYPES[c][2] if c in TYPES else None, "gps_pressure": c in GPS_PRESSURE}
                      for c in seen},
            "counts": dict(sorted(n.items())), "stations": rows}


def sounding_types(soundings, records):
    """Each sounding with the one code on file for its time (None: none, or more than one)."""
    i, records = 0, sorted(records)
    for x in soundings:
        t = slot(date.fromisoformat(x["t"][:10]), int(x["t"][11:13]))
        while i < len(records) and records[i][1] < t:
            i += 1
        codes = {r[2] for r in records[i:i + 4] if r[0] <= t <= r[1]}
        yield x, codes.pop() if len(codes) == 1 else None


def by_sonde(folder, records, only=None):
    """{key: [soundings, lost winds, ended under CUT_KM without losing winds]}; key is the code, or with only
    (station, half year, hour, code)."""
    out = {}
    for sid in sorted(only or records):
        with open(os.path.join(folder, f"{sid}.json"), encoding="utf-8") as f:
            soundings = [x for x in json.load(f)["soundings"] if not x.get("low")]
        for x, code in sounding_types(soundings, records.get(sid, [])):
            half = f"{x['t'][:4]} {'Jan-Jun' if x['t'][5:7] < '07' else 'Jul-Dec'}"
            c = out.setdefault((sid, half, x["t"][11:13], code) if only else code, [0, 0, 0])
            c[0] += 1
            c[1] += bool(x["lost"])
            c[2] += not x["lost"] and x["tt"] < CUT_KM * 1000
    return out


def fetch(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    req = urllib.request.Request(URL, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=180) as r, open(path + ".part", "wb") as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)
    os.replace(path + ".part", path)
    return path


def write(path, doc):
    """JSON with one station a line, so a change to a station is one line in a diff."""
    head = {k: v for k, v in doc.items() if k != "stations"}
    body = json.dumps(head, indent=1, ensure_ascii=False)[:-2]
    lines = ",\n".join("  " + json.dumps(s, ensure_ascii=False) for s in doc["stations"])
    with open(path + ".part", "w", encoding="utf-8", newline="\n") as f:
        f.write(f'{body},\n "stations": [\n{lines}\n ]\n}}\n')
    os.replace(path + ".part", path)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--history", help="a saved wmo-sonde-history.txt (default: fetch it)")
    ap.add_argument("--summary", default=os.path.join(ROOT, "data", "igra", "summary.json"))
    ap.add_argument("--by-sonde", metavar="DIR", help="print lost winds by sonde type from tools/igra.py's station files")
    ap.add_argument("--only", help="with --by-sonde: IGRA2 ids, for a table by half year and launch hour")
    ap.add_argument("--out", default=os.path.join(ROOT, "registry", "igra_sonde_history.json"))
    a = ap.parse_args(argv)
    with open(a.summary, encoding="utf-8") as f:
        stations = json.load(f)["stations"]
    path = a.history or fetch(os.path.join(ROOT, "data", "igra_cache", "history", "wmo-sonde-history.txt"))
    with open(path, encoding="ascii", errors="replace") as f:
        records = parse(f, {s["id"] for s in stations})
    if a.by_sonde:
        for k, (n, lost, cut) in sorted(by_sonde(a.by_sonde, records, a.only and a.only.split(",")).items(), key=str):
            code = k[-1] if isinstance(k, tuple) else k
            print(*(k[:-1] if isinstance(k, tuple) else ()), code, TYPES.get(code, ("", ""))[1], f"n={n}",
                  f"lost={lost} ({lost / n:.1%})", f"under {CUT_KM} km={cut} ({cut / n:.1%})", sep="  ")
        return 0
    doc = document(stations, records)
    write(a.out, doc)
    print(f"wrote {a.out}: {len(stations)} stations, {doc['counts']}, "
          f"{sum(len(s['changes']) for s in doc['stations'])} changes, to {doc['through']}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
