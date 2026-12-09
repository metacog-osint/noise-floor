"""Every script and stylesheet a site page loads from another host carries a Subresource Integrity hash, so a changed
file on the CDN is refused by the browser instead of run. Run: python tests/test_sri.py   (or pytest)"""
import glob
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TAG = re.compile(r'<(?:script|link)\b[^>]*?(?:src|href)="(https?://[^"]+)"[^>]*>', re.I)


def test_cdn_tags_have_integrity():
    missing = []
    for path in sorted(glob.glob(os.path.join(ROOT, "site_src", "*.html"))):
        text = open(path, encoding="utf-8").read().replace('\\"', '"')    # the head sits in JSON front matter
        for m in TAG.finditer(text):
            tag, url = m.group(0), m.group(1)
            if not (tag.lower().startswith("<script") or 'stylesheet' in tag):
                continue                     # preconnect and other links fetch nothing to run
            if "fonts.googleapis.com" in url:
                continue                     # Google Fonts serves CSS per browser, so no fixed hash exists
            if "integrity=" not in tag or "crossorigin=" not in tag:
                missing.append(f"{os.path.basename(path)}: {url}")
    assert not missing, missing


if __name__ == "__main__":
    test_cdn_tags_have_integrity()
    print("PASS test_cdn_tags_have_integrity")
