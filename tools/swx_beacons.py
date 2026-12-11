#!/usr/bin/env python3
"""swx_beacons.py: HF as observed on a fixed transmitter set: the NCDXF/IARU beacons as automatic receivers heard them.

  python3 tools/swx_beacons.py reduce FILE.zip [OUT_DIR]     one Reverse Beacon Network day file -> <day>.hf-beacons.json
  python3 tools/swx_beacons.py block DIR [YYYY-MM-DD]        the block for a day from the day files in DIR (default: newest)
  python3 tools/swx_beacons.py hours DIR YYYY-MM-DD          the same with every hour's row, for the hindcast

Called by tools/swx_hf.py, which puts block()'s result under hf.observed.beacons of the space weather file (contract
nf-swx/1), beside the WSPR count and apart from the D-RAP model.

What is counted. Eighteen beacons of the NCDXF/IARU International Beacon Project each send for ten seconds on 14.100,
18.110, 21.150, 24.930 and 28.200 MHz once every three minutes, on a published schedule, at 100 W falling to 100 mW.
So on each band each beacon makes 20 transmissions an hour at known times. The Reverse Beacon Network's automatic
receivers ("skimmers") report each decode, and the network posts one file per UTC day shortly after the day ends. A
decode is tied to the beacon's own transmission by the schedule (decodes arrive about 20 seconds after the
transmission starts), so the count is of transmissions heard, not of reports: a transmission is heard on a path when
at least one receiver in the receiving region decoded it.

What is kept. Counts by band, hour and region pair only: the receivers' callsigns in the network's file are used to
count distinct receivers while the file is read and are written nowhere. The day file <day>.hf-beacons.json holds one
day's counts and goes to release swx-data-YYYY-MM; the usual range of a day is worked out from the 14 day files before
it, so a day file never changes once made.

Limits, stated in the file as well: the reading is a day late; a region has one to three beacons and some are off the
air for months, so the count cannot rise above what its beacons and the receivers switched on allow; receivers are
placed by the country prefix the network's file gives them, so a receiver in the part of a country outside its
region's box is counted with its country; a low count does not say why (absorption, a band that closed, a beacon or
the receivers off the air, a day file cut short). The rule is frozen (RULE_VERSION); the hindcast on three large flares
and a quiet day is in docs/validation/hf-observed.md.
"""
import csv
import glob
import io
import json
import os
import statistics
import subprocess
import sys
import time
import urllib.request
import zipfile
from datetime import datetime, timedelta, timezone

UTC = timezone.utc
REPO = os.environ.get("GITHUB_REPOSITORY", "metacog-osint/noise-floor")
UA = "noise-floor (space weather collector; https://noisefloor.theintelligence.company)"
ZIP_URL = "https://data.reversebeacon.net/rbn_history/{ymd}.zip"
SUFFIX = ".hf-beacons.json"
HOURS_NAME = "hf-beacons.json"            # site/data/swx/hf-beacons.json: the newest day, hour by hour
LABEL = ("Observed: automatic receivers' decodes of the NCDXF/IARU beacons, counted as beacon transmissions heard per "
         "band and region pair. A measurement of what was heard, a day late; not a measurement of absorption")
CREDIT = "Reverse Beacon Network; NCDXF/IARU International Beacon Project"
NET_BUDGET_S = 20           # all network time of one run
ZIP_MAX_BYTES = 150 * 1024 * 1024
READ_MAX_S = 90             # reading one day file; a contest day has several million rows
POSTED_AFTER = timedelta(minutes=10)      # the network posts a day's file a few minutes after the day ends
STALE_AFTER = timedelta(hours=30)         # after the end of the newest day in hand

