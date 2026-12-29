/* Noisefloor map export: GeoJSON, CSV and PNG of the current view, built in the browser from the day's cells.
   Only cells the current measure colours are exported (cells under the aircraft floor are left out). map.js supplies
   the rows and draws the map part of the PNG; this file builds the files and lays out the picture. */
(function (root) {
  "use strict";
  var CREDIT = "Contains data derived from adsb.lol (ODbL 1.0)";
  var LICENSE = "https://opendatacommons.org/licenses/odbl/1-0/";
  var SITE = "https://noisefloor.theintelligence.company";

  // Column names by measure; "aircraft" and "degraded" count 10 m-capable aircraft on the accuracy measure.
  function columns(measure) {
    var base = ["h3", "lat", "lon"];
    if (measure === "miss") return base.concat(["aircraft", "usual_aircraft", "fewer_pct"]);
    if (measure === "chg") return base.concat(["aircraft", "degraded", "share_pct", "usual_share_pct", "change_points"]);
    return base.concat(["aircraft", "degraded", "share_pct"]);
  }
  function r2(x) { return Math.round(x * 100) / 100; }
  // e is map.js's reading of a cell; null when the cell is not coloured (no value, or under the floor)
  function row(measure, h3id, latlon, e) {
    if (!e || e.cls === "low" || e.share === null || e.share === undefined) return null;
    var out = { h3: h3id, lat: Math.round(latlon[0] * 1e4) / 1e4, lon: Math.round(latlon[1] * 1e4) / 1e4, aircraft: e.n };
    if (measure === "miss") { out.usual_aircraft = e.usual; out.fewer_pct = r2(e.share); }
    else {
      out.degraded = e.bad;
      if (measure === "chg") { out.share_pct = r2(e.today); out.usual_share_pct = r2(e.usual); out.change_points = r2(e.share); }
      else out.share_pct = r2(e.share);
    }
    return out;
  }

  function csv(meta, rows) {
    var cols = columns(meta.measure);
    var head = ["# " + CREDIT, "# Licence: " + LICENSE, "# Source: " + SITE, "# Day (UTC): " + meta.day,
                "# Measure: " + meta.label, "# Cells: " + (meta.cells || "H3 resolution 4 in the map view; lat and lon are the cell centre"),
                "# " + meta.note];
    return head.concat([cols.join(",")], rows.map(function (r) {
      return cols.map(function (c) { return r[c] === null || r[c] === undefined ? "" : r[c]; }).join(",");
    })).join("\n") + "\n";
  }

  // boundary: h3 id -> [[lon, lat], ...]; a ring across 180 degrees gets longitudes above 180 so it stays one piece
  function ring(pts) {
    var lons = pts.map(function (p) { return p[0]; });
    var across = Math.max.apply(null, lons) - Math.min.apply(null, lons) > 180;
    var out = pts.map(function (p) { return [Math.round((across && p[0] < 0 ? p[0] + 360 : p[0]) * 1e5) / 1e5, Math.round(p[1] * 1e5) / 1e5]; });
    var a = out[0], z = out[out.length - 1];
    if (a[0] !== z[0] || a[1] !== z[1]) out.push(a.slice());
    return out;
  }
  function geojson(meta, rows, boundary) {
    return JSON.stringify({
      type: "FeatureCollection",
      attribution: CREDIT, license: LICENSE, source: SITE, day: meta.day, measure: meta.label, note: meta.note,
      features: rows.map(function (r) {
        var p = {};
        columns(meta.measure).forEach(function (c) { if (c !== "lat" && c !== "lon") p[c] = r[c]; });
        return { type: "Feature", geometry: { type: "Polygon", coordinates: [ring(boundary(r.h3))] }, properties: p };
      })
    });
  }

  function fileName(meta, ext) { return "noisefloor-" + meta.day + "-" + meta.measure + "." + ext; }

  // greedy word wrap; width(text) gives the drawn width
  function wrap(text, max, width) {
    var out = [], line = "";
    String(text).split(/\s+/).forEach(function (w) {
      var next = line ? line + " " + w : w;
      if (line && width(next) > max) { out.push(line); line = w; } else line = next;
    });
    if (line) out.push(line);
    return out;
  }
  // flows legend items (a swatch and words) into rows no wider than max
  function flow(items, max, width) {
    var out = [[]], x = 0;
    items.forEach(function (it) {
      var w = 22 + width(it.text);
      if (x && x + w > max) { out.push([]); x = 0; }
      out[out.length - 1].push({ item: it, x: x });
      x += w + 16;
    });
    return out;
  }

  /* The picture: a title band, the map, then legend, note and credit, each on its own lines so nothing overlaps.
     o: width, height (map part), title, sub, legend [{colour | pattern, text}], note, colours {bg, fg, mut},
     drawMap(g). Returns a canvas at twice the CSS size. */
  function picture(o) {
    var FONT = 'system-ui, -apple-system, "Segoe UI", Roboto, sans-serif', PAD = 16, K = 2;
    var W = Math.max(o.width, 480), inner = W - 2 * PAD;
    var c = document.createElement("canvas"), g = c.getContext("2d");
    function widthIn(font) { g.font = font + FONT; return function (t) { return g.measureText(t).width; }; }
    var title = wrap(o.title, inner, widthIn("600 17px ")), sub = wrap(o.sub, inner, widthIn("13px "));
    var legend = flow(o.legend, inner, widthIn("12.5px "));
    var note = wrap(o.note, inner, widthIn("12.5px ")), credit = wrap(CREDIT + " · Land: Natural Earth · " + SITE.slice(8), inner, widthIn("600 12.5px "));
    var top = PAD + title.length * 23 + sub.length * 18 + 8;
    var bottom = 12 + legend.length * 21 + 6 + note.length * 17 + 8 + credit.length * 17 + PAD;
    var H = top + o.height + bottom;
    c.width = W * K; c.height = H * K;
    g.setTransform(K, 0, 0, K, 0, 0);
    g.fillStyle = o.colours.bg; g.fillRect(0, 0, W, H);
    g.textBaseline = "top";
    var y = PAD;
    function lines(list, font, colour, step) {
      g.font = font + FONT; g.fillStyle = colour;
      list.forEach(function (t) { g.fillText(t, PAD, y); y += step; });
    }
    lines(title, "600 17px ", o.colours.fg, 23);
    lines(sub, "13px ", o.colours.mut, 18);
    g.save();
    g.translate((W - o.width) / 2, top);
    g.beginPath(); g.rect(0, 0, o.width, o.height); g.clip();
    o.drawMap(g);
    g.restore();
    y = top + o.height + 12;
    legend.forEach(function (rowItems) {
      rowItems.forEach(function (p) {
        g.fillStyle = p.item.colour; g.fillRect(PAD + p.x, y + 1, 16, 12);
        if (p.item.pattern) { g.fillStyle = p.item.pattern(g); g.fillRect(PAD + p.x, y + 1, 16, 12); }
        g.strokeStyle = o.colours.mut; g.lineWidth = 0.5; g.strokeRect(PAD + p.x, y + 1, 16, 12);
        g.font = "12.5px " + FONT; g.fillStyle = o.colours.fg; g.fillText(p.item.text, PAD + p.x + 22, y);
      });
      y += 21;
    });
    y += 6;
    lines(note, "12.5px ", o.colours.mut, 17);
    y += 8;
    lines(credit, "600 12.5px ", o.colours.fg, 17);
    return c;
  }

  function save(name, blob) {
    var a = document.createElement("a");
    a.href = URL.createObjectURL(blob); a.download = name;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(function () { URL.revokeObjectURL(a.href); }, 10000);
  }

  var api = { CREDIT: CREDIT, columns: columns, row: row, csv: csv, geojson: geojson, ring: ring, fileName: fileName,
              wrap: wrap, flow: flow, picture: picture, save: save };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.NFExport = api;
})(this);
