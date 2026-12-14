#!/usr/bin/env python3
"""swx_cme.py: forecast arrivals of coronal mass ejections (CMEs) at Earth, for the space weather file (key
cme_forecasts under contract nf-swx/1).

Every arrival time here is a model forecast and is labelled as one. An observed arrival is added beside a forecast only
when NASA's catalogue lists the shock at Earth, and the forecast is kept unchanged next to it.

Sources (registry/sources.csv):
  donki-enlil   WSA-ENLIL+Cone runs entered in NASA's DONKI catalogue by the Moon to Mars Space Weather Analysis
                Office: the predicted shock arrival at Earth and a range for the highest Kp. Research products, not
                the official forecast. The run record carries no spread; the office states "plus minus 7 hours" with
                each arrival time in its notifications (SPREAD_H). kp_90, kp_135 and kp_180 are the model's highest Kp
                for three assumed directions of the magnetic field (clock angles of 90, 135 and 180 degrees), because
                the model does not carry the CME's own magnetic field (Mays et al. 2015, Solar Physics 290, 1775).
  donki-events  DONKI's interplanetary shock records at Earth, set by the office's analysts from solar wind
                measurements at L1, often a day or more after the shock. No record is not "no arrival".
  swpc-enlil    NOAA SWPC's operational WSA-Enlil run at Earth (model output: speed, density and a CME tracer). SWPC's
                official forecast is its watches and 3-Day Forecast, which the space weather file carries elsewhere.

The record (cme-forecasts.json): every forecast is kept from the first run this collector read, with each later run
and, when NASA's catalogue lists one, the observed shock beside it. Entries are only ever added or completed, never
removed, so a forecast older than the catalogue read stays beside its outcome. The file lives in release
swx-data-history and is published at /data/swx/cme-forecasts.json. It is a list, not a score: no totals are computed.

A source that fails is marked stale and its part is left out; nothing here raises. Standard library only.
"""
import concurrent.futures
import json
import os
import subprocess
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

UTC = timezone.utc
DONKI = "https://ccmc.gsfc.nasa.gov/DONKI/WS/get/"          # the old kauai host stopped answering on 30 Sep 2026
SWPC_ENLIL = "https://services.swpc.noaa.gov/json/enlil_time_series.json"
UA = "noise-floor/1.0 (+https://noisefloor.theintelligence.company)"   # CCMC's server refuses "name (text)" client strings
WINDOW_DAYS = 30                 # DONKI refuses a range over 60 days
SPREAD_H = 7
LABEL = "Forecast CME arrivals at Earth: model forecasts, never observations"
RESEARCH = ("NASA research product, not an official forecast. NOAA's Space Weather Prediction Center is the United "
            "States Government official source for space weather forecasts.")
CREDIT = ("We acknowledge the Community Coordinated Modeling Center (CCMC) at Goddard Space Flight Center for the use of "
          "the DONKI, https://ccmc.gsfc.nasa.gov/tools/DONKI/. WSA-ENLIL+Cone runs and shock records are by the NASA "
          "Moon to Mars Space Weather Analysis Office.")
SPREAD_BASIS = ("The office states 'plus minus 7 hours' with each predicted arrival in its notifications; the run record "
                "itself carries no spread.")
READING = ("Many forecast arrivals are never observed. In a published check of this model's runs of March 2010 to "
           "December 2016, 121 predicted arrivals at Earth were matched to an observed arrival within 30 hours and 180 "
           "were not observed. For the 121, the mean absolute error of the arrival time was 10.4 hours, and the forecasts "
           "were 4.1 hours early on average. The authors note that runs holding several CMEs add some false alarms that "
           "are not real (Wold et al. 2018, J. Space Weather Space Clim. 8, A17). 'No arrival listed' means NASA's "
           "catalogue has no shock record for the CME, which is not proof that nothing arrived.")
