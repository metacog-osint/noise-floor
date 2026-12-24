/* Noisefloor data page: list the monthly GNSS releases from the day index (days.json), newest first. */
(function () {
  "use strict";
  var box = document.getElementById("data-months");
  if (!box || !window.fetch) return;
  fetch("/data/gnss/days.json").then(function (r) { return r.ok ? r.json() : null; }).then(function (days) {
    if (!days || !days.length) return;
    var months = {};
    days.forEach(function (d) { var m = d.day.slice(0, 7); months[m] = (months[m] || 0) + 1; });
    var keys = Object.keys(months).sort().reverse();
    box.textContent = "";
    box.appendChild(document.createTextNode("Releases by month (days on the map): "));
    keys.forEach(function (m, i) {
      var a = document.createElement("a");
      a.href = "https://github.com/metacog-osint/noise-floor/releases/tag/pnt-data-" + m;
      a.textContent = m;
      box.appendChild(a);
      box.appendChild(document.createTextNode(" (" + months[m] + ")" + (i < keys.length - 1 ? " · " : ". ")));
    });
    var all = document.createElement("a");
    all.href = "https://github.com/metacog-osint/noise-floor/releases";
    all.textContent = "All releases";
    box.appendChild(all);
    box.appendChild(document.createTextNode("."));
  }).catch(function () { /* the static link stays */ });
})();

/* The list of datasets: newest file, dates, size, state and fields from /data/catalog.json, and a filter by word.
   The list itself is in the page, so it reads without this script. */
(function () {
  "use strict";
  var list = document.getElementById("ds-list");
  if (!list) return;
  var items = [].slice.call(list.querySelectorAll(".ds")), byId = {};
  var MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

  function el(tag, text, cls) {
    var n = document.createElement(tag);
    if (text != null) n.textContent = text;
    if (cls) n.className = cls;
    return n;
  }
  function link(href, text) { var a = el("a", text); a.href = href; return a; }
  function add(parent) { for (var i = 1; i < arguments.length; i++) parent.append(arguments[i]); return parent; }
  function dayText(d) { return Number(d.slice(8, 10)) + " " + MON[Number(d.slice(5, 7)) - 1] + " " + d.slice(0, 4); }
  function size(b) { return b >= 1e6 ? (b / 1e6).toFixed(1) + " MB" : Math.max(1, Math.round(b / 1000)) + " kB"; }
  function when(iso) {                                    // "14:00 UTC (9:00 AM CDT)" with the day, zone always named
    var utc = dayText(iso.slice(0, 10)) + " " + iso.slice(11, 16) + " UTC", T = window.TicTime;
    return T && T.zone() !== "UTC" ? utc + " (" + T.format(iso, { date: true }) + ")" : utc;
  }
  function late(d) { return d.freshness && d.freshness.state && d.freshness.state !== "ok"; }

  function live(box, d) {
    box.textContent = "";
    var p = el("p"), n = d.newest;
    if (n) {
      add(p, el("b", "Newest: "), link(n.url, decodeURIComponent(n.url.split("/").pop())));
      if (n.bytes) add(p, ", " + size(n.bytes));
      if (n.published) add(p, ", uploaded " + when(n.published));
      add(p, ". ");
    } else { add(p, el("b", "Newest: "), "no file yet. "); }
    if (d.first_day && d.last_day) {
      add(p, dayText(d.first_day) + " to " + dayText(d.last_day));
      add(p, d.days_missing ? ", " + d.days_missing + (d.days_missing === 1 ? " day" : " days") + " missing. " : ". ");
    }
    if (late(d)) add(p, "Late: the newest data is older than it should be. ");
    var u = d.usual_publish;
    if (u && u.usual_time_utc) {
      add(p, "Usually uploaded near " + u.usual_time_utc + " UTC, about " + Math.round(u.hours_after_day_end_median) +
        " hours after the UTC day ends.");
    }
    box.appendChild(p);
    if (!d.fields || !d.fields.length) return;
    var tw = el("div", null, "tw"), t = el("table"), head = el("tr"), body = el("tbody");
    ["Field", "Type", "Unit", "What it is"].forEach(function (h) { head.appendChild(el("th", h)); });
    d.fields.forEach(function (f) {
      var tr = el("tr"), c = el("td");
      c.appendChild(el("code", f.name));
      body.appendChild(add(tr, c, el("td", f.type), el("td", f.unit || ""), el("td", f.what)));
    });
    box.appendChild(add(tw, add(t, add(el("thead"), head), body)));
  }
  function draw(item) {
    var d = byId[item.dataset.id];
    if (d && item.open) live(item.querySelector(".ds-live"), d);
  }
  function openFromHash() {
    var t = location.hash.indexOf("#ds-") === 0 && document.getElementById(location.hash.slice(1));
    if (t && t.classList.contains("ds")) { t.closest(".ds-group").open = true; t.open = true; t.scrollIntoView(); }
  }

  var q = document.getElementById("ds-q"), found = document.getElementById("ds-found");
  var text = items.map(function (x) { return (x.dataset.id + " " + x.textContent).toLowerCase(); });
  document.getElementById("ds-filters").hidden = false;
  q.addEventListener("input", function () {
    var words = q.value.toLowerCase().split(/\s+/).filter(Boolean), n = 0;
    items.forEach(function (x, i) {
      x.hidden = !words.every(function (w) { return text[i].indexOf(w) >= 0; });
      if (!x.hidden) n++;
    });
    [].forEach.call(list.querySelectorAll(".ds-group"), function (g) {
      g.hidden = !g.querySelector(".ds:not([hidden])");
      g.open = words.length > 0 && !g.hidden;
    });
    found.textContent = words.length ? n + " of " + items.length : "";
  });
  items.forEach(function (x) { x.addEventListener("toggle", function () { draw(x); }); });
  window.addEventListener("hashchange", openFromHash);
  openFromHash();
  if (window.TicTime && window.TicTime.onChange) window.TicTime.onChange(function () { items.forEach(draw); });

  if (window.fetch) fetch("/data/catalog.json").then(function (r) { return r.ok ? r.json() : null; }).then(function (c) {
    if (!c) return;
    c.datasets.forEach(function (d) { byId[d.id] = d; });
    items.forEach(function (x) {
      var d = byId[x.dataset.id], s = x.querySelector(".ds-day");
      if (d && d.status === "live" && d.last_day) s.textContent = dayText(d.last_day);
      if (d && d.status === "live" && late(d)) add(s, " ", el("b", "late"));
      draw(x);
    });
  }).catch(function () { /* the list stays, without the newest files */ });
})();
