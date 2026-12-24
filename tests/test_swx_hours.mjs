// site_src/swx-hours.js: the space weather measured in a span of UTC hours, read from the space weather files.
// Fixtures in tests/fixtures/swx_hours are cut from the published files of 11 Dec 2026 (current.json from 8 Dec on,
// three day files, the index, seven rows of the history). Cases with a level reached change a copy of them here; the
// ICAO advisory in those cases is made up in the file's shape and is not a real advisory.
// Run: node tests/test_swx_hours.mjs
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const here = dirname(fileURLToPath(import.meta.url));
const require = createRequire(import.meta.url);
const S = require(join(here, "..", "site_src", "swx-hours.js"));
const fx = (name) => JSON.parse(readFileSync(join(here, "fixtures", "swx_hours", name), "utf8"));
const copy = (o) => JSON.parse(JSON.stringify(o));
const CUR = fx("current.json"), INDEX = fx("index.json"), HIST = fx("history.json");
const DAYS = { "2026-12-05": fx("days/2026-12-05.json"), "2026-12-06": fx("days/2026-12-06.json"), "2026-12-07": fx("days/2026-12-07.json") };
const NOW = Date.parse("2026-12-11T19:40:00Z");          // 11 minutes after the current file was written

let bad = 0, n = 0;
const said = [];
function ok(cond, what, got) { n++; if (!cond) { bad++; console.log("FAIL", what, got === undefined ? "" : JSON.stringify(got)); } }
function eq(got, want, what) { ok(got === want, what, { got, want }); }
function keep(r) { said.push(r.sentence, r.short); return r; }
const facts = (a, b, data, day) => keep(S.facts(a, b, Object.assign({ now: NOW }, data), day));

// a current file whose ICAO list is complete for the fixture's days
const cur = copy(CUR); cur.advisories_meta.complete_from = "2026-12-08";

// 1. no level reached: an event's hours on 10 Dec, 03:00 to 08:59 UTC
let r = facts("2026-12-10T03:00:00Z", "2026-12-10T09:00:00Z", { current: cur });
eq(r.coverage, "full", "quiet: coverage");
eq(r.kp.max, 2.33, "quiet: largest Kp"); eq(r.kp.g, 0, "quiet: G"); eq(r.kp.kind, "observed", "quiet: kind");
eq(r.r.max, 0, "quiet: R"); eq(r.s.max, 0, "quiet: S"); eq(r.icao.state, "none", "quiet: ICAO");
eq(r.windows.length, 2, "quiet: windows"); eq(r.sources.join(), "current.json", "quiet: source");
eq(r.sentence, "Space weather measured in the same hours: largest Kp 2.33 (G0, below NOAA's G1), no radio blackout level (R0), " +
  "no radiation storm level (S0); no ICAO GNSS advisory on file for these hours.", "quiet: sentence");
eq(r.short, "Space weather in the same hours: Kp up to 2.33 (G0), R0, S0; no ICAO GNSS advisory on file.", "quiet: short");
eq(r.windows_text, "Read from the 3-hour UTC windows from 03:00 on 10 Dec 2026 to 09:00 on 10 Dec 2026.", "quiet: windows text");
// hours inside one window read that window; the published file lists ICAO advisories only from its first complete day
r = facts("2026-12-10T05:00:00Z", "2026-12-10T06:00:00Z", { current: CUR });
eq(r.windows.length, 1, "one hour: one window"); eq(r.kp.max, 2.33, "one hour: Kp of its window");
eq(r.icao.state, "not on file", "before the ICAO list is complete: not on file");
ok(/; ICAO advisories are not on file for these hours\.$/.test(r.sentence), "ICAO not on file: sentence", r.sentence);

