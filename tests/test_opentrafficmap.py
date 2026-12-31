"""collectors/opentrafficmap.py: what a run fetches, resuming, the size check and running again. A web server on this
machine stands in for the source and serves made-up captures. Run as a plain script: python tests/test_opentrafficmap.py"""
import contextlib
import io
import json
import os
import re
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in ("collectors", "tools", os.path.join("tests", "fixtures")):
    sys.path.insert(0, os.path.join(ROOT, p))
import opentrafficmap as O  # noqa: E402
import otm_packets as K  # noqa: E402

DAYS = ["2026-12-26", "2026-12-27", "2026-12-28", "2026-12-29"]
O.KEEP_FREE = 0                                   # the check itself has its own test


class Source:
    """The stand-in: files by path, a log of requests, and faults to inject."""

    def __init__(self):
        self.files, self.asked, self.cut, self.version, self.extra_days = {}, [], {}, {}, []
        with tempfile.TemporaryDirectory() as td:
            for i, d in enumerate(DAYS):
                t0 = 1798239600 + i * 86400          # 23:00 UTC the day before
                p = os.path.join(td, "x.gz")
                K.write_capture(p, [(t0 + k, K.cam_frame(0x020000000001 + i, t0 + k, 47.07, 15.44, 100 + k % 9))
                                    for k in range(400)])
                self.files[f"/export/{d}/cam_car.pcap.gz"] = open(p, "rb").read()
        src = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                rng = self.headers.get("Range")
                src.asked.append((self.path, rng, self.headers.get("User-Agent")))
                if self.path == "/catalog.json":
                    return self.reply(200, json.dumps(src.catalog()).encode())
                body = src.files.get(self.path)
                if body is None:
                    return self.reply(404, b"no")
                version = src.version.get(self.path, "Wed, 30 Dec 2026 00:24:20 GMT")
                start, code, extra = 0, 200, {"Last-Modified": version}
                if rng and self.headers.get("If-Range") == version:
                    start, code = int(re.match(r"bytes=(\d+)-", rng)[1]), 206
                    extra["Content-Range"] = f"bytes {start}-{len(body) - 1}/{len(body)}"
                self.reply(code, body[start:], extra, src.cut.pop(self.path, None))

            def reply(self, code, body, extra=None, cut=None):
                self.send_response(code)
                for k, v in (extra or {}).items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body if cut is None else body[:cut])
                self.close_connection = True

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()

    def catalog(self):
        days = [{"day": d, "files": {"cam_car": {"bytes": len(self.files[f"/export/{d}/cam_car.pcap.gz"]),
                                                 "url": "https://elsewhere.example/x", "filename": "../../x"}}}
                for d in DAYS if f"/export/{d}/cam_car.pcap.gz" in self.files]
        return {"updatedAt": "x", "types": ["cam_car"], "days": days[::-1] + self.extra_days}

    def exports(self):
        return [(p.split("/")[2], r) for p, r, _ in self.asked if p.startswith("/export")]


@contextlib.contextmanager
def setup():
    s = Source()
    sleep, O.time.sleep = O.time.sleep, lambda *_: None
    old = O.download.__defaults__
    O.download.__defaults__ = (old[0], lambda *_: None)
    try:
        with tempfile.TemporaryDirectory() as td:
            yield s, os.path.join(td, "data", "otm")
    finally:
        O.time.sleep = sleep
        O.download.__defaults__ = old
        s.server.shutdown()
        s.server.server_close()


def run(s, data, **kw):
    with contextlib.redirect_stdout(io.StringIO()) as out:
        problems = O.run(data, ["cam_car"], base=s.base, **kw)
    return problems, out.getvalue()


def held(data, sub="raw"):
    p = os.path.join(data, sub)
    return sorted({f[:10] for f in os.listdir(p) if f[:2] == "20" and not f.endswith(".json")}) if os.path.isdir(p) else []


def test_first_run_takes_the_newest_day_and_a_second_run_nothing():
    with setup() as (s, data):
        assert run(s, data)[0] == []
        assert held(data) == held(data, "daily") == ["2026-12-29"]
        assert s.exports() == [("2026-12-29", None)]
        entry = json.loads(open(os.path.join(data, "raw", "index.jsonl"), encoding="utf-8").read())
        assert entry["day"] == "2026-12-29" and len(entry["sha256"]) == 64 and entry["url"].startswith(s.base)
        table = os.path.join(data, "daily", "2026-12-29.otm-cars.parquet")
        made = os.stat(table).st_mtime_ns
        assert run(s, data)[0] == []
        assert len(s.exports()) == 1 and os.stat(table).st_mtime_ns == made
        assert {a for _, _, a in s.asked} == {O.UA} and "@" not in O.UA


