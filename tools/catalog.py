#!/usr/bin/env python3
"""catalog.py: one machine-readable index of everything Noisefloor publishes, SITE/data/catalog.json.

  python3 tools/catalog.py RELEASE_DIR [SITE]   # at every site update, after tools/board.py
  python3 tools/catalog.py --check SITE         # exit 1 when a published file is in no entry (after the upload)

registry/datasets.json holds what a person writes: per dataset its title, meaning, what it can't see, file names, fields
with units, licence, credit and source register ids. This tool adds what is measured: the newest file and its URL, first
and last day, gaps, the usual publish time (from the release timestamps in RELEASE_DIR/release-listing.json, written by
tools/fetch_release_files.py) and the freshness state (from SITE/data/board.json, so the two can't disagree).

A release file or a file in SITE/data or SITE/feeds that no entry and no "not_listed" line covers goes into
"uncatalogued" and is named in a workflow warning; --check then fails. Standard library only. docs/catalog.md says how to
add a dataset.
"""
import json
import os
import re
import statistics
import sys
from datetime import date, datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFS = os.path.join(ROOT, "registry", "datasets.json")
SCHEMA = os.path.join(ROOT, "registry", "catalog.schema.json")
SITE_URL = "https://noisefloor.theintelligence.company"
REPO = "https://github.com/metacog-osint/noise-floor"
DOWNLOAD = REPO + "/releases/download"
LISTING = "release-listing.json"
VARS = {"day": r"\d{4}-\d{2}-\d{2}", "month": r"\d{4}-\d{2}", "year": r"\d{4}", "stamp": r"\d[0-9TZ:-]*",
        "cell": r"8[0-9a-f]{14}", "any": r".+",
        "area": r"(?:country|sea|region)-[a-z0-9-]+|unassigned"}
MEASURE_DAYS = 30          # newest day files the usual publish time is measured on
MAX_GAPS = 40              # gaps are listed one by one up to this many