// 2. a G3 window, an R and an S level, an ICAO advisory for GNSS valid in the span
const storm = copy(cur);
const row = (k, start) => storm.indices[k].find((x) => x.start === start);
Object.assign(row("kp_3h", "2026-12-10T03:00:00Z"), { kp: 7.0, g: 3 });
Object.assign(row("kp_3h", "2026-12-10T06:00:00Z"), { kp: 5.0, g: 1 });
Object.assign(row("r_3h", "2026-12-10T03:00:00Z"), { max: 1, flux_max: 1.2e-5, class_max: "M1.2", peak: "2026-12-10T04:10:00Z" });
Object.assign(row("s_3h", "2026-12-10T06:00:00Z"), { max: 2, pfu_max: 240, peak: "2026-12-10T07:30:00Z" });
storm.episodes = [{ id: "G-2026-12-10T03:00Z", scale: "G", start: "2026-12-10T03:00:00Z", peak: "2026-12-10T03:00:00Z", end: "2026-12-10T09:00:00Z",
                    level_max: 3, value_max: 7.0, unit: "Kp", estimated: false }];
storm.advisories = [{ id: "PECASUS-2026/201", centre: "PECASUS", effect: "GNSS", effect_name: "GNSS", level: "SEV", level_name: "severe", forecast_level: null,
                      observed: true, status: "ended", in_force: false, area: "15-30°S, 55-75°W", valid_from: "2026-12-10T02:16:00Z", valid_to: "2026-12-10T06:26:00Z",
                      issued: "2026-12-10T02:27:00Z", updated: "2026-12-10T06:27:00Z" },
                    { id: "ACFJ-2026/300", centre: "ACFJ", effect: "HF COM", effect_name: "HF radio", level: "MOD", level_name: "moderate", forecast_level: null,
                      observed: true, status: "in force", in_force: true, area: "0-90°N, 120°E to 60°W", valid_from: "2026-12-11T00:24:00Z", valid_to: null,
                      issued: "2026-12-11T00:24:00Z", updated: "2026-12-11T00:24:00Z" }];
r = facts("2026-12-10T03:00:00Z", "2026-12-10T09:00:00Z", { current: storm });
eq(r.kp.max, 7, "storm: largest Kp"); eq(r.kp.g, 3, "storm: G3"); eq(r.kp.start, "2026-12-10T03:00:00Z", "storm: window of the largest");
eq(r.r.max, 1, "storm: R1"); eq(r.s.max, 2, "storm: S2"); eq(r.icao.gnss.length, 1, "storm: one GNSS advisory"); eq(r.episodes.length, 1, "storm: episode");
eq(r.sentence, "Space weather measured in the same hours: largest Kp 7.00 (G3, strong, on NOAA's scale), radio blackout level R1 (minor), " +
  "radiation storm level S2 (moderate); ICAO GNSS advisory valid in these hours: PECASUS, severe (SEV).", "storm: sentence");
eq(r.short, "Space weather in the same hours: Kp up to 7.00 (G3, strong), R1 (minor), S2 (moderate); ICAO GNSS advisory valid: PECASUS, SEV.", "storm: short");
// the hours after it: the advisory had ended, the R window is not in the span, and an HF advisory is not a GNSS one
r = facts("2026-12-10T09:00:00Z", "2026-12-10T12:00:00Z", { current: storm });
eq(r.kp.g, 0, "after the storm: G0"); eq(r.r.max, 0, "after the storm: R0"); eq(r.icao.state, "none", "after the storm: no GNSS advisory");
r = facts("2026-12-11T03:00:00Z", "2026-12-11T06:00:00Z", { current: storm });
eq(r.icao.state, "none", "an HF advisory in force is not a GNSS advisory");

// 3. an estimated Kp: the window still open when the file was written
r = facts("2026-12-11T15:00:00Z", "2026-12-11T19:30:00Z", { current: cur });
eq(r.coverage, "full", "estimated: the open window stands while the file is current");
eq(r.kp.max, 2.67, "estimated: largest is the observed one"); eq(r.kp.estimated, 1, "estimated: one value");
ok(r.sentence.includes("largest Kp 2.67 (G0, below NOAA's G1; 1 of 2 Kp values is NOAA's estimate)"), "estimated: sentence", r.sentence);
r = facts("2026-12-11T18:00:00Z", "2026-12-11T19:30:00Z", { current: cur });
eq(r.kp.kind, "estimated", "estimated: the largest itself");
ok(r.sentence.includes("largest Kp 2.00, NOAA's estimate (G0, below NOAA's G1)"), "estimated largest: sentence", r.sentence);
ok(r.short.includes("Kp up to 2.00 (G0; NOAA's estimate)"), "estimated largest: short", r.short);

