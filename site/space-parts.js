/* The Space weather page in parts (space.html).
 *
 * The page opens on the day's four blocks (#today: observed now, forecast, effects, alerts and advisories), which
 * space.js draws. Under them this script lists the page's sections, one row each: the section's name, a one-line
 * summary (its data-part-summary) and a link. The sections themselves stay out of the first view. A link to a
 * section (#geomagnetic), or to anything inside one (#hf-obs-h), shows that section alone and in full, with a row
 * of links above it for moving between sections and back to the summary.
 *
 * Every section stays in the page, so each keeps its own address and a link can be shared. A section added to
 * space.html later becomes a part by itself: it needs an id and an <h2>; data-part-label gives a shorter name for
 * the row of links and data-part-summary the line in the list; data-part-group puts its row under one of GROUPS, the
 * questions a reader comes with, in the order a reader asks them. #now, the first view's older address, still opens
 * the first view. Without script, and in print, every section shows whole under the four blocks.
 * No HTML strings; nothing is stored.
 */
(function () {
  "use strict";
  var LABELS = { "notices": "Alerts", "other-notices": "Other centres", "geomagnetic": "Geomagnetic", "regional-geomagnetic": "By region", "aurora": "Aurora and ground field", "cme-forecasts": "CME forecasts", "scintillation": "Scintillation",
    "solar-radio": "Solar radio and flares", "radiation": "Radiation", "geostationary": "Geostationary orbit", "drag": "Satellite drag", "hf-radio": "HF radio", "howto": "How to read" };
  // the list's groups, in order: what a reader wants to know, not where the data comes from
  var GROUPS = [["storms", "Storms in Earth's magnetic field"], ["gnss", "Satellite navigation (GPS and other GNSS)"], ["hf", "HF radio (shortwave)"],
    ["satellites", "Satellites in orbit"], ["aviation", "Aviation and radiation"], ["forecasts", "Alerts, notices and forecasts"], ["reading", "History and how to read the page"]];
  // pages of their own that belong in the list, each under its group
  var ELSEWHERE = [{ group: "satellites", href: "/sun", name: "Sun outages", text: "When the sun sits behind a geostationary satellite and blinds the dishes pointed at it. On its own page." },
    { group: "reading", href: "/charts#trend-swx", name: "Kp and F10.7 since 2020", text: "Every day's highest Kp and the sun's radio flux, beside the GPS interference trends. On the Trends page." },
    { group: "reading", href: "/data#site-files", name: "Files and downloads", text: "Every space weather file this page reads, one per UTC day, with its terms." }];

  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  }

  function start() {
    var main = document.getElementById("main") || document.body;
    var secs = Array.prototype.filter.call(main.children, function (s) { return s.tagName === "SECTION" && s.id && s.querySelector("h2"); });
    if (!secs.length || document.getElementById("now")) return;
    var root = document.documentElement, day = document.getElementById("today");

    // the list under the four blocks: one row for each section
    var index = el("nav", "swx-index");
    index.id = "parts";
    index.setAttribute("aria-labelledby", "parts-h");
    var ih = el("h2", "", "Each part in full");
    ih.id = "parts-h";
    index.appendChild(ih);
    var groups = el("div", "swx-groups"), boxes = {};
    function box(g) {                        // a group's heading and rows, made on first use; an unknown group goes last
      var key = boxes[g] ? g : GROUPS.some(function (x) { return x[0] === g; }) ? g : "other";
      if (!boxes[key]) {
        var d = el("div", "swx-group"), name = (GROUPS.filter(function (x) { return x[0] === key; })[0] || [key, "More"])[1];
        var h = el("h3", "", name);
        h.id = "parts-" + key;
        d.setAttribute("role", "group");
        d.setAttribute("aria-labelledby", h.id);
        d.appendChild(h);
        d.appendChild(el("div", "swx-rows"));
        boxes[key] = d;
      }
      return boxes[key].lastChild;
    }
    function row(href, name, text, g) {
      var rows = box(g);
      var a = el("a"), body = el("span");
      a.href = href;
      body.appendChild(el("b", "", name));
      if (text) body.appendChild(el("em", "", text));
      a.appendChild(body);
      var go = el("span", "swx-arrow", "→");
      go.setAttribute("aria-hidden", "true");
      a.appendChild(go);
      rows.appendChild(a);
    }
    secs.forEach(function (s) { row("#" + s.id, s.querySelector("h2").textContent.trim(), s.getAttribute("data-part-summary") || "", s.getAttribute("data-part-group") || "other"); });
    ELSEWHERE.forEach(function (x) { row(x.href, x.name, x.text, x.group); });
    GROUPS.map(function (x) { return x[0]; }).concat(["other"]).forEach(function (g) { if (boxes[g]) groups.appendChild(boxes[g]); });
    index.appendChild(groups);
    main.insertBefore(index, secs[0]);

    // the row of links above a section shown in full
    var nav = el("nav", "swx-parts");
    nav.id = "now";
    nav.setAttribute("aria-label", "Parts of this page");
    var ul = el("ul");
    function item(href, text) {
      var li = el("li"), a = el("a", "", text);
      a.href = href;
      li.appendChild(a);
      ul.appendChild(li);
      return a;
    }
    item("#today", "← Summary");
    var links = secs.map(function (s) {
      return item("#" + s.id, s.getAttribute("data-part-label") || LABELS[s.id] || s.querySelector("h2").textContent.trim());
    });
    nav.appendChild(ul);
    main.insertBefore(nav, secs[0]);

    secs.forEach(function (s) {
      s.classList.add("swx-part");
      var back = el("p", "swx-part-back"), b = el("a", "", "← Back to the summary");
      b.href = "#today";
      back.appendChild(b);
      s.appendChild(back);
      s.querySelector("h2").setAttribute("tabindex", "-1");
    });

    function name() { try { return decodeURIComponent(location.hash.slice(1)); } catch (e) { return ""; } }
    function target() {                      // the element the address names, if it is in the page
      var h = name();
      return h && h !== "now" ? document.getElementById(h) : null;
    }
    function partOf(e) {
      while (e && secs.indexOf(e) < 0) e = e.parentElement;
      return e || null;
    }

    // A section's tables and charts arrive after the page opens and push everything under them down. Until the
    // reader scrolls, clicks or types (or 8 seconds pass), the place the address names is kept in view.
    var held = null;
    function hold(e) {
      if (held) held();
      if (!e || !window.ResizeObserver) return;
      var names = ["wheel", "touchstart", "keydown", "mousedown"];
      var ro = new ResizeObserver(function () { e.scrollIntoView(); });
      var timer = setTimeout(stop, 8000);
      function stop() {
        ro.disconnect();
        clearTimeout(timer);
        names.forEach(function (n) { window.removeEventListener(n, stop, true); });
        held = null;
      }
      names.forEach(function (n) { window.addEventListener(n, stop, true); });
      ro.observe(main);
      held = stop;
    }

    var shown;                               // undefined before the first draw, then a section or null
    function apply(moved) {
      var e = target(), cur = partOf(e);
      var changed = shown !== cur;
      shown = cur;
      root.classList.toggle("swx-one", !!cur);
      secs.forEach(function (s, i) {
        s.classList.toggle("swx-part-off", s !== cur);
        if (s === cur) links[i].setAttribute("aria-current", "true"); else links[i].removeAttribute("aria-current");
      });
      if (cur) {                             // on a narrow screen the row of links scrolls sideways: bring the open section's link into it
        var on = links[secs.indexOf(cur)];
        ul.scrollLeft = Math.max(0, on.offsetLeft - ul.offsetLeft - 16);
      }
      if (changed && cur) {
        // charts drawn while their section was hidden had no width to measure: the pages' own scripts redraw on resize
        setTimeout(function () { window.dispatchEvent(new Event("resize")); }, 0);
      }
      if (!moved) return;
      var at = cur ? (e !== cur ? e : nav) : e && e !== day ? e : null;   // inside a section; a section; one of the four blocks
      if (at) { at.scrollIntoView(); hold(at); }
      else { hold(null); window.scrollTo(0, 0); }           // #today, #now, or an address that names nothing here
      if (cur && changed) { try { cur.querySelector("h2").focus({ preventScroll: true }); } catch (err) { /* older browsers */ } }
    }

    root.classList.add("swx-parts-on");
    apply(!!location.hash && name() !== "today" && name() !== "now");
    window.addEventListener("hashchange", function () { apply(true); });
    // an address that names something a script draws later (a list inside a section): look again once it is there
    if (location.hash && name() !== "now" && !target()) {
      var tries = 0, t = setInterval(function () {
        if (target() || ++tries > 16) { clearInterval(t); if (target()) apply(true); }
      }, 500);
    }
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
})();
