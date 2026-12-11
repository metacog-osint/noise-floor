/* The Space weather page in parts (space.html).
 *
 * The page holds one <section> per subject. Shown whole it runs to dozens of phone screens, so this script opens
 * it on the levels now: each section shows its heading, its explanation and its "now" facts, with a link to the
 * section in full. A link to a section (#geomagnetic), or to anything inside one (#hf-obs-h), shows that section
 * alone, with its forecasts, charts and tables. A row of links above the sections moves between them.
 *
 * Every section stays in the page, so each keeps its own address and a link can be shared. A section added to
 * space.html later becomes a part by itself: it needs an id and an <h2>; data-part-label gives a shorter name for
 * the row. In the first view a section shows its <h2>, its first .swx-what paragraph, its .swx-now facts and any
 * child marked data-part-keep. Without script, and in print, every section shows whole.
 * No HTML strings; nothing is stored.
 */
(function () {
  "use strict";
  var LABELS = { "notices": "Alerts", "other-notices": "Other centres", "geomagnetic": "Geomagnetic", "cme-forecasts": "CME forecasts", "scintillation": "Scintillation",
    "solar-radio": "Solar radio and flares", "radiation": "Radiation", "hf-radio": "HF radio", "howto": "How to read" };
  var KEEP = { "scint-label": 1, "notices-body": 1 };   // children that belong to the first view as well

  function start() {
    var main = document.getElementById("main") || document.body;
    var secs = Array.prototype.filter.call(main.children, function (s) { return s.tagName === "SECTION" && s.id && s.querySelector("h2"); });
    if (secs.length < 2 || document.getElementById("now")) return;
    var root = document.documentElement;

    var nav = document.createElement("nav");
    nav.className = "swx-parts";
    nav.id = "now";
    nav.setAttribute("aria-label", "Parts of this page");
    var ul = document.createElement("ul");
    function item(href, text) {
      var li = document.createElement("li"), a = document.createElement("a");
      a.href = href;
      a.textContent = text;
      li.appendChild(a);
      ul.appendChild(li);
      return a;
    }
    var first = item("#now", "Now");
    var links = secs.map(function (s) {
      var h2 = s.querySelector("h2");
      return item("#" + s.id, s.getAttribute("data-part-label") || LABELS[s.id] || h2.textContent.trim());
    });
    nav.appendChild(ul);
    main.insertBefore(nav, secs[0]);

    secs.forEach(function (s) {
      var h2 = s.querySelector("h2"), what = false;
      Array.prototype.forEach.call(s.children, function (c) {
        var keep = c === h2 || c.classList.contains("swx-now") || c.hasAttribute("data-part-keep") || KEEP[c.id] === 1;
        if (!keep && !what && c.classList.contains("swx-what")) keep = what = true;
        if (keep) c.classList.add("swx-keep");
      });
      if (!what) {                           // a section with no .swx-what (How to read): its first paragraph
        var p = Array.prototype.filter.call(s.children, function (c) { return c.tagName === "P"; })[0];
        if (p) p.classList.add("swx-keep");
      }
      var more = document.createElement("p"), a = document.createElement("a");
      more.className = "swx-part-more swx-keep";
      a.href = "#" + s.id;
      a.textContent = h2.textContent.trim() + " in full →";
      more.appendChild(a);
      s.appendChild(more);
      var back = document.createElement("p"), b = document.createElement("a");
      back.className = "swx-part-back";
      b.href = "#now";
      b.textContent = "← The levels now, every part";
      back.appendChild(b);
      s.appendChild(back);
      h2.setAttribute("tabindex", "-1");
    });

    function target() {                      // the element the address names, if it is in the page
      var h = location.hash.slice(1);
      if (!h || h === "now") return null;
      try { return document.getElementById(decodeURIComponent(h)); } catch (e) { return null; }
    }
    function partOf(el) {
      while (el && secs.indexOf(el) < 0) el = el.parentElement;
      return el || null;
    }

    var shown;                               // undefined before the first draw, then a section or null
    function apply(moved) {
      var el = target(), cur = partOf(el);
      var changed = shown !== cur;
      shown = cur;
      root.classList.toggle("swx-one", !!cur);
      secs.forEach(function (s, i) {
        s.classList.toggle("swx-part-off", !!cur && s !== cur);
        s.classList.toggle("swx-brief", !cur);
        if (s === cur) links[i].setAttribute("aria-current", "true"); else links[i].removeAttribute("aria-current");
      });
      if (cur) first.removeAttribute("aria-current"); else first.setAttribute("aria-current", "true");
      if (changed) {
        // charts drawn while their section was hidden had no width to measure: the pages' own scripts redraw on resize
        setTimeout(function () { window.dispatchEvent(new Event("resize")); }, 0);
      }
      if (!moved) return;
      var to = el && el !== cur ? el : cur ? nav : null;
      if (to) to.scrollIntoView(); else if (location.hash === "#now") nav.scrollIntoView();
      if (cur && changed) { try { cur.querySelector("h2").focus({ preventScroll: true }); } catch (e) { /* older browsers */ } }
    }

    root.classList.add("swx-parts-on");
    apply(!!location.hash);
    window.addEventListener("hashchange", function () { apply(true); });
    // an address that names something a script draws later (a list inside a section): look again once it is there
    if (location.hash && location.hash !== "#now" && !target()) {
      var tries = 0, t = setInterval(function () {
        if (target() || ++tries > 16) { clearInterval(t); if (target()) apply(true); }
      }, 500);
    }
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
})();
