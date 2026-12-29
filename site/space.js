/* space.js: the Space weather page (/space). Two sources, shown apart:
   - /data/swx/current.json (tools/swx_now.py, built at each site update): levels, series for the charts, NOAA's
     forecasts, alerts and the effect lines. A file older than its valid_for_s, or one whose NOAA source or effect
     lines are marked stale, gives "no current reading", never a quiet one.
   - NOAA SWPC's public JSON (services.swpc.noaa.gov, US public domain, CORS open), read by the browser when the page
     opens and every five minutes: the NOAA scales, planetary Kp, the latest X-ray flare class, GOES protons and
     electrons, and the solar wind. Live values carry their own times. NOAA's 1-minute estimated Kp is left out: it
     restarts from 0 at the top of every 3-hour window, so a reading there would look like a calm one.
   An effect line is quoted from the file word for word, and only while NOAA's live levels are the ones it was written
   at. When they differ the page shows NOAA's own description of the live level (/data/swx/scales.json, when the site
   has it) or the file's line with its time. Shading and bar colours only tell observed, estimated and forecast apart;
   the named dashed lines are NOAA's own thresholds.
   The page opens on four blocks drawn here (renderDay): what is observed now, NOAA's forecast with NASA's forecast
   CME arrivals, the effect lines, and the alerts and advisories. Observed and forecast are separate blocks. The
   sections below them hold each subject in full (space-parts.js shows one at a time). */
