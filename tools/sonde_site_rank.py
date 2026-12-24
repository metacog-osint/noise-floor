#!/usr/bin/env python3
"""sonde_site_rank.py: rank radiosonde launch sites by what they would add where aircraft can't show GPS interference.

A weather balloon is most useful as a GPS-interference sensor where two things meet: interference is measured or
suspected nearby, and Noisefloor's aircraft see little of the sky there. This scores every upper-air station that is
launching, and says which ones SondeHub's volunteer receivers hear.

Inputs (each read once and cached in --cache):
  stations   NOAA IGRA2 station list (public domain): every upper-air station, with the last year it reported
  sites      SondeHub's launch-site list (api.v2.sondehub.org/sites; CC BY-SA 2.0)
  aircraft   Noisefloor's own <day>.parquet (H3 res-4 cells: aircraft, severe share) and <day>.spoof-targets.json
             for the 30 days to --end, from the pnt-data-YYYY-MM releases (ODbL)
  areas      registry/interference_areas.json: coarse boxes where interference is known or suspected
  heard      SondeHub flight summaries, one query a site for the 7 days to --end, for the sites that score (no polling)

Score, per station, 0 to 100 (all distances great-circle from the launch site):
  aircraft gap   1 minus the share of the H3 res-4 cells within 300 km where Noisefloor saw 3 or more aircraft, on the
                 average day. 1: no aircraft seen around the site; 0: aircraft over every cell.
  interference   the larger of
                   measured:  1 - d/700, d the distance to the nearest cell where Noisefloor measured interference on
                              3 or more of the 30 days (a day: severe GPS error in 10% or more of 5 or more aircraft,
                              or 3 or more spoofed aircraft really there), and
                   suspected: 0.7 x (1 - d/700), d the distance to the nearest area box (0 inside it).
                 700 km is about the radio horizon of a balloon at 30 km: past it a ground transmitter can't reach.
  value          100 x aircraft gap x interference.
  launching      the station reported to IGRA2 in the year of --end, or SondeHub heard it in the 7 days.
                 A station with neither is listed but not ranked.
  heard          flights SondeHub received from the site in the 7 days (0: not heard; a receiver would be needed).

  python tools/sonde_site_rank.py [--end YYYY-MM-DD] [--cache DIR] [--out site/data/sonde-sites.json]
                                  [--md docs/radiosonde-sites-table.md] [--no-heard]
"""
import argparse
import json
import math
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
REPO = "metacog-osint/noise-floor"
API = "https://api.v2.sondehub.org"
IGRA = "https://www.ncei.noaa.gov/data/integrated-global-radiosonde-archive/doc/igra2-station-list.txt"
# IGRA2 ids start with a FIPS 10-4 country code, which is not the ISO code (RS is Russia here, Serbia in ISO), so the
# page shows the name from NOAA's own list of those codes.
IGRA_COUNTRIES = "https://www.ncei.noaa.gov/data/integrated-global-radiosonde-archive/doc/igra2-country-list.txt"
PLAIN_NAMES = {"KN": "North Korea", "KS": "South Korea", "BF": "The Bahamas", "CF": "Republic of the Congo",
               "CG": "Democratic Republic of the Congo", "FM": "Micronesia"}
UA = "noisefloor/1.0 (+https://github.com/metacog-osint/noise-floor)"
VERSION = "sonde-sites-1.1"   # 1.1 (16 Dec 2026): a spoofed-aircraft cell needs 3+ days too
RADIUS_KM = 300          # aircraft coverage around a site
HORIZON_KM = 700         # radio horizon of a balloon at 30 km
SUSPECT_W = 0.7          # a suspected area weighs less than measured interference
MIN_AC, MIN_SHARE, MIN_DAYS = 5, 10.0, 3   # a cell with measured severe GPS error
COVERED_AC = 3           # a covered cell (tools/feeder_coverage.py uses the same 3)
DAYS = 30
HEARD_DAYS = 7
HEARD_MIN_VALUE = 20.0   # query SondeHub only for sites that score at least this
FIXES = {"43243": (14.92, 79.99)}   # IGRA2 lists Kavali (India) at 0.008 E under Burkina Faso's code
CREDIT = ("Stations: NOAA NCEI IGRA2 station list. Launch sites and flights heard: SondeHub (sondehub.org) and its "
          "receiver operators, CC BY-SA 2.0. Aircraft: Noisefloor from adsb.lol, ODbL 1.0.")


