/* Space weather page, "Forecast CME arrivals": model forecasts of when a coronal mass ejection's shock reaches Earth.
   Reads the cme_forecasts block of /data/swx/current.json and the kept record /data/swx/cme-forecasts.json
   (tools/swx_cme.py). Every arrival time is a forecast from NASA's research model and is labelled so on each row; an
   observed shock is NASA's catalogue record and sits beside the forecast, never in its place. The page computes no
   totals and no score. A file past its valid time, or a catalogue that was not read, is said plainly and is never
   shown as "nothing forecast". */
(function () {
  "use strict";
  var box = document.getElementById("cme-body");
  if (!box) return;
  var MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  var NAMES = ["", "minor", "moderate", "strong", "severe", "extreme"];
  var DONKI = "https://ccmc.gsfc.nasa.gov/tools/DONKI/", BOARD = "https://ccmc.gsfc.nasa.gov/scoreboards/cme/";
  var F = null, R = null, drawn = null;
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }
  function pad(n) { return (n < 10 ? "0" : "") + n; }
  function ms(s) { var t = s ? Date.parse(s) : NaN; return isFinite(t) ? t : null; }
  function dayShort(d) { return d.getUTCDate() + " " + MON[d.getUTCMonth()]; }
  function local(d) {                      // " (8:03 PM CST)", with the day when it differs from the UTC day
    var T = window.TicTime, zone = T ? T.zone() : "UTC";
    if (!T || zone === "UTC") return "";
    var ld = "";
    try {
      var o = {};
      new Intl.DateTimeFormat("en-US", { timeZone: zone, day: "numeric", month: "numeric" }).formatToParts(d).forEach(function (p) { o[p.type] = p.value; });
      ld = +o.day + " " + MON[+o.month - 1];
    } catch (e) { ld = ""; }
    return " (" + (ld && ld !== dayShort(d) ? ld + ", " : "") + T.format(d, { date: false }) + ")";
  }
  function hm(d) { return pad(d.getUTCHours()) + ":" + pad(d.getUTCMinutes()) + " UTC"; }
  function when(t) { var d = new Date(t); return dayShort(d) + " " + d.getUTCFullYear() + ", " + hm(d) + local(d); }
  function whenShort(t) { var d = new Date(t); return dayShort(d) + ", " + hm(d) + local(d); }
  function whenOf(s) { var t = ms(s); return t === null ? "" : esc(when(t)); }
  function link(href, text) { return '<a href="' + esc(href) + '">' + esc(text) + "</a>"; }
  function hours(h) { return (Math.abs(h) === 1 ? "1 hour" : Math.abs(h) + " hours"); }

  // ---------- one forecast's parts
  function kpText(k) {                     // "Kp 2 to 3"
    if (!k || k.min === null || k.min === undefined) return "";
    return "Kp " + (k.min === k.max ? k.min : k.min + " to " + k.max);
  }
  function kpNote(k) {                     // NOAA's G level for the top of the range, by NOAA's own threshold
    if (!k || k.max === null || k.max === undefined) return "";
    var g = [4.67, 5.67, 6.67, 7.67, 9].filter(function (e) { return k.max >= e - 1e-6; }).length;   // NOAA's G levels by Kp
    return g > 0 ? "A Kp of " + k.max + " would be G" + g + " (" + NAMES[g] + ") on NOAA's geomagnetic storm scale."
      : "That is below G1, where NOAA's geomagnetic storm scale begins (Kp 4.67).";
  }
  function kpAngles(k) {
    var a = (k && k.by_clock_angle_deg) || {}, bits = ["90", "135", "180"].filter(function (x) { return a[x] !== null && a[x] !== undefined; })
      .map(function (x) { return "Kp " + a[x] + " at " + x + "°"; });
    return bits.length ? bits.join(", ") : "";
  }
  function impactText(v) {
    if (v === "glancing blow") return "NASA marks this run a glancing blow: the model has the edge of the CME reaching Earth, not its centre.";
    if (v === "minor impact") return "NASA marks this run a minor impact.";
    return "";
  }
  function difference(h) {                 // observed minus forecast, in hours
    if (h === null || h === undefined) return "";
    if (h === 0) return "at the forecast time";
    return hours(h) + (h > 0 ? " after" : " before") + " the forecast time";
  }
  function cmeLine(f) {
    var c = (f.cmes || []).filter(function (x) { return x && ms(x.start) !== null; });
    if (!c.length) return "";
    return (c.length > 1 ? c.length + " CMEs in this run, first seen leaving the sun " : "CME first seen leaving the sun ") +
      c.map(function (x) { return esc(when(ms(x.start))) + (x.speed_km_s ? ", measured by NASA's analysts at " + esc(Math.round(x.speed_km_s)) + " km/s" : ""); }).join("; ") + ".";
  }

  function openCard(f, B) {
    var t = ms(f.predicted_arrival), a = ms(f.earliest), b = ms(f.latest), subs = [];
    if (a !== null && b !== null) {
      subs.push("<p>Forecast window: " + esc(whenShort(a)) + " to " + esc(whenShort(b)) + ", which is the forecast time plus or minus " + esc(f.spread_h) + " hours. " +
        esc(B.spread_basis || "") + "</p>");
    }
    if (f.kp_range) {
      subs.push("<p>Forecast strength if it arrives: " + esc(kpText(f.kp_range)) + ". " + esc(kpNote(f.kp_range)) + " The model does not know the CME's magnetic field, so NASA gives the highest Kp " +
        "for three assumed directions of that field" + (kpAngles(f.kp_range) ? ": " + esc(kpAngles(f.kp_range)) : "") + ". At 180° the field points due south, the direction that disturbs Earth's field most.</p>");
    }
    if (impactText(f.impact)) subs.push("<p>" + esc(impactText(f.impact)) + "</p>");
    if (cmeLine(f)) subs.push("<p>" + cmeLine(f) + "</p>");
    var earlier = (f.earlier_runs || []).filter(function (r) { return r && ms(r.run_completed) !== null; });
    if (earlier.every(function (r) { return ms(r.predicted_arrival) === t; })) earlier = [];   // nothing changed: nothing to say
    subs.push('<p class="small">Model run ' + (f.link ? link(f.link, f.run || "in NASA's catalogue") : esc(f.run || "")) + (whenOf(f.run_completed) ? ", completed " + whenOf(f.run_completed) : "") +
      ", by the " + esc(f.by || "NASA Moon to Mars Space Weather Analysis Office") + "." +
      (earlier.length ? " " + (earlier.length === 1 ? "An earlier run" : earlier.length + " earlier runs") + " of the same CME gave " + earlier.map(function (r) {
        return ms(r.predicted_arrival) === null ? "no arrival at Earth" : esc(whenShort(ms(r.predicted_arrival)));
      }).join("; ") + "." : "") + "</p>");
    return '<div class="swx-fact wide"><dt>Forecast, NASA research model. Not an observation.</dt><dd><p class="v">Forecast arrival at Earth: ' +
      (t === null ? "none in the newest run" : esc(when(t))) + "</p>" + subs.join("") + "</dd></div>";
  }

  // ---------- earlier forecasts: the record when the site has it, else the last 30 days from the current file
  function pastRows(B, now) {
    var rows = [], seen = {};
    function add(f, fc, obs, status) {
      if (!f || seen[f.id]) return;
      seen[f.id] = 1;
      rows.push({ id: f.id, fc: fc || {}, first: f.first_forecast || null, obs: obs || null, status: status });
    }
    function statusOf(f, fc) {
      var late = ms((fc || {}).latest);
      if (f.observed) return "arrival observed";
      return f.status === "open" ? (late !== null && now > late ? "window passed" : "open") : f.status;
    }
    ((R && R.forecasts) || []).forEach(function (e) { var s = statusOf(e, e.forecast); if (s !== "open") add(e, e.forecast, e.observed, s); });
    (B.closed || []).concat(B.open || []).forEach(function (f) { var s = statusOf(f, f); if (s !== "open") add(f, f, f.observed, s); });
    rows.sort(function (x, y) { return (ms((y.first || y.fc).predicted_arrival || y.fc.predicted_arrival) || 0) - (ms((x.first || x.fc).predicted_arrival || x.fc.predicted_arrival) || 0); });
    return rows;
  }
  function pastTable(rows) {
    var body = rows.map(function (r) {
      var t = ms(r.fc.predicted_arrival), ft = ms((r.first || {}).predicted_arrival), fcCell, obsCell, diff = "", kp = kpText(r.fc.kp_range).replace(/^Kp /, "");
      if (t !== null) {
        fcCell = esc(when(t)) + (r.fc.spread_h ? '<br><span class="when">plus or minus ' + esc(r.fc.spread_h) + " hours</span>" : "") +
          (ft !== null && ft !== t ? '<br><span class="when">first run: ' + esc(whenShort(ft)) + "</span>" : "");
      } else {
        fcCell = (ft !== null ? esc(when(ft)) + '<br><span class="when">from an earlier run; the newest run gives no arrival at Earth</span>' : "No arrival at Earth in the newest run");
      }
      if (r.obs && ms(r.obs.arrival) !== null) {
        diff = difference(t !== null ? r.obs.observed_minus_forecast_h : r.obs.observed_minus_first_forecast_h);
        obsCell = "Shock observed " + (r.obs.link ? '<a href="' + esc(r.obs.link) + '">' + esc(when(ms(r.obs.arrival))) + "</a>" : esc(when(ms(r.obs.arrival)))) +
          (diff ? '<br><span class="when">' + esc(diff) + "</span>" : "");
      } else if (/^run names no CME/.test(r.status || "")) {
        obsCell = "Not matched: the run record names no CME, so no shock record can be linked to it";
      } else if (r.status === "window passed") {
        obsCell = "No arrival listed when Noisefloor last read NASA's catalogue";
      } else {
        obsCell = "No arrival listed";
      }
      return "<tr><td>" + fcCell + "</td><td>" + (esc(kp) || "–") + "</td><td>" + obsCell + "</td></tr>";
    }).join("");
    return '<div class="tw swx-tw"><table data-tic-fold id="swx-cme-past"><thead><tr><th scope="col">Forecast arrival (NASA research model)</th><th scope="col">Forecast Kp</th>' +
      '<th scope="col">Observed at Earth (NASA\'s catalogue)</th></tr></thead><tbody>' + body + "</tbody></table></div>";
  }

  function noaaRun(n) {
    if (!n) return "<p>NOAA's model run was not read at the last update of this page.</p>";
    var a = ms(n.run_from), b = ms(n.run_to), h = "<p>NOAA's Space Weather Prediction Center runs a model of the same family, WSA-Enlil, for its own forecasters. " +
      (a !== null && b !== null ? "Its newest run file covers " + esc(dayShort(new Date(a))) + " to " + esc(dayShort(new Date(b))) + " " + new Date(b).getUTCFullYear() + ". " : "");
    if (n.cme_in_run && ms(n.cme_tracer_first_at_earth) !== null) {
      h += "The file carries the model's CME marker, first above zero at Earth at " + esc(when(ms(n.cme_tracer_first_at_earth))) + ". Noisefloor has not yet checked that reading of the marker against a known CME, so treat this time as unverified.";
    } else if (n.cme_in_run) {
      h += "The file carries the model's CME marker, but not above zero at Earth from now on. Noisefloor has not yet checked that reading of the marker against a known CME, so treat it as unverified.";
    } else {
      h += "The file carries no value for the model's CME marker. Noisefloor has not yet seen a run file with a CME in it, so this is not a statement that NOAA's run holds no CME.";
    }
    h += "</p>";
    var days = (n.daily || []).filter(function (d) { return d && d.speed_max_km_s !== null && d.speed_max_km_s !== undefined; });
    if (days.length) {
      h += '<p class="small">Modelled solar wind speed at Earth in that run, highest by UTC day (model output, not a measurement): ' + days.map(function (d) {
        var t = ms(d.day + "T00:00:00Z");
        return (t === null ? esc(d.day) : esc(dayShort(new Date(t)))) + " " + esc(Math.round(d.speed_max_km_s)) + " km/s";
      }).join("; ") + ".</p>";
    }
    h += '<p class="small">The run is a tool behind NOAA\'s forecast, not the forecast itself. NOAA\'s official forecast is its watches and its 3-day forecast: see ' +
      '<a href="#notices">Alerts and advisories</a> and <a href="#geomagnetic">Geomagnetic activity</a> on this page. ' + link("https://www.swpc.noaa.gov/products/wsa-enlil-solar-wind-prediction", "NOAA's page for the model") + ".</p>";
    return h;
  }

  function render() {
    var h, B = F && F.cme_forecasts;
    if (!B) {
      h = "<p>" + (F ? "Noisefloor's file has no CME forecast part at this update" : "Noisefloor's file could not be loaded") + ", so no forecast is listed here. This is not a statement that none exists. " +
        link(DONKI, "NASA's catalogue (DONKI)") + " shows its own.</p>";
    } else {
      var now = Date.now(), gen = ms(F.generated), fresh = gen !== null && now - gen <= (F.valid_for_s || 10800) * 1000, read = ms(B.read);
      var open = (B.open || []).filter(function (f) { var late = ms(f.latest); return !f.observed && (late === null || now <= late); });
      h = "<h3>Forecasts open now</h3>";
      if (read === null) {
        h += "<p>NASA's catalogue was not read at the last update of this page, so the page can't say whether a CME arrival is forecast. " + link(DONKI, "NASA's catalogue (DONKI)") + " shows its own.</p>";
      } else {
        if (!fresh) h += "<p>Noisefloor last read NASA's catalogue at " + esc(when(read)) + ". A newer model run may exist; " + link(DONKI, "NASA's catalogue (DONKI)") + " shows its own.</p>";
        if (open.length) {
          h += '<dl class="swx-now">' + open.map(function (f) { return openCard(f, B); }).join("") + "</dl>";
        } else {
          h += "<p>No forecast of a CME arrival at Earth is open in NASA's catalogue" + (fresh ? ", read at " + esc(when(read)) : " as last read") +
            ". That is a statement about one model's runs, not a forecast of quiet conditions.</p>";
        }
        if (B.state) h += '<p class="small">' + esc(B.state) + ".</p>";
        h += '<p class="small">' + esc(B.research_note || "") + "</p>";
      }
      var rows = pastRows(B, now);
      h += "<h3>Earlier forecasts, beside what was observed</h3>";
      if (rows.length) {
        var from = ms(R && R.kept_from);
        h += '<p class="swx-what">' + (R && from !== null ? "Every forecast Noisefloor has read since " + esc(dayShort(new Date(from)) + " " + new Date(from).getUTCFullYear()) +
          ", with those NASA's catalogue held from the 30 days before" : "Forecasts of the last " + esc(B.window_days || 30) + " days") +
          ", newest first. The forecast is the model's. The observed shock is the record NASA's analysts enter from solar wind measurements, often a day or more after the event.</p>" + pastTable(rows);
      } else {
        h += "<p>No earlier forecast is held yet.</p>";
      }
      h += "<p>" + esc(B.reading || "") + "</p>";
      var src = B.reading_source;
      if (src) h += '<p class="small">' + esc(src.paper || "") + ". " + esc(src.note || "") + " " + (src.read_from ? link(src.read_from, "The preprint") + "." : "") + "</p>";
      h += '<p class="small">This table is a list, not a score: Noisefloor computes no hit rate or average error for NASA\'s forecasts. ' +
        (R ? link("/data/swx/cme-forecasts.json", "The kept record") + " holds every run of each forecast. " : "") + '<a href="/methods#cme-forecasts">How this part is produced</a>.</p>';
      h += "<h3>NOAA's model run</h3>" + noaaRun(B.noaa_model_run);
      h += '<p class="small">Other forecasts: research teams post theirs on the ' + link(BOARD, "CME Scoreboard") + " of NASA's Community Coordinated Modeling Center. Noisefloor shows none of them here.</p>";
      var cr = ((F.sources || []).filter(function (s) { return s && s.id === "donki-enlil"; })[0] || {}).credit;
      if (cr) h += '<p class="small">' + esc(cr) + "</p>";
    }
    if (h !== drawn) { drawn = h; box.innerHTML = h; if (window.TicFold && window.TicFold.scan) window.TicFold.scan(box); }
  }

  function get(u) { return fetch(u, { cache: "no-cache" }).then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; }); }
  function load() {
    Promise.all([get("/data/swx/current.json"), get("/data/swx/cme-forecasts.json")]).then(function (d) { F = d[0]; R = d[1]; render(); });
  }
  load();
  setInterval(load, 15 * 60 * 1000);
  if (window.TicTime && window.TicTime.onChange) window.TicTime.onChange(function () { drawn = null; render(); });
})();
