"""The security policy (Content-Security-Policy in site/_headers) and the page view counter: the policy is sent with every
page and allows no inline script, it covers what the pages load, and each page carries the counter once.
Run: python tests/test_security_policy.py"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE, SRC = os.path.join(ROOT, "site"), os.path.join(ROOT, "site_src")
BEACON = "https://static.cloudflareinsights.com/beacon.min.js"


def read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as f:
        return f.read()


def policy():
    """The policy for every path, as {directive: [sources]}."""
    everywhere = re.match(r"/\*\n((?:  .*\n)+)", read(SITE, "_headers")).group(1)
    lines = re.findall(r"^  Content-Security-Policy: (.*)$", everywhere, re.M)
    assert len(lines) == 1, "one policy for /*"
    parts = [d.split() for d in lines[0].split(";") if d.strip()]
    assert len({p[0] for p in parts}) == len(parts), "a directive given twice is ignored by browsers"
    return {p[0]: p[1:] for p in parts}


def pages():
    found = [os.path.join(d, f) for d, _, files in os.walk(SITE) for f in files if f.endswith(".html")]
    assert len(found) >= 17, found
    return {os.path.relpath(p, SITE).replace(os.sep, "/"): read(p) for p in found}


def allowed(url, sources):
    return any(url.startswith(s) if s.endswith("/") else url == s or url.startswith(s + "/")
               for s in sources if s.startswith("https://"))


def test_policy():
    p = policy()
    assert p["default-src"] == ["'self'"]
    assert p["frame-ancestors"] == p["object-src"] == ["'none'"]
    assert p["base-uri"] == p["form-action"] == ["'self'"]
    for bad in ("'unsafe-inline'", "'unsafe-eval'", "data:", "blob:", "https:", "*"):
        assert bad not in p["script-src"], bad
    assert not any("*" in s for v in p.values() for s in v), "no wildcard sources"
    # Cloudflare Pages reads at most 100 rules and 2,000 characters a line, and skips the rest without an error
    lines = read(SITE, "_headers").splitlines()
    assert max(map(len, lines)) <= 2000 and sum(x.startswith("/") for x in lines) <= 100


def test_pages_load_only_what_it_allows():
    p = policy()
    for name, text in pages().items():
        for tag in re.findall(r"<script\b[^>]*>", text):
            src = re.search(r'\ssrc="([^"]+)"', tag)
            assert src, f"{name}: inline script {tag}"
            assert re.match(r"/[^/]", src[1]) or allowed(src[1], p["script-src"]), f"{name}: {src[1]}"
        for tag in re.findall(r"<link\b[^>]*>", text):
            href = re.search(r'\shref="([^"]+)"', tag)[1]
            if 'rel="stylesheet"' in tag:
                assert re.match(r"/[^/]", href) or allowed(href, p["style-src"]), f"{name}: {href}"
        assert not re.search(r"<[a-z][^>]*\son[a-z]+=", text), f"{name}: inline event handler"
        assert "javascript:" not in text, name


def test_scripts_read_only_what_it_allows():
    """The outside addresses the page scripts keep in a constant and then read."""
    p = policy()
    want = {"connect-src": {"tic-nav.js": "COP", "tic-related.js": "COP", "tic-swx.js": "NF", "space.js": "SWPC",
                            "dash.js": "SWPC", "imagery.js": "PC STAC"},
            "img-src": {"imagery.js": "PC ESRI_TILES"}}
    for directive, files in want.items():
        for f, names in files.items():
            text = read(SRC, f)
            for n in names.split():
                url = re.search(r'\b' + n + r' = "(https://[^"]+)"', text)
                assert url, f"{f}: {n} not found"
                assert allowed(url[1], p[directive]), f"{f}: {url[1]} not in {directive}"


def test_counter():
    p = policy()
    assert allowed(BEACON, p["script-src"]) and allowed("https://cloudflareinsights.com/cdn-cgi/rum", p["connect-src"])
    for name, text in pages().items():
        tags = re.findall(r"<script\b[^>]*data-cf-beacon[^>]*></script>\s*</body>", text)
        assert len(tags) == 1 and text.count("data-cf-beacon") == 1, f"{name}: the counter, once, before </body>"
        assert f'src="{BEACON}"' in tags[0] and 'type="module"' in tags[0], name
        config = json.loads(re.search(r"data-cf-beacon='([^']+)'", tags[0])[1])
        assert re.fullmatch(r"[0-9a-f]{32}", config["token"]), name
        assert config["spa"] is False, f"{name}: a move inside the page would count as another page view"
    terms = read(SRC, "terms.html")
    assert "Cloudflare Web Analytics" in terms and "no analytics" not in terms


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_") and callable(f):
            f()
            print("ok", k)
    sys.exit(0)