def test_start_day_is_remembered_and_gaps_fill_newest_first():
    with setup() as (s, data):
        assert run(s, data, since="2026-12-27", max_days=2)[0] == []
        assert [d for d, _ in s.exports()] == ["2026-12-29", "2026-12-28"]
        assert run(s, data, day="2026-12-26")[0] == []                    # one older day does not move the start
        assert run(s, data)[0] == []                                      # start day remembered
        assert held(data) == held(data, "daily") == DAYS
        assert [d for d, _ in s.exports()][2:] == ["2026-12-26", "2026-12-27"]


def test_a_cut_download_resumes():
    with setup() as (s, data):
        path = "/export/2026-12-29/cam_car.pcap.gz"
        s.cut[path] = 1000
        assert run(s, data)[0] == []
        assert s.exports() == [("2026-12-29", None), ("2026-12-29", "bytes=1000-")]
        assert open(O.raw_path(data, "2026-12-29", "cam_car"), "rb").read() == s.files[path]
        assert os.listdir(os.path.join(data, "raw", "2026-12-29")) == ["cam_car.pcap.gz"]


def test_a_part_of_an_older_version_is_not_continued():
    with setup() as (s, data):
        path, dest = "/export/2026-12-29/cam_car.pcap.gz", O.raw_path(data, "2026-12-29", "cam_car")
        os.makedirs(os.path.dirname(dest))
        with open(dest + ".part", "wb") as f:
            f.write(b"old" * 100)
        with open(dest + ".part.version", "w") as f:
            f.write("Tue, 29 Dec 2026 00:00:00 GMT")
        assert run(s, data)[0] == []
        assert s.exports() == [("2026-12-29", "bytes=300-")]              # answered with the whole new file
        assert open(dest, "rb").read() == s.files[path]


def test_a_wrong_size_is_never_held():
    with setup() as (s, data):
        real = s.catalog
        def listed():
            c = real()
            c["days"][0]["files"]["cam_car"]["bytes"] += 7
            return c
        s.catalog = listed
        problems, _ = run(s, data)
        assert len(problems) == 1 and "2026-12-29 cam_car" in problems[0], problems
        assert not os.path.exists(O.raw_path(data, "2026-12-29", "cam_car")) and held(data, "daily") == []


def test_a_file_changed_at_the_source_is_kept_and_reported():
    with setup() as (s, data):
        run(s, data)
        before = open(O.raw_path(data, "2026-12-29", "cam_car"), "rb").read()
        s.files["/export/2026-12-29/cam_car.pcap.gz"] += b"more"
        problems, out = run(s, data)
        assert problems == [] and "the held file is kept" in out
        assert open(O.raw_path(data, "2026-12-29", "cam_car"), "rb").read() == before


