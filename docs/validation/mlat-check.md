# MLAT against ADS-B: a spoofing check that doesn't use GNSS

An aircraft's ADS-B position comes from its own GNSS receiver, so a spoofed receiver broadcasts a false position.
Multilateration (MLAT) places the same aircraft from the time its signal reaches four or more ground receivers, with no
GNSS on board involved. Where both exist for one aircraft at one time and disagree by tens of kilometres, the ADS-B
position is false. This file sets out what the public sources allow, then scores a stricter MLAT confirmation rule on
the twelve held-out spoofing days before it is shown beside the spoofing rows. Results are written word for word as
they came out, including what failed.

## Sources: which feeds carry both positions, and on what terms

| Source | Both ADS-B and MLAT for one aircraft? | Terms | Use here |
|---|---|---|---|
| adsb.lol daily archive (`globe_history`) | Yes. Every trace point carries its position source (`adsb_icao`, `mlat`, `tisb_*` and others). readsb keeps one position at a time, preferring ADS-B, so an MLAT point sits beside ADS-B points of the same aircraft mostly when readsb has set ADS-B positions aside (see the coverage results below). | ODbL 1.0 (feeders waive their rights under CC0) | Already read by the spoofing detector (`tools/spoof_day.py`, indicator `mlat`). Derived files stay ODbL with attribution. |
| adsb.lol live API, mlat.adsb.lol map | Live only, same flags | ODbL 1.0; production use on request | Not needed: the archive carries the same points. |
| airplanes.live | Live MLAT flags | Terms of Use (updated 10 Aug 2025): personal, non-commercial or internal use; no automated access or systematic retrieval to compile a database without written permission | Excluded (registry row `airplanes-live`). |
| adsb.fi open data | Live, no archive | Personal, non-commercial use only; no licensing, selling, renting or leasing of the data | Excluded (registry row `adsbfi`). |
| ADS-B Exchange | Live | Community tier non-commercial; enterprise by quote | Excluded (registry row `adsbx`). |
| OpenSky Network | State vectors carry a position source (ADS-B, MLAT, FLARM); history through Trino for approved researchers and government | Commercial use needs a licence | Excluded (registry row `opensky`). |
| AvDelphi "Nav Integrity Map" (avdelphi.com/nac.html) | A live map; the page needs a script-running browser and its data source and window aren't stated in what could be read | Legal page, read 17 Dec 2026: "You may not re-distribute, sell or otherwise make available any of the content presented on this website without the prior express permission and consent of AvDelphi." Its data API is pay-as-you-go with an API key. | Excluded (registry row `avdelphi-nac`): its terms forbid republishing, and the accuracy fields it maps (NACp, NIC) are already in the adsb.lol archive that Noisefloor's jamming maps are built from. |

So the only source that can feed a published MLAT check is the adsb.lol archive. Everything below uses it alone.

## What was already known

`spoofing.md` section 4.6 scored the existing `mlat` indicator on the 22 development days: a pair is an MLAT position
within 30 s of an ADS-B position (moved on by the ADS-B ground speed and track), and the pair disagrees when the two
are 20 km or more apart. 90% of the episodes MLAT could test had at least one disagreeing pair (963 of 1,072); 22.8%
of pairs at positions the detector trusted disagreed, concentrated over central Europe after Kaliningrad or Smolensk
spoofing; in the US and Australian controls 3-10% of trusted pairs disagreed, a rough floor for MLAT error. That
floor is why a single disagreeing pair is too weak to print as a label on a row.

## Pre-registered rules (written 17 Dec 2026, before the full run)

Before these rules were written, nothing in this file had been run: the numbers above come from `spoofing.md`. The
run uses the twelve held-out days of `tools/spoof_heldout.py` (`DAYS`), rerun from their saved day caches with the
detector's defaults (v0.6.2) unchanged. Tool: `tools/mlat_check.py`.

**Episode confirmed by MLAT (rule E).** An ADS-B spoofing episode (slow, loiter or excursion; MLAT speed episodes are
already MLAT detections and are left out) is confirmed when, in its window (its first position to its last, plus
60 s either side), at least 2 MLAT pairs disagree by 20 km or more and the disagreeing pairs are at least half of its
pairs. An episode with at least one pair is *testable*.

