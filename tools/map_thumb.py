#!/usr/bin/env python3
"""map_thumb.py: the home page's map of the latest day, as two small SVGs (light and dark), built at deploy.

  python3 tools/map_thumb.py [SITE]          # SITE defaults to site/

Reads SITE/data/gnss/days.json (the latest daily day, else the latest day), that day's SITE/data/gnss/<day>.json and
SITE/data/land.json, and writes SITE/data/today-map.svg and today-map-dark.svg. The measure and classes are the map
page's "jamming-scale loss" (site_src/map.js): share = 100 * max(bad - 1, 0) / aircraft over hexes with 5 or more
aircraft, in classes 2-5, 5-10, 10-25 and 25% or more; quieter hexes are drawn faintly to show coverage. The view is
Europe, the Middle East and Pakistan, where most interference is. Needs h3. Data: adsb.lol (ODbL 1.0) through the
daily pipeline; land and borders (SITE/data/borders.json, the map page's own lines): Natural Earth (public domain).
Country borders are drawn over the cells, disputed ones dashed as on the map page, and the LABELS name a few countries
and seas for orientation; a label that would leave the frame or touch another is a test failure, not a layout rule.
"""
import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LON0, LON1, LAT0, LAT1 = -10.0, 78.0, 22.0, 64.0
W = 800
K = math.cos(math.radians((LAT0 + LAT1) / 2))
H = round(W * (LAT1 - LAT0) / ((LON1 - LON0) * K))
BREAKS = [2, 5, 10, 25]
THEMES = {   # the site's map tokens (style.css --map-*, --ramp-1..4)
    "today-map.svg": {"ocean": "#d6dfe9", "land": "#ffffff", "coast": "#b8c3cf", "quiet": "#5f6978", "quiet_op": 0.07,
                      "border": "#66707d", "text": "#1f2730", "sea": "#3f5a78", "halo": "#ffffff",
                      "edge": "#ffffff", "ramp": ["#e3824c", "#c85f2a", "#a2441a", "#6e2c0f"]},
    "today-map-dark.svg": {"ocean": "#0b0e12", "land": "#1f252e", "coast": "#323a46", "quiet": "#a0aab9", "quiet_op": 0.07,
                           "border": "#8a95a3", "text": "#eef2f6", "sea": "#a9c3de", "halo": "#0b0e12",
                           "edge": "#0b0e12", "ramp": ["#b04c1f", "#d8652b", "#f28a4a", "#ffbd8a"]},
}


FONT = 17                     # px in the 800-wide drawing
# (name, lon, lat of the label's middle, kind): clear of one another at FONT, and off the places that are usually
# coloured (the Baltic coast, the Black Sea, the Levant, the Gulf, northern Pakistan)
LABELS = [("Spain", -3.9, 39.9, "land"), ("France", 2.4, 46.6, "land"), ("Germany", 10.3, 51.2, "land"),
          ("Sweden", 14.4, 61.9, "land"), ("Italy", 12.4, 43.0, "land"), ("Ukraine", 31.6, 49.0, "land"),
          ("Russia", 44.5, 56.5, "land"), ("Kazakhstan", 66.5, 48.3, "land"), ("Turkey", 35.6, 38.5, "land"),
          ("Iran", 54.6, 32.6, "land"), ("Iraq", 43.2, 33.0, "land"), ("Saudi Arabia", 43.4, 25.0, "land"),
          ("Egypt", 29.6, 26.6, "land"), ("Libya", 17.4, 27.2, "land"), ("Algeria", 2.8, 29.0, "land"),
          ("Pakistan", 66.2, 28.2, "land"), ("Mediterranean Sea", 18.2, 34.9, "sea")]


def label_box(name, lon, lat):
    """(x0, y0, x1, y1) a label takes, from a generous 0.6 em a letter."""
    x, y = xy(lon, lat)
    w = 0.6 * FONT * len(name)
    return x - w / 2, y - FONT * 0.8, x + w / 2, y + FONT * 0.3


def border_paths(doc):
    """(settled, disputed) border lines in view as path data. borders.json holds [latitude, longitude] pairs, unlike
    land.json's GeoJSON order."""
    out = ([], [])
    for cls, line in doc.get("lines") or []:
        if len(line) >= 2 and any(near_view(lo, la) for la, lo in line):
            out[1 if cls else 0].append("M" + "L".join("%g,%g" % xy(lo, la) for la, lo in line))
    return out


