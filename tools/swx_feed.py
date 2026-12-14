#!/usr/bin/env python3
"""swx_feed.py: space weather status items for Noisefloor's feed (contract tic-feed/2, SITE/data/feed.geojson).

  python tools/swx_feed.py [SITE] [--now 2026-12-11T19:40:00Z]     print the items a build at that time would add

tools/feed_v2.py calls extend() once the feed is built. Everything is read from the space weather file the deploy has
just written (contract nf-swx/1, tools/swx_now.py): SITE/data/swx/current.json, index.json, days/<day>.json and
scales.json. Nothing is fetched here. Three kinds of item, all `kind: observation`, `tier: routine`, with no
`baseline_ref`, no geometry and `precision_class: none`:

  noisefloor-swx-day-<YYYY-MM-DD>
      One per finished UTC day: the day's highest levels on NOAA's G, R and S scales, the largest Kp, F10.7 and
      NOAA's estimated Ap, whether an ICAO space weather advisory is on file for the day, and whether ESA's modelled
      S4 nowcast had cells at or above 0.5. Carried for the finished days that began less than 72 hours before the
      build, which are the one or two days before the day in progress: the same days as the feed's other day items.
      A day is finished when the file marks it complete (six hours after its end, with all eight Kp windows); the
      day in progress, and a day whose last values are still arriving, have no item. `data_as_of_precision: day`.
  noisefloor-swx-episode-<g|r|s>-<start, as 20261211T0300Z>
      One per spell at level 1 or above on a NOAA scale (the file's `episodes`, bounded by its `episodes_rule`),
      from the start of the UTC day after the one it ended in, until 72 hours after its end. The level is NOAA's
      classification of NOAA's own series; the description of the level is NOAA's, word for word, from the file's
      scales.json. A spell still open has no item: the days it covers say so in their own items.
  noisefloor-swx-advisory-<centre>-<first advisory number of the series, as 2026-201>
      One per ICAO space weather advisory series (the file's `advisories`, linked by the advisory each one replaces)
      that has ended, or whose next advisory was due and is not on file, from the start of the UTC day after its
      last advisory, until 72 hours after its end. Effect, level, area and times are the issuing centre's own. A
      level the centre only forecast is called a forecast in the title and the summary; the item is still an
      observation, of what the centre stated, because the contract keeps kind `forecast` for a judgment of this
      program's own with a probability and a resolution rule. A series in force has no item.

Rules.
  Nothing here is newer than the start of the UTC day in which the feed is built (horizon()). The feed's aircraft
  items are of whole UTC days, a day or two behind the clock, and a reader may take the newest `data_as_of` in the
  feed as the feed's freshness (a date-only item counting to the end of its day). An item dated in the day in
  progress would make the feed read as current whatever the age of its aircraft day. So a day item is of a
  finished day, and an episode or an advisory series is carried only once its last time is before the day in
  progress: no item's time runs past the end of yesterday, which is as far as the aircraft day reaches when it is
  on time. The cost is stated above: what is under way now is on the Space page, not in the feed.
  A missing reading is never written as quiet. When the file is missing, unreadable, not this contract's, older
  than its `valid_for_s` or NOAA's part of it is marked stale, no item is added at all. A scale with no value for
  a day reads "no reading". A series whose next advisory is overdue is carried only when the centres' list was
  read by the build that wrote the file.
  Space weather is stated as what was measured or classified in its own hours. No item says it caused, or
  explains, anything else in this feed.
  Each item's subject_id is its own id (one day, one episode, one advisory series), and each states its own
  last_change: a day's reading is standing ("none"); an ended episode or advisory series is "ended" at its end; a
  series with no later advisory on file is "new" at its first advisory.
  Every item is checked against the feed contract here, and one that fails is left out, so these items can never
  stop the feed. extend() only appends: it changes no other item, and nothing in the feed's header except, when
  asked, two entries in its `health` member (below). The header's credits therefore do not name these sources;
  each item's `sources` carries the publisher, licence and credit.
  The feed's history log (tools/feed_history.py) ends an item that has left the feed only when the header's
  `health` names the item's lane, its first source id, as read on that build; an item whose lane the header does
  not name stays open in the log for good. lanes() builds the two entries (`noaa-swpc`, `icao-swx-advisories`)
  and extend(..., health=True) adds them to the header, which is how tools/feed_v2.py calls it: a day, episode or
  advisory that leaves the feed is then logged as ended, and a build with no current space weather file says so
  in the header (`stale` or `failing`) and ends nothing.
  An episode already under way at the start of NOAA's 7-day series (`start_truncated`) has no known start, and so
  no stable id: it gets no item.
"""
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "doctrine", "kit", "python"))
from tic_doctrine import CONTRACT, CONTRACT_REV, contract, registers, vocab  # noqa: E402

