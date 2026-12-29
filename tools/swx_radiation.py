#!/usr/bin/env python3
"""swx_radiation.py - the radiation part of the current space weather file (contract nf-swx/1, key `radiation`),
and its series file site/data/swx/radiation.json.

Two things, kept apart in every field name and on every page:

  measured_neutron_monitors   Ground neutron monitors. A neutron monitor counts the secondary particles that cosmic
                              rays make in the atmosphere above it, so its count rate follows the flux of energetic
                              primaries (above about 0.5 GeV) reaching that place. Each station is given as percent of
                              its own usual level (USUAL below), never as raw counts across stations. It is a count
                              rate: not a dose, and not a NOAA S-scale level (the S scale is protons at 10 MeV and
                              above at GOES).
  modelled_dose               NAIRAS (NASA Langley Research Center, run in real time at NASA's CCMC): the model's
                              highest effective dose rate anywhere on its global grid, by altitude, each hour. A model
                              output. Nothing here measures dose.

Two labels are written by fixed rules from the measured count rates (GLE_RULE, FORBUSH_RULE below; checked against
past events in docs/validation/radiation-labels.md):
  possible ground level enhancement   a rise that stations at two or more different sites show at the same time
  Forbush decrease                    a drop of the daily level that lasts, at two or more stations

A station feeds the file only when its registry row quotes terms that allow it (registry/sources.csv: oulu-nm,
nmdb-nest). The dose figures are context beside an ICAO RADIATION advisory, never health or flight advice.

A source that fails or is slow is marked stale and the build goes on: attach() never raises.
Used by tools/swx_now.py. Standard library only.
"""
import json
import os
import re
import statistics
import threading
import time
import urllib.request
from datetime import datetime, timedelta, timezone

UTC = timezone.utc
SITE_URL = "https://noisefloor.theintelligence.company"
UA = "noise-floor/1.0 (+https://noisefloor.theintelligence.company)"      # NASA's iSWA server answers 403 to a "name (text)" client string
OULU = "https://cosmicrays.oulu.fi/webform/onlinequery.cgi"
NEST = "https://www.nmdb.eu/nest/draw_graph.php"
NAIRAS = ("https://iswa.gsfc.nasa.gov/iswa_data_tree/model/radiation_and_plasma_effects/NAIRAS/NAIRAS-Dose-Data/"
          "Max-Dose-HR/")
BUDGET_S = 20                 # network time for the whole part; what has not arrived by then is marked stale
TIMEOUT_S = 8                 # per connection attempt and per read; a host with two addresses can take twice this

OULU_CREDIT = ("Oulu neutron monitor data: cosmicrays.oulu.fi and the Sodankyla Geophysical Observatory, "
               "University of Oulu, Finland")
DOMC_CREDIT = ("Dome C neutron monitor data: cosmicrays.oulu.fi and the Sodankyla Geophysical Observatory, University of "
               "Oulu; obtained due to support of the French-Italian Concordia Station (IPEV program n903 and PNRA "
               "Project LTCPAA PNRA14_00091)")
NMDB_CREDIT = ("We acknowledge the NMDB database www.nmdb.eu, founded under the European Union's FP7 programme "
               "(contract no. 213007) for providing data.")
SOPO_CREDIT = "The neutron monitor data from South Pole are provided by the University of Wisconsin, River Falls."
THUL_CREDIT = ("The neutron monitor data from Thule are provided by the University of Delaware Department of Physics and "
               "Astronomy and the Bartol Research Institute.")
# What the South Pole and Thule station pages on nmdb.eu ask beyond the credit, in this file's words (quoted in full in
# registry row nmdb-nest). Carried in the file because those pages allow sharing only with the conditions passed on.
NMDB_CONDITIONS = ("The South Pole and Thule stations set conditions on their nmdb.eu station pages. Acknowledge the station "
                   "in any publication, and send the station a copy of any paper that uses its data. Commercial or "
                   "industrial use needs the earlier agreement of the station's principal investigator. Anyone the data "
                   "is shared with must be told these conditions.")
NAIRAS_CREDIT = ("Simulation results have been provided by the Community Coordinated Modeling Center (CCMC) at Goddard "
                 "Space Flight Center through their publicly available simulation services (https://ccmc.gsfc.nasa.gov). "
                 "The NAIRAS Model was developed by the NAIRAS team at NASA Langley Research Center.")

# The fixed set of stations. `source` is the registry row whose quoted terms cover the station; `via` the reader.
# A station is listed only once its own conditions of use are quoted in that row. `late_h`: how old the newest value
# may be before the station counts as not current (Dome C's values arrive about a day late). `cutoff_gv` is the
# effective vertical cutoff rigidity from the station's own page; None where that page has not been read. Dome C's
# page gives "<0.01 GV", written here as its upper bound, 0.01.
STATIONS = (
    {"id": "OULU", "name": "Oulu", "place": "Oulu, Finland", "lat": 65.05, "lon": 25.47, "alt_m": 15, "cutoff_gv": 0.8,
     "source": "oulu-nm", "via": "oulu", "credit": OULU_CREDIT, "late_h": 1.5, "site": "oulu"},
    {"id": "DOMC", "name": "Dome C", "place": "Concordia Station, Antarctica", "lat": -75.1, "lon": 123.33, "alt_m": 3233,
     "cutoff_gv": 0.01, "source": "oulu-nm", "via": "oulu", "credit": DOMC_CREDIT, "late_h": 60, "site": "domec"},
)
# Stations read through NMDB's NEST, each added here only after its own station page on nmdb.eu has been read and its
# conditions quoted in registry row nmdb-nest. Same keys as STATIONS, with "via": "nest". Position, altitude and cutoff
# are from each station's page. Both report within about 20 minutes. Jungfraujoch (cutoff 4.5 GV) is left out: in the
# replay it rose in the two strongest events only and showed the most rises on other days
# (docs/validation/radiation-labels.md, "Five stations").
NEST_STATIONS = (
    {"id": "SOPO", "name": "South Pole", "place": "Amundsen-Scott South Pole Station, Antarctica", "lat": -90.0, "lon": 0.0,
     "alt_m": 2820, "cutoff_gv": 0.1, "source": "nmdb-nest", "via": "nest", "credit": SOPO_CREDIT, "late_h": 1.5,
     "site": "southpole"},
    {"id": "THUL", "name": "Thule", "place": "Thule (Pituffik), Greenland", "lat": 76.5, "lon": -68.7, "alt_m": 26,
     "cutoff_gv": 0.3, "source": "nmdb-nest", "via": "nest", "credit": THUL_CREDIT, "late_h": 1.5, "site": "thule"},
)

