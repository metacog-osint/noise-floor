# Why Noisefloor reads far above GPSJam in a few places

**Status:** done. The rules were written on 30 Dec 2026, the combination was recorded after the first set was scored, and the results of 31 Dec 2026
are at the end of this file. No cause explains any of the gaps.

## The question
Noisefloor and GPSJam (gpsjam.org) agree on most of the world. In a few places Noisefloor has a much higher share of
aircraft with severe GPS error, although both maps cover the same cells. `agreement.md` records the cause as not known.
This test compares other ways of counting aircraft and asks whether any of them closes the gap.

GPSJam is a comparison and is not ground truth. It publishes its formula, but it does not publish the accuracy value that makes
an aircraft bad, or how it counts an aircraft that reported both good and bad accuracy in a cell. This test can therefore
show that a cause fits the figures. It cannot prove how GPSJam counts, and it cannot show which map is right.

## What was known when these rules were written
All of these figures were already published. They are pooled over the cells where both maps have enough aircraft.

| Place | Days | Noisefloor | GPSJam | Ratio |
|---|---|---|---|---|
| near Pskov (`821137fffffffff`) | 441 | 75.33% | 16.47% | 4.57 |
| near St. Petersburg (`821107fffffffff`) | 360 | 90.55% | 25.74% | 3.52 |
| near Batumi (`822c27fffffffff`) | 440 | 19.13% | 5.71% | 3.35 |
| Southern Black Sea offshore Turkey (41.3 to 42.5°N, 34 to 41°E) | 30 | 30.95% | 6.66% | 4.65 |
| Caucasus (40 to 43.5°N, 41 to 49°E) | 30 | 9.90% | 4.24% | 2.33 |

The first three are H3 resolution 2 regions, from 1 Oct 2025 to 29 Dec 2026, over cells with 5 or more aircraft in both maps. The last two are
watched areas, from 30 Nov to 29 Dec 2026, over cells with 3 or more. The region near Batumi shares cells with both
watched areas, so those three places are not independent of each other.

Three causes are already settled, and this test does not repeat them:
- **Old accuracy readings.** Since 30 Dec 2026 a reading grades a report only within 60 seconds of it (`reading-age.md`).
  The ratios of the three regions were 4.53, 3.44 and 3.29 before the change and are 4.57, 3.52 and 3.35 after it. The two
  periods differ by 14 days.
- **Counting an aircraft as bad on any severe report.** That can only raise Noisefloor's share.
- **Leaving good aircraft out, as the whole cause in the three regions.** Noisefloor counted 0.59 to 1.06 of GPSJam's aircraft there,
  and its share was 3.3 to 4.5 times as high. Multiplied together, these mean that Noisefloor counted about twice as many bad aircraft as
  GPSJam, or more. Adding good aircraft would not remove them. It could still be part of the cause, so it is tested.

## Days
- **First set:** the 18th of each month from October 2025 to December 2026, 15 days.
- **Second set:** the 26th of each month from October 2025 to December 2026, 15 days.
- Both sources have a file for all 30 days. Only their presence was checked. If a day's raw archive cannot be read in
  full, the next day that can be read replaces it, and the change is recorded.
- 18 Oct 2025 was used to develop Noisefloor's method in 2025. It stays in, and the result is also given without it.
- The checks that need only the daily files use every day from 1 Oct 2025 to 29 Dec 2026 that both sources have. They are split into two
  parts, up to 31 May 2026 and from 1 Jun 2026. These parts take the role of the first and second set.

## How a gap is measured
1. The cells are fixed for each day before any other count is tried. They are the H3 resolution 4 cells of the place
   with 5 or more aircraft in both maps, by the published Noisefloor count.
2. A share is 100 × bad aircraft / aircraft, summed over those cells and over the days of the set. Noisefloor's published
   measure is `bad_live`. GPSJam's bad and good counts are used as published and never change.
3. The ratio is Noisefloor's share divided by GPSJam's.
4. A place is judged in a set when its published ratio there is 2 or more and both maps have 300 or more
   aircraft-cells. Otherwise the result for that place is "not judged".
5. The part of the gap that a count closes is 1 − |ln(its ratio)| / |ln(published ratio)|.

**Control on the calculation.** The published count is made again from the raw archive for each of the 30 days. It must
equal the published daily table in every column both have. A day that does not is left out and named.

## The causes tested
Each count changes one thing in the published measure and leaves the rest as it is, including the 60-second rule, the
half-of-reports rule and the removal of faulty avionics.

