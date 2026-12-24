# Weather balloons (radiosondes) as a GNSS sensor: first test, 8–14 Dec 2026

Run 16 Dec 2026 with `tools/sonde_daily.py` (version `sonde-1`) over 29 launch sites (`registry/sonde_sites.json`),
from SondeHub's flight summaries and archive. The ADS-B comparison uses the published `<day>.spoof-targets.json`
files (release `pnt-data-2026-12`). Plan: `docs/radiosonde-plan.md`.

**This is one week: a test of the method, not a validation.** The rules were set while looking at this week (see
"How the rules were set"), so the numbers below are in-sample. The pre-registered check is the next 28 days, at the
end of this note.

## What it reads

- **The summaries.** One summary query a site a day: three frames a flight (launch, highest, last).
- **The full tracks.** Only for flights whose summary trips a test: 5 or fewer satellites at the top (RS41 only), GPS
  height against pressure height, stratospheric cold near the ground, warm air high up, a jump, or a short flight.
  A full track is one record per receiver per frame, 6–87 MB a flight. It is cut to one record per frame and every
  receiver field is dropped on reading.
- **Licence.** SondeHub's data are CC BY-SA 2.0, so the day files are CC BY-SA 2.0 and kept in their own release
  (`sonde-data`), apart from the ODbL aircraft files.

## Results

