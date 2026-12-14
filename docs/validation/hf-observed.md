# HF radio as observed: the WSPR fixed-pair count (rule hf-wspr-1)

Written 11 Dec 2026, before the count was first shown on the site. Code: `tools/swx_hf.py`. Test: `tests/test_swx_hf.py`.

## What is counted

WSPR is a beacon mode on the amateur bands: a station sends a 110-second coded signal at a declared power, and every
receiver that decodes it reports the decode to WSPRnet.org. The count reads those reports through wspr.live's query
service. It is a measurement of what receivers heard. It is not a measurement of absorption, and nothing from a model
is in it.

The rule, frozen as version `hf-wspr-1`:

1. A **pair** is one transmitter at one six-character locator, heard by one receiver at one six-character locator, on
   one band (160, 80, 60, 40, 30, 20, 17, 15, 12 or 10 m). A station that moves, such as a balloon, changes locator and
   so never forms a lasting pair.
2. For a UTC hour, a pair is **usually heard** when it was heard at least once in that same UTC hour on at least 10 of
   the 14 days before.
3. **share_heard** is the share of usually-heard pairs heard at least once in the hour.
4. The pairs not heard are split. **pairs_closed**: the transmitter was heard by some other receiver and the receiver
   heard some other transmitter in that hour, on any HF band, so both ends were working. **pairs_end_silent**: one end
   was heard by nobody or heard nobody. That can be a station switched off, or a band closed to it everywhere; the
   reports alone cannot tell which.
5. **usual_share**, **usual_low**, **usual_high**: the median, lowest and highest of the same share worked out the same
   way for the same hour on each of the 14 days before, each against its own 14 days before.
6. **spot_ratio**: spots received on the usually-heard pairs, divided by their mean number per day in that hour over
   the 14 days before. **usual_spot_ratio** is its median over the 14 days before.
7. **reading** is "below its usual range" when share_heard is under every one of the 14 earlier values and at least
   10 points under their median; otherwise "within its usual range".
8. Rows are by band and region pair (transmitter's region to receiver's region; eight regions drawn as boxes on the
   map). A row with fewer than 20 usually-heard pairs is left out. The hour read is the newest UTC hour that ended at
   least ten minutes ago.

One query per update does all of this on wspr.live's server and returns only the counts. No callsign or locator is
fetched, stored or published.

## Hindcast: three X-class flares and a quiet day

Run on 11 Dec 2026 with the rule above, unchanged afterwards. Flare times are from NASA's DONKI flare list (CCMC,
read 11 Dec 2026). "All rows" figures weight each row by its usually-heard pairs.

| Hour (UTC) | What happened | Rows | Below usual range | Share heard, all rows (usual) | Spot ratio, all rows (usual) |
|---|---|---|---|---|---|
| 3 Oct 2024 12:00 | X9.0 flare 12:08 to 12:27, peak 12:18, all inside the hour | 34 | 11 | 0.68 (0.79) | 0.65 (0.97) |
| 3 Oct 2024 13:00 | the hour after | 36 | 0 | 0.83 (0.79) | 0.97 (0.95) |
| 3 Oct 2024 09:00 | three hours before | 36 | 1 | 0.83 (0.79) | 0.95 (0.97) |
| 14 May 2024 16:00 | X8.7 flare began 16:46, peak 16:51 | 26 | 0 | 0.79 (0.72) | 0.81 (0.84) |
| 14 May 2024 17:00 | the same flare ended 17:02 | 30 | 2 | 0.69 (0.71) | 0.80 (0.82) |
| 14 May 2024 10:00 | six hours before | 26 | 1 | 0.80 (0.71) | 1.02 (0.83) |
| 22 Feb 2024 22:00 | X6.3 flare 22:08 to 22:43, peak 22:34 | 41 | 4 | 0.75 (0.80) | 0.74 (0.95) |
| 22 Feb 2024 23:00 | the hour after | 45 | 1 | 0.80 (0.80) | 0.87 (0.94) |
| 22 Feb 2024 19:00 | three hours before | 43 | 0 | 0.82 (0.81) | 0.93 (0.96) |
| 8 Dec 2026, all 24 hours | no G, R or S level in NOAA's record | 995 | 78 (7.8%) | | 0.83 to 1.00 by hour |

In the X9.0 hour every one of the 11 rows below range had Europe at one end, and Europe was on the sunlit side: 80,
60, 40, 30 and 20 m within Europe; 20, 17 and 15 m from Europe to North America; 20 and 17 m from Europe to Africa;
10 m from South America to Europe.

## What the hindcast shows

- **A flare that fills the hour shows; one that straddles two hours does not.** The X9.0 flare sat inside one UTC hour
  and a third of the rows read below range. The X8.7 flare ran from 16:46 to 17:02, so each hour held only part of
  it, and neither hour stood out. A pair counts as heard if it was heard once in the hour, so a fade of ten or twenty
  minutes leaves most pairs heard.
