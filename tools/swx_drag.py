#!/usr/bin/env python3
"""swx_drag.py: what drives satellite drag, for the space weather file (key "drag" in contract nf-swx/1).

Called by tools/swx_now.py at every run. Standard library only. Every network read is tried once with a short
timeout; a source that fails is marked stale and left out, and the run goes on.

What is measured and what is forecast.
  drao-f107           MEASURED. F10.7, the Sun's radio flux at 10.7 cm (2800 MHz), from the Solar Radio Monitoring
                      Program at the Dominion Radio Astrophysical Observatory, Penticton, British Columbia. Three
                      determinations a day; the 20:00 UTC one (local noon) is the daily value. "observed" is the flux
                      measured at Earth, which is what the upper atmosphere receives; "adjusted" is that value scaled
                      to 1 au and describes the Sun. The table has no flare flag: a burst under way at a determination
                      raises that value. Only the end of the table is read (an HTTP range request).
  lasp-f107-filtered  DERIVED FROM THE MEASUREMENT. LASP's daily near-noon value from the same record with radio
                      bursts removed (CC BY 4.0). case_number and flag are LASP's own codes, passed on unchanged.
  swpc-45day          FORECAST. NOAA SWPC's 45-day forecast of daily Ap and F10.7, issued once a day and overwritten.
                      Every issue is kept as served in release swx-data-YYYY-MM (<issued>.swpc-45day.txt), because no
                      public archive of past issues is known before March 2026. The 27-day outlook (weekly) is kept
                      the same way (<issued>.swpc-27day.txt); its parsed days stay under indices.outlook_27d.
  wam-ipe-density     MODEL FORECAST. The global mean of the neutral density at 400 km in NOAA SWPC's WAM-IPE model, by
                      hour over each run's 48 hours (tools/swx_density.py, key density_model). Every run read is kept
                      in release swx-data-YYYY-MM (<cycle>.wam-ipe-den400.json).
  No measured density is in this file. DragTrack (NASA GSFC, on CCMC iSWA) is linked only.

Day records (days/<day>.json) gain "drag": that UTC day's determinations, LASP's value for the day, the 45-day
and 27-day issues issued on that day, each as issued, and the model runs whose cycle time falls on the day.
"""
import csv
import glob
import io
import json
import os
import re
import subprocess
import urllib.request
from datetime import datetime, timedelta, timezone

import swx_density as DEN

UTC = timezone.utc
REPO = "metacog-osint/noise-floor"
UA = "noise-floor (space weather collector; https://noisefloor.theintelligence.company)"
F45_URL = "https://services.swpc.noaa.gov/text/45-day-forecast.txt"
O27_URL = "https://services.swpc.noaa.gov/text/27-day-outlook.txt"
DRAO_URL = "https://www.spaceweather.gc.ca/solar_flux_data/daily_flux_values/fluxtable.txt"
DRAO_PAGE = "https://www.spaceweather.gc.ca/forecast-prevision/solar-solaire/solarflux/sx-5-en.php"
DRAO_TAIL = 40000          # bytes from the end of the table: about 130 days of three determinations
LASP_URL = "https://lasp.colorado.edu/lisird/latis/dap/lasp_filtered_drao_f107.csv?&time%3E={day}"
LASP_PAGE = "https://lasp.colorado.edu/lisird/data/lasp_filtered_drao_f107"
DRAGTRACK = "https://iswa.gsfc.nasa.gov/iswa_data_tree/model/ionosphere/DragTrack/"
DAYS = 30                  # days of determinations carried in current.json
NOON = "20:00:00Z"         # Penticton's local-noon determination, the value NOAA and most models call the day's F10.7
KEPT_FROM = "2026-12-11"   # the first UTC day whose 45-day issue was kept
DRAO_CREDIT = ("10.7 cm solar radio flux (daily flux values), Solar Radio Monitoring Program, National Research Council "
               "Canada and Natural Resources Canada; a copy of the version available at " + DRAO_URL)
LASP_CREDIT = ("The results presented in this document rely on data collected by the Solar Radio Monitoring Program "
               "(https://www.spaceweather.gc.ca/forecast-prevision/solar-solaire/solarflux/sx-en.php) with additional "
               "processing described in Kuester et al. 2026 (https://doi.org/10.1029/2025EA004854).")
ISSUE = re.compile(r"^(\d{4}-\d{2}-\d{2}T\d{4}Z)\.swpc-(45day|27day)\.txt$")


