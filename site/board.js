/* Noisefloor home: the daily briefing from /data/board.json (built at deploy by tools/board.py). Space weather, sun
   outages, solar radio, alerts and the at-sea row are filled by dash.js. Under each of the strongest events,
   swx-hours.js writes the space weather measured in the event's own hours: context, never given as a reason. */
(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  if (!$("dash")) return;
  var MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }
  function get(u) { return fetch(u, { cache: "no-store" }).then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; }); }
  function n(x) { return x == null ? "–" : Number(x).toLocaleString("en-US"); }
  function pct(x) { return x == null ? "–" : Number(x).toFixed(Math.abs(x) < 10 ? 1 : 0) + "%"; }
  function signed(x) { return x == null ? "–" : (x > 0 ? "+" : x < 0 ? "−" : "") + Math.abs(x).toFixed(1); }
  function pad(x) { return (x < 10 ? "0" : "") + x; }
  function utc(s) { return new Date(/Z$/.test(s) ? s.replace(" ", "T") : s.replace(" ", "T") + "Z"); }
  function dayShort(d) { return +d.slice(8, 10) + " " + MON[+d.slice(5, 7) - 1]; }       // "2026-10-26" -> "26 Oct"
  function dateline(d) {                   // "Monday 26 October 2026"
    try { return new Intl.DateTimeFormat("en-GB", { timeZone: "UTC", weekday: "long", day: "numeric", month: "long", year: "numeric" }).format(utc(d + "T12:00")).replace(",", ""); }
    catch (e) { return d; }
  }
  function both(s) {                       // "Tue 27 Oct, 11:07 UTC (6:07 AM CDT)"
    var d = utc(s), z = pad(d.getUTCHours()) + ":" + pad(d.getUTCMinutes()) + " UTC";
    var w = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"][d.getUTCDay()] + " " + d.getUTCDate() + " " + MON[d.getUTCMonth()];
    return w + ", " + z + local(d);
  }
  function tz() { return window.TicTime && window.TicTime.zone() !== "UTC" ? window.TicTime.zone() : null; }
  function localDay(d, z) {                // "2026-12-06": the calendar day in zone z
    try { return new Intl.DateTimeFormat("en-CA", { timeZone: z, year: "numeric", month: "2-digit", day: "2-digit" }).format(d); }
    catch (e) { return d.toISOString().slice(0, 10); }
  }
  function local(d) {                      // " (8:00 PM CST)", or " (Sun, Dec 6, 8:00 PM CST)" when the local day is not the UTC day
    var z = tz();
    if (!z) return "";
    var other = localDay(d, z) !== d.toISOString().slice(0, 10);
    return " (" + window.TicTime.format(d, other ? { weekday: true } : { date: false }) + ")";
  }
  function localHours(day, h0, h1) {       // the UTC hours h0:00 to h1:59 of a UTC day, in the viewer's zone
    var z = tz();
    if (!z) return "";
    var a = utc(day + "T" + pad(h0) + ":00"), b = utc(day + "T" + pad(h1) + ":59");
    var other = localDay(a, z) !== day;
    return " (" + window.TicTime.format(a, other ? { weekday: true, zoneName: false } : { date: false, zoneName: false }) + "–" +
      window.TicTime.format(b, localDay(b, z) !== localDay(a, z) ? { weekday: true } : { date: false }) + ")";
  }
  function stamp(s) { return s ? both(s) : null; }      // a time in "Latest data": UTC and the viewer's zone
  function cap(s) { s = String(s).replace(/^the /, ""); return s.charAt(0).toUpperCase() + s.slice(1); }
  function oldDay(day) {                             // the newest aircraft day is more than 2 UTC days old now (tools/board.py old_day)
    return !!day && Math.floor(Date.now() / 86400000) - Math.floor(Date.parse(day + "T00:00:00Z") / 86400000) > 2;
  }
  function week(b, day) {                               // the last 7 map days as they read in a sentence (tools/board.py week_words)
    var w = (b.changes && b.changes.last7) || {};
    if (w.calendar_days > 7) return "in the last 7 days with data (" + dayShort(w.from) + " to " + dayShort(w.to) + ")";
    return oldDay(day) ? "in the week to " + dayShort(day) : "this week";
  }
  function area(a) { return a.label || a.name; }        // a watched area as it reads in a sentence (tools/board.py SHORT)
  // aircraft heard in the same places whose accuracy is not known; the share leaves them out (tools/board.py unknown_share)
  function ungraded(x) { return x.unknown_pct ? ". The accuracy of " + pct2(x.unknown_pct) + " of the aircraft heard is unknown, and the share leaves them out" : ""; }
  function pct2(x) { return x == null ? "–" : Number(x).toFixed(x < 1 ? 2 : 1) + "%"; }     // small shares, where 0.4% hides the change
  function labels(rows, key) {                          // each place once, in the page's one way of naming (area_names.page_name)
    var out = [];
    rows.forEach(function (r) { var t = r[key || "label"] || r.near; if (t && out.indexOf(t) < 0) out.push(t); });
    return out;
  }
  function mapHref(day, lat, lon, z) { return "/map#day=" + esc(day) + "&m=jam&v=" + Number(lat).toFixed(2) + "," + Number(lon).toFixed(2) + "," + (z || 6); }
  function ramp(v) { return v >= 25 ? 4 : v >= 10 ? 3 : v >= 5 ? 2 : v >= 2 ? 1 : 0; }
  function spark(series) {                 // 30 values, nulls left as gaps
    var v = series.filter(function (x) { return x != null; });
    if (v.length < 2) return "";
    var max = Math.max.apply(null, v), min = Math.min.apply(null, v), W = 120, H = 28, span = (max - min) || 1, d = "", pen = false, last = null;
    series.forEach(function (x, i) {
      if (x == null) { pen = false; return; }
      var px = (3 + i * (W - 6) / (series.length - 1)).toFixed(1), py = (H - 3 - (x - min) / span * (H - 6)).toFixed(1);
      d += (pen ? "L" : "M") + px + "," + py; pen = true; last = [px, py];
    });
    return '<svg class="spark" width="' + W + '" height="' + H + '" viewBox="0 0 ' + W + " " + H + '" role="img" aria-label="Last 30 days, from ' +
      pct(min) + " to " + pct(max) + '"><path d="' + d + '"/>' + (last ? '<circle cx="' + last[0] + '" cy="' + last[1] + '" r="2.5"/>' : "") + "</svg>";
  }
  function leadArea(areas) {              // the watched area the reading names first (same rule as tools/board.py brief())
    var big = areas.filter(function (a) { return a.today != null && a.median30 != null && a.change != null && Math.max(a.today, a.median30) >= 5; })
      .sort(function (x, y) { return y.today - x.today; });
    return big.filter(function (a) { return a.change >= 5; })[0] || big.filter(function (a) { return a.change <= -5; })[0] || big[0] || null;
  }
  function against(a) {                    // the two maps' shares in one area over the same days (tools/agreement_areas.py)
    var g = a.gpsjam;
    return g && g.differs ? g : null;
  }
  function leadNote(a, day) {              // how many aircraft the first figure rests on, and whether the outside map agrees
    if (!a || !a.aircraft_hexes) return "";
    var g = against(a), bad = Math.round(a.today * a.aircraft_hexes / 100);
    return "The " + pct2(a.today) + " over " + esc(area(a)) + " on " + dayShort(day) + " is about " + n(bad) + " of " + n(a.aircraft_hexes) +
      " aircraft-cells (an aircraft counts once in each map cell it crossed)." +
      (g ? " GPSJam, a map made from other receiver networks, shows " + (g.noisefloor_share > g.gpsjam_share ? "less" : "more") +
        " interference there: from " + dayShort(g.first_day) + " to " + dayShort(g.last_day) + " it had " + pct2(g.gpsjam_share) +
        " of aircraft with severe error and Noisefloor had " + pct2(g.noisefloor_share) +
        '. The cause of the difference is not known. <a href="/validation#agreement">How the two maps compare</a>' : "");
  }
  function outsideLine(o) {                // the outside check in plain words: the last 30 days and the whole period
    var r = o && o.recent, l = o && o.all;
    if (!r || !l || r.hit_rate == null || l.hit_rate == null) return "";
    var p = function (x) { return Math.round(100 * x) + "%"; };
    return "<strong>Checked against another map.</strong> From " + dayShort(o.first_day) + " to " + dayShort(o.last_day) + ", Noisefloor also had " +
      p(r.hit_rate) + " of the area-days that GPSJam had at jamming scale, and " + p(r.false_alarm_ratio) +
      " of Noisefloor's own area-days were not in GPSJam. Since " + dayShort(o.since) + " " + o.since.slice(0, 4) + " the figures are " + p(l.hit_rate) + " and " +
      p(l.false_alarm_ratio) + ". They cover only areas that both maps see. " + '<a href="/validation#agreement">How the check works</a>';
  }
  function bar(v) {
    var w = Math.max(2, Math.min(v / 50, 1) * 100).toFixed(0), k = ramp(v);
    return '<svg width="56" height="8" viewBox="0 0 100 8" preserveAspectRatio="none" aria-hidden="true"><rect class="bar-bg" width="100" height="8" rx="2"/>' +
      (k ? '<rect width="' + w + '" height="8" rx="2" style="fill: var(--ramp-' + k + ')"/>' : "") + "</svg>";
  }
  function set(id, html) { var el = $(id); if (el) el.innerHTML = html; }
  function _list(xs, k) {                  // "a, b and c", at most k (default 5) names and "N more"
    xs = (xs || []).slice(); k = k || 5;
    var rest = xs.length - k;
    if (rest > 0) { xs = xs.slice(0, k); xs.push(rest + " more"); }
    return xs.length < 2 ? (xs[0] || "") : xs.slice(0, -1).join(", ") + " and " + xs[xs.length - 1];
  }

  function spaceWeather(day) {             // one line for the day under the list; an event keeps its own only where it says more
    var S = window.SwxHours;
    S.day(day).then(function (whole) {
      S.fill($("ev-swx-line"), whole, { link: false });
      $("ev-swx").hidden = false;
      Array.prototype.forEach.call($("ev-list").querySelectorAll("[data-swx-day]"), function (el) {
        S.hours(day, el.getAttribute("data-swx-h0"), el.getAttribute("data-swx-h1")).then(function (r) {
          if (S.standsOut(r, whole)) S.fill(el, r, { short: true, link: false });
          else if (el.parentNode) el.parentNode.removeChild(el);
        });
      });
    });
  }

  function render(b) {
    var h = b.hotspots, c = b.changes, day = (h && h.day) || (c && c.day) || "";
    // the bottom line
    if (day) set("brief-day", esc(dateline(day)) + " <span>(UTC data day)</span>");
    var old = oldDay(day);                            // then nothing on the page calls that day "today"
    set("brief-h", '<span class="tic-reading-k">' + (old ? "Latest reading" : "Today\u2019s reading") + "</span>" + esc(b.brief || b.summary || "Today's numbers are below."));
    // the size of each change the reading names: today's share beside its usual level, with the 30 days (same rule as tools/board.py brief())
    var big = ((h && h.areas) || []).filter(function (a) {
      return a.today != null && a.median30 != null && a.change != null && Math.abs(a.change) >= 5 && Math.max(a.today, a.median30) >= 5;
    }).sort(function (x, y) { return y.today - x.today; }).slice(0, 4);
    set("brief-size", big.map(function (a) {
      return "<li><span>" + esc(cap(area(a))) + ": <b>" + pct2(a.today) + "</b> of aircraft had severe GPS error on " + dayShort(day) + ", against a usual " + pct2(a.median30) + ungraded(a) + "</span>" + spark(a.series || []) + "</li>";
    }).join(""));
    if ($("brief-size")) $("brief-size").hidden = !big.length;
    var note = leadNote(leadArea((h && h.areas) || []), day), chk = outsideLine(b.outside_check);
    set("brief-n", note);
    if ($("brief-n")) $("brief-n").hidden = !note;
    set("brief-check", chk);
    if ($("brief-check")) $("brief-check").hidden = !chk;
    set("brief-meta", "Updated " + esc(both(b.built_utc)) + " from aircraft, satellite and official sources.");

    // four numbers, each beside its usual level: the median of the 30 days before (tools/board.py usual)
    var st = [];
    if (c) st.push([n(c.regions_today), "areas with GPS interference", n(c.regions_usual), c.new_count + " started " + week(b, day) + ", " + (c.first_seen_count ? n(c.first_seen_count) + " first seen, " : "") + (c.ended_count ? n(c.ended_count) + " ended, " : "") + n(c.below_count || 0) + " fell below jamming scale"]);
    var s = b.spoofing;
    var v0 = s && s.victims && s.victims[0], vw = v0 && (v0.label_where || (v0.near && "near " + v0.near));
    if (s && s.active != null) st.push([n(s.active), "times an aircraft was shown a false GPS position (spoofing)", n(s.active_usual), n(s.aircraft) + " aircraft affected" + (vw ? "; the most episodes " + vw + ", where the aircraft were" : "")]);
    if (c && c.world && c.world.share != null) st.push([pct2(c.world.share), "of aircraft worldwide had severe GPS error", pct2(c.world.usual), "Position could be off by 93 m or more" + ungraded(c.world)]);
    var lo = ((b.loss && b.loss.areas) || []).filter(function (a) { return !a.hexes || a.hexes_with_mlat / a.hexes >= 0.5; });
    if (lo.length) st.push([pct(lo[0].share), "of aircraft over " + area(lo[0]) + " sent no GPS position", pct(lo[0].usual), "Placed only by timing their signals at ground receivers (multilateration)"]);
    set("stats", st.map(function (x) { return '<div class="stat"><b>' + esc(x[0]) + "</b><span>" + esc(x[1]) + '</span><small class="usual">Usual: ' + (x[2] === "–" ? "not known yet" : esc(x[2])) + "</small><small>" + esc(x[3]) + "</small></div>"; }).join(""));

    // a day with far fewer aircraft than usual (tools/board.py short_day): its counts stand, with this note above them
    var sd = c && c.short_day;
    set("short-day", sd ? esc(sd.note) : "");
    if ($("short-day")) $("short-day").hidden = !sd;

    // map, table and events
    if (day) {
      set("map-day", ", " + esc(dayShort(day)));
      $("map-link").href = $("map-thumb").href = "/map#day=" + day + "&m=jam";
      set("wa-day", esc(dayShort(day)));
    }
    if (h) {
      set("wa-body", h.areas.map(function (a) {
        var lat = a.box ? (a.box[0] + a.box[1]) / 2 : 0, lon = a.box ? (a.box[2] + a.box[3]) / 2 : 0, g = against(a);
        return '<tr><td><a href="' + mapHref(h.day, lat, lon, 5) + '">' + esc(cap(area(a))) + "</a><small>" + (a.aircraft_hexes != null ? n(a.aircraft_hexes) + " aircraft-cells" : "") +
          (g ? "; over " + g.days + " days GPSJam had " + pct2(g.gpsjam_share) + ", Noisefloor " + pct2(g.noisefloor_share) : "") + "</small></td>" +
          '<td class="num"><span class="val">' + (a.today != null ? bar(a.today) : "") + "<span>" + pct(a.today) + "</span></span></td>" +
          '<td class="num sec">' + pct(a.median30) + '</td><td class="num sec">' + signed(a.change) + "</td><td>" + spark(a.series || []) + "</td></tr>";
      }).join(""));
    }
    // standing interference (tools/standing.py): areas that stay high, against a fixed background level
    var sd = b.standing;
    if (sd && sd.rows && sd.rows.length) {
      $("sd").hidden = false;
      set("sd-day", ", " + esc(dayShort(sd.day)));
      set("sd-ref", esc(sd.reference_pct + "%"));
      $("sd-link").href = "/map#day=" + sd.day + "&m=jam";
      var COVS = { not_covered: "; not covered that day", thin: "; thin coverage that day" };
      set("sd-body", sd.rows.map(function (r) {
        var name = r.label || (r.near ? (r.near_kind === "country" || r.near_kind === "sea" ? r.near + (r.near_ref ? " (" + r.near_ref + ")" : "") : r.near) : "Unnamed area");
        var since = dayShort(r.listed_since) + " " + r.listed_since.slice(0, 4) + (r.since_first_read ? " or earlier" : "");
        return '<tr><td><a href="' + mapHref(sd.day, r.lat, r.lon, 5) + '">' + esc(cap(name)) + "</a><small>" + n(r.aircraft_day) + " aircraft-cells a day" + esc(COVS[r.coverage] || "") + "</small></td>" +
          '<td class="num">' + n(r.days_over) + " of " + n(r.window_days || 30) + "</td>" +
          '<td class="num"><span class="val">' + bar(r.share30_pct) + "<span>" + pct(r.share30_pct) + "</span></span></td>" +
          "<td>" + esc(since) + "</td><td>" + spark(r.series || []) + "</td></tr>";
      }).join(""));
    }
    // standing spoofing (tools/standing_spoof.py): areas where aircraft are spoofed day after day, against fixed marks
    var ss = b.standing_spoofing;
    if (ss && ss.rows && ss.rows.length) {
      $("ss").hidden = false;
      set("ss-day", ", " + esc(dayShort(ss.day)));
      $("ss-link").href = "/map#day=" + ss.day + "&m=spf";
      var ssName = function (r) { return '<a href="' + mapHref(ss.day, r.lat, r.lon, 5).replace("&m=jam", "&m=spf") + '">' + esc(cap(r.label || r.near || "Unnamed area")) + "</a>"; };
      var SS_ROWS = 8, rest = ss.rows.slice(SS_ROWS);      // the highest shares in the table, the others in a fold
      if (rest.length) {
        $("ss-more").hidden = false;
        set("ss-more-n", n(rest.length) + " more area" + (rest.length > 1 ? "s" : "") + " with standing spoofing");
        set("ss-rest", rest.map(function (r) {
          return "<li>" + ssName(r) + ": " + pct(r.share30_pct) + ", spoofed on " + n(r.days_spoofed) + " of " + n(r.window_days || 30) + " days, listed since " +
            esc(dayShort(r.listed_since) + " " + r.listed_since.slice(0, 4) + (r.since_first_read ? " or earlier" : "")) + "</li>";
        }).join(""));
      }
      set("ss-body", ss.rows.slice(0, SS_ROWS).map(function (r) {
        var since = dayShort(r.listed_since) + " " + r.listed_since.slice(0, 4) + (r.since_first_read ? " or earlier" : "");
        return "<tr><td>" + ssName(r) + "<small>" + n(r.spoofed_day) + " of " + n(Math.round(r.aircraft_hours_day)) + " aircraft-hours a day</small></td>" +
          '<td class="num">' + n(r.days_spoofed) + " of " + n(r.window_days || 30) + "</td>" +
          '<td class="num"><span class="val">' + bar(r.share30_pct) + "<span>" + pct(r.share30_pct) + "</span></span></td>" +
          "<td>" + esc(since) + "</td><td>" + spark(r.series || []) + "</td></tr>";
      }).join(""));
    }
    var te = b.top_events;
    if (te) {
      set("ev-day", ", " + esc(dayShort(te.day)));
      $("ev-link").href = "/map#day=" + te.day + "&m=jam";
      var all = (te.events || []).slice().sort(function (x, y) { return (y.tier === "major") - (x.tier === "major") || y.peak - x.peak; });
      var evs = all.slice(0, 6);           // majors first, then by peak; the rest are on the map
      set("ev-list", evs.length ? evs.map(function (e) {
        var tier = e.tier === "major" ? "Major" : e.tier === "notable" ? "Notable" : "Minor", k = e.tier === "major" ? 3 : 1;
        var bad = e.aircraft ? Math.round(e.peak * e.aircraft / 100) : null;       // the count the peak share stands for
        var where = e.label_where ? e.label_where.charAt(0).toUpperCase() + e.label_where.slice(1) : e.where ? e.where.charAt(0).toUpperCase() + e.where.slice(1) : e.near ? (e.near_kind === "country" || e.near_kind === "sea" ? "In " + e.near + (e.near_ref ? ", " + e.near_ref : "") : "Near " + e.near) : Math.abs(e.lat).toFixed(1) + "°" + (e.lat >= 0 ? "N" : "S") + " " + Math.abs(e.lon).toFixed(1) + "°" + (e.lon >= 0 ? "E" : "W");
        return '<li><span class="tier"><i style="background: var(--ramp-' + k + ')"></i>' + tier + '</span><span class="where"><a href="' + mapHref(te.day, e.lat, e.lon) + '">' +
          esc(where) + '</a></span><span class="what">' + Math.round(e.peak) + "% of aircraft" + (bad != null ? " (" + n(bad) + " of " + n(e.aircraft) + ")" : "") + "</span>" +
          '<span class="when">' + pad(e.h0) + ":00–" + pad(e.h1) + ":59 UTC" + esc(localHours(te.day, e.h0, e.h1)) + "</span>" + (e.near_mark ? '<span class="note">Close to the major mark: one aircraft more or fewer could change its grade</span>' : "") +
          (e.test ? '<span class="note">Fits announced test ' + esc(e.test) + "</span>" : "") +
          (window.SwxHours ? '<span class="note swx" data-swx-day="' + esc(te.day) + '" data-swx-h0="' + (+e.h0) + '" data-swx-h1="' + (+e.h1) + '" data-swx-short data-swx-nolink></span>' : "") + "</li>";
      }).join("") : '<li class="loading">No major or notable event that day.</li>');
      if (window.SwxHours && evs.length && $("ev-swx-line")) spaceWeather(te.day);
      else if ($("ev-swx")) $("ev-swx").hidden = true;
      var more = [];
      if (all.length > 6) more.push(n(all.length - 6) + " more major or notable event" + (all.length === 7 ? "" : "s") + " on the map");
      if (te.bursts) more.push(n(te.bursts) + " short burst" + (te.bursts === 1 ? "" : "s") + " of interference, minutes long");
      if (te.tests) more.push(n(te.tests) + " announced US test" + (te.tests === 1 ? "" : "s") + " in force");
      set("ev-more", more.length ? "Also that day: " + esc(more.join("; ")) + "." : "");
    }

    // where Noisefloor can't see (tools/board.py coverage, from the newest day's map file)
    var cv = b.coverage;
    if (cv && cv.line) {
      $("cov").hidden = false;
      set("cov-day", " · " + esc(dayShort(cv.day)));
      set("cov-line", esc(cv.line));
      var CAL = {
        position_loss: function (x) { return "Reads low near " + _list(x.where) + ": many aircraft there sent no GNSS position, so they drop out of the count and the share with severe GPS error reads low."; },
        sbas: function (x) { return "The 10 m accuracy measure reads high over the " + _list(x.areas || x.where) + " service area" + ((x.areas || []).length > 1 ? "s" : "") + " in the hours its satellite augmentation service (SBAS) was flagged; the 93 m measure is not affected."; }
      };
      var cal = (cv.calibration || []).filter(function (x) { return CAL[x.id] && (x.where || []).length; });
      set("cov-cal", cal.map(function (x) { return "<li>" + esc(CAL[x.id](x)) + "</li>"; }).join(""));
      $("cov-cal").hidden = !cal.length;
      var all = (cv.not_covered || []).map(function (x) { return x.name; }), th = (cv.thin || []).map(function (x) { return x.name; });
      set("cov-all", (all.length ? "<p><strong>No aircraft data (" + n(all.length) + "):</strong> " + esc(all.join(", ")) + ".</p>" : "") +
        (th.length ? "<p><strong>Few aircraft heard (" + n(th.length) + "):</strong> " + esc(th.join(", ")) + ".</p>" : "") +
        "<p>Nearest first to an area at jamming scale in the last 30 days.</p>");
      $("cov-more").hidden = !(all.length + th.length);
    }

    // this week
    if (c) {
      var wk = week(b, day).replace(/^in the /, "");
      set("wk-h", esc(wk.charAt(0).toUpperCase() + wk.slice(1)));
      // The list holds at most eight areas and an area may have no named place, so the rest of the count is said:
      // "…, and 1 more".
      var COV = { not_covered: " (not covered that day)", thin: " (thin coverage that day)" };
      var names = function (xs, count, skip) {       // skip: a coverage note the group's own heading already says
        var named = xs.filter(function (r) { return r.label || r.near; }).map(function (r) { return (r.label || r.near) + (r.coverage !== skip && COV[r.coverage] || ""); });
        var rest = (count || 0) - named.length;
        if (rest > 0) named.push(named.length ? "and " + n(rest) + " more" : n(rest) + " with no named place nearby");
        return named.join(", ") || "None";
      };
      // areas with recent interference and no jamming-scale day this week that can't be said to have fallen below it
      var un = c.unclear_reasons || {}, few = un.few_aircraft || 0, flat = un.share_not_lower || 0;
      var why = function (k) { return (c.unclear || []).filter(function (r) { return r.reason === k; }); };
      var group = function (head, rows, count, skip) {           // a group with nothing in it is left out
        return count ? "<dt>" + head + " (" + n(count) + ")</dt><dd>" + esc(names(rows, count, skip)) + "</dd>" : "";
      };
      set("wk", group("Started", c.new || [], c.new_count) +
        group("First seen, with too few aircraft before to tell whether it is new", c.first_seen || [], c.first_seen_count) +
        group("Fell below jamming scale", c.below || [], c.below_count) +
        group("Too few aircraft to tell", why("few_aircraft"), few, "not_covered") +
        group("Under jamming scale, but no lower share", why("share_not_lower"), flat) +
        group("Ended", c.ended || [], c.ended_count) +
        (c.long_running ? "<dt>Running " + n(c.long_running_days) + " days or more</dt><dd>" + n(c.long_running) + " areas</dd>" : ""));
    }

    // across the spectrum (the rows are in the page; dash.js fills space weather, sun outages, solar radio and at sea)
    var np = s && s.new_places, nw = (np && np.new) || [];
    var nwNames = labels(nw, "label_where");
    set("r-spoof", s && s.line ? esc(s.line) + (nw.length ? " " + n(nw.length) + " new false position" + (nw.length > 1 ? "s" : "") +
        (nwNames.length ? ", " + esc(nwNames.slice(0, 3).join(", ")) : "") + "." : "")
      : s && s.active != null ? n(s.active) + " active episodes" + ((s.victims || []).length ? "; most aircraft were at " +
      esc(labels(s.victims.slice(0, 3)).join(", ")) : "") +
      (nw.length ? ". New false position" + (nw.length > 1 ? "s" : "") + " " + dayShort(np.day) + ": " + esc(nw.slice(0, 3).map(function (x) {
        return (x.label_where || (x.near ? "near " + x.near : "unnamed")) + " (" + n(x.aircraft) + " aircraft" + (x.km_from_aircraft >= 1000 ? ", " + n(x.km_from_aircraft) + " km from them" : "") + ")";
      }).join("; ")) + (nw.length > 3 ? " and " + (nw.length - 3) + " more" : "") : "") : "Not available in the last build.");
    var sday = s && ((s.region_levels && s.region_levels.day) || s.day);
    if (sday && $("r-spoof-link")) $("r-spoof-link").href = "/map#day=" + sday + "&m=spf&ss=1&sp=1";
    var s6 = b.sentinel6, places6 = s6 ? labels(s6.peaks || []) : [];
    set("r-s6", s6 ? dayShort(s6.day) + ": " + "signs of interference in " + n(s6.raised_cells) + (s6.judged_cells ? " of " + n(s6.judged_cells) : "") + " map cells" + (places6.length ? "; strongest: " + esc(places6.join("; ")) : "") +
      ". Each reading covers a wide region, not a transmitter site." : "Not available in the last build.");
    if (s6 && $("r-s6-link")) $("r-s6-link").href = "/map#day=" + s6.day + "&s6=1";
    var sm = b.smap, placesM = sm ? labels(sm.strongest || []) : [];
    set("r-smap", sm ? "7 days to " + dayShort(sm.day) + ": " + n(sm.sources) + " map cells where one radio source stands out" +
      (placesM.length ? ", among them " + esc(placesM.join("; ")) : "") + ". Mostly radars; not GPS jammers." : "Not available in the last build.");
    if (sm && $("r-smap-link")) $("r-smap-link").href = "/map#day=" + sm.day + "&sm=1";
    set("r-loss", lo.length ? esc(lo.slice(0, 3).map(function (a) { return cap(area(a)) + " " + pct(a.share) + (a.usual != null ? ", usually " + pct(a.usual) : ""); }).join("; ")) + "." : "Not available in the last build.");
    var d = b.declared || {}, bits = [];
    if (d.faa_tests) bits.push(n(d.faa_tests.today) + " US GPS tests today, " + n(d.faa_tests.next7) + " in the next 7 days");
    if (d.notams) bits.push(n(d.notams.groups) + " satellite-navigation warnings to pilots (NOTAMs) in force on " + dayShort(d.notams.day) + " (copies counted once)" +
      (d.notams.counts && d.notams.counts.interference ? ", " + n(d.notams.counts.interference) + " about interference reported or expected" : ""));
    if (d.notices && d.notices.length) bits.push(n(d.notices.length) + " official warning" + (d.notices.length === 1 ? "" : "s") + " to ships and aircraft in force");
    var ea = b.easa && b.easa.tables && b.easa.tables[0];
    if (ea) bits.push("The EU's aviation safety agency (EASA) lists spoofing in " + ea.firs.filter(function (r) { return r.spoofing; }).length + " airspace regions (" + dayShort(ea.date) + ((b.freshness_layers || []).some(function (r) { return r.key === "easa" && r.state === "stale"; }) ? ", its newest list" : "") + ")");
    set("r-notices", bits.length ? esc(bits.join(". ")) + "." : "Not available in the last build.");
    var ev = b.events;
    if (ev) {
      set("r-events-h", "Graded events, " + MON[+ev.month.slice(5, 7) - 1] + " " + ev.month.slice(0, 4));
      set("r-events", n(ev.effect_support["Multiple sources"]) + " seen by two kinds of sensor; " + n(ev.effect_verdict.deliberate_suspected) + " suspected deliberate, because an official notice or EASA's weekly list covers the airspace");
    } else set("r-events", "Not available in the last build.");

    // latest data
    var f = b.freshness || {};
    var lay = {};                                                         // each layer's state against its usual lag (tools/board.py LAYERS)
    (b.freshness_layers || []).forEach(function (r) { lay[r.key] = r; });
    var rd = function (k) { var r = lay[k]; return r && r.newest ? dayShort(r.newest) : null; };
    var fr = [["Aircraft", f.aircraft_day && dayShort(f.aircraft_day), "aircraft"], ["Spoofing", f.spoofing_day && dayShort(f.spoofing_day), "spoofing"],
      ["Graded events", f.events_last_day && dayShort(f.events_last_day), "events"],
      ["Ships at sea (newest capture)", stamp(f.ships_built), "ships"],
      ["Signal flicker in the upper atmosphere (scintillation, ESA)", stamp(f.scintillation_valid), "scintillation"], ["Raised radio noise (CYGNSS)", f.cygnss_day && dayShort(f.cygnss_day), "cygnss"],
      ["GPS interference from orbit (Sentinel-6)", f.s6_day && dayShort(f.s6_day), "s6"], ["Signal flicker measured from orbit (limb S4, COSMIC-2)", f.limb_s4_day && dayShort(f.limb_s4_day), "limb_s4"],
      ["Upper-atmosphere turbulence at ground stations (ROTI)", f.roti_day && dayShort(f.roti_day), "roti"], ["L-band radars from orbit (SMAP), 7 days to", f.smap_day && dayShort(f.smap_day), "smap"],
      ["C-band radars from orbit (Sentinel-1)", rd("s1"), "s1"], ["Radar interference sites (NISAR)", rd("nisar"), "nisar"],
      ["EASA's list of affected airspace", f.easa_table && dayShort(f.easa_table), "easa"], ["This page", stamp(f.board_built)]];
    // the measurements without a line of their own are named only when they are late or missing
    var shown = fr.map(function (r) { return r[2]; });
    (b.freshness_layers || []).forEach(function (r) {
      if (r.state === "ok" || shown.indexOf(r.key) >= 0) return;
      fr.push([r.name, r.newest ? (r.unit === "hours" ? stamp(r.newest) : dayShort(r.newest)) : "no reading", r.key]);
    });
    var stale = (b.stale || []).map(function (s) { return s.name; });     // deploy builders that failed (tools/board.py)
    if (stale.length) fr.push(["Not rebuilt at the last update", stale.join("; ")]);
    var late = function (k) {                                             // later than the layer usually runs
      var r = k && lay[k];
      if (!r || r.state !== "stale") return "";
      return ' <span class="late" title="This layer usually runs within ' + r.allowed + " " + (r.unit === "hours" ? "hours" : "days") + (r.note ? ". " + esc(r.note) : "") + '">late</span>';
    };
    set("fresh", fr.map(function (r) { return "<div><span>" + esc(r[0]) + "</span><span>" + (r[1] ? esc(r[1]) : "not yet") + late(r[2]) + "</span></div>"; }).join(""));
  }

  var img = document.querySelector("#map-thumb img");          // the thumbnail is built at deploy; hide the frame if it isn't there
  if (img) {
    var hide = function () { var t = $("map-thumb"); if (t) t.hidden = true; };
    img.addEventListener("error", hide);
    if (img.complete && !img.naturalWidth) hide();
  }
  get("/data/board.json").then(function (b) {
    if (b && window.TicTime && window.TicTime.onChange) window.TicTime.onChange(function () { render(b); });   // the time setting changed
    if (b) render(b);
    else set("brief-h", "Today's briefing could not be loaded.");
  });
})();

