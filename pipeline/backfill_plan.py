#!/usr/bin/env python3
"""The day ranges of one backfill run (.github/workflows/backfill.yml), as lines for $GITHUB_OUTPUT.

  python3 pipeline/backfill_plan.py START END [ANALYSE_TO]

  chunks      one job per calendar month from START to END, as JSON
  analyse_a   first half of START to ANALYSE_TO, as START:END
  analyse_b   the other half; empty when the span is a single day

ANALYSE_TO is the last day whose analyses are made again. Left out, it is yesterday: days after END then get the longer
baselines too, and their published analyses are replaced (the earlier files stay as .v<n>). Set it to END to leave every
later day as published. Standard library only."""
import json
import sys
from datetime import date, datetime, timedelta, timezone


def plan(start, end, analyse_to="", today=None):
    a, b = date.fromisoformat(start), date.fromisoformat(end)
    yesterday = (today or datetime.now(timezone.utc).date()) - timedelta(days=1)
    last = date.fromisoformat(analyse_to) if analyse_to else yesterday
    if not a <= b <= yesterday:
        raise ValueError(f"the last day ({b}) must be from the first ({a}) to yesterday ({yesterday})")
    if not b <= last <= yesterday:      # a processed day without analyses would show as a day without events
        raise ValueError(f"the last day to analyse ({last}) must be from the last day to process ({b}) to yesterday ({yesterday})")
    chunks, d = [], a
    while d <= b:
        nxt = (d.replace(day=1) + timedelta(days=32)).replace(day=1)
        chunks.append({"name": d.strftime("%Y-%m"), "days": f"{d}:{min(b, nxt - timedelta(days=1))}"})
        d = nxt
    mid = a + (last - a) // 2
    return {"chunks": json.dumps(chunks), "analyse_a": f"{a}:{mid}",
            "analyse_b": f"{mid + timedelta(days=1)}:{last}" if mid < last else ""}


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        sys.exit(__doc__)
    try:
        for k, v in plan(*sys.argv[1:]).items():
            print(f"{k}={v}")
    except ValueError as e:
        sys.exit(f"::error::{e}")
