# Do the Sentinel-6A and COSMIC-2 maps show the day, or only the usual places? (24 Dec 2026)

**Tool:** `tools/day_checks.py`, tests in `tests/test_day_checks.py`.
**Layers:** the published Sentinel-6A (`s6-data`) and COSMIC-2 (`cosmic2-data`) daily maps, with their methods and
thresholds unchanged (`docs/validation/space-receivers.md`).

## 1. Why this test was needed

Both layers passed their first checks on 21 held-out days. A Swarm layer then passed checks of the same kind, although
it flagged one region only and an average of the other days matched aircraft better than the day's own map did
(`docs/validation/swarm.md`, section 5). The first checks could not find that fault. This test looks for it in the two
published layers.

## 2. Plan and marks, written before any score was computed

**Reference.** The aircraft map's daily tables are summed to H3 res-2 cells, as in the first checks. A cell needs 20 or
more aircraft. It is jammed at a share of 10% or more, and clean below 2%.

**Days.** Neither layer was tuned or scored on any of these days.

- **Year set, which decides the result:** every 19th day from 10 Oct 2025 to 21 Dec 2026, which is 23 days. It leaves out
  7 May 2026, because the aircraft archive holds only about six hours of that day.
- **Daily set, reported beside it:** the 28 other days from 24 Nov to 23 Dec 2026. Neighbouring days are alike, so an
  average of the other days is hardest to beat here.
- A day without a satellite file is skipped and listed. It is not replaced.
- Some December maps served as a comparison in the Swarm test, and a table of blind spots counts days that the layers
  flagged. Neither use scored these layers against aircraft.

**Regions.** The boundaries were set from the aircraft tables alone. The largest region lies north of 32 N between 10 and
65 E. It runs from the Baltic to the Levant and northern Iran. All other jammed cells count as outside it. The first checks
joined jammed cells within 1,000 km of each other. That rule would merge the Gulf into eastern Europe on the year set.

| Jammed cell-days with 20+ aircraft | Year set (days) | Daily set (days) |
|---|---|---|
| Largest region | 358 (23) | 324 (30) |
| Gulf | 35 (6) | 30 (10) |
| Myanmar | 24 (19) | 71 (29) |
| India-Pakistan border | 7 (5) | 26 (19) |
| Western Siberia | 7 (5) | 6 (5) |
| Red Sea and Sinai | 4 (3) | 0 |
| Elsewhere | 1 (1) | 2 (2) |

The daily-set column counts all 30 days, including two that belong to the year set. Each layer judges fewer cells than
this, and COSMIC-2 does not reach the far north.

**Check D1.** The share of jammed cell-days outside the largest region that the layer flags at its published threshold.

| Result | Rule |
|---|---|
| Holds | 50% or more flagged |
| Fails | under 25% flagged |
| Weakened | between the two |
| Undecided | fewer than 20 cell-days or 5 days, or an interval that runs from below 25% to 50% or more |

**Check D2.** The AUC of the day's own scores, minus the AUC of each cell's mean score over the other days in the set.
All jammed cell-days are compared with all clean ones.

| Result | Rule |
|---|---|
| Holds | the whole 95% interval is above zero |
| Fails | the interval reaches zero or below, and ends under +0.01, so any gain is too small to matter |
| Undecided | anything else |

**Intervals.** Whole days are drawn again with replacement 4,000 times. The daily set is drawn in runs of five days.

**Reported without a mark:**

- D1 for each region, for clean days in the same cells, and for jammed cells beyond the layer's reach (3,800 km or
  2,500 km) of any jammed cell in the largest region. A flag nearer than that could be a spill from the largest region.
- D2 for the jammed cells outside the largest region only.
- D3, the same-cell score. For one cell, it is the chance that a jammed day scores above a clean day. A layer that only
  repeats the usual places gets 0.5. An interval wholly above 0.5 shows that the layer carries some information about the
  day, even if D2 fails.

## 3. Results (24 Dec 2026)

**Both layers hold D1 and fail D2.** Each marks more than one region, so neither has the Swarm layer's first fault. Both
have its second: an average of the other days matches aircraft at least as well as the day's own map. Read either layer as
a map of where interference usually is. A flag from either one is weak evidence about a particular day.

All 23 days of the year set had files from both missions. Four days recomputed here were already published, and the
flagged cells were the same in all of them. The largest difference in score was 0.002.

