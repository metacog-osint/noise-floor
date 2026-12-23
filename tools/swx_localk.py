#!/usr/bin/env python3
"""swx_localk.py: local magnetometer K estimates for Tromso, Kevo and Sodankyla, beside GFZ's planetary Kp.

Reads one UTC day of 1-minute data and writes 3-hour K estimates to data/swx/local-k.json (the last KEEP_DAYS days),
each block next to the planetary Kp of the same block. Standard library only. Not scheduled: run it by hand or from a
later workflow.

  python tools/swx_localk.py [--day 2026-12-22] [--no-kp] [--out data/swx/local-k.json]

Sources:
  IMAGE magnetometer network (FMI, https://space.fmi.fi/image/www/): Tromso (TRO, Tromso Geophysical Observatory,
      CC BY-NC 4.0), Kevo (KEV) and Sodankyla (SOD) (FMI / Sodankyla Geophysical Observatory). Open, no login. The
      final files lag by months, so a recent day is usually missing there.
  INTERMAGNET via BGS GIN (imag-data.bgs.ac.uk): Sodankyla only, used when IMAGE has no file for the day. These values
      are marked provisional. BGS has no data for TRO or KEV.
  GFZ Potsdam planetary Kp (kp.gfz-potsdam.de, CC BY 4.0).

The K here is an ESTIMATE, not the observatories' K. Official local K removes each observatory's own quiet-day curve
first; this does not. For each UTC 3-hour block it takes the larger of the X and Y ranges (maximum minus minimum) of the
1-minute values, needs at least MIN_MINUTES of the 180 minutes in both, and maps the range through the standard K table
scaled to K9 = 1500 nT. The K9 value is an assumption (unverified), so read the estimate to about one unit. A block
with K estimate 5 or more is called storm-level here. The 3-hour blocks were compared with GFZ Kp in the notes of
ideas#1360: at auroral stations the estimate runs one to two units above Kp when Kp is 3-4.
"""
import argparse
import json
import math
import os
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "swx", "local-k.json")
UA = "noise-floor (local K collector; https://noisefloor.theintelligence.company)"
TIMEOUT = 90
KEEP_DAYS = 30
MIN_MINUTES = 160                                       # of 180, in both X and Y
K_LOWER = (0, 15, 30, 60, 120, 210, 360, 600, 990)       # nT: lower bound of K0..K8 at K9 = 1500 nT (K9 starts at 1500)
K9_NT = 1500
STORM_K = 5
STATIONS = {"TRO": (69.66, 18.94), "KEV": (69.76, 27.01), "SOD": (67.37, 26.63)}
NAMES = {"TRO": "Tromso", "KEV": "Kevo", "SOD": "Sodankyla"}
IMAGE_URL = ("https://space.fmi.fi/image/www/data_download.php?starttime={ymd}&length=1440&format=text2"
             "&stations=TRO_SOD_KEV&sample_rate=60")
BGS_URL = ("https://imag-data.bgs.ac.uk/GIN_V1/GINServices?Request=GetData&format=json&testObsys=0"
           "&observatoryIagaCode={code}&samplesPerDay=minute&publicationState=Best%20available"
           "&dataStartDate={day}&dataDuration=1&orientation=XYZF")
KP_URL = "https://kp.gfz-potsdam.de/app/json/?start={day}T00:00:00Z&end={day}T23:59:59Z&index=Kp"
CREDIT = {
    "image": ("We thank the institutes who maintain the IMAGE Magnetometer Array: Tromso Geophysical Observatory of UiT "
              "the Arctic University of Norway (Norway), Finnish Meteorological Institute (Finland) and Sodankyla "
              "Geophysical Observatory of the University of Oulu (Finland). IMAGE data: https://space.fmi.fi/image/"),
    "bgs": "Sodankyla provisional data: INTERMAGNET, distributed by the British Geological Survey (BGS GIN).",
    "kp": "Planetary Kp: GFZ Helmholtz Centre for Geosciences, Potsdam (CC BY 4.0).",
}
MISSING = 99999.0