**Region row confirmed.** A region (H3 res 2) on a day is *MLAT-confirmed* when at least 2 distinct aircraft have an
active episode confirmed by rule E with a victim cell (where the aircraft really was) in that region. A row is
*testable* when at least 2 distinct aircraft have a testable active episode there.

**Spoofed-to place confirmed.** A spoofed-to cluster is MLAT-confirmed when at least 2 distinct aircraft have an episode
in it confirmed by rule E (replay episodes left out, as in the clusters themselves).

**Pass marks. All four must pass before the label is shown.**

| # | Check | Pass mark |
|---|---|---|
| M1 | Chance floor. In the four controls far from known spoofing (`us_east`, `us_west`, `canada`, `australia`), aircraft-hours (one aircraft in one res-4 cell and UTC hour, by the MLAT position) of aircraft with no episode that day and at least 2 MLAT pairs: the share that would meet rule E on their own pairs | 2% or less |
| M2 | Strictness. Testable active ADS-B episodes in the three spoofing groups (Middle East, Black Sea, Baltic and W Russia): the share confirmed by rule E | 75% or more (the bar of held-out check H3) |
| M3 | Rows in known areas. Testable region-days whose region lies in the three spoofing groups: the share MLAT-confirmed | 75% or more |
| M4 | Rows in the far controls. Region-days in `us_east`, `us_west`, `canada`, `australia` that are MLAT-confirmed | 1 or fewer, each named below |

Reported beside the marks, with no mark: how many active episodes and region-days MLAT can test, by region group and
day (where MLAT reaches); how many ADS-B aircraft have any MLAT pair at all (how often both positions exist); the
disagreeing share of pairs at positions the detector flagged against those it trusted, by group; and labels in the
other controls (central Europe, UK and Ireland), where aircraft carried false positions after spoofing further east
are known from `spoofing.md`.

If a mark fails, the label is not shown and this file says so; the rule is not retuned on these days.

## Results (17 Dec 2026)

The twelve days were rerun from their caches at v0.6.2 (every summary reads version 0.6.2). Before the full run the
tool was run on one day (20 Feb 2024) to check that it worked; its numbers were not read. Totals are summed over the
twelve days; an episode or aircraft seen in two region groups counts in each.

### Pass marks

| # | Check | Result | Mark | Verdict |
|---|---|---|---|---|
| M1 | Chance floor in the far controls | 14 of 529 aircraft-hours (2.6%): `us_east` 5 of 180, `us_west` 8 of 288, `australia` 1 of 46, `canada` 0 of 15 | 2% or less | **Fail** |
| M2 | Testable active episodes in the spoofing groups confirmed by rule E | 171 of 240 (71.3%). The single-pair rule of `spoofing.md` would confirm 218 of 240 (90.8%) | 75% or more | **Fail** |
| M3 | Testable region-days in the spoofing groups confirmed | 28 of 37 (75.7%) | 75% or more | Pass |
| M4 | Confirmed region-days in the far controls | 0 | 1 or fewer | Pass |

**Two of four marks failed, so the MLAT-confirmed label is not shown on the spoofing rows, the map or the feed.** The
rule was not retuned on these days. The existing `mlat` indicator stays as it was: a check on the detector, reported
in `spoofing.md`, not a label.

What the failures say: where no spoofing was found, in the US, Canada and Australia, MLAT and ADS-B still disagree
often enough that two disagreeing pairs and a majority fire on about one aircraft-hour in 40 (M1); and the same rule
misses too many of the spoofing episodes MLAT can see (M2). Of the 69 testable episodes in the spoofing groups that it
didn't confirm, 50 had a single MLAT pair, 16 had fewer than two disagreeing pairs and 3 had disagreeing pairs under
half of their pairs.

### Where MLAT can test spoofing (no mark)