def km(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 12742.0 * math.asin(min(1.0, math.sqrt(a)))


def box_km(lat, lon, box):
    """Distance (km) from a point to a lat/lon box [south, west, north, east]; 0 inside."""
    s, w, n, e = box
    cl = min(max(lat, s), n)
    if w <= lon <= e:
        co = lon
    else:   # nearest edge in longitude, across the antimeridian too
        dw, de = (w - lon) % 360, (lon - e) % 360
        co = w if dw < de else e
    return 0.0 if (cl == lat and co == lon) else km(lat, lon, cl, co)


def parse_countries(text):
    """NOAA's IGRA2 country list -> {FIPS code: country name as written on the page}."""
    out = {ln[:2]: ln[3:].strip() for ln in text.splitlines() if len(ln) > 3 and ln[2] == " "}
    out.update({k: v for k, v in PLAIN_NAMES.items() if k in out})
    return out


def parse_igra(text):
    """IGRA2 station list -> {wmo id: station} for WMO-numbered stations (network letter M)."""
    out = {}
    for ln in text.splitlines():
        if len(ln) < 80 or ln[2] != "M":
            continue
        sid = ln[0:11]
        try:
            lat, lon = float(ln[12:20]), float(ln[21:30])
            first, last, nobs = int(ln[72:76]), int(ln[77:81]), int(ln[82:88])
        except ValueError:
            continue
        if lat < -90 or lon < -180:
            continue
        wmo = sid[-5:]
        lat, lon = FIXES.get(wmo, (lat, lon))
        out[wmo] = {"wmo": wmo, "igra": sid, "country": sid[:2], "lat": lat, "lon": lon,
                    "name": ln[41:71].strip().title(), "first_year": first, "last_year": last, "nobs": nobs}
    return out


def merge_sites(igra, sondehub):
    """Stations from IGRA2, joined to SondeHub's launch sites by WMO id; SondeHub-only official sites (positive ids)
    are added with no IGRA2 record."""
    st = {k: dict(v, sondehub=False) for k, v in igra.items()}
    for sid, s in sondehub.items():
        if not sid.isdigit():
            continue
        wmo = sid.zfill(5)
        lon, lat = (s.get("position") or [None, None])[:2]
        if wmo in st:
            st[wmo]["sondehub"] = True
            st[wmo]["sh_name"] = s.get("station_name")
            st[wmo]["types"] = s.get("rs_types") or []
        elif lat is not None:
            st[wmo] = {"wmo": wmo, "igra": None, "country": None, "lat": lat, "lon": lon,
                       "name": str(s.get("station_name") or wmo), "first_year": None, "last_year": None, "nobs": None,
                       "sondehub": True, "sh_name": s.get("station_name"), "types": s.get("rs_types") or []}
    return st


def cell_tables(days):
    """Per H3 res-4 cell over the days: days covered (3+ aircraft), and the cells with measured interference on
    MIN_DAYS or more days, a day counting when the cell had measured severe error or 3+ spoofed aircraft really were
    there. One day of spoofed aircraft is not enough: single clusters of 3-4 slow aircraft holding at approach height
    beside Bogota (17 Nov 2026) and Manila (18 Nov) were detector artefacts. days: list of (DataFrame-like rows,
    spoof-targets dict or None)."""
    covered, hot_days = {}, {}
    for rows, targets in days:
        today = set()
        for h, ac, sc in rows:
            if ac >= COVERED_AC:
                covered[h] = covered.get(h, 0) + 1
            if ac >= MIN_AC and sc >= MIN_SHARE:
                today.add(h)
        for c in (targets or {}).get("clusters") or []:
            for vc in c.get("victim_cells") or []:
                if len(vc) > 1 and vc[1] >= COVERED_AC:
                    today.add(vc[0])
        for h in today:
            hot_days[h] = hot_days.get(h, 0) + 1
    hot = {h for h, n in hot_days.items() if n >= MIN_DAYS}
    return covered, hot


def score_site(lat, lon, covered, hot_pts, areas, ndays, h3mod):
    """-> dict with gap, measured, suspected, interference, value and the nearest measured cell and area."""
    home = h3mod.latlng_to_cell(lat, lon, 4)
    k = int(RADIUS_KM / 19) + 1
    cells = [c for c in h3mod.grid_disk(home, k) if km(lat, lon, *h3mod.cell_to_latlng(c)) <= RADIUS_KM]
    cov = sum(covered.get(c, 0) for c in cells) / (len(cells) * ndays) if cells else 0.0
    gap = 1.0 - cov
    d_nf = min((km(lat, lon, a, b) for a, b in hot_pts), default=None)
    measured = max(0.0, 1 - d_nf / HORIZON_KM) if d_nf is not None else 0.0
    d_area, near = None, None
    for a in areas:
        d = box_km(lat, lon, a["box"])
        if d_area is None or d < d_area:
            d_area, near = d, a
    suspected = SUSPECT_W * max(0.0, 1 - d_area / HORIZON_KM) if d_area is not None else 0.0
    inter = max(measured, suspected)
    return {"aircraft_cover": round(cov, 3), "gap": round(gap, 3), "measured": round(measured, 3),
            "measured_km": None if d_nf is None else round(d_nf), "suspected": round(suspected, 3),
            "area": near["id"] if near and suspected > 0 else None,
            "area_km": None if d_area is None or suspected == 0 else round(d_area),
            "interference": round(inter, 3), "value": round(100 * gap * inter, 1)}


# ---------------------------------------------------------------- reading
def fetch(url, timeout=120):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = r.read()
    if body[:2] == b"\x1f\x8b":
        import gzip
        body = gzip.decompress(body)
    return body


def cached(cache, name, url, text=False):
    p = os.path.join(cache, name)
    if not os.path.exists(p):
        open(p, "wb").write(fetch(url))
    b = open(p, "rb").read()
    return b.decode("utf-8", "replace") if text else json.loads(b)


def release_file(cache, name):
    p = os.path.join(cache, name)
    if not os.path.exists(p):
        r = subprocess.run(["gh", "release", "download", f"pnt-data-{name[:7]}", "-R", REPO, "-p", name, "-D", cache,
                            "--clobber"], capture_output=True, text=True)
        if r.returncode:
            return None
    return p


def aircraft_days(cache, end):
    import pyarrow.parquet as pq
    out = []
    for i in range(DAYS):
        d = (end - timedelta(days=i)).isoformat()
        p = release_file(cache, f"{d}.parquet")
        if not p:
            continue
        t = pq.read_table(p, columns=["h3", "aircraft", "score"]).to_pydict()
        tp = release_file(cache, f"{d}.spoof-targets.json")
        out.append((list(zip(t["h3"], t["aircraft"], t["score"])), json.load(open(tp)) if tp else None))
    return out


def heard(cache, wmo, end, sleep=time.sleep):
    """Flights SondeHub received from a launch site in the HEARD_DAYS days to end (one summary query, cached)."""
    p = os.path.join(cache, f"heard-{end}-{wmo}.json")
    if not os.path.exists(p):
        t1 = datetime(end.year, end.month, end.day) + timedelta(days=1)
        q = urllib.parse.urlencode({"launchsite": wmo, "from": (t1 - timedelta(days=HEARD_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                                    "to": t1.strftime("%Y-%m-%dT%H:%M:%SZ"), "predictions_only": "false"})
        for i in range(4):
            try:
                doc = json.loads(fetch(f"{API}/sondes/summary?{q}") or b"{}")
                break
            except urllib.error.HTTPError as e:
                if e.code != 429 or i == 3:
                    raise
                sleep(30 * (i + 1))
        n = len((doc or {}).get("radiosondes") or {})
        json.dump({"flights": n}, open(p, "w"))
        sleep(12)        # SondeHub rate-limits by IP; a block lasts about 10 minutes
    return json.load(open(p))["flights"]


def main(argv=None):
    import h3
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--end", default=(date.today() - timedelta(days=2)).isoformat())
    ap.add_argument("--cache", default=os.path.join(ROOT, "data", "sonde_rank_cache"))
    ap.add_argument("--out", default=os.path.join(ROOT, "site", "data", "sonde-sites.json"))
    ap.add_argument("--md", default=None, help="also write a markdown table of the ranked sites")
    ap.add_argument("--no-heard", action="store_true", help="skip the SondeHub query (heard left unknown)")
    a = ap.parse_args(argv)
    end = date.fromisoformat(a.end)
    os.makedirs(a.cache, exist_ok=True)
    igra = parse_igra(cached(a.cache, "igra2-station-list.txt", IGRA, text=True))
    sh = cached(a.cache, "sondehub-sites.json", f"{API}/sites")
    st = merge_sites(igra, sh)
    countries = parse_countries(cached(a.cache, "igra2-country-list.txt", IGRA_COUNTRIES, text=True))
    for s in st.values():
        s["country_name"] = countries.get(s["country"]) if s["country"] else None
    areas = json.load(open(os.path.join(ROOT, "registry", "interference_areas.json"), encoding="utf-8"))["areas"]
    days = aircraft_days(a.cache, end)
    if not days:
        sys.exit("no aircraft days read")
    covered, hot = cell_tables(days)
    hot_pts = [h3.cell_to_latlng(c) for c in hot]
    print(f"{len(st)} stations; {len(days)} aircraft days; {len(hot)} cells with measured interference", flush=True)
    rows = []
    for s in st.values():
        r = dict(s)
        r.update(score_site(s["lat"], s["lon"], covered, hot_pts, areas, len(days), h3))
        rows.append(r)
    for r in rows:
        r["heard"] = None
        if not r["sondehub"]:
            r["heard"] = 0 if not a.no_heard else None   # SondeHub doesn't list the site, so files no flight under it
        elif not a.no_heard and r["value"] >= HEARD_MIN_VALUE:
            r["heard"] = heard(a.cache, next(k for k in sh if k.isdigit() and k.zfill(5) == r["wmo"]), end)
        r["launching"] = bool(r["last_year"] and r["last_year"] >= end.year) or bool(r["heard"])
    ranked = sorted((r for r in rows if r["launching"] and r["value"] > 0), key=lambda r: (-r["value"], -r["measured"], r["wmo"]))
    for i, r in enumerate(ranked, 1):
        r["rank"] = i
    feats = []
    for r in sorted(rows, key=lambda r: -r["value"]):
        if r["value"] <= 0:
            continue
        props = {k: r.get(k) for k in ("rank", "wmo", "name", "country", "country_name", "value", "gap", "aircraft_cover", "interference",
                                       "measured", "measured_km", "suspected", "area", "area_km", "launching",
                                       "last_year", "heard")}
        props["heard_by_sondehub"] = None if r["heard"] is None else r["heard"] > 0
        feats.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [round(r["lon"], 4), round(r["lat"], 4)]},
                      "properties": props})
    doc = {"type": "FeatureCollection", "version": VERSION, "made": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "aircraft_days": [days and (end - timedelta(days=DAYS - 1)).isoformat(), end.isoformat()],
           "heard_days": [(end - timedelta(days=HEARD_DAYS - 1)).isoformat(), end.isoformat()],
           "method": "tools/sonde_site_rank.py; docs/radiosonde-sites.md", "credit": CREDIT,
           "licence": "CC BY-SA 2.0 (it carries SondeHub-derived fields)",
           "fields": {"value": "0-100: aircraft gap x interference", "country": "FIPS 10-4 code from the IGRA2 id",
                      "country_name": "that code's name in NOAA's IGRA2 country list", "gap": "1 - aircraft_cover",
                      "aircraft_cover": "share of H3 res-4 cells within 300 km with 3+ aircraft, average day",
                      "interference": "max(measured, suspected)", "measured": "1 - km/700 to the nearest cell where "
                      "Noisefloor measured interference in the 30 days", "suspected": "0.7 x (1 - km/700) to the "
                      "nearest area in registry/interference_areas.json", "launching": "reported to IGRA2 this year, "
                      "or heard by SondeHub in the 7 days", "heard": "flights SondeHub received in the 7 days (null: "
                      "not queried)", "rank": "among launching sites; null when not launching"},
           "areas": [{"id": x["id"], "name": x["name"], "box": x["box"]} for x in areas],
           "features": feats}
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    open(a.out, "w", encoding="utf-8", newline="\n").write(json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n")
    print(f"wrote {a.out}: {len(feats)} sites scored, {len(ranked)} ranked")
    if a.md:
        lines = ["| Rank | Station | WMO | Value | Aircraft gap | Interference | Nearest | SondeHub, 7 days |",
                 "|---|---|---|---|---|---|---|---|"]
        for r in ranked[:40]:
            near = (f"measured {r['measured_km']} km" if r["measured"] >= r["suspected"] else
                    f"{r['area']} {r['area_km']} km")
            hd = "not queried" if r["heard"] is None else (f"{r['heard']} flights" if r["heard"] else "**not heard**")
            lines.append(f"| {r['rank']} | {r['name']} ({r['country_name'] or r['country'] or ''}) | {r['wmo']} | {r['value']} | {r['gap']} | "
                         f"{r['interference']} | {near} | {hd} |")
        open(a.md, "w", encoding="utf-8", newline="\n").write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