def iso(t):
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if t else None


def ts(s):
    return datetime.fromisoformat(s.rstrip("Z")).replace(tzinfo=UTC)


def get(url, headers=None, timeout=12):
    """One try, short timeout -> (bytes, HTTP status)."""
    req = urllib.request.Request(url, headers=dict({"User-Agent": UA}, **(headers or {})))
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(), r.status


# ---- parsers
def issued_of(txt):
    m = re.search(r":Issued:\s+(\d{4}) (\w{3}) (\d+) (\d{4}) UTC", txt or "")
    return datetime.strptime(f"{m[1]} {m[2]} {m[3]} {m[4]}", "%Y %b %d %H%M").replace(tzinfo=UTC) if m else None


def parse_45day(txt):
    """SWPC's 45-day forecast text -> {"issued", "forecaster", "days": [{"day", "ap", "f107"}]} or None."""
    issued = issued_of(txt)
    if not issued:
        return None
    parts = re.split(r"^45-DAY (AP|F10\.7 CM FLUX) FORECAST\s*$", txt, flags=re.M)
    got = {}
    for name, body in zip(parts[1::2], parts[2::2]):
        key = "ap" if name == "AP" else "f107"
        for d, v in re.findall(r"\b(\d{2}[A-Z][a-z]{2}\d{2})\s+(\d{3})\b", body.split("FORECASTER")[0]):
            got.setdefault(datetime.strptime(d, "%d%b%y").date().isoformat(), {})[key] = int(v)
    days = [{"day": d, "ap": v.get("ap"), "f107": v.get("f107")} for d, v in sorted(got.items())]
    if not days:
        return None
    m = re.search(r"^FORECASTER:\s*(.+?)\s*$", txt, re.M)
    return {"issued": iso(issued), "forecaster": m[1] if m else None, "days": days}


def parse_fluxtable(txt, partial=False):
    """The end of Penticton's flux table -> rows oldest first: time, observed_sfu, adjusted_sfu, ursi_d_sfu."""
    lines = txt.splitlines()
    if partial:
        lines = lines[1:]                  # a range request starts mid-line
    rows = []
    for ln in lines:
        m = re.match(r"^(\d{4})(\d{2})(\d{2})\s+(\d{2})(\d{2})(\d{2})\s+[\d.]+\s+[\d.]+\s+(-?[\d.]+)\s+(-?[\d.]+)\s+(-?[\d.]+)\s*$", ln)
        if not m:
            continue
        obs, adj, ursi = float(m[7]), float(m[8]), float(m[9])
        if obs <= 0:                       # a missing determination is written as zero
            continue
        rows.append({"time": f"{m[1]}-{m[2]}-{m[3]}T{m[4]}:{m[5]}:{m[6]}Z", "observed_sfu": obs, "adjusted_sfu": adj,
                     "ursi_d_sfu": ursi})
    return sorted(rows, key=lambda r: r["time"])


def parse_lasp(txt):
    """LASP's filtered series (CSV, time as Julian Date) -> rows oldest first, one per UTC day."""
    rows = []
    for r in list(csv.reader(io.StringIO(txt or "")))[1:]:
        try:
            t = datetime(1970, 1, 1, tzinfo=UTC) + timedelta(seconds=round((float(r[0]) - 2440587.5) * 86400 / 60) * 60)
            rows.append({"day": t.date().isoformat(), "time": iso(t), "observed_sfu": float(r[1]), "adjusted_sfu": float(r[2]),
                         "case_number": int(float(r[3])), "flag": int(float(r[4]))})
        except (ValueError, IndexError):
            continue
    return sorted(rows, key=lambda r: r["time"])


# ---- keeping every issue
def issue_name(kind, issued):
    return f"{issued.strftime('%Y-%m-%dT%H%MZ')}.swpc-{kind}.txt"


def issue_url(name):
    return f"https://github.com/{REPO}/releases/download/swx-data-{name[:7]}/{name}"