USUAL_DAYS = 27               # one solar rotation
USUAL = (f"Percent of the station's own usual level: the median of its hourly count rates (corrected for air pressure "
         f"and detector efficiency by the station) over the {USUAL_DAYS} days before the newest 24 hours of its record.")

# ---- the two labels
GLE_RUN = 6                   # consecutive 5-minute means (half an hour) ...
GLE_SIGMA = 1.5               # ... each at least this many times the scatter above the station's level before ...
GLE_STEP_PCT = 1.5            # ... and together averaging at least this far above it
GLE_BASE_H = 3                # the level before: median of the 5-minute means of these hours ...
GLE_GUARD_MIN = 15            # ... ending this long before the first of the run
GLE_JOIN_MIN = 60             # two stations' rises count as the same event when they begin within this
GLE_WINDOW_H = 72             # how far back each run looks
SEA_LEVEL_M = 200             # "near sea level" for the formal definition's sea-level station
PROTON_PFU = 10               # NOAA's S1 threshold for GOES protons at 10 MeV and above: reported, does not decide
PROTON100_PFU = 1             # GOES protons at 100 MeV and above at this level or more decide the label ...
PROTON_BEFORE_H, PROTON_AFTER_H = 1, 6      # ... reached between this long before and after the rise begins
GLE_DEFINITION = ("A GLE event is registered when there are near-time coincident and statistically significant enhancements "
                  "of the count rates of at least two differently located neutron monitors including at least one neutron "
                  "monitor near sea level and a corresponding enhancement in the proton flux measured by a space-borne "
                  "instrument(s)")
GLE_RULE = (
    f"A station shows a rise when {GLE_RUN} consecutive 5-minute means of its 1-minute count rate are each at least "
    f"{GLE_SIGMA:g} times the scatter above its own level before, and average at least {GLE_STEP_PCT:g}% above it. The "
    f"level before is the median of its 5-minute means over the {GLE_BASE_H} hours that end {GLE_GUARD_MIN} minutes "
    f"earlier; the scatter is 1.4826 times the median absolute deviation of those means. A possible ground level enhancement is labelled when stations at two "
    f"or more different sites, at least one of them near sea level (below {SEA_LEVEL_M} m), show a rise beginning within "
    f"{GLE_JOIN_MIN} minutes of each other, and NOAA's GOES satellites measured protons at 100 MeV and above at "
    f"{PROTON100_PFU} pfu or more between {PROTON_BEFORE_H} hour before and {PROTON_AFTER_H} hours after "
    f"the rise began. Until those {PROTON_AFTER_H} hours have passed, a rise at two or more sites without that proton level reads "
    f"'not yet judged'. After a real event the 100 MeV channel can stay above {PROTON100_PFU} pfu for a day or two, and a "
    f"rise at two sites in that time would be labelled as well. Protons at 10 MeV and above, the channel of NOAA's S scale, are reported beside it and do not "
    f"decide the label: in a radiation storm that channel stays above {PROTON_PFU} pfu for days, while station counts "
    f"step up and down for other reasons. A rise at one station alone is listed, never labelled: real-time counts are unchecked and can "
    f"carry instrument spikes and steps. The rule follows the formal definition quoted by the international GLE "
    f"database (gle.oulu.fi; Poluianov et al., 2017): '{GLE_DEFINITION}'. The label is this file's own, from the "
    f"few stations it reads; it is not a confirmed event, and that database lists the confirmed ones.")
FD_DROP_PCT = 3.0             # the 24-hour mean at least this far below the usual level ...
FD_HOURS = 24
FD_MIN_DAYS = 2               # ... and the drop has lasted this long
FD_RECENT_H = 72              # a station's newest value must be this recent for it to count
FORBUSH_RULE = (
    f"A station is in a decrease while the mean of its newest {FD_HOURS} hourly count rates is {FD_DROP_PCT:g}% or more "
    f"below its usual level (the {USUAL_DAYS}-day median above). The decrease is dated from the first hour of the unbroken "
    f"run of such 24-hour means. A Forbush decrease is labelled when two or more stations at different sites have each "
    f"been in a decrease for {FD_MIN_DAYS} days or more. While two are in a decrease and that time has not passed, it reads "
    f"'a decrease under way'. `days` is the time for which two stations have both been in a decrease, and `since` the "
    f"start of the earliest one. A Forbush decrease is a "
    f"drop in the cosmic rays reaching the ground, usually after a coronal mass ejection has passed Earth: it says "
    f"something passed, not that radiation rose.")

# ICAO's levels for a RADIATION advisory, as given in US National Weather Service Instruction 10-1102 (28 Nov 2023),
# section 5.3, which says the advisories follow ICAO Annex 3 and Doc 10100. ICAO's own manual was not read.
ICAO_MOD, ICAO_SEV = 30, 80
ICAO_NOTE = (
    f"For scale only: ICAO space weather centres issue a RADIATION advisory at a moderate level from an effective dose "
    f"rate of {ICAO_MOD} microsieverts per hour (issued for flight levels 250 to 460) and at a severe level from "
    f"{ICAO_SEV}, as given in US National Weather Service Instruction 10-1102, section 5.3. An advisory is the centre's "
    "own statement and is listed under `advisories`; a model value near or past these numbers is not an advisory. Of the "
    f"model's altitudes only 11 km lies within those flight levels (`in_fl250_460`).")
