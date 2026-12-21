"""Shared space weather line: every built page carries the hidden element, loads the module after tic-time.js,
and the vendored copies are the shared module's files (version line kept, built copy equal to the source)."""
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
errors = []

for name in ("tic-swx.js", "tic-swx.css"):
    src = (ROOT / "site_src" / name).read_bytes()
    if b"\r" in src:
        errors.append(f"site_src/{name}: CRLF line ends (copy the committed LF blob)")
    if (ROOT / "site" / name).read_bytes() != src:
        errors.append(f"site/{name} differs from site_src/{name}; run tools/build_site.py")
js = (ROOT / "site_src" / "tic-swx.js").read_text(encoding="utf-8")
if not re.match(r"/\*! tic-swx\.js v\d+\.\d+ ", js):
    errors.append("tic-swx.js: version line missing")

pages = sorted((ROOT / "site").glob("*.html"))
if len(pages) < 10:
    errors.append("site/*.html: fewer pages than expected")
for page in pages:
    html = page.read_text(encoding="utf-8")
    if html.count("data-tic-swx hidden") != 1:
        errors.append(f"{page.name}: expected one hidden data-tic-swx element")
    t, s, c = (html.find(x) for x in ('src="/tic-time.js', 'src="/tic-swx.js', 'href="/tic-swx.css'))
    if min(t, s, c) < 0 or s < t:
        errors.append(f"{page.name}: tic-swx.js must load after tic-time.js, with its stylesheet")
    if html.find("data-tic-swx") < html.find('class="tabs"'):
        errors.append(f"{page.name}: the line belongs under the tab row")

if errors:
    print("\n".join(errors))
    sys.exit(1)
print(f"ok: {len(pages)} pages carry the space weather line")