UTC = timezone.utc
SWX_CONTRACT = "nf-swx/1"
SITE_URL = "https://noisefloor.theintelligence.company"
PAGE = f"{SITE_URL}/space"
METHOD = "noisefloor-feed-1.1"                 # the feed's own method_version is used when extend() is given one
CARRY = timedelta(hours=72)                    # how long a finished day, episode or advisory stays in the feed
CLOCK_SLACK = timedelta(minutes=5)             # a file stamped a little after the build's clock is still this build's
S4_MOD = 0.5                                   # ICAO's moderate threshold for amplitude scintillation
NCF = ["provide_pnt"]                          # doctrine/ncf_map.json, product space-weather
REQUIREMENTS = ["NF-PIR-3", "NF-EEI-5"]        # as the feed's other space weather items
LEVEL_NAMES = ("none", "minor", "moderate", "strong", "severe", "extreme")     # NOAA's descriptors for levels 1-5
SCALE_NAMES = {"G": "geomagnetic storm", "R": "radio blackout", "S": "solar radiation storm"}   # NOAA's scale names
ICAO_LEVELS = {"MOD": "moderate", "SEV": "severe"}
NOAA_SCALES_URL = "https://www.swpc.noaa.gov/noaa-scales-explanation"
ICAO_LISTING = "https://tgftp.nws.noaa.gov/data/raw/fn/"

# Sources as the feed lists them (ids as in registry/sources.csv). Grades are Admiralty grades: A2 for an official
# producer whose values this item does not confirm from a second source, B2 for ESA's model output.
NOAA = {"id": "noaa-swpc", "publisher": "NOAA Space Weather Prediction Center", "url": "https://www.swpc.noaa.gov/",
        "licence": "US Government work, public domain", "grade": "A2", "independence_group": "noaa",
        "source_type": "dataset", "credit": "NOAA Space Weather Prediction Center",
        "descriptor": "NOAA's own indices and series from services.swpc.noaa.gov: planetary Kp by 3-hour window, GOES "
                      "X-ray flux and flares, GOES protons at 10 MeV and above, F10.7 and the estimated planetary A "
                      "index, with the wording of the NOAA Space Weather Scales; read at each build."}
ESA = {"id": "esa-swe-scint", "publisher": "European Space Agency, Space Weather Service (ISM nowcast)",
       "url": "https://swe.ssa.esa.int/",
       "licence": "ESA S2P Space Weather Data Terms: derived products allowed with credit; raw grids not passed on",
       "grade": "B2", "independence_group": "esa", "source_type": "model",
       "credit": "Data provided by the European Space Agency (ESA) as part of its Space Safety Programme (S2P). (c) ESA",
       "descriptor": "ESA's modelled S4 nowcast on a 2.5 degree grid, one map an hour: a model output, not a "
                     "measurement. Read from this project's hourly capture, which misses some hours; only the highest "
                     "value of each captured hour is used here."}
GFZ = {"id": "gfz-kp", "publisher": "GFZ Helmholtz Centre for Geosciences, Geomagnetic Observatory Niemegk",
       "url": "https://kp.gfz.de/en/data", "licence": "CC BY 4.0", "grade": "A2", "independence_group": "gfz",
       "source_type": "dataset",
       "credit": "Matzka, J., Stolle, C., Yamazaki, Y., Bronkalla, O. and Morschhauser, A., 2021. The geomagnetic Kp index "
                 "and derived indices of geomagnetic activity. Space Weather, https://doi.org/10.1029/2020SW002641.",
       "descriptor": "GFZ Potsdam's Kp index file, by 3-hour window from 2020: the source of the usual levels quoted "
                     "for comparison; its newest days are preliminary."}
ICAO = {"id": "icao-swx-advisories", "url": ICAO_LISTING,
        "licence": "SWPC: US Government work, public domain. PECASUS, ACFJ and CRC: no terms stated for the advisories; "
                   "facts credited to the issuing centre",
        "grade": "A2", "source_type": "notice",
        "descriptor": "ICAO space weather advisories (WMO heading FNXX) as the issuing centre sent them to NOAA's "
                      "bulletin server, which keeps only the latest bulletin per office: each new one is kept at every "
                      "build, and one replaced between two builds is missing."}
ICAO_ALL = ("ICAO space weather centres (SWPC, PECASUS, ACFJ, CRC), through NOAA's National Weather Service bulletin "
            "server")

