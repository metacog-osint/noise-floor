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

**The check failed its test.** Rule 1.0 was run on 11 Dec 2026 (UTC) on every day of the plan. It detected 6 of the
8 strong days; the mark was 80 %. It made no false detection. The check therefore stays off the pages and out of
the data files, as section 3 says. This record and the entry on the Validation page are the only places it appears.

| Mark | Result | Verdict |
|---|---|---|
| 1. Hits | 8 strong days, all 8 testable, 6 detected: 75 %, against a mark of 80 %. Missed: 9 Oct 2024 and 11 Nov 2025 | **Fail** |
| 2. False detections | None on the 21 quiet days (474 of 504 hours could be checked). None outside NOAA's rows on the 21 event days (the 19 of the test and the two named days) | Pass |
| 3. The daily stations | Set O alone: no detection on its 18 quiet days, which include the ten recent days, and none outside NOAA's rows on its 8 event days. Only 176 of the 432 quiet-day hours could be checked (41 %), and none of the 4 strong days from 2022 was testable on set O alone, so the 80 % part of this mark was never exercised | Pass, in the empty sense only |
| **The check** | One mark failed | **Fail** |

What is measured in everything below is receiver C/N0: the median, over the sunlit stations, of each station's
change in GPS L1 C/A carrier-to-noise against its own level that day. "Detected" means the rule's pattern was
present inside NOAA's begin-to-end window for that burst. It does not mean the burst was measured, and no depth
here is a flux.

The full output, day by day and station by station, is `docs/validation/srb-cn0-result.json`. A test in
`tests/test_srb_cn0.py` recomputes the three marks from that file.

