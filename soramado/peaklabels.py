"""地上モードで、地平線に見える山に名前を出す。

山頂の一覧は TOPOMIRU（自作の地図ソフト）から受け取る（OpenStreetMap の山名）。
地球の地形（国土地理院の標高タイル）と同じ丸い地球の上で、
目の位置から山頂までの見上げる角度を出し、手前の地形にかくれていないかを調べる。
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from . import earth_tiles as etiles

CREDIT = "山名：© OpenStreetMap contributors"
MAX_KM = 150.0           # これより遠い山には名前を出さない
SAMPLES = 48             # かくれているかを調べるときの、道すじの点の数


def load(path) -> list[dict]:
    """TOPOMIRU が書き出した山頂の一覧（JSON）を読む。[{name, lat, lon, ele}]"""
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    items = d.get("peaks", d) if isinstance(d, dict) else d
    out = []
    for p in items or []:
        try:
            name = str(p["name"]).strip()
            lat, lon = float(p["lat"]), float(p["lon"])
        except (KeyError, TypeError, ValueError):
            continue
        ele = p.get("ele")
        try:
            ele = float(ele) if ele is not None else None
        except (TypeError, ValueError):
            ele = None
        if name and -90 <= lat <= 90 and -180 <= lon <= 180:
            out.append({"name": name, "lat": lat, "lon": lon, "ele": ele})
    return out


def _unit(lat_deg, lon_deg):
    return etiles.unit(np.radians(lat_deg), np.radians(lon_deg))


def _frame(lat, lon):
    la, lo = math.radians(lat), math.radians(lon)
    zen = np.array([math.cos(la) * math.cos(lo), math.cos(la) * math.sin(lo), math.sin(la)])
    east = np.array([-math.sin(lo), math.cos(lo), 0.0])
    north = np.cross(zen, east)
    return zen, north, east


def _altaz(eye, zen, north, east, pts):
    """目 eye から点 pts（地球に固定した座標 [km]、…×3）を見る高度・方位 [度]。"""
    v = pts - eye
    dist = np.linalg.norm(v, axis=-1)
    alt = np.degrees(np.arcsin(np.clip((v @ zen) / np.maximum(dist, 1e-9), -1, 1)))
    az = np.degrees(np.arctan2(v @ east, v @ north)) % 360.0
    return alt, az


def visible(peaks, lat, lon, eye_km, patches=()) -> list[tuple]:
    """見えている山 [(方位, 高度, 名前, 標高m, 距離km)]。高い山から順。
    patches: 地形のパッチ（なければ、かくれているかは調べない）。"""
    if not peaks:
        return []
    R = etiles.R_KM
    plat = np.array([p["lat"] for p in peaks])
    plon = np.array([p["lon"] for p in peaks])
    uo = _unit(lat, lon)
    up = _unit(plat, plon)
    ground_km = np.arccos(np.clip(up @ uo, -1, 1)) * R
    near = (ground_km < MAX_KM) & (ground_km > 0.3)
    if not near.any():
        return []
    idx = np.nonzero(near)[0]
    patches = [p for p in patches if p is not None]
    ele = np.array([peaks[i]["ele"] if peaks[i]["ele"] is not None else np.nan for i in idx])
    if patches:
        terrain = etiles.height_m(patches, plat[idx], plon[idx])
        ele = np.where(np.isnan(ele), terrain, np.maximum(ele, terrain))
    ele = np.nan_to_num(ele, nan=0.0)
    zen, north, east = _frame(lat, lon)
    eye = uo * (R + eye_km)
    tops = up[idx] * (R + ele[:, None] / 1000.0)
    alt, az = _altaz(eye, zen, north, east, tops)
    hidden = alt < -3.0
    if patches:
        # 目と山頂のあいだ（手前 3% は除く）の地形が、山頂より高く見えたら、かくれている
        t = np.linspace(0.02, 0.97, SAMPLES)[None, :, None]
        u = (1 - t) * uo[None, None, :] + t * up[idx][:, None, :]
        u = u / np.linalg.norm(u, axis=-1, keepdims=True)
        slat = np.degrees(np.arcsin(np.clip(u[..., 2], -1, 1)))
        slon = np.degrees(np.arctan2(u[..., 1], u[..., 0]))
        h = etiles.height_m(patches, slat.ravel(), slon.ravel()).reshape(slat.shape)
        salt, _ = _altaz(eye, zen, north, east, u * (R + h[..., None] / 1000.0))
        hidden |= salt.max(axis=1) > alt + 0.03
    out = []
    for k, i in enumerate(idx):
        if not hidden[k]:
            out.append((float(az[k]), float(alt[k]), peaks[i]["name"], float(ele[k]), float(ground_km[i])))
    out.sort(key=lambda r: -r[3])
    return out
