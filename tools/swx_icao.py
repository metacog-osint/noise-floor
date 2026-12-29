#!/usr/bin/env python3
"""swx_icao.py: ICAO space weather advisories of the four centres, for the space weather file (contract nf-swx/1).

Used by tools/swx_now.py. Standard library only.

The four ICAO space weather centres (SWPC; PECASUS; ACFJ; CRC) send their advisories (WMO heading FNXX) to NOAA's public
bulletin server (https://tgftp.nws.noaa.gov/data/raw/fn/), which keeps only the latest bulletin per heading and issuing
office: the advisory that ends an event overwrites the one that gave its level and area. So every run reads the listing
and keeps each new bulletin, byte for byte, as `fnxx01.efkl_20261110T0630Z.txt` (the listing's file and its
Last-Modified minute) in release swx-advisories-YYYY-MM. Nothing is ever removed from that store.

An advisory is the centre's own statement that it observed (OBS SWX) or forecasts (FCST SWX) a GNSS, HF COM, radiation
or SATCOM effect at ICAO's moderate (MOD) or severe (SEV) level over an area. Advisories of one event are linked by
NR RPLC (the advisory each one replaces), so an event runs from its first observation to the advisory that ends it
("NO SWX EXP"). A forecast is always labelled a forecast, never shown as observed. Test advisories are counted and
left out.

The words for the sunlit and dark halves of the Earth. Bulletins in the format in use since Amendment 82 to ICAO
Annex 3 (November 2025) write DAYSIDE and NIGHTSIDE; the earlier template wrote DAYLIGHT SIDE and had no word for the
night side. Source: ICAO Meteorology Panel, Space Weather User Workshop, Rome, 20 October 2025, presentation SP04
"Space Weather Advisory", slide "Amendment 82 (November 2025)": '"DAYLIGHT SIDE" replaced with "DAYSIDE" and
"NIGHTSIDE"', and 'MOD and SEV directly linked to the affected region instead of being reported in a separate line'
(https://www.icao.int/sites/default/files/METP/Event%20and%20Workshop/SWX%20User%20Workshop%202025/METP-SWX-User-Workshop-SP04-Space-Weather-Advisory.pdf,
read 11 Dec 2026). The template itself is Table A7-4 of ICAO's PANS-MET (Doc 10157), Appendix 7; before Amendment 82
it was Table A2-3 of Annex 3, Appendix 2. All three wordings are read, so a kept bulletin of either format keeps its area.
"""
import os
import re
from datetime import datetime, timedelta, timezone

UTC = timezone.utc
LISTING = "https://tgftp.nws.noaa.gov/data/raw/fn/"
OFFICES = ("kwnp", "efkl", "egrr", "lfpw", "ymmc", "uuag", "zbbb")
CENTRES = {"SWPC": "NOAA Space Weather Prediction Center (SWPC), ICAO space weather centre",
           "PECASUS": "PECASUS consortium, led by the Finnish Meteorological Institute, ICAO space weather centre",
           "ACFJ": "ACFJ consortium (Australia, Canada, France and Japan), ICAO space weather centre",
           "CRC": "CRC consortium (China and Russia), ICAO space weather centre"}
ROW = re.compile(r'<a href="(fnxx0\d)\.([a-z]{4})\.\.txt">[^<]*</a></td><td[^>]*>(\d{2}-[A-Z][a-z]{2}-\d{4} \d{2}:\d{2})')
NAME = re.compile(r"^(fnxx0\d)\.([a-z]{4})_(\d{8})T(\d{4})Z\.txt$")
HEAD = re.compile(r"^\s*(FNXX\d\d)\s+([A-Z]{4})\s+(\d{6})", re.M)
FIELD = re.compile(r"^\s*(STATUS|DTG|SWXC|SWX EFFECT|ADVISORY NR|NR RPLC|OBS SWX|FCST SWX\s*\+\s*(\d+)\s*HR|RMK|NXT ADVISORY)\s*:\s*(.*)$")
NR = re.compile(r"\b(\d{4}/\d{1,4})\b")
LEVELS = ("MOD", "SEV")
LEVEL_WORD = {"MOD": "moderate", "SEV": "severe"}
EFFECT_NAME = {"GNSS": "GNSS", "HF COM": "HF radio", "RADIATION": "radiation", "SATCOM": "SATCOM"}
# the sunlit and the dark half of the Earth, as the advisory template writes them: DAYSIDE and NIGHTSIDE since Amendment 82
# to Annex 3 (November 2025), DAYLIGHT SIDE before it
SIDES = ((r"\bDAYSIDE\b|\bDAYLIGHT\s+SIDE\b", "dayside"), (r"\bNIGHTSIDE\b", "nightside"))
# ICAO's latitude bands: high, middle and equatorial latitudes of each hemisphere
BANDS = {"HNH": (60, 90), "MNH": (30, 60), "EQN": (0, 30), "EQS": (-30, 0), "MSH": (-60, -30), "HSH": (-90, -60)}


