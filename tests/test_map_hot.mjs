// site_src/map-hot.js: the notable places' marks (where they sit, which one a pointer is on), the tip's words and the
// empty-day lines. Run: node tests/test_map_hot.mjs
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const here = dirname(fileURLToPath(import.meta.url));
const require = createRequire(import.meta.url);
const N = require(join(here, "..", "site_src", "map-hot.js"));

let bad = 0, n = 0;
const ok = (cond, what, got) => { n++; if (!cond) { bad++; console.log("FAIL", what, got === undefined ? "" : JSON.stringify(got)); } };

const places = [
  { rank: 1, lat: 10, lon: 20, label: "Doha (Qatar)", kinds: ["new", "spoofing"], reasons: ["New: GPS interference ...", "Spoofing above ..."],
    unusual: "Not seen here on any of the previous 30 days.", lanes: ["Aircraft GPS reports (ADS-B)", "An hourly anomaly event"] },
  { rank: 4, lat: 11, lon: 20, kinds: ["ended"], reasons: ["Ended: ..."], unusual: "", lanes: ["Aircraft GPS reports (ADS-B)"] },
];
const cp = (lat, lon) => ({ x: lon * 10, y: lat * 10 });
const m = N.marks(places, cp);
ok(m.length === 2 && m[0].x === 200 && m[0].y === 100, "marks in container pixels", m);
ok(m[0].r > m[1].r, "the top three are larger");
ok(N.at(m, { x: 205, y: 104 }).p.rank === 1, "pointer on mark 1");
ok(N.at(m, { x: 200, y: 108 }).p.rank === 4 || N.at(m, { x: 200, y: 108 }).p.rank === 1, "overlap: the nearest");
ok(N.at(m, { x: 260, y: 100 }) === null, "pointer away from every mark");
ok(N.at([], { x: 0, y: 0 }) === null, "no marks");

const d = N.describe(places[0]);
ok(d.prose === true, "tip set as sentences");
ok(d[0][1] === "Notable place 1 · Doha (Qatar)", "tip head", d[0]);
ok(d[1][1] === "New · Spoofing above usual", "what changed", d[1]);
ok(d[2][0] === "Why it is listed" && d[3][0] === "", "reasons, the first labelled", d.slice(2, 4));
ok(d.some((r) => r[0] === "Measured by" && r[1].includes("anomaly event")), "the measurements behind it");
ok(/not a warning or a prediction/.test(d[d.length - 1][1]), "never a warning");
ok(N.name(places[1]) === "11.0°N 20.0°E", "unnamed place: coordinates", N.name(places[1]));

ok(/No ranking for this day yet/.test(N.empty(null, null)), "no file");
ok(/Nothing moved far enough/.test(N.empty(null, { places: [], baseline_days: 30 })), "quiet day");
ok(/only 4 earlier days/.test(N.empty(null, { places: [], baseline_days: 4 })), "short history named");
ok(N.empty(null, { places: [{}] }) === "", "a day with places");

// the "unusual" line is left out of the list when the reason shown already says it
ok(N.repeats({ kinds: ["spoofing"], reasons: ["Spoofing above its usual level: ..."] }), "one kind: said once");
ok(!N.repeats({ kinds: ["growing", "spread", "spoofing"], reasons: ["Growing: ..."] }), "the line is about spoofing, the reason about growth");
ok(!N.repeats({ kinds: ["spread", "spoofing"], reasons: ["Spread: ..."] }), "spoofing leads the line, not the reasons");
ok(!N.repeats({ kinds: ["new"], reasons: [] }), "no reason on file: the line stays");

console.log(bad ? `${bad} of ${n} checks failed` : `ok: ${n} checks`);
process.exit(bad ? 1 : 0);
