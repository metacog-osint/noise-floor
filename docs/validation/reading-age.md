# How old an accuracy reading may be

**Status:** test plan, written 24 Dec 2026 before the ten test days were run. The published tables are unchanged.

## The question
About one trace point in four carries NACp and NIC. Between those points `pipeline/pnt_daily.py` keeps the last value,
with no time limit. After a break in an aircraft's track, an old value can grade a report in a cell the aircraft reached
much later.

Two days, 16 and 19 Dec 2026, were measured first. Each severe reading (NACp < 8) was compared with the
aircraft's next reading, if that came within 60 seconds. The next reading was also severe 86% of the time for readings
up to a minute old, 64% for those 1 to 5 minutes old, and 33% for those over 30 minutes old. Readings over a minute old graded 1.9% of reports.

## The rule under test
`--fresh-out` writes a second set of tables from the same read. The main set is the same with or without it.

1. The kept reports are the same in both sets, so the positions and the aircraft heard don't change.
2. A report is graded by the last NACp and NIC if each is at most 60 seconds old. Otherwise it is graded by the aircraft's
   next one, if that comes within 60 seconds. NACp and NIC are looked up separately, and both are needed.
3. If neither is close enough, the report's accuracy is unknown. An aircraft whose reports in a cell are all unknown is
   left out of `aircraft` there, and counted in `<day>.unknown.parquet`.

An old reading says nothing reliable about accuracy, but the position beside it is still a real, current position. The
unknown count keeps that information. It also shows where a severe share rests on fewer aircraft than were heard.

## The test
Ten days, fixed in advance: 8 Nov 2025, 8 Jan, 8 Mar (among the busiest), 7 May (about 6 hours of data), 11 Jun (the
quietest since 10 May by cells at jamming scale), 8 Aug, 12 Oct, 20 Nov (a major event in central Europe), 8 Dec and
21 Dec 2026. Neither of the two days measured first is among them.

| Mark | Passes when |
|---|---|
| Control | The main set equals the published daily table, in every column both have, on all ten days |
| A. Old readings are worse | Severe readings 1 to 5 minutes old are confirmed at least 10 points less often than those up to a minute old, on at least 9 days |
| B. The next reading is better | The first reading after a break of over 60 seconds is the truth. The next reading's severe calls are right at least 10 points more often than the old reading's, on at least 9 days. The next reading also misses fewer severe ones on those days |
| C. Little becomes unknown | At most 2% of aircraft-cells are unknown worldwide, and at most 10% in each daily-trend area with 50 or more, on at least 9 days |

The change in cells and regions at jamming scale, and in the severe share by area, is reported without a mark.

Run it with the `reading-age` workflow, or `python tools/reading_age_test.py day <day>` and then `score`.