def iso(t):
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if t else None


def ts(s):
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


# ---- the listing and the store
def listing(html):
    """NOAA's directory listing -> [(file, store name, Last-Modified)] for the FNXX files of the seven offices."""
    out = []
    for m in ROW.finditer(html or ""):
        if m[2] in OFFICES:
            t = datetime.strptime(m[3], "%d-%b-%Y %H:%M").replace(tzinfo=UTC)
            out.append((f"{m[1]}.{m[2]}..txt", f"{m[1]}.{m[2]}_{t:%Y%m%dT%H%M}Z.txt", t))
    return out


def is_bulletin(text, name):
    m = NAME.match(name)
    first = text[:40].lstrip().upper()
    return bool(m) and first.startswith(f"{m[1].upper()} {m[2].upper()} ") and "SWX ADVISORY" in text


def name_time(name):
    m = NAME.match(name)
    return datetime.strptime(m[3] + m[4], "%Y%m%d%H%M").replace(tzinfo=UTC) if m else None


def read_store(folder):
    """[(store name, text)] for every kept bulletin in the folder, oldest first."""
    names = sorted((n for n in os.listdir(folder) if name_time(n)), key=lambda n: (name_time(n), n)) if folder and os.path.isdir(folder) else []
    return [(n, open(os.path.join(folder, n), "rb").read().decode("ascii", "replace")) for n in names]


def capture(folder, getter, limit=40):
    """Read the listing and keep every bulletin not yet in the folder. -> {"listed", "new": [names], "failed": [..]}.
    Raises when the listing cannot be read or names no bulletin (the page changed)."""
    rows = listing(getter(LISTING).decode("utf-8", "replace"))
    if not rows:
        raise RuntimeError("no FNXX bulletin of the seven offices in NOAA's listing (page changed?)")
    os.makedirs(folder, exist_ok=True)
    out = {"listed": len(rows), "new": [], "failed": []}
    for file, name, _ in rows:
        if os.path.exists(os.path.join(folder, name)) or len(out["new"]) >= limit:
            continue
        try:
            data = getter(LISTING + file)
            if not is_bulletin(data.decode("ascii", "replace"), name):
                raise RuntimeError(f"not an FNXX space weather advisory ({len(data)} bytes)")
            open(os.path.join(folder, name), "wb").write(data)
            out["new"].append(name)
        except Exception as e:  # noqa: BLE001
            out["failed"].append(f"{file}: {str(e)[:120]}")
    return out


# ---- one bulletin -> its advisory
def parse_time(s):
    m = re.search(r"(\d{8})/(\d{4})Z", s or "")
    return datetime.strptime(m[1] + m[2], "%Y%m%d%H%M").replace(tzinfo=UTC) if m else None


def group_time(s, near):
    """'10/0216Z' (day/hour-minute) -> the time with that day nearest `near` (the advisory's own time)."""
    m = re.match(r"\s*(\d{2})/(\d{2})(\d{2})Z", s or "")
    if not m:
        return None
    best = None
    for k in (-1, 0, 1):
        y, mo = near.year, near.month + k
        y, mo = (y - 1, 12) if mo < 1 else (y + 1, 1) if mo > 12 else (y, mo)
        try:
            t = datetime(y, mo, int(m[1]), int(m[2]), int(m[3]), tzinfo=UTC)
        except ValueError:
            continue
        if best is None or abs(t - near) < abs(best - near):
            best = t
    return best


