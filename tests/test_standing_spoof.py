"""Offline tests for tools/standing_spoof.py (standing spoofing), on made-up figures. Run as a plain script."""
import os
import sys
from datetime import date, timedelta

import h3

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import standing_spoof as S  # noqa: E402

DS = [(date(2026, 1, 1) + timedelta(days=i)).isoformat() for i in range(80)]


def table(regions):
    return {d: {r: v[i] for r, v in regions.items() if v[i][0] >= 10} for i, d in enumerate(DS)}


def test_rule():
    hist = S.replay(table({
        "high": [(500, 10)] * 80,                          # 2%
        "low": [(500, 4)] * 80,                            # under 5 spoofed aircraft-hours
        "share": [(1000, 9)] * 80,                         # 0.9%
        "thin": [(40, 10)] * 80,                           # under 50 aircraft-hours
        "held": [(500, 5)] * 40 + [(500, 4)] * 40,         # entered at 5 and 1%, then held at 4 and 0.8%
        "left": [(500, 10)] * 30 + [(500, 3)] * 50,        # leaves when the median reaches 3
        "late": [(500, 0)] * 30 + [(500, 10)] * 50,        # enters when the median is 5: 15 days of 30
        "gaps": [(500, 10)] * 60 + [(8, 0)] * 20}))        # 10 missing days keep it, the 11th leaves 19 that count
    assert sorted(hist) == DS[29:]
    assert set(hist[DS[-1]]) == {"high", "held", "late"}, hist[DS[-1]]
    f = hist[DS[-1]]["high"]
    assert (f["spoofed_day"], f["share30_pct"], f["aircraft_hours_day"], f["days_counted"]) == (10, 2.0, 500, 30), f
    assert f["listed_since"] == DS[29] and f["since_first_read"]
    assert hist[DS[-1]]["late"]["listed_since"] == DS[44] and not hist[DS[-1]]["late"]["since_first_read"]
    assert "left" in hist[DS[43]] and "left" in hist[DS[44]] and "left" not in hist[DS[45]]   # median 6.5 with 15 and 15 days, then 3
    assert "gaps" in hist[DS[69]] and "gaps" not in hist[DS[70]]
    assert S.replay({d: {} for d in DS[:29]}) == {}
    r = {x[0]: x[1:] for x in S.runs(hist)}
    assert r["left"] == (DS[29], 16, False) and r["high"] == (DS[29], 51, True), r


def test_marks():
    gulf, mm, uk = h3.latlng_to_cell(25.0, 54.0, 2), h3.latlng_to_cell(18.0, 96.0, 2), h3.latlng_to_cell(53.0, -2.0, 2)
    import spoof_site as X
    boxes = X.regions()[0]
    good = {gulf: [(500, 10)] * 80, mm: [(500, 0)] * 30 + [(500, 10)] * 50}
    sd = table(good)
    hist = S.replay(sd)
    m = S.part_marks(sd, hist, DS[29:], lambda d: X.region_levels(sd, d)[1], boxes, DS[-1])
    assert all(m[k]["pass"] for k in ("M1", "M2", "M5", "M6")), m
    assert m["M3"]["pass"] is None and m["M3"]["of"] == 1, m["M3"]          # only Myanmar began inside the part
    # Gulf reads near on all 51 days. Myanmar is listed from day 44, when its usual (30 days before) is 0: above until
    # that median reaches over 5, on day 46.
    assert m["M4"]["of"] == 51 + 36 and round(m["M4"]["share"], 3) == round((51 + 34) / 87, 3), m["M4"]
    bad = table({**good, uk: [(500, 10)] * 50 + [(500, 0)] * 30})
    hist = S.replay(bad)
    m = S.part_marks(bad, hist, DS[29:], lambda d: X.region_levels(bad, d)[1], boxes, DS[-1])
    assert m["M1"]["regions"] == [uk] and not m["M1"]["pass"]
    # listed-day pairs with 7 later days: Gulf 44, Myanmar 29, UK 36 (days 29 to 64); the UK's own pass for days 29 to 44
    assert m["M2"]["of"] == 44 + 29 + 36 and m["M2"]["share"] == round((44 + 29 + 16) / 109, 3), m["M2"]


def test_build():
    """The section and the file, from made-up <day>.spoof.json files; the board's names are added by row()."""
    import json
    import tempfile
    a, b = h3.latlng_to_cell(25.0, 54.0, 2), h3.latlng_to_cell(18.0, 96.0, 2)
    with tempfile.TemporaryDirectory() as tmp:
        os.makedirs(os.path.join(tmp, "data"))
        files = []
        for i, d in enumerate(DS[:35]):
            files.append(os.path.join(tmp, f"{d}.spoof.json"))
            json.dump({"day": d, "share2": [[a, 500, 10], [b, 40 if i == 34 else 200, 0 if i == 33 else 20]]},
                      open(files[-1], "w", encoding="utf-8"))
        sec = S.build(tmp, files, row=lambda r, f: {"region": r, "label": "x", **f})
        assert [r["region"] for r in sec["rows"]] == [b, a] and sec["count"] == 2 and sec["day"] == DS[34], sec
        r = sec["rows"][0]
        assert (r["share30_pct"], r["days_spoofed"], r["window_days"]) == (10.0, 29, 30) and r["label"] == "x", r
        assert r["series"][-3:] == [10.0, 0.0, None], r["series"][-3:]
        out = json.load(open(os.path.join(tmp, "data", "standing-spoofing.json"), encoding="utf-8"))
        assert out["version"] == "standing-spoofing/1" and sorted(out["days"]) == DS[29:35]
        assert out["days"][DS[34]][a] == [2.0, 10, DS[29]], out["days"][DS[34]]
        try:
            S.build(tmp, files[:29])
            raise AssertionError("29 days must not be judged")
        except ValueError:
            pass


def test_decision():
    ok = {k: {"pass": True} for k in ("M1", "M2", "M3", "M4", "M6")}
    none, no = {**ok, "M3": {"pass": None}}, {**ok, "M3": {"pass": False}}
    assert S.decide([ok, ok]) and S.decide([none, ok])
    assert not S.decide([none, none]) and not S.decide([no, ok]) and not S.decide([ok, {**ok, "M1": {"pass": False}}])


if __name__ == "__main__":
    for n, f in sorted(globals().items()):
        if n.startswith("test_"):
            f()
            print("ok", n)