NOTICE = ("Context beside an ICAO RADIATION advisory. Not health advice and not flight advice: the count rates are "
          "unchecked real-time measurements of cosmic ray secondaries at the ground, and the dose figures are research "
          "model output, not a dose anyone received.")
NM_LABEL = ("Measured: ground neutron monitor count rates, each as percent of the station's own usual level. A count "
            "rate, not a dose")
DOSE_LABEL = ("Modelled: NAIRAS maximum effective dose rate by altitude (NASA Langley Research Center, run at NASA's "
              "CCMC). A model output, not a measurement")
DOSE_WHAT = ("The highest effective dose rate anywhere on the model's global grid at each altitude, for the model hour "
             "`valid`. In quiet times this is the steady galactic cosmic ray field, highest near the poles. The file "
             "carries no unit; NAIRAS's own maps label effective dose rate in microsieverts per hour.")
ALT_NOTE = "11 km is about 36,000 ft, a usual cruise altitude; 15 km is about 49,000 ft; 20 and 40 km are above airliners."


def iso(t):
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if t else None


def ts(s):
    s = str(s).strip().replace(" ", "T")
    return datetime.fromisoformat(s[:-1] + "+00:00" if s.endswith("Z") else s if "+" in s[10:] else s + "+00:00")


def get(url, timeout=TIMEOUT_S):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=timeout) as r:
        return r.read()


# ---- readers
def oulu_url(station, start, end, minutes):
    """The station's own query form (cosmicrays.oulu.fi): whole UTC days from `start` to `end`, `minutes` per value."""
    return (f"{OULU}?station={station}&startday={start.day:02d}&startmonth={start.month:02d}&startyear={start.year}"
            f"&starttime=00%3A00&endday={end.day:02d}&endmonth={end.month:02d}&endyear={end.year}&endtime=23%3A30"
            f"&resolution={minutes}&outputmode=json")


def parse_oulu(data):
    """-> [(start of the interval, corrected counts per minute)], oldest first. The keys carry a trailing colon."""
    d = json.loads(data.decode("utf-8", "replace") if isinstance(data, (bytes, bytearray)) else data)
    out = []
    for r in d.get("data") or []:
        v, t = r.get("corr:"), r.get("time:")
        if t and isinstance(v, (int, float)) and v > 0:
            out.append((ts(t), float(v)))
    out.sort()
    return out


def nest_url(stations, minutes, days):
    """NMDB's NEST: pressure- and efficiency-corrected counts per second from table `revori` (revised where a station
    revised, else original), which NEST averages to `minutes`. NEST's table of validated hourly values (`1h`) is not
    read: on 29 Dec 2026 it ended in July 2026 for South Pole and Thule."""
    return (NEST + "?formchk=1&" + "&".join(f"stations[]={s}" for s in stations) + "&tabchoice=revori"
            f"&dtype=corr_for_efficiency&tresolution={minutes}&force=1&yunits=0&date_choice=last&last_days={days}"
            "&last_label=days_label&output=ascii")


def parse_nest(data):
    """NEST's ASCII page -> {station: [(start of the interval, counts per second)]}. Rows are 'time;v1;v2' under a
    header row naming the stations; a missing value reads 'null'."""
    txt = data.decode("utf-8", "replace") if isinstance(data, (bytes, bytearray)) else data
    names, out = None, {}
    for line in txt.splitlines():
        line = line.strip()
        m = re.match(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d);(.*)$", line)
        if not m:
            if re.match(r"^[A-Z0-9 ]{3,}(\s+[A-Z0-9]{3,})*$", line) and not line.startswith("#"):
                names = line.split()
            continue
        vals = [v.strip() for v in m.group(2).split(";")]
        if names is None or len(vals) != len(names):
            continue
        t = ts(m.group(1))
        for n, v in zip(names, vals):
            try:
                f = float(v)
            except ValueError:
                continue
            if f > 0:
                out.setdefault(n, []).append((t, f))
    return out


def parse_nairas(data, name=None):
    """NAIRAS's MaxValues file: two JSON objects written one after the other. -> {"valid", "rows", "missing"}."""
    txt = data.decode("utf-8", "replace") if isinstance(data, (bytes, bytearray)) else data
    dec, i, objs = json.JSONDecoder(), 0, []
    while i < len(txt):
        while i < len(txt) and txt[i].isspace():
            i += 1
        if i >= len(txt):
            break
        obj, i = dec.raw_decode(txt, i)
        objs.append(obj)
    merged = {}
    for o in objs:
        if isinstance(o, dict):
            merged.update(o)
    alts, dose = merged.get("altitude"), merged.get("EffectiveDose")
    if not (isinstance(alts, list) and isinstance(dose, list) and alts and len(alts) == len(dose)):
        raise ValueError("no altitude and EffectiveDose lists of equal length")
    rows = []
    for a, v in zip(alts, dose):
        if not isinstance(a, (int, float)) or not isinstance(v, (int, float)) or v < 0 or v > 1e5:
            raise ValueError(f"unexpected value at altitude {a!r}: {v!r}")
        ft = a * 3280.84
        rows.append({"alt_km": a, "alt_ft": int(round(ft, -2)), "usv_h": round(float(v), 2),
                     "in_fl250_460": 25000 <= ft <= 46000})
    nm = merged.get("Neutron_Monitor") if isinstance(merged.get("Neutron_Monitor"), dict) else {}
    missing = sorted(k for k, v in nm.items() if isinstance(v, (int, float)) and v <= -999)
    m = re.search(r"(\d{8})_(\d{6})", name or "")
    valid = datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S").replace(tzinfo=UTC) if m else None
    return {"valid": valid, "rows": rows, "missing": missing, "inputs_listed": sorted(k for k in nm if k.isupper() and k != "AVERAGE_VALID_FROM_REALTIME")}


