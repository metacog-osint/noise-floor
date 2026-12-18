# Radiosonde history from IGRA2: where and when GNSS wind loss began

Run 18 Dec 2026 with `tools/igra.py` (version `igra-1`) over NOAA NCEI's Integrated Global Radiosonde Archive v2
(IGRA2), soundings from 1 Jan 2018 to the files of 12-13 Dec 2026. Source credit: **NOAA NCEI, Integrated Global
Radiosonde Archive (IGRA) v2** (registry row `igra2`). Daily SondeHub check: `docs/validation/radiosonde.md`.

**Limits, on every output.**
- IGRA2 does not say how winds were measured. Each station's `wind_finding` comes from `registry/igra_windfinding.json`
  (see "How each station measures wind" below). Stations that track winds by radar or radio theodolite show no GNSS
  effect, so a clean record there says nothing about GNSS interference. Radar also loses balloons at long range, which
  looks like wind loss.
- Winds stopping while temperature continues is what a lost GNSS fix looks like on a GNSS-wind sonde (the RS41), but
  other faults and processing choices look the same, so each station is read against its own earlier years.
- IGRA2 has no position per level, only the station's position in each header, so it cannot show spoofing.
- IGRA2 runs about 5-6 days behind. It is history and baseline, never the daily.

## Bottom line

- **A clear signal, at the right places, and none at the controls.** At five control stations (Camborne, Herstmonceux,
  Watnall, Payerne, Stuttgart) winds never stopped early in 2018-2026 (0% in every year). Near the Baltic and in
  central Europe the share of soundings whose winds stop while temperature continues went from 0% in 2018-2021 to
  48-88% in 2026: Jokioinen 88%, Legionowo 78%, Kaunas 48% (to 30 Nov), Leba 48%, Poprad 43%, Szeged 16%,
  Greifswald 15%.
- **When it began, by the onset rule** (first month 20 points over the station's 2018-2021 share, held in 2 of the
  next 3): Leba Nov 2024, Legionowo Dec 2024, Kaunas and Jokioinen Oct 2025, Greifswald Dec 2025, Poprad Jan 2026,
  Szeged Sep 2026. Outside Europe: Shiraz Feb 2024 and Kermanshah Nov 2024 (Iran), Kursk Oct 2025 (Russia).
- **The archive shows the ground system's verdict, not the satellites.** On 8-12 Dec 2026, Jokioinen's IGRA2 winds
  stopped at 7-18 km on every sounding while SondeHub heard the same sondes hold 7-10 satellites (medians by height
  band) to 21-34 km. On the 5 flights SondeHub found jammed at Legionowo and Poprad, IGRA2 winds stopped 0.3-10.6 km
  (median 4.2 km) below where SondeHub saw the fix fail. So the sounding software
  seems to drop GNSS winds when it judges them degraded, before the satellite count falls (unverified: Vaisala does
  not publish this logic).
- **Spoofing shows differently: the report is cut.** Abu Dhabi's spoofed and jammed flights (8-10 Dec) reached IGRA2 as
  soundings ending at 11.6-14.9 km, with winds and temperature stopping together; its clean flights in the same week
  ended at 16.6 km. Bucuresti's spoofed flight (12 Dec 00Z) ended at 11.9 km, where SondeHub saw spoofing begin.
- **Russia shows almost nothing, and most of it is tracked by radar**: 103 of 107 Russian stations had under 10% lost
  winds in every year 2018-2026, Kaliningrad 0% throughout. Of the 97 Russian stations whose soundings gave a tracking
  technique in DWD's feed on 17-18 Dec 2026, 93 reported radar, Kaliningrad among them. Brest (Belarus) is also 0%,
  but how it measures wind is not established. Pechora and Aleksandrovskoe reached 11-34% only in 2018-2020. The
  exceptions now are Kursk (10% in 2025, 59% in 2026; its soundings now end at 6-7 km, winds at about 4 km) and Sutur
  (2 soundings in 2026, not counted).
- **Kursk's lost winds don't look like a GNSS effect.** Its soundings of 17-18 Dec 2026 report radar tracking, and one
  of them lost its winds; GNSS jamming does not stop radar winds. The cause is not known. Shiraz and Kermanshah remain
  open: OSCAR/Surface gives no tracking method for either, and DWD's feed carried no Iranian soundings.