COMMON = {"contract": CONTRACT, "program": "noisefloor", "status": "actual", "msg_type": "new", "human_review": "none",
          "us_person_data": "none", "ie_aspect": ["physical"], "pmesii_pt": ["physical_environment"],
          "kind": "observation", "tier": "routine", "product_category": "current", "countries": [],
          "precision_class": "none", "requirement_ids": REQUIREMENTS, "ncf": NCF, "sector": vocab.derive_sectors(NCF),
          "visual": {"type": "page", "url": PAGE}}


# ---- reading the space weather file
def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def read(site):
    """The space weather file's parts under SITE/data/swx, each None (or empty) when missing or unreadable."""
    out = os.path.join(site, "data", "swx")
    index = load(os.path.join(out, "index.json"))
    index = index if isinstance(index, dict) else None
    days = {}
    for row in (index or {}).get("days") or []:
        d = row.get("day") if isinstance(row, dict) else None
        if isinstance(d, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", d):
            days[d] = load(os.path.join(out, "days", f"{d}.json"))
    scales = load(os.path.join(out, "scales.json")) or load(os.path.join(ROOT, "registry", "noaa_scales.json"))
    return {"current": load(os.path.join(out, "current.json")), "index": index, "days": days, "scales": scales}


def _t(s):
    """'2026-12-11T19:28:43Z' -> aware UTC datetime, or None."""
    if not isinstance(s, str):
        return None
    try:
        return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    except ValueError:
        return None


def _z(t):
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def amount(v):
    """A flux for a sentence: '0.347', '12.3', '1,230'."""
    return f"{v:,.0f}" if abs(v) >= 100 else f"{v:.3g}"


def plain_day(day):
    return datetime.strptime(day, "%Y-%m-%d").strftime("%d %b %Y").lstrip("0")


def when(t):
    """'03:00 UTC on 11 Dec 2026'."""
    return f"{t:%H:%M} UTC on {t.day} {t:%b %Y}"


def horizon(now):
    """The newest time an item here may carry: the start of the UTC day in which the feed is built."""
    return now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)


def is_current(cur, now):
    """True when the file can speak for now: it is this contract's, written within its own valid_for_s of the build,
    and NOAA's part of it is not marked stale."""
    if not isinstance(cur, dict) or cur.get("contract") != SWX_CONTRACT:
        return False
    gen = _t(cur.get("generated"))
    valid = cur.get("valid_for_s")
    if gen is None or not _num(valid) or not gen - CLOCK_SLACK <= now <= gen + timedelta(seconds=valid):
        return False
    noaa = next((s for s in cur.get("sources") or [] if isinstance(s, dict) and s.get("id") == "noaa-swpc"), None)
    return bool(noaa) and not noaa.get("stale")


def _fetched(cur, source_id, fallback):
    s = next((s for s in cur.get("sources") or [] if isinstance(s, dict) and s.get("id") == source_id), None) or {}
    return s.get("fetched") if _t(s.get("fetched")) else fallback


def level_text(letter, n):
    """NOAA's level as NOAA writes it: 'G3 (strong)', 'below G1', or 'no reading' when the day has no value."""
    if not isinstance(n, int) or isinstance(n, bool) or not 0 <= n <= 5:
        return "no reading"
    return f"{letter}{n} ({LEVEL_NAMES[n]})" if n else f"below {letter}1"


def _usual_kp(cur):
    u = ((cur.get("usual") or {}).get("kp") or {}) if isinstance(cur.get("usual"), dict) else {}
    since = (cur.get("usual") or {}).get("since") if isinstance(cur.get("usual"), dict) else None
    return (u, since) if isinstance(since, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", since) else ({}, None)


# ---- one item per UTC day
def _advisories_for(cur, day, gen):
    """ICAO advisory series on file that were in force at any time in the UTC day -> (list or None, why not known)."""
    if "advisories" not in cur or cur.get("advisories_state"):
        return None, "the centres' list was not read for this file"
    since = (cur.get("advisories_meta") or {}).get("complete_from")
    if isinstance(since, str) and day < since:
        return None, f"the file keeps the centres' advisories from {plain_day(since)}"
    t0 = datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=UTC)
    out = []
    for ev in cur.get("advisories") or []:
        start = _t(ev.get("valid_from"))
        end = _t(ev.get("valid_to")) or (gen if ev.get("status") == "in force" else _t(ev.get("updated")))
        if start and end and start < t0 + timedelta(days=1) and end >= t0:
            out.append(ev)
    return out, None


