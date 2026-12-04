# Sea detector: published methods and a plan for sea-1.1

**Status:** method review and plan, 3 Dec 2026. No detector code changes with this document. The detector reviewed is
`tools/sea_ais.py`, rules `sea-1.0 (2026-12-02)` on `tools/ais_detect.py` rules `ais-0.1 (2026-10-24)`. A false-alarm
baseline on quiet US water is being measured separately; its numbers are meant to set the thresholds proposed here.

## 1. What sea-1.0 does

Each hourly window is about 10 minutes of every open feed (`tools/sea_job.py --minutes 10`). Per feed, per ship (MMSI
200000000–799999999 only, used inside one run and never published):

| Test | Rule | Code |
|---|---|---|
| Implied speed | A step from the last accepted position needs more than the class limit (1.5 × class top speed, and at least 10 kn more; unknown class 45 kn, so 67.5 kn) and is over 1 km | `ais_detect.walk_track`, `d7_speed` |
| Reported speed | SOG above the same limit (SOG comes from the GNSS receiver) | `d7_reported_speed` |
| Deep inland | 20 km or more inside Natural Earth land, counted only for a ship also at sea in the capture or already failing a speed test | `sea_ais.Inland`, `sea_ais.flags` |
| Reading | A ship is an instance only when over 30% of its flagged reports carry an impossible SOG, or over half carry COG more than 45° from heading | `ais_detect.spoof_victims` |
| Position lost | Reports at latitude 91 / longitude 181 ("not available", ITU-R M.1371) next to a valid position, counted per ship, kept apart from instances | `sea_ais.position_lost` |

Everything is per ship. `ais_detect` already holds two multi-vessel tests that sea-1.0 does not call: `d7_clusters`
(4 or more ships within 50 m in one 10-minute bin, at least 2 of them flagged; also identical coordinates from different
MMSIs in the same minute while moving) and `d7_circles` (720° of turn within 30 min inside 1.5 km RMS radius; several
ships circling one centre is the spoofing pattern). Both were checked on Finnish AIS in `docs/validation/ais-baltic.md`,
where the control areas flagged 1 of 746 vessels (0.13%) against a 1.5% limit.

## 2. Sources

| Ref | Source | Read |
|---|---|---|
| [R] | Raymaker, Von Brock, Pickren, Chhotaray, Li, Zonouz, Beyah (Georgia Tech), "She Spoofed Sea Ships by the Sea Shore: Measuring Large-Scale GPS Spoofing in Global Maritime Traffic", arXiv:2609.37676v1, 29 Sep 2026. https://arxiv.org/html/2609.37676v1 | HTML read word for word through Section IV-B (Case Study 1). Case Studies 2–4, Section V, Tables VII–X and the appendices were seen only as a machine summary and are **not** cited here |
| [P] | Park, Cho, Son (Chungbuk National University; KRISO), "AIS-Based Maritime GNSS RFI Monitoring With Multi-Vessel Coherence and Communication-Integrity Artifact Mitigation", arXiv:2603.11055 (v1 27 Feb 2026, v2 13 Aug 2026). https://arxiv.org/pdf/2603.11055 | Full text (the PDF served at that address, 24 pages) |
| [W] | Winkel, Willems, O'Driscoll, Fernandez-Hernandez, "SeaSpoofFinder – Potential GNSS Spoofing Event Detection Using AIS", arXiv:2602.16257 (v1 18 Feb 2026; v2 20 Feb 2026 is a withdrawal). https://arxiv.org/abs/2602.16257 | **Abstract only.** v2 has no PDF; the v1 PDF (about 28 MB) could not be fetched by the reading tool. Nothing below rests on [W] beyond its abstract |
| [C] | C4ADS, "Above Us Only Stars: Exposing GPS Spoofing in Russia and Syria", 26 Mar 2019. https://c4ads.org/reports/above-us-only-stars/ | **Landing page only.** The report PDF (over 10 MB) could not be fetched by the reading tool. Its method is not described here |

