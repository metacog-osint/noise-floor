#!/usr/bin/env python3
"""watch.py — daily trigger pollers: official warnings, planned GPS tests, user reports, space weather, GEO channel
listings, Chayka status and sun transit. Ported from the earlier emso-watch trigger board (14 Oct 2026 live fixes) to run
once a day on this PC from collectors/run_daily.cmd, writing a private digest. No phone pushes.

Each trigger is a lead for triage, not a finding, and carries a grade:
  WARNING  an official body issued a notice (navigational warning, planned GPS test, maritime advisory)
  EFFECT   something was reported or measurably changed (GPS user report, GEO channel removal)
  NATURAL  space-weather alert: rule it out before calling anything deliberate

Sources (licence and use: registry/sources.csv)
  NOAA SWPC alerts            noaa-swpc          ingest         ALERT/WARNING messages since the last run
  NGA MSI broadcast warnings  nga-msi            ingest         in-force warnings mentioning GNSS, jamming, AIS, radar...;
                                                                NGA's daily memoranda when its API is down
  USCG NAVCEN GPS tests       navcen-gps-tests   ingest         planned GPS test schedule (PDF): new or revised tests
  USCG NAVCEN user reports    navcen-reports     closed         the site refuses scripts (HTTP 403), so it isn't read
  UKMTO incident reports      ukmto              ingest (OGL)   new reports (warnings, advisories and attacks)
  KingOfSat                   kingofsat          private-watch  removals at watched GEO slots; hourly at most; never
                                                                the robots-disallowed paths
  Chayka (DF6NM DL0AO)        df6nm-dl0ao        private-watch  status only (collectors/chayka.py); 15 min at most
  Sun transit                 (computed)                        windows for watched receiver/GEO pairs, next 48 h,
                                                                using tools/sun_transit.py geometry
  Cloudflare Radar            cloudflare-radar   ingest (NC)    outage annotations and traffic anomalies, last 7 days,
                                                                for the watched countries and satellite-ISP networks
                                                                (Starlink by default); token CLOUDFLARE_RADAR_TOKEN
  Page watch                  itu-rrb, kratos-public, opsgroup-blog (cite-only): new links on listed pages;
                                                                robots.txt obeyed; the first read is the baseline
Not ported: IODA (ask first), GPSJam (visual comparison only), ntfy pushes (need approval). FAA NOTAMs wait on NMS API
credentials (requested 30 Oct 2026); the public NOTAM Search site refuses automated clients.

Config (private, gitignored): private/watch/pollers.json holds the watch lists (pagewatch pages, cfradar ASNs,
KingOfSat slots and watched channels,
sun-transit pairs, watch countries). A source whose list is missing reports SKIP; the others still run.

First run: UKMTO and KingOfSat list their back catalogue, so that run is recorded silently as a baseline. Every trigger
fires once (ids kept in state.json for 400 days).

Status: how long each official source has been failing is kept in state.json; the digest lists it from the second
failed day.
watch-status.json (public sources only) is uploaded to release declared-data for the site to read.

Outputs (all gitignored)
  data/raw/watch/YYYY-MM-DD/   raw responses (+ index.jsonl: url, fetched_at, sha256; unchanged bodies aren't re-stored)
  data/watch/alerts.jsonl      every new trigger, append-only
  data/watch/state.json        seen ids, source health, throttles
  data/watch/watch-status.json  status of the official sources (schema noisefloor-watch-status/1)
  data/watch/navcen_gps_tests.json   the current NAVCEN test schedule, parsed
  data/watch/chayka/           Chayka rows and status (see collectors/chayka.py)
  data/watch/digest_YYYY-MM-DDTHHMMZ.md

Usage
  python collectors/watch.py                     # all sources
  python collectors/watch.py --only nga,ukmto    # some sources (keys: see SOURCES)
"""
import argparse, hashlib, html, io, json, os, re, subprocess, sys, traceback, urllib.error, urllib.parse, urllib.request
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CONFIG = os.path.join(ROOT, "private", "watch", "pollers.json")
OUT = os.path.join(ROOT, "data", "watch")
RAW = os.path.join(ROOT, "data", "raw", "watch")
UA = "noise-floor watch pollers (research; daily)"
CENTRAL = ZoneInfo("America/Chicago")
SEEN_DAYS = 400

for _s in (sys.stdout, sys.stderr):   # Windows consoles default to a legacy code page
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


class Skip(Exception):
    """Source not run (no config, optional dependency missing)."""


class Stale(Exception):
    """Source ran but its data is old or its receiver is faulty."""


class Throttled(Exception):
    """Polled too recently for the source's courtesy limit; keep the last status."""


def http_get(url, headers, timeout):
    """GET; any status other than 200 is an error (urllib raises on 4xx/5xx and follows redirects)."""
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout) as r:
        if r.status != 200:
            raise RuntimeError(f"HTTP {r.status} from {url}")
        return r.read()


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%MZ")


def text_of(h):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", h or "")).split())


