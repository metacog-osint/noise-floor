#!/usr/bin/env python3
"""otm_cars.py: how well cars know their own position, by area and hour, from OpenTrafficMap's daily captures.

OpenTrafficMap (opentrafficmap.org) records the 5.9 GHz messages that cars and roadside units broadcast (ITS-G5) and
posts them as one packet capture a day per message type. Cars send a CAM (Cooperative Awareness Message, ETSI
EN 302 637-2) up to ten times a second with their position and a 95% confidence ellipse. This file decodes the CAMs in
a `cam_car` capture and reduces a day to one row per H3 cell and UTC hour.

PRIVATE: the source states no terms (registry row opentrafficmap), so nothing made here is uploaded or published.
The product holds no vehicle identifier. The identifiers in the messages are pseudonyms that change; they are used in
memory to count cars and to pair consecutive messages, and are never written.

Columns of <day>.otm-cars.parquet, one row per (h3, hour_utc):
  messages       CAMs received with a position. The files don't name the receiver, so a CAM heard by two receivers
                 can be in a file twice: `distinct` counts each (pseudonym, message time) once, and every measure below
                 is taken over distinct messages.
  pseudonyms     distinct pseudonyms. A car changes pseudonym, so this is an upper bound on cars.
  with_ellipse   distinct messages that give a confidence ellipse (value 4095, unavailable, left out)
  median_ellipse_m  median semi-major axis; 40.94 stands for "out of range", more than 40.93 m
  n_30m, share_30m  messages at 30 m or worse, out of range included. About one car in seven always reports an
                 ellipse near 16 m, so no lower level is read as degraded.
  n_out_of_range, share_out_of_range   messages with the out-of-range value
  pseudonyms_30m distinct pseudonyms with at least one message at 30 m or worse
  pairs, snaps, snap_pseudonyms   consecutive messages of one pseudonym, and those where the position moved more than
                 SNAP_M at more than SNAP_MPS. Timed on the message's own clock: the capture clock stalls for seconds
                 at a time. A snap counts in the cell and hour of the message before it.
<day>.otm-cars-extract.parquet keeps what a new measure would most likely need once the capture is gone: each distinct
message at 30 m or worse (kind `poor`) and each snap (kind `snap`, with where it went, how far and in how long). Times are
whole seconds, positions are rounded to 0.001 degree (about 100 m), there is no identifier, and rows are in time and place
order so that their order doesn't group one car's messages.
<day>.otm-cars.json holds the day's counts, settings and credit line. It is written last, so it marks the day as done.

Messages positioned in or near the United States go to a table of their own, ../us/<day>.otm-cars-us.parquet and .json,
with `us` true in every row, and are left out of the main table. The test is a set of boxes that also take in parts of
Canada, Mexico and the sea, so it errs towards setting a message apart. Messages within TEST_DEG of 0, 0 come from test
units and are dropped and counted (`test_position`).

A source day runs on Europe/Vienna time, so it starts at 22:00 or 23:00 UTC the day before. A file runs a little past
the end of its day; those messages are left out and counted (`outside_day`), so each UTC hour is in one day's product
and days join without overlap.

  python tools/otm_cars.py data/otm/raw/2026-12-29/cam_car.pcap.gz --day 2026-12-29 --out data/otm/daily
"""
import argparse
import gzip
import json
import os
import struct
import sys
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import numpy as np

VERSION = "otm-cars-3"
CREDIT = "OpenTrafficMap (https://opentrafficmap.org)"
LICENCE = "none stated (checked 2026-12-31)"
SOURCE_ZONE = ZoneInfo("Europe/Vienna")
RES = 4                                  # the aircraft map's cell size
DEGRADED_CM, OUT_OF_RANGE, UNAVAILABLE = 3000, 4094, 4095
SNAP_M, SNAP_MPS, SNAP_MIN_S, SNAP_MAX_S = 300.0, 90.0, 0.05, 30.0
TEST_DEG = 0.1
US_BOXES = [                             # south, north, west, east
    (24.0, 49.5, -125.5, -66.5),         # the 48 states
    (51.0, 72.0, -180.0, -129.5), (51.0, 54.0, 172.0, 180.0),      # Alaska, and the Aleutians past 180
    (18.5, 29.0, -179.0, -154.0),        # Hawaii
    (17.5, 18.8, -68.0, -64.3),          # Puerto Rico and the US Virgin Islands
    (13.0, 21.0, 144.0, 147.0),          # Guam and the Northern Marianas
    (-15.0, -10.5, -171.5, -168.0)]      # American Samoa
