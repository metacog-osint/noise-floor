# Polish RTGMS stations: daily readings for each station

**What it measures.** RTGMS is a network of 37 fixed monitoring stations in Poland. Each station has a GNSS receiver, and
24 of them also have a spectrum monitor that reports an alarm level for each minute in four bands (L1, L2, L5 and E6).
This record keeps two daily measures for each station: the minutes at the service's "disturbances" level, and the share
of expected observations that the receiver recorded. A station is one device, so a flagged day is a lead and never an
event.

**Tool:** `tools/rtgms.py`, with tests on invented answers in `tests/test_rtgms.py`. Its `update` command is the daily
step, run from `collectors/run_daily.cmd`: it reads the station table, the year's receiver share and the newest alarm
days, and grades every station-day again. The other commands are started by hand.

**Source:** `rtgms-pl` in `registry/sources.csv`. The daily receiver measures begin on 27 September 2025 and the
spectrum alarm levels on 20 March 2025. The service gives days and minutes in Polish local time. The tool stores them
as given, with each day's UTC offset, and marks the two days a year when the clocks change.

**Files:** readings stay private while the rule is tested. Nothing from this record is on the site or in the feed.

## Rule 0.1

1. **Spectrum.** The measure is the minutes of a local day at level 2 in any band. A day with fewer than 720 minutes
   that carry a level is `no_data`. Ten or more minutes at level 2 flag the day.
2. **Receiver.** The measure is the share of expected observations received. Its normal value is the median of the
   station's previous 28 days with a value. Fewer than 10 such days make the day `no_data`. A value 5 points or more
   below normal flags the day.
3. **Across the country.** A flagged day is `network_wide` when at least half of the stations with a value for that
   measure are flagged on the same day, and at least 5 are. That points to a fault in the service or an effect across
   the country, such as space weather. It is not local interference.
4. **Local.** Any other flagged day is `degraded`. Its reason is `neighbour_agrees` when another station within 150 km
   is flagged on either measure the same day, and `alone` otherwise. A `network_wide` flag at the other station gives
   no support.
5. **Normal.** Any other day with a value is `normal`, which says only that this station's measure stayed near its
   usual level.

The limits were chosen before the history was graded. One case was known when the rule was written: the receiver measure
fell at stations across Poland in late January 2026. Point 3 exists because of that case, so it does not count as a test
of the rule.

## Pass marks

The rule is tested on days that were not used to write it.

- **Controls.** Stations far from Poland's northern and eastern borders should be flagged no more often than stations
  near them when aircraft show no interference in the area.
- **Agreement.** On days when aircraft show a major event within 60 km of a station, the station should be flagged more
  often than on other days. The test reports hits, misses and false alarms.
- **Two measures.** The share of spectrum-flagged days that the receiver measure also flags is reported, with no pass
  mark, because jamming outside the bands a receiver uses would not lower its share.

## What it cannot show

- It cannot locate a transmitter or name a cause. A spectrum alarm can come from a nearby legal emitter or a fault.
- A ground station hears a jammer only within a few tens of kilometres, so a quiet station does not cancel an aircraft
  reading above it.
- A missing day is missing. It is never read as a quiet day.
- The service does not publish how it sets its alarm levels, so this record relies on the operator's own levels.
