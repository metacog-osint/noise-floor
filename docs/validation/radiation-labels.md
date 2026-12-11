# Radiation labels: a check against past events

The space weather file (`site/data/swx/current.json`, key `radiation`) writes two labels from ground neutron monitor
count rates by fixed rules: **possible ground level enhancement** and **Forbush decrease**. This note records how the
rules behaved when replayed on the two stations' own archived records. Code: `tools/swx_radiation.py` (`rises`,
`decrease`, `GLE_RULE`, `FORBUSH_RULE`). Checked 11 Dec 2026.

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
within 60 minutes of each other, with GOES protons at 10 MeV and above at 10 pfu or more (NOAA's S1 level) between
1 hour before and 6 hours after. This follows the formal definition quoted by the international GLE database
(gle.oulu.fi; Poluianov et al., 2017): "A GLE event is registered when there are near-time coincident and
statistically significant enhancements of the count rates of at least two differently located neutron monitors
including at least one neutron monitor near sea level and a corresponding enhancement in the proton flux measured by a
space-borne instrument(s)".

**Forbush decrease.** The mean of a station's newest 24 hourly values is 3% or more below its usual level (the median
of its hourly values over the 27 days before those 24 hours), at two stations, for 2 days or more.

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
kept. The GOES proton condition was not part of this replay: it was tested with made-up series only
(`tests/test_swx_radiation.py`). The list of confirmed events at gle.oulu.fi was not read for this check; the four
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
a storm can come to the 60-minute window; the proton condition is the second guard there.

## Forbush decrease: 18 months replayed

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

- Two stations. A weak event that only high polar stations see is not labelled, and Dome C's values arrive about a day
  late, so a two-station rise is usually judged a day after it happens. Until then the file says how far the judgment
  reaches (`judged_to`) and lists the single-station rise.
- Real-time values are unchecked by the stations.
- The label is this file's own. It is not a confirmed event, and it is not a statement about dose.
