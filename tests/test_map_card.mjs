// site_src/map-card.js: the card a click opens (parts joined with section headings, no row twice, the nearest mark of
// each kind nearby, the notable place an area belongs to). Run: node tests/test_map_card.mjs
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const here = dirname(fileURLToPath(import.meta.url));
const require = createRequire(import.meta.url);
const C = require(join(here, "..", "site_src", "map-card.js"));

let bad = 0, n = 0;
const ok = (cond, what, got) => { n++; if (!cond) { bad++; console.log("FAIL", what, got === undefined ? "" : JSON.stringify(got)); } };

// compose: the first part keeps its heading row; later parts get a section row; empty parts and repeated rows drop
const card = C.compose([
  { rows: [["", "Launch site Kaunas"], ["Value", "42 of 100"]] },
  { title: "At this point", rows: [["Aircraft", 32], ["Value", "42 of 100"]] },
  { title: "Notable places", rows: [] },
  { title: "Nearby", rows: [["ROTI station", "RIGA, 0.20 TECU/min (40 km)"]] },
]);
ok(card.length === 6, "rows: 2 + section + 1 (the repeat dropped) + section + 1", card);
ok(card[2][0] === "At this point" && card[2][2] === "s", "a section row", card[2]);
ok(!card.some((r) => r[0] === "Notable places"), "an empty part has no heading");
ok(card.filter((r) => r[0] === "Value").length === 1, "a row shown once");
ok(C.compose([]) === null && C.compose([{ title: "x", rows: [] }]) === null, "nothing to say: no card");
// a part that starts the card gets no section row even with a title
ok(C.compose([{ title: "At this point", rows: [["", "Near Riga"]] }])[0][1] === "Near Riga", "first part: no section row");
// object values (the NISAR pass strip) are compared by content
ok(C.compose([{ rows: [["Passes", { strip: [1, 0] }]] }, { title: "t", rows: [["Passes", { strip: [1, 0] }]] }]).length === 1, "object rows deduplicated");

// nearby: the nearest of each kind within the radius, the clicked one left out, text built only for the rows kept
let built = 0;
const mk = (kind, x, y, text, skip) => ({ kind, label: kind.toUpperCase(), x, y, skip, text: () => { built++; return text; } });
const near = C.nearby([
  mk("sx", 10, 0, "far site"), mk("sx", 5, 0, "near site"), mk("rt", 0, 3, "station"), mk("rt", 0, 1, "clicked", true),
  mk("nis", 100, 100, "too far"),
], { x: 0, y: 0 });
ok(near.length === 2 && near[0][1] === "near site" && near[1][1] === "station", "nearest per kind, in first-seen order", near);
ok(built === 2, "text built for kept rows only", built);
ok(C.nearby([mk("sx", 40, 0, "x")], { x: 0, y: 0 }).length === 0, "outside the default radius");
ok(C.nearby([mk("sx", 40, 0, "x")], { x: 0, y: 0 }, 50).length === 1, "a radius can be given");
ok(C.nearby([{ kind: "a", label: "A", x: 0, y: 0, text: "plain" }], { x: 0, y: 0 })[0][1] === "plain", "text may be a string");

// hotRow: the notable place whose areas include the region
const places = [{ rank: 2, regions: ["r1", "r2"], kinds: ["above"] }, { rank: 5, regions: ["r9"], kinds: ["new"] }];
ok(JSON.stringify(C.hotRow(places, "r2")) === JSON.stringify(["Notable place 2", "above"]), "region in a place", C.hotRow(places, "r2"));
ok(C.hotRow(places, "r3") === null && C.hotRow(null, "r2") === null, "region in none");
ok(C.hotRow(places, "r9", (p) => "New")[1] === "New", "kinds in words");

console.log(bad ? `${bad} of ${n} checks failed` : `all ${n} checks passed`);
process.exit(bad ? 1 : 0);
