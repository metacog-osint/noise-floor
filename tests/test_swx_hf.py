"""HF radio as modelled (NOAA D-RAP) and as observed (WSPR fixed pairs): tools/swx_hf.py.
The D-RAP fixture is NOAA's own text grid of 11 Dec 2026; the WSPR answers here are made up in wspr.live's JSONCompact
shape, with no station in them. Run as a plain script: python tests/test_swx_hf.py"""
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import swx_hf as H  # noqa: E402

UTC = timezone.utc
DRAP = open(os.path.join(ROOT, "tests", "fixtures", "swx_hf", "drap.txt"), encoding="ascii").read()
NOW = datetime(2026, 12, 11, 4, 5, tzinfo=UTC)


def arr(first, rest):
    return [first] + [rest] * H.BASE_DAYS


def answer(rows):
    return json.dumps({"meta": [], "data": rows}).encode()


def test_regions():
    for name, lat, lon, want in (("Tel Aviv", 32.1, 34.8, "me"), ("Madeira", 32.7, -16.9, "af"), ("Maui", 20.8, -156.3, "oc"),
                                 ("New York", 40.7, -74.0, "na"), ("Helsinki", 60.2, 24.9, "eu"), ("Tokyo", 35.7, 139.7, "ea"),
                                 ("Novosibirsk", 55.0, 82.9, "as_n"), ("Buenos Aires", -34.6, -58.4, "sa"),
                                 ("Perth", -31.9, 115.9, "oc"), ("Colombo", 6.9, 79.9, "me"), ("South Pole", -90, 0, None)):
        assert H.region_of(lat, lon) == want, (name, H.region_of(lat, lon))
    sql = H._region_sql("la", "lo")
    assert sql.startswith("multiIf(") and sql.endswith(", '')") and all(f"'{r[0]}'" in sql for r in H.REGIONS)


def test_drap():
    g = H.parse_drap(DRAP)
    assert len(g["cells"]) == 90 * 90 and g["valid"] == datetime(2026, 12, 11, 3, 53, tzinfo=UTC)
    assert g["messages"]["xray"] == "Normal X-ray Background" and g["messages"]["proton_warning"] is None
    b = H.drap_block(DRAP, g["valid"] + timedelta(minutes=5))
    assert b["kind"] == "model" and b["label"].startswith("Modelled:") and "not a measurement" in b["label"]
    assert not b["stale"] and b["source"] == "swpc-drap"
    assert [r["region"] for r in b["regions"]] == [r[0] for r in H.REGIONS]
    assert [r["region"] for r in b["polar"]] == ["polar_n", "polar_s"]
    top = max(c[2] for c in g["cells"])
    assert b["global_max_mhz"] == top and max(r["mhz_max"] for r in b["regions"] + b["polar"]) <= top
    for r in b["regions"] + b["polar"]:
        assert r["mhz_median"] <= r["mhz_max"] and r["cells"] > 0
        assert r["bands_at_or_below"] == [n for _, n, f in H.BANDS if f <= r["mhz_max"]]
    assert H.drap_block(DRAP, g["valid"] + timedelta(hours=2))["stale"]           # an old grid is never shown as current
    try:
        H.parse_drap("# Product Valid At : 2026-12-11 03:53 UTC\n")
        raise AssertionError("an empty grid must raise")
    except ValueError:
        pass


def test_wspr_sql():
    sql = H.wspr_sql(datetime(2026, 12, 11, 2, tzinfo=UTC))
    assert sql.count("SELECT") == 3, "wspr.live allows two levels of subquery"
    assert sql.count("time >= toDateTime(") == 2 * H.BASE_DAYS + 1 and "band IN (1, 3, 5, 7, 10, 14, 18, 21, 24, 28)" in sql
    outer = sql[:sql.index("FROM (")]
    assert not re.search(r"sign|loc|lat|lon", outer), "the answer carries counts by band and region pair only"
    assert sql.rstrip().endswith("FORMAT JSONCompact") and f"HAVING usual[1] >= {H.MIN_PAIRS}" in sql
    assert H.wspr_hour(datetime(2026, 12, 11, 4, 5, tzinfo=UTC)) == datetime(2026, 12, 11, 2, tzinfo=UTC)   # 03:00 hour not settled yet
    assert H.wspr_hour(datetime(2026, 12, 11, 4, 12, tzinfo=UTC)) == datetime(2026, 12, 11, 3, tzinfo=UTC)