def _advisory_short(ev):
    level = (f"{ICAO_LEVELS.get(ev['level'], ev['level'])} ({ev['level']}) observed" if ev.get("level") else
             f"{ICAO_LEVELS.get(ev['forecast_level'], ev['forecast_level'])} ({ev['forecast_level']}) forecast, none observed"
             if ev.get("forecast_level") else "no level observed")
    return f"{ev.get('centre') or 'centre not named'} {ev.get('nr') or ''} ({ev.get('effect_name') or ev.get('effect') or 'effect not named'}, {level})".replace("  ", " ")


def _s4_for(cur, day):
    """ESA's modelled S4 nowcast over the UTC day, from the file's captured hours -> dict, or (None, why)."""
    now_s4 = (cur.get("scintillation") or {}).get("s4_nowcast") if isinstance(cur.get("scintillation"), dict) else None
    rows = [(r.get("valid"), r.get("global_max")) for r in (now_s4 or {}).get("hourly") or []
            if isinstance(r, dict) and isinstance(r.get("valid"), str) and _num(r.get("global_max"))]
    if not rows:
        return None, "the nowcast was not read for this file"
    if min(v for v, _ in rows) >= f"{day}T00:00:00Z":      # the file keeps the latest captured hours only
        return None, "the file no longer holds all of the day's captured hours"
    mine = [m for v, m in rows if v[:10] == day]
    if not mine:
        return None, "no hour of the day was captured"
    return {"hours_captured": len(mine), "hours_at_or_above_050": sum(m >= S4_MOD for m in mine), "max": max(mine)}, None