// 4. a span across two UTC days
r = facts("2026-12-09T21:00:00Z", "2026-12-10T06:00:00Z", { current: cur });
eq(r.coverage, "full", "two days: coverage"); eq(r.windows.length, 3, "two days: windows"); eq(r.kp.max, 2.33, "two days: Kp");
eq(r.windows_text, "Read from the 3-hour UTC windows from 21:00 on 9 Dec 2026 to 06:00 on 10 Dec 2026.", "two days: windows text");

// 5. older than the current file: the day's file. R and S come from the day's largest level and its episodes.
r = facts("2026-12-06T03:00:00Z", "2026-12-06T11:00:00Z", { current: cur, index: INDEX, days: DAYS });
eq(r.coverage, "full", "day file: coverage"); eq(r.sources.join(), "days/2026-12-06.json", "day file: source");
eq(r.kp.max, 2.67, "day file: Kp"); eq(r.r.max, 0, "day file: R0"); eq(r.s.max, 0, "day file: S0"); eq(r.icao.state, "not on file", "day file: ICAO from the index (null)");
const d6 = copy(DAYS["2026-12-06"]);
d6.r_max = 2; d6.s_max = 2;
d6.episodes = [{ id: "R-2026-12-06T10:05Z", scale: "R", start: "2026-12-06T10:05:00Z", peak: "2026-12-06T10:20:00Z", end: "2026-12-06T10:40:00Z", level_max: 2 },
               { id: "S-2026-12-06T12:00Z", scale: "S", start: "2026-12-06T12:00:00Z", peak: "2026-12-06T20:00:00Z", end: null, level_max: 2 }];
const days6 = Object.assign({}, DAYS, { "2026-12-06": d6 }), idx6 = copy(INDEX);
idx6.days.find((x) => x.day === "2026-12-06").icao_gnss = true;
r = facts("2026-12-06T09:00:00Z", "2026-12-06T12:00:00Z", { current: cur, index: idx6, days: days6 });
eq(r.r.max, 2, "day file: R from an episode that peaked in the span"); eq(r.r.at_least, false, "day file: R exact"); eq(r.s.max, 0, "day file: S episode not begun");
ok(r.sentence.includes("radio blackout level R2 (moderate), no radiation storm level (S0); an ICAO GNSS advisory was in force on 6 Dec 2026 (UTC)."), "day file: sentence", r.sentence);
r = facts("2026-12-06T12:00:00Z", "2026-12-06T15:00:00Z", { current: cur, index: idx6, days: days6 });
eq(r.r.max, 0, "day file: R0 outside the episode"); eq(r.s.max, 1, "day file: S at least 1"); eq(r.s.at_least, true, "day file: S peak outside the span");
ok(r.sentence.includes("radiation storm level S1 or higher"), "day file: at least", r.sentence);
r = facts("2026-12-06", "2026-12-07", { current: cur, index: idx6, days: days6 }, true);
eq(r.r.max, 2, "whole day: the day's largest R"); eq(r.s.max, 2, "whole day: the day's largest S");
ok(/^Space weather measured on the same UTC day: /.test(r.sentence) && r.sentence.endsWith("an ICAO GNSS advisory was in force on that UTC day."), "whole day: sentence", r.sentence);
const d6b = copy(d6); d6b.episodes = [];                  // a level with no episode to place it by
r = facts("2026-12-06T09:00:00Z", "2026-12-06T12:00:00Z", { current: cur, index: INDEX, days: Object.assign({}, DAYS, { "2026-12-06": d6b }) });
eq(r.r.day_only, true, "day file: the day's largest when no episode places it");
ok(r.sentence.includes("radio blackout level R2 (moderate) at some time on that UTC day"), "day file: day only", r.sentence);

