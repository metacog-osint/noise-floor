# How old an accuracy reading may be

**Status:** tested on ten days, 24 Dec 2026. The control and marks A and B passed. Mark C failed.
The published tables use this rule from 30 Dec 2026 (method version 1.6), and every day from 1 Oct 2025 was made again with it. The
count of aircraft with unknown accuracy is shown beside the severe share, because of the failed mark. The earlier files are in the
releases `superseded` and `superseded-pnt-YYYY-MM`.
The plan and the marks below were written before the ten days were run.

## The question
About one trace point in four carries NACp and NIC. Between those points `pipeline/pnt_daily.py` kept the last value,
with no time limit. After a break in an aircraft's track, an old value could grade a report in a cell the aircraft reached
much later.

Two days, 16 and 19 Dec 2026, were measured first. Each severe reading (NACp < 8) was compared with the
aircraft's next reading, if that came within 60 seconds. The next reading was also severe 86% of the time for readings
up to a minute old, 64% for those 1 to 5 minutes old, and 33% for those over 30 minutes old. Readings over a minute old graded 1.9% of reports.

## The rule under test
The two rules are named `carried` (the last value, however old) and `near` (this one). `--reading` picks one, and
`--other-out` also writes the set under the other rule from the same read.

1. The kept reports are the same in both sets, so the positions and the aircraft heard don't change.
2. A report is graded by the last NACp and NIC if each is at most 60 seconds old. Otherwise it is graded by the aircraft's
   next one, if that comes within 60 seconds. NACp and NIC are looked up separately, and both are needed.
3. If neither is close enough, the report's accuracy is unknown. An aircraft whose reports in a cell are all unknown is
   left out of `aircraft` there, and counted in `<day>.unknown.parquet`.

An old reading says nothing reliable about accuracy, but the position beside it is still a real, current position. The
unknown count keeps that information. It also shows where a severe share rests on fewer aircraft than were heard.

## The test
Ten days, fixed in advance: 8 Nov 2025, 8 Jan, 8 Mar (among the busiest), 7 May (about 6 hours of data), 11 Jun (the
quietest since 10 May by cells at jamming scale), 8 Aug, 12 Oct, 20 Nov (a major event in central Europe), 8 Dec and
21 Dec 2026. Neither of the two days measured first is among them.

| Mark | Passes when |
|---|---|
| Control | The main set equals the published daily table, in every column both have, on all ten days |
| A. Old readings are worse | Severe readings 1 to 5 minutes old are confirmed at least 10 points less often than those up to a minute old, on at least 9 days |
| B. The next reading is better | The first reading after a break of over 60 seconds is the truth. The next reading's severe calls are right at least 10 points more often than the old reading's, on at least 9 days. The next reading also misses fewer severe ones on those days |
| C. Little becomes unknown | At most 2% of aircraft-cells are unknown worldwide, and at most 10% in each daily-trend area with 50 or more, on at least 9 days |

The change in cells and regions at jamming scale, and in the severe share by area, is reported without a mark.

Run it with the `reading-age` workflow, or `python tools/reading_age_test.py day <day>` and then `score`.

## Results

| Mark | Days passed | Outcome |
|---|---|---|
| Control | 10 of 10 | Passed. The main set equals the published daily table on every day |
| A. Old readings are worse | 10 of 10 | Passed. Severe readings 1 to 5 minutes old were confirmed 17.8 to 30.7 points less often than those up to a minute old |
| B. The next reading is better | 10 of 10 | Passed. Its severe calls were right 23.3 to 35.5 points more often than the old reading's, and it missed fewer severe ones on every day |
| C. Little becomes unknown | 4 of 10 | **Failed.** The worldwide part held on every day (at most 1.68%). One area passed 10% on each of the other six days |

The areas over 10% on those six days:

| Day | Area | Aircraft-cells heard | Accuracy unknown | Severe share, carried reading | Severe share, new rule |
|---|---|---|---|---|---|
| 8 Jan 2026 | Kaliningrad and approaches | 574 | 12.2% | 52.0% | 57.1% |
| 8 Mar 2026 | Kaliningrad and approaches | 391 | 13.6% | 37.1% | 39.9% |
| 11 Jun 2026 | Western Black Sea coast | 961 | 18.8% | 7.2% | 6.8% |
| 20 Nov 2026 | Southern Black Sea offshore Turkey | 316 | 12.3% | 25.6% | 27.6% |
| 8 Dec 2026 | Southern Black Sea offshore Turkey | 324 | 13.9% | 31.8% | 32.1% |
| 21 Dec 2026 | Southern Black Sea offshore Turkey | 399 | 15.5% | 35.9% | 39.4% |

