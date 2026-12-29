"""tools/cygnss_daily.py: which days a run takes. Run as a plain script: python tests/test_cygnss_daily.py"""
import contextlib
import io
import os
import sys
import tempfile
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
import cygnss_daily as C  # noqa: E402

TODAY = date(2026, 11, 23)


def done(*days):
    names = {f"{d}.cygnss.json" for d in days}
    return lambda path: os.path.basename(path) in names


def test_a_finished_day_does_not_end_the_search():
    days = C.pending_days(TODAY, exists=done("2026-11-21"), is_complete=lambda d, t: (True, 7))
    assert "2026-11-21" not in days
    assert days[0] == "2026-11-20", days
    assert len(days) == C.LOOKBACK - 2, days


def test_an_incomplete_day_is_left_for_later():
    days = C.pending_days(TODAY, exists=done(), is_complete=lambda d, t: (d != "2026-11-20", 3))
    assert "2026-11-20" not in days and "2026-11-19" in days


def test_nothing_to_do():
    every = [f"2026-11-{d:02d}" for d in range(13, 22)]
    assert C.pending_days(TODAY, exists=done(*every), is_complete=lambda d, t: (True, 7)) == []


def _run_work(grids_readable=True, shared=("2026-11-20",)):
    """main --work with three published days: one gridded here, one in the shared release, one gridded nowhere."""
    calls = {"made": [], "pushed": []}
    old = {k: getattr(C, k) for k in ("OUT", "GRID", "make_grid", "make_days", "datetime")}
    old_lr = (C.LR.adopt_or_stop, C.LR.pull_work, C.LR.push_work)
    env = os.environ.get("EARTHDATA_TOKEN")

    class Now(C.datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 11, 23, 12, tzinfo=tz)

    def touch(folder, name):
        os.makedirs(folder, exist_ok=True)
        open(os.path.join(folder, name), "w").close()

    def pull(layer, folder, days, ext):
        if not grids_readable:
            raise C.LR.ReleaseError("offline")
        for d in shared:
            assert layer == "cygnss" and d in days
            touch(folder, d + ext)

    def make(day):
        calls["made"].append(day)
        touch(C.GRID, day + C.GRID_EXT)
        return True
    with tempfile.TemporaryDirectory() as td:
        try:
            C.OUT, C.GRID, C.datetime = os.path.join(td, "out"), os.path.join(td, "grid"), Now
            for d in ("2026-11-19", "2026-11-20", "2026-11-21"):
                touch(C.OUT, f"{d}.cygnss.json")
            touch(C.GRID, "2026-11-21.r3.parquet")
            C.make_grid, C.make_days = make, lambda today, no_upload: 0
            C.LR.adopt_or_stop = lambda *a, **k: True
            C.LR.pull_work = pull
            C.LR.push_work = lambda layer, folder, days, ext: calls["pushed"].extend(sorted(os.listdir(folder)))
            os.environ["EARTHDATA_TOKEN"], argv, sys.argv = "x", sys.argv, ["x", "--work"]
            with contextlib.redirect_stdout(io.StringIO()):
                calls["rc"] = C.main()
            sys.argv = argv
        finally:
            for k, v in old.items():
                setattr(C, k, v)
            C.LR.adopt_or_stop, C.LR.pull_work, C.LR.push_work = old_lr
            os.environ.pop("EARTHDATA_TOKEN")
            if env is not None:
                os.environ["EARTHDATA_TOKEN"] = env
    return calls


def test_work_gets_the_grid_of_a_day_published_elsewhere():
    got = _run_work()
    assert got["made"] == ["2026-11-19"], got                 # not the day here, nor the day pulled
    assert got["pushed"] == [f"2026-11-{d}.r3.parquet" for d in (19, 20, 21)], got
    assert got["rc"] == 0


def test_unreadable_shared_grids_are_not_remade():
    got = _run_work(grids_readable=False)
    assert got == {"made": [], "pushed": [], "rc": 0}, got


if __name__ == "__main__":
    test_work_gets_the_grid_of_a_day_published_elsewhere()
    test_unreadable_shared_grids_are_not_remade()
    test_a_finished_day_does_not_end_the_search()
    test_an_incomplete_day_is_left_for_later()
    test_nothing_to_do()
    print("test_cygnss_daily: ok")
