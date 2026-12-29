#!/usr/bin/env python3
"""Build the public site (site/, served by Cloudflare Pages) from site_src/ and the licence registry.

  python tools/build_site.py           # writes site/*.html, site/style.css, robots.txt, favicon.ico, _headers

Sources:
  site_src/*.html     page bodies; first line is a JSON comment with title, description, nav
  site_src/reports/*.html dated reports, linked from Validation or Balloons (/reports/<name>)
  registry/sources.csv the licence registry (Sources page)
Nothing private may go into site_src/: the public-repo check runs on these files like any other.
"""
import hashlib
import csv
import html
import json
import os
import re
import sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "site_src")
OUT = os.path.join(ROOT, "site")
REPO = "https://github.com/metacog-osint/noise-floor"
SITE = "https://noisefloor.theintelligence.company"   # absolute URLs for link previews (Open Graph)
e = html.escape

ORBIT_GEO = "https://orbit.theintelligence.company/geo"
TABS = [("home", "Today", ""), ("map", "Map", "map"), ("charts", "Trends", "charts"), ("sea", "Sea", "sea"),
        ("balloons", "Balloons", "balloons"), ("space", "Space", "space")]
SECTIONS = {   # tab -> sub-pages shown in the section bar: (page key, label, href, one line for the About menu)
    # the GEO belt moved to Orbit on 18 Nov 2026 (Orbit owns objects in orbit; Noisefloor keeps sun outages)
    "space": [("space", "Space weather", "space", ""), ("sun", "Sun outages", "sun", ""), ("orbit-geo", "GEO belt (Orbit)", ORBIT_GEO, "")],
    "about": [("guide", "Plain-language guide", "guide", "What the site shows, in everyday words"),
              ("methods", "Methods", "methods", "How each measure works and what it can't see"),
              ("validation", "Validation", "validation", "Every measurement, its latest test and what failed"),
              ("data", "Data and downloads", "data", "Daily files, their columns and licences"),
              ("sources", "Sources and licences", "sources", "Every source, and what it may be used for"),
              ("terms", "Terms", "terms", "Use, reuse and limits")],
}
SECTION_OF = {k: tab for tab, pages in SECTIONS.items() for k, _, _, _ in pages}
CHEVRON = ('<svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"><path d="M3 4.5 6 7.5 9 4.5" fill="none" '
           'stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>')
USE = {  # registry `use` values in plain words
    "ingest": "Feeds a layer", "ingest-after-ok": "After permission", "visual-only": "Visual comparison only",
    "cite-only": "Cited, not ingested", "later": "Later phase", "exclude": "Excluded", "private-watch": "Private watch only",
}
LANE = {"gnss-observed": "GNSS observed", "emitters": "Emitters", "maritime": "Maritime", "declared": "Declared",
        "context": "Context", "satcom": "SATCOM", "lf-hf": "LF/HF", "community": "Community", "attribution": "Attribution"}

LEAFLET, H3JS = "https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/", "https://cdn.jsdelivr.net/npm/h3-js@4.1.0/"
# Content-Security-Policy: every place the pages may load from or send to. A new outside source must be added here, or
# the browser blocks it. Scripts are files only, never inline. tests/test_security_policy.py checks the pages against it.
CSP = {
    "default-src": ["'self'"],
    "script-src": ["'self'", LEAFLET, H3JS, "https://static.cloudflareinsights.com"],
    "style-src": ["'self'", "'unsafe-inline'", LEAFLET],          # inline: style attributes in pages and chart markup
    "img-src": ["'self'", "data:", LEAFLET,
                "https://planetarycomputer.microsoft.com", "https://ibasemaps-api.arcgis.com"],   # Sentinel and Esri tiles
    "font-src": ["'self'"],
    "connect-src": ["'self'", SITE,                               # SITE: the space weather line reads its file by full address
                    "https://cop.theintelligence.company",        # related findings and the menu's status dots
                    "https://services.swpc.noaa.gov",             # live space weather
                    "https://planetarycomputer.microsoft.com",    # imagery search
                    "https://cloudflareinsights.com"],            # page view counts
    "frame-ancestors": ["'none'"], "base-uri": ["'self'"], "object-src": ["'none'"], "form-action": ["'self'"],
}
# Counts page views without cookies (Cloudflare Web Analytics). The token is public: it only names the site.
# "spa" is false: with it on, each change to the address counts as another page view, and the map writes its view there.
COUNTER = ('<script type="module" src="https://static.cloudflareinsights.com/beacon.min.js" '
           """data-cf-beacon='{"token": "b57ed2949a6842e5a45837b0b6f8aef2", "spa": false}'></script>""")

