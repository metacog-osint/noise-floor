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

A source that fails is marked stale and its part is left out; nothing here raises. Standard library only.
"""
import json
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
READING = ("Many forecast arrivals are never observed. In a published check of 2010 to 2016 runs of this model, 121 "
           "predicted Earth arrivals were observed and 180 were not, and the mean absolute error of the observed ones "
           "was 10.4 hours (Wold et al. 2018, J. Space Weather Space Clim. 8, A17). 'No arrival listed' means NASA's "
           "catalogue has no shock record for the CME, which is not proof that nothing arrived.")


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
    """-> (raw, errors): raw["runs"], raw["shocks"], raw["swpc"]; a failed read is named in errors and left out."""
    span = f"startDate={now - timedelta(days=WINDOW_DAYS):%Y-%m-%d}&endDate={now + timedelta(days=1):%Y-%m-%d}"
    raw, errors = {}, {}
    for name, url in (("runs", f"{DONKI}WSAEnlilSimulations?{span}"), ("shocks", f"{DONKI}IPS?{span}&location=Earth"),
                      ("swpc", SWPC_ENLIL)):
        try:
            raw[name] = getter(url)
            if not isinstance(raw[name], list):
                raise ValueError("not a list")
        except Exception as e:  # noqa: BLE001
            raw.pop(name, None)
            errors[name] = str(e)[:200]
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
                       "open" if now <= arr + timedelta(hours=SPREAD_H) else "no arrival listed")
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
    out = {"label": LABEL, "research_note": RESEARCH, "reading": READING, "spread_basis": SPREAD_BASIS,
           "window_days": WINDOW_DAYS, "read": iso(now) if ok else None,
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


if __name__ == "__main__":
    _now = datetime.now(UTC).replace(microsecond=0)
    print(json.dumps(block(*fetch(_now), _now)[0], indent=1))
