"""日食・月食を探す（PyEphem の太陽・月の位置を使う）。

月食：満月のころ、月が地球の影（本影・半影）にどれだけ入るかを、地球中心から見た角度で調べる。
  本影の半径 = 1.02 ×（月の視差 + 太陽の視差 − 太陽の見かけの半径）
  半影の半径 = 1.02 ×（月の視差 + 太陽の視差 + 太陽の見かけの半径）
  （1.02 は地球の大気で影が少し大きくなる分。Danjon の方法）
日食：新月のころ、地球中心から見た太陽と月の離れ角が、月の視差などより小さければ、地球のどこかで日食になる。
  観測地での見え方は、その場所から見た太陽と月（地心視差を入れた位置）で調べる。
時刻の誤差は数分ほど（専門の予報とくらべて、おおよそ）。
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

try:
    import ephem
except ImportError:  # pragma: no cover
    ephem = None

EARTH_R_KM = 6378.137
AU_KM = 149597870.7
DJD = 2415020.0          # ephem の日付 = JD − 2415020


@dataclass
class Eclipse:
    kind: str                 # "solar" / "lunar"
    type: str                 # total / annular / hybrid / partial / penumbral
    jd_max: float             # 食の最大（地球全体）
    magnitude: float          # 食分（日食は地心での目安、月食は本影食分。半影食は半影食分）
    local: dict = field(default_factory=dict)   # 観測地での見え方

    @property
    def type_ja(self) -> str:
        from .i18n import tr
        return tr(self._type_ja())

    def _type_ja(self) -> str:
        if self.kind == "lunar":
            return {"total": "皆既月食", "partial": "部分月食", "penumbral": "半影月食"}[self.type]
        return {"total": "皆既日食", "annular": "金環日食", "hybrid": "金環皆既日食",
                "partial": "部分日食"}[self.type]


def available() -> bool:
    return ephem is not None


def _bodies(jd, obs=None):
    d = ephem.Date(jd - DJD)
    if obs is None:
        s, m = ephem.Sun(d), ephem.Moon(d)
    else:
        obs.date = d
        s, m = ephem.Sun(obs), ephem.Moon(obs)
    return s, m


def _geo_params(jd):
    """地心での量 [rad]: 太陽と月の離れ角、太陽・月の見かけの半径、月・太陽の視差。"""
    s, m = _bodies(jd)
    sep = float(ephem.separation(s, m))
    rs = math.radians(s.size / 3600.0) / 2
    rm = math.radians(m.size / 3600.0) / 2
    pm = math.asin(EARTH_R_KM / (m.earth_distance * AU_KM))
    ps = math.asin(EARTH_R_KM / (s.earth_distance * AU_KM))
    return sep, rs, rm, pm, ps


def _minimize(fn, a, b, tol=1e-5):
    """黄金分割法で fn の最小の位置を探す。"""
    g = (math.sqrt(5) - 1) / 2
    c, d = b - g * (b - a), a + g * (b - a)
    fc, fd = fn(c), fn(d)
    while b - a > tol:
        if fc < fd:
            b, d, fd = d, c, fc
            c = b - g * (b - a)
            fc = fn(c)
        else:
            a, c, fc = c, d, fd
            d = a + g * (b - a)
            fd = fn(d)
    return (a + b) / 2


def _root(fn, a, b, tol=1e-5):
    """fn(a) と fn(b) の符号がちがうとき、fn = 0 の時刻を二分法で探す。"""
    fa = fn(a)
    for _ in range(60):
        mid = (a + b) / 2
        fm = fn(mid)
        if (fm < 0) == (fa < 0):
            a, fa = mid, fm
        else:
            b = mid
        if b - a < tol:
            break
    return (a + b) / 2


# ---------------------------------------------------------------- 月食

def _lunar_at(jd):
    sep, rs, rm, pm, ps = _geo_params(jd)
    d = math.pi - sep                          # 月と「地球の影の中心（太陽の反対）」の離れ角
    umbra = 1.02 * (pm + ps - rs)
    pen = 1.02 * (pm + ps + rs)
    return d, rm, umbra, pen


def lunar_eclipse_near(jd_full: float) -> Eclipse | None:
    jd = _minimize(lambda t: _lunar_at(t)[0], jd_full - 0.4, jd_full + 0.4)
    d, rm, umbra, pen = _lunar_at(jd)
    if d - rm >= pen:
        return None
    if d - rm < umbra:
        typ = "total" if d + rm < umbra else "partial"
        mag = (umbra - d + rm) / (2 * rm)
    else:
        typ = "penumbral"
        mag = (pen - d + rm) / (2 * rm)
    ec = Eclipse("lunar", typ, jd, mag)
    # 始まりと終わり（半影食・部分食・皆既食）
    span = 0.25
    contacts = {}
    for name, fn in (("pen", lambda t: (lambda x: x[0] - x[1] - x[3])(_lunar_at(t))),
                     ("umb", lambda t: (lambda x: x[0] - x[1] - x[2])(_lunar_at(t))),
                     ("tot", lambda t: (lambda x: x[0] + x[1] - x[2])(_lunar_at(t)))):
        if fn(jd) < 0:
            contacts[name] = (_root(fn, jd - span, jd), _root(fn, jd, jd + span))
    ec.local["contacts"] = contacts
    return ec


# ---------------------------------------------------------------- 日食

def solar_eclipse_near(jd_new: float) -> Eclipse | None:
    jd = _minimize(lambda t: _geo_params(t)[0], jd_new - 0.4, jd_new + 0.4)
    sep, rs, rm, pm, ps = _geo_params(jd)
    if sep >= pm - ps + rs + rm:
        return None
    # 月の影の軸が地球に当たるか（中心食）。地球の半径に相当する角度 = 月の視差 − 太陽の視差
    if sep < (pm - ps) * 0.997:
        # 地上から見ると、月は地心より約1〜2%大きく見える（地球の半径ぶん月に近いので）
        # 影の軸が地球の中心近くを通るほど、月の真下の地点は月に近い
        x = sep / max(pm - ps, 1e-9)
        rm_top = rm * (1 + math.sin(pm) * math.sqrt(max(0.0, 1 - x * x)))
        if rm >= rs:
            typ = "total"
        elif rm_top >= rs:
            typ = "hybrid"
        else:
            typ = "annular"
    else:
        typ = "partial"
    mag = (pm - ps + rs + rm - sep) / (2 * rs)
    return Eclipse("solar", typ, jd, min(mag, 1.0) if typ == "partial" else rm / rs)


def overlap_fraction(rs: float, rm: float, d: float) -> float:
    """太陽（半径 rs）が月（半径 rm）にかくされる面積の割合。d は中心の間の角度。"""
    if d >= rs + rm:
        return 0.0
    if d <= abs(rm - rs):
        return 1.0 if rm >= rs else (rm * rm) / (rs * rs)
    a = rs * rs * math.acos((d * d + rs * rs - rm * rm) / (2 * d * rs))
    b = rm * rm * math.acos((d * d + rm * rm - rs * rs) / (2 * d * rm))
    c = 0.5 * math.sqrt(max(0.0, (-d + rs + rm) * (d + rs - rm) * (d - rs + rm) * (d + rs + rm)))
    return (a + b - c) / (math.pi * rs * rs)


def _observer(lat, lon):
    o = ephem.Observer()
    o.lat, o.lon = str(lat), str(lon)
    o.elevation = 0
    o.pressure = 0          # 大気の浮き上がりは入れない
    return o


def solar_local(ec: Eclipse, lat: float, lon: float):
    """観測地での日食：見えるか、いちばん欠けるときの時刻・食分・面積の割合、太陽の高度。"""
    obs = _observer(lat, lon)

    def state(t):
        s, m = _bodies(t, obs)
        d = float(ephem.separation(s, m))
        rs = math.radians(s.size / 3600.0) / 2
        rm = math.radians(m.size / 3600.0) / 2
        return d, rs, rm, math.degrees(float(s.alt))

    best = None
    t = ec.jd_max - 0.15
    while t <= ec.jd_max + 0.15:
        d, rs, rm, alt = state(t)
        if d < rs + rm and (best is None or d < best[1]):
            best = (t, d)
        t += 2.0 / 1440
    if best is None:
        ec.local = {"visible": False}
        return
    tm = _minimize(lambda x: state(x)[0], best[0] - 3 / 1440, best[0] + 3 / 1440, 1e-6)
    d, rs, rm, alt = state(tm)
    mag = (rs + rm - d) / (2 * rs)
    frac = overlap_fraction(rs, rm, d)
    kind = "partial"
    if d <= abs(rm - rs):
        kind = "total" if rm >= rs else "annular"
    # 始まりと終わり
    f = lambda x: (lambda s: s[0] - s[1] - s[2])(state(x))
    t1 = _root(f, tm - 0.15, tm) if f(tm - 0.15) > 0 else None
    t2 = _root(f, tm, tm + 0.15) if f(tm + 0.15) > 0 else None
    alt1 = state(t1)[3] if t1 else None
    alt2 = state(t2)[3] if t2 else None
    vis = alt > 0 or (alt1 is not None and alt1 > 0) or (alt2 is not None and alt2 > 0)
    ec.local = {"visible": vis, "jd": tm, "mag": mag, "frac": frac, "alt": alt, "type": kind,
                "start": t1, "end": t2, "alt_start": alt1, "alt_end": alt2}


def lunar_local(ec: Eclipse, lat: float, lon: float):
    """観測地での月食：月が地平線の上にあるか。"""
    obs = _observer(lat, lon)

    def alt(t):
        obs.date = ephem.Date(t - DJD)
        return math.degrees(float(ephem.Moon(obs).alt))

    c = ec.local.get("contacts", {})
    key = "umb" if "umb" in c else "pen"
    t1, t2 = c.get(key, (ec.jd_max, ec.jd_max))
    a_max = alt(ec.jd_max)
    samples = [alt(t1 + (t2 - t1) * k / 20) for k in range(21)]
    ec.local.update({"visible": max(samples) > 0, "alt": a_max, "all": min(samples) > 0,
                     "start": t1, "end": t2, "alt_start": samples[0], "alt_end": samples[-1]})


# ---------------------------------------------------------------- まとめて探す

def search(jd_start: float, years: float, lat: float, lon: float) -> list[Eclipse]:
    if ephem is None:
        return []
    out = []
    end = jd_start + years * 365.25
    d = ephem.Date(jd_start - DJD)
    while True:
        fm = ephem.next_full_moon(d)
        nm = ephem.next_new_moon(d)
        jf, jn = float(fm) + DJD, float(nm) + DJD
        if min(jf, jn) > end:
            break
        if jf < jn:
            ec = lunar_eclipse_near(jf)
            if ec:
                lunar_local(ec, lat, lon)
                out.append(ec)
            d = ephem.Date(fm + 1)
        else:
            ec = solar_eclipse_near(jn)
            if ec:
                solar_local(ec, lat, lon)
                out.append(ec)
            d = ephem.Date(nm + 1)
    return [e for e in out if jd_start <= e.jd_max <= end]


def sun_light_fraction(p, sun, sun_r, occ, occ_r) -> float:
    """位置 p から見た太陽（中心 sun・半径 sun_r）が、occ（半径 occ_r）にかくされずに見える割合。"""
    import numpy as np
    ds = np.asarray(sun) - p
    do = np.asarray(occ) - p
    ls, lo = float(np.linalg.norm(ds)), float(np.linalg.norm(do))
    if lo >= ls or lo <= occ_r:
        return 1.0
    rs = math.asin(min(1.0, sun_r / ls))
    ro = math.asin(min(1.0, occ_r / lo))
    d = math.atan2(float(np.linalg.norm(np.cross(ds, do))), float(np.dot(ds, do)))
    return 1.0 - overlap_fraction(rs, ro, d)


# ---------------------------------------------------------------- 日食めぐり：いちばんよく見える場所

def greatest_point(jd: float):
    """その時刻に、月の影の軸が地球に当たる場所（緯度・経度 [度]）。当たらなければ、軸にいちばん近い地点。"""
    import numpy as np
    s, m = _bodies(jd)

    def vec(b):
        ra, dec, r = float(b.g_ra), float(b.g_dec), float(b.earth_distance)
        return np.array([math.cos(dec) * math.cos(ra), math.cos(dec) * math.sin(ra), math.sin(dec)]) * r
    S, M = vec(s), vec(m)
    u = M - S
    u /= np.linalg.norm(u)
    R = EARTH_R_KM / AU_KM
    b = float(np.dot(M, u))
    c = float(np.dot(M, M)) - R * R
    disc = b * b - c
    if disc >= 0:
        t = -b - math.sqrt(disc)
        P = M + u * t
        hit = True
    else:
        t = -b
        P = M + u * t                                   # 軸のうち、地球の中心にいちばん近いところ
        P = P / np.linalg.norm(P) * R
        hit = False
    o = ephem.Observer()
    o.lon, o.lat, o.elevation = "0", "0", 0
    o.date = ephem.Date(jd - DJD)
    gst = float(o.sidereal_time())
    ra = math.atan2(P[1], P[0])
    lat = math.degrees(math.asin(max(-1.0, min(1.0, P[2] / np.linalg.norm(P)))))
    lon = math.degrees((ra - gst + math.pi) % (2 * math.pi) - math.pi)
    return lat, lon, hit


def central_duration(lat: float, lon: float, jd_guess: float):
    """その場所での皆既（または金環）の続く時間 [秒] と、真ん中の時刻 JD。中心食でなければ (0, 最大の時刻)。"""
    obs = _observer(lat, lon)

    def gap(t):
        obs.date = ephem.Date(t - DJD)
        s, m = ephem.Sun(obs), ephem.Moon(obs)
        d = float(ephem.separation(s, m))
        rs = math.radians(s.size / 3600.0) / 2
        rm = math.radians(m.size / 3600.0) / 2
        return d - abs(rm - rs)
    tm = _minimize(gap, jd_guess - 0.08, jd_guess + 0.08, 1e-7)
    if gap(tm) > 0:
        return 0.0, tm
    t1 = _root(gap, tm - 0.01, tm, 1e-8) if gap(tm - 0.01) > 0 else tm - 0.01
    t2 = _root(gap, tm, tm + 0.01, 1e-8) if gap(tm + 0.01) > 0 else tm + 0.01
    return (t2 - t1) * 86400.0, tm


def best_in_japan(ec: Eclipse, places):
    """日本の場所（名前, 緯度, 経度）の中で、その日食がいちばん深く・長く見えるところ。
    戻り値: (名前, 緯度, 経度, 太陽がかくれる割合, 皆既・金環の秒数, 最大の時刻 JD)。日本からあまり見えなければ None。"""
    probe = Eclipse(ec.kind, ec.type, ec.jd_max, ec.magnitude)
    solar_local(probe, 36.0, 138.0)
    if not probe.local.get("visible") or probe.local.get("frac", 0.0) < 0.5:
        return None
    best = None
    for name, la, lo in places:
        e2 = Eclipse(ec.kind, ec.type, ec.jd_max, ec.magnitude)
        solar_local(e2, la, lo)
        L = e2.local
        if L.get("visible") and L.get("alt", -1) > 0 and (best is None or L["frac"] > best[3] + 1e-6):
            best = (name, la, lo, L["frac"], L["jd"])
    if best is None:
        return None
    name, la, lo, frac, jd = best
    dur, tm = central_duration(la, lo, jd)
    return name, la, lo, frac, dur, (tm if dur > 0 else jd)


def central_eclipses(jd_start: float, years: float):
    """これからの皆既・金環・金環皆既日食と、いちばんよく見える場所・続く時間。"""
    out = []
    for ec in search(jd_start, years, 0.0, 0.0):
        if ec.kind != "solar" or ec.type not in ("total", "annular", "hybrid"):
            continue
        lat, lon, hit = greatest_point(ec.jd_max)
        if not hit:
            continue
        dur, tm = central_duration(lat, lon, ec.jd_max)
        ec.local = {"best": (lat, lon), "duration": dur, "jd": tm}
        out.append(ec)
    return out


# 日本で日食を見る場所の候補（都道府県庁のある街と、いくつかの島・岬）
JP_PLACES = [
    ("札幌", 43.06, 141.35), ("青森", 40.82, 140.74), ("盛岡", 39.70, 141.15), ("仙台", 38.27, 140.87),
    ("秋田", 39.72, 140.10), ("山形", 38.24, 140.36), ("福島", 37.75, 140.47), ("水戸", 36.37, 140.47),
    ("宇都宮", 36.57, 139.88), ("前橋", 36.39, 139.06), ("さいたま", 35.86, 139.65), ("千葉", 35.60, 140.12),
    ("東京", 35.68, 139.77), ("横浜", 35.45, 139.64), ("新潟", 37.90, 139.02), ("富山", 36.70, 137.21),
    ("金沢", 36.59, 136.63), ("福井", 36.07, 136.22), ("甲府", 35.66, 138.57), ("長野", 36.65, 138.18),
    ("岐阜", 35.39, 136.72), ("静岡", 34.98, 138.38), ("名古屋", 35.18, 136.91), ("津", 34.73, 136.51),
    ("大津", 35.00, 135.87), ("京都", 35.02, 135.76), ("大阪", 34.69, 135.50), ("神戸", 34.69, 135.18),
    ("奈良", 34.69, 135.83), ("和歌山", 34.23, 135.17), ("鳥取", 35.50, 134.24), ("松江", 35.47, 133.05),
    ("岡山", 34.66, 133.93), ("広島", 34.39, 132.46), ("山口", 34.19, 131.47), ("徳島", 34.07, 134.56),
    ("高松", 34.34, 134.04), ("松山", 33.84, 132.77), ("高知", 33.56, 133.53), ("福岡", 33.59, 130.40),
    ("佐賀", 33.25, 130.30), ("長崎", 32.74, 129.87), ("熊本", 32.79, 130.74), ("大分", 33.24, 131.61),
    ("宮崎", 31.91, 131.42), ("鹿児島", 31.56, 130.56), ("那覇", 26.21, 127.68),
    ("稚内", 45.42, 141.67), ("釧路", 42.98, 144.38), ("函館", 41.77, 140.73), ("輪島", 37.39, 136.90),
    ("佐渡", 38.02, 138.37), ("銚子", 35.73, 140.83), ("八丈島", 33.11, 139.79), ("父島", 27.09, 142.19),
    ("屋久島", 30.34, 130.53), ("奄美", 28.38, 129.49), ("石垣島", 24.34, 124.16), ("宮古島", 24.80, 125.28),
]


# 場所の名前の目安（日食のいちばんよく見える場所が、どのあたりか）
WORLD_REF = [
    ("レイキャビク", 64.15, -21.94), ("マドリード", 40.42, -3.70), ("ロンドン", 51.51, -0.13), ("パリ", 48.86, 2.35),
    ("ローマ", 41.90, 12.50), ("カイロ", 30.04, 31.24), ("ルクソール", 25.69, 32.64), ("リヤド", 24.71, 46.68),
    ("イスタンブール", 41.01, 28.98), ("モスクワ", 55.76, 37.62), ("ナイロビ", -1.29, 36.82), ("ケープタウン", -33.92, 18.42),
    ("ラゴス", 6.52, 3.38), ("ダカール", 14.72, -17.47), ("ニューデリー", 28.61, 77.21), ("ムンバイ", 19.08, 72.88),
    ("北京", 39.90, 116.40), ("上海", 31.23, 121.47), ("ソウル", 37.57, 126.98), ("東京", 35.68, 139.77),
    ("バンコク", 13.76, 100.50), ("シンガポール", 1.35, 103.82), ("ジャカルタ", -6.21, 106.85), ("マニラ", 14.60, 120.98),
    ("シドニー", -33.87, 151.21), ("パース", -31.95, 115.86), ("ダーウィン", -12.46, 130.84), ("オークランド", -36.85, 174.76),
    ("ホノルル", 21.31, -157.86), ("アンカレッジ", 61.22, -149.90), ("バンクーバー", 49.28, -123.12), ("ロサンゼルス", 34.05, -118.24),
    ("デンバー", 39.74, -104.99), ("シカゴ", 41.88, -87.63), ("ニューヨーク", 40.71, -74.01), ("メキシコシティ", 19.43, -99.13),
    ("ボゴタ", 4.71, -74.07), ("リマ", -12.05, -77.04), ("サンティアゴ", -33.45, -70.67), ("ブエノスアイレス", -34.60, -58.38),
    ("サンパウロ", -23.55, -46.63), ("ヌーク（グリーンランド）", 64.18, -51.72), ("ウランバートル", 47.89, 106.91),
    ("テヘラン", 35.69, 51.39), ("アディスアベバ", 9.03, 38.74), ("マダガスカル", -18.88, 47.51), ("南極（昭和基地）", -69.0, 39.58),
]


def place_hint(lat: float, lon: float) -> str:
    """その場所が、どのあたりかの目安（いちばん近い街と距離）。"""
    def dist(a, b, c, d):
        a, b, c, d = map(math.radians, (a, b, c, d))
        return 6371.0 * math.acos(max(-1.0, min(1.0, math.sin(a) * math.sin(c) + math.cos(a) * math.cos(c) * math.cos(b - d))))
    name, la, lo = min(WORLD_REF, key=lambda r: dist(lat, lon, r[1], r[2]))
    km = dist(lat, lon, la, lo)
    ns = f"{'北' if lat >= 0 else '南'}緯{abs(lat):.1f}°"
    ew = f"{'東' if lon >= 0 else '西'}経{abs(lon):.1f}°"
    if km < 150:
        return f"{name}（{ns} {ew}）"
    if km < 1500:
        return f"{name}から約{round(km, -1):.0f}km（{ns} {ew}）"
    return f"{ns} {ew}"
