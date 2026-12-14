#!/usr/bin/env python3
"""swx_notices.py: space weather notices of two more authorities, as issued, for the space weather file (contract nf-swx/1).

Used by tools/swx_now.py. Standard library only.

  nrcan-swx-atom      Space Weather Canada (Natural Resources Canada, Canadian Space Weather Forecast Centre): the
                      "Space Weather Alerts" Atom feed. An entry lists what the centre had in effect when it was
                      issued: a major geomagnetic storm WATCH or WARNING, sometimes for a named zone of Canada, with a
                      start and an end in Eastern time, and notes of solar flares.
  sidc-rwc-products   SIDC, Royal Observatory of Belgium (RWC Belgium): the fast warning 'PRESTO' message, the start
                      and end of its "ALL QUIET" alert, and the daily bulletin on solar and geomagnetic activity
                      (flare, geomagnetic and proton forecast lines, and predicted 10 cm flux and Ap for three days).

Every notice is kept as issued and none is removed: one file per notice in release swx-notices-YYYY-MM (the month of
issue, UTC). An NRCan file holds one entry's own bytes from the feed, <entry> to </entry>; a SIDC file holds one
message's bytes from ":Issued:" to the end of its closing box, as SIDC's archive served them. The feed gives an entry
a new <id> at every read (its first ten digits are the issue time, the rest change), so an entry is known by its issue
time, and a kept file holds the id of the read that first saw it.

What is published is the authority's own statement: its words, its issue time, its validity window, its zone. Nothing
here turns a notice into a level of this project's own. A watch is the authority's forecast and stays labelled a
watch. Times an authority gives in local time (NRCan: EST or EDT) are converted to UTC and the words as issued are
kept beside them; a time that cannot be read as issued is left null, never guessed.

Neither authority states what a notice replaces. Each NRCan entry reads as the list of what was in effect at its issue
time (a later entry repeats a watch still in effect and leaves out a warning that has ended), so `follows` and
`superseded_by` give the order of issue; that reading is this project's and is said so in the file.
"""
import html
import json
import os
import re
import subprocess
import time
from datetime import datetime, timedelta, timezone

UTC = timezone.utc
REPO = "metacog-osint/noise-floor"
SITE_URL = "https://noisefloor.theintelligence.company"
NRCAN_FEED = "https://www.spaceweather.gc.ca/atom/feed-en.xml"
NRCAN_GLOSSARY = "https://www.spaceweather.gc.ca/info-gen/glossa-en.php"
NRCAN_TERMS = "https://www.canada.ca/en/transparency/terms.html"
NRCAN_NAME = "Space Weather Canada, Natural Resources Canada (Canadian Space Weather Forecast Centre)"
NRCAN_CREDIT = ('"Space Weather Alerts", Space Weather Canada, Natural Resources Canada. This is a copy of the version available at '
                + NRCAN_FEED)
NRCAN_LICENCE = ("Canada.ca terms and conditions: reproduction in whole or in part for non-commercial purposes, with the title, "
                 "the author and a statement that it is a copy of the version at its address")
SIDC_BASE = "https://www.sidc.be/spaceweatherservices/managed/services/archive/product/"
SIDC_TERMS = "https://www.astro.oma.be/en/information/data-policy/"
SIDC_NAME = "Solar Influences Data analysis Center (SIDC), Royal Observatory of Belgium, RWC Belgium"
SIDC_CREDIT = "Source: SIDC, Royal Observatory of Belgium (RWC Belgium), https://www.sidc.be/ (each notice gives its own address)"
SIDC_LICENCE = ("Royal Observatory of Belgium data policy: private, educational or scientific purposes, with the source "
                "address and the name of the project; commercial use only with written consent")
SIDC_PRODUCTS = {"presto": "Fast warning 'PRESTO' message", "quieta": '"ALL QUIET" alert',
                 "meu": "Daily bulletin on solar and geomagnetic activity"}
