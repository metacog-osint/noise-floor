"""Offline tests for collectors/openwaters_stream.py and collectors/ais_feed.py: sharing the areas between the
connections, the event parser, the licence filter, refused subscriptions, the token never reaching an output, and the
day aisstream closes. No network (a local mock server on 127.0.0.1 when `websockets` is installed).
Run: python tests/test_openwaters_stream.py"""
import datetime as dt
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from contextlib import redirect_stderr, redirect_stdout

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "collectors"), os.path.join(ROOT, "tools"), os.path.join(ROOT, "nisar")]
import ais_feed as F  # noqa: E402
import aisstream_ais as S  # noqa: E402
import openwaters_stream as W  # noqa: E402

TOKEN = "ak1.TESTtoken0123456789FAKE"
RX = 1_798_129_390_000                       # 2026-12-24 16:23:10 UTC, in ms


def event(mmsi=566339000, lic="CC0-1.0", source="udp:5e3b3efc8272", mt="PositionReport", lat=1.29, **body):
    msg = {"MessageID": 3, "UserID": mmsi, "Valid": True, "NavigationalStatus": 0, "RateOfTurn": 0, "Sog": 4.5,
           "PositionAccuracy": False, "Longitude": 103.9, "Latitude": lat, "Cog": 264.3, "TrueHeading": 67,
           "Timestamp": 2, "Raim": False}
    if mt == "ShipStaticData":
        msg = {"MessageID": 5, "UserID": mmsi, "Valid": True, "ImoNumber": 9074729, "CallSign": "TEST1", "Name": "TEST SHIP",
               "Type": 70, "Dimension": {"A": 170, "B": 29, "C": 22, "D": 14}, "FixType": 1, "MaximumStaticDraught": 4.5,
               "Eta": {"Month": 12, "Day": 19, "Hour": 21, "Minute": 0}, "Destination": "TEST"}
    return {"type": "event", "time": "2026-12-24T16:23:02.62403865Z", "source": source, "license": lic, "mmsi": mmsi,
            "msg_type": mt, "lat": lat, "lon": 103.9, "message": {**msg, **body}, "synthesized": False}


WELCOME = {"type": "welcome", "role": "personal", "limits": {"conns": 2, "rate": 50, "area": 400}}


def test_feed():
    at = lambda *a: dt.datetime(2026, 12, *a, tzinfo=dt.timezone.utc)  # noqa: E731
    assert F.feeds(at(24, 16), 12.5) == {"aisstream": 12.5, "openwaters": 12.5}
    assert F.feeds(at(30, 5), 24.0) == {"aisstream": 19.0, "openwaters": 24.0}      # aisstream ends at its shutdown
    assert F.feeds(at(30, 23, 58), 5.0) == F.feeds(at(31, 0), 5.0) == {"openwaters": 5.0}
    assert all(os.path.exists(os.path.join(ROOT, "collectors", s)) for s in F.SCRIPTS.values())
    import sea_ais
    assert sea_ais.CLOSED["aisstream"] == F.AISSTREAM_CLOSES.strftime("%Y-%m-%dT%H:%M:%SZ")


def test_run_side_by_side():
    """A feed that fails is started again while the other keeps running; a clean end or a missing key is final."""
    started = []

    def run(codes, hours=1.0):
        left = {f: list(c) for f, c in codes.items()}
        started.clear()

        def command(f, h):
            started.append(f)
            return [sys.executable, "-c", f"raise SystemExit({left[f].pop(0)})"]
        with redirect_stdout(io.StringIO()):
            return F.run({f: hours for f in codes}, command=command, retry_s=0.01, poll_s=0.02)
    assert run({"aisstream": [0], "openwaters": [2, 2, 0]}) == 0 and sorted(started) == ["aisstream"] + ["openwaters"] * 3
    assert run({"aisstream": [F.NO_KEY], "openwaters": [0]}) == 0 and len(started) == 2
    assert run({"openwaters": [2]}, hours=0.05) == 2 and len(started) == 1        # too little time left to start again


def test_pack():
    areas = [("a", [0, 10, 0, 22]), ("b", [0, 10, 0, 10.5]), ("c", [0, 6, 0, 10]), ("d", [0, 5, 0, 10]), ("e", [0, 1, 0, 1])]
    groups, out = W.pack(areas, 400)
    assert not out and sorted(a for g in groups for a, _ in g) == list("abcde") and len(groups) == 2
    assert all(sum(W.size(b) for _, b in g) <= 400 for g in groups)
    groups, out = W.pack(areas, 100)                                    # no token: keep as many areas as fit
    assert sorted(out) == ["a", "b"] and all(sum(W.size(b) for _, b in g) <= 100 for g in groups)
    assert W.split([1, 2, 103, 104]) == [[1, 103, 2, 104]]
    assert W.split([50, 60, 170, -170]) == [[50, 170, 60, 180.0], [50, -180.0, 60, -170]] and W.size([50, 60, 170, -170]) == 200


def test_event():
    r = W.parse_event(event(), RX)
    row = dict(zip(W.Collector.loc_keys, r["loc"]))
    assert len(r["loc"]) == len(W.LOC_SCHEMA) and row["time"] == 1_798_129_382 and row["mmsi"] == 566339000
    assert (row["source"], row["origin"], row["license"]) == ("openwaters", "udp:5e3b3efc8272", "CC0-1.0")
    r = W.parse_event(event(mt="ShipStaticData"), RX)
    row = dict(zip(W.Collector.meta_keys, r["meta"]))
    assert len(r["meta"]) == len(W.META_SCHEMA) and row["imo"] == 9074729 and row["type"] == 70 and row["license"] == "CC0-1.0"


