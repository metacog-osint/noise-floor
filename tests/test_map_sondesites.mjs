// site_src/map-sondesites.js: the weather balloon launch sites layer (which sites are drawn, dot sizes, the dot under a
// pointer, the tip's words and the layer's note). Run: node tests/test_map_sondesites.mjs
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const here = dirname(fileURLToPath(import.meta.url));
const require = createRequire(import.meta.url);
const S = require(join(here, "..", "site_src", "map-sondesites.js"));

let bad = 0, n = 0;
const ok = (cond, what, got) => { n++; if (!cond) { bad++; console.log("FAIL", what, got === undefined ? "" : JSON.stringify(got)); } };

const feat = (lon, lat, p) => ({ type: "Feature", geometry: { type: "Point", coordinates: [lon, lat] }, properties: p });
const fc = {
  type: "FeatureCollection", made: "2026-12-16T16:10:33Z", heard_days: ["2026-12-08", "2026-12-14"],
  credit: "Launch sites and flights heard: SondeHub (sondehub.org) and its receiver operators, CC BY-SA 2.0.",
  features: [
    feat(20, 10, { wmo: "1", name: "High", country: "XX", value: 90, rank: 1, launching: true, heard_by_sondehub: false, heard: 0,
                   aircraft_cover: 0.05, measured: 0.9, measured_km: 70, suspected: 0, area: null, area_km: null }),
    feat(30, 10, { wmo: "2", name: "Heard", country: "YY", value: 40, rank: 5, launching: true, heard_by_sondehub: true, heard: 7,
                   aircraft_cover: 0.4, measured: 0, measured_km: 900, suspected: 0.5, area: "Gulf", area_km: 200 }),
    feat(40, 10, { wmo: "3", name: "Low", value: 5, rank: 50, launching: true, heard_by_sondehub: null, heard: null,
                   aircraft_cover: 0.9, measured: 0, measured_km: 900, suspected: 0, area: null, area_km: null }),
    feat(50, 10, { wmo: "4", name: "Closed", value: 95, rank: null, launching: false, heard_by_sondehub: false }),
  ],
};

// which sites: launching only, lowest value first (the highest drawn on top)
const s = S.sites(fc);
ok(s.length === 3, "launching sites only", s.length);
ok(s.map((x) => x.p.wmo).join() === "3,2,1", "lowest value first", s.map((x) => x.p.wmo));
ok(S.sites(null).length === 0 && S.sites({}).length === 0, "no file: no sites");

// sizes grow with value and stay in bounds
ok(S.radius(0) < S.radius(40) && S.radius(40) < S.radius(100), "radius grows with value");
ok(S.radius(-5) === S.radius(0) && S.radius(250) === S.radius(100), "radius clamped");

// zoomed out the dots shrink, to half at most
ok(S.scale(1) === 0.5 && S.scale(4) === 1 && S.scale(9) === 1 && S.scale(2.5) === 0.5, "scale by zoom");
ok(S.marks(S.sites(fc), (a, b) => ({ x: b, y: a }), 1)[0].r === S.radius(5) * 0.5, "marks take the zoom");

// the dot under a pointer
const cp = (lat, lon) => ({ x: lon * 10, y: lat * 10 });
const m = S.marks(s, cp);
ok(S.at(m, { x: 202, y: 101 }).s.p.wmo === "1", "pointer on the high-value site");
ok(S.at(m, { x: 250, y: 100 }) === null, "pointer between sites");

// the tip
const tip = (w) => S.describe(s.find((x) => x.p.wmo === w), fc);
const row = (t, k) => (t.find((r) => r[0] === k) || [])[1];
ok(tip("1")[0][1].includes("High (XX)") && tip("1")[0][1].includes("WMO 1"), "title names the site", tip("1")[0]);
ok(row(tip("1"), "Value") === "90 of 100, rank 1", "value and rank", row(tip("1"), "Value"));
ok(row(tip("1"), "SondeHub hears it").startsWith("no: a receiver"), "not heard: a receiver would be needed", row(tip("1"), "SondeHub hears it"));
ok(row(tip("2"), "SondeHub hears it").startsWith("7 flights in 7 days (2026-12-08 to 2026-12-14)"), "heard: flights and days", row(tip("2"), "SondeHub hears it"));
ok(row(tip("3"), "SondeHub hears it").startsWith("not checked"), "null: not checked", row(tip("3"), "SondeHub hears it"));
ok(row(tip("1"), "Nearest interference") === "measured 70 km away", "measured nearby", row(tip("1"), "Nearest interference"));
ok(row(tip("2"), "Nearest interference") === "suspected: Gulf, 200 km away", "suspected area", row(tip("2"), "Nearest interference"));
ok(row(tip("3"), "Nearest interference") === "none within 700 km", "nothing near", row(tip("3"), "Nearest interference"));
// the file names its areas (sonde-sites.json "areas"): the tip uses the name, never the id
const named = { ...fc, areas: [{ id: "black-sea", name: "Black Sea", box: [40.5, 27.0, 47.5, 42.0] }] };
const bs = { p: { ...s.find((x) => x.p.wmo === "2").p, area: "black-sea", area_km: 224 } };
ok(row(S.describe(bs, named), "Nearest interference") === "suspected: Black Sea, 224 km away", "area id to its name", row(S.describe(bs, named), "Nearest interference"));
ok(S.areaName(named, "korea") === "korea" && S.areaName(null, "gulf") === "gulf", "an area the file doesn't name keeps its id");
ok(tip("1").some((r) => /not a measurement/.test(r[1])), "says it is a score, not a measurement");

// the note: counts, credit
const note = S.note(fc);
ok(note.includes("3 launching") && note.includes("(1 of 3)"), "note counts", note);
ok(note.includes("CC BY-SA 2.0") && note.includes("SondeHub"), "note carries SondeHub's credit");
ok(S.note(null).includes("loading"), "note while loading");

console.log(bad ? `${bad} of ${n} checks failed` : `all ${n} checks passed`);
process.exit(bad ? 1 : 0);