Still to read: the [W] v1 PDF and the [C] PDF, from a local copy. Their thresholds may change Section 4's numbers.

### What each says that matters here

**[R], global, Spire feed (satellite and terrestrial), late Nov 2024 to early Feb 2025** (Abstract, III-B; 379,416
vessels in III-B, "over 367,000" in the abstract).

- Per vessel (III-C): duplicates of time and position removed; vessels that stay within 0.5 km dropped. A
  constant-velocity Kalman filter, re-initialised after gaps over 7 min; a report is a violation if it lies more than
  **5 km** from the prediction, if implied speed exceeds **60 kn**, or if it falls on land (Global Surface Water
  Occurrence, 1 km buffer). Labels are per minute; a 30-minute rolling window needs 70% of minutes in violation to open
  an episode; an episode ends after 120 clean minutes; episodes under 30 min are dropped.
- Multi-vessel (III-D): for each episode, a "jump line" from the last clean point before to the first clean point after.
  Line intersections are clustered with DBSCAN (MinPts 5; radius 50 km, read from III-F's "100 km, twice the clustering
  radius"). Points beyond 3 × the mean intra-cluster distance are dropped; recurring clusters are merged.
- Shapes (IV-A2): circular (radius 0.2–50 km, at least 180° of arc, 70% of points within 300 m or 5% of the radius),
  linear (at least 10 km, 75% within 250 m), convergence (radius 300 m or less, at least 25% of anomalous points from
  at least 5 vessels), otherwise irregular. 14 of 31 clusters linear, 11 circular (Table IV).
- Separating causes (III-A, III-F, Table I): ordinary GNSS errors are tens to hundreds of metres, below the 5 km test.
  "Self-spoofing" (a ship falsifying its own AIS while its GPS is fine) is argued against per cluster: a median of 30
  flag states and 5 vessel classes per cluster, and a median of 72% of vessels per cluster following the same
  displacement pattern (III-F). MMSI sharing is handled by a metadata-consistency step (III-D step 5).
- False alarms (III-F): no onboard ground truth. In 22 ports with no reported spoofing, the median fraction of vessels
  flagged was below 0.1% and no port exceeded 1%. The 31 zones were recovered at every deviation threshold from 2 to
  10 km.
- Durations (IV-A, Table II): 17,936 episodes on 2,663 vessels; median 40 min; 70.8% under 60 min; 0.4% over 24 h.
- Jamming (III-F, Table I): one line; jamming "produces loss of fix and reporting gaps rather than coherent false
  tracks". Not modelled.
- Limits (III-E, III-F): displacements under 5 km, episodes under 30 min and single-vessel cases are excluded, so the
  counts are a lower bound; detection degrades as traffic thins.

**[P], Korean coastal waters, KRISO national AIS archive, 1 Nov – 30 Dec 2024, about 966 million Class A position
reports (types 1–3) from 37,460 vessels** (Sections 4.1, 4.2).

- Three stages (3.1, Fig. 1): remove communication-integrity artifacts; generate per-vessel cues without removing
  them; group cues across vessels with ST-DBSCAN. Only stage-1 artifacts are deleted.
- MMSI duplication (3.2, Algorithm 1): split each MMSI's reports into sub-tracks connected within **3,600 m** and
  **900 s**; keep sub-tracks of at least **20 reports** and **300 s**; an MMSI with two time-overlapping sub-tracks is a
  candidate. If candidates from **2 or more distinct MMSIs** fall in one space-time neighbourhood (the event radii below)
  they are kept as possible interference; an isolated one is removed as duplication (Table 2).
- Stale retransmission (3.2, Algorithm 2): a record whose full tuple (lat, lon, SOG, COG) repeats an earlier record of
  the same MMSI while SOG is at least **1 kn** is removed. Slow or stationary repeats are kept, because a frozen
  position may itself be an interference sign. Example: identical tuples rebroadcast 47–57 s later (Table 4). This
  removed 2,442,344 reports from 12,709 vessels, 33.93% of all vessels (Table 3).
- Kinematic cue (3.3.1): an IMM filter (constant velocity and constant turn rate); a cue when the innovation-derived
  speed is at least **30 m/s** (about 58 kn) (Table 2).
- Outage cue (3.3.2, Eqs. 3–4): a gap between one vessel's reports above max(**60 s**, **3 ×** that vessel's median
  interval while underway) (Table 2).
