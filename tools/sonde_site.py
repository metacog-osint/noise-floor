#!/usr/bin/env python3
"""sonde_site.py: the weather balloon reading for the site, at deploy.

  python3 tools/sonde_site.py RELEASE_DIR [SITE]

Reads the newest USUAL_DAYS + 1 radiosonde day files (<day>.sonde.json, release sonde-data; tools/sonde_daily.py) in
RELEASE_DIR and writes SITE/data/sonde/reading.json for the balloons page: the newest day, site by site, beside each
site's own record over the days on file before it.

Per site and day: the flights heard, how many lost their GPS fix (jammed) and how many were spoofed, the lowest
onset height of a lost fix (from the sonde's own pressure where it has it), and each spoof point, named with the
same rule as the rest of the site (tools/area_names.py through board.Places), whether it sat on one of the same days'
aircraft spoofing clusters, and the minutes the balloon was there before the first aircraft (negative: after).

Usual: over the earlier days on file (up to USUAL_DAYS), the days the site was heard and the days it showed a lost
fix or spoofing. "Usual" here is that count, never a level or a threshold. A site not heard on a day has no flights:
that is no reading, not a clean one. Receiver data is never in the day files, so it is never here.
"""
import glob
import json
import os
import sys
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
USUAL_DAYS = 30
CREDIT = "Radiosonde data: SondeHub (sondehub.org) and its receiver operators, CC BY-SA 2.0"
LICENCE = "CC BY-SA 2.0; derived from SondeHub radiosonde telemetry"
AREA_ORDER = ["Baltic", "Central Europe", "Black Sea", "Russia", "Eastern Mediterranean", "Arabian Peninsula", "Red Sea",
              "Gulf", "Korea", "Southeast Asia", "Control"]


def day_files(release):
    """[(day, path)] of the radiosonde day files, oldest first."""
    out = []
    for p in glob.glob(os.path.join(release, "*.sonde.json")):
        day = os.path.basename(p)[:10]
        if len(day) == 10 and day[4] == "-" and day[7] == "-":
            out.append((day, p))
    return sorted(out)


def site_day(flights, where=None):
    """The flights of one site on one day -> its reading."""
    r = {"flights": len(flights), "jammed": 0, "spoofed": 0, "onset_km": None, "spoof": [], "unusable": 0}
    for f in flights:
        if f.get("class") == "unusable":
            r["unusable"] += 1
        if f.get("jammed"):
            r["jammed"] += 1
        if f.get("spoofed"):
            r["spoofed"] += 1
        for g in f.get("fix_loss") or []:
            if g.get("onset_alt_m") is not None:
                k = round(g["onset_alt_m"] / 1000, 1)
                r["onset_km"] = k if r["onset_km"] is None else min(r["onset_km"], k)
        for e in f.get("spoofing") or []:
            if e.get("type") != "spoofed":
                continue
            pts = [p for p in e.get("points") or [] if not p.get("held")]
            if not pts and e.get("false_at"):
                pts = [{"lat": e["false_at"][0], "lon": e["false_at"][1], "first": e.get("first"), "adsb": e.get("adsb")}]
            for p in pts:
                m = p.get("adsb") or {}
                r["spoof"].append({
                    "sounding": f.get("sounding"), "lat": p["lat"], "lon": p["lon"], "first": p.get("first"),
                    "where": where(p["lat"], p["lon"]) if where else None,
                    "km_from_last_fix": e.get("displacement_km"),
                    "gps_alt_m": p.get("gps_alt_m"), "pressure_alt_m": e.get("pressure_alt_m"), "temp_c": e.get("temp_c"),
                    "on_aircraft_cluster": bool(m.get("matched")), "cluster_km": m.get("dist_km"),
                    "lead_min": m.get("lead_min") if m.get("matched") else None})
    return r


def build(paths, where=None, now=None):
    """[(day, path)] oldest first -> the reading (dict)."""
    paths = paths[-(USUAL_DAYS + 1):]
    docs = [(d, json.load(open(p, encoding="utf-8"))) for d, p in paths]
    latest_day, latest = docs[-1]
    earlier = docs[:-1]
    sites = {s["id"]: dict(s) for _, doc in docs for s in doc.get("sites") or []}
    for s in latest.get("sites") or []:
        sites[s["id"]] = dict(s)            # the newest list wins
    try:                                    # the day files' site lists carry no country: the registry's
        reg = {s["id"]: s for s in json.load(open(os.path.join(ROOT, "registry", "sonde_sites.json"), encoding="utf-8"))["sites"]}
    except (OSError, ValueError, KeyError):
        reg = {}
    for sid, s in sites.items():
        s.setdefault("country", (reg.get(sid) or {}).get("country"))
    by = {}
    for day, doc in docs:
        for f in doc.get("flights") or []:
            by.setdefault((day, f.get("site")), []).append(f)
    rows = []
    for sid, s in sites.items():
        today = site_day(by.get((latest_day, sid), []), where)
        heard = [d for d, _ in earlier if by.get((d, sid))]
        bad = [d for d in heard if any(f.get("jammed") or f.get("spoofed") for f in by[(d, sid)])]
        sp = [d for d in heard if any(f.get("spoofed") for f in by[(d, sid)])]
        rows.append({"id": sid, "name": s.get("name"), "country": s.get("country"), "area": s.get("area"),
                     "role": s.get("role"), "today": today,
                     "usual": {"days": len(earlier), "heard": len(heard), "lost_or_spoofed": len(bad),
                               "spoofed": len(sp)}})
    order = {a: i for i, a in enumerate(AREA_ORDER)}
    rows.sort(key=lambda r: (order.get(r["area"], len(order)), -(r["today"]["spoofed"] + r["today"]["jammed"]),
                             r["name"] or ""))
    c = latest.get("counts") or {}
    return {"made": (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ"), "credit": CREDIT,
            "licence": LICENCE, "method": "tools/sonde_site.py; tools/sonde_daily.py; docs/validation/radiosonde.md",
            "day": latest_day, "partial": bool(latest.get("partial")), "through": latest.get("through"),
            "version": latest.get("version"), "usual_days": [d for d, _ in earlier],
            "counts": {"sites": len(sites), "sites_heard": sum(1 for r in rows if r["today"]["flights"]),
                       "flights": c.get("flights", sum(r["today"]["flights"] for r in rows)),
                       "jammed": sum(r["today"]["jammed"] for r in rows),
                       "spoofed": sum(r["today"]["spoofed"] for r in rows),
                       "spoof_points": sum(len(r["today"]["spoof"]) for r in rows),
                       "on_aircraft_cluster": sum(p["on_aircraft_cluster"] for r in rows for p in r["today"]["spoof"])},
            "problems": latest.get("problems") or [], "sites": rows}


def main():
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__)
    release = sys.argv[1]
    site = sys.argv[2] if len(sys.argv) == 3 else os.path.join(ROOT, "site")
    paths = day_files(release)
    if not paths:
        sys.exit("no radiosonde day files")
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    try:
        import h3
        from board import Places
        places = Places(site)

        def where(lat, lon):
            try:
                return places.where(lat, lon, [h3.latlng_to_cell(lat, lon, 2)], point=True)
            except Exception:
                return None
    except Exception:
        where = None
    out = os.path.join(site, "data", "sonde")
    os.makedirs(out, exist_ok=True)
    doc = build(paths, where)
    with open(os.path.join(out, "reading.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(doc, f, ensure_ascii=False, separators=(",", ":"))
    print(f"sonde reading {doc['day']}: {doc['counts']}")


if __name__ == "__main__":
    main()
