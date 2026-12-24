/* space-hf.js: the HF radio part of the Space weather page. Blocks that are never mixed: what NOAA's D-RAP model
   computes (modelled), and what receivers reported hearing (observed): WSPR pairs in the last hour, and the
   NCDXF/IARU beacons over the last whole UTC day. All come from Noisefloor's space weather file
   (/data/swx/current.json, key "hf"), which tools/swx_hf.py fills. A missing or old part reads "No current reading",
   never as a quiet one. */
(function () {
  "use strict";
  var FILE = "/data/swx/current.json";
  var MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  var $ = function (id) { return document.getElementById(id); };
  var T = window.TicTime || null;
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }
  function pad(n) { return (n < 10 ? "0" : "") + n; }
  function hm(d) { return pad(d.getUTCHours()) + ":" + pad(d.getUTCMinutes()); }
  function local(d) {                      // " (9:00 PM CST)" in the reader's zone, named; with the day when it is not the UTC
    try {                                  // day, " (23 Dec, 10:00 PM CST)"; nothing when the reader chose UTC
      if (!T || T.zone() === "UTC") return "";
      var o = {};
      new Intl.DateTimeFormat("en-US", { timeZone: T.zone(), day: "numeric", month: "numeric" }).formatToParts(d).forEach(function (p) { o[p.type] = p.value; });
      var day = +o.day === d.getUTCDate() && +o.month === d.getUTCMonth() + 1 ? "" : +o.day + " " + MON[+o.month - 1] + ", ";
      return " (" + day + T.format(d, { date: false }) + ")";
    } catch (e) { return ""; }
  }
  function when(s) { var d = new Date(s); return isNaN(d) ? "" : d.getUTCDate() + " " + MON[d.getUTCMonth()] + " " + d.getUTCFullYear() + ", " + hm(d) + " UTC" + local(d); }
  function pct(v) { return v === null || v === undefined ? "–" : Math.round(v * 100) + "%"; }
  function mhz(v) { return v === null || v === undefined ? "–" : Number(v).toFixed(1); }
  function table(head, rows, nums) {       // a long table opens in a ten-row window (tic-fold.js)
    return '<div class="tw swx-tw"><table data-tic-fold><thead><tr>' + head.map(function (h, i) {
      return "<th" + (nums.indexOf(i) >= 0 ? ' class="num"' : "") + ' scope="col">' + esc(h) + "</th>";
    }).join("") + "</tr></thead><tbody>" + rows.map(function (r) {
      return "<tr>" + r.map(function (c, i) { return "<td" + (nums.indexOf(i) >= 0 ? ' class="num"' : "") + ">" + c + "</td>"; }).join("") + "</tr>";
    }).join("") + "</tbody></table></div>";
  }
  function set(id, html) { var el = $(id); if (el) { el.innerHTML = html; if (window.TicFold && window.TicFold.scan) window.TicFold.scan(); } }
  function none(why) { return '<p class="callout">No current reading. ' + esc(why) + "</p>"; }
  function source(F, id) { return ((F && F.sources) || []).filter(function (s) { return s && s.id === id; })[0] || null; }

  function model(F, old) {
    var d = F && F.hf && F.hf.modelled && F.hf.modelled.drap;
    if (old) return none("Noisefloor's file is more than three hours old.");
    if (!d) return none("NOAA's D-RAP file could not be read at the last update.");
    if (d.stale) return none("NOAA's D-RAP file was last valid at " + when(d.valid) + ", too old to show as current.");
    var msg = d.messages || {};
    var lines = [["X-ray status", msg.xray], ["X-ray warning", msg.xray_warning], ["Proton status", msg.proton], ["Proton warning", msg.proton_warning],
      ["Estimated recovery time", msg.recovery]].filter(function (m) { return m[1]; });
    var rows = (d.regions || []).concat(d.polar || []).map(function (r) {
      return [esc(r.name), mhz(r.mhz_max), mhz(r.mhz_median), esc((r.bands_at_or_below || []).join(", ") || "none")];
    });
    return '<p class="swx-label"><strong>' + esc(d.label) + ".</strong></p>" +
      '<dl class="swx-now"><div class="swx-fact"><dt>Highest affected frequency anywhere, as modelled</dt><dd><p class="v">' + mhz(d.global_max_mhz) +
      " MHz</p><p>Model valid at " + esc(when(d.valid)) + "</p></dd></div>" +
      '<div class="swx-fact"><dt>NOAA\'s status lines for the model</dt><dd>' + (lines.length ? lines.map(function (m) {
        return "<p>" + esc(m[0]) + ": " + esc(m[1]) + "</p>"; }).join("") : "<p>None given.</p>") + "</dd></div></dl>" +
      '<p class="swx-what">' + esc(d.quantity) + "</p>" +
      table(["Region", "Highest affected frequency (MHz)", "Median across the region (MHz)", "Amateur bands at or below the highest"], rows, [1, 2]) +
      '<p class="small">' + esc(d.bands_note) + " " + esc(d.not_covered) + " Inputs: " + esc(d.inputs) + ". Source: NOAA Space Weather Prediction Center, " +
      '<a href="https://www.swpc.noaa.gov/products/d-region-absorption-predictions-d-rap">D-Region Absorption Predictions</a>.</p>';
  }

  function observed(F, old) {
    var w = F && F.hf && F.hf.observed && F.hf.observed.wspr;
    var src = source(F, "wspr-live");
    if (old) return none("Noisefloor's file is more than three hours old.");
    if (!w) return none("The WSPR counts could not be read at the last update" + (src && src.error ? " (wspr.live did not answer)." : "."));
    var names = w.regions || {};
    var rows = (w.rows || []).slice().sort(function (a, b) {
      var x = a.reading === "below its usual range" ? 0 : 1, y = b.reading === "below its usual range" ? 0 : 1;
      return x - y || b.pairs_usual - a.pairs_usual;
    }).map(function (r) {
      var usual = r.usual_share === null || r.usual_share === undefined ? "not yet known" : pct(r.usual_share) + " (" + pct(r.usual_low) + " to " + pct(r.usual_high) + ")";
      return [esc(r.band), esc(names[r.from] || r.from) + " to " + esc(names[r.to] || r.to), r.pairs_usual.toLocaleString("en-US"), pct(r.share_heard), usual,
        r.pairs_closed.toLocaleString("en-US"), r.pairs_end_silent.toLocaleString("en-US"), esc(r.reading.charAt(0).toUpperCase() + r.reading.slice(1))];
    });
    var below = (w.rows || []).filter(function (r) { return r.reading === "below its usual range"; }).length;
    return '<p class="swx-label"><strong>' + esc(w.label) + ".</strong></p>" +
      '<dl class="swx-now"><div class="swx-fact"><dt>Hour read</dt><dd><p class="v">' + esc(when(w.hour)) + '</p><p>The hour that began then; the newest complete hour at the last update.</p></dd></div>' +
      '<div class="swx-fact"><dt>Band and region pairs below their usual range</dt><dd><p class="v">' + below + " of " + rows.length +
      "</p><p>Usual range: the same hour on each of the 14 days before.</p></dd></div></dl>" +
      (rows.length ? table(["Band", "Path, transmitter to receiver", "Pairs usually heard", "Share heard this hour", "Usual share (lowest to highest)",
        "Not heard, both ends working", "Not heard, one end silent", "Reading"], rows, [2, 3, 5, 6]) : '<p class="small">No band and region pair had 20 usually-heard pairs in this hour.</p>') +
      '<p class="small">' + esc(w.reading_note) + ' <a href="/methods#hf-observed">How the count is made, and how it did on three large flares</a>. ' + esc(w.credit) +
      ' (<a href="https://wspr.live/">wspr.live</a>). Counts are by band and region only; no station is named.</p>';
  }

  function day(s) { var d = new Date(s + "T00:00:00Z"); return isNaN(d) ? esc(s) : d.getUTCDate() + " " + MON[d.getUTCMonth()] + " " + d.getUTCFullYear(); }
  function num(v) { return v === null || v === undefined ? "–" : Number(v).toLocaleString("en-US", { maximumFractionDigits: 1 }); }

  function beacons(F, old) {
    var b = F && F.hf && F.hf.observed && F.hf.observed.beacons;
    var src = source(F, "rbn-ncdxf");
    if (old) return none("Noisefloor's file is more than three hours old.");
    if (!b) return none("The beacon count could not be read at the last update" + (src && src.error ? " (the Reverse Beacon Network's day file did not arrive)." : "."));
    if (b.stale) return none("The newest day of beacon counts held is " + day(b.day) + ", too old to show as the latest day.");
    var names = b.regions || {};
    var rows = (b.rows || []).slice().sort(function (x, y) { return y.hours_below - x.hours_below || y.heard - x.heard; }).map(function (r) {
      var hrs = (r.below_hours || []).map(function (h) { return pad(h); }).join(", ") || "none";
      var path = r.from === r.to ? "Within " + esc(names[r.from] || r.from) : esc(names[r.from] || r.from) + " to " + esc(names[r.to] || r.to);
      return ["<strong>" + esc(r.band) + "</strong> " + path, r.hours_below + " of " + r.hours_read, num(r.heard) + " (" + num(r.usual) + ")", hrs];
    });
    return '<p class="swx-label"><strong>' + esc(b.label) + ".</strong></p>" +
      '<dl class="swx-now"><div class="swx-fact"><dt>Day read</dt><dd><p class="v">' + day(b.day) + ' UTC</p><p>The newest whole UTC day, which ended ' + esc(when(b.day_end)) +
      ". The network posts a day's file after the day ends, so this reading is a day old.</p></dd></div>" +
      '<div class="swx-fact"><dt>Hours below their usual range</dt><dd><p class="v">' + num(b.hours_below) + " of " + num(b.hours_read) +
      "</p><p>Hours read, over all bands and region pairs. Usual range: the same hour on each of the 14 days before.</p></dd></div>" +
      '<div class="swx-fact"><dt>Receivers that decoded a beacon that day</dt><dd><p class="v">' + num(b.receivers) + "</p><p>" + num(b.decodes) + " decodes of the 18 beacons.</p></dd></div></dl>" +
      (rows.length ? table(["Band and path, beacons to receivers", "Hours below usual range, of hours read", "Heard in the hours read (usual)",
        "Hours that were below (UTC)"], rows, [1, 2]) +
        '<p class="small">Heard: beacon transmissions decoded by at least one receiver in the receiving region, summed over the hours read; each beacon sends 20 an hour on each band. ' +
        "Usual: the sum of each read hour's median over the 14 days before. An hour is named by the hour it began, so 09 is 09:00 to 10:00 UTC.</p>" : "") +
      '<p class="small">' + esc(b.reading_note) + " " + esc(b.limits) + ' <a href="/methods#hf-beacons">How the count is made, and how it did on three large flares</a>. ' +
      '<a href="/data/swx/hf-beacons.json">The day hour by hour</a>. ' + esc(b.credit) + ' (<a href="https://www.reversebeacon.net/raw_data/">Reverse Beacon Network</a>, ' +
      '<a href="https://www.ncdxf.org/beacon/">NCDXF beacons</a>). Counts are by band and region only; no receiver is named.</p>';
  }

  function render(F) {
    var t = F && F.generated ? Date.parse(F.generated) : NaN;
    var old = !F || isNaN(t) || (Date.now() - t) / 1000 > (F.valid_for_s || 10800);
    if (F && !F.hf && !old) {
      set("hf-model", none("The file does not carry the HF part yet."));
      set("hf-obs", none("The file does not carry the HF part yet."));
      set("hf-beacons", none("The file does not carry the HF part yet."));
      return;
    }
    set("hf-model", model(F, old));
    set("hf-obs", observed(F, old));
    set("hf-beacons", beacons(F, old));
  }
  function load() {
    fetch(FILE, { cache: "no-cache" }).then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; }).then(render);
  }
  function start() { if (!$("hf-model")) return; load(); setInterval(load, 15 * 60 * 1000); if (T && T.onChange) T.onChange(load); }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
})();
