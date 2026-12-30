"""Offline tests for tools/area_series.py. Run as a plain script: python tests/test_area_series.py"""
import csv
import io
import json
import os
import shutil
import sys
import tempfile

import h3
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import area_series as S  # noqa: E402
import contracts  # noqa: E402

PUB = S.load_areas()
IDS = {m["id"]: k for k, m in enumerate(PUB.meta)}
BERING_BOX = (50.0, 160.0, 72.0, -140.0)          # Alaska and the Russian Far East, across the 180th meridian


def cells_of(k, areas=PUB):
    return [h3.int_to_str(int(c)) for c in areas.cells[areas.positions(k)]]


def write_day(folder, day, cells, anomalies=(), spoof=(), share2=(), loss=(), baseline=True):
    """Release files for a day: cells [(h3, aircraft, bad)], anomalies [(region, hour, measure)], loss [(h3, heard,
    mlat_only, mlat_any)] (None: no file)."""
    def w(name, obj):
        with open(os.path.join(folder, f"{day}.{name}"), "w", encoding="utf-8") as f:
            json.dump(obj, f)
    w("map.json", {"day": day, "cols": ["h3", "aircraft", "bad_live"], "cells": [list(c) for c in cells]})
    w("anomalies.json", {"day": day, "anomalies": [{"region": r, "hour": h, "measure": m} for r, h, m in anomalies]}
      if baseline else {"day": day, "baseline_days": [], "error": "need >= 5 baseline days"})
    w("spoof.json", {"day": day, "version": "t", "cells": [list(c) for c in spoof], "share2": [list(c) for c in share2]})
    if loss is not None:
        c = list(zip(*loss)) or [[], [], [], []]
        pq.write_table(pa.table({"h3": pa.array(c[0], pa.string()), **{n: pa.array(c[i + 1], pa.int32()) for i, n in
                                 enumerate(("heard", "mlat_only", "mlat_any"))}}), os.path.join(folder, f"{day}.loss_daily.parquet"))


def one(areas, k, folder, day):
    return S.values(S.day_counts(areas, folder, day), k, int(areas.size[k]), int(areas.n_regions[k]))


def test_partition():
    """Every cell of the globe is in exactly one country, sea or `unassigned`."""
    seen = np.zeros(len(PUB.cells), int)
    for k, m in enumerate(PUB.meta):
        if m["kind"] != "region":
            seen[PUB.positions(k)] += 1
    assert len(PUB.cells) == 288122 and (seen == 1).all()
    assert len(IDS) == PUB.n, "area ids repeat"
    assert PUB.size.min() >= 1
    assert "country-ls" in IDS, "Lesotho is inside South Africa's outline"
    for lat, lon, want in ((61.2, -149.9, "country-us"), (64.7, 177.5, "country-ru"), (55.8, 37.6, "country-ru"),
                           (-29.6, 28.2, "country-ls"), (19.5, 58.9 + 3, "sea-arabian-sea"), (58.5, -178.0, "sea-bering-sea"),
                           (58.5, 178.0, "sea-bering-sea")):
        c = int(h3.latlng_to_cell(lat, lon, 4), 16)
        got = [PUB.meta[k]["id"] for k in PUB.area[PUB.cells[PUB.pos] == c] if PUB.meta[k]["kind"] != "region"]
        assert got == [want], (lat, lon, got, want)


def test_parent():
    for lat, lon in ((0, 0), (64, 179.9), (-75, -120), (26, 56)):
        c = h3.latlng_to_cell(lat, lon, 4)
        assert h3.int_to_str(int(S.parent2(np.array([int(c, 16)], np.uint64))[0])) == h3.cell_to_parent(c, 2)


