#!/usr/bin/env python3
"""adsblol_archive.py: which adsb.lol repository and release hold a UTC day's archive.

adsb.lol keeps one GitHub repository a year (adsblol/globe_history_YYYY) and one release a day. The day's own year is
the wrong place to look for 31 December. At each of the last three year changes that day was posted only in the new
year's repository, and late (publish times read from the releases on 23 Dec 2026):

  31 Dec 2023  globe_history_2024, posted 14 Feb 2024
  31 Dec 2024  globe_history_2025, posted  4 Jan 2025
  31 Dec 2025  globe_history_2026, posted 12 Jan 2026, with 1 to 10 January on the same day

The new repository does not exist until the first days of January (2 Jan 2026 for 2026), so a missing repository means
"not posted yet", as a missing release does.

A day's release is normally tagged v<day>-planes-readsb-prod-0. From 23 May to 12 June 2025 adsb.lol also posted days as
v<day>-planes-readsb-prod-0tmp (release lists read on 31 Dec 2026):

  28 May to 10 June 2025   posted only as prod-0tmp
  11 June 2025             prod-0 is a fragment (0.7 GB); prod-0tmp is the size of a whole day (3.5 GB)
  23 to 27 May, 12 June    posted as both; prod-0 is the larger, and on 23 May prod-0tmp is a fragment (0.9 GB)

So both are looked up and the larger is read. The release staging-0, made by another adsb.lol server, is not used.
Standard library only.
"""

import os

LOOKBACK = 21      # days a daily job looks back for days not yet made: the 2026 archive was 12 days late in January


def tag(day):
    """Release tag of a day: '2026-12-31' -> 'v2026.12.31-planes-readsb-prod-0'."""
    return f"v{day.replace('-', '.')}-planes-readsb-prod-0"


def tags(day):
    """Every release tag the day may be posted under, the usual one first."""
    return [tag(day), tag(day) + "tmp"]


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
    """(repository, tag, {part name: size}) of the day's archive, or (None, None, {}) when it is not posted. Where a
    repository has the day under both tags, the larger archive is read (the usual tag when they are the same size).
    assets(repo, tag) returns {name: size}, or None without such a release."""
    for repo in repos(day):
        found = [(t, {n: s for n, s in (assets(repo, t) or {}).items() if n.startswith(t + ".tar")}) for t in tags(day)]
        t, have = max(found, key=lambda f: sum(f[1].values()))
        if have:
            return repo, t, have
    return None, None, {}


def local_parts(folder, day):
    """Paths of the day's archive in a folder, in order, or [] without one. The usual tag comes first, and split parts
    (.tar.aa, .tar.ab ...) come before a whole .tar, because some whole files on disk are truncated copies."""
    names = os.listdir(folder)
    for t in tags(day):
        parts = sorted(n for n in names if n.startswith(t + ".tar.")) or [n for n in names if n == t + ".tar"]
        if parts:
            return [os.path.join(folder, n) for n in parts]
    return []
