"""pipeline/backfill_plan.py: the day ranges of a backfill run, and the workflow that uses them."""
import json
import os
import subprocess
import sys
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
import backfill_plan as B  # noqa: E402
from run_days import expand  # noqa: E402

TODAY = date(2027, 1, 2)


def days(p):
    return [d for k in ("analyse_a", "analyse_b") if p[k] for d in expand([p[k]])]


def refused(*args):
    try:
        B.plan(*args, today=TODAY)
    except ValueError:
        return True
    return False


def test_one_month():
    p = B.plan("2025-02-01", "2025-02-28", "2025-02-28", today=TODAY)
    assert json.loads(p["chunks"]) == [{"name": "2025-02", "days": "2025-02-01:2025-02-28"}]
    assert days(p) == list(expand(["2025-02-01:2025-02-28"]))       # every day once, in date order, and no later day


def test_analyses_past_the_processed_days():
    p = B.plan("2025-09-01", "2025-09-30", "2025-10-08", today=TODAY)
    assert json.loads(p["chunks"]) == [{"name": "2025-09", "days": "2025-09-01:2025-09-30"}]
    assert days(p) == list(expand(["2025-09-01:2025-10-08"]))


def test_default_is_yesterday():
    p = B.plan("2026-11-15", "2026-12-03", today=TODAY)
    assert [c["days"] for c in json.loads(p["chunks"])] == ["2026-11-15:2026-11-30", "2026-12-01:2026-12-03"]
    assert days(p) == list(expand(["2026-11-15:2027-01-01"]))


def test_single_day():
    p = B.plan("2025-01-01", "2025-01-01", "2025-01-01", today=TODAY)
    assert (p["analyse_a"], p["analyse_b"]) == ("2025-01-01:2025-01-01", "")


def test_refusals():
    assert refused("2025-09-01", "2025-09-30", "2025-09-20")     # processed days left without analyses
    assert refused("2025-09-30", "2025-09-01", "2025-10-08")
    assert refused("2026-12-20", "2027-01-02")                   # today's archive is not out yet
    assert refused("2026-12-20", "2026-12-30", "2027-01-02")
    r = subprocess.run([sys.executable, os.path.join(ROOT, "pipeline", "backfill_plan.py"), "2025-02-01", "2025-02-28", "2025-02-01"],
                       capture_output=True, text=True)
    assert r.returncode and "::error::" in r.stderr and not r.stdout


def test_workflow():
    w = open(os.path.join(ROOT, ".github", "workflows", "backfill.yml"), encoding="utf-8").read()
    assert 'pipeline/backfill_plan.py "$START" "$END" "$ANALYSE_TO"' in w and "--skip-analysis --spoofing" in w
    assert "needs.plan.outputs.analyse_b != ''" in w


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"):
            f(); print(n, "ok")
