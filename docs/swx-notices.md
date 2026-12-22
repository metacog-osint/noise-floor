# Space weather notices of other centres

`tools/swx_notices.py` keeps what two more forecast centres issue, as issued, and publishes it beside the space weather
file (contract `nf-swx/1`). NOAA's alerts stay under `alerts` and the ICAO centres' advisories under `advisories`; these
notices have a key and a file of their own, so a reader never takes one centre's notice for another's.

| Centre | What | Source id |
|---|---|---|
| Space Weather Canada (Natural Resources Canada, Canadian Space Weather Forecast Centre) | The "Space Weather Alerts" Atom feed: major geomagnetic storm watches and warnings for Canada, some for a named zone, and notes of solar flares | `nrcan-swx-atom` |
| SIDC, Royal Observatory of Belgium (RWC Belgium) | The fast warning 'PRESTO' message, the start and end of the "ALL QUIET" alert, and the daily bulletin on solar and geomagnetic activity | `sidc-rwc-products` |

## Rules

- **The centre's words.** Each notice carries its text as issued, its issue time and its own address. Fields are read
  from the words and never added to them: no notice is turned into a level of this project's own, and no level is read
  from PRESTO prose.
- **A watch is a forecast.** Space Weather Canada's glossary: a Major Geomagnetic Storm WATCH "is issued when conditions
  are favourable for the development of hazardous geomagnetic, and potentially ionospheric, activity that poses a threat
  to critical infrastructure and technology at or near the Earth" and "indicates that geomagnetic activity is possible
  but does not mean severe activity is imminent"; a WARNING "is an urgent alert issued when hazardous geomagnetic, and
  potentially ionospheric, activity that poses a significant threat to critical infrastructure and technology is
  occurring or imminent". SIDC's forecast lines and predicted values sit under a key named `forecast`.
- **Times.** Space Weather Canada writes times in Eastern time (EST, UTC-5, or EDT, UTC-4). `valid_from` and `valid_to`
  are those times in UTC, and `times_as_issued` keeps the words. A time that cannot be read as issued is null and named
  in `times_unread` (one entry of 4 Jul 2026 prints an end time as "DD MMM YYYY"); it is never guessed.
- **Zones.** Space Weather Canada names three zones of Canada: polar cap, auroral and sub-auroral. `zone` is the zone a
  statement names, or null when it names none.
- **In effect.** `in_force` is true for a watch or warning when it is in the centre's newest notice on file, is worded
  "is in effect", and its window holds the file's time; `upcoming` when the window has not begun. A statement worded
  "was in effect", or with an unreadable time, is never in force. SIDC's all-quiet alert is in force from its start
  message ("for the next 48 hours or until further notice") until its end message.
- **Order of issue.** Neither centre states what a notice replaces. A Space Weather Canada entry reads as the list of
  what the centre had in effect when it was issued: a later entry repeats a watch still in effect and leaves out a
  warning that has ended. `follows` and `superseded_by` give the order of issue for one centre and product; taking the
  later entry to stand in place of the earlier one is this project's reading of the feed.
- **Not read is not quiet.** While `notices.state` is present a centre was not read in that run. The kept notices are
  still listed, and the list is not a statement that nothing new was issued. A source entry with `stale: true` says
  the same per centre.

## Files