| Region group | Active ADS-B episodes | MLAT can test | Region-days with active episodes | Testable rows | Confirmed rows |
|---|---|---|---|---|---|
| Middle East | 819 | 1 | 51 | 0 | 0 |
| Black Sea | 198 | 8 | 38 | 3 | 3 |
| Baltic and W Russia | 1,288 | 231 (18%) | 107 | 34 | 25 |
| South Asia | 187 | 0 | 15 | 0 | 0 |
| Controls (all six) | 26 | 19 | 28 | 5 | 4 |
| Elsewhere (outside the boxes) | not counted | not counted | 225 | 59 | 53 |

The four confirmed control rows are all in central Europe: eastern Belgium (20 Feb 2025 and 20 Jun 2025), northern
Bavaria (20 Feb 2025) and southern Czechia (20 Oct 2025), each confirmed by 2 or 3 aircraft. These fit the false
positions carried west after spoofing further east that `spoofing.md` describes; none is in the far controls.

### How often both positions exist (no mark)

Aircraft (per day) with ADS-B positions in a group, and those with at least one MLAT pair there:

| Region group | Aircraft with ADS-B positions | With an MLAT pair | Share |
|---|---|---|---|
| Baltic and W Russia | 18,613 | 1,276 | 6.9% |
| Middle East | 26,067 | 474 | 1.8% |
| Black Sea | 18,652 | 6 | 0.03% |
| South Asia | 6,660 | 0 | 0% |
| Controls (all six) | 369,027 | 1,125 | 0.3% |
| Elsewhere | 418,095 | 2,469 | 0.6% |

### Disagreeing pairs at flagged and trusted positions (no mark)

| Region group | Pairs at positions the detector flagged | Disagreeing | Pairs at trusted positions | Disagreeing |
|---|---|---|---|---|
| Baltic and W Russia | 2,182 | 1,965 (90.1%) | 7,237 | 1,692 (23.4%) |
| Middle East | 20 | 10 (50%) | 1,540 | 163 (10.6%) |
| Black Sea | 1 | 1 | 7 | 0 |
| Controls (all six) | 1,260 | 1,212 (96.2%) | 8,321 | 1,830 (22.0%) |
| Elsewhere | 3,477 | 3,161 (90.9%) | 13,134 | 3,120 (23.8%) |

## Answers

1. **Which feeds expose both positions, on what terms.** Of the public feeds, only the adsb.lol archive can feed a
   published check: it marks each trace point's position source and is ODbL 1.0. airplanes.live, adsb.fi, ADS-B
   Exchange and OpenSky carry MLAT flags too, but their terms keep them out (table above). Within adsb.lol, both
   positions exist for the same aircraft within 30 s for 0.03-6.9% of aircraft, depending on the region.
2. **MLAT over interference areas.** The Baltic and western Russia group is the only one where MLAT tests a useful
   part of the spoofing (18% of active episodes, 34 of 107 region-days). The Black Sea has very little (8 of 198
   episodes), and the Middle East and South Asia have essentially none (1 of 819 and 0 of 187 episodes).
3. **Does the gap separate spoofed from clean aircraft better than the current method?** It separates them: pairs at
   flagged positions disagree 90-96% of the time against 10-24% at trusted ones. But it can't stand in for the current
   method, because it exists for few aircraft and almost none outside Europe, and a stricter rule fit to print as a
   label failed two of its four marks. The trusted pairs that disagree are partly misses (offset tracks over central
   Europe, as in `spoofing.md`) and partly MLAT error.
4. **AvDelphi NAC.** Its legal page forbids redistributing its content without permission, and the accuracy fields it
   maps (NACp, NIC) are the same ones the adsb.lol archive carries, which Noisefloor already reads. It adds nothing that
   can be published.

## Reproducing

```
python tools/spoof_cache_release.py fetch --heldout --dest CACHE          # private release: needs read access
python tools/mlat_check.py rerun 2024-02-20 ... 2025-05-20 --cache CACHE --out OUT
python tools/mlat_check.py score 2024-02-20 ... 2025-05-20 --out OUT      # writes OUT/mlat-check-result.json
```

The day caches and episode files hold aircraft addresses, so they stay private; everything above is aggregates.
