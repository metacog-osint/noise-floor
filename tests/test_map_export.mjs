// site_src/map-export.js: which cells are exported, the credit in every file, rings across 180 degrees and the
// text layout of the picture. Run: node tests/test_map_export.mjs
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const here = dirname(fileURLToPath(import.meta.url));
const require = createRequire(import.meta.url);
const X = require(join(here, "..", "site_src", "map-export.js"));

let bad = 0, n = 0;
const ok = (cond, what, got) => { n++; if (!cond) { bad++; console.log("FAIL", what, got === undefined ? "" : got); } };

// ---- only coloured cells: none under the floor, none without a value
ok(X.row("jam", "a", [1, 2], null) === null, "no reading");
ok(X.row("jam", "a", [1, 2], { cls: "low", share: null, n: 4, bad: 2 }) === null, "under the floor");
ok(X.row("chg", "a", [1, 2], { cls: "low", share: null, n: 9, bad: 0, nobase: true }) === null, "no usual share");
const r = X.row("jam", "841f", [54.123456, 20.5], { cls: 1, share: 8.333333, n: 24, bad: 3, today: 8.333333 });
ok(r.aircraft === 24 && r.degraded === 3 && r.share_pct === 8.33 && r.lat === 54.1235, "row", r);
const c = X.row("chg", "a", [1, 2], { cls: 0, share: 6, n: 20, bad: 3, today: 10, usual: 4 });
ok(c.share_pct === 10 && c.usual_share_pct === 4 && c.change_points === 6, "change row", c);
const m = X.row("miss", "a", [1, 2], { cls: 2, share: 60, n: 4, bad: 0, usual: 10, today: 4 });
ok(m.aircraft === 4 && m.usual_aircraft === 10 && m.fewer_pct === 60, "fewer-aircraft row", m);

// ---- every file carries the credit
const meta = { day: "2026-10-26", measure: "jam", label: "Severe GPS error", note: "A lower bound, not an alert." };
const csv = X.csv(meta, [r]);
ok(csv.startsWith("# Contains data derived from adsb.lol (ODbL 1.0)\n"), "csv credit", csv.slice(0, 80));
ok(csv.includes("\nh3,lat,lon,aircraft,degraded,share_pct\n841f,54.1235,20.5,24,3,8.33\n"), "csv rows", csv);
const gj = JSON.parse(X.geojson(meta, [r], () => [[20, 54], [21, 54], [21, 55], [20, 54]]));
ok(gj.attribution === X.CREDIT && /odbl/.test(gj.license) && gj.day === meta.day, "geojson credit", gj.attribution);
ok(gj.features.length === 1 && gj.features[0].properties.h3 === "841f" && !("lat" in gj.features[0].properties), "feature");
ok(X.fileName(meta, "csv") === "noisefloor-2026-10-26-jam.csv", "file name");

// ---- rings: closed, and one piece across 180 degrees
const a = X.ring([[179.9, 10], [-179.9, 10], [-179.9, 10.2]]);
ok(a.length === 4 && a[1][0] === 180.1 && a[3][0] === 179.9, "antimeridian ring", JSON.stringify(a));

// ---- layout: no line or legend row wider than the space
const width = (t) => t.length * 7;
ok(X.wrap("one two three four five six", 70, width).every((l) => width(l) <= 70), "wrap");
const rows = X.flow([{ text: "Under 2%" }, { text: "25% or more" }, { text: "Thin coverage (few aircraft heard)" }], 260, width);
ok(rows.length > 1 && rows.every((row) => row.every((p) => p.x + 22 + width(p.item.text) <= 260)), "legend flow", JSON.stringify(rows));

console.log(n - bad + "/" + n + " passed");
process.exit(bad ? 1 : 0);