| Code | Cause | What changes |
|---|---|---|
| A1 | Accuracy threshold | Severe means NACp below 7 (185 m or worse) |
| A2 | Accuracy threshold | Severe means NACp below 5 (926 m or worse) |
| A3 | Accuracy threshold | Severe means NACp 0 (18.5 km or worse, or unknown) |
| A4 | Accuracy field | Severe means NIC below 7 |
| A5 | Accuracy field | Severe means NIC 0 |
| B1 | Aircraft with mixed reports | An aircraft is bad in a cell only when every graded report there is severe |
| C1 | Aircraft that lost position | Aircraft placed only by MLAT in the cell are added as good |
| C2 | Older transponders | ADS-B versions 0 and 1 are added, graded by any NACp the trace gives them and good if it gives none |
| C3 | Low aircraft | Reports below 1,000 ft and on the ground are added |
| C4 | Unknown accuracy | Aircraft with no reading within 60 seconds are added as good |
| C5 | All aircraft left out | C1 to C4 together, and every other position type of an aircraft with an ICAO address |
| D1 | Error kept after leaving interference | The 300 km minimum distance for removing such an aircraft is set to 0 |
| D2 | Error kept after leaving interference | An aircraft is not counted as bad in a cell if its last graded report in another cell, up to 30 minutes before, was severe |
| E1 | Altitude | Only reports at 10,000 ft or above are kept |
| F1 | Which aircraft are heard | Only cells where Noisefloor's aircraft count is 0.8 to 1.25 times GPSJam's are kept |
| F2 | Few aircraft in a cell | Only cells with 20 or more aircraft in both maps are kept |

How the counts are made, where the table leaves room for doubt:
- Positions of every kind are sampled at most once in 30 seconds, as in the published measure.
- Aircraft and reports added by C2 and C3 that carry an accuracy value go through the same tests for faulty avionics and for errors kept after
  leaving interference as all others. An aircraft that gives no version at all is treated as an older transponder.
- Aircraft added as good (C1, C4 and C5) are added to the number of aircraft only. They play no part in those tests, and an
  aircraft already left out for faulty avionics stays out.
- B1 and D2 change only the last step, the count for the cell and day.
- For D2 an aircraft can visit a cell more than once. The severe reports of a visit that began that way do not count, and the
  half-of-reports rule is applied to what is left.
- An MLAT aircraft in C1 is at 1,000 ft or above and has no other kind of position in the cell. With E1, all positions must be at 10,000 ft or above.

A1 to E1 need the raw archive. F1 and F2 need only the daily files. They change the set of cells, so GPSJam's share is
taken over the same smaller set.

Neither source says which receivers heard an aircraft, so that cause can be tested only indirectly, by C5, E1 and F1.

## Control regions
GPSJam uses one way of counting everywhere. A count that closes the gap in these places but breaks the agreement
elsewhere is not a difference between the two methods.

The control regions are the 22 of the 59 regions in the published ratio table (`/data/agreement/index.json`, to 29 Dec 2026) whose ratio was
0.8 to 1.25. They were taken by that rule and none was chosen by hand:

`820127fffffffff`, `821e57fffffffff`, `821eeffffffffff`, `821f0ffffffffff`, `821f2ffffffffff`, `821f5ffffffffff`,
`821f67fffffffff`, `821f77fffffffff`, `822c07fffffffff`, `822c47fffffffff`, `822d07fffffffff`, `822d87fffffffff`,
`823e67fffffffff`, `823e6ffffffffff`, `824217fffffffff`, `824387fffffffff`, `82438ffffffffff`, `8243b7fffffffff`,
`825347fffffffff`, `825367fffffffff`, `8264a7fffffffff`, `8264affffffffff`

- A control region is used in a set when both maps have 300 or more aircraft-cells there and GPSJam's share is 1% or more.
- A count **passes the control** in a set when at least 75% of the control regions used keep a ratio between 0.5 and 2.
- The published measure must pass the control itself, with 8 or more regions used. If it does not, no cause can be called
  supported in that set.

## Outcomes
Each cause gets one outcome for each place: the first row below that applies. The place must be judged in both sets, and both sets
must meet the condition. The control passes only when it passes in both sets.

| Outcome | Condition |
|---|---|
| **Fits the gap** | The ratio is between 0.8 and 1.25, and the control passes |
| **Fits part of the gap** | At least half of the gap closes, and the control passes |
| **Fits only these places** | At least half of the gap closes, and the control fails |
| **Not supported** | Anything else in a place that is judged |

