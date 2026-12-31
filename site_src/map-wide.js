/* Noisefloor map: larger cells when zoomed out. The day's H3 resolution-4 cells (about 45 km across) are added up into
   the resolution-3 cells that contain them (about 120 km). Only a smaller cell that is itself coloured is added, so the
   5-aircraft floor and the "one affected aircraft is subtracted" rule hold in every part of the sum. The value is a
   pooled share, weighted by aircraft: an average of the smaller cells' shares would let a cell with 5 aircraft count as
   much as one with 500. An aircraft that crossed several smaller cells is counted in each, so the sums are aircraft-cell
   visits, not distinct aircraft. Nothing is smoothed or spread into a neighbouring cell. map.js supplies each cell's
   reading (its evaluate()) and draws the result. */
(function (root) {
  "use strict";
  var MAX_ZOOM = 4;                                    // larger cells below this zoom: a smaller one is under about 5 pixels there

  function on(chosen, zoom, measure, hourShown) {      // an hour file holds only cells with an affected aircraft, so its sums would read high
    return !!chosen && zoom < MAX_ZOOM && measure !== "spf" && !(hourShown >= 0);
  }
  function classOf(share, breaks) {                    // the same classes as the smaller cells
    var k = 0;
    while (k < breaks.length && share >= breaks[k]) k++;
    return k === 0 ? "quiet" : k - 1;
  }
  // rows: [{ p: larger cell, e: map.js's reading of a smaller one, or null, u: aircraft heard there whose accuracy is
  // unknown }] -> { p: reading of the larger cell }. The unknown ones are counted, never added to the share
  function rollup(measure, breaks, rows) {
    var out = {};
    rows.forEach(function (r) {
      if (!r.e) return;
      var o = out[r.p] || (out[r.p] = { n: 0, bad: 0, kids: 0, excess: 0, before: 0, worst: null, unknown: 0 });
      if (r.e.share === null) return;                  // under the floor, or no usual level: drawn as low coverage if alone
      o.kids++; o.n += r.e.n; o.bad += r.e.bad; o.unknown += r.u || 0;
      o.excess += Math.max(r.e.bad - 1, 0);
      if (measure === "miss") o.before += r.e.usual;
      else if (measure === "chg") o.before += r.e.usual * r.e.n;
      if (o.worst === null || r.e.share > o.worst) o.worst = r.e.share;
    });
    Object.keys(out).forEach(function (p) {
      var o = out[p];
      if (!o.kids) { o.cls = "low"; o.share = null; return; }
      if (measure === "miss") { o.usual = o.before; o.share = 100 * (1 - o.n / o.usual); }
      else {
        o.share = o.today = 100 * o.excess / o.n;
        if (measure === "chg") { o.usual = o.before / o.n; o.share = o.today - o.usual; }
      }
      o.cls = classOf(o.share, breaks);
    });
    return out;
  }
  function value(measure, x) {
    return measure === "miss" ? (x >= 0 ? Math.round(x) + "% fewer" : Math.round(-x) + "% more")
      : measure === "chg" ? (x >= 0 ? "+" : "") + x.toFixed(1) + " points" : x.toFixed(1) + "%";
  }
  // the row for aircraft heard with no accuracy reading within a minute, as a list to join on (empty when there are none)
  function unknownRow(measure, n) {                    // the 10 m measure counts only aircraft known to be capable of it
    return n > 0 && measure !== "acc" ? [["Accuracy unknown", n.toLocaleString("en-US") + " more heard, not in the counts here"]] : [];
  }
  function lines(measure, o) {                         // the tooltip's rows for a larger cell
    var out = [["Larger cell", "about 120 km across, added up from " + (o.kids || "no") + " smaller cell" + (o.kids === 1 ? "" : "s") + " with enough aircraft"]];
    if (!o.kids) return out.concat([["Share", "low coverage: no smaller cell here had enough aircraft to measure"]]);
    out.push([measure === "acc" ? "10 m-capable aircraft" : "Aircraft", o.n.toLocaleString("en-US") + " (counted once in each smaller cell)"]);
    if (measure === "miss") out.push(["Usual aircraft (14-day medians added)", Math.round(o.usual).toLocaleString("en-US")]);
    else out.push([measure === "acc" ? "Worse than 10 m" : "Worse than 93 m", o.bad.toLocaleString("en-US")]);
    out = out.concat(unknownRow(measure, o.unknown));
    if (measure === "chg") { out.push(["Share today", o.today.toFixed(1) + "%"]); out.push(["Usual", o.usual.toFixed(1) + "%"]); }
    out.push([measure === "chg" || measure === "miss" ? "Change" : "Share", value(measure, o.share) +
              (o.excess < o.bad && measure !== "miss" ? " (one affected aircraft in each smaller cell is not counted)" : "")]);
    if (o.kids > 1) out.push(["Highest smaller cell", value(measure, o.worst)]);
    return out;
  }
  var NOTE = " Zoomed out, the map shows larger cells about 120 km across. Each adds up its smaller cells that had enough " +
             "aircraft, so a small area of interference can look weaker than it does closer in. The counts, table and data files keep the smaller cells.";

  var api = { MAX_ZOOM: MAX_ZOOM, NOTE: NOTE, on: on, rollup: rollup, lines: lines, unknownRow: unknownRow };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.NFWide = api;
})(this);
