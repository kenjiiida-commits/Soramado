"""地球（日本）の地形：国土地理院の標高タイルと写真タイル。

- 標高タイル dem_png（ズーム14まで、1画素の値から標高を出す）
- 写真タイル seamlessphoto（全国シームレス写真）
出典：国土地理院（地理院タイル）

飛んでいる場所のまわりのタイルだけを、別スレッドで少しずつ取ってきて、
ディスク（~/.local/share/Soramado/gsi/…）に残しておく。2回目からはすぐ出る。

「パッチ」= 中心のまわりの n×n 枚のタイルをつないだ正方形（ウェブ地図のメルカトル）。
 近景は z13（1画素 約15m・幅 約40km）、遠景は z9（1画素 約250m・幅 約640km）。
"""

from __future__ import annotations

import math
import queue
import threading
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np

from .cosmos import data_dir

URLS = {
    # 日本：国土地理院
    "dem": "https://cyberjapandata.gsi.go.jp/xyz/dem_png/{z}/{x}/{y}.png",
    "photo": "https://cyberjapandata.gsi.go.jp/xyz/seamlessphoto/{z}/{x}/{y}.jpg",
    # 世界：Terrain Tiles（Mapzen / AWS、SRTM など）と Sentinel-2 cloudless 2016（EOX、CC BY 4.0）
    "wdem": "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png",
    "wphoto": "https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless_3857/default/g/{z}/{y}/{x}.jpg",
}
EXT = {"dem": "png", "photo": "jpg", "wdem": "png", "wphoto": "jpg"}
CREDIT_WORLD = ("地形：Terrain Tiles（Mapzen / AWS：SRTM・GMTED・ETOPO1 ほか）　写真：Sentinel-2 cloudless - https://s2maps.eu "
                "by EOX IT Services GmbH (Contains modified Copernicus Sentinel data 2016 & 2017)")


def kind(layer: str) -> str:
    """"dem"（標高）か "photo"（写真）か。"""
    return "dem" if layer.endswith("dem") else "photo"


def layers_for(lat: float, lon: float):
    """その場所で使うタイル：日本は国土地理院、それ以外は世界のもの。"""
    return ("dem", "photo") if in_japan(lat, lon) else ("wdem", "wphoto")


def decode_terrarium(rgb: np.ndarray) -> np.ndarray:
    """Terrain Tiles（terrarium）の画素 → 標高 [m]：(R×256 + G + B/256) − 32768。海は海面（0）にする。"""
    rgb = rgb.astype(np.float64)
    h = rgb[..., 0] * 256.0 + rgb[..., 1] + rgb[..., 2] / 256.0 - 32768.0
    return np.maximum(h, 0.0)
CREDIT = "国土地理院（地理院タイル：標高タイル・全国最新写真（シームレス））"
CREDIT_EN = "GSI Japan (GSI Tiles: elevation and seamless photo)"

# (ズーム, 一辺のタイル数)。粗いものから先に取ってくる（すぐに山の形だけでも出るように）
LEVELS = {"near": (13, 10), "far": (9, 10), "coarse": (7, 8)}
LEVELS_NORMAL = dict(LEVELS)
LEVELS_LIGHT = {"near": (13, 6), "far": (9, 6), "coarse": (7, 6)}     # 軽いモード（写真のメモリが約3分の1）
MESH_SIZE = {"rings": 120, "segs": 360}


def set_light(on: bool):
    LEVELS.clear()
    LEVELS.update(LEVELS_LIGHT if on else LEVELS_NORMAL)
    MESH_SIZE.update({"rings": 80, "segs": 240} if on else {"rings": 120, "segs": 360})
ORDER = ("coarse", "far", "near")
TILE = 256

