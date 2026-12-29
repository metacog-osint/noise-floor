/* swx-hours.js: the space weather measured in a given span of UTC hours, for one line shown beside an interference
   event, a count or a day. No dependencies. It reads Noisefloor's own space weather files (contract nf-swx/1, written
   by tools/swx_now.py):
     /data/swx/current.json       about 7 days by 3-hour UTC window: Kp (each value observed or estimated), NOAA's R and
                                  S level, episodes on NOAA's scales, ICAO advisories
     /data/swx/index.json         the UTC days that have a day file, with icao_gnss for each
     /data/swx/days/<day>.json    one UTC day: its eight Kp windows, the day's largest R and S level, its episodes
     /data/swx/history.json       one row per UTC day from 2020: the eight Kp values (GFZ Potsdam); no R, S or ICAO
   Each file is fetched once and kept. The index, day files and the history are fetched only when a span reaches past
   current.json. Kp, R and S are kept by 3-hour UTC window, so a span is read from the windows that hold its hours.

   The result states what was measured in those hours and nothing more: it gives no reason for anything else seen in
   the same hours. Levels are NOAA's (G from Kp, R, S), with NOAA's own word for each. When no file covers the hours
   (unreadable, outside the record, or later than a file that is no longer current) the result says that no reading is
   on file; it never reads as a calm one. A span that only partly falls in the data says which part is covered.

   SwxHours.span(start, end)    -> Promise of a result; start and end are ISO strings, Dates or ms (UTC)
   SwxHours.hours(day, h0, h1)  -> Promise of a result for the UTC hours h0:00 to h1:59 of a day ("2026-12-10", 5, 16)
   SwxHours.day(day)            -> Promise of a result for one UTC day
   SwxHours.fillAll(root, opts) -> fills every element under root that carries data-swx-day (one UTC day),
                                   data-swx-day with data-swx-h0 and data-swx-h1, or data-swx-start with data-swx-end.
                                   data-swx-short asks for the short line, data-swx-nolink leaves the link out.
   SwxHours.standsOut(event, day) -> whether an event's result says more than the line for its whole day
   SwxHours.html(result, opts)  -> the line as HTML: the sentence and the link "What these levels mean"
   SwxHours.facts(start, end, data) -> the result from files already in hand: {current, index, days: {day: file}, history,
                                   now (ms; the clock, for a file's window still open when it was written)}
   SwxHours.todayNotes(current, now) -> NOAA's messages of the last 24 hours and the ICAO advisories in force, as text
   SwxHours.file(name)          -> Promise of one of the files above (or null), fetched once

   A result: { start, end, day, coverage: "full" | "part" | "none", reason, covered: {start, end, windows, of},
     windows: [{start, kp, kind, g, source}], kp: {max, g, start, kind, estimated, windows, of, gfz},
     r, s: {max, at_least, day_only, windows, of} or null, icao: {state, gnss: [...], days: [...]}, episodes: [...],
     sources: [...], sentence, short, windows_text } */
