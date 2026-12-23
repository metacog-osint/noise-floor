#!/usr/bin/env python3
"""adsblol_archive.py: which adsb.lol repository holds a UTC day's archive, across the turn of the year.

adsb.lol keeps one GitHub repository a year (adsblol/globe_history_YYYY) and one release a day. The day's own year is
the wrong place to look for 31 December. At each of the last three year changes that day was posted only in the new
year's repository, and late (publish times read from the releases on 23 Dec 2026):

  31 Dec 2023  globe_history_2024, posted 14 Feb 2024
  31 Dec 2024  globe_history_2025, posted  4 Jan 2025
  31 Dec 2025  globe_history_2026, posted 12 Jan 2026, with 1 to 10 January on the same day

The new repository does not exist until the first days of January (2 Jan 2026 for 2026), so a missing repository means
"not posted yet", as a missing release does. Standard library only.
"""

LOOKBACK = 21      # days a daily job looks back for days not yet made: the 2026 archive was 12 days late in January


def tag(day):
    """Release tag of a day: '2026-12-31' -> 'v2026.12.31-planes-readsb-prod-0'."""
    return f"v{day.replace('-', '.')}-planes-readsb-prod-0"


def repos(day):
    """Repositories that may hold the day, in the order to try: its own year's, then for a December day the next year's."""
    y = int(day[:4])
    return [f"adsblol/globe_history_{y}"] + ([f"adsblol/globe_history_{y + 1}"] if day[5:7] == "12" else [])


def page(day):
    """Web address of the repository the day is posted in: the next year's for 31 December, else the day's own year's."""
    return "https://github.com/" + (repos(day)[-1] if day[5:] == "12-31" else repos(day)[0])


def absent(stderr):
    """True when gh's error means there is no such release or no such repository, rather than a failed request."""
    s = (stderr or "").lower()
    return "not found" in s or "could not resolve to a repository" in s


def parts(day, assets):
    """(repository, {part name: size}) of the day's archive, or (None, {}) when it is not posted. assets(repo, tag)
    returns {name: size}, or None without such a release."""
    t = tag(day)
    for repo in repos(day):
        have = {n: s for n, s in (assets(repo, t) or {}).items() if n.startswith(t + ".tar")}
        if have:
            return repo, have
    return None, {}