PAGE = """<!doctype html>
<html lang="en" data-tic-layer="ems">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="{description}">
{canonical}<meta property="og:type" content="website">
<meta property="og:site_name" content="The Intelligence Company">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{description}">
<meta property="og:url" content="{og_url}">
<meta property="og:image" content="{site}/og-card.png?v={card_v}">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="A map of Europe and the Middle East with orange cells where aircraft reported severe GPS error, beside the name Noisefloor.">
<meta name="twitter:card" content="summary_large_image">
<meta name="color-scheme" content="light dark">
<link rel="preload" href="/fonts/ibm-plex-sans-latin.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="/style.css">
<link rel="stylesheet" href="/tic-time.css">
<script defer src="/tic-time.js"></script>
<link rel="stylesheet" href="/tic-swx.css">
<script defer src="/tic-swx.js"></script>
<link rel="stylesheet" href="/tic-nav.css">
<script defer src="/tic-nav.js" data-health="on"></script>
<link rel="stylesheet" href="/tic-fold.css">
<link rel="stylesheet" href="/tic-shell.css">
<script defer src="/tic-fold.js"></script>
<script defer src="/site.js"></script>
<link rel="alternate" type="application/atom+xml" title="Noisefloor: daily GNSS summary" href="/feed.xml">
<link rel="alternate" type="application/atom+xml" title="Noisefloor: new items and level changes" href="/feeds/feed.xml">
<link rel="alternate" type="application/feed+json" title="Noisefloor: new items and level changes" href="/feeds/feed.json">
<link rel="alternate" type="application/atom+xml" title="Noisefloor: anomalies" href="/feeds/anomalies.xml">
{head}
<script defer src="/tic-init.js"></script>
</head>
<body>
<a class="skip" href="#main">Skip to content</a>
<noscript><p class="wrap">Some maps, charts and times on this page need JavaScript.</p></noscript>
<header class="site">
<div class="wrap site-top">
<div class="brand-row"><a class="brand" href="/"><svg width="28" height="28" viewBox="0 0 28 28" aria-hidden="true"><rect class="mark-bg" x=".5" y=".5" width="27" height="27" rx="6"/><path class="mark-line" d="M5 17H9L10.6 10L12.4 20L14.2 12.5L15.8 17H23" fill="none" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"/></svg><span><b>Noisefloor</b><small>The Intelligence Company</small></span></a><a class="tic-layer" href="https://theintelligence.company/#layers">Spectrum layer</a></div>
<div class="site-tools"><span class="clock" id="clock" aria-hidden="true"></span><span id="time-settings"></span></div>
</div>
<div class="wrap">{nav}<p data-tic-swx hidden></p></div>
{subnav}</header>
<main id="main"{main_class}>
{body}
</main>
<footer class="site"><div class="wrap">
<div class="foot-about">
<p><b>Noisefloor</b>, a project of The Intelligence Company</p>
<p>A daily, open picture of interference with satellite navigation and communications, from licence-clean sources. It measures effects, not causes, and no grade names a perpetrator.</p>
<p class="small">Aircraft data: <a href="https://www.adsb.lol/">adsb.lol</a> contributors (ODbL 1.0); derived data is published under ODbL. NISAR data: NASA/JPL-ISRO via ASF DAAC. Every source and its licence: <a href="/sources">Sources and licences</a>.</p>
</div>
<nav class="foot-links" aria-label="Footer"><a href="/guide">Plain-language guide</a><a href="/methods">Methods</a><a href="/validation">Validation</a><a href="/data">Data and downloads</a><a href="/sources">Sources and licences</a><a href="https://theintelligence.company/tradecraft/">Tradecraft</a><a href="/terms">Terms</a><a href="{repo}">Source code (AGPL-3.0)</a></nav>
</div></footer>
{counter}
</body>
</html>
"""