def k_from_range(nt):
    """Range in nT -> K estimate 0-9 (K9 at 1500 nT)."""
    k = 0
    for i, lo in enumerate(K_LOWER):
        if nt >= lo:
            k = i
    return 9 if nt >= K9_NT else k


def fetch(url, timeout=TIMEOUT):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=timeout) as r:
        return r.read()


def _val(s):
    try:
        v = float(s)
    except ValueError:
        return None
    return None if (not math.isfinite(v) or abs(v) >= MISSING) else v


def parse_image(text):
    """IMAGE 'text2' file -> {station: {minute datetime: (x, y)}}. The first line holds each station's latitude and
    longitude, three numbers per station after six zeros; the stations are matched to the known ones by position."""
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if len(lines) < 2:
        return {}
    head = lines[0].split()
    try:
        nums = [float(x) for x in head[6:]]
    except ValueError:
        return {}
    order = []
    for i in range(0, len(nums) - 2, 3):
        lat, lon = nums[i], nums[i + 1]
        best = min(STATIONS, key=lambda s: abs(STATIONS[s][0] - lat) + abs(STATIONS[s][1] - lon))
        order.append(best if abs(STATIONS[best][0] - lat) + abs(STATIONS[best][1] - lon) < 0.2 else None)
    out = {s: {} for s in order if s}
    for ln in lines[1:]:
        f = ln.split()
        if len(f) < 6 + 3 * len(order):
            continue
        try:
            t = datetime(int(f[0]), int(f[1]), int(f[2]), int(f[3]), int(f[4]), int(f[5]), tzinfo=timezone.utc)
        except ValueError:
            continue
        for j, s in enumerate(order):
            if s is None:
                continue
            x, y = _val(f[6 + 3 * j]), _val(f[7 + 3 * j])
            if x is not None and y is not None:
                out[s][t] = (x, y)
    return out


