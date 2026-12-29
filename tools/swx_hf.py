#!/usr/bin/env python3
"""swx_hf.py: HF radio two ways, kept apart: absorption as NOAA's D-RAP model computes it, and what receivers heard.

  python3 tools/swx_hf.py                      print the block as it would go into the space weather file
  python3 tools/swx_hf.py --hour 2024-05-14T17 the observed (WSPR) rows for one past UTC hour, for the hindcast

Called by tools/swx_now.py, which puts block()'s result under the key "hf" of current.json (contract nf-swx/1).

modelled.drap   NOAA SWPC's D-Region Absorption Prediction, a model. Its only inputs are the GOES X-ray flux (1-minute)
                and the GOES proton flux (5-minute); no HF receiver, riometer or ionosonde is in it. The text grid gives,
                per 2 x 4 degree cell, the highest frequency the model computes to lose 1 dB on a vertical one-way path.
                Here it is sampled by region: the highest and the median cell value, and the amateur bands at or below
                the highest value. The model covers flare absorption on the sunlit side and proton absorption at the
                polar caps; it says nothing of auroral absorption or of the loss of the higher bands in a storm.
observed.wspr   What receivers reported hearing: WSPR spots sent to WSPRnet.org, counted through wspr.live's query
                service (terms in registry row wspr-live). One query per run returns counts by band and region pair
                only; no callsign or locator leaves their server. The rule is frozen (RULE_WSPR, docs/validation/
                hf-observed.md): a pair is one transmitter at one locator heard by one receiver at one locator on one
                band; it is "usually heard" in a UTC hour when it was heard in that hour on at least 10 of the 14 days
                before; the reading is the share of usually-heard pairs heard in the hour just ended, beside the same
                share worked out the same way for each of the 14 days before.
observed.beacons  What automatic receivers decoded of the NCDXF/IARU beacons, a fixed set of transmitters on a
                published schedule, from the Reverse Beacon Network's day files (terms in registry row rbn-ncdxf):
                tools/swx_beacons.py, with its own frozen rule. A day late, by band, hour and region pair.

The two are never scored against each other here. A check of one against the other would need its own written rule
first (docs/validation/hf-observed.md, "Not compared").
"""
import json
import os
import statistics
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

UTC = timezone.utc
UA = "noise-floor (space weather collector; https://noisefloor.theintelligence.company)"
DRAP_URL = "https://services.swpc.noaa.gov/text/drap_global_frequencies.txt"
WSPR_URL = "https://db1.wspr.live/"
DRAP_STALE = timedelta(minutes=30)
DRAP_LABEL = ("Modelled: NOAA's D-RAP model of D-region absorption, computed from GOES X-ray and proton flux. "
              "A model output, not a measurement; no HF receiver is in it")
WSPR_LABEL = ("Observed: WSPR receivers' own reports of the transmitters they decoded, counted on fixed "
              "transmitter-receiver pairs. A measurement of what was heard, not of absorption")
WSPR_CREDIT = "WSPR spots reported to WSPRnet.org by their operators, queried through wspr.live"

# Regions are boxes on the map (latitude low, high; longitude west, east), first match wins. They are approximate and
# are used the same way for the model's cells and for the two ends of a radio path.
REGIONS = (
    ("oc", "Oceania and Pacific", ((-55, 0, 95, 180), (-55, 30, -180, -130))),
    ("na", "North America", ((15, 85, -170, -50),)),
    ("sa", "South America", ((-60, 15, -95, -30),)),
    ("me", "Middle East and South Asia", ((5, 42, 34, 95),)),
    ("eu", "Europe", ((35, 72, -30, 45),)),
    ("af", "Africa", ((-40, 35, -20, 34), (-40, 5, 34, 60))),
    ("as_n", "North Asia", ((42, 80, 45, 180),)),
    ("ea", "East Asia", ((0, 42, 95, 150),)),
)
REGION_NAMES = dict((r[0], r[1]) for r in REGIONS)
POLAR = (("polar_n", "North polar cap (above 65 N)", 65, 90), ("polar_s", "South polar cap (below 65 S)", -90, -65))
# WSPR's HF bands as wspr.live numbers them (whole MHz), with the amateur band name and the WSPR dial frequency
BANDS = ((1, "160 m", 1.8366), (3, "80 m", 3.5686), (5, "60 m", 5.2872), (7, "40 m", 7.0386), (10, "30 m", 10.1387),
         (14, "20 m", 14.0956), (18, "17 m", 18.1046), (21, "15 m", 21.0946), (24, "12 m", 24.9246), (28, "10 m", 28.1246))
BAND_NAME = dict((b[0], b[1]) for b in BANDS)

