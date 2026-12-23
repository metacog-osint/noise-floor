# Day-by-day series for countries, seas and named regions

Made at every deploy by `tools/area_series.py` (contract `nf-areas/1`). Base URL
`https://noisefloor.theintelligence.company/data/areas/`:

| File | What it holds |
|---|---|
| `index.json` | every area with its definition, the meaning and unit of every column, missing and short days |
| `<id>.json` | one area: `day` and one list per column, one value a day since 1 Oct 2025 |
| `changes.json` | each area's last 7 days against the 30 before, with coverage in both windows |
| `cells.json` | each area's H3 cells |
| `area-days.parquet` | every area and day in one table |

Licence: ODbL 1.0, derived from adsb.lol. Outlines: Natural Earth (public domain).

## Areas
- `country-<code>`: the H3 res-4 cells (about 1,770 km²) whose centre is in the country, reaching 5 km past the coast. This
  is the airspace over land. A country too small to hold a cell centre takes the sea cell it lies in; five have none and
  are listed in `index.json` under `omitted_countries`.
- `sea-<name>`: the other cells, by the smallest Natural Earth marine area holding the centre. A sea leaves out the
  smaller named waters inside it: the Baltic Sea is without the Gulfs of Finland, Riga and Bothnia.
- `region-<name>`: named boxes the site already uses (the Trends page's areas, and wide boxes such as `region-wide-gulf`).
  They overlap countries, seas and each other.

Every cell is in exactly one country or sea (or `unassigned`), so per-cell columns add up to the day's map file. Some
inputs are published only per H3 res-2 region (49 cells). An area takes a region when it holds 5 or more of its cells,
or, with no such region, any it touches. Neighbours can share a region, so those columns don't add up across areas;
`index.json` names them.

## Your own area
For a box or a list of cells, the same columns come from the day files:

```
python tools/area_series.py get --box 50,160,72,-140 --start 2026-12-01 --end 2026-12-22 --out mine.csv
python tools/area_series.py get --area sea-baltic-sea --area sea-gulf-of-finland --start 2026-12-01
python tools/area_series.py get --cells cells.txt
```

A box is south, west, north, east. When west is greater than east, the box crosses the 180th meridian. The script also
reads the 30 days before the start, for the medians.

## What the numbers can't show
- **Null means not measured.** Where an area is not covered, a zero is written as null; a count above zero is kept.
  `partly` means much of the area went unseen, so a zero there speaks only for the part that was covered.
- **The severe share reads low under strong jamming.** Aircraft that stop sending a position drop out of it. Read
  `no_position_share_pct` beside it. That share is itself a lower bound, exists only from October 2026, and is null where
  ground stations placed no aircraft by multilateration.
- **Aircraft are counted per cell.** An aircraft that crosses ten cells counts ten times. Cells with one or two aircraft
  are not in the source files. Distinct aircraft per area are not published.
- **Spoofing episodes have two bounds.** `spoof_episode_cells` counts an episode in every cell it crossed;
  `spoof_episodes_at_least` is the most in any one cell. The number of episodes lies between them.
- **The spoofing detector's version changed** during the series; `index.json` lists the days of each version.
- **Small areas swing.** A share is given from 50 aircraft-cells, where one aircraft moves it by up to 2 points.
- `changes.json` holds measurements, not judgements. Check its aircraft and cell counts first: a change in coverage can
  look like a change in interference.
