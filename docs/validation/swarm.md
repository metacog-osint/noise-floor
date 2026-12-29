# GPS receivers of ESA's Swarm satellites: held-out test, 24 Dec 2026

**Later test:** the P(Y) signal in the same files does find a region outside this block
(`docs/validation/swarm-pcode.md`).

**Result:** all eight checks hold, and the map is still not useful as a layer. On 21 held-out days it flagged one block
of cells, from western Europe to western Kazakhstan. It flagged none of the 59 jammed cell-days anywhere else, and an
average of the other days matches the aircraft slightly better than the day's own map does. Section 5 has the detail.
No Swarm layer is published.

**Tools:** `tools/swarm_rfi.py` (reader, index and map), `tools/swarm_checks.py` (these checks), with the shared index
`tools/rx_rfi.py` and the back-projection of `tools/cosmic2_rfi.py`.
**First test:** `docs/research/2026-12-23-new-sources.md` section 1, on 8 to 20 Dec 2026.

Sections 1 to 3 were written and committed before any receiver file of a held-out day was opened.

## 1. Method, frozen

Nothing is tuned here. The settings are those of the first test:

- GPSx_RO whole-day files, satellites A, B and C; signal S1C; every fifth second; 5-degree elevation bins with each
  satellite's own median for that day as the baseline; 10-degree mask; at least four links;
- an epoch is "down" when the median link is 2 dB or more under its baseline; 10 s bins;
- each H3 res-2 cell scored by the correlation between "the satellite could see this cell" (within 2,350 km) and the
  share of the bin that was down; cells to 85 degrees latitude with 30 or more bins;
- a cell is **flagged** at a score of T = 0.447 or more, the 95th percentile of clean cells on 8 and 12 Dec 2026.

The code was run again on the first test's days before this was committed. It gave the published figures (pooled AUC
0.921, lowest region-out 0.870, T 0.4469), and the "first test" column below.

## 2. Days and areas

- **Held-out days:** the 21 days of `docs/validation/space-receivers.md` section 3, every 19th day from 1 Oct 2025 to
  16 Oct 2026. None was used for Swarm. A day without files is skipped and reported, not replaced; under 18 days with
  files there is no result. A day with one or two satellites is scored with what it has.
- **Storm days:** 12 Nov 2025, 20 Jan 2026 and 22 Mar 2026, the three highest daily Ap values (GFZ) from 1 Oct 2025 to
  22 Dec 2026 that are not already held-out days. They count only in check H5.
- **Aircraft reference:** the daily H3 res-4 tables at res 2, 20 or more aircraft; jammed at 10% severe share or more,
  clean under 2%.
- **Control boxes** (as for the other receivers): central Pacific, South Atlantic, Brazil interior, Australia interior,
  southern Africa interior.
- **Natural-cause areas.** The ionosphere also lowers signal strength: after sunset within about 20 degrees of the
  magnetic equator, and in the auroral zones and polar caps. Four areas where that is strong and no GPS interference is
  known:

| Area | Latitude | Longitude |
|---|---|---|
| Equatorial South America and Atlantic | 35 S to 12 S | 80 W to 20 W |
| Equatorial Pacific | 20 S to 20 N | 170 W to 130 W |
| Arctic North America | 60 N to 82 N | 165 W to 45 W |
| Southern Ocean and Antarctica | 85 S to 52 S | all |

South America north of 12 S is left out because interference was reported around the Caribbean in the period, and its
satellites' view reaches that far.

## 3. Checks and marks

| # | Check | First test | Holds if | Fails if |
|---|---|---|---|---|
| H1 | Pooled AUC, jammed against clean cell-days | 0.921 | 0.85 or more | under 0.75 |
| H2 | Lowest leave-one-region-out AUC (`cygnss_checks.region_heldout`) | 0.870 | 0.80 or more | under 0.70 |
| H3 | Control-box cell-days flagged | 0.0% | 5% or less | over 15% |
| H4 | Natural-cause areas, held-out days: cell-days flagged, each area on its own | 0.0% in all four | 5% or less in every area | over 15% in any |
| H5 | Natural-cause areas on each storm day | not measured | 10% or less in every area on every storm day | over 25% in any |
| H6 | Jammed cell-days flagged | 70.8% | 50% or more | under 30% |
| H7 | Clean cell-days flagged | 4.8% | 10% or less | over 20% |
| H8 | Cells aircraft can't judge (under 20 aircraft): AUC of the Swarm score, cells Sentinel-6A raised against the rest | 0.916 | 0.80 or more | under 0.70 |

**The test is passed only if all eight hold.** A result between the marks is "weakened" and is not a pass.

**Reported without a mark, with what follows from each:**

- Each region's own AUC and share flagged. A region with 5 or more jammed cell-days and an own AUC under 0.80 is named
  wherever the layer is shown as a place it misses.
- Jammed cell-days more than 1,000 km from every jammed cell-day of the first test's seven days.
- The Persian Gulf box, mean score of the five spring days minus the eight winter days. Interference there rose sharply
  in spring 2026. At zero or below, the layer is described as showing where, not whether it rose or fell.
