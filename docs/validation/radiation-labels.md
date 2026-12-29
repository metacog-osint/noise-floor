# Radiation labels: a check against past events

The space weather file (`site/data/swx/current.json`, key `radiation`) writes two labels from ground neutron monitor
count rates by fixed rules: **possible ground level enhancement** and **Forbush decrease**. This note records how the
rules behaved when replayed on the two stations' own archived records, and on archived satellite proton records. Code:
`tools/swx_radiation.py` (`rises`, `decrease`, `forbush`, `proton_check`, `GLE_RULE`, `FORBUSH_RULE`). Checked
11 Dec 2026; the proton condition was checked and changed on 28 Dec 2026. From 29 Dec 2026 the file reads four
stations: Oulu, Dome C, South Pole and Thule (section "Four stations in the file").

Data: Oulu and Dome C neutron monitors, pressure- and efficiency-corrected count rates from the Oulu Cosmic Ray
Station's query service (cosmicrays.oulu.fi; Sodankyla Geophysical Observatory, University of Oulu; Dome C data
obtained due to support of the French-Italian Concordia Station, IPEV program n903 and PNRA Project LTCPAA
PNRA14_00091). None of the station data is kept in this repository; the replay can be repeated from the same service.

## The rules

**Rise at one station.** Six consecutive 5-minute means of the 1-minute count rate, each at least 1.5 times the
scatter above the station's level before, and averaging at least 1.5% above it. The level before is the median of the
5-minute means over the 3 hours ending 15 minutes earlier; the scatter is 1.4826 times the median absolute deviation
of those means.

**Possible ground level enhancement.** Rises at two or more different sites, one of them near sea level, that begin
within 60 minutes of each other, with GOES protons at 100 MeV and above at 1 pfu or more between 1 hour before and
6 hours after. Until 28 Dec 2026 the proton condition was 10 pfu at 10 MeV and above (NOAA's S1 level); the section
"The proton condition" below gives the reason for the change. This follows the formal definition quoted by the international GLE database
(gle.oulu.fi; Poluianov et al., 2017): "A GLE event is registered when there are near-time coincident and
statistically significant enhancements of the count rates of at least two differently located neutron monitors
including at least one neutron monitor near sea level and a corresponding enhancement in the proton flux measured by a
space-borne instrument(s)".

**Forbush decrease.** The mean of a station's newest 24 hourly values is 3% or more below its usual level (the median
of its hourly values over the 27 days before those 24 hours), at two or more stations, each for 2 days or more.

## Rises: known events

One-minute records of both stations, three UTC days around each date. Times are UTC. "Peak" is the highest 5-minute
mean above the level before.

| Date | Oulu | Dome C | Two-station rise found |
|---|---|---|---|
| 10 Sep 2017 | from 16:30, peak 5.5% | from 16:45, peak 12.7% | yes |
| 28 Oct 2021 | none (its 5-minute means stayed 1 to 2.8% up, inside the scatter) | from 16:50, peak 6.9% | **no**: one station only |
| 11 May 2024 | from 02:20, peak 6.0% | from 02:05, peak 6.6% | yes |
| 11 Nov 2025 | from 10:15, peak 68.3% | from 10:35, peak 57.3% | yes |

The rule missed the weak event of 28 Oct 2021 with these two stations. A first version of the rule (three consecutive
5-minute means at least 2% and three times the scatter above) also missed 11 May 2024, so the slower rule above was
kept. The GOES proton condition was not part of this replay; it was replayed on 28 Dec 2026 (below). The list of confirmed events at gle.oulu.fi was not read for this check; the four
dates are events reported as ground level enhancements.

## Rises: quiet days and storm days

| Period | Oulu | Dome C | Two-station rise found |
|---|---|---|---|
| 11 Nov to 10 Dec 2026 (30 days, calm) | none | none | no |
| 9 to 13 Oct 2024 (strong geomagnetic storm) | none | none | no |
| 31 May to 4 Jun 2025 (deep Forbush decrease) | 1 Jun 16:20 (6.5%), 2 Jun 20:00 (10.6%) | 1 Jun 18:40 (9.6%), 3 Jun 20:00 (3.6%) | no: the nearest pair begins 2 h 20 min apart |
| 12 to 16 Nov 2025 (Forbush decrease after the 11 Nov event) | 12 Nov 10:35 (4.2%), 13 Nov 11:00 (4.7%) | none | no |

Single-station rises do happen inside a Forbush decrease, when the level recovers in steps and the daily wave is
larger than usual. That is why one station alone is listed and never labelled. The pair of 1 Jun 2025 shows how close
a storm can come to the 60-minute window; the proton condition is the second guard there, and the replay below
shows that the first version of it would not have held.

## Five stations: a replay before adding three more

