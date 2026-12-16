"""The Space weather page's structure (site_src/space.html, space-parts.js): the day's four blocks come first and in
order, observed and forecast are separate blocks, every section has its one-line summary for the list of parts, and
the addresses other pages link to are still in the page. Run as a plain script: python tests/test_space_page.py"""
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(name):
    with open(os.path.join(ROOT, "site_src", name), encoding="utf-8") as f:
        return f.read()


HTML = read("space.html")
BLOCKS = ["observed", "forecast", "effects", "in-force"]
# section ids, and ids inside sections, that links on this site or elsewhere point at
ANCHORS = ["notices", "other-notices", "geomagnetic", "cme-forecasts", "scintillation", "solar-radio", "radiation", "hf-radio", "howto",
           "regional-geomagnetic", "aurora", "geostationary", "drag",
           "hf-model-h", "hf-obs-h", "hf-beacons-h", "swx-top", "geo-now", "scint-now", "radio-now", "rad-now", "notices-body", "cme-body"]


def test_four_blocks_first_and_in_order():
    day = HTML.index('<div class="swx-day" id="today">')
    at = [HTML.index('<section class="swx-card%s" id="%s"' % (" swx-fc" if b == "forecast" else "", b)) for b in BLOCKS]
    assert at == sorted(at) and at[0] > day, at
    first_part = min(m.start() for m in re.finditer(r'<section id="', HTML))
    assert at[-1] < first_part, "the four blocks come before every section"
    assert HTML.index("</h1>") < day


def test_observed_and_forecast_are_separate_blocks():
    obs = HTML[HTML.index('id="observed"'):HTML.index('id="forecast"')]
    fc = HTML[HTML.index('id="forecast"'):HTML.index('id="effects"')]
    assert 'id="obs-body"' in obs and 'id="fc-body"' not in obs
    assert 'id="fc-body"' in fc and 'id="obs-body"' not in fc
    assert "not a measurement" in fc, "the forecast block is labelled"


def test_every_section_has_a_summary_line():
    secs = re.findall(r'<section id="([a-z0-9-]+)"([^>]*)>', HTML)
    assert len(secs) >= 9, secs
    for sid, attrs in secs:
        m = re.search(r'data-part-summary="([^"]+)"', attrs)
        assert m, "section %s needs data-part-summary: it is the section's line in the list of parts" % sid
        assert 20 <= len(m.group(1)) <= 160 and m.group(1).endswith("."), (sid, m.group(1))


def test_sections_grouped_by_what_a_reader_asks():
    parts = read("space-parts.js")
    groups = re.findall(r'\["([a-z]+)", "[^"]+"\]', parts[parts.index("var GROUPS"):parts.index("var ELSEWHERE")])
    assert groups[:2] == ["storms", "gnss"] and groups[-1] == "reading", groups
    secs = re.findall(r'<section id="([a-z0-9-]+)"([^>]*)>', HTML)
    order = []
    for sid, attrs in secs:
        m = re.search(r'data-part-group="([a-z]+)"', attrs)
        assert m and m.group(1) in groups, "section %s needs a data-part-group from GROUPS in space-parts.js" % sid
        order.append(groups.index(m.group(1)))
    assert order == sorted(order), "sections sit in the page in the order of their groups, so print and the row of links match the list"
    assert secs[-1][0] == "howto", "explanations stay in one section at the end"
    for g in re.findall(r'group: "([a-z]+)"', parts):
        assert g in groups, g


def test_addresses_are_kept():
    for a in ANCHORS:
        assert re.search(r'id="%s"' % re.escape(a), HTML), "id %s is linked to and must stay in the page" % a
    parts = read("space-parts.js")
    assert 'nav.id = "now"' in parts, "#now, the first view's older address"
    assert '"/sun"' in parts, "the Sun outages page is in the list of parts"



def test_parts_drawn_from_the_file():
    more, page = read("space-more.js"), read("space.js")
    shared = re.search(r"window\.SpacePage = \{(.*?)\};", page, re.S).group(1)
    for name in sorted(set(re.findall(r"\bP\.([A-Za-z]+)", more))):
        assert re.search(r"\b%s:" % name, shared), "space-more.js uses P.%s, which space.js does not share" % name
    for body in ("reg-body", "aur-body", "gso-body", "drag-body"):
        assert 'id="%s"' % body in HTML and '"%s"' % body in more, body
    methods = read("methods.html")
    for a in re.findall(r'"/methods#([a-z0-9-]+)"', more):
        assert 'id="%s"' % a in methods, "space-more.js links to /methods#%s" % a


def test_new_parts_keep_kinds_apart():
    more = read("space-more.js")
    assert 'x.fault === "unknown"' in more and "No reading: two versions disagree" in more, "a Dst with no known good version is not shown as a reading"
    assert "x.fault_since" in more and "points to a fault at a station" in more, "the page says which version it reads and why"
    for label in ("Forecast, not a measurement", "Modelled, not a measurement", "Where aurora should be (modelled)", "(modelled)</h3>"):
        assert label in more, label


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