- `current.json`, key `notices`: `note`, `file`, `read` (the time each source was read, or null), `on_file` (counts),
  `on_file_from`, `in_force_count`, `state` (only when a centre was not read), `items` and `bulletins`.
  - `items`: notices issued in the last 7 days, any with a statement in force or upcoming, and the newest of each
    centre and product, newest first. Each: `id`, `issuer` (`NRCAN` or `SIDC`), `issuer_name`, `product` (`alert`,
    `presto`, `quieta`), `product_name`, `title`, `issued`, `text`, `statements`, `source`, `source_url`, `file` (the
    kept original), `credit`, `follows`, `superseded_by`, `newest`. Space Weather Canada's also carry `author` and
    `issued_as_written`. An id is the centre and the issue time (`NRCAN-20261108T043245Z`, `SIDC-presto-20261101T0810Z`).
  - a statement: `type` (`watch`, `warning`, `solar flare`, `all quiet`), `phenomenon` (the centre's name for it, as in
    "major geomagnetic storm"), `stated` ("is in effect", "was in effect", "erupted", "start", "end"), `zone`,
    `valid_from`, `valid_to`, `times_as_issued`, `times_unread`, `text`, `in_force`, `upcoming`; a flare note has
    `event_time`; an all-quiet start has `span_as_issued`.
  - `bulletins`: SIDC's newest daily bulletin without its text: `forecast` (`solar_flares`, `geomagnetism`,
    `solar_protons` word for word, and `days` with `f107` in sfu and `ap`), `observed` (the day before: `f107`,
    `ap_estimated`), `issued`, `file`.
- `notices.json`: the same notices for the last 400 days, SIDC's daily bulletins of the last 14 days with their full
  text, the two source entries, and `reading` (the definitions and rules above, with the glossary's address).
- Releases `swx-notices-YYYY-MM` (the month of issue, UTC): every notice as issued, one file each, none removed.
  `nrcan-swx_<issue time>Z.xml` is one entry's own bytes from the feed, `<entry>` to `</entry>`. The feed gives an entry
  a new `<id>` at every read (its first ten digits are the issue time; the rest change), so an entry is known by its
  issue time and the kept file holds the id of the read that first saw it.
  `sidc-<product>_<issue time>Z.txt` is one message's bytes as SIDC's archive served them. A different text with the
  same issue time is kept beside the first as `-2`.

## Collection

Read once at each build of the space weather file, inside a 20-second budget: Space Weather Canada's feed, and the
latest message of each SIDC product. When a SIDC message is new, the archive's answers for its UTC day and the day
before are read too, so two messages issued between runs are both kept. A centre that fails or runs out of time is
marked not read; it never stops the space weather file.

`tools/swx_notices_backfill.py` is a one-off that reads SIDC's by-date archive day by day (one request every few seconds) and
sends the PRESTO and all-quiet messages missing from the releases; it is run by hand, never in the deploy. The store on file from the first run: the feed's entries from
20 Jan 2026, and SIDC's messages from the newest of each product on 11 Dec 2026.

## Terms and credit

- **Space Weather Canada.** Canada.ca terms and conditions (https://www.canada.ca/en/transparency/terms.html, read
  11 Dec 2026): "Unless otherwise specified you may reproduce the materials in whole or in part for non-commercial
  purposes, and in any format, without charge or further permission, provided you do the following: exercise due
  diligence in ensuring the accuracy of the materials reproduced; indicate both the complete title of the materials
  reproduced, as well as the author (where available); indicate that the reproduction is a copy of the version
  available at [URL where original document is available]". Credit on every copy: "Space Weather Alerts", Space
  Weather Canada, Natural Resources Canada. This is a copy of the version available at
  https://www.spaceweather.gc.ca/atom/feed-en.xml
- **SIDC.** Royal Observatory of Belgium data policy (https://www.astro.oma.be/en/information/data-policy/, read
  11 Dec 2026): "Data presented by the ROB, may only be used for private, educational or scientific purposes. On each
  copy and each publication must be clearly mentioned the source (URL of the web page) and the name of the project
  and/or researcher. Commercial use of the presented data regardless in which form and by which means, is only possible
  after the express written prior consent of the Director general of the ROB." Credit on every copy: Source: SIDC,
  Royal Observatory of Belgium (RWC Belgium), https://www.sidc.be/, with the message's own address. This site is
  non-commercial and explanatory, which is read here as an educational purpose; the policy does not define the word.

The registry rows `nrcan-swx-atom` and `sidc-rwc-products` hold the same quotes and what else was read.
