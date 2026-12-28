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

1. **Days without a value.** Four days with a known gap in the adsb.lol archive had no value: 31 Dec 2025 (published on 28 Dec 2026, after this run) and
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

**Run on 11 Dec 2026, started at 20:01:10 UTC, after sections 1 to 6, the plan file, the tool and its tests were
committed and pushed (commit `1be80e6`, 20:01:02 UTC).** The run used the plan file as committed (SHA-256 `7ffb7ad4…e78653`). Nothing in the
plan was changed afterwards and there is no deviation to report: the storm-day lists recomputed from the live files
matched the plan's, 434 days had a map file, and the low-count rule removed the seven days named in section 5.

| List and series | Usable storm days | Outcome |
|---|---|---|
| G3 or above: severe share, worldwide | 11 days in 7 episodes | **Did not move.** On storm days the share was 0.009 percentage points above the same weekdays around them (median of the episodes), on a usual level near 0.37%. Stand-in episodes on ordinary days were that far from zero in 64% of placements (p = 0.64). The check would have called a shift of 0.043 points or more |
| G3 or above: severe share, high latitude | 11 days in 7 episodes | **Moved, by the mark set in advance.** On storm days the share was 0.18 percentage points above the same weekdays around them (median of the episodes); those weekdays stood at 0.04 to 0.40%. Stand-in episodes were that far from zero in 1.3% of placements (p = 0.013; the mark was 0.025, and 0.1 points). This check cannot say why |
| G3 or above: position loss, worldwide and high latitude | none | **Too few storm days to say.** The files begin on 11 Oct 2026 and no day since has reached G3 |
| ICAO GNSS advisory days: every series | none | **Too few storm days to say.** The record of advisories begins on 11 Dec 2026, after the last day of aircraft data |

"Moved" is the name the plan gave to an outcome before the run. It means the series was different on those days by
at least the mark, more often than stand-in days were. It is not a finding that storms degrade aircraft GPS, and
section 7.2 lists why this particular difference is a weak one.

The full output is `docs/validation/swx-storm-days-result.json`: every list and series, each storm day's value,
baseline and difference, and the daily counts the run rests on. A test in `tests/test_swx_storm_check.py`
recomputes every result from those counts and the plan.

