# Solar radio bursts in GPS carrier-to-noise: the rule and its test

**Status: sections 1 to 4 were written on 11 Dec 2026 (UTC), before any station file was read. Section 5 holds the
result, whatever it is.** Until the test passes, this check appears on no page and in no data file other than this
record.

Tool: `tools/srb_cn0.py` (rule version 1.0). Test plan: `docs/validation/srb-cn0-plan.json`.

## Why

A strong solar radio burst near 1.2 to 1.6 GHz raises the noise in every GNSS antenna that can see the Sun. The
carrier-to-noise density (C/N0) that a receiver reports then falls on all satellites at once, at every station on
the sunlit side of the Earth, for as long as the burst lasts. On a map of aircraft position quality, a strong burst
could look like interference over a very wide area. The calibrated record of solar flux near 1.4 GHz is not a
dependable current source: NOAA's public archive of the US Air Force 1-second flux has had no new file since
2 Dec 2026 (checked 11 Dec 2026), and NOAA's event list gives a peak value per burst after the fact. So the
question "was the Sun doing this?" is answered here from GNSS data, with NOAA's list beside it.

What is measured here is the receivers' C/N0. What is inferred is the cause. The pattern below (all satellites, all
sunlit stations, the same minutes, nothing on the night side) is what a solar radio burst produces and what a
jammer, scintillation or a receiver fault does not. It is still an inference, so a detection is worded "a drop
consistent with a solar radio burst", and it is shown with NOAA's event list beside it. The check gives no flux.

## 1. The rule (version 1.0)

Data: the daily 30-second RINEX observation files of IGS stations and the IGS broadcast navigation file, the same
files the ground ROTI day job reads. A burst has to last about a minute to be seen at 30 seconds.

1. **Signal.** GPS L1 C/A carrier-to-noise (RINEX 3 `S1C`, RINEX 2 `S1`) decides. GPS L2 (`S2W`, else `S2L`,
   `S2X`, `S2S`; RINEX 2 `S2`) goes through the same steps and is reported only. L1 C/A is tracked directly, so
   its C/N0 follows the noise floor; L2 P(Y) is tracked without the code and reads differently by receiver make.
2. **Station screen.** A station-day is used only if its median L1 value above 30° lies between 30 and 60 (RINEX 2
   does not fix the unit, and some files carry something other than dB-Hz) and its values step by 1 dB or less.
3. **Residual.** Satellites at 30° elevation or higher. For each station-day, an elevation template: the median
   C/N0 of all GPS satellites in 5° elevation bins (bins with 20 values or more), interpolated between bin
   centres. Each satellite's offset is the median of its difference from the template (20 epochs or more).
   Residual = C/N0 − template − offset.
4. **Lost satellites.** A satellite that has a value on 80 % or more of its epochs above 30° that day, and has none
   at an epoch the file does carry, counts as lost at that epoch: residual −40 dB. An epoch missing from the file
   is no value at all.
5. **Station series.** D = the median residual over satellites, with at least 4. D′ = D minus its own centred
   3-hour running median (at least 30 minutes of values; lost-lock values are left out of that median). Only
   changes shorter than about an hour and a half remain.
6. **Sun.** The Sun's elevation at each station from the Astronomical Almanac low-precision formula. Sunlit: 20° or
   higher (a geodetic antenna has little gain toward a low Sun). Night: −6° or lower. Stations in between belong
   to neither group.
7. **Flag.** An epoch is flagged when all of these hold:
   - at least 4 sunlit stations and at least 3 night stations have a D′ value;
   - the median D′ of the sunlit stations is −1.0 dB or lower;
   - at least 75 % of the sunlit stations are at −0.5 dB or lower;
   - the median D′ of the night stations is above −0.5 dB.
8. **Detection.** A run of at least 2 consecutive flagged epochs. Runs less than 5 minutes apart are one
   detection. An epoch with too few stations on either side is "not checked", never "no burst".