def day_items(swx, now, published):
    """One item per finished UTC day. The day in progress has none, and neither has a day the file does not mark
    complete yet."""
    cur = swx["current"] if isinstance(swx.get("current"), dict) else {}
    index = swx.get("index") if isinstance(swx.get("index"), dict) else {}
    if index.get("contract") != SWX_CONTRACT:
        return []
    rows = {r["day"]: r for r in index.get("days") or [] if isinstance(r, dict) and isinstance(r.get("day"), str)}
    gen = _t(cur.get("generated")) or _t(index.get("generated")) or now
    usual, usual_since = _usual_kp(cur)
    out = []
    for back in range(1, int(CARRY / timedelta(days=1))):    # from yesterday back: the day in progress is never carried,
        day = (horizon(now) - timedelta(days=back)).date().isoformat()                # whatever the file says of it
        row = rows.get(day)
        if not row or not row.get("complete"):               # nothing is said of a day that is not finished
            continue
        rec = (swx.get("days") or {}).get(day)
        rec = rec if isinstance(rec, dict) else {}
        g, r, s = row.get("g_max"), row.get("r_max"), row.get("s_max")
        levels = [level_text("G", g), level_text("R", r), level_text("S", s)]
        if all(x == "no reading" for x in levels):
            continue
        state = f"The UTC day {plain_day(day)} is finished."
        if g == 0 and r == 0 and s == 0:
            head = "below G1, R1 and S1 on NOAA's scales"
        else:
            head = f"highest levels on NOAA's scales {', '.join(levels)}"
        kp = row.get("kp_max") if _num(row.get("kp_max")) else None
        kp_rows = rec.get("kp") if isinstance(rec.get("kp"), list) else []
        estimated = any(isinstance(k, dict) and k.get("kind") == "estimated" for k in kp_rows)
        flare = (rec.get("flare_max") or {}).get("class") if isinstance(rec.get("flare_max"), dict) else None
        pfu = rec.get("pfu_10mev_max") if _num(rec.get("pfu_10mev_max")) else None
        parts = [
            "geomagnetic storms " + levels[0] + (f" (largest 3-hour planetary Kp {kp:g}"
                                                 + (", with NOAA's estimate for some windows" if estimated else "") + ")" if kp is not None else ""),
            "radio blackouts " + levels[1] + (f" (largest solar flare {flare})" if flare else ""),
            "solar radiation storms " + levels[2] + (f" (highest proton flux at 10 MeV and above {amount(pfu)} pfu)" if pfu is not None else "")]
        text = [state, "Highest levels on NOAA's space weather scales, which are NOAA's classification: " + "; ".join(parts)
                + ". Kp is the planetary index of geomagnetic disturbance, from 0 to 9."]
        f107, ap = row.get("f107"), row.get("ap")
        text.append((f"Solar radio flux at 10.7 cm (F10.7) was {f107:g} sfu." if _num(f107) else
                     "No F10.7 value (solar radio flux at 10.7 cm) is on file for the day yet.")
                    + (f" NOAA's estimated planetary A index (Ap) was {ap:g}." if _num(ap) else ""))
        sources = [{**NOAA, "accessed_at": _fetched(cur, "noaa-swpc", _z(gen))}]
        adv, adv_why = _advisories_for(cur, day, gen)
        if adv is None:
            text.append(f"ICAO space weather advisories: not known for the day ({adv_why}).")
        else:
            text.append((f"{len(adv)} ICAO space weather advisory series on file for the day, each the issuing centre's "
                         "own classification, with the highest level of the whole series, which can run past the day: "
                         f"{'; '.join(_advisory_short(e) for e in adv)}." if adv else
                         "No ICAO space weather advisory is on file for the day.")
                        + " The four centres' advisories are kept from NOAA's bulletin server at each build, so one "
                          "replaced between two builds would be missing.")
            sources.append({**ICAO, "publisher": ICAO_ALL, "independence_group": "icao-swx-centres",
                            "credit": ICAO_ALL, "accessed_at": _fetched(cur, "icao-swx-advisories", _z(gen))})
        s4, s4_why = _s4_for(cur, day)
        if s4 is None:
            text.append(f"ESA's modelled S4 nowcast: not stated for the day ({s4_why}).")
        else:
            hits, n = s4["hours_at_or_above_050"], s4["hours_captured"]
            text.append("ESA's modelled S4 nowcast (a model output, not a measurement; S4 is an index of how strongly the "
                        "ionosphere makes a satellite signal's strength flicker) had "
                        + (f"cells at or above 0.5 in {hits} of the {n} captured hours of the day" if hits else
                           f"no cells at or above 0.5 in the {n} captured hours of the day")
                        + f" (highest modelled value {s4['max']:g}); 0.5 is ICAO's moderate threshold for amplitude "
                          "scintillation.")
            sources.append({**ESA, "accessed_at": _fetched(cur, "esa-swe-scint", _z(gen))})
        if kp is not None and _num(usual.get("median")) and _num(usual.get("p90")):
            text.append(f"For comparison, the median 3-hour Kp since {plain_day(usual_since)} is {usual['median']:g} and "
                        f"one window in ten is above {usual['p90']:g} (GFZ Potsdam's Kp index).")
            sources.append({**GFZ, "accessed_at": _fetched(cur, "gfz-kp", _z(gen))})
        text.append("A routine status reading: the levels and indices as published, not a departure from a usual level.")
        cov = round(min(1.0, len(kp_rows) / 8), 3) if kp_rows else 1.0
        p = {**COMMON, "ascope": ["events"], "status_class": "assessed",
             "id": f"noisefloor-swx-day-{day}", "subject_id": f"noisefloor-swx-day-{day}",
             "title": f"Space weather on {plain_day(day)}: {head}" + (f"; largest Kp {kp:g}" if kp is not None else ""),
             "summary": " ".join(text),
             "data_as_of": f"{day}T00:00:00Z", "data_as_of_precision": "day", "published_at": published,
             "event_start": f"{day}T00:00:00Z", "event_end": f"{day}T00:00:00Z", "event_time_precision": "day",
             "last_change": "none", "sources": sources,
             "measures": {"g_max": g, "r_max": r, "s_max": s, "kp_max": kp, "ap": ap if _num(ap) else None,
                          "f107_sfu": f107 if _num(f107) else None, "flare_max_class": flare, "protons_10mev_max_pfu": pfu,
                          "icao_advisories_on_file": len(adv) if adv is not None else None,
                          "s4_modelled": s4}}
        if kp is not None:
            p["measure"] = {"name": "kp_max", "value": kp,
                            "unit": "largest 3-hour planetary Kp of the UTC day (0 to 9), from NOAA"}
        p["coverage_fraction"] = cov                         # the day's 3-hour Kp windows on file, of eight
        out.append({"type": "Feature", "geometry": None, "properties": p})
    return out


# ---- one item per NOAA scale episode
def _noaa_words(scales, letter, level):
    """NOAA's own description of a level from scales.json -> (descriptor, quoted effects, frequency) or None."""
    lv = ((scales or {}).get("levels") or {}).get(f"{letter}{level}") if isinstance(scales, dict) else None
    if not isinstance(lv, dict):
        return None
    eff = " ".join(f"{e['label']} {e['text']}".strip() for e in lv.get("effects") or []
                   if isinstance(e, dict) and isinstance(e.get("label"), str) and isinstance(e.get("text"), str))
    return (lv.get("descriptor"), eff, lv.get("frequency")) if eff else None