![Each storm episode's difference in the severe share, worldwide and at high latitude, with the median of the episodes and the range of the same median on ordinary days](img/swx_storm_days.png)

*Each dot is one storm episode: its share of aircraft with severe GPS error minus the same weekdays in the four
weeks before and after. The diamond is the median of the seven. The bar is where that median fell in 97.5% of
10,000 placements of the same episodes on ordinary days. Note the two scales: the lower panel's is ten times the
upper's.*

### 7.1 Worldwide: did not move

| Day | Aircraft-cells | With severe GPS error | Share | Baseline | Difference, points |
|---|---|---|---|---|---|
| 2 Oct 2025 | 2,464,272 | 7,755 | 0.315% | none | left out: the data begin the day before |
| 6 Nov 2025 | 2,350,123 | 6,558 | 0.279% | 0.301% | −0.022 |
| 12 Nov 2025 | 2,152,918 | 7,109 | 0.330% | 0.318% | +0.012 |
| 13 Nov 2025 | 2,286,199 | 7,151 | 0.313% | 0.320% | −0.007 |
| 3 Dec 2025 | 2,184,756 | 6,458 | 0.296% | 0.344% | −0.048 |
| 19 Jan 2026 | 2,195,842 | 7,795 | 0.355% | 0.369% | −0.014 |
| 20 Jan 2026 | 2,090,373 | 7,712 | 0.369% | 0.378% | −0.009 |
| 21 Jan 2026 | 2,026,367 | 8,180 | 0.404% | 0.354% | +0.050 |
| 21 Mar 2026 | 2,287,913 | 10,943 | 0.478% | 0.407% | +0.072 |
| 22 Mar 2026 | 2,336,003 | 10,975 | 0.470% | 0.425% | +0.044 |
| 4 Jul 2026 | 2,360,636 | 10,722 | 0.454% | 0.421% | +0.033 |
| 10 Oct 2026 | 2,502,188 | 10,146 | 0.406% | 0.388% | +0.018 |

| Episode | Difference, points | Aircraft-cells against their baseline |
|---|---|---|
| 6 Nov 2025 | −0.022 | −2.2% |
| 12 to 13 Nov 2025 | +0.002 | −1.9% |
| 3 Dec 2025 | −0.048 | −0.6% |
| 19 to 21 Jan 2026 | +0.009 | −1.6% |
| 21 to 22 Mar 2026 | +0.058 | +2.0% |
| 4 Jul 2026 | +0.033 | −6.3% |
| 10 Oct 2026 | +0.018 | +0.4% |

- Median +0.009 points, mean +0.007. Five episodes above zero and two below (sign test p = 0.45). With each
  episode left out in turn the median stays between +0.006 and +0.013.
- The limit was 0.043 points, about an eighth of the series' usual level. A worldwide shift smaller than that on
  these 11 days is one this check could not have told from ordinary days. One aircraft-cell in 2,300 is 0.043
  points.
- The number of aircraft-cells on storm days was 1.6% under its baseline at the median, which ordinary days match
  (p = 0.41).

### 7.2 High latitude (60 to 72° N, 30° W to 20° E): moved, by the mark set in advance

| Day | Aircraft-cells | With severe GPS error | Share | Baseline | Difference, points |
|---|---|---|---|---|---|
| 2 Oct 2025 | 9,916 | 32 | 0.323% | none | left out: the data begin the day before |
| 6 Nov 2025 | 8,234 | 1 | 0.012% | 0.093% | −0.081 |
| 12 Nov 2025 | 7,859 | 5 | 0.064% | 0.035% | +0.028 |
| 13 Nov 2025 | 7,900 | 0 | 0.000% | 0.070% | −0.070 |
| 3 Dec 2025 | 9,728 | 22 | 0.226% | 0.047% | +0.179 |
| 19 Jan 2026 | 8,736 | 2 | 0.023% | 0.397% | −0.374 |
| 20 Jan 2026 | 8,614 | 26 | 0.302% | 0.391% | −0.089 |
| 21 Jan 2026 | 9,393 | 110 | 1.171% | 0.157% | +1.014 |
| 21 Mar 2026 | 8,522 | 55 | 0.645% | 0.143% | +0.502 |
| 22 Mar 2026 | 11,010 | 72 | 0.654% | 0.143% | +0.511 |
| 4 Jul 2026 | 9,351 | 44 | 0.470% | 0.273% | +0.198 |
| 10 Oct 2026 | 14,199 | 26 | 0.183% | 0.089% | +0.094 |

| Episode | Difference, points | Aircraft-cells against their baseline |
|---|---|---|
| 6 Nov 2025 | −0.081 | −5.7% |
| 12 to 13 Nov 2025 | −0.021 | −8.5% |
| 3 Dec 2025 | +0.179 | +11.2% |
| 19 to 21 Jan 2026 | +0.184 | +4.6% |
| 21 to 22 Mar 2026 | +0.506 | +5.1% |
| 4 Jul 2026 | +0.198 | −5.0% |
| 10 Oct 2026 | +0.094 | +19.2% |

Median +0.18 points (+0.1795), mean +0.15. The same median for stand-in episodes on ordinary days was typically
0.03 points from zero and reached 0.16 in 2.5% of placements; it was as far out as the real one in 1.3%. Both parts
of the mark are met, so the outcome is "moved".

What that outcome rests on, and why it should be read with care:

- **The numbers are small.** This area has about 10,000 aircraft-cells a day (7,900 to 14,200 on these storm
  days), and on a usual day 15 of them carry severe GPS error. A difference of 0.18 points is 18 aircraft-cells in
  10,000. An aircraft counts once in every cell it crosses, so a few aircraft crossing the area can make a
  difference of that size.
- **The episodes do not all agree.** Five are above zero and two below (sign test p = 0.45, which is unremarkable).
  The outcome comes from the size of the five, not from their number.
- **Days inside one episode disagree.** In the 19 to 21 Jan 2026 episode the three days stood at −0.37, −0.09 and
  +1.01 points. The largest single difference of all, 21 Jan 2026 (110 aircraft-cells), is the third day of that
  episode.
- **The days with the highest Kp are not the ones that stand out.** 12 Nov 2025 and 19 Jan 2026, the two days
  with the highest Kp (8.67), stood at +0.03 and −0.37 points.
- **The check was at its edge.** Seven episodes is the minimum the plan allowed. The limit (0.16 points) is above
  the mark (0.1), so the check could not have seen a shift between the two, and the median found is just past the
  limit. With each episode left out in turn the median is between +0.14 and +0.18.
- **The aircraft counted did not change in number.** Aircraft-cells in the area were 4.6% over their baseline at
  the median, which ordinary days match (p = 0.42). That says nothing about which aircraft they were.

**This check cannot tell why the series was different.** Before the difference could be read as an effect of the
storms on aircraft receivers, at least these would have to be ruled out: different aircraft or routes on those days
(airlines can move flights off polar routes during space weather, for radio and radiation reasons), a change in which
aircraft the ground receivers heard, the behaviour of particular avionics that report a degraded position for
longer than others, GPS interference in or near the area on the same days, and chance in a series this small. None
of these was tested here.

The earlier case study on the site's Validation page ("Storms separate from jamming") found the 93 m measure flat
on 12 Nov 2025. This check agrees for that episode: 12 to 13 Nov 2025 stood at +0.00 points worldwide and −0.02 at
high latitude.

### 7.3 Reported only: no mark, no verdict

**G2 or above** (30 of 33 days usable, in 19 episodes; 1, 2 and 18 Oct 2025 left out for lack of earlier days):

| Series | Median difference, points | p | Limit, points | Episodes above / below zero |
|---|---|---|---|---|
| Severe share, worldwide | +0.009 | 0.39 | 0.026 | 11 / 8 |
| Severe share, high latitude | +0.094 | 0.019 | 0.085 | 12 / 7 |

The wider list reads the same way as the G3 list: nothing worldwide, and a higher share at high latitude of about
half the size. The G3 days are part of this list, so it is not an independent confirmation.

**The seven watched areas, G3 list** (11 days in 7 episodes each):

| Area | Median difference, points | p | Limit, points | Episodes above / below zero |
|---|---|---|---|---|
| Kaliningrad and approaches | −2.62 | 0.50 | 10.82 | 3 / 4 |
| Gulf of Finland / Estonia–Russia border | −2.38 | 0.17 | 5.23 | 3 / 4 |
| Southern Black Sea offshore Turkey | +9.23 | 0.16 | 12.92 | 4 / 3 |
| Western Black Sea coast | −0.94 | 0.35 | 1.91 | 1 / 6 |
| Caucasus | +1.02 | 0.82 | 7.44 | 5 / 2 |
| Cyprus–Levant | +0.67 | 0.17 | 1.28 | 6 / 1 |
| Strait of Hormuz / Gulf of Oman | +0.18 | 0.30 | 0.69 | 4 / 3 |

None of the seven stood apart from its ordinary days. Their limits are 0.7 to 13 points: in areas where the share
swings by points from day to day, seven episodes cannot show a small shift.

### 7.4 What the result says

- On the 11 usable days at G3 or above between 6 Nov 2025 and 10 Oct 2026, the worldwide share of aircraft with
  severe GPS error was where it was on the same weekdays around them, to within 0.043 points.
- In the site's high-latitude area the share was higher on those days by 0.18 points at the median, on counts of a
  few tens of aircraft-cells a day. That met the mark set in advance. The cause is not known from this check.
- Position loss and ICAO advisory days could not be checked yet: there are no storm days in either record.
- Nothing here says that storms cause, or do not cause, GPS errors in aircraft.
