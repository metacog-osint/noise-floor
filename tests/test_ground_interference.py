#!/usr/bin/env python3
"""Tests for tools/ground_interference.py (the L1-drop pilot). Plain script: python tests/test_ground_interference.py"""
import gzip
import json
import os
import sys
from datetime import date, timedelta

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import ground_interference as GI  # noqa: E402

FIX = os.path.join(ROOT, "tests", "fixtures", "bshm_cn0_profiles.json.gz")


def flat(level=45.0, sats=8):
    return {k: (np.full(GI.NBIN, level + (3.0 if k.endswith("5") else 0.0)), np.full(GI.NBIN, sats)) for k in GI.KEYS}


def test_synthetic_classes():
    prev = [(k, flat()) for k in range(1, 8)]
    cur = flat()
    # L1 down 10 dB on both constellations for 60 bins (5 h) while L5 holds
    for k in ("G1", "E1"):
        cur[k][0][60:120] -= 10
    # every band down for 12 bins (an outage or a fault)
    for k in GI.KEYS:
        cur[k][1][200:212] = 0
        cur[k][0][200:212] = np.nan
    # a short drop of 5 bins: no episode
    for k in ("G1", "E1"):
        cur[k][0][250:255] -= 10
    r = GI.station_result("TEST00XXX", cur, prev, "2026-12-10")
    eps = r["episodes"]
    assert [(e["class"], e["start"], e["end"], e["bins"]) for e in eps] == [
        ("l1-only", "2026-12-10T05:00Z", "2026-12-10T10:00Z", 60),
        ("all-bands", "2026-12-10T16:40Z", "2026-12-10T17:40Z", 12)], eps
    assert eps[0]["l1_drop_db"] == -10.0 and eps[0]["l5_change_db"] == 0.0 and eps[0]["station"] == "TEST00XXX"
    assert r["bins"]["l1_only"] == 65 and r["reference_days"] == 7


def test_same_constellation_rule():
    """Galileo's E1 and E5a both sag (its reference wanders) while GPS L1 is only a little down and GPS L5 holds:
    no l1-only bin (the Cape Verde case of 13 Dec 2026)."""
    prev = [(k, flat()) for k in range(1, 8)]
    cur = flat()
    cur["E1"][0][100:130] -= 4
    cur["E5"][0][100:130] -= 4
    cur["G1"][0][100:130] -= 1.5
    st, _ = GI.classify(cur, GI.reference(prev))
    assert not (st == "l1-only").any()
    # GPS L1 normal while Galileo E1 drops alone: nothing either
    cur = flat()
    cur["E1"][0][100:130] -= 6
    st, _ = GI.classify(cur, GI.reference(prev))
    assert not (st == "l1-only").any()


def test_reference_needs_days_and_shift():
    a = np.arange(GI.NBIN, dtype=float)
    s = GI.shifted(a, 7)
    k = round(7 * GI.SHIFT_S / 300)
    assert k == 6 and s[0] == k and np.isnan(s[-1]) and s[GI.NBIN - k - 1] == GI.NBIN - 1
    ref = GI.reference([(1, flat()), (2, flat())])
    st, _ = GI.classify(flat(30.0), ref)                   # 15 dB down, but only 2 reference days
    assert not (st != "").any()


def test_pack_roundtrip_and_build():
    p = flat()
    p["G1"][0][3] = np.nan
    q = GI.unpack(GI.pack(p))
    assert np.isnan(q["G1"][0][3]) and q["G5"][0][0] == 48.0 and q["E1"][1][0] == 8
    prev = {k: {"profiles": {"AAAA00XXX": {"profile": GI.pack(flat()), "bands": ["G1", "G5"]}}} for k in range(1, 8)}
    cur = flat()
    cur["G1"][0][0:20] -= 8
    cur["E1"][0][0:20] -= 8
    doc = GI.build("2026-12-10", {"AAAA00XXX": {"place": "A"}},
                   {"AAAA00XXX": {"profile": GI.pack(cur), "bands": ["E1", "E5", "G1", "G5"]},
                    "BBBB00XXX": {"profile": GI.pack(flat()), "bands": ["G1"]},
                    "CCCC00XXX": {"profile": GI.pack(flat()), "bands": ["G1", "G5"]}},
                   prev, ["DDDD00XXX"], {"EEEE00XXX": "URLError: x"})
    assert doc["feed"] == "ground-interference" and doc["status"] == "pilot" and doc["measure"] == GI.LABEL
    st = {r["id"]: r for r in doc["stations"]}
    assert st["AAAA00XXX"]["checked"] and st["AAAA00XXX"]["place"] == "A"
    assert st["BBBB00XXX"]["why_not"] == "no L5 or E5a in the file"
    assert st["CCCC00XXX"]["why_not"].startswith("reference needs 3")
    assert [e["class"] for e in doc["episodes"]] == ["l1-only"] and doc["counts"]["l1_only"] == 1
    assert doc["missing"] == ["DDDD00XXX"] and "EEEE00XXX" in doc["failed"]
    assert "lower bound" in doc["note"] and "jamming" in doc["note"]
    json.dumps(doc)


def bshm(day):
    with gzip.open(FIX, "rb") as f:
        fx = json.load(f)["days"]
    d0 = date.fromisoformat(day)
    prev = []
    for k in range(1, GI.REF_DAYS + 1):
        dk = (d0 - timedelta(days=k)).isoformat()
        if dk in fx:
            prev.append((k, GI.unpack(fx[dk]["profile"])))
    return GI.station_result("BSHM00ISR", GI.unpack(fx[day]["profile"]), prev, day)


def test_bshm_real_days():
    """Haifa (BSHM00ISR, Septentrio PolaRx5): GPS L1 lost for hours on 10 Dec 2026 while L5 held; 6 Dec quiet."""
    r = bshm("2026-12-10")
    assert [(e["class"], e["start"][11:], e["end"][11:]) for e in r["episodes"]] == [("l1-only", "05:20Z", "15:25Z")], \
        r["episodes"]
    e = r["episodes"][0]
    assert e["l1_drop_db"] < -15 and abs(e["l5_change_db"]) < 1 and e["l1_sats"] <= 2
    assert bshm("2026-12-06")["episodes"] == []
    # the other days of the back-test: episodes on 29 and 30 Nov, none on 1-9 Dec
    assert [x["start"][11:] for x in bshm("2026-11-29")["episodes"]] == ["00:05Z"]
    assert len(bshm("2026-11-30")["episodes"]) == 2
    for d in range(1, 10):
        assert bshm(f"2026-12-{d:02d}")["episodes"] == [], d


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
