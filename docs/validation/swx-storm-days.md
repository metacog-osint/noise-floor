# Geomagnetic storm days and the daily aircraft series: the rule and its result

**Status: sections 1 to 6 were written on 11 Dec 2026 (UTC) and committed before any value on a storm day was set
against any other day. Section 7 holds the result, whatever it is.**

Tool: `tools/swx_storm_check.py`. Plan: `docs/validation/swx-storm-days-plan.json`; the tool takes every parameter
from it and holds none of its own. Result: `docs/validation/swx-storm-days-result.json`.

## Why

A geomagnetic storm disturbs the ionosphere, and a disturbed ionosphere can degrade satellite positioning, most at
high latitudes. Noisefloor reads aircraft position quality as a sign of GPS interference. If its daily series are
different on storm days, a reader should know by how much before reading a storm day's map. If they are not, a
reader should know that too, with the limits of the check. Either answer is published here.

The check asks one thing: **were the series different on storm days?** It measures two things on the same days and
compares them. It cannot say why a series was different, and it does not say that storms cause or do not cause
anything.

## 1. Storm days

Days are UTC days. The check covers 1 Oct 2025 to 10 Dec 2026, the days with aircraft data when the plan was
written.

**(a) Days at NOAA level G3 or above.** NOAA's G scale grades geomagnetic storms from G1 (minor) to G5 (extreme)
by Kp, a 3-hourly index of global geomagnetic activity from 0 to 9. The site's `data/swx/history.json` holds one
row per day from GFZ Potsdam's Kp, and `g_max` is NOAA's G level of the day's highest 3-hour Kp: G3 from Kp 7−
(6.67), G4 from 8− (7.67), G5 at 9. The list is every day in the span with `g_max` of 3 or more, as the file stood
on 11 Dec 2026. There are 12, in 8 episodes (an episode is a run of listed days at most 2 days apart):

| Day | Highest Kp | NOAA level | Episode |
|---|---|---|---|
| 2 Oct 2025 | 6.67 | G3 | 1 |
| 6 Nov 2025 | 6.67 | G3 | 2 |
| 12 Nov 2025 | 8.67 | G4 | 3 |
| 13 Nov 2025 | 7.33 | G3 | 3 |
| 3 Dec 2025 | 6.67 | G3 | 4 |
| 19 Jan 2026 | 8.67 | G4 | 5 |
| 20 Jan 2026 | 7.67 | G4 | 5 |
| 21 Jan 2026 | 7.33 | G3 | 5 |
| 21 Mar 2026 | 7.00 | G3 | 6 |
| 22 Mar 2026 | 7.00 | G3 | 6 |
| 4 Jul 2026 | 7.00 | G3 | 7 |
| 10 Oct 2026 | 7.33 | G3 | 8 |

The list is frozen in the plan file. The run recomputes it from the live file and reports any difference; it does
not apply one.

**(b) Days with an ICAO GNSS space weather advisory.** ICAO's space weather centres issue advisories for aviation,
one kind of which is for GNSS. The site's `data/swx/index.json` carries `icao_gnss` for each day: true when such an
advisory was in force at any time in the day, false when none was, and null for days before the site kept every
advisory. A day counts when the value is true. Null is "no record", never "no advisory". The record's first complete
day is 11 Dec 2026, one day after the last day of aircraft data in this check. **So this list is empty, and its
outcome is fixed in advance by the minimum in section 4: too few storm days to say.** It is published as that.

**(c) Days at G2 or above, reported only.** The same rule with `g_max` of 2 or more gives 33 days. They are run on
the two severe-share series, with no pass mark and no verdict, to show whether a larger and weaker set of days
looks the same.

## 2. The series

All counts are in **aircraft-cells**: one aircraft in one map cell (H3 resolution 4, about 1,770 km²) on one day.
An aircraft that crosses ten cells counts ten times.

**Severe share.** The share of aircraft with severe GPS error (worse than 93 m): of the aircraft-cells that day,
the percentage in which the aircraft reported a position accuracy of 93 m or worse (NACp below 8) in at least
half of its reports there, after the pipeline's own exclusions. Read from each day's `<day>.map.json` in this repo's `pnt-data-YYYY-MM` releases (columns
`aircraft` and `bad_live`; cells with 3 or more aircraft, as on the map). 434 days have a file.

