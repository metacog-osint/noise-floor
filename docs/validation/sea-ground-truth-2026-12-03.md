# Sea page: check against independently reported AIS spoofing (3 Dec 2026)

**Detector:** `tools/sea_ais.py`, rules `sea-1.0 (2026-12-02), on ais_detect ais-0.1 (2026-10-24)`, unchanged for this
check. **Captured data:** release `sea-data-2026-12` (file `2026-12-03.sea.json`, last updated 16:01 UTC on 3 Dec
2026). **Reference list:** public posts on X by two open-source analysts who often report AIS anomalies in the Baltic,
[@auonsson](https://x.com/auonsson) and [@giammaiot2](https://x.com/giammaiot2), from 4 Sep to 3 Dec 2026.

## Bottom line

- **The detector could not be scored against these reports: none of them falls inside a captured window.** The Sea
  page's archive starts on 3 Dec 2026 and held two 10-minute windows when this was written (04:14–04:24 and
  15:51–16:01 UTC). Every usable report is older. **Hits: 0. Misses: 0. Events tested: 0 of the 4 usable reports, none of which is ship spoofing.**
- **The reports aren't much of a reference list for ship spoofing.** Of about 100 posts read, 4 name a time, an area and
  what AIS showed, and **none of the 4 is GNSS spoofing of a ship**. They are a ship whose AIS put it in Romanian
  waters (a border question; the point is 26–37 km off the coast, not a false fix), a possibly falsified track (a
  different thing from spoofing), a real manoeuvre and a jamming episode. The other account's posts are image collages
  with no dated, located ship event in the text, so none of them could be used.
- **What the 3 Dec windows show without a reference:** 11 instances. Two sit on the inland circle near 57.67°N
  32.53°E, the spoofing point already documented on Finnish AIS (`ais-baltic.md`). **7 of the 11 rest on a single
  report**, 4 of those at 102.2 kn, the highest speed AIS can encode. Three of those 4 are in waters with no reported
  interference (Vancouver harbour, Southampton Water, Tokyo Bay), and so is a fourth single report at 89 kn in the
  Scheldt estuary. These look like transponder speed errors of the kind the quiet-water baseline found
  (`sea-baseline.md`). They are unverified, but they are the likeliest false positives. The fourth 102.2 kn report is
  in the eastern Gulf of Finland, where interference is routine, so it can't be called either way.
- **Injected targets.** sea-1.0 has no test for fake AIS targets. A fake track with plausible speeds is not flagged at
  all, so it is not miscounted as GNSS spoofing. A burst of fake targets with random positions or the 102.2 kn speed
  code would be counted as GNSS interference, one instance per target.

## Method

1. **Collection.** Posts were read in a signed-in browser through X's search, `from:<account>` with date limits and
   keyword sets (spoof, spoofed, spoofing, AIS, GNSS, GPS, jamming, vessel, ship, tanker, Kaliningrad, Null Island,
   inland, circle, Gulf of Finland), run in date slices because X's search returns only a few weeks per query. About
   100 posts were read in all, about 40 from one account and 60 from the other. Replies and reposts were included when they carried an observation.
2. **What counted as usable.** A post had to name (a) a time or time span, (b) an area, and (c) where AIS showed ships
   against where they were, or carry a screenshot showing it. Posts were then sorted by kind: **GNSS spoofing** (a real
   ship's own receiver reports a false position), **injected or fake AIS** (a target or track that no real ship
   produced), **jamming** (the receiver loses its fix; on AIS this shows as position lost, not as a jump), and **other**
   (real ship behaviour).
3. **Matching.** For each usable event, the Sea page's windows were searched for one that overlapped its time and area.
   An overlapping window with an instance within 100 km of the reported area would count as a hit; an overlapping
   window with ships heard in the area and no instance, as a miss.
4. **Position test without a window.** Where a post or an instance gave coordinates, the point was checked against
   Natural Earth 10 m land minus lakes, the data behind the detector's land test (`sea_ais.Inland`, which shrinks the
   land by 20 km): on land or at sea, and the distance to the shore (given as a range, because a degree of longitude
   is shorter than a degree of latitude).
5. **Not used.** The private Finnish capture of 25–26 Oct 2026 described in `ais-baltic.md` was not available for this
   check. No report fell on those days in any case.

Only short facts are taken from each post; each is cited by its URL. No vessel identity from the posts is carried into
this page or the Sea data.

## Events

Times are UTC.

