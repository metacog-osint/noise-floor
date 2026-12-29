"""The fields other programs read (registry/contracts.json, tools/contracts.py): the checker itself, the documents no other
test makes, and a check in the tests for every contract. No network, no data/. Run as a plain script."""
import copy
import glob
import json
import os
import re
import subprocess
import sys
import tempfile

import h3
import pyarrow as pa
import pyarrow.parquet as pq

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(ROOT, "tools")
sys.path.insert(0, TOOLS)
import contracts  # noqa: E402

DAY = "2026-12-01"
SMALL = {"fields": {"day": "date", "rows": "list", "rows[].id": "string", "rows[].n": "integer?", "by{}": "object",
                    "at": "datetime?", "cells": "list", "cols": "list"},
         "columns": {"cols": {"names": ["h3", "n"], "rows": "cells"}}, "rows": {"cells": 2}, "equals": {"kind": "a/1"}}
GOOD = {"kind": "a/1", "day": DAY, "rows": [{"id": "x", "n": 1}, {"id": "y"}], "by": {"k": {}}, "at": None,
        "cols": ["h3", "n", "new"], "cells": [["c", 1, 2]]}


def broken(**change):
    doc = {**copy.deepcopy(GOOD), **change}
    return contracts.errors(SMALL, {k: v for k, v in doc.items() if v != "GONE"})


def test_errors():
    assert contracts.steps("a[].b{}.c") == ["a", "[]", "b", "{}", "c"]
    assert broken() == [] and broken(new_field=1) == []                    # added fields are welcome
    assert broken(day="GONE") == ["day: gone"] and broken(at="GONE") == []
    assert broken(day="1 Dec 2026")[0].startswith("day: not date") and broken(day=None) == []
    assert broken(rows=[]) == [] and broken(rows="GONE")[0] == "rows: gone"
    assert broken(rows=[{"id": "x"}, {"name": "y"}]) == ["rows[].id: missing in 1 of 2"]
    assert broken(rows=[{"name": "y"}]) == ["rows[].id: gone"]
    assert broken(rows=[{"id": "x", "n": "1"}])[0].startswith("rows[].n: not integer")     # optional, still typed
    assert broken(rows=[{"id": "x", "n": True}])[0].startswith("rows[].n: not integer")
    assert broken(by={"k": 3})[0].startswith("by{}: not object")
    assert broken(cols=["h3", "count", "new"]) == ["cols: no n"]
    assert broken(cells=[["c", 1]]) == ["cells: 1 rows do not match cols"]
    assert "cells: 1 rows with fewer than 2 values" in broken(cells=[["c"]])
    assert broken(kind="a/2") == ["kind: 'a/2', not 'a/1'"]


def refused(*args, **kw):
    try:
        contracts.check(*args, **kw)
    except AssertionError as e:
        return str(e)
    return ""


def test_check():
    day = {"day": DAY, "window": [DAY, DAY], "cells": [["a", 1.0, 3]]}
    contracts.check("sentinel1", day)
    assert "window: gone" in refused("sentinel1", {k: v for k, v in day.items() if k != "window"})
    assert "shows no value for window" in refused("sentinel1", {**day, "window": None})
    contracts.check("sentinel1", {**day, "window": None}, unseen=("window",))
    contracts.check("swx-current", {"notices": {"items": [], "read": {}}}, only=("notices",))
    assert "no value for notices.read" in refused("swx-current", {"notices": {"items": []}}, only=("notices",))
    assert "no field under" in refused("swx-current", {}, only=("notice",))


