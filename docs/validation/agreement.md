# Outside agreement: Noisefloor against GPSJam, by region and day

Noisefloor's jamming readings had no published outside check. This file scores them against GPSJam
(gpsjam.org), the longest-running public daily map of the same measure, on every UTC day both cover since
1 October 2025. Tool: `tools/agreement.py`. Results are written below word for word as they came out, including what
failed.

## Terms of the comparison source

- **GPSJam** (gpsjam.org, created by John Wiseman in July 2022). Its FAQ and About pages (read 16 Dec 2026) state no
  licence and no terms of use for the site or its daily files, and ask for no credit. The About page says the map
  "uses data provided by airplanes.live and ADS-B Exchange". Noisefloor's source registry (row `gpsjam`) keeps it
  as a validation comparison only: it is never an input to any published map, file or event.
- What is published here is statistics about the comparison (counts of agreeing and disagreeing region-days,
  rates, pooled shares and their ratio by region and month), never GPSJam's own cell values or a copy of its map.
  Credit is given on every file and page that carries them: "Comparison: GPSJam (gpsjam.org, John Wiseman), built
  from airplanes.live and ADS-B Exchange data."
- **Stanford GPS Lab's RFI data** (rfi.stanford.edu) is a third check, scored once for November 2026 (below). Its
  data is CC BY-NC 4.0 with the credit "Source: Stanford GPS Lab, rfi.stanford.edu." Its Resources page was read on
  29 Dec 2026. Only statistics about the comparison are published, and it feeds no map, measure or event.

## In plain words

Both maps are built from aircraft broadcasts (ADS-B), but from different networks of receivers: Noisefloor from
adsb.lol, GPSJam from airplanes.live and ADS-B Exchange. The world is split into regions of about 87,000 km² (H3
resolution 2) made of map cells of about 1,770 km² (H3 resolution 4). A cell with 5 or more aircraft is high when more
than about 1 in 10 of them had severe GPS error. A region is at jamming scale on a day when 3 or more of its cells are
high.

**Why the match fell from August 2026.** Neither map changed how it measures. The interference changed. The strong
interference over the Gulf and Israel from March to July 2026 weakened from August. New weak areas appeared in eastern
Hungary, near Kraków and in Turkey, and GPSJam had parts of Finland at jamming scale on more days. Strong events (10 or
more high cells in a GPSJam region) are matched as often as before. The fall is in weak and moderate events. In weak,
patchy interference GPSJam counts more aircraft as bad than Noisefloor does, because Noisefloor counts an aircraft only
when half its reports in a cell are bad. A smaller part comes from places where adsb.lol sees too few aircraft (near
Khulna and Yerevan). Where GPS interference is weak or patchy, Noisefloor's jamming-scale regions are a conservative
reading. Switching to the any-report count because it agrees better with GPSJam would tune Noisefloor to GPSJam, and
that count reads high in busy airspace, so the published measure stays as it is. The tests behind this are in
"Why the hit rate fell from August 2026" below.

## Pre-registered rules (written 16 Dec 2026, before the tool was run on the full set)

**When GitHub received them (added 28 Dec 2026).** The rules were committed at 03:02 UTC on 17 Dec 2026 and the results at 03:38 UTC,
by the commits' own times (the evening of 16 Dec in US Central time). They were pushed together, at 03:42 UTC, so GitHub holds no
separate record that the rules came first.

What was already known when these rules were written: the November 2026 comparisons in `bad-any.md` and
`coverage-flag.md` (high-cell counts by named box, 2-15 Nov 2026), which showed Noisefloor reading below GPSJam where
adsb.lol has few feeders and above it in the Baltic and Myanmar. Before the full run the tool was run only on the
synthetic cases in `tests/test_agreement.py` and on two days (1 Oct 2025 and 10 Dec 2026) to check that the files
parse.

**Inputs.** Noisefloor: `<day>.map.json` from the `pnt-data-YYYY-MM` releases, column `bad_live` (the published
measure), with `bad_any` as a second reading reported beside it but never scored for the pass marks. GPSJam:
`gpsjam.org/data/<day>-h3_4.csv` (`count_good_aircraft`, `count_bad_aircraft`). Days: every UTC day from 1 October
2025 on where both files exist. A day missing from either source is left out and counted as such.

