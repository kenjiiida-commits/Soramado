"""国土交通省 Project PLATEAU の3D都市モデル（建物）を読み込んで、地形の上に立てる。

- どこに何のファイルがあるかは、PLATEAU配信サービスの「CityGML API」で調べる
  （2次メッシュごとに、建物の CityGML ファイルの一覧が返る）。
- CityGML（XML）は大きいので、別のプロセスで読みながら解析して、LOD1 の建物（床の形と高さ）だけを取り出し、
  そのまま描ける網目にして ~/.local/share/soramado/plateau/ に保存する（元の CityGML は保存しない）。
- 出典：国土交通省 Project PLATEAU（3D都市モデル）。利用条件は CC BY 4.0 に準拠。
"""
from __future__ import annotations

import gzip
import hashlib
import json
import math
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np

from .cosmos import data_dir
from . import nycbldg as nyc

API = os.environ.get("SORAMADO_PLATEAU_API", "https://api.plateauview.mlit.go.jp")
CREDIT = "建物：国土交通省 Project PLATEAU（3D都市モデル）"
R_KM = 6378.14                     # earth_tiles と同じ丸い地球
UA = {"User-Agent": "Soramado (space simulator)", "Accept-Encoding": "gzip"}
NS_GML = "{http://www.opengis.net/gml}"
WALL_DOWN_M = 6.0                  # 地形とのすき間が見えないよう、壁を地面の下までのばす
STRIDE = 7                         # 1頂点 = 位置3 + 壁の位置(u,v)2 + 建物ごとの乱数 + 建物の高さ（法線は画面の側で求める）
SIMPLIFY_M = 0.6                   # 床の形の細かいでこぼこ（これより小さいもの）は省く


def cache_dir() -> Path:
    return data_dir() / "plateau"


# ---------------------------------------------------------------- 地域メッシュ（JIS X 0410）

def mesh3(lat: float, lon: float) -> str:
    """緯度経度 → 3次メッシュ（約1km四方）の8桁のコード。"""
    a = lat * 1.5
    p = int(math.floor(a))
    u = int(math.floor(lon - 100.0))
    a2 = (a - p) * 8.0
    b2 = (lon - 100.0 - u) * 8.0
    q, v = int(math.floor(a2)), int(math.floor(b2))
    r, w = int(math.floor((a2 - q) * 10.0)), int(math.floor((b2 - v) * 10.0))
    return f"{p:02d}{u:02d}{q}{v}{r}{w}"


def mesh3_center(code: str):
    p, u, q, v, r, w = int(code[0:2]), int(code[2:4]), int(code[4]), int(code[5]), int(code[6]), int(code[7])
    lat = (p + (q + (r + 0.5) / 10.0) / 8.0) / 1.5
    lon = 100.0 + u + (v + (w + 0.5) / 10.0) / 8.0
    return lat, lon


def meshes_around(lat: float, lon: float, radius_km: float):
    """まわりの3次メッシュを、近い順に。"""
    dlat, dlon = 1.0 / 120.0, 1.0 / 80.0           # 3次メッシュの大きさ（30秒 × 45秒）
    ky = radius_km / 111.0
    kx = radius_km / (111.0 * max(math.cos(math.radians(lat)), 0.2))
    ny, nx = int(ky / dlat) + 1, int(kx / dlon) + 1
    out = {}
    for iy in range(-ny, ny + 1):
        for ix in range(-nx, nx + 1):
            c = mesh3(lat + iy * dlat, lon + ix * dlon)
            cl, co = mesh3_center(c)
            d = math.hypot((cl - lat) * 111.0, (co - lon) * 111.0 * math.cos(math.radians(lat)))
            if d <= radius_km + 0.8:
                out[c] = min(out.get(c, 1e9), d)
    return [c for c, _ in sorted(out.items(), key=lambda t: t[1])]


def in_japan(lat: float, lon: float) -> bool:
    from .earth_tiles import in_japan as j
    return bool(j(lat, lon))


