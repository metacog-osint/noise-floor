# Sentinel-1 peak-of-run fix: pre-registered location test (23 Dec 2026)

**Tool:** `tools/s1_runs.py` (commands `fix`, `test`). **Tests:** `tests/test_s1_runs.py` (synthetic passes).
**Data:** the per-burst RFI rows (`bursts.jsonl`) that `tools/s1_rfi.py run` already wrote for the test areas of
`docs/validation/s1-rfi.md`, from Sentinel-1 GRD annotation on Microsoft Planetary Computer. **Related:**
`docs/validation/s1-rfi.md` (the grid-score sites, whose location check failed; section 6 describes the runs this
method uses), `docs/validation/smap-corner-fix.md` (the test pattern copied here). Outputs carry positions and stay
private (`private/s1rfi/<area>/runs.json`).

## 1. Pre-registration

Written and committed (commit c33d817, pushed) before `s1_runs.py` was run on any real area. The burst files were last read for the
`s1-rfi.md` grid-score check (24 Oct 2026); that check's sites lay 16.0 km (Rostov-on-Don) and 25.1 km (Negev) from the
references, and those results are known here. No peak-of-run box or crossing has been computed on them.

**Question.** A ground C-band emitter lights a run of consecutive RFI-hit bursts in one subswath of each pass
(`s1-rfi.md` section 6). Does the run's peak, crossed between geometries, place the emitter better than the grid score
did, with an error the method can state in advance?

**Method (fixed before the run).**
1. *Bursts.* Per pass and subswath, bursts in time order with both polarisations merged. A burst is flagged by the
   `s1_rfi.py` rule (affected lines >= 10% or persistent blocks >= 1%, in either polarisation). Its weight is the larger
   of its affected-lines percentage and ten times its persistent-block percentage.
2. *Runs.* Two or more consecutive flagged bursts (less than 4 s apart).
3. *Peak.* The weight-weighted mean along-track position of the run's highest-weight burst and its two neighbours.
4. *Box.* The subswath across track, by 0.75 burst either side of the peak along track (about 30 km in all).
5. *Crossing.* On a 0.02 degree grid, per cell: H = geometries (relative orbit plus direction) with a box over the cell,
   N = geometries with any burst over it, P = passes with a box over it. A cell qualifies when H >= 2, H >= 0.75 N
   and P >= 3.
6. *Fix.* Per 8-connected region of qualifying cells, the core is the cells with the region's highest H and, among
   those, the highest P. The fix is the core's mean position.
7. *Stated error* `err_km`: the distance from the fix to its farthest core cell, plus half a cell (about 1.1 km), and at
   least 3 km.

