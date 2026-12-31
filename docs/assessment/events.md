# Events and grading (v1.1)

**Date:** 27 Oct 2026 (v1.1; v1.0: 26 Oct; v0.2: 24 Oct; v0.1: 23 Oct) · **Status:** rules frozen as v1.0 on 26 Oct 2026 (the five open choices approved with the recommended defaults); v1.1 (27 Oct, approved) adds EASA's FIR tables as a D1 source and changes nothing else; the rules are stated choices, not yet validated against held-out cases · **Public output:** monthly counts by grade only (`site/data/events-monthly.json`, Validation page); the register is never published · **Code:** `tools/events.py` · **Tests:** `tests/test_events.py` · **Register:** `data/events/register.sqlite` (gitignored)

## Bottom line

> **v1.1, 27 Oct 2026: EASA's FIR tables drive D1.** Same 388 days and 160,147 events as v1.0; only notice-related
> grades change. **1,322 effect events are now `deliberate_suspected`** (v1.0: 0): EASA's 7-day table listed spoofing
> in the event's FIR that week (FIRs approximated by country outlines). 969 of them have worse-than-93 m loss
> (291 both measures), 62 are 10 m-only. They fall in the 13 weeks that have an EASA table, so
> monthly counts follow table availability (none in Jan, Jul, Aug or Sep 2026). In 389 of them no covering
> listing had EASA's reported mark, so the listing may rest on ADS-B data alone. "Partially corroborated" rises from
> 1,538 to 4,716, because an attached EASA listing counts as a notice under rule S2. Details: "Results, v1.1" below.

> **v1.0, 26 Oct 2026: rules frozen.** Rebuilt register: 388 days (1 Oct 2025 – 25 Oct 2026), 964,600 observations,
> **160,147 events** (159,317 EFFECT, 756 WARNING, 74 NATURAL). 8,632 events reach "Multiple sources", 1,538
> "Partially corroborated" (480 of them through the two official Baltic notices). Verdicts of the EFFECT events: 157,721 open, 905 benign_natural (N2 818, N1 87, N3 0),
> **691 planned**, **0 deliberate_suspected** (no official jamming notice is on file). The FL250 radius is the change
> that shows: over the same days as v0.2 (to 22 Oct), planned effect events fall from 908 to 685 (−25%) and lone test
> notices rise from 644 to 753. Monthly counts by grade are public (Trends page); the register stays private.
> Details: "Results, v1.0" below.

> **Update, 24 Oct 2026 (evening): a full year of CYGNSS.** CYGNSS now covers all 383 days with aircraft data. Two rule fixes came with it: (1) a CYGNSS cell may attach to one event but never bridge two events that hold time-resolved observations (before this, chains of CYGNSS cells merged separate aircraft events); (2) rule P1 is decided on the time-resolved effects alone, with CYGNSS cells riding along. Register: 963,819 observations, 159,585 events, **8,632 "Multiple sources"** (499–863 a month, every month), 908 planned effect events, none resting on CYGNSS alone.
>
> **Update, 24 Oct 2026 (later the same night).** CYGNSS now covers 33 days: the six below, 21 held-out days chosen by date rule, and 6 FAA-test days (`docs/validation/cygnss.md`, sections 8–9). The CYGNSS held-out check of rule S3 held (93 m observations near a raised field 58.4% against 20.6% for random land). Rebuilt register: 169,927 observations, 61,080 events, **587 "Multiple sources"** (98 on the six days below, 311 on the held-out days, 178 on the FAA days), none in a control box. Rule P1 now needs at least one time-resolved (non-CYGNSS) effect inside the test window: CYGNSS cells are timed only to the day, and before this fix 15 CYGNSS-only events were marked `planned`. The numbers below are from the six-day build.

Every input item becomes an **observation**. Observations on the same UTC day fuse into **events**. Each event is graded on five independent fields, and every grade is stored with the rule that set it and the observations behind it.

The run covers 385 days (1 Oct 2025 – 22 Oct 2026, UTC): 94,651 observations fused into 52,260 events.

- **A second independent sensor family now feeds the lane.** CYGNSS noise-floor cells (`docs/validation/cygnss.md`) exist for six days.
  - On those days, 98 events reach "Multiple sources": ADS-B 93 m loss and a raised CYGNSS noise floor agree in place on the same day.
  - The rule is stricter than "both families in one event", because a single raised CYGNSS cell within 300 km is common by chance (see the chance rates below).
  - No such event sits in a quiet control area, and none rests on a CYGNSS cell with fewer than 20 DDMs.
- **Announced FAA GPS tests come out `planned`** when every effect in the event falls inside a test window and radius. 886 effect events qualify, and the rule reproduces all 1,283 test tags on the public map's event files.
- **Storm days get NATURAL events.** 10 m-only effects at storm time, poleward of a latitude gate or inside a storm-flagged SBAS area, come out `benign_natural`. Worse-than-93 m effects on storm days stay `open` and are never called deliberate.
- **The persistent hotspots are EFFECT · open on almost every day.** They are single-source except where CYGNSS covers them on its six days. The Baltic is out of CYGNSS reach.

**What this version can't do yet:**

- `deliberate_suspected` rests on EASA's FIR tables only (v1.1): a FIR and a week, for 13 weeks of the year. No curated
  notice reporting jamming or spoofing is on file. NGA's broadcast-warning feed has been frozen since 10 May 2024, and the
  official Baltic notices say "interference", which corroborates but doesn't set D1.
- No localization method feeds the lane, so `localization_error_km` is null everywhere.
- CYGNSS exists for six days only, and it agrees with ADS-B in time only to the day.

## v1.2 candidate: orbital GNSS receivers as a sensor family (pre-registration, 31 Oct 2026)

Written and committed before any comparison below was run. A request on 31 Oct 2026 asked for Sentinel-6A and COSMIC-2 to be
added as corroborating sources, once pre-registered and checked.

**What would change.** A new sensor family, `orbit_rx` (GNSS receivers on satellites: Sentinel-6A, COSMIC-2). It would
count in rule S3 next to `adsb` and `cygnss`:
- it is independent of both. It measures the satellites' own received signal, not aircraft position quality, and not
  reflected-signal noise;
- the two satellites sit in one family, because they measure the same kind of thing;
- an ADS-B observation on the 93 m measure agrees with `orbit_rx` when one of its res-2 regions scores at or above
  that sensor's validated threshold on the same UTC day. The thresholds are T = 0.2409 for Sentinel-6A
  (`s6_rfi`, 3,800 km) and T = 0.23 for COSMIC-2 (`cosmic2_rfi`, 2,500 km, fore/aft split), from
  `docs/validation/space-receivers.md`.

**Why two checks, not one.**
- Both sensors' scores are smooth over thousands of kilometres, and they rate known jamming regions raised on most
  days.
- A place check alone (observations against random points) could pass just because jamming regions are jamming
  regions.
- So a second check asks whether the score rises on the days the aircraft see trouble, within the same region.

**Days.** The 21 held-out days of `docs/validation/space-receivers.md` §3: every 19th day from 1 Oct 2025. The
thresholds were set on six other days. Every one of the 21 has a Sentinel-6A grid and a COSMIC-2 grid.

**Observations.**
- From the register built 27 Oct 2026 (v1.1): ADS-B observations (`family='adsb'`) with a measure and cells.
- 93 m = measure `gross`; 10 m = measure `capable`.
- An observation's orbital value is the largest score among its res-2 cells in that sensor's grid for the day, or
  none if no cell is scored.
