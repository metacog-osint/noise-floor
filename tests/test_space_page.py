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


def test_addresses_are_kept():
    for a in ANCHORS:
        assert re.search(r'id="%s"' % re.escape(a), HTML), "id %s is linked to and must stay in the page" % a
    parts = read("space-parts.js")
    assert 'nav.id = "now"' in parts, "#now, the first view's older address"
    assert '"/sun"' in parts, "the Sun outages page is in the list of parts"


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
