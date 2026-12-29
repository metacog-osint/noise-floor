"""layer_ages.py: the newest data of the measurements that tools/board.py's freshness rows did not cover.

ROWS has the shape of LAYERS in tools/board.py: (key, name, value, unit, allowed age). values() gives those values from the
release files and the site files of this update. watch_rows() gives one row per official notice source from
watch-status.json (release declared-data), which the daily notice watcher writes.

Allowed ages are the usual lag plus about one missed run. The day files of soundings and military air come 13 to 22 hours
after the UTC day ends, so 3 days; the weekly sounding history 14 days, as for the other weekly table. A NOTAM day file is
uploaded again each time a notice is revised, so its upload time says nothing about lag: the newest day in its index is used.

The space weather builder writes its own files at the same update, after the release listing was taken, so their names are
read from the release folder as well. Measured from the upload times of 24 Nov to 24 Dec 2026, in hours after the UTC day
ended: COSMIC-2 regions 5; drops at ground stations 9 to 33; beacon counts 0 to 1, so 2 days. NOAA's 45-day forecast is
issued at 00 UTC and was kept 0 to 21 hours later; its 27-day outlook comes out on Mondays. Ships that stopped reporting:
the newest event had ended 3 to 5 days before. ESA posts Swarm days about 3 days late. Advisories and forecast solar storms can be absent for weeks, so their
time is when the source was last read. The Belgian centre issues a bulletin every day about 12:30 UTC, so the newest
notice on file shows its age even when one update could not reach the centre (5 of 26 could not).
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
    ("cosmic2", "GPS interference from orbit (COSMIC-2)", "cosmic2_day", "days", 3),
    ("swarm", "Added noise in the GPS bands (Swarm)", "swarm_day", "days", 5),
    ("ground_interference", "GPS signal drops at ground stations", "ground_interference_day", "days", 3),
    ("hf_beacons", "HF radio beacons heard", "hf_beacons_day", "days", 2),
    ("icao_advisories", "ICAO space weather advisories", "icao_read", "hours", 6),
    ("swx_notices", "Space weather notices from Canada and Belgium", "swx_notice_issued", "hours", 48),
    ("cme_forecasts", "NASA's forecasts of solar storms reaching Earth", "cme_read", "hours", 6),
    ("swpc_45day", "NOAA's 45-day space weather forecast", "swpc_45day_issued", "hours", 48),
    ("swpc_27day", "NOAA's 27-day space weather outlook", "swpc_27day_issued", "days", 8),
    ("aurora_geoelectric", "NOAA's aurora and geoelectric field models", "aurora_geoelectric_day", "days", 2),
    ("ais_off", "Ships that stopped reporting offshore", "ais_off_newest_end", "days", 6),
    ("radiation", "Ground neutron monitors", "radiation_newest", "hours", 6),
    ("geo_orbit", "Conditions at geostationary orbit", "geo_orbit_newest", "hours", 6),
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


def _newest_issue(listing, release, pattern):
    """The issue time in the newest matching file name, 'YYYY-MM-DDTHH:MMZ', from the listing and the release folder."""
    names = [f[0] for files in (listing or {}).values() for f in files]
    if release and os.path.isdir(release):
        names += os.listdir(release)
    stamps = [re.sub(r"\D", "", m.group(1))[:12] for m in map(re.compile(pattern).fullmatch, names) if m]
    s = max(stamps, default=None)
    return s and f"{s[:4]}-{s[4:6]}-{s[6:8]}T{s[8:10]}:{s[10:12]}Z"


def _read_at(cur, source):
    """When the space weather file last read a source; None when it could not at this update."""
    s = next((s for s in (cur or {}).get("sources") or [] if s.get("id") == source), {})
    return None if s.get("stale") else s.get("fetched")


def _newest_reading(rows):
    """The newest time of the instruments that are current."""
    return max((r["time"] for r in rows or [] if r.get("time") and not r.get("stale")), default=None)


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
    cur = _load(site, "data", "swx", "current.json") or {}
    aurora = get(_load(site, "data", "swx", "aurora-geoelectric", "index.json"), "days")
    issued = lambda pattern: _newest_issue(listing, release, pattern)  # noqa: E731
    return {"gps_tests_updated": get(_load(release, "faa_gps_tests.json"), "updated"),
            "notams_day": max(get(_load(release, "gnss-notams-index.json"), "days") or {}, default=None),
            "sonde_day": _newest_day(listing, "sonde-data", "sonde.json"),
            "wmo_sonde_day": _newest_day(listing, "wmo-sonde-data", "wmo-sonde.json"),
            "igra_made": get(_load(release, "igra-summary.json"), "made"),
            "milair_day": _newest_day(listing, "milair-data-", "milair.json"),
            "swx_generated": _swx(cur),
            "watch_generated": get(_load(release, "watch-status.json"), "generated_at"),
            "cosmic2_day": _newest_day(listing, "cosmic2-data", "cosmic2.json"),
            "swarm_day": _newest_day(listing, "swarm-data", "swarm.json"),
            "ground_interference_day": _newest_day(listing, "swx-data-", "ground-interference.json"),
            "hf_beacons_day": get(_load(site, "data", "swx", "hf-beacons.json"), "day"),
            "icao_read": _read_at(cur, "icao-swx-advisories"),
            "swx_notice_issued": issued(r"[a-z]+-[a-z]+_(\d{8}T\d{4,6}Z)\.(?:txt|xml)"),
            "cme_read": _read_at(cur, "donki-enlil"),
            "swpc_45day_issued": issued(r"(\d{4}-\d\d-\d\dT\d{4}Z)\.swpc-45day\.txt"),
            "swpc_27day_issued": issued(r"(\d{4}-\d\d-\d\dT\d{4}Z)\.swpc-27day\.txt"),
            "aurora_geoelectric_day": max((d["day"] for d in aurora or []), default=None),
            "ais_off_newest_end": get(get(_load(site, "data", "sea", "ais-off.json"), "window"), "newest_event_end"),
            "radiation_newest": _newest_reading(get(get(get(cur, "radiation"), "measured_neutron_monitors"), "stations")),
            "geo_orbit_newest": _newest_reading(get(get(get(cur, "geo"), "magnetopause"), "by_satellite"))}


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