def parse_bgs(text):
    """BGS GIN JSON (one station) -> {minute datetime: (x, y)}."""
    j = json.loads(text)
    out = {}
    for t, x, y in zip(j.get("datetime", []), j.get("X", []), j.get("Y", [])):
        if x is None or y is None or abs(x) >= MISSING or abs(y) >= MISSING:
            continue
        out[datetime.strptime(t[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)] = (float(x), float(y))
    return out


def blocks(series, day):
    """{minute: (x, y)} for one UTC day -> eight 3-hour rows {start, range_nt, k_est, minutes}; range_nt and k_est are
    None when fewer than MIN_MINUTES minutes are present in either component."""
    d0 = datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
    rows = []
    for b in range(8):
        a = d0 + timedelta(hours=3 * b)
        xs, ys = [], []
        for m in range(180):
            v = series.get(a + timedelta(minutes=m))
            if v is not None:
                xs.append(v[0])
                ys.append(v[1])
        if len(xs) < MIN_MINUTES:
            rows.append({"start": a.strftime("%Y-%m-%dT%H:%MZ"), "minutes": len(xs), "range_nt": None, "k_est": None})
            continue
        rng = max(max(xs) - min(xs), max(ys) - min(ys))
        rows.append({"start": a.strftime("%Y-%m-%dT%H:%MZ"), "minutes": len(xs), "range_nt": round(rng, 1),
                     "k_est": k_from_range(rng)})
    return rows


def day_rows(day, get=fetch):
    """-> ({station: [8 rows with 'source' and 'provisional']}, {station: why not}) for one UTC day."""
    got, why = {}, {}
    ymd = day.strftime("%Y%m%d")
    series = {}
    try:
        txt = get(IMAGE_URL.format(ymd=ymd)).decode("utf-8", "replace")
        series = parse_image(txt) if txt.lstrip()[:2].isdigit() or txt.lstrip()[:1] == "0" else {}
        if not series:
            why["IMAGE"] = txt.strip()[:80] or "empty"
    except Exception as e:  # noqa: BLE001 - any network or parse fault just leaves the station without data
        why["IMAGE"] = "%s: %s" % (type(e).__name__, str(e)[:80])
    for s, ser in series.items():
        rows = blocks(ser, day)
        if any(r["k_est"] is not None for r in rows):
            got[s] = [dict(r, source="image", provisional=False) for r in rows]
    if "SOD" not in got:
        try:
            ser = parse_bgs(get(BGS_URL.format(code="SOD", day=day.isoformat())).decode("utf-8", "replace"))
            rows = blocks(ser, day)
            if any(r["k_est"] is not None for r in rows):
                got["SOD"] = [dict(r, source="bgs", provisional=True) for r in rows]
            else:
                why["SOD"] = "BGS returned too few minutes"
        except Exception as e:  # noqa: BLE001
            why["SOD"] = "BGS %s: %s" % (type(e).__name__, str(e)[:80])
    for s in STATIONS:
        if s not in got:
            why.setdefault(s, "no data from IMAGE" + ("" if s == "SOD" else " (BGS has none for this station)"))
    return got, why


def kp_rows(day, get=fetch):
    j = json.loads(get(KP_URL.format(day=day.isoformat())))
    return {t[:16] + "Z": {"kp": k, "definitive": s == "def"} for t, k, s in zip(j["datetime"], j["Kp"], j["status"])}


def merge(old, day, got, why, kp, made):
    """Put one day into the file body (drop days older than KEEP_DAYS) and return the new body."""
    keep = (day - timedelta(days=KEEP_DAYS - 1)).isoformat()
    days = {k: v for k, v in (old or {}).get("days", {}).items() if k >= keep and k != day.isoformat()}
    rows = []
    for s, rs in got.items():
        for r in rs:
            rr = {"station": s, "start": r["start"], "range_nt": r["range_nt"], "k_est": r["k_est"],
                  "storm_level": None if r["k_est"] is None else r["k_est"] >= STORM_K,
                  "provisional": r["provisional"], "source": r["source"]}
            k = (kp or {}).get(r["start"])
            if k:
                rr["kp"] = k["kp"]
                rr["kp_definitive"] = k["definitive"]
            rows.append(rr)
    days[day.isoformat()] = {"blocks": rows, "missing": why}
    return {"made": made, "contract": "nf-localk/1", "unit": "nT, 3-hour UTC blocks",
            "method": "range-based K estimate (larger of X and Y ranges of 1-minute data; K9 = 1500 nT, assumed); "
                      "not the observatories' K; storm_level = estimate 5 or more",
            "stations": {s: {"name": NAMES[s], "lat": STATIONS[s][0], "lon": STATIONS[s][1]} for s in STATIONS},
            "credit": list(CREDIT.values()), "days": dict(sorted(days.items()))}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--day", help="UTC day YYYY-MM-DD (default: yesterday)")
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--no-kp", action="store_true")
    a = ap.parse_args(argv)
    now = datetime.now(timezone.utc)
    day = datetime.strptime(a.day, "%Y-%m-%d").date() if a.day else (now - timedelta(days=1)).date()
    got, why = day_rows(day)
    kp = None
    if not a.no_kp:
        try:
            kp = kp_rows(day)
        except Exception as e:  # noqa: BLE001
            print("Kp not read: %s" % e, file=sys.stderr)
    old = None
    if os.path.exists(a.out):
        try:
            old = json.load(open(a.out, encoding="utf-8"))
        except ValueError:
            old = None
    body = merge(old, day, got, why, kp, now.strftime("%Y-%m-%dT%H:%MZ"))
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    tmp = a.out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(body, f, indent=1)
    os.replace(tmp, a.out)
    print("%s: %s; missing: %s" % (day, ", ".join(sorted(got)) or "no station", why or "none"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