def keep_issue(release_dir, kind, data, upload=False, run=subprocess.run):
    """Keep one issue as served, named for its own :Issued: time; never overwritten. -> its name, or None."""
    issued = issued_of(data.decode("utf-8", "replace"))
    if not issued or not release_dir:
        return None
    name = issue_name(kind, issued)
    path = os.path.join(release_dir, name)
    if os.path.exists(path):
        if open(path, "rb").read() != data:
            print(f"::warning::swx_drag: {name} was served again with different bytes; the first copy is kept")
        return name
    os.makedirs(release_dir, exist_ok=True)
    open(path, "wb").write(data)
    if upload:
        tag = f"swx-data-{name[:7]}"
        try:
            if run(["gh", "release", "view", tag, "-R", REPO], capture_output=True).returncode != 0:
                run(["gh", "release", "create", tag, "-R", REPO, "--title", f"Space weather day files {name[:7]}",
                     "--notes", "Space weather day files.", "--latest=false"], check=True, capture_output=True)
            run(["gh", "release", "upload", tag, path, "-R", REPO], check=True, capture_output=True)
        except Exception as e:  # noqa: BLE001
            print(f"::warning::swx_drag: {name} not uploaded: {e}")
            os.remove(path)                # so the next run keeps it again
    return name


def kept_issues(release_dir):
    """-> {"45day": {issued day: (name, text)}, "27day": {...}} from the release cache."""
    out = {"45day": {}, "27day": {}}
    for p in sorted(glob.glob(os.path.join(release_dir or "", "*.swpc-*.txt"))):
        m = ISSUE.match(os.path.basename(p))
        if m:
            out[m[2]][m[1][:10]] = (m[0], open(p, encoding="utf-8", errors="replace").read())
    return out


# ---- one run
def collect(release_dir, now, outlook_txt=None, upload=False, getter=get):
    """Read the three sources and keep the forecast issues. -> a dict for attach() and patch_days(). Never raises."""
    col = {"now": now, "release_dir": release_dir, "err": {}, "fetched": {}}

    def step(name, fn):
        try:
            col[name] = fn()
            col["fetched"][name] = iso(now)
        except Exception as e:  # noqa: BLE001
            col[name] = None
            col["err"][name] = str(e)[:200]
            print(f"::warning::swx_drag: {name} not read: {col['err'][name]}")

    def f45():
        data, _ = getter(F45_URL)
        p = parse_45day(data.decode("utf-8", "replace"))
        if not p:
            raise RuntimeError("45-day forecast not parsed")
        p["name"] = keep_issue(release_dir, "45day", data, upload)
        return p

    def drao():
        data, status = getter(DRAO_URL, {"Range": f"bytes=-{DRAO_TAIL}"})
        rows = parse_fluxtable(data.decode("ascii", "replace"), partial=status == 206)
        if not rows:
            raise RuntimeError("no determinations parsed")
        return rows

    def lasp():
        data, _ = getter(LASP_URL.format(day=(now - timedelta(days=DAYS + 5)).date().isoformat()), None, 15)
        rows = parse_lasp(data.decode("utf-8", "replace"))
        if not rows:
            raise RuntimeError("no rows parsed")
        return rows
    step("f45", f45)
    step("drao", drao)
    step("lasp", lasp)
    step("wam", lambda: DEN.collect(release_dir, now, upload, getter))
    if (col["wam"] or {}).get("error"):
        col["err"]["wam"] = col["wam"]["error"]
    col["o27_name"] = None
    if outlook_txt:
        try:
            col["o27_name"] = keep_issue(release_dir, "27day", outlook_txt.encode("utf-8"), upload)
        except Exception as e:  # noqa: BLE001
            print(f"::warning::swx_drag: 27-day outlook not kept: {e}")
    return col


def _by_day(col):
    """{day: {"determinations": [...], "noon": row or None, "filtered": row or None}}."""
    days = {}
    for r in col.get("drao") or []:
        d = days.setdefault(r["time"][:10], {"determinations": [], "noon": None, "filtered": None})
        d["determinations"].append({k: r[k] for k in ("time", "observed_sfu", "adjusted_sfu")})
        if r["time"].endswith(NOON):
            d["noon"] = r
    for r in col.get("lasp") or []:
        if r["day"] in days:
            days[r["day"]]["filtered"] = {k: r[k] for k in ("observed_sfu", "adjusted_sfu", "case_number", "flag")}
    return days


def _old(t, now, hours):
    return t is None or now - ts(t) > timedelta(hours=hours)


