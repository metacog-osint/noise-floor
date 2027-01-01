#!/usr/bin/env python3
"""Tests for tools/station_seconds.py and tools/station_seconds_job.py, with small made-up files.
Plain script: python tests/test_station_seconds.py"""
import contextlib
import csv
import gzip
import io
import json
import os
import re
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from unittest import mock

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import station_seconds as SS  # noqa: E402
import station_seconds_job as SJ  # noqa: E402

TYPES = ["L1", "L2", "L5", "C1", "P1", "C2", "P2", "C5", "S1", "S2", "S5"]     # 11 observables: 3 lines a satellite
DAY1 = date(2027, 1, 1)


def head(types=TYPES, version="2.11"):
    lines = [(f"{version:>9}           OBSERVATION DATA    M", "RINEX VERSION / TYPE"),
             ("1234                TEST RECEIVER       1.0", "REC # / TYPE / VERS"),
             ("5678                TEST ANTENNA", "ANT # / TYPE")]
    for k in range(0, len(types), 9):
        lines.append(((f"{len(types):6d}" if not k else " " * 6) + "".join(f"{t:>6}" for t in types[k:k + 9]),
                      "# / TYPES OF OBSERV"))
    return "".join(f"{a:<60}{b}\n" for a, b in lines) + " " * 60 + "END OF HEADER\n"


def epoch(day, sec, sats, s1=45.0, s2=40.0, s5=50.0, flag=0):
    """One epoch. sats: names such as "G05"; "   " is a blank entry, which still has its lines."""
    first = f" {day:%y} {day.month:2d} {day.day:2d} {sec // 3600:2d} {sec // 60 % 60:2d}{sec % 60:11.7f}  {flag}{len(sats):3d}"
    out = ""
    for k in range(0, len(sats), 12):
        out += (first if not k else " " * 32) + "".join(sats[k:k + 12]) + "\n"
    for s in sats:
        v = [1.0] * 8 + ([s1, s2, s5] if s.strip() else [None] * 3)
        for k in range(0, len(v), 5):
            out += "".join(" " * 16 if x is None else f"{x:14.3f}  " for x in v[k:k + 5]).rstrip() + "\n"
    return out


def rinex(path, body, **kw):
    with gzip.open(path, "wt", encoding="latin-1", newline="") as f:
        f.write(head(**kw) + body)


SATS = [f"G{g:02d}" for g in range(1, 7)]


