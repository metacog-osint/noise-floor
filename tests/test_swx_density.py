"""The modelled density at 400 km in the space weather file (tools/swx_density.py): the netCDF classic reader, the
area-weighted global mean, which run is read, the keeping of every run and the block in the file. One fixture is a
file of NOAA's own (tests/fixtures/swx_density/README.md); the rest are built here. No network.
Run as a plain script: python tests/test_swx_density.py"""
import json
import math
import os
import re
import struct
import sys
import tempfile
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import swx_density as W  # noqa: E402
import swx_drag as D  # noqa: E402
import fetch_release_files as F  # noqa: E402

UTC = timezone.utc
FIX = os.path.join(ROOT, "tests", "fixtures", "swx_density", "wfs.t00z.wam05.20261229_120000.nc")
NOW = datetime(2026, 12, 29, 9, 10, tzinfo=UTC)
LATS = [-90.0 + 5 * j for j in range(37)]
LONS = [0.0, 90.0, 180.0, 270.0]


def nc(init, valid, rows, units="kg m-3", wide=True):
    """A small netCDF classic file shaped like a wam05 file: lat, lon and den400 (one value per latitude row)."""
    def name(s):
        b = s.encode()
        return struct.pack(">I", len(b)) + b + b"\0" * (-len(b) % 4)

    def text(k, v):
        b = v.encode()
        return name(k) + struct.pack(">II", 2, len(b)) + b + b"\0" * (-len(b) % 4)

    def fill():
        return name("_FillValue") + struct.pack(">IIf", 5, 1, -99999.0)
    head = b"CDF" + (b"\x02" if wide else b"\x01") + struct.pack(">I", 0)
    head += struct.pack(">II", 10, 2) + name("x01") + struct.pack(">I", len(LONS)) + name("x02") + struct.pack(">I", len(LATS))
    head += struct.pack(">II", 12, 2) + text("init_date", init.strftime("%Y%m%d_%H%M%S")) + text("fcst_date", valid.strftime("%Y%m%d_%H%M%S"))
    data = [struct.pack(f">{len(LONS)}f", *LONS), struct.pack(f">{len(LATS)}f", *LATS),
            b"".join(struct.pack(f">{len(LONS)}f", *([r] * len(LONS))) for r in rows)]
    specs = [("lon", [0], struct.pack(">II", 12, 1) + fill()), ("lat", [1], struct.pack(">II", 12, 1) + fill()),
             ("den400", [1, 0], struct.pack(">II", 12, 2) + fill() + text("units", units))]
    off = 8 if wide else 4
    size = len(head) + 8 + sum(len(name(k)) + 4 + 4 * len(d) + len(a) + 8 + off for k, d, a in specs)
    out, begin = head + struct.pack(">II", 11, 3), size
    for (k, d, a), blob in zip(specs, data):
        out += name(k) + struct.pack(f">I{len(d)}I", len(d), *d) + a + struct.pack(">II", 5, len(blob))
        out += struct.pack(">Q" if wide else ">I", begin)
        begin += len(blob)
    assert len(out) == size
    return out + b"".join(data)


def rows_for(value, double_at=None):
    """One value per latitude row; the pole rows carry the fill value. double_at: a latitude whose row holds twice it."""
    return [-99999.0 if abs(la) == 90 else value * (2 if la == double_at else 1) for la in LATS]


def server(posted, value=lambda cycle, valid: 2e-12, calls=None):
    """NOMADS as a getter: only the cycles in `posted` are there; a cycle posted up to an hour is cut off after it."""
    def g(url, headers=None, timeout=12):
        m = re.search(r"/wfs\.(\d{8})/(\d\d)/wfs\.t\d\dz\.wam05\.(\d{8}_\d{6})\.nc$", url)
        assert m, url
        cycle = datetime.strptime(m[1] + m[2], "%Y%m%d%H").replace(tzinfo=UTC)
        valid = W.stamp(m[3])
        if calls is not None:
            calls.append((cycle, valid))
        if cycle not in posted or valid > cycle + timedelta(hours=posted[cycle]):
            raise RuntimeError("HTTP Error 404: Not Found")
        return nc(cycle, valid, rows_for(value(cycle, valid))), 200
    return g


