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
