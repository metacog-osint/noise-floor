# Buses and trams in Gdansk: loss of GPS fix on the ground

**What it measures.** Gdansk publishes the position of every bus and tram, with a code for the state of its GPS
receiver. When many vehicles in several parts of the city lose their 3D fix together, GPS reception on the ground is
probably disturbed. This record counts those vehicles for ten minutes in each hour. It does not locate a transmitter,
and it names no cause.

**Tool:** `tools/transit_gnss.py`, with tests on invented vehicles in `tests/test_transit_gnss.py`. The `transit` job in
`.github/workflows/sea.yml` reads one window an hour.

**Source:** `gdansk-transit` in `registry/sources.csv`. The city documents four codes: 0 is no GPS signal, 1 is too few
satellites for a 2D fix, 2 is a 2D fix and 3 is a 3D fix.

**Files:** the window files go to a private archive while the rule is tested. Nothing from this record is on the site or
in the feed.

## Rule 0.1

The rule was written on 31 December 2026, before any window was graded.

1. **Reads.** A window has ten reads, one minute apart. A read fails when the file is missing, unreadable, more than 2
   minutes old, the same as the one before, or lacks its usual fields. A failed read is tried once more after 30 seconds.
2. **Vehicles.** A vehicle is active when its position was made in the last 2 minutes. The newest entry for each vehicle
   is used.
3. **Measure.** The measure is the share of active vehicles with code 0, 1 or 2. The window takes the middle value of its
   good reads. Codes are counted before positions are checked, because a vehicle with no fix is usually listed at
   latitude 0 and longitude 0.
4. **Normal value.** This is the lower quartile of the same UTC hour over the previous 28 days, with one window a day. A
   median would rise if interference came on more than half of the nights.
5. **State.**
   - `no_data`: fewer than six good reads, fewer than ten active vehicles, or fewer than ten earlier days for the normal
     value.
   - `spoofed`: three or more vehicles report one place outside the service area, within 2 km of each other. The state
     is also given when three or more vehicles jump more than 5 km by the same distance and direction, within 1 km.
     Either must last for two or more reads. No normal value is needed.
   - `degraded`: the share is at least 5% and at least three times the normal value, with at least five vehicles in at
     least three places. A place is an area of about 36 sq km (H3 resolution 6). A vehicle with no earlier position in
     the window counts by its route.
   - `normal`: any other window. The vehicles kept their fix, which does not prove that the signal was clean.

The 5% limit is a starting point. In a sample of 210 reads from 16:00 to 19:29 UTC on 31 December 2026, the share was
between 0% and 1.5%. A few hours on one evening cannot set a normal range.

## What it cannot show

- **Good receivers hide weak interference.** A vehicle that uses several satellite systems may keep its fix during
  jamming.
- **False places inside the city.** A false place inside the service area is found only when the vehicles jump there
  during a window.
- **Ten minutes an hour.** Interference that starts and ends between two windows is missed.
- **No second city.** No other feed found states fix quality in this way, so a fault in the city's own system could look
  like interference.
- **Few vehicles at night.** Some hours will have too few vehicles to grade.

## Privacy

Vehicle, trip and route numbers are used in memory during one window. The tool never writes or prints them, and it
stores no source file. A test checks this on invented vehicles. Window files hold counts for the city and for areas of
about 36 sq km. The run's log shows how many reads worked and no readings.
