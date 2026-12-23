# Sentinel-1 peak-of-run fix, rule v2: pre-registered retest on fresh windows (23 Dec 2026)

**Tool:** `tools/s1_runs.py` (`--rule v2`, the default). **Tests:** `tests/test_s1_runs.py`. **Data:** per-burst RFI
rows (`bursts.jsonl`) that `tools/s1_rfi.py run` writes from Sentinel-1 GRD annotation on Microsoft Planetary Computer.
**Related:** `docs/validation/s1-peak-of-run.md` (rule v1, which failed on its stated error). Outputs carry positions
and stay private (`private/s1rfi/<area>/runs.json`).

## 1. Pre-registration

Written and committed before `s1_rfi.py` fetched any burst for the windows below, and before `s1_runs.py` ran on them.

**Why a retest.** Rule v1 put its nearest fixes 12.4 km (Rostov-on-Don) and 6.7 km (Negev) from the references, but
stated errors of 3 km, because a crossing core of one or two grid cells set the error. The box that each pass gives is
about 15 km either side of the run's peak along track, so the error can't honestly be smaller than that. The areas and
weeks of the v1 test have been seen and can't test a new rule.

**Rule v2.** Steps 1-6 of `s1-peak-of-run.md` section 1 are unchanged (runs of two or more flagged bursts, the peak,
the box of 0.75 burst either side, the crossing on a 0.02 degree grid with H >= 2, H >= 0.75 N and P >= 3, the core
and its mean position). Only step 7 changes:

7. *Stated error* `err_km`: the distance from the fix to its farthest core cell plus half a cell, and **at least
   15 km** (`BOX_ERR_KM`, the box half-length along track). v1's floor was 3 km.

**Fresh windows.** 20 Jan-19 Apr 2026 for the same boxes as the v1 test, so the references are the same and the weeks
are new:

| Area | Role | Box (W, S, E, N) | Reference |
|---|---|---|---|
| `rostov-2026a` | test | the `rostov` box | RNIIRS radome, Rostov-on-Don, 47.3544°N 39.7834°E |
| `negev-2026a` | test | the `negev` box | "Dimona Radar Facility" pin, 30.9685°N 35.0971°E |
| `control-aus-2026a` | control | the `control-aus` box (Gibson Desert) | none |

Both references are from Bellingcat (Ollie Ballinger, "Radar Interference Tracker", 11 Feb 2022). They are
documented sites but not same-time ones: no C-band radar in 5.35-5.45 GHz with a published position for these weeks
has been found (`s1-peak-of-run.md` section 4).

**Marks** (as v1):

| # | Mark (per test area) | Holds if |
|---|---|---|
| R1 | Nearest fix to the reference | within 30 km |
| R2 | That fix's stated error | covers the reference, and is itself 30 km or less |
| R3 | Chance: covered cells within 30 km of any fix | 30% or less |

An area passes when R1, R2 and R3 all hold. **The rule passes** when `rostov-2026a` or `negev-2026a` passes **and**
`control-aus-2026a` has no fix. A window with fewer than 20 passes or 2 geometries is reported as too thin to judge,
not as a pass or a fail.

**Reported without marks.** The share of each area's fixes within their own stated error of the reference; run and
fix counts; how many fixes sit above the 15 km floor.

**What a pass would and wouldn't show.** It would show that the v2 error covers a documented site in fresh weeks, at
a radius that is still well below chance. Because the references aren't same-time, it would not show the site was
the emitter in those weeks. So `s1-run` rows in the emitter catalog stay C1-C2 (`S1_RUN_PASSED` stays False) and
nothing about sites is published.

## 2. Result

Not yet run.
