"""tools/rebuild_days.py: remaking published days beside the live releases, against an in-memory GitHub. Run as a plain
script: python tests/test_rebuild_days.py"""
import hashlib, json, os, shutil, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for d in ("tools", "pipeline", "tests"):
    sys.path.insert(0, os.path.join(ROOT, d))
import daily_job as J  # noqa: E402
import export_site_data as E  # noqa: E402
import pnt_daily as P  # noqa: E402
import rebuild_days as R  # noqa: E402
from test_pnt_daily import build_day  # noqa: E402

DAY, MONTH = "2025-10-16", "2025-10"
RELEASES = {}       # tag -> {name: bytes}
FAIL_ON = []        # tags whose rename fails


def fake_gh(*a):
    if a[:2] == ("release", "upload"):
        for p in (x for x in a[3:] if os.path.exists(x)):
            with open(p, "rb") as f:
                RELEASES[a[2]][os.path.basename(p)] = f.read()
    elif a[:2] == ("release", "create"):
        RELEASES[a[2]] = {}
    elif a[:3] == ("api", "-X", "PATCH"):
        old, new = a[3].rsplit("/", 1)[1], next(x for x in a if x.startswith("tag_name="))[9:]
        if new in FAIL_ON:
            FAIL_ON.remove(new)
            raise RuntimeError("no")
        RELEASES[new] = RELEASES.pop(old if old in RELEASES else LAST[old])
        LAST[old] = new
    return ""


LAST = {}           # a release keeps its id when renamed


def fake_download(repo, tag, name, folder, size=None):
    os.makedirs(folder, exist_ok=True)
    p = os.path.join(folder, name)
    with open(p, "wb") as f:
        f.write(RELEASES[tag][name])
    return p


J.gh, J.download = fake_gh, fake_download
J.assets = lambda repo, tag: {n: len(b) for n, b in RELEASES[tag].items()} if tag in RELEASES else None
R.listing = lambda tag: ({n: {"size": len(b), "sha256": hashlib.sha256(b).hexdigest()} for n, b in RELEASES[tag].items()}
                         if tag in RELEASES else None)
R.release = lambda tag: {"id": tag, "name": tag, "body": ""} if tag in RELEASES else None


def names(folder):
    return {n: open(os.path.join(folder, n), "rb").read() for n in os.listdir(folder)}