| Check | Result |
|---|---|
| Flights | 298 from 29 sites: 238 at watch sites, 60 at control sites |
| Control sites (Camborne, Herstmonceux, Watnall, Payerne, Stuttgart) | **60 of 60 clean** |
| Kaunas lost GPS while climbing | **7 of 7 days**; median onset 17.3 km (from its own pressure; 6 flights with a gap, one held) |
| Abu Dhabi and Al Ain spoofed | **8, 9, 10 and 14 Dec**; clean 11–13 Dec, both sites |
| Spoof points on an aircraft spoofing cluster | **14 of 18** (12 within 1 km; 2 within the cluster's own r90) |
| Kaunas balloon sent to Smolensk, 13 Dec 12Z | Within 1.15 km of that day's cluster (r90 1.78 km), **35 minutes before the first aircraft there** |
| Bucuresti balloon, 12 Dec 00Z | Placed at 49.48 N 32.06 E (central Ukraine), 660 km from its last good fix; nearest aircraft cluster 211 km |
| Poprad balloon, 13 Dec 00Z | Placed at 49.03 N 24.38 E (western Ukraine), within 0.01 km of a cluster, 5 hours before the first aircraft |

By site, the flights that lost their fix or were spoofed (every other watch site was clean all week):

| Site | Flights | Lost fix | Spoofed | Median onset |
|---|---|---|---|---|
| Kaunas | 7 | 7 | 3 | 17.3 km |
| Legionowo | 15 | 4 | 0 | 17.4 km |
| Poprad | 11 | 3 | 1 | 14.7 km |
| Bucuresti | 17 | 3 | 1 | 8.8 km |
| Szeged | 14 | 1 | 0 | 35.0 km |
| Bet Dagan | 14 | 1 | 0 | 1.5 km |
| Abu Dhabi | 13 | 2 | 5 | 18.6 km |
| Al Ain | 7 | 0 | 3 | |
| Muscat | 6 | 0 | 1 | |

Clean all week: Tallinn, Skriveri, Visby, Jokioinen, Greifswald, Leba, Sofia, Istanbul, Athalassa, Ashdod North,
Heraklion, Riyadh, Hail, Tabuk and Al Qaysumah.

**The Gulf.** Every Gulf spoof point sat on a place where aircraft were being placed the same day: 25.19 N 56.89 E,
25.33 N 56.92 E, 25.41 N 56.83 E and 24.94 N 56.86 E, around the Musandam peninsula and the Strait of Hormuz. The
balloons were told they were there at 0 m while reading −40 to −81 °C. On 14 Dec they were placed 16 km from the
cluster, at about 2 km height. The balloons came after the first aircraft, since these clusters run all day.

## Three flights in detail

**Kaunas, 13 Dec 2026, 12Z** (serial Y3653130, launched 11:52 UTC). The balloon lost its fix while climbing, at 16.6 km
by its own pressure. When positions came back they stood still at the last fix, while the balloon rose to 22.4 km, burst
and fell. At 13:04 UTC, on the way down, its GPS moved it to 54.70 N 31.93 E near Smolensk, 484 km from the last good
fix and about 1 km up. Its own pressure then said 13–14 km and it read −56 to −58 °C. The point is 1.15 km from that
day's aircraft cluster, and the balloon was there 35 minutes before the first aircraft.

**Abu Dhabi and Al Ain, 8, 9, 10 and 14 Dec 2026.** The false points around the Musandam peninsula and the Strait of
Hormuz (see "The Gulf" above) are 230–250 km from the Abu Dhabi launch site. Both sites were clean on 11–13 Dec. Here
the aircraft came first, because the aircraft spoofing there runs all day.

**Bucuresti, 12 Dec 2026, 00Z** (serial X5031641). The balloon lost its fix at 12.0 km by GPS. At 01:18 UTC it was placed
in central Ukraine, 660 km from its last good fix, at 76–93 m, while it read −60 to −63 °C. No airliners fly there, and
the nearest aircraft cluster was 211 km away. A balloon can show a spoof point that aircraft cannot confirm.

## How the rules were set (in sample)

The first run used every rule at its first setting. It had three faults, each fixed in the same week:

1. **Jump.** Frame times jitter below a second, so a 15 m step between two frames read as hundreds of m/s, and most
   Baltic flights came out spoofed. A jump is now measured over 10 s or more and 5 km or more.
2. **Pressure height above 30 km.** ISA drifts by several km above 30 km in a cold winter stratosphere, which flagged
   Leba and Jokioinen. The GPS height must now differ by more than 3 km and more than a fifth.
3. **Frozen positions.** Kaunas sondes often come back from a gap frozen at the place they lost the fix, with only
   their height wrong. A spoofer taking over a receiver looks like that at first, but so does a jammed receiver
   holding its last fix. Such episodes are now *held*: they count as GNSS denial, not spoofing. An episode counts as
   spoofed when its false positions move further from the last good fix than a 60 m/s wind allows (plus 5 km), or
   when its own temperature rules out its GPS height.

Two smaller fixes came from single flights:
- Gaps entered below 1 km, the launch, don't count.
- Gaps within 120 s of the burst count only if they last 5 minutes or more. Frames drop at burst. One Riyadh flight
  lost its fix for 69 s right there.

## Limits

- **Coverage is the receivers'.** SondeHub hears only sondes near its volunteer receivers. That means no Russian,
  Belarusian or Iranian sondes, and only some Saudi sites: Riyadh, Hail, Tabuk and Al Qaysumah had 14 flights between
  them this week. Ashdod North and Heraklion are heard on some days only.
- **One or two flights a day a site.** A clean site says little about the hours between flights.
- **Satellite counts are on different scales** across decoders and types, so the satellite test is RS41 only. M10,
  M20 and iMet-4 flights are judged on pressure, temperature, jumps and frozen positions.
- **Held is not proof of jamming.** It's what a jammed receiver and the start of a spoof both look like.
- **Lead time** is measured to the first episode of the matched cluster. Where a cluster runs all day, as in the Gulf,
  the balloon is usually later.
- **SondeHub rate-limits its API.** The reader waits on HTTP 429 and pauses between sites. A site it still can't read
  is listed in the day file's problems, not left out silently.

**Limits of balloons as a sensor.**
- **Few sites.** Launch sites are often hundreds of kilometres apart. Most of the Horn of Africa, the Sahel and Libya
  have almost no current soundings.
- **Radio range.** Weather services plan for 200–350 km of reception range (ITU-R RS.1165-2). In September 2024 SondeHub
  heard 440 of the 1,011 launch sites it lists (sondehub-infra wiki).
- **Not heard is not clean.** The balloon may have flown cleanly, been jammed or not flown at all.
- **Height, not direction.** By the standard radio-horizon rule over flat ground, a balloon 10 km up sees a transmitter
  on the ground to about 400 km, and one 30 km up to about 700 km. A hill or a tall mast adds more. The onset height
  bounds the distance to a jammer and gives no direction.
- **Lost fixes with other causes.** Frames also drop in the first minutes after launch, at the burst, when the balloon
  drifts out of range, and when a unit is faulty.
- **Stations without GPS.** Many Russian stations track their balloons by ground radar, so their winds show nothing
  about GPS (`igra-wind-loss.md`).

**What balloons add to aircraft.** Airliners cruise at 10–12 km and climb or descend only near airports, while a balloon
samples every height to about 30 km above one place at fixed hours. It flies over closed airspace and when jamming stops
aircraft reporting a position. Its own thermometer and barometer say on the spot that a GPS position is wrong. Its data
come from other people and receivers, so agreement with aircraft is agreement between two independent sources.

## The check set in advance (to run on 15 Dec 2026 – 11 Jan 2027, rules frozen at `sonde-1`)

1. **Controls:** at least 95% of control-site flights clean.
2. **Aircraft agreement:** at least half of spoof points within 1 km or r90 of a same-day or adjacent-day aircraft
   cluster.
3. **Base rate:** fix loss at Kaunas, Legionowo, Abu Dhabi and Bucuresti on at least 3 times the share of flights at
   the clean watch sites.
4. **Onset height:** fix-loss onset at Baltic sites within 10 km of the week's median (17 km) on at least 70% of
   flights.

If 1 fails, the layer stays off the map until the cause is found. 2 to 4 are reported either way.

**Sites added during the check.** On 16 Dec 2026 six sites joined the lane: Jeddah, Nizhny Novgorod, Baengnyeongdo,
Deokjeokbukri, Heuksando and Kota Bharu (rows with `since` in `registry/sonde_sites.json`). The check above counts
only the 29 sites listed on 15 Dec, so its base rates and pools stay as set. The new sites' results are reported
beside it, not in it.

## Reproduced by the daily job

On 16 Dec 2026 the `sonde` workflow made the test week's day files from the same code, and they are in `sonde-data`.
Over the 29 sites they match every row above, except that 2 of the 60 control flights are missing (the other 58 are all clean): Kaunas lost its fix on 7 of 7
days with median onset 17.3 km; Abu Dhabi and Al Ain were spoofed on 8, 9, 10 and 14 Dec; 14 of 18 spoof points sat on
an aircraft cluster. The two missing control flights are Watnall's on 9 Dec. SondeHub refused that site's summary
(HTTP 429) through all of the reader's waits, so the day file lists it under problems. From the same day the reader
tries every refused site once more at the end of a run, after a 10-minute wait.

## Reproduce

```
python tools/sonde_daily.py 2026-12-08:2026-12-14 --out data/sonde --cache data/sonde_cache
```
