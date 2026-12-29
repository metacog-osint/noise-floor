#!/usr/bin/env python3
"""oscar_windfinding.py: how each IGRA2 station measures upper winds, from its own soundings' BUFR messages and WMO
OSCAR/Surface -> registry/igra_windfinding.json (BUFR part) and a local file with both.

IGRA2 has no field saying how a sounding's winds were measured. A sonde that takes its winds from its own GNSS fix
(NAVAID wind finding, for example the Vaisala RS41) loses them when the fix is jammed; a station that tracks the
balloon by radar or radio theodolite does not. WMO OSCAR/Surface, the WIGOS station metadata register, records the
observing method of each station's upper-air observations with WMDR's ObservingMethodAtmosphere codes:

  327 Radiosonde with NAVAID            (wind from the sonde's navigation fix; GNSS on current sondes)
  328 Radiosonde with radar tracking
  329 Radiosonde with radiotheodolite tracking
  330 Radiosonde with composite method tracking
  331 Radiosonde (tracking unspecified)

and, where the operator entered it, the sonde's manufacturer and model.

Steps:
  1. Stations: every station in the IGRA2 summary (data/igra/summary.json, made by tools/igra.py), with its WMO
     number. OSCAR's station list (one unfiltered REST search, cached) gives the records carrying a WIGOS id
     0-<issuer>-0-<WMO>: the upper-air record (issuer 20001, where the aerological station is registered apart),
     the WMO surface record (20000) and national ids; each is read under its primary WIGOS id.
  2. Fetch: each record's WMDR from OSCAR's OAI-PMH endpoint (GetRecord, metadataPrefix wmdr), one request at a
     time with a pause and a User-Agent naming the project, into a cache outside git (default data/oscar_cache,
     gitignored). A cached record younger than --max-age-h is reused.
  3. Parse (the records of one station merged): the record's OAI-PMH datestamp and, for every vertical-profile
     observation, its observed variable, observing method, sonde manufacturer and model, and the deployment's valid period.
     The wind-finding system is the method on the upper-wind observation (variable 310) when there is one, else the
     radiosonde method on the station's other profile observations. A station whose records give no radiosonde
     method, or give only 331, is "unspecified"; nothing is inferred.
     OSCAR's station-level lastModifiedOn comes from its REST station report (the
     report also lists contact people, and only the id, name and date are cached).
  4. Per-sounding check (--wmo-sonde DIR): the tracking technique (Common Code Table C-7) and sonde type (C-2) that
     each sounding reported in its own BUFR message, from Noisefloor's DWD day files (tools/dwd_sonde.py, release
     wmo-sonde-data). These say what flew on those days, where OSCAR says what the operator registered.
  5. Write two files:
       --out   registry/igra_windfinding.json, tracked: per station the WMO and IGRA2 ids and the BUFR record (days,
               tracking codes, sonde types, and the wind finding they show, else "unknown"). No OSCAR fields.
       --full  data/igra_windfinding_full.json, local and gitignored: the same plus OSCAR's method, sonde type,
               update dates and date read, with wind_finding filled from OSCAR where BUFR gives none.
     OSCAR states no licence, and WMO's website terms bar redistributing or compiling its material, so the
     station-by-station OSCAR table is not published.

  python tools/oscar_windfinding.py [--summary data/igra/summary.json] [--cache DIR] [--wmo-sonde DIR]
                                    [--out FILE] [--full FILE] [--offline] [--max-age-h 720] [--stations ID,ID...]

Source: WMO OSCAR/Surface (https://oscar.wmo.int/surface), station metadata supplied by WMO Members. OSCAR states no
licence of its own; see the oscar-surface row in registry/sources.csv. The BUFR check derives from
Deutscher Wetterdienst (DWD) open data, CC BY 4.0. Code table labels: WMO Common Code Tables C-2 and C-7 (github.com/wmo-im/CCT) and WMDR code
lists (codes.wmo.int/wmdr). Standard library only.
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OAI = "https://oscar.wmo.int/oai/provider"
STATION_PAGE = "https://oscar.wmo.int/surface/#/search/station/stationReportDetails/{wigos}"
UA = "noisefloor-oscar/1.0 (+https://github.com/metacog-osint/noise-floor)"
VERSION = "oscar-windfinding-1"
PAUSE_S = 2.0
CREDIT = "WMO OSCAR/Surface (WIGOS station metadata supplied by WMO Members)"
SOURCE = "https://oscar.wmo.int/surface"
BUFR_SOURCE = "https://opendata.dwd.de/weather/weather_reports/radiosonde/bufr/ (via release wmo-sonde-data)"
BUFR_CREDIT = "Deutscher Wetterdienst (DWD), CC BY 4.0"

NS = {
    "oai": "http://www.openarchives.org/OAI/2.0/",
    "wmdr": "http://def.wmo.int/wmdr/2017",
    "om": "http://www.opengis.net/om/2.0",
    "gml": "http://www.opengis.net/gml/3.2",
    "xlink": "http://www.w3.org/1999/xlink",
}
HREF = "{%s}href" % NS["xlink"]
METHOD_URI = "http://codes.wmo.int/wmdr/ObservingMethodAtmosphere/"
VARIABLE_URI = "http://codes.wmo.int/wmdr/ObservedVariableAtmosphere/"
PROFILE_URI = "http://codes.wmo.int/wmdr/Geometry/verticalProfile"
UPPER_WIND = "310"

# WMDR ObservingMethodAtmosphere radiosonde codes (codes.wmo.int/wmdr/ObservingMethodAtmosphere, read 18 Dec 2026)
SONDE_METHODS = {
    "327": ("navaid", "Radiosonde with NAVAID"),
    "328": ("radar", "Radiosonde with radar tracking"),
    "329": ("radiotheodolite", "Radiosonde with radiotheodolite tracking"),
    "330": ("composite", "Radiosonde with composite method tracking"),
    "331": ("unspecified", "Radiosonde (tracking unspecified)"),
}
# Other profile methods worth naming when they sit on an upper-wind observation
OTHER_METHODS = {
    "183": "Radio detection and ranging (Radar)",
    "184": "Radio detection and ranging (Radar) profiler",
    "142": "Doppler wind lidar",
}
WIND_FINDING_NOTE = (
    "wind_finding: gnss (winds from the sonde's own satellite fix, so GNSS jamming can stop them), radar or "
    "radiotheodolite (the balloon is tracked from the ground, so GNSS jamming does not stop the winds), mixed (both "
    "in the BUFR days), unknown (no BUFR soundings and OSCAR unspecified or missing). wind_finding_from says which "
    "record gave it: bufr (the tracking technique each sounding reported, Common Code Table C-7: 8 satellite "
    "navigation, 3 auxiliary ranging, i.e. radar, 2 radio direction finding) or oscar (OSCAR/Surface's observing "
    "method: 327 NAVAID, taken as gnss; 328 radar; 329 radiotheodolite; 330 composite; 331 unspecified). "
    "oscar.records lists the OSCAR records read (an aerological record registered apart, issuer 20001, and the "
    "surface record), each with updated (OSCAR's station-level lastModifiedOn) and record_datestamp (the OAI-PMH "
    "datestamp, which moves when OSCAR re-exports records and is not an edit date); oscar.latest_deployment is the "
    "newest start date among the radiosonde and upper-wind deployments.")
LIMITS = [
    "OSCAR/Surface holds what each station's operator entered. Many upper-air records still carry the method set "
    "when OSCAR was filled from WMO Publication No. 9 in 2016 (code 331, tracking unspecified) and no sonde model.",
    "A station's method may have changed since its OSCAR record was last updated; OSCAR is not evidence of what "
    "flew on a given day. The BUFR record is, but only for the days in the DWD day files (bufr.days), and DWD's feed "
    "does not carry every station.",
    "Soundings converted from TEMP may carry a two-digit sonde code that C-2 reads differently in BUFR (Saudi "
    "Arabia's 41 is listed under C-2 as Sprenger E085; since 3 Nov 2011 the same two digits in TEMP also stand for "
    "the Vaisala RS41 with GPS-derived pressure, BUFR 141). The codes are given as reported.",
]


REST = "https://oscar.wmo.int/surface/rest/api"


def get_json(url, sleep=time.sleep, timeout=90):
    sleep(PAUSE_S)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError) as e:
        print(f"  fetch failed {url}: {e}", file=sys.stderr)
        return None


def load_index(cache, max_age_h, offline, sleep=time.sleep):
    """OSCAR's station list (every station with its WIGOS ids), from one unfiltered REST search, cached as
    all_stations.json (about 40 MB; names, ids, positions and status, no contact details)."""
    path = os.path.join(cache, "all_stations.json")
    fresh = os.path.exists(path) and (offline or (time.time() - os.path.getmtime(path)) / 3600.0 < max_age_h)
    if not fresh:
        if offline:
            return None
        d = get_json(f"{REST}/search/station", sleep=sleep, timeout=600)
        if d is None:
            return None
        os.makedirs(cache, exist_ok=True)
        with open(path + ".part", "w", encoding="utf-8") as f:
            json.dump(d, f)
        os.replace(path + ".part", path)
    with open(path, encoding="utf-8") as f:
        return json.load(f).get("stationSearchResults", [])


def index_by_wmo(stations):
    """WMO number -> OSCAR stations carrying a WIGOS id 0-<issuer>-0-<WMO>, as (issuer, oscar_id, primary id, name)."""
    idx = {}
    for x in stations or []:
        ids = [w.get("wigosStationIdentifier") for w in (x.get("wigosStationIdentifiers") or [])] or [x.get("wigosId")]
        for i in ids:
            parts = (i or "").split("-")
            if len(parts) == 4 and parts[2] == "0" and parts[3].isdigit() and len(parts[3]) == 5:
                entry = (parts[1], x.get("id"), x.get("wigosId") or i, x.get("name"))
                if entry not in idx.setdefault(parts[3], []):
                    idx[parts[3]].append(entry)
    return idx


def candidates(wmo, idx):
    """The OSCAR records to read for a station: the upper-air record (issuer 20001) first, then the WMO surface
    record (20000), then national ids ending in the WMO number. Without an index, 0-20000-0-<WMO>."""
    if idx is None:
        return [{"wigos": wigos_id(wmo), "oscar_id": None, "name": None, "via": f"0-20000-0-{wmo}"}]
    order = {"20001": 0, "20000": 1}
    out, seen = [], set()
    for issuer, oscar_id, primary, name in sorted(idx.get(wmo, []), key=lambda e: (order.get(e[0], 2), e[2])):
        if primary in seen:
            continue
        seen.add(primary)
        out.append({"wigos": primary, "oscar_id": oscar_id, "name": name, "via": f"0-{issuer}-0-{wmo}"})
    return out


def station_meta(wigos, oscar_id, cache, max_age_h, offline, sleep=time.sleep):
    """OSCAR's station-level lastModifiedOn, from its REST station report. The report also carries contact details;
    only the id, name and lastModifiedOn are kept in the cache."""
    path = os.path.join(cache, f"{wigos}.meta.json")
    if os.path.exists(path):
        age_h = (time.time() - os.path.getmtime(path)) / 3600.0
        if offline or age_h < max_age_h:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
    if offline or oscar_id is None:
        return None
    rep = get_json(f"{REST}/stations/station/{oscar_id}/stationReport", sleep=sleep)
    if rep is None:
        return None
    meta = {"wigos": wigos, "oscar_id": oscar_id, "name": rep.get("name"),
            "last_modified": (rep.get("lastModifiedOn") or "")[:10] or None}
    os.makedirs(cache, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(meta, f)
    return meta


def wigos_id(wmo):
    return f"0-20000-0-{wmo}"


def oai_url(wigos):
    q = urllib.parse.urlencode({"verb": "GetRecord", "metadataPrefix": "wmdr", "identifier": wigos})
    return f"{OAI}?{q}"


def fetch(url, path, max_age_h, offline, sleep=time.sleep):
    """Return the cached file's bytes, fetching first unless the cache is fresh or --offline. None if unavailable."""
    if os.path.exists(path):
        age_h = (time.time() - os.path.getmtime(path)) / 3600.0
        if offline or age_h < max_age_h:
            with open(path, "rb") as f:
                return f.read()
    if offline:
        return None
    sleep(PAUSE_S)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            body = r.read()
    except (urllib.error.URLError, OSError) as e:
        print(f"  fetch failed {url}: {e}", file=sys.stderr)
        return None
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".part"
    with open(tmp, "wb") as f:
        f.write(body)
    os.replace(tmp, path)
    return body


