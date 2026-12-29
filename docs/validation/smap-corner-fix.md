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

## 2. Result (run 21 Dec 2026): passes

The window held 31 days, 18 Nov–19 Dec 2026 (one day missing). The rule gave 1,366 candidates worldwide, 36 of them
inside the sites' box widened by 2 degrees (section 5 of `smap-rfi.md`). Tied neighbouring cells pick the same 2x2 block,
so candidates sharing a fix (within 1 km) are kept once; the first run, before that step, gave 1,448 and the same
per-site numbers.

| # | Check | Result | Verdict |
|---|---|---|---|
| K1 | Sites found | **14 of 14** | **holds** (≥ 8) |
| K2 | Median fix error | **7.3 km** | **holds** (≤ 20 km) |
| K3 | Against the cell centre | 7.3 km against **28.9 km** | **holds** |
| K4 | Within `err_km` | **14 of 14** (100%) | **holds** (≥ 70%) |

**Per site** (fix error / cell-centre error / stated `err_km`, km):

| Site | Fix | Centre | `err_km` |
|---|---|---|---|
| Point Barrow | 5.9 | 43.5 | 47.0 |
| Oliktok | 4.7 | 44.4 | 45.3 |
| Barter Island | 5.9 | 12.7 | 45.3 |
| Cape Lisburne | 1.5 | 40.0 | 42.4 |
| Shingle Point | 6.9 | 41.3 | 43.7 |
| Cape Parry | 10.2 | 10.8 | 45.3 |
| Cambridge Bay | 10.6 | 19.8 | 43.7 |
| Shepherd Bay | 8.3 | 30.8 | 42.4 |
| Hall Beach | 7.7 | 26.9 | 42.4 |
| Dewar Lakes | 3.2 | 15.1 | 42.4 |
| Cape Dyer | 11.7 | 36.6 | 39.1 |
| Brevoort Island | 6.1 | 39.4 | 35.9 |
| Saglek | 18.9 | 2.0 | 31.5 |
| Cartwright | 16.0 | 11.1 | 28.8 |

**Diagnostics (after the check; they don't change the verdict).**
- *Chance.* 36 candidates over about 14 million km² put a candidate within 100 km of a random point about 8% of the
  time; a chance match would sit tens of kilometres off, not 2–19 km.
- *Other candidates.* 21 of the 36 lie more than 150 km from every site. They are not identified here.
- *The stated error is loose.* The largest fix error was 18.9 km, under half of most `err_km` values. A tighter
  error needs its own test.
- *Busy regions.* Two documented L-band sites in southern Europe, where the 100–300 km ring reads 0.50 and 0.66: one fix
  4 km off, the other 62 km off and outside its `err_km`. In busy regions the fix is not trusted.

**What this shows.** Where the background is quiet, a SMAP candidate's 2x2 fix places a long-range L-band radar
within about 20 km, three to four times closer than the cell centre, and inside its stated `err_km` at every site.
The emitter catalog grades such fixes C3 only where the ring reads 0.05 or less, the busiest ring in this test
(0.005–0.049); candidates with busier rings stay C2 until a test covers them.

**What it doesn't show.**
- That the fix works where the ring is busy (Europe, western Russia, East Asia).
- That a candidate is a radar: a wideband jammer leaking into 1400–1427 MHz would look the same.
- That it is blind: the North Warning System sites were already known to be heard (`smap-rfi.md` section 5). The
  test was blind to position only.