# The schedule (ncdxf.org/beacon/beaconschedule.html): beacon number i starts on 14.100 MHz i x 10 s into each
# three-minute cycle and moves up one band every 10 s. Place and locator from NCDXF's beacon locations page.
BEACONS = (
    ("4U1UN", "New York, United States", "FN30as"), ("VE8AT", "Inuvik, Canada", "CP38gh"),
    ("W6WX", "Mount Umunhum, California, United States", "CM97bd"), ("KH6RS", "Maui, Hawaii", "BL10ts"),
    ("ZL6B", "Masterton, New Zealand", "RE78tw"), ("VK6RBP", "Rolystone, Western Australia", "OF87av"),
    ("JA2IGY", "Mount Asama, Japan", "PM84jk"), ("RR9O", "Novosibirsk, Russia", "NO14kx"),
    ("VR2B", "Hong Kong", "OL72bg"), ("4S7B", "Colombo, Sri Lanka", "MJ96wv"),
    ("ZS6DN", "Pretoria, South Africa", "KG33xi"), ("5Z4B", "Kenya", "KI88kv"),
    ("4X6TU", "Tel Aviv, Israel", "KM72jb"), ("OH2B", "Lohja, Finland", "KP20eh"),
    ("CS3B", "Madeira", "IM12jt"), ("LU4AA", "Buenos Aires, Argentina", "GF05tj"),
    ("OA4B", "Lima, Peru", "FH17mw"), ("YV5B", "Caracas, Venezuela", "FK60nd"),
)
BANDS = ((14100, "20 m", 14), (18110, "17 m", 18), (21150, "15 m", 21), (24930, "12 m", 24), (28200, "10 m", 28))
CYCLE_S, SLOT_S, PER_HOUR = 180, 10, 20

