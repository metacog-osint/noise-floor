# Nowcast: a provisional same-day reading (v0.1, 17 Dec 2026)

The daily files wait for adsb.lol's archive of the whole UTC day, posted the next morning, so they arrive 6 to 30
hours after the flights. `tools/nowcast.py` reads adsb.lol's live API (ODbL 1.0, registry row `adsblol-live`) for
the areas where GPS interference has been seen lately and gives the daily's measure for a window of minutes. Every
reading is provisional: the daily file for the same UTC day replaces it once published. It is started by hand
(`nowcast.yml`, Run workflow); the reading goes to the run's artifact and job summary, not to the site.

## Measure

- **Share:** in each H3 res-2 region, the share of aircraft with severe GPS error (NACp below 8: the aircraft reports
  its position could be off by 93 m or more), from live snapshots. Reports are kept as the daily keeps them: ADS-B
  version 2, type `adsb_icao`, ICAO address, barometric altitude 1,000 ft or more, NACp and NIC present, and a
  position at most 30 s old. An aircraft is severe in a region when half or more of its kept reports there are
  severe. A share needs 10 or more aircraft.
- **Usual level:** the median of the region's share in the same UTC hour (the hour holding the window's midpoint)
  over up to 30 published days before, from 7 or more days with 10 or more aircraft in that hour. It comes from the
  daily's `region_hourly` table (distinct aircraft per region-hour, live measure), so like is compared with like
  across the day's traffic pattern.
- **Level:** "above" or "below" its usual level at a difference of 5 points or more, else "near"; no level when the
  share and its usual level are both under 5% (the Today page's rule).
- **Window:** named by its first and last snapshot in UTC, for example "14:05–14:10 UTC".

## Where it looks

The API answers circles of up to 250 NM. The tool ranks regions by their interference hours on the published days
(an hour with 10+ aircraft and a severe share of 10% or more) and centres circles on the busiest regions not yet
inside one, up to `--circles` (default 30). The choice comes from published data only. A region is read only when
it lies wholly inside a circle.

## How it differs from the daily

- **Snapshots, not the whole hour.** The daily counts every aircraft that crossed the region in the hour; a snapshot
  sees the aircraft there at that moment. Two passes five minutes apart (the default) give more aircraft and let
  the half-of-reports rule work, but small regions stay noisy.
- **Post-exposure, approximated.** The daily leaves out aircraft still degraded after leaving interference (300 km
  or more from where they were first exposed, among mostly good peers). One snapshot has no history, so the tool
  uses readsb's own GNSS-loss marker (`gpsOkLat`, `gpsOkLon`: where the aircraft's GNSS position was last good):
  a severe aircraft 300 km or more from that point, in a region where 2+ other aircraft are under 25% severe, is
  counted apart (`post_exposure`). The marker is set only after a sustained loss (NACp 2 or less), so milder
  latching is not caught.
- **No avionics-suspect test.** The daily drops aircraft that are bad all day among good peers; a snapshot can't see
  a whole day, so the nowcast can read higher where one such aircraft flies.
- **Position loss is not counted.** As in the daily, aircraft that stop sending a GNSS position can't be graded.

## Checking it

`python tools/nowcast.py check <day>.nowcast.json` compares each region's nowcast share with the daily's share in
the same UTC hour once the day is published: regions compared, how many get the same level, and the median
difference in points. The nowcast stays provisional until enough of these checks are recorded here.

## Requests and data

The workflow runs every four hours, inside the hours 00, 04, 08, 12, 16 and 20 UTC: a run that starts in the last 10
minutes of an hour waits for the next hour, so that a reading never mixes two hours or two days.

Requests per run are circles × passes (60 by default), capped by `--max-requests` (120), and go out 5 s apart: the
API limits short bursts as well as the day (the first run, on 17 Dec 2026, got a 429 after 13 requests sent back to
back). A 429 with a Retry-After of 2 minutes or less is waited out once; a second one stops the run. The keyless API
allows 500 requests a day per IP address; an optional `ADSBLOL_API_KEY` is sent as `x-api-key`.
An anonymous key also allows 500 requests a day and lasts 30 days. When the API refuses the key, the run fails and says
so. Saved snapshots keep only the fields the tool reads, with each ICAO address replaced by a hash salted
per run, and are not uploaded. The reading holds counts per region only.

Contains data from adsb.lol (live API), ODbL 1.0.
