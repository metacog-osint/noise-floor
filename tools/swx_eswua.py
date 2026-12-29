#!/usr/bin/env python3
"""swx_eswua.py: measured S4 at single ground receivers, from INGV's eSWua scintillation network.

  python tools/swx_eswua.py                 print the block as it would go into the space weather file
  python tools/swx_eswua.py --stations      the service's own station table beside the table kept here

Called by tools/swx_now.py, which puts block()'s result under scintillation.ground_s4 of current.json (contract
nf-swx/1). Standard library only. Registry row `ingv-eswua-scint` (CC BY 4.0; the citation and each receiver's owner
are carried in `credit`).

What the source gives. eSWua (electronic Space Weather upper atmosphere database, INGV) serves each receiver's
level-I scintillation indices, one record per satellite per minute, through an open web service with no login
(http://ws-eswua.rm.ingv.it/scintillation.php/records/ws<code>, which redirects to /swit/scintillation/...). The
receivers are Septentrio PolaRx5S and PolaRxS scintillation monitors. `s4_l1_slant` is, in the source's words, the
"Slant s4 index on the first frequency", evaluated from the total S4 and its thermal-noise correction; `dt` is the
"measurement time UTC". The source applies no elevation mask and does not convert this field to vertical.

What is read, per station and run (two or three small requests, a fourth and fifth only on a disturbed day):
  newest     every record of the last 45 minutes at 30 degrees elevation or more (the service adds each station's
             records in batches about every 15 minutes). The reading is the highest S4 on any one kept satellite in
             the newest 15 one-minute records the receiver reported, with the median over the same satellite-minutes.
             No kept record in the 45 minutes: the station is stale and carries no value.
  highest    the highest values of the 24 hours before, asked for in two 12-hour requests (the service's guide asks for
             spans of 12 hours or less), sorted by the server so each answer is a few rows.
  minutes    only when the highest reached 0.5: the satellite-minutes at 0.5 or more, to count those at 0.5 and at 0.8.
Satellites kept are those of the ground-truth rule in docs/validation/cosmic2-limb-s4.md section 3: GPS, GLONASS,
Galileo, BeiDou from C06 and QZSS J01-J06. SBAS and the other geostationary or geosynchronous satellites are left
out: their lines of sight hardly move, so a steady reflection near the antenna reads as S4 hour after hour.

Rules. Every value is one receiver's own measurement and is labelled "measured S4 at <station>, one receiver". It is
never extended to a region, never mapped as an area, and never set beside or blended with the modelled S4 nowcast or
the COSMIC-2 limb S4 of the same file. 0.5 and 0.8 are named only as ICAO's moderate and severe thresholds for
amplitude scintillation, and only as context for a single receiver's reading. A station with no current record is
stale and has no value: silence is never written as 0. Nothing here raises into the caller, and the network time of
the whole part is capped (BUDGET_S); what has not arrived by then is marked stale.
"""
import json
import statistics
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

UTC = timezone.utc
UA = "noise-floor (space weather collector; https://noisefloor.theintelligence.company)"
BASE = "http://ws-eswua.rm.ingv.it/swit/scintillation/records/"      # the service answers on http only
SOURCE_ID = "ingv-eswua-scint"
LANDING = "http://www.eswua.ingv.it/ewphp/landing.php?doi=gnss"
DOI = "https://doi.org/10.13127/ESWUA/GNSS"
BUDGET_S = 18                 # network time for the whole part; what has not arrived by then is marked stale
TIMEOUT_S = 8                 # per request
WORKERS = 5                   # stations read at once
ELEV_MIN = 30                 # degrees; applied here, the source applies none
READ_MIN = 45                 # the newest request looks this far back; no kept record in it means stale
WINDOW_MIN = 15               # the reading covers the newest minutes the receiver reported, this many
HIGH_H = 24                   # the highest value looks this far back ...
SPAN_H = 12                   # ... in requests of this many hours, as the service's guide asks
TOP_N = 20                    # rows per sorted request; the first kept one is the span's highest
S4_MOD, S4_SEV = 0.5, 0.8     # ICAO's moderate and severe thresholds for amplitude scintillation; context only
FIELD = "s4_l1_slant"
COLS = "PRN,svid,dt,elevation," + FIELD

