/* charts-swx.js: the day rows behind the Kp and F10.7 panels on the Trends page (charts.js draws them).
   Two files of the space weather contract nf-swx/1 are read:
     /data/swx/history.json  one row per UTC day from 2020: kp (the eight 3-hour values), kp_max, ap, f107, definitive,
                             g_max. GFZ Potsdam's Kp and F10.7 file (CC BY 4.0); the file carries its own credit line.
     /data/swx/index.json    the newest days: kp_max, f107, g_max, complete. NOAA Space Weather Prediction Center's
                             7-day series (a US Government work, public domain).
   A day comes from the history file when it is there, and from the index only when the history file does not hold
   that value yet. A value neither file holds is null: a gap in the chart, never a zero.
   NFTrendSwx.rows(days, history, index): one row for each day asked for, in the same order,
     { day, kp, g, f107, kpFrom, f107From, complete }: kp the day's highest 3-hour Kp, g NOAA's G level for that Kp as
     the file states it (0 to 5, or null), f107 in solar flux units, kpFrom and f107From "gfz", "gfz-preliminary",
     "noaa" or null, complete false when a NOAA value is for a UTC day that has not ended.
   NFTrendSwx.gLabel(g): "G2 (Moderate)", NOAA's own name for the level; "" below G1 or when unknown.
   NFTrendSwx.note(row, key): what to say beside a value ("kp" or "f107"); "" for a settled GFZ value.
   NFTrendSwx.fromText(row): the "Values from" cell of the table.
   NFTrendSwx.summary(rows): what the credit line needs (the preliminary span, the days taken from NOAA, counts).
   NFTrendSwx.axisTop(max): a round top for the F10.7 axis.
   A third file is read on its own, for the Hp30 panel:
     /data/swx/hp30-daily.json  one row per UTC day from 1 Oct 2025: hp30_max, hp30_mean and n, how many of the day's
                             48 half-hour values it has. GFZ Potsdam's Hpo index (CC BY 4.0), with its own credit line.
   NFTrendSwx.hpRows(days, file): one row for each day asked for, { day, max, mean, n, complete }: max and mean the
     highest and the mean of the day's Hp30 values (null when the file has no row for the day), complete false when
     the day has fewer than its 48 values. Hp30 is never given a G level: NOAA defines G on the 3-hour Kp only.
   NFTrendSwx.hpNote(row): what to say beside a value from a day that lacks some of its 48 values; "" otherwise.
   NFTrendSwx.hpTop(max): the top of the Hp30 axis: 9, as for Kp, or the next multiple of 3 when a value is higher.
   NFTrendSwx.hpSummary(rows): how many days have a value, and the days that lack some of their 48. */