/* "Elsewhere today" (tic-related.js from the hub): the other programs' findings in the countries Noisefloor's own
   current items name. Countries with unusual readings come first, then the rest, each group by how many items name
   it; at most eight. The card stays hidden when the feed or COP's picture cannot be read. */
(function () {
  "use strict";
  function go() {
    var box = document.getElementById("tic-related");
    if (!box || !window.TicRelated) return;
    fetch("/data/feed.geojson", { cache: "no-cache" }).then(function (r) { return r.ok ? r.json() : null; }).then(function (f) {
      if (!f || !f.features) return;
      var score = {};
      f.features.forEach(function (x) {
        var p = x.properties || {}, w = p.tier === "anomaly" ? 1000 : 1;
        (p.countries || []).forEach(function (cc) {
          if (/^[A-Z]{2}$/.test(cc)) score[cc] = (score[cc] || 0) + w;
        });
      });
      var ccs = Object.keys(score).sort(function (a, b) { return score[b] - score[a] || (a < b ? -1 : 1); }).slice(0, 8);
      if (ccs.length) window.TicRelated.render(box, { countries: ccs, here: "noisefloor", level: 2 });
    }).catch(function () {});
  }
  // Deferred scripts run in order before DOMContentLoaded, and tic-related.js comes after this file.
  if (document.readyState === "complete") go();
  else document.addEventListener("DOMContentLoaded", go);
})();
