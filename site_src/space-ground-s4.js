/* space-ground-s4.js: measured S4 at single ground receivers, in the Scintillation section of /space.
   The values come from Noisefloor's space weather file (/data/swx/current.json, key scintillation.ground_s4), which
   tools/swx_eswua.py fills from INGV's eSWua scintillation receivers (CC BY 4.0). Each row is one receiver's own
   measurement: it is never shown as an area and never set beside the modelled nowcast or the limb S4 of the same
   section. A missing or old file, a stale part or a silent station reads "No current reading", never as a quiet one. */
(function () {
  "use strict";
  var FILE = "/data/swx/current.json";
  var MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  var host = document.getElementById("scint-ground");
  if (!host || !window.fetch) return;
  var T = window.TicTime || null, dayFmt = null, dayZone = null, last = null;

  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }
  function pad(n) { return (n < 10 ? "0" : "") + n; }
  function ms(s) { var t = s ? Date.parse(s) : NaN; return isFinite(t) ? t : null; }
  function num(v) { return v === null || v === undefined || !isFinite(+v) ? null : +v; }
  function hm(d) { return pad(d.getUTCHours()) + ":" + pad(d.getUTCMinutes()); }
  function dayShort(d) { return d.getUTCDate() + " " + MON[d.getUTCMonth()]; }
  function zone() { try { return T ? T.zone() : "UTC"; } catch (e) { return "UTC"; } }
  function localDay(d) {
    try {
      if (!dayFmt || dayZone !== zone()) { dayZone = zone(); dayFmt = new Intl.DateTimeFormat("en-US", { timeZone: dayZone, day: "numeric", month: "numeric" }); }
      var o = {}; dayFmt.formatToParts(d).forEach(function (p) { o[p.type] = p.value; });
      return +o.day + " " + MON[+o.month - 1];
    } catch (e) { return ""; }
  }
  function local(d) {                      // " (10 Dec, 10:17 PM CST)" in the reader's zone, named; nothing when the reader chose UTC
    try {
      if (!T || zone() === "UTC") return "";
      var ld = localDay(d);
      return " (" + (ld && ld !== dayShort(d) ? ld + ", " : "") + T.format(d, { date: false }) + ")";
    } catch (e) { return ""; }
  }
  function when(t) { var d = new Date(t); return dayShort(d) + " " + d.getUTCFullYear() + ", " + hm(d) + " UTC" + local(d); }
  function whenShort(t) { var d = new Date(t); return dayShort(d) + ", " + hm(d) + " UTC" + local(d); }
  function s4(v) { v = num(v); return v === null ? "–" : v.toFixed(2); }
  function deg(v, pos, neg) { v = num(v); return v === null ? "" : Math.abs(v).toFixed(2) + "°" + (v < 0 ? neg : pos); }
  function link(p) {                       // "GPS G29 at 35° elevation"
    if (!p || !p.satellite) return "";
    var e = num(p.elevation_deg);
    return (p.constellation ? esc(p.constellation) + " " : "") + esc(p.satellite) + (e === null ? "" : " at " + Math.round(e) + "° elevation");
  }
  function lines(main, subs) {             // a value with its small lines beneath
    return main + (subs || []).filter(Boolean).map(function (x) { return '<br><span class="small">' + x + "</span>"; }).join("");
  }
  function none(why) { return '<p class="callout">No current reading. ' + esc(why) + "</p>"; }
  function head() { return '<h3 id="scint-ground-h">Measured S4 at ground stations (INGV eSWua)</h3>'; }
  function what() {
    return '<p class="swx-what">A scintillation receiver on the ground tracks every navigation satellite in its sky and works out S4 for each one, minute by minute: ' +
      "how strongly that one signal's strength flickered. The reading in each row is the highest S4 on any one satellite at 30° or more above the horizon, " +
      "so it is that station's most disturbed line of sight; the median is what most of its satellites saw. These are measurements, shown one receiver at a time.</p>" +
      '<p class="swx-what"><strong>One receiver is not a region.</strong> A receiver samples the ionosphere only along its own lines of sight, within about 550 km of the station, ' +
      "and scintillation comes in patches tens to hundreds of kilometres across. A row says what that station measured. It says nothing about a place with no receiver, " +
      "it is not drawn on a map as an area, and it is not compared with the modelled nowcast on this page.</p>";
  }
  function table(headCells, rows, nums) {  // a long table opens in a ten-row window (tic-fold.js)
    return '<div class="tw swx-tw"><table data-tic-fold><thead><tr>' + headCells.map(function (h, i) {
      return "<th" + (nums.indexOf(i) >= 0 ? ' class="num"' : "") + ' scope="col">' + esc(h) + "</th>";
    }).join("") + "</tr></thead><tbody>" + rows.map(function (r) {
      return "<tr>" + r.map(function (c, i) { return "<td" + (nums.indexOf(i) >= 0 ? ' class="num"' : "") + ">" + c + "</td>"; }).join("") + "</tr>";
    }).join("") + "</tbody></table></div>";
  }
  function stationCell(s) {
    var where = [deg(s.lat, "N", "S"), deg(s.lon, "E", "W")].filter(Boolean).join(", ");
    return lines('<span title="' + esc(s.label || "") + (where ? ". Receiver listed at " + esc(where) : "") + (s.position_note ? ". " + esc(s.position_note) : "") + '">' + esc(s.name) + "</span>", [esc(s.place || "")]);
  }
  function row(s, minutes) {
    var n = s.stale ? null : s.newest, h = s.highest_24h, cells = [stationCell(s)];
    if (n && num(n.measured_s4) !== null && ms(n.interval_end) !== null) {
      cells.push(lines(s4(n.measured_s4), [link(n), "median " + s4(n.measured_s4_median), "to " + esc(whenShort(ms(n.interval_end)))]));
    } else {
      cells.push(lines("No current reading", [s.error ? "the service did not answer" : "no record in the " + minutes + " minutes before the update"]));
    }
    if (h && num(h.measured_s4) !== null && ms(h.time) !== null) {
      var m5 = num(h.minutes_at_050), m8 = num(h.minutes_at_080);
      cells.push(lines(s4(h.measured_s4), [link(h), esc(whenShort(ms(h.time)))]), m5 === null ? "–" : m5 + " (" + (m8 === null ? "–" : m8) + ")");
    } else {
      cells.push(s.stale && !s.error ? "No record in those 24 hours" : "–", "–");
    }
    return cells;
  }
  function credit(g) {
    return '<p class="small">Credit: ' + esc(g.credit || "INGV eSWua GNSS scintillation data, CC BY 4.0.") +
      ' Source: <a href="http://www.eswua.ingv.it/">INGV eSWua</a>, <a href="https://doi.org/10.13127/ESWUA/GNSS">doi:10.13127/ESWUA/GNSS</a>.</p>';
  }

  function html(F) {
    var t = F && F.generated ? Date.parse(F.generated) : NaN;
    var old = !F || isNaN(t) || (Date.now() - t) / 1000 > (F.valid_for_s || 10800);
    var g = F && F.scintillation && F.scintillation.ground_s4;
    if (!F) return head() + none("Noisefloor's file could not be loaded.");
    if (old) return head() + none("Noisefloor's file is more than three hours old.");
    if (!g) return head() + none("The file does not carry measured ground S4 yet.");
    var st = g.stations || [], live = st.filter(function (s) { return s && !s.stale && s.newest; });
    var minutes = num(g.stale_after_min) || 45, win = num(g.newest_window_min) || 15, read = ms(g.read) || t;
    var out = head() + '<p class="swx-label"><strong>' + esc(g.label || "Measured S4 at single ground receivers (INGV eSWua)") + ".</strong></p>" + what();
    if (g.stale || !live.length) {
      out += none("None of the receivers had a record in the " + minutes + " minutes before the update of " + when(read) +
        (g.error && /read|built/.test(g.error) ? "; the service did not answer for at least one of them." : "."));
    } else {
      out += '<p class="swx-what">' + live.length + " of " + st.length + " receivers had a record in the " + minutes + " minutes before the update of " + esc(when(read)) + ".</p>";
    }
    if (st.length) {
      out += table(["Station", "Measured S4, newest (highest on one satellite)", "Highest measured S4 in the 24 hours before",
        "Satellite-minutes at 0.5 or more (0.8 or more)"],
        st.filter(Boolean).map(function (s) { return row(s, minutes); }), [3]);
      out += '<p class="small">Newest reading: the ' + win + " one-minute records up to the time shown, with the median over every satellite in them; each S4 worked out over 60 seconds on the satellite's first frequency " +
        "(GPS and GLONASS L1 C/A, Galileo E1, BeiDou B1), along the slant path to the satellite and not converted to vertical. " +
        "Highest in the 24 hours before: among the minutes the receiver reported; hours with no report are not marked, so a low value does not show that those hours were quiet. " +
        "Geostationary satellites are left out, because a fixed line of sight picks up steady reflections that read as S4. " +
        "The 30° limit is Noisefloor's choice; the source applies none.</p>" +
        '<p class="small">0.5 and 0.8 are the moderate and severe thresholds for amplitude scintillation of ICAO, the UN\'s civil aviation body. The last column counts the ' +
        "satellite-minutes at or above them at that one receiver in the same 24 hours, as context for its own reading. A single such minute can be a reflection near the antenna (multipath) " +
        "rather than the ionosphere, most often on a satellite near 30° elevation. The counts are not an ICAO advisory.</p>";
    }
    return out + credit(g);
  }
  function render(F) {
    var h = html(F);
    if (h === last) return;
    last = h;
    host.innerHTML = h;
    if (window.TicFold && window.TicFold.scan) window.TicFold.scan();
  }
  var data;
  function load() {
    fetch(FILE, { cache: "no-cache" }).then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; }).then(function (F) { data = F; render(F); });
  }
  function start() {
    host.innerHTML = head() + '<p class="small">Loading…</p>';
    load();
    setInterval(load, 15 * 60 * 1000);
    if (T && T.onChange) T.onChange(function () { if (data !== undefined) render(data); });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
})();
