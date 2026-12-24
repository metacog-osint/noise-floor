/* blind-spots.js: the Map page's list of places Noisefloor can't score, from /data/blind-spots/index.json (contract
   nf-blind-spots/1, written at each update by tools/blind_spots.py). Fills #blind-spots-summary, #blind-spots-table and
   #blind-spots-none; leaves the page's own text in place when the file can't be read. A link to a section
   of the page (#blind-spots, #events) opens its row (site.js) and stays on it while the page above fills in. No dependencies. */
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
    if (r.no_noisefloor_sensor) return el("span", "None", "chip st-partial");
    var t = r.sensors.map(function (s) { return s.text; }).join("; ");
    return el("span", t.charAt(0).toUpperCase() + t.slice(1));
  }
  function cell(label, text) {                           // the label shows on a phone, where each row is a block
    var e = el("td", text);
    e.setAttribute("data-label", label);
    return e;
  }
  function rows(tbody, list, withSensors) {
    list.forEach(function (r) {
      var tr = document.createElement("tr");
      var a = el("td", r.rank + ". " + place(r));
      a.title = r.h3_2 + " (" + r.lat + ", " + r.lon + ")";
      var cells = [a, cell("Blind days", num(r.blind_days)),
        cell("With almost no aircraft", num(r.not_covered_days)),
        cell("In the last 90 days", num(r.recent_days)), cell("Latest blind day", day(r.last_day))];
      if (withSensors) {
        var f = cell("Other measurements");
        f.appendChild(sensors(r));
        cells.push(f);
      }
      cells.forEach(function (x) { tr.appendChild(x); });
      tbody.appendChild(tr);
    });
  }
  // the first ten rows, then a button for the rest; a row can be tall, so the rows are counted and not the height
  var FIRST = 10;
  function firstRows(tbody) {
    var rest = [].slice.call(tbody.rows, FIRST), box = tbody.closest(".tw");
    if (!rest.length || !box) return;
    var b = el("button", "Show all " + tbody.rows.length + " places", "linkish");
    b.type = "button";
    rest.forEach(function (tr) { tr.hidden = true; });
    b.addEventListener("click", function () {
      var first = rest[0].cells[0];
      rest.forEach(function (tr) { tr.hidden = false; });
      b.parentNode.remove();
      first.setAttribute("tabindex", "-1");
      first.focus({ preventScroll: true });
    });
    var p = el("p", null, "small");
    p.appendChild(b);
    box.parentNode.insertBefore(p, box.nextSibling);
  }
  function fill(doc) {
    var t = doc.totals || {};
    var s = document.getElementById("blind-spots-summary");
    if (s) {
      s.textContent = "From " + day(doc.first_day) + " to " + day(doc.last_day) + ", GPSJam's map showed GPS interference " +
        "at jamming scale in " + num(t.regions) + " regions on days when Noisefloor heard too few aircraft to score them. " +
        "That makes " + num(t.blind_region_days) + " blind days in all. No other Noisefloor measurement covers " +
        num(t.regions_no_sensor) + " of those regions.";
    }
    var tb = document.querySelector("#blind-spots-table tbody");
    if (tb) { tb.textContent = ""; rows(tb, doc.top || [], true); firstRows(tb); }
    var nb = document.querySelector("#blind-spots-none tbody");
    if (nb) { nb.textContent = ""; rows(nb, doc.no_sensor_top || [], false); firstRows(nb); }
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
  // Lists above the row fill in after the page opens and push it down, and the map soon replaces the address. A reader who
  // came for this row is kept on it for ten seconds, or until they scroll, press a key or click.
  function hold() {
    var row = /^#[a-z][a-z-]*$/.test(location.hash) ? document.getElementById(location.hash.slice(1)) : null;   // any section of the page
    if (!row || !window.ResizeObserver) return;
    var acts = ["wheel", "touchstart", "keydown", "mousedown"], timer = 0;
    var seen = new ResizeObserver(function () { row.scrollIntoView({ block: "start" }); });
    function stop() {
      clearTimeout(timer);
      seen.disconnect();
      acts.forEach(function (k) { window.removeEventListener(k, stop); });
    }
    acts.forEach(function (k) { window.addEventListener(k, stop, { passive: true }); });
    timer = setTimeout(stop, 10000);
    seen.observe(document.body);
  }
  hold();
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", go);
  else go();
})();