def _deg(tok):
    """'S30' -> -30, 'N1530' -> 15.5, 'W075' -> -75, 'E12030' -> 120.5."""
    h, d = tok[0], tok[1:]
    n = 2 if h in "NS" else 3
    v = int(d[:n]) + (int(d[n:n + 2]) / 60 if len(d) > n else 0)
    return -v if h in "SW" else v


def _lat(lo, hi):
    f = lambda v: f"{abs(v):g}"  # noqa: E731
    return f"{f(lo)}-{f(hi)}°N" if lo >= 0 else f"{f(hi)}-{f(lo)}°S" if hi <= 0 else f"{f(lo)}°S-{f(hi)}°N"


def _lon1(v):
    return f"{abs(v):g}°{'E' if v >= 0 else 'W'}" if abs(v) not in (0, 180) else f"{abs(v):g}°"


def _lon(w, e):
    f = lambda v: f"{abs(v):g}"  # noqa: E731
    return f"{f(w)}-{f(e)}°E" if w >= 0 and e >= 0 else f"{f(e)}-{f(w)}°W" if w <= 0 and e <= 0 else f"{f(w)}°W-{f(e)}°E"


def area(text):
    """An ICAO area: a polygon of points, latitude bands with a longitude range, or DAYSIDE / NIGHTSIDE (DAYLIGHT SIDE
    in bulletins of the format before Amendment 82; see the module's opening text), with an optional flight-level limit. -> {"raw", "text", "kind", "lat": [lo, hi] or None, "lon": [west, east] or None}."""
    t = " ".join((text or "").split())
    out = {"raw": t, "text": t, "kind": None, "lat": None, "lon": None}
    fl = re.search(r"\b(ABV FL\d{3}|FL\d{3}\s*-\s*\d{3})\b", t)
    flt = ""
    if fl:
        flt = (" above FL" + fl[1][-3:]) if fl[1].startswith("ABV") else f" at FL{fl[1][2:].replace(' ', '')}"
    pts = re.findall(r"\b([NS]\d{2}(?:\d{2})?)\s+([EW]\d{3}(?:\d{2})?)\b", t)
    if len(pts) >= 3:
        lats, lons = [_deg(a) for a, _ in pts], [_deg(b) for _, b in pts]
        out.update(kind="polygon", lat=[min(lats), max(lats)], lon=[min(lons), max(lons)],
                   text=f"{_lat(min(lats), max(lats))}, {_lon(min(lons), max(lons))}{flt}")
        return out
    bands = [b for b in BANDS if re.search(rf"\b{b}\b", t)]
    if bands:
        lo, hi = min(BANDS[b][0] for b in bands), max(BANDS[b][1] for b in bands)
        whole = sum(BANDS[b][1] - BANDS[b][0] for b in bands) == hi - lo
        lr = re.search(r"\b([EW]\d{3}(?:\d{2})?)\s*-\s*([EW]\d{3}(?:\d{2})?)\b", t)
        lon_txt = "all longitudes"
        out.update(kind="bands", lat=[lo, hi], bands=bands)
        if lr:
            w, e = _deg(lr[1]), _deg(lr[2])
            out["lon"] = [w, e]
            if abs(w - e) not in (0, 360):
                lon_txt = f"{_lon1(w)} to {_lon1(e)}"
        out["text"] = f"{_lat(lo, hi) if whole else ' and '.join(_lat(*BANDS[b]) for b in bands)}, {lon_txt}{flt}"
        return out
    for words, side in SIDES:
        if re.search(words, t):
            out.update(kind=side, text=f"the {side}{flt}")
            return out
    return out


def groups(value, effect_level):
    """An OBS or FCST value after its time -> ("NO SWX EXP" | "NOT AVBL" | None, [{"level", "area"}])."""
    v = " ".join((value or "").split())
    if not v:
        return None, []
    for state in ("NO SWX EXP", "NOT AVBL"):
        if v.startswith(state):
            return state, []
    parts = re.split(r"\b(MOD|SEV)\b", v)
    out = []
    if parts[0].strip():          # an area with no level word: the level is on the SWX EFFECT line (the older format)
        out.append({"level": effect_level, "area": area(parts[0])})
    for i in range(1, len(parts), 2):
        out.append({"level": parts[i], "area": area(parts[i + 1] if i + 1 < len(parts) else "")})
    return None, out


