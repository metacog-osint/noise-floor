# Radiosonde history from IGRA2: where and when GNSS wind loss began

Run 18 Dec 2026 with `tools/igra.py` (version `igra-2`) over NOAA NCEI's Integrated Global Radiosonde Archive v2
(IGRA2), soundings from 1 Jan 2018 to the files of 12-13 Dec 2026. Source credit: **NOAA NCEI, Integrated Global
Radiosonde Archive (IGRA) v2** (registry row `igra2`). Daily SondeHub check: `docs/validation/radiosonde.md`.

**Limits, on every output.**
- IGRA2's soundings do not say how winds were measured. Each station's `wind_finding` comes from its soundings' BUFR
  messages (`registry/igra_windfinding.json`) or from the sonde model it flew (`registry/igra_sonde_history.json`; see
  "How each station measures wind" below). Stations that track winds by radar or radio theodolite show no GNSS
  effect, so a clean record there says nothing about GNSS interference. Radar also loses balloons at long range, which
  looks like wind loss.
- Winds stopping while temperature continues is what a lost GNSS fix looks like on a GNSS-wind sonde (the RS41), but
  other faults and processing choices look the same, so each station is read against its own earlier years.
- Lost winds depend on the sonde, not only on GNSS. RS41 variants that take pressure from GPS height stop reporting when
  GNSS fails, so a low share at a station flying them says little (see "The sonde decides what loss looks like").
- IGRA2 has no position per level, only the station's position in each header, so it cannot show spoofing.
- IGRA2 runs about 5-6 days behind. It is history and baseline, never the daily.

## Bottom line

- **Lost winds and reports cut short belong together.** Counted as one share, they read the same whichever sonde a
  station flies: Kaunas 99% from January to September 2025, all cut short, and 92% since it changed sonde in October,
  mostly lost winds. The combined share also rises at stations where lost winds show nothing: Tallinn, Skriveri,
  Bucuresti, Visby, Dammam, Samsun and Perm. The five controls stay at 1-7% from 2020 on. See "Lost or cut short" below.
- **A clear signal, at the right places, and none at the controls.** At five control stations (Camborne, Herstmonceux,
  Watnall, Payerne, Stuttgart) winds never stopped early in 2018-2026 (0% in every year). Near the Baltic and in
  central Europe the share of soundings whose winds stop while temperature continues went from 0% in 2018-2021 to
  48-88% in 2026: Jokioinen 88%, Legionowo 78%, Kaunas 48% (to 30 Nov), Leba 48%, Poprad 43%, Szeged 16%,
  Greifswald 15%. Of the controls only Stuttgart flew a sonde that can show lost winds; Camborne, Herstmonceux, Watnall
  and Payerne fly the GPS-pressure RS41, and what clears them is that their soundings aren't cut short either (1-7% a
  year since 2021).
- **When it began, by the onset rule** (first month 20 points over the station's 2018-2021 share, held in 2 of the
  next 3): Leba Nov 2024, Legionowo Dec 2024, Kaunas and Jokioinen Oct 2025, Greifswald Dec 2025, Poprad Jan 2026,
  Szeged Sep 2026. Outside Europe: Shiraz Feb 2024 and Kermanshah Nov 2024 (Iran), Kursk Oct 2025 (Russia).
- **Three of those months mark a change of sonde, not the start of the trouble:** Kaunas, Jokioinen and Legionowo. Their
  soundings were being cut short before: from Oct 2023, Jun 2025 and Jan 2024 by the same rule. Six stand apart from
  any change of sonde on file: Leba, Greifswald, Poprad, Szeged, Shiraz and Kermanshah.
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
  technique in DWD's feed on 17-18 Dec 2026, 93 reported radar, Kaliningrad among them; nine more flew radar sondes in
  2025. Brest (Belarus) is also 0%,
  but how it measures wind is not established. Pechora and Aleksandrovskoe reached 11-34% only in 2018-2020. The
  exceptions now are Kursk (10% in 2025, 59% in 2026; its soundings now end at 6-7 km, winds at about 4 km) and Sutur
  (2 soundings in 2026, not counted).
