"""Made-up ITS-G5 car messages for the OpenTrafficMap tests. Built field by field from the message layouts (IEEE 802.11
and LLC/SNAP, ETSI EN 302 636-4-1 GeoNetworking, EN 302 636-5-1 BTP-B, EN 302 637-2 CAM in unaligned PER). Nothing here
comes from a capture."""
import gzip
import struct

ITS_EPOCH_MS, LEAP_MS = 1072915200000, 5000


def bits(*fields):
    """(value, width) pairs packed most significant bit first, padded with zero bits to a whole byte."""
    s = "".join(format(v, f"0{w}b") for v, w in fields)
    assert all(0 <= v < 1 << w for v, w in fields), fields
    s += "0" * (-len(s) % 8)
    return int(s, 2).to_bytes(len(s) // 8, "big")


def its_ms(t):
    return round(t * 1000) - ITS_EPOCH_MS + LEAP_MS


def station_id(mac):
    return (mac * 2654435761) % 2 ** 32


def cam_frame(mac, t, lat, lon, smaj, header_time=None, port=2001, security=None, station_type=5):
    """One frame: a car's CAM whose position was true at Unix time t. lat=None: position unavailable.
    security: None for an unsecured packet, else the form of the payload length (0x40: one byte, 0x81, 0x82)."""
    la = 900000001 if lat is None else round(lat * 1e7)
    lo = 1800000001 if lon is None else round(lon * 1e7)
    cam = struct.pack(">BBI", 2, 2, station_id(mac)) + bits(
        (its_ms(t) % 65536, 16),                       # generationDeltaTime
        (0, 3), (0, 1), (station_type, 8),             # extension and option bits, then the station type
        (la + 900000000, 31), (lo + 1800000000, 32),
        (smaj, 12), (min(smaj, 4095), 12), (900, 12),  # ellipse: semi-major, semi-minor, orientation
        (100000, 20), (15, 4),                         # altitude 0 m, confidence unavailable
        (0, 1), (0, 1),                                # high-frequency container: basic vehicle
        (900, 12), (9, 7), (3000, 14), (4, 7),         # heading and speed with their confidences
        (0, 32), (0, 32))                              # the rest of the container, not read
    pos = struct.pack(">IiiHH", its_ms(t if header_time is None else header_time) % 2 ** 32,
                      min(la, 900000000), min(lo, 1800000000), 0x8000, 900)
    source = struct.pack(">H", 0x9400) + mac.to_bytes(6, "big") + pos
    btp = struct.pack(">HH", port, 0) + cam
    common = bytes([0x20, 0x50, 0x02, 0x80]) + struct.pack(">H", len(btp)) + bytes([1, 0])
    payload = common + source + bytes(4) + btp
    if security is None:
        packet = bytes([0x11, 0, 0x1A, 1]) + payload
    else:
        if security == 0x40:
            payload = payload[:127]                    # the one-byte form holds at most 127 bytes
        n = len(payload)
        length = {0x40: bytes([n]), 0x81: bytes([0x81, n]), 0x82: bytes([0x82, n >> 8, n & 255])}[security]
        packet = (bytes([0x12, 0, 0x1A, 1]) + bytes([3, 0x81, 0, 0x40, 3, 0x80]) + length + payload
                  + bytes([0x40, 1, 0x24]) + bytes(80))          # header info and a blank signature
    wifi = bytes([0x88, 0, 0, 0]) + b"\xff" * 6 + mac.to_bytes(6, "big") + b"\xff" * 6 + bytes(4)
    return wifi + bytes.fromhex("aaaa030000008947") + packet


def write_capture(path, packets, link=105):
    """[(capture time, frame)] as a pcap.gz."""
    with gzip.open(path, "wb") as f:
        f.write(struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, link))
        for t, d in packets:
            us = round(t * 1e6)
            f.write(struct.pack("<IIII", us // 10 ** 6, us % 10 ** 6, len(d), len(d)) + d)
