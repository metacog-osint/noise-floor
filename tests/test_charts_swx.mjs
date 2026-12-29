// site_src/charts-swx.js: the day rows behind the Kp and F10.7 panels on the Trends page.
// Run: node tests/test_charts_swx.mjs
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const here = dirname(fileURLToPath(import.meta.url));
const require = createRequire(import.meta.url);
const S = require(join(here, "..", "site_src", "charts-swx.js"));

let bad = 0, n = 0;
function eq(name, got, want) {
  n++;
  if (JSON.stringify(got) !== JSON.stringify(want)) { bad++; console.log(name, "\n  got ", JSON.stringify(got), "\n  want", JSON.stringify(want)); }
}

// the row shape of /data/swx/history.json and /data/swx/index.json
const history = { days: [
  { day: "2026-12-01", kp: [1, 2, 3, 4, 5.33, 6.33, 2, 1], ap: 30, f107: 150.2, definitive: true, kp_max: 6.33, g_max: 2 },
  { day: "2026-12-02", kp: [0.33, 0, 0, 0.67, 0.67, 1.33, 1, 0.67], ap: 2, f107: null, definitive: true, kp_max: 1.33, g_max: 0 },
  { day: "2026-12-04", kp: [1, 2, 1.33, 1.33, 4.67, 1.33, 0.33, 0.67], ap: 5, f107: 121.2, definitive: false, kp_max: 4.67, g_max: 1 },
  { day: "2026-12-05", kp: [null, 2.33, null, 1, null, null, null, null], f107: 119.0, definitive: false },   // no kp_max, no g_max
  { day: "2026-12-06", kp: [null, null, null, null, null, null, null, null], ap: null, f107: null, definitive: false, kp_max: null, g_max: null },
  { day: "2026-12-07", kp: [0, 0, 0, 0, 0, 0, 0, 0], ap: 0, f107: 70, definitive: true, kp_max: 0, g_max: 0 },
] };
const index = { days: [
  { day: "2026-12-04", complete: true, g_max: 0, kp_max: 4.33, f107: 121.0 },          // the history file wins
  { day: "2026-12-06", complete: true, g_max: 3, kp_max: 7.0, f107: 130.0 },           // fills a day the history file has no values for
  { day: "2026-12-08", complete: true, g_max: 0, kp_max: 2.33, f107: 119.0 },
  { day: "2026-12-09", complete: false, g_max: 1, kp_max: 5.0, f107: null },
] };
const days = ["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-05", "2026-12-06", "2026-12-07", "2026-12-08", "2026-12-09"];
const R = S.rows(days, history, index);

eq("one row per day asked for, in order", R.map((r) => r.day), days);
eq("a settled GFZ day", R[0], { day: "2026-12-01", kp: 6.33, g: 2, f107: 150.2, kpFrom: "gfz", f107From: "gfz", complete: true });
eq("F10.7 missing is a gap, not zero", [R[1].f107, R[1].f107From, R[1].kp], [null, null, 1.33]);
eq("a day in neither file is a gap", R[2], { day: "2026-12-03", kp: null, g: null, f107: null, kpFrom: null, f107From: null, complete: true });
eq("the history file wins over the index", [R[3].kp, R[3].g, R[3].f107, R[3].kpFrom], [4.67, 1, 121.2, "gfz-preliminary"]);
eq("without kp_max the largest window is used, and no level is made up", [R[4].kp, R[4].g, R[4].kpFrom], [2.33, null, "gfz-preliminary"]);
eq("a history row with no values is filled from the index", R[5], { day: "2026-12-06", kp: 7, g: 3, f107: 130, kpFrom: "noaa", f107From: "noaa", complete: true });
eq("a real zero stays zero", [R[6].kp, R[6].g, R[6].f107], [0, 0, 70]);
eq("a day only in the index", R[7], { day: "2026-12-08", kp: 2.33, g: 0, f107: 119, kpFrom: "noaa", f107From: "noaa", complete: true });
eq("a day that has not ended", R[8], { day: "2026-12-09", kp: 5, g: 1, f107: null, kpFrom: "noaa", f107From: null, complete: false });

// missing files and missing keys never throw
eq("no index file", S.rows(["2026-12-08", "2026-12-01"], history, null).map((r) => [r.kp, r.f107]), [[null, null], [6.33, 150.2]]);
eq("no history file", S.rows(["2026-12-01", "2026-12-08"], false, index).map((r) => [r.kp, r.kpFrom]), [[null, null], [2.33, "noaa"]]);
eq("empty files", S.rows(["2026-12-01"], {}, { days: [null, {}, { day: 5 }] }).map((r) => r.kp), [null]);
eq("no days", S.rows(null, history, index), []);
eq("text where a number belongs is a gap", S.rows(["d"], { days: [{ day: "d", kp_max: "5", f107: "120", g_max: "1" }] }, null)[0],
  { day: "d", kp: null, g: null, f107: null, kpFrom: null, f107From: null, complete: true });

