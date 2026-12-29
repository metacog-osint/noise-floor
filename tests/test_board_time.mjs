// site_src/board.js: times on the Today page follow the viewer's time setting (tic-time.js), with the local date
// when it differs from the UTC date, and redraw when the setting changes.
// Run: node tests/test_board_time.mjs
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
import vm from "node:vm";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const board = {
  built_utc: "2026-12-07T02:00Z",
  top_events: { day: "2026-12-07", events: [{ tier: "major", peak: 40, aircraft: 50, near: "Riga", lat: 57, lon: 24, h0: 1, h1: 2 },
                                             { tier: "notable", peak: 20, aircraft: 50, near: "Doha", lat: 25, lon: 51, h0: 14, h1: 14 }] },
  freshness: { ships_built: "2026-12-07T12:15:35Z", board_built: "2026-12-07T02:00Z", aircraft_day: "2026-12-06" },
};

function run(settings, data = board) {
  const els = {}, store = { "tic-time": JSON.stringify(settings) };
  const doc = { cookie: "", readyState: "complete", addEventListener() {}, querySelector: () => null, querySelectorAll: () => [],
    getElementById: (id) => (els[id] = els[id] || { id, innerHTML: "", textContent: "", hidden: false }),
    createElement: () => ({ setAttribute() {}, appendChild() {}, style: {} }) };
  const win = { document: doc, localStorage: { getItem: (k) => store[k] || null, setItem() {} }, location: { hostname: "localhost" },
    addEventListener() {}, console, setTimeout, Promise, Intl, Date, JSON, Math,
    fetch: () => Promise.resolve({ ok: true, json: () => Promise.resolve(data) }) };
  win.window = win;
  const ctx = vm.createContext(win);
  vm.runInContext(readFileSync(join(root, "site_src", "tic-time.js"), "utf8"), ctx);
  ctx.TicTime.set(settings);
  vm.runInContext(readFileSync(join(root, "site_src", "board.js"), "utf8"), ctx);
  return new Promise((res) => setTimeout(() => res({ els, ctx }), 50));
}
const text = (el) => String(el && el.innerHTML).replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");

let bad = 0, n = 0;
function has(name, s, want) { n++; if (!s.includes(want)) { bad++; console.log(name, "\n  in  ", s, "\n  want", want); } }
function lacks(name, s, not) { n++; if (s.includes(not)) { bad++; console.log(name, "\n  in  ", s, "\n  not ", not); } }

const c = await run({ zone: "America/Chicago", clock: "12" });
const meta = text(c.els["brief-meta"]), ev = text(c.els["ev-list"]), fresh = text(c.els["fresh"]);
has("updated line dates the local time when the day differs", meta, "Mon 7 Dec, 02:00 UTC (Sun, Dec 6, 8:00 PM CST)");
has("event hours in the viewer's zone, dated when the day differs", ev, "01:00–02:59 UTC (Sun, Dec 6, 7:00 PM–8:59 PM CST)");
has("event hours on the same day carry no date", ev, "14:00–14:59 UTC (8:00 AM–8:59 AM CST)");
has("latest data gives UTC and the viewer's zone", fresh, "Mon 7 Dec, 12:15 UTC (6:15 AM CST)");
has("data days stay days", fresh, "6 Dec");

c.ctx.TicTime.set({ zone: "UTC", clock: "24" });          // the setting changes: the page redraws
await new Promise((r) => setTimeout(r, 20));
const ev2 = text(c.els["ev-list"]);
lacks("UTC setting gives no local part", ev2, "CST");
has("UTC setting keeps the UTC hours", ev2, "01:00–02:59 UTC");

// the newest aircraft day is old: nothing on the page calls it today, or its 7 map days this week
const back = (k) => new Date(Date.now() - k * 86400000).toISOString().slice(0, 10);
const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const short = (d) => +d.slice(8) + " " + MON[+d.slice(5, 7) - 1];
const aged = (k, span = 7) => ({ built_utc: back(0) + "T02:00Z", brief: "B.", freshness: { aircraft_day: back(k) },
  hotspots: { day: back(k), areas: [{ name: "A", today: 30, median30: 10, change: 20, series: [1, 2] }] },
  changes: { day: back(k), last7: { from: back(k + span - 1), to: back(k), calendar_days: span }, regions_today: 3, new_count: 2, below_count: 1,
             ended_count: 0, new: [], below: [], ended: [], long_running: 0, long_running_days: 60 } });
