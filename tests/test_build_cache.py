"""Tests for the deploy's kept results (tools/build_cache.py) in tools/site_history.py and tools/spoof_site.py: a deploy
that copies kept days writes the same bytes as a full run, after a new day, a revised earlier day and a code change.
Run as a plain script."""
import glob
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
from datetime import date, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import build_cache  # noqa: E402
import h3  # noqa: E402


def days(n, start="2026-10-01"):
    d0 = date.fromisoformat(start)
    return [(d0 + timedelta(days=i)).isoformat() for i in range(n)]


def snapshot(folder):
    out = {}
    for p in sorted(glob.glob(os.path.join(folder, "**", "*.json"), recursive=True)):
        with open(p, "rb") as f:
            out[os.path.relpath(p, folder)] = f.read()
    return out


def test_store():
    tmp = tempfile.mkdtemp()
    try:
        s = build_cache.Store(tmp, "x")
        assert s.get("a") is None and s.misses == 1
        s.put("a", b"1", ".json")
        assert os.path.exists(os.path.join(tmp, build_cache.CHANGED))
        os.remove(os.path.join(tmp, build_cache.CHANGED))
        s2 = build_cache.Store(tmp, "x")
        s2.put("b", b"2")
        assert s2.get("a", ".json") == b"1" and s2.hits == 1   # get() also marks it used
        assert s2.prune() == 0 and sorted(os.listdir(s2.dir)) == ["a.json", "b"]
        s3 = build_cache.Store(tmp, "x")
        s3.keep("b")
        assert s3.prune() == 1 and os.listdir(s3.dir) == ["b"]
        assert build_cache.key({"a": 1, "b": 2}) == build_cache.key({"b": 2, "a": 1})
        assert build_cache.key(b"x", 1) != build_cache.key(b"x", 2)
        assert build_cache.Store(None, "x").get("a") is None                 # no folder: always rebuilt
    finally:
        shutil.rmtree(tmp)


# ---------------------------------------------------------------- site_history
HEXES = [h3.latlng_to_cell(50 + i * 0.3, 20 + i * 0.4, 4) for i in range(12)]


def gnss_day(rng, day, skip=()):
    cells = []
    for hx in HEXES:
        if hx in skip or rng.random() < 0.15:
            continue
        n = rng.randint(2, 40)
        bad = rng.randint(0, n)
        cells.append([hx, n, bad, n, rng.randint(0, bad)])
    return {"day": day, "cols": ["h3", "aircraft", "bad_live", "capable", "capable_bad10"], "cells": cells}


def write_gnss(site, docs):
    g = os.path.join(site, "data", "gnss")
    shutil.rmtree(g, ignore_errors=True)
    os.makedirs(g)
    os.makedirs(os.path.join(site, "data", "events"), exist_ok=True)
    for d, doc in docs.items():
        with open(os.path.join(g, f"{d}.json"), "w", encoding="utf-8") as f:
            json.dump(doc, f, separators=(",", ":"))
    with open(os.path.join(site, "data", "events", f"{min(docs)}.json"), "w", encoding="utf-8") as f:
        json.dump({"anomalies": [{"m": "jam", "tier": "major", "cells": [h3.cell_to_parent(HEXES[0], 2)]}]}, f)