# Where a receiver is counted: the network's file gives each receiver a country prefix, and a country is placed in the
# region box (swx_hf.REGIONS) that holds its capital, or the main town of an island or outlying prefix. Checked on
# 11 Dec 2026 against the locators of the 350 receivers the network then listed as online: 344 fell in the same box
# by locator as by this table (the others: four in Russia east of 45 E, one in northern Japan, and one listed under
# Japan with a locator in Europe). A prefix not listed is not counted, and the number of such receivers is published.
PLACES = """
K 38.9 -77.0|VE 45.4 -75.7|KL 61.2 -149.9|XE 19.4 -99.1|KP4 18.5 -66.1|KP2 18.3 -64.9|ZF 19.3 -81.4|CM 23.1 -82.4
C6 25.1 -77.3|6Y 18.0 -76.8|HI 18.5 -69.9|HH 18.5 -72.3|VP9 32.3 -64.8|OX 64.2 -51.7|V3 17.3 -88.8|VP5 21.5 -71.1
V4 17.3 -62.7|V2 17.1 -61.8|FG 16.0 -61.7|J7 15.3 -61.4|FM 14.6 -61.1|J6 14.0 -61.0|8P 13.1 -59.6|J3 12.1 -61.8
9Y 10.7 -61.5|PJ2 12.1 -68.9|PJ4 12.2 -68.3|P4 12.5 -70.0|TG 14.6 -90.5|YS 13.7 -89.2|HR 14.1 -87.2|YN 12.1 -86.3
TI 9.9 -84.1|HP 9.0 -79.5|HK 4.7 -74.1|YV 10.5 -66.9|8R 6.8 -58.2|PZ 5.9 -55.2|FY 4.9 -52.3|HC -0.2 -78.5
OA -12.0 -77.0|CP -16.5 -68.1|PY -15.8 -47.9|ZP -25.3 -57.6|CX -34.9 -56.2|LU -34.6 -58.4|CE -33.4 -70.7
VP8 -51.7 -57.9
G 51.5 -0.1|GM 55.9 -3.2|GW 51.5 -3.2|GI 54.6 -5.9|GD 54.2 -4.5|GJ 49.2 -2.1|GU 49.5 -2.5|EI 53.3 -6.3
F 48.9 2.3|ON 50.8 4.4|PA 52.4 4.9|LX 49.6 6.1|DL 52.5 13.4|HB 46.9 7.4|HB0 47.1 9.5|OE 48.2 16.4|I 41.9 12.5
IS 39.2 9.1|IT9 38.1 13.4|TK 41.9 8.7|EA 40.4 -3.7|EA6 39.6 2.7|CT 38.7 -9.1|CU 37.7 -25.7|C3 42.5 1.5
3A 43.7 7.4|T7 43.9 12.4|HV 41.9 12.5|9H 35.9 14.5|ZB 36.1 -5.4|OZ 55.7 12.6|OY 62.0 -6.8|LA 59.9 10.8
SM 59.3 18.1|OH 60.2 24.9|OH0 60.1 19.9|TF 64.1 -21.9|ES 59.4 24.8|YL 56.9 24.1|LY 54.7 25.3|SP 52.2 21.0
OK 50.1 14.4|OM 48.1 17.1|HA 47.5 19.0|YO 44.4 26.1|LZ 42.7 23.3|SV 38.0 23.7|SV5 36.4 28.2|SV9 35.3 25.1
YU 44.8 20.5|E7 43.9 18.4|9A 45.8 16.0|S5 46.1 14.5|Z3 42.0 21.4|ZA 41.3 19.8|Z6 42.7 21.2|4O 42.4 19.3
ER 47.0 28.9|UR 50.5 30.5|EW 53.9 27.6|UA 55.8 37.6|UA2 54.7 20.5|TA 39.9 32.9|TA1 41.0 29.0|5B 35.2 33.4
ZC4 34.6 33.0
4X 31.8 35.2|OD 33.9 35.5|YK 33.5 36.3|JY 31.9 35.9|HZ 24.7 46.7|A4 23.6 58.4|A6 24.5 54.4|A7 25.3 51.5
A9 26.2 50.6|9K 29.4 48.0|YI 33.3 44.4|EP 35.7 51.4|YA 34.5 69.2|AP 33.7 73.1|VU 28.6 77.2|4S 6.9 79.9
S2 23.8 90.4|9N 27.7 85.3|A5 27.5 89.6|EY 38.6 68.8|EZ 37.9 58.4|UK 41.3 69.3|4J 40.4 49.9|EK 40.2 44.5
4L 41.7 44.8|7O 15.4 44.2
UA9 55.0 82.9|UN 51.2 71.4|EX 42.9 74.6|JT 47.9 106.9
BY 39.9 116.4|JA 35.7 139.7|JD1 27.1 142.2|HL 37.6 127.0|BV 25.0 121.6|VR 22.3 114.2|XX9 22.2 113.5|DU 14.6 121.0
HS 13.8 100.5|XV 21.0 105.8|XU 11.6 104.9|XW 18.0 102.6|XZ 16.8 96.2|9M2 3.1 101.7|9M6 5.9 116.1|9V 1.4 103.8
V8 4.9 114.9|KH2 13.5 144.8|KH0 15.2 145.7|T8 7.3 134.5
VK -35.3 149.1|ZL -41.3 174.8|YB -6.2 106.8|4W -8.6 125.6|P2 -9.4 147.2|H4 -9.4 160.0|YJ -17.7 168.3
FK -22.3 166.5|3D2 -18.1 178.4|KH6 21.3 -157.9|FO -17.5 -149.6|E5 -21.2 -159.8|5W -13.8 -171.8|A3 -21.1 -175.2
KH8 -14.3 -170.7
EA8 28.1 -15.4|EA9 35.9 -5.3|CT3 32.6 -16.9|CN 34.0 -6.8|7X 36.8 3.1|3V 36.8 10.2|5A 32.9 13.2|SU 30.0 31.2
ST 15.6 32.5|6W 14.7 -17.4|C5 13.5 -16.6|TZ 12.6 -8.0|XT 12.4 -1.5|5U 13.5 2.1|TU 5.3 -4.0
9G 5.6 -0.2|5V 6.1 1.2|TY 6.4 2.4|5N 9.1 7.5|TJ 3.9 11.5|TR 0.4 9.5|9Q -4.3 15.3|D2 -8.8 13.2|V5 -22.6 17.1
A2 -24.7 25.9|ZS -25.7 28.2|7P -29.3 27.5|3DA -26.3 31.1|Z2 -17.8 31.0|9J -15.4 28.3|7Q -14.0 33.8|C9 -25.9 32.6
5H -6.2 35.7|5Z -1.3 36.8|5X 0.3 32.6|9X -1.9 30.1|9U -3.4 29.4|ET 9.0 38.7|T5 2.0 45.3|5R -18.9 47.5
3B8 -20.2 57.5|FR -20.9 55.5|S7 -4.6 55.5|D6 -11.7 43.3|ZD7 -15.9 -5.7|ZD8 -7.9 -14.4
"""

