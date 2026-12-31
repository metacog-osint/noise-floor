"""Offline tests for tools/gpsjam_gap.py: a made-up adsb.lol day whose counts are worked out by hand, and the marks.

Run:  python tests/test_gpsjam_gap.py   (or pytest)
"""
import io, json, os, sys, tarfile, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.join(ROOT, "tests"))
import h3  # noqa: E402
import pyarrow.parquet as pq  # noqa: E402
import gpsjam_gap as G  # noqa: E402
from test_pnt_daily import trace  # noqa: E402

DAY = "2025-10-16"
PSKOV = sorted(h3.cell_to_children(G.REGIONS["near Pskov"], 4))
X, Y, Z = PSKOV[0], PSKOV[20], PSKOV[48]
W = h3.cell_to_center_child("821f67fffffffff", 4)       # a control region, under 300 km from Z
OK, BAD = {"version": 2, "nac_p": 10, "nic": 8}, {"version": 2, "nac_p": 0, "nic": 0}


def at(cell, t0, minutes, det, alt=35000, every=True):
    la, lo = h3.cell_to_latlng(cell)
    return [(t0 + 60 * i, la, lo, alt, det if every or i == 0 else None) for i in range(minutes)]


def v(a, c, ver=2):
    return {"version": ver, "nac_p": a, "nic": c}


PLANES = {
    "a00001": at(X, 0, 20, BAD),
    "a00002": at(X, 0, 20, v(7, 7)),
    "a00003": at(X, 0, 20, v(4, 5)),
    "a00004": at(X, 0, 12, BAD) + at(X, 720, 8, OK),                     # mixed: severe on 12 of 20
    "a00005": at(X, 0, 20, OK), "a00006": at(X, 0, 20, OK), "a00007": at(X, 0, 20, OK),
    "a00009": at(X, 0, 20, {"version": 0}),                              # older, gives no accuracy
    "a00010": at(X, 0, 20, v(0, 0, 1)),                                  # older, severe
    "a00011": at(X, 0, 20, OK, "ground"), "a00012": at(X, 0, 20, BAD, 500),
    "a00013": at(Y, 0, 1, OK) + at(X, 600, 10, None),                    # its reading is too old in X
    "a00015": at(Y, 0, 10, BAD) + at(X, 660, 10, BAD),                   # already severe when it enters X
    "a00016": at(X, 0, 20, OK, 5000),
    # Z: three severe together in hour 0; one goes on to W, where three others are good
    "b00001": at(Z, 0, 20, BAD) + at(W, 3600, 20, BAD), "b00002": at(Z, 0, 20, BAD), "b00003": at(Z, 0, 20, BAD),
    "b00004": at(W, 3600, 20, OK), "b00005": at(W, 3600, 20, OK), "b00006": at(W, 3600, 20, OK),
}
OTHER = {"a00008": ("mlat", at(X, 0, 20, None)), "a00014": ("adsr_icao", at(X, 0, 20, OK))}
WANT_X = {"published": [9, 5], "A1": [9, 4], "A2": [9, 4], "A3": [9, 3], "A4": [9, 4], "A5": [9, 3], "B1": [9, 4],
          "C1": [10, 5], "C2": [11, 6], "C3": [11, 6], "C4": [10, 5], "C5": [16, 7], "D1": [9, 5], "D2": [9, 4], "E1": [8, 5],
          "A3+C1": [10, 3], "B1+D2": [9, 3], "C5+E1": [13, 6]}


def make_tar(folder):
    p = os.path.join(folder, f"v{DAY.replace('-', '.')}-planes-readsb-prod-0.tar")
    with tarfile.open(p, "w") as tf:
        rows = [(k, trace(k, pts)) for k, pts in PLANES.items()] + [(k, trace(k, pts, kind=s)) for k, (s, pts) in OTHER.items()]
        for k, doc in rows:
            raw = json.dumps(doc).encode()
            m = tarfile.TarInfo(f"./traces/{k[-2:]}/trace_full_{k}.json")
            m.size = len(raw)
            tf.addfile(m, io.BytesIO(raw))


def test_counts():
    with tempfile.TemporaryDirectory() as t:
        make_tar(t)
        out = G.run_day(DAY, t, 1, [*G.ONE, "A3+C1", "B1+D2", "C5+E1"], os.path.join(t, "own"))
        table = {r["h3"]: [r["aircraft"], r["bad_nacp_live"]] for r in pq.read_table(os.path.join(t, "own", f"{DAY}.parquet")).to_pylist()}
    got = {k: c[X] for k, c in out["counts"].items()}
    assert got == WANT_X, {k: (got[k], WANT_X[k]) for k in got if got[k] != WANT_X[k]}
    assert table == out["counts"]["published"]            # the published count equals pnt_daily's own table
    assert out["counts"]["published"][W] == [4, 1] and out["counts"]["D1"][W] == [4, 0]
    assert out["counts"]["D2"][W] == [4, 1]               # 40 minutes apart: too long ago to count as arriving severe
    assert out["counts"]["C4"][Y] == [2, 1]
    p = out["picture"][X]
    assert p["nacp"] == {"0": 3, "7": 1, "4": 1, "10": 4} and p["alt"] == [[1, 0], [0, 0], [8, 5]], p
    text = json.dumps(out)
    assert not any(k in text for k in [*PLANES, *OTHER])  # no aircraft address leaves the run


