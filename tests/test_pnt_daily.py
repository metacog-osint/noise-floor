"""Offline test for pipeline/pnt_daily.py (v1.1): a synthetic adsb.lol day split into two tar parts.

Run:  python tests/test_pnt_daily.py   (or pytest)
"""
import gzip, io, json, os, shutil, sys, tarfile, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
import pnt_daily as P  # noqa: E402

DAY0 = 1760572800.0   # 2025-10-16T00:00:00Z
GOOD = {"version": 2, "nac_p": 10, "nic": 8}
BAD = {"version": 2, "nac_p": 0, "nic": 0}
FINE_BAD = {"version": 2, "nac_p": 9, "nic": 8}   # worse than 10 m, better than 93 m


def trace(icao, pts, kind="adsb_icao", typ="A320"):
    """pts: list of (t_seconds_after_day0, lat, lon, alt, details_or_None)."""
    return {"icao": icao, "timestamp": DAY0, "t": typ,
            "trace": [[t, la, lo, alt, 450.0, 90.0, 0, 0, det, kind, alt, None, None, None] for t, la, lo, alt, det in pts]}


def stay(t0, minutes, lat, lon, det, alt=35000):
    """One report a minute at a fixed point (circling inside one hex)."""
    return [(t0 + i * 60, lat, lon, alt, det if i == 0 else None) for i in range(minutes)]


def flip(t0, minutes, lat, lon, alt=35000):
    """One report a minute, alternating bad / good (post-exposure avionics that flip on and off)."""
    return [(t0 + i * 60, lat, lon, alt, BAD if i % 2 == 0 else GOOD) for i in range(minutes)]


