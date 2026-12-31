# A standing list for spoofing

**Status:** rule and marks only, written 31 Dec 2026. The rule has not been run on any day. Results will be added below the rules, whatever they are.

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