def test_box_across_180():
    """A box whose west edge is east of its east edge holds both sides of the 180th meridian and nothing else."""
    a = S.own_area([BERING_BOX])
    lons = [h3.cell_to_latlng(c)[1] for c in cells_of(0, a)]
    assert any(x > 170 for x in lons) and any(x < -170 for x in lons) and all(x >= 160 or x <= -140 for x in lons)
    west, east = S.own_area([(50, 160, 72, 180)]), S.own_area([(50, -180, 72, -140)])
    both = set(cells_of(0, west)) | set(cells_of(0, east))
    assert both == set(cells_of(0, a)) and a.size[0] == west.size[0] + east.size[0]
    assert a.size[0] < 6000, "the box must not wrap the long way round"
    # Alaska and the Russian Far East both count, once each
    d = tempfile.mkdtemp()
    try:
        ak, ru, ber = (h3.latlng_to_cell(*p, 4) for p in ((61.2, -149.9), (64.7, 177.5), (58.5, 179.9)))
        far = h3.latlng_to_cell(61.0, 10.0, 4)
        write_day(d, "2026-01-01", [(ak, 40, 4), (ru, 20, 2), (ber, 30, 0), (far, 500, 500)], spoof=[(ru, 3), (far, 9)])
        v, _ = one(a, 0, d, "2026-01-01")
        assert (v["aircraft_cells"], v["severe_aircraft_cells"], v["cells_3"], v["spoof_episode_cells"]) == (90, 6, 3, 3), v
        parts = [one(PUB, IDS[i], d, "2026-01-01")[0]["aircraft_cells"] for i in ("country-us", "country-ru", "sea-bering-sea")]
        assert parts == [40, 20, 30]
    finally:
        shutil.rmtree(d)


def test_adds_up():
    """Countries, seas and unassigned add up to the day's map file, and a named box to a plain sum over its cells."""
    rng = np.random.default_rng(1)
    pick = rng.choice(len(PUB.cells), 6000, replace=False)
    cells = [(h3.int_to_str(int(PUB.cells[i])), int(a), int(b)) for i, a, b in
             zip(pick, rng.integers(3, 90, 6000), rng.integers(0, 3, 6000))]
    d = tempfile.mkdtemp()
    try:
        spoof = [(c, 1 + i % 4) for i, (c, _, _) in enumerate(cells[:300])]
        loss = [(c, a, b, 1) for c, a, b in cells[:2000]]
        write_day(d, "2026-01-01", cells, spoof=spoof, loss=loss)
        got = [one(PUB, k, d, "2026-01-01")[0] for k, m in enumerate(PUB.meta) if m["kind"] != "region"]
        tot = lambda c: sum(v[c] or 0 for v in got)  # noqa: E731
        assert tot("aircraft_cells") == sum(c[1] for c in cells)
        assert tot("severe_aircraft_cells") == sum(c[2] for c in cells)
        assert tot("cells_3") == 6000 and tot("cells_5") == sum(c[1] >= 5 for c in cells)
        assert tot("spoof_episode_cells") == sum(n for _, n in spoof)
        assert tot("loss_heard") == sum(x[1] for x in loss)
        k = IDS["region-wide-gulf"]
        s, w, n, e = PUB.meta[k]["boxes"][0]
        inside = [c for c in cells if s <= h3.cell_to_latlng(c[0])[0] <= n and w <= h3.cell_to_latlng(c[0])[1] <= e]
        assert inside and one(PUB, k, d, "2026-01-01")[0]["aircraft_cells"] == sum(c[1] for c in inside)
    finally:
        shutil.rmtree(d)