A place is called **explained** when at least one single cause fits its gap. More than one may fit, for example when two
thresholds pick out the same aircraft. All that fit are then named, and the test does not choose between them.

**One combination.** If a place is not explained by a single cause, two causes from different letters among A to E may be combined, once.
The pair is chosen from the first set only: the one that passes the control there and has the smallest mean |ln(ratio)|
over the places not explained. The pair is recorded in this file and pushed before the second set is scored. Its
outcome comes from the second set alone and is labelled as a combination.

## Also reported, without a mark
- The ratio of bad aircraft and the ratio of all aircraft between the two maps, in each place, from the daily files.
- The number of Noisefloor's aircraft at each NACp and NIC value in each place, and by altitude band.
- The range of each ratio when days are drawn again at random 2,000 times (5th to 95th percentile, seed 20261230).
- The regions near Vaasa (`8208d7fffffffff`) and Tampere (`821127fffffffff`), where Noisefloor reads far below GPSJam. A real
  difference in method should not widen those gaps.
- Each set's result without 18 Oct 2025.

## Order of work
1. This file, the tool (`tools/gpsjam_gap.py`) and its tests reach GitHub before any of the 30 raw days is read and before any new
   comparison is calculated. Until then the tool is run only on made-up traces.
2. The tool is tried on one raw day outside both sets, 21 Dec 2026, to see that it repeats the published table. GPSJam's file is not
   read for that day.
3. The first set and the daily-file checks are scored. The combination, if one is needed, is recorded and pushed.
4. The second set is read and scored.
5. The results go into this file and `agreement.md`, and the times go into the table on the Validation page.

The raw days run in a manual GitHub Actions workflow, `gpsjam-gap`. Its files hold counts only, with no aircraft addresses. GPSJam's cell values
are not published. Only statistics about the comparison are.

## What will not change
- No published measure, threshold or file changes as a result of this test. A better match with GPSJam is not a reason to
  change Noisefloor's count.
- The rules above do not change after the first set is read. If one turns out to be wrong, its result stays, and any new rule is
  added below as a separate, dated test.
- The site keeps saying that the cause is not known for every place that is not explained. For an explained place it may say that the gap
  fits the cause named, and that GPSJam does not publish its own rule.

## Limits
- Sixteen counts are tried on five places, so some may fit by chance. The second set and the control regions guard against that,
  but they do not remove the risk.
- The two maps hear aircraft through different receivers. A gap that comes from which aircraft are heard may show up only as
  "not supported" for every cause here.
- The cells are pooled over whole days, so a cause that acts for an hour or two may be hidden.

## The combination, recorded before the second set was read (31 Dec 2026)
No single cause fits the gap in any of the five places in the first set, so no place can be explained by a single cause. The
combination is therefore chosen for all five.

- **The combination is A3 with C5.** Severe means NACp 0, and every aircraft that the published measure leaves out is added.
- Of the 70 pairs, it is the one that passes the control in the first set and has the smallest mean |ln(ratio)| over the
  five places (1.02). It keeps 20 of the 21 control regions used.
- Its ratios in the first set are 1.83 near Pskov, 3.02 near St. Petersburg, 2.49 near Batumi, 5.06 offshore Turkey and 2.36
  in the Caucasus.
- Three days of the first set are left out by the control on the calculation: 18 Jan, 18 Apr and 18 Oct 2026. The full table
  for each day was repeated exactly, but this tool's own count differs from it by one bad aircraft in one cell or in two.

## Results (31 Dec 2026)
**None of the sixteen causes explains the gap in any of the five places.** The cause is still not known. The combination closes about
half of the gap near Pskov and little of it in the other four places.

### Days and control on the calculation
- All 30 raw days were read, and none was replaced. The full daily table was repeated exactly on all 30.
- This tool's own count of the published measure differs from that table on three days of the first set (18 Jan, 18 Apr and 18 Oct
  2026). The difference is a single bad aircraft in each of two cells on 18 Jan and in one cell on each of the other days. The rules leave those days out, so the first set has 12 days and the second has 15.
  Why the two counts differ there was not looked into. With the three days put back, every outcome is the same.
- Every outcome is also the same without 18 Oct 2025.
- The published measure passes the control in both sets. All 21 control regions used keep a ratio between 0.5 and 2.
- Both sources had a file for 453 of the 455 days of the daily-file checks. 15 Apr and 6 May 2026 are missing.

