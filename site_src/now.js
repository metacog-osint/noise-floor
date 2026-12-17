/* Now (provisional): renders /data/nowcast/latest.json, written by tools/nowcast.py. */
(function () {
  "use strict";
  var T = function () { return window.TicTime; };
  function when(iso) { return T() ? T().format(iso, { date: false }) : iso.slice(11, 16) + " UTC"; }
  function cell(text, cls) { var td = document.createElement("td"); td.textContent = text; if (cls) td.className = cls; return td; }
  function fmt(v) { return v === null || v === undefined ? "–" : v + "%"; }
  function draw(nc) {
    var w = nc.window || {};
    document.getElementById("now-label").textContent = nc.label;
    var meta = "Snapshots " + w.label + (w.start ? " (" + when(w.start) + " to " + when(w.end) + ")" : "") +
      "; usual level for " + String(w.usual_hour_utc).padStart(2, "0") + ":00 UTC from " + nc.usual_days.count +
      " published days. " + nc.counts.with_share + " of " + nc.counts.regions + " areas had 10 or more aircraft.";
    document.getElementById("now-meta").textContent = meta;
    var tb = document.querySelector("#now-table tbody");
    tb.textContent = "";
    nc.regions.filter(function (r) { return r.share_pct !== null; }).forEach(function (r) {
      var tr = document.createElement("tr");
      var name = cell(r.label || r.region);
      name.title = r.lat + ", " + r.lon;
      tr.appendChild(name);
      tr.appendChild(cell(r.aircraft, "num"));
      tr.appendChild(cell(r.severe, "num"));
      tr.appendChild(cell(fmt(r.share_pct), "num"));
      tr.appendChild(cell(fmt(r.usual_pct), "num"));
      tr.appendChild(cell(r.level ? r.level + " its usual level" : "–"));
      tb.appendChild(tr);
    });
    document.getElementById("now-table").hidden = false;
  }
  var last = null;
  function start() {
    fetch("/data/nowcast/latest.json", { cache: "no-cache" })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function (nc) { last = nc; draw(nc); })
      .catch(function () { document.getElementById("now-label").textContent = "No provisional reading is available; the daily files are on the Today page."; });
    if (T() && T().onChange) T().onChange(function () { if (last) draw(last); });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
})();
