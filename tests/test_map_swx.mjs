// site_src/map-swx.js: the sun's position and the day-night line against almanac values and the site's other sun
// routine (site_src/sunoutage.js), boxes across 180 degrees, ICAO advisory areas, and the words used when there is no
// current reading. The advisories and S4 values of fixtures/map_swx/current.json are made up; acfj-2026-170.json is a
// real advisory (ACFJ, 5 Jul 2026) as the space weather file carries it. Run: node tests/test_map_swx.mjs
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const here = dirname(fileURLToPath(import.meta.url));
const require = createRequire(import.meta.url);
const S = require(join(here, "..", "site_src", "map-swx.js"));
const N = require(join(here, "..", "site_src", "sunoutage.js"));
const fx = JSON.parse(readFileSync(join(here, "fixtures", "map_swx", "current.json"), "utf8"));

let bad = 0, n = 0;
const ok = (cond, what, got) => { n++; if (!cond) { bad++; console.log("FAIL", what, got === undefined ? "" : got); } };
const T = (s) => Date.parse(s);
const near = (a, b, tol) => Math.abs(a - b) <= tol;
const minutes = (c, iso) => c ? Math.abs(c.t - T(iso)) / 60000 : Infinity;

// ---- the subsolar point at the 2026 solstices and equinoxes (declination 23.44 degrees N and S, and zero)
ok(near(S.sun(T("2026-06-21T08:24:00Z")).lat, 23.44, 0.01), "June solstice declination", S.sun(T("2026-06-21T08:24:00Z")).lat);
ok(near(S.sun(T("2026-12-21T20:50:00Z")).lat, -23.44, 0.01), "December solstice declination", S.sun(T("2026-12-21T20:50:00Z")).lat);
ok(near(S.sun(T("2026-03-20T14:46:00Z")).lat, 0, 0.01), "March equinox declination", S.sun(T("2026-03-20T14:46:00Z")).lat);
ok(near(S.sun(T("2026-09-23T00:05:00Z")).lat, 0, 0.01), "September equinox declination", S.sun(T("2026-09-23T00:05:00Z")).lat);
// at 12:00 UTC the sun is overhead west of Greenwich by the equation of time: +16 min 25 s on 3 Nov (4.10 degrees W),
// -14 min 14 s on 11 Feb (3.56 degrees E)
ok(near(S.sun(T("2026-11-03T12:00:00Z")).lon, -4.10, 0.05), "subsolar longitude 3 Nov", S.sun(T("2026-11-03T12:00:00Z")).lon);
ok(near(S.sun(T("2026-02-11T12:00:00Z")).lon, 3.56, 0.05), "subsolar longitude 11 Feb", S.sun(T("2026-02-11T12:00:00Z")).lon);
// against the site's other routine (Meeus), every 7.3 hours from 2020 to 2030: within 0.01 degrees
let dDec = 0, dLon = 0;
for (let t = T("2020-01-01T00:00:00Z"); t < T("2031-01-01T00:00:00Z"); t += 7.3 * 3600e3) {
  const v = N.sunEcef(t), a = S.sun(t);
  dDec = Math.max(dDec, Math.abs(Math.asin(v[2]) * 180 / Math.PI - a.lat));
  let d = Math.abs(Math.atan2(v[1], v[0]) * 180 / Math.PI - a.lon); if (d > 180) d = 360 - d;
  dLon = Math.max(dLon, d);
}
ok(dDec < 0.01 && dLon < 0.01, "agrees with sunoutage.js", [dDec, dLon]);

