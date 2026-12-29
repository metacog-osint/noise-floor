#!/usr/bin/env python3
"""igra_site.py: the weather balloon page's wind-loss history, at deploy.

  python3 tools/igra_site.py RELEASE_DIR [SITE]

Reads igra-summary.json (release igra-data; tools/igra.py) in RELEASE_DIR and writes SITE/data/igra/history.json for
the history panel on /balloons: per station, its name, place in the page (the launch site's area from
registry/sonde_sites.json, else its country group), onset and 2018-2021 share, and monthly series from its first month
on file to its last: n soundings, lost (winds stopped early) and cut (the whole report ended early). A month with no
soundings is 0 in all. "measure" says what the station's share, base and onset count:
  affected      lost + cut, over every sounding (tools/igra.py's share_affected): GPS-wind and unconfirmed stations
  lost          lost winds only, cut is null: stations tracked by radar, those with too few soundings in 2018-2021 to
                judge a cut, and every station when the release file is older than the measure
"lost_onset" is the onset on lost winds alone.

"featured" marks the rows of the page's table: every launch site in the registry, and the other stations with an onset
or, in a year since FEATURE_FROM with at least FEATURE_MIN_N soundings, a share of FEATURE_SHARE (lost) or
FEATURE_RISE over their own 2018-2021 share (affected). The rest are in the file and the panel's station list.

How to read a station's share, from the two registry files (read by tools/igra.py, so this matches the release):
  wind          gnss, radar, mixed or unknown; wind_from is bufr (its soundings said so on wind_days) or sonde (inferred
                from the model it flew). A radar station's lost winds are unlikely to be GPS interference.
  gps_pressure  true where the sonde takes its pressure from GPS: its report ends when GPS fails, so a lost fix shows
                as cut, hardly ever as lost.
  changes       [date, from type, to type, launch hour or null for all]; types are codes in "sonde_types".
  onset_change  true where a GPS-wind station's onset falls in the month of a change of sonde or the month after.

Shares are counts the page divides; nothing here is a level or an alert. Standard library only.
"""
import json
import os
import sys

import igra

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAME = "igra-summary.json"
FEATURE_SHARE = 0.10
FEATURE_RISE = 0.20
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


def affected(st):
    """Does the release file give this station a lost-or-cut share with a baseline?"""
    return st["baseline"].get("share_affected") is not None


def series(months, cuts=False):
    """(first month, [soundings], [lost], [cut] or None) over every month from the first to the last on file. With
    cuts, soundings include those that ended under 5 km, and a month whose cuts can't be judged is left out (0)."""
    if not months:
        return None, [], [], None
    i0, i1 = month_index(months[0]["month"]), month_index(months[-1]["month"])
    n, lost, cut = ([0] * (i1 - i0 + 1) for _ in range(3))
    for m in months:
        i = month_index(m["month"]) - i0
        if not cuts:
            n[i], lost[i] = m["n"], m["lost"]
        elif m.get("cut") is not None:
            n[i], lost[i], cut[i] = m["n_all"], m["lost"], m["cut"]
    return month_name(i0), n, lost, cut if cuts else None


def featured(st, is_site):
    if is_site or st.get("affected_onset" if affected(st) else "lost_onset"):
        return True
    bar = st["baseline"]["share_affected"] + FEATURE_RISE if affected(st) else FEATURE_SHARE
    m0, n, lost, cut = series(st["months"], affected(st))
    by = {}
    for i, k in enumerate(n):
        y = (month_index(m0) + i) // 12
        if y >= FEATURE_FROM:
            a = by.setdefault(y, [0, 0])
            a[0] += k
            a[1] += lost[i] + (cut[i] if cut else 0)
    return any(k >= FEATURE_MIN_N and hit / k >= bar for k, hit in by.values())


def onset_change(onset, changes):
    """Does the onset month hold a change of sonde, or follow the month of one?"""
    return bool(onset) and any(0 <= month_index(onset) - month_index(c["date"]) <= 1 for c in changes)


def build(pub, sites, wind=None, sondes=None, types=None, through=None, wind_days=(), wind_credit=None):
    """wind and sondes: igra.load_wind_finding() and igra.load_sondes(); a station they don't list is unknown."""
    wind, sondes = wind or {}, sondes or {}
    reg = {str(s["id"]): s for s in sites}
    out = []
    for st in pub["stations"]:
        site = reg.get(str(st.get("site"))) if st.get("site") else None
        group = next((GROUPS[g] for g in st.get("groups", []) if g in GROUPS), None)
        aff = affected(st)
        m0, n, lost, cut = series(st["months"], aff)
        onset = st.get("affected_onset") if aff else st.get("lost_onset")
        w, sd = wind.get(st["id"]) or {}, sondes.get(st["id"]) or {}
        out.append({"id": st["id"], "name": site["name"] if site else nice(st["name"]),
                    "country": site.get("country") if site else None,
                    "area": site.get("area") if site else group, "site": st.get("site"),
                    "wind": w.get("system") or "unknown", "wind_from": w.get("from"),
                    "gps_pressure": sd.get("gps_pressure"),
                    "changes": [[c["date"], c["from"], c["to"], None if len(c["hours"]) > 1 else c["hours"][0]]
                                for c in sd.get("changes", [])],
                    "onset_change": w.get("system") == "gnss" and onset_change(onset, sd.get("changes", [])),
                    "control": bool(site and site.get("area") == "Control"),
                    "lat": st["lat"], "lon": st["lon"], "first": st.get("first"), "last": st.get("last"),
                    "measure": "affected" if aff else "lost", "onset": onset, "lost_onset": st.get("lost_onset"),
                    "base": st["baseline"].get("share_affected" if aff else "share_lost"),
                    "featured": featured(st, site is not None), "m0": m0, "n": n, "lost": lost, "cut": cut})
    last = max((s["last"] for s in out if s["last"]), default=None)
    return {"made": pub.get("made"), "through": last[:10] if last else None, "credit": pub.get("credit"),
            "licence": pub.get("licence"), "limits": pub.get("limits", []), "thresholds": pub.get("thresholds", {}),
            "wind_days": list(wind_days), "wind_credit": wind_credit, "sonde_types": types or {},
            "sonde_through": through,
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
    wf, hist = igra.read_registry(igra.WINDFINDING), igra.read_registry(igra.SONDE_HISTORY)
    doc = build(pub, sites, igra.load_wind_finding(igra.WINDFINDING, igra.SONDE_HISTORY), igra.load_sondes(),
                {c: t["label"] for c, t in hist.get("types", {}).items()}, hist.get("through"),
                wf.get("days", []), wf.get("credit"))
    out = os.path.join(site, "data", "igra", "history.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(doc, f, separators=(",", ":"), ensure_ascii=False)
    print(f"igra_site: {len(doc['stations'])} stations ({sum(s['featured'] for s in doc['stations'])} in the table), "
          f"soundings to {doc['through']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