def _driver(ep):
    """What NOAA's series reached, in plain words."""
    v = ep.get("value_max")
    if not _num(v):
        return None
    if ep["scale"] == "G":
        return f"the 3-hour planetary Kp, an index of geomagnetic disturbance from 0 to 9, reached {v:g}"
    if ep["scale"] == "R":
        return (f"the Sun's X-ray flux measured by the GOES satellites reached {v:.1e} W/m2"
                + (f", a class {ep['class_max']} solar flare" if ep.get("class_max") else ""))
    return (f"the flux of protons at 10 MeV and above measured by the GOES satellites reached {amount(v)} pfu (particles "
            "per square centimetre per second per steradian)")


def episode_items(swx, now, published):
    """One item per ended episode whose end is not later than horizon(now). An open one has none."""
    cur = swx["current"] if isinstance(swx.get("current"), dict) else {}
    if cur.get("contract") != SWX_CONTRACT:
        return []
    gen = _t(cur.get("generated"))
    if gen is None:
        return []
    usual, usual_since = _usual_kp(cur)
    out = []
    for ep in cur.get("episodes") or []:
        if not isinstance(ep, dict) or ep.get("scale") not in SCALE_NAMES or ep.get("start_truncated"):
            continue
        letter, level = ep["scale"], ep.get("level_max")
        start, peak = _t(ep.get("start")), _t(ep.get("peak"))
        if start is None or start > now or not isinstance(level, int) or isinstance(level, bool) or not 1 <= level <= 5:
            continue
        end = _t(ep.get("end"))                              # None while the spell is open: no item yet
        if end is None or end < start or end > horizon(now) or now - end > CARRY:
            continue
        name = f"{letter}{level} ({LEVEL_NAMES[level]})"
        driver = _driver(ep)
        text = [f"NOAA's space weather scales class this as {name}, the highest level reached in a spell at {letter}1 or "
                "above" + (f": {driver}." if driver else ".")]
        text.append(f"Start: {when(start)}."
                    + ((f" Peak: the 3 hours from {when(peak)}." if letter == "G" else f" Peak: {when(peak)}.") if peak else "")
                    + f" End: {when(end)}.")
        text.append("The spell's bounds follow the space weather file's rule on NOAA's own series"
                    + (f" ({ep['basis']})" if isinstance(ep.get("basis"), str) else "")
                    + ": it opens at the first value at or above level 1 and closes at the first value below it."
                    + (" Some of the Kp values are NOAA's estimates, which NOAA may revise." if ep.get("estimated") else ""))
        words = _noaa_words(swx.get("scales"), letter, level)
        if words:
            text.append(f"NOAA's description of {letter}{level}" + (f" ({words[0]})" if isinstance(words[0], str) else "")
                        + f", in NOAA's words: \"{words[1]}\""
                        + (f" NOAA gives its average frequency as \"{words[2]}\", one cycle being 11 years."
                           if isinstance(words[2], str) else "")
                        + " That is what NOAA says a level of this size can do; none of it was measured here.")
        sources = [{**NOAA, "url": NOAA_SCALES_URL, "accessed_at": _fetched(cur, "noaa-swpc", _z(gen))}]
        share = usual.get(f"g{level}_days_pct") if letter == "G" else None
        if _num(share):
            text.append(f"For comparison, {share:g}% of UTC days since {plain_day(usual_since)} had a highest Kp at "
                        f"G{level} or above (GFZ Potsdam's Kp index).")
            sources.append({**GFZ, "accessed_at": _fetched(cur, "gfz-kp", _z(gen))})
        iid = f"noisefloor-swx-episode-{letter.lower()}-{start:%Y%m%dT%H%MZ}"
        p = {**COMMON, "ascope": ["events"], "status_class": "assessed", "id": iid, "subject_id": iid,
             "title": f"{name} {SCALE_NAMES[letter]} on NOAA's scale, from {when(start)}",
             "summary": " ".join(text),
             "data_as_of": _z(end), "published_at": published, "event_start": _z(start), "event_end": _z(end),
             "last_change": "ended", "last_change_at": _z(end),
             "sources": sources, "coverage_fraction": 1.0,   # the scale's series was read in the build that wrote the file
             "measure": {"name": f"noaa_{letter.lower()}_scale_level_max", "value": level,
                         "unit": f"highest level on NOAA's {letter} scale in the spell, 1 (minor) to 5 (extreme): NOAA's classification"},
             "measures": {"scale": letter, "level_max": level, "value_max": ep.get("value_max"), "value_unit": ep.get("unit"),
                          "class_max": ep.get("class_max"), "start": _z(start), "peak": _z(peak) if peak else None,
                          "end": _z(end), "estimated": bool(ep.get("estimated")), "basis": ep.get("basis")}}
        out.append({"type": "Feature", "geometry": None, "properties": p})
    return out


