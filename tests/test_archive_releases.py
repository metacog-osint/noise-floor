"""Private archive lanes sea and swx: the public releases whose files are replaced in place.

daily.yml's job archive-releases downloads sea-data-YYYY-MM, swx-data-YYYY-MM and swx-data-history
(tools/release_mirror.py) and puts them into the private archive (tools/tic_archive.py). The tests check that:
  - every release family the tools upload to with --clobber is mirrored, or is listed as one whose file names are
    never reused (so a new family can't slip past);
  - the mirror reads this month's and last month's releases, skips a release that doesn't exist, tries again after a
    passing GitHub failure and fails on any other;
  - the workflow's own put, run against a local DirStore on a mirrored folder, restores every file byte for byte, and a
    day file that a later run replaces stays restorable from the snapshot that held it;
  - the step's bash downloads with the public token and puts with the archive token, fails without the archive token,
    and tries both lanes even when one fails.

Run as a plain script: python tests/test_archive_releases.py"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tests"))
import release_mirror as M  # noqa: E402
import tic_archive as ta  # noqa: E402
import pc_archive  # noqa: E402
from test_archive_pnt_science import (BASH, FIRST, PROGRAM, SECOND, WORKFLOWS, arg, run_archive,  # noqa: E402
                                      run_script, steps, tree)

WF, JOB, STEP = "daily.yml", "archive-releases", "Private archive (sea and space weather releases, to tic-archive)"
# Release families whose file names are never reused, so nothing in them is replaced: one file per notice or bulletin,
# named for its issue time, and the append-only sun-alert history (tools/release_archive.py, unique asset names).
WRITE_ONCE = {"swx-notices", "swx-advisories", "sun-alerts"}
NOW = datetime(2026, 12, 16, 6, 0, tzinfo=timezone.utc)


def family(tag: str) -> str:
    return re.sub(r"-(\{[^}]*\}|YYYY(-MM)?|\d{4}(-\d{2})?)$", "", tag)


class TestFamilies(unittest.TestCase):
    def test_every_replaced_release_family_is_mirrored(self):
        """Each sea-/swx-/sun- release tag written in tools/ is a mirrored family or a write-once one."""
        found = set()
        for p in (ROOT / "tools").glob("*.py"):
            for m in re.finditer(r"""["']((?:sea|swx|sun)-[a-z]+(?:-[a-z]+)*)(?=-\{|["'])""",
                                 p.read_text(encoding="utf-8")):
                found.add(m.group(1))
        found -= {"swx-aurora-geoelectric", "sun-alerts-history", "sea-unnamed"}   # asset names and an area id, not release tags
        mirrored = {family(t) for pats in M.LANES.values() for t in pats}
        self.assertIn("sea-data", found)
        self.assertIn("swx-data-history", found)
        self.assertEqual(found - mirrored - WRITE_ONCE, set(), "a release family is neither mirrored nor write-once")
        self.assertEqual(mirrored & WRITE_ONCE, set())

    def test_this_month_and_last(self):
        self.assertEqual(M.tags("sea", NOW), ["sea-data-2026-12", "sea-data-2026-11"])
        self.assertEqual(M.tags("swx", NOW), ["swx-data-2026-12", "swx-data-2026-11", "swx-data-history"])
        self.assertEqual(M.tags("sea", datetime(2027, 1, 1, tzinfo=timezone.utc)), ["sea-data-2027-01", "sea-data-2026-12"])

    def test_lane_names_are_new_and_no_name_extends_another(self):
        names = set(pc_archive.LANES) | {lane for w in WORKFLOWS.values() for lane in w[2]}
        for lane in M.LANES:
            self.assertNotIn(lane, names)
            self.assertTrue(ta.NAME_RE.match(lane))
            for other in names:
                self.assertFalse(lane.startswith(other + "-") or other.startswith(lane + "-"), (lane, other))


