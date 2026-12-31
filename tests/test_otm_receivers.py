#!/usr/bin/env python3
"""Tests for collectors/otm_receivers.py on made-up snapshots and a WebSocket server on this machine. No network."""
import gzip
import json
import os
import sys
import tempfile
import threading

import pyarrow.parquet as pq

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "collectors"))
import otm_receivers as R  # noqa: E402

DAY = "2026-12-30"
T0 = R.day_start(DAY)
GRAZ, NEVADA = (47.07, 15.44), (39.5, -116.0)


def iso(t):
    return R.datetime.fromtimestamp(t, R.timezone.utc).isoformat().replace("+00:00", "Z")


def point(where, heard, kind="car"):
    return {"geometry": {"type": "Point", "coordinates": [where[1], where[0]]},
            "properties": {"kind": kind, "sourceNodes": [[n, iso(t)] for n, t in heard]}}


def node(i, status="online", lat=None, lon=None, **kw):
    return {"nodeId": i, "nodeName": "Name " + i, "nodeStatus": status, "lat": lat, "lon": lon, **kw}


def table(path):
    return pq.read_table(path).to_pylist()


def visits(data, *items):
    """One run per (hour of DAY, points, nodes)."""
    for h, points, nodes in items:
        assert R.run(data, now=T0 + h * 3600, get=lambda: (points, nodes, 1)) == []


def test_day_table():
    with tempfile.TemporaryDirectory() as td:
        nodes = [node("a", lat=47.0, lon=15.0, comments="Private text"), node("b", "offline")]
        early = {"02:00:00:00:00:01": point(GRAZ, [("a", T0 + 3500), ("b", T0 + 3700)]),
                 "02:00:00:00:00:02": point(GRAZ, [("a", T0 + 3400)])}
        again = {"02:00:00:00:00:01": point(GRAZ, [("a", T0 + 3590), ("b", T0 + 3700)])}      # the same pair, heard again
        late = {"02:00:00:00:00:03": point(GRAZ, [("a", T0 + 86390), ("b", T0 + 86410)])}     # one side of midnight each
        visits(td, (1.1, early, nodes), (1.3, again, nodes), (24.1, late, nodes))
        assert not os.path.exists(R.paths(td, DAY)["meta"]), "reduced before the day was over"
        visits(td, (24.6, late, nodes))
        p = R.paths(td, DAY)
        got = {(r["receiver"], r["hour_utc"].hour, r["kind"]): r["senders"] for r in table(p["table"])}
        assert got == {("a", 0, "car"): 2, ("b", 1, "car"): 1, ("a", 23, "car"): 1}, got
        assert not any(r["us"] for r in table(p["table"]))
        listed = {r["node"]: r for r in table(p["nodes"])}
        assert (listed["a"]["visits"], listed["a"]["online"], listed["b"]["online"], listed["a"]["lat"]) == (2, 2, 0, 47.0)
        s = R.read_json(p["meta"])
        assert (s["visits"], s["visits_by_hour"][1], s["set_apart_us"], s["private"]) == (2, 2, 0, True)
        assert not os.path.exists(p["us"])
        for folder, _, files in os.walk(td):              # no address and no owner's comment in any file
            for f in files:
                with open(os.path.join(folder, f), "rb") as h:
                    b = h.read()
                assert b"02:00:00" not in b and b"Private text" not in b, f


def test_keys_and_visits_go_after_the_day():
    with tempfile.TemporaryDirectory() as td:
        a = {"x": point(GRAZ, [("a", T0 + 100)])}
        visits(td, (0.1, a, [node("a")]))
        k = R.key_path(td, DAY)
        first = R.day_key(td, DAY)
        assert os.path.exists(k) and R.day_key(td, DAY) == first and len(R.visit_files(td)) == 1
        b = {"x": point(GRAZ, [("a", T0 + 90000)])}
        visits(td, (25, b, [node("a")]))
        assert not os.path.exists(k) and [R.day_of(t) for t, _ in R.visit_files(td)] == ["2026-12-31"]
        assert R.day_key(td, "2026-12-31") != first
        assert R.complete(td, DAY) == ""


def test_visits_stay_when_the_table_is_bad():
    with tempfile.TemporaryDirectory() as td:
        visits(td, (0.1, {"x": point(GRAZ, [("a", T0 + 100)])}, [node("a")]))
        real, R.complete = R.complete, lambda *a: "broken"
        try:
            assert R.run(td, now=T0 + 90000, reduce_only=True) == [f"{DAY}: broken"]
        finally:
            R.complete = real
        assert len(R.visit_files(td)) == 1 and os.path.exists(R.key_path(td, DAY))
        assert R.run(td, now=T0 + 90000, reduce_only=True) == [] and not R.visit_files(td)


