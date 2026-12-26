"""tools/catalog.py and registry/datasets.json: every release series, release file name and site data folder the code writes
is described, the catalog matches its schema, and a published file nobody described is caught. No network.
Run as a plain script: python tests/test_catalog.py"""
import csv
import glob
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import board  # noqa: E402
import catalog as C  # noqa: E402
import fetch_release_files as F  # noqa: E402
import site_layers  # noqa: E402

DEFS = C.load(C.DEFS)
SCHEMA = C.load(C.SCHEMA)
SETS = DEFS["datasets"]
NOW = datetime(2026, 12, 23, 21, 0, tzinfo=timezone.utc)


def read(p):
    with open(p, encoding="utf-8", errors="replace") as f:
        return f.read()


def code():
    out = {}
    for pat in ("tools/*.py", "pipeline/*.py", "collectors/*.py", "collectors/*.cmd", "nisar/*.cmd", "nisar/**/*.py",
                ".github/workflows/*.yml"):
        for p in glob.glob(os.path.join(ROOT, pat), recursive=True):
            rel = os.path.relpath(p, ROOT).replace(os.sep, "/")
            if "/tests/" not in rel and rel != "tools/catalog.py":
                out[rel] = read(p)
    return out


CODE = code()

# ---- the hand-written file
ids = [d["id"] for d in SETS]
assert len(ids) == len(set(ids)), "an id is used twice"
regs = {r["id"] for r in csv.DictReader(open(os.path.join(ROOT, "registry", "sources.csv"), encoding="utf-8"))}
keys = {row[0] for row in board.LAYERS}
site_ids = {n: set(re.findall(r'\bid="([^"]+)"', read(os.path.join(ROOT, "site", n + ".html"))))
            for n in ("methods", "validation", "data", "balloons", "sea", "sun", "charts", "map")}
for d in SETS:
    at = d["id"]
    assert ("path" in d) != ("release" in d and "file" in d), f"{at}: give either path, or release and file"
    assert d["licence"] in DEFS["licences"] and d["credit"] in DEFS["credits"], f"{at}: unknown licence or credit key"
    assert d["fields"], f"{at}: no fields"
    assert not set(d["sources"]) - regs, f"{at}: not in registry/sources.csv: {set(d['sources']) - regs}"
    assert d.get("freshness_key") is None or d["freshness_key"] in keys, f"{at}: board.LAYERS has no {d['freshness_key']}"
    assert d["status"] != "live" or bool(d.get("freshness_key")) != bool(d.get("no_freshness")), \
        f"{at}: a live dataset needs a freshness_key, or no_freshness with the reason"
    assert d.get("copy_of") is None or d["copy_of"] in ids, f"{at}: copy_of names no dataset"
    assert set(d.get("row_order", {})) <= {f["name"] for f in d["fields"]} | {"hours[].cells", "hours[].stations", "hours[]"}, at
    doc = d.get("doc")
    if doc and doc.startswith("/"):
        page, _, anchor = doc[1:].partition("#")
        assert page in site_ids, f"{at}: {doc}"
        assert not anchor or anchor in site_ids[page], f"{at}: no {doc}"
    elif doc:
        assert os.path.exists(os.path.join(ROOT, doc)), f"{at}: no {doc}"
    for text in (d["title"], d["meaning"], d["cannot_see"]):
        assert not re.search(r"\bhex(es)?\b|\blane\b", text), f"{at}: plain words, please: {text}"

# ---- templates
p = C.pattern("faa_gps_tests.history-{month}-{stamp}.jsonl.gz")
assert p.match("faa_gps_tests.history-2026-12-20261208T170923Z.jsonl.gz")
assert C.pattern("{day}.map.json").match("2026-12-22.map.json") and not C.pattern("{day}.map.json").match("2026-12-22.map.json.gz")
assert not C.pattern("{day}.parquet").match("2026-12-22.hourly.parquet")
assert C.pattern("a-{year}/{year}").match("a-2026/2026") and not C.pattern("a-{year}/{year}").match("a-2026/2025")

# ---- completeness, read from the code: a new release series, release file or site folder needs an entry
releases = {re.sub(r"-?\{\w+\}", "", d["release"]) for d in SETS if d.get("release")}
releases |= {n["where"][8:] for n in DEFS["not_listed"] if n["where"].startswith("release:")}
NOT_A_RELEASE = {"noise-floor-data", "open-data", "no-data"}   # another repo; a DWD address; a word
for path, text in CODE.items():
    for name in set(re.findall(r"(?<![\w./-])[a-z0-9]+(?:-[a-z0-9]+)*-data\b(?![\w./]|-release)", text)):
        assert name in releases | NOT_A_RELEASE, f"{path}: release series {name} is not in registry/datasets.json"
for tag in F.TAGS:
    assert tag.rstrip("-") in releases, f"fetch_release_files reads {tag}, which is not in registry/datasets.json"
samples = {"day": "2026-12-22", "month": "2026-12", "year": "2026", "stamp": "20261222T1230Z", "cell": "822d6ffffffffff"}
kinds = re.search(r"\\\.\(([a-z0-9|-]+)\)\\\.json", F.FILES.pattern).group(1).split("|")
names = [C.pattern(d["file"]) for d in SETS if d.get("release")]
for k in kinds:
    assert any(n.match(f"2026-12-22.{k}.json") for n in names), f"release file <day>.{k}.json is not in registry/datasets.json"
