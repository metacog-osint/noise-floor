/* Noisefloor map: the "Notable places" layer. Numbered marks at the places tools/hotspots.py ranked for the day
   (/data/hotspots/<day>.json), the words for a mark's tip, and the "Notable places" list under the map. Each place is
   there because it moved furthest from its own usual level; the file says why, in words, and which measurements back
   it. A ranked list of measurements: not a warning, not a prediction. map.js draws and wires it. */
(function (root) {
  "use strict";
  var R = 10;                                          // a mark's radius, px

  function marks(places, cp) {                         // [{p, x, y, r}] in container pixels
    return (places || []).map(function (p) { var q = cp(p.lat, p.lon); return { p: p, x: q.x, y: q.y, r: R + (p.rank <= 3 ? 2 : 0) }; });
  }
  function at(list, pt) {                              // the mark under a point, the nearest one inside its ring
    var best = null, bd = Infinity;
    (list || []).forEach(function (m) {
      var d = Math.hypot(m.x - pt.x, m.y - pt.y);
      if (d <= m.r + 3 && d < bd) { bd = d; best = m; }
    });
    return best;
  }
  function draw(g, list, o) {                          // o: {fill, text, halo, focus (rank)}
    g.save();
    list.slice().reverse().forEach(function (m) {      // rank 1 on top
      g.beginPath(); g.arc(m.x, m.y, m.r, 0, 2 * Math.PI);
      g.fillStyle = o.fill; g.fill();
      g.lineWidth = 2.5; g.strokeStyle = o.halo; g.stroke();
      if (o.focus === m.p.rank) { g.beginPath(); g.arc(m.x, m.y, m.r + 4, 0, 2 * Math.PI); g.lineWidth = 2; g.strokeStyle = o.fill; g.stroke(); }
      g.fillStyle = o.text; g.font = "700 " + (m.r > R ? 12 : 11) + 'px system-ui, -apple-system, "Segoe UI", Roboto, sans-serif';
      g.textAlign = "center"; g.textBaseline = "middle"; g.fillText(String(m.p.rank), m.x, m.y + 0.5);
    });
    g.restore();
  }
  function cap(s) { return s.charAt(0).toUpperCase() + s.slice(1); }
  function name(p) { return p.label || p.where || (Math.abs(p.lat).toFixed(1) + "°" + (p.lat >= 0 ? "N" : "S") + " " + Math.abs(p.lon).toFixed(1) + "°" + (p.lon >= 0 ? "E" : "W")); }
  var KIND = { "new": "New", above: "Above its usual level", growing: "Growing", spread: "Spread from next door", spoofing: "Spoofing above usual", ended: "Ended" };
  function kinds(p) { return (p.kinds || []).map(function (k) { return KIND[k] || k; }).join(" · "); }
  // coverage and calibration where the place lies (tools/hotspots.py, from the day's coverage block)
  var COVER = { not_covered: "part of this place was not covered that day: too few aircraft to see interference there",
                thin: "thin that day in part of this place: few aircraft heard, so some of it goes unmeasured" };
  function calText(c) { return c.text + (c.affects ? " This touches the measure the ranking uses." : " The ranking does not use that measure."); }
  // tip rows ([label, value]) for map.js renderTip
  function describe(p) {
    var out = [["", "Notable place " + p.rank + " · " + name(p)], ["What changed", kinds(p)]];
    (p.reasons || []).forEach(function (r, i) { out.push([i ? "" : "Why it is listed", r]); });
    if (p.unusual) out.push(["Against its own normal", p.unusual]);
    out.push(["Measured by", (p.lanes || []).join("; ")]);
    if (COVER[p.coverage]) out.push(["Coverage", COVER[p.coverage]]);
    (p.calibration || []).forEach(function (c) { out.push(["Calibration", calText(c)]); });
    out.push(["", "Ranked against this place's own usual level: a measurement, not a warning or a prediction"]);
    out.prose = true;
    return out;
  }
  function empty(doc, file) {
    if (file === null) return "No ranking for this day yet: it needs the day's aircraft map.";
    if (file && file.hour != null && file.places && !file.places.length) return "Nothing moved far enough from this hour's own usual level to be listed in this hour" +
      (file.baseline_days < 30 ? " (only " + file.baseline_days + " earlier days to compare with)." : ".");
    if (file && file.places && !file.places.length) return "Nothing moved far enough from its own usual level to be listed on this day" +
      (file.baseline_days < 30 ? " (only " + file.baseline_days + " earlier days to compare with)." : ".");
    return "";
  }
  // the file's "unusual" line is about the first of these that the place has (tools/hotspots.py); when that is also the
  // reason shown, the line would say it twice
  var ORDER = ["new", "above", "spoofing", "spread", "growing", "ended"];
  function repeats(p) {
    var ks = p.kinds || [], lead = ORDER.filter(function (k) { return ks.indexOf(k) >= 0; })[0];
    return !!(p.reasons || []).length && lead === ks[0];
  }
  // the list under the map: one row per place, a button that shows it on the map. max: how many to draw (0 for all)
  function list(el, doc, file, onShow, max) {
    el.textContent = "";
    var places = (file && file.places) || [];
    (max ? places.slice(0, max) : places).forEach(function (p) {
      var li = doc.createElement("li"), b = doc.createElement("button");
      b.type = "button"; b.className = "hot-n"; b.textContent = String(p.rank);
      b.setAttribute("aria-label", "Show place " + p.rank + ", " + name(p) + ", on the map");
      b.addEventListener("click", function () { onShow(p); });
      var t = doc.createElement("div"), h = doc.createElement("button");
      h.type = "button"; h.className = "linkish hot-name"; h.textContent = cap(name(p));
      h.addEventListener("click", function () { onShow(p); });
      var k = doc.createElement("span"); k.className = "hot-kinds"; k.textContent = kinds(p);
      var u = doc.createElement("p"); u.className = "hot-why"; u.textContent = (p.reasons || [])[0] || "";
      var m = doc.createElement("p"); m.className = "hot-meta"; m.textContent = (p.unusual && !repeats(p) ? p.unusual + " " : "") + "Measured by: " + (p.lanes || []).join("; ") + ".";
      t.appendChild(h); t.appendChild(doc.createTextNode(" ")); t.appendChild(k); t.appendChild(u); t.appendChild(m);
      var notes = (COVER[p.coverage] ? [cap(COVER[p.coverage]) + "."] : []).concat((p.calibration || []).map(function (c) { return "Calibration: " + calText(c); }));
      if (notes.length) { var w = doc.createElement("p"); w.className = "hot-meta hot-cal"; w.textContent = notes.join(" "); t.appendChild(w); }
      li.appendChild(b); li.appendChild(t); el.appendChild(li);
    });
    return places.length;
  }

  var api = { R: R, marks: marks, at: at, draw: draw, describe: describe, list: list, empty: empty, name: name, kinds: kinds, repeats: repeats };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.NFHot = api;
})(this);