def code_of(el, base):
    """The code at the end of an xlink:href under `base`, or None."""
    if el is None:
        return None
    href = el.get(HREF) or ""
    return href[len(base):] if href.startswith(base) else None


def text_of(el):
    t = (el.text or "").strip() if el is not None else ""
    return t or None


def known(value):
    """Manufacturer and model as entered, or None for OSCAR's placeholders."""
    if not value or value.strip().lower() in ("unknown", "(unknown)", "n/a", "none"):
        return None
    return value.strip()


def parse_record(xml_bytes):
    """Parse an OAI-PMH GetRecord (WMDR) response.

    Returns {"found": bool, "error": code or None, "datestamp": "YYYY-MM-DD" or None, "name": str or None,
    "observations": [{variable, method, manufacturer, model, begin, end}]} for vertical-profile observations."""
    root = ET.fromstring(xml_bytes)
    err = root.find("oai:error", NS)
    if err is not None:
        return {"found": False, "error": err.get("code") or "error", "datestamp": None, "name": None,
                "observations": []}
    datestamp = text_of(root.find(".//oai:record/oai:header/oai:datestamp", NS))
    name = text_of(root.find(".//wmdr:ObservingFacility/gml:name", NS))
    out = []
    for obs in root.iter("{%s}OM_Observation" % NS["om"]):
        if (obs.find("om:type", NS) is None) or obs.find("om:type", NS).get(HREF) != PROFILE_URI:
            continue
        variable = code_of(obs.find("om:observedProperty", NS), VARIABLE_URI)
        for dep in obs.iter("{%s}Deployment" % NS["wmdr"]):
            eq = dep.find("wmdr:deployedEquipment/wmdr:Equipment", NS)
            method = code_of(eq.find("wmdr:observingMethod", NS), METHOD_URI) if eq is not None else None
            manufacturer = known(text_of(eq.find("wmdr:manufacturer", NS))) if eq is not None else None
            model = known(text_of(eq.find("wmdr:model", NS))) if eq is not None else None
            period = dep.find("wmdr:validPeriod/gml:TimePeriod", NS)
            begin = text_of(period.find("gml:beginPosition", NS)) if period is not None else None
            end = text_of(period.find("gml:endPosition", NS)) if period is not None else None
            out.append({"variable": variable, "method": method, "manufacturer": manufacturer, "model": model,
                        "begin": begin[:10] if begin else None, "end": end[:10] if end else None})
    return {"found": True, "error": None, "datestamp": datestamp[:10] if datestamp else None, "name": name,
            "observations": out}


