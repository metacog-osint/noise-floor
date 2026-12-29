"""site_feeds.py: Atom and JSON Feed files a reader can subscribe to, from SITE/data/feed.geojson, under SITE/feeds/.

  python tools/site_feeds.py [SITE]

Built at deploy, after feed_history.py has filled last_change in the feed, by the doctrine kit's feed builder
(doctrine/kit/python/tic_doctrine/feeds.py). It writes:

- feeds/feed.xml and feed.json: every item; feeds/anomalies.xml and .json: the anomalies only;
- feeds/kind/<kind>.xml and .json: one pair per kind of item (the second part of the item's subject_id: region,
  event, spoof-place, milair, roti and so on);
- feeds/country/<cc>.xml and .json: one pair per country an item is tagged with (ISO 3166-1 alpha-2, lower case), so a reader
  can follow GPS interference over one country;
- feeds/index.json: every file written, with its entry count.

Every kind and every country in the kit's country outlines gets its files even when no item has it this run, so a
subscription never breaks. A failure here never stops the deploy."""
import json
import os
import sys
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "doctrine", "kit", "python"))
from tic_doctrine import feeds as tic_feeds  # noqa: E402

SITE_URL = "https://noisefloor.theintelligence.company"

# The kinds of item feed_v2.py writes (the second part of a subject_id). A kind added there belongs here too, or its
# file appears and disappears with its items; tests/test_site_feeds.py checks the list against feed_v2.py.
KINDS = ("summary", "region", "area", "event", "spoof-place", "spoof-region", "limb-s4", "roti", "milair", "sea")


def countries() -> list[str]:
    """Every country code in the kit's country outlines (Natural Earth, public domain)."""
    path = os.path.join(ROOT, "doctrine", "kit", "geo", "countries.json")
    with open(path, encoding="utf-8") as f:
        return sorted({c["cc"] for c in json.load(f)["countries"] if c.get("cc")})


def build(site: str) -> dict:
    with open(os.path.join(site, "data", "feed.geojson"), encoding="utf-8") as f:
        feed = json.load(f)
    return tic_feeds.build(feed, Path(site) / "feeds", site=SITE_URL, title="Noisefloor",
                           by=[("kind", "id:2"), ("country", "countries")],
                           views=[("anomalies", "tier", ["anomaly", "warning"])],
                           known={"kind": list(KINDS), "country": countries()})


def main():
    site = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "site")
    build(site)
    problems = tic_feeds.check_dir(Path(site) / "feeds")
    with open(os.path.join(site, "feeds", "index.json"), encoding="utf-8") as f:
        n = len(json.load(f).get("feeds") or [])
    print(f"site_feeds: {n} files -> {os.path.join(site, 'feeds')}")
    if problems:
        sys.exit("site_feeds: " + "; ".join(problems[:10]))


if __name__ == "__main__":
    main()