const page = async (b) => { const e = (await run({ zone: "UTC", clock: "24" }, b)).els; return ["brief-h", "brief-size", "stats", "wk-h"].map((i) => text(e[i])).join(" | "); };
const now2 = await page(aged(2)), old3 = await page(aged(3)), old12 = await page(aged(12)), gap = await page(aged(1, 19));
for (const want of ["Today’s reading", "GPS error on " + short(back(2)), "2 started this week", "| This week"]) has("2 days old reads as every day", now2, want);
for (const [k, s] of [[3, old3], [12, old12]]) {
  for (const want of ["Latest reading", "GPS error on " + short(back(k)), "2 started in the week to " + short(back(k)), "| Week to " + short(back(k))]) has(k + " days old", s, want);
  for (const not of ["oday", "his week"]) lacks(k + " days old", s, not);
}
has("a gap inside the 7 map days is dated", gap, "2 started in the last 7 days with data (" + short(back(19)) + " to " + short(back(1)) + ")");
has("a gap inside the 7 map days: heading", gap, "| Last 7 days with data (");
lacks("a gap inside the 7 map days", gap, "his week");

// areas with recent interference that can't be said to have fallen below jamming scale are listed by reason
const wk = async (extra) => { const b = aged(1); Object.assign(b.changes, extra); return text((await run({ zone: "UTC", clock: "24" }, b)).els.wk); };
const un = await wk({ unclear_count: 4, unclear_reasons: { few_aircraft: 3, share_not_lower: 1 },
  unclear: [{ label: "Kazan", reason: "few_aircraft" }, { label: "Brest", reason: "few_aircraft" }, { label: "Lviv", reason: "share_not_lower" }] });
has("too few aircraft", un, "Too few aircraft to tell (3) Kazan, Brest, and 1 more");
has("no lower share", un, "Under jamming scale, but no lower share (1) Lviv");
lacks("a board without the new fields", await wk({}), "Too few aircraft");

// the count behind the first figure, the outside map where it differs, and the outside check in plain words
const today = (extra) => { const b = aged(1); b.hotspots.areas = [{ name: "A", label: "the bay", today: 50.4, median30: 28.5, change: 21.9, aircraft_hexes: 228, series: [1, 2], ...extra }]; return b; };
const gj = { noisefloor_share: 29.07, gpsjam_share: 8.28, ratio: 3.51, differs: true, days: 30, first_day: "2026-11-28", last_day: "2026-12-27" };
const far = (await run({ zone: "UTC", clock: "24" }, today({ gpsjam: gj }))).els, near = (await run({ zone: "UTC", clock: "24" }, today({ gpsjam: { ...gj, differs: false } }))).els;
has("the count behind the lead figure", text(far["brief-n"]), "The 50.4% over the bay on " + short(back(1)) + " is about 115 of 228 aircraft-cells");
has("the outside map where it differs", text(far["brief-n"]), "from 28 Nov to 27 Dec it had 8.3% of aircraft with severe error and Noisefloor had 29.1%");
has("no cause is given", text(far["brief-n"]), "The cause of the difference is not known.");
has("the count in the table", text(far["wa-body"]), "228 aircraft-cells; over 30 days GPSJam had 8.3%, Noisefloor 29.1%");
has("the count without a difference", text(near["brief-n"]), "228 aircraft-cells");
lacks("no outside figure where the maps are close", text(near["brief-n"]) + text(near["wa-body"]), "GPSJam");
const chk = today({}); chk.outside_check = { first_day: "2026-11-28", last_day: "2026-12-27", since: "2025-10-01", recent: { hit_rate: 0.619, false_alarm_ratio: 0.208 }, all: { hit_rate: 0.721, false_alarm_ratio: 0.165 } };
const line = text((await run({ zone: "UTC", clock: "24" }, chk)).els["brief-check"]);
for (const want of ["also had 62% of the area-days", "21% of Noisefloor", "Since 1 Oct 2025 the figures are 72% and 17%"]) has("outside check", line, want);

console.log(bad ? `${bad} of ${n} failed` : `all ${n} passed`);
process.exit(bad ? 1 : 0);