def latest_deployment(parsed):
    """The latest begin date of any radiosonde or upper-wind deployment: the newest dated entry in that part."""
    dates = [o["begin"] for o in parsed["observations"]
             if (o["method"] in SONDE_METHODS or o["variable"] == UPPER_WIND) and o["begin"]]
    return max(dates) if dates else None


def is_current(o, today):
    return not o["end"] or o["end"] >= today


def classify(parsed, today):
    """The station's wind-finding system and sonde type from its parsed observations."""
    if not parsed["found"]:
        return {"wind_finding": "not_found", "method_code": None, "method_label": None, "method_on": None,
                "method_since": None, "sonde": None}
    obs = [o for o in parsed["observations"] if is_current(o, today)]
    wind = [o for o in obs if o["variable"] == UPPER_WIND and o["method"]]
    sonde = [o for o in obs if o["method"] in SONDE_METHODS]

    def pick(cands):
        # A specified tracking method beats "unspecified"; among equals, the latest deployment.
        return sorted(cands, key=lambda o: (o["method"] != "331", o["begin"] or ""), reverse=True)[0]

    wind_sonde = [o for o in wind if o["method"] in SONDE_METHODS]
    chosen, on = None, None
    if wind_sonde:
        chosen, on = pick(wind_sonde), "upper wind"
    elif sonde:
        chosen, on = pick(sonde), "other radiosonde observations"
    if chosen is None:
        kind, code, label = "unspecified", None, None
    else:
        kind, label = SONDE_METHODS[chosen["method"]]
        code = int(chosen["method"])
    models, others = [], []
    for o in sorted(sonde, key=lambda o: o["begin"] or ""):
        m = " ".join(x for x in (o["manufacturer"], o["model"]) if x)
        if m and m not in models:
            models.append(m)
    for o in sorted(wind, key=lambda o: o["begin"] or ""):
        if o["method"] in SONDE_METHODS:
            continue
        m = OTHER_METHODS.get(o["method"], f"ObservingMethodAtmosphere {o['method']}")
        inst = " ".join(x for x in (o["manufacturer"], o["model"]) if x)
        m = f"{m} ({inst})" if inst else m
        if m not in others:
            others.append(m)
    return {"wind_finding": kind, "method_code": code, "method_label": label, "method_on": on,
            "method_since": chosen["begin"] if chosen else None, "sonde": "; ".join(models) or None,
            "other_wind_instruments": others}


