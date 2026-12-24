"""tools/feed_guard.py and its place in deploy-site.yml: a feed, a history log or a status board that fails does not stop
the site update, and does not pass unseen. The workflow's own commands are run, with no network. Run as a plain script."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tests"))
import feed_guard as G  # noqa: E402
import feed_history  # noqa: E402
import feed_v2  # noqa: E402
from test_feed_v2 import BOARD, DAYS  # noqa: E402

BASH = shutil.which("bash")
HISTORY, GUARD, FEEDS = "Log the feed's changes (release feed-history)", "Check the feed, or keep the last published one", \
    "Subscribable feeds (Atom and JSON Feed, site/feeds/)"
CONTRACTS, DEPLOY, LAST = "The fields other programs read are still there", "Deploy site/ to Cloudflare Pages", \
    "A fault in the feed or the status board turns the run red"


def feed(day, filled):
    """A real feed from the small board; `filled` as the history step leaves it, else as feed_v2 builds it."""
    out = feed_v2.build(BOARD, DAYS, now=datetime(2026, 10, day, 6, 12, tzinfo=timezone.utc))
    if filled:
        with tempfile.TemporaryDirectory() as t:
            feed_history.apply(out, Path(t), datetime(2026, 10, day, 6, 12, tzinfo=timezone.utc))
    else:
        for f in out["features"][:3]:                  # what a run without the history step lacks
            f["properties"].pop("last_change", None)
    return out


def put(path, doc):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(doc if isinstance(doc, str) else json.dumps(doc), encoding="utf-8")


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


NEW, LAST_ONE = feed(31, True), feed(30, True)
UNFILLED = feed(31, False)


def site_in(tmp, built, board=True):
    site = Path(tmp) / "site"
    (site / "data").mkdir(parents=True)
    if built is not None:
        put(site / "data" / "feed.geojson", built)
    if board:
        put(site / "data" / "board.json", {"built_utc": "2026-10-31T06:10Z", "brief": "b", "problems": ["x: y"], "stale": [],
                                             "freshness": {"aircraft_day": "2026-10-30", "board_built": "2026-10-31T06:10Z"},
                                             "freshness_layers": []})
    put(Path(tmp) / "last.geojson", LAST_ONE)
    return site


def test_good_feed_untouched():
    with tempfile.TemporaryDirectory() as t:
        site = site_in(t, NEW)
        before = (site / "data" / "feed.geojson").read_bytes()
        assert G.guard(str(site), str(Path(t) / "last.geojson")) == (True, None)
        assert (site / "data" / "feed.geojson").read_bytes() == before
        assert read(site / "data" / "board.json")["problems"] == ["x: y"]


def test_faults_keep_the_last_feed():
    lost = json.loads(json.dumps(NEW))
    for f in lost["features"]:
        f["properties"].pop("title")
    for built in (None, UNFILLED, "{not json", json.dumps(NEW).replace('"features"', '"x": NaN, "features"', 1), lost, []):
        with tempfile.TemporaryDirectory() as t:
            site = site_in(t, built)
            kept, fault = G.guard(str(site), str(Path(t) / "last.geojson"))
            assert not kept and "the last published one stays" in fault, fault
            assert read(site / "data" / "feed.geojson") == LAST_ONE
            b = read(site / "data" / "board.json")
            assert b["stale"] == [{"key": "feed", "name": "Item feed"}] and b["problems"][0] == "x: y"
            assert b["problems"][1].startswith("feed: this update's feed is not published")


def test_no_good_copy_leaves_the_feed_out():
    for last in ("missing.geojson", UNFILLED):
        with tempfile.TemporaryDirectory() as t:
            site = site_in(t, UNFILLED)
            path = Path(t) / "other.geojson"
            if not isinstance(last, str):
                put(path, last)
            kept, fault = G.guard(str(site), str(path))
            assert not kept and "the site has no feed" in fault and not (site / "data" / "feed.geojson").exists()
            assert "has no feed" in read(site / "data" / "board.json")["problems"][-1]


def steps():
    """[(name, text)] of the deploy job, in order."""
    text = (ROOT / ".github" / "workflows" / "deploy-site.yml").read_text(encoding="utf-8")
    out = []
    for chunk in re.split(r"(?m)^      - ", text.split("\n    steps:\n", 1)[1])[1:]:
        m = re.match(r"name: (.+)", chunk)
        out.append((m.group(1).strip() if m else chunk[:30], re.sub(r"(?m)^      #.*\n?", "", chunk)))
    return out


def command(text):
    m = re.search(r"(?m)^        run: \|\n((?:          .*\n|\s*\n)+)", text + "\n")
    return textwrap.dedent(m.group(1)) if m else re.search(r"(?m)^        run: (.+)$", text).group(1)


def run_steps(tmp, site):
    """Every command from the history step to the upload, as the workflow runs them: a failing step ends the job unless it
    says continue-on-error. gh fails or is not found, as when GitHub does not answer. Returns the names run and the guard's outputs."""
    tmp = Path(tmp)
    bin_ = tmp / "bin"
    bin_.mkdir()
    for name, body in (("gh", "echo 'gh: no answer' >&2; exit 1"), ("python3", f'exec "{Path(sys.executable).as_posix()}" "$@"')):
        (bin_ / name).write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8", newline="\n")
        (bin_ / name).chmod(0o755)
    env = {**os.environ, "RUNNER_TEMP": tmp.as_posix(), "GITHUB_OUTPUT": (tmp / "out.txt").as_posix(), "PYTHONUTF8": "1",
           "NF_LAST_FEED": (tmp / "last.geojson").as_posix(), "GITHUB_REPOSITORY": "nobody/nothing", "GH_TOKEN": "none",
           # only the two stand-ins and the shell's own tools: Windows would otherwise find the real gh.exe
           "PATH": os.pathsep.join([str(bin_), os.path.dirname(BASH), "/usr/bin", "/bin"][:2 if os.name == "nt" else 4])}
    (tmp / "release-files").mkdir()
    names = [n for n, _ in steps()]
    done = []
    for name, text in steps()[names.index(HISTORY):names.index(DEPLOY)]:
        if not re.search(r"(?m)^        run: ", text) or "cache" in name:
            continue
        cmd = command(text).replace(" tools/", f' "{ROOT.as_posix()}"/tools/')
        r = subprocess.run([BASH, "-eo", "pipefail", "-c", cmd], cwd=site.parent, env=env, capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=300)
        done.append((name, r.returncode))
        if r.returncode and "continue-on-error: true" not in text:
            raise AssertionError(f"the site update stops at '{name}':\n{r.stdout[-1500:]}{r.stderr[-1500:]}")
    out = dict(x.split("=", 1) for x in (tmp / "out.txt").read_text(encoding="utf-8").splitlines())
    return dict(done), out