**Cell (H3 res-4) level.** The same rule on both sides, the one Noisefloor's map colours by: score
= 100 × max(bad − 1, 0) / aircraft, for cells with 5 or more aircraft. Level: low under 2, medium 2 to under 10,
high 10 or more (GPSJam's map colours low 0-2%, medium 2-10%, high over 10%; the one difference is a cell scoring
exactly 10, applied the same way on both sides).

**Region (H3 res-2) and day.**
- A source *covers* a region on a day when 10 or more of its res-4 cells have 3 or more aircraft in that source
  (Noisefloor's coverage rule, `<day>.coverage.json`, applied to both).
- A region-day is *scored* when both sources cover it.
- A source *detects* a region-day when 3 or more of its res-4 cells are high: the board's "jamming scale" rule
  (`tools/board.py`, `jam_regions`).
- Counts over scored region-days: both detect (hits), Noisefloor only (false alarms against GPSJam), GPSJam only
  (misses), neither.
- **Hit rate** = hits / (hits + misses): of the region-days GPSJam has at jamming scale, the share Noisefloor also has.
- **False-alarm ratio** = false alarms / (hits + false alarms): of Noisefloor's region-days at jamming scale, the
  share GPSJam does not have.
- **False-alarm rate** = false alarms / (false alarms + neither): of the region-days GPSJam does not have at jamming
  scale, the share Noisefloor does.
- Reported apart, never in the rates: region-days GPSJam detects where Noisefloor does not cover the region
  (coverage misses), and the reverse.

**Agreement on the level.** Over res-4 cell-days with 5 or more aircraft in both sources: the share at the same
level (low, medium, high), the share at opposite ends (one low, the other high), and Cohen's kappa with linear
weights.

**Ratio of severe shares by region.** Per res-2 region, pooled over its scored days, over the res-4 cells with 5 or
more aircraft in both sources (shared cells, so feeder coverage does not enter): severe share = 100 × Σ bad /
Σ aircraft, for each source; ratio = Noisefloor / GPSJam. Listed for regions with 30 or more scored days and a
GPSJam pooled share of 2% or more. "Disagree most" = the ten listed regions with the largest |ln ratio|.

**Explanations, tested in this order for each region that disagrees most; every one that holds is given:**
1. *Feeder coverage*: Noisefloor covers under half as many cells (3+ aircraft) as GPSJam in the region, summed over
   its days, or the region is scored on under half the days GPSJam covers it.
2. *Fewer aircraft per cell*: in shared cells, Noisefloor's aircraft total is under half of GPSJam's.
3. *Method, the 50% rule*: the `bad_any` ratio is within 0.8-1.25 while the `bad_live` ratio is outside it.
   Noisefloor counts an aircraft as bad in a cell only when half or more of its reports there are; GPSJam counts any
   aircraft that "reported bad navigation accuracy".
4. Altitude and aircraft mix cannot be tested from these files: neither source's daily file carries altitude or
   aircraft type. They are named as untested, not as a cause.
5. Otherwise: "not known".

**Pass marks (worldwide, all scored region-days, `bad_live`).** Hit rate 0.70 or more; false-alarm ratio 0.30 or
less; linearly weighted kappa on cell levels 0.40 or more. Each is reported as pass or fail, as it comes out.

**Not changed after the run.** If a rule above turns out wrong, the result under it stays here and any new rule is
added below as a separate, dated test.

### Two clarifications before the full run (16 Dec 2026)

A trial run on the 291 days downloaded at the time (its figures were seen) exposed two things the rules did not say.
Neither changes a rule, a threshold or a pass mark.
- `bad_any` exists only in map files from 2 Nov 2026 on. Every `bad_any` figure, and the 50% rule test (explanation
  3), uses only those days, with both Noisefloor columns and GPSJam taken over the same days.
- A pass mark is judged on the unrounded value; the published value is rounded to three places. (The trial's hit
  rate rounded to exactly 0.70.)

GPSJam serves some daily files gzip-compressed; the tool reads both forms.

## Results (full run, 16 Dec 2026)

**Scored again on 30 Dec 2026.** These results rest on the readings published until then. All days were calculated again with
accuracy readings from within 60 seconds only (`reading-age.md`) and scored again on the same rules. From 1 Oct 2025 to 29 Dec 2026:

| Measure | Earlier readings | New readings |
|---|---|---|
| Hit rate | 0.720 | 0.726 |
| False-alarm ratio | 0.165 | 0.160 |
| Weighted kappa | 0.569 | 0.577 |
| Hit rate with coverage misses counted | 0.353 | 0.350 |

**Days.** 1 Oct 2025 to 15 Dec 2026: 438 days scored. Three left out: 31 Dec 2025 and 6 May 2026 (no Noisefloor
file at the time; adsb.lol has no archive for 6 May 2026, and 31 Dec 2025 was published on 28 Dec 2026) and 15 Apr 2026 (GPSJam's file is empty).

**Region-days.** 296,444 scored (both sources cover the region). Hits 8,136; false alarms 1,586; misses 3,097;
neither 283,625. Apart from these, 11,780 region-days that GPSJam has at jamming scale fall where Noisefloor does
not cover the region, and 828 that Noisefloor has at jamming scale fall where GPSJam does not.

| Measure | Result | Mark | Outcome |
|---|---|---|---|
| Hit rate (of GPSJam's scored region-days at jamming scale, the share Noisefloor also has) | 0.724 | 0.70 or more | Pass |
| False-alarm ratio (of Noisefloor's, the share GPSJam does not have) | 0.163 | 0.30 or less | Pass |
| Linearly weighted kappa, cell levels (9,698,790 cell-days with 5+ aircraft in both) | 0.569 | 0.40 or more | Pass |

Also measured, no mark: false-alarm rate 0.0056; cells at the same level 97.2%, at opposite ends (one low, the other
high) 0.59%. Pooled severe share on shared cells: Noisefloor 0.327%, GPSJam 0.316%, ratio 1.03.

**What failed or is weak.**
- **Coverage.** GPSJam's region-days at jamming scale that Noisefloor cannot score (11,780) outnumber the ones it
  can (11,233). Counting them as misses, the hit rate is 0.354. The rates above describe only the airspace that
  adsb.lol's feeders cover.
- **The hit rate has been under its mark in every month since August 2026:** 0.649, 0.617, 0.676, 0.654 and 0.623
  (August to 15 December), against 0.729 to 0.829 from October 2025 to July 2026. Over the last 30 scored days
  (16 Nov to 15 Dec 2026) it is 0.628. Not explained; no cause was tested.
- **`bad_any`** (45 days whose map carries it): hit rate 0.883, false-alarm ratio 0.288, false-alarm rate 0.0157. It
  finds more of GPSJam's region-days but nearly doubles the false-alarm ratio, and its pooled share on shared cells
  is 2.05 times GPSJam's (`bad_live` 0.92 on the same days).

| Month | Days | Hits | Misses | False alarms | Not covered | Hit rate | False-alarm ratio | Kappa | Share ratio |
|---|---|---|---|---|---|---|---|---|---|
| Oct 2025 | 31 | 409 | 114 | 134 | 964 | 0.782 | 0.247 | 0.512 | 1.30 |
| Nov 2025 | 30 | 371 | 108 | 120 | 881 | 0.775 | 0.244 | 0.484 | 1.28 |
| Dec 2025 | 30 | 401 | 149 | 145 | 937 | 0.729 | 0.266 | 0.486 | 1.46 |
| Jan 2026 | 31 | 528 | 149 | 106 | 1,022 | 0.780 | 0.167 | 0.541 | 1.29 |
| Feb 2026 | 28 | 464 | 125 | 72 | 837 | 0.788 | 0.134 | 0.555 | 1.21 |
| Mar 2026 | 31 | 785 | 162 | 124 | 781 | 0.829 | 0.136 | 0.601 | 1.15 |
| Apr 2026 | 29 | 636 | 209 | 106 | 663 | 0.753 | 0.143 | 0.577 | 0.97 |
| May 2026 | 30 | 669 | 208 | 95 | 745 | 0.763 | 0.124 | 0.610 | 1.04 |
| Jun 2026 | 30 | 648 | 225 | 81 | 669 | 0.742 | 0.111 | 0.606 | 0.96 |
| Jul 2026 | 31 | 659 | 245 | 101 | 869 | 0.729 | 0.133 | 0.603 | 0.96 |
| Aug 2026 | 31 | 563 | 305 | 92 | 786 | 0.649 | 0.140 | 0.572 | 0.86 |
| Sep 2026 | 30 | 506 | 314 | 85 | 777 | 0.617 | 0.144 | 0.563 | 0.92 |
| Oct 2026 | 31 | 589 | 282 | 106 | 811 | 0.676 | 0.153 | 0.578 | 0.93 |
| Nov 2026 | 30 | 615 | 325 | 149 | 653 | 0.654 | 0.195 | 0.576 | 0.93 |
| Dec 2026 (to 15th) | 15 | 293 | 177 | 70 | 385 | 0.623 | 0.193 | 0.573 | 0.93 |

"Not covered" is GPSJam's region-days at jamming scale where Noisefloor does not cover the region.

**Ratio of severe shares by region.** 58 regions have 30 or more scored days and a GPSJam pooled share of 2% or
more. The ten that disagree most, with the pre-registered tests that held:

| Region (H3 res-2) | Scored days | Noisefloor | GPSJam | Ratio | Tests that held |
|---|---|---|---|---|---|
| near Bogota | 340 | 0.42% | 3.70% | 0.11 | Feeder coverage (4,732 cell-days against 12,390; scored on 340 of 424 days); the 50% rule (0.91 on any report, 0.10 published) |
| near Pskov | 431 | 74.73% | 16.51% | 4.53 | Not known |
| near Tomsk | 158 | 11.74% | 2.79% | 4.21 | Feeder coverage (2,804 cell-days against 17,485; scored on 158 of 438 days) |
| in Finland, 210 km NE of Vaasa | 432 | 1.32% | 4.91% | 0.27 | Not known |
| near St. Petersburg | 366 | 89.24% | 25.92% | 3.44 | Not known |
| in Cameroon, 150 km N of Yaoundé | 101 | 1.06% | 3.51% | 0.30 | Not known |
| near Batumi | 425 | 19.32% | 5.87% | 3.29 | Not known |
| near Tel Aviv | 434 | 2.42% | 7.53% | 0.32 | The 50% rule (0.93 on any report, 0.26 published) |
| near Istanbul | 437 | 1.54% | 4.75% | 0.32 | The 50% rule (1.19 on any report, 0.35 published) |
| near Tampere | 435 | 6.03% | 14.56% | 0.41 | The 50% rule (1.24 on any report, 0.34 published) |

"Not known" means none of the pre-registered tests held; altitude and aircraft mix were not testable. Looked at
afterwards, and no part of the test:
- Near Pskov, St. Petersburg and Batumi the two sources see much the same traffic (Noisefloor counts 0.59 to 1.06
  of GPSJam's aircraft in shared cells) and both have the region at jamming scale on most days (Pskov: 410 hits in
  431 days), yet Noisefloor's share is 3.3 to 4.5 times GPSJam's. GPSJam does not publish the accuracy value it
  counts as bad, or how it counts an aircraft that reports both good and bad accuracy in a cell, so a difference
  in definition cannot be ruled out. It was not tested.
- In Finland (Vaasa and Tampere) GPSJam has the region at jamming scale far more often (124 and 178 misses). Near
  Tampere the 50% rule accounts for it; near Vaasa counting any report closes only part of the gap (0.67).

## Why the hit rate fell from August 2026 (separate test, 17 Dec 2026)

**What this is.** A diagnosis written after the full run above, not a pre-registered test. It changes no rule,
threshold, pass mark or figure above. It uses the same 438 days, the same files and the same region-day rules, and
splits them at 1 August 2026, the first month under the mark (301 days before, 137 after). Tool:
`tools/agreement_split.py`. Every alternative reading below is reported beside the published one and none is scored
for the pass marks. As above, only statistics about the comparison are given, never GPSJam's cell values.

**In short.** Neither source changed how it measures, and adsb.lol's feeders did not thin out. The interference
changed. From August, more of GPSJam's jamming-scale region-days were weak or patchy, and Noisefloor reads those
lower than GPSJam does. Strong events (GPSJam with 10 or more high cells in the region) are matched as often as
before. Most of the change comes from a handful of regions. On the 45 days whose map carries `bad_any`, counting an
aircraft as bad on any report finds two-thirds of the misses. Noisefloor's rule that an aircraft is bad in a cell
only when half or more of its reports there are bad is what puts these region-days under the mark. Before November
this is inferred, not measured, because `bad_any` does not exist for earlier days.

### By month

GPSJam's scored region-days at jamming scale, split by GPSJam's number of high cells in the region. "From the mix
alone" is the hit rate the month would have had if each band kept its October 2025 to July 2026 hit rate (3-4 cells
0.470, 5-9 cells 0.755, 10 or more 0.895). Shares are pooled over shared cells on those region-days.

| Month | Hit rate | From the mix alone | 3-4 cells: region-days, hit rate | 5-9 cells | 10+ cells | Severe share, Noisefloor / GPSJam |
|---|---|---|---|---|---|---|
| Oct 2025 | 0.782 | 0.766 | 95, 0.42 | 193, 0.81 | 235, 0.91 | 5.86% / 5.94% |
| Nov 2025 | 0.775 | 0.747 | 109, 0.53 | 177, 0.78 | 193, 0.91 | 6.03% / 6.64% |
| Dec 2025 | 0.729 | 0.754 | 115, 0.50 | 203, 0.73 | 232, 0.84 | 6.70% / 6.36% |
| Jan 2026 | 0.780 | 0.746 | 159, 0.54 | 240, 0.79 | 278, 0.91 | 7.61% / 7.08% |
| Feb 2026 | 0.788 | 0.747 | 122, 0.57 | 251, 0.81 | 216, 0.88 | 8.28% / 7.49% |
| Mar 2026 | 0.829 | 0.784 | 154, 0.52 | 285, 0.79 | 508, 0.94 | 10.78% / 10.21% |
| Apr 2026 | 0.753 | 0.772 | 153, 0.39 | 280, 0.76 | 412, 0.88 | 7.88% / 8.99% |
| May 2026 | 0.763 | 0.788 | 124, 0.46 | 294, 0.71 | 459, 0.88 | 9.28% / 9.44% |
| Jun 2026 | 0.742 | 0.772 | 156, 0.38 | 294, 0.68 | 423, 0.92 | 7.53% / 8.65% |
| Jul 2026 | 0.729 | 0.766 | 162, 0.40 | 338, 0.73 | 404, 0.86 | 6.96% / 8.45% |
| Aug 2026 | 0.649 | 0.744 | 216, 0.39 | 282, 0.61 | 370, 0.83 | 5.58% / 8.02% |
| Sep 2026 | 0.617 | 0.738 | 218, 0.28 | 257, 0.59 | 345, 0.85 | 4.75% / 6.57% |
| Oct 2026 | 0.676 | 0.746 | 202, 0.28 | 313, 0.66 | 356, 0.91 | 5.35% / 6.85% |
| Nov 2026 | 0.654 | 0.727 | 255, 0.39 | 355, 0.65 | 330, 0.87 | 5.30% / 7.18% |
| Dec 2026 (to 15th) | 0.623 | 0.740 | 106, 0.29 | 198, 0.58 | 166, 0.89 | 5.63% / 7.79% |

- A shift towards weaker events accounts for only part of the fall. The 3-4 cell band grew from about a fifth of
  GPSJam's region-days to a quarter, but at the old band rates the months from August would still have scored
  0.727 to 0.746.
- Most of the fall is within the weak and moderate bands. The 3-4 band fell from 0.47 to 0.28-0.39 and the 5-9
  band from 0.755 to 0.58-0.66. The 10+ band held at 0.83-0.91.
- On GPSJam's jamming-scale region-days, Noisefloor's pooled share was about level with GPSJam's to March 2026
  (0.91 to 1.11 times). It slid to 0.82 by July and was 0.70 to 0.78 times from August.

### By region

Misses per 30 days rose by 178 in the regions that rose, and by 138 net. Ten regions carry 52% of the rise. Without
those ten, the hit rate from August is 0.724, 0.729, 0.777, 0.723 and 0.674 (to 15 December). Before August it was
0.741 to 0.818.

| Region (H3 res-2) | Misses per 30 days, before → after | Hits per 30 days, before → after | GPSJam share on its jamming-scale days, before → after | Noisefloor / GPSJam share, before → after |
|---|---|---|---|---|
| near Khulna | 0.1 → 15.1 | 0 → 0 | 0.0% → 0.1% | (too small to compare) |
| near Yerevan | 0 → 10.9 | 0 → 2.8 | not scored → 5.1% | not scored → 1.15 |
| in Finland, 210 km NE of Vaasa | 5.3 → 15.5 | 0.1 → 0 | 7.2% → 7.7% | 0.26 → 0.27 |
| in the Gulf of Oman, 160 km E of Dubai | 0.6 → 10.3 | 12.5 → 8.3 | 15.2% → 11.6% | 1.15 → 0.43 |
| near Tel Aviv | 9.2 → 18.6 | 11.2 → 4.2 | 12.2% → 6.7% | 0.37 → 0.28 |
| in Hungary, 250 km E of Budapest | 0.7 → 9.0 | 0 → 2.4 | 2.7% → 3.1% | 0.99 → 0.96 |
| near Doha | 1.4 → 9.6 | 6.8 → 4.4 | 10.7% → 6.2% | 0.88 → 0.58 |
| near Abu Dhabi | 1.2 → 8.8 | 10.5 → 5.5 | 14.8% → 8.0% | 1.29 → 0.49 |
| in Thailand, 160 km NW of Bangkok | 5.0 → 12.3 | 21.5 → 15.8 | 3.3% → 3.0% | 0.83 → 0.77 |
| near Kraków | 0.8 → 7.7 | 0.6 → 5.9 | 2.4% → 3.3% | 1.03 → 0.86 |

The regions fall into four groups:
- **The Gulf and Israel** (Gulf of Oman, Doha, Abu Dhabi, Tel Aviv). From March to July 2026 strong interference
  covered these regions, and both sources had them at jamming scale on most days. From August GPSJam's share there
  fell by a quarter to a half, but GPSJam still had them at jamming scale on many days. Noisefloor's share fell much
  further, from 0.88-1.29 times GPSJam's to 0.43-0.58 (Tel Aviv was already at 0.37 and went to 0.28).
- **New weak areas** (eastern Hungary, Kraków, and north of Adana in Turkey further down the list).
  These are rarely at jamming scale before August. Both sources read much the same share there (Noisefloor 0.86 to
  0.99 times GPSJam's near Budapest and Kraków), and the misses are region-days near the mark.
- **Finland** (north-east of Vaasa, Rovaniemi). Near Vaasa Noisefloor's share has been about a quarter of GPSJam's
  all along (0.26 before, 0.27 after; near Rovaniemi 0.24 after). GPSJam had these regions at jamming scale on more days from August.
- **Coverage inside the region** (Khulna, Yerevan). Near Khulna, from August to October GPSJam had about three high
  cells a day, all in cells where adsb.lol had under 5 aircraft. GPSJam's share on the cells both see stayed at
  about 0.1%. Near Yerevan adsb.lol's feeders reached scoring level only from August 2026: Noisefloor counts 26 to 34% of
  GPSJam's aircraft in shared cells, with a similar share per aircraft (1.15 times).

### Each candidate cause

| Candidate | Test | Result | Verdict |
|---|---|---|---|
| A change in GPSJam's method or sources | Pooled shares in 425 quiet regions (scored on 400+ days, never at jamming scale in either source); GPSJam's cells, aircraft and high cells per day; its FAQ and About pages (read 17 Dec 2026) | GPSJam's quiet-region share is 0.046-0.060% in every month, with no step in August; Noisefloor's is 0.072-0.101%. GPSJam covers 37,800-41,100 cells a day, rising slowly with no step. The pages state no change of method or sources (their latest dated note is from January 2025) | Not supported |
| adsb.lol feeder count or placement | Noisefloor's covered cells as a share of GPSJam's; aircraft in shared cells; region-days from regions new to scoring (scored on under 30 days before August) | Covered cells rose from 0.60-0.63 of GPSJam's to 0.65-0.67 from August, and scored regions from 630-690 a day to 720-750. Aircraft in shared cells held at 0.84-0.91 of GPSJam's. New regions added 7 to 44 misses a month. In the regions scored all along, the hit rate fell the same way (0.644, 0.614, 0.672, 0.647, 0.633) | A small part (Yerevan, Khulna); not the main cause |
| The 3-cell mark or the severe-error threshold missing weaker events | Hit rate by GPSJam's strength band; misses split by kind; Noisefloor read with a 2-cell mark or a cell score of 5 (GPSJam unchanged) | The fall is in weak and moderate events, as above. From August, 48-89 misses a month are one cell short (30-69 before) and 39-96 have 3 or more cells scoring 5-10 (20-70 before). With a 2-cell mark the hit rate from August is 0.693-0.773; with a cell score of 5 it is 0.809-0.870. Both raise the false-alarm ratio (to 0.18-0.26 and 0.24-0.35) | Neither the mark nor the threshold changed. Weak events are where the fall shows, and how they are read is the next row |
| How an aircraft counts as bad (the 50% rule, and the post-exposure and suspect removal) | Misses on the 45 days whose map carries `bad_any`; Noisefloor read as `bad_raw` (before post-exposure and suspect removal) on every day | Of 495 misses on those days, `bad_any` has 334 at jamming scale (219 of 318 in November, 115 of 177 in December); `bad_raw` has 62. Read as `bad_raw`, the hit rate from August is 0.651-0.727, about 0.04 above the published reading, as before August (0.006-0.05) | The 50% rule is the main mechanism (tested on 45 days only); post-exposure and suspect removal are a small, steady part |
| Position loss (aircraft that stop sending GNSS positions) | The Baltic box 53.5-61N 19-31E (8 regions: Gdańsk, Kaliningrad, Vilnius, Riga, Tallinn, Pskov, St. Petersburg, south of Pskov), where position loss rose from August 2026 (`position-loss.md`) | Hits held (146-169 a month from August to November, 130-177 before) and misses stayed at 3-12 a month (0-16 before). Noisefloor's aircraft in shared cells held at 0.83-0.89 of GPSJam's. Noisefloor's share there fell from 1.08-1.48 times GPSJam's to 0.80-0.95 from August, while GPSJam's own share there stayed within its earlier range (7-10% from August, 6-12% before) | Not a cause of the misses. It does lower Noisefloor's Baltic share against GPSJam's, as `position-loss.md` found for the Gulf of Finland. The cause of that is untested |
| Season | The same months a year apart | October to December 2025: 0.782, 0.775, 0.729. October to December 2026: 0.676, 0.654, 0.623 | Not supported on one year; a seasonal part can't be ruled out with only one earlier autumn |

### What follows

- **The cause, as far as these files show:** the interference changed. The strong jamming over the Gulf and Israel
  in March to July 2026 weakened from August. New weak areas appeared in central Europe and Turkey, and GPSJam had
  Finland at jamming scale on more days. In weak and patchy interference GPSJam counts more aircraft as bad than
  Noisefloor does, chiefly because Noisefloor needs half an aircraft's reports in a cell to be bad. A smaller part
  comes from feeder coverage inside a few regions (Khulna, Yerevan). Neither source changed how it measures:
  Noisefloor's processing (v1.4) was the same for every day scored, apart from the added `bad_any` column.
- **No fix was run.** The cause is not a fault in Noisefloor's processing. The change that would raise the hit rate
  is to count an aircraft as bad on any report. That reading is already published beside the measure as `bad_any`.
  On its 45 days it scores a hit rate of 0.883 and a false-alarm ratio of 0.288. Its pooled share is 2.05 times
  GPSJam's, and `coverage-flag.md` found it reading high in busy traffic over the south-western US. Choosing a rule
  because it agrees better with GPSJam would tune Noisefloor to GPSJam. So the published measure is unchanged. A
  change of rule needs its own pre-registered test against a reference other than GPSJam, over the full period,
  which means reprocessing the earlier days to add `bad_any`.
- **What this means for readers:** in weak or patchy interference, Noisefloor's jamming-scale regions are a
  conservative reading and can miss what GPSJam shows. Strong events are matched as before.

## Third check: Stanford GPS Lab, November 2026

Source: Stanford GPS Lab, rfi.stanford.edu. (CC BY-NC 4.0)

Noisefloor's jamming readings were scored against Stanford's daily files for 1 to 30 November 2026, on the same rules as GPSJam's. The rules were written down before any November file was downloaded. One earlier day, 1 October 2026, had been read to learn the format. It showed that Stanford counts more aircraft as bad than Noisefloor does.

| Measure | Noisefloor against Stanford | GPSJam against Stanford | Mark | Noisefloor's outcome |
|---|---|---|---|---|
| Region-days scored | 21,327 | 26,835 | | |
| Hit rate | 0.309 | 0.359 | 0.70 or more | Fail |
| False-alarm ratio | 0.053 | 0.043 | 0.30 or less | Pass |
| Linearly weighted kappa, cell levels | 0.427 | 0.457 | 0.40 or more | Pass |

Noisefloor missed 1,514 of the 2,191 region-days that Stanford has at jamming scale. Only 38 of Noisefloor's 715 were not at jamming scale in Stanford's data. On the cells both sources see, Stanford's share of bad aircraft is 1.13% and Noisefloor's is 0.34%. Counting an aircraft as bad on any report (29 days) raises Noisefloor's hit rate to 0.445 and its false-alarm ratio to 0.111.

### Looked at afterwards

This part was not in the rules.

- GPSJam also has no jamming-scale reading on 1,203 of the 1,514 region-days that Noisefloor missed. It has one on 293, and it does not cover the other 18.
- In 24 regions Stanford has jamming scale on 20 or more days and Noisefloor never does. In 22 of them GPSJam never does either. Many are in South America, and others are in northern Mexico and on the coast of south-eastern China. Stanford's files do not say which aircraft it counts as low quality, so the reason is not known.
- Stanford and GPSJam both have jamming scale on 871 of the region-days that Noisefloor scores. Noisefloor has it on 578 of them, or 66%.

### By area

| Area | Both | Stanford only | Noisefloor only | Hit rate |
|---|---|---|---|---|
| Baltic and Finland | 216 | 134 | 0 | 0.62 |
| Black Sea and Caucasus | 190 | 93 | 0 | 0.67 |
| Eastern Mediterranean, Gulf and Middle East | 82 | 227 | 1 | 0.27 |
| South Asia | 34 | 13 | 5 | 0.72 |
| South-East Asia and southern China | 42 | 148 | 14 | 0.22 |
| North America and Mexico | 0 | 151 | 0 | 0.00 |

The areas are boxes drawn after the scoring. They count only regions with 5 or more region-days at jamming scale in either source.

### Spoofing

A region has spoofing on a day when one of its cells has two or more spoofed flights (Stanford) or two or more spoofing episodes (Noisefloor). Both sources have it on 210 region-days, Stanford alone on 38 and Noisefloor alone on 687. Noisefloor therefore finds 85% of Stanford's region-days, and 77% of its own are not in Stanford's data. With a threshold of three the figures are 79% and 83%. The comparison does not show which source is right about the 687. Many of them are around the Baltic, in Romania and Hungary, and in Turkey.

### Limits of this check

Stanford's data is not ground truth. It covers one month here, and its aircraft data comes from a different receiver network.

## Places where Noisefloor reads far above GPSJam (separate test, 31 Dec 2026)

Near Pskov, St. Petersburg and Batumi, over the southern Black Sea and over the Caucasus, Noisefloor's severe share is
about 2 to 6 times GPSJam's in the same cells. Sixteen other ways of counting aircraft were tested there, with the rules
written first (`gpsjam-gap.md`). They covered the accuracy threshold, aircraft with mixed reports, the kinds of aircraft
left out, error that lasts after an aircraft leaves interference, altitude, and which cells are compared. Fourteen were
tested on two sets of 15 days from the raw archive, less three days that the control on the calculation left out. The
other two were tested on the daily files.

- **No cause explains the gap in any of the five places.** The cause is still not known.
- One count closed at least half of the gap in four places, by ignoring error that began before an aircraft entered a
  cell. It broke the match in 17 and 18 of the 21 control regions, so GPSJam is unlikely to count that way.
- Near Pskov, part of the gap closes in cells with 20 or more aircraft in both maps. Part of it also closes when only the
  worst accuracy value counts as severe and the aircraft Noisefloor leaves out are added.
- The published measure is unchanged.

## Limits

- **GPSJam is not ground truth.** It is another map built from ADS-B, from different aggregators (airplanes.live and
  ADS-B Exchange) whose receivers overlap with adsb.lol's, because many feeders send to several networks. Agreement
  shows that two separate pipelines read the same airspace alike; it does not confirm any emitter.
- The rates cover only region-days both sources cover. Most region-days are quiet in both, so the false-alarm rate
  is small by construction; the false-alarm ratio is the more telling figure.
- A region is an H3 res-2 cell (about 87,000 km²) over a UTC day. Shorter or smaller episodes are below what this
  check resolves.
- GPSJam states neither its accuracy cut-off nor how it treats an aircraft with both good and bad reports.
- The pass marks were chosen for this check; they are not an outside standard.
- The November 2026 comparisons were known when the rules were written, and a trial on 291 days was seen before the
  two clarifications above.

## Next

- The monthly decline in hit rate since August 2026 was tested on 17 Dec 2026 (above). What is left is a
  pre-registered test of how an aircraft counts as bad (half its reports, or any report), against a reference other
  than GPSJam and over the full period.

## Data

`site/data/agreement/index.json` and `site/data/agreement/<YYYY-MM>.json`, rebuilt at each deploy
(`tools/agreement.py site`, contract `nf-agreement/1`); the board quotes the last 30 scored days as `outside_check`.
The deploy keeps GPSJam's daily files in its build cache and adds at most 40 new days a run, newest first, so the
published files fill in over the first deploys after this change.