def history(parsed):
    """Every distinct radiosonde or upper-wind deployment in the record, closed ones included."""
    seen, out = set(), []
    for o in parsed["observations"]:
        if o["method"] not in SONDE_METHODS and o["variable"] != UPPER_WIND:
            continue
        key = (o["method"], o["manufacturer"], o["model"], o["begin"], o["end"])
        if key in seen:
            continue
        seen.add(key)
        out.append({"method_code": int(o["method"]) if (o["method"] or "").isdigit() else None,
                    "manufacturer": o["manufacturer"], "model": o["model"], "from": o["begin"], "to": o["end"]})
    return sorted(out, key=lambda h: (h["from"] or "", h["method_code"] or 0))


def load_stations(summary_path, only=None):
    with open(summary_path, encoding="utf-8") as f:
        d = json.load(f)
    rows = []
    for s in d["stations"]:
        wmo = s.get("site") or s["id"][-5:]
        if only and s["id"] not in only and wmo not in only:
            continue
        rows.append({"igra": s["id"], "wmo": wmo, "name": s.get("name"), "groups": s.get("groups", [])})
    return rows


# WMO Common Code Table C-7, tracking technique/status of system (BUFR 0 02 014), codes 0-19
TRACKING = {0: "No wind finding", 1: "Automatic with auxiliary optical direction finding",
            2: "Automatic with auxiliary radio direction finding", 3: "Automatic with auxiliary ranging",
            5: "Automatic with multiple VLF-Omega signals", 6: "Automatic cross chain Loran-C",
            7: "Automatic with auxiliary wind profiler", 8: "Automatic satellite navigation",
            19: "Tracking technique not specified"}
