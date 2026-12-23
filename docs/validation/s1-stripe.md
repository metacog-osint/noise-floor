# Sentinel-1 stripe fix: pre-registered location test (23 Dec 2026)

**Tool:** `tools/s1_stripes.py` (commands `fetch`, `fix`, `test`). **Tests:** `tests/test_s1_stripes.py` (synthetic
images). **Data:** Sentinel-1 GRD VH measurement COGs on Microsoft Planetary Computer, read at a 1/32 overview (about
320 m pixels) with each product's ground control points, plus the per-burst RFI rows (`bursts.jsonl`) and runs of
`tools/s1_runs.py`. **Related:** `docs/validation/s1-peak-of-run.md` (the run method this one refines; it failed on its
stated error), Bellingcat's Radar Interference Tracker (github.com/bellingcat/sar-interference-tracker, MIT), which
shows the stripes in a monthly VH maximum composite but has no location step. Outputs carry positions and stay private
(`private/s1rfi/<area>/stripes.json`).

## 1. Pre-registration

Written and committed before `s1_stripes.py fix` or `test` was run on either test area or the control. Before this
was written, the code was smoke-run on Voronezh oblast (a reported-only area, not a test area) to check that it works,
and one Negev image (the pass of the run nearest the Negev reference) was viewed as a raw row profile with no temporal
reference: no stripe stood out against terrain, which is why the method uses a per-geometry median. The test areas'
runs, the peak-of-run fixes and their distances from the references are known (`s1-peak-of-run.md` section 2); the
image anomalies, stripes and stripe fixes are not.

**Question.** Does the image stripe of each RFI run, crossed between geometries, place the emitter within a stated
error, where the run's burst box (about 30 km along track) did not?

**Method (fixed before the run; constants in `tools/s1_stripes.py`).**
1. *Gate.* The runs of `s1_runs.py` (two or more consecutive RFI-flagged bursts in one subswath), unchanged.
2. *Image.* The VH COG of the pass's product at a 1/32 overview; dB = 20 log10(DN); pixel positions by linear
   interpolation of the GCP grid.
3. *Reference.* Per geometry, the median over its passes of each pass's mean dB in 0.005 degree cells, where at least
   5 passes have the cell. Anomaly = pixel dB minus its cell's reference.
4. *Profile.* Inside the run's burst footprints, the median anomaly of each image row (at least 5 pixels), as a 3-row
   running mean.
5. *Null and stripe.* The null is the same peak measured in up to 4 windows per pass and subswath of unflagged
   consecutive bursts, as long as the area's median run, at random (seed 0). A run has a stripe when its profile peak
   is above the null's 95th percentile (at least 20 null windows needed).
6. *Band.* The stripe row across the run's footprint, widened along track by the half-width (rows at or above half the
   peak, at least 0.5 km) plus a pointing allowance of 2 km.
7. *Crossing and fix.* `s1_runs.crossing` on a 0.01 degree grid with its rule unchanged (H >= 2 geometries,
   H >= 0.75 N, P >= 3 passes; fix = mean of the core). *Stated error* `err_km`: that function's core rule (farthest
   core cell plus half a cell, at least 3 km), and at least the widest band through the fix's half-width.

**Known answer** (as `s1-peak-of-run.md`; Bellingcat, Ollie Ballinger, "Radar Interference Tracker", 11 Feb 2022): the
RNIIRS radome at Rostov-on-Don, 47.3544°N 39.7834°E; the "Dimona Radar Facility" pin in the Negev, 30.9685°N
35.0971°E. Documented in 2021-2022, not in the weeks of the data; no same-time documented C-band radar was found
(`s1-peak-of-run.md` section 4).

| # | Mark (per test area) | Holds if |
|---|---|---|
| R1 | Nearest fix to the reference | within 30 km |
| R2 | That fix's stated error | covers the reference, and is itself 30 km or less |
| R3 | Chance: covered cells within 30 km of any fix | 30% or less |

An area passes when R1, R2 and R3 all hold. **The method passes** when Rostov-on-Don (20 Jul-20 Oct 2026) or the Negev
(same window) passes, **and** the quiet control (Gibson Desert, Western Australia) has no fix.

**Reported without marks.** Voronezh oblast; per area, images read, runs, stripes, the null threshold, fixes and
median stated error; the stripe fix nearest each reference against the peak-of-run fix (12.4 km and 6.7 km).

**What a pass would show, and what it would not.** As for the run method: agreement with a documented site, with its
stated error, in an area busy with C-band RFI. The references aren't same-time, so stripe rows would stay C1-C2 in the
emitter catalog, and nothing about sites is published.

## 2. Result (run 23 Dec 2026): fails

The rule ran unchanged. All 360 products of the three areas were read (186 Rostov-on-Don, 118 Negev, 56 control),
none failed, and the whole run took about 10 minutes.

| Area (role) | Runs (measured) | Null 95th pct | Stripes | Fixes | Nearest fix to reference | Its stated error | R1 | R2 | R3 (chance) | Area |
|---|---|---|---|---|---|---|---|---|---|---|
| Rostov-on-Don, Jul-Oct 2026 (test) | 381 (361) | 10.3 dB | 7 | **0** | none | - | **fails** | fails | holds (0) | fail |
| Negev, Jul-Oct 2026 (test) | 246 (215) | 0.97 dB | 36 | 4 | **83.5 km** | 20.8 km | **fails** | fails | holds (0.051) | fail |
| Gibson Desert (control) | 0 | 1.6 dB | 0 | **0** | - | - | - | - | - | **pass** |
| Voronezh oblast (reported; smoke run before the test) | 45 (43) | 2.4 dB | 7 | 0 | - | - | - | - | - | - |

**Verdict: the method fails as pre-registered.** Neither test area has a fix within 30 km of its reference. Both are
further than the peak-of-run fixes from the same runs (12.4 km and 6.7 km).

## 3. Diagnostics (after the result; they don't change the verdict)

- **At a 1/32 overview, the runs barely show in the image.** The median run's peak anomaly is 0.28 dB in the Negev
  and 1.0 dB at Rostov-on-Don. Unflagged windows reach similar values. In the Negev, the stripes that passed the null
  were broad, low rises: their half-widths ran 4-87 km, not the narrow rows the method assumed.
- **Rostov-on-Don's null is high (10.3 dB).** Unflagged windows there include large transient brightening, most
  likely wind on the Sea of Azov and the Don delta (not checked). So only the brightest 7 of 361 runs passed.
- **The Negev stripe that crosses the reference most closely** (geometry 21D, IW3) lies 2.8 km from it along track,
  but its band is 21 km wide, and most bands crossing the reference lie 75-110 km away.
- **What this does not test.** The full-resolution image (about 10 m, 32 times as many rows) or VV. Bellingcat's stripes
  are seen in full-resolution maximum composites. Reading the full VH band costs about 400 MB a product, or about
  150 GB for these areas. That would have to run in Actions, and the 1/32 result gives no sign it would pass.

**Disposition.** The stripe port is dropped as a fix method at overview resolution. `s1_stripes.py` stays as the
measured record of this test. It feeds nothing into the emitter catalog.
