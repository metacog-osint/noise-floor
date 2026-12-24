# Radiosonde launch sites ranked by what they add where aircraft are thin

Made 16 Dec 2026 with `tools/sonde_site_rank.py` and remade the same day as version `sonde-sites-1.1` (see Changes). Aircraft days: 15 Nov – 14 Dec 2026.
SondeHub flights heard: 8 – 14 Dec 2026. Data: `site/data/sonde-sites.json` (GeoJSON, every scored station with each
part of its score). Shown on the site at
`/reports/balloon-sites`.

## The score, in plain words

A weather balloon is most useful as a GPS-interference sensor where interference is measured or suspected nearby
**and** Noisefloor's aircraft see little of the sky. So each launching station gets:

- **Aircraft gap**: of the ground within 300 km, the share where Noisefloor did not see 3 or more aircraft on an
  average day (H3 res-4 cells, Noisefloor's own counts).
- **Interference**: 1 next to a cell where Noisefloor measured interference on 3 or more of the same 30 days (a day
  counts when 10% or more of 5 or more aircraft had severe GPS error, or 3 or more spoofed aircraft really were there), falling to 0 at
  700 km, about the radio horizon of a balloon at 30 km. Coarse areas where interference is suspected
  (`registry/interference_areas.json`, each with its basis) give at most 0.7.
- **Value** = 100 × gap × interference.
- **Launching**: the station sent soundings to NOAA's IGRA2 in 2026 (station list read 16 Dec 2026, last modified
  13 Dec 2026), or SondeHub heard it in the 7 days. Others are listed but not ranked.
- **Heard**: flights SondeHub received from the site in the 7 days. Asked only for SondeHub-listed sites scoring 20 or
  more, one summary query each, paced to its rate limits (the run was rate-limited once and waited).

## Result

- **299 stations ranked; SondeHub hears 29 of them.** None of the top 55 is heard. The places where a balloon would add
  most are exactly where no volunteer receiver listens today.
- **The top is Russia** (Smolensk, Kazan, Samara, Moscow, St Petersburg, Suhinichi, Ryazan): little aircraft
  coverage in Noisefloor's feed, and interference measured within 15–120 km. Two cautions: many Russian stations have
  long tracked balloons by radar rather than GNSS, which would make their balloons blind to jamming (not checked per
  station here), and SondeHub hears none of them.
- **Then the suspected-only areas** (value 70: no aircraft at all, inside a suspected box): the Sahel (N'Djamena,
  Niamey, Agadez, Zinder, Bamako, Mopti, Ouagadougou), around Myanmar (Tengchong, Lijing, Imphal, Lengpui, Dibrugarh,
  Pasighat, Port Blair), Iran (Kerman, Kermanshah), the Korean border (Yanji). These score on suspicion, not on
  measurement.
- **Measured outside the named areas:** Sheyang (China), Multan and Jhelum (Pakistan). Bogota, Tanay and the other
  Colombian, Philippine and Indonesian sites ranked in version 1 have dropped out (see Changes).

## The sites SondeHub hears, highest first

These can be added to the daily lane now, with no new receiver (rank among all launching sites; flights in 7 days):

| Rank | Site | Value | Flights | Note |
|---|---|---|---|---|
| 56 | Nizhny Novgorod (RU) | 62.0 | 5 | Measured interference 260 km away. In the lane from 16 Dec. Its 5 flights are its own: MRZ sondes (Meteo-Radiy) launched at 56.26–56.27 N 43.99–44.00 E, at the station, at 11:31–11:32 and 23:32 UTC. Heard only to 1–14 km, so most of its flights will read short or unusable. On 13 Dec its last frame put it 280 km to the west-northwest at 967 m while it read −66.5 °C: a position its own temperature rules out |
| 63 | Riyadh, King Khalid (SA) | 60.9 | 10 | Already in the lane |
| 82, 89, 101 | Al Qaysumah, Hail, Tabuk (SA) | 54–48 | 1–2 | Already in the lane; heard on few days |
| 103 | Baengnyeongdo (KR) | 47.4 | 23 | Island off North Korea's coast, inside the Korean box; heard well. In the lane from 16 Dec |
| 111, 154, 158 | Sokcho, Deokjeokbukri, Heuksando (KR) | 45–33 | 2–29 | Korean coast; Deokjeokbukri and Heuksando, heard on most days, are in the lane from 16 Dec |
| 122 | Heraklion (GR) | 42.3 | 5 | Already in the lane |
| 124, 133, 171 | Kaunas, Skriveri, Tallinn (Baltic) | 42–28 | 4–8 | Already in the lane; aircraft cover more here, so they score lower |
| 155 | Muscat (OM) | 34.2 | 6 | Already in the lane |
| 168 | Jeddah, King Abdulaziz (SA) | 29.3 | 7 | Red Sea; the nearest heard site to the Horn. In the lane from 16 Dec |
| 180 | Kota Bharu (MY) | 25.8 | 16 | Edge of the Myanmar box. In the lane from 16 Dec |
| 184 | Perm (RU) | 24.4 | 11 | A second Russian site SondeHub hears; a candidate after the 28-day check |

## Not heard (a receiver would be needed)

Every ranked site above 56 is unheard, among them all of the Russian, Sahel, Myanmar-area, Iranian and Pakistani
sites above. Whether to place or partner on a receiver near any of them is a separate decision.

## Limits

- The aircraft gap uses Noisefloor's own feeder coverage (adsb.lol): it is low where feeders are few, which is not
  the same as few aircraft flying.
- The suspected areas are coarse and drawn wide. They are not findings.
- IGRA2's "last year" says a station reported at least once this year, not that it launches daily. One IGRA2
  position is wrong (Kavali, India, listed at 0.008 E) and is corrected in the tool.
- SondeHub may file a flight under the wrong site or none; "heard" counts what it files under the site.

## Changes

- **`sonde-sites-1.1`, 16 Dec 2026.** In version 1 a cell counted as measured interference if spoofed aircraft were
  there on a single day. Bogota (rank 7) and Tanay (68) each rested on one such day: a cluster of 3 aircraft at
  11,500–13,600 ft about 14 km north of Bogota's airport on 17 Nov, and 4 aircraft at about 10,000 ft over Manila Bay
  on 18 Nov. Both clusters were of the detector's "slow" kind, and no multilateration fix confirmed either. Aircraft
  holding or on approach would look like that (not checked flight by flight); one day of it isn't interference. A cell now needs measured interference on 3 or more of the 30 days, whether severe
  error or spoofed aircraft, the same as the severe-error rule alone needed before. That removed 18 stations from the ranking,
  all in Colombia, the Philippines, Indonesia and India. The Russian, Gulf and Baltic cells recur on many days and
  are unchanged.

## Reproduce

```
python tools/sonde_site_rank.py --end 2026-12-14 --cache data/sonde_rank_cache --out site/data/sonde-sites.json
```
