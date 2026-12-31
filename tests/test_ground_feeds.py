"""Offline tests for tools/ground_feeds.py. Every record here is invented. No network.
Run as a plain script: python tests/test_ground_feeds.py"""
import io
import json
import os
import struct
import sys
import tempfile
import zipfile
from contextlib import redirect_stdout

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import ground_feeds as F  # noqa: E402

T = 1_800_000_000
CY = F.SOURCES["cyprus"]
NICOSIA, LIMASSOL = (35.17, 33.36), (34.68, 33.04)
BEIRUT, HAIFA = (33.821, 35.491), (32.81, 35.04)
STOPS, _ = F.area(CY)
CELL_N, CELL_L = (F.h3.latlng_to_cell(*p, 4) for p in (NICOSIA, LIMASSOL))
STOP_N, STOP_L = (next(s for s, c in STOPS.items() if c == cell) for cell in (CELL_N, CELL_L))


# ---------- a small protobuf writer ----------
def varint(n):
    out = b""
    while True:
        out += bytes([n & 127 | (128 if n > 127 else 0)])
        n >>= 7
        if not n:
            return out


def msg(*fields):
    out = b""
    for k, v in fields:
        if isinstance(v, int):
            out += varint(k << 3) + varint(v)
        elif isinstance(v, float):
            out += varint(k << 3 | 5) + struct.pack("<f", v)
        else:
            v = v.encode() if isinstance(v, str) else v
            out += varint(k << 3 | 2) + varint(len(v)) + v
    return out


def bus(n, at, line="1", age=30, stop=None, trip_stop=None, t=T):
    """The feed entries of one bus. `stop` is on the vehicle, `trip_stop` is on its trip's list of stops ahead."""
    trip = msg((1, f"TRIP-SECRET-{n}"), (5, f"ROUTE-SECRET-{line}1"))
    v = [(1, trip)]
    if at:
        v.append((2, msg((1, float(at[0])), (2, float(at[1])), (5, 3.0))))
    v.append((5, t - age))
    if stop:
        v.append((7, stop))
    v.append((8, msg((1, f"PLATE-SECRET-{n}"), (2, f"PLATE-SECRET-{n}"), (3, f"PLATE-SECRET-{n}"))))
    out = [msg((1, f"ENTRY-SECRET-{n}"), (4, msg(*v)))]
    if trip_stop:
        ahead = [(2, msg((1, 9), (4, "NO-SUCH-STOP"))), (2, msg((1, 4), (4, trip_stop)))]
        out.append(msg((1, f"ENTRY-SECRET-T{n}"), (3, msg((1, trip), *ahead))))
    return out


def feed(buses, t=T):
    return msg((1, msg((1, "2.0"), (3, t))), *((2, e) for b in buses for e in b))


def true_buses(n, start=0, at=NICOSIA, **k):
    return [bus(start + i, at, line=str(i % 4), **k) for i in range(n)]


def false_buses(n, at=BEIRUT, start=500, lines=3, **k):
    return [bus(start + i, (at[0] + i / 2000, at[1]), line=str(i % lines), **{"trip_stop": STOP_N, **k}) for i in range(n)]


