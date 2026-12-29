/* Noisefloor map: the card a click opens, with what every layer that is on says at that point. map.js gathers the
   parts (the mark clicked, if any; the aircraft cell and the area layers there; the notable place the area belongs to;
   the marks of other layers nearby) and this file puts them in one list of rows for the tip: a heading row per part,
   no row twice, and at most one nearby row per kind of mark, the nearest. */
(function (root) {
  "use strict";
  var NEAR_PX = 28;                                    // marks within this many pixels of the click count as nearby

  // parts: [{title, rows: [[label, value], ...]}]. The first part keeps its own heading row; the others get a
  // section row ([title, "", "s"]) when they have rows. Rows already shown (same label and value) are dropped.
  function compose(parts) {
    var out = [], seen = {};
    (parts || []).forEach(function (p, i) {
      var rows = (p.rows || []).filter(function (r) {
        if (!r) return false;
        var k = r[0] + "\u0001" + (typeof r[1] === "object" ? JSON.stringify(r[1]) : r[1]);
        if (seen[k]) return false;
        seen[k] = true; return true;
      });
      if (!rows.length) return;
      if (out.length && p.title) out.push([p.title, "", "s"]);
      out = out.concat(rows);
    });
    return out.length ? out : null;
  }
  // marks: [{kind, label, x, y, text, skip}] in container pixels (text may be a function, called only for the rows kept). The nearest mark of each kind within NEAR_PX of pt,
  // leaving out the one clicked (skip), as rows [label, text], in the order the kinds first appear.
  function nearby(marks, pt, px) {
    var lim = px || NEAR_PX, best = {}, order = [];
    (marks || []).forEach(function (m) {
      if (m.skip) return;
      var d = Math.hypot(m.x - pt.x, m.y - pt.y);
      if (d > lim) return;
      if (!(m.kind in best)) order.push(m.kind);
      if (!best[m.kind] || d < best[m.kind].d) best[m.kind] = { d: d, m: m };
    });
    return order.map(function (k) { var m = best[k].m; return [m.label, typeof m.text === "function" ? m.text() : m.text]; });
  }
  // the notable place (map-hot.js) whose areas include region r2, as one row
  function hotRow(places, r2, kindsText) {
    var p = (places || []).filter(function (x) { return (x.regions || []).indexOf(r2) >= 0; })[0];
    return p ? ["Notable place " + p.rank, kindsText ? kindsText(p) : (p.kinds || []).join(", ")] : null;
  }

  var api = { compose: compose, nearby: nearby, hotRow: hotRow, NEAR_PX: NEAR_PX };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.NFCard = api;
})(this);