![Four test days: the median change in C/N0 at sunlit and night stations around NOAA's burst window](img/srb_cn0_hindcast.png)

*Two detected days above, the two missed days below. Each panel shows the median change in GPS L1 C/A C/N0 over
the sunlit stations and over the night stations, every 30 seconds, with NOAA's begin-to-end window for the
1415 MHz burst shaded.*

### 5.1 What was run

- **Rule sets (H, and O and H together).** 21 event days and 21 quiet days. 1,453 station-days passed the station
  screen and 703 were left out (no file at either archive, no L1 C/A values, values not in dB-Hz, or, for 4 files,
  not readable). Stations used
  on an event day: 10 on 28 Oct 2003, 16 to 19 from 2005 to 2006, 37 to 41 from 2011 to 2017 and 44 to 51 from 2022.
  On the 2003 to 2006 days, 247 station-days failed the unit screen of step 2, against 10 on all later days: most
  files of that time carry signal strength in receiver units, not dB-Hz. Every burst row was still testable.
- **Set O alone.** 8 event days and 18 quiet days, 10 to 17 stations a day; 373 station-days used, 69 left out.
- Station files came from the BKG GNSS Data Center, and from NASA CDDIS where BKG holds no file. NOAA's rows are
  those of the plan file, read on 11 Dec 2026.

### 5.2 The rule sets, burst by burst

Each row is one NOAA 1415 MHz row of 10,000 SFU or more (for the two named days, the row the plan names). Depths
are the deepest sunlit median inside the detection, as dB below the station's own level. "Most satellites lost"
means that more than half of the normally tracked satellites had no value at most sunlit stations (step 4).

| Day | Class | NOAA row at 1415 MHz, UT | Sunlit / night stations at the maximum | Result | Detections, UT (deepest sunlit median on L1; L2; night median) |
|---|---|---|---|---|---|
| 28 Oct 2003 | moderate | 10:16 to 15:01 (max 12:01), 22,000 SFU | 4 / 5 | detected | 11:45 to 11:47 (2.3 dB; L2 4.6 dB; night -0.1 dB); 11:56 to 11:58 (1.2 dB; L2 4.0 dB; night +0.0 dB) |
| 15 Jan 2005 | moderate | 05:55 to 08:05 (max 06:49), 13,000 SFU | 8 / 6 | not detected, deepest sunlit median 1.1 dB |  |
| 15 Jan 2005 | moderate | 22:27 to 00:43 (max 23:07), 15,000 SFU | 5 / 6 | not detected, deepest sunlit median 1.0 dB |  |
| 14 Jul 2005 | moderate | 10:33 to 11:27 (max 11:07), 10,000 SFU | 5 / 5 | not detected, deepest sunlit median 0.8 dB |  |
| 7 Sep 2005 | moderate | 17:29 to 19:05 (max 17:32), 16,000 SFU | 5 / 6 | detected | 17:35 to 17:40 (3.6 dB; L2 4.4 dB; night -0.0 dB); 18:31 to 18:39 (2.9 dB; L2 4.0 dB; night -0.1 dB) |
| 6 Dec 2006 | strong | 18:41 to 19:56 (max 19:17), 13,000 SFU | 8 / 7 | detected | 18:53 to 18:55 (9.2 dB; L2 6.3 dB; night +0.1 dB); 19:16 to 19:39 (most satellites lost; L2 most satellites lost; night -0.0 dB) |
| 13 Dec 2006 | strong | 02:23 to 03:51 (max 03:36), 130,000 SFU | 5 / 9 | detected | 02:23 to 02:29 (14.0 dB; L2 11.8 dB; night -0.1 dB); 02:51 to 03:07 (8.4 dB; L2 8.2 dB; night +0.1 dB); 03:13 to 03:16 (7.3 dB; L2 9.5 dB; night +0.1 dB); 03:29 to 03:36 (13.6 dB; L2 most satellites lost; night +0.1 dB) |
| 13 Dec 2006 | strong | 03:55 to 04:04 (max 04:02), 110,000 SFU | 6 / 8 | detected | 03:56 to 04:03 (7.3 dB; L2 8.6 dB; night -0.0 dB) |
| 13 Dec 2006 | strong | 04:07 to 04:09 (max 04:08), 16,000 SFU | 5 / 8 | not detected, deepest sunlit median 3.5 dB |  |
| 13 Dec 2006 | strong | 04:31 to 04:40 (max 04:37), 57,000 SFU | 6 / 10 | not detected, deepest sunlit median 1.6 dB |  |
| 15 Feb 2011 | strong | 01:48 to 03:12 (max 02:34), 59,000 SFU | 13 / 19 | detected | 02:41 to 02:45 (2.5 dB; L2 4.7 dB; night -0.0 dB); 02:56 to 02:57 (1.6 dB; L2 3.7 dB; night +0.1 dB) |
| 7 Mar 2011 | moderate | 19:53 to 21:18 (max 20:16), 29,000 SFU | 15 / 20 | not detected, deepest sunlit median 0.6 dB |  |
| 24 Sep 2011 | strong | 12:34 to 14:05 (max 13:04), 110,000 SFU | 14 / 15 | detected | 13:00 to 13:10 (7.8 dB; L2 8.0 dB; night +0.0 dB); 13:43 to 13:44 (1.2 dB; L2 3.3 dB; night -0.1 dB) |
| 25 Jun 2015 | moderate | 08:12 to 09:36 (max 09:19), 17,000 SFU | 11 / 15 | not detected, deepest sunlit median 0.4 dB |  |
| 25 Jun 2015 | moderate | 09:09 to 09:29 (max 09:19), 14,000 SFU | 11 / 15 | not detected, deepest sunlit median 0.3 dB |  |
| 6 Sep 2017 | moderate | 11:56 to 14:24 (max 12:02), 19,000 SFU | 13 / 18 | not detected, deepest sunlit median 0.9 dB |  |
| 28 Aug 2022 | strong | 17:13 to 19:59 (max 18:30), 230,000 SFU | 15 / 24 | detected | 17:46 to 18:20 (7.9 dB; L2 15.6 dB; night +0.1 dB); 18:29 to 18:32 (4.8 dB; L2 16.4 dB; night -0.1 dB) |
| 4 May 2023 | moderate | 08:35 to 10:21 (max 09:27), 26,000 SFU | 23 / 17 | detected | 09:21 to 09:28 (2.1 dB; L2 7.2 dB; night -0.1 dB) |
| 14 Dec 2023 | strong | 17:20 to 18:01 (max 17:35), 99,000 SFU | 13 / 25 | detected | 17:27 to 17:47 (5.3 dB; L2 most satellites lost; night -0.0 dB) |
| 6 Feb 2024 | moderate | 02:55 to 03:50 (max 03:31), 13,000 SFU | 15 / 23 | not detected, deepest sunlit median 1.5 dB |  |
| 9 Oct 2024 | strong | 01:32 to 03:04 (max 02:17), 70,000 SFU | 15 / 25 | not detected, deepest sunlit median 0.3 dB |  |
| 9 Oct 2024 | strong | 15:44 to 15:52 (max 15:45), 18,000 SFU | 16 / 21 | not detected, deepest sunlit median 2.4 dB |  |
| 31 Oct 2024 | moderate | 21:14 to 21:53 (max 21:15), 28,000 SFU | 10 / 23 | not detected, deepest sunlit median 0.7 dB |  |
| 9 Nov 2025 | moderate | 07:12 to 07:58 (max 07:33), 12,000 SFU | 18 / 17 | not detected, deepest sunlit median 0.2 dB |  |
| 11 Nov 2025 | strong | 10:00 to 10:48 (max 10:03), 53,000 SFU | 20 / 18 | not detected, deepest sunlit median 2.4 dB |  |
| 14 Dec 2006 | named | 22:08 to 00:00 (max 22:09), 2,700 SFU | 5 / 8 | detected | 22:34 to 22:35 (2.4 dB; L2 0.8 dB; night +0.1 dB); 22:44 to 23:13 (11.7 dB; L2 5.8 dB; night +0.0 dB) |
| 4 Nov 2015 | named | 14:06 to 14:56 (max 14:27), 5,800 SFU | 10 / 14 | not detected, deepest sunlit median 1.7 dB |  |

Detections outside NOAA's rows on these 21 event days: none.

**Strong days (mark 1).** Detected: 6 Dec 2006, 13 Dec 2006, 15 Feb 2011, 24 Sep 2011, 28 Aug 2022 and 14 Dec 2023.
On 13 Dec 2006 the rows of 130,000 and 110,000 SFU were detected; its rows of 16,000 and 57,000 SFU were not
(deepest sunlit medians 3.5 and 1.6 dB), which does not change the day's result.

**The two misses.**
- **9 Oct 2024.** NOAA lists 70,000 SFU at 1415 MHz from Palehua, 01:32 to 03:04 UT, maximum 02:17. With 15 sunlit
  and 25 night stations at the maximum, the deepest sunlit median in the whole window was 0.3 dB. The receivers
  recorded no drop on L1 C/A. The day's second row, 18,000 SFU from San Vito at 15:44 to 15:52 UT, reached 2.4 dB
  and was not detected either.
- **11 Nov 2025.** NOAA lists 53,000 SFU at 1415 MHz from San Vito, 10:00 to 10:48 UT, maximum 10:03. With 20
  sunlit and 18 night stations at the maximum, the sunlit median reached 2.4 dB, deeper than the 1.0 dB line, and
  no detection was made.

**Moderate days (no mark).** 3 of the 11 were detected: 28 Oct 2003 (2.3 dB), 7 Sep 2005 (3.6 dB) and 4 May 2023
(2.1 dB). On the other 8 the deepest sunlit median inside NOAA's window was between 0.2 dB (9 Nov 2025) and 1.5 dB
(6 Feb 2024). On these days, a listed peak of 10,000 to 30,000 SFU at 1415 MHz mostly did not move L1 C/A C/N0 by
1 dB across the sunlit stations.

**The two named days (no mark).** 14 Dec 2006 was detected, at 22:34 to 22:35 UT (2.4 dB) and 22:44 to 23:13 UT
(11.7 dB on L1, 5.8 dB on L2), although NOAA's 1415 MHz row for that burst reads 2,700 SFU. 4 Nov 2015 was not
detected: the deepest sunlit median was 1.7 dB.

### 5.3 The daily stations (set O alone)

The 17 stations of the ground ROTI day job, on the days from 2022.

| Day | Class | NOAA row at 1415 MHz, UT | Sunlit / night stations at the maximum | Result | Detections, UT (deepest sunlit median on L1; L2; night median) |
|---|---|---|---|---|---|
| 28 Aug 2022 | strong | 17:13 to 19:59 (max 18:30), 230,000 SFU | 3 / 7 | not testable, but detected | 17:46 to 18:20 (6.6 dB; L2 13.7 dB; night -0.0 dB) |
| 4 May 2023 | moderate | 08:35 to 10:21 (max 09:27), 26,000 SFU | 10 / 1 | not testable |  |
| 14 Dec 2023 | strong | 17:20 to 18:01 (max 17:35), 99,000 SFU | 2 / 7 | not testable |  |
| 6 Feb 2024 | moderate | 02:55 to 03:50 (max 03:31), 13,000 SFU | 2 / 7 | not testable |  |
| 9 Oct 2024 | strong | 01:32 to 03:04 (max 02:17), 70,000 SFU | 1 / 8 | not testable |  |
| 9 Oct 2024 | strong | 15:44 to 15:52 (max 15:45), 18,000 SFU | 6 / 5 | not detected, deepest sunlit median 3.9 dB |  |
| 31 Oct 2024 | moderate | 21:14 to 21:53 (max 21:15), 28,000 SFU | 0 / 8 | not testable |  |
| 9 Nov 2025 | moderate | 07:12 to 07:58 (max 07:33), 12,000 SFU | 8 / 3 | not detected, deepest sunlit median 0.5 dB |  |
| 11 Nov 2025 | strong | 10:00 to 10:48 (max 10:03), 53,000 SFU | 10 / 1 | not testable |  |

Detections outside NOAA's rows on these 8 event days: none. Quiet days: 18, no detection, 176 of 432 hours checked;
the share of a quiet day that could be checked ran from 24 % to 48 %.

No strong day was testable on these stations alone. At NOAA's maximum there were too few sunlit stations (1 to 3
on 28 Aug 2022, 14 Dec 2023 and 9 Oct 2024) or too few night stations (1 on 11 Nov 2025). 28 Aug 2022 was detected
anyway, at 17:46 to 18:20 UT (6.6 dB), before the maximum, with four of these stations sunlit at its deepest. As
section 3 requires, this is stated wherever the check is described: on the daily stations alone the rule has not
been shown to detect anything it was asked to, and for more than half of each day it cannot check at all.