// ---- sunrise and sunset as almanacs print them (the sun's upper edge with refraction: its centre 0.833 degrees below)
const LONDON = [51.5074, -0.1278], TROMSO = [69.65, 18.96];
const jun = T("2026-06-21T12:00:00Z"), dec = T("2026-12-21T12:00:00Z");
ok(minutes(S.crossing(...LONDON, jun, -1, -0.833), "2026-06-21T03:43:00Z") <= 2, "London sunrise 21 Jun");
ok(minutes(S.crossing(...LONDON, jun, 1, -0.833), "2026-06-21T20:21:00Z") <= 2, "London sunset 21 Jun");
ok(minutes(S.crossing(...LONDON, dec, -1, -0.833), "2026-12-21T08:04:00Z") <= 2, "London sunrise 21 Dec");
ok(minutes(S.crossing(...LONDON, dec, 1, -0.833), "2026-12-21T15:53:00Z") <= 2, "London sunset 21 Dec");
ok(S.crossing(...LONDON, jun, -1, -0.833).rising === true && S.crossing(...LONDON, jun, 1, -0.833).rising === false, "rising and setting told apart");
ok(S.crossing(...TROMSO, jun, 1, -0.833) === null && S.crossing(...TROMSO, dec, -1, -0.833) === null, "no crossing in the midnight sun or the polar night");
// the day-night line is where the sun's centre is on the horizon: 90 degrees from the subsolar point
for (const t of [jun, dec, T("2026-03-20T14:46:00Z"), T("2026-12-11T19:30:00Z")]) {
  const line = S.terminator(t, 5), worst = Math.max(...line.map((p) => Math.abs(S.sunAltitude(p[0], p[1], t))));
  ok(line.length === 73 && line[0][1] === -180 && line[72][1] === 180 && worst < 0.06, "line at height zero", worst);
  const s = S.sun(t), night = S.sideRing(t, true, 5), day = S.sideRing(t, false, 5);
  ok(S.inRings(-s.lat, s.lon > 0 ? s.lon - 180 : s.lon + 180, [night]) && !S.inRings(s.lat, s.lon, [night]), "night ring holds the point opposite the sun");
  ok(S.inRings(s.lat, s.lon, [day]) && near(S.sunAltitude(s.lat, s.lon, t), 90, 0.001), "day ring holds the subsolar point");
}

// ---- boxes: a longitude range that runs east across 180 degrees becomes two
ok(JSON.stringify(S.lonSpans([60, -130])) === "[[60,180],[-180,-130]]" && JSON.stringify(S.lonSpans([-130, -30])) === "[[-130,-30]]", "spans");
ok(JSON.stringify(S.lonSpans(null)) === "[[-180,180]]" && JSON.stringify(S.lonSpans([180, -180])) === "[[-180,180]]", "all longitudes");
const sectors = fx.scintillation.s4_nowcast.sectors;
ok(sectors.length === 18 && sectors.every((s) => S.boxRings(s.lat, s.lon).length === (s.lon[0] < s.lon[1] ? 1 : 2)), "sector rings");
ok(S.sectorAt(sectors, 35, 139).sector === "Asia and Pacific, mid north latitudes" && S.sectorAt(sectors, 35, -150).sector === "Asia and Pacific, mid north latitudes", "sector on both sides of 180");
ok(S.sectorAt(sectors, -10, -60).sector === "Americas, low south latitudes" && S.sectorAt(sectors, 52, 0).sector === "Europe and Africa, mid north latitudes", "sector lookup");
ok([0.05, 0.1, 0.25, 0.3, 0.5, 0.6, 0.9].map(S.s4Level).join("") === "0123455" && S.topSector(sectors).max_s4 === 0.82, "shading steps");
ok(S.S4_STEPS.indexOf(0.5) < 0 && S.S4_STEPS.indexOf(0.8) < 0, "no shading step sits on an ICAO threshold");

// ---- ICAO advisory areas, from the area as issued
const adv = Object.fromEntries(fx.advisories.map((a) => [a.id, a]));
const poly = S.advisoryShape(adv["PECASUS-2026/201"]);
ok(poly.kind === "polygon" && poly.rings.length === 1 && S.inRings(-20, -60, poly.rings) && !S.inRings(-10, -60, poly.rings), "polygon", poly);
const bands = S.advisoryShape(adv["ACFJ-2026/300"]);                 // HNH MNH EQN E120 - W060: one box each side of 180 degrees
ok(bands.kind === "bands" && bands.rings.length === 2 && S.inRings(45, 150, bands.rings) && S.inRings(45, -100, bands.rings) &&
   !S.inRings(45, 0, bands.rings) && !S.inRings(-10, 150, bands.rings), "bands across 180 degrees", bands);
const split = S.advisoryShape({ area_icao: "HNH HSH E180 - W180 ABV FL340", area_box: { lat: [-90, 90], lon: [180, -180], kind: "bands" } });
ok(split.rings.length === 2 && S.inRings(75, 10, split.rings) && S.inRings(-75, 10, split.rings) && !S.inRings(0, 10, split.rings), "two bands that do not touch stay apart");
ok(S.advisoryShape(adv["SWPC-2026/41"]).kind === "dayside" && S.advisoryShape({ area_icao: "DAYLIGHT SIDE", area_box: { kind: null } }).kind === "dayside" &&
   S.advisoryShape({ area_icao: "NIGHTSIDE" }).kind === "nightside", "day side and night side");