READING_SOURCE = {"paper": "Wold, Mays, Taktakishvili, Jian, Odstrcil and MacNeice (2018), Verification of real-time "
                           "WSA-ENLIL+Cone simulations of CME arrival-time at the CCMC from 2010 to 2016, J. Space Weather "
                           "Space Clim. 8, A17, doi:10.1051/swsc/2018005",
                  "read_from": "https://arxiv.org/abs/1801.07818v1",
                  "note": "The figures were read from the authors' preprint (arXiv:1801.07818, version 1, table 3 and "
                          "section 4.1), because the journal's own page could not be read. The journal's abstract, as NASA's "
                          "report server carries it, gives the same 10.4 hours for the three places the paper checks "
                          "taken together (273 matched arrivals). The Earth counts have not been compared with the "
                          "printed text."}
REPO = os.environ.get("GITHUB_REPOSITORY", "metacog-osint/noise-floor")
SITE_URL = "https://noisefloor.theintelligence.company"
RECORD_NAME, RECORD_TAG = "cme-forecasts.json", "swx-data-history"
RECORD_URL = f"https://github.com/{REPO}/releases/download/{RECORD_TAG}/{RECORD_NAME}"
RECORD_NOTE = ("One entry per forecast, kept from the first run Noisefloor read. first_forecast is the earliest run that "
               "gave an arrival at Earth and never changes; forecast is the newest run; runs lists every run seen. observed "
               "is NASA's shock record at Earth when its catalogue lists one, with observed minus forecast in hours "
               "(negative: the shock came before the forecast time). Entries are added and completed, never removed. "
               "This is a list, not a score of the forecasters: no totals are computed here.")
NO_CME = "run names no CME; not matched"      # shock records are linked by CME, so such a run can have none beside it
READ_TIMEOUT = 9                 # seconds for each read; the three reads run side by side


def iso(t):
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if t else None


def ts(s):
    """'2026-12-13T16:00Z' or '2026-12-09T00:01:25' -> aware UTC datetime, or None."""
    try:
        s = str(s).strip().rstrip("Z")
        return datetime.strptime(s, "%Y-%m-%dT%H:%M:%S" if len(s) > 16 else "%Y-%m-%dT%H:%M").replace(tzinfo=UTC)
    except (TypeError, ValueError):
        return None


def _get(url, timeout=10):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=timeout) as r:
        return json.loads(r.read())


def fetch(now, getter=_get):
    """-> (raw, errors): raw["runs"], raw["shocks"], raw["swpc"]; a failed read is named in errors and left out.
    The three reads run side by side, each with READ_TIMEOUT, so a slow source costs one timeout, not three."""
    span = f"startDate={now - timedelta(days=WINDOW_DAYS):%Y-%m-%d}&endDate={now + timedelta(days=1):%Y-%m-%d}"
    raw, errors = {}, {}
    wanted = (("runs", f"{DONKI}WSAEnlilSimulations?{span}"), ("shocks", f"{DONKI}IPS?{span}&location=Earth"),
              ("swpc", SWPC_ENLIL))

    def one(url):
        got = getter(url, timeout=READ_TIMEOUT)
        if not isinstance(got, list):
            raise ValueError("not a list")
        return got
    with concurrent.futures.ThreadPoolExecutor(len(wanted)) as ex:
        jobs = [(name, ex.submit(one, url)) for name, url in wanted]
        for name, job in jobs:
            try:
                raw[name] = job.result()
            except Exception as e:  # noqa: BLE001
                errors[name] = (str(e) or type(e).__name__)[:200]
    return raw, errors


def _run(r):
    kps = [r.get(k) for k in ("kp_90", "kp_135", "kp_180") if r.get(k) is not None]
    return {"run": r.get("simulationID"), "run_completed": iso(ts(r.get("modelCompletionTime"))), "link": r.get("link"),
            "outer_boundary_au": r.get("au"), "predicted_arrival": iso(ts(r.get("estimatedShockArrivalTime"))),
            "impact": "glancing blow" if r.get("isEarthGB") else "minor impact" if r.get("isEarthMinorImpact") else
                      "impact" if r.get("estimatedShockArrivalTime") else None,
            "kp_range": {"min": min(kps), "max": max(kps), "by_clock_angle_deg": {k[3:]: r.get(k) for k in ("kp_90", "kp_135", "kp_180")}} if kps else None,
            "magnetopause_min_re": r.get("rmin_re"), "duration_h": r.get("estimatedDuration")}


