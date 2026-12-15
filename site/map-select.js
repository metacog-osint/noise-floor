/* Noisefloor map: a box drawn on the map and a counts-only summary of the day inside it (severe GPS error, worse than
   93 m). Sums are over cells, so an aircraft that crossed several cells is counted in each: the totals are
   aircraft-cell visits, not distinct aircraft. Only cells with FLOOR or more aircraft are summed, the same floor the map
   colours by. No aircraft identifiers, positions or tracks: the day files hold none. map.js supplies the cells, the
   events and the hour file; this file does the arithmetic and the words. */
(function (root) {
  "use strict";
  var FLOOR = 5;

  function clampLat(x) { return Math.max(-85, Math.min(85, x)); }
  function r2(x) { return Math.round(x * 100) / 100; }

  // two corners [lat, lon] -> { s, w, n, e }; longitudes may run past 180 (the map shows -200 to 200)
  function box(a, b) {
    var s = clampLat(Math.min(a[0], b[0])), n = clampLat(Math.max(a[0], b[0]));
    var w = Math.max(-200, Math.min(a[1], b[1])), e = Math.min(200, Math.max(a[1], b[1]));
    return { s: r2(s), w: r2(w), n: r2(n), e: r2(e) };
  }
  function valid(bx) {
    return !!bx && [bx.s, bx.w, bx.n, bx.e].every(isFinite) && bx.n > bx.s && bx.e > bx.w && bx.e - bx.w < 360;
  }
  // "s,w,n,e" for the link, and back; null for anything else
  function toHash(bx) { return [bx.s, bx.w, bx.n, bx.e].map(function (x) { return x.toFixed(2); }).join(","); }
  function fromHash(text) {
    var v = String(text || "").split(",").map(Number);
    if (v.length !== 4) return null;
    var bx = box([v[0], v[1]], [v[2], v[3]]);
    return valid(bx) ? bx : null;
  }
  function inBox(bx, lat, lon) {
    if (lat < bx.s || lat > bx.n) return false;
    return [lon, lon + 360, lon - 360].some(function (x) { return x >= bx.w && x <= bx.e; });
  }

  /* cells: [{ h, lat, lon, n, bad }] for the day (n aircraft, bad with severe GPS error). Returns the cells in the box
     at or over the floor (rows, sorted by h3) and the totals; `under` counts the box's cells left out under the floor. */
  function summarise(bx, cells) {
    var rows = [], under = 0, visits = 0, badVisits = 0;
    cells.forEach(function (c) {
      if (!inBox(bx, c.lat, c.lon)) return;
      if (c.n < FLOOR) { under++; return; }
      rows.push(c); visits += c.n; badVisits += c.bad;
    });
    rows.sort(function (p, q) { return p.h < q.h ? -1 : p.h > q.h ? 1 : 0; });
    return { cells: rows.length, under: under, visits: visits, bad: badVisits,
             share: visits ? 100 * badVisits / visits : null, rows: rows };
  }

  /* The hour with the most aircraft-cell visits with severe GPS error inside the box, counting only cell-hours at or
     over the floor. hours: the hour file's `hours` (24 lists of [h3, aircraft, bad_live]); inside(h3) -> bool.
     Returns { hour, bad } or null when no cell-hour in the box had any. Ties go to the earlier hour. */
  function peakHour(hours, inside) {
    var best = null;
    (hours || []).forEach(function (rows, hr) {
      var bad = 0;
      (rows || []).forEach(function (r) { if (r[1] >= FLOOR && inside(r[0])) bad += r[2]; });
      if (bad > 0 && (!best || bad > best.bad)) best = { hour: hr, bad: bad };
    });
    return best;
  }

  /* Events whose regions (H3 res-2 ids in e.cells) hold at least one summed cell. parents: { res-2 id: true } of the
     summed cells. Returns the events in their given order. */
  function touching(events, parents) {
    return (events || []).filter(function (e) { return (e.cells || []).some(function (c) { return parents[c]; }); });
  }

  function num(x) { return Number(x).toLocaleString("en-US"); }
  function pct(x) { return x === null ? "–" : x < 0.1 && x > 0 ? "under 0.1%" : (Math.round(x * 10) / 10) + "%"; }

  // the panel's lines: [label, text] pairs; s from summarise
  function lines(s) {
    if (!s.cells) {
      return [["Cells", "None with " + FLOOR + " or more aircraft in this box on this day" +
               (s.under ? " (" + num(s.under) + " with 3 or 4 aircraft left out)" : "") + "."]];
    }
    return [
      ["Cells", num(s.cells) + " with " + FLOOR + " or more aircraft" + (s.under ? "; " + num(s.under) + " with 3 or 4 aircraft left out" : "")],
      ["Aircraft-cell visits", num(s.visits)],
      ["With severe GPS error", num(s.bad) + " (" + pct(s.share) + " of visits)"]
    ];
  }

  var NOTE = "A lower bound, not an alert. Totals add up cells, so an aircraft that crossed several cells is counted in " +
             "each: they are aircraft-cell visits, not numbers of different aircraft. Only cells with " + FLOOR + " or more " +
             "aircraft are summed, and aircraft that stop sending a position are not counted.";

  function fileName(day, ext) { return "noisefloor-" + day + "-area." + ext; }

  var api = { FLOOR: FLOOR, NOTE: NOTE, box: box, valid: valid, toHash: toHash, fromHash: fromHash, inBox: inBox,
              summarise: summarise, peakHour: peakHour, touching: touching, lines: lines, pct: pct, fileName: fileName };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.NFSelect = api;
})(this);
