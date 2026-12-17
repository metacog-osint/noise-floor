# Blind spots: GPSJam's jamming-scale region-days that Noisefloor can't score (first run, 17 Dec 2026)

**Tool:** `tools/blind_spots.py`, tests in `tests/test_blind_spots.py`. **Page:** `/validation#blind-spots`.
**Files:** `/data/blind-spots/index.json` and `/data/blind-spots/blind-spots.csv`, rebuilt at each deploy after
`tools/agreement.py` from the GPSJam days it keeps.

## What it counts

A **blind region-day** is an H3 res-2 region (about 87,000 km²) and UTC day where GPSJam's daily map is at jamming
scale (3 or more res-4 cells with 5 or more aircraft scoring 10 or more, the outside check's rule) and Noisefloor's
`<day>.map.json` has fewer than 10 of the region's 49 res-4 cells with 3 or more aircraft. These are the outside
check's `coverage_misses` (`docs/validation/agreement.md`), counted from the same inputs. Each also gets its
`feeder_coverage.py` class: **not covered** (fewer than 3 cells with 5 or more aircraft) or **thin**.

Regions are ranked by blind days. For each, the other Noisefloor measurements that cover it:

| Measurement | Covers the region when |
|---|---|
| Radiosonde (weather balloon) | a launching site in `site/data/sonde-sites.json` lies within 300 km of the region's centre |
| Amateur pico balloons | the centre lies inside an area of the 90-day read (`docs/validation/pico.md`, 17 Sep – 16 Dec 2026) |
| IGS ground station | a station Noisefloor reads daily (`tools/ground_roti.py` `STATIONS`; ROTI and the L1-drop pilot) lies within 200 km |
| NISAR | the centre lies inside a public NISAR watch area (the newest `<day>.nisar.json`) |
| Sentinel-6A, CYGNSS, COSMIC-2 | the layer flagged the region (CYGNSS: a res-3 cell inside it) on at least one of its blind days |

A region with none is marked **no Noisefloor sensor**. One with only the satellite layers is
`region_scale_only`: Sentinel-6A and COSMIC-2 read areas about 2,000 km across, so they place interference near a
region, not in it.

## First run: 1 Oct 2025 – 15 Dec 2026 (438 days)

- **11,780 blind region-days in 180 regions** (the outside check's 11,780 coverage misses, matched exactly):
  9,449 not covered and 2,331 thin.
- **7 regions (77 region-days) have no Noisefloor sensor**; **27 regions (1,819 region-days)** are covered only by
  the satellite layers.
- Inputs: 299 launching radiosonde sites, 13 pico areas, 33 IGS stations, 11 NISAR areas; Sentinel-6A files on 82
  days, CYGNSS on 425, COSMIC-2 on 80 (the site's copies, which hold only days with flagged cells).

The ten regions with most blind days:

| Rank | Place | Blind days | Not covered | Last 90 days | Other measurements |
|---|---|---|---|---|---|
| 1 | near Angarsk | 374 | 374 | 86 | IGS; Sentinel-6A |
| 2 | in Kazakhstan, 240 km S of Atyrau | 343 | 336 | 51 | radiosonde; Sentinel-6A |
| 3 | in the Andaman Sea, 170 km S of Yangon | 343 | 42 | 34 | pico; Sentinel-6A; CYGNSS; COSMIC-2 |
| 4 | in Myanmar, 180 km NW of Yangon | 338 | 333 | 18 | pico; Sentinel-6A; CYGNSS; COSMIC-2 |
| 5 | near Ulan-Ude | 335 | 335 | 87 | Sentinel-6A |
| 6 | near Minsk | 326 | 283 | 60 | radiosonde; pico; NISAR; Sentinel-6A |
| 7 | in the Caspian Sea, 200 km NE of Baku | 323 | 323 | 27 | Sentinel-6A |
| 8 | in Azerbaijan, 210 km W of Baku | 320 | 281 | 26 | pico; NISAR; Sentinel-6A; COSMIC-2 |
| 9 | near Tbilisi | 319 | 79 | 9 | radiosonde; pico; NISAR; Sentinel-6A |
| 10 | near Smolensk | 314 | 258 | 72 | radiosonde; Sentinel-6A |

No Noisefloor sensor:

| Place | Blind days | First | Last |
|---|---|---|---|
| in Russia, 360 km SW of Vorkuta | 62 | 4 Oct 2025 | 12 Feb 2026 |
| in Russia, 190 km N of Tyumen | 4 | 26 Dec 2025 | 21 Jun 2026 |
| in Russia, 370 km SW of Okha | 4 | 21 Dec 2025 | 27 Dec 2025 |
| near Bratsk | 3 | 18 Dec 2025 | 30 Dec 2025 |
| in Venezuela, 190 km NW of Ciudad Guayana | 2 | 29 Oct 2025 | 19 Nov 2025 |
| in Russia (62.8 N, 56.3 E) | 1 | 28 Nov 2025 | 28 Nov 2025 |
| in Russia, 330 km N of Khabarovsk | 1 | 31 Jan 2026 | 31 Jan 2026 |

Satellite layers only, most blind days first: near Ulan-Ude (335), in the Caspian Sea 200 km NE of Baku (323),
300 km NW of Kirov (303), 300 km SE of Archangel (252), 210 km E of Tyumen (139), 150 km NE of Chelyabinsk (123),
near Rudniy (73), 260 km NE of Angarsk (66), near Kabul (53, all in the last 90 days).

## Limits

- A blind day is GPSJam's reading, not Noisefloor's: GPSJam's receivers heard aircraft with severe GPS error where
  Noisefloor's heard too few aircraft to judge. GPSJam is another map from aircraft broadcasts, not ground truth.
- A measurement listed for a region covers the place; it does not confirm the interference on those days. The
  radiosonde, pico, IGS and NISAR rows are about position, not about a detection on the blind days.
- The satellite layers flag wide areas. CYGNSS flagged the Andaman Sea and Myanmar regions (ranks 3 and 4) on every
  blind day it has data for: that says the area is noisy for CYGNSS, not that it placed this region's interference.
- The pico read is one 90-day research read (in-sample rules), not a daily measurement.
- GPSJam states no licence or terms; the files carry counts of region-days, never GPSJam's cell values.
  Comparison: GPSJam (gpsjam.org, John Wiseman), built from airplanes.live and ADS-B Exchange data.