def parse(text):
    """One bulletin -> its advisory, or None when it is not an ICAO space weather advisory."""
    text = text.replace("\r", "")
    if "SWX ADVISORY" not in text:
        return None
    h = HEAD.search(text)
    fields, key = {}, None
    for line in text.splitlines():
        m = FIELD.match(line)
        if m:
            key = f"FCST +{int(m[2])}" if m[2] else m[1]
            fields[key] = m[3].strip()
        elif key and line.strip() and not HEAD.match(line) and "SWX ADVISORY" not in line:
            fields[key] += " " + line.strip()
    fields = {k: v.rstrip("=").strip() for k, v in fields.items()}
    dtg = parse_time(fields.get("DTG", ""))
    if not dtg:
        return None
    effects = []
    for e in re.split(r"\s+AND\s+", " ".join(fields.get("SWX EFFECT", "").split())):
        lv = next((x for x in LEVELS if e.endswith(" " + x)), None)
        effects.append({"effect": e[: -len(lv) - 1].strip() if lv else e.strip(), "level": lv})
    eff_level = max((x["level"] for x in effects if x["level"]), key=LEVELS.index, default=None)

    def line(k):
        v = fields.get(k)
        if v is None:
            return None
        t = group_time(v, dtg)
        state, gs = groups(re.sub(r"^\s*\d{2}/\d{4}Z", "", v), eff_level)
        return {"time": iso(t), "state": state, "groups": gs}
    rmk = " ".join(fields.get("RMK", "").split())
    status = " ".join(fields.get("STATUS", "").split()) or None
    test = bool(status and status.upper() in ("TEST", "EXER")) or bool(
        re.search(r"\bTEST\b", rmk) and re.search(r"DISREGARD|DI SREGARD|TEST TEST|TEST ADVISORY", rmk))
    nxt = fields.get("NXT ADVISORY", "")
    nr = NR.search(fields.get("ADVISORY NR", ""))
    return {"heading": h[1] if h else None, "office": h[2] if h else None, "centre": fields.get("SWXC", "").strip() or None,
            "nr": nr[1] if nr else None, "replaces": NR.findall(fields.get("NR RPLC", "")), "dtg": iso(dtg),
            "effect": " and ".join(x["effect"] for x in effects), "status": status, "test": test,
            "obs": line("OBS SWX"), "fcst": {k.split("+")[1]: line(k) for k in fields if k.startswith("FCST +")},
            "rmk": rmk, "next": iso(parse_time(nxt)) if parse_time(nxt) else ("none" if "NO FURTHER" in nxt else None)}


def collect(files):
    """[(store name, text)] -> (advisories, tests): each advisory once (a bulletin sent by two offices counts once)."""
    seen, adv, tests = set(), [], []
    for name, text in files:
        a = parse(text)
        if not a or not a["nr"]:
            continue
        k = (a["centre"], a["nr"], a["dtg"], a["effect"])
        if k in seen:
            continue
        seen.add(k)
        a["file"] = name
        (tests if a["test"] else adv).append(a)
    adv.sort(key=lambda a: (a["dtg"], a["centre"] or "", a["nr"]))
    return adv, tests


# ---- advisories linked into events
def _rank(lv):
    return LEVELS.index(lv) if lv in LEVELS else -1


