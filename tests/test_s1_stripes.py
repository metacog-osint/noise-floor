"""Tests for tools/s1_stripes.py on synthetic images (no network, no positions from real data)."""
import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import s1_stripes as ss  # noqa: E402


def grid_image(h=60, w=40, lat0=10.0, lon0=20.0, dlat=0.003, dlon=0.004):
    """Rows run north (along track), columns east (across track)."""
    R, C = np.meshgrid(np.arange(h), np.arange(w), indexing="ij")
    return lat0 + R * dlat, lon0 + C * dlon


def test_peak_finds_stripe_and_half_width():
    p = np.zeros(50)
    p[20:23] = [2.0, 4.0, 2.0]
    i, v, half = ss.peak(p)
    assert i == 21 and v == 4.0 and half == 1.5


def test_peak_none_on_empty():
    assert ss.peak(np.full(10, np.nan)) is None


def test_row_profile_ignores_pixels_outside_mask():
    an = np.zeros((30, 20))
    an[9, :], an[10, :], an[11, :] = 3.0, 6.0, 3.0      # stripe across rows 9-11, brightest at 10
    an[:, :5] = 50.0                     # bright outside the mask
    mask = np.zeros_like(an, bool)
    mask[:, 5:] = True
    p = ss.row_profile(an, mask)
    assert int(np.nanargmax(p)) == 10
    assert abs(p[10] - 4.0) < 1e-9       # 3-row mean of 3, 6, 3
    assert np.nanmax(p) < 10


def test_row_profile_needs_pixels():
    an = np.ones((5, 3))
    mask = np.ones_like(an, bool)
    assert np.isnan(ss.row_profile(an, mask, min_px=5)).all()


def test_reference_median_and_min_passes():
    a = [np.full((2, 2), v) for v in (1.0, 2.0, 3.0, 100.0, 4.0)]
    a[0][0, 0] = np.nan
    m = ss.reference(a, min_n=5)
    assert m[1, 1] == 3.0
    assert np.isnan(m[0, 0])            # only 4 passes there


def test_refgrid_bins_mean():
    lat, lon = grid_image(h=4, w=4, dlat=0.001, dlon=0.001)
    g = ss.RefGrid((20.0, 10.0, 20.01, 10.01), cell=0.005)
    db = np.arange(16, dtype=float).reshape(4, 4)
    b = g.bin(db, lat, lon)
    assert b[0, 0] == db.mean()
    assert np.isnan(b[1, 1])


def test_band_is_centred_on_row_and_widened():
    lat, lon = grid_image()
    mask = np.zeros(lat.shape, bool)
    mask[:, 10:30] = True
    poly, hw = ss.band(lat, lon, mask, 25, 1.0)
    step = 0.003 * 111.2
    assert abs(hw - (max(1.0 * step, ss.MIN_HALF_KM) + ss.POINT_KM)) < 0.02
    lat_c = np.mean([p[0] for p in poly])
    assert abs(lat_c - lat[25, 0]) < 1e-6
    half_deg = (max(p[0] for p in poly) - min(p[0] for p in poly)) / 2
    assert abs(half_deg * 111.2 - hw) < 0.05
    assert abs(min(p[1] for p in poly) - lon[0, 10]) < 1e-6 and abs(max(p[1] for p in poly) - lon[0, 29]) < 1e-6


def test_band_none_without_pixels():
    lat, lon = grid_image()
    assert ss.band(lat, lon, np.zeros(lat.shape, bool), 5, 1.0) == (None, None)


def test_pixel_latlon_follows_gcps():
    gcp = [[r, c, 10 + r * 1e-4, 20 + c * 2e-4] for r in (0, 320, 640) for c in (0, 320, 640)]
    ov = {"dn": np.ones((20, 20)), "gcp": gcp, "H": 640, "W": 640}
    lat, lon = ss.pixel_latlon(ov)
    assert math.isclose(lat[0, 0], 10 + 16 * 1e-4, abs_tol=1e-9)
    assert math.isclose(lon[19, 19], 20 + (19.5 * 32) * 2e-4, abs_tol=1e-9)


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f()
    print("ok")