# ---- statistics on one station
def blocks5(rows):
    """1-minute rows -> [(block start, mean)] for 5-minute blocks holding at least 4 values."""
    acc = {}
    for t, v in rows:
        k = t.replace(minute=t.minute - t.minute % 5, second=0, microsecond=0)
        acc.setdefault(k, []).append(v)
    return sorted((k, sum(v) / len(v)) for k, v in acc.items() if len(v) >= 4)


def rises(blocks):
    """The station's rises under GLE_RULE -> [{"start", "end", "peak_pct", "peak_time", "level_before"}]. `end` is the
    end of the last 5-minute mean still above the threshold of the run's own level before; None while it is the newest."""
    out, i, n = [], 0, len(blocks)
    step, need = timedelta(minutes=5), int(GLE_BASE_H * 12 * 2 / 3)
    while i < n:
        t0 = blocks[i][0]
        lo, hi = t0 - timedelta(minutes=GLE_GUARD_MIN) - timedelta(hours=GLE_BASE_H), t0 - timedelta(minutes=GLE_GUARD_MIN)
        base = [v for t, v in blocks[max(0, i - GLE_BASE_H * 12 - 6):i] if lo <= t < hi]
        if len(base) < need:
            i += 1
            continue
        b = statistics.median(base)
        s = 1.4826 * statistics.median(abs(v - b) for v in base)
        thr = b + GLE_SIGMA * s
        j = i
        while j < n and blocks[j][1] >= thr and (j == i or blocks[j][0] - blocks[j - 1][0] == step):
            j += 1
        if j - i >= GLE_RUN and sum(v for _, v in blocks[i:i + GLE_RUN]) / GLE_RUN >= b * (1 + GLE_STEP_PCT / 100):
            # the rise goes on, against the same level before, until two consecutive means fall back under the threshold
            k, low = j, 0
            while k < n and low < 2 and blocks[k][0] - blocks[k - 1][0] <= 3 * step:
                low = low + 1 if blocks[k][1] < thr else 0
                k += 1
            last = k - low - 1
            pk = max(range(i, last + 1), key=lambda q: blocks[q][1])
            out.append({"start": blocks[i][0], "end": None if last == n - 1 else blocks[last][0] + step,
                        "peak_pct": round(100 * (blocks[pk][1] / b - 1), 1), "peak_time": blocks[pk][0],
                        "level_before": b})
            i = last + 1
        else:
            i += 1
    return out


def proton_check(start, now, series, key="protons_100mev_max", level=PROTON100_PFU):
    """GOES protons around a rise that began at `start`, from the current file's hourly maxima (rows {"start",
    "protons_100mev_max", "protons_10mev_max"}) -> (highest pfu or None, True / False / None while it cannot be said).
    The default reads protons at 100 MeV and above, which decide the label."""
    lo, hi = start - timedelta(hours=PROTON_BEFORE_H + 1), start + timedelta(hours=PROTON_AFTER_H)
    vals = []
    for r in series or []:
        try:
            if r.get(key) is not None and lo < ts(r["start"]) <= hi:
                vals.append(float(r[key]))
        except Exception:  # noqa: BLE001
            pass
    if not vals:
        return None, None
    mx = max(vals)
    return mx, True if mx >= level else (False if now >= hi else None)


def usual_level(hourly, newest):
    """The median hourly count rate over USUAL_DAYS before the newest 24 hours -> (level, from, to, hours) or None."""
    to = newest - timedelta(hours=FD_HOURS - 1)
    frm = to - timedelta(days=USUAL_DAYS)
    vals = [v for t, v in hourly if frm <= t < to]
    if len(vals) < USUAL_DAYS * 24 // 2:
        return None
    return statistics.median(vals), frm, to, len(vals)


def decrease(hourly, level):
    """The station's decrease under FORBUSH_RULE, from its hourly rows -> None when the newest 24-hour mean is not
    FD_DROP_PCT below `level`; else {"since", "days", "pct_24h", "lowest_pct", "lowest_time"}."""
    if not hourly or not level:
        return None
    byt = dict(hourly)
    newest = hourly[-1][0]

    def mean24(end):
        v = [byt[end - timedelta(hours=h)] for h in range(FD_HOURS) if end - timedelta(hours=h) in byt]
        return sum(v) / len(v) if len(v) >= FD_HOURS * 3 // 4 else None
    lim = level * (1 - FD_DROP_PCT / 100)
    m = mean24(newest)
    if m is None or m > lim:
        return None
    end = newest
    while True:                                   # walk back while the 24-hour mean stays at or under the limit
        prev = mean24(end - timedelta(hours=1))
        if prev is None or prev > lim or newest - end > timedelta(days=USUAL_DAYS):
            break
        end -= timedelta(hours=1)
    since = end - timedelta(hours=FD_HOURS - 1)   # the first hour of the first such 24-hour window
    run = [(t, v) for t, v in hourly if t >= since]
    lt, lv = min(run, key=lambda r: r[1])
    return {"since": since, "days": round((newest + timedelta(hours=1) - since).total_seconds() / 86400, 1),
            "pct_24h": round(100 * m / level, 1), "lowest_pct": round(100 * lv / level, 1), "lowest_time": lt}