def test_us_receivers_are_set_apart():
    with tempfile.TemporaryDirectory() as td:
        # `rover` heard a US position long ago and a European one today: all of its rows go to us/, its node row nowhere
        points = {"x": point(NEVADA, [("rover", T0 - 9e6)], "traffic_light"), "y": point(GRAZ, [("rover", T0 + 60), ("a", T0 + 60)]),
                  "z": point(NEVADA, [("still", T0 + 60)])}
        visits(td, (0.1, points, [node("a"), node("rover")]))
        assert R.run(td, now=T0 + 90000, reduce_only=True) == []
        p = R.paths(td, DAY)
        assert {r["receiver"] for r in table(p["table"])} == {"a"} and [r["node"] for r in table(p["nodes"])] == ["a"]
        us = table(p["us"])
        assert {r["receiver"] for r in us} == {"rover", "still"} and all(r["us"] for r in us)
        assert R.read_json(p["us_meta"])["us"] is True and R.read_json(p["meta"])["set_apart_us"] == 2
        with open(p["meta"], encoding="utf-8") as f:
            assert "rover" not in f.read()


def test_unusable_records_are_counted():
    points = {"t": point((0.01, 0.01), [("a", T0)]), "far": point((95, 0), [("a", T0)]), "bad": {"geometry": None},
              "ok": point(GRAZ, [("a", T0), ("old", T0 - R.LOOK_BACK - 5), ("ahead", T0 + 5000), ("\x00", T0)])}
    points["ok"]["properties"]["sourceNodes"] += [["n", "no time"], "odd"]
    rows, us, counts = R.receptions(points, T0 + 1, lambda day: b"k" * 32)
    assert [r[2] for r in rows] == ["a"] and us == []
    assert counts == {"test_units": 1, "no_position": 1, "unreadable": 1, "senders": 1, "unreadable_receptions": 3,
                      "receptions": 1}, counts


def test_failure_is_flagged_after_three_hours():
    with tempfile.TemporaryDirectory() as td:
        def down():
            raise OSError("down")
        assert R.run(td, now=T0, get=down) == [] and R.run(td, now=T0 + 3600, get=down) == []
        assert "down" in R.run(td, now=T0 + 4 * 3600, get=down)[0]
        assert R.run(td, now=T0 + 4 * 3600, get=lambda: ({}, [], 1)) != []          # an empty snapshot isn't a good visit
        visits(td, (4.1, {"x": point(GRAZ, [("a", T0 + 14700)])}, []))
        assert R.run(td, now=T0 + 5 * 3600, get=down) == []


def test_main_logs_and_flags():
    with tempfile.TemporaryDirectory() as td:
        data, logs = os.path.join(td, "otm"), os.path.join(td, "logs")
        text = lambda name: open(os.path.join(logs, name), encoding="utf-8").read()  # noqa: E731
        real, R.run = R.run, lambda *a, **k: 1 / 0
        try:
            assert R.main(["--data", data]) == 1
            assert "ZeroDivisionError" in text("otm_receivers.log") and "ZeroDivisionError" in text("OTM_RECEIVERS_FAILED.txt")
            R.run = lambda *a, **k: []
            with open(os.path.join(logs, "otm_receivers.log"), "a"):          # another run holds the log
                assert R.main(["--data", data]) == 0
        finally:
            R.run, R.LOG = real, None
        assert text("otm_receivers.log").count(" start") == 2 and not os.path.exists(os.path.join(logs, "OTM_RECEIVERS_FAILED.txt"))


def test_stuck_run_ends_itself():
    import subprocess
    with tempfile.TemporaryDirectory() as td:
        code = ("import sys, time; sys.path.insert(0, sys.argv[1]); import otm_receivers as R; R.GIVE_UP_S = 1; "
                "R.run = lambda *a, **k: time.sleep(60); R.main(['--data', sys.argv[2]])")
        p = subprocess.run([sys.executable, "-c", code, os.path.join(ROOT, "collectors"), os.path.join(td, "otm")],
                           capture_output=True, timeout=300)
        assert p.returncode != 0
        with open(os.path.join(td, "logs", "otm_receivers_stuck.txt"), encoding="utf-8") as f:
            assert "Timeout" in f.read()


def test_visit_over_a_socket():
    from websockets.sync.server import serve
    asked = []

    def handler(ws):
        ws.send(json.dumps({"type": "hello"}))
        ws.send(gzip.compress(json.dumps({"type": "management-nodes", "nodes": [node("a")]}).encode()))
        asked.append((json.loads(ws.recv()), ws.request.headers["User-Agent"]))
        ws.send(gzip.compress(json.dumps({"type": "tile-fullstatus", "tile": R.TILE, "state": {"points": {"x": point(GRAZ, [("a", T0)])}}}).encode()))
    with serve(handler, "127.0.0.1", 0) as srv:
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        url = f"ws://127.0.0.1:{srv.socket.getsockname()[1]}"
        points, nodes, size = R.visit(url, 10)
        srv.shutdown()
    assert list(points) == ["x"] and nodes[0]["nodeId"] == "a" and size > 100
    assert asked == [({"type": "subscribe-tiles", "generation": 1, "tiles": ["0/0/0"]}, R.UA)] and "@" not in R.UA


def test_oversize_frame_is_refused():
    real, R.MAX_BYTES = R.MAX_BYTES, 1000
    try:
        R.unpack(gzip.compress(b" " * 5000))
        raise AssertionError("accepted")
    except R.FeedError:
        pass
    finally:
        R.MAX_BYTES = real


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f()
            print(k, "ok")