def forecasts(runs, shocks, now):
    """One entry per set of CMEs that any run in the window sent to Earth: the newest run is the forecast, earlier runs
    are kept as earlier_runs (revisions, not an ensemble), and the shock record at Earth, when there is one, is observed."""
    groups = {}
    for r in runs or []:
        cmes = r.get("cmeInputs") or []
        key = "+".join(sorted(c.get("CMEID") or "" for c in cmes)) or r.get("simulationID")
        if key and ts(r.get("modelCompletionTime")):
            groups.setdefault(key, []).append(r)
    out = []
    for key, rs in groups.items():
        if not any(r.get("estimatedShockArrivalTime") for r in rs):
            continue
        rs.sort(key=lambda r: ts(r["modelCompletionTime"]))
        last, cmes = rs[-1], rs[-1].get("cmeInputs") or []
        ids = {c.get("CMEID") for c in cmes}
        seen = [s for c in cmes for s in c.get("ipsList") or [] if s.get("location") == "Earth"]
        seen += [s for s in shocks or [] if s.get("location") == "Earth" and ids & {e.get("activityID") for e in s.get("linkedEvents") or []}]
        seen = sorted((s for s in seen if ts(s.get("eventTime"))), key=lambda s: (ts(s["eventTime"]), not s.get("link")))
        f = dict(_run(last), id=key, kind="forecast", grade="research", source="donki-enlil", model="WSA-ENLIL+Cone",
                 by="NASA Moon to Mars Space Weather Analysis Office, run at the Community Coordinated Modeling Center",
                 cmes=[{"id": c.get("CMEID"), "start": iso(ts(c.get("cmeStartTime"))), "speed_km_s": c.get("speed"),
                        "half_angle_deg": c.get("halfAngle"), "lat_deg": c.get("latitude"), "lon_deg": c.get("longitude")} for c in cmes],
                 cmes_note="CME speed, width and direction are the analysts' measurements from coronagraph images, the model's inputs",
                 earlier_runs=[_run(r) for r in rs[:-1]], observed=None)
        arr = ts(last.get("estimatedShockArrivalTime"))
        f["spread_h"] = SPREAD_H if arr else None
        f["earliest"], f["latest"] = (iso(arr - timedelta(hours=SPREAD_H)), iso(arr + timedelta(hours=SPREAD_H))) if arr else (None, None)
        if seen:
            s, t = seen[0], ts(seen[0]["eventTime"])
            full = next((x for x in seen if x.get("activityID") == s.get("activityID") and x.get("link")), s)
            f["observed"] = {"arrival": iso(t), "kind": "observed", "source": "donki-events", "id": s.get("activityID"),
                             "link": full.get("link"), "recorded": iso(ts(full.get("submissionTime"))),
                             "instruments": sorted(i.get("displayName") for i in s.get("instruments") or [] if i.get("displayName")),
                             "observed_minus_forecast_h": round((t - arr).total_seconds() / 3600, 1) if arr else None}
        f["status"] = ("arrival observed" if seen else "latest run gives no arrival at Earth" if not arr else
                       "open" if now <= arr + timedelta(hours=SPREAD_H) else "no arrival listed" if cmes else NO_CME)
        out.append(f)
    return sorted(out, key=lambda f: f["predicted_arrival"] or f["run_completed"])


