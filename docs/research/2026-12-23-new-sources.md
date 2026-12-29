# New sources for the places aircraft can't show, 23 Dec 2026

Tests, with their marks set beforehand: `docs/research/2026-12-23-new-sources-tests.md`. Prototype code:
`docs/research/2026-12-23-prototypes/`. Terms pages and data were read on 23 Dec 2026 (US Central time).

## Result

| Rank | Source | Blind places it covers | Delay | Terms | Test | Recommendation |
|---|---|---|---|---|---|---|
| 1 | Swarm A, B, C GPS receivers (ESA) | All of them at regional scale, including the Arctic, Siberia, Kazakhstan and Africa | Files of 6 to 11 hours, out about 20 to 30 minutes after each ends | ESA data terms; derived results may be published with credit | **Passed all four marks**, then shown to flag one region only | Not as a map layer (update in section 1) |
| 2 | Seismic stations' GPS clocks | Points in Russia, the Caucasus, Kazakhstan, Uzbekistan, Kyrgyzstan and Uganda; about 90 stations read | Not measured; every node read had complete days | CC BY 4.0 unless the network says otherwise (EarthScope); free, cite the network (EIDA) | **Failed all three marks.** Three stations stand out | Not a daily sensor. Test those stations' history |
| 3 | Ships, drifters and floats (NOAA OSMC) | Red Sea, Barents Sea, Sea of Okhotsk, Andaman Sea | Near real time | CC0 1.0 | **Marks met on paper, not usable** | Don't build |

## The blind places

From the live blind-spot list (1 Oct 2025 to 22 Dec 2026; region-days another aircraft map had at jamming scale that
Noisefloor could not score) and the coverage class of each area.

1. **Interference seen by others, not here:** Angarsk (381 days) and Ulan-Ude (341); western Kazakhstan and the
   Caspian (344, 323); Myanmar and the Andaman Sea (338, 343); Belarus and western Russia (328, 321, 275); the
   Caucasus (320, 319, 278); northern Russia (307, 253); the Black Sea south of Crimea and off Odesa (298, 266).
2. **Not covered here at all:** 104 countries and 154 seas were not covered on 22 Dec. The largest with a known reason
   to look: Sudan, South Sudan, Ethiopia, Somalia, Yemen and Eritrea; Mali, Niger, Chad and Burkina Faso; the DR
   Congo; Afghanistan and Turkmenistan; North Korea; the Red Sea and Gulf of Aden; the Barents, Kara and White Seas
   and the Sea of Okhotsk.

## 1. Swarm: passed

Three satellites at 420 and 488 km log the strength of every GPS signal once a second. A jammer in view lowers all of
them together. The method is the Sentinel-6A layer's, unchanged, with the radius set to Swarm's horizon.

| Check | Mark | Result, 10, 14, 16, 18 and 20 Dec 2026 |
|---|---|---|
| B1 pooled AUC, 65 jammed and 4,556 clean cell-days | 0.85 or more | **0.921** |
| B2 lowest leave-one-region-out AUC | 0.80 or more | **0.870** |
| B3 control boxes at or above T (0.447) | 5% or less | **0.0%** of 1,480 |
| B4 Spearman with Sentinel-6A | 0.30 or more | **0.729** (29,310 cells) |

What it does not show:

- 46 of the 65 jammed cell-days are in eastern Europe and the Black Sea, the strongest interference there is. On its
  own, Myanmar scored 0.723: the method finds weaker areas less well.
- At the strict mark T, Swarm flagged western Kazakhstan, Minsk, Tbilisi and northern Russia on 5 of 5 days. It did
  not flag Angarsk, Ulan-Ude or Kabul, which Sentinel-6A flags at its own mark on all five. Sentinel-6A sees 3,800 km
  against Swarm's 2,350 km, so its Siberian and Afghan flags may be interference farther west. Neither is confirmed.
- Addis Ababa, Khartoum, Bamako, Sanaa, Pyongyang and the Sea of Okhotsk were under the mark on every day, as
  they were in Sentinel-6A. That covers five days, and a weak jammer would not show.
- It is a regional reading, about 2,000 km wide, never a site.

Access: `swarm-diss.eo.esa.int`, anonymous HTTPS; `Fast/Level1b/GPSx_RO` for the newest, `Level1b/Latest_baselines/GPSx_RO`
for whole days (about 27 MB per satellite) back to 25 Nov 2013, three days behind; orbits in `MODx_SC`. Terms: "The access and use of
Swarm products are regulated by the ESA's Data Policy and subject to the acceptance of the specific Terms & Conditions"
(ESA-EOPG-PDGS-PR-1, issue 1.1, the terms already recorded for `hydrognss-l1`). Raw files are not republished.
Suits: same-day, daily and weekly regional products.

**Update, 24 Dec 2026: not suitable as a map layer.** On 21 held-out days Swarm met all eight marks again (pooled AUC
0.957, controls 0%). But it flagged only one block, from western Europe to western Kazakhstan, and none of the 59
jammed cell-days elsewhere. It also added nothing to the average of the other days. The claim above that it covers all
the blind places does not stand. Full result: `docs/validation/swarm.md`.

## 2. Seismic stations' GPS clocks: failed, with a lead

