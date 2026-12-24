"""layer_ages.py: the newest data of the measurements that tools/board.py's freshness rows did not cover.

ROWS has the shape of LAYERS in tools/board.py: (key, name, value, unit, allowed age). values() gives those values from the
release files and the site files of this update. watch_rows() gives one row per official notice source from
watch-status.json (release declared-data), which the daily notice watcher writes.

Allowed ages are the usual lag plus about one missed run. The day files of soundings and military air come 13 to 22 hours
after the UTC day ends, so 3 days; the weekly sounding history 14 days, as for the other weekly table. A NOTAM day file is
uploaded again each time a notice is revised, so its upload time says nothing about lag: the newest day in its index is used.
"""
import json
import os
import re

ROWS = [
    ("gps_tests", "Announced US GPS tests", "gps_tests_updated", "hours", 48),
    ("notams", "Notices to airmen that name GNSS", "notams_day", "days", 3),
    ("sonde", "Weather balloons near watched areas", "sonde_day", "days", 3),
    ("wmo_sonde", "Weather balloons, reports worldwide", "wmo_sonde_day", "days", 3),
    ("igra", "Weather balloons, wind-loss history", "igra_made", "days", 14),
    ("milair", "Military aircraft", "milair_day", "days", 3),
    ("swx", "Space weather readings", "swx_generated", "hours", 6),
    ("watch", "Watch on official notice sources", "watch_generated", "hours", 48),
]
WATCH_ALLOWED = 48       # hours: the watcher runs once a day


def _load(*path):
    try:
        with open(os.path.join(*path), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _newest_day(listing, release, name):
    """The newest day of a release's day files, by name: files the site update does not download count too."""
    rx = re.compile(r"(\d{4}-\d{2}-\d{2})\." + re.escape(name))
    days = [m.group(1) for tag, files in (listing or {}).items() if tag.startswith(release)
            for m in [rx.fullmatch(f[0]) for f in files] if m]
    return max(days, default=None)


def _swx(cur):
    """When the space weather file was made; None while NOAA's scales in it are not current, whatever the file's own age.
    One of NOAA's other feeds running late (Kp was, on 24 Dec 2026) does not count: the file says so itself."""
    noaa = next((s for s in (cur or {}).get("sources") or [] if s.get("id") == "noaa-swpc"), None) or {}
    scales = next((f for f in noaa.get("feeds") or [] if f.get("name") == "scales"), {"stale": True})
    return None if scales.get("stale") else cur.get("generated")


def values(release, site):
    """{value name: day or time, or None when there is nothing}."""
    release = release or ""
    listing = _load(release, "release-listing.json")
    get = lambda doc, key: doc.get(key) if isinstance(doc, dict) else None  # noqa: E731
    return {"gps_tests_updated": get(_load(release, "faa_gps_tests.json"), "updated"),
            "notams_day": max(get(_load(release, "gnss-notams-index.json"), "days") or {}, default=None),
            "sonde_day": _newest_day(listing, "sonde-data", "sonde.json"),
            "wmo_sonde_day": _newest_day(listing, "wmo-sonde-data", "wmo-sonde.json"),
            "igra_made": get(_load(release, "igra-summary.json"), "made"),
            "milair_day": _newest_day(listing, "milair-data-", "milair.json"),
            "swx_generated": _swx(_load(site, "data", "swx", "current.json")),
            "watch_generated": get(_load(release, "watch-status.json"), "generated_at")}


def watch_rows(release, now, when):
    """A freshness row per official source the watcher reads; `when` turns text into a time (board._when). A closed source is no
    longer read, so it has no row. A watcher that has not run for WATCH_ALLOWED hours makes every row stale: it can't
    vouch for any of them."""
    doc = _load(release or "", "watch-status.json") or {}
    made = when(doc.get("generated_at"))
    dead = made is None or (now - made).total_seconds() > WATCH_ALLOWED * 3600
    rows = []
    for s in doc.get("sources") or []:
        if s.get("status") == "closed":
            continue
        t = when(s.get("last_ok"))
        age = None if t is None else int((now - t).total_seconds() // 3600)
        state = "stale" if dead else "missing" if t is None else "stale" if age > WATCH_ALLOWED else "ok"
        rows.append({"key": f"watch-{s['id']}", "name": s["name"], "newest": s.get("last_ok"), "unit": "hours",
                     "allowed": WATCH_ALLOWED, "age": age, "state": state})
    return rows
