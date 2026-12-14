# Sea page: false-alarm rate in quiet US waters (rerun 4 Dec 2026)

**Code:** `tools/sea_baseline.py` (run), `tests/test_sea_baseline.py` (windowing and rate maths). **Detector:** `tools/sea_ais.py`,
rules `sea-1.1 (2026-12-04, S1-S5 target screen, lone speed reports), on ais_detect ais-0.1 (2026-10-24)`. **Result
file:** `docs/validation/sea-baseline.json` (`sea-baseline/2`), which `tools/sea_site.py` adds to the Sea page's data as
`baseline`.

**What changed in the rerun (4 Dec 2026).** The first run (3 Dec, sea-1.0) passed each window straight to
`sea_ais.instances`. The rerun reads each window as the hourly job reads one feed: stale retransmissions are dropped
first (S2), the lone-report rule applies, isolated identity duplications are set aside (S4), and the outage groups
(S3) and duplications are counted. The 3 Dec figures were 549 hits, 0.23 per 1,000 (95% 0.21 to 0.25).

## Bottom line

- **On 30 Jun 2026 in US waters the Sea detector flagged 430 of 2,391,992 ship-windows: 0.18 per 1,000 (95% Wilson
  interval 0.16 to 0.20).** A ship-window is one ship heard in one 10-minute window, the unit the hourly capture
  counts.
- The 430 hits came from **83 ships** out of 25,181 heard that day. The same ships were flagged in window after window.
- **They don't look like GNSS interference.** Every hit was a short jump: at most 6.5 km between where the ship was
  and where it was shown (median 2.2 km), at a top reported speed of about 30 kn. 427 of 430 hits were ships whose AIS
  ship type sets a low speed limit: fishing, towing, dredging, tugs, port tenders and diving vessels. 329 fell between
  12:00 and 23:59 UTC (7:00 AM to 6:59 PM CDT). The likeliest cause is fast boats reporting a slow ship type.
- **Outage groups (S3): 79, all silence-only.** No ship in any group sent a "position not available" (91/181) report.
  77 of the 79 (1,205 ship-cues) fell in one window, 08:10 to 08:20 UTC, when the national feed delivered 53,884
  positions against about 68,000 to 73,000 in the windows around it while hearing about as many ships. That is a
  receiver-network dropout, not interference. The other 2 groups were single windows at 11:40 and 15:40 UTC.
- **Identity duplication (S4): none, and this day can't test it.** See "What this does not show".
- **What this means on the Sea page:** in an area with 1,000 ships heard in a window, about 0.2 ship flags is noise.
  A lone ship with a jump of a few kilometres and about 30 kn is most likely a false alarm of this kind.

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
   window is read on its own as one feed in `sea_ais.run` (S2 stale filter, instances, S3 outage groups, S4
   duplication), as one hourly capture would be. The detector sees only that
   window's positions. All 144 windows had data.
5. **What is counted.** Ships are MMSIs 200000000 to 799999999 (ship stations) with at least one valid position in the
   window, after `sea_ais.tidy` (no exact duplicates, no "not available" or 0/0 positions). The file held 10,622,482
   rows; 10,611,110 positions were left. A **hit** is a ship-window the detector reads as "GNSS interference likely".
   **Rate** = hits / ship-windows x 1,000. The interval is the 95% Wilson score interval. It treats ship-windows as
   independent, which they are not (one ship gives many hits), so the true uncertainty is wider.
6. **Ship types** come from the file's `vessel_type` column (24,815 ships had one). The rest get the detector's
   "unknown" class limit.
7. **Land test.** The run used the detector's 20 km inland test (Natural Earth 10 m land, public domain). The
   3 Dec (sea-1.0) run without it gave 566 hits, 0.237 per 1,000 (95% 0.218 to 0.257).

## Results

| | |
|---|---|
| Day | 30 Jun 2026 (UTC) |
| Window | 10 minutes, 144 windows, all with data |
| Positions | 10,611,110 |
| Ships heard | 25,181 |
| Ship-windows | 2,391,992 |
| Stale retransmissions dropped (S2) | 1,243 reports; 458,030 ship-windows with frozen slow repeats |
| Hits | 430 |
| Ships with a hit | 83 |
| **False-alarm rate** | **0.18 per 1,000 ship-windows (95% 0.16 to 0.20)** |
| Outage groups (S3) | 79 (0.033 per 1,000; 95% 0.027 to 0.041), all silence-only, 77 in one window |
| Ships with an outage cue (S3) | 8,035 ship-windows (3.4 per 1,000) |
| Isolated identity duplications (S4) | 0 |
| Each ship's median report interval | median 180 s (quartiles 74 and 181 s; 24,457 ships) |

