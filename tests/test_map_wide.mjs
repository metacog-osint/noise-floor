// site_src/map-wide.js: larger cells when zoomed out. The floor and the "one affected aircraft" rule hold in every part
// of the sum, the value is weighted by aircraft, and the hour replay keeps the smaller cells. Run: node tests/test_map_wide.mjs
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const here = dirname(fileURLToPath(import.meta.url));
const require = createRequire(import.meta.url);
const W = require(join(here, "..", "site_src", "map-wide.js"));

let bad = 0, n = 0;
const ok = (cond, what, got) => { n++; if (!cond) { bad++; console.log("FAIL", what, got === undefined ? "" : JSON.stringify(got)); } };
const near = (a, b) => Math.abs(a - b) < 1e-9;
const B = [2, 5, 10, 25];
const cell = (count, degraded) => count < 5 ? { cls: "low", share: null, n: count, bad: degraded }
  : { share: 100 * Math.max(degraded - 1, 0) / count, n: count, bad: degraded };
const roll = (list) => W.rollup("jam", B, list.map(([p, a, d]) => ({ p, e: a === null ? null : cell(a, d) })));

// ---- when it applies
ok(W.on(true, 3.5, "jam", -1) && W.on(true, 1, "chg", -1), "on when chosen and zoomed out");
ok(!W.on(false, 2, "jam", -1), "off unless chosen");
ok(!W.on(true, 4, "jam", -1) && !W.on(true, 7, "jam", -1), "off from zoom 4");
ok(!W.on(true, 2, "spf", -1), "not in the spoofing view");
ok(!W.on(true, 2, "jam", 0) && !W.on(true, 2, "jam", 13), "not for a replayed hour, midnight included");

// ---- weighted by aircraft, not an average of shares: 4 of 5 beside 0 of 95 is 4%, not 40%
let r = roll([["a", 5, 5], ["a", 95, 0]]);
ok(near(r.a.share, 4) && r.a.cls === 0 && r.a.n === 100 && r.a.bad === 5 && r.a.kids === 2, "pooled share", r.a);
ok(near(r.a.worst, 80), "highest smaller cell kept", r.a);

// ---- one affected aircraft that crosses seven cells colours none of them, nor the larger cell
r = roll(Array.from({ length: 7 }, () => ["a", 6, 1]));
ok(r.a.share === 0 && r.a.cls === "quiet", "one affected aircraft per cell never colours", r.a);

// ---- the floor: cells under 5 aircraft add nothing, even when several would pass it together
r = roll([["a", 4, 4], ["a", 4, 4], ["a", 10, 0], ["b", 4, 4], ["b", 3, 3], ["c", null, 0]]);
ok(r.a.n === 10 && r.a.share === 0 && r.a.kids === 1, "cells under the floor left out of the sum", r.a);
ok(r.b.cls === "low" && r.b.share === null, "only cells under the floor: low coverage", r.b);
ok(!("c" in r), "nothing drawn where nothing was drawn");

// ---- one smaller cell reads the same alone or rolled up, at each class edge
[[100, 2, "quiet"], [100, 3, 0], [100, 6, 1], [100, 11, 2], [100, 26, 3]].forEach(([a, d, cls]) =>
  ok(roll([["a", a, d]]).a.cls === cls, "class of " + d + " in " + a, roll([["a", a, d]]).a));

// ---- change from usual, and fewer aircraft than usual
r = W.rollup("chg", [5, 10, 25, 50], [{ p: "a", e: { share: 20, usual: 10, today: 30, n: 11, bad: 4.3 } }, { p: "a", e: { cls: "low", share: null, n: 50, bad: 9, nobase: true } }]);
ok(near(r.a.usual, 10) && near(r.a.share, 30 - 10) && r.a.n === 11, "change: a cell with no usual level adds nothing", r.a);
r = W.rollup("miss", [30, 50, 70, 90], [{ p: "a", e: { share: 100, usual: 20, n: 0, bad: 0 } }, { p: "a", e: { share: 0, usual: 60, n: 60, bad: 0 } }]);
ok(near(r.a.share, 25) && r.a.cls === "quiet", "fewer aircraft: sums against sums", r.a);
r = W.rollup("miss", [30, 50, 70, 90], [{ p: "a", e: { share: 100, usual: 20, n: 0, bad: 0 } }]);
ok(r.a.share === 100 && r.a.cls === 3, "no aircraft at all", r.a);

// ---- aircraft with unknown accuracy: counted beside the sum, from the same smaller cells, and never in the share
const plain = W.rollup("jam", B, [{ p: "a", e: cell(50, 6) }, { p: "a", e: cell(4, 4) }]).a;
r = W.rollup("jam", B, [{ p: "a", e: cell(50, 6), u: 1200 }, { p: "a", e: cell(4, 4), u: 9 }]);
ok(r.a.unknown === 1200 && r.a.share === plain.share && r.a.n === plain.n, "unknown accuracy kept out of the share", r.a);
const has = (m, o) => W.lines(m, o).filter((x) => x[0] === "Accuracy unknown");
ok(has("jam", r.a).length === 1 && has("jam", r.a)[0][1] === "1,200 more heard, not in the counts here", "unknown accuracy row", W.lines("jam", r.a));
ok(!has("acc", r.a).length && !has("jam", plain).length, "no row for the 10 m measure, or with none");
ok(!W.unknownRow("jam", undefined).length && !W.unknownRow("jam", null).length, "no row from a file made before the count");

// ---- the words
const words = JSON.stringify(W.lines("jam", roll([["a", 5, 5], ["a", 95, 0]]).a)) + JSON.stringify(W.lines("jam", roll([["b", 4, 4]]).b)) + W.NOTE;
ok(/4\.0%/.test(words) && /80\.0%/.test(words) && /low coverage/.test(words), "tooltip values", words);
ok(!/\b(hex|alert|jammer|source|smooth\w*)\b/i.test(words), "plain words", words);

console.log(n - bad + "/" + n + " passed");
process.exit(bad ? 1 : 0);
