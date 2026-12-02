"""ニューヨーク市の建物（NYC Open Data「Building Footprints」）。

- 建物の床の形（緯度経度）、地面の標高、屋根までの高さ（どちらもフィート）が入っている。
- 約1km四方のマスに分けて、NYC Open Data の API（Socrata）からマスごとに取ってくる。
- 取ってきたものは plateau.py と同じ形（床の形・下の標高・上の標高・用途のなかま）にして、同じように網目にして保存する。
- 出典：NYC Open Data / NYC Office of Technology and Innovation（Building Footprints）。
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import urllib.parse

import numpy as np

API = os.environ.get("SORAMADO_NYC_API", "https://data.cityofnewyork.us/resource/5zhs-2jue.geojson")
CREDIT = "建物：NYC Open Data（Building Footprints）"
FT = 0.3048
DLAT, DLON = 1.0 / 120.0, 1.0 / 80.0          # マスの大きさ（PLATEAU の3次メッシュと同じくらい）
BOX = (40.49, 40.93, -74.27, -73.68)          # ニューヨーク市（緯度の下・上、経度の西・東）
SKIP_CODES = {1003, 2110}                     # 仮の三角、空中の渡り廊下


def inside(lat: float, lon: float) -> bool:
    return BOX[0] <= lat <= BOX[1] and BOX[2] <= lon <= BOX[3]


def is_cell(code: str) -> bool:
    return code.startswith("NY")


def cell(lat: float, lon: float) -> str:
    return f"NY{int(math.floor(lat / DLAT))}_{int(math.floor(lon / DLON))}"


def _ij(code: str):
    a, b = code[2:].split("_")
    return int(a), int(b)


def cell_bounds(code: str):
    """(南, 北, 西, 東)"""
    i, j = _ij(code)
    return i * DLAT, (i + 1) * DLAT, j * DLON, (j + 1) * DLON


def cell_center(code: str):
    s, n, w, e = cell_bounds(code)
    return (s + n) / 2.0, (w + e) / 2.0


def cells_around(lat: float, lon: float, radius_km: float):
    """まわりのマスを、近い順に（市の外は入れない）。"""
    ky = radius_km / 111.0
    kx = radius_km / (111.0 * max(math.cos(math.radians(lat)), 0.2))
    ny, nx = int(ky / DLAT) + 1, int(kx / DLON) + 1
    out = {}
    for iy in range(-ny, ny + 1):
        for ix in range(-nx, nx + 1):
            c = cell(lat + iy * DLAT, lon + ix * DLON)
            cl, co = cell_center(c)
            if not inside(cl, co):
                continue
            d = math.hypot((cl - lat) * 111.0, (co - lon) * 111.0 * math.cos(math.radians(lat)))
            if d <= radius_km + 0.8:
                out[c] = min(out.get(c, 1e9), d)
    return [c for c, _ in sorted(out.items(), key=lambda t: t[1])]


def url_for(code: str) -> str:
    s, n, w, e = cell_bounds(code)
    q = {
        "$select": "the_geom,height_roof,ground_elevation,feature_code",
        "$where": f"within_box(the_geom, {n:.6f}, {w:.6f}, {s:.6f}, {e:.6f})",
        "$limit": "50000",
    }
    return API + "?" + urllib.parse.urlencode(q)


def catalog(code: str) -> dict:
    """plateau.Loader と同じ形 {マス: [(ファイルの名前, URL)]}。"""
    url = url_for(code)
    fid = "ny" + hashlib.sha1(url.encode()).hexdigest()[:14]
    return {code: [(fid, url)]}


def _num(v, default=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def parse_geojson(stream, code: str):
    """GeoJSON → [(床の形 [n,2]=(緯度,経度), 下の標高 m, 上の標高 m, 用途のなかま), ...]。
    マスの境目にまたがる建物は、真ん中があるマスだけに入れる（二重に立たないように）。"""
    data = json.load(stream)
    s, n, w, e = cell_bounds(code)
    out = []
    for f in data.get("features", []) or []:
        pr = f.get("properties") or {}
        geom = f.get("geometry") or {}
        if int(_num(pr.get("feature_code"), 0)) in SKIP_CODES:
            continue
        h = _num(pr.get("height_roof")) * FT
        if h < 1.0:
            h = 3.0                                   # 高さがわからないものは平屋くらい
        zb = _num(pr.get("ground_elevation")) * FT
        if geom.get("type") == "Polygon":
            polys = [geom.get("coordinates") or []]
        elif geom.get("type") == "MultiPolygon":
            polys = geom.get("coordinates") or []
        else:
            continue
        for poly in polys:
            if not poly or len(poly[0]) < 4:
                continue
            ring = np.array(poly[0], dtype=np.float64)[:, :2][:, ::-1]     # (経度,緯度) → (緯度,経度)
            if np.allclose(ring[0], ring[-1]):
                ring = ring[:-1]
            if len(ring) < 3:
                continue
            cla, clo = float(ring[:, 0].mean()), float(ring[:, 1].mean())
            if not (s <= cla < n and w <= clo < e):
                continue
            ucls = 1 if h >= 40.0 else 5              # 高いビルは業務、低いものは共同住宅の色に
            out.append((ring, zb, zb + h, ucls))
    return out