# ---- the frozen rule (version 1, 11 Dec 2026). A change needs a new version and a new hindcast.
RULE_VERSION = "hf-beacon-1"
BASE_DAYS = 14          # the days before, same UTC hour
USUAL_MIN_DAYS = 10     # an hour is read only with day files for at least this many of them
MIN_USUAL = 10          # and only when the median of those days is at least this many transmissions heard
BELOW_SHARE = 0.75      # "below its usual range": under every earlier value and at or under this share of their median
RULE = ("Each beacon makes 20 transmissions an hour on each band at scheduled times. A decode in the Reverse Beacon "
        "Network's day file is tied to the latest scheduled transmission of that beacon on that band that began at or "
        "before the decode's time. A transmission is heard on a region pair when at least one receiver placed in the "
        "receiving region decoded it; heard is the number of transmissions from the beacons of the sending region heard "
        "in a UTC hour, so it runs from 0 to 20 times the region's beacons. usual is the median, and low and high the "
        "lowest and highest, of the same count for the same hour on each of the 14 days before for which a day file is "
        "held. An hour is read only when at least 10 of those days are held and usual is at least 10. A read hour is "
        "'below its usual range' when heard is under every one of the earlier values and at or under three quarters of "
        "usual, 'within its usual range' otherwise. Receivers are placed by the country prefix the network's file gives "
        "them. Counts are by band, hour and region pair only.")
READING_NOTE = ("A count below its usual range says fewer of a region's beacon transmissions were decoded in another "
                "region than on any of the days before. It does not say why: absorption, a band that closed early, a "
                "beacon off the air, receivers switched off or a day file cut short all look the same in this count. "
                "The reading is for the day named, not for now.")


def iso(t):
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if t else None


def _regions():
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import swx_hf
    return swx_hf


def locator_point(loc):
    """A Maidenhead locator -> the latitude and longitude of the middle of its square."""
    lon = (ord(loc[0].upper()) - 65) * 20 - 180 + int(loc[2]) * 2
    lat = (ord(loc[1].upper()) - 65) * 10 - 90 + int(loc[3])
    if len(loc) >= 6:
        return lat + (ord(loc[5].lower()) - 97 + 0.5) * 2.5 / 60, lon + (ord(loc[4].lower()) - 97 + 0.5) * 5 / 60
    return lat + 0.5, lon + 1.0


def tables():
    """-> (beacon callsign -> (number, region), country prefix -> region, region -> [beacon places])."""
    H = _regions()
    beacon, places = {}, {}
    for i, (call, place, loc) in enumerate(BEACONS):
        rid = H.region_of(*locator_point(loc))
        beacon[call] = (i, rid)
        places.setdefault(rid, []).append(place)
    prefix = {}
    for item in PLACES.replace("\n", "|").split("|"):
        if item.strip():
            p, lat, lon = item.split()
            prefix[p] = H.region_of(float(lat), float(lon))
    return beacon, prefix, places


