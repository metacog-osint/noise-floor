"""tools/otm_cars.py: decoding car messages and reducing a day to cells and hours. Every packet here is made up by
otm_packets.py: no capture is in this repo. Run as a plain script: python tests/test_otm_cars.py"""
import gzip
import os
import sys
import tempfile
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.join(ROOT, "tests", "fixtures"))
import otm_cars as OC  # noqa: E402
import otm_packets as K  # noqa: E402

T0 = datetime(2026, 12, 28, 23, 0, 5, tzinfo=timezone.utc).timestamp()       # a source day starts 23:00 UTC in winter
A, B, C = 0x0200AABBCC01, 0x0200AABBCC02, 0x0200AABBCC03                     # made-up pseudonyms
LAT, LON = 47.0700, 15.4400
WORK = tempfile.TemporaryDirectory()                       # removed when the script ends


def day(packets, name="cam_car.pcap.gz", **kw):
    td = tempfile.mkdtemp(dir=WORK.name)
    path = os.path.join(td, name)
    K.write_capture(path, packets, **kw)
    return path, os.path.join(td, "daily")


def rows_of(packets):
    a, info = OC.decode_file(day(packets)[0])
    return OC.reduce_day(a, "2026-12-29")[:2] + (info,)


def fails(fn, *words):
    try:
        fn()
    except OC.CaptureError as ex:
        assert all(w in str(ex) for w in words), ex
        return
    raise AssertionError("no CaptureError")


def test_fields_come_back_plain_and_secured():
    for security in (None, 0x40, 0x81, 0x82):                 # the three length forms of the security header
        frame = K.cam_frame(A, T0, 54.6872, 25.2797, 3512, security=security)
        mac, gn_tst, gdt, kind, lat, lon, smaj = OC.decode_packet(frame)
        its = round(T0 * 1000) - 1072915200000 + 5000
        assert (mac, gn_tst, gdt, kind, smaj) == (A, its % 2 ** 32, its % 65536, 5, 3512), security
        assert (lat, lon) == (546872000, 252797000), security
    south_west = OC.decode_packet(K.cam_frame(A, T0, -33.5, -70.25, 100))
    assert south_west[4:6] == (-335000000, -702500000)


def test_other_packets_are_skipped_and_counted():
    good = K.cam_frame(A, T0, LAT, LON, 100)
    a, info = OC.decode_file(day([(T0, good), (T0, K.cam_frame(A, T0, LAT, LON, 100, port=2002)),
                                  (T0, b"\x00" * 80), (T0, good[:70])])[0])
    assert len(a) == 1 and info["packets"] == 4 and info["decoded"] == 1
    assert info["skipped"] == {"not the CAM port": 1, "no GeoNetworking header": 1, "short": 1}, info


def test_an_impossible_longitude_drops_one_message_not_the_day():
    rows, counts, info = rows_of([(T0, K.cam_frame(A, T0, LAT, LON, 100)),
                                  (T0, K.cam_frame(B, T0, LAT, 240.0, 100))])      # past a signed 32-bit number
    assert info["decoded"] == 2 and counts["no_position"] == 1 and counts["messages"] == 1, (info, counts)
    assert len(rows) == 1 and rows[0]["pseudonyms"] == 1


