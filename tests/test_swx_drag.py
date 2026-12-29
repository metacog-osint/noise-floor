"""Drag drivers in the space weather file (tools/swx_drag.py): the Penticton F10.7 determinations, LASP's filtered
value, NOAA's 45-day forecast and the keeping of every issue. Fixtures are the sources' own files of 11 Dec 2026
(tests/fixtures/swx_drag/README.md). No network.
Run as a plain script: python tests/test_swx_drag.py"""
import json
import os
import sys
import tempfile
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import swx_drag as D  # noqa: E402
import fetch_release_files as F  # noqa: E402

FIX = os.path.join(ROOT, "tests", "fixtures", "swx_drag")
NOW = datetime(2026, 12, 11, 4, 0, tzinfo=timezone.utc)
rd = lambda n: open(os.path.join(FIX, n), "rb").read()  # noqa: E731
O27 = open(os.path.join(ROOT, "tests", "fixtures", "swx_now", "outlook_27d.txt"), encoding="utf-8").read()


def getter(fail=()):
    def g(url, headers=None, timeout=12):
        for key, name, status in (("45-day", "45-day-forecast.txt", 200), ("fluxtable", "fluxtable_tail.txt", 206),
                                  ("lasp_filtered", "lasp_filtered.csv", 200)):
            if key in url:
                if key in fail:
                    raise RuntimeError("down")
                if key == "fluxtable":
                    assert headers and headers["Range"].startswith("bytes=-"), "only the end of the table is asked for"
                return rd(name), status
        if "nomads.ncep.noaa.gov" in url:      # the model density has its own test (tests/test_swx_density.py)
            raise RuntimeError("down")
        raise AssertionError(url)
    return g


def test_parsers():
    p = D.parse_45day(rd("45-day-forecast.txt").decode())
    assert p["issued"] == "2026-12-11T00:00:00Z" and p["forecaster"] == "AUTOMATED - SWPC Forecasting System"
    assert len(p["days"]) == 45 and p["days"][0] == {"day": "2026-12-11", "ap": 5, "f107": 120}
    assert p["days"][-1] == {"day": "2027-01-24", "ap": 5, "f107": 130}, "the year rolls over"
    assert {"day": "2026-12-25", "ap": 20, "f107": 125} in p["days"]
    assert D.parse_45day("nothing") is None
    rows = D.parse_fluxtable(rd("fluxtable_tail.txt").decode(), partial=True)
    assert rows[-1] == {"time": "2026-12-10T22:00:00Z", "observed_sfu": 119.1, "adjusted_sfu": 115.5, "ursi_d_sfu": 103.9}
    assert all(r["time"] < s["time"] for r, s in zip(rows, rows[1:])) and len(rows) > 90
    assert not D.parse_fluxtable("fluxdate fluxtime\n---- ----\n20261210  200000  2461385.322  2318.77  0000.0  0000.0  0000.0\n"), \
        "a zero is a missing determination, not a flux"
    ls = D.parse_lasp(rd("lasp_filtered.csv").decode())
    assert ls[-1] == {"day": "2026-12-10", "time": "2026-12-10T19:44:00Z", "observed_sfu": 119.2, "adjusted_sfu": 115.6,
                      "case_number": 0, "flag": 0}, ls[-1]
    assert [r["case_number"] for r in ls if r["day"] in ("2026-12-07", "2026-12-08")] == [1, 1], "LASP's codes pass through"


