"""The Data page (site_src/data.html, built by tools/build_site.py): every dataset of registry/datasets.json is on it, the
addresses other pages link to are still there, and its script example works on a catalog. Run as a plain script."""
import html
import io
import json
import os
import re
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import build_site as B  # noqa: E402

with open(os.path.join(ROOT, "registry", "datasets.json"), encoding="utf-8") as f:
    REG = json.load(f)
with open(os.path.join(ROOT, "site", "data.html"), encoding="utf-8") as f:
    PAGE = f.read()


def test_every_dataset():
    made = B.dataset_list(REG)
    assert made in PAGE, "site/data.html is out of step: run python tools/build_site.py"
    assert sorted(re.findall(r'data-id="([^"]+)"', made)) == sorted(d["id"] for d in REG["datasets"])
    assert made.count('class="ds"') == len(REG["datasets"]) and f"{len(REG['datasets'])} datasets in {len(B.GROUPS)} groups" in PAGE
    for d in REG["datasets"]:
        assert d["cannot_see"] in html.unescape(made), d["id"]


def test_addresses():
    ids = re.findall(r'\bid="([^"]+)"', PAGE)
    assert len(ids) == len(set(ids)), [i for i in ids if ids.count(i) > 1]
    for a in ("licences", "gnss", "columns", "loss", "python", "gis", "site-files", "subscribe", "geomag", "cite", "datasets", "script"):
        assert a in ids, a
    for a in re.findall(r'href="#([^"]+)"', PAGE):
        assert a in ids, f"#{a} goes nowhere"


def test_script_example():
    code = html.unescape(re.search(r'id="script".*?<pre><code>(.*?)</code></pre>', PAGE, re.S).group(1))
    base = "https://example.org/pnt-data-{month}/{day}.spoof.json"
    cat = {"datasets": [{"id": "spoofing-day", "title": "Spoofing", "cannot_see": "x", "last_day": "2026-12-22", "credit": "c",
                         "newest": {"url": base.format(month="2026-12", day="2026-12-22")}, "url_template": base}]}
    asked = []

    def fake(ask, *a, **k):
        assert "Python" not in ask.get_header("User-agent", "Python"), "the site answers 403 to Python's default name"
        url = ask.full_url
        asked.append(url)
        return io.BytesIO(json.dumps(cat if url.endswith("/data/catalog.json") else {"day": url[-21:-11], "episodes": 7}).encode())
    real, urllib.request.urlopen = urllib.request.urlopen, fake
    out, sys.stdout = sys.stdout, io.StringIO()
    try:
        exec(compile(code, "example", "exec"), {})                 # noqa: S102  the page's own example
        said = sys.stdout.getvalue()
    finally:
        urllib.request.urlopen, sys.stdout = real, out
    assert asked[-1] == "https://example.org/pnt-data-2026-12/2026-12-01.spoof.json" and "7 spoofing episodes" in said, (asked, said)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