paths = [d["path"] for d in SETS if d.get("path")] + [n["where"][5:] for n in DEFS["not_listed"] if n["where"].startswith("site:")]
folders = {q.split("/")[2] for q in paths if q.startswith("/data/")}
SITE_WRITERS = [t for q, t in CODE.items() if "site" in t]
for text in SITE_WRITERS:
    for name in re.findall(r"""(?:site|site_dir|SITE|SITE_DIR|sys\.argv\[\d\]|OUT)["']?,\s*"data",\s*"([\w.-]+)\"""", text):
        assert name in folders, f"site/data/{name} is not in registry/datasets.json"
for folder, *_ in site_layers.KINDS.values():
    assert folder in folders, f"map layer site/data/{folder} is not in registry/datasets.json"

# ---- a build over a small world
day = [f"2026-12-{n:02d}" for n in range(1, 23) if n != 5]
listing = {"pnt-data-2026-12": [[f"{x}.map.json", 700, f"{x[:8]}{int(x[8:]) + 1:02d}T04:30:00Z", ""] for x in day],
           "igra-data": [["igra-summary.json", 5, "2026-12-21T11:56:12Z", ""]],
           "feed-history": [["anything.txt", 1, "2026-12-21T11:56:12Z", ""]]}
site = {f"/data/gnss/{x}.json": 9 for x in day} | {"/data/board.json": 70, "/feeds/country/fi.xml": 3}
b = {"freshness_layers": [{"key": "aircraft", "name": "Aircraft", "newest": "2026-12-22", "unit": "days", "allowed": 2,
                           "age": 1, "state": "ok"}]}
cat = C.build({**DEFS, "remade_to": {}}, listing, site, b, NOW)
assert C.schema_errors(cat, SCHEMA) == [], C.schema_errors(cat, SCHEMA)[:5]
assert cat["uncatalogued"] == [], cat["uncatalogued"]
by = {d["id"]: d for d in cat["datasets"]}
m = by["aircraft-map"]
assert m["newest"] == {"url": C.DOWNLOAD + "/pnt-data-2026-12/2026-12-22.map.json", "day": "2026-12-22", "bytes": 700,
                       "published": "2026-12-23T04:30:00Z"}, m["newest"]
assert (m["first_day"], m["last_day"], m["days_missing"], m["missing"]) == ("2026-12-01", "2026-12-22", 1, ["2026-12-05"])
assert m["usual_publish"]["usual_time_utc"] == "04:30" and m["usual_publish"]["hours_after_day_end_median"] == 4.5
assert m["usual_publish"]["days_measured"] == 21 and m["freshness"]["state"] == "ok"
# days uploaded again as a whole say nothing about the usual time: only the days after them count, once there are five
for to, n in (("2026-12-10", 12), ("2026-12-20", None)):
    again = C.build({**DEFS, "remade_to": {"pnt-data-{month}": to}}, listing, site, b, NOW)["datasets"]
    u = next(d for d in again if d["id"] == "aircraft-map")["usual_publish"]
    assert (u and u["days_measured"]) == n, (to, u)
assert by["aircraft-map-site"]["usual_publish"] is None and by["aircraft-map-site"]["newest"]["url"].endswith("/data/gnss/2026-12-22.json")
assert by["sonde"]["files"] == 0 and by["sonde"]["newest"] is None and by["sonde"]["first_day"] is None
assert by["igra-history"]["newest"]["day"] is None

# a file nobody described, in a known release, a new release and the site
listing["pnt-data-2026-12"].append(["2026-12-22.new-table.json", 1, "2026-12-23T04:30:00Z", ""])
listing["radar-data"], listing["empty-data"] = [["x.json", 1, "2026-12-23T04:30:00Z", ""]], []
site["/data/new/index.json"] = 2
assert C.uncatalogued(DEFS, listing, site) == ["/data/new/index.json", "empty-data", "pnt-data-2026-12/2026-12-22.new-table.json",
                                               "radar-data/x.json"]

# ---- the schema check notices what it should
bad = json.loads(json.dumps(cat))
del bad["datasets"][0]["licence"]
bad["datasets"][1]["status"] = "old"
bad["datasets"][2]["extra"] = 1
bad["built_utc"] = 5
assert len(C.schema_errors(bad, SCHEMA)) == 4, C.schema_errors(bad, SCHEMA)

# ---- the command line: writes both files, lists itself, and --check fails on a gap
with tempfile.TemporaryDirectory() as t:
    s, r = os.path.join(t, "site"), os.path.join(t, "rel")
    os.makedirs(os.path.join(s, "data")), os.makedirs(r)
    json.dump({"igra-data": listing["igra-data"]}, open(os.path.join(r, C.LISTING), "w"))
    argv, sys.argv = sys.argv, ["catalog.py", r, s]
    C.main()
    made = C.load(os.path.join(s, "data", "catalog.json"))
    rows = {d["id"]: d for d in made["datasets"]}
    assert rows["catalog"]["files"] == rows["catalog-schema"]["files"] == 1 and made["uncatalogued"] == []
    sys.argv = ["catalog.py", "--check", s]
    C.main()
    json.dump({}, open(os.path.join(s, "data", "stray.json"), "w"))
    sys.argv = ["catalog.py", r, s]
    C.main()
    sys.argv = ["catalog.py", "--check", s]
    try:
        C.main()
        raise AssertionError("--check passed with a file nobody described")
    except SystemExit as e:
        assert "/data/stray.json" in str(e)
    sys.argv = argv

print(f"catalog: {len(SETS)} datasets described; {len(releases)} release series and {len(folders)} site folders covered; ok")