Checked 28 Dec 2026. The same rise rule, unchanged, on the same periods, with three more stations read from NMDB's
archive (NEST, pressure- and efficiency-corrected 1-minute counts): South Pole (2,820 m, cutoff 0.1 GV), Thule (26 m,
0.3 GV) and Jungfraujoch (3,570 m, 4.5 GV). These three do not feed the file; this replay is the test of whether they
should. Each cell is the start of the station's rise and its peak. "Pairs" are rises at two different sites that begin
within 60 minutes of each other. The GOES proton condition was again not part of the replay.

| Period | Oulu | Dome C | South Pole | Thule | Jungfraujoch | Pairs |
|---|---|---|---|---|---|---|
| 10 Sep 2017 | 16:30, 5.5% | 16:45, 12.7% | 16:25, 5.9% | 17:30, 7.3% | 04:55, 4.4% (11 hours earlier) | yes: South Pole, Oulu, Dome C, Thule |
| 28 Oct 2021 | none | 16:50, 6.9% | 15:45, 5.2% | 16:25, 3.2% | none | yes: South Pole with Thule, Thule with Dome C |
| 11 May 2024 | 02:20, 6.0% | 02:05, 6.6% | 01:55, 8.1% | 01:45, 6.7% | 01:50, 4.2% | yes: all five |
| 11 Nov 2025 | 10:15, 68.3% | 10:35, 57.3% | 10:10, 121.8% | 10:35, 22.0% | 10:20, 8.0% | yes: all five |
| 9 to 13 Oct 2024 (strong geomagnetic storm) | none | none | 10 Oct 20:05, 3.9%; 11 Oct 01:25, 5.3% | 11 Oct 02:10, 3.5% | 10 Oct 18:40, 4.5%; 11 Oct 01:40, 4.7% | **yes: South Pole, Jungfraujoch and Thule from 01:25 on 11 Oct** |
| 31 May to 4 Jun 2025 (deep Forbush decrease) | 1 Jun 16:20, 6.5%; 2 Jun 20:00, 10.6% | 1 Jun 18:40, 9.6%; 3 Jun 20:00, 3.6% | three rises, 2.8 to 4.3% | three rises, 2.4 to 4.6% | four rises, 2.9 to 7.6% | **yes: South Pole with Thule (1 Jun 12:15), Oulu with Jungfraujoch (1 Jun 16:20 and 2 Jun 20:00)** |
| 12 to 16 Nov 2025 (Forbush decrease) | 12 Nov 10:35, 4.2%; 13 Nov 11:00, 4.7% | none | 13 Nov 18:45, 10.2% | 13 Nov 12:15, 3.8%; 14 Nov 09:50, 8.7% | 12 Nov 08:00, 7.0%; 13 Nov 01:45, 2.3% | no |
| 11 Nov to 10 Dec 2026 (30 days, calm) | none | none | none | none | none | no |

What this shows:

- South Pole and Thule find the weak event of 28 Oct 2021 that Oulu and Dome C missed, and Thule is near sea level, as
  the formal definition asks. Both report within about 20 minutes, where Dome C runs about a day behind.
- With five stations the two-station condition is met on storm days that were not ground level enhancements: 11 Oct
  2024 and 1 to 2 Jun 2025. With two stations it was not.
- Whether the proton condition would have stopped those labels was not tested in this replay. The next section tests
  it.
- Jungfraujoch, at a cutoff of 4.5 GV, rose in the two strongest events only and showed the most rises on other days.

Data for this section: NMDB (www.nmdb.eu). We acknowledge the NMDB database www.nmdb.eu, founded under the European
Union's FP7 programme (contract no. 213007) for providing data. The neutron monitor data from South Pole are provided
by the University of Wisconsin, River Falls. The neutron monitor data from Thule are provided by the University of
Delaware Department of Physics and Astronomy and the Bartol Research Institute. Jungfraujoch neutron monitor data were
kindly provided by the Physikalisches Institut, University of Bern, Switzerland. None of the station data is kept in
this repository.

## The proton condition: a replay on archived GOES data

Checked 28 Dec 2026. The window of the rule (1 hour before to 6 hours after the first rise) was read from archived
5-minute GOES proton records for the four events and for the three station pairs on storm days found above.

Data: for 2017, NOAA's own integral channels from GOES-15 (`g15_epead_cpflux_5m`, mean of the east and west
detectors). For 2021 to 2025, the GOES-16 and GOES-18 SGPS level 2 five-minute averages (`sgps-l2-avg5m`), which carry
13 differential channels from 1 to 390 MeV and one integral channel above 500 MeV but no integral channel at 10 or
100 MeV. For those years each figure is this note's own sum over the channels and is given as a range: the low end
counts only whole channels above the energy and the channel above 500 MeV, and the high end fills the gaps between
channels along a straight line in log flux against log energy. They are not NOAA's integral product, which the live
file reads. Both sets are from NOAA's National Centers for Environmental Information. Flux is in pfu.

