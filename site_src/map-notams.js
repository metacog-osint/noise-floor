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
  var api = { isCancel: isCancel, shown: shown };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.NFNotams = api;
})(this);