# ---- the frozen rule for the observed reading (version 1, 11 Dec 2026). A change needs a new version and a new hindcast.
RULE_VERSION = "hf-wspr-1"
BASE_DAYS = 14          # the days before, same UTC hour
USUAL_MIN_DAYS = 10     # heard in that hour on at least this many of them
MIN_PAIRS = 20          # a band and region pair is published only with at least this many usually-heard pairs
BELOW_MARGIN = 0.10     # "below its usual range": under every one of the 14 earlier values and this far under their median
RULE_WSPR = ("A pair is one transmitter at one six-character locator heard by one receiver at one six-character locator on "
             "one band. In a UTC hour it is usually heard when it was heard in that same hour on at least 10 of the 14 days "
             "before. share_heard is the share of usually-heard pairs heard at least once in the hour. The pairs not heard "
             "are split in two: pairs_closed, where the transmitter was heard by some other receiver and the receiver "
             "heard some other transmitter in that hour (on any HF band), so both ends were working; and pairs_end_silent, "
             "where one end was heard by nobody or heard nobody, which may be a switched-off station or a band closed to "
             "it everywhere. usual_share is the median, and usual_low and usual_high the lowest and highest, of the same "
             "share worked out the same way for the same hour on each of the 14 days before. spot_ratio is the number of "
             "spots received on the usually-heard pairs divided by their mean number per day in that hour over the 14 days "
             "before, with usual_spot_ratio its median over those days. reading is 'below its usual range' when "
             "share_heard is under every one of the 14 earlier values and at least 10 points under their median, 'within "
             "its usual range' otherwise; rows with fewer than 20 usually-heard pairs are left out. Counts are by band and "
             "region pair only.")


def iso(t):
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if t else None


def get(url, timeout=20):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=timeout) as r:
        return r.read()


def region_of(lat, lon):
    for rid, _, boxes in REGIONS:
        for la0, la1, lo0, lo1 in boxes:
            if la0 <= lat < la1 and lo0 <= lon < lo1:
                return rid
    return None


# ---- modelled: D-RAP
def parse_drap(txt):
    """SWPC's text grid -> {"valid", "messages", "cells": [(lat, lon, MHz)]}. Raises when the grid is not there."""
    head = {}
    lons, cells = None, []
    for line in txt.splitlines():
        if line.startswith("#"):
            if ":" in line:
                k, v = line[1:].split(":", 1)
                head[" ".join(k.split())] = v.strip()
            continue
        if "|" in line:
            lat, vals = line.split("|", 1)
            vals = [float(v) for v in vals.split()]
            if lons is None or len(vals) != len(lons):
                raise ValueError("D-RAP grid: a row does not match the longitude header")
            cells += [(float(lat), lo, v) for lo, v in zip(lons, vals)]
        elif line.strip() and lons is None and "-----" not in line:
            lons = [float(v) for v in line.split()]
    if not cells or "Product Valid At" not in head:
        raise ValueError("D-RAP grid not found in the file")
    valid = datetime.strptime(head["Product Valid At"].replace(" UTC", ""), "%Y-%m-%d %H:%M").replace(tzinfo=UTC)
    return {"valid": valid, "cells": cells,
            "messages": {"xray": head.get("X-RAY Message") or None, "xray_warning": head.get("X-RAY Warning") or None,
                         "proton": head.get("Proton Message") or None, "proton_warning": head.get("Proton Warning") or None,
                         "recovery": head.get("Estimated Recovery Time") or None}}


def drap_block(txt, now):
    g = parse_drap(txt)

    def sample(rid, name, cells):
        top = max(cells, key=lambda c: c[2])
        return {"region": rid, "name": name, "mhz_max": top[2], "at": [top[0], top[1]],
                "mhz_median": round(statistics.median(c[2] for c in cells), 1), "cells": len(cells),
                "bands_at_or_below": [b[1] for b in BANDS if b[2] <= top[2]]}
    by = {}
    for lat, lon, v in g["cells"]:
        by.setdefault(region_of(lat, lon), []).append((lat, lon, v))
    regions = [sample(rid, name, by[rid]) for rid, name, _ in REGIONS if by.get(rid)]
    polar = [sample(pid, name, [c for c in g["cells"] if lo <= c[0] <= hi]) for pid, name, lo, hi in POLAR]
    top = max(g["cells"], key=lambda c: c[2])
    return {"label": DRAP_LABEL, "kind": "model", "valid": iso(g["valid"]), "stale": now - g["valid"] > DRAP_STALE,
            "quantity": "The highest frequency, in MHz, that the model computes to lose 1 dB to D-region absorption on a "
                        "vertical one-way path. A real path is oblique and crosses the layer at least twice, so its loss "
                        "is larger; lower frequencies lose more.",
            "inputs": "GOES X-ray flux (1-minute) for the sunlit side and GOES proton flux (5-minute) for the polar caps",
            "not_covered": "Auroral absorption, the loss of the higher bands when a storm lowers the usable frequency, and "
                           "sporadic E are outside the model.",
            "global_max_mhz": top[2], "global_max_at": [top[0], top[1]], "messages": g["messages"],
            "regions": regions, "polar": polar,
            "bands_note": "Bands at or below the highest: the amateur bands whose WSPR frequency is at or below the region's "
                          "highest cell value, so the model computes at least 1 dB on them somewhere in the region.",
            "grid": "2 degrees of latitude by 4 of longitude", "source": "swpc-drap"}


