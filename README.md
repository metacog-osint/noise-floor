# Noisefloor

**Site:** https://noisefloor.theintelligence.company

This is an open-source picture of where the electromagnetic spectrum is being contested and what that does to positioning, navigation and timing (PNT) and to satellite communications. It is built only from sources whose licences allow it, and every source is recorded in a licence registry before it is used. The project belongs to The Intelligence Company.

**Status:**

- **Phase 1 is built and validated:** the PNT processor and its analysis, tested on 20 days. Key findings:
  - It finds the known Baltic, Black Sea and Caucasus hotspots.
  - It reconstructs the outage of the EGNOS aviation service on 13–17 Oct 2025 from aircraft data alone, to within an hour. The EGNOS Open Service had returned on 13 Oct.
  - It separates geomagnetic storms (10 m accuracy loss) from jamming-scale loss.
  - It recovers both bursts of the 22 Sep 2026 Bay Area GPS loss.
  - It tags aircraft whose avionics stay latched after crossing a jammed area.
  - It matches an FAA-announced GPS interference test at White Sands (Oct 2025) day by day.
- **Phase 2 runs every day** in GitHub Actions: each new adsb.lol day is processed about 06:00 UTC and published to the [map](https://noisefloor.theintelligence.company/map) and [charts](https://noisefloor.theintelligence.company/charts), with the day's anomalies, bursts, SBAS flags and announced GPS tests. History goes back to 1 Oct 2025. Every day's outputs are downloadable from the [data releases](https://github.com/metacog-osint/noise-floor/releases) (ODbL).
- **The year of history** (validation notes, verdicts 28–37) shows that the worst southern-Baltic days are days when aircraft *lose* their ADS-B positions rather than report degraded ones. On 9 May 2026, three in four aircraft crossing that area went dark, so the map also has a "Fewer aircraft than usual" view. It also shows that the Baltic is much worse at night, mostly from local interference.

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
| Stanford RFI, OpenSky | — | Visual comparison only. Never ingested. |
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
