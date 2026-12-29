// site_src/space-hf.js and space-cme.js, run in a bare page: a local time names its day when it is not the UTC day, a
// CME forecast below G1 says so from Kp 4.67, and an earlier run that gave the same arrival time is not repeated.
// Run: node tests/test_space_text.mjs
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
import vm from "node:vm";

const here = dirname(fileURLToPath(import.meta.url));
let bad = 0, n = 0;
const ok = (cond, what, got) => { n++; if (!cond) { bad++; console.log("FAIL", what, got === undefined ? "" : got); } };

const zone = "America/Chicago";
const TicTime = {
  zone: () => zone,
  format: (d) => new Intl.DateTimeFormat("en-US", { timeZone: zone, hour: "numeric", minute: "2-digit", timeZoneName: "short" }).format(d),
};

// Run one of the page's scripts with `file` served as /data/swx/current.json; returns what it wrote into each element.
async function page(script, file) {
  const boxes = {};
  const el = (id) => (boxes[id] = boxes[id] || { id, innerHTML: "" });
  const sandbox = {
    window: { TicTime }, Intl, Date, Math, JSON, Promise, String, Number, isNaN, isFinite, Object, Array,
    document: { readyState: "complete", getElementById: el, addEventListener() {} },
    fetch: (u) => Promise.resolve({ ok: u.endsWith("current.json"), json: () => Promise.resolve(file) }),
    setInterval() {}, setTimeout,
  };
  vm.runInNewContext(readFileSync(join(here, "..", "site_src", script), "utf8"), sandbox);
  await new Promise((r) => setTimeout(r, 20));
  return boxes;
}
const now = new Date().toISOString();

// HF: 04:00 UTC on 24 Dec is 10:00 PM on 23 Dec in Chicago; 18:00 UTC is the same day
const hf = (valid) => ({ generated: now, hf: { modelled: { drap: { label: "Model", valid, global_max_mhz: 5, messages: {}, regions: [], polar: [] } }, observed: {} } });
let h = (await page("space-hf.js", hf("2026-12-24T04:00:00Z")))["hf-model"].innerHTML;
ok(h.includes("24 Dec 2026, 04:00 UTC (23 Dec, 10:00 PM CST)"), "local time on the day before names the day", h);
h = (await page("space-hf.js", hf("2026-12-24T18:00:00Z")))["hf-model"].innerHTML;
ok(h.includes("24 Dec 2026, 18:00 UTC (12:00 PM CST)"), "same day: no day named", h);

// CME forecasts
const arrive = new Date(Date.now() + 86400000).toISOString();
const card = (kp, earlier) => ({ generated: now, cme_forecasts: { read: now, open: [{
  id: "a", predicted_arrival: arrive, latest: new Date(Date.now() + 2 * 86400000).toISOString(), kp_range: { min: kp, max: kp },
  run_completed: now, run: "run", earlier_runs: earlier.map((t) => ({ run_completed: now, predicted_arrival: t })),
}] } });
h = (await page("space-cme.js", card(4, [arrive, arrive])))["cme-body"].innerHTML;
ok(h.includes("That is below G1, where NOAA&#39;s geomagnetic storm scale begins (Kp 4.67)") ||
   h.includes("That is below G1, where NOAA's geomagnetic storm scale begins (Kp 4.67)"), "below G1 names Kp 4.67", h);
ok(!/earlier run/i.test(h), "an earlier run with the same arrival time is not repeated", h);
h = (await page("space-cme.js", card(4.67, [new Date(Date.now() + 90000000).toISOString()])))["cme-body"].innerHTML;
ok(h.includes("would be G1 (minor)"), "Kp 4.67 is G1", h);
ok(/An earlier run of the same CME gave/.test(h), "a different arrival time is still given", h);

console.log(bad ? `${bad} of ${n} checks failed` : `ok: ${n} checks`);
process.exit(bad ? 1 : 0);