SOURCES = ("nrcan-swx-atom", "sidc-rwc-products")
NAME = re.compile(r"^(?:nrcan-swx_(\d{8}T\d{6})Z(-\d)?\.xml|sidc-(meu|presto|quieta)_(\d{8}T\d{4})Z(-\d)?\.txt)$")
FEED_ID = re.compile(rb"<id>[^<]*</id>")     # differs from one read of the feed to the next; left out when two copies are compared
ENTRY = re.compile(rb"<entry[\s>].*?</entry>", re.S)
ISSUED = re.compile(r"^:Issued:\s+(\d{4}) (\w{3}) (\d{1,2}) (\d{4}) UTC", re.M)
MONTHS = {m: i + 1 for i, m in enumerate("JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split())}
EASTERN = {"EST": -5, "EDT": -4}        # the two abbreviations NRCan prints; no other zone is read
_WHEN = r"\S+\s+\S+\s+\S+\s+\d{1,2}:\d{2}\s+[A-Z]{2,4}"
STATEMENT = re.compile(r"\bAn?\s+(?P<phen>[A-Za-z][A-Za-z -]*?)\s+(?P<type>WATCH|WARNING)\s+(?P<verb>is|was)\s+in\s+effect"
                       r"(?:\s+for\s+the\s+(?P<zone>[A-Za-z ,-]+?)\s+zones?)?\s+from\s+(?P<a>" + _WHEN + r")\s+to\s+(?P<b>" + _WHEN + r")")
FLARE = re.compile(r"\bA\s+solar\s+flare\s+erupted\s+on\s+(?P<t>" + _WHEN + r")")
ITEM_DAYS, FILE_DAYS, BULLETIN_DAYS = 7, 400, 14
NOTE = ("Notices of authorities other than NOAA and the ICAO centres, as each issued them. NRCAN: Space Weather Canada's alert "
        "feed (major geomagnetic storm watches and warnings for Canada, some for a named zone, and notes of solar flares). SIDC: "
        "the Royal Observatory of Belgium's fast warning 'PRESTO' message and its \"ALL QUIET\" alert. Each item carries the "
        "authority's own words (text), its issue time, and statements read from those words: type, the authority's name for the "
        "phenomenon, zone, valid_from and valid_to in UTC with the times as issued. A watch is the authority's forecast. in_force "
        "is true when the statement is in the authority's newest notice on file, is worded as in effect and its window holds the "
        "file's time; upcoming when the window has not begun. Neither authority states what a notice replaces: follows and "
        "superseded_by give the order of issue, read by this project. Nothing here is a level of this project's own.")
STATE = ("{} not read this run; the list comes from the notices kept earlier, so it is not a statement that nothing new "
         "was issued")


def iso(t):
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if t else None


def ts(s):
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


# ---- the store: one file per notice, bytes as served
def name_time(name):
    """The issue time in a store name, or None when the name is not one of this store's."""
    m = NAME.match(name)
    if not m:
        return None
    return datetime.strptime(m[1] or m[4], "%Y%m%dT%H%M%S" if m[1] else "%Y%m%dT%H%M").replace(tzinfo=UTC)


def tag_of(name):
    t = name_time(name)
    return f"swx-notices-{t:%Y-%m}"


def file_url(name):
    return f"https://github.com/{REPO}/releases/download/{tag_of(name)}/{name}"


def read_store(folder):
    """[(store name, bytes)] for every kept notice in the folder, oldest first."""
    names = sorted((n for n in os.listdir(folder) if name_time(n)), key=lambda n: (name_time(n), n)) if folder and os.path.isdir(folder) else []
    return [(n, open(os.path.join(folder, n), "rb").read()) for n in names]


def keep(folder, name, data):
    """Keep one notice. -> the name written, or None when the same notice is already on file (the same bytes; for a feed
    entry, the same bytes but for its <id>). A different text with the same issue time is kept beside the first as
    name-2, name-3: nothing is overwritten."""
    stem, ext = os.path.splitext(name)
    for k in range(1, 10):
        n = name if k == 1 else f"{stem}-{k}{ext}"
        p = os.path.join(folder, n)
        if not os.path.exists(p):
            open(p, "wb").write(data)
            return n
        if FEED_ID.sub(b"", open(p, "rb").read()).strip() == FEED_ID.sub(b"", data).strip():
            return None
    return None


def nrcan_entries(feed):
    """The feed's bytes -> [(store name, the entry's own bytes)]. Raises when the bytes are not the Atom feed."""
    if b"<feed" not in feed[:600] or b"</feed>" not in feed:
        raise RuntimeError(f"not the Atom feed ({len(feed)} bytes)")
    out = []
    for m in ENTRY.finditer(feed):
        e = nrcan_parse(m[0])
        if e:
            out.append((f"nrcan-swx_{ts(e['issued']):%Y%m%dT%H%M%S}Z.xml", m[0]))
    return out


def sidc_messages(data, code):
    """One archive answer (the latest message, or every message of a UTC day one after another) -> [(store name, bytes)]."""
    starts = [m.start() for m in re.finditer(rb"^:Issued:", data, re.M)]
    out = []
    for i, a in enumerate(starts):
        raw = data[a:starts[i + 1] if i + 1 < len(starts) else len(data)]
        piece = raw.decode("utf-8", "replace")
        m = ISSUED.match(piece)
        if not m or f"products/{code}" not in piece[:300]:
            continue
        try:
            t = datetime.strptime(f"{m[1]} {m[2]} {m[3]} {m[4]}", "%Y %b %d %H%M").replace(tzinfo=UTC)
        except ValueError:
            continue
        out.append((f"sidc-{code}_{t:%Y%m%dT%H%M}Z.txt", raw))
    return out


def capture(folder, getter, now, budget=20.0):
    """Read both authorities and keep every notice not yet in the folder.
    -> {"new": [names], "read": {source: time or None}, "errors": {source: text}}. Never raises: a source that fails or
    runs past the time budget is an entry in errors, and what was kept earlier stays."""
    os.makedirs(folder, exist_ok=True)
    out, t0 = {"new": [], "read": dict.fromkeys(SOURCES), "errors": {}}, time.monotonic()

    def fetch(url):
        left = budget - (time.monotonic() - t0)
        if left < 2:
            raise RuntimeError("time budget used")
        return getter(url, 1, min(8, left))

    def take(rows):
        for name, data in rows:
            n = keep(folder, name, data)
            if n:
                out["new"].append(n)
    try:
        rows = nrcan_entries(fetch(NRCAN_FEED))
        take(rows)
        out["read"]["nrcan-swx-atom"] = iso(now)
    except Exception as e:  # noqa: BLE001
        out["errors"]["nrcan-swx-atom"] = str(e)[:200]
    try:
        for code in SIDC_PRODUCTS:
            rows = sidc_messages(fetch(f"{SIDC_BASE}{code}/latest"), code)
            if not rows:
                raise RuntimeError(f"{code}: no message in the archive's answer")
            fresh = [n for n, d in rows if not os.path.exists(os.path.join(folder, n))]
            take(rows)
            for n in fresh:                 # a new message: also every message of its UTC day and of the day before,
                t = name_time(n)            # so two issued between runs are both kept
                for d in (t, t - timedelta(days=1)):
                    take(sidc_messages(fetch(f"{SIDC_BASE}{code}/{d.year}/{d.month}/{d.day}"), code))
        out["read"]["sidc-rwc-products"] = iso(now)
    except Exception as e:  # noqa: BLE001
        out["errors"]["sidc-rwc-products"] = str(e)[:200]
    return out


# ---- one kept file -> its notice
def _eastern(s):
    """'07 NOV 2026 21:30 EST' -> UTC datetime, or None when it is not a time as NRCan prints one."""
    m = re.fullmatch(r"(\d{1,2})\s+([A-Z]{3})\s+(\d{4})\s+(\d{1,2}):(\d{2})\s+([A-Z]{3})", " ".join(s.split()))
    if not m or m[2] not in MONTHS or m[6] not in EASTERN:
        return None
    try:
        return datetime(int(m[3]), MONTHS[m[2]], int(m[1]), int(m[4]), int(m[5]), tzinfo=UTC) - timedelta(hours=EASTERN[m[6]])
    except ValueError:
        return None


def _plain(markup):
    """The feed's HTML content -> its words: paragraphs on their own lines, tags dropped, entities read."""
    t = re.sub(r"(?i)</p\s*>|<br\s*/?>", "\n", markup or "")
    t = html.unescape(re.sub(r"<[^>]+>", "", t))
    return "\n".join(" ".join(line.split()) for line in t.splitlines() if line.strip())


def nrcan_statements(text):
    """Watch, warning and flare statements read from an alert's words, in the order written."""
    found = []
    for m in STATEMENT.finditer(text):
        a, b = _eastern(m["a"]), _eastern(m["b"])
        found.append((m.start(), {
            "type": m["type"].lower(), "phenomenon": " ".join(m["phen"].split()).lower(),
            "stated": f"{m['verb']} in effect", "zone": " ".join(m["zone"].split()).lower() if m["zone"] else None,
            "valid_from": iso(a), "valid_to": iso(b),
            "times_as_issued": f"{' '.join(m['a'].split())} to {' '.join(m['b'].split())}",
            "times_unread": [k for k, v in (("valid_from", a), ("valid_to", b)) if v is None] or None,
            "text": " ".join(m[0].split()) + "."}))
    for m in FLARE.finditer(text):
        t = _eastern(m["t"])
        found.append((m.start(), {"type": "solar flare", "phenomenon": "solar flare", "stated": "erupted", "zone": None,
                                  "event_time": iso(t), "times_as_issued": " ".join(m["t"].split()),
                                  "times_unread": None if t else ["event_time"], "text": " ".join(m[0].split()) + "."}))
    return [s for _, s in sorted(found, key=lambda x: x[0])]


def nrcan_parse(data):
    """One feed entry's bytes -> its notice, or None when it is not an alert entry with an id and an issue time."""
    text = data.decode("utf-8", "replace")

    def tag(name):
        m = re.search(rf"<{name}(?:\s[^>]*)?>(.*?)</{name}>", text, re.S)
        return html.unescape(m[1]).strip() if m else None
    updated = tag("updated")
    try:
        issued = datetime.fromisoformat(re.sub(r"Z$", "+00:00", updated))
    except (TypeError, ValueError):
        return None
    if issued.tzinfo is None or tag("content") is None:
        return None
    author = re.search(r"<author>.*?<name>(.*?)</name>", text, re.S)
    words = _plain(tag("content"))
    return {"id": f"NRCAN-{issued.astimezone(UTC):%Y%m%dT%H%M%S}Z", "issuer": "NRCAN", "issuer_name": NRCAN_NAME,
            "author": html.unescape(author[1]).strip() if author else None, "product": "alert",
            "product_name": "Space Weather Alerts", "title": tag("title"), "issued": iso(issued), "issued_as_written": updated,
            "text": words, "statements": nrcan_statements(words), "source": "nrcan-swx-atom",
            "source_url": NRCAN_FEED, "credit": NRCAN_CREDIT}


def _sidc_split(text):
    """A SIDC message -> (title from its opening box, body lines between the opening box and the closing one)."""
    lines = text.replace("\r", "").split("\n")
    rules = [i for i, x in enumerate(lines) if x.startswith("#---")]
    if len(rules) < 2:
        return None, lines[2:]
    title = " ".join(" ".join(x.strip("# ").split()) for x in lines[rules[0] + 1:rules[1]]).strip()
    end = rules[2] if len(rules) > 2 else len(lines)
    return title, lines[rules[1] + 1:end]


def sidc_parse(data, name):
    """One kept SIDC message -> its notice (presto, quieta) or its bulletin (meu), or None."""
    m = NAME.match(name)
    text = data.decode("utf-8", "replace")
    if not m or not m[3] or not ISSUED.match(text):
        return None
    code, t = m[3], name_time(name)
    title, body = _sidc_split(text)
    while body and not body[-1].strip():
        body.pop()
    out = {"id": f"SIDC-{code}-{t:%Y%m%dT%H%M}Z", "issuer": "SIDC", "issuer_name": SIDC_NAME, "product": code,
           "product_name": SIDC_PRODUCTS[code], "title": title or None, "issued": iso(t), "text": "\n".join(body),
           "statements": [], "source": "sidc-rwc-products",
           "source_url": f"{SIDC_BASE}{code}/{t.year}/{t.month}/{t.day}", "credit": SIDC_CREDIT}
    if code == "quieta":
        first = next((x.strip() for x in body if x.strip()), "")
        word = "start" if first.upper().startswith("START OF ALL QUIET") else "end" if first.upper().startswith("END OF ALL QUIET") else None
        if word:
            span = re.search(r"for\s+(the\s+next\s+.+?)\.", " ".join(" ".join(body).split()))
            out["statements"].append({"type": "all quiet", "phenomenon": "all quiet", "stated": word, "zone": None,
                                      "valid_from": iso(t) if word == "start" else None, "valid_to": None,
                                      "span_as_issued": span[1] if span and word == "start" else None, "text": first})
    if code == "meu":
        out["forecast"] = bulletin_forecast(body)
        out["observed"] = bulletin_observed(body)
    return out


def _day(s):
    try:
        return datetime.strptime(" ".join(s.split()), "%d %b %Y").strftime("%Y-%m-%d")
    except ValueError:
        return None


def bulletin_forecast(lines):
    """SIDC's own forecast lines, word for word, and its predicted 10 cm flux and Ap by day. All of it is a forecast."""
    out = {"solar_flares": None, "geomagnetism": None, "solar_protons": None, "days": []}
    keys = {"SOLAR FLARES": "solar_flares", "GEOMAGNETISM": "geomagnetism", "SOLAR PROTONS": "solar_protons"}
    for line in lines:
        m = re.match(r"^(SOLAR FLARES|GEOMAGNETISM|SOLAR PROTONS)\s*:\s*(.+?)\s*$", line)
        if m and out[keys[m[1]]] is None:
            out[keys[m[1]]] = m[2]
        m = re.match(r"^PREDICTIONS FOR (\d{1,2} \w{3} \d{4})\s+10CM FLUX:\s*(\d+|/+)\s*/\s*AP:\s*(\d+|/+)", line)
        if m and _day(m[1]):
            out["days"].append({"day": _day(m[1]), "f107": int(m[2]) if m[2].isdigit() else None, "ap": int(m[3]) if m[3].isdigit() else None})
    return out


def bulletin_observed(lines):
    """The bulletin's indices for the day before: 10 cm flux and estimated Ap, as SIDC printed them."""
    day = f107 = ap = None
    for line in lines:
        m = re.match(r"^SOLAR INDICES FOR (\d{1,2} \w{3} \d{4})", line)
        if m:
            day = _day(m[1])
        m = re.match(r"^10CM SOLAR FLUX\s*:\s*(\d+)", line)
        if m and day:
            f107 = int(m[1])
        m = re.match(r"^ESTIMATED AP\s*:\s*(\d+)", line)
        if m and day:
            ap = int(m[1])
    return {"day": day, "f107": f107, "ap_estimated": ap} if day else None


def collect(files, now):
    """[(store name, bytes)] -> (notices, bulletins), oldest first, each once, with its place in the order of issue and,
    for each statement, whether it is in force at `now` by the authority's own words and window."""
    notices, bulletins, seen = [], [], set()
    for name, data in files:
        n = nrcan_parse(data) if name.startswith("nrcan-") else sidc_parse(data, name)
        if not n:
            continue
        m = NAME.match(name)
        n["id"] += m[2] or m[5] or ""           # a second text with the same issue time: its id ends -2
        if n["id"] in seen:
            continue
        seen.add(n["id"])
        n["file"] = file_url(name)
        (bulletins if n["product"] == "meu" else notices).append(n)
    for rows in (notices, bulletins):
        rows.sort(key=lambda n: (n["issued"], n["id"]))
        last = {}
        for n in rows:
            k = (n["issuer"], n["product"])
            n["follows"], n["superseded_by"] = (last[k]["id"] if k in last else None), None
            if k in last:
                last[k]["superseded_by"] = n["id"]
            last[k] = n
        for n in rows:
            n["newest"] = n["superseded_by"] is None
    for n in notices:
        for s in n["statements"]:
            a, b = s.get("valid_from"), s.get("valid_to")
            if s["type"] in ("watch", "warning"):
                live = n["newest"] and s["stated"] == "is in effect" and bool(a) and bool(b) and now < ts(b)
                s["in_force"], s["upcoming"] = live and ts(a) <= now, live and now < ts(a)
            elif s["type"] == "all quiet":
                s["in_force"], s["upcoming"] = n["newest"] and s["stated"] == "start", False
            else:
                s["in_force"], s["upcoming"] = False, False
    return notices, bulletins


# ---- the block in current.json and the notices file
def source_entries(read, errors, now):
    return [{"id": "nrcan-swx-atom", "publisher": NRCAN_NAME, "licence": NRCAN_LICENCE, "credit": NRCAN_CREDIT,
             "url": NRCAN_FEED, "terms": NRCAN_TERMS, "fetched": read.get("nrcan-swx-atom"),
             "stale": not read.get("nrcan-swx-atom"), "error": errors.get("nrcan-swx-atom")},
            {"id": "sidc-rwc-products", "publisher": SIDC_NAME, "licence": SIDC_LICENCE, "credit": SIDC_CREDIT,
             "url": "https://www.sidc.be/", "terms": SIDC_TERMS, "fetched": read.get("sidc-rwc-products"),
             "stale": not read.get("sidc-rwc-products"), "error": errors.get("sidc-rwc-products")}]


def _brief(b):
    return {k: v for k, v in b.items() if k != "text"}


def build(files, now, read=None, errors=None):
    """-> (the `notices` block for current.json, the notices file, the two source entries)."""
    read, errors = read or {}, errors or {}
    notices, bulletins = collect(files, now)
    week, year, fortnight = iso(now - timedelta(days=ITEM_DAYS)), iso(now - timedelta(days=FILE_DAYS)), iso(now - timedelta(days=BULLETIN_DAYS))
    live = lambda n: any(s.get("in_force") or s.get("upcoming") for s in n["statements"])  # noqa: E731
    items = [n for n in notices if n["issued"] >= week or n["newest"] or live(n)]
    missing = [name for sid, name in (("nrcan-swx-atom", "Space Weather Canada's feed"), ("sidc-rwc-products", "SIDC's archive"))
               if not read.get(sid)]
    srcs = source_entries(read, errors, now)
    counts = {}
    for n in notices + bulletins:
        k = f"{n['issuer']} {n['product']}"
        counts[k] = counts.get(k, 0) + 1
    first = min((n["issued"] for n in notices + bulletins), default=None)
    block = {"note": NOTE, "file": f"{SITE_URL}/data/swx/notices.json",
             "read": {s: read.get(s) for s in SOURCES}, "on_file": counts, "on_file_from": first,
             "in_force_count": sum(1 for n in notices for s in n["statements"] if s.get("in_force")),
             "items": sorted(items, key=lambda n: n["issued"], reverse=True),
             "bulletins": [_brief(b) for b in bulletins if b["newest"]]}
    if missing:
        block["state"] = STATE.format(" and ".join(missing))     # while this key is present, the list is not complete
    doc = {"contract": "nf-swx/1", "generated": iso(now), "note": NOTE,
           "reading": {"nrcan_watch": "Space Weather Canada's glossary: \"A Major Geomagnetic Storm WATCH is issued when conditions "
                                      "are favourable for the development of hazardous geomagnetic, and potentially ionospheric, "
                                      "activity that poses a threat to critical infrastructure and technology at or near the Earth. "
                                      "A Major Geomagnetic Storm WATCH indicates that geomagnetic activity is possible but does not "
                                      "mean severe activity is imminent.\"",
                       "nrcan_warning": "Space Weather Canada's glossary: \"A Major Geomagnetic Storm WARNING is an urgent alert "
                                        "issued when hazardous geomagnetic, and potentially ionospheric, activity that poses a "
                                        "significant threat to critical infrastructure and technology is occurring or imminent.\"",
                       "nrcan_zones": "Space Weather Canada's glossary: \"Canada has three zones of geomagnetic activity: the polar "
                                      "cap zone, the auroral zone, and the sub-auroral zone.\" A statement that names no zone has "
                                      "zone null.",
                       "nrcan_glossary": NRCAN_GLOSSARY,
                       "nrcan_times": "Space Weather Canada writes times in Eastern time (EST, UTC-5, or EDT, UTC-4). valid_from and "
                                      "valid_to are those times in UTC; times_as_issued keeps the words. A time that is not readable "
                                      "as issued is null and named in times_unread.",
                       "sidc_all_quiet": "SIDC's \"ALL QUIET\" alert starts with a message that it \"expects quiet Space Weather "
                                         "conditions for the next 48 hours or until further notice\" and ends with a message that it "
                                         "\"expects solar or geomagnetic activity to increase\".",
                       "sidc_bulletin": "forecast holds SIDC's own forecast lines word for word and its predicted 10 cm flux (sfu) and "
                                        "Ap for three days; observed holds its indices for the day before. Product description: "
                                        "https://www.sidc.be/products/meu",
                       "order": "follows and superseded_by give the order of issue for one authority and product. Neither "
                                "authority states what a notice replaces; reading a later Space Weather Canada entry as standing "
                                "in place of the earlier one is this project's reading of the feed."},
           "state": block.get("state"), "read": block["read"], "on_file": counts, "on_file_from": first,
           "store": f"https://github.com/{REPO}/releases?q=swx-notices",
           "store_note": "Every notice as issued, one file each, in releases swx-notices-YYYY-MM (month of issue, UTC); the file "
                         "key of each notice is its address.",
           "sources": srcs,
           "notices": sorted((n for n in notices if n["issued"] >= year), key=lambda n: n["issued"], reverse=True),
           "bulletins": sorted((b for b in bulletins if b["issued"] >= fortnight or b["newest"]), key=lambda b: b["issued"], reverse=True)}
    return block, doc, srcs


# ---- called by swx_now.py
def upload(folder, names, budget=90.0):
    """Send new notices to their month's release (gh CLI; needs GH_TOKEN and contents: write), newest month first. A file
    that could not be sent is removed from the folder, so a later run keeps and sends it again."""
    t0, by_tag = time.monotonic(), {}
    for n in names:
        by_tag.setdefault(tag_of(n), []).append(n)
    for tag in sorted(by_tag, reverse=True):
        paths = [os.path.join(folder, n) for n in by_tag[tag]]
        try:
            if time.monotonic() - t0 > budget:
                raise RuntimeError("time budget used")
            if subprocess.run(["gh", "release", "view", tag, "-R", REPO], capture_output=True, timeout=60).returncode != 0:
                subprocess.run(["gh", "release", "create", tag, "-R", REPO, "--title", f"Space weather notices {tag[-7:]}",
                                "--notes", "Space weather notices as issued, one file per notice. nrcan-swx_*.xml: entries of the "
                                f"\"Space Weather Alerts\" feed of Space Weather Canada, Natural Resources Canada; each is a copy of "
                                f"the version available at {NRCAN_FEED} (reproduced for non-commercial purposes under the Canada.ca "
                                "terms). sidc-*.txt: messages of the SIDC, Royal Observatory of Belgium (RWC Belgium), from its "
                                f"product archive at https://www.sidc.be/ (source: SIDC, Royal Observatory of Belgium; {SIDC_TERMS}).",
                                "--latest=false"], check=True, capture_output=True, timeout=60)
            subprocess.run(["gh", "release", "upload", tag, *paths, "-R", REPO, "--clobber"], check=True, capture_output=True, timeout=120)
        except Exception as e:  # noqa: BLE001
            print(f"::warning::swx_notices: {len(paths)} file(s) of {tag} not uploaded: {str(e)[:200]}")
            for p in paths:
                if os.path.exists(p):
                    os.remove(p)


def run(release_dir, cur, now, send=False, getter=None):
    """Keep the new notices, add the `notices` block and the two sources to the current file, and return the notices file
    (None when nothing could be built). Never raises: this must not stop the space weather file."""
    try:
        cap = capture(release_dir, getter, now) if getter else {"new": [], "read": {}, "errors": {}}
        for sid, err in cap["errors"].items():
            print(f"::warning::swx_notices: {sid} not read: {err}")
        if send and cap["new"]:
            upload(release_dir, cap["new"])
        block, doc, srcs = build(read_store(release_dir), now, cap["read"], cap["errors"])
        cur["notices"] = block
        cur.setdefault("sources", []).extend(srcs)
        print(f"swx_notices: {len(doc['notices'])} notices and {len(doc['bulletins'])} bulletins in the file; {len(cap['new'])} new; "
              f"{block['in_force_count']} statement(s) in force")
        return doc
    except Exception as e:  # noqa: BLE001
        print(f"::warning::swx_notices: notices not built: {str(e)[:200]}")
        return None


def write(out_dir, doc):
    """The notices file beside current.json."""
    if doc:
        json.dump(doc, open(os.path.join(out_dir, "notices.json"), "w", encoding="utf-8", newline="\n"), ensure_ascii=False,
                  separators=(",", ":"))