Two series carry a pass mark:

- **Worldwide:** every cell.
- **High latitude:** cells whose centre lies in 60 to 72° N, 30° W to 20° E (Iceland, the Norwegian Sea, Norway
  and Sweden west of 20° E). This is the site's own high-latitude area, drawn to leave out the Baltic and the
  Russian border, where GPS interference is present on most days. Storm effects on the ionosphere are strongest
  at high latitudes, so this series is reported apart from the worldwide one.

The Charts page shows a daily share for the same high-latitude box from all cells, rounded to 0.1. This check
recomputes it from the map files, unrounded, so the two can differ in the first decimal.

Seven more areas are **reported only**, with no mark and no verdict: Kaliningrad and approaches, Gulf of Finland /
Estonia–Russia border, Southern Black Sea offshore Turkey, Western Black Sea coast, Caucasus, Cyprus–Levant and
Strait of Hormuz / Gulf of Oman (the boxes are in the plan file). Interference there changes from day to day for
reasons of its own, so a difference on a handful of storm days would say little, and with seven areas one of them
can look different by chance.

**Position loss.** The share of aircraft heard that sent no GNSS position: of the aircraft-cells in which an
aircraft at 10,000 ft or above was placed at all, the percentage in which it was placed only by multilateration
(ground receivers timing its signal) and sent no position of its own (`docs/validation/position-loss.md`). Read
from each day's `<day>.loss_daily.parquet` (columns `heard` and `mlat_only`), worldwide and for the high-latitude
box. These files exist from 11 Oct 2026: 61 days. The last G3 day was 10 Oct 2026, the day before the first file.
**So no G3 day has a position-loss value, and this outcome is also fixed in advance: too few storm days to say.**