- **The spot ratio moved more than the share.** It fell to 0.65 against a usual 0.97 in the X9.0 hour and to 0.74
  against 0.95 in the X6.3 hour, while the share moved by 5 to 11 points.
- **A row below range is common on a quiet day.** On 8 Dec 2026, with no NOAA level at all, 7.8% of rows read below
  range. The rule alone gives about 1 in 15 by chance, since it asks for a value lower than 14 others. The flagged
  rows also came in runs: 5 to 10 rows in each hour from 12:00 to 18:00 UTC, most with Europe at one end. One of
  those rows had 88 of 91 pairs with one end silent, which is what a single busy receiver going off the air looks like.
- **So the count is shown as a count.** One row below range, or several in one hour, is not evidence of a flare or of
  absorption. The site gives the reading beside its usual range and says what it cannot tell apart.

## Not compared

The site shows NOAA's D-RAP model (absorption computed from GOES X-ray and proton flux) and this count in separate,
labelled blocks. It does not score the model against the count, and the reading rule above takes nothing from the
model. A comparison would need its own rule written down first: which D-RAP value over which region, which rows of
the count, what counts as agreement, and how many events decide it. This hindcast is not that check. It tests only
whether the count moves on days when a large flare is known to have happened.

## Limits

- Spots are as reported to WSPRnet.org and include duplicates and false decodes.
- The declared power is typed in by each operator and is not used here.
- WSPR stations are dense in Europe, North America, Japan and Australia and sparse elsewhere, so many region pairs
  never reach 20 pairs.
- Everything rests on one volunteer-run server (wspr.live). When it cannot be read, the site says there is no
  current reading.
- Regions are boxes, so a station near an edge can fall in the neighbouring region.

# HF radio as observed: the NCDXF/IARU beacon count (rule hf-beacon-1)

Written 11 Dec 2026, before the count was first shown on the site. Code: `tools/swx_beacons.py`. Test:
`tests/test_swx_beacons.py`.

## What is counted

The NCDXF/IARU International Beacon Project runs 18 beacons around the world. Each sends for ten seconds on 14.100,
18.110, 21.150, 24.930 and 28.200 MHz (the 20, 17, 15, 12 and 10 m bands) once every three minutes, on a published
schedule, so each beacon makes 20 transmissions an hour on each band at known times. The Reverse Beacon Network is a
set of automatic receivers that report every signal they decode; the network posts one file per UTC day a few
minutes after the day ends. The count reads the beacon decodes in that file. It is a measurement of what receivers
heard, a day late. It is not a measurement of absorption, and nothing from a model is in it.

Unlike the WSPR count, the transmitter set here is fixed and its schedule is known, so the count is of transmissions
heard out of a known number sent, not of pairs.

The rule, frozen as version `hf-beacon-1`:

1. A decode is tied to the beacon's own **transmission**: the latest scheduled transmission of that beacon on that
   band that began at or before the decode's time. On 10 Dec 2026, 16,837 of 17,219 beacon decodes (97.8%) were
   stamped 15 to 35 seconds after the scheduled start, so the schedule and the file agree. A decode whose
   transmission began before 00:00 UTC belongs to the day before and is left out.
2. Beacons are placed by the locator on NCDXF's own list; receivers by the country prefix the network's file gives
   them, each country in the region box that holds its capital (or the main town of an island prefix). The regions
   are the same eight boxes as the WSPR count and the model samples. On 11 Dec 2026 the network listed 350 receivers
   online with their locators: 344 fell in the same box by locator as by country. The other six were four in Russia
   east of 45 E, one in northern Japan, and one listed under Japan with a locator in Europe. A receiver whose country
   is not in the table is not counted; the day file gives their number (none on any of the 62 days read here).
3. A transmission is **heard** on a region pair when at least one receiver in the receiving region decoded it.
   **heard** for a band, a UTC hour and a region pair is the number of transmissions from the sending region's beacons
   heard in that hour: 0 to 20 for each beacon the region has (one to three).
4. **usual**, **low**, **high**: the median, lowest and highest of the same count for the same hour on each of the 14
   days before for which a day file is held.
5. An hour is **read** only when at least 10 of those 14 days are held and usual is at least 10 transmissions.
6. A read hour is "below its usual range" when heard is under every one of the earlier values and at or under three
   quarters of usual; otherwise "within its usual range".
7. The published reading is for the newest whole UTC day, by band and region pair: the hours read, the hours below
   range, and the day's count beside its usual value. The hour-by-hour counts are in a file of their own.

The receivers' callsigns in the network's file are used to count distinct receivers while the file is read. They
are not stored or published: the day file holds counts by band, hour and region pair only.

## Hindcast: the same three X-class flares and quiet day

