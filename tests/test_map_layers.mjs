// site_src/map-layers.js: the layer registry (every panel checkbox has one entry, in a known group, with a plain
// line), the views (what a view turns on and off, and which view the boxes match), the layer search and the line
// about a layer's data day. Run: node tests/test_map_layers.mjs
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
import { readFileSync } from "node:fs";

const here = dirname(fileURLToPath(import.meta.url));
const require = createRequire(import.meta.url);
const L = require(join(here, "..", "site_src", "map-layers.js"));

let bad = 0, n = 0;
const ok = (cond, what, got) => { n++; if (!cond) { bad++; console.log("FAIL", what, got === undefined ? "" : JSON.stringify(got)); } };

// ---- the registry: no problems, and it matches the panel's checkboxes both ways
ok(L.problems().length === 0, "registry problems", L.problems());
const html = readFileSync(join(here, "..", "site_src", "map.html"), "utf8");
const panel = html.slice(html.indexOf('id="map-panel"'), html.indexOf('id="hist"'));
const boxes = [...panel.matchAll(/<input type="checkbox" id="(lyr-[a-z0-9]+)"/g)].map((m) => m[1]);
ok(boxes.length >= 20, "panel checkboxes found", boxes.length);
const known = L.LAYERS.map((l) => l.box);
boxes.forEach((b) => ok(known.includes(b), "registry entry for " + b + " (add one to LAYERS in site_src/map-layers.js)"));
known.forEach((b) => ok(boxes.includes(b) || html.includes('id="' + b + '"'), "registry box on the page: " + b));
ok(L.GROUPS.some((g) => g.id === "more"), "a catch-all group for unregistered layers");
// plain lines stay short and say no internal words
L.LAYERS.forEach((l) => {
  ok(l.line.length <= 170, "short line for " + l.box, l.line.length);
  ok(!/\b(lane|phase|hex)\b/i.test(l.line), "no internal words in " + l.box, l.line);
});

// ---- views: what changes, the base map untouched, turned-off first
const present = ["lyr-events", "lyr-spoof", "lyr-sps", "lyr-cyg", "lyr-borders", "lyr-thin"];
const p = L.plan(L.view("spoof"), { "lyr-events": true, "lyr-cyg": true, "lyr-borders": false, "lyr-thin": true }, present);
ok(JSON.stringify(p) === JSON.stringify([["lyr-events", false], ["lyr-cyg", false], ["lyr-spoof", true], ["lyr-sps", true]]), "spoofing view plan", p);
ok(!p.some((x) => x[0] === "lyr-borders" || x[0] === "lyr-thin"), "views leave the base map alone");
ok(L.plan(L.view("start"), { "lyr-events": true }, present).length === 0, "nothing to change");
// which view the boxes match
ok(L.matchView({ "lyr-events": true, "lyr-thin": true }, "jam", present) === "start", "start view recognised");
ok(L.matchView({ "lyr-events": true }, "acc", present) === null, "another measure is your own mix");
ok(L.matchView({ "lyr-spoof": true, "lyr-sps": true }, "spf", present) === "spoof", "spoofing view recognised");
ok(L.matchView({}, "jam", present) === "none", "cells only");
L.VIEWS.forEach((v) => ok(["jam", "acc", "spf", "chg", "miss"].includes(v.measure), "view measure " + v.id));

// ---- search: label, plain line and keywords; every word must match
const cyg = L.layer("lyr-cyg");
ok(L.matches(cyg, "CYGNSS noise floor", "noise"), "label match");
ok(L.matches(cyg, "CYGNSS noise floor", "NASA"), "plain line match, any case");
ok(L.matches(L.layer("lyr-notams"), "GNSS NOTAM circles", "notices airmen"), "two words");
ok(!L.matches(cyg, "CYGNSS noise floor", "noise spoofing"), "every word must match");
ok(L.matches(cyg, "x", "  "), "empty search shows all");

// ---- the line about a layer's data day
ok(L.freshText("cygnss", "2026-12-15", "2026-12-15", true) === "", "same day: no line");
ok(L.freshText("cygnss", "2026-12-15", "2026-12-12", true) === "Newest data: 12 Dec 2026, 3 days before the day shown.", "lagging", L.freshText("cygnss", "2026-12-15", "2026-12-12", true));
ok(L.freshText("s6", "2026-12-15", "2026-12-14", true).includes("1 day before"), "one day");
ok(L.freshText("s1", "2026-12-15", null, true) === "No data for this day or the days just before.", "none");
ok(L.freshText("s1", "2026-12-15", null, false) === "", "index not loaded yet: no line");
ok(L.freshText("nisar", "2026-12-15", "2026-12-01", true) === "Sites found up to 1 Dec 2026.", "NISAR snapshot");

// ---- the map's hour: the layers that follow it, and "whole day" on the others' key rows
const hourly = L.LAYERS.filter((l) => l.hour === true).map((l) => l.box).sort().join(" ");
ok(hourly === "lyr-dn lyr-ia lyr-rt", "ROTI, ICAO advisory areas and the day-night line follow the hour", hourly);
ok(L.hourTag(L.layer("lyr-rt"), true) === "" && L.hourTag(L.layer("lyr-hot"), true) === " · whole day" && L.hourTag(L.layer("lyr-hot"), false) === "" &&
   L.hourTag(L.layer("lyr-cyg"), true) === " · whole day", "key tags");
ok(L.layer("lyr-hot").hour === "file", "notable places follow the hour on hour-file days");
const onFile = (l) => l.hour === true || (l.hour === "file" && true), offFile = (l) => l.hour === true;
ok(L.hourTag(L.layer("lyr-hot"), true, onFile) === "" && L.hourTag(L.layer("lyr-hot"), true, offFile) === " · whole day" &&
   L.hourTag(L.layer("lyr-cyg"), true, onFile) === " · whole day", "key tags with follows");

console.log(bad ? `${bad} of ${n} checks failed` : `ok: ${n} checks`);
process.exit(bad ? 1 : 0);