def test_whole_run():
    """Archive, build, stage, check, swap and unswap one synthetic day."""
    tmp = tempfile.mkdtemp()
    R.BASE = tmp
    R.NEW, R.CMP = os.path.join(tmp, "new"), os.path.join(tmp, "compare")
    keep = E.DAILY, J.download_raw
    try:
        raw, pub = os.path.join(tmp, "raw"), os.path.join(tmp, "pub")
        os.makedirs(raw)
        build_day(raw, DAY)
        P.run(DAY, raw, pub, 2, reading="carried")
        E.DAILY = pub
        E.map_day(DAY, f"{pub}/{DAY}.map.json")
        m = json.load(open(f"{pub}/{DAY}.map.json"))
        assert "unknown" not in m["cols"]
        i = m["cols"].index("bad_any")                              # an older day: published without this column
        json.dump({**m, "cols": m["cols"][:i], "cells": [c[:i] for c in m["cells"]]}, open(f"{pub}/{DAY}.map.json", "w"))
        E.hotspot_day(DAY, f"{pub}/{DAY}.hotspots.json")
        s = json.load(open(f"{pub}/{DAY}.summary.json"))
        s["position_loss"] = {"version": "0.1"}
        json.dump(s, open(f"{pub}/{DAY}.summary.json", "w"))
        os.remove(f"{pub}/{DAY}.region_hourly.parquet")
        an = {"day": DAY, "baseline_days": [], "events": [{"measure": "gross", "tier": "major"}]}
        for k in ("sbas", "anomalies", "bursts", "coverage"):
            json.dump(an if k == "anomalies" else {"day": DAY, "areas": {}}, open(f"{pub}/{DAY}.{k}.json", "w"))
        live = {**names(pub), f"{DAY}.spoof.json": b"{}", "geo-elements-2025-10.parquet": b"geo"}
        RELEASES.update({R.live_tag(MONTH): dict(live), R.ARCHIVE: {"other.zip": b"x"}})

        assert R.archive(MONTH) and R.archive(MONTH)                 # the second run finds nothing new
        assert sorted(RELEASES[R.ARCHIVE]) == ["other.zip", "pnt-data-2025-10-carried-reading.sha256.json", "pnt-data-2025-10-carried-reading.zip"]
        RELEASES[R.live_tag(MONTH)]["2025-10-17.spoof.json"] = b"later"
        assert R.archive(MONTH) and json.loads(RELEASES[R.ARCHIVE]["pnt-data-2025-10-carried-reading-2.sha256.json"])["files"].keys() == {"2025-10-17.spoof.json"}
        live["2025-10-17.spoof.json"] = b"later"

        def raw_copy(day):
            shutil.copytree(raw, os.path.join(tmp, "raw2"))
            return os.path.join(tmp, "raw2")
        J.download_raw = raw_copy
        assert R.build([DAY], 2)
        c = json.load(open(f"{R.CMP}/build-{DAY}.json"))
        assert c["control_same_as_published"] and c["same_raw_files"] and c["unknown_pct"] == 0, c
        new = names(R.NEW)
        assert f"{DAY}.region_hourly.parquet" not in new and f"{DAY}.unknown.parquet" in new
        m1 = json.loads(new[f"{DAY}.map.json"])
        assert m1["cols"] == m["cols"][:i] + ["unknown"] and all(len(c) == len(m1["cols"]) for c in m1["cells"]), m1["cols"]
        s1 = json.loads(new[f"{DAY}.summary.json"])
        assert s1["method_version"] == "1.6" and s1["position_loss"] == {"version": "0.1"}
        assert "unknown" in next(iter(json.loads(new[f"{DAY}.hotspots.json"])["regions"].values()))

        try:
            R.stage(MONTH, 1e9)
            raise AssertionError("staged without the analysis files")
        except SystemExit:
            pass
        for k in ("sbas", "anomalies", "bursts", "coverage"):
            shutil.copy(f"{pub}/{DAY}.{k}.json", R.NEW)
        assert R.stage(MONTH, 1e9) and RELEASES[R.live_tag(MONTH)] == live      # the live release is untouched
        st = RELEASES[R.staging_tag(MONTH)]
        assert set(st) == set(live) | {f"{DAY}.unknown.parquet"} and st[f"{DAY}.spoof.json"] == b"{}"
        assert R.check(MONTH)
        assert json.load(open(f"{R.CMP}/check-{MONTH}.json"))["days"][DAY]["events"][0] == {"major": 1, "notable": 0, "minor": 0}
        st[f"{DAY}.spoof.json"] = b"[]"
        assert not R.check(MONTH)
        st[f"{DAY}.spoof.json"] = b"{}"
        assert R.report(os.path.join(tmp, "report")) and "\n2025-10-16,True,True," in open(os.path.join(tmp, "report", "days.csv")).read()
        empty = json.load(open(f"{R.CMP}/build-{DAY}.json"))                 # a day whose source archive holds no aircraft
        for side in ("published", "new"):
            empty[side] = {**{k: 0 for k in empty[side]}, "severe_pct": None,
                           "areas": {k: {**v, "severe_pct": None} for k, v in empty[side]["areas"].items()}}
        empty.update(day="2025-10-17", same_raw_files=False, unknown_pct=None, area_unknown_pct={}, aircraft=[0, 0])
        json.dump(empty, open(f"{R.CMP}/build-2025-10-17.json", "w"))
        assert R.report(os.path.join(tmp, "report"))
        rep = json.load(open(os.path.join(tmp, "report", "report.json")))
        assert rep["days"] == 2 and rep["raw_differs"] == ["2025-10-17"] and rep["review"] == [["2025-10-17", "raw files differ"]], rep
        os.remove(f"{R.CMP}/build-2025-10-17.json")

        staged = dict(st)
        FAIL_ON.append(R.live_tag(MONTH))                            # the second rename fails: the month is put back
        try:
            R.swap([MONTH])
            raise AssertionError("no error")
        except RuntimeError:
            pass
        assert RELEASES[R.live_tag(MONTH)] == live and RELEASES[R.staging_tag(MONTH)] == staged
        assert R.swap([MONTH]) and RELEASES[R.live_tag(MONTH)] == staged and RELEASES[R.old_tag(MONTH)] == live
        LAST.clear()
        assert R.unswap([MONTH]) and RELEASES[R.live_tag(MONTH)] == live and RELEASES[R.staging_tag(MONTH)] == staged
    finally:
        E.DAILY, J.download_raw = keep
        shutil.rmtree(tmp, ignore_errors=True)