def has_buildings(lat: float, lon: float) -> bool:
    """建物のデータがある場所か（日本の街＝PLATEAU、ニューヨーク市＝NYC Open Data）。"""
    return nyc.inside(lat, lon) or in_japan(lat, lon)


def meshes_around_any(lat: float, lon: float, radius_km: float):
    return nyc.cells_around(lat, lon, radius_km) if nyc.inside(lat, lon) else meshes_around(lat, lon, radius_km)


def center_any(code: str):
    return nyc.cell_center(code) if nyc.is_cell(code) else mesh3_center(code)


def credit_for(lat: float, lon: float) -> str:
    return nyc.CREDIT if nyc.inside(lat, lon) else CREDIT


# ---------------------------------------------------------------- ファイルの一覧（CityGML API）

def parse_catalog(data: dict) -> dict:
    """CityGML API の答え → {3次メッシュ: [(ファイルの名前, URL), ...]}。
    同じ市区町村・同じメッシュに何年分もあれば、新しい年だけ。"""
    best = {}
    for city in data.get("cities", []) or []:
        year = int(city.get("year") or 0)
        cc = str(city.get("cityCode", ""))
        for f in (city.get("files") or {}).get("bldg", []) or []:
            code, url = str(f.get("code", "")), f.get("url")
            if not url or len(code) < 8:
                continue
            key = (cc, code)
            if key not in best or best[key][0] < year:
                best[key] = (year, url)
    out = {}
    for (cc, code), (year, url) in best.items():
        fid = hashlib.sha1(url.encode()).hexdigest()[:16]
        out.setdefault(code[:8], []).append((fid, url))
    return out


def fetch_catalog(code2: str, timeout=30) -> dict:
    """2次メッシュ（6桁）の建物ファイルの一覧。見つからなければ {}。保存しておき、30日は使い回す。"""
    path = cache_dir() / "catalog" / f"{code2}.json"
    try:
        if path.exists() and time.time() - path.stat().st_mtime < 30 * 86400:
            return {k: [tuple(x) for x in v] for k, v in json.loads(path.read_text()).items()}
    except (OSError, ValueError):
        pass
    url = f"{API}/datacatalog/citygml/m:{code2}"
    try:
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=timeout) as res:
            raw = res.read()
            if res.headers.get("Content-Encoding") == "gzip":
                raw = gzip.decompress(raw)
        out = parse_catalog(json.loads(raw.decode("utf-8")))
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
        out = {}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out))
    return out


# ---------------------------------------------------------------- CityGML を読む（別プロセス）

def _poslist(el):
    vals = np.array(el.text.split(), dtype=np.float64)
    return vals.reshape(-1, 3)


# 建物の用途（PLATEAU の bldg:usage のコード）→ 色分けのなかま
#  1 業務  2 商業  3 宿泊  4 住宅  5 共同住宅  6 官公庁・学校・病院  7 運輸・倉庫  8 工場・供給処理  0 そのほか・不明
USAGE_CLASS = {"401": 1, "402": 2, "404": 2, "403": 3, "411": 4, "413": 4, "415": 4, "412": 5, "414": 5,
               "421": 6, "422": 6, "431": 7, "441": 8, "452": 8}
CACHE_VER = "u6"                   # LOD2（屋根の形）を入れた版（前の版で保存したものは作り直す）


SURF_KIND = {"RoofSurface": 1, "WallSurface": 2, "GroundSurface": 0, "ClosureSurface": 2,
             "OuterCeilingSurface": 1, "OuterFloorSurface": 1}
LOD2_TAGS = ("}lod2Solid", "}lod2MultiSurface")


def _lod1_item(el, usage):
    polys = [_poslist(pl) for pl in el.iter(NS_GML + "posList")]
    if not polys:
        return None
    zmin = min(float(p[:, 2].min()) for p in polys)
    zmax = max(float(p[:, 2].max()) for p in polys)
    if zmax - zmin < 0.5:
        return None
    floor = None
    for p in polys:
        if float(p[:, 2].max()) - zmin < 0.05:
            floor = p
            break
    if floor is None:
        floor = min(polys, key=lambda p: float(p[:, 2].mean()))
    ring = floor[:, :2]
    if len(ring) > 1 and np.allclose(ring[0], ring[-1]):
        ring = ring[:-1]
    if len(ring) < 3:
        return None
    return (ring, zmin, zmax, usage)