def test_settings():
    assert len(G.ONE) + len(G.FROM_DAILY) == 16 and len(G.CONTROL) == len(set(G.CONTROL)) == 22
    assert all(a[0] != b[0] for a, b in (p.split("+") for p in G.pairs()))
    s = G.setting("C5+E1")
    assert s["old"] and s["low"] and s["high"] and "any" in s["extra"] and G.PLAIN["extra"] == ()
    assert len(G.SETS["first"]) == len(G.SETS["second"]) == 15 and not set(G.SETS["first"]) & set(G.SETS["second"])
    text = open(os.path.join(ROOT, "docs", "validation", "gpsjam-gap.md"), encoding="utf-8").read()
    for r in [*G.CONTROL, *G.REGIONS.values(), *G.BELOW.values()]:
        assert r in text, r                               # the tool and the write-up name the same places
    for c in [*G.ONE, *G.FROM_DAILY]:
        assert f"| {c} |" in text, c


def made_up(place_nf, control_nf=(1000, 100)):
    """One day's sums: every place reads GPSJam 100 of 1000; the control regions 100 of 1000 too."""
    out = {}
    for code, (pn, cn) in {"published": ((1000, 400), (1000, 100)), "K": (place_nf, control_nf)}.items():
        out[code] = {n: [*pn, 1000, 100] for n in [*G.PLACES, *G.BELOW]} | {r: [*cn, 1000, 100] for r in G.CONTROL}
    return out


def test_marks():
    def one(place_nf, control_nf=(1000, 100)):
        return G.judge({"2025-10-18": made_up(place_nf, control_nf), "2025-11-18": made_up(place_nf, control_nf)}, draws=False)
    j = one((1000, 120))
    x = j["places"]["near Pskov"]
    assert x["judged"] and x["counts"]["published"]["ratio"] == 4 and x["counts"]["K"]["ratio"] == 1.2
    assert x["bad_aircraft_ratio"] == 4 and x["aircraft_ratio"] == 1 and j["control"]["K"] == {**j["control"]["K"], "used": 22, "kept": 22, "passes": True}
    o = lambda a, b: G.outcome(a, b, "near Pskov", "K")  # noqa: E731
    fit, part, none = one((1000, 120)), one((1000, 190)), one((1000, 300))
    assert o(fit, fit) == "Fits the gap" and o(fit, part) == "Fits part of the gap" and o(fit, none) == "Not supported"
    assert o(one((1000, 120), (1000, 30)), fit) == "Fits only these places"      # it breaks the control regions
    assert o(one((1000, 20)), fit) == "Not supported"                            # it overshoots: 0.2 is as far off as 5
    flat = one((1000, 120))
    flat["places"]["near Pskov"]["judged"] = False
    assert o(flat, fit) == "Not judged"
    assert G.closed(2, 4) == 0.5 and G.closed(None, 4) is None and G.ratio([10, 1, 10, 0]) is None
    few = G.judge({"2025-11-18": {c: {n: [v / 10 for v in s] for n, s in d.items()} for c, d in made_up((1000, 120)).items()}}, draws=False)
    assert not few["places"]["near Pskov"]["judged"] and not few["control"]["published"]["passes"]
    assert G.outcomes(fit, fit)["Caucasus"] == {"K": "Fits the gap"}


def test_cells_and_pair():
    nf = {"a": (10, 5), "b": (4, 4), "c": (30, 3), "d": (9, 9)}
    gj = {"a": (20, 2), "b": (9, 1), "c": (30, 1), "d": (4, 1)}
    s = G.day_sums({"published": nf, "F1": nf, "F2": nf}, gj, {"p": set("abcd")},
                   {"F1": lambda n, g: G.F1_BAND[0] * g <= n <= G.F1_BAND[1] * g, "F2": lambda n, g: min(n, g) >= G.F2_MIN})
    assert s["published"]["p"] == [40, 8, 50, 3] and s["F1"]["p"] == s["F2"]["p"] == [30, 3, 30, 1]
    doc = {"control": {"published": {"passes": True}, "A1+B1": {"passes": True}, "A3+C1": {"passes": True}, "A2+B1": {"passes": False}},
           "places": {"near Pskov": {"counts": {"A1+B1": {"ratio": 2}, "A3+C1": {"ratio": 0.9}, "A2+B1": {"ratio": 1}}}}}
    assert G.choose_pair(doc, ["near Pskov"])[0] == "A3+C1"
    rows = [[100, 40, 100, 10], [100, 20, 100, 10]]
    lo, hi = G.spread(rows)
    assert lo == 2 and hi == 4 and G.spread(rows) == [lo, hi]


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f(); print("ok", name)