# ---- one day file of the network -> one day of counts
def reduce_rows(rows, day, deadline=None):
    """rows: the network's CSV as lists, header first. day: 'YYYY-MM-DD'. -> the day's counts (no callsign in them)."""
    beacon, prefix, places = tables()
    head = next(rows)
    col = dict((n, i) for i, n in enumerate(head))
    need = ("callsign", "de_pfx", "freq", "dx", "mode", "date")
    if any(n not in col for n in need):
        raise ValueError("day file: columns not as expected: " + ",".join(head)[:120])
    c_call, c_pfx, c_freq, c_dx, c_mode, c_date = (col[n] for n in need)
    width = max(col[n] for n in need) + 1
    freq_band = {}
    heard, got_any, spots, rx_sets = {}, {}, {}, {}
    reporting = {}                       # (hour, region) -> receivers that reported anything at all
    unplaced, unknown_prefix, rx_all = set(), set(), set()
    n_spots = n_rows = other_day = 0
    for row in rows:
        n_rows += 1
        if deadline and not n_rows % 200000 and time.time() > deadline:
            raise TimeoutError("day file: reading took too long")
        if len(row) < width:
            continue
        stamp = row[c_date]
        if stamp[:10] != day:
            other_day += 1
            continue
        call, rid = row[c_call], prefix.get(row[c_pfx])
        try:
            hour = int(stamp[11:13])
        except ValueError:
            continue
        if rid:
            reporting.setdefault((hour, rid), set()).add(call)
        if row[c_mode] != "NCDXF B":
            continue
        b = beacon.get(row[c_dx])
        if not b:
            continue
        f = row[c_freq]
        if f not in freq_band:
            try:
                khz = float(f)
                near = min(range(len(BANDS)), key=lambda i: abs(BANDS[i][0] - khz))
                freq_band[f] = near if abs(BANDS[near][0] - khz) <= 2 else None
            except ValueError:
                freq_band[f] = None
        band = freq_band[f]
        if band is None:
            continue
        try:
            sec = hour * 3600 + int(stamp[14:16]) * 60 + int(stamp[17:19])
        except ValueError:
            continue
        sent = sec - (sec - ((b[0] + band) % 18) * SLOT_S) % CYCLE_S       # when that transmission began
        if sent < 0:
            continue                     # sent in the last seconds of the day before
        n_spots += 1
        rx_all.add(call)
        h, tx = sent // 3600, (b[0], sent // CYCLE_S)
        got_any.setdefault((band, b[1], h), set()).add(tx)
        if not rid:
            unplaced.add(call)
            unknown_prefix.add(row[c_pfx])
            continue
        k = (band, b[1], rid)
        heard.setdefault(k, {}).setdefault(h, set()).add(tx)
        rx_sets.setdefault(k, {}).setdefault(h, set()).add(call)
        spots[k, h] = spots.get((k, h), 0) + 1
    if not n_rows or (n_rows - other_day) < 1000:
        raise ValueError(f"day file: {n_rows - other_day} rows for {day}")
    H = _regions()
    order = [r[0] for r in H.REGIONS]
    out_rows = []
    for (band, a, b_) in sorted(heard, key=lambda k: (k[0], order.index(k[1]), order.index(k[2]))):
        k = (band, a, b_)
        out_rows.append({"band": BANDS[band][1], "mhz": BANDS[band][2], "from": a, "to": b_,
                         "heard": [len(heard[k].get(h, ())) for h in range(24)],
                         "beacons": [len(set(t[0] for t in heard[k].get(h, ()))) for h in range(24)],
                         "receivers": [len(rx_sets[k].get(h, ())) for h in range(24)],
                         "decodes": [spots.get((k, h), 0) for h in range(24)]})
    anywhere = [{"band": BANDS[band][1], "mhz": BANDS[band][2], "from": a,
                 "heard": [len(got_any.get((band, a, h), ())) for h in range(24)]}
                for band in range(len(BANDS)) for a in order if any((band, a, h) in got_any for h in range(24))]
    if unknown_prefix:
        print(f"swx_beacons: {day}: {len(unplaced)} receivers not placed (country prefixes {', '.join(sorted(unknown_prefix))})")
    return {"contract": "nf-swx/1", "kind": "hf-beacons-day", "day": day, "rule_version": RULE_VERSION,
            "label": LABEL, "credit": CREDIT, "source": "rbn-ncdxf",
            "note": "One UTC day of counts by band, hour (index 0 is 00:00 to 01:00 UTC) and region pair. heard: beacon "
                    "transmissions from the sending region decoded by at least one receiver placed in the receiving "
                    "region (0 to 20 for each beacon); beacons: how many of the sending region's beacons those were; "
                    "receivers: how many receivers in the receiving region decoded any of them; decodes: the reports "
                    "themselves. heard_anywhere: the same count of transmissions with every receiver taken together. "
                    "receivers_reporting: receivers in a region that reported anything at all, beacon or not, in the "
                    "hour. No station is named.",
            "regions": H.REGION_NAMES, "beacons_by_region": dict((r, places[r]) for r in order if r in places),
            "decodes": n_spots, "receivers": len(rx_all), "receivers_unplaced": len(unplaced),
            "rows": out_rows, "heard_anywhere": anywhere,
            "receivers_reporting": dict((r, [len(reporting.get((h, r), ())) for h in range(24)]) for r in order)}