Reported for each detection: start, end, the time of the deepest sunlit median, that median, the night median at
the same time, the number of stations on each side, the L2 sunlit median, and each station's own value with the
Sun's elevation there.

The 1 dB line is a choice made from the physics, not from data: 1 dB of C/N0 is about a quarter more noise, which
for a typical geodetic antenna and receiver takes a burst of a few thousand solar flux units in right-hand circular
polarisation. Bursts weaker than that are below this check by design.

## 2. The test

**Reference: NOAA's event list.** The Space Weather Prediction Center's edited events list gives each fixed-
frequency radio burst (type `RBR`) observed by the US Air Force's solar radio telescopes: begin, maximum and end
(UT), observatory, frequency and peak flux in solar flux units (SFU). The yearly archives for 2003 to 2025 and the
daily files for 2026 were read on 11 Dec 2026. 1415 MHz is the listed frequency nearest GPS (L2 1227.6 MHz, L1
1575.42 MHz).

**Event days: every day from 2003 to 10 Dec 2026 with a 1415 MHz row of 10,000 SFU or more.** There are 19:

| Day | 1415 MHz rows of 10,000 SFU or more: begin to end UT (maximum), observatory, peak SFU | Class |
|---|---|---|
| 28 Oct 2003 | 10:16 to 15:01 (12:01), San Vito, 22,000 | moderate |
| 15 Jan 2005 | 05:55 to 08:05 (06:49), Learmonth, 13,000; 22:27 to 00:43 (23:07), Palehua, 15,000 | moderate |
| 14 Jul 2005 | 10:33 to 11:27 (11:07), San Vito, 10,000 | moderate |
| 7 Sep 2005 | 17:29 to 19:05 (17:32), Sagamore Hill, 16,000 | moderate |
| 6 Dec 2006 | 18:41 to 19:56 (19:17), Sagamore Hill, 13,000 (radiometer saturated; see below) | strong |
| 13 Dec 2006 | 02:23 to 03:51 (03:36), Learmonth, 130,000; 03:55 to 04:04, 110,000; 04:07 to 04:09, 16,000; 04:31 to 04:40, 57,000 | strong |
| 15 Feb 2011 | 01:48 to 03:12 (02:34), Palehua, 59,000 | strong |
| 7 Mar 2011 | 19:53 to 21:18 (20:16), Sagamore Hill, 29,000 | moderate |
| 24 Sep 2011 | 12:34 to 14:05 (13:04), Sagamore Hill, 110,000 | strong |
| 25 Jun 2015 | 08:12 to 09:36 (09:19), San Vito, 17,000; 09:09 to 09:29 (09:19), Learmonth, 14,000 | moderate |
| 6 Sep 2017 | 11:56 to 14:24 (12:02), San Vito, 19,000 | moderate |
| 28 Aug 2022 | 17:13 to 19:59 (18:30), Palehua, 230,000 | strong |
| 4 May 2023 | 08:35 to 10:21 (09:27), San Vito, 26,000 | moderate |
| 14 Dec 2023 | 17:20 to 18:01 (17:35), Palehua, 99,000 | strong |
| 6 Feb 2024 | 02:55 to 03:50 (03:31), Learmonth, 13,000 | moderate |
| 9 Oct 2024 | 01:32 to 03:04 (02:17), Palehua, 70,000; 15:44 to 15:52 (15:45), San Vito, 18,000 | strong |
| 31 Oct 2024 | 21:14 to 21:53 (21:15), Palehua, 28,000 | moderate |
| 9 Nov 2025 | 07:12 to 07:58 (07:33), San Vito, 12,000 | moderate |
| 11 Nov 2025 | 10:00 to 10:48 (10:03), San Vito, 53,000 | strong |

**Strong** means a 1415 MHz row of 50,000 SFU or more. 6 Dec 2006 is strong on a published flux: NOAA's row reads
13,000 SFU from a saturated radiometer, and Cerruti et al. 2008 (doi:10.1029/2007sw000375) report more than
1,000,000 SFU at L1. That gives 8 strong days and 11 moderate days.

