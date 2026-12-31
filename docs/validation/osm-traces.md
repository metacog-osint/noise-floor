# OpenStreetMap GPS traces: past false positions on the ground

**What it measures.** People upload GPS traces from phones and receivers to OpenStreetMap. A receiver that was fed a
false position records that position. This record counts, for a few small areas and each UTC day, the trace segments
that sit still at one point shared by several people on several days. It is past evidence: traces are uploaded later and
by few people, and nothing in a trace says where the receiver really was.

**Tool:** `tools/osm_traces.py`, with tests on invented traces in `tests/test_osm_traces.py`. It is started by hand.

**Source:** `osm-gps-traces` in `registry/sources.csv`. Credit: © OpenStreetMap contributors.

**Files:** counts stay private while the rule is tested. Nothing from this record is on the site or in the feed.

## Keeping the use small

OpenStreetMap's API exists for editing the map, and its usage policy says other use may be blocked. So this tool:

- It reads a short fixed list of small boxes around airports that aircraft and vehicles have been falsely placed at.
- It reads each box once, one request at a time, with a minute between requests.
- It stops on any refusal and tries no other route.
- It never reads the website's trace pages.

## Rule 0.1

1. Only points with a time count. A segment is one segment of a trace, cut to the box. A second copy of a segment, with
   the same first time, last time and number of points, is dropped as a duplicate upload.
2. A segment with fewer than 5 points in the box is not counted. A counted segment is `still` when 90% or more of its
   points lie within 150 m of its own middle point.
3. The area's shared point is the middle point of the still segment that has the most other still segments within
   150 m. It stands only when those segments fall on 5 or more days and come from 3 or more uploaders.
4. A segment is `at_point` when it is still and its middle is within 150 m of the shared point. Every other counted
   segment is `elsewhere`: a person moving through the box, or waiting somewhere else in it.
5. A day is `spoofed` when `at_point` segments come from 2 or more uploaders, and `lead` when they come from one. A day
   with only `elsewhere` segments is `not_seen`. A day with no counted segment has no record.

The rule is not told where the false point is. It was fixed before any area was read with it.

## Pass marks

- **Place.** In an area where another source has measured a false position, the shared point should be within 150 m of
  it.
- **Dates.** Days `at_point` should begin when the other source's false position began there. Days `at_point` before
  that date are false alarms, and their number is reported against the number of days with any trace before that date.
- **Real travellers.** An airport is a real destination. A person waiting in a terminal can make a still segment, so
  the count of `elsewhere` segments is reported beside the `at_point` count for every area.

## What it cannot show

- It cannot show where the affected receivers were, so it cannot place interference on the map.
- It cannot show jamming, and it cannot show that a day was free of spoofing.
- Few people upload traces. Most days with a count come from one uploader, and one device never makes an event.
- Traces without a user name count together as one uploader a day, so the number of uploaders is a lower bound.

## Privacy

The stored file holds counts for each area and day, and the shared point. No track, coordinate of a trace, trace name,
description, trace number or user name is written or printed. User names are used in memory to count separate
uploaders. While an area is being read, a working file holds one line of totals for each segment with uploaders as
salted hashes, and it is deleted when the area is complete.