def nav_html(active):
    """The seven main items: six tabs and the About menu. A page inside a section lights up its tab."""
    tab = SECTION_OF.get(active, active)
    tabs = "".join(f'<a href="/{href}"' + (' aria-current="page"' if key == tab else "") + f">{e(label)}</a>"
                   for key, label, href in TABS)
    items = "".join(f'<a href="/{href}"' + (' aria-current="page"' if key == active else "") + f"><b>{e(label)}</b><span>{e(desc)}</span></a>"
                    for key, label, href, desc in SECTIONS["about"])
    cur = " current" if tab == "about" else ""
    return (f'<nav class="tabs" aria-label="Main"><div class="tabs-scroll">{tabs}</div>'
            f'<details class="menu{cur}"><summary>About{CHEVRON}</summary><div class="menu-pop">{items}</div></details></nav>')


def subnav_html(active):
    """The section bar under the tabs on Space and About pages."""
    tab = SECTION_OF.get(active)
    if not tab:
        return ""
    links = "".join(f'<a href="{href if href.startswith("https://") else "/" + href}"'
                    + (' aria-current="page"' if key == active else "") + f">{e(label)}</a>"
                    for key, label, href, _ in SECTIONS[tab])
    name = "Space" if tab == "space" else "About"
    return f'<nav class="subnav" aria-label="{name}"><div class="wrap">{links}</div></nav>\n'


def read_page(name):
    raw = open(os.path.join(SRC, name), encoding="utf-8").read()
    m = re.match(r"<!--(\{.*?\})-->\s*", raw, re.S)
    if not m:
        sys.exit(f"{name}: first line must be a JSON comment with title/description/nav")
    return json.loads(m.group(1)), raw[m.end():]


ASSETS = ("style.css", "tic-shell.css", "tic-time.css", "tic-time.js", "tic-nav.css", "tic-nav.js", "tic-fold.css", "tic-fold.js", "tic-init.js", "site.js", "map.js", "sea.js", "charts.js", "data.js", "sources.js", "imagery.js", "map-export.js", "map-select.js", "map-wide.js", "map-layers.js", "map-hot.js", "map-notams.js", "map-sondesites.js", "map-card.js", "sunoutage.js", "sun.js", "space.js", "space-radiation.js", "space-hf.js", "dash.js", "board.js", "space-notices.js", "space-cme.js", "space-parts.js", "charts-swx.js", "swx-hours.js", "space-ground-s4.js", "space-more.js", "map-swx.css", "map-swx.js", "tic-related.js", "tic-related.css", "tic-swx.js", "tic-swx.css", "balloons.js", "balloons-history.js", "blind-spots.js")
REPORTS = ("reports/case-studies.html", "reports/first-year.html", "reports/balloon-sites.html")   # dated reports; Validation or Balloons links to each
REDIRECTS = (("/lanes", "/validation"), ("/reports", "/validation#cases"))   # moved pages (Cloudflare Pages _redirects)
FONTS = os.path.join(SRC, "fonts")     # IBM Plex (SIL OFL 1.1, fonts/OFL.txt), served from this site so no visit contacts a font service
ASSET_V = {}            # file -> short content hash; pages ask for /file?v=hash, so browsers can cache assets for a year


def csp():
    return "; ".join(f"{k} {' '.join(v)}" for k, v in CSP.items())


def asset_bytes(f):
    """An asset's bytes with line endings normalised, so a Windows checkout (core.autocrlf) and CI build the same site."""
    return open(os.path.join(SRC, f), "rb").read().replace(b"\r\n", b"\n")


def asset_versions():
    for f in ASSETS:
        ASSET_V[f] = hashlib.sha256(asset_bytes(f)).hexdigest()[:10]


def data_version(folder):
    """Short hash of the files in site/data/<folder> (line endings normalised, so Windows and CI agree). Pages ask for
    /data/<folder>/<file>?v=<hash>, so new page code never meets an older cached data file."""
    h, d = hashlib.sha256(), os.path.join(OUT, "data", folder)
    for f in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        h.update(f.encode()); h.update(open(os.path.join(d, f), "rb").read().replace(b"\r\n", b"\n"))
    return h.hexdigest()[:10]