| Case, first rise (UTC) | 10 MeV and above, highest in the window | 100 MeV and above, 3 hours before | 100 MeV and above, highest in the window | At 1 pfu or more |
|---|---|---|---|---|
| Event, 10 Sep 2017 16:25 | 717 | 0.05 | 57 | yes, from 16:25 |
| Event, 28 Oct 2021 15:45 | 20 to 22 | 0.44 to 0.47 | 4.8 to 7.1 | yes, from 16:35 |
| Event, 11 May 2024 01:45 | 43 to 55 | 0.17 to 0.18 | 3.4 to 5.0 | yes, from 02:20 |
| Event, 11 Nov 2025 10:10 | 95 to 104 | 0.15 to 0.17 | 17 to 23 | yes, from 10:25 |
| Storm-day pair, 11 Oct 2024 01:25 | 9.3 to 18 | 0.19 to 0.24 | 0.20 to 0.23 | no |
| Storm-day pair, 1 Jun 2025 12:15 | 153 to 299 | 0.17 to 0.20 | 0.18 to 0.20 | no |
| Storm-day pair, 1 Jun 2025 16:20 | 28 to 47 | 0.14 to 0.16 | 0.18 to 0.19 | no |
| Storm-day pair, 2 Jun 2025 20:00 | 2.2 to 3.9 | 0.15 to 0.16 | 0.18 to 0.19 | no |

Findings:

- The first proton condition, 10 pfu at 10 MeV and above, was met in all four events. It was also met for both pairs of
  1 Jun 2025, and the pair of 11 Oct 2024 lies across the 10 pfu line in this note's estimate. It would have stopped
  only the pair of 2 Jun 2025. A radiation storm keeps that channel above 10 pfu for days, so it says little about one
  hour within the storm.
- Protons at 100 MeV and above reached at least 3.4 pfu in every event, within 50 minutes of the first rise, and stayed
  at 0.24 pfu or less for every storm-day pair. That is the channel's level with no event: NOAA's own live values for
  21 to 28 Dec 2026, a calm week, ran between 0.2 and 0.3 pfu. The rule now asks for 1 pfu at 100 MeV and above, the
  level at which NOAA issues its own 100 MeV proton alert, and reports the 10 MeV value beside it.
- With that condition and five stations, the replays together give a label for each of the four events and none for
  the three storm-day pairs or the calm month.

Limits of this replay: four events and three false pairs are a small sample. After an event the 100 MeV channel stays
above 1 pfu for a day or two (to 20:45 on 29 Oct 2021 and 22:00 on 12 Nov 2025), so a storm-day pair in that time
would still be labelled. None occurred in the 12 to 16 Nov 2025 replay. The live file reads hourly maxima of NOAA's
integral values, which this replay could only estimate for 2021 to 2025.

## Four stations in the file

Decided 29 Dec 2026, from the two replays above and the one below.

- **South Pole and Thule were added.** They find the weak event of 28 Oct 2021, Thule is near sea level, and both
  report within about 20 minutes, so a pair of rises can be judged the same hour and no longer waits a day for Dome C.
- **Jungfraujoch was left out.** At a cutoff of 4.5 GV it rose in the two strongest events only, and it showed the most
  rises on days without an event.
- **The rise rule is unchanged.** Without Jungfraujoch the stations still pair on two storm days that were not events
  (South Pole with Thule on 11 Oct 2024 and on 1 Jun 2025). The proton condition keeps those from a label: protons at
  100 MeV and above stayed at 0.24 pfu or less. The four events and the three storm-day pairs were not run again as
  one replay of the final station list. The statement rests on the two tables above read together.
- **The decrease rule was replayed on four stations** (below) and reads: two or more stations at different sites, each
  in a decrease for 2 days or more. The file's `days` is the time for which two stations have both been in a decrease.
- **Hourly values for South Pole and Thule** are NMDB's hourly means of its 1-minute table. Its table of validated
  hourly values ended on 27 and 28 Jul 2026 for these two stations when it was read on 29 Dec 2026, so it cannot feed
  a current file. Over the hours both tables hold between 20 and 28 Jul 2026 the two agree within 0.2% for South Pole
  (192 hours). For Thule only 66 hours are in both, and they differ by up to 2.4%.

## Forbush decrease: four stations replayed

Checked 29 Dec 2026. Hourly records of all four stations from 1 May 2025 to 10 Dec 2026, the rule evaluated once a day
at 00:00 UTC from 5 Jun 2025 (555 days). South Pole and Thule: NMDB's validated hourly table to late July 2026 and its
hourly means of the 1-minute table after that. The two-station column is the same rule on Oulu and Dome C alone.

