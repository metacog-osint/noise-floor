/* balloons-history.js: the weather balloon page's wind-loss history, from /data/igra/history.json (tools/igra_site.py,
   from the igra-data release made by tools/igra.py). A table of the launch sites and the stations whose share rose,
   year by year, and one station's months as a bar chart. Shares are counts divided here; shading steps are display
   choices, never alert levels. */
(function () {
  "use strict";
  var MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  var AREA_ORDER = ["Baltic", "Central Europe", "Black Sea", "Russia", "Belarus", "Eastern Mediterranean", "Cyprus",
                    "Israel", "Turkey", "Iran", "Arabian Peninsula", "Red Sea", "Gulf", "Gulf states and Iraq", "Korea",
                    "Southeast Asia", "Control"];
  var FIRST = 10;         // stations shown before "Show all"
  var MIN_YEAR_N = 20;    // a year with fewer soundings shows a dash
  var MIN_MONTH_N = 15;   // a month with fewer is drawn pale (the onset rule's own minimum)
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function day(d) { var p = String(d).split("-"); return +p[2] + " " + MONTHS[+p[1] - 1] + " " + p[0]; }
  function mon(m) { var p = String(m).split("-"); return MONTHS[+p[1] - 1] + " " + p[0]; }
  function when(iso) {
    return window.TicTime && TicTime.format ? TicTime.format(iso, { date: true, seconds: false }) : iso.slice(0, 10);
  }
  function pct(x) { return Math.round(100 * x) + "%"; }
  function y0(s) { return s.m0 ? +s.m0.slice(0, 4) : 0; }
  function mi0(s) { return s.m0 ? +s.m0.slice(5, 7) - 1 : 0; }

  // soundings, lost winds and reports cut short over the years [a, b]; hit counts both
  function span(s, a, b) {
    var n = 0, lost = 0, cut = 0;
    for (var i = 0; i < s.n.length; i++) {
      var y = y0(s) + Math.floor((mi0(s) + i) / 12);
      if (y >= a && y <= b) { n += s.n[i]; lost += s.lost[i]; cut += s.cut ? s.cut[i] : 0; }
    }
    return { n: n, lost: lost, cut: s.cut ? cut : null, hit: lost + cut };
  }
  function cell(c) {
    if (c.n < MIN_YEAR_N) return '<td class="igra-cell igra-none" title="' + c.n + ' soundings">–</td>';
    var x = c.hit / c.n;
    return '<td class="igra-cell" style="background:color-mix(in srgb, var(--map-sonde) ' + Math.round(Math.min(x, 0.85) * 60) +
           '%, transparent)" title="' + c.hit + " of " + c.n + " soundings" + (c.cut === null ? " lost their winds" : ": " + c.lost +
           " lost winds, " + c.cut + " cut short") + '">' + pct(x) + "</td>";
  }
  // a station whose balloon is tracked by ground radar: its winds do not depend on GPS
  function radar(s) { return s.wind === "radar"; }
  // a GPS-wind station whose sonde also takes its pressure from GPS: the whole report ends when GPS fails
  function cutShort(s) { return !radar(s) && s.gps_pressure === true; }
  function tag(s) {
    return radar(s) ? ' <span class="igra-tag" title="Tracked by ground radar, not GPS">radar</span>' :
      !s.cut ? ' <span class="igra-tag" title="Lost winds only: too few soundings in 2018–2021 to judge a report cut short">winds only</span>' : "";
  }
  function area(s) { return s.control ? "Control" : (s.area || "Other"); }
  function byArea(list) {
    return list.slice().sort(function (a, b) {
      var ia = AREA_ORDER.indexOf(area(a)), ib = AREA_ORDER.indexOf(area(b));
      ia = ia < 0 ? 99 : ia; ib = ib < 0 ? 99 : ib;
      return ia - ib || (a.name < b.name ? -1 : a.name > b.name ? 1 : 0);
    });
  }

  function table(d, lastYear) {
    var years = [];
    for (var y = 2022; y <= lastYear; y++) years.push(y);
    var head = '<tr><th scope="col">Station</th><th scope="col">2018–21</th>' + years.map(function (y) {
      return '<th scope="col">' + y + (y === lastYear ? '<br><span class="small">to ' + esc(day(d.through).replace(/ \d{4}$/, "")) + "</span>" : "") + "</th>";
    }).join("") + '<th scope="col">Rise began</th></tr>';
    var rows = "", cur = null, k = 0;
    byArea(d.stations.filter(function (s) { return s.featured; })).forEach(function (s) {
      var a = area(s), more = ++k > FIRST ? " hidden" : "";
      if (a !== cur) {
        cur = a;
        rows += '<tr class="sonde-area"' + more + '><th colspan="' + (years.length + 3) + '" scope="rowgroup">' +
                esc(a === "Control" ? "Controls, far from known interference" : a) + "</th></tr>";
      }
      rows += '<tr class="' + (s.onset && !radar(s) ? "sonde-hit" : "") + '"' + more + '><td><button type="button" class="linkish" data-igra="' +
              esc(s.id) + '">' + esc(s.name) + "</button>" + (s.country ? ' <span class="small">' + esc(s.country) + "</span>" : "") +
              tag(s) + "</td>" + cell(span(s, 2018, 2021)) + years.map(function (y) { return cell(span(s, y, y)); }).join("") +
              "<td>" + (s.onset ? esc(mon(s.onset)) + (s.onset_change ?
                ' <span class="igra-mark" title="The station changed sonde then">▼<span class="sr-only"> sonde changed then</span></span>' : "") : '<span class="small">–</span>') + "</td></tr>";
    });
    return '<div class="tw"><table class="sonde-table igra-table"><thead>' + head + "</thead><tbody>" + rows +
           "</tbody></table></div>" + (k > FIRST ? '<div class="tic-fold-bar"><button type="button" class="tic-fold-more" id="igra-all">Show all ' + k + " stations</button></div>" : "");
  }

  // W: the box's own width in CSS pixels (340-720), so the labels keep their size on a phone
  function chart(d, s, W) {
    var H = 230, L = 40, R = 10, T = 16, B = 26, pw = W - L - R, ph = H - T - B, k = s.n.length;
    var bw = pw / Math.max(k, 1), out = [];
    out.push('<svg viewBox="0 0 ' + W + " " + H + '" role="img" aria-labelledby="igra-ct igra-cd" class="igra-chart">');
    out.push('<title id="igra-ct">' + esc(s.name) + ": share of soundings each month " + (s.cut ? "whose winds were lost or whose report was cut short" : "whose winds were lost") + "</title>");
    out.push('<desc id="igra-cd">One bar per month from ' + esc(mon(s.m0)) + ". " +
             (s.onset ? "The share rose clear of its 2018–2021 level from " + esc(mon(s.onset)) + "." : "No rise by the page's rule.") +
             (s.changes && s.changes.length ? " Triangles mark changes of sonde (" + s.changes.length + "), listed under the chart." : "") + "</desc>");
    out.push('<defs><pattern id="igra-hatch" width="4" height="4" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">' +
             '<rect width="4" height="4" fill="var(--map-sonde)" fill-opacity="0.25"/><rect width="1.6" height="4" fill="var(--map-sonde)"/></pattern></defs>');
    out.push('<g font-family="var(--sans)" font-size="11" fill="var(--ink-2)">');
    [0, 0.5, 1].forEach(function (v) {
      var yy = T + ph * (1 - v);
      out.push('<line x1="' + L + '" x2="' + (W - R) + '" y1="' + yy + '" y2="' + yy + '" stroke="' + (v ? "var(--grid)" : "var(--axis)") + '"/>');
      out.push('<text x="' + (L - 5) + '" y="' + (yy + 4) + '" text-anchor="end">' + pct(v) + "</text>");
    });
    for (var i = 0; i < k; i++) {
      var m = (mi0(s) + i) % 12, x = L + i * bw;
      if (m === 0 || i === 0) {
        var yr = y0(s) + Math.floor((mi0(s) + i) / 12);
        out.push('<line x1="' + x + '" x2="' + x + '" y1="' + (T + ph) + '" y2="' + (T + ph + 4) + '" stroke="var(--axis)"/>');
        if (m === 0) out.push('<text x="' + (x + 2) + '" y="' + (H - 8) + '">' + yr + "</text>");
      }
      if (!s.n[i]) continue;
      var cut = s.cut ? s.cut[i] : 0, h = ph * s.lost[i] / s.n[i], hc = ph * cut / s.n[i];
      if (h + hc <= 0) continue;
      out.push("<g" + (s.n[i] < MIN_MONTH_N ? ' opacity="0.35"' : "") + "><title>" + esc(mon(monthAt(s, i))) + ": of " + s.n[i] +
               " soundings, " + s.lost[i] + " lost winds" + (s.cut ? ", " + cut + " cut short" : "") + "</title>");
      [[h, T + ph - h, "var(--map-sonde)"], [hc, T + ph - h - hc, "url(#igra-hatch)"]].forEach(function (b) {
        if (b[0] > 0) out.push('<rect x="' + (x + 0.5) + '" y="' + b[1] + '" width="' + Math.max(bw - 1, 1) + '" height="' + b[0] + '" fill="' + b[2] + '"/>');
      });
      out.push("</g>");
    }
    if (s.base) {
      var by = T + ph * (1 - s.base);
      out.push('<line x1="' + L + '" x2="' + (W - R) + '" y1="' + by + '" y2="' + by + '" stroke="var(--ink-2)" stroke-dasharray="4 3"/>');
    }
    (s.changes || []).forEach(function (c) {
      var ci = (+c[0].slice(0, 4) - y0(s)) * 12 + (+c[0].slice(5, 7) - 1) - mi0(s);
      if (ci < 0 || ci >= k) return;
      var cx = L + (ci + (+c[0].slice(8, 10) - 1) / 31) * bw;
      out.push('<g class="igra-change"><title>' + esc(changeText(d, c)) + '</title><line x1="' + cx + '" x2="' + cx + '" y1="' + T +
               '" y2="' + (T + ph) + '" stroke="var(--axis)"/><path d="M' + (cx - 4) + " " + (T - 9) + "h8l-4 8z" + '" fill="var(--ink-2)"/></g>');
    });
    if (s.onset) {
      var oi = (+s.onset.slice(0, 4) - y0(s)) * 12 + (+s.onset.slice(5, 7) - 1) - mi0(s), ox = L + oi * bw;
      out.push('<line x1="' + ox + '" x2="' + ox + '" y1="' + T + '" y2="' + (T + ph) + '" stroke="var(--fg)" stroke-dasharray="2 3"/>');
      out.push('<text x="' + (ox - 4) + '" y="' + (T + 10) + '" text-anchor="end" fill="var(--fg)">rise began ' + esc(mon(s.onset)) + "</text>");
    }
    out.push("</g></svg>");
    return out.join("");
  }
  function monthAt(s, i) {
    var t = mi0(s) + i;
    return (y0(s) + Math.floor(t / 12)) + "-" + ("0" + (t % 12 + 1)).slice(-2);
  }

  // how the station finds its winds, and what that means for a rise
  function how(d, s) {
    var days = (d.wind_days || []).map(day), on = days.length ? " (its soundings of " + esc(days.length > 1 ?
      days[0] + " to " + days[days.length - 1] : days[0]) + ")" : "";
    if (s.wind_from === "sonde") on = " (judged from the model of sonde it flew; its soundings don’t say)";
    if (radar(s)) return '<p class="small"><span class="igra-tag">radar</span> This station tracks its balloon by ground radar, not GPS' + on +
      ". Lost winds here are unlikely to come from GPS interference, and a clean record says nothing about it.</p>";
    if (s.wind === "gnss") return '<p class="small">Winds here come from the balloon’s own satellite fix' + on + "." + (cutShort(s) ? ' Its sonde takes its pressure from GPS too, so when GPS fails the ' +
      "whole report ends: a lost fix shows here as a report cut short, hardly ever as lost winds." : "") + "</p>";
    if (s.wind === "mixed") return '<p class="small">Some soundings here are tracked by satellite and some by ground radar' + on + ".</p>";
    return '<p class="small">How this station measures its winds isn’t confirmed, so a rise may or may not be GPS interference.</p>';
  }

  function type(d, c) { return (d.sonde_types || {})[c] || "type " + c; }
  function changeText(d, c) {
    return day(c[0]) + (c[3] ? ", " + c[3] + ":00 UTC launches" : "") + ": " + type(d, c[1]) + " to " + type(d, c[2]);
  }
  // the marks on the chart, in words
  function marks(d, s) {
    var cs = s.changes || [], to = d.sonde_through ? day(d.sonde_through) : "";
    if (!cs.length && s.gps_pressure == null) return '<p class="small">The archive doesn’t name this station’s sonde in recent years.</p>';
    if (!cs.length) return to ? '<p class="small">No change of sonde on file from 2018 to ' + esc(to) + ".</p>" : "";
    var list = "<ul>" + cs.map(function (c) { return "<li>" + esc(changeText(d, c)) + "</li>"; }).join("") + "</ul>";
    return '<p class="small"><span class="igra-mark">▼</span> marks a change of sonde. A new sonde can change which of the two shows, and can move ' +
      "the share by itself" + (s.onset_change ? ", and <strong>this station’s rise began as its sonde changed</strong>, so that month may mark the new sonde, not when " +
      "interference started" : "") + ". Changes are known to " + esc(to) + ".</p>" +
      (cs.length > 3 ? '<details class="small"><summary>' + cs.length + " changes of sonde</summary>" + list + "</details>" : '<div class="small">' + list + "</div>");
  }

  // what the bars count, and the rise
  function legend(s) {
    return '<p class="small igra-key"><span class="igra-sw"></span> winds lost' + (s.cut ? ' <span class="igra-sw igra-sw-cut"></span> report cut short' : "") + "</p>";
  }
  function detail(d, s, W) {
    if (!s.m0) return '<p class="small">' + esc(s.name) + ": no sounding on file since 2018 with a temperature above 5 km, so nothing to show.</p>";
    var all = span(s, 0, 9999);
    var t = d.thresholds || {};
    return legend(s) + chart(d, s, W) + how(d, s) + marks(d, s) + '<details class="small"><summary>How this station’s share is counted</summary><p>' + esc(s.name) + (s.area && !s.control ? " (" + esc(s.area) + ")" : "") +
      ": the share of each month's soundings whose winds stopped at least " + ((t.loss_min_m || 2000) / 1000) +
      " km below the top of the temperature readings (winds lost)" + (s.cut ? ", or whose whole report ended under " + pct(t.short_frac || 0.7) +
      " of the station's usual height for the time of year (cut short). Reports that end exactly at the 100 hPa level, about 16 km, are left out of the second: " +
      "some stations send only that part" : radar(s) ? "" : ". Reports cut short can't be judged here: too few soundings in 2018–2021 to know its usual height") + ". " + all.n.toLocaleString("en-GB") + " soundings from " +
      esc(day(s.first.slice(0, 10))) + " to " + esc(day(s.last.slice(0, 10))) + ". Pale bars: months with fewer than " +
      MIN_MONTH_N + " soundings. " + (s.base ? "Dashed line: its 2018–2021 share, " + pct(s.base) + ". " : s.base === 0 ? "Its 2018–2021 share: 0%. " : "") +
      (s.onset ? "Rise began " + esc(mon(s.onset)) + ": the first month 20 points over that share, held in 2 of the next 3 (or in those on file so far)." +
        (s.cut && s.lost_onset && s.lost_onset !== s.onset ? " Counting lost winds alone, " + esc(mon(s.lost_onset)) + "." : "")
               : "No rise by that rule (20 points over its 2018–2021 share, held in 2 of the next 3 months)." +
        (s.cut && s.lost_onset ? " Counting lost winds alone, a rise began " + esc(mon(s.lost_onset)) + "." : "")) + "</p></details>";
  }

  function render(el, d) {
    var lastYear = +d.through.slice(0, 4);
    var byId = {};
    d.stations.forEach(function (s) { byId[s.id] = s; });
    // open on the station of the page's worked example, else the featured one with the highest share this year
    var pick = d.stations.filter(function (s) { return s.site === "26629"; }).map(function (s) { return { s: s }; })[0] || d.stations.filter(function (s) { return s.featured && !radar(s); }).map(function (s) {
      var c = span(s, lastYear, lastYear);
      return { s: s, x: c.n >= 50 ? c.hit / c.n : -1 };
    }).sort(function (a, b) { return b.x - a.x; })[0];
    var groups = {}, opts = "";
    byArea(d.stations).forEach(function (s) { (groups[area(s)] = groups[area(s)] || []).push(s); });
    Object.keys(groups).forEach(function (g) {
      opts += '<optgroup label="' + esc(g) + '">' + groups[g].map(function (s) {
        return '<option value="' + esc(s.id) + '">' + esc(s.name) + (radar(s) ? " (radar)" : "") + "</option>";
      }).join("") + "</optgroup>";
    });
    var sites = d.stations.filter(function (s) { return s.featured && s.site; }).length,
        others = d.stations.filter(function (s) { return s.featured && !s.site; }).length;
    el.innerHTML = "<p>Soundings to <strong>" + esc(day(d.through)) + "</strong> from " + d.stations.length +
      " stations. The table shows the " + sites + " launch sites listed on this page that report to the archive" +
      (others ? " and " + others + (others === 1 ? " other station" : " other stations") + " whose share rose" : "") +
      "; every station is in the list under it.</p>" + table(d, lastYear) +
      '<p class="small">' + (d.stations.some(function (s) { return s.onset_change; }) ? '<span class="igra-mark">▼</span> The station changed ' +
        "instrument as its rise began, so the month may mark the new instrument. " : "") +
      (d.stations.some(function (s) { return s.cut && s.featured; }) && d.stations.some(function (s) { return s.featured && !s.cut && !radar(s); }) ?
        '<span class="igra-tag">winds only</span> Too few soundings in 2018–2021 to judge a report cut short, so the share counts lost winds only.' : "") + "</p>" +
      '<p><label for="igra-pick">Station, month by month: </label><select id="igra-pick">' + opts + "</select></p>" +
      '<div id="igra-detail" aria-live="polite"></div>' +
      '<p class="small">Made ' + esc(when(d.made)) + ". " + esc(d.licence) + ' <a href="/data/igra/history.json">This history as JSON</a>; ' +
      'the full file is in the igra-data <a href="https://github.com/metacog-osint/noise-floor/releases/tag/igra-data">release</a>; ' +
      '<a href="https://github.com/metacog-osint/noise-floor/blob/main/docs/validation/igra-wind-loss.md">method and limits</a>.</p>';
    var sel = el.querySelector("#igra-pick"), box = el.querySelector("#igra-detail");
    function show(id, scroll) {
      var s = byId[id];
      if (!s) return;
      sel.value = id;
      box.innerHTML = detail(d, s, Math.max(340, Math.min(720, Math.round(box.clientWidth || 720))));
      if (scroll) sel.scrollIntoView({ block: "nearest" });
    }
    sel.addEventListener("change", function () { show(sel.value); });
    el.querySelector(".igra-table").addEventListener("click", function (e) {
      var b = e.target.closest("button[data-igra]");
      if (b) show(b.getAttribute("data-igra"), true);
    });
    var all = el.querySelector("#igra-all");
    if (all) all.addEventListener("click", function () {
      el.querySelectorAll(".igra-table tr[hidden]").forEach(function (r) { r.hidden = false; });
      all.parentNode.remove();
      var b = el.querySelectorAll(".igra-table button[data-igra]")[FIRST];
      if (b) b.focus({ preventScroll: true });       // the keyboard goes on from the first new row
    });
    show(pick ? pick.s.id : d.stations[0].id);
  }

  function start() {
    var el = document.getElementById("sonde-history");
    if (!el) return;
    fetch("/data/igra/history.json", { cache: "no-cache" })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function (d) { render(el, d); })
      .catch(function () {
        el.innerHTML = '<p class="small">The history could not be loaded. The file is in the igra-data ' +
          '<a href="https://github.com/metacog-osint/noise-floor/releases/tag/igra-data">release</a>.</p>';
      });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
})();
