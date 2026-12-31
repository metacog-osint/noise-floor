"""Offline tests for tools/hel_episodes.py. Every episode here is invented. No network.
Run as a plain script: python tests/test_hel_episodes.py"""
import csv
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import hel_episodes as H  # noqa: E402

CSV = """station,doy,start,end,duration_min,depth_min_db,depth_median_db
gps1,1,00:00,00:20,20.0,-8.70,-4.40
gps2,1,00:10,00:30,20.0,-6.00,-4.00
gps1,136,12:00,12:30,30.0,-12.00,-6.00
gps2,365,23:50,00:15,25.0,-5.50,-3.90
"""


def test_records():
    R = H.records(H.parse(csv.DictReader(io.StringIO(CSV))))
    assert [r["time"] for r in R] == ["2024-12-31T23:59:42Z", "2025-01-01T00:09:42Z", "2025-05-16T11:59:42Z",
                                      "2025-12-31T23:49:42Z"], "GPS time is 18 s ahead of UTC"
    assert R[3]["end"] == "2026-01-01T00:14:42Z", "an episode can run past midnight"
    assert [r["devices"] for r in R] == [2, 2, 1, 1], "two receivers agree only when their episodes overlap"
    assert {r["state"] for r in R} == {"candidate"} and R[2]["value"] == -12.0
    assert R[0]["cell"] == H.h3.latlng_to_cell(54.6034, 18.8136, 4) and "CC BY 4.0" in R[0]["licence"]
    assert set(R[0]) >= {"source", "cell", "place", "time", "measure", "value", "normal", "devices", "state", "reason",
                         "rule", "licence"}


def test_bad_rows_are_refused():
    for bad in ("station,doy,start,end,duration_min,depth_min_db,depth_median_db\ngps1,x,00:00,00:20,20,-8,-4\n",
                "station,doy,start,end\ngps1,1,00:00,00:20\n"):
        try:
            H.parse(csv.DictReader(io.StringIO(bad)))
            raise AssertionError("an unreadable row must not be skipped silently")
        except (ValueError, KeyError):
            pass


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
            print("ok", name)