def forbush(dec_rows, n_recent, names):
    """The Forbush label under FORBUSH_RULE. dec_rows: decrease() of each station now in a decrease, with its "id" and
    "site"; n_recent: how many stations have an hourly record recent enough to count; names: {id: station name}."""
    def below(d):
        return f"{names.get(d['id'], d['id'])} is {100 - d['pct_24h']:.1f}% below its usual level over its newest 24 hours"
    by_site = {}
    for d in dec_rows:
        if d["site"] not in by_site or d["days"] > by_site[d["site"]]["days"]:
            by_site[d["site"]] = d
    ranked = sorted(by_site.values(), key=lambda d: -d["days"])
    if not n_recent:
        fd = {"flag": None, "state": None, "text": "No station's hourly record is recent enough to say."}
    elif len(ranked) >= 2:
        days = ranked[1]["days"]                  # how long two stations have both been in a decrease
        long = days >= FD_MIN_DAYS
        fd = {"flag": long, "state": "Forbush decrease" if long else "a decrease under way",
              "since": iso(min(d["since"] for d in dec_rows)), "days": days,
              "text": (("Forbush decrease: " if long else f"A decrease under way (not yet {FD_MIN_DAYS} days at two stations): ")
                       + "; ".join(f"{names.get(d['id'], d['id'])} at {d['pct_24h']:g}% of its usual level over its newest 24 hours, lowest hour {d['lowest_pct']:g}%" for d in dec_rows)
                       + ". A drop in cosmic rays reaching the ground, not a rise in radiation.")}
    elif dec_rows and n_recent < 2:
        fd = {"flag": None, "state": None, "text": below(dec_rows[0]) + "; no second station's record is recent enough to label it."}
    elif dec_rows:
        rest = "the other station is" if n_recent == 2 else f"the other {n_recent - 1} stations are"
        fd = {"flag": False, "state": None, "text": below(dec_rows[0]) + f"; {rest} not, so nothing is labelled."}
    else:
        fd = {"flag": False, "state": None, "text": f"No station's 24-hour mean is {FD_DROP_PCT:g}% or more below its usual level."}
    fd["stations"] = [{"id": d["id"], "since": iso(d["since"]), "days": d["days"], "pct_24h": d["pct_24h"],
                       "lowest_pct": d["lowest_pct"], "lowest_time": iso(d["lowest_time"])} for d in dec_rows]
    fd["rule"] = FORBUSH_RULE
    return fd


# ---- collecting
def collect(now, getter=get, raw_dir=None, save_dir=None, budget=BUDGET_S):
    """Fetch every file this part reads -> ({name: bytes}, {name: error text}). One thread per host, each stopping when
    the budget is spent; whatever has not arrived is simply absent. With raw_dir, reads saved files instead."""
    day = now.date()
    jobs = {"oulu": [], "nest": [], "nairas": []}
    for st in STATIONS:
        if st["via"] == "oulu":
            jobs["oulu"].append((f"rad_{st['id']}_1m.json", oulu_url(st["id"], day - timedelta(days=4 if st["late_h"] > 24 else 3), day, 1)))
            jobs["oulu"].append((f"rad_{st['id']}_1h.json", oulu_url(st["id"], day - timedelta(days=USUAL_DAYS + 5), day, 60)))
    if NEST_STATIONS:
        ids = [s["id"] for s in NEST_STATIONS]
        jobs["nest"] = [("rad_nest_1m.txt", nest_url(ids, 1, 3)), ("rad_nest_1h.txt", nest_url(ids, 60, USUAL_DAYS + 5))]
    raw, err = {}, {}
    if raw_dir:
        for name in [n for js in jobs.values() for n, _ in js] + ["rad_nairas.json", "rad_nairas.name"]:
            p = os.path.join(raw_dir, name)
            if os.path.exists(p):
                raw[name] = open(p, "rb").read()
        return raw, err
    t_end = time.monotonic() + budget
    lock = threading.Lock()

    def put(d, name, value):
        with lock:
            d[name] = value

    def left():
        return t_end - time.monotonic()

    def host(items):
        for name, url in items:
            if left() < 2:
                put(err, name, "not asked: the time for this part was spent")
                continue
            try:
                put(raw, name, getter(url, timeout=max(2, min(TIMEOUT_S, left()))))
            except Exception as e:  # noqa: BLE001
                put(err, name, str(e)[:200])

    def nairas():
        try:
            for month in (now, now.replace(day=1) - timedelta(days=1)):       # this month's folder, else last month's
                if left() < 2:
                    raise RuntimeError("not asked: the time for this part was spent")
                folder = f"{NAIRAS}{month.year}/{month.month:02d}/"
                names = sorted(set(re.findall(r"\d{8}_\d{6}_MaxValues\.json", getter(folder, timeout=max(2, min(TIMEOUT_S, left()))).decode("utf-8", "replace"))))
                if names:
                    data = getter(folder + names[-1], timeout=max(2, min(TIMEOUT_S, left())))
                    with lock:
                        raw["rad_nairas.name"] = (folder + names[-1]).encode()
                        raw["rad_nairas.json"] = data
                    return
            raise RuntimeError("no MaxValues file listed")
        except Exception as e:  # noqa: BLE001
            put(err, "rad_nairas.json", str(e)[:200])
    threads = [threading.Thread(target=host, args=(jobs["oulu"],), daemon=True),
               threading.Thread(target=host, args=(jobs["nest"],), daemon=True),
               threading.Thread(target=nairas, daemon=True)]
    for th in threads:
        th.start()
    for th in threads:
        th.join(max(0.1, left()))                # a request still open when the time is up is left behind: not read
    with lock:
        raw, err = dict(raw), dict(err)
    for name in [n for js in jobs.values() for n, _ in js] + ["rad_nairas.json"]:
        if name not in raw and name not in err:
            err[name] = "no answer within the time for this part"
    if save_dir:
        os.makedirs(save_dir, exist_ok=True)
        for name, data in raw.items():
            open(os.path.join(save_dir, name), "wb").write(data)
    return raw, err