CITATION = ("Upper atmosphere physics and radiopropagation Working Group; Cesaroni, C.; De Franceschi, G.; Marcocci, C.; "
            "Pica, E.; Romano, V.; Spogli, L. Electronic Space Weather Upper Atmosphere Database (eSWua) - GNSS "
            "Scintillation Data, Version 1.0. Istituto Nazionale di Geofisica e Vulcanologia (INGV), 1 August 2020. "
            "https://doi.org/10.13127/ESWUA/GNSS")
OWNERS = {      # the service's data_owner codes -> the institutions (eSWua's collaborations page links each one)
    "INGV": "INGV", "ASI": "Italian Space Agency (ASI)", "KSA": "Kenya Space Agency", "KNMI": "KNMI (Netherlands)",
    "KLU": "KL University (India)", "NAVIS": "NAVIS Centre, Hanoi University of Science and Technology",
    "IAP": "Institute of Atmospheric Physics of the Czech Academy of Sciences",
}
# The network's ten low-latitude receivers, from the service's own station table (records/wsstation, read 11 Dec 2026):
# code, name, place, latitude, longitude, data owner(s), receiver. Names are spelled out where the table shortens them
# ("Broglio Space Center" is at Malindi; "SaoPaolo", "KLUniversity"). Coordinates are the table's. The network's
# high-latitude and mid-latitude receivers are not read: amplitude scintillation is a low-latitude effect first.
STATIONS = (
    ("lag0p", "Lagos", "Nigeria", 6.729469, 3.414128, ("INGV",), "Septentrio PolaRx5S"),
    ("nai0p", "Nairobi", "Kenya", -1.288398, 36.800694, ("KSA",), "Septentrio PolaRx5S"),
    ("mal0p", "Malindi", "Broglio Space Center, Kenya", -2.995556, 40.194444, ("INGV", "ASI"), "Septentrio PolaRx5S"),
    ("tuc0p", "Tucumán", "Argentina", -23.727, -65.23, ("INGV",), "Septentrio PolaRx5S"),
    ("sao0p", "São Paulo", "Brazil", -23.5, -46.7, ("INGV",), "Septentrio PolaRxS"),
    ("sab0p", "Saba", "Caribbean Netherlands", 17.621, -63.243, ("KNMI",), "Septentrio PolaRx5S"),
    ("klu0p", "KL University", "Andhra Pradesh, India", 16.440342, 80.623689, ("KLU",), "Septentrio PolaRx5S"),
    ("dha0p", "Dhaka", "Bangladesh", 23.837448, 90.357175, ("INGV",), "Septentrio PolaRx5S"),
    ("han0p", "Hanoi", "Vietnam", 21.0046, 105.8439, ("NAVIS",), "Septentrio PolaRxS"),
    ("ken0p", "Kenting", "Taiwan", 21.91325, 120.848194, ("IAP", "INGV"), "Septentrio PolaRxS"),
)

# What a reader should know about a listed position. The service's table gives tuc0p a latitude about 340 km north of
# the city its host institution is in; the table's value is carried as listed, and which is right is not verified.
POSITION_NOTES = {
    "tuc0p": ("Position as listed in the service's station table (23.727°S, 65.23°W). The same table names the host "
              "institution as UNT, the Universidad Nacional de Tucumán, whose city, San Miguel de Tucumán, is at about "
              "26.8°S, 65.2°W, some 340 km to the south. Which position is right is unverified."),
}

LABEL = ("Measured S4 at single ground receivers (INGV eSWua). Each value is measured at one station, on that receiver's "
         "own satellite links: a reading at that station, not a value for a region")