def test_not_covered_is_never_zero():
    d = tempfile.mkdtemp()
    try:
        ee = cells_of(IDS["country-ee"])
        ly = cells_of(IDS["country-ly"])
        write_day(d, "2026-01-01", [(c, 20, 0) for c in ee] + [(ly[0], 4, 0)], loss=[(ee[0], 100, 0, 0), (ly[0], 100, 0, 5)],
                  share2=[(h3.cell_to_parent(ee[0], 2), 500, 0)])
        v, _ = one(PUB, IDS["country-ee"], d, "2026-01-01")
        assert v["coverage"] == "covered" and v["severe_aircraft_cells"] == 0 and v["severe_share_pct"] == 0
        assert v["cells_jamming_scale"] == 0 and v["anomaly_severe_region_hours"] == 0 and v["spoof_aircraft_hours"] == 0
        # MLAT placed nobody there, so "no position" could not have been seen
        assert v["loss_heard"] == 100 and v["loss_no_position"] is None and v["no_position_share_pct"] is None
        zero_ok = {"cells_3", "cells_5", "regions_covered", "regions_thin", "median30_days"}
        for area in ("country-ly", "sea-south-pacific-ocean", "country-fj"):
            v, _ = one(PUB, IDS[area], d, "2026-01-01")
            assert v["coverage"] == "not_covered"
            zeros = {c for c, x in v.items() if x == 0 and not isinstance(x, str)} - zero_ok
            assert zeros <= ({"loss_no_position", "no_position_share_pct"} if area == "country-ly" else set()), (area, zeros)
            assert v["severe_share_pct"] is None
        # a count above zero in a place that isn't covered is kept
        write_day(d, "2026-01-02", [(ly[0], 30, 20)], spoof=[(ly[0], 7)], loss=None)
        v, _ = one(PUB, IDS["country-ly"], d, "2026-01-02")
        assert v["coverage"] == "not_covered" and v["cells_jamming_scale"] == 1 and v["spoof_episode_cells"] == 7
        assert v["severe_share_pct"] is None and v["regions_jamming_scale"] is None and v["loss_heard"] is None
        # aircraft heard with no usable accuracy reading are counted apart, and the severe share stays as it was
        assert v["unknown_aircraft_cells"] is None and v["unknown_share_pct"] is None      # a file made before the count existed
        write_day(d, "2026-01-03", [(c, 20, 1) for c in ee])
        before, _ = one(PUB, IDS["country-ee"], d, "2026-01-03")
        p = os.path.join(d, "2026-01-03.map.json")
        m = json.load(open(p))
        m["cols"].append("unknown")
        m["cells"] = [[*c, 5] for c in m["cells"]]
        json.dump(m, open(p, "w"))
        v, _ = one(PUB, IDS["country-ee"], d, "2026-01-03")
        assert v["unknown_aircraft_cells"] == 5 * len(ee) and v["unknown_share_pct"] == 20.0
        assert {**v, "unknown_aircraft_cells": None, "unknown_share_pct": None} == before
        # no file at all
        v, h = S.values(None, 0, 10, 2)
        assert v.pop("coverage") == "no_data" and set(v.values()) == {None} and h == {}
    finally:
        shutil.rmtree(d)