# ---- one item per ICAO space weather advisory series
def _slug(s):
    return re.sub(r"[^a-z0-9]+", "-", str(s).lower()).strip("-")


def advisory_items(swx, now, published):
    """One item per advisory series that has ended, or whose next advisory is overdue, and whose newest advisory is
    not later than horizon(now). A series in force has none."""
    cur = swx["current"] if isinstance(swx.get("current"), dict) else {}
    if cur.get("contract") != SWX_CONTRACT:
        return []
    gen = _t(cur.get("generated"))
    if gen is None:
        return []
    listed = not cur.get("advisories_state")                 # the centres' list was read by the build that wrote the file
    out = []
    for ev in cur.get("advisories") or []:
        if not isinstance(ev, dict):
            continue
        issued, updated = _t(ev.get("issued")), _t(ev.get("updated"))
        if issued is None or updated is None or issued > updated or updated > horizon(now):
            continue                                          # its newest advisory is of the day in progress: not yet
        status = ev.get("status")
        ended = status == "ended"
        last = (_t(ev.get("valid_to")) or updated) if ended else updated
        if ended:
            if last > now or now - last > CARRY:
                continue
        elif not listed or status != "no later advisory on file" or now - updated > CARRY:
            continue                                          # in force, or nothing known of it from an old list
        centre = ev.get("centre") or "centre not named"
        nr = ev.get("nr") or (ev.get("advisories") or [None])[0]
        effect = ev.get("effect_name") or ev.get("effect") or "effect not named"
        level, fl = ev.get("level"), ev.get("forecast_level")
        if level:
            what = f"{ICAO_LEVELS.get(level, level)} ({level}) {effect} effects observed"
        elif fl:
            what = f"{ICAO_LEVELS.get(fl, fl)} ({fl}) {effect} effects forecast, none observed"
        else:
            what = f"{effect}, no level observed"
        text = [ev["text"] if isinstance(ev.get("text"), str) and ev["text"].strip() else
                f"{centre} issued an advisory on {effect} at {when(issued)}; status {status}."]
        if fl and not level:
            text.append("The level is the centre's forecast, not an observation.")
        coded = [f"effect {ev['effect']}" if isinstance(ev.get("effect"), str) else None,
                 f"area {ev['area_icao']}" if isinstance(ev.get("area_icao"), str) and ev["area_icao"] else None]
        if any(coded):
            text.append("As the centre coded it: " + "; ".join(c for c in coded if c) + ".")
        nrs = [n for n in ev.get("advisories") or [] if isinstance(n, str)]
        text.append(f"Advisories in this series: {', '.join(nrs)}; the latest was issued {when(updated)}." if len(nrs) > 1 else
                    f"The advisory was issued {when(updated)}.")
        name = ev.get("centre_name") if isinstance(ev.get("centre_name"), str) else centre
        text.append(f"This is the classification of the issuing centre ({name}) on ICAO's two advisory levels, moderate "
                    "(MOD) and severe (SEV); Noisefloor measured none of it. Advisories are kept from NOAA's bulletin "
                    "server at each build, and one replaced between two builds is missing.")
        key = _slug(nr) if nr else f"{issued:%Y%m%dT%H%MZ}".lower()
        iid = f"noisefloor-swx-advisory-{_slug(centre)}-{key}"
        start = _t(ev.get("valid_from")) or issued
        change_at = last if ended else issued
        p = {**COMMON, "ascope": ["events"], "status_class": "reported", "id": iid, "subject_id": iid,
             "title": f"ICAO space weather advisory {nr or ''} from {centre}: {what}, {status}".replace("  ", " "),
             "summary": " ".join(text),
             "data_as_of": _z(updated), "published_at": published, "event_start": _z(start),
             "last_change": "ended" if ended else "new", "last_change_at": _z(min(change_at, now)),
             "sources": [{**ICAO, "publisher": f"{name}, through NOAA's National Weather Service bulletin server",
                          "independence_group": "noaa" if centre == "SWPC" else f"icao-{_slug(centre)}", "credit": name,
                          "accessed_at": _fetched(cur, "icao-swx-advisories", _z(gen))}],
             "measures": {"centre": ev.get("centre"), "effect": ev.get("effect"), "level": level, "forecast_level": fl,
                          "observed": bool(ev.get("observed")), "status": status, "area": ev.get("area"),
                          "area_icao": ev.get("area_icao"), "valid_from": ev.get("valid_from"), "valid_to": ev.get("valid_to"),
                          "issued": ev.get("issued"), "updated": ev.get("updated"), "advisories": nrs}}
        if ended and last >= start:
            p["event_end"] = _z(last)
        if (cur.get("advisories_meta") or {}).get("listing_read"):
            p["coverage_fraction"] = 1.0                      # the centres' list was read in the build that wrote the file
        files = [f for f in ev.get("files") or [] if isinstance(f, str) and f.startswith("https://")]
        if files:
            p["archive_url"] = files[-1]                      # the kept bulletin, byte for byte
        out.append({"type": "Feature", "geometry": None, "properties": p})
    return out


