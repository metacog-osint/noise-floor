#!/usr/bin/env python3
"""contracts.py: do the published files still hold the fields their readers open?

  python3 tools/contracts.py SITE [RELEASE_DIR]     # at every site update, before the upload

registry/contracts.json lists the fields by dataset. The builder tests call check(id, document) on the documents they
make, so a renamed or removed field fails there first; tests/test_contracts.py makes sure every contract has such a call.
This command then reads the files really built: a site file that broke its contract stops the upload (exit 1), so the
site keeps the last good copy; a release file is out already, so it only gives a workflow warning, as does a site file that is
missing (its builder failed; board.json names it). Standard library only.
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import catalog  # noqa: E402

DEFS = os.path.join(ROOT, "registry", "contracts.json")
NEWEST = 3          # day files read per dataset
TYPES = {"string": lambda v: isinstance(v, str), "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
         "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool), "boolean": lambda v: isinstance(v, bool),
         "list": lambda v: isinstance(v, list), "object": lambda v: isinstance(v, dict),
         "date": lambda v: isinstance(v, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", v) is not None,
         "datetime": lambda v: isinstance(v, str) and re.match(r"\d{4}-\d{2}-\d{2}[T ]\d{2}", v) is not None}


def load():
    with open(DEFS, encoding="utf-8") as f:
        return json.load(f)["contracts"]


def steps(name):
    """'a[].b' -> ['a', '[]', 'b']; '{}' stands for every value of an object."""
    return [p for p in re.split(r"(\[\]|\{\})|\.", name) if p]


def values(doc, name):
    """(values found at the path, parents that lack one of its keys). An empty list or object proves nothing: ([], 0)."""
    now, absent = [doc], 0
    for s in steps(name):
        nxt = []
        for v in now:
            if s == "[]":
                nxt += v if isinstance(v, list) else []
            elif s == "{}":
                nxt += list(v.values()) if isinstance(v, dict) else []
            elif isinstance(v, dict) and s in v:
                nxt.append(v[s])
            elif v is not None:
                absent += 1
        now = nxt
    return now, absent


def field_errors(doc, name, kind, optional=False):
    """What is wrong with one field: gone, missing from some rows, or another type. Null passes, and so does a list or
    object with nothing in it. An optional field may be missing."""
    found, absent = values(doc, name)
    absent = 0 if optional else absent
    if absent and not found:
        return [f"{name}: gone"]
    if absent:
        return [f"{name}: missing in {absent} of {absent + len(found)}"]
    real = [v for v in found if v is not None]
    bad = [v for v in real if not TYPES[kind](v)]
    return [f"{name}: not {kind} ({str(bad[0])[:40]!r}, {len(bad)} of {len(real)})"] if bad else []


def rows_of(doc, name):
    return [r for rows in values(doc, name)[0] if isinstance(rows, list) for r in rows]


def errors(contract, doc):
    """Everything in one document that breaks its contract."""
    out = []
    for name, kind in contract["fields"].items():
        out += field_errors(doc, name, kind.rstrip("?"), kind.endswith("?"))
    for name, col in contract.get("columns", {}).items():
        have = next(iter(values(doc, name)[0]), None) or []
        gone = [c for c in col["names"] if c not in have]
        if gone:
            out.append(f"{name}: no {', '.join(gone)}")
        short = [r for r in rows_of(doc, col["rows"]) if not isinstance(r, list) or len(r) != len(have)]
        if short:
            out.append(f"{col['rows']}: {len(short)} rows do not match {name}")
    for name, least in contract.get("rows", {}).items():
        short = [r for r in rows_of(doc, name) if not isinstance(r, list) or len(r) < least]
        if short:
            out.append(f"{name}: {len(short)} rows with fewer than {least} values")
    for name, want in contract.get("equals", {}).items():
        other = [v for v in values(doc, name)[0] if v != want]
        if other:
            out.append(f"{name}: {str(other[0])[:40]!r}, not {want!r}")
    return out


def under(name, tops):
    """Whether a field is one of `tops` or inside one: 'notices.read' and 'notices' are under 'notices'."""
    return any(name == t or name.startswith((t + ".", t + "[]", t + "{}")) for t in tops)


def check(dataset, *docs, unseen=(), only=None):
    """For the builder tests: every document keeps the contract, and together they show a value for every field in it, the
    optional ones too, so a renamed optional field fails as well. `unseen` names the fields (with all inside them) that a
    test can't produce; `only` limits the check to some, for the test of a part of a document."""
    c = load()[dataset]
    if only:
        c = {"fields": {n: k for n, k in c["fields"].items() if under(n, only)}}
        assert c["fields"], f"{dataset}: no field under {only}"
    docs = [json.loads(json.dumps(doc)) for doc in docs]       # as published: tuples become lists, keys become text
    for doc in docs:
        bad = errors(c, doc)
        assert not bad, f"{dataset}: {'; '.join(bad[:6])} (registry/contracts.json: other programs read these fields)"
    empty = [n for n in c["fields"] if not under(n, unseen)
             and not any(v is not None for doc in docs for v in values(doc, n)[0])]
    assert not empty, f"{dataset}: this test shows no value for {', '.join(empty)}"


def newest(d, site, release_dir):
    """Local paths of a dataset's newest files, newest last."""
    if d.get("path"):
        rx, base = catalog.pattern(d["path"]), site
        names = [p for p in catalog.site_files(site) if rx.match(p)]
        return [os.path.join(base, *p.strip("/").split("/")) for p in sorted(names)[-NEWEST:]]
    if not release_dir or not os.path.isdir(release_dir):
        return []
    rx = catalog.pattern(d["file"])
    return [os.path.join(release_dir, n) for n in sorted(os.listdir(release_dir)) if rx.match(n)][-NEWEST:]


def main():
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__)
    site, release_dir = sys.argv[1], sys.argv[2] if len(sys.argv) == 3 else None
    sets = {d["id"]: d for d in catalog.load(catalog.DEFS)["datasets"]}
    broken, read = [], 0
    for key, c in load().items():
        d = sets[key]
        paths = newest(d, site, release_dir)
        if not paths and d.get("path"):
            print(f"::warning::contracts: no {d['path']} to check")
        for p in paths:
            name = os.path.relpath(p, site if d.get("path") else release_dir).replace(os.sep, "/")
            try:
                with open(p, encoding="utf-8") as f:
                    bad = errors(c, json.load(f))
            except ValueError as e:
                bad = [f"not JSON ({e})"]
            read += 1
            if bad and d.get("path"):
                broken.append(f"{name}: {'; '.join(bad[:4])}")
            elif bad:
                print(f"::warning::contracts: release file {name}: {'; '.join(bad[:4])}")
    print(f"contracts: {read} files read for {len(load())} contracts, {len(broken)} broken")
    if broken:
        sys.exit("::error::a field other programs read is gone or changed: " + " | ".join(broken[:8]))


if __name__ == "__main__":
    main()
