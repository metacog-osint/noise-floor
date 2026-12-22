# SMAP corner fix: pre-registered known-answer test (21 Dec 2026)

**Tool:** `tools/emitter_catalog.py smap` (the SMAP candidate step of the emitter catalog). **Data:** the SMAP L1C
per-day cell files the PC's collector keeps (`data/smap/days`, SPL1CTB v006, 36 km EASE-Grid 2.0), every day held when
the test runs. **Related:** `docs/validation/smap-rfi.md` (detection; section 5 is the North Warning System test).

## 1. Pre-registration

Written and committed before the corner fix was run on any of the sites below. The day files were last read for an
area in North Africa; no cell near these sites has been looked at in them.

**Question.** SMAP's RFI flags pick out the North Warning System's long-range L-band radars (`smap-rfi.md` section 5,
AUC 0.988). Can the flags also place such a radar finer than one 36 km cell?

**Method (fixed before the run).**
1. *Share map.* Per cell over the whole window: `share` = looks with RFI detected ÷ all looks. Cells with fewer than
   30 looks are dropped.
2. *Ring.* `ring` = median share of the cells whose centres lie 100–300 km away (at least 10 cells; otherwise no
   candidate). `excess` = share − ring.
3. *Candidate.* A cell with share ≥ 0.30 and excess ≥ 0.25 whose share is at least that of each of its 8 grid
   neighbours.
4. *Fix.* Of the four 2x2 blocks that contain the candidate, take the one with the largest summed excess (negative
   excess counted as 0). The fix is the excess-weighted mean of those four cell centres, in local east and north
   kilometres. A lone lit cell gives its own centre; four equal cells give their shared corner.
5. *Stated error* `err_km`: half the diagonal between neighbouring cell centres at that place
   (0.5 × √(dx² + dy²)). At high latitude the cells are much taller than wide, so this grows from about 25 km at 30°
   to about 45 km at 70°.
6. *Baseline.* The candidate cell's own centre, with no 2x2 step.

**Known answer.** The 14 active North Warning System long-range radars (AN/FPS-117, 1215–1400 MHz) with the
coordinates in `smap-rfi.md` section 5 (Wikipedia's station table, read 31 Oct 2026). Lady Franklin Point stays out.
A site is matched to the nearest candidate fix within 100 km; a site with none is "not found".

| # | Check | Holds if | Fails if |
|---|---|---|---|
| K1 | Sites found, out of 14 | ≥ 8 | ≤ 4 |
| K2 | Median fix error over found sites | ≤ 20 km | > 35 km |
| K3 | Fix against baseline: median fix error below the median cell-centre error | lower | not lower |
| K4 | Found sites whose fix error is within that fix's `err_km` | ≥ 70% | < 50% |

Between the marks the result is "weakened". The method passes only if K1, K2 and K4 hold and K3 holds.

**Diagnostics without marks.** Per-site errors; the same run on documented L-band sites in Europe, where the flags
saturate (`smap-rfi.md` section 3) and few candidates are expected. Those positions stay in the private notes.

**What it would show.** Passing means a SMAP candidate's fix can be quoted with its `err_km` where the background is
quiet. It would not show the fix works in busy regions, nor that a candidate is a radar rather than a wideband jammer
leaking into 1400–1427 MHz.

## 2. Result

Not yet run.
