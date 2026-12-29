# Aurora model and modelled geoelectric field in the space weather file

`tools/swx_ground.py` adds two keys to `site/data/swx/current.json` (contract `nf-swx/1`) and keeps day files of its
own. Both products are NOAA model outputs. Neither is an observation, and only reduced values are published: never
NOAA's grids.

| Key | Source (registry id) | What it is |
|---|---|---|
| `aurora` | `swpc-ovation` | OVATION Prime, NOAA's empirical model of auroral particle precipitation, driven by the solar wind and interplanetary magnetic field measured at L1. Where aurora should be for that solar wind. Not seen aurora; no cloud, daylight or moonlight. |
| `geoelectric` | `swpc-geoelectric` | NOAA's geoelectric field maps: the field at the ground in mV/km, calculated from measured ground magnetic field (USGS and Natural Resources Canada observatories) and a model of Earth's conductivity. Not a measured field, and not a current in any line. |

Reader rules, as for the rest of the file: tolerate missing keys; a block with `stale: true` has no values and reads
as "no current reading", never as quiet; show each block's `label` with any value from it.

## `aurora`

- `label`, `kind` ("model"), `credit`, `stale`.
- `observation_time`: the time of the solar wind the model run used. `forecast_time`: the time the map is for.
  `lead_min`: the difference, normally the solar wind's travel time from L1 (about 30 to 90 minutes).
- `kp_fallback`, `driver`, `kp_fallback_rule`: when NOAA's solar wind input fails, the model is driven by Kp and has
  no lead time. NOAA's file has no flag for this, so `kp_fallback` is true when `lead_min` is under 10. The rule has
  not yet been checked against a live case.
- `hemispheric_power`: `north_gw`, `south_gw` (the newest 5-minute row), its `observation_time`, `forecast_time`,
  `lead_min` and `kp_fallback`, and the highest row so far in the UTC day (`north_max_today`, `south_max_today`,
  `rows_today`). NOAA's file restarts at 00:00 UTC. NOAA states no levels for hemispheric power; none are applied.
- `north`, `south`: `max` (`value`, `lat`, `lon`: the highest cell); for each threshold in `thresholds` (10 and 50):
  `cells_<t>`, `reach_<t>` (the cell at or above it nearest the equator) and `edge_<t>` with `equatorward` and
  `poleward`, 72 latitudes each, one per `lon_step` (5) degrees of longitude from `lon_start` (-180) eastward, null
  where no cell reaches the threshold. Latitudes and longitudes are geographic. The thresholds are two of the three
  steps NOAA marks on its own map (10%, 50%, 90%): display steps, not alert levels.
- `episodes`: one entry per G episode of the file's `episodes` list, same `id`: `hp_north_max`, `hp_south_max`
  (`gw`, `observation_time`), `reach_10_north`, `reach_10_south` (`lat`, `lon`, `observation_time`), with `hp_rows`
  and `maps` saying how much was read while the episode lasted.

## `geoelectric`

- `label`, `kind` ("model"), `unit` ("mV/km"), `credit`, `caution` (NOAA's words), `coverage_note`, `how_to_read`,
  `stale` (true only when no model could be read).
- `models.us_canada_1d` (the lower 48 United States and Canada up to 60 N) and `models.conus_3d_emtf` (the contiguous
  United States where magnetotelluric surveys exist; NOAA recommends it inside its coverage). Each: `name`, `covers`,
  `method`, `stale`, `map_time` (from the map's file name), `observatories`, `cells`, `extent`, `max` (`mv_km`, `lat`,
  `lon`, `ex_north`, `ey_east`, `quality_flag`, `nearest_observatory_km`), `p99_mv_km`, `median_mv_km`,
  `quality_flags`, `grid` (`lat_edges`, `lon_edges`, `max_mv_km` by 5-degree block, null where the model has no cell)
  and `max_24h` (highest cell and highest 99th percentile among the maps read in the last 24 hours, with `maps`). Both highest cells carry `near`, the place in words ("near Fort Smith, Canada"), null when it can't be named.
- There is no value outside the two models' coverage. A null block is outside the model, not a zero. Draw nothing
  beyond the blocks that carry a value.
- `max` is one cell of one map and can be an artefact of an observatory's data, which NOAA does not correct in real
  time. Read it beside `p99_mv_km`.
- `sampling`: `storm` (true while a storm window is being read), `windows`, `rule`, `maps_this_run`, `maps_left`.
  Every run reads the newest map of each model. From 3 hours before to 3 hours after each 3-hour window with Kp 5-
  (4.67) or more, every 1-minute map NOAA still lists is read, the 5-minute marks first, within a time budget.
- `episodes`: one entry per G episode, same `id`: per model `max`, `p99_max` and `maps`.

## Day files

`/data/swx/aurora-geoelectric/index.json` lists the days; `/data/swx/aurora-geoelectric/<day>.json` holds, for one UTC
day: the hemispheric power rows (`observation time`, `lead_min`, `north_gw`, `south_gw`), one entry per OVATION map
read (`max` and `reach_<t>` per hemisphere), and per geoelectric model the maps read (`map time`, `max_mv_km`, `lat`,
`lon`, `p99_mv_km`), the day's `max`, `p99_max`, the highest value by 5-degree block and `maps` of 1,440. A highest
value is the highest of the maps read, never more. A day closes 13 hours after it ended and is not changed after that.
Between runs the files are kept as `<day>.swx-aurora-geoelectric.json` in release `swx-data-YYYY-MM`.

### `solar_wind`: gaps in the model's input

A day file also holds `solar_wind`, from NOAA's 1-minute real-time solar wind files (`json/rtsw/rtsw_wind_1m.json`
and `rtsw_mag_1m.json`, about 24 hours each). Days closed before this was added do not have it. It does not depend on
the `kp_fallback` rule, so it can be used to check it.

- `speed_gap_min`, `bz_gap_min`: minutes of the day with no active row carrying a speed, or Bz.
  `speed_checked_min`, `bz_checked_min`: how many of the day's 1,440 minutes were checked. A minute not checked is
  unknown, not covered. The index carries the two gap counts, null where nothing was checked.
- `speed_gaps`, `bz_gaps`: each gap of 10 minutes or more, as first and last minute (UTC).
- `speed`, `bz`: the checked and missing stretches behind those figures. A minute read again takes the newer answer.
- `ovation_headers`: present when a gap of 10 minutes or more was open at a run: `Model_Run Time`,
  `Observation Time`, `Forecast Time` and `Forecast Kp` from the head of `text/ovation_latest_aurora_n.txt`, with when
  it was read and how long each gap had been open. The grid is not kept.

A missing minute says NOAA's file had no active value for it when read. It does not say why. The newest 10
minutes are left for a later run, because they may not have arrived yet.

## Limits

- OVATION is a statistical model: it gives the usual precipitation for a given solar wind, not the fine structure of
  one night's aurora.
- The first run after 00:00 UTC cannot see the hemispheric power rows NOAA posted after the previous run, so a day's
  last rows can be missing; `hp_rows` in the index says how many of 288 are on file.
- NOAA advises "caution in the utilization of the Geoelectric Field Maps for operational mitigation of geomagnetic
  hazards without prior investment in a validation study". No open live measured geomagnetically induced current was
  found to set beside the model.
