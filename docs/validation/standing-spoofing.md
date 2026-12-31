# A standing list for spoofing

**Status:** done, 31 Dec 2026. The rule and marks were written first, and the rule passed every mark. The results are at the end of this file.

## The question
Noisefloor compares spoofing in each region with that region's own last 30 days. When spoofing goes on for months, the usual level
catches up with it, and the region reads "near its usual level". Severe GPS error has a separate list for this case
(`tools/standing.py`), which compares regions with a fixed level. This file sets out a list of the same kind for spoofing and
tests it before anything is published.

## What was known when the rule was written
- An audit on 29 Dec 2026 found that the 30-day median of spoofed aircraft-hours a day had risen from 0 to 150.5 in a wide Gulf area, from 0
  to 75 in the United Arab Emirates and from 5 to 91.5 in Myanmar.
- The spoofing detector's own checks are published in `spoofing.md`, `spoofing-v06.md` and `spoofing-v061.md`. At most 0.01% of
  aircraft-hours may be spoofed in the control regions, and 0.2% or more must be in the two groups of regions with known spoofing.
- 455 days from 1 Oct 2025 to 30 Dec 2026 are published, all but 6 May 2026, and every one has regional figures. Only their presence and the detector's version were
  checked. 437 days have version 0.6.1 and 18 have 0.6.2.
- The site's list of regions above their usual level on 30 Dec 2026 had been seen in part. It names two regions, in Saudi Arabia south of Doha (9
  spoofed aircraft-hours, usually 0) and in Russia east of Moscow.

No threshold below was chosen by looking at regional figures. Each comes from a published mark or from the severe-error list.

## The rule
A region is an H3 resolution 2 cell, about 300 km across. Its figures are `share2` in the daily files `<day>.spoof.json`: aircraft-hours, and
aircraft-hours in active spoofing episodes ("spoofed"), counted where the aircraft really were. The file leaves out regions with under 10
aircraft-hours, and these count as 0. The window is the last 30 published days to the day.

A region is **listed** when all of these hold over the window:
1. The median of its spoofed aircraft-hours a day is 5 or more. This is the smallest rise the site already reports for a region.
2. The median of its daily spoofed share is 1% or more. This is 100 times the limit for the control regions. A day's share counts only with 50 or more
   aircraft-hours.
3. The median of its aircraft-hours a day is 50 or more, and at least 20 days have 50 or more. These are the marks of the severe-error list.

It **stays listed** until one of the medians falls below 80% of its mark (4 spoofed aircraft-hours, a 0.8% share, or 40 aircraft-hours), or fewer than 20
days count. The severe-error list uses the same proportion.

A listing says that spoofing has gone on. It does not say that spoofing rose, who caused it or where a transmitter is.

## Days
- The first day the rule can judge is the 30th published day, 30 Oct 2025.
- **Part 1:** judged days up to 31 May 2026.
- **Part 2:** judged days from 1 Jun to 30 Dec 2026.

Each part must meet every mark by itself. The list is worked out once over all days, so a listing can run from part 1 into part 2.

## Marks
| Mark | Pass |
|---|---|
| M1. No false listing in quiet places | No region with its centre in one of the detector's six control boxes is listed on any day |
| M2. Spoofing goes on after the listing | On 80% or more of listed region-days, the region has spoofed aircraft-hours on at least 5 of the next 7 published days |
| M3. Regions do not come and go | 75% or more of the listings that begin in the part, 14 or more judged days before its end, last 14 judged days or longer |
| M4. The list adds something | On 50% or more of listed region-days, the present comparison reads "near" or "below" the usual level |
| M5. The known cases are found (part 2 only) | On 30 Dec 2026 a listed region has its centre in each of the detector's Gulf and Myanmar boxes and in a box round the United Arab Emirates (22.5 to 26.5°N, 51 to 56.5°E) |
| M6. The list can be read | On 95% or more of the days, 1 to 25 regions are listed |

- M2 leaves out days with fewer than 7 published days after them. The 7 days are outside the window that made the listing.
- M3 is not judged in a part with fewer than 4 such listings. It must then pass in the other part. If it is judged in neither, it
  has not passed.
- The first judged day starts a listing for every region that meets the rule, although its real start may be earlier. Those listings are left out of M3.

**Decision:** the list is published only if every mark passes. If one fails, nothing is published and the result is recorded here. A
changed rule would need new marks and days that this test has not read.

## Also reported, without a mark
- Every region listed on the last day, and every region ever listed outside the detector's boxes of known spoofing.
- The number of regions listed on each day (lowest, median and highest).
- The result with the share mark at 0.5% and at 2%, to show how much depends on that choice. The rule does not change because of it.

## Limits
- The detector misses spoofing that moves a position slowly without a jump, so the list can miss places too.
- A region with little traffic cannot be listed. Its absence does not mean that it is free of spoofing.
- No independent source says on which days a region was really spoofed. M1 and M2 test the list against quiet places and against
  later days, and neither proves that each listing is right.
- The three known cases in M5 come from the same data, so M5 only checks that the rule does what it was written for.

Run it with `python tools/standing_spoof.py test FOLDER --report FILE`, where the folder holds the `<day>.spoof.json` files of the `pnt-data-YYYY-MM` releases.

