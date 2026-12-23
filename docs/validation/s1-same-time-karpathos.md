# Sentinel-1 peak-of-run fix, rule v2: pre-registered same-time test at Karpathos (23 Dec 2026)

**Tool:** `tools/s1_runs.py` (`--rule v2`, unchanged). **Data:** per-burst RFI rows (`bursts.jsonl`) that
`tools/s1_rfi.py run` writes from Sentinel-1 GRD annotation on Microsoft Planetary Computer. **Related:**
`docs/validation/s1-peak-of-run.md` (rule v1) and `docs/validation/s1-peak-of-run-retest.md` (rule v2, passed on the
Negev against a 2021-22 reference). Outputs carry positions and stay private (`private/s1rfi/<area>/runs.json`).

## 1. Pre-registration

Written and committed before `s1_rfi.py` fetched any burst for the windows below, and before `s1_runs.py` ran on them.
Only `s1_rfi.py search` (product counts) has been run for these windows.

**Why this test.** The v2 retest used references from 2021-22. A test needs a C-band radar with a published position
whose on-air dates overlap the passes. A Patriot battery (MIM-104; its AN/MPQ-53/65 radar works in the 4-6 GHz band,
which contains Sentinel-1's 5.405 GHz) is reported on Karpathos, Greece, for a known span of 2026:

- arrival: unloaded at the port of Pigadia, reported 3-5 Mar 2026 (Keep Talking Greece, 3 Mar 2026; Greek City Times,
  3 Mar 2026; Anadolu Agency, Mar 2026);
- departure: moved from Karpathos towards Souda, Crete, a transfer that "began on August 23, 2026" (AdriaDefense,
  24 Aug 2026). This is one source.

No source gives the battery's position on the island. Karpathos runs about 50 km north-south and 6-11 km across, so
the reference is the island's middle and its own position error is up to about 25 km along the island. A pass here
therefore shows a fix within 30 km of the island while the battery was reported there, not a fix on the battery itself.
Whether Sentinel-1's receiver sees this battery at all (beam, mode and duty cycle) is not known in advance.

**Rule.** Rule v2 exactly as in `s1-peak-of-run-retest.md` section 1 (runs of two or more flagged bursts, the peak,
the box of 0.75 burst either side, the crossing on a 0.02 degree grid with H >= 2, H >= 0.75 N and P >= 3, the core
and its mean position, stated error at least 15 km). No parameter changes.

**Areas.** All Karpathos windows use the same box, W 26.4, S 35.0, E 27.9, N 36.3 (Karpathos, Kasos, the sea between
Crete and Rhodes, and the west of Rhodes). Reference: **Karpathos, middle of the island, 35.62°N 27.16°E**.

| Area | Role | Window (UTC dates) | Why |
|---|---|---|---|
| `karpathos-on` | test | 10 Mar-20 Aug 2026 | battery reported on the island (a few days' margin each end) |
| `karpathos-before` | same-time contrast | 1 Sep 2025-28 Feb 2026 | before the battery arrived |
| `karpathos-after` | reported only | 1 Sep-20 Dec 2026 | after the reported move (one source, so no mark) |
| `control-aus-2026k` | control | 10 Mar-20 Aug 2026 | the `control-aus` box (Gibson Desert), no known emitter |

Product counts from `s1_rfi.py search` before this was written: 240 (`karpathos-on`, four geometries 131A 138D 29A
36D), 236 (`karpathos-before`), 146 (`karpathos-after`), 121 (`control-aus-2026k`).

**Marks.**

| # | Mark | Holds if |
|---|---|---|
| R1 | `karpathos-on`: nearest fix to the reference | within 30 km |
| R2 | `karpathos-on`: that fix's stated error | covers the reference, and is itself 30 km or less |
| R3 | `karpathos-on`: chance, covered cells within 30 km of any fix | 30% or less |
| S1 | `karpathos-before`: no fix meets R1 and R2 against the same reference | no such fix |
| C1 | `control-aus-2026k` | no fix at all |

**The same-time test passes** when R1, R2, R3, S1 and C1 all hold. A window with fewer than 20 passes or 2 geometries
is reported as too thin to judge, not as a pass or a fail.

**Reported without marks.** `karpathos-after` judged the same way; run and fix counts per window; each window's fixes
within their own stated error of the reference; the first and last pass dates of the runs nearest the reference.

**What a pass would and wouldn't show.** It would show that a v2 fix appeared within 30 km of Karpathos while a
Patriot battery was reported there, and not in the six months before it arrived, at a radius well below chance. It
would not locate the battery on the island, and S1 would not rule out another emitter that started in the same
months. On a pass, `S1_RUN_PASSED` may be set True so `s1-run` rows can reach C3 in the private catalog, with this
test cited; nothing about sites is published from this test alone.

**What a fail would show.** Either the method misses this emitter, or Sentinel-1 does not see it (beam pointing, mode
or duty cycle). The test can't tell these apart; `S1_RUN_PASSED` stays False.

## Sources

- Keep Talking Greece, "Greece deploys Patriot missiles on Karpathos, SE Aegean Sea", 3 Mar 2026,
  https://www.keeptalkinggreece.com/2026/03/03/patriot-battery-karpathos-greece-air-defense/
- Greek City Times, 3 Mar 2026,
  https://greekcitytimes.com/2026/03/03/greece-patriot-karpathos-frigates-cyprus-iran-crisis-2026/
- Anadolu Agency, "Greek forces deploy patriot air defense system to Karpathos island", Mar 2026,
  https://www.aa.com.tr/en/europe/greek-forces-deploy-patriot-air-defense-system-to-karpathos-island/3850872
- AdriaDefense, "Greece Moves Patriot Battery to Crete to Protect Souda Bay", 24 Aug 2026,
  https://www.adriadefense.com/greece-moves-patriot-battery-to-crete-to-protect-souda-bay/

Contains modified Copernicus Sentinel data 2025-2026.