const wrap = S.advisoryShape({ area_icao: "N30 E170 - N30 W170 - N10 W170 - N10 E170 - N30 E170" });
ok(wrap.rings.length === 2 && S.inRings(20, 175, wrap.rings) && S.inRings(20, -175, wrap.rings) && !S.inRings(20, 0, wrap.rings), "polygon across 180 degrees");
ok(S.advisoryShape(adv["CRC-2026/55"]).kind === null && S.advisoryShape({}).kind === null, "a forecast with no observed area draws nothing");
ok(S.advisoryCode(adv["PECASUS-2026/201"]) === "PECASUS GNSS SEV" && S.advisoryCode(adv["CRC-2026/55"]) === "CRC SATCOM forecast MOD", "codes; a forecast is called a forecast");
// which advisories a day shows: those in force at some time that UTC day, and on the newest day those in force now
const now = T(fx.generated) + 60000, ids = (day, latest) => S.advisoryList(fx, day, latest, now).map((a) => a.id).sort().join(" ");
ok(ids("2026-12-10", false) === "PECASUS-2026/201", "10 Dec", ids("2026-12-10", false));
ok(ids("2026-12-11", false) === "ACFJ-2026/300 CRC-2026/55 SWPC-2026/41", "11 Dec", ids("2026-12-11", false));
ok(ids("2026-12-10", true) === "ACFJ-2026/300 CRC-2026/55 PECASUS-2026/201 SWPC-2026/41", "newest day", ids("2026-12-10", true));
ok(ids("2026-12-09", false) === "", "9 Dec");
ok(S.advisoryTime(adv["SWPC-2026/41"], true, now) === now && S.advisoryTime(adv["SWPC-2026/41"], false, now) === T(adv["SWPC-2026/41"].valid_from), "day side drawn for now, or for the advisory's start");

