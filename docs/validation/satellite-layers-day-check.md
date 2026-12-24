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
65 E, from the Baltic to the Levant and northern Iran. All other jammed cells count as outside it. The first checks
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
