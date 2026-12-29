// Noisefloor map: which GNSS notices are shown and counted. A notice whose whole text is "NOTAM CNL." or "CNL." only
// cancels an earlier one, so it is left out of the list, the circles and the count of notices in force. The day file
// itself keeps it. tools/board.py applies the same rule to the count on the Today page.
(function (root) {
  "use strict";
  var CANCEL = /^\s*(NOTAM\s+)?CNL\s*\.?\s*$/i;
  function isCancel(r) { return CANCEL.test((r && r.text) || ""); }
  // The day file with the cancellations taken out: n counts every notice with its copies, groups counts copies once.
  function shown(nt) {
    if (!nt || !nt.notices) return nt;
    var keep = [], cut = 0, cutGroups = 0, out = {}, k;
    nt.notices.forEach(function (r) {
      if (isCancel(r)) { cutGroups += 1; cut += 1 + ((r.copies || []).length); }
      else keep.push(r);
    });
    for (k in nt) out[k] = nt[k];
    out.notices = keep; out.n = nt.n - cut; out.groups = nt.groups - cutGroups;
    return out;
  }
  // What a notice says, in a few plain words, from the notice's own text. The notice in full is always one click away.
  function phrase(r) {
    var t = String((r && r.text) || "").toUpperCase().replace(/\s+/g, " "), m;
    if (r.kind === "satellite") {
      m = t.match(/PRN\s*0*(\d+)/) || t.match(/PSEUDO RANDOM NOISE\s*0*(\d+)/);
      var sat = m ? "GPS satellite PRN " + m[1] : "GPS satellite";
      return sat + (/UNUSABLE/.test(t) ? " unusable" : /FORECAST OUTAGE|FCST/.test(t) ? ": forecast outage" : /\bU\/S\b|OUT OF SERVICE|OTS\b/.test(t) ? " out of service" : ": notice");
    }
    if (r.kind === "test") return "GPS may be unavailable during an announced test";
    if (r.kind === "interference") {
      var jam = /JAMM/.test(t), spoof = /SPOOF/.test(t);
      if (/RAIM/.test(t) && /PREDICT/.test(t)) return "Predicted outage of RAIM, GPS's integrity check";
      if (/^(SECURITY|THE GOVERNMENT OF THE UNITED STATES)|SAFETY AND SECURITY WARNING/.test(t)) return "Safety or security advisory that mentions GNSS";
      if (jam && spoof) return "Jamming and spoofing";
      if (jam) return "Jamming";
      if (spoof) return "Spoofing";
      if (/INTERFER|DISTURBANCE/.test(t)) return /^((?!GNSS|GPS).)*GBAS((?!GNSS|GPS).)*$/.test(t) ? "Interference with a GBAS landing aid" : "GNSS interference";
      if (/INTERR?UPT|INTRP|FAILURE|LOSS|OUTAGE|MISSING|NOT BE RECEIVED|NOT AVBL|UNAVAIL/.test(t)) return "GNSS interruptions or loss of signal";
      if (/UNREL|ANOMAL|ISSUE/.test(t)) return "GNSS unreliable";
      return "Notice about GNSS reception";
    }
    if (r.kind === "equipment") {
      if (/GBAS/.test(t)) return /\bU\/S\b|WITHDRAWN/.test(t) ? "GBAS landing aid out of service" : /NOT (PROVIDED|AVBL|SUPPORTED|BE USED|TO BE USED)|SUSPENDED/.test(t) ? "Procedures that use GBAS not available" : "Notice about a GBAS landing aid";
      if (/SBAS/.test(t) && /SUSPENDED|NOT AVBL/.test(t)) return "SBAS approaches suspended";
      return "Change to a GNSS procedure or chart";
    }
    return "Other notice that names GNSS";
  }
  var api = { isCancel: isCancel, shown: shown, phrase: phrase };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.NFNotams = api;
})(this);
