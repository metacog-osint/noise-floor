/* Noisefloor map: weather balloon launch sites (/data/sonde-sites.json, tools/sonde_site_rank.py). Each upper-air
   station that is launching, as a dot sized by its value out of 100: where interference is measured or suspected
   nearby and Noisefloor's aircraft see little of the sky, so a balloon there would add most. Filled where SondeHub's
   volunteer receivers hear the site's balloons; hollow where they don't, so a receiver would be needed; a dotted ring
   where the site scored under 20 and wasn't checked. A score of where a sensor would help, not a measurement of
   interference. map.js draws and wires it; the words for a dot's tip and the layer's note are here. */
(function (root) {
  "use strict";
  var MIN_R = 2.5, MAX_R = 9;                         // a dot's radius, px, at value 0 and 100

  function radius(v) { return MIN_R + (MAX_R - MIN_R) * Math.sqrt(Math.max(0, Math.min(100, v || 0)) / 100); }
  function heard(p) { return p.heard_by_sondehub === true ? "yes" : p.heard_by_sondehub === false ? "no" : "unknown"; }
  // The sites drawn: launching ones only, lowest value first so the highest sit on top.
  function sites(fc) {
    return ((fc && fc.features) || []).filter(function (f) { return f.properties && f.properties.launching; })
      .map(function (f) { return { p: f.properties, lat: f.geometry.coordinates[1], lon: f.geometry.coordinates[0] }; })
      .sort(function (a, b) { return (a.p.value || 0) - (b.p.value || 0); });
  }
  function scale(zoom) { return zoom == null ? 1 : Math.max(0.5, Math.min(1, (zoom - 1) / 3)); }   // smaller dots zoomed out, where 300 crowd
  function marks(list, cp, zoom) { var k = scale(zoom); return list.map(function (s) { var q = cp(s.lat, s.lon); return { s: s, x: q.x, y: q.y, r: radius(s.p.value) * k }; }); }
  function at(ms, pt) {                                // the dot under a point: the nearest within its radius + 4 px
    var best = null, bd = Infinity;
    (ms || []).forEach(function (m) {
      var d = Math.hypot(m.x - pt.x, m.y - pt.y);
      if (d <= m.r + 4 && d < bd) { bd = d; best = m; }
    });
    return best;
  }
  function draw(g, ms, o) {                            // o: {color, halo, focus (wmo), inView(m)}
    g.save(); g.strokeStyle = o.color; g.fillStyle = o.color;
    ms.forEach(function (m) {
      if (o.inView && !o.inView(m)) return;
      var h = heard(m.s.p);
      g.beginPath(); g.arc(m.x, m.y, m.r, 0, 2 * Math.PI);
      g.globalAlpha = 1; g.lineWidth = 3; g.strokeStyle = o.halo; g.stroke(); g.strokeStyle = o.color;   // a halo ring, never a fill: cells stay visible
      if (h === "yes") { g.fillStyle = o.color; g.globalAlpha = 0.75; g.fill(); g.globalAlpha = 1; }
      g.lineWidth = 1.5; g.setLineDash(h === "unknown" ? [1.5, 2] : []); g.stroke(); g.setLineDash([]);
      if (o.focus && o.focus === m.s.p.wmo) {
        g.strokeStyle = o.focusColor || o.color; g.lineWidth = 2; g.beginPath(); g.arc(m.x, m.y, m.r + 4, 0, 2 * Math.PI); g.stroke(); g.strokeStyle = o.color;
      }
    });
    g.restore();
  }
  function pct(x) { return x == null ? "–" : Math.round(x * 100) + "%"; }
  function areaName(fc, id) {                          // the file's own name for an area id ("black-sea" -> "Black Sea")
    var a = ((fc && fc.areas) || []).filter(function (x) { return x && x.id === id; })[0];
    return a && a.name ? a.name : id;
  }
  // tip rows ([label, value]) for map.js renderTip
  function describe(s, fc) {
    var p = s.p, out = [["", "Weather balloon launch site " + p.name + (p.country_name || p.country ? " (" + (p.country_name || p.country) + ")" : "") + (p.wmo ? " · WMO " + p.wmo : "")]];
    out.push(["Value", (p.value == null ? "–" : p.value.toFixed(0)) + " of 100" + (p.rank ? ", rank " + p.rank : "")]);
    out.push(["Aircraft see", pct(p.aircraft_cover) + " of the ground within 300 km"]);
    var near = p.measured > 0 && p.measured >= (p.suspected || 0) && p.measured_km != null ? "measured " + p.measured_km.toLocaleString() + " km away"
      : p.suspected > 0 && p.area && p.area_km != null ? "suspected: " + areaName(fc, p.area) + ", " + p.area_km.toLocaleString() + " km away" : "none within 700 km";
    out.push(["Nearest interference", near]);
    var days = fc && fc.heard_days ? " (" + fc.heard_days.join(" to ") + ")" : "";
    out.push(["SondeHub hears it", p.heard_by_sondehub === true ? (p.heard || 0) + " flight" + (p.heard === 1 ? "" : "s") + " in 7 days" + days
      : p.heard_by_sondehub === false ? "no: a receiver in range would be needed" : "not checked (scored under 20)"]);
    out.push(["", "Where a balloon would add most, not a measurement of interference"]);
    return out;
  }
  function note(fc) {                                  // the layer's paragraph under the panel
    if (!fc) return "Weather balloon launch sites: loading…";
    var all = sites(fc), hear = all.filter(function (s) { return s.p.heard_by_sondehub === true; }).length;
    return "Weather balloon launch sites (" + all.length + " launching; scored " + (fc.made || "").slice(0, 10) + "): each dot is an upper-air " +
      "station, larger where a balloon would add most as a GPS-interference sensor, which is where interference is measured or suspected " +
      "nearby and Noisefloor's aircraft see little of the sky (value out of 100 = aircraft gap × nearness to interference). Filled: SondeHub's " +
      "volunteer receivers hear its balloons (" + hear + " of " + all.length + "); hollow: they don't, so a receiver would be needed; dotted: scored under 20, " +
      "not checked. A score, not a measurement. How sites are scored: Weather balloons page. " + (fc.credit || "");
  }

  var api = { areaName: areaName, radius: radius, scale: scale, sites: sites, marks: marks, at: at, draw: draw, describe: describe, note: note };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.NFSondeSites = api;
})(this);