### 5.4 False detections and noise

No detection on any quiet day, on either station set, and none outside NOAA's rows on any event day.

On the quiet days of the rule sets, the standard deviation of the sunlit median over a day was 0.07 to 0.15 dB,
and the lowest single 30-second value among epochs that were not flagged was −1.28 dB (11 Jul 2005): the median
passed the 1.0 dB line there and the other conditions of step 7 did not hold. On set O alone the standard
deviation was 0.16 to 0.20 dB and the lowest such value −0.88 dB.

### 5.5 Deviations from the plan

One, in how files are read. No constant of the rule in section 1 was changed, and nothing in sections 1 to 4 was
edited after the first commit.

- **Navigation files.** Found while the test days were being fetched: some older broadcast navigation files at BKG
  hold under half of the day's records, which
  leaves satellites without an elevation for hours. Where fewer than 98 % of a day's epochs have ephemerides for
  20 GPS satellites, the reader now joins NASA CDDIS's copy of the same day's file. This changes which epochs have
  a satellite elevation. It changes no threshold.

Commit `b27af3b` holds the rule, the plan and the pass marks as written before any station file was read. The
second commit, `67ed29f`, holds the navigation change and a plot function, and is the code that produced this
result. Rerun from an empty cache with
`python tools/srb_cn0.py hindcast docs/validation/srb-cn0-plan.json --out result.json`
(CDDIS needs a NASA Earthdata login; without one, files that only CDDIS holds are skipped).