MIN_DECODED = 0.9                        # a file that decodes worse than this has changed format: fail, don't publish
MAX_PACKET = 65535
LINKTYPE_80211 = 105
ITS_EPOCH_MS = 1072915200000             # 2004-01-01T00:00:00Z
LEAP_MS = 5000                           # TimestampIts counts the leap seconds since 2004 (five, none after 2016)
SNAP_HEADER = bytes.fromhex("aaaa030000008947")          # LLC/SNAP, EtherType GeoNetworking

DTYPE = np.dtype([("ts", "<f8"), ("mac", "<u8"), ("gn_tst", "<u4"), ("gdt", "<u2"), ("station_type", "u1"),
                  ("lat", "<i4"), ("lon", "<i8"), ("smaj", "<u2")])
REC = struct.Struct("<dQIHBiqH")              # lon: the 32-bit field can hold more than any longitude
assert REC.size == DTYPE.itemsize


class CaptureError(Exception):
    """The capture as a whole can't be read (not one odd packet)."""


def decode_packet(d):
    """(mac, gn_tst, gdt, station_type, lat, lon, smaj) of one 802.11 frame holding a CAM; ValueError or IndexError
    if it holds anything else. lat and lon in 1e-7 degrees, smaj in cm as sent (4094 out of range, 4095 unavailable)."""
    k = d.find(SNAP_HEADER, 0, 60)
    if k < 0:
        raise ValueError("no GeoNetworking header")
    g = k + 8
    nh = d[g] & 0x0F
    if nh == 2:                                           # secured: IEEE 1609.2 signed data around the payload
        s = g + 4
        if d[s] != 3 or d[s + 1] != 0x81 or d[s + 4] != 3 or d[s + 5] != 0x80:
            raise ValueError("security header layout")
        ln = d[s + 6]
        if ln < 0x80:
            c = s + 7
        elif ln in (0x81, 0x82):
            c = s + 7 + (ln - 0x80)
        else:
            raise ValueError("security header length")
    elif nh == 1:
        c = g + 4
    else:
        raise ValueError(f"basic header next {nh}")
    if d[c + 1] != 0x50:
        raise ValueError("not a single-hop broadcast")
    e = c + 8                                             # source position vector
    mac = int.from_bytes(d[e + 2:e + 8], "big")
    gn_tst = int.from_bytes(d[e + 8:e + 12], "big")
    b = e + 28                                            # BTP-B
    if (d[b] << 8) | d[b + 1] != 2001:
        raise ValueError("not the CAM port")
    m = b + 4                                             # ItsPduHeader, then the CAM in unaligned PER
    if d[m + 1] != 2:
        raise ValueError("not a CAM")
    body = d[m + 6:m + 31]
    if len(body) < 25:
        raise ValueError("short")
    x = int.from_bytes(body, "big")                       # 200 bits
    return (mac, gn_tst, x >> 184, (x >> 172) & 0xFF, ((x >> 141) & 0x7FFFFFFF) - 900000000,
            ((x >> 109) & 0xFFFFFFFF) - 1800000000, (x >> 97) & 0xFFF)