**Known answer.** The references of `s1-rfi.md` section 4, all from Bellingcat (Ollie Ballinger, "Radar Interference
Tracker", 11 Feb 2022): the RNIIRS radome at Rostov-on-Don, 47.3544°N 39.7834°E; the "Dimona Radar Facility" pin in the
Negev, 30.9685°N 35.0971°E. These are documented sites, but the documentation dates from 2021-2022, not from the
weeks of the data. A same-time documented C-band radar was looked for and not found (section 4).

| # | Mark (per test area) | Holds if |
|---|---|---|
| R1 | Nearest fix to the reference | within 30 km |
| R2 | That fix's stated error | covers the reference, and is itself 30 km or less |
| R3 | Chance: covered cells within 30 km of any fix | 30% or less |

An area passes when R1, R2 and R3 all hold. **The method passes** when Rostov-on-Don (20 Jul-20 Oct 2026) or the Negev
(same window) passes, **and** the quiet control (Gibson Desert, Western Australia) has no fix.

**Reported without marks.** Rostov-on-Don, 1 Apr-15 Jul 2022 (S1A; nearer in time to the reference); Voronezh oblast
(quiet in the grid check); run lengths, fix counts and median stated error per area.

**What a pass would show, and what it would not.** It would show the peak-of-run fix agrees with a documented site's
position, with its stated error, in an area busy with C-band RFI. Because the references are not same-time, it would
not show the site was the emitter in those weeks. So even on a pass, `s1-run` rows in the emitter catalog stay C1-C2
until a same-time test passes (`S1_RUN_PASSED` in `tools/emitter_catalog.py`), and nothing about sites is published.

## 2. Result (run 23 Dec 2026): fails on R2

The rule ran unchanged on the burst files of `s1-rfi.md` (about 7 s for all five areas).

| Area (role) | Passes / geometries | Runs | Fixes | Nearest fix to reference | Its stated error | R1 | R2 | R3 (chance) | Area |
|---|---|---|---|---|---|---|---|---|---|
| Rostov-on-Don, Jul-Oct 2026 (test) | 93 / 6 | 381 | 25 | **12.4 km** (3 of 3 covering geometries, 5 passes) | 3.0 km | holds | **fails** | holds (0.204) | fail |
| Negev, Jul-Oct 2026 (test) | 61 / 4 | 246 | 18 | **6.7 km** (2 of 2, 3 passes) | 3.0 km | holds | **fails** | holds (0.213) | fail |
| Gibson Desert (control) | - | 0 | **0** | - | - | - | - | - | **pass** |
| Rostov-on-Don, Apr-Jul 2022 (reported) | 43 / 5 | 77 | 17 | 37.4 km | 3.0 km | - | - | (0.175) | - |
| Voronezh oblast (reported) | 92 / 6 | 45 | 0 | none | - | - | - | - | - |

**Verdict: the method fails as pre-registered.** In both test areas a fix lies within 30 km of the reference, closer
than the grid-score sites (12.4 km against 16.0 km; 6.7 km against 25.1 km), and fixes cover only about a fifth of
each area. But the stated error doesn't cover the reference: the crossing cores are one or two grid cells, so the
error rule gives its 3 km floor, which is far tighter than the method can place an emitter. A fix can't be quoted
with its `err_km`, so `s1-run` rows stay C1-C2 leads.

## 3. Diagnostics (after the result; they don't change the verdict)

- **Closer than chance.** The share of covered cells within the observed distance of any fix is 0.043 at Rostov-on-Don
  (12.4 km) and 0.011 in the Negev (6.7 km). So the nearest fixes are unlikely to be that close by chance. This was
  not a pre-stated mark.
- **The cores are pinches, not error regions.** Both nearest fixes come from a region of 1-4 cells (radius about
  1-2 km), where the thin along-track boxes of two or three geometries just overlap. The overlap's size says nothing
  about how far the true emitter sits from the boxes' centres, which is set by the box length (about 15 km either
  side of the peak) and the subswath width.
- **Stated errors cluster at the floor.** 32% of Rostov-on-Don's fixes and 17% of the Negev's carry the 3 km floor.
- **Rostov-on-Don 2022** (S1A, nearer in time to the reference) places its nearest fix 37.4 km away.
- **Next test.** An error from the box geometry (for example, at least the 15 km box half-length) instead of the core's
  size, run on fresh areas or windows: these two have now been seen and can't test it again. A same-time reference
  (section 4) is still missing.

## 4. Same-time known emitters: what was looked for

A same-time test needs a C-band radar inside Sentinel-1's band (about 5.35-5.45 GHz) whose position and on-air dates
are published for the same weeks as the passes. Checked on 23 Dec 2026:
- *European C-band weather radars* receive in 5600-5650 MHz (`docs/validation/radar-spokes.md`), outside the band.
- *Monti-Guarnieri, Giudici and Recchia, "Identification of C-Band Radio Frequency Interferences from Sentinel-1
  Data", Remote Sensing 9(11) 1183, 2017*: maps RFI power over Europe and notes co-location with some radar
  installations, but locates no source and gives no ground truth.
- *Press attributions* (Patriot AN/MPQ-53/65, other C-band air-defence and weapon-locating radars) name types, not
  same-time positions.
- *Other C-band SARs* (RADARSAT Constellation at 5.405 GHz) interfere when both image one area (SAR-MPC-0540 Fig. 32),
  but the "emitter" position is the other satellite's beam on the ground, which isn't published.
