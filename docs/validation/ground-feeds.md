# Vehicles in open live feeds: false GPS positions on the ground

**What it measures.** Some open feeds give the live position of buses and other vehicles. When their GPS receivers are
spoofed, many vehicles report the same false place at once, such as the airport at Beirut. This record counts those
vehicles for ten minutes in each hour. It shows where vehicles were when they received false signals. It does not locate
a transmitter, and it names no cause.

**Tool:** `tools/ground_feeds.py`, with tests on invented records in `tests/test_ground_feeds.py`. The `transit`
job in `.github/workflows/sea.yml` reads one window an hour.

**Files:** the window files go to a private archive while the rule is tested. Nothing from this record is on the
site or in the feed.

## Buses in Cyprus

**Source:** `cyprus-buses` in `registry/sources.csv`. The feed gives each bus's position, the time it was made, its route
and the stops ahead of it. No archive of it was found, and no licence is named. The credit line is in every file.

The next stop shows where a bus is when its own position is false. In one read on 31 December 2026, all 1,021 stop
numbers matched the published timetables. The middle distance from a bus to its next stop was 0.2 km for the 37 buses
that had one. `registry/cyprus_stops.json` lists the stop numbers in each area.

### Rule 0.1

The rule and its pass marks were written on 31 December 2026, before any hour was graded. The rule starts from
[rule 0.1 for buses in Israel](ground-vehicles.md).

1. **Reads.** A window has ten reads, one minute apart. A read fails when the feed does not answer, cannot be read, holds
   no position, or its newest position is more than 10 minutes old. A failed read is tried once more after 20 seconds.
2. **Reports.** Drop a report dated more than 2 minutes after the file. Keep each bus's newest report. A report is live
   when it is 5 minutes old or less.
3. **False point.** Take the buses that report a place outside the area with bus stops. That area is every H3 resolution 5
   cell that holds a stop, and the cells around it. A false point is 5 or more buses, on 2 or more lines, within 12 km of
   one place. The airports at Amman, Beirut and Cairo are checked first, and any other place after them.
4. **Hour.**
   - `spoofed`: in 2 or more reads, a false point at the same place has 5 or more live buses on 2 or more lines.
   - `no_data`: the hour is not spoofed, and it has fewer than 6 good reads, fewer than 20 live buses, or more than half
     of all reports late.
   - `not_seen`: any other hour. No false point was found.
5. **Area.** A bus counts once an hour, in the H3 resolution 4 cell of its own position when that is inside the bus area.
   A bus with a false or missing position counts by its next stop, or else by its last true position in the window. A
   cell is listed when it holds 10 or more buses. It is `spoofed` when the hour is, and 5 or more of its buses report a
   false point, 3 of them live.

Two limits differ from the rule for Israel. Cyprus has under 200 buses in service at a time and Israel has about 7,000,
so a cell needs 10 buses and not 20. Each district of Cyprus has its own operator, so spoofing in one district could
affect one operator only. The rule therefore asks for two lines and not two operators.

### Pass marks

The rule is scored after 28 days of hourly windows, against aircraft spoofing over Cyprus in Noisefloor's record and
the ground stations at Nicosia and Asgata.

1. **Data.** At least 80% of the hours that start from 04:00 to 18:00 UTC are graded.
2. **False alarms.** At most one `spoofed` hour falls on a day with no aircraft spoofing over Cyprus and no loss of GPS
   at either station.
3. **Agreement.** With three or more `spoofed` hours, at least two thirds have aircraft at the same false point on the
   same day.
4. **Misses.** Hours with aircraft spoofing over Cyprus and no false point among the buses are counted and reported.
   They have no pass mark, because aircraft receive signals from much farther away.
5. **No `spoofed` hour.** The result is then that nothing was seen. That neither passes nor fails the rule.

## What it cannot show

- **Ten minutes an hour.** Spoofing that starts and ends between two windows is missed.
- **False places inside the bus area.** A false point near real routes is not separated from real buses. In Cyprus this
  includes the airports at Larnaca, Paphos and Ercan.
- **Few buses at night.** Those hours are `no_data`.
- **Jamming.** A receiver that loses GPS stops updating or repeats its last position. This record does not grade that.
- **Changes before the feed.** Whether an operator corrects or removes positions before they reach the feed is not known.

## Privacy

Vehicle, trip, route and stop numbers are used in memory during one window. The tool never writes or prints them, and it
stores no source file. A test checks this on invented records. The run's log shows how many reads worked and no readings.