Run on 11 Dec 2026 with the rule above, fixed before any of these days was read and unchanged afterwards, on the
network's archive files for each day and the 14 days before it (60 files, plus the two newest days). Flare times are
those used for the WSPR hindcast above (NASA DONKI). "All read rows" sums the count over every band and region pair
read in that hour.

| Hour (UTC) | What happened | Rows read | Below usual range | Transmissions heard, all read rows (usual) |
|---|---|---|---|---|
| 3 Oct 2024 11:00 | the hour before | 12 | 0 | 183 (176.5) |
| 3 Oct 2024 12:00 | X9.0 flare 12:08 to 12:27, peak 12:18, all inside the hour | 13 | 1 | 135 (187) |
| 3 Oct 2024 13:00 | the hour after | 15 | 0 | 218 (216) |
| 14 May 2024 15:00 | the hour before | 9 | 0 | 110 (128) |
| 14 May 2024 16:00 | X8.7 flare began 16:46, peak 16:51 | 10 | 0 | 121 (140) |
| 14 May 2024 17:00 | the same flare ended 17:02 | 10 | 1 | 112 (139) |
| 14 May 2024 18:00 | the hour after | 11 | 0 | 119 (140.5) |
| 22 Feb 2024 21:00 | the hour before | 11 | 0 | 230 (189) |
| 22 Feb 2024 22:00 | X6.3 flare 22:08 to 22:43, peak 22:34 | 10 | 0 | 194 (184.5) |
| 22 Feb 2024 23:00 | the hour after | 9 | 1 | 170 (159.5) |
| 8 Dec 2026, all 24 hours | no G, R or S level in NOAA's record | 340 | 18 (5.3%) | |

Over each whole flare day the share of read hours below range was 6 of 256 (2.3%) on 3 Oct 2024, 1 of 219 (0.5%) on
14 May 2024 and 5 of 175 (2.9%) on 22 Feb 2024.

The one row below range in the X9.0 hour was 20 m from Africa to Europe (5 heard, usual 13.5). In that hour all 13
read rows were under their usual value, and all 13 had Europe as the receiving end. The one row below range
in the second X8.7 hour was 20 m within North America (4 heard, usual 14.5, with 2 receivers decoding where 7 had
in the hours before).

## What this hindcast shows

- **Rows below range did not pick out any of the three flares.** 1 of 13, then 0 and 1 of 10, then 0 of 10. The
  hours before and after read the same.
- **The summed count moved in the X9.0 hour and in no other.** 135 transmissions heard against a usual 187 (0.72),
  where the hour before read 1.04 and the hour after 1.01. In the two X8.7 hours the sum was 0.86 and 0.81 of
  usual, but the hour before the flare was 0.86 as well. In the X6.3 hour it was 1.05.
- **Few rows can be read.** About 70 receivers decoded beacons on the 2024 days and 108 in December 2026. Only 9 to
  15 band and region pairs were usually heard in any one of the flare hours, nearly all of them ending in Europe or
  North America, where most receivers are. A whole region's sending side is one to three beacons.
- **A row below range is common on a quiet day.** On 8 Dec 2026, 5.3% of read hours were below range, 15 of the 18
  between 13:00 and 20:00 UTC, on paths from Africa and within North America.
- **Below-range hours come in runs with one cause.** On 10 Dec 2026, the first day published, 22 of 341 read hours
  were below range. Eleven of them were at 09:00 and 10:00 UTC on paths from the two beacons of the Middle East and
  South Asia region, nine of those to Europe on four and five bands at once. That day's largest flare was C2.0 and
  NOAA's G, R and S scales stayed at 0.
- **So the count is shown as a count, and it is a day old.** A below-range hour, or several, is not evidence of a
  flare or of absorption, and the reading cannot describe conditions now. The site gives the count beside its usual
  range and says what it cannot tell apart.

## Limits of the beacon count

- A day late: the newest reading is for the UTC day that ended last.
- A region has one to three beacons, and some beacons are off the air for long spells. On 10 Dec 2026, 13 of the 18
  were decoded more than a hundred times, three fewer than ten times and two not at all. A beacon going off the air
  lowers every row it feeds.
- Receivers are volunteers' stations and are switched on and off. The day file gives, per region and hour, how many
  receivers reported anything at all, and per row how many decoded a beacon.
- Receivers are placed by country, so a receiver in the part of a country outside its region's box is counted with
  its country.
- Only hours in which the path was usually heard are read. A path that is usually closed at that hour is not in the
  table, and an opening on it is not reported.
- Decodes stamped in the first seconds after midnight belong to transmissions of the day before and are left out, so
  the last minute of each day is slightly undercounted, the same way every day.
- The network's file is taken as posted. A file cut short would lower that day's counts and would sit in the usual
  range of the 14 days after it.
- The beacons step their power down from 100 W to 100 mW within each transmission. The count takes any decode of a
  transmission as heard and does not use the reported signal strength.