def attach(cur, col):
    """Add the "drag" block and its sources to the current file. With col None (a run from saved files) nothing is added."""
    if not col:
        return cur
    now, days = col["now"], _by_day(col)
    drao, lasp, f45 = col.get("drao"), col.get("lasp"), col.get("f45")
    stale = {"drao-f107": not drao or _old(drao[-1]["time"], now, 36), "lasp-f107-filtered": not lasp or _old(lasp[-1]["time"], now, 60),
             "swpc-45day": not f45 or _old(f45["issued"], now, 36)}
    model, stale["wam-ipe-density"] = DEN.block(col.get("wam"), now)
    f107 = None
    if drao and not stale["drao-f107"]:
        noons = [d for d in sorted(days) if days[d]["noon"]]
        last = lasp[-1] if lasp and not stale["lasp-f107-filtered"] else None
        f107 = {
            "kind": "measured",
            "label": "F10.7: the Sun's radio flux at 10.7 cm (2800 MHz), measured at the Dominion Radio Astrophysical "
                     "Observatory, Penticton, British Columbia (Solar Radio Monitoring Program)",
            "observatory": "Dominion Radio Astrophysical Observatory, Penticton, British Columbia, Canada",
            "unit": "sfu (solar flux unit, 1e-22 W/m2/Hz)",
            "kinds": {"observed_sfu": "the flux as measured at Earth, which is what the upper atmosphere receives; the value "
                                      "to read against drag",
                      "adjusted_sfu": "the observed flux scaled to a Sun-Earth distance of 1 au; it describes the Sun, not "
                                      "what reaches Earth"},
            "latest": {k: drao[-1][k] for k in ("time", "observed_sfu", "adjusted_sfu")},
            "noon": dict({"day": noons[-1]}, **{k: days[noons[-1]]["noon"][k] for k in ("time", "observed_sfu", "adjusted_sfu")}) if noons else None,
            "noon_note": "Three determinations a day; the 20:00 UTC one (local noon at Penticton) is the day's F10.7",
            "burst_note": "The observatory's table carries no flare flag: a radio burst under way at a determination raises "
                          "that value. Compare the day's determinations, or read the filtered value.",
            "filtered": dict({"kind": "derived from the measurement", "day": last["day"],
                              "label": "LASP's daily near-noon F10.7 from the same Penticton record with radio bursts removed",
                              "codes_note": "case_number and flag are LASP's own codes, passed on unchanged; their meaning is "
                                            "in Kuester et al. 2026 (https://doi.org/10.1029/2025EA004854)"},
                             **{k: last[k] for k in ("observed_sfu", "adjusted_sfu", "case_number", "flag")}) if last else None,
            "daily": [{"day": d, "observed_sfu": (days[d]["noon"] or {}).get("observed_sfu"),
                       "adjusted_sfu": (days[d]["noon"] or {}).get("adjusted_sfu"),
                       "determinations": days[d]["determinations"], "filtered": days[d]["filtered"]} for d in sorted(days)[-DAYS:]],
            "daily_note": "observed_sfu and adjusted_sfu on a day row are the 20:00 UTC determination (null when it is missing); "
                          "filtered is LASP's value for the day (null until LASP has run, about 02:00 to 03:00 UTC the next day)"}
    fc = None
    if f45 and not stale["swpc-45day"]:
        fc = {"kind": "forecast",
              "label": "NOAA SWPC 45-day forecast of the daily Ap index and F10.7: a forecast, not a measurement",
              "issued": f45["issued"], "forecaster": f45["forecaster"], "days": f45["days"],
              "units": {"ap": "daily planetary A index (2 nT units)", "f107": "sfu"},
              "file": issue_url(f45["name"]) if f45.get("name") else None, "kept_from": KEPT_FROM,
              "note": "Issued once a day and then overwritten; every issue from kept_from is kept as served. Values are "
                      "rounded (F10.7 to 5 sfu) and repeat with the Sun's 27-day rotation. A daily Ap cannot show a "
                      "storm's 3-hour peak."}
    o27 = ((cur.get("indices") or {}).get("outlook_27d") or {})
    cur["drag"] = {
        "about": "What drives the drag on satellites in low orbits: the Sun's 10.7 cm radio flux (a stand-in for the "
                 "extreme ultraviolet light that heats the upper atmosphere) and geomagnetic activity (Ap, Kp). Measured "
                 "values and forecasts are under separate keys and are never mixed.",
        "f107": f107, "forecast_45d": fc,
        "outlook_27d": {"kind": "forecast", "label": "NOAA SWPC 27-day outlook of F10.7, Ap and the largest Kp: a forecast",
                        "issued": o27.get("issued"), "days_at": "indices.outlook_27d.days",
                        "file": issue_url(col["o27_name"]) if col.get("o27_name") else None} if o27 else None,
        "ap": {"observed_at": "indices.ap.daily", "history_at": "history", "note": "Ap by day and the Kp, Ap and F10.7 "
               "history are already in this file and in history.json; they are not repeated here"},
        "density": {"state": "linked only",
                    "note": "No measured density is published here. One public product derived from measured orbit decay "
                            "is linked. A model's global mean is under density_model, apart from the measured values.",
                    "links": [{"name": "DragTrack (NASA GSFC, on CCMC iSWA)", "kind": "derived from measured orbit decay",
                               "url": DRAGTRACK}]},
        "density_model": model,
        "stale": stale}
    src = [("drao-f107", "National Research Council Canada, Dominion Radio Astrophysical Observatory (served by Natural Resources Canada)",
            "Government of Canada terms: reproduction for non-commercial purposes with title, author and source", DRAO_CREDIT, DRAO_PAGE, "drao"),
           ("lasp-f107-filtered", "Laboratory for Atmospheric and Space Physics (LASP), University of Colorado Boulder",
            "CC BY 4.0", LASP_CREDIT, LASP_PAGE, "lasp"),
           ("swpc-45day", "NOAA Space Weather Prediction Center", "US Government work, public domain",
            "NOAA Space Weather Prediction Center", F45_URL, "f45"),
           ("wam-ipe-density", "NOAA Space Weather Prediction Center (model run at NCEP)", "US Government work, public domain",
            DEN.CREDIT, DEN.PAGE, "wam")]
    cur.setdefault("sources", []).extend(
        {"id": i, "publisher": p, "licence": lic, "credit": c, "url": u, "fetched": col["fetched"].get(k), "stale": stale[i],
         "error": col["err"].get(k)} for i, p, lic, c, u, k in src)
    return cur