QUANTITY = ("S4 is the amplitude scintillation index: how much a satellite signal's strength flickered over one minute (the "
            "standard deviation of its received power divided by the mean), from 0 for a steady signal to about 1. The "
            "value is eSWua's s4_l1_slant: S4 on each constellation's first frequency (GPS and GLONASS L1 C/A, Galileo E1, "
            "BeiDou B1), with the receiver's own thermal-noise part removed, along the slant line of sight to the "
            "satellite and not converted to vertical.")
VALUE_NOTE = ("measured_s4 is the highest one-minute S4 on any one satellite at 30 degrees elevation or more in the newest "
              "15 one-minute records the receiver reported (record times interval_start to interval_end); time is the "
              "record's own time and satellite the link it was measured on. measured_s4_median is the median over every satellite-minute of "
              "the same interval: the highest is the worst single link, the median what most links saw. highest_24h is "
              "the highest such value in the 24 hours before this file was built, among the minutes the receiver "
              "reported; hours with no report are not marked, so a low highest value does not show that those hours "
              "were quiet. A station with no record in the last 45 minutes is stale and has no measured_s4.")
SATELLITES_NOTE = ("Satellites kept: GPS, GLONASS, Galileo, BeiDou from C06 and QZSS J01 to J06. Left out: SBAS and the "
                   "other geostationary or geosynchronous satellites (BeiDou C01 to C05, QZSS Q07, NavIC), whose lines of "
                   "sight hardly move, so a steady reflection near the antenna reads as S4 hour after hour; and records "
                   "with no satellite name. The source applies no elevation mask; the 30-degree mask is applied here, "
                   "because signals from low satellites pick up reflections from the ground (multipath).")
THRESHOLDS_NOTE = ("0.5 and 0.8 are ICAO's moderate and severe thresholds for amplitude scintillation. minutes_at_050 and "
                   "minutes_at_080 count the satellite-minutes at or above them at this one receiver in the same 24 "
                   "hours, as context for its own reading. A single such minute can be a reflection near the antenna "
                   "rather than the ionosphere. The counts are not an ICAO advisory and say nothing about any other "
                   "place.")
ONE_RECEIVER_NOTE = ("One receiver sees only its own lines of sight, which cross the ionosphere within about 550 km of the "
                     "station. Scintillation comes in patches tens to hundreds of kilometres across, so a reading says "
                     "nothing about a place without a receiver. These values are never drawn as an area and are not "
                     "compared with the modelled S4 nowcast or the COSMIC-2 limb S4 in this file.")
CONSTELLATIONS = {"G": "GPS", "R": "GLONASS", "E": "Galileo", "C": "BeiDou", "J": "QZSS", "Q": "QZSS", "I": "NavIC",
                  "S": "SBAS"}


def iso(t):
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if t else None


def get(url, timeout=TIMEOUT_S):
    """The answer's bytes. `timeout` bounds the connection and each read, and the whole answer too: an answer still
    arriving after `timeout` seconds is dropped, so a slow trickle cannot hold the run."""
    end = time.monotonic() + timeout
    parts = []
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=timeout) as r:
        while True:
            part = r.read(65536)
            if not part:
                return b"".join(parts)
            parts.append(part)
            if time.monotonic() > end:
                raise TimeoutError("the answer took longer than the time allowed")


def owners_text(codes):
    return "; ".join(OWNERS.get(c, c) for c in codes)


def credit():
    """The citation the source asks for, the licence, and the owner of every receiver read."""
    seen = []
    for st in STATIONS:
        for c in st[5]:
            if c not in seen:
                seen.append(c)
    seen.sort(key=lambda c: (c != "INGV", list(OWNERS).index(c) if c in OWNERS else 99))
    return f"{CITATION} (CC BY 4.0). Receivers owned by: {owners_text(seen)}."


def keep_svid(s):
    """eSWua satellite ids kept: GPS 1-37, GLONASS 38-68, Galileo 71-106, BeiDou from C06 146-177, QZSS J01-J06 181-186."""
    try:
        s = int(s)
    except (TypeError, ValueError):
        return False
    return 1 <= s <= 68 or 71 <= s <= 106 or 146 <= s <= 177 or 181 <= s <= 186