def run_history(site, cache=None, script=None):
    cmd = [sys.executable, script or os.path.join(ROOT, "tools", "site_history.py"), site] + ([cache] if cache else [])
    r = subprocess.run(cmd, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout


def full_history(tmp, docs):
    site = os.path.join(tmp, "full")
    write_gnss(site, docs)
    run_history(site)
    return snapshot(os.path.join(site, "data"))


def test_site_history_kept_days():
    tmp = tempfile.mkdtemp()
    try:
        rng = random.Random(7)
        ds = days(30)
        docs = {d: gnss_day(rng, d, skip=HEXES[:3] if 10 <= i < 14 else ()) for i, d in enumerate(ds)}
        site, cache = os.path.join(tmp, "site"), os.path.join(tmp, "cache")

        def deploy(docs_now):
            write_gnss(site, docs_now)
            out = run_history(site, cache)
            assert snapshot(os.path.join(site, "data")) == full_history(tmp, docs_now), out
            return out

        assert "0 of 29 days kept" in deploy({d: docs[d] for d in ds[:-1]})       # first deploy: everything built
        assert "29 of 30 days kept" in deploy(docs)                                # a new day: one built
        assert "30 of 30 days kept" in deploy(docs)                                # nothing new
        docs2 = dict(docs, **{ds[-3]: gnss_day(random.Random(1), ds[-3])})         # a recent day revised
        assert "27 of 30 days kept" in deploy(docs2)
        docs3 = dict(docs2, **{ds[5]: gnss_day(random.Random(2), ds[5])})          # an old day revised: from the start
        assert "0 of 30 days kept" in deploy(docs3)
        assert "30 of 30 days kept" in deploy(docs3)
        names = os.listdir(os.path.join(cache, "site_history"))
        assert sum(n.endswith(".json") for n in names) == 30 and sum(n.endswith(".state") for n in names) <= 10
        # a change to the script's own code builds every day again
        changed = os.path.join(tmp, "site_history.py")
        with open(os.path.join(ROOT, "tools", "site_history.py"), encoding="utf-8") as f:
            src = f.read()
        with open(changed, "w", encoding="utf-8") as f:
            f.write(src + "\n# changed\n")
        shutil.copy(os.path.join(ROOT, "tools", "build_cache.py"), tmp)
        write_gnss(site, docs3)
        assert "0 of 30 days kept" in run_history(site, cache, changed)
    finally:
        shutil.rmtree(tmp)


# ---------------------------------------------------------------- spoof_site
def test_spoof_site_kept_days():
    import spoof_site as SP
    import board
    hu = h3.latlng_to_cell(47.5, 19.0, 4)
    gulf = h3.latlng_to_cell(26.0, 52.0, 2)
    tmp = tempfile.mkdtemp()
    try:
        rel, site, cache = (os.path.join(tmp, x) for x in ("rel", "site", "cache"))
        os.makedirs(rel)
        ds = days(12, "2026-11-01")

        def cl(lat, lon, n, d):
            return {"lat": lat, "lon": lon, "episodes": n, "aircraft": n, "classes": {"active": n}, "first": f"{d}T04:00:00Z",
                    "last": f"{d}T05:00:00Z", "r90_km": 1.5, "victim_cells": [[hu, n, n]]}

        def write_release(k):
            for i, d in enumerate(ds[:k]):
                with open(os.path.join(rel, f"{d}.spoof-targets.json"), "w") as f:
                    json.dump({"day": d, "clusters": [cl(25.5, 55.0, 5 + i % 3, d)] + ([cl(-12.04, -77.05, 8, d)] if i == k - 1 else []),
                               "unplaced": []}, f)
                with open(os.path.join(rel, f"{d}.spoof.json"), "w") as f:
                    json.dump({"day": d, "active": 5, "aircraft_with_episodes": 5, "cells": [[hu, 5]], "spoofed_to_top": [],
                               "share2": [[gulf, 2000, 10 + (20 if i == k - 1 else i % 2)]]}, f)

        def deploy(k, cache_dir):
            shutil.rmtree(site, ignore_errors=True)
            os.makedirs(os.path.join(site, "data", "spoof"))
            with open(os.path.join(site, "data", "places.json"), "w") as f:
                json.dump({"places": [["Lima", -12.05, -77.05, 1, 1], ["Budapest", 47.5, 19.04, 1, 1]]}, f)
            for d in ds[:k]:
                with open(os.path.join(site, "data", "spoof", f"{d}.json"), "w") as f:
                    json.dump({"day": d, "active": 5, "cells": [[hu, 5]]}, f)
            argv = sys.argv
            sys.argv = ["spoof_site.py", rel, site] + ([cache_dir] if cache_dir else [])
            try:
                SP.main()
            finally:
                sys.argv = argv
            return snapshot(os.path.join(site, "data", "spoof"))

        write_release(11)
        full = deploy(11, None)
        assert deploy(11, cache) == full                       # first deploy, nothing kept
        assert deploy(11, cache) == full                       # all kept
        write_release(12)                                      # a new day: day 11's targets change too (no new place)
        full = deploy(12, None)
        assert deploy(12, cache) == full
        names = os.listdir(os.path.join(cache, "spoof_site"))
        assert len(names) == 12, names                         # old versions of revised days removed
        # the board's spoofing card is the same from spoof_site's history.json as worked out afresh
        with open(os.path.join(site, "data", "spoof", "history.json"), encoding="utf-8") as f:
            made = json.load(f)
        a = board.spoofing(rel, board.Places(site))
        b = board.spoofing(rel, board.Places(site), made)
        assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
        assert a["region_levels"] and a["place_levels"] and a["new_places"]
    finally:
        shutil.rmtree(tmp)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("PASS", name)
