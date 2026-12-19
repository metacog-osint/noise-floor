# Radiosondes from the WMO network (DWD open data) as a GNSS check: first look, 17–18 Dec 2026

Run 18 Dec 2026 with `tools/dwd_sonde.py` (version `wmo-sonde-1`) over every radiosonde file Deutscher Wetterdienst
(DWD) published on its open-data server from 16 Dec 18:21 UTC to 18 Dec 18:24 UTC (418 files, about 250 MB), decoded
with ecCodes 2.50.1. SondeHub's check (`tools/sonde_daily.py`, `docs/validation/radiosonde.md`) is the comparison.

Source: Deutscher Wetterdienst (DWD), CC BY 4.0. The soundings are other weather services' reports relayed over the
WMO Global Telecommunication System; Noisefloor publishes only flags and levels derived from them, with that credit.

**This is two days: a look at the method, not a validation.** The thresholds were set while looking at 17 Dec; the
check set in advance is at the end.

## Verdict: go, for a daily "winds lost" flag in Europe and Israel; no gain in Russia, Belarus, the Gulf or Iran

- **The signal is clear where it exists.** 36 of 1,328 eligible soundings had their winds stop 2 km or more below the
  top of their temperature profile. 34 were in the Baltic, Poland, Finland, Slovakia, Hungary and eastern Germany
  (34 of 93 eligible there). Outside that area 2 of 1,235 were flagged: Bet Dagan (Israel) once and Bergen
  (northern Germany, at 27 km) once. None of the rest, at stations from the US and Canada to Korea, Japan and
  Australia, was flagged.
- **It agrees with SondeHub, and it sees more.** Every flight SondeHub classed jammed or spoofed that DWD also carries
  at full resolution was flagged here (6 of 6). DWD also flagged 10 flights SondeHub classed clean, with onsets
  several kilometres lower: the station's ground system stops reporting wind when the GNSS data degrade, before the
  sonde's own receiver loses its fix.
- **It does not reach the places it was meant to.** Russian stations, Kaliningrad and Moscow included, track their
  sondes by radar (TTSS 3), so their winds don't depend on GNSS, and none lost them. Belarus, Kuwait, Oman, Qatar,
  Bahrain, Iran, Iraq and Ukraine were absent on both days. Saudi stations come only as converted TEMP reports
  (about 40 levels, no per-level time or position), too sparse for the test. UAE soundings are at full resolution,
  but SondeHub already hears them.
- **Per-level time and position are filled in** for full-resolution reports (templates 3 09 052 and 3 09 057). On
  Vaisala ground systems (MW41, AUTOSONDE) the position stops with the wind. Polish M20 sondes keep reporting a
  position after the wind stops, and at Łeba (both days) and Wrocław (18 Dec) it jumped 150–460 km.

## What it reads

| Item | Result |
|---|---|
| Files | 418 BUFR files, one about every 5 minutes; 2,655 soundings from 635 stations once repeats and parts are merged (one record per station and launch: the message with most levels) |
| Full resolution (eligible) | 1,328 soundings: GNSS-tracked (TTSS 8), 500 levels or more, a time on 90% of levels or more, template 3 09 052 or 3 09 057 |
| Converted from TEMP | 813: tens to a few hundred levels, mostly no per-level time or position |
| Radar or radio direction finding (TTSS 2, 3) | 352: Russia (types MRZ-3MK and "not specified") and a few elsewhere. Winds and positions come from the radar and are filled in |
| Tracking not given | 162 |
| Left out | Descent profiles (template 3 09 056, sent apart by German stations) |

