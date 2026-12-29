"""The turn of the year in adsb.lol's archive: 31 December sits in the next year's repository, a repository that does
not exist yet is "not posted", and days posted 12 days late are still made. Run as a plain script:
python tests/test_year_change.py"""
import os
import sys
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for d in ("tools", "pipeline"):
    sys.path.insert(0, os.path.join(ROOT, d))
import adsblol_archive as AR  # noqa: E402
import daily_job as J  # noqa: E402
import milair_job as M  # noqa: E402

NO_REPO = ("GraphQL: Could not resolve to a Repository with the name 'adsblol/globe_history_2027'. (repository)")


class Gone:
    returncode, stdout, stderr = 1, "", NO_REPO


def test_repos():
    assert AR.repos("2026-12-30") == ["adsblol/globe_history_2026", "adsblol/globe_history_2027"]
    assert AR.repos("2027-01-01") == ["adsblol/globe_history_2027"]
    assert AR.repos("2026-11-05") == ["adsblol/globe_history_2026"]
    assert [AR.page(d)[-4:] for d in ("2026-12-30", "2026-12-31", "2027-01-01")] == ["2026", "2027", "2027"]
    assert AR.tag("2026-11-05") == "v2026.11.05-planes-readsb-prod-0"


def test_absent():
    assert AR.absent("release not found") and AR.absent(NO_REPO)
    assert not AR.absent("HTTP 502: Bad Gateway") and not AR.absent("API rate limit exceeded") and not AR.absent(None)


def test_last_day_of_the_year():
    t = AR.tag("2026-12-31")
    posted = {("adsblol/globe_history_2027", t): {t + ".tar.aa": 2, t + ".tar.ab": 1, "notes.txt": 9}}
    repo, parts = AR.parts("2026-12-31", lambda r, g: posted.get((r, g)))
    assert repo == "adsblol/globe_history_2027" and sorted(parts) == [t + ".tar.aa", t + ".tar.ab"]
    assert AR.parts("2026-12-30", lambda r, g: posted.get((r, g))) == (None, {})
    t30 = AR.tag("2026-12-30")                                      # posted in both: the day's own year is read
    both = {(r, t30): {t30 + ".tar": 5} for r in AR.repos("2026-12-30")}
    assert AR.parts("2026-12-30", lambda r, g: both.get((r, g)))[0] == "adsblol/globe_history_2026"


def test_missing_repository_is_not_an_error():
    saved = J.subprocess.run, M.gh
    try:
        J.subprocess.run = lambda *a, **k: Gone()
        M.gh = lambda *a, **k: Gone()
        J._ASSETS.clear()
        assert J.download_raw("2027-01-01") is None and M.archive_parts("2027-01-01") == []
    finally:
        J.subprocess.run, M.gh = saved
        J._ASSETS.clear()


def test_late_batch_is_in_reach():
    # 31 Dec 2025 to 10 Jan 2026 all came on 12 January 2026
    assert (date(2026, 1, 13) - date(2025, 12, 31)).days <= AR.LOOKBACK
    assert "2025-12-31" in M.days_from([], date(2026, 1, 13))


if __name__ == "__main__":
    for k, f in sorted(globals().items()):
        if k.startswith("test_"):
            f()
            print(k, "ok")
