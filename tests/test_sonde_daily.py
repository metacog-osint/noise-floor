"""Offline tests for tools/sonde_daily.py: the physical tests, fix-loss gaps, spoof episodes and points, the ADS-B
match, the nominal sounding, and that receiver fields never survive. No network."""
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import sonde_daily as S  # noqa: E402
import contracts  # noqa: E402

T0 = datetime(2026, 12, 13, 11, 30, tzinfo=timezone.utc)


def frame(i, lat, lon, alt, sats=9, temp=None, pressure=None, typ="RS41", t=None):
    t = t if t is not None else T0 + timedelta(seconds=i)
    return {"frame": i, "datetime": t.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "lat": lat, "lon": lon, "alt": alt,
            "sats": sats, "temp": temp, "pressure": pressure, "type": typ}


def climb(n, lat=54.88, lon=23.84, rate=5.0, drift=0.0002, start=0, alt0=300.0, sats=9):
    """A plausible climb: rate m/s, drifting east, pressure matching the GPS altitude."""
    out = []
    for k in range(n):
        alt = alt0 + rate * k
        p = 1013.25 * (1 - 2.25577e-5 * alt) ** 5.25588 if alt < 11000 else 226.321 * 2.718281828 ** (-(alt - 11000) / 6341.6)
        out.append(frame(start + k, lat, lon + drift * k / 10, alt, sats=sats, temp=15 - 0.0065 * min(alt, 11000),
                         pressure=p))
    return out


def test_pressure_alt():
    assert S.pressure_alt(1013.25) == 0
    assert abs(S.pressure_alt(226.321) - 11000) < 1
    assert abs(S.pressure_alt(54.7489) - 20000) < 1
    assert S.pressure_alt(None) is None and S.pressure_alt(0) is None


def test_physics():
    assert S.physics({"alt": 32014, "pressure": 568.35}) == ["pressure"]            # Kaunas, 9 Dec 2026
    assert S.physics({"alt": 780, "temp": -73.3}) == ["cold_low"]                   # Abu Dhabi, 8 Dec 2026 00Z
    assert S.physics({"alt": 11425, "temp": 12.2}) == ["warm_high"]                 # Abu Dhabi, 8 Dec 2026 12Z
    assert S.physics({"alt": 15785, "temp": -60.0, "pressure": 124.86}) == []       # a true high frame


def test_nominal():
    assert S.nominal("2026-12-12T23:16:00Z") == ("2026-12-13", 0)
    assert S.nominal("2026-12-13T11:03:00Z") == ("2026-12-13", 12)
    assert S.nominal("2026-12-13T05:20:00Z") == ("2026-12-13", 6)


def test_summary_flags():
    ok = [frame(0, 50.2, -5.3, 1121, 8), frame(1, 50.1, -4.5, 25219, 9, -72.0, t=T0 + timedelta(minutes=79)),
          frame(2, 50.1, -4.1, 176, 9, 9.6, t=T0 + timedelta(minutes=111))]
    assert S.summary_flags(ok) == []
    low = [dict(f) for f in ok]
    low[1]["sats"] = 4
    assert S.summary_flags(low) == ["low_sats"]
    jump = [frame(0, 54.88, 23.85, 711, 8), frame(1, 54.467, 24.335, 15785, 4, -60.0, 124.86, t=T0 + timedelta(minutes=39)),
            frame(2, 54.735, 31.91, 4111, 4, -56.0, 166.19, t=T0 + timedelta(minutes=76))]  # Kaunas, 13 Dec 2026
    assert S.summary_flags(jump) == ["jump", "low_sats", "pressure"]
    m10 = [dict(f, type="M10", sats=3) for f in ok]
    assert "low_sats" not in S.summary_flags(m10)                                   # other scales: no sats test