def _exteriors(el):
    """面の外側の輪（穴は使わない）。"""
    out = []
    for ext in el.iter(NS_GML + "exterior"):
        for pl in ext.iter(NS_GML + "posList"):
            p = _poslist(pl)
            if len(p) > 1 and np.allclose(p[0], p[-1]):
                p = p[:-1]
            if len(p) >= 3:
                out.append(p)
    return out


def parse_citygml(stream):
    """CityGML から建物を取り出す。屋根の形まで入った LOD2 があればそちらを、なければ LOD1（箱の形）を使う。
    戻り値: LOD1 は (床の形 [n,2]=(緯度,経度), 下の標高 m, 上の標高 m, 用途のなかま)、
            LOD2 は ("lod2", [(種類 0床/1屋根/2壁/-1不明, 点 [n,3]=(緯度,経度,標高)), ...], 下の標高, 上の標高, 用途のなかま)"""
    out = []
    usage = 0
    root = None
    depth = 0
    in_surf = 0
    lod1, surfs = [], []
    for ev, el in ET.iterparse(stream, events=("start", "end")):
        tag = el.tag
        local = tag.rsplit("}", 1)[-1]
        if ev == "start":
            if root is None:
                root = el
            depth += 1
            if local in SURF_KIND:
                in_surf += 1
            continue
        depth -= 1
        if depth == 1:                       # ルートのすぐ下（建物1つ、テクスチャの指定など）を読み終えたら捨てる
            if surfs:
                zs = [p[:, 2] for _, p in surfs]
                lo_ = min(float(z.min()) for z in zs)
                hi_ = max(float(z.max()) for z in zs)
                if lod1:
                    lo_ = min(lo_, min(b[1] for b in lod1))
                if hi_ - lo_ >= 0.5:
                    out.append(("lod2", surfs, lo_, hi_, usage))
                else:
                    out.extend(lod1)
            else:
                out.extend(lod1)
            lod1, surfs = [], []
            root.clear()                     # → 大きなファイルでも、メモリをほとんど使わない
            usage = 0
            in_surf = 0
            continue
        if tag.endswith("}usage") and "/building/" in tag:
            usage = USAGE_CLASS.get((el.text or "").strip(), 0)
            continue
        if local in SURF_KIND:
            in_surf = max(0, in_surf - 1)
            kind = SURF_KIND[local]
            for p in _exteriors(el):
                surfs.append((kind, p))
            el.clear()
            continue
        if tag.endswith("}lod1Solid"):
            it = _lod1_item(el, usage)
            if it is not None:
                lod1.append(it)
            el.clear()
            continue
        if tag.endswith(LOD2_TAGS) and in_surf == 0:
            for p in _exteriors(el):     # 屋根・壁の区別がないとき（向きで決める）
                surfs.append((-1, p))
            el.clear()
    return out


def _unit(lat, lon):
    la, lo = np.radians(lat), np.radians(lon)
    return np.stack([np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la)], axis=-1)


def earcut(xy: np.ndarray):
    """単純な多角形を三角形に分ける（耳を切る方法）。xy は反時計回り。戻り値: 頂点番号の三つ組のリスト。"""
    n = len(xy)
    idx = list(range(n))
    tris = []

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    def inside(p, a, b, c):
        return cross(a, b, p) >= 0 and cross(b, c, p) >= 0 and cross(c, a, p) >= 0

    guard = 0
    while len(idx) > 3 and guard < 4 * n * n:
        guard += 1
        m = len(idx)
        for k in range(m):
            i0, i1, i2 = idx[k - 1], idx[k], idx[(k + 1) % m]
            a, b, c = xy[i0], xy[i1], xy[i2]
            if cross(a, b, c) <= 1e-18:
                continue
            if any(inside(xy[j], a, b, c) for j in idx if j not in (i0, i1, i2)):
                continue
            tris.append((i0, i1, i2))
            idx.pop(k)
            break
        else:
            break                                   # 耳が見つからない（形がおかしい）→ 残りは扇形で
    for k in range(1, len(idx) - 1):
        tris.append((idx[0], idx[k], idx[k + 1]))
    return tris