def swpc_run(rows, now):
    """NOAA SWPC's operational WSA-Enlil run at Earth -> what the model run holds from now on, by UTC day."""
    rows = sorted((r for r in rows or [] if ts(r.get("time_tag"))), key=lambda r: r["time_tag"])
    if not rows:
        return None
    fut = [r for r in rows if ts(r["time_tag"]) >= now]
    days = {}
    for r in fut:
        d = days.setdefault(r["time_tag"][:10], {"day": r["time_tag"][:10], "speed_max_km_s": None, "density_max_cm3": None})
        for k, src, nd in (("speed_max_km_s", "v_r", 0), ("density_max_cm3", "earth_particles_per_cm3", 1)):
            if r.get(src) is not None and (d[k] is None or r[src] > d[k]):
                d[k] = round(r[src], nd)
    tracer = [r for r in fut if isinstance(r.get("cloud"), (int, float)) and r["cloud"] > 0]
    return {"kind": "forecast", "grade": "operational model run", "source": "swpc-enlil", "model": "WSA-Enlil",
            "by": "NOAA Space Weather Prediction Center", "run_from": iso(ts(rows[0]["time_tag"])), "run_to": iso(ts(rows[-1]["time_tag"])),
            "cme_in_run": any(r.get("cloud") is not None for r in rows),
            "cme_tracer_first_at_earth": iso(ts(tracer[0]["time_tag"])) if tracer else None,
            "daily": list(days.values()),
            "note": "Modelled solar wind at Earth, not a measurement. cme_in_run is true when the run file carries the model's "
                    "CME tracer (cloud); a run without it models the background wind only. The tracer time is the first "
                    "step from now on with the tracer above zero; that reading has not yet been checked on a run with a CME. "
                    "The model gives no southward field, so it says nothing about storm strength. NOAA's official forecast "
                    "is its watches and 3-Day Forecast (alerts and scales.G.forecast in this file)."}


def block(raw, errors, now):
    """-> (the cme_forecasts block, its entries for sources[])."""
    ok = "runs" in raw
    fc = forecasts(raw.get("runs"), raw.get("shocks"), now) if ok else []
    out = {"label": LABEL, "research_note": RESEARCH, "reading": READING, "reading_source": READING_SOURCE,
           "spread_basis": SPREAD_BASIS, "window_days": WINDOW_DAYS, "read": iso(now) if ok else None,
           "open": [f for f in fc if f["status"] == "open"],
           "closed": [f for f in reversed(fc) if f["status"] != "open"],
           "noaa_model_run": swpc_run(raw.get("swpc"), now) if "swpc" in raw else None}
    if not ok:
        out["state"] = "NASA's catalogue was not read this run; an empty list is not 'no arrival forecast'"
    elif "shocks" not in raw:
        out["state"] = "NASA's shock records were not read this run; observed arrivals may be missing"
    src = [{"id": i, "publisher": p, "licence": "US Government work; no licence stated; CCMC asks for acknowledgement",
            "credit": CREDIT, "url": "https://ccmc.gsfc.nasa.gov/tools/DONKI/", "fetched": iso(now) if n in raw else None,
            "stale": n not in raw, "error": errors.get(n)}
           for i, p, n in (("donki-enlil", "NASA Moon to Mars Space Weather Analysis Office (WSA-ENLIL+Cone runs in DONKI, hosted by CCMC)", "runs"),
                           ("donki-events", "NASA Moon to Mars Space Weather Analysis Office (DONKI event catalogue, hosted by CCMC)", "shocks"))]
    src.append({"id": "swpc-enlil", "publisher": "NOAA Space Weather Prediction Center (WSA-Enlil)", "licence": "US Government work, public domain",
                "credit": "NOAA Space Weather Prediction Center", "url": "https://www.swpc.noaa.gov/products/wsa-enlil-solar-wind-prediction",
                "fetched": iso(now) if "swpc" in raw else None, "stale": "swpc" not in raw, "error": errors.get("swpc")})
    return out, src


# ---- the kept record: every forecast beside what was observed, from the first run read
RUN_KEYS = ("run", "run_completed", "predicted_arrival", "impact", "kp_range", "link")


def _slim(r):
    return {k: r.get(k) for k in RUN_KEYS}


def _minus(observed, run):
    """Observed arrival minus a run's predicted arrival, in hours, or None."""
    a, b = ts((observed or {}).get("arrival")), ts((run or {}).get("predicted_arrival"))
    return round((a - b).total_seconds() / 3600, 1) if a and b else None