Hits by class of ship (from the AIS ship type). "No trusted position" means every report in the window failed, so
there is no earlier or later position to measure the jump from:

| Class | Hits | No trusted position | Median jump (km) | Median top reported speed (kn) |
|---|---|---|---|---|
| Fishing | 235 | 125 | 2.3 | 30.5 |
| Towing | 91 | 36 | 2.0 | 30.4 |
| Dredging | 63 | 34 | 2.3 | 33.0 |
| Port tender | 17 | 8 | 3.4 | 38.8 |
| Tug | 13 | 7 | 1.2 | 31.2 |
| Diving | 8 | 2 | 2.7 | 31.5 |
| Passenger | 2 | 1 | 3.4 | 97.6 |
| Pleasure | 1 | 1 | | 79.8 |

On 3 Dec (sea-1.0) the places where ships were most often flagged were busy small-craft waters: the lower Mississippi near New Orleans,
the upper Texas coast (Galveston Bay to Sabine Pass), the Savannah River, the south-east corner of Cape Cod, San
Diego Bay and San Francisco Bay. Each hit's window, where
the ship was and where it was shown (0.1 degree), the jump, top reported speed and class of ship are in
`sea-baseline.json` (`hits_list`). No vessel identities are kept.

## S3 and S4 on quiet full-rate water (4 Dec 2026)

The same counting (`sea_baseline.run`: 10-minute windows, one feed at a time, sea-1.1 reading) on captures from
4 Dec 2026, leaving out water with known interference.

| | Digitraffic, outside the Gulf of Finland | BarentsWatch, outside Finnmark and eastern Troms |
|---|---|---|
| Left out | south of 61°N and east of 22°E | north of 68°N and east of 15°E |
| Collected (UTC, approximate) | 06:30 to 18:25 | 05:15 to 20:00 |
| Ships / ship-windows | 432 / 21,320 | 3,111 / 245,658 |
| Median report interval | 10 s | 71 s |
| Outage groups (S3) | 27, 1.27 per 1,000 (95% 0.87 to 1.84), all silence-only | 0 (95% upper bound 0.016 per 1,000) |
| Isolated identity duplications (S4) | 0 (95% upper bound 0.18 per 1,000) | 0 (95% upper bound 0.016 per 1,000) |
| Shared-duplication pairs (S4) | 0 | 0 |

Digitraffic outage groups with one value changed at a time:

| Change | Groups |
|---|---|
| none (OUTAGE_MIN 3, share 0.6, 10 km, gap 3 times the median and 60 s or more) | 27 |
| OUTAGE_MIN 4 / 5 | 11 / 6 |
| OUTAGE_SHARE 0.8 / 1.0 | 7 / 3 |
| OUTAGE_KM 5 | 13 |
| GAP_X 6 | 13 |
| GAP_MIN_S 180 | 1 |

- **Where.** 25 of the 27 group centres rounded to places in the Stockholm archipelago (59.3 to 59.5°N, 18.4 to
  18.9°E), the same coverage effect as in `ais-baltic.md`.
- **No GNSS sign exists in these two feeds.** None of the 1.74 million Digitraffic rows or 1.94 million BarentsWatch
  rows carried a "position not available" (91/181) or empty position. On these feeds every group is silence-only.
- **S4.** No duplications with SUB_MIN_N at 5, 10 or 20. BarentsWatch's 71 s median interval gives too few reports per
  window for sub-tracks to form often, so only the Digitraffic zero says something about S4.

**Values: kept.** No S3 or S4 threshold changes and the rules version is unchanged. Tighter S3 values cut the quiet
groups, but there is no outage case with known interference here to show what they would lose.

**Reading of `silence_only`:** a silence-only group is not counted as jamming-consistent. It needs a 91/181 report or
another independent sign. The S3 quiet-water rate above (1.27 per 1,000 ship-windows on Digitraffic) is the noise level
of silence alone. The Sea page shows no outage groups.

**Limits:** one day, two countries' feeds, and an area chosen by hand. The Digitraffic fix-failure field (UTC second 62
or 63) is tested in the next section.

## Digitraffic fix-failure flags as an S3 sign (4 Dec 2026)

