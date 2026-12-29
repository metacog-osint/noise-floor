# Ground stations: GPS L1 drops while L5 held (pilot, 16 Dec 2026)

**What it measures:** a measured drop in GPS L1 signal strength at a fixed station while L5 held. At an open IGS
station, the 5-minute median carrier-to-noise density (C/N0) of the 1575.42 MHz signals (GPS L1 C/A, Galileo E1) and
of the 1176.45 MHz signals (GPS L5, Galileo E5a), each against the same station's own median of the 7 days before.
A drop at 1575.42 MHz while 1176.45 MHz holds is a sign of interference on the L1 band at that antenna. A fault in the
antenna, its amplifier or the cable would take both bands down together. It is not a finding of jamming and names no
cause.

**Tools:** `tools/ground_interference.py` (method), run inside the ground ROTI job (`tools/ground_roti.py`
`make_day`, `tools/ground_roti_job.py`, `.github/workflows/ground-roti.yml`): the same read of each station's daily
file gives both. Tests: `tests/test_ground_interference.py` (with the Haifa profiles of 22 Nov - 10 Dec 2026 in
`tests/fixtures/bshm_cn0_profiles.json.gz`). **Source:** `cors-igs` (IGS station data via BKG or NASA CDDIS; IGS
terms: open, attribution required). **Product:** `<day>.ground-interference.json` on the `swx-data-YYYY-MM`
releases beside `<day>.ground-roti.json`. Not on the site or in the feed: that is a separate step.

## 1. Rule (version 0.1, pilot)

1. **Stations.** Every ground ROTI station (33) and nine more in or near areas with known GPS interference:
   Metsähovi `METG00FIN` and `MET300FIN`, Riga `RIGA00LVA`, Visby `VIS000SWE`, Svetloe `SVTL00RUS`, Bucharest
   `BUCU00ROU`, Istanbul `ISTA00TUR`, Poltava `POLV00UKR`, Nicosia `NICO00CYP`. Haifa `BSHM00ISR`, Dubai
   `DUBI00ARE`, Zelenchukskaya `ZECK00RUS` and Djibouti `DJIG00DJI` are ROTI stations as well.
2. **Observables.** `S1C`/`S1X`/`S1B` (1575.42 MHz) and `S5Q`/`S5X`/`S5I` (1176.45 MHz), in dB-Hz as the files
   give them, per satellite at or above 15 deg elevation (broadcast ephemeris).
3. **Profile.** Per 5-minute bin, constellation (GPS, Galileo) and band: the median over every satellite-epoch, and
   the number of satellites tracked. Each day file keeps every station's profile, so the next days have their
   reference without reading old RINEX files again.
4. **Reference.** The median, bin by bin, of the 7 days before, each moved by 246 s a day (the GPS sky repeats about
   246 s earlier each day; Agnew and Larson 2007). A bin needs 3 or more of those days, and a constellation counts in a
   bin when its reference tracks 4 or more satellites on that band.
5. **Per constellation.** L1 is *down* when its median is 3 dB or more below the reference or it tracks fewer than 4
   satellites, and *normal* when within 1 dB. L5 *held* when it tracks 4 or more satellites less than 1.5 dB below
   the reference, and is *down* when it tracks fewer than 4 or is 3 dB or more below.
6. **Per bin.** `l1-only` when one constellation's L1 is down while **that same constellation's** L5 held, and no
   constellation's L1 is normal. `all-bands` when every counted constellation's L1 and L5 are down.
7. **Episode.** 9 or more bins (45 minutes) of one class with gaps of 2 bins or less. Each gives the station, start,
   end, the median L1 and L5 changes of the deciding constellation, and the satellites tracked on each band.
   `all-bands` episodes are listed apart and never counted as interference.

**How the rule got here.** The first draft asked every constellation for the L1 drop and every
constellation for the steady L5. Galileo's sky does not repeat from day to day as GPS's does, so its 7-day reference
wanders by 2-3 dB, and the draft broke a 10-hour Haifa window into short pieces. The second draft let any constellation
supply each half, which raised a 70-minute false episode at Cape Verde on 13 Dec 2026 (Galileo E1 and E5a both sagged
3-5 dB at midday while GPS L1 was 1.5 dB down and GPS L5 held). Version 0.1 asks for both halves from the same
constellation. **The rule was set while looking at these days, so the results below are in-sample.** The first 30
days of live files are the held-out check.

## 2. Back-test (22 Nov - 15 Dec 2026, files from BKG)

**Haifa `BSHM00ISR`** (Septentrio PolaRx5, GPS L5 and Galileo E5a tracked), 23 Nov - 10 Dec (18 days):