def _series(raw, err):
    """-> {station id: {"min": 1-minute rows, "hour": hourly rows, "error"}}, both in the reader's own unit."""
    out = {}
    nest = {}
    for key, name in (("min", "rad_nest_1m.txt"), ("hour", "rad_nest_1h.txt")):
        if name in raw:
            try:
                nest[key] = parse_nest(raw[name])
            except Exception as e:  # noqa: BLE001
                err[name] = str(e)[:200]
    for st in STATIONS + NEST_STATIONS:
        sid, rec = st["id"], {"min": [], "hour": [], "error": None}
        if st["via"] == "oulu":
            for key, name in (("min", f"rad_{sid}_1m.json"), ("hour", f"rad_{sid}_1h.json")):
                try:
                    if name in raw:
                        rec[key] = parse_oulu(raw[name])
                    else:
                        rec["error"] = err.get(name) or "not read"
                except Exception as e:  # noqa: BLE001
                    rec["error"] = str(e)[:200]
        else:
            for key, name in (("min", "rad_nest_1m.txt"), ("hour", "rad_nest_1h.txt")):
                rec[key] = (nest.get(key) or {}).get(sid, [])
                if name not in raw or name in err:
                    rec["error"] = err.get(name) or "not read"
        out[sid] = rec
    return out


def _r1(v):
    return None if v is None else round(v, 1)


