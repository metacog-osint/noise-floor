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

## Results

(Written after the full run.)
