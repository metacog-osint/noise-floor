/* Noisefloor map: the layer panel. One registry entry per layer (its checkbox, the question it answers, one plain
   line, and the data index it is drawn from), so a new layer is one entry here plus its drawing code in map.js.
   This file arranges the panel's checkboxes into groups by question, adds a search box, views (sets of layers), a
   Reset, and a line under each layer saying which day its data is from when that is not the day shown. It works the
   map only through the checkboxes and the Measure radios (setting them and firing "change"), so map.js keeps its own
   wiring. Checkboxes in the panel that the registry doesn't name land in "More layers", so nothing is ever dropped. */
(function (root) {
  "use strict";
  var GROUPS = [
    { id: "stand", title: "What stands out", q: "Where was something unusual on this day?" },
    { id: "spoof", title: "Spoofing", q: "Where were receivers told a false position?" },
    { id: "witness", title: "Other GPS witnesses", q: "Did other receivers lose GPS too?" },
    { id: "swx", title: "Space weather", q: "Was the upper atmosphere disturbing GPS signals?" },
    { id: "orbit", title: "Radio noise seen from orbit", q: "What did satellites pick up in the radio bands?" },
    { id: "notices", title: "Notices and context", q: "What did authorities announce?" },
    { id: "base", title: "Base map", q: "Background for reading the map." },
    { id: "more", title: "More layers", q: "Layers not yet sorted into a group." }
  ];
  // kind: the /data/<kind>/index.json the layer is drawn from (map.js layerFor): its day is checked against the day shown.
  // hour: true for a layer that follows the map's hour; "file" for one that follows it on days with an hour file (map.js
  // says which, through keyRows' follows); with an hour chosen, the key marks every other layer "whole day".
  var LAYERS = [
    { box: "lyr-hot", group: "stand", kind: "hotspots", hour: "file", line: "Numbered places that moved furthest from their own usual level, with the reasons in words. Ranked measurements, not a warning.", keys: "notable top places today ranking new rising" },
    { box: "lyr-events", group: "stand", line: "Areas and hours where severe GPS error rose well above that area's own recent level. Dashed circles are announced US GPS tests.", keys: "anomaly burst events test faa" },
    { box: "lyr-standing", group: "stand", line: "Dashed outlines: areas with GPS interference day after day, where a 30-day median of 10% or more of aircraft had severe GPS error.",
      link: { href: "/methods#standing", text: "How areas are listed" }, keys: "standing persistent every day chronic long-running" },
    { box: "lyr-spoof", group: "spoof", kind: "spoof", line: "Crosses where aircraft receivers were told a false position. Not transmitter sites.", keys: "false position targets" },
    { box: "lyr-sps", group: "spoof", kind: "spoof", line: "Share of aircraft time spent being spoofed, by area about 300 km across, counted where the aircraft really were.", keys: "share regions" },
    { box: "lyr-sps7", group: "spoof", line: "Add up the last 7 days, which steadies areas with little traffic.", keys: "week pool" },
    { box: "lyr-sd", group: "witness", kind: "sonde", line: "Weather balloons whose own GPS failed or was spoofed while they climbed.", keys: "radiosonde balloon sondehub" },
    { box: "lyr-sx", group: "witness", line: "Upper-air stations, larger where interference is near and aircraft see little. Hollow: no volunteer receiver hears them yet, so one would be needed.",
      link: { href: "/balloons#sites", text: "How sites are scored" }, keys: "radiosonde balloon launch sites stations receiver igra sondehub" },
    { box: "lyr-ls", group: "swx", kind: "limbs4", line: "How strongly GPS signals flickered in the upper atmosphere, measured edge-on by COSMIC-2 satellites (about 45°S to 45°N).", keys: "limb s4 scintillation cosmic-2 ionosphere" },
    { box: "lyr-rt", group: "swx", kind: "roti", hour: true, line: "How fast the upper atmosphere's electron content changed above fixed GPS stations.", keys: "roti tec igs stations ionosphere" },
    { box: "lyr-rn", group: "swx", line: "How fast the upper atmosphere's electron content changed in one recent minute. A measurement, always the newest whatever day is shown.", keys: "roti tec 1 hz dlr impc ionosphere now" },
    { box: "lyr-sn", group: "swx", line: "ESA's model of signal flicker by sector. A model output, not a measurement; newest day only.", keys: "s4 nowcast esa model" },
    { box: "lyr-ia", group: "swx", hour: true, line: "Areas named in space weather advisories for aviation.", keys: "icao advisory" },
    { box: "lyr-dn", group: "swx", hour: true, line: "Where it was night. Background for the space weather layers.", keys: "terminator day night sun" },
    { box: "lyr-cyg", group: "orbit", kind: "cygnss", line: "Raised radio noise in the GPS band, heard by NASA's CYGNSS satellites (about 38°N to 38°S). Runs about six days behind.", keys: "cygnss noise floor" },
    { box: "lyr-c2", group: "orbit", kind: "cosmic2", line: "Regions where the COSMIC-2 satellites' own GPS receivers flagged interference. It shows the usual places better than it shows this day.", keys: "cosmic-2 receivers rfi" },
    { box: "lyr-s6", group: "orbit", kind: "s6", line: "Regions where the Sentinel-6 satellite's GPS receiver lost signal strength. It shows the usual places better than it shows this day.", keys: "sentinel-6 receiver" },
    { box: "lyr-swm", group: "orbit", kind: "swarm", line: "Areas where the GPS signals on ESA's three Swarm satellites were weaker than usual, averaged over 8 days. Hatched areas can't be judged. Regions, not sites.", keys: "swarm esa receiver noise l2" },
    { box: "lyr-smap", group: "orbit", kind: "smap", line: "Ground radars and other emitters in the band next to GPS, picked up by NASA's SMAP satellite.", keys: "smap l-band radar emitters" },
    { box: "lyr-nis", group: "orbit", kind: "nisar", line: "Places where NISAR radar keeps hearing an L-band emitter. Leads, not attribution.", keys: "nisar l-band emitters sites" },
    { box: "lyr-s1", group: "orbit", kind: "s1", line: "Areas where Sentinel-1 radar flagged interference in its own band (C-band radar, not GPS).", keys: "sentinel-1 c-band radar" },
    { box: "lyr-radar", group: "orbit", line: "Sentinel-1 radar pictures of the day under the map, from close zoom.", keys: "radar imagery sentinel-1 picture" },
    { box: "lyr-notams", group: "notices", line: "Circles from notices to airmen (NOTAMs) that warn of GPS interference or tests.", keys: "notam notices airmen" },
    { box: "lyr-areas", group: "notices", line: "Outlines of the named areas tracked on the Trends page.", keys: "monitored areas trends named" },
    { box: "lyr-borders", group: "base", line: "", keys: "countries" },
    { box: "lyr-places", group: "base", line: "", keys: "names cities labels" },
    { box: "lyr-thin", group: "base", line: "Grey hatching where few aircraft were heard, so the map can look quieter than it was.", keys: "coverage hatching" },
    { box: "lyr-imagery", group: "base", line: "Esri satellite pictures under the map.", keys: "satellite imagery esri photo" }
  ];
  var BASE = LAYERS.filter(function (l) { return l.group === "base"; }).map(function (l) { return l.box; });
  // Views set the measure and every layer outside the base map; the base map stays as the reader left it.
  var VIEWS = [
    { id: "start", label: "Start here", measure: "jam", on: ["lyr-hot", "lyr-events", "lyr-standing"] },
    { id: "gps", label: "GPS interference", measure: "jam", on: ["lyr-hot", "lyr-events", "lyr-standing", "lyr-notams", "lyr-sd"] },
    { id: "spoof", label: "Spoofing", measure: "spf", on: ["lyr-spoof", "lyr-sps"] },
    { id: "swx", label: "Space weather", measure: "acc", on: ["lyr-ls", "lyr-rt", "lyr-sn", "lyr-ia", "lyr-dn"] },
    { id: "orbit", label: "Seen from orbit", measure: "jam", on: ["lyr-cyg", "lyr-c2", "lyr-s6", "lyr-swm", "lyr-smap", "lyr-s1", "lyr-nis"] },
    { id: "none", label: "Cells only", measure: "jam", on: [] }
  ];
  var MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  function fmtDay(d) { return d ? +d.slice(8, 10) + " " + MON[+d.slice(5, 7) - 1] + " " + d.slice(0, 4) : ""; }
  function daysBetween(a, b) { return Math.round((Date.parse(b + "T00:00:00Z") - Date.parse(a + "T00:00:00Z")) / 86400000); }

  function layer(box) { for (var i = 0; i < LAYERS.length; i++) if (LAYERS[i].box === box) return LAYERS[i]; return null; }
  function view(id) { for (var i = 0; i < VIEWS.length; i++) if (VIEWS[i].id === id) return VIEWS[i]; return null; }

  // The registry's own checks (tests/test_map_layers.mjs): known groups, one entry per box, views name known layers.
  function problems() {
    var out = [], seen = {}, gids = GROUPS.map(function (g) { return g.id; });
    LAYERS.forEach(function (l) {
      if (seen[l.box]) out.push("twice: " + l.box);
      seen[l.box] = true;
      if (gids.indexOf(l.group) < 0) out.push("unknown group: " + l.box);
      if (l.group !== "base" && !l.line) out.push("no plain line: " + l.box);
    });
    VIEWS.forEach(function (v) { v.on.forEach(function (b) { if (!seen[b]) out.push("view " + v.id + " names " + b); }); });
    return out;
  }

  // What a view changes: [[box, on], ...] for the boxes whose state differs. `present` lists the boxes on the page.
  function plan(v, checked, present) {
    var out = [];
    present.forEach(function (b) {
      if (BASE.indexOf(b) >= 0) return;
      var want = v.on.indexOf(b) >= 0;
      if (!!checked[b] !== want) out.push([b, want]);
    });
    return out.sort(function (a, b) { return a[1] - b[1]; });   // turn off first, so a view never stacks on the last
  }
  // The view the current boxes and measure match, or null (shown as "Your own mix").
  function matchView(checked, measure, present) {
    for (var i = 0; i < VIEWS.length; i++) {
      var v = VIEWS[i];
      if (v.measure !== measure) continue;
      if (!plan(v, checked, present).length) return v.id;
    }
    return null;
  }
  function matches(l, label, q) {
    q = (q || "").trim().toLowerCase();
    if (!q) return true;
    var hay = ((label || "") + " " + (l ? l.line + " " + (l.keys || "") : "")).toLowerCase();
    return q.split(/\s+/).every(function (w) { return hay.indexOf(w) >= 0; });
  }
  // The line under a layer about its data's day: "" when it is the day shown.
  function freshText(kind, day, pick, known) {
    if (!known || !day) return "";
    if (!pick) return "No data for this day or the days just before.";
    if (pick === day) return "";
    if (kind === "nisar") return "Sites found up to " + fmtDay(pick) + ".";
    var n = daysBetween(pick, day);
    return n > 0 ? "Newest data: " + fmtDay(pick) + ", " + n + " day" + (n === 1 ? "" : "s") + " before the day shown."
                 : "Data from " + fmtDay(pick) + ".";
  }

  // ---------- the page
  function build(doc) {
    var body = doc.getElementById("mp-body");
    if (!body || body.getAttribute("data-built")) return;
    body.setAttribute("data-built", "1");
    var measure = body.querySelector("fieldset.mp-group");
    // views and reset
    var vrow = doc.createElement("div"); vrow.className = "mp-views";
    var vl = doc.createElement("label"), vs = doc.createElement("select");
    vl.className = "mp-view-l"; vl.appendChild(doc.createTextNode("View "));
    vs.id = "mp-view"; vs.setAttribute("aria-label", "View: a set of layers");
    VIEWS.forEach(function (v) { var o = doc.createElement("option"); o.value = v.id; o.textContent = v.label; vs.appendChild(o); });
    var own = doc.createElement("option"); own.value = ""; own.textContent = "Your own mix"; own.disabled = true; vs.appendChild(own);
    vl.appendChild(vs); vrow.appendChild(vl);
    var rs = doc.createElement("button"); rs.type = "button"; rs.className = "linkish"; rs.id = "mp-reset"; rs.textContent = "Reset";
    rs.title = "Back to the starting view of the day shown, the whole world, and the default base map";
    vrow.appendChild(rs);
    // search
    var sw = doc.createElement("label"); sw.className = "mp-find";
    var si = doc.createElement("input"); si.type = "search"; si.id = "mp-find"; si.placeholder = "Find a layer"; si.setAttribute("aria-label", "Find a layer");
    si.autocomplete = "off"; sw.appendChild(si);
    var none = doc.createElement("p"); none.className = "small mut"; none.id = "mp-find-none"; none.hidden = true; none.textContent = "No layer matches.";
    // groups
    var folds = {}, holder = doc.createElement("div");
    holder.className = "mp-groups";
    body.insertBefore(holder, measure ? measure.nextSibling : body.firstChild);
    GROUPS.forEach(function (g) {
      var d = doc.createElement("details"); d.className = "mp-fold"; d.setAttribute("data-group", g.id);
      var s = doc.createElement("summary"); s.appendChild(doc.createTextNode(g.title + " "));
      var n = doc.createElement("span"); n.className = "mp-n"; s.appendChild(n);
      var q = doc.createElement("small"); q.className = "mp-q"; q.textContent = g.q; s.appendChild(q);
      d.appendChild(s); folds[g.id] = d;
    });
    function place(lab, l) {
      var box = lab.querySelector('input[type="checkbox"]');
      if (l && l.line && !lab.querySelector(".lyr-line")) {
        var ln = doc.createElement("span"); ln.className = "lyr-line"; ln.textContent = l.line;
        if (l.link) { var a = doc.createElement("a"); a.href = l.link.href; a.textContent = l.link.text; ln.appendChild(doc.createTextNode(" ")); ln.appendChild(a); }
        lab.appendChild(ln);
      }
      if (l && l.kind) { var fr = doc.createElement("span"); fr.className = "lyr-fresh"; fr.setAttribute("data-kind", l.kind); fr.hidden = true; lab.appendChild(fr); }
      lab.classList.add("lyr-row");
      if (box && box.id === "lyr-sps7") lab.classList.add("mp-sub");
      folds[l ? l.group : "more"].appendChild(lab);
    }
    LAYERS.forEach(function (l) {
      var box = doc.getElementById(l.box), lab = box && box.closest("label");
      if (lab) place(lab, l);
    });
    body.querySelectorAll('details.mp-fold:not([data-group]) input[type="checkbox"]').forEach(function (box) {
      var lab = box.closest("label"); if (lab) place(lab, null);
    });
    body.querySelectorAll("details.mp-fold:not([data-group])").forEach(function (d) { d.parentNode.removeChild(d); });
    body.insertBefore(vrow, body.firstChild);
    body.insertBefore(sw, vrow.nextSibling);
    GROUPS.forEach(function (g) {
      var d = folds[g.id];
      if (d.querySelectorAll("label").length) holder.appendChild(d);
    });
    holder.appendChild(none);
    function openFolds() {                                 // a group with something on is open; the first always is
      GROUPS.forEach(function (g, i) {
        var d = folds[g.id];
        d.open = i === 0 || !!d.querySelector('input[type="checkbox"]:checked');
      });
    }
    openFolds();

    function present() { return LAYERS.map(function (l) { return l.box; }).filter(function (b) { return !!doc.getElementById(b); }); }
    function checked() { var c = {}; present().forEach(function (b) { c[b] = doc.getElementById(b).checked; }); return c; }
    function measureNow() { var r = doc.querySelector('input[name="measure"]:checked'); return r ? r.value : "jam"; }
    function syncView() { var m = matchView(checked(), measureNow(), present()); vs.value = m || ""; }
    function fire(el) { el.dispatchEvent(new Event("change", { bubbles: true })); }
    function apply(v) {
      var r = doc.querySelector('input[name="measure"][value="' + v.measure + '"]');
      if (r && !r.checked) { r.checked = true; fire(r); }
      plan(v, checked(), present()).forEach(function (p) {
        var b = doc.getElementById(p[0]);
        if (b && !b.disabled && b.checked !== p[1]) { b.checked = p[1]; fire(b); }
      });
      openFolds(); syncView();
    }
    vs.addEventListener("change", function () { var v = view(vs.value); if (v) apply(v); });
    body.addEventListener("change", function (e) { if (e.target !== vs) setTimeout(syncView, 0); });
    rs.addEventListener("click", function () {
      try { localStorage.removeItem("nf-map-layers"); } catch (e) { /* nothing saved */ }
      var day = (doc.getElementById("map-day") || {}).value;
      location.replace(location.pathname + (day ? "#day=" + day : ""));
      location.reload();
    });
    si.addEventListener("input", function () {
      var q = si.value, any = false;
      GROUPS.forEach(function (g) {
        var d = folds[g.id], hit = 0;
        d.querySelectorAll("label.lyr-row").forEach(function (lab) {
          var box = lab.querySelector("input"), ok = matches(box && layer(box.id), lab.textContent, q);
          lab.classList.toggle("lyr-nomatch", !ok); if (ok) hit++;
        });
        d.hidden = !hit;
        if (q.trim()) d.open = hit > 0;
        if (hit) any = true;
      });
      none.hidden = any;
      if (!q.trim()) openFolds();
    });
    setTimeout(syncView, 0);
    api.sync = function () { openFolds(); syncView(); };   // map.js, once it has set the boxes from the link
  }

  // What the key adds to a layer's name with an hour chosen: "" for a layer that follows the hour. follows(l), when
  // given, says whether a layer follows it on the day shown (for hour: "file"); without it only hour: true does.
  function hourTag(l, byHour, follows) { return byHour && l && !(follows ? follows(l) : l.hour === true) ? " · whole day" : ""; }
  // The key's rows for the layers that are on (outside the base map): each layer's own swatch from the panel and its
  // name, in panel order. map.js adds them under the cell colours, so the key shows only what the map shows.
  function keyRows(doc, byHour, follows) {
    var out = [];
    LAYERS.forEach(function (l) {
      if (l.group === "base") return;
      var b = doc.getElementById(l.box), lab = b && b.closest("label");
      if (!b || !b.checked || !lab || lab.hidden) return;
      var keys = lab.querySelectorAll(".lyr-key");          // every swatch the label shows (filled and hollow, say)
      if (!keys.length) return;
      var sw = keys[0].cloneNode(true);
      if (keys.length > 1) { sw = doc.createElement("span"); sw.className = "lg-sw"; keys.forEach(function (k) { sw.appendChild(k.cloneNode(true)); }); }
      var name = "";
      lab.childNodes.forEach(function (n) { if (n.nodeType === 3) name += n.textContent; });
      out.push({ box: l.box, swatch: sw, name: name.replace(/\s+/g, " ").trim() + hourTag(l, byHour, follows) });
    });
    return out;
  }
  // map.js calls this after each day loads: pickFn(kind) is the day of the file it draws for that kind, or null.
  function fresh(pickFn, day, knownFn) {
    if (typeof document === "undefined") return;
    document.querySelectorAll(".lyr-fresh").forEach(function (el) {
      var k = el.getAttribute("data-kind"), t = freshText(k, day, pickFn(k), knownFn ? knownFn(k) : true);
      el.textContent = t; el.hidden = !t;
    });
  }

  var api = { GROUPS: GROUPS, LAYERS: LAYERS, VIEWS: VIEWS, problems: problems, plan: plan, matchView: matchView,
              matches: matches, freshText: freshText, hourTag: hourTag, layer: layer, view: view, build: build, fresh: fresh, keyRows: keyRows };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else {
    root.NFLayers = api;
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", function () { build(document); });
    else build(document);
  }
})(this);
