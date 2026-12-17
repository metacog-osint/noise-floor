"""Offline tests for tools/ais_off.py: naming, counting, no identities, and a wrong or incomplete file refused."""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import ais_off  # noqa: E402


def gap(i, off, on, end, kind="cargo"):
    return {"id": f"secret{i}", "start": "2026-12-01T00:00:00Z", "end": end, "hours": 20.0, "km": 300.0,
            "implied_kn": 8.1, "off": {"lat": off[0], "lon": off[1]}, "on": {"lat": on[0], "lon": on[1]},
            "shore_km": 200.0, "type": kind, "flag": "PAN"}


def doc():
    return {"kind": "wake-gfw-gaps/1", "source": "Global Fishing Watch API v3", "url": "https://globalfishingwatch.org/",
            "attribution": "Powered by Global Fishing Watch (https://globalfishingwatch.org)", "licence": "CC BY-NC 4.0",
            "read_at": "2026-12-17T20:00:00Z", "window": {"days": 30, "newest_event_end": "2026-12-13T00:00:00Z"},
            "gaps": [gap(1, (15.123, 65.456), (14, 60), "2026-12-12T00:00:00Z"),
                     gap(2, (16, 64), (14, 60), "2026-12-13T00:00:00Z", "fishing"),
                     gap(3, (56.5, -175.0), (56, 179.0), "2026-12-11T00:00:00Z")]}


def test_build():
    d = ais_off.build(doc())
    assert d["total"] == 3 and d["fishing"] == 1
    assert d["areas"][0] == {"name": "the Arabian Sea", "events": 2, "fishing": 1,
                             "last_end": "2026-12-13T00:00:00Z"}, d["areas"]
    assert [e["t1"][8:10] for e in d["events"]] == ["13", "12", "11"]
    assert d["events"][1]["off"] == [15.1, 65.5]
    assert d["attribution"].startswith("Powered by Global Fishing Watch") and "CC BY-NC" in d["licence"]


def test_no_identities():
    text = json.dumps(ais_off.build(doc()))
    assert "secret" not in text and "PAN" not in text


def test_refuses():
    for change in ({"kind": "other/1"}, {"attribution": ""}):
        try:
            ais_off.build({**doc(), **change})
        except ValueError:
            continue
        raise AssertionError(change)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
    print("ok")