def build_day(folder, day):
    q = (50.0, 10.0)      # quiet hex (central Europe)
    j = (59.3, 28.0)      # jammed hex (Estonia-Russia border)
    b = (55.0, 20.0)      # Baltic hex used for the threshold checks
    pp = (48.0, 2.0)      # quiet hex where a latched aircraft arrives
    rr = (46.0, 6.0)      # quiet hex where an intermittently degraded aircraft arrives
    traces = {
        # Baltic hex, 20 min: 2 clean, 1 jammed, 1 fine-degraded; plus aircraft that must be ignored
        "aaaaa1": trace("aaaaa1", stay(0, 20, *b, GOOD)),
        "aaaaa2": trace("aaaaa2", stay(0, 20, *b, BAD)),
        "aaaaa3": trace("aaaaa3", stay(0, 20, *b, GOOD)),
        "aaaaa4": trace("aaaaa4", stay(0, 20, *b, FINE_BAD)),                               # NACp 9 all day: not capable
        "aaaaa5": trace("aaaaa5", stay(0, 10, *b, GOOD) + stay(600, 30, *b, FINE_BAD)),     # capable, then drops to 9
        "~bbbbb": trace("~bbbbb", stay(0, 20, *b, BAD)),                                    # non-ICAO
        "ccccc1": trace("ccccc1", stay(0, 20, *b, BAD), kind="mlat"),                       # MLAT
        "ccccc2": trace("ccccc2", stay(0, 20, *b, BAD, alt="ground")),                      # ground
        "ccccc3": trace("ccccc3", stay(0, 20, *b, {"version": 0, "nac_p": 0, "nic": 0})),   # ADS-B v0
        "ccccc4": trace("ccccc4", stay(86400, 20, *b, BAD)),                                # next UTC day
        # Quiet hex, 4 h: three clean peers and one faulty-avionics aircraft -> dropped as suspect
        "qqqqq1": trace("qqqqq1", stay(0, 240, *q, GOOD)),
        "qqqqq2": trace("qqqqq2", stay(0, 240, *q, GOOD)),
        "qqqqq3": trace("qqqqq3", stay(0, 240, *q, GOOD)),
        "qqqqq9": trace("qqqqq9", stay(0, 240, *q, BAD), typ="C42"),
        # Jammed hex, 4 h: everyone bad, including a long flight -> kept (v1 would have dropped it)
        "jjjjj1": trace("jjjjj1", stay(0, 240, *j, BAD)),
        "jjjjj2": trace("jjjjj2", stay(0, 240, *j, BAD)),
        "jjjjj3": trace("jjjjj3", stay(0, 240, *j, BAD)),
        "jjjjj9": trace("jjjjj9", stay(0, 240, *j, BAD)),
        # Latching: degraded in the jammed hex, then still bad 1,800 km away among healthy aircraft until the trace ends
        "lllll1": trace("lllll1", stay(0, 30, *j, BAD) + stay(1800, 60, *pp, BAD)),
        "ppppp1": trace("ppppp1", stay(0, 120, *pp, GOOD)),
        "ppppp2": trace("ppppp2", stay(0, 120, *pp, GOOD)),
        "ppppp3": trace("ppppp3", stay(0, 120, *pp, GOOD)),
        # Post-exposure, intermittent: degraded in the jammed hex, later flipping bad/good among healthy aircraft
        "iiiii1": trace("iiiii1", stay(0, 30, *j, BAD) + flip(1800, 60, *rr), typ="A359"),
        "rrrrr1": trace("rrrrr1", stay(0, 120, *rr, GOOD)),
        "rrrrr2": trace("rrrrr2", stay(0, 120, *rr, GOOD)),
        "rrrrr3": trace("rrrrr3", stay(0, 120, *rr, GOOD)),
        # Edge of interference: 3 bad reports of 20 -> not in bad_nacp (under 50%), but in bad_nacp_any
        "eeeee1": trace("eeeee1", stay(0, 3, 45.0, 15.0, BAD) + stay(180, 17, 45.0, 15.0, GOOD)),
        "eeeee2": trace("eeeee2", stay(0, 20, 45.0, 15.0, GOOD)),
        # Lone faulty aircraft with no peers: kept, and the GPSJam formula keeps its hex at score 0
        "ddddd1": trace("ddddd1", stay(0, 300, 40.0, -100.0, BAD)),
    }
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tf:
        hm = tarfile.TarInfo("./heatmap/00.bin.ttf"); hm.size = 3
        tf.addfile(hm, io.BytesIO(b"xyz"))
        for icao, d in traces.items():
            data = gzip.compress(json.dumps(d).encode())
            ti = tarfile.TarInfo(f"./traces/{icao[-2:]}/trace_full_{icao}.json"); ti.size = len(data)
            tf.addfile(ti, io.BytesIO(data))
    raw = buf.getvalue()
    stem = f"v{day.replace('-', '.')}-planes-readsb-prod-0.tar"
    half = len(raw) // 2 + 7  # split mid-member, like GitHub release parts
    open(os.path.join(folder, stem + ".aa"), "wb").write(raw[:half])
    open(os.path.join(folder, stem + ".ab"), "wb").write(raw[half:])
    open(os.path.join(folder, stem), "wb").write(raw[: len(raw) // 3])  # truncated whole copy: must be ignored
    return raw


def near(rows, lat, lon):
    return [r for r in rows if abs(r["lat"] - lat) < 0.3 and abs(r["lon"] - lon) < 0.3]


def test_archive_without_aircraft_fails_the_day():
    """A whole, readable archive that holds no aircraft stops the day: it must not be published as a day with 0 aircraft."""
    tmp = tempfile.mkdtemp()
    try:
        tarfile.open(os.path.join(tmp, "v2025.10.16-planes-readsb-prod-0.tar.aa"), "w").close()
        for reading in ("carried", "near"):
            out = os.path.join(tmp, reading)
            os.makedirs(out)
            try:
                P.run("2025-10-16", tmp, out, workers=1, reading=reading)
            except ValueError as e:
                assert "no usable aircraft" in str(e), e
            else:
                raise AssertionError(f"{reading}: a day with no aircraft was accepted")
            assert os.listdir(out) == [], os.listdir(out)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_day():
    import hashlib, pyarrow.parquet as pq
    tmp = tempfile.mkdtemp()
    try:
        raw = build_day(tmp, "2025-10-16")
        out = os.path.join(tmp, "out")
        s = P.run("2025-10-16", tmp, out, workers=2, reading="carried")     # the traces carry NACp once: test_reading_rules has the near rule
        assert s["input_sha256"] == hashlib.sha256(raw).hexdigest() and s["input_bytes"] == len(raw), "hash of the joined parts"
        assert s["files"] == 29 and s["non_icao"] == 1, s
        assert s["avionics_suspects"] == 1 and s["avionics_suspect_centroids"][0][3] == "C42", s["avionics_suspect_centroids"]
        d = pq.read_table(os.path.join(out, "2025-10-16.parquet")).to_pylist()
        (b,) = near(d, 55.0, 20.0)
        assert (b["aircraft"], b["bad_nacp"], b["bad_nic"], b["bad_acc10"]) == (5, 1, 1, 3), b
        assert b["score"] == 0.0 and b["score_acc10"] == 40.0, "GPSJam formula subtracts one bad aircraft"
        assert (b["capable"], b["cap_bad_acc10"]) == (3, 1), ("capable = reported NACp >= 10 at least once", b)
        (q,) = near(d, 50.0, 10.0)
        assert (q["aircraft"], q["bad_nacp"]) == (3, 0), ("faulty avionics dropped", q)
        (jm,) = near(d, 59.3, 28.0)
        assert (jm["aircraft"], jm["bad_nacp"], jm["score"], jm["latched"]) == (6, 6, 83.33, 0), ("jammed flights kept, live", jm)
        (lp,) = near(d, 48.0, 2.0)
        assert (lp["aircraft"], lp["bad_nacp"], lp["latched"], lp["bad_nacp_live"], lp["score_live"]) == (4, 1, 1, 0, 0.0), ("latched", lp)
        (ri,) = near(d, 46.0, 6.0)
        assert (ri["aircraft"], ri["bad_nacp"], ri["latched"], ri["bad_nacp_live"]) == (4, 1, 1, 0), ("intermittent post-exposure", ri)
        assert s["latching"]["latched_aircraft"] == 2 and s["latching"]["latch_onset_regions_res2"][0][3] == 2, s["latching"]
        assert s["latching"]["post_exposure_types"] == {"A320": 1, "A359": 1}, s["latching"]["post_exposure_types"]
        assert s["type_counts_all"]["A359"] == 1
        (ed,) = near(d, 45.0, 15.0)
        assert (ed["aircraft"], ed["bad_nacp"], ed["bad_nacp_any"]) == (2, 0, 1), ("any gross-bad report", ed)
        assert (b["bad_nacp_any"], jm["bad_nacp_any"], q["bad_nacp_any"]) == (1, 6, 0), (b, jm, q)
        (lone,) = near(d, 40.0, -100.0)
        assert (lone["aircraft"], lone["bad_nacp"], lone["score"]) == (1, 1, 0.0), lone
        h = pq.read_table(os.path.join(out, "2025-10-16.hourly.parquet")).to_pylist()
        jh = sorted(r["hour"] for r in h if r["h3"] == jm["h3"])
        assert jh == [0, 1, 2, 3] and [r["bad_nacp"] for r in sorted(h, key=lambda r: r["hour"]) if r["h3"] == jm["h3"]] == [6, 4, 4, 4], jh
        assert max(r["hour"] for r in h) == 4 and min(r["hour"] for r in h) == 0, "300-min lone flight spans hours 0-4"
        m = pq.read_table(os.path.join(out, "2025-10-16.minute.parquet")).to_pylist()
        jm_min = [r for r in m if r["h3"] == jm["h3"]]
        assert len(jm_min) == 240 and all(r["bad_nacp"] == (6 if r["minute"] < 30 else 4) and r["latched"] == 0 for r in jm_min), "jammed minutes"
        ri_min = [r for r in m if r["h3"] == ri["h3"]]
        assert len(ri_min) == 30 and all(r["latched"] == 1 for r in ri_min), "intermittent post-exposure minutes"
        lp_min = [r for r in m if r["h3"] == lp["h3"]]
        assert len(lp_min) == 60 and all(r["bad_nacp"] == 1 and r["latched"] == 1 for r in lp_min), "latched minutes"
        q_cell = q["h3"]
        assert not [r for r in m if r["h3"] == q_cell], "dropped suspect leaves no bad minutes"
        assert json.load(open(os.path.join(out, "2025-10-16.summary.json")))["method_version"] == P.VERSIONS["carried"]
    finally:
        shutil.rmtree(tmp)


def test_heavy_apart():
    """--heavy-apart (v1.5): A350/A380 gross-bad hex-hours count only when other peers are bad too."""
    import h3
    hx = [h3.str_to_int(h3.latlng_to_cell(50.0 + k, 10.0, P.RES)) for k in range(4)]
    bad, good = [10, 10, 10, 10], [10, 0, 0, 0]

    def rec(typ, cells_bad):
        cells = {(h, 3): list(bad if b else good) for h, b in cells_bad}
        bad_minutes = sorted((h, 3 * 60 + 5) for h, b in cells_bad if b)
        return cells, (10 * len(cells), 10 * sum(b for _, b in cells_bad), 0.0, 0.0, 0, 3600, typ, True), bad_minutes

    recs = [
        rec("A359", [(hx[0], 1)]), rec("B738", [(hx[0], 0)]), rec("A320", [(hx[0], 0)]), rec("A321", [(hx[0], 0)]),   # isolated
        rec("A359", [(hx[1], 1)]), rec("B738", [(hx[1], 1)]), rec("A320", [(hx[1], 1)]), rec("A321", [(hx[1], 0)]),   # corroborated
        rec("A359", [(hx[2], 1)]), rec("A388", [(hx[2], 1)]), rec("B738", [(hx[2], 0)]), rec("A320", [(hx[2], 0)]),   # heavies only
        rec("A35K", [(hx[3], 1)]),                                                                                    # no peers
    ]
    tot = P.hex_hour_totals(recs, P.HEAVY_TYPES)
    apart_strict, diag_strict = P.heavy_apart_cells(recs, tot, "apart")
    assert apart_strict[12] == {(hx[3], 3)} and diag_strict["apart_peers_unjudged"] == 1, diag_strict
    apart, diag = P.heavy_apart_cells(recs, tot)          # default: too few other aircraft to judge -> kept
    assert apart[0] == {(hx[0], 3)} and apart[4] == set(), apart
    assert apart[8] == {(hx[2], 3)} and apart[9] == {(hx[2], 3)}, "A350 and A380 must not vouch for each other"
    assert apart[12] == set() and diag["kept_unjudged_hex_hours"] == 1, diag
    assert diag["apart_hex_hours"] == 3 and diag["kept_corroborated_hex_hours"] == 1, diag
    # heavies must not dilute others: two other aircraft, both bad, with three heavies present -> corroborated
    dil = [rec("A359", [(hx[0], 1)]), rec("A359", [(hx[0], 1)]), rec("A388", [(hx[0], 0)]),
           rec("B738", [(hx[0], 1)]), rec("A320", [(hx[0], 1)])]
    a2, d2 = P.heavy_apart_cells(dil, P.hex_hour_totals(dil, P.HEAVY_TYPES))
    assert a2[0] == set() and a2[1] == set() and d2["kept_corroborated_hex_hours"] == 2, d2
    # "any": one bad other aircraft among five corroborates; "share" needs 25% of them, and 1 of 5 is 20%
    one = [rec("A359", [(hx[0], 1)]), rec("B738", [(hx[0], 1)]), rec("A320", [(hx[0], 0)]),
           rec("A321", [(hx[0], 0)]), rec("A20N", [(hx[0], 0)]), rec("B38M", [(hx[0], 0)])]
    t1 = P.hex_hour_totals(one, P.HEAVY_TYPES)
    assert P.heavy_apart_cells(one, t1, "keep", "any")[0][0] == set()
    assert P.heavy_apart_cells(one, t1, "keep", "share")[0][0] == {(hx[0], 3)}   # 1 of 5 = 20% < 25%
    # "ring": a lone A350 is judged on its neighbours (ring 1, same hour)
    nb = h3.str_to_int(h3.grid_disk(h3.int_to_str(hx[3]), 1)[1])
    lone = [rec("A35K", [(hx[3], 1)]), rec("B738", [(nb, 0)]), rec("A320", [(nb, 0)])]
    tl = P.hex_hour_totals(lone, P.HEAVY_TYPES)
    assert P.heavy_apart_cells(lone, tl, "keep")[0][0] == set()
    ar, dr = P.heavy_apart_cells(lone, tl, "ring")
    assert ar[0] == {(hx[3], 3)} and dr["judged_on_ring"] == 1, dr
    latched = [set() for _ in recs]
    daily, hourly, minute = P.aggregate(recs, set(), latched, apart_strict)
    d = {h: daily[h] for h in hx}
    # [aircraft, gross, nic, acc, capable, cap acc-bad, latched, live gross, heavy apart]
    assert d[hx[0]][1] == 1 and d[hx[0]][7] == 0 and d[hx[0]][8] == 1, d[hx[0]]
    assert d[hx[1]][1] == 3 and d[hx[1]][7] == 3 and d[hx[1]][8] == 0, d[hx[1]]
    assert d[hx[2]][1] == 2 and d[hx[2]][7] == 0 and d[hx[2]][8] == 2, d[hx[2]]
    # minute: [gross-bad, latched, heavy apart, heavy live]
    assert minute[(hx[2], 185)] == [2, 0, 2, 0] and minute[(hx[1], 185)] == [3, 0, 0, 1], minute
    assert d[hx[1]][9] == 1 and d[hx[2]][9] == 0 and d[hx[0]][9] == 0, (d[hx[1]], d[hx[2]])   # heavy_live
    # without the option nothing is set apart and the bad counts are v1.4's
    daily14, _, minute14 = P.aggregate(recs, set(), latched)
    assert daily14[hx[0]][7] == 1 and daily14[hx[0]][8] == 0 and minute14[(hx[2], 185)] == [2, 0, 0, 2]
    assert daily14[hx[0]][9] == 1 and daily14[hx[1]][9] == 1   # v1.4: every live A350/A380 counts in heavy_live
    assert P.hex_hour_totals(recs)[(hx[2], 3)] == [4, 2] and tot[(hx[2], 3)] == [2, 0]
    # distinct aircraft per res-2 region-hour (event-floor test, 16 Nov 2026): one aircraft bad in three res-4 cells of
    # one region counts three times in the hourly table and once here
    reg = h3.latlng_to_cell(50.0, 10.0, 2)
    kids = [h3.str_to_int(c) for c in sorted(h3.cell_to_children(reg, P.RES))[:3]]
    one = [rec("A359", [(k, 1) for k in kids]), rec("B738", [(kids[0], 0)])]
    _, hourly1, _ = P.aggregate(one, set(), [set(), set()])
    assert sum(hourly1[(k, 3)][7] for k in kids) == 3
    rh = P.region_hour_counts(one, set(), [set(), set()])
    assert rh[(reg, 3)] == [2, 1, 1], rh
    assert P.region_hour_counts(one, set(), [{(k, 3) for k in kids}, set()])[(reg, 3)] == [2, 0, 0]   # latched: not live
    assert P.region_hour_counts(one, {0}, [set(), set()])[(reg, 3)] == [1, 0, 0]          # dropped suspect


def test_position_loss():
    """--position-loss: core tables identical to a run without it; loss tables count ADS-B / MLAT-only aircraft per hex."""
    import pyarrow.parquet as pq
    import h3
    tmp = tempfile.mkdtemp()
    try:
        build_day(tmp, "2025-10-16")
        off, on = os.path.join(tmp, "off"), os.path.join(tmp, "on")
        s_off = P.run("2025-10-16", tmp, off, workers=2, reading="carried")
        s_on = P.run("2025-10-16", tmp, on, workers=2, position_loss=True, reading="carried")
        for name in ("2025-10-16.parquet", "2025-10-16.hourly.parquet", "2025-10-16.minute.parquet"):
            assert pq.read_table(os.path.join(off, name)).equals(pq.read_table(os.path.join(on, name))), name
        assert "position_loss" not in s_off and not os.path.exists(os.path.join(off, "2025-10-16.loss.parquet"))
        skip = {"seconds", "seconds_read", "position_loss"}
        assert {k: v for k, v in s_off.items() if k not in skip} == {k: v for k, v in s_on.items() if k not in skip}
        pl = s_on["position_loss"]
        assert pl["version"] == P.PL_VERSION and pl["min_alt_ft"] == 10000, pl
        b = h3.latlng_to_cell(55.0, 20.0, 4)
        hh = {(r["h3"], r["hour"]): r for r in pq.read_table(os.path.join(on, "2025-10-16.loss.parquet")).to_pylist()}
        # Baltic hex, hour 0: five ADS-B v2 aircraft, one ADS-B v0 (any version counts as sending positions), one MLAT-only;
        # the ground, next-day and non-ICAO traces don't count
        r = hh[(b, 0)]
        assert (r["heard"], r["adsb"], r["mlat_only"], r["mlat_any"]) == (7, 6, 1, 1), r
        dd = {r["h3"]: r for r in pq.read_table(os.path.join(on, "2025-10-16.loss_daily.parquet")).to_pylist()}
        assert (dd[b]["heard"], dd[b]["adsb"], dd[b]["mlat_only"]) == (7, 6, 1) and abs(dd[b]["lat"] - 55.0) < 0.3, dd[b]
        lone = h3.latlng_to_cell(40.0, -100.0, 4)
        assert (dd[lone]["heard"], dd[lone]["mlat_only"]) == (1, 0)
        assert pl["aircraft_hexes_mlat_only"] == 1 and pl["hexes"] == len(dd)
        # flags for one trace: below 10,000 ft ignored; ADS-B and MLAT in the same hex-hour give both bits
        d = trace("eeeee1", [(0, 55.0, 20.0, 35000, GOOD), (60, 55.0, 20.0, 5000, None)], kind="adsb_icao")
        d["trace"].append([120, 55.0, 20.0, 35000, 450.0, 90.0, 0, 0, None, "mlat", 35000, None, None, None])
        f = P.position_flags(d, DAY0)
        assert f == {(h3.str_to_int(b), 0): 3}, f
    finally:
        shutil.rmtree(tmp)


def test_reading_rules():
    """The two reading rules: the carried set is untouched; the near one grades a report only by a reading within a minute of it."""
    import h3
    import pyarrow.parquet as pq
    # one record: severe at 0 s, silent for an hour, then a report 20 s before a good reading, then nothing for 10 minutes
    far, late = (52.0, 13.0), (45.0, 0.0)
    d = trace("fffff1", [(0, 50.0, 10.0, 35000, BAD), (40, 50.0, 10.0, 35000, None), (3600, *far, 35000, None),
                         (3620, *far, 35000, GOOD), (3640, *far, 35000, None), (4300, *late, 35000, None)])
    H = lambda p: h3.str_to_int(h3.latlng_to_cell(*p, 4))
    f = {}
    cells, meta, _ = P.score_trace(json.dumps(d).encode(), DAY0, None, f)
    assert cells == P.score_trace(json.dumps(d).encode(), DAY0)[0]                       # the main record doesn't change
    assert cells[(H(far), 1)][P.R] == 2 and cells[(H(far), 1)][P.G] == 1, cells          # the hour-old severe value counts
    fc, fm, _ = f["rec"]
    assert fc[(H((50.0, 10.0)), 0)] == [2, 2, 2, 2] and fc[(H(far), 1)] == [2, 0, 0, 0], fc    # the next value replaces it
    assert f["unknown"] == {H(late)} and (H(late), 1) not in fc and fm[0] == meta[0] - 1 == 4, (f["unknown"], fm)
    c = f["check"]
    assert c["0-1 min"][:2] == [3, 2] and c["over 30 min"] == [1, 1, 1, 0, 0, 0] and c["5-15 min"][0] == 1, c
    assert P.reading_near([(0, 7), (100, 9)], 1, 61) == 9 and P.reading_near([(0, 7), (100, 9)], 1, 60) == 7
    assert P.reading_near([(0, 7), (200, 9)], 1, 100) is None and P.reading_near([(0, 7)], 1, 61) is None
    # after a break: old severe, first reading severe, next one good
    b = P.reading_check([(0, 0), (500, 0), (530, 10)], [], 0, 86400)["after_break"]
    assert b == [1, 1, 0, 0, 1, 1], b
    # a whole day: every aircraft-hex of the main set is either graded or unknown in the second (apart from suspects)
    tmp = tempfile.mkdtemp()
    try:
        build_day(tmp, "2025-10-16")
        off, on, fresh = (os.path.join(tmp, x) for x in ("off", "on", "fresh"))
        P.run("2025-10-16", tmp, off, workers=2, reading="carried")
        s = P.run("2025-10-16", tmp, on, workers=2, position_loss=True, reading="carried", other_out=fresh)
        for name in ("2025-10-16.parquet", "2025-10-16.hourly.parquet", "2025-10-16.minute.parquet", "2025-10-16.region_hourly.parquet"):
            assert pq.read_table(os.path.join(off, name)).equals(pq.read_table(os.path.join(on, name))), name
        assert "reading_age" not in s and s["method_version"] == "1.4" and s["method"]["reading_rule"] == "carried"
        s1 = json.load(open(os.path.join(fresh, "2025-10-16.summary.json")))
        assert s1["method_version"] == "1.6" and s1["method"]["reading_max_s"] == 60 and s1["reading_age"]["max_s"] == 60, s1
        main = {r["h3"]: r["aircraft"] for r in pq.read_table(os.path.join(on, "2025-10-16.parquet")).to_pylist()}
        got = {r["h3"]: r["aircraft"] for r in pq.read_table(os.path.join(fresh, "2025-10-16.parquet")).to_pylist()}
        unk = {r["h3"]: r["unknown"] for r in pq.read_table(os.path.join(fresh, "2025-10-16.unknown.parquet")).to_pylist()}
        if s["avionics_suspects"] == s1["avionics_suspects"]:
            assert {k: got.get(k, 0) + unk.get(k, 0) for k in set(got) | set(unk)} == main, (main, got, unk)
        # the near rule as the main set, alone and with the other rule beside it: the same tables either way
        near, old = os.path.join(tmp, "near"), os.path.join(tmp, "old")
        s2 = P.run("2025-10-16", tmp, near, workers=2, position_loss=True)       # the default rule
        assert P.READING == "near" and s2["method_version"] == "1.6" and s2["position_loss"] == s["position_loss"], s2
        P.run("2025-10-16", tmp, near + "2", workers=2, reading="near", other_out=old)
        for name in ("parquet", "hourly.parquet", "minute.parquet", "region_hourly.parquet", "unknown.parquet"):
            t = pq.read_table(os.path.join(fresh, f"2025-10-16.{name}"))
            assert t.equals(pq.read_table(os.path.join(near, f"2025-10-16.{name}"))) and t.equals(pq.read_table(os.path.join(near + "2", f"2025-10-16.{name}"))), name
            if name != "unknown.parquet":
                assert pq.read_table(os.path.join(old, f"2025-10-16.{name}")).equals(pq.read_table(os.path.join(off, f"2025-10-16.{name}"))), name
        assert not os.path.exists(os.path.join(old, "2025-10-16.unknown.parquet"))
        try:
            P.run("2025-10-16", tmp, on, workers=1, other_out=on)
        except ValueError:
            pass
        else:
            raise AssertionError("the second set may not overwrite the main one")
    finally:
        shutil.rmtree(tmp)


def test_short_read_fails_the_day():
    tmp = tempfile.mkdtemp()
    try:
        parts = [os.path.join(tmp, n) for n in ("a.tar.aa", "a.tar.ab")]
        for p in parts:
            with open(p, "wb") as f:
                f.write(b"x" * 1000)
        chain = P.Chain(parts)
        chain.readinto(bytearray(1000))                 # the reader stops after the first part
        try:
            P.check_input_read(chain, parts)
        except IOError as e:
            assert "1,000 of 2,000" in str(e), e
        else:
            raise AssertionError("a short read passed")
        chain.readinto(bytearray(1000))
        assert P.check_input_read(chain, parts) == 2000
        chain.f.close()
    finally:
        shutil.rmtree(tmp)


def test_damaged_stretch_is_skipped_and_recorded():
    import io, tarfile
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.USTAR_FORMAT) as tf:
        for i in range(3):
            data = f"trace {i}".encode()
            ti = tarfile.TarInfo(f"./traces/0{i}/trace_full_a0000{i}.json")
            ti.size = len(data)
            tf.addfile(ti, io.BytesIO(data))
    raw = bytearray(buf.getvalue())
    raw[1024:1536] = b"\xff" * 512                   # the second member's header, made unreadable
    skipped = {}
    got = [f for b, _ in P.batches(io.BytesIO(bytes(raw)), 0, skipped) for f in b]
    assert got == [b"trace 0", b"trace 2"], got
    assert skipped["stretches"] == 1 and skipped["bytes"] == 1024 and skipped["at"] == [[1024, 1024]], skipped


def test_repeated_trace_is_read_once():
    import io, tarfile
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.USTAR_FORMAT) as tf:
        for name, data in (("a00000", b"one"), ("a00001", b"two"), ("a00002", b"six"), ("a00000", b"one"), ("a00001", b"TWO"),
                           ("a00003", b"ten")):
            ti = tarfile.TarInfo(f"./traces/{name[-2:]}/trace_full_{name}.json")
            ti.size = len(data)
            tf.addfile(ti, io.BytesIO(data))
    raw = bytearray(buf.getvalue())
    raw[2048:2560] = b"\xff" * 512                   # the third member's header; the list starts again after it
    skipped = {}
    got = [f for b, _ in P.batches(io.BytesIO(bytes(raw)), 0, skipped) for f in b]
    assert got == [b"one", b"two", b"ten"], got
    assert skipped["repeated"] == 2 and skipped["repeated_differ"] == 1 and skipped["stretches"] == 1, skipped
    assert [f for b, _ in P.batches(io.BytesIO(bytes(raw)), 0) for f in b] == got


if __name__ == "__main__":
    test_repeated_trace_is_read_once()
    print("PASS test_repeated_trace_is_read_once")
    test_damaged_stretch_is_skipped_and_recorded()
    print("PASS test_damaged_stretch_is_skipped_and_recorded")
    test_short_read_fails_the_day()
    print("PASS test_short_read_fails_the_day")
    test_archive_without_aircraft_fails_the_day()
    print("PASS test_archive_without_aircraft_fails_the_day")
    test_day()
    print("PASS test_day")
    test_heavy_apart()
    print("PASS test_heavy_apart")
    test_position_loss()
    print("PASS test_position_loss")
    test_reading_rules()
    print("PASS test_reading_rules")
