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