- Event grouping (3.4, Eqs. 5–6, Table 2): ST-DBSCAN with **10 km** and **1,800 s**, minPts **5** cue points; an event
  also needs several distinct vessels and **60%** of the cluster's vessels anomalous. A single-vessel cluster is a
  "sensor-integrity artifact" (persistent or transient), never interference. An outage cluster counts as
  jamming-consistent only if the rest of the feed kept arriving during it; if the whole feed stopped, it is a
  receiver-level outage and dropped.
- Funnel (Table 3): 5,242 vessels (13.99%) gave kinematic cues and 24,420 (65.19%) gave outage cues; after clustering,
  134 vessels in **48** spoofing-consistent events and 340 vessels in **98** jamming-consistent outage events. 76
  vessels were persistent single-vessel artifacts (one of them on all 47 days it reported, 5.2.1).
- Cases (5.3): a 2-vessel spoofing-consistent event of 197–211 m jumps 1 s apart, 13:23–18:56 on 2 Dec 2024, with a
  third vessel in the same 2.1 km radius unaffected; a 5-vessel outage within 10 km lasting **977 s** while 356 vessels
  within about 150 km kept reporting (Figs. 7–9).
- Validation (6.3): no event-level labels, so precision and miss rates "cannot be directly computed". Limits (6.4):
  needs traffic density; insensitive to single-vessel spoofing; an isolated outage cannot be told from AIS switched
  off, a faulty unit or reception loss.

**[W]** (abstract): stage 1 finds implausible jumps with kinematic and data-quality filters; stage 2 keeps an event only
when several vessels show "spatially consistent source and target clustering". Named residual artifacts: back-to-port
jumps and data gaps in dense traffic. "AIS-only evidence does not provide definitive attribution."

**[C]** (landing page): 9,883 suspected instances at 10 locations affecting 1,311 vessels since February 2016, from
public data and commercial tools. Method not read.

## 3. Comparison

**Multi-vessel coherence.** All three papers that describe a method ([R] III-D, [P] 3.4, [W] abstract) make
multi-vessel agreement the test for interference and treat a lone ship's anomaly as unattributed. [P] is explicit that
a single-vessel cluster is never read as interference (3.4, 6.4). sea-1.0 counts single ships, defended by its reading
rule (impossible SOG or COG detached from heading), and publishes no coherence grade. The Baltic validation found the
real case was coherent anyway (7 ships on one inland circle near 57.7°N 32.5°E, `ais-baltic.md`), so the gain is
mostly in what the page can say: "several ships displaced together" is a much stronger statement than a count of ships.

**Spoofing of real ships vs other causes.**

| Cause | Sign in AIS | [R] / [P] handling | sea-1.0 |
|---|---|---|---|
| GNSS spoofing of real receivers | Several ships displaced to one point, line or circle; plausible tracks before and after; SOG and COG from the spoofed fix | Coherent clusters ([R] III-D; [P] 3.4) | Per ship; reading rule |
| Single bad message (bit error, decoder fault, receiver glitch) | One report off track, track continues | Below 5 km or under 30 min, dropped ([R] III-C); transient single-vessel artifact ([P] 5.2.2) | A one-report spike is flagged, but its SOG is normal, so the reading rule rarely makes it an instance |
| Stale retransmission | Identical full tuple repeated tens of seconds later while underway, looks like backward motion | Removed ([P] Alg. 2) | Only exact duplicates of time and position are removed (`tidy`); a re-timed repeat stays |
| MMSI duplication | Two smooth tracks under one MMSI | Sub-track test ([P] Alg. 1); metadata consistency ([R] III-D) | Implicit: plausible SOG on both tracks fails the reading rule. Not tested directly |
| A ship falsifying its own AIS ("self-spoofing") | Displaced track with no others nearby; often consistent kinematics | Excluded by cross-vessel diversity of flags and classes ([R] III-F) | Not separated; the reading rule helps because a deliberate false track usually has a believable SOG |
| Injected false targets (a transmitter creating AIS ships that are not there) | Targets that appear without a prior track, often heard by one receiver, sometimes in patterns | **Not addressed by [R] or [P]**; [W] abstract silent | Not separated |
| Receiver or feed outage | Every ship in a feed stops at once | Whole-feed audit ([P] 3.4) | Per-feed status is recorded, but position-lost is not audited against it |