def render(meta, body, narrow=False, path=""):
    layout = meta.get("layout")
    cls = f' class="{layout}"' if layout in ("wide", "home") else (' class="narrow"' if narrow else "")
    html = PAGE.format(title=e(meta["title"]), description=e(meta["description"]), nav=nav_html(meta.get("nav", "")),
                       subnav=subnav_html(meta.get("nav", "")), body=body, repo=REPO, main_class=cls, head=meta.get("head", ""),
                       counter=COUNTER, site=SITE, card_v=hashlib.sha256(open(os.path.join(SRC, "og-card.png"), "rb").read()).hexdigest()[:10],
                       og_url=f"{SITE}/{path}",
                       canonical='<meta name="robots" content="noindex">\n' if path == "404" else f'<link rel="canonical" href="{SITE}/{path}">\n')
    for f, v in ASSET_V.items():
        html = html.replace(f'"/{f}"', f'"/{f}?v={v}"')
    return html


def sources_page(rows):
    lanes = Counter(r["lane"] for r in rows)
    uses = Counter(r["use"] for r in rows)
    counts = "".join(f'<div class="count"><b>{n}</b><span>{e(USE.get(u, u))}</span></div>' for u, n in uses.most_common())
    lane_opts = "".join(f'<option value="{e(k)}">{e(LANE.get(k, k))} ({n})</option>' for k, n in sorted(lanes.items()))
    use_opts = "".join(f'<option value="{e(k)}">{e(USE.get(k, k))} ({n})</option>' for k, n in uses.most_common())
    body_rows = []
    for r in sorted(rows, key=lambda r: (LANE.get(r["lane"], r["lane"]), r["name"].lower())):
        comm = {"yes": "Yes", "no": "No", "ask": "Ask", "unverified": "Unverified"}.get(r["commercial"], r["commercial"])
        body_rows.append(
            f'<tr data-lane="{e(r["lane"])}" data-use="{e(r["use"])}"><td>{e(r["name"])}</td><td>{e(LANE.get(r["lane"], r["lane"]))}</td>'
            f'<td>{e(r["gives"])}</td><td>{e(r["licence"])}</td><td>{e(comm)}</td><td>{e(USE.get(r["use"], r["use"]))}</td>'
            f'<td class="num">{e(r["phase"] or "–")}</td></tr>')
    return f"""<h1>Sources and licences</h1>
<p class="lede">Every source Noisefloor uses, considered or rejected, with its licence and how it may be used. A source can't feed a public layer until its licence is recorded. "Unverified" means the terms haven't been confirmed yet.</p>
<div class="counts"><div class="count"><b>{len(rows)}</b><span>sources assessed</span></div>{counts}</div>
<div class="filters" role="search">
<label class="small" for="q">Search</label><input id="q" type="search" placeholder="Name, licence, what it gives…">
<select id="lane" aria-label="Topic"><option value="">All topics</option>{lane_opts}</select>
<select id="use" aria-label="Use"><option value="">Any use</option>{use_opts}</select>
</div>
<p class="small" id="shown"></p>
<div class="tw"><table data-tic-fold id="reg"><thead><tr><th>Source</th><th>Topic</th><th>What it gives</th><th>Licence</th><th>Commercial use</th><th>How we use it</th><th>Roadmap phase</th></tr></thead>
<tbody>{''.join(body_rows)}</tbody></table></div>
<p class="small">The registry is <a href="{REPO}/blob/main/registry/sources.csv">registry/sources.csv</a> in the repository, checked on every commit.</p>
<script defer src="/sources.js"></script>"""


def _table(head, rows, blocks=False):
    """blocks: on a phone each row reads as a block, with the column's name before each value (.check-table),
    and the window shows three rows."""
    th = "".join(f'<th{" class=\"num\"" if blocks and i else ""}>{e(h)}</th>' for i, h in enumerate(head))
    lab = (lambda i: f' data-label="{e(head[i])}"') if blocks else (lambda i: "")
    body = "".join("<tr>" + "".join(f'<td{" class=\"num\"" + lab(i) if i else ""}>{e("–" if v is None else str(v))}</td>'
                                    for i, v in enumerate(r)) + "</tr>" for r in rows)
    return f'<div class="tw"><table{" class=\"check-table\" data-tic-fold=\"3 10\"" if blocks else " data-tic-fold"}><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table></div>'


