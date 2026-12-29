"""Links between pages: every link to a section of Validation, Methods, Trends, the reports, the Guide or the Balloons page lands
on an id that page has, moved pages redirect, and Validation or Balloons links to every dated report. Run: python tests/test_page_links.py"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import build_site as B  # noqa: E402

SITE, SRC = os.path.join(ROOT, "site"), os.path.join(ROOT, "site_src")
PAGES = ["validation", "methods", "guide", "balloons", "charts"] + [r[:-5] for r in B.REPORTS]


def read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as f:
        return f.read()


def ids(page):
    return set(re.findall(r'\sid="([^"]+)"', read(SITE, page + ".html")))


def sources():
    """Everything that can hold a link: page bodies, page scripts, the dataset list and the board."""
    for d, _, files in os.walk(SRC):
        for f in files:
            if f.endswith((".html", ".js")):
                yield os.path.relpath(os.path.join(d, f), ROOT), read(d, f)
    yield "registry/datasets.json", read(ROOT, "registry", "datasets.json")
    yield "tools/board.py", read(ROOT, "tools", "board.py")


def test_section_links():
    have = {p: ids(p) for p in PAGES}
    link = re.compile(r"/(" + "|".join(map(re.escape, PAGES)) + r")(?:\.html)?#([A-Za-z0-9_-]+)")
    n, bad = 0, []
    for name, text in sources():
        for page, frag in link.findall(text):
            n += 1
            if frag not in have[page]:
                bad.append(f"{name}: /{page}#{frag}")
    assert n > 60, n
    assert not bad, bad


def test_links_within_a_page():
    for page in PAGES:
        text, have = read(SITE, page + ".html"), ids(page)
        bad = [h for h in re.findall(r'href="#([^"]+)"', text) if h not in have]
        assert not bad, (page, bad)


def test_moved_sections():
    """The event tables are on Trends and the list of places that can't be scored is on the Map. Validation keeps both
    ids with a link. (Other links to the Map carry its day and layers after the #, so they are not checked above.)"""
    text = read(SITE, "validation.html")
    assert {"events", "blind-spots"} <= ids("validation")
    assert 'href="/charts#events"' in text and 'href="/map#blind-spots"' in text
    assert "blind-spots.js" not in text and "blind-spots.js" in read(SITE, "map.html")
    assert "events" in ids("charts") and {"blind-spots", "blind-spots-table"} <= ids("map")


def test_map_sections():
    """Sections of the Map that other pages and sites link to keep their ids, now inside closed rows."""
    assert {"howto", "howto-hot", "hot", "events", "ev-h", "nt-h", "map-table-h", "blind-spots", "terms"} <= ids("map")
    assert {"map-layers", "map-controls", "map-days"} <= ids("guide")


def test_moved_pages():
    lines = read(SITE, "_redirects").splitlines()
    assert "/lanes /validation 301" in lines, lines
    assert not os.path.exists(os.path.join(SITE, "lanes.html"))
    for line in lines:
        old, new, code = line.split()
        page, _, frag = new.lstrip("/").partition("#")
        assert code == "301" and os.path.exists(os.path.join(SITE, page + ".html")), line
        assert not frag or frag in ids(page), line


def test_reports():
    text = read(SITE, "validation.html") + read(SITE, "balloons.html")
    for r in B.REPORTS:
        assert f'href="/{r[:-5]}' in text, r
        assert 'href="/validation"' in read(SITE, r), r


def test_validation_rows():
    text = read(SITE, "validation.html")
    rows = re.findall(r'<details class="check" id="([^"]+)">\s*<summary class="check-row">(.*?)</summary>', text, re.S)
    assert len(rows) >= 20, len(rows)
    for i, s in rows:
        cells = re.findall(r"<span[^>]*>([^<]+)</span>", s)
        assert len(cells) == 4 and all(c.strip() for c in cells), (i, cells)


if __name__ == "__main__":
    for k, v in sorted(globals().items()):
        if k.startswith("test_"):
            v()
            print("ok", k)