def simplify(xy: np.ndarray, tol: float) -> np.ndarray:
    """閉じた多角形の点を減らす（ダグラス・ポイカー法）。xy は m。"""
    n = len(xy)
    if n <= 4:
        return np.arange(n)
    far = int(np.argmax(np.sum((xy - xy[0]) ** 2, axis=1)))
    keep = np.zeros(n, bool)
    keep[0] = keep[far] = True

    def rec(i, j):                     # i から j まで（j は含む、i < j）
        if j - i < 2:
            return
        a, b = xy[i], xy[j]
        d = b - a
        L = math.hypot(d[0], d[1])
        seg = xy[i + 1:j]
        if L < 1e-9:
            dist = np.hypot(*(seg - a).T)
        else:
            dist = np.abs(d[0] * (seg[:, 1] - a[1]) - d[1] * (seg[:, 0] - a[0])) / L
        k = int(np.argmax(dist))
        if dist[k] > tol:
            m = i + 1 + k
            keep[m] = True
            rec(i, m)
            rec(m, j)

    rec(0, far)
    ext = np.concatenate([xy[far:], xy[:1]])
    sub = np.zeros(len(ext), bool)
    sub[0] = sub[-1] = True
    # 後ろ半分（far → 最後 → 0）
    def rec2(i, j):
        if j - i < 2:
            return
        a, b = ext[i], ext[j]
        d = b - a
        L = math.hypot(d[0], d[1])
        seg = ext[i + 1:j]
        dist = np.hypot(*(seg - a).T) if L < 1e-9 else np.abs(d[0] * (seg[:, 1] - a[1]) - d[1] * (seg[:, 0] - a[0])) / L
        k = int(np.argmax(dist))
        if dist[k] > tol:
            sub[i + 1 + k] = True
            rec2(i, i + 1 + k)
            rec2(i + 1 + k, j)

    rec2(0, len(ext) - 1)
    keep[far:] |= sub[:-1]
    idx = np.nonzero(keep)[0]
    return idx if len(idx) >= 3 else np.arange(n)