def _join(a, b):
    """Two kept copies of one entry -> one: every run of both, the earlier first sight, an observed arrival if either
    has one. Nothing a copy holds is dropped."""
    if not a or not b:
        return dict(a or b)
    old, new = (a, b) if (a.get("first_seen") or "") <= (b.get("first_seen") or "") else (b, a)
    late = a if (a.get("updated") or "") >= (b.get("updated") or "") else b
    out = dict(late)
    runs = {r.get("run"): r for r in (old.get("runs") or []) + (new.get("runs") or []) + (late.get("runs") or [])}
    out["runs"] = sorted(runs.values(), key=lambda r: r.get("run_completed") or "")
    out["first_seen"], out["first_forecast"] = old.get("first_seen"), old.get("first_forecast") or new.get("first_forecast")
    out["observed"] = late.get("observed") or a.get("observed") or b.get("observed")
    return out


def record_entries(kept, block_, now):
    """kept: the entries already in the record, by id. block_: this run's cme_forecasts block. -> the new entries by id.
    Every kept entry stays; an entry in this run's block is added or completed. An entry changes only when NASA's
    catalogue changed, and then carries the time in updated."""
    out = {k: dict(v) for k, v in (kept or {}).items()}
    for f in (block_.get("open") or []) + (block_.get("closed") or []):
        old = out.get(f["id"]) or {}
        e = dict(old) if old else {"id": f["id"], "kind": "forecast", "grade": f.get("grade"), "source": f.get("source"),
                                   "first_seen": iso(now), "first_forecast": None}
        runs = {r.get("run"): r for r in old.get("runs") or []}
        for r in (f.get("earlier_runs") or []) + [f]:
            runs[r.get("run")] = _slim(r)
        e["runs"] = sorted(runs.values(), key=lambda r: r.get("run_completed") or "")
        if not e.get("first_forecast"):
            e["first_forecast"] = next((r for r in e["runs"] if r.get("predicted_arrival")), None)
        e["forecast"] = dict(_slim(f), spread_h=f.get("spread_h"), earliest=f.get("earliest"), latest=f.get("latest"))
        e["cmes"] = [{"id": c.get("id"), "start": c.get("start")} for c in f.get("cmes") or []]
        seen = f.get("observed") or old.get("observed")
        if seen:
            seen = dict(seen, observed_minus_forecast_h=_minus(seen, e["forecast"]) if e["forecast"].get("predicted_arrival")
                        else seen.get("observed_minus_forecast_h"),
                        observed_minus_first_forecast_h=_minus(seen, e["first_forecast"]))
        e["observed"] = seen or None
        e["status"] = "arrival observed" if seen else f.get("status")
        if {k: v for k, v in e.items() if k != "updated"} != {k: v for k, v in old.items() if k != "updated"}:
            e["updated"] = iso(now)
        out[e["id"]] = e
    for e in out.values():          # a forecast that left the catalogue read while open: its window has closed since
        late = ts((e.get("forecast") or {}).get("latest"))
        if e.get("status") == "open" and late and now > late and not e.get("observed"):
            e["status"], e["updated"] = ("no arrival listed" if e.get("cmes") else NO_CME), iso(now)
    return out


def record_file(entries, now):
    rows = sorted(entries.values(), key=lambda e: ((e.get("first_forecast") or {}).get("predicted_arrival") or e.get("first_seen") or ""),
                  reverse=True)
    firsts = sorted(e["first_seen"] for e in rows if e.get("first_seen"))
    return {"contract": "nf-swx/1", "generated": iso(now), "label": LABEL, "research_note": RESEARCH, "reading": READING,
            "reading_source": READING_SOURCE, "spread_basis": SPREAD_BASIS, "note": RECORD_NOTE,
            "kept_from": firsts[0] if firsts else None, "credit": CREDIT, "sources": ["donki-enlil", "donki-events"],
            "forecasts": rows}


def _entries(doc):
    return {e["id"]: e for e in (doc or {}).get("forecasts") or [] if isinstance(e, dict) and e.get("id")}


def _kept_in_release(getter=_get):
    """The record as the release holds it -> (entries by id, known). known is False when it could not be read, and then
    nothing is sent to the release this run. A release with no such file yet is known and empty."""
    try:
        return _entries(getter(RECORD_URL, timeout=6)), True
    except urllib.error.HTTPError as e:
        return {}, e.code == 404
    except Exception:  # noqa: BLE001
        return {}, False


