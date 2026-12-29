/* Noisefloor Sea page: GNSS interference at sea from open AIS feeds, with no vessel identities.
   Data: /data/sea/sea.json (tools/sea_site.py, from the hourly capture windows of tools/sea_job.py).
   The map draws, for each instance, where its receiver put the ship (cross), where the ship last reported a trusted
   position (dot) and a dashed line between them; an optional grey layer shows ships heard by area. The period
   buttons (24 h, 3 days, 14 days) filter the map and the instance table; the address bar keeps the choice.
   Under the hourly chart, one line counts the ships that lost position in the chosen period and, through
   swx-hours.js, gives the space weather measured in the same hours: context, never given as a reason. */
(function () {
  "use strict";
  var mapEl = document.getElementById("sea-map");
  var DATA_V = mapEl ? mapEl.getAttribute("data-v") || "" : "";
  function vdata(u) { return DATA_V ? u + "?v=" + DATA_V : u; }
  function $(id) { return document.getElementById(id); }
  function esc(s) {
    return String(s === null || s === undefined ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function css(name) { return getComputedStyle(document.documentElement).getPropertyValue(name).trim(); }
  var MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  function utcDay(iso) { return +iso.slice(8, 10) + " " + MON[+iso.slice(5, 7) - 1] + " " + iso.slice(0, 4); }
  function utc(iso) { return iso ? +iso.slice(8, 10) + " " + MON[+iso.slice(5, 7) - 1] + " " + iso.slice(11, 16) + " UTC" : "–"; }
  function local(iso) {
    if (!iso) return "–";
    return window.TicTime ? window.TicTime.format(iso, { date: true }) : new Date(iso).toLocaleString();
  }
  function both(iso) {
    if (!iso) return "–";
    var z = window.TicTime ? window.TicTime.zone() : "";
    return z === "UTC" ? utc(iso) : utc(iso) + " (" + local(iso) + ")";
  }
  function n(x) { return x === null || x === undefined ? "–" : Number(x).toLocaleString("en-US"); }
  function ll(p) { return p ? Math.abs(p[0]).toFixed(1) + "°" + (p[0] >= 0 ? "N" : "S") + " " + Math.abs(p[1]).toFixed(1) + "°" + (p[1] >= 0 ? "E" : "W") : "–"; }
  function getJson(u) { return fetch(u).then(function (r) { if (!r.ok) throw new Error(u + " " + r.status); return r.json(); }); }

  var data = null, span = 24, colors = {};
  var on = { shown: true, were: true, cov: false, off: false, borders: true };
  try { var saved = JSON.parse(localStorage.getItem("nf-sea2-layers") || "null"); if (saved) on = Object.assign(on, saved); } catch (e) { /* defaults */ }
  var h = /(?:^|[#&])span=(\d+)/.exec(location.hash);
  if (h) span = +h[1];

  function readColors() {
    colors = { ocean: css("--map-ocean"), land: css("--map-land"), coast: css("--map-coast"), border: css("--map-border"),
               shown: css("--sea-shown") || css("--sea-gnss"), were: css("--sea-were") || css("--fg"), cov: css("--mut"), off: css("--sea-off"),
               card: css("--card"), fg: css("--fg") };
    if (mapEl) mapEl.style.background = colors.ocean;
  }

  // ---------- period
  function cutoff() {
    if (!data || !span) return null;
    var end = Date.parse(data.period.end);
    return new Date(end - span * 3600 * 1000).toISOString().slice(0, 19) + "Z";
  }
  function inPeriod() {
    var c = cutoff();
    return (data.instances || []).filter(function (x) { return !c || x.t1 >= c; });
  }

  // ---------- map
  var map = null, canvas = null, landLayer = null, borderLayer = null;
  var layers = { shown: null, were: null, cov: null, off: null };
  if (mapEl && window.L) {
    map = L.map(mapEl, { minZoom: 2, maxZoom: 11, zoomSnap: 0.5, preferCanvas: true, worldCopyJump: true });
    map.attributionControl.setPrefix(false);
    canvas = L.canvas({ padding: 0.3 });
    layers.shown = L.layerGroup(); layers.were = L.layerGroup(); layers.cov = L.layerGroup(); layers.off = L.layerGroup([], { attribution: '<a href="https://globalfishingwatch.org">Powered by Global Fishing Watch</a>' });
    map.setView([50, 20], 3, { animate: false });
  }
  function styleBase() {
    if (landLayer) landLayer.setStyle({ fillColor: colors.land, color: colors.coast, weight: 0.5, fillOpacity: 1 });
    if (borderLayer) borderLayer.setStyle({ color: colors.border, weight: 0.8, dashArray: "3 3" });
  }
  function applyLayers() {
    if (!map) return;
    ["shown", "were", "cov", "off"].forEach(function (k) { if (on[k]) layers[k].addTo(map); else map.removeLayer(layers[k]); });
    if (borderLayer) { if (on.borders) borderLayer.addTo(map); else map.removeLayer(borderLayer); }
    try { localStorage.setItem("nf-sea2-layers", JSON.stringify(on)); } catch (e) { /* private mode */ }
  }
  function cross(lat, lon, tip) {
    var s = 13, h2 = s / 2;
    var svg = '<svg xmlns="http://www.w3.org/2000/svg" width="' + s + '" height="' + s + '" viewBox="0 0 ' + s + ' ' + s + '">' +
      '<path d="M2 2L' + (s - 2) + ' ' + (s - 2) + 'M' + (s - 2) + ' 2L2 ' + (s - 2) + '" stroke="' + colors.card + '" stroke-width="4" stroke-linecap="round"/>' +
      '<path d="M2 2L' + (s - 2) + ' ' + (s - 2) + 'M' + (s - 2) + ' 2L2 ' + (s - 2) + '" stroke="' + colors.shown + '" stroke-width="2.2" stroke-linecap="round"/></svg>';
    return L.marker([lat, lon], { icon: L.divIcon({ className: "sea-marker", html: svg, iconSize: [s, s], iconAnchor: [h2, h2] }),
                                  keyboard: false, title: tip }).bindTooltip(tip);
  }
  function drawMap() {
    if (!map || !data) return;
    layers.shown.clearLayers(); layers.were.clearLayers(); layers.cov.clearLayers();
    var rows = inPeriod(), pts = [];
    rows.forEach(function (x) {
      var when = utc(x.t0), tipTo = "Shown " + (x.shown_name || ll(x.shown)) + " · " + when;
      if (x.shown) { layers.shown.addLayer(cross(x.shown[0], x.shown[1], tipTo)); pts.push(x.shown); }
      if (x.were) {
        layers.were.addLayer(L.circleMarker(x.were, { renderer: canvas, radius: 4, color: colors.card, weight: 1.2,
          fillColor: colors.were, fillOpacity: 0.9 }).bindTooltip("Was " + (x.were_name || ll(x.were)) + " · " + when));
        if (x.shown) layers.were.addLayer(L.polyline([x.were, x.shown], { renderer: canvas, color: colors.shown, weight: 1,
          opacity: 0.6, dashArray: "4 4", interactive: false }));
        pts.push(x.were);
      }
    });
    (data.cells || []).forEach(function (c) {
      var r = Math.max(2, Math.min(14, Math.sqrt(c[2]) * 1.2));
      layers.cov.addLayer(L.circleMarker([c[0], c[1]], { renderer: canvas, radius: r, stroke: false, fillColor: colors.cov,
        fillOpacity: 0.35 }).bindTooltip(n(c[2]) + " ships heard" + (c[3] ? ", " + n(c[3]) + " with false positions" : "") +
        " (summed over the capture windows)"));
    });
    applyLayers();
    if (pts.length && !drawMap.fitted) {
      drawMap.fitted = true;
      map.fitBounds(L.latLngBounds(pts).pad(0.4), { maxZoom: 6, animate: false });
    }
  }

  // ---------- ships that stopped reporting offshore (/data/sea/ais-off.json, tools/ais_off.py): its own 30 days
  var offData = null;
  function renderOff() {
    if (!offData) return;
    var w = offData.window || {};
    $("off-asof").textContent = n(offData.total) + " silences of 12 hours or more, which began 50 nautical miles or more from shore, ended in the " + w.days +
      " days before the last read. The newest ended on " + both(w.newest_event_end) + ". Fishing vessels account for " + n(offData.fishing) + " of them. The data run about four days behind.";
    $("off-sum").textContent = n(offData.total) + " silences of 12 hours or more in " + w.days + " days. This is not a sign of interference.";
    fill("off-areas", (offData.areas || []).map(function (a) {
      return "<tr><td>" + esc(a.name.charAt(0).toUpperCase() + a.name.slice(1)) + "</td><td>" + n(a.events) + "</td><td>" + n(a.fishing) +
        "</td><td>" + esc(both(a.last_end)) + "</td></tr>";
    }).join(""), "No events in the data.", 4);
    if (!map) return;
    layers.off.clearLayers();
    (offData.events || []).forEach(function (x) {
      layers.off.addLayer(L.circleMarker(x.off, { renderer: canvas, radius: 3.5, color: colors.off, weight: 1.4, fillColor: colors.card,
        fillOpacity: 0.8 }).bindTooltip("Last heard " + utc(x.t0) + (x.area ? " in " + x.area : "") + "; heard again " + utc(x.t1) + " at " +
        ll(x.on) + ", " + n(Math.round(x.hours)) + " hours and " + n(Math.round(x.km)) + " km later"));
    });
  }

  // ---------- tables and chart
  function fill(id, html, empty, cols) {
    var tb = document.querySelector("#" + id + " tbody");
    if (tb) tb.innerHTML = html || '<tr><td colspan="' + cols + '">' + empty + "</td></tr>";
  }
  function heardBy(ids) {
    var names = {};
    (data.sources || []).forEach(function (s) { names[s.id] = s.short || s.name; });
    return ids.map(function (i) { return names[i] || i; }).join(", ");
  }
  function renderChart() {
    var box = $("sea-chart");
    if (!box) return;
    var hrs = data.by_hour || [];
    if (!hrs.length) { box.textContent = "No capture windows yet."; return; }
    var t0 = Date.parse(hrs[0].t), t1 = Date.parse(hrs[hrs.length - 1].t), H = 3600e3;
    var count = Math.round((t1 - t0) / H) + 1, W = Math.max(320, Math.min(1100, count * 4)), Ht = 120, pad = 22;
    var max = Math.max(1, Math.max.apply(null, hrs.map(function (x) { return x.affected; })));
    var bw = (W - 30) / count, out = [];
    out.push('<svg viewBox="0 0 ' + W + " " + (Ht + pad) + '" width="100%" preserveAspectRatio="none" class="sea-bars">');
    hrs.forEach(function (x) {
      var i = Math.round((Date.parse(x.t) - t0) / H), bh = Math.max(x.affected ? 2 : 0.8, (x.affected / max) * (Ht - 10));
      out.push('<rect x="' + (28 + i * bw).toFixed(1) + '" y="' + (Ht - bh).toFixed(1) + '" width="' + Math.max(1, bw - 0.6).toFixed(1) +
        '" height="' + bh.toFixed(1) + '" fill="' + (x.affected ? colors.shown : colors.cov) + '" tabindex="0"><title>' +
        esc(utc(x.t) + ": " + x.affected + " ships with false positions of " + x.ships + " heard, " + x.minutes + " min captured") + "</title></rect>");
    });
    out.push('<text x="0" y="10" font-size="10" fill="' + colors.fg + '">' + max + "</text>");
    out.push('<text x="0" y="' + Ht + '" font-size="10" fill="' + colors.fg + '">0</text>');
    out.push('<text x="28" y="' + (Ht + 16) + '" font-size="10" fill="' + colors.fg + '">' + esc(utc(hrs[0].t)) + "</text>");
    out.push('<text x="' + (W - 2) + '" y="' + (Ht + 16) + '" font-size="10" text-anchor="end" fill="' + colors.fg + '">' + esc(utc(hrs[hrs.length - 1].t)) + "</text>");
    out.push("</svg>");
    box.innerHTML = out.join("");
  }
  function renderTables() {
    var rows = inPeriod().slice().reverse();
    fill("sea-inst", rows.map(function (x) {
      var mins = Math.max(0, Math.round((Date.parse(x.t1) - Date.parse(x.t0)) / 60000));
      return "<tr><td>" + esc(utc(x.t0)) + "</td><td>" + esc(local(x.t0)) + "</td><td>" + mins + "</td><td>" +
        esc(x.were ? (x.were_name || ll(x.were)) : "no trusted position") + "</td><td>" + esc(x.shown_name || ll(x.shown)) + "</td><td>" +
        (x.km !== null && x.km !== undefined ? n(Math.round(x.km)) + " km" : "–") + "</td><td>" +
        (x.max_sog ? x.max_sog + " kn" : "–") + "</td><td>" + esc(heardBy(x.sources || [])) + "</td></tr>";
    }).join(""), "No ships with false positions in this period.", 8);
    var shownN = $("sea-shown");
    if (shownN) shownN.textContent = rows.length + " instance" + (rows.length === 1 ? "" : "s") + " in this period.";
    $("inst-sum").textContent = n(rows.length) + (rows.length === 1 ? " line" : " lines") + " for " +
      (span === 24 ? "the last 24 hours" : span ? "the last " + Math.round(span / 24) + " days" : "all 14 days") + ", one for each ship and capture window.";
    // rows without a trusted position name the feed that heard them, which is no place: they go under the table
    var placed = (data.areas || []).filter(function (a) { return a.at; }), loose = (data.areas || []).filter(function (a) { return !a.at; });
    $("sea-noplace").textContent = loose.length ? "Another " + n(loose.reduce(function (k, a) { return k + a.instances; }, 0)) +
      " instances had no trusted position, so where those ships were is not known." : "";
    fill("sea-areas", placed.map(function (a) {
      return "<tr><td>" + esc(a.name) + "</td><td>" + n(a.instances) + "</td><td>" + n(a.days) + "</td><td>" + esc(both(a.last)) + "</td></tr>";
    }).join(""), "None in the last 14 days.", 4);
    var to = {}, toList = [];                          // points that share a name are one place
    (data.shown_to || []).forEach(function (a) {
      var k = a.name || ll([a.lat, a.lon]);
      if (!to[k]) { to[k] = { name: k, instances: 0 }; toList.push(to[k]); }
      to[k].instances += a.instances;
    });
    toList.sort(function (a, b) { return b.instances - a.instances; });
    fill("sea-to", toList.map(function (a) {
      return "<tr><td>" + esc(a.name) + "</td><td>" + n(a.instances) + "</td></tr>";
    }).join(""), "None in the last 14 days.", 2);
    fill("sea-hours", (data.by_hour || []).slice(-24).reverse().map(function (x) {
      return "<tr><td>" + esc(utc(x.t)) + "</td><td>" + esc(local(x.t)) + "</td><td>" + x.minutes + "</td><td>" + n(x.ships) +
        "</td><td>" + n(x.affected) + "</td><td>" + n(x.lost) + "</td></tr>";
    }).join(""), "No capture windows yet.", 6);
    fill("sea-days", (data.by_day || []).slice().reverse().map(function (x) {
      return "<tr><td>" + esc(utcDay(x.day)) + "</td><td>" + x.windows + "</td><td>" + x.minutes + "</td><td>" + n(x.ships) +
        "</td><td>" + n(x.affected) + "</td><td>" + n(x.lost) + "</td></tr>";
    }).join(""), "No capture windows yet.", 6);
    var latest = (data.latest || {}).sources || {};
    fill("sea-feeds", (data.sources || []).map(function (s) {
      var st = latest[s.id] || {}, ok = st.status === "ok";
      var status = ok ? "data" : (st.status || (s.is_closed ? s.closed_label : "not run"));
      var cov = s.coverage || "";
      if (!ok && s.down_note) cov += ". " + s.down_note;
      (s.relayed || []).forEach(function (r) {           // sources Open Waters relays, e.g. aisstream.io rows
        if (r.status) cov += " Relayed " + r.source.split(" (")[0] + " rows: " + r.status + "; earlier ones stay credited.";
      });
      (s.left_out || []).forEach(function (r) {          // relayed rows whose licence the register doesn't allow
        cov += " Left out: " + n(r.messages) + " relayed " + r.source.split(" (")[0] + " messages (licence not cleared for this page).";
      });
      return "<tr><td><a href=\"" + esc(s.url) + "\">" + esc(s.name) + "</a></td><td>" + esc(cov) + "</td><td>" +
        esc(status) + "</td><td>" + (ok ? n(st.ships) : "–") + "</td><td>" + (ok ? n(st.affected) : "–") +
        "</td><td>" + n(s.windows_with_data) + "</td><td>" + esc(s.licence) + "</td></tr>";
    }).join(""), "", 7);
    var fs = data.sources || [], up = fs.filter(function (s) { return (latest[s.id] || {}).status === "ok"; }).length;
    $("feeds-sum").textContent = up + " of " + fs.length + " feeds answered in the newest capture.";
    renderLost();
  }
  // Ships that lost position in the chosen period, and the space weather measured in the same hours (swx-hours.js)
  var lostRun = 0;
  function renderLost() {
    var box = $("sea-lost");
    if (!box || !data || !data.period) return;
    var end = Date.parse(data.period.end), from = span ? end - span * 3600e3 : Date.parse(data.period.start), lost = 0, run = ++lostRun;
    (data.by_hour || []).forEach(function (x) { if (Date.parse(x.t) + 3600e3 > from) lost += x.lost || 0; });
    var head = "Ships that lost position in " + (span === 24 ? "the last 24 hours of captures" : span ? "the last " + Math.round(span / 24) + " days of captures" : "all the captures shown") +
      ": " + n(lost) + ".";
    box.textContent = head;
    if (!window.SwxHours || !isFinite(from) || !isFinite(end)) return;
    window.SwxHours.span(from, end).then(function (res) { if (run === lostRun) box.innerHTML = esc(head) + " " + window.SwxHours.html(res); });
  }
  function renderHead() {
    var p = data.period, l = data.latest || {};
    $("sea-asof").textContent = "Newest capture " + both(l.start) + "; " + p.windows + " capture window" + (p.windows === 1 ? "" : "s") +
      " since " + utcDay(p.start) + ". Refreshed every hour.";
    var s = $("sea-summary"), end = Date.parse(p.end), heard = 0, bad = 0;
    (data.by_hour || []).forEach(function (x) { if (Date.parse(x.t) > end - 24 * 3600e3) { heard += x.ships || 0; bad += x.affected || 0; } });
    if (s) s.textContent = "In the last 24 hours, " + n(bad) + " of " + n(heard) + " ship readings showed a false position. One reading is one ship in one " +
      Math.round(l.minutes || 10) + "-minute capture. The newest capture heard " + n(l.ships) + " ships, and " + n(l.affected) + " of them showed false positions" +
      (l.position_lost ? " and " + n(l.position_lost) + " lost their position" : "") + ".";
    var b = data.baseline, bl = $("sea-baseline");
    if (bl && b && b.ship_windows) {
      var r = b.rate_per_1000, rs = r === null || r === undefined ? "–" : (r < 1 ? r.toFixed(2) : r.toFixed(1));
      bl.innerHTML = "<strong>False alarms:</strong> on one day in US waters (" + esc(utcDay(b.day)) + "), where no interference is expected, the same tests flagged " +
        esc(rs) + " of every 1,000 ship readings. " + '<a href="/validation#sea">How this was measured</a>';
      bl.hidden = false;
    }
    var c = $("sea-credits");
    if (c) c.innerHTML = (data.sources || []).map(function (x) { return '<a href="' + esc(x.url) + '">' + esc(x.name) + "</a>: " + esc(x.credit) + "."; }).join(" ");
    if (map) map.attributionControl.addAttribution((data.sources || []).filter(function (x) { return x.windows_with_data; })
      .map(function (x) { return esc(x.credit); }).join(" · ") + " · Derived data ODbL · Land: Natural Earth");
  }
  function renderAll() { renderOff(); if (!data) return; renderHead(); renderChart(); renderTables(); drawMap(); }

  // ---------- downloads
  function csv() {
    var head = ["start_utc", "end_utc", "were_lat", "were_lon", "were", "shown_lat", "shown_lon", "shown", "apart_km", "top_sog_kn", "heard_by"];
    var lines = [head.join(",")];
    inPeriod().forEach(function (x) {
      lines.push([x.t0, x.t1, x.were ? x.were[0] : "", x.were ? x.were[1] : "", x.were_name || "", x.shown ? x.shown[0] : "",
                  x.shown ? x.shown[1] : "", x.shown_name || "", x.km === null || x.km === undefined ? "" : x.km, x.max_sog || "",
                  (x.sources || []).join(" ")].map(function (v) { v = String(v); return /[",\n]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v; }).join(","));
    });
    lines.push("# " + (data.sources || []).filter(function (x) { return x.windows_with_data; }).map(function (x) { return x.credit; }).join("; ") +
               ". Derived data under ODbL 1.0. No vessel identities.");
    var a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([lines.join("\n")], { type: "text/csv" }));
    a.download = "noisefloor-sea-interference.csv";
    document.body.appendChild(a); a.click(); a.remove();
  }

  // ---------- wiring
  document.querySelectorAll('input[name="sea-span"]').forEach(function (r) {
    r.checked = +r.value === span;
    r.addEventListener("change", function () {
      span = +r.value;
      history.replaceState(null, "", "#span=" + span);
      drawMap.fitted = false;
      renderTables(); drawMap();
    });
  });
  [["shown", "lyr-shown"], ["were", "lyr-were"], ["cov", "lyr-cov"], ["off", "lyr-off"], ["borders", "lyr-borders"]].forEach(function (p) {
    var el = $(p[1]);
    if (!el) return;
    el.checked = !!on[p[0]];
    el.addEventListener("change", function () { on[p[0]] = el.checked; applyLayers(); });
  });
  var dl = $("dl-csv");
  if (dl) dl.addEventListener("click", function () { if (data) csv(); });
  if (window.TicTime) window.TicTime.onChange(function () { renderAll(); });
  if (window.matchMedia) window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", function () { readColors(); styleBase(); renderAll(); });

  readColors();
  if (map) {
    getJson("/data/land.json").then(function (j) {
      landLayer = L.geoJSON(j, { renderer: canvas, interactive: false }).addTo(map);
      landLayer.bringToBack(); styleBase();
    }).catch(function () { /* the markers work without land */ });
    getJson("/data/borders.json").then(function (j) {
      borderLayer = L.polyline(j.lines.map(function (l) { return l[1].map(function (p) { return [p[1], p[0]]; }); }),
                               { renderer: canvas, interactive: false });
      styleBase(); applyLayers();
    }).catch(function () { /* the map works without borders */ });
  }
  getJson(vdata("/data/sea/ais-off.json")).then(function (d) { offData = d; renderOff(); }).catch(function () {
    $("off-asof").textContent = "These events could not be read at the last site update. They return at the next update.";
    fill("off-areas", "", "Not available.", 4);
  });
  getJson(vdata("/data/sea/sea.json")).then(function (d) { data = d; renderAll(); }).catch(function () {
    getJson("/data/board.json").then(function (b) {
      var failed = (b.stale || []).some(function (s) { return s.key === "sea"; });
      $("sea-asof").textContent = failed ? "The ship data could not be built at the last site update. It returns at the next update."
                                         : "No capture windows are published yet.";
    }).catch(function () { $("sea-asof").textContent = "The ship data could not be loaded."; });
  });
})();