- **Kursk's lost winds don't look like a GNSS effect.** Its soundings of 17-18 Dec 2026 report radar tracking, and one
  of them lost its winds; GNSS jamming does not stop radar winds. The cause is not known.
- **Shiraz and Kermanshah do fit lost GNSS.** Both flew the Graw DFM-17, a GNSS-wind sonde, from 2023 to the end of
  2025, through their onsets. That is inferred from the sonde model; no source read here reports Iran's tracking method.
- **Leba also shows inside gaps:** winds lost and regained within the sounding in 20-86% of soundings in 24 months
  from Mar 2024 (Leba flies M20 sondes). Elsewhere inside gaps cluster in early 2023 at most Iranian stations at once
  (a reporting pattern) and at Athalassa before its 2025 change.
- **Short soundings are not a GNSS measure on their own.** On a GPS-pressure RS41 they are the form lost GNSS takes, but
  many stations send only part of each sounding: Tallinn's IGRA2 reports
  end near 6 km on days SondeHub heard the sonde to 15-23 km, and Sofia's temperatures stop at 100 hPa (about 16 km).
  The tool lists short soundings, but only for reading against each station's own record and sonde.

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
  [`igra-data`](https://github.com/metacog-osint/noise-floor/releases/tag/igra-data)): the summary with lost winds,
  inside gaps and the lost or cut short share. Per station: position, group, record, baseline shares and onsets; per
  month: soundings, lost, gap and cut counts and shares, median wind top and temperature top (km). The plain short count
  is left out (it mixes in reporting stops), and so is the SondeHub comparison, which derives from CC BY-SA data while this file derives from
  public-domain data only. Its header carries the credit, the method, the thresholds and the limits. Made from a run by
  `tools/igra.py`; `--upload` puts it in the release.
- **Weekly refresh** (`.github/workflows/igra.yml`, Mondays about 03:20 UTC; Actions → igra → Run workflow for a manual
  run): a full run that reads every record again, about half an hour, so late soundings and corrections are picked up.
  One day adds about 245 soundings over the 165 stations, already 5-6 days old, to monthly shares, so a daily run would
  change little. Lost winds by the next day are in the release `wmo-sonde-data` (`docs/validation/radiosonde-wmo.md`).
- **On the site:** /balloons, "Winds lost and reports cut short since 2018" (`tools/igra_site.py` at deploy, `site/data/igra/history.json`):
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
  GNSS-height paper, from Finnish test soundings in 2024). At Kaunas and Legionowo the switch from short soundings to
  lost winds came with a change of RS41 variant (next section). Leba was on the M20 before and after, so its switch has another
  cause, not known here.
- **Onset months are when the archive changed**, not proof of when jamming began. Two Polish stations starting a
  month apart (Nov and Dec 2024) share no cause on file: Legionowo changed sonde at its onset and Leba did not.
- **Radar stations are blind here.** No GNSS effect is expected at a station that tracks the balloon by radar, so a
  clean record there says nothing about interference near it. That covers most Russian stations, Kaliningrad and Kursk
  included, but not all: Fedorov Observatory (Cape Chelyuskin), Vanavara, Perm and Barabinsk reported GNSS winds in
  December 2026, so their 0-1% is a real reading for as long as they have flown those sondes. The history panel on
  /balloons labels the radar stations.

## The sonde decides what loss looks like

NCEI's station history gives the sonde type each station reported, by date, to 31 Dec 2025
(`tools/igra_sonde_history.py`; 00 and 12 UTC launches read apart, runs under 90 days left out).

**Two kinds of RS41.** One takes its pressure from GPS height (types 41 and 42, BUFR 141 and 142). The other is listed
without that and is read here as carrying its own pressure sensor (23, 24 and 25; BUFR 123-125). Over the 165 stations,
2018-2025:

| Sonde | Soundings | Lost winds |
|---|---|---|
| RS41, pressure from GPS | 101,274 | 60 (0.06%), 42 of them at Baghdad |
| RS41, own pressure sensor | 25,191 | 703 (2.8%), nearly all near the Baltic and in central Europe |