def test_the_workflow_goes_on():
    """The history log fails for real (gh does not answer), then the feed is missing, then the board and the feed."""
    for built, board in ((UNFILLED, True), (None, True), (None, False)):
        with tempfile.TemporaryDirectory() as t:
            site = site_in(t, built, board)
            done, out = run_steps(t, site)
            assert done[HISTORY] != 0 and done[GUARD] == 0 and done[FEEDS] == 0 and done[CONTRACTS] == 0, done
            assert out["kept"] == "false" and "is not published" in out["fault"], out
            assert ("status board was not built" in out["fault"]) == (not board)
            assert read(site / "data" / "feed.geojson") == LAST_ONE and (site / "feeds" / "index.json").exists()
            assert (site / "data" / "board.json").exists() == board


def test_a_fault_shows_and_saves_nothing():
    """After the upload a step turns the run red, and a history that was not published is neither saved nor archived."""
    st, names = dict(steps()), [n for n, _ in steps()]
    assert names.index(HISTORY) < names.index(GUARD) < names.index(FEEDS) < names.index(CONTRACTS) < names.index(DEPLOY) < names.index(LAST)
    assert "id: feedguard" in st[GUARD] and "continue-on-error" not in st[GUARD]
    for n in names:
        if "feed history" in n:
            assert "steps.feedhistory.outcome == 'success' && steps.feedguard.outputs.kept == 'true'" in st[n], n
    cond = re.search(r"(?m)^        if: (.+)$", st[LAST]).group(1)
    assert "steps.feedguard.outputs.fault != ''" in cond and "steps.feedhistory.outcome == 'failure'" in cond and "!cancelled()" in cond
    r = subprocess.run([BASH, "-eo", "pipefail", "-c", command(st[LAST])], env={**os.environ, "FAULT": "the text"},
                       capture_output=True, text=True)
    assert r.returncode == 1 and "::error::" in r.stdout and "the text" in r.stdout


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