def window(reads, polls=None):
    """A window over `reads`, each a list of buses, an exception to raise, or raw bytes. A failed read's second try gets
    the same answer."""
    now, k = [float(T)], [-1]

    def get(url):
        i = int((now[0] - T) // 60)
        k[0] = i
        r = reads[i]
        if isinstance(r, Exception):
            raise r
        return r if isinstance(r, bytes) else feed([b for b in r])

    def sleep(s):
        now[0] += s
    return F.run_window(CY, polls or len(reads), get=get, clock=lambda: now[0], sleep=sleep)


def test_parse():
    t, R = F.parse_gtfs_rt(feed([bus(1, NICOSIA, stop=STOP_L), bus(2, BEIRUT, trip_stop=STOP_N), bus(3, None),
                                 bus(4, (0.0, 0.0)), bus(5, NICOSIA, age=-300)]), T + 5, CY)
    assert t == T and len(R) == 4, "a report from the future is dropped"
    a, b, c, d = R
    assert a.stop_cell == CELL_L and a.age == 30 and F.km(*a.pos, *NICOSIA) < 0.01
    assert b.stop_cell == CELL_N, "the nearest stop ahead is the one with the lowest number"
    assert c.pos is None and d.pos is None and c.stop_cell is None


def test_newest_report_counts_once_and_both_directions_are_one_line():
    two = [bus(1, BEIRUT, age=200), bus(1, NICOSIA, age=10)]
    _, R = F.parse_gtfs_rt(feed(two), T, CY)
    assert len(R) == 1 and R[0].age == 10
    a = msg((1, msg((1, "x"), (5, "10030011"))), (2, msg((1, 35.0), (2, 33.0))), (5, T), (8, msg((1, "a"))))
    b = msg((1, msg((1, "y"), (5, "10030012"))), (2, msg((1, 35.0), (2, 33.0))), (5, T), (8, msg((1, "b"))))
    _, R = F.parse_gtfs_rt(feed([[msg((4, a)), msg((4, b))]]), T, CY)
    assert len(R) == 2 and len({r.line for r in R}) == 1


def test_quiet_hour():
    w = window([true_buses(25) + true_buses(6, 100, LIMASSOL)] * 10)
    assert (w["state"], w["reason"], w["reads_good"], w["vehicles"]) == ("not_seen", None, 10, 31)
    assert w["cells"] == [[CELL_N, 25, 0, 0, "not_seen"]], "an area with fewer than 10 buses is not listed"
    assert w["false_points"] == [] and w["outside"] == 0


def test_spoofed_hour():
    quiet, hit = true_buses(25), true_buses(25) + false_buses(6)
    w = window([quiet] * 7 + [hit] * 3)
    p, = w["false_points"]
    assert w["state"] == "spoofed" and p["place"].endswith("Beirut")
    assert (p["vehicles_most"], p["live_vehicles_most"], p["reads"], p["live_reads"]) == (6, 6, 3, 3)
    assert w["cells"] == [[CELL_N, 31, 6, 6, "spoofed"]], "a false bus is placed by its next stop"


def test_one_bus_or_one_read_or_one_line_makes_no_event():
    one_bus = true_buses(25) + false_buses(1)
    assert window([one_bus] * 10)["state"] == "not_seen"
    four = true_buses(25) + false_buses(4)
    assert window([four] * 10)["false_points"] == []
    one_line = true_buses(25) + false_buses(9, lines=1)
    assert window([one_line] * 10)["state"] == "not_seen"
    once = window([true_buses(25) + false_buses(9)] + [true_buses(25)] * 9)
    assert once["state"] == "not_seen" and once["false_points"][0]["reads"] == 1
    assert once["cells"][0][4] == "not_seen", "no area is spoofed in an hour that is not"


def test_a_false_place_nobody_listed_and_scattered_faults():
    w = window([true_buses(25) + false_buses(7, at=HAIFA)] * 10)
    assert w["state"] == "spoofed" and w["false_points"][0]["place"] is None
    assert F.km(w["false_points"][0]["lat"], w["false_points"][0]["lon"], *HAIFA) < 1
    apart = [bus(600 + i, (20 + 2 * i, 10.0), line=str(i)) for i in range(9)]
    w = window([true_buses(25) + apart] * 10)
    assert w["state"] == "not_seen" and w["false_points"] == [] and w["outside"] == 9


def test_old_reports_alone_are_not_spoofing_now():
    w = window([true_buses(25) + false_buses(8, age=900)] * 10)
    assert w["state"] == "not_seen" and (w["false_points"][0]["reads"], w["false_points"][0]["live_reads"]) == (10, 0)


def test_a_false_bus_without_a_stop_keeps_its_last_true_place():
    before = true_buses(25) + [bus(500 + i, LIMASSOL, line=str(i % 3)) for i in range(12)]
    after = true_buses(25) + false_buses(12, trip_stop=None)
    w = window([before] * 2 + [after] * 8)
    assert {c[0]: c[1:] for c in w["cells"]}[CELL_L] == [12, 12, 12, "spoofed"] and w["unplaced"] == 0
    w = window([after] * 10)
    assert w["state"] == "spoofed" and w["unplaced"] == 12


def test_no_data():
    good = true_buses(25)
    assert window([OSError("PLATE-SECRET")] * 5 + [good] * 5)["reason"] == "too_few_reads"
    w = window([OSError("x")] * 10)
    assert (w["state"], w["reads_good"], w["vehicles"], w["cells"]) == ("no_data", 0, None, [])
    assert w["failures"] == {"no answer": 10}
    few = window([true_buses(19)] * 10)
    assert (few["state"], few["reason"], few["cells"]) == ("no_data", "too_few_vehicles", [])
    late = window([true_buses(25) + true_buses(30, 100, age=400)] * 10)
    assert (late["state"], late["reason"], late["cells"]) == ("no_data", "feed_late", [])
    for body, why in ((b"<html>PLATE-SECRET</html>", "unreadable"), (b"", "unreadable"), (feed([]), "no positions"),
                      (feed(good, T - 3600), "old file"), (feed([bus(1, NICOSIA, age=900)]), "old positions")):
        assert window([body] * 10)["failures"] == {why: 10}, why


def test_a_broken_body_never_escapes_as_another_error():
    whole = feed(true_buses(3) + false_buses(2))
    for i in range(0, len(whole), 7):
        for body in (whole[:i], whole[:i] + b"\xff\xff" + whole[i + 2:]):
            try:
                F.parse_gtfs_rt(body, T, CY)
            except F.BadRead:
                pass


def test_no_vehicle_number_reaches_a_file_or_the_log():
    reads = [true_buses(25) + false_buses(8)] * 8 + [b"PLATE-SECRET-1", OSError("PLATE-SECRET-2")]
    said, real, made = io.StringIO(), F.run_window, window(reads)
    with tempfile.TemporaryDirectory() as out, redirect_stdout(said):
        F.run_window = lambda src, polls: made
        try:
            F.main(["window", "cyprus", "--out", out])
        finally:
            F.run_window = real
        F.main(["records", "--windows", out, "--out", os.path.join(out, "r.json")])
        names = os.listdir(out)
        body = "".join(open(os.path.join(out, n), encoding="utf-8").read() for n in names)
        w = json.load(open(os.path.join(out, next(n for n in names if n.endswith(".cyprus.ground.json"))), encoding="utf-8"))
    assert len(names) == 2 and w["state"] == "spoofed"
    assert "SECRET" not in body + said.getvalue() + " ".join(names), "a vehicle, trip or route number reached the output"
    assert STOP_N not in [x for c in w["cells"] for x in map(str, c)]
    assert "8 of 10 reads worked" in said.getvalue()
    # only these keys may appear, so a new field has to be looked at here first
    assert set(w) == {"schema", "source", "place", "rule", "credit", "start", "end", "reads_asked", "reads_good", "failures",
                      "state", "reason", "vehicles_seen", "vehicles", "live_vehicles", "no_position", "outside", "unplaced",
                      "false_points", "h3_resolution", "cell_fields", "cells"}
    assert set(w["false_points"][0]) == {"place", "lat", "lon", "vehicles_most", "live_vehicles_most", "reads", "live_reads"}


def test_records_name_every_area():
    areas = set(STOPS.values())
    R = {r["cell"]: r for r in F.records([window([true_buses(25) + false_buses(6)] * 10)])}
    assert set(R) == areas and R[CELL_N]["state"] == "spoofed" and (R[CELL_N]["value"], R[CELL_N]["devices"]) == (6, 31)
    assert (R[CELL_L]["state"], R[CELL_L]["value"], R[CELL_L]["reason"]) == ("no_data", None, "too_few_vehicles_in_area")
    R = F.records([window([OSError("x")] * 10)])
    assert len(R) == len(areas) and {(r["state"], r["reason"]) for r in R} == {("no_data", "too_few_reads")}
    assert set(R[0]) == {"source", "cell", "place", "time", "measure", "value", "normal", "devices", "state", "reason",
                         "rule", "licence"}, "the fields that the ground-level trials share"


def test_stop_table():
    with tempfile.TemporaryDirectory() as d:
        with zipfile.ZipFile(os.path.join(d, "a.zip"), "w") as z:
            z.writestr("stops.txt", "\ufeffstop_id,stop_name,stop_lat,stop_lon\n12,\"A, street\",35.17,33.36\n7,B,35.17,33.36\n")
        t = F.build_stops(d)
    assert t["stops_by_area"] == {CELL_N: "7 12"} and len(t["stop_cells_res5"]) == 1
    assert F.inside(NICOSIA, CY) and F.inside(LIMASSOL, CY) and not F.inside(BEIRUT, CY) and not F.inside(HAIFA, CY)
    assert len(STOPS) > 5000 and len(set(STOPS.values())) == 9


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
            print("ok", name)