def test_same_share_as_the_board():
    """A named area has one share a day: its area file, the day's hotspots file and the trend the board reads agree,
    though the source files hold cells that only one or two aircraft crossed, and one day's release file followed the old rule."""
    import board as B
    import export_site_data as E
    import site_days as D
    areas = {m["name"]: k for k, m in enumerate(PUB.meta) if m["kind"] == "region" and "DAILY_AREAS" in str(m.get("defined_in"))}
    assert set(areas) == set(E.DAILY_AREAS)
    rng, d, saved = np.random.default_rng(3), tempfile.mkdtemp(), E.DAILY
    days = ["2026-01-01", "2026-01-02"]
    try:
        E.DAILY = os.path.join(d, "daily")
        maps = os.path.join(d, "gnss")
        os.makedirs(E.DAILY)
        os.makedirs(maps)
        for day in days:
            rows, seen = [], set()
            for name, k in areas.items():
                for c in cells_of(k)[:60]:
                    if c in seen:                                                  # two boxes overlap
                        continue
                    seen.add(c)
                    lat, lon = h3.cell_to_latlng(c)
                    n = int(rng.integers(1, 7)) if name != "Caucasus" else 1       # the Caucasus: no cell with 3 aircraft
                    bad = n if n < 3 else int(rng.integers(0, 3))                  # the small cells would move the share
                    rows.append({"h3": c, "lat": lat, "lon": lon, "aircraft": n, "bad_nacp_live": bad, "bad_nacp": bad,
                                 "capable": 0, "cap_bad_acc10": 0})
            pq.write_table(pa.Table.from_pylist(rows), os.path.join(E.DAILY, f"{day}.parquet"))
            E.map_day(day, os.path.join(maps, f"{day}.json"))
            shutil.copyfile(os.path.join(maps, f"{day}.json"), os.path.join(d, f"{day}.map.json"))
            write = E.hotspot_day(day, os.path.join(d, f"{day}.hotspots.json"))
            assert write > 0
        p = os.path.join(d, f"{days[0]}.hotspots.json")
        with open(p, encoding="utf-8") as f:
            old = json.load(f)
        for r in old["regions"].values():                                          # as the old rule published it
            r.update(share=99.0, aircraft_hexes=999)
            r.pop("min_aircraft")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(old, f)
        tp = os.path.join(d, "trend.json")
        for _ in range(2):                                                         # the second run reads the build cache
            assert D.write_trend(days, d, tp, maps=maps, cache=os.path.join(d, "cache")) == 2
            with open(tp, encoding="utf-8") as f:
                trend = json.load(f)
            board = {a["name"]: a for a in B.hotspots(trend)["areas"]}
            for name, k in areas.items():
                for i, day in enumerate(days):
                    counts = S.day_counts(PUB, d, day)
                    v = S.values(counts, k, int(PUB.size[k]), int(PUB.n_regions[k]))[0]
                    got = trend["regions"][name]
                    assert got["aircraft_hexes"][i] == (v["aircraft_cells"] or 0), (name, day, got["aircraft_hexes"][i], v["aircraft_cells"])
                    want = v["severe_share_pct"]
                    assert (got["share"][i] is None) == (want is None) and (want is None or abs(got["share"][i] - want) <= 0.051), (name, day)
                assert board[name]["today"] == trend["regions"][name]["share"][1]
        assert board["Caucasus"]["today"] is None and board["Cyprus–Levant"]["today"] < 60
        with open(os.path.join(d, f"{days[1]}.hotspots.json"), encoding="utf-8") as f:
            new = json.load(f)["regions"]
        assert all(new[n]["share"] == trend["regions"][n]["share"][1] for n in areas), "the day's own file follows the rule too"
        os.remove(os.path.join(maps, f"{days[0]}.json"))                           # no map file: no share under another rule
        D.write_trend(days, d, tp, maps=maps)
        with open(tp, encoding="utf-8") as f:
            r = json.load(f)["regions"]["Cyprus–Levant"]
        assert r["share"][0] is None and r["share"][1] is not None
    finally:
        E.DAILY = saved
        shutil.rmtree(d)


def test_coverage_class():
    assert S.coverage_class(2, 2, 0, 100) == "not_covered"
    assert S.coverage_class(1, 1, 0, 1) == "covered", "a one-cell country can be covered"
    assert S.coverage_class(1, 0, 0, 1) == "not_covered"
    assert S.coverage_class(10, 5, 1, 49) == "covered" and S.coverage_class(9, 5, 0, 49) == "thin"
    assert S.coverage_class(9, 5, 1, 49) == "partly"


