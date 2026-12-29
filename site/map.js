/* Noisefloor public map: GNSS degradation per H3 hex from ADS-B (adsb.lol, ODbL).
   Data: /data/gnss/<day>.json (cells: h3, aircraft, bad_live, bad_raw, capable, capable_bad10) and
   /data/events/<day>.json (anomaly events, bursts and SBAS flags from pipeline/pnt_analysis.py).
   One canvas layer draws land and hexes; hover/click looks up the hex under the pointer. */
(function () {
  "use strict";
  var MEASURES = {
    jam: { label: "Severe GPS error (worse than 93 m)", unit: "of aircraft degraded",
           breaks: [2, 5, 10, 25], classes: ["Under 2%", "2–5%", "5–10%", "10–25%", "25% or more"] },
    acc: { label: "Accuracy loss (worse than 10 m, capable aircraft)", unit: "of 10 m-capable aircraft degraded",
           breaks: [10, 25, 50, 75], classes: ["Under 10%", "10–25%", "25–50%", "50–75%", "75% or more"] },
    chg: { label: "Change from usual (93 m)", unit: "percentage points above the cell's usual share",
           breaks: [5, 10, 25, 50], classes: ["Under 5 points above usual", "5–10 points", "10–25 points", "25–50 points", "50 points or more"] },
    miss: { label: "Fewer aircraft than usual", unit: "fewer aircraft than the cell's usual count",
            breaks: [30, 50, 70, 90], classes: ["Under 30% fewer, or more", "30–50% fewer", "50–70% fewer", "70–90% fewer", "90% or more fewer"] },
    spf: { label: "Spoofing (regions)", unit: "of aircraft-hours in active spoofing episodes", breaks: [], classes: [] }   // no cell colours: the share layer
  };
  var MISS_MIN = 10;                                  // the "fewer aircraft" view needs a usual count of 10 or more
  // SBAS areas flagged on most days in the first year (GAGAN 162 of 344 days, SouthPAN 229): most aircraft there don't
  // use the service, so their flags mark the 10 m measure as unreliable, not an outage. Listed apart from the rest.
  var ROUTINE_SBAS = { "GAGAN (India)": true, "SouthPAN (Australia/NZ)": true };
  function sbasSplit(runs) {
    var main = [], routine = {};
    (runs || []).forEach(function (s) {
      if (ROUTINE_SBAS[s.area]) routine[s.area] = (routine[s.area] || 0) + (s.end - s.start + 1); else main.push(s);
    });
    return { main: main, routine: routine };
  }
  function emeasure() { return state.measure === "acc" ? "acc" : "jam"; }    // events and the strip follow 93 m for chg
  var state = { day: null, measure: "jam", raw: false, ev: null, evShow: true, ntShow: false, nt: null, evAll: { anom: false, burst: false }, evFocus: null,
                iu: -1, iun: -1, playing: false, playEnd: -1, hotShow: true, hot: null, hotHr: null, hotFocus: null, hist: null, hour: -1, hourShown: -1, hourData: null, sel: null, selSum: null };
  var EV_ROWS = { anom: 15, burst: 10 };
  var TIER = { major: "Major", notable: "Notable", minor: "Minor" };
  // The map's hour (state.hour, -1 the whole day) is offered on every day. On days with an hour file (/data/hours/<day>.json,
  // tools/site_hours.py) the cells follow it: the day's cells are kept in dayCells/dayCellList while cells/cellList hold
  // one hour's; a cell-hour with fewer than HOUR_FLOOR aircraft is hatched, not coloured
  var hourIdx = null, hourCache = {}, dayCells = {}, dayCellList = [], HOUR_FLOOR = 5;
  var days = [], cells = {}, cellList = [], land = [], colors = {}, borders = [], places = [], areas = [];
  var layersOn = { borders: true, places: true, areas: false, thin: true, standing: true };
  // Standing interference (tools/standing.py, /data/standing.json): every judged day's list of areas about 300 km across
  // whose 30-day median severe-error share stays high; drawn as dashed outlines on the day shown
  var standingAll = null;
  function standingFor(day) { return standingAll && standingAll.days ? standingAll.days[day] || null : null; }
  // Thin coverage: the rule of tools/feeder_coverage.py (<day>.coverage.json), applied to the day's own cells, which all
  // have 3+ aircraft: an H3 res-2 area with fewer than THIN_MIN of its 49 res-4 cells covered is thin. Keep the two equal.
  // Not covered (coverage/2): fewer than NC_MIN of an area's cells had 5 or more aircraft, so the jamming-scale test
  // can't fire there (tools/feeder_coverage.py NC_HEXES, NC_AIRCRAFT). Keep equal too.
  var THIN_MIN = 10, NC_MIN = 3, thinPattern = null;
  var imagery = { on: false, want: false, key: null, layer: null };   // Esri World Imagery under the hexes (not remembered between visits)
  var BASE_MAX_ZOOM = 7, IMG_MAX_ZOOM = 10;                            // imagery is worth a closer look
  // Sentinel-1 radar imagery for the selected day (imagery.js); its tiles start at zoom 10 and are 10 m pixels
  var radar = { on: false, want: false, M: null }, RADAR_MAX_ZOOM = 13;
  function underImagery() { return imagery.on || radar.on; }
  try { var savedLayers = JSON.parse(localStorage.getItem("nf-map-layers") || "null"); if (savedLayers) layersOn = Object.assign(layersOn, savedLayers); } catch (e) { /* defaults */ }
  var mapEl = document.getElementById("map");
  if (!mapEl || !window.L || !window.h3) return;
  var swx = window.NFMapSwx && window.NFMapSwx.attach ? window.NFMapSwx : null;   // map-swx.js: modelled S4 sectors, ICAO advisory areas, the day-night line
  var hot = window.NFHot || null;                       // map-hot.js: the notable places (tools/hotspots.py)
  // With an hour chosen on a day with an hour file, the places are that hour's (/data/hotspots/hours/<day>.json,
  // state.hotHr: null not loaded, false none); otherwise the day's (state.hot).
  function hotFollows() { return state.hour >= 0 && !!(state.hotHr && state.hotHr.day === state.day && state.hotHr.hours); }
  function hotNow() {
    return hotFollows() ? { places: state.hotHr.hours[state.hour] || [], baseline_days: state.hotHr.baseline_days, hour: state.hour } : state.hot;
  }
  function hotAt(pt) { var f = state.hotShow && hot ? hotNow() : null; return f ? hot.at(hot.marks(f.places, cp), pt) : null; }
  var sxm = window.NFSondeSites || null;               // map-sondesites.js: weather balloon launch sites, scored (sonde-sites.json)
  function sxAt(pt) { return state.sxShow && state.sx && sxm ? sxm.at(sxm.marks(sxm.sites(state.sx), cp, map.getZoom()), pt) : null; }
  function swxTip(ev) {                                // these layers' rows for a point with no cell under it; none over the map's controls
    var t = ev.originalEvent && ev.originalEvent.target, ll = ev.latlng;
    var x = swx && !(t && t.closest && t.closest(".leaflet-control")) ? swx.lines(ll.lat, ll.lng) : [];
    return x.length ? [["", where(ll.lat, ll.lng)]].concat(x) : null;
  }

  function css(name) { return getComputedStyle(document.documentElement).getPropertyValue(name).trim(); }
  function readColors() {
    colors = { ocean: css("--map-ocean"), land: css("--map-land"), coast: css("--map-coast"), quiet: css("--map-quiet"),
               low: css("--map-low"), ramp: [css("--ramp-1"), css("--ramp-2"), css("--ramp-3"), css("--ramp-4")],
               focus: css("--fg"), event: css("--map-event"), ring: css("--map-ocean"), test: css("--ink-2"),
               border: css("--map-border"), label: css("--map-label"), halo: css("--map-halo"), area: css("--map-area"),
               spoof: css("--map-spoof"), cyg: css("--map-cyg"), nisar: css("--map-nisar"), s6: css("--map-s6"), swm: css("--map-swm"), smap: css("--map-smap"), c2: css("--map-c2"), s1: css("--map-s1"),
               ls4: css("--map-ls4"), roti: css("--map-roti"), sonde: css("--map-sonde"), thin: css("--map-thin"), notam: css("--map-notam"), standing: css("--map-standing") };
    mapEl.style.background = colors.ocean;
    thinPattern = null;                                // rebuilt in the new colour on the next draw
  }

  // value and class for a cell under the current measure; null = not drawn
  function evaluate(c) {
    var n, bad;
    if (state.measure === "spf") return null;          // the spoofing view draws regions, not GPS-error cells
    if (state.measure === "miss") {                  // today's aircraft against the hex's usual count
      var u = state.iun >= 0 ? c[state.iun] : null;
      if (u === null || u === undefined || u < MISS_MIN) return null;
      var drop = 100 * (1 - c[1] / u), bm = MEASURES.miss.breaks, km = 0;
      while (km < bm.length && drop >= bm[km]) km++;
      return { cls: km === 0 ? "quiet" : km - 1, share: drop, n: c[1], bad: c[2], usual: u, today: c[1] };
    }
    if (state.measure === "acc") { n = c[4]; bad = c[5]; }
    else { n = c[1]; bad = state.raw && state.measure === "jam" ? c[3] : c[2]; }
    if (n < 3) return null;
    if (n < 5) return { cls: "low", share: null, n: n, bad: bad };
    var share = 100 * Math.max(bad - 1, 0) / n;        // one bad aircraft never colours a hex (GPSJam's formula)
    var today = share, usual = null;
    if (state.measure === "chg") {
      usual = state.iu >= 0 ? c[state.iu] : null;
      if (usual === null || usual === undefined) return { cls: "low", share: null, n: n, bad: bad, nobase: true };
      share = today - usual;
    }
    var b = MEASURES[state.measure].breaks, k = 0;
    while (k < b.length && share >= b[k]) k++;
    return { cls: k === 0 ? "quiet" : k - 1, share: share, n: n, bad: bad, today: today, usual: usual };
  }

  var map = L.map(mapEl, { minZoom: 1, maxZoom: BASE_MAX_ZOOM, zoomSnap: 0.5, worldCopyJump: false,
                           maxBounds: [[-85, -200], [85, 200]], attributionControl: true });
  map.attributionControl.setPrefix(false);
  map.attributionControl.addAttribution('ADS-B: <a href="https://www.adsb.lol/">adsb.lol</a> contributors (ODbL 1.0) · Land: Natural Earth');

  // ---------- geometry in Web Mercator units (0..1), converted once; a redraw is then scale * x + offset
  function mercArr(pts) {                              // [[lat, lon], ...] -> Float64Array [x0, y0, x1, y1, ...]
    var out = new Float64Array(pts.length * 2);
    for (var i = 0; i < pts.length; i++) {
      var s = Math.sin(Math.max(-85.0511, Math.min(85.0511, pts[i][0])) * Math.PI / 180);
      out[2 * i] = (pts[i][1] + 180) / 360;
      out[2 * i + 1] = 0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI);
    }
    return out;
  }
  function mercBox(m) {
    var x0 = 1, y0 = 1, x1 = 0, y1 = 0;
    for (var i = 0; i < m.length; i += 2) {
      if (m[i] < x0) x0 = m[i]; if (m[i] > x1) x1 = m[i];
      if (m[i + 1] < y0) y0 = m[i + 1]; if (m[i + 1] > y1) y1 = m[i + 1];
    }
    return [x0, y0, x1, y1];
  }
  var vw = { k: 256, ox: 0, oy: 0, w: 0, h: 0 };     // the current view: container = k * merc + offset
  function setView(m) {
    var k = 256 * Math.pow(2, m.getZoom()), c = m.latLngToContainerPoint([0, 0]), sz = m.getSize();
    vw = { k: k, ox: c.x - 0.5 * k, oy: c.y - 0.5 * k, w: sz.x, h: sz.y };
  }
  function onScreen(bx) {
    return !(bx[0] * vw.k + vw.ox > vw.w + 40 || bx[2] * vw.k + vw.ox < -40 || bx[1] * vw.k + vw.oy > vw.h + 40 || bx[3] * vw.k + vw.oy < -40);
  }
  function trace(g, m, close) {
    var k = vw.k, ox = vw.ox, oy = vw.oy;
    g.moveTo(m[0] * k + ox, m[1] * k + oy);
    for (var i = 2; i < m.length; i += 2) g.lineTo(m[i] * k + ox, m[i + 1] * k + oy);
    if (close) g.closePath();
  }
  function cp(lat, lon) {                              // one container point in the current view
    var m = mercArr([[lat, lon]]);
    return { x: m[0] * vw.k + vw.ox, y: m[1] * vw.k + vw.oy };
  }

  var maskCanvas = null;
  function obstacleMask(obs) {                         // draws obs at half size with a 3 px margin; returns rect -> touches?
    if (!obs.polys.length && !obs.circles.length && !obs.lines.length) return function () { return false; };
    var W = Math.ceil(vw.w / 2), H = Math.ceil(vw.h / 2);
    if (W < 1 || H < 1) return function () { return false; };   // a map not laid out yet
    maskCanvas = maskCanvas || document.createElement("canvas");
    maskCanvas.width = W; maskCanvas.height = H;
    var mg = maskCanvas.getContext("2d", { willReadFrequently: true });
    mg.setTransform(0.5, 0, 0, 0.5, 0, 0); mg.strokeStyle = mg.fillStyle = "#000"; mg.lineWidth = 8; mg.lineJoin = "round";
    mg.beginPath();
    obs.polys.forEach(function (pm) { pm.forEach(function (loops) { loops.forEach(function (loop) { trace(mg, loop, true); }); }); });
    obs.lines.forEach(function (ln) { mg.moveTo(ln[0], ln[1]); mg.lineTo(ln[2], ln[3]); });
    mg.stroke();
    obs.circles.forEach(function (c) {
      mg.beginPath(); mg.arc(c[0], c[1], c[2], 0, 2 * Math.PI);
      if (c[3]) mg.fill(); mg.stroke();
    });
    var data = mg.getImageData(0, 0, W, H).data;
    return function (r) {
      var x0 = Math.max(0, Math.floor(r[0] / 2)), x1 = Math.min(W - 1, Math.ceil(r[2] / 2));
      var y0 = Math.max(0, Math.floor(r[1] / 2)), y1 = Math.min(H - 1, Math.ceil(r[3] / 2));
      for (var y = y0; y <= y1; y++) for (var x = x0; x <= x1; x++) if (data[(y * W + x) * 4 + 3]) return true;
      return false;
    };
  }

  var Canvas = L.Layer.extend({
    onAdd: function (m) {
      this._c = L.DomUtil.create("canvas", "nf-canvas leaflet-zoom-hide");
      m.getPanes().overlayPane.appendChild(this._c);
      m.on("moveend zoomend resize viewreset", this.redraw, this);
      this.redraw();
    },
    onRemove: function (m) { L.DomUtil.remove(this._c); m.off("moveend zoomend resize viewreset", this.redraw, this); },
    redraw: function () {                              // requests in one task become one draw
      if (this._queued) return;
      this._queued = true;
      var self = this;
      Promise.resolve().then(function () { self._queued = false; self._draw(); });
    },
    _draw: function () {
      if (!this._map) return;                          // data can arrive before the layer is on the map
      var m = this._map, size = m.getSize(), dpr = window.devicePixelRatio || 1, c = this._c;
      c.width = size.x * dpr; c.height = size.y * dpr; c.style.width = size.x + "px"; c.style.height = size.y + "px";
      L.DomUtil.setPosition(c, m.containerPointToLayerPoint([0, 0]));
      var g = c.getContext("2d"); g.setTransform(dpr, 0, 0, dpr, 0, 0);
      setView(m);
      if (!underImagery()) {                           // under satellite imagery the land fill would hide it
        g.fillStyle = colors.land; g.strokeStyle = colors.coast; g.lineWidth = 0.6;
        g.beginPath();
        land.forEach(function (ring) { if (onScreen(ring.mb)) trace(g, ring.m, true); });
        g.fill(); g.stroke();
      }
      if (swx) swx.under(g);
      // one choice per view: a resolution-4 hex is about 45 km across (0.00112 of the equator), wider in Mercator nearer
      // the poles; under 6 pixels at the view's centre, every hex is drawn as a rectangle
      var useRects = 0.00112 / Math.max(0.2, Math.cos(m.getCenter().lat * Math.PI / 180)) * vw.k < 6;
      var byCls = { low: [], quiet: [], 0: [], 1: [], 2: [], 3: [] };
      var under = [];                                  // hour replay: cell-hours under the aircraft floor
      cellList.forEach(function (cl) {
        if (!onScreen(cl.s.mb)) return;
        if (cellHour() >= 0 && cl.d[1] < HOUR_FLOOR) { under.push(cl); return; }
        var e = evaluate(cl.d); if (!e) return;
        byCls[e.cls].push(cl);
      });
      drawCells(g, byCls, useRects);
      if (under.length) drawUnder(g, under);
      if (layersOn.thin && state.thin && state.measure !== "spf") drawThin(g, m.getZoom());
      if (layersOn.standing && state.measure !== "spf") drawStanding(g);
      if (state.focus && cells[state.focus]) {
        g.strokeStyle = colors.focus; g.lineWidth = 2; g.beginPath();
        trace(g, cells[state.focus].s.m, true); g.stroke();
      }
      var labels = [], obs = { polys: [], circles: [], lines: [] };   // obs: outlines and marks that labels must not touch
      if (layersOn.borders && borders.length) {
        g.save(); g.lineWidth = 0.9; g.strokeStyle = colors.border;
        [0, 1].forEach(function (cls) {
          g.setLineDash(cls ? [3, 3] : []); g.beginPath();
          borders.forEach(function (l) { if (l.cls === cls && onScreen(l.mb)) trace(g, l.m, false); });
          g.stroke();
        });
        g.restore();
      }
      var inView = function (q) { return q.x > -20 && q.x < vw.w + 20 && q.y > -20 && q.y < vw.h + 20; };
      if (layersOn.areas && areas.length) {
        g.save(); g.setLineDash([2, 4]); g.strokeStyle = colors.area; g.lineWidth = 1.3;
        areas.forEach(function (a) {
          var p0 = cp(a[2], a[3]), p1 = cp(a[1], a[4]);
          g.strokeRect(p0.x, p0.y, p1.x - p0.x, p1.y - p0.y);
          labels.push({ text: a[0], x: p0.x + 4, y: p0.y + 13, kind: "area" });
        });
        g.restore();
      }
      if (layersOn.places && places.length) {
        var z = m.getZoom(), maxRank = z < 2 ? 0 : z < 3 ? 1 : z < 4 ? 2 : z < 5 ? 3 : z < 6 ? 4 : 7;
        places.forEach(function (p) {
          if (p[3] > maxRank && !(p[4] && z >= 3.5)) return;
          var q = cp(p[1], p[2]);
          if (!inView(q)) return;
          labels.push({ text: p[0], x: q.x + 5, y: q.y + 4, dot: q, at: { x: q.x, y: q.y, off: 5 }, cap: !!p[4], kind: "place" });
        });
      }
      if (swx) swx.over(g, labels, obs);
      if (state.smapShow && state.smap) {                           // SMAP: busy regions (faint) and stand-out emitter cells
        g.save(); g.fillStyle = colors.smap; g.strokeStyle = colors.smap;
        g.globalAlpha = 0.12; g.beginPath();                        // one path: no seams between neighbouring regions
        (state.smap.busy || []).forEach(function (c) {
          var sh = shapeOf(c[0]);
          if (!sh.wrap && onScreen(sh.mb)) trace(g, sh.m, true);
        });
        g.fill();
        (state.smap.sources || []).forEach(function (c) {
          var sh = shapeOf(c[0]);
          if (sh.wrap || !onScreen(sh.mb)) return;
          g.globalAlpha = 0.45; g.beginPath(); trace(g, sh.m, true); g.fill();
          g.globalAlpha = 1; g.lineWidth = 1.4; g.stroke();
        });
        g.restore();
      }
      if (state.s1Show && state.s1 && state.s1.cells) {             // Sentinel-1: share of passes with C-band RFI (H3 res 3)
        g.save(); g.fillStyle = colors.s1;
        var sl = [[], [], []];
        state.s1.cells.forEach(function (c) {                        // three levels: a quarter, half, three quarters of passes
          var sh = shapeOf(c[0]);
          if (sh.wrap || !onScreen(sh.mb)) return;
          sl[c[1] >= 0.75 ? 2 : c[1] >= 0.5 ? 1 : 0].push(sh);
        });
        for (var sk = 0; sk < 3; sk++) {                             // stacked, as Sentinel-6: no seams between cells
          g.globalAlpha = 0.13; g.beginPath();
          for (var sj = sk; sj < 3; sj++) sl[sj].forEach(function (sh) { trace(g, sh.m, true); });
          g.fill();
        }
        g.restore();
      }
      if (state.c2Show && state.c2 && state.c2.cells) {             // COSMIC-2: raised RFI-index regions (H3 res 2)
        g.save(); g.strokeStyle = colors.c2; g.fillStyle = colors.c2;
        var c0 = state.c2.threshold || 0.23, cl = [[], [], [], [], []], cstrong = [];
        state.c2.cells.forEach(function (c) {                        // shade by score in five levels, as Sentinel-6
          var sh = shapeOf(c[0]);
          if (sh.wrap || !onScreen(sh.mb)) return;
          var a = Math.max(0, Math.min(0.999, (c[1] - c0) / (0.45 - c0)));
          cl[Math.floor(a * 5)].push(sh);
          if (c[1] >= 0.35) cstrong.push(sh);
        });
        for (var ck = 0; ck < 5; ck++) {
          g.globalAlpha = ck ? 0.09 : 0.06; g.beginPath();
          for (var cj = ck; cj < 5; cj++) cl[cj].forEach(function (sh) { trace(g, sh.m, true); });
          g.fill();
        }
        g.globalAlpha = 0.9; g.lineWidth = 1.2;
        cstrong.forEach(function (sh) { g.beginPath(); trace(g, sh.m, true); g.stroke(); });
        g.restore();
      }
      if (state.lsShow && state.ls && state.ls.cells) {             // limb S4 (COSMIC-2 radio occultation), H3 res 1
        g.save(); g.strokeStyle = colors.ls4; g.fillStyle = colors.ls4;
        var lsl = [[], [], [], [], [], []], lsr = [];
        state.ls.cells.forEach(function (c) {                        // [cell, p95, hour, lst, rfi, ...]: the cell's highest hour
          var sh = shapeOf(c[0]);
          if (sh.wrap || !onScreen(sh.mb)) return;
          lsl[lsLevel(c[1])].push(sh);
          if (c[4] != null && c[4] > 0.5) lsr.push(sh);
        });
        for (var lk = 0; lk < 6; lk++) {                             // stacked like Sentinel-6: no seams between levels
          g.globalAlpha = lk ? 0.11 : 0.05; g.beginPath();
          for (var lj = lk; lj < 6; lj++) lsl[lj].forEach(function (sh) { trace(g, sh.m, true); });
          g.fill();
        }
        g.globalAlpha = 0.85; g.lineWidth = 1.1; g.setLineDash([3, 3]);   // most values RFI-flagged: may be interference
        lsr.forEach(function (sh) { g.beginPath(); trace(g, sh.m, true); g.stroke(); });
        g.restore();
      }
      if (state.rnShow && state.rn && state.rn.cells) {             // 1 Hz ROTI now (DLR IMPC): 2-degree cells seen by two stations
        g.save(); g.fillStyle = colors.roti; g.strokeStyle = colors.roti; g.lineWidth = 0.6;
        var rnh = (state.rn.cell_deg || 2) / 2;
        state.rn.cells.forEach(function (c) {                        // [lat, lon (the cell's centre), stations, roti]
          var a = cp(Math.min(85, c[0] + rnh), c[1] - rnh), b = cp(Math.max(-85, c[0] - rnh), c[1] + rnh);
          if (b.x < -40 || a.x > vw.w + 40 || b.y < -40 || a.y > vw.h + 40) return;
          g.globalAlpha = 0.1 + 0.14 * rnLevel(c[3]); g.fillRect(a.x, a.y, b.x - a.x, b.y - a.y);
          g.globalAlpha = 0.5; g.strokeRect(a.x, a.y, b.x - a.x, b.y - a.y);
        });
        g.restore();
      }
      if (state.rtShow && state.rt && state.rt.stations) {          // ground ROTI at IGS stations
        g.save(); g.strokeStyle = colors.roti; g.fillStyle = colors.roti;
        state.rt.stations.forEach(function (st) {
          var pk = rotiVal(st); if (!pk) return;
          var q = cp(st.lat, st.lon), top = cp(st.lat + 550 / 111.32, st.lon), lv = rotiLevel(pk.v);
          if (!inView(q)) return;
          g.globalAlpha = 0.5; g.lineWidth = 1; g.setLineDash([2, 3]);   // where its 30-degree pierce points fall
          g.beginPath(); g.arc(q.x, q.y, Math.abs(q.y - top.y), 0, 2 * Math.PI); g.stroke(); g.setLineDash([]);
          g.globalAlpha = 1; g.beginPath(); g.arc(q.x, q.y, 3.5 + lv * 1.3, 0, 2 * Math.PI);
          g.fillStyle = colors.halo; g.fill(); g.fillStyle = colors.roti;
          g.globalAlpha = 0.25 + 0.15 * lv; g.fill(); g.globalAlpha = 1; g.lineWidth = 1.8; g.stroke();
          if (state.rtFocus === st.id) { g.strokeStyle = colors.focus; g.lineWidth = 2; g.beginPath(); g.arc(q.x, q.y, 9 + lv * 1.3, 0, 2 * Math.PI); g.stroke(); g.strokeStyle = colors.roti; }
          labels.push({ text: pk.v.toFixed(2), x: q.x + 7 + lv * 1.3, y: q.y + 4, kind: "area" });
        });
        g.restore();
      }
      if (state.sxShow && state.sx && sxm)                          // weather balloon launch sites, sized by value
        sxm.draw(g, sxm.marks(sxm.sites(state.sx), cp, map.getZoom()), { color: colors.sonde, halo: colors.halo, focusColor: colors.focus, focus: state.sxFocus,
                                                         inView: function (m) { return inView(m); } });
      if (state.sdShow && state.sd && state.sd.flights) {           // weather balloons (radiosondes, SondeHub)
        g.save(); g.strokeStyle = colors.sonde; g.fillStyle = colors.sonde;
        sondeMarks().forEach(function (m) {
          var q = cp(m.lat, m.lon);
          if (!inView(q)) return;
          var foc = state.sdFocus === m.key;
          if (m.kind === "launch") {                                 // a launch site: a small ring, filled grey when every flight was clean
            g.globalAlpha = 1; g.lineWidth = 1.4; g.beginPath(); g.arc(q.x, q.y, 4, 0, 2 * Math.PI);
            g.fillStyle = colors.halo; g.fill(); g.fillStyle = colors.sonde; g.stroke();
          } else if (m.kind === "loss") {                            // where the fix was lost: a filled dot with its altitude
            g.globalAlpha = 0.85; g.beginPath(); g.arc(q.x, q.y, 5, 0, 2 * Math.PI); g.fill();
            labels.push({ text: (m.f.fix_loss[0].onset_alt_m / 1000).toFixed(0) + " km", x: q.x + 8, y: q.y + 4, kind: "area" });
          } else if (m.kind === "spoof") {                           // a spoofed-to point: a diamond, joined to where the sonde was
            if (m.before) {
              var b = cp(m.before[0], m.before[1]);
              g.globalAlpha = 0.7; g.lineWidth = 1.2; g.setLineDash([4, 3]);
              g.beginPath(); g.moveTo(b.x, b.y); g.lineTo(q.x, q.y); g.stroke(); g.setLineDash([]);
            }
            g.globalAlpha = 1; g.lineWidth = 1.6; g.beginPath();
            g.moveTo(q.x, q.y - 6); g.lineTo(q.x + 6, q.y); g.lineTo(q.x, q.y + 6); g.lineTo(q.x - 6, q.y); g.closePath();
            g.fillStyle = colors.halo; g.fill(); g.fillStyle = colors.sonde; g.globalAlpha = m.p.moving ? 0 : 0.55; g.fill(); g.globalAlpha = 1; g.stroke();
            if (m.p.adsb && m.p.adsb.matched) { g.lineWidth = 1.2; g.beginPath(); g.arc(q.x, q.y, 9, 0, 2 * Math.PI); g.stroke(); }
          }
          if (foc) { g.strokeStyle = colors.focus; g.lineWidth = 2; g.beginPath(); g.arc(q.x, q.y, 11, 0, 2 * Math.PI); g.stroke(); g.strokeStyle = colors.sonde; }
        });
        g.restore();
      }
      if (state.s6Show && state.s6 && state.s6.cells) {             // Sentinel-6: raised receiver-drop regions (H3 res 2)
        g.save(); g.strokeStyle = colors.s6; g.fillStyle = colors.s6;
        var t0 = state.s6.threshold || 0.24, lv = [[], [], [], [], []], strong = [];
        state.s6.cells.forEach(function (c) {                        // shade by score in five levels
          var sh = shapeOf(c[0]);
          if (sh.wrap || !onScreen(sh.mb)) return;
          var a = Math.max(0, Math.min(0.999, (c[1] - t0) / (0.6 - t0)));
          lv[Math.floor(a * 5)].push(sh);
          if (c[1] >= 0.4) strong.push(sh);
        });
        for (var k = 0; k < 5; k++) {                               // stacked: layer k covers every cell at level k or above,
          g.globalAlpha = k ? 0.09 : 0.06; g.beginPath();            // so shared edges sit inside the lower layers (no seams)
          for (var j = k; j < 5; j++) lv[j].forEach(function (sh) { trace(g, sh.m, true); });
          g.fill();
        }
        g.globalAlpha = 0.9; g.lineWidth = 1.2;
        strong.forEach(function (sh) { g.beginPath(); trace(g, sh.m, true); g.stroke(); });
        g.restore();
      }
      if (state.swmShow && state.swm && state.swm.cells) {          // Swarm: 8-day mean drop (H3 res 2): raised, can't tell, strong
        g.save(); g.strokeStyle = colors.swm;
        var wk = { 1: [], 2: [], 3: [] };
        state.swm.cells.forEach(function (c) {
          var sh = shapeOf(c[0]);
          if (!sh.wrap && onScreen(sh.mb)) wk[c[2]].push(sh);
        });
        var fillAll = function (list, style, alpha) {
          g.fillStyle = style; g.globalAlpha = alpha; g.beginPath();
          list.forEach(function (sh) { trace(g, sh.m, true); });
          g.fill();
        };
        fillAll(wk[2], swarmHatch(g), 0.55);
        fillAll(wk[1].concat(wk[3]), colors.swm, 0.2);
        fillAll(wk[3], colors.swm, 0.2);
        g.globalAlpha = 0.8; g.lineWidth = 0.8;
        wk[1].concat(wk[3]).forEach(function (sh) { g.beginPath(); trace(g, sh.m, true); g.stroke(); });
        g.restore();
      }
      if (state.cygShow && state.cyg && state.cyg.cells) {          // CYGNSS: raised noise-floor cells (H3 res 3)
        g.save(); g.strokeStyle = colors.cyg; g.fillStyle = colors.cyg;
        state.cyg.cells.forEach(function (c) {
          var sh = shapeOf(c[0]);
          if (sh.wrap || !onScreen(sh.mb)) return;
          g.globalAlpha = c[1] >= 2 ? 0.35 : 0.18; g.beginPath(); trace(g, sh.m, true); g.fill();
          g.globalAlpha = 0.9; g.lineWidth = c[1] >= 2 ? 1.6 : 0.8; g.stroke();
        });
        g.restore();
      }
      if (state.spoofShow && state.spoof) {                           // spoofing: where spoofed aircraft really were
        g.save(); g.strokeStyle = colors.spoof; g.fillStyle = colors.spoof;
        (state.spoof.cells || []).forEach(function (c) {
          var sh = shapeOf(c[0]);
          if (sh.wrap || !onScreen(sh.mb)) return;
          g.globalAlpha = Math.min(0.55, 0.15 + 0.08 * c[1]); g.beginPath(); trace(g, sh.m, true); g.fill();
          g.globalAlpha = 1; g.lineWidth = 1.2; g.stroke();
        });
        var T = state.spoof.targets;                                 // every place receivers were told they were (from Nov 2026)
        if (T) {
          g.globalAlpha = 0.6; g.lineWidth = 1; g.setLineDash([3, 4]);   // false position -> where most of its aircraft really were
          T.forEach(function (t) {
            if (t[2] < SPOOF_LINK_MIN || !t[9] || !t[9].length) return;
            var c = h3.cellToLatLng(t[9][0][0]), a = cp(t[0], t[1]), b = cp(c[0], c[1]);
            if (Math.abs(a.x - b.x) + Math.abs(a.y - b.y) < 14) return;
            g.beginPath(); g.moveTo(b.x, b.y); g.lineTo(a.x, a.y); g.stroke(); obs.lines.push([b.x, b.y, a.x, a.y]);
          });
          g.setLineDash([]);
          T.forEach(function (t, i) {
            var q = cp(t[0], t[1]), r = Math.min(10, 2.5 + 1.5 * Math.sqrt(t[2]));
            g.globalAlpha = t[2] >= 2 ? 1 : 0.55; g.lineWidth = t[2] >= SPOOF_LINK_MIN ? 2 : 1.2;
            g.beginPath(); g.moveTo(q.x - r, q.y - r); g.lineTo(q.x + r, q.y + r); g.moveTo(q.x + r, q.y - r); g.lineTo(q.x - r, q.y + r); g.stroke();
            obs.circles.push([q.x, q.y, r, true]);
            if (state.spoofFocus === i) { g.save(); g.globalAlpha = 1; g.strokeStyle = colors.focus; g.lineWidth = 2; g.beginPath(); g.arc(q.x, q.y, r + 4, 0, 2 * Math.PI); g.stroke(); g.restore(); }
          });
          var ft = state.spoofFocus !== null && state.spoofFocus !== undefined ? T[state.spoofFocus] : null;
          if (ft && ft[9] && ft[9].length) {                         // the chosen place: bold lines to every region its aircraft were in
            var fq = cp(ft[0], ft[1]);
            g.save(); g.globalAlpha = 1; g.strokeStyle = colors.focus; g.lineWidth = 2.4; g.setLineDash([7, 4]);
            ft[9].forEach(function (v) {
              var c = h3.cellToLatLng(v[0]), b = cp(c[0], c[1]);
              g.beginPath(); g.moveTo(fq.x, fq.y); g.lineTo(b.x, b.y); g.stroke(); obs.lines.push([fq.x, fq.y, b.x, b.y]);
              g.setLineDash([]); g.beginPath(); g.arc(b.x, b.y, 4, 0, 2 * Math.PI); g.fillStyle = colors.focus; g.fill(); g.setLineDash([7, 4]);
              obs.circles.push([b.x, b.y, 4, true]);
              labels.unshift({ text: "Really here" + (v[2] ? ": near " + v[2] : ""), x: b.x + 9, y: b.y + 4, at: { x: b.x, y: b.y, off: 9 }, kind: "spoof" });
            });
            g.restore();
            labels.unshift({ text: "Shown " + (ft[7] ? "near " + ft[7] : "at " + ll2(ft[0], ft[1])), x: fq.x + 16, y: fq.y + 4, at: { x: fq.x, y: fq.y, off: 16 }, kind: "spoof" });
          }
        } else {
          g.globalAlpha = 1; g.lineWidth = 2;                       // older days: the top 10 places only
          (state.spoof.spoofed_to_top || []).forEach(function (p) {
            var q = cp(p.lat, p.lon), r = 6;
            g.beginPath(); g.moveTo(q.x - r, q.y - r); g.lineTo(q.x + r, q.y + r); g.moveTo(q.x + r, q.y - r); g.lineTo(q.x - r, q.y + r); g.stroke();
          });
        }
        g.restore();
      }
      var spRows = state.spsShow ? spsRows() : null;
      if (spRows) {                                                  // spoofed share of aircraft-hours, H3 res-2 regions
        g.save(); g.strokeStyle = colors.spoof; g.fillStyle = colors.spoof;
        var lv2 = spsLevels(), aboveSh = [];
        spRows.forEach(function (c) {
          var sh = shapeOf(c[0]);
          if (sh.wrap || !onScreen(sh.mb)) return;
          if (lv2 && lv2[c[0]] && lv2[c[0]][1] === "above") aboveSh.push(sh);
          var k = spsClass(c[2] / c[1]);
          if (k < 0) { g.globalAlpha = 0.3; g.lineWidth = 0.5; g.beginPath(); trace(g, sh.m, true); g.stroke(); return; }
          g.globalAlpha = SPS_ALPHA[k]; g.beginPath(); trace(g, sh.m, true); g.fill();
          g.globalAlpha = 0.9; g.lineWidth = k >= 2 ? 1.6 : 1; g.stroke();
        });
        if (aboveSh.length) {                                        // above the region's own usual level: bold dashed outline
          g.globalAlpha = 1; g.strokeStyle = colors.focus; g.lineWidth = 2.2; g.setLineDash([6, 3]);
          aboveSh.forEach(function (sh) { g.beginPath(); trace(g, sh.m, true); g.stroke(); });
          g.setLineDash([]); g.strokeStyle = colors.spoof;
        }
        if (state.spsFocus && state.sps.targets) {                   // a chosen region: lines to where its aircraft were shown
          var fsh = shapeOf(state.spsFocus), fc = h3.cellToLatLng(state.spsFocus), a0 = cp(fc[0], fc[1]);
          var to = sentFrom(state.spsFocus).slice(0, SENT_DRAW);
          g.globalAlpha = 1; g.strokeStyle = colors.focus; g.lineWidth = 2.6; g.beginPath(); trace(g, fsh.m, true); g.stroke();
          g.strokeStyle = colors.spoof; g.lineWidth = 1.6; g.setLineDash([5, 4]);
          to.forEach(function (s) { var t = state.sps.targets[s[0]], b = cp(t[0], t[1]); g.beginPath(); g.moveTo(a0.x, a0.y); g.lineTo(b.x, b.y); g.stroke(); obs.lines.push([a0.x, a0.y, b.x, b.y]); });
          g.setLineDash([]); g.lineWidth = 2.2;
          to.forEach(function (s, k) {
            var t = state.sps.targets[s[0]], q = cp(t[0], t[1]), r = 5.5;
            g.beginPath(); g.moveTo(q.x - r, q.y - r); g.lineTo(q.x + r, q.y + r); g.moveTo(q.x + r, q.y - r); g.lineTo(q.x - r, q.y + r); g.stroke();
            obs.circles.push([q.x, q.y, r, true]);
            if (k < SENT_LABELS) labels.unshift({ text: "Shown " + (t[7] ? "near " + t[7] : "at " + ll2(t[0], t[1])), x: q.x + 12, y: q.y + 4, at: { x: q.x, y: q.y, off: 12 }, kind: "spoof" });
          });
        }
        g.restore();
      }
      if (state.nisShow && state.nis) {                              // NISAR: repeat L-band emitter sites (leads)
        g.save(); g.strokeStyle = colors.nisar; g.fillStyle = colors.nisar;
        g.setLineDash([4, 4]); g.lineWidth = 1; g.globalAlpha = 0.75;   // where the layer looks: absence elsewhere means nothing
        (state.nis.areas || []).forEach(function (a) {
          if (!a.bbox) return;
          var p0 = cp(a.bbox[3], a.bbox[0]), p1 = cp(a.bbox[1], a.bbox[2]);
          g.strokeRect(p0.x, p0.y, p1.x - p0.x, p1.y - p0.y);
          labels.push({ text: "NISAR coverage: " + a.name, x: p0.x + 4, y: p1.y - 5, kind: "area" });
        });
        g.setLineDash([]);
        nisVisible().forEach(function (v) {
          var q = cp(v.s.lat, v.s.lon), top = cp(v.s.lat + Math.max(v.s.spread_km || 0, NIS_MIN_RING_KM) / 111.32, v.s.lon);
          var r = Math.max(Math.abs(q.y - top.y), 6);
          g.globalAlpha = 0.10; g.beginPath(); g.arc(q.x, q.y, r, 0, 2 * Math.PI); g.fill();        // position spread
          g.globalAlpha = 0.55; g.lineWidth = 1; g.stroke();
          g.globalAlpha = 1; g.lineWidth = 2; g.beginPath(); g.arc(q.x, q.y, 4.5, 0, 2 * Math.PI);
          if (v.l2) g.fill();                                       // filled: seen in the slice containing GPS L2
          else { g.fillStyle = colors.halo; g.fill(); g.fillStyle = colors.nisar; }
          g.stroke();
          if (state.nisFocus === v.s.id) { g.strokeStyle = colors.focus; g.lineWidth = 2; g.beginPath(); g.arc(q.x, q.y, 8, 0, 2 * Math.PI); g.stroke(); g.strokeStyle = colors.nisar; }
        });
        g.restore();
      }
      if (state.evShow && state.ev && state.ev.tests) {
        g.save(); g.setLineDash([6, 5]); g.strokeStyle = colors.test; g.lineWidth = 1.5;
        state.ev.tests.forEach(function (t) {
          var nm = t.radii_nm.FL250 || Math.max.apply(null, Object.keys(t.radii_nm).map(function (k) { return t.radii_nm[k]; }).concat([0]));
          var ctr = cp(t.centre[0], t.centre[1]), top = cp(t.centre[0] + nm * 1.852 / 111.32, t.centre[1]);
          g.beginPath(); g.arc(ctr.x, ctr.y, Math.abs(ctr.y - top.y), 0, 2 * Math.PI); g.stroke(); obs.circles.push([ctr.x, ctr.y, Math.abs(ctr.y - top.y), false]);
        });
        g.restore();
      }
      if (state.ntShow) {
        g.save(); g.setLineDash([2, 4]); g.strokeStyle = colors.notam; g.lineWidth = 1.5;
        ntCircles().forEach(function (r) {
          var ctr = cp(r.lat, r.lon), top = cp(r.lat + r.radius_nm * 1.852 / 111.32, r.lon);
          g.beginPath(); g.arc(ctr.x, ctr.y, Math.max(3, Math.abs(ctr.y - top.y)), 0, 2 * Math.PI); g.stroke(); obs.circles.push([ctr.x, ctr.y, Math.max(3, Math.abs(ctr.y - top.y)), false]);
        });
        g.restore();
      }
      if (state.evShow && state.ev) {
        var rows = evRows();
        var outline = function (e) {
          if (!e.polyM) e.polyM = poly(e).map(function (loops) { return loops.map(mercArr); });
          g.beginPath();
          e.polyM.forEach(function (loops) { loops.forEach(function (loop) { trace(g, loop, true); }); });
          g.stroke(); obs.polys.push(e.polyM);
        };
        g.strokeStyle = colors.event; g.lineWidth = 2;
        rows.anom.forEach(function (e) { if (e !== state.evFocus) outline(e); });
        rows.burst.forEach(function (e) {
          if (e === state.evFocus) return;
          var q = cp(e.lat, e.lon);
          g.beginPath(); g.arc(q.x, q.y, 5, 0, 2 * Math.PI); g.fillStyle = colors.event; g.fill();
          g.lineWidth = 2; g.strokeStyle = colors.ring; g.stroke(); g.strokeStyle = colors.event; obs.circles.push([q.x, q.y, 6, true]);
        });
        if (state.evFocus) {
          g.strokeStyle = colors.focus; g.lineWidth = 3;
          if (state.evFocus.t0) {
            var q = cp(state.evFocus.lat, state.evFocus.lon);
            g.beginPath(); g.arc(q.x, q.y, 7, 0, 2 * Math.PI); g.fillStyle = colors.event; g.fill(); g.stroke(); obs.circles.push([q.x, q.y, 8, true]);
          } else outline(state.evFocus);
        }
      }
      var hotF = state.hotShow && hot ? hotNow() : null, hotMarks = hotF ? hot.marks(hotF.places, cp) : [];   // notable places: drawn last, on top
      hotMarks.forEach(function (mk) { obs.circles.push([mk.x, mk.y, mk.r + 2, true]); });
      // labels last, with a halo, skipping any that would overlap one already drawn or touch an outline or mark (obs);
      // a label with a mark (at) tries right, left, below and above it, and is left out if all four touch
      if (labels.length) {
        var taken = [], font = 'system-ui, -apple-system, "Segoe UI", Roboto, sans-serif', hit = obstacleMask(obs);
        g.save(); g.lineJoin = "round"; g.textBaseline = "alphabetic";
        labels.forEach(function (l) {
          g.font = (l.kind === "area" ? "italic 11px " : l.kind === "spoof" ? "600 11.5px " : l.cap ? "600 11.5px " : "11px ") + font;
          var w = g.measureText(l.text).width, r = [l.x - 2, l.y - 11, l.x + w + 2, l.y + 3];
          var clash = function (r) { return hit(r) || taken.some(function (t) { return r[0] < t[2] && r[2] > t[0] && r[1] < t[3] && r[3] > t[1]; }); };
          if (clash(r)) {
            if (!l.at) return;
            var a = l.at, alt = [[a.x - a.off - w, a.y + 4], [a.x - w / 2, a.y + a.off + 11], [a.x - w / 2, a.y - a.off - 3]], k2;
            for (k2 = 0; k2 < alt.length; k2++) {
              r = [alt[k2][0] - 2, alt[k2][1] - 11, alt[k2][0] + w + 2, alt[k2][1] + 3];
              if (!clash(r)) { l.x = alt[k2][0]; l.y = alt[k2][1]; break; }
            }
            if (k2 === alt.length) return;
          }
          taken.push(r);
          if (l.dot) {
            g.fillStyle = colors.label;
            if (l.cap) g.fillRect(l.dot.x - 2.5, l.dot.y - 2.5, 5, 5);
            else { g.beginPath(); g.arc(l.dot.x, l.dot.y, 2, 0, 2 * Math.PI); g.fill(); }
          }
          g.strokeStyle = colors.halo; g.lineWidth = 3; g.strokeText(l.text, l.x, l.y);
          g.fillStyle = l.kind === "area" ? colors.area : l.kind === "spoof" ? colors.spoof : colors.label; g.fillText(l.text, l.x, l.y);
        });
        g.restore();
      }
      if (hotMarks.length) hot.draw(g, hotMarks, { fill: colors.focus, text: colors.ring, halo: colors.halo, focus: state.hotFocus });
    }
  });
  function drawCells(g, byCls, useRects) {
    [["low", colors.low], ["quiet", colors.quiet], [0, colors.ramp[0]], [1, colors.ramp[1]], [2, colors.ramp[2]], [3, colors.ramp[3]]]
      .forEach(function (pair) {
        g.fillStyle = pair[1]; g.beginPath();
        // over imagery: quiet and low-coverage hexes faint, the interference classes still strong
        g.globalAlpha = !underImagery() ? 1 : pair[0] === "low" || pair[0] === "quiet" ? 0.22 : 0.72;
        var small = [];
        byCls[pair[0]].forEach(function (cl) {
          if (useRects) small.push(cl);              // hexes a few pixels across: rectangles look the same
          else trace(g, cl.s.m, true);
        });
        g.fill();
        small.forEach(function (cl) {                // filling thousands of tiny polygons is slow; rectangles aren't
          var bx = cl.s.mb, x0 = Math.floor(bx[0] * vw.k + vw.ox), y0 = Math.floor(bx[1] * vw.k + vw.oy);
          g.fillRect(x0, y0, Math.max(1, Math.ceil(bx[2] * vw.k + vw.ox) - x0), Math.max(1, Math.ceil(bx[3] * vw.k + vw.oy) - y0));   // whole pixels: no seams
        });
      });
    g.globalAlpha = 1;
  }
  function hatch(g) {                                  // one pattern, anchored to the canvas: no seams
    if (!thinPattern) {
      var pc = document.createElement("canvas"); pc.width = pc.height = 8;
      var pg = pc.getContext("2d"); pg.strokeStyle = colors.thin; pg.lineWidth = 1;
      pg.beginPath(); pg.moveTo(0, 8); pg.lineTo(8, 0); pg.moveTo(-2, 2); pg.lineTo(2, -2); pg.moveTo(6, 10); pg.lineTo(10, 6); pg.stroke();
      thinPattern = g.createPattern(pc, "repeat");
    }
    return thinPattern;
  }
  var swarmPattern = null, swarmInk = "";
  function swarmHatch(g) {                             // the Swarm layer's "can't be judged", leaning the other way from thin coverage
    if (!swarmPattern || swarmInk !== colors.swm) {
      var pc = document.createElement("canvas"); pc.width = pc.height = 8;
      var pg = pc.getContext("2d"); pg.strokeStyle = swarmInk = colors.swm; pg.lineWidth = 1;
      pg.beginPath(); pg.moveTo(0, 0); pg.lineTo(8, 8); pg.moveTo(-2, 6); pg.lineTo(2, 10); pg.moveTo(6, -2); pg.lineTo(10, 2); pg.stroke();
      swarmPattern = g.createPattern(pc, "repeat");
    }
    return swarmPattern;
  }
  function drawUnder(g, list) {                       // hour replay: under the floor, hatched and outlined, never coloured
    g.save(); g.fillStyle = hatch(g); g.strokeStyle = colors.thin; g.lineWidth = 0.6; g.globalAlpha = 0.85; g.beginPath();
    list.forEach(function (cl) { trace(g, cl.s.m, true); });
    g.fill(); g.stroke(); g.restore();
  }
  function drawThin(g, zoom) {                         // thin coverage: diagonal hatching over the area
    g.save(); g.fillStyle = hatch(g); g.globalAlpha = zoom < 3.5 ? 0.16 : 0.28; g.beginPath();   // lighter still: a caveat, not data
    Object.keys(state.thin).forEach(function (r) {
      var sh = shapeOf(r);
      if (!sh.wrap && onScreen(sh.mb)) trace(g, sh.m, true);
    });
    g.fill(); g.restore();
  }
  function drawStanding(g) {                          // standing interference: dashed outlines of the areas listed that day
    var sd = standingFor(state.day);
    if (!sd) return;
    g.save(); g.setLineDash([6, 4]); g.strokeStyle = colors.standing; g.lineWidth = 1.8; g.beginPath();
    Object.keys(sd).forEach(function (r) {
      var sh = shapeOf(r);
      if (!sh.wrap && onScreen(sh.mb)) trace(g, sh.m, true);
    });
    g.stroke(); g.restore();
  }
  var layer = new Canvas();

  // ---------- export the current view (map-export.js)
  function exportRows() {
    var X = window.NFExport, b = map.getBounds(), rows = [];
    cellList.forEach(function (cl) {
      var ll = h3.cellToLatLng(cl.h);
      if (!b.contains(ll)) return;
      var r = X.row(state.measure, cl.h, ll, evaluate(cl.d));
      if (r) rows.push(r);
    });
    return rows.sort(function (p, q) { return p.h3 < q.h3 ? -1 : p.h3 > q.h3 ? 1 : 0; });
  }
  function exportMeta() {
    var raw = state.measure === "jam" && state.raw;
    return { day: state.day, measure: state.measure,
             label: MEASURES[state.measure].label + (raw ? ", counting aircraft still degraded from earlier" : "") +
                    (cellHour() >= 0 ? ", hour containing " + pad(cellHour()) + ":00–" + pad(cellHour()) + ":59 UTC" : ""),
             note: state.measure === "miss"
               ? "Not an alert. Only cells with a usual count of " + MISS_MIN + " or more aircraft. Weekends, holidays, airspace closures and receiver outages also lower counts."
               : "A lower bound, not an alert: cells with fewer than 5 aircraft are left out, and aircraft that stop sending a position are not counted." };
  }
  function exportPicture(meta) {
    var m = map, size = m.getSize(), shown = { low: [], quiet: [], 0: [], 1: [], 2: [], 3: [] };
    var thin = layersOn.thin && state.thin;
    var items = [["quiet", MEASURES[state.measure].classes[0]]]
      .concat(MEASURES[state.measure].classes.slice(1).map(function (t, i) { return [i, t]; }))
      .map(function (it) { return { colour: it[0] === "quiet" ? colors.quiet : colors.ramp[it[0]], text: it[1] }; });
    if (thin) items.push({ colour: colors.land, text: "Thin coverage (few aircraft heard)", pattern: function (g) { thinPattern = null; var p = hatch(g); thinPattern = null; return p; } });
    return window.NFExport.picture({
      width: size.x, height: size.y, title: "Noisefloor: " + meta.label, sub: fmtDay(meta.day) + " (UTC day) · cells about 45 km across",
      legend: items, note: meta.note + " Automatic measurement from aircraft position reports; it shows effects, not who caused them.",
      colours: { bg: css("--bg") || "#fff", fg: css("--fg") || "#000", mut: css("--mut") || "#555" },
      drawMap: function (g) {
        setView(m); thinPattern = null;
        g.fillStyle = colors.ocean; g.fillRect(0, 0, size.x, size.y);
        g.fillStyle = colors.land; g.strokeStyle = colors.coast; g.lineWidth = 0.6; g.beginPath();
        land.forEach(function (ring) { if (onScreen(ring.mb)) trace(g, ring.m, true); });
        g.fill(); g.stroke();
        cellList.forEach(function (cl) {
          if (!onScreen(cl.s.mb)) return;
          var e = evaluate(cl.d);
          if (e && e.cls !== "low") shown[e.cls].push(cl);
        });
        var img = imagery.on, rad = radar.on;              // the picture has no imagery under it: full-strength cells
        imagery.on = radar.on = false;
        drawCells(g, shown, 0.00112 / Math.max(0.2, Math.cos(m.getCenter().lat * Math.PI / 180)) * vw.k < 6);
        imagery.on = img; radar.on = rad;
        if (thin) drawThin(g, m.getZoom());
        g.lineWidth = 0.9; g.strokeStyle = colors.border;
        [0, 1].forEach(function (cls) {
          g.setLineDash(cls ? [3, 3] : []); g.beginPath();
          borders.forEach(function (l) { if (l.cls === cls && onScreen(l.mb)) trace(g, l.m, false); });
          g.stroke();
        });
        g.setLineDash([]); thinPattern = null;
      }
    });
  }
  function runExport(kind) {
    var X = window.NFExport, msg = document.getElementById("mx-msg");
    if (!X || state.measure === "spf") return;
    if (state.cellsDay !== state.day) { msg.textContent = "The day is still loading; try again in a moment."; return; }
    var meta = exportMeta(), name = X.fileName(meta, kind);
    if (kind === "png") {
      exportPicture(meta).toBlob(function (blob) {
        if (!blob) { msg.textContent = "This browser could not make the picture."; return; }
        X.save(name, blob); msg.textContent = "Saved " + name + ".";
      }, "image/png");
      return;
    }
    var rows = exportRows();
    if (!rows.length) { msg.textContent = "No cells to export in this view."; return; }
    var text = kind === "csv" ? X.csv(meta, rows) : X.geojson(meta, rows, function (h) { return h3.cellToBoundary(h, true); });
    X.save(name, new Blob([text], { type: kind === "csv" ? "text/csv" : "application/geo+json" }));
    msg.textContent = "Saved " + name + " (" + rows.length.toLocaleString() + " cells).";
  }
  ["geojson", "csv", "png"].forEach(function (kind) {
    var b = document.getElementById("mx-" + kind);
    if (b) b.addEventListener("click", function () { runExport(kind); });
  });

  // ---------- select an area: a box and a counts-only summary of the day inside it (map-select.js)
  var selRect = null, selDraw = { on: false, start: null, rect: null, just: false };
  function selCells() {                                // the day's cells (not the replayed hour's), 93 m live
    return dayCellList.map(function (cl) {
      if (!cl.ll) cl.ll = h3.cellToLatLng(cl.h);
      return { h: cl.h, lat: cl.ll[0], lon: cl.ll[1], n: cl.d[1], bad: cl.d[2] };
    });
  }
  function selShape() {
    if (selRect) { map.removeLayer(selRect); selRect = null; }
    if (!state.sel) return;
    var b = state.sel;
    selRect = L.rectangle([[b.s, b.w], [b.n, b.e]], { interactive: false, fill: false, color: css("--fg") || "#000", weight: 1.5, dashArray: "5 4" }).addTo(map);
  }
  function selText(el, list) {
    el.textContent = "";
    list.forEach(function (l) {
      var dt = document.createElement("dt"), dd = document.createElement("dd");
      dt.textContent = l[0]; dd.textContent = l[1]; el.appendChild(dt); el.appendChild(dd);
    });
  }
  function selEventText(list) {
    if (!list.length) return "None";
    var seen = {}, names = [];                         // one name per place, with how many events it had
    list.forEach(function (e) { var w = evWhere(e); if (!seen[w]) { seen[w] = 0; names.push(w); } seen[w]++; });
    var shown = names.slice(0, 3).map(function (w) { return seen[w] > 1 ? w + " (" + seen[w] + ")" : w; });
    return list.length + ": " + shown.join("; ") + (names.length > 3 ? "; and " + (names.length - 3) + " more places" : "");
  }
  function renderSel() {
    var S = window.NFSelect, sec = document.getElementById("sel");
    if (!sec || !S) return;
    sec.hidden = !state.sel;
    if (!state.sel) return;
    var b = state.sel, day = state.day, list = document.getElementById("sel-list");
    document.getElementById("sel-sub").textContent = fmtDay(day) + " (UTC day) · box from " + ll2(b.s, b.w) + " to " + ll2(b.n, b.e) +
      " · severe GPS error (worse than 93 m), whichever measure the map shows";
    document.getElementById("sel-note").textContent = S.NOTE;
    document.getElementById("sel-msg").textContent = "";
    if (state.cellsDay !== day) { selText(list, [["Cells", "Loading…"]]); return; }
    var s = S.summarise(b, selCells()), out = S.lines(s);
    state.selSum = s;
    if (s.cells) {
      var parents = {};
      s.rows.forEach(function (c) { parents[h3.cellToParent(c.h, 2)] = true; });
      var ev = state.ev;
      if (ev) {
        out.push(["Anomaly events (93 m)", selEventText(S.touching(ev.anomalies.filter(function (e) { return e.m === "jam"; }), parents))]);
        out.push(["Bursts", selEventText(S.touching(ev.bursts, parents))]);
      } else out.push(["Events", state.evLoading ? "Loading…" : "No event file for this day"]);
      var hourLine = ["Peak hour", "Not published for this day: hour files cover recent days with a major event or a burst"];
      if (hasHours(day)) {
        hourLine[1] = "Loading…";
        var inside = {};
        s.rows.forEach(function (c) { inside[c.h] = true; });
        fetchHours(day).then(function (j) {
          if (state.day !== day || state.sel !== b) return;
          var p = S.peakHour(j.hours, function (h) { return !!inside[h]; });
          hourLine[1] = p ? "Hour containing " + when(day, p.hour * 60, p.hour * 60 + 59)[1] + ": " + p.bad.toLocaleString("en-US") +
            " aircraft-cell visits with severe GPS error (cell-hours with " + S.FLOOR + " or more aircraft)" : "No hour with severe GPS error in a cell-hour with " + S.FLOOR + " or more aircraft";
          selText(list, out);
        }, function () { hourLine[1] = "The hour file did not load"; selText(list, out); });
      }
      out.push(hourLine);
    }
    selText(list, out);
  }
  function setSel(bx) {
    state.sel = bx && window.NFSelect && window.NFSelect.valid(bx) ? bx : null; state.selSum = null;
    selShape(); renderSel(); writeHash();
    if (state.sel) document.getElementById("sel").scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "nearest" });
  }
  function selHint(t) { var el = document.getElementById("sel-hint"); if (el) el.textContent = t; }
  function stopDraw() {
    selDraw.on = false; selDraw.start = null; map.dragging.enable(); mapEl.classList.remove("nf-drawing");
    if (selDraw.rect) { map.removeLayer(selDraw.rect); selDraw.rect = null; }
    var btn = document.getElementById("sel-draw"); if (btn) btn.setAttribute("aria-pressed", "false");
  }
  function startDraw() {
    selDraw.on = true; map.dragging.disable(); mapEl.classList.add("nf-drawing"); state.pinned = false; tip.hidden = true;
    document.getElementById("sel-draw").setAttribute("aria-pressed", "true");
    selHint("Press and drag on the map to draw a box; Esc cancels.");
  }
  map.on("mousedown", function (ev) {
    if (!selDraw.on) return;
    selDraw.start = ev.latlng;
    selDraw.rect = L.rectangle([ev.latlng, ev.latlng], { interactive: false, fill: false, color: css("--fg") || "#000", weight: 1, dashArray: "3 3" }).addTo(map);
  });
  map.on("mousemove", function (ev) { if (selDraw.on && selDraw.start && selDraw.rect) selDraw.rect.setBounds([selDraw.start, ev.latlng]); });
  map.on("mouseup", function (ev) {
    if (!selDraw.on || !selDraw.start) return;
    var a = selDraw.start, p0 = map.latLngToContainerPoint(a), p1 = ev.containerPoint;
    stopDraw(); selDraw.just = true; setTimeout(function () { selDraw.just = false; }, 0);
    if (Math.abs(p0.x - p1.x) < 6 || Math.abs(p0.y - p1.y) < 6) { selHint("The box was too small; try again."); return; }
    selHint("");
    setSel(window.NFSelect.box([a.lat, a.lng], [ev.latlng.lat, ev.latlng.lng]));
  });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape" && selDraw.on) { stopDraw(); selHint(""); } });
  (function () {
    var d = document.getElementById("sel-draw"), v = document.getElementById("sel-view"), c = document.getElementById("sel-clear");
    if (d) d.addEventListener("click", function () { if (selDraw.on) { stopDraw(); selHint(""); } else startDraw(); });
    if (v) v.addEventListener("click", function () {
      var bb = map.getBounds(); selHint("");
      setSel(window.NFSelect.box([bb.getSouth(), bb.getWest()], [bb.getNorth(), bb.getEast()]));
    });
    if (c) c.addEventListener("click", function () { setSel(null); });
    ["csv", "geojson"].forEach(function (kind) {
      var btn = document.getElementById("sel-" + kind);
      if (btn) btn.addEventListener("click", function () { selExport(kind); });
    });
  })();
  function selExport(kind) {
    var X = window.NFExport, S = window.NFSelect, msg = document.getElementById("sel-msg"), s = state.selSum;
    if (!X || !S || !state.sel) return;
    if (!s || state.cellsDay !== state.day) { msg.textContent = "The day is still loading; try again in a moment."; return; }
    if (!s.rows.length) { msg.textContent = "No cells to download in this box."; return; }
    var b = state.sel;
    var meta = { day: state.day, measure: "jam",
                 label: "Severe GPS error (worse than 93 m), cells in the box " + b.s + " to " + b.n + " latitude, " + b.w + " to " + b.e + " longitude",
                 cells: "H3 resolution 4 with " + S.FLOOR + " or more aircraft and the centre in the box; lat and lon are the cell centre",
                 note: S.NOTE };
    var rows = s.rows.map(function (c) {
      return X.row("jam", c.h, [c.lat, c.lon], { cls: 0, share: 100 * Math.max(c.bad - 1, 0) / c.n, n: c.n, bad: c.bad });
    });
    var text = kind === "csv" ? X.csv(meta, rows) : X.geojson(meta, rows, function (h) { return h3.cellToBoundary(h, true); });
    var name = S.fileName(state.day, kind);
    X.save(name, new Blob([text], { type: kind === "csv" ? "text/csv" : "application/geo+json" }));
    msg.textContent = "Saved " + name + " (" + rows.length.toLocaleString() + " cells).";
  }

  // ---------- tooltip / readout
  var tip = document.getElementById("map-tip");
  function describeHour(h) {                          // hour replay: one cell in one hour
    var c = cells[h], d = c.d, ll = h3.cellToLatLng(h), ref = placeRef(ll[0], ll[1]), lines = [];
    lines.push(["", ref ? ref + " · " + ll2(ll[0], ll[1]) : ll2(ll[0], ll[1])]);
    lines.push(["Hour containing", hourText(state.day, cellHour())]);
    lines.push(["Aircraft", d[1]]);
    lines.push(["Worse than 93 m", d[2] + " (live)"]);
    var e = d[1] >= HOUR_FLOOR ? evaluate(d) : null;
    lines.push(["Share", e && e.share !== null ? e.share.toFixed(1) + "% (" + (e.bad - 1) + " of " + e.n + ": one degraded aircraft is not counted)"
                                               : "fewer than " + HOUR_FLOOR + " aircraft this hour: hatched, not coloured"]);
    lines = lines.concat(coverLines(h));
    lines.push(["", "Replay of a finished day, not live. Click for this area's history"]);
    return lines;
  }
  // the day's coverage class of the area about 300 km across that holds cell h, and the calibration flags that touch
  // the measure shown (tools/feeder_coverage.py; docs/validation/coverage-flag.md)
  function coverLines(h) {
    var r = h3.cellToParent(h, 2), out = [], k = state.cls ? state.cls[r] : null, n = state.thin ? state.thin[r] : undefined;
    if (k === "not_covered") out.push(["Coverage", "not covered that day: fewer than " + NC_MIN + " cells in this area about 300 km across had 5 or more aircraft, so Noisefloor can't see interference across most of it; an empty or clear cell here means not seen, not quiet"]);
    else if (n !== undefined) out.push(["Coverage", "thin that day: few aircraft heard in this area (" + n + " of its 49 cells had 3 or more), so most of it goes unmeasured"]);
    var sd = layersOn.standing ? standingFor(state.day) : null, sv = sd && sd[r];
    if (sv) out.push(["Standing", "GPS interference day after day: over the 30 days to this day the median share of aircraft with severe GPS error in this area was " +
                      sv[0] + "% (background 1%); listed since " + fmtDay(sv[1]) + (sv[1] === standingAll.first_judged ? " or earlier (the data begin on " + fmtDay(standingAll.first_day) + ")" : "")]);
    (state.cal && state.cal[r] || []).forEach(function (f) {
      if (f.id === "position_loss" && state.measure !== "miss")
        out.push(["Reads low", Math.round(f.share) + "% of the aircraft heard in this area sent no GNSS position, so they drop out of the count and the share with severe GPS error reads low"]);
      else if (f.id === "sbas" && state.measure === "acc")
        out.push(["Reads high", "the " + f.area + " augmentation service was flagged in " + f.hours.length + " hour" + (f.hours.length === 1 ? "" : "s") + " that day: the 10 m measure reads high then"]);
    });
    return out;
  }
  // what the area layers that are on say at res-4 cell h (its parents for the coarser layers) and point ll: the cell
  // tip and the click card share it
  function areaLines(h, ll) {
    var lines = [];
    if (state.spoofShow && state.spoof && state.spoof.cells) {
      var sc = state.spoof.cells.filter(function (c) { return c[0] === h; })[0];
      if (sc) lines.push(["Spoofing", sc[1] + " active episode" + (sc[1] === 1 ? "" : "s") + " (aircraft really here)"]);
    }
    if (state.spsShow) lines = lines.concat(regionLines(h3.cellToParent(h, 2), true));
    if (state.cygShow && state.cyg && state.cyg.cells) {
      var p3 = h3.cellToParent(h, 3), cc = state.cyg.cells.filter(function (c) { return c[0] === p3; })[0];
      if (cc) lines.push(["CYGNSS", "+" + cc[1].toFixed(1) + " dB noise floor" + (state.cyg.day !== state.day ? " (" + state.cyg.day + ")" : "")]);
    }
    if (state.smapShow && state.smap) {
      var src = (state.smap.sources || []).filter(function (c) { return c[0] === h; })[0];
      var p3s = h3.cellToParent(h, 3), bz = (state.smap.busy || []).filter(function (c) { return c[0] === p3s; })[0];
      if (src) lines.push(["SMAP", "1400–1427 MHz flagged on " + Math.round(src[1] * 100) + "% of looks, " + Math.round(src[2] * 100) + " points above its surroundings"]);
      else if (bz) lines.push(["SMAP", "1400–1427 MHz busy: flagged on " + Math.round(bz[1] * 100) + "% of looks (single emitters can't be told apart)"]);
    }
    if (state.s1Show && state.s1 && state.s1.cells) {
      var p3c = h3.cellToParent(h, 3), s1c = state.s1.cells.filter(function (c) { return c[0] === p3c; })[0];
      if (s1c) lines.push(["Sentinel-1", "C-band interference on " + Math.round(s1c[1] * s1c[2]) + " of " + s1c[2] + " radar passes (" +
        Math.round(s1c[1] * 100) + "%), 28 days to " + fmtDay(state.s1.day)]);
    }
    if (state.c2Show && state.c2 && state.c2.cells) {
      var q2 = h3.cellToParent(h, 2), c2c = state.c2.cells.filter(function (c) { return c[0] === q2; })[0];
      if (c2c) lines.push(["COSMIC-2", "receiver interference index raised, region score " + c2c[1].toFixed(2) + (state.c2.day !== state.day ? " (" + state.c2.day + ")" : "")]);
    }
    if (state.lsShow && state.ls) lines = lines.concat(lsLines(h3.cellToParent(h, 1), false));
    if (state.rnShow && state.rn && state.rn.cells) { var rnl = h3.cellToLatLng(h); lines = lines.concat(rnLines(rnCell({ lat: rnl[0], lng: rnl[1] }), false)); }
    if (state.s6Show && state.s6 && state.s6.cells) {
      var p2 = h3.cellToParent(h, 2), s6c = state.s6.cells.filter(function (c) { return c[0] === p2; })[0];
      if (s6c) lines.push(["Sentinel-6", "receiver signal drop, region score " + s6c[1].toFixed(2) + (state.s6.day !== state.day ? " (" + state.s6.day + ")" : "")]);
    }
    if (state.swmShow && state.swm && state.swm.cells) {
      var pw = h3.cellToParent(h, 2), swc = state.swm.cells.filter(function (c) { return c[0] === pw; })[0];
      if (swc) lines.push(["Swarm", (swc[2] === 2 ? "can't be judged here: within " + state.swm.reach_km.toLocaleString() + " km of a strong area"
        : (swc[2] === 3 ? "strong" : "raised") + " noise in the GPS bands, signal down " + swc[1].toFixed(1) + " dB") +
        " (average of " + state.swm.days.length + " days to " + fmtDay(state.swm.day) + ")"]);
    }
    if (swx) lines = lines.concat(swx.lines(ll[0], ll[1]));
    if (state.evShow && state.ev) {
      var r2 = h3.cellToParent(h, 2);
      evRows().anom.forEach(function (a) {
        if (a.cells.indexOf(r2) >= 0) lines.push(["Anomaly", TIER[a.tier] + ", " + pad(a.h0) + ":00–" + pad(a.h1) + ":59Z, in the surrounding region (about 300 km), not only this cell"]);
      });
      (state.ev.tests || []).forEach(function (t) {
        var nm = t.radii_nm.FL250 || 0, d = h3.greatCircleDistance(ll, t.centre, "km");
        if (nm && d <= nm * 1.852) lines.push(["Announced test", t.id]);
      });
    }
    if (state.ntShow) {
      var nts = ntCircles().filter(function (r) { return h3.greatCircleDistance(ll, [r.lat, r.lon], "km") <= r.radius_nm * 1.852; });
      if (nts.length) lines.push(["NOTAM", nts.slice(0, 4).map(function (r) { return r.number + " (" + r.location + ")"; }).join(", ") +
        (nts.length > 4 ? " and " + (nts.length - 4) + " more" : "")]);
    }
    return lines;
  }
  function describe(h) {
    var c = cells[h]; if (!c) return null;
    if (cellHour() >= 0) return describeHour(h);
    var e = evaluate(c.d), d = c.d, ll = h3.cellToLatLng(h);
    var lines = [];
    var ref = placeRef(ll[0], ll[1]);                 // a place first, coordinates after it (or alone, far from any place)
    lines.push(["", ref ? ref + " · " + ll2(ll[0], ll[1]) : ll2(ll[0], ll[1])]);
    if (state.measure !== "acc") {
      lines.push(["Aircraft", d[1]]);
      lines.push(["Worse than 93 m", (state.raw ? d[3] : d[2]) + (state.raw ? "" : " (live)")]);
      if (!state.raw && d[3] !== d[2]) lines.push(["Incl. earlier exposure", d[3]]);
    } else {
      lines.push(["10 m-capable aircraft", d[4]]);
      lines.push(["Worse than 10 m", d[5]]);
    }
    if (state.measure === "miss") {
      lines.push(["Usual aircraft (14-day median)", e ? e.usual : "under " + MISS_MIN + " or not enough history"]);
      if (e) lines.push(["Change", e.share >= 0 ? Math.round(e.share) + "% fewer" : Math.round(-e.share) + "% more"]);
    } else if (state.measure === "chg" && e && e.share !== null) {
      lines.push(["Share today", e.today.toFixed(1) + "%"]);
      lines.push(["Usual (14-day median)", e.usual.toFixed(1) + "%"]);
      lines.push(["Change", (e.share >= 0 ? "+" : "") + e.share.toFixed(1) + " points"]);
    } else {
      lines.push(["Share", e && e.share !== null ? e.share.toFixed(1) + "%" + (e.bad > 0 ? " (" + (e.bad - 1) + " of " + e.n + ": one degraded aircraft is not counted, so a single faulty receiver can't colour a cell)" : "") :
        (e && e.nobase ? "no usual level yet (fewer than 5 earlier days)" : e ? "low coverage (3–4 aircraft)" : "too few aircraft")]);
    }
    lines = lines.concat(coverLines(h));
    lines = lines.concat(areaLines(h, ll));
    lines.push(["", "Click for this area's history"]);
    return lines;
  }
  function showTip(h, pt) { renderTip(describe(h), pt); }
  function renderTip(lines, pt) {
    if (!lines) { tip.hidden = true; return; }
    tip.textContent = ""; tip.classList.toggle("tip-prose", !!lines.prose);   // sentences, left-aligned (map-hot.js)
    lines.forEach(function (l, i) {
      var row = document.createElement("div"); row.className = l[2] === "s" ? "s" : i ? "r" : "h";   // "s": a card's section heading
      if (l[0]) { var k = document.createElement("span"); k.textContent = l[0]; row.appendChild(k); }
      var v = document.createElement("b");
      if (l[1] && l[1].strip) {                        // NISAR pass strip: a filled box per pass that saw the site
        v.className = "strip"; v.setAttribute("aria-label", l[1].strip.filter(Boolean).length + " of " + l[1].strip.length + " passes saw it");
        l[1].strip.forEach(function (on) { var b = document.createElement("i"); if (on) b.className = "on"; v.appendChild(b); });
      } else v.textContent = String(l[1]);
      row.appendChild(v);
      tip.appendChild(row);
    });
    tip.hidden = false;
    var r = mapEl.getBoundingClientRect(), x = Math.min(pt.x + 14, r.width - tip.offsetWidth - 8), y = Math.min(pt.y + 14, r.height - tip.offsetHeight - 8);
    tip.style.left = Math.max(8, x) + "px"; tip.style.top = Math.max(8, y) + "px";
  }
  map.on("mousemove", function (ev) {
    if (state.pinned) return;
    tip.classList.remove("tip-card");
    var hm = hotAt(ev.containerPoint);                 // a notable place's mark wins over everything under it
    if (hm) { renderTip(hot.describe(hm.p), ev.containerPoint); return; }
    var v = nisAt(ev.containerPoint);                  // a NISAR site under the pointer wins over the hex
    if (v) { renderTip(describeSite(v), ev.containerPoint); return; }
    var rs = rotiAt(ev.containerPoint);                // then a ROTI station
    if (rs) { renderTip(describeRoti(rs), ev.containerPoint); return; }
    var sm = sondeAt(ev.containerPoint);               // then a weather balloon mark
    if (sm) { renderTip(describeSonde(sm), ev.containerPoint); return; }
    var sx = sxAt(ev.containerPoint);                  // then a launch site
    if (sx) { renderTip(sxm.describe(sx.s, state.sx), ev.containerPoint); return; }
    var st = spoofAt(ev.containerPoint);               // then a spoofed-to place
    if (st !== null) { renderTip(describeTarget(st), ev.containerPoint); return; }
    if (state.measure === "spf") {                     // the spoofing view: the region under the pointer
      var rg = regionAt(ev.latlng);
      if (rg) renderTip(describeRegion(rg), ev.containerPoint); else tip.hidden = true;
      return;
    }
    var h = h3.latLngToCell(ev.latlng.lat, ev.latlng.lng, 4);
    if (cells[h]) showTip(h, ev.containerPoint);
    else if (lsCell(h3.cellToParent(h, 1))) renderTip(lsLines(h3.cellToParent(h, 1), true).concat(swx ? swx.lines(ev.latlng.lat, ev.latlng.lng) : []), ev.containerPoint);
    else if (rnCell(ev.latlng)) renderTip(rnLines(rnCell(ev.latlng), true), ev.containerPoint);
    else renderTip(swxTip(ev), ev.containerPoint);
  });
  map.on("mouseout", function () { if (!state.pinned) tip.hidden = true; });
  // ---------- a click: one card with what every layer that is on says there (map-card.js). The mark clicked (a
  // notable place, a NISAR site, a ROTI station, a weather balloon mark or launch site, a spoofed-to place) comes
  // first, then the cell or region and the area layers at that point, the notable place its area belongs to, and the
  // nearest mark of each other kind within a few pixels.
  function markAt(pt) {                                // the mark under a point, in the hover order: {kind, key, rows, focus}
    var hm = hotAt(pt);
    if (hm) return { kind: "hot", key: hm.p.rank, rows: hot.describe(hm.p), focus: function () { state.hotFocus = hm.p.rank; } };
    var v = nisAt(pt);
    if (v) return { kind: "nis", key: v.s.id, rows: describeSite(v), focus: function () { state.nisFocus = v.s.id; } };
    var rs = rotiAt(pt);
    if (rs) return { kind: "rt", key: rs.id, rows: describeRoti(rs), focus: function () { state.rtFocus = rs.id; } };
    var sm = sondeAt(pt);
    if (sm) return { kind: "sd", key: sm.key, rows: describeSonde(sm), focus: function () { state.sdFocus = sm.key; } };
    var sx = sxAt(pt);
    if (sx) return { kind: "sx", key: sx.s.p.wmo, rows: sxm.describe(sx.s, state.sx), focus: function () { state.sxFocus = sx.s.p.wmo; } };
    var st = spoofAt(pt);
    if (st !== null) return { kind: "sp", key: st, rows: describeTarget(st), focus: function () { state.spoofFocus = st; } };
    return null;
  }
  function pointMarks(ll, hit) {                       // every point layer's marks, for "Nearby": text on demand
    var out = [], km = function (lat, lon) { return " (" + Math.round(h3.greatCircleDistance(ll, [lat, lon], "km")) + " km)"; };
    function add(kind, key, label, lat, lon, text) {
      var q = map.latLngToContainerPoint([lat, lon]);
      out.push({ kind: kind, label: label, x: q.x, y: q.y, skip: !!hit && hit.kind === kind && hit.key === key,
                 text: function () { return text() + km(lat, lon); } });
    }
    if (state.hotShow && hot && hotNow()) (hotNow().places || []).forEach(function (p) { add("hot", p.rank, "Notable place", p.lat, p.lon, function () { return p.rank + " · " + hot.name(p); }); });
    if (state.nisShow && state.nis) nisVisible().forEach(function (v) { add("nis", v.s.id, "NISAR site", v.s.lat, v.s.lon, function () { return describeSite(v)[0][1]; }); });
    if (state.rtShow && state.rt && state.rt.stations) state.rt.stations.forEach(function (st) {
      var pk = rotiVal(st);
      if (pk) add("rt", st.id, "ROTI station", st.lat, st.lon, function () { return st.id + ", " + pk.v.toFixed(2) + " TECU/min" + (pk.whole ? "" : " in the hour chosen"); });
    });
    if (state.sdShow && state.sd) sondeMarks().forEach(function (m) { add("sd", m.key, "Weather balloon", m.lat, m.lon, function () { return describeSonde(m)[0][1]; }); });
    if (state.sxShow && state.sx && sxm) sxm.sites(state.sx).forEach(function (s) {
      add("sx", s.p.wmo, "Launch site", s.lat, s.lon, function () { return s.p.name + ", value " + Math.round(s.p.value || 0); });
    });
    if (state.spoofShow && state.spoof && state.spoof.targets) state.spoof.targets.forEach(function (t, i) {
      add("sp", i, "False position", t[0], t[1], function () { return (t[7] ? "near " + t[7] : ll2(t[0], t[1])) + ", " + t[2] + " aircraft"; });
    });
    return out;
  }
  function clickCard(ev, hit, h) {
    var ll = [ev.latlng.lat, ev.latlng.lng], r2 = h3.cellToParent(h, 2), here = null, parts = [];
    if (hit) parts.push({ rows: hit.rows });
    if (state.measure === "spf") { var rg = regionAt(ev.latlng); if (rg) here = describeRegion(rg).concat(areaLines(h, ll)); }
    else if (cells[h]) here = describe(h).filter(function (r) { return r[1] !== "Click for this area's history"; });
    var area = here ? [] : areaLines(h, ll);
    if (!here && (area.length || hit)) here = [["", (placeRef(ll[0], ll[1]) || where(ll[0], ll[1])) + " · " + ll2(ll[0], ll[1])],
                                               ["Aircraft", state.measure === "spf" ? "no spoofing region here" : "too few heard here this day"]].concat(area);
    if (here) parts.push({ title: "At this point", rows: hit ? here.slice(1) : here });
    if (state.hotShow && hot && hotNow() && !(hit && hit.kind === "hot")) {
      var hr = NFCard.hotRow(hotNow().places, r2, hot.kinds);
      if (hr) parts.push({ title: "Notable places", rows: [hr] });
    }
    var near = NFCard.nearby(pointMarks(ll, hit), ev.containerPoint);
    if (near.length) parts.push({ title: "Nearby", rows: near });
    if (!parts.length) return null;
    if (!hit && !here) parts.unshift({ rows: [["", (placeRef(ll[0], ll[1]) || where(ll[0], ll[1])) + " · " + ll2(ll[0], ll[1])]] });
    var out = NFCard.compose(parts);
    if (out && hit && hit.rows.prose) out.prose = true;   // a notable place's sentences: the whole card reads as prose
    return out;
  }
  map.on("click", function (ev) {
    if (selDraw.on || selDraw.just) return;            // the end of a drawn box, not a click on a cell
    var pt = ev.containerPoint, hit = markAt(pt), h = h3.latLngToCell(ev.latlng.lat, ev.latlng.lng, 4);
    state.hotFocus = state.nisFocus = state.rtFocus = state.sdFocus = state.sxFocus = state.spoofFocus = null;
    state.focus = null; state.spsFocus = null;
    if (hit) hit.focus();
    else if (state.measure === "spf") state.spsFocus = regionAt(ev.latlng) || null;
    else {
      var r2c = h3.cellToParent(h, 2);
      state.spsFocus = state.spsShow && sentFrom(r2c).length ? r2c : null;   // with the share layer on, its aircraft's false positions too
      if (cells[h]) { state.focus = h; openHistory(h); }
    }
    var rows = window.NFCard ? clickCard(ev, hit, h) : hit ? hit.rows : cells[h] ? describe(h) : swxTip(ev);
    state.pinned = !!rows;
    tip.classList.toggle("tip-card", !!rows);
    renderTip(rows, pt);
    layer.redraw();
  });

  // ---------- table twin: worst hexes for the selected day and measure
  var CELL_HEAD = null;
  function tableSum(text) { document.getElementById("map-table-sum").textContent = text; }   // the closed row's line
  function renderRegionTable(body) {                   // the spoofing view: regions with the most spoofed aircraft-hours
    var sm = spsMap(), lv = spsLevels();
    var rows = sm ? Object.keys(sm).map(function (r) { return sm[r]; }).filter(function (c) { return c[2] > 0; })
      .sort(function (a, b) { return b[2] - a[2] || b[2] / b[1] - a[2] / a[1]; }).slice(0, 25) : [];
    tableSum(rows.length ? rows.length + " regions. The most: " + (function (l) { return where(l[0], l[1], true); })(h3.cellToLatLng(rows[0][0])) + "." : sm ? "No spoofing in any region." : "No regional file for this day.");
    rows.forEach(function (c) {
      var ll = h3.cellToLatLng(c[0]), tr = document.createElement("tr"), l = lv && lv[c[0]], tt = spsTests(c[0]);
      [where(ll[0], ll[1]), c[1].toLocaleString(), c[2].toLocaleString(), fmtShare(c[2] / c[1]),
       l ? LEVEL_TXT[l[1]] + " (usual " + fmtNum(l[0]) + ")" + (tt ? "; announced US GPS test " + tt.join(", ") : "") : "–"].forEach(function (v, i) {
        var td = document.createElement("td"); td.textContent = v; if (i && i < 4) td.className = "num"; else if (!i) td.title = ll2(ll[0], ll[1]); tr.appendChild(td);
      });
      var td = document.createElement("td"), btn = document.createElement("button");
      btn.type = "button"; btn.className = "linkish"; btn.textContent = "Show";
      btn.addEventListener("click", function () { state.spsFocus = c[0]; state.pinned = false; map.setView(ll, 4.5); layer.redraw(); mapEl.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "center" }); });
      td.appendChild(btn); tr.appendChild(td); body.appendChild(tr);
    });
    document.getElementById("map-table-note").textContent = rows.length ? "Ranked by aircraft-hours in active spoofing episodes" +
      (spsPooled() ? " over the 7 days to " + fmtDay(state.day) : "") + ". \"Show\" draws where the region's aircraft were shown." +
      (state.sps && state.sps.tests2 && !spsPooled() ? " A region above usual whose area an announced US GPS test covered that day (FAA flight " +
      "advisory) is marked with the test; the reading stands, and the test is a likely cause, not proof." : "") :
      sm ? "No spoofing in any region on this day." : "No regional spoofed share for this day.";
  }
  function renderTable() {
    var body = document.querySelector("#map-table tbody"); if (!body) return;
    var head = document.querySelector("#map-table thead tr"), th = document.getElementById("map-table-h");
    if (CELL_HEAD === null) CELL_HEAD = { row: head.innerHTML, h: th ? th.textContent : "" };
    var spf = state.measure === "spf";
    head.innerHTML = spf ? "<th>Region</th><th>Aircraft-hours</th><th>Spoofed</th><th>Share</th><th>Against usual</th><th></th>" : CELL_HEAD.row;
    if (th) th.textContent = spf ? "Regions with the most spoofing" + (spsPooled() ? ", 7 days" : " on this day") : CELL_HEAD.h;
    document.getElementById("map-table-rule").hidden = spf;
    var sw = document.getElementById("map-table-swx"), sl = document.getElementById("map-table-swx-line");
    if (sw) sw.hidden = true;
    if (spf) {
      body.textContent = ""; renderRegionTable(body);
      if (sw && window.SwxHours && state.day && body.rows.length) {   // every row is the same UTC day (or the 7 days to it): one line for the table
        var d1 = Date.parse(state.day + "T00:00:00Z") + 86400000, pooled = spsPooled();
        ["data-swx-day", "data-swx-start", "data-swx-end"].forEach(function (a) { sl.removeAttribute(a); });
        if (pooled) { sl.setAttribute("data-swx-start", new Date(d1 - 7 * 86400000).toISOString()); sl.setAttribute("data-swx-end", new Date(d1).toISOString()); }
        else sl.setAttribute("data-swx-day", state.day);
        window.SwxHours.fillAll(sw).then(function () { sw.hidden = state.measure !== "spf"; });
      }
      return;
    }
    var rows = cellList.map(function (c) { return { c: c, e: evaluate(c.d) }; })
      .filter(function (x) { return x.e && x.e.share !== null && x.e.share > 0; })
      .sort(function (a, b) { return b.e.share - a.e.share || b.e.n - a.e.n; }).slice(0, 25);
    body.textContent = "";
    tableSum(rows.length ? rows.length + " cells. The highest: " + (function (l) { return where(l[0], l[1], true); })(h3.cellToLatLng(rows[0].c.h)) + "." : "None reached the first class on this measure.");
    rows.forEach(function (x) {
      var ll = h3.cellToLatLng(x.c.h), tr = document.createElement("tr");
      var shareText = state.measure === "chg" ? "+" + x.e.share.toFixed(1) + " pts (" + x.e.today.toFixed(0) + "% vs " + x.e.usual.toFixed(0) + "%)"
        : state.measure === "miss" ? Math.round(x.e.share) + "% fewer (" + x.e.today + " vs " + x.e.usual + ")" : x.e.share.toFixed(1) + "%";
      [where(ll[0], ll[1]), x.e.n, x.e.bad, shareText].forEach(function (v, i) {
        var td = document.createElement("td"); td.textContent = v; if (i) td.className = "num"; else td.title = ll2(ll[0], ll[1]); tr.appendChild(td);
      });
      var td = document.createElement("td"), btn = document.createElement("button");
      btn.type = "button"; btn.className = "linkish"; btn.textContent = "Show";
      btn.addEventListener("click", function () { state.focus = x.c.h; state.pinned = false; map.setView(ll, 5); layer.redraw(); mapEl.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "center" }); });
      td.appendChild(btn); tr.appendChild(td); body.appendChild(tr);
    });
    document.getElementById("map-table-note").textContent = rows.length ? "" : "No cell reached the first class on this day for this measure.";
  }

  // ---------- events panel: anomaly events, bursts, SBAS flags (pipeline/pnt_analysis.py)
  function pad(n) { return (n < 10 ? "0" : "") + n; }
  function ll2(lat, lon) {
    return Math.abs(lat).toFixed(1) + "°" + (lat >= 0 ? "N" : "S") + " " + Math.abs(lon).toFixed(1) + "°" + (lon >= 0 ? "E" : "W");
  }
  var MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  function fmtDay(d) { return d ? +d.slice(8, 10) + " " + MON[+d.slice(5, 7) - 1] + " " + d.slice(0, 4) : ""; }   // "26 Oct 2026"
  function evWhere(e) {                  // an event's words from the deploy (tools/area_names.py), as on the Today page
    return e.where ? e.where.charAt(0).toUpperCase() + e.where.slice(1) : where(e.lat, e.lon);
  }
  function evPlace(e) { return e.where || where(e.lat, e.lon, true); }   // the same words inside a sentence
  function where(lat, lon, lower) {      // the nearest well-known place within 350 km, else coordinates
    var best = 350, name = null, r = Math.PI / 180;
    places.forEach(function (p) {
      if (p.length > 3 && p[3] > 5) return;
      var h = Math.pow(Math.sin((p[1] - lat) * r / 2), 2) + Math.cos(lat * r) * Math.cos(p[1] * r) * Math.pow(Math.sin((p[2] - lon) * r / 2), 2);
      var d = 12742 * Math.asin(Math.min(1, Math.sqrt(h)));
      if (d < best) { best = d; name = p[0]; }
    });
    return name ? (lower ? "near " : "Near ") + name : ll2(lat, lon);
  }
  var TZ = window.TicTime ? window.TicTime.zone() : "America/Chicago", HC = window.TicTime && !window.TicTime.hour12() ? "h23" : "h12";
  var CT = new Intl.DateTimeFormat("en-US", { timeZone: TZ, month: "short", day: "numeric",
                                              hour: "numeric", minute: "2-digit", hourCycle: HC, timeZoneName: "short" });
  var UT = new Intl.DateTimeFormat("en-US", { timeZone: "UTC", month: "short", day: "numeric" });
  function central(day, mins) {
    var p = day.split("-"), d = new Date(Date.UTC(+p[0], +p[1] - 1, +p[2], 0, mins)), x = {};
    CT.formatToParts(d).forEach(function (q) { x[q.type] = q.value; });
    return { time: x.hour + ":" + x.minute + (x.dayPeriod ? " " + x.dayPeriod : ""), zone: x.timeZoneName,
             date: x.month + " " + x.day, dateText: x.day + " " + x.month, utcDate: UT.format(new Date(Date.UTC(+p[0], +p[1] - 1, +p[2]))) };
  }
  // "03:00–05:59 UTC" and "03:00–05:59 UTC (10:00 PM 20 Oct–12:59 AM CDT)"
  function when(day, m0, m1) {
    var a = central(day, m0), b = central(day, m1);
    var z = pad(Math.floor(m0 / 60)) + ":" + pad(m0 % 60) + "–" + pad(Math.floor(m1 / 60)) + ":" + pad(m1 % 60) + " UTC";
    return [z, TZ === "UTC" ? z : z + " (" + a.time + (a.date !== a.utcDate ? " " + a.dateText : "") + "–" + b.time + " " + b.zone + ")"];
  }
  function mins(hhmm) { return +hhmm.slice(0, 2) * 60 + +hhmm.slice(3, 5); }
  function poly(e) {
    if (!e.poly) {
      // skip events whose regions cross the antimeridian (Leaflet would draw them across the world)
      var bad = e.cells.some(function (c) {
        var lons = h3.cellToBoundary(c).map(function (p) { return p[1]; });
        return Math.max.apply(null, lons) - Math.min.apply(null, lons) > 180;
      });
      e.poly = bad || !e.cells.length ? [] : h3.cellsToMultiPolygon(e.cells);
    }
    return e.poly;
  }
  function evRows() {
    var ev = state.ev; if (!ev) return { anom: [], burst: [], anomAll: [], burstAll: [] };
    var anomAll = ev.anomalies.filter(function (e) { return e.m === emeasure(); });
    var anom = state.evAll.anom ? anomAll : anomAll.filter(function (e) { return e.tier !== "minor"; }).slice(0, EV_ROWS.anom);
    var burstAll = emeasure() === "jam" ? ev.bursts : [];
    var burst = state.evAll.burst ? burstAll : burstAll.slice(0, EV_ROWS.burst);
    return { anom: anom, burst: burst, anomAll: anomAll, burstAll: burstAll };
  }
  function showEvent(e) {
    state.evFocus = e; state.focus = null; state.pinned = false; tip.hidden = true;
    var pts = [];
    poly(e).forEach(function (loops) { loops.forEach(function (loop) { pts = pts.concat(loop); }); });
    if (pts.length) map.fitBounds(L.latLngBounds(pts), { maxZoom: 5, padding: [40, 40] });
    else map.setView([e.lat, e.lon], 5);
    layer.redraw(); mapEl.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "center" });
  }
  function cell(tr, text, cls) { var td = document.createElement("td"); td.textContent = text; if (cls) td.className = cls; tr.appendChild(td); return td; }
  // Under an event's place, a second line: the A350/A380 share of its degraded aircraft (null before 25 Oct 2026) and
  // the announced test it fits. Nothing is added when there is neither.
  function eventNote(td, hs, test) {
    var has = hs !== null && hs !== undefined;
    if (!has && !test) return;
    var s = document.createElement("span"); s.className = "ev-note";
    if (has) {
      s.appendChild(document.createTextNode("A350/A380: "));
      var v = document.createElement(hs >= 0.5 ? "strong" : "span"); v.textContent = Math.round(hs * 100) + "%";
      if (hs >= 0.5) v.title = "Mostly A350/A380 reports";
      s.appendChild(v);
    }
    if (test) s.appendChild(document.createTextNode((has ? " · " : "") + "Fits announced test " + test));
    td.appendChild(s);
  }
  function showButton(tr, e, label) {
    var td = document.createElement("td"), btn = document.createElement("button");
    btn.type = "button"; btn.className = "linkish"; btn.textContent = "Show"; btn.setAttribute("aria-label", "Show " + label + " on the map");
    btn.addEventListener("click", function () { showEvent(e); });
    td.appendChild(btn); tr.appendChild(td);
  }
  function moreButton(id, kind, shown, total, label) {
    var b = document.getElementById(id);
    b.hidden = total <= shown && !state.evAll[kind];
    b.textContent = state.evAll[kind] ? "Show fewer" : "Show all " + total + " " + label;
  }
  // ---------- GNSS NOTAMs in force that day (Launch's NMS-API files, archived by pipeline/gnss_notams.py)
  var NT_SHORT = { test: "about announced GPS tests", interference: "about interference", satellite: "about satellite outages",
                   equipment: "about ground equipment and procedures", other: "on other GNSS matters" };
  function ntTestUrl(id) {               // the FAA flight advisory for an announced test the NOTAM names, if that day has it
    var t = id && state.ev && (state.ev.tests || []).filter(function (x) { return x.id.replace(/ REV \d+$/, "") === id; })[0];
    return t ? t.url : null;
  }
  function ntCircles() {                 // Q-line circles under 999 NM; a test the FAA advisory already draws is left out
    var nt = state.nt;
    if (!nt) return [];
    return nt.notices.filter(function (r) {
      return r.lat != null && r.radius_nm > 0 && r.radius_nm < 999 && !(r.kind === "test" && ntTestUrl(r.test));
    });
  }
  function placeRef(lat, lon) {          // "Near Riga" within 150 km (the event-name rule), "220 km W of Riga" within 500 km
    var best = 500, p0 = null, r = Math.PI / 180;
    places.forEach(function (p) {
      if (p.length > 3 && p[3] > 5) return;
      var h = Math.pow(Math.sin((p[1] - lat) * r / 2), 2) + Math.cos(lat * r) * Math.cos(p[1] * r) * Math.pow(Math.sin((p[2] - lon) * r / 2), 2);
      var d = 12742 * Math.asin(Math.min(1, Math.sqrt(h)));
      if (d < best) { best = d; p0 = p; }
    });
    if (!p0) return null;
    if (best <= 150) return "Near " + p0[0];
    var y = Math.sin((lon - p0[2]) * r) * Math.cos(lat * r),
        x = Math.cos(p0[1] * r) * Math.sin(lat * r) - Math.sin(p0[1] * r) * Math.cos(lat * r) * Math.cos((lon - p0[2]) * r);
    var dir = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"][Math.round(((Math.atan2(y, x) / r + 360) % 360) / 45) % 8];
    return Math.round(best / 10) * 10 + " km " + dir + " of " + p0[0];
  }
  function nearName(lat, lon) {          // a listed place within 150 km, as for event names
    var best = 150, name = null, r = Math.PI / 180;
    places.forEach(function (p) {
      if (p.length > 3 && p[3] > 5) return;
      var h = Math.pow(Math.sin((p[1] - lat) * r / 2), 2) + Math.cos(lat * r) * Math.cos(p[1] * r) * Math.pow(Math.sin((p[2] - lon) * r / 2), 2);
      var d = 12742 * Math.asin(Math.min(1, Math.sqrt(h)));
      if (d < best) { best = d; name = p[0]; }
    });
    return name;
  }
  function ntDate(s) { return !s ? "–" : s === "PERM" ? "permanent" : fmtDay(s.slice(0, 10)); }
  function ntStamp(s) { return !s ? "a time not given" : /^\d{4}-\d\d-\d\dT/.test(s) ? fmtDay(s.slice(0, 10)) + " " + s.slice(11, 16) + " UTC" : ntDate(s); }
  var ntIndex = null;                                 // the days with a NOTAM file (index.json); files start 18 Nov 2026
  function notamDays() {
    if (!ntIndex) ntIndex = fetch("/data/notams/index.json").then(function (r) { return r.ok ? r.json() : null; })
      .then(function (j) { return j && j.days ? j.days.map(function (d) { return d.day; }) : null; })
      .catch(function () { return null; });                   // no index: ask for the day's file as before
    return ntIndex;
  }
  // One notice: a closed line with its place, what it says in plain words and its dates. The notice in full is inside.
  function noticeRow(r, dayEnd) {
    function span(parent, text, title, cls) {
      var e = document.createElement("span"); e.textContent = text; if (title) e.title = title; if (cls) e.className = cls;
      parent.appendChild(e); return e;
    }
    var it = document.createElement("details"); it.className = "nt-item";
    var sm = document.createElement("summary"), near = r.lat != null ? nearName(r.lat, r.lon) : null, code = r.location || r.fir;
    var at = r.lat != null ? ll2(r.lat, r.lon) + (r.radius_nm ? ", radius " + (r.radius_nm >= 999 ? "999 NM (the whole region)" : r.radius_nm + " NM") : "") +
        (r.geo === "text" ? " (from the notice's text; it has no Q line)" : " (Q line)") + (r.fir ? "; FIR " + r.fir : "")
      : "No position in the notice" + (r.fir ? "; FIR " + r.fir : "");
    span(sm, r.kind === "satellite" ? "GPS satellites" + (code ? " (" + code + ")" : "") : near ? "Near " + near + (code ? " (" + code + ")" : "") : code || "No location", at, "nt-place");
    span(sm, NFNotams.phrase(r), null, "nt-phrase");
    var dates = span(sm, r.ended_at ? "Ended " + ntDate(r.ended_at) : r.end === "PERM" ? "Permanent" : "In force to " + ntDate(r.end), null, "nt-dates");
    if (r.issued && Date.parse(r.issued) >= dayEnd - 7 * 86400000) span(dates, " new this week", null, "nt-new");
    it.appendChild(sm);
    var hd = document.createElement("p"); hd.className = "nt-head";
    var num = document.createElement("b"); num.textContent = r.number || "–";
    num.title = ({ N: "New notice", R: "Replaces an earlier notice", C: "Cancels an earlier notice" }[r.type] || "Notice") +
      (r.q_code ? "; Q-code " + r.q_code : "");
    hd.appendChild(num);
    if (r.copies.length) span(hd, " and " + r.copies.length + " cop" + (r.copies.length === 1 ? "y" : "ies"),
      "Also issued as " + r.copies.map(function (c) { return c.number + " (" + c.location + ")"; }).join(", "));
    span(hd, " · issued " + ntDate(r.issued) + " · from " + ntStamp(r.start) + " to " + ntStamp(r.end) + (r.schedule ? "; schedule " + r.schedule : "") +
      (r.cancelled_by ? "; cancelled by " + r.cancelled_by : "") + (r.replaced_by ? "; replaced by " + r.replaced_by : ""));
    var url = r.kind === "test" && ntTestUrl(r.test);
    if (url) {
      hd.appendChild(document.createTextNode(" · "));
      var a = document.createElement("a"); a.href = url; a.rel = "noopener"; a.textContent = "FAA flight advisory " + r.test; hd.appendChild(a);
    }
    it.appendChild(hd);
    var tx = document.createElement("div"); tx.className = "nt-text"; tx.textContent = r.text || ""; it.appendChild(tx);
    return it;
  }
  function renderNotams() {
    var wrap = document.getElementById("nt-wrap"), nt = state.nt;
    if (!wrap) return;
    wrap.hidden = !nt;
    if (!nt) return;
    document.getElementById("nt-h").textContent = "GNSS notices to airmen (NOTAMs) in force on " + fmtDay(nt.day);
    var dayEnd = Date.parse(nt.day + "T00:00:00Z") + 86400000;
    document.getElementById("nt-summary").textContent = nt.n + " NOTAM" + (nt.n === 1 ? "" : "s") + " that name GNSS were in force on " +
      fmtDay(nt.day) + (nt.groups < nt.n ? " (" + nt.groups + " once copies sent to several US centres count once)" : "") +
      ". The newest come first in each group, and dates are in UTC. Many are old: a notice marked permanent counts for as long as it is in force. Open a line to read the notice in full." +
      (nt.lane_status && nt.lane_status !== "ok" ? " Launch's reading of the NOTAM service was not complete that day (" + nt.lane_status + ")." : "");
    document.getElementById("nt-sum").textContent = ["test", "interference", "satellite", "equipment", "other"].map(function (k) {
      var c = nt.notices.filter(function (r) { return r.kind === k; }).length;
      return c ? c + " " + NT_SHORT[k] : "";
    }).filter(Boolean).join(", ") + ".";
    var box = document.getElementById("nt-groups"); box.textContent = "";
    Object.keys(nt.kinds).forEach(function (k) {
      var rows = nt.notices.filter(function (r) { return r.kind === k; });
      if (!rows.length) return;
      var det = document.createElement("details"); det.className = "nt-group";
      var sm = document.createElement("summary"); sm.textContent = nt.kinds[k] + " (" + rows.length + ")"; det.appendChild(sm);
      var list = document.createElement("div"); list.className = "nt-list"; list.id = "nt-list-" + k;
      list.setAttribute("data-tic-fold", "");  // a window about ten notices tall, with "Show all N" (tic-fold.js)
      list.setAttribute("aria-label", nt.kinds[k]);
      det.appendChild(list);
      det.addEventListener("toggle", function () {          // a group's notices are drawn when it is first opened
        if (det.open && !list.children.length) rows.forEach(function (r) { list.appendChild(noticeRow(r, dayEnd)); });
      });
      box.appendChild(det);
    });
    var note = document.getElementById("nt-note"); note.textContent = nt.source_note + " ";
    note.appendChild(document.createTextNode("The groups and the short phrases are Noisefloor's reading aid, drawn from each notice's own words. They are not FAA or ICAO categories. "));
    var l1 = document.createElement("a"); l1.href = nt.from; l1.rel = "noopener"; l1.textContent = "Cordon's file for the day"; note.appendChild(l1);
    note.appendChild(document.createTextNode(" (how notices are chosen) and "));
    var l2 = document.createElement("a"); l2.href = "https://github.com/metacog-osint/noise-floor/releases/tag/declared-data"; l2.textContent = "Noisefloor's archive copy";
    note.appendChild(l2); note.appendChild(document.createTextNode(". Where the notices come from: "));
    var l3 = document.createElement("a"); l3.href = "https://cordon.theintelligence.company/"; l3.textContent = "Cordon"; note.appendChild(l3);
    note.appendChild(document.createTextNode(" reads the FAA NOTAM service and keeps the ones that name GNSS, and Noisefloor copies Cordon's day files."));
  }
  function renderEvents() {
    var ev = state.ev, rows = evRows(), jam = emeasure() === "jam";
    var sum = document.getElementById("ev-summary"), anomBody = document.querySelector("#ev-anom tbody"),
        burstBody = document.querySelector("#ev-burst tbody"), sbasEl = document.getElementById("ev-sbas");
    document.getElementById("ev-day").textContent = fmtDay(state.day);
    document.getElementById("ev-anom-h").textContent = jam ? "Anomalies, severe GPS error (93 m)" : "Anomalies, accuracy (10 m)";
    document.getElementById("anomaly-list").hidden = !ev;
    document.getElementById("burst-list").hidden = !ev || !jam;
    document.getElementById("ev-sbas-wrap").hidden = !ev || jam;
    anomBody.textContent = ""; burstBody.textContent = ""; sbasEl.textContent = "";
    document.getElementById("ev-body").hidden = !ev;
    if (!ev) { sum.textContent = state.evLoading ? "Loading events…" : "No event data for this day."; return; }

    var n = { major: 0, notable: 0, minor: 0 };
    rows.anomAll.forEach(function (e) { n[e.tier]++; });
    var parts = [];
    if (ev.anomaly_note) parts.push("Anomalies need at least 5 earlier days for a baseline; this day has " + ev.baseline_days + ".");
    else parts.push("Compared with the same hour on " + ev.baseline_days + " earlier days, there were " + n.major + " major, " + n.notable +
                    " notable and " + n.minor + " minor events on this measure.");
    if (jam) parts.push("There " + (ev.bursts.length === 1 ? "was 1 short burst" : "were " + ev.bursts.length + " short bursts") + (ev.burst_basis === "within day" ? ", judged against the day's own level because fewer than 5 earlier days are on file." : "."));
    else { var nS = sbasSplit(ev.sbas).main.length; parts.push(nS ? "SBAS flags: " + nS + "." : "No SBAS flags."); }
    sum.textContent = parts.join(" ");
    // each closed row says how many it holds and which one leads
    var topA = rows.anomAll[0], topB = rows.burstAll[0], nMost = sbasSplit(ev.sbas).main.length;
    document.getElementById("ev-anom-sum").textContent = !topA ? (ev.anomaly_note ? "No baseline yet for this day." : "None on this measure.")
      : rows.anomAll.length + (rows.anomAll.length === 1 ? " event: " : " events. The largest: ") + evPlace(topA) + ", up to " + topA.peak.toFixed(0) + "% of aircraft.";
    document.getElementById("ev-burst-sum").textContent = !topB ? "None on this day."
      : rows.burstAll.length + (rows.burstAll.length === 1 ? " burst: " : " bursts. The largest: ") + evPlace(topB) + ", " + topB.peak + " aircraft at once.";
    document.getElementById("ev-sbas-sum").textContent = nMost ? nMost + (nMost === 1 ? " flag" : " flags") + " on this day." : "None outside the areas flagged on most days.";
    var testsEl = document.getElementById("ev-tests"); testsEl.textContent = "";
    if (ev.tests && ev.tests.length) {
      testsEl.appendChild(document.createTextNode("Announced GPS tests this day (FAA flight advisories): "));
      ev.tests.forEach(function (t, k) {
        var a = document.createElement("a"); a.href = t.url; a.textContent = t.id; a.rel = "noopener";
        if (k) testsEl.appendChild(document.createTextNode("; "));
        testsEl.appendChild(a);
        var w0 = t.windows[0], w1 = t.windows[t.windows.length - 1];
        testsEl.appendChild(document.createTextNode(", " + t.place + ", " + w0[0].slice(11, 16) + "–" + w1[1].slice(11, 16) + " UTC"));
      });
      testsEl.appendChild(document.createTextNode("."));
    }

    rows.anom.forEach(function (e) {
      var tr = document.createElement("tr"), w = when(state.day, e.h0 * 60, e.h1 * 60 + 59);
      cell(tr, TIER[e.tier]); cell(tr, w[1]);
      var at = cell(tr, evWhere(e)); at.title = ll2(e.lat, e.lon); eventNote(at, e.m === "jam" ? e.hs : null, e.test);
      cell(tr, e.regions, "num"); cell(tr, e.peak.toFixed(0) + "%", "num"); cell(tr, "+" + e.excess.toFixed(0) + " pts", "num");
      showButton(tr, e, TIER[e.tier] + " anomaly at " + w[0]); anomBody.appendChild(tr);
    });
    var shown = state.evAll.anom ? rows.anomAll.length : rows.anom.length;
    document.getElementById("ev-anom-note").textContent = ev.anomaly_note ? "No baseline yet for this day."
      : rows.anomAll.length ? (state.evAll.anom ? "All events, ranked by size × excess." : "Major and notable events, ranked by size × excess (top " + EV_ROWS.anom + ").")
      : "No anomaly events on this measure.";
    moreButton("ev-anom-more", "anom", shown, rows.anomAll.length, n.minor ? "events, including minor" : "events");

    rows.burst.forEach(function (e) {
      var tr = document.createElement("tr"), w = when(state.day, mins(e.t0), mins(e.t1));
      cell(tr, w[1]); var at = cell(tr, evWhere(e)); at.title = ll2(e.lat, e.lon); eventNote(at, e.hs, e.test);
      cell(tr, e.peak, "num"); cell(tr, e.regions, "num");
      showButton(tr, e, "burst at " + w[0]); burstBody.appendChild(tr);
    });
    document.getElementById("ev-burst-note").textContent = rows.burstAll.length ? "Ranked by peak aircraft." : "No bursts on this day.";
    moreButton("ev-burst-more", "burst", rows.burst.length, rows.burstAll.length, "bursts");
    var swx = document.getElementById("ev-swx"), swxLine = document.getElementById("ev-swx-line");
    if (window.SwxHours && swx && swxLine) {          // one line for the day: every event on this list is from the same UTC day
      swxLine.setAttribute("data-swx-day", state.day);
      window.SwxHours.fillAll(swx).then(function () { swx.hidden = false; });
    }

    if (!jam) {
      var sp = sbasSplit(ev.sbas), rk = Object.keys(sp.routine);
      if (!sp.main.length) {
        var p0 = document.createElement("p"); p0.className = "small";
        p0.textContent = rk.length ? "No other SBAS service area was flagged on this day." : "No SBAS service area was flagged on this day.";
        sbasEl.appendChild(p0);
      }
      else {
        var ul = document.createElement("ul");
        sp.main.forEach(function (s) {
          var li = document.createElement("li"), w = when(state.day, s.start * 60, s.end * 60 + 59);
          li.textContent = s.area + ": " + s.state + ", " + w[0] + " (" + w[1] + ")"; ul.appendChild(li);
        });
        sbasEl.appendChild(ul);
      }
      if (rk.length) {
        var pr = document.createElement("p"); pr.className = "small";
        pr.textContent = (sp.main.length ? "Also flagged" : "Flagged") + ", as on most days: " + rk.map(function (a) { return a + " (" + sp.routine[a] + " h)"; }).join(", ") +
          ". Most aircraft there don't use these SBAS services, so the 10 m measure is unreliable in these areas; the flag drops it there rather than signalling an outage.";
        if (sp.main.length) sbasEl.appendChild(pr); else sbasEl.insertBefore(pr, sbasEl.firstChild);
      }
    }
  }

  // ---------- legend, stats, controls
  function spsLegend(el, label) {                      // the spoofed share key: its own row under the GPS-error key
    if (label) {
      var br = document.createElement("span"); br.className = "lg-break"; el.appendChild(br);
      var hd = document.createElement("span"); hd.className = "lg-h"; hd.textContent = label; el.appendChild(hd);
    }
    [[-1, "None seen"], [0, "Under 0.1%"], [1, "0.1–1%"], [2, "1–5%"], [3, "5% or more"]].forEach(function (it) {
      var s = document.createElement("span"), sw = document.createElement("i");
      sw.className = "sps-sw"; sw.style.borderColor = colors.spoof;
      if (it[0] >= 0) sw.style.background = "color-mix(in srgb, " + colors.spoof + " " + Math.round(100 * SPS_ALPHA[it[0]]) + "%, transparent)";
      s.appendChild(sw); s.appendChild(document.createTextNode(it[1])); el.appendChild(s);
    });
    if (spsLevels()) {
      var s2 = document.createElement("span"), sw2 = document.createElement("i");
      sw2.className = "sps-sw sps-above"; sw2.style.borderColor = colors.focus;
      s2.appendChild(sw2); s2.appendChild(document.createTextNode("Above its usual level")); el.appendChild(s2);
    }
  }
  var MEASURE_WORDS = { jam: "Severe error", acc: "Accuracy (10 m)", chg: "Change from usual", miss: "Fewer aircraft", spf: "Spoofing" };
  function panelSummary() {                            // the closed panel says what the map shows; each group counts what is on
    var body = document.getElementById("mp-body"); if (!body) return;
    var on = 0;
    body.querySelectorAll("details.mp-fold").forEach(function (f) {
      var n = f.querySelectorAll('input[type="checkbox"]:checked').length; on += n;
      var tag = f.querySelector(".mp-n"); if (tag) tag.textContent = n ? "(" + n + " on)" : "";
    });
    var sum = document.getElementById("mp-sum");
    if (sum) sum.textContent = (MEASURE_WORDS[state.measure] || "") + " · " + on + " layer" + (on === 1 ? "" : "s");
    var spf = state.measure === "spf";
    document.getElementById("mb-gps").setAttribute("aria-checked", !spf);
    document.getElementById("mb-spf").setAttribute("aria-checked", spf);
  }
  function pickMeasure(v) {                            // the view buttons above the map work the Measure radios
    var r = document.querySelector('input[name="measure"][value="' + v + '"]');
    if (r && !r.checked) { r.checked = true; r.dispatchEvent(new Event("change", { bubbles: true })); }
  }
  function keyLayers(el) {                             // the other layers that are on, each with its panel swatch (map-layers.js)
    if (!window.NFLayers) return;
    var own = { "lyr-sps": 1, "lyr-sn": 1, "lyr-ia": 1, "lyr-dn": 1 };   // these draw their own rows above (spsLegend, map-swx.js)
    var rows = NFLayers.keyRows(document, state.hour >= 0, function (l) { return l.hour === true || (l.box === "lyr-hot" && hotFollows()); })
      .filter(function (r) { return !own[r.box]; });
    if (!rows.length) return;
    var br = document.createElement("span"); br.className = "lg-break"; el.appendChild(br);
    rows.forEach(function (r) {
      var s = document.createElement("span"); s.className = "lg-lyr"; s.appendChild(r.swatch); s.appendChild(document.createTextNode(r.name)); el.appendChild(s);
    });
  }
  function hourKey(el) {                               // with an hour chosen: which hour, and whether the cells follow it
    if (state.hour < 0 || !state.day) return;
    var hd = document.createElement("span"); hd.className = "lg-h";
    hd.textContent = "Hour containing " + hourText(state.day, state.hour) + ". Rows marked “whole day” do not follow the hour.";
    el.appendChild(hd);
    var w = cellWhy(), n = document.createElement("span"); n.className = "lg-note";
    n.textContent = state.measure === "spf" ? "Spoofing regions and crosses: whole day (no hour files)."
      : cellHour() >= 0 ? "Aircraft cells: this hour." : "Aircraft cells: whole day" + (w ? ", " + w : "") + ".";
    el.appendChild(n);
    var br = document.createElement("span"); br.className = "lg-break"; el.appendChild(br);
  }
  function renderLegend() {
    var m = MEASURES[state.measure], el = document.getElementById("map-legend");
    panelSummary();
    el.textContent = "";
    var mx = document.getElementById("map-export");
    if (mx) { mx.hidden = state.measure === "spf"; document.getElementById("mx-msg").textContent = ""; }
    hourKey(el);
    if (state.measure === "spf") {
      spsLegend(el, null);
      if (swx) swx.legend(el);
      keyLayers(el);
      document.getElementById("map-measure-note").textContent = "Spoofing view: the GPS-error colours are off. Each region about 300 km " +
        "across is shaded by the share of its aircraft-hours spent in active spoofing episodes" + (spsPooled() ? " over the 7 days to the day shown" : "") +
        ", counted where the aircraft really were. A bold dashed outline marks a region above its own usual level (at least twice its median " +
        "over up to 30 earlier days, and 5 or more spoofed aircraft-hours over it). Crosses mark where receivers were told they were. Hover a " +
        "region for its numbers; click it to draw lines to where its aircraft were shown. The timeline below still counts GPS-error cells.";
      return;
    }
    var items = (state.measure === "miss" ? [] : cellHour() >= 0 ? [["under", "Fewer than 5 aircraft this hour (hatched)"]] : [["low", "Low coverage (3–4 aircraft)"]])
      .concat([["quiet", m.classes[0]]]).concat(m.classes.slice(1).map(function (t, i) { return [i, t]; }));
    items.forEach(function (it) {
      var s = document.createElement("span"), sw = document.createElement("i");
      if (it[0] === "under") sw.className = "sw-under";
      else sw.style.background = it[0] === "low" ? colors.low : it[0] === "quiet" ? colors.quiet : colors.ramp[it[0]];
      s.appendChild(sw); s.appendChild(document.createTextNode(it[1])); el.appendChild(s);
    });
    if (state.spsShow && spsRows()) spsLegend(el, "Spoofed share of aircraft-hours" + (spsPooled() ? ", 7 days" : state.hour >= 0 ? ", whole day" : "") + ":");
    if (swx) swx.legend(el);
    keyLayers(el);
    var cap = document.getElementById("map-measure-note");
    cap.textContent = state.measure === "miss"
      ? "Aircraft in the cell today against its median over its previous 14 days (days without traffic count as zero; shown where that median is 10 or more). Strong jamming can stop aircraft sending a position at all, so they vanish instead of showing as degraded. Weekends, holidays, airspace closures and receiver outages also lower counts."
      : state.measure === "chg"
      ? "Today's share with severe GPS error minus the cell's own median over its previous 14 days with traffic. Persistent hotspots fade; new or growing activity stands out."
      : state.measure === "jam" && cellHour() >= 0
      ? "Replay by hour: cells where at least one aircraft had severe GPS error in the hour shown, live aircraft only. A lower bound, never an alert."
      : state.measure === "jam"
      ? (state.raw ? "Raw: includes aircraft still degraded after leaving interference (comparable with GPSJam)."
                   : "Live: aircraft still degraded after leaving interference elsewhere are left out.")
      : "Counted only for aircraft that showed 10 m accuracy at least once that day. Space weather and SBAS outages show here.";
  }
  // ---------- timeline: one bar per available day (selected measure), a slider and previous/next
  var TL = {
    jam: { key: "jam_hexes", title: "Cells with severe GPS error (10% or more of aircraft), per day" },
    acc: { key: "acc_hexes", title: "Cells where 50% or more of 10 m-capable aircraft fell below 10 m, per day" }
  };
  var tlTimer = null;
  function dayIndex(day) { for (var i = 0; i < days.length; i++) if (days[i].day === day) return i; return -1; }
  function renderTimeline() {
    var strip = document.getElementById("tl-strip"); if (!strip || !days.length) return;
    var key = TL[emeasure()].key, n = days.length, W = Math.max(280, strip.clientWidth), H = 56;
    var vals = days.map(function (d) { return d[key] || 0; }), max = Math.max.apply(null, vals.concat([1]));
    var NS = "http://www.w3.org/2000/svg", bw = W / n, cur = dayIndex(state.day);
    document.getElementById("tl-title").textContent = TL[emeasure()].title;
    document.getElementById("tl-range").textContent = " · " + days[0].day + " to " + days[n - 1].day + " · peak " + max.toLocaleString();
    strip.textContent = "";
    var svg = document.createElementNS(NS, "svg");
    svg.setAttribute("viewBox", "0 0 " + W + " " + H); svg.setAttribute("width", W); svg.setAttribute("height", H);
    svg.setAttribute("aria-hidden", "true");
    days.forEach(function (d, i) {
      var h = Math.max(vals[i] > 0 ? 1 : 0, (H - 8) * vals[i] / max), x = i * bw;
      var r = document.createElementNS(NS, "rect");
      r.setAttribute("x", x + (bw > 3 ? 0.5 : 0)); r.setAttribute("width", Math.max(1, bw - (bw > 3 ? 1 : 0)));
      r.setAttribute("y", H - 6 - h); r.setAttribute("height", h);
      r.setAttribute("class", i === cur ? "tl-bar on" : "tl-bar");
      svg.appendChild(r);
      if (d.note) {                                        // a named day: small mark under its bar
        var c = document.createElementNS(NS, "rect");
        c.setAttribute("x", x); c.setAttribute("y", H - 3); c.setAttribute("width", Math.max(2, bw)); c.setAttribute("height", 3);
        c.setAttribute("class", "tl-mark"); svg.appendChild(c);
      }
    });
    strip.appendChild(svg);
    var tipEl = document.getElementById("tl-tip");
    if (!tipEl) { tipEl = document.createElement("div"); tipEl.id = "tl-tip"; tipEl.className = "tl-tip"; tipEl.hidden = true; strip.parentNode.appendChild(tipEl); }
    function at(ev) { var b = strip.getBoundingClientRect(); return Math.max(0, Math.min(n - 1, Math.floor((ev.clientX - b.left) / (b.width / n)))); }
    strip.onmousemove = function (ev) {
      var i = at(ev), d = days[i];
      tipEl.textContent = fmtDay(d.day) + " · " + (d[key] || 0).toLocaleString() + " cells" + (d.note ? " · " + d.note : "") + (d.daily ? "" : " · validated");
      tipEl.hidden = false;
      var b = strip.getBoundingClientRect(), p = strip.parentNode.getBoundingClientRect();
      tipEl.style.left = Math.max(0, Math.min(ev.clientX - p.left + 10, p.width - tipEl.offsetWidth)) + "px";
      tipEl.style.top = (b.top - p.top - tipEl.offsetHeight - 4) + "px";
    };
    strip.onmouseleave = function () { tipEl.hidden = true; };
    strip.onclick = function (ev) { var i = at(ev); if (days[i].day !== state.day) { document.getElementById("map-day").value = days[i].day; loadDay(days[i].day); } };
    syncTimeline();
  }
  function syncTimeline() {
    if (!days.length) return;                           // the bar above the map is the one day control; the strip follows it
    var i = dayIndex(state.day), d = days[i];
    document.getElementById("tl-day").textContent = fmtDay(state.day) + (d && d.daily ? "" : " · validated");
    document.getElementById("mp-prev").disabled = i <= 0;
    document.getElementById("mp-next").disabled = i >= days.length - 1;
    var bars = document.querySelectorAll("#tl-strip .tl-bar");
    for (var k = 0; k < bars.length; k++) bars[k].setAttribute("class", k === i ? "tl-bar on" : "tl-bar");
  }
  function stepTo(i, now) {
    i = Math.max(0, Math.min(days.length - 1, i));
    var day = days[i].day;
    document.getElementById("tl-day").textContent = fmtDay(day) + (days[i].daily ? "" : " · validated");
    clearTimeout(tlTimer);
    var go = function () { if (day !== state.day) { document.getElementById("map-day").value = day; loadDay(day); } };
    if (now) go(); else tlTimer = setTimeout(go, 250);   // dragging: load once the slider rests
  }

  function renderStats() {
    var d = days.filter(function (x) { return x.day === state.day; })[0];
    var el = document.getElementById("map-stats");
    if (state.measure === "spf") {
      var sm = spsMap(), lv = spsLevels(), a = document.getElementById("map-download");
      if (!sm) el.textContent = state.sps === null ? "Loading spoofing…" : "No regional spoofed share for this day.";
      else {
        var ks = Object.keys(sm), sp = ks.filter(function (r) { return sm[r][2] > 0; }).length;
        var ab = lv ? Object.keys(lv).filter(function (r) { return lv[r][1] === "above"; }).length : null;
        el.textContent = ks.length.toLocaleString() + " regions with 10 or more aircraft-hours · " + sp + " with spoofing" +
          (ab !== null ? " · " + ab + " above their usual level" : "") + (spsPooled() ? " (7 days to " + fmtDay(state.day) + "; data on " + state.sps.share2_7_days.length + " of them)" : "");
      }
      a.href = "/data/spoof/" + state.day + ".json"; a.textContent = "Download spoofing " + state.day + " (JSON, ODbL)";
      var nt = document.getElementById("map-day-note");
      nt.textContent = d && d.daily ? "Automatic daily run, not reviewed by a person" : "";
      return;
    }
    var drawn = cellList.filter(function (c) { var e = evaluate(c.d); return e && e.share !== null; }).length;
    if (cellHour() >= 0) {                             // hour replay: what this hour shows
      var hu = cellList.filter(function (c) { return c.d[1] < HOUR_FLOOR; }).length;
      el.textContent = "Hour containing " + pad(cellHour()) + ":00–" + pad(cellHour()) + ":59 UTC: " + cellList.length.toLocaleString() +
        " cells with severe GPS error · " + drawn.toLocaleString() + " with 5 or more aircraft · " + hu.toLocaleString() + " under that, hatched";
      var ah = document.getElementById("map-download"); ah.href = "/data/hours/" + state.day + ".json"; ah.textContent = "Download hours " + state.day + " (JSON, ODbL)";
      document.getElementById("map-day-note").textContent = "Replay, not live";
      return;
    }
    var hot = cellList.filter(function (c) { var e = evaluate(c.d); return e && typeof e.cls === "number" && e.cls >= 2; }).length;
    el.textContent = drawn.toLocaleString() + (state.measure === "miss" ? " cells with a usual count of " + MISS_MIN + " or more" : " cells with 5 or more aircraft") +
      " · " + hot.toLocaleString() + " in the top two classes";
    var a = document.getElementById("map-download"); a.href = "/data/gnss/" + state.day + ".json"; a.textContent = "Download " + state.day + " (JSON, ODbL)";
    var note = document.getElementById("map-day-note");
    note.textContent = d && d.daily ? "Automatic daily run, not reviewed by a person" : d && d.note ? d.note : "";
  }
  function hashFor() {
    var c = map.getCenter();
    return "#day=" + state.day + "&m=" + state.measure + (state.raw ? "&raw=1" : "") + (imagery.on ? "&img=esri" : "") + (radar.on ? "&rad=1" : "") +
           (state.hotShow ? "" : "&ht=0") + (state.spoofShow ? "&sp=1" : "") + (state.spsShow ? "&ss=1" : "") + (state.sps7 ? "&s7=1" : "") + (state.cygShow ? "&cy=1" : "") + (state.nisShow ? "&ni=1" : "") + (state.s6Show ? "&s6=1" : "") + (state.swmShow ? "&sw=1" : "") + (state.smapShow ? "&sm=1" : "") + (state.c2Show ? "&c2=1" : "") + (state.s1Show ? "&s1=1" : "") +
           (state.lsShow ? "&ls=1" : "") + (state.rtShow ? "&rt=1" : "") + (state.rnShow ? "&rn=1" : "") + (state.sdShow ? "&sd=1" : "") + (state.sxShow ? "&sx=1" : "") + (state.hour >= 0 ? "&hr=" + state.hour : "") + (state.sel && window.NFSelect ? "&sel=" + window.NFSelect.toHash(state.sel) : "") + (swx ? swx.hash() : "") + "&v=" + c.lat.toFixed(2) + "," + c.lng.toFixed(2) + "," + map.getZoom();
  }
  function writeHash() { if (state.day) history.replaceState(null, "", hashFor()); }

  // loaded days (last 12) and hex shapes (by H3 index, shared across days)
  var dayCache = {}, dayOrder = [], shapes = {};
  function fetchDay(day) {
    if (dayCache[day]) return dayCache[day];
    var p = fetch("/data/gnss/" + day + ".json").then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); });
    dayCache[day] = p; dayOrder.push(day);
    p.catch(function () { delete dayCache[day]; });
    while (dayOrder.length > 12) delete dayCache[dayOrder.shift()];
    return p;
  }
  function shapeOf(h) {
    var sh = shapes[h];
    if (!sh) {
      var bnd = h3.cellToBoundary(h), lo0 = 999, lo1 = -999;
      bnd.forEach(function (p) { if (p[1] < lo0) lo0 = p[1]; if (p[1] > lo1) lo1 = p[1]; });
      var mm = mercArr(bnd);
      sh = shapes[h] = { m: mm, mb: mercBox(mm), wrap: lo1 - lo0 > 180 };   // wrap: crosses the antimeridian (skipped)
    }
    return sh;
  }
  function prefetchAround(day) {
    var i = days.map(function (x) { return x.day; }).indexOf(day);
    [i - 1, i + 1].forEach(function (k) { if (days[k]) fetchDay(days[k].day).catch(function () {}); });
  }

  var layerIndex = {};                                 // days with spoofing / CYGNSS / NISAR files (data/<kind>/index.json)
  function pickDay(kind, day) {                        // the day's file, or for CYGNSS the newest day up to 3 days before
    var idx = layerIndex[kind] || [];
    var pick = idx.indexOf(day) >= 0 ? day : null;
    if (!pick && kind === "nisar" && idx.length) {     // NISAR files are snapshots of every site so far: the newest one
      var before = idx.filter(function (d) { return d <= day; });   // up to the day, else the oldest (it holds the history)
      pick = before.length ? before[before.length - 1] : idx[0];
    }
    if (!pick && (kind === "cygnss" || kind === "s6" || kind === "smap" || kind === "cosmic2" || kind === "limbs4" || kind === "roti" || kind === "sonde")) {   // they run days behind: the newest file up to 3 days before
      for (var k = 1; k <= 3 && !pick; k++) {
        var d = new Date(Date.parse(day + "T00:00:00Z") - k * 86400000).toISOString().slice(0, 10);
        if (idx.indexOf(d) >= 0) pick = d;
      }
    }
    if (!pick && (kind === "s1" || kind === "swarm")) {   // 28-day and 8-day windows: the newest file up to 7 days before
      for (var k1 = 1; k1 <= 7 && !pick; k1++) {
        var d1 = new Date(Date.parse(day + "T00:00:00Z") - k1 * 86400000).toISOString().slice(0, 10);
        if (idx.indexOf(d1) >= 0) pick = d1;
      }
    }
    return pick;
  }
  // layer-cache: begin (tests/test_map_layer_cache.mjs runs this block)
  // One request per layer file: loadLayers() runs again as each layer's index arrives (about a dozen times on
  // opening the page) and on every day, hour or layer change, so the file's promise is kept and shared. A file that
  // was missing or failed is asked for again next time; a kept file is read again after 10 minutes (today's files
  // grow during the day). At most 60 files are kept.
  var LAYER_KEEP_MS = 10 * 60 * 1000, LAYER_KEEP_MAX = 60, layerFiles = {}, layerFileOrder = [];
  function layerFile(url) {
    var now = Date.now(), hit = layerFiles[url];
    if (hit && now - hit.at < LAYER_KEEP_MS) return hit.p;
    var p = fetch(url).then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; });
    layerFiles[url] = { p: p, at: now };
    var at = layerFileOrder.indexOf(url); if (at >= 0) layerFileOrder.splice(at, 1);
    layerFileOrder.push(url);
    while (layerFileOrder.length > LAYER_KEEP_MAX) delete layerFiles[layerFileOrder.shift()];
    p.then(function (j) { if (j === null && layerFiles[url] && layerFiles[url].p === p) delete layerFiles[url]; });
    return p;
  }
  // layer-cache: end
  function layerFor(kind, day) {
    var pick = pickDay(kind, day);
    if (!pick) return Promise.resolve(null);
    return layerFile("/data/" + kind + "/" + pick + ".json");
  }
  // ---------- NISAR sites: repeat L-band emitter sites from nisar_rfi export (leads, not attribution)
  var NIS_WINDOW_DAYS = 30, NIS_MIN_RING_KM = 10, nisCache = { doc: null, day: null, list: [] };
  // A GPS L2 signature: a narrowband run at the L2 centre (1227.6 MHz, ±1 MHz: the L2C main lobe), or raised power
  // across the slice that contains L2 with no tone (the noise-jammer pattern of the broadband detector's positive
  // control). Tones elsewhere in the slice (1221, 1234, 1239 MHz...) and the upper slice are "other L-band":
  // air-surveillance radars share the band and recur at 1221 MHz at US radar sites.
  function l2Signature(d) {                            // same rule as nisar_rfi/sites.py signature()
    if ((d.runs_mhz || []).some(function (r) { return r[0] <= 1228.6 && r[1] >= 1226.6; })) return true;
    if (/band A broadband/.test(d.freq || "")) return true;
    return d.method === "broadband" && /A/.test(d.band || "");
  }
  function nisVisible() {                              // sites with a detection in the 30 days up to the selected day
    if (!state.nis || !state.day) return [];
    if (nisCache.doc === state.nis && nisCache.day === state.day) return nisCache.list;
    var end = Date.parse(state.day + "T23:59:59Z"), start = end - NIS_WINDOW_DAYS * 86400000;
    var inWin = function (t) { var x = Date.parse(t); return x > start && x <= end; };
    var list = [];
    (state.nis.sites || []).forEach(function (s) {
      var dets = (s.detections || []).filter(function (d) { return inWin(d.t); });
      if (!dets.length) return;
      var cov = (s.coverage || []).filter(function (c) { return inWin(c[0]); });
      list.push({ s: s, dets: dets, l2: dets.some(l2Signature), cov: cov,
                  unheard: (s.coverage_unheard || []).filter(inWin).length,   // passes in a mode that can't hear it
                  covered: cov.length, seen: cov.filter(function (c) { return c[1]; }).length,
                  partial: s.coverage_from && Date.parse(s.coverage_from) > start + 86400000,
                  last: dets[dets.length - 1].t });
    });
    nisCache = { doc: state.nis, day: state.day, list: list };
    return list;
  }
  var SPOOF_LINK_MIN = 3;                               // spoofed-to places with this many aircraft get a line to their aircraft
  function focusTarget() {                             // a link's st=lat,lon (Trends' "Map"): that place, framed with its aircraft
    var w = state.stWant; if (!w || !state.spoof || !state.spoof.targets) return;
    state.stWant = null;
    var best = null, bd = 15;
    state.spoof.targets.forEach(function (t, i) { var d = h3.greatCircleDistance([t[0], t[1]], w, "km"); if (d < bd) { bd = d; best = i; } });
    if (best === null) return;
    state.spoofFocus = best;
    var t = state.spoof.targets[best], pts = [[t[0], t[1]]];
    (t[9] || []).forEach(function (v) { pts.push(h3.cellToLatLng(v[0])); });
    if (pts.length > 1) map.fitBounds(pts, { padding: [60, 60], maxZoom: 6, animate: false });
  }
  function spoofAt(pt) {                               // the spoofed-to place within 9 px of a container point, or null
    if (!state.spoofShow || !state.spoof || !state.spoof.targets) return null;
    var best = null, bd = 81;
    state.spoof.targets.forEach(function (t, i) {
      var q = map.latLngToContainerPoint([t[0], t[1]]), d = (q.x - pt.x) * (q.x - pt.x) + (q.y - pt.y) * (q.y - pt.y);
      if (d < bd || (d === bd && best !== null && t[2] > state.spoof.targets[best][2])) { bd = d; best = i; }
    });
    return best;
  }
  function describeTarget(i) {                         // [lat, lon, aircraft, episodes, active, first, last, near, r90_km, victims]
    var t = state.spoof.targets[i];
    var lines = [["", "False position (spoofing) · " + (t[7] ? "near " + t[7] : ll2(t[0], t[1]))]];
    lines.push(["Aircraft shown here", t[2] + " (" + t[3] + " episode" + (t[3] === 1 ? "" : "s") + ", " + t[4] + " active)"]);
    if (t[5]) lines.push(["First", utcAndLocal(t[5])]);
    if (t[6] && t[6] !== t[5]) lines.push(["Last", utcAndLocal(t[6])]);
    var over = [];
    (t[9] || []).forEach(function (v) { var c = h3.cellToLatLng(v[0]), nm = v[2] ? "near " + v[2] : ll2(c[0], c[1]); if (over.indexOf(nm) < 0) over.push(nm); });
    lines.push(["Aircraft really were", over.length ? over.join("; ") : "not located"]);
    if (t[2] > 1 && t[8] !== null && t[8] !== undefined) lines.push(["Spread", "90% of these positions within " + t[8] + " km of the centre"]);
    lines.push(["", "Where receivers were told they were, not a transmitter site"]);
    return lines;
  }
  function spsClass(s) { return s <= 0 ? -1 : s >= 0.05 ? 3 : s >= 0.01 ? 2 : s >= 0.001 ? 1 : 0; }
  // ---------- spoofed share by region (H3 res 2): the day's rows or 7 days pooled, usual levels, where aircraft were shown
  var SPS_ALPHA = [0.12, 0.26, 0.42, 0.62], SENT_DRAW = 12, SENT_LABELS = 5;
  var LEVEL_TXT = { above: "Above usual", near: "Near usual", below: "Below usual" };
  var spsIdx = { doc: null, pooled: null, m: null };
  function spsPooled() { return !!(state.sps7 && state.sps && state.sps.share2_7); }
  function spsRows() { return state.sps ? (spsPooled() ? state.sps.share2_7 : state.sps.share2) || null : null; }
  function spsMap() {                                  // region -> [region, aircraft-hours, active aircraft-hours]
    var rows = spsRows(); if (!rows) return null;
    if (spsIdx.doc !== state.sps || spsIdx.pooled !== spsPooled()) {
      var m = {}; rows.forEach(function (c) { m[c[0]] = c; });
      spsIdx = { doc: state.sps, pooled: spsPooled(), m: m };
    }
    return spsIdx.m;
  }
  function spsLevels() { return !spsPooled() && state.sps && state.sps.level2 && Object.keys(state.sps.level2).length ? state.sps.level2 : null; }
  function spsTests(r2) {                              // announced US GPS test ids for a region above usual on this day
    var t = !spsPooled() && state.sps && state.sps.tests2 && state.sps.tests2[r2];
    return t && t.length ? t : null;
  }
  function sentFrom(r2) { return (state.sps && state.sps.sent2 && state.sps.sent2[r2]) || []; }
  function regionAt(ll) { var m = spsMap(), r = h3.latLngToCell(ll.lat, ll.lng, 2); return m && m[r] ? r : null; }
  function fmtNum(x) { return x % 1 ? x.toFixed(1) : String(x); }
  function regionLines(r2, short) {                    // tooltip lines for a region: share, against usual, where shown
    var m = spsMap(), c = m && m[r2], out = [], pooled = spsPooled();
    if (!c) return out;
    out.push(["Spoofed share" + (short ? " (region)" : "") + (pooled ? ", 7 days" : ""), fmtShare(c[2] / c[1]) + " of " + c[1].toLocaleString() + " aircraft-hours"]);
    var lv = spsLevels();
    if (lv && lv[r2]) out.push(["Against usual", LEVEL_TXT[lv[r2][1]] + ": " + c[2] + " spoofed aircraft-hours, usual " + fmtNum(lv[r2][0]) +
                                " (median of " + state.sps.level_days + " earlier days)"]);
    else if (lv && !c[2]) out.push(["Against usual", "none, as usual"]);
    else if (!pooled && !short && state.sps.share2) out.push(["Against usual", "not yet: needs 7 earlier days with regional shares"]);
    var tt = spsTests(r2);
    if (tt) out.push(["Announced test", "inside an announced US GPS test that day (FAA flight advisory " + tt.join(", ") +
                      "), whose area covers the region"]);
    var to = sentFrom(r2);
    if (to.length && state.sps.targets) {               // grouped by name: two clusters near one city read as one line
      var grp = [], byName = {};
      to.forEach(function (s) {
        var t = state.sps.targets[s[0]], nm = t[7] ? "near " + t[7] : ll2(t[0], t[1]), gp = byName[nm];
        if (!gp) { gp = byName[nm] = { nm: nm, from: 0, all: 0, n: 0 }; grp.push(gp); }
        gp.from = Math.max(gp.from, s[1]); gp.all += t[2]; gp.n++;
      });
      out.push(["Shown" + (pooled ? " on " + fmtDay(state.sps.day) : ""), grp.slice(0, 3).map(function (gp) {
        return gp.nm + (gp.n > 1 ? ", " + gp.n + " places" : "") + " (" + (gp.from >= gp.all ? gp.all + " aircraft" :
          "at least " + gp.from + " of the " + gp.all + " aircraft shown there") + ")";
      }).join("; ") + (grp.length > 3 ? "; " + (grp.length - 3) + " more" : "")]);
    }
    var un = state.sps.unplaced2 && state.sps.unplaced2[r2];
    if (un) out.push(["Not placeable", "at least " + un + " aircraft reported a spoofed speed with no false position"]);
    return out;
  }
  function describeRegion(r2) {
    var ll = h3.cellToLatLng(r2), w = where(ll[0], ll[1]);
    var lines = [["", "Region about 300 km across · " + w]].concat(regionLines(r2, false));
    lines.push(["", "Counted where the aircraft really were"]);
    if (sentFrom(r2).length) lines.push(["", state.spsFocus === r2 ? "Dashed lines: where these aircraft were shown" : "Click to draw where its aircraft were shown"]);
    return lines;
  }
  function fmtShare(s) { var p = 100 * s; return (p === 0 ? "0" : p < 0.1 ? p.toFixed(3) : p < 10 ? p.toFixed(1) : p.toFixed(0)) + "%"; }
  // ---------- space weather: limb S4 (COSMIC-2) and ground ROTI (IGS). Measurements with no usual level and no alert
  // level: limb S4 reads higher than a ground receiver's S4 and is never compared with ground S4 alert levels; ROTI is
  // a TEC fluctuation index, never an S4 value. The shading steps are display choices only.
  var LS_STEPS = [0.2, 0.4, 0.6, 0.9, 1.3], ROTI_STEPS = [0.25, 0.5, 1, 2];
  function lsLevel(v) { var k = 0; while (k < LS_STEPS.length && v >= LS_STEPS[k]) k++; return k; }
  function rotiLevel(v) { var k = 0; while (k < ROTI_STEPS.length && v >= ROTI_STEPS[k]) k++; return k; }
  // 1 Hz ROTI now (DLR IMPC, one-minute window): from 1-second data, so its numbers and steps do not compare with the
  // 30-second ROTI above. Display steps only. The layer shows the newest window, whatever day the map is on.
  var RN_STEPS = [0.3, 0.6, 1, 2];
  function rnLevel(v) { var k = 0; while (k < RN_STEPS.length && v >= RN_STEPS[k]) k++; return k; }
  function loadRn() {
    if (state.rn || state.rnBusy) return;
    state.rnBusy = true;
    fetch("/data/swx/roti_1hz.json", { cache: "no-cache" }).then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; })
      .then(function (j) {
        var end = j ? Date.parse(j.end) : NaN;
        state.rnBusy = false;                            // a window older than valid_for_s is no current reading, never drawn
        state.rn = j && j.cells && isFinite(end) && Date.now() - end < (j.valid_for_s || 5400) * 1000 ? j : { none: true, end: isFinite(end) ? j.end : null };
        layerNote(); layer.redraw();
      });
  }
  function rnWhen() {                                  // "03:53–03:54 UTC (9:53 PM–9:54 PM CST)" on its day
    var s = String(state.rn.start || state.rn.end), e = String(state.rn.end);
    return fmtDay(e.slice(0, 10)) + ", " + when(e.slice(0, 10), s.slice(0, 10) === e.slice(0, 10) ? mins(s.slice(11, 16)) : mins(e.slice(11, 16)), mins(e.slice(11, 16)))[1];
  }
  function rnCell(ll) {                                // the 2-degree cell that holds a point, or null
    if (!state.rnShow || !state.rn || !state.rn.cells) return null;
    var d = state.rn.cell_deg || 2, la = Math.floor(ll.lat / d) * d + d / 2, lo = Math.floor(((ll.lng + 540) % 360 - 180) / d) * d + d / 2;
    return state.rn.cells.filter(function (c) { return c[0] === la && c[1] === lo; })[0] || null;
  }
  function rnLines(c, head) {
    if (!c) return [];
    var out = head ? [["", "1 Hz ROTI cell, 2 degrees across · " + where(c[0], c[1])]] : [];
    out.push(["1 Hz ROTI (DLR)", c[3].toFixed(2) + ", the median of " + c[2] + " stations"]);
    out.push(["Window", rnWhen()]);
    if (head) out.push(["Read as", "a measured TEC fluctuation index: not an S4 value, and not comparable with the 30-second ROTI at fixed stations"]);
    return out;
  }
  function lsCell(r1) {
    if (!state.lsShow || !state.ls || !state.ls.cells) return null;
    if (state.ls.byCell === undefined || state.ls.byCellDay !== state.ls.day) {
      state.ls.byCell = {}; state.ls.byCellDay = state.ls.day;
      state.ls.cells.forEach(function (c) { state.ls.byCell[c[0]] = c; });
    }
    return state.ls.byCell[r1] || null;
  }
  function hourText(day, hr) { return when(day, hr * 60, hr * 60 + 59)[1]; }
  function solarText(lst) { if (lst == null) return ""; var m = Math.round(lst * 60) % 1440; return pad(Math.floor(m / 60)) + ":" + pad(m % 60); }
  function lsLines(r1, head) {
    var c = lsCell(r1); if (!c) return head ? null : [];
    var ll = h3.cellToLatLng(r1), out = [];
    if (head) out.push(["", "Limb S4 cell about 840 km across · " + where(ll[0], ll[1])]);
    out.push(["Limb S4 (95th pct)", c[1].toFixed(2) + ", highest hour" + (state.ls.day !== state.day ? " (" + fmtDay(state.ls.day) + ")" : "")]);
    out.push(["Hour", hourText(state.ls.day, c[2])]);
    if (c[3] != null) out.push(["Local solar time", "about " + solarText(c[3])]);
    out.push(["Values", c[5] + " ten-second values, " + c[6] + " link" + (c[6] === 1 ? "" : "s") + "; " + c[8] + " hour" + (c[8] === 1 ? "" : "s") + " with a value"]);
    if (c[4] != null && c[4] > 0) out.push(["Interference flag", Math.round(c[4] * 100) + "% of values" + (c[4] > 0.5 ? ": may be raised by interference" : "")]);
    if (head) out.push(["", "Measured along radio-occultation paths; reads higher than a ground receiver's S4"]);
    return out;
  }
  function rotiAt(pt) {                                // the ROTI station within 9 px of a container point
    if (!state.rtShow || !state.rt || !state.rt.stations) return null;
    var best = null, bd = 81;
    state.rt.stations.forEach(function (st) {
      if (!rotiVal(st)) return;
      var q = map.latLngToContainerPoint([st.lat, st.lon]), d = (q.x - pt.x) * (q.x - pt.x) + (q.y - pt.y) * (q.y - pt.y);
      if (d < bd) { bd = d; best = st; }
    });
    return best;
  }
  // a station's value for the map's hour (map-swx.js rotiPick): that hour's 95th percentile, or with no hour the day's highest
  function rotiVal(st) {
    var S = window.NFMapSwx;
    return S && S.rotiPick ? S.rotiPick(st, state.hour) : st && st.max_p95 != null ? { v: st.max_p95, hour: st.hour, whole: true } : null;
  }
  function describeRoti(st) {
    var day = state.rt.day, out = [["", "IGS station " + st.id + (st.place ? " · " + st.place : "")]];
    var pk = rotiVal(st) || { v: st.max_p95, hour: st.hour, whole: true };
    out.push(["ROTI (95th pct)", pk.v.toFixed(2) + " TECU/min, " + (pk.whole ? "highest hour" : "the hour chosen") + (day !== state.day ? " (" + fmtDay(day) + ")" : "")]);
    out.push(["Hour", hourText(day, pk.hour)]);
    if (!pk.whole && st.max_p95 != null) out.push(["Day's highest", st.max_p95.toFixed(2) + " TECU/min, " + hourText(day, st.hour)]);
    if (st.lst != null) out.push(["Local solar time", "about " + solarText(((st.lst + pk.hour - st.hour) % 24 + 24) % 24)]);   // lst is for the day's highest hour
    var hrs = st.p95.map(function (v, i) { return v == null ? null : [i, v]; }).filter(Boolean)
      .sort(function (a, b) { return b[1] - a[1]; }).slice(0, 4).sort(function (a, b) { return a[0] - b[0]; });
    out.push(["Highest hours (UTC)", hrs.map(function (x) { return pad(x[0]) + "h " + x[1].toFixed(2); }).join(", ")]);
    out.push(["Hours with values", st.hours + " of 24"]);
    out.push(["", "A TEC fluctuation index, not an S4 value; dashed ring: about 550 km"]);
    return out;
  }
  // ---------- weather balloons (radiosondes): tools/sonde_daily.py, from SondeHub (CC BY-SA 2.0). A launch ring per site,
  // a dot where a climbing sonde lost its GPS fix, a diamond where a spoofed sonde was told it was, dashed back to where
  // it last had a trusted fix (hollow when the false position kept moving: its median); a ring round a diamond: matched to an
  // aircraft spoofing cluster of about the same time (within 1 km, or the cluster's own 90% radius if larger).
  function sondeMarks() {
    if (!state.sd || !state.sd.flights) return [];
    if (state.sd.marks) return state.sd.marks;
    var out = [], sites = {};
    state.sd.flights.forEach(function (f, i) {
      var k = f.site;
      if (!sites[k]) { sites[k] = { kind: "launch", key: "L" + k, lat: f.launch_at[0], lon: f.launch_at[1], flights: [] }; out.push(sites[k]); }
      sites[k].flights.push(f);
      if (f.fix_loss && f.fix_loss.length) out.push({ kind: "loss", key: "F" + i, lat: f.fix_loss[0].at[0], lon: f.fix_loss[0].at[1], f: f });
      (f.spoofing || []).forEach(function (e, j) {
        if (e.type !== "spoofed") return;               // a held episode (frozen where the fix was lost) counts as jamming, not spoofing
        e.points.forEach(function (p, n) {
          if (!p.held) out.push({ kind: "spoof", key: "S" + i + "." + j + "." + n, lat: p.lat, lon: p.lon, f: f, e: e, p: p, before: e.before });
        });
        if (!e.points.length)                           // the false position kept moving: one hollow diamond at its median
          out.push({ kind: "spoof", key: "S" + i + "." + j + ".m", lat: e.false_at[0], lon: e.false_at[1], f: f, e: e, before: e.before,
                     p: { moving: true, frames: e.frames, gps_alt_m: (e.gps_alt_m[0] + e.gps_alt_m[1]) / 2, adsb: e.adsb } });
      });
    });
    state.sd.marks = out;
    return out;
  }
  function sondeAt(pt) {                               // the weather balloon mark within 9 px of a container point
    if (!state.sdShow) return null;
    var best = null, bd = 81;
    sondeMarks().forEach(function (m) {
      var q = map.latLngToContainerPoint([m.lat, m.lon]), d = (q.x - pt.x) * (q.x - pt.x) + (q.y - pt.y) * (q.y - pt.y);
      if (d <= bd) { bd = d; best = m; }                // later marks (losses, spoof points) win over the launch ring
    });
    return best;
  }
  function sondeFlightLine(f) {
    var cls = { clean: "clean", jammed: "GPS fix lost", spoofed: "spoofed", unusable: "too few frames", flagged: "flagged, track not read" }[f["class"]] || f["class"];
    return [f.sounding + " " + f.serial, cls + (f.jammed && f.spoofed ? " and GPS fix lost" : "") + ", top " + (f.max_alt_m / 1000).toFixed(1) + " km" +
      (f.top_sats != null ? ", " + f.top_sats + " satellites there" : "")];
  }
  function describeSonde(m) {
    var day = state.sd.day, out = [];
    if (m.kind === "launch") {
      var f0 = m.flights[0];
      out.push(["", "Weather balloon site " + f0.site_name + (f0.role === "control" ? " (control site)" : "") + " · " + fmtDay(day)]);
      m.flights.forEach(function (f) { out.push(sondeFlightLine(f)); });
      return out;
    }
    var f = m.f;
    out.push(["", "Weather balloon from " + f.site_name + (f.role === "control" ? " (control site)" : "")]);
    out.push(sondeFlightLine(f));
    if (m.kind === "loss") {
      var l = f.fix_loss[0];
      out.push(["GPS fix lost", l.start.slice(11, 16) + " UTC at about " + (l.onset_alt_m / 1000).toFixed(1) + " km (" + (l.onset_from === "pressure" ? "from its pressure" : "GPS") +
        "), " + l.sats_before + " satellites before, for " + Math.round(l.seconds / 60) + " min"]);
      if (f.fix_loss.length > 1) out.push(["Later losses", (f.fix_loss.length - 1) + ""]);
      out.push(["", "At that height its radio horizon is about " + Math.round(4.12 * Math.sqrt(l.onset_alt_m)) + " km"]);
      return out;
    }
    var e = m.e, p = m.p, ks = Object.keys(e.kinds).map(function (k) {
      return { pressure: "GPS height against its own pressure", cold_low: "stratospheric cold near the ground", warm_high: "warm air high up",
               jump: "a jump faster than any wind", frozen: "a frozen position while it climbed" }[k] || k; });
    out.push(["Told it was here", e.first.slice(11, 16) + "–" + e.last.slice(11, 16) + " UTC, " + p.frames + (p.moving ? " frames; the false position kept moving, this is its median" : " frames at this point") +
      ", GPS height " + (p.gps_alt_m / 1000).toFixed(1) + " km"]);
    if (m.before) {                                    // this point's own distance (an episode can hold several points)
      var R = Math.PI / 180, a1 = m.before[0] * R, a2 = m.lat * R, dl = (m.lon - m.before[1]) * R,
          dk = 6371 * Math.acos(Math.min(1, Math.sin(a1) * Math.sin(a2) + Math.cos(a1) * Math.cos(a2) * Math.cos(dl)));
      out.push(["Distance", (dk < 10 ? dk.toFixed(1) : Math.round(dk)) + " km from its last trusted fix"]);
    }
    if (e.pressure_alt_m) out.push(["Pressure says", (e.pressure_alt_m[0] / 1000).toFixed(1) + "–" + (e.pressure_alt_m[1] / 1000).toFixed(1) + " km"]);
    if (e.temp_c) out.push(["Temperature", e.temp_c[0] + " to " + e.temp_c[1] + " °C"]);
    out.push(["Why it is false", ks.join("; ")]);
    var km = function (d) { return d < 10 ? d.toFixed(1) : Math.round(d) + ""; };
    if (p.adsb) out.push(["Aircraft spoofing", p.adsb.matched ? (p.adsb.dist_km < 0.05 ? "inside" : "within " + km(p.adsb.dist_km) + " km of") + " a cluster (" + p.adsb.cluster_episodes +
      (p.adsb.cluster_episodes === 1 ? " episode" : " episodes") +
      (p.adsb.lead_min != null ? "; the balloon " + (p.adsb.lead_min >= 0 ? p.adsb.lead_min + " min before the first aircraft" : -p.adsb.lead_min + " min after the first aircraft") : "") + ")"
      : "nearest cluster " + km(p.adsb.dist_km) + " km away"]);
    out.push(["", "Dashed line: back to where it last had a trusted fix"]);
    return out;
  }
  function nisAt(pt) {                                 // the visible site within 9 px of a container point
    if (!state.nisShow || !state.nis) return null;
    var best = null, bd = 81;
    nisVisible().forEach(function (v) {
      var q = map.latLngToContainerPoint([v.s.lat, v.s.lon]), d = (q.x - pt.x) * (q.x - pt.x) + (q.y - pt.y) * (q.y - pt.y);
      if (d < bd) { bd = d; best = v; }
    });
    return best;
  }
  function utcAndLocal(t) {                            // "19 Oct 2026, 23:10 UTC (6:10 PM CDT)"
    var day = t.slice(0, 10), mins = +t.slice(11, 13) * 60 + +t.slice(14, 16), c = central(day, mins);
    return fmtDay(day) + ", " + t.slice(11, 16) + " UTC (" + c.time + (c.date !== c.utcDate ? " " + c.dateText : "") + " " + c.zone + ")";
  }
  var SLICES = { A: "1219–1239 MHz", B: "1291–1296 MHz" }, L2 = 1227.6;
  function freqSummary(dets) {                         // tone runs merged into ranges, plus any broadband slices
    var runs = [], broad = [];
    dets.forEach(function (d) {
      if (d.runs_mhz && d.runs_mhz.length) d.runs_mhz.forEach(function (r) { runs.push([r[0], r[1]]); });
      else (d.band || "").replace(/[^AB]/g, "").split("").forEach(function (b) { if (broad.indexOf(b) < 0) broad.push(b); });
    });
    runs.sort(function (a, b) { return a[0] - b[0]; });
    var merged = [];
    runs.forEach(function (r) {
      var m = merged[merged.length - 1];
      if (m && r[0] <= m[1] + 0.5) m[1] = Math.max(m[1], r[1]); else merged.push([r[0], r[1]]);
    });
    var parts = merged.slice(0, 3).map(function (m) {
      var txt = m[1] - m[0] < 0.05 ? m[0].toFixed(1) + " MHz" : m[0].toFixed(1) + "–" + m[1].toFixed(1) + " MHz";
      return txt + (m[0] <= L2 + 1 && m[1] >= L2 - 1 ? " (GPS L2)" : "");
    });
    if (merged.length > 3) parts.push((merged.length - 3) + " more");
    broad.forEach(function (b) { parts.push("broadband in " + SLICES[b]); });
    return parts.join("; ") || "not recorded";
  }
  function describeSite(v) {
    var s = v.s, area = (state.nis.areas || []).filter(function (a) {
      return a.bbox && s.lon >= a.bbox[0] && s.lon <= a.bbox[2] && s.lat >= a.bbox[1] && s.lat <= a.bbox[3];
    })[0];
    var tracks = s.geometries || [], dirs = tracks.map(function (x) { return x.slice(-1); });
    var lines = [["", "L-band emitter site (NISAR) · " + (where(s.lat, s.lon).indexOf("Near") === 0 ? where(s.lat, s.lon) : area ? area.name : where(s.lat, s.lon))]];
    lines.push(["Frequencies", freqSummary(v.dets)]);
    lines.push(["Signature", v.l2 ? "GPS L2 (at the L2 centre, or broadband across 1219–1239 MHz)" : "Other L-band, likely a radar"]);
    if (v.cov.length) lines.push(["Passes, oldest first", { strip: v.cov.map(function (c) { return c[1]; }) }]);
    if (v.cov.length && v.cov[0].length > 2) {        // aircraft cross-check (ODbL, adsb.lol): daily totals within 150 km
      var byDay = {};
      v.cov.forEach(function (c) {
        if (!c[2]) return;                             // no cell nearby with 5+ aircraft that day
        var dd = c[0].slice(0, 10), b = byDay[dd] || (byDay[dd] = { seen: false, jam: c[2][1] > 0 });
        if (c[1]) b.seen = true;
      });
      var on = 0, onJam = 0, off = 0, offJam = 0;
      Object.keys(byDay).forEach(function (dd) { var b = byDay[dd]; if (b.seen) { on++; if (b.jam) onJam++; } else { off++; if (b.jam) offJam++; } });
      lines.push(["Aircraft within 150 km", on + off === 0 ? "too few aircraft to say" :
        "GPS errors at jamming scale on " + onJam + " of " + on + " day" + (on === 1 ? "" : "s") + " NISAR saw it" +
        (off ? ", " + offJam + " of " + off + " day" + (off === 1 ? "" : "s") + " it didn't" : "")]);
    }
    lines.push(["Seen", v.seen + " of " + v.covered + " passes that could hear it in the " + NIS_WINDOW_DAYS + " days to " + fmtDay(state.day) +
                (v.partial ? " (counted from " + fmtDay(s.coverage_from.slice(0, 10)) + ")" : "") +
                (v.unheard ? "; " + v.unheard + " more passed over in a receive mode that can't pick up this signal" : "")]);
    lines.push(["Last seen", utcAndLocal(v.last)]);
    lines.push(["First seen", fmtDay(s.first_seen.slice(0, 10))]);
    lines.push(["Orbit tracks", tracks.length + (dirs.indexOf("A") >= 0 && dirs.indexOf("D") >= 0 ? " (ascending and descending)" : "")]);
    lines.push(["Position", ll2(s.lat, s.lon) + ", spread " + Math.round(s.spread_km || 0) + " km"]);
    if (s.declared && s.declared.length) {            // NGA navigational warnings within 400 km while the site was active
      lines.push(["Declared nearby", s.declared.slice(0, 3).map(function (w) {
        return w.id + ", " + w.activity.toLowerCase() + ", " + fmtDay((w.issued || "").slice(0, 10)) + " (" + w.km + " km)";
      }).join("; ") + (s.declared.length > 3 ? "; and " + (s.declared.length - 3) + " more" : "")]);
    }
    if (s.community && s.community.length) {          // public posts approved (links are in the data file)
      lines.push(["Community reports", s.community.map(function (c) {
        return c.author + ", " + fmtDay(c.date) + (c.same_sensor ? " (NISAR imagery)" : "");
      }).join("; ")]);
    }
    lines.push(["", "A lead, not attribution: something transmitted here inside NISAR's receive band"]);
    return lines;
  }
  function nearest(kind, day) {                        // the closest day that has a layer file, for the "none" note
    var t = Date.parse(day + "T00:00:00Z"), best = null;
    (layerIndex[kind] || []).forEach(function (d) {
      if (best === null || Math.abs(Date.parse(d + "T00:00:00Z") - t) < Math.abs(Date.parse(best + "T00:00:00Z") - t)) best = d;
    });
    return best ? " Nearest day with one: " + best + "." : "";
  }
  function spoofNote(s) {
    var txt = "Spoofing " + fmtDay(s.day) + ": " + s.active + " active episodes. Shading shows where spoofed aircraft really were; ";
    if (!s.targets) return txt + "crosses mark the 10 places their receivers were most often told they were.";
    txt += "crosses mark all " + s.targets.length + " places their receivers were told they were (bigger for more aircraft), with a dashed line " +
      "to where most of those aircraft were for places with " + SPOOF_LINK_MIN + " or more. Hover or click a cross for details. False positions are " +
      "not transmitter sites.";
    var un = s.unplaced || [], n = 0;
    un.forEach(function (u) { n += u[1]; });
    if (n) {
      var top = un[0], over = (top[3] || []).map(function (v) { return v[2]; }).filter(Boolean).slice(0, 3);
      txt += " A further " + n + " aircraft reported a spoofed speed but none of their false positions reached the archive, so they can't be " +
        "placed; most reported about " + top[0] + " kt" + (over.length ? ", in regions near " + over.join(", ") : "") + ".";
    }
    var z = s.zero_position;                           // left out at deploy (tools/spoof_site.py ZERO_KM)
    if (z && z.aircraft) txt += " " + z.aircraft + " aircraft reported a position of 0°, 0°, a default some receivers give without a fix rather " +
      "than a place, so it isn't drawn.";
    return txt;
  }
  function layerNote() {
    var note = document.getElementById("lyr-note"), parts = [];
    if (!note) return;
    if (state.spoofShow) parts.push(state.spoof ? spoofNote(state.spoof)
      : "No spoofing layer for this day (daily from 27 Oct 2026, plus 17 earlier days)." + nearest("spoof", state.day));
    if (state.spsShow) parts.push(state.sps && state.sps.share2 ? "Spoofed share " + (spsPooled() ? "over the 7 days to " + fmtDay(state.sps.day) +
      " (" + state.sps.share2_7_days.length + " day" + (state.sps.share2_7_days.length === 1 ? "" : "s") + " with data)" : fmtDay(state.sps.day)) +
      ": the share of aircraft-hours (each aircraft counted once an hour in each region) spent in active spoofing episodes, in regions about " +
      "300 km across with 10 or more aircraft-hours. Darker: 0.1%, 1% and 5% or more; outlined only: none seen. It counts where aircraft really " +
      "were, not where they were shown." + (spsLevels() ? " A bold dashed outline marks a region above its own usual level (at least twice its " +
      "median over the " + state.sps.level_days + " earlier days with regional shares, and 5 or more spoofed aircraft-hours over it); an " +
      "observation against the region's own normal, not a warning." : "") +
      (state.sps.tests2 && !spsPooled() ? " " + Object.keys(state.sps.tests2).length + " region" +
      (Object.keys(state.sps.tests2).length === 1 ? " above usual lies" : "s above usual lie") + " inside an announced US GPS test area that day " +
      "(FAA flight advisory; hover for the test)." : "") + " Hover a region for where its aircraft were shown; click to draw " +
      "lines there. On 12 held-out days, six quiet control regions stayed at 0.0023%, against 0.397% in the Middle East and 0.904% in the Baltic and " +
      "western Russia (detector v0.6; see Validation). Separate from jamming: a spoofed receiver can report good accuracy."
      : state.sps ? "No regional spoofed share in this day's file: it is published from 7 Nov 2026." + nearest("spoof", state.day)
      : "No spoofing file for this day." + nearest("spoof", state.day));
    if (state.cygShow) parts.push(state.cyg ? "CYGNSS " + state.cyg.day + ": " + state.cyg.raised_cells + " cells raised 1 dB or more (exposure within a beam a few hundred km wide, not a transmitter site; about 38°N to 38°S). Source: NASA CYGNSS L1 V3.2 (PO.DAAC), NASA open data."
      : "No CYGNSS file within 3 days of this day (CYGNSS runs about six days behind)." + nearest("cygnss", state.day));
    if (state.s6Show) parts.push(state.s6 ? "Sentinel-6 " + fmtDay(state.s6.day) + ": " + state.s6.raised_cells + " cells raised (score " +
      state.s6.threshold.toFixed(2) + " or more). Each cell, about 300 km across, is scored by how often the Sentinel-6A satellite's own GPS receiver " +
      "lost signal strength on all its links at once while it could see the cell, from up to 3,800 km away. Shading deepens with the score; outlined cells score 0.4 or more. It shows regions, not a transmitter site, " +
      "and reaches 66°N. Read it as a map of where interference usually is. It says little about this particular day: on 23 test days, an average of " +
      "the other days matched aircraft reports better than the day's own map did. It almost never marks Myanmar, where aircraft often find interference, " +
      "and it did not show the Gulf's spring 2026 rise (see Validation). Source: Copernicus Sentinel-6A (PO.DAAC); contains modified Copernicus Sentinel data."
      : "No Sentinel-6 file within 3 days of this day (it runs about three days behind)." + nearest("s6", state.day));
    if (state.swmShow) parts.push(state.swm ? "Swarm, " + state.swm.days.length + " days to " + fmtDay(state.swm.day) + ": " + state.swm.strong_cells +
      " cells where GPS signals were " + state.swm.strong_db + " dB or more weaker than usual (darker) and " + state.swm.raised_cells + " where they were " + state.swm.raised_db +
      " to " + state.swm.strong_db + " dB weaker. Each cell averages the passes of ESA's three Swarm satellites within " + state.swm.radius_km.toLocaleString() + " km, so it shows " +
      "regions, not a transmitter site. It measures added noise in the GPS bands (L1, L2 or both) and can't tell a jammer from a radar. Hatched cells are within " +
      state.swm.reach_km.toLocaleString() + " km of a strong area and can't be judged. Unmarked areas may still have weaker interference: in tests it missed the jamming aircraft " +
      "reported near Myanmar (see Validation). Data provided by the European Space Agency (ESA). © ESA " + state.swm.day.slice(0, 4) + "."
      : "No Swarm file within 7 days of this day (it runs about three days behind, and earlier days are only partly filled)." + nearest("swarm", state.day));
    if (state.c2Show) parts.push(state.c2 ? "COSMIC-2 " + fmtDay(state.c2.day) + ": " + state.c2.raised_cells + " cells raised (score " +
      state.c2.threshold.toFixed(2) + " or more). Each cell, about 300 km across, is scored by how often the interference index UCAR computes " +
      "for the COSMIC-2 satellites' GPS navigation antennas was raised while a satellite could see the cell, from up to 2,500 km away " +
      "(the forward antenna counts cells ahead, the backward one cells behind). Shading deepens with the score; outlined cells score 0.35 or more. " +
      "It covers about 45°S to 45°N and shows regions, not transmitter sites; north of the orbit (24°) a region can sit too far north or south. " +
      "Read it as a map of where interference usually is. It says little about this particular day: on 23 test days, an average of the other days " +
      "matched aircraft reports as well as the day's own map did. Its scores rose in the Gulf when aircraft were jammed there in 2026, but it also marks " +
      "the Gulf on most clean days. It misses most of the interference north of about 32°N (see Validation). " +
      "Source: UCAR COSMIC-2 (CDAAC), CC BY 4.0."
      : "No COSMIC-2 file within 3 days of this day (it runs about a day behind)." + nearest("cosmic2", state.day));
    if (state.lsShow) parts.push(state.ls ? "Limb S4 " + fmtDay(state.ls.day) + ": limb S4 measured along radio-occultation paths, which reads higher than a " +
      "ground receiver's S4. Each cell, about 840 km across, shows its highest hourly 95th percentile from the COSMIC-2 satellites' " +
      "on-board S4 (" + (state.ls.satellites || []).join(", ") + " delivered data), placed at the ray's lowest point; along the ray the place is " +
      "uncertain by up to about 2,000 km. Shading deepens at 0.2, 0.4, 0.6, 0.9 and 1.3: display steps, not alert levels, and never comparable " +
      "with ground S4 alert levels. Dashed outlines: most of that hour's values came while UCAR's interference index was raised. " +
      "Cells with no shading had too few values. About 45°S to 45°N. Checked against INGV eSWua ground receivers on 25 held-out days " +
      "(AUC 0.834; see Validation). Source: UCAR COSMIC-2 (CDAAC), CC BY 4.0."
      : "No limb S4 file within 3 days of this day (it runs about a day behind)." + nearest("limbs4", state.day));
    if (state.rtShow) parts.push(state.rt ? "Ground ROTI " + fmtDay(state.rt.day) + ": ROTI, a measured TEC fluctuation index at fixed stations, " +
      "in TECU/min: a proxy for ionospheric irregularities, not an S4 value and never read against S4 alert levels. Each dot is an IGS station " +
      (state.hour >= 0 ? "with its 95th percentile in the hour chosen (" + pad(state.hour) + ":00–" + pad(state.hour) + ":59 UTC" +
        (state.rt.day !== state.day ? " on " + fmtDay(state.rt.day) : "") + "; a station with no value in that hour is left off)"
        : "with its highest hourly 95th percentile") + "; larger, darker dots mark 0.25, 0.5, 1 and 2 TECU/min (display steps, not alert levels). " +
      "The dashed ring is about where its GPS and Galileo paths above 30° cross 350 km. Checked against INGV eSWua ground receivers on " +
      "25 held-out days (AUC 0.887; see Validation)." + ((state.rt.missing || []).length ? " Not posted in time: " + state.rt.missing.join(", ") + "." : "") +
      " Source: International GNSS Service (IGS) and the station operators, via BKG."
      : "No ROTI file within 3 days of this day (it runs about a day behind)." + nearest("roti", state.day));
    if (state.rnShow) parts.push(state.rn && state.rn.cells ? "1 Hz ROTI, " + rnWhen() + ": a measured TEC fluctuation index along " +
      "receiver-to-satellite paths, from the newest one-minute window in Noisefloor's file, whatever day the map shows. Each shaded cell, " +
      "2 degrees across, was seen by at least two stations and shows the median station (" + state.rn.cells.length + " cells from " +
      state.rn.links + " GPS links); darker is higher, and the steps are display choices, not alert levels. An unshaded cell has no reading, " +
      "which is not quiet. It is a proxy for ionospheric irregularities: not an S4 value, never read against S4 alert levels, and from " +
      "1-second data, so not comparable with the 30-second ROTI at IGS stations. " + state.rn.credit + " Licence: " + state.rn.licence + "."
      : state.rn ? "1 Hz ROTI: no current reading. Noisefloor's file has no one-minute window from the last 90 minutes" +
        (state.rn.end ? " (the newest ended " + String(state.rn.end).slice(11, 16) + " UTC on " + fmtDay(String(state.rn.end).slice(0, 10)) + ")" : "") +
        ". That is not a quiet reading." : "1 Hz ROTI: loading.");
    if (state.sdShow) parts.push(state.sd ? "Weather balloons " + fmtDay(state.sd.day) +
      (state.sd.partial ? " so far (to " + state.sd.through.slice(11, 16) + " UTC; the whole day replaces it the next morning)" : "") +
      ": " + state.sd.counts.flights + " radiosonde flights from " +
      state.sd.sites.filter(function (x) { return x.flights; }).length + " sites heard by SondeHub's receivers; " + (state.sd.counts.with_fix_loss || 0) +
      " lost their GPS fix while climbing (dots, with the height) and " + (state.sd.counts.spoofed || 0) + " spoofed (diamonds: where they were told they were, " +
      "dashed back to their last trusted fix, hollow where the false position kept moving; a ring: matched to an aircraft spoofing cluster of about the same time). " +
      "A sonde checks itself: its pressure, " +
      "temperature and climb rule out positions it can't have. Only sites SondeHub hears are shown (no Russian, Belarusian or Iranian sondes), " +
      "one or two flights a day each. See Validation. Source: SondeHub (sondehub.org) and its receiver operators, CC BY-SA 2.0."
      : "No weather balloon file within 3 days of this day." + nearest("sonde", state.day));
    if (state.sxShow && sxm) parts.push(state.sx === false ? "Weather balloon launch sites: the file could not be loaded." : sxm.note(state.sx));
    if (state.s1Show) parts.push(state.s1 ? "Sentinel-1, 28 days to " + fmtDay(state.s1.day) + ": shaded cells, about 110 km across, are where " +
      "the Copernicus Sentinel-1 radar satellites reported interference in their own band (C-band, 5.4 GHz) on at least a quarter of their passes; " +
      "darker means half or three quarters of passes. Cells passed over fewer than 4 times are left out. This band is not GPS: it shows radars " +
      "and other C-band transmitters, and it shows regions, not sites (a check against known radar sites failed; see Validation). " +
      "Source: Copernicus Sentinel-1, read through Microsoft Planetary Computer; contains modified Copernicus Sentinel data " + state.s1.day.slice(0, 4) + "."
      : "No Sentinel-1 file within 7 days of this day (each covers 28 days and runs about two days behind)." + nearest("s1", state.day));
    if (radar.on && state.day) parts.push("Radar imagery, " + fmtDay(state.day) + ": the Copernicus Sentinel-1 radar passes of that UTC day (VV, grey), " +
      "latest pass on top. Strong interference in the radar's own band (C-band, 5.4 GHz) shows as bright bands or stripes across a pass; " +
      "ships show as bright points. Sentinel-1 passes most places every few days, so many days have no pass over a given spot. " +
      "Source: Copernicus Sentinel-1 GRD, read through Microsoft Planetary Computer; contains modified Copernicus Sentinel data " + state.day.slice(0, 4) + ".");
    if (state.smapShow) parts.push(state.smap ? "SMAP, 7 days to " + fmtDay(state.smap.day) + ": " + (state.smap.sources || []).length +
      " stand-out cells (solid) where NASA's SMAP satellite flagged interference in the protected 1400–1427 MHz band on at least half its looks, " +
      "at least 50 points more often than the cells 100–300 km around, which are themselves quiet. Many are likely L-band radars: tested against the North Warning System's " +
      "long-range radars it picked out 10 of 14 (see Validation). Faint areas: the band is busy across the region, so single emitters " +
      "can't be told apart. This band is not GPS: it shows radars and other emitters, not jammers. Each cell is 36 km or more across. " +
      "Source: NASA SMAP L1C (NSIDC DAAC), NASA open data."
      : "No SMAP file within 3 days of this day." + nearest("smap", state.day));
    if (state.nisShow) {
      if (!state.nis) parts.push((layerIndex.nisar || []).length ? "Loading NISAR sites…" : "No NISAR file published yet.");
      else {
        var n = nisVisible().length, ar = state.nis.areas || [];
        var early = ar.length && ar.every(function (a) { return a.since && state.day < a.since; });
        parts.push("NISAR: " + n + " repeat L-band emitter site" + (n === 1 ? "" : "s") + " with a detection in the " + NIS_WINDOW_DAYS +
          " days to " + fmtDay(state.day) + (early ? " (NISAR history here starts later)" : "") + ". Leads, not attribution: " +
          "something transmitted inside NISAR's receive slices. Filled: a GPS L2 signature (a signal at the L2 centre, 1227.6 MHz, " +
          "or raised power across 1219–1239 MHz); open: other L-band signals, most likely radars. Rings show position spread; " +
          "the boxes in a tooltip show which passes saw the site. Validation so far: one positive control passed, no known jammer confirmed; positions roughly 3–39 km from known radars " +
          "(closer for sites seen from several orbits), not yet checked against a surveyed emitter. " +
          "Dashed boxes are the only areas it covers: " + ar.map(function (a) { return a.name + " (from " + fmtDay(a.since) + ")"; }).join(", ") +
          ". Source: NASA-ISRO NISAR (ASF DAAC), NASA open data.");
      }
    }
    if (swx) parts = parts.concat(swx.notes());
    note.textContent = parts.join(" ");
  }
  // ---------- the "Notable places" list under the map (map-hot.js); hidden with its layer
  var HOT_FIRST = 6;                                   // two rows of cards; the button shows the rest
  function renderHot() {
    var sec = document.getElementById("hot"); if (!sec || !hot) return;
    sec.hidden = !state.hotShow;
    if (!state.hotShow) return;
    var follows = hotFollows();
    document.getElementById("hot-day").textContent = fmtDay(state.day) + (follows ? ", hour containing " + hourText(state.day, state.hour)
      : state.hour >= 0 ? " (whole day" + (hasHours(state.day) && state.hotHr !== false ? ": loading the hour's places)" : ": no hour file for this day)") : "");
    var known = "hotspots" in layerIndex, shown = hotNow(),
        file = shown !== null ? shown : known && !pickDay("hotspots", state.day) ? null : undefined;
    var more = document.getElementById("hot-more"), n = hot.list(document.getElementById("hot-list"), document, shown, function (p) {
      state.hotFocus = p.rank; state.pinned = true; state.focus = null;
      map.setView([p.lat, p.lon], Math.max(map.getZoom(), 4.5), { animate: false });
      layer.redraw();
      var q = map.latLngToContainerPoint([p.lat, p.lon]);
      renderTip(hot.describe(p), q);
      mapEl.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "center" });
    }, state.hotAll ? 0 : HOT_FIRST);
    more.hidden = n <= HOT_FIRST;
    more.textContent = state.hotAll ? "Show the first " + HOT_FIRST : "Show all " + n + " places";
    var msg = document.getElementById("hot-empty");
    msg.textContent = n ? "" : file === undefined ? "Loading…" : hot.empty(document, file);
    msg.hidden = !!n;
  }
  var sxFile = null;                                   // sonde-sites.json: one file for every day (the newest scoring)
  function loadSondeSites() {
    sxFile = sxFile || fetch("/data/sonde-sites.json").then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); }).catch(function () { return false; });
    sxFile.then(function (j) { if (!state.sxShow) return; state.sx = j; layerNote(); layer.redraw(); });
  }
  function loadLayers(day) {
    if (state.spoofShow) layerFor("spoof", day).then(function (j) { if (state.day !== day) return; state.spoof = j; focusTarget(); layerNote(); layer.redraw(); });
    if (state.spsShow) layerFor("spoof", day).then(function (j) {
      if (state.day !== day) return;
      state.sps = j || false; layerNote(); renderLegend(); layer.redraw();
      if (state.measure === "spf") { renderStats(); renderTable(); }
    });
    if (state.cygShow) layerFor("cygnss", day).then(function (j) { if (state.day !== day) return; state.cyg = j; layerNote(); layer.redraw(); });
    if (state.nisShow) layerFor("nisar", day).then(function (j) { if (state.day !== day) return; state.nis = j; layerNote(); layer.redraw(); });
    if (state.s6Show) layerFor("s6", day).then(function (j) { if (state.day !== day) return; state.s6 = j; layerNote(); layer.redraw(); });
    if (state.swmShow) layerFor("swarm", day).then(function (j) { if (state.day !== day) return; state.swm = j; layerNote(); layer.redraw(); });
    if (state.c2Show) layerFor("cosmic2", day).then(function (j) { if (state.day !== day) return; state.c2 = j; layerNote(); layer.redraw(); });
    if (state.s1Show) layerFor("s1", day).then(function (j) { if (state.day !== day) return; state.s1 = j; layerNote(); layer.redraw(); });
    if (state.lsShow) layerFor("limbs4", day).then(function (j) { if (state.day !== day) return; state.ls = j; layerNote(); layer.redraw(); });
    if (state.rtShow) layerFor("roti", day).then(function (j) { if (state.day !== day) return; state.rt = j; layerNote(); layer.redraw(); });
    if (state.rnShow) loadRn();
    if (state.sdShow) layerFor("sonde", day).then(function (j) { if (state.day !== day) return; state.sd = j; layerNote(); layer.redraw(); });
    if (state.sxShow && !state.sx) loadSondeSites();
    if (state.smapShow) layerFor("smap", day).then(function (j) { if (state.day !== day) return; state.smap = j; layerNote(); layer.redraw(); });
    if (state.hotShow) layerFor("hotspots", day).then(function (j) { if (state.day !== day) return; state.hot = j; renderHot(); layer.redraw(); });
    loadHotHours(day);
    renderHot();
    if (swx) swx.load();
    layerNote();
    if (window.NFLayers) NFLayers.fresh(function (k) { return pickDay(k, day); }, day, function (k) { return k in layerIndex; });   // map-layers.js: each layer's data day
  }

  // ---------- the map's hour: one UTC hour of the day shown (state.hour, -1 the whole day; link key hr=), on every day.
  // Following it: the aircraft cells, on days with an hour file (recent event days; the 93 m measure only); ROTI stations
  // (that hour's 95th percentile); ICAO advisory areas in force in that hour and the day-night line (map-swx.js, through
  // attach's hour()). Every other layer stays daily, and the key says so.
  function hasHours(day) { return !!(hourIdx && hourIdx.days.indexOf(day) >= 0); }
  var hotHrCache = {};
  function loadHotHours(day) {                         // the day's notable places by hour (tools/hotspots.py), on hour-file days
    if (!state.hotShow || !hasHours(day) || (state.hotHr && state.hotHr.day === day)) return;
    if (!hotHrCache[day]) {
      hotHrCache[day] = fetch("/data/hotspots/hours/" + day + ".json").then(function (r) { return r.ok ? r.json() : false; }).catch(function () { return false; });
    }
    hotHrCache[day].then(function (j) {
      if (state.day !== day) return;
      state.hotHr = j && j.day === day ? j : false;
      if (state.hour >= 0) { state.hotFocus = null; renderHot(); renderLegend(); layer.redraw(); }
    });
  }
  function cellHour() { return state.hourData ? state.hourShown : -1; }   // the hour the cells show; -1: the day's cells
  function cellsDaily() { cells = dayCells; cellList = dayCellList; state.hourData = null; state.hourShown = -1; }
  function cellWhy() {                                // why the cells stay daily with an hour chosen ("" when they follow it)
    if (state.hour < 0 || cellHour() === state.hour || state.measure === "spf") return "";
    if (!hourIdx) return "loading the list of hour files";
    if (!hasHours(state.day)) return "no hour file for this day";
    if (state.measure !== "jam") return "the hour files carry the severe GPS error measure only";
    return "loading the hour file";
  }
  function fetchHours(day) {
    if (!hourCache[day]) {
      hourCache[day] = fetch("/data/hours/" + day + ".json").then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); });
      hourCache[day].catch(function () { delete hourCache[day]; });
    }
    return hourCache[day];
  }
  function hourReadout() {
    if (state.hour < 0 || !state.day) return "The whole day is shown. Choose an hour to see the aircraft cells (on days with an hour file), ROTI stations, " +
      "ICAO advisory areas and the day-night line for one UTC hour.";
    var h = cellHour(), s = h >= 0 && state.hourData.summary ? state.hourData.summary[h] : null, w = cellWhy();
    return "Hour containing " + hourText(state.day, state.hour) + (s ? " · " + s.bad.toLocaleString() + " of " + s.aircraft.toLocaleString() +
      " aircraft with severe GPS error (each counted once in every area of about 300 km it flew through)" : w ? " · aircraft cells: whole day, " + w : "");
  }
  function hourUI() {
    var bar = document.getElementById("map-hour"); if (bar) bar.value = String(state.hour);
    var on = document.getElementById("hr-on"), sl = document.getElementById("hr-slider");
    if (on && sl) { on.checked = state.hour >= 0; sl.disabled = state.hour < 0; if (state.hour >= 0) sl.value = state.hour; }
    var rd = document.getElementById("hr-read"); if (rd) rd.textContent = hourReadout();
  }
  function hourRefresh() {
    state.focus = null; state.pinned = false; tip.hidden = true;
    if (swx) swx.load();
    state.hotFocus = null; renderHot();
    layerNote(); layer.redraw(); renderLegend(); renderStats(); renderTable(); writeHash(); hourUI();
  }
  function setHour(h) {                               // from the bar, the slider or the link
    h = h >= 0 && h <= 23 ? Math.floor(h) : -1;
    if (h === state.hour) { hourUI(); return; }
    state.hour = h; hourRefresh(); hourCells();
  }
  function hourCells() {                              // the cells for the map's hour: that hour's where a file has it, else the day's
    var day = state.day, h = state.hour;
    if (!(h >= 0 && state.measure === "jam" && hasHours(day) && state.cellsDay === day)) {
      if (state.hourData) { cellsDaily(); hourRefresh(); } else { renderLegend(); hourUI(); }
      return;
    }
    if (cellHour() === h) return;
    fetchHours(day).then(function (j) {
      if (state.day !== day || state.cellsDay !== day || state.hour !== h || state.measure !== "jam") return;
      state.hourData = j; state.hourShown = h; cells = {}; cellList = [];
      (j.hours[h] || []).forEach(function (r) {
        var sh = shapeOf(r[0]);
        if (sh.wrap) return;
        var c = { h: r[0], d: [r[0], r[1], r[2], r[2], null, null], s: sh }; cells[r[0]] = c; cellList.push(c);
      });
      hourRefresh();
    }, function () { if (state.day === day && state.hourData) cellsDaily(); if (state.day === day) hourRefresh(); });
  }
  function loadDay(day) {
    if (state.hourData) cellsDaily();                // the hour stays; the new day's cells follow it once they are in
    hourUI();
    state.day = day; state.focus = null; state.pinned = false; tip.hidden = true; state.nisFocus = null;
    if (radar.on && radar.M) radar.M.showDay(day);
    state.spoof = null; state.sps = null; state.spoofFocus = null; state.spsFocus = null; state.cyg = null; state.nis = null; state.s6 = null; state.swm = null; state.smap = null; state.c2 = null; state.s1 = null; state.ls = null; state.rt = null; state.rtFocus = null; state.sd = null; state.sdFocus = null; state.hot = null; state.hotHr = null; state.hotFocus = null; loadLayers(day);
    state.ev = null; state.evFocus = null; state.evAll = { anom: false, burst: false }; state.evLoading = true;
    state.nt = null; renderNotams();
    notamDays().then(function (days) {
      if (days && days.indexOf(day) < 0) return null;  // no file for this day: don't ask (and log a 404)
      return fetch("/data/notams/" + day + ".json").then(function (r) { return r.ok ? r.json() : null; });
    }).catch(function () { return null; })
      .then(function (nt) { if (state.day !== day) return; state.nt = window.NFNotams ? NFNotams.shown(nt) : nt; renderNotams(); if (state.ntShow) layer.redraw(); });
    syncTimeline();
    fetch("/data/events/" + day + ".json").then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; })
      .then(function (ev) { if (state.day !== day) return; state.ev = ev; state.evLoading = false; renderEvents(); renderNotams(); layer.redraw(); renderSel(); });
    renderEvents();
    mapEl.classList.add("loading");
    return fetchDay(day).then(function (j) {
      if (state.day !== day) return;                  // a later choice won
      cells = {}; cellList = []; state.cellsDay = day;
      j.cells.forEach(function (d) {
        var sh = shapeOf(d[0]);
        if (sh.wrap) return;
        var c = { h: d[0], d: d, s: sh }; cells[d[0]] = c; cellList.push(c);
      });
      dayCells = cells; dayCellList = cellList; state.hourData = null; state.hourShown = -1;
      var cov = {}, c5 = {};                          // covered res-4 cells per res-2 area (every cell here has 3+ aircraft)
      j.cells.forEach(function (d) {
        if (d[1] >= 3) { var r = h3.cellToParent(d[0], 2); cov[r] = (cov[r] || 0) + 1; if (d[1] >= 5) c5[r] = (c5[r] || 0) + 1; }
      });
      state.thin = {}; state.cls = {};
      Object.keys(cov).forEach(function (r) {
        if (cov[r] < THIN_MIN) state.thin[r] = cov[r];
        state.cls[r] = (c5[r] || 0) < NC_MIN ? "not_covered" : cov[r] < THIN_MIN ? "thin" : "covered";
      });
      state.cal = (j.coverage && j.coverage.calibration) || {};     // calibration flags, from the day file (site_days.py)
      state.iu = (j.cols || []).indexOf("usual");
      document.getElementById("mp-chg-wrap").classList.toggle("off", state.iu < 0);
      document.querySelector('input[name="measure"][value="chg"]').disabled = state.iu < 0;
      state.iun = (j.cols || []).indexOf("usual_n");
      document.getElementById("mp-miss-wrap").classList.toggle("off", state.iun < 0);
      document.querySelector('input[name="measure"][value="miss"]').disabled = state.iun < 0;
      mapEl.classList.remove("loading");
      layer.redraw(); renderStats(); renderTable(); writeHash(); if (state.hist) drawHistory();
      hourUI(); hourCells(); renderSel();
      setTimeout(function () { prefetchAround(day); }, 300);
    });
  }

  // ---------- play through the days (waits for each day to load; any other control stops it)
  // "Play the 30 days to this day" starts 29 days back and stops on the day shown when Play was pressed; the hour
  // chosen (if any) stays on every day, as it does when stepping by hand.
  function setPlaying(on) {
    var wasOn = state.playing;
    state.playing = on;
    var b = document.getElementById("tl-play");
    b.textContent = on ? "❚❚" : "▶"; b.setAttribute("aria-pressed", on); b.setAttribute("aria-label", on ? "Pause" : "Play through the days");
    if (!on) { state.playEnd = -1; return; }
    if (wasOn) return;
    var i = dayIndex(state.day), span = document.getElementById("tl-span");
    if (span && span.value === "30" && i > 0) {
      state.playEnd = i;
      var start = Math.max(0, i - 29);
      document.getElementById("map-day").value = days[start].day;
      loadDay(days[start].day).then(function () { setTimeout(playStep, 900); }, function () { setPlaying(false); });
      return;
    }
    state.playEnd = -1;
    playStep();
  }
  function playStep() {
    if (!state.playing) return;
    var i = dayIndex(state.day), last = state.playEnd >= 0 ? state.playEnd : days.length - 1;
    if (i >= last) { setPlaying(false); return; }
    var next = days[i + 1].day;
    if (days[i + 2]) fetch("/data/gnss/" + days[i + 2].day + ".json");     // warm the cache for the step after
    document.getElementById("map-day").value = next;
    loadDay(next).then(function () { setTimeout(playStep, 900); }, function () { setPlaying(false); });
  }

  // ---------- click-for-history: the H3 resolution-3 area around a clicked hex, every day
  var histCache = {};
  function openHistory(h) {
    var r3 = h3.cellToParent(h, 3), r2 = h3.cellToParent(r3, 2);
    state.hist = { r3: r3, data: null };
    var sec = document.getElementById("hist");
    sec.hidden = false;
    document.getElementById("hist-sub").textContent = "Loading…";
    histImagery();
    document.getElementById("hist-chart").textContent = "";
    (histCache[r2] ? Promise.resolve(histCache[r2]) : fetch("/data/history/" + r2 + ".json").then(function (r) { return r.ok ? r.json() : null; }))
      .then(function (j) {
        histCache[r2] = j;
        if (!state.hist || state.hist.r3 !== r3) return;
        state.hist.data = j && j.areas[r3] ? { days: j.days, s: j.areas[r3] } : null;
        drawHistory();
      }).catch(function () { document.getElementById("hist-sub").textContent = "No history for this area in this build."; });
  }
  function histImagery() {                 // links to the providers' own imagery viewers for the area's centre and the day shown
    var hi = document.getElementById("hist-img");
    if (!hi || !window.NFImagery || !state.hist) return;
    var c = h3.cellToLatLng(state.hist.r3);
    hi.innerHTML = "Satellite imagery of this area (opens the provider's viewer): " + NFImagery.linksHtml(c[0], c[1], state.day, 8);
  }
  function drawHistory() {
    var hst = state.hist, box = document.getElementById("hist-chart"), sub = document.getElementById("hist-sub"), note = document.getElementById("hist-note");
    if (!hst) return;
    histImagery();
    if (!hst.data) { sub.textContent = "No history for this area in this build."; box.textContent = ""; note.textContent = ""; return; }
    var acc = emeasure() === "acc", s = hst.data.s, dd = hst.data.days, n = dd.length;
    var vals = dd.map(function (_, i) {
      var a = acc ? s.k[i] : s.a[i], b = acc ? s.kb[i] : s.b[i];
      return a >= (acc ? 10 : 20) ? 100 * b / a : null;
    });
    var have = vals.filter(function (v) { return v !== null; }), sorted = have.slice().sort(function (x, y) { return x - y; });
    var med = sorted.length ? sorted[Math.floor(sorted.length / 2)] : null, mx = sorted.length ? sorted[sorted.length - 1] : null;
    var evs = (s.ev && s.ev[acc ? "acc" : "jam"]) || [];
    var ci = dd.indexOf(state.day), cv = ci >= 0 ? vals[ci] : null;
    sub.textContent = "Around " + where(s.c[0], s.c[1], true) + " (an area of about 12,000 km² around the cell). " +
      (acc ? "Share of 10 m-capable aircraft below 10 m" : "Share of aircraft with severe GPS error") + ", per day; days with too little traffic are gaps.";
    var peakDay = mx !== null ? dd[vals.indexOf(mx)] : null;
    note.textContent = (med !== null ? "Median " + med.toFixed(1) + "%; highest " + mx.toFixed(1) + "% on " + peakDay + ". " : "") +
      (cv !== null ? "On " + state.day + ": " + cv.toFixed(1) + "%. " : "") +
      (evs.length ? evs.length + " day" + (evs.length === 1 ? "" : "s") + " with an anomaly event over this region (marked above the line; darker = larger)." : "No anomaly events over this region.") +
      " Click a point to open that day.";
    histImagery();
    // chart: one series, 2px line, crosshair tooltip, event marks, the selected day
    box.textContent = "";
    var NS = "http://www.w3.org/2000/svg", W = Math.max(300, box.clientWidth), H = 190, m = { l: 38, r: 12, t: 16, b: 24 };
    var iw = W - m.l - m.r, ih = H - m.t - m.b, ymax = Math.max(10, Math.ceil((mx || 0) / 10) * 10);
    var X = function (i) { return m.l + (n === 1 ? iw / 2 : iw * i / (n - 1)); }, Y = function (v) { return m.t + ih * (1 - v / ymax); };
    function el(name, attrs, parent) { var e = document.createElementNS(NS, name); for (var k in attrs) e.setAttribute(k, attrs[k]); if (parent) parent.appendChild(e); return e; }
    var svg = el("svg", { viewBox: "0 0 " + W + " " + H, width: W, height: H, role: "img", "aria-label": "Daily share for this area" });
    for (var k = 0; k <= 4; k++) {
      var gy = Y(ymax * k / 4);
      el("line", { x1: m.l, x2: W - m.r, y1: gy, y2: gy, class: "hgrid" }, svg);
      var t = el("text", { x: m.l - 6, y: gy + 4, "text-anchor": "end", class: "htext" }, svg); t.textContent = Math.round(ymax * k / 4) + "%";
    }
    [0, Math.floor((n - 1) / 2), n - 1].forEach(function (i, j) {
      if (n < 2 && j) return;
      var t = el("text", { x: X(i), y: H - 6, "text-anchor": j === 0 ? "start" : j === 2 ? "end" : "middle", class: "htext" }, svg); t.textContent = dd[i];
    });
    evs.forEach(function (e) { el("rect", { x: X(e[0]) - 1.5, y: 2, width: 3, height: 8, class: "hev l" + e[1] }, svg); });
    if (ci >= 0) el("line", { x1: X(ci), x2: X(ci), y1: m.t, y2: m.t + ih, class: "hcur" }, svg);
    var d = "", pen = false;
    vals.forEach(function (v, i) { if (v === null) { pen = false; return; } d += (pen ? "L" : "M") + X(i).toFixed(1) + " " + Y(v).toFixed(1); pen = true; });
    el("path", { d: d, class: "hline" }, svg);
    var dot = el("circle", { r: 4, class: "hdot", visibility: "hidden" }, svg);
    var hit = el("rect", { x: m.l, y: m.t, width: iw, height: ih, fill: "transparent", tabindex: 0 }, svg);
    var tipEl = document.getElementById("hist-tip");
    if (!tipEl) { tipEl = document.createElement("div"); tipEl.id = "hist-tip"; tipEl.className = "tl-tip"; tipEl.hidden = true; box.parentNode.appendChild(tipEl); }
    function at(ev) { var r = svg.getBoundingClientRect(); return Math.max(0, Math.min(n - 1, Math.round((ev.clientX - r.left - m.l) / (iw * r.width / W) * (n - 1)))); }
    hit.addEventListener("mousemove", function (ev) {
      var i = at(ev), v = vals[i], a = acc ? s.k[i] : s.a[i];
      var e = evs.filter(function (x) { return x[0] === i; })[0];
      tipEl.textContent = fmtDay(dd[i]) + " · " + (v === null ? "too little traffic" : v.toFixed(1) + "% of " + a + " aircraft") + (e ? " · anomaly event" : "");
      tipEl.hidden = false;
      var r = box.getBoundingClientRect(), p = box.parentNode.getBoundingClientRect();
      tipEl.style.left = Math.max(0, Math.min(ev.clientX - p.left + 10, p.width - tipEl.offsetWidth)) + "px";
      tipEl.style.top = (r.top - p.top - 4) + "px";
      if (v !== null) { dot.setAttribute("cx", X(i)); dot.setAttribute("cy", Y(v)); dot.setAttribute("visibility", "visible"); } else dot.setAttribute("visibility", "hidden");
    });
    hit.addEventListener("mouseleave", function () { tipEl.hidden = true; dot.setAttribute("visibility", "hidden"); });
    hit.addEventListener("click", function (ev) {
      var day = dd[at(ev)];
      if (dayIndex(day) >= 0 && day !== state.day) { document.getElementById("map-day").value = day; loadDay(day); }
    });
    box.appendChild(svg);
  }

  function refresh() { state.evFocus = null; layer.redraw(); renderLegend(); renderStats(); renderTable(); renderEvents(); renderTimeline(); writeHash(); }

  fetch("/data/standing.json").then(function (r) { return r.ok ? r.json() : null; }).then(function (j) {
    standingAll = j; layer.redraw();
  }).catch(function () { /* the map works without the standing list */ });
  fetch("/data/borders.json").then(function (r) { return r.json(); }).then(function (j) {
    borders = j.lines.map(function (l) { var mm = mercArr(l[1]); return { cls: l[0], m: mm, mb: mercBox(mm) }; });
    layer.redraw();
  }).catch(function () { /* the map works without borders */ });
  fetch("/data/places.json").then(function (r) { return r.json(); }).then(function (j) {
    places = j.places; areas = j.areas; layer.redraw();
    renderTable(); if (state.ev) renderEvents();         // tables name places once the list is in
    var dl = document.getElementById("map-search-list"), seen = {};
    areas.concat(places).forEach(function (p) {
      if (seen[p[0]]) return; seen[p[0]] = 1;
      var o = document.createElement("option"); o.value = p[0]; dl.appendChild(o);
    });
  }).catch(function () { /* the map works without labels */ });

  fetch("/data/hours/index.json").then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; })
    .then(function (j) { hourIdx = { days: (j && j.days) || [] }; hourUI(); if (state.cellsDay === state.day) hourCells(); renderSel(); if (state.day) { loadHotHours(state.day); renderHot(); } });
  (function () {                                      // the hour: a menu beside the day, and a switch and slider under the strip
    var bar = document.getElementById("map-hour"), on = document.getElementById("hr-on"), sl = document.getElementById("hr-slider"), t = null;
    if (bar && bar.options.length < 2) {
      for (var h = 0; h < 24; h++) { var o = document.createElement("option"); o.value = String(h); o.textContent = pad(h) + ":00–" + pad(h) + ":59 UTC"; bar.appendChild(o); }
    }
    if (bar) bar.addEventListener("change", function () { setHour(+bar.value); });
    if (!on || !sl) return;
    on.addEventListener("change", function () { setHour(on.checked ? +sl.value : -1); });
    sl.addEventListener("input", function () {
      document.getElementById("hr-read").textContent = "Hour containing " + hourText(state.day, +sl.value);
      clearTimeout(t); t = setTimeout(function () { setHour(+sl.value); }, 120);
    });
  })();
  ["spoof", "cygnss", "nisar", "s6", "swarm", "smap", "cosmic2", "s1", "limbs4", "roti", "sonde", "hotspots"].forEach(function (k) {
    fetch("/data/" + k + "/index.json").then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; })
      .then(function (j) { layerIndex[k] = (j && j.days) || []; if (state.day) loadLayers(state.day); });
  });
  Promise.all([fetch("/data/gnss/days.json").then(function (r) { return r.json(); }),
               fetch("/data/land.json").then(function (r) { return r.json(); })]).then(function (res) {
    days = res[0];
    res[1].features.forEach(function (f) {
      var polys = f.geometry.type === "MultiPolygon" ? f.geometry.coordinates : [f.geometry.coordinates];
      polys.forEach(function (poly) {
        var ring = poly[0], mm = mercArr(ring.map(function (p) { return [p[1], p[0]]; }));
        land.push({ m: mm, mb: mercBox(mm) });
      });
    });
    readColors();
    var sel = document.getElementById("map-day");
    var daily = days.slice().reverse();         // every day in its own month, newest first; the validated days also have a group
    var tested = days.filter(function (d) { return !d.daily; });
    var MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    var groups = [], seen = {};
    daily.forEach(function (d) {
      var m = d.day.slice(0, 7);
      if (!seen[m]) { seen[m] = []; groups.push([MONTHS[+m.slice(5, 7) - 1] + " " + m.slice(0, 4), seen[m]]); }
      seen[m].push(d);
    });
    groups.unshift(["Notable days (validated)", tested]);   // first, so they're easy to find among ~400 days
    groups.forEach(function (g) {
      if (!g[1].length) return;
      var og = document.createElement("optgroup"); og.label = g[0];
      g[1].forEach(function (d) {
        var o = document.createElement("option"); o.value = d.day;
        o.textContent = fmtDay(d.day) + (d.note ? " · " + d.note : ""); og.appendChild(o);
      });
      sel.appendChild(og);
    });
    var latest = days.length ? days[days.length - 1].day : null;          // days.json is sorted by day
    function fromHash() {
      var hp = {}; location.hash.replace(/^#/, "").split("&").forEach(function (kv) { var p = kv.split("="); if (p[0]) hp[p[0]] = decodeURIComponent(p[1] || ""); });
      state.measure = MEASURES[hp.m] ? hp.m : "jam"; state.raw = hp.raw === "1";
      var d = days.some(function (x) { return x.day === hp.day; }) ? hp.day : latest;
      sel.value = d;
      document.querySelectorAll('input[name="measure"]').forEach(function (r) { r.checked = r.value === state.measure; });
      document.getElementById("map-raw").checked = state.raw;
      document.getElementById("map-raw-wrap").hidden = state.measure !== "jam";
      if (hp.m === "chg") state.measure = "chg";
      var v = (hp.v || "").split(",").map(Number);
      state.view = v.length === 3 && v.every(function (x) { return isFinite(x); }) ? v : null;
      imagery.want = hp.img === "esri"; radar.want = hp.rad === "1";
      state.spoofShow = hp.sp === "1"; state.spsShow = hp.ss === "1" || state.measure === "spf"; state.sps7 = hp.s7 === "1"; state.cygShow = hp.cy === "1"; state.nisShow = hp.ni === "1"; state.s6Show = hp.s6 === "1"; state.swmShow = hp.sw === "1"; state.smapShow = hp.sm === "1"; state.c2Show = hp.c2 === "1"; state.s1Show = hp.s1 === "1";
      state.lsShow = hp.ls === "1"; state.rtShow = hp.rt === "1"; state.rnShow = hp.rn === "1"; state.sdShow = hp.sd === "1"; state.sxShow = hp.sx === "1"; state.hotShow = hp.ht !== "0";
      state.hour = /^([01]?[0-9]|2[0-3])$/.test(hp.hr || "") ? +hp.hr : -1;
      if (swx) swx.fromHash(hp);
      var st = (hp.st || "").split(",").map(Number);
      state.stWant = st.length === 2 && st.every(function (x) { return isFinite(x); }) ? st : null;
      if (state.stWant) state.spoofShow = true;
      state.selWant = window.NFSelect && hp.sel ? window.NFSelect.fromHash(hp.sel) : null;
      return d;
    }
    var day = fromHash();
    if (state.selWant) { state.sel = state.selWant; selShape(); }
    window.addEventListener("hashchange", function () {
      if (location.hash === hashFor()) return;         // our own replaceState
      var hrWas = state.hour, d = fromHash(), hrNow = state.hour; state.hour = hrWas; renderLegend();
      setImagery(imagery.want); setRadar(radar.want);
      if (state.view) map.setView([state.view[0], state.view[1]], state.view[2], { animate: false });
      if (d !== state.day) { state.hour = hrNow; loadDay(d); }
      else {
        refresh();
        if ((state.selWant && window.NFSelect.toHash(state.selWant)) !== (state.sel && window.NFSelect.toHash(state.sel))) setSel(state.selWant);
        setHour(hrNow);
        if (state.stWant) { if (state.spoof) { focusTarget(); layer.redraw(); } else loadLayers(d); }   // a new st= on the same day
      }
    });
    sel.addEventListener("change", function () { loadDay(sel.value); });
    document.querySelectorAll('input[name="measure"]').forEach(function (r) {
      r.addEventListener("change", function () {
        state.measure = r.value; document.getElementById("map-raw-wrap").hidden = state.measure !== "jam";
        if (state.hour >= 0) hourCells();              // the hour files carry the 93 m measure only: other measures show the day
        if (state.measure === "spf") {                 // the spoofing view turns on the regions and the false positions
          var load = !state.spsShow || !state.spoofShow;
          state.spsShow = state.spoofShow = true;
          document.getElementById("lyr-sps").checked = document.getElementById("lyr-spoof").checked = true;
          state.focus = null; state.pinned = false; tip.hidden = true;
          if (load) loadLayers(state.day);
        }
        refresh(); if (state.hist) drawHistory();
      });
    });
    document.getElementById("map-raw").addEventListener("change", function (e) { state.raw = e.target.checked; refresh(); });
    document.getElementById("ev-show").addEventListener("change", function (e) { state.evShow = e.target.checked; layer.redraw(); });
    var ntBox = document.getElementById("lyr-notams"), ntBox2 = document.getElementById("nt-show");   // the panel and the list
    function setNotams(on) { state.ntShow = on; ntBox.checked = ntBox2.checked = on; layer.redraw(); panelSummary(); }
    ntBox.addEventListener("change", function () { setNotams(ntBox.checked); });
    ntBox2.addEventListener("change", function () { setNotams(ntBox2.checked); });
    var tlResize;
    window.addEventListener("resize", function () { clearTimeout(tlResize); tlResize = setTimeout(renderTimeline, 150); });
    document.getElementById("hot-more").addEventListener("click", function () { state.hotAll = !state.hotAll; renderHot(); });
    [["ev-anom-more", "anom"], ["ev-burst-more", "burst"]].forEach(function (p) {
      document.getElementById(p[0]).addEventListener("click", function () {
        state.evAll[p[1]] = !state.evAll[p[1]]; state.evFocus = null; renderEvents(); layer.redraw();
      });
    });
    if (state.view) map.setView([state.view[0], state.view[1]], state.view[2], { animate: false });
    else map.setView([35, 15], window.innerWidth < 700 ? 1.5 : 2.5);
    map.on("moveend", writeHash);
    ["borders", "places", "areas", "thin", "standing"].forEach(function (k) {
      var box = document.getElementById("lyr-" + k);
      box.checked = layersOn[k];
      box.addEventListener("change", function () {
        layersOn[k] = box.checked;
        try { localStorage.setItem("nf-map-layers", JSON.stringify(layersOn)); } catch (e) { /* this visit only */ }
        layer.redraw();
      });
    });
    // satellite imagery (Esri World Imagery, imagery.js): offered only where /api/imagery returns a key
    var imgBox = document.getElementById("lyr-imagery"), imgNote = document.getElementById("map-img-note");
    function setImagery(on) {
      on = !!(on && imagery.key);
      if (on === imagery.on) return;
      imagery.on = on; imgBox.checked = on;
      if (on) {
        setRadar(false);                               // one imagery layer at a time
        imagery.layer = NFImagery.esriLayer(imagery.key, function () {
          imgNote.textContent = "Esri imagery isn't loading (the free monthly allowance may be used up).";
          imgNote.hidden = false;
        }).addTo(map);
      } else {
        if (imagery.layer) { map.removeLayer(imagery.layer); imagery.layer = null; }
        imgNote.hidden = true;
      }
      setMaxZoomNow(); layer.redraw(); writeHash(); panelSummary();
    }
    function setMaxZoomNow() { map.setMaxZoom(radar.on ? RADAR_MAX_ZOOM : imagery.on ? IMG_MAX_ZOOM : BASE_MAX_ZOOM); }
    // Sentinel-1 radar imagery for the selected day: Microsoft Planetary Computer, anonymous (imagery.js)
    var radBox = document.getElementById("lyr-radar"), radNote = document.getElementById("map-radar-note");
    var radScene = document.getElementById("map-radar-scene"), radMsg = "", radErr = false;
    function radarNote() {
      var low = radar.on && radar.M && map.getZoom() < radar.M.minZoom, t = radMsg || (low ? "Radar imagery shows from zoom " + radar.M.minZoom + ", about 100 km across. " : "");
      radNote.textContent = t; radNote.hidden = !t;
      radNote.classList.toggle("img-err", !!(radMsg && radErr));
      if (low && !radMsg) {
        var b = document.createElement("button");
        b.type = "button"; b.className = "linkish"; b.textContent = "Zoom in";
        b.addEventListener("click", function () { map.setZoom(radar.M.minZoom); });
        radNote.appendChild(b);
      }
      radScene.hidden = !radar.on || !radScene.textContent;
    }
    function setRadar(on) {
      on = !!(on && window.NFImagery && NFImagery.sentinel1Day);
      if (on === radar.on) return;
      if (on && !radar.M) radar.M = NFImagery.sentinel1Day(map, {
        status: function (t, isErr) { radMsg = t; radErr = isErr; radarNote(); },
        scene: function (t) { radScene.textContent = t; radarNote(); }
      });
      radar.on = on; radBox.checked = on;
      if (on) { if (imagery.on) setImagery(false); if (state.day) radar.M.showDay(state.day); }   // else loadDay shows it
      else if (radar.M) radar.M.hide();
      setMaxZoomNow(); radarNote(); layerNote(); layer.redraw(); writeHash(); panelSummary();
    }
    radBox.addEventListener("change", function () { setRadar(radBox.checked); });
    map.on("zoomend", radarNote);
    if (!window.NFImagery || !NFImagery.sentinel1Day) document.getElementById("lyr-radar-opt").hidden = true;
    if (radar.want) {
      setRadar(true);
      if (state.view && state.view[2] > BASE_MAX_ZOOM) map.setView([state.view[0], state.view[1]], state.view[2], { animate: false });
    }
    imgBox.addEventListener("change", function () { setImagery(imgBox.checked); });
    if (window.NFImagery) NFImagery.esriKey().then(function (k) {
      if (!k) return;
      imagery.key = k;
      document.getElementById("lyr-imagery-opt").hidden = false;
      if (imagery.want) {
        setImagery(true);
        if (state.view && state.view[2] > BASE_MAX_ZOOM) map.setView([state.view[0], state.view[1]], state.view[2], { animate: false });
      }
    });
    // on-map panel: a Leaflet control so clicks and scrolls inside it don't move the map
    var panel = document.getElementById("map-panel"), ptoggle = document.getElementById("mp-toggle");
    var pctl = L.control({ position: "topright" });
    pctl.onAdd = function () { L.DomEvent.disableClickPropagation(panel); L.DomEvent.disableScrollPropagation(panel); return panel; };
    pctl.addTo(map);
    function setPanel(open) { panel.classList.toggle("closed", !open); ptoggle.setAttribute("aria-expanded", open); }
    setPanel(false);                                     // closed on load: the map first; the button says what is on
    ptoggle.addEventListener("click", function () { setPanel(panel.classList.contains("closed")); });
    panel.addEventListener("change", function () { setTimeout(function () { panelSummary(); renderLegend(); }, 0); });
    // the key: on the map (bottom left), folded on a phone; it lists only what the map shows
    var keyEl = document.getElementById("map-key");
    if (keyEl) {
      var kctl = L.control({ position: "bottomleft" });
      kctl.onAdd = function () { L.DomEvent.disableClickPropagation(keyEl); L.DomEvent.disableScrollPropagation(keyEl); return keyEl; };
      kctl.addTo(map);
      keyEl.hidden = false;
      if (window.matchMedia && window.matchMedia("(max-width: 34rem)").matches) keyEl.open = false;
    }
    var spfAdded = [];                                   // spoofing layers the Spoofing button turned on, turned off again by GPS error
    document.getElementById("mb-gps").addEventListener("click", function () {
      if (state.measure !== "spf") return;
      pickMeasure("jam");
      spfAdded.forEach(function (id) { var b = document.getElementById(id); if (b.checked) { b.checked = false; b.dispatchEvent(new Event("change", { bubbles: true })); } });
      spfAdded = [];
    });
    document.getElementById("mb-spf").addEventListener("click", function () {
      if (state.measure === "spf") return;
      spfAdded = ["lyr-spoof", "lyr-sps"].filter(function (id) { return !document.getElementById(id).checked; });
      pickMeasure("spf");
    });
    panelSummary();
    document.getElementById("mp-prev").addEventListener("click", function () { setPlaying(false); stepTo(dayIndex(state.day) - 1, true); });
    document.getElementById("mp-next").addEventListener("click", function () { setPlaying(false); stepTo(dayIndex(state.day) + 1, true); });
    document.getElementById("tl-play").addEventListener("click", function () { setPlaying(!state.playing); });
    ["mp-prev", "mp-next", "map-day", "tl-span"].forEach(function (id) {
      document.getElementById(id).addEventListener("pointerdown", function () { setPlaying(false); });
    });
    [["spoof", "spoof"], ["sps", "sps"], ["cyg", "cyg"], ["nis", "nis"], ["s6", "s6"], ["swm", "swm"], ["smap", "smap"], ["c2", "c2"], ["s1", "s1"], ["ls", "ls"], ["rt", "rt"], ["sd", "sd"], ["sx", "sx"], ["hot", "hot"]].forEach(function (k) {
      var box = document.getElementById("lyr-" + k[0]);
      if (!box) return;
      box.checked = !!state[k[0] + "Show"];
      box.addEventListener("change", function () {
        state[k[0] + "Show"] = box.checked;
        if (!box.checked) state[k[1]] = null;
        if (k[0] === "sps") {
          state.spsFocus = null;
          if (!box.checked && state.measure === "spf") {   // no regions: back to the GPS-error view
            state.measure = "jam";
            document.querySelectorAll('input[name="measure"]').forEach(function (r) { r.checked = r.value === "jam"; });
            document.getElementById("map-raw-wrap").hidden = false;
            refresh();
          }
          renderLegend();
        }
        loadLayers(state.day); layer.redraw(); writeHash();
      });
    });
    var rnBox = document.getElementById("lyr-rn");     // 1 Hz ROTI now: read again each time it is switched on
    if (rnBox) {
      rnBox.checked = !!state.rnShow;
      rnBox.addEventListener("change", function () { state.rnShow = rnBox.checked; state.rn = null; loadLayers(state.day); layer.redraw(); writeHash(); });
    }
    if (swx) swx.attach({ day: function () { return state.day; }, hour: function () { return state.hour; }, isLatest: function () { return !!state.day && state.day === latest; },
                          changed: function () { layerNote(); renderLegend(); layer.redraw(); writeHash(); }, legend: renderLegend,
                          mercArr: mercArr, trace: trace, cp: cp, view: function () { return vw; }, time: utcAndLocal, fmtDay: fmtDay,
                          ll: function (x, y) { return map.containerPointToLatLng([x, y]); } });
    var s7 = document.getElementById("lyr-sps7");
    if (s7) {
      s7.checked = !!state.sps7;
      s7.addEventListener("change", function () {
        state.sps7 = s7.checked; state.spsFocus = null;
        if (s7.checked && !state.spsShow) { state.spsShow = true; document.getElementById("lyr-sps").checked = true; loadLayers(state.day); }
        layerNote(); refresh();
      });
    }
    var evBox = document.getElementById("lyr-events"), evBox2 = document.getElementById("ev-show");
    function setEvents(on) { state.evShow = on; evBox.checked = evBox2.checked = on; layer.redraw(); }
    evBox.addEventListener("change", function () { setEvents(evBox.checked); });
    evBox2.addEventListener("change", function () { setEvents(evBox2.checked); });
    document.getElementById("hist-close").addEventListener("click", function () { state.hist = null; document.getElementById("hist").hidden = true; });
    var search = document.getElementById("map-search");
    search.addEventListener("change", function () {
      var q = search.value.trim().toLowerCase(); if (!q) return;
      var a = areas.filter(function (x) { return x[0].toLowerCase() === q; })[0];
      if (a) { map.fitBounds([[a[1], a[3]], [a[2], a[4]]], { animate: false }); search.value = ""; return; }
      var p = places.filter(function (x) { return x[0].toLowerCase() === q; })[0] ||
              places.filter(function (x) { return x[0].toLowerCase().indexOf(q) === 0; })[0];
      if (p) { map.setView([p[1], p[2]], 6, { animate: false }); search.value = ""; }
    });
    var jump = document.getElementById("map-jump");
    jump.addEventListener("change", function () {
      var v = jump.value.split(",").map(Number);
      if (v.length === 3) map.setView([v[0], v[1]], v[2], { animate: false });   // instant: animations stall in hidden tabs
      jump.value = "";
    });
    if (window.NFLayers && NFLayers.sync) NFLayers.sync();   // the panel's open groups and View match the layers the link turned on
    layer.addTo(map); renderLegend();
    loadDay(day);
    renderTimeline();
    if (window.matchMedia) window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", function () { readColors(); refresh(); });
  });
})();