def _send(path):
    if subprocess.run(["gh", "release", "view", RECORD_TAG, "-R", REPO], capture_output=True).returncode != 0:
        subprocess.run(["gh", "release", "create", RECORD_TAG, "-R", REPO, "--title", "Space weather history", "--notes",
                        "Space weather files kept over time.", "--latest=false"], check=True, capture_output=True)
    subprocess.run(["gh", "release", "upload", RECORD_TAG, path, "-R", REPO, "--clobber"], check=True, capture_output=True)


def keep_record(release_dir, block_, now, upload=False, getter=_get, send=_send):
    """Bring the record up to date -> the record file's dict. The copy in release_dir and the copy in the release are
    joined first, so an older cached copy can never shorten the record. Sent to the release only when it changed, the
    release's copy was read, and no entry of that copy is missing."""
    path = os.path.join(release_dir or "", RECORD_NAME)
    try:
        local = _entries(json.load(open(path, encoding="utf-8")))
    except Exception:  # noqa: BLE001
        local = {}
    remote, known = _kept_in_release(getter)
    kept = {k: _join(local.get(k), remote.get(k)) for k in set(local) | set(remote)}
    entries = record_entries(kept, block_, now) if block_.get("read") else kept
    doc = record_file(entries, now)
    if release_dir:
        os.makedirs(release_dir, exist_ok=True)
        json.dump(doc, open(path, "w", encoding="utf-8", newline="\n"), separators=(",", ":"))
    if upload and release_dir and entries != remote:
        if not known:
            print("::warning::swx_cme: the kept record could not be read from the release; nothing sent this run")
        elif set(remote) - set(entries):
            print("::warning::swx_cme: the new record would drop entries; nothing sent")
        else:
            try:
                send(path)
            except Exception as e:  # noqa: BLE001
                print(f"::warning::swx_cme: record not sent to the release: {str(e)[:200]}")
    return doc


def attach(cur, release_dir, site_dir, now, upload=False, raw=None, getter=_get, send=_send):
    """Add cme_forecasts and its sources to the current file's dict, keep the record and write it under site_dir as
    data/swx/cme-forecasts.json. With raw (swx_now's --raw folder) nothing is read and the key is left out.
    -> the block, or None. Never raises."""
    if raw:
        return None
    try:
        t0 = time.monotonic()
        got, errors = fetch(now, getter)
        out, sources = block(got, errors, now)
        try:
            doc = keep_record(release_dir, out, now, upload, getter, send)
            dest = os.path.join(site_dir, "data", "swx")
            os.makedirs(dest, exist_ok=True)
            json.dump(doc, open(os.path.join(dest, RECORD_NAME), "w", encoding="utf-8", newline="\n"), separators=(",", ":"))
            out["record"] = {"file": f"{SITE_URL}/data/swx/{RECORD_NAME}", "kept_from": doc["kept_from"],
                             "forecasts": len(doc["forecasts"]),
                             "note": "Every forecast read since kept_from beside the arrival NASA's catalogue lists, if any"}
        except Exception as e:  # noqa: BLE001
            print(f"::warning::swx_cme: record not kept this run: {(str(e) or type(e).__name__)[:200]}")
        cur["cme_forecasts"] = out
        cur.setdefault("sources", []).extend(sources)
        print(f"swx_cme: {len(out['open'])} open, {len(out['closed'])} closed forecasts in {time.monotonic() - t0:.1f} s"
              + (f"; not read: {', '.join(sorted(errors))}" if errors else ""))
        for name, err in errors.items():
            print(f"::warning::swx_cme: {name}: {err}")
        return out
    except Exception as e:  # noqa: BLE001
        print(f"::warning::swx_cme: left out of this run: {(str(e) or type(e).__name__)[:200]}")
        return None


if __name__ == "__main__":
    _now = datetime.now(UTC).replace(microsecond=0)
    print(json.dumps(block(*fetch(_now), _now)[0], indent=1))