In these areas the severe share rests on noticeably fewer aircraft than were heard, so the unknown count belongs beside the share.

What the new rule changes, reported without a mark:

| Day | Cells judged | Cells at jamming scale | Leave / join | Regions at jamming scale | Severe share, world | Unknown |
|---|---|---|---|---|---|---|
| 8 Nov 2025 | 27,763 → 27,255 | 255 → 246 | 23 / 14 | 28 → 25 | 0.330% → 0.330% | 0.82% |
| 8 Jan 2026 | 27,787 → 27,318 | 429 → 421 | 34 / 26 | 35 → 30 | 0.434% → 0.429% | 0.80% |
| 8 Mar 2026 | 27,545 → 27,080 | 511 → 496 | 42 / 27 | 39 → 37 | 0.458% → 0.453% | 0.65% |
| 7 May 2026 | 22,871 → 22,558 | 191 → 190 | 9 / 8 | 24 → 23 | 0.264% → 0.262% | 0.69% |
| 11 Jun 2026 | 12,161 → 11,913 | 121 → 127 | 9 / 15 | 13 → 13 | 0.296% → 0.314% | 1.68% |
| 8 Aug 2026 | 31,015 → 30,437 | 313 → 306 | 21 / 14 | 25 → 26 | 0.358% → 0.361% | 0.84% |
| 12 Oct 2026 | 31,338 → 30,806 | 239 → 242 | 22 / 25 | 28 → 27 | 0.326% → 0.326% | 0.72% |
| 20 Nov 2026 | 32,385 → 31,809 | 247 → 244 | 29 / 26 | 27 → 26 | 0.411% → 0.411% | 0.76% |
| 8 Dec 2026 | 31,644 → 31,114 | 322 → 295 | 37 / 10 | 33 → 31 | 0.384% → 0.378% | 0.79% |
| 21 Dec 2026 | 32,060 → 31,547 | 231 → 222 | 27 / 18 | 25 → 25 | 0.324% → 0.319% | 0.71% |

Over the ten days the new rule judges 1.7% fewer cells and puts 2.4% fewer cells and 5.1% fewer regions at jamming scale. The largest move in one area's severe share is 5.1 points (Kaliningrad and approaches, 8 Jan 2026).

**What this test does not show.** The next reading is not perfect truth, because the aircraft moves before it is sent. An old reading can be checked only when a new one follows within 60 seconds. 11 Jun has fewer than half the cells of most other days, and 7 May covers about 6 hours.

## Every day, before and after

All 454 days from 1 Oct 2025 to 29 Dec 2026 were made again (6 May 2026 has no archive). The earlier rule, run on the same raw
data, gives the earlier published table on every day except 30 Apr and 4 May 2026.

| All days added up | Earlier files | New files |
|---|---|---|
| Cells at jamming scale | 131,446 | 129,259 |
| Regions at jamming scale | 12,341 | 12,268 |
| Major events | 1,133 | 1,158 |
| Notable events | 5,799 | 5,833 |

- **World severe share.** It moves by a median of -0.3% of its value. On the 451 days where only the rule changed, the range is
  -3.4% (6 Aug 2026) to +6.2% (11 Jun 2026), and 412 of those days move by 2% or less.
- **Unknown accuracy.** The median day has 0.75% of aircraft-cells unknown, and the highest has 1.68% (11 Jun 2026).
- **Major events.** Their number changes on 201 days. On 181 of those the baseline days are the same, and events change tier because
  the limits are hard: about a third of the earlier major events on such days were within 5 points of the 25-point limit.
- **30 Apr and 4 May 2026** were first published from a read that stopped at a damaged part of the archive. The new files hold
  50,699 aircraft instead of 23,324, and 50,326 instead of 41,078. Their spoofing files were made again too. The world share of
  30 Apr falls by 9.8%.
- **Days with other baseline days.** 9 to 22 Oct 2025, 11 and 12 Nov 2025, 1 to 14 Jan 2026 and 22 Sep 2026 were first published
  before all the days they are compared with existed. They now use the nearest days before them, up to 14, so their events change for that reason as
  well. 9 to 13 Oct 2025 and 22 Sep 2026 had no event list before and have one now. The three major events of 12 Nov 2025 are gone.
