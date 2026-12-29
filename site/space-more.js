/* space-more.js: four sections of /space that show parts of Noisefloor's space weather file the rest of the page leaves
   out. Each reads /data/swx/current.json and draws with the chart and table helpers space.js shares (window.SpacePage):
   - #regional-geomagnetic  key `geomag` (tools/swx_geomag.py): measured indices from GFZ, USGS, NRCan, FMI and DTU Space;
   - #geostationary         key `geo` and /data/swx/geo.json (tools/swx_geo.py): GOES measurements, one forecast and one
                            model output, each under its own heading;
   - #drag                  key `drag` (tools/swx_drag.py): F10.7 measured, NOAA's Ap by day and its 45-day forecast, and
                            the global mean density at 400 km in NOAA's WAM-IPE model, labelled a model forecast;
   - #aurora                keys `aurora` and `geoelectric` (tools/swx_ground.py): two NOAA models.
   Rules. A missing key, a part marked stale, or a file older than its valid_for_s reads "No current reading", never a
   quiet one. Measured, modelled and forecast values stay apart, each with its label. USGS publishes two versions of its
   Dst; when the file's cross-check says they disagree, neither is shown as the reading. No level is given to an index
   whose publisher gives none, and nothing here says what happened to a satellite, a grid or a receiver. */