Where they fly matters, so the test is one station flying both. **Legionowo did, through 2025:** the GPS-pressure kind
at 00 UTC (to 18 Dec) and the pressure-sensor kind at 12 UTC.

| Legionowo 2025 | Soundings | Lost winds | Ended under 22 km without losing winds |
|---|---|---|---|
| 00 UTC, pressure from GPS | 311 | 0 | 221 (71%) |
| 12 UTC, own pressure sensor | 327 | 210 (64%) | 7 (2%) |

The hour differs as well as the sonde, but the 00 UTC launches changed too, on 19 Dec 2025, and every 00 UTC sounding in
2026 to 12 Dec lost its winds (307 of 307). DWD's files for 17-18 Dec 2026 show the same split: `wind_lost` on 0 of 545
eligible soundings with the GPS-pressure kind, anywhere. The likely reason, not stated by Vaisala in anything read here:
without GPS that sonde has no pressure or height to report a level at, so the report ends.

**The onsets against changes of sonde:**

| Station | Lost winds from | Short soundings from | Change of sonde on file | Onset apart from a change? |
|---|---|---|---|---|
| Kaunas | Oct 2025 | Oct 2023 | 17 Oct 2025, GPS-pressure RS41 to pressure-sensor RS41 | No |
| Jokioinen | Oct 2025 | Jun 2025 | 23 Sep 2025, the same | No |
| Legionowo | Dec 2024 | Jan 2024 | 10 Dec 2024 at 12 UTC (single flights since Jun 2024), 19 Dec 2025 at 00 UTC, the same | No |
| Leba | Nov 2024 | Oct 2024 | none since 1 Jan 2022 (M20) | Yes |
| Poprad | Jan 2026 | - | none since May 2018 (pressure-sensor RS41) | Yes |
| Greifswald | Dec 2025 | - | none since 27 Oct 2020 (pressure-sensor RS41) | Yes |
| Szeged | Sep 2026 | - | none since 1 Oct 2020 (pressure-sensor RS41) | Yes |
| Shiraz | Feb 2024 | Jun 2023 | 19 Mar 2023, M20 to DFM-17: 11 months before | Yes |
| Kermanshah | Nov 2024 | Mar 2025 | 19 Jul 2023, M10 to DFM-17: 16 months before | Yes |
| Kursk (radar) | Oct 2025 | Nov 2024 | none since Oct 2022 | Yes; radar, so not read as GNSS |

- **At the change itself.** Kaunas: 0 of 18 soundings lost winds from 1 Jun to 16 Oct 2025 (median top 10.9 km), and 65
  of 71 from 17 Oct to the year's end (median top 29.9 km). Jokioinen: 2 of 65 from 1 to 22 Sep 2025 (10.9 km), 209 of
  295 from 24 Sep (26.8 km). GNSS trouble was there before the change; the new sonde changed how it shows.
- **Leba** also flew 32 Modem M10s between January and July 2025, scattered among its M20s. None of the 32 lost winds;
  179 of the 263 M20 soundings in the same months did. The onset, in Nov 2024, came before them.
- **Poprad, Szeged and Greifswald after 2025:** the history ends before the onsets at Poprad and Szeged. Both
  reported the same sonde type in DWD's files of 17-18 Dec 2026 as at the end of 2025,
  so no change shows, though one and back again would not.
- **What a low share means.** 23 stations now fly a GPS-pressure RS41, among them Bucuresti, Tallinn, Skriveri, Visby,
  Abu Dhabi, Muscat and the Saudi stations: their 0% lost winds is not evidence of clean skies. Short soundings rose at
  Bucuresti (2-4% to 2022, 58% in 2026), Skriveri (3% in 2022, 58%) and Visby (5% in 2023, 33%). Those are leads to
  check, since a reporting change looks the same.

## Lost or cut short