def decode_file(path):
    """All CAMs of a pcap.gz as a DTYPE table, with {"packets", "decoded", "skipped": {reason: n}}."""
    out, skipped, n = bytearray(), {}, 0
    pack, rec_header = REC.pack, struct.Struct("<IIII").unpack
    try:
        with gzip.open(path, "rb") as f:
            gh = f.read(24)
            if len(gh) < 24 or gh[:4] != bytes.fromhex("d4c3b2a1"):
                raise CaptureError(f"not a little-endian microsecond pcap: {gh[:4].hex()}")
            link = struct.unpack("<I", gh[20:24])[0] & 0x0FFFFFFF
            if link != LINKTYPE_80211:
                raise CaptureError(f"link type {link}, not {LINKTYPE_80211}")
            read = f.read
            while True:
                ph = read(16)
                if not ph:
                    break
                if len(ph) < 16:
                    raise CaptureError(f"cut short after {n} packets")
                sec, us, size, _ = rec_header(ph)
                if size > MAX_PACKET:
                    raise CaptureError(f"packet {n + 1} claims {size} bytes")
                d = read(size)
                if len(d) < size:
                    raise CaptureError(f"cut short in packet {n + 1}")
                n += 1
                try:
                    out += pack(sec + us / 1e6, *decode_packet(d))
                except (ValueError, IndexError) as ex:
                    why = str(ex) if isinstance(ex, ValueError) else "short"
                    skipped[why] = skipped.get(why, 0) + 1
    except (EOFError, gzip.BadGzipFile) as ex:
        raise CaptureError(f"damaged gzip after {n} packets: {ex}") from ex
    a = np.frombuffer(bytes(out), dtype=DTYPE)
    return a, {"packets": n, "decoded": len(a), "skipped": dict(sorted(skipped.items(), key=lambda kv: -kv[1])[:12])}


