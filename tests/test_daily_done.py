"""The daily job's done marker: a day missing a part (spoofing, coverage) keeps <day>.map.json off for HOLD_DAYS, so
the next run redoes it. A fake in-memory release stands in for the GitHub CLI. Run as a plain script:
python tests/test_daily_done.py"""
import os
import shutil
import sys
import tempfile
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for d in ("tools", "pipeline"):
    sys.path.insert(0, os.path.join(ROOT, d))
import daily_job as J  # noqa: E402

UPLOADED = []


def fake_gh(*args):
    a = list(args)
    if a[:2] == ["release", "upload"]:
        UPLOADED.extend(os.path.basename(x) for x in a[3:] if os.path.exists(x))
    return ""


def test_hold_marker():
    today = date(2026, 12, 9)
    assert not J.hold_marker("2026-12-08", [], today)
    assert J.hold_marker("2026-12-08", ["spoofing"], today)
    assert J.hold_marker("2026-12-06", ["coverage"], today)                 # 3 days old: still held
    assert not J.hold_marker("2026-12-05", ["spoofing"], today)             # older: publish without the part


def test_upload_without_marker():
    tmp = tempfile.mkdtemp()
    saved = J.gh, J.assets, J.keep_old_versions, J.SITE, J.DAILY
    try:
        J.gh, J.assets, J.keep_old_versions = fake_gh, (lambda repo, tag: {}), (lambda tag, paths: None)
        J.SITE = J.DAILY = tmp
        day = "2026-12-08"
        for name in [os.path.basename(p) for p in J.outputs(day)] + [f"{day}.hotspots.json", f"{day}.map.json"]:
            open(os.path.join(tmp, name), "w").close()
        UPLOADED.clear()
        J.upload(day, done=False)
        assert f"{day}.hotspots.json" in UPLOADED and f"{day}.map.json" not in UPLOADED, UPLOADED
        UPLOADED.clear()
        J.upload(day)
        assert UPLOADED[-1] == f"{day}.map.json", UPLOADED                   # the marker still goes last
    finally:
        J.gh, J.assets, J.keep_old_versions, J.SITE, J.DAILY = saved
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    for k, f in sorted(globals().items()):
        if k.startswith("test_"):
            f()
            print(k, "ok")