def reduce_zip(data, day=None, deadline=None):
    """The bytes of one day's zip -> the day's counts. The day is read from the file's name when not given."""
    z = zipfile.ZipFile(io.BytesIO(data))
    names = [n for n in z.namelist() if n.lower().endswith(".csv")]
    if len(names) != 1:
        raise ValueError(f"day file: {len(names)} CSV files in the zip")
    if not day:
        base = os.path.basename(names[0])[:8]
        day = f"{base[:4]}-{base[4:6]}-{base[6:8]}"
    with z.open(names[0]) as f:
        return reduce_rows(csv.reader(io.TextIOWrapper(f, encoding="utf-8", errors="replace", newline="")), day, deadline)


def fetch_zip(url, seconds):
    """Download with a deadline for the whole transfer, not for each read. -> bytes."""
    end = time.time() + seconds
    buf = io.BytesIO()
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=max(2, min(15, seconds))) as r:
        while True:
            chunk = r.read(1 << 18)
            if not chunk:
                break
            buf.write(chunk)
            if buf.tell() > ZIP_MAX_BYTES:
                raise IOError("day file larger than the limit")
            if time.time() > end:
                raise TimeoutError(f"day file not down in {seconds:.0f} s ({buf.tell() // 1048576} MB so far)")
    return buf.getvalue()


# ---- the day files in hand -> the published block
def load_days(release_dir):
    days = {}
    for p in glob.glob(os.path.join(release_dir or "", "*" + SUFFIX)):
        try:
            d = json.load(open(p, encoding="utf-8"))
            if d.get("rule_version") == RULE_VERSION and d.get("day") == os.path.basename(p)[:10]:
                days[d["day"]] = d
        except Exception as e:  # noqa: BLE001
            print(f"::warning::swx_beacons: {os.path.basename(p)} not read: {str(e)[:120]}")
    return days


def read_day(days, day):
    """-> rows with every hour's count beside its usual range (None where the hour is not read), or None without the day."""
    cur = days.get(day)
    if not cur:
        return None
    d0 = datetime.fromisoformat(day)
    past_days = [days[k] for k in ((d0 - timedelta(days=n)).strftime("%Y-%m-%d") for n in range(1, BASE_DAYS + 1)) if k in days]
    past_rows = [dict(((r["mhz"], r["from"], r["to"]), r["heard"]) for r in p["rows"]) for p in past_days]
    keys = dict(((r["mhz"], r["from"], r["to"]), r) for r in cur["rows"])
    for p in past_days:                  # a path heard on the days before and not at all on this day still has a row
        for r in p["rows"]:
            keys.setdefault((r["mhz"], r["from"], r["to"]), {"band": r["band"], "mhz": r["mhz"], "from": r["from"], "to": r["to"],
                                                              "heard": [0] * 24, "beacons": [0] * 24, "receivers": [0] * 24})
    order = list(cur["regions"])
    rows = []
    for k in sorted(keys, key=lambda k: (k[0], order.index(k[1]), order.index(k[2]))):
        r = keys[k]
        usual, low, high, below = [None] * 24, [None] * 24, [None] * 24, []
        if len(past_rows) >= USUAL_MIN_DAYS:
            for h in range(24):
                past = [p[k][h] if k in p else 0 for p in past_rows]
                med = statistics.median(past)
                if med < MIN_USUAL:
                    continue
                usual[h], low[h], high[h] = med, min(past), max(past)
                if r["heard"][h] < min(past) and r["heard"][h] <= BELOW_SHARE * med:
                    below.append(h)
        read = [h for h in range(24) if usual[h] is not None]
        if read:
            rows.append({"band": r["band"], "mhz": r["mhz"], "from": r["from"], "to": r["to"],
                         "hours_read": len(read), "hours_below": len(below), "below_hours": below,
                         "heard": sum(r["heard"][h] for h in read), "usual": round(sum(usual[h] for h in read), 1),
                         "heard_by_hour": r["heard"], "usual_by_hour": usual, "low_by_hour": low, "high_by_hour": high,
                         "receivers_by_hour": r["receivers"]})
    return {"day": day, "usual_days": len(past_days), "rows": rows, "day_file": cur}


