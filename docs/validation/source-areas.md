# Estimated source areas: a test against published test centres

Can Noisefloor say where GPS interference comes from, as an area with a stated uncertainty? This file fixes the method
and the pass mark before the test runs. Results are added below the line in section 6 without changing sections 1–5.

Fixed on 17 Dec 2026, before the activity screen ran and before any raw day was downloaded. Harness:
`tools/source_area_test.py`; localizer: `tools/horizon_fix.py`.

## 1. Why a new test

The radio-horizon localizer (`tools/horizon_fix.py`, `docs/validation/phase1.md` verdicts 40–44) was tested on Baltic
days against two jammer sites fixed by a TDOA network (Gattis, Cydejko & Akos, GPS Solutions 30:96, 2026). Its last
version, v3, put its top peak a mean 23.1 km from the nearest site on five held-out days, 3 of 5 within 25 km. A fixed
point between the two sites did as well every day (5 of 5, 22.9 km). Five cases at one place can't tell a localizer
from a constant guess, so this test uses many places.

## 2. Cases with a known location

Every case is a published interference test whose centre or jammer position is stated, on a day the adsb.lol archive
and Noisefloor's published hourly files cover (1 Oct 2025 – 16 Dec 2026).

| Case type | Source | How exact the location is |
|---|---|---|
| US GPS test advisories | FAA SPANS flight advisories (`data/declared/faa_gps_tests.json`, US government, public domain): centre, daily windows in UTC, radius by altitude | The test centre to 1 arc-second. The advisories don't state where the emitters stand, so a localizer that finds a real emitter some way from the centre is marked down. |
| Non-US test notices | GNSS NOTAMs from Launch's day files (release `declared-data`, 18 Nov – 16 Dec 2026): UK, France, Canada, Australia, Germany, Spain and others | UK notices give the jammer position within 1 NM. Most others give the centre of the notice area, to 1 arc-second or 1 arc-minute. Where no position is written in the text, the notice's reference point (Q line, 1 arc-minute). |
| Listed, not scored | Notices that describe a reported interference area, not a source ("reported", "unknown origin"), and the Baltic TDOA days already used in verdicts 41–44 | Areas of reports, or used before |

Windows come from the advisory's dates and times, or the NOTAM's effective times and schedule. A case is one test on one
UTC day. The case list, with each case's source, link and precision, is `source-areas-cases.csv` beside this file.

## 3. Method (fixed)

**Activity screen.** An announced test may not transmit, or not reach aircraft. The screen uses only Noisefloor's
published hourly files (`<day>.hourly.parquet`), not the localizer:
- A degraded cell-hour is an H3 res-4 cell in an hour of the case's windows with 3 or more aircraft, of which at least
  20% (and at least 2) report severe GPS error (`bad_nacp_live`).
- The event area is the degraded cell-hours within 400 km of the stated centre.
- The comparison is the same cells and hours 7 days earlier (14, 21 or 28 days when that day also had a window of the
  same test or has no file).
- A case is **active** when it has at least 10 degraded cell-hours and at least 3 × (comparison + 1).

**Selection.** One case per stated centre (rounded to 0.5°): its active day with the most degraded cell-hours. If more
than 32 centres qualify, 32 are drawn at random with seed 20261217. When other active tests' windows overlap a case's
on the same day, the truth is the nearest of their stated centres (as the Baltic test counted either site).

**Localizer, v3 unchanged.** `horizon_fix.fit` with onsets only (an aircraft's ADS-B NACp falls from 8 or better to
below 8 between consecutive positions, with the position before also good), aircraft at 20,000 ft or above, position
gaps not counted, heading-balanced weights, likelihood score, cone 60°, jammer height 30 m, reach 0.3–1.3 of the radio
horizon. Only onsets inside the case's windows count.
- **Grid:** ±3° of latitude around the event area's centroid (never the stated centre), longitude ±3°/cos(latitude);
  step 0.1° of latitude and 0.1°/cos(latitude) of longitude, so cells are about 11 km square. The one code change
  for this test: `fit` takes the longitude step as a parameter (it was fixed at 1.6 × step for 55–60°N).
- Onsets come from the grid plus 3° (scaled the same way) on every side. Fewer than 300 onsets inside the grid: **not
  estimated**.
- **Estimate:** the top peak.
- **Uncertainty radius:** the 90th percentile of how far the top peak moves over 20 bootstrap resamples of the onsets,
  and at least 25 km.

**Baselines** (from the same published data, no localizer):
- Event centroid: the mean position of the degraded cell-hours.
- Peak cell: the cell with the most degraded hours.
- Onset centroid: the mean position of the onsets in the grid (reported, not a gate).

**Error.** Great-circle distance from the estimate to the stated centre (or the nearest concurrent one).

## 4. Pass mark (fixed)

All four must hold:
- **P1, enough cases:** at least 20 estimated cases from at least 8 distinct centres. Fewer means too few to judge,
  which isn't a pass.
- **P2, error:** median error at most 40 km.
- **P3, better than the public map:** median error at most 0.75 × the median of the better baseline (event centroid or
  peak cell). The localizer is also closer than that baseline on enough cases for a one-sided sign test to give
  p ≤ 0.05 (ties dropped).
- **P4, honest radius:** the stated centre lies inside the uncertainty radius on at least 70% of estimated cases, and the
  median radius is at most 75 km.

Also reported, not gates:
- How many active cases could be estimated (coverage of the method).
- Error by case type: US land ranges, US offshore, Alaska and Hawaii, non-US notices.
- Error by receiver coverage around the centre: res-4 cells in the centre's res-2 region with 3 or more aircraft in
  some hour that day, out of 49. Dense is 40 or more, medium 20–39, sparse under 20.

## 5. What a pass or a fail means

- **Pass:** the map card, the notable places, a download and the feed may show "estimated source area, a lead, not
  attribution", as an area with the tested radius, only where the method's own conditions hold: 300 or more onsets, in
  coverage like the tested cases'. In the feed it is an observation with plain wording. Each one is a lead, never an
  attribution, as with NISAR detections.
- **Fail or too few:** nothing is mapped. The result is published here and on /validation as it stands, with what
  would fix it.

## 6. Results

Not yet run.
