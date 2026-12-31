"""Offline tests for tools/road_machines.py. Every machine here is invented. No network.
Run as a plain script: python tests/test_road_machines.py"""
import json
import math
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import road_machines as M  # noqa: E402

VILNIUS, KAUNAS, RIGA = (54.69, 25.28), (54.90, 23.90), (56.95, 24.10)
KALININGRAD, MINSK = (54.71, 20.51), (53.90, 27.56)


# ---------- invented answers ----------

def lt_answer(points, cut=False):
    feats = [{"attributes": {"Mechanizmo_tipas": kind}, "geometry": {"x": lon, "y": lat}} for lat, lon, kind in points]
    d = {"features": feats}
    if cut:
        d["exceededTransferLimit"] = True
    return json.dumps(d).encode()


def _vi(n):
    out = b""
    while True:
        b = n & 127
        n >>= 7
        out += bytes([b | (128 if n else 0)])
        if not n:
            return out


def _ld(field, payload):
    return _vi(field << 3 | 2) + _vi(len(payload)) + payload


def _zz(n):
    return (n << 1) ^ (n >> 63)


def tile(points, z, x, y, keys=("id", "tu_type"), ext=4096):
    """A vector tile with one layer of point features. `points` is [(lat, lon, id, kind)]."""
    vals, feats = [], b""
    for lat, lon, ident, kind in points:
        px = (lon + 180) / 360 * 2 ** z - x
        py = (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * 2 ** z - y
        tags = b""
        for k, v in enumerate((ident, kind)):
            vals.append(_ld(4, _ld(1, v.encode())))
            tags += _vi(k) + _vi(len(vals) - 1)
        geom = _vi(9) + _vi(_zz(round(px * ext))) + _vi(_zz(round(py * ext)))
        feats += _ld(2, _ld(2, tags) + _vi(3 << 3) + _vi(1) + _ld(4, geom))
    layer = _ld(1, b"machines") + feats + b"".join(_ld(3, k.encode()) for k in keys) + b"".join(vals) + _vi(5 << 3) + _vi(ext)
    return _ld(3, layer)


def spread(centre, n, kind="plough", step=0.02):
    return [(centre[0] + i * step, centre[1] + i * step, kind) for i in range(n)]


class Service:
    """Answers each request from a list of reads, one list entry per read, and records every address."""

    def __init__(self, lt=None, lv=None):
        self.lt, self.lv, self.asked, self.n_lt, self.n_lv = lt or [], lv or [], [], 0, 0

    def __call__(self, url):
        self.asked.append(url)
        if "arcgis" in url:
            self.n_lt += 1
            a = self.lt[min(self.n_lt, len(self.lt)) - 1]
            if isinstance(a, Exception):
                raise a
            return a
        z, x, y = (int(v) for v in url.rsplit(".", 1)[0].split("/")[-3:])
        self.n_lv += 1
        pts = self.lv[min((self.n_lv - 1) // len(M.LV_XY), len(self.lv) - 1)]
        w, e = x / 2 ** z * 360 - 180, (x + 1) / 2 ** z * 360 - 180
        return tile([p for p in pts if w <= p[1] < e and (y == 19) == (p[0] >= 55.78)], z, x, y)


def window(names, svc, polls=10):
    return {w["source"]: w for w in M.run_window(names, polls, get=svc, sleep=lambda s: None, now=lambda: 1_800_000_000,
                                                  log=lambda m: None)}


# ---------- tests ----------

def test_requests_name_only_type_and_position():
    svc = Service(lt=[lt_answer(spread(VILNIUS, 12))], lv=[[]])
    window(["lithuania", "latvia"], svc, polls=2)
    for url in svc.asked:
        low = url.lower()
        assert "vardas" not in low and "mechanizmo_id" not in low and "objectid" not in low and "outfields=*" not in low
        for verb in ("addfeatures", "updatefeatures", "deletefeatures", "applyedits"):
            assert verb not in low, "only read queries are ever sent"
    lt = [u for u in svc.asked if "arcgis" in u]
    assert all(u.endswith("/FeatureServer/0/query?where=1%3D1&outFields=Mechanizmo_tipas&outSR=4326&returnGeometry=true&f=json")
               for u in lt)
    assert M.LT_FIELDS == "Mechanizmo_tipas"
    src = open(os.path.join(ROOT, "tools", "road_machines.py"), encoding="utf-8").read()
    assert "urlopen(req" in src and "data=" not in src and 'method="POST"' not in src


def test_lithuania_quiet_and_empty():
    w = window(["lithuania"], Service(lt=[lt_answer(spread(VILNIUS, 12) + spread(KAUNAS, 3, "grader"))]))["lithuania"]
    assert (w["state"], w["reads_good"], w["machines"][0], w["outside"]) == ("not_seen", 10, 15, [0] * 10)
    assert w["machines_by_kind"] == {"grader": 3, "plough": 12} and w["false_points"] == [] and w["unchanged_pct"] == [100.0] * 9
    assert sum(n for _, n in w["cells"]) == 15 and all(len(c) == 15 for c, _ in w["cells"])
    w = window(["lithuania"], Service(lt=[lt_answer([])]))["lithuania"]
    assert (w["state"], w["reason"], w["reads_good"]) == ("no_data", "too_few_machines", 10), "an empty layer is not quiet"
    w = window(["lithuania"], Service(lt=[lt_answer(spread(VILNIUS, 9))]))["lithuania"]
    assert (w["state"], w["reason"]) == ("no_data", "too_few_machines")


def test_failed_reads_are_missing():
    bad = [OSError("down")] * 10 + [lt_answer(spread(VILNIUS, 12))]
    w = window(["lithuania"], Service(lt=bad))["lithuania"]
    assert (w["state"], w["reason"], w["reads_good"], w["failures"]) == ("no_data", "too_few_reads", 5, {"no_answer": 5})
    w = window(["lithuania"], Service(lt=[lt_answer(spread(VILNIUS, 12), cut=True)]))["lithuania"]
    assert w["failures"] == {"cut_short": 10} and w["state"] == "no_data"
    w = window(["lithuania"], Service(lt=[b"<html>busy</html>"]))["lithuania"]
    assert w["failures"] == {"unreadable": 10}


def test_false_point():
    at_minsk = [(MINSK[0] + i * 0.001, MINSK[1], "plough") for i in range(4)]
    two = lt_answer(spread(VILNIUS, 12) + at_minsk)
    one = lt_answer(spread(VILNIUS, 16))
    w = window(["lithuania"], Service(lt=[one, two, two, one]))["lithuania"]
    assert w["state"] == "spoofed" and w["outside"][:4] == [0, 4, 4, 0]
    p = w["false_points"]
    assert len(p) == 1 and (p[0]["machines"], p[0]["reads"], p[0]["country"]) == (4, 2, "BY")
    assert M.km((p[0]["lat"], p[0]["lon"]), MINSK) < 1
    w = window(["lithuania"], Service(lt=[one, two, one]))["lithuania"]
    assert w["state"] == "not_seen" and w["false_points"] == [], "one read is not enough"
    scattered = lt_answer(spread(VILNIUS, 12) + [KALININGRAD + ("plough",), MINSK + ("plough",), RIGA + ("plough",)])
    w = window(["lithuania"], Service(lt=[scattered]))["lithuania"]
    assert w["state"] == "not_seen" and w["outside"][0] == 3, "machines outside in different places are not a false point"
    zeros = lt_answer(spread(VILNIUS, 12) + [(0.0, 0.0, "plough")] * 5)
    assert window(["lithuania"], Service(lt=[zeros]))["lithuania"]["state"] == "not_seen", "0, 0 is never a place"


def test_latvia_tiles_drop_ids():
    pts = [(RIGA[0] + i * 0.03, RIGA[1] + i * 0.05, f"LV-PLATE-{i}", "truck" if i % 2 else "grader") for i in range(14)]
    pts += [(56.51, 21.01, "LV-PLATE-WEST", "truck"), (55.70, 26.60, "LV-PLATE-SOUTH", "truck")]   # Liepaja, far south
    svc = Service(lv=[pts])
    w = window(["latvia"], svc)["latvia"]
    assert (w["state"], w["machines"][0], w["outside"][0]) == ("not_seen", 16, 0)
    assert w["machines_by_kind"] == {"grader": 7, "truck": 9} and w["fields_seen"] == ["id", "tu_type"]
    assert "PLATE" not in json.dumps(w), "no id reaches the window file"
    assert {u.split("/")[-2] + "/" + u.split("/")[-1] for u in svc.asked} == {"35/19.pbf", "36/19.pbf", "37/19.pbf", "36/20.pbf"}
    got, _ = M.lv_parse_tile(tile([(56.95, 24.10, "x", "truck")], 6, 36, 19), 6, 36, 19)
    assert M.km(got[0][:2], (56.95, 24.10)) < 0.2 and got[0][2] == "truck", "a zoom 6 tile places a machine to about 100 m"
    try:
        M.lv_parse_tile(b"\x1a\xff\xff\xff", 6, 36, 19)
        raise AssertionError("a damaged tile must be refused")
    except M.BadRead:
        pass
    assert M.type_key(["id", "tu_type", "updated"]) == "tu_type" and M.type_key(["speed"]) is None


def test_records():
    at_minsk = [(MINSK[0], MINSK[1] + i * 0.001, "plough") for i in range(3)]
    ws = list(window(["lithuania", "latvia"], Service(lt=[lt_answer(spread(VILNIUS, 12) + at_minsk)], lv=[[]])).values())
    R = {r["source"]: r for r in M.records(ws)}
    lt, lv = R["ground:road-machines-lithuania"], R["ground:road-machines-latvia"]
    assert (lt["state"], lt["value"], lt["devices"], lt["normal"], lt["cell"]) == ("spoofed", 3, 15, 0, None)
    assert (lv["state"], lv["value"], lv["devices"], lv["reason"]) == ("no_data", None, None, "too_few_machines")
    assert set(lt) == {"source", "cell", "place", "time", "measure", "value", "normal", "devices", "state", "reason",
                       "rule", "licence"}


def test_watch_takes_a_window_only_when_machines_work():
    with tempfile.TemporaryDirectory() as d:
        clock = [1_800_000_000.0]

        def sleep(s):
            clock[0] += s

        quiet, busy = lt_answer([]), lt_answer(spread(VILNIUS, 12))
        svc = Service(lt=[quiet, quiet] + [busy] * 40)
        taken = M.watch(["lithuania"], d, 1.6, get=svc, sleep=sleep, now=lambda: clock[0], log=lambda m: None)
        looks = [json.loads(x) for x in open(os.path.join(d, "looks.jsonl"), encoding="utf-8")]
        assert [x["machines"]["lithuania"] for x in looks] == [0, 0, 12] and taken == 1
        files = [f for f in os.listdir(d) if f.endswith(".lithuania.machines.json")]
        assert len(files) == 1 and json.load(open(os.path.join(d, files[0]), encoding="utf-8"))["state"] == "not_seen"
        out = os.path.join(d, "r.jsonl")
        assert M.main(["records", "--windows", d, "--out", out]) == 0


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
            print("ok", name)