def _wrap(x, period):
    """x folded into [-period/2, period/2)."""
    return (x + period // 2) % period - period // 2


def message_ms(a):
    """When each car's position was true, in Unix milliseconds on the car's own clock. The CAM gives that time modulo
    65,536 ms (generationDeltaTime) and the packet header modulo 2^32 ms; the capture time only picks the cycle."""
    cap = np.round(a["ts"] * 1000).astype(np.int64) - ITS_EPOCH_MS + LEAP_MS
    gn = cap + _wrap(a["gn_tst"].astype(np.int64) - cap, 1 << 32)
    return gn + _wrap(a["gdt"].astype(np.int64) - gn, 1 << 16) + ITS_EPOCH_MS - LEAP_MS


def _cells(lat, lon):
    """H3 cell (as an integer) of each point. Looked up once per 0.001-degree square (about 100 m), by its centre."""
    import h3
    key = np.floor(lat * 1000).astype(np.int64) * 1000000 + np.floor(lon * 1000).astype(np.int64) + 180000
    u, inv = np.unique(key, return_inverse=True)
    la, lo = np.floor_divide(u, 1000000), u % 1000000 - 180000
    cell = np.array([h3.str_to_int(h3.latlng_to_cell((p + 0.5) / 1000, (q + 0.5) / 1000, RES))
                     for p, q in zip(la.tolist(), lo.tolist())], dtype=np.uint64)
    return cell[inv.ravel()] if len(cell) else np.zeros(0, np.uint64)


def _distinct_per(group, who, n):
    """How many distinct `who` each group number (0..n-1) has."""
    if not len(group):
        return np.zeros(n, np.int64)
    o = np.lexsort((who, group))
    g, w = group[o], who[o]
    first = np.concatenate(([True], (g[1:] != g[:-1]) | (w[1:] != w[:-1])))
    return np.bincount(g[first], minlength=n)


def day_bounds(day):
    """First and last moment of a source day, as Unix seconds (the end is not part of it)."""
    d = date.fromisoformat(day)
    return tuple(datetime(x.year, x.month, x.day, tzinfo=SOURCE_ZONE).timestamp() for x in (d, d + timedelta(days=1)))


def in_us(lat, lon):
    """True for each point (degrees) inside one of US_BOXES."""
    out = np.zeros(len(lat), bool)
    for s, n, w, e in US_BOXES:
        out |= (lat >= s) & (lat <= n) & (lon >= w) & (lon <= e)
    return out


def reduce_day(a, day):
    """The product's rows (list of dicts, sorted by hour then cell), the day's counts and the extract's rows, from a
    DTYPE table."""
    ok = (np.abs(a["lat"].astype(np.int64)) <= 900000000) & (np.abs(a["lon"].astype(np.int64)) <= 1800000000)
    start, end = day_bounds(day)
    inside = (a["ts"] >= start) & (a["ts"] < end)
    counts = {"outside_day": int((~inside).sum()), "no_position": int((inside & ~ok).sum())}
    a = a[ok & inside]
    lat, lon = a["lat"] / 1e7, a["lon"] / 1e7
    t = message_ms(a)
    cell = _cells(lat, lon)
    hour = (a["ts"] // 3600).astype(np.int64)             # capture time: a car's clock can be days off
    key = np.empty(len(a), dtype=[("hour", "<i8"), ("cell", "<u8")])
    key["hour"], key["cell"] = hour, cell
    groups, g = np.unique(key, return_inverse=True)
    g, n = g.ravel(), len(groups)
    messages = np.bincount(g, minlength=n)

    # one row per (pseudonym, message time), in time order within each pseudonym; the earliest capture of each is kept
    o = np.lexsort((a["ts"], t, a["mac"]))
    mac, tt = a["mac"][o], t[o]
    same = mac[1:] == mac[:-1]
    keep = np.concatenate(([True], ~(same & (tt[1:] == tt[:-1])))) if len(o) else np.zeros(0, bool)
    o = o[keep]
    mac, tt, la, lo, gg, smaj = a["mac"][o], t[o], lat[o], lon[o], g[o], a["smaj"][o].astype(np.int64)

    known = smaj != UNAVAILABLE
    bad = known & (smaj >= DEGRADED_CM)
    oor = smaj == OUT_OF_RANGE
    distinct = np.bincount(gg, minlength=n)
    with_ellipse = np.bincount(gg[known], minlength=n)
    n_30m = np.bincount(gg[bad], minlength=n)
    n_oor = np.bincount(gg[oor], minlength=n)
    pseud = _distinct_per(gg, mac, n)
    pseud_30m = _distinct_per(gg[bad], mac[bad], n)

    median = np.full(n, np.nan)
    ko = np.lexsort((smaj[known], gg[known]))
    ks, kg = smaj[known][ko], gg[known][ko]
    first = np.searchsorted(kg, np.arange(n))
    has = with_ellipse > 0
    lo_i, hi_i = first[has] + (with_ellipse[has] - 1) // 2, first[has] + with_ellipse[has] // 2
    median[has] = (ks[lo_i] + ks[hi_i]) / 200.0

    dt = (tt[1:] - tt[:-1]) / 1000.0
    pair = (mac[1:] == mac[:-1]) & (dt > SNAP_MIN_S) & (dt < SNAP_MAX_S)
    dist = np.hypot((la[1:] - la[:-1]) * 111320.0, (lo[1:] - lo[:-1]) * 111320.0 * np.cos(np.radians(la[:-1])))
    snap = pair & (dist > SNAP_M) & (dist > SNAP_MPS * dt)
    before = gg[:-1]
    pairs = np.bincount(before[pair], minlength=n)
    snaps = np.bincount(before[snap], minlength=n)
    snap_pseud = _distinct_per(before[snap], mac[:-1][snap], n)

    rows = []
    for i in range(n):
        k = int(with_ellipse[i])
        rows.append({
            "h3": f"{int(groups['cell'][i]):x}",
            "hour_utc": datetime.fromtimestamp(int(groups["hour"][i]) * 3600, timezone.utc),
            "messages": int(messages[i]), "distinct": int(distinct[i]), "pseudonyms": int(pseud[i]),
            "with_ellipse": k, "median_ellipse_m": round(float(median[i]), 2) if k else None,
            "n_30m": int(n_30m[i]), "share_30m": round(int(n_30m[i]) / k, 6) if k else None,
            "n_out_of_range": int(n_oor[i]), "share_out_of_range": round(int(n_oor[i]) / k, 6) if k else None,
            "pseudonyms_30m": int(pseud_30m[i]), "pairs": int(pairs[i]), "snaps": int(snaps[i]),
            "snap_pseudonyms": int(snap_pseud[i])})
    sec, cm = (a["ts"][o] // 1).astype(np.int64), [None if v == UNAVAILABLE else v / 100 for v in smaj.tolist()]
    at = lambda i: (round(float(la[i]), 3), round(float(lo[i]), 3))
    blank = dict.fromkeys(EXTRACT_COLUMNS)
    extract = [{**blank, "kind": "poor", "time_utc": int(sec[i]), "lat": at(i)[0], "lon": at(i)[1], "ellipse_m": cm[i]}
               for i in np.flatnonzero(bad).tolist()]
    extract += [{**blank, "kind": "snap", "time_utc": int(sec[i]), "lat": at(i)[0], "lon": at(i)[1], "ellipse_m": cm[i],
                 "to_lat": at(i + 1)[0], "to_lon": at(i + 1)[1], "to_ellipse_m": cm[i + 1],
                 "seconds": round(float(dt[i]), 3), "metres": round(float(dist[i]))}
                for i in np.flatnonzero(snap).tolist()]
    extract.sort(key=lambda r: (r["time_utc"], r["lat"], r["lon"], r["kind"], r["ellipse_m"] or 0))
    counts.update(extract_rows=len(extract), messages=int(messages.sum()), distinct=int(distinct.sum()), pseudonyms=len(np.unique(mac)),
                  with_ellipse=int(with_ellipse.sum()), n_30m=int(n_30m.sum()), n_out_of_range=int(n_oor.sum()),
                  pairs=int(pairs.sum()), snaps=int(snaps.sum()),
                  cells=len(np.unique(groups["cell"])), hours=len(np.unique(groups["hour"])), rows=n)
    return rows, counts, extract


def schema(us=False):
    import pyarrow as pa
    ints = {"messages", "distinct", "pseudonyms", "with_ellipse", "n_30m", "n_out_of_range", "pseudonyms_30m",
            "pairs", "snaps", "snap_pseudonyms"}
    order = ["h3", "hour_utc", "messages", "distinct", "pseudonyms", "with_ellipse", "median_ellipse_m", "n_30m",
             "share_30m", "n_out_of_range", "share_out_of_range", "pseudonyms_30m", "pairs", "snaps", "snap_pseudonyms"]
    kinds = {"h3": pa.string(), "hour_utc": pa.timestamp("s", tz="UTC")}
    fields = [(c, pa.int64() if c in ints else kinds.get(c, pa.float64())) for c in order]
    return pa.schema(fields + ([("us", pa.bool_())] if us else []))


EXTRACT_COLUMNS = ("kind", "time_utc", "lat", "lon", "ellipse_m", "to_lat", "to_lon", "to_ellipse_m", "seconds", "metres")


def extract_schema():
    import pyarrow as pa
    kinds = {"kind": pa.string(), "time_utc": pa.timestamp("s", tz="UTC")}
    return pa.schema([(c, kinds.get(c, pa.float64())) for c in EXTRACT_COLUMNS])


def extract_path(table):
    return table[:-len(".parquet")] + "-extract.parquet"


def paths(out_dir, day):
    return (os.path.join(out_dir, f"{day}.otm-cars.parquet"), os.path.join(out_dir, f"{day}.otm-cars.json"))


def us_paths(out_dir, day):
    base = os.path.join(os.path.dirname(os.path.abspath(out_dir)), "us", f"{day}.otm-cars-us")
    return base + ".parquet", base + ".json"


def done(out_dir, day):
    """True when the day's product exists in this version."""
    table, meta = paths(out_dir, day)
    try:
        with open(meta, encoding="utf-8") as f:
            return json.load(f).get("version") == VERSION and os.path.exists(table)
    except (OSError, ValueError):
        return False


def complete(out_dir, day):
    """"" when the day's product can be read back in full and agrees with its own summary, else what is wrong."""
    import pyarrow.parquet as pq
    table, meta = paths(out_dir, day)
    try:
        with open(meta, encoding="utf-8") as f:
            s = json.load(f)
        if s.get("version") != VERSION or s.get("day") != day:
            return "the table is from another version or day"
        t = pq.read_table(table)
        if t.num_rows != s["rows"] or not t.num_rows or sum(t["messages"].to_pylist()) != s["messages"]:
            return "the table disagrees with its summary"
        if pq.read_table(extract_path(table)).num_rows != s["extract_rows"]:
            return "the extract disagrees with its summary"
        if s["set_apart_us"]:
            us_table, us_meta = us_paths(out_dir, day)
            with open(us_meta, encoding="utf-8") as f:
                us = json.load(f)
            if (pq.read_table(us_table).num_rows != us["rows"]
                    or us["messages"] + us["no_position"] + us["outside_day"] != s["set_apart_us"]):
                return "the table set apart disagrees with its summary"
    except (OSError, ValueError, KeyError) as ex:         # pyarrow's errors are ValueErrors or OSErrors
        return f"{ex.__class__.__name__}: {ex}"
    return ""


def build(src, day, out_dir):
    """Decode one capture and write its product; returns the day's summary. CaptureError if the file isn't readable."""
    a, info = decode_file(src)
    if not info["packets"]:
        raise CaptureError("no packets")
    if info["decoded"] < MIN_DECODED * info["packets"]:
        raise CaptureError(f"only {info['decoded']} of {info['packets']} packets decoded: {info['skipped']}")
    lat, lon = a["lat"] / 1e7, a["lon"] / 1e7
    test, us = (np.abs(lat) < TEST_DEG) & (np.abs(lon) < TEST_DEG), in_us(lat, lon)
    rows, counts, extract = reduce_day(a[~test & ~us], day)
    if not rows:
        raise CaptureError(f"no message with a position falls on {day}")
    head = {"day": day, "version": VERSION, "private": True, "source": "opentrafficmap", "credit": CREDIT,
            "licence": LICENCE, "type": "cam_car", "h3_res": RES, "degraded_m": DEGRADED_CM / 100, "snap_m": SNAP_M,
            "snap_mps": SNAP_MPS}
    us_rows, us_counts, us_extract = reduce_day(a[us], day)
    for p in (*us_paths(out_dir, day), extract_path(us_paths(out_dir, day)[0])):                      # an earlier build's, if this one has none
        if os.path.exists(p):
            os.remove(p)
    if us_rows:
        write(us_paths(out_dir, day), [{**r, "us": True} for r in us_rows], {**head, "us": True, **us_counts},
              schema(us=True), us_extract)
    summary = {**head, "us": False, "set_apart_us": int(us.sum()), "test_position": int(test.sum()),
               "first_hour": f"{rows[0]['hour_utc']:%Y-%m-%dT%H:%MZ}", "last_hour": f"{rows[-1]['hour_utc']:%Y-%m-%dT%H:%MZ}",
               **info, **counts, "made_at": f"{datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ}"}
    write(paths(out_dir, day), rows, summary, schema(), extract)
    return summary


def write(files, rows, summary, columns, extract):
    """The extract and the table, then their summary."""
    import pyarrow as pa
    import pyarrow.parquet as pq
    table, meta = files
    os.makedirs(os.path.dirname(os.path.abspath(table)), exist_ok=True)
    for path, data, cols in ((extract_path(table), extract, extract_schema()), (table, rows, columns)):
        pq.write_table(pa.Table.from_pylist(data, schema=cols), path + ".tmp", compression="zstd")
        os.replace(path + ".tmp", path)
    with open(meta + ".tmp", "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=1)
    os.replace(meta + ".tmp", meta)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("capture")
    ap.add_argument("--day", required=True, help="the source's day, YYYY-MM-DD")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    print(json.dumps(build(a.capture, a.day, a.out)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