**The measure** (`share_affected`, `affected_onset`). A sounding counts if its winds were lost, or if its whole report
was cut short: the temperature top is under 0.7 of the station's 2018-2021 median for the calendar month, or under 5 km
(but over 500 m). The denominator is every sounding with a temperature above 500 m. Three choices were made after
looking at the data, so this is a description, not a pre-set test:
- **A top at exactly 100 hPa is not a cut.** That is where the first part of a TEMP message ends. It accounts for the
  short soundings at Sofia in 2026 (73% of reports) and at Greifswald and Stuttgart in 2021 (about 40%).
- **Soundings that end at 0.5-5 km count.** The other measures here leave them out. They were 36% of Kaunas's reports in
  2025 and 32% of Tallinn's in 2026. Reports with no temperature (wind-only launches at Bucuresti, Heuksando and Kota
  Bharu) stay out.
- **A calendar month with no 2018-2021 soundings takes the median of the others**, if six or more have one. Only Kaunas,
  on file from Apr 2021, and Bandar Abbas need it.

The onset rule is the same, with at least one later month to confirm it and none at a station over 50% in 2018-2021
(Athalassa). Radar stations get no share. Baghdad, Gorgan and Deokjeokbukri have too few soundings in 2018-2021.

| Station | 2018-21 % | 2023 | 2024 | 2025 | 2026 | Onset | Lost winds alone |
|---|---|---|---|---|---|---|---|
| Adana | 29 | 68 | 60 | 9 | 6 | 2022-01 | - |
| Izmir | 8 | 17 | 19 | 12 | 9 | 2022-05 | - |
| Istanbul | 12 | 24 | 14 | 10 | 19 | 2022-08 | - |
| Samsun | 7 | 26 | 32 | 41 | 45 | 2023-01 | - |
| Bucuresti | 3 | 28 | 33 | 22 | 60 | 2023-02 | - |
| Kerman | 7 | 24 | 1 | 3 | 3 | 2023-02 | - |
| Mashhad | 16 | 39 | 6 | 3 | - | 2023-04 | - |
| Tabriz | 9 | 62 | 3 | 4 | 9 | 2023-04 | - |
| Shiraz | 5 | 37 | 90 | 85 | 16 | 2023-06 | 2024-02 |
| Tehran | 12 | 32 | 22 | 21 | - | 2023-08 | - |
| Kaunas | 1 | 19 | 79 | 98 | 92 | 2023-10 | 2025-10 |
| Skriveri | 2 | 7 | 44 | 52 | 59 | 2023-10 | - |
| Tallinn | 5 | 15 | 61 | 94 | 79 | 2023-11 | - |
| Legionowo | 1 | 5 | 22 | 70 | 78 | 2024-01 | 2024-12 |
| Tabuk | 7 | 9 | 28 | 9 | 4 | 2024-06 | - |
| Leba | 2 | 10 | 24 | 71 | 73 | 2024-10 | 2024-11 |
| Kermanshah | 12 | 16 | 18 | 71 | 0 | 2024-11 | 2024-11 |
| Perm | 4 | 4 | 11 | 38 | 49 | 2025-03 | - |
| Jokioinen | 2 | 2 | 5 | 43 | 88 | 2025-06 | 2025-10 |
| Barabinsk | 6 | 10 | 9 | 19 | 20 | 2025-11 | - |
| Poprad | 1 | 3 | 6 | 5 | 45 | 2026-01 | 2026-01 |
| Visby | 1 | 4 | 3 | 17 | 33 | 2026-01 | - |
| Dammam (King Fahd Airport) | 12 | 8 | 8 | 5 | 47 | 2026-03 | - |
| Szeged | 3 | 2 | 2 | 1 | 17 | 2026-09 | 2026-09 |
| Abu Dhabi | 2 | 2 | 3 | 5 | 13 | 2026-11 | - |

(The table lists stations with an onset.)

**Does cut short mean lost GNSS? At some stations, yes.** Of 21 cut soundings on 8-12 Dec 2026 that SondeHub also heard,
the balloon flew 2 km or more above the end of the report on 14: Tallinn 5 of 5, Abu Dhabi 4 of 4, Bucuresti 4 of 7,
Sofia 1 of 1. At Heuksando (2) and Camborne (1) it did not: those balloons burst early.

