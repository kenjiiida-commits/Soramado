import math

import numpy as np

from soramado import earth_tiles as T


def test_decode_dem():
    a = np.array([[[0, 0, 100], [0x80, 0, 0], [0xFF, 0xFF, 0x9C]]], np.uint8)
    h = T.decode_dem(a)
    assert h[0, 0] == 1.0 and math.isnan(h[0, 1]) and abs(h[0, 2] + 1.0) < 1e-9


def test_tiles_and_japan():
    assert T.tile_of(135.5, 34.7, 13) == (7179, 3253)
    assert T.in_japan(34.7, 135.5) and not T.in_japan(51.5, 0.0)


def test_rotation_matches_observer_frame():
    from soramado import astro
    jd, lat, lon = 2461000.3, 35.36, 138.73
    _off, zen, _n, _e = astro.observer_frame(jd, lat, lon)
    u = T.unit(np.radians(lat), np.radians(lon))
    assert abs(float(np.dot(T.earth_rotation(jd) @ u, zen)) - 1.0) < 1e-9


def test_build_flat_without_tiles():
    m = T.build((None, None, None), 35.0, 135.0, 1.0, rings=20, segs=24)
    assert m["tri"].shape[1] == 14 and abs(m["ground_km"]) < 1e-9
    assert m["horizon"].shape == (720,) and m["horizon"].max() < 0      # 平らなら地平線は下にある


def test_route_and_japan_lists():
    r = T.route_tiles(34.69, 135.50, 35.36, 138.73)
    zs = [k[1] for k in r]
    assert zs[0] == 7 and 13 in zs                       # 粗いものから、行き先の細かいものまで
    assert len(T.japan_tiles()) > 1000


def test_world_layers_and_terrarium():
    assert T.layers_for(34.69, 135.5) == ("dem", "photo")
    assert T.layers_for(27.99, 86.93) == ("wdem", "wphoto")
    assert not T.in_japan(35.1, 129.0)                    # 釜山は日本ではない
    a = np.array([[[128, 0, 0], [129, 1, 128], [100, 0, 0]]], np.uint8)
    h = T.decode_terrarium(a)
    assert h[0, 0] == 0.0 and abs(h[0, 1] - 257.5) < 1e-9 and h[0, 2] == 0.0   # 海の下は海面に
    assert "world" in str(T.tile_path("wdem", 9, 1, 2))


def test_detail_uv_map():
    from soramado import earth_tiles as et
    lat, lon = 34.6463, 135.5133
    near = et.Patch("near", lat, lon)
    d = et.DetailPatch(lat + 0.003, lon - 0.004)
    sx, sy, ox, oy = d.uv_map(near)
    for la, lo in ((lat, lon), (lat + 0.01, lon + 0.012), (lat - 0.008, lon - 0.01)):
        u, v = near.uv(la, lo)
        du, dv = d.uv(la, lo)
        assert abs(u * sx + ox - du) < 1e-9 and abs(v * sy + oy - dv) < 1e-9
    assert d.complete() == 0.0 and d.layers == ("photo",)