class FakeGh:
    """gh release view/download against a dict {tag: {name: bytes}}; `fail` lists (tag, verb, stderr) once each."""

    def __init__(self, releases, fail=()):
        self.releases, self.fail, self.calls = releases, list(fail), []

    def __call__(self, argv, **_):
        self.calls.append(argv)
        verb, tag = argv[2], argv[3]
        for i, (t, v, err) in enumerate(self.fail):
            if (t, v) == (tag, verb):
                del self.fail[i]
                return subprocess.CompletedProcess(argv, 1, "", err)
        if tag not in self.releases:
            return subprocess.CompletedProcess(argv, 1, "", "release not found")
        if verb == "view":
            assets = [{"name": n, "size": len(b)} for n, b in self.releases[tag].items()]
            return subprocess.CompletedProcess(argv, 0, json.dumps({"assets": assets}), "")
        folder = Path(argv[argv.index("-D") + 1])
        for n, b in self.releases[tag].items():
            (folder / n).write_bytes(b)
        return subprocess.CompletedProcess(argv, 0, "", "")


class TestMirror(unittest.TestCase):
    def test_downloads_every_file_and_skips_missing_releases(self):
        rel = {"swx-data-2026-12": {"2026-12-15.swx.json": b'{"complete":false}', "2026-12-14.hf-beacons.json": b"[]"},
               "swx-data-history": {"swx-history.json": b'{"days":[]}'}}
        with tempfile.TemporaryDirectory() as td:
            got = M.mirror("swx", Path(td), NOW, FakeGh(rel), lambda s: None)
            self.assertEqual((got["releases"], got["files"]), (2, 3))
            self.assertEqual(sorted(tree(Path(td))), ["swx-data-2026-12/2026-12-14.hf-beacons.json",
                                                      "swx-data-2026-12/2026-12-15.swx.json",
                                                      "swx-data-history/swx-history.json"])

    def test_tries_again_after_a_passing_failure_and_fails_on_others(self):
        rel = {"sea-data-2026-12": {"2026-12-16.sea.json": b"{}"}}
        with tempfile.TemporaryDirectory() as td:
            gh = FakeGh(rel, [("sea-data-2026-12", "download", "HTTP 502")])
            self.assertEqual(M.mirror("sea", Path(td), NOW, gh, lambda s: None)["files"], 1)
        with tempfile.TemporaryDirectory() as td:
            gh = FakeGh(rel, [("sea-data-2026-12", "view", "HTTP 401: Bad credentials")] * 3)
            with self.assertRaises(RuntimeError):
                M.mirror("sea", Path(td), NOW, gh, lambda s: None)


class TestRoundTrip(unittest.TestCase):
    def put(self):
        (call,) = [c for c in re.findall(r"tic_archive\.py (put [^\n|;&]*)", steps(WF, JOB)[STEP])]
        return shlex.split(call)

    def test_put_reads_the_mirror_folder_with_no_exclusions(self):
        argv = self.put()
        self.assertEqual((arg(argv, "--program"), arg(argv, "--lane"), arg(argv, "--src"), arg(argv, "--exclude")),
                         ([PROGRAM], ["$lane"], ["$dest"], []))

    def test_every_file_restores_and_a_replaced_day_stays_restorable(self):
        for lane in M.LANES:
            with tempfile.TemporaryDirectory() as td:
                td = Path(td)
                run, store = td / "run", td / "store"
                tags = M.tags(lane, NOW)
                first = {tags[0]: {"2026-12-16.x.json": b'{"windows":[1]}' * 40, "2026-12-15.x.json": b"done" * 90},
                         tags[1]: {"2026-11-30.x.json": b"november" * 30}}
                dest = run / "mirror"
                argv = [t.replace("$lane", lane).replace("$dest", str(dest)) for t in self.put()]
                M.mirror(lane, dest, NOW, FakeGh(first), lambda s: None)
                want_first = tree(dest)
                self.assertEqual(run_archive(argv, run, store, FIRST), 0, lane)
                second = {**first, tags[0]: {**first[tags[0]], "2026-12-16.x.json": b'{"windows":[1,2]}' * 40}}
                M.mirror(lane, dest, NOW, FakeGh(second), lambda s: None)    # the hourly run rewrote today's file
                want_second = tree(dest)
                self.assertEqual(run_archive(argv, run, store, SECOND), 0, lane)
                (tag,) = [p.name for p in store.iterdir()]
                self.assertRegex(tag, rf"^noisefloor-{lane}-\d{{4}}-\d{{2}}$")       # the month the test runs in
                snaps = sorted(n.name for n in (store / tag).iterdir() if n.name.endswith(".files.json"))
                self.assertEqual(len(snaps), 2)
                for snap, want in zip(snaps, (want_first, want_second)):
                    out = td / snap
                    self.assertEqual(run_archive(["restore", "--program", PROGRAM, "--lane", lane, "--dest", str(out),
                                                  "--snapshot", snap], run, store), 0)
                    self.assertEqual(tree(out), want, (lane, snap))
                self.assertNotEqual(want_first, want_second)


