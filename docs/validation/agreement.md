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
- **Stanford GPS Lab's RFI data** (rfi.stanford.edu) is a planned third check. Its data is CC BY-NC 4.0 with the
  credit "Source: Stanford GPS Lab, rfi.stanford.edu."; it has not been downloaded or scored.

## Pre-registered rules (written 16 Dec 2026, before the tool was run on the full set)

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

**Days.** 1 Oct 2025 to 15 Dec 2026: 438 days scored. Three left out: 31 Dec 2025 and 6 May 2026 (no Noisefloor
file; adsb.lol has no archive for them) and 15 Apr 2026 (GPSJam's file is empty).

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

- Stanford GPS Lab's RFI data (rfi.stanford.edu, CC BY-NC 4.0) as a third check, on the same rules.
- The monthly decline in hit rate since August 2026: compare adsb.lol's covered cells and aircraft per cell month
  by month in the regions that account for most misses.

## Data

`site/data/agreement/index.json` and `site/data/agreement/<YYYY-MM>.json`, rebuilt at each deploy
(`tools/agreement.py site`, contract `nf-agreement/1`); the board quotes the last 30 scored days as `outside_check`.
The deploy keeps GPSJam's daily files in its build cache and adds at most 40 new days a run, newest first, so the
published files fill in over the first deploys after this change.