def test_regions_and_hours():
    """Region inputs go to the areas that hold 5 or more of the region's cells; a jamming-scale region needs one of the
    area's own cells; flagged hours are kept by hour."""
    a = S.own_area(cells=[h3.latlng_to_cell(55.0, 20.5, 2)])
    r = h3.latlng_to_cell(55.0, 20.5, 2)
    kids = sorted(h3.cell_to_children(r, 4))
    four = S.own_area(cells=kids[:4] + sorted(h3.cell_to_children(h3.latlng_to_cell(0, 0, 2), 4)))
    assert a.n_regions[0] == 1 and four.n_regions[0] == 1, "4 cells of a region are too few beside a whole one"
    assert S.own_area(cells=kids[:4]).n_regions[0] == 1, "but an area with nothing better takes what it touches"
    d = tempfile.mkdtemp()
    try:
        write_day(d, "2026-01-01", [(c, 20, 10 if i < 3 else 0) for i, c in enumerate(kids)], share2=[(r, 900, 45)],
                  anomalies=[(r, 5, "gross"), (r, 6, "gross"), (r, 6, "capable_10m")])
        v, h = one(a, 0, d, "2026-01-01")
        assert (v["regions_jamming_scale"], v["cells_jamming_scale"], v["regions_covered"]) == (1, 3, 1)
        assert (v["anomaly_severe_region_hours"], v["anomaly_accuracy_region_hours"]) == (2, 1)
        assert h == {"anomaly_severe_by_hour": {"5": 1, "6": 1}, "anomaly_accuracy_by_hour": {"6": 1}}
        assert (v["spoof_aircraft_hours"], v["spoof_checked_aircraft_hours"]) == (45, 900)
        rest = S.own_area(cells=kids[3:])
        v, _ = one(rest, 0, d, "2026-01-01")
        assert v["regions_jamming_scale"] == 0 and v["cells_jamming_scale"] == 0, "none of this area's own cells"
    finally:
        shutil.rmtree(d)


def small_run(folder, site, cache=None):
    """A site run on two countries, a sea and a box, with 45 days of files (one missing, one day short)."""
    keep = ["country-ee", "country-ly", "sea-bering-sea", "region-wide-gulf"]
    areas = S.Areas([PUB.meta[IDS[i]] for i in keep], [np.sort(PUB.positions(IDS[i])) for i in keep], PUB.cells)
    areas.omitted = PUB.omitted
    idx = S.run_site(folder, site, cache, 1, areas)
    J = lambda n: json.load(open(os.path.join(site, "data", "areas", n), encoding="utf-8"))  # noqa: E731
    return idx, J


