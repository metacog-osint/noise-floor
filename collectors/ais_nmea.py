#!/usr/bin/env python3
"""ais_nmea.py: a small decoder for the AIS messages the Sea detector needs, from raw NMEA 0183 (!AIVDM/!BSVDM).

Decodes position reports (ITU-R M.1371 messages 1, 2, 3, 18 and 19) and the ship type from static data (message 5,
two sentences, and message 24 part B). Every other message is skipped. Standard library only.

    d = Decoder(); row = d.feed(line, t)   # compact row [mmsi, t, lat, lon, sog, cog, heading, type] or None
"""
import re

_TAG = re.compile(r"^\\([^\\]*)\\")


def _bits(payload, fill=0):
    out = []
    for ch in payload:
        v = ord(ch) - 48
        if v > 40:
            v -= 8
        out.append(format(v & 0x3F, "06b"))
    s = "".join(out)
    return s[:len(s) - fill] if fill else s


def _u(b, a, n):
    return int(b[a:a + n], 2) if len(b) >= a + n else None


def _s(b, a, n):
    v = _u(b, a, n)
    if v is None:
        return None
    return v - (1 << n) if v & (1 << (n - 1)) else v


def _pos(b, sog_at, lon_at, lat_at, cog_at, hd_at):
    sog, lon, lat, cog, hd = _u(b, sog_at, 10), _s(b, lon_at, 28), _s(b, lat_at, 27), _u(b, cog_at, 12), _u(b, hd_at, 9)
    if lon is None or lat is None:
        return None
    return (lat / 600000.0, lon / 600000.0, None if sog is None or sog == 1023 else sog / 10.0,
            None if cog is None or cog >= 3600 else cog / 10.0, None if hd is None or hd == 511 else hd)


def tag_time(line):
    """Unix seconds from a NMEA 4.10 TAG block's c: field, else None."""
    m = _TAG.match(line)
    if not m:
        return None
    for part in m.group(1).split("*")[0].split(","):
        if part.startswith("c:"):
            try:
                v = int(part[2:])
                return v // 1000 if v > 10**11 else v
            except ValueError:
                return None
    return None


class Decoder:
    def __init__(self):
        self.parts = {}
        self.types = {}

    def feed(self, line, t):
        """One NMEA line; returns a compact position row or None. Ship types learned from static data are attached
        to later position rows of the same MMSI."""
        line = line.strip()
        m = _TAG.match(line)
        if m:
            line = line[m.end():]
        if not line.startswith("!") or "VDM" not in line[:6]:
            return None
        f = line.split("*")[0].split(",")
        if len(f) < 7:
            return None
        try:
            total, num, seq, fill = int(f[1]), int(f[2]), f[3], int(f[6] or 0)
        except ValueError:
            return None
        payload = f[5]
        if total > 1:
            key = (seq, f[4])
            if num == 1:
                self.parts[key] = [payload]
                return None
            if key not in self.parts:
                return None
            self.parts[key].append(payload)
            if num < total:
                return None
            payload = "".join(self.parts.pop(key))
        if len(self.parts) > 500:
            self.parts.clear()
        b = _bits(payload, fill)
        mt = _u(b, 0, 6)
        mmsi = _u(b, 8, 30)
        if not mmsi:
            return None
        if mt in (1, 2, 3):
            p = _pos(b, 50, 61, 89, 116, 128)
        elif mt == 18:
            p = _pos(b, 46, 57, 85, 112, 124)
        elif mt == 19:
            p = _pos(b, 46, 57, 85, 112, 124)
            st = _u(b, 263, 8)
            if st:
                self.types[mmsi] = st
        elif mt == 5:
            st = _u(b, 232, 8)
            if st:
                self.types[mmsi] = st
            return None
        elif mt == 24 and _u(b, 38, 2) == 1:
            st = _u(b, 40, 8)
            if st:
                self.types[mmsi] = st
            return None
        else:
            return None
        if p is None:
            return None
        lat, lon, sog, cog, hd = p
        return [mmsi, int(t), round(lat, 6), round(lon, 6), sog, cog, hd, self.types.get(mmsi)]
