/* blind-spots.js: the Validation page's "Blind spots" table, from /data/blind-spots/index.json (contract
   nf-blind-spots/1, written at each update by tools/blind_spots.py). Fills #blind-spots-summary, #blind-spots-table and
   #blind-spots-none; leaves the page's own text in place when the file can't be read. No dependencies. */
(function () {
  "use strict";
  var MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  function day(d) {
    if (!d) return "";
    var p = d.split("-");
    return (+p[2]) + " " + MON[+p[1] - 1] + " " + p[0];
  }
  function num(n) { return (n || 0).toLocaleString("en-GB"); }
  function el(tag, text, cls) {
    var e = document.createElement(tag);
    if (text != null) e.textContent = text;
    if (cls) e.className = cls;
    return e;
  }
  function place(r) {
    return r.name || ("region " + r.h3_2 + " (" + r.lat + ", " + r.lon + ")");
  }
  function sensors(r) {
    if (r.no_noisefloor_sensor) return el("span", "No Noisefloor sensor", "chip st-partial");
    var t = r.sensors.map(function (s) { return s.text; }).join("; ");
    return el("span", t.charAt(0).toUpperCase() + t.slice(1));
  }
  function rows(tbody, list) {
    list.forEach(function (r) {
      var tr = document.createElement("tr");
      var a = el("td", String(r.rank));
      var b = el("td", place(r));
      b.title = r.h3_2 + " (" + r.lat + ", " + r.lon + ")";
      var c = el("td", num(r.blind_days) + " (" + num(r.not_covered_days) + " with almost no aircraft heard)");
      var d = el("td", num(r.recent_days));
      var e = el("td", day(r.last_day));
      var f = document.createElement("td");
      f.appendChild(sensors(r));
      [a, b, c, d, e, f].forEach(function (x) { tr.appendChild(x); });
      tbody.appendChild(tr);
    });
  }
  function fill(doc) {
    var t = doc.totals || {};
    var s = document.getElementById("blind-spots-summary");
    if (s) {
      s.textContent = "From " + day(doc.first_day) + " to " + day(doc.last_day) + " (" + num(doc.days) + " days): " +
        num(t.blind_region_days) + " region-days in " + num(t.regions) + " regions where GPSJam showed GPS interference " +
        "at jamming scale and Noisefloor's aircraft data was too thin to score it. In " + num(t.regions_no_sensor) +
        " of those regions (" + num(t.blind_region_days_no_sensor) + " region-days) no other Noisefloor measurement " +
        "covers the place either.";
    }
    var tb = document.querySelector("#blind-spots-table tbody");
    if (tb) { tb.textContent = ""; rows(tb, doc.top || []); }
    var nb = document.querySelector("#blind-spots-none tbody");
    if (nb) { nb.textContent = ""; rows(nb, doc.no_sensor_top || []); }
  }
  function go() {
    if (!document.getElementById("blind-spots-table")) return;
    fetch("/data/blind-spots/index.json", { cache: "no-cache" })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(fill)
      .catch(function () {
        var s = document.getElementById("blind-spots-summary");
        if (s) s.textContent = "The list could not be loaded just now. The file is at /data/blind-spots/index.json.";
      });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", go);
  else go();
})();
