"""Offline tests for tools/today_html.py (the reading in the served Today page). Run: python tests/test_today_html.py"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import today_html as T  # noqa: E402


def page():
    with open(os.path.join(ROOT, "site", "index.html"), encoding="utf-8") as f:
        return f.read()


def test_real_page():
    p = page()
    out = T.render(p, {"brief": "50.4% over <A> & B.", "hotspots": {"day": "2026-12-27"}})
    assert "Sunday 27 December 2026 <span>(UTC data day)</span></p>" in out
    assert "50.4% over &lt;A&gt; &amp; B.</h1>" in out and "Loading today's briefing" not in out
    assert out.count("<h1") == p.count("<h1") and len(out.splitlines()) == len(p.splitlines())
    assert T.render(p, {"summary": "S.", "changes": {"day": "2026-12-01"}}).count("Tuesday 1 December 2026") == 1


def test_nothing_to_say():
    assert T.render(page(), {}) is None and T.render(page(), {"brief": "x"}) is None
    try:
        T.render("<p>no placeholders</p>", {"brief": "x", "hotspots": {"day": "2026-12-27"}})
        raise AssertionError("a page without the placeholders was accepted")
    except ValueError:
        pass


def test_main():
    with tempfile.TemporaryDirectory() as tmp:
        os.makedirs(os.path.join(tmp, "data"))
        with open(os.path.join(tmp, "index.html"), "w", encoding="utf-8", newline="") as f:
            f.write(page())
        with open(os.path.join(tmp, "data", "board.json"), "w", encoding="utf-8") as f:
            json.dump({"brief": "A reading.", "hotspots": {"day": "2026-12-27"}}, f)
        assert T.main(["x", tmp]) == 0
        with open(os.path.join(tmp, "index.html"), encoding="utf-8") as f:
            assert "A reading.</h1>" in f.read()


if __name__ == "__main__":
    for k, v in list(globals().items()):
        if k.startswith("test_"):
            v()
            print("ok", k)