### The gaps in the two sets
| Place | Noisefloor | GPSJam | Ratio (5th to 95th percentile) | Bad aircraft, ratio | All aircraft, ratio |
|---|---|---|---|---|---|
| Pskov | 73.8%, 76.5% | 17.3%, 17.6% | 4.27 (3.37 to 5.37), 4.35 (3.73 to 5.00) | 3.52, 3.53 | 0.82, 0.81 |
| St. Petersburg | 90.2%, 92.1% | 26.9%, 26.1% | 3.35 (3.00 to 3.74), 3.54 (3.02 to 4.24) | 1.83, 2.22 | 0.55, 0.63 |
| Batumi | 20.1%, 18.8% | 6.4%, 5.3% | 3.12 (2.83 to 3.50), 3.53 (2.92 to 4.46) | 3.12, 3.75 | 1.00, 1.06 |
| Offshore Turkey | 53.2%, 45.6% | 8.6%, 10.1% | 6.16 (5.22 to 7.55), 4.54 (3.78 to 6.14) | 6.35, 5.01 | 1.03, 1.10 |
| Caucasus | 19.1%, 17.4% | 6.3%, 6.0% | 3.02 (2.59 to 3.43), 2.90 (2.54 to 3.48) | 2.42, 2.21 | 0.80, 0.76 |

Each cell gives the first set and then the second. The last two columns divide Noisefloor's number by GPSJam's. All five places were judged in both sets.

### Each cause from the raw archive
The table gives the ratio in the first set and then in the second. A ratio of 0.80 to 1.25 in both would fit the gap. The last column is the number of the
21 control regions that keep a ratio between 0.5 and 2, where 16 or more passes.

| Count | Pskov | St. Petersburg | Batumi | Offshore Turkey | Caucasus | Control |
|---|---|---|---|---|---|---|
| Published | 4.27, 4.35 | 3.35, 3.54 | 3.12, 3.53 | 6.16, 4.54 | 3.02, 2.90 | 21, 21 |
| A1 | 4.01, 4.02 | 3.30, 3.51 | 2.90, 3.29 | 5.96, 4.37 | 2.82, 2.70 | 20, 21 |
| A2 | 3.61, 3.41 | 3.26, 3.47 | 2.67, 3.06 | 5.72, 4.21 | 2.60, 2.56 | 20, 21 |
| A3 | 3.60, 3.32 | 3.24, 3.45 | 2.50, 2.90 | 5.22, 3.93 | 2.46, 2.45 | 19, 21 |
| A4 | 4.59, 4.63 | 3.60, 3.74 | 3.98, 4.51 | 6.94, 5.34 | 3.86, 3.72 | 20, 21 |
| A5 | 3.81, 3.52 | 3.37, 3.60 | 2.80, 3.26 | 5.55, 4.30 | 2.75, 2.74 | 21, 21 |
| B1 | 4.11, 4.14 | 3.17, 3.37 | 2.63, 3.02 | 5.80, 4.20 | 2.56, 2.48 | 20, 20 |
| C1 | 2.16, 2.41 | 3.31, 3.46 | 3.12, 3.53 | 6.16, 4.54 | 3.02, 2.90 | 21, 21 |
| C2 | 4.29, 4.37 | 3.39, 3.55 | 3.26, 3.71 | 6.32, 4.68 | 3.17, 3.06 | 20, 21 |
| C3 | 4.26, 4.36 | 3.16, 3.38 | 3.12, 3.55 | 6.16, 4.55 | 3.02, 2.90 | 21, 21 |
| C4 | 4.24, 4.32 | 3.31, 3.48 | 3.05, 3.45 | 5.89, 4.35 | 2.91, 2.78 | 21, 21 |
| C5 | 2.17, 2.42 | 3.11, 3.22 | 3.17, 3.62 | 6.02, 4.47 | 3.01, 2.92 | 21, 20 |
| D1 | 4.26, 4.35 | 3.34, 3.54 | 2.79, 3.16 | 5.97, 4.36 | 2.75, 2.63 | 21, 21 |
| D2 | 0.35, 0.40 | 0.74, 0.70 | 0.85, 0.88 | 1.38, 0.93 | 0.90, 0.87 | 4, 3 |
| E1 | 4.35, 4.43 | 3.41, 3.62 | 3.19, 3.59 | 6.14, 4.54 | 3.10, 2.99 | 20, 21 |

- **D2 fits only these places** near St. Petersburg, near Batumi, offshore Turkey and in the Caucasus. It closes at least half of the gap there, but it fails
  the control in both sets: only 4 and then 3 of the 21 control regions keep their match. If GPSJam counted this way, the two maps
  would disagree in most of the control regions.
- **Every other cause is not supported in all five places**, and so is D2 near Pskov.