def events(adv, now):
    """Link advisories by NR RPLC. Each event: the centre, the effect, the highest level the centre OBSERVED (None when it
    only forecast one), the area of that observation, valid_from (the first observation at a level, else the first
    advisory), valid_to (the observation time of the advisory that ends it, None while in force), and status: "in force",
    "ended", or "no later advisory on file" (the next one was due and none has been kept)."""
    by = {(a["centre"], a["nr"]): a for a in adv}
    nxt = {}
    for a in adv:
        for r in a["replaces"]:
            if (a["centre"], r) in by:
                nxt.setdefault((a["centre"], r), a)
    out = []
    for h in (a for a in adv if not any((a["centre"], r) in by for r in a["replaces"])):
        chain, a = [h], h
        while (a["centre"], a["nr"]) in nxt and nxt[(a["centre"], a["nr"])] not in chain:
            a = nxt[(a["centre"], a["nr"])]
            chain.append(a)
        obs = [(x["obs"]["time"], g) for x in chain if x.get("obs") for g in x["obs"]["groups"] if g["level"]]
        fc = [g["level"] for x in chain for f in x["fcst"].values() if f for g in f["groups"] if g["level"]]
        last = chain[-1]
        lobs = last.get("obs") or {}
        top = max(obs, key=lambda o: (_rank(o[1]["level"]), o[0] or "")) if obs else None
        start = min((o[0] for o in obs if o[0]), default=None) or chain[0]["dtg"]
        due = None
        if lobs.get("state") == "NO SWX EXP":
            end, status = lobs.get("time") or last["dtg"], "ended"
        elif last.get("next") == "none":
            end, status = last["dtg"], "ended"
        elif last.get("next") and ts(last["next"]) + timedelta(hours=1) < now:
            end, status, due = None, "no later advisory on file", last["next"]
        else:
            end, status = None, "in force"
        centre, effect = h["centre"], h["effect"]
        ev = {"id": f"{centre}-{chain[0]['nr']}", "centre": centre, "centre_name": CENTRES.get(centre, centre),
              "effect": effect, "effect_name": EFFECT_NAME.get(effect, effect.lower()),
              "level": top[1]["level"] if top else None, "level_name": LEVEL_WORD.get(top[1]["level"]) if top else None,
              "forecast_level": (max(fc, key=LEVELS.index) if fc else None) if not top else None,
              "observed": bool(top), "status": status,
              "area": top[1]["area"]["text"] if top else None,
              "area_box": {"lat": top[1]["area"]["lat"], "lon": top[1]["area"]["lon"], "kind": top[1]["area"]["kind"]} if top else None,
              "area_icao": top[1]["area"]["raw"] if top else None,
              "valid_from": start, "valid_to": end, "issued": chain[0]["dtg"], "updated": last["dtg"], "next_due": due,
              "nr": chain[0]["nr"], "advisories": [x["nr"] for x in chain], "files": [x["file"] for x in chain],
              "replaces_missing": [r for r in h["replaces"]]}
        ev["text"] = describe(ev)
        out.append(ev)
    out.sort(key=lambda e: (e["valid_from"], e["centre"] or "", e["nr"]), reverse=True)
    return out


def _z(s):
    t = ts(s)
    return f"{t:%H:%M} UTC {t.day} {t:%b %Y}"


def describe(e):
    """One event as a sentence in the centre's own terms. Observed levels only; a forecast is called a forecast."""
    nrs = e["advisories"]
    adv = f"advisor{'ies' if len(nrs) > 1 else 'y'} " + (f"{', '.join(nrs[:-1])} and {nrs[-1]}" if len(nrs) > 1 else nrs[0])
    tail = {"ended": f", ended {_z(e['valid_to'])}" if e["valid_to"] else ", ended",
            "in force": ", in force",
            "no later advisory on file": f", with no later advisory on file (one was due by {_z(e['next_due'])})" if e["next_due"] else ""}[e["status"]]
    name = e["effect_name"]
    an = "an" if name[0] in "aeiouH" else "a"
    if e["level"]:
        return f"{e['centre']} observed {LEVEL_WORD[e['level']]} ({e['level']}) {name} effects over {e['area']} from {_z(e['valid_from'])}{tail} ({adv})."
    if e["forecast_level"]:
        return (f"{e['centre']} forecast {LEVEL_WORD[e['forecast_level']]} ({e['forecast_level']}) {name} effects at {_z(e['issued'])} "
                f"and observed none{tail} ({adv}).")
    if e["replaces_missing"] and e["status"] == "ended":
        return (f"{e['centre']} ended {an} {name} event at {_z(e['valid_to'])} ({adv}). The advisory that began it, "
                f"{', '.join(e['replaces_missing'])}, was not kept.")
    return f"{e['centre']} issued {an} {name} advisory at {_z(e['issued'])} with no level observed{tail} ({adv})."


def overlaps(ev, t0, t1, now):
    """True when the event was in force at any time in t0..t1 (an event with no end runs to its last advisory or now)."""
    end = ts(ev["valid_to"]) if ev["valid_to"] else (now if ev["status"] == "in force" else ts(ev["updated"]))
    return ts(ev["valid_from"]) < t1 and end >= t0
