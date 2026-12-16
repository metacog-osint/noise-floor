# Radiosonde launch sites ranked by what they add where aircraft are thin

Made 16 Dec 2026 with `tools/sonde_site_rank.py` (version `sonde-sites-1`). Aircraft days: 15 Nov – 14 Dec 2026.
SondeHub flights heard: 8 – 14 Dec 2026. Data: `site/data/sonde-sites.json` (GeoJSON, every scored station with each
part of its score). Shown on the site at `/balloons#sites`.

## The score, in plain words

A weather balloon is most useful as a GPS-interference sensor where interference is measured or suspected nearby
**and** Noisefloor's aircraft see little of the sky. So each launching station gets:

- **Aircraft gap**: of the ground within 300 km, the share where Noisefloor did not see 3 or more aircraft on an
  average day (H3 res-4 cells, Noisefloor's own counts).
- **Interference**: 1 next to a cell where Noisefloor measured interference over the same 30 days (severe GPS error
  in 10% or more of 5 or more aircraft on 3 or more days, or where spoofed aircraft really were), falling to 0 at
  700 km, about the radio horizon of a balloon at 30 km. Coarse areas where interference is suspected
  (`registry/interference_areas.json`, each with its basis) give at most 0.7.
- **Value** = 100 × gap × interference.
- **Launching**: the station sent soundings to NOAA's IGRA2 in 2026 (station list read 16 Dec 2026, last modified
  13 Dec 2026), or SondeHub heard it in the 7 days. Others are listed but not ranked.
- **Heard**: flights SondeHub received from the site in the 7 days. Asked only for SondeHub-listed sites scoring 20 or
  more, one summary query each, paced to its rate limits (the run was rate-limited once and waited).

## Result

- **317 stations ranked; SondeHub hears 30 of them.** None of the top 56 is heard. The places where a balloon would add
  most are exactly where no volunteer receiver listens today.
- **The top is Russia** (Smolensk, Kazan, Samara, Moscow, St Petersburg, Suhinichi, Ryazan): little aircraft
  coverage in Noisefloor's feed, and interference measured within 15–120 km. Two cautions: many Russian stations have
  long tracked balloons by radar rather than GNSS, which would make their balloons blind to jamming (not checked per
  station here), and SondeHub hears none of them.
- **Then the suspected-only areas** (value 70: no aircraft at all, inside a suspected box): the Sahel (N'Djamena,
  Niamey, Agadez, Zinder, Bamako, Mopti, Ouagadougou), around Myanmar (Tengchong, Lijing, Imphal, Lengpui, Dibrugarh,
  Pasighat, Port Blair), Iran (Kerman, Kermanshah), the Korean border (Yanji). These score on suspicion, not on
  measurement.
- **Measured outside the named areas:** Bogota (80) and Multan, Jhelum (Pakistan), Sheyang (China). Bogota's nearby
  cells should be checked before anyone reads them as interference: a few aircraft with severe error over the Andes
  can meet the rule.

## The sites SondeHub hears, highest first

These can be added to the daily lane now, with no new receiver (rank among all launching sites; flights in 7 days):

| Rank | Site | Value | Flights | Note |
|---|---|---|---|---|
| 57 | Nizhny Novgorod (RU) | 62.0 | 5 | Measured interference 260 km away. A Russian site heard by SondeHub is unusual: check the flights are its own before relying on it |
| 64 | Riyadh, King Khalid (SA) | 60.9 | 10 | Already in the lane |
| 68 | Tanay (PH) | 59.2 | 3 | Measured interference 39 km away; check what Noisefloor's cells there show |
| 85, 92, 106 | Al Qaysumah, Hail, Tabuk (SA) | 54–48 | 1–2 | Already in the lane; heard on few days |
| 108 | Baengnyeongdo (KR) | 47.4 | 23 | Island off North Korea's coast, inside the Korean box; heard well. The best candidate to add |
| 115, 162, 166 | Sokcho, Deokjeokbukri, Heuksando (KR) | 45–33 | 2–29 | Korean coast; Deokjeokbukri and Heuksando heard on most days |
| 130 | Heraklion (GR) | 42.3 | 5 | Already in the lane |
| 132, 141, 179 | Kaunas, Skriveri, Tallinn (Baltic) | 42–28 | 4–8 | Already in the lane; aircraft cover more here, so they score lower |
| 163 | Muscat (OM) | 34.2 | 6 | Already in the lane |
| 176 | Jeddah, King Abdulaziz (SA) | 29.3 | 7 | Red Sea; the nearest heard site to the Horn |
| 190 | Kota Bharu (MY) | 25.8 | 16 | Edge of the Myanmar box |

## Not heard (a receiver would be needed)

Every ranked site above 62 is unheard, among them all of the Russian, Sahel, Myanmar-area, Iranian and Pakistani
sites above. Whether to place or partner on a receiver near any of them is a separate decision.

## Limits

- The aircraft gap uses Noisefloor's own feeder coverage (adsb.lol): it is low where feeders are few, which is not
  the same as few aircraft flying.
- The suspected areas are coarse and drawn wide. They are not findings.
- IGRA2's "last year" says a station reported at least once this year, not that it launches daily. One IGRA2
  position is wrong (Kavali, India, listed at 0.008 E) and is corrected in the tool.
- SondeHub may file a flight under the wrong site or none; "heard" counts what it files under the site.

## Reproduce

```
python tools/sonde_site_rank.py --end 2026-12-14 --cache data/sonde_rank_cache --out site/data/sonde-sites.json
```