(function () {
  "use strict";
  var top = document.getElementById("swx-top");
  if (!top || !window.fetch) return;
  var $ = function (id) { return document.getElementById(id); };
  var SWPC = "https://services.swpc.noaa.gov/";
  var LIVE = { scales: "products/noaa-scales.json", kp: "products/noaa-planetary-k-index.json",
               flare: "json/goes/primary/xray-flares-latest.json", protons: "json/goes/primary/integral-protons-6-hour.json",
               electrons: "json/goes/primary/integral-electrons-6-hour.json", speed: "products/summary/solar-wind-speed.json",
               mag: "products/summary/solar-wind-mag-field.json" };
  var NOAA_SCALES = "https://www.spaceweather.gov/noaa-scales-explanation", METHOD = "/methods#space-weather-effects";
  var NAMES = ["none", "minor", "moderate", "strong", "severe", "extreme"];
  var MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  var H3 = 3 * 3600000, DAY = 86400000, FRESH_MIN = 90;      // a live value older than 90 minutes is not a current reading
  var F = null, N = null, WORDS = null, liveState = "loading", fileState = "loading", lastGen = null;

  // ---------- small helpers
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }
  function pad(n) { return (n < 10 ? "0" : "") + n; }
  function num(v) { return v === null || v === undefined || v === "" || !isFinite(+v) ? null : +v; }
  function ms(s) {                         // NOAA's and the file's time strings -> ms (UTC), or null
    if (s === null || s === undefined || s === "") return null;
    if (typeof s === "number") return s;
    s = String(s).trim().replace(" ", "T").replace(/\.\d+/, "");
    var t = Date.parse(/Z$|[+-]\d\d:?\d\d$/.test(s) ? s : s + "Z");
    return isFinite(t) ? t : null;
  }
  function hm(d) { return pad(d.getUTCHours()) + ":" + pad(d.getUTCMinutes()); }
  function dayShort(d) { return d.getUTCDate() + " " + MON[d.getUTCMonth()]; }
  function dayText(d) { return dayShort(d) + " " + d.getUTCFullYear(); }                 // "11 Dec 2026"
  function isoDayText(s) { var t = /^\d{4}-\d{2}-\d{2}/.test(String(s)) ? ms(String(s).slice(0, 10) + "T00:00:00Z") : null; return t === null ? String(s) : dayText(new Date(t)); }
  var T = window.TicTime, ZONE = T ? T.zone() : "UTC", dayFmt = null;
  function localDay(d) {                   // the day in the reader's zone, "10 Dec"
    try {
      dayFmt = dayFmt || new Intl.DateTimeFormat("en-US", { timeZone: ZONE, day: "numeric", month: "numeric" });
      var o = {}; dayFmt.formatToParts(d).forEach(function (p) { o[p.type] = p.value; });
      return +o.day + " " + MON[+o.month - 1];
    } catch (e) { return ""; }
  }
  function local(d) {                      // " (8:03 PM CST)", with the day when it differs from the UTC day
    if (!T || ZONE === "UTC") return "";
    var ld = localDay(d);
    return " (" + (ld && ld !== dayShort(d) ? ld + ", " : "") + T.format(d, { date: false }) + ")";
  }
  function both(t) { var d = new Date(t); return dayText(d) + ", " + hm(d) + " UTC" + local(d); }      // "11 Dec 2026, 02:03 UTC (10 Dec, 8:03 PM CST)"
  function bothShort(t) { var d = new Date(t); return dayShort(d) + ", " + hm(d) + " UTC" + local(d); }
  function ago(t) {
    var m = Math.round((Date.now() - t) / 60000);
    if (m < 2) return "just now";
    if (m < 90) return m + " minutes ago";
    if (m < 48 * 60) return Math.round(m / 60) + " hours ago";
    return Math.round(m / 1440) + " days ago";
  }
  function fx(v, nd) { return v === null || v === undefined ? "–" : Number(v).toFixed(nd); }
  function flux(v) { return v === null ? "–" : v >= 100 ? Math.round(v).toLocaleString("en-US") : v >= 10 ? v.toFixed(1) : v.toFixed(2); }
  function median(a) {
    a = a.filter(function (x) { return x !== null && isFinite(x); }).sort(function (x, y) { return x - y; });
    return a.length ? (a.length % 2 ? a[(a.length - 1) / 2] : (a[a.length / 2 - 1] + a[a.length / 2]) / 2) : null;
  }
  function scaleText(X, n) { return n === null || n === undefined ? "No current reading" : n > 0 ? X + n + " (" + (NAMES[n] || "") + ")" : X + "0, below " + X + "1"; }
  function get(u, timeout) {
    var ctl = window.AbortController ? new AbortController() : null, timer = ctl ? setTimeout(function () { ctl.abort(); }, timeout || 15000) : null;
    return fetch(u, { cache: "no-store", signal: ctl ? ctl.signal : undefined }).then(function (r) { return r.ok ? r.json() : null; })
      .catch(function () { return null; }).then(function (d) { if (timer) clearTimeout(timer); return d; });
  }
  function table(head, rows, nums, id) {   // rows hold escaped HTML; a long table opens in a ten-row window (tic-fold.js)
    nums = nums || [];
    return '<div class="tw swx-tw"><table data-tic-fold' + (id ? ' id="' + id + '"' : "") + "><thead><tr>" + head.map(function (h, i) {
      return "<th" + (nums.indexOf(i) >= 0 ? ' class="num"' : "") + ' scope="col">' + esc(h) + "</th>";
    }).join("") + "</tr></thead><tbody>" + rows.map(function (r) {
      return "<tr>" + r.map(function (c, i) { return "<td" + (nums.indexOf(i) >= 0 ? ' class="num"' : "") + ">" + c + "</td>"; }).join("") + "</tr>";
    }).join("") + "</tbody></table></div>";
  }
  function fact(title, main, subs, wide) {
    return '<div class="swx-fact' + (wide ? " wide" : "") + '"><dt>' + esc(title) + "</dt><dd>" + (main ? '<p class="v">' + main + "</p>" : "") +
      (subs || []).filter(Boolean).map(function (s) { return /^<(p|ul)\b/.test(s) ? s : "<p>" + s + "</p>"; }).join("") + "</dd></div>";
  }
  var drawn = {};                          // what each block last held, so a refresh that changes nothing leaves the page alone
  function set(id, html) { var el = $(id); if (el && drawn[id] !== html) { drawn[id] = html; el.innerHTML = html; } }

  // ---------- which reading is current
  function fileTime() { return F ? ms(F.generated) : null; }
  function noaaSource() { return ((F && F.sources) || []).filter(function (s) { return s && s.id === "noaa-swpc"; })[0] || null; }
  function fileStale() {                   // older than valid_for_s, or the file's NOAA source is marked stale
    var t = fileTime(), s = noaaSource();
    return t === null || (Date.now() - t) / 1000 > (num(F.valid_for_s) || 10800) || !!(s && s.stale === true);
  }
  function fileNote() { var t = fileTime(); return t === null ? "" : "Noisefloor's file, written " + ago(t); }
  function fileFull() { var t = fileTime(); return t === null ? "" : fileNote() + ", at " + both(t); }
  // a live value with its own time wins while it is fresh; then the file's value while the file is current; an older
  // value is kept only as "last", never as the level now
  function pick(lv, lt, fv, ft) {
    if (lv !== null && lv !== undefined && lt !== null && Date.now() - lt <= FRESH_MIN * 60000) return { v: lv, t: lt, src: "live" };
    if (fv !== null && fv !== undefined && F) return { v: fv, t: ft, src: fileStale() ? "old" : "file" };
    if (lv !== null && lv !== undefined && lt !== null) return { v: lv, t: lt, src: "old" };
    return { v: null, t: null, src: null };
  }
  function srcTag(p) { return p.src === "live" ? "read from NOAA SWPC just now" : p.src === "file" ? "from " + fileNote() : ""; }
  function valLine(label, p, fmt) {        // "Label: value, at time (source)" or the no-reading forms
    if (p.v === null) return esc(label) + ": no reading.";
    var when = p.t !== null ? " at " + esc(bothShort(p.t)) : "";
    if (p.src === "old") return esc(label) + ": no current reading. Last value " + fmt(p.v) + when + ".";
    return esc(label) + ": <strong>" + fmt(p.v) + "</strong>" + when + ", " + esc(srcTag(p)) + ".";
  }
  function liveScale(X, key) { var s = N && N.scales && N.scales[key] && N.scales[key][X]; return s ? num(s.Scale) : null; }
  function liveScaleTime() { var s = N && N.scales && N.scales["0"]; return s && s.DateStamp ? ms(s.DateStamp + "T" + (s.TimeStamp || "00:00:00")) : null; }
  function scale(X) {                      // NOAA's level now and over the last 24 hours, with its time and source
    var fs = (F && F.scales && F.scales[X]) || {}, p = pick(liveScale(X, "0"), liveScaleTime(), num(fs.now), F && F.scales ? ms(F.scales.noaa_updated) || fileTime() : null);
    p.max24 = p.src === "live" || (p.src === "old" && num(fs.now) === null) ? liveScale(X, "-1") : num(fs.max_24h);
    return p;
  }
  // the level an effect line is written at: the higher of now and the last 24 hours (tools/swx_now.py)
  function effLevel(p) { return p.v === null ? null : Math.max(p.v, p.max24 || 0); }
  function fileEffLevel(X) { var fs = F && F.scales && F.scales[X]; return fs && num(fs.now) !== null ? Math.max(num(fs.now), num(fs.max_24h) || 0) : null; }
  function latestRow(rows, energy) {
    var best = null;
    (rows || []).forEach(function (r) {
      if (!r || (energy && r.energy !== energy) || num(r.flux) === null || ms(r.time_tag) === null) return;
      if (!best || ms(r.time_tag) > ms(best.time_tag)) best = r;
    });
    return best;
  }

  // ---------- effect lines
  var DEPS = { gnss: "GSR", hf: "RSG", satcom: "G", spacecraft: "GS" };
  function noaaWords(letters, sc, re) {    // NOAA's own description of each live level at 1 or above (re: only the entries that match)
    var out = "";
    if (WORDS === null && letters.split("").some(function (X) { return effLevel(sc[X]) >= 1; })) {      // asked for once, when first needed
      WORDS = false;
      get("/data/swx/scales.json").then(function (d) { if (d && d.levels) { WORDS = d; render(); } });
    }
    if (!WORDS || !WORDS.levels) return out;
    letters.split("").forEach(function (X) {
      var n = effLevel(sc[X]), w = n ? WORDS.levels[X + n] : null;
      var list = ((w && w.effects) || []).filter(function (e) { return e && e.text && (!re || re.test((e.label || "") + " " + e.text)); });
      if (!list.length) return;
      out += "<p>NOAA's own description of " + X + n + (w.descriptor ? " (" + esc(String(w.descriptor).toLowerCase()) + ")" : "") +
        (sc[X].v >= n ? "" : ", reached in the last 24 hours") + ":</p><ul>" + list.map(function (e) {
          return "<li>" + (e.label ? "<strong>" + esc(e.label) + "</strong> " : "") + esc(e.text) + "</li>";
        }).join("") + "</ul>";
    });
    return out ? out + '<p class="small">Quoted from <a href="' + esc(WORDS.url || NOAA_SCALES) + '">NOAA\'s Space Weather Scales</a>.</p>' : "";
  }
  function effect(key, name, letters, sc, elec, re, brief) {
    var e = F && F.effects && F.effects[key], ft = fileTime(), head = "<strong>" + esc(name) + ".</strong> ";
    var more = ' <a href="' + METHOD + '">How these lines are written</a>.';
    var live = DEPS[key].split("").every(function (X) { return sc[X].src === "live"; });
    if (!e || !e.text || F.effects.stale === true) {
      var w0 = live ? noaaWords(letters, sc, re) : "";
      return "<p>" + head + "No current reading from Noisefloor's file.</p>" + w0;
    }
    var quote = '<span class="swx-quote">' + esc(e.text) + "</span>";
    var fold = brief && e.level === "none" && !/Forecast: /.test(e.text) ? '<details class="swx-fold"><summary><strong>' + esc(name) + '</strong> <span class="when">none expected at this level</span></summary><p>' + quote + "</p></details>" : "";
    if (!live) {
      if (fileStale()) return "<p>" + head + "No current reading from Noisefloor's file: it was written " + esc(ago(ft)) + ", at " + esc(both(ft)) +
        ", and NOAA could not be read from your browser.</p>";
      return fold || "<p>" + head + quote + "</p>" + (brief ? "" : '<p class="small">From ' + esc(fileFull()) + "." + more + "</p>");
    }
    var changed = DEPS[key].split("").filter(function (X) { return effLevel(sc[X]) !== fileEffLevel(X); });
    var eSide = key === "spacecraft" && elec && elec.src === "live" && F.particles && num(F.particles.electrons_2mev_pfu) !== null &&
      (elec.v >= elec.alert) !== (num(F.particles.electrons_2mev_pfu) >= elec.alert);
    if (!changed.length && !eSide) {
      return fold || "<p>" + head + quote + "</p>" + (brief ? "" : '<p class="small">Written ' + esc(both(ft)) + ". NOAA's levels read just now are the ones it was written at." + more + "</p>");
    }
    var why = changed.map(function (X) {
      var n = effLevel(sc[X]);
      return "NOAA's " + X + " level " + (sc[X].v >= n ? "is now " + scaleText(X, n) : "reached " + scaleText(X, n) + " in the last 24 hours") + "; the line was written at " + scaleText(X, fileEffLevel(X));
    });
    if (eSide) why.push("electron flux is now " + (elec.v >= elec.alert ? "over" : "under") + " NOAA's alert level");
    var w = noaaWords(letters, sc, re);
    return "<p>" + head + esc(why.join(". ").replace(/^e/, "E")) + ".</p>" + (w || "<p>Noisefloor's line as of " + esc(both(ft)) + ": " + quote + "</p>") +
      '<p class="small">' + (w ? "Noisefloor's own line was written " + esc(both(ft)) + " at an earlier level, so it is not shown." : "It is not a current reading.") + (brief ? "" : more) + "</p>";
  }

  // ---------- charts (SVG; colours come from the stylesheet's tokens, so light and dark follow the page)
  var NS = "http://www.w3.org/2000/svg";
  function sv(name, attrs, parent, text) {
    var e = document.createElementNS(NS, name);
    for (var k in attrs) e.setAttribute(k, attrs[k]);
    if (text !== undefined) e.textContent = text;
    if (parent) parent.appendChild(e);
    return e;
  }
  function tipFor(box) {
    var t = box.querySelector(".chart-tip");
    if (!t) { t = document.createElement("div"); t.className = "chart-tip"; t.hidden = true; box.appendChild(t); }
    return {
      show: function (x, y, title, rows) {
        t.textContent = "";
        var h = document.createElement("div"); h.className = "t"; h.textContent = title; t.appendChild(h);
        rows.forEach(function (r) {
          var row = document.createElement("div"); row.className = "r";
          var i = document.createElement("i"); i.className = r.k; row.appendChild(i);
          var b = document.createElement("b"); b.textContent = r.value; row.appendChild(b);
          var s = document.createElement("span"); s.textContent = r.label; row.appendChild(s);
          t.appendChild(row);
        });
        t.hidden = false;
        t.style.left = Math.max(0, Math.min(x + 12, box.clientWidth - t.offsetWidth)) + "px";
        t.style.top = Math.max(0, y - t.offsetHeight - 10) + "px";
      },
      hide: function () { t.hidden = true; }
    };
  }
  /* One chart. o: aria, t0, t1 (ms), y0, y1, log, yTicks [{v, label}], yTitle, xTitle, xTicks [{t, label}], vlines [t],
     bands [{t0, t1}], refs [{v, label}] (named lines, labelled in the right margin), now (ms),
     bars [{t0, t1, v, k}], lines [{k, pts [{t, v}], gap, dots, r}], items [{t, v, title, rows}] for the pointer and the keyboard. */
  function chart(box, o) {
    var old = box.querySelector("svg"); if (old) old.remove();
    var W = Math.max(280, box.clientWidth || 640), H = o.h || 240, m = { l: 40, r: o.refs && o.refs.length ? 46 : 14, t: 24, b: 48 };
    var iw = W - m.l - m.r, ih = H - m.t - m.b, la = o.log ? Math.log10(o.y0) : 0, lb = o.log ? Math.log10(o.y1) : 0;
    var X = function (t) { return m.l + iw * (t - o.t0) / (o.t1 - o.t0); };
    var Y = function (v) {
      v = Math.min(Math.max(v, o.y0), o.y1);
      return m.t + ih * (1 - (o.log ? (Math.log10(v) - la) / (lb - la) : (v - o.y0) / (o.y1 - o.y0)));
    };
    var svg = sv("svg", { viewBox: "0 0 " + W + " " + H, width: W, height: H, role: "img", "aria-label": o.aria });
    (o.bands || []).forEach(function (b) { sv("rect", { x: X(b.t0), y: m.t, width: Math.max(0, X(b.t1) - X(b.t0)), height: ih, class: "swx-band" }, svg); });
    o.yTicks.forEach(function (k) {
      sv("line", { x1: m.l, x2: m.l + iw, y1: Y(k.v), y2: Y(k.v), class: "hgrid" }, svg);
      sv("text", { x: m.l - 6, y: Y(k.v) + 4, "text-anchor": "end" }, svg, k.label);
    });
    (o.vlines || []).forEach(function (t) { if (t > o.t0 && t < o.t1) sv("line", { x1: X(t), x2: X(t), y1: m.t, y2: m.t + ih, class: "hgrid" }, svg); });
    sv("text", { x: 0, y: 11, class: "lbl" }, svg, o.yTitle);
    sv("text", { x: m.l + iw / 2, y: H - 4, class: "lbl", "text-anchor": "middle" }, svg, o.xTitle);
    var placed = [];                       // day labels first, then the in-between ones where 50 px is free on both sides
    [0, 1].forEach(function (pass) {
      (o.xTicks || []).forEach(function (k) {
        var x = X(k.t);
        if ((k.minor ? 1 : 0) !== pass || x < m.l - 1 || x > m.l + iw + 1 || placed.some(function (q) { return Math.abs(q - x) < 50; })) return;
        placed.push(x);
        sv("line", { x1: x, x2: x, y1: m.t + ih, y2: m.t + ih + 4, class: "axis" }, svg);
        sv("text", { x: x, y: m.t + ih + 22, "text-anchor": "middle" }, svg, k.label);
      });
    });
    sv("line", { x1: m.l, x2: m.l + iw, y1: m.t + ih, y2: m.t + ih, class: "axis" }, svg);
    (o.bars || []).forEach(function (b) {
      if (b.v === null || !(b.v > o.y0)) return;
      var x0 = X(b.t0), w = Math.max(1, X(b.t1) - x0 - 1);
      sv("rect", { x: (x0 + 0.5).toFixed(1), y: Y(b.v).toFixed(1), width: w.toFixed(1), height: (m.t + ih - Y(b.v)).toFixed(1), class: "swx-bar " + b.k }, svg);
    });
    (o.lines || []).forEach(function (ln) {
      var d = "", prev = null;
      ln.pts.forEach(function (p) {
        if (p.v === null) { prev = null; return; }
        d += (prev !== null && p.t - prev <= ln.gap ? "L" : "M") + X(p.t).toFixed(1) + " " + Y(p.v).toFixed(1);
        prev = p.t;
      });
      sv("path", { d: d, class: "swx-line " + ln.k }, svg);
      if (ln.dots) ln.pts.forEach(function (p) { if (p.v !== null) sv("circle", { cx: X(p.t).toFixed(1), cy: Y(p.v).toFixed(1), r: ln.r || 2, class: "swx-dot " + ln.k }, svg); });
    });
    (o.refs || []).forEach(function (r) {
      if (r.v < o.y0 || r.v > o.y1) return;
      sv("line", { x1: m.l, x2: m.l + iw, y1: Y(r.v), y2: Y(r.v), class: "swx-refline" }, svg);
      sv("text", { x: m.l + iw + 5, y: Y(r.v) + 4, class: "lbl" }, svg, r.label);
    });
    if (o.now && o.now > o.t0 && o.now < o.t1) sv("line", { x1: X(o.now), x2: X(o.now), y1: m.t, y2: m.t + ih, class: "swx-nowline" }, svg);
    var items = o.items || [];
    if (items.length) {
      var xh = sv("line", { class: "xhair", y1: m.t, y2: m.t + ih, x1: -10, x2: -10, visibility: "hidden" }, svg);
      var hit = sv("rect", { x: m.l, y: m.t, width: iw, height: ih, fill: "transparent", tabindex: 0, "aria-label": o.aria + " Arrow keys step through the values." }, svg);
      var tip = tipFor(box), cur = items.length - 1;
      var at = function (i) {
        cur = Math.max(0, Math.min(items.length - 1, i));
        var it = items[cur], x = X(it.t);
        xh.setAttribute("x1", x); xh.setAttribute("x2", x); xh.setAttribute("visibility", "visible");
        tip.show(x, it.v === null || it.v === undefined ? m.t + ih : Y(it.v), it.title, it.rows);
      };
      var off = function () { tip.hide(); xh.setAttribute("visibility", "hidden"); };
      hit.addEventListener("pointermove", function (ev) {
        var r = svg.getBoundingClientRect(), px = (ev.clientX - r.left) * W / (r.width || W), best = 0, bd = Infinity;
        items.forEach(function (it, i) { var d = Math.abs(X(it.t) - px); if (d < bd) { bd = d; best = i; } });
        at(best);
      });
      hit.addEventListener("pointerleave", off);
      hit.addEventListener("focus", function () { at(cur); });
      hit.addEventListener("blur", off);
      hit.addEventListener("keydown", function (ev) {
        if (ev.key === "ArrowRight") { at(cur + 1); ev.preventDefault(); }
        if (ev.key === "ArrowLeft") { at(cur - 1); ev.preventDefault(); }
      });
    }
    box.insertBefore(svg, box.firstChild);
  }
  // a chart card, built once so an opened table stays open when the values refresh
  function card(host, id, title) {
    var c = $(id);
    if (c) return c;
    c = document.createElement("div"); c.className = "chart-card"; c.id = id;
    c.innerHTML = "<h3>" + esc(title) + '</h3><p class="sub"></p><div class="chart"></div><div class="chart-legend"></div>' +
      '<details class="table-view"><summary>Show these values as a table</summary><div class="swx-table"></div></details>';
    $(host).appendChild(c);
    return c;
  }
  function fillCard(c, sub, legend, tableHtml) {
    var s = c.querySelector(".sub"), l = c.querySelector(".chart-legend"), t = c.querySelector(".swx-table");
    if (s.innerHTML !== sub) s.innerHTML = sub;
    var lh = legend.map(function (x) { return '<span><i class="' + x[0] + '"></i>' + esc(x[1]) + "</span>"; }).join("");
    if (l.innerHTML !== lh) l.innerHTML = lh;
    if (t._html !== tableHtml) { t._html = tableHtml; t.innerHTML = tableHtml; }
    return c.querySelector(".chart");
  }
  function dayTicks(t0, t1, half) {        // UTC midnights ("9 Dec"), and noons when asked
    var out = [], t = Math.ceil(t0 / DAY) * DAY;
    if (half && t - DAY / 2 >= t0) out.push({ t: t - DAY / 2, label: "12:00", minor: true });
    for (; t <= t1; t += DAY) {
      out.push({ t: t, label: dayShort(new Date(t)) });
      if (half && t + DAY / 2 <= t1) out.push({ t: t + DAY / 2, label: "12:00", minor: true });
    }
    return out;
  }
  function midnights(t0, t1) { var out = []; for (var t = Math.ceil(t0 / DAY) * DAY; t <= t1; t += DAY) out.push(t); return out; }
  function fileCredit() { return fileTime() === null ? "" : " Series from " + esc(fileFull()) + "."; }

  // Kp by 3-hour window: the file's observed and estimated values, NOAA's live observed values over them, then
  // NOAA's forecast for the windows that have neither
  function kpRows() {
    var by = {}, ix = (F && F.indices) || {};
    (ix.kp_forecast || []).forEach(function (r) { var t = ms(r.start); if (t !== null && num(r.kp) !== null) by[t] = { t: t, kp: +r.kp, kind: "forecast" }; });
    (ix.kp_3h || []).forEach(function (r) { var t = ms(r.start); if (t !== null && num(r.kp) !== null) by[t] = { t: t, kp: +r.kp, kind: r.kind === "estimated" ? "estimated" : "observed" }; });
    var since = Date.now() - 7 * DAY - H3;
    ((N && N.kp) || []).forEach(function (r) { var t = ms(r.time_tag); if (t !== null && t >= since && num(r.Kp) !== null) by[t] = { t: t, kp: +r.Kp, kind: "observed" }; });
    return Object.keys(by).map(function (k) { return by[k]; }).sort(function (a, b) { return a.t - b.t; });
  }
  var KIND = { observed: ["swx-k-obs", "observed"], estimated: ["swx-k-est", "estimated"], forecast: ["swx-k-fc", "NOAA's forecast"] };
  var KP_TICKS = [0, 3, 5, 7, 9].map(function (v) { return { v: v, label: String(v) }; });

  function drawKp(rows) {
    if (!rows.length) return;
    var c = card("geo-charts", "kp-card", "Kp over the last 7 days, with NOAA's forecast");
    var fc = rows.filter(function (r) { return r.kind === "forecast"; }), t0 = rows[0].t, t1 = rows[rows.length - 1].t + H3;
    var issued = F && F.indices && ms(F.indices.kp_forecast_issued);
    var box = fillCard(c, "One bar for each 3-hour window." + (fc.length && issued ? " Forecast issued by NOAA " + esc(both(issued)) + "." : "") + fileCredit(),
      [["box swx-k-obs", "Observed"], ["box swx-k-est", "Estimated: NOAA's preliminary value"], ["box swx-k-fc", "NOAA's forecast"],
       ["swx-k-ref", "G1 begins at Kp 5−, written 4.67 (line drawn at 5)"], ["swx-k-now", "Now"], ["box swx-k-band", "Shaded: forecast windows, not a level"]],
      table(["Window start", "Kp", "Kind"], rows.map(function (r) { return [esc(bothShort(r.t)), fx(r.kp, 2), esc(KIND[r.kind][1])]; }), [1], "kp-table"));
    var seen = rows.filter(function (r) { return r.kind !== "forecast"; }), mx = Math.max.apply(null, seen.map(function (r) { return r.kp; }).concat([0]));
    chart(box, {
      aria: "Bar chart of the planetary Kp index for each 3-hour window over the last 7 days" + (fc.length ? ", followed by NOAA's forecast" : "") +
        ". The highest observed or estimated value is " + fx(mx, 2) + ". NOAA's G1 begins at Kp 5−, written 4.67.",
      t0: t0, t1: t1, y0: 0, y1: 9, yTicks: KP_TICKS, yTitle: "Kp (0 to 9)", xTitle: "Day (UTC)", xTicks: dayTicks(t0, t1), vlines: midnights(t0, t1),
      bands: fc.length ? [{ t0: Math.max(fc[0].t, Math.min(Date.now(), t1)), t1: t1 }] : [], refs: [{ v: 5, label: "G1" }], now: Date.now(),
      bars: rows.map(function (r) { return { t0: r.t, t1: r.t + H3, v: r.kp, k: KIND[r.kind][0] }; }),
      items: rows.map(function (r) { return { t: r.t + H3 / 2, v: r.kp, title: bothShort(r.t) + ", 3 hours", rows: [{ k: "box " + KIND[r.kind][0], value: "Kp " + fx(r.kp, 2), label: KIND[r.kind][1] }] }; })
    });
  }
  function drawOutlook() {
    var o = F && F.indices && F.indices.outlook_27d, days = ((o && o.days) || []).filter(function (d) { return ms(d.day + "T00:00:00Z") !== null; });
    if (!days.length) return;
    var c = card("geo-charts", "outlook-card", "NOAA's 27-day outlook: largest Kp expected each day");
    var t0 = ms(days[0].day + "T00:00:00Z"), t1 = ms(days[days.length - 1].day + "T00:00:00Z") + DAY, issued = ms(o.issued);
    var box = fillCard(c, "A forecast by NOAA, not a measurement." + (issued ? " Issued " + esc(both(issued)) + "." : ""),
      [["box swx-k-fc", "NOAA's forecast"], ["swx-k-ref", "G1 begins at Kp 5−, written 4.67 (line drawn at 5)"], ["swx-k-now", "Now"]],
      table(["Day (UTC)", "Largest Kp expected", "F10.7 expected, sfu"], days.map(function (d) { return [esc(isoDayText(d.day)), fx(num(d.kp_max), 0), fx(num(d.f107), 0)]; }), [1, 2], "outlook-table"));
    chart(box, {
      aria: "Bar chart of the largest Kp NOAA expects on each of " + days.length + " days from " + isoDayText(days[0].day) + ". The highest is " +
        Math.max.apply(null, days.map(function (d) { return num(d.kp_max) || 0; })) + ". NOAA's G1 begins at Kp 5−, written 4.67.",
      t0: t0, t1: t1, y0: 0, y1: 9, yTicks: KP_TICKS, yTitle: "Largest Kp expected (0 to 9)", xTitle: "Day (UTC)", xTicks: dayTicks(t0, t1),
      refs: [{ v: 5, label: "G1" }], now: Date.now(),
      bars: days.map(function (d) { var t = ms(d.day + "T00:00:00Z"); return { t0: t, t1: t + DAY, v: num(d.kp_max), k: "swx-k-fc" }; }),
      items: days.map(function (d) { return { t: ms(d.day + "T00:00:00Z") + DAY / 2, v: num(d.kp_max), title: isoDayText(d.day), rows: [{ k: "box swx-k-fc", value: "Kp " + fx(num(d.kp_max), 0), label: "largest expected (NOAA's forecast)" }] }; })
    });
  }
  function drawS4() {
    var s = F && F.scintillation && F.scintillation.s4_nowcast, pts = ((s && s.hourly) || []).map(function (h) { return { t: ms(h.valid), v: num(h.global_max) }; })
      .filter(function (p) { return p.t !== null && p.v !== null; });
    if (pts.length < 2) return;
    var c = card("scint-charts", "s4-card", "Modelled S4: highest value anywhere, hour by hour");
    var t0 = pts[0].t, t1 = pts[pts.length - 1].t, mx = Math.max.apply(null, pts.map(function (p) { return p.v; })), y1 = Math.max(1, Math.ceil(mx * 5) / 5);
    var box = fillCard(c, esc(s.label || "") + ". The last " + pts.length + " hourly captures; a missing hour leaves a gap." + (hoursMissed(s.hourly) ? " The hours from " + hoursMissed(s.hourly) + " UTC are not captured." : "") + fileCredit(),
      [["swx-k-line", "Highest modelled S4 anywhere on the model's grid"]],
      table(["Model hour", "Highest modelled S4"], pts.map(function (p) { return [esc(bothShort(p.t)), fx(p.v, 3)]; }), [1], "s4-table"));
    chart(box, {
      aria: "Line chart of the highest modelled S4 anywhere, for " + pts.length + " hourly captures from " + bothShort(t0) + " to " + bothShort(t1) +
        ". The highest is " + fx(mx, 2) + ". A model output, not a measurement.",
      t0: t0, t1: t1 + 3600000, y0: 0, y1: y1, yTicks: [0, y1 / 4, y1 / 2, 3 * y1 / 4, y1].map(function (v) { return { v: v, label: fx(v, 2) }; }),
      yTitle: "Modelled S4 (index, 0 to about 1)", xTitle: "Time (UTC)", xTicks: dayTicks(t0, t1, true), vlines: midnights(t0, t1),
      lines: [{ k: "a", pts: pts, gap: 1.5 * 3600000, dots: true }],
      items: pts.map(function (p) { return { t: p.t, v: p.v, title: bothShort(p.t), rows: [{ k: "swx-k-line", value: fx(p.v, 3), label: "highest modelled S4" }] }; })
    });
  }
  function drawF107() {
    var ix = (F && F.indices) || {}, obs = ((ix.f107 && ix.f107.daily) || []).map(function (d) { return { t: ms(d.day + "T00:00:00Z"), v: num(d.sfu), day: d.day }; })
      .filter(function (p) { return p.t !== null && p.v !== null; });
    var out = ((ix.outlook_27d && ix.outlook_27d.days) || []).map(function (d) { return { t: ms(d.day + "T00:00:00Z"), v: num(d.f107), day: d.day }; })
      .filter(function (p) { return p.t !== null && p.v !== null; });
    if (obs.length < 2) return;
    var c = card("radio-charts", "f107-card", "F10.7 over 30 days, with NOAA's 27-day outlook");
    var all = obs.concat(out), vals = all.map(function (p) { return p.v; }), lo = Math.floor((Math.min.apply(null, vals) - 5) / 20) * 20, hi = Math.ceil((Math.max.apply(null, vals) + 5) / 20) * 20;
    var t0 = obs[0].t, t1 = Math.max(obs[obs.length - 1].t, out.length ? out[out.length - 1].t : 0), days = {}, issued = ix.outlook_27d && ms(ix.outlook_27d.issued);
    obs.forEach(function (p) { days[p.day] = { t: p.t, day: p.day, o: p.v, f: null }; });
    out.forEach(function (p) { (days[p.day] = days[p.day] || { t: p.t, day: p.day, o: null, f: null }).f = p.v; });
    var rows = Object.keys(days).sort().map(function (k) { return days[k]; });
    var box = fillCard(c, "One value a day, in solar flux units (sfu). The axis does not start at zero." + (out.length && issued ? " Outlook issued by NOAA " + esc(both(issued)) + "." : "") + fileCredit(),
      [["swx-k-line", "Observed"]].concat(out.length ? [["swx-k-dash", "NOAA's 27-day outlook (a forecast)"], ["swx-k-now", "Now"]] : []),
      table(["Day (UTC)", "Observed, sfu", "NOAA's outlook, sfu"], rows.map(function (r) { return [esc(isoDayText(r.day)), r.o === null ? "–" : fx(r.o, 0), r.f === null ? "–" : fx(r.f, 0)]; }), [1, 2], "f107-table"));
    var ticks = []; for (var k = 0; k <= 4; k++) ticks.push({ v: lo + (hi - lo) * k / 4, label: String(Math.round(lo + (hi - lo) * k / 4)) });
    chart(box, {
      aria: "Line chart of the daily F10.7 solar radio flux over " + obs.length + " days to " + isoDayText(obs[obs.length - 1].day) + ", between " +
        Math.round(Math.min.apply(null, obs.map(function (p) { return p.v; }))) + " and " + Math.round(Math.max.apply(null, obs.map(function (p) { return p.v; }))) + " sfu" +
        (out.length ? ", followed by NOAA's 27-day outlook." : "."),
      t0: t0, t1: t1 + DAY, y0: lo, y1: hi, yTicks: ticks, yTitle: "F10.7 (sfu)", xTitle: "Day (UTC)", xTicks: dayTicks(t0, t1), now: Date.now(),
      lines: (out.length ? [{ k: "fc", pts: out, gap: 1.5 * DAY }] : []).concat([{ k: "a", pts: obs, gap: 2.5 * DAY }]),
      items: rows.map(function (r) {
        return { t: r.t, v: r.o !== null ? r.o : r.f, title: isoDayText(r.day), rows: (r.o !== null ? [{ k: "swx-k-line", value: fx(r.o, 0) + " sfu", label: "observed" }] : [])
          .concat(r.f !== null ? [{ k: "swx-k-dash", value: fx(r.f, 0) + " sfu", label: "NOAA's outlook" }] : []) };
      })
    });
  }
  function drawParticles() {               // only when the file carries an hourly series
    var p = (F && F.particles) || {}, ser = (p.series || []).map(function (r) { return { t: ms(r.start), p: num(r.protons_10mev_max), e: num(r.electrons_2mev_max) }; })
      .filter(function (r) { return r.t !== null; });
    if (ser.length < 2) return;
    var alert = num(p.electrons_alert_pfu), c = card("rad-charts", "particles-card", "Proton and electron flux, hour by hour");
    var t0 = ser[0].t, t1 = ser[ser.length - 1].t + 3600000, pos = function (v) { return v !== null && v > 0 ? v : null; };
    var vals = []; ser.forEach(function (r) { if (pos(r.p)) vals.push(r.p); if (pos(r.e)) vals.push(r.e); });
    if (!vals.length) return;
    var y0 = Math.pow(10, Math.floor(Math.log10(Math.min.apply(null, vals.concat([1])))) ), y1 = Math.pow(10, Math.ceil(Math.log10(Math.max.apply(null, vals.concat([alert || 1000, 10])) * 1.01)));
    var ticks = []; for (var v = y0; v <= y1 * 1.001; v *= 10) ticks.push({ v: v, label: v >= 1000 ? (v / 1000) + "k" : String(+v.toPrecision(1)) });
    var box = fillCard(c, "The largest value in each hour, in pfu. The scale is logarithmic: each step up is ten times more." + fileCredit(),
      [["swx-k-line", "Protons at 10 MeV and above"], ["swx-k-line2", "Electrons at 2 MeV and above"], ["swx-k-ref", "S1: 10 pfu of protons, where NOAA's S scale begins"]]
        .concat(alert ? [["swx-k-ref", "Alert: NOAA's electron alert level, " + alert.toLocaleString("en-US") + " pfu"]] : []),
      table(["Hour from", "Protons, 10 MeV and above, pfu", "Electrons, 2 MeV and above, pfu"], ser.map(function (r) { return [esc(bothShort(r.t)), r.p === null ? "–" : flux(r.p), r.e === null ? "–" : flux(r.e)]; }), [1, 2], "particles-table"));
    chart(box, {
      aria: "Line chart of hourly proton flux at 10 MeV and above and electron flux at 2 MeV and above, in pfu on a logarithmic scale, from " + bothShort(t0) +
        ". NOAA's S1 level begins at 10 pfu of protons" + (alert ? "; NOAA's electron alert level is " + alert.toLocaleString("en-US") + " pfu." : "."),
      log: true, t0: t0, t1: t1, y0: y0, y1: y1, yTicks: ticks, yTitle: "Flux (pfu, logarithmic)", xTitle: "Day (UTC)", xTicks: dayTicks(t0, t1), vlines: midnights(t0, t1),
      refs: [{ v: 10, label: "S1" }].concat(alert ? [{ v: alert, label: "Alert" }] : []),
      lines: [{ k: "a", pts: ser.map(function (r) { return { t: r.t, v: pos(r.p) }; }), gap: 1.5 * 3600000 }, { k: "b", pts: ser.map(function (r) { return { t: r.t, v: pos(r.e) }; }), gap: 1.5 * 3600000 }],
      items: ser.map(function (r) {
        return { t: r.t, v: pos(r.e) || pos(r.p), title: bothShort(r.t), rows: [{ k: "swx-k-line", value: r.p === null ? "–" : flux(r.p) + " pfu", label: "protons" },
          { k: "swx-k-line2", value: r.e === null ? "–" : flux(r.e) + " pfu", label: "electrons" }] };
      })
    });
  }

  // ---------- the four parts
  function timeFact(p, what) {
    if (p.v === null) return fact("Time of the reading", "No reading", [what + " could not be read from NOAA or from Noisefloor's file."]);
    return fact("Time of the reading", esc(both(p.t)), [p.src === "live" ? esc(what) + ", read from NOAA SWPC just now by your browser."
      : p.src === "file" ? esc(what) + ", from " + esc(fileNote()) + (liveState === "loading" ? ". Reading NOAA…" : ". NOAA could not be read from your browser just now.")
      : "This is the last value, " + esc(ago(p.t)) + ". It is not a current reading."]);
  }
  function levelMain(X, p) { return p.src === "old" || p.v === null ? "No current reading" : esc(scaleText(X, p.v)); }
  function lastLevel(X, p) { return p.src === "old" && p.v !== null ? "Last level: " + esc(scaleText(X, p.v)) + " at " + esc(bothShort(p.t)) + ", " + esc(ago(p.t)) + "." : ""; }
  function forecastRows(X, fn) {           // NOAA's 3 forecast days: live scales file first, the file's copy otherwise
    var out = [];
    if (N && N.scales && liveScaleTime() !== null && Date.now() - liveScaleTime() <= FRESH_MIN * 60000) {
      ["1", "2", "3"].forEach(function (k) { var d = N.scales[k]; if (d && d.DateStamp && d[X]) out.push(fn(d.DateStamp, d[X], null)); });
      if (out.length) return { rows: out, src: "read from NOAA SWPC just now" };
    }
    if (F && !fileStale()) (((F.scales || {})[X] || {}).forecast || []).forEach(function (d) { if (d && d.day) out.push(fn(d.day, null, d)); });
    return { rows: out, src: fileNote() };
  }
  function pc(v) { return v === null ? "–" : v + "%"; }

  function fiveMinus(kp) { return Math.abs(kp - 4.67) < 0.005 ? ", written 5− and already counted as G1" : ""; }
  function kpLast(rows) {                  // the newest 3-hour Kp that is not a forecast, and whether it is a current reading
    var seen = rows.filter(function (r) { return r.kind !== "forecast"; }), last = seen[seen.length - 1] || null;
    return { seen: seen, last: last, current: !!(last && Date.now() - (last.t + H3) < 6 * 3600000 && ((N && N.kp) || !fileStale())) };
  }

  function renderGeo(sc, rows) {
    var g = sc.G, k0 = kpLast(rows), seen = k0.seen, last = k0.last, lastCurrent = k0.current;
    var u = F && F.usual && F.usual.kp, med = median(seen.map(function (r) { return r.kp; })), usual;
    if (u && num(u.median) !== null) {
      usual = fact("Usual level", "Median Kp " + esc(u.median), [(num(u.p90) !== null ? "Nine in ten 3-hour windows are at or below Kp " + esc(u.p90) + ". " : "") +
        (num(u.g1_days_pct) !== null ? "G1 or higher is reached on " + esc(u.g1_days_pct) + "% of days." : ""),
        (F.usual.since ? "Counted since " + esc(isoDayText(F.usual.since)) + ". " : "") + (u.basis ? esc(u.basis) : "")]);
    } else {
      usual = med === null ? fact("Usual level", "Not in the file", ["NOAA's G1 begins at Kp 5−, written 4.67."])
        : fact("Usual level", "Median Kp " + fx(med, 2) + " over the last 7 days", ["Worked out on this page from the " + seen.length +
          " observed and estimated 3-hour values. Noisefloor's file has no longer-run usual level yet."]);
    }
    var eff = effect("satcom", "Satellite links", "G", sc);
    if (F && F.effects && F.effects.gnss && (F.effects.gnss.rules || []).some(function (r) { return /^g/.test(r); })) eff += effect("gnss", "Satellite navigation", "G", sc);
    set("geo-now",
      fact("Level now", levelMain("G", g), [lastLevel("G", g),
        last ? "Kp " + (lastCurrent ? "<strong>" + fx(last.kp, 2) + "</strong>" : fx(last.kp, 2)) + fiveMinus(last.kp) + " (" + KIND[last.kind][1] + ") for the 3 hours to " + esc(bothShort(last.t + H3)) + "." +
          (lastCurrent ? "" : " No newer 3-hour value could be read.") : "",
        g.src !== "old" && g.max24 !== null ? "Highest level in the last 24 hours: " + esc(scaleText("G", g.max24)) + "." : ""]) +
      timeFact(g, "NOAA's G level") + usual + fact("What NOAA says this level does", "", [eff], true));

    var fc = forecastRows("G", function (day, live, file) {
      var kp = null;
      ((F && F.scales && F.scales.G && F.scales.G.forecast) || []).forEach(function (d) { if (d.day === day && !fileStale()) kp = num(d.kp_max); });
      var n = live ? num(live.Scale) : num(file.max);
      return [esc(isoDayText(day)), n === null ? "–" : esc(scaleText("G", n)), kp === null ? "–" : fx(kp, 2)];
    });
    var w = (F && F.solar_wind) || {}, sp = N && N.speed && N.speed[0], mg = N && N.mag && N.mag[0];
    var speed = pick(sp ? num(sp.proton_speed) : null, sp ? ms(sp.time_tag) : null, num(w.speed_km_s), ms(w.time));
    var dens = pick(null, null, num(w.density_cm3), ms(w.time));
    var bt = pick(mg ? num(mg.bt) : null, mg ? ms(mg.time_tag) : null, num(w.bt_nt), ms(w.bz_time));
    var bz = pick(mg ? num(mg.bz_gsm) : null, mg ? ms(mg.time_tag) : null, num(w.bz_nt), ms(w.bz_time));
    var wind = [[speed, "Speed", function (v) { return Math.round(v) + " km/s"; }], [dens, "Density", function (v) { return fx(v, 1) + " protons per cm³"; }],
      [bt, "Magnetic field strength (Bt)", function (v) { return fx(v, 1) + " nT"; }],
      [bz, "North-south part of the field (Bz)", function (v) { return (v < 0 ? "−" : "") + fx(Math.abs(v), 1) + " nT, " + (v < 0 ? "southward" : "northward"); }]]
      .filter(function (x) { return x[0].v !== null; }).map(function (x) { return "<li>" + valLine(x[1], x[0], x[2]) + "</li>"; }).join("");
    set("geo-more", '<div class="swx-two">' +
      (fc.rows.length ? "<div><h3>NOAA's 3-day forecast</h3>" + table(["Day (UTC)", "Largest G level", "Largest Kp"], fc.rows, [2]) +
        '<p class="small">What NOAA expects on each day: a forecast, ' + esc(fc.src) + ".</p></div>" : "") +
      (wind ? '<div><h3>Solar wind at L1</h3><ul class="swx-list">' + wind + "</ul>" +
        '<p class="small">L1 is a point 1.5 million km from Earth towards the sun, where spacecraft measure the solar wind about an hour before it arrives. nT is nanotesla, the unit of magnetic field strength.</p></div>' : "") + "</div>");
  }

  // The UTC hours of the day that no capture on file falls in, as words ("18:00 to 23:00"), once the file spans a day.
  function hoursMissed(hourly) {
    var t = (hourly || []).map(function (h) { return ms(h.valid); }).filter(function (x) { return x !== null; });
    if (t.length < 2 || Math.max.apply(null, t) - Math.min.apply(null, t) < DAY) return "";
    var seen = {}, runs = [], h;
    t.forEach(function (x) { seen[new Date(x).getUTCHours()] = 1; });
    for (h = 0; h < 24; h++) if (!seen[h]) {
      if (runs.length && runs[runs.length - 1][1] === h - 1) runs[runs.length - 1][1] = h; else runs.push([h, h]);
    }
    return runs.map(function (r) { return r[0] === r[1] ? pad(r[0]) + ":00" : pad(r[0]) + ":00 to " + pad(r[1]) + ":00"; }).join(" and ");
  }
  function renderScint(sc) {
    var s = F && F.scintillation && F.scintillation.s4_nowcast, sci = (F && F.scintillation) || {};
    if (!s) {
      set("scint-label", "");
      set("scint-now", fact("Level now", "No current reading", [fileState === "loading" ? "Loading…" : F ? "Noisefloor's file has no scintillation nowcast." : "Noisefloor's file could not be loaded, and this model is not read live by your browser."]) +
        fact("What NOAA's scales say about satellite navigation", "", [effect("gnss", "Satellite navigation", "GSR", sc, null, /navigation/i)], true));
    } else {
      var valid = ms(s.valid), stale = s.stale === true || valid === null || Date.now() - valid > 5 * 3600000 || fileStale();
      var hourly = (s.hourly || []).map(function (h) { return num(h.global_max); }), med = median(hourly);
      set("scint-label", '<p class="swx-label"><strong>' + esc(s.label) + '.</strong></p><p class="small">' + esc(s.credit) + "</p>");
      set("scint-now",
        fact("Level now", stale ? "No current reading" : "Highest modelled S4: " + fx(num(s.global_max), 2),
          stale ? ["The newest model hour in Noisefloor's file is " + (valid === null ? "not dated" : esc(bothShort(valid)) + ", " + esc(ago(valid))) + ", and the file was written " +
            esc(ago(fileTime())) + ". That is too old to be a current reading. It is not a quiet reading."]
            : ["The highest value anywhere on the model's grid. " + esc(num(s.cells_050)) + " model cells are at or above 0.5 and " + esc(num(s.cells_080)) + " at or above 0.8.",
               s.thresholds_note ? esc(s.thresholds_note.charAt(0).toUpperCase() + s.thresholds_note.slice(1)) + "." : "",
               num(s.max_24h) !== null ? "Highest in the last 24 hours: " + fx(num(s.max_24h), 2) + ", from " + esc(num(s.hours_24h)) + " hourly captures." : "",
               hoursMissed(s.hourly) ? "No capture on file is for " + hoursMissed(s.hourly) + " UTC, so those hours are missing." : ""]) +
        (valid === null ? "" : fact("Time of the reading", esc(both(valid)), ["The model hour." + (ms(s.captured) !== null ? " Captured " + esc(bothShort(ms(s.captured))) + "." : "") +
          " From " + esc(fileNote()) + ". This model is not read live by your browser."])) +
        fact("Usual level", med === null ? "Not in the file" : "Median " + fx(med, 2) + " over the last " + hourly.length + " hourly values",
          ["Worked out on this page from the hourly highest values in Noisefloor's file, which has no longer-run usual level yet."]) +
        fact("What NOAA's scales say about satellite navigation", "", [effect("gnss", "Satellite navigation", "GSR", sc, null, /navigation/i),
          '<span class="small">This line follows NOAA\'s G, S and R levels. It is not worked out from the S4 model.</span>'], true));
    }
    var more = "";
    if (s && s.sectors && s.sectors.length) {
      more += '<details class="table-view"><summary>Modelled S4 by sector (' + s.sectors.length + " sectors)</summary>" +
        table(["Sector", "Highest modelled S4", "Cells at or above 0.5", "Cells at or above 0.8"], s.sectors.map(function (x) {
          return [esc(x.sector), fx(num(x.max_s4), 2), esc(num(x.cells_050)), esc(num(x.cells_080))];
        }), [1, 2, 3], "s4-sectors") + "</details>";
    }
    var own = [["limb_s4", "ls", "COSMIC-2 limb S4"], ["roti", "rt", "Ground-station ROTI"]].map(function (k) {
      var d = sci[k[0]];
      if (!d || !d.label) return "";
      var day = /^\d{4}-\d{2}-\d{2}$/.test(d.day || "") ? d.day : null, file = /^https:\/\//.test(d.file || "") ? d.file : null;
      return '<div class="swx-own"><h3>' + esc(k[2]) + "</h3><p><strong>" + esc(d.label) + ".</strong></p>" + (d.note ? "<p>" + esc(d.note) + "</p>" : "") +
        "<p>" + (day ? "Newest day: " + esc(isoDayText(day)) + ". " + '<a href="/map#day=' + day + "&amp;" + k[1] + '=1">Open that day\'s map layer</a>' : "") +
        (file ? (day ? " · " : "") + '<a href="' + esc(file) + '">Day file (JSON)</a>' : "") + "</p>" + coverage(d.coverage) + "</div>";
    }).join("");
    if (own) more += '<div class="swx-two">' + own + "</div>";
    more += roti1hz(sci.roti_1hz);
    function coverage(c) {                              // the ROTI stations by region (swx_now.py roti_coverage)
      if (!c || !c.regions || !c.regions.length) return "";
      return '<details class="table-view"><summary>Where the ' + esc(num(c.stations)) + " stations are</summary>" +
        table(["Region", "Stations"], c.regions.map(function (r) { return [esc(r.region), esc((r.places || []).join("; "))]; }), [], "roti-stations") +
        (c.missing && c.missing.length ? '<p class="small">Not posted when the day file was made: ' + esc(c.missing.join("; ")) + ".</p>" : "") +
        '<p class="small">Each station sees the ionosphere within about 550 km of it (30 degrees above the horizon and up).</p></details>';
    }
    set("scint-more", more);
  }

  // DLR IMPC's one-minute ROTI from 1-second GPS data, reduced to cells by Noisefloor: measured, and never an S4 value.
  function roti1hz(r) {
    var src = ((F && F.sources) || []).filter(function (s) { return s.id === "dlr-impc-roti"; })[0];
    if (!r && !src) return "";
    var head = '<div class="swx-own"><h3>1 Hz ROTI, newest minute (DLR)</h3>';
    var end = r ? ms(r.end) : null, old = !r || end === null || Date.now() - end > (num(r.valid_for_s) || 5400) * 1000;
    if (old) {
      return head + "<p><strong>No current reading.</strong> " + (r && end !== null ? "The newest one-minute window in Noisefloor's file ended " + esc(bothShort(end)) + ", " + esc(ago(end)) + ", which is too old to be a current reading."
        : "DLR's file could not be read, or was out of date, when Noisefloor's file was written.") + " That is not a quiet reading.</p></div>";
    }
    var top = r.max_cell || {}, sect = (r.sectors || []).filter(function (x) { return top.at && x.at && x.at[0] === top.at[0] && x.at[1] === top.at[1]; })[0];
    var lic = /^https:\/\//.test(r.licence || "") ? r.licence : null, map = /^https:\/\//.test(r.map || "") ? r.map : null;
    return head + "<p><strong>" + esc(r.label) + ".</strong></p>" + (r.note ? "<p>" + esc(r.note) + "</p>" : "") +
      "<p>Window ending " + esc(both(end)) + ", " + esc(ago(end)) + ". " + esc(num(r.cells)) + " cells of 2 by 2 degrees were seen by at least two stations, from " +
      esc(num(r.links)) + " links at " + esc(num(r.stations)) + " stations (" + esc(r.satellites || "GPS only") + "). Median link: " + fx(num(r.median_link), 2) + "." +
      (num(top.roti) !== null ? " Highest cell: " + fx(num(top.roti), 2) + (sect ? ", in the sector " + esc(sect.sector) : "") + ", the median of " + esc(num(top.stations)) + " stations." : "") +
      " A cell's value is its median station, so no single receiver sets it. DLR's file states no unit.</p>" +
      '<p><a href="/map#rn=1">Open the map layer</a>' + (map ? ' · <a href="' + esc(map) + '">Cell file (JSON)</a>' : "") + ' · <a href="/methods#roti-1hz">Method</a></p>' +
      '<p class="small">' + esc(r.credit) + (lic ? ' <a href="' + esc(lic) + '">IMPC licence</a>.' : "") + "</p>" +
      (r.sectors && r.sectors.length ? '<details class="table-view"><summary>1 Hz ROTI by sector (' + r.sectors.length + " sectors)</summary>" +
        table(["Sector", "Links", "Stations", "Cells with a value", "Median link", "Highest cell"], r.sectors.map(function (x) {
          return [esc(x.sector), esc(num(x.links)), esc(num(x.stations)), esc(num(x.cells)), num(x.median_link) === null ? "no link" : fx(num(x.median_link), 2),
                  num(x.max_cell) === null ? "no reading" : fx(num(x.max_cell), 2)];
        }), [1, 2, 3, 4, 5], "roti1hz-sectors") + '<p class="small">A sector with no link or no cell has no reading there, which is not quiet.</p></details>' : "") + "</div>";
  }

  function renderRadio(sc) {
    var r = sc.R, fr = (F && F.scales && F.scales.R) || {}, lf = N && N.flare && N.flare[0];
    var cls = pick(lf && lf.current_class ? lf.current_class : null, lf ? ms(lf.time_tag) : null, fr.flare || null, ms(fr.flare_time));
    var peak = fr.flare_peak && fr.flare_peak.class && !fileStale() ? fr.flare_peak : null;
    var f = (F && F.indices && F.indices.f107) || {}, u = F && F.usual && F.usual.f107;
    var daily = (f.daily || []).map(function (d) { return num(d.sfu); }), long = u && num(u.median) !== null && F.usual.since;
    var med = long ? num(u.median) : median(daily);
    var f107 = pick(null, null, num(f.sfu), ms(f.time));
    set("radio-now",
      fact("Level now", levelMain("R", r), [lastLevel("R", r),
        cls.v !== null ? valLine("X-ray flare class now", cls, esc) : "",
        peak ? "Largest flare in the 24 hours before the file was written: <strong>" + esc(peak.class) + "</strong>" + (ms(peak.time) !== null ? " at " + esc(bothShort(ms(peak.time))) : "") + ", from " + esc(fileNote()) + "." : "",
        r.src !== "old" && r.max24 !== null ? "Highest level in the last 24 hours: " + esc(scaleText("R", r.max24)) + "." : "",
        f107.v !== null ? valLine("F10.7", f107, function (v) { return fx(v, 0) + " sfu"; }) : ""]) +
      timeFact(r, "NOAA's R level") +
      fact("Usual level", med === null ? "Not in the file" : "F10.7 median " + fx(med, long ? 1 : 0) + " sfu " + (long ? "since " + esc(isoDayText(F.usual.since)) : "over 30 days"),
        [med === null ? "" : long ? "From Noisefloor's file: the median of the daily observed values." : "Worked out on this page from the " + daily.length + " daily values in Noisefloor's file.",
         "Flares have no usual level in the file. NOAA's R scale begins at an M1 flare."]) +
      fact("What NOAA says this level does", "", [effect("hf", "HF radio (shortwave, 3 to 30 MHz)", "R", sc)], true));
    var fc = forecastRows("R", function (day, live, file) {
      return [esc(isoDayText(day)), pc(live ? num(live.MinorProb) : num(file.p_r1_r2)), pc(live ? num(live.MajorProb) : num(file.p_r3_plus))];
    });
    set("radio-more", fc.rows.length ? "<h3>NOAA's 3-day forecast</h3>" + table(["Day (UTC)", "R1 or R2", "R3 or higher"], fc.rows, [1, 2]) +
      '<p class="small">NOAA\'s forecast of the chance of a radio blackout at each level on each day, ' + esc(fc.src) + ".</p>" : "");
  }

  function renderRad(sc, elec) {
    var s = sc.S, p = (F && F.particles) || {}, fs = (F && F.scales && F.scales.S) || {}, lp = latestRow(N && N.protons, ">=10 MeV");
    var prot = pick(lp ? num(lp.flux) : null, lp ? ms(lp.time_tag) : null, num(p.protons_10mev_pfu), ms(p.protons_time));
    var sats = prot.src === "live" || elec.src === "live" ? [prot.src === "live" && lp.satellite ? "protons by GOES-" + lp.satellite : "", elec.src === "live" && elec.sat ? "electrons by GOES-" + elec.sat : ""].filter(Boolean).join(", ")
      : p.satellite && prot.src === "file" ? "by " + p.satellite : "";
    set("rad-now",
      fact("Level now", levelMain("S", s), [lastLevel("S", s),
        prot.v !== null ? valLine("Protons at 10 MeV and above", prot, function (v) { return flux(v) + " pfu"; }) : "",
        elec.v !== null ? valLine("Electrons at 2 MeV and above", elec, function (v) { return flux(v) + " pfu"; }) +
          (elec.src !== "old" ? " That is " + (elec.v >= elec.alert ? "over" : "under") + " NOAA's alert level of " + elec.alert.toLocaleString("en-US") + " pfu." : "") : "",
        s.src !== "old" && s.max24 !== null ? "Highest level in the last 24 hours: " + esc(scaleText("S", s.max24)) + "." +
          (num(fs.pfu_max_24h) !== null && !fileStale() ? " Largest proton flux in the 24 hours before the file was written: " + flux(num(fs.pfu_max_24h)) + " pfu." : "") : "",
        sats ? "Measured at geostationary orbit: " + esc(sats) + "." : ""]) +
      timeFact(s, "NOAA's S level") +
      fact("Usual level", "No usual level yet", ["Noisefloor's file has no usual level for particle flux. NOAA's thresholds stand in: the S scale begins at 10 pfu of protons at 10 MeV and above, and NOAA's alert level for electrons at 2 MeV and above is " +
        elec.alert.toLocaleString("en-US") + " pfu."]) +
      fact("What NOAA's scales say about satellite operations", "", [effect("spacecraft", "Satellite operations", "GS", sc, elec, /^(spacecraft|satellite) operations/i)], true));
    var fc = forecastRows("S", function (day, live, file) { return [esc(isoDayText(day)), pc(live ? num(live.Prob) : num(file.p_s1_plus))]; });
    set("rad-more", fc.rows.length ? "<h3>NOAA's 3-day forecast</h3>" + table(["Day (UTC)", "Chance of S1 or higher"], fc.rows, [1]) +
      '<p class="small">A forecast by NOAA, ' + esc(fc.src) + ".</p>" : "");
  }

  // ---------- alerts, advisories and (when the file has them) episodes: redrawn only when the file changes
  function kindText(k) {
    k = String(k || "").toLowerCase();
    if (/cancel/.test(k)) return "Cancellation";
    if (/watch/.test(k)) return "Watch (NOAA's forecast)";
    if (/warning/.test(k)) return (/extended/.test(k) ? "Warning, extended" : "Warning") + " (NOAA's forecast)";
    if (/summary/.test(k)) return "Summary (after the event)";
    if (/alert/.test(k)) return (/continued/.test(k) ? "Alert, continued" : "Alert") + " (measured)";
    return "Message";
  }
  function advItem(a) {                    // one ICAO advisory, in the advisory's own codes
    var tm0 = function (v) { return ms(v) === null ? "" : esc(bothShort(ms(v))); };
    var head = [a.effect, a.level].filter(Boolean).map(esc).join(", ") || "Advisory", bits = [];
    if (a.status) bits.push("Status: " + esc(a.status));
    if (a.area) bits.push("Area: " + esc(a.area));
    if (tm0(a.valid_from) || tm0(a.valid_to)) bits.push("Valid " + (tm0(a.valid_from) || "–") + " to " + (tm0(a.valid_to) || "–"));
    if (a.centre) bits.push("Centre: " + esc(a.centre));
    return "<li><strong>" + head + "</strong>" + (tm0(a.issued) ? ' <span class="when">issued ' + tm0(a.issued) + "</span>" : "") + (bits.length ? "<br>" + bits.join(". ") + "." : "") + "</li>";
  }
  function renderNotices() {
    if (!F) { set("notices-body", '<p>Noisefloor\'s file could not be loaded, so no alerts are listed here. NOAA lists its own at <a href="https://www.swpc.noaa.gov/products/alerts-watches-and-warnings">Alerts, Watches and Warnings</a>.</p>'); return; }
    var ft = fileTime(), al = (F.alerts || []).filter(function (a) { return a && a.headline; }), h = "";
    h += "<h3>NOAA's alerts, watches and warnings</h3>";
    if (al.length) {
      h += '<p class="small">' + al.length + " message" + (al.length === 1 ? "" : "s") + " issued in the 72 hours before Noisefloor's file was written, " + esc(ago(ft)) + " at " + esc(both(ft)) +
        ". Newest first. A message can have ended since it was issued: " + '<a href="' + esc(al[0].source_url || "https://www.swpc.noaa.gov/products/alerts-watches-and-warnings") + '">NOAA\'s page</a> has each one in full.</p>' +
        '<ul class="swx-list" data-tic-fold="5 10" id="swx-alerts">' + al.map(function (a) {
          return "<li><strong>" + esc(kindText(a.kind)) + "</strong>" + (ms(a.issued) === null ? "" : ' <span class="when">issued ' + esc(bothShort(ms(a.issued))) + "</span>") + "<br>" + esc(a.headline) + "</li>";
        }).join("") + "</ul>";
    } else h += "<p>No NOAA message was issued in the 72 hours before Noisefloor's file was written, " + esc(ago(ft)) + " at " + esc(both(ft)) + ".</p>";
    var adv = (F.advisories || []).filter(function (a) { return a; });
    h += "<h3>ICAO space weather advisories</h3>";
    if (adv.length) {
      h += '<ul class="swx-list" data-tic-fold id="swx-advisories">' + adv.map(advItem).join("") + '</ul><p class="small">As listed in ' + esc(fileNote()) + ". Effect, level and area are given in the advisory's own codes.</p>";
    } else if (F.advisories_state) h += "<p>Advisories are not collected yet, so none can be shown here. That is not the same as none in force.</p>";
    else h += "<p>Noisefloor's file, written " + esc(ago(ft)) + ", lists no advisory.</p>";
    var ep = (F.episodes || []).filter(function (e) { return e && e.scale; });
    if (ep.length) {
      var tm = function (v) { return ms(v) === null ? "–" : esc(bothShort(ms(v))); };
      h += "<div><h3>Recent episodes on NOAA's scales</h3>" + '<ul class="swx-list" data-tic-fold id="swx-episodes">' + ep.map(function (e) {
        var lv = num(e.level_max), X = String(e.scale).charAt(0), bits = ["Began " + tm(e.start)];
        if (ms(e.peak) !== null) bits.push("Peak " + tm(e.peak));
        bits.push(e.end ? "Ended " + tm(e.end) : "Not ended when the file was written");
        if (e.value_max !== null && e.value_max !== undefined) bits.push("Largest value " + esc(e.value_max));
        return "<li><strong>" + (lv !== null ? esc(scaleText(X, lv)) : esc(e.scale + (e.level_max || ""))) + "</strong><br>" + bits.join(". ") + ".</li>";
      }).join("") + '</ul><p class="small">Spells at level 1 or above, as listed in ' + esc(fileNote()) + ".</p></div>";
    }
    set("notices-body", h);
  }

  // ---------- the day's four parts at the top of the page: observed now, forecast, effects, alerts and advisories
  var ALERTS_PAGE = "https://www.swpc.noaa.gov/products/alerts-watches-and-warnings";
  function valShort(label, p, fmt) {       // a reading under a level: "Label: value at time"; the source is named when it is not NOAA, live
    if (p.v === null) return esc(label) + ": no reading.";
    var when = p.t !== null ? " at " + esc(bothShort(p.t)) : "";
    if (p.src === "old") return esc(label) + ": no current reading. Last value " + fmt(p.v) + when + ".";
    return esc(label) + ": <strong>" + fmt(p.v) + "</strong>" + when + (p.src === "file" ? ", from Noisefloor's file" : "") + ".";
  }
  function tile(X, name, p, lines, href) {
    var lv = p.src === "old" || p.v === null ? null : p.v;
    return '<div class="swx-tile"><dt><a href="' + href + '">' + esc(name) + ' →</a></dt><dd><p class="v">' +
      (lv === null ? "No current reading" : '<span class="swx-lvl">' + X + lv + "</span> " + esc(lv > 0 ? NAMES[lv] || "" : "below " + X + "1")) + "</p>" +
      [lastLevel(X, p)].concat(lines).filter(Boolean).map(function (t) { return "<p>" + t + "</p>"; }).join("") + "</dd></div>";
  }
  function renderObserved(sc, rows) {
    var k = kpLast(rows), fr = (F && F.scales && F.scales.R) || {}, lf = N && N.flare && N.flare[0], p = (F && F.particles) || {}, lp = latestRow(N && N.protons, ">=10 MeV");
    var cls = pick(lf && lf.current_class ? lf.current_class : null, lf ? ms(lf.time_tag) : null, fr.flare || null, ms(fr.flare_time));
    var prot = pick(lp ? num(lp.flux) : null, lp ? ms(lp.time_tag) : null, num(p.protons_10mev_pfu), ms(p.protons_time));
    var high = ["G", "R", "S"].filter(function (X) { return sc[X].src !== "old" && sc[X].v !== null && sc[X].max24 !== null; }).map(function (X) { return scaleText(X, sc[X].max24); });
    set("obs-body",
      tile("G", "Geomagnetic storms (G)", sc.G, [k.last ? "Kp " + (k.current ? "<strong>" + fx(k.last.kp, 2) + "</strong>" : fx(k.last.kp, 2)) + fiveMinus(k.last.kp) + " (" + KIND[k.last.kind][1] + ") for the 3 hours to " +
        esc(bothShort(k.last.t + H3)) + "." + (k.current ? "" : " No newer 3-hour value could be read.") : ""], "#geomagnetic") +
      tile("R", "Radio blackouts (R)", sc.R, [cls.v !== null ? valShort("X-ray flare class now", cls, esc) : ""], "#solar-radio") +
      tile("S", "Solar radiation storms (S)", sc.S, [prot.v !== null ? valShort("Protons at 10 MeV and above", prot, function (v) { return flux(v) + " pfu"; }) : ""], "#radiation"));
    set("obs-high", high.length ? "Highest level in the last 24 hours: " + esc(high.join(" · ")) + "." : "");
  }
  function forecastDays() {                // NOAA's 3 forecast days: live scales file first, the file's copy otherwise
    var days = [], by = {}, fileFc = function (X) { return F && !fileStale() ? (((F.scales || {})[X] || {}).forecast || []).filter(function (d) { return d && d.day; }) : []; };
    var kp = {}; fileFc("G").forEach(function (d) { kp[d.day] = num(d.kp_max); });
    if (N && N.scales && liveScaleTime() !== null && Date.now() - liveScaleTime() <= FRESH_MIN * 60000) {
      ["1", "2", "3"].forEach(function (key) {
        var d = N.scales[key];
        if (d && d.DateStamp && (d.G || d.R || d.S)) days.push({ day: d.DateStamp, g: d.G ? num(d.G.Scale) : null, r12: d.R ? num(d.R.MinorProb) : null, r3: d.R ? num(d.R.MajorProb) : null, s1: d.S ? num(d.S.Prob) : null });
      });
      if (days.length) { days.forEach(function (d) { d.kp = kp[d.day] === undefined ? null : kp[d.day]; }); return { days: days, src: "read from NOAA SWPC just now" }; }
    }
    function row(day) { return by[day] || (by[day] = { day: day, g: null, kp: null, r12: null, r3: null, s1: null }); }
    fileFc("G").forEach(function (d) { var r = row(d.day); r.g = num(d.max); r.kp = num(d.kp_max); });
    fileFc("R").forEach(function (d) { var r = row(d.day); r.r12 = num(d.p_r1_r2); r.r3 = num(d.p_r3_plus); });
    fileFc("S").forEach(function (d) { row(d.day).s1 = num(d.p_s1_plus); });
    return { days: Object.keys(by).sort().map(function (key) { return by[key]; }), src: "from " + fileNote() };
  }
  function renderForecast() {
    var fc = forecastDays(), h = "<h3>NOAA's 3-day forecast</h3>";
    if (fc.days.length) {
      var line = function (label, fn) {
        return '<tr><th scope="row">' + esc(label) + "</th>" + fc.days.map(function (d) { return '<td class="num">' + fn(d) + "</td>"; }).join("") + "</tr>";
      };
      h += '<div class="tw swx-tw"><table class="swx-days"><thead><tr><th scope="col">Day (UTC)</th>' + fc.days.map(function (d) { return '<th class="num" scope="col">' + esc(isoDayText(d.day)) + "</th>"; }).join("") +
        "</tr></thead><tbody>" + line("Largest G level", function (d) { return d.g === null ? "–" : "G" + d.g; }) +
        (fc.days.some(function (d) { return d.kp !== null; }) ? line("Largest Kp", function (d) { return d.kp === null ? "–" : fx(d.kp, 2); }) : "") +
        line("R1 or R2", function (d) { return pc(d.r12); }) + line("R3 or higher", function (d) { return pc(d.r3); }) +
        line("S1 or higher", function (d) { return pc(d.s1); }) + "</tbody></table></div>" +
        '<p class="small">NOAA\'s forecast for each UTC day, ' + esc(fc.src) + ". A percentage is the chance of that level on that day.</p>";
    } else {
      h += "<p>" + (liveState === "loading" || fileState === "loading" ? "Reading NOAA SWPC and Noisefloor's file…" : "No current reading: NOAA's 3-day forecast could not be read from NOAA or from Noisefloor's file.") + "</p>";
    }
    var B = F && F.cme_forecasts, now = Date.now(), gen = fileTime();
    h += '<h3>Forecast CME arrivals at Earth</h3><p class="small">Forecast, NASA research model. Not an observation.</p>';
    if (!B) {
      h += "<p>" + (fileState === "loading" ? "Reading Noisefloor's file…" : (F ? "Noisefloor's file has no CME forecast part at this update" : "Noisefloor's file could not be loaded") +
        ", so no forecast is listed here. This is not a statement that none exists.") + "</p>";
    } else if (ms(B.read) === null) {
      h += "<p>NASA's catalogue was not read at the last update of this page, so the page can't say whether a CME arrival is forecast.</p>";
    } else {
      var fresh = gen !== null && now - gen <= (num(F.valid_for_s) || 10800) * 1000;
      var open = (B.open || []).filter(function (f) { var late = f ? ms(f.latest) : null; return f && !f.observed && (late === null || now <= late); });
      if (!fresh) h += "<p>Noisefloor last read NASA's catalogue at " + esc(both(ms(B.read))) + ". A newer model run may exist.</p>";
      if (open.length) {
        h += '<ul class="swx-list">' + open.map(function (f) {
          var t = ms(f.predicted_arrival), kr = f.kp_range;
          return "<li><strong>" + (t === null ? "No arrival at Earth in the newest run" : esc(both(t))) + "</strong>" +
            (t !== null && num(f.spread_h) !== null ? ", plus or minus " + esc(f.spread_h) + " hours" : "") + "." +
            (kr && num(kr.min) !== null ? " Forecast strength if it arrives: Kp " + esc(kr.min === kr.max ? kr.min : kr.min + " to " + kr.max) + "." : "") + "</li>";
        }).join("") + "</ul>";
      } else {
        h += "<p>No forecast of a CME arrival at Earth is open in NASA's catalogue" + (fresh ? ", read at " + esc(both(ms(B.read))) : " as last read") +
          ". That is a statement about one model's runs, not a forecast of quiet conditions.</p>";
      }
    }
    h += '<p class="swx-go"><a href="#cme-forecasts">Forecast CME arrivals in full →</a></p>';
    set("fc-body", h);
  }
  function inForce() { return ((F && !fileStale() && F.advisories) || []).filter(function (a) { return a && (a.in_force === true || a.status === "in force"); }); }
  function aviation(sc) {                  // shown only when an ICAO advisory is in force or NOAA's S level names aircraft
    var adv = inForce(), w = effLevel(sc.S) >= 1 ? noaaWords("S", sc, /aircraft/i) : "", kinds = [];
    if (!adv.length && !w) return "";
    adv.forEach(function (a) { if (a.effect && kinds.indexOf(a.effect) < 0) kinds.push(a.effect); });
    return "<p><strong>Aviation.</strong> " + (adv.length ? adv.length + " ICAO space weather " + (adv.length === 1 ? "advisory is" : "advisories are") + " in force" +
      (kinds.length ? ", for " + esc(kinds.join(", ")) : "") + ': <a href="#notices">the advisories</a>.' : "") + "</p>" + w +
      '<p class="swx-go"><a href="#radiation">Radiation, at the ground and at flight altitudes →</a></p>';
  }
  // Under an effect line: one measured reading behind it, when the file has a current one, with a link to the part
  // that holds the rest. Measured values only, each with where and when; never a level of NOAA's. No reading, no line:
  // every part is in the list under the four blocks.
  function groundS4() {                    // the highest newest S4 among INGV's ground receivers, or null
    var g = F && !fileStale() && F.scintillation && F.scintillation.ground_s4, best = null;
    if (!g || g.stale) return null;
    (g.stations || []).forEach(function (st) {
      var n = st && !st.stale && st.newest, v = n ? num(n.measured_s4) : null;
      if (v !== null && (!best || v > best.v)) best = { v: v, st: st, t: ms(n.time) };
    });
    return best;
  }
  function behind(key, elec) {
    var h = "", go = "";
    if (key === "gnss") {                  // satellite links share this reading; it is shown once
      var b = groundS4();
      if (b) { h = "Measured signal flicker (S4) at most " + b.v.toFixed(2) + ", at " + esc(b.st.name) + (b.st.place ? " (" + esc(b.st.place) + ")" : "") +
        ", one ground receiver" + (b.t !== null ? ", " + esc(hm(new Date(b.t)) + " UTC" + local(new Date(b.t))) : "") + "; ICAO's moderate level is 0.5."; go = '<a href="#scintillation">Scintillation →</a>'; }
    }
    if (key === "spacecraft" && elec && elec.src === "live" && num(elec.v) !== null && elec.alert) {
      h = "Measured electrons at 2 MeV and above at geostationary orbit: " + esc(flux(elec.v)) + " pfu, " + (elec.v >= elec.alert ? "over" : "under") +
        " NOAA's alert level of " + elec.alert.toLocaleString("en-US") + " pfu.";
      go = '<a href="#geostationary">Geostationary orbit →</a>';
    }
    return h ? '<p class="small swx-read">' + h + " " + go + "</p>" : "";
  }
  function renderEffects(sc, elec) {
    var ft = fileTime(), ok = F && F.effects && F.effects.stale !== true && ft !== null, av = aviation(sc);
    var rows = [effect("gnss", "Satellite navigation", "GSR", sc, null, /navigation/i, true) + behind("gnss"),
      effect("hf", "HF radio (shortwave, 3 to 30 MHz)", "R", sc, null, null, true) + behind("hf"),
      effect("satcom", "Satellite links", "G", sc, null, null, true) + behind("satcom"),
      effect("spacecraft", "Satellite operations", "GS", sc, elec, /^(spacecraft|satellite) operations/i, true) + behind("spacecraft", elec)];
    if (av) rows.push(av);
    set("eff-body", '<div class="swx-eff">' + rows.map(function (r) { return "<div>" + r + "</div>"; }).join("") + "</div>" +
      '<p class="small">What NOAA says these levels do' + (ok ? ", written " + esc(bothShort(ft)) : "") +
      '. <a href="' + METHOD + '">How these lines are written</a>.</p>');
  }
  function renderForce() {
    var h = "", ft = fileTime(), go = '<p class="swx-go"><a href="#notices">Each one in full →</a> <a href="#other-notices">Other centres →</a></p>';
    if (!F) {
      set("force-body", fileState === "loading" ? '<p class="small">Reading Noisefloor\'s file…</p>'
        : '<p>Noisefloor\'s file could not be loaded, so no alerts are listed here. NOAA lists its own at <a href="' + ALERTS_PAGE + '">Alerts, Watches and Warnings</a>.</p>');
      return;
    }
    if (fileStale()) {
      set("force-body", "<p><strong>No current reading.</strong> Noisefloor's file was written " + esc(ago(ft)) + ", at " + esc(both(ft)) +
        '. NOAA lists its own messages at <a href="' + ALERTS_PAGE + '">Alerts, Watches and Warnings</a>.</p>' + go);
      return;
    }
    var al = (F.alerts || []).filter(function (a) { return a && a.headline; }), by = {}, groups = [];
    al.forEach(function (a) {                // messages with one headline are one row, under the newest
      var key = String(a.headline), t = ms(a.issued), g = by[key];
      if (!g) { g = by[key] = { a: a, t: t, n: 0 }; groups.push(g); }
      g.n++;
      if (t !== null && (g.t === null || t > g.t)) { g.t = t; g.a = a; }
    });
    groups.sort(function (x, y) { return (y.t || 0) - (x.t || 0); });
    h += "<p><strong>NOAA: " + (al.length ? al.length + " message" + (al.length === 1 ? "" : "s") : "no message") + "</strong> issued in the 72 hours to " + esc(bothShort(ft)) + ".</p>";
    if (groups.length) {
      h += '<ul class="swx-list">' + groups.slice(0, 3).map(function (g) {
        return "<li><strong>" + esc(kindText(g.a.kind)) + "</strong> " + esc(g.a.headline) + (g.t === null && g.n < 2 ? "" : '<br><span class="when">' +
          (g.t === null ? "" : (g.n > 1 ? "newest " : "") + "issued " + esc(bothShort(g.t))) + (g.n > 1 ? (g.t === null ? "" : " · ") + g.n + " messages with this headline" : "") + "</span>") + "</li>";
      }).join("") + "</ul>" + (groups.length > 3 ? '<p class="small">And ' + (groups.length - 3) + ' more with other headlines: <a href="#notices">all ' + al.length + " messages</a>.</p>" : "");
    }
    var adv = (F.advisories || []).filter(function (a) { return a; }), on = inForce();
    if (on.length) {
      h += "<p><strong>ICAO: " + on.length + " advisor" + (on.length === 1 ? "y" : "ies") + "</strong> in force.</p>" + '<ul class="swx-list">' + on.slice(0, 3).map(advItem).join("") + "</ul>" +
        (on.length > 3 ? '<p class="small">And ' + (on.length - 3) + " more.</p>" : "");
    } else if (!adv.length && F.advisories_state) {
      h += "<p><strong>ICAO:</strong> advisories are not collected yet, so none can be shown here. That is not the same as none in force.</p>";
    } else {
      h += "<p><strong>ICAO:</strong> " + (adv.length ? "none of the " + adv.length + " advisor" + (adv.length === 1 ? "y" : "ies") + " in Noisefloor's file is in force." : "Noisefloor's file lists no advisory.") + "</p>";
    }
    set("force-body", h + go);
  }
  function renderDay(sc, rows, elec) { renderObserved(sc, rows); renderForecast(); renderEffects(sc, elec); renderForce(); }

  // ---------- the line under the levels, and the whole page
  function renderTop(sc) {
    var ft = fileTime(), lv = ["G", "R", "S"].map(function (X) { return sc[X]; }), live = lv.every(function (p) { return p.src === "live"; });
    var any = lv.some(function (p) { return p.v !== null && p.src !== "old"; }), h;
    if (!any) {
      h = "<strong>No current reading.</strong> " + (liveState === "loading" || fileState === "loading" ? "Reading NOAA SWPC and Noisefloor's file…"
        : "NOAA could not be read from your browser" + (ft === null ? ", and Noisefloor's file could not be loaded." : ", and Noisefloor's file was written " + esc(ago(ft)) + ", at " + esc(both(ft)) + ". That is too long ago to count as current.") +
          " This is not a quiet reading.");
    } else {
      h = (live ? "Read from NOAA SWPC just now. NOAA's own update time is " + esc(both(lv[0].t)) + "."
        : liveState === "loading" ? "NOAA's levels, from " + esc(fileFull()) + ". Reading NOAA…"
        : "NOAA could not be read from your browser just now. These levels are from " + esc(fileFull()) + ".");
      if (live) h += ft === null ? " Noisefloor's file could not be loaded, so the charts, forecasts and effect lines are missing."
        : fileStale() ? " Noisefloor's file was written " + esc(ago(ft)) + ", at " + esc(both(ft)) + ". That is too long ago to count as a current reading, so it supplies the charts only."
        : "";
    }
    set("swx-top", h);
  }
  function drawCharts(rows) {
    drawKp(rows);
    if (!F) return;
    drawOutlook(); drawS4(); drawF107(); drawParticles();
  }
  function render() {
    var sc = { G: scale("G"), R: scale("R"), S: scale("S") }, rows = kpRows(), p = (F && F.particles) || {}, le = latestRow(N && N.electrons, ">=2 MeV");
    var elec = pick(le ? num(le.flux) : null, le ? ms(le.time_tag) : null, num(p.electrons_2mev_pfu), ms(p.electrons_time));
    elec.alert = num(p.electrons_alert_pfu) || 1000;        // NOAA's alert level for electrons at 2 MeV and above
    elec.sat = le ? le.satellite : null;
    renderTop(sc); renderDay(sc, rows, elec); renderGeo(sc, rows); renderScint(sc); renderRadio(sc); renderRad(sc, elec);
    var gen = F ? String(F.generated) : fileState;
    if (gen !== lastGen) { lastGen = gen; renderNotices(); }
    drawCharts(rows);
  }

  // shared with space-more.js, which draws the sections that only read the file
  window.SpacePage = { esc: esc, num: num, ms: ms, both: both, bothShort: bothShort, ago: ago, isoDayText: isoDayText, flux: flux, get: get, table: table, fact: fact,
    chart: chart, card: card, fillCard: fillCard, dayTicks: dayTicks, midnights: midnights, DAY: DAY };

  // ---------- load
  function loadFile() {
    return get("/data/swx/current.json").then(function (d) {
      if (d && d.scales) F = d;
      fileState = F ? "ok" : "failed";
    });
  }
  function loadLive() {
    var keys = Object.keys(LIVE);
    return Promise.all(keys.map(function (k) { return get(SWPC + LIVE[k], 12000); })).then(function (r) {
      var n = {}, okAny = false;
      keys.forEach(function (k, i) { n[k] = r[i]; if (r[i]) okAny = true; });
      N = okAny ? n : null;
      liveState = N && N.scales ? "ok" : "failed";
    });
  }
  loadFile().then(render);
  loadLive().then(render);
  setInterval(function () { Promise.all([loadFile(), loadLive()]).then(render); }, 5 * 60000);
  var rt; window.addEventListener("resize", function () { clearTimeout(rt); rt = setTimeout(function () { drawCharts(kpRows()); }, 200); });
})();