Two checks on the run itself, made on 11 Dec 2026 after the result: the whole test was run again from the parsed
station-days and gave the same output, value for value; and eight station-days (11 Nov 2025, 9 Oct 2024 and
13 Dec 2006) were fetched again from the archives and analysed with the committed code, and matched the values the
test used.

### 5.6 Against published C/N0 drops

Published figures are mostly the deepest value at one station, often at 1 Hz and with the Sun high. The figures
here are a median over every sunlit station with the Sun at 20° or higher, at 30-second sampling, so they should
read lower. "Full text" and "abstract" say how much of each paper was read for this record on 11 Dec 2026.

| Day | Here: deepest sunlit median | Published | Source, and how it was read |
|---|---|---|---|
| 28 Oct 2003 | 2.3 dB L1, 4.6 dB L2 | About 3.0 dB L1, 10 dB L2 | Cerruti et al. 2006, doi:10.1029/2006SW000254. Abstract |
| 7 Sep 2005 | 3.6 dB L1, 4.4 dB L2 | About 2.3 dB L1 | Cerruti et al. 2006. Abstract |
| 6 Dec 2006 | 9.2 dB at 18:53 UT; most satellites lost 19:16 to 19:39 UT | About 25 dB L1 and 30 dB L2 at Ancon, Peru, near 19:15 UT | Carrano et al. 2009, doi:10.1029/2008RS004071. Abstract, and the conference version in full |
| 13 Dec 2006 | 14.0 dB L1, 11.8 dB L2 | About 19 dB L1, 25 dB L2 | Carrano et al. 2009. As above |
| 14 Dec 2006 | 11.7 dB L1, 5.8 dB L2 | About 15 dB L1, 10 dB L2 | Carrano et al. 2009. As above |
| 7 Mar 2011 | 0.6 dB, not detected | "Practically unnoticed" | Flores-Soriano 2024, doi:10.1051/swsc/2024034. Full text |
| 24 Sep 2011 | 7.8 dB L1, 8.0 dB L2 | Median fade 6.6 dB-Hz across the IGS network; 11 dB on L1 C/A | Flores-Soriano 2024, full text; Sreeja et al. 2013, doi:10.1002/swe.20057, abstract |
| 25 Jun 2015 | 0.4 dB, not detected | "Practically unnoticed"; main burst left-hand polarised | Flores-Soriano 2024. Full text |
| 6 Sep 2017 | 0.9 dB L1, not detected | No effect on L1; 6 to 7 dB on L2 | Sato et al. 2019, doi:10.1029/2019SW002198. Full text |
| 28 Aug 2022 | 7.9 dB L1, 15.6 dB L2 | About 8 dB L1 and 12 dB L2 at Dallas | Wright et al. 2023, doi:10.1051/swsc/2023027. Full text |

