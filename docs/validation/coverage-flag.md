# Feeder coverage flag: where Noisefloor's ADS-B view is thin (17 Nov 2026)

## Why
adsb.lol's feeders leave some busy airspace almost unseen: Ethiopia and the Volga-Urals read zero aircraft on most
days, and western Russia and Pakistan / northern India read a fraction of the traffic GPSJam sees
(`docs/validation/bad-any.md`). A quiet reading there means "not seen", not "no interference". A reader needs to
know where that is, every day, from Noisefloor's own files.

## The flag
`<day>.coverage.json` (release `pnt-data-YYYY-MM`, ODbL; made daily from 17 Nov 2026, and built from each published
map for 1 Oct 2025 to 16 Nov 2026 on 18 Nov 2026, so every published day has one), one row per H3 res-2 region:
`[h3_2, covered, thin]`. A res-4 cell is **covered** when it has 3 or more aircraft. A region is **thin** when fewer
than 10 of its 49 res-4 cells are covered. **A region not listed has no covered cell and is thin.** Made by
`tools/feeder_coverage.py` from the day's `map.json`, after it, in the daily run. It uses only Noisefloor's own counts.

## Test (pre-registered before any data was read)
Truth, for testing only: a region-day is thin when Noisefloor covers fewer than half of the res-4 cells that GPSJam's
daily file covers (3 or more aircraft), scored only where GPSJam covers 10 or more cells. Three Noisefloor-only rules
were stated in advance: A, fewer than 10 covered cells; B, under half the region's own 30-day median; C, A or B.
Pass: recall 0.8 or more and precision 0.6 or more on C, with Ethiopia, the Volga-Urals and western Russia flagged
on at least 80% of their thin days. Days: 2-15 Nov 2026 (14 days, 15,660 scored region-days, 5,844 truly thin).

| Rule | Recall | Precision |
|---|---|---|
| A: fewer than 10 covered cells | 0.85 (4,952 / 5,844) | 0.95 |
| B: under half its own 30-day median | 0.05 | 0.92 |
| C: A or B | 0.85 (4,966 / 5,844) | 0.95 |

Thin region-days flagged, by area (centre in the box): Ethiopia 21 / 21, Volga-Urals 59 / 59, western Russia
124 / 124, Pakistan / N. India 126 / 126, Baltic 5 / 5, Myanmar 45 / 55, Black Sea 11 / 18, Gulf 37 / 52,
Caucasus 19 / 31. False flags: 0-7 per area.

**Passed.** Rule A is published; B adds almost nothing (a region that is always thin has a low median of its own).

## How to read it
- 37% of the scored region-days were thin: adsb.lol is short of feeders over much of the world, not only in the
  named gaps.
- Misses are partial coverage: a typical missed region has 14 covered cells where GPSJam has 42. Treat a region
  with 10-20 covered cells with care, above all in the Gulf, the Caucasus and the Black Sea.
- False flags fall in sparse airspace where GPSJam itself covers about 12 cells (median), so using another source
  there costs little.
- GPSJam's files were used only to score the rule (as in the source registry: validation comparison only). Nothing
  from them is in the published file.

# Coverage classes and calibration flags (coverage/2, 17 Dec 2026)

## Why
`thin` alone could not say where Noisefloor sees nothing at all. A reader of the board, the feed or the release files
needs to write "not covered" where that is true, not imply quiet.

## The classes
Per H3 res-2 region and UTC day (`tools/feeder_coverage.py`):

- **not covered**: fewer than 3 of the region's res-4 cells have 5 or more aircraft. Noisefloor's region test (jamming
  scale: 3 or more such cells reading about 10% or more severe GPS error, `tools/events.py` `LEVEL_MIN_HEXES`,
  `LEVEL_MIN_AIRCRAFT`) cannot fire below that, so the floor is the method's own.
- **thin**: otherwise, fewer than 10 of its 49 res-4 cells have 3 or more aircraft (the rule above).
- **covered**: the rest.

`<day>.coverage.json` lists every region that holds land (`site/data/cell_countries.json`) and every region where
aircraft were heard: columns `h3_2, covered, thin, cells_5, class, aircraft_hours, calibration`. The first three keep
their coverage/1 meaning. `aircraft_hours` is distinct aircraft summed over the day's UTC hours
(`<day>.region_hourly.parquet`, made from 17 Nov 2026); it is null when that file is missing. A `countries` block gives,
per country, the class of each listed city (`site/data/places.json`, Natural Earth populated places): **not covered**
when every listed city lies in a not-covered region, **thin** when none lies in a covered one, **partly** when some do
and some lie in not-covered regions.