// ---- the words: a stale or unread file is "no current reading", and an unread list is never "none"
const o = (day, latest, at) => ({ day, latest, now: at === undefined ? now : at, time: (t) => String(t).slice(0, 16) + "Z", dayText: (d) => d });
const NONE = "No ICAO space weather advisory is listed in Noisefloor's file, written 2026-12-11T01:53Z.";
const empty = { ...fx, advisories: [] }, late = T(fx.generated) + 4 * 3600e3;
ok(S.advisoryNote(empty, o("2026-12-10", true)) === NONE, "none listed", S.advisoryNote(empty, o("2026-12-10", true)));
ok(S.advisoryNote(empty, o("2026-12-09", false)).startsWith("No ICAO space weather advisory in force on 2026-12-09 is listed"), "none listed for an earlier day");
ok(/last 7 days only/.test(S.advisoryNote(empty, o("2026-11-01", false))) && !/^No ICAO/.test(S.advisoryNote(empty, o("2026-11-01", false))), "a day the file does not cover");
for (const doc of [{ ...empty, advisories_state: "not collected this run" }, { ...empty, sources: [{ id: "icao-swx-advisories", stale: true }] },
                   { ...empty, advisories: undefined }, null, false]) {
  const t = S.advisoryNote(doc, o("2026-12-10", true));
  ok(!/No ICAO space weather advisory/.test(t) && /not the same as none in force/.test(t), "an unread list is never none", t);
}
ok(/no current list/.test(S.advisoryNote(fx, o("2026-12-10", true, late))) && /older than the 3 hours/.test(S.advisoryNote(fx, o("2026-12-10", true, late))), "an old file has no current list");
const listed = S.advisoryNote(fx, o("2026-12-10", true));
ok(/3 areas drawn/.test(listed) && /PECASUS observed severe \(SEV\) GNSS effects/.test(listed) && /1 of these has no observed area/.test(listed), "listed advisories", listed);
ok(S.advisoryState(fx, now).ok && S.advisoryState(fx, late).why === "old" && S.advisoryState({ ...fx, advisories_state: "x" }, now).why === "unread-list", "advisory state");
const nc = S.nowcastNote(fx, o("2026-12-10", true));
ok(nc.startsWith(fx.scintillation.s4_nowcast.label) && nc.endsWith(fx.scintillation.s4_nowcast.credit) && /display steps, not alert levels/.test(nc) &&
   /ICAO's moderate and severe thresholds/.test(nc) && !/newest nowcast/.test(nc), "nowcast note carries the file's label and credit", nc);
const earlier = S.nowcastNote(fx, o("2026-11-01", false));     // an earlier day: no value, no sector, no "valid" time from the nowcast
ok(earlier.startsWith("Modelled S4 nowcast (ESA), a model output: shown on the newest day only. The map shows 2026-11-01.") &&
   !/\d\.\d{2}/.test(earlier) && !/valid|Highest sector/.test(earlier), "an earlier day shows no nowcast and says why", earlier);
ok(S.nowcastNote(null, o("2026-11-01", false)) === earlier, "the earlier-day words do not depend on the file");
// ---- a real advisory: ACFJ HF COM 2026/170, 5 Jul 2026, "MOD HNH MNH EQN E120-W060"
const real = JSON.parse(readFileSync(join(here, "fixtures", "map_swx", "acfj-2026-170.json"), "utf8"));
const rs = S.advisoryShape(real.in_force);
ok(rs.kind === "bands" && rs.rings.length === 2 && S.inRings(35, 140, rs.rings) && S.inRings(60, -150, rs.rings) && S.inRings(10, -70, rs.rings) &&
   !S.inRings(50, 10, rs.rings) && !S.inRings(40, -50, rs.rings) && !S.inRings(-10, 140, rs.rings), "the real advisory's area: 0 to 90 N from 120 E east to 60 W", rs);
ok(JSON.stringify(S.advisoryShape(real.ended).rings) === JSON.stringify(rs.rings) && S.advisoryCode(real.ended) === "ACFJ HF COM MOD", "the same area once ended");
const rdoc = (a, gen) => ({ generated: gen, valid_for_s: 10800, advisories: [a], sources: [] });
const rlist = (a, gen, day, latest) => S.advisoryList(rdoc(a, gen), day, latest, T(gen) + 60000).length;
ok(rlist(real.in_force, "2026-07-05T01:00:00Z", "2026-07-04", true) === 1 && rlist(real.ended, "2026-07-05T03:00:00Z", "2026-07-05", false) === 1 &&
   rlist(real.ended, "2026-07-05T03:00:00Z", "2026-07-04", false) === 0 && rlist(real.ended, "2026-07-05T03:00:00Z", "2026-07-04", true) === 0 &&
   rlist(real.ended, "2026-07-08T03:00:00Z", "2026-07-06", false) === 0, "the real advisory is listed on its own day, and on the newest day only while in force");
const rnote = S.advisoryNote(rdoc(real.ended, "2026-07-05T03:00:00Z"), { ...o("2026-07-05", false), now: T("2026-07-05T03:01:00Z") });
ok(/1 area drawn, in force at some time on 2026-07-05/.test(rnote) && /ACFJ observed moderate \(MOD\) HF radio effects over 0-90°N, 120°E to 60°W/.test(rnote) &&
   /ended 02:36 UTC 5 Jul 2026/.test(rnote), "the real advisory in the note", rnote);
const stale = { ...fx, scintillation: { s4_nowcast: { ...fx.scintillation.s4_nowcast, stale: true } } };
for (const [doc, at] of [[fx, late], [stale, now], [{ ...fx, sources: [{ id: "esa-swe-scint", stale: true }] }, now], [{ ...fx, scintillation: {} }, now],
                         [{ ...fx, generated: undefined }, now], [null, now]]) {
  const t = S.nowcastNote(doc, o("2026-12-10", true, at));
  ok(!S.nowcastState(doc, at).ok && /no current reading/.test(t) && /not the same as a low value/.test(t), "no current reading", t);
}
ok(S.nowcastState(fx, now).ok && S.fileState({ generated: fx.generated }, now + 3 * 3600e3).ok === false && S.fileState({ generated: fx.generated, valid_for_s: 86400 }, late).ok, "validity");
const dn = S.dayNightNote(o("2026-12-10", false), T("2026-12-10T12:00:00Z"));
ok(/12:00 UTC on the day shown/.test(dn) && /now; redrawn/.test(S.dayNightNote(o("2026-12-10", true), now)), "day-night note names its time");
ok(/general background, not the reason for anything/.test(S.WHY_DAY_NIGHT), "background, not a cause");

// ---- the map's hour setting (state.hour in map.js, -1 the whole day), handed over through attach() as hour()
// advisories: only those in force at some time in that UTC hour, and on the newest day no longer every one in force now
const hids = (day, latest, h) => S.advisoryList(fx, day, latest, now, h).map((a) => a.id).sort().join(" ");
ok(hids("2026-12-10", false, 1) === "" && hids("2026-12-10", false, 2) === "PECASUS-2026/201" && hids("2026-12-10", false, 6) === "PECASUS-2026/201" &&
   hids("2026-12-10", false, 7) === "", "an advisory from 02:16 to 06:26 is in force in the hours 02 to 06 only", [1, 2, 6, 7].map((h) => hids("2026-12-10", false, h)));
ok(hids("2026-12-10", true, 3) === "PECASUS-2026/201", "on the newest day an hour drops the advisories in force now but not then", hids("2026-12-10", true, 3));
ok(hids("2026-12-11", false, 0) === "" && hids("2026-12-11", false, 1) === "ACFJ-2026/300 CRC-2026/55 SWPC-2026/41" && hids("2026-12-11", false, 23) === "",
   "advisories in force from 01:13 with no end: listed from that hour up to the file's own time, not after it", [0, 1, 23].map((h) => hids("2026-12-11", false, h)));
ok(hids("2026-12-10", false, -1) === ids("2026-12-10", false) && hids("2026-12-10", true, undefined) === ids("2026-12-10", true), "no hour: the whole day, as before");
// the day-night line: the middle of the chosen hour; with none, now on the newest day and 12:00 UTC before it
ok(S.dayNightTime("2026-12-10", false, 14, now) === T("2026-12-10T14:30:00Z") && S.dayNightTime("2026-12-10", true, 0, now) === T("2026-12-10T00:30:00Z") &&
   S.dayNightTime("2026-12-10", false, -1, now) === T("2026-12-10T12:00:00Z") && S.dayNightTime("2026-12-10", true, -1, now) === now, "day-night time");
const ho = (day, latest, h) => ({ ...o(day, latest), hour: h });
ok(/at 2026-12-10T14:30Z \(the middle of the hour chosen\)/.test(S.dayNightNote(ho("2026-12-10", true, 14), S.dayNightTime("2026-12-10", true, 14, now))) &&
   !/now/.test(S.dayNightNote(ho("2026-12-10", true, 14), 0)), "day-night note with an hour");
ok(/1 area drawn, in force at some time in the hour from 2026-12-10T02:00Z/.test(S.advisoryNote(fx, ho("2026-12-10", false, 2))), "advisory note with an hour", S.advisoryNote(fx, ho("2026-12-10", false, 2)));
ok(S.advisoryNote(fx, ho("2026-12-10", true, 9)).startsWith("No ICAO space weather advisory in force in the hour from 2026-12-10T09:00Z is listed"), "none in that hour", S.advisoryNote(fx, ho("2026-12-10", true, 9)));
// ROTI: that hour's 95th percentile instead of the day's highest; a station with no value that hour is not drawn.
// The station is ACRG00GHA (Ghana) as /data/roti/2026-12-15.json carries it.
const acrg = { id: "ACRG00GHA", place: "Ghana", lat: 5.641, lon: -0.207, max_p95: 0.767, hour: 0, lst: 0.49, hours: 24,
  p95: [0.767, 0.432, 0.236, 0.118, 0.078, 0.069, 0.067, 0.069, 0.075, 0.059, 0.082, 0.076, 0.081, 0.073, 0.061, 0.075, 0.066, 0.062, 0.072, 0.068, 0.08, 0.071, 0.09, 0.079] };
const pk = (st, h) => JSON.stringify(S.rotiPick(st, h));
ok(pk(acrg, -1) === '{"v":0.767,"hour":0,"whole":true}' && pk(acrg, undefined) === pk(acrg, -1), "no hour: the day's highest, in its own hour");
ok(pk(acrg, 1) === '{"v":0.432,"hour":1,"whole":false}' && pk(acrg, 9) === '{"v":0.059,"hour":9,"whole":false}' && pk(acrg, 23) === '{"v":0.079,"hour":23,"whole":false}', "an hour: that hour's value");
const gap = { ...acrg, p95: acrg.p95.map((v, i) => (i === 5 ? null : i === 6 ? 0 : v)) };
ok(S.rotiPick(gap, 5) === null && pk(gap, 6) === '{"v":0,"hour":6,"whole":false}', "no value that hour: nothing; zero is a value");
ok(S.rotiPick({ ...acrg, max_p95: null }, -1) === null && S.rotiPick({ ...acrg, p95: undefined }, 3) === null && S.rotiPick(null, 3) === null, "no value at all");

console.log(bad ? `test_map_swx: ${bad} of ${n} failed` : `test_map_swx: ok (${n} checks; sun within ${dDec.toFixed(4)} deg declination, ${dLon.toFixed(4)} deg longitude of sunoutage.js)`);
process.exit(bad ? 1 : 0);