def build(days, now, day=None):
    """-> (the hf.observed.beacons value, the hour-by-hour file) for the newest day in hand, or (None, None)."""
    if not days:
        return None, None
    day = day or max(days)
    rd = read_day(days, day)
    cur = rd["day_file"]
    end = datetime.fromisoformat(day).replace(tzinfo=UTC) + timedelta(days=1)
    hour_keys = ("heard_by_hour", "usual_by_hour", "low_by_hour", "high_by_hour", "receivers_by_hour")
    head = {"label": LABEL, "kind": "measurement", "credit": CREDIT, "day": day, "day_end": iso(end),
            "stale": now - end > STALE_AFTER, "rule": RULE, "rule_version": RULE_VERSION,
            "method": "https://noisefloor.theintelligence.company/methods.html#hf-beacons",
            "regions": cur["regions"], "beacons_by_region": cur["beacons_by_region"],
            "usual_days": rd["usual_days"], "decodes": cur["decodes"], "receivers": cur["receivers"],
            "receivers_unplaced": cur["receivers_unplaced"],
            "hours_read": sum(r["hours_read"] for r in rd["rows"]), "hours_below": sum(r["hours_below"] for r in rd["rows"]),
            "reading_note": READING_NOTE,
            "limits": "A day late: the network posts a day's file after the day ends. A region has one to three beacons "
                      "and some are off the air for long spells. Receivers are placed by country, so a receiver in the "
                      "part of a country outside its region's box is counted with its country. An hour is read only "
                      "where the path was usually heard, so a path that is usually closed is not in the table.",
            "day_file": f"https://github.com/{REPO}/releases/download/swx-data-{day[:7]}/{day}{SUFFIX}",
            "hours_file": f"https://noisefloor.theintelligence.company/data/swx/{HOURS_NAME}", "source": "rbn-ncdxf"}
    if rd["usual_days"] < USUAL_MIN_DAYS:
        head["reading_note"] = (f"No usual range yet: day files are held for {rd['usual_days']} of the 14 days before, and "
                                f"the rule needs {USUAL_MIN_DAYS}. ") + READING_NOTE
    block = dict(head, rows=[dict((k, v) for k, v in r.items() if k not in hour_keys) for r in rd["rows"]])
    hours = dict(head, contract="nf-swx/1", generated=iso(now), rows=rd["rows"],
                 heard_anywhere=cur["heard_anywhere"], receivers_reporting=cur["receivers_reporting"],
                 note="The newest day of the beacon count, hour by hour (index 0 is 00:00 to 01:00 UTC). In each row "
                      "heard_by_hour is the day's count and usual_by_hour, low_by_hour and high_by_hour the median, "
                      "lowest and highest of the same hour on the days before; null marks an hour that is not read. "
                      + cur["note"])
    return block, hours


# ---- at each update: fetch what is missing, keep it, build
def due_day(now):
    """The newest UTC day whose file the network should have posted."""
    return ((now - POSTED_AFTER).date() - timedelta(days=1)).strftime("%Y-%m-%d")


def upload_day(path):
    name = os.path.basename(path)
    tag = f"swx-data-{name[:7]}"
    if subprocess.run(["gh", "release", "view", tag, "-R", REPO], capture_output=True).returncode != 0:
        subprocess.run(["gh", "release", "create", tag, "-R", REPO, "--title", f"Space weather day files {name[:7]}",
                        "--notes", "Space weather day files.", "--latest=false"], check=True, capture_output=True)
    subprocess.run(["gh", "release", "upload", tag, path, "-R", REPO, "--clobber"], check=True, capture_output=True)