def build_vertices(buildings, org_lat: float, org_lon: float):
    """建物 → 描ける三角形の頂点 [N, STRIDE]。位置は org（メッシュの中心の海面の高さ）からの km（地球に固定した座標）。"""
    org = _unit(org_lat, org_lon) * R_KM
    coslat = math.cos(math.radians(org_lat))
    chunks = []
    for bi, b_ in enumerate(buildings):
        if isinstance(b_[0], str):
            ch = _lod2_vertices(b_, bi, org, org_lat, org_lon, coslat)
            if ch is not None:
                chunks.append(ch)
            continue
        ring, zb, zt = b_[0], b_[1], b_[2]
        ucls = b_[3] if len(b_) > 3 else 0
        lat, lon = ring[:, 0], ring[:, 1]
        xy = np.stack([(lon - org_lon) * coslat, lat - org_lat], axis=-1)
        keep = simplify(xy * 111195.0, SIMPLIFY_M)
        ring, xy = ring[keep], xy[keep]
        lat, lon = ring[:, 0], ring[:, 1]
        area = 0.5 * float(np.sum(xy[:, 0] * np.roll(xy[:, 1], -1) - np.roll(xy[:, 0], -1) * xy[:, 1]))
        if area < 0:
            ring, xy = ring[::-1], xy[::-1]
            lat, lon = ring[:, 0], ring[:, 1]
        u_ = _unit(lat, lon)
        pb = u_ * (R_KM + (zb - WALL_DOWN_M) / 1000.0) - org
        pt = u_ * (R_KM + zt / 1000.0) - org
        h = zt - zb
        seed = ucls + 0.02 + 0.96 * ((bi * 0.6180339887 + 0.13) % 1.0)    # 整数部分：用途のなかま、小数部分：建物ごとの乱数
        n = len(ring)
        j1 = np.roll(np.arange(n), -1)
        e = pb[j1] - pb
        seg = np.linalg.norm(e, axis=-1) * 1000.0
        ucum = np.concatenate([[0.0], np.cumsum(seg)[:-1]])
        # 壁：辺ごとに四角（三角形2つ）
        P = np.stack([pb, pb[j1], pt[j1], pb, pt[j1], pt], axis=1)                  # [n,6,3]
        U = np.stack([ucum, ucum + seg, ucum + seg, ucum, ucum + seg, ucum], axis=1)
        Vv = np.array([-WALL_DOWN_M, -WALL_DOWN_M, h, -WALL_DOWN_M, h, h])[None, :].repeat(n, 0)
        W = np.zeros((n, 6, STRIDE))
        W[..., 0:3] = P
        W[..., 3] = U
        W[..., 4] = Vv
        W[..., 5] = seed
        W[..., 6] = h
        chunks.append(W.reshape(-1, STRIDE))
        # 屋根
        tris = earcut(xy)
        if tris:
            t = np.array(tris).reshape(-1)
            R = np.zeros((len(t), STRIDE))
            R[:, 0:3] = pt[t]
            R[:, 3] = -100.0
            R[:, 4] = -100.0                                                       # 屋根のしるし
            R[:, 5] = seed
            R[:, 6] = h
            chunks.append(R)
    if not chunks:
        return np.zeros((0, STRIDE), np.float32)
    return np.concatenate(chunks).astype(np.float32)


def _tri3(loc: np.ndarray):
    """3次元の平らな多角形を三角形に分ける（いちばん広く見える向きに映して耳を切る）。"""
    n = len(loc)
    if n == 3:
        return [(0, 1, 2)]
    nrm = np.zeros(3)
    for i in range(n):                                # ニューウェルの方法で面の向き
        a, b = loc[i], loc[(i + 1) % n]
        nrm += np.array([(a[1] - b[1]) * (a[2] + b[2]), (a[2] - b[2]) * (a[0] + b[0]), (a[0] - b[0]) * (a[1] + b[1])])
    ax = int(np.argmax(np.abs(nrm)))
    keep = [k for k in range(3) if k != ax]
    xy = loc[:, keep]
    if (nrm[ax] < 0) != (ax == 1):                    # 映したあとも反時計回りになるように（y を落とすときは向きが逆）
        xy = xy[:, ::-1]
    if n == 4:
        return [(0, 1, 2), (0, 2, 3)]
    if n > 40:                                        # 点の多い面は、細かいでこぼこを省いてから（時間がかかりすぎないように）
        keep_i = simplify(xy, 0.3)
        return [(int(keep_i[a]), int(keep_i[b]), int(keep_i[c])) for a, b, c in earcut(xy[keep_i])]
    return earcut(xy)


CASTLE = 9                                            # 天守閣のような建物（白い壁・緑の屋根）