// 6. older than the day files: the history has Kp only
r = facts("2026-10-10", "2026-10-11", { current: cur, index: INDEX, days: {}, history: HIST }, true);
eq(r.kp.max, 7.33, "history: Kp"); eq(r.kp.g, 3, "history: G3"); eq(r.r, null, "history: no R"); eq(r.s, null, "history: no S");
eq(r.sentence, "Space weather measured on the same UTC day: largest Kp 7.33 (G3, strong, on NOAA's scale; Kp from GFZ Potsdam), " +
  "no R or S level on file for that day; ICAO advisories are not on file for that day.", "history: sentence");
// history and day files in one span: R and S say how many windows they cover
r = facts("2026-12-04T12:00:00Z", "2026-12-05T12:00:00Z", { current: cur, index: INDEX, days: DAYS, history: HIST });
eq(r.coverage, "full", "mixed: coverage"); eq(r.kp.gfz, 4, "mixed: four windows from the history"); eq(r.r.windows, 4, "mixed: R for four windows");
ok(r.sentence.includes("the older Kp values from GFZ Potsdam") && r.sentence.includes("no radio blackout level (R0, reading for 4 of 8 windows)"), "mixed: sentence", r.sentence);

// 7. nothing on file: never a calm reading
r = facts("2026-12-10T03:00:00Z", "2026-12-10T09:00:00Z", {});
eq(r.coverage, "none", "no files: coverage"); eq(r.reason, "unreadable", "no files: reason"); eq(r.kp, null, "no files: no Kp");
eq(r.sentence, "No space weather reading is on file for these hours: Noisefloor's space weather file could not be read.", "no files: sentence");
r = facts("2019-06-01", "2019-06-02", { current: cur, index: INDEX, days: {}, history: HIST }, true);
eq(r.coverage, "none", "before the record: coverage"); eq(r.sentence, "No space weather reading is on file for that day.", "before the record: sentence");
r = facts("2026-12-07T00:00:00Z", "2026-12-07T12:00:00Z", { current: cur, index: INDEX, days: {} });
eq(r.coverage, "none", "a day file that could not be read: none");
r = facts("bad", "worse", { current: cur });
eq(r.coverage, "none", "no span: none");

// 8. a file that is no longer current: its open window is a reading up to when it was written, and nothing later
const late = Date.parse("2026-12-12T12:00:00Z");
r = keep(S.facts("2026-12-12T06:00:00Z", "2026-12-12T12:00:00Z", { current: cur, now: late }));
eq(r.coverage, "none", "stale: no reading for hours after the file"); eq(r.reason, "later than the file", "stale: reason");
eq(r.sentence, "No space weather reading is on file for these hours: the newest file was written at 19:28 UTC on 11 Dec 2026.", "stale: sentence");
r = keep(S.facts("2026-12-11T12:00:00Z", "2026-12-12T00:00:00Z", { current: cur, now: late }));
eq(r.coverage, "part", "stale: part"); eq(r.covered.windows, 3, "stale: windows on file"); eq(r.covered.end, "2026-12-11T19:28:43Z", "stale: covered to the file's time");
ok(r.sentence.startsWith("Space weather measured in part of the same hours (readings on file for 3 of 4 3-hour windows, " +
  "from 12:00 UTC on 11 Dec 2026 to 19:28 UTC on 11 Dec 2026): largest Kp 2.67"), "stale: sentence", r.sentence);
ok(r.short.startsWith("Space weather in part of the same hours (3 of 4 3-hour windows on file): Kp up to 2.67"), "stale: short", r.short);
// the same file while current: the open window stands up to the clock, not past it
r = facts("2026-12-11T18:00:00Z", "2026-12-11T21:00:00Z", { current: cur });
eq(r.coverage, "part", "current: hours not yet passed are not covered"); eq(r.covered.end, "2026-12-11T19:40:00Z", "current: covered to the clock");
// a NOAA source marked stale: the open window is not carried past the file's time
const marked = copy(cur); marked.sources[0].stale = true;
r = facts("2026-12-11T18:00:00Z", "2026-12-11T19:35:00Z", { current: marked });
eq(r.coverage, "part", "NOAA source stale: part"); eq(r.covered.end, "2026-12-11T19:28:43Z", "NOAA source stale: covered to the file's time");
// a feed that failed leaves its series out: no level is said for it
const noR = copy(cur); noR.indices.r_3h = null;
r = facts("2026-12-10T03:00:00Z", "2026-12-10T09:00:00Z", { current: noR });
eq(r.r, null, "no R series: no R level"); ok(r.sentence.includes("no R level on file, no radiation storm level (S0)"), "no R series: sentence", r.sentence);

