#!/usr/bin/env python3
"""igra_aircraft.py: the radiosonde lost-or-cut share beside GPS error in aircraft near each station (a check, by hand).

  python tools/igra_aircraft.py MAPS [--summary data/igra/igra-summary.json] [--year 2026] [--km 250]

MAPS holds Noisefloor day files (<day>.map.json, releases pnt-data-YYYY-MM; derived from adsb.lol, ODbL 1.0). For each
station with a lost-or-cut share (tools/igra.py) and MIN_N soundings in the year, it prints the rise (the year's share
less the station's 2018-2021 share) and the share of aircraft with severe GPS error (bad_live, worse than 93 m) in the
cells centred within --km of the station, over the days in MAPS; then Spearman's rank correlation of the two. The two
records share no instrument: one is the balloon's receiver, the other the aircraft's own. Writes nothing. Needs h3.
"""
import argparse
import json
import math
import os
import sys

MIN_N = 50              # soundings in the year
MIN_AIRCRAFT = 500      # aircraft-cells near the station, over the days read


def rises(pub, year):
    """{station id: (name, lat, lon, soundings, share, rise)} for the year."""
    out = {}
    for s in pub["stations"]:
        base = s["baseline"].get("share_affected")
        ms = [m for m in s["months"] if m["month"][:4] == str(year) and m.get("cut") is not None]
        n = sum(m["n_all"] for m in ms)
        if base is None or n < MIN_N:
            continue
        share = sum(m["lost"] + m["cut"] for m in ms) / n
        out[s["id"]] = (s["name"], s["lat"], s["lon"], n, share, share - base)
    return out


def near(la, lo, lat, lon, km):
    """Within km on a sphere?"""
    a, b = math.radians(la), math.radians(lat)
    h = math.sin((b - a) / 2) ** 2 + math.cos(a) * math.cos(b) * math.sin(math.radians(lon - lo) / 2) ** 2
    return 2 * 6371.0 * math.asin(min(1.0, math.sqrt(h))) <= km


def aircraft(maps, stations, km, centre):
    """{station id: [aircraft, with severe error]} summed over the day files; centre(cell) -> (lat, lon)."""
    out = {i: [0, 0] for i in stations}
    cells = {}          # cell -> the stations it is near
    for d in maps:
        ic, ia, ib = (d["cols"].index(c) for c in ("h3", "aircraft", "bad_live"))
        for c in d["cells"]:
            if c[ic] not in cells:
                la, lo = centre(c[ic])
                cells[c[ic]] = [i for i, s in stations.items() if abs(la - s[1]) * 111 <= km + 1 and near(la, lo, s[1], s[2], km)]
            for i in cells[c[ic]]:
                out[i][0] += c[ia]
                out[i][1] += c[ib]
    return out


def ranks(v):
    """Ranks from 1, ties averaged."""
    order, out, i = sorted(range(len(v)), key=lambda k: v[k]), [0.0] * len(v), 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and v[order[j + 1]] == v[order[i]]:
            j += 1
        for k in order[i:j + 1]:
            out[k] = (i + j) / 2 + 1
        i = j + 1
    return out


def spearman(x, y):
    a, b = ranks(x), ranks(y)
    ma, mb = sum(a) / len(a), sum(b) / len(b)
    cov = sum((p - ma) * (q - mb) for p, q in zip(a, b))
    return cov / math.sqrt(sum((p - ma) ** 2 for p in a) * sum((q - mb) ** 2 for q in b))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("maps")
    ap.add_argument("--summary", default=os.path.join("data", "igra", "igra-summary.json"))
    ap.add_argument("--year", type=int, default=2026)
    ap.add_argument("--km", type=float, default=250.0)
    a = ap.parse_args(argv)
    import h3
    with open(a.summary, encoding="utf-8") as f:
        st = rises(json.load(f), a.year)
    files = sorted(x for x in os.listdir(a.maps) if x.endswith(".map.json"))

    def read():
        for x in files:
            with open(os.path.join(a.maps, x), encoding="utf-8") as f:
                yield json.load(f)
    ac = aircraft(read(), st, a.km, h3.cell_to_latlng)
    rows = sorted(((ac[i][1] / ac[i][0], ac[i][0], i) for i in st if ac[i][0] >= MIN_AIRCRAFT), reverse=True)
    print(f"{len(files)} days, {len(rows)} stations, within {a.km:.0f} km")
    for share, n, i in rows:
        name, _, _, k, aff, rise = st[i]
        print(f"{i}  {name:30.30}  severe {share:6.2%} of {n:>8}  lost or cut {aff:4.0%} of {k:>5}  rise {rise * 100:+4.0f}")
    if len(rows) > 2:
        print(f"Spearman {spearman([r[0] for r in rows], [st[r[2]][5] for r in rows]):.2f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