| # | Post | Posted | Event time | Area | Kind | Reported | In a captured window? | sea-1.0 |
|---|---|---|---|---|---|---|---|---|
| 1 | [auonsson/2110844406219587700](https://x.com/auonsson/status/2110844406219587700) | 15 Oct 2026 21:24 | Between 11 Oct 19:45 and 15 Oct 02:20 (AIS stopped) | North-west Black Sea, off the Danube delta | Other (where a ship went; no false position claimed) | A tanker's AIS put it on the Romanian side of the border, about 45.0065°N 29.9982°E, by OpenStreetMap and ArcGIS | No (archive starts 3 Dec) | Not applicable. The point is at sea, 26–37 km from the nearest Natural Earth coast, so the land test wouldn't flag it, and nothing in the post says the position was false |
| 2 | [auonsson/2115365734629216765](https://x.com/auonsson/status/2115365734629216765), [reply](https://x.com/auonsson/status/2115365738039161086) | 28 Oct 2026 08:51 | From about 12:00 on 27 Oct | South-east Baltic, at Kaliningrad's sea border | Possibly injected or falsified track | A warship's AIS track moving slowly along the border; the author says it may be falsified, though it is not affected by the local spoofing and shows on several services | No | Not flagged by design: a slow, plausible track passes every sea-1.0 test, so it would be neither counted as GNSS interference nor marked as suspect |
| 3 | [auonsson/2119079271272751576](https://x.com/auonsson/status/2119079271272751576) (thread) | 7 Nov 2026 14:47 | From about 06:00 on 7 Nov, 9 hours | Southern Baltic | Other (real manoeuvre) | Two ships of a three-ship convoy out of Kaliningrad looping; Sentinel-1 radar shows the convoy and a fourth ship without AIS | No | Should not be flagged (looping at normal speed); a negative control |
| 4 | [auonsson/2126349133091049967](https://x.com/auonsson/status/2126349133091049967); also [2124641428408049923](https://x.com/auonsson/status/2124641428408049923), [2125974957356147062](https://x.com/auonsson/status/2125974957356147062) | 22–27 Nov 2026 | Weekend of 21–23 Nov | Northern Baltic: Stockholm, Åland | Jamming | Severe GPS jamming over Stockholm (the share of jammed flights at Arlanda went from about 1% to 40–50%); the author places the source at sea, about 59.22°N 20.66°E; Sweden's Transportstyrelsen confirmed the incident | No | Jamming shows as "position lost", which sea-1.0 counts apart from spoofing |

Read but not usable (no time, no place or no ship positions): a slow spoof seen by a lighthouse AIS station along the
Swedish coast "a while back" ([auonsson/2126026201143603680](https://x.com/auonsson/status/2126026201143603680), no
date); a general rate of 5–10% of ships affected in the Kaliningrad sector under jamming
([auonsson/2126411069048619144](https://x.com/auonsson/status/2126411069048619144)); and all of the other account's
posts in the period, for example a "Null Island & Naval AIS" collage of maps
([giammaiot2/2127807546144522515](https://x.com/giammaiot2/status/2127807546144522515), 1 Dec 2026), which names no
date or place for a ship event.

## What the captured windows hold

Instances in `2026-12-03.sea.json`, with no reference event to match them against:

| Window (UTC) | Ships heard | Instances | Where shown (rounded) | Reports | Top SOG (kn) | Reading |
|---|---|---|---|---|---|---|
| 3 Dec 04:14–04:24 | 20,160 | 10 | 57.67°N 32.53°E (inland Russia, 26–49 km from any shore), 2 ships | 37, 43 | 81 | The documented inland circle; spoofed the whole window, so no trusted position |
| | | | 60.44°N 27.98°E (eastern Gulf of Finland) | 60 | 102.2 | One ship at the speed code all window; same pattern as the tug in `ais-baltic.md` |
| | | | 54.09°N 38.24°E and 54.10°N 38.23°E (inland Russia, south of Moscow, 131 km or more from any shore) | 3, 1 | 76–79 | Unexplained; one feed (aisstream), no trusted position |
| | | | 59.87°N 30.34°E (St Petersburg) | 1 | 79 | Single report |
| | | | 49.29°N 123.10°W (Vancouver), 50.92°N 1.40°W (Southampton), 35.40°N 139.65°E (Tokyo Bay) | 1 each | 102.2 | Single report at the speed code, quiet waters: likely false positives |
| | | | 51.44°N 3.59°E (Scheldt estuary) | 1 | 89 | Single report, quiet waters: likely false positive |
| 3 Dec 15:51–16:01 | 9,582 | 1 | 60.49°N 27.86°E (eastern Gulf of Finland) | 1 | 102.2 | Single report at the speed code |

## Recommended changes (not made here)

1. **Keep a reference list going forward, and score it once windows overlap.** Two windows can't test anything. The
   hourly capture should be checked for missed runs (3 Dec had two windows, not 24). Re-run this check in January
   against reports made after 3 Dec, using any open source that gives a time, an area and positions, not only these
   two accounts.
2. **Don't count a lone report at the speed code as interference.** 4 of 11 instances on 3 Dec were one report at
   102.2 kn with no position jump. Proposed: a ship needs at least 2 flagged reports, or a position jump or deep-inland
   position, before a 102.2 kn speed makes it an instance. Test it against the quiet-water baseline (the 6 hits there
   at 80–99 kn) and against the Finnish tug case, which must stay an instance (60 reports).
3. **Add the injected-target screen (sea-method-plan S5) with a burst count.** Report, per cell and window, the ships
   first heard with no earlier track, against that cell's usual number. Add a test where 20 targets appear at once
   with random positions and the 102.2 kn code: they must not become 20 GNSS-interference instances without a flag
   saying the group is uncorroborated.
4. **Near-border and near-coast positions are out of reach by design.** Two of the 3 Dec single reports fall on land
   less than 20 km from the shore (St Petersburg, 7–14 km; Southampton, 2–3 km); they were flagged only by speed.
   Positions less than 20 km inland are never flagged by the land test, so a receiver spoofed to a nearby port or across a border
   shows only through speed or jump tests. Keep this as a stated limit on the page rather than lowering the 20 km
   margin, which would flag ships in harbours and estuaries.
5. **Add a looping-convoy negative control** to the synthetic tests (event 3): ships turning in circles at 10 to 15 kn
   for hours, heading following course, must give no instance.