# 空を飛んで行ける、日本の見どころ（名前, 緯度, 経度, 着いたときの地面からの高さ[km]）
SCENIC_WORLD = [
    ("エベレスト", 27.9881, 86.9250, 1.5), ("グランドキャニオン", 36.1069, -112.1129, 1.5),
    ("ヨセミテ", 37.7456, -119.5936, 1.0), ("マッターホルン", 45.9763, 7.6586, 1.0),
    ("キリマンジャロ", -3.0674, 37.3556, 1.5), ("ウユニ塩湖", -20.1338, -67.4891, 1.0),
    ("イグアスの滝", -25.6953, -54.4367, 0.8), ("ハワイ・マウナケア", 19.8207, -155.4681, 1.5),
    ("アイスランド・シンクヴェトリル", 64.2559, -21.1299, 1.0), ("ナイアガラの滝", 43.0962, -79.0377, 0.6),
    ("ノルウェー・ガイランゲルフィヨルド", 62.1015, 7.2065, 0.8), ("パタゴニア・フィッツロイ", -49.2714, -73.0430, 1.5),
]

# 3D都市モデル（PLATEAU）の建物が並ぶ街。(名前, 見る場所の緯度, 経度, 高さkm, 見る先の緯度, 経度)
SCENIC_CITY = [
    ("あべのハルカス", 34.6325, 135.5050, 0.35, 34.6459, 135.5135),
    ("梅田", 34.6885, 135.4885, 0.40, 34.7025, 135.4959),
    ("大阪城", 34.6765, 135.5150, 0.30, 34.6873, 135.5262),
    ("東京駅・丸の内", 35.6685, 139.7585, 0.40, 35.6812, 139.7671),
    ("新宿の高層ビル", 35.6785, 139.6820, 0.45, 35.6896, 139.6917),
    ("東京スカイツリー", 35.6975, 139.8000, 0.50, 35.7101, 139.8107),
    ("東京タワー", 35.6461, 139.7364, 0.35, 35.6586, 139.7454),
    ("渋谷", 35.6470, 139.6930, 0.35, 35.6585, 139.7022),
    ("六本木ヒルズ", 35.6480, 139.7200, 0.40, 35.6605, 139.7292),
    ("虎ノ門ヒルズ", 35.6545, 139.7410, 0.40, 35.6667, 139.7497),
    ("お台場・レインボーブリッジ", 35.6240, 139.7770, 0.30, 35.6366, 139.7634),
    ("池袋サンシャイン60", 35.7165, 139.7105, 0.35, 35.7290, 139.7196),
    ("横浜みなとみらい", 35.4440, 139.6230, 0.35, 35.4555, 139.6322),
    ("名古屋駅", 35.1590, 136.8730, 0.35, 35.1709, 136.8815),
    ("札幌", 43.0560, 141.3430, 0.35, 43.0687, 141.3508),
    ("福岡・天神", 33.5780, 130.3920, 0.35, 33.5902, 130.3990),
]

SCENIC = [
    ("富士山", 35.3606, 138.7274, 1.2), ("立山・黒部", 36.5763, 137.6194, 1.0), ("槍ヶ岳", 36.3420, 137.6476, 0.8),
    ("阿蘇山", 32.8841, 131.1040, 1.0), ("桜島", 31.5853, 130.6573, 1.0), ("屋久島", 30.3400, 130.5300, 1.5),
    ("六甲山", 34.7780, 135.2640, 0.6), ("琵琶湖", 35.2500, 136.0800, 1.5), ("瀬戸大橋", 34.3720, 133.8150, 0.6),
    ("知床", 44.0700, 145.0600, 1.5), ("十和田湖", 40.4600, 140.8900, 1.0), ("宮古島", 24.8050, 125.2810, 1.2),
]

# だいたい日本のまわり（ここから外は取りに行かない）
JAPAN = (20.0, 46.5, 122.0, 154.5)       # 南, 北, 西, 東


# 日本の範囲（いくつかの四角で、となりの国にかからないように）：(南, 北, 西, 東)
JAPAN_BOXES = [
    (24.0, 31.0, 122.9, 131.5),     # 沖縄・先島
    (30.9, 34.8, 128.5, 132.2),     # 九州・対馬
    (33.0, 41.6, 130.8, 142.2),     # 本州・四国
    (41.3, 45.7, 139.3, 146.0),     # 北海道
    (24.0, 34.0, 138.5, 142.5),     # 伊豆・小笠原
]