- Each sensor is judged only within its reach: |latitude| ≤ 66° for Sentinel-6A and ≤ 45° for COSMIC-2. The same
  limit applies to the random points.

**Random points.**
- 400 a day, uniform by area within the sensor's latitude limit, kept on land by the raw 0.25° mask.
- The seed is the date as an integer: `cygnss_checks.random_points` with `band` set to the limit.
- Each is scored at its own res-2 cell.

**Checks, per sensor.**

| # | Check | Holds if | Fails if |
|---|---|---|---|
| O1 | Place: share of 93 m observations raised against the share of random land points raised (pooled over the 21 days) | ratio ≥ 2, and the Wilson 95% intervals don't overlap | ratio < 1.5 |
| O2 | Time, within a region (below) | ≥ 60% of regions positive, and a one-sided sign test p < 0.01 | ≤ 50% positive |

**O2 in detail.**
- A region is the res-2 cell of a 93 m observation's centroid.
- Regions are kept if they have 93 m observations on at least 2 and at most 18 of the 21 days, and a score on every
  one of the 21 days.
- For each kept region: the mean score on its observation days minus the mean score on its other days.

Between the marks the result is "weakened". Also reported, without marks:
- the 10 m observations' raised share;
- per-day shares;
- the median O2 difference.

**Decision, fixed now.**
- A sensor joins `orbit_rx` in rule S3 only if **both** O1 and O2 hold for it.
- If O1 holds and O2 doesn't, the sensor doesn't change support; it may be recorded as context only.
- If neither sensor qualifies, v1.2 doesn't happen and the rules stay at v1.1.

### Result (run 31 Oct 2026, `tools/orbit_checks.py` as committed in b95fcda): neither sensor joins; rules stay v1.1

Both sensors had grids on all 21 days. Pooled over the days:

| Sensor | 93 m observations raised | 10 m observations raised | Random land points raised | O1 | O2 | Joins `orbit_rx` |
|---|---|---|---|---|---|---|
| Sentinel-6A (\|lat\| ≤ 66°) | 972 of 2,530 = **38.4%** (36.5–40.3) | 153 of 1,706 = 9.0% | 1,252 of 8,400 = **14.9%** (14.2–15.7) | **holds** (ratio 2.58) | **weakened**: 134 of 224 regions positive (59.8%, mark 60%), sign test p = 0.002, median difference +0.006 | **no** |
| COSMIC-2 (\|lat\| ≤ 45°) | 714 of 1,813 = **39.4%** (37.2–41.7) | 72 of 1,055 = 6.8% | 1,573 of 8,394 = **18.7%** (17.9–19.6) | **holds** (ratio 2.10) | **fails**: 79 of 171 regions positive (46.2%), sign test p = 0.86, median difference −0.001 | **no** |

(Wilson 95% intervals in brackets.)

**What this shows.**
- Both orbital receivers are raised far more often under aircraft-observed 93 m interference than over random land
  points: they place the jamming regions.
- Within a region, they don't rise on the days the aircraft see trouble:
  - Sentinel-6A falls just short of the mark (59.8% of regions against 60%), though its sign test is significant.
  - COSMIC-2 shows nothing.
- So a raised orbital cell says "this is a region where interference happens", not "it happened here today". Counted
  in rule S3, it would mostly re-state the region rather than corroborate a particular event.
- This matches Sentinel-6A's own validation, where it rated the Gulf raised all year (`docs/validation/space-receivers.md`
  §5.1).
- 10 m observations are raised less often than random land points (9.0% and 6.8%). They sit mostly outside jamming
  regions, as the natural rules expect.

**Decision, as pre-registered.** No sensor joins `orbit_rx`; v1.2 doesn't happen, and the grading stays at v1.1. Both
layers stay on the map as region-scale context. Recording O1-only sensors as event context (allowed above) isn't done
now.

## v1.1: EASA's FIR tables drive D1 (27 Oct 2026)

The change was approved on 26 Oct 2026 ("EASA spoofing marks setting deliberate_suspected"). Every other rule is as frozen
in v1.0.

**The source.** EASA's page "GNSS outages and alterations" lists the FIRs "mainly affected" by GNSS jamming and spoofing in
two tables, the last 7 days and the last 30 days, each dated, with a spoofing mark and a reported mark per FIR and the
line "src: ads-b data and reports". EASA allows reproduction with the source acknowledged (copyright notice, read
27 Oct 2026). It doesn't define the two marks further, so what each mark rests on is **unverified**. One pattern fits
"reported" meaning reports from operators: Russian and Belarusian FIRs, closed to EU operators, carry the spoofing mark
but never the reported mark.

**History.** EASA shows only its current tables, and updates them irregularly (on 26 Oct 2026 the tables were still
dated 14 Oct). Copies are kept daily from 26 Oct 2026 (`tools/notice_capture.py`). For the time before that,
`tools/easa_history.py` read the Internet Archive's copies of the page: 16 copies with tables between Sep 2025 and Oct
2026, giving 7-day tables dated 3, 17 and 24 Sep, 5 and 12 Nov, 10 Dec 2025, 11 and 27 Feb, 4 and 25 Mar, 1, 15 and
22 Apr, 3 Jun, 7 and 14 Oct 2026. Thirteen of them fall inside the register (from 1 Oct 2025), covering 89 of its 388
days (the windows to 27 Feb and 4 Mar overlap by two days). The other weeks have no EASA table and D1 can't fire from EASA there.

**Place.** ICAO's FIR boundaries aren't free to reuse, so each FIR stands in as the land outline of the country it covers
(Natural Earth 1:50m, public domain, simplified to about 3 km; `tools/fir_approx.py`). An outline applies only when
EASA marks **every** FIR listed for it: Turkey needs both Ankara and Istanbul, Pakistan both Lahore and Karachi.
Countries with many FIRs (Russia, India, Ukraine) are left out, except Kaliningrad, whose FIR is the exclave's own
outline. 27 areas are defined; Cyprus is the whole island (Nicosia FIR), Israel includes the Palestinian territories
(Tel Aviv FIR).

**Rule.** Each 7-day table dated D becomes, for each area whose FIRs all carry the spoofing mark, one notice of class
*jamming* (jamming or spoofing reported), in force from D−6 00:00 UTC to D 23:59 UTC, placed with the area's outline.
It then works like any official notice: rule `covers` attaches it to events with an effect observation whose centroid
or one of its res-2 cell centres lies inside the outline that week, and D1 needs a time-resolved effect it covers.
Planned and natural verdicts still outrank it. The 30-day tables aren't used (a month is too coarse). The notice
records whether every FIR also had the reported mark, and the verdict's reason names EASA and its scale.

**Why spoofing.** Spoofing is deliberate by nature (counterfeit signals), and EASA's page defines jamming as intentional
too. A spoofing mark is therefore evidence that someone was interfering deliberately in that FIR that week. It isn't
evidence that a particular event was deliberate. D1 reads it the way it reads a notice: the listing, not our data, is
the evidence of intent, at the listing's scale.

**What this gets wrong (stated, not corrected).**

- **Coarse:** a FIR and a week, against events placed to a region and timed to the minute.
- **Not fully independent:** EASA's table draws on ADS-B data, possibly from the same kind of feeds as ours. Where the
  reported mark is absent, the listing may rest on ADS-B data alone.
