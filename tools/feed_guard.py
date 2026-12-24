#!/usr/bin/env python3
"""feed_guard.py: a fault in the item feed must not stop the site update, and must not pass unseen.

  python3 tools/feed_guard.py SITE      # at every site update, after tools/feed_history.py; NF_LAST_FEED (a file or an
                                        # address) stands in for the live feed in tests

It checks the feed this update built, SITE/data/feed.geojson, with the doctrine kit's linter and against the fields other
programs read (registry/contracts.json).

- The feed passes: nothing changes.
- It is missing or fails (its builder, the status board it is made from, or the step that fills last_change failed): the
  last published feed takes its place, unchanged, when that one passes the same checks. Its items keep their own times, so a
  reader sees how old they are. With no such copy the site goes out without a feed.

Either way the rest of the site is published. The fault is named in board.json ("stale" and "problems"; the Today page shows
it) and in a warning on the run, and the workflow's last step turns the run red once the site is out. When the status board
itself is missing there is no board.json to write to: the Today page says it could not be loaded, and this names that too.

Outputs for the workflow (GITHUB_OUTPUT): kept=true when the feed built at this update is the one published, so its history
may be saved; fault=<text> when something failed. Always exits 0 unless it is called wrongly.
"""
import json
import os
import sys
import tempfile
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import contracts  # noqa: E402
sys.path.insert(0, os.path.join(ROOT, "doctrine", "kit", "python"))
from tic_doctrine import lint  # noqa: E402

LIVE = "https://noisefloor.theintelligence.company/data/feed.geojson"
UA = {"User-Agent": "noise-floor site update (github.com/metacog-osint/noise-floor)"}
NAME = "Item feed"


def faults(path):
    """Why a feed can't be published, or None: the kit linter's first error, or a field other programs read that is gone."""
    if not os.path.exists(path):
        return "it was not built"
    try:
        rep = lint.lint_files([path], os.path.join(ROOT, "doctrine"))
        n = sum(r["error"] for r in rep["standards"].values())
        if n:
            lint.print_report(rep)
            first = next((x for r in rep["standards"].values() for x in r["examples"] if ": error: " in x), "see the report")
            return f"the linter found {n} errors, first {first[:200]}"
        with open(path, encoding="utf-8") as f:
            bad = contracts.errors(contracts.load()["feed"], json.load(f))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        return f"it could not be checked: {type(e).__name__}: {str(e)[:160]}"
    return f"a field other programs read is gone or changed: {'; '.join(bad[:3])}" if bad else None


def last_published(src, out):
    """Copy the last published feed to `out`. Returns None, or why there is none."""
    try:
        if os.path.exists(src):
            with open(src, "rb") as f:
                body = f.read()
        else:
            with urllib.request.urlopen(urllib.request.Request(src, headers=UA), timeout=60) as r:
                body = r.read()
        with open(out, "wb") as f:
            f.write(body)
    except (OSError, ValueError) as e:
        return f"{type(e).__name__}: {str(e)[:120]}"
    return faults(out)


def name_it(site, text):
    """The fault in board.json, the way a failed builder is named there. False when there is no board to write to."""
    path = os.path.join(site, "data", "board.json")
    try:
        with open(path, encoding="utf-8") as f:
            board = json.load(f)
        board["problems"] = (board.get("problems") or []) + [f"feed: {text}"]
        board["stale"] = [s for s in board.get("stale") or [] if s.get("key") != "feed"] + [{"key": "feed", "name": NAME}]
    except (OSError, ValueError, AttributeError, TypeError):
        return False
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(board, f, separators=(",", ":"), ensure_ascii=False)
    return True


def guard(site, last=LIVE):
    """(whether this update's own feed is published, the fault or None)."""
    path = os.path.join(site, "data", "feed.geojson")
    why, said = faults(path), []
    if why:
        with tempfile.TemporaryDirectory() as tmp:
            copy = os.path.join(tmp, "feed.geojson")
            no = last_published(last, copy)
            if no is None:
                with open(copy, "rb") as f:
                    body = f.read()
                with open(path, "wb") as f:
                    f.write(body)
                made = json.loads(body).get("generated_at")
                text = f"this update's feed is not published ({why}); the last published one stays, made {made}"
            else:
                if os.path.exists(path):
                    os.remove(path)
                text = f"this update's feed is not published ({why}), and there is no last copy to keep ({no}): the site has no feed"
        said.append(text)
        name_it(site, text)
    if not os.path.exists(os.path.join(site, "data", "board.json")):
        said.append("the status board was not built, so the Today page has no reading")
    return not why, "; ".join(said) or None


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    kept, fault = guard(sys.argv[1], os.environ.get("NF_LAST_FEED") or LIVE)
    line = " ".join((fault or "").split())
    print(f"::warning::feed: {line}" if fault else "feed: passes its checks")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8", newline="\n") as f:
            f.write(f"kept={'true' if kept else 'false'}\nfault={line}\n")


if __name__ == "__main__":
    main()
