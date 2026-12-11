/* Space weather page, "Notices from other centres": what Space Weather Canada and the SIDC issued, in their own words.
   Reads the `notices` block of /data/swx/current.json (tools/swx_notices.py). The page adds no level of its own: a watch
   is the centre's forecast and is labelled so, and whether a statement is in effect is worked out from the centre's own
   window against the reader's clock. A file past its valid time, or a centre that was not read, is said plainly and is
   never shown as "nothing issued". */
(function () {
  "use strict";
  var box = document.getElementById("other-notices-body");
  if (!box) return;
  var MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  var NRCAN_PAGE = "https://www.spaceweather.gc.ca/", SIDC_PAGE = "https://www.sidc.be/", F = null;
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
  function when(t) { var d = new Date(t); return dayShort(d) + " " + d.getUTCFullYear() + ", " + pad(d.getUTCHours()) + ":" + pad(d.getUTCMinutes()) + " UTC" + local(d); }
  function whenOf(s) { var t = ms(s); return t === null ? "" : esc(when(t)); }
  function cap(s) { s = String(s || ""); return s.charAt(0).toUpperCase() + s.slice(1); }
  function paras(text) { return String(text || "").split("\n").filter(function (x) { return x.trim(); }).map(esc).join("<br>"); }
  function windows(n, now) {               // each watch or warning window of a notice in UTC, and whether it has closed
    return (n.statements || []).filter(function (s) { return s.type === "watch" || s.type === "warning"; }).map(function (s) {
      var a = ms(s.valid_from), b = ms(s.valid_to);
      return cap(s.type) + " window: " + (a === null ? "start not readable as issued" : esc(when(a))) + " to " +
        (b === null ? "end not readable as issued" : esc(when(b))) + (b !== null && now >= b ? " (closed)" : "");
    }).join("<br>");
  }
  function flow(text) { return esc(String(text || "").replace(/\s+/g, " ").trim()); }     // a message's hard line breaks are mail layout, not paragraphs
  function link(href, text) { return '<a href="' + esc(href) + '">' + esc(text) + "</a>"; }

  // a statement is in effect when it is in the centre's newest notice, is worded as in effect, and its window holds now
  function standing(n, s, now) {
    if (!n.newest) return "";
    if (s.type === "all quiet") return s.stated === "start" ? "in" : "";
    if ((s.type !== "watch" && s.type !== "warning") || s.stated !== "is in effect") return "";
    var a = ms(s.valid_from), b = ms(s.valid_to);
    if (a === null || b === null || now >= b) return "";
    return now >= a ? "in" : "before";
  }
  function kind(s) {
    if (s.type === "watch") return cap(s.phenomenon) + " watch (the centre's forecast)";
    if (s.type === "warning") return cap(s.phenomenon) + " warning";
    if (s.type === "solar flare") return "Solar flare note";
    return cap(s.type);
  }
  function statementLine(s) {
    var bits = [];
    if (s.zone) bits.push("Zone: " + esc(s.zone));
    if (s.type === "solar flare") { if (whenOf(s.event_time)) bits.push("Flare at " + whenOf(s.event_time)); }
    else if (whenOf(s.valid_from) || whenOf(s.valid_to)) bits.push("Window: " + (whenOf(s.valid_from) || "not readable as issued") + " to " + (whenOf(s.valid_to) || "not readable as issued"));
    if (s.times_as_issued) bits.push("As issued: " + esc(s.times_as_issued));
    return "<strong>" + esc(kind(s)) + "</strong>" + (bits.length ? "<br>" + bits.join(". ") + "." : "");
  }

  function nrcan(N, fresh, now) {
    var items = (N.items || []).filter(function (n) { return n && n.issuer === "NRCAN"; }), h = "<h3>Space Weather Canada</h3>";
    var read = ms((N.read || {})["nrcan-swx-atom"]), live = [];
    items.forEach(function (n) { (n.statements || []).forEach(function (s) { var st = standing(n, s, now); if (st) live.push([n, s, st]); }); });
    if (live.length) {
      h += '<ul class="swx-list">' + live.map(function (x) {
        return "<li>" + statementLine(x[1]) + "<br>" + (x[2] === "in" ? "In effect now by the centre's own window." : "Issued; its window has not begun.") +
          ' <span class="when">issued ' + whenOf(x[0].issued) + "</span></li>";
      }).join("") + "</ul>";
    } else if (fresh && read !== null) {
      h += "<p>No watch or warning from Space Weather Canada is in effect. Noisefloor last read its alert feed at " + esc(when(read)) + ".</p>";
    } else {
      h += "<p>Noisefloor has no current reading of Space Weather Canada's alert feed, so this page can't say whether a watch or a warning is in effect. " +
        link(NRCAN_PAGE, "Space Weather Canada") + " shows its own.</p>";
    }
    var week = now - 7 * 86400000, recent = items.filter(function (n) { return ms(n.issued) !== null && ms(n.issued) >= week; });
    var show = recent.length ? recent : items.filter(function (n) { return n.newest; });
    if (show.length) {
      h += '<p class="small">' + (recent.length ? "Alerts issued in the last 7 days, newest first, in the centre's words:" : "Its newest alert, in the centre's words:") + "</p>" +
        '<ul class="swx-list" data-tic-fold id="swx-nrcan">' + show.map(function (n) {
          var w = windows(n, now);
          return '<li><span class="when">Issued ' + whenOf(n.issued) + "</span><br>" + paras(n.text) + (w ? '<br><span class="when">' + w + "</span>" : "") + "</li>";
        }).join("") + "</ul>";
    }
    h += '<p class="small">In ' + link("https://www.spaceweather.gc.ca/info-gen/glossa-en.php", "the centre's glossary") +
      ' a major geomagnetic storm watch "is issued when conditions are favourable for the development of hazardous geomagnetic, and potentially ionospheric, activity", ' +
      'and a warning when such activity "is occurring or imminent". The centre writes times in Eastern time; the windows above are the same times in UTC. ' +
      "Source: \"Space Weather Alerts\", Space Weather Canada, Natural Resources Canada. This is a copy of the version available at " +
      link("https://www.spaceweather.gc.ca/atom/feed-en.xml", "spaceweather.gc.ca/atom/feed-en.xml") + ".</p>";
    return h;
  }

  function sidc(N, fresh, now) {
    var items = (N.items || []).filter(function (n) { return n && n.issuer === "SIDC"; }), h = "<h3>SIDC, Royal Observatory of Belgium</h3>";
    var read = ms((N.read || {})["sidc-rwc-products"]);
    if (!(fresh && read !== null)) h += "<p>Noisefloor has no current reading of SIDC's messages, so a newer one may exist. " + link(SIDC_PAGE, "SIDC") + " shows its own.</p>";
    var quiet = items.filter(function (n) { return n.product === "quieta" && n.newest; })[0];
    if (quiet && (quiet.statements || []).some(function (s) { return standing(quiet, s, now) === "in"; })) {
      h += "<p><strong>All-quiet alert in effect.</strong> SIDC issued it at " + whenOf(quiet.issued) + ": " + flow(quiet.text.replace(/^[^\n]*\n[ .]*\n?/, "")) + "</p>";
    }
    var week = now - 7 * 86400000, presto = items.filter(function (n) { return n.product === "presto"; });
    var recent = presto.filter(function (n) { return ms(n.issued) !== null && ms(n.issued) >= week; });
    var show = recent.length ? recent : presto.filter(function (n) { return n.newest; });
    if (show.length) {
      h += '<p class="small">' + (recent.length ? "PRESTO messages of the last 7 days, newest first:" : "No PRESTO message in the last 7 days. The newest:") + "</p>" +
        '<ul class="swx-list" data-tic-fold id="swx-presto">' + show.map(function (n) {
          return '<li><span class="when">Issued ' + whenOf(n.issued) + "</span><br>" + flow(n.text) + '<br><span class="when">' +
            link(n.file || n.source_url || SIDC_PAGE, "This message as SIDC issued it") + "</span></li>";
        }).join("") + "</ul>";
    }
    var b = (N.bulletins || []).filter(function (x) { return x && x.forecast; })[0];
    if (b) {
      var f = b.forecast, rows = [["Solar flares", f.solar_flares], ["Geomagnetism", f.geomagnetism], ["Solar protons", f.solar_protons]].filter(function (r) { return r[1]; });
      h += '<p class="small">SIDC\'s forecast in its daily bulletin, issued ' + whenOf(b.issued) + ", in SIDC's words:</p>" +
        '<ul class="swx-list">' + rows.map(function (r) { return "<li><strong>" + esc(r[0]) + ":</strong> " + esc(r[1]) + "</li>"; }).join("") +
        ((f.days || []).length ? "<li><strong>Predicted by SIDC:</strong> " + f.days.map(function (d) {
          var t = ms(d.day + "T00:00:00Z"), parts = [];
          if (d.f107 !== null && d.f107 !== undefined) parts.push("10 cm flux " + esc(d.f107) + " sfu");
          if (d.ap !== null && d.ap !== undefined) parts.push("Ap " + esc(d.ap));
          return (t === null ? esc(d.day) : esc(dayShort(new Date(t)))) + ": " + (parts.join(", ") || "no value");
        }).join("; ") + ".</li>" : "") + "</ul>" +
        '<p class="small">' + link(b.file || b.source_url || SIDC_PAGE, "The whole bulletin as SIDC issued it") + ".</p>";
    }
    h += '<p class="small">PRESTO is SIDC\'s fast message about an important solar or geomagnetic event. The 10 cm flux is the sun\'s radio output (F10.7, in solar flux units); Ap is a daily index of geomagnetic disturbance. ' +
      "Source: SIDC, Royal Observatory of Belgium (RWC Belgium), " + link(SIDC_PAGE, "sidc.be") + "; each link above gives the message's own address.</p>";
    return h;
  }

  function render() {
    if (!F || !F.notices) {
      box.innerHTML = "<p>Noisefloor's file could not be loaded, so no notice is listed here. The centres show their own: " +
        link(NRCAN_PAGE, "Space Weather Canada") + " and " + link(SIDC_PAGE, "SIDC") + ".</p>";
      return;
    }
    var now = Date.now(), gen = ms(F.generated), fresh = gen !== null && now - gen <= (F.valid_for_s || 10800) * 1000;
    box.innerHTML = '<div class="swx-two"><div>' + nrcan(F.notices, fresh, now) + "</div><div>" + sidc(F.notices, fresh, now) + "</div></div>" +
      '<p class="small">Every notice is kept as issued: ' + link("/data/swx/notices.json", "the notices file") + " lists them with their addresses (" + link("/data", "about the data") + ").</p>";
  }

  function load() {
    fetch("/data/swx/current.json", { cache: "no-cache" }).then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; })
      .then(function (d) { F = d; render(); });
  }
  load();
  setInterval(load, 15 * 60 * 1000);
  if (window.TicTime && window.TicTime.onChange) window.TicTime.onChange(render);
})();