def test_fix_loss():
    a = climb(400)
    for f in a[-20:]:
        f["sats"] = 5
    b = climb(400, start=500, alt0=a[-1]["alt"] + 500)
    for k, f in enumerate(b):
        f["datetime"] = (T0 + timedelta(seconds=500 + k)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    loss = S.fix_losses(a + b)
    assert len(loss) == 1 and loss[0]["seconds"] == 101 and loss[0]["onset_from"] == "pressure"
    assert abs(loss[0]["onset_alt_m"] - a[-1]["alt"]) < 50
    # a gap entered with good satellites is a receiver gap, not a fix loss
    for f in a[-20:]:
        f["sats"] = 9
    assert S.fix_losses(a + b) == []
    # gaps in the descent, after the burst, are not counted
    c = climb(400) + [dict(f, alt=2000 - k, pressure=800, sats=9) for k, f in enumerate(climb(100, start=400))]
    for k, f in enumerate(c[400:]):
        f["datetime"] = (T0 + timedelta(seconds=400 + k + (60 if k >= 50 else 0))).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    c[449]["sats"] = 4
    assert S.fix_losses(c) == []
    # a gap that starts at the highest frame, entered with 4 satellites, is a fix loss (Kaunas, 8 Dec 2026)
    d = climb(400) + climb(100, start=700, alt0=2300)
    for k, f in enumerate(d[400:]):
        f["datetime"] = (T0 + timedelta(seconds=700 + k)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    d[399]["sats"] = 4
    assert len(S.fix_losses(d)) == 1


def test_spoof_episode_frozen_and_pressure():
    a = climb(600)
    # the fix comes back frozen at the point it was lost while pressure keeps falling (Kaunas, 13 Dec 2026)
    last = a[-1]
    frozen = []
    for k in range(120):
        f = climb(1, start=600 + k, alt0=last["alt"] + 5 * (k + 1))[0]
        f.update(lat=last["lat"], lon=last["lon"], alt=last["alt"])
        frozen.append(f)
    eps = S.episodes(a + frozen)
    assert len(eps) == 1
    e = eps[0]
    assert e["frames"] >= 60 and "frozen" in e["kinds"]
    assert len(e["points"]) == 1 and abs(e["points"][0]["lat"] - last["lat"]) < 1e-6
    assert e["before"] is not None


def test_held_vs_displaced():
    a = climb(600)
    last = a[-1]
    frozen = []
    for k in range(120):
        f = climb(1, start=600 + k, alt0=last["alt"] + 5 * (k + 1))[0]
        f.update(lat=last["lat"], lon=last["lon"], alt=last["alt"])
        frozen.append(f)
    e = S.episodes(a + frozen)[0]
    assert e["type"] == "held" and e["points"][0]["held"] and e["displacement_km"] < 1
    # the same, but told it is 400 km east at 1 km height in stratospheric cold (Kaunas to Smolensk, 13 Dec 2026)
    moved = []
    for k in range(120):
        f = climb(1, start=600 + k, alt0=last["alt"] + 5 * (k + 1))[0]
        f.update(lat=54.70, lon=31.90, alt=980, temp=-56.0)
        moved.append(f)
    e = S.episodes(a + moved)[0]
    assert e["type"] == "spoofed" and e["displacement_km"] > 400 and not e["points"][0]["held"]
    site = {"id": "26629", "name": "Kaunas", "area": "Baltic", "role": "watch"}
    rec = {"summary": [a[0], a[-1], moved[-1]]}
    r = S.flight_record("K", rec, site, a + frozen)
    assert r["class"] == "jammed" and r["jammed"] and not r["spoofed"]
    r = S.flight_record("K", rec, site, a + moved, clusters=[{"day": "2026-12-13", "lat": 54.705, "lon": 31.905,
                                                             "first": "2026-12-13T12:30:00Z", "last": "2026-12-13T14:00:00Z"}])
    assert r["class"] == "spoofed" and r["spoofing"][0]["points"][0]["adsb"]["matched"]
    # frozen first, then moved, in one episode (Kaunas 13 Dec 2026): the median sits on the frozen stretch, but the
    # displacement reported is the farthest point not held
    both = []
    for k in range(240):
        f = climb(1, start=600 + k, alt0=last["alt"] + 5 * (k + 1))[0]
        if k < 150:
            f.update(lat=last["lat"], lon=last["lon"], alt=last["alt"])
        else:
            f.update(lat=54.70, lon=31.90, alt=980, temp=-56.0)
        both.append(f)
    es = S.episodes(a + both)
    assert len(es) == 1 and es[0]["type"] == "spoofed", es
    assert S.km(es[0]["before"][0], es[0]["before"][1], *es[0]["false_at"]) < 5 and es[0]["displacement_km"] > 400


def test_burst_and_launch_gaps_ignored():
    a = climb(400)
    a[-1]["sats"] = 4
    b = climb(50, start=460, alt0=a[-1]["alt"] - 100)      # 60 s gap at the burst, then descending
    for k, f in enumerate(b):
        f["alt"] = a[-1]["alt"] - 100 - 20 * k
        f["pressure"] = a[-1]["pressure"] * (1 + 0.002 * (k + 1))
    assert S.fix_losses(a + b) == []
    c = climb(400, start=0, alt0=100)
    c[100]["sats"] = 4                                       # a gap at 600 m: the launch
    for k, f in enumerate(c[101:]):
        f["datetime"] = (T0 + timedelta(seconds=160 + k)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    assert S.fix_losses(c) == []


def test_match_prefers_same_time():
    p = {"lat": 54.70, "lon": 31.90, "first": "2026-12-13T13:00:00Z"}
    old = {"day": "2026-12-12", "lat": 54.70, "lon": 31.90, "first": "2026-12-12T01:00:00Z", "last": "2026-12-12T03:00:00Z"}
    new = {"day": "2026-12-13", "lat": 54.705, "lon": 31.905, "first": "2026-12-13T13:35:00Z", "last": "2026-12-13T16:00:00Z"}
    m = S.match(p, [old, new])
    assert m["cluster_day"] == "2026-12-13" and m["lead_min"] == 35


def test_no_episode_on_clean_climb():
    assert S.episodes(climb(2000)) == []


def test_match():
    p = {"lat": 24.45, "lon": 54.65, "first": "2026-12-14T12:00:00Z"}
    near = {"day": "2026-12-14", "lat": 24.452, "lon": 54.652, "first": "2026-12-14T12:35:00Z", "episodes": 5,
            "aircraft": 5}
    far = {"day": "2026-12-14", "lat": 31.71, "lon": 35.99, "first": "2026-12-14T01:00:00Z"}
    m = S.match(p, [far, near])
    assert m["matched"] and m["dist_km"] < 1 and m["lead_min"] == 35
    assert not S.match(p, [far])["matched"]
    assert S.match(p, []) is None


def test_reduce_track_drops_receiver_fields():
    recs = [dict(frame(1, 1.0, 2.0, 100), uploader_callsign="X", uploader_position="1,2", snr=7.9, rssi=-90,
                 time_received="t", software_name="auto_rx"),
            dict(frame(1, 1.0, 2.0, 100), uploader_callsign="Y", temp=-3.0),
            dict(frame(0, 1.0, 2.0, 90), uploader_callsign="Z")]
    out = S.reduce_track(recs)
    assert [f["frame"] for f in out] == [0, 1] and out[1]["temp"] == -3.0
    for f in out:
        assert not set(f) & S.DROP


def test_flight_record_classes():
    site = {"id": "26629", "name": "Kaunas", "area": "Baltic", "role": "watch", "country": "LT"}
    s = [frame(0, 54.88, 23.85, 711, 8), frame(1, 54.47, 24.33, 25000, 9, -60.0, t=T0 + timedelta(minutes=80)),
         frame(2, 54.7, 24.9, 300, 9, 1.0, t=T0 + timedelta(minutes=110))]
    rec = {"summary": s}
    assert S.flight_record("A1", rec, site)["class"] == "clean"
    assert S.flight_record("A1", rec, site, frames=climb(100))["class"] == "unusable"
    assert S.flight_record("A1", rec, site, frames=climb(2000))["class"] == "clean"


def test_run_day_offline():
    """run_day with SondeHub and the releases faked: two sites, one clean flight, one flagged without a track."""
    class A:
        targets, cache, no_tracks, pause = None, None, True, 0
    s_ok = [frame(0, 50.2, -5.3, 1121, 8, t=T0 - timedelta(hours=12)),
            frame(1, 50.1, -4.5, 25219, 9, -72.0, t=T0 - timedelta(hours=11)),
            frame(2, 50.1, -4.1, 176, 9, 9.6, t=T0 - timedelta(hours=10, minutes=30))]
    s_bad = [dict(f) for f in s_ok]
    s_bad[1]["sats"] = 4

    def fetch(url, **kw):
        if "spoof-targets" in url:
            return {"clusters": [{"lat": 1, "lon": 2, "first": "2026-12-13T00:00:00Z"}]}
        if "launchsite=03808" in url:
            return {"radiosondes": {"C1": {"launchsite": "03808", "summary": s_ok}}}
        return {"radiosondes": {"K1": {"launchsite": "26629", "summary": s_bad}}}
    sites = [{"id": "03808", "name": "Camborne", "area": "Control", "role": "control"},
             {"id": "26629", "name": "Kaunas", "area": "Baltic", "role": "watch"}]
    doc = S.run_day("2026-12-13", sites, A, fetch=fetch, log=lambda *x: None)
    assert doc["counts"]["flights"] == 2 and doc["counts"]["clean"] == 1 and doc["counts"]["flagged"] == 1
    assert doc["licence"].startswith("CC BY-SA") and doc["counts"]["adsb_clusters_read"] == 3

    # a site refused on the first pass is read again at the end of the run
    calls = {"n": 0}

    def flaky(url, **kw):
        if "launchsite=26629" in url:
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("HTTP Error 429: Too Many Requests")
        return fetch(url, **kw)
    A.retry_wait = 0
    doc = S.run_day("2026-12-13", sites, A, fetch=flaky, log=lambda *x: None)
    assert calls["n"] == 2 and doc["counts"]["flights"] == 2 and doc["problems"] == []
    assert [s["flights"] for s in doc["sites"]] == [1, 1] and doc["sites"][1]["area"] == "Baltic"

    def down(url, **kw):
        if "launchsite=26629" in url:
            raise RuntimeError("HTTP Error 429: Too Many Requests")
        return fetch(url, **kw)
    doc = S.run_day("2026-12-13", sites, A, fetch=down, log=lambda *x: None)
    assert doc["counts"]["flights"] == 1 and doc["sites"][1]["flights"] is None
    assert len(doc["problems"]) == 1 and "again after a wait" in doc["problems"][0]


def test_contract():
    """The fields other programs read (registry/contracts.json), on a day still under way with one flight that lost its fix
    and was then given a false position, and one that needed no track."""
    class A:
        targets, cache, no_tracks, pause = None, None, False, 0
    t0 = T0 - timedelta(hours=12)
    up = climb(600)
    for f in up[-20:]:
        f["sats"] = 5
    false = [dict(climb(1, start=700 + k, alt0=up[-1]["alt"] + 5 * (100 + k))[0], lat=54.70, lon=31.90, alt=980, temp=-56.0)
             for k in range(120)]
    clean = [frame(0, 50.2, -5.3, 1121, 8, t=t0), frame(1, 50.1, -4.5, 25219, 9, -72.0, t=t0 + timedelta(hours=1)),
             frame(2, 50.1, -4.1, 176, 9, 9.6, t=t0 + timedelta(minutes=90))]
    flagged = [dict(clean[0]), dict(clean[1], sats=4), dict(clean[2])]

    def fetch(url, **kw):
        if "spoof-targets" in url:
            return {"clusters": []}
        one = "launchsite=03808" in url
        return {"radiosondes": {"C1": {"launchsite": "03808", "summary": clean}} if one else
                {"K1": {"launchsite": "26629", "summary": flagged}}}
    sites = [{"id": "03808", "name": "Camborne", "area": "Control", "role": "control", "country": "GB"},
             {"id": "26629", "name": "Kaunas", "area": "Baltic", "role": "watch", "country": "LT"}]
    real, S.track = S.track, lambda *a, **k: up + false
    try:
        doc = S.run_day("2026-12-13", sites, A, fetch=fetch, log=lambda *x: None, now=T0 + timedelta(hours=12))
    finally:
        S.track = real
    f = {x["site"]: x for x in doc["flights"]}["26629"]
    assert doc["partial"] is True and f["fix_loss"] and f["spoofed"] is True, f
    contracts.check("sonde", doc)


def test_same_day():
    """Today's partial file: landed flights only; the gate remakes a partial file once its day is over."""
    from datetime import date
    now = datetime(2026, 12, 13, 13, 50, tzinfo=timezone.utc)
    assert S.days_from([], now.date(), now) == ["2026-12-12", "2026-12-13"]
    assert S.days_from([], now.date(), now.replace(hour=6)) == ["2026-12-12"]

    class A:
        targets, cache, no_tracks, pause = None, None, True, 0
    landed = [frame(0, 50.2, -5.3, 1121, 8, t=now - timedelta(hours=2, minutes=40)),
              frame(1, 50.1, -4.5, 25219, 9, -72.0, t=now - timedelta(hours=1, minutes=40)),
              frame(2, 50.1, -4.1, 176, 9, 9.6, t=now - timedelta(hours=1, minutes=10))]
    up = [frame(0, 50.2, -5.3, 1121, 8, t=now - timedelta(minutes=50)),
          frame(1, 50.1, -4.5, 15219, 9, -52.0, t=now - timedelta(minutes=5)),
          frame(2, 50.1, -4.5, 15219, 9, -52.0, t=now - timedelta(minutes=5))]

    def fetch(url, **kw):
        if "spoof-targets" in url:
            return {"clusters": []}
        return {"radiosondes": {"C1": {"launchsite": "03808", "summary": landed}, "C2": {"launchsite": "03808", "summary": up}}}
    sites = [{"id": "03808", "name": "Camborne", "area": "Control", "role": "control"}]
    doc = S.run_day("2026-12-13", sites, A, fetch=fetch, log=lambda *x: None, now=now)
    assert doc["partial"] and doc["through"] == "2026-12-13T13:50:00Z"
    assert doc["counts"]["flights"] == 1 and doc["counts"]["in_flight"] == 1
    full = S.run_day("2026-12-13", sites, A, fetch=fetch, log=lambda *x: None, now=now + timedelta(days=1))
    assert not full["partial"] and full["through"] is None and full["counts"]["flights"] == 2
    today = date(2026, 12, 13)
    assert S.done(full, "2026-12-13", today) and not S.done(None, "2026-12-13", today)
    assert S.done(doc, "2026-12-13", today)                                  # today, made after 13:30: stop
    assert not S.done({**doc, "through": "2026-12-13T12:10:00Z"}, "2026-12-13", today)   # before the 12Z flights landed
    assert not S.done(doc, "2026-12-13", date(2026, 12, 14))                 # next morning: make the whole day


def test_cache_roundtrip():
    d = tempfile.mkdtemp()
    calls = []

    def fetch(url, **kw):
        calls.append(url)
        return [dict(frame(0, 1.0, 2.0, 100), uploader_callsign="X")]
    a = S.track("Q1", d, fetch)
    b = S.track("Q1", d, fetch)
    assert a == b and len(calls) == 1 and "uploader_callsign" not in a[0]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