TRACKING_KIND = {0: "none", 1: "optical", 2: "radiotheodolite", 3: "radar", 5: "navaid", 6: "navaid",
                 7: "wind profiler", 8: "gnss", 19: "unspecified"}
# WMO Common Code Table C-2, radiosonde type (BUFR 0 02 011): the codes these stations report
SONDE_TYPES = {
    34: "Vinohrady (Czechia)",
    41: "Sprenger E085 (Germany)",
    69: "MARL-A or Vektor-M-RZM-2 (Russian Federation)",
    90: "Radiosonde not specified or unknown",
    119: "Polus-MRZ-N1 (Russian Federation)",
    123: "Vaisala RS41/DigiCORA MW41 (Finland)",
    124: "Vaisala RS41/AUTOSONDE (Finland)",
    138: "WEATHEX WxR-301D with derived pressure from GPS (Republic of Korea)",
    141: "Vaisala RS41 with pressure derived from GPS height/DigiCORA MW41 (Finland)",
    142: "Vaisala RS41 with pressure derived from GPS height/AUTOSONDE (Finland)",
    162: "MARL-A or Vektor-M - MRZ-3MK (Russian Federation)",
    163: "Modem M20 with derived pressure from GPS height (France)",
    165: "Meteosis MTS-01 (Turkiye)",
}
OSCAR_KIND = {"navaid": "gnss"}  # NAVAID wind finding on current sondes is GNSS


def load_bufr(folder):
    """Per station, the tracking technique and sonde type reported in each sounding's BUFR message, from
    Noisefloor's DWD day files (<day>.wmo-sonde.json, tools/dwd_sonde.py; release wmo-sonde-data, CC BY 4.0)."""
    per = {}
    if not folder or not os.path.isdir(folder):
        return per
    for name in sorted(os.listdir(folder)):
        if not name.endswith(".wmo-sonde.json"):
            continue
        with open(os.path.join(folder, name), encoding="utf-8") as f:
            d = json.load(f)
        day = d.get("day") or name[:10]
        for snd in d.get("soundings", []):
            st = per.setdefault(snd["station"], {"days": set(), "soundings": 0, "tracking": {}, "sonde_types": {}})
            st["days"].add(day)
            st["soundings"] += 1
            for key, val in (("tracking", snd.get("tracking")), ("sonde_type", snd.get("sonde_type"))):
                k = "none" if val is None else str(val)
                bucket = st["tracking"] if key == "tracking" else st["sonde_types"]
                bucket[k] = bucket.get(k, 0) + 1
    return per