def in_japan(lat: float, lon: float, margin: float = 0.0) -> bool:
    return any(s - margin <= lat <= n + margin and w - margin <= lon <= e + margin for s, n, w, e in JAPAN_BOXES)


def cache_dir() -> Path:
    return data_dir() / "gsi"


def tile_path(layer: str, z: int, x: int, y: int) -> Path:
    root = cache_dir() if layer in ("dem", "photo") else cache_dir().parent / "world"
    return root / layer / str(z) / str(x) / f"{y}.{EXT[layer]}"


# ---------------------------------------------------------------- 座標

def lonlat_to_px(lon, lat, z):
    """経度・緯度 → そのズームでの全体の画素位置（ウェブメルカトル）。"""
    n = TILE * (2 ** z)
    lat = np.clip(lat, -85.0, 85.0)
    x = (np.asarray(lon) + 180.0) / 360.0 * n
    s = np.sin(np.radians(lat))
    y = (0.5 - np.log((1 + s) / (1 - s)) / (4 * math.pi)) * n
    return x, y


def tile_of(lon, lat, z):
    x, y = lonlat_to_px(lon, lat, z)
    return int(x // TILE), int(y // TILE)


# ---------------------------------------------------------------- 標高タイルの読み方

def decode_dem(rgb: np.ndarray) -> np.ndarray:
    """dem_png の画素 → 標高 [m]。データがないところ（海など）は NaN。
    x = 2^16 R + 2^8 G + B、x < 2^23 なら 0.01x、x = 2^23 は無効、それより上は 0.01(x − 2^24)。"""
    rgb = rgb.astype(np.int64)
    x = (rgb[..., 0] << 16) + (rgb[..., 1] << 8) + rgb[..., 2]
    h = np.where(x < 2 ** 23, x, x - 2 ** 24).astype(np.float64) * 0.01
    h[x == 2 ** 23] = np.nan
    return h


def _read_image(path: Path, layer: str):
    """タイルの画像を numpy に。標高は [256,256] m、写真は [256,256,3] uint8。読めなければ None。"""
    from PySide6.QtGui import QImage
    img = QImage(str(path))
    if img.isNull():
        return None
    img = img.convertToFormat(QImage.Format_RGB888)
    w, h = img.width(), img.height()
    a = np.frombuffer(img.constBits(), np.uint8, count=img.bytesPerLine() * h).reshape(h, img.bytesPerLine())
    a = a[:, : w * 3].reshape(h, w, 3).copy()
    if (w, h) != (TILE, TILE):
        return None
    if layer == "dem":
        return decode_dem(a)
    if layer == "wdem":
        return decode_terrarium(a)
    return a


# ---------------------------------------------------------------- 取ってくる係

class Fetcher:
    """タイルを別スレッドで取ってくる。新しく頼まれたもの（いまの場所）を先に取る。"""

    THREADS = 4

    def __init__(self):
        self._q: queue.PriorityQueue = queue.PriorityQueue()
        self._seq = 0
        self._want: set = set()
        self._lock = threading.Lock()
        self.done: list = []            # 取れたタイル（呼ぶ側が拾う）
        self.failed = 0
        self.fetched = 0
        self.fail_count: dict = {}      # タイル → 取れなかった回数（込み合い・時間切れなど）
        self._threads = []
        self._stop = False

    def _start(self):
        if self._threads:
            return
        for _ in range(self.THREADS):
            t = threading.Thread(target=self._run, daemon=True)
            t.start()
            self._threads.append(t)

    def request(self, layer, z, x, y, bulk=False):
        """取りに行く。ズームの小さい（粗い）ものから先に。まとめて保存（bulk）はいちばん後回し。"""
        key = (layer, z, x, y)
        with self._lock:
            if key in self._want:
                return
            self._want.add(key)
            self._seq += 1
            seq = self._seq
        self._start()
        self._q.put(((100 if bulk else 0) + z, seq, key))

    def is_wanted(self, key) -> bool:
        with self._lock:
            return key in self._want

    def pending(self) -> int:
        with self._lock:
            return len(self._want)

    def forget_pending(self):
        """まだ取っていない頼みごとを捨てる（遠くへ飛んだとき）。"""
        with self._lock:
            self._want.clear()
        try:
            while True:
                self._q.get_nowait()
        except queue.Empty:
            pass

    def _run(self):
        while not self._stop:
            _prio, _seq, key = self._q.get()
            with self._lock:
                if key not in self._want:
                    continue
            layer, z, x, y = key
            path = tile_path(layer, z, x, y)
            ok = False
            try:
                req = urllib.request.Request(URLS[layer].format(z=z, x=x, y=y),
                                             headers={"User-Agent": "Soramado (space simulator)"})
                with urllib.request.urlopen(req, timeout=20) as res:
                    data = res.read()
                path.parent.mkdir(parents=True, exist_ok=True)
                tmp = path.with_suffix(".part")
                tmp.write_bytes(data)
                tmp.replace(path)
                ok = True
                self.fetched += 1
            except urllib.error.HTTPError as e:
                if e.code == 404:                       # そこにはタイルがない（海や国外）
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.with_suffix(".none").touch()
                    ok = True
                else:
                    self.failed += 1
                    self.fail_count[key] = self.fail_count.get(key, 0) + 1
            except Exception:
                self.failed += 1
                self.fail_count[key] = self.fail_count.get(key, 0) + 1
            with self._lock:
                self._want.discard(key)
                if ok:
                    self.done.append(key)


FETCHER = Fetcher()


def offline() -> bool:
    """ネットにつながらないと分かったら、取りに行くのをやめる目安（3回続けて失敗）。"""
    return FETCHER.failed >= 30 and FETCHER.fetched == 0


# ---------------------------------------------------------------- パッチ（タイルをつないだ正方形）

class Patch:
    """中心のまわりの n×n 枚のタイルをつないだ、標高と写真。"""

    def __init__(self, level: str, lat: float, lon: float, z: int = None):
        self.level = level
        self.z, self.n = LEVELS[level]
        if z is not None:
            self.z = z                      # 高く飛ぶときは「中くらい」を1段粗く（同じメモリで4倍の広さ）
        cx, cy = tile_of(lon, lat, self.z)
        self.x0 = cx - self.n // 2
        self.y0 = cy - self.n // 2
        size = self.n * TILE
        self.height = np.full((size, size), np.nan, np.float32)     # [m]（まだないところは NaN）
        self.photo = np.zeros((size, size, 4), np.uint8)            # RGBA（まだないところは透明）
        self.layers = layers_for(lat, lon)
        self.have = {self.layers[0]: set(), self.layers[1]: set()}
        self.version = 0            # 中身が変わるたびに増える（描く側が見て作り直す）
        self.photo_version = 0
        self.lat, self.lon = lat, lon

    def tiles(self):
        for j in range(self.n):
            for i in range(self.n):
                yield self.x0 + i, self.y0 + j

    def center_px(self):
        return (self.x0 + self.n / 2) * TILE, (self.y0 + self.n / 2) * TILE

    def contains(self, lat, lon, margin=0.25) -> bool:
        """(lat, lon) がパッチの真ん中あたり（端から margin の割合より内側）にあるか。"""
        x, y = lonlat_to_px(lon, lat, self.z)
        u = (x / TILE - self.x0) / self.n
        v = (y / TILE - self.y0) / self.n
        return margin <= u <= 1 - margin and margin <= v <= 1 - margin

    def load(self, fetch=True) -> int:
        """ディスクにあるタイルを全部読み込み、ないものは取りに行く。読み込んだ数を返す。"""
        return self.load_some(10 ** 9, fetch)

    def load_some(self, budget: int, fetch=True) -> int:
        """ディスクにあるタイルを budget 枚まで読み込む（真ん中から）。ないものは取りに行く。"""
        got = 0
        if not hasattr(self, "_order"):
            cx, cy = self.x0 + self.n / 2, self.y0 + self.n / 2
            self._order = sorted(self.tiles(), key=lambda t: (t[0] + 0.5 - cx) ** 2 + (t[1] + 0.5 - cy) ** 2)
            self._asked = set()
        ask = []
        for x, y in self._order:
            for layer in self.layers:
                if (x, y) in self.have[layer] or (layer, x, y) in self._asked:
                    continue                               # 取りに行ったものは take_done で読む
                if got >= budget:
                    break
                if self._load_tile(layer, x, y):
                    got += 1
                elif fetch:
                    self._asked.add((layer, x, y))
                    ask.append((layer, x, y))
        if not offline():
            for layer, x, y in ask:                    # 真ん中から順に
                FETCHER.request(layer, self.z, x, y)
        if got:
            self.version += 1
        return got

    def _load_tile(self, layer, x, y) -> bool:
        path = tile_path(layer, self.z, x, y)
        i, j = x - self.x0, y - self.y0
        sl = (slice(j * TILE, (j + 1) * TILE), slice(i * TILE, (i + 1) * TILE))
        if path.with_suffix(".none").exists():
            if kind(layer) == "dem":
                self.height[sl] = 0.0                     # タイルがない＝海
            self.have[layer].add((x, y))
            return True
        if not path.exists():
            return False
        a = _read_image(path, layer)
        if a is None:
            path.unlink(missing_ok=True)
            return False
        if kind(layer) == "dem":
            self.height[sl] = np.nan_to_num(a, nan=0.0).astype(np.float32)
        else:
            self.photo[sl[0], sl[1], :3] = a
            self.photo[sl[0], sl[1], 3] = 255
            self.photo_version += 1
        self.have[layer].add((x, y))
        return True

    def take_done(self) -> int:
        """取ってきたタイルのうち、このパッチのものを読み込む。"""
        got = 0
        with FETCHER._lock:
            done, FETCHER.done[:] = list(FETCHER.done), []
        rest = []
        for layer, z, x, y in done:
            if layer in self.have and z == self.z and self.x0 <= x < self.x0 + self.n and self.y0 <= y < self.y0 + self.n:
                if (x, y) not in self.have[layer] and self._load_tile(layer, x, y):
                    got += 1
            else:
                rest.append((layer, z, x, y))
        if rest:
            with FETCHER._lock:
                FETCHER.done.extend(rest)
        if got:
            self.version += 1
        return got

    def complete(self) -> float:
        total = 2 * self.n * self.n
        return sum(len(v) for v in self.have.values()) / total

    # ---- 読み取り

    def uv(self, lat, lon):
        """パッチの中の位置（0〜1）。"""
        x, y = lonlat_to_px(lon, lat, self.z)
        return (x / TILE - self.x0) / self.n, (y / TILE - self.y0) / self.n

    def sample_m(self, lat, lon):
        """標高 [m]（双線形）。パッチの外やまだ読み込んでいないところは NaN。"""
        u, v = self.uv(lat, lon)
        size = self.n * TILE
        x = np.asarray(u) * size - 0.5
        y = np.asarray(v) * size - 0.5
        inside = (x >= 0) & (y >= 0) & (x < size - 1) & (y < size - 1)
        xi = np.clip(np.floor(x).astype(int), 0, size - 2)
        yi = np.clip(np.floor(y).astype(int), 0, size - 2)
        fx = np.clip(x - xi, 0, 1)
        fy = np.clip(y - yi, 0, 1)
        H = self.height
        h = (H[yi, xi] * (1 - fx) * (1 - fy) + H[yi, xi + 1] * fx * (1 - fy)
             + H[yi + 1, xi] * (1 - fx) * fy + H[yi + 1, xi + 1] * fx * fy)
        return np.where(inside, h, np.nan)


DETAIL = {"z": 16, "n": 8, "max_km": 3.0}     # 低いところから街を見るときの、細かい写真（1画素 約2m・約4km四方）


class DetailPatch(Patch):
    """近景より細かい写真だけのパッチ（標高は近景のものを使う）。日本の中で、低いところにいるときだけ。"""

    def __init__(self, lat: float, lon: float, n: int = None):
        self.level = "detail"
        self.z, self.n = DETAIL["z"], n or DETAIL["n"]
        cx, cy = tile_of(lon, lat, self.z)
        self.x0 = cx - self.n // 2
        self.y0 = cy - self.n // 2
        size = self.n * TILE
        self.height = np.zeros((1, 1), np.float32)                  # 使わない
        self.photo = np.zeros((size, size, 4), np.uint8)
        self.layers = ("photo",)
        self.have = {"photo": set()}
        self.version = 0
        self.photo_version = 0
        self.lat, self.lon = lat, lon

    def complete(self) -> float:
        return len(self.have["photo"]) / (self.n * self.n)

    def uv_map(self, near) -> tuple:
        """近景のパッチの位置（0〜1）→ このパッチの位置（0〜1）：(倍率x, 倍率y, ずらしx, ずらしy)"""
        k = 2 ** (self.z - near.z)
        s = near.n * k / self.n
        return s, s, (near.x0 * k - self.x0) / self.n, (near.y0 * k - self.y0) / self.n


EDGE = 0.12            # パッチの端からこの割合のところで、となりの粗いパッチへなめらかにつなぐ


def edge_weight(p, lat, lon):
    """パッチの中ほど 1、端に近づくと 0 になる重み（細かい地形と粗い地形の境目を見せないため）。"""
    u, v = p.uv(lat, lon)
    e = np.minimum(np.minimum(u, v), np.minimum(1.0 - np.asarray(u), 1.0 - np.asarray(v)))
    t = np.clip(e / EDGE, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def height_m(patches, lat, lon):
    """いくつかのパッチ（細かい順）から標高 [m] を取る。粗いものから順に重ね、端はなめらかにつなぐ。
    どこにもなければ 0（海の高さ）。"""
    h = np.full(np.shape(lat), np.nan)
    for p in reversed([p for p in patches if p is not None]):
        s = p.sample_m(lat, lon)
        ok = ~np.isnan(s)
        w = np.where(ok, edge_weight(p, lat, lon), 0.0)
        w = np.where(np.isnan(h), ok.astype(float), w)        # 粗いものがなければ、そのまま使う
        h = np.where(ok, np.nan_to_num(h, nan=0.0) * (1.0 - w) + np.nan_to_num(s) * w, h)
    return np.nan_to_num(h, nan=0.0)


# ---------------------------------------------------------------- 地球の地形の網目

R_KM = 6378.14          # astro.EARTH_RADIUS_KM と同じ


def earth_rotation(jd: float) -> np.ndarray:
    """地球に固定した座標（z=北極、x=経度0度）→ 黄道座標（J2000）の回転。
    astro.observer_frame と同じ計算なので、天頂の向きがぴったり合う。"""
    from . import astro
    g = math.radians(astro.gmst_deg(jd))
    rz = np.array([[math.cos(g), -math.sin(g), 0.0], [math.sin(g), math.cos(g), 0.0], [0.0, 0.0, 1.0]])
    m = astro.precession_matrix(jd).T @ rz
    return np.column_stack([astro.equatorial_to_ecliptic(m[:, i]) for i in range(3)])


def unit(lat_r, lon_r):
    return np.stack([np.cos(lat_r) * np.cos(lon_r), np.cos(lat_r) * np.sin(lon_r), np.sin(lat_r)], axis=-1)


def eye_vector(lat, lon, h_km):
    """地球に固定した座標で、その場所・高さの位置 [km]。"""
    return unit(math.radians(lat), math.radians(lon)) * (R_KM + h_km)


def view_radius(alt_km: float) -> float:
    """その高さから見わたせる距離 [km]（地平線のすこし先の山まで）。"""
    a = max(alt_km, 0.0)
    return float(np.clip(math.sqrt(2 * R_KM * a + a * a) + 120.0, 80.0, 2600.0))


def build(patches, lat0: float, lon0: float, eye_h_km: float, rings: int = None, segs: int = None):
    """目の真下を中心に、地球の地形の網目を作る。

    patches: (近景, 遠景, 粗い) のパッチ
    戻り値: dict(tri=[N,14] = 目からの位置[km] + 法線 + 近景uv + 遠景uv + 粗いuv + 地球全体の地図uv,
                 horizon=方位0.5度ごとの見上げ角 720個, ground_km=真下の地面の高さ, eye=目の位置[km])
    """
    rings = rings or MESH_SIZE["rings"]
    segs = segs or MESH_SIZE["segs"]
    near_p, far_p = patches[0], patches[1]
    coarse_p = patches[2] if len(patches) > 2 else None
    la0, lo0 = math.radians(lat0), math.radians(lon0)
    eye = unit(np.array(la0), np.array(lo0)) * (R_KM + eye_h_km)
    rmax = view_radius(eye_h_km)
    r0 = 0.01
    r = np.concatenate([[0.0], r0 * (rmax / r0) ** (np.arange(rings - 1) / (rings - 2))])
    az = np.linspace(0.0, 2 * math.pi, segs + 1)
    dlt = (r / R_KM)[:, None]
    A = az[None, :]
    lat = np.arcsin(np.clip(math.sin(la0) * np.cos(dlt) + math.cos(la0) * np.sin(dlt) * np.cos(A), -1, 1))
    dlon = np.arctan2(np.sin(A) * np.sin(dlt) * math.cos(la0), np.cos(dlt) - math.sin(la0) * np.sin(lat))
    lon = lo0 + dlon
    latd, lond = np.degrees(lat), (np.degrees(lon) + 180.0) % 360.0 - 180.0
    hk = height_m([near_p, far_p, coarse_p], latd, lond) / 1000.0
    P = unit(lat, lon) * (R_KM + hk)[..., None] - eye

    dr = np.zeros_like(P)
    dr[1:-1] = P[2:] - P[:-2]
    dr[0] = P[1] - P[0]
    dr[-1] = P[-1] - P[-2]
    da = np.roll(P, -1, axis=1) - np.roll(P, 1, axis=1)
    da[:, 0] = P[:, 1] - P[:, -2]
    da[:, -1] = da[:, 0]
    n = np.cross(dr, da)
    up = unit(lat, lon)
    bad = np.linalg.norm(n, axis=-1) < 1e-12
    n[bad] = up[bad]
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    n[np.sum(n * up, axis=-1) < 0] *= -1

    def puv(p):
        if p is None:
            return np.full(lat.shape + (2,), -1.0)
        u, v = p.uv(latd, lond)
        return np.stack([u, v], axis=-1)

    gu = (np.unwrap(lon, axis=1) + math.pi) / (2 * math.pi)
    gv = (math.pi / 2 - lat) / math.pi
    V = np.concatenate([P, n, puv(near_p), puv(far_p), puv(coarse_p), gu[..., None], gv[..., None]],
                       axis=-1).astype(np.float32)
    i0, i1, i2, i3 = V[:-1, :-1], V[1:, :-1], V[1:, 1:], V[:-1, 1:]
    tri = np.stack([i0, i1, i2, i0, i2, i3], axis=2).reshape(-1, V.shape[-1])

    up0 = eye / np.linalg.norm(eye)
    L = np.linalg.norm(P[1:], axis=-1)
    elev = np.degrees(np.arcsin(np.clip(np.sum(P[1:] * up0, axis=-1) / np.maximum(L, 1e-12), -1, 1)))
    prof = elev.max(axis=0)[:-1]
    az_deg = np.degrees(az[:-1])
    grid = np.arange(720) * 0.5
    horizon = np.interp(grid, np.concatenate([az_deg, [360.0]]), np.concatenate([prof, prof[:1]]))
    return {"tri": tri, "horizon": horizon.astype(np.float32), "ground_km": float(hk[0, 0]),
            "eye": eye, "lat": lat0, "lon": lon0, "h": eye_h_km, "rmax": rmax}


def ground_km(patches, lat, lon) -> float:
    return float(height_m(list(patches), np.array([lat]), np.array([lon]))[0]) / 1000.0


# ---------------------------------------------------------------- 先読み・まとめて保存

def tiles_around(lat, lon, level, radius_tiles=None):
    """その場所のまわりのタイル（パッチと同じ範囲）。"""
    z, n = LEVELS[level]
    r = n // 2 if radius_tiles is None else radius_tiles
    cx, cy = tile_of(lon, lat, z)
    return [(z, x, y) for y in range(cy - r, cy + r) for x in range(cx - r, cx + r)]


def route_tiles(lat0, lon0, lat1, lon1):
    """飛ぶ道すじのまわりと行き先のタイル。粗いものから順に。"""
    p0 = unit(math.radians(lat0), math.radians(lon0))
    p1 = unit(math.radians(lat1), math.radians(lon1))
    ang = math.acos(max(-1.0, min(1.0, float(np.dot(p0, p1)))))
    steps = max(2, int(ang * R_KM / 60.0) + 2)
    keys: list = []
    seen = set()

    def add(lst):
        for k in lst:
            if k not in seen:
                seen.add(k)
                keys.append(k)
    pts = []
    for i in range(steps + 1):
        s = i / steps
        p = p0 if ang < 1e-9 else (math.sin((1 - s) * ang) * p0 + math.sin(s * ang) * p1) / math.sin(ang)
        pts.append((math.degrees(math.asin(max(-1.0, min(1.0, float(p[2]))))), math.degrees(math.atan2(float(p[1]), float(p[0])))))
    dist = ang * R_KM
    every = max(1, int(round(400.0 / 60.0)))
    for la, lo in pts[::every] + [pts[-1]]:
        add(tiles_around(la, lo, "coarse", 2))
    for i, (la, lo) in enumerate(pts):
        # 遠い国へ飛ぶときは、途中は高く飛ぶので粗い地形だけ。遠景は出発と到着のまわりだけ
        if dist < 1500 or i * 60.0 < 300 or (steps - i) * 60.0 < 300:
            add(tiles_around(la, lo, "far", 2))
    add(tiles_around(lat1, lon1, "far"))
    add(tiles_around(lat1, lon1, "near"))
    return [(layer, z, x, y) for (z, x, y) in keys for layer in layers_for(*tile_center(z, x, y))]


def tile_center(z, x, y):
    n = 2 ** z
    lon = (x + 0.5) / n * 360.0 - 180.0
    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (y + 0.5) / n))))
    return lat, lon


def have_tile(layer, z, x, y) -> bool:
    p = tile_path(layer, z, x, y)
    return p.exists() or p.with_suffix(".none").exists()


def japan_tiles():
    """日本全体の粗い地形（z7）と遠景（z9）のタイル。「まとめて保存」用。"""
    keys = []
    seen = set()
    for level in ("coarse", "far"):
        z, _ = LEVELS[level]
        for s_, n_, w_, e_ in JAPAN_BOXES:
            x0, y0 = tile_of(w_, n_, z)
            x1, y1 = tile_of(e_, s_, z)
            for y in range(y0, y1 + 1):
                for x in range(x0, x1 + 1):
                    if (z, x, y) in seen:
                        continue
                    seen.add((z, x, y))
                    for layer in ("dem", "photo"):
                        keys.append((layer, z, x, y))
    return keys


def request_all(keys, bulk=False) -> int:
    """持っていないタイルを取りに行く。頼んだ数を返す。"""
    n = 0
    if offline():
        return 0
    for layer, z, x, y in keys:
        if not have_tile(layer, z, x, y):
            FETCHER.request(layer, z, x, y, bulk=bulk)
            n += 1
    return n
