#!/usr/bin/env python3
"""Offline checks of tools/swarm_rfi.py: file listing, day selection, the zip, RINEX and SP3 readers, and the map."""
import datetime as dt
import io
import os
import sys
import zipfile

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import swarm_rfi as S  # noqa: E402

U = lambda *a: dt.datetime(*a, tzinfo=dt.timezone.utc)


def rec(name):
    return {"name": name, "size": 5, "mtime": 1}


# listing: other products and junk are left out, the times and version are read, oldest first
L = S.parse_listing({"results": [
    rec("SW_OPER_GPSA_RO_1B_20260102T000004_20260102T235954_0602.ZIP"),
    rec("SW_OPER_GPSA_RO_1B_20260101T000004_20260101T235954_0601.ZIP"),
    rec("SW_OPER_GPSA_RO_1B_20260101T000004_20260101T235954_0602.ZIP"),
    rec("SW_OPER_GPSANAV_1B_20260101T000004_20260101T235954_0602.ZIP"), rec("readme.txt")]})
assert [f["version"] for f in L] == ["0601", "0602", "0602"], L
assert L[0]["start"] == U(2026, 1, 1, 0, 0, 4) and L[0]["sat"] == "A" and L[0]["kind"] == "GPS"
one = S.for_day(L, dt.date(2026, 1, 1))
assert len(one) == 1 and one[0]["version"] == "0602", "the newest version of the day's one file"

# fast files run across midnight: every file that touches the day, in order; a file ending seconds after midnight is out
F = S.parse_listing({"results": [
    rec("SW_FAST_GPSB_RO_1B_20260101T140000_20260102T000030_0602.ZIP"),
    rec("SW_FAST_GPSB_RO_1B_20260101T200000_20260102T061000_0602.ZIP"),
    rec("SW_FAST_GPSB_RO_1B_20260102T061000_20260102T122000_0602.ZIP"),
    rec("SW_FAST_GPSB_RO_1B_20260103T000000_20260103T061000_0602.ZIP")]})
assert [f["start"].hour for f in S.for_day(F, dt.date(2026, 1, 2))] == [20, 6]

# the product is the zip's file that is not the header
buf = io.BytesIO()
with zipfile.ZipFile(buf, "w") as z:
    z.writestr("X.HDR", "header")
    z.writestr("X.rnx", "one\ntwo")
assert S.product_lines(buf.getvalue()) == ["one", "two"]

# RINEX: the S1C column wherever it stands, GPS only, one second in five, blanks and zeros left out
val = lambda *v: "".join(f"{x:14.3f}  " if x is not None else " " * 16 for x in v)
RNX = [" " * 60 + "RINEX VERSION / TYPE", f"{'G    3 C1C L1C S1C':60s}SYS / # / OBS TYPES", " " * 60 + "END OF HEADER",
       "> 2026 01 01 00 00  5.0000000  0  3", "G01" + val(2e7, 1e8, 41.5), "G02" + val(2e7, 1e8, None),
       "E03" + val(2e7, 1e8, 44.0), "> 2026 01 01 00 00  6.0000000  0  1", "G01" + val(2e7, 1e8, 41.5),
       "> 2026 01 01 00 00 10.0000000  0  2", "G01" + val(2e7, 1e8, 40.25), "G07" + val(2e7, 1e8, 0.0)]
t, s, v = S.parse_links(RNX)
t0 = U(2026, 1, 1).timestamp()
assert list(t - t0) == [5.0, 10.0] and list(s) == ["G01", "G01"] and list(v) == [41.5, 40.25]

# SP3: km to m
ot, ox = S.parse_orbit(["*  2026  1  1  0  0  0.00000000", "PL47   1000.000000   2000.000000   -500.000000  0.0",
                        "*  2026  1  1  0  0  1.00000000", "PL47   1001.000000   2000.000000   -500.000000  0.0"])
assert list(ot - t0) == [0, 1] and list(ox[1]) == [1001000.0, 2000000.0, -500000.0]

# the map: a polar-orbiting satellite that loses 6 dB whenever it is within 1,500 km of one point
rng = np.random.default_rng(1)
n = 17280
tt = t0 + 5.0 * np.arange(n)
ph = 2 * np.pi * np.arange(n) * 5 / 5600.0
lat = np.degrees(np.arcsin(np.sin(ph) * np.sin(np.radians(87.4))))
lon = (np.degrees(np.arctan2(np.sin(ph) * np.cos(np.radians(87.4)), np.cos(ph))) - 5 * np.arange(n) * 360 / 86164 + 180) % 360 - 180
import cosmic2_rfi as C2  # noqa: E402
src = C2.unit_ll(50.0, 35.0)
near = C2.unit_ll(lat, lon) @ src > np.cos(1500 / 6371.0)
e = {"t": tt, "idx": rng.normal(0, 0.3, n) - 6.0 * near, "lat": lat, "lon": lon, "sat": np.ones(n, int)}
rows, nb, share = S.score_cells(e)
top = max(rows, key=lambda r: r["score"])
d = np.degrees(np.arccos(np.clip(C2.unit_ll(top["lat"], top["lon"]) @ src, -1, 1))) * 111.2
assert nb == n // 2 and 0.005 < share < 0.05 and top["score"] > 0.4 and d < 1000, (nb, share, top, d)
assert max(r["score"] for r in rows if r["lat"] < -20) < 0.05, "nothing in the other hemisphere"
# the added intermediate certificate leaves the certificate and host name checks on
c = S.tls()
assert c.verify_mode.name == "CERT_REQUIRED" and c.check_hostname
assert any("OV R36" in v for x in c.get_ca_certs() for part in x["subject"] for _, v in part)

print("test_swarm_rfi: OK")