def chart_fills():
    path = os.path.join(OUT, "data", "charts.json")
    if not os.path.exists(path):
        sys.exit("site/data/charts.json missing: run tools/export_site_data.py first")
    c = json.load(open(path, encoding="utf-8"))
    hs = c["hotspots"]
    names = list(hs)
    return {
        "{{TABLE:egnos}}": _table(["Hour (UTC)", "EGNOS area %", "Baseline %", "State", "Capable aircraft"],
                                  [[r["t"], r["share"], r["base"], r["state"], r["capable"]] for r in c["egnos"]]),
        "{{TABLE:storm}}": _table(["Hour (UTC)", "Below 10 m %", "Quiet days %", "Worse than 93 m %", "Quiet days %"],
                                  [[r["t"], r["acc10"], r["acc10_base"], r["gross"], r["gross_base"]] for r in c["storm"]]),
        "{{TABLE:bay}}": _table(["Minute (UTC)", "Aircraft-hexes"], [[r["t"], r["aircraft"]] for r in c["bay"] if r["aircraft"]]),
        "{{TABLE:hotspots}}": _table(["Day"] + names, [[hs[names[0]][i]["day"]] + [hs[n][i]["share"] for n in names]
                                                         for i in range(len(hs[names[0]]))]),
        "{{TABLE:types}}": _table(["Type", "Post-exposure aircraft-days", "Share %", "Share of all aircraft-days %", "Ratio"],
                                  [[r["type"], r["post_exposure"], r["pe_share"], r["all_share"], f'{r["ratio"]}×'] for r in c["types"]["rows"]]),
        "{{TYPES_TOTAL}}": f'{c["types"]["post_exposure_total"]:,}',
    }


MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _day(d):
    return f"{int(d[8:10])} {MONTHS[int(d[5:7]) - 1]} {d[:4]}"


def sonde_sites_fills(top=30):
    """The ranked launch-site tables on /reports/balloon-sites, from site/data/sonde-sites.json (tools/sonde_site_rank.py)."""
    path = os.path.join(OUT, "data", "sonde-sites.json")
    if not os.path.exists(path):
        sys.exit("site/data/sonde-sites.json missing: run tools/sonde_site_rank.py first")
    d = json.load(open(path, encoding="utf-8"))
    areas = {a["id"]: a["name"] for a in d.get("areas") or []}
    feats = [f["properties"] for f in d["features"]]
    ranked = sorted((p for p in feats if p.get("rank")), key=lambda p: p["rank"])

    def why(p):
        if p["measured"] >= p["suspected"]:
            return f'measured {p["measured_km"]:,} km away'
        a = areas.get(p["area"], p["area"])
        return f"inside: {a}" if not p["area_km"] else f'{p["area_km"]:,} km from: {a}'

    def heard(p):
        h = p.get("heard")
        return "not checked" if h is None else (f"heard: {h} flight{'' if h == 1 else 's'}" if h else "not heard")
    def place(p):                                        # "Samara (Russia)": the name, never the FIPS code
        name = re.sub(r" \((?:Rs|\d+-\d)\)", "", p["name"])     # NOAA's own tags: "(Rs)", "(26629-0)"
        country = p.get("country_name") or p["country"]
        return f"{name} ({country})" if country else name
    rows = [[p["rank"], place(p), p["value"], f'{round(100 * p["aircraft_cover"])}%',
             why(p), heard(p)] for p in ranked[:top]]
    heard_rows = [[p["rank"], place(p), p["value"], f'{round(100 * p["aircraft_cover"])}%',
                   why(p), heard(p)] for p in ranked if p.get("heard")][:top]
    n_heard = sum(1 for p in ranked if p.get("heard"))
    head = ["Rank", "Launch site", "Value (0–100)", "Ground within 300 km with aircraft", "Interference", "SondeHub, 7 days"]
    num = (0, 2, 3)

    def table(rs):
        th = "".join(f'<th scope="col"{" class=\"num\"" if i in num else ""}>{e(h)}</th>' for i, h in enumerate(head))
        body = "".join("<tr>" + "".join(f'<td{" class=\"num\"" if i in num else ""}>{e(str(v))}</td>' for i, v in enumerate(r))
                       + "</tr>" for r in rs)
        return f'<div class="tw"><table data-tic-fold><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table></div>'
    return {"{{SONDE_SITES_TOP}}": table(rows), "{{SONDE_SITES_HEARD}}": table(heard_rows),
            "{{SONDE_SITES_RANKED}}": f"{len(ranked):,}", "{{SONDE_SITES_HEARD_N}}": f"{n_heard:,}",
            "{{SONDE_SITES_NOT_HEARD_N}}": f"{len(ranked) - n_heard:,}",
            "{{SONDE_SITES_AIRCRAFT}}": f'{_day(d["aircraft_days"][0])} – {_day(d["aircraft_days"][1])}',
            "{{SONDE_SITES_HEARD_DAYS}}": f'{_day(d["heard_days"][0])} – {_day(d["heard_days"][1])}'}


