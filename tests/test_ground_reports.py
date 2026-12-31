"""Tests for tools/ground_reports.py and registry/events/ground_reports.json. No network.
Run as a plain script: python tests/test_ground_reports.py"""
import copy
import glob
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import ground_reports as G  # noqa: E402

REPORTS = G.load()


def test_file_is_sound():
    assert G.problems(REPORTS) == [] and len(REPORTS) >= 8
    assert [r["id"] for r in REPORTS] == sorted(r["id"] for r in REPORTS)


def test_faults_are_found():
    def broken(**change):
        r = copy.deepcopy(REPORTS[0])
        r.update(change)
        return G.problems([r])
    assert broken(kind="measurement") and broken(event_to="2031-01-01") and broken(effect="jamming by someone")
    assert broken(sources=[]) and broken(sources=[{"publisher": "x", "url": "http://plain"}]) and broken(point=[200, 0])
    assert broken(countries=["Israel"]) and broken(what="short") and broken(event_from="2030-01-01")
    extra = copy.deepcopy(REPORTS[0])
    extra["grade"] = "major"
    assert G.problems([extra]) and G.problems([REPORTS[0], REPORTS[0]])


def test_records_carry_no_measurement():
    recs = G.records(REPORTS)
    assert len(recs) == len(REPORTS)
    for r in recs:
        assert set(r) == {"source", "cell", "place", "time", "measure", "value", "normal", "devices", "state", "reason",
                          "rule", "licence"}
        assert (r["state"], r["value"], r["normal"], r["devices"], r["rule"]) == ("reported", None, None, None, None)
        assert r["source"].startswith("report:") and r["licence"].startswith("Reported by ") and "https://" in r["licence"]
    by = {r["source"]: r for r in recs}
    assert by["report:2025-06-06-tachographs"]["time"] == "2025-06-06/2025-06-06"
    assert by["report:2025-06-06-tachographs"]["cell"] is None, "a report about several countries has no single area"
    assert by["report:2024-10-11-lebanon-phones"]["cell"] == G.h3.latlng_to_cell(33.89, 35.50, 4)
    assert by["report:2026-10-15-bolt-ukraine"]["time"] == "/2026-10-15", "an unknown first day stays empty"


def test_dates_need_both_ends():
    ids = [d[0] for d in G.test_dates(REPORTS)]
    assert "2025-06-06-tachographs" in ids and "2026-10-15-bolt-ukraine" not in ids


def test_nothing_that_grades_events_reads_the_reports():
    for p in glob.glob(os.path.join(ROOT, "tools", "*.py")) + glob.glob(os.path.join(ROOT, "pipeline", "*.py")):
        if os.path.basename(p) != "ground_reports.py":
            assert "ground_reports" not in open(p, encoding="utf-8").read(), p


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
            print("ok", name)