**Aircraft near the station agree, from a separate instrument** (`tools/igra_aircraft.py`; 4 days a month, January to
November 2026, aircraft with severe GPS error within 250 km; data derived from adsb.lol, ODbL 1.0):
- All 13 stations whose share rose 20 points or more over 2018-2021 had 1.1% or more of nearby aircraft with severe
  error. The 12 stations with less than that rose 13 points at most.
- The two stations with the most, Perm (34%, on only 600 aircraft) and Samsun (29%), have no lost winds at all: they
  show only in this measure, at 49% and 45%.
- It doesn't work the other way round. Erzurum has 20% and no rise. The rank correlation over 41 stations is 0.54.

**Where not to read a rise as interference:**
- **Iran, 2023.** Nine of the 12 stations, hundreds of kilometres apart, were cut short together between February and
  April 2023 (over 70% of the soundings in at least one of those months at each, on 2 to 38 soundings a month), and
  several again from June to August. That points to the sondes or balloons, so the onsets of 2023 at Iranian stations,
  Shiraz's of June included, don't date interference. At Shiraz the lost winds from February 2024 are the firmer date.
- **Turkey.** Istanbul, Izmir and Adana rose in 2022 and are back near their usual level, or under it, by 2026. Izmir's
  rise came as it changed sonde; all three moved to the Meteosis MTS-01 between April and June 2022, and so did Samsun,
  eight months before its rise. Adana was already at 29% in 2018-2021, and its rise came before the change.
- **Tabuk** rose in 2024 only.

## How each station measures wind

Read 18 Dec 2026 from three records. `registry/igra_windfinding.json` carries the second, station by station
(`tools/oscar_windfinding.py`), and `registry/igra_sonde_history.json` the third. OSCAR/Surface states no licence, so its
fields are cited here and not republished:
- **OSCAR/Surface** (WMO's station metadata register): the observing method registered for each station's radiosonde
  observations. It rarely helps here. 139 of the 165 stations carry "tracking unspecified" and 10 no radiosonde method
  (94 of the 170 records read were last changed in 2016, when OSCAR was filled from WMO Publication No. 9); 12 give
  NAVAID (GNSS), 2 radio theodolite, and 2 (Abha, Kayseri) have no record under their WMO number. A sonde model is
  listed for 5 stations.
- **The soundings themselves**: the tracking technique (WMO Common Code Table C-7) and sonde type (C-2) that each
  sounding reports in its BUFR message, from Noisefloor's DWD day files for 17 Dec and 18 Dec 2026 (the second made at
  19:31 UTC, before the day ended; 491 soundings at 137 of the 165 stations, 2 of which gave no technique). Where a
  station has soundings here, this record is used.
- **The sonde model** in NCEI's station history, for the 30 stations the soundings leave open: a model built for GNSS
  winds means GNSS, a ground radar named in the code means radar, if it holds for 80% of the station's last year on file
  and that runs into 2024 or later. This is inferred, not reported. It settles 26 of the 30, and at the 121 stations
  where both records give an answer they never disagree. The Polus-MRZ-N1 settles nothing: it flies with satellite
  tracking at four stations and beside radar sondes at others.

OSCAR and the soundings disagree twice, and OSCAR looks out of date both times: it lists Szeged and Heraklion as
radio theodolite stations, while their soundings report satellite tracking with Vaisala RS41 and Modem M20 sondes.

| Group | Stations | GNSS | Radar | Unknown |
|---|---|---|---|---|
| Watch sites | 30 | 30 (1 by sonde) | 0 | 0 |
| Russia | 107 | 4 | 102 (9 by sonde) | 1 (Krenkel) |
| Belarus (Brest) | 1 | 0 | 0 | 1 |
| Iran | 12 | 12 (all by sonde) | 0 | 0 |
| Gulf, Cyprus and Turkey, outside the watch sites | 15 | 13 (4 by sonde) | 0 | 2 (Paphos, Larnaca) |