| Check | Set | Sentinel-6A | COSMIC-2 |
|---|---|---|---|
| D1, jammed cell-days flagged outside the largest region | Year (decides) | **53.8%** (37.3 to 66.0), 78 cell-days on 22 days: **holds** | **87.3%** (74.2 to 96.2), 71 cell-days on 21 days: **holds** |
| | Daily | 46.3% (32.4 to 58.3), 123 on 26 days: weakened | 83.1% (70.6 to 92.2), 118 on 25 days: holds |
| D2, day's own AUC minus the average's | Year (decides) | **-0.015** (-0.023 to -0.010), 0.967 against 0.982: **fails** | **-0.003** (-0.015 to +0.007), 0.914 against 0.917: **fails** |
| | Daily | -0.006 (-0.009 to -0.002): fails | +0.002 (-0.0003 to +0.004): fails |

Brackets hold 95% intervals. The year set has 436 jammed and 18,995 clean cell-days for Sentinel-6A, and 213 and 14,740
for COSMIC-2. The daily set has 403 and 23,485, and 224 and 17,657. The daily set skips 15 and 23 Dec for Sentinel-6A and
24 to 26 Nov for COSMIC-2, because the full scores for those days were not held.

**How sure this is.**

- Sentinel-6A's D2 failure is firm. The whole interval is below zero on both sets, so the average is the better map.
- COSMIC-2's D2 failure means that any gain from using the day's own map is under 0.01. The data don't show that the
  average is better.
- Sentinel-6A's D1 pass is narrow. Its interval reaches down to 37%, and the daily set came out below the 50% mark.

### Where each layer flags (no mark)

Flagged cell-days on the year set, for cells that aircraft found jammed on at least one test day:

| Region | Sentinel-6A, jammed days | Sentinel-6A, clean days | COSMIC-2, jammed days | COSMIC-2, clean days |
|---|---|---|---|---|
| Largest region | 322 of 358 | 89 of 136 | 17 of 142 | 66 of 75 |
| Gulf | 26 of 35 | 91 of 166 | 35 of 35 | 107 of 166 |
| Myanmar | 1 of 24 | 0 of 8 | 24 of 24 | 8 of 8 |
| India-Pakistan border | 7 of 7 | 13 of 17 | 0 of 7 | 1 of 17 |
| Western Siberia | 7 of 7 | 1 of 1 | out of reach | out of reach |
| Red Sea and Sinai | 1 of 4 | 28 of 50 | 3 of 4 | 50 of 50 |

- **A pass on D1 comes with many flags on clean days.** Outside the largest region, Sentinel-6A flagged the same cells on
  52% of their clean days, against 54% of their jammed days. COSMIC-2 flagged 66% against 87%.
- **Sentinel-6A almost never flags Myanmar.** It flagged none of 60 jammed cell-days there on the daily set.
- **Its flags outside the largest region may be spill.** Of 25 jammed cell-days more than 3,800 km from any jammed cell in
  the largest region, it flagged one. On the daily set it flagged none of 62.
- **COSMIC-2 misses the largest region.** It judges only the southern part, and it flagged 12% of the jammed cell-days
  there (2% on the daily set).

### The same cell on jammed and clean days (D3, no mark)

| Set | Sentinel-6A | COSMIC-2 |
|---|---|---|
| Year | 0.58 (0.40 to 0.74), 42 cells | 0.70 (0.505 to 0.82), 30 cells |
| Daily | 0.58 (0.35 to 0.77), 28 cells | 0.82 (0.51 to 0.91), 22 cells |
| Gulf only, year | 0.63 (0.41 to 0.82) | 0.97 (0.90 to 1.00), 35 jammed cell-days on 6 days |

- **Sentinel-6A** shows no clear sign of following the day in any region. Every interval includes 0.5.
- **COSMIC-2** carries some information about the Gulf. Its scores there were higher on the six days with jammed cells,
  from March to July 2026. This agrees with the spring rise in its first test (check C5). It showed nothing of the kind in
  another region.
- **A high COSMIC-2 score in the Gulf is still not a sign of a jammed day.** The Gulf area averaged 0.336 on 25 Oct and
  0.355 on 27 Nov 2026, when aircraft found no jammed cell there. It averaged 0.330 on 26 May, when all eight judged cells
  were jammed. These averages come from `docs/research/2026-12-24-satellite-layers-by-day.py`, written after the results.

### An earlier check that agrees

A check for the graded events lane asked on 31 Oct 2026 whether scores rise on a region's event days
(`docs/assessment/events.md`, check O2). It used the 21 held-out days. Sentinel-6A rose in 59.8% of regions, just under its
60% mark, and COSMIC-2 in 46.2%. That is why neither layer counts as support in the event grades.

## 4. Limits

- Aircraft are the reference. Where few fly, or where they lose position entirely, a cell is left out of this test.
- Interference that lasts all year favours an average. In most of these regions the usual places are jammed on most days,
  so the test says more about places than about changes.
- The Gulf had jammed cells on only six days of the year set and ten of the daily set.
- The year set can't separate a change of season from a change of day. COSMIC-2's Gulf result may be seasonal.
