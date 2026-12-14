# Jammertest 2026 against the stored cells: a negative control with no signal at altitude

Jammertest is an announced GNSS jamming and spoofing campaign at Andøya, Norway (14–18 Sep 2026), with a published
transmission plan. This compares Noisefloor's stored cells with that plan. No data was reprocessed. See also row 33
of [phase1.md](phase1.md).

**Result.** In the 13 UTC hours with a planned transmission of 50 W or more, the cells within 200 km of Bleik hold
1,010 aircraft-hours and no aircraft with severe GPS error (NACp below 8, worse than about 93 m). No anomaly or event
was flagged within 500 km on any day from 10 to 19 Sep. There are no hits and no false alarms. The organisers' notice
said regular scheduled air traffic would not be affected. The test is therefore not a positive ground truth for this
method, and says nothing about its sensitivity.

## Sources
- Transmission plan: [NPRA/jammertest-plan](https://github.com/NPRA/jammertest-plan), commit `d8e516f`, MIT licence
  (notice below).
- Campaign dates and area: jammertest.no (facts only, credited).
- Cells: release `pnt-data-2026-09` (`<day>.hourly.parquet`, `<day>.anomalies.json`), ODbL, from adsb.lol.

Jammertest 2025 (15–19 Sep 2025) is before the stored history, which starts on 1 Oct 2025.

## Method
- Plan times carry no zone and were read as CEST (UTC+2). This is an assumption. An hour is planned if any test with
  power above 0 W overlaps it.
- H3 resolution 4 cells with centres within 50 to 300 km of Bleik (69.2755 N, 15.9683 E), summed by UTC hour.
- The measure is `bad_nacp_live`: aircraft with at least half their reports in the cell-hour below NACp 8, with aircraft
  still degraded after leaving interference removed. Both the raw and live counts are shown.

## Results
Each entry is aircraft-hours, then severe-error aircraft (raw / live).

| Radius | Planned 50 W or more (13 h) | Planned under 50 W (24 h) | Test days, no plan (83 h) | Outside 10–18 Sep (504 h) |
|---|---|---|---|---|
| 50 km | 29, 0/0 | 42, 0/0 | 58, 0/0 | 438, 0/0 |
| 100 km | 333, 0/0 | 710, 0/0 | 969, 0/0 | 6,907, 0/0 |
| 200 km | 1,010, 0/0 | 1,920, 0/0 | 3,218, 0/0 | 21,357, 1/0 |
| 300 km | 1,510, 1/1 | 3,063, 0/0 | 5,369, 1/1 | 35,807, 4/2 |

The finer accuracy measure (NACp below 10, which also responds to space weather), within 200 km among capable
aircraft, was 40 of 693 (5.8%) in the high-power hours, against 260 of 7,369 (3.5%) in the same UTC hours outside
10–18 Sep. This is not treated as a detection: the 40 sit in three hours as single aircraft strung across 9–14 cells
53–257 km from Bleik, which looks like one to three aircraft passing through, and cell-hours are not independent.

## Limits
- The plan gives intended times, not proof of emission (its `status` field was not kept up to date).
- Emitters were on the ground, most far below 200 W. Antenna patterns and shielding were not checked.
- Only airborne ADS-B at 1,000 ft or more is graded, so low traffic into Andenes is left out.
- Traffic near Andøya is thin (29 aircraft-hours within 50 km in the high-power hours), so weak or brief effects could
  pass unseen. Low-altitude feeder coverage there was not checked.
- An aircraft crossing several cells is counted once in each, so aircraft-hours overstate distinct aircraft.

## Licence notice for the transmission plan
MIT License, Copyright (c) 2024 Norwegian Public Roads Administration (Statens Vegvesen). Permission is granted, free of
charge, to use, copy, modify and distribute, provided the copyright notice and permission notice are included. Full
text: [the repository's LICENSE](https://github.com/NPRA/jammertest-plan/blob/main/LICENSE). Only plan times and powers
were read; none of its files are copied here.
