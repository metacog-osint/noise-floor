"""Tests for tools/pico_check.py (run as a plain script)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import pico_check as P   # noqa: E402


def fr(t, lat, lon, alt, mod="WSPR"):
    return (t, lat, lon, alt, mod)


def test_cold_start_false_point():
    # evening float over Libya, then at sunrise a frozen low point far away, then float again on the real track
    f = [fr("2026-12-07T13:54:00", 32.19, 19.54, 12160), fr("2026-12-08T05:04:00", 35.40, 51.13, 200),
         fr("2026-12-08T05:24:00", 35.40, 51.13, 180), fr("2026-12-08T06:14:00", 35.81, 56.21, 11940)]
    eps = P.episodes(f)
    assert len(eps) == 1
    e = eps[0]
    assert e["frames"] == 2 and e["kind"] == "repeated" and e["cold_start"]
    assert e["false_at"] == [35.4, 51.13] and e["next_float"]["km"] > 400


def test_single_frame_mid_flight():
    f = [fr("2026-12-13T02:40:00", 43.146, 140.542, 13480, "APRS"), fr("2026-12-13T02:50:00", 54.104, 38.208, 1060, "APRS"),
         fr("2026-12-13T03:00:00", 43.104, 141.292, 13300, "APRS")]
    assert P.episodes(f) == []          # 6,900 km from the balloon: a relay or decoding error, dropped
    f[1] = fr("2026-12-13T02:50:00", 42.9, 145.0, 1060, "APRS")   # 360 km away: a single false frame
    e = P.episodes(f)[0]
    assert e["kind"] == "single" and not e["cold_start"]


def test_not_false():
    # launch: no float frame before; landing: no float frame after
    assert P.episodes([fr("2026-12-01T08:00:00", 50.0, 5.0, 500), fr("2026-12-01T10:00:00", 50.1, 5.5, 12000)]) == []
    assert P.episodes([fr("2026-12-01T08:00:00", 50.0, 5.0, 12000), fr("2026-12-01T10:00:00", 50.1, 5.5, 300)]) == []
    # a low frame within 50 km of a neighbour (a default or rounded position next to the real one)
    assert P.episodes([fr("2026-12-11T12:20:00", 49.97, -124.98, 12000), fr("2026-12-11T12:24:00", 50.0, -125.0, 967),
                       fr("2026-12-11T12:44:00", 49.97, -124.98, 12000)]) == []
    # the float frame after is more than 3 h later: a real descent can't be ruled out
    assert P.episodes([fr("2026-12-01T08:00:00", 30.0, 60.0, 12000), fr("2026-12-01T09:00:00", 31.0, 70.0, 500),
                       fr("2026-12-01T13:00:00", 30.0, 62.0, 12000)]) == []
    # the float frame before is more than 24 h earlier
    assert P.episodes([fr("2026-11-29T08:00:00", 30.0, 60.0, 12000), fr("2026-12-01T09:00:00", 31.0, 70.0, 500),
                       fr("2026-12-01T10:00:00", 30.0, 62.0, 12000)]) == []


def test_two_episodes():
    f = [fr("2026-11-29T08:40:00", 31.146, 69.541, 14300), fr("2026-11-29T08:50:00", 30.562, 74.125, 840),
         fr("2026-11-29T09:00:00", 30.604, 74.125, 840), fr("2026-11-29T09:40:00", 31.188, 70.625, 14300),
         fr("2026-11-29T10:00:00", 25.0, 60.0, 900), fr("2026-11-29T10:10:00", 31.229, 71.125, 14300)]
    eps = P.episodes(f)
    assert [e["frames"] for e in eps] == [2, 1]
    assert eps[0]["kind"] == "repeated" and eps[1]["kind"] == "single"


def test_match():
    ep = {"first": "2026-11-29T08:50:00Z", "false_at": [30.583, 74.125]}
    cl = {"2026-11-29": [{"lat": 30.605, "lon": 74.1133, "r90_km": 2.47, "aircraft": 2, "first": "2026-11-29T09:52:00Z"},
                         {"lat": 30.9, "lon": 74.5, "r90_km": 1.0}],
          "2026-11-28": [{"lat": 30.5915, "lon": 74.1331, "r90_km": 0.13}]}
    m = P.match(ep, cl)
    assert m["day"] == "2026-11-29" and m["minutes_before_first_aircraft"] == 62 and m["km"] < 3
    assert P.match({"first": "2026-11-29T08:50:00Z", "false_at": [35.0, 51.0]}, cl) is None
    # only the day before has a cluster nearby: matched, no lead time
    m = P.match(ep, {"2026-11-28": cl["2026-11-28"]})
    assert m["day"] == "2026-11-28" and m["minutes_before_first_aircraft"] is None


def test_frames_dedupe():
    tv = {"a": {"datetime": "2026-12-01T10:00:00.000000Z", "lat": 1, "lon": 2, "alt": 3, "modulation": "APRS"},
          "b": {"datetime": "2026-12-01T10:00:00.000000Z", "lat": 1, "lon": 2, "alt": 3},
          "c": {"datetime": "2026-12-01T09:00:00.000000Z", "lat": 1, "lon": None}}
    assert P.frames(tv) == [("2026-12-01T10:00:00", 1.0, 2.0, 3.0, "APRS")]


def test_artefacts_dropped():
    base = [fr("2026-12-01T16:00:00", 32.0, 20.0, 12000), None, fr("2026-12-02T06:10:00", 32.1, 20.4, 12000)]
    for lat, lon in ((0.0, 0.0), (-12.0, -77.0)):     # no fix; a second transmitter 12,000 km away
        base[1] = fr("2026-12-02T06:00:00", lat, lon, 900)
        assert P.episodes(base) == []
    base[1] = fr("2026-12-02T06:00:00", 35.69, 51.29, 150)    # 3,000 km is the limit; ~2,900 km stays
    assert len(P.episodes(base)) == 1


def test_track_unwraps_payload():
    import tempfile, json
    d = tempfile.mkdtemp()
    rec = {"datetime": "2026-12-01T10:00:00.000000Z", "lat": 1, "lon": 2, "alt": 3}
    json.dump({"X1": {"2026-12-01T10:00:00.000000Z": rec}}, open(os.path.join(d, "track-1-2026-12-04T00.json"), "w"))
    tv = P.track(d, "X1", "2026-12-04T00:00:00Z", 1)
    assert P.frames(tv) == [("2026-12-01T10:00:00", 1.0, 2.0, 3.0, None)]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