class Read(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.p = os.path.join(t.name, "x.gz")

    def read(self, body, **kw):
        rinex(self.p, body, **kw)
        return SS.read_rinex(self.p, DAY1)

    def test_values_and_header(self):
        m, info = self.read(epoch(DAY1, 0, SATS, 45.25, 38.5, 51.126) + epoch(DAY1, 86399, SATS))
        self.assertEqual(m.shape, (3, 33, 86400))
        self.assertEqual(m[:, 1, 0].tolist(), [4525, 3850, 5113])
        self.assertEqual(m[0, 6, 86399], 4500)
        self.assertEqual(int((m > 0).sum()), 2 * 6 * 3)
        self.assertEqual((info["receiver"], info["antenna"], info["epochs"]), ("TEST RECEIVER 1.0", "TEST ANTENNA", 2))

    def test_blank_satellite_entry(self):
        m, _ = self.read(epoch(DAY1, 0, ["G01", "   ", "G03", "G04"]) + epoch(DAY1, 1, ["G01", "G03"]))
        self.assertEqual(np.flatnonzero(m[0, :, 0]).tolist(), [1, 3, 4])
        self.assertEqual(np.flatnonzero(m[0, :, 1]).tolist(), [1, 3])

    def test_event_record_inside_the_file(self):
        note = f"{'':28}4{2:3d}\n" + f"{'ANTENNA CHECKED':<60}COMMENT\n" + f"{'SECOND NOTE':<60}COMMENT\n"
        m, info = self.read(epoch(DAY1, 0, SATS) + note + epoch(DAY1, 1, SATS))
        self.assertEqual((info["event_records"], info["epochs"]), (1, 2))
        self.assertTrue((m[0, 1:7, :2] == 4500).all())

    def test_changed_observables_are_refused(self):
        note = f"{'':28}4{1:3d}\n" + f"{'     2    L1    S1':<60}# / TYPES OF OBSERV\n"
        with self.assertRaises(SS.BadFile):
            self.read(epoch(DAY1, 0, SATS) + note)

    def test_more_than_12_satellites_and_other_systems(self):
        sats = [f"R{g:02d}" for g in range(1, 9)] + [f"G{g:02d}" for g in range(1, 9)]
        m, _ = self.read(epoch(DAY1, 5, sats))
        self.assertEqual(np.flatnonzero(m[0, :, 5]).tolist(), list(range(1, 9)))

    def test_other_dates_are_left_out(self):
        m, info = self.read(epoch(DAY1, 0, SATS) + epoch(DAY1, 1, SATS) + epoch(date(2027, 1, 2), 0, SATS, 30.0))
        self.assertEqual((info["epochs"], int(m[0, 1, 0])), (2, 4500))

    def test_small_reads_give_the_same_result(self):
        body = "".join(epoch(DAY1, s, SATS, 40 + s % 7) for s in range(300))
        whole, _ = self.read(body)
        for size in (997, 4096):
            again, _ = SS.read_rinex(self.p, DAY1, chunk=size)
            self.assertTrue(np.array_equal(whole, again))

    def test_usable(self):
        _, half_minute = self.read("".join(epoch(DAY1, s, SATS) for s in range(0, 86400, 30)))
        self.assertEqual(SS.usable(half_minute), "sampled every 30 seconds")
        _, short = self.read("".join(epoch(DAY1, s, SATS) for s in range(100)))
        self.assertEqual(SS.usable(short), "less than one hour of data")
        self.assertEqual(SS.usable({"epochs": 0, "step": 0}), "no observations in the file")
        self.assertIsNone(SS.usable({"epochs": 86000, "step": 1}))

    def test_not_rinex_2(self):
        with self.assertRaises(SS.BadFile):
            self.read("", version="3.04")


def strengths(day, drops=(), gap=None, sats=8):
    """One made-up day: steady satellites with small noise. drops: (first second, seconds, dB). gap: seconds with no
    data."""
    rng = np.random.default_rng(day.toordinal())
    m = np.zeros((3, 33, 86400), np.int16)
    m[:, 1:sats + 1] = 4500 + rng.integers(-30, 31, (3, sats, 86400))
    for a, n, db in drops:
        m[0, 1:sats + 1, a:a + n] -= int(db * 100)
    if gap:
        m[:, :, gap[0]:gap[1]] = 0
    return m


class Score(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # five earlier days across the change of year, the fewest that give a usual strength
        cls.held = {DAY1 - timedelta(k): SS.bins(strengths(DAY1 - timedelta(k))) for k in range(1, 7)}

    def test_drop_is_found_and_dated_in_utc(self):
        strict, sensitive, s = SS.score_day("test", DAY1, strengths(DAY1, [(43218, 10, 6)]), self.held)
        self.assertEqual(len(strict), 1)
        r = dict(zip(SS.EVENT_FIELDS, strict[0]))
        self.assertEqual((r["start_utc"], r["end_utc"], r["duration_s"], r["flagged_s"], r["weekday"]),
                         ("2027-01-01T12:00:00Z", "2027-01-01T12:00:09Z", 10, 10, "Fri"))
        self.assertAlmostEqual(r["typical_drop_db"], -6, delta=0.3)
        self.assertEqual((r["satellites_expected"], r["l2_change_db"]), (8, 0.0))
        self.assertEqual(len(sensitive), 1)
        self.assertEqual(s["earlier_days"], 6)

    def test_first_seconds_of_the_gps_day_are_the_day_before_in_utc(self):
        self.assertEqual(SS.utc(DAY1, 0), "2026-12-31T23:59:42Z")

    def test_gap_is_no_data_and_not_an_event(self):
        strict, _, s = SS.score_day("test", DAY1, strengths(DAY1, gap=(3600, 10800)), self.held)
        self.assertEqual((strict, s["seconds_no_data"]), ([], 7200))
        self.assertEqual(s["windows_ok"][4:9], "00000")
        self.assertEqual((s["windows_ok"][0], s["windows_ok"][12], len(s["windows_ok"])), ("1", "1", 96))

    def test_too_few_earlier_days_are_not_scored(self):
        few = dict(list(self.held.items())[:3])
        strict, sensitive, s = SS.score_day("test", DAY1, strengths(DAY1, [(43218, 10, 6)]), few)
        self.assertEqual((strict, sensitive, s["seconds_scored"], s["seconds_not_scored"]), ([], [], 0, 86400))

    def test_only_the_16_days_before_count(self):
        later = {**{DAY1 + timedelta(k): SS.bins(strengths(DAY1)) for k in range(0, 2)},
                 DAY1 - timedelta(17): SS.bins(strengths(DAY1))}
        level, _ = SS.usual(later, DAY1, 0)
        self.assertFalse(np.isfinite(level).any())
        self.assertEqual(SS.earlier_days(set(later), DAY1), 0)

    def test_join_flags(self):
        f = np.zeros(200, bool)
        f[[10, 11, 42]] = True          # 31 apart: one event
        f[[100, 101]] = True            # two seconds only: no event
        self.assertEqual(SS.join_flags(f), [[10, 42, 3]])


class Repeat(unittest.TestCase):
    days = [date(2026, 12, 7) + timedelta(k) for k in range(28)]

    def search(self, events, ok="1" * 96):
        return SS.repeat_search({d: ok for d in self.days}, events, 20, simulations=4000)

    def test_weekday_event_is_found(self):
        ev = [f"{d}T12:{5 + d.day % 9:02d}:00Z" for d in self.days if d.weekday() < 5]
        r = self.search(ev)["weekdays"]
        self.assertEqual((r["result"], r["hits"], r["days"], r["days_scored_in_window"]), ("repeat event", 20, 20, 20))
        self.assertTrue("11:15" <= r["window_start_utc"] <= "12:00", r)
        self.assertLess(r["corrected_chance"], 0.01)

    def test_random_times_are_not(self):
        rng = np.random.default_rng(3)
        ev = [f"{d}T{int(h):02d}:30:00Z" for d in self.days for h in rng.integers(0, 24, 2)]
        for r in self.search(ev).values():
            self.assertEqual(r["result"], "no repeat event")

    def test_unscored_windows_do_not_count(self):
        ev = [f"{d}T12:05:00Z" for d in self.days]
        self.assertEqual(self.search(ev, ok="0" * 96)["all days"]["result"], "no events")
        self.assertEqual(SS.repeat_search({}, [], 80)["weekdays"]["result"], "no events")

    def test_shared_starts(self):
        row = lambda s, t: {"station": s, "start_utc": t, "duration_s": "5", "strongest_drop_db": "-6"}  # noqa: E731
        g = SS.shared_starts([row("aaaa", "2027-01-01T10:00:00Z"), row("bbbb", "2027-01-01T10:00:20Z"),
                              row("aaaa", "2027-01-01T12:00:00Z"), row("aaaa", "2027-01-01T12:00:10Z")])
        self.assertEqual([[x["station"] for x in y] for y in g], [["aaaa", "bbbb"]])


class Names(unittest.TestCase):
    def test_file_names_over_the_change_of_year(self):
        base = "https://noaa-cors-pds.s3.amazonaws.com/rinex/"
        self.assertEqual(SJ.url_of("ncnw", date(2026, 12, 31)), base + "2026/365/ncnw/ncnw3650.26o.gz")
        self.assertEqual(SJ.url_of("ncnw", DAY1), base + "2027/001/ncnw/ncnw0010.27o.gz")
        self.assertEqual(SJ.tag_of(DAY1), "station-seconds-2027-01")

    def test_station_list(self):
        s = SJ.read_stations()
        self.assertEqual((len(s), len(set(s))), (40, 40))
        self.assertTrue(all(re.fullmatch(r"[a-z0-9]{4}", x) for x in s))

    def test_days(self):
        today = date(2027, 1, 10)
        d = SJ.parse_days([], today)
        self.assertEqual((d[0], d[-1], len(d)), (date(2026, 12, 16), date(2027, 1, 9), 25))
        self.assertEqual(SJ.parse_days([], today, date(2027, 1, 5))[-1], date(2027, 1, 5))
        self.assertEqual(SJ.parse_days([], date(2027, 3, 1), date(2027, 1, 5)), [])
        self.assertEqual(SJ.parse_days(["2026-12-31:2027-01-02", "2026-12-31"], today),
                         [date(2026, 12, 31), DAY1, date(2027, 1, 2)])
        with self.assertRaises(SystemExit):
            SJ.parse_days(["2027-01-10"], today)


class Download(unittest.TestCase):
    """download() against a server on this machine."""

    def test_states(self):
        import http.server
        import threading

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                same = self.headers.get("If-None-Match") == '"a"'
                code = {"/gone": 404, "/broken": 503}.get(self.path, 304 if same else 200)
                self.send_response(code)
                if code == 200:
                    self.send_header("ETag", '"a"')
                    self.send_header("Content-Length", "9" if self.path == "/short" else "4")
                    self.end_headers()
                    self.wfile.write(b"data")
                else:
                    self.end_headers()

            def log_message(self, *a):
                pass

        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        u = f"http://127.0.0.1:{srv.server_port}"
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, "f")
            self.assertEqual(SJ.download(u + "/ok", p), ("new", '"a"'))
            self.assertEqual(SJ.download(u + "/ok", p, '"a"'), ("same", '"a"'))
            self.assertEqual(SJ.download(u + "/gone", p), ("missing", None))
            self.assertEqual(SJ.download(u + "/broken", p, waits=(0,)), ("failed", "HTTP 503"))
            self.assertEqual(SJ.download(u + "/short", p, waits=())[0], "failed")


class FakeNoaa:
    """Stands in for download(): (station, day) -> ("new", bytes) content key, or nothing for a missing file."""

    def __init__(self):
        self.files, self.calls = {}, []

    def __call__(self, url, path, etag=None):
        name = url.rsplit("/", 1)[1]
        self.calls.append(name)
        if name not in self.files:
            return "missing", None
        if etag == name + str(self.files[name]):
            return "same", etag
        with open(path, "wb") as f:
            f.write(b"x")
        return "new", name + str(self.files[name])


def quick_score(station, day, m, held):
    """Stands in for score_day() where a test is not about scoring."""
    return [], [], {"earlier_days": SS.earlier_days(held, day), "seconds_scored": 86400, "windows_ok": "1" * 96}


class JobTest(unittest.TestCase):
    """The whole job over a folder store. The reader is replaced by one that returns made-up days, and only the first
    test scores them for real, which keeps this fast; the reader and the scoring have their own tests above."""

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.store = SJ.FolderStore(os.path.join(t.name, "store"))
        self.noaa = FakeNoaa()
        self.content = {}           # day -> (strengths, info) for station aaaa
        self.now = None
        self.patch("read_rinex", self.read)
        self.patch("SIMULATIONS", 1000)
        if self._testMethodName != "test_collect_score_retry_and_search":
            self.patch("score_day", quick_score)

    def patch(self, name, value):
        p = mock.patch.object(SS, name, value)
        p.start()
        self.addCleanup(p.stop)

    def read(self, path, day):
        c = self.content[day]
        if isinstance(c, Exception):
            raise c
        return c

    def publish(self, day, m=None, epochs=86400, step=1, version=1):
        self.content[day] = (strengths(day) if m is None else m, {"epochs": epochs, "step": step, "event_records": 0})
        self.noaa.files[SJ.url_of("aaaa", day).rsplit("/", 1)[1]] = version

    def job(self, today):
        w = tempfile.TemporaryDirectory()
        self.addCleanup(w.cleanup)
        self.log = SJ.Log()
        return SJ.Job(self.store, ["aaaa", "bbbb"], w.name, self.log, today, get=self.noaa, workers=1)

    def go(self, days, today, **kw):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.job(today).run(days, **kw)
        return out.getvalue()

    def text(self, day, name):
        with open(os.path.join(self.store.root, SJ.tag_of(day), name), encoding="utf-8") as f:
            return f.read()

    def state(self, day, station="aaaa"):
        return json.loads(self.text(day, f"{day}.stations.json"))["stations"][station]

    def test_collect_score_retry_and_search(self):
        days = [date(2026, 12, 27) + timedelta(k) for k in range(6)]        # 27 Dec to 1 Jan
        late = date(2026, 12, 28)
        for d in days:
            if d != late:
                self.publish(d, strengths(d, [(43218, 10, 6)]) if d == DAY1 else None)
        printed = self.go(days, date(2027, 1, 2), search="no")

        # the missing file and the station with no files are listed, and nothing calls them quiet
        self.assertEqual((self.state(late)["state"], self.state(late)["reason"]), ("no data", "not at NOAA"))
        missing = list(csv.DictReader(io.StringIO(self.text(late, "2026-12.missing.csv"))))
        self.assertIn(("2026-12-28", "aaaa", "not at NOAA"), [(r["gps_day"], r["station"], r["reason"]) for r in missing])
        self.assertEqual(sum(r["station"] == "bbbb" for r in missing), 5)
        # four earlier days are too few, except near the start of the day, where the shifted path of a day before the
        # gap runs into the missing day's hours
        self.assertEqual(self.state(DAY1)["score"]["earlier_days"], 4)
        self.assertLess(self.state(DAY1)["score"]["seconds_scored"], 1000)

        # the late file arrives: the day is read, and 1 January is scored again with five earlier days
        self.publish(late)
        self.noaa.calls.clear()
        printed += self.go(days, date(2027, 1, 3), search="yes")
        self.assertEqual(self.noaa.calls.count("aaaa3620.26o.gz"), 1)
        self.assertNotIn("aaaa0010.27o.gz", self.noaa.calls)        # a full day is not read again
        self.assertEqual(self.state(late)["state"], "collected")
        self.assertEqual(self.state(DAY1)["score"]["earlier_days"], 5)
        rows = list(csv.DictReader(io.StringIO(self.text(DAY1, "2027-01-01.events.csv"))))
        self.assertEqual([(r["station"], r["start_utc"], r["duration_s"]) for r in rows],
                         [("aaaa", "2027-01-01T12:00:00Z", "10")])
        self.assertEqual(len(list(csv.DictReader(io.StringIO(self.text(DAY1, "2027-01-01.sensitive.csv"))))), 1)
        rep = json.loads(self.text(DAY1, "2027-01-01.repeat.json"))
        self.assertEqual((rep["first_day"], rep["last_day"], rep["rule"], rep["tests"]),
                         ("2026-12-05", "2027-01-01", "strict", 4))
        self.assertEqual(rep["stations"]["aaaa"]["strict_events"], 1)
        self.assertNotIn("aaaa3620.26o.gz", self.store.names(SJ.tag_of(late)))      # no raw file is kept

        # the public log holds the days and times only
        for line in printed.splitlines():
            self.assertRegex(line, r"^(\d{4}-\d\d-\d\d|weekly search) done in [\d.]+ min$")
        self.assertIn("aaaa", "\n".join(self.log.lines))

    def test_same_result_again_does_nothing(self):
        d = date(2026, 12, 30)
        self.publish(d)
        self.go([d], d + timedelta(1), search="no")
        names = self.store.names(SJ.tag_of(d))
        self.go([d], d + timedelta(1), search="no")
        self.assertEqual(sorted(names), sorted(self.store.names(SJ.tag_of(d))))

    def test_30_second_file_is_no_data(self):
        d = date(2026, 12, 30)
        self.publish(d, epochs=2880, step=30)
        self.go([d], d + timedelta(1), search="no")
        self.assertEqual((self.state(d)["state"], self.state(d)["reason"]), ("no data", "sampled every 30 seconds"))
        self.assertFalse([n for n in self.store.names(SJ.tag_of(d)) if ".strength." in n])
        self.publish(d, version=2)          # NOAA puts a one-second file in its place
        self.go([d], d + timedelta(2), search="no")
        self.assertEqual(self.state(d)["state"], "collected")

    def test_damaged_file_is_no_data_and_does_not_stop_the_run(self):
        d, e = date(2026, 12, 30), date(2026, 12, 31)
        self.publish(d)
        self.content[d] = ValueError("bad text")
        self.publish(e)
        self.go([d, e], DAY1, search="no")
        self.assertEqual(self.state(d)["reason"], "unreadable: ValueError")
        self.assertEqual(self.state(e)["state"], "collected")

    def test_short_day_is_replaced_by_a_fuller_one_only(self):
        d = date(2026, 12, 30)
        self.publish(d, strengths(d, gap=(40000, 86400)), epochs=40000)
        self.go([d], d + timedelta(1), search="no")
        self.publish(d, epochs=2880, step=30, version=2)
        self.go([d], d + timedelta(2), search="no")
        self.assertEqual((self.state(d)["state"], self.state(d)["file"]["epochs"]), ("collected", 40000))
        self.publish(d, version=3)
        self.go([d], d + timedelta(3), search="no")
        self.assertEqual(self.state(d)["file"]["epochs"], 86400)
        parts = [n for n in self.store.names(SJ.tag_of(d)) if ".strength." in n]
        self.assertEqual(sorted(parts), [f"{d}.strength.1.zip", f"{d}.strength.2.zip"])     # the first part stays
        job = self.job(d + timedelta(3))
        job.load_states([d])
        job.fetch_strengths([d])
        with np.load(job.npz("aaaa", d)) as z:
            self.assertTrue((z["M"][0, 1] > 0).all())                                       # the newer part counts

    def test_tries_end_after_25_days(self):
        d = date(2026, 12, 1)
        entry = {"state": "no data", "reason": "not at NOAA"}
        self.assertTrue(SJ.wants_reading(entry, d, d + timedelta(25)))
        self.assertFalse(SJ.wants_reading(entry, d, d + timedelta(26)))
        self.assertTrue(SJ.wants_reading(None, d, d + timedelta(28)))       # a first look is always allowed

    def test_time_limit(self):
        d = date(2026, 12, 30)
        self.publish(d)
        with mock.patch.object(SJ.Job, "out_of_time", lambda self: True):
            self.assertIn("time limit", self.go([d], DAY1))
        self.assertEqual(self.store.names(SJ.tag_of(d)), {})

    def test_search_is_weekly(self):
        d = date(2026, 12, 30)
        for k, made in ((0, True), (6, False), (7, True)):
            self.go([d + timedelta(k)], d + timedelta(k + 1))
            day = d + timedelta(k)
            self.assertEqual(f"{day}.repeat.json" in self.store.names(SJ.tag_of(day)), made, k)


class PublicLog(unittest.TestCase):
    def main(self, **patches):
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as t, contextlib.redirect_stdout(out), \
                mock.patch.multiple(SJ.Job, **patches):
            code = SJ.main(["2026-12-30", "--store", t])
            logs = []
            for a, _, b in os.walk(t):
                for n in b:
                    with open(os.path.join(a, n), encoding="utf-8") as f:
                        logs.append(f.read())
        return code, out.getvalue(), logs

    def test_error_text_stays_private(self):
        def run(self, *a):
            raise ValueError("secret ncnw result")
        code, printed, logs = self.main(run=run)
        self.assertEqual(code, 1)
        self.assertIn("ValueError at ", printed)
        self.assertNotIn("ncnw", printed)
        self.assertNotIn("result", printed)
        self.assertIn("secret ncnw result", logs[0])

    def test_gh_errors_show_the_status_only(self):
        r = mock.Mock(returncode=1, stderr="HTTP 403: secret ncnw text", stdout="")
        with mock.patch.object(SJ.subprocess, "run", return_value=r):
            with self.assertRaises(SJ.StoreError) as e:
                SJ.ReleaseStore("o/r", waits=()).put("t", "x")
        self.assertEqual(str(e.exception), "gh release view failed (HTTP 403)")

    def test_a_public_repository_is_refused(self):
        r = mock.Mock(returncode=0, stderr="", stdout="false\n")
        out = io.StringIO()
        with mock.patch.object(SJ.subprocess, "run", return_value=r), contextlib.redirect_stdout(out), \
                mock.patch.object(SJ.Job, "run") as run, mock.patch.object(SJ.ReleaseStore, "put"):
            self.assertEqual(SJ.main(["2026-12-30"]), 1)
        run.assert_not_called()
        self.assertIn("not private", out.getvalue())


class Workflow(unittest.TestCase):
    def test_results_cannot_leave_by_the_public_repository(self):
        with open(os.path.join(ROOT, ".github", "workflows", "station-seconds.yml"), encoding="utf-8") as f:
            text = f.read()
        self.assertEqual(set(re.findall(r"secrets\.([A-Z_]+)", text)), {"STATION_ARCHIVE_TOKEN"})
        self.assertIn("permissions:\n  contents: read\n", text)
        for bad in ("upload-artifact", "actions/cache", "GITHUB_STEP_SUMMARY", "github.token", "pull_request"):
            self.assertNotIn(bad, text)


if __name__ == "__main__":
    unittest.main()
