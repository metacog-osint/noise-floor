/* space-radiation.js: the lower half of the Radiation section on /space. Two things, shown apart:
   - cosmic rays at the ground, MEASURED by neutron monitors (Oulu, Dome C, South Pole and Thule), each as percent of its own usual
     level, with the two labels the file writes by fixed rules (possible ground level enhancement, Forbush decrease);
   - the dose rate at flight altitudes, MODELLED by NASA's NAIRAS (its highest value on the globe, by altitude).
   Both come from /data/swx/current.json (key `radiation`, tools/swx_radiation.py) and the chart from
   /data/swx/radiation.json. A file older than its valid_for_s, a station or a model run marked stale, or a missing
   key reads "no current reading", never a quiet one. A count rate is not a dose; a model value is not an advisory;
   nothing here is health or flight advice, and the page says so. */
(function () {
  "use strict";
  var host = document.getElementById("rad-ground");
  if (!host || !window.fetch) return;
  var MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], DAY = 86400000;
  var T = window.TicTime, ZONE = T ? T.zone() : "UTC", dayFmt = null, lastHtml = null, lastKey = null;

  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }
  function pad(n) { return (n < 10 ? "0" : "") + n; }
  function ms(s) { var t = s ? Date.parse(s) : NaN; return isFinite(t) ? t : null; }
  function num(v) { return v === null || v === undefined || !isFinite(+v) ? null : +v; }
  function hm(d) { return pad(d.getUTCHours()) + ":" + pad(d.getUTCMinutes()); }
  function dayShort(d) { return d.getUTCDate() + " " + MON[d.getUTCMonth()]; }
  function localDay(d) {
    try {
      dayFmt = dayFmt || new Intl.DateTimeFormat("en-US", { timeZone: ZONE, day: "numeric", month: "numeric" });
      var o = {}; dayFmt.formatToParts(d).forEach(function (p) { o[p.type] = p.value; });
      return +o.day + " " + MON[+o.month - 1];
    } catch (e) { return ""; }
  }
  function local(d) {                      // " (10 Dec, 10:17 PM CST)", in the reader's zone, named
    if (!T || ZONE === "UTC") return "";
    var ld = localDay(d);
    return " (" + (ld && ld !== dayShort(d) ? ld + ", " : "") + T.format(d, { date: false }) + ")";
  }
  function when(t) { var d = new Date(t); return dayShort(d) + " " + d.getUTCFullYear() + ", " + hm(d) + " UTC" + local(d); }
  function whenShort(t) { var d = new Date(t); return dayShort(d) + ", " + hm(d) + " UTC" + local(d); }
  function ago(t) {
    var m = Math.round((Date.now() - t) / 60000);
    if (m < 2) return "just now";
    if (m < 90) return m + " minutes ago";
    if (m < 48 * 60) return Math.round(m / 60) + " hours ago";
    return Math.round(m / 1440) + " days ago";
  }
  function pct(v) { return v === null ? "–" : v.toFixed(1) + "%"; }
  function get(u) { return fetch(u, { cache: "no-cache" }).then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; }); }
  function fact(title, main, subs, wide) {
    return '<div class="swx-fact' + (wide ? " wide" : "") + '"><dt>' + esc(title) + "</dt><dd>" + (main ? '<p class="v">' + main + "</p>" : "") +
      (subs || []).filter(Boolean).map(function (s) { return "<p>" + s + "</p>"; }).join("") + "</dd></div>";
  }
  function table(head, rows, nums) {
    return '<div class="tw swx-tw"><table data-tic-fold><thead><tr>' + head.map(function (h, i) {
      return "<th" + (nums.indexOf(i) >= 0 ? ' class="num"' : "") + ' scope="col">' + esc(h) + "</th>";
    }).join("") + "</tr></thead><tbody>" + rows.map(function (r) {
      return "<tr>" + r.map(function (c, i) { return "<td" + (nums.indexOf(i) >= 0 ? ' class="num"' : "") + ">" + c + "</td>"; }).join("") + "</tr>";
    }).join("") + "</tbody></table></div>";
  }
  // "2026-12-09 10:15 UTC" inside one of the file's sentences -> the same time with the reader's zone beside it
  function withZone(text) {
    return esc(text).replace(/(\d{4})-(\d\d)-(\d\d) (\d\d):(\d\d) UTC/g, function (m, y, mo, d, h, mi) {
      var t = Date.UTC(+y, +mo - 1, +d, +h, +mi);
      return isFinite(t) ? whenShort(t) : m;
    });
  }

  // ---------- the measured part
  function stationFact(s, fileOld) {
    var name = s.name + ", " + String(s.place || "").replace(/^.*?,\s*/, ""), t = ms(s.time);
    var where = (s.alt_m !== null && s.alt_m !== undefined ? Number(s.alt_m).toLocaleString("en-US") + " m above sea level" : "") +
      (s.lat !== undefined ? ", " + Math.abs(s.lat).toFixed(1) + "°" + (s.lat < 0 ? "S" : "N") : "");
    if (!s.usual || t === null) return fact(name, "No current reading", [s.error ? "The station's record could not be read this time." : "", esc(where)]);
    var v1 = num(s.pct_1h), v24 = num(s.pct_24h), old = fileOld || s.stale === true;
    var main = old ? "No current reading" : (v1 !== null ? pct(v1) : pct(v24)) + " of its usual level";
    var subs = [];
    if (old) subs.push("Last value: " + (v1 !== null ? pct(v1) : pct(v24)) + " of its usual level, to " + esc(whenShort(t)) + ", " + esc(ago(t)) + ".");
    else subs.push((v1 !== null ? "Mean of the hour to " : "Mean of the 24 hours to ") + esc(whenShort(v1 !== null ? t : ms(s.pct_24h_to) || t)) + ", " + esc(ago(t)) + ".");
    if (num(s.min_pct_24h) !== null) subs.push("Its newest 24 hours, hour by hour: " + pct(num(s.min_pct_24h)) + " to " + pct(num(s.max_pct_24h)) + ".");
    if (s.id === "DOMC") subs.push("This station's values arrive about a day late.");
    subs.push(esc(where) + ". Measured.");
    return fact(name, main, subs);
  }
  function measured(nm, fileOld) {
    var st = nm.stations || [], g = nm.possible_gle || {}, fd = nm.forbush_decrease || {};
    var h = '<h3 id="rad-ground-h">Cosmic rays at the ground (measured)</h3>' +
      '<p class="swx-what">A neutron monitor is a ground instrument that counts the particles cosmic rays make when they strike the air above it. ' +
      "Its count rate rises for minutes to hours when the sun sends out protons energetic enough to reach the ground, which is rare and is called a ground level enhancement (GLE). " +
      "It falls for days after a solar eruption has swept past Earth, which is called a Forbush decrease. Each station is given as a percent of its own usual level, " +
      "the middle value of its last 27 days. A count rate is not a radiation dose.</p>";
    h += '<dl class="swx-now">' + st.map(function (s) { return stationFact(s, fileOld); }).join("");
    var gMain = fileOld || g.flag === null || g.flag === undefined ? (g.events && g.events.length && !fileOld ? "Not yet judged" : "No current reading") : g.flag ? "Possible ground level enhancement" : "None";
    h += fact("Rise at two or more stations at once (possible GLE)", gMain, [fileOld ? "" : withZone(g.text || ""),
      "Labelled only when two or more stations rise together, one of them near sea level, and NOAA's GOES satellites measure protons at 100 MeV and above at 1 pfu or more around the same time. One station alone is never labelled. The label is Noisefloor's own, not a confirmed event."]);
    var fMain = fileOld || fd.flag === null || fd.flag === undefined ? "No current reading" : fd.flag ? "Forbush decrease" : fd.state ? "A decrease under way" : "None";
    h += fact("Lasting drop (Forbush decrease)", fMain, [fileOld ? "" : withZone(fd.text || ""),
      "Labelled when two or more stations have each been 3% or more below their usual level for 2 days or more. It is a drop in cosmic rays, not a rise in radiation."]);
    return h + "</dl>";
  }
  function daily(series) {                 // [{t, v}] hourly -> UTC-day means for the table
    var by = {}, out = [];
    series.forEach(function (p) { if (p.v === null) return; var d = Math.floor(p.t / DAY) * DAY; (by[d] = by[d] || []).push(p.v); });
    Object.keys(by).sort().forEach(function (d) { var a = by[d]; out.push({ t: +d, v: a.reduce(function (x, y) { return x + y; }, 0) / a.length, n: a.length }); });
    return out;
  }
  function grid(g) {
    var t0 = g && ms(g.start), step = g && num(g.step_s);
    if (t0 === null || !step) return [];
    return (g.pct || []).map(function (v, i) { return { t: t0 + i * step * 1000, v: num(v) }; });
  }
  var NS = "http://www.w3.org/2000/svg", LINE = ["a", "b", "c", "d"], KEY = ["swx-k-line", "swx-k-line2", "swx-k-line3", "swx-k-line4"];
  function listOf(a) { return a.length < 2 ? a.join("") : a.slice(0, -1).join(", ") + " and " + a[a.length - 1]; }
  function sv(name, attrs, parent, text) {
    var e = document.createElementNS(NS, name);
    for (var k in attrs) e.setAttribute(k, attrs[k]);
    if (text !== undefined) e.textContent = text;
    if (parent) parent.appendChild(e);
    return e;
  }
  function drawChart(box, lines) {
    var old = box.querySelector("svg"); if (old) old.remove();
    var all = []; lines.forEach(function (l) { l.pts.forEach(function (p) { if (p.v !== null) all.push(p); }); });
    if (all.length < 2) return;
    var t0 = Math.min.apply(null, all.map(function (p) { return p.t; })), t1 = Math.max.apply(null, all.map(function (p) { return p.t; })) + 3600000;
    var lo = Math.min(98, Math.floor(Math.min.apply(null, all.map(function (p) { return p.v; })))), hi = Math.max(102, Math.ceil(Math.max.apply(null, all.map(function (p) { return p.v; }))));
    var stepY = hi - lo > 40 ? 10 : hi - lo > 16 ? 5 : hi - lo > 8 ? 2 : 1;
    lo = Math.floor(lo / stepY) * stepY; hi = Math.ceil(hi / stepY) * stepY;
    var W = Math.max(280, box.clientWidth || 640), H = 240, m = { l: 44, r: 52, t: 24, b: 48 }, iw = W - m.l - m.r, ih = H - m.t - m.b;
    var X = function (t) { return m.l + iw * (t - t0) / (t1 - t0); }, Y = function (v) { return m.t + ih * (1 - (v - lo) / (hi - lo)); };
    var svg = sv("svg", { viewBox: "0 0 " + W + " " + H, width: W, height: H, role: "img",
      "aria-label": "Line chart of hourly neutron monitor count rates at " + listOf(lines.map(function (l) { return l.name; })) +
        ", each as a percent of the station's own usual level, from " + whenShort(t0) + " to " + whenShort(t1) + ". The values by day are in the table below." });
    for (var v = lo; v <= hi + 1e-9; v += stepY) {
      sv("line", { x1: m.l, x2: m.l + iw, y1: Y(v), y2: Y(v), class: "hgrid" }, svg);
      sv("text", { x: m.l - 6, y: Y(v) + 4, "text-anchor": "end" }, svg, v + "%");
    }
    sv("text", { x: 0, y: 11, class: "lbl" }, svg, "Percent of the station's own usual level");
    sv("text", { x: m.l + iw / 2, y: H - 4, class: "lbl", "text-anchor": "middle" }, svg, "Day (UTC)");
    var lastX = -100;
    for (var t = Math.ceil(t0 / DAY) * DAY; t <= t1; t += DAY) {
      var x = X(t);
      if (x - lastX < 56) continue;
      lastX = x;
      sv("line", { x1: x, x2: x, y1: m.t + ih, y2: m.t + ih + 4, class: "axis" }, svg);
      sv("text", { x: x, y: m.t + ih + 22, "text-anchor": "middle" }, svg, dayShort(new Date(t)));
    }
    sv("line", { x1: m.l, x2: m.l + iw, y1: m.t + ih, y2: m.t + ih, class: "axis" }, svg);
    sv("line", { x1: m.l, x2: m.l + iw, y1: Y(100), y2: Y(100), class: "swx-refline" }, svg);
    sv("text", { x: m.l + iw + 5, y: Y(100) + 4, class: "lbl" }, svg, "Usual");
    lines.forEach(function (ln, i) {
      var d = "", prev = null;
      ln.pts.forEach(function (p) {
        if (p.v === null) { prev = null; return; }
        d += (prev !== null && p.t - prev <= 1.5 * 3600000 ? "L" : "M") + X(p.t).toFixed(1) + " " + Y(p.v).toFixed(1);
        prev = p.t;
      });
      sv("path", { d: d, class: "swx-line " + LINE[i % LINE.length] }, svg);
    });
    box.insertBefore(svg, box.firstChild);
  }

  // ---------- the modelled part
  function modelled(dose, adv, fileOld) {
    var rows = dose.max_effective_dose_rate || [], tv = ms(dose.valid), old = fileOld || dose.stale === true || !rows.length;
    var at = function (km) { return rows.filter(function (r) { return r.alt_km === km; })[0] || null; };
    var r11 = at(11), lv = dose.icao_levels || {};
    var h = '<h3 id="rad-dose-h">Dose rate at flight altitudes (modelled)</h3>' +
      '<p class="swx-what">NAIRAS is a NASA computer model of the radiation that cosmic rays and solar particles produce in the atmosphere. Each hour it gives an effective dose rate, ' +
      "in microsieverts per hour (µSv/h), for every point of the globe at several altitudes. Noisefloor shows only the model's highest value anywhere on the globe at each altitude. " +
      "It is a model output: nothing here measures dose, and it is not the dose on any flight.</p>";
    h += '<dl class="swx-now">';
    if (old) {
      h += fact("Modelled highest dose rate at 11 km (about 36,000 ft)", "No current reading",
        [rows.length && r11 && tv !== null ? "Last model hour read: " + esc(whenShort(tv)) + ", " + esc(ago(tv)) + ", when the value was " + r11.usv_h.toFixed(1) + " µSv/h." :
          "NASA's file for the model could not be read this time.", "Modelled, not measured."]);
    } else {
      h += fact("Modelled highest dose rate at 11 km (about 36,000 ft)", r11 ? r11.usv_h.toFixed(1) + " µSv/h" : "–",
        ["Model hour " + esc(whenShort(tv)) + ", " + esc(ago(tv)) + ". The highest value anywhere on the globe, which in calm conditions is near the poles.", "Modelled, not measured."]);
    }
    var inForce = adv && adv.listing_read ? (adv.in_force || []) : null;
    h += fact("ICAO radiation advisory", fileOld || inForce === null ? "Not read" : inForce.length ? inForce.length + " in force" : "None in force",
      [inForce && inForce.length ? 'Listed under <a href="#notices">Alerts and advisories</a> above: ' + esc(inForce.join(", ")) + "." : "",
        "ICAO is the UN's civil aviation body. Its space weather centres issue a radiation advisory when they judge the dose rate at flight levels has reached " +
        esc(lv.moderate_usv_h || 30) + " µSv/h (moderate) or " + esc(lv.severe_usv_h || 80) + " µSv/h (severe). The advisory is the centre's own statement. A model value is not an advisory."]);
    h += "</dl>";
    if (!old) {
      h += '<details class="table-view"><summary>Show the model\'s value at each altitude</summary>' + table(["Altitude", "Modelled highest effective dose rate, µSv/h", "Within the flight levels ICAO's moderate level is issued for (FL250 to FL460)"],
        rows.map(function (r) { return [esc(r.alt_km + " km (about " + Number(r.alt_ft).toLocaleString("en-US") + " ft)"), r.usv_h.toFixed(1), r.in_fl250_460 ? "Yes" : "No"]; }), [1]) +
        '<p class="small">20 km and 40 km are above airliners. The model\'s value there is higher in calm conditions too, and ICAO\'s levels are not written for those altitudes.' +
        ((dose.inputs_missing || []).length ? " Neutron monitor inputs this model run listed as missing: " + esc(dose.inputs_missing.join(", ")) + "." : "") + "</p></details>";
    }
    return h;
  }

  function render(cur, ser) {
    var rad = cur && cur.radiation, gen = cur ? ms(cur.generated) : null;
    if (!rad || gen === null) {
      var none = '<p class="small">The ground count rates and the modelled dose rate have no current reading.</p>';
      if (lastHtml !== none) { lastHtml = none; host.innerHTML = none; }
      return;
    }
    var fileOld = (Date.now() - gen) / 1000 > (num(cur.valid_for_s) || 10800);
    var nm = rad.measured_neutron_monitors || {}, dose = rad.modelled_dose || {};
    var nmdb = (cur.sources || []).filter(function (s) { return s && s.id === "nmdb-nest"; })[0] || null;      // NMDB's acknowledgement, the stations' credits and conditions
    var html = measured(nm, fileOld) + '<div class="chart-card" id="rad-nm-card"><h3>Neutron monitor count rates, hour by hour</h3>' +
      '<p class="sub"></p><div class="chart"></div><div class="chart-legend"></div><details class="table-view"><summary>Show these values as a table</summary><div class="swx-table"></div></details></div>' +
      modelled(dose, rad.icao_radiation_advisories, fileOld) +
      '<p class="callout"><strong>Not health advice and not flight advice.</strong> The count rates are unchecked real-time measurements at a few ground stations. The dose figures are research model output, ' +
      "not a dose anyone received. For a flight, the airline and the aviation authority are the source; for health, a doctor or a radiation protection authority.</p>" +
      '<p class="small">Noisefloor\'s file, written ' + esc(ago(gen)) + ", at " + esc(when(gen)) + ". " +
      (nm.stations || []).filter(function (s) { return s.source !== "nmdb-nest"; }).map(function (s) { return esc(s.credit || ""); }).filter(Boolean).join(". ") + ". " +
      (nmdb ? esc(nmdb.credit || "") + " " + esc(nmdb.conditions || "") + " " : "") +
      "NAIRAS: " + esc(((cur.sources || []).filter(function (s) { return s && s.id === "nairas-iswa"; })[0] || {}).credit || "NASA Langley Research Center, run at NASA's CCMC") +
      ' <a href="/methods#space-weather-radiation">How these values and labels are produced</a>.</p>';
    var key = html + "|" + (ser ? ser.generated : "");
    if (key === lastKey) return;
    lastKey = key; lastHtml = html;
    host.innerHTML = html;
    var card = document.getElementById("rad-nm-card"), sts = (ser && ser.stations) || [];
    var lines = sts.map(function (s) { return { name: s.name, pts: grid(s.hourly) }; }).filter(function (l) { return l.pts.length > 1; });
    if (!lines.length) { card.hidden = true; return; }
    card.querySelector(".sub").textContent = "Each station's hourly count rate as a percent of its own usual level (the middle value of its last 27 days). Measured; unchecked by the stations.";
    card.querySelector(".chart-legend").innerHTML = lines.map(function (l, i) { return '<span><i class="' + KEY[i % KEY.length] + '"></i>' + esc(l.name) + "</span>"; }).join("") +
      '<span><i class="swx-k-ref"></i>Usual: 100% of the station\'s own usual level</span>';
    var days = {}, order = [];
    lines.forEach(function (l, i) { daily(l.pts).forEach(function (d) { if (!days[d.t]) { days[d.t] = []; order.push(d.t); } days[d.t][i] = d; }); });
    order.sort(function (a, b) { return b - a; });
    card.querySelector(".swx-table").innerHTML = table(["UTC day"].concat(lines.map(function (l) { return l.name + ", mean of the day's hours, % of usual"; })),
      order.map(function (t) { var d = new Date(t); return [esc(dayShort(d) + " " + d.getUTCFullYear())].concat(lines.map(function (l, i) { return days[t][i] ? days[t][i].v.toFixed(1) : "–"; })); }),
      lines.map(function (l, i) { return i + 1; }));
    drawChart(card.querySelector(".chart"), lines);
    if (window.TicFold && typeof window.TicFold.scan === "function") window.TicFold.scan(host);
  }
  function load() { Promise.all([get("/data/swx/current.json"), get("/data/swx/radiation.json")]).then(function (r) { render(r[0], r[1]); }); }
  load();
  setInterval(load, 10 * 60000);
  var rz = null;
  window.addEventListener("resize", function () { clearTimeout(rz); rz = setTimeout(function () { lastKey = null; load(); }, 300); });
})();