def day_block(col, day, kept=None):
    """The "drag" part of one UTC day's record, or None when nothing is held for the day."""
    d = _by_day(col).get(day)
    kept = kept if kept is not None else kept_issues(col.get("release_dir"))
    out = {}
    if d:
        out["f107"] = {"observatory": "Dominion Radio Astrophysical Observatory, Penticton", "kind": "measured",
                       "observed_sfu": (d["noon"] or {}).get("observed_sfu"), "adjusted_sfu": (d["noon"] or {}).get("adjusted_sfu"),
                       "determinations": d["determinations"], "filtered": d["filtered"]}
    if day in kept["45day"]:
        name, txt = kept["45day"][day]
        p = parse_45day(txt)
        if p:
            out["forecast_45d"] = {"kind": "forecast", "issued": p["issued"], "forecaster": p["forecaster"], "days": p["days"],
                                   "file": issue_url(name)}
    if day in kept["27day"]:
        name, txt = kept["27day"][day]
        rows = [{"day": datetime.strptime(f"{a} {b} {c}", "%Y %b %d").date().isoformat(), "f107": int(f), "ap": int(e), "kp_max": int(g)}
                for a, b, c, f, e, g in re.findall(r"^(\d{4}) (\w{3}) (\d{2})\s+(\d+)\s+(\d+)\s+(\d+)\s*$", txt, re.M)]
        if rows:
            out["outlook_27d"] = {"kind": "forecast", "issued": iso(issued_of(txt)), "days": rows, "file": issue_url(name)}
    runs = DEN.day_runs((col.get("wam") or {}).get("kept") or {}, day)
    if runs:
        out["density_model"] = {"kind": "model forecast", "label": DEN.LABEL, "unit": "kg/m3", "runs": runs}
    if out:
        out["sources"] = [s for s, k in (("drao-f107", "f107"), ("lasp-f107-filtered", "f107"), ("swpc-45day", "forecast_45d"),
                                         ("noaa-swpc", "outlook_27d"), ("wam-ipe-density", "density_model"))
                          if k in out and (s != "lasp-f107-filtered" or d["filtered"])]
    return out or None


def patch_days(out_dir, days, col):
    """Add "drag" to the day files this run rebuilt (days: their names). A finished day in the release is left alone."""
    if not col:
        return 0
    kept, n = kept_issues(col.get("release_dir")), 0
    for d in days:
        path = os.path.join(out_dir, "days", f"{d}.json")
        try:
            rec = json.load(open(path, encoding="utf-8"))
            blk = day_block(col, d, kept)
            if blk:
                rec["drag"] = blk
                json.dump(rec, open(path, "w", encoding="utf-8", newline="\n"), separators=(",", ":"))
                n += 1
        except Exception as e:  # noqa: BLE001
            print(f"::warning::swx_drag: {d} not patched: {e}")
    return n