def _grid(rows, step_s, level, note):
    """Rows on a fixed time step -> {"note", "start", "step_s", "pct": [...]}, null where a value is missing. Each value
    is for the interval that starts at start + i * step_s."""
    if not rows:
        return {"note": note, "start": None, "step_s": step_s, "pct": []}
    t0, by = rows[0][0], {t: v for t, v in rows}
    n = int((rows[-1][0] - t0).total_seconds() // step_s) + 1
    return {"note": note, "start": iso(t0), "step_s": step_s,
            "pct": [_r1(100 * by[t] / level) if t in by else None for t in (t0 + timedelta(seconds=i * step_s) for i in range(n))]}


def build(raw, err, now, advisories=None, advisories_read=True, protons=None):
    """-> (the `radiation` block for current.json, the series file's content, the rows for `sources`).
    `protons`: the current file's hourly GOES maxima (particles.series), for the proton part of GLE_RULE."""
    ser = _series(raw, err)
    stations, detail, rise_rows, dec_rows = [], [], [], []
    cover = {}                                    # station -> (first, last) 1-minute time, for what could be judged
    for st in STATIONS + NEST_STATIONS:
        sid, rec = st["id"], ser[st["id"]]
        mins = [r for r in rec["min"] if now - timedelta(hours=GLE_WINDOW_H + GLE_BASE_H + 1) <= r[0] <= now]
        hours = [r for r in rec["hour"] if r[0] <= now]
        if hours and hours[-1][0] + timedelta(hours=1) > now:
            hours = hours[:-1]                    # the hour still being counted
        newest = max([r[0] for r in mins[-1:]] + [r[0] for r in hours[-1:]], default=None)
        row = {k: st[k] for k in ("id", "name", "place", "lat", "lon", "alt_m", "cutoff_gv", "source", "credit")}
        usual = usual_level(hours, hours[-1][0]) if hours else None
        scale = 60.0 if st["via"] == "nest" else 1.0          # NEST gives counts per second
        if not usual:
            row.update({"time": iso(newest), "stale": True, "error": rec["error"] or "too little of the last "
                        f"{USUAL_DAYS} days to set a usual level"})
            stations.append(row)
            continue
        level = usual[0]
        row["usual"] = {"counts_per_min": round(level * scale, 1), "from": iso(usual[1]), "to": iso(usual[2]), "hours": usual[3]}
        last60 = [v for t, v in mins if t > mins[-1][0] - timedelta(minutes=60)] if mins else []
        h24 = [v for t, v in hours if t > hours[-1][0] - timedelta(hours=24)]
        row.update({
            "time": iso(mins[-1][0] + timedelta(minutes=1)) if mins else iso(hours[-1][0] + timedelta(hours=1)),
            "pct_1min": _r1(100 * mins[-1][1] / level) if mins else None,
            "pct_1h": _r1(100 * sum(last60) / len(last60) / level) if len(last60) >= 45 else None,
            "pct_1h_to": iso(mins[-1][0] + timedelta(minutes=1)) if len(last60) >= 45 else None,
            "pct_24h": _r1(100 * sum(h24) / len(h24) / level) if len(h24) >= 18 else None,
            "pct_24h_to": iso(hours[-1][0] + timedelta(hours=1)),
            "min_pct_24h": _r1(100 * min(h24) / level) if h24 else None,
            "max_pct_24h": _r1(100 * max(h24) / level) if h24 else None})
        end = ts(row["time"])
        row["behind_min"] = int((now - end).total_seconds() // 60)
        row["stale"] = now - end > timedelta(hours=st["late_h"])
        row["error"] = rec["error"]
        if mins:
            cover[sid] = (mins[0][0], mins[-1][0])
        b5 = blocks5(mins)
        for r in rises(b5):
            if r["start"] >= now - timedelta(hours=GLE_WINDOW_H):
                rise_rows.append(dict(r, id=sid, site=st["site"]))
        d = decrease(hours, level)
        recent = now - (hours[-1][0] + timedelta(hours=1)) <= timedelta(hours=FD_RECENT_H)
        row["decrease"] = ({"since": iso(d["since"]), "days": d["days"], "pct_24h": d["pct_24h"], "lowest_pct": d["lowest_pct"],
                            "lowest_time": iso(d["lowest_time"])} if d else None) if recent else None
        if d and recent:
            dec_rows.append(dict(d, id=sid, site=st["site"]))
        stations.append(row)
        last6 = [(t, v) for t, v in mins if t > mins[-1][0] - timedelta(hours=6)] if mins else []
        detail.append({
            "id": sid, "name": st["name"], "credit": st["credit"], "usual_counts_per_min": row["usual"]["counts_per_min"],
            "minutes": _grid(last6, 60, level, "1-minute count rate as percent of the usual level, newest 6 hours of the record"),
            "five_minutes": _grid([r for r in b5 if r[0] >= now - timedelta(hours=GLE_WINDOW_H)], 300, level,
                                  f"means of 5 minutes (at least 4 values) as percent of the usual level, last {GLE_WINDOW_H} hours"),
            "hourly": _grid(hours, 3600, level, f"hourly count rate as percent of the usual level, about {USUAL_DAYS + 5} days")})

    # possible ground level enhancement: rises at two different sites that begin within GLE_JOIN_MIN of each other
    names = {x["id"]: x["name"] for x in STATIONS + NEST_STATIONS}
    alts = {x["id"]: x["alt_m"] for x in STATIONS + NEST_STATIONS}
    rise_rows.sort(key=lambda r: r["start"])
    events, used = [], set()
    for i, a in enumerate(rise_rows):
        if i in used:
            continue
        grp = [a] + [b for j, b in enumerate(rise_rows) if j > i and j not in used and b["site"] != a["site"]
                     and abs((b["start"] - a["start"]).total_seconds()) <= GLE_JOIN_MIN * 60]
        if len({g["site"] for g in grp}) >= 2:
            used.update(j for j, b in enumerate(rise_rows) if any(b is g for g in grp))
            start = min(g["start"] for g in grp)
            pfu100, enhanced = proton_check(start, now, protons)
            pfu, at_s1 = proton_check(start, now, protons, "protons_10mev_max", PROTON_PFU)
            sea = any(alts[g["id"]] < SEA_LEVEL_M for g in grp)
            events.append({"start": iso(start),
                           "end": None if any(g["end"] is None for g in grp) else iso(max(g["end"] for g in grp)),
                           "stations": [{"id": g["id"], "start": iso(g["start"]), "end": iso(g["end"]),
                                         "peak_pct": g["peak_pct"], "peak_time": iso(g["peak_time"])} for g in grp],
                           "near_sea_level_station": sea, "goes_protons_100mev_max_pfu": pfu100,
                           "goes_protons_100mev_at_1pfu": enhanced, "goes_protons_10mev_max_pfu": pfu, "goes_protons_at_s1": at_s1,
                           "labelled": (sea and enhanced) if (enhanced is not None or not sea) else None})
    singles = []
    for j, r in enumerate(rise_rows):
        if j in used:
            continue
        others = [x for x in cover if x != r["id"]]
        seen = [x for x in others if cover[x][0] <= r["start"] and cover[x][1] >= r["start"] + timedelta(minutes=GLE_JOIN_MIN)]
        singles.append({"id": r["id"], "start": iso(r["start"]), "end": iso(r["end"]), "peak_pct": r["peak_pct"],
                        "peak_time": iso(r["peak_time"]), "no_rise_at": seen,
                        "not_yet_in": [x for x in others if x not in seen]})
    ends = sorted((c[1] for c in cover.values()), reverse=True)
    judged_to = iso(ends[1] + timedelta(minutes=1)) if len(ends) >= 2 else None

    def said(e):
        parts = [f"{names[x['id']]} rose by up to {x['peak_pct']:g}%" for x in e["stations"]]
        return (", ".join(parts[:-1]) + " and " + parts[-1]) + f", beginning {e['start'][:16].replace('T', ' ')} UTC"
    yes, open_ = [e for e in events if e["labelled"]], [e for e in events if e["labelled"] is None]
    if not cover:
        gle_flag, gle_text = None, "No station's 1-minute record could be read, so nothing can be said."
    elif yes:
        gle_flag = True
        gle_text = (f"Possible ground level enhancement: {said(yes[-1])}, with GOES protons at 100 MeV and above up to "
                    f"{yes[-1]['goes_protons_100mev_max_pfu']:g} pfu. This file's own label from the few stations it reads, not a confirmed event.")
    elif open_:
        gle_flag = None
        gle_text = (f"Not yet judged: {said(open_[-1])}. GOES protons at 100 MeV and above "
                    + ("could not be read." if open_[-1]["goes_protons_100mev_max_pfu"] is None else
                       f"have reached {open_[-1]['goes_protons_100mev_max_pfu']:g} pfu, under the {PROTON100_PFU} pfu the rule asks for, and the {PROTON_AFTER_H} hours it allows have not passed."))
    else:
        gle_flag = False
        if events:
            gle_text = (f"No possible ground level enhancement. {said(events[-1])}, but "
                        + ("no station near sea level showed it." if not events[-1]["near_sea_level_station"] else
                           f"GOES protons at 100 MeV and above stayed under {PROTON100_PFU} pfu, so it is not labelled."))
        else:
            gle_text = (f"No rise at two or more stations in the last {GLE_WINDOW_H} hours"
                        + (f", judged to {judged_to[:16].replace('T', ' ')} UTC (the newest minute two stations both have)." if judged_to
                           else "; only one station's 1-minute record is in, and one station alone is never labelled."))
        if singles:
            gle_text += f" {len(singles)} rise{'s' if len(singles) != 1 else ''} at one station alone, listed and not labelled."
    gle = {"flag": gle_flag, "text": gle_text, "events": events, "single_station_rises": singles,
           "judged_to": judged_to, "window_h": GLE_WINDOW_H, "rule": GLE_RULE}

    # Forbush decrease
    current_fd = [s for s in stations if s.get("usual") and "decrease" in s and ts(s["pct_24h_to"]) >= now - timedelta(hours=FD_RECENT_H)]
    fd = forbush(dec_rows, len(current_fd), names)

    nm_stale = not any(s.get("usual") and not s["stale"] for s in stations)
    measured = {"kind": "measurement", "label": NM_LABEL, "unit": "percent of the station's own usual level", "usual": USUAL,
                "note": "Real-time values are unchecked by the stations and can carry instrument spikes and steps. A count "
                        "rate is not a dose, and is not a NOAA S-scale level.",
                "stations": stations, "possible_gle": gle, "forbush_decrease": fd, "stale": nm_stale,
                "series": f"{SITE_URL}/data/swx/radiation.json"}

    # the model
    dose = {"kind": "model", "label": DOSE_LABEL, "what": DOSE_WHAT, "unit": "microsieverts per hour", "valid": None,
            "max_effective_dose_rate": [], "stale": True, "error": err.get("rad_nairas.json")}
    if "rad_nairas.json" in raw:
        try:
            url = raw.get("rad_nairas.name", b"").decode()
            n = parse_nairas(raw["rad_nairas.json"], url)
            if not n["valid"]:
                raise ValueError("no model hour in the file name")
            dose.update({"valid": iso(n["valid"]), "max_effective_dose_rate": n["rows"], "altitude_note": ALT_NOTE,
                         "inputs_missing": n["missing"],
                         "inputs_note": "Neutron monitor inputs the model run listed as missing; the run goes on without them.",
                         "file": url, "stale": now - n["valid"] > timedelta(hours=5), "error": None})
        except Exception as e:  # noqa: BLE001
            dose["error"] = str(e)[:200]
    dose["icao_levels"] = {"moderate_usv_h": ICAO_MOD, "severe_usv_h": ICAO_SEV, "note": ICAO_NOTE}
    dose["note"] = ("Research model output; NASA's iSWA says its real-time products 'should be considered only as prototyping "
                    "quality and in research context'. Not a dose of record, and not health or flight advice.")

    block = {"notice": NOTICE, "measured_neutron_monitors": measured, "modelled_dose": dose}
    if advisories is not None:
        rad = [a for a in advisories if "RADIATION" in str(a.get("effect", ""))]
        block["icao_radiation_advisories"] = {
            "listing_read": bool(advisories_read),
            "in_force": [a.get("id") for a in rad if a.get("in_force")] if advisories_read else None,
            "note": "Ids of entries in `advisories`. The advisory is the centre's statement; nothing in `radiation` is one."}

    def fetched(names):
        return iso(now) if any(n in raw for n in names) else None
    oulu_names = [f"rad_{s['id']}_{k}.json" for s in STATIONS if s["via"] == "oulu" for k in ("1m", "1h")]
    sources = [{"id": "oulu-nm", "publisher": "Sodankyla Geophysical Observatory, University of Oulu (Oulu Cosmic Ray Station)",
                "licence": "Research, educational and public non-commercial services, with acknowledgement (cosmicrays.oulu.fi/readme.html)",
                "credit": OULU_CREDIT + ". " + DOMC_CREDIT, "url": "https://cosmicrays.oulu.fi/",
                "fetched": fetched(oulu_names), "stale": nm_stale,
                "error": "; ".join(f"{n}: {err[n]}" for n in oulu_names if n in err) or None}]
    if NEST_STATIONS:
        nn = ["rad_nest_1m.txt", "rad_nest_1h.txt"]
        sources.append({"id": "nmdb-nest", "publisher": "NMDB, the Neutron Monitor Database (data owned by each station)",
                        "licence": "Free for non-commercial use within the restrictions imposed by the providers, with acknowledgement",
                        "conditions": NMDB_CONDITIONS,
                        "credit": NMDB_CREDIT + " " + "; ".join(s["credit"] for s in NEST_STATIONS), "url": "https://www.nmdb.eu/",
                        "fetched": fetched(nn), "stale": not any(n in raw for n in nn),
                        "error": "; ".join(f"{n}: {err[n]}" for n in nn if n in err) or None})
    sources.append({"id": "nairas-iswa", "publisher": "NASA Langley Research Center (NAIRAS model), run and served by NASA's CCMC (iSWA)",
                    "licence": "NASA model output, free to use with the credit CCMC asks for; research quality",
                    "credit": NAIRAS_CREDIT, "url": "https://ccmc.gsfc.nasa.gov/tools/ISWA/",
                    "fetched": fetched(["rad_nairas.json"]), "stale": dose["stale"], "error": dose["error"]})
    series = {"contract": "nf-swx/1", "generated": iso(now), "what": "The series behind `radiation.measured_neutron_monitors` in current.json",
              "label": NM_LABEL, "usual": USUAL, "notice": NOTICE, "stations": detail,
              "sources": [s for s in sources if s["id"] != "nairas-iswa"]}
    return block, series, sources


def attach(cur, site_dir, now, raw_dir=None, save_dir=None, getter=get):
    """Add `radiation` and its sources to the current file's dict and write data/swx/radiation.json. Never raises:
    on any failure the file simply has no `radiation` key, which readers take as 'not collected'."""
    try:
        raw, err = collect(now, getter, raw_dir, save_dir)
        adv_read = "advisories_state" not in cur
        block, series, sources = build(raw, err, now, cur.get("advisories"), adv_read, (cur.get("particles") or {}).get("series"))
        cur["radiation"] = block
        cur.setdefault("sources", []).extend(sources)
        out = os.path.join(site_dir, "data", "swx")
        os.makedirs(out, exist_ok=True)
        json.dump(series, open(os.path.join(out, "radiation.json"), "w", encoding="utf-8", newline="\n"), separators=(",", ":"))
        bad = [s["id"] for s in sources if s["stale"]]
        print("swx_radiation: " + ", ".join(f"{s['id']} {s.get('pct_1h') or s.get('pct_24h')}%" for s in block["measured_neutron_monitors"]["stations"])
              + (f"; stale: {', '.join(bad)}" if bad else ""))
    except Exception as e:  # noqa: BLE001
        print(f"::warning::swx_radiation: radiation part not built: {str(e)[:300]}")