def test_reader_and_mean():
    b = open(FIX, "rb").read()
    h = W.nc3_header(b)
    assert h["atts"]["init_date"] == "20261229_000000" and h["atts"]["run_type"] == "wfs"
    assert h["vars"]["den400"]["shape"] == [91, 90] and h["vars"]["den400"]["atts"]["units"] == "kg m-3"
    got = W.global_mean(b)
    assert got["cycle"] == "2026-12-29T00:00:00Z" and got["time"] == "2026-12-29T12:00:00Z"
    # the same mean by hand: every cell that is not the fill value, weighted by the cosine of its latitude
    lat, den = W.nc3_values(b, h["vars"]["lat"]), W.nc3_values(b, h["vars"]["den400"])
    assert lat[0] == -90.0 and lat[-1] == 90.0 and all(x == -99999.0 for x in den[:90] + den[-90:]), "the pole rows are fill"
    num = sum(math.cos(math.radians(lat[j])) * x for j in range(91) for x in den[j * 90:(j + 1) * 90] if x > 0)
    want = num / (90 * sum(math.cos(math.radians(la)) for la in lat[1:-1]))
    assert abs(got["mean_kg_m3"] / want - 1) < 1e-3 and 1.6e-12 < got["mean_kg_m3"] < 1.8e-12, got
    assert got["min_kg_m3"] < got["mean_kg_m3"] < got["max_kg_m3"] and len(repr(got["mean_kg_m3"])) <= 10, "four figures"

    # area weighting: twice the density on the equator row counts for more than the same on a row near a pole
    t = datetime(2026, 12, 29, tzinfo=UTC)
    even = W.global_mean(nc(t, t, rows_for(2e-12)))
    assert even["mean_kg_m3"] == 2e-12 and even["min_kg_m3"] == even["max_kg_m3"] == 2e-12
    eq = W.global_mean(nc(t, t, rows_for(2e-12, double_at=0.0)))
    hi = W.global_mean(nc(t, t, rows_for(2e-12, double_at=85.0)))
    wsum = sum(math.cos(math.radians(la)) for la in LATS[1:-1])
    assert abs(eq["mean_kg_m3"] - 2e-12 * (1 + 1 / wsum)) < 2e-15 and eq["mean_kg_m3"] > hi["mean_kg_m3"] > 2e-12
    assert eq["max_kg_m3"] == 4e-12 and eq["min_kg_m3"] == 2e-12
    assert W.global_mean(nc(t, t, rows_for(2e-12), wide=False))["mean_kg_m3"] == 2e-12, "the older 32-bit offsets read too"

    for bad, why in ((b"\x89HDF\r\n\x1a\n" + b"\0" * 64, "not a netCDF classic"), (b[:300], "cut short"), (b[:20000], "cut short"),
                     (nc(t, t, rows_for(2e-12), units="g cm-3"), "units"), (nc(t, t, [-99999.0] * len(LATS)), "cells carry a value"),
                     (nc(t, t, rows_for(2e-3)), "plausible")):
        try:
            W.global_mean(bad)
        except ValueError as e:
            assert why in str(e), (why, e)
        else:
            raise AssertionError(f"read a file that should be refused ({why})")


def test_cycles_and_keeping():
    c00, c18, c12 = (datetime(2026, 12, 29, 0, tzinfo=UTC), datetime(2026, 12, 28, 18, tzinfo=UTC), datetime(2026, 12, 28, 12, tzinfo=UTC))
    c06y = datetime(2026, 12, 28, 6, tzinfo=UTC)
    value = lambda cycle, valid: 2e-12 * (1.10 if valid >= datetime(2026, 12, 29, tzinfo=UTC) else 1.0)  # noqa: E731
    with tempfile.TemporaryDirectory() as rel:
        # 09:10 UTC: the 06 UTC run is not posted, the 00 UTC run is posted to hour 20 only, the 18 UTC run is whole
        calls = []
        col = W.collect(rel, NOW, getter=server({c00: 20, c18: 48, c06y: 48}, value, calls))
        assert col["newest"] == "2026-12-28T18:00:00Z" and col["error"] is None
        assert [c for c, v in calls[:3]] == [datetime(2026, 12, 29, 6, tzinfo=UTC), c00, c18], "newest first"
        assert calls[1][1] == c00 + timedelta(hours=48), "one request shows a run is still being posted"
        assert sorted(os.listdir(rel)) == ["2026-12-28T0600Z.wam-ipe-den400.json", "2026-12-28T1800Z.wam-ipe-den400.json"]
        assert all(F.FILES.match(n) for n in os.listdir(rel)), "the deploy's release cache fetches the kept runs"
        rec = json.load(open(os.path.join(rel, "2026-12-28T1800Z.wam-ipe-den400.json")))
        assert len(rec["hours"]) == 49 and rec["hours"][0]["time"] == "2026-12-28T18:00:00Z" and rec["hours"][-1]["time"] == "2026-12-30T18:00:00Z"
        assert rec["kind"] == "model forecast" and "not a measurement" in rec["label"] and rec["unit"] == "kg/m3" and rec["credit"]

        blk, stale = W.block(col, NOW)
        assert stale is False and blk["kind"] == "model forecast" and blk["cycle"] == "2026-12-28T18:00:00Z"
        assert blk["now"] == {"time": "2026-12-29T09:00:00Z", "mean_kg_m3": 2.2e-12, "min_kg_m3": 2.2e-12, "max_kg_m3": 2.2e-12, "lead_h": 15}
        assert blk["day_earlier"]["time"] == "2026-12-28T09:00:00Z" and blk["day_earlier"]["cycle"] == "2026-12-28T06:00:00Z"
        assert blk["change_24h_pct"] == 10.0 and len(blk["hours"]) == 49
        assert blk["file"].endswith("/swx-data-2026-12/2026-12-28T1800Z.wam-ipe-den400.json")

        # the next run: nothing new is posted, so two requests (06 and 00 UTC) and nothing read twice
        calls = []
        col = W.collect(rel, NOW + timedelta(hours=1), getter=server({c00: 20, c18: 48, c06y: 48}, value, calls))
        assert len(calls) == 2 and col["newest"] == "2026-12-28T18:00:00Z" and len(os.listdir(rel)) == 2
        # once the 00 UTC run is whole it is read, kept and shown; the kept 18 UTC run is never rewritten
        before = open(os.path.join(rel, "2026-12-28T1800Z.wam-ipe-den400.json"), "rb").read()
        col = W.collect(rel, NOW + timedelta(hours=2), getter=server({c00: 48, c18: 48, c12: 48}, lambda c, v: 3e-12))
        assert col["newest"] == "2026-12-29T00:00:00Z" and len(os.listdir(rel)) == 3
        assert open(os.path.join(rel, "2026-12-28T1800Z.wam-ipe-den400.json"), "rb").read() == before
        assert [r["cycle"] for r in W.day_runs(col["kept"], "2026-12-28")] == ["2026-12-28T06:00:00Z", "2026-12-28T18:00:00Z"]
        run = W.day_runs(col["kept"], "2026-12-29")[0]
        assert run["at_cycle_kg_m3"] == run["plus_24h_kg_m3"] == run["plus_48h_kg_m3"] == 3e-12 and run["hours"] == 49

        # no run for a long time: no current reading, and the reason is passed on
        late = NOW + timedelta(days=3)
        col = W.collect(rel, late, getter=server({}))
        assert W.block(col, late) == (None, True) and "404" in col["error"]
    with tempfile.TemporaryDirectory() as rel:
        col = W.collect(rel, NOW, getter=server({}))
        assert col["newest"] is None and col["error"] and W.block(col, NOW) == (None, True) and os.listdir(rel) == []
    assert W.block(None, NOW) == (None, True)


