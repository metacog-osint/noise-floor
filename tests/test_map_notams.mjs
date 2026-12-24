// site_src/map-notams.js: a notice that only cancels another is left out of the list and of the count in force.
// Run: node tests/test_map_notams.mjs
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const here = dirname(fileURLToPath(import.meta.url));
const require = createRequire(import.meta.url);
const N = require(join(here, "..", "site_src", "map-notams.js"));

let bad = 0, n = 0;
const ok = (cond, what, got) => { n++; if (!cond) { bad++; console.log("FAIL", what, got === undefined ? "" : JSON.stringify(got)); } };

["NOTAM CNL.", "CNL.", "notam cnl", " CNL "].forEach((t) => ok(N.isCancel({ text: t }), "cancellation: " + t));
["GPS PRN 03 U/S", "GPS OPR UNRELIABLE.", "NOTAM CNL. REPLACED BY A0001/26", "", null].forEach((t) =>
  ok(!N.isCancel({ text: t }), "kept: " + t));

const day = { day: "2026-12-23", n: 7, groups: 4, source_note: "kept", notices: [
  { number: "A1", text: "GPS PRN 03 U/S", copies: [{ number: "A2" }, { number: "A3" }] },
  { number: "B1", text: "NOTAM CNL.", copies: [] },
  { number: "C1", text: "CNL.", copies: [{ number: "C2" }] },
  { number: "D1", text: "GPS OPR UNRELIABLE." },
] };
const s = N.shown(day);
ok(s.n === 4 && s.groups === 2, "counts without the cancellations and their copies", [s.n, s.groups]);
ok(s.notices.map((r) => r.number).join() === "A1,D1", "list without the cancellations", s.notices);
ok(s.source_note === "kept" && s.day === "2026-12-23", "the rest of the file is carried over");
ok(day.n === 7 && day.notices.length === 4, "the file as read is not changed");
ok(N.shown(null) === null, "no file");

console.log(`${n - bad}/${n} map-notams checks passed`);
process.exit(bad ? 1 : 0);
