"""Local K estimates (tools/swx_localk.py) on made-up and recorded-shape data. Run as a plain script: python tests/test_swx_localk.py"""
import json
import os
import sys
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import swx_localk as L  # noqa: E402

D = date(2025, 8, 12)
T0 = datetime(2025, 8, 12, tzinfo=timezone.utc)

# the K table: bounds at K9 = 1500 nT
for nt, k in [(0, 0), (14.9, 0), (15, 1), (59.9, 2), (60, 3), (209, 4), (210, 5), (359.9, 5), (360, 6), (599, 6), (600, 7),
              (989, 7), (990, 8), (1499, 8), (1500, 9), (3000, 9)]:
    assert L.k_from_range(nt) == k, (nt, k)

# image file: header with three stations in the order KEV, TRO, SOD; one minute missing marker; matched by position
head = "   0  0  0  0  0  0      69.76   27.01     0     69.66   18.94     0     67.37   26.63     0  \n"
lines = [head]
for m in range(1440):
    t = T0 + timedelta(minutes=m)
    tro_x = 10000.0 + (300.0 if 190 <= m < 200 else 0.0)        # a 300 nT excursion in block 1 (03-06Z)
    kev_x = 99999.9 if m == 5 else 10000.0
    lines.append("%d %02d %02d %02d %02d 00  %8.1f %7.1f %8.1f  %8.1f %7.1f %8.1f  %8.1f %7.1f %8.1f\n"
                 % (t.year, t.month, t.day, t.hour, t.minute, kev_x, 2000.0, 50000.0, tro_x, 1500.0, 50000.0, 11000.0, 2700.0, 52000.0))
s = L.parse_image("".join(lines))
assert set(s) == {"KEV", "TRO", "SOD"} and len(s["TRO"]) == 1440 and len(s["KEV"]) == 1439
b = L.blocks(s["TRO"], D)
assert len(b) == 8 and b[1]["range_nt"] == 300.0 and b[1]["k_est"] == 5 and b[0]["k_est"] == 0
assert L.blocks(s["SOD"], D)[1]["k_est"] == 0

# too few minutes in a block: no estimate
thin = {t: v for t, v in s["TRO"].items() if not (T0 + timedelta(hours=6) <= t < T0 + timedelta(hours=6, minutes=30))}
b = L.blocks(thin, D)
assert b[2]["k_est"] is None and b[2]["minutes"] == 150 and b[3]["k_est"] == 0

# BGS json parsing, nulls dropped
j = json.dumps({"datetime": ["2025-08-12T00:00:00.000Z", "2025-08-12T00:01:00.000Z"], "X": [11000.0, None], "Y": [2700.0, 2700.0]})
assert list(L.parse_bgs(j).values()) == [(11000.0, 2700.0)]

# day_rows: IMAGE has nothing -> Sodankyla from BGS, marked provisional; TRO and KEV missing with a reason
bgs = json.dumps({"datetime": [(T0 + timedelta(minutes=m)).strftime("%Y-%m-%dT%H:%M:00.000Z") for m in range(1440)],
                  "X": [11000.0 + (300.0 if 200 <= m < 210 else 0.0) for m in range(1440)], "Y": [2700.0] * 1440})


def fake(url, **_):
    if "space.fmi.fi" in url:
        return b"No data for specified date : 2025081200"
    return bgs.encode()


got, why = L.day_rows(D, get=fake)
assert list(got) == ["SOD"] and got["SOD"][1]["provisional"] and got["SOD"][1]["k_est"] == 5 and got["SOD"][1]["source"] == "bgs"
assert "IMAGE" in why and "TRO" in why and "KEV" in why

# merge: Kp beside the block, old days kept, days past KEEP_DAYS dropped, same day replaced
kp = {"2025-08-12T03:00Z": {"kp": 3.0, "definitive": True}}
old = {"days": {"2025-08-11": {"blocks": [], "missing": {}}, "2025-06-01": {"blocks": [], "missing": {}}}}
body = L.merge(old, D, got, why, kp, "2025-08-13T00:00Z")
assert list(body["days"]) == ["2025-08-11", "2025-08-12"]
r = [x for x in body["days"]["2025-08-12"]["blocks"] if x["start"] == "2025-08-12T03:00Z"][0]
assert r["kp"] == 3.0 and r["storm_level"] is True and r["provisional"] is True and r["station"] == "SOD"
assert any("IMAGE" in c for c in body["credit"]) and any("Kp" in c for c in body["credit"])
print("ok")