// 9. span(), hours() and day() fetch each file once, and day files and the history only when a span needs them
const asked = [];
const files = { "current.json": cur, "index.json": INDEX, "history.json": HIST, "days/2026-12-06.json": DAYS["2026-12-06"], "days/2026-12-07.json": DAYS["2026-12-07"] };
S.configure({ base: "/data/swx/", now: () => NOW, fetch: (u) => { asked.push(u.replace("/data/swx/", "")); return Promise.resolve(files[u.replace("/data/swx/", "")] || null); } });
r = keep(await S.hours("2026-12-10", 3, 8));
eq(r.kp.max, 2.33, "hours(): Kp"); eq(asked.join(), "current.json", "hours(): only the current file");
r = keep(await S.span("2026-12-10T12:00:00Z", "2026-12-10T18:00:00Z"));
eq(asked.join(), "current.json", "span(): the current file is fetched once");
r = keep(await S.hours("2026-12-06", 3, 10));
eq(r.kp.max, 2.67, "hours() on an older day: Kp"); eq(asked.join(), "current.json,index.json,days/2026-12-06.json", "older day: the index and one day file");
r = keep(await S.span("2026-12-07T18:00:00Z", "2026-12-08T06:00:00Z"));
eq(r.coverage, "full", "day file and current file in one span"); eq(r.sources.join(), "days/2026-12-07.json,current.json", "both sources");
eq(asked.join(), "current.json,index.json,days/2026-12-06.json,days/2026-12-07.json", "the index is not fetched twice");
r = keep(await S.day("2026-10-10"));
eq(r.kp.g, 3, "day() from the history"); eq(asked[asked.length - 1], "history.json", "the history is fetched for a day with no day file");
r = keep(await S.day("2026-12-11"));
eq(r.coverage, "part", "today's UTC day is part covered"); eq(r.kp.estimated, 1, "today: one estimated value");
ok(r.sentence.startsWith("Space weather measured on part of the same UTC day (readings on file for 7 of 8 3-hour windows, from 00:00 UTC on 11 Dec 2026 to 19:40 UTC on 11 Dec 2026)"), "today: sentence", r.sentence);
// every file unreadable
S.configure({ fetch: () => Promise.reject(new Error("offline")), now: () => NOW });
r = keep(await S.hours("2026-12-10", 3, 8));
eq(r.sentence, "No space weather reading is on file for these hours: Noisefloor's space weather file could not be read.", "offline: sentence");
// the current file unreadable, the index and day files readable
S.configure({ now: () => NOW, fetch: (u) => Promise.resolve(u.endsWith("current.json") ? null : files[u.replace("/data/swx/", "")] || null) });
r = keep(await S.hours("2026-12-06", 3, 10));
eq(r.coverage, "full", "no current file: the day file still answers"); eq(r.kp.max, 2.67, "no current file: Kp");