def bufr_summary(b):
    """The station's BUFR record: days, counts by tracking technique and sonde type, and the wind finding they show."""
    if not b:
        return None
    kinds = {TRACKING_KIND.get(int(k), "other") for k in b["tracking"] if k != "none"}
    kinds.discard("unspecified")
    kind = kinds.pop() if len(kinds) == 1 else ("mixed" if kinds else "unspecified")
    return {
        "days": sorted(b["days"]),
        "soundings": b["soundings"],
        "tracking": {k: {"n": n, "label": TRACKING.get(int(k)) if k != "none" else "not given"}
                     for k, n in sorted(b["tracking"].items())},
        "sonde_types": {k: {"n": n, "label": SONDE_TYPES.get(int(k), f"Common Code Table C-2 code {k}")
                            if k != "none" else "not given"}
                        for k, n in sorted(b["sonde_types"].items())},
        "wind_finding": kind,
    }


def combined(oscar, bufr):
    """One wind-finding value per station: the soundings' own BUFR report where there is one, else OSCAR."""
    if bufr and bufr["wind_finding"] not in ("unspecified",):
        return bufr["wind_finding"], "bufr"
    if oscar and oscar["wind_finding"] not in ("unspecified", "not_found"):
        return OSCAR_KIND.get(oscar["wind_finding"], oscar["wind_finding"]), "oscar"
    return "unknown", None


def read_oscar(wmo, idx, cache, max_age_h, offline, today, problems, label, sleep=time.sleep):
    """Read and merge every OSCAR record for the station; None if none could be read."""
    records, observations, found = [], [], False
    for c in candidates(wmo, idx):
        path = os.path.join(cache, f"{c['wigos']}.xml")
        body = fetch(oai_url(c["wigos"]), path, max_age_h, offline, sleep=sleep)
        if body is None:
            problems.append(f"{label}: OSCAR record {c['wigos']} not fetched")
            continue
        try:
            parsed = parse_record(body)
        except ET.ParseError as e:
            problems.append(f"{label}: OSCAR record {c['wigos']} did not parse ({e})")
            continue
        if not parsed["found"]:
            problems.append(f"{label}: OSCAR has no record {c['wigos']} ({parsed['error']})")
            continue
        found = True
        meta = station_meta(c["wigos"], c["oscar_id"], cache, max_age_h, offline, sleep=sleep)
        records.append({"wigos": c["wigos"], "via": c["via"], "name": parsed["name"] or c["name"],
                        "updated": (meta or {}).get("last_modified"), "record_datestamp": parsed["datestamp"],
                        "read": datetime.fromtimestamp(os.path.getmtime(path), timezone.utc).strftime("%Y-%m-%d"),
                        "page": STATION_PAGE.format(wigos=c["wigos"])})
        observations += parsed["observations"]
    if not candidates(wmo, idx):
        problems.append(f"{label}: no OSCAR station has a WIGOS id ending in {wmo}")
    if not records:
        return {"found": False, "wind_finding": "not_found", "records": []}
    merged = {"found": found, "error": None, "datestamp": None, "name": None, "observations": observations}
    oscar = {"found": True}
    oscar.update(classify(merged, today))
    oscar["latest_deployment"] = latest_deployment(merged)
    oscar["records"] = records
    oscar["history"] = history(merged)
    return oscar


def build(stations, cache, max_age_h, offline, bufr=None, idx=None, today=None, sleep=time.sleep):
    today = today or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    bufr = bufr or {}
    out, problems = [], []
    for i, s in enumerate(stations, 1):
        oscar = read_oscar(s["wmo"], idx, cache, max_age_h, offline, today, problems, s["igra"], sleep=sleep)
        b = bufr_summary(bufr.get(s["wmo"]))
        kind, src = combined(oscar, b)
        row = {"igra": s["igra"], "wmo": s["wmo"], "name": s["name"], "groups": s["groups"],
               "wind_finding": kind, "wind_finding_from": src, "oscar": oscar, "bufr": b}
        out.append(row)
        print(f"  [{i}/{len(stations)}] {s['igra']} {s['name']}: {kind} ({src}); OSCAR {oscar['wind_finding']}",
              file=sys.stderr)
    return out, problems