def events_builds(d):
    """One sentence on how the counts were built: the first full build, then the daily build (events.py daily)."""
    parts = d.get("parts") or []
    if len(parts) < 2:
        return ""
    later = [m for m in d["months"] if m["month"] >= parts[1]["first_day"][:7]]
    new_days = sum(m["days"] for m in later if m.get("cygnss_days") is not None)
    cyg = sum(m["cygnss_days"] for m in later if m.get("cygnss_days") is not None)
    return (f' Counts to {_day(parts[0]["last_day"])} come from the first full build; from {_day(parts[1]["first_day"])} a '
            f'daily build adds each new day. CYGNSS grids were kept for {cyg} of the {new_days} days in the months '
            f'since then whose CYGNSS days were recorded; a day without one has no "Multiple sources" events, so those '
            f'months read lower in that column.')


def events_fills():
    """Graded-event counts by UTC month (site/data/events-monthly.json, written by tools/events.py publish)."""
    path = os.path.join(OUT, "data", "events-monthly.json")
    if not os.path.exists(path):
        sys.exit("site/data/events-monthly.json missing: run tools/events.py publish first")
    d = json.load(open(path, encoding="utf-8"))
    ms = d["months"]
    mon = lambda m: f'{MONTHS[int(m[5:7]) - 1]} {m[:4]}'  # noqa: E731
    n = lambda v: f"{v:,}"  # noqa: E731
    tot = lambda f, k: sum(m[f][k] for m in ms)  # noqa: E731
    sup = ["Single-source, unverified", "Partially corroborated", "Multiple sources"]
    ver = ["open", "benign_natural", "planned", "deliberate_suspected"]
    rows_s = [[mon(m["month"]), m["days"], n(m["signal_type"]["EFFECT"])] + [n(m["effect_support"][k]) for k in sup] for m in ms]
    rows_s.reverse()                                     # newest month first, the total last
    rows_s.append(["Total", sum(m["days"] for m in ms), n(tot("signal_type", "EFFECT"))] + [n(tot("effect_support", k)) for k in sup])
    rows_v = [[mon(m["month"])] + [n(m["effect_verdict"][k]) for k in ver] for m in ms]
    rows_v.reverse()
    rows_v.append(["Total"] + [n(tot("effect_verdict", k)) for k in ver])
    return {
        "{{EVENTS_VERSION}}": e(d["version"]),
        "{{EVENTS_RANGE}}": f'{_day(d["first_day"])} – {_day(d["last_day"])}',
        "{{EVENTS_BUILDS}}": events_builds(d),
        "{{EVENTS_WARNING}}": n(tot("signal_type", "WARNING")),
        "{{EVENTS_NATURAL}}": n(tot("signal_type", "NATURAL")),
        "{{TABLE:events_support}}": _table(["Month (UTC)", "Days", "Effect events", "Single-source", "Partially corroborated",
                                            "Multiple sources"], rows_s, blocks=True),
        "{{TABLE:events_verdict}}": _table(["Month (UTC)", "Open", "Benign natural", "Planned", "Deliberate suspected"], rows_v, blocks=True),
    }


# The Data page's list of datasets, from registry/datasets.json. data.js adds what changes by the day (newest file, dates,
# size, state, fields) from /data/catalog.json.
GROUPS = [("aircraft", "GPS interference seen by aircraft"), ("spoofing", "Spoofing"), ("sea", "Ships at sea"),
          ("satellites", "Interference seen by satellites"), ("balloons", "Weather balloons"), ("ionosphere", "Ionosphere"),
          ("space-weather", "Space weather"), ("orbit", "Geostationary orbit, to Nov 2026"), ("notices", "Notices and announced tests"),
          ("military", "Military aircraft"), ("checks", "Outside checks"), ("site", "Feeds, status and this catalog"),
          ("reference", "Places and borders")]