def test_wrong_file_and_failed_upload():
    c18 = datetime(2026, 12, 28, 18, tzinfo=UTC)
    with tempfile.TemporaryDirectory() as rel:
        def other_time(url, headers=None, timeout=12):       # every address answers with the same hour's file
            return nc(c18, c18, rows_for(2e-12)), 200
        col = W.collect(rel, NOW, getter=other_time)
        assert col["newest"] is None and "another time" in col["error"] and os.listdir(rel) == []

        def run(cmd, **kw):
            if cmd[2] == "upload":
                raise RuntimeError("no token")
            return type("R", (), {"returncode": 0})()
        col = W.collect(rel, NOW, upload=True, getter=server({c18: 48}), run=run)
        assert col["newest"] is None and os.listdir(rel) == [], "not kept locally, so the next run reads and uploads it again"


def test_in_the_drag_block():
    c18, c06y = datetime(2026, 12, 28, 18, tzinfo=UTC), datetime(2026, 12, 28, 6, tzinfo=UTC)
    wam = server({c18: 48, c06y: 48})

    def getter(url, headers=None, timeout=12):
        if "nomads.ncep.noaa.gov" in url:
            return wam(url, headers, timeout)
        raise RuntimeError("down")
    with tempfile.TemporaryDirectory() as rel, tempfile.TemporaryDirectory() as site:
        col = D.collect(rel, NOW, None, getter=getter)
        cur = D.attach({"sources": []}, col)
        g = cur["drag"]
        assert g["f107"] is None and g["stale"]["wam-ipe-density"] is False and g["stale"]["drao-f107"] is True
        m = g["density_model"]
        assert m["kind"] == "model forecast" and "not a measurement" in m["label"] and m["now"]["mean_kg_m3"] == 2e-12
        assert m["change_24h_pct"] == 0.0 and "model" in m["note"]
        assert "kg/m3" not in json.dumps(g["density"]) and g["density"]["state"] == "linked only", "measured and modelled stay apart"
        src = [s for s in cur["sources"] if s["id"] == "wam-ipe-density"][0]
        assert src["stale"] is False and src["error"] is None and "public domain" in src["licence"] and "NOAA" in src["credit"]
        os.makedirs(os.path.join(site, "days"))
        json.dump({"day": "2026-12-28"}, open(os.path.join(site, "days", "2026-12-28.json"), "w"))
        assert D.patch_days(site, ["2026-12-28"], col) == 1
        d = json.load(open(os.path.join(site, "days", "2026-12-28.json")))["drag"]
        assert d["sources"] == ["wam-ipe-density"] and d["density_model"]["kind"] == "model forecast"
        assert [r["cycle"] for r in d["density_model"]["runs"]] == ["2026-12-28T06:00:00Z", "2026-12-28T18:00:00Z"]


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