(function () {
  "use strict";
  var P = window.SpacePage, ids = ["reg-body", "aur-body", "gso-body", "drag-body"], host = {};
  ids.forEach(function (id) { host[id] = document.getElementById(id); });
  if (!host["reg-body"]) return;
  if (!P) {
    ids.forEach(function (id) { if (host[id]) host[id].innerHTML = '<p class="small">This part could not be drawn. Reload the page to try again.</p>'; });
    return;
  }
  var esc = P.esc, num = P.num, ms = P.ms, fact = P.fact, table = P.table, both = P.both, bothShort = P.bothShort, ago = P.ago;
  var DAY = P.DAY, HOUR = 3600000, NONE = "No current reading", MONTHS = "Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec";
  var F = null, G = null, drawn = {};

  function fixed(v, nd) { v = num(v); return v === null ? "–" : v.toFixed(nd); }
  function signed(v, nd) {                 // a minus sign, and never "−0"
    v = num(v);
    if (v === null) return "–";
    var s = Math.abs(v).toFixed(nd || 0);
    return (v < 0 && +s !== 0 ? "−" : "") + s;
  }
  function sci(v) {                        // "1.74 × 10⁻¹²" as HTML
    v = num(v);
    if (v === null || !(v > 0)) return "–";
    var e = Math.floor(Math.log(v) / Math.LN10 + 1e-9);
    return (v / Math.pow(10, e)).toFixed(2) + " × 10<sup>" + (e < 0 ? "−" : "") + Math.abs(e) + "</sup>";
  }
  function at(t) { t = ms(t); return t === null ? "" : esc(bothShort(t)); }
  function cap(s) { s = String(s || ""); return s.charAt(0).toUpperCase() + s.slice(1); }
  function older(d) { var t = d && ms(d.generated); return !t || (Date.now() - t) / 1000 > (num(F && F.valid_for_s) || 10800); }
  function live(b) { return !!b && b.stale !== true && !older(F); }
  function set(id, html) { if (host[id] && drawn[id] !== html) { drawn[id] = html; host[id].innerHTML = html; } }
  function facts(list) { return '<dl class="swx-now">' + list.join("") + "</dl>"; }
  function callout(why) { return '<p class="callout">No current reading. ' + esc(why) + "</p>"; }
  function absent(b) { return b ? "" : F ? callout("Noisefloor's file does not carry this part.") : callout("Noisefloor's file could not be loaded."); }
  // one of the file's own sentences, with the reader's zone beside each time ("14 Dec 2026 00:14 UTC") and powers and
  // squares set as such ("2.8 x 10^7", "cm2")
  function zoned(text) {
    return esc(text).replace(new RegExp("(\\d{1,2}) (" + MONTHS + ") (\\d{4}),? (\\d\\d):(\\d\\d) UTC", "g"), function (m, d, mo, y, h, mi) {
      var t = Date.UTC(+y, MONTHS.split("|").indexOf(mo), +d, +h, +mi);
      return isFinite(t) ? esc(both(t).replace(" (", ", ").replace(/\)$/, "")) : m;
    }).replace(/(?: x )?10\^(\d+)/g, function (m, n) { return (m.charAt(0) === " " ? " × " : "") + "10<sup>" + n + "</sup>"; }).replace(/\bcm2\b/g, "cm²");
  }
  function foot(list, method) {            // when the file was written, and the credit line each source asks for
    var t = ms(F.generated), by = {}, seen = {};
    (F.sources || []).forEach(function (s) { if (s) by[s.id] = s; });
    var credits = list.map(function (id) { return by[id]; }).filter(function (s) { return s && s.credit && !seen[s.credit] && (seen[s.credit] = true); })
      .map(function (s) { return esc(String(s.credit).replace(/^Credit: /, "").replace(/\.$/, "")); }).join(". ");
    return '<p class="small swx-credit">Noisefloor\'s file, written ' + esc(ago(t)) + ", at " + esc(both(t)) + "." + (credits ? " Credits: " + credits + "." : "") +
      ' <a href="' + method + '">How this part is produced</a>.</p>';
  }

  // ---------- geomagnetic activity by region (measured)
  function dstFact(d) {
    var name = "Ring current: Dst (USGS)";
    var what = "Dst falls below zero when a storm strengthens the ring of current around Earth. It is averaged from stations at low latitudes and says nothing about any one place.";
    if (!live(d)) return fact(name, NONE, [what]);
    var x = d.cross_check || {}, h = d.last_full_hour || {}, full = num(h.mean_nt) !== null;
    var apart = num(x.difference_nt) !== null ? Math.round(Math.abs(x.difference_nt)) : null;
    // a file written before fault was added says only that the two disagree
    if (x.fault === "unknown" || (x.disagree === true && x.fault === undefined)) {
      return fact(name, "No reading: two versions disagree", [
        "USGS works Dst out twice. Over the newest hour, to " + at(d.time) + ", the version from four stations averages " + signed(x.dst4_mean_nt) +
          " nT and the version from three stations " + signed(x.dst3_mean_nt) + " nT.",
        "They have been " + esc(x.disagree_at_nt) + " nT or more apart for hours and nothing shows which one moved, so this page gives neither as the reading.", what]);
    }
    var other = x.fault ? "Read from USGS's version with " + (x.fault === "Dst4" ? "three" : "four") + " stations. The version with " + (x.fault === "Dst4" ? "four" : "three") +
        " jumped by " + signed(x.fault_step_nt) + " nT at " + at(x.fault_since) + " while this one did not, which points to a fault at a station, so it is left out until it comes back."
      : x.disagree === false ? "USGS's second version, from three stations, is within " + esc(x.disagree_at_nt) + " nT."
      : x.disagree === true ? "USGS's second version, from three stations, is " + esc(apart) + " nT away. The two can drift apart for a few hours in a disturbance."
      : "Not checked this time against USGS's second version.";
    return fact(name, signed(full ? h.mean_nt : (d.latest || {}).nt) + " nT", [
      full ? "Mean of the hour from " + at(h.start) + "." : "Newest minute, " + at(d.time) + ".",
      d.min_24h ? "Lowest minute in the last 24 hours: " + signed(d.min_24h.nt) + " nT at " + at(d.min_24h.time) + "." : "",
      other, what]);
  }
  function regional() {
    var g = F && F.geomag;
    if (!g) return set("reg-body", absent(g));
    var hp = g.hp30, pc = g.pcn, iu = g.image_iu_il, z = g.zones_canada, r = g.fmi_r, o = g.usgs_observatories;
    var nHp = "Whole planet: Hp30 (GFZ Potsdam)", nPc = "Polar cap: PCN (DTU Space)", nIu = "Northern Europe: electrojets (FMI)";
    var h = facts([
      live(hp) && hp.latest ? fact(nHp, fixed(hp.latest.value, 2), ["The half hour to " + at(hp.latest.end) + ".",
        hp.max_24h ? "Highest in the last 24 hours: " + fixed(hp.max_24h.value, 2) + ", in the half hour from " + at(hp.max_24h.start) + "." : "",
        "It reads on the same scale as Kp but comes every half hour, not every three hours. It has no upper limit, and NOAA's G levels are not defined on it."]) : fact(nHp, NONE),
      dstFact(g.dst_usgs),
      live(pc) && pc.latest ? fact(nPc, signed(pc.latest.value, 2) + " mV/m", ["At " + at(pc.latest.time) + ".",
        pc.max_24h ? "Highest in the last 24 hours: " + signed(pc.max_24h.value, 2) + " mV/m at " + at(pc.max_24h.time) + "." : "",
        "How strongly the solar wind is driving the polar cap, from one station at Qaanaaq in Greenland. It tends to rise before Kp does."]) : fact(nPc, NONE),
      live(iu) && iu.latest ? fact(nIu, "IL " + signed(iu.latest.il_nt) + " nT, IU " + signed(iu.latest.iu_nt) + " nT", ["At " + at(iu.latest.time) + ", from " + esc(iu.latest.stations_used) + " stations.",
        iu.il_min_24h && iu.iu_max_24h ? "In the last 24 hours IL fell to " + signed(iu.il_min_24h.nt) + " nT at " + at(iu.il_min_24h.time) + " and IU rose to " + signed(iu.iu_max_24h.nt) + " nT at " + at(iu.iu_max_24h.time) + "." : "",
        "The strength of the westward (IL) and eastward (IU) currents that flow with the aurora, over Fennoscandia only."]) : fact(nIu, NONE)]);
    h += '<div id="reg-charts"></div>';

    h += '<h3 id="reg-canada-h">Canada, by zone</h3>';
    if (live(z)) {
      var word = function (x) { return x && x.word ? esc(cap(x.word)) : x && num(x.level) !== null ? "Level " + esc(x.level) : "–"; };
      h += '<p class="swx-what">Natural Resources Canada\'s own levels, from the magnetic field measured in each zone: quiet, unsettled, active, stormy or major storm. The same word stands for a different disturbance in each zone, so the zones do not compare. The 6-hour and 24-hour columns are NRCan\'s own reviews and can lag the newest reading.</p>' +
        table(["Zone", "Now", "Highest in the last 6 hours", "Highest in the last 24 hours"], (z.zones || []).map(function (q) {
          return [esc(cap(q.zone)), word(q.current), word((q.review_6h || {}).max), word((q.review_24h || {}).max)];
        }));
      var f = z.forecast;
      if (f && (f.zones || []).length) {
        h += '<p class="swx-what"><strong>Forecast by Natural Resources Canada, not a measurement.</strong> Highest level expected in the next 24 hours: ' +
          f.zones.map(function (q) { return esc(q.zone) + " zone, " + word((q.next_24h || {}).max).toLowerCase(); }).join("; ") +
          ". Its warning flag for those hours is " + (f.warning_next_24h === true ? "<strong>on</strong>" : f.warning_next_24h === false ? "off" : "not given") + ". Issued " + at(f.issued) + ".</p>";
      }
      h += '<p class="small">Measured to ' + at(z.time) + ". " + esc(z.title) + ", " + esc(z.author) +
        '. This is a copy of the version available at <a href="https://www.spaceweather.gc.ca/forecast-prevision/short-court/zone-en.php">spaceweather.gc.ca</a>.</p>';
    } else h += '<p class="small">No current reading from Natural Resources Canada.</p>';

    h += '<h3 id="reg-finland-h">Finland and its neighbours, by station</h3>';
    if (live(r)) {
      h += '<p class="swx-what">The Finnish Meteorological Institute\'s R-index, an index of magnetic activity over 10 minutes. Each value is read only against that station\'s own two limits. The words are the Institute\'s, and take no account of cloud or daylight.</p>' +
        table(["Station", "R-index", "The station's two limits", "In the Institute's words"], (r.stations || []).map(function (s) {
          var v = s.stale === true ? null : num(s.r);
          return [esc(s.station), v === null ? "–" : v.toFixed(0), num(s.limit_lower) === null || num(s.limit_higher) === null ? "–" : esc(s.limit_lower) + " and " + esc(s.limit_higher), v === null ? NONE : esc(s.fmi_class || "–")];
        }), [1]) + '<p class="small">Measured to ' + at(r.time) + ".</p>";
    } else h += '<p class="small">No current reading from the Finnish Meteorological Institute.</p>';

    h += '<h3 id="reg-usgs-h">USGS observatories</h3>';
    if (live(o)) {
      h += '<p class="swx-what">How far the magnetic field swung at each observatory in its newest hour, and the largest change from one minute to the next. These are raw readings nobody has checked, so a high value at one observatory can be an instrument fault.</p>' +
        table(["Observatory, north to south", "Range in the hour, nT", "Largest change in a minute, nT"], (o.observatories || []).slice().sort(function (a, b) { return (b.lat || 0) - (a.lat || 0); }).map(function (s) {
          var ok = s.stale !== true && num(s.range_nt) !== null;
          return [esc(s.name), ok ? fixed(s.range_nt, 0) : NONE, ok ? fixed(s.max_change_nt_per_min, 1) : "–"];
        }), [1, 2]) + '<p class="small">Measured to ' + at(o.time) + ". nT is nanotesla, the unit of magnetic field strength.</p>";
    } else h += '<p class="small">No current reading from the USGS observatories.</p>';
    set("reg-body", h + foot(["gfz-hpo", "usgs-dst", "usgs-obs", "nrcan-zones", "fmi-r-index", "fmi-iuil", "dtu-pc"], "/methods#space-weather-regional"));
    drawHp(g.hp60);
  }
  function drawHp(hp) {
    var s = hp && hp.series, t0 = s && ms(s.start), step = s && num(s.step_s) * 1000;
    if (!live(hp) || !t0 || !step) return;
    var rows = (s.values || []).map(function (v, i) { return { t: t0 + i * step, v: num(v) }; }), vals = rows.map(function (p) { return p.v; }).filter(function (v) { return v !== null; });
    if (vals.length < 2) return;
    var most = Math.max.apply(null, vals), top = Math.max(9, Math.ceil(most)), t1 = rows[rows.length - 1].t + step;
    var box = P.fillCard(P.card("reg-charts", "hp60-card", "Hp60 over the last 7 days"), "The hourly form of Hp30: one bar for each hour, on the same scale as Kp. Measured; GFZ revises recent values.",
      [["swx-k-obs", "Hp60"]], table(["Hour from", "Hp60"], rows.slice().reverse().map(function (p) { return [esc(bothShort(p.t)), fixed(p.v, 2)]; }), [1], "hp60-table"));
    P.chart(box, { aria: "Bar chart of the hourly planetary index Hp60 from " + bothShort(t0) + " to " + bothShort(t1) + ", highest " + most.toFixed(2) + ".",
      t0: t0, t1: t1, y0: 0, y1: top, yTicks: [0, 3, 5, 7, 9].concat(top > 9 ? [top] : []).map(function (v) { return { v: v, label: String(v) }; }), yTitle: "Hp60", xTitle: "Day (UTC)",
      xTicks: P.dayTicks(t0, t1), vlines: P.midnights(t0, t1), bars: rows.map(function (p) { return { t0: p.t, t1: p.t + step, v: p.v, k: "swx-k-obs" }; }),
      items: rows.map(function (p) { return { t: p.t + step / 2, v: p.v, title: "Hour from " + bothShort(p.t), rows: [{ k: "swx-k-obs", value: fixed(p.v, 2), label: "Hp60" }] }; }) });
  }

  // ---------- at geostationary orbit
  function geostationary() {
    var g = F && F.geo;
    if (!g) return set("gso-body", absent(g));
    function part(title, b, extra) {       // the file's own sentence, word for word, or no reading
      return live(b) && b.text ? fact(title, "", ["<p>" + zoned(b.text) + "</p>"].concat((extra || []).filter(Boolean).map(function (x) { return '<p class="small">' + x + "</p>"; })), true) : fact(title, NONE, [], true);
    }
    var week = (G && !older(G) && G.magnetopause && G.magnetopause.crossings) || [];
    var h = '<h3 id="gso-measured-h">Measured by NOAA\'s GOES satellites</h3>' + facts([
      part("Edge of Earth's magnetic field (the magnetopause)", g.magnetopause, [
        "A strong solar wind can push this boundary inside geostationary orbit on the sunlit side. Hp, the part of the field along Earth's axis, can then turn negative at the satellite.",
        week.length ? "Crossings in the last 7 days: " + week.map(function (c) { return esc(c.satellite) + " from " + at(c.start) + (c.end ? " to " + at(c.end) : ", still under way"); }).join("; ") + "." : ""]),
      part("High-energy electrons", g.electrons, ["pfu is particle flux units: particles per square centimetre per second per steradian. Fluence is the total over a UTC day. The flux is highest near the satellite's local noon and lowest near its midnight, so a daily wave is not a storm."])]);
    h += '<div id="gso-charts"></div>';
    h += '<h3 id="gso-forecast-h">Forecast, not a measurement</h3>' + facts([part("Electron fluence over the next three days (NOAA's REFM model)", g.forecast)]);
    h += '<h3 id="gso-model-h">Modelled, not a measurement</h3>' + facts([part("Distance to the magnetopause (SWMF model, run at NASA's CCMC)", (g.modelled || {}).standoff)]);
    h += '<p class="small">This part describes the environment at that orbit. It does not say that anything happened to a satellite. Objects in and near the orbit are on <a href="https://orbit.theintelligence.company/geo">Orbit\'s GEO belt page</a>.</p>';
    set("gso-body", h + foot(["noaa-swpc", "ccmc-iswa-swmf"], "/methods#space-weather-geostationary"));
    if (G && !older(G)) drawGeo(g, (g.satellites || []).slice(0, 2));
  }
  function bySat(sats, rows, field) {      // one list of points for each satellite, and the hours in order
    var names = sats.map(function (s) { return s.satellite; }), hours = {}, pts = sats.map(function () { return []; });
    (rows || []).forEach(function (r) {
      var i = names.indexOf(r.satellite), t = ms(r.start), p;
      if (i < 0 || t === null) return;
      p = { t: t, v: num(r[field]), lt: num(r.local_time_h) };
      pts[i].push(p); (hours[t] = hours[t] || [])[i] = p;
    });
    return { pts: pts, hours: Object.keys(hours).map(Number).sort(function (a, b) { return a - b; }).map(function (t) { return { t: t, s: hours[t] }; }) };
  }
  function seen(d) { var out = []; d.pts.forEach(function (a) { a.forEach(function (p) { if (p.v !== null) out.push(p.v); }); }); return out; }
  function drawGeo(g, sats) {
    if (!sats.length) return;
    var KEY = ["swx-k-line", "swx-k-line2"], CLS = ["a", "b"], names = sats.map(function (s) { return s.satellite; }).join(" and ");
    var legend = sats.map(function (s, i) { return [KEY[i], s.satellite + " (" + s.longitude_w + "° W)"]; });
    function cells(d, fmt) { return d.hours.slice().reverse().map(function (r) { return [esc(bothShort(r.t))].concat(sats.map(function (s, i) { return r.s[i] ? fmt(r.s[i].v) : "–"; })); }); }
    function items(d, fmt, unit) {
      return d.hours.map(function (r) {
        var first = r.s.filter(function (p) { return p && p.v !== null; })[0];
        return { t: r.t, v: first ? first.v : null, title: "Hour from " + bothShort(r.t), rows: sats.map(function (s, i) { return { k: KEY[i], value: r.s[i] && r.s[i].v !== null ? fmt(r.s[i].v) + unit : "–", label: s.satellite }; }) };
      });
    }
    var m = live(g.magnetopause) ? bySat(sats, (G.magnetopause || {}).hp_hourly, "hp_min") : null, mv = m ? seen(m) : [];
    if (mv.length > 1) {
      var low = Math.min.apply(null, mv), high = Math.max.apply(null, mv), st = high - Math.min(0, low) > 400 ? 100 : 50, ticks = [];
      var lo = Math.min(0, Math.floor(low / st) * st), hi = Math.ceil(high / st) * st, t0 = m.hours[0].t, t1 = m.hours[m.hours.length - 1].t + HOUR;
      for (var v = lo; v <= hi; v += st) ticks.push({ v: v, label: signed(v) });
      var cross = ((G.magnetopause || {}).crossings || []).filter(function (c) { return ms(c.start) !== null; })
        .map(function (c) { var a = Math.max(t0, ms(c.start)); return { t0: a, t1: Math.max(ms(c.end) || t1, a + HOUR / 2) }; });     // a short one still shows
      var noon = m.pts.map(function (a, i) { return { k: CLS[i], pts: a.filter(function (p) { return p.lt !== null && p.lt >= 11.5 && p.lt < 12.5; }), gap: 0, dots: true, r: 4 }; });
      var box = P.fillCard(P.card("gso-charts", "gso-hp-card", "Hp at each GOES satellite, hour by hour"),
        "The lowest 1-minute value in each hour, in nanotesla (nT), over 7 days. Below zero on the sunlit side is read as the satellite being outside Earth's magnetic field. Measured.",
        legend.concat([["swx-k-dot", "Dot: local noon at the satellite"]], cross.length ? [["swx-k-band", "Shaded: a crossing was measured"]] : []),
        table(["Hour from"].concat(sats.map(function (s) { return s.satellite + ", lowest Hp, nT"; })), cells(m, signed), [1, 2], "gso-hp-table"));
      P.chart(box, { aria: "Line chart of the lowest hourly Hp at " + names + " from " + bothShort(t0) + ", between " + signed(low) + " and " + signed(high) + " nT.",
        t0: t0, t1: t1, y0: lo, y1: hi, yTicks: ticks, yTitle: "Lowest Hp in the hour (nT)", xTitle: "Day (UTC)", xTicks: P.dayTicks(t0, t1), vlines: P.midnights(t0, t1), bands: cross, refs: [{ v: 0, label: "Zero" }],
        lines: m.pts.map(function (a, i) { return { k: CLS[i], pts: a, gap: 1.5 * HOUR }; }).concat(noon), items: items(m, signed, " nT") });
    }
    var e = live(g.electrons) ? bySat(sats, (G.electrons || {}).hourly, "max") : null, alert = num((g.electrons || {}).alert_pfu) || 1000;
    if (e) e.pts.forEach(function (a) { a.forEach(function (p) { if (p.v !== null && p.v <= 0) p.v = null; }); });       // a logarithmic scale has no zero
    var ev = e ? seen(e) : [];
    if (ev.length > 1) {
      var y0 = Math.pow(10, Math.floor(Math.log10(Math.min.apply(null, ev.concat(alert))))), y1 = Math.pow(10, Math.ceil(Math.log10(Math.max.apply(null, ev.concat(alert)) * 1.01))), et = [];
      var a0 = e.hours[0].t, a1 = e.hours[e.hours.length - 1].t + HOUR, lvl = alert.toLocaleString("en-US") + " pfu";
      for (var k = y0; k <= y1 * 1.001; k *= 10) et.push({ v: k, label: k >= 1000 ? Math.round(k / 1000) + "k" : String(+k.toPrecision(1)) });
      var eb = P.fillCard(P.card("gso-charts", "gso-e-card", "Electrons at 2 MeV and above at each GOES satellite"),
        "The largest value in each hour, in pfu, over 7 days. The scale is logarithmic: each step up is ten times more. Measured.",
        legend.concat([["swx-k-ref", "Alert: NOAA's alert level, " + lvl]]),
        table(["Hour from"].concat(sats.map(function (s) { return s.satellite + ", pfu"; })), cells(e, P.flux), [1, 2], "gso-e-table"));
      P.chart(eb, { aria: "Line chart of hourly electron flux at 2 MeV and above at " + names + ", on a logarithmic scale, from " + bothShort(a0) + ". NOAA's alert level is " + lvl + ".",
        log: true, t0: a0, t1: a1, y0: y0, y1: y1, yTicks: et, yTitle: "Flux (pfu, logarithmic)", xTitle: "Day (UTC)", xTicks: P.dayTicks(a0, a1), vlines: P.midnights(a0, a1), refs: [{ v: alert, label: "Alert" }],
        lines: e.pts.map(function (a, i) { return { k: CLS[i], pts: a, gap: 1.5 * HOUR }; }), items: items(e, P.flux, " pfu") });
    }
  }

  // ---------- what drives drag on low satellites
  function drag() {
    var d = F && F.drag;
    if (!d) return set("drag-body", absent(d));
    var st = d.stale || {}, f = d.f107 || {}, n = f.noon || {}, q = f.filtered || {}, l = f.latest || {}, now = !older(F);
    // whole UTC days only: NOAA's row for the day under way covers the hours so far
    var ap = (((F.indices || {}).ap || {}).daily || []).filter(function (x) { return x && num(x.ap) !== null && ms(x.day + "T00:00:00Z") !== null && ms(x.day + "T00:00:00Z") + DAY <= ms(F.generated); }), last = ap[ap.length - 1];
    var okF = now && st["drao-f107"] !== true && num(n.observed_sfu) !== null, okQ = now && st["lasp-f107-filtered"] !== true && num(q.observed_sfu) !== null;
    var h = facts([
      fact("F10.7 (measured at Penticton, Canada)", okF ? fixed(n.observed_sfu, 1) + " sfu" : NONE, okF ? ["The day's value, taken at local noon: " + at(n.time) + ".",
        num(l.observed_sfu) !== null && l.time !== n.time ? "Newest of the three readings a day: " + fixed(l.observed_sfu, 1) + " sfu at " + at(l.time) + "." : "",
        "As received at Earth, in solar flux units (sfu)."] : []),
      fact("F10.7 with radio bursts removed (LASP)", okQ ? fixed(q.observed_sfu, 1) + " sfu" : NONE, okQ ? ["For " + esc(P.isoDayText(q.day)) + ".",
        "A burst of radio noise from the sun during a reading raises it. LASP, at the University of Colorado, works out the value without it from the same record."] : []),
      fact("Ap (NOAA's estimate from its stations)", now && last ? fixed(last.ap, 0) : NONE, now && last ? ["For " + esc(P.isoDayText(last.day)) + ".", "The whole day's average of the planetary index behind Kp, on a scale from 0 to 400. The final Ap is GFZ Potsdam's."] : [])]);
    // the model's density: a forecast for the hour the file was written, under its own label
    var m = d.density_model || {}, mn = m.now || {}, okM = now && st["wam-ipe-density"] !== true && num(mn.mean_kg_m3) > 0, ch = num(m.change_24h_pct);
    if (okM || d.density_model !== undefined) h = h.replace(/<\/dl>$/, "") +
      fact("Air density at 400 km (NOAA's WAM-IPE model)", okM ? sci(mn.mean_kg_m3) + " kg/m³" : NONE, okM ? [
        "The model's global average for " + at(mn.time) + ", from the run that started at " + at(m.cycle) + ". It is a forecast from a model and was not measured.",
        ch === null ? "" : Math.abs(ch) < 0.05 ? "The same model gave the same value for 24 hours earlier." :
          "That is " + fixed(Math.abs(ch), 1) + "% " + (ch > 0 ? "above" : "below") + " the same model's value for 24 hours earlier.",
        "Models of this kind have answered some geomagnetic storms too weakly or too slowly, so the change over a day is a safer reading than the value itself."] : []) + "</dl>";
    h += '<div id="drag-charts"></div>';
    var links = ((d.density || {}).links || []).filter(function (x) { return x && /^https:\/\//.test(x.url); });
    h += '<p class="small">This part gives what drives drag, not the drag itself, and says nothing about any one object. The density is one model\'s global average, and Noisefloor publishes no measured value for it.' +
      (links.length ? " A value worked out from measured orbit decay is public elsewhere: " + links.map(function (x) { return '<a href="' + esc(x.url) + '">' + esc(x.name) + "</a> (" + esc(x.kind) + ")"; }).join("; ") + "." : "") +
      ' Reentries and orbit changes are on <a href="https://orbit.theintelligence.company/">Orbit</a>.</p>';
    set("drag-body", h + foot(["drao-f107", "lasp-f107-filtered", "swpc-45day", "wam-ipe-density"], "/methods#space-weather-drag"));
    if (now) drawAp(ap.slice(-30), st["swpc-45day"] !== true ? d.forecast_45d || {} : {}, f.daily || []);
  }
  function drawAp(obs, fc, flux) {
    var by = {}, out = fc.days || [];
    if (obs.length + out.length < 2) return;
    function row(day) { return (by[day] = by[day] || { day: day, t: ms(day + "T00:00:00Z"), o: null, f: null, fo: null, ff: null }); }
    obs.forEach(function (x) { row(x.day).o = num(x.ap); });
    out.forEach(function (x) { var r = row(x.day); r.f = num(x.ap); r.ff = num(x.f107); });
    flux.forEach(function (x) { if (by[x.day]) by[x.day].fo = num(x.observed_sfu); });
    var rows = Object.keys(by).sort().map(function (k) { return by[k]; }).filter(function (r) { return r.t !== null; }), t0 = rows[0].t, t1 = rows[rows.length - 1].t + DAY;
    var hi = Math.max.apply(null, rows.map(function (r) { return Math.max(r.o || 0, r.f || 0); }).concat(20)), step = hi > 200 ? 100 : hi > 100 ? 50 : hi > 40 ? 20 : 10, ticks = [];
    hi = Math.ceil(hi / step) * step;
    for (var v = 0; v <= hi; v += step) ticks.push({ v: v, label: String(v) });
    var box = P.fillCard(P.card("drag-charts", "drag-ap-card", "Ap by day, with NOAA's 45-day forecast"),
      "One bar a day. " + (out.length ? "The forecast was issued by NOAA's automated system " + esc(both(ms(fc.issued))) + " and is not a measurement. " : "NOAA's 45-day forecast has no current reading. ") + "The table gives F10.7 as well.",
      [["swx-k-obs", "NOAA's estimate for whole days"]].concat(out.length ? [["swx-k-fc", "NOAA's forecast"], ["swx-k-now", "Now"]] : []),
      table(["Day (UTC)", "Ap, estimate", "Ap, forecast", "F10.7, measured, sfu", "F10.7, forecast, sfu"], rows.map(function (r) { return [esc(P.isoDayText(r.day)), fixed(r.o, 0), fixed(r.f, 0), fixed(r.fo, 1), fixed(r.ff, 0)]; }), [1, 2, 3, 4], "drag-table"));
    P.chart(box, { aria: "Bar chart of daily Ap from " + P.isoDayText(rows[0].day) + " to " + P.isoDayText(rows[rows.length - 1].day) + ": whole days" + (out.length ? ", then NOAA's forecast." : "."),
      t0: t0, t1: t1, y0: 0, y1: hi, yTicks: ticks, yTitle: "Ap", xTitle: "Day (UTC)", xTicks: P.dayTicks(t0, t1 - DAY), now: Date.now(),
      bars: rows.map(function (r) { return { t0: r.t, t1: r.t + DAY, v: r.o !== null ? r.o : r.f, k: r.o !== null ? "swx-k-obs" : "swx-k-fc" }; }),
      items: rows.map(function (r) {
        return { t: r.t + DAY / 2, v: r.o !== null ? r.o : r.f, title: P.isoDayText(r.day), rows: (r.o !== null ? [{ k: "swx-k-obs", value: fixed(r.o, 0), label: "Ap, estimate" }] : [])
          .concat(r.f !== null ? [{ k: "swx-k-fc", value: fixed(r.f, 0), label: "Ap, NOAA's forecast" }] : []) };
      }) });
  }

  // ---------- aurora and the electric field at the ground (both modelled)
  function side(name, w, gw, most, valid) {
    var r = w && w.reach_10, has = num(gw) !== null;
    return fact(name, has ? fixed(gw, 0) + " GW" : NONE, [has ? "Hemispheric power: the model's total for the whole hemisphere, for " + at(valid) + "." : "",
      most && num(most.gw) !== null ? "Highest so far this UTC day: " + fixed(most.gw, 0) + " GW." : "",
      r ? "The modelled oval reaches " + Math.abs(r.lat) + "° " + (r.lat < 0 ? "S" : "N") + " at its edge nearest the equator, counting 10 and above on NOAA's scale of 0 to 100." : w ? "Nothing on the model's map reaches 10 on NOAA's scale of 0 to 100." : ""]);
  }
  function place(x) {                      // the file's words for the cell's place, with its coordinates on hover
    var c = Math.abs(x.lat).toFixed(1) + "° " + (x.lat < 0 ? "S" : "N") + ", " + Math.abs(x.lon).toFixed(1) + "° " + (x.lon < 0 ? "W" : "E");
    return x.near ? '<span title="' + esc(c) + '">' + esc(x.near) + "</span>" : esc(c);
  }
  function aurora() {
    var a = F && F.aurora, e = F && F.geoelectric;
    if (!a && !e) return set("aur-body", absent(null));
    var h = '<h3 id="aur-oval-h">Where aurora should be (modelled)</h3>' +
      '<p class="swx-what">NOAA\'s OVATION model works out where charged particles reach the upper atmosphere, from the solar wind measured on its way to Earth, usually 30 to 90 minutes ahead. It is not a sighting of aurora, and it takes no account of cloud, daylight or moonlight.</p>';
    if (live(a)) {
      var p = a.hemispheric_power || {};
      h += facts([side("Northern hemisphere", a.north, p.north_gw, p.north_max_today, p.forecast_time), side("Southern hemisphere", a.south, p.south_gw, p.south_max_today, p.forecast_time)]) +
        '<p class="small">From the solar wind measured at ' + at(a.observation_time) + "; the model's map is for " + at(a.forecast_time) + "." +
        (a.kp_fallback === true ? " <strong>The solar wind input looks to be missing, so the model is read as running on Kp, with no lead time.</strong>" : "") +
        " NOAA states no levels for hemispheric power, and the edge at 10 is a display step, not an alert level.</p>";
    } else h += '<p class="small">No current reading from the aurora model.</p>';

    h += '<h3 id="aur-field-h">Electric field at the ground, US and southern Canada (modelled)</h3>' +
      '<p class="swx-what">When Earth\'s magnetic field changes quickly it sets up an electric field in the ground, which can push currents through long conductors such as power lines. NOAA works the field out every minute from magnetic observatories and a model of how well the ground conducts. It is not a measured field, and it is not a current in any line.</p>';
    var mod = (e && e.models) || {}, keys = ["us_canada_1d", "conus_3d_emtf"].filter(function (k) { return mod[k]; });
    if (keys.length && keys.some(function (k) { return live(mod[k]); })) {
      h += facts(keys.map(function (k) {
        var m = mod[k], x = m.max_24h, ok = live(m) && m.max;
        return fact(m.name + " model", ok ? "99% of the map at or under " + fixed(m.p99_mv_km, 1) + " mV/km" : NONE, ["Covers " + esc(m.covers) + ".",
          ok ? "Highest point now: " + fixed(m.max.mv_km, 1) + " mV/km, " + place(m.max) + (num(m.max.nearest_observatory_km) !== null ? ", " + esc(m.max.nearest_observatory_km) + " km from the nearest observatory" : "") + "." : "",
          x ? "Highest point in the last 24 hours: " + fixed(x.mv_km, 1) + " mV/km, " + place(x) + ", at " + at(x.map_time) + ", from the " + esc(x.maps) + " maps read." : ""]);
      })) + '<p class="small">Newest map ' + at(keys.map(function (k) { return mod[k].map_time || ""; }).sort().pop()) + ". mV/km is millivolts per kilometre; 1,000 mV/km is 1 volt per kilometre. " +
        "Read the highest point beside the 99% figure: one point can be an error in one observatory's data, which NOAA does not correct in real time. " +
        "NOAA's models have no value for Alaska, for Canada north of 60° N or for any other country. Noisefloor gives no level and no usual value for this field.</p>" +
        '<p class="callout"><strong>Not for running a power grid.</strong> NOAA advises caution in using these maps for that without a validation study first.</p>';
    } else h += '<p class="small">No current reading from the geoelectric field models.</p>';
    set("aur-body", h + foot(["swpc-ovation", "swpc-geoelectric"], "/methods#aurora-geoelectric"));
  }

  function render() {
    regional(); aurora(); geostationary(); drag();
    if (window.TicFold && typeof window.TicFold.scan === "function") window.TicFold.scan();
  }
  function load() { Promise.all([P.get("/data/swx/current.json"), P.get("/data/swx/geo.json")]).then(function (r) { F = r[0] || F; G = r[1] || G; render(); }); }
  load();
  setInterval(load, 10 * 60000);
  var rz = null;
  window.addEventListener("resize", function () { clearTimeout(rz); rz = setTimeout(render, 250); });
})();