| Days labelled, four stations | Days labelled, Oulu and Dome C alone | Lowest hour: Oulu, Dome C, South Pole, Thule |
|---|---|---|
| 5 to 9 Jun 2025 (the replay starts on 5 Jun) | 5 to 9 Jun | 82.9%, 78.7%, 81.5%, 84.5% |
| 31 Aug to 6 Sep 2025 | 2 to 6 Sep | 93.7%, 90.8%, 91.6%, 93.5% |
| 7 to 11 Nov 2025 | 8 to 11 Nov | 90.0%, 85.9%, 87.4%, 89.9% |
| 14 to 19 Nov 2025 | 14 to 18 Nov | 87.0%, 83.2%, 84.5%, 85.5% |
| 21 to 26 Jan 2026 | 24 to 26 Jan | 79.0%, 77.8%, 77.5%, 80.0% |
| 4 to 6 Apr 2026 | 5 to 6 Apr | 95.0%, 92.8%, 93.3%, 94.4% |
| 6 Jul 2026 | 6 Jul | 94.4%, 92.2%, 93.8%, 93.7% |

- Four stations label the same seven periods as two and no other period. They label eight more days: seven at the start
  of a period and one at its end (19 Nov 2025).
- In January 2026 the label comes three days sooner, because Dome C had no usual level then and South Pole and Thule
  stood in for it.
- No day labelled with two stations lost its label with four.
- A decrease was under way at two stations, not yet 2 days old, on 30 Aug, 8 Sep, 6 Nov and 13 Nov 2025 and 5 Jul 2026.
  One station alone met the rule on 8 days (Dome C on 4, South Pole on 4). Nothing was labelled on those.
- A station had no usual level or no recent record on 45 of the 555 days for Dome C, 35 for Thule and 1 for South
  Pole. The rule then works from the stations that remain.

The table of the next section, from the earlier replay, lists every day on which Oulu and Dome C were both in a
decrease, labelled or not. Its September row therefore includes 8 Sep 2025, a one-day drop that was not labelled, when
the lowest hours were 87.6% at Oulu, 74.2% at Dome C, 75.0% at South Pole and 86.8% at Thule. Data for South Pole and Thule: NMDB (www.nmdb.eu). We acknowledge the NMDB database www.nmdb.eu, founded
under the European Union's FP7 programme (contract no. 213007) for providing data. The neutron monitor data from South
Pole are provided by the University of Wisconsin, River Falls. The neutron monitor data from Thule are provided by the
University of Delaware Department of Physics and Astronomy and the Bartol Research Institute.

## Forbush decrease: 18 months replayed with two stations

Hourly records of both stations from 1 May 2025 to 10 Dec 2026, the rule evaluated once a day at 00:00 UTC. Days on
which both stations were in a decrease:

| Days (both stations) | Lowest hour, Oulu | Lowest hour, Dome C |
|---|---|---|
| 5 to 9 Jun 2025 (the replay starts on 5 Jun) | 82.9% | 78.7% |
| 1 to 6 Sep and 8 Sep 2025 | 87.6% | 74.2% |
| 7 to 11 Nov 2025 | 90.0% | 85.9% |
| 13 to 18 Nov 2025 | 87.0% | 83.2% |
| 24 to 26 Jan 2026 (Oulu alone from 21 Jan, lowest hour 79.0%) | 79.2% | 77.8% |
| 5 to 6 Apr 2026 | 95.0% | 92.8% |
| 5 to 6 Jul 2026 | 94.4% | 92.2% |

Dome C alone met the rule on 9 other days (29 to 31 Aug, 6 Nov, 19 Nov and 5 Dec 2025, 4 Apr and 10 to 11 Sep 2026)
and Oulu alone on 21 to 23 Jan 2026; nothing was labelled on those. The replay did not check each period against a catalogue of
interplanetary coronal mass ejections.

## Limits

- Four stations, three of them polar. A rise needs one of the two stations near sea level, Oulu or Thule, so an
  event that only the high stations see is not labelled. Dome C's values arrive about a day late. The file says how
  far the judgment reaches (`judged_to`, the newest minute that two stations both have).
- After a real event the 100 MeV proton channel stays above 1 pfu for a day or two. A pair of rises on a storm day in
  that time would still be labelled.
- NMDB's site stopped answering the collector's address once, on 11 Dec 2026, after three page reads. When it does
  not answer, South Pole and Thule read "no current reading" and the labels work from Oulu and Dome C.
- Real-time values are unchecked by the stations.
- The label is this file's own. It is not a confirmed event, and it is not a statement about dose.