Two quirks to handle: some messages are the first part of a sounding only (Tallinn's 00Z ended at 5.5–5.9 km both
days, Abu Dhabi's 17 Dec 00Z at 3.8 km), and some services append significant levels at the end of the array with
earlier times. A few Indian stations (sonde type 138) put a fill value (−90°, −180°) in the last level's displacement.

## The regions asked about (17–18 Dec 2026)

| Station (WMO id) | In the feed | Levels | Per-level time / position | Tracking (TTSS) | Sonde type (C-2) | Winds stop while temperature continues |
|---|---|---|---|---|---|---|
| Moscow, Dolgoprudny (27713) | 3 soundings | 793–1,768 | yes / yes | 3, radar ranging | 162, MARL-A or Vektor-M with MRZ-3MK | no (wind top within about 1 km of the temperature top) |
| Kaliningrad (26708) | 4 | 334–398 | yes / yes | 3 | 90, not specified | no |
| St Petersburg, Voeikovo (26075) | 3 | 67–439 | yes / yes | 3 | 90 | no |
| Smolensk (26781), Velikie Luki (26477), Bologoe (26298) | 3–4 each | 68–1,491 | yes / yes | 3 | 162, 90 | no |
| Kursk (34009), Voronezh (34122) | 4, 2 | 24–412 | partly | 3 | 162, 90 | no; every sounding ended between 1.6 and 5.4 km (cause not known; radar-tracked, so not GNSS) |
| Russian GNSS stations (20292, 24908, 27459, 28225, 29612) | 1–2 each | 404–3,007 | yes / yes | 8 | 119, Polus-MRZ-N1 | no |
| Minsk (26850), Brest (33008), Gomel (33041) | **absent** | | | | | |
| Kuwait (40582), Muscat (41256), Doha (41170), Bahrain (41150) | **absent** | | | | | |
| Abu Dhabi (41217), Al Ain (41218), 41199 (22.8 N 54.3 E) | 2–4 each | 687–5,968 | yes / yes | 8 | 141, 142: Vaisala RS41 | no |
| Saudi Arabia: Riyadh (40437), Dhahran (40417), Jeddah (41024), 5 more | 2–4 each | 21–63 | **no / no** (converted TEMP) | 8 | coded 41 (Sprenger E085 in the BUFR table; probably the TEMP code for RS41 carried over) | not testable |
| Bet Dagan (40179) | 4 | 2,889–4,600 | yes / yes | 8 | 123, RS41 with MW41 | **17 Dec 00Z: wind and position stop at 7.66 km, temperature to 15.5 km**; the other three clean |
| Ashdod (40186) | 4 | 1,695–2,838 | yes / yes | 8 | 34 | no |
| Athalassa, Cyprus (17607) | 3 | 3,752–4,006 | yes / yes | 8 | 123 | no |
| Iran, Iraq, Ukraine | **absent** | | | | | |

## Winds lost, by station (eligible soundings in the Baltic and Central Europe, both days)

| Station | Flagged | Wind stopped at (km) | Temperature to (km) |
|---|---|---|---|
| Jokioinen FI (02963) | 6 of 6 | 8.1, 10.2, 10.0, 10.4, 11.4, 11.0 | 21–31 |
| Sodankylä FI (02836) | 3 of 3 | 7.8, 7.9, 6.7 | 28 |
| Legionowo PL (12374) | 4 of 4 | 6.5, 14.2, 5.4, 24.9 | 31–33 |
| Poprad SK (11952) | 4 of 4 | 21.1, 16.1, 11.1, 29.1 | 29–34 |
| Kaunas LT (26629) | 2 of 2 | 14.0, 14.9 | 22, 27 |
| Łeba PL (12120, M20) | 3 of 4 | 3.2, 21.6, 4.2 | 14–31 |
| 12575 PL (50.0 N 20.9 E, M20) | 3 of 4 | 20.1, 13.3, 8.4 | 17–26 |
| Szeged HU (12982) | 3 of 4 | 28.2, 29.0, 30.1 | 32–36 |
| Wrocław PL (12425, M20) | 2 of 4 | 29.2, 19.6 | 32–34 |
| Budapest HU (12843) | 2 of 4 | 28.6, 28.0 | 32–33 |
| Greifswald DE (10184) | 1 of 3 | 18.4 (with a gap 16.1–18.2) | 30 |
| Lindenberg DE (10393) | 1 of 8 | 26.1 | 30 |

Never flagged in the same area: Andøya (01010), Luleå (02185), Visby (02591; one 2.4 km gap on 18 Dec 00Z), Austria
(11010, 11035, 11240), Prague (11520), Prostějov (11747), Slovenia (14015), Croatia (14240), Udine (16045), Skriveri
(26435), Tallinn (26038; only partial messages).

## Against SondeHub, flight by flight

SondeHub's `sonde-1` day files for 17 Dec and 18 Dec (the second partial, to 15:56 UTC), matched by station and
nominal sounding.

| SondeHub class | DWD at full resolution | DWD flag |
|---|---|---|
| Jammed or spoofed (Kaunas 12Z ×2, Jokioinen 00Z ×2, Legionowo 12Z 17 Dec, Szeged 00Z 17 Dec) | 6 | wind lost on all 6 |
| Jammed, but DWD holds only the first part (Tallinn 00Z 18 Dec, to 5.9 km) or a converted TEMP (Bucuresti 00Z 17 Dec and 12Z 18 Dec) | 3 | not testable |
| Clean | 66 | wind lost on 10, all in the area above: Jokioinen 06Z and 12Z ×2, Legionowo 00Z ×2 and 12Z 18 Dec, Szeged 00Z and 12Z 18 Dec, Łeba 12Z 17 Dec. None on the other 56, at 22 sites from the UK, Switzerland and Germany to Korea, Malaysia, Israel, Cyprus and the UAE |

Onsets differ. Kaunas lost GPS at 20.4 and 20.8 km by SondeHub's pressure altitude, and its winds stopped at 14.0 and
14.9 km. Legionowo 12Z on 17 Dec: 30.6 km by SondeHub, 14.2 km here. Szeged: 31.1 against 28.2 km. A reading
consistent with this, not verified: the ground system (Vaisala MW41 or AUTOSONDE) computes wind from the sonde's GNSS
data and drops it when their quality falls, while the sonde's own receiver, which SondeHub decodes, keeps a fix with
fewer satellites for longer. On Łeba's M20, SondeHub doesn't test fix loss at all.

**Station habit or interference?** Jokioinen, Sodankylä, Legionowo and Poprad were flagged on every sounding. Two
days can't tell a station habit from interference; IGRA2's history helps (`docs/validation/igra-wind-loss.md`, files
to 12-13 Dec 2026). There, the same stations' winds never stopped early in 2018-2021, and in 2026 they did on 88%
(Jokioinen), 78% (Legionowo), 48% (Kaunas, Łeba), 43% (Poprad), 16% (Szeged) and 15% (Greifswald) of soundings. That
history has to be read with the sonde each station flew, because an RS41 that takes its pressure from GPS height (types
141 and 142) stops reporting when GPS fails and hardly ever shows lost winds, while one with its own pressure sensor
(123 and 124) does:
- **New on an unchanged sonde, so not a habit of the sonde: Łeba, Poprad, Greifswald and Szeged.** Their winds stopped
  early on 0% of soundings for years on the sonde they fly now (Łeba's M20 in 2022-2023, the others' RS41 from 2018 or
  2020 to 2023). By that note's onset rule the rise began in Nov 2024, Jan 2026, Dec 2025 and Sep 2026.
- **Dated by a change of sonde: Jokioinen, Kaunas and Legionowo.** They moved from the GPS-pressure RS41 to the
  pressure-sensor one on 23 Sep 2025, 17 Oct 2025 and 10 Dec 2024 (Legionowo at 12 UTC; at 00 UTC on 19 Dec 2025), and
  lost winds rose at once. Their 0% before says nothing, since that sonde couldn't show it. What is new there is that
  soundings were being cut short: 1-2% in 2022, then rising from Jun 2025, Oct 2023 and Jan 2024, before the change. The
  pressure-sensor RS41 is not prone to it by itself: Stuttgart has flown it since 2018 with 0%.

Sodankylä, Wrocław, Budapest and 12575 are not in that note. The spatial pattern is weaker evidence than it looks. No
station outside the area was flagged except Bergen once, but most of the clean stations nearby (Austria, Czechia,
Croatia, Italy, northern Sweden, Visby, Skriveri) flew the GPS-pressure RS41, which was flagged on 0 of 545 eligible
soundings anywhere on these two days. Of the pressure-sensor kind, 26 of 42 were flagged inside the area and 2 of 181
outside it. Andøya in Norway flew that kind and was clean.

## Position jumps

Four eligible soundings had three or more steps faster than 150 m/s:
- **Łeba, 17 Dec 00Z and 18 Dec 00Z (M20).** The wind stopped at 3.2 and 4.2 km. The positions kept coming, then
  sat 150–200 km east, over the Kaliningrad region and the sea north of it (54.86–55.10 N, 19.46–20.46 E on 17 Dec,
  from 4.5 to 14 km), and wandered. The winds below allowed about 50 km. The nearest Noisefloor aircraft
  spoof-target clusters were 6.7 km from a false point (54.90 N 20.37 E, one aircraft, 17:20–17:33 UTC on 17 Dec;
  54.74 N 20.39 E, one aircraft, 14:00–14:43 UTC on 16 Dec), hours apart from the sonde: close, not a match by the
  SondeHub rule (1 km or the cluster's r90).
- **Wrocław, 18 Dec 00Z (M20):** 72 fast steps, up to 460 km from launch, after its wind stopped at 19.6 km.
- **Prostějov (11747), 18 Dec 00Z (RS41):** 19 steps to 568 m/s, all within 89 km of launch; winds were not lost.
- **Comodoro Rivadavia (87860), 18 Dec 12Z (RS41):** 11 steps and a fill value: bad positions far from any known
  interference.

So jumps are a lead to read by hand, not a class. M20 positions after wind loss look like a receiver reporting
whatever it has, which may include a spoofer's position; that is not shown here.

## Output contract `wmo-sonde-1`

`<day>.wmo-sonde.json`, apart from SondeHub's `<day>.sonde.json`: the licences differ (CC BY 4.0 here, CC BY-SA 2.0
there), and mixing them would put this file under BY-SA.

- Header: `day`, `version`, `licence` ("CC BY 4.0"), `credit` ("Deutscher Wetterdienst (DWD), CC BY 4.0; radiosonde
  reports from the WMO Global Telecommunication System"), `source`, `method`, `made`, `thresholds`, `counts`
  (`soundings`, `stations`, `eligible`, `wind_lost`, `wind_gap`, `jumps`, `by_tracking`).
- `soundings`: one per station and launch. `station` (WMO id), `name` (when the site is in
  `registry/sonde_sites.json`), `lat`, `lon`, `launch`, `sounding` (nominal, "YYYY-MM-DD HHZ"), `tracking` and
  `tracking_name`, `sonde_type` (WMO C-2 code), `template`, `levels`, `levels_with_time`, `levels_with_position`,
  `top_km`, `wind_top_km`, `termination` (code table 0 35 035), `eligible`, `why_not`, and the flags `wind_lost`
  (`at_km`, `at_hpa`, `below_top_km`, `time_s`), `wind_gap` (`from_km`, `to_km`), `jumps` (`steps`, `max_ms`,
  `farthest_km`, `fill_values`).
- About 0.55 MB a day.

Daily run: `.github/workflows/wmo-sonde.yml`, 06:10 UTC with fallback starts at 09:10 and 13:10, makes yesterday's
file with `day --fetch --upload`. It fetches only the files issued from 22:00 UTC the day before to 03:00 UTC the day
after (about 280 files) and uploads `<day>.wmo-sonde.json` to the release `wmo-sonde-data` (CC BY 4.0). DWD keeps about
two days, so a day missed for longer than that is lost; a run that finds nothing for a day fails rather than
publishing an empty file.

## Caveats

- Two days, thresholds set on the first. The flag marks lost wind, which on these systems means the ground system
  stopped trusting the sonde's GNSS data: jamming is the likely cause in this area, but a fault, a setting or the
  sonde type can do the same.
- Coverage depends on what each service sends and what DWD relays. Stations absent on these two days may appear on
  others, and partial messages (first part only) recur at some stations.
- `wind_gap` fired mostly at Indian stations (type 138), which look like a station pattern: no use without a baseline.
- Radar-tracked stations are a GNSS-free reference: their positions come from the radar. They show no GNSS effect by
  design.

- **`wind_lost` can't clear a station flying the GPS-pressure RS41 (types 141 and 142).** Its report ends when GPS
  fails, so there is nothing above the last wind to flag. Read the flag by sonde type.

## The check set in advance (next 28 days from the first daily run)

Rules frozen as in `wmo-sonde-1` (2 km, 500 levels, 90% with time, 150 m/s over 10 s at 3 steps).

1. **False alarms.** At eligible stations outside 45–71 N 12–32 E and 29–36 N 32–37 E, `wind_lost` on at most 1% of
   soundings.
2. **Agreement.** Of SondeHub's jammed or spoofed RS41 flights that DWD carries at full resolution, `wind_lost` on at
   least 80%.
3. **Station habit.** From IGRA2 (above): 0% before 2022 at Jokioinen, Legionowo, Poprad, Kaunas, Łeba, Szeged and
   Greifswald. That answers it for Poprad, Szeged and Greifswald, on the sonde they still fly, and for Łeba from 2022
   on; at Jokioinen, Legionowo and Kaunas the sonde flown before could hardly show lost winds.
   For Sodankylä, Wrocław, Budapest and 12575, the IGRA2 share before 2022 is to be read
   beside the 28-day share; a station whose share was already over half before 2022 is marked "habit, not
   interference" until shown otherwise.