Two more days are run because they are well known, and are reported without counting toward any mark: 14 Dec 2006
(NOAA: 2,700 SFU at 1415 MHz from 22:08) and 4 Nov 2015 (NOAA: 5,800 SFU at 1415 MHz, 14:06 to 14:56; the burst
that disturbed air traffic radars in Sweden was far stronger near 1,000 MHz than at 1415 MHz, Marqué et al. 2018,
doi:10.1051/swsc/2018029).

**Quiet days.** For each event day, the nearest earlier day, 3 days or more before it, on which NOAA lists no radio
burst of 500 SFU or more at 1415 or 2695 MHz and which is not within a day of another event day. The dates are in
the plan file. One more set: the ten days 29 Nov to 8 Dec 2026, none of which has such a row.

**Stations.** Two sets, both fixed before any file was read.
- **Set H**, for the rule itself: 46 long-running IGS stations spread in longitude (the list is `SET_H` in the
  tool). On each day, every listed station whose daily file the BKG GNSS Data Center or NASA CDDIS holds.
- **Set O**, the stations a daily run would use: the 17 stations the ground ROTI day job reads. They lie between
  66° W and 121° E, so for several hours each day, when the Sun is over the Pacific, fewer than four of them are
  sunlit and nothing can be checked. That gap is known in advance and is reported as coverage.

Days before 2022 use set H. Days from 2022 are run twice: on sets O and H together (the rule), and on set O alone
(what a daily run would have seen).

**How a day is scored.**
- A burst is **testable** when, at NOAA's time of maximum, at least 4 sunlit and 3 night stations have a value.
- A burst is **detected** when a detection overlaps NOAA's begin-to-end window for that row, widened by 2 minutes
  each side. A strong day is detected when a row of 50,000 SFU or more is detected (for 6 Dec 2006, its one row).
- On an event day, a detection that overlaps no NOAA row at 1415 or 2695 MHz (any flux, widened by 5 minutes each
  side) is a **false detection**. On a quiet day, any detection is a false detection.

## 3. Pass marks

| Mark | Passes when |
|---|---|
| 1. Hits | At least 80 % of the testable strong days are detected (sets H, and O and H together), with at least 5 testable. Fewer than 5 testable: inconclusive. |
| 2. False detections | None on the quiet days and none outside NOAA's rows on the event days (sets H, and O and H together). |
| 3. The daily stations | Set O alone: no false detection on its quiet days, the ten recent days or its event days; and at least 80 % of the strong days testable on set O alone are detected. If none is testable, that is stated wherever the check is shown. |

The check passes only if all three pass. Anything else is a fail or inconclusive, it is published here as such, and
the check stays off the pages and out of the data files.

One miss in five is allowed, and the moderate days carry no mark, for reasons known before the test. GNSS antennas
receive right-hand circular polarisation, the radio telescopes report total flux, and a burst can be mostly
left-hand polarised (Flores-Soriano et al. 2024, doi:10.1051/swsc/2024034, report this for 25 Jun 2015). Burst
spectra are narrow and uneven, so the flux at 1415 MHz is not the flux at 1575 MHz. A miss for either reason is a
true statement about what receivers experienced, which is what this check is for. The moderate days are reported
row by row as a measure of where the check stops seeing.

## 4. What this check does not say

- It does not measure solar flux, and a detection's depth is not a flux.
- It does not confirm a burst. Only a radio telescope does; NOAA's list is shown beside every detection.
- "No detection" is not "no burst": the burst may be under the 1 dB line, left-hand polarised, shorter than a
  minute, or in hours when too few stations are sunlit.
- It does not say that a burst caused any drop in aircraft position quality seen at the same time. Shown together,
  the two are measured at the same time, nothing more.
- It runs on daily files, so it answers the next day, not in real time.

## 5. Result

To come: the test had not been run when this file was first committed.