- **Land only:** FIRs reach over the sea (the Baltic FIRs, Nicosia, Cairo, Jeddah, Ankara's Black Sea part); the
  outlines don't. Events over open sea are mostly missed; the res-2 cell centres reach some way offshore.
- **Borders:** a FIR boundary isn't always the border, and a res-2 cell centre inside an outline can belong to an event
  just across the border.
- **The week:** "in the last 7 days on D" is read as D−6 to D. If EASA means the 7 days before D, every window is one
  day late at both ends.

## v1.0: what was frozen (26 Oct 2026)

Five choices were open in v0.2. The recommended default for each was approved on 26 Oct 2026. None of them is validated;
each is a stated choice that a held-out test can later confirm or replace.

1. **Announced-test radius: FL250.** Rule P1 now uses the FL250 ring, the one the public map draws, instead of the widest
   (FL400) ring. An advisory with no FL250 ring (the area-type notices) uses its widest. The FL400 ring reaches about
   1,200 km for some ranges, so `planned` could excuse effects far from the range; the tighter ring excuses only effects
   well inside the footprint and leaves the rest `open`. The site's own test tags on the map's events panel still use the
   widest ring: a tag there means "consistent with an announced test", not a verdict.
2. **Ionospheric scintillation: rule N3.** A located 10 m-only effect is `benign_natural` when ESA's scintillation nowcast
   shows ICAO-moderate scintillation or worse (S4 ≥ 0.5 or sigma-phi ≥ 0.4 rad) in a cell within 300 km of it, in an hour
   from 1 h before it starts to 1 h after it ends. Unlike N1 and N2 it doesn't need a storm: post-sunset equatorial
   scintillation happens at any Kp. Worse-than-93 m loss is never excused. The nowcast is archived from
   21 Oct 2026 (ESA keeps only the current hour), and the archive has gaps, because GitHub runs the twice-hourly capture
   late: it held about one hour in five to 26 Oct, 64% of hours from 21 Oct to 28 Dec, and 72% from 1 to 27 Dec
   (counted 28 Dec 2026). No archived hour to 26 Oct reached moderate anywhere (highest S4 0.18, highest
   sigma-phi 0.19 rad), so N3 hasn't fired yet.
3. **Announced test = partially corroborated, with the FAA test ID as the candidate.** As in v0.2 (rules S2 and A1); now
   frozen.
4. **Official notices drive `deliberate_suspected` (rule D1); NOTAMs later.** The plan was NGA MSI first. Checked live on
   26 Oct 2026, NGA's broadcast-warning API serves the same 386 in-force warnings it served on 22 Oct, the newest issued
   10 May 2024, and its own latest-warning endpoint gives the same date; the only GNSS notice among them is a standing 2021
   "GPS unreliable in vicinity Malta". It can't feed D1. D1 therefore reads a curated file of official notices,
   `data/declared/notices.json`, kept the way the sun-outage reports file is: each entry is one official notice (NGA,
   a NAVAREA coordinator, a NOTAM) with its link, validity and text, and its issuer must be in the source registry first.
   Two official notices are on file from 26 Oct 2026: BALTIC SEA NAV WARN 030/26 (from 12 Oct 2026) and the joint
   Estonia–Finland Gulf of Finland warning (from 17 Jun 2025). Both say "interference", not jamming, so they corroborate
   (S2) and D1 hasn't fired; the sources checked are in `docs/research/2026-10-26-official-gnss-notices.md`. EASA's weekly
   FIR table, which marks spoofing by area, is the open candidate for D1 (open decision). The watch collector now
   reports NGA as an error while its feed stays frozen.
5. **The 600 km event cap and the 3-hex level threshold stay**, flagged as unvalidated. **Publication:** monthly counts by
   grade (`python tools/events.py publish`), never the register.

**How a notice is read (v1.0).**

- **Class**, from its wording. *jamming*: a GNSS word (GPS, GNSS, GLONASS, Galileo, BeiDou) with jamming or spoofing
  wording; it can set D1. *interference*: a GNSS word with "interference", "unreliable", "unavailable", "degraded",
  "disrupted" or "outage"; it counts as corroboration (S2) but never sets D1, because interference can be unintentional.
  *test*: any test, exercise or trial wording; it makes no observation (FAA SPANS stays the planned-test source).
  Test wording wins over the rest.
- **Place**, from the positions in its text (NAVAREA style, `35-53N 014-27E` or `59-30-15N 024-10-00E`) and a stated
  radius (`WITHIN 25 NM OF`); positions, radius and class can also be given in the entry. Three or more points make a
  polygon. One or two points with no stated radius get 100 km (unvalidated). A notice without positions makes no
  observation.
- **Time**: its whole validity, clipped to the UTC day. Daily windows written in the text aren't read: coarse.
- **Matching** (rule `covers`): the effect observation's centroid or one of its res-2 cell centres lies inside the
  polygon, or within the radius of a notice point, while the notice is in force. Notices attach to events like
  announced tests, but an unmatched notice makes no event of its own (a standing notice would repeat every day).
- **D1 needs a time-resolved effect** (aircraft, not only CYGNSS cells, which are timed to the day) covered by a
  jamming-class notice. Planned and natural verdicts outrank D1; the notice check then records `outranked_by`.

## The model

The model is the event model and five-field grading adopted in the merged plan (`docs/DESIGN.md`, "Merged plan"). The five fields are independent. They are not a ladder: a `planned` verdict isn't "above" `open`, and a localized event can still be single-source.

| Field | Values | Meaning |
|---|---|---|
| `signal_type` | EFFECT · WARNING · NATURAL | Something measurably degraded · an official notice · a space-weather alert to rule out first |
| `support` | Single-source, unverified · Partially corroborated · Multiple sources | SOP terms. "Multiple sources" needs two or more **independent** sensors agreeing in time and space |
| `localization_error_km` | null or km | Null until a fix exists |
| `attribution_status` | none · candidate · attributed | "Attributed" also needs no surviving benign explanation |
| `verdict` | open · benign_natural · planned · deliberate_suspected | The result of the exclusion checks |

**Grades describe evidence strength. They never name perpetrators.** An EFFECT is never called jamming without a WARNING-level or operator/government corroborant. Support is not a verdict: two sensors agreeing makes an event better supported, not deliberate.

## Observations

| Kind | Signal | Family | What it is | Time resolution | Input |
|---|---|---|---|---|---|
| `adsb_anomaly` | EFFECT | adsb | An anomaly event from `pipeline/pnt_analysis.py`: region-hours above their own 14-day baseline, on the 93 m (gross) or 10 m (capable) measure | hour | The site's daily event file (`site/data/events/<day>.json`, committed or fetched from the live site) |
| `adsb_burst` | EFFECT | adsb | A minute-level burst event (aircraft with a gross-bad report above the region's level) | minute | same |
| `adsb_level` | EFFECT | adsb | **Level check:** an H3 res-2 region with 3 or more res-4 hexes at the map's jamming scale for the day (5 or more aircraft, hex score of 10 or more) | day | per-hex daily table (`<day>.parquet` from the data releases) |
| `adsb_sbas` | EFFECT | adsb | An SBAS service flag run: an area-wide 10 m loss in an SBAS service area | hour | `site/data/events/<day>.json` |
| `cygnss_noise` | EFFECT | cygnss | **New in v0.2:** an H3 res-3 cell with 20 or more DDMs and a median noise-floor excess of 1 dB or more. Both thresholds were fixed by the CYGNSS lane before its validation | day | `data/cygnss/grid/<day>.r3.parquet` (`tools/cygnss_rfi.py`) |
| `cygnss_dropout` | EFFECT | cygnss | **New in v0.2:** a res-3 cell where half or more of the expected samples are missing (by sub-satellite point) | day | same |
| `faa_test` | WARNING | faa | An announced GPS test from an FAA SPANS flight advisory: one observation per test per UTC day, with that day's windows | minute | `data/declared/faa_gps_tests.json` |
| `kp_storm` | NATURAL | gfz_kp | A run of 3-hour GFZ Kp intervals of 5 or more (NOAA G1 or stronger) touching the day | 3 hours | GFZ Kp |

**Why the level check.** The anomaly and burst checks compare each region with its own recent past, so interference that is there every day sets its own baseline and drops out. The level check doesn't use a baseline. It uses the same hex score and thresholds as the public map: 100 × max(bad − 1, 0) / aircraft, live counts, 5 or more aircraft.

**Independence.**

- **adsb:** all four ADS-B kinds come from one aggregator (adsb.lol) through one processor. They are one sensor family, however many measures agree.
- **cygnss:** an independent sensor family. It measures RF power arriving at a receiver in orbit, from a different instrument, platform and operator.
- **faa:** advisories are declared notices, not sensors.
- **gfz_kp:** a context index used by the exclusion checks. It never counts toward support.
- **CYGNSS dropouts** are recorded but never count toward support. They are placed by the spacecraft's position, not the antenna beam, and their cause is unconfirmed (the lane's most likely explanation is the spacecraft losing its own GPS fix). Dropout cells can also hold fewer than 20 DDMs.

## Fusion rule

Events are bounded by the UTC day, because every input is processed per UTC day. Sensor observations fuse; notices attach.

1. **Cell-located observations** (anomalies, bursts, level regions):
   - Two observations link when a cell of one is the same as, or adjacent to, a cell of the other (H3 grid distance ≤ 1 at resolution 2).
   - Their time spans must also overlap or be at most 60 minutes apart. For hourly observations that means overlapping or adjacent hours.
2. **CYGNSS noise cells link by distance, not adjacency.**
   - A raised cell links to another located observation when its centre lies within **300 km** of that observation's centroid or one of its res-2 cell centres, on the same UTC day.
   - **Why distance:** CYGNSS location error comes from the antenna beam, which is a few hundred km wide on the ground, not from the grid. Res-2 adjacency reaches anywhere from 0 to about 500 km depending on where two points fall in their cells. A fixed distance states the tolerance directly and the same way everywhere.
   - **Why 300 km:** about half a beam plus a res-3 cell. That is tighter than the ADS-B footprint of a ground emitter (about 440 km at FL350), so the rule errs toward not linking.
   - The CYGNSS grid is daily, so agreement in time is only "the same UTC day".
3. **CYGNSS dropouts** fuse only with other dropouts (centres within 300 km), never with other kinds. Their position is the spacecraft's, and the source can be anywhere in view of it.
4. **Distance cap.** Links are taken closest first. Two groups merge only if every pair of member centroids stays within **600 km**.
   - Without the cap, whole-day level regions chain across adjacent cells. On 10 Mar 2026 that fused the Baltic, the Black Sea and the eastern Mediterranean into a single 51-region event.
   - 600 km is a little over the radio horizon from a ground emitter to an aircraft at FL350 (about 440 km). It is a clustering guard, not a physical limit.
   - It was set after looking at one case, 22 Sep 2026, where 900 km merged the Bay Area bursts with bursts about 630 km away. Treat it as tunable (`build --max-km`).
5. **SBAS runs** link when they are in the same service area and at most 60 minutes apart. They never fuse with located observations, because they describe a whole service area.
6. **Announced tests** never fuse anything. Each test attaches to every event that holds a located EFFECT observation consistent with it (see rule P1). With none, the test becomes its own WARNING event.
7. **Kp storms** are planetary, not local, so they are never linked. Each run is its own NATURAL event and enters other events only through the space-weather check, where it is recorded as context.

**Episodes (persistence).** An episode is a run of days on which one res-2 region is at jamming scale all day (it has a level observation). One missing day is allowed, which covers flicker at the threshold and a day missing or partial at the source.

- Each event with a level observation takes the episode of its longest-running region so far. `episode_index` is how many level days the run has reached on the event's day.
- Episodes are kept per region on purpose. Linking whole events from day to day chained continents together, because 10 m anomalies turn up somewhere nearby on most days. Linking only jamming-scale events, with the 600 km cap, broke the obvious long-running hotspots into short pieces.

## Grading rules

Each grade is stored as (value, rule, reason, basis observations). `python tools/events.py show --event <id>` prints them all.

| Field | Rule | Condition | Value |
|---|---|---|---|
| signal_type | T1 | Any EFFECT observation | EFFECT |
| | T2 | No EFFECT, a WARNING observation | WARNING |
| | T3 | NATURAL observations only | NATURAL |
| support | S3 | A pair of counting observations from two independent sensor families **agrees**: they link directly (not through a chain of other members), and for ADS-B with CYGNSS the extra conditions below hold | Multiple sources |
| | S2 | No agreeing pair; sensor evidence plus an independent notice consistent with it in time and place (an attached announced test or official notice) | Partially corroborated |
| | S1 | Anything else: any number of ADS-B measures, CYGNSS alone, both families without an agreeing pair, dropouts only, or a lone notice | Single-source, unverified |
| localization_error_km | L0 | No localization method feeds the lane yet | null |
| attribution_status | A1 | Verdict `planned` by rule P1: the candidate is the announced test, named by its FAA identifier | candidate |
| | A0 | Otherwise | none |
| | (A2) | Would need a fix, a candidate and no surviving benign explanation. Never applies in v1.0 | attributed |
| verdict | P1 | Every time-resolved located EFFECT observation lies inside an announced test window **and** within its FL250 radius (its widest when it has no FL250 ring), measured from the observation's centroid | planned |
| | P2 | The event is an announced test with no effect matched to it | planned |
| | N0 | The event is a Kp storm run | benign_natural |
| | N1 | SBAS-only event with every flagged hour within 3 h of Kp ≥ 5; **or** a 10 m-only located event inside an SBAS area flagged at storm time in the same or an adjacent hour | benign_natural |
| | N2 | A 10 m-only located event during Kp ≥ 5 (within 3 h), poleward of a geomagnetic-latitude gate: \|mlat\| ≥ 50° for Kp 5–6.x, ≥ 40° for Kp 7–7.x, any latitude for Kp ≥ 8 | benign_natural |
| | N3 | A 10 m-only located event with ICAO-moderate scintillation or worse (S4 ≥ 0.5 or sigma-phi ≥ 0.4 rad) in ESA's nowcast within 300 km and 1 h, at any Kp | benign_natural |
| | D1 | An official notice reporting GNSS jamming or spoofing, or (v1.1) an EASA 7-day FIR listing with spoofing, covers a time-resolved EFFECT observation in place and time (rule `covers`), and the planned and natural checks fail | deliberate_suspected |
| | V0 | Otherwise | open |

**S3 for ADS-B with CYGNSS.** All three conditions must hold:

1. The ADS-B observation is on the **93 m measure**: a 93 m anomaly, a burst or a level region. That is the measure the CYGNSS lane was validated against (AUC 0.98 against aircraft-jammed cells).
2. A raised CYGNSS cell links to it (within 300 km, same day).
3. The **CYGNSS field around it is raised**: the median excess of all judged cells (20 or more DDMs) within 300 km of the ADS-B observation is at least 1 dB.

Conditions 1 and 3 come from the chance rates below:

- 10 m observations meet the simpler "any raised cell within 300 km" test exactly as often as random land points do.
- One raised cell in an otherwise quiet neighbourhood is common.

**Precedence.** P1 outranks N1–N3: a notice matched in time and place is more specific than a storm-time heuristic. The natural rules outrank D1, because they apply only to 10 m-only effects and a jamming notice usually covers a wide area for weeks. Every check is still recorded.

**Basis for the NATURAL rules.**

- Storms degrade GNSS accuracy to tens of metres, rarely past 93 m. In the Phase 1.1 storm tests (`docs/validation/phase1.md`, verdicts 9–10), the G2 storm of 18 Oct 2025 and the G4 storm of 12 Nov 2025 moved the 10 m share in the North American northern tier (12.4% and 38.5%) but left the gross share flat (on 12 Nov, 0.03% against a 0.04% baseline). So only 10 m-only effects can be excused by a storm.
- The SBAS storm label uses Kp ≥ 5 within ±3 h, as `pnt_analysis.py` does (verdict 16).
- The latitude gate in N2 is a **heuristic, not validated**:
  - Geomagnetic latitude comes from a centred dipole (pole near 80.8°N, 72.7°W), good to a few degrees.
  - The 50°/40°/any steps follow the equatorward spread of storm effects with Kp. The G4 storm of 12 Nov 2025 flagged the Japanese and Korean SBAS areas, at roughly 21–38° geomagnetic on this dipole.
  - The rule has been checked against only those two storms.
- The Kp rules don't apply to CYGNSS evidence. The noise floor measures RF power, not position accuracy.

**Exclusion checks recorded on every EFFECT event:**

| Check | Results |
|---|---|
| `space_weather` | benign_natural (N1/N2/N3) · storm_partial (storm present, but the event has 93 m loss or CYGNSS evidence, is outside the gate, or is an SBAS flag only partly at storm time) · not_indicated · not_applicable (CYGNSS evidence only) · unknown (no Kp) |
| `planned_test` | planned (P1) · partial (some effects consistent) · not_indicated |
| `receiver_fault` | screened_upstream: the processor drops avionics suspects (peer test) and post-exposure aircraft before anything is counted (`docs/method-card.md`, steps 3–4) |
| `sbas_service` | probable (SBAS flag at quiet Kp: probable service problem) · likely_benign (GAGAN or SouthPAN, where most aircraft don't use the service and the flag fires on most days) |
| `scintillation` | moderate · below_moderate, with the highest S4 and sigma-phi and the hours used. Recorded only when an archived nowcast hour covers the event (rule N3 when it sets the verdict) |
| `notice` | jamming_reported (D1 when it sets the verdict) · interference_reported, with each notice, what it covers and `outranked_by` when a planned or natural rule won |

An `open` event also carries a hint when a benign explanation is plausible but no verdict value fits it: `sbas_service`, `sbas_equipage`, `storm_partial` or `test_partial`; or, from v1.0, `notice_interference` when an official notice reports interference there without jamming or spoofing wording; or, from v1.1, `notice_untimed` when a notice of jamming or spoofing (in practice an EASA listing) covers only CYGNSS cells, which are timed to the day.

## Results, v1.1 (1 Oct 2025 – 25 Oct 2026, built 27 Oct 2026)

Same inputs as v1.0 plus EASA: 210 FIR-week listings from 16 tables (13 inside the register), 1,550
notice observations in all. Events, signal types, P, N and S3 grades are unchanged; only the notice check, support,
verdict and hints move.

| Field | v1.0 | v1.1 |
|---|---|---|
| verdict `deliberate_suspected` (rule D1) | 0 | 1,322 |
| verdict `open` (V0) | 157,721 | 156,399 |
| support: Partially corroborated | 1,538 | 4,716 |
| support: Single-source | 149,977 | 146,799 |
| support: Multiple sources | 8,632 | 8,632 |

**The 1,322 D1 events.**

- By measure: gross (93 m) 969 · both 291 · capable (10 m only) 62. By support:
  Multiple sources 586 · Partially corroborated 736.
- By stand-in area (an event on a border can count in two): Bulgaria 205 · Poland 202 · Romania 191 · Turkey 187 · Saudi Arabia 180 · Sweden 127 · Thailand 127 · Iran 121 · Egypt 87 · Lithuania 68 · Oman 67 · Myanmar 64 · Estonia 45 · UAE 43 · Israel and Palestinian territories 41 · Syria 30 · Belarus 20 · Jordan 19 · Finland 16 · Latvia 15 · Pakistan 11 · Cyprus 10 · Kaliningrad 2 · Georgia 2.
- By month: 2025-10 36 · 2025-11 189 · 2025-12 103 · 2026-02 228 · 2026-03 339 · 2026-04 143 · 2026-05 80 · 2026-06 68 · 2026-10 136. No EASA table survives for Jan, Jul, Aug or Sep 2026, so those months have none.
- EASA's reported mark: at least one covering listing had it for 933 events; none did for 389.
- Kaliningrad is low (2) although EASA marked its FIR with spoofing in 9 of the 16 tables: the exclave's outline
  is small and the persistent Kaliningrad region's centre (55.6°N 20.1°E) lies over the sea, which the outlines don't
  cover. Georgia's FIR was marked in only 2 tables. Turkey counts only where EASA marked both Ankara and Istanbul
  (7 of the 16 tables; Ankara alone 15).

**Where an EASA listing attaches without setting D1.** 2,690 open events carry the new hint `notice_untimed`:
the listing covers only CYGNSS cells, which are timed to the day, and D1 needs a time-resolved effect. 79
stay open with `storm_partial`, and 3 are `benign_natural` (natural rules outrank D1). Open events
with a hint: `storm_partial` 4,645 · `notice_untimed` 2,690 · `sbas_equipage` 649 · `test_partial` 359 · `notice_interference` 352 · `sbas_service` 102.

**Support.** Of the 4,716 "Partially corroborated" events, 3,178 rest on EASA listings alone. An attached
listing counts as a notice under rule S2, unchanged from v1.0. That is weaker than for a curated notice: EASA's table
may draw on ADS-B data, so for aircraft-only events it isn't fully independent. For CYGNSS-only events it is.

## Results, v1.0 (1 Oct 2025 – 25 Oct 2026, built 26 Oct 2026)

388 days, 965,002 observations (853,022 CYGNSS raised cells, 29,759 CYGNSS dropout cells, 57,439 ADS-B anomaly events,
11,431 bursts, 10,530 level regions, 990 SBAS runs, 1,355 announced-test days, 402 notice-days from the two official Baltic
notices, 74 Kp storm runs), fused into 160,147 events. The 22–25 Oct per-hex tables came from the October data release, so those days have the level check too.

| Field | Counts |
|---|---|
| signal_type | EFFECT 159,317 · WARNING 756 · NATURAL 74 |
| support | Single-source 149,977 · Partially corroborated 1,538 · Multiple sources 8,632 |
| attribution_status | none 159,456 · candidate 691 · attributed 0 |
| verdict (all events) | open 157,721 · benign_natural 979 · planned 1,447 · deliberate_suspected 0 |
| verdict rules | V0 157,721 · P2 756 · P1 691 · N2 818 · N1 87 · N0 74 · N3 0 · D1 0 |

**EFFECT events by measure and verdict:**

| Measure | open | benign_natural | planned |
|---|---|---|---|
| gross (93 m) | 22,645 | 0 | 117 |
| both | 4,455 | 0 | 99 |
| capable (10 m only) | 25,665 | 905 | 475 |
| rf (CYGNSS) | 99,511 | 0 | 0 |
| dropout (CYGNSS) | 5,445 | 0 | 0 |

**Open events with a benign hint:** `storm_partial` 4,984 · `sbas_equipage` 649 · `notice_interference` 400 ·
`test_partial` 359 · `sbas_service` 102.

**The two official notices** attach to 480 events (all `interference_reported`, rule D-): they raise those events to
"Partially corroborated" and change no verdict, because neither says jamming or spoofing.

**What v1.0 changed, same days as v0.2 (1 Oct 2025 – 22 Oct 2026):**

| | v0.2 | v1.0 |
|---|---|---|
| Events | 159,585 | 159,688 |
| EFFECT events `planned` (P1) | 908 | 685 |
| Lone announced tests (P2, WARNING events) | 644 | 753 |
| Partially corroborated | 1,352 | 1,052 |
| Open with hint `test_partial` | 432 | 359 |
| EFFECT events `benign_natural` | 901 | 905 |

All of it comes from the FL250 radius: effects between the FL250 and FL400 rings no longer match, so fewer events are
`planned`, more test notices stand alone, and the four effect events that were `planned` only because of the wider ring
now fall to a natural rule. N3 and D1 changed no verdict: the scintillation check ran on 419 events (21–25 Oct, the
hours archived so far), all below moderate, and the two notices on file say "interference". (The same-days table above
is from the build before the notices were added; the notices change only support.)

**Planned-test cross-check.** The site's event files tag 1,292 anomalies and bursts as consistent with an announced
test, using the widest ring; rules P1 and P- match 1,054 with the FL250 ring; 983 have both. The 309 tags the rule
doesn't match lie between the two rings. The 71 matches without a site tag weren't examined.

**Episodes:** 1,391 in 150 regions; 15 last 90 days or more. Five regions are at jamming scale on 383–387 of the 388
days: centres near 55.6°N 20.1°E (Kaliningrad), 44.0°N 27.0°E (the Romania–Bulgaria border region inland of the Black Sea), 41.3°N 41.1°E
(eastern Black Sea coast), 58.8°N 27.6°E (the Estonia–Russia border) and 57.1°N 24.0°E (Riga and its gulf); res-2 regions are about 300 km across, so these are areas, not sites.

## Results: 1 Oct 2025 – 22 Oct 2026 (v0.2, six-day CYGNSS build; kept for the record)

The register was built on 23–24 Oct 2026 from:

- the public daily event files;
- the per-hex daily tables in the data releases;
- the CYGNSS grids for six days;
- the FAA advisory file (updated 22 Oct 2026);
- GFZ Kp (definitive to 30 Sep 2026, preliminary after).

A full build takes about 4 minutes on this PC.

**Observations:**

| Kind | Count |
|---|---|
| Anomaly events | 56,902 |
| Burst events | 11,310 |
| Level regions (region-days) | 10,421 |
| SBAS flag runs | 984 |
| CYGNSS raised cells (six days) | 13,087 |
| CYGNSS dropout cells (six days) | 526 |
| Announced test-days | 1,347 |
| Kp storm runs | 74 |

**Grades, all 52,260 events:**

| Field | Distribution |
|---|---|
| signal_type | EFFECT 51,453 · WARNING 733 · NATURAL 74 |
| support | Single-source, unverified 51,199 · Partially corroborated 963 · Multiple sources 98 |
| localization_error_km | null 52,260 |
| attribution_status | none 51,374 · candidate 886 · attributed 0 |
| verdict | open 49,651 · benign_natural 990 · planned 1,619 · deliberate_suspected 0 |

**EFFECT events by measure:**

| Measure | open | benign_natural | planned |
|---|---|---|---|
| 93 m only (gross) | 18,692 | 0 | 132 |
| both | 5,026 | 0 | 104 |
| 10 m only (capable) | 24,299 | 916 | 650 |
| CYGNSS noise only | 1,554 | 0 | 0 |
| CYGNSS dropouts only | 80 | 0 | 0 |

**Open events with a benign hint:** `storm_partial` 3,348 · `sbas_equipage` 643 · `sbas_service` 102 · `test_partial` 66. The other 45,492 open events have no hint.

**benign_natural by rule:** N2 820, N1 96, N0 74 (the NATURAL events themselves).

**By month (UTC).** CYGNSS days fall in January, February, May and October.

| Month | Events | EFFECT | WARNING | NATURAL | open | benign_natural | planned | Partially corroborated | Multiple sources |
|---|---|---|---|---|---|---|---|---|---|
| 2025-10 | 2,869 | 2,788 | 70 | 11 | 2,686 | 68 | 115 | 54 | 0 |
| 2025-11 | 4,129 | 4,063 | 59 | 7 | 3,907 | 110 | 112 | 59 | 0 |
| 2025-12 | 4,317 | 4,287 | 25 | 5 | 4,210 | 67 | 40 | 19 | 0 |
| 2026-01 | 4,615 | 4,543 | 62 | 10 | 4,317 | 204 | 94 | 36 | 13 |
| 2026-02 | 4,049 | 4,000 | 44 | 5 | 3,874 | 60 | 115 | 78 | 12 |
| 2026-03 | 4,045 | 3,961 | 74 | 10 | 3,722 | 147 | 176 | 113 | 0 |
| 2026-04 | 3,638 | 3,567 | 64 | 7 | 3,357 | 92 | 189 | 133 | 0 |
| 2026-05 | 4,330 | 4,267 | 59 | 4 | 4,163 | 45 | 122 | 67 | 53 |
| 2026-06 | 3,689 | 3,651 | 35 | 3 | 3,561 | 21 | 107 | 77 | 0 |
| 2026-07 | 4,221 | 4,167 | 51 | 3 | 4,060 | 47 | 114 | 67 | 0 |
| 2026-08 | 4,434 | 4,361 | 69 | 4 | 4,218 | 49 | 167 | 102 | 0 |
| 2026-09 | 4,505 | 4,434 | 70 | 1 | 4,319 | 19 | 167 | 102 | 0 |
| 2026-10 (to 22nd) | 3,419 | 3,364 | 51 | 4 | 3,257 | 61 | 101 | 56 | 20 |

`deliberate_suspected` is 0 in every month.

### The second sensor family: CYGNSS on six days

**Multiple sources:** 98 events.

| Day (UTC) | 2 Jan | 24 Feb | 9 May | 10 May | 16 May | 19 Oct |
|---|---|---|---|---|---|---|
| Events at "Multiple sources" | 13 | 12 | 15 | 19 | 19 | 20 |

- Every one rests on ADS-B 93 m evidence: a 93 m anomaly in 84, a level region in 26, a burst in 17 (an event can hold more than one).
- All 98 are `open`. Support isn't a verdict.
- Of the 195 events with 93 m loss inside the CYGNSS band (±38°) on those days, 98 reach "Multiple sources".
- 76 events hold both families without an agreeing pair, and stay "Single-source, unverified" with that reason.
- **Strength varies a lot.** On the ADS-B side, 41 rest on a notable or major 93 m anomaly, a burst or a level region, and 57 on minor 93 m anomalies only (under 10 points of excess). On the CYGNSS side, 67 have a field median of 1.5 dB or more and 31 sit between 1 and 1.5 dB.
  - 38 events are strong on both sides.
  - 28 are thin on both: minor ADS-B and a field of 1–1.5 dB. One example is a +5.9-point anomaly over the Yellow Sea next to cells at +1.05 to +1.28 dB.
  - Read the basis before leaning on any single one.
- 20 events are "Partially corroborated" on those days.

**Where** (event centroids, aggregated):

| Area | Events |
|---|---|
| Gulf, Arabian Peninsula, Red Sea and Egypt (10 inside the CYGNSS lane's Persian Gulf box) | 24 |
| Eastern Mediterranean and Levant | 21 |
| East Asia: Korea, Japan, eastern and southern China, Okinawa | 22 |
| Myanmar, the Andaman Sea and Yunnan | 17 |
| South Asia and the Arabian Sea | 14 |

- The East Asian events need a second look. The CYGNSS lane reads 1–1.5 dB there on most days with clean aircraft cells. Interference reports there are unverified for these days.

**Sanity checks:**

- The smallest DDM count among the CYGNSS cells behind any "Multiple sources" grade is 20. No grade rests on a dropout cell.
- **Quiet controls:** the CYGNSS lane's five control boxes (central Pacific, South Atlantic, Brazil, Australia and southern Africa interiors) produced no "Multiple sources" event, and no such event has any member inside them.
  - The controls did hold 98 raised CYGNSS cells over the six days (47 central Pacific, 50 Australian interior, 1 southern Africa). With no ADS-B effect beside them, they are CYGNSS-only, single-source events.
- **Persistent hotspots with CYGNSS:** 26 of the 4,197 events that hold a level region reach "Multiple sources". 6 are in the eastern Mediterranean and Levant, 10 in the Iraq–Iran–Gulf area and 10 elsewhere in the band. The Baltic and Black Sea hotspots stay single-source: CYGNSS doesn't reach them.

**Chance rates.** How often would the test fire for points with no particular link to CYGNSS? Pooled over the six days, within 300 km:

| Points | Any raised CYGNSS cell | Median of judged cells ≥ 1 dB |
|---|---|---|
| ADS-B 93 m observations in the band (386) | 81% | 64% |
| ADS-B 10 m observations in the band (243) | 40% | 24% |
| Random land cells in the band (2,400) | 40% | 22% |
| Random cells, land and sea (2,400) | 26% | 8% |

- 10 m observations sit at the random-land rate, so they are left out of S3.
- For 93 m observations, the field-median condition separates better than "any raised cell" (64% against 22%, not 81% against 40%).
- The random-land rate includes the real interference regions, so it overstates pure coincidence. Even so, it shows that the CYGNSS condition alone is not strong evidence; the ADS-B side has to carry its own weight.

**A side lead, unverified.**

- On 9–10 May, raised CYGNSS cells (+1.0 to +2.4 dB) sat over southern New Mexico and West Texas. On 10 May they fused with a 10 m anomaly in south-western Kansas. That anomaly was `planned` before CYGNSS joined, so one planned event became partial (887 → 886).
- The only announced test in reach is Pinon Canyon, CO, 440–650 km from those cells.
- The cells sit at the northern edge of the CYGNSS lane's own "northern Mexico, 9–10 May" lead. No White Sands test is announced for those days in the FAA file.

### Known-case checks

**1. Announced tests come out `planned`.**

- Of 1,347 announced test-days, 614 matched an effect. The other 733 are WARNING events (planned, rule P2) with no effect seen.
- 886 effect events are `planned` by rule P1. Each carries its test as the `candidate` and is graded "Partially corroborated".
- Cross-check against the map's own test tags (`tools/site_days.py`): every one of the 1,283 tagged anomalies and bursts is matched.
  - The rule also matches 80 more. All of them are on the 20 validated days, whose committed event files carry no test tags, because tagging happens at deploy.
- Most planned effect events are at White Sands Missile Range (252), Fort Polk (93, under two spellings) and Fort Irwin (47).

**22 Sep 2026, the validated Bay Area case** (Phase 1.2):

- The 18:00–18:08Z burst is `open`. It came before the Point Mugu Sea Range test window.
- The 19:52–20:12Z burst is `planned`, with candidate PMSRCA GPS 26-03 REV 2 (window 18:30–20:29Z, 294 km from the test centre). That is what the validation found.
- The same day shows the generous-radius limit. Bursts around Phoenix (15:46–19:23Z) are partly consistent with the same notice, because its widest radius is 1,226 km. They stay `open` with a `test_partial` hint.

**2. Storm days get NATURAL events and are never called deliberate.**

- Kp ≥ 5 runs gave 74 NATURAL events. Kp reached 7 or more on 9 days: 12–13 Nov 2025, 19–21 Jan 2026, 21–22 Mar 2026, 4 Jul 2026 and 10 Oct 2026. (The 10–11 Oct 2024 storm is outside the data range.)
- On those 9 days:
  - 10 m-only events: 255 `benign_natural`, 346 `open`, 9 `planned`.
  - Events with 93 m loss: 609 `open`, 4 `planned`, none `benign_natural`.
  - None is `deliberate_suspected`, and none is anywhere in the register.
- On 12 Nov 2025 (Kp 8.7), the SBAS flags over Canada, Japan and Korea are all `benign_natural` by rule N1, as in validation verdict 16.
- The 346 10 m-only events that stay `open` on those days:
  - 178 are more than 3 h from any Kp ≥ 5 interval.
  - 165 are equatorward of the latitude gate (hint `storm_partial`).
  - 3 are SBAS flags only partly at storm time.

**3. Persistent hotspots are EFFECT · open.**

- Level observations exist on 383 of 385 days.
- Of the 4,197 events holding one, 4,171 are EFFECT · Single-source, unverified · no fix · none · open. The other 26 are the CYGNSS-day events above, at "Multiple sources".
- That is the correct grade for ADS-B alone, under the rule that an effect isn't called jamming without a warning-level corroborant.
- 14 res-2 regions are at jamming scale on 300 or more days.
- The five longest episodes run the whole range (380–383 days). They are in or next to the hotspots Phase 1 verdict 1 names (Kaliningrad, the western and southern Black Sea coasts, the Estonia–Russia border), plus the Gulf of Riga.
- Episode lengths, across 150 regions:

| Length | Episodes |
|---|---|
| 1 day | 667 |
| 2–6 days | 486 |
| 7–29 days | 163 |
| 30–89 days | 47 |
| 90 days or more | 15 |

## Limits

- **Two sensor families, and only six days of the second.**
  - "Multiple sources" exists only on the CYGNSS days, and only inside about ±38° latitude. The Baltic, Black Sea, Caucasus and Kaliningrad can't get it from CYGNSS.
  - The code is general. Any lane that writes located observations with its own family can pair with ADS-B under rule S3. NISAR or Sentinel-1 RFI would need their own agreement conditions, as CYGNSS got.
- **CYGNSS agreement is coarse:**
  - **Time:** to the day only. The grid holds a handful of passes; the ADS-B observation may be hours away from them.
  - **Place:** to the beam. The noise enters through a beam a few hundred km wide plus sidelobes, so one strong emitter raises a region. "Multiple sources" here means both sensors were exposed in the same area on the same day, not that the same transmitter was measured twice.
  - **Chance:** the field condition fires for about 22% of random land points in the band (an upper bound that includes the real interference regions).
  - **Validation:** the CYGNSS validation rests on four regions and six days. Nothing here is a region-held-out test.
- **D1 rests on EASA alone, at FIR-and-week scale, for 13 weeks** (v1.1; see that section's list of what it gets wrong).
  Curated notices are added by hand, and none that reports jamming is on file.
  - NGA's feed is frozen (10 May 2024); the two Baltic notices on file say "interference" and have no coordinates, so their positions are approximate circles along the named sea areas. Until a notice with jamming or spoofing wording is added or a NOTAM source is wired in, `deliberate_suspected` comes only from EASA's FIR tables.
  - That is deliberate. "Multiple sources" raises support, not the verdict, and our own data never sets D1: the notice is the evidence of intent.
- **The 10 m measure dominates the count.** Most events are 10 m-only departures from baseline. Those are weak signals: SBAS use, equipage and the ionosphere all move them. Filter on `effect_measure` (gross, both, capable, rf, dropout) when reading the register.
- **Announced-test radius.** From v1.0, P1 uses the FL250 ring the map draws. Aircraft at cruise above FL250 can be affected farther out, so some effects of a real test now stay `open` (hint `test_partial` when part of the event matches). The site's event-panel tags still use the widest ring.
- **Scintillation coverage has gaps.** Rule N3 has the nowcast for 64% of hours from 21 Oct to 28 Dec 2026 (72% from 1 to 27 Dec), and nothing before. Moving the capture off GitHub's scheduler would close most gaps.
- **SBAS service problems have no verdict value.** They stay `open` with a hint. The plan's verdict list has nothing for a benign, non-natural system fault.
- **Day-bounded events.** An event that runs across midnight UTC appears as two events. Level and CYGNSS observations have day resolution, so they link to anything nearby that day.
- **Event IDs depend on the inputs.** An event ID is a hash of its member observations, so it stays the same across rebuilds as long as the inputs don't change. If an input day is reprocessed, or a CYGNSS grid is added, its event IDs change.
- **Inherited limits.** Everything in `docs/method-card.md` "What it can't tell you" and in `docs/validation/cygnss.md` "Limits" still applies: strong jamming removes aircraft, coverage depends on volunteer feeders, spoofing can look clean, and CYGNSS censors the strongest interference through dropouts.
- **The rules are frozen, not validated.** Spot checks are above; no rule has been tested against held-out cases.

## Daily build (from 26 Oct 2026)

The v1.1 rules run every day, unchanged, as `python tools/events.py daily --upload` in the collectors task
(`collectors/run_daily.cmd`), after the CYGNSS step and the EASA capture. For each day after 25 Dec 2026 that the site
lists, it reads the site's events file, the per-hex table from the `pnt-data-YYYY-MM` release (the level check), the FAA
test list from `declared-data`, Kp from GFZ, the archived scintillation nowcast and EASA tables in the public data
repository, and any CYGNSS grid kept for the day. It builds the days not yet in the register and the newest 10 again
(CYGNSS grids arrive about 6 days late), then writes `events-monthly.json` to the release `events-data`. The deploy
copies that file over the site's when it has the same version and a later last day, and renders the Trends page's
tables from it again (`tools/events_site.py`).

The published months join two builds, and both follow the same rules:

- **1 Oct 2025 to 25 Dec 2026:** one full build of 31 Dec 2026 (UTC), kept as published
  (`registry/events/monthly-to-2026-12-25.json`). It read the aircraft files that were calculated again under the
  60-second rule (`docs/validation/reading-age.md`), and a CYGNSS grid for every one of its 450 days. The grids for
  1 Oct 2025 to 24 Nov 2026 were downloaded and made again for this build, because the PC keeps only about the last
  month of them. 6 May 2026 is not in the counts, because the source archive has no data for it.
- **From 26 Dec 2026:** the daily build. The monthly file's `parts` lists both builds. December 2026 adds the two.

`cygnss_days` counts the days with a CYGNSS grid in each month. A grid arrives about 6 days late. Until then the day has
no "Multiple sources" events and fewer events in all, so the newest month reads low.

Check on the grids: 437 days have a published daily CYGNSS summary, and 434 of the new grids have the same raised cells
as that summary. The other three have more raised cells than were published: 17 Oct 2026 (2,219 against 2,201), 20 Oct
2026 (2,041 against 1,934) and 2 Nov 2026 (2,394 against 2,245). The likely cause is that some spacecraft files for those
days arrived after the summary was made.

### What the full build of 31 Dec 2026 changed

The earlier counts came from a full build of 27 Oct 2026 for days to 25 Oct 2026
(`registry/events/monthly-to-2026-10-25.json`, superseded) and from the daily build after that. Over all months the total
went from 178,661 to 188,794 events.

| Month | Events before | Events now | Multiple sources before | Multiple sources now | Main reason |
|---|---|---|---|---|---|
| Oct 2025 | 11,943 | 12,419 | 512 | 579 | 9 to 13 Oct had no event lists before |
| Dec 2025 | 12,633 | 12,952 | 655 | 696 | 31 Dec was published later and is now counted |
| Oct 2026 | 10,319 | 13,624 | 508 | 808 | 26 to 31 Oct had no CYGNSS grids before |
| Nov 2026 | 5,988 | 12,550 | 165 | 883 | 24 of the 30 days had no CYGNSS grid before |
| The other 11 months | 137,778 | 137,249 | 7,790 | 7,756 | the 60-second rule |

In each of those other 11 months the number of events changed by less than 1.5%.

## Reproduce

```
python tools/events.py fetch                 # public inputs not on disk: the site's daily event files (~10 MB) and GFZ Kp;
                                             # also clones or pulls the public scintillation archive
python tools/cygnss_rfi.py grid <day>        # optional: CYGNSS grids (data/cygnss/grid/<day>.r3.parquet), read when present
python tools/events.py build --all           # or --days 2026-03-01..2026-03-31
python tools/events.py stats
python tools/events.py publish               # monthly counts by grade -> site/data/events-monthly.json
python tools/events.py publish --until 2026-12-25 --out registry/events/monthly-to-2026-12-25.json   # a base file
python tools/events.py daily [--upload]      # the daily step: new days after the base file, release events-data
python tools/events.py show --day 2026-05-10 --full
python tools/events.py show --event EV-...
python tests/test_events.py
```

The register is SQLite (WAL mode). Tables:

- `observations`, `events`, `event_observations` (role `member` or `context`), `grades` (value, rule, reason, basis per field), `exclusions`, `episodes`.
- `day_inputs`: which input files fed each day.
- `meta`: build time and every parameter.

ADS-B observations on CYGNSS days carry the local CYGNSS field median and cell count (`cyg_local_med`, `cyg_local_n`) in their details. The register stays in `data/` (gitignored). The event files it reads are already public; the register itself is a working store, not a publication.

## Sources and licences

- adsb.lol daily archive (ODbL 1.0), through the PNT processor. Derived data is published under ODbL with attribution.
- NASA CYGNSS Level 1 Science Data Record V3.2 (PO.DAAC; NASA open data, which ESDIS treats as CC0; registry id `cygnss-l1`), through `tools/cygnss_rfi.py`.
- FAA SPANS flight advisories (US government, public domain).
- GFZ Potsdam Kp index (CC BY 4.0), `kp.gfz.de`.
- ESA SWE ISM scintillation nowcast (ESA S2P Space Weather Data Terms; registry id `esa-swe-scint`), archived in the public `noise-floor-data` repo. ESA's terms allow passing on these free datasets to people who accept those terms; the repo's README states that condition and carries the required credits. Published aggregates carry the credit: "Data provided by the European Space Agency (ESA) as part of its Space Safety Programme (S2P)", © ESA 2026.
- Official notices in `data/declared/notices.json`, each with its issuer's link; each issuer has a registry row first.
- EASA, "GNSS outages and alterations": impacted-FIR tables (reproduction authorised with the source acknowledged; registry id `easa-gnss-firs`); earlier tables from Internet Archive copies of that page. Kept in the public `noise-floor-data` repo under `notices/easa/`.
- Natural Earth admin-0 countries (public domain), as stand-ins for FIRs (`tools/fir_approx.py`).
- Natural Earth populated places (public domain), used only to label `show` output.
