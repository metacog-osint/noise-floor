"""The Sea page states the detector's reading, not spoofing as fact: a ship that fails the tests reads as
"GNSS interference likely" (tools/ais_detect.py), and a faulty transponder can fail them too."""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
BANNED = re.compile(r"spoofed positions|spoofed GNSS receiver|spoofed or jammed|showed\" : \" showed", re.I)


def test_sea_page_wording():
    for rel in ("site_src/sea.html", "site_src/sea.js", "tools/sea_site.py", "tools/weekly.py"):
        text = (ROOT / rel).read_text(encoding="utf-8")
        hits = BANNED.findall(text)
        assert not hits, (rel, hits)
    assert "GNSS interference likely" in (ROOT / "site_src/sea.html").read_text(encoding="utf-8")


if __name__ == "__main__":
    test_sea_page_wording()
    print("ok")