| Day | Episode (UTC) | L1 change (median, dB) | L5 change | Satellites on L1 / L5 | Aircraft-cells an hour within 100 km of the station in Noisefloor's ADS-B, same hours |
|---|---|---|---|---|---|
| 23 Nov | `l1-only` 03:40-09:55 | -8.4 | -0.1 | 9 / 13 | 0-5 (04-08 UTC; 6 Dec: 48-132) |
| 29 Nov | `l1-only` 00:05-09:00 | -22.9 | 0.0 | 1 / 12 | 0-2 (00-08 UTC; back to 63 at 09 UTC; 6 Dec: 24-132) |
| 30 Nov | `l1-only` 00:30-04:20 and 05:00-07:00 | -23.0 | -0.1 | 2 / 13 | 0-15 (01-06 UTC; 6 Dec: 25-67) |
| 10 Dec | `l1-only` 05:20-15:25 | -22.4 | -0.1 | 1 / 11 | 0-4 (06-14 UTC; 6 Dec: 66-132) |

No episode on the other 14 days (24-28 Nov, 1-9 Dec); the most `l1-only` bins on any of them was 5. 10 Dec is
also Noisefloor's own event `noisefloor-event-2026-12-10-1` (centred near Beirut). ADS-B counts are
from the `<day>.hourly.parquet` files of the `pnt-data` releases (H3 res-4 cells, aircraft per cell and hour). From
those files alone an airspace closure can't be told from interference that strips aircraft positions, so they match
the station's hours; they do not confirm a cause.

**Dubai `DUBI00ARE`** (Trimble NetR9; its GPS has no L5 in the file, Galileo E5a tracked), 22 Nov - 10 Dec (19 days):
no `l1-only` episode. `all-bands` episodes on 8 Dec (19:30-20:35, L1 -6.9 dB, E5a -6.2 dB) and 9 Dec (00:45-01:40, L1
-8.0, E5a -4.1). The drops step on and off within minutes and fall on both bands; by this rule they are listed as
`all-bands` (power, antenna or interference: can't tell), not as interference. A station whose GPS has no L5 has only
Galileo's E5a to show that L5 held.

**Scintillation controls.** Strong ionospheric irregularities make the signals fade, and they fade more at L5 than at
L1, so they should not look like `l1-only`. Checked on the stations and nights with December's highest ground ROTI:

| Station | Days | Largest hourly ROTI p95 in those days (TECU/min) | `l1-only` episodes |
|---|---|---|---|
| Salta `UNSA00ARG` | 2-15 Dec (14) | 5.67 (14 Dec, 02 UTC) | none (at most 1 bin a day) |
| Cape Verde `CPVG00CPV` | 5-15 Dec (11) | 3.11 (6 Dec, 22 UTC) | none (at most 5 bins a day) |
| Saba `SABY00BES` | 5 Dec | 3.66 (01 UTC) | none |

**Baltic, Black Sea and Eastern Mediterranean controls.** Metsähovi `METG00FIN`, Riga `RIGA00LVA` and Visby `VIS000SWE` on 21 and 22 Nov, days of high aircraft GPS interference over the Baltic: no episode. The emitters there are 90-300 km from these stations, beyond a ground antenna's line of sight. On 15 Dec, Bucharest `BUCU00ROU`, Nicosia `NICO00CYP`, Zelenchukskaya `ZECK00RUS` and Svetloe `SVTL00RUS`: no episode; Istanbul `ISTA00TUR`: 5 `all-bands` bins, no episode. Poltava `POLV00UKR` on 15 Dec: `all-bands` 00:25-06:35 UTC with no satellite tracked on either band, a station outage, which the rule lists apart and does not count as interference.

## 3. What this shows and what it does not

- At Haifa, the rule finds four days of hours-long L1 loss with L5 steady, each in the same hours as a collapse of
  aircraft positions near the station in Noisefloor's own ADS-B, and none on 14 other days. On the strongest
  scintillation nights of December at three low-latitude stations it found nothing.
- **Lower bound.** A ground antenna sees an emitter only within its line of sight; aircraft at altitude see much
  farther. A quiet station says nothing about the airspace around it.
- **Wideband interference reads `all-bands`.** When L5 falls too (Dubai, 8 and 9 Dec), this rule can't tell
  interference from a fault, and says so.
- **Interference every day becomes the reference.** The reference is a median of 7 days: interference at the same
  hours on 4 or more of them is part of "usual" and no longer stands out.
- **In-sample.** The rule was adjusted on these days (section 1). One station with real cases (Haifa), one season.
- Stations whose files carry no L5 or E5a, or with fewer than 3 reference days, are listed with the reason and not
  checked.

## 4. Cost

The C/N0 profile comes from the same read of each file as ROTI: Haifa took 5 s on this PC with both (ROTI alone:
4-16 s per station with download). The nine extra stations add about 35 MB of downloads and about a minute a day. Each
day file is about 10 KB per station (profiles included), about 420 KB a day.
