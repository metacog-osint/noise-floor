// site_src/map-select.js: the box, the link form, the 5-aircraft floor applied to what is summed, the peak hour,
// the events that touch the box and the panel's wording. Run: node tests/test_map_select.mjs
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const here = dirname(fileURLToPath(import.meta.url));
const require = createRequire(import.meta.url);
const S = require(join(here, "..", "site_src", "map-select.js"));

let bad = 0, n = 0;
const ok = (cond, what, got) => { n++; if (!cond) { bad++; console.log("FAIL", what, got === undefined ? "" : JSON.stringify(got)); } };

// ---- the box: corners in any order, clamped, kept in the link
const b = S.box([50, 30], [40, 10]);
ok(b.s === 40 && b.n === 50 && b.w === 10 && b.e === 30, "box from corners", b);
ok(S.box([89, 0], [-89, 1]).n === 85, "latitude clamped");
ok(S.toHash(b) === "40.00,10.00,50.00,30.00", "link form", S.toHash(b));
const back = S.fromHash("40.00,10.00,50.00,30.00");
ok(back && back.s === 40 && back.e === 30, "link read back", back);
ok(S.fromHash("1,2,3") === null && S.fromHash("a,b,c,d") === null && S.fromHash("40,10,40,30") === null, "bad links refused");
ok(S.fromHash("") === null && S.fromHash(undefined) === null, "no link");

// ---- inside: the edges count; a box past 180 degrees catches cells on the far side
ok(S.inBox(b, 45, 20) && S.inBox(b, 40, 10) && !S.inBox(b, 39.9, 20) && !S.inBox(b, 45, 31), "inside and outside");
const far = S.box([60, 170], [70, 190]);
ok(S.inBox(far, 65, -175) && S.inBox(far, 65, 175) && !S.inBox(far, 65, -165), "across 180 degrees");

// ---- sums: the floor is applied to what is summed, not only to what is drawn
const cells = [
  { h: "84b", lat: 45, lon: 20, n: 20, bad: 5 },
  { h: "84a", lat: 46, lon: 21, n: 10, bad: 0 },
  { h: "84c", lat: 44, lon: 22, n: 4, bad: 4 },       // under the floor: left out of every sum
  { h: "84d", lat: 47, lon: 23, n: 3, bad: 0 },       // under the floor
  { h: "84e", lat: 10, lon: 20, n: 50, bad: 50 },     // outside the box
];
const s = S.summarise(b, cells);
ok(s.cells === 2 && s.under === 2, "cells counted and left out", s);
ok(s.visits === 30 && s.bad === 5, "visits and bad visits exclude cells under the floor", s);
ok(Math.abs(s.share - 100 * 5 / 30) < 1e-9, "share of visits", s.share);
ok(s.rows.map((r) => r.h).join() === "84a,84b", "rows sorted by cell", s.rows);
const none = S.summarise(S.box([0, 0], [1, 1]), cells);
ok(none.cells === 0 && none.share === null && none.rows.length === 0, "empty box", none);

// ---- peak hour: cell-hours under the floor and outside the box don't count; ties go to the earlier hour
const hours = Array.from({ length: 24 }, () => []);
hours[3] = [["84a", 10, 2], ["84b", 20, 3]];          // 5 inside
hours[7] = [["84a", 4, 4], ["84b", 6, 5]];            // 84a under the floor: 5 inside
hours[9] = [["84e", 30, 30]];                         // outside
hours[12] = [["84b", 8, 1]];
const inside = (h) => h === "84a" || h === "84b";
const p = S.peakHour(hours, inside);
ok(p && p.hour === 3 && p.bad === 5, "peak hour", p);
hours[15] = [["84b", 9, 6]];
ok(S.peakHour(hours, inside).hour === 15, "a larger hour wins");
ok(S.peakHour(Array.from({ length: 24 }, () => []), inside) === null, "no hour with any");
ok(S.peakHour(undefined, inside) === null, "no hour file");

// ---- events that touch the box: by the res-2 regions of the summed cells
const evs = [{ where: "a", cells: ["82x", "82y"] }, { where: "b", cells: ["82z"] }, { where: "c" }];
const t = S.touching(evs, { "82y": true });
ok(t.length === 1 && t[0].where === "a", "touching events", t);
ok(S.touching(null, {}).length === 0, "no events");

// ---- wording: aircraft-cell visits, the floor, a lower bound; no alert words
const L = S.lines(s);
ok(L[0][1].includes("2 with 5 or more aircraft") && L[0][1].includes("2 with 3 or 4 aircraft left out"), "cells line", L[0]);
ok(L[1][0] === "Aircraft-cell visits" && L[1][1] === "30", "visits line", L[1]);
ok(L[2][1] === "5 (16.7% of visits)", "bad line", L[2]);
ok(S.lines(none)[0][1].startsWith("None with 5 or more aircraft"), "empty wording");
ok(S.pct(0.04) === "under 0.1%" && S.pct(0) === "0%" && S.pct(null) === "–", "percent wording");
ok(/lower bound, not an alert/i.test(S.NOTE) && /aircraft-cell visits/.test(S.NOTE) && /not numbers of different aircraft/.test(S.NOTE), "note");
const words = (S.NOTE + JSON.stringify(L)).toLowerCase();
ok(!/\b(alert(ed)?|warning|attack|jammer|threat|icao|callsign|track)\b/.test(words.replace("not an alert", "")), "no alert or identity words", words);
ok(S.fileName("2026-12-14", "csv") === "noisefloor-2026-12-14-area.csv", "file name");

console.log(n - bad + "/" + n + " passed");
process.exit(bad ? 1 : 0);
