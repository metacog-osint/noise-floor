# Swarm P(Y) signal strength: held-out test

The first Swarm method (`docs/validation/swarm.md`) used the civil GPS signal, and its map showed only one region. The
same receiver files also give the strength of the encrypted P(Y) signal, which weakens much sooner when noise rises.
This document tests a map made from that signal. Sections 1 to 3 were committed before any day of the test was opened.

## 1. Method (`tools/swarm_pcode.py`)

- **Links:** GPS satellites at 10° elevation or more, every fifth second. A link whose P(Y) signal is lost counts as
  0 dB-Hz.
- **Usual level:** the median for the same receiver, GPS satellite and 5° elevation bin over the day.
- **Drop:** the mid value of the links in each 10 s step, against the median of the same 5° latitude band between 165°E
  and 20°W. No lasting interference is known on that side of the Earth.
- **Map:** each H3 resolution 2 cell holds the mean drop of the steps with a satellite within 1,000 km, over 8 days.
- **Kinds of cell:** a "block" cell has a drop of 10 dB or more. "Reach" is any cell closer than 1,500 km to a block cell. All other
  cells are "apart", and count as raised at 3 dB or more.

A high value means that more noise than usual reached the receiver on L1, L2 or both. It can't tell a jammer from
a radar or another transmitter.

## 2. What the used days showed

These are the 21 held-out days and three storm days of the first test. The method was chosen on them, so they prove
nothing.

- **The drop is about eight times larger than on the civil signal** within 800 km of the jammed cells outside eastern
  Europe (3.2 dB against 0.4 dB).
- **The large block spills.** Over the Arctic and the Sahara the drop falls from 3 to 6 dB at 500 to 1,000 km from the
  block to 1 dB or less at 1,500 km. The Gulf (4 dB), Kabul (6 dB) and Tripoli (5 dB) are inside that reach and show no
  peak of their own, so this map can't judge them.
- **East Asia stands apart from the block** and changed during the year. The area mean was near 2 dB on most days from October
  2025 to April 2026 and 4 to 8 dB on the days from mid-May to October 2026. GPS L2C on the Sentinel-1C, 1D and 2C receivers slid
  over the same area from -0.8 to -2.5 dB between October 2025 and August 2026
  (`docs/validation/sentinel-gnss-e21.md`). Sentinel-6A does not show the change.
- **Transmit power is not the cause.** The drop is the same within 0.4 dB on all four generations of GPS satellite.
- **Weak areas stay under the mark.** The jammed cells near Myanmar read 2.0 to 2.4 dB.

## 3. The test, fixed before the data

**Days.** None was used in any earlier Swarm work.

| Periods of 8 days, first day | Reference |
|---|---|
| 14 Nov 2025, 5 Mar 2026, 10 Jun 2026, 12 Sep 2026 | The course of the year from section 2 |
| 21 Oct 2026, 6 Nov 2026, 25 Nov 2026 | Sentinel L2C and Sentinel-6A on every day |
| Storm days 13 Nov 2025, 19 Jan, 4 Jul and 10 Oct 2026 | Highest 3-hour Kp 7.0 to 8.7 |

**Marks.** C1 to C4 and C6 must all hold for the map to pass.

| # | Check | Mark |
|---|---|---|
| C1 | Cells raised in equatorial West Africa, southern Africa, the southern Indian Ocean, and Australia with Indonesia. None of these set the zero level. | 1% or less in each |
| C2 | Cells raised in the equatorial Atlantic and Pacific, Arctic North America and the Southern Ocean. Most of these help set the zero level, so this is a weaker check. | 1% or less in each |
| C3 | East Asia (35 to 55°N, 100 to 160°E), mean of the area. A map that never changed would fail this. | Under 3 dB in Nov 2025, 3 dB or more in Jun 2026, 4 dB or more in Sep 2026 |
| C4 | Rank correlation of the map with Sentinel L2C over Asia and the Pacific (40°S to 75°N, 85 to 165°E), outside the block and its reach | 0.60 or more in each of the three periods |
| C5 | Rank correlation of the East Asia mean with Sentinel L2C from day to day, over the 24 days | 0.50 or more. If it fails, the map may only be shown for periods of 8 days or longer. |
| C6 | East Asia mean by generation of GPS satellite, Sep 2026 | Highest and lowest within 1.5 dB |
| C7 | The C1 and C2 areas on each storm day | 5% or less in each. If it fails, storm days are labelled and left out of the averages. |

**Reported without a mark:** aircraft and Sentinel-6A outside the block and its reach, and the list of raised regions.
The jammed cells near Myanmar are expected to be missed.

**What a pass allows.** The map may show the block, its reach as "can't tell", and raised regions apart from it. It may
not name the Gulf, Kabul or Tripoli as raised in their own right, and it may not call a raised region jamming.

**Rules.** The checks run once with `tools/swarm_pcode_checks.py --set heldout`. No mark, area, day or threshold
changes afterwards. Days with no files are listed and left out.