def test_damaged_files_are_refused():
    good = [(T0 + i, K.cam_frame(A, T0 + i, LAT, LON, 100)) for i in range(50)]
    path, out = day(good)
    raw = open(path, "rb").read()
    with open(path, "wb") as f:
        f.write(raw[:len(raw) // 2])
    fails(lambda: OC.build(path, "2026-12-29", out), "damaged gzip")
    with gzip.open(path, "wb") as f:                           # whole gzip, capture cut inside a packet
        f.write(gzip.decompress(raw)[:-10])
    fails(lambda: OC.build(path, "2026-12-29", out), "cut short in packet 50")
    fails(lambda: OC.decode_file(day(good, link=1)[0]), "link type 1")
    fails(lambda: OC.build(day([])[0], "2026-12-29", out), "no packets")
    changed = good[:5] + [(T0, b"\x00" * 80)] * 5              # the message format changed
    fails(lambda: OC.build(day(changed)[0], "2026-12-29", out), "only 5 of 10")
    assert not os.path.exists(out), "nothing is written for a refused file"


def test_measures_per_cell_and_hour():
    p = []
    for i in range(6):                                          # always 16 m: never degraded
        p.append((T0 + i, K.cam_frame(A, T0 + i, LAT, LON, 1600)))
    for i, smaj in enumerate((200, 3000, 4094, 4095)):          # 30 m, out of range, unavailable
        p.append((T0 + i, K.cam_frame(B, T0 + i, LAT, LON, smaj)))
    p.append((T0 + 0.3, K.cam_frame(B, T0, LAT, LON, 200)))     # B's first message heard by a second receiver
    p.append((T0 + 3600, K.cam_frame(A, T0 + 3600, LAT, LON, 100)))              # the next hour
    p.append((T0, K.cam_frame(C, T0, None, None, 4095)))                         # no position
    rows, counts, info = rows_of(p)
    assert info["decoded"] == 13 and counts["no_position"] == 1 and len(rows) == 2, (info, counts)
    r = rows[0]
    assert r["hour_utc"] == datetime(2026, 12, 28, 23, tzinfo=timezone.utc)
    want = {"messages": 11, "distinct": 10, "pseudonyms": 2, "with_ellipse": 9, "median_ellipse_m": 16.0, "n_30m": 2,
            "n_out_of_range": 1, "pseudonyms_30m": 1, "snaps": 0}
    assert {k: r[k] for k in want} == want, r
    assert abs(r["share_30m"] - 2 / 9) < 1e-5 and abs(r["share_out_of_range"] - 1 / 9) < 1e-5
    assert rows[1]["messages"] == 1 and rows[1]["median_ellipse_m"] == 1.0
    only_unavailable = rows_of([(T0, K.cam_frame(A, T0, LAT, LON, 4095))])[0][0]
    assert only_unavailable["share_30m"] is None and only_unavailable["median_ellipse_m"] is None


def test_even_count_median_and_two_cells():
    p = [(T0 + i, K.cam_frame(A, T0 + i, LAT, LON, v)) for i, v in enumerate((100, 200, 300, 1000))]
    p += [(T0 + i, K.cam_frame(B, T0 + i, 53.55, 10.0, 500)) for i in range(2)]
    rows, counts, _ = rows_of(p)
    assert counts["cells"] == 2
    assert sorted(r["median_ellipse_m"] for r in rows) == [2.5, 5.0]


def test_snaps_use_the_message_clock():
    drive = lambda i: LAT + i * 30 / 111320                     # 30 m/s north, a message a second
    # the capture clock stalls for nine seconds, then ten messages share one capture time
    stalled = [(T0 + (0 if i < 10 else i), K.cam_frame(A, T0 + i, drive(i), LON, 100)) for i in range(20)]
    rows, counts, _ = rows_of(stalled)
    assert counts["pairs"] == 19 and counts["snaps"] == 0, counts
    # one position 5 km off, then back: two snaps, one pseudonym
    snap = [(T0 + i, K.cam_frame(A, T0 + i, drive(i) + (0.045 if i == 5 else 0), LON, 100)) for i in range(10)]
    rows, counts, _ = rows_of(snap)
    assert counts["snaps"] == 2 and sum(r["snap_pseudonyms"] for r in rows) == 1, (counts, rows)
    # the same with a car clock two days slow: hours still come from the capture
    slow = [(T0 + i, K.cam_frame(A, T0 + i - 172800, drive(i) + (0.045 if i == 5 else 0), LON, 100)) for i in range(10)]
    rows, counts, _ = rows_of(slow)
    assert counts["snaps"] == 2 and rows[0]["hour_utc"].day == 28, (counts, rows)
    # two cars far apart, and one car seen again after a minute, are not snaps
    apart = [(T0 + i, K.cam_frame((A, B)[i % 2], T0 + i, (LAT, 53.55)[i % 2], LON, 100)) for i in range(10)]
    assert rows_of(apart)[1]["snaps"] == 0
    gap = [(T0, K.cam_frame(A, T0, LAT, LON, 100)), (T0 + 60, K.cam_frame(A, T0 + 60, LAT + 1, LON, 100))]
    assert rows_of(gap)[1]["pairs"] == 0


def test_only_the_source_day_is_counted():
    start, end = OC.day_bounds("2026-12-29")
    assert (start, end) == (1798498800, 1798585200)             # 23:00 UTC to 23:00 UTC in winter
    assert OC.day_bounds("2026-07-01")[0] == 1782856800         # 22:00 UTC in summer
    assert [b - a for a, b in (OC.day_bounds("2026-10-25"), OC.day_bounds("2027-03-28"))] == [90000, 82800]
    p = [(t, K.cam_frame(A, t, LAT, LON, 100)) for t in (start - 1, start, end - 1, end, end + 5)]
    rows, counts, _ = rows_of(p)
    assert counts["outside_day"] == 3 and counts["messages"] == 2 and counts["hours"] == 2, counts
    path, out = day(p)
    fails(lambda: OC.build(path, "2026-12-20", out), "falls on 2026-12-20")


def test_message_clock_through_the_16_bit_wrap():
    its = round(T0 * 1000) - 1072915200000 + 5000
    t = T0 + (65536 - its % 65536) / 1000                       # generationDeltaTime is 0 here
    p = [(t + d + 0.2, K.cam_frame(A, t + d, LAT, LON, 100, header_time=t + d + 0.04)) for d in (-0.1, 0.0, 0.1)]
    a, _ = OC.decode_file(day(p)[0])
    assert OC.message_ms(a).tolist() == [round((t + d) * 1000) for d in (-0.1, 0.0, 0.1)]


def test_product_files_hold_no_identifiers():
    import pyarrow.parquet as pq
    p = [(T0 + i, K.cam_frame(A, T0 + i, LAT, LON, 100)) for i in range(30)]
    path, out = day(p)
    assert not OC.done(out, "2026-12-29")
    s = OC.build(path, "2026-12-29", out)
    assert OC.done(out, "2026-12-29") and s["rows"] == 1 and s["private"] is True
    table, meta = OC.paths(out, "2026-12-29")
    t = pq.read_table(table)
    assert t.schema.names == OC.schema().names and t.num_rows == 1
    assert not {"mac", "station_id", "lat", "lon"} & set(t.schema.names)
    values = {str(v) for r in t.to_pylist() for v in r.values()} | {open(meta, encoding="utf-8").read()}
    for name in (str(A), f"{A:x}", f"{A:012x}", str(K.station_id(A))):
        assert not any(name in v for v in values), name
    assert sorted(os.listdir(out)) == ["2026-12-29.otm-cars-extract.parquet", "2026-12-29.otm-cars.json",
                                       "2026-12-29.otm-cars.parquet"]


def test_the_extract_keeps_poor_messages_and_snaps_without_identifiers():
    import pyarrow.parquet as pq
    p = [(T0 + i, K.cam_frame(m, T0 + i, LAT + (0.045 if m == A and i == 5 else 0), LON, 3100 if m == B else 100))
         for i in range(10) for m in (B, A)]
    path, out = day(p)
    s = OC.build(path, "2026-12-29", out)
    table = OC.extract_path(OC.paths(out, "2026-12-29")[0])
    t = pq.read_table(table)
    assert tuple(t.schema.names) == OC.EXTRACT_COLUMNS and t.num_rows == s["extract_rows"] == 12
    rows = t.to_pylist()
    snaps = [r for r in rows if r["kind"] == "snap"]
    assert len(snaps) == 2 and snaps[0]["seconds"] == 1.0 and 5000 < snaps[0]["metres"] < 5020, snaps
    assert (snaps[0]["lat"], snaps[0]["to_lat"]) == (47.07, 47.115)
    poor = [r for r in rows if r["kind"] == "poor"]
    assert {r["ellipse_m"] for r in poor} == {31.0} and poor[0]["to_lat"] is None
    assert [r["time_utc"] for r in rows] == sorted(r["time_utc"] for r in rows), "row order must not group one car"
    raw = open(table, "rb").read()
    for m in (A, B):
        assert m.to_bytes(6, "big") not in raw and m.to_bytes(6, "little") not in raw


def test_a_product_that_does_not_read_back_is_not_complete():
    import json
    p = [(T0 + i, K.cam_frame(A, T0 + i, LAT, LON, 3100)) for i in range(5)]
    p += [(T0, K.cam_frame(B, T0, 40.76, -111.89, 4095))]
    path, out = day(p)
    d = "2026-12-29"
    table, meta = OC.paths(out, d)
    assert OC.complete(out, d)                                  # nothing there
    OC.build(path, d, out)
    assert OC.complete(out, d) == ""
    for victim in (table, OC.extract_path(table), OC.us_paths(out, d)[0]):
        keep = open(victim, "rb").read()
        with open(victim, "wb") as f:
            f.write(keep[:len(keep) // 2])
        assert OC.complete(out, d), victim
        os.remove(victim)
        assert OC.complete(out, d), victim
        with open(victim, "wb") as f:
            f.write(keep)
    s = json.load(open(meta, encoding="utf-8"))
    for change in ({"messages": s["messages"] + 1}, {"version": "otm-cars-0"}, {"day": "2026-12-28"}, {"extract_rows": 4}):
        with open(meta, "w", encoding="utf-8") as f:
            json.dump({**s, **change}, f)
        assert OC.complete(out, d), change


def test_us_messages_are_set_apart_and_test_units_dropped():
    import json
    import pyarrow.parquet as pq
    p = [(T0 + i, K.cam_frame(A, T0 + i, LAT, LON, 100)) for i in range(5)]
    p += [(T0 + i, K.cam_frame(B, T0 + i, 40.76, -111.89, 4095)) for i in range(3)]        # Salt Lake City
    p += [(T0, K.cam_frame(C, T0, 0.0, 0.0, 100))]
    path, out = day(p)
    s = OC.build(path, "2026-12-29", out)
    assert (s["messages"], s["set_apart_us"], s["test_position"], s["rows"]) == (5, 3, 1, 1), s
    assert "opentrafficmap.org" in s["credit"]
    table, meta = OC.us_paths(out, "2026-12-29")
    assert os.path.dirname(table) != out and [r["us"] for r in pq.read_table(table).to_pylist()] == [True]
    assert json.load(open(meta, encoding="utf-8"))["us"] is True
    main_cells = {r["h3"] for r in pq.read_table(OC.paths(out, "2026-12-29")[0]).to_pylist()}
    assert not main_cells & {r["h3"] for r in pq.read_table(table).to_pylist()}
    places = {(21.3, -157.86): 1, (61.2, -149.9): 1, (18.4, -66.1): 1, (13.47, 144.75): 1, (25.76, -80.19): 1,
              (47.07, 15.44): 0, (54.69, 25.28): 0, (51.5, -0.12): 0, (35.68, 139.7): 0}
    got = OC.in_us(*map(OC.np.array, zip(*places)))
    assert got.tolist() == [bool(v) for v in places.values()], got
    assert not os.path.exists(OC.us_paths(day(p[:5])[1], "2026-12-29")[0])


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
    print("test_otm_cars: ok")