def dataset_list(reg):
    out = []
    names = dict(GROUPS)
    for d in reg["datasets"]:
        if d["group"] not in names:
            sys.exit(f"dataset {d['id']}: group {d['group']} has no heading in build_site.py GROUPS")
    for g, name in GROUPS:
        rows = [d for d in reg["datasets"] if d["group"] == g]
        out.append(f'<details class="ds-group" id="data-{g}"><summary>{e(name)} <span class="ds-n">{len(rows)}</span></summary>')
        for d in rows:
            where = (f"<code>{e(d['path'])}</code>" if d.get("path") else
                     f"<code>{e(d['file'])}</code> in release <code>{e(d['release'])}</code>")
            doc = d.get("doc")
            method = "" if not doc else ' <a href="%s">Method and limits</a>' % e(
                doc if doc.startswith("/") else f"{REPO}/blob/main/{doc}")
            old = {"ended": ' <span class="ds-old">no new files</span>', "fixed": ""}.get(d["status"], "")
            out.append(f'<details class="ds" id="ds-{d["id"]}" data-id="{d["id"]}"><summary><span class="ds-t">{e(d["title"])}</span>{old}'
                       f'<span class="ds-day"></span></summary>'
                       f'<p>{e(d["meaning"])}</p><p><b>What it can\'t show:</b> {e(d["cannot_see"])}</p>'
                       f'<p class="ds-file"><b>File:</b> {where} ({e(d["format"])}).{method}</p><div class="ds-live"></div>'
                       f'<p class="small"><b>Licence:</b> {e(reg["licences"][d["licence"]])}. <b>Credit:</b> '
                       f'"{e(reg["credits"][d["credit"]])}"</p></details>')
        out.append("</details>")
    return "\n".join(out)


def sitemap(names):
    """sitemap.xml: every page of the site but the 404 page, at the address it answers on."""
    paths = sorted("" if n == "index.html" else n[:-5] for n in names if n != "404.html")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "".join(f"  <url><loc>{SITE}/{p}</loc></url>\n" for p in paths) + "</urlset>\n")


