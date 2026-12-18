#!/usr/bin/env python3
"""igra_site.py: the weather balloon page's wind-loss history, at deploy.

  python3 tools/igra_site.py RELEASE_DIR [SITE]

Reads igra-summary.json (release igra-data; tools/igra.py) in RELEASE_DIR and writes SITE/data/igra/history.json for
the history panel on /balloons: per station, its name, place in the page (the launch site's area from
registry/sonde_sites.json, else its country group), lost-wind onset and 2018-2021 share, and two monthly series from
its first month on file to its last (soundings, soundings whose winds stopped early). A month with no soundings is 0
in both. "featured" marks the rows of the page's table: every launch site in the registry, and the other stations
whose lost-wind share began to rise (an onset) or reached FEATURE_SHARE in a year since FEATURE_FROM with at least
FEATURE_MIN_N soundings. The rest are in the file and the panel's station list. "wind" is how the station finds its
winds (gnss, radar, mixed or unknown; registry/igra_windfinding.json), so the panel can label the stations tracked by
radar, whose lost winds are unlikely to be GPS interference; "wind_days" are the days that was read from.

Shares are counts the page divides; nothing here is a level or an alert. Standard library only.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAME = "igra-summary.json"
WINDFINDING = os.path.join(ROOT, "registry", "igra_windfinding.json")
FEATURE_SHARE = 0.10
FEATURE_FROM = 2023
FEATURE_MIN_N = 50
GROUPS = {"russia": "Russia", "belarus": "Belarus", "iran": "Iran", "gulf": "Gulf states and Iraq", "israel": "Israel",
          "cyprus": "Cyprus", "turkey": "Turkey"}
GROUP_ORDER = ["Russia", "Belarus", "Iran", "Gulf states and Iraq", "Israel", "Cyprus", "Turkey"]


def month_index(m):
    return int(m[:4]) * 12 + int(m[5:7]) - 1


def month_name(i):
    return f"{i // 12:04d}-{i % 12 + 1:02d}"


def nice(name):
    """IGRA2's upper-case station name, readable: 'KAUNAS (26629-0)' -> 'Kaunas'."""
    base = name.split("(")[0].strip()
    return " ".join(w.capitalize() if not w.isdigit() else w for w in base.replace("-", "- ").split()).replace("- ", "-")


def series(months):
    """(first month, [soundings], [lost]) over every month from the first to the last on file."""
    if not months:
        return None, [], []
    i0, i1 = month_index(months[0]["month"]), month_index(months[-1]["month"])
    n, lost = [0] * (i1 - i0 + 1), [0] * (i1 - i0 + 1)
    for m in months:
        i = month_index(m["month"]) - i0
        n[i], lost[i] = m["n"], m["lost"]
    return month_name(i0), n, lost


def featured(st, is_site):
    if is_site or st.get("lost_onset"):
        return True
    by = {}
    for m in st["months"]:
        y = int(m["month"][:4])
        if y >= FEATURE_FROM:
            a = by.setdefault(y, [0, 0])
            a[0] += m["n"]
            a[1] += m["lost"]
    return any(n >= FEATURE_MIN_N and lost / n >= FEATURE_SHARE for n, lost in by.values())


def build(pub, sites, wind=None):
    """wind: the parsed registry/igra_windfinding.json; a station it doesn't list is unknown."""
    wind = wind or {}
    how = {w["igra"]: w["wind_finding"] for w in wind.get("stations", [])}
    reg = {str(s["id"]): s for s in sites}
    out = []
    for st in pub["stations"]:
        site = reg.get(str(st.get("site"))) if st.get("site") else None
        group = next((GROUPS[g] for g in st.get("groups", []) if g in GROUPS), None)
        m0, n, lost = series(st["months"])
        out.append({"id": st["id"], "name": site["name"] if site else nice(st["name"]),
                    "country": site.get("country") if site else None,
                    "area": site.get("area") if site else group, "site": st.get("site"),
                    "wind": how.get(st["id"], "unknown"),
                    "control": bool(site and site.get("area") == "Control"),
                    "lat": st["lat"], "lon": st["lon"], "first": st.get("first"), "last": st.get("last"),
                    "onset": st.get("lost_onset"), "base": st["baseline"].get("share_lost"),
                    "featured": featured(st, site is not None), "m0": m0, "n": n, "lost": lost})
    last = max((s["last"] for s in out if s["last"]), default=None)
    return {"made": pub.get("made"), "through": last[:10] if last else None, "credit": pub.get("credit"),
            "licence": pub.get("licence"), "limits": pub.get("limits", []), "thresholds": pub.get("thresholds", {}),
            "wind_days": wind.get("days", []), "wind_credit": wind.get("credit"),
            "group_order": GROUP_ORDER, "stations": out}


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        sys.exit(__doc__)
    rel, site = argv[0], argv[1] if len(argv) > 1 else os.path.join(ROOT, "site")
    path = os.path.join(rel, NAME)
    if not os.path.exists(path):
        print(f"igra_site: no {NAME} in {rel}; the history panel says it has no data", file=sys.stderr)
        return 0
    with open(path, encoding="utf-8") as f:
        pub = json.load(f)
    with open(os.path.join(ROOT, "registry", "sonde_sites.json"), encoding="utf-8") as f:
        sites = json.load(f)["sites"]
    with open(WINDFINDING, encoding="utf-8") as f:
        wind = json.load(f)
    doc = build(pub, sites, wind)
    out = os.path.join(site, "data", "igra", "history.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(doc, f, separators=(",", ":"), ensure_ascii=False)
    print(f"igra_site: {len(doc['stations'])} stations ({sum(s['featured'] for s in doc['stations'])} in the table), "
          f"soundings to {doc['through']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
