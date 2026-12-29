"""tools/layer_release.py and its use by the daily layer jobs: a day the release already holds is copied in and
skipped, never made again; working tables round-trip through the work release. gh is faked: no network.
Run as a plain script: python tests/test_layer_release.py"""
import json
import os
import shutil
import sys
import tempfile
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import layer_release as LR  # noqa: E402


class FakeGh:
    """A release store in a folder: <root>/<tag>/<asset>. Records every call."""

    def __init__(self, root, fail=False):
        self.root, self.fail, self.calls = root, fail, []

    def __call__(self, *args):
        self.calls.append(args)
        ok = SimpleNamespace(returncode=0, stdout="", stderr="")
        if self.fail:
            return SimpleNamespace(returncode=1, stdout="", stderr="error connecting to api.github.com")
        cmd, tag = args[1], args[2]
        d = os.path.join(self.root, tag)
        if cmd == "view":
            if not os.path.isdir(d):
                return SimpleNamespace(returncode=1, stdout="", stderr="release not found")
            ok.stdout = json.dumps({"assets": [{"name": n} for n in sorted(os.listdir(d))], "tagName": tag})
            return ok
        if cmd == "create":
            os.makedirs(d)
            return ok
        if cmd == "upload":
            for p in args[5:]:
                shutil.copyfile(p, os.path.join(d, os.path.basename(p)))
            return ok
        if cmd == "download":
            dest = args[args.index("-D") + 1]
            pats = [args[i + 1] for i, a in enumerate(args) if a == "-p"]
            for n in pats:
                shutil.copyfile(os.path.join(d, n), os.path.join(dest, n))
            return ok
        raise AssertionError(args)


def put(root, tag, name, text="{}"):
    os.makedirs(os.path.join(root, tag), exist_ok=True)
    with open(os.path.join(root, tag, name), "w", encoding="utf-8") as f:
        f.write(text)


def quiet(*a, **k):
    pass


def test_assets_missing_release_is_empty_and_failure_raises():
    with tempfile.TemporaryDirectory() as td:
        assert LR.assets("s1-data", gh=FakeGh(td)) == set()
        put(td, "s1-data", "2026-12-01.s1.json")
        assert LR.assets("s1-data", gh=FakeGh(td)) == {"2026-12-01.s1.json"}
        try:
            LR.assets("s1-data", gh=FakeGh(td, fail=True))
            raise AssertionError("no error")
        except LR.ReleaseError:
            pass


def test_adopt_copies_only_published_days_missing_locally():
    with tempfile.TemporaryDirectory() as td:
        store, out = os.path.join(td, "store"), os.path.join(td, "out")
        put(store, "s6-data", "2026-12-12.s6.json", '{"day": "2026-12-12"}')
        put(store, "s6-data", "2026-12-13.s6.json", '{"day": "2026-12-13", "release": true}')
        put(store, "s6-data", "2026-11-01.s6.json")                         # outside the days asked about
        os.makedirs(out)
        with open(os.path.join(out, "2026-12-13.s6.json"), "w", encoding="utf-8") as f:
            f.write('{"day": "2026-12-13", "local": true}')
        got = LR.adopt_published("s6-data", out, ".s6.json", ["2026-12-12", "2026-12-13", "2026-12-14"],
                                 gh=FakeGh(store), log=quiet)
        assert got == ["2026-12-12"], got
        assert sorted(os.listdir(out)) == ["2026-12-12.s6.json", "2026-12-13.s6.json"]
        with open(os.path.join(out, "2026-12-13.s6.json"), encoding="utf-8") as f:
            assert json.load(f)["local"]                                       # a local copy is never replaced


def test_adopt_or_stop_on_unreadable_release():
    with tempfile.TemporaryDirectory() as td:
        old = LR._gh
        LR._gh = FakeGh(td, fail=True)
        try:
            assert LR.adopt_or_stop("s6-data", td, ".s6.json", ["2026-12-12"], log=quiet) is False
        finally:
            LR._gh = old