# ---- observed: WSPR fixed pairs
def _region_sql(lat, lon):
    parts = []
    for rid, _, boxes in REGIONS:
        cond = " OR ".join(f"({lat} >= {a} AND {lat} < {b} AND {lon} >= {c} AND {lon} < {d})" for a, b, c, d in boxes)
        parts.append(f"{cond}, '{rid}'")
    return "multiIf(" + ", ".join(parts) + ", '')"


def wspr_sql(h0):
    """One query: for the UTC hour starting at h0 and the same hour on each of the 28 days before, the counts the rule
    needs, by band and region pair. Offsets 0..14 are evaluated, each against its own 14 days before."""
    n = 2 * BASE_DAYS + 1
    t0 = int(h0.timestamp())
    ranges = " OR ".join(f"(time >= toDateTime({t0 - 86400 * k}, 'UTC') AND time < toDateTime({t0 - 86400 * k + 3600}, 'UTC'))"
                         for k in range(n))
    ks = f"range({BASE_DAYS + 1})"
    base = f"arraySlice(c, k + 2, {BASE_DAYS})"
    usual = f"(arrayCount(x -> x > 0, {base}) >= {USUAL_MIN_DAYS})"
    live = "(bitTest(txm, k) AND bitTest(rxm, k))"
    return f"""
SELECT band, txr, rxr,
  sumForEach(arrayMap(k -> toUInt32({usual}), {ks})) AS usual,
  sumForEach(arrayMap(k -> toUInt32({usual} AND c[k + 1] > 0), {ks})) AS heard,
  sumForEach(arrayMap(k -> toUInt32({usual} AND c[k + 1] = 0 AND {live}), {ks})) AS closed,
  sumForEach(arrayMap(k -> if({usual}, toUInt32(c[k + 1]), 0), {ks})) AS got,
  sumForEach(arrayMap(k -> if({usual}, arraySum({base}) / {BASE_DAYS}., 0.), {ks})) AS expected
FROM (
  SELECT band, txr, rxr, c,
    groupBitOr(m) OVER (PARTITION BY tx_sign, tx_loc) AS txm,
    groupBitOr(m) OVER (PARTITION BY rx_sign, rx_loc) AS rxm
  FROM (
    WITH toUInt8(intDiv({t0 + 3599} - toUnixTimestamp(time), 86400)) AS off
    SELECT band, tx_sign, tx_loc, rx_sign, rx_loc,
      {_region_sql('any(tx_lat)', 'any(tx_lon)')} AS txr, {_region_sql('any(rx_lat)', 'any(rx_lon)')} AS rxr,
      sumForEach(arrayMap(j -> toUInt16(j = off), range({n}))) AS c,
      groupBitOr(bitShiftLeft(toUInt32(1), off)) AS m
    FROM wspr.rx
    WHERE band IN ({', '.join(str(b[0]) for b in BANDS)}) AND ({ranges})
      AND length(tx_loc) = 6 AND length(rx_loc) = 6 AND tx_sign != rx_sign
    GROUP BY band, tx_sign, tx_loc, rx_sign, rx_loc
  )
)
WHERE txr != '' AND rxr != ''
GROUP BY band, txr, rxr
HAVING usual[1] >= {MIN_PAIRS}
ORDER BY band, txr, rxr
FORMAT JSONCompact"""


def wspr_rows(result):
    """wspr.live's answer -> published rows. Index 0 of each array is the hour read; 1..14 are the days before."""
    rows = []
    for band, txr, rxr, usual, heard, closed, got, expected in result["data"]:
        usual, heard, closed, got = ([int(v) for v in a] for a in (usual, heard, closed, got))
        expected = [float(v) for v in expected]
        if usual[0] < MIN_PAIRS:
            continue
        past = [heard[k] / usual[k] for k in range(1, BASE_DAYS + 1) if usual[k] >= MIN_PAIRS]
        past_ratio = [got[k] / expected[k] for k in range(1, BASE_DAYS + 1) if usual[k] >= MIN_PAIRS and expected[k] > 0]
        share = heard[0] / usual[0]
        row = {"band": BAND_NAME[int(band)], "mhz": int(band), "from": txr, "to": rxr,
               "pairs_usual": usual[0], "pairs_heard": heard[0], "pairs_closed": closed[0],
               "pairs_end_silent": usual[0] - heard[0] - closed[0], "share_heard": round(share, 3),
               "spot_ratio": round(got[0] / expected[0], 3) if expected[0] > 0 else None,
               "usual_share": None, "usual_low": None, "usual_high": None, "usual_spot_ratio": None, "usual_days": len(past),
               "reading": "no usual range yet"}
        if len(past) >= USUAL_MIN_DAYS:
            med = statistics.median(past)
            row.update(usual_share=round(med, 3), usual_low=round(min(past), 3), usual_high=round(max(past), 3),
                       usual_spot_ratio=round(statistics.median(past_ratio), 3) if past_ratio else None,
                       reading="below its usual range" if share < min(past) and share <= med - BELOW_MARGIN
                       else "within its usual range")
        rows.append(row)
    return rows