- Days flagged at 16 places, beside the days Sentinel-6A raised them. Angarsk, Ulan-Ude and Kabul were raised by
  Sentinel-6A and not flagged by Swarm on every day of the first test.

## 4. Results (run once, 24 Dec 2026): all eight hold

All 21 held-out days and the three storm days had files from all three satellites.

| # | Check | First test | Held-out | Verdict |
|---|---|---|---|---|
| H1 | Pooled AUC (407 jammed, 16,874 clean cell-days) | 0.921 | **0.957** | holds |
| H2 | Lowest leave-one-region-out AUC | 0.870 | **0.811** | holds, narrowly |
| H3 | Control-box cell-days flagged | 0.0% | **0.0%** | holds |
| H4 | Natural-cause areas (3,759, 4,389, 2,436 and 12,915 cell-days) | 0.0% | **0.0%** in all four | holds |
| H5 | Natural-cause areas on the three storm days | not measured | **0.0%** in every area on every day | holds |
| H6 | Jammed cell-days flagged | 70.8% | **82.3%** | holds |
| H7 | Clean cell-days flagged | 4.8% | **4.2%** | holds |
| H8 | AUC against Sentinel-6A where aircraft can't judge (5,181 raised, 100,112 not) | 0.916 | **0.895** | holds |

Reported without a mark:

| Region | Jammed cell-days | Days | Own AUC | Flagged | AUC without it |
|---|---|---|---|---|---|
| Eastern Europe, Black Sea and Caucasus | 348 | 21 | 0.993 | **96.3%** | 0.811 |
| Gulf | 33 | 7 | 0.833 | **0%** | 0.969 |
| Myanmar and Andaman Sea | 19 | 15 | 0.566 | **0%** | 0.976 |
| Red Sea | 2 | 2 | 0.807 | 0% | 0.958 |
| India-Pakistan border | 2 | 2 | 0.821 | 0% | 0.958 |
| Western Siberia | 2 | 2 | 0.867 | 0% | 0.958 |
| Off Libya | 1 | 1 | 0.850 | 0% | 0.959 |

- The jammed cell-days more than 1,000 km from any in the first test (8, on 7 days) had an AUC of 0.887, and none was
  flagged.
- The Gulf box scored 0.034 higher on the spring days than on the winter ones, but no Gulf cell-day reached T.
- Atyrau, Minsk, Tbilisi and Kirov were flagged on 21 of 21 days. The other 12 places were flagged on none. Sentinel-6A
  raised Kabul on 17 days, Angarsk on 14, Ulan-Ude on 13 and the Barents Sea on 11.

## 5. Why a pass is not enough here

This section was worked out after the results were known (`docs/research/2026-12-24-swarm-what-it-flags.py`).

- **The map shows one region.** 180 cells were flagged at least once. They form a single block from 34 to 68 N and 2 to
  73 E. Of these, 65 were flagged on every day.
- **It misses everything outside that block.** H6 holds because 348 of the 407 jammed cell-days are inside it. All 59
  outside it were missed, including the 33 in the Gulf.
- **It adds nothing about the day.** Scoring each cell by its mean over the other 20 days gives an AUC of 0.964 against
  the aircraft, and the day's own map gives 0.957.
- **The marks did not test for this.** A region that is jammed every day and holds most of the jammed cells can carry
  every one of these checks. A later test needs a mark for cell-days flagged outside the largest region, and one for
  beating the average of the other days.

An unflagged area on this map would look like a clear one. In Africa, Myanmar, the Gulf and eastern Siberia it would
mean only that nothing matched the strength of the interference over eastern Europe.

**What the receivers did pick up,** as the share of epochs down when a satellite was within 600 or 1,200 km:

| Place | Down within 600 km | Down within 1,200 km | Mean index within 600 km |
|---|---|---|---|
| Atyrau, western Kazakhstan | 98.1% | 91.6% | -6.2 dB |
| Kursk area | 76.7% | 89.7% | -3.4 dB |
| Tripoli | 8.3% | 21.0% | -0.5 dB |
| Kabul | 4.5% | 17.1% | -0.7 dB |
| Myanmar | 0.1% | 0.3% | -0.8 dB |
| Gulf | 0.0% | 3.7% | -0.2 dB |
| Angarsk | 0.1% | 0.0% | -0.3 dB |
| Khartoum | 0.0% | 0.0% | +0.1 dB |
| Five control points at sea and in Canada | 0.0 to 0.2% | 0.0 to 0.1% | +0.1 to +0.3 dB |

- Over western Kazakhstan the drop is deeper than near Kursk, so interference there is likely in its own right and not
  only a spill from the west. Aircraft can't confirm it.
- Over Myanmar the index sits about 1 dB under the control points while almost never reaching the 2 dB mark. A method
  that compares each place with its own latitude, and counts smaller drops, might find weaker areas. This is an idea to
  test on days not used here. The ionosphere could also cause a shift that small.