**Aircraft-cells beside every share.** For each series the same comparison is run on the number of aircraft-cells
(the share's denominator), as a percentage of its baseline. It carries no mark. It is there because a share can
change when the aircraft counted change: fewer flights, flights routed elsewhere, or less coverage.

## 3. The comparison

1. **Days without a value.** Four days with a known gap in the adsb.lol archive have no value: 31 Dec 2025 and
   6 May 2026 (no archive), 5 May 2026 (empty) and 7 May 2026 (about 6 hours missing). A day whose worldwide
   aircraft-cell count is under 70% of the median of the other days within 14 days has no value in any region
   either: a drop that large is a gap in the source, and a share from part of a day is not comparable. A region's
   day needs at least 50 aircraft-cells, the floor the site uses for an area's share.
2. **Ordinary days.** Every listed storm day and the 2 days before and after each one are set aside. All other
   days with a value are ordinary days.
3. **Each storm day against its own weekday.** A storm day's baseline is the median of the ordinary days exactly
   1, 2, 3 and 4 weeks before it and 1, 2, 3 and 4 weeks after it. It needs at least 2 before and 2 after; a storm
   day without them is left out and named. The storm day's **difference** is its value minus that baseline, in
   percentage points (0.1 point is one aircraft-cell in a thousand).
4. **Episodes.** Storm days at most 2 days apart are one episode, and its difference is the mean over its days.
   Neighbouring days are not independent, so the episode is the unit.
5. **The statistic** is the median of the episode differences: the typical episode, which one unusual day cannot
   decide.

Why the same weekday, before and after: these series have a weekly pattern (worldwide, the severe share is higher
at weekends by about as much as it usually differs from one day to the next), and several of them drift over
months. Days on both sides of the storm day cancel a steady drift; the same weekday cancels the weekly pattern. The
site's own baseline for an area, the median of the 30 days before, would carry both into the difference.

## 4. The test and the pass marks

**The test.** If storm days were like other days, the statistic should look like the same statistic on ordinary
days. So each real episode is replaced by a stand-in of the same length, starting on the same weekday, on ordinary
days within 8 weeks of the real one, and the statistic is computed in the same way. This is done 10,000 times
(random seed 20261211). **p** is the share of those placements whose statistic was as far from zero as the real
one, in either direction: (1 + that number) / 10,001. The **limit** is the size the real statistic would have
needed for p to reach 0.025: a shift smaller than the limit is one this check could not have told from ordinary
days. The stand-ins are kept near the real episode in the calendar because a series' level and its restlessness
change over the year.

**Minimum.** A verdict needs at least **7 usable episodes**. With fewer the result is "too few storm days to say",
and no shift, p or limit is given. (Seven is the fewest for which a set of episodes that all differ in the same
direction reaches the 0.025 level in a two-sided sign test: 2 / 2^7 = 0.016; six give 0.031.)

**Pass mark.** A series **moved** on storm days when both hold:

- p is 0.025 or less (two series are tested on the G3 list, so each is held to half of 0.05), and
- the statistic is at least **0.1 percentage points** from zero. That is the smallest step in which the site
  prints a share. Worldwide the severe share is usually near 0.37% (the median of all days), so the mark is about
  a quarter of its usual level; in the high-latitude area the usual level is 0.14%, and for position loss 0.83%
  worldwide and 0.38% at high latitude.

Anything else with 7 or more episodes is **did not move**, with the shift, p and the limit beside it. If p is
0.025 or less and the shift is under the mark, that is said. If the limit is above the mark, the check could not
have seen a shift as small as the mark, and that is said too.

Reported with every tested series, without a mark: the mean of the episode differences, the number of episodes
above and below zero with an exact sign test, the statistic with each episode left out in turn, and each storm
day's value, baseline and difference.

## 5. Sample size, and what was looked at before this was fixed

- **Severe share, G3 list:** 11 of the 12 days are usable, in 7 episodes. 2 Oct 2025 is left out by step 3: the
  data begin on 1 Oct 2025, so it has no weekday before it. Seven episodes is exactly the minimum: if the run
  finds one fewer, the outcome is "too few storm days to say".
- **Severe share, G2 list:** 30 of 33 days, in 19 episodes.
- **Position loss:** no usable G3 day. **ICAO advisories:** no listed day.
- Before the plan was fixed, the series were looked at only with all days pooled: each series' median level, the
  usual size of its day-to-day differences, its weekday pattern and its daily counts. The storm-day lists were
  laid over the calendar only to count the days above. No value on a storm day was set against another day's.
- The site already shows two days of these lists among its reviewed case days, labelled as storm days: 12 Nov 2025
  and, on the G2 list, 18 Oct 2025. What those pages say was not used here. Both days stay in the lists, because
  the rule decides which days count; the statistic with each episode left out shows what 12 and 13 Nov 2025 alone
  contribute.
- Seen while counting: on the data as fetched on 11 Dec 2026 the low-count rule of step 1 removes seven days
  (23 Jan, 24 Mar, 1 Apr, 30 Apr, 11 Jun, 1 Aug and 9 Aug 2026). None is a listed storm day. Three of them fall one
  or two days after a listed day: 23 Jan and 24 Mar after G3 days, 9 Aug after a G2 day. This check does not test
  whether that is chance. It is written down here so that it is not lost, and it is not part of any verdict.

## 6. What will be published, and what the check does not say

Every list and series is published with its outcome in this record, in the result file and on the site's
Validation page, including the outcomes fixed in advance.

- **Too few storm days to say:** the count of usable episodes and the minimum.
- **Did not move:** the shift in percentage points, the number of storm days and episodes, p, and the limit, so
  that a reader sees what size of shift the check could have missed.
- **Moved:** by how much the series was different on storm days, and that this check cannot tell why. Before that
  difference could be read as an effect on receivers, at least these would have to be ruled out: fewer or
  different aircraft flying, aircraft routed away from high latitudes, a change in which aircraft the ground
  receivers heard, the behaviour of particular avionics, and GPS interference that happened on the same days.

What the check does not say, whatever the result:

- It does not say that storms cause or do not cause GPS errors in aircraft. "Did not move" means a shift of the
  limit's size or more was not present in these daily series on these days.
- A day is a coarse unit. A storm that lasted three hours is one day here, and an effect confined to those hours,
  or to the night side, or to a few cells, is diluted in a daily worldwide share.
- The severe share counts aircraft that kept sending a position. Aircraft that stopped are what position loss
  counts, and position loss has no storm day yet.
- Kp is a global index. It does not say where or when the ionosphere was disturbed.
- Eleven days in seven episodes is a small sample from one year near the peak of the solar cycle.

## 7. Result

To come: the check had not been run when this file was first committed.
