# Buses in Israel: false GPS positions on the ground

**What it measures.** Buses in Israel report their position to the Ministry of Transport's real-time feed. When their
GPS receivers are spoofed, many buses report the same false place at once, such as the airport at Amman or Beirut. This
record counts those buses each hour. It shows where buses were when they received false signals. It does not locate a
transmitter, and it names no cause.

**Tool:** `tools/ground_vehicles.py`, with tests on invented records in `tests/test_ground_vehicles.py`. The history is
made by `.github/workflows/ground-vehicles.yml`, which is started by hand.

**Source:** `hasadna-siri` in `registry/sources.csv`. Hasadna, the Public Knowledge Workshop, keeps one file a minute.
Neither Hasadna nor the Ministry states a licence for the data. The credit line is in every file.

**Files:** release `ground-vehicles-data` holds one zip of day files per month and `ground-vehicles-hours.csv`, a table
of every hour. They are not on the site or in the feed.

## Rule 0.1

1. **Reports.** Drop a report dated more than 2 minutes after the file. Keep each bus's newest report. A report is live
   when it is 5 minutes old or less. An older one repeats an earlier position.
2. **False point.** Take the buses that report a place outside the area the bus network serves. A false point is 5 or
   more of them, from 2 or more operators, within 12 km of one place. The airports at Amman, Beirut and Cairo are
   checked first, and any other place after them.
3. **Hour.** One file is read for each hour, the one for minute 00.
   - `spoofed`: a false point has 5 or more live buses from 2 or more operators.
   - `no_data`: the hour is not spoofed, and the file is missing, unreadable or more than 10 minutes old, or no area
     has 20 buses, or more than half of all reports are late.
   - `not_seen`: any other hour. No false point was found in that file.
4. **Area.** Each bus counts in the H3 resolution 4 cell of its next stop, because its own position may be false. A cell
   is listed when it holds 20 or more buses. It is `spoofed` when 5 or more of them report a false point and 3 of those
   are live.

The limits were chosen on days between January 2022 and December 2026, before this record was made. Many of those days
are in the record too, so the counts below are not a test of the limits.

## Checks on known days

One file at minute 00 was read for each hour.

| Day and hour (UTC) | Result |
|---|---|
| 4 April 2024, 08:00 | 810 of 6,335 buses at the Beirut point, 241 of them live |
| 12 December 2024, 08:00 | 940 of 6,298 buses at the Amman point, 297 of them live |
| 9 May 2025, 08:00 | `no_data`, because the archive has no file for that minute |
| 15 June 2026, 08:00 | 89 of 6,901 buses at the Amman point, 39 of them live |

June 2026 took 701 requests and 86 MB in about 9 minutes. It gave 114 `spoofed` hours, 576 `not_seen` hours and 30
`no_data` hours, 20 of them because the file was missing.

## What it cannot show

- **One minute an hour.** A file missing at minute 00 leaves the hour without data, even when later minutes exist.
  Spoofing that starts and ends between two files is missed. The counts are low estimates.
- **Few buses at night and on Saturdays.** Hours with no area of 20 buses are `no_data`.
- **False places inside the bus network.** A false point near real routes is not separated from real buses.
- **Jamming.** A receiver that loses GPS stops updating or repeats its last position. This record does not grade that.
- **Changes before the archive.** Whether operators correct or remove positions before they reach the feed is not known.

## Privacy

The source files hold vehicle numbers, which are licence plates. The tool uses them in memory to keep one report per
bus. It never writes or prints them, and it stores no source file. It writes no line, trip or operator number. A test
checks this on invented records. Only UTC days that have ended are read.
