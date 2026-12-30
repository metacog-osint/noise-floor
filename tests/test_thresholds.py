"""Boundary tests for the GNSS daily's fixed cuts: NACp 8 and 10 in pnt_daily, and in pnt_analysis the anomaly
limits (50 aircraft-hex-hours, 2-point floor, z >= 4) and the event tiers (25 and 10 points of excess).
Each test sits one step either side of a cut, so moving a cut or flipping < and <= fails it.
Run: python tests/test_thresholds.py   (or pytest)"""
import os
import sys

import h3

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
import pnt_analysis as A  # noqa: E402
import pnt_daily as P  # noqa: E402

DAY0 = 1760572800.0   # 2025-10-16T00:00:00Z
REGION = h3.latlng_to_cell(50.0, 10.0, A.REGION_RES)


def _score(nacp, nic=8):
    """One aircraft, one report an hour at cruise with the given NACp: (gross_bad, acc_bad) report counts."""
    det = {"version": 2, "nac_p": nacp, "nic": nic}
    trace = {"icao": "abc123", "timestamp": DAY0, "t": "A320",
             "trace": [[h * 3600.0, 50.0, 10.0, 35000, 450.0, 90.0, 0, 0, det if h == 0 else None, "adsb_icao", 35000,
                        None, None, None] for h in range(3)]}
    cells, meta, _ = P.score_trace(P.orjson.dumps(trace), DAY0)
    assert meta[0] == 3, meta
    return sum(c[P.G] for c in cells.values()), sum(c[P.A] for c in cells.values())


def test_nacp_cuts():
    assert (P.NACP_BAD, P.NACP_ACC) == (8, 10)
    assert _score(7) == (3, 3), "NACp 7 (EPU >= 0.05 NM) is gross-bad"
    assert _score(8) == (0, 3), "NACp 8 is not gross-bad, but is worse than 10 m"
    assert _score(9) == (0, 3)
    assert _score(10) == (0, 0), "NACp 10 meets 10 m"


def _found(excess):
    return {"region": REGION, "lat": 50.0, "lon": 10.0, "hour": 5, "measure": "gross",
            "share": 10.0 + excess, "baseline_median": 10.0}


def test_event_tier_cuts():
    for excess, tier in ((25.0, "major"), (24.9, "notable"), (10.0, "notable"), (9.9, "minor")):
        ev = A.anomaly_events([_found(excess)])
        assert len(ev) == 1 and ev[0]["tier"] == tier, (excess, ev)


def test_event_near_major_mark():
    for excess, near in ((19.9, False), (20.0, True), (24.9, True), (25.0, True), (30.0, True), (30.1, False), (9.0, False)):
        ev = A.anomaly_events([_found(excess)])
        assert ev[0]["near_mark"] is near, (excess, ev)


def _anomalies(today, baseline=(1000, 100), days=A.BASE_MIN_DAYS):
    """anomalies() for one region-hour: `today` and `baseline` are (aircraft, gross-bad), capable left empty."""
    bdays = [f"2025-10-{d:02d}" for d in range(1, days + 1)]
    saved = A.baseline_days, A.region_hours, A.flagged_hours, A.heavy_hours
    try:
        A.baseline_days = lambda day: bdays
        A.flagged_hours = lambda sb: set()
        A.heavy_hours = lambda day: None
        A.region_hours = lambda day, flags: {(REGION, 5): (today if day == "today" else baseline) + (0, 0)}
        return A.anomalies("today", lambda d: None)
    finally:
        A.baseline_days, A.region_hours, A.flagged_hours, A.heavy_hours = saved


def _hit(**kw):
    return [f["measure"] for f in _anomalies(**kw).get("anomalies", [])] == ["gross"]


def test_anomaly_floor():
    # Baseline 10.0% with no spread: the 2-point floor rules. Exactly 12.0% is not above it; one more aircraft is.
    assert not _hit(today=(100000, 12000))
    assert _hit(today=(100000, 12001))


def test_anomaly_min_sample():
    # The same 30% share against a 10% baseline: 49 aircraft-hex-hours are too few, 50 are enough.
    assert not _hit(today=(49, 15))
    assert _hit(today=(50, 15))


def test_anomaly_z_gate():
    # Baseline 0%: the rate floors at 0.5%, so 50 aircraft expect 0.25 bad. 2 bad (4%, above the floor) has
    # z 3.5 and fails; 3 bad has z 5.5 and passes.
    assert not _hit(today=(50, 2), baseline=(1000, 0))
    assert _hit(today=(50, 3), baseline=(1000, 0))


def test_anomaly_baseline_days():
    out = _anomalies(today=(1000, 500), days=A.BASE_MIN_DAYS - 1)
    assert "error" in out and "anomalies" not in out, out
    assert _hit(today=(1000, 500), days=A.BASE_MIN_DAYS)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("PASS", name)
