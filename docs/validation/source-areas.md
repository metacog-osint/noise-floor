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

## 6. Results (17 Dec 2026)

**Too few cases to judge: the pass mark's first condition (P1) is not met, so nothing is mapped.** Only one place
gave active cases, White Sands Missile Range (New Mexico), which leaves 2 cases from 2 centres against the 20 cases
from 8 centres P1 asks for. Neither of the 2 had enough onsets for an estimate, so 0 cases were scored.

**Two corrections to the case filter, made after the first screen and before the localizer ran.**
- The first screen selected 5 non-US notices as test cases. They were warnings in the Doha, Bahrain, Nicosia and
  Budapest FIRs that GPS interference "may" occur in the FIR or near an aerodrome. Such notices name no test and no
  source, so section 2 excludes them.
- A Riga FIR warning had passed as a test because it asks crews to "exercise extreme caution".

The filter now matches section 2: a non-US notice is a case only when it names a test, an exercise (not "exercise
caution"), a trial or jammer activity. Warnings are listed, not scored. The screen was run again after each fix. The
localizer, the screen's thresholds and the pass mark didn't change. The fixes removed every non-US case the screen had
found active or near active, so they made no difference to the verdict.

**The activity screen.** Announced tests from 1 Oct 2025 to 16 Dec 2026 (non-US notices: those in the day files
from 18 Nov 2026, some in force since September):

| | US test advisories | Non-US test notices |
|---|---|---|
| Tests or notices | 218 | 39 |
| Announced test-days | 1,514 | 247 |
| Screened (published file and a comparison day) | 1,455 | 186 |
| No degraded cell-hour within 400 km | 1,305 | 163 |
| 10 or more degraded cell-hours | 59 | 0 |
| **Active** (10 or more, and 3 × the comparison) | **52**, all White Sands | **0** |
| Centres (rounded to 0.5°) with an active day | 2 | 0 |

- **Both kinds together:** 1,641 test-days were screened. On 1,468 of them no map cell within 400 km had a degraded
  hour, and 52 were active.
- **Most announced tests left no trace in the measure.** On 90% of screened US test-days and 76% of non-US ones, no
  map cell within 400 km of the centre had 20% or more of its aircraft with severe GPS error in the test's hours.
  The non-US notices are from Canada, the UK, France, Germany, Spain, Taiwan and Colombia. The
  advisories give the largest area where GPS "may not be available". They don't say that the transmitter was on, or
  strong enough to reach aircraft at cruise height.
- **No non-US test notice-day had 10 degraded cell-hours.** The UK notices place the jammers within 1 NM of a stated
  position and expect effects within 2–10 NM of it. Several French ones last 2.5 to 4.5 hours.
- **White Sands** produced 52 active days across 12 advisories. Their stated centres lie within about 110 km of each
  other, so they make 2 cases.
- 54 notices are listed and not scored: 36 warnings that interference may occur and 18 reported interference areas.
  They are in the case list, which lists every test-day with at least one degraded cell-hour; quiet test-days are
  counted above, not listed.

**The localizer on the 2 cases** (reported, not scored):

| Case | Receiver coverage | Onsets in the grid | Localizer | Event centroid | Peak cell |
|---|---|---|---|---|---|
| WSMRNM GPS 26-02, 12 Mar 2026, 03:00–06:29 UTC | medium (38 of 49 cells) | 178 | Not estimated (under 300) | 43 km | 225 km |
| WSMRNM GPS 26-47 REV 2, 15 Oct 2026, 06:00–10:59 UTC | dense (41 of 49) | 103 | Not estimated (under 300) | 78 km | 157 km |

- Both days had strong degradation in the published files (55 and 35 degraded cell-hours, against 0 on the comparison
  days). Few aircraft above 20,000 ft fell from good to bad accuracy in the windows, which are at night in New Mexico
  (9:00 PM to 12:29 AM MDT, and midnight to 4:59 AM MDT).
- The baselines' distances are shown for the record. With 0 scored cases there is nothing to compare them with.

**What would make the test possible.**
- **More non-US test notices.** The NOTAM day files begin on 18 Nov 2026. British, French, German and Canadian
  test notices give a jammer position or an area centre, and a year of them would give more centres, if enough
  reach aircraft above 20,000 ft. The same test can be run again then, unchanged.
- **A measure that sees weaker tests.** Most US tests don't raise the severe share. A screen built on position loss
  (aircraft heard by multilateration that send no GNSS position) might find more active days. It would be a new
  test, fixed in advance. The localizer would still need 300 NACp onsets, which weak tests may not give.
- **Single-site days at a known jammer** (the Baltic TDOA sites), scored at about 10 km, as `phase1.md` already
  proposes.