def test_one_bad_day_does_not_stop_the_others():
    with setup() as (s, data):
        good = s.files["/export/2026-12-29/cam_car.pcap.gz"]
        s.files["/export/2026-12-29/cam_car.pcap.gz"] = good[:len(good) // 2]       # damaged at the source
        problems, _ = run(s, data, since="2026-12-28")
        assert len(problems) == 1 and "2026-12-29 product" in problems[0], problems
        assert held(data) == ["2026-12-28", "2026-12-29"] and held(data, "daily") == ["2026-12-28"]


def later(days):
    return time.time() + days * 86400


def test_a_capture_goes_after_seven_days_and_is_not_fetched_again():
    with setup() as (s, data):
        cap = O.raw_path(data, "2026-12-29", "cam_car")
        run(s, data)
        run(s, data, now=later(6.9))
        assert os.path.exists(cap)
        problems, out = run(s, data, now=later(7.1))
        assert problems == [] and "capture deleted" in out and not os.path.exists(cap)
        assert held(data) == [] and held(data, "daily") == ["2026-12-29"]
        gone, got = O.records(data, "deleted.jsonl"), O.records(data, "index.jsonl")
        assert len(gone) == 1 and gone[0]["sha256"] == got[0]["sha256"] and gone[0]["product"] == O.OC.VERSION
        run(s, data, now=later(8))
        run(s, data, day="2026-12-29", now=later(8))
        assert len(s.exports()) == 1
        run(s, data, day="2026-12-29", refetch=True)               # back, and young again
        assert len(s.exports()) == 2 and os.path.exists(cap)
        run(s, data, now=later(6.9))
        assert os.path.exists(cap)


def test_what_stops_a_deletion():
    def damaged(s, data):
        p = O.OC.paths(os.path.join(data, "daily"), "2026-12-29")[0]
        with open(p, "r+b") as f:
            f.truncate(os.path.getsize(p) // 2)

    def no_extract(s, data):
        os.remove(O.OC.extract_path(O.OC.paths(os.path.join(data, "daily"), "2026-12-29")[0]))

    def not_recorded(s, data):
        os.remove(os.path.join(data, "raw", "index.jsonl"))

    def changed(s, data):
        s.files["/export/2026-12-29/cam_car.pcap.gz"] += b"more"

    def unlisted(s, data):
        del s.files["/export/2026-12-29/cam_car.pcap.gz"]

    def source_down(s, data):
        s.catalog = lambda: {"days": []}

    for spoil in (damaged, no_extract, not_recorded, changed, unlisted, source_down):
        with setup() as (s, data):
            run(s, data)
            spoil(s, data)
            _, out = run(s, data, now=later(30))
            assert os.path.exists(O.raw_path(data, "2026-12-29", "cam_car")), spoil.__name__
            assert "deleted" not in out and (spoil is source_down or "stays: " in out), (spoil.__name__, out)
    with setup() as (s, data):                                     # a dry run, and a type with no product
        run(s, data)
        other = O.raw_path(data, "2026-12-29", "cam_bus")
        with open(other, "wb") as f:
            f.write(b"x")
        run(s, data, dry_run=True, now=later(30))
        assert os.path.exists(O.raw_path(data, "2026-12-29", "cam_car"))
        run(s, data, now=later(30))
        assert os.path.exists(other) and not os.path.exists(O.raw_path(data, "2026-12-29", "cam_car"))


def test_catalogue_entries_that_are_not_well_formed_are_left_out():
    with setup() as (s, data):
        s.extra_days = [{"day": "../../up", "files": {"cam_car": {"bytes": 5}}}, {"day": "2099-01-01"},
                        {"day": "2099-01-02", "files": {"../x": {"bytes": 5}, "cam_car": {"bytes": "5"}}}]
        cat = O.read_catalog(base=s.base)
        assert "../../up" not in cat and cat["2099-01-02"] == {} and cat["2026-12-29"]["cam_car"] > 0
        assert not any("example" in p for p, _, _ in s.asked)


def test_limits_time_and_space():
    with setup() as (s, data):
        problems, out = run(s, data, max_minutes=-1)
        assert problems == [] and "time is up" in out and s.exports() == []
        O.KEEP_FREE = 10 ** 18
        try:
            problems, _ = run(s, data)
            assert "left on the drive" in problems[0] and s.exports() == []
        finally:
            O.KEEP_FREE = 0
        dest = os.path.join(data, "raw", "x", "f")
        try:
            O.download(f"{s.base}/export/2026-12-29/cam_car.pcap.gz", dest, 10 ** 6, time.monotonic() - 1)
            raise AssertionError("no FetchError")
        except O.FetchError as ex:
            assert "the next run resumes" in str(ex)


def test_the_source_down_still_reduces_held_days_and_leaves_a_flag():
    with setup() as (s, data):
        run(s, data)
        for f in os.listdir(os.path.join(data, "daily")):
            os.remove(os.path.join(data, "daily", f))
        base, O.run.__defaults__ = O.run.__defaults__, O.run.__defaults__[:-1] + ("http://127.0.0.1:9",)
        flag = os.path.join(os.path.dirname(data), "logs", "OTM_FAILED.txt")
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                assert O.main(["--data", data]) == 1
                assert held(data, "daily") == ["2026-12-29"] and "catalogue" in open(flag, encoding="utf-8").read()
                O.run.__defaults__ = base[:-1] + (s.base,)
                assert O.main(["--data", data]) == 0
        finally:
            O.run.__defaults__ = base
        assert not os.path.exists(flag)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
    print("test_opentrafficmap: ok")