**Jamming signs.** [P] is the only source here that models jamming: synchronized reporting gaps across nearby vessels
while the feed elsewhere stays alive (3.3.2, 3.4). [R] mentions only loss of fix and gaps (III-F). sea-1.0 counts the
91/181 "not available" reports per ship; it does not use gaps between reports, does not group ships, and does not check
whether the feed itself was alive. [P]'s stale rule also points at a second sign worth measuring: a position frozen
while the ship is slow, kept for coherence rather than discarded (3.2). Whether a transponder that loses GNSS sends
91/181, repeats its last fix, or goes quiet depends on the installation; that has not been checked against equipment
documentation for this plan.

**Thresholds.** sea-1.0's speed limit is class-based and tighter than both papers' fixed limits (cargo 37.5 kn and
unknown 67.5 kn, against [R]'s 60 kn and [P]'s about 58 kn), with a 1 km minimum step against [R]'s 5 km. That is more
sensitive and relies on the reading rule and the baseline to hold false alarms down. Neither paper reports precision
([R] III-F; [P] 6.3); [R]'s port check (median below 0.1%, none above 1%) is the closest published false-alarm figure,
and the Baltic control result (0.13%) is of the same order. Note what the 1 km minimum misses: [P]'s spoofing case had
jumps of about 0.2 km (5.3.1), which sea-1.0 would never flag.

## 4. What 10-minute hourly windows can and cannot catch

A window samples one sixth of each hour. For an episode of length D minutes at a random time, the chance that some of
it falls inside the hour's window is about (D + 10) / 60, capped at 1:

| Episode length | Chance a window overlaps it |
|---|---|
| 5 min | 25% |
| 20 min | 50% |
| 40 min ([R] median, Table II) | 83% |
| 50 min or more | 100% |

Overlap is not detection:

- **Transitions.** The implied-speed test needs the jump into or out of the spoofed position inside the window. A ship
  spoofed for the whole window shows no jump; it is caught only by impossible reported SOG, deep inland positions, or a
  multi-vessel test (Section 5, S1). Ships spoofed to a plausible point at sea with a plausible SOG are missed.
- **Durations.** [R]'s 30-minute rule and 120-minute end rule, and [P]'s 1,800 s clustering radius, are longer than a
  window. Inside one window they must be cut down (for example to the window length), which [R]'s own sweep does not
  cover; those thresholds have to come from the baseline, not from the papers.
- **Outages.** [P]'s case outage lasted 977 s (5.3.2), longer than a window: ships drop out mid-window or never appear.
  Gaps above 60 s inside a window are measurable for ships reporting every few seconds, but a ship already silent when
  the window opens is invisible to a per-window test.