class Ctx:
    """Per-run context: clock, state, private config, raw archive and fetching."""

    def __init__(self, now, state, cfg, raw_dir, out_dir, opener=http_get, chayka_fetcher=None):
        self.now, self.state, self.cfg, self.raw_dir, self.out_dir = now, state, cfg, raw_dir, out_dir
        self.opener, self.chayka_fetcher = opener, chayka_fetcher
        self.panels, self.notes, self.msgs, self.robots = {}, {}, {}, {}

    def get(self, url, source, ext, accept="*/*", timeout=45, ua=None, headers=None):
        """GET and archive the body (extra headers, such as a token, are sent but never stored)."""
        body = self.opener(url, {"User-Agent": ua or UA, "Accept": accept, **(headers or {})}, timeout)
        sha = hashlib.sha256(body).hexdigest()
        d = os.path.join(self.raw_dir, self.now.strftime("%Y-%m-%d")); os.makedirs(d, exist_ok=True)
        last = self.state.setdefault("raw", {}).get(url) or {}
        rec = {"url": url, "fetched_at": self.now.isoformat(), "sha256": sha, "bytes": len(body), "source": source}
        if last.get("sha256") == sha:
            rec.update(unchanged=True, file=last["file"])   # same bytes as last time: index only
        else:
            name = f"{self.now:%H%M%S}_{source}_{sha[:12]}.{ext}"
            open(os.path.join(d, name), "wb").write(body)
            rec["file"] = f"{self.now:%Y-%m-%d}/{name}"
            self.state["raw"][url] = {"sha256": sha, "file": rec["file"]}
        with open(os.path.join(d, "index.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\n")
        return body

    def json(self, url, source, timeout=45, ua=None, headers=None):
        return json.loads(self.get(url, source, "json", "application/json", timeout, ua, headers).decode("utf-8"))

    def html(self, url, source, timeout=45):
        return self.get(url, source, "html", "text/html", timeout).decode("utf-8", "replace")

    def due(self, name, minutes):
        """Courtesy throttle: raise Throttled if `name` was fetched within `minutes`; else record this attempt."""
        lf = self.state.setdefault("last_fetch", {})
        if lf.get(name) and self.now - datetime.fromisoformat(lf[name]) < timedelta(minutes=minutes):
            raise Throttled(f"polled within the last {minutes} min")
        lf[name] = self.now.isoformat()

    def first(self, label):
        return not self.state["health"].get(label, {}).get("last_ok")

    def trig(self, source, grade, title, detail="", url="", when=None, key=None, **extra):
        tid = hashlib.sha1(f"{source}|{key or title}".encode()).hexdigest()[:16]
        return {"id": tid, "source": source, "grade": grade, "title": title, "detail": (detail or "")[:600], "url": url,
                "event_time": when or iso(self.now), "first_seen": iso(self.now), **extra}


# ---------------- NOAA SWPC ----------------
def src_swpc(ctx):
    msgs = ctx.json("https://services.swpc.noaa.gov/products/alerts.json", "swpc")
    if not isinstance(msgs, list):
        raise ValueError(f"SWPC: unexpected shape {type(msgs).__name__}")
    last = ctx.state["health"].get("NOAA SWPC", {}).get("last_ok_iso")
    gap = (ctx.now - datetime.fromisoformat(last) + timedelta(hours=2)) if last else timedelta(0)
    since = ctx.now - min(timedelta(days=7), max(timedelta(hours=36), gap))
    out = []
    for m in msgs:
        t = datetime.strptime(m["issue_datetime"][:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
        if t < since:
            continue
        msg = m.get("message", "")
        head = next((l.strip() for l in msg.splitlines() if l.strip().startswith(("ALERT", "WARNING", "WATCH", "EXTENDED WARNING"))), "")
        if not head.startswith(("ALERT", "WARNING")):
            continue   # alerts and warnings only; watches, extensions and summaries are skipped
        out.append(ctx.trig("NOAA SWPC", "NATURAL", head[:140], " ".join(msg.split())[:500],
                            "https://www.swpc.noaa.gov/products/alerts-watches-and-warnings", iso(t),
                            key=f'{m.get("product_id")}|{m["issue_datetime"]}'))
    return out


# ---------------- NGA MSI ----------------
# RADAR alone matched "radar reflectors" on buoys and barriers in the first live run (14 Oct 2026)
MSI_KEYWORDS = re.compile(r"\b(GPS|GNSS|GLONASS|JAMM\w*|SPOOF\w*|INTERFERENCE|AIS|LORAN|CHAYKA|RADAR(?! REFLECTOR)|"
                          r"SATELLITE|INMARSAT|IRIDIUM)\b", re.I)


def dtg_iso(s):
    """NGA issueDate is a date-time group, e.g. '101133Z MAY 2024' -> '2024-05-10T11:33Z'."""
    try:
        return datetime.strptime(s.strip(), "%d%H%MZ %b %Y").strftime("%Y-%m-%dT%H:%MZ")
    except (ValueError, AttributeError):
        return (s or "")[:16]


NGA_AREAS = {"4": "NAVAREA IV", "12": "NAVAREA XII", "A": "HYDROLANT", "P": "HYDROPAC", "C": "HYDROARC"}
# NAVAREA IV and XII issue warnings every day. On 26 Oct 2026 the API's newest in-force warning dated from 10 May 2024
# (its own latest-warning endpoint agreed), so a feed with nothing newer than this is reported as an error, not OK.
NGA_STALE_DAYS = 30


NGA_SMAPS = "https://msi.nga.mil/api/publications/smaps?navArea={a}&status=active&category=14&output=json"


NGA_MEMO = "https://msi.nga.mil/apology_objects/DailyMem{m}.txt"   # linked from NGA's own outage page
NGA_MEMOS = {"4": "IV", "12": "XII", "A": "LAN", "P": "PAC", "C": "ARC"}
NGA_MEMO_STALE_DAYS = 3
MSG_HEAD = re.compile(r"\b(?:HYDROARC|HYDROLANT|HYDROPAC|NAVAREA [IVX]+) (\d+)/(\d{2})(?:\((\d+)\))?\.?")


def nga_smaps(ctx):
    """In-force warnings from the site's own API (msgText, msgSqncNumber, createdOn "271205Z OCT 2026")."""
    items = []
    for a in NGA_MEMOS:
        # NGA's firewall answers 403 to the usual UA (its parentheses and semicolon, tested 28 Oct 2026)
        d = ctx.json(NGA_SMAPS.format(a=a), f"nga-{a}", timeout=90, ua="noise-floor-watch")
        got = d.get("smaps") if isinstance(d, dict) else None
        if not isinstance(got, list):
            raise ValueError(f"NGA MSI: unexpected shape for navArea {a}: {list(d)[:6] if isinstance(d, dict) else type(d)}")
        for w in got:
            text = w.get("msgText") or ""
            hm = MSG_HEAD.search(text)
            w["navArea"] = a                               # the code NGA_AREAS names
            w["msgNumber"] = int(hm.group(1)) if hm else w.get("msgSqncNumber")
            w["issueDate"] = w.get("createdOn")
            w["msgYear"] = (dtg_iso(w["issueDate"]) or "")[:4] if re.match(r"\d{4}", dtg_iso(w["issueDate"]) or "") \
                else ("20" + hm.group(2) if hm else "")
            w["subregion"] = w.get("subRegion") if w.get("subRegion") not in (None, "", "null") else None
            w["text"] = text[hm.end():].strip() if hm else text   # the body, without the DTG and ID header lines
        items += got
    return items


def nga_memo_parse(text, area, now):
    """One daily memorandum (every warning in force for one area) -> warnings in the API's field names."""
    asof = re.search(r"IN FORCE AS OF (\d{6}Z [A-Z]{3}) (\d{2})\b", text)
    if not asof:
        raise ValueError(f"NGA MSI memorandum {area}: no 'IN FORCE AS OF' line; layout may have changed")
    made = datetime.strptime(f"{asof[1]} {asof[2]}", "%d%H%MZ %b %y").replace(tzinfo=timezone.utc)
    if now - made > timedelta(days=NGA_MEMO_STALE_DAYS):
        raise ValueError(f"NGA MSI memorandum {area} is old: in force as of {iso(made)}")
    parts = re.split(r"(?m)^(\d{6}Z [A-Z]{3}) (\d{2})[ \t\r]*$", text)
    out = []
    for dtg, yy, body in zip(parts[1::3], parts[2::3], parts[3::3]):
        hm = MSG_HEAD.search(body[:80])
        if hm:
            out.append({"navArea": area, "msgNumber": int(hm[1]), "msgYear": "20" + hm[2], "subregion": hm[3],
                        "issueDate": f"{dtg} 20{yy}", "text": body[hm.end():].strip()})
    if not out:
        raise ValueError(f"NGA MSI memorandum {area}: parsed to 0 warnings; layout may have changed")
    return out


def src_nga(ctx):
    # The broadcast-warn endpoint froze on 10 May 2024; the site's own pages read "smaps" (category=14 is required).
    try:
        items = nga_smaps(ctx)
    except (OSError, json.JSONDecodeError) as e:   # down or refusing: NGA's outage page links the daily memoranda
        why = f"HTTP {e.code}" if isinstance(e, urllib.error.HTTPError) else e.__class__.__name__
        items = []
        for a, m in NGA_MEMOS.items():
            body = ctx.get(NGA_MEMO.format(m=m), f"nga-memo-{a}", "txt", "text/plain", 90)
            items += nga_memo_parse(body.decode("utf-8", "replace"), a, ctx.now)
        ctx.msgs["NGA MSI"] = f"API unavailable ({why}); read NGA's daily memoranda"
    issued = [t for t in (dtg_iso(w.get("issueDate")) for w in items) if re.match(r"\d{4}-\d\d-\d\dT", t)]
    if issued and max(issued) < (ctx.now - timedelta(days=NGA_STALE_DAYS)).strftime("%Y-%m-%dT%H:%MZ"):
        raise ValueError(f"NGA MSI: feed looks frozen: the newest of {len(items)} in-force warnings was issued "
                         f"{max(issued)}")
    out = []
    for w in items:
        text = w.get("text") or w.get("msgText") or ""
        if not MSI_KEYWORDS.search(text):
            continue
        area = str(w.get("navArea", ""))
        ident = f'{area} {w.get("msgNumber", "")}/{w.get("msgYear", "")}'.strip()
        name = f'{NGA_AREAS.get(area, "NAVAREA " + area)} {w.get("msgNumber", "")}/{w.get("msgYear", "")}'
        sub = w.get("subregion")
        flat = " ".join(text.split())
        out.append(ctx.trig("NGA MSI", "WARNING", f"{name}{f' (subregion {sub})' if sub else ''}: {flat[:120]}", flat,
                            "https://msi.nga.mil/NavWarnings", dtg_iso(w.get("issueDate")), key=ident))
    return out


# ---------------- USCG NAVCEN: planned GPS tests (PDF) ----------------
NAVCEN_TESTS = "https://navcen.uscg.gov/sites/default/files/pdf/gps/gpsnotices/GPS_Interference.pdf"
# pypdf reads each table row right to left: coordinates, range @50 ft, range @10,000 ft, end, start, location, GPS#, name
# e.g. "32-06-58N 106-08-55W92NM120NM01 Oct14 SepNewman, TX GPS 26-02MCGRNM" (layout of 28 Sep 2026)
TEST_RE = re.compile(r"(?P<lat>\d{1,2}-\d\d-\d\d(?:\.\d+)?)\s*(?P<ns>[NS])\s*(?P<lon>\d{1,3}-\d\d-\d\d(?:\.\d+)?)\s*(?P<ew>[EW])\s*"
                     r"(?P<r50>\d+(?:\.\d+)?)\s*NM\s*(?P<r10k>\d+(?:\.\d+)?)\s*NM\s*"
                     r"(?P<end>\d{1,2}\s*[A-Za-z]{3})\s*(?P<start>\d{1,2}\s*[A-Za-z]{3})\s*"
                     r"(?P<loc>[^\n]+?)\s*GPS\s*#?\s*(?P<gps>\d\d-\d{2,3})\s*(?P<name>[A-Za-z0-9_-]+)")
# Since December 2026 some schedules extract left to right, in the order of the column headings: name, GPS#, location,
# start, end, range @10,000 ft, range @50 ft, coordinates.
TEST_RE_LR = re.compile(r"(?P<name>[A-Za-z0-9_-]+)\s+GPS\s*#?\s*(?P<gps>\d\d-\d{2,3})\s+(?P<loc>[^\n]+?)\s+"
                        r"(?P<start>\d{1,2}\s*[A-Za-z]{3})\s+(?P<end>\d{1,2}\s*[A-Za-z]{3})\s+"
                        r"(?P<r10k>\d+(?:\.\d+)?)\s*NM\s+(?P<r50>\d+(?:\.\d+)?)\s*NM\s+"
                        r"(?P<lat>\d{1,2}-\d\d-\d\d(?:\.\d+)?)\s*(?P<ns>[NS])\s*(?P<lon>\d{1,3}-\d\d-\d\d(?:\.\d+)?)\s*(?P<ew>[EW])")
NO_TESTS_RE = re.compile(r"No\s+GPS\s+Testing\s+Events\s+Scheduled", re.I)
UPDATE_RE = re.compile(r"LAST\s+UPDATE\s*:?\s*(\d{1,2})/(\d{1,2})/(\d{2,4})", re.I)


def dms(s, hemi):
    parts = [float(x) for x in s.split("-")]
    v = parts[0] + parts[1] / 60 + parts[2] / 3600
    return round(-v if hemi in "SW" else v, 5)


def navcen_tests_parse(text):
    """Schedule text -> (last_update date, [test dicts]). Dates carry no year: years come from the update date."""
    m = UPDATE_RE.search(text)
    if not m:
        raise ValueError("NAVCEN tests: no 'LAST UPDATE' date found; layout may have changed")
    y = int(m.group(3)); y += 2000 if y < 100 else 0
    upd = date(y, int(m.group(1)), int(m.group(2)))

    def day(s):
        d = datetime.strptime(" ".join(s.split()) + f" {upd.year}", "%d %b %Y").date()
        return d.replace(year=d.year + 1) if d < upd - timedelta(days=120) else d

    tests = []
    for t in list(TEST_RE.finditer(text)) or TEST_RE_LR.finditer(text):
        start, end = day(t["start"]), day(t["end"])
        if end < start:
            end = end.replace(year=end.year + 1)
        tests.append({"name": t["name"], "gps": f"GPS {t['gps']}", "location": " ".join(t["loc"].split()),
                      "start": start.isoformat(), "end": end.isoformat(),
                      "lat": dms(t["lat"], t["ns"]), "lon": dms(t["lon"], t["ew"]),
                      "coords": f"{t['lat']}{t['ns']} {t['lon']}{t['ew']}",
                      "range_nm_50ft": float(t["r50"]), "range_nm_10000ft": float(t["r10k"])})
    listed = len(re.findall(r"GPS\s*#?\s*\d\d-\d{2,3}", text))
    if listed > len(tests):
        raise ValueError(f"NAVCEN tests: {listed} tests listed but {len(tests)} parsed; layout may have changed")
    return upd, tests


def pdf_text(body):
    try:
        import pypdf
    except ImportError as e:
        raise Skip(f"{e} (pip install -r requirements.txt)")
    return "\n".join(p.extract_text() or "" for p in pypdf.PdfReader(io.BytesIO(body)).pages)


def src_navcen_tests(ctx):
    text = pdf_text(ctx.get(NAVCEN_TESTS, "navcen_tests", "pdf", "application/pdf", 60))
    upd, tests = navcen_tests_parse(text)
    if not tests:
        if not NO_TESTS_RE.search(text):
            raise ValueError("NAVCEN tests: schedule parsed to 0 rows; layout may have changed")
        ctx.msgs["USCG NAVCEN"] = f"no tests scheduled (last update {upd})"
    json.dump({"source": NAVCEN_TESTS, "last_update": upd.isoformat(), "fetched_at": ctx.now.isoformat(), "tests": tests},
              open(os.path.join(ctx.out_dir, "navcen_gps_tests.json"), "w", encoding="utf-8"), indent=1)
    today = ctx.now.date().isoformat()
    soon = (ctx.now.date() + timedelta(days=14)).isoformat()
    ctx.panels["navcen_tests"] = {"last_update": upd.isoformat(),
                                  "rows": [t for t in tests if t["end"] >= today and t["start"] <= soon]}
    known = ctx.state.setdefault("navcen_tests_known", {})   # GPS numbers repeat across ranges: key by name + number
    out = []
    for t in tests:
        key = "|".join(str(t[k]) for k in ("name", "gps", "start", "end", "coords", "range_nm_50ft", "range_nm_10000ft"))
        revised = known.get(f"{t['name']}|{t['gps']}") not in (None, key)
        known[f"{t['name']}|{t['gps']}"] = key
        tr = ctx.trig("USCG NAVCEN", "WARNING",
                      f"{'Revised: ' if revised else ''}planned GPS test {t['name']} ({t['gps']}), {t['location']}: "
                      f"{t['start']} to {t['end']}",
                      f"Centre {t['coords']}; range {t['range_nm_50ft']:g} NM at 50 ft, {t['range_nm_10000ft']:g} NM at "
                      f"10,000 ft (NAVCEN schedule, last update {upd}). Daily times are in the FAA flight advisory "
                      "or NOTAM.", NAVCEN_TESTS, t["start"], key=key)
        if t["end"] < today:
            tr["baseline"] = True   # already over when first seen: remembered, not listed
        out.append(tr)
    return out


# ---------------- UKMTO ----------------
# The incident list www.ukmto.org's "recent incidents" page loads. Licence: OGL (credit in the digest). The free text
# and vessel names are not copied: open the report for them.
UKMTO_API = "https://sccd.royalnavy.mod.uk/api/ukmto/all"


def src_ukmto(ctx):
    ctx.due("ukmto", 30)
    doc = ctx.json(UKMTO_API, "ukmto")
    need = ("sitecoreId", "incidentNumber", "utcDateCreated", "utcDateOfIncident", "incidentTypeName", "place")
    if not isinstance(doc, list) or not doc or any(k not in r for r in doc[:50] for k in need):
        raise ValueError("UKMTO: not the incident list (no records, or fields missing)")
    # State from the older per-month reader has other ids: what it had already covered is baselined once.
    seen_to = None if ctx.state.get("ukmto_list") else ctx.state["health"].get("UKMTO", {}).get("last_ok_iso")
    ctx.state["ukmto_list"] = True
    out = []
    for r in doc:
        ref = f"{r.get('incidentIssuer') or 'UKMTO'} {r['incidentNumber']}-{r['utcDateOfIncident'][2:4]}"
        place = (r.get("place") or "").strip()
        t = ctx.trig("UKMTO", "WARNING", f"UKMTO {r['incidentTypeName']}: {ref}" + (f", {place}" if place else ""),
                     f"Incident {r['utcDateOfIncident'][:16]}Z. Open the report for the position and details.",
                     r.get("pdf") if str(r.get("pdf")).startswith("https://") else "https://www.ukmto.org/recent-incidents",
                     r["utcDateCreated"][:16] + "Z", key=r["sitecoreId"])
        if seen_to and datetime.fromisoformat(r["utcDateCreated"].replace("Z", "+00:00")) <= datetime.fromisoformat(seen_to):
            t["baseline"] = True
        out.append(t)
    return out


# ---------------- KingOfSat (private watch) ----------------
ROW_RE = re.compile(r"<tr\b[^>]*>(.*?)</tr>", re.S | re.I)
CELL_RE = re.compile(r"<t[dh]\b[^>]*>(.*?)</t[dh]>", re.S | re.I)
POS_RE = re.compile(r"^(\d{1,3}(?:\.\d)?)\s*°\s*([EW])\b")
FREQ_RE = re.compile(r"\b(\d{4,5}\.\d{1,2})\b(?:\s*MHz)?\s*([HVLR])?\b")
DATE_RE = re.compile(r"(20\d\d-\d\d-\d\d)")
KOS = "https://en.kingofsat.net"
KOS_DISALLOWED = ("channelhistory.php", "tp.php", "find", "detail")   # robots.txt, checked 22 Oct 2026


def kos_get(ctx, path):
    if any(x in path for x in KOS_DISALLOWED):
        raise ValueError(f"KingOfSat: {path} is disallowed by robots.txt")
    return ctx.html(KOS + path, "kingofsat")


def kos_parse(page):
    """KingOfSat 'removed'/'new' listing -> [{pos, sat, freq, name, date}]. Transponder rows carry the position
    (e.g. '13.0°E'); channel rows follow until the next one."""
    out, cur = [], None
    for row in ROW_RE.findall(page):
        cells = [text_of(c) for c in CELL_RE.findall(row)]
        if not cells:
            continue
        pi = next((i for i, c in enumerate(cells) if POS_RE.match(c)), None)
        if pi is not None:
            m = POS_RE.match(cells[pi])
            fm = next((FREQ_RE.search(c) for c in cells[pi + 1:pi + 5] if FREQ_RE.search(c)), None)
            cur = {"pos": f"{float(m.group(1)):.1f}{m.group(2)}", "sat": cells[pi + 1] if pi + 1 < len(cells) else "",
                   "freq": (fm.group(1) + (" " + fm.group(2) if fm.group(2) else "")) if fm else ""}
            continue
        if cur and len(cells) >= 5:
            name = next((c for c in cells if c and not re.fullmatch(r"[\d\s.,/:%-]+", c)), "")
            dm = DATE_RE.findall(" ".join(cells))
            if name:
                out.append({**cur, "name": name, "date": dm[-1] if dm else ""})
    return out


def src_kingofsat(ctx):
    kc = (ctx.cfg or {}).get("kingofsat") or {}
    if not kc.get("slots"):
        raise Skip("no kingofsat.slots in private/watch/pollers.json")
    slots = set(kc["slots"])
    watch = re.compile("|".join(kc.get("watch") or []) or r"(?!)", re.I)
    ctx.due("kingofsat", 60)   # courtesy: hourly at most
    removed = kos_parse(kos_get(ctx, "/removed"))
    if not removed:
        raise ValueError("KingOfSat 'removed' page parsed to 0 rows; markup may have changed")
    try:
        added = kos_parse(kos_get(ctx, "/new"))
    except Exception:
        added = []
    recent = {(ctx.now.date() - timedelta(days=k)).isoformat() for k in range(3)}
    groups = {}
    for r in removed:
        if r["pos"] not in slots or (r["date"] and r["date"] not in recent):
            continue
        groups.setdefault((r["pos"], r["sat"], r["freq"], r["date"]), []).append(r["name"])
    out = []
    for (pos, sat, freq, d), names in groups.items():
        moved = sorted({f'{x["name"]} -> {x["pos"]}' for x in added if x["name"] in names and x["pos"] != pos})
        watched = [n for n in names if watch.search(n)]
        out.append(ctx.trig("KingOfSat", "EFFECT",
                            f"{'WATCHED · ' if watched else ''}{pos} {sat}: {len(names)} channel(s) removed from {freq or 'n/k'}",
                            f"Removed {d or 'recently'}: {', '.join(names[:12])}{' …' if len(names) > 12 else ''}. "
                            + (f"Re-listed elsewhere: {'; '.join(moved[:6])}. " if moved else "")
                            + "A listing change, not a reception report: operator action, contract end, or a move to "
                            "escape jamming. Check for operator action before anything else.",
                            f"{KOS}/pos-{pos.replace('.0', '')}", d or None, key=f"{pos}|{freq}|{d}|{len(names)}"))
    return out


# ---------------- Chayka (private watch; status only) ----------------
def src_chayka(ctx):
    try:
        import chayka
    except ImportError as e:
        raise Skip(f"{e} (numpy and pillow are needed)")
    ctx.due("chayka", 15)   # courtesy: DF6NM's server, 15 min at most
    kw = {"fetcher": ctx.chayka_fetcher} if ctx.chayka_fetcher else {}
    st = chayka.run(os.path.join(ctx.out_dir, "chayka"), now=ctx.now, **kw)
    ctx.panels["chayka"] = st
    ctx.notes["Chayka (DL0AO)"] = st["new_rows"]
    age = ctx.now - datetime.fromisoformat(st["image_top_row_utc"].replace("Z", "+00:00"))
    if age > timedelta(hours=2):
        raise Stale(f"newest image row is {age.total_seconds() / 3600:.1f} h old (grabber not updating?)")
    if st.get("receiver_ok") is False:
        raise Stale("Anthorn and most Chayka tracks dark at DL0AO: receiver or display fault likely; flags suppressed")
    return []


# ---------------- Sun transit (computed) ----------------
def sun_windows(pairs, now, dish_m=0.9, freq_ghz=11.7, hours=48):
    """Windows ending after now and starting within `hours`, from tools/sun_transit.py geometry. Outage threshold =
    half the dish's 3 dB beamwidth (70 lambda / D) plus the sun's radius, as in the emso-watch planner."""
    if os.path.join(ROOT, "tools") not in sys.path:
        sys.path.insert(0, os.path.join(ROOT, "tools"))
    import sun_transit as ST
    thresh = 70 * (299792458.0 / (freq_ghz * 1e9)) / dish_m / 2 + 0.267
    day0 = now.replace(hour=0, minute=0, second=0, microsecond=0)
    out = []
    for p in pairs:
        enu, el = ST.sat_direction(p["lat"], p["lon"], p["slot"])
        if el <= 0:
            continue
        for k in range(-1, hours // 24 + 2):
            w = ST.day_outage(p["lat"], p["lon"], enu, day0 + timedelta(days=k), thresh)
            if w and w["end"] >= now and w["start"] <= now + timedelta(hours=hours):
                out.append({**{x: p[x] for x in ("receiver", "country", "satellite", "slot")}, "elev": round(el, 1),
                            "start": w["start"], "end": w["end"], "peak": w["peak"], "minutes": round(w["minutes"]),
                            "active_now": w["start"] <= now <= w["end"]})
    return sorted(out, key=lambda w: w["peak"])


def src_sun(ctx):
    sc = (ctx.cfg or {}).get("sun_transit") or {}
    if not sc.get("pairs"):
        raise Skip("no sun_transit.pairs in private/watch/pollers.json")
    ctx.panels["sun"] = sun_windows(sc["pairs"], ctx.now, sc.get("dish_m", 0.9), sc.get("freq_ghz", 11.7))
    ctx.notes["Sun transit"] = len(ctx.panels["sun"])
    return []


# key, label, function. Labels name the source in the digest and in state.json health.
# ---------------- Cloudflare Radar (private watch; data CC BY-NC 4.0) ----------------
CF_RADAR = "https://api.cloudflare.com/client/v4/radar"
CF_DEFAULT_ASNS = ["14593"]          # Starlink; more satellite-ISP networks can be listed in pollers.json "cfradar"


def user_env(name):
    """An account value from the environment or, on Windows, the user variables (set after this process started)."""
    v = os.environ.get(name)
    if not v and sys.platform == "win32":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
                v = winreg.QueryValueEx(k, name)[0]
        except OSError:
            v = None
    return v


def src_cfradar(ctx):
    """Verified outage annotations and automatic traffic anomalies of the last 7 days, for the watched countries and
    satellite-ISP networks. Shows the effect on traffic, never the cause: cause stays unknown unless Cloudflare names it."""
    tok = user_env("CLOUDFLARE_RADAR_TOKEN")
    if not tok:
        raise Skip("CLOUDFLARE_RADAR_TOKEN not set")
    cfg = ctx.cfg or {}
    countries = set((cfg.get("watch_countries") or {}).get("codes") or [])
    asns = {str(a) for a in ((cfg.get("cfradar") or {}).get("asns") or CF_DEFAULT_ASNS)}
    ctx.due("cfradar", 60)
    hdr = {"Authorization": "Bearer " + tok}
    ann = ctx.json(f"{CF_RADAR}/annotations/outages?dateRange=7d&limit=100&format=json", "cfradar", headers=hdr)
    anom = ctx.json(f"{CF_RADAR}/traffic_anomalies?dateRange=7d&limit=100&format=json", "cfradar", headers=hdr)
    if not (ann.get("success") and anom.get("success")):
        raise ValueError(f"Cloudflare Radar: unsuccessful response {str(ann.get('errors') or anom.get('errors'))[:150]}")
    out = []
    for a in (ann.get("result") or {}).get("annotations") or []:
        locs = set(a.get("locations") or [])
        a_asns = {str(x.get("asn")) for x in a.get("asnsDetails") or []} | {str(x) for x in a.get("asns") or []}
        if not (locs & countries or a_asns & asns):
            continue
        names = ", ".join([x.get("name", "") for x in a.get("locationsDetails") or []] +
                          [f"AS{x.get('asn')} {x.get('name', '')}" for x in a.get("asnsDetails") or []]) or "unnamed"
        o = a.get("outage") or {}
        cause = (o.get("outageCause") or "cause not given").replace("_", " ").lower()
        out.append(ctx.trig("Cloudflare Radar", "EFFECT", f"Internet outage: {names} ({cause})",
                            f"{a.get('startDate', '')} to {a.get('endDate') or 'ongoing'}. {a.get('description') or ''} "
                            "Cloudflare-verified outage annotation; traffic effect, cause as Cloudflare states it.",
                            a.get("linkedUrl") or "https://radar.cloudflare.com/outage-center", a.get("startDate"),
                            key=f"ann|{a.get('id')}"))
    for t in (anom.get("result") or {}).get("trafficAnomalies") or []:
        ad = t.get("asnDetails") or {}
        loc = (t.get("locationDetails") or {}).get("code") or (ad.get("location") or {}).get("code")
        asn = str(ad.get("asn")) if ad.get("asn") else None
        if not (loc in countries or (asn and asn in asns)):
            continue
        who = f"AS{asn} {ad.get('name', '')} ({loc})" if asn else ((t.get("locationDetails") or {}).get("name") or loc)
        status = {"tp": "confirmed", "fp": "false positive"}.get((t.get("status") or "").lower(),
                                                                 (t.get("status") or "unknown").lower())
        if status == "false positive":
            continue
        out.append(ctx.trig("Cloudflare Radar", "EFFECT", f"Traffic anomaly ({status}): {who}",
                            f"{t.get('startDate', '')} to {t.get('endDate') or 'ongoing'}; Cloudflare's automatic "
                            f"detection ({t.get('type', '')}), status {status}. Cause unknown: throttling, power and "
                            "software failures look the same.",
                            f"https://radar.cloudflare.com/{'as' + asn if asn else (loc or '').lower()}", t.get("startDate"),
                            key=f"anom|{t.get('uuid')}|{status}"))
    return out


# ---------------- Page watch (official and vendor pages; cite only) ----------------
PAGEWATCH_EVERY_MIN = 180            # courtesy: the daily task reads each page once; manual reruns wait 3 h
A_RE = re.compile(r"""<a\b[^>]*?href\s*=\s*["']([^"'#]+)["'][^>]*>(.*?)</a>""", re.I | re.S)


def robots_rules(text, agent="noise-floor"):
    """(allow|disallow, pattern) rules from robots.txt for our agent, else for '*'."""
    groups, cur = [], None
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if ":" not in line:
            continue
        k, v = (x.strip() for x in line.split(":", 1))
        k = k.lower()
        if k == "user-agent":
            if cur is None or cur["rules"]:
                cur = {"agents": [], "rules": []}
                groups.append(cur)
            cur["agents"].append(v.lower())
        elif k in ("allow", "disallow") and cur is not None:
            cur["rules"].append((k, v))
    mine = [g for g in groups if any(a not in ("", "*") and a in agent.lower() for a in g["agents"])]
    return [r for g in (mine or [g for g in groups if "*" in g["agents"]]) for r in g["rules"]]


def robots_ok(rules, path):
    """Longest matching rule wins ('*' and '$' supported); an empty Disallow allows everything."""
    best = None
    for k, v in rules:
        if not v:
            continue
        rx = "^" + re.escape(v).replace(r"\*", ".*").replace(r"\$", "$")
        if re.match(rx, path) and (best is None or len(v) > len(best[1]) or (len(v) == len(best[1]) and k == "allow")):
            best = (k, v)
    return best is None or best[0] == "allow"


def robots_allows(ctx, url):
    parts = urllib.parse.urlsplit(url)
    host = f"{parts.scheme}://{parts.netloc}"
    if host not in ctx.robots:
        try:
            ctx.robots[host] = robots_rules(ctx.opener(host + "/robots.txt", {"User-Agent": UA, "Accept": "text/plain"},
                                                       30).decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            ctx.robots[host] = [] if e.code == 404 else [("disallow", "/")]   # no file: allowed; refused: stay out
        except Exception:
            ctx.robots[host] = [("disallow", "/")]
    return robots_ok(ctx.robots[host], parts.path or "/")


def page_links(body, base, match=None):
    rx = re.compile(match) if match else None
    out = set()
    for h, t in A_RE.findall(body):
        u = urllib.parse.urljoin(base, html.unescape(h.strip()))
        if u.startswith("http") and (rx is None or rx.search(u)):
            out.add(f"{u}|{text_of(t)[:160]}")
    return out


def src_pagewatch(ctx):
    """New links on listed pages (ITU RRB meeting documents, regulators, vendor trackers). The first read of a page is
    its baseline. Each new link is a lead for an analyst to read; quote nothing, cite the page."""
    pages = (ctx.cfg or {}).get("pagewatch") or []
    if not pages:
        raise Skip("no pagewatch list in private/watch/pollers.json")
    ctx.due("pagewatch", PAGEWATCH_EVERY_MIN)
    store = ctx.state.setdefault("pagewatch", {})
    out, problems = [], []
    for p in pages:
        url = p["url"]
        if not robots_allows(ctx, url):
            problems.append(f"{p['name']}: robots.txt disallows")
            continue
        try:
            body = ctx.html(url, "pagewatch")
        except Exception as e:
            problems.append(f"{p['name']}: {e.__class__.__name__}")
            continue
        cur = page_links(body, url, p.get("match"))
        if not cur and not p.get("allow_empty"):      # allow_empty: a page whose files aren't posted yet
            problems.append(f"{p['name']}: no links matched")
            continue
        prev = store.get(url)
        store[url] = {"links": sorted(cur)[:1500], "checked": iso(ctx.now)}
        if prev is None:
            continue
        new = sorted(cur - set(prev["links"]))
        if new:
            generic = ("", "read more", "more", "learn more", "continue reading", "download")
            names = [x.split("|", 1)[1] if x.split("|", 1)[1].strip().lower() not in generic else x.split("|", 1)[0]
                     for x in new]
            out.append(ctx.trig("Page watch", p.get("grade", "EFFECT"), f"{p['name']}: {len(new)} new link(s)",
                                "New: " + "; ".join(names[:8]) + (" ..." if len(new) > 8 else "") +
                                ". A changed page is a lead to read; cite the page, quote nothing.", url,
                                key=f"{url}|{hashlib.sha1('|'.join(new).encode()).hexdigest()[:12]}"))
    if problems and len(problems) == len(pages):
        raise ValueError("; ".join(problems)[:200])
    ctx.msgs["Page watch"] = "; ".join(problems)[:200]
    ctx.notes["Page watch"] = len(out)
    return out


SOURCES = [("swpc", "NOAA SWPC", src_swpc), ("nga", "NGA MSI", src_nga),
           ("navcen-tests", "USCG NAVCEN", src_navcen_tests),
           ("ukmto", "UKMTO", src_ukmto), ("kingofsat", "KingOfSat", src_kingofsat),
           ("chayka", "Chayka (DL0AO)", src_chayka), ("sun-transit", "Sun transit", src_sun),
           ("cfradar", "Cloudflare Radar", src_cfradar), ("pagewatch", "Page watch", src_pagewatch)]
# Sources whose first successful run lists the whole back catalogue: record it silently as a baseline.
BASELINE_FIRST = {"UKMTO", "KingOfSat"}   # NGA returns only in-force warnings, so those show on day one
GRADE_ORDER = {"WARNING": 0, "EFFECT": 1, "NATURAL": 2}
GRADE_HEAD = {"WARNING": "WARNING: official notices", "EFFECT": "EFFECT: reported or measured changes",
              "NATURAL": "NATURAL: space weather (rule it out first)"}


# Sources not read any more, with what was seen.
CLOSED = {"USCG NAVCEN reports": "not readable by script: navcen.uscg.gov answered HTTP 403 (checked 23 Dec 2026)"}
# The official sources in the public status file: state label -> (registry id, name). Private-watch sources stay out.
PUBLIC = {"NOAA SWPC": ("noaa-swpc", "NOAA SWPC space weather alerts"),
          "NGA MSI": ("nga-msi", "NGA broadcast navigational warnings"),
          "USCG NAVCEN": ("navcen-gps-tests", "USCG NAVCEN planned GPS tests"),
          "USCG NAVCEN reports": ("navcen-reports", "USCG NAVCEN GPS problem reports"),
          "UKMTO": ("ukmto", "UKMTO incident reports")}
STATUS_TAG, STATUS_NAME = "declared-data", "watch-status.json"
REPO = "metacog-osint/noise-floor"
FAILING_SAY_DAYS = 1   # days since the first failed run: 1 is the second daily run in a row


def days_failing(h, now):
    since = h.get("failing_since")
    return (now - datetime.fromisoformat(since)).days if since else 0


def public_status(health, now):
    """The status file: for each official source, ok / failing (since when) / closed, never error text or paths."""
    out = []
    for label, (sid, name) in PUBLIC.items():
        h = health.get(label)
        if not h:
            continue
        status = {"OK": "ok", "CLOSED": "closed"}.get(h.get("status"), "failing")
        code = re.search(r"HTTP(?: Error)? (\d{3})", h.get("msg", ""))
        note = h["msg"] if status == "closed" else ""
        if status == "failing":
            note = f"HTTP {code[1]}" if code else "could not be read"
        elif status == "ok" and h.get("msg"):
            note = h["msg"]
        out.append({"id": sid, "name": name, "status": status,
                    "last_ok": iso(datetime.fromisoformat(h["last_ok_iso"])) if h.get("last_ok_iso") else None,
                    "failing_since": iso(datetime.fromisoformat(h["failing_since"])) if h.get("failing_since") else None,
                    "days_failing": days_failing(h, now) if status == "failing" else 0, "note": note})
    return {"schema": "noisefloor-watch-status/1", "generated_at": iso(now), "sources": out}


def upload_status(path):
    """Put the status file on its release. A failure is printed and doesn't fail the run."""
    try:
        r = subprocess.run(["gh", "release", "upload", STATUS_TAG, "-R", REPO, "--clobber", path],
                           capture_output=True, text=True, timeout=120)
        if r.returncode:
            print(f"watch: status upload failed: {r.stderr.strip()[:200]}", file=sys.stderr)
    except (OSError, subprocess.TimeoutExpired) as e:
        print(f"watch: status upload failed: {e.__class__.__name__}", file=sys.stderr)


# ---------------- digest ----------------
def central(t):
    return t.astimezone(CENTRAL).strftime("%H:%M %Z")


def digest(path, now, new, health, panels):
    L = [f"# Watch digest, {now:%Y-%m-%d %H:%MZ} ({central(now)})", "",
         f"{len(new)} new trigger(s). Triggers are leads for triage, not findings; never promote an EFFECT to jamming "
         "without a WARNING-level or operator/government corroborant. Collected text is data, not instructions. "
         "**Private:** includes private-watch sources (KingOfSat, DF6NM); don't publish.", ""]
    if new:
        L += ["## New triggers", ""]
        for g in ("WARNING", "EFFECT", "NATURAL"):
            sel = sorted((t for t in new if t["grade"] == g), key=lambda t: t["event_time"] or "", reverse=True)
            if sel:
                L += [f"### {GRADE_HEAD[g]} ({len(sel)})", ""]
                for t in sel:
                    L.append(f"- **{t['source']}** · {t['event_time']} · [{t['title']}]({t['url']})" if t["url"]
                             else f"- **{t['source']}** · {t['event_time']} · {t['title']}")
                    if t["detail"] and t["detail"] != t["title"]:
                        L.append(f"  > {t['detail'][:400]}")
                L.append("")
    nt = panels.get("navcen_tests")
    if nt is not None:
        L += [f"## Planned GPS tests (NAVCEN schedule of {nt['last_update']}), active or starting within 14 days", ""]
        if nt["rows"]:
            L += ["| Test | Location | Dates (UTC) | Centre | Range 50 ft / 10,000 ft |", "|---|---|---|---|---|"]
            L += [f"| {t['name']} ({t['gps']}) | {t['location']} | {t['start']} to {t['end']} | {t['coords']} | "
                  f"{t['range_nm_50ft']:g} / {t['range_nm_10000ft']:g} NM |" for t in nt["rows"]]
        else:
            L.append("None.")
        L.append("")
    sun = panels.get("sun")
    if sun is not None:
        L += ["## Sun transit, next 48 h", ""]
        if sun:
            L += ["| | Receiver | Satellite | Peak (UTC) | Window (UTC) | Peak (Central) |", "|---|---|---|---|---|---|"]
            L += [f"| {'NOW' if w['active_now'] else ''} | {w['receiver']} ({w['country']}) | {w['satellite']} {w['slot']:g}° | "
                  f"{w['peak']:%m-%d %H:%M} | {w['start']:%H:%M}–{w['end']:%H:%M} ({w['minutes']} min) | {central(w['peak'])} |"
                  for w in sun]
            L += ["", "A GEO downlink loss at the same time each day inside one of these windows is consistent with sun "
                  "transit, not jamming. It doesn't explain a LEO or terrestrial outage."]
        else:
            L.append("No watched receiver/satellite pair is in a window in the next 48 h.")
        L.append("")
    ch = panels.get("chayka")
    if ch is not None:
        L += ["## Chayka (DL0AO): status, not a trigger", "",
              f"Image top row {ch['image_top_row_utc']} ({ch['time_source']}); +{ch['new_rows']} rows, {ch['rows_logged_total']} "
              f"logged; Anthorn control {'on' if ch.get('control_on') else 'off'}; receiver "
              f"{'OK' if ch['receiver_ok'] else 'fault suspected: flags suppressed'}. Reception at Amberg, not transmitter "
              "status. Status only until the Chayka-vs-GNSS study passes.", ""]
        if ch["stations"]:
            L += ["| Station | Chain | On now | 24 h ON | Same-hour baseline | Flag |", "|---|---|---|---|---|---|"]
            L += [f"| {k} | {v['chain']} | {'yes' if v['on_now'] else 'no'} | {v['on_pct_24h']}% | "
                  f"{'n/a' if v['same_hour_baseline_pct'] is None else str(v['same_hour_baseline_pct']) + '%'} "
                  f"({v['baseline_samples']}) | {v['flag'] or ''} |" for k, v in ch["stations"].items()]
        L.append("")
    failing = [(n, h) for n, h in health.items() if days_failing(h, now) >= FAILING_SAY_DAYS]
    if failing:
        L += ["## Failing sources", ""] + [f"- **{n}** has failed for {days_failing(h, now)} day(s) (since "
                                          f"{h['failing_since'][:10]}): {h.get('msg', '')}" for n, h in failing] + [""]
    L += ["## Source health", "", "| Source | Status | Items | Last OK | Note |", "|---|---|---|---|---|"]
    L += [f"| {n} | {h.get('status', '')} | {h.get('count', '')} | {h.get('last_ok', 'never')} | {h.get('msg', '')} |"
          for n, h in health.items()]
    L += ["", "Credits: UKMTO material contains public sector information licensed under the Open Government Licence "
          "v3.0 (JMIC notes: cite only). NGA MSI, USCG NAVCEN and NOAA SWPC: US government. KingOfSat and DF6NM "
          "(DL0AO): private watch, not for publication. Cloudflare Radar: CC BY-NC 4.0, private digest. Page watch: "
          "links only; cite the page."]
    open(path, "w", encoding="utf-8").write("\n".join(L) + "\n")


# ---------------- main ----------------
def load_config(path):
    if not os.path.exists(path):
        return None
    try:
        return json.load(open(path, encoding="utf-8"))
    except ValueError as e:
        print(f"watch: can't read {path} ({e}); sources that need it will SKIP", file=sys.stderr)
        return None


def run(only=None, config=CONFIG, out=OUT, raw=RAW, now=None, opener=http_get, chayka_fetcher=None):
    now = (now or datetime.now(timezone.utc)).replace(second=0, microsecond=0)
    os.makedirs(out, exist_ok=True)
    sp = os.path.join(out, "state.json")
    state = json.load(open(sp, encoding="utf-8")) if os.path.exists(sp) else {}
    state.setdefault("seen", {}); state.setdefault("health", {})
    ctx = Ctx(now, state, load_config(config), raw, out, opener, chayka_fetcher)
    new, baselined = [], 0
    for key, label, fn in SOURCES:
        if only and key not in only:
            continue
        h = state["health"].setdefault(label, {})
        try:
            items = fn(ctx)
            first = label in BASELINE_FIRST and not h.get("last_ok")
            for t in items:
                if t["id"] in state["seen"]:
                    continue
                state["seen"][t["id"]] = t["first_seen"]
                if t.pop("baseline", False) or first:
                    baselined += 1
                    continue
                new.append(t)
            msg = "baseline recorded (first run)" if first else ctx.msgs.get(label, "")
            h.pop("failing_since", None)
            h.update(status="OK", count=ctx.notes.get(label, len(items)), msg=msg,
                     last_ok=f"{now:%Y-%m-%d %H:%MZ}", last_ok_iso=now.isoformat())
        except Throttled as e:
            if not h:
                h.update(status="SKIP", count="", msg=str(e))
            continue
        except (Skip, Stale) as e:
            status = "SKIP" if isinstance(e, Skip) else "STALE"
            h.update(status=status, count="", msg=str(e)[:200])
            if status == "STALE":
                h.update(last_ok=f"{now:%Y-%m-%d %H:%MZ}", last_ok_iso=now.isoformat())
        except Exception as e:
            state.get("last_fetch", {}).pop(key.split("-")[0], None)   # failed: allow a retry on the next run
            # an error carried over from before this field existed counts from its last good run
            h.setdefault("failing_since", (h.get("last_ok_iso") if h.get("status") == "ERROR" else None)
                         or now.isoformat())
            h.update(status="ERROR", count="", msg=f"{e.__class__.__name__}: {e}"[:200])
            if os.environ.get("WATCH_DEBUG"):
                traceback.print_exc()
    for label, why in CLOSED.items():
        if not only:
            state["health"][label] = {"status": "CLOSED", "count": "", "msg": why}
    with open(os.path.join(out, STATUS_NAME), "w", encoding="utf-8") as f:
        json.dump(public_status(state["health"], now), f, indent=1)
    with open(os.path.join(out, "alerts.jsonl"), "a", encoding="utf-8") as f:
        for t in new:
            f.write(json.dumps(t, ensure_ascii=False) + "\n")
    cut = iso(now - timedelta(days=SEEN_DAYS))
    state["seen"] = {k: v for k, v in state["seen"].items() if v >= cut}
    json.dump(state, open(sp, "w", encoding="utf-8"), indent=1, default=str)
    new.sort(key=lambda t: (GRADE_ORDER[t["grade"]], t["event_time"] or ""))
    path = os.path.join(out, f"digest_{now:%Y-%m-%dT%H%MZ}.md")
    digest(path, now, new, state["health"], ctx.panels)
    return {"new_triggers": len(new), "baselined": baselined,
            "by_grade": {g: sum(1 for t in new if t["grade"] == g) for g in GRADE_ORDER if any(t["grade"] == g for t in new)},
            "not_ok": {n: h["status"] for n, h in state["health"].items() if h.get("status") not in ("OK", "CLOSED")},
            "digest": os.path.relpath(path, ROOT) if path.startswith(ROOT) else path}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="comma-separated source keys: " + ",".join(k for k, _, _ in SOURCES))
    ap.add_argument("--config", default=CONFIG)
    ap.add_argument("--no-upload", action="store_true", help="write watch-status.json but don't upload it")
    a = ap.parse_args()
    print(json.dumps(run(only=set(a.only.split(",")) if a.only else None, config=a.config)))
    if not a.no_upload:
        upload_status(os.path.join(OUT, STATUS_NAME))
    return 0


if __name__ == "__main__":
    sys.exit(main())
