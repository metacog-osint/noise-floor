#!/usr/bin/env python3
"""today_html.py: writes the day's reading into the served Today page, so it can be read without JavaScript.

  python tools/today_html.py [SITE_DIR]      # deploy, after tools/board.py

The page ships with placeholders that site_src/board.js fills from /data/board.json. This fills two of them in
SITE_DIR/index.html at deploy, from the same file: the data day (#brief-day) and the reading (#brief-h). The browser then
writes the same words again. A board without a reading or a day changes nothing; a page without the placeholders is an
error, and the page stays as it was.
"""
import datetime as dt
import html
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEEKDAY = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MONTH = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]


def dateline(day):
    """'Sunday 27 December 2026' (site_src/board.js dateline)."""
    d = dt.date.fromisoformat(day)
    return f"{WEEKDAY[d.weekday()]} {d.day} {MONTH[d.month - 1]} {d.year}"


def fill(page, element, inner):
    """The page with the one element that has this id given new contents; ValueError when it isn't there once."""
    out, n = re.subn(rf'(<(\w+)[^>]*\bid="{re.escape(element)}"[^>]*>).*?(</\2>)', lambda m: m[1] + inner + m[3], page, flags=re.S)
    if n != 1:
        raise ValueError(f"#{element} found {n} times")
    return out


def render(page, board):
    """The page with the board's reading and its data day, or None when the board has no reading or no day."""
    text = board.get("brief") or board.get("summary")
    day = (board.get("hotspots") or {}).get("day") or (board.get("changes") or {}).get("day")
    if not text or not day:
        return None
    page = fill(page, "brief-day", html.escape(dateline(day)) + " <span>(UTC data day)</span>")
    return fill(page, "brief-h", '<span class="tic-reading-k">Latest reading</span>' + html.escape(text))


def main(argv):
    site = argv[1] if len(argv) > 1 else os.path.join(ROOT, "site")
    path = os.path.join(site, "index.html")
    with open(os.path.join(site, "data", "board.json"), encoding="utf-8") as f:
        board = json.load(f)
    with open(path, encoding="utf-8", newline="") as f:
        page = render(f.read(), board)
    if page is None:
        print("today_html: the board has no reading or no day; the page is unchanged")
        return 0
    with open(path + ".part", "w", encoding="utf-8", newline="") as f:
        f.write(page)
    os.replace(path + ".part", path)
    print("today_html: the reading is in the served page")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
