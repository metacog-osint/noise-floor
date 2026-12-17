// site_src/map.js layer files: one request per file however often loadLayers() runs; a missing file is asked for
// again; a kept file is read again after 10 minutes; at most 60 kept. Runs the block between the "layer-cache" markers.
// Run: node tests/test_map_layer_cache.mjs
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
import vm from "node:vm";

const here = dirname(fileURLToPath(import.meta.url));
const src = readFileSync(join(here, "..", "site_src", "map.js"), "utf8");
const m = src.match(/\/\/ layer-cache: begin[^\n]*\n([\s\S]*?)\/\/ layer-cache: end/);

let bad = 0, n = 0;
const ok = (cond, what, got) => { n++; if (!cond) { bad++; console.log("FAIL", what, got === undefined ? "" : JSON.stringify(got)); } };
ok(!!m, "markers found in map.js");

let clock = 1e12;
const asked = [];
const missing = new Set();
const ctx = {
  Date: { now: () => clock },
  fetch: (url) => { asked.push(url); return Promise.resolve(missing.has(url) ? { ok: false } : { ok: true, json: () => Promise.resolve({ url }) }); },
};
vm.createContext(ctx);
vm.runInContext(m[1] + "\nthis.layerFile = layerFile; this.MAX = LAYER_KEEP_MAX;", ctx);
const count = (u) => asked.filter((x) => x === u).length;
const tick = () => new Promise((r) => setImmediate(r));

const R = "/data/roti/2026-12-15.json";
// a dozen loads at once (each layer index arriving calls loadLayers again): one request, the same data for all
const got = await Promise.all(Array.from({ length: 12 }, () => ctx.layerFile(R)));
ok(count(R) === 1, "one request for twelve loads", count(R));
ok(got.every((j) => j === got[0]) && got[0].url === R, "every caller gets the file");
await ctx.layerFile(R);
ok(count(R) === 1, "a later load uses the kept file", count(R));

// a missing file is asked for again next time
const M = "/data/sonde/2026-12-16.json";
missing.add(M);
ok((await ctx.layerFile(M)) === null, "missing file: null");
await tick();
missing.delete(M);
ok((await ctx.layerFile(M)).url === M && count(M) === 2, "a missing file is asked for again", count(M));

// after 10 minutes the file is read again (today's files grow during the day)
clock += 10 * 60 * 1000 + 1;
await ctx.layerFile(R);
ok(count(R) === 2, "read again after 10 minutes", count(R));

// at most LAYER_KEEP_MAX files kept: the oldest is dropped first
for (let i = 0; i < ctx.MAX; i++) await ctx.layerFile("/data/cygnss/d" + i + ".json");
await ctx.layerFile(R);
ok(count(R) === 3, "the oldest kept file was dropped", count(R));
await ctx.layerFile("/data/cygnss/d" + (ctx.MAX - 1) + ".json");
ok(count("/data/cygnss/d" + (ctx.MAX - 1) + ".json") === 1, "a recent file is still kept");

// every layer file in map.js goes through layerFile (no direct fetch of /data/<kind>/<day>.json)
ok(/return layerFile\("\/data\/" \+ kind/.test(src), "layerFor uses layerFile");

console.log(bad ? `test_map_layer_cache: ${bad} of ${n} FAILED` : `test_map_layer_cache: ok (${n} checks)`);
if (bad) process.exit(1);