@unittest.skipUnless(BASH, "needs bash, as the runner has")
class TestStepShell(unittest.TestCase):
    """The step's script under bash -eo pipefail, with python3 replaced by a stand-in that records each call and the
    token it ran with, writes a file for a mirror unless the lane is in EMPTY, and fails the steps named in FAIL."""

    def case(self, token: str, fail: str = "", empty: str = "") -> tuple[int, list[str], str]:
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            env = {k: v for k, v in os.environ.items() if k in ("PATH", "SYSTEMROOT", "TEMP", "TMP", "HOME")}
            env.update(PUBLIC_TOKEN="pub", ARCHIVE_TOKEN=token, CALLS=(td / "calls.txt").as_posix(), FAIL=fail,
                       EMPTY=empty, RUNNER_TEMP=td.as_posix())
            stub = ('python3() { local s="$1" lane="$3"; [ "$s" = tools/tic_archive.py ] && lane="$6"; '
                    'echo "$GH_TOKEN $s $lane" >> "$CALLS"; '
                    'case " $FAIL " in *" $s:$lane "*) return 1;; esac; '
                    'if [ "$s" = tools/release_mirror.py ]; then case " $EMPTY " in *" $lane "*) ;; '
                    '*) mkdir -p "$5/t" && echo x > "$5/t/f";; esac; fi; return 0; }\n')
            r = subprocess.run([BASH, "--noprofile", "--norc", "-eo", "pipefail", "-c",
                                stub + run_script(steps(WF, JOB)[STEP])],
                               cwd=td, env=env, capture_output=True, text=True, timeout=60)
            calls = (td / "calls.txt").read_text().splitlines() if (td / "calls.txt").exists() else []
            return r.returncode, calls, r.stdout + r.stderr

    def test_public_token_reads_archive_token_puts(self):
        rc, calls, _ = self.case("arch")
        self.assertEqual(rc, 0)
        self.assertEqual(calls, ["pub tools/release_mirror.py sea", "arch tools/tic_archive.py sea",
                                 "pub tools/release_mirror.py swx", "arch tools/tic_archive.py swx"])

    def test_no_archive_token_fails_before_reading(self):
        rc, calls, out = self.case("")
        self.assertEqual((rc, calls), (1, []))
        self.assertIn("::error::secret TIC_ARCHIVE_TOKEN is not set", out)

    def test_an_empty_mirror_puts_nothing(self):
        rc, calls, out = self.case("arch", empty="sea")
        self.assertEqual(rc, 0)
        self.assertNotIn("arch tools/tic_archive.py sea", calls)
        self.assertIn("sea: no release file to archive", out)

    def test_a_failed_lane_does_not_stop_the_other_and_fails_the_step(self):
        for fail, other in (("tools/release_mirror.py:sea", "arch tools/tic_archive.py swx"),
                            ("tools/tic_archive.py:sea", "arch tools/tic_archive.py swx"),
                            ("tools/release_mirror.py:swx", "arch tools/tic_archive.py sea")):
            rc, calls, out = self.case("arch", fail=fail)
            self.assertEqual(rc, 1, fail)
            self.assertIn(other, calls, fail)
            self.assertIn("::error::a lane did not reach the private archive", out)


class TestJob(unittest.TestCase):
    def test_job_stands_alone_and_is_bounded(self):
        from test_archive_pnt_science import job_text
        text = job_text(WF, JOB)
        self.assertNotIn("needs:", text)
        self.assertRegex(text, r"(?m)^    timeout-minutes: 15$")
        self.assertIn("timeout-minutes: 12", steps(WF, JOB)[STEP])
        self.assertEqual(set(re.findall(r"secrets\.([A-Z_]+)", text)), {"TIC_ARCHIVE_TOKEN"})


if __name__ == "__main__":
    unittest.main()