## Test (criteria written in the test script before it ran)
Truth, for testing only: GPSJam's daily files (validation comparison only, as in the source registry). Days: 18, 20,
24 and 26 Nov and 1, 3, 5, 8, 10, 12 and 14 Dec 2026; 16,251 region-days where GPSJam covers at least one cell (3 or
more aircraft). GPSJam saw interference in a region-day when 3 or more of its cells read more than 10% bad; Noisefloor
showed it when 1 or more of its cells with 5 or more aircraft read more than 10% on `bad_any`. Pass: Noisefloor shows
it on 20% or fewer of GPSJam's interference region-days in not-covered regions, and on 70% or more in covered ones.

| Class | Region-days | Noisefloor covers, of GPSJam's cells | GPSJam interference region-days | Noisefloor shows it |
|---|---|---|---|---|
| covered | 8,266 | 86% | 448 | 98% |
| thin | 1,315 | 30% | 68 | 97% |
| not covered | 6,670 | 4% | 414 | 19% |

**Passed**, narrowly on the not-covered side: in 19% of those region-days Noisefloor had one or two high cells, never
the three its region test needs. A second floor was tried with it, fewer than 24 aircraft-hours in the day: it moved
284 more region-days (1.7%) to not covered, one of them with GPSJam interference, so it is not part of the rule. The
class needs only the map file, which every published day has, and the map's click card applies the same rule.

## The named gaps, 17 Nov to 14 Dec 2026 (28 days)
Regions holding Ethiopian land; the Volga-Urals box (50-58°N, 44-60°E); western Russia (Russian land in 52-60°N,
28.5-40°E); Pakistani land and Indian land north of 23°N.

| Area | Regions | Region-days | Not covered | Thin | Covered |
|---|---|---|---|---|---|
| Ethiopia | 25 | 700 | 100% | 0% | 0% |
| Volga-Urals | 10 | 280 | 97.5% | 2.5% | 0% |
| Western Russia | 7 | 196 | 87.8% | 12.2% | 0% |
| Pakistan / northern India | 49 | 1,372 | 60.6% | 8.9% | 30.5% |

Moscow's region reads 351 aircraft-hours a day (median) but only about 5 covered cells: the aircraft are heard near a
few receivers. On 14 Dec 2026, 75 countries and territories had every listed city in a not-covered region (among them
Ukraine, whose airspace is closed, Ethiopia, Sudan and Yemen), 16 more had none in a covered region (among them Iran,
Iraq and Kazakhstan), and big cities such as Riyadh, Shanghai and Chengdu were not covered either.

## Calibration flags
Per region-day, in `calibration` (ids) and the top-level `calibration` and `calibration_flags` blocks:

- `bad_any_busy_traffic` (over-reads `bad_any`): every region whose centre lies in 18-37°N, 118-96°W, on days whose
  map has the column (`bad-any.md`, "Known over-read"). Static: the over-read showed on every day checked. The milder
  over-reads `bad-any.md` names for the Baltic, Latvia / Estonia and Myanmar (1.2-1.5 times GPSJam) are not flagged:
  they are within the spread between the two sources elsewhere.
- `position_loss` (under-reads the severe share): 25% or more of the aircraft heard in the region (300 or more
  aircraft-cells) sent no GNSS position (`<day>.loss_daily.parquet`, `position-loss.md`). The controls there read 1-2%
  across central Europe and up to 18% in central Poland. On 10 days (18, 22, 26 Nov; 1, 3, 5, 8, 10, 12, 14 Dec 2026)
  6,293 region-days had 300 or more heard; the 99th percentile was 25.4%, and the 65 region-days at 25% or more lay in
  Kaliningrad, Lithuania, north-eastern Poland, southern Finland, Estonia and the Gulf of Finland, with single days in
  south-eastern Poland, Romania, Hungary and over Gotland.
- `sbas` (over-reads the 10 m measure, `capable_bad10`): the day's `sbas.json` flagged hours (outage or degraded) in
  an SBAS service box (`pipeline/pnt_analysis.py` `SBAS_AREAS`), with the hours. Method card, "SBAS outages". On each
  of those 10 days some area had flagged hours, mostly SouthPAN for 1-4 hours.

## Where it shows
- `site/data/gnss/<day>.json` (the map's day file) gains a `coverage` block: `covered`, `thin` and `not_covered`
  region lists (regions with a cell of 3 or more aircraft; a region in no list is not covered), `flags` and
  `calibration`.
- `board.json` `coverage`: the newest day's not-covered and thin countries (nearest first to an area at jamming scale
  in the last 30 days), big cities not covered elsewhere, the calibration flags with where they apply, and `line`, the
  Today page's sentence. Rows in `changes.new`, `below` and `ended` carry `coverage`, their region's class.
- Feed (`tic-feed/2`, additive): the summary item's `coverage` object; `coverage_class` on new, below and ended region
  items (a below item in a not-covered or thin region says so in its summary); `calibration` on events in a flagged
  region.
- Notable places (`site/data/hotspots/<day>.json`): `coverage` (the worst class among the place's regions) and
  `calibration` (each flag's text and whether it touches the severe share the ranking uses).