Where a paper exists, the test agrees with it in kind: the days papers report as strong on L1 were detected, and
the three days papers report as unnoticed on L1 (7 Mar 2011, 25 Jun 2015, 6 Sep 2017) were not. No paper was found
for 14 Dec 2023 or 9 Oct 2024. For 11 Nov 2025 only a preprint was seen, reporting L2 and L5 down by 17 dB at one
station; its reference was not kept, so that figure is unverified here.

### 5.7 Examined after the result

Everything in this part was looked at after the marks were scored. It explains the misses; it is not part of the
test, it changed no constant, and it cannot count as evidence for any later version of the rule.

- **11 Nov 2025 was one epoch long at L1.** One 30-second epoch, at 10:03 UT (NOAA's maximum), met every condition
  of step 7: sunlit median 2.4 dB down, 18 of the 20 sunlit stations at 0.5 dB or more down, night median
  unchanged. The epochs before and after were at 0.1 dB. Step 8 asks for two consecutive flagged epochs, so the
  rule made no detection. At that epoch the drop ran from 0.2 dB (IISC and CPVG, Sun near 30°) to 7.5 dB (VOIM,
  Sun at 69°), and every station with the Sun above 40° was down by 1.5 dB or more. The L2 sunlit median fell by
  5.4 dB in the same epoch. Section 1 already says that a burst has to last about a minute to be seen at
  30 seconds; this one did not.
- **Other single flagged epochs.** Counting epochs that met step 7 but stood alone: on the rule sets there were 25
  on the event days, every one inside a NOAA row, and none on the 21 quiet days. On set O alone there were two on
  the 18 quiet days (30 Nov 2026 at 02:20 UT and 2 Dec 2026 at 03:18 UT, each with only four sunlit stations) and
  one on an event day, inside a NOAA row. So the two-epoch rule cost the 11 Nov 2025 hit on the wide station set,
  and on the daily stations it is what kept two quiet days clean.
- **9 Oct 2024: nothing on L1, about 1 dB on L2.** Coverage was not the reason for this miss: the 15 stations
  sunlit at the maximum were in Australia, East Asia and the Pacific, with the Sun as high as 77°. Their L1 median stayed within
  0.3 dB of zero through NOAA's whole window. The L2 median of the same stations sat low from about 01:51 to
  02:40 UT, at 0.5 dB or more down on 43 epochs and 1.25 dB down at 02:27 UT, against a spread of 0.18 dB over
  that day and no change at the night stations. So receivers recorded a small drop at 1227.60 MHz and none at
  1575.42 MHz while NOAA lists 70,000 SFU at 1415 MHz. This record cannot say why. A burst much weaker at
  1575 MHz than at 1415 MHz and a burst that was mostly left-hand polarised would both look like this, and no
  spectrum or polarisation measurement was read.
- **6 Sep 2017 shows the same split.** L1 reached 0.9 dB and was not detected, while the L2 sunlit median fell by
  5.5 dB at 12:02 UT, NOAA's maximum, with no change at night stations. That matches Sato et al. 2019.
- **L2 against L1.** On every detected day from 2011 on, and on the 2003 and 2005 days, the L2 median fell further
  than L1 (for example 15.6 dB against 7.9 dB on 28 Aug 2022, and 7.2 dB against 2.1 dB on 4 May 2023). In
  Dec 2006 it went both ways. L2 P(Y) is tracked without the code and reads differently by receiver make
  (section 1), so L2 depths are not comparable with L1 depths, or with each other across years.

### 5.8 What follows

- The check is shown on no page and is in no data file. It gives no line on the Space weather page.
- Rule 1.0 is closed. A later version needs a new rule written down first and test days this record has not
  already looked at; the 21 event days and the quiet days above are spent.
- The daily stations cannot test a strong burst on their own. A daily run would need stations on the night side
  and around the Pacific before its result meant anything.
- What the test does show: on the wide station set, the pattern "all sunlit stations down together, night stations
  unchanged" never appeared on a quiet day, and it appeared on every strong day that papers report as strong at
  L1. A listed flux at 1415 MHz alone did not predict what receivers recorded at L1: 70,000 SFU moved nothing on
  9 Oct 2024, and NOAA's row of 2,700 SFU on 14 Dec 2006 came with an 11.7 dB drop.