def main(only=None):
    """Build site/ from site_src/. only: render just these pages (the deploy re-renders the page with the event tables after it adds
    a newer events-monthly.json); nothing else is written."""
    asset_versions()
    rows = list(csv.DictReader(open(os.path.join(ROOT, "registry", "sources.csv"), encoding="utf-8")))
    os.makedirs(os.path.join(OUT, "reports"), exist_ok=True)
    fills = {"{{SOURCE_COUNT}}": str(len(rows)), "{{VESSELS_V}}": data_version("vessels")}
    reg = json.load(open(os.path.join(ROOT, "registry", "datasets.json"), encoding="utf-8"))
    fills.update({"{{DATASET_COUNT}}": str(len(reg["datasets"])), "{{DATASET_LIST}}": dataset_list(reg)})
    fills.update(chart_fills())
    fills.update(events_fills())
    fills.update(sonde_sites_fills())
    written = []
    for name in ("index.html", "map.html", "sea.html", "space.html", "sun.html", "charts.html", "guide.html", "balloons.html", "methods.html", "validation.html", "data.html", "terms.html", "404.html") + REPORTS:
        if only and name not in only:
            continue
        meta, body = read_page(name)
        for k, v in fills.items():
            body = body.replace(k, v)
        if "{{" in body:
            sys.exit(f"{name}: unfilled placeholder")
        open(os.path.join(OUT, name), "w", encoding="utf-8", newline="\n").write(
            render(meta, body, narrow=name in ("guide.html", "balloons.html", "methods.html", "terms.html", "404.html"),
                   path="" if name == "index.html" else name[:-5]))
        written.append(name)
    if only:
        print("built:", ", ".join(written))
        return
    open(os.path.join(OUT, "sources.html"), "w", encoding="utf-8", newline="\n").write(render(
        {"title": "Sources and licences · Noisefloor", "description": "Noisefloor's licence registry: every source, its licence and how it may be used.",
         "nav": "sources"}, sources_page(rows), path="sources"))
    written.append("sources.html")
    for f in ASSETS:
        open(os.path.join(OUT, f), "wb").write(asset_bytes(f))
    os.makedirs(os.path.join(OUT, "fonts"), exist_ok=True)
    for f in sorted(os.listdir(FONTS)):
        open(os.path.join(OUT, "fonts", f), "wb").write(open(os.path.join(FONTS, f), "rb").read())
    open(os.path.join(OUT, "robots.txt"), "w", newline="\n").write(f"User-agent: *\nAllow: /\n\nSitemap: {SITE}/sitemap.xml\n")
    open(os.path.join(OUT, "sitemap.xml"), "w", newline="\n").write(sitemap(written))
    open(os.path.join(OUT, "favicon.ico"), "wb").write(open(os.path.join(SRC, "favicon.ico"), "rb").read())   # the TIC mark; browsers ask for /favicon.ico
    open(os.path.join(OUT, "og-card.png"), "wb").write(open(os.path.join(SRC, "og-card.png"), "rb").read())   # link preview, drawn by tools/link_preview.py in tic-doctrine
    year, day, hour, short = ("public, max-age=31536000, immutable", "public, max-age=86400, stale-while-revalidate=604800",
                              "public, max-age=3600, stale-while-revalidate=86400", "public, max-age=300, stale-while-revalidate=3600")
    rules = [("/*", "X-Content-Type-Options: nosniff\n  Referrer-Policy: strict-origin-when-cross-origin\n  X-Frame-Options: DENY\n"
                    "  Strict-Transport-Security: max-age=31536000\n"
                    f"  Content-Security-Policy: {csp()}")]   # HTTPS only from the first visit on (one year, this host)
    rules += [(f"/{f}", f"Cache-Control: {year}") for f in ASSETS]              # always requested as /file?v=<content hash>
    rules += [("/fonts/*", f"Cache-Control: {year}")]                         # font files never change in place
    rules += [(f"/{f}", f"Cache-Control: {day}") for f in ("favicon.ico", "og-card.png")]
    rules += [(f"/data/{f}", f"Cache-Control: {day}") for f in ("land.json", "borders.json", "places.json")]
    rules += [(p, f"Cache-Control: {hour}") for p in ("/data/gnss/2*", "/data/events/*", "/data/history/*")]   # day files
    rules += [("/data/sea/*", f"Cache-Control: {short}")]                     # Sea page data, every hour
    rules += [("/data/swx/*", f"Cache-Control: {short}\n  Access-Control-Allow-Origin: *")]   # space weather (nf-swx/1): other sites' pages read it
    rules += [(f"/data/{f}", f"Cache-Control: {short}") for f in ("gnss/days.json", "trend.json", "charts.json",
                                                                  "events-monthly.json", "board.json",
                                                                  "today-map.svg", "today-map-dark.svg")]
    rules += [(f"/data/{f}", f"Cache-Control: {short}\n  Access-Control-Allow-Origin: *") for f in ("catalog.json", "catalog.schema.json")]   # the index of every file (tools/catalog.py): other sites' pages read it
    rules += [("/feed.xml", f"Cache-Control: {short}")]
    rules += [("/feeds/*", f"Cache-Control: {short}")]                        # written at deploy (site_feeds.py)
    open(os.path.join(OUT, "_headers"), "w", newline="\n").write("".join(f"{p}\n  {h}\n" for p, h in rules))
    open(os.path.join(OUT, "_redirects"), "w", newline="\n").write("".join(f"{a} {z} 301\n" for a, z in REDIRECTS))
    for name in written:                      # a duplicate id once broke the charts page (two elements, one anchor)
        ids = re.findall(r'\sid="([^"]+)"', open(os.path.join(OUT, name), encoding="utf-8").read())
        dup = sorted({i for i in ids if ids.count(i) > 1})
        if dup:
            sys.exit(f"{name}: duplicate ids {dup}")
    expected = {n.split("/")[0] for n in written} | set(ASSETS) | {"robots.txt", "sitemap.xml", "favicon.ico", "og-card.png", "_headers", "_redirects", "data", "fonts", "feed.xml", "feeds"}   # written at deploy: feed.xml (site_days.py), feeds/ (site_feeds.py)
    stray = sorted((set(os.listdir(OUT)) - expected) | ({f"reports/{f}" for f in os.listdir(os.path.join(OUT, "reports"))} - set(written)))
    if stray:
        sys.exit(f"unexpected files in site/: {stray} (remove them, or add them to the build)")
    print("built:", ", ".join(sorted(expected)))


if __name__ == "__main__":
    main(sys.argv[2:] if sys.argv[1:2] == ["--only"] else None)
