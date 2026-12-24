/* balloons.js: the weather balloon page's "latest day" table, from /data/sonde/reading.json (tools/sonde_site.py).
   Each site on the newest day beside its own earlier days on file: sites that lost GPS or were spoofed first, the rest
   in a closed list. A site not heard has no reading: never "clean". */
(function () {
  "use strict";
  var MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function day(d) { var p = String(d).split("-"); return +p[2] + " " + MONTHS[+p[1] - 1] + " " + p[0]; }
  function when(iso) {
    return window.TicTime && TicTime.format ? TicTime.format(iso, { date: true, seconds: false }) : iso.slice(11, 16) + " UTC";
  }
  function n(k, one, many) { return k + " " + (k === 1 ? one : many); }
  function words(k) { return k === 0 ? "none" : String(k); }

  function today(t) {
    if (!t.flights) return '<span class="sonde-none">Not heard</span>';
    var out = [];
    if (t.jammed) {
      out.push("<strong>Lost GPS</strong> on " + t.jammed + " of " + t.flights +
               (t.onset_km != null ? ", from " + t.onset_km + " km up" : ""));
    }
    var seen = {}, order = [];       // one line for each place and distance, however many points the track settled on
    (t.spoof || []).forEach(function (p) {
      var s = "<strong>Spoofed</strong>: shown " + esc(p.where || "far from its track");
      if (p.km_from_last_fix != null) s += ", " + Math.round(p.km_from_last_fix) + " km from its last good fix";
      if (p.on_aircraft_cluster) {
        s += "; aircraft were sent to the same place";
        if (p.lead_min != null && p.lead_min > 0) s += " (the balloon " + p.lead_min + " min before the first aircraft)";
      }
      if (!seen[s]) { seen[s] = []; order.push(s); }
      seen[s].push(p.lat + ", " + p.lon);
    });
    order.forEach(function (s) {
      out.push('<span title="' + esc(seen[s].join("; ")) + '">' + s + (seen[s].length > 1 ? " (" + seen[s].length + " points)" : "") + "</span>");
    });
    if (t.spoofed && !(t.spoof || []).length) out.push("<strong>Spoofed</strong> on " + t.spoofed + " of " + t.flights);
    if (!out.length) out.push(t.unusable && t.unusable === t.flights ? "Heard, but no flight was usable" : "Clean" + (t.unusable ? " (" + t.unusable + " unusable)" : ""));
    return out.join("<br>");
  }

  function usual(u) {
    if (!u.days) return '<span class="small">No earlier days on file yet</span>';
    if (!u.heard) return "Not heard on any of " + n(u.days, "earlier day", "earlier days");
    return "Lost GPS or spoofed on " + words(u.lost_or_spoofed) + " of " + n(u.heard, "day", "days") + " heard" +
           (u.spoofed ? " (spoofed on " + u.spoofed + ")" : "") +
           (u.heard < u.days ? '<br><span class="small">' + u.days + " days on file</span>" : "");
  }

  function render(el, d) {
    var c = d.counts || {};
    var all = d.problems || [], clusters = all.filter(function (x) { return /^ADS-B spoofing clusters /.test(x); }).length;
    var head = "<p><strong>" + day(d.day) + "</strong>, " +
      (d.partial ? "so far (flights landed by " + esc(when(d.through)) + "; the whole day replaces this tomorrow)" : "whole UTC day") +
      ": " + n(c.flights || 0, "flight", "flights") + " heard from " + (c.sites_heard || 0) + " of " + (c.sites || 0) +
      " launch sites. " + (c.jammed ? n(c.jammed, "flight", "flights") + " lost GPS while climbing" : "None lost GPS") +
      "; " + (c.spoofed ? n(c.spoofed, "flight was", "flights were") + " spoofed" +
              (c.spoof_points && (c.on_aircraft_cluster || !clusters) ? " (" + c.on_aircraft_cluster + " of " + n(c.spoof_points, "place", "places") +
                                " shown also had aircraft sent there)" : "") : "none were spoofed") + ".</p>";
    function hit(s) { return s.today.flights && (s.today.spoofed || s.today.jammed); }
    function table(list, areas) {
      var rows = "", area = null;
      list.forEach(function (s) {
        if (areas && s.area !== area) {
          area = s.area;
          rows += '<tr class="sonde-area"><th colspan="4" scope="rowgroup">' +
                  esc(area === "Control" ? "Controls, far from known interference" : area) + "</th></tr>";
        }
        var cls = !s.today.flights ? "sonde-unheard" : hit(s) ? "sonde-hit" : "";
        rows += '<tr class="' + cls + '"><td>' + esc(s.name) + (s.country ? ' <span class="small">' + esc(s.country) + "</span>" : "") +
                "</td><td>" + s.today.flights + "</td><td>" + today(s.today) + "</td><td>" + usual(s.usual) + "</td></tr>";
      });
      return '<div class="tw"><table class="sonde-table"><thead><tr><th scope="col">Launch site</th><th scope="col">Flights</th>' +
        '<th scope="col">On ' + esc(day(d.day)) + '</th><th scope="col">Its earlier days on file (up to 30)</th></tr></thead><tbody>' +
        rows + "</tbody></table></div>";
    }
    var hits = (d.sites || []).filter(hit), rest = (d.sites || []).filter(function (s) { return !hit(s); });
    var probs = (clusters ? "The comparison with aircraft for this day was not ready when this table was made. " : "") +
      (all.length > clusters ? "Some flights or launch sites could not be read for this day. " : "");
    if (probs) probs = '<p class="small">' + probs.trim() + "</p>";     // the raw text stays in the JSON
    el.innerHTML = head + (hits.length ? table(hits, false) : "") +
      (rest.length ? '<details class="sonde-rest"><summary>' + (hits.length ? "The other " : "All ") + rest.length +
        " launch sites: clean, or no usable reading</summary>" + table(rest, true) + "</details>" : "") + probs +
      '<p class="small">Heights are from the balloon\'s own pressure where it has a sensor, else from GPS. "Not heard" means ' +
      "no volunteer receiver picked the balloon up: no reading, not a clean one. Made " + esc(when(d.made)) + ". " +
      esc(d.credit) + '. <a href="/data/sonde/reading.json">This table as JSON</a>.</p>';
  }

  function start() {
    var el = document.getElementById("sonde-today");
    if (!el) return;
    fetch("/data/sonde/reading.json", { cache: "no-cache" })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function (d) { render(el, d); })
      .catch(function () {
        el.innerHTML = '<p class="small">The latest day could not be loaded. The day files are in the sonde-data ' +
          '<a href="https://github.com/metacog-osint/noise-floor/releases/tag/sonde-data">release</a>.</p>';
      });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
})();