def xy(lon, lat, nd=1):
    return round((lon - LON0) / (LON1 - LON0) * W, nd), round((LAT1 - lat) / (LAT1 - LAT0) * H, nd)


def near_view(lon, lat, pad=4):
    return LON0 - pad <= lon <= LON1 + pad and LAT0 - pad <= lat <= LAT1 + pad


def path(points, nd=1):
    return "M" + "L".join("%g,%g" % xy(lo, la, nd) for lo, la in points) + "Z"


def land_paths(land):
    out = []
    for f in land.get("features", []):
        g = f["geometry"]
        for poly in ([g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]):
            ring = poly[0]
            if len(ring) >= 4 and any(near_view(lo, la) for lo, la in ring):
                out.append(path(ring))
    return out


def hex_paths(day):
    import h3
    cols = day["cols"]
    ia, ib = cols.index("aircraft"), cols.index("bad_live")
    quiet, hot = [], [[] for _ in BREAKS]
    for c in day["cells"]:
        n, bad = c[ia], c[ib]
        if n < 5:
            continue
        la, lo = h3.cell_to_latlng(c[0])
        if not near_view(lo, la, pad=1):
            continue
        share = 100 * max(bad - 1, 0) / n
        k = sum(share >= b for b in BREAKS)
        ring = [(lo2, la2) for la2, lo2 in h3.cell_to_boundary(c[0])]
        if k == 0:
            quiet.append(path(ring, nd=0))
        else:
            hot[k - 1].append(path(ring))
    return quiet, hot


def svg(theme, land, quiet, hot, day, borders=((), ())):
    t = THEMES[theme]
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">',
             f"<title>Aircraft GPS loss, {day} (UTC)</title>",
             f'<rect width="{W}" height="{H}" fill="{t["ocean"]}"/>',
             f'<path d="{"".join(land)}" fill="{t["land"]}" stroke="{t["coast"]}" stroke-width="0.6" stroke-linejoin="round"/>',
             f'<path d="{"".join(quiet)}" fill="{t["quiet"]}" fill-opacity="{t["quiet_op"]}"/>']
    for k, ps in enumerate(hot):
        if ps:
            parts.append(f'<path d="{"".join(ps)}" fill="{t["ramp"][k]}" stroke="{t["edge"]}" stroke-width="0.4" stroke-opacity="0.6"/>')
    for lines, dash in zip(borders, ("", ' stroke-dasharray="4 3"')):
        if lines:
            parts.append(f'<path d="{"".join(lines)}" fill="none" stroke="{t["border"]}" stroke-width="0.9" '
                         f'stroke-linejoin="round"{dash}/>')
    parts.append(f'<g font-family="system-ui, Segoe UI, Roboto, Arial, sans-serif" font-size="{FONT}" font-weight="600" '
                 f'text-anchor="middle" stroke="{t["halo"]}" stroke-width="3.5" stroke-linejoin="round" paint-order="stroke">')
    for name, lon, lat, kind in LABELS:
        x, y = xy(lon, lat)
        parts.append(f'<text x="{x:g}" y="{y:g}" fill="{t["sea" if kind == "sea" else "text"]}"'
                     + (' font-style="italic"' if kind == "sea" else "") + f">{name}</text>")
    parts.append("</g>")
    parts.append("</svg>")
    return "".join(parts)


def main():
    site = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "site")
    data = os.path.join(site, "data")
    days = json.load(open(os.path.join(data, "gnss", "days.json"), encoding="utf-8"))
    daily = [d for d in days if d.get("daily")]
    day = (daily or days)[-1]["day"]
    cells = json.load(open(os.path.join(data, "gnss", f"{day}.json"), encoding="utf-8"))
    land = land_paths(json.load(open(os.path.join(data, "land.json"), encoding="utf-8")))
    quiet, hot = hex_paths(cells)
    try:
        with open(os.path.join(data, "borders.json"), encoding="utf-8") as f:
            borders = border_paths(json.load(f))
    except (OSError, ValueError):             # the map is still worth drawing without them
        borders = ((), ())
    for name in THEMES:
        with open(os.path.join(data, name), "w", encoding="utf-8", newline="\n") as f:
            f.write(svg(name, land, quiet, hot, day, borders))
    print(f"map thumbnail {day}: {sum(len(h) for h in hot)} hexes at 2% or more, {len(quiet)} quieter; "
          f"{os.path.getsize(os.path.join(data, 'today-map.svg')) // 1024} KB each")


if __name__ == "__main__":
    main()
