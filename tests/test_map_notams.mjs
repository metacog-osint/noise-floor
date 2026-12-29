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

// The plain phrase of each notice, from its own words
[["satellite", "GPS NAV PRN 03 U/S", "GPS satellite PRN 3 out of service"],
 ["satellite", "GPS NAV GLOBAL POSITION SYSTEM PSEUDO RANDOM NOISE 20 U/S", "GPS satellite PRN 20 out of service"],
 ["satellite", "NANU 2026041 SUBJ: SVN66 (PRN27) FORECAST OUTAGE JDAY 128/1800", "GPS satellite PRN 27: forecast outage"],
 ["satellite", "SUBJ: SVN78 (PRN11) UNUSABLE JDAY 177/1612", "GPS satellite PRN 11 unusable"],
 ["interference", "GNSS INTERRUPTIONS POSS WI AD AREA DUE TO JAMMING.", "Jamming"],
 ["interference", "GNSS JAMMING AND SPOOFING OCCURRENCES CAN BE EXPECTED", "Jamming and spoofing"],
 ["interference", "POTENTIAL GPS SIGNAL INTERFERENCE WITHIN DOHA FIR.", "GNSS interference"],
 ["interference", "GNSS FAILURE POSS WI AD AREA.", "GNSS interruptions or loss of signal"],
 ["interference", "GNSS UNRELIABLE WI AD AREA.", "GNSS unreliable"],
 ["interference", "GPS RAIM PREDICTION FOR: TSO-146A FDE 01 GPS RAIM OUTAGES PREDICTED", "Predicted outage of RAIM, GPS's integrity check"],
 ["interference", "UNSTABLE GBAS OPERATION DUE TO UNIDENTIFIED INTERFERENCE SOURCE.", "Interference with a GBAS landing aid"],
 ["interference", "SECURITY..UNITED STATES OF AMERICA ADVISORY DUE TO GNSS INTERFERENCE", "Safety or security advisory that mentions GNSS"],
 ["equipment", "GBAS CH 22237 U/S, GLS PROC NOT PROVIDED.", "GBAS landing aid out of service"],
 ["equipment", "GBAS CH 20731/21142: GLS 16/34 PROC NOT PROVIDED.", "Procedures that use GBAS not available"],
 ["equipment", "IAC RNP RWY 34: - APV SBAS APPROACHES ARE SUSPENDED", "SBAS approaches suspended"],
 ["equipment", "AYKV RNAV (GNSS) RWY 30 WITHDRAWN", "Change to a GNSS procedure or chart"],
 ["other", "SOMETHING ELSE", "Other notice that names GNSS"],
].forEach((c) => ok(N.phrase({ kind: c[0], text: c[1] }) === c[2], "phrase: " + c[1], N.phrase({ kind: c[0], text: c[1] })));
ok(N.phrase({ kind: "interference", text: null }) === "Notice about GNSS reception", "a notice with no text");

console.log(`${n - bad}/${n} map-notams checks passed`);
process.exit(bad ? 1 : 0);