(function (root) {
  "use strict";
  var G_NAMES = ["", "Minor", "Moderate", "Strong", "Severe", "Extreme"];   // NOAA Space Weather Scales, G1 to G5

  function num(v) { return typeof v === "number" && isFinite(v) ? v : null; }
  function byDay(file) {
    var out = {};
    ((file && file.days) || []).forEach(function (r) { if (r && typeof r.day === "string") out[r.day] = r; });
    return out;
  }
  function kpOf(r) {               // the day's highest 3-hour Kp: the file's own kp_max, else the largest of its windows
    if (!r) return null;
    var k = num(r.kp_max);
    if (k !== null) return k;
    var vals = (Array.isArray(r.kp) ? r.kp : []).map(num).filter(function (v) { return v !== null; });
    return vals.length ? Math.max.apply(null, vals) : null;
  }
  function level(r) { var g = r ? num(r.g_max) : null; return g !== null && g >= 0 && g <= 5 ? Math.round(g) : null; }

  function rows(days, history, index) {
    var H = byDay(history), I = byDay(index);
    return (days || []).map(function (day) {
      var h = H[day], x = I[day];
      var o = { day: day, kp: kpOf(h), g: null, f107: h ? num(h.f107) : null, kpFrom: null, f107From: null, complete: true };
      if (o.kp !== null) { o.g = level(h); o.kpFrom = h.definitive === false ? "gfz-preliminary" : "gfz"; }
      else if (kpOf(x) !== null) { o.kp = kpOf(x); o.g = level(x); o.kpFrom = "noaa"; }
      if (o.f107 !== null) o.f107From = "gfz";
      else if (x && num(x.f107) !== null) { o.f107 = num(x.f107); o.f107From = "noaa"; }
      if ((o.kpFrom === "noaa" || o.f107From === "noaa") && x.complete !== true) o.complete = false;
      return o;
    });
  }

  function gLabel(g) { return g >= 1 && g <= 5 ? "G" + g + " (" + G_NAMES[g] + ")" : ""; }

  function note(r, key) {
    var from = key === "kp" ? r.kpFrom : r.f107From;
    if (from === "gfz-preliminary") return "preliminary";
    if (from === "noaa") return r.complete ? "from NOAA" : "from NOAA, day not complete";
    return "";
  }

  function fromText(r) {
    function one(from) { return from === "noaa" ? "NOAA" : from === "gfz-preliminary" ? "GFZ, preliminary" : from === "gfz" ? "GFZ" : ""; }
    var k = one(r.kpFrom), f = one(r.f107From), end = r.complete ? "" : " (day not complete)";
    if (!k && !f) return "–";
    if (!k || !f) return (k ? "Kp: " + k : "F10.7: " + f) + end;
    if (r.kpFrom === "gfz-preliminary" && r.f107From === "gfz") return "GFZ (Kp preliminary)";
    return (k === f ? k : "Kp: " + k + "; F10.7: " + f) + end;
  }

  function summary(list) {
    var s = { kpDays: 0, f107Days: 0, preliminary: null, noaa: [], open: [] };
    (list || []).forEach(function (r) {
      if (r.kp !== null) s.kpDays++;
      if (r.f107 !== null) s.f107Days++;
      if (r.kpFrom === "gfz-preliminary") {
        if (!s.preliminary) s.preliminary = { from: r.day, to: r.day, days: 0 };
        s.preliminary.to = r.day; s.preliminary.days++;
      }
      if (r.kpFrom === "noaa" || r.f107From === "noaa") { s.noaa.push(r.day); if (!r.complete) s.open.push(r.day); }
    });
    return s;
  }

  function axisTop(max) {
    var tops = [100, 200, 300, 400, 600, 800, 1200];
    for (var i = 0; i < tops.length; i++) if (max <= tops[i]) return tops[i];
    return Math.ceil(max / 400) * 400;
  }

  function hpRows(days, file) {
    var H = byDay(file);
    return (days || []).map(function (day) {
      var r = H[day], max = r ? num(r.hp30_max) : null;
      if (max === null) return { day: day, max: null, mean: null, n: null, complete: true };
      var n = num(r.n);
      return { day: day, max: max, mean: num(r.hp30_mean), n: n, complete: n === 48 };
    });
  }
  function hpNote(r) {
    if (!r || r.max === null || r.complete) return "";
    return r.n === null ? "not all of the day's 48 values" : "from " + r.n + " of the day's 48 values";
  }
  function hpTop(max) { return !(max > 9) ? 9 : Math.ceil(max / 3) * 3; }
  function hpSummary(list) {
    var s = { days: 0, partial: [] };
    (list || []).forEach(function (r) { if (r.max !== null) { s.days++; if (!r.complete) s.partial.push(r.day); } });
    return s;
  }

  var api = { rows: rows, gLabel: gLabel, note: note, fromText: fromText, summary: summary, axisTop: axisTop,
              hpRows: hpRows, hpNote: hpNote, hpTop: hpTop, hpSummary: hpSummary };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  root.NFTrendSwx = api;
})(typeof window !== "undefined" ? window : globalThis);