def test_site():
    d, site, cache = tempfile.mkdtemp(), tempfile.mkdtemp(), tempfile.mkdtemp()
    first = S.FIRST_DAY
    try:
        S.FIRST_DAY = "2026-01-01"
        ee = cells_of(IDS["country-ee"])
        days = S.calendar("2026-01-01", "2026-02-14")
        for i, day in enumerate(days):
            if day == "2026-01-20":
                continue
            if day == "2026-01-21":
                write_day(d, day, [])              # the source had an empty day
                continue
            bad = 8 if i >= 38 else 1
            write_day(d, day, [(c, 6 if day == "2026-02-01" else 20, bad) for c in ee], baseline=i > 4, loss=None if i < 40 else [])
        idx, J = small_run(d, site, cache)
        assert idx["missing_days"] == ["2026-01-20", "2026-01-21"] and [x["day"] for x in idx["short_days"]] == ["2026-02-01"]
        assert set(idx["columns"]) == set(S.COLUMNS) and idx["last_day"] == "2026-02-14"
        contracts.check("areas-index", idx)
        a = J("country-ee.json")
        assert a["day"] == days and all(len(a[c]) == len(days) for c in S.COLUMNS)
        for k in (days.index("2026-01-20"), days.index("2026-01-21")):
            assert a["coverage"][k] == "no_data" and a["aircraft_cells"][k] is None and a["median30_days"][k] is None
        assert a["severe_share_pct"][-1] == 40 and a["severe_share_median30_pct"][-1] == 5 and a["median30_days"][-1] == 28    # two of the 30 have no data
        assert a["severe_share_median30_pct"][5] is None and a["median30_days"][5] == 5 and a["severe_share_median30_pct"][7] == 5
        assert a["anomaly_severe_region_hours"][:6] == [None] * 5 + [0]
        ly = J("country-ly.json")
        assert set(ly["coverage"]) == {"not_covered", "no_data"} and set(ly["aircraft_cells"]) == {None}
        ch = J("changes.json")
        c = ch["areas"]["country-ee"]
        assert ch["last7"] == ["2026-02-08", "2026-02-14"] and ch["prior30"] == ["2026-01-09", "2026-02-07"]
        s = c["measures"]["severe_share_pct"]
        assert c["comparable"] and s["last7"] == 40 and s["days7"] == 7 and s["days30"] == 28 and s["change"] == round(40 - s["prior30"], 2)
        assert "8 Feb to 14 Feb 2026" in c["text"] and c["coverage_days"]["prior30"]["no_data"] == 2
        assert not ch["areas"].get("country-ly", {}).get("comparable")
        t = pq.read_table(os.path.join(site, "data", "areas", "area-days.parquet")).to_pylist()
        assert len(t) == 4 * len(days)
        row = next(r for r in t if r["area"] == "country-ee" and str(r["day"]) == "2026-02-14")
        for col in S.COLUMNS:
            assert row[col] == a[col][-1] or abs(row[col] - a[col][-1]) < 0.01, col
        assert row["anomaly_severe_by_hour"] == [0] * 24
        assert next(r for r in t if r["area"] == "country-ly")["anomaly_severe_by_hour"] is None
        # a second run reads no day again and writes the same bytes; a changed file is read again
        before = open(os.path.join(site, "data", "areas", "country-ee.json"), "rb").read()
        read, real = [], S.day_counts
        S.day_counts = lambda ar, f, day: read.append(day) or real(ar, f, day)
        try:
            small_run(d, site, cache)
            assert read == [] and open(os.path.join(site, "data", "areas", "country-ee.json"), "rb").read() == before
            write_day(d, "2026-02-14", [(c, 30, 0) for c in ee])
            _, J = small_run(d, site, cache)
            assert read == ["2026-02-14"] and J("country-ee.json")["severe_share_pct"][-1] == 0
        finally:
            S.day_counts = real
        # the script for your own area gives the same columns for the same cells
        own = S.own_area(ids=["country-ee"])
        ds, cols, hrs = S.get(own, "2026-02-10", "2026-02-14", d, fetch=False)
        a = J("country-ee.json")
        assert ds == days[-5:] and all(cols[c] == a[c][-5:] for c in S.COLUMNS)
        f = io.StringIO()
        S.write_csv(f, ds, cols, hrs)
        rows = list(csv.DictReader(io.StringIO(f.getvalue())))
        assert len(rows) == 5 and rows[0]["severe_share_pct"] == "40.0" and rows[-1]["coverage"] == "covered"
    finally:
        S.FIRST_DAY = first
        for x in (d, site, cache):
            shutil.rmtree(x)


def test_change_text_names_lost_positions():
    """Where many aircraft send no position the sentence says so, because the severe share leaves them out."""
    days = S.calendar("2026-01-01", "2026-02-06")
    cols = {c: [None] * 37 for c in S.COLUMNS}
    cols.update(coverage=["covered"] * 37, aircraft_cells=[100] * 37, severe_aircraft_cells=[10] * 37, severe_share_pct=[10.0] * 37,
                loss_heard=[200] * 37, loss_no_position=[100] * 37, no_position_share_pct=[50.0] * 37)
    t = S.change_text(S.change(cols, 37), days)
    assert "At least 50% of aircraft-cells" in t and "reads low" in t and "31 Jan to 6 Feb 2026" in t, t
    cols.update(loss_no_position=[2] * 37, no_position_share_pct=[1.0] * 37)
    assert "no GNSS position" not in S.change_text(S.change(cols, 37), days)


def test_slugs_and_box_text():
    assert S.slug("Cyprus\u2013Levant") == "cyprus-levant" and S.slug("M'Clure Strait") == "mclure-strait"
    assert S.parse_box("50,160,72,-140") == BERING_BOX and S.parse_box(" -10,20,5,30") == (-10, 20, 5, 30)
    for bad in ("1,2,3", "72,160,50,-140", "0,0,10,400"):
        try:
            S.parse_box(bad)
        except S.argparse.ArgumentTypeError:
            continue
        raise AssertionError(bad)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