# ---- all of them, checked
def build(swx, now, published=None, method=METHOD, report=print):
    """Every item for a build at `now` from the parts read() returned. An item that fails the feed contract is left
    out and named through `report`; a part that cannot be read yields nothing. A file that is missing, unreadable,
    old or marked stale yields no item at all."""
    published = published or _z(now)
    if not is_current(swx.get("current"), now):
        return []
    try:
        regs = registers.ids(Path(ROOT) / "doctrine")
    except Exception:  # noqa: BLE001
        regs = None
    out, seen = [], set()
    for make in (day_items, episode_items, advisory_items):
        try:
            feats = make(swx, now, published)
        except Exception as e:  # noqa: BLE001
            report(f"::warning::swx_feed: {make.__name__} skipped: {type(e).__name__}: {str(e)[:160]}")
            continue
        for f in feats:
            p = f["properties"]
            p["method_version"] = method
            errors = [x for x in contract.check(f, regs, rev=CONTRACT_REV) if x[1] == "error"]
            if errors or p["id"] in seen:
                report(f"::warning::swx_feed: {p['id']} left out: {errors[0][2] if errors else 'a second item with this id'}")
                continue
            seen.add(p["id"])
            out.append(f)
    return out


def lanes(swx, now):
    """The feed header's health entries for these items' two lanes, in the header's own form: `fresh` when the file
    can speak for now (and, for the advisories, the centres' list was read), `stale` when it is old or marked stale,
    `failing` when there is no file. Only a lane read on this build lets the history log end an item."""
    cur = swx.get("current") if isinstance(swx.get("current"), dict) else {}
    gen = _t(cur.get("generated")) if cur.get("contract") == SWX_CONTRACT else None
    at = _z(now)

    def entry(ok, label):
        if gen is None:
            return {"state": "failing", "checked_at": at, "last_ok": None, "last_error": "no space weather file in this build",
                    "failures": 1, "detail": f"{label}: nothing read"}
        as_of = _z(min(gen, now))
        if ok:
            return {"state": "fresh", "checked_at": at, "last_ok": at, "last_error": None, "failures": 0, "data_as_of": as_of,
                    "detail": f"{label}: read for the space weather file written {when(gen)}"}
        return {"state": "stale", "checked_at": at, "last_ok": as_of, "last_error": None, "failures": 0, "data_as_of": as_of,
                "detail": f"{label}: not current in the space weather file written {when(gen)}"}
    current = is_current(cur, now)
    return {"noaa-swpc": entry(current, "NOAA's scales and series"),
            "icao-swx-advisories": entry(current and "advisories" in cur and not cur.get("advisories_state"),
                                         "ICAO space weather advisories")}


def extend(feed, site, now=None, report=print, health=False):
    """Append the items to a built feed, in place; returns how many. Existing items are untouched, and so is the
    header unless health is set, which adds lanes() to its `health` member."""
    published = feed["generated_at"]
    now = now or _t(published) or datetime.now(UTC)
    swx = read(site)
    have = {f["properties"]["id"] for f in feed["features"]}
    items = [f for f in build(swx, now, published, feed.get("method_version") or METHOD, report)
             if f["properties"]["id"] not in have]
    feed["features"] += items
    if health:
        feed["health"] = {**(feed.get("health") or {}), **lanes(swx, now)}
    return len(items)


def main(argv):
    argv = list(argv)
    now = datetime.now(UTC).replace(microsecond=0)
    if "--now" in argv:
        i = argv.index("--now")
        now = _t(argv[i + 1]) if i + 1 < len(argv) else None
        if now is None:
            sys.exit(__doc__)
        del argv[i:i + 2]
    site = argv[0] if argv else os.path.join(ROOT, "site")
    json.dump(build(read(site), now), sys.stdout, ensure_ascii=False, indent=1)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main(sys.argv[1:])