def _castle_like(surfs) -> bool:
    """傾いた屋根が何段も重なっている建物（天守閣など）。"""
    zs = []
    for kind, p in surfs:
        if kind != 1 or len(p) < 3:
            continue
        loc = np.stack([p[:, 1] * 91000.0, p[:, 0] * 111195.0, p[:, 2]], axis=-1)
        nn = np.cross(loc[1] - loc[0], loc[2] - loc[0])
        ln = float(np.linalg.norm(nn))
        if ln < 1e-9:
            continue
        nz = abs(nn[2]) / ln
        if 0.3 < nz < 0.97:
            zs.append(float(p[:, 2].mean()))
    if len(zs) < 12:
        return False
    bins = {int(z // 4.0) for z in zs}                 # 4m ごとの高さの段に、傾いた屋根がいくつあるか
    return len(bins) >= 4 and max(zs) - min(zs) > 15.0


def _lod2_vertices(b_, bi, org, org_lat, org_lon, coslat):
    """LOD2（屋根・壁の面の集まり）→ 三角形の頂点。"""
    _, surfs, zb, zt, ucls = b_
    h = zt - zb
    if _castle_like(surfs):
        ucls = CASTLE
    seed = ucls + 0.02 + 0.96 * ((bi * 0.6180339887 + 0.13) % 1.0)
    rows = []
    for kind, p in surfs:
        if kind == 0:
            continue                                   # 床（地面の下）は描かない
        loc = np.stack([(p[:, 1] - org_lon) * coslat * 111195.0, (p[:, 0] - org_lat) * 111195.0, p[:, 2]], axis=-1)
        tris = _tri3(loc)
        if not tris:
            continue
        if kind == -1:                                 # 向きで決める：上向きは屋根、横向きは壁
            e1, e2 = loc[tris[0][1]] - loc[tris[0][0]], loc[tris[0][2]] - loc[tris[0][0]]
            nn = np.cross(e1, e2)
            ln = float(np.linalg.norm(nn))
            if ln < 1e-9:
                continue
            nz = nn[2] / ln
            if nz < -0.7:
                continue
            kind = 1 if abs(nz) > 0.5 else 2
        z = p[:, 2].copy()
        if kind == 2:
            low = z - zb < 0.3                          # 地面に着いている壁は、地面の下までのばす
            z[low] = zb - WALL_DOWN_M
            d = loc[:, :2] - loc[0, :2]
            dirv = loc[np.argmax(np.linalg.norm(d, axis=1)), :2] - loc[0, :2]
            ln = float(np.linalg.norm(dirv))
            dirv = dirv / ln if ln > 1e-6 else np.array([1.0, 0.0])
            U = d @ dirv
            V = z - zb
        else:
            U = np.full(len(z), -200.0)                 # LOD2 の屋根のしるし（色を付ける）
            V = np.full(len(z), -100.0)
        P = _unit(p[:, 0], p[:, 1]) * (R_KM + z[:, None] / 1000.0) - org
        t = np.array(tris).reshape(-1)
        R = np.zeros((len(t), STRIDE))
        R[:, 0:3] = P[t]
        R[:, 3] = U[t]
        R[:, 4] = V[t]
        R[:, 5] = seed
        R[:, 6] = h
        rows.append(R)
    return np.concatenate(rows) if rows else None


def npz_path(fid: str) -> Path:
    return cache_dir() / "mesh" / f"{fid}_{CACHE_VER}.npz"


def _open_stream(url: str, timeout=60):
    req = urllib.request.Request(url, headers=UA)
    res = urllib.request.urlopen(req, timeout=timeout)
    if res.headers.get("Content-Encoding") == "gzip":
        return gzip.GzipFile(fileobj=res)
    return res


def convert(fid: str, url: str, code3: str) -> str:
    """（別プロセスで）CityGML を読みながら解析して、描ける網目を保存する。保存したファイルの場所を返す。"""
    s = _open_stream(url, timeout=120)
    try:
        b = nyc.parse_geojson(s, code3) if nyc.is_cell(code3) else parse_citygml(s)
    finally:
        s.close()
    lat0, lon0 = center_any(code3)
    verts = build_vertices(b, lat0, lon0)
    path = npz_path(fid)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.stem + ".tmp.npz")
    np.savez_compressed(tmp, verts=verts, org=np.array([lat0, lon0]), count=np.array([len(b)]))
    os.replace(tmp, path)
    return str(path)


def load_npz(path):
    with np.load(path) as z:
        lat0, lon0 = z["org"]
        return z["verts"], _unit(lat0, lon0) * R_KM, int(z["count"][0])


# ---------------------------------------------------------------- 読み込み係

class Loader:
    """目のまわりの建物を、ネットから取ってきて網目にする係。画面の側は want() と take() を呼ぶだけ。"""

    MAX_JOBS = 1                 # CityGML の解析は1つずつ（メモリを使いすぎないように）

    def __init__(self):
        self._lock = threading.Lock()
        self._catalog = {}           # 2次メッシュ → {3次メッシュ: [(fid, url)]}
        self._cat_busy = set()
        self._jobs = {}              # fid → Future
        self._failed = {}            # fid / 2次メッシュ → 失敗した時刻
        self._done = []              # (fid, code3, verts, org, count)
        self._loaded = set()         # 画面に渡した fid
        self._procs = set()
        self.error = ""
        self.busy = 0

    def shutdown(self):
        for pr in list(self._procs):
            try:
                pr.kill()
            except OSError:
                pass

    def _run(self, fid, url, code3):
        """CityGML の解析は重いので、別の python で行う（画面がかくかくしないように）。"""
        env = dict(os.environ)
        root = str(Path(__file__).resolve().parent.parent)
        env["PYTHONPATH"] = root + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        err = ""
        try:
            pr = subprocess.Popen([sys.executable, "-m", "soramado.plateau", fid, url, code3], env=env,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            self._procs.add(pr)
            try:
                out, err = pr.communicate(timeout=900)
            finally:
                self._procs.discard(pr)
            ok = pr.returncode == 0 and npz_path(fid).exists()
        except (OSError, subprocess.TimeoutExpired) as exc:
            ok, err = False, str(exc)
        with self._lock:
            self._jobs.pop(fid, None)
            if not ok:
                self._failed[fid] = time.time()
                self.error = (err or "").strip().splitlines()[-1] if err and err.strip() else "変換できませんでした"
                return
            self._loaded.add(fid)
        self._load(fid, code3, str(npz_path(fid)))

    def _fetch_cat(self, code2):
        try:
            cat = fetch_catalog(code2)
            with self._lock:
                self._catalog[code2] = cat
        except Exception as exc:  # noqa: BLE001
            with self._lock:
                self._failed[code2] = time.time()
                self.error = str(exc)
        finally:
            with self._lock:
                self._cat_busy.discard(code2)

    def want(self, codes3):
        """このメッシュの建物がほしい（近い順）。"""
        now = time.time()
        for code3 in codes3:
            code2 = code3[:6]
            with self._lock:
                cat = nyc.catalog(code3) if nyc.is_cell(code3) else self._catalog.get(code2)
                if cat is None:
                    if code2 not in self._cat_busy and now - self._failed.get(code2, 0) > 120:
                        self._cat_busy.add(code2)
                        threading.Thread(target=self._fetch_cat, args=(code2,), daemon=True).start()
                    continue
            for fid, url in cat.get(code3, []):
                if fid in self._loaded or fid in self._jobs:
                    continue
                p = npz_path(fid)
                if p.exists():
                    self._loaded.add(fid)
                    threading.Thread(target=self._load, args=(fid, code3, str(p)), daemon=True).start()
                    continue
                if now - self._failed.get(fid, 0) < 300 or len(self._jobs) >= self.MAX_JOBS:
                    continue
                t = threading.Thread(target=self._run, args=(fid, url, code3), daemon=True)
                self._jobs[fid] = t
                t.start()
        self.busy = len(self._jobs) + len(self._cat_busy)

    def _load(self, fid, code3, path):
        try:
            verts, org, count = load_npz(path)
            with self._lock:
                self._done.append((fid, code3, verts, org, count))
        except Exception:  # noqa: BLE001
            with self._lock:
                self._loaded.discard(fid)
            try:
                os.remove(path)
            except OSError:
                pass

    def take(self):
        with self._lock:
            d, self._done = self._done, []
        return d

    def forget(self, fid):
        """画面の側で捨てた建物（また近づいたら読み直す）。"""
        with self._lock:
            self._loaded.discard(fid)


if __name__ == "__main__":          # python3 -m soramado.plateau ファイルの名前 URL 3次メッシュ
    convert(sys.argv[1], sys.argv[2], sys.argv[3])