def load(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def pattern(template):
    """A template such as '{day}.map.json' as a compiled full-match pattern. A name seen twice must match the same."""
    out, seen = "", set()
    for part in re.split(r"(\{\w+\})", template):
        if re.fullmatch(r"\{\w+\}", part):
            n = part[1:-1]
            out += f"(?P={n})" if n in seen else f"(?P<{n}>{VARS.get(n, '[^/]+')})"
            seen.add(n)
        else:
            out += re.escape(part)
    return re.compile(out + r"\Z")


def site_files(site):
    """Every published data file as its URL path, with its size: SITE/data, SITE/feeds and SITE/feed.xml."""
    atom = os.path.join(site, "feed.xml")
    out = {"/feed.xml": os.path.getsize(atom)} if os.path.exists(atom) else {}
    for top in ("data", "feeds"):
        for folder, _, names in os.walk(os.path.join(site, top)):
            for n in names:
                p = os.path.join(folder, n)
                out["/" + os.path.relpath(p, site).replace(os.sep, "/")] = os.path.getsize(p)
    return out


def _utc(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def _pct(v, q):
    v = sorted(v)
    return v[min(len(v) - 1, int(round(q * (len(v) - 1))))]


def publish_times(files):
    """When a day's file is usually up, from the upload times of the newest MEASURE_DAYS day files: {day: upload time}.
    A file uploaded again counts at its last upload. None for fewer than 5 days."""
    days = sorted(files)[-MEASURE_DAYS:]
    if len(days) < 5:
        return None
    lag = [(_utc(files[d]) - _utc(d + "T00:00:00Z") - timedelta(days=1)).total_seconds() / 3600 for d in days]
    med = statistics.median(lag)
    return {"hours_after_day_end_median": round(med, 1), "hours_after_day_end_p90": round(_pct(lag, 0.9), 1),
            "usual_time_utc": (datetime(2000, 1, 1) + timedelta(hours=med)).strftime("%H:%M"),
            "days_measured": len(days), "measured_from": days[0], "measured_to": days[-1]}


def gaps(days):
    have = set(days)
    d, last, out = date.fromisoformat(min(have)), date.fromisoformat(max(have)), []
    while d < last:
        if d.isoformat() not in have:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def files_of(d, listing, site):
    """The dataset's files, oldest first: [{"name", "url", "bytes", "published", "day"}]."""
    rows = []
    if d.get("release"):
        tag_re, name_re = pattern(d["release"]), pattern(d["file"])
        for tag, assets in listing.items():
            if not tag_re.match(tag):
                continue
            for name, size, created, *_ in assets:
                m = name_re.match(name)
                if m:
                    g = m.groupdict()
                    rows.append({"name": name, "url": f"{DOWNLOAD}/{tag}/{name}", "bytes": size, "published": created,
                                 "day": g.get("day"), "key": g.get("day") or g.get("month") or g.get("stamp") or ""})
    else:
        path_re = pattern(d["path"])
        for path, size in site.items():
            m = path_re.match(path)
            if m:
                g = m.groupdict()
                rows.append({"name": path, "url": SITE_URL + path, "bytes": size, "published": None, "day": g.get("day"),
                             "key": g.get("day") or g.get("month") or g.get("cell") or ""})
    return sorted(rows, key=lambda r: (r["key"], r["published"] or "", r["name"]))


def entry(d, defs, listing, site, fresh):
    rows = files_of(d, listing, site)
    out = {k: d[k] for k in ("id", "title", "group", "status", "meaning", "cannot_see")}
    if d.get("release"):
        out["kind"] = "release"
        out["url_template"] = f"{DOWNLOAD}/{d['release']}/{d['file']}"
        out["release_template"] = d["release"]
    else:
        out["kind"] = "site"
        out["url_template"] = SITE_URL + d["path"]
    out["format"] = d["format"]
    if d.get("copy_of"):
        out["copy_of"] = d["copy_of"]
    out["files"] = len(rows)
    newest = rows[-1] if rows else None
    out["newest"] = newest and {k: newest[k] for k in ("url", "day", "bytes", "published")}
    by_day = {r["day"]: r["published"] for r in rows if r["day"]}
    out["first_day"], out["last_day"] = (min(by_day), max(by_day)) if by_day else (None, None)
    missing = gaps(by_day) if by_day else []
    out["days_missing"] = len(missing)
    if 0 < len(missing) <= MAX_GAPS:
        out["missing"] = missing
    out["cadence"] = d["cadence"]
    # a release uploaded again as a whole (a changed method) says nothing about the usual time up to its last remade day
    remade_to = defs.get("remade_to", {}).get(d.get("release"), "")
    timed = {k: v for k, v in by_day.items() if k > remade_to}
    out["usual_publish"] = publish_times(timed) if d.get("release") and d["status"] == "live" else None
    f = fresh.get(d.get("freshness_key"))
    out["freshness"] = f and {k: f.get(k) for k in ("key", "state", "newest", "age", "allowed", "unit")}
    out["licence"], out["credit"] = defs["licences"][d["licence"]], defs["credits"][d["credit"]]
    out["sources"] = d["sources"]
    if d.get("doc"):
        out["method"] = SITE_URL + d["doc"] if d["doc"].startswith("/") else f"{REPO}/blob/main/{d['doc']}"
    if d.get("row_order"):
        out["row_order"] = d["row_order"]
    out["fields"] = d["fields"]
    return out


def uncatalogued(defs, listing, site):
    """Published files in no dataset and not on the exclusion list, as 'release/file' or a site path."""
    rel = [(pattern(d["release"]), pattern(d["file"])) for d in defs["datasets"] if d.get("release")]
    paths = [pattern(d["path"]) for d in defs["datasets"] if d.get("path")]
    skip_rel = [pattern(n["where"][8:]) for n in defs["not_listed"] if n["where"].startswith("release:")]
    skip_site = [pattern(n["where"][5:]) for n in defs["not_listed"] if n["where"].startswith("site:")]
    out = []
    for tag, assets in listing.items():
        assets = [a for a in assets if not any(p.match(f"{tag}/{a[0]}") for p in skip_rel)]
        if any(p.match(tag) for p in skip_rel):
            continue
        names = [n for t, n in rel if t.match(tag)]
        if not names and not assets:
            out.append(tag)
        out += [f"{tag}/{a[0]}" for a in assets if not any(n.match(a[0]) for n in names)]
    out += [p for p in site if not any(r.match(p) for r in paths + skip_site)]
    return sorted(out)


def build(defs, listing, site, board, now):
    fresh = {r["key"]: r for r in (board or {}).get("freshness_layers") or []}
    return {"version": defs["version"], "schema": SITE_URL + "/data/catalog.schema.json",
            "built_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "program": "noisefloor",
            "home": SITE_URL + "/data",
            "about": "Every dataset Noisefloor publishes. url_template names a file: replace {day} with a UTC day "
                     "(YYYY-MM-DD), {month} with YYYY-MM and {year} with YYYY. newest.url is ready to open. A freshness "
                     "state other than ok means the newest data is older than allowed, never that all is quiet; null "
                     "means its age is not tracked. usual_publish is measured from the upload times of the newest day "
                     "files. In fields, [] marks a list and {} an object keyed by name.",
            "datasets": [entry(d, defs, listing, site, fresh) for d in defs["datasets"]],
            "not_listed": defs["not_listed"], "uncatalogued": uncatalogued(defs, listing, site)}


# ---------------------------------------------------------------- the schema, checked without a library
TYPES = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}


def _is(v, t):
    if t in ("integer", "number"):
        return not isinstance(v, bool) and isinstance(v, int if t == "integer" else (int, float))
    return isinstance(v, TYPES[t])


def schema_errors(v, s, at="$"):
    """The parts of JSON Schema the catalog's schema uses: type, enum, pattern, required, properties,
    additionalProperties (false or a schema), items."""
    ts = s.get("type")
    ts = [ts] if isinstance(ts, str) else ts
    if ts and not any(_is(v, t) for t in ts):
        return [f"{at}: {type(v).__name__} is not {'/'.join(ts)}"]
    out = []
    if "enum" in s and v not in s["enum"]:
        out.append(f"{at}: {v!r} not in {s['enum']}")
    if "pattern" in s and isinstance(v, str) and not re.search(s["pattern"], v):
        out.append(f"{at}: {v!r} does not match {s['pattern']}")
    if isinstance(v, dict):
        out += [f"{at}: no {k}" for k in s.get("required", []) if k not in v]
        for k, x in v.items():
            sub = s.get("properties", {}).get(k, s.get("additionalProperties", {}))
            if sub is False:
                out.append(f"{at}: {k} is not in the schema")
            elif isinstance(sub, dict):
                out += schema_errors(x, sub, f"{at}.{k}")
    if isinstance(v, list) and "items" in s:
        for i, x in enumerate(v):
            out += schema_errors(x, s["items"], f"{at}[{i}]")
    return out


def main():
    a = sys.argv[1:]
    if len(a) == 2 and a[0] == "--check":
        c = load(os.path.join(a[1], "data", "catalog.json"))
        if c is None:
            sys.exit("::error::no data catalog was made (tools/catalog.py)")
        if c["uncatalogued"]:
            sys.exit("::error::published but not in registry/datasets.json: " + ", ".join(c["uncatalogued"][:20]))
        print(f"catalog: {len(c['datasets'])} datasets, every published file covered")
        return
    if len(a) not in (1, 2):
        sys.exit(__doc__)
    site_dir = a[1] if len(a) == 2 else os.path.join(ROOT, "site")
    listing = load(os.path.join(a[0], LISTING))
    if listing is None:
        sys.exit(f"no {LISTING} in {a[0]} (tools/fetch_release_files.py writes it)")
    schema = load(SCHEMA)
    out, out_schema = (os.path.join(site_dir, "data", n) for n in ("catalog.json", "catalog.schema.json"))
    for path in (out, out_schema):                                   # both list themselves, so both must exist first
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(schema, f, indent=1)
    cat = build(load(DEFS), listing, site_files(site_dir), load(os.path.join(site_dir, "data", "board.json")),
                datetime.now(timezone.utc))
    errors = schema_errors(cat, schema)
    if errors:
        os.remove(out)
        sys.exit("catalog does not match its schema: " + "; ".join(errors[:5]))
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(cat, f, separators=(",", ":"), ensure_ascii=False)
    empty = [d["id"] for d in cat["datasets"] if not d["files"]]
    print(f"catalog: {len(cat['datasets'])} datasets, {os.path.getsize(out) // 1024} KB; "
          f"{len(empty)} with no file yet: {', '.join(empty[:12]) or 'none'}")
    if cat["uncatalogued"]:
        print("::warning::published but not in registry/datasets.json: " + ", ".join(cat["uncatalogued"][:20]))


if __name__ == "__main__":
    main()