def collect(release_dir, now, upload=False, fetcher=None, uploader=None):
    """Fetch the newest due day when it is not held, then at most one missing day of the 14 before it, inside one
    network budget. -> (the days fetched, the error of the newest day's fetch or None). Never raises."""
    if not release_dir:
        return [], "no folder to keep day files in"
    os.makedirs(release_dir, exist_ok=True)
    newest = due_day(now)
    d0 = datetime.fromisoformat(newest)
    held = set(os.path.basename(p)[:10] for p in glob.glob(os.path.join(release_dir, "*" + SUFFIX)))
    wanted = [newest] if newest not in held else []
    wanted += [d for d in ((d0 - timedelta(days=n)).strftime("%Y-%m-%d") for n in range(1, BASE_DAYS + 1)) if d not in held][:1]
    fetcher, uploader = fetcher or fetch_zip, uploader or upload_day
    start, got, error = time.time(), [], None
    for day in wanted:
        left = NET_BUDGET_S - (time.time() - start)
        if left < 3:
            break
        try:
            counts = reduce_zip(fetcher(ZIP_URL.format(ymd=day.replace("-", "")), left), day, time.time() + READ_MAX_S)
            path = os.path.join(release_dir, day + SUFFIX)
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                json.dump(counts, f, separators=(",", ":"))
            got.append(day)
        except Exception as e:  # noqa: BLE001
            print(f"::warning::swx_beacons: day file {day} not read: {str(e)[:200]}")
            if day == newest:
                error = str(e)[:200]
    if upload:                           # also any day kept by an earlier run whose upload failed (not yet in the release listing)
        listed = set()
        try:
            listed = set(json.load(open(os.path.join(release_dir, "manifest.json"), encoding="utf-8")))
        except Exception:  # noqa: BLE001
            pass
        for p in sorted(glob.glob(os.path.join(release_dir, "*" + SUFFIX))):
            if os.path.basename(p) not in listed:
                try:
                    uploader(p)
                except Exception as e:  # noqa: BLE001
                    print(f"::warning::swx_beacons: {os.path.basename(p)} not uploaded: {str(e)[:200]}")
    return got, error


def attach(observed, release_dir, site_dir, now, upload=False, fetcher=None, uploader=None):
    """Put the beacon block into the dict that becomes hf.observed and write the hour-by-hour file. -> the source entry.
    A part that fails is left out and the source marked stale; nothing here raises."""
    block = error = None
    try:
        _, error = collect(release_dir, now, upload, fetcher, uploader)
        block, hours = build(load_days(release_dir), now)
        if block:
            if site_dir:
                out = os.path.join(site_dir, "data", "swx")
                os.makedirs(out, exist_ok=True)
                with open(os.path.join(out, HOURS_NAME), "w", encoding="utf-8", newline="\n") as f:
                    json.dump(hours, f, separators=(",", ":"))
            observed["beacons"] = block
            if block["day"] == due_day(now):
                error = None
    except Exception as e:  # noqa: BLE001
        error = str(e)[:200]
        print(f"::warning::swx_beacons: beacon count not built: {error}")
    return {"id": "rbn-ncdxf", "publisher": "Reverse Beacon Network (receivers' reports); NCDXF and IARU (the beacons)",
            "licence": "Reverse Beacon Network: freely available for study and analysis; it asks that ideas and results "
                       "be shared with its community", "credit": CREDIT, "url": "https://www.reversebeacon.net/raw_data/",
            "kind": "measurement", "fetched": iso(now) if block else None, "data_day": block["day"] if block else None,
            "stale": not block or block["stale"], "error": error}


if __name__ == "__main__":
    a = sys.argv[1:]
    if len(a) >= 2 and a[0] == "reduce":
        t = time.time()
        res = reduce_zip(open(a[1], "rb").read())
        out = os.path.join(a[2] if len(a) > 2 else ".", res["day"] + SUFFIX)
        with open(out, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(res, fh, separators=(",", ":"))
        print(f"{out}: {res['decodes']} decodes, {res['receivers']} receivers ({res['receivers_unplaced']} not placed), "
              f"{len(res['rows'])} rows, {time.time() - t:.1f} s")
    elif len(a) >= 2 and a[0] in ("block", "hours"):
        blk, hrs = build(load_days(a[1]), datetime.now(UTC).replace(microsecond=0), a[2] if len(a) > 2 else None)
        print(json.dumps(hrs if a[0] == "hours" else blk, indent=None if a[0] == "hours" else 1))
    else:
        sys.exit(__doc__)