def test_wspr_rows():
    past_heard = [80, 82, 78, 85, 90, 75, 81, 83, 79, 84, 86, 77, 80, 82]
    data = [
        [7, "eu", "na", arr(100, 100), [55] + past_heard, arr(30, 10), arr(200, 400), arr(400.0, 400.0)],     # below
        [14, "eu", "eu", arr(100, 100), [76] + past_heard, arr(10, 10), arr(390, 400), arr(400.0, 400.0)],    # inside the range
        [14, "na", "na", arr(100, 100), [73] + past_heard, arr(10, 10), arr(390, 400), arr(400.0, 400.0)],    # under all, but not by 10 points
        [21, "na", "eu", arr(19, 100), arr(5, 80), arr(1, 1), arr(10, 10), arr(20.0, 20.0)],                 # too few pairs now
        [28, "oc", "ea", arr(40, 5), arr(30, 4), arr(1, 1), arr(10, 10), arr(20.0, 20.0)],                   # no usual range yet
    ]
    rows = H.wspr_rows({"data": data})
    assert [(r["band"], r["from"], r["to"]) for r in rows] == [("40 m", "eu", "na"), ("20 m", "eu", "eu"), ("20 m", "na", "na"), ("10 m", "oc", "ea")]
    a, b, c, d = rows
    assert a["reading"] == "below its usual range" and a["share_heard"] == 0.55 and a["usual_share"] == 0.815
    assert (a["usual_low"], a["usual_high"]) == (0.75, 0.9) and a["spot_ratio"] == 0.5 and a["usual_spot_ratio"] == 1.0
    assert a["pairs_usual"] == 100 and a["pairs_heard"] == 55 and a["pairs_closed"] == 30 and a["pairs_end_silent"] == 15
    assert b["reading"] == "within its usual range" and c["reading"] == "within its usual range"
    assert d["reading"] == "no usual range yet" and d["usual_share"] is None and d["usual_days"] == 0
    allowed = {"band", "mhz", "from", "to", "pairs_usual", "pairs_heard", "pairs_closed", "pairs_end_silent", "share_heard", "spot_ratio",
               "usual_share", "usual_low", "usual_high", "usual_spot_ratio", "usual_days", "reading"}
    assert all(set(r) == allowed for r in rows), "published rows are counts by band and region pair only"


def test_block_and_failures():
    ok = answer([[7, "eu", "na", arr(100, 100), arr(80, 80), arr(10, 10), arr(400, 400), arr(400.0, 400.0)]])

    def getter(url, timeout=20):
        return DRAP.encode() if url == H.DRAP_URL else ok
    hf, src = H.block(NOW, getter)
    assert set(hf) == {"note", "modelled", "observed"} and set(hf["modelled"]) == {"drap"} and set(hf["observed"]) == {"wspr"}
    w = hf["observed"]["wspr"]
    assert w["kind"] == "measurement" and w["label"].startswith("Observed:") and w["rule_version"] == "hf-wspr-1"
    assert w["hour"] == "2026-12-11T02:00:00Z" and w["hour_end"] == "2026-12-11T03:00:00Z" and len(w["rows"]) == 1 and w["rows_below"] == 0
    assert [s["id"] for s in src] == ["swpc-drap", "wspr-live"] and [s["kind"] for s in src] == ["model", "measurement"]
    assert not any(s["stale"] for s in src)
    text = json.dumps(hf)
    assert "tx_sign" not in text and "rx_loc" not in text

    def broken(url, timeout=20):
        raise OSError("no route")
    hf, src = H.block(NOW, broken)                       # every part failed: nothing carried, both sources stale, no exception
    assert hf["modelled"] == {} and hf["observed"] == {} and all(s["stale"] and s["error"] for s in src)

    def half(url, timeout=20):
        if url == H.DRAP_URL:
            return DRAP.encode()
        return answer([])
    hf, src = H.block(NOW, half)                         # an empty answer is a failed read, not "nothing heard"
    assert "drap" in hf["modelled"] and hf["observed"] == {} and src[1]["stale"] and not src[0]["stale"]


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
    print("test_swx_hf: all passed")