def test_spoofing_step():
    """A control day must equal the published files, and a short-read day's files are kept for staging."""
    import spoof_day, spoof_summary
    tmp = tempfile.mkdtemp()
    keep = R.BASE, R.NEW, R.CMP, J.download_raw, spoof_day.run, spoof_summary.write
    R.BASE, R.NEW, R.CMP = tmp, os.path.join(tmp, "new"), os.path.join(tmp, "compare")
    short, other = R.SHORT_SPOOF[1], "2026-05-03"
    made = {"version": "0.6.1", "active": 3, "episodes": 5, "aircraft_with_episodes": 4, "method": "new text", "added": 1,
            "cells": [["b", 2], ["a", 1], ["c", 1]]}

    def files(day, d):
        return {f"{day}.spoof.json": json.dumps(d).encode(), f"{day}.spoof-targets.json": b'{"targets": []}'}

    def fake_write(folder, day, out):
        os.makedirs(out, exist_ok=True)
        for n, b in files(day, made).items():
            open(os.path.join(out, n), "wb").write(b)
    seen = []
    try:
        J.download_raw = lambda day: tempfile.mkdtemp(dir=tmp)
        spoof_day.run = lambda *a, **k: seen.append(spoof_day.CARRY_MAX_S)
        spoof_summary.write = fake_write
        old = {k: v for k, v in made.items() if k != "added"} | {"method": "old text", "cells": [["b", 2], ["c", 1], ["a", 1]]}
        RELEASES[R.live_tag("2026-05")] = files(short, old | {"active": 2}) | files(other, old)
        assert R.spoofing([other, short], 2) and seen == [0, 0] and spoof_day.CARRY_MAX_S
        assert sorted(os.listdir(R.NEW)) == [f"{short}.spoof-targets.json", f"{short}.spoof.json"]
        assert json.load(open(f"{R.CMP}/control-spoof-{short}.json"))["active"] == [2, 3]
        assert R.staged_names({f"{other}.spoof.json": 1}, set()) == {f"{other}.spoof.json": "same"}
        try:
            R.staged_names({f"{short}.spoof.json": 1}, set())
            raise AssertionError("staged a short-read day's old spoofing file")
        except SystemExit:
            pass
        RELEASES[R.live_tag("2026-05")].update(files(other, old | {"active": 2}))
        assert not R.spoofing([other], 2)                            # a control day that differs fails the step
    finally:
        R.BASE, R.NEW, R.CMP, J.download_raw, spoof_day.run, spoof_summary.write = keep
        RELEASES.pop(R.live_tag("2026-05"), None)
        shutil.rmtree(tmp, ignore_errors=True)


def test_lost_fields():
    old = {"a": 1, "rows": [{"x": 1, "y": 2}], "type_counts_all": {"A320": 3}}
    assert R.lost_fields(old, {"a": 1, "rows": [{"x": 1, "y": 2, "z": 3}], "type_counts_all": {}}) == []
    assert R.lost_fields(old, {"rows": [{"x": 1}], "type_counts_all": {}}) == ["/a", "/rows[]/y"]
    assert R.lost_fields(old, {"a": 1, "rows": [], "type_counts_all": {}}) == []       # nothing to show its fields
    assert R.usual([1, 2, 3, 4], 4) is None and R.usual([1, 2, 3, 4, 5, 99], 5) == 3


if __name__ == "__main__":
    test_lost_fields()
    print("PASS test_lost_fields")
    test_spoofing_step()
    print("PASS test_spoofing_step")
    test_whole_run()
    print("PASS test_whole_run")