### Causes from the daily files
The two parts run to 31 May 2026 and from 1 Jun 2026.

| Count | Pskov | St. Petersburg | Batumi | Offshore Turkey | Caucasus | Control |
|---|---|---|---|---|---|---|
| Published | 5.09, 3.57 | 3.48, 3.34 | 4.42, 2.87 | 4.82, 5.64 | 4.26, 2.40 | 19 of 20, 21 of 21 |
| F1 | 9.67, 8.93 | 6.62, 8.09 | 4.77, 2.91 | 6.40, 6.96 | 4.61, 2.64 | 12 of 13, 20 of 21 |
| F2 | 1.88, 1.35 | 2.05, 1.91 | 4.29, 2.71 | 3.83, 4.61 | 4.22, 2.10 | 19 of 19, 21 of 21 |

- **F2 fits part of the gap near Pskov.** In cells with 20 or more aircraft in both maps the ratio is 1.88 and then 1.35. It is not supported in the other four places.
- **F1 is not supported anywhere.** The gap is as wide or wider in the cells where both maps hear about the same number of aircraft.

### The combination, scored on the second set alone
| Place | Ratio with A3 and C5 | Part of the gap closed | Outcome, as a combination |
|---|---|---|---|
| Pskov | 1.85 | 58% | Fits part of the gap |
| St. Petersburg | 3.14 | 10% | Not supported |
| Batumi | 2.88 | 16% | Not supported |
| Offshore Turkey | 3.81 | 12% | Not supported |
| Caucasus | 2.38 | 19% | Not supported |

It passes the control, with 19 of 21 regions kept.

### Findings by cause
- **The threshold makes little difference.** Most aircraft with severe error in these places report NACp 0, the worst value there is, so even the strictest threshold
  (A3) leaves the ratio at 2.4 or more.
- **Aircraft that lost position matter near Pskov.** Adding them as good (C1) closes 47% and then 40% of the gap there, just short of the half needed. It
  changes little in the other four places.
- **Mixed reports matter little.** Counting an aircraft as bad only when every report is severe (B1) closes 15% of the gap or less.
- **Altitude, low aircraft, older transponders and unknown accuracy (E1, C3, C2, C4)** close 5% of the gap or less in every place.
- **Error kept after leaving interference (D1)** closes 10% or less when the distance rule is removed.

### Reported without a mark
Commonest accuracy values, as a share of Noisefloor's aircraft-cells in the fixed cells, over the 27 days of both sets:

| Place | Aircraft-cells | NACp 0 | NACp 1 to 7 | NACp 8 or more | NIC 0 | Severe below 10,000 ft | 10,000 to 25,000 ft | Above 25,000 ft |
|---|---|---|---|---|---|---|---|---|
| Pskov | 4,801 | 59.8% | 15.1% | 25.1% | 63.7% | 11% of 95 | 21% of 264 | 81% of 4,442 |
| St. Petersburg | 3,382 | 88.6% | 2.2% | 9.2% | 93.3% | 68% of 303 | 69% of 186 | 95% of 2,893 |
| Batumi | 56,146 | 16.5% | 3.5% | 80.0% | 18.5% | 5% of 1,433 | 6% of 1,288 | 21% of 53,425 |
| Offshore Turkey | 7,464 | 41.5% | 6.7% | 51.7% | 44.8% | 31% of 13 | 12% of 229 | 50% of 7,222 |
| Caucasus | 51,659 | 15.8% | 3.0% | 81.1% | 17.8% | 4% of 2,166 | 5% of 1,430 | 21% of 48,063 |

Where Noisefloor reads far below GPSJam, the published ratio is 0.25, 0.19 near Vaasa and 0.42, 0.35 near Tampere. No count tested here
brings both near 1. A4 comes nearest (0.57, 0.54 near Vaasa and 0.85, 0.80 near Tampere), and it widens the gap in all five places above.

### Looked at afterwards
This was not in the rules and has no outcome. Since NACp 0 is the commonest value, it was asked whether GPSJam might leave out the
aircraft that mostly report it, for example by reading 0 as "unknown". The ratio near St. Petersburg would then be 0.69 and 0.74, and near Batumi 0.73 and 0.72. But
only 1 and then 2 of the 21 control regions would keep their match, so this does not explain the gaps either.

### What is left
GPSJam reads other networks of receivers (airplanes.live and ADS-B Exchange). Neither source says which receivers heard an aircraft, so the test could not settle whether the two maps hear different
aircraft in these places. The published measure stays as it is, and the site keeps saying that the cause is not known.
