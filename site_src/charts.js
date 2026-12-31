/* Noisefloor charts: small SVG renderer for /data/charts.json and /data/trend.json (ODbL, derived from adsb.lol).
   Lines get a crosshair tooltip; bars get per-mark tooltips. Values also appear in each chart's table view. */
(function () {
  "use strict";
  // The validation case charts moved to /validation; old /charts links to them follow.
  if (/^\/charts(\.html)?$/.test(location.pathname) && /^#(egnos|storm|bay|hotspots|types|nisar)$/.test(location.hash)) {
    location.replace("/validation" + location.hash);
    return;
  }
  var NS = "http://www.w3.org/2000/svg";
  var DATA = null, TREND = null;     // TREND: null while loading, false when this build has no daily data

  function el(name, attrs, parent) {
    var e = document.createElementNS(NS, name);
    for (var k in attrs) e.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(e);
    return e;
  }
  function txt(parent, x, y, s, cls, anchor) {
    var t = el("text", { x: x, y: y, "text-anchor": anchor || "start" }, parent);
    if (cls) t.setAttribute("class", cls);
    t.textContent = s;
    return t;
  }
  // Rough width of a label in px (IBM Plex Sans averages about 0.52 em a character; 0.55 leaves a margin), for keeping labels inside narrow charts.
  function textW(s, px) { return String(s).length * px * 0.55; }
  function cssVar(n) { return getComputedStyle(document.documentElement).getPropertyValue(n).trim(); }
  function niceMax(v) {
    if (!(v > 0)) return 1;
    var p = Math.pow(10, Math.floor(Math.log10(v))), m = v / p;
    return (m <= 1 ? 1 : m <= 2 ? 2 : m <= 2.5 ? 2.5 : m <= 5 ? 5 : 10) * p;
  }
  function parseHour(s) { // "2025-10-13T05Z"
    return new Date(Date.UTC(+s.slice(0, 4), +s.slice(5, 7) - 1, +s.slice(8, 10), +s.slice(11, 13)));
  }
  var MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  function utcLabel(d) { return d.getUTCDate() + " " + MON[d.getUTCMonth()] + " " + String(d.getUTCHours()).padStart(2, "0") + ":00 UTC"; }
  function central(d) {
    var TZ = window.TicTime ? window.TicTime.zone() : "America/Chicago", HC = window.TicTime && !window.TicTime.hour12() ? "h23" : "h12";
    try { return d.toLocaleString("en-US", { timeZone: TZ, hour: "numeric", minute: "2-digit", hourCycle: HC, timeZoneName: "short" }); }
    catch (e) { return ""; }
  }

  function tooltip(box) {
    var t = box.querySelector(".chart-tip");
    if (!t) { t = document.createElement("div"); t.className = "chart-tip"; t.hidden = true; box.appendChild(t); }
    return {
      show: function (x, y, title, rows) {
        t.textContent = "";
        var h = document.createElement("div"); h.className = "t"; h.textContent = title; t.appendChild(h);
        rows.forEach(function (r) {
          var row = document.createElement("div"); row.className = "r";
          if (r.color) { var i = document.createElement("i"); i.style.background = r.color; row.appendChild(i); }
          var b = document.createElement("b"); b.textContent = r.value; row.appendChild(b);
          var s = document.createElement("span"); s.textContent = r.label; row.appendChild(s);
          t.appendChild(row);
        });
        t.hidden = false;
        var w = box.clientWidth, tw = t.offsetWidth;
        t.style.left = Math.max(0, Math.min(x + 12, w - tw)) + "px";
        t.style.top = Math.max(0, y - t.offsetHeight - 10) + "px";
      },
      hide: function () { t.hidden = true; }
    };
  }

  // ---------- multi-series line chart over a shared x index
  function lineChart(box, o) {
    box.querySelectorAll("svg").forEach(function (s) { s.remove(); });
    var W = Math.max(300, box.clientWidth), H = o.height || 240, m = { l: 40, r: 14, t: 12, b: 26 };
    var iw = W - m.l - m.r, ih = H - m.t - m.b, n = o.x.length;
    var svg = el("svg", { viewBox: "0 0 " + W + " " + H, width: W, height: H, role: "img", "aria-label": o.aria });
    var ymax = o.yMax || niceMax(Math.max.apply(null, o.series.map(function (s) { return Math.max.apply(null, s.values.filter(function (v) { return v !== null; })); })));
    var X = function (i) { return m.l + (n === 1 ? iw / 2 : iw * i / (n - 1)); }, Y = function (v) { return m.t + ih * (1 - v / ymax); };
    var g = el("g", { class: "grid" }, svg);
    for (var k = 0; k <= 4; k++) {
      var v = ymax * k / 4, y = Y(v);
      el("line", { x1: m.l, x2: W - m.r, y1: y, y2: y }, g);
      txt(svg, m.l - 6, y + 4, (Math.round(v * 10) / 10) + (o.unit || ""), null, "end");
    }
    (o.bands || []).forEach(function (b) {
      el("rect", { x: X(b.from), y: m.t, width: Math.max(1, X(b.to) - X(b.from)), height: ih, fill: cssVar("--band") }, svg);
      if (b.label) txt(svg, X(b.from) + 4, m.t + 12, b.label, "lbl");
    });
    (o.refs || []).forEach(function (r) {
      el("line", { x1: m.l, x2: W - m.r, y1: Y(r.y), y2: Y(r.y), class: "ref" }, svg);
      txt(svg, W - m.r, Y(r.y) - 4, r.label, "lbl", "end");
    });
    (o.xTicks || []).forEach(function (t) {
      el("line", { x1: X(t.i), x2: X(t.i), y1: m.t + ih, y2: m.t + ih + 4, class: "axis" }, svg);
      txt(svg, X(t.i), H - 8, t.label, null, t.anchor || "middle");
    });
    el("line", { x1: m.l, x2: W - m.r, y1: m.t + ih, y2: m.t + ih, class: "axis" }, svg);
    o.series.forEach(function (s) {
      var d = "", pen = false;
      s.values.forEach(function (v, i) {
        if (v === null || v === undefined) { pen = false; return; }
        d += (pen ? "L" : "M") + X(i).toFixed(1) + " " + Y(Math.min(v, ymax)).toFixed(1); pen = true;
      });
      el("path", { d: d, fill: "none", stroke: s.color, "stroke-width": s.width || 2, "stroke-linejoin": "round", "stroke-linecap": "round" }, svg);
    });
    (o.marks || []).forEach(function (i) {          // hollow dots on the first series (e.g. low-coverage days)
      var v = o.series[0].values[i];
      if (v === null || v === undefined) return;
      el("circle", { cx: X(i), cy: Y(Math.min(v, ymax)), r: 4, fill: cssVar("--surface-chart"), stroke: o.series[0].color, "stroke-width": 2 }, svg);
    });
    var xh = el("line", { class: "xhair", y1: m.t, y2: m.t + ih, x1: -10, x2: -10, visibility: "hidden" }, svg);
    var dots = o.series.map(function (s) { return el("circle", { r: 4, fill: s.color, stroke: cssVar("--surface-chart"), "stroke-width": 2, visibility: "hidden" }, svg); });
    var hit = el("rect", { x: m.l, y: m.t, width: iw, height: ih, fill: "transparent", tabindex: 0 }, svg);
    var tip = tooltip(box);
    function at(i) {
      i = Math.max(0, Math.min(n - 1, i));
      xh.setAttribute("x1", X(i)); xh.setAttribute("x2", X(i)); xh.setAttribute("visibility", "visible");
      var rows = o.series.map(function (s, j) {
        var v = s.values[i];
        if (v === null || v === undefined) { dots[j].setAttribute("visibility", "hidden"); return { color: s.color, value: "–", label: s.name }; }
        dots[j].setAttribute("cx", X(i)); dots[j].setAttribute("cy", Y(Math.min(v, ymax))); dots[j].setAttribute("visibility", "visible");
        return { color: s.color, value: (Math.round(v * 10) / 10) + (o.unit || ""), label: s.name };
      });
      tip.show(X(i), Math.min.apply(null, o.series.map(function (s) { var v = s.values[i]; return v === null || v === undefined ? m.t + ih : Y(Math.min(v, ymax)); })), o.xTitle(i), rows.concat(o.xRows ? o.xRows(i) : []));
    }
    hit.addEventListener("pointermove", function (e) {
      var r = svg.getBoundingClientRect(); at(Math.round((e.clientX - r.left - m.l) / iw * (n - 1)));
    });
    hit.addEventListener("pointerleave", function () { tip.hide(); xh.setAttribute("visibility", "hidden"); dots.forEach(function (d) { d.setAttribute("visibility", "hidden"); }); });
    var cur = n - 1;
    hit.addEventListener("focus", function () { at(cur); });
    hit.addEventListener("keydown", function (e) {
      if (e.key === "ArrowRight") { cur = Math.min(n - 1, cur + 1); at(cur); e.preventDefault(); }
      if (e.key === "ArrowLeft") { cur = Math.max(0, cur - 1); at(cur); e.preventDefault(); }
    });
    hit.addEventListener("blur", function () { tip.hide(); xh.setAttribute("visibility", "hidden"); });
    box.insertBefore(svg, box.firstChild);
  }

  // ---------- thin columns (one series), optional shaded window
  function columnChart(box, o) {
    box.querySelectorAll("svg").forEach(function (s) { s.remove(); });
    var W = Math.max(300, box.clientWidth), H = o.height || 220, m = { l: 34, r: 10, t: 14, b: 26 };
    var iw = W - m.l - m.r, ih = H - m.t - m.b, n = o.values.length, step = iw / n, bw = Math.max(1, Math.min(24, step - 1));
    var ymax = niceMax(Math.max.apply(null, o.values)), Y = function (v) { return m.t + ih * (1 - v / ymax); };
    var svg = el("svg", { viewBox: "0 0 " + W + " " + H, width: W, height: H, role: "img", "aria-label": o.aria });
    var g = el("g", { class: "grid" }, svg);
    for (var k = 0; k <= 4; k++) { var v = ymax * k / 4; el("line", { x1: m.l, x2: W - m.r, y1: Y(v), y2: Y(v) }, g); txt(svg, m.l - 6, Y(v) + 4, String(Math.round(v)), null, "end"); }
    if (o.band) {
      el("rect", { x: m.l + o.band.from * step, y: m.t, width: (o.band.to - o.band.from) * step, height: ih, fill: cssVar("--band") }, svg);
      var bx = m.l + o.band.from * step + 4, right = W - m.r - 2, lw = textW(o.band.label, 12);
      if (bx + lw <= right) txt(svg, bx, m.t + 12, o.band.label, "lbl");
      else if (right - lw >= m.l) txt(svg, right, m.t + 12, o.band.label, "lbl", "end");      // narrow: end at the plot's edge
      else {                                                                                  // narrower: two lines
        var cut = o.band.label.indexOf(" ("), lines = cut > 0 ? [o.band.label.slice(0, cut), o.band.label.slice(cut + 1)] : [o.band.label];
        lines.forEach(function (s, k) { txt(svg, right, m.t + 12 + k * 14, s, "lbl", "end"); });
      }
    }
    var tip = tooltip(box);
    o.values.forEach(function (v, i) {
      var x = m.l + i * step + (step - bw) / 2, h = ih * v / ymax;
      if (v > 0) el("rect", { x: x, y: Y(v), width: bw, height: h, rx: Math.min(2, bw / 2), fill: o.color }, svg);
      var hit = el("rect", { x: m.l + i * step, y: m.t, width: Math.max(step, 6), height: ih, fill: "transparent" }, svg);
      hit.addEventListener("pointermove", function () { tip.show(x, Y(v), o.label(i), [{ color: o.color, value: String(v), label: o.unitLabel }]); });
      hit.addEventListener("pointerleave", function () { tip.hide(); });
    });
    (o.xTicks || []).forEach(function (t) { txt(svg, m.l + t.i * step + step / 2, H - 8, t.label, null, "middle"); });
    el("line", { x1: m.l, x2: W - m.r, y1: m.t + ih, y2: m.t + ih, class: "axis" }, svg);
    box.insertBefore(svg, box.firstChild);
  }

  // ---------- horizontal bars with a reference value
  function barChart(box, o) {
    box.querySelectorAll("svg").forEach(function (s) { s.remove(); });
    var W = Math.max(300, box.clientWidth), row = 30, m = { l: 64, r: 56, t: 8, b: 24 }, n = o.rows.length;
    var xmax = niceMax(Math.max.apply(null, o.rows.map(function (r) { return r.v; })));
    o.rows.forEach(function (r) {                    // widen the right margin until every value label ends inside the chart
      var over = m.l + (W - m.l - m.r) * r.v / xmax + 6 + textW(r.text, 12) - (W - 2);
      if (over > 0 && r.v > 0) m.r += over * xmax / r.v;
    });
    var H = m.t + m.b + n * row, iw = W - m.l - m.r, X = function (v) { return m.l + iw * v / xmax; };
    var svg = el("svg", { viewBox: "0 0 " + W + " " + H, width: W, height: H, role: "img", "aria-label": o.aria });
    var g = el("g", { class: "grid" }, svg);
    for (var k = 0; k <= 4; k++) { var v = xmax * k / 4; el("line", { x1: X(v), x2: X(v), y1: m.t, y2: H - m.b }, g); txt(svg, X(v), H - 6, v + (o.unit || ""), null, "middle"); }
    var tip = tooltip(box);
    o.rows.forEach(function (r, i) {
      var y = m.t + i * row + (row - 18) / 2, w = Math.max(2, X(r.v) - m.l);
      txt(svg, m.l - 8, y + 13, r.label, "lbl", "end");
      var p = "M" + m.l + " " + y + "H" + (m.l + w - 4) + "Q" + (m.l + w) + " " + y + " " + (m.l + w) + " " + (y + 4) + "V" + (y + 14) +
              "Q" + (m.l + w) + " " + (y + 18) + " " + (m.l + w - 4) + " " + (y + 18) + "H" + m.l + "Z";
      el("path", { d: p, fill: r.color || o.color }, svg);
      txt(svg, m.l + w + 6, y + 13, r.text, "lbl");
      var hit = el("rect", { x: 0, y: m.t + i * row, width: W, height: row, fill: "transparent" }, svg);
      hit.addEventListener("pointermove", function () { tip.show(m.l + w, y, r.label, r.tip); });
      hit.addEventListener("pointerleave", function () { tip.hide(); });
    });
    if (o.ref !== undefined) {
      el("line", { x1: X(o.ref), x2: X(o.ref), y1: m.t - 4, y2: H - m.b, class: "ref" }, svg);
      txt(svg, X(o.ref) + 4, m.t + 6, o.refLabel, "lbl");
    }
    box.insertBefore(svg, box.firstChild);
  }

  // ---------- the charts
  function dayTicks(times) {
    var ticks = [];
    times.forEach(function (t, i) { if (t.slice(11, 13) === "00") ticks.push({ i: i, d: parseHour(t) }); });
    var every = Math.ceil(ticks.length / Math.max(2, Math.floor(document.documentElement.clientWidth / 110)));
    return ticks.filter(function (t, k) { return k % every === 0; }).map(function (t) { return { i: t.i, label: t.d.getUTCDate() + " " + MON[t.d.getUTCMonth()] }; });
  }
  function hourTitle(t) { var d = parseHour(t); return utcLabel(d) + " · " + central(d); }

  var DRAW = {
    egnos: function (box) {
      var e = DATA.egnos, times = e.map(function (r) { return r.t; });
      var bands = [], start = null;
      e.forEach(function (r, i) {
        var on = r.state === "outage";
        if (on && start === null) start = i;
        if ((!on || i === e.length - 1) && start !== null) { bands.push({ from: start, to: on ? i : i - 1 }); start = null; }
      });
      lineChart(box, {
        aria: "Hourly share of 10 m-capable aircraft below 10 m accuracy in the EGNOS area, 9 to 25 October 2025, with its baseline",
        x: times, unit: "%", yMax: 100, bands: bands, refs: [{ y: 60, label: "outage threshold 60%" }],
        series: [{ name: "EGNOS area", values: e.map(function (r) { return r.share; }), color: cssVar("--series-1") },
                 { name: "Baseline (median of earlier days)", values: e.map(function (r) { return r.base; }), color: cssVar("--series-base"), width: 1.5 }],
        xTicks: dayTicks(times), xTitle: function (i) { return hourTitle(times[i]); }
      });
    },
    storm10: function (box) { stormChart(box, "acc10", "acc10_base", "10 m-capable aircraft below 10 m"); },
    storm93: function (box) { stormChart(box, "gross", "gross_base", "aircraft worse than 93 m"); },
    bay: function (box) {
      var b = DATA.bay, m0 = b[0].m;
      columnChart(box, {
        aria: "Aircraft with a GPS report worse than 93 m, per minute, over the Bay Area and Central Valley, 22 September 2026, 17:30 to 20:45 UTC",
        values: b.map(function (r) { return r.aircraft; }), color: cssVar("--series-1"), unitLabel: "aircraft with a 93 m-or-worse report",
        band: { from: 18 * 60 + 30 - m0, to: 20 * 60 + 29 - m0, label: "Announced GPS test (FAA)" },
        label: function (i) { var d = new Date(Date.UTC(2026, 8, 22, Math.floor(b[i].m / 60), b[i].m % 60)); return b[i].t + " · " + central(d); },
        xTicks: b.map(function (r, i) { return { i: i, m: r.m }; }).filter(function (r) { return r.m % 30 === 0; }).map(function (r) { return { i: r.i, label: b[r.i].t.replace("Z", "") }; })
      });
    },
    types: function (box) {
      var t = DATA.types.rows, HEAVY = { A359: 1, A35K: 1, A388: 1 };   // reported apart: a reporting artefact (verdict 43)
      barChart(box, {
        aria: "Over-representation of aircraft types among aircraft still degraded after leaving interference, 9 to 25 October 2025",
        rows: t.map(function (r) {
          var hv = HEAVY[r.type];
          return { label: r.type, v: r.ratio, text: r.ratio + "×" + (hv ? " (A350/A380)" : ""), color: hv ? cssVar("--series-base") : null,
                   tip: [{ color: hv ? cssVar("--series-base") : cssVar("--series-1"), value: r.ratio + "×",
                           label: hv ? "over-representation, most likely how this type reports accuracy" : "over-representation" },
                         { value: r.pe_share + "%", label: "of still-degraded aircraft-days" },
                         { value: r.all_share + "%", label: "of all aircraft-days" }] };
        }), color: cssVar("--series-1"), unit: "×", ref: 1, refLabel: "1× = share of traffic"
      });
    }
  };
  function stormChart(box, key, base, name) {
    var s = DATA.storm, times = s.map(function (r) { return r.t; });
    lineChart(box, {
      aria: "Hourly share of " + name + " over the northern US and southern Canada, 11 to 12 November 2025, against quiet days", height: 200,
      x: times, unit: "%", yMax: key === "acc10" ? 100 : 10,
      bands: [{ from: 24, to: 30 }],
      series: [{ name: "11–12 Nov 2025", values: s.map(function (r) { return r[key]; }), color: cssVar("--series-1") },
               { name: "Quiet days (16 and 22 Oct)", values: s.map(function (r) { return r[base]; }), color: cssVar("--series-base"), width: 1.5 }],
      xTicks: times.map(function (t, i) { return { i: i, h: +t.slice(11, 13) }; }).filter(function (x) { return x.h % 6 === 0; })
                   .map(function (x) { return { i: x.i, label: (x.h === 0 ? times[x.i].slice(8, 10) + " Nov " : "") + String(x.h).padStart(2, "0") + "Z" }; }),
      xTitle: function (i) { return hourTitle(times[i]); }
    });
  }
  function hotspots(container) {
    var names = Object.keys(DATA.hotspots);
    container.textContent = "";
    var ymax = 60;
    names.forEach(function (name) {
      var cell = document.createElement("div"), h = document.createElement("h4"), box = document.createElement("div");
      h.textContent = name; box.className = "chart"; cell.appendChild(h); cell.appendChild(box); container.appendChild(cell);
      var rows = DATA.hotspots[name], times = rows.map(function (r) { return r.day; });
      lineChart(box, {
        aria: "Daily share of aircraft with severe GPS error, " + name, height: 150, x: times, unit: "%", yMax: ymax,
        series: [{ name: name, values: rows.map(function (r) { return r.share; }), color: cssVar("--series-1") }],
        xTicks: [{ i: 0, label: "9 Oct", anchor: "start" }, { i: times.length - 1, label: "25 Oct", anchor: "end" }],
        xTitle: function (i) { return times[i] + " · " + rows[i].aircraft_hexes.toLocaleString() + " aircraft"; }
      });
    });
  }

  // ---------- daily hotspot trend: one small multiple per named area, one shared scale
  function dayLabel(s, year) {
    var d = new Date(Date.UTC(+s.slice(0, 4), +s.slice(5, 7) - 1, +s.slice(8, 10)));
    return d.getUTCDate() + " " + MON[d.getUTCMonth()] + (year ? " " + d.getUTCFullYear() : "");
  }
  function boxLabel(b) {
    function lat(v) { return Math.abs(v).toFixed(1) + "°" + (v >= 0 ? "N" : "S"); }
    function lon(v) { return Math.abs(v).toFixed(1) + "°" + (v >= 0 ? "E" : "W"); }
    return lat(b[0]) + "–" + lat(b[1]) + ", " + lon(b[2]) + "–" + lon(b[3]);
  }
  // the scale choice is a per-viewer convenience; storage can be blocked, so fall back to the shared default
  var trendOwnState = null;
  function trendOwn() {
    if (trendOwnState === null) {
      try { trendOwnState = localStorage.getItem("nf-trend-scale") === "own"; } catch (e) { trendOwnState = false; }
    }
    return trendOwnState;
  }
  function setTrendOwn(v) {
    trendOwnState = v;
    try { localStorage.setItem("nf-trend-scale", v ? "own" : "shared"); } catch (e) { /* this visit only */ }
  }
  // days with under half the area's usual aircraft-hexes (median of its previous 14 days with data, at least 7 of them
  // and a median of 200 or more): strong jamming can stop aircraft sending a position, so the share that day comes
  // from the aircraft that kept one
  function lowCoverage(ah) {
    var idx = [], pct = {}, prev = [];
    ah.forEach(function (v, i) {
      if (prev.length >= 7 && v !== null && v !== undefined) {
        var s = prev.slice().sort(function (a, b) { return a - b; }), k = s.length >> 1;
        var med = s.length % 2 ? s[k] : (s[k - 1] + s[k]) / 2;
        if (med >= 200 && v < 0.5 * med) { idx.push(i); pct[i] = Math.round(100 * v / med); }
      }
      if (v !== null && v !== undefined) { prev.push(v); if (prev.length > 14) prev.shift(); }
    });
    return { idx: idx, pct: pct };
  }

  // ---------- tables show the newest TABLE_DAYS days; a button saves every day the charts hold as a CSV file
  var TABLE_DAYS = 30, CSV = {};
  function saveCsv(key, credit) {
    if (!CSV[key]) return;
    var lines = CSV[key]().map(function (r) {
      return r.map(function (v) { v = v === null || v === undefined ? "" : String(v); return /[",\n]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v; }).join(",");
    });
    lines.push('"# ' + credit.replace(/"/g, '""') + '"');
    var a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([lines.join("\n") + "\n"], { type: "text/csv" }));
    a.download = "noisefloor-" + key + "-daily.csv";
    document.body.appendChild(a); a.click(); a.remove();
  }
  function trend() {
    var grid = document.getElementById("trend-grid"); if (!grid) return;
    var table = document.getElementById("trend-table");
    grid.textContent = ""; table.textContent = "";
    if (!TREND) {
      var p = document.createElement("p"); p.className = "small";
      p.textContent = TREND === false ? "No daily data in this build yet." : "Loading…"; grid.appendChild(p);
      swxPanels(TREND === false ? [] : null); return;
    }
    var V = trendView(), days = V.days, names = Object.keys(V.regions), all = [];
    document.getElementById("trend-range").textContent = ", " + dayLabel(days[0], true) + " to " + dayLabel(days[days.length - 1], true);
    names.forEach(function (n) { V.regions[n].share.forEach(function (v) { if (v !== null) all.push(v); }); });
    // shared: one scale for all, rounded up to the next 10%; own: per panel, next 10% and never below 10%, so a quiet
    // control isn't blown up into noise that looks like a signal
    var own = trendOwn();
    var shared = Math.max(20, Math.ceil(Math.max.apply(null, all.concat([0])) / 10) * 10);
    function scaleFor(r) {
      if (!own) return shared;
      var vals = r.share.filter(function (v) { return v !== null; });
      return Math.max(10, Math.ceil(Math.max.apply(null, vals.concat([0])) / 10) * 10);
    }
    document.getElementById("trend-own").checked = own;
    document.getElementById("trend-scale-note").textContent = own
      ? "Each panel has its own scale (shown on its axis), so compare levels with the table, not the line heights."
      : "All panels share one scale, so levels compare directly.";
    var ticks = [{ i: 0, label: dayLabel(days[0]), anchor: "start" }];
    if (days.length > 60) {                          // long ranges: a middle date, with years on all three
      var mid = Math.floor((days.length - 1) / 2);
      ticks = [{ i: 0, label: dayLabel(days[0], true), anchor: "start" }, { i: mid, label: dayLabel(days[mid], true) }];
      ticks.push({ i: days.length - 1, label: dayLabel(days[days.length - 1], true), anchor: "end" });
    } else if (days.length > 1) ticks.push({ i: days.length - 1, label: dayLabel(days[days.length - 1]), anchor: "end" });
    names.forEach(function (name) {
      var r = V.regions[name], cell = document.createElement("div"), h = document.createElement("h3"), box = document.createElement("div");
      h.textContent = name;
      if (r.box) h.title = boxLabel(r.box);
      box.className = "chart"; cell.appendChild(h); cell.appendChild(box); grid.appendChild(cell);
      var low = r.low;
      lineChart(box, {
        aria: "Daily share of aircraft with severe GPS error, " + name + (own ? ", own scale 0–" + scaleFor(r) + "%" : ""),
        height: 150, x: days, unit: "%", yMax: scaleFor(r),
        series: [{ name: name, values: r.share, color: cssVar("--series-1") }], xTicks: ticks, marks: low.idx,
        xTitle: function (i) {
          return dayLabel(days[i], true) + " · " + (r.aircraft_hexes[i] || 0).toLocaleString() + " aircraft" +
            (low.pct[i] !== undefined ? " (" + low.pct[i] + "% of usual: low coverage)" : "");
        },
        xRows: function (i) { return ungraded(r.unknown[i], r.aircraft_hexes[i]); }
      });
    });
    var thead = document.createElement("thead"), hr = document.createElement("tr");
    ["Day"].concat(names).forEach(function (s) { var th = document.createElement("th"); th.textContent = s; hr.appendChild(th); });
    thead.appendChild(hr); table.appendChild(thead);
    var tbody = document.createElement("tbody");
    CSV.trend = function () {
      return [["day"].concat(names.map(function (n) { return n + " (% of aircraft with severe GPS error)"; }))].concat(days.map(function (d, i) {
        return [d].concat(names.map(function (n) { return V.regions[n].share[i]; }));
      }));
    };
    days.slice(-TABLE_DAYS).reverse().forEach(function (d) {
      var i = days.indexOf(d), tr = document.createElement("tr"), td = document.createElement("td");
      td.textContent = d; tr.appendChild(td);
      names.forEach(function (n) {
        var v = V.regions[n].share[i], c = document.createElement("td"); c.className = "num";
        c.textContent = v === null || v === undefined ? "–" : v.toFixed(1) + "%"; tr.appendChild(c);
      });
      tbody.appendChild(tr);
    });
    table.appendChild(tbody);
    swxPanels(days, ticks);
  }

  // aircraft heard in the same cells whose accuracy is not known; the share leaves them out (tools/board.py unknown_share)
  function ungraded(unknown, graded) {
    if (!unknown) return [];
    var heard = unknown + (graded || 0);
    return [{ value: unknown.toLocaleString(), label: "more with unknown accuracy" + (heard >= 50 ? " (" + (100 * unknown / heard).toFixed(1) + "%)" : "") }];
  }

  // ---------- the days shown: every day, or the newest N (the "Days shown" control). Low-coverage days are judged on
  // the whole series first, so a short range keeps the marks its days have in the long one
  function trendView() {
    var sel = document.getElementById("trend-days"), keep = sel ? +sel.value || 0 : 0, n = TREND.days.length;
    var from = keep > 0 && keep < n ? n - keep : 0, regions = {};
    Object.keys(TREND.regions).forEach(function (name) {
      var r = TREND.regions[name], low = lowCoverage(r.aircraft_hexes), idx = [], pct = {};
      low.idx.forEach(function (i) { if (i >= from) { idx.push(i - from); pct[i - from] = low.pct[i]; } });
      regions[name] = { box: r.box, share: r.share.slice(from), aircraft_hexes: r.aircraft_hexes.slice(from), unknown: (r.unknown || []).slice(from), low: { idx: idx, pct: pct } };
    });
    return { days: TREND.days.slice(from), regions: regions };
  }

  // ---------- space weather for the same days: Kp, Hp30 and F10.7 under the daily panels, on their x axis.
  // /data/swx/history.json (GFZ Potsdam, from 2020) and, for days it does not hold yet, /data/swx/index.json (NOAA);
  // charts-swx.js joins the two. /data/swx/hp30-daily.json (GFZ Potsdam's Hpo index) is read on its own, so a
  // failure there empties only the Hp30 panel. The series are shown side by side: none is given as the reason for another.
  var SWX = null;                    // null while loading, false when the history file cannot be read
  var HP = null;                     // null while loading, false when the Hp30 file cannot be read
  // one step per day up to its highest value, with NOAA's G1 threshold as a dashed line on the Kp panel. The margins
  // and the x scale are lineChart's, so day i sits at the same x as in a daily panel of the same width.
  // o.value(row) and o.light(row) pick the bar's height and its lighter shade; o.yMax and o.ref (null for no line)
  // default to Kp's 9 and 5
  function kpChart(box, o) {
    box.querySelectorAll("svg").forEach(function (s) { s.remove(); });
    var W = Math.max(300, box.clientWidth), H = o.height || 150, m = { l: 40, r: 14, t: 12, b: 26 };
    var iw = W - m.l - m.r, ih = H - m.t - m.b, n = o.rows.length, ymax = o.yMax || 9, step = n > 1 ? iw / (n - 1) : iw / 4;
    var value = o.value || function (r) { return r.kp; }, light = o.light || function (r) { return r.kpFrom !== "gfz"; };
    var ref = o.ref === undefined ? 5 : o.ref, marks = [];
    for (var yv = 0; yv <= ymax; yv += 3) marks.push(yv);
    var svg = el("svg", { viewBox: "0 0 " + W + " " + H, width: W, height: H, role: "img", "aria-label": o.aria });
    var X = function (i) { return m.l + (n === 1 ? iw / 2 : iw * i / (n - 1)); }, Y = function (v) { return m.t + ih * (1 - v / ymax); };
    var g = el("g", { class: "grid" }, svg);
    marks.forEach(function (v) {
      el("line", { x1: m.l, x2: W - m.r, y1: Y(v), y2: Y(v) }, g);
      txt(svg, m.l - 6, Y(v) + 4, String(v), null, "end");
    });
    var d = { "swx-bar": "", "swx-bar swx-k-est": "" }, y0 = Y(0);
    o.rows.forEach(function (r, i) {
      var v = value(r);
      if (v === null) return;                      // a day without a value stays empty: a gap, not a zero
      var x0 = Math.max(m.l, X(i) - step / 2), x1 = Math.min(W - m.r, X(i) + step / 2);
      d[light(r) ? "swx-bar swx-k-est" : "swx-bar"] += "M" + x0.toFixed(1) + " " + y0 + "V" +
        Math.min(y0 - 1, Y(Math.min(v, ymax))).toFixed(1) + "H" + x1.toFixed(1) + "V" + y0 + "Z";
    });
    Object.keys(d).forEach(function (c) { if (d[c]) el("path", { d: d[c], class: c }, svg); });
    if (ref !== null) el("line", { x1: m.l, x2: W - m.r, y1: Y(ref), y2: Y(ref), class: "swx-refline" }, svg);
    (o.xTicks || []).forEach(function (t) {
      el("line", { x1: X(t.i), x2: X(t.i), y1: m.t + ih, y2: m.t + ih + 4, class: "axis" }, svg);
      txt(svg, X(t.i), H - 8, t.label, null, t.anchor || "middle");
    });
    el("line", { x1: m.l, x2: W - m.r, y1: m.t + ih, y2: m.t + ih, class: "axis" }, svg);
    var xh = el("line", { class: "xhair", y1: m.t, y2: m.t + ih, x1: -10, x2: -10, visibility: "hidden" }, svg);
    var hit = el("rect", { x: m.l, y: m.t, width: iw, height: ih, fill: "transparent", tabindex: 0 }, svg);
    var tip = tooltip(box);
    function at(i) {
      i = Math.max(0, Math.min(n - 1, i));
      var v = value(o.rows[i]);
      xh.setAttribute("x1", X(i)); xh.setAttribute("x2", X(i)); xh.setAttribute("visibility", "visible");
      tip.show(X(i), v === null ? m.t + ih : Y(Math.min(v, ymax)), o.xTitle(i), o.tip(i));
    }
    function off() { tip.hide(); xh.setAttribute("visibility", "hidden"); }
    hit.addEventListener("pointermove", function (e) {
      var r = svg.getBoundingClientRect();     // the drawing is scaled to its box, so the pointer is put on its scale first
      at(n === 1 ? 0 : Math.round(((e.clientX - r.left) * W / r.width - m.l) / iw * (n - 1)));
    });
    hit.addEventListener("pointerleave", off);
    var cur = n - 1;
    hit.addEventListener("focus", function () { at(cur); });
    hit.addEventListener("keydown", function (e) {
      if (e.key === "ArrowRight") { cur = Math.min(n - 1, cur + 1); at(cur); e.preventDefault(); }
      if (e.key === "ArrowLeft") { cur = Math.max(0, cur - 1); at(cur); e.preventDefault(); }
    });
    hit.addEventListener("blur", off);
    box.insertBefore(svg, box.firstChild);
  }
  // the Hp30 panel, from its own file; returns its rows, or null when there is nothing to put in the table and credit
  function hpPanel(days, ticks, S, say) {
    var hb = document.getElementById("swx-hp"), legend = document.getElementById("swx-hp-legend"); if (!hb) return null;
    hb.querySelectorAll("svg, p").forEach(function (x) { x.remove(); });
    if (legend) legend.style.display = "none";
    if (!S || HP === false) { say([hb], "The Hp30 file could not be read, so this panel is empty. The rest of the page is not affected."); return null; }
    if (!days || !HP) { say([hb], "Loading…"); return null; }
    if (!days.length) { say([hb], "No daily data in this build yet."); return null; }
    var rows = S.hpRows(days, HP), c1 = cssVar("--series-1");
    var sum = S.hpSummary(rows);
    if (!sum.days) { say([hb], "The file has no Hp30 for these days."); return null; }
    if (legend && sum.partial.length) legend.style.display = "";   // only when a lighter bar is drawn
    var top = S.hpTop(Math.max.apply(null, rows.map(function (r) { return r.max === null ? 0 : r.max; })));
    kpChart(hb, {
      aria: "Highest half-hourly Hp30 of each UTC day, " + dayLabel(days[0], true) + " to " + dayLabel(days[days.length - 1], true) +
        ", on a scale from 0 to " + top + ". Hp30 has no upper limit and is not given a NOAA G level",
      height: 150, rows: rows, xTicks: ticks, yMax: top, ref: null,
      value: function (r) { return r.max; }, light: function (r) { return !r.complete; },
      xTitle: function (i) { var nt = S.hpNote(rows[i]); return dayLabel(days[i], true) + (nt ? " · " + nt : ""); },
      tip: function (i) {
        var r = rows[i];
        if (r.max === null) return [{ color: c1, value: "–", label: "no Hp30 in the file" }];
        var out = [{ color: c1, value: r.max.toFixed(2), label: "highest Hp30" }];
        if (r.mean !== null) out.push({ value: r.mean.toFixed(2), label: "mean Hp30" });
        return out;
      }
    });
    return rows;
  }
  function swxPanels(days, ticks) {  // days and ticks are the daily panels' own, so all of them share one date axis
    var kb = document.getElementById("swx-kp"), fb = document.getElementById("swx-f107"); if (!kb || !fb) return;
    var table = document.getElementById("swx-table"), credit = document.getElementById("swx-credit"), S = window.NFTrendSwx;
    var det = table.closest("details"), legend = document.getElementById("swx-kp-legend");
    [kb, fb].forEach(function (b) { b.querySelectorAll("svg, p").forEach(function (x) { x.remove(); }); });
    table.textContent = ""; credit.textContent = ""; if (det) det.hidden = true;
    if (legend) legend.style.display = "none";       // the legend shows only with a drawn Kp panel
    function say(boxes, s) {
      boxes.forEach(function (b) { var p = document.createElement("p"); p.className = "small"; p.textContent = s; b.appendChild(p); });
    }
    function add(s) { credit.appendChild(document.createTextNode(s)); }
    function link(href, s) { var a = document.createElement("a"); a.href = href; a.textContent = s; credit.appendChild(a); }
    function daySpan(a, b) { return a === b ? dayLabel(a, true) : dayLabel(a, true) + " to " + dayLabel(b, true); }
    var hp = hpPanel(days, ticks, S, say), hpBy = {};
    (hp || []).forEach(function (r) { hpBy[r.day] = r; });
    function hpCredit() {            // the Hp30 file's own source line; written with or without the Kp and F10.7 one
      if (!hp) return;
      var hs = HP.source || {}, hsum = S.hpSummary(hp), by = [hs.publisher, hs.licence].filter(Boolean).join("; ");
      add(credit.firstChild ? " Hp30: " : "Hp30 source: ");
      if (/^https:\/\//.test(hs.url || "")) link(hs.url, "GFZ Potsdam's Hpo index"); else add("GFZ Potsdam's Hpo index");
      add((by ? " (" + by + ")" : "") + ". " + (hs.credit ? hs.credit + ". " : ""));
      add("The newest values are GFZ's nowcast, which it revises later. ");
      if (hsum.partial.length) add(daySpan(hsum.partial[0], hsum.partial[hsum.partial.length - 1]) +
        (hsum.partial.length === 1 ? " has" : " have") + " fewer than 48 values in the file, so the highest is of those it has. ");
      add("File: "); link("/data/swx/hp30-daily.json", "hp30-daily.json"); add(".");
    }
    if (!S || SWX === false) { say([kb, fb], "The space weather file could not be read, so this panel is empty. The rest of the page is not affected."); hpCredit(); return; }
    if (!days || !SWX) { say([kb, fb], "Loading…"); return; }
    if (!days.length) { say([kb, fb], "No daily data in this build yet."); return; }
    var rows = S.rows(days, SWX.history, SWX.index), sum = S.summary(rows), c1 = cssVar("--series-1");
    var span = dayLabel(days[0], true) + " to " + dayLabel(days[days.length - 1], true);
    function title(i, key) { var nt = S.note(rows[i], key); return dayLabel(days[i], true) + (nt ? " · " + nt : ""); }
    if (!sum.kpDays) say([kb], "The file has no Kp for these days.");
    else if (legend) legend.style.display = "";
    if (sum.kpDays) kpChart(kb, {
      aria: "Highest 3-hour Kp of each UTC day, " + span + ", with a dashed line at Kp 5. NOAA's G1 level begins just below it, at Kp 5\u2212, written 4.67",
      height: 150, rows: rows, xTicks: ticks, xTitle: function (i) { return title(i, "kp"); },
      tip: function (i) {
        var r = rows[i];
        if (r.kp === null) return [{ color: c1, value: "–", label: "no Kp in the file" }];
        var out = [{ color: c1, value: r.kp.toFixed(2), label: "highest Kp" }];
        if (S.gLabel(r.g)) out.push({ value: S.gLabel(r.g), label: "NOAA's level" });
        return out;
      }
    });
    if (!sum.f107Days) say([fb], "The file has no F10.7 for these days.");
    else lineChart(fb, {
      aria: "Daily F10.7, the sun's radio output at 10.7 cm in solar flux units, " + span, height: 150, x: days,
      yMax: S.axisTop(Math.max.apply(null, rows.map(function (r) { return r.f107 === null ? 0 : r.f107; }))),
      series: [{ name: "F10.7, solar flux units", values: rows.map(function (r) { return r.f107; }), color: c1 }],
      xTicks: ticks, xTitle: function (i) { return title(i, "f107"); }
    });
    var thead = document.createElement("thead"), hr = document.createElement("tr");
    ["Day (UTC)", "Highest Kp", "NOAA's level for that Kp", "Highest Hp30", "F10.7 (sfu)", "Kp and F10.7 from"].forEach(function (s) { var th = document.createElement("th"); th.textContent = s; hr.appendChild(th); });
    thead.appendChild(hr); table.appendChild(thead);
    var tbody = document.createElement("tbody");
    CSV["space-weather"] = function () {
      return [["day_utc", "highest_kp", "noaa_g_level", "highest_hp30", "f107_sfu", "kp_f107_from"]].concat(rows.map(function (r) {
        return [r.day, r.kp, r.kp === null || r.g === null ? "" : S.gLabel(r.g) || "below G1", hpBy[r.day] ? hpBy[r.day].max : null, r.f107, S.fromText(r)];
      }));
    };
    rows.slice(-TABLE_DAYS).reverse().forEach(function (r) {
      var tr = document.createElement("tr");
      var h = hpBy[r.day], hn = h ? S.hpNote(h) : "";
      [dayLabel(r.day, true).replace(/ /g, "\u00a0"), r.kp === null ? "–" : r.kp.toFixed(2), r.kp === null || r.g === null ? "–" : S.gLabel(r.g) || "below G1",
        !h || h.max === null ? "–" : h.max.toFixed(2) + (hn ? " (" + hn + ")" : ""),
        r.f107 === null ? "–" : r.f107.toFixed(1), S.fromText(r)].forEach(function (v, i) {
        var td = document.createElement("td"); td.textContent = v; if (i === 1 || i === 3 || i === 4) td.className = "num"; tr.appendChild(td);
      });
      tbody.appendChild(tr);
    });
    table.appendChild(tbody); if (det) det.hidden = false;
    var src = SWX.history.source || {};
    add("Kp and F10.7 source: ");
    if (/^https:\/\//.test(src.url || "")) link(src.url, "GFZ Potsdam's Kp and F10.7 file"); else add("GFZ Potsdam's Kp and F10.7 file");
    var by = [src.publisher, src.licence].filter(Boolean).join("; ");
    add((by ? " (" + by + ")" : "") + ". " + (src.credit ? src.credit + " " : ""));
    if (sum.preliminary) add("Kp for " + daySpan(sum.preliminary.from, sum.preliminary.to) + " is GFZ's preliminary value, which its definitive one replaces later. ");
    if (sum.noaa.length) add("For " + daySpan(sum.noaa[0], sum.noaa[sum.noaa.length - 1]) + " GFZ's file has no value yet, so the panels use NOAA Space Weather Prediction Center's (a US Government work, public domain)" +
      (sum.open.length ? "; " + daySpan(sum.open[0], sum.open[sum.open.length - 1]) + " had not ended when the file was written, so its Kp is the highest so far" : "") + ". ");
    add("Files: "); link("/data/swx/history.json", "history.json"); add(", "); link("/data/swx/index.json", "index.json"); add(".");
    hpCredit();
  }

  // ---------- spoofing: daily active episodes, victim area by region, followed spoofed-to places (/data/spoof/history.json)
  var SPOOF = null;                  // null while loading, false when this build has no spoofing history
  function everyDay(days) {          // the whole run, with a gap entry for each day the archive lacks (the line breaks there)
    var out = [], have = {};
    days.forEach(function (d) { have[d.day] = d; });
    if (!days.length) return out;
    for (var t = Date.parse(days[0].day + "T00:00:00Z"), end = Date.parse(days[days.length - 1].day + "T00:00:00Z"); t <= end; t += 86400000) {
      var s = new Date(t).toISOString().slice(0, 10);
      out.push(have[s] || { day: s, gap: true, active: null, aircraft: null, cells: null });
    }
    return out;
  }
  function placeName(r) {            // the site's place words; a place far from its aircraft carries its country and the distance
    var w = r.where ? r.where.charAt(0).toUpperCase() + r.where.slice(1) : r.near ? "Near " + r.near : coord(r.lat, r.lon);
    if (r.km_from_aircraft >= 1000)
      w += (r.country && w.indexOf(r.country) < 0 ? ", " + r.country : "") + " (" + r.km_from_aircraft.toLocaleString("en-GB") + " km from the aircraft)";
    return w;
  }
  function coord(la, lo) { return Math.abs(la).toFixed(1) + "°" + (la >= 0 ? "N" : "S") + ", " + Math.abs(lo).toFixed(1) + "°" + (lo >= 0 ? "E" : "W"); }
  function spark(values, color) {
    var W = 90, H = 22, n = values.length, mx = Math.max.apply(null, values.concat([1]));
    var svg = el("svg", { viewBox: "0 0 " + W + " " + H, width: W, height: H, "aria-hidden": "true" });
    values.forEach(function (v, i) {
      var bw = W / n, h = v ? Math.max(1.5, (H - 2) * v / mx) : 0;
      if (h) el("rect", { x: (i * bw + 0.5).toFixed(1), y: (H - h).toFixed(1), width: Math.max(1, bw - 1).toFixed(1), height: h.toFixed(1), fill: color }, svg);
    });
    return svg;
  }
  function kpByDay(days) {             // each day's highest Kp, from the same files as the Kp panel; context, never a reason
    var out = {};
    if (window.NFTrendSwx && SWX) window.NFTrendSwx.rows(days, SWX.history, SWX.index).forEach(function (r) { out[r.day] = r.kp; });
    return out;
  }
  function spoofSection() {
    var total = document.getElementById("spoof-total"); if (!total) return;
    var grid = document.getElementById("spoof-grid"), table = document.getElementById("spoof-table");
    var places = document.getElementById("spoof-places"), note = document.getElementById("spoof-places-note"), nw = document.getElementById("spoof-new"),
      lv = document.getElementById("spoof-levels");
    [grid, table, places].forEach(function (x) { x.textContent = ""; });
    total.querySelectorAll("svg, p").forEach(function (x) { x.remove(); });
    if (!SPOOF || !SPOOF.days || !SPOOF.days.length) {
      var p = document.createElement("p"); p.className = "small";
      p.textContent = SPOOF === false ? "No spoofing history in this build yet." : "Loading…"; total.appendChild(p); return;
    }
    var D = everyDay(SPOOF.days), days = D.map(function (d) { return d.day; }), n = days.length;
    document.getElementById("spoof-range").textContent = ", " + dayLabel(days[0], true) + " to " + dayLabel(days[n - 1], true);
    var ticks = n > 1 ? [{ i: 0, label: dayLabel(days[0]), anchor: "start" }, { i: n - 1, label: dayLabel(days[n - 1]), anchor: "end" }] : [{ i: 0, label: dayLabel(days[0]) }];
    var v6 = -1; D.forEach(function (d, i) { if (v6 < 0 && d.version && d.version >= "0.6") v6 = i; });
    var bands = v6 > 0 ? [{ from: v6, to: n - 1, label: "detector v0.6" }] : [];
    lineChart(total, {
      aria: "Active spoofing episodes per day", height: 180, x: days, bands: bands,
      series: [{ name: "active episodes", values: D.map(function (d) { return d.active; }), color: cssVar("--series-1") },
               { name: "aircraft", values: D.map(function (d) { return d.aircraft; }), color: cssVar("--series-base"), width: 1.5 }],
      xTicks: ticks, xTitle: function (i) { return dayLabel(days[i], true) + (D[i].gap ? " · no archive for this day" : " · detector v" + (D[i].version || "?")); }
    });
    var groups = SPOOF.groups || [], all = [];
    D.forEach(function (d) { groups.forEach(function (g) { all.push((d.cells || {})[g] || 0); }); });
    var ymax = niceMax(Math.max.apply(null, all.concat([1])));
    groups.forEach(function (g) {
      var cell = document.createElement("div"), h = document.createElement("h3"), box = document.createElement("div");
      h.textContent = g; box.className = "chart"; cell.appendChild(h); cell.appendChild(box); grid.appendChild(cell);
      lineChart(box, {
        aria: "Cells where spoofed aircraft really were, " + g, height: 130, x: days, yMax: ymax,
        series: [{ name: "cells", values: D.map(function (d) { return d.gap ? null : (d.cells || {})[g] || 0; }), color: cssVar("--series-1") }],
        xTicks: ticks, xTitle: function (i) { return dayLabel(days[i], true) + " · " + g; }
      });
    });
    var thead = document.createElement("thead"), hr = document.createElement("tr");
    ["Day", "Active episodes", "Aircraft"].concat(groups.map(function (g) { return g + " (cells)"; }), ["Highest Kp"]).forEach(function (t) {
      var th = document.createElement("th"); th.textContent = t; hr.appendChild(th);
    });
    thead.appendChild(hr); table.appendChild(thead);
    var tb = document.createElement("tbody");
    var KP = kpByDay(days), real = D.filter(function (d) { return !d.gap; });
    function spoofRow(d) {
      var kp = KP[d.day];
      return [d.day, d.active, d.aircraft].concat(groups.map(function (g) { return (d.cells || {})[g] || 0; }), [kp === null || kp === undefined ? null : kp.toFixed(2)]);
    }
    CSV.spoofing = function () {
      return [["day_utc", "active_episodes", "aircraft"].concat(groups.map(function (g) { return g + " (cells)"; }), ["highest_kp", "detector_version"])]
        .concat(real.map(function (d) { return spoofRow(d).concat([d.version || ""]); }));
    };
    real.slice(-TABLE_DAYS).reverse().forEach(function (d) {
      var tr = document.createElement("tr");
      spoofRow(d).forEach(function (v, i) {
        var td = document.createElement("td"); td.textContent = v === null || v === undefined ? "–" : String(v); if (i) td.className = "num"; tr.appendChild(td);
      });
      tb.appendChild(tr);
    });
    table.appendChild(tb);

    var T = SPOOF.targets || {}, rows = T.rows || [], N = SPOOF.new || {};
    if (!N.day) nw.textContent = "";
    else if (N.note) nw.textContent = "New places: not judged yet (" + N.note + ").";
    else if (!(N.new || []).length) nw.textContent = "No new place on " + dayLabel(N.day, true) + ".";
    else nw.textContent = "New on " + dayLabel(N.day, true) + " (nothing within 10 km on the " + N.history_days + " earlier days with these files): " +
      N.new.slice(0, 5).map(function (x) {
        return (x.where || (x.near ? "near " + x.near : coord(x.lat, x.lon))) + ", " + x.aircraft + " aircraft" +
          (x.km_from_aircraft ? ", about " + x.km_from_aircraft.toLocaleString() + " km from where most of them were" : "");
      }).join("; ") + (N.new.length > 5 ? "; and " + (N.new.length - 5) + " more" : "") + ".";
    var TT = T.total || {}, AB = T.above || [];
    function lvText(level, usual) {
      return level ? (level === "above" ? "above" : level === "below" ? "below" : "near") + " its usual " + usual : "not judged yet";
    }
    if (lv) {
      if (!T.to) lv.textContent = "";
      else if (!TT.level) lv.textContent = "Usual levels: not judged yet (" + (T.earlier_days || 0) + " earlier days with these files; 7 needed).";
      else lv.textContent = "On " + dayLabel(T.to, true) + ", " + TT.latest + " aircraft were shown at spoofed-to places, " +
        (TT.level === "near" ? "near" : TT.level) + " the usual " + TT.usual + " a day. " +
        (AB.length ? (T.above_count === 1 ? "One place was" : T.above_count + " places were") + " above their own usual level: " +
          AB.slice(0, 5).map(function (x) { return (x.where || (x.near ? "near " + x.near : coord(x.lat, x.lon))) + " (" + x.latest + " aircraft, usual " + x.usual + ")"; }).join("; ") + "."
          : "No place was above its own usual level.");
    }
    if (!rows.length) { note.textContent = "No spoofed-to places in this build yet."; return; }
    var th2 = document.createElement("thead"), h2 = document.createElement("tr");
    ["Place shown (opens the map)", "First and last seen", "Days seen", "Aircraft-days", "On " + dayLabel(T.to), "Against usual", "Last " + (T.series_days || []).length + " days", "Aircraft really were"].forEach(function (t) {
      var th = document.createElement("th"); th.textContent = t; h2.appendChild(th);
    });
    th2.appendChild(h2); places.appendChild(th2);
    var tb2 = document.createElement("tbody");
    rows.forEach(function (r) {
      var tr = document.createElement("tr");
      var td0 = document.createElement("td"), a = document.createElement("a");
      a.href = "/map#day=" + r.last + "&m=spf&ss=1&sp=1&st=" + r.lat.toFixed(3) + "," + r.lon.toFixed(3) + "&v=" + r.lat.toFixed(2) + "," + r.lon.toFixed(2) + ",5";   // the map frames it with its aircraft
      a.textContent = placeName(r); a.title = coord(r.lat, r.lon) + ". Opens the Spoofing view with lines from this place to where its aircraft really were";
      td0.appendChild(a); tr.appendChild(td0);
      [dayLabel(r.first, true) + " to " + dayLabel(r.last, true), r.days, r.aircraft_days.toLocaleString("en-US"), r.latest].forEach(function (v, i) {
        var td = document.createElement("td"); td.textContent = String(v); if (i >= 1) td.className = "num"; tr.appendChild(td);
      });
      var tdu = document.createElement("td"); tdu.textContent = lvText(r.level, r.usual); tr.appendChild(tdu);
      var tds = document.createElement("td"); tds.appendChild(spark(r.series || [], cssVar("--series-1"))); tr.appendChild(tds);
      var tdv = document.createElement("td"); tdv.textContent = (r.victims || []).join("; ") || "not located"; tr.appendChild(tdv);
      tb2.appendChild(tr);
    });
    places.appendChild(tb2);
    note.textContent = "These are the " + rows.length + " most-used of " + T.places.toLocaleString("en-US") + " places followed from " + dayLabel(T.from, true) + " to " + dayLabel(T.to, true) + ". Aircraft-days add up each day's aircraft. ";
    note.title = "Rule: " + T.rule + "; " + (T.level_rule || "");
    var nl = document.createElement("a"); nl.href = "/methods#spoofing-places"; nl.textContent = "How places are followed"; note.appendChild(nl);
    note.appendChild(document.createTextNode(" · Data: "));
    var nd = document.createElement("a"); nd.href = "/data/spoof/history.json"; nd.textContent = "history.json"; note.appendChild(nd);
    note.appendChild(document.createTextNode(" (ODbL 1.0, derived from adsb.lol)"));
  }

  function drawAll() {
    document.querySelectorAll(".chart[data-chart]").forEach(function (box) {
      var f = DRAW[box.getAttribute("data-chart")]; if (f) f(box);
    });
    var hm = document.getElementById("hotspot-grid"); if (hm) hotspots(hm);
    trend(); spoofSection();
  }
  trend(); spoofSection();
  fetch("/data/spoof/history.json").then(function (r) { return r.ok ? r.json() : false; }).catch(function () { return false; })
    .then(function (j) { SPOOF = j; spoofSection(); });
  var ownBox = document.getElementById("trend-own");
  if (ownBox) ownBox.addEventListener("change", function () { setTrendOwn(ownBox.checked); trend(); });
  var daysSel = document.getElementById("trend-days");
  if (daysSel) daysSel.addEventListener("change", trend);
  [["trend-csv", "trend", "ODbL 1.0; derived from adsb.lol"],
   ["swx-csv", "space-weather", "Kp, Hp30 and F10.7: GFZ Potsdam (CC BY 4.0), Matzka et al. 2021, doi:10.1029/2020SW002641; Hp30: Yamazaki et al. 2024; F10.7 measured by Natural Resources Canada; newest days from NOAA SWPC"],
   ["spoof-csv", "spoofing", "ODbL 1.0; derived from adsb.lol. Kp: GFZ Potsdam (CC BY 4.0), Matzka et al. 2021, doi:10.1029/2020SW002641, or NOAA SWPC"]].forEach(function (c) {
    var b = document.getElementById(c[0]);
    if (b) b.addEventListener("click", function () { saveCsv(c[1], c[2]); });
  });
  Promise.all(["history", "index"].map(function (f) {
    return fetch("/data/swx/" + f + ".json").then(function (r) { return r.ok ? r.json() : false; }).catch(function () { return false; });
  })).then(function (a) { SWX = a[0] && a[0].days ? { history: a[0], index: a[1] || null } : false; trend(); spoofSection(); });
  fetch("/data/swx/hp30-daily.json").then(function (r) { return r.ok ? r.json() : false; }).catch(function () { return false; })
    .then(function (j) { HP = j && j.days ? j : false; trend(); });
  fetch("/data/trend.json").then(function (r) { return r.ok ? r.json() : false; }).catch(function () { return false; })
    .then(function (t) { TREND = t; trend(); });
  fetch("/data/charts.json").then(function (r) { return r.json(); }).then(function (j) {
    DATA = j; drawAll();
    var t; window.addEventListener("resize", function () { clearTimeout(t); t = setTimeout(drawAll, 150); });
    if (window.matchMedia) window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", drawAll);
  });
})();
