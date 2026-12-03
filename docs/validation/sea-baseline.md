# Sea page: false-alarm rate in quiet US waters (3 Dec 2026)

**Code:** `tools/sea_baseline.py` (run), `tests/test_sea_baseline.py` (windowing and rate maths). **Detector:** `tools/sea_ais.py`,
rules `sea-1.0 (2026-12-02), on ais_detect ais-0.1 (2026-10-24)`, unchanged for this test. **Result file:**
`docs/validation/sea-baseline.json`, which `tools/sea_site.py` adds to the Sea page's data as `baseline`.

## Bottom line

- **On 30 Jun 2026 in US waters the Sea detector flagged 549 of 2,391,992 ship-windows: 0.23 per 1,000 (95% Wilson
  interval 0.21 to 0.25).** A ship-window is one ship heard in one 10-minute window, the unit the hourly capture
  counts.
- The 549 hits came from **101 ships** out of 25,181 heard that day (4.0 per 1,000 ships). The same ships were flagged
  in window after window.
- **They don't look like GNSS interference.** Every hit was a short jump: where the ship was and where it was shown
  were at most 6.5 km apart (median 1.6 km). Half the top reported speeds were between 28 and 35 knots. 98% of hits
  (537) were ships whose AIS ship type sets a low speed limit: fishing, towing, dredging, tugs, port tenders and
  diving vessels (15 to 25 kn class limits, so test thresholds of 25 to 38 kn). They fell mostly in US daylight: 408 of 549
  between 12:00 and 23:59 UTC (7:00 AM to 6:59 PM CDT). The likeliest cause is fast boats, such as charter fishing
  boats, crew boats and survey launches, reporting a slow ship type. A handful (6 hits) reported 80 to 99 kn, which
  points to transponder speed errors.
- **What this means on the Sea page:** in an area with 1,000 ships heard in a window, about 0.2 ship flags is noise.
  A lone ship with a jump of a few kilometres and about 30 kn is most likely a false alarm of this kind. Many ships
  shown at one place, or jumps of tens to hundreds of kilometres, are not what quiet water produces.

## Method

1. **Source.** NOAA Office for Coastal Management and BOEM MarineCadastre, "Nationwide Automatic Identification System
   Broadcast Points" for 2026 (U.S. Coast Guard shore receivers; Alaska removed). The daily file
   `ais-2026-06-30.csv.zst` (321,337,372 bytes, last modified 18 Sep 2026) came from
   https://noaaocm.blob.core.windows.net/ais/csv2/csv2026/index.html. On 3 Dec 2026 that index ran from 1 Jan to
   30 Jun 2026, so **30 Jun 2026 was the newest published day** and was used. Metadata: InPort item 80362
   (https://www.fisheries.noaa.gov/inport/item/80362).
2. **Licence.** CC0 1.0. The repository's LICENSE.md
   (https://github.com/NOAA-OCM/ocm-marinecadastre-ais-vessel-traffic/blob/main/LICENSE.md, read 3 Dec 2026) says:
   "All content is licensed under the CC0 1.0 Universal public domain dedication." Registry row `noaa-marinecadastre`.
   The raw file is kept only in `data/cache/marinecadastre/` (git-ignored) and is not published.
3. **Why this counts as quiet water.** The file covers US coastal and inland waters. GNSS interference at sea is not
   expected there on an ordinary day. A real event can't be ruled out: announced US military GPS tests are mostly
   inland and in the Southwest, and none was checked for this day. So the rate is an upper bound on the false-alarm
   rate.
4. **Windows.** The UTC day is cut into 144 windows of 10 minutes: [00:00, 00:10), [00:10, 00:20), and so on. Each
   window goes through `sea_ais.instances` on its own, as one hourly capture would. The detector sees only that
   window's positions. All 144 windows had data.
5. **What is counted.** Ships are MMSIs 200000000 to 799999999 (ship stations) with at least one valid position in the
   window, after `sea_ais.tidy` (no exact duplicates, no "not available" or 0/0 positions). The file held 10,622,482
   rows; 10,611,110 positions were left. A **hit** is a ship-window the detector reads as "GNSS interference likely".
   **Rate** = hits / ship-windows x 1,000. The interval is the 95% Wilson score interval. It treats ship-windows as
   independent, which they are not (one ship gives many hits), so the true uncertainty is wider.
6. **Ship types** come from the file's `vessel_type` column (24,815 ships had one). The rest get the detector's
   "unknown" class limit.
7. **Land test.** The run used the detector's 20 km inland test (Natural Earth 10 m land, public domain). A run
   without it gave 566 hits, 0.237 per 1,000 (95% 0.218 to 0.257).

## Results

| | |
|---|---|
| Day | 30 Jun 2026 (UTC) |
| Window | 10 minutes, 144 windows, all with data |
| Positions | 10,611,110 |
| Ships heard | 25,181 |
| Ship-windows | 2,391,992 |
| Hits | 549 |
| Ships with a hit | 101 |
| **False-alarm rate** | **0.23 per 1,000 ship-windows (95% 0.21 to 0.25)** |

Hits by class of ship (from the AIS ship type). "No trusted position" means every report in the window failed, so
there is no earlier or later position to measure the jump from:

| Class | Hits | No trusted position | Median jump (km) | Median top reported speed (kn) |
|---|---|---|---|---|
| Fishing | 295 | 128 | 1.6 | 28.7 |
| Towing | 113 | 37 | 1.6 | 29.8 |
| Dredging | 79 | 36 | 1.5 | 32.7 |
| Port tender | 19 | 8 | 2.8 | 38.8 |
| Tug | 17 | 9 | 0.9 | 30.5 |
| Diving | 14 | 5 | 2.3 | 31.6 |
| Pleasure | 5 | 4 | 1.5 | 79.8 |
| Passenger | 4 | 2 | 2.3 | 92.3 |
| Sailing | 2 | 0 | 0.5 | 40.9 |
| Tanker | 1 | 0 | 0.5 | 93.8 |

The places where ships were most often flagged were busy small-craft waters: the lower Mississippi near New Orleans,
the upper Texas coast (Galveston Bay to Sabine Pass), the Savannah River, the south-east corner of Cape Cod, San
Diego Bay and San Francisco Bay. Each hit's window, where
the ship was and where it was shown (0.1 degree), the jump, top reported speed and class of ship are in
`sea-baseline.json` (`hits_list`). No vessel identities are kept.

## What this does not show

- **One day, one country.** Other days, seasons and coasts may differ. The Baltic, Norwegian and volunteer feeds have
  different receivers and ship mixes.
- **Recall.** A false-alarm rate says nothing about how many real spoofed ships the detector misses. That was tested
  on Finnish AIS (`docs/validation/ais-baltic.md`).
- **A tuning hint, not a rule change.** Most hits come from slow ship-type limits applied to fast boats. Raising those
  limits, or requiring a longer jump, would cut this noise. Any change would need its own pre-registered test before
  the page's rules move.

## Reproduce

```
python tools/sea_baseline.py --day 2026-06-30
```

It needs `requirements.txt` plus `shapely` (for the land test; `--no-land` skips it). It downloads the 321 MB file to
`data/cache/marinecadastre/` and takes about 30 minutes on one CPU with the land test, 15 without.