- **Leba also shows inside gaps:** winds lost and regained within the sounding in 20-86% of soundings in 24 months
  from Mar 2024 (Leba flies M20 sondes). Elsewhere inside gaps cluster in early 2023 at most Iranian stations at once
  (a reporting pattern) and at Athalassa before its 2025 change.
- **Short soundings are not a GNSS measure.** Many stations send only part of each sounding: Tallinn's IGRA2 reports
  end near 6 km on days SondeHub heard the sonde to 15-23 km, and Sofia's temperatures stop at 100 hPa (about 16 km).
  The tool lists short soundings, but only for reading against each station's own record.

## What it reads

- **Stations (165).** The 35 radiosonde watch sites in `registry/sonde_sites.json`, mapped to IGRA2 by WMO number
  (the WMO-based id whose last five digits match; table below), plus every station still reporting in 2025-2026 in
  Russia including Kaliningrad (107), Belarus (1), Iran (12), the Gulf states and Iraq (12), Israel (1), Cyprus (3) and
  Turkey (8). Four watch sites stopped reporting to IGRA2 in 2008-2010 (Bet Dagan, Riyadh, Nizhny Novgorod,
  Baengnyeongdo) and Al Ain was never in it; they are listed in the mapping only. Paphos and Larnaca hold no sounding
  with a temperature above 5 km since 2018.
- **Files.** For each station the period-of-record zip and this year's zip from
  `https://www.ncei.noaa.gov/data/integrated-global-radiosonde-archive/access/`, one at a time with a 2 s pause and a
  User-Agent naming the project, cached outside git: about 3.7 GB in all, files of 12-13 Dec 2026. 888,447
  soundings from 2018 at 163 stations.
- **Per sounding** (`<out>/stations/<ID>.json`): wind top (highest level with a wind direction and speed), temperature
  top, the pressure and elapsed minutes at the wind top, the standard levels with a temperature and no wind, and two
  flags. Height is the reported geopotential height, else log-pressure interpolation, else ISA.
  - **lost:** winds stop 2 km or more below the temperature top, with 2 or more levels above the wind top carrying a
    temperature and no wind.
  - **gap:** winds missing over 3 km or more inside the sounding, with a standard level in the gap carrying a
    temperature and no wind (a fix lost and regained). Common only at Leba (see above).
  - **short:** the temperature top under 0.7 of the station's 2018-2021 median for that calendar month.
- **Summary** (`<out>/summary.json`): per station and month, soundings, the lost, gap and short counts and shares, and
  the median wind top and temperature top; each station's 2018-2021 baseline share and its onset month.
- **Comparison** (`<out>/compare-2026-12-08_2026-12-14.json`): IGRA2 soundings paired with Noisefloor's SondeHub day
  files (release `sonde-data`) by site and synoptic hour.