Each AIS position report carries the UTC second of its fix. Values 62 (dead reckoning) and 63 (positioning system
inoperative) mean the ship had no GNSS fix. Digitraffic's live stream leaves this field out. Its REST locations call
keeps it, so the collector polls that call every 10 minutes into `fixflags.parquet`. The hourly Sea job collects with
`--rest-min 0` and keeps no fixflags, so this test used a local collection from the same day as the section above:
71 polls, 06:27 to 18:17 UTC, 69,892 rows. The S3 groups were found as above (one 10-minute window at a time, sea-1.1
reading), for each area on its own. A group's span runs from 10 minutes before its first gap to 10 minutes after its
last.

| | Quiet water (outside lat < 61°N, lon > 22°E) | Gulf of Finland (lat < 61°N, lon > 22°E) | Eastern Gulf (59 to 61°N, lon 26°E or more) |
|---|---|---|---|
| Outage groups (S3), all silence-only | 27 | 6 | 6 (the same 6) |
| Poll rows | 32,922 | 36,970 | 18,289 |
| Rows flagged 62 or 63 | 0 (95% upper bound 0.012%) | 311, 0.84% (95% 0.75 to 0.94%) | 237, 1.30% (95% 1.14 to 1.47%) |
| Ships ever flagged | 0 of 568 | 12 of 578 | 10 of 310 |
| Group members' rows in the group's span, flagged | 0 of 247 | 1 of 95 | 1 of 95 |
| Rows within 10 km of the group centre in its span, flagged | 0 of 697 | 4 of 272 (1.5%) | 4 of 272 (1.5%) |
| Groups with any flagged row (members or within 10 km) | 0 | 2 of 6 | 2 of 6 |
| Group members ever flagged during the day | 0 of 103 | 1 of 33 | 1 of 33 |

- **Where.** All 311 flagged rows were in Russian waters or inland Russia: 237 at 59.5 to 60.5°N, 27.5 to 30.5°E (the
  eastern Gulf of Finland toward St Petersburg), and 74 with reported positions near 58°N, 31 to 33°E, inland.
  294 were second 63 and 17 were second 62.
- **When.** Every one of the 71 polls had 2 to 7 flagged ships, at 13 to 37 flagged rows an hour, all day. There was
  no burst.
- **Which ships.** A few ships, most of them flagged again and again: three ships had 71, 66 and 62 flagged rows in
  the 71 polls. The median flagged ship was flagged in 21% of its rows.

**Sign: rejected for S3.** Inside the outage groups the flag rate (4 of 272 rows nearby, 1 of 95 member rows) is no
higher than the eastern Gulf's own background (1.30%), and 32 of the 33 group members were never flagged that day. The
flags come from a few ships that report no fix for hours, not from ships losing their fix together, so a flag does not
mark when a group's silence began and can't confirm a silence-only group. The S3 rules and the rules version are
unchanged, and silence-only groups still don't count as jamming-consistent.

**What the flag does show.** Quiet water had no flags in 32,922 rows, and every flag fell in the eastern Gulf of
Finland or inland Russia. An area-level count (ships reporting no fix, by area and hour) might serve as a separate
cue there. That is not tested here: one day, one feed, 12 ships.

**Collected from 7 Dec 2026.** The hourly Sea job now polls Digitraffic's REST locations during its window (`--rest-min 10`) and adds `nofix` to each window record: the poll count and, for the Gulf of Finland, its eastern part and elsewhere (the areas above), rows, rows flagged 62 or 63 (by second), ships and flagged ships. Counts only, no identities. On the 4 Dec collection it gives the table's figures exactly. The cue is to be compared with Noisefloor's ADS-B severe share for the same region once three or more days are on the release.

## What this does not show

- **S3 gaps and S4 on thinned data.** MarineCadastre's points are thinned: each ship's median report interval was
  180 s, against about 10 s in the Finnish Digitraffic feed. A ship gives about 3 reports in a window, so the S3 gap
  cue (a silence longer than 3 times the ship's median interval, inside the window) is rare, and S4's sub-tracks
  (10 reports or more) cannot form. Zero duplications and few outage cues here say nothing about S3's and S4's
  false-alarm rates on full-rate feeds. **The S3 and S4 values stay at the plan's starting values, provisional.**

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
`data/cache/marinecadastre/` (or the folder given with `--cache`) and takes about 30 to 40 minutes on one CPU with
the land test.