def test_work_round_trip_creates_release_once_and_never_replaces():
    with tempfile.TemporaryDirectory() as td:
        store, a, b = (os.path.join(td, x) for x in ("store", "a", "b"))
        os.makedirs(a)
        for d in ("2026-12-01", "2026-12-02"):
            with open(os.path.join(a, f"{d}.parquet"), "w", encoding="utf-8") as f:
                f.write("PAR1" + d)
        with open(os.path.join(a, "2026-12-02.part"), "w", encoding="utf-8") as f:
            f.write("x")
        gh = FakeGh(store)
        assert LR.push_work("s1", a, ["2026-12-01", "2026-12-02", "2026-12-03"], gh=gh, log=quiet) == \
            ["2026-12-01", "2026-12-02"]
        assert sorted(os.listdir(os.path.join(store, LR.WORK_TAG))) == ["s1.2026-12-01.parquet", "s1.2026-12-02.parquet"]
        assert sum(1 for c in gh.calls if c[1] == "create") == 1
        assert LR.push_work("s1", a, ["2026-12-01", "2026-12-02"], gh=gh, log=quiet) == []
        assert sum(1 for c in gh.calls if c[1] == "upload") == 1
        os.makedirs(b)
        with open(os.path.join(b, "2026-12-02.parquet"), "w", encoding="utf-8") as f:
            f.write("mine")
        assert LR.pull_work("s1", b, ["2026-12-01", "2026-12-02", "2026-12-03"], gh=gh, log=quiet) == ["2026-12-01"]
        with open(os.path.join(b, "2026-12-01.parquet"), encoding="utf-8") as f:
            assert f.read() == "PAR12026-12-01"
        with open(os.path.join(b, "2026-12-02.parquet"), encoding="utf-8") as f:
            assert f.read() == "mine"
        assert LR.pull_work("smap", b, ["2026-12-01"], gh=gh, log=quiet) == []           # other layer's names


def test_work_files_can_carry_another_local_ending():
    with tempfile.TemporaryDirectory() as td:
        store, a, b = (os.path.join(td, x) for x in ("store", "a", "b"))
        put(td, "a", "2026-12-24.r3.parquet", "PAR1")
        put(td, "a", "2026-12-24.r3.passes.parquet", "x")
        gh, days = FakeGh(store), ["2026-12-24", "2026-12-25"]
        assert LR.push_work("cygnss", a, days, gh=gh, log=quiet, ext=".r3.parquet") == ["2026-12-24"]
        assert os.listdir(os.path.join(store, LR.WORK_TAG)) == ["cygnss.2026-12-24.parquet"]
        assert LR.pull_work("cygnss", b, days, gh=gh, log=quiet, ext=".r3.parquet") == ["2026-12-24"]
        assert os.listdir(b) == ["2026-12-24.r3.parquet"]


def _stops_when_release_unreadable(mod, argv, env_token=True):
    """The job returns 1 and makes nothing when the release can't be read."""
    old = (LR.adopt_or_stop, os.environ.get("EARTHDATA_TOKEN"), sys.argv)
    made = []
    LR.adopt_or_stop = lambda *a, **k: False
    if env_token:
        os.environ["EARTHDATA_TOKEN"] = "x"
    for name in ("complete", "run_day", "process_day", "listed", "pending_days"):
        if hasattr(mod, name):
            setattr(mod, name, lambda *a, _n=name, **k: made.append(_n) or (False, 0))
    try:
        if argv is None:
            sys.argv = ["x"]
            rc = mod.main()
        else:
            rc = mod.main(argv)
    finally:
        LR.adopt_or_stop = old[0]
        if old[1] is None:
            os.environ.pop("EARTHDATA_TOKEN", None)
        else:
            os.environ["EARTHDATA_TOKEN"] = old[1]
        sys.argv = old[2]
    assert rc == 1 and made == [], (mod.__name__, rc, made)


def test_daily_jobs_check_their_release_first():
    import importlib
    import contextlib
    import io
    for name, argv in (("cygnss_daily", None), ("s6_daily", []), ("smap_daily", []), ("s1_daily", [])):
        mod = importlib.import_module(name)
        mod = importlib.reload(mod)
        with tempfile.TemporaryDirectory() as td:
            mod.OUT = td
            with contextlib.redirect_stdout(io.StringIO()):
                _stops_when_release_unreadable(mod, argv)


def test_layers_workflow_runs_each_layer_on_its_own():
    with open(os.path.join(ROOT, ".github", "workflows", "layers.yml"), encoding="utf-8") as f:
        y = f.read()
    steps = {blk.split("\n", 1)[0].strip(): blk for blk in y.split("      - name: ")[1:]}
    for name, script in (("CYGNSS", "cygnss_daily.py"), ("Sentinel-6A", "s6_daily.py"), ("SMAP", "smap_daily.py"),
                         ("Sentinel-1", "s1_daily.py")):
        blk = steps[name]
        assert script in blk and "continue-on-error: true" in blk and "!cancelled()" in blk, name
    assert "--work" in y and "--fill" in y
    assert "EARTHDATA_TOKEN: ${{ secrets.EARTHDATA_TOKEN }}" in y


if __name__ == "__main__":
    for k, f in sorted(globals().items()):
        if k.startswith("test_"):
            f()
            print(k, "ok")