What it changes:
- **The onsets in Europe are all at GNSS-wind stations**: Jokioinen, Legionowo, Kaunas, Poprad, Szeged and Greifswald
  fly Vaisala RS41 sondes and Leba Modem M20 sondes, all reporting satellite tracking. Their lost winds are what a lost
  or distrusted GNSS fix looks like. The five controls (Camborne, Herstmonceux, Watnall, Payerne, Stuttgart) are GNSS
  stations too, but only Stuttgart's 0% lost winds is a control for this measure; the other four fly the GPS-pressure
  RS41 and are read by their short soundings. The tracking technique is known for December 2026 only; the sondes flown
  through each onset month are in the section above.
- **Kursk is a radar station.** All four of its soundings on 17-18 Dec report "automatic with auxiliary ranging", two
  with the MARL-A or Vektor-M radar and MRZ-3MK sondes and two with the type not specified. The loss shows in those
  radar soundings too: on 18 Dec 12Z the winds stop at 1.3 km and the temperature at 5.1 km. So its rise from 10% in
  2025 to 59% in 2026 is unlikely to be GNSS wind loss. The radar, the sounding practice or the reporting may have
  changed; the data here don't say which. OSCAR's Kursk record says "tracking unspecified", last changed 28 Apr 2016.
- **The radar assumption holds for most of Russia and is unconfirmed for Belarus.** Of the 97 Russian stations that
  gave a tracking technique, 93 use radar, Kaliningrad included. The other four (Fedorov Observatory, Vanavara, Perm,
  Barabinsk) fly the Polus-MRZ-N1 with satellite tracking and show 0-1% lost winds in every year since 2022. Nine of the
  ten others flew radar sondes in their last year on file. The tenth, Krenkel (Franz Josef Land), alternates between a
  radar sonde and the Polus-MRZ-N1. Brest (Belarus) is unknown: "tracking unspecified" in OSCAR, no sounding in the
  files, and no sonde named since 2022, when it was the RS41.
- **Iran flew a GNSS sonde.** All 12 stations reported the Graw DFM-17 through their last year on file (to Jul-Dec
  2025). OSCAR registers only Gorgan and Zahedan as NAVAID, the rest as "tracking unspecified". So the losses at Shiraz
  (34% in 2024, 23% in 2025) and Kermanshah (45% in 2025) are what lost GNSS looks like. Shiraz has shown 0% since May
  2026, with what sonde is not known; Kermanshah's 2026 record is 22 soundings to 20 Feb, all with winds.

## Limits

- IGRA2's soundings do not say how winds were measured. The sections above settle it for 161 of 165 stations: 135 from
  their soundings' own BUFR in December 2026 and 26 inferred from the sonde model. Brest, Krenkel, Paphos and Larnaca
  stay unknown.
- The sonde history ends on 31 Dec 2025, NCEI has not checked its codes, and changes of under 90 days are left out. A
  change of sonde in 2026 is not marked.
- Lost or cut short also counts early bursts, poor batches and stations that send less, other than at 100 hPa. Without
  a second record (aircraft, SondeHub or the sonde history) a rise is a lead, not a finding.
- A sounding that loses GNSS above 0.7 of the usual height on a GPS-pressure sonde counts as whole.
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
- NOAA NCEI, IGRA v2 station history `wmo-sonde-history.txt` (sonde type by date, 2000 to 31 Dec 2025; public domain) and
  `wmo-history-format.txt`: https://www.ncei.noaa.gov/pub/data/igra/history/, read 18 Dec 2026.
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
python tools/igra_aircraft.py MAPS                             # the aircraft check (MAPS: <day>.map.json files)
python tools/igra_sonde_history.py                             # sonde types and changes, from NCEI's station history
python tools/igra_sonde_history.py --by-sonde data/igra/stations [--only PLM00012374]   # lost winds by sonde
python tools/igra.py --compare 2026-12-08:2026-12-14          # fetch, parse, summarise (about 1 hour, 3.7 GB)
python tools/igra.py --rebuild --offline --compare START:END   # from the station files, in under a minute
python tools/igra.py --rebuild --offline --upload              # and put igra-summary.json in the release igra-data
python tools/igra.py --update --upload                         # this year's files only, beside an earlier run's stations/
```
