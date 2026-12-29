# New sources, 23 Dec 2026: three tests, written before they were run

Each test compares a candidate source with a place and day where Noisefloor already has an answer from aircraft. The
marks below were set before any reading from an interference area was opened. Only file formats, station lists and
platform counts had been looked at, plus the clock channel of two quiet stations (BFO in Germany, UCC in Belgium).
Results and the source survey: `docs/research/2026-12-23-new-sources.md`.

Aircraft reference: `<day>.map.json` (H3 res-4 cells), severe share = `bad_live` / `aircraft`.

## A. Seismic stations' GPS clocks

**Idea.** A seismic digitizer takes its time from a GPS antenna at the station and logs the state of that lock in the
same open archive as the ground motion. Channel LCQ is clock quality in percent: 100 with a full GPS lock, less
without one. Interference strong enough to break the lock at the station shows as LCQ under 100.

- **Data:** every station with a current LCQ channel at the EIDA nodes in Romania, Greece (Cyprus), the Netherlands
  and Belgium, and Germany, plus the Global Seismographic Network (II) and Kazakhstan (QZ) from EarthScope.
  22 Nov to 21 Dec 2026, 30 days.
- **Measure:** a station-day's lost share = samples with LCQ < 100 / all samples. A lost-lock day has 30 minutes or
  more under 100. A station-day with under half its samples is left out.
- **Reference:** cells within 100 km of the station, pooled. Jammed: 20 or more aircraft and a severe share of 10% or
  more. Clean: 20 or more aircraft and 1% or less.

| # | Check | Holds if |
|---|---|---|
| A1 | AUC of lost share, jammed against clean station-days | 0.70 or more |
| A2 | Within stations that have 5 or more jammed and 5 or more clean days: mean lost share on jammed days minus clean days, against 2,000 circular shifts of the days (all stations shifted together) | above zero, p < 0.05 |
| A3 | Lost-lock days at quiet stations (every reference day clean, 10 or more of them) | 5% or less |

All three: a daily ground sensor. A2 and A3 only: an event detector. Otherwise: no use as an interference measure.
A ground antenna sees a ground transmitter only to a few tens of km, so a miss is expected often; a station with a bad
antenna also reads as lost, which is why A2 compares each station with itself. Stations in places aircraft can't score
are listed whatever the outcome.

## B. Swarm GPS receivers

**Idea.** ESA's three Swarm satellites (near-polar, about 450 to 510 km up) log each GPS satellite's signal strength.
A jammer in view lowers every link at once, which is how the Sentinel-6A layer works. Swarm flies lower, so each
reading covers a smaller area, and fast-track files appear within hours.

- **Data:** GPSx_RO Level 1b, satellites A, B and C. Setting days 8 and 12 Dec 2026; test days 10, 14, 16, 18 and
  20 Dec 2026.
- **Method, fixed now:** `tools/rx_rfi.py` as it stands (S1C, 5-degree bins, 10-degree mask, four links), an epoch is
  down at -2 dB, 10 s bins, back-projection from `tools/cosmic2_rfi.py`, H3 res 2, radius 2,350 km (the horizon from
  460 km). The setting days fix only the clean cells' 95th-percentile score, T. No other setting is tried first.
- **Reference:** the pairing rules of `docs/validation/space-receivers.md` (20+ aircraft; jammed 10% or more, clean
  under 2%).

| # | Check | Holds if | Fails if |
|---|---|---|---|
| B1 | Pooled AUC, jammed against clean cell-days | 0.85 or more | under 0.75 |
| B2 | Lowest leave-one-region-out AUC | 0.80 or more | under 0.70 |
| B3 | Control-box cell-days at or above T | 5% or less | over 15% |
| B4 | Spearman with Sentinel-6A on shared cells, same days | 0.30 or more | under 0.15 |

Between the marks the result is "weakened".

## C. Ocean platforms' reported positions

**Idea.** Drifting buoys, floats and weather-reporting ships send positions from GPS through the weather network. A
spoofed receiver would report a jump.

- **Data:** NOAA's Observing System Monitoring Center, dataset OSMC_30day: platform code, type, time and position,
  23 Nov to 22 Dec 2026. Boxes: Black Sea, eastern Mediterranean, Red Sea and Gulf of Aden, Arabian Sea with the Gulf,
  Baltic, Barents Sea, Sea of Okhotsk, Andaman Sea. Controls: North Atlantic (35 to 55 N, 50 to 20 W) and the
  US East Coast (28 to 42 N, 80 to 65 W).
- **Measure:** a jump is two consecutive reports of one platform, 6 hours apart or less, 20 km or more apart, at an
  implied speed over 60 knots. Codes that stand for many platforms (SHIP, MASKSTID and the like) are left out.

| # | Check | Holds if |
|---|---|---|
| C1 | Jumps per 1,000 report pairs in the Black Sea, eastern Mediterranean, Gulf and Baltic boxes against the controls | five times or more, from 3 or more platforms |
| C2 | At least one jump ends within 50 km of an aircraft spoofed-to place of the same day | yes |
| C3 | Blind seas (Red Sea and Gulf of Aden, Barents, Okhotsk, Andaman) with a usable platform on 20 or more of 30 days | two or more |

C1 and C3 are needed for a daily or weekly sensor. Without them: no use.