def _q(t):
    return t.astimezone(UTC).strftime("%Y-%m-%d%%20%H:%M:%S")


def _where(code, t0, t1):
    """The station's records from t0 to t1 at the mask or above, without the id ranges that hold only satellites left
    out (107-145 and 187 on); keep_svid() does the rest on the answer."""
    return (f"{BASE}ws{code}?filter=dt,bt,{_q(t0)},{_q(t1)}&filter=elevation,ge,{ELEV_MIN:g}"
            f"&filter=svid,nbt,107,145&filter=svid,lt,187")


def newest_url(code, now):
    return f"{_where(code, now - timedelta(minutes=READ_MIN), now)}&include={COLS}"


def top_url(code, t0, t1):
    """The span's highest values first; `ge,0` leaves out records with no S4, which the server would sort first."""
    return f"{_where(code, t0, t1)}&filter={FIELD},ge,0&include={COLS}&order={FIELD},desc&size={TOP_N}"


def minutes_url(code, t0, t1):
    return f"{_where(code, t0, t1)}&filter={FIELD},ge,{S4_MOD:g}&include={COLS}"


def spans(now):
    """The 24 hours before `now` as (start, end) pairs of 12 hours, oldest first; a span ends one second before the next."""
    t0 = now - timedelta(hours=HIGH_H)
    out = []
    while t0 < now:
        t1 = min(t0 + timedelta(hours=SPAN_H), now)
        out.append((t0, t1 if t1 == now else t1 - timedelta(seconds=1)))
        t0 = t1
    return out


def records(data):
    """A web-service answer -> its records. An error answer ({"error": ...}) or anything else raises."""
    d = json.loads(data.decode("utf-8") if isinstance(data, (bytes, bytearray)) else data)
    if not isinstance(d, dict) or not isinstance(d.get("records"), list):
        raise ValueError(f"no records in the answer ({str(d)[:120]})")
    return d["records"]


