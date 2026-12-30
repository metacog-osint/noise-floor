# Noisefloor

**Site:** https://noisefloor.theintelligence.company

Noisefloor is a daily world map of where aircraft lost GPS accuracy or were shown false positions, worked out from public aircraft broadcasts. It measures effects and how unusual they are for each place, and it does not say who caused them.

![Share of capable aircraft with accuracy worse than 10 m, hour by hour in October 2025. It jumps when the EGNOS correction service failed on 13 October and drops when the aviation service returned on 17 October.](docs/validation/img/phase1_2_egnos_timeline.png)

*An outage of EGNOS, Europe's GPS correction service, found from aircraft data alone to within an hour. The outage began on 13 Oct 2025. The Open Service returned that day and the aviation service returned on 17 Oct.*

**Checked against another map.** Each update scores Noisefloor against [GPSJam](https://gpsjam.org/), a public map made from other receiver networks. An area-day is one area of about 87,000 km² on one day. These figures were worked out on 30 Dec 2026:

| Measure | 30 Nov to 29 Dec 2026 | 1 Oct 2025 to 29 Dec 2026 |
|---|---|---|
| Hit rate: of GPSJam's area-days at jamming scale, the share Noisefloor also has | 0.617 | 0.726 |
| The same, with areas Noisefloor sees too little of counted as misses | 0.333 | 0.350 |
| False-alarm ratio: of Noisefloor's area-days at jamming scale, the share GPSJam does not have | 0.185 | 0.160 |

The pass marks for the whole period are a hit rate of 0.70 or more and a false-alarm ratio of 0.30 or less. The hit rate has been under 0.70 in every month since August 2026. [Method, limits and latest figures](https://noisefloor.theintelligence.company/validation#agreement).

**What failed:** satellite radar did not detect announced US GPS tests, one satellite could not find 31 listed US radar sites, and a stricter label for confirmed spoofing missed two of its marks. [Every check, with its result](https://noisefloor.theintelligence.company/validation).

**What it has shown:**

- It finds the known interference over the Baltic, the Black Sea and the Caucasus.
- It separates geomagnetic storms, which cost aircraft 10 m accuracy, from the larger errors that jamming causes.
- It recovered both bursts of the GPS loss over the San Francisco Bay Area on 22 Sep 2026, and it matched an announced GPS test at White Sands in October 2025 day by day.
- On the worst days over the southern Baltic, aircraft stop sending a position instead of reporting a poor one. On 9 May 2026 three in four aircraft crossing that area sent none, so the map also has a "Fewer aircraft than usual" view.

It runs every day in GitHub Actions. Each new day is processed at about 06:00 UTC and published to the [map](https://noisefloor.theintelligence.company/map) and the [charts](https://noisefloor.theintelligence.company/charts). History goes back to 1 Oct 2025, and every day's files can be downloaded from the [data releases](https://github.com/metacog-osint/noise-floor/releases) (ODbL). It uses only sources whose licences allow it, and each one is recorded in a [licence registry](registry/sources.csv) before use. The project belongs to The Intelligence Company.

## What it measures

From each aircraft's own ADS-B position-quality reports, it computes the share of aircraft in each H3 hex whose GNSS accuracy was degraded, per day, hour and minute, at two thresholds:

- **93 m (NACp < 8):** jamming-scale loss
- **10 m (NACp < 10):** only for aircraft that showed 10 m capability that day; storms and SBAS outages show here

It is an **effect** measure, not attribution. Read [`docs/method-card.md`](docs/method-card.md) for what it can and can't tell you.

## Layout

| Path | What |
|---|---|
| `pipeline/pnt_daily.py` | One adsb.lol day to per-hex daily, hourly and per-minute degradation (about 1 to 1.5 min per worldwide day) |
| `pipeline/pnt_analysis.py` | SBAS service flag, same-hour baselines and anomaly events, minute-burst events |
| `pipeline/run_days.py` | Process date ranges, skipping days already done |
| `pipeline/daily_job.py` | The daily run and the backfill: download, process, analyse, publish to the monthly data releases |
| `pipeline/faa_gps_tests.py` | Announced US GPS interference tests from the FAA's public flight advisories |
| `.github/workflows/` | CI, the daily run, the backfill and the site deploy |
| `site_src/`, `tools/build_site.py` | The public site (generated into `site/`) |
| `collectors/` | Community collectors (Bluesky, RSS/Atom). The account and feed lists are private and not in this repo. |
| `nisar/` | NISAR L-band lane: emitters inside NISAR's receive bands (incl. GPS L2), sites and cross-fixes. Runs daily; the areas marked public are on the map as leads, not attribution. See [`docs/validation/nisar.md`](docs/validation/nisar.md) and [`nisar/README.md`](nisar/README.md) |
| `registry/sources.csv` | Licence registry: every source, its licence, and what it may be used for. Checked by `tools/check_registry.py`. |
| `docs/` | Design, method card and validation reports with figures |
| `tools/` | Validation scripts and repository checks |
| `tests/` | Offline tests (synthetic data, no network) |

## Data and licences

| Source | Licence | How it is used |
|---|---|---|
| ADS-B traces | [adsb.lol](https://www.adsb.lol/) globe_history, ODbL 1.0 | Ingested. Derived hex data is published under ODbL, with attribution on every map. |
| Kp index | GFZ Potsdam, CC BY 4.0 | Ingested |
| Announced GPS tests | FAA flight advisories (faasafety.gov), US government work | Ingested as declared events |
| Basemaps | Natural Earth, public domain | Ingested |
| GPSJam | No licence stated | Comparison only: side-by-side maps and the outside agreement check (`docs/validation/agreement.md`), which publishes statistics about the comparison. Never an input. |
| Stanford RFI | CC BY-NC 4.0 | Validation statistics, with credit. Feeds no map, measure or event. |
| OpenSky | — | Visual comparison only. Never ingested. |
| Sources under non-commercial licences (Global Fishing Watch, Cloudflare Radar) | NC | Used with the credit they ask for; Noisefloor is non-commercial. Cloudflare Radar stays in private digests. |

## Run locally

```bash
pip install -r requirements.txt            # h3, orjson, pyarrow (add requirements-dev.txt for figures)
python pipeline/pnt_daily.py 2025-10-16 --raw <folder with the day's adsb.lol tar or split parts>
python pipeline/pnt_analysis.py 2025-10-16
for t in tests/test_*.py; do python "$t"; done
```

## Not in this repository, by design

Watch configuration (areas of interest, keywords, followed accounts, alert history) and private notes stay out of the repo. A pre-commit hook and CI check block a private term list.

## Licence

Copyright (C) 2026 Thomas Brummer, The Intelligence Company.

**Code:** Licensed under the GNU Affero General Public License, version 3
only (AGPL-3.0-only; full text in [`LICENSE`](LICENSE)). You may use, change and share the code; if you share a changed
version, or run one as a service that others use over a network, you must offer its source under the same licence.
Versions published from 15 to 27 Oct 2026, before the switch, were released under the MIT licence and stay available
under it. Libraries the code uses (Python packages, Leaflet, h3-js) keep their own licences.

**Data outputs:** ODbL 1.0, as derived from adsb.lol. Validation figures carry their own attribution.

**Fonts:** IBM Plex Sans and IBM Plex Mono, SIL Open Font License 1.1 ([`site_src/fonts/OFL.txt`](site_src/fonts/OFL.txt)),
served from the site itself.

## AI assistance

The Intelligence Company builds and maintains this repository with AI coding agents (Anthropic's Claude Code).
Automated tests run on each pull request.