- **Persistent areas** (for example [R]'s Hormuz cluster, persistent for over a year, IV-A3) are seen in nearly every
  window, so hourly sampling serves them well. Short episodes are undercounted, so window counts are samples, not
  totals: they must not be multiplied by six.
- **Report rates.** Class A transponders report every few seconds when underway (ITU-R M.1371-5), but what each feed
  passes on after its own filtering has not been measured per feed. The per-feed median interval in a window should be
  logged before any gap rule is set.

## 5. Proposed changes for sea-1.1, ranked

Ranked by value for what the page can claim, against build cost. Each keeps the rule that no identity leaves
`sea_ais.py`. Every threshold marked "baseline" is to be set from the quiet-water false-alarm baseline so that a quiet
window's expected count of false events is well under one; until then the papers' values are the starting point.

| Rank | Change | Basis | Value | Cost |
|---|---|---|---|---|
| S1 | **Coherence grade.** Group each window's instances (and flagged ships that failed the reading rule) by where their receivers put them: a shared point (convergence), a shared circle (`d7_circles`), or `d7_clusters`. Each instance gets `coherent: true/false` and a group id; the window gets coherent events with ship counts. Instances stay counted as now; the page can say "N ships displaced together". Starting values: shown-position groups within 10 km and the window, at least 3 ships (baseline) | [R] III-D, IV-A2; [P] 3.4; [W] abstract; existing `ais_detect` tests | High | Low |
| S2 | **Stale retransmission filter.** Drop a report whose (lat, lon, SOG, COG) repeats an earlier report of the same ship in the window while SOG ≥ 1 kn; keep slow repeats and count them as "frozen" per ship | [P] Alg. 2, Table 2 (Vstale 1 kn), Table 3 | High (33.93% of vessels in [P] had these) | Low |
| S3 | **Multi-vessel position loss with a feed-alive check.** Gaps inside a window above max(60 s, 3 × the ship's median interval) and 91/181 reports become outage cues at the last valid position; group them across ships (10 km, window, at least 3 ships and 60% of ships heard in that area, baseline); keep a group only if the same feed kept delivering other ships during it. Publish groups as "jamming-consistent outages"; keep the per-ship count | [P] 3.3.2, Eqs. 3–4, 3.4, 5.3.2 | High (only open sign of jamming at sea) | Medium |
| S4 | **MMSI duplication test.** Split each ship's window track into sub-tracks (3.6 km, 900 s; with 10-minute windows, shorten the 20-report / 300 s minimums to what the baseline supports); two overlapping sub-tracks under one MMSI are duplication unless S1 finds other ships displaced the same way | [P] Alg. 1, Table 2; [R] III-D step 5 | Medium (the reading rule already blocks most) | Low |
| S5 | **Self-spoofing and injected-target screen.** For a coherent group: the share of distinct ship classes and flags (from the MMSI's MID digits; no identity published) as [R] reports them; for single targets, whether the ship had any track before its first flagged report, and whether a second feed covering the same water heard it (BarentsWatch and Kystverket overlap in Norway; Digitraffic and aisstream in the Baltic). Read-only flags on the instance, not filters, until tested | [R] III-F for diversity; target screen is this plan's proposal, not from [R] or [P] | Medium | Medium |
| S6 | **Thresholds from the baseline.** Replace the fixed starting values in S1–S4 with the baseline's quiet-water rates per cell and per window; record the false-alarm budget in the rules version string's notes | [R] III-F (port check); [P] 6.3 | Medium; needed before any claim of "rare" | Low once the baseline lands |
| S7 | **Cross-window anchor.** Keep each ship's last valid position for one hour, under a salted hash in the job's private cache, so a ship spoofed for a whole window is caught by its jump from the previous window. Needs its own privacy decision before build | [R] jump lines need positions before and after (III-D) | Medium | Medium, plus a privacy review |
| S8 | **Persistent single-ship artifacts.** Ships that flag in most windows over days are vessel faults ([P] 5.2.1, 76 such vessels), not interference. Needs the S7 hash kept for days | [P] 3.4, 5.2.1 | Low–medium | Medium, plus privacy review |
| — | Not proposed: a Kalman or IMM filter in place of the implied-speed walk. Both papers' kinematic tests reduce to a speed or distance limit on the residual ([R] III-C; [P] 3.3.1); the walk in `walk_track` does the same job in short windows. Lowering the 1 km minimum step to catch [P]'s 0.2 km jumps waits for S6, since ordinary GNSS error reaches hundreds of metres ([R] Table I) | | | |

## 6. Tests each change needs

All synthetic, in `tests/test_sea.py`, and each asserts no MMSI appears in the window record.

| Change | Tests |
|---|---|
| S1 | 5 ships whose receivers all jump to one point 300 km inland: one coherent event of 5, every instance `coherent: true`. 5 ships with unrelated single spikes in one window: no coherent event. 4 ships moored within 50 m at a berth with none flagged: no event (the Baltic harbour case). One ship circling with heading following course: no event |
| S2 | A moving ship whose tuples are rebroadcast 50 s later (as [P] Table 4): the repeats are dropped and the ship is not an instance. A ship at 0.3 kn repeating its fix: kept and counted as frozen. Exact time-and-position duplicates still removed by `tidy` |
| S3 | 5 ships within 10 km all go silent for 5 minutes while 50 others in the feed keep reporting: one jamming-consistent group. The same 5 ships silent while the whole feed stops: no group, feed status shows the gap. One ship silent alone: per-ship count only. 91/181 reports and silent gaps from different ships in one area combine into one group |
| S4 | One MMSI with two smooth tracks 50 km apart in the same minutes: labelled duplication, not an instance. Two MMSIs each with an overlapping off-track sub-track at the same displaced point: kept and passed to S1 |
| S5 | A coherent group of 6 ships of 4 classes and 3 MIDs: diversity reported. A single target appearing mid-window with no prior track, heard by one of two overlapping feeds: flagged as uncorroborated, still not counted differently |
| S6 | The rules version changes with any threshold change; a recorded quiet-water fixture yields at most the budgeted number of events |
| S7, S8 | The hash is salted, never written to the window record or the release, and expires; a whole-window spoof is caught only when the previous window's anchor exists |

Each change also needs a rerun of the Baltic validation day (`docs/validation/ais-baltic.md`): the 7 ships on the
inland circle must stay instances and form one coherent event, and the control-area rate must stay at or below 1.5%.

## 7. Order of work

S2 and S1 first (low cost, and S1's grade changes what the page can say). Then S3 with the feed-alive check, then S4.
S6 as soon as the quiet-water baseline is published. S5 after S1 has run for a few weeks. S7 and S8 only after a privacy
decision on keeping hashed identifiers between windows. Bump `RULES_VERSION` to `sea-1.1` with the first change that
alters published counts, and keep sea-1.0 counts reproducible from the same captures.

**Added 4 Dec 2026:** shared-centre circling is now a third S1 test (`d7_circles(local=True)`, a flat plane per ship and
great-circle distance between centres), over all of a ship's positions, flagged ones included.

**Built in sea-1.1 (4 Dec 2026):** S2 as proposed, and S1 with shown-position groups and a 50 m cluster test done in
numpy (the Sea job installs neither scipy nor pyproj, which `d7_clusters` and `d7_circles` need). Each
window source now carries `stale_dropped` and `frozen`, each instance `coherent` and `group`, and the window `coherent`.
`python tools/sea_ais.py CAP --rules sea-1.0` (or `run(..., rules="sea-1.0")`) gives sea-1.0's counts from the same
capture.

**Added 4 Dec 2026 (S5, target screen only):** instances with no earlier track heard by one feed are marked `uncorroborated`, and `bursts` counts such ships per res-3 cell. The class and flag diversity part is not built.

**S6, first pass (4 Dec 2026):** the quiet-water baseline was rerun with the sea-1.1 reading (S2 first, S3 and S4
counted): 0.18 hits per 1,000 ship-windows; 79 S3 groups, all silence-only and 77 from one network dropout; no S4
duplications. The US points are thinned (median 180 s between reports), so they can't set S3 or S4 values, which stay
provisional. Outage groups now carry `silence_only`. Setting S3 and S4 values needs a quiet full-rate feed
(`docs/validation/sea-baseline.md`, `docs/validation/ais-baltic.md`).

**S6, S3 and S4 (4 Dec 2026):** scored on quiet full-rate water (`sea-baseline.md`). Values kept; a silence-only group
does not count as jamming-consistent. Digitraffic's fix-failure flag (UTC second 62/63) was tested as the missing sign
and rejected: flags inside groups ran at the area's background rate, from a few ships flagged all day
(`sea-baseline.md`).