class Quiet:
    """A connection that replays frames, then times out like recv(timeout=...)."""

    def __init__(self, frames):
        self.frames, self.sent = [json.dumps(f) for f in frames], []

    def send(self, m):
        self.sent.append(json.loads(m))

    def recv(self, timeout=None):
        if self.frames:
            return self.frames.pop(0)
        time.sleep(min(timeout or 0, 0.02))
        raise TimeoutError

    def close(self):
        pass


def collect(out, frames, hours=0.0003):
    args = W.argparse.Namespace(out=out, hours=hours, flush_min=5, watch_config=os.path.join(out, "none"),
                                sanctioned=os.path.join(out, "none"), url="ws://fake")
    conns = []

    def connect(url):
        conns.append(Quiet(frames))
        return conns[-1]
    c = W.Collector(args, TOKEN, [S.Stream("connection 1", [[1, 2, 103, 104]], S.TYPES, stale_s=W.STALE_S)], ["left"], connect=connect)
    err = io.StringIO()
    with redirect_stderr(err):
        rc = c.run()
    return c, conns, rc, err.getvalue()


def test_collector():
    import pyarrow.parquet as pq
    tmp = tempfile.mkdtemp()
    try:
        out = os.path.join(tmp, "a")
        frames = [WELCOME, event(), event(mt="ShipStaticData"), event(lat=1.3), event(111111111, "NLOD-2.0", "barentswatch"), event(222222222, "aishub-terms", "aishub"),
                  event(235000037, mt="ShipStaticData", Type=37, ImoNumber=0), event(235000037), {"type": "event"}, 5]
        c, conns, rc, err = collect(out, frames)
        assert rc == 0 and len(conns) == 1 and conns[0].sent == [{"type": "subscribe", "bbox": [[1, 103, 2, 104]]}], err
        day = [d for d in os.listdir(out) if d.startswith("20")][0]
        loc = pq.read_table(os.path.join(out, day, "locations.parquet"))
        assert loc["mmsi"].to_pylist() == [222222222] + [566339000] * 2
        assert loc["license"].to_pylist() == ["aishub-terms", "CC0-1.0", "CC0-1.0"]
        import openwaters_ais
        assert not openwaters_ais.allowed({"license": "aishub-terms"})   # the public Sea page capture leaves AISHub out
        st = json.load(open(os.path.join(out, "status.json")))
        assert st["dropped_by_source"] == {"barentswatch (NLOD-2.0)": 1, "None (None)": 1} and st["counts"]["bad"] == 1, st
        assert st["token"] is True and st["limits"]["area"] == 400 and st["areas_left_out"] == ["left"]
        import ais_detect as A                                           # the shared reader takes the extra columns
        A.AIS_DIR = out
        assert A.load_locations([day])[1]["rows"] == 3 and A.load_metadata([day])[566339000]["imo"] == 9074729

        # a refused subscription is retried a few times, then the run stops and says why
        old = S.random.uniform
        S.random.uniform = lambda a, b: 0.001
        try:
            c, conns, rc, err = collect(os.path.join(tmp, "b"), [WELCOME, {"type": "error", "error": "bbox not allowed for this key"}], 0.01)
        finally:
            S.random.uniform = old
        assert rc == 2 and len(conns) == W.MAX_REJECTED and "bbox not allowed" in c.fatal, err
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_mock_server():
    """The token travels only in the Authorization header, and a refused token is retried without being logged."""
    try:
        from websockets.sync.server import serve
    except ImportError:
        print("skip test_mock_server: websockets not installed")
        return
    got = []

    def handler(ws):
        auth = ws.request.headers.get("Authorization")
        got.append((auth, ws.request.headers.get("User-Agent"), ws.request.path))
        if auth != f"Bearer {TOKEN}":
            ws.close(1008, f"invalid token {auth}"[:120])                # echoes the token, as a careless server might
            return
        ws.send(json.dumps(WELCOME))
        ws.recv(timeout=3)
        ws.send(json.dumps(event()))
        try:
            for _ in ws:
                pass
        except Exception:
            pass

    tmp, old = tempfile.mkdtemp(), os.environ.get(W.TOKEN_ENV)
    try:
        with serve(handler, "127.0.0.1", 0) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            url = f"ws://127.0.0.1:{server.socket.getsockname()[1]}"
            for name, tok in (("good", TOKEN), ("bad", "ak1.WRONGtoken98765")):
                os.environ[W.TOKEN_ENV] = tok
                out, err = os.path.join(tmp, name), io.StringIO()
                with redirect_stderr(err):
                    rc = W.main(["--url", url, "--hours", "0.0006", "--box", "1,2,103,104", "--out", out])
                st = json.load(open(os.path.join(out, "status.json")))
                assert rc == 0 and st["counts"]["position"] == (1 if name == "good" else 0), (st, err.getvalue())
                assert tok not in err.getvalue() and (name == "good" or "invalid token" in err.getvalue()), err.getvalue()
                for dp, _, fs in os.walk(out):
                    for f in fs:
                        assert tok.encode() not in open(os.path.join(dp, f), "rb").read(), f
            server.shutdown()
        assert got[0] == (f"Bearer {TOKEN}", W.UA, "/")
        text = io.StringIO()
        with redirect_stdout(text):
            assert W.main(["--dry-run", "--box", "1,2,103,104"]) == 0
        assert "token: found" in text.getvalue() and "WRONG" not in text.getvalue()
    finally:
        os.environ.pop(W.TOKEN_ENV, None)
        if old is not None:
            os.environ[W.TOKEN_ENV] = old
        S.LOG_PATH = None
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