## Results (31 Dec 2026)
**The rule passed every mark in both parts.** The list is published from 31 Dec 2026.

| Mark | Pass | Part 1, 30 Oct 2025 to 31 May 2026 | Part 2, 1 Jun to 30 Dec 2026 |
|---|---|---|---|
| M1. Regions listed in the control boxes | None | None | None |
| M2. Listed region-days with spoofing on 5 or more of the next 7 days | 80% | 91.4% of 3,257 | 95.9% of 2,861 |
| M3. Listings that lasted 14 judged days or longer | 75% | 87.1% of 31 | 88.5% of 26 |
| M4. Listed region-days that read "near" or "below" usual | 50% | 84.2% of 3,257 | 87.7% of 2,991 |
| M5. The Gulf, Myanmar and the United Arab Emirates are found | All three | Not part of this mark | All three |
| M6. Days with 1 to 25 regions listed | 95% | 100.0% of 213 | 100.0% of 213 |

The list had 10 to 23 regions a day in part 1 (median 15) and 10 to 21 in part 2 (median 14).

### The share mark matters
The 1% mark was fixed before the test. The two other values were run only to show how much depends on it, and neither would have passed:
- At 0.5%, the list has more than 25 regions on 11.3% of the days in part 2, so M6 fails.
- At 2%, no region of the United Arab Emirates is listed on 30 Dec 2026, so M5 fails. M3 also fails in part 2 (73.3%).

### Regions listed on 30 Dec 2026
The figures are medians over 30 days.

| Region | Spoofed aircraft-hours a day | All aircraft-hours a day | Spoofed share | Listed since |
|---|---|---|---|---|
| Tver (Russia) | 95.5 | 337 | 27.9% | 2025-10-30 or earlier |
| Andaman Sea (170 km S of Yangon, Myanmar) | 22 | 307.5 | 6.9% | 2026-11-01 |
| Lahore (Pakistan) | 12.5 | 432 | 4.1% | 2026-10-26 |
| Andaman Sea (310 km SW of Bangkok, Thailand) | 8.5 | 258 | 3.2% | 2026-10-20 |
| Iran (180 km W of Bandar-e-Abbas) | 21 | 701.5 | 3.0% | 2026-11-16 |
| Riga (Latvia) | 9 | 332 | 2.8% | 2026-03-17 |
| Tallinn (Estonia) | 15 | 681 | 2.1% | 2025-10-30 or earlier |
| Gulf of Oman (160 km E of Dubai, United Arab Emirates) | 47 | 2,505.5 | 2.0% | 2026-11-28 |
| Tampere (Finland) | 6 | 337 | 1.9% | 2026-12-02 |
| Abu Dhabi (United Arab Emirates) | 41 | 2,245 | 1.8% | 2026-11-17 |
| Kaliningrad (Russia) | 5 | 276 | 1.7% | 2025-10-30 or earlier |
| Saudi Arabia (300 km S of Abu Dhabi, United Arab Emirates) | 5.5 | 280.5 | 1.7% | 2026-12-09 |
| Chiang Mai (Thailand) | 7.5 | 457.5 | 1.6% | 2026-11-26 |
| Doha (Qatar) | 34 | 2,284 | 1.6% | 2026-12-02 |
| Iași (Romania) | 5.5 | 419.5 | 1.4% | 2026-12-21 |
| Thailand (160 km NW of Bangkok) | 34.5 | 2,493.5 | 1.3% | 2026-11-24 |
| Hungary (250 km E of Budapest) | 19.5 | 1,358 | 1.3% | 2026-10-19 |
| Oman (270 km SW of Muscat) | 10.5 | 976 | 1.2% | 2026-12-09 |

### Regions outside the detector's boxes of known spoofing
17 regions with their centre outside those boxes were listed on at least one day. The table gives each centre and the number of judged days. Many lie close to a box. The regions in
eastern Hungary and north-eastern Romania are farther from one, and both were first listed in October 2026.

| Centre | Days listed |
|---|---|
| 53.1°N, 21.0°E | 380 |
| 15.0°N, 99.8°E | 205 |
| 12.5°N, 98.0°E | 171 |
| 33.9°N, 38.0°E | 164 |
| 30.6°N, 77.5°E | 141 |
| 33.0°N, 75.5°E | 139 |
| 21.9°N, 53.5°E | 127 |
| 60.7°N, 31.3°E | 85 |
| 61.4°N, 26.5°E | 83 |
| 55.8°N, 40.7°E | 76 |
| 47.9°N, 22.4°E | 73 |
| 46.8°N, 26.5°E | 63 |
| 22.5°N, 56.3°E | 58 |
| 50.5°N, 21.7°E | 50 |
| 36.8°N, 31.4°E | 26 |
| 23.1°N, 59.1°E | 25 |
| 51.4°N, 17.4°E | 16 |

### Looked at afterwards
This was not in the rules. Five spoofed aircraft-hours a day could come from one aircraft with faulty equipment, so the number of aircraft was checked. The detector counts an episode as active only when another aircraft was spoofed in the same region within an hour, so one aircraft alone cannot put a region on the list. The published files give only a lower bound for the number of aircraft in a region on a day. In December 2026 its median was 1 near Kaliningrad and Tampere and 1.5 near Riga, so few aircraft may be behind those three listings.