(function (root) {
  "use strict";
  var H3 = 10800000, DAY = 86400000, MAX_WINDOWS = 8 * 62;
  var BASE = "/data/swx/", LINK = "/methods#space-weather-same-hours", LINK_TEXT = "What these levels mean";
  var WORD = ["", "minor", "moderate", "strong", "severe", "extreme"];       // NOAA's word for levels 1 to 5
  var G_KP = [4.67, 5.67, 6.67, 7.67, 9.0];        // NOAA's G level for a 3-hour Kp (the file's scales.G.kp_edges)
  var MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  var cache = {}, asked = {}, fetcher = null, clock = null, histFor = null, histDays = null;

  // ---------- small helpers
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }
  function pad(n) { return (n < 10 ? "0" : "") + n; }
  function num(v) { return v === null || v === undefined || v === "" || !isFinite(+v) ? null : +v; }
  function ms(v) {                         // ISO string, "YYYY-MM-DD", Date or ms -> ms (UTC), or null
    if (v === null || v === undefined || v === "") return null;
    if (typeof v === "number") return isFinite(v) ? v : null;
    if (v instanceof Date) return isFinite(v.getTime()) ? v.getTime() : null;
    var s = String(v).trim().replace(" ", "T");
    if (/^\d{4}-\d{2}-\d{2}$/.test(s)) s += "T00:00:00Z";
    var t = Date.parse(/Z$|[+-]\d\d:?\d\d$/.test(s) ? s : s + "Z");
    return isFinite(t) ? t : null;
  }
  function iso(t) { return new Date(t).toISOString().slice(0, 19) + "Z"; }
  function dayOf(t) { return new Date(t).toISOString().slice(0, 10); }
  function hm(t) { var d = new Date(t); return pad(d.getUTCHours()) + ":" + pad(d.getUTCMinutes()); }
  function dateText(t) { var d = new Date(t); return d.getUTCDate() + " " + MON[d.getUTCMonth()] + " " + d.getUTCFullYear(); }   // "11 Dec 2026"
  function local(t) {                      // the reader's own zone beside UTC, when the page has the Time button's module
    var T = root.TicTime;
    if (!T || !T.zone || T.zone() === "UTC") return "";
    try {                                  // " (8:28 AM CST)", with the day when it is not the UTC day: " (10 Dec, 8:28 PM CST)"
      var o = {}, d = new Date(t);
      new Intl.DateTimeFormat("en-US", { timeZone: T.zone(), day: "numeric", month: "numeric" }).formatToParts(d).forEach(function (p) { o[p.type] = p.value; });
      var same = +o.day === d.getUTCDate() && +o.month === d.getUTCMonth() + 1;
      return " (" + (same ? "" : +o.day + " " + MON[+o.month - 1] + ", ") + T.format(d, { date: false }) + ")";
    } catch (e) { return ""; }
  }
  function when(t) { return hm(t) + " UTC on " + dateText(t) + local(t); }          // "14:28 UTC on 11 Dec 2026 (8:28 AM CST)"
  function gLevel(kp) { var g = 0; G_KP.forEach(function (e, i) { if (kp >= e - 1e-6) g = i + 1; }); return g; }
  function valid(f) { return (num(f && f.valid_for_s) || 10800) * 1000; }
  function noaaStale(f) {
    return ((f && f.sources) || []).some(function (s) { return s && s.id === "noaa-swpc" && s.stale === true; });
  }
  function byStart(list) {
    var m = {};
    (Array.isArray(list) ? list : []).forEach(function (r) { var t = r ? ms(r.start) : null; if (t !== null) m[t] = r; });
    return m;
  }
  function histRow(h, day) {               // the history file's row for a UTC day
    if (!h || !Array.isArray(h.days)) return null;
    if (histFor !== h) { histFor = h; histDays = {}; h.days.forEach(function (r) { if (r && r.day) histDays[r.day] = r; }); }
    return histDays[day] || null;
  }
  function plural(n, one, many) { return n + " " + (n === 1 ? one : many); }

  // ---------- the files: each fetched once; a failed read is not kept, so a later call asks again
  function file(name) {
    if (cache[name]) return cache[name];
    var get = fetcher || function (u) { return root.fetch(u, { cache: "no-cache" }).then(function (r) { return r.ok ? r.json() : null; }); };
    asked[name] = Date.now();
    cache[name] = Promise.resolve().then(function () { return get(BASE + name); }).catch(function () { return null; })
      .then(function (d) { if (!d || typeof d !== "object") { delete cache[name]; return null; } return d; });
    return cache[name];
  }
  function current() {                     // a kept copy that is no longer current is read again, at most every 10 minutes
    return file("current.json").then(function (c) {
      var g = c ? ms(c.generated) : null;
      if (c && g !== null && Date.now() - g > valid(c) && Date.now() - asked["current.json"] > 600000) { delete cache["current.json"]; return file("current.json"); }
      return c;
    });
  }

  // ---------- R and S in a stretch of a day file's windows: the day's largest level, placed by the day's episodes
  function fromEpisodes(eps, letter, lo, hi) {
    var exact = 0, bound = 0;
    eps.forEach(function (e) {
      if (!e || e.scale !== letter) return;
      var s = ms(e.start), en = ms(e.end), pk = ms(e.peak), lv = num(e.level_max) || 1;
      if (s === null || s >= hi || (en !== null && en <= lo)) return;
      if (pk !== null && pk >= lo && pk < hi) exact = Math.max(exact, lv); else bound = Math.max(bound, lv);
    });
    // an episode in progress in these hours whose peak fell outside them: at least level 1 here, its largest unknown
    return bound > exact ? { max: Math.max(exact, 1), at_least: true } : { max: exact, at_least: false };
  }

  // ---------- the facts for a span, from files in hand
  function facts(start, end, data, asDay) {
    var a = ms(start), b = ms(end);
    data = data || {};
    var out = { start: a === null ? null : iso(a), end: b === null ? null : iso(b), day: !!asDay, coverage: "none", reason: null, covered: null,
                windows: [], kp: null, r: null, s: null, icao: { state: "not on file", gnss: [], days: [] }, episodes: [], sources: [] };
    if (a === null || b === null || b < a) { out.reason = "no span"; return finish(out); }
    if (b === a) b = a + 1;
    var w0 = Math.floor(a / H3) * H3, n = Math.ceil((b - w0) / H3);
    if (n > MAX_WINDOWS) { out.reason = "span too long"; return finish(out); }
    var cur = data.current || null, days = data.days || {}, gen = cur ? ms(cur.generated) : null;
    var now = num(data.now) !== null ? +data.now : Date.now();
    var curKp = cur && cur.indices ? byStart(cur.indices.kp_3h) : {}, win = [], used = {}, i;

    // Kp for each 3-hour window: the current file, then the day's file, then the history
    for (i = 0; i < n; i++) {
      var w = w0 + i * H3, d = dayOf(w), row = null, src = null, f = null, hr;
      if (curKp[w] && num(curKp[w].kp) !== null) { row = curKp[w]; src = "current"; f = cur; }
      else if (days[d] && (row = byStart(days[d].kp)[w]) && num(row.kp) !== null) { src = "day"; f = days[d]; }
      else if ((hr = histRow(data.history, d)) && Array.isArray(hr.kp) && num(hr.kp[(w - ms(d)) / H3]) !== null) {
        row = { kp: hr.kp[(w - ms(d)) / H3], kind: "observed" }; src = "history";
      } else continue;
      // a window still open when its file was written is a reading up to that time; it stands for the time since
      // only while that file is current (written no longer ago than valid_for_s, its NOAA source not marked stale)
      var until = w + H3, fg = f ? ms(f.generated) : null;
      if (fg !== null && fg < until) until = Math.min(until, now - fg <= valid(f) && !noaaStale(f) ? Math.max(now, fg) : fg);
      if (until <= a) continue;
      win.push({ start: iso(w), kp: +row.kp, kind: row.kind === "estimated" ? "estimated" : "observed",
                 g: num(row.g) !== null ? +row.g : gLevel(+row.kp), source: src, until: until });
      used[src === "day" ? "days/" + d + ".json" : src === "current" ? "current.json" : "history.json"] = 1;
    }
    out.sources = Object.keys(used);
    if (!win.length) {
      var newest = Object.keys(curKp).map(Number).sort(function (x, y) { return y - x; })[0];
      out.reason = !cur && !data.index && !data.history ? "unreadable" : cur && newest !== undefined && a >= newest ? "later than the file" : "not in the record";
      if (out.reason === "later than the file") out.file_written = iso(gen);
      return finish(out);
    }
    var last = win[win.length - 1], cEnd = Math.min(b, last.until);
    out.coverage = win.length === n && cEnd >= b ? "full" : "part";
    out.covered = { start: iso(Math.max(a, ms(win[0].start))), end: iso(cEnd), windows: win.length, of: n };
    out.windows = win.map(function (x) { return { start: x.start, kp: x.kp, kind: x.kind, g: x.g, source: x.source }; });

    var top = win[0];
    win.forEach(function (x) { if (x.kp > top.kp || (x.kp === top.kp && top.kind === "estimated" && x.kind === "observed")) top = x; });
    out.kp = { max: top.kp, g: top.g, start: top.start, kind: top.kind, estimated: win.filter(function (x) { return x.kind === "estimated"; }).length,
               windows: win.length, of: n, gfz: win.filter(function (x) { return x.source === "history"; }).length };

    // R and S: by 3-hour window in the current file; in a day file, the day's largest level placed by its episodes
    function level(letter, key3h, dayKey) {
      var c3 = cur && cur.indices && Array.isArray(cur.indices[key3h]) ? byStart(cur.indices[key3h]) : null;
      var have = 0, max = null, atLeast = false, dayOnly = false, groups = {};
      function take(v, al, dl) { if (max === null || v > max) { max = v; atLeast = al; dayOnly = dl; } else if (v === max && !al && !dl) { atLeast = false; dayOnly = false; } }
      win.forEach(function (x) {
        var t = ms(x.start), r = c3 && c3[t];
        if (x.source === "current") { if (r && num(r.max) !== null) { have++; take(+r.max, false, false); } }
        else if (x.source === "day") (groups[dayOf(t)] = groups[dayOf(t)] || []).push(t);
      });
      Object.keys(groups).forEach(function (d) {
        var f = days[d], dm = num(f[dayKey]), ws = groups[d], eps = Array.isArray(f.episodes) ? f.episodes : null;
        if (dm === null) return;
        have += ws.length;
        if (dm === 0 || ws.length === 8) return take(dm, false, false);
        var listed = eps && eps.some(function (e) { return e && e.scale === letter; });
        if (!listed) return take(dm, false, true);          // no episode to place it by: the day's largest, said as such
        var p = fromEpisodes(eps, letter, ws[0], ws[ws.length - 1] + H3);
        take(p.max, p.at_least, false);
      });
      return have ? { max: max, at_least: atLeast, day_only: dayOnly, windows: have, of: n } : null;
    }
    out.r = level("R", "r_3h", "r_max");
    out.s = level("S", "s_3h", "s_max");

    // episodes on NOAA's scales that overlap the span (current file and day files, each once)
    var seen = {};
    [cur].concat(Object.keys(days).map(function (d) { return days[d]; })).forEach(function (f) {
      ((f && Array.isArray(f.episodes)) ? f.episodes : []).forEach(function (e) {
        var s = e ? ms(e.start) : null, en = e ? ms(e.end) : null;
        if (s === null || seen[e.id] || s >= b || (en !== null && en <= a)) return;
        seen[e.id] = 1; out.episodes.push(e);
      });
    });

    // ICAO advisories for GNSS: the current file lists a week of them from its first complete day on; before that
    // the index gives one yes or no per UTC day
    var adv = cur && Array.isArray(cur.advisories) ? cur.advisories : null, meta = (cur && cur.advisories_meta) || {};
    var hit = (adv || []).filter(function (e) {
      if (!e || String(e.effect || "").indexOf("GNSS") < 0) return false;
      var from = ms(e.valid_from), to = ms(e.valid_to);
      if (to === null) to = e.status === "in force" ? gen : ms(e.updated);
      return from !== null && to !== null && from < b && to >= a;
    });
    var since = ms(meta.complete_from);
    if (hit.length) out.icao = { state: "valid", gnss: hit, days: [] };
    else if (adv && !cur.advisories_state && since !== null && a >= since && gen !== null && a >= gen - 7 * DAY) out.icao.state = "none";
    else {
      var idx = {}, dl = [], yes = [], unknown = false;
      ((data.index && data.index.days) || []).forEach(function (r) { if (r && r.day) idx[r.day] = r; });
      for (var t = Math.floor(a / DAY) * DAY; t < b; t += DAY) dl.push(dayOf(t));
      dl.forEach(function (d) { var v = idx[d] ? idx[d].icao_gnss : null; if (v === true) yes.push(d); else if (v !== false) unknown = true; });
      if (yes.length) out.icao = { state: "day", gnss: [], days: yes };
      else if (!unknown) out.icao.state = "none";
    }
    return finish(out);
  }

  // ---------- the sentences: fixed wording, built only from the facts
  function gText(k) { return k.g > 0 ? "G" + k.g + ", " + WORD[k.g] + ", on NOAA's scale" : "G0, below NOAA's G1"; }
  function fiveMinus(kp) { return Math.abs(kp - 4.67) < 0.005 ? ", written 5−" : ""; }   // 5− already counts as G1
  function kpNote(k) {
    var notes = [];
    if (k.kind !== "estimated" && k.estimated) notes.push(k.estimated + " of " + k.windows + " Kp values " + (k.estimated === 1 ? "is NOAA's estimate" : "are NOAA's estimates"));
    if (k.gfz) notes.push(k.gfz === k.windows ? "Kp from GFZ Potsdam" : "the older Kp values from GFZ Potsdam");
    return notes.length ? "; " + notes.join("; ") : "";
  }
  function levelText(X, name, o, covered) {
    if (!o) return null;
    var partN = o.windows < covered ? "reading for " + o.windows + " of " + covered + " windows" : "";
    if (o.max === 0) return "no " + name + " level (" + X + "0" + (partN ? ", " + partN : "") + ")";
    return name + " level " + X + o.max + (o.at_least ? " or higher" : " (" + WORD[o.max] + ")") + (o.day_only ? " at some time on that UTC day" : "") + (partN ? " (" + partN + ")" : "");
  }
  function advText(e, short) {
    var lv = e.level ? (short ? e.level : (e.level_name || "") + " (" + e.level + ")").trim()
      : e.forecast_level ? "forecast " + e.forecast_level + ", none observed" : "no level observed";
    return (e.centre || "centre not named") + ", " + lv;
  }
  function finish(o) {
    var H = o.day ? "that day" : "these hours", same = o.day ? "the same UTC day" : "the same hours";
    if (o.coverage === "none") {
      o.sentence = "No space weather reading is on file for " + H + (o.reason === "unreadable" ? ": Noisefloor's space weather file could not be read."
        : o.reason === "later than the file" && o.file_written ? ": the newest file was written at " + when(ms(o.file_written)) + "." : ".");
      o.short = "No space weather reading is on file for " + H + ".";
      o.windows_text = "";
      return o;
    }
    var c = o.covered, k = o.kp, part = o.coverage === "part";
    var lead = "Space weather measured " + (part ? (o.day ? "on" : "in") + " part of " + same : (o.day ? "on " : "in ") + same);
    var range = "from " + when(ms(c.start)) + " to " + when(ms(c.end));
    var kp = "largest Kp " + k.max.toFixed(2) + fiveMinus(k.max) + (k.kind === "estimated" ? ", NOAA's estimate" : "") + " (" + gText(k) + kpNote(k) + ")";
    var r = levelText("R", "radio blackout", o.r, c.windows), s = levelText("S", "radiation storm", o.s, c.windows);
    var rs = !r && !s ? "no R or S level on file for " + H : (r || "no R level on file") + ", " + (s || "no S level on file");
    var ic = o.icao, icao = ic.state === "valid" ? (ic.gnss.length === 1 ? "ICAO GNSS advisory valid in " + H + ": " : ic.gnss.length + " ICAO GNSS advisories valid in " + H + ": ") +
        ic.gnss.map(function (e) { return advText(e, false); }).join("; ")
      : ic.state === "day" ? "an ICAO GNSS advisory was in force on " + (o.day ? "that UTC day" : ic.days.map(function (d) { return dateText(ms(d)); }).join(" and ") + " (UTC)")
      : ic.state === "none" ? "no ICAO GNSS advisory on file for " + H : "ICAO advisories are not on file for " + H;
    o.sentence = lead + (part ? " (readings on file for " + c.windows + " of " + c.of + " 3-hour windows, " + range + ")" : "") + ": " + kp + ", " + rs + "; " + icao + ".";

    function lv(X, x) { return !x ? "no " + X + " level on file" : X + x.max + (x.at_least ? " or higher" : x.max > 0 ? " (" + WORD[x.max] + ")" : ""); }
    var kn = k.kind === "estimated" ? "; NOAA's estimate" : k.estimated ? "; " + k.estimated + " of " + k.windows + " values estimated" : "";
    o.short = "Space weather " + (part ? (o.day ? "on" : "in") + " part of " + same + " (" + c.windows + " of " + c.of + " 3-hour windows on file)" : (o.day ? "on " : "in ") + same) +
      ": Kp up to " + k.max.toFixed(2) + fiveMinus(k.max) +
      " (G" + k.g + (k.g > 0 ? ", " + WORD[k.g] : "") + kn + (k.gfz ? "; GFZ Potsdam" : "") + "), " +
      (!o.r && !o.s ? "no R or S level on file" : lv("R", o.r) + ", " + lv("S", o.s)) + "; " +
      (ic.state === "valid" ? "ICAO GNSS advisory valid: " + ic.gnss.map(function (e) { return advText(e, true); }).join("; ")
        : ic.state === "day" ? "ICAO GNSS advisory in force that UTC day" : ic.state === "none" ? "no ICAO GNSS advisory on file" : "ICAO advisories not on file") + ".";
    var first = ms(o.windows[0].start), end = ms(o.windows[o.windows.length - 1].start) + H3;
    o.windows_text = "Read from the 3-hour UTC windows from " + hm(first) + " on " + dateText(first) + " to " + hm(end) + " on " + dateText(end) + ".";
    return o;
  }

  // ---------- fetch what a span needs, then the facts
  function span(start, end, asDay) {
    var a = ms(start), b = ms(end), data = { current: null, index: null, days: {}, history: null, now: clock ? clock() : Date.now() };
    if (a === null || b === null || b < a) return Promise.resolve(facts(start, end, data, asDay));
    return current().then(function (cur) {
      data.current = cur;
      var have = cur && cur.indices ? byStart(cur.indices.kp_3h) : {}, starts = Object.keys(have).map(Number), need = {};
      var oldest = starts.length ? Math.min.apply(null, starts) : null, n = Math.min(MAX_WINDOWS, Math.ceil((b - Math.floor(a / H3) * H3) / H3));
      // only windows older than the current file's first one can be in a day file or the history (all of them when the
      // current file could not be read)
      for (var w = Math.floor(a / H3) * H3, i = 0; i < n; i++, w += H3) if (!have[w] && (oldest === null || w < oldest)) need[dayOf(w)] = 1;
      need = Object.keys(need);
      if (!need.length) return facts(a, b, data, asDay);
      return file("index.json").then(function (idx) {
        data.index = idx;
        var listed = {}, firstDay = null;
        ((idx && idx.days) || []).forEach(function (r) { if (r && r.day) { listed[r.day] = 1; if (firstDay === null || r.day < firstDay) firstDay = r.day; } });
        var jobs = need.filter(function (d) { return listed[d]; }).map(function (d) { return file("days/" + d + ".json").then(function (f) { data.days[d] = f; }); });
        if (need.some(function (d) { return !listed[d] && (firstDay === null || d < firstDay); })) jobs.push(file("history.json").then(function (h) { data.history = h; }));
        return Promise.all(jobs).then(function () {
          Object.keys(data.days).forEach(function (d) { if (!data.days[d]) delete data.days[d]; });
          return facts(a, b, data, asDay);
        });
      });
    });
  }
  function hours(day, h0, h1) {
    var t = ms(day);
    h0 = num(h0); h1 = num(h1);
    if (t === null || h0 === null) return Promise.resolve(facts(null, null, {}));
    return span(t + h0 * 3600000, t + ((h1 === null ? h0 : h1) + 1) * 3600000);
  }
  function day(d) { var t = ms(String(d).slice(0, 10)); return t === null ? Promise.resolve(facts(null, null, {}, true)) : span(t, t + DAY, true); }

  // ---------- under a list that has one line for its day: does this event's own reading add anything to it?
  // Yes when its hours reached G3, S2 or R3, had an ICAO GNSS advisory in force, or were covered by fewer readings
  // than the day line.
  function standsOut(res, dayRes) {
    var rank = { none: 0, part: 1, full: 2 };
    if ((res.kp && res.kp.g >= 3) || (res.s && res.s.max >= 2) || (res.r && res.r.max >= 3)) return true;
    if (res.icao && res.icao.state === "valid") return true;
    if (!dayRes) return true;
    return rank[res.coverage] < rank[dayRes.coverage] || (!res.r && !!dayRes.r) || (!res.s && !!dayRes.s);
  }

  // ---------- into the page
  function html(res, opts) {
    opts = opts || {};
    return esc(opts.short ? res.short : res.sentence) + (opts.link === false ? "" : ' <a href="' + esc(opts.href || LINK) + '">' + LINK_TEXT + "</a>");
  }
  function fill(el, res, opts) {
    if (!el) return res;
    el.innerHTML = html(res, opts);
    if (res.windows_text) el.setAttribute("title", res.windows_text); else el.removeAttribute("title");
    return res;
  }
  function fillAll(scope, opts) {
    opts = opts || {};
    var doc = root.document, els = (scope || doc).querySelectorAll("[data-swx-day],[data-swx-start]"), jobs = [];
    Array.prototype.forEach.call(els, function (el) {
      var d = el.getAttribute("data-swx-day"), h0 = el.getAttribute("data-swx-h0"), h1 = el.getAttribute("data-swx-h1");
      var o = { short: opts.short !== undefined ? opts.short : el.hasAttribute("data-swx-short"),
                link: opts.link !== undefined ? opts.link : !el.hasAttribute("data-swx-nolink"), href: opts.href };
      var a = el.getAttribute("data-swx-start"), b = el.getAttribute("data-swx-end"), key = [d, h0, h1, a, b, o.short, o.link, o.href].join("|");
      if (el.getAttribute("data-swx-done") === key) return;            // already filled for these hours
      var p = d && h0 !== null ? hours(d, h0, h1) : d ? day(d) : span(a, b);
      jobs.push(p.then(function (res) { el.setAttribute("data-swx-done", key); return fill(el, res, o); }));
    });
    return Promise.all(jobs);
  }

  // ---------- the Today page's row: NOAA's messages of the last 24 hours and the ICAO advisories in force
  function messageKind(k) {                // NOAA's product kinds: an alert is measured, a warning or a watch is NOAA's forecast
    k = String(k || "").toLowerCase();
    if (/cancel|summary/.test(k)) return null;
    return /watch/.test(k) ? "watch" : /warning/.test(k) ? "warning" : /alert/.test(k) ? "alert" : null;
  }
  function todayNotes(cur, now) {
    if (!cur) return "";
    now = now === undefined || now === null ? Date.now() : ms(now);
    var out = [], count = { alert: 0, warning: 0, watch: 0 }, newest = null;
    (Array.isArray(cur.alerts) ? cur.alerts : []).forEach(function (m) {
      var k = m ? messageKind(m.kind) : null, t = m ? ms(m.issued) : null;
      if (!k || t === null || !m.headline || t > now || now - t > DAY) return;
      count[k]++;
      if (!newest || t > newest.t) newest = { t: t, kind: k, headline: String(m.headline) };
    });
    if (newest) {                          // one sentence with the ICAO part below; the headline is NOAA's own
      var parts = [["alert", "alerts"], ["warning", "warnings"], ["watch", "watches"]].filter(function (p) { return count[p[0]]; })
        .map(function (p) { return plural(count[p[0]], p[0], p[1]); });
      var total = count.alert + count.warning + count.watch, fc = newest.kind === "alert" ? "" : " (NOAA's forecast)";
      out.push("In the last 24 hours NOAA issued " + (parts.length > 1 ? parts.slice(0, -1).join(", ") + " and " : "") + parts[parts.length - 1] +
        (total > 1 ? ", the newest " + (newest.kind === "alert" ? "an alert" : "a " + newest.kind) : "") + fc +
        ": “" + newest.headline.replace(/\s+/g, " ").trim().replace(/\.$/, "") + "”");
    }
    var inForce = (Array.isArray(cur.advisories) ? cur.advisories : []).filter(function (e) { return e && (e.in_force === true || e.status === "in force"); })
      .sort(function (x, y) { return (ms(y.updated) || 0) - (ms(x.updated) || 0); });
    if (inForce.length) {
      var e = inForce[0];
      out.push(plural(inForce.length, "ICAO advisory is", "ICAO advisories are") + " in force, " + (inForce.length > 1 ? "the newest " : "") + "from " +
        (e.centre || "a centre not named") + ": " + (e.effect || "effect not given") + ", " +
        (e.level ? e.level + (e.level_name ? " (" + e.level_name + ")" : "") : e.forecast_level ? "forecast " + e.forecast_level + ", none observed" : "no level observed") +
        (e.level && e.area ? ", " + e.area : ""));
    }
    return out.length ? out.join("; ") + "." : "";
  }

  var api = { span: function (s, e) { return span(s, e, false); }, hours: hours, day: day, facts: facts, html: html, fill: fill, fillAll: fillAll,
              todayNotes: todayNotes, standsOut: standsOut, file: file, gLevel: gLevel, LINK: LINK, LINK_TEXT: LINK_TEXT,
              configure: function (o) { o = o || {}; if (o.base) BASE = o.base; if (o.fetch !== undefined) fetcher = o.fetch; if (o.now !== undefined) clock = o.now; if (o.link) LINK = api.LINK = o.link; cache = {}; asked = {}; return api; } };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  root.SwxHours = api;
})(typeof window !== "undefined" ? window : globalThis);