def wspr_hour(now):
    """The last UTC hour whose spots have had ten minutes to arrive."""
    return (now - timedelta(minutes=70)).replace(minute=0, second=0, microsecond=0)


def wspr_block(h0, getter=get):
    data = getter(WSPR_URL + "?" + urllib.parse.urlencode({"query": wspr_sql(h0)}), timeout=25)
    result = json.loads(data)
    rows = wspr_rows(result)
    if not result.get("data"):
        raise RuntimeError("wspr.live returned no rows for the hour")
    return {"label": WSPR_LABEL, "kind": "measurement", "credit": WSPR_CREDIT,
            "hour": iso(h0), "hour_end": iso(h0 + timedelta(hours=1)), "rule": RULE_WSPR, "rule_version": RULE_VERSION,
            "method": "https://noisefloor.theintelligence.company/methods.html#hf-observed",
            "regions": REGION_NAMES, "rows": rows,
            "rows_below": sum(r["reading"] == "below its usual range" for r in rows),
            "reading_note": "A share below its usual range says fewer of the usual pairs were heard. It does not say why: "
                            "absorption, a band that closed early, stations off the air and a failed upload all look the "
                            "same in this count. On one quiet day used as a test (8 Dec 2026) 7.8% of rows read below their usual "
                            "range. Spots are as reported and include some false decodes.",
            "source": "wspr-live"}


def block(now, getter=get, release_dir=None, site_dir=None, upload=False):
    """-> (the "hf" value for current.json, source entries). A part that fails is left out and its source marked stale.
    The beacon count needs release_dir, the folder its day files are kept in; without one it is not built."""
    hf = {"note": "HF radio two ways, kept apart: modelled is what NOAA's D-RAP model computes from the Sun's X-rays and "
                  "protons; observed is what receivers reported hearing. Neither is scored against the other here.",
          "modelled": {}, "observed": {}}
    src = []
    err = None
    try:
        hf["modelled"]["drap"] = drap_block(getter(DRAP_URL).decode("ascii", "replace"), now)
    except Exception as e:  # noqa: BLE001
        err = str(e)[:200]
        print(f"::warning::swx_hf: D-RAP not read: {err}")
    d = hf["modelled"].get("drap")
    src.append({"id": "swpc-drap", "publisher": "NOAA Space Weather Prediction Center (D-Region Absorption Prediction)",
                "licence": "US Government work, public domain", "credit": "NOAA Space Weather Prediction Center",
                "url": "https://www.swpc.noaa.gov/products/d-region-absorption-predictions-d-rap", "kind": "model",
                "fetched": iso(now) if d else None, "stale": not d or d["stale"], "error": err})
    err = None
    try:
        hf["observed"]["wspr"] = wspr_block(wspr_hour(now), getter)
    except Exception as e:  # noqa: BLE001
        err = str(e)[:200]
        print(f"::warning::swx_hf: WSPR counts not read: {err}")
    src.append({"id": "wspr-live", "publisher": "WSPRnet.org reporters, through wspr.live (volunteer-run)",
                "licence": "wspr.live: free for research and projects whose results are free of charge for everyone; no "
                           "commercial use", "credit": WSPR_CREDIT, "url": "https://wspr.live/", "kind": "measurement",
                "fetched": iso(now) if "wspr" in hf["observed"] else None, "stale": "wspr" not in hf["observed"], "error": err})
    if release_dir:
        import swx_beacons
        src.append(swx_beacons.attach(hf["observed"], release_dir, site_dir, now, upload))
    return hf, src


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--hour":
        h = datetime.fromisoformat(sys.argv[2]).replace(tzinfo=UTC, minute=0)
        t = time.time()
        out = wspr_block(h, lambda u, timeout=120: get(u, timeout=120))
        print(json.dumps({"hour": out["hour"], "seconds": round(time.time() - t, 1), "rows": out["rows"]}))
    else:
        print(json.dumps(block(datetime.now(UTC).replace(microsecond=0))[0], indent=1))