def clean(recs, t0=None, t1=None):
    """Records -> [(time, PRN, S4, elevation)] sorted by time: kept satellites, at the mask or above, with an S4 value
    and a readable time inside t0..t1; the highest value when a satellite-minute appears twice."""
    best = {}
    for r in recs:
        if not isinstance(r, dict) or not keep_svid(r.get("svid")):
            continue
        prn, s4, el = str(r.get("PRN") or "").strip(), r.get(FIELD), r.get("elevation")
        if not prn or prn[0].upper() == "S":
            continue
        try:
            s4, el = float(s4), float(el)
            t = datetime.strptime(str(r.get("dt")).strip()[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC)
        except (TypeError, ValueError):
            continue
        if s4 != s4 or s4 < 0 or el < ELEV_MIN or (t0 and t < t0) or (t1 and t > t1):
            continue
        if (t, prn) not in best or s4 > best[(t, prn)][2]:
            best[(t, prn)] = (t, prn, s4, el)
    return sorted(best.values())


def _sat(prn):
    return {"satellite": prn, "constellation": CONSTELLATIONS.get(prn[:1].upper())}


def newest_reading(rows):
    """Kept rows of the last READ_MIN minutes -> the reading over the newest WINDOW_MIN minutes reported, or None."""
    if not rows:
        return None
    end = rows[-1][0]
    start = end - timedelta(minutes=WINDOW_MIN - 1)
    inside = [r for r in rows if r[0] >= start]
    top = max(inside, key=lambda r: (r[2], r[0]))
    out = {"measured_s4": round(top[2], 3), "time": iso(top[0]), "elevation_deg": round(top[3], 1),
           "interval_start": iso(start), "interval_end": iso(end),
           "measured_s4_median": round(statistics.median(r[2] for r in inside), 3),
           "satellites": len({r[1] for r in inside}), "samples": len(inside)}
    out.update(_sat(top[1]))
    return out


def highest(rows, t0, t1):
    """Kept rows -> the highest value from t0 to t1 with its time and satellite, or None when there is none."""
    inside = [r for r in rows if t0 <= r[0] <= t1]
    if not inside:
        return None
    top = max(inside, key=lambda r: (r[2], r[0]))
    out = {"measured_s4": round(top[2], 3), "time": iso(top[0]), "elevation_deg": round(top[3], 1),
           "from": iso(t0), "to": iso(t1), "minutes_at_050": None, "minutes_at_080": None}
    out.update(_sat(top[1]))
    return out


def station_base(st):
    code, name, place, lat, lon, owners, receiver = st
    return {"id": code, "name": name, "place": place, "lat": lat, "lon": lon, "owner": owners_text(owners), "receiver": receiver,
            "position_note": POSITION_NOTES.get(code),
            "label": f"Measured S4 at {name}, one receiver", "stale": True, "newest": None, "highest_24h": None, "error": None}


def read_station(st, now, getter=get, left=lambda: TIMEOUT_S):
    """One station's entry. `left()` is the network time still allowed, in seconds. Never raises: a failed newest
    request leaves the station stale with the reason in `error`; a failed highest request leaves highest_24h null."""
    out = station_base(st)
    code = st[0]

    def ask(url):
        t = left()
        if t <= 0.5:
            raise TimeoutError("the time allowed for this source ran out")
        return records(getter(url, timeout=min(TIMEOUT_S, t)))
    try:
        new = clean(ask(newest_url(code, now)), now - timedelta(minutes=READ_MIN), now)
    except Exception as e:  # noqa: BLE001
        out["error"] = f"newest records not read: {str(e)[:160]}"
        return out
    out["newest"] = newest_reading(new)
    out["stale"] = out["newest"] is None
    try:
        t0, rows = now - timedelta(hours=HIGH_H), list(new)
        for a, b in spans(now):
            rows += clean(ask(top_url(code, a, b)), a, b)
        high = highest(rows, t0, now)
        if high:
            if high["measured_s4"] >= S4_MOD:
                mins = {}
                for a, b in spans(now):
                    for r in clean(ask(minutes_url(code, a, b)), a, b):
                        mins[(r[0], r[1])] = r[2]
                high["minutes_at_050"] = sum(v >= S4_MOD for v in mins.values())
                high["minutes_at_080"] = sum(v >= S4_SEV for v in mins.values())
            else:
                high["minutes_at_050"] = high["minutes_at_080"] = 0
        out["highest_24h"] = high
    except Exception as e:  # noqa: BLE001
        out["error"] = f"24-hour records not read: {str(e)[:160]}"
    return out


def collect(now, getter=get, budget=BUDGET_S):
    """Every station's entry, in STATIONS order, inside the time budget. Never raises."""
    end = time.monotonic() + budget

    def left():
        return end - time.monotonic()
    out = {}
    try:
        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            jobs = {st[0]: pool.submit(read_station, st, now, getter, left) for st in STATIONS}
            for code, job in jobs.items():
                try:
                    out[code] = job.result()
                except Exception as e:  # noqa: BLE001
                    out[code] = None
                    print(f"::warning::swx_eswua: {code}: {str(e)[:200]}")
    except Exception as e:  # noqa: BLE001
        print(f"::warning::swx_eswua: stations not read: {str(e)[:200]}")
    rows = []
    for st in STATIONS:
        s = out.get(st[0])
        if s is None:
            s = station_base(st)
            s["error"] = "not read"
        rows.append(s)
    return rows


def shell(now, stations, error=None):
    """The ground_s4 value around the station entries (which may all be stale, or missing after a failure)."""
    live = [s for s in stations if not s["stale"]]
    return {"label": LABEL, "kind": "measurement", "credit": credit(), "stale": not live, "read": iso(now),
            "stations_reporting": len(live), "stations_read": len(stations),
            "quantity": QUANTITY, "value_note": VALUE_NOTE, "satellites_note": SATELLITES_NOTE,
            "thresholds_note": THRESHOLDS_NOTE, "one_receiver_note": ONE_RECEIVER_NOTE,
            "field": FIELD, "path": "slant", "elevation_min_deg": ELEV_MIN, "averaging_s": 60,
            "newest_window_min": WINDOW_MIN, "highest_window_h": HIGH_H, "stale_after_min": READ_MIN,
            "error": error, "stations": stations, "source": SOURCE_ID}


def source_entry(now, block_value, error=None):
    bad = [s["id"] for s in block_value["stations"] if s.get("error")]
    return {"id": SOURCE_ID, "publisher": "Istituto Nazionale di Geofisica e Vulcanologia (INGV), eSWua GNSS scintillation network",
            "licence": "CC BY 4.0", "credit": block_value["credit"], "url": LANDING, "kind": "measurement",
            "fetched": None if block_value["stale"] else iso(now), "stale": block_value["stale"],
            "error": error or (f"not read: {', '.join(bad)}" if bad else None)}


def block(now, getter=get, budget=BUDGET_S):
    """-> (the scintillation.ground_s4 value, its entry for sources[]). Never raises."""
    try:
        value = shell(now, collect(now, getter, budget))
        if value["stale"]:
            errs = sorted({s["error"] for s in value["stations"] if s.get("error")})
            value["error"] = (f"no station had a record in the last {READ_MIN} minutes" if not errs
                              else "no station could be read: " + "; ".join(errs)[:300])
        return value, source_entry(now, value, value["error"])
    except Exception as e:  # noqa: BLE001
        err = f"not built: {str(e)[:200]}"
        value = shell(now, [], err)
        return value, source_entry(now, value, err)


def attach(cur, now, getter=get):
    """Put scintillation.ground_s4 and its source into the current file's dict. Never raises; after any failure the key
    is still there with stale true, which readers take as "no current reading"."""
    try:
        t = time.monotonic()
        value, src = block(now, getter)
        cur.setdefault("scintillation", {})["ground_s4"] = value
        cur.setdefault("sources", []).append(src)
        live = [s for s in value["stations"] if not s["stale"]]
        print(f"swx_eswua: {len(live)} of {len(value['stations'])} stations with a current reading in "
              f"{time.monotonic() - t:.1f} s" + (f"; {src['error']}" if src["error"] else ""))
        if value["stale"]:
            print(f"::warning::swx_eswua: no current ground S4 reading: {value['error']}")
    except Exception as e:  # noqa: BLE001
        print(f"::warning::swx_eswua: ground S4 part not built: {str(e)[:300]}")
        try:
            value = {"label": LABEL, "kind": "measurement", "credit": credit(), "stale": True, "read": iso(now),
                     "error": "not built", "stations": [], "source": SOURCE_ID}
            cur.setdefault("scintillation", {})["ground_s4"] = value
            cur.setdefault("sources", []).append(source_entry(now, value, "not built"))
        except Exception:  # noqa: BLE001
            pass


def station_table(getter=get):
    """The service's own station table beside the one kept here, for a person checking that nothing moved."""
    rows = {r.get("code"): r for r in records(getter(BASE + "wsstation", timeout=20))}
    out = []
    for code, name, place, lat, lon, owners, receiver in STATIONS:
        r = rows.get(code) or {}
        same = (r and abs(float(r["lat"]) - lat) < 1e-4 and abs(float(r["lon"]) - lon) < 1e-4
                and r.get("data_owner", "").replace(" ", "").split(",") == list(owners) and r.get("instrument") == receiver
                and r.get("status") == "Active")
        out.append({"id": code, "name": name, "matches": bool(same), "service": {k: r.get(k) for k in
                    ("name", "lat", "lon", "data_owner", "instrument", "status", "active_until")} if r else None})
    return out


if __name__ == "__main__":
    if "--stations" in sys.argv[1:]:
        print(json.dumps(station_table(), indent=1))
    else:
        t = time.monotonic()
        v, s = block(datetime.now(UTC).replace(microsecond=0))
        print(json.dumps({"seconds": round(time.monotonic() - t, 1), "ground_s4": v, "source": s}, indent=1))
