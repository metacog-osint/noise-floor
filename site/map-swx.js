/* Noisefloor map: three space weather layers, drawn by map.js through window.NFMapSwx.
   - sn: ESA's modelled S4 nowcast by sector (scintillation.s4_nowcast in /data/swx/current.json). A model output, never
     a measurement. The shading steps are display choices, never alert levels.
   - ia: ICAO space weather advisory areas (advisories[] in the same file): what the issuing centre stated, in its codes.
   - dn: the day-night line, where the sun's centre is on the horizon at ground level, computed here.
   A file whose `generated` is older than `valid_for_s`, or a source marked stale, reads as "no current reading", never
   as a low value or as "none". The functions above "on the page" take plain values; tests/test_map_swx.mjs runs them
   under Node. */
(function (root) {
  "use strict";
  var RAD = Math.PI / 180, DAY = 86400000, HOUR = 3600000;
  function mod(a, n) { return ((a % n) + n) % n; }
  function wrap180(lon) { return mod(lon + 180, 360) - 180; }

  // ---------- the sun (low-precision formulas of the Astronomical Almanac: about 0.01 degrees, 1950 to 2050)
  // -> the subsolar point: lat is the sun's declination, lon is where the sun is overhead (east positive)
  function sun(ms) {
    var n = ms / DAY + 2440587.5 - 2451545.0;                       // days from 12:00 UTC, 1 Jan 2000
    var g = RAD * mod(357.528 + 0.9856003 * n, 360);                // mean anomaly
    var lam = RAD * mod(280.460 + 0.9856474 * n + 1.915 * Math.sin(g) + 0.020 * Math.sin(2 * g), 360);   // ecliptic longitude
    var eps = RAD * (23.439 - 0.0000004 * n);                       // obliquity of the ecliptic
    var ra = Math.atan2(Math.cos(eps) * Math.sin(lam), Math.cos(lam)) / RAD;
    var gmst = mod(280.46061837 + 360.98564736629 * n, 360);        // Greenwich mean sidereal time, degrees
    return { lat: Math.asin(Math.sin(eps) * Math.sin(lam)) / RAD, lon: wrap180(ra - gmst) };
  }
  // the height of the sun's centre above the horizon, degrees, at ground level with no refraction
  function sunAltitude(lat, lon, ms) {
    var s = sun(ms);
    var x = Math.sin(lat * RAD) * Math.sin(s.lat * RAD) + Math.cos(lat * RAD) * Math.cos(s.lat * RAD) * Math.cos((lon - s.lon) * RAD);
    return Math.asin(Math.max(-1, Math.min(1, x))) / RAD;
  }
  // the day-night line: [[lat, lon], ...] from 180 W to 180 E, where the hour angle H and declination d give
  // tan(lat) = -cos(H) / tan(d). Within 0.05 degrees of an equinox the declination is held at 0.05.
  function terminator(ms, step) {
    var s = sun(ms), d = Math.abs(s.lat) < 0.05 ? (s.lat < 0 ? -0.05 : 0.05) : s.lat, out = [];
    for (var lon = -180; lon <= 180; lon += step || 1) out.push([Math.atan(-Math.cos((lon - s.lon) * RAD) / Math.tan(d * RAD)) / RAD, lon]);
    return out;
  }
  // the night side (or the day side) as one ring: the line, closed over the pole that is in the dark (or in the light)
  function sideRing(ms, night, step) {
    var pole = (sun(ms).lat >= 0) === !!night ? -90 : 90;
    return terminator(ms, step).concat([[pole, 180], [pole, -180]]);
  }
  // the nearest time before (dir -1) or after (dir 1) ms, within 24 hours, when the sun's centre crosses height `alt`
  // (0: the day-night line; -0.833: sunrise and sunset as almanacs print them). -> { t, rising } or null
  function crossing(lat, lon, ms, dir, alt) {
    alt = alt || 0;
    var step = 600000 * (dir < 0 ? -1 : 1), a = ms, fa = sunAltitude(lat, lon, a) - alt;
    for (var k = 0; k < 144; k++) {
      var b = a + step, fb = sunAltitude(lat, lon, b) - alt;
      if ((fa < 0) !== (fb < 0)) {
        var lo = a, hi = b, flo = fa;
        while (Math.abs(hi - lo) > 1000) {
          var mid = (lo + hi) / 2, fm = sunAltitude(lat, lon, mid) - alt;
          if ((fm < 0) === (flo < 0)) { lo = mid; flo = fm; } else hi = mid;
        }
        return { t: Math.round((lo + hi) / 2), rising: (dir < 0 ? fb : fa) < 0 };
      }
      a = b; fa = fb;
    }
    return null;
  }

  // ---------- boxes and rings ([[lat, lon], ...])
  function lonSpans(lon) {                               // [west, east] -> one span, two across 180 degrees, or the whole circle
    if (!lon || lon.length !== 2 || lon[0] === lon[1] || Math.abs(lon[0] - lon[1]) === 360) return [[-180, 180]];
    return lon[0] < lon[1] ? [[lon[0], lon[1]]] : [[lon[0], 180], [-180, lon[1]]];
  }
  function boxRings(lat, lon) {
    return lonSpans(lon).map(function (s) { return [[lat[0], s[0]], [lat[0], s[1]], [lat[1], s[1]], [lat[1], s[0]]]; });
  }
  function inRing(lat, lon, ring) {
    var inside = false;
    for (var i = 0, j = ring.length - 1; i < ring.length; j = i++) {
      var yi = ring[i][0], xi = ring[i][1], yj = ring[j][0], xj = ring[j][1];
      if ((yi > lat) !== (yj > lat) && lon < (xj - xi) * (lat - yi) / (yj - yi) + xi) inside = !inside;
    }
    return inside;
  }
  function inRings(lat, lon, rings) { return (rings || []).some(function (r) { return inRing(lat, lon, r); }); }

  // ---------- the file: is there a current reading?
  function validFor(doc) { var v = +(doc && doc.valid_for_s); return isFinite(v) && v > 0 ? v : 10800; }
  function fileState(doc, nowMs) {
    if (!doc) return { ok: false, why: "unread" };
    var g = Date.parse(doc.generated);
    if (!isFinite(g)) return { ok: false, why: "undated" };
    return nowMs - g > validFor(doc) * 1000 ? { ok: false, why: "old" } : { ok: true };
  }
  function sourceStale(doc, id) { return ((doc && doc.sources) || []).some(function (s) { return s && s.id === id && s.stale === true; }); }

  // ---------- ESA's modelled S4 nowcast
  var S4_STEPS = [0.1, 0.2, 0.3, 0.4, 0.6];              // display steps, not alert levels
  var S4_CLASSES = ["Under 0.1", "0.1–0.2", "0.2–0.3", "0.3–0.4", "0.4–0.6", "0.6 or more"];
  var S4_LABEL = "Modelled S4 nowcast (ESA Space Weather Service): a model output, not a measurement";
  var S4_WHAT = "S4 is an index of how strongly a satellite signal's strength flickers after it crosses the ionosphere (amplitude scintillation).";
  function s4Level(v) { var k = 0; while (k < S4_STEPS.length && v >= S4_STEPS[k]) k++; return k; }
  function nowcastState(doc, nowMs) {
    var f = fileState(doc, nowMs), n = doc && doc.scintillation && doc.scintillation.s4_nowcast;
    if (!f.ok) return { ok: false, why: f.why, nowcast: n || null };
    if (!n || !Array.isArray(n.sectors) || !n.sectors.length) return { ok: false, why: "absent", nowcast: null };
    if (n.stale === true || sourceStale(doc, "esa-swe-scint")) return { ok: false, why: "stale", nowcast: n };
    return { ok: true, nowcast: n };
  }
  function sectorAt(sectors, lat, lon) {
    for (var i = 0; i < (sectors || []).length; i++) {
      var s = sectors[i];
      if (!s || !s.lat || !s.lon || lat < s.lat[0] || lat > s.lat[1]) continue;
      if (lonSpans(s.lon).some(function (p) { return lon >= p[0] && lon <= p[1]; })) return s;
    }
    return null;
  }
  function topSector(sectors) {
    return (sectors || []).reduce(function (b, s) { return s && s.max_s4 != null && (!b || s.max_s4 > b.max_s4) ? s : b; }, null);
  }

  // ---------- ICAO advisories
  var BANDS = { HNH: [60, 90], MNH: [30, 60], EQN: [0, 30], EQS: [-30, 0], MSH: [-60, -30], HSH: [-90, -60] };   // ICAO's latitude bands
  var LEVEL_WORD = { MOD: "moderate", SEV: "severe" };
  function deg(tok) {                                    // "S30" -> -30, "N1530" -> 15.5, "W075" -> -75
    var h = tok.charAt(0), d = tok.slice(1), n = h === "N" || h === "S" ? 2 : 3;
    var v = +d.slice(0, n) + (d.length > n ? +d.slice(n, n + 2) / 60 : 0);
    return h === "S" || h === "W" ? -v : v;
  }
  function mergeRanges(rs) {                             // neighbouring latitude bands become one box
    var out = [];
    rs.slice().sort(function (a, b) { return a[0] - b[0]; }).forEach(function (r) {
      var last = out[out.length - 1];
      if (last && r[0] <= last[1]) last[1] = Math.max(last[1], r[1]); else out.push([r[0], r[1]]);
    });
    return out;
  }
  // an advisory's area as rings, from the area as the centre wrote it (area_icao) and Noisefloor's area_box:
  // -> { kind: "polygon" | "bands" | "box" | "dayside" | "nightside" | null, rings: [...] or null }
  function advisoryShape(a) {
    var raw = String((a && a.area_icao) || ""), box = (a && a.area_box) || {}, pts = [], m;
    var re = /\b([NS]\d{2}(?:\d{2})?)\s+([EW]\d{3}(?:\d{2})?)\b/g;
    while ((m = re.exec(raw))) pts.push([deg(m[1]), deg(m[2])]);
    if (pts.length >= 3) {
      var lons = pts.map(function (p) { return p[1]; });
      if (Math.max.apply(null, lons) - Math.min.apply(null, lons) <= 180) return { kind: "polygon", rings: [pts] };
      var east = pts.map(function (p) { return [p[0], p[1] < 0 ? p[1] + 360 : p[1]]; });   // across 180 degrees: drawn on both sides
      return { kind: "polygon", rings: [east, east.map(function (p) { return [p[0], p[1] - 360]; })] };
    }
    var bands = Object.keys(BANDS).filter(function (b) { return new RegExp("\\b" + b + "\\b").test(raw); });
    if (bands.length || (box.kind === "bands" && box.lat)) {
      var lr = /\b([EW]\d{3}(?:\d{2})?)\s*-\s*([EW]\d{3}(?:\d{2})?)\b/.exec(raw);
      var lon = box.lon || (lr ? [deg(lr[1]), deg(lr[2])] : null), rings = [];
      (bands.length ? mergeRanges(bands.map(function (b) { return BANDS[b]; })) : [box.lat]).forEach(function (r) {
        rings = rings.concat(boxRings(r, lon));
      });
      return { kind: "bands", rings: rings };
    }
    if (box.kind === "dayside" || /\bDAY ?LIGHT SIDE\b|\bDAYSIDE\b/.test(raw)) return { kind: "dayside", rings: null };
    if (box.kind === "nightside" || /\bNIGHT ?SIDE\b/.test(raw)) return { kind: "nightside", rings: null };
    if (box.lat && box.lon) return { kind: "box", rings: boxRings(box.lat, box.lon) };
    return { kind: null, rings: null };
  }
  function inForce(a) { return !!a && (a.in_force === true || a.status === "in force"); }
  // the advisories in force at any time on the UTC day shown; on the newest day also those in force now. With an hour
  // (0-23, the map's hour setting), only those in force at some time in that UTC hour of the day shown
  function byHour(hour) { return hour != null && hour >= 0; }
  function advisoryList(doc, day, latest, nowMs, hour) {
    var d0 = Date.parse(day + "T00:00:00Z"), d1 = d0 + DAY, h = byHour(hour);
    if (h) { d0 += hour * HOUR; d1 = d0 + HOUR; }
    return ((doc && doc.advisories) || []).filter(function (a) {
      if (!a) return false;
      var t0 = Date.parse(a.valid_from || a.issued), t1 = a.valid_to ? Date.parse(a.valid_to) : inForce(a) ? nowMs : Date.parse(a.updated || a.valid_from || a.issued);
      return (!h && latest && inForce(a)) || (t0 < d1 && t1 >= d0);
    });
  }
  // the time the day-night line is drawn for: the middle of the map's hour when one is chosen; else now on the newest
  // day and 12:00 UTC on an earlier one
  function dayNightTime(day, latest, hour, nowMs) {
    if (byHour(hour)) return Date.parse(day + "T00:00:00Z") + hour * HOUR + HOUR / 2;
    return latest ? nowMs : Date.parse(day + "T12:00:00Z");
  }
  // a ROTI station's value for the map's hour: that UTC hour's 95th percentile from p95[]; with no hour, the day's
  // highest (max_p95, in its own hour). null when the station has no value to show
  function rotiPick(st, hour) {
    if (!st) return null;
    if (!byHour(hour)) return st.max_p95 == null ? null : { v: st.max_p95, hour: st.hour, whole: true };
    var v = st.p95 ? st.p95[hour] : null;
    return v == null || !isFinite(v) ? null : { v: +v, hour: hour, whole: false };
  }
  // the time a day-side or night-side area is drawn for: now while in force on the newest day, else the advisory's start
  function advisoryTime(a, latest, nowMs) { return latest && inForce(a) ? nowMs : Date.parse(a.valid_from || a.issued); }
  function advisoryState(doc, nowMs) {
    var f = fileState(doc, nowMs);
    if (!f.ok) return { ok: false, why: f.why };
    if (doc.advisories_state) return { ok: false, why: "unread-list", detail: String(doc.advisories_state) };
    if (sourceStale(doc, "icao-swx-advisories")) return { ok: false, why: "unread-list", detail: "the source is marked stale" };
    if (!Array.isArray(doc.advisories)) return { ok: false, why: "absent" };
    return { ok: true };
  }
  function advisoryCode(a) {                             // the centre's own codes; a forecast is called a forecast
    return [a.centre, a.effect, a.level || (a.forecast_level ? "forecast " + a.forecast_level : null)].filter(Boolean).join(" ");
  }
  function advisoryValid(a, o) {
    var from = "from " + o.time(a.valid_from || a.issued);
    if (a.valid_to) return from + " to " + o.time(a.valid_to);
    return from + (inForce(a) ? ", in force" : a.status ? ", " + a.status : "");
  }

  // ---------- the words under the map. o: { day, latest, now, time(iso) -> "11 Dec 2026, 17:00 UTC (11:00 AM CST)", dayText(day) }
  function hoursText(s) { var h = Math.round(s / 360) / 10; return h + " hour" + (h === 1 ? "" : "s"); }
  function fileWhy(doc, why, o) {
    if (why === "unread") return "Noisefloor's space weather file could not be read";
    if (why === "undated") return "Noisefloor's space weather file carries no time";
    return "Noisefloor's space weather file, written " + o.time(doc.generated) + ", is older than the " + hoursText(validFor(doc)) + " it is valid for";
  }
  var S4_EARLIER = "Modelled S4 nowcast (ESA), a model output: shown on the newest day only";
  function nowcastNote(doc, o) {
    if (!o.latest) {
      return S4_EARLIER + ". The map shows " + o.dayText(o.day) + ". A nowcast is the model's output for the present time, and Noisefloor's " +
        "day files keep no sector values, so nothing from it is drawn for an earlier day. Choose the newest day to see it.";
    }
    var st = nowcastState(doc, o.now), n = st.nowcast;
    if (!st.ok) {
      return "Modelled S4 nowcast (ESA): no current reading. " +
        (st.why === "absent" ? "Noisefloor's space weather file carries no nowcast"
          : st.why === "stale" ? "The file marks the nowcast as stale" + (n && n.valid ? " (it was last valid " + o.time(n.valid) + ")" : "")
          : fileWhy(doc, st.why, o)) + ". That is not the same as a low value.";
    }
    var top = topSector(n.sectors), txt = (n.label || S4_LABEL) + ". " + S4_WHAT + " Each box is one of " + n.sectors.length +
      " sectors (three longitude sectors in each 30° band of latitude), shaded by the highest value on the model's 2.5° grid inside it" +
      (n.valid ? ", valid " + o.time(n.valid) : "") + ".";
    if (top) txt += " Highest sector: " + top.sector + ", " + top.max_s4.toFixed(3) + ".";
    txt += " Shading deepens at " + S4_STEPS.slice(0, -1).join(", ") + " and " + S4_STEPS[S4_STEPS.length - 1] + ": display steps, not alert levels.";
    if (n.cells_050 != null && n.cells_080 != null) {
      txt += " Model cells at or above 0.5: " + n.cells_050 + "; at or above 0.8: " + n.cells_080 +
        (n.thresholds_note ? " (" + n.thresholds_note + ")" : "") + ".";
    }
    return txt + (n.credit ? " " + n.credit : "");
  }
  function hourFrom(o) { return o.time(new Date(Date.parse(o.day + "T00:00:00Z") + o.hour * HOUR).toISOString()); }
  function advisoryNote(doc, o) {
    var st = advisoryState(doc, o.now), head = "ICAO space weather advisories: ", h = byHour(o.hour);
    if (!st.ok && st.why !== "unread-list") {
      return head + "no current list. " + (st.why === "absent" ? "Noisefloor's space weather file carries no advisory list" : fileWhy(doc, st.why, o)) +
        ". That is not the same as none in force.";
    }
    var list = advisoryList(doc, o.day, o.latest, o.now, o.hour), written = doc.generated ? ", written " + o.time(doc.generated) : "";
    var drawn = list.filter(function (a) { return advisoryShape(a).kind; });
    var unread = st.ok ? "" : " The list could not be read at the last update (" + st.detail + "), so a newer advisory may be missing.";
    if (!list.length) {
      if (!st.ok) return head + "the list could not be read (" + st.detail + "), so none can be shown. That is not the same as none in force.";
      var g = Date.parse(doc.generated), d1 = Date.parse(o.day + "T00:00:00Z") + DAY;
      if (!o.latest && isFinite(g) && d1 < g - 7 * DAY) {
        return head + "Noisefloor's file" + written + ", lists the advisories of its last 7 days only, so none can be shown for " +
          o.dayText(o.day) + ". That is not the same as none issued that day.";
      }
      if (h) return "No ICAO space weather advisory in force in the hour from " + hourFrom(o) + " is listed in Noisefloor's file" + written + ".";
      return o.latest ? "No ICAO space weather advisory is listed in Noisefloor's file" + written + "."
        : "No ICAO space weather advisory in force on " + o.dayText(o.day) + " is listed in Noisefloor's file" + written + ".";
    }
    var txt = head + drawn.length + " area" + (drawn.length === 1 ? "" : "s") + " drawn" +
      (h ? ", in force at some time in the hour from " + hourFrom(o) : o.latest ? ", in force now or at some time on " + o.dayText(o.day)
         : ", in force at some time on " + o.dayText(o.day)) + ". " +
      list.map(function (a) { return a.text || (advisoryCode(a) + ", " + advisoryValid(a, o) + "."); }).join(" ");
    if (drawn.length < list.length) txt += " " + (list.length - drawn.length) + " of these " + (list.length - drawn.length === 1 ? "has" : "have") + " no observed area to draw.";
    txt += " Each area is what the issuing centre stated, with its effect (GNSS, HF COM, SATCOM or RADIATION) and level (MOD moderate, SEV severe) " +
      "in the centre's own codes; a day-side or night-side area is drawn with this page's day-night line. From Noisefloor's file" + written +
      ", which reads the centres' bulletins once an hour and keeps 7 days: an advisory replaced between two reads can be missing." + unread;
    return txt;
  }
  function dayNightWhen(o) { return byHour(o.hour) ? "the middle of the hour chosen" : o.latest ? "now" : "12:00 UTC on the day shown"; }
  function dayNightNote(o, ms) {
    return "Day and night at " + o.time(new Date(ms).toISOString()) + (byHour(o.hour) || !o.latest ? " (" + dayNightWhen(o) + ")" : " (now; redrawn every 5 minutes)") +
      ": the line is where the centre of the sun is on the horizon at ground level, and the night side is shaded. It is computed on this page " +
      "from the sun's declination and hour angle, without refraction, so printed sunrise and sunset times differ from it by a few minutes. " +
      "The ionosphere, far above the ground, stays sunlit for longer after ground sunset.";
  }
  var WHY_DAY_NIGHT = "Why it is on this map: NOAA's Space Weather Prediction Center describes the ionospheric instabilities near the magnetic " +
    "equator that disturb GPS signals as most severe just after sunset, and HF radio absorption from solar flares as an effect on the sunlit " +
    "side of Earth. That is general background, not the reason for anything this map shows.";

  var api = { sun: sun, sunAltitude: sunAltitude, terminator: terminator, sideRing: sideRing, crossing: crossing, lonSpans: lonSpans,
              boxRings: boxRings, inRings: inRings, fileState: fileState, sourceStale: sourceStale, S4_STEPS: S4_STEPS, s4Level: s4Level,
              nowcastState: nowcastState, sectorAt: sectorAt, topSector: topSector, advisoryShape: advisoryShape, advisoryList: advisoryList,
              advisoryTime: advisoryTime, advisoryState: advisoryState, advisoryCode: advisoryCode, nowcastNote: nowcastNote,
              advisoryNote: advisoryNote, dayNightNote: dayNightNote, WHY_DAY_NIGHT: WHY_DAY_NIGHT,
              dayNightTime: dayNightTime, rotiPick: rotiPick };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  root.NFMapSwx = api;
  if (typeof document === "undefined") return;

  // ---------- on the page (map.js calls these; X is what it hands over in attach)
  var S = { on: { sn: false, ia: false, dn: false }, doc: null, docAt: 0, asking: false, hatch: {}, t: 0 };
  var X = null, KEYS = ["sn", "ia", "dn"], S4_ALPHA = [0.04, 0.12, 0.2, 0.28, 0.37, 0.48], REFRESH_MS = 300000, REREAD_MS = 600000;
  var FONT = 'italic 11px system-ui, -apple-system, "Segoe UI", Roboto, sans-serif';
  // "now" is held between refreshes, so the line, the legend, the note and the tooltips all state the same minute
  function clock() { return S.t || (S.t = Date.now()); }
  function hourNow() { var h = X && X.hour ? X.hour() : -1; return h >= 0 && h <= 23 ? h : -1; }   // the map's hour, -1: the whole day
  function opts() { return { day: X.day(), latest: X.isLatest(), hour: hourNow(), now: clock(), time: X.time, dayText: X.fmtDay }; }
  function dnTime() { return dayNightTime(X.day(), X.isLatest(), hourNow(), clock()); }
  function hhmm(ms) { return new Date(ms).toISOString().slice(11, 16) + " UTC"; }
  function colours() {
    var cs = getComputedStyle(document.documentElement), v = function (n) { return cs.getPropertyValue(n).trim(); };
    return { s4: v("--map-s4m"), icao: v("--map-icao"), night: v("--map-night"), line: v("--map-night-line") };
  }
  function ask() {
    S.asking = true;
    fetch("/data/swx/current.json", { cache: "no-store" }).then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; })
      .then(function (j) { S.asking = false; S.doc = j || false; S.docAt = S.t = Date.now(); if (X) X.changed(); });
  }
  function load() {                                      // map.js calls this when the day or a layer changes
    S.t = Date.now();
    if ((S.on.sn || S.on.ia) && !S.asking && (S.doc === null || Date.now() - S.docAt > REREAD_MS)) ask();
    if (X && (S.on.sn || S.on.ia || S.on.dn)) setTimeout(X.legend, 0);   // the legend names the day and the time
  }
  function nowcast() {                                   // the nowcast when the layer is on and there is a current reading
    if (!S.on.sn || !S.doc || !X.isLatest()) return null;   // a nowcast is for the present time: never drawn on an earlier day
    var st = nowcastState(S.doc, clock());
    return st.ok ? st.nowcast : null;
  }
  function advisories() {                                // [{ a, shape, ms, rings }] for the advisories that have an area to draw
    if (!S.on.ia || !S.doc || !X.day()) return [];
    var o = opts(), st = advisoryState(S.doc, o.now);
    if (!st.ok && st.why !== "unread-list") return [];
    return advisoryList(S.doc, o.day, o.latest, o.now, o.hour).map(function (a) {
      var sh = advisoryShape(a), ms = o.hour >= 0 ? dnTime() : advisoryTime(a, o.latest, o.now);   // a day-side area goes with the line
      return { a: a, shape: sh, ms: ms, rings: sh.rings || (sh.kind ? [sideRing(ms, sh.kind === "nightside", 1)] : null) };
    }).filter(function (d) { return d.rings; });
  }
  function hatch(g, colour, level) {                     // diagonal lines the other way from thin coverage; closer for SEV
    var key = colour + "|" + level, n = level === "SEV" ? 5 : 9;
    if (!S.hatch[key]) {
      var pc = document.createElement("canvas"); pc.width = pc.height = n;
      var pg = pc.getContext("2d"); pg.strokeStyle = colour; pg.lineWidth = 1.1;
      pg.beginPath(); pg.moveTo(0, 0); pg.lineTo(n, n); pg.moveTo(n - 2, -2); pg.lineTo(n + 2, 2); pg.moveTo(-2, n - 2); pg.lineTo(2, n + 2); pg.stroke();
      S.hatch[key] = g.createPattern(pc, "repeat");
    }
    return S.hatch[key];
  }
  function path(g, rings) { g.beginPath(); rings.forEach(function (r) { X.trace(g, X.mercArr(r), true); }); }
  function span(rings) {                                 // the on-screen part of the rings' bounding box, in container pixels, or null
    var vw = X.view(), x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    rings.forEach(function (r) {
      var m = X.mercArr(r);
      for (var i = 0; i < m.length; i += 2) {
        var x = m[i] * vw.k + vw.ox, y = m[i + 1] * vw.k + vw.oy;
        if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y;
      }
    });
    x0 = Math.max(x0, 0); y0 = Math.max(y0, 0); x1 = Math.min(x1, vw.w); y1 = Math.min(y1, vw.h);
    return x1 - x0 > 30 && y1 - y0 > 16 ? [x0, y0, x1, y1] : null;
  }
  function sectorRings(s) { return s && s.lat && s.lon ? boxRings(s.lat, s.lon) : []; }

  // fills, drawn under the GPS-error cells so they do not tint them
  function under(g) {
    if (!X) return;
    var c = colours();
    if (S.on.dn && X.day()) {
      g.save(); g.fillStyle = c.night; g.globalAlpha = 0.18; path(g, [sideRing(dnTime(), true, 1)]); g.fill(); g.restore();
    }
    var n = nowcast();
    if (n) {
      g.save(); g.fillStyle = c.s4;
      n.sectors.forEach(function (s) {
        if (!s || s.max_s4 == null) return;
        g.globalAlpha = S4_ALPHA[s4Level(s.max_s4)]; path(g, sectorRings(s)); g.fill();
      });
      g.restore();
    }
    advisories().forEach(function (d) {
      g.save(); g.fillStyle = hatch(g, c.icao, d.a.level); g.globalAlpha = 0.45; path(g, d.rings); g.fill(); g.restore();
    });
  }
  // outlines and labels, drawn over the cells; every outline is an obstacle that labels keep clear of
  function over(g, labels, obs) {
    if (!X) return;
    var c = colours(), vw = X.view(), n = nowcast(), drawn = advisories(), dn = S.on.dn && X.day() ? dnTime() : null;
    g.save(); g.font = FONT;
    // ---- where a label of these layers may go: on screen, clear of the map's controls, of every box edge and of every day-night line
    var el = document.getElementById("map"), r0 = el.getBoundingClientRect();
    var ctl = [].map.call(el.querySelectorAll(".leaflet-control"), function (e) {     // the zoom buttons and the options panel lie over the canvas
      var r = e.getBoundingClientRect(); return [r.left - r0.left - 6, r.top - r0.top - 6, r.right - r0.left + 6, r.bottom - r0.top + 6];
    }).filter(function (r) { return r[2] - r[0] > 12; });
    var boxOf = function (ring) {                        // a ring's bounding box in container pixels
      var m = X.mercArr(ring), b = [Infinity, Infinity, -Infinity, -Infinity];
      for (var i = 0; i < m.length; i += 2) {
        var x = m[i] * vw.k + vw.ox, y = m[i + 1] * vw.k + vw.oy;
        if (x < b[0]) b[0] = x; if (x > b[2]) b[2] = x; if (y < b[1]) b[1] = y; if (y > b[3]) b[3] = y;
      }
      return b;
    };
    var edges = [], curves = dn === null ? [] : [dn];    // boxes drawn here; times whose day-night line is drawn here
    if (n) n.sectors.forEach(function (s) { if (s && s.max_s4 != null) sectorRings(s).forEach(function (r) { edges.push(boxOf(r)); }); });
    drawn.forEach(function (d) { if (d.shape.rings) d.rings.forEach(function (r) { edges.push(boxOf(r)); }); else curves.push(d.ms); });
    var free = function (r) {
      if (r[0] < 4 || r[2] > vw.w - 4 || r[1] < 4 || r[3] > vw.h - 4) return false;
      if (ctl.some(function (b) { return r[0] < b[2] && r[2] > b[0] && r[1] < b[3] && r[3] > b[1]; })) return false;
      if (edges.some(function (b) {                      // over a box's edge, or within 8 px of it
        return r[0] - 8 < b[2] && r[2] + 8 > b[0] && r[1] - 8 < b[3] && r[3] + 8 > b[1] &&
               !(r[0] - 8 >= b[0] && r[2] + 8 <= b[2] && r[1] - 8 >= b[1] && r[3] + 8 <= b[3]);
      })) return false;
      return !curves.some(function (ms) {                // the line passes through or near: the sun is not clearly up or down at every corner
        var a = [[r[0] - 8, r[1] - 8], [r[2] + 8, r[1] - 8], [r[0] - 8, r[3] + 8], [r[2] + 8, r[3] + 8]].map(function (p) {
          var ll = X.ll(p[0], p[1]); return sunAltitude(ll.lat, ll.lng, ms);
        });
        return Math.min.apply(null, a) < 1.5 && Math.max.apply(null, a) > -1.5;
      });
    };
    // the first free place of those offered ([left, baseline] for a text w wide); these labels go first, so place names make way
    var label = function (text, offer) {
      var w = g.measureText(text).width, cands = offer(w);
      for (var k = 0; k < cands.length; k++) {
        var x = cands[k][0], y = cands[k][1];
        if (free([x - 2, y - 11, x + w + 2, y + 3])) { labels.unshift({ text: text, x: x, y: y, kind: "area" }); return; }
      }
    };
    var widest = function (rings) {                      // the ring with the widest part on screen: [x0, y0, x1, y1] or null
      var best = null;
      rings.forEach(function (r) { var bx = span([r]); if (bx && (!best || bx[2] - bx[0] > best[2] - best[0])) best = bx; });
      return best;
    };
    // ---- the modelled S4 sectors: dashed boxes, each with its value
    if (n) {
      g.strokeStyle = c.s4; g.lineWidth = 1; g.globalAlpha = 0.75; g.setLineDash([5, 4]);
      n.sectors.forEach(function (s) {
        var rings = sectorRings(s);
        if (!rings.length || s.max_s4 == null) return;
        path(g, rings); g.stroke(); obs.polys.push([rings.map(X.mercArr)]);
        var bx = widest(rings);
        if (bx) label("S4 model " + s.max_s4.toFixed(2), function (w) {
          var x = (bx[0] + bx[2]) / 2 - w / 2, y = (bx[1] + bx[3]) / 2 + 4;
          return [[x, y], [x, y - 18], [x, y + 18], [x, y - 36], [x, y + 36], [bx[0] + 12, y], [bx[2] - w - 12, y]];
        });
      });
      g.setLineDash([]);
    }
    // ---- ICAO advisory areas: a solid outline and the centre's codes
    drawn.forEach(function (d) {
      g.strokeStyle = c.icao; g.lineWidth = 1.8; g.globalAlpha = 0.9;
      path(g, d.rings); g.stroke(); obs.polys.push([d.rings.map(X.mercArr)]);
      var text = advisoryCode(d.a) + (inForce(d.a) ? "" : d.a.status === "ended" ? ", ended" : "");
      if (d.shape.rings) {                               // inside its widest part on screen, down the left edge; else beside the area
        var bx = widest(d.rings);
        if (bx) label(text, function (w) {
          var out = [];
          for (var y = bx[1] + 22; y < bx[3] - 12 && out.length < 12; y += 20) out.push([bx[0] + 12, y]);
          return out.concat([[bx[0], bx[3] + 22], [bx[0], bx[1] - 14], [bx[2] + 14, bx[1] + 14], [bx[0] - w - 14, bx[1] + 14]]);
        });
        return;
      }
      var sign = d.shape.kind === "dayside" ? 1 : -1;    // a day-side or night-side area: where the sun is highest (or lowest) on screen
      label(text, function (w) {
        var out = [];
        for (var i = 1; i < 12; i++) for (var j = 1; j < 8; j++) {
          var x = Math.max(10, Math.min(vw.w - w - 10, vw.w * i / 12 - w / 2)), y = vw.h * j / 8, ll = X.ll(x + w / 2, y);
          var alt = sign * sunAltitude(ll.lat, ll.lng, d.ms);
          if (alt > 3) out.push([x, y, alt]);
        }
        return out.sort(function (a, b) { return b[2] - a[2]; });
      });
    });
    // ---- the day-night line and the point where the sun is overhead
    if (dn !== null) {
      var m = X.mercArr(terminator(dn, 1)), s = sun(dn), q = X.cp(s.lat, s.lon);
      g.strokeStyle = c.line; g.lineWidth = 1.5; g.globalAlpha = 0.9; g.setLineDash([]);
      g.beginPath(); X.trace(g, m, false); g.stroke();
      for (var i = 2; i < m.length; i += 2) {
        var a = [m[i - 2] * vw.k + vw.ox, m[i - 1] * vw.k + vw.oy, m[i] * vw.k + vw.ox, m[i + 1] * vw.k + vw.oy];
        if (Math.max(a[0], a[2]) > 0 && Math.min(a[0], a[2]) < vw.w && Math.max(a[1], a[3]) > 0 && Math.min(a[1], a[3]) < vw.h) obs.lines.push(a);
      }
      if (q.x > 8 && q.x < vw.w - 8 && q.y > 8 && q.y < vw.h - 8) {
        g.beginPath(); g.arc(q.x, q.y, 5, 0, 2 * Math.PI); g.stroke();
        g.fillStyle = c.line; g.beginPath(); g.arc(q.x, q.y, 1.6, 0, 2 * Math.PI); g.fill();
        obs.circles.push([q.x, q.y, 6, false]);
        label("Sun overhead, " + hhmm(dn), function (w) { return [[q.x + 14, q.y + 4], [q.x - 14 - w, q.y + 4], [q.x - w / 2, q.y - 14], [q.x - w / 2, q.y + 24]]; });
      }
    }
    g.restore();
  }

  // tooltip rows for a point: [[label, text], ...]
  function lines(lat, lon) {
    if (!X || !X.day()) return [];
    var out = [], o = opts();
    lon = wrap180(lon);
    var n = nowcast(), s = n ? sectorAt(n.sectors, lat, lon) : null;
    if (s && s.max_s4 != null) {
      out.push(["Modelled S4", s.max_s4.toFixed(3) + " in ESA's nowcast, the highest in the sector " + s.sector + ": a model output, not a measurement"]);
      if (n.valid) out.push(["Model valid", o.time(n.valid)]);
      if (s.cells_050 || s.cells_080) {
        out.push(["Model cells", (s.cells_050 || 0) + " in the sector at or above 0.5, " + (s.cells_080 || 0) + " at or above 0.8 (ICAO's moderate and " +
          "severe thresholds for amplitude scintillation); a count of model cells, not a measured effect"]);
      }
    }
    var hit = advisories().filter(function (d) {
      return d.shape.rings ? inRings(lat, lon, d.rings) || inRings(lat, lon + 360, d.rings)
        : (sunAltitude(lat, lon, d.ms) >= 0) === (d.shape.kind === "dayside");
    });
    hit.slice(0, 2).forEach(function (d) {
      var a = d.a;
      out.push(["ICAO advisory", advisoryCode(a) + (a.level ? " (" + LEVEL_WORD[a.level] + ", observed by the centre)" : "")]);
      if (a.area_icao) out.push(["Area, as issued", a.area_icao + (d.shape.rings ? "" : "; drawn for " + o.time(new Date(d.ms).toISOString()))]);
      out.push(["Valid", advisoryValid(a, o) + ((a.advisories || []).length ? " (advisory " + a.advisories.join(", ") + ")" : "")]);
    });
    if (hit.length > 2) out.push(["", "and " + (hit.length - 2) + " more ICAO advisor" + (hit.length === 3 ? "y" : "ies") + " here"]);
    if (S.on.dn) {
      var ms = dnTime(), alt = sunAltitude(lat, lon, ms), up = alt >= 0, c = crossing(lat, lon, ms, up ? 1 : -1, 0);
      out.push(["Sun at " + hhmm(ms), Math.round(Math.abs(alt)) + "° " + (up ? "above the horizon (day side)" : "below the horizon (night side)")]);
      out.push(c ? [up ? "Sun goes down here" : "Sun went down here", o.time(new Date(c.t).toISOString())]
        : ["", "The sun does not cross the horizon here within 24 hours"]);
    }
    return out;
  }

  // one legend group per layer that is on, each on rows of its own
  function legend(el) {
    if (!X || !X.day()) return;
    var c = colours(), o = opts();
    var add = function (tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text) e.textContent = text; el.appendChild(e); return e; };
    var item = function (style, text) { var s = add("span"), sw = document.createElement("i"); sw.className = "swx-sw"; sw.setAttribute("style", style); s.appendChild(sw); s.appendChild(document.createTextNode(text)); };
    var mix = function (colour, alpha) { return "color-mix(in srgb, " + colour + " " + Math.round(alpha * 100) + "%, transparent)"; };
    var stripes = function (colour, n) { return "repeating-linear-gradient(45deg, " + colour + " 0 1.1px, transparent 1.1px " + n + "px)"; };
    if (S.on.sn) {
      add("span", "lg-break");
      var st = S.doc === null ? null : nowcastState(S.doc, o.now);
      if (!o.latest) add("span", "lg-h", S4_EARLIER + " (the map shows " + o.dayText(o.day) + ")");
      else if (!st) add("span", "lg-h", "Modelled S4 nowcast (ESA): loading…");
      else if (!st.ok) add("span", "lg-h", "Modelled S4 nowcast (ESA), a model output: no current reading");
      else {
        var n = st.nowcast;
        add("span", "lg-h", (n.label || S4_LABEL) + ". Highest value per sector" + (n.valid ? ", valid " + o.time(n.valid) : "") +
          (o.hour >= 0 ? " (the present, not the hour chosen)" : "") + ":");
        S4_CLASSES.forEach(function (t, k) { item("border:1px dashed " + c.s4 + ";background:" + mix(c.s4, S4_ALPHA[k] + 0.08), t); });
        add("span", "lg-note", "The shading steps are display choices, not alert levels." + (n.credit ? " " + n.credit : ""));
      }
    }
    if (S.on.ia) {
      add("span", "lg-break");
      add("span", "lg-h", "ICAO space weather advisory areas" + (o.hour >= 0 ? " in force in the hour chosen" : "") + ", in the issuing centre's codes:");
      item("border:1.5px solid " + c.icao + ";background:" + stripes(c.icao, 6), "MOD (moderate)");
      item("border:1.5px solid " + c.icao + ";background:" + stripes(c.icao, 3.4), "SEV (severe)");
      if (S.doc !== null) {
        var ast = advisoryState(S.doc, o.now), shown = ast.ok || ast.why === "unread-list" ? advisoryList(S.doc, o.day, o.latest, o.now, o.hour) : [];
        if (!shown.length) add("span", "lg-note", advisoryNote(S.doc, o));
      }
    }
    if (S.on.dn) {
      var ms = dnTime();
      add("span", "lg-break");
      add("span", "lg-h", "Day and night at " + o.time(new Date(ms).toISOString()) + ", " + dayNightWhen(o) + ":");
      item("border:1px solid " + mix(c.line, 0.5) + ";background:" + mix(c.night, 0.3), "Night side");
      item("height:0;border-top:2px solid " + c.line + ";outline:0;border-radius:0", "Sun on the horizon at ground level");
      add("span", "lg-note", WHY_DAY_NIGHT);
    }
  }
  function notes() {
    if (!X || !X.day()) return [];
    var out = [], o = opts();
    if (S.on.sn) out.push(S.doc === null && o.latest ? "Loading the modelled S4 nowcast…" : nowcastNote(S.doc, o));
    if (S.on.ia) out.push(S.doc === null ? "Loading the ICAO advisory list…" : advisoryNote(S.doc, o));
    if (S.on.dn) out.push(dayNightNote(o, dnTime()));
    return out;
  }
  function hash() { return KEYS.map(function (k) { return S.on[k] ? "&" + k + "=1" : ""; }).join(""); }
  function boxes() { KEYS.forEach(function (k) { var b = document.getElementById("lyr-" + k); if (b) b.checked = S.on[k]; }); }
  function fromHash(hp) {
    KEYS.forEach(function (k) { S.on[k] = hp[k] === "1"; });
    if (X) { boxes(); load(); setTimeout(X.changed, 0); }
  }
  function attach(ctx) {
    X = ctx; boxes();
    KEYS.forEach(function (k) {
      var b = document.getElementById("lyr-" + k);
      if (b) b.addEventListener("change", function () { S.on[k] = b.checked; load(); X.changed(); });
    });
    setInterval(function () {                            // the line moves a quarter of a degree a minute; the file is written hourly
      if (document.hidden || !(S.on.sn || S.on.ia || S.on.dn)) return;
      load();
      if (X.isLatest() || S.on.sn || S.on.ia) X.changed();
    }, REFRESH_MS);
  }
  api.attach = attach; api.fromHash = fromHash; api.hash = hash; api.load = load; api.under = under; api.over = over;
  api.lines = lines; api.legend = legend; api.notes = notes;
})(typeof window !== "undefined" ? window : globalThis);