def counts(rows):
    c = {"wind_finding": {}, "oscar": {}, "bufr": {}}
    for r in rows:
        c["wind_finding"][r["wind_finding"]] = c["wind_finding"].get(r["wind_finding"], 0) + 1
        o = r["oscar"]["wind_finding"]
        c["oscar"][o] = c["oscar"].get(o, 0) + 1
        b = r["bufr"]["wind_finding"] if r["bufr"] else "no_soundings"
        c["bufr"][b] = c["bufr"].get(b, 0) + 1
    return {k: dict(sorted(v.items())) for k, v in c.items()}


def document(rows, problems, bufr_days, made=None):
    return {
        "version": VERSION,
        "made": made or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "sources": {
            "oscar": {"url": SOURCE, "credit": CREDIT},
            "bufr": {"url": BUFR_SOURCE, "credit": BUFR_CREDIT, "licence": "CC BY 4.0", "days": bufr_days},
        },
        "method": "tools/oscar_windfinding.py; docs/validation/igra-wind-loss.md",
        "note": WIND_FINDING_NOTE,
        "limits": LIMITS,
        "counts": counts(rows),
        "stations": rows,
        "problems": problems,
    }


PUBLIC_NOTE = (
    "wind_finding: gnss (winds from the sonde's own satellite fix, so GNSS jamming can stop them), radar (the balloon "
    "is tracked from the ground, so GNSS jamming does not stop the winds), mixed (both on the days read) or unknown "
    "(no sounding in the day files, or none that gave its tracking technique). It is the tracking technique the "
    "station's soundings reported in BUFR (Common Code Table C-7: 8 satellite navigation, 3 auxiliary ranging, i.e. "
    "radar) on bufr.days; it does not say what the station flew in earlier years.")


def public_document(rows, bufr_days, made=None):
    """The tracked file: the BUFR record only, no OSCAR fields (OSCAR states no licence to republish under)."""
    out, n = [], {}
    for r in rows:
        kind, src = combined(None, r["bufr"])
        n[kind] = n.get(kind, 0) + 1
        out.append({"igra": r["igra"], "wmo": r["wmo"], "name": r["name"], "groups": r["groups"],
                    "wind_finding": kind, "wind_finding_from": src, "bufr": r["bufr"]})
    return {"version": "igra-windfinding-1", "made": made or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "source": BUFR_SOURCE, "credit": BUFR_CREDIT + ", processed by Noisefloor", "licence": "CC BY 4.0",
            "days": bufr_days, "method": "tools/oscar_windfinding.py; docs/validation/igra-wind-loss.md",
            "note": PUBLIC_NOTE, "limits": [x for x in LIMITS if "OSCAR" not in x],
            "counts": dict(sorted(n.items())), "stations": out}


def write_json(path, doc):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path + ".part", "w", encoding="utf-8", newline="\n") as f:
        json.dump(doc, f, indent=1, ensure_ascii=False)
        f.write("\n")
    os.replace(path + ".part", path)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--summary", default=os.path.join(ROOT, "data", "igra", "summary.json"))
    ap.add_argument("--cache", default=os.path.join(ROOT, "data", "oscar_cache"))
    ap.add_argument("--wmo-sonde", help="folder with <day>.wmo-sonde.json files (tools/dwd_sonde.py) for the "
                                        "per-sounding check; left out if not given")
    ap.add_argument("--out", default=os.path.join(ROOT, "registry", "igra_windfinding.json"))
    ap.add_argument("--full", default=os.path.join(ROOT, "data", "igra_windfinding_full.json"),
                    help="local file with OSCAR's fields too (not for publication)")
    ap.add_argument("--offline", action="store_true", help="use cached records only")
    ap.add_argument("--max-age-h", type=float, default=720.0)
    ap.add_argument("--stations", help="comma-separated IGRA2 ids or WMO numbers (default: all in the summary)")
    a = ap.parse_args(argv)
    only = set(a.stations.split(",")) if a.stations else None
    stations = load_stations(a.summary, only)
    bufr = load_bufr(a.wmo_sonde)
    days = sorted({d for b in bufr.values() for d in b["days"]})
    listing = load_index(a.cache, a.max_age_h, a.offline)
    idx = index_by_wmo(listing) if listing is not None else None
    rows, problems = build(stations, a.cache, a.max_age_h, a.offline, bufr=bufr, idx=idx)
    doc = document(rows, problems, days)
    write_json(a.full, doc)
    write_json(a.out, public_document(rows, days))
    print(f"wrote {a.out}: {len(rows)} stations, {doc['counts']}; {len(problems)} problems", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
