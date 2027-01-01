"""Where adsb.lol posts a day. At the turn of the year 31 December sits in the next year's repository, a repository that does
not exist yet is "not posted", and days posted 12 days late are still made. In May and June 2025 some days are posted
under a second tag. Run as a plain script:
python tests/test_year_change.py"""
import os
import sys
import tempfile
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
    repo, tag, parts = AR.parts("2026-12-31", lambda r, g: posted.get((r, g)))
    assert (repo, tag) == ("adsblol/globe_history_2027", t) and sorted(parts) == [t + ".tar.aa", t + ".tar.ab"]
    assert AR.parts("2026-12-30", lambda r, g: posted.get((r, g))) == (None, None, {})
    t30 = AR.tag("2026-12-30")                                      # posted in both: the day's own year is read
    both = {(r, t30): {t30 + ".tar": 5} for r in AR.repos("2026-12-30")}
    assert AR.parts("2026-12-30", lambda r, g: both.get((r, g)))[0] == "adsblol/globe_history_2026"


def lookup(posted):
    return lambda repo, tag: posted.get(tag) if repo == "adsblol/globe_history_2025" else None


def test_second_tag():
    """Sizes as posted: 7 June 2025 only as prod-0tmp, 11 June as both with a fragment under prod-0, 23 May the other way."""
    assert AR.tags("2025-06-07") == ["v2025.06.07-planes-readsb-prod-0", "v2025.06.07-planes-readsb-prod-0tmp"]
    a, b = AR.tags("2025-06-07")
    assert AR.parts("2025-06-07", lookup({b: {b + ".tar.aa": 2_000_000_000, b + ".tar.ab": 1_005_000_000}})) == \
        ("adsblol/globe_history_2025", b, {b + ".tar.aa": 2_000_000_000, b + ".tar.ab": 1_005_000_000})
    a, b = AR.tags("2025-06-11")
    assert AR.parts("2025-06-11", lookup({a: {a + ".tar": 727_000_000}, b: {b + ".tar.aa": 2_000_000_000, b + ".tar.ab": 1_486_000_000}}))[1] == b
    a, b = AR.tags("2025-05-23")
    assert AR.parts("2025-05-23", lookup({a: {a + ".tar.aa": 2_000_000_000, a + ".tar.ab": 1_450_000_000}, b: {b + ".tar": 914_000_000}}))[1] == a
    assert AR.parts("2025-05-23", lookup({a: {a + ".tar": 5}, b: {b + ".tar": 5}}))[1] == a             # the same size
    assert AR.parts("2025-05-23", lookup({a: {"notes.txt": 9}, b: {b + ".tar": 5}}))[1] == b            # a release without the archive
    assert AR.parts("2025-05-23", lookup({a: {}, b: {"notes.txt": 9}})) == (None, None, {})


def test_second_tag_is_downloaded_and_read():
    day = "2025-06-07"
    b = AR.tags(day)[1]
    got, saved = [], (J.assets, J.download, M.release_assets)
    try:
        J.assets = M.release_assets = lookup({b: {b + ".tar.aa": 2, b + ".tar.ab": 1}})
        J.download = lambda repo, tag, name, folder, size=None: got.append((repo, tag, name, size))
        J.download_raw(day)
        assert got == [("adsblol/globe_history_2025", b, b + ".tar.aa", 2), ("adsblol/globe_history_2025", b, b + ".tar.ab", 1)]
        assert M.archive_parts(day) == [f"https://github.com/adsblol/globe_history_2025/releases/download/{b}/{b}.tar.{x}" for x in ("aa", "ab")]
    finally:
        J.assets, J.download, M.release_assets = saved
    with tempfile.TemporaryDirectory() as tmp:
        assert AR.local_parts(tmp, day) == []
        try:
            J.P.day_parts(tmp, day)
        except FileNotFoundError:
            pass
        else:
            raise AssertionError("an empty folder was accepted")
        names = [f"{b}.tar.ab", f"{b}.tar.aa", f"{b}.tar", AR.tags("2025-06-08")[1] + ".tar.aa"]
        for n in names:
            open(os.path.join(tmp, n), "w").close()
        want = [os.path.join(tmp, f"{b}.tar.{x}") for x in ("aa", "ab")]
        assert J.P.day_parts(tmp, day) == want == M.milair.local_parts(tmp, day)
        open(os.path.join(tmp, AR.tag(day) + ".tar"), "w").close()                                       # the usual tag comes first
        assert J.P.day_parts(tmp, day) == [os.path.join(tmp, AR.tag(day) + ".tar")]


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
