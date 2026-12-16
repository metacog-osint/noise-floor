"""Subscribable feeds (tools/site_feeds.py) from a small feed: every file valid, the kinds and countries always written,
and the kind list in step with feed_v2.py. Run as a plain script: python tests/test_site_feeds.py"""
import json
import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import site_feeds  # noqa: E402
from tic_doctrine import feeds as tic_feeds  # noqa: E402  (site_feeds put the kit on the path)


def item(subject, tier, countries, title):
    return {"type": "Feature", "geometry": None, "properties": {
        "id": subject.replace(":", "-") + "-2026-12-15", "subject_id": subject, "kind": "observation", "tier": tier,
        "countries": countries, "title": title, "summary": title + ".", "published_at": "2026-12-15T06:00:00Z",
        "data_as_of": "2026-12-15T00:00:00Z", "event_start": "2026-12-15T00:00:00Z"}}


FEED = {"type": "FeatureCollection", "contract": "tic-feed/2", "program": "noisefloor",
        "generated_at": "2026-12-15T06:00:00Z", "licence": "ODbL 1.0", "features": [
            item("noisefloor:event:821e07fffffffff", "anomaly", ["RO"], "Major GPS interference event near Bucharest"),
            item("noisefloor:region:823d17fffffffff", "routine", ["IN", "MM"], "New area with GPS interference"),
            item("noisefloor:milair:baltic", "routine", ["EE", "LV"], "Military aircraft seen over the Baltic"),
        ]}


def test_build():
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(os.path.join(d, "data"))
        with open(os.path.join(d, "data", "feed.geojson"), "w", encoding="utf-8") as f:
            json.dump(FEED, f)
        site_feeds.build(d)
        out = Path(d) / "feeds"
        assert tic_feeds.check_dir(out) == [], tic_feeds.check_dir(out)
        idx = json.loads((out / "index.json").read_text(encoding="utf-8"))
        n = {f["path"]: f["entries"] for f in idx["feeds"]}
        assert n["feeds/feed.xml"] == 3 and n["feeds/anomalies.xml"] == 1, n
        assert n["feeds/kind/event.xml"] == 1 and n["feeds/kind/milair.json"] == 1, n
        for k in site_feeds.KINDS:                       # every kind written, items or not
            assert f"feeds/kind/{k}.xml" in n, k
        assert n["feeds/country/ro.xml"] == 1 and n["feeds/country/mm.xml"] == 1, n
        assert n["feeds/country/fi.xml"] == 0, "a country with no item still has its file"
        assert len(site_feeds.countries()) > 200


def test_kinds_match_feed_v2():
    """Every kind of subject_id feed_v2.py writes is in KINDS, so its feed file never comes and goes."""
    src = open(os.path.join(ROOT, "tools", "feed_v2.py"), encoding="utf-8").read()
    found = set(re.findall(r'noisefloor:([a-z0-9-]+):', src)) | set(re.findall(r'rev21\.subject\("([a-z0-9-]+)"', src))
    missing = found - set(site_feeds.KINDS)
    assert not missing, f"add to site_feeds.KINDS: {sorted(missing)}"


if __name__ == "__main__":
    test_build()
    test_kinds_match_feed_v2()
    print("test_site_feeds: ok")