- **Public file** (`<out>/igra-summary.json`, release
  [`igra-data`](https://github.com/metacog-osint/noise-floor/releases/tag/igra-data)): the summary with lost winds and
  inside gaps only. Per station: position, group, record, baseline share and lost-wind onset; per month: soundings,
  lost and gap counts and shares, median wind top and temperature top (km). Short soundings are left out (a reporting
  matter, see below), and so is the SondeHub comparison, which derives from CC BY-SA data while this file derives from
  public-domain data only. Its header carries the credit, the method, the thresholds and the limits. Made from a run by
  `tools/igra.py`; `--upload` puts it in the release.
- **Weekly refresh** (`.github/workflows/igra.yml`, Mondays about 03:20 UTC; Actions → igra → Run workflow for a manual
  run): a full run that reads every record again, about half an hour, so late soundings and corrections are picked up.
  One day adds about 245 soundings over the 165 stations, already 5-6 days old, to monthly shares, so a daily run would
  change little. Lost winds by the next day are in the release `wmo-sonde-data` (`docs/validation/radiosonde-wmo.md`).
- **On the site:** /balloons, "Winds lost since 2018" (`tools/igra_site.py` at deploy, `site/data/igra/history.json`):
  the launch sites and the stations whose share rose, year by year, and any station month by month.

## SondeHub comparison, 8-14 Dec 2026

194 pairs at 24 sites. IGRA2 had soundings to 12 Dec only, and to 30 Nov at Kaunas, Skriveri and Ashdod North
(28 Nov at Visby), so Kaunas, the site SondeHub flags every day, has no pair.

| IGRA2 \ SondeHub | clean | jammed | spoofed | unusable |
|---|---|---|---|---|
| winds to the temperature top | 146 | 1 | 4 | 0 |
| winds lost below the temperature top | 36 | 5 | 0 | 1 |
| inside gap | 0 | 0 | 0 | 1 |

- 5 of 6 SondeHub-jammed flights were lost in IGRA2 (Legionowo 3, Poprad 2); the sixth (Abu Dhabi, 9 Dec 00Z) was cut
  at 11.6 km.
- The 36 lost-but-clean pairs are Jokioinen 13, Poprad 7, Szeged 8, Legionowo 5 and Leba 3. SondeHub's clean means no
  satellite drop or position fault on the flight's summary or track; it does not see the wind quality the ground
  system judges. Leba flies M20 sondes, heard by SondeHub only to 4-5 km on some days.
- The 4 spoofed flights (Abu Dhabi 3, Bucuresti 1) were all cut short in IGRA2, with winds to the cut.

## Station mapping and wind loss by year (watch sites)

Lost = share of soundings whose winds stop at least 2 km below the temperature top, %; 2026 to the last date shown.

| Site (WMO) | IGRA2 id | Soundings 2018- | Last in IGRA2 | Lost 2018-21 % | 2023 | 2024 | 2025 | 2026 | Lost onset |
|---|---|---|---|---|---|---|---|---|---|
| Kaunas (26629) | LHM00026629 | 1872 | 2026-11-30 | 0 | 0 | 0 | 29 | 48 | 2025-10 |
| Tallinn (26038) | ENM00026038 | 3041 | 2026-12-12 | 0 | 0 | 0 | 6 | 0 | - |
| Skriveri (26435) | LGM00026435 | 1552 | 2026-11-30 | 0 | 0 | 0 | 1 | 1 | - |
| Visby (02591) | SWM00002591 | 3461 | 2026-11-28 | 0 | 0 | 0 | 0 | 0 | - |
| Jokioinen (02963) | FIM00002963 | 11681 | 2026-12-12 | 0 | 0 | 0 | 20 | 88 | 2025-10 |
| Legionowo (12374) | PLM00012374 | 6313 | 2026-12-12 | 0 | 0 | 3 | 34 | 78 | 2024-12 |
| Leba (12120) | PLM00012120 | 6065 | 2026-12-12 | 0 | 0 | 8 | 62 | 48 | 2024-11 |
| Greifswald (10184) | GMM00010184 | 6535 | 2026-12-12 | 0 | 0 | 2 | 15 | 15 | 2025-12 |
| Bucuresti (15420) | ROM00015420 | 6491 | 2026-12-12 | 0 | 0 | 0 | 0 | 0 | - |
| Sofia (15614) | BUM00015614 | 5721 | 2026-12-12 | 0 | 0 | 0 | 0 | 0 | - |
| Istanbul (17064) | TUM00017064 | 6497 | 2026-12-12 | 0 | 0 | 0 | 0 | 0 | - |
| Poprad (11952) | LOM00011952 | 6620 | 2026-12-12 | 0 | 0 | 3 | 3 | 43 | 2026-01 |
| Szeged (12982) | HUM00012982 | 6524 | 2026-12-12 | 0 | 0 | 0 | 0 | 16 | 2026-09 |
| Athalassa (17607) | CYM00017607 | 5863 | 2026-12-12 | 59 | 62 | 62 | 15 | 0 | - |
| Bet Dagan (40179) | ISM00040179, last 2010 | - | - | - | - | - | - | - | - |
| Ashdod North (40186) | ISM00040186 | 1589 | 2026-11-30 | 0 | - | 0 | 0 | 0 | - |
| Heraklion (16754) | GRM00016754 | 3147 | 2026-12-12 | 0 | 0 | 0 | 0 | 0 | - |
| Tabuk (40375) | SAM00040375 | 5944 | 2026-12-12 | 0 | 0 | 0 | 0 | 0 | - |
| Hail (40394) | SAM00040394 | 6215 | 2026-12-12 | 0 | 0 | 0 | 0 | 0 | - |
| Al Qaysumah (40373) | SAM00040373 | 5790 | 2026-12-12 | 0 | 0 | 0 | 0 | 0 | - |
| Riyadh (King Khalid) (40437) | SAM00040437, last 2010 | - | - | - | - | - | - | - | - |
| Abu Dhabi (41217) | AEM00041217 | 5915 | 2026-12-12 | 0 | 0 | 0 | 0 | 0 | - |
| Al Ain (41218) | not in IGRA2 | - | - | - | - | - | - | - | - |
| Muscat (41256) | MUM00041256 | 2596 | 2026-12-12 | 0 | 0 | 0 | 0 | 0 | - |
| Jeddah (41024) | SAM00041024 | 6317 | 2026-12-12 | 0 | 0 | 0 | 0 | 0 | - |
| Nizhny Novgorod (27459) | RSM00027459, last 2009 | - | - | - | - | - | - | - | - |
| Baengnyeongdo (47102) | KSM00047102, last 2008 | - | - | - | - | - | - | - | - |
| Deokjeokbukri (47230) | KSM00047230 | 4037 | 2026-12-12 | - | 0 | 0 | 0 | 0 | - |
| Heuksando (47169) | KSM00047169 | 8150 | 2026-12-12 | 0 | 0 | 0 | 0 | 0 | - |
| Kota Bharu (48615) | MYM00048615 | 5198 | 2026-12-12 | 0 | 0 | 0 | 0 | 0 | - |
| Camborne (03808) | UKM00003808 | 6394 | 2026-12-12 | 0 | 0 | 0 | 0 | 0 | - |
| Herstmonceux (03882) | UKM00003882 | 3433 | 2026-12-12 | 0 | 0 | 0 | 0 | 0 | - |
| Watnall (03354) | UKM00003354 | 4128 | 2026-12-12 | 0 | 0 | 0 | 0 | 0 | - |
| Payerne (06610) | SZM00006610 | 6886 | 2026-12-12 | 0 | 0 | 0 | 0 | 0 | - |
| Stuttgart (10739) | GMM00010739 | 7623 | 2026-12-12 | 0 | 0 | 0 | 0 | 0 | - |

Region stations with an onset, or 10% or more lost in a year since 2023 (Sutur left out: 2 soundings in 2026):

| Station | IGRA2 id | Group | Soundings 2018- | Last | Lost 2018-21 % | 2023 | 2024 | 2025 | 2026 | Lost onset |
|---|---|---|---|---|---|---|---|---|---|---|
| Kermanshah | IRM00040766 | Iran | 2473 | 2026-02-20 | 0 | 1 | 11 | 45 | 0 | 2024-11 |
| Shiraz | IRM00040848 | Iran | 2401 | 2026-12-12 | 0 | 1 | 34 | 23 | 0 | 2024-02 |
| Kursk | RSM00034009 | Russia | 5558 | 2026-12-12 | 2 | 2 | 3 | 10 | 59 | 2025-10 |

Athalassa (Cyprus) lost its winds early in 59% of soundings in 2018-2021 and 62% in 2023-2024, then 0% from Aug 2025:
a change in how the station measures or reports winds, not interference. It shows why each station is read against
its own record.

## How to read it

- **Lost winds is the measure.** Where the sonde takes its winds from GNSS (the Vaisala RS41 does, from the carrier
  frequency shift: Vaisala RS41-SGM user guide), lost winds with temperature continuing is the footprint of a GNSS
  fix the ground system no longer trusts. It is zero at the controls and rises in step with the places SondeHub flags.
- **The form changed over time.** Kaunas sent short soundings first (73% in Oct 2023, then 61-100% in most months from
  Apr 2024 to Sep 2025), then lost winds from Oct 2025; Leba and Legionowo did the same a year earlier. An older US
  DOE ARM handbook for Vaisala MW41 systems says interference usually shows as early termination before burst; Vaisala
  now advertises multi-GNSS RS41 soundings that reach burst height under interference (its RS41 product page and
  GNSS-height paper, from Finnish test soundings in 2024). A station's switch from short soundings to lost winds may
  be a ground-system change rather than a change in interference. Not verified station by station.
- **Onset months are when the archive changed**, not proof of when jamming began. Two Polish stations starting a
  month apart (Nov and Dec 2024) could be one network's software change meeting interference already there.
- **Radar stations are blind here.** No GNSS effect is expected at a station that tracks the balloon by radar, so a
  clean record there says nothing about interference near it. That covers most Russian stations, Kaliningrad and Kursk
  included, but not all: Fedorov Observatory (Cape Chelyuskin), Vanavara, Perm and Barabinsk reported GNSS winds in
  December 2026, so their 0-1% is a real reading for as long as they have flown those sondes. The history panel on
  /balloons labels the radar stations.

## How each station measures wind

Read 18 Dec 2026 with `tools/oscar_windfinding.py`, from two records. `registry/igra_windfinding.json` carries the
second one, station by station. OSCAR/Surface states no licence, so its fields are cited here and not republished:
- **OSCAR/Surface** (WMO's station metadata register): the observing method registered for each station's radiosonde
  observations. It rarely helps here. 139 of the 165 stations carry "tracking unspecified" and 10 no radiosonde method
  (94 of the 170 records read were last changed in 2016, when OSCAR was filled from WMO Publication No. 9); 12 give
  NAVAID (GNSS), 2 radio theodolite, and 2 (Abha, Kayseri) have no record under their WMO number. A sonde model is
  listed for 5 stations.
- **The soundings themselves**: the tracking technique (WMO Common Code Table C-7) and sonde type (C-2) that each
  sounding reports in its BUFR message, from Noisefloor's DWD day files for 17 Dec and 18 Dec 2026 (the second made at
  19:31 UTC, before the day ended; 491 soundings at 137 of the 165 stations, 2 of which gave no technique). Where a
  station has soundings here, this record is used; OSCAR fills the rest.

The two disagree twice, and OSCAR looks out of date both times: it lists Szeged and Heraklion as
radio theodolite stations, while their soundings report satellite tracking with Vaisala RS41 and Modem M20 sondes.

| Group | Stations | GNSS | Radar | Unknown |
|---|---|---|---|---|
| Watch sites | 30 | 29 | 0 | 1 (Muscat) |
| Russia | 107 | 4 | 93 | 10 |
| Belarus (Brest) | 1 | 0 | 0 | 1 |
| Iran | 12 | 2 (Gorgan, Zahedan; OSCAR) | 0 | 10 |
| Gulf, Cyprus and Turkey, outside the watch sites | 15 | 9 | 0 | 6 |

What it changes:
- **The onsets in Europe are all at GNSS-wind stations**: Jokioinen, Legionowo, Kaunas, Poprad, Szeged and Greifswald
  fly Vaisala RS41 sondes and Leba Modem M20 sondes, all reporting satellite tracking. Their lost winds are what a lost
  or distrusted GNSS fix looks like. The five controls (Camborne, Herstmonceux, Watnall, Payerne, Stuttgart) are GNSS
  stations too, so their 0% is a real control, not a blind station. The tracking technique is known for December 2026
  only; whether each station flew the same sondes through its onset month is not checked.
- **Kursk is a radar station.** All four of its soundings on 17-18 Dec report "automatic with auxiliary ranging", two
  with the MARL-A or Vektor-M radar and MRZ-3MK sondes and two with the type not specified. The loss shows in those
  radar soundings too: on 18 Dec 12Z the winds stop at 1.3 km and the temperature at 5.1 km. So its rise from 10% in
  2025 to 59% in 2026 is unlikely to be GNSS wind loss. The radar, the sounding practice or the reporting may have
  changed; the data here don't say which. OSCAR's Kursk record says "tracking unspecified", last changed 28 Apr 2016.
- **The radar assumption holds for most of Russia and is unconfirmed for Belarus.** Of the 97 Russian stations that
  gave a tracking technique, 93 use radar, Kaliningrad included. The other four (Fedorov Observatory, Vanavara, Perm,
  Barabinsk) fly the Polus-MRZ-N1 with satellite tracking and show 0-1% lost winds in every year since 2022. Ten more are
  unknown: eight had no sounding in the files and two gave no technique, and OSCAR names no tracking method for any of
  them. Brest (Belarus) is unknown too: "tracking unspecified" in OSCAR and no sounding in the files.
- **Iran is mostly unknown.** Only Gorgan and Zahedan are registered as NAVAID. Shiraz (34% in 2024, 23% in 2025) and
  Kermanshah (45% in 2025) are registered as "tracking unspecified" (both last changed 13 May 2023), and the files
  hold no Iranian soundings, so whether those onsets are GNSS wind loss is not settled. Shiraz has shown 0% since May
  2026; Kermanshah's 2026 record is 22 soundings to 20 Feb, all with winds.

## Limits

- IGRA2's soundings do not say how winds were measured (its station-history files list sonde types by date, not used
  here yet). The section above settles it for 137 of 165 stations
  (135 in `registry/igra_windfinding.json`, and Gorgan and Zahedan from OSCAR/Surface); 28 stay unknown, including
  Shiraz, Kermanshah, 8 other Iranian stations and Brest. It describes December 2026, not every
  year since 2018: a station that changed its sonde or tracking system in between can show a step that is not
  interference.
- No position per level, so no spoofing location; spoofing shows only as a cut report.
- 5-6 days behind; some stations' December soundings were not yet in (Kaunas, Skriveri, Ashdod North, Visby).
- The thresholds (2 km, 2 levels, 3 km, 0.7, 20 points) were set before the full run and checked on the three pilot
  stations (Kaunas, Jokioinen, Kaliningrad), so the onset months depend on them; the monthly shares are in the
  summary for anyone who wants another rule.
- One week of SondeHub overlap: a cross-check, not a validation.

## Sources

- NOAA NCEI, Integrated Global Radiosonde Archive (IGRA) v2: data `access/data-por/` and `access/data-y2d/`, format
  `doc/igra2-data-format.txt` (v2.2, 19 Jan 2023), station list `doc/igra2-station-list.txt`; read 18 Dec 2026.
- Vaisala, RS41-SGM user guide (wind from GNSS carrier frequency changes):
  https://docs.vaisala.com/r/M211752EN-G/en-US/GUID-485645FB-A129-4F5E-81A9-330733E327ED
- Vaisala, RS41 product page (multi-GNSS and interference; Finnish test soundings 2024):
  https://www.vaisala.com/en/products/weather-environmental-sensors/upper-air-radiosondes-rs41-rs41-e-models
- Vaisala, RS41 GNSS-based height and pressure technical paper (MW41 DGPS, MW51 multi-GNSS):
  https://www.vaisala.com/sites/default/files/documents/Radiosonde-RS41-GNSS-based-height-and-pressure-TechnicalPaper-B212981EN.pdf
- US DOE ARM, Balloon-Borne Sounding System (SONDE) Instrument Handbook (interference ends soundings early):
  https://www.arm.gov/publications/tech_reports/handbooks/sonde_handbook.pdf
- WMO OSCAR/Surface, station metadata supplied by WMO Members: https://oscar.wmo.int/surface (OAI-PMH
  `https://oscar.wmo.int/oai/provider`, WMDR records; station list and last-modified dates from its REST API), read
  18 Dec 2026. Method codes: WMDR ObservingMethodAtmosphere, https://codes.wmo.int/wmdr/ObservingMethodAtmosphere.
- Tracking technique and sonde type per sounding: Deutscher Wetterdienst (DWD) open data, CC BY 4.0, through
  Noisefloor's release `wmo-sonde-data` (`docs/validation/radiosonde-wmo.md`). Code tables C-2 and C-7:
  https://github.com/wmo-im/CCT.
- Noisefloor's SondeHub day files, release `sonde-data` (radiosonde data: SondeHub and its receiver operators,
  CC BY-SA 2.0); `docs/validation/radiosonde.md`.

## Rerun

```
python tools/oscar_windfinding.py --wmo-sonde DIR              # how each station measures wind (DIR: DWD day files)
python tools/igra.py --compare 2026-12-08:2026-12-14          # fetch, parse, summarise (about 1 hour, 3.7 GB)
python tools/igra.py --rebuild --offline --compare START:END   # from the station files, in under a minute
python tools/igra.py --rebuild --offline --upload              # and put igra-summary.json in the release igra-data
python tools/igra.py --update --upload                         # this year's files only, beside an earlier run's stations/
```