# ------------------------------------------------------------------------- the documents no other test makes
def table(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    pq.write_table(pa.Table.from_pylist(rows), path)


def cell(lat, lon, res, **kw):
    c = h3.latlng_to_cell(lat, lon, res)
    la, lo = h3.cell_to_latlng(c)
    return {"h3": c, "lat": la, "lon": lo, **kw}


def with_paths(module, folders, fn):
    """fn() with the module's folders set to these."""
    old = {k: getattr(module, k) for k in folders}
    for k, v in folders.items():
        setattr(module, k, v)
    try:
        return fn()
    finally:
        for k, v in old.items():
            setattr(module, k, v)


def test_cygnss():
    import cygnss_daily as D
    with tempfile.TemporaryDirectory() as t:
        table(os.path.join(t, f"{DAY}.r3.parquet"), [
            cell(33.0, 44.0, 3, n=40, med_db=D.RAISED_DB + 2), cell(10.0, 60.0, 3, n=40, med_db=0.1),
            cell(-5.0, 20.0, 3, n=1, med_db=D.RAISED_DB + 9)])                     # too few looks: not judged
        doc = with_paths(D, {"GRID": t}, lambda: D.summarise(DAY))
    assert (doc["judged_cells"], doc["raised_cells"], len(doc["cells"])) == (2, 1, 1), doc
    contracts.check("cygnss", doc)


def test_cosmic2():
    import cosmic2_daily as D
    import cosmic2_rfi as C2
    with tempfile.TemporaryDirectory() as t:
        with open(os.path.join(t, f"{DAY}.pointing.json"), "w", encoding="utf-8") as f:
            json.dump({"pointing": {"2.0": {}, "5.1": {}}}, f)
        rows = [cell(33.0, 44.0, 2, score=D.THRESHOLD + 0.1, n_vis=50), cell(0.0, 60.0, 2, score=0.01, n_vis=50)]
        old, C2.read_grid = C2.read_grid, lambda *a, **k: {r["h3"]: r for r in rows}
        try:
            doc = with_paths(C2, {"DAYS_DIR": t}, lambda: D.summarise(DAY))
        finally:
            C2.read_grid = old
    assert (doc["judged_cells"], doc["raised_cells"], doc["satellites"]) == (2, 1, ["C2E2", "C2E5"]), doc
    contracts.check("cosmic2", doc)


def test_sentinel6():
    import s6_daily as D
    import s6_rfi as S
    with tempfile.TemporaryDirectory() as t:
        with open(os.path.join(t, f"{DAY}.json"), "w", encoding="utf-8") as f:
            json.dump({"epochs": 86400}, f)
        rows = [cell(33.0, 44.0, 2, score=D.THRESHOLD + 0.1, n_vis=50), cell(0.0, 60.0, 2, score=0.01, n_vis=50)]
        old, S.read_grid = S.read_grid, lambda *a, **k: {r["h3"]: r for r in rows}
        try:
            doc = with_paths(S, {"DAYS_DIR": t}, lambda: D.summarise(DAY))
        finally:
            S.read_grid = old
    assert (doc["judged_cells"], doc["raised_cells"], doc["epochs"]) == (2, 1, 86400), doc
    contracts.check("sentinel6", doc)


def test_swarm():
    import swarm_daily as D
    import swarm_pcode as Q
    G = Q.cells()
    at = {n: (G["cen"] @ Q.C2.unit_ll(*p)).argmax() for n, p in {"strong": (52.0, 30.0), "raised": (48.0, 130.0)}.items()}
    n, z = Q.np.full(len(G["ids"]), 9, Q.np.float32), Q.np.zeros(len(G["ids"]), Q.np.float32)
    for k, db in (("strong", 20.0), ("raised", 5.0)):
        z[G["near"][at[k]] > 0] = 9 * db
    old, D.read_sums = D.read_sums, lambda d: (n, z)
    try:
        doc = D.summarise(DAY)
    finally:
        D.read_sums = old
    kinds = {c[0]: c[2] for c in doc["cells"]}
    assert kinds[G["ids"][at["strong"]]] == 3 and kinds[G["ids"][at["raised"]]] == 1 and 2 in kinds.values(), doc["regions"]
    assert len(doc["days"]) == 8 and doc["regions"][0]["kind"] == "strong" and "where" not in doc["regions"][0]
    contracts.check("swarm", doc)


def test_smap():
    import smap_daily as D
    import smap_rfi as M
    with tempfile.TemporaryDirectory() as t:
        row = {"looks": 20, "share": 0.9, "contrast": 0.8, "ring": 0.05}
        table(os.path.join(t, f"{DAY}.d{D.WINDOW}.parquet"), [
            {"lat": 33.0, "lon": 44.0, **row}, {"lat": 10.0, "lon": 60.0, **row, "share": 0.1, "contrast": 0.0}])
        doc = with_paths(M, {"DAYS_DIR": t, "SHARE_DIR": t}, lambda: D.summarise(DAY))
    assert len(doc["sources"]) == 1 and len(doc["busy"]) == 1, doc
    contracts.check("smap", doc)


def test_aircraft_map():
    import export_site_data as E
    k = h3.latlng_to_cell(54.8, 20.5, 4)
    row = {"h3": k, "aircraft": 20, "bad_nacp_live": 5, "bad_nacp": 6, "capable": 18, "cap_bad_acc10": 7, "bad_nacp_any": 8}
    with tempfile.TemporaryDirectory() as t:
        table(os.path.join(t, f"{DAY}.parquet"), [row, {**row, "aircraft": 2}])
        path = os.path.join(t, "out", f"{DAY}.map.json")
        with_paths(E, {"DAILY": t}, lambda: E.map_day(DAY, path))
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    assert doc["cells"] == [[k, 20, 5, 6, 18, 7, 8]], doc
    contracts.check("aircraft-map", doc)


def test_cell_countries():
    with open(os.path.join(ROOT, "site", "data", "cell_countries.json"), encoding="utf-8") as f:
        contracts.check("cell-countries", json.load(f))


# ------------------------------------------------------------------------- the list, and the command the site update runs
def test_every_contract_is_tested():
    with open(os.path.join(ROOT, "registry", "datasets.json"), encoding="utf-8") as f:
        sets = {d["id"]: d for d in json.load(f)["datasets"]}
    calls = set()
    for p in glob.glob(os.path.join(ROOT, "tests", "test_*.py")):
        if os.path.basename(p) == "test_check_public.py":
            continue
        with open(p, encoding="utf-8") as f:
            calls |= set(re.findall(r"^ *contracts\.check\(\"([a-z0-9-]+)\"", f.read(), re.M))
    for key, c in contracts.load().items():
        assert key in sets, f"{key}: not in registry/datasets.json"
        assert sets[key]["status"] != "ended", f"{key}: the dataset has ended"
        assert key in calls, f"{key}: no test calls contracts.check(\"{key}\", ...)"
        assert set(c) <= {"fields", "columns", "rows", "equals"} and c["fields"], key
        for name, kind in c["fields"].items():
            assert kind.rstrip("?") in contracts.TYPES, f"{key} {name}: {kind}"
        for name in [*c.get("columns", {}), *c.get("rows", {}), *c.get("equals", {})]:
            assert name in c["fields"], f"{key}: {name} is not in its fields"
    assert calls <= set(contracts.load()), f"no contract for {calls - set(contracts.load())}"


def run(site, release):
    r = subprocess.run([sys.executable, os.path.join(TOOLS, "contracts.py"), site, release], capture_output=True, text=True,
                       encoding="utf-8")
    return r.returncode, r.stdout + r.stderr


def test_command():
    with tempfile.TemporaryDirectory() as t:
        site, rel = os.path.join(t, "site"), os.path.join(t, "rel")
        os.makedirs(os.path.join(site, "data", "gnss"))
        os.makedirs(rel)
        days = os.path.join(site, "data", "gnss", "days.json")
        s1 = os.path.join(rel, f"{DAY}.s1.json")

        def put(path, doc):
            with open(path, "w", encoding="utf-8") as f:
                f.write(doc if isinstance(doc, str) else json.dumps(doc))
        put(days, [{"day": DAY}])
        put(s1, {"day": DAY, "window": [], "cells": []})
        code, text = run(site, rel)
        assert code == 0 and "2 files read" in text and "0 broken" in text, text
        assert "::warning::contracts: no /data/board.json to check" in text, text        # a missing file never stops the site
        put(s1, {"date": DAY, "window": [], "cells": []})                                # a release file is out already: named only
        code, text = run(site, rel)
        assert code == 0 and f"::warning::contracts: release file {DAY}.s1.json: day: gone" in text, text
        put(days, [{"date": DAY}])
        code, text = run(site, rel)
        assert code == 1 and "::error::" in text and "data/gnss/days.json: [].day: gone" in text, text
        put(days, "[{")
        code, text = run(site, rel)
        assert code == 1 and "not JSON" in text, text


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