| Check | Mark | Result, 22 Nov to 21 Dec 2026 (2,663 station-days) |
|---|---|---|
| A1 AUC, 213 jammed and 1,191 clean station-days | 0.70 or more | **0.529** |
| A2 within-station difference | above zero, p < 0.05 | **0.0, p = 1.0**; only one station had enough days of both kinds |
| A3 lost-lock days at 37 quiet stations | 5% or less | **17.4%** |

- Stations on the Romanian Black Sea coast kept full lock on nearly every day while 15 to 18% of the aircraft above
  them had severe GPS error. A ground antenna is out of sight of what the aircraft hear.
- Several Belgian stations lose lock for half an hour or more every day with no interference near them. The clock
  channel alone can't tell a poor antenna from a jammer.
- **The lead, found after the test and so not a result.** Two stations in the Global Seismographic Network stand
  apart from all the others: Obninsk, southwest of Moscow (without full lock 41% of the month), and Kislovodsk, in the
  North Caucasus (47%). No other station in that network was over 2%. Both lose lock mostly at night: at Obninsk
  58 to 74% of each hour from 19:00 to 05:00 UTC and 10 to 27% from 07:00 to 16:00 UTC. The median severe share of
  aircraft within 100 km of Obninsk was 46%. A third, Fedorovka in western Kazakhstan, degraded on 4 Dec and has had
  no lock since 6 Dec, which a failed antenna would also explain. The cause is not established at any of them.
- These archives go back years, so the date each station began losing lock can be read and tested.

Terms: EarthScope, "When no license has been declared by the owner, the facility distributes the data with a license
of CC-BY-4.0"; automated readers are allowed but "restricted from taxing the resources of the Website beyond what would
be typical of a human visitor", so requests must stay few. EIDA, "Data available through EIDA are free of use and
cannot be reused in unaltered form for commercial use". Myanmar's stations list a clock channel but returned no data
on any of the four days tried.

## 3. Ocean platforms: marks met on paper, not usable

| Check | Mark | Result, 23 Nov to 22 Dec 2026 |
|---|---|---|
| C1 jump rate against controls | five times, 3 or more platforms | 6.3 against 0.03 per 1,000 pairs, from 8 platforms: met, but mostly false |
| C2 a jump near an aircraft spoofed-to place | yes | yes, 12 km (see below) |
| C3 blind seas with a platform on 20 of 30 days | two or more | all four |

The marks were met, and the marks were too weak. 121 of the 135 jumps come from three Baltic ships whose positions go
out as degrees and minutes and are read as decimal degrees, so 54.59 is followed by 55.00. The other 14 come from five
ships in a month. Eleven are from two ships in and near the Gulf of Oman that moved 100 to 580 km and, in several
cases, back within hours. Spoofing or typing errors would both look like that, and the controls hold jumps of the same
size. In the blind seas there were three jumps in 30 days, none near a known spoofed-to place. Ship positions are
rounded to 0.1 degree, which hides small shifts. That is too little to measure anything by, whatever the marks say.
Terms: "NOAA waives any potential copyright and related rights in these data worldwide ... (CC0 1.0)".

## Others looked at

| Source | What a live pull showed | Terms | Verdict |
|---|---|---|---|
| KiwiSDR receivers' own GPS counters | 821 receivers with satellites tracked and fixes per minute and hour, minutes old; 528 with recent fixes. In or near blind places: Riyadh, Kuwait, Cyprus, Saratov, Thailand | kiwisdr.com: "The content of these pages are not open source and may not be used elsewhere without permission" | Useful within minutes, but needs the operator's permission first |
| Galmon GNSS monitor | 39 receivers with per-satellite signal strength, seconds old. In or near blind places: the West Bank (no satellites heard), Kampala and Windhoek | None found on the page read | Too few receivers in blind places |
| Centipede RTK base stations | 1,312 streams, real time; single stations in Aleppo, Benin, Ivory Coast, Senegal and Madagascar, several in Bangladesh and Romania | Not found on the pages read | Later: a stream reader is a large build for few places |
| RTK2go base stations | 733 streams; one each in Ukraine, Belarus and Georgia | Terms page returned 404 | Later, same reason |
| Movebank tagged animals | API answered 503, then 429 ("You have triggered a rate limiting mechanism"); left alone | For CC0, CC BY and CC BY-NC studies "permission of the owner is not required for use", though contact is encouraged | Not tested. Birds cross Sudan, Ethiopia and the Sahel |
| Open Glider Network | Not pulled: gliders fly where aircraft already cover | ODbL, and "You do not re-distribute OGN data older than 24 hours" | No use for blind places |
| Navigational warnings beyond NGA | NAVAREA XI (Japan) answered; III (Spain) needs a script-running browser; IX (Pakistan) 503; VIII (India) 404 at the address tried; Russia's hydrographic page did not connect | Not read | Later |

## Register rows worth another look

- `sentinel-gnss-rinex` (later): the same measurement as Swarm from five more satellites. Together they would shrink
  the regional blur.
- `hydrognss-l1` (later): near-polar GNSS reflectometry, the only listed source that could place interference north of
  38 degrees the way CYGNSS does south of it. Whether users receive Level 1 is still unconfirmed.
- `kiwisdr` (later): listed for HF only; its receivers also report GPS fixes.