// NOAA's level names
eq("levels", [0, 1, 2, 3, 4, 5, null, 6].map(S.gLabel), ["", "G1 (Minor)", "G2 (Moderate)", "G3 (Strong)", "G4 (Severe)", "G5 (Extreme)", "", ""]);

// what is said beside a value
eq("notes", [S.note(R[0], "kp"), S.note(R[3], "kp"), S.note(R[3], "f107"), S.note(R[7], "kp"), S.note(R[8], "kp"), S.note(R[2], "kp")],
  ["", "preliminary", "", "from NOAA", "from NOAA, day not complete", ""]);
eq("values from", R.map(S.fromText),
  ["GFZ", "Kp: GFZ", "–", "GFZ (Kp preliminary)", "GFZ (Kp preliminary)", "NOAA", "GFZ", "NOAA", "Kp: NOAA (day not complete)"]);
eq("mixed sources", S.fromText({ kpFrom: "gfz", f107From: "noaa", complete: true }), "Kp: GFZ; F10.7: NOAA");

// the credit line's facts
eq("summary", S.summary(R), { kpDays: 8, f107Days: 6, preliminary: { from: "2026-12-04", to: "2026-12-05", days: 2 },
  noaa: ["2026-12-06", "2026-12-08", "2026-12-09"], open: ["2026-12-09"] });
eq("summary of nothing", S.summary([]), { kpDays: 0, f107Days: 0, preliminary: null, noaa: [], open: [] });

// a round axis top that holds the largest value
eq("axis tops", [0, 87, 100, 100.1, 249.7, 300, 400.7, 1500].map(S.axisTop), [100, 100, 100, 200, 300, 300, 600, 1600]);

// the Hp30 panel's rows: the row shape of /data/swx/hp30-daily.json
const hpFile = { days: [
  { day: "2026-12-01", hp30_max: 7.0, hp30_mean: 4.875, n: 48 },
  { day: "2026-12-02", hp30_max: 10.333, hp30_mean: 3.333, n: 48 },     // open-ended above 9
  { day: "2026-12-04", hp30_max: 0, hp30_mean: 0, n: 48 },              // a measured zero is a value
  { day: "2026-12-05", hp30_max: 5.0, hp30_mean: 2.983, n: 20 },        // a day still filling
  { day: "2026-12-06", hp30_max: null, hp30_mean: null, n: 0 },
  { day: "2026-12-07", hp30_max: 2.667, hp30_mean: 1.243 },             // no count of values
] };
const HD = ["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-05", "2026-12-06", "2026-12-07"];
const HR = S.hpRows(HD, hpFile);
eq("hp: one row per day asked for", HR.map(r => r.day), HD);
eq("hp: a full day", HR[0], { day: "2026-12-01", max: 7.0, mean: 4.875, n: 48, complete: true });
eq("hp: above 9 is kept as it is", HR[1].max, 10.333);
eq("hp: a day the file lacks is a gap", HR[2], { day: "2026-12-03", max: null, mean: null, n: null, complete: true });
eq("hp: zero is a value", [HR[3].max, HR[3].complete], [0, true]);
eq("hp: a day still filling", HR[4], { day: "2026-12-05", max: 5.0, mean: 2.983, n: 20, complete: false });
eq("hp: a null value is a gap", HR[5].max, null);
eq("hp: no count is not complete", [HR[6].n, HR[6].complete], [null, false]);
eq("hp: no row carries a G level", HR.some(r => "g" in r), false);
eq("hp: no file", S.hpRows(["2026-12-01"], null), [{ day: "2026-12-01", max: null, mean: null, n: null, complete: true }]);
eq("hp notes", HR.map(S.hpNote), ["", "", "", "", "from 20 of the day's 48 values", "", "not all of the day's 48 values"]);
eq("hp summary", S.hpSummary(HR), { days: 5, partial: ["2026-12-05", "2026-12-07"] });
eq("hp summary of nothing", S.hpSummary([]), { days: 0, partial: [] });
eq("hp axis tops", [0, 6.333, 9, 9.333, 10, 12, 12.1].map(S.hpTop), [9, 9, 9, 12, 12, 12, 15]);

console.log(bad ? `test_charts_swx: ${bad} problem(s)` : `test_charts_swx: ok (${n} checks)`);
process.exit(bad ? 1 : 0);