// 10. the line as HTML
const h = S.html(r);
ok(h.endsWith(' <a href="/methods#space-weather-same-hours">What these levels mean</a>') && h.includes("NOAA&#39;s G1"), "html: escaped sentence and the link", h);
eq(S.html(r, { short: true, link: false }), r.short.replace(/'/g, "&#39;"), "html: short, no link");

// 11. the Today page's notes: NOAA's messages of the last 24 hours, ICAO advisories in force
eq(S.todayNotes(cur, NOW), "In the last 24 hours NOAA issued 1 alert: " +
  "“CONTINUED ALERT: Electron 2MeV Integral Flux exceeded 1,000pfu”.", "today: one alert in 24 hours");
const busy = copy(storm);
busy.alerts.unshift({ id: "WARK04-1", kind: "warning", issued: "2026-12-11T18:02:00Z", headline: "WARNING: Geomagnetic K-index of 4 expected" },
                    { id: "WATA20-1", kind: "watch", issued: "2026-12-11T12:00:00Z", headline: "WATCH: Geomagnetic Storm Category G1 Predicted" },
                    { id: "SUMX01-1", kind: "summary", issued: "2026-12-11T19:00:00Z", headline: "SUMMARY: X-ray Event exceeded M5" });
eq(S.todayNotes(busy, NOW), "In the last 24 hours NOAA issued 1 alert, 1 warning and 1 watch, the newest a warning (NOAA's forecast): " +
  "“WARNING: Geomagnetic K-index of 4 expected”; 1 ICAO advisory is in force, from ACFJ: HF COM, MOD (moderate), 0-90°N, 120°E to 60°W.", "today: messages and an advisory");
const two = copy(busy);
two.alerts = [{ id: "WATA20-1", kind: "watch", issued: "2026-12-11T12:00:00Z", headline: "WATCH: Geomagnetic Storm Category G1 Predicted" }];
two.advisories.push({ id: "CRC-2026/55", centre: "CRC", effect: "SATCOM", level: null, forecast_level: "MOD", status: "in force", in_force: true, updated: "2026-12-11T01:00:00Z" });
eq(S.todayNotes(two, NOW), "In the last 24 hours NOAA issued 1 watch (NOAA's forecast): “WATCH: Geomagnetic Storm Category G1 Predicted”; " +
  "2 ICAO advisories are in force, the newest from CRC: SATCOM, forecast MOD, none observed.", "today: a watch and two advisories");
two.alerts = [];
eq(S.todayNotes(two, NOW), "2 ICAO advisories are in force, the newest from CRC: SATCOM, forecast MOD, none observed.", "today: advisories only");
eq(S.todayNotes(Object.assign(copy(cur), { alerts: [] }), NOW), "", "today: nothing to name");
eq(S.todayNotes(null, NOW), "", "today: no file");

// Kp 4.67 is NOAA's 5− and already counts as G1
const five = copy(cur);
five.indices.kp_3h.forEach((w) => { if (w.start >= "2026-12-10T03" && w.start < "2026-12-10T09") { w.kp = 4.67; w.g = 1; } });
r = facts("2026-12-10T03:00:00Z", "2026-12-10T09:00:00Z", { current: five });
ok(r.sentence.includes("largest Kp 4.67, written 5− (G1, minor, on NOAA's scale)"), "5−: sentence", r.sentence);
ok(r.short.includes("Kp up to 4.67, written 5− (G1, minor)"), "5−: short", r.short);

// under a list with one line for its day, an event keeps its own line only when it says more
const res = (o) => Object.assign({ coverage: "full", kp: { g: 0 }, r: { max: 0 }, s: { max: 0 }, icao: { state: "none" } }, o);
const whole = res({});
ok(!S.standsOut(res({}), whole), "nothing more than the day");
ok(!S.standsOut(res({ kp: { g: 2 }, r: { max: 2 }, s: { max: 1 }, icao: { state: "day" } }), whole), "below G3, S2 and R3");
ok(S.standsOut(res({ kp: { g: 3 } }), whole) && S.standsOut(res({ s: { max: 2 } }), whole) && S.standsOut(res({ r: { max: 3 } }), whole), "G3, S2, R3");
ok(S.standsOut(res({ icao: { state: "valid" } }), whole), "an advisory in force in those hours");
ok(S.standsOut(res({ coverage: "part" }), whole) && S.standsOut(res({ coverage: "none", kp: null, r: null, s: null }), whole), "fewer readings than the day");
ok(!S.standsOut(res({ coverage: "none", kp: null, r: null, s: null }), res({ coverage: "none", kp: null, r: null, s: null })), "no readings either way");

// 12. wording: what was measured, never a reason, never a calm reading by default
for (const t of said) {
  ok(typeof t === "string" && t.length > 0 && !/because|caused|due to|explain|likely|quiet|calm|undefined|NaN|null/i.test(t), "wording", t);
}

console.log(bad ? `${bad} of ${n} checks failed` : `ok: ${n} checks`);
process.exit(bad ? 1 : 0);