def test_block_and_days():
    with tempfile.TemporaryDirectory() as rel, tempfile.TemporaryDirectory() as site:
        col = D.collect(rel, NOW, O27, upload=False, getter=getter())
        assert sorted(os.listdir(rel)) == ["2026-12-07T0344Z.swpc-27day.txt", "2026-12-11T0000Z.swpc-45day.txt"]
        assert open(os.path.join(rel, "2026-12-11T0000Z.swpc-45day.txt"), "rb").read() == rd("45-day-forecast.txt"), "kept as served"
        assert all(F.FILES.match(n) for n in os.listdir(rel)), "the deploy's release cache fetches the kept issues"
        cur = {"indices": {"outlook_27d": {"issued": "2026-12-07T03:44:00Z", "days": []}}, "sources": [{"id": "noaa-swpc"}]}
        D.attach(cur, col)
        g = cur["drag"]
        f = g["f107"]
        assert f["kind"] == "measured" and "Penticton" in f["observatory"] and "Penticton" in f["label"]
        assert f["latest"] == {"time": "2026-12-10T22:00:00Z", "observed_sfu": 119.1, "adjusted_sfu": 115.5}
        assert f["noon"] == {"day": "2026-12-10", "time": "2026-12-10T20:00:00Z", "observed_sfu": 119.2, "adjusted_sfu": 115.6}
        assert len(f["daily"]) == 30 and f["daily"][-1]["day"] == "2026-12-10" and len(f["daily"][-1]["determinations"]) == 3
        assert f["daily"][-1]["filtered"]["observed_sfu"] == 119.2 and f["filtered"]["day"] == "2026-12-10"
        assert set(f["kinds"]) == {"observed_sfu", "adjusted_sfu"}
        fc = g["forecast_45d"]
        assert fc["kind"] == "forecast" and "forecast" in fc["label"] and len(fc["days"]) == 45
        assert fc["file"].endswith("/swx-data-2026-12/2026-12-11T0000Z.swpc-45day.txt")
        assert g["outlook_27d"]["kind"] == "forecast" and g["outlook_27d"]["file"].endswith("2026-12-07T0344Z.swpc-27day.txt")
        assert g["density"]["state"] == "linked only" and not any(k in json.dumps(g["density"]) for k in ("kg/m3", "e-12")), \
            "no measured density is published"
        assert [x["name"][:9] for x in g["density"]["links"]] == ["DragTrack"]
        assert g["density_model"] is None, "the model's server is down in this test"
        assert g["stale"] == {"drao-f107": False, "lasp-f107-filtered": False, "swpc-45day": False, "wam-ipe-density": True}
        ids = [s["id"] for s in cur["sources"]]
        assert ids == ["noaa-swpc", "drao-f107", "lasp-f107-filtered", "swpc-45day", "wam-ipe-density"]
        assert all(s["credit"] and s["licence"] and s["stale"] is False for s in cur["sources"][1:4])
        assert cur["sources"][4]["stale"] is True and cur["sources"][4]["error"]
        assert D.DRAO_URL in cur["sources"][1]["credit"], "the terms ask for the address of the original"

        os.makedirs(os.path.join(site, "days"))
        for d in ("2026-12-10", "2026-12-11", "2026-12-07"):
            json.dump({"day": d}, open(os.path.join(site, "days", f"{d}.json"), "w"))
        assert D.patch_days(site, ["2026-12-10", "2026-12-11", "2026-12-07"], col) == 3
        d10 = json.load(open(os.path.join(site, "days", "2026-12-10.json")))["drag"]
        assert d10["f107"]["observed_sfu"] == 119.2 and len(d10["f107"]["determinations"]) == 3 and "forecast_45d" not in d10
        assert d10["sources"] == ["drao-f107", "lasp-f107-filtered"]
        d11 = json.load(open(os.path.join(site, "days", "2026-12-11.json")))["drag"]
        assert "f107" not in d11 and d11["forecast_45d"]["issued"] == "2026-12-11T00:00:00Z" and len(d11["forecast_45d"]["days"]) == 45
        d07 = json.load(open(os.path.join(site, "days", "2026-12-07.json")))["drag"]
        assert d07["outlook_27d"]["kind"] == "forecast" and len(d07["outlook_27d"]["days"]) == 27 and d07["f107"]["kind"] == "measured"
        assert d07["outlook_27d"]["days"][0] == {"day": "2026-12-07", "f107": 135, "ap": 8, "kp_max": 3}

        # a second run keeps nothing twice; a changed copy of the same issue never replaces the first
        before = rd("45-day-forecast.txt")
        assert D.keep_issue(rel, "45day", before.replace(b" 120", b" 999", 1)) == "2026-12-11T0000Z.swpc-45day.txt"
        assert open(os.path.join(rel, "2026-12-11T0000Z.swpc-45day.txt"), "rb").read() == before


def test_failures_are_stale_not_fatal():
    with tempfile.TemporaryDirectory() as rel:
        col = D.collect(rel, NOW, None, getter=getter(fail=("45-day", "fluxtable", "lasp_filtered")))
        cur = D.attach({"sources": []}, col)
        assert cur["drag"]["f107"] is None and cur["drag"]["forecast_45d"] is None and cur["drag"]["outlook_27d"] is None
        assert all(cur["drag"]["stale"].values()) and all(s["stale"] and "down" in s["error"] for s in cur["sources"])
        col = D.collect(rel, NOW, None, getter=getter(fail=("lasp_filtered",)))
        cur = D.attach({"sources": []}, col)
        assert cur["drag"]["f107"]["filtered"] is None and cur["drag"]["f107"]["daily"][-1]["filtered"] is None
        assert cur["drag"]["f107"]["noon"]["observed_sfu"] == 119.2
        # old values are left out, never carried forward as current
        late = datetime(2026, 12, 14, 4, 0, tzinfo=timezone.utc)
        col = D.collect(rel, late, None, getter=getter())
        cur = D.attach({"sources": []}, col)
        assert cur["drag"]["f107"] is None and cur["drag"]["forecast_45d"] is None and all(cur["drag"]["stale"].values())
    assert D.attach({"a": 1}, None) == {"a": 1}, "a run from saved files adds nothing"
    assert D.patch_days("nowhere", ["2026-12-10"], None) == 0


def test_upload_failure_is_retried():
    calls = []

    def run(cmd, **kw):
        calls.append(cmd[2])
        if cmd[2] == "upload":
            raise RuntimeError("no token")
        return type("R", (), {"returncode": 0})()
    with tempfile.TemporaryDirectory() as rel:
        D.keep_issue(rel, "45day", rd("45-day-forecast.txt"), upload=True, run=run)
        assert calls == ["view", "upload"] and os.listdir(rel) == [], "not kept locally, so the next run uploads it again"


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
