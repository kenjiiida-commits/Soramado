"""宇宙を描く 3D 画面（QOpenGLWidget）。"""

from __future__ import annotations

import functools
import math
import time

import numpy as np
from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (QBrush, QPainterPath, QColor, QFont, QFontMetrics, QImage, QLinearGradient, QMatrix3x3, QMatrix4x4, QPainter, QPen, QPolygonF, QRadialGradient,
                           QVector2D, QVector3D, QVector4D)
from PySide6.QtOpenGL import (QOpenGLBuffer, QOpenGLFramebufferObject, QOpenGLFramebufferObjectFormat,
                              QOpenGLShader, QOpenGLShaderProgram, QOpenGLTexture, QOpenGLVertexArrayObject)
from PySide6.QtOpenGLWidgets import QOpenGLWidget

from . import peaklabels
from . import scope as scopes, terrain, astro, shaders, textures
from . import earth_tiles as etiles
from . import plateau
from . import telop as telops
from .stars import StarCatalog
from . import galaxies as gx
from .galaxy_catalog import GalaxyCatalog
from . import satellites as sats
from . import moonpack
from . import smallbodies as sbs
from . import cosmos
from . import spacecraft as crafts
from . import minorplanets as mpl
from . import exoplanets as exo
from . import eclipses
from . import nebulae as neb
from . import events as ev
from . import artsat
from . import dsoimages
from . import skyphoto
from .i18n import EN_MODE, tr, trx
from .bodies import BODIES, BY_KEY

# OpenGL の定数（PySide6 には定義が無いので数値で書く）
GL_DEPTH_TEST = 0x0B71
GL_CULL_FACE = 0x0B44
GL_BLEND = 0x0BE2
GL_COLOR_BUFFER_BIT = 0x4000
GL_DEPTH_BUFFER_BIT = 0x0100
GL_TRIANGLES = 0x0004
GL_TRIANGLE_STRIP = 0x0005
GL_LINE_STRIP = 0x0003
GL_FLOAT = 0x1406
GL_SRC_ALPHA = 0x0302
GL_ONE_MINUS_SRC_ALPHA = 0x0303
GL_SCISSOR_TEST = 0x0C11
GL_ONE = 0x0001
GL_LEQUAL = 0x0203
GL_MULTISAMPLE = 0x809D
GL_POINTS = 0x0000
GL_LINES = 0x0001
GL_PROGRAM_POINT_SIZE = 0x8642
GL_RGBA16F = 0x881A
GL_FRAMEBUFFER = 0x8D40
GL_TEXTURE0 = 0x84C0
GL_TEXTURE_2D = 0x0DE1
GLOW_EXPOSURE = 1.3          # 星雲・銀河の明るさ（圧縮する前にかける倍率）
PHOTO_GAIN = 0.85            # 写真の明るさ
SCOPE_PHOTO = 0.25           # 望遠鏡で見る星雲・銀河の写真の明るさ（地上の夜空に合わせて控えめに）
_c, _s = math.cos(astro.OBLIQUITY_J2000), math.sin(astro.OBLIQUITY_J2000)
ECL2EQ = np.array([[1.0, 0.0, 0.0], [0.0, _c, -_s], [0.0, _s, _c]])   # 黄道座標 → 赤道座標
# 光害（ボートル・スケール 1〜9）: 目で見える限界等級・天の川の見え方・空の明るさ
LIGHT_POLLUTION = [(0, "自動（その場所の街明かりから）", "Automatic (from the city lights around the place)"),
                   (1, "とても暗い空（山の上・離島）", "Very dark (mountains, islands)"),
                   (3, "暗い空（田舎）", "Dark (countryside)"), (5, "郊外の住宅地", "Suburban"),
                   (7, "街なか", "City"), (9, "都心", "City centre")]
NELM = {1: 7.5, 2: 7.1, 3: 6.6, 4: 6.1, 5: 5.6, 6: 5.1, 7: 4.6, 8: 4.2, 9: 4.0}
MW_VIS = {1: 1.0, 2: 1.0, 3: 0.9, 4: 0.6, 5: 0.35, 6: 0.15, 7: 0.04, 8: 0.0, 9: 0.0}
SKY_GLOW = {1: 0.0, 2: 0.02, 3: 0.06, 4: 0.12, 5: 0.22, 6: 0.35, 7: 0.55, 8: 0.75, 9: 1.0}
MW_GAINS = (0.25, 0.4, 0.65, 1.0)   # 天の川の写真の明るさ（控えめ・ふつう・明るめ・とても明るい）
PHOTO_FLIP = 1               # 写真の上下（テクスチャの向き）

FOV_DEG = 45.0
NEAR_AU = 1e-10
FAR_AU = 1e18
LOGC = astro.AU_KM            # 対数デプスは km 単位で計算する
MAX_DIST_AU = 8e15           # 約1300億光年（観測できる宇宙の外から眺められる）
LY_AU = gx.LY_AU
KM = 1.0 / astro.AU_KM


def format_length(au: float) -> str:
    """長さを分かりやすい単位で表す（km・AU・光年）。"""
    if EN_MODE:
        return _format_length_en(au)
    if au < 0.1:
        km = au * astro.AU_KM
        return f"{km / 1e4:,.1f} 万km" if km >= 1e4 else f"{km:,.0f} km"
    ly = au / gx.LY_AU
    if ly < 0.1:
        return f"{au:,.1f} AU" if au < 100 else f"{au:,.0f} AU"
    if ly < 1e4:
        return f"{ly:,.1f} 光年" if ly < 100 else f"{ly:,.0f} 光年"
    if ly < 1e8:
        return f"{ly / 1e4:,.1f} 万光年" if ly < 1e5 else f"{ly / 1e4:,.0f} 万光年"
    return f"{ly / 1e8:,.1f} 億光年"


def _format_length_en(au: float) -> str:
    if au < 0.1:
        return f"{au * astro.AU_KM:,.0f} km"
    ly = au / gx.LY_AU
    if ly < 0.1:
        return f"{au:,.1f} AU" if au < 100 else f"{au:,.0f} AU"
    if ly < 1e6:
        return f"{ly:,.1f} ly" if ly < 100 else f"{ly:,.0f} ly"
    if ly < 1e9:
        return f"{ly / 1e6:,.1f} million ly"
    return f"{ly / 1e9:,.1f} billion ly"


_MONTHS_EN = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _smooth(a, b, x):
    t = min(1.0, max(0.0, (x - a) / (b - a)))
    return t * t * (3 - 2 * t)


def _qmat(m: np.ndarray) -> QMatrix4x4:
    return QMatrix4x4(*[float(v) for v in m.reshape(-1)])


def _perspective(fov_deg, aspect, near, far):
    f = 1.0 / math.tan(math.radians(fov_deg) / 2)
    m = np.zeros((4, 4))
    m[0, 0] = f / aspect
    m[1, 1] = f
    m[2, 2] = (far + near) / (near - far)
    m[2, 3] = 2 * far * near / (near - far)
    m[3, 2] = -1.0
    return m


def _rz(t):
    c, s = math.cos(t), math.sin(t)
    return np.array([[c, s, 0], [-s, c, 0], [0, 0, 1]])


def _rx(t):
    c, s = math.cos(t), math.sin(t)
    return np.array([[1, 0, 0], [0, c, s], [0, -s, c]])


_EQ2ECL = _rx(astro.OBLIQUITY_J2000)


def body_orientation(body, jd) -> np.ndarray:
    """天体の座標軸（z=自転軸北極, x=本初子午線）→ 黄道座標 の回転行列。"""
    if body.orbit == "sat":
        m = _synchronous(body, jd)
        if m is not None:
            return m
    ra, dec = math.radians(body.pole_ra), math.radians(body.pole_dec)
    w = math.radians(astro.rotation_angle(jd, body.w0, body.w_rate))
    icrf_to_body = _rz(w) @ _rx(math.pi / 2 - dec) @ _rz(math.pi / 2 + ra)
    return _EQ2ECL @ icrf_to_body.T


def _synchronous(body, jd):
    """いつも同じ面を惑星に向けている衛星の向き：経度0度が惑星の方、西経90度が進む方（IAU の決まり）。"""
    st = sats.BY_KEY.get(body.key)
    if st is None:
        return None
    try:
        r = sats.offset(st, jd)
    except Exception:
        return None
    z = astro.pole_vector(body.pole_ra, body.pole_dec)
    x = -np.asarray(r, float)
    x = x - z * np.dot(x, z)
    n = np.linalg.norm(x)
    if not np.isfinite(n) or n == 0:
        return None
    x /= n
    y = np.cross(z, x)
    return np.column_stack([x, y, z])


CONART_CREDIT = "星座絵：Stellarium（Johan Meuris ほか、Free Art License）"


def _conart_geometry(pts, size):
    """星座絵の3つの目じるし [(絵のx, 絵のy, 星の向き)] から、絵を貼る平面（O, U, V）を求める。

    3つの星の真ん中の向きに接する平面へ星を投影（心射図法）し、絵の座標からその平面への
    1次の対応（拡大・回転・ずれ）を3点で解く。中心から見ると、絵の目じるしが星にぴったり重なる。"""
    dirs = np.array([p[2] for p in pts], float)
    c = dirs.sum(axis=0)
    n = np.linalg.norm(c)
    if n < 1e-9:
        return None
    c /= n
    e1 = np.cross([0.0, 0.0, 1.0], c)
    if np.linalg.norm(e1) < 1e-6:
        e1 = np.cross([0.0, 1.0, 0.0], c)
    e1 /= np.linalg.norm(e1)
    e2 = np.cross(c, e1)
    P = []
    for d in dirs:
        t = np.dot(d, c)
        if t <= 0.05:
            return None
        q = d / t
        P.append((np.dot(q, e1), np.dot(q, e2)))
    W, H = float(size[0]), float(size[1])
    A = np.array([[p[0] / W, p[1] / H, 1.0] for p in pts])
    try:
        sol = np.linalg.solve(A, np.array(P))          # (u, v, 1) → 平面の座標
    except np.linalg.LinAlgError:
        return None
    au, av, a0 = sol[0], sol[1], sol[2]
    o = c + a0[0] * e1 + a0[1] * e2
    u = au[0] * e1 + au[1] * e2
    v = av[0] * e1 + av[1] * e2
    return o, u, v


def _sphere_mesh(slices=96, stacks=48) -> np.ndarray:
    verts = []
    for i in range(stacks):
        for j in range(slices):
            quad = []
            for di, dj in ((0, 0), (1, 0), (1, 1), (0, 1)):
                v = (i + di) / stacks          # 0=北極 1=南極
                u = (j + dj) / slices
                lat = math.pi / 2 - v * math.pi
                lon = -math.pi + u * 2 * math.pi
                quad.append((math.cos(lat) * math.cos(lon), math.cos(lat) * math.sin(lon),
                             math.sin(lat), u, v))
            a, b, c, d = quad
            verts += [a, b, c, a, c, d]
    return np.array(verts, dtype=np.float32)


def _ring_mesh(segments=256) -> np.ndarray:
    verts = []
    for k in range(segments + 1):
        t = 2 * math.pi * k / segments
        verts.append((math.cos(t), math.sin(t), 0.0))
        verts.append((math.cos(t), math.sin(t), 1.0))
    return np.array(verts, dtype=np.float32)


def _mem_available_mb():
    """パソコンの空きメモリ [MB]（Linux の /proc/meminfo）。分からなければ None。"""
    try:
        with open("/proc/meminfo") as fh:
            for line in fh:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) // 1024
    except (OSError, ValueError):
        pass
    return None


def _malloc_trim():
    """使い終わったメモリを OS に返す（大きな配列を作っては捨てるので、ためこみやすい）。"""
    try:
        import ctypes
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except (OSError, AttributeError):
        pass





def journey_start_jd(jd0, lon0, jd1, lon1):
    """映画のような移動で、出発のときにする時刻。行き先の時刻 jd1 から、
    出発地と行き先の「土地の時刻」（太陽の向き）の差だけさかのぼった時刻にする。
    こうすると、出発の瞬間は空の明るさがそのままで、飛んでいるうちに行き先の時刻の空へ移っていく。"""
    if abs(jd1 - jd0) < 1.0:
        return jd0
    h0 = ((jd0 + 0.5) % 1.0) * 24.0 + lon0 / 15.0
    h1 = ((jd1 + 0.5) % 1.0) * 24.0 + lon1 / 15.0
    dh = (h1 - h0 + 12.0) % 24.0 - 12.0
    return jd1 - dh / 24.0

# 惑星の軌道の大きさ（太陽からの平均距離 [AU]）。「軌道 惑星」で線を太く見せるのに使う。
PLANET_ORBIT_A = {"mercury": 0.387, "venus": 0.723, "earth": 1.0, "mars": 1.524, "jupiter": 5.203,
                  "saturn": 9.537, "uranus": 19.19, "neptune": 30.07}

class _Mesh:
    """VAO と VBO のまとまり。"""

    def __init__(self, data: np.ndarray, layout: list[tuple[int, int]], mode: int):
        self.mode = mode
        self.count = len(data)
        self.vao = QOpenGLVertexArrayObject()
        self.vao.create()
        self.vao.bind()
        self.vbo = QOpenGLBuffer(QOpenGLBuffer.VertexBuffer)
        self.vbo.create()
        self.vbo.bind()
        raw = np.ascontiguousarray(data, dtype=np.float32).tobytes()
        self.vbo.allocate(raw, len(raw))
        stride = data.shape[1] * 4
        self._layout = layout
        offset = 0
        for loc, size in layout:
            self._f().glEnableVertexAttribArray(loc)
            self._prog_attrib(loc, offset, size, stride)
            offset += size * 4
        self.vao.release()
        self.vbo.release()

    @staticmethod
    def _f():
        from PySide6.QtGui import QOpenGLContext
        return QOpenGLContext.currentContext().functions()

    def _prog_attrib(self, loc, offset, size, stride):
        # glVertexAttribPointer の offset はポインタ扱いなので VoidPtr で渡す
        from shiboken6 import VoidPtr
        self._f().glVertexAttribPointer(loc, size, GL_FLOAT, False, stride, VoidPtr(offset))

    def destroy(self):
        self.vbo.destroy()
        self.vao.destroy()

    def update(self, data: np.ndarray):
        raw = np.ascontiguousarray(data, dtype=np.float32).tobytes()
        self.vbo.bind()
        self.vbo.allocate(raw, len(raw))
        self.vbo.release()
        self.count = len(data)

    def draw(self, f, count=None, first=0):
        self.vao.bind()
        f.glDrawArrays(self.mode, first, self.count if count is None else count)
        self.vao.release()


class SpaceView(QOpenGLWidget):
    """太陽系を表示する画面。"""

    targetChanged = Signal(str)
    timeChanged = Signal(float)
    statusChanged = Signal(str)
    starSelected = Signal(int)      # 選んだ恒星の番号（-1 = 選択解除）
    conSelected = Signal(int)       # 選んだ星座の番号（-1 = 選択解除）
    landRequest = Signal(str, float, float)   # 月・火星をダブルクリックした場所（天体, 緯度, 東経）
    scopeStep = Signal(int)         # 望遠鏡モードでホイールを回した（+1 = 倍率を上げる）

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMouseTracking(False)

        # 時間
        self.jd = astro.jd_now()
        self.speed = 1.0          # 1秒あたりに進む秒数
        self.paused = False
        self._last_tick = time.monotonic()

        # 表示
        self.magnify = 1.0
        self.show_orbits = True
        self.orbit_focus = None          # 台本の「軌道 フェートン」など：小天体はその1つだけの軌道を出し、ちりの帯も描く
        self.orbit_moons_only = False   # 台本の「軌道 月」：月と衛星の軌道だけを出し、近地点・遠地点に印をつける
        self.show_labels = True

        # 恒星
        self.stars = StarCatalog()
        self.show_stars = True
        self.show_con_lines = True
        self.show_con_names = True
        self.show_star_names = True
        self.limit_mag = 6.5
        self.selected_star = -1
        self.selected_con = -1       # 選んだ星座（線を明るくして解説を出す）
        self._con_screen = []        # 画面に出した星座名の位置（ダブルクリック用）
        self.m_con_sel = None
        self._con_sel_i = -1
        self.show_galaxies = True
        self.show_small = True
        self.show_craft = True
        self.show_quasars = True
        self.show_cmb = True
        self.qso_count = 0
        self.gcat = GalaxyCatalog()
        self._sunlight_sky = 1.0
        self.show_nebulae = True
        self.show_photos = True
        self.show_mwphoto = True
        self.show_atmosphere = True
        self.landscape = None          # 地上の風景（landscape.Landscape）
        self.peaks = []                # 地平線に名前を出す山（TOPOMIRU から受け取る。peaklabels.load の形）
        self._peak_vis = ([], None, 0.0)   # (見えている山, 計算した条件, 時刻)
        self.bortle = 0                # 光害（ボートル・スケール）。0 は自動（その場所の街明かりから）
        self.airless = False           # 大気なし（地上モード）: 黒い空・地面なし・大気の効果なし
        self.step_unit = None          # コマ送りの1コマ [日]（恒星日・太陽日）。None は普通の再生
        self.step_rate = 10.0          # コマ送りで1秒に進む日数
        self._step_acc = 0.0
        self.show_trails = True        # 地上モードで、惑星と月の通った跡を残す
        self._trails = {}              # 天体 → [(JD, 方向)]
        self._trail_jd = None
        self._land_dirty = False    # 地上モードで大気の効果（大気差・減光・空の色）をつける
        self.show_star_trails = True   # 星の位置の時代を変えたとき、今の位置からの動きを線で出す
        self.show_marker = True        # 選んだ天体のまわりに、回るかぎ形の印（Stellarium のような）
        self.show_con_art = False      # 星座絵（Stellarium の星座絵、Free Art License）
        self.diurnal = False           # 星の光跡（地上モード：長い時間カメラを開けたままにした写真のように）
        self._diu_start = None         # 光跡を描きはじめた時刻（ユリウス日）
        self._diu_meshes = None
        self.m_trails = None
        self.mw_level = 2              # 天の川の明るさ（0 控えめ 〜 3 とても明るい）
        self._mw_w = 0.0               # 天の川の写真の濃さ（模式図の天の川銀河はその分だけ薄くする）
        self._photo_w = {}             # 天体ごとの写真の濃さ（0〜1）。模式図はその分だけ薄くする
        self.reload_photos(gl=False)
        self.show_meteors = True
        self.show_artsat = True
        self.artsats = artsat.load()     # 人工衛星（TLE をダウンロードしたとき）
        self._meteors = []           # いま流れている流星
        self._meteor_live = False
        self._meteor_rng = np.random.default_rng()
        self.m_neb = []              # 星雲・星団ごとの粒
        self.show_exo = True
        self.exo = exo.load()        # 系外惑星（ダウンロードしたとき）
        self._exo_orbits = {}        # 惑星系の番号 → 軌道の線のリスト
        self.show_minor = True
        self.mp = mpl.load()         # たくさんの小惑星・彗星（ダウンロードしたとき）
        self.m_mp = None
        self.m_mp_orbit = None
        self._mp_orbit_i = -1
        self._exo_screen = None

        # 地上モード（プラネタリウム）
        self.ground = False
        self.place = tr("大阪")
        self.lat, self.lon = 34.69, 135.50
        self.ground_body = "earth"     # 地上モードで立っている天体（earth / moon / mars）
        self.gb_place, self.gb_lat, self.gb_lon = "", 0.0, 0.0   # 地球以外の天体での場所
        self._terrain = None           # 地形（body, lat, lon, 地平線の形, 標高）
        self.m_terrain = None
        self.earth_terrain = True       # 地球（日本）の地形と写真を描く
        self.buildings = True           # 3D都市モデル（PLATEAUの建物）を立てる
        self._bldg_loader = None
        self._bldg_meshes = {}          # fid → (メッシュ, 中心の位置 km, 3次メッシュ, 建物の数)
        self.g_agl_km = terrain.EYE_KM  # 地面からの目の高さ [km]（ふだんは 1.7m、空を飛ぶと上がる）
        self._et = None                 # 地球の地形の状態
        self.eflight = None             # 地球の上を飛んでいるところ（自動・自由）
        self.telop_text = ""            # いま出しているテロップ（動画にも写る）
        self.telop_since = 0.0
        self.telop_prev = ("", 0.0)     # 前のテロップ（消えていくところ）
        self.telop_track = None         # テロップの表 [(秒, 文字)]
        self.telop_t0 = 0.0
        self.eflight_speed = 0.0        # 自由に飛ぶときの速さ [km/s]
        self.m_eterrain = None
        self.g_az = math.radians(180.0)     # 見ている方位（北=0、東=90度）
        self.g_alt = math.radians(30.0)     # 見ている高度
        self.g_fov = 90.0
        self._fov = FOV_DEG
        self._saved_space = None
        self._lift = None            # 地上と宇宙のあいだを飛んでいる途中の情報
        self._lift_cam = None        # 飛んでいる途中のカメラ（位置・前・上）
        self._air = 1.0              # 空気の濃さ（1 = 地上、0 = 宇宙）
        self._air_eff = 1.0          # いま描いている空の、空気の濃さ（月なら 0）
        self._lift_done_at = -1e9    # 最後に着いた時刻
        self.show_lift = True        # 地上と宇宙を行き来するとき、飛ぶ様子を見せる
        self.cine_travel = True      # 絶景へ行くとき、映画のように空を飛んでいく
        self.sun_tool = None         # 太陽を見る道具（None・"glasses"：日食グラス・"projection"：投影板）
        self._note = None            # 絶景の解説（文字, 出した時刻, 出す秒数）
        # 天体望遠鏡モード
        self.scope = None            # scope.Telescope（None = 使っていない）
        self.scope_eye = None        # scope.Eyepiece
        self.scope_image = "erect"   # 像の向き
        self.scope_track = False     # 自動追尾（星が視野から逃げない）
        self._track = None           # 追尾している方向と、そのときの方位・高度
        # 空の線
        self.show_ecliptic = False   # 黄道（太陽の通り道）
        self.show_equator = False    # 天の赤道
        self.show_meridian = False   # 子午線（地上モード）
        self.show_altaz = False      # 方位・高度の目盛り（地上モード）

        # カメラ（注視点のまわりを回る）
        self.target = "sun"
        self.yaw = math.radians(-60.0)
        self.pitch = math.radians(28.0)
        self.dist = 4.0
        self._fly = None          # 移動中の情報
        self._drag = None

        self.light_delay = False
        self.positions = sbs.add_positions(sats.add_positions(astro.all_positions(self.jd), self.jd), self.jd)
        self._orbit_jd = None
        self._screen = {}         # 天体の画面上の位置（ラベル・選択用）

        from PySide6.QtWidgets import QApplication
        QApplication.instance().aboutToQuit.connect(self._cleanup_gl)

        self.gl_error = ""
        self.recording = False
        self._idle_frames = 0
        self._vclock = 0.0
        self._on_frame = None

        self.dome = False            # ドーム（魚眼）表示
        self.clouds = 0.0            # 雲の量（0：なし〜1：くもり）
        self.cloud_km = 2.5          # 雲の高さ [km]
        self._sgra = neb.sgra_index()
        self.light_delay = False     # 光の遅れ（天体を、光が出たときの位置で見せる）
        self.unkai_km = 0.0          # 雲海のてっぺんの高さ [km]（0 なら出さない。山の上から見下ろす）
        self.sea_glitter = True      # 海に映る月や太陽の光の道
        self.aurora = 0.0            # オーロラ（0：なし、1：ふつう、2：磁気嵐）
        self.stereo = None           # 立体視：None / "anaglyph"（赤青メガネ）/ "parallel"（平行法）/ "cross"（交差法）
        self.stereo_strength = 1.0   # 立体の強さ
        self._stereo = None          # 描いている目：(目の位置のずらし[AU], 投影のずらし)
        self._stereo_fbos = None
        self._vp = (0, 0, 1, 1)      # いまの描く範囲（画素）
        self._scissor = False
        self._dome_on = False        # 文字や印を魚眼の位置に描いている最中
        self._dome_fbos = None
        self._target_fb = 0          # 絵を描く先（ふつうは画面そのもの）
        self.script_orbit = None     # 台本の「回る」：(角速度[rad/s], 終わる時刻)
        self.track_key = None        # 台本の「追う」：地上で、この天体をいつも画面のまん中に
        self.compare = None          # 台本の「比べる」：(天体, 比べる日の距離[AU], 名前)。月の大きさ比べの輪かく
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(16)

    # ---------------------------------------------------------- 公開する操作

    def set_jd(self, jd: float):
        lo, hi = 2341972.5, 2557447.5          # 1700年〜2290年
        self.jd = min(max(jd, lo), hi)
        self._refresh_positions()
        self.timeChanged.emit(self.jd)
        self.update()

    def is_minor(self, key: str) -> bool:
        if not key.startswith("mp:") or self.mp is None:
            return False
        try:
            return 0 <= int(key[3:]) < len(self.mp)
        except ValueError:
            return False

    def is_exo(self, key: str) -> bool:
        if not key.startswith("x:") or self.exo is None:
            return False
        try:
            return 0 <= int(key[2:]) < len(self.exo)
        except ValueError:
            return False

    def is_neb(self, key: str) -> bool:
        if not key.startswith("n:"):
            return False
        try:
            return 0 <= int(key[2:]) < len(neb.NEBULAE)
        except ValueError:
            return False

    def is_artsat(self, key: str) -> bool:
        if not key.startswith("s:"):
            return False
        try:
            return 0 <= int(key[2:]) < len(self.artsats)
        except ValueError:
            return False

    def reload_artsats(self):
        self.artsats = artsat.load()
        self.update()

    def valid_key(self, key: str) -> bool:
        return (self.is_artsat(key) or self.is_neb(key) or key in BY_KEY or self.is_galaxy(key) or key in crafts.BY_KEY or self.is_minor(key)
                or self.is_exo(key))

    def is_galaxy(self, key: str) -> bool:
        return key in gx.BY_KEY or key.startswith("c:") or key == "u:cmb"

    def set_target(self, key: str, fly: bool = True):
        if not self.valid_key(key):
            return
        self._finish_lift()
        self.selected_con = -1
        if self.ground:
            self.look_at(key)
            return
        new_dist = self._default_dist(key)
        self.selected_star = -1
        if fly:
            self._start_fly(key, new_dist, self._galaxy_view_dir(key))
        else:
            self.dist = new_dist
        self.target = key
        self.targetChanged.emit(key)
        self.update()

    # ---------------------------------------------------------- 地上モード

    def set_ground(self, on: bool, animate: bool = False):
        """地上モードにする・やめる。animate=True なら、飛び立つ・着陸する様子を見せる。"""
        self._finish_lift()
        if on == self.ground:
            return
        if on:
            self._saved_space = (self.target, self.dist, self.yaw, self.pitch, self.magnify)
            if animate:
                self._begin_landing()
                return
            self._fly = None
            self.magnify = 1.0
            self.ground = True
        else:
            if animate:
                self._begin_launch()
                return
            self.ground = False
            if self._saved_space:
                self.target, self.dist, self.yaw, self.pitch, self.magnify = self._saved_space
        self.selected_star = -1
        self.update()

    # ---- 月・火星の地形

    # ---- 地球（日本）の地形：国土地理院の標高と写真

    def _et_active(self) -> bool:
        return self.ground and self.ground_body == "earth" and self.earth_terrain

    def _et_mesh(self):
        return self._et.get("mesh") if (self._et and self._et_active()) else None

    def ground_height_km(self) -> float:
        """いまいる場所の地面の高さ [km]（地形のデータがなければ 0）。"""
        et = self._et
        if not et or not self._et_active():
            return 0.0
        return etiles.ground_km((et["near"], et["far"], et["coarse"]), self.lat, self.lon)

    def eye_height_km(self) -> float:
        """目の高さ（海面から）[km]。"""
        return self.ground_height_km() + self.g_agl_km

    # ------------------------------------------------------------ 3D都市モデル（PLATEAUの建物）
    BLDG_MAX_KM = 12.0          # これより高いところからは建物を出さない
    BLDG_BUDGET_MB = 220        # 建物の網目に使うメモリの上限（軽いモードでは小さく）
    BLDG_RADIUS_KM = (1.5, 2.6) # 建物を出す範囲（地面近く, いちばん広く）
    light = False

    def set_light(self, on: bool):
        """軽いモード：地形の写真・網目を小さく、建物の範囲をせまく、大きな写真を少なく。"""
        self.light = on
        etiles.set_light(on)
        self.BLDG_BUDGET_MB = 60 if on else 220
        self.BLDG_RADIUS_KM = (1.0, 1.6) if on else (1.5, 2.6)
        self.PHOTO_BIG_MAX = 4 if on else 12
        if self.isValid():
            self.makeCurrent()
            self._bldg_trim(getattr(self, "_bldg_want", set()))
            if self._et is not None:                # 地形は作り直す
                for t in self._et["tex"].values():
                    t.destroy()
            self.doneCurrent()
        self._et = None
        _malloc_trim()
        self.update()

    def _bldg_active(self) -> bool:
        return (self.buildings and not getattr(self, "_low_mem", False) and self._et_active() and self.eye_height_km() < self.BLDG_MAX_KM
                and plateau.has_buildings(self.lat, self.lon))

    def _bldg_update(self):
        """目のまわりの建物を読み込む。0.5秒ごと。"""
        if not self._bldg_active():
            return
        now = time.monotonic()
        if now - getattr(self, "_bldg_t", 0.0) < 0.5:
            return
        self._bldg_t = now
        if self._bldg_loader is None:
            self._bldg_loader = plateau.Loader()
        h = self.eye_height_km()
        r0, r1 = self.BLDG_RADIUS_KM
        radius = r0 if h < 0.8 else min(r0 + 0.5 * h, r1)
        codes = plateau.meshes_around_any(self.lat, self.lon, radius)
        self._bldg_want = set(plateau.meshes_around_any(self.lat, self.lon, radius + 1.5))
        if self._bldg_meshes and self._bldg_bytes() > 0.85 * self.BLDG_BUDGET_MB * 2 ** 20:
            # メモリの上限に近いときは、いま持っているものより近いメッシュだけを取ってくる
            def dist(c):
                la, lo = plateau.center_any(c)
                return math.hypot(la - self.lat, (lo - self.lon) * math.cos(math.radians(self.lat)))
            far = max(dist(m[2]) for m in self._bldg_meshes.values())
            codes = [c for c in codes if dist(c) < far - 1e-4]
        self._bldg_loader.want(codes)
        new = self._bldg_loader.take()
        if new:
            self._bldg_new = getattr(self, "_bldg_new", []) + new
            self.update()

    # ------------------------------------------------------------ メモリの見張り
    memoryNote = Signal(str)

    def _mem_guard(self):
        """5秒ごとにパソコンの空きメモリを見て、少なければ建物や大きな写真を手放す（固まる・落ちるのを防ぐ）。"""
        now = time.monotonic()
        if now - getattr(self, "_mem_t", 0.0) < 5.0:
            return
        self._mem_t = now
        avail = _mem_available_mb()
        trim = now - getattr(self, "_trim_t", 0.0) > 20.0
        if avail is not None:
            low = getattr(self, "_low_mem", False)
            if avail < 1500 and not low:
                self._low_mem = True
                if self.isValid():
                    self.makeCurrent()                      # GPU のものを捨てるので
                    self._bldg_trim(set(), 40)
                    for e in getattr(self, "_ph", {}).values():
                        if e.get("big") is not None:
                            e["big"].destroy()
                            e["big"] = None
                    self.doneCurrent()
                trim = True
                self.memoryNote.emit(tr("パソコンの空きメモリが少なくなったので、建物や写真を減らしました"))
            elif avail > 3000 and low:
                self._low_mem = False
        if trim:
            self._trim_t = now
            _malloc_trim()

    def _bldg_bytes(self):
        return sum(m[0].count for m in self._bldg_meshes.values()) * plateau.STRIDE * 4

    def _bldg_trim(self, want=None, budget_mb=None):
        """建物の網目が多すぎたら、目から遠いものから捨てる（また近づけば、保存したものからすぐ出る）。"""
        budget = (self.BLDG_BUDGET_MB if budget_mb is None else budget_mb) * 2 ** 20
        want = want or set()
        if self._bldg_bytes() <= budget and all(m[2] in want for m in self._bldg_meshes.values()):
            return
        def dist(m):
            la, lo = plateau.center_any(m[2])
            return math.hypot(la - self.lat, (lo - self.lon) * math.cos(math.radians(self.lat)))
        order = sorted(self._bldg_meshes.items(), key=lambda kv: -dist(kv[1]))
        total = self._bldg_bytes()
        for fid, m in order:
            if total <= budget and m[2] in want:
                continue
            total -= m[0].count * plateau.STRIDE * 4
            self._bldg_meshes.pop(fid)[0].destroy()
            if self._bldg_loader is not None:
                self._bldg_loader.forget(fid)

    def buildings_status(self):
        """(表示している建物の数, 読み込み中の数)。建物を出していなければ None。"""
        if not self._bldg_active() or self._bldg_loader is None:
            return None
        return sum(m[3] for m in self._bldg_meshes.values()), self._bldg_loader.busy

    def _draw_buildings(self, f, viewproj, rel, rot4, sun_dir, haze, hazekm, lights):
        """地形の上に建物を立てる（地形と同じ深さの中で描く）。"""
        for fid, code3, verts, org, count in getattr(self, "_bldg_new", []):
            old = self._bldg_meshes.pop(fid, None)
            if old:
                old[0].destroy()
            if len(verts):
                self._bldg_meshes[fid] = (_Mesh(verts, [(0, 3), (1, 2), (2, 2)], GL_TRIANGLES), org, code3, count)
        self._bldg_new = []
        if not self._bldg_meshes or not self._bldg_active():
            return
        want = getattr(self, "_bldg_want", set())
        self._bldg_trim(want)
        eye = etiles.eye_vector(self.lat, self.lon, self.eye_height_km())
        extra = np.zeros(3)
        if self._stereo is not None:
            extra = etiles.earth_rotation(self.jd).T @ (self._stereo[0] * astro.AU_KM)
        p = self.p_bldg
        p.bind()
        self._common(p, viewproj)
        p.setUniformValue("u_rot", _qmat(rot4))
        p.setUniformValue1f("u_km", float(1.0 / astro.AU_KM))
        p.setUniformValue("u_sundir", QVector3D(*sun_dir))
        p.setUniformValue("u_zen", QVector3D(*self._gframe[0]))
        p.setUniformValue("u_haze", QVector3D(*haze))
        p.setUniformValue1f("u_hazekm", float(hazekm))
        p.setUniformValue1f("u_lightsOn", float(lights))
        self._set_moon_shadow(p, rel)
        f.glEnable(GL_CULL_FACE)
        for m, org, code3, count in self._bldg_meshes.values():
            if code3 not in want:
                continue
            shift = eye - org + extra
            p.setUniformValue("u_shift", QVector3D(*[float(x) for x in shift]))
            m.draw(f)
        f.glDisable(GL_CULL_FACE)
        p.release()

    def terrain_status(self):
        """地形の読み込みぐあい：(近景の割合, 遠景の割合, 取りに行っている数)。なければ None。"""
        et = self._et
        if not et or not self._et_active():
            return None
        return et["near"].complete(), min(et["far"].complete(), et["coarse"].complete()), etiles.FETCHER.pending()

    def _et_update(self):
        """飛んでいる場所に合わせて、タイルを読み込み・取りに行き、網目を作り直す。毎コマ呼ぶ。"""
        if not self._et_active():
            return
        et = self._et
        lat, lon = self.lat, self.lon
        if et is None:
            et = self._et = {"near": None, "far": None, "coarse": None, "mesh": None, "job": None, "mesh_key": None,
                             "built_t": 0.0, "tex": {}, "tex_ver": {}}
        h_now = self.eye_height_km()
        zfar = etiles.LEVELS["far"][0]
        pf = et["far"]
        wide = (not self.light) and h_now > (18.0 if (pf is not None and pf.z < zfar) else 25.0)
        want_z = {"far": zfar - 1 if wide else zfar}            # 高く飛ぶときは「中くらい」を広く
        for lv, margin in (("coarse", 0.3), ("far", 0.28), ("near", 0.22)):
            p = et[lv]
            if (p is None or not p.contains(lat, lon, margin) or p.layers != etiles.layers_for(lat, lon)
                    or (lv in want_z and p.z != want_z[lv])):
                et[lv] = etiles.Patch(lv, lat, lon, z=want_z.get(lv))
                et["mesh_key"] = None
        changed = False
        for lv in ("coarse", "far", "near"):          # 粗いものから
            p = et[lv]
            if p.complete() < 1.0:
                changed |= bool(p.load_some(24))
            changed |= bool(p.take_done())
        # 低いところから街を見るときは、もっと細かい写真も（日本の中だけ・飛んでいる途中は取りに行かない）
        flying = bool(self.eflight and self.eflight.get("mode") == "auto")
        if h_now < etiles.DETAIL["max_km"] and not flying and etiles.layers_for(lat, lon)[1] == "photo":
            d = et.get("detail")
            if d is None or not d.contains(lat, lon, 0.25):
                et["detail"] = d = etiles.DetailPatch(lat, lon, 4 if self.light else None)
            if d.complete() < 1.0:
                d.load_some(8)
            d.take_done()
        elif et.get("detail") is not None and h_now > etiles.DETAIL["max_km"] * 2:
            et["detail"] = None                       # 高く上がったら、細かい写真は捨てる（メモリ）
            t = et["tex"].pop("detail", None)
            if t is not None:
                t.destroy()
        # 網目：作っている途中のものができていれば差しかえる
        job = et["job"]
        if job is not None and not job.is_alive():
            if getattr(job, "result", None):
                et["mesh"] = job.result
                et["mesh_new"] = True
            et["job"] = None
        if et["job"] is None:
            now = time.monotonic()
            h = self.eye_height_km()
            m = et["mesh"]
            key = tuple((et[lv].version, id(et[lv])) for lv in ("near", "far", "coarse"))
            need = m is None
            if m is not None:
                moved = np.linalg.norm(etiles.eye_vector(lat, lon, h) - m["eye"])
                need |= moved > 0.05 * m["rmax"] + 0.05
                need |= abs(h - m["h"]) > 0.25 * max(m["h"], 0.3)
                need |= key != et["mesh_key"] and now - et["built_t"] > 0.6
            if need:
                import threading
                pats = (et["near"], et["far"], et["coarse"])
                job = threading.Thread(daemon=True)
                job.result = None

                def run(job=job, lat=lat, lon=lon, h=h, near=pats[0]):
                    job.result = etiles.build(pats, lat, lon, h)
                    if job.result:
                        job.result["near_patch"] = near     # 網目の「近景の写真の位置」はこのパッチのもの
                job.run = run
                et["job"] = job
                et["mesh_key"] = key
                et["built_t"] = now
                if m is None:
                    run()                   # 最初の1回は待って作る（何もない地面を見せないように）
                    et["mesh"] = job.result
                    et["mesh_new"] = True
                    et["job"] = None
                else:
                    job.start()
        if changed:
            self.update()

    def _et_texture(self, lv):
        et = self._et
        p = et[lv]
        tex = et["tex"].get(lv)
        ver = (id(p), p.photo_version)
        if tex is None or et["tex_ver"].get(lv) != ver:
            now = time.monotonic()
            if tex is not None and now - et.get("tex_t_" + lv, 0.0) < 0.8 and et["tex_ver"].get(lv, (None,))[0] == id(p):
                return tex                                  # 写真の作り直しは 0.8 秒に1回まで
            hh, ww = p.photo.shape[0], p.photo.shape[1]
            if tex is not None and tex.width() == ww and tex.height() == hh:
                # 同じ大きさなら、作り直さずに中身だけ入れかえる（GPU のメモリを何度も確保しない）
                tex.setData(QOpenGLTexture.RGBA, QOpenGLTexture.UInt8, np.ascontiguousarray(p.photo).data)
                tex.generateMipMaps()
                et["tex_ver"][lv] = ver
                et["tex_t_" + lv] = now
                return tex
            img = QImage(p.photo.data, ww, hh, ww * 4, QImage.Format.Format_RGBA8888)
            new = QOpenGLTexture(img.copy())
            new.setMinMagFilters(QOpenGLTexture.LinearMipMapLinear, QOpenGLTexture.Linear)
            new.setMaximumAnisotropy(8.0)       # 斜めから見た地面がぼやけて筋のようにならないように
            new.setWrapMode(QOpenGLTexture.ClampToEdge)
            new.generateMipMaps()
            if tex is not None:
                tex.destroy()
            et["tex"][lv] = tex = new
            et["tex_ver"][lv] = ver
            et["tex_t_" + lv] = now
        return tex

    def _draw_earth_terrain(self, f, viewproj, rel) -> bool:
        """地球（日本）の地形を描く。描けなければ False（そのときは今までの景色を出す）。"""
        m = self._et_mesh()
        if m is None:
            return False
        et = self._et
        if et.get("mesh_new") or self.m_eterrain is None:
            layout = [(0, 3), (1, 3), (2, 2), (3, 2), (4, 2), (5, 2)]
            if self.m_eterrain is None:
                self.m_eterrain = _Mesh(m["tri"], layout, GL_TRIANGLES)
            else:
                self.m_eterrain.update(m["tri"])
            et["mesh_new"] = False
        tn, tf, tc = self._et_texture("near"), self._et_texture("far"), self._et_texture("coarse")
        dp, td, dmap = et.get("detail"), None, (0.0, 0.0, 0.0, 0.0)
        if dp is not None and m.get("near_patch") is not None and dp.have["photo"]:
            td = self._et_texture("detail")
            dmap = dp.uv_map(m["near_patch"])
        zen = self._gframe[0]
        sun_dir = rel["sun"] / np.linalg.norm(rel["sun"])
        h = self.eye_height_km()
        shift = etiles.eye_vector(self.lat, self.lon, h) - m["eye"]
        if self._stereo is not None:
            shift = shift + etiles.earth_rotation(self.jd).T @ (self._stereo[0] * astro.AU_KM)
        p = self.p_eterrain
        p.bind()
        self._common(p, viewproj)
        m4 = np.eye(4)
        m4[:3, :3] = etiles.earth_rotation(self.jd)
        p.setUniformValue("u_rot", _qmat(m4))
        p.setUniformValue1f("u_km", float(1.0 / astro.AU_KM))
        p.setUniformValue("u_shift", QVector3D(*[float(x) for x in shift]))
        p.setUniformValue("u_sundir", QVector3D(*sun_dir))
        p.setUniformValue("u_zen", QVector3D(*zen))
        p.setUniformValue1f("u_sunvis", float(getattr(self, "_sun_vis", 1.0)))
        self._set_moon_shadow(p, rel)
        day = _smooth(-8.0, 8.0, self._sun_alt)
        dusk = _smooth(-6.0, 2.0, self._sun_alt) * (1.0 - _smooth(4.0, 16.0, self._sun_alt))
        haze = np.array([0.55, 0.66, 0.82]) * day + np.array([0.55, 0.35, 0.25]) * dusk * 0.6 + 0.012
        p.setUniformValue("u_haze", QVector3D(*haze))
        p.setUniformValue1f("u_hazekm", float(45.0 + 25.0 * h))
        # 街明かりの地図は粗い（1画素が約20km）ので、低いところから見ると地面がいちめん光って見える。高い空からだけ使う
        p.setUniformValue1f("u_lightsOn", float((1.0 - _smooth(-10.0, 0.0, self._sun_alt)) * (0.06 + 0.64 * _smooth(8.0, 60.0, h))))
        p.setUniformValue("u_dmap", QVector4D(*[float(x) for x in dmap]))
        # 雲海と海の光の道に使う、地球に固定した座標での向きと、太陽・月の向き（東・北・上）
        zen_, north_, east_ = self._gframe
        rT = m4[:3, :3].T
        p.setUniformValue("u_upE", QVector3D(*[float(x) for x in rT @ zen_]))
        p.setUniformValue("u_eastE", QVector3D(*[float(x) for x in rT @ east_]))
        p.setUniformValue("u_northE", QVector3D(*[float(x) for x in rT @ north_]))
        p.setUniformValue1f("u_eyealt", float(h))
        p.setUniformValue1f("u_unkai", float(self.unkai_km))
        p.setUniformValue("u_sunloc", QVector3D(float(sun_dir @ east_), float(sun_dir @ north_), float(sun_dir @ zen_)))
        md = rel["moon"] / np.linalg.norm(rel["moon"])
        p.setUniformValue("u_moonloc", QVector3D(float(md @ east_), float(md @ north_), float(md @ zen_)))
        lit = (1.0 - float(np.dot(md, sun_dir))) / 2.0           # 月の輝いている割合（満月で 1）
        p.setUniformValue1f("u_moonlight", float(lit * _smooth(-2.0, 3.0, math.degrees(math.asin(max(-1.0, min(1.0, float(md @ zen_))))))))
        p.setUniformValue1f("u_time", float(((self.jd - 2461000.0) * 24.0) % 2000.0 + (time.monotonic() % 7200.0) / 600.0))
        p.setUniformValue1f("u_rt", float(time.monotonic() % 1000.0))
        p.setUniformValue1f("u_glitter", 1.0 if self.sea_glitter else 0.0)
        # 街の夜景：日の入りのあと、だんだん灯りがともる
        p.setUniformValue1f("u_citynight", float(1.0 - _smooth(-7.0, -1.0, self._sun_alt)))
        p.setUniformValue1f("u_sparkle", 0.0 if getattr(self, "light", False) else 1.0)
        for i, (name, t) in enumerate((("u_near", tn), ("u_far", tf), ("u_coarse", tc), ("u_globe", self.tex.get("earth")),
                                       ("u_lights", self.tex.get("earth:night")), ("u_detail", td))):
            p.setUniformValue1i(name, i)
            # 写真がないときは黒をつなぐ（つながないと、前に使った火星などの写真が街明かりとして映ってしまう）
            (t if t is not None else self._black_texture()).bind(i)
        f.glClear(GL_DEPTH_BUFFER_BIT)
        f.glEnable(GL_DEPTH_TEST)
        f.glDepthMask(True)
        f.glDisable(GL_BLEND)
        self.m_eterrain.draw(f)
        f.glActiveTexture(GL_TEXTURE0)
        p.release()
        if self.buildings and not (self.unkai_km > 0 and h > self.unkai_km):      # 雲海の下の街は見えない
            self._draw_buildings(f, viewproj, rel, m4, sun_dir, haze, 45.0 + 25.0 * h,
                                 (1.0 - _smooth(-10.0, 0.0, self._sun_alt)) * 0.7)
        f.glDisable(GL_DEPTH_TEST)
        return True

    def _black_texture(self):
        t = getattr(self, "_black_tex", None)
        if t is None:
            img = QImage(1, 1, QImage.Format.Format_RGBA8888)
            img.fill(QColor(0, 0, 0, 0))
            t = self._black_tex = QOpenGLTexture(img)
        return t

    def _draw_terrain(self, f, viewproj, rel):
        t = self._terrain
        if not t or t["body"] != self.ground_body:
            return
        if not t["mesh_ok"]:
            if self.m_terrain is None:
                self.m_terrain = _Mesh(t["tri"], [(0, 3), (1, 3), (2, 2)], GL_TRIANGLES)
            else:
                self.m_terrain.update(t["tri"])
            t["mesh_ok"] = True
        b = BY_KEY[self.ground_body]
        rot = body_orientation(b, self.jd)
        zen = self._gframe[0]
        sun_dir = rel["sun"] / np.linalg.norm(rel["sun"])
        p = self.p_terrain
        p.bind()
        self._common(p, viewproj)
        m4 = np.eye(4)
        m4[:3, :3] = rot
        p.setUniformValue("u_rot", _qmat(m4))
        p.setUniformValue1f("u_km", float(1.0 / astro.AU_KM))
        p.setUniformValue("u_sundir", QVector3D(*sun_dir))
        p.setUniformValue("u_zen", QVector3D(*zen))
        p.setUniformValue1f("u_sunvis", float(getattr(self, "_sun_vis", 1.0)))
        kind = self._sky_planet()
        p.setUniformValue1i("u_planet", int(kind > 0))
        day = _smooth(-6.0, 10.0, self._sun_alt)
        haze = [0.62, 0.46, 0.32] if kind != 2 else [0.55, 0.33, 0.12]
        p.setUniformValue("u_haze", QVector3D(*(np.array(haze) * (0.05 + 0.95 * day))))
        es = 0.0
        if self.ground_body == "moon":
            # 地球の明かり（地球が空にあって、昼の側がこちらを向いているほど明るい）
            de = rel["earth"] / np.linalg.norm(rel["earth"])
            if float(np.dot(de, zen)) > 0:
                ds = (self.display_pos("sun") - self.display_pos("earth"))
                phase = 0.5 * (1.0 + float(np.dot(-de, ds / np.linalg.norm(ds))))
                es = 0.05 * phase
        p.setUniformValue1f("u_earthshine", float(es))
        p.setUniformValue1i("u_tex", 0)
        self.tex[self.ground_body].bind(0)
        f.glEnable(GL_DEPTH_TEST)
        self.m_terrain.draw(f)
        p.release()

    # ---- 天体望遠鏡モード

    SCOPE_R = 0.46                  # 丸い視野の半径（画面の短い辺に対する割合）

    def set_scope(self, telescope, eyepiece=None, image=None, track=None):
        """望遠鏡をのぞく（telescope=None でやめる）。"""
        self.scope = telescope
        if eyepiece is not None:
            self.scope_eye = eyepiece
        if image is not None:
            self.scope_image = image
        if track is not None:
            self.scope_track = track
        if telescope is None:
            self.g_fov = 60.0
            self._track = None
        self.selected_star = -1
        self.update()

    def scope_view(self):
        if self.scope is None:
            return None
        return scopes.compute(self.scope, self.scope_eye)

    def _scope_flip(self):
        """像の向き → 画面の x・y の向き（-1 = 逆）。"""
        if self.scope is None or self.scope_image == "erect":
            return 1.0, 1.0
        if self.scope_image == "inverted":
            return -1.0, -1.0
        return -1.0, 1.0

    def _apply_scope(self, w, h):
        """視野の広さを望遠鏡に合わせ、追尾するなら同じ星空の方向を向き続ける。"""
        v = self.scope_view()
        r = self.SCOPE_R * min(w, h)
        self.g_fov = v.field * h / (2.0 * r)
        if not self.scope_track:
            self._track = None
            return
        off, zen, north, east = self._gframe_now
        t = self._track
        if t is None or abs(t[1] - self.g_az) > 1e-9 or abs(t[2] - self.g_alt) > 1e-9:
            d = self._ground_dir(self.g_az, self.g_alt)       # 向きを変えたので、新しい方向を追う
        else:
            d = t[0]
            alt, az = astro.alt_az(d, zen, north, east)
            self.g_az, self.g_alt = math.radians(az), math.radians(alt)
        self._track = (d, self.g_az, self.g_alt)

    def _draw_scope_mask(self, painter, w, h):
        """丸い視野の外を黒くし、望遠鏡と倍率を書く。"""
        if self.scope is None:
            return
        cx, cy = w / 2.0, h / 2.0
        r = self.SCOPE_R * min(w, h)
        path = QPainterPath()
        path.addRect(QRectF(0, 0, w, h))
        hole = QPainterPath()
        hole.addEllipse(QPointF(cx, cy), r, r)
        painter.setPen(Qt.NoPen)
        painter.fillPath(path.subtracted(hole), QColor(0, 0, 0))
        g = QRadialGradient(QPointF(cx, cy), r)
        g.setColorAt(0.0, QColor(0, 0, 0, 0))
        g.setColorAt(0.93, QColor(0, 0, 0, 0))
        g.setColorAt(1.0, QColor(0, 0, 0, 255))
        painter.setBrush(QBrush(g))
        painter.drawEllipse(QPointF(cx, cy), r + 0.5, r + 0.5)
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(QColor(60, 70, 85), 1.2))
        painter.drawEllipse(QPointF(cx, cy), r + 1.5, r + 1.5)
        f = QFont(painter.font())
        f.setPointSizeF(9.5)
        painter.setFont(f)
        name = tr(self.scope.name)
        if not self.scope.bino_mag:
            name += " + " + scopes.eyepiece_name(self.scope_eye)
        lines = [name, scopes.describe(self.scope, self.scope_eye)]
        if self.scope_track:
            lines.append(tr("自動追尾中"))
        painter.setPen(QColor(170, 185, 205))
        y = 22
        for t in lines:
            painter.drawText(QPointF(12, y), t)
            y += 18

    # ---- 飛び立つ・着陸する

    LIFT_SEC = 5.0
    LIFT_SWITCH_KM = 100.0          # ここで地上の描き方から宇宙の描き方に切りかえる

    def _lift_geom(self, mag):
        """拡大率 mag のときの、地球の半径と、宇宙に出たあとの視点の距離 [AU]。"""
        m0 = self.magnify
        self.magnify = mag
        try:
            return self.display_radius(self.ground_body), self._default_dist(self.ground_body)
        finally:
            self.magnify = m0

    def _new_lift(self, up, mag):
        r, d = self._lift_geom(mag)
        fov0 = self.g_fov if self.g_fov >= 20 else 90.0
        return {"up": up, "stage": "run", "t0": self.now(), "dur": self.LIFT_SEC, "az": self.g_az,
                "alt0": min(self.g_alt, math.radians(85)), "fov0": fov0, "mag": mag,
                "hend": max((d - r) * astro.AU_KM, 2 * self.LIFT_SWITCH_KM), "h": 0.0,
                "agl0": self.g_agl_km if up else 0.0}      # 空を飛んでいる高さから飛び立つときは、そこから

    def _begin_launch(self):
        mag = self._saved_space[4] if self._saved_space else 1.0
        self._lift = self._new_lift(True, mag)
        self.selected_star = -1
        self.update()

    def _begin_landing(self):
        mag = self.magnify
        self._lift = self._new_lift(False, mag)
        # まず、観測地の真上（宇宙に出たときと同じ場所）まで飛んでくる
        _off, zen, _n, _e = self._obs_frame()
        r, d = self._lift_geom(mag)
        self._lift["stage"] = "pre"
        self._start_fly(self.ground_body, d, zen)
        self.target = self.ground_body
        self.targetChanged.emit(self.ground_body)
        self.selected_star = -1
        self.update()

    def lifting(self) -> bool:
        return self._lift is not None

    def lift_altitude_km(self):
        return self._lift["h"] if self._lift and self._lift["stage"] == "run" else None

    # 飛ぶ速さの目安（時間の割合 → 高度 km）。空気の層の名前が読めるよう、途中はゆっくり
    _LIFT_KEYS = ((0.0, 0.002), (0.10, 0.05), (0.22, 1.0), (0.36, 12.0), (0.46, 50.0), (0.54, 100.0),
                  (0.63, 400.0), (0.80, 6000.0), (1.0, None))

    def _lift_h(self, L, s):
        s = 0.5 * (s + s * s * (3 - 2 * s))
        keys = [(t, L["hend"] if v is None else min(v, L["hend"])) for t, v in self._LIFT_KEYS]
        for (t0, h0), (t1, h1) in zip(keys, keys[1:]):
            if s <= t1:
                k = (s - t0) / (t1 - t0)
                return math.exp(math.log(h0) + (math.log(h1) - math.log(h0)) * k)
        return keys[-1][1]

    def _apply_lift(self):
        L = self._lift
        if L is None:
            return
        if L["stage"] == "pre":
            if self._fly:
                return
            L["stage"] = "run"
            L["t0"] = self.now()
        u = min(1.0, max(0.0, (self.now() - L["t0"]) / L["dur"]))
        s = u if L["up"] else 1.0 - u
        hk = self._lift_h(L, s)
        L["h"] = hk
        if hk < self.LIFT_SWITCH_KM:
            # 空気の中: 地上の描き方のまま、空を見上げて、空気をうすくしていく
            self.ground = True
            self._lift_cam = None
            self.magnify = 1.0
            self._air = self._air_at(hk)
            k = _smooth(0.0, 0.3, s)
            self.g_az = L["az"]
            if self.ground_body == "earth" and self.earth_terrain:
                # 日本の上：地形があるので、空へ昇る・空から降りる高さに目を置き、地面を見下ろす
                self.g_agl_km = max(terrain.EYE_KM, hk, L.get("agl0", 0.0))
                if not L["up"]:
                    # 降りたら地平線のあたりを見る（真上を見上げて降りると、地形が見えないので）
                    L["alt_end"] = L["alt0"] if L["alt0"] < math.radians(40.0) else math.radians(6.0)
                    k2 = _smooth(0.02, 0.4, s)
                    self.g_alt = L["alt_end"] + (math.radians(-70.0) - L["alt_end"]) * k2
                else:
                    self.g_alt = L["alt0"] + (math.radians(88.0) - L["alt0"]) * k
            else:
                self.g_alt = L["alt0"] + (math.radians(88.0) - L["alt0"]) * k
            self.g_fov = L["fov0"] + (90.0 - L["fov0"]) * k
        else:
            # 宇宙: 真上へ昇りながら、視線を地平線へ、最後に足もとの地球へ向ける
            self.ground = False
            self._air = 1.0
            lh = math.log(hk)
            lo, hi = math.log(self.LIFT_SWITCH_KM), math.log(L["hend"])
            self.magnify = math.exp(math.log(max(L["mag"], 1e-9)) * _smooth(lo, hi, lh))
            off, zen, north, east = self._obs_frame()
            hdir = north * math.cos(L["az"]) + east * math.sin(L["az"])
            q = _smooth(math.log(300.0), lo + (hi - lo) * 0.85, lh)
            if not L["up"] and self.ground_body == "earth" and self.earth_terrain:
                # 日本へ降りるとき：ずっと足もとの地面を見ながら降りる（地上に入ると -70° で地形が見える）
                phi = math.radians(-70.0) + (math.radians(-90.0) - math.radians(-70.0)) * q
            else:
                phi = math.radians(88.0) + (math.radians(-90.0) - math.radians(88.0)) * q
            fwd = math.cos(phi) * hdir + math.sin(phi) * zen
            up = -math.sin(phi) * hdir + math.cos(phi) * zen
            # 最後に、宇宙での画面の向き（黄道の北が上）にそろえる
            r = _smooth(0.5, 1.0, q)
            if r > 0:
                right_s = np.cross(fwd, np.array([0.0, 0.0, 1.0]))
                if np.linalg.norm(right_s) > 1e-6:
                    right_s /= np.linalg.norm(right_s)
                    up_s = np.cross(right_s, fwd)
                    ang = math.atan2(float(np.dot(np.cross(up, up_s), fwd)), float(np.dot(up, up_s)))
                    a = ang * r
                    up = up * math.cos(a) + np.cross(fwd, up) * math.sin(a) + fwd * float(np.dot(fwd, up)) * (1 - math.cos(a))
            radius = self.display_radius(self.ground_body) + hk / astro.AU_KM
            eye = self.display_pos(self.ground_body) + zen * radius
            self._lift_cam = (eye, fwd / np.linalg.norm(fwd), up / np.linalg.norm(up))
            if self.target != self.ground_body:
                self.target = self.ground_body
                self.targetChanged.emit(self.ground_body)
            self.dist = radius
            self.yaw = math.atan2(zen[1], zen[0])
            self.pitch = math.asin(max(-1.0, min(1.0, float(zen[2]))))
        if u >= 1.0:
            self._finish_lift()

    def _finish_lift(self):
        """飛んでいる途中なら、すぐに着いたことにする。"""
        L = self._lift
        if L is None:
            return
        self._lift = None
        self._lift_cam = None
        self._air = 1.0
        self._fly = None
        self._lift_done_at = self.now()      # 着いてから、軌道の線をゆっくり出す
        if L["up"]:
            self.g_agl_km = terrain.EYE_KM
            self.eflight = None
            _off, zen, _n, _e = self._obs_frame()
            self.ground = False
            self.magnify = L["mag"]
            self.target = self.ground_body
            self.dist = self._default_dist(self.ground_body)
            self.yaw = math.atan2(zen[1], zen[0])
            self.pitch = math.asin(max(-1.0, min(1.0, float(zen[2]))))
            self.targetChanged.emit(self.ground_body)
        else:
            self.ground = True
            self.magnify = 1.0
            self.g_az, self.g_alt, self.g_fov = L["az"], L.get("alt_end", L["alt0"]), L["fov0"]
            self.g_agl_km = terrain.EYE_KM
        self.statusChanged.emit("")
        self.update()

    def _air_at(self, hk):
        """高度 hk [km] での空気の濃さ（地上の地球 = 1）。"""
        if self.ground_body == "mars":
            return 0.6 * math.exp(-hk / 11.0)     # 火星の空気はうすいが、ちりで空が明るい
        if self.ground_body == "titan":
            return min(1.0, 1.3 * math.exp(-hk / 45.0))   # タイタンは地球より厚い大気（もやが高くまで）
        if self.ground_body != "earth":
            return 0.0                            # 月・イオなど：空気なし
        return math.exp(-hk / 12.0)

    def hazy_sky(self) -> bool:
        """タイタンの地面にいて、厚いもやで空の天体が見えないとき。"""
        return (self.ground and self.ground_body == "titan" and self.scope is None
                and getattr(self, "_air_eff", 1.0) > 0.3)

    # 流星群のもとになった天体と、その流星群
    DUST_SHOWER = {"phaethon": ("gem",), "encke": ("nta",), "halley": ("eta", "ori")}

    def _dust_points(self, key):
        """天体の軌道にそって散らばる、ちりの粒（日心黄道座標 AU）。軌道は変わらないので1度だけ作る。"""
        cache = getattr(self, "_dust_cache", {})
        self._dust_cache = cache
        if key not in cache:
            b = sbs.BY_KEY[key]
            rng = np.random.default_rng(3200)
            n = 2600
            # 平均近点角を一様にとると、遠日点の側にちりが多く集まる（ゆっくり動くので）
            m = rng.uniform(0, 2 * math.pi, n)
            ecc = m.copy()
            for _ in range(30):
                ecc = ecc - (ecc - b.e * np.sin(ecc) - m) / (1 - b.e * np.cos(ecc))
            xp = b.a * (np.cos(ecc) - b.e)
            yp = b.a * math.sqrt(1 - b.e * b.e) * np.sin(ecc)
            x, y, z = astro._orbit_to_ecliptic(xp, yp, b.i, b.peri + b.node, b.node)
            pts = np.stack([x, y, z], axis=1)
            r = np.linalg.norm(pts, axis=1, keepdims=True)
            pts = pts + rng.normal(0, 1, (n, 3)) * (0.012 + 0.02 * r)     # 帯の太さ（遠いほど広がる）
            cache[key] = (pts, rng.uniform(0.35, 1.0, n))
        return cache[key]

    def _unfocused(self, key):
        """「軌道 フェートン」などのとき、ほかの小天体は出さない（「軌道 惑星」では小天体を出さない）。"""
        return bool(self.orbit_focus) and (key in sbs.BY_KEY or key == "pluto") and key != self.orbit_focus

    def draw_dust_stream(self, painter, rel, viewproj, w, h):
        """「軌道 フェートン」など：軌道にそったちりの帯と、地球がそこを通る時期の印。"""
        key = self.orbit_focus
        if (not key or key not in self.DUST_SHOWER or not self.show_orbits or self.ground
                or "sun" not in rel or self._lift_cam is not None):
            return
        sun = rel["sun"]
        if np.linalg.norm(sun) > 30:
            return
        pts, bright = self._dust_points(key)
        fade = _smooth(0.3, 3.3, self.now() - self._lift_done_at)
        # 天体のすぐ近くでは、ちりの帯（何百万kmの太さ）が手前にかぶって見えるので薄くする
        near = min((float(np.linalg.norm(v)) for k, v in rel.items() if k != "sun"), default=1.0)
        fade *= _smooth(0.002, 0.02, near)
        if fade < 0.02:
            return
        painter.save()
        painter.setPen(Qt.NoPen)
        for p, b in zip(pts, bright):
            pr = self._project(sun + p, viewproj, w, h)
            if pr is None:
                continue
            painter.setBrush(QColor(255, 225, 170, int(110 * b * fade)))
            painter.drawEllipse(QPointF(pr[0], pr[1]), 1.3, 1.3)
        f = painter.font()
        f.setPointSizeF(13.0)
        f.setBold(True)
        painter.setFont(f)
        col = QColor(255, 210, 120)
        for sk in self.DUST_SHOWER[key]:
            sh = next((s for s in ev.SHOWERS if s.key == sk), None)
            if sh is None:
                continue
            lon = math.radians(sh.lam + 180.0)        # そのとき地球のいる方向（太陽から見て）
            pr = self._project(sun + np.array([math.cos(lon), math.sin(lon), 0.0]), viewproj, w, h)
            if pr is None:
                continue
            x, y = pr[0], pr[1]
            painter.setPen(QPen(col, 2.0))
            painter.setBrush(Qt.NoBrush)
            painter.drawEllipse(QPointF(x, y), 9.0, 9.0)
            mon = int(((sh.lam - 280.0) % 360.0) / 30.4) + 1      # 太陽黄経から、だいたいの月
            if EN_MODE:
                import calendar
                t = f"{tr(sh.name)} (Earth passes here in {calendar.month_name[mon]})"
            else:
                t = f"{sh.name}（地球がここを通るのは{mon}月）"
            painter.setPen(QColor(0, 0, 0, int(200 * fade)))
            painter.drawText(QPointF(x + 13 + 1, y + 5 + 1), t)
            col.setAlpha(int(255 * fade))
            painter.setPen(col)
            painter.drawText(QPointF(x + 13, y + 5), t)
        painter.restore()

    def draw_perigee_marks(self, painter, rel, viewproj, w, h):
        """「軌道 月」：月の軌道の、地球にいちばん近い所（近地点）と遠い所（遠地点）に印をつける。"""
        pts = getattr(self, "_moon_orbit_pts", None)
        if (not self.orbit_moons_only or not self.show_orbits or self.ground or pts is None
                or "earth" not in rel):
            return
        scale = self.moon_scale()
        if np.linalg.norm(rel["earth"]) > 0.08 * scale:
            return
        d = np.linalg.norm(pts, axis=1)
        painter.save()
        f = painter.font()
        f.setPointSizeF(13.0)
        f.setBold(True)
        painter.setFont(f)
        for i, (ja, en, col) in ((int(np.argmin(d)), ("近地点", "Perigee", QColor(255, 200, 120))),
                                 (int(np.argmax(d)), ("遠地点", "Apogee", QColor(150, 200, 255)))):
            pr = self._project(rel["earth"] + pts[i] * scale, viewproj, w, h)
            if pr is None:
                continue
            x, y, _dep = pr
            painter.setPen(QPen(col, 2.0))
            painter.setBrush(col)
            painter.drawEllipse(QPointF(x, y), 5.0, 5.0)
            t = (f"{en} {d[i] * astro.AU_KM:,.0f} km" if EN_MODE else f"{ja}（{d[i] * astro.AU_KM / 1e4:.1f}万km）")
            painter.setPen(QColor(0, 0, 0, 200))
            painter.drawText(QPointF(x + 10 + 1, y - 8 + 1), t)
            painter.setPen(col)
            painter.drawText(QPointF(x + 10, y - 8), t)
        painter.restore()

    @staticmethod
    def geo_distance(key, jd):
        """地球の中心から天体までの距離 [AU]（「比べる」用。月と惑星）。"""
        if key == "moon":
            return float(np.linalg.norm(astro.moon_geocentric(jd)))
        pos = astro.all_positions(jd)
        return float(np.linalg.norm(pos[key] - pos["earth"]))

    def draw_compare(self, painter, w=None, h=None):
        """「比べる」：別の日の月や惑星の見かけの大きさを、点線の円で重ねる。"""
        if not self.compare:
            return
        key, d_ref, label = self.compare
        if key not in self._screen:
            return
        x, y, r = self._screen[key]
        if r < 3.0:
            return
        d_now = self.geo_distance(key, self.jd)
        rr = r * d_now / d_ref
        inset = key != "moon" and max(r, r * d_now / d_ref) < 60.0 and w and h
        if inset:
            # 惑星は望遠鏡でも小さいので、横に拡大図を出して比べる（いま＝色の円、点線＝比べる日）
            big = 0.11 * min(w, h)
            k = big / max(r, rr)
            x, y = w * 0.17, h * 0.42
            painter.save()
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(0, 0, 0, 150))
            painter.drawEllipse(QPointF(x, y), big * 1.35, big * 1.35)
            b0 = BY_KEY.get(key)
            c = QColor.fromRgbF(*b0.color) if b0 else QColor(220, 120, 80)
            grad = QRadialGradient(QPointF(x - r * k * 0.3, y - r * k * 0.3), r * k * 1.3)
            grad.setColorAt(0.0, c.lighter(130))
            grad.setColorAt(1.0, c.darker(160))
            painter.setBrush(QBrush(grad))
            painter.drawEllipse(QPointF(x, y), r * k, r * k)
            f = painter.font()
            f.setPointSizeF(12.0)
            f.setBold(True)
            painter.setFont(f)
            painter.setPen(QColor(220, 220, 220))
            t = "Enlarged" if EN_MODE else "拡大図"
            painter.drawText(QPointF(x - painter.fontMetrics().horizontalAdvance(t) / 2, y - big * 1.35 - 6), t)
            painter.restore()
            r, rr = r * k, rr * k
        pen = QPen(QColor(150, 220, 255, 230), max(1.5, r / 90.0))
        pen.setStyle(Qt.DashLine)
        painter.save()
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(QPointF(x, y), rr, rr)
        pct = (d_ref / d_now - 1.0) * 100.0
        km_now = d_now * astro.AU_KM
        km_ref = d_ref * astro.AU_KM
        b = BY_KEY.get(key)
        f = painter.font()
        f.setPointSizeF(max(11.0, min(18.0, r / 12.0)))
        f.setBold(True)
        painter.setFont(f)
        if key == "moon":
            if EN_MODE:
                t1 = f"Dashed circle: the Moon on {label} ({km_ref:,.0f} km)"
                t2 = f"Now: {km_now:,.0f} km, {abs(pct):.0f}% {'larger' if pct >= 0 else 'smaller'}"
            else:
                t1 = f"点線：{label}の月（{km_ref:,.0f} km）"
                t2 = f"いまの月：{km_now:,.0f} km（{abs(pct):.0f}% {'大きい' if pct >= 0 else '小さい'}）"
        else:
            # 惑星は遠いので「万 km」と、見かけの直径（秒角）で
            def arc(d):
                return 2.0 * b.radius_km / (d * astro.AU_KM) * 206264.806 if b else 0.0
            name = tr(b.name) if b else key
            if EN_MODE:
                t1 = f"Dashed circle: {name} on {label} ({km_ref / 1e6:,.1f} million km, {arc(d_ref):.1f}\")"
                t2 = (f"Now: {km_now / 1e6:,.1f} million km, {arc(d_now):.1f}\" "
                      f"({abs(pct):.0f}% {'larger' if pct >= 0 else 'smaller'})")
            else:
                t1 = f"点線：{label}の{name}（{km_ref / 1e4:,.0f}万 km・直径 {arc(d_ref):.1f}秒角）"
                t2 = (f"いまの{name}：{km_now / 1e4:,.0f}万 km・直径 {arc(d_now):.1f}秒角"
                      f"（{abs(pct):.0f}% {'大きい' if pct >= 0 else '小さい'}）")
        fm = painter.fontMetrics()
        ty = y + max(r, rr) + fm.height() * 1.2
        if inset:
            ty = y + max(r, rr) * 1.35 + fm.height() * 1.3
            x = max(x, max(fm.horizontalAdvance(t1), fm.horizontalAdvance(t2)) / 2 + 12)
        for t in (t1, t2):
            tw = fm.horizontalAdvance(t)
            painter.setPen(QColor(0, 0, 0, 180))
            painter.drawText(QPointF(x - tw / 2 + 1, ty + 1), t)
            painter.setPen(QColor(190, 235, 255))
            painter.drawText(QPointF(x - tw / 2, ty), t)
            ty += fm.height() * 1.15
        painter.restore()

    def _sky_planet(self):
        """空と地面の色の種類（0 = 地球・空気なし, 1 = 火星, 2 = タイタン）。"""
        return {"mars": 1, "titan": 2}.get(self.ground_body, 0)

    def _lift_layer(self, hk):
        if self.ground_body != "earth":
            if hk < 100 and self.ground_body == "mars":
                return tr("火星の大気（ちりで空が色づく）")
            if hk < 300 and self.ground_body == "titan":
                return tr("タイタンの厚い大気（オレンジのもや）")
            return tr("宇宙空間")
        if hk < 12:
            return tr("対流圏（雲や雨ができるところ）")
        if hk < 50:
            return tr("成層圏（オゾン層があるところ）")
        if hk < 85:
            return tr("中間圏（流れ星が光るところ）")
        if hk < 95:
            return tr("熱圏")
        if hk < 115:
            return tr("カーマン・ライン（ここから宇宙・高度100 km）")
        if hk < 360:
            return tr("熱圏（オーロラが光るところ）")
        if hk < 450:
            return tr("国際宇宙ステーション（ISS）の高さ（約400 km）")
        if 33000 < hk < 38500:
            return tr("静止衛星の高さ（約3万6千 km）")
        return tr("宇宙空間")

    # ---- 地球の上を飛ぶ（日本の地形の上）

    SPEEDS = (0.0, 0.01, 0.05, 0.25, 1.0, 3.0, 8.0, 20.0)      # km/s（0.25 ≒ 旅客機、1 ≒ マッハ3）
    FLY_AGL = 0.6           # 自動で飛んで着いたときの高さ [km]

    def can_earth_fly(self) -> bool:
        return self._et_active()

    def earth_fly_to(self, name, lat, lon, agl_end=None, look=None, end_view=None, jd_to=None, done=None):
        """日本の中の場所へ、地形の上をグイーンと飛んでいく。look=(緯度, 経度) なら、着くときにそちらを向く。
        end_view=(方位, 高度, 視野) [ラジアン, ラジアン, 度] なら、着くときにその向き・視野へゆっくり変える。
        jd_to なら、飛んでいるあいだに時刻もなめらかにそこへ変える（夕方へ、夜へ…と空の色が移っていく）。
        done は、着いたときに呼ぶ関数。"""
        self._finish_lift()
        self._fly = None
        a0 = self.g_agl_km
        a1 = self.FLY_AGL if agl_end is None else agl_end
        p0 = etiles.unit(math.radians(self.lat), math.radians(self.lon))
        p1 = etiles.unit(math.radians(lat), math.radians(lon))
        ang = math.acos(max(-1.0, min(1.0, float(np.dot(p0, p1)))))
        d = ang * etiles.R_KM
        dur = 6.0 + 3.6 * math.sqrt(min(d, 1500.0) / 100.0) + (5.0 * math.log2(d / 1500.0) if d > 1500.0 else 0.0)
        self.eflight = {"mode": "auto", "t0": self.now(), "dur": dur,
                        "p0": p0, "p1": p1, "ang": ang, "a0": a0, "a1": a1, "name": name,
                        "peak": float(np.clip(d * 0.06, 2.0, 120.0)), "dist": d, "speed": 0.0, "look": look,
                        "end_view": end_view, "fov0": self.g_fov, "done": done}
        if jd_to is not None:
            self.eflight["jd0"], self.eflight["jd1"] = journey_start_jd(self.jd, self.lon, jd_to, lon), jd_to
            self.set_jd(self.eflight["jd0"])
        # 道すじと行き先のタイルを先に取ってきてから出発する（のっぺりした地面を飛ばないように）
        keys = etiles.route_tiles(self.lat, self.lon, lat, lon)
        etiles.request_all(keys)
        missing = [k for k in keys if not etiles.have_tile(*k)]
        if missing and not etiles.offline():
            self.eflight["prep"] = keys
            self.eflight["prep_n"] = len(keys)
            self.eflight["prep_t0"] = time.monotonic()
        self.eflight_speed = 0.0
        self.update()

    def earth_free_flight(self, on: bool):
        """キーボードで自由に飛ぶ（W/S で速さ、←→ で向き、↑↓ で上下）。"""
        if on:
            self._finish_lift()
            self.eflight = {"mode": "free", "speed": 0.0}
            if self.g_agl_km < 0.3:
                self.g_agl_km = 0.3              # 少し浮かんでから
            self.eflight_speed = self.SPEEDS[3]
        else:
            self.eflight = None
            self.eflight_speed = 0.0
        self.update()

    def stop_earth_flight(self, land=True):
        self.eflight = None
        self.eflight_speed = 0.0
        if land:
            self.g_agl_km = terrain.EYE_KM
        self.update()

    def earth_flying(self) -> bool:
        return self.eflight is not None

    def _slerp(self, p0, p1, ang, s):
        if ang < 1e-9:
            return p0
        return (math.sin((1 - s) * ang) * p0 + math.sin(s * ang) * p1) / math.sin(ang)

    def _eflight_step(self, dt):
        fl = self.eflight
        if fl is None:
            return
        if not (self.ground and self.ground_body == "earth"):
            self.eflight = None
            return
        if fl["mode"] == "auto" and fl.get("prep"):
            t = time.monotonic()
            if t - fl.get("prep_chk", 0.0) < 0.3:
                return
            fl["prep_chk"] = t
            left = [k for k in fl["prep"] if not etiles.have_tile(*k)]
            F = etiles.FETCHER
            gave_up = 0
            keep = []
            for k in left:
                nfail = F.fail_count.get(k, 0)
                if nfail >= 3:
                    gave_up += 1                          # 3回取れなかったタイルはあきらめる
                    continue
                if nfail and not F.is_wanted(k):
                    F.request(*k)                         # 取れなかったものは、もう一度頼む
                keep.append(k)
            if len(keep) != fl.get("prep_left"):
                fl["prep_moved"] = t                      # 進んだ時刻
            fl["prep"] = keep
            fl["prep_left"] = len(keep)
            fl["prep_gaveup"] = fl.get("prep_gaveup", 0) + gave_up
            stalled = t - fl.get("prep_moved", fl["prep_t0"]) > 30.0   # 30秒まったく進まなければ、あきらめて出発
            limit = 180.0 if self.flight_wait_full else 30.0      # 読み込み終えるまで待つ設定でも、3分で出発する
            if not keep or etiles.offline() or stalled or t - fl["prep_t0"] > limit:
                fl.pop("prep", None)
                fl["t0"] = self.now()               # 出発
            self.update()
            return
        if fl["mode"] == "auto":
            u = min(1.0, (self.now() - fl["t0"]) / fl["dur"])
            s = u * u * u * (u * (u * 6 - 15) + 10)            # なめらかに速くなって、なめらかに止まる
            p = self._slerp(fl["p0"], fl["p1"], fl["ang"], s)
            q = self._slerp(fl["p0"], fl["p1"], fl["ang"], min(1.0, s + 0.002))
            lat = math.degrees(math.asin(max(-1.0, min(1.0, float(p[2])))))
            lon = math.degrees(math.atan2(float(p[1]), float(p[0])))
            if s < 0.998:
                # 進む向き（方位）
                d = q - p
                n_ = np.array([-math.sin(math.radians(lat)) * math.cos(math.radians(lon)),
                               -math.sin(math.radians(lat)) * math.sin(math.radians(lon)), math.cos(math.radians(lat))])
                e_ = np.array([-math.sin(math.radians(lon)), math.cos(math.radians(lon)), 0.0])
                if np.linalg.norm(d) > 1e-12:
                    self.g_az = math.atan2(float(np.dot(d, e_)), float(np.dot(d, n_)))
            hump = math.sin(math.pi * s) ** 0.8
            prev = (self.lat, self.lon)
            self.lat, self.lon = lat, lon
            self.g_agl_km = max(0.02, fl["a0"] + (fl["a1"] - fl["a0"]) * s + fl["peak"] * hump)
            self.g_alt = math.radians(-3.0 - 16.0 * math.sin(math.pi * min(1.0, s * 1.15)) ** 1.5)
            if fl.get("jd1") is not None:
                # 時刻も、飛ぶのに合わせてなめらかに（出発と到着の土地の「時刻」がつながるように）
                st = _smooth(0.08, 0.92, u)
                self.set_jd(fl["jd0"] + (fl["jd1"] - fl["jd0"]) * st)
            ev = fl.get("end_view")
            if ev is not None and s > 0.6:
                # 着く前に、絶景がいちばんよく見える向き・視野へ、ゆっくり変える
                k = _smooth(0.6, 1.0, s)
                taz, talt, tfov = ev
                da = (taz - self.g_az + math.pi) % (2 * math.pi) - math.pi
                self.g_az = self.g_az + da * k
                self.g_alt = self.g_alt * (1 - k) + talt * k
                f0 = max(1e-3, fl["fov0"])
                self.g_fov = math.exp(math.log(f0) * (1 - k) + math.log(max(1e-3, tfov)) * k)
            elif fl.get("look") and s > 0.7:
                # 着く前に、見る先（街のビルなど）の方へゆっくり向きを変える
                tl, to = fl["look"]
                dn = (tl - lat) * 111.0
                de = (to - lon) * 111.0 * math.cos(math.radians(lat))
                taz = math.atan2(de, dn)
                k = _smooth(0.7, 1.0, s)
                da = (taz - self.g_az + math.pi) % (2 * math.pi) - math.pi
                self.g_az = self.g_az + da * k
                dist = max(math.hypot(dn, de), 0.05)
                talt = -math.degrees(math.atan2(self.g_agl_km, dist)) + 4.0
                self.g_alt = math.radians(math.degrees(self.g_alt) * (1 - k) + talt * k)
            if dt > 0:
                mv = math.radians(math.hypot(lat - prev[0], (lon - prev[1]) * math.cos(math.radians(lat)))) * etiles.R_KM
                fl["speed"] = mv / dt
            if u >= 1.0:
                self.eflight = None
                self.place = fl["name"]
                if fl.get("end_view") is not None:
                    self.g_az, self.g_alt, self.g_fov = fl["end_view"]
                elif not fl.get("look"):
                    self.g_alt = math.radians(-4.0)
                if fl.get("jd1") is not None:
                    self.set_jd(fl["jd1"])
                if fl.get("done"):
                    fl["done"]()
            self.update()
            return
        # 自由に飛ぶ：見ている向きへ進む
        v = self.eflight_speed
        fl["speed"] = v
        if v <= 0 or dt <= 0:
            return
        step = v * dt
        horiz = step * math.cos(self.g_alt)
        dz = step * math.sin(self.g_alt)
        la, lo, az = math.radians(self.lat), math.radians(self.lon), self.g_az
        dl = horiz / (etiles.R_KM + self.eye_height_km())
        la2 = math.asin(math.sin(la) * math.cos(dl) + math.cos(la) * math.sin(dl) * math.cos(az))
        lo2 = lo + math.atan2(math.sin(az) * math.sin(dl) * math.cos(la), math.cos(dl) - math.sin(la) * math.sin(la2))
        lat, lon = math.degrees(la2), (math.degrees(lo2) + 180.0) % 360.0 - 180.0
        self.lat, self.lon = lat, lon
        self.g_agl_km = float(np.clip(self.g_agl_km + dz, 0.02, 100.0))
        self.update()

    def _eflight_key(self, k) -> bool:
        """自由に飛んでいるときのキー。使ったら True。"""
        fl = self.eflight
        if fl is None or fl["mode"] != "free":
            return False
        sp = list(self.SPEEDS)
        i = min(range(len(sp)), key=lambda j: abs(sp[j] - self.eflight_speed))
        if k == Qt.Key_W:
            self.eflight_speed = sp[min(i + 1, len(sp) - 1)]
        elif k == Qt.Key_S:
            self.eflight_speed = sp[max(i - 1, 0)]
        elif k == Qt.Key_X:
            self.eflight_speed = 0.0
        elif k in (Qt.Key_A, Qt.Key_Left):
            self.g_az -= math.radians(4.0)
        elif k in (Qt.Key_D, Qt.Key_Right):
            self.g_az += math.radians(4.0)
        elif k == Qt.Key_Up:
            self.g_alt = min(math.radians(60.0), self.g_alt + math.radians(3.0))
        elif k == Qt.Key_Down:
            self.g_alt = max(math.radians(-80.0), self.g_alt - math.radians(3.0))
        elif k == Qt.Key_Escape:
            self.earth_free_flight(False)
        else:
            return False
        return True

    @staticmethod
    def _km_text(km):
        return f"{km * 1000:,.0f} m" if km < 1 else (f"{km:.1f} km" if km < 100 else f"{km:,.0f} km")

    def _draw_eflight_hud(self, painter, w, h):
        if not (self.ground and self.ground_body == "earth" and self._et_active()):
            return
        fl = self.eflight
        agl = self.g_agl_km
        # 出典と、読み込みのぐあい（右下）
        fs = QFont()
        fs.setPointSizeF(8.5)
        painter.setFont(fs)
        st = self.terrain_status()
        nearp = self._et["near"] if self._et else None
        world = nearp is not None and nearp.layers[0] != "dem"
        info = etiles.CREDIT_WORLD if world else tr("地形・写真：国土地理院")
        if st and min(st[0], st[1]) < 0.999:
            if etiles.offline():
                info = tr("地形のタイルを取ってこられません（ネットにつながっていますか）") + "　" + info
            else:
                info = tr("地形を読み込み中") + f" {int(100 * (st[0] + st[1]) / 2)}%　" + info
        if self.show_con_art and self._con_fade > 0.05 and self._night > 0.05:
            info += "　" + tr(CONART_CREDIT)
        if self.peaks and self._peak_vis[0]:
            info += "　" + tr(peaklabels.CREDIT)
        bs = self.buildings_status()
        if bs is not None:
            if bs[0] > 0:
                info += "　" + tr(plateau.credit_for(self.lat, self.lon))
            if bs[1] > 0:
                info = tr("建物を読み込み中") + "　" + info
        r = QRect(int(w * 0.3), h - 70, int(w * 0.7) - 12, 44)
        fl_ = int(Qt.AlignRight | Qt.AlignBottom | Qt.TextWordWrap)
        painter.setPen(QColor(0, 0, 0, 160))
        painter.drawText(r.translated(1, 1), fl_, info)
        painter.setPen(QColor(225, 232, 245, 210))
        painter.drawText(r, fl_, info)
        if fl is None and agl < 0.01:
            return
        v = fl["speed"] if fl else 0.0
        lines = [f"{tr('高度')} {self._km_text(self.eye_height_km())}（{tr('地面から')} {self._km_text(agl)}）"]
        if fl is not None:
            kmh = v * 3600.0
            lines.append(f"{tr('速さ')} {kmh:,.0f} km/h" + (f"（{tr('マッハ')} {v / 0.34:.1f}）" if v > 0.3 else ""))
            if fl["mode"] == "auto":
                lines.append(f"→ {tr(fl['name'])}")
                if fl.get("prep"):
                    n_all = max(1, fl["prep_n"])
                    left = fl.get("prep_left", n_all)
                    done = 1.0 - left / n_all
                    el = int(time.monotonic() - fl["prep_t0"])
                    idle = int(time.monotonic() - fl.get("prep_moved", fl["prep_t0"]))
                    spin = "◐◓◑◒"[int(time.monotonic() * 4) % 4]          # 動いていることが分かるように
                    lines.append(f"{spin} " + tr("道すじの地形を先読み中") + f" {int(done * 100)}%（{n_all - left} / {n_all}）　{el}" + tr("秒"))
                    if idle >= 8:
                        lines.append(tr("取れないタイルを取り直しています") + f"（{max(0, 30 - idle)}" + tr("秒で出発") + "）")
                    if fl.get("prep_gaveup"):
                        lines.append(tr("取れなかったタイル") + f" {fl['prep_gaveup']}")
            else:
                lines.append(tr("W/S：速さ　←→：向き　↑↓：上下　X：止まる　Esc：やめる"))
        f1 = QFont()
        f1.setPointSizeF(12)
        f1.setBold(True)
        painter.setFont(f1)
        y = 14
        for i, t in enumerate(lines):
            if i == 2 and fl and fl["mode"] == "free":
                f2 = QFont()
                f2.setPointSizeF(9)
                painter.setFont(f2)
            r = QRect(14, y, w - 28, 24)
            painter.setPen(QColor(0, 0, 0, 170))
            painter.drawText(r.translated(1, 1), Qt.AlignLeft | Qt.AlignTop, t)
            painter.setPen(QColor(235, 245, 255))
            painter.drawText(r, Qt.AlignLeft | Qt.AlignTop, t)
            y += 24

    # ---- テロップ（画面の下に大きく出す文字。録画にも写る）

    TELOP_FADE = 0.35

    def set_telop(self, text: str):
        text = text or ""
        if text != self.telop_text:
            self.telop_prev = (self.telop_text, self.now())
            self.telop_text = text
            self.telop_since = self.now()
            self.update()

    def start_telop_track(self, track):
        """テロップの表を、いまを0秒として流しはじめる（None で止める）。"""
        self.telop_track = track
        self.telop_t0 = self.now()
        if track is None:
            self.set_telop("")
        else:
            self._telop_follow()

    def _telop_follow(self):
        if self.telop_track:
            text, _ = telops.at(self.telop_track, self.now() - self.telop_t0)
            self.set_telop(text)

    def _telop_busy(self) -> bool:
        """テロップのために描き直しを続ける必要があるか（表を流している・ふわっと出入りしている）。"""
        now = self.now()
        return (self.telop_track is not None or now - self.telop_since < self.TELOP_FADE
                or now - self.telop_prev[1] < self.TELOP_FADE)

    def telop_active(self) -> bool:
        return bool(self.telop_text) or (self.now() - self.telop_prev[1] < self.TELOP_FADE and bool(self.telop_prev[0]))

    def _draw_telop(self, painter, w, h):
        self._telop_follow()
        now = self.now()
        items = []
        if self.telop_text:
            items.append((self.telop_text, min(1.0, (now - self.telop_since) / self.TELOP_FADE)))
        pt, pt0 = self.telop_prev
        if pt and now - pt0 < self.TELOP_FADE:
            items.append((pt, 1.0 - (now - pt0) / self.TELOP_FADE))
        if not items:
            return
        if self.dome:
            cx, cy, R = self.dome_geometry()
            area = QRectF(cx - R * 0.72, cy + R * 0.38, R * 1.44, R * 0.42)
        else:
            area = QRectF(w * 0.06, h * 0.70, w * 0.88, h * 0.22)
        base = max(14.0, min(w, h) / 20.0)
        for text, a in items:
            # 1行が入りきらなければ、まず文字を小さくして（7割まで）1行に収める
            size = base
            font = QFont()
            font.setBold(True)
            font.setPixelSize(int(size))
            painter.setFont(font)
            widest = max(painter.fontMetrics().horizontalAdvance(t) for t in text.split("\n"))
            if widest > area.width():
                size = max(base * 0.7, base * area.width() / widest * 0.98)
                font.setPixelSize(int(size))
                painter.setFont(font)
            fm = painter.fontMetrics()
            a = max(0.0, min(1.0, a))
            flags = int(Qt.AlignHCenter | Qt.AlignVCenter | Qt.TextWordWrap)
            br = QRectF(fm.boundingRect(area.toRect(), flags, text))
            band = br.adjusted(-size * 0.7, -size * 0.35, size * 0.7, size * 0.35)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(0, 0, 0, int(150 * a)))
            painter.drawRoundedRect(band, size * 0.35, size * 0.35)
            painter.setBrush(Qt.NoBrush)
            sh = max(1.0, size / 16.0)
            painter.setPen(QColor(0, 0, 0, int(220 * a)))
            painter.drawText(area.translated(sh, sh), flags, text)
            painter.setPen(QColor(255, 255, 255, int(255 * a)))
            painter.drawText(area, flags, text)

    text_in_video = True          # テロップ・字幕を絵に出すか（オフにすると、文字なしの動画を録って、あとで編集で入れられる）
    subtitle = ""                 # ツアー・台本の字幕（設定でオンのときだけ、絵の中にも出す）
    subtitles_in_video = False

    def show_note(self, text, sec=16.0):
        """絶景の短い解説を、画面の上の方に少しのあいだ出す。"""
        self._note = (text, self.now(), float(sec)) if text else None
        self.update()

    def _draw_note(self, painter, w, h):
        n = self._note
        if not n:
            return
        text, t0, sec = n
        el = self.now() - t0
        if el > sec:
            self._note = None
            return
        a = min(1.0, el / 0.6, (sec - el) / 1.2)
        size = max(12.0, min(w, h) / 36.0)
        font = QFont()
        font.setPixelSize(int(size))
        painter.setFont(font)
        area = QRectF(w * 0.14, size * 4.2, w * 0.72, size * 6.0)        # 左上の高度・速さの文字より下に
        flags = int(Qt.AlignHCenter | Qt.AlignTop | Qt.TextWordWrap)
        br = QRectF(painter.fontMetrics().boundingRect(area.toRect(), flags, text)).adjusted(-size * 0.8, -size * 0.5,
                                                                                            size * 0.8, size * 0.5)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(8, 12, 24, int(170 * a)))
        painter.drawRoundedRect(br, size * 0.5, size * 0.5)
        painter.setPen(QColor(235, 240, 250, int(255 * a)))
        painter.drawText(area, flags, text)
        self._marker_live = True            # 消えるまで描き直す

    # ---- 太陽を見る道具（日食グラス・投影板）

    def _sun_tool_bodies(self, rel, viewproj, w, h):
        """太陽と、太陽の前にかかる天体（月・金星・水星）の、画面での位置と半径。"""
        focal = h / (2 * math.tan(math.radians(self._fov) / 2))
        out = {}
        for k in ("sun", "moon", "venus", "mercury"):
            if k not in rel:
                continue
            pr = self._project(rel[k], viewproj, w, h)
            if pr is None:
                continue
            out[k] = (pr[0], pr[1], self.display_radius(k) / pr[2] * focal, pr[2])
        return out

    def draw_sun_tool(self, painter, rel, viewproj, w, h):
        """「太陽を見る道具」。日食グラス：まわりはまっ暗で、太陽だけがオレンジ色に見える。
        投影板：太陽望遠鏡が白い板に映した、大きな太陽の像（上下左右が逆さに映る）。"""
        tool = self.sun_tool
        if not tool or not (self.ground and self.ground_body == "earth") or self._dome_on:
            return
        bod = self._sun_tool_bodies(rel, viewproj, w, h)
        sun = bod.get("sun")
        up = sun is not None and self._above(rel["sun"], margin=0.0)
        small = max(12.0, min(w, h) / 40.0)
        font = QFont()
        font.setPixelSize(int(small))
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        if tool == "glasses":
            painter.fillRect(QRectF(0, 0, w, h), QColor(0, 0, 0))
            if up:
                sx, sy, sr, sd = sun
                sr = max(sr, 1.5)
                self._sun_disc(painter, sx, sy, sr, (255, 176, 60), (200, 95, 20))
                self._sun_covers(painter, bod, sx, sy, sr, sd, 1.0, sx, sy, False, QColor(0, 0, 0))
            label = tr("日食グラスで見ています")
        else:
            painter.fillRect(QRectF(0, 0, w, h), QColor(38, 36, 34))
            bc = QPointF(w / 2, h / 2)
            br = min(w, h) * 0.44
            g = QRadialGradient(bc, br * 1.1)
            g.setColorAt(0.0, QColor(236, 234, 226))
            g.setColorAt(1.0, QColor(190, 188, 180))
            painter.setPen(Qt.NoPen)
            painter.setBrush(QBrush(g))
            painter.drawEllipse(bc, br, br)            # 白い投影板
            if up:
                sx, sy, sr, sd = sun
                R = br * 0.78
                k = R / max(sr, 1e-6)
                self._sun_disc(painter, bc.x(), bc.y(), R, (255, 246, 214), (224, 196, 140))
                # 望遠鏡は像を上下左右さかさに映すので、太陽の中心から見た位置を180度まわす
                self._sun_covers(painter, bod, sx, sy, sr, sd, k, bc.x(), bc.y(), True, QColor(52, 48, 44))
            label = tr("投影板（太陽望遠鏡の像。上下左右が逆さに映ります）")
        on_screen = up and -sun[2] < sun[0] < w + sun[2] and -sun[2] < sun[1] < h + sun[2]
        if not up or (tool == "glasses" and not on_screen):
            painter.setFont(font)
            painter.setPen(QColor(220, 220, 220))
            msg = (tr("太陽が見えていません（太陽の方を向くか、昼の時刻にしてください）") if not up
                   else tr("太陽は画面の外です（太陽の方を向いてください）"))
            painter.drawText(QRectF(0, h * 0.40, w, small * 3), int(Qt.AlignCenter), msg)
        painter.setFont(font)
        painter.setPen(QColor(230, 200, 150) if tool == "glasses" else QColor(230, 230, 225))
        painter.drawText(QRectF(small, small * 0.8, w - 2 * small, small * 1.6), int(Qt.AlignLeft | Qt.AlignTop), label)
        painter.restore()

    def _sun_disc(self, painter, x, y, r, c_in, c_out):
        """周りが暗くなる（周縁減光）太陽の円。"""
        g = QRadialGradient(QPointF(x, y), r)
        g.setColorAt(0.0, QColor(*c_in))
        g.setColorAt(0.75, QColor(*[int(a * 0.8 + b * 0.2) for a, b in zip(c_in, c_out)]))
        g.setColorAt(1.0, QColor(*c_out))
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(g))
        painter.drawEllipse(QPointF(x, y), r, r)

    def _sun_covers(self, painter, bod, sx, sy, sr, sd, k, cx, cy, flip, color):
        """太陽の前にある月・金星・水星を、太陽の円の中だけに黒く描く。"""
        path = QPainterPath()
        path.addEllipse(QPointF(cx, cy), sr * k, sr * k)
        painter.save()
        painter.setClipPath(path)
        painter.setPen(Qt.NoPen)
        painter.setBrush(color)
        for key in ("moon", "venus", "mercury"):
            b = bod.get(key)
            if b is None or b[3] >= sd:
                continue                     # 太陽より向こうにあるときは前にかからない
            dx, dy = (b[0] - sx) * k, (b[1] - sy) * k
            if flip:
                dx, dy = -dx, -dy
            rr = max(b[2] * k, 1.2 if key != "moon" else 0.0)
            if math.hypot(dx, dy) > sr * k + rr:
                continue
            painter.drawEllipse(QPointF(cx + dx, cy + dy), rr, rr)
        painter.restore()

    def _draw_subtitle(self, painter, w, h):
        """字幕：テロップより小さく、画面のいちばん下に（テロップとは重ならない）。録画にもそのまま写る。"""
        text = (self.subtitle or "").strip()
        if not (self.subtitles_in_video and text):
            return
        if self.dome:
            cx, cy, R = self.dome_geometry()
            area = QRectF(cx - R * 0.62, cy + R * 0.80, R * 1.24, R * 0.14)
            size = max(11.0, R / 22.0)
        else:
            size = max(12.0, min(w, h) / 30.0)
            area = QRectF(w * 0.05, h - size * 3.0 - max(h * 0.015, 36.0), w * 0.90, size * 3.0)   # 下の出典・方角の文字より上
        font = QFont()
        font.setPixelSize(int(size))
        painter.setFont(font)
        flags = int(Qt.AlignHCenter | Qt.AlignBottom | Qt.TextWordWrap)
        fm = painter.fontMetrics()
        br = QRectF(fm.boundingRect(area.toRect(), flags, text))
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(0, 0, 0, 120))
        painter.drawRoundedRect(br.adjusted(-size * 0.5, -size * 0.2, size * 0.5, size * 0.2), size * 0.3, size * 0.3)
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QColor(0, 0, 0, 200))
        painter.drawText(area.translated(1.5, 1.5), flags, text)
        painter.setPen(QColor(240, 244, 255))
        painter.drawText(area, flags, text)

    def _draw_lift_hud(self, painter, w, h):
        hk = self.lift_altitude_km()
        if hk is None:
            return
        if hk < 1:
            alt = f"{hk * 1000:.0f} m"
        elif hk < 100:
            alt = f"{hk:.1f} km"
        else:
            alt = f"{hk:,.0f} km"
        text = f"{tr('高度')} {alt}"
        layer = self._lift_layer(hk)
        f1 = QFont()
        f1.setPointSizeF(20)
        f1.setBold(True)
        f2 = QFont()
        f2.setPointSizeF(12)
        painter.setPen(QColor(0, 0, 0, 160))
        for font, t, y in ((f1, text, h * 0.80), (f2, layer, h * 0.80 + 34)):
            painter.setFont(font)
            r = QRect(0, int(y), w, 40)
            painter.setPen(QColor(0, 0, 0, 170))
            painter.drawText(r.translated(1, 1), Qt.AlignHCenter | Qt.AlignTop, t)
            painter.setPen(QColor(235, 245, 255))
            painter.drawText(r, Qt.AlignHCenter | Qt.AlignTop, t)
        hint = QFont()
        hint.setPointSizeF(9)
        painter.setFont(hint)
        painter.setPen(QColor(200, 210, 230, 170))
        painter.drawText(QRect(0, int(h * 0.80) + 60, w, 30), Qt.AlignHCenter | Qt.AlignTop,
                         tr("クリックかキーで、すぐに着きます"))

    def _obs_frame(self, jd=None):
        """地上の観測者の位置と向き: (天体の中心からのベクトル[AU], 天頂, 北, 東)。"""
        jd = self.jd if jd is None else jd
        if self.ground_body == "earth":
            off, zen, north, east = astro.observer_frame(jd, self.lat, self.lon)
            if self._et_active():
                off = zen * ((astro.EARTH_RADIUS_KM + self.eye_height_km()) / astro.AU_KM)
            return off, zen, north, east
        b = BY_KEY[self.ground_body]
        R = body_orientation(b, jd)
        la, lo = math.radians(self.gb_lat), math.radians(self.gb_lon)
        zen = R @ np.array([math.cos(la) * math.cos(lo), math.cos(la) * math.sin(lo), math.sin(la)])
        pole = R[:, 2]
        east = np.cross(pole, zen)
        if np.linalg.norm(east) < 1e-9:
            east = np.cross(R[:, 0], zen)
        east /= np.linalg.norm(east)
        north = np.cross(zen, east)
        t = self._terrain
        h0 = t["h0"] if t and t["body"] == self.ground_body else 0.0
        off = zen * ((b.radius_km + h0 + terrain.EYE_KM) / astro.AU_KM)
        return off, zen, north, east

    def set_ground_body(self, body, name="", lat=0.0, lon=0.0):
        """地上モードで立つ天体と場所を変える（body="earth" なら地球に戻る）。"""
        self._finish_lift()
        self.ground_body = body
        if body != "earth":
            self.gb_place, self.gb_lat, self.gb_lon = name, lat, lon
            self._build_terrain()
        else:
            self._terrain = None
        self.clear_trails()
        self.update()

    def ground_place_name(self):
        if self.ground_body == "earth":
            return self.place
        sep = ", " if EN_MODE else "・"
        return f"{terrain.body_name(self.ground_body)}{sep}{tr(self.gb_place)}" if self.gb_place else \
            terrain.body_name(self.ground_body)

    def _build_terrain(self):
        b = BY_KEY[self.ground_body]
        tri, horizon, h0 = terrain.build(self.ground_body, self.gb_lat, self.gb_lon, b.radius_km)
        self._terrain = {"body": self.ground_body, "lat": self.gb_lat, "lon": self.gb_lon, "horizon": horizon,
                         "h0": h0, "tri": tri, "real": terrain.available(self.ground_body), "mesh_ok": False}

    def reload_terrain(self):
        terrain.forget("moon")
        terrain.forget("mars")
        if self.ground_body != "earth":
            self._build_terrain()
        self.update()

    def terrain_horizon(self, az_deg):
        if self.ground_body == "earth":
            m = self._et and self._et.get("mesh")
            if not m or not self._et_active():
                return None
            return float(m["horizon"][int(round((az_deg % 360.0) * 2)) % 720])
        t = self._terrain
        if not t or t["body"] != self.ground_body:
            return None
        return float(t["horizon"][int(round((az_deg % 360.0) * 2)) % 720])

    def set_place(self, name, lat, lon):
        self.place, self.lat, self.lon = name, lat, lon
        self.update()

    def ground_altaz(self, key):
        """地上モードで、天体の高度・方位 [度]。"""
        off, zen, north, east = self._obs_frame()
        eye = self.positions[self.ground_body] + off
        return astro.alt_az(self.display_pos(key) - eye, zen, north, east)

    def _track_step(self):
        """「追う」：時間が進んでも、その天体を画面のまん中に置いたままにする。"""
        key = self.track_key
        if (key not in BY_KEY and not self.is_minor(key)) or key == self.ground_body:
            self.track_key = None
            return
        alt, az = self.ground_altaz(key)
        self.g_az = math.radians(az)
        self.g_alt = math.radians(max(alt, -20.0))

    def look_at(self, key):
        """地上モードで、その天体の方を向く。地平線の下なら False。"""
        self._finish_lift()
        if (key not in BY_KEY and not self.is_minor(key)) or key == self.ground_body:
            return False
        alt, az = self.ground_altaz(key)
        self.g_az = math.radians(az)
        self.g_alt = math.radians(max(alt, 5.0))
        self.target = key
        self.targetChanged.emit(key)
        self.update()
        return alt > 0

    def _draw_reticle(self, painter, x, y, r):
        """Stellarium のような、ゆっくり回る4つのかぎ形の印。"""
        a0 = (self.now() * 30.0) % 90.0                    # 1秒に30度
        painter.save()
        painter.setBrush(Qt.NoBrush)
        rect = QRectF(x - r, y - r, 2 * r, 2 * r)
        for pen in (QPen(QColor(0, 0, 0, 140), 4.0), QPen(QColor(255, 90, 80, 235), 2.0)):
            pen.setCapStyle(Qt.RoundCap)
            painter.setPen(pen)
            for i in range(4):
                painter.drawArc(rect, int((a0 + 90 * i) * 16), int(38 * 16))
        painter.restore()
        self._marker_live = True                           # 印を回すために、描き続ける

    def _conart_prepare(self):
        """星座絵を読み込み、3つの目じるしの星に合わせて、空に貼る位置を決める。"""
        import json
        from .stars import DATA_DIR
        self._conart = []
        path = DATA_DIR / "conart" / "conart.json"
        try:
            art = json.load(open(path, encoding="utf-8"))["art"]
        except (OSError, ValueError, KeyError):
            return
        cat = self.stars
        hip_index = {int(h): i for i, h in enumerate(cat.hip) if int(h) > 0}
        ids = {c.id: i for i, c in enumerate(cat.constellations)}
        for cid, items in art.items():
            ci = ids.get(cid, -1)
            for it in items:
                try:
                    pts = [(a[0], a[1], cat.dir[hip_index[int(a[2])]]) for a in it["anchors"]]
                except KeyError:
                    continue
                geo = _conart_geometry(pts, it["size"])
                if geo is None:
                    continue
                img = QImage(str(DATA_DIR / "conart" / it["file"]))
                if img.isNull():
                    continue
                tex = QOpenGLTexture(img.convertToFormat(QImage.Format.Format_Grayscale8))
                tex.setMinMagFilters(QOpenGLTexture.LinearMipMapLinear, QOpenGLTexture.Linear)
                tex.setWrapMode(QOpenGLTexture.ClampToEdge)
                tex.generateMipMaps()
                self._conart.append((ci, tex) + geo)

    def _draw_conart(self, f, viewproj, k):
        if self._conart is None:
            self._conart_prepare()
        if not self._conart:
            return
        p = self.p_conart
        p.bind()
        p.setUniformValue("u_viewproj", _qmat(viewproj))
        p.setUniformValue1i("u_tex", 0)
        f.glEnable(GL_BLEND)
        f.glBlendFunc(GL_ONE, GL_ONE)                  # 黒いところは透明に、線だけが光る
        f.glDepthMask(False)
        for ci, tex, o, u, v in self._conart:
            b = (1.5 if ci == self.selected_con else 0.2) * k
            if self.selected_con >= 0 and ci != self.selected_con:
                b *= 0.6
            p.setUniformValue("u_color", QVector3D(0.55 * b, 0.7 * b, 1.0 * b))
            p.setUniformValue("u_o", QVector3D(*(o * 1000.0)))
            p.setUniformValue("u_u", QVector3D(*(u * 1000.0)))
            p.setUniformValue("u_v", QVector3D(*(v * 1000.0)))
            tex.bind(0)
            self.m_uvquad.draw(f)
        f.glDepthMask(True)
        f.glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
        p.release()

    # 光跡：明るさで3つに分けて、明るい星ほど明るい線に
    DIU_GROUPS = ((-2.0, 1.5, 1.0), (1.5, 3.0, 0.55), (3.0, 4.3, 0.28))
    DIU_STEPS = 72

    def set_diurnal(self, on: bool):
        """星の光跡を描く・やめる。描きはじめは、いまの時刻から（もう一度オンにすると、描き直し）。"""
        self.diurnal = bool(on)
        self._diu_start = self.jd if on else None
        self.update()

    def _diurnal_points(self, mag_lo, mag_hi, span_days):
        """光跡の線分（黄道座標の単位ベクトル）：いまの位置から、span_days 日前までの星の通り道。"""
        cat = self.stars
        n = min(cat.count, 4000)
        m = (cat.mag[:n] >= mag_lo) & (cat.mag[:n] < mag_hi)
        d = cat.dir[:n][m]
        if not len(d):
            return np.zeros((0, 3), np.float32)
        axis = astro.equatorial_to_ecliptic(np.array([0.0, 0.0, 1.0]))       # 天の北極
        k = max(2, min(self.DIU_STEPS, int(span_days * 2 * self.DIU_STEPS) + 2))
        ang = np.linspace(0.0, span_days / 0.99726957 * 2 * math.pi, k)      # 1恒星日でひと回り
        # ロドリゲスの回転：昔ほど、星は東にあった（赤経の大きい向きへ回す）
        c, sn = np.cos(ang)[:, None, None], np.sin(ang)[:, None, None]
        kd = np.cross(axis, d)[None]
        dot = (d @ axis)[None, :, None] * axis[None, None, :]
        pts = d[None] * c + kd * sn + dot * (1 - c)                            # (k, n, 3)
        seg = np.stack([pts[:-1], pts[1:]], axis=2)                            # (k-1, n, 2, 3)
        return seg.reshape(-1, 3).astype(np.float32)

    def _draw_diurnal(self, f, viewproj, night):
        if self._diu_start is None or self.jd < self._diu_start or self.jd - self._diu_start > 30:
            self._diu_start = self.jd                    # 時刻を戻した・大きく飛ばしたときは、描き直し
        span = min(self.jd - self._diu_start, 0.99726957)
        if span <= 1e-5:
            return
        key = round(span, 4)
        if self._diu_meshes is None or self._diu_meshes[0] != key:
            meshes = self._diu_meshes[1] if self._diu_meshes else [None] * len(self.DIU_GROUPS)
            for gi, (lo, hi, _b) in enumerate(self.DIU_GROUPS):
                data = self._diurnal_points(lo, hi, span)
                if meshes[gi] is None:
                    meshes[gi] = _Mesh(data, [(0, 3)], GL_LINES)
                else:
                    meshes[gi].update(data)
            self._diu_meshes = (key, meshes)
        p = self.p_line
        p.bind()
        self._common(p, viewproj)
        p.setUniformValue("u_offset", QVector3D(0, 0, 0))
        p.setUniformValue1f("u_scale", 1000.0)
        f.glEnable(GL_BLEND)
        f.glBlendFunc(GL_SRC_ALPHA, GL_ONE)              # 重なるほど明るく（写真のように）
        for (lo, hi, b), m in zip(self.DIU_GROUPS, self._diu_meshes[1]):
            k = b * night
            p.setUniformValue("u_color", QVector4D(0.85 * k, 0.9 * k, 1.0 * k, 1.0))
            m.draw(f)
        f.glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
        p.release()

    def select_con(self, ci: int):
        """星座を選ぶ（線を明るくして、解説パネルに解説を出す）。"""
        self.selected_con = ci
        self.selected_star = -1
        self.conSelected.emit(ci)
        self.update()

    def look_dir(self, direction, fov=None):
        """地上モードで、その方向（黄道座標の向き）を向く。"""
        self._finish_lift()
        off, zen, north, east = self._obs_frame()
        alt, az = astro.alt_az(np.asarray(direction), zen, north, east)
        self.g_az = math.radians(az)
        self.g_alt = math.radians(max(alt, 5.0))
        if fov:
            self.g_fov = fov
        self.update()
        return alt > 0

    def fly_to(self, key: str, dist: float | None = None, pitch: float | None = None, view_dir=None):
        """ツアー用：その天体へ、指定した距離まで飛んでいく。pitch は見下ろす角度 [度]。"""
        self._finish_lift()
        if not self.valid_key(key):
            return
        self.selected_star = -1
        new_dist = dist if dist is not None else self._default_dist(key)
        if view_dir is None:
            view_dir = self._galaxy_view_dir(key)
        if pitch is not None:
            p = math.radians(pitch)
            view_dir = np.array([math.cos(p) * math.cos(self.yaw), math.cos(p) * math.sin(self.yaw), math.sin(p)])
        self._start_fly(key, max(new_dist, self._min_dist(key)), view_dir)
        self.target = key
        self.targetChanged.emit(key)
        self.update()

    def overview(self):
        self._finish_lift()
        self.selected_star = -1
        self._start_fly("sun", 70.0, None)
        self.target = "sun"
        self.targetChanged.emit("sun")

    def _start_fly(self, to_key, to_dist, view_dir):
        from_focus = self._focus()
        sep = float(np.linalg.norm(self.display_pos(to_key) - from_focus))
        d0, d1 = self.dist, to_dist
        # 遠くへ行くときは、いったん引いて両方が見える高さを通る
        arc = max(0.0, math.log(max(sep, 1e-12) * 1.3) - max(math.log(d0), math.log(d1)))
        fl = {"from_focus": from_focus, "from_key": self.target, "to": to_key,
              "from_dist": d0, "to_dist": d1, "arc": arc, "t0": self.now(),
              "dur": min(4.5, 1.6 + 0.35 * max(0.0, math.log10(max(sep / max(min(d0, d1), 1e-12), 1.0))))}
        if view_dir is not None:
            yaw1 = math.atan2(view_dir[1], view_dir[0])
            dy = (yaw1 - self.yaw + math.pi) % (2 * math.pi) - math.pi
            fl.update(yaw0=self.yaw, dyaw=dy, pitch0=self.pitch,
                      pitch1=math.asin(max(-0.99, min(0.99, view_dir[2]))))
        self._fly = fl

    def _galaxy_view_dir(self, key):
        """銀河へ行くときの見下ろす向き（カメラが注視点のどちら側にいるか）。"""
        if self.is_neb(key):
            # 星雲・星団は、写真と同じ形に見えるように地球の側から見る
            c = neb.NEBULAE[int(key[2:])].pos
            return -c / np.linalg.norm(c)
        if key in BY_KEY and key != "sun" and BY_KEY[key].orbit is not None:
            # 惑星・衛星は、太陽に照らされた側から見る（夜の側に回りこむと、真っ黒な玉になってしまう）。
            # 真正面より30度ずらして、昼と夜のさかい目のでこぼこも見えるように
            to_sun = self.positions["sun"] - self.display_pos(key)
            n = float(np.linalg.norm(to_sun))
            if n > 0:
                d = to_sun / n
                c, sn = math.cos(math.radians(30)), math.sin(math.radians(30))
                v = np.array([d[0] * c - d[1] * sn, d[0] * sn + d[1] * c, d[2] + 0.2])
                return v / np.linalg.norm(v)
            return None
        if not self.is_galaxy(key) or key == "u:cmb":
            return None
        if key.startswith("c:"):
            i = int(key[2:])
            normal = np.cross(self.gcat.major[i], self.gcat.second[i])
            to_us = -self.gcat.center[i] / np.linalg.norm(self.gcat.center[i])
            if np.dot(normal, to_us) < 0:
                normal = -normal
            v = to_us * 0.85 + normal * 0.45
            return v / np.linalg.norm(v)
        g = gx.BY_KEY[key]
        if self.has_photo(key) and g.center is not None:
            return -g.center / np.linalg.norm(g.center)        # 写真があるときは地球から見た向きで
        normal = g.rot[:, 2]
        if g.kind == "milkyway":
            # 銀河北極の側から、太陽のある側を手前にして見下ろす
            v = normal * math.cos(math.radians(50)) - g.rot[:, 0] * math.sin(math.radians(50))
        else:
            to_us = -g.center / np.linalg.norm(g.center)
            if np.dot(normal, to_us) < 0:
                normal = -normal
            # 地球から見える向きに近い角度から、少しだけ傾けて見る
            v = to_us * 0.85 + normal * 0.45
        return v / np.linalg.norm(v)

    def set_magnify(self, m: float):
        self.magnify = m
        self.dist = max(self.dist, self._min_dist(self.target))
        self.update()

    # ---------------------------------------------------------- 大きさ・位置

    def display_radius(self, key: str) -> float:
        if key in crafts.BY_KEY:
            return 1e-10
        if key.startswith("s:"):
            return 0.06 * KM
        if key.startswith("n:"):
            return neb.NEBULAE[int(key[2:])].radius_au
        if key.startswith("x:"):
            if self.exo is None:
                return 1e-3
            return (self.exo.systems[int(key[2:])]["srad"] or 1.0) * 695700.0 * KM
        if key.startswith("mp:"):
            d = self.mp.diameter_km(int(key[3:])) if self.mp is not None else 0.0
            return max(d, 1.0) / 2 * KM * self.magnify
        if key == "u:cmb":
            return cosmos.CMB_AU
        if key.startswith("c:"):
            return float(self.gcat.radius[int(key[2:])])
        if key in gx.BY_KEY:
            return gx.BY_KEY[key].radius_kpc * gx.KPC_AU
        b = BY_KEY[key]
        m = min(self.magnify, 10.0) if key == "sun" else self.magnify
        return b.radius_km * KM * m

    _INNER_KM = {"earth": 384400.0}

    def sat_scale(self, parent: str) -> float:
        """拡大表示のとき、衛星が惑星に埋もれないように衛星の軌道も広げる倍率。"""
        if self.magnify <= 1.0:
            return 1.0
        inner = self._INNER_KM.get(parent)
        if inner is None:
            moons = [s for s in sats.BY_PARENT[parent] if sats.is_major(s)] or sats.BY_PARENT[parent]
            inner = min(s.a_km for s in moons)
        return max(1.0, self.magnify * BY_KEY[parent].radius_km / (inner * 0.75))

    def sat_hidden(self, key: str) -> bool:
        """惑星を拡大表示しているとき、拡大した惑星の中に埋もれてしまう小さな衛星は出さない。"""
        st = sats.BY_KEY.get(key)
        if st is None or sats.is_major(st) or self.magnify <= 1.0:
            return False
        return st.a_km * self.sat_scale(st.parent) < self.magnify * BY_KEY[st.parent].radius_km * 1.3

    def shadow_factor(self, key: str) -> float:
        """衛星が親の惑星の影に入っている度合い（1：日なた、0：影の中）。木星の衛星の食など。"""
        b = BY_KEY.get(key)
        if b is None or b.parent in ("", "sun") or b.parent not in self.positions or key not in self.positions:
            return 1.0
        par = self.positions[b.parent]
        u = par - self.positions["sun"]
        u = u / max(float(np.linalg.norm(u)), 1e-30)
        rel = self.positions[key] - par
        along = float(rel @ u)
        if along <= 0:
            return 1.0
        perp = float(np.linalg.norm(rel - along * u)) * astro.AU_KM
        R = BY_KEY[b.parent].radius_km
        return _smooth(R * 0.97, R * 1.04, perp)

    def moon_scale(self) -> float:
        return self.sat_scale("earth")

    def craft_pos(self, key: str) -> np.ndarray:
        sc = crafts.BY_KEY[key]
        p = crafts.position(sc, self.jd)
        if p is None:
            t0, t1 = crafts.span(sc)
            p = crafts.position(sc, min(max(self.jd, t0), t1))
        return p

    def display_pos(self, key: str) -> np.ndarray:
        if key in crafts.BY_KEY:
            return self.craft_pos(key)
        if key.startswith("s:"):
            sa = self.artsats[int(key[2:])]
            if not artsat.usable(sa, self.jd):
                return self.positions["earth"].copy()
            return self.positions["earth"] + artsat.offset(sa, self.jd)
        if key.startswith("n:"):
            return neb.NEBULAE[int(key[2:])].pos
        if key.startswith("x:"):
            if self.exo is None:
                return self.positions["sun"]
            return self.exo.pos[int(key[2:])]
        if key.startswith("mp:"):
            if self.mp is None:
                return self.positions["sun"]
            return self.mp.position(int(key[3:]), self.jd)
        if key == "u:cmb":
            return self.positions["sun"]
        if key.startswith("c:"):
            return self.gcat.center[int(key[2:])]
        if key in gx.BY_KEY:
            return gx.BY_KEY[key].center
        par = BY_KEY[key].parent if key in BY_KEY else ""
        if par and par != "sun":
            e = self.positions[par]
            return e + (self.positions[key] - e) * self.sat_scale(par)
        return self.positions[key]

    def _min_dist(self, key):
        if key in crafts.BY_KEY:
            return 1e-6
        if key.startswith("s:"):
            return 1e-8
        if key.startswith("n:"):
            return self.display_radius(key) * 0.3
        if key.startswith("x:"):
            return self.display_radius(key) * 1.5
        if key.startswith("mp:"):
            return max(1e-6, self.display_radius(key) * 1.15)
        if key == "u:cmb":
            return 1.0
        if self.is_galaxy(key):
            return self.display_radius(key) * 0.05
        return self.display_radius(key) * 1.15

    def _default_dist(self, key):
        if key.startswith("s:"):
            return 2.5e-5                 # 約3700 km 離れて、地球の丸みと一緒に見る
        if key.startswith("n:"):
            return self.display_radius(key) * 3.2
        if key.startswith("x:") and self.exo is not None:
            return max(self.exo.system_size(int(key[2:])) * 3.0, 0.05)
        if key.startswith("mp:"):
            # 軌道の形と、まわりの小惑星が見えるくらいの距離から
            r = float(np.linalg.norm(self.display_pos(key)))
            return max(0.8, min(r * 0.9, 60.0))
        if key in crafts.BY_KEY:
            # 航路が見えるくらいの距離から（遠くへ行った探査機ほど引いて見る）
            r = float(np.linalg.norm(self.craft_pos(key)))
            return max(1.5, r * 0.6)
        if key == "u:cmb":
            return cosmos.CMB_AU * 2.6
        if self.is_galaxy(key):
            return self.display_radius(key) * (2.3 if key == "g:mw" else 2.8)
        if key == "sun":
            return max(5.0, self._min_dist("sun") * 4)
        r = self.display_radius(key)
        if BY_KEY[key].ring:
            r *= 2.4
        return r * 7.0

    def _focus(self) -> np.ndarray:
        if self._fly:
            fl = self._fly
            s = min(1.0, (self.now() - fl["t0"]) / fl["dur"])
            s = s * s * (3 - 2 * s)
            # 移動元の天体も動き続けるので、その時点の位置から補間する
            a = fl["from_focus"] if fl["from_key"] is None else self.display_pos(fl["from_key"])
            if fl.get("arc", 0) > 0.5:
                # 遠距離の移動：視点が十分に引いてから横へ動く
                s = min(1.0, max(0.0, (s - 0.25) / 0.5))
                s = s * s * (3 - 2 * s)
            return a + (self.display_pos(fl["to"]) - a) * s
        return self.display_pos(self.target)

    def _cam_dir(self) -> np.ndarray:
        cp = math.cos(self.pitch)
        return np.array([cp * math.cos(self.yaw), cp * math.sin(self.yaw), math.sin(self.pitch)])

    # ---------------------------------------------------------- 時間

    def update(self):
        self._idle_frames = 0
        super().update()

    def now(self) -> float:
        """アニメーションの時計。録画中は「1コマ = 1/30秒」で進む仮想の時計になる。"""
        return self._vclock if self.recording else time.monotonic()

    def start_recording(self, on_frame):
        """録画を始める。描画するたびに on_frame(画像) が呼ばれる。"""
        self._vclock = time.monotonic()
        if self._fly:      # 飛行中なら、仮想の時計に合わせて続ける
            self._fly["t0"] -= time.monotonic() - self._vclock
        self._on_frame = on_frame
        self.recording = True

    def stop_recording(self):
        if self.recording and self._fly:
            self._fly["t0"] += time.monotonic() - self._vclock
        self.recording = False
        self._on_frame = None
        self._last_tick = time.monotonic()

    flight_wait_full = True     # 飛ぶ前に、道すじの地形と写真を読み込み終えるまで待つ（録画ではその間を録らない）

    START_HOLD_MAX = 90.0       # 録画の始まりで地形を待つのは、長くてもこの秒数まで

    def begin_start_hold(self):
        """台本の録画を始めたところで、最初の場所の地形・写真・建物を読み終えるまで録画のコマを進めない。
        （読み込み途中ののっぺりした地面や、海のように見える地面が動画の最初に入らないように）"""
        self._start_hold = time.monotonic()
        self.update()

    def _start_hold_active(self) -> bool:
        t0 = getattr(self, "_start_hold", None)
        if t0 is None:
            return False
        el = time.monotonic() - t0
        done = el > self.START_HOLD_MAX or not self.recording
        if not done and el > 0.6:
            if not (self.ground and self.ground_body == "earth") or etiles.offline():
                done = True
            else:
                st = self.terrain_status()
                bs = self.buildings_status()
                done = (st is not None and min(st[0], st[1]) >= 0.999
                        and (bs is None or bs[1] == 0) and el > 1.5)
        if done:
            self._start_hold = None
            if self.recording:
                self._last_tick = time.monotonic()
        return not done

    def loading_hold(self) -> bool:
        """録画中に、地形の読み込みを待っているところ（このあいだは録画のコマを進めない）。"""
        if self.recording and self._start_hold_active():
            return True
        fl = self.eflight
        return bool(self.recording and self.flight_wait_full and fl is not None and fl.get("prep"))

    def _tick(self):
        if self.loading_hold():
            # 時計を止めて、読み込みだけ進める。動画には待ち時間が入らない
            self._eflight_step(0.0)
            self._et_update()
            self._bldg_update()
            QOpenGLWidget.update(self)
            return
        if self.recording:
            from .recorder import FPS
            self._vclock += 1.0 / FPS
            dt = 1.0 / FPS
        else:
            now = time.monotonic()
            dt = now - self._last_tick
            self._last_tick = now
        now = self.now()
        self._eflight_step(dt)
        self._glide_step()
        self._tilt_step()
        self._et_update()
        self._mem_guard()
        self._bldg_update()
        if self._lift:
            pass                  # 飛んでいるあいだは時間を止める（地球が回って足もとがずれないように）
        elif not self.paused and self.step_unit:
            # コマ送り: 1恒星日（星が止まって見える）か1太陽日（太陽が止まって見える）ずつ飛ぶ
            self._step_acc += dt * self.step_rate * (1.0 if self.speed >= 0 else -1.0)
            n = int(self._step_acc)
            if n:
                self._step_acc -= n
                self.set_jd(self.jd + n * self.step_unit)
        elif not self.paused and self.speed != 0:
            self.set_jd(self.jd + dt * self.speed / 86400.0)
        if self._fly:
            fl = self._fly
            s = min(1.0, (now - fl["t0"]) / fl["dur"])
            e = s * s * (3 - 2 * s)
            self.dist = math.exp(math.log(fl["from_dist"]) * (1 - e) + math.log(fl["to_dist"]) * e
                                 + 4.0 * e * (1 - e) * fl.get("arc", 0.0))
            if "dyaw" in fl:
                self.yaw = fl["yaw0"] + fl["dyaw"] * e
                self.pitch = fl["pitch0"] + (fl["pitch1"] - fl["pitch0"]) * e
            if s >= 1.0:
                self._fly = None
        if self._lift:
            self._apply_lift()
        elif self.track_key and self.ground:
            self._track_step()
        if self.script_orbit and not self.ground:
            rate, end = self.script_orbit
            self.yaw += rate * max(0.0, min(now, end) - (now - dt))
            if now >= end:
                self.script_orbit = None
        if self.recording and self._on_frame:
            # 1コマずつ確実に描いて、録画に渡す
            self._on_frame(self.grab_frame())
        elif (not self.paused or self._fly or self._lift or self.script_orbit or self.eflight or getattr(self, "_glide", None) or self._telop_busy() or self._idle_frames < 2 or self._meteor_live
              or getattr(self, "_marker_live", False)
              or getattr(self, "_line_fading", False)):
            QOpenGLWidget.update(self)
            self._idle_frames = 0 if (not self.paused or self._fly or self._lift) else self._idle_frames + 1
        # 時間が止まっていて何も動いていないときは描き直さない（パソコンの負担を減らす）

    LIGHT_KM_S = 299792.458

    def _all_at(self, jd):
        return sbs.add_positions(sats.add_positions(astro.all_positions(jd), jd), jd)

    def _refresh_positions(self):
        self.positions = self._all_at(self.jd)
        if self.light_delay:
            self._apply_light_delay()

    def _apply_light_delay(self):
        """光の遅れ：見ている場所に今とどいている光は、天体を「光が出たとき」の位置で見せる。
        木星なら約35〜50分前の姿（レーマーが木星の衛星の食のずれから気づいたこと）。"""
        geo = self.positions
        eye = geo["earth"]
        if not self.ground and getattr(self, "_eye", None) is not None \
                and np.linalg.norm(self._eye - geo["earth"]) > 0.05:
            eye = self._eye                                   # 宇宙の遠くにいるときは、目の位置から
        sec = astro.AU_KM / self.LIGHT_KM_S
        out = dict(geo)
        parents = {}
        for b in BODIES:
            par = b.parent if b.parent not in ("", "sun") else b.key
            parents.setdefault(par, []).append(b.key)
        for par, keys in parents.items():
            if par in ("sun", "earth") or par not in geo:
                continue
            lt = float(np.linalg.norm(geo[par] - eye)) * sec / 86400.0
            if lt < 1e-6:
                continue
            old = self._all_at(self.jd - lt)
            for k in keys:
                if k in old:
                    out[k] = old[k]
        for b in sbs.SMALL_BODIES:
            if b.key in geo:
                lt = float(np.linalg.norm(geo[b.key] - eye)) * sec / 86400.0
                out[b.key] = sbs.position(b, self.jd - lt)
        if "pluto" in geo:
            lt = float(np.linalg.norm(geo["pluto"] - eye)) * sec / 86400.0
            out["pluto"] = astro.planet_position("pluto", self.jd - lt)
        self.positions = out

    def light_minutes(self, key) -> float:
        """地球から天体まで、光で何分かかるか。"""
        d = float(np.linalg.norm(self._all_at(self.jd)[key] - self._all_at(self.jd)["earth"]))
        return d * astro.AU_KM / self.LIGHT_KM_S / 60.0
        if self._orbit_jd is None or abs(self.jd - self._orbit_jd) > 30:
            self._orbit_dirty = True

    # ---------------------------------------------------------- OpenGL

    def initializeGL(self):
        fmt = self.context().format()
        if (fmt.majorVersion(), fmt.minorVersion()) < (3, 3):
            self.gl_error = (f"このパソコンの OpenGL は {fmt.majorVersion()}.{fmt.minorVersion()} です。"
                             "そらみ窓には OpenGL 3.3 以上が必要です。グラフィックのドライバーを確認してください。")
            return
        try:
            self._init_gl()
        except Exception as exc:  # noqa: BLE001
            self.gl_error = f"3D 描画の準備に失敗しました。\n\n{exc}"

    def _init_gl(self):
        f = self.context().functions()
        f.glClearColor(0.0, 0.0, 0.0, 1.0)

        def prog(vs, fs):
            p = QOpenGLShaderProgram(self)
            if not p.addShaderFromSourceCode(QOpenGLShader.Vertex, vs):
                raise RuntimeError(p.log())
            if not p.addShaderFromSourceCode(QOpenGLShader.Fragment, fs):
                raise RuntimeError(p.log())
            if not p.link():
                raise RuntimeError(p.log())
            return p

        self.p_sphere = prog(shaders.SPHERE_VS, shaders.SPHERE_FS)
        self.p_terrain = prog(shaders.TERRAIN_VS, shaders.TERRAIN_FS)
        self.p_eterrain = prog(shaders.EARTH_TERRAIN_VS, shaders.EARTH_TERRAIN_FS)
        self.p_bldg = prog(shaders.BUILDING_VS, shaders.BUILDING_FS)
        self.p_ring = prog(shaders.RING_VS, shaders.RING_FS)
        self.p_line = prog(shaders.LINE_VS, shaders.LINE_FS)
        self.p_glow = prog(shaders.GLOW_VS, shaders.GLOW_FS)
        self.p_star = prog(shaders.STAR_VS, shaders.STAR_FS)
        self.p_sky = prog(shaders.SKY_VS, shaders.SKY_FS)
        self.m_stars = _Mesh(self.stars.vertex_data(), [(0, 3), (1, 1), (2, 1), (3, 3)], GL_POINTS)
        self.m_conlines = _Mesh(self.stars.line_vertices(), [(0, 3)], GL_LINES)
        self.p_galaxy = prog(shaders.GALAXY_VS, shaders.GALAXY_FS)
        self.p_tone = prog(shaders.TONE_VS, shaders.TONE_FS)
        self.p_dome = prog(shaders.TONE_VS, shaders.DOME_FS)
        self.p_anaglyph = prog(shaders.TONE_VS, shaders.ANAGLYPH_FS)
        self.p_lens = prog(shaders.TONE_VS, shaders.LENS_FS)
        self.p_ringp = prog(shaders.RINGP_VS, shaders.RINGP_FS)
        rng = np.random.default_rng(618)
        n = self.RINGP_N
        self.m_ringp = _Mesh(np.column_stack([rng.random((n, 3)), rng.random((n, 2))]).astype(np.float32),
                             [(0, 3), (1, 2)], GL_POINTS)
        self.p_cloud = prog(shaders.SKY_VS, shaders.CLOUD_FS)
        self.p_aurora = prog(shaders.SKY_VS, shaders.AURORA_FS)
        self.p_corona = prog(shaders.SKY_VS, shaders.CORONA_FS)
        self.p_photo = prog(shaders.PHOTO_VS, shaders.PHOTO_FS)
        self.p_conart = prog(shaders.CONART_VS, shaders.CONART_FS)
        self.m_uvquad = _Mesh(np.array([[0, 0], [1, 0], [0, 1], [1, 1]], np.float32), [(0, 2)], GL_TRIANGLE_STRIP)
        self._conart = None            # [(星座の番号, テクスチャ, O, U, V)]（はじめて描くときに用意する）
        self.p_mwsky = prog(shaders.MWSKY_VS, shaders.MWSKY_FS)
        self.p_land = prog(shaders.SKY_VS, shaders.LAND_FS)
        self._land_tex = None
        self._mw_tex = None
        self.m_quad = _Mesh(np.array([[-1, -1], [1, -1], [-1, 1], [1, 1]], np.float32), [(0, 2)], GL_TRIANGLE_STRIP)
        self.m_full = _Mesh(np.array([[-1, -1], [3, -1], [-1, 3]], np.float32), [(0, 2)], GL_TRIANGLES)
        self._glow_fbo = None
        self.m_galaxies = _Mesh(gx.build(), [(0, 3), (1, 1), (2, 1), (3, 3)], GL_POINTS)
        self.m_craft = {sc.key: _Mesh(crafts.path(sc, until=crafts.ANCHOR_JD + 365.25 * 5),
                                      [(0, 3)], GL_LINE_STRIP) for sc in crafts.SPACECRAFT}
        self.p_qso = prog(shaders.QSO_VS, shaders.QSO_FS)
        self.p_cmb = prog(shaders.CMB_VS, shaders.CMB_FS)
        self.m_qso = None
        self._load_quasars()
        self.p_mp = prog(shaders.MP_VS, shaders.MP_FS)
        self.p_neb = prog(shaders.NEB_VS, shaders.NEB_FS)
        self.m_neb = [_Mesh(neb.vertex_data(n), [(0, 3), (1, 3), (2, 1)], GL_POINTS) for n in neb.NEBULAE]
        self._load_minor()
        self.p_gcat = prog(shaders.GCAT_VS, shaders.GCAT_FS)
        self.m_gcat = _Mesh(self.gcat.vertex_data(),
                            [(0, 2), (1, 3), (2, 3), (3, 3), (4, 1), (5, 3), (6, 1), (7, 1)], GL_TRIANGLES)

        self.m_sphere = _Mesh(_sphere_mesh(), [(0, 3), (1, 2)], GL_TRIANGLES)
        self.m_ring = _Mesh(_ring_mesh(), [(0, 3)], GL_TRIANGLE_STRIP)
        quad = np.array([[-1, -1], [1, -1], [-1, 1], [1, 1]], dtype=np.float32)
        self.m_glow = _Mesh(quad, [(0, 2)], GL_TRIANGLE_STRIP)
        self.m_orbits = {}
        self._orbit_dirty = True

        self.tex = {}
        self._load_textures()
        self.context().aboutToBeDestroyed.connect(self._cleanup_gl)

    def _cleanup_gl(self):
        if self.gl_error or not getattr(self, "tex", None) or self.context() is None:
            return
        self.makeCurrent()
        for t in self.tex.values():
            t.destroy()
        self.tex = {}
        self.doneCurrent()

    def reload_textures(self):
        """画像を読み込み直す（ダウンロード後に呼ぶ）。"""
        if self.context() is None or self.gl_error:
            return
        self.makeCurrent()
        self._load_textures()
        self.doneCurrent()
        self.update()

    def _load_textures(self):
        old = getattr(self, "tex", {})
        for t in old.values():
            t.destroy()
        self.tex = {}
        self.downloaded = {}

        def make(img, repeat=True):
            t = QOpenGLTexture(img.convertToFormat(img.Format.Format_RGBA8888))
            t.setMinificationFilter(QOpenGLTexture.LinearMipMapLinear)
            t.setMagnificationFilter(QOpenGLTexture.Linear)
            t.setWrapMode(QOpenGLTexture.DirectionS,
                          QOpenGLTexture.Repeat if repeat else QOpenGLTexture.ClampToEdge)
            t.setWrapMode(QOpenGLTexture.DirectionT, QOpenGLTexture.ClampToEdge)
            return t

        self._make_tex = make
        for b in BODIES:
            img = textures.load_image(b.texture) if b.texture else None
            if img is None:
                img = textures.load_image(moonpack.filename(b.key))      # 探査機の写真（衛星の写真パック。ケレスなども）
            self.downloaded[b.key] = img is not None
            self.tex[b.key] = make(img if img is not None
                                   else textures.cached(f"body_{b.key}", lambda k=b.key: textures.procedural(k)))
            for kind, fname in b.extra.items():
                img = textures.load_image(fname)
                if img is not None:
                    self.tex[f"{b.key}:{kind}"] = make(img, repeat=(kind != "ring"))
        if "saturn:ring" not in self.tex:
            self.tex["saturn:ring"] = make(textures.procedural_ring(), repeat=False)
        if "uranus:ring" not in self.tex:
            self.tex["uranus:ring"] = make(textures.procedural_ring_uranus(), repeat=False)
        if "neptune:ring" not in self.tex:
            self.tex["neptune:ring"] = make(textures.procedural_ring_neptune(), repeat=False)
        if "cmb" not in self.tex:
            self.tex["cmb"] = make(textures.cached("cmb", cosmos.cmb_texture))

    def _load_quasars(self):
        q = cosmos.load_quasars()
        if q is None:
            return
        data = cosmos.quasar_vertices(*q)
        if self.m_qso is None:
            self.m_qso = _Mesh(data, [(0, 3), (1, 3)], GL_POINTS)
        else:
            self.m_qso.update(data)
        self.qso_count = len(data)

    def _draw_nebulae(self, f, viewproj, h):
        if not self.show_nebulae or self.ground or not self.m_neb:
            return
        # 天の川銀河の外まで離れたら、模式図の天の川銀河にまかせて出さない
        k = 1.0 - _smooth(2e4 * LY_AU, 8e4 * LY_AU, self._sun_far)
        if k <= 0.01:
            return
        focal = h / (2 * math.tan(math.radians(self._fov) / 2))
        p = self.p_neb
        p.bind()
        self._common(p, viewproj)
        p.setUniformValue1f("u_focal", float(focal))
        p.setUniformValue1f("u_px", float(self.devicePixelRatioF()))
        p.setUniformValue1f("u_haze_gain", float(k * 2.2))
        f.glBlendFunc(GL_ONE, GL_ONE)
        for i, (n, m) in enumerate(zip(neb.NEBULAE, self.m_neb)):
            pw = 1.0 - 0.92 * self._photo_w.get(f"n:{i}", 0.0)     # 写真を出すときは模式図を薄く
            p.setUniformValue1f("u_haze_gain", float(k * 2.2 * pw * (0.25 + 0.75 * self._lp_dim())))
            c = n.pos - self._eye
            d = float(np.linalg.norm(c))
            # 星団の星は、近づくほど明るく見える（地球から見たときを基準に）
            star = min(1.0, 0.35 * (n.ly * LY_AU / max(d, 1.0)) ** 1.2) * k * pw
            p.setUniformValue1f("u_star_gain", float(star))
            p.setUniformValue("u_center", QVector3D(*c))
            m.draw(f)
        p.release()

    def _draw_neb_labels(self, painter, viewproj, w, h, placed, fm, focal):
        if not self.show_nebulae or self.ground or self._sun_far > 5e4 * LY_AU:
            return
        if self.orbit_focus == "__planets__":
            return            # 「軌道 惑星」：惑星の動きだけを見せるので、背景の星雲の名前は出さない
        if self._sun_far < 3000.0 and self.dist < 1.0 and not self.is_neb(self.target):
            return            # 惑星や衛星を近くで見ているときは、背景の星雲・星団の名前は出さない
        items = []
        for i, n in enumerate(neb.NEBULAE):
            c = n.pos - self._eye
            d = float(np.linalg.norm(c))
            if d < n.radius_au * 0.8:
                continue                      # 中にいるときは名前を出さない
            pr = self._project(c, viewproj, w, h)
            if not pr or not (0 < pr[0] < w and 0 < pr[1] < h):
                continue
            r_px = n.radius_au / d * focal
            key = f"n:{i}"
            self._screen[key] = (pr[0], pr[1], max(r_px, 8.0))
            # 大きく見えるもの・注目しているもの・解説のある有名なものから
            prio = (key != self.target, -r_px - (40 if n.note else 0))
            items.append((prio, key, n, pr[0], pr[1], r_px))
        items.sort(key=lambda t: t[0])
        shown = 0
        limit = 5 if self.is_neb(self.target) else 18     # 星雲・星団を見ているときは、名前を少なめに
        for _p, key, n, x, y, r_px in items:
            if shown >= limit and key != self.target:
                break
            if r_px < 3 and not n.note and key != self.target and self._sun_far < 50 * LY_AU:
                continue                      # 太陽系の近くからは、有名なものだけ名前を出す
            rect = fm.boundingRect(n.name)
            rect.moveCenter(QPointF(x, y + min(r_px, h * 0.4) * 0.6 + 12).toPoint())
            if any(rect.intersects(r) for r in placed):
                continue
            placed.append(rect)
            col = {"ocl": QColor(170, 200, 255), "gcl": QColor(255, 215, 150), "pn": QColor(130, 230, 210),
                   "snr": QColor(255, 160, 120)}.get(n.type, QColor(255, 150, 170))
            painter.setPen(QPen(QColor(0, 0, 0, 180)))
            painter.drawText(rect.translated(1, 1), Qt.AlignCenter, n.name)
            painter.setPen(QPen(col.lighter(125) if key == self.target else col))
            painter.drawText(rect, Qt.AlignCenter, n.name)
            shown += 1

    def _draw_glow(self, f, viewproj, w, h, rel, radius_au, absmag, color):
        """恒星の光芒（太陽や、よその惑星系の恒星）。"""
        if self._atm_on():
            t = self._atm_transmit(rel)
            color = (color[0] * t[0], color[1] * t[1], color[2] * t[2])
            rel = self._atm_refract(rel)
        clip = viewproj @ np.append(rel, 1.0)
        if clip[3] <= 0:
            return
        ndc = clip[:2] / clip[3]
        pix_per_ndc = h / 2
        core_px = radius_au / clip[3] * (1 / math.tan(math.radians(self._fov) / 2)) * pix_per_ndc
        # 離れると暗い星になる
        m = absmag + 5 * math.log10(max(clip[3], 1e-9) / 206264.806 / 10.0)
        li = -0.4 * (m - self.limit_mag)
        glow_px = max(core_px * 3.0, min(28.0, 2.5 + 2.2 * li))
        if self.ground and self.airless:
            glow_px = max(core_px * 1.6, 4.0)       # 大気なし: まぶしさを小さくして、そばの星も見えるように
        glow_k = min(1.0, 0.3 + 0.35 * li)
        if glow_px <= 1.5:
            return
        f.glBlendFunc(GL_ONE, GL_ONE)
        p = self.p_glow
        p.bind()
        p.setUniformValue("u_center", QVector2D(*ndc))
        p.setUniformValue("u_size", QVector2D(glow_px / (w / 2), glow_px / (h / 2)))
        p.setUniformValue("u_color", QVector3D(color[0] * glow_k, color[1] * glow_k, color[2] * glow_k))
        p.setUniformValue1f("u_core", float(min(core_px / glow_px, 0.9)))
        depth = math.log2(1.0 + LOGC * clip[3]) / math.log2(FAR_AU * LOGC + 1.0)
        p.setUniformValue1f("u_depth", float(depth))
        self.m_glow.draw(f)
        p.release()
        f.glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)

    def _exo_near(self) -> int:
        """いま見ている、よその惑星系の番号（なければ -1）。"""
        if not self.is_exo(self.target) or self.ground:
            return -1
        i = int(self.target[2:])
        if np.linalg.norm(self.exo.pos[i] - self._eye) > max(self.exo.system_size(i) * 400.0, 200.0):
            return -1
        return i

    def _draw_exo_system(self, f, viewproj, w, h):
        i = self._exo_near()
        if i < 0:
            return
        s = self.exo.systems[i]
        rel = self.exo.pos[i] - self._eye
        self._draw_glow(f, viewproj, w, h, rel, self.display_radius(self.target), s["absmag"],
                        exo.temp_color(s["teff"]))
        if not self.show_orbits:
            return
        if i not in self._exo_orbits:
            meshes = []
            for k in range(len(s["planets"])):
                pts = self.exo.orbit_path(i, k)
                meshes.append(None if pts is None else _Mesh(pts, [(0, 3)], GL_LINE_STRIP))
            self._exo_orbits[i] = meshes
        p = self.p_line
        p.bind()
        self._common(p, viewproj)
        p.setUniformValue("u_offset", QVector3D(*rel))
        p.setUniformValue1f("u_scale", 1.0)
        for k, m in enumerate(self._exo_orbits[i]):
            if m is None:
                continue
            pl = s["planets"][k]
            col = (0.35, 0.95, 0.45) if self.exo.in_hz(pl) else exo.TYPES[exo.TYPE_INDEX[pl["type"]]][2]
            p.setUniformValue("u_color", QVector4D(*col, 0.55))
            m.draw(f)
        p.release()

    # ---------------------------------------------------------- 星雲・銀河の写真

    PHOTO_SMALL = 256              # 小さく見えるときの写真の大きさ
    PHOTO_BIG_MAX = 12             # 大きい写真を同時に持っておく数

    def reload_photos(self, gl=True):
        old = getattr(self, "_ph", {})
        if gl and old:
            self.makeCurrent()
            for e in old.values():
                for k in ("small", "big"):
                    if e.get(k):
                        e[k].destroy()
            self.doneCurrent()
        self._ph = {key: {"t": t, "path": p, "small": None, "big": None, "used": 0.0}
                    for key, (t, p) in dsoimages.available().items()}
        self.update()

    def has_photo(self, key) -> bool:
        return key in getattr(self, "_ph", {})

    def _photo_tex(self, e, big):
        k = "big" if big else "small"
        if e[k] is None:
            if self._ph_budget <= 0:
                return e["small"] if big else None
            self._ph_budget -= 1
            img = QImage(str(e["path"]))
            if img.isNull():
                return None
            if not big:
                img = img.scaled(self.PHOTO_SMALL, self.PHOTO_SMALL, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            t = QOpenGLTexture(img.convertToFormat(QImage.Format.Format_RGBA8888))
            t.setMinificationFilter(QOpenGLTexture.LinearMipMapLinear)
            t.setMagnificationFilter(QOpenGLTexture.Linear)
            t.setWrapMode(QOpenGLTexture.ClampToEdge)
            e[k] = t
            if big:                       # 大きい写真は、使っていないものから捨てる
                bigs = sorted((x for x in self._ph.values() if x["big"] is not None), key=lambda x: x["used"])
                for x in bigs[:max(0, len(bigs) - self.PHOTO_BIG_MAX)]:
                    x["big"].destroy()
                    x["big"] = None
        return e[k]

    def _photo_geom(self, e):
        """写真の板の中心（太陽中心 [AU]）と、右（西）・上（北）の向き × 半分の大きさ。"""
        if "geom" not in e:
            t = e["t"]
            if t.key.startswith("n:"):
                pos = neb.NEBULAE[int(t.key[2:])].pos
            else:
                pos = gx.BY_KEY[t.key].center
            if pos is None:
                return None
            ra, dec = math.radians(t.ra), math.radians(t.dec)
            east = astro.equatorial_to_ecliptic(np.array([-math.sin(ra), math.cos(ra), 0.0]))
            north = astro.equatorial_to_ecliptic(np.array([-math.sin(dec) * math.cos(ra),
                                                           -math.sin(dec) * math.sin(ra), math.cos(dec)]))
            half = float(np.linalg.norm(pos)) * math.tan(math.radians(t.fov) / 2)
            e["geom"] = (np.asarray(pos, float), -east * half, north * half, half)
        return e["geom"]

    def _update_photo_weights(self, eye, focal):
        """カメラが地球の側から見ているほど写真を濃く、横や裏から見るときは模式図にする。"""
        self._photo_w = {}
        scope = self.ground and self.scope is not None      # 望遠鏡では、地上からでも星雲・銀河の写真を見せる
        if not self.show_photos or (self.ground and not scope) or not self._ph:
            return
        neb_k = 1.0 - _smooth(2e4 * LY_AU, 8e4 * LY_AU, self._sun_far)
        for key, e in self._ph.items():
            isneb = key.startswith("n:")
            if (isneb and (not self.show_nebulae or neb_k <= 0.01)) or (not isneb and not self.show_galaxies):
                continue
            if not isneb and self._sun_far < 0.5 * LY_AU and not scope:
                continue
            g = self._photo_geom(e)
            if g is None:
                continue
            pos, _a1, _a2, half = g
            c = pos - eye
            d = float(np.linalg.norm(c))
            if d <= 0:
                continue
            align = float(np.dot(c / d, pos / np.linalg.norm(pos)))
            w = _smooth(math.cos(math.radians(35)), math.cos(math.radians(12)), align)
            w *= _smooth(0.12 * half, 0.45 * half, d)          # 近づきすぎたら模式図に
            if isneb:
                w *= neb_k
            if scope:
                # 空が明るいと見えにくい。目で見ると写真ほど色はつかないので、少し控えめに
                w *= SCOPE_PHOTO * getattr(self, "_night", 1.0) * (1.0 if self.airless else self._lp_dim())
            if w > 0.01 and half / d * focal > 1.5:
                self._photo_w[key] = w

    def _draw_photos(self, f, viewproj, eye, focal):
        if not self._photo_w:
            return
        self._ph_budget = 4                      # 1回の描画で読み込む写真の数（引っかからないように）
        p = self.p_photo
        p.bind()
        p.setUniformValue("u_viewproj", _qmat(viewproj))
        p.setUniformValue1i("u_tex", 0)
        p.setUniformValue1f("u_flip", float(PHOTO_FLIP))
        f.glDisable(GL_DEPTH_TEST)
        f.glBlendFunc(GL_ONE, GL_ONE)
        now = time.monotonic()
        for key, w in sorted(self._photo_w.items(), key=lambda kv: kv[1]):
            e = self._ph[key]
            pos, a1, a2, half = self._photo_geom(e)
            c = pos - eye
            d = float(np.linalg.norm(c))
            size_px = half / d * focal
            tex = self._photo_tex(e, size_px > self.PHOTO_SMALL * 0.6)
            if tex is None:
                continue
            e["used"] = now
            s = 1000.0 / d                          # 遠すぎる座標を float で扱えるように縮める
            p.setUniformValue("u_center", QVector3D(*(c * s)))
            p.setUniformValue("u_ax1", QVector3D(*(a1 * s)))
            p.setUniformValue("u_ax2", QVector3D(*(a2 * s)))
            p.setUniformValue1f("u_gain", float(w * PHOTO_GAIN * (0.25 + 0.75 * self._lp_dim())))
            f.glActiveTexture(GL_TEXTURE0)
            tex.bind(0)
            self.m_quad.draw(f)
        p.release()
        if any(e["big"] is None and e["small"] is None for k, e in self._ph.items() if k in self._photo_w):
            QTimer.singleShot(30, self.update)        # まだ読み込んでいない写真があれば、続けて描く

    # ---------------------------------------------------------- 天の川の全天写真

    def reload_moon_textures(self):
        """衛星の写真パックを入れたあと、衛星の表面を写真に差しかえる。"""
        mk = getattr(self, "_make_tex", None)
        if mk is None:
            return
        self.makeCurrent()
        for b in BODIES:
            if b.texture and textures.load_image(b.texture) is not None:
                continue                        # 惑星の画像があるものは、そのまま
            img = textures.load_image(moonpack.filename(b.key))
            if img is None:
                continue
            old = self.tex.get(b.key)
            self.tex[b.key] = mk(img)
            self.downloaded[b.key] = True
            if old is not None:
                old.destroy()
        self.doneCurrent()
        self.update()

    def reload_mwphoto(self):
        if self._mw_tex:
            self.makeCurrent()
            self._mw_tex.destroy()
            self.doneCurrent()
        self._mw_tex = None
        self.update()

    def has_mwphoto(self) -> bool:
        return skyphoto.path().is_file()

    def _mw_weight(self, sun_far) -> float:
        """太陽系の近くほど濃く。数千光年離れると空の見え方が変わるので消す。"""
        if not self.show_mwphoto or not self.has_mwphoto():
            return 0.0
        w = 1.0 - _smooth(200 * LY_AU, 4000 * LY_AU, sun_far)
        if self.ground:
            w *= self._night * self._lp_dim()
            if self.scope is not None:
                w *= _smooth(1.5, 6.0, self.scope_view().field)   # 望遠鏡の狭い視野では、天の川は広がった光に見えない
            else:
                # 写真は粗い（1画素 約0.1度）ので、視野をせまくすると茶色いもやもやに見える。せまいほど薄く
                w *= _smooth(6.0, 25.0, self.g_fov)
        return w

    def _lp_on(self) -> bool:
        return self.ground and not self.airless

    def _bort(self) -> int:
        """光害の強さ（地球以外の天体には街明かりがない）。0 は自動（その場所のまわりの街明かりから）。"""
        if self.ground_body != "earth":
            return 1
        if self.bortle == 0:
            return self.auto_bortle(self.lat, self.lon, self.eye_height_km() if self.ground else 0.0)
        return self.bortle

    _night_lum = None

    @classmethod
    def _night_map(cls):
        """夜の地球の写真（街明かり）を、明るさの配列にして持っておく。なければ False。"""
        if cls._night_lum is None:
            cls._night_lum = False
            path = textures.downloaded_path("2k_earth_nightmap.jpg")
            if path is not None:
                try:
                    from PIL import Image
                    a = np.asarray(Image.open(path).convert("L"), dtype=np.float32) / 255.0
                    cls._night_lum = a
                except Exception:  # noqa: BLE001
                    cls._night_lum = False
        return cls._night_lum

    @functools.lru_cache(maxsize=256)
    def _auto_bortle_cached(self, lat_r, lon_r, high):
        a = self._night_map()
        if a is False:
            return 3
        hgt, wid = a.shape
        x0 = (lon_r + 180.0) / 360.0 * wid
        y0 = (90.0 - lat_r) / 180.0 * hgt
        # まわり約80km（街の光は遠くまで空を明るくする）を、近いほど重く
        tot = wsum = 0.0
        for dy in range(-4, 5):
            for dx in range(-4, 5):
                w = math.exp(-(dx * dx + dy * dy) / 4.5)
                yy = min(hgt - 1, max(0, int(y0) + dy))
                xx = int(x0 + dx) % wid
                tot += w * float(a[yy, xx])
                wsum += w
        L = tot / wsum
        b = 1 + sum(L > t for t in (0.012, 0.03, 0.06, 0.10, 0.16, 0.24, 0.34, 0.46))
        return max(1, b - high)

    def auto_bortle(self, lat, lon, eye_km=0.0) -> int:
        """その場所の光害の強さ（ボートル 1〜9）を、夜の地球の写真の明るさから見積もる。高い山の上は少し暗くする。"""
        high = 2 if eye_km > 2.5 else (1 if eye_km > 1.2 else 0)
        return self._auto_bortle_cached(round(lat, 1), round(lon, 1), high)

    def _lp_dim(self) -> float:
        """光害で、天の川・星雲・銀河がどれくらい見えるか（0〜1）。"""
        return MW_VIS[self._bort()] if self._lp_on() else 1.0

    def _draw_mwsky(self, f, viewproj, w):
        if w <= 0.005:
            return
        if self._mw_tex is None:
            img = QImage(str(skyphoto.path()))
            if img.isNull():
                self._mw_tex = False
                return
            t = QOpenGLTexture(img.convertToFormat(QImage.Format.Format_RGBA8888))
            t.setMinificationFilter(QOpenGLTexture.LinearMipMapLinear)
            t.setMagnificationFilter(QOpenGLTexture.Linear)
            t.setWrapMode(QOpenGLTexture.DirectionS, QOpenGLTexture.Repeat)
            t.setWrapMode(QOpenGLTexture.DirectionT, QOpenGLTexture.ClampToEdge)
            self._mw_tex = t
        if not self._mw_tex:
            return
        p = self.p_mwsky
        p.bind()
        inv = np.linalg.inv(viewproj)
        p.setUniformValue("u_inv", _qmat(inv))
        p.setUniformValue("u_ecl2eq", QMatrix3x3([float(x) for x in ECL2EQ.reshape(-1)]))
        p.setUniformValue1i("u_tex", 0)
        p.setUniformValue1f("u_gain", float(w * MW_GAINS[self.mw_level]))
        f.glActiveTexture(GL_TEXTURE0)
        self._mw_tex.bind(0)
        f.glDisable(GL_DEPTH_TEST)
        self.m_full.draw(f)
        p.release()

    # ---------------------------------------------------------- 星の位置の時代（固有運動）

    def set_star_epoch(self, years: float):
        """星の位置だけを、今から years 年後にする（惑星や時計は変えない）。"""
        years = float(years)
        if years == self.stars.epoch:
            return
        self.stars.set_epoch(years)
        self.makeCurrent()
        self.m_stars.update(self.stars.vertex_data())
        self.m_conlines.update(self.stars.line_vertices())
        self._con_sel_i = -2                      # 選んだ星座の線も作り直す
        # 明るい星の動いた跡（今の位置 → その時代の位置）
        n = int(np.searchsorted(self.stars._mag0, 4.0))
        if years != 0.0 and n > 0:
            a = self.stars._pos0[:n] / np.maximum(self.stars._dist0[:n], 1e-9)[:, None]
            b = self.stars.dir[:n]
            # 大きく動く星もあるので、空の上の弧（大円）として細かく区切って描く
            k = 12
            t = np.linspace(0.0, 1.0, k + 1)[None, :, None]
            pts = a[:, None, :] * (1 - t) + b[:, None, :] * t
            pts /= np.maximum(np.linalg.norm(pts, axis=2, keepdims=True), 1e-9)
            segs = np.stack([pts[:, :-1], pts[:, 1:]], axis=2).reshape(-1, 3).astype(np.float32)
            if self.m_trails is None:
                self.m_trails = _Mesh(segs, [(0, 3)], GL_LINES)
            else:
                self.m_trails.update(segs)
        self.doneCurrent()
        self.update()

    # ---------------------------------------------------------- 地上の風景

    def set_landscape(self, ls):
        self.landscape = ls
        self._land_dirty = True
        self.update()

    def _draw_landscape(self, f, w, h):
        ls = self.landscape
        if ls is None:
            return
        if self._land_dirty:
            if self._land_tex:
                for t in self._land_tex:
                    if t:
                        t.destroy()
            def tex(arr, fmt):
                img = QImage(np.ascontiguousarray(arr).data, arr.shape[1], arr.shape[0], arr.strides[0], fmt).copy()
                t = QOpenGLTexture(img)
                t.setMinificationFilter(QOpenGLTexture.LinearMipMapLinear)
                t.setMagnificationFilter(QOpenGLTexture.Linear)
                t.setWrapMode(QOpenGLTexture.DirectionS, QOpenGLTexture.Repeat)
                t.setWrapMode(QOpenGLTexture.DirectionT, QOpenGLTexture.ClampToEdge)
                return t
            self._land_tex = (tex(ls.rgba, QImage.Format.Format_RGBA8888),
                              tex(ls.emit, QImage.Format.Format_RGB888) if ls.emit is not None else None)
            self._land_dirty = False
        right, up, fwd = self._basis
        zen, north, east = self._gframe
        p = self.p_land
        p.bind()
        p.setUniformValue("u_fwd", QVector3D(*fwd))
        p.setUniformValue("u_right", QVector3D(*right))
        p.setUniformValue("u_up", QVector3D(*up))
        t = math.tan(math.radians(self._fov) / 2)
        p.setUniformValue1f("u_tx", float(t * w / h))
        p.setUniformValue1f("u_ty", float(t))
        p.setUniformValue("u_zen", QVector3D(*zen))
        p.setUniformValue("u_north", QVector3D(*north))
        p.setUniformValue("u_east", QVector3D(*east))
        # 太陽の高さで明るさと色を変える（夜は月明かりほどに暗く、朝夕は赤み）
        sa = self._sun_alt
        day = _smooth(-8.0, 6.0, sa) * (0.15 + 0.85 * self._sunlight_sky)
        warm = 1.0 - _smooth(0.0, 15.0, sa)
        light = np.array([1.0, 1.0 - 0.25 * warm, 1.0 - 0.5 * warm]) * (0.03 + 0.97 * day)
        light += np.array([0.10, 0.07, 0.04]) * SKY_GLOW[self._bort()] * (1 - day)   # 街明かりでうっすら照らされる
        p.setUniformValue("u_light", QVector3D(*light))
        p.setUniformValue1f("u_night", float(1.0 - _smooth(-6.0, 2.0, sa)))
        p.setUniformValue1i("u_tex", 0)
        p.setUniformValue1i("u_emit", 1)
        f.glActiveTexture(GL_TEXTURE0)
        self._land_tex[0].bind(0)
        if self._land_tex[1] is not None:
            self._land_tex[1].bind(1)
        p.setUniformValue1i("u_has_emit", int(self._land_tex[1] is not None))
        f.glEnable(GL_BLEND)
        f.glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
        self.m_glow.draw(f)
        f.glDisable(GL_BLEND)
        f.glActiveTexture(GL_TEXTURE0)
        p.release()

    def reload_exo(self):
        self.exo = exo.load()
        self._exo_orbits = {}
        self.update()

    def pick_exo(self, x, y, radius=9.0) -> int:
        if self.exo is None or not self.show_exo or self.ground or not len(self.exo):
            return -1
        pr = self._exo_screen
        if pr is None:
            return -1
        idx, sx, sy = pr
        d2 = (sx - x) ** 2 + (sy - y) ** 2
        j = int(np.argmin(d2)) if len(d2) else -1
        return int(idx[j]) if j >= 0 and d2[j] < radius * radius else -1

    def _draw_exo_markers(self, painter, viewproj, w, h, placed, fm):
        """系外惑星を持つ恒星の印（緑の丸）と、近い恒星の名前。"""
        self._exo_screen = None
        if self.exo is None or not self.show_exo or self.ground or not len(self.exo):
            return
        if self._sun_far < 3000.0 and not self.is_exo(self.target):
            return            # 太陽系の中を見ているときは、惑星や衛星のじゃまになるので出さない
        rel = self.exo.pos - self._eye
        sx, sy, _, ok = self._to_screen(rel, viewproj, w, h)
        ok &= (sx > -10) & (sx < w + 10) & (sy > -10) & (sy < h + 10)
        dist = np.linalg.norm(rel, axis=1)
        # 太陽系の中から見るときは、空いっぱいに散らばるので、近い恒星（約300光年まで）にしぼる
        sun_far = self._sun_far
        limit = max(300 * exo.LY_AU, sun_far * 3.0)
        ok &= dist < limit
        cur = self._exo_near()
        if cur >= 0:
            ok[cur] = False          # 見ている惑星系そのものには印をつけない
        idx = np.nonzero(ok)[0]
        if len(idx) > 2500:
            idx = idx[np.argsort(dist[idx])[:2500]]
        self._exo_screen = (idx, sx[idx], sy[idx])
        order = idx[np.argsort(dist[idx])]
        # 近い600個は丸、それより遠いものは点でまとめて描く（たくさんの丸を1つずつ描くと重いので）
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(QColor(90, 230, 130, 150), 1.0))
        for j in order[:600]:
            painter.drawEllipse(QPointF(sx[j], sy[j]), 3.5, 3.5)
        if len(order) > 600:
            pen = QPen(QColor(90, 230, 130, 120), 3.0)
            pen.setCapStyle(Qt.RoundCap)
            painter.setPen(pen)
            painter.drawPoints(QPolygonF([QPointF(sx[j], sy[j]) for j in order[600:]]))
        # 名前：近いものから（ほかの名前と重ならないものだけ）
        painter.setPen(QColor(120, 235, 150, 210))
        shown = 0
        max_labels = 0 if cur >= 0 else 12      # よその惑星系の中にいるときは、ほかの恒星の名前は出さない
        for j in order[:80]:
            if shown >= max_labels:
                break
            name = self.exo.name(int(j))
            rect = fm.boundingRect(name).translated(int(sx[j] + 6), int(sy[j] + 4))
            if any(rect.intersects(r) for r in placed):
                continue
            placed.append(rect)
            painter.drawText(QPointF(sx[j] + 6, sy[j] + 4), name)
            shown += 1

    def _draw_exo_planets(self, painter, viewproj, w, h, placed, fm):
        """見ている惑星系の、惑星の点と名前。"""
        i = self._exo_near()
        if i < 0:
            return
        s = self.exo.systems[i]
        host = self.exo.pos[i] - self._eye
        pr = self._project(host, viewproj, w, h)
        if pr:
            painter.setPen(QColor(255, 240, 200))
            painter.drawText(QPointF(pr[0] + 10, pr[1] - 8), s["host"])
        for pl, off in zip(s["planets"], self.exo.planet_offsets(i, self.jd)):
            if off is None:
                continue
            q = self._project(host + off, viewproj, w, h)
            if not q or not (0 < q[0] < w and 0 < q[1] < h):
                continue
            col = exo.TYPES[exo.TYPE_INDEX[pl["type"]]][2]
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor.fromRgbF(*col))
            painter.drawEllipse(QPointF(q[0], q[1]), 3.5, 3.5)
            label = pl["letter"] or pl["name"]
            painter.setPen(QColor(120, 235, 150) if self.exo.in_hz(pl) else QColor.fromRgbF(*col))
            painter.drawText(QPointF(q[0] + 6, q[1] + 4), label)

    def _load_minor(self):
        if self.mp is None:
            return
        data = self.mp.vertex_data()
        layout = [(0, 3), (1, 3), (2, 4), (3, 3), (4, 1)]
        if self.m_mp is None:
            self.m_mp = _Mesh(data, layout, GL_POINTS)
        else:
            self.m_mp.update(data)
        self._mp_orbit_i = -1

    def reload_minor(self):
        """小惑星のデータを読み込み直す（ダウンロードが終わったら呼ぶ）。"""
        self.mp = mpl.load()
        if self.context() is None or self.gl_error:
            return
        self.makeCurrent()
        self._load_minor()
        self.doneCurrent()
        self.update()

    def _draw_minor(self, f, viewproj, sun_rel, sun_far):
        """たくさんの小惑星・彗星の点と、選んだ小惑星の軌道。"""
        if self.ground or self.m_mp is None or not self.show_minor:
            return
        k = 1.0 - _smooth(400.0, 5000.0, sun_far)
        if k <= 0.01:
            return
        p = self.p_mp
        p.bind()
        self._common(p, viewproj)
        p.setUniformValue1f("u_dt", float(self.jd - mpl.REF_JD))
        p.setUniformValue("u_sun", QVector3D(*sun_rel))
        # 引いて見るほど点が重なって白くなりすぎるので、1つ1つを暗くする
        h = max(1, getattr(self, "_rh", self.height()))
        focal = h / (2 * math.tan(math.radians(self._fov) / 2))
        d = max(min(sun_far, self.dist), 3.0)
        p.setUniformValue1f("u_gain", float(k * 0.083 * (12.0 / d) ** (0.8 if d < 12.0 else 1.5) * (focal / 1000.0) ** 2))
        p.setUniformValue1f("u_far_gain", float(k * 0.06 * _smooth(25.0, 120.0, d) * (focal / 1000.0) ** 2))
        p.setUniformValue1f("u_px", float(self.devicePixelRatioF()))
        f.glBlendFunc(GL_ONE, GL_ONE)
        self.m_mp.draw(f)
        f.glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
        p.release()
        if self.is_minor(self.target):
            i = int(self.target[3:])
            if i != self._mp_orbit_i:
                pts = self.mp.orbit_path(i)
                if self.m_mp_orbit is None:
                    self.m_mp_orbit = _Mesh(pts, [(0, 3)], GL_LINE_STRIP)
                else:
                    self.m_mp_orbit.update(pts)
                self._mp_orbit_i = i
            p = self.p_line
            p.bind()
            self._common(p, viewproj)
            p.setUniformValue("u_offset", QVector3D(*sun_rel))
            p.setUniformValue1f("u_scale", 1.0)
            col = mpl.KINDS[int(self.mp.kind[i])][2]
            p.setUniformValue("u_color", QVector4D(*col, 0.8))
            self.m_mp_orbit.draw(f)
            p.release()

    def pick_minor(self, x, y, radius=7.0) -> int:
        """画面上の位置に近い小惑星の番号（なければ -1）。"""
        if self.mp is None or not self.show_minor or self.ground or self._sun_far > 5000.0:
            return -1
        pos = self.mp.positions(self.jd) - self._eye
        w, h = max(1, self.width()), max(1, self.height())
        sx, sy, _, ok = self._to_screen(pos, self._viewproj, w, h)
        d2 = np.where(ok, (sx - x) ** 2 + (sy - y) ** 2, 1e18)
        # 近いものの中から、明るい（大きい）ものを優先する
        near = np.nonzero(d2 < radius * radius)[0]
        if len(near) == 0:
            return -1
        hh = np.where(self.mp.h[near] > 50, 14.0, self.mp.h[near])
        score = d2[near] / (radius * radius) * 3.0 + hh
        return int(near[np.argmin(score)])

    def reload_quasars(self):
        """ダウンロードが終わったら呼ぶ。"""
        if self.context() is None or self.gl_error:
            return
        self.makeCurrent()
        self._load_quasars()
        self.doneCurrent()
        self.update()

    def _orbit_band(self, key, scale, offset, h):
        """軌道線を描く倍率。「軌道 惑星」のときは惑星の通り道を太く見せるため、
        画面で約1画素ずつ内側と外側にずらして3本重ねる（線の太さを変えられない環境でも効く）。"""
        if self.orbit_focus != "__planets__" or key not in PLANET_ORBIT_A:
            return (scale,)
        dist = float(np.linalg.norm(offset))            # 太陽までの距離 [AU]
        if dist <= 0:
            return (scale,)
        px_per_au = h / (2.0 * dist * math.tan(math.radians(self._fov) / 2.0))
        d = 0.7 / max(1e-6, PLANET_ORBIT_A[key] * px_per_au)
        d = min(d, 0.02)
        return (scale * (1 - d), scale, scale * (1 + d))

    def _rebuild_orbits(self):
        for key in ("mercury", "venus", "earth", "mars", "jupiter", "saturn", "uranus", "neptune", "pluto"):
            b = BY_KEY[key]
            pts = astro.orbit_path(b.orbit, self.jd, 2048)
            if key in self.m_orbits:
                self.m_orbits[key].update(pts)
            else:
                self.m_orbits[key] = _Mesh(pts, [(0, 3)], GL_LINE_STRIP)
        self._rebuild_moon_orbit()
        for sb in sbs.SMALL_BODIES:
            if sb.key not in self.m_orbits:
                self.m_orbits[sb.key] = _Mesh(sbs.orbit_path(sb), [(0, 3)], GL_LINE_STRIP)
        if not hasattr(self, "_sat_orbit_jd"):
            self._rebuild_sat_orbits()
        self._orbit_jd = self.jd
        self._orbit_dirty = False

    def _rebuild_sat_orbits(self):
        """衛星の軌道線。計算に時間がかかるので、必要なときだけ作り直す。"""
        for key, pts in sats.orbit_paths(self.jd, 120).items():
            if key in self.m_orbits:
                self.m_orbits[key].update(pts)
            else:
                self.m_orbits[key] = _Mesh(pts, [(0, 3)], GL_LINE_STRIP)
        self._sat_orbit_jd = self.jd
        self._sat_orbit_at = time.monotonic()

    def _rebuild_moon_orbit(self):
        """月の軌道（地球中心、約27.3日で1周）。摂動で形が変わるので時々作り直す。"""
        n = 720
        pts = np.array([astro.moon_geocentric(self.jd + 27.321661 * (k / n - 0.5)) for k in range(n + 1)])
        self._moon_orbit_pts = pts
        if "moon" in self.m_orbits:
            self.m_orbits["moon"].update(pts)
        else:
            self.m_orbits["moon"] = _Mesh(pts, [(0, 3)], GL_LINE_STRIP)
        self._moon_orbit_jd = self.jd
        self._moon_orbit_at = time.monotonic()

    def _draw_far_universe(self, f, viewproj, eye, sun_rel, sun_far):
        """宇宙マイクロ波背景放射の球と、クエーサー。"""
        gly = cosmos.GLY_AU
        if self.show_cmb:
            k = _smooth(3 * gly, 25 * gly, sun_far)
            if k > 0.01:
                p = self.p_cmb
                p.bind()
                p.setUniformValue("u_viewproj", _qmat(viewproj))
                model = np.eye(4)
                model[:3, :3] *= cosmos.CMB_AU
                model[:3, 3] = sun_rel
                p.setUniformValue("u_model", _qmat(model))
                # 球の内側にいるときは背景として淡く、外から見るときははっきり
                inside = sun_far < cosmos.CMB_AU
                p.setUniformValue1f("u_alpha", float(k * (0.22 if inside else 0.45)))
                p.setUniformValue1i("u_tex", 0)
                self.tex["cmb"].bind(0)
                self.m_sphere.draw(f)
                p.release()
        if self.show_quasars and self.m_qso is not None:
            k = _smooth(0.05 * gly, 1.0 * gly, sun_far)
            if k > 0.01:
                p = self.p_qso
                p.bind()
                p.setUniformValue("u_viewproj", _qmat(viewproj))
                p.setUniformValue("u_eye", QVector3D(*eye))
                # 遠くから見ると点が重なって真っ白になるので、離れるほど一つ一つを暗くする
                crowd = min(1.0, 8 * gly / max(sun_far, 1.0))
                p.setUniformValue1f("u_gain", float(0.55 * k * crowd))
                p.setUniformValue1f("u_px", float(self.devicePixelRatioF()))
                self.m_qso.draw(f)
                p.release()

    def _glow_begin(self, f, w, h) -> bool:
        """星雲・銀河を描く浮動小数点の画面を用意する。使えないパソコンでは False（そのまま描く）。"""
        if self._glow_fbo is False:
            return False
        dpr = self.devicePixelRatioF()
        size = QSize(int(w * dpr), int(h * dpr))
        if self._glow_fbo is None or self._glow_fbo.size() != size:
            fmt = QOpenGLFramebufferObjectFormat()
            fmt.setAttachment(QOpenGLFramebufferObject.NoAttachment)
            fmt.setInternalTextureFormat(GL_RGBA16F)
            fbo = QOpenGLFramebufferObject(size, fmt)
            if not fbo.isValid():
                self._glow_fbo = False
                f.glBindFramebuffer(GL_FRAMEBUFFER, self._target_fb)
                return False
            self._glow_fbo = fbo
        self._glow_fbo.bind()
        f.glViewport(0, 0, size.width(), size.height())
        if self._scissor:
            f.glDisable(GL_SCISSOR_TEST)
        f.glDisable(GL_DEPTH_TEST)
        f.glClearColor(0.0, 0.0, 0.0, 0.0)
        f.glClear(GL_COLOR_BUFFER_BIT)
        f.glClearColor(0.0, 0.0, 0.0, 1.0)
        return True

    def _glow_end(self, f):
        f.glBindFramebuffer(GL_FRAMEBUFFER, self._target_fb)
        f.glViewport(*self._vp)
        if self._scissor:
            f.glEnable(GL_SCISSOR_TEST)
        f.glDisable(GL_DEPTH_TEST)
        p = self.p_tone
        p.bind()
        f.glActiveTexture(GL_TEXTURE0)
        f.glBindTexture(GL_TEXTURE_2D, self._glow_fbo.texture())
        p.setUniformValue1i("u_tex", 0)
        p.setUniformValue1f("u_exp", float(GLOW_EXPOSURE))
        self.m_full.draw(f)
        p.release()
        f.glEnable(GL_DEPTH_TEST)

    def _draw_galaxies(self, f, viewproj, eye, focal, h):
        p = self.p_galaxy
        p.bind()
        p.setUniformValue("u_viewproj", _qmat(viewproj))
        p.setUniformValue1f("u_kpc", float(gx.KPC_AU))
        p.setUniformValue1f("u_focal", float(focal))
        p.setUniformValue1f("u_px", float(self.devicePixelRatioF()))
        for g in gx.GALAXIES:
            c = g.center - eye
            d = float(np.linalg.norm(c))
            fade = 1.0
            if g.kind == "milkyway":
                # 太陽系のすぐ近くでは天の川銀河の模式図は出さない（本物の星を見せる）
                fade = _smooth(3 * LY_AU, 300 * LY_AU, self._sun_far)
                # 銀河の中（太陽の近く）から見る帯は、模式図の粒が目立つので控えめに
                fade *= 0.35 + 0.65 * _smooth(3000 * LY_AU, 30000 * LY_AU, self._sun_far)
            elif self._sun_far < 0.5 * LY_AU:
                continue          # 太陽系の中からは、よその銀河の模式図は小さすぎて見えないので描かない
            if fade <= 0.01:
                continue
            # 列ベクトルが銀河の軸。kpc の局所座標を AU に直す行列
            m3 = QMatrix3x3([float(v) for v in (g.rot * gx.KPC_AU).reshape(-1)])
            p.setUniformValue("u_rot", m3)
            p.setUniformValue("u_center", QVector3D(*c))
            # 画面上で小さい銀河は、点が重なりにくく暗く見えるので明るくする（見やすさのため）
            r_px = g.radius_kpc * gx.KPC_AU / max(d, 1.0) * focal
            boost = min(8.0, max(1.0, (60.0 / max(r_px, 1e-3)) ** 1.2))
            p.setUniformValue1f("u_boost", float(boost))
            p.setUniformValue1f("u_floor", float(4.0 / g.n * (1.0 - _smooth(2.0, 10.0, r_px))))
            p.setUniformValue1f("u_k", float(g.k))
            fade *= 1.0 - 0.92 * self._photo_w.get(g.key, 0.0)
            if g.kind == "milkyway":
                fade *= 1.0 - 0.9 * self._mw_w
            p.setUniformValue1f("u_fade", float(fade))
            # 天の川銀河の中にいるときは、すぐ近くの粒（大きくぼやける）を出さず、遠くの帯だけを見せる
            p.setUniformValue1f("u_near", 2.5 if g.kind == "milkyway" else 0.0)
            self.m_galaxies.draw(f, g.n, g.first)
        p.release()

    def _ground_dir(self, az, alt):
        zen, north, east = self._gframe if hasattr(self, "_gframe") else \
            self._obs_frame()[1:]
        return (math.cos(alt) * (math.cos(az) * north + math.sin(az) * east) + math.sin(alt) * zen)

    def _draw_sky(self, f, mode, w, h):
        right, up, fwd = self._basis
        p = self.p_sky
        p.bind()
        p.setUniformValue("u_fwd", QVector3D(*fwd))
        p.setUniformValue("u_right", QVector3D(*right))
        p.setUniformValue("u_up", QVector3D(*up))
        t = math.tan(math.radians(self._fov) / 2)
        p.setUniformValue1f("u_tx", float(t * w / h))
        p.setUniformValue1f("u_ty", float(t))
        zen = self._gframe[0]
        sun = self.positions["sun"] - self._eye
        p.setUniformValue("u_zen", QVector3D(*zen))
        p.setUniformValue("u_sun", QVector3D(*(sun / np.linalg.norm(sun))))
        p.setUniformValue1f("u_sunalt", float(self._sun_alt))
        p.setUniformValue1f("u_sunlight", float(self._sunlight_sky))
        p.setUniformValue1f("u_lp", float(SKY_GLOW[self._bort()]))
        p.setUniformValue1i("u_mode", mode)
        p.setUniformValue1f("u_air", float(self._air_eff))
        p.setUniformValue1i("u_planet", self._sky_planet())
        dip = 0.0
        if self._et_active():
            hk = self.eye_height_km()
            dip = -math.sin(math.acos(astro.EARTH_RADIUS_KM / (astro.EARTH_RADIUS_KM + max(hk, 0.0))))
        p.setUniformValue1f("u_dip", float(dip))
        self._dip_sin = float(dip)
        L = float(getattr(self, "_sun_vis", 1.0))
        ecl = (1.0 - _smooth(0.0, 0.02, L)) * _smooth(-4.0, 2.0, self._sun_alt) if self.ground_body == "earth" else 0.0
        p.setUniformValue1f("u_ecl", float(ecl))
        self.m_glow.draw(f)
        p.release()

    # ---- 雲とオーロラ

    MAG_POLE = (80.8, -72.6)        # 地磁気の北極（2025年ごろ）

    def _skyray_uniforms(self, p, w=None, h=None):
        right, up, fwd = self._basis
        p.setUniformValue("u_fwd", QVector3D(*fwd))
        p.setUniformValue("u_right", QVector3D(*right))
        p.setUniformValue("u_up", QVector3D(*up))
        t = math.tan(math.radians(self._fov) / 2)
        vw = self._vp[2] / max(1, self._vp[3])
        p.setUniformValue1f("u_tx", float(t * vw))
        p.setUniformValue1f("u_ty", float(t))
        zen, north, east = self._gframe
        p.setUniformValue("u_zen", QVector3D(*zen))
        p.setUniformValue("u_north", QVector3D(*north))
        p.setUniformValue("u_east", QVector3D(*east))
        hk = self.eye_height_km() if self._et_active() else 0.0
        p.setUniformValue1f("u_eyekm", float(hk))
        p.setUniformValue("u_origin", QVector2D(float(self.lon * 111.32 * math.cos(math.radians(self.lat))),
                                                float(self.lat * 110.57)))
        p.setUniformValue1f("u_lat", float(self.lat))
        p.setUniformValue1f("u_time", float(((self.jd - 2461000.0) * 24.0) % 2000.0))

    def _set_moon_shadow(self, p, rel):
        """月の影（日食）を地形や雲に落とすための値。拡大表示のときは使わない。"""
        on = self.magnify <= 1.0001 and self.ground_body == "earth"
        p.setUniformValue("u_occ", QVector4D(*[float(x) for x in rel["moon"]],
                                             float(self.display_radius("moon")) if on else 0.0))
        p.setUniformValue("u_sunpos", QVector3D(*[float(x) for x in rel["sun"]]))
        p.setUniformValue1f("u_sun_r", float(self.display_radius("sun")))

    def _draw_clouds(self, f, rel):
        if self.clouds <= 0.0 or self.ground_body != "earth":
            return
        p = self.p_cloud
        p.bind()
        self._skyray_uniforms(p)
        zen, north, east = self._gframe
        sd = rel["sun"] / np.linalg.norm(rel["sun"])
        p.setUniformValue("u_sunloc", QVector3D(float(sd @ east), float(sd @ north), float(sd @ zen)))
        p.setUniformValue1f("u_sunvis", float(getattr(self, "_sun_vis", 1.0)))
        md = rel["moon"] / np.linalg.norm(rel["moon"])
        p.setUniformValue1f("u_moon", float(0.8 if md @ zen > 0 else 0.15))
        p.setUniformValue1f("u_city", float((self._bort() - 1) / 8.0))
        p.setUniformValue1f("u_cover", float(self.clouds))
        p.setUniformValue1f("u_km", float(1.0 / astro.AU_KM))
        self._set_moon_shadow(p, rel)
        p.setUniformValue1f("u_cloudkm", float(self.cloud_km))
        f.glDisable(GL_DEPTH_TEST)
        f.glEnable(GL_BLEND)
        f.glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
        self.m_glow.draw(f)
        p.release()

    def eclipse_state(self):
        """地上で見ている日食の深さ：(太陽が見えている割合, コロナの見え方, ダイヤモンドリングの明るさ)。"""
        L = float(getattr(self, "_sun_vis", 1.0))
        if not (self.ground and self.ground_body == "earth") or L >= 0.02:
            return L, 0.0, 0.0
        total = 1.0 - _smooth(0.0003, 0.012, L)
        ring = _smooth(0.0, 0.0006, L) * (1.0 - _smooth(0.0025, 0.008, L))
        return L, total, ring

    def _green_flash(self, rel):
        """グリーンフラッシュ：沈む太陽のいちばん上が一瞬緑に光る（色ごとに大気での曲がり方がちがうため）。
        (明るさ, 上の縁の向き, 水平の向き) か None。"""
        if not (self.ground and self.ground_body == "earth" and not self.airless and self.show_atmosphere):
            return None
        zen = self._gframe[0]
        u = self._atm_refract(rel["sun"])
        u = u / float(np.linalg.norm(u))
        alt = math.degrees(math.asin(max(-1.0, min(1.0, float(np.dot(u, zen))))))   # 見かけの高さ（屈折込み）
        # 見えている水平線の高さ：高いところからは少し下がる（眼高差）。山や島があればその稜線
        hz = math.degrees(math.asin(max(-1.0, min(0.0, getattr(self, "_dip_sin", 0.0)))))
        sun_az = math.degrees(math.atan2(float(np.dot(u, self._gframe[2])), float(np.dot(u, self._gframe[1])))) % 360.0
        th = self.terrain_horizon(sun_az)
        if th is not None:
            hz = max(hz, th)
        da = alt - hz                                # 水平線から測った太陽の中心の高さ
        if not (-0.42 < da < 0.12) or self._fov > 20.0:
            return None                              # 拡大しないと見えない（ほんの小さな縁）
        k = math.exp(-((da + 0.2) / 0.1) ** 2)       # 上の縁が水平線にかかるころがいちばん
        rs = math.asin(min(1.0, self.display_radius("sun") / float(np.linalg.norm(rel["sun"]))))
        top = u + zen * rs * 0.82                    # 屈折で太陽は上下につぶれて見えるので、少し内側
        top /= np.linalg.norm(top)
        hv = np.cross(zen, top)
        hv /= max(float(np.linalg.norm(hv)), 1e-12)
        return k, top, hv

    def _draw_corona(self, f, rel):
        L, total, ring = self.eclipse_state()
        gf = self._green_flash(rel)
        self._gf_k = gf[0] if gf else 0.0
        if total <= 0.0 and ring <= 0.0 and gf is None:
            return
        sd, md = rel["sun"], rel["moon"]
        ls, lm = float(np.linalg.norm(sd)), float(np.linalg.norm(md))
        if self._sun_alt < (-2.5 if gf is not None else -1.0):
            return
        p = self.p_corona
        p.bind()
        right, up, fwd = self._basis
        p.setUniformValue("u_fwd", QVector3D(*fwd))
        p.setUniformValue("u_right", QVector3D(*right))
        p.setUniformValue("u_up", QVector3D(*up))
        t = math.tan(math.radians(self._fov) / 2)
        p.setUniformValue1f("u_tx", float(t * self._vp[2] / max(1, self._vp[3])))
        p.setUniformValue1f("u_ty", float(t))
        p.setUniformValue("u_sun", QVector3D(*(sd / ls)))
        p.setUniformValue("u_moon", QVector3D(*(md / lm)))
        p.setUniformValue("u_zen", QVector3D(*self._gframe[0]))
        p.setUniformValue1f("u_rs", float(math.asin(min(1.0, self.display_radius("sun") / ls))))
        p.setUniformValue1f("u_rm", float(math.asin(min(1.0, self.display_radius("moon") / lm))))
        p.setUniformValue1f("u_total", float(total * (1.0 - 0.6 * self.clouds)))
        p.setUniformValue1f("u_ring", float(ring))
        p.setUniformValue1f("u_seed", float(int(self.jd / 27.3) % 97))
        if gf is None:
            p.setUniformValue1f("u_gf", 0.0)
        else:
            p.setUniformValue1f("u_gf", float(gf[0]))
            p.setUniformValue("u_gfdir", QVector3D(*[float(x) for x in gf[1]]))
            p.setUniformValue("u_gfh", QVector3D(*[float(x) for x in gf[2]]))
        f.glDisable(GL_DEPTH_TEST)
        f.glEnable(GL_BLEND)
        if total <= 0.0 and ring <= 0.0:
            f.glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)     # グリーンフラッシュだけ（明るい空の上でも緑に）
        else:
            f.glBlendFunc(GL_ONE, GL_ONE)
        self.m_glow.draw(f)
        f.glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
        p.release()

    def _draw_aurora(self, f, rel):
        if self.aurora <= 0.0 or self.ground_body != "earth":
            return
        dark = 1.0 - _smooth(-14.0, -6.0, self._sun_alt)
        if dark <= 0.0:
            return
        p = self.p_aurora
        p.bind()
        self._skyray_uniforms(p)
        p.setUniformValue1f("u_power", float(self.aurora))
        p.setUniformValue1f("u_dark", float(dark * (1.0 - 0.6 * self.clouds)))
        p.setUniformValue("u_mpole", QVector2D(*self.MAG_POLE))
        p.setUniformValue1f("u_lon", float(self.lon))
        f.glDisable(GL_DEPTH_TEST)
        f.glEnable(GL_BLEND)
        f.glBlendFunc(GL_ONE, GL_ONE)
        self.m_glow.draw(f)
        f.glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
        p.release()

    def _common(self, p, viewproj):
        p.setUniformValue("u_viewproj", _qmat(viewproj))
        p.setUniformValue1f("u_logc", float(LOGC))
        p.setUniformValue1f("u_fcoef", float(1.0 / math.log2(FAR_AU * LOGC + 1.0)))

    def paintGL(self):
        if self.gl_error:
            return
        self._marker_live = False
        f = self.context().functions()
        if self._orbit_dirty:
            self._rebuild_orbits()

        w, h = max(1, self.width()), max(1, self.height())
        dpr = self.devicePixelRatioF()
        f.glViewport(0, 0, int(w * dpr), int(h * dpr))
        f.glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)
        f.glEnable(GL_DEPTH_TEST)
        f.glDepthFunc(GL_LEQUAL)
        f.glEnable(GL_MULTISAMPLE)

        if self.ground:
            # 地上モード：観測地に立って、方位・高度の方向を見る
            off, zen, north, east = self._obs_frame()
            self._gframe = (zen, north, east)
            self._gframe_now = (off, zen, north, east)
            if self.scope is not None:
                self._apply_scope(w, h)
            self._fov = self.g_fov
            self._record_trails()
            eye = self.positions[self.ground_body] + off
            fwd = self._ground_dir(self.g_az, self.g_alt)
            up0 = zen
        else:
            self._fov = FOV_DEG
            if self._lift_cam is not None:
                eye, fwd, up0 = self._lift_cam          # 飛び立つ・着陸する途中
            else:
                focus = self._focus()
                if not self._fly and not self._lift:
                    self.dist = max(self.dist, self._min_dist(self.target))
                eye = focus + self._cam_dir() * self.dist

                # ビュー行列（回転のみ。位置はカメラ原点の座標で渡す）
                fwd = focus - eye
                fwd /= np.linalg.norm(fwd)
                up0 = np.array([0.0, 0.0, 1.0])
        if self.dome:
            self._paint_dome(f, eye, fwd, up0, w, h, dpr)
            return
        self._dome_on = False
        self._target_fb = self.defaultFramebufferObject()
        self._vp = (0, 0, int(w * dpr), int(h * dpr))
        if self.stereo:
            self._paint_stereo(f, eye, fwd, up0, w, h, dpr)
            return
        rel, viewproj = self._render_scene(f, eye, fwd, up0, w, h)
        self._apply_lens(f, eye, fwd, up0, w, h, dpr)
        self._opaque_alpha(f)
        self._draw_overlay(rel, viewproj, w, h)

    RINGP_N = 9000
    RINGP_LAYERS = (0.05, 0.4, 3.0, 25.0, 200.0, 1500.0)      # 粒の箱の大きさ [km]

    def ring_local(self, rel_saturn=None):
        """目の位置を、土星の環の座標 [km]（x,y：環の面、z：面からの高さ）で。"""
        sat = BY_KEY["saturn"]
        rot = body_orientation(sat, self.jd)
        pr_r = self.display_radius("saturn")
        pos = rel_saturn if rel_saturn is not None else self.display_pos("saturn") - self._eye
        return rot.T @ (-pos) / pr_r * sat.radius_km

    def _draw_ring_particles(self, f, viewproj, rot, pos, pr_r, rb, sun_rel, h):
        """土星の環のすぐ近く（面から約5000km以内）では、環を氷の粒の集まりとして描く。"""
        if self.ground:
            return
        k = rb.radius_km / pr_r                        # AU → km
        cam = rot.T @ (-pos) * k
        hgt = abs(float(cam[2]))
        rho = float(np.hypot(cam[0], cam[1]))
        if hgt > 6000.0 or rho < rb.ring[0] - 8000.0 or rho > rb.ring[1] + 8000.0:
            return
        he = max(hgt, 0.02)
        fade = 1.0 - _smooth(2500.0, 6000.0, hgt)
        # 目の高さに合った大きさの段だけを出す（低いほど細かい粒の段が見えてくる）
        layers = [(S, _smooth(he / 12.0, he / 2.5, S) * fade) for S in self.RINGP_LAYERS]
        p = self.p_ringp
        p.bind()
        self._common(p, viewproj)
        p.setUniformValue("u_cam", QVector3D(*[float(x) for x in cam]))
        p.setUniformValue("u_radii", QVector2D(float(rb.ring[0]), float(rb.ring[1])))
        p.setUniformValue1i("u_tex", 0)
        self.tex["saturn:ring"].bind(0)
        p.setUniformValue("u_rot", QMatrix3x3([float(x) for x in rot.reshape(-1)]))
        p.setUniformValue1f("u_kmau", float(1.0 / k))
        p.setUniformValue1f("u_focal", float(h / (2 * math.tan(math.radians(self._fov) / 2))))
        # 太陽の向き（画面の右・上・手前）と、土星の影
        sd = sun_rel / max(np.linalg.norm(sun_rel), 1e-30)
        fwd, right, up = self._cam_basis
        p.setUniformValue("u_sunv", QVector3D(float(sd @ right), float(sd @ up), float(-(sd @ fwd))))
        oc = -pos
        b = float(oc @ sd)
        lit = 0.12 if (b < 0 and b * b - (float(oc @ oc) - pr_r * pr_r) > 0) else 1.0
        p.setUniformValue1f("u_lit", lit)
        f.glEnable(GL_PROGRAM_POINT_SIZE)
        f.glEnable(GL_BLEND)
        f.glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
        f.glDepthMask(False)
        for S, wgt in layers:
            if wgt < 0.01:
                continue
            p.setUniformValue1f("u_S", float(S))
            p.setUniformValue1f("u_thick", float(min(S * 0.25, 0.6)))
            p.setUniformValue1f("u_w", float(wgt))
            self.m_ringp.draw(f)
        f.glDepthMask(True)
        p.release()

    def lens_state(self, eye=None):
        """いて座A*の重力レンズ：(ブラックホールへの向き, 距離 [AU], θE, 影の半径) か None（遠すぎて分からない）。"""
        if self.ground or not self.show_nebulae:
            return None
        n = neb.NEBULAE[self._sgra]
        rel = n.pos - (self._eye if eye is None else eye)
        D = float(np.linalg.norm(rel))
        rs = neb.SGRA_RS_AU
        te = math.sqrt(2.0 * rs / max(D, rs * 3.0))
        if te < math.radians(0.02):
            return None
        x = min(0.999, 2.598 * rs / max(D, 1.5 * rs) * math.sqrt(max(0.0, 1.0 - rs / max(D, rs))))
        return rel / D, D, min(te, 1.2), math.asin(x)

    def _apply_lens(self, f, eye, fwd, up0, w, h, dpr):
        st = self.lens_state(eye)
        if st is None:
            return
        u, D, te, sh = st
        right = np.cross(fwd, up0)
        right /= max(np.linalg.norm(right), 1e-12)
        up = np.cross(right, fwd)
        z = float(u @ fwd)
        ty = math.tan(math.radians(self._fov) / 2)
        tx = ty * w / h
        stars = 1.0 - _smooth(3e5, 1.3e6, D)            # 中心から約5〜20光年より内側は、びっしり星
        if z < 0.05 and stars <= 0.0:
            return
        zz = max(z, 1e-3) if z > 0 else -max(-z, 1e-3)
        cx, cy = float(u @ right) / zz, float(u @ up) / zz
        W, H = int(w * dpr), int(h * dpr)
        if getattr(self, "_lens_fbo", None) is None or self._lens_fbo.size() != QSize(W, H):
            self._lens_fbo = QOpenGLFramebufferObject(QSize(W, H))
        ef = self.context().extraFunctions()
        ef.glBindFramebuffer(0x8CA8, self.defaultFramebufferObject())     # 読む：画面
        ef.glBindFramebuffer(0x8CA9, self._lens_fbo.handle())             # 書く：写し
        ef.glBlitFramebuffer(0, 0, W, H, 0, 0, W, H, GL_COLOR_BUFFER_BIT, 0x2601)
        f.glBindFramebuffer(GL_FRAMEBUFFER, self.defaultFramebufferObject())
        f.glViewport(0, 0, W, H)
        f.glDisable(GL_DEPTH_TEST)
        f.glDisable(GL_BLEND)
        p = self.p_lens
        p.bind()
        f.glActiveTexture(GL_TEXTURE0)
        f.glBindTexture(GL_TEXTURE_2D, self._lens_fbo.texture())
        p.setUniformValue1i("u_tex", 0)
        p.setUniformValue("u_c", QVector2D(cx, cy))
        p.setUniformValue("u_t", QVector2D(tx, ty))
        p.setUniformValue1f("u_te", float(te if z > 0.05 else 0.0))
        p.setUniformValue("u_right", QVector3D(*[float(x) for x in right]))
        p.setUniformValue("u_up", QVector3D(*[float(x) for x in up]))
        p.setUniformValue("u_fwd", QVector3D(*[float(x) for x in fwd]))
        p.setUniformValue1f("u_px", float(2.0 * ty / H))
        p.setUniformValue1f("u_stars", float(stars))
        p.setUniformValue1f("u_sh", float(sh if z > 0.05 else 0.0))
        # 輪の明るい側：銀河の回転の向き（天の川の面の中で、こちらへ向かってくる側）を画面の上の向きに
        spin = np.cross(u, gx._ecl(gx._NGP_RA, gx._NGP_DEC))
        sv = np.array([float(spin @ right), float(spin @ up)])
        sv = sv / max(np.linalg.norm(sv), 1e-9)
        p.setUniformValue("u_spin", QVector3D(float(sv[0]), float(sv[1]), float(1.0 - _smooth(2e3, 2e5, D))))
        self.m_full.draw(f)
        p.release()
        f.glEnable(GL_DEPTH_TEST)

    @staticmethod
    def _opaque_alpha(f):
        """画面の「透明度」をすべて不透明にもどす。半透明のものを重ねると透明度が下がり、
        パソコンによっては、ウィンドウを重ねるときに色がおかしく（赤紫・青の輪など）見えるため。"""
        f.glColorMask(False, False, False, True)
        f.glClearColor(0.0, 0.0, 0.0, 1.0)
        f.glClear(GL_COLOR_BUFFER_BIT)
        f.glColorMask(True, True, True, True)

    # ---------------------------------------------------------- ドーム（魚眼）表示

    DOME_HALF = math.pi / 2          # 円の縁は中心から90度（180度のドーム）

    def set_dome(self, on: bool):
        self.dome = bool(on)
        self.update()

    def _dome_axes(self, fwd, up0):
        """ドームの中心の向きと、画面の上・右の向き（世界座標）。"""
        if self.ground:
            # 地上：天頂を中心に。見ている方角が円の下になる（プラネタリウムの客席の前）
            zen = self._gframe[0]
            front = self._ground_dir(self.g_az, 0.0)
            c, u = zen, -front
        else:
            c, u = fwd, up0
        c = c / np.linalg.norm(c)
        u = u - c * float(np.dot(u, c))
        if np.linalg.norm(u) < 1e-9:
            u = np.array([1.0, 0.0, 0.0]) - c * c[0]
        u /= np.linalg.norm(u)
        r = np.cross(c, u)
        return r, u, c

    def dome_geometry(self):
        """画面の中のドームの円：(中心x, 中心y, 半径)。"""
        w, h = max(1, self.width()), max(1, self.height())
        return w / 2.0, h / 2.0, min(w, h) / 2.0

    def _paint_dome(self, f, eye, fwd, up0, w, h, dpr):
        right, up, c = self._dome_axes(fwd, up0)
        side = int(min(w, h) * dpr)
        n = int(max(256, min(2048, side * 0.6)))
        if self._dome_fbos is None or self._dome_fbos[0].size() != QSize(n, n):
            fmt = QOpenGLFramebufferObjectFormat()
            fmt.setAttachment(QOpenGLFramebufferObject.Depth)
            self._dome_fbos = [QOpenGLFramebufferObject(QSize(n, n), fmt) for _ in range(5)]
        # 前・右・左・上・下（DOME_FS と同じ並び）
        faces = [(c, up), (right, up), (-right, up), (up, -c), (-up, c)]
        fov0 = self._fov
        self._dome_on = False
        rel = viewproj = None
        for fbo, (fd, ud) in zip(self._dome_fbos, faces):
            fbo.bind()
            self._target_fb = fbo.handle()
            f.glViewport(0, 0, n, n)
            self._vp = (0, 0, n, n)
            f.glClearColor(0.0, 0.0, 0.0, 1.0)
            f.glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)
            f.glEnable(GL_DEPTH_TEST)
            self._fov = 90.0
            r_, vp_ = self._render_scene(f, eye, fd, ud, n / dpr, n / dpr)
            if rel is None:
                rel, viewproj = r_, vp_
        self._target_fb = self.defaultFramebufferObject()
        f.glBindFramebuffer(GL_FRAMEBUFFER, self._target_fb)
        f.glViewport(0, 0, int(w * dpr), int(h * dpr))
        f.glClearColor(0.0, 0.0, 0.0, 1.0)
        f.glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)
        f.glDisable(GL_DEPTH_TEST)
        f.glDisable(GL_BLEND)
        cx, cy, R = self.dome_geometry()
        f.glViewport(int((cx - R) * dpr), int((h - cy - R) * dpr), int(2 * R * dpr), int(2 * R * dpr))
        p = self.p_dome
        p.bind()
        for i, (fbo, name) in enumerate(zip(self._dome_fbos, ("u_front", "u_right", "u_left", "u_up", "u_down"))):
            f.glActiveTexture(GL_TEXTURE0 + i)
            f.glBindTexture(GL_TEXTURE_2D, fbo.texture())
            p.setUniformValue1i(name, i)
        p.setUniformValue1f("u_half", float(self.DOME_HALF))
        self.m_glow.draw(f)
        p.release()
        f.glActiveTexture(GL_TEXTURE0)
        f.glViewport(0, 0, int(w * dpr), int(h * dpr))
        # 文字や印はドームの円の上に描く
        self._basis = (right, up, c)
        self._dome_on = True
        self._fov = 2 * math.degrees(math.atan(h * self.DOME_HALF / (2 * R)))   # 中心付近の大きさが合うように
        self._opaque_alpha(f)
        self._draw_overlay(rel, viewproj, w, h)
        self._fov = fov0

    # ---------------------------------------------------------- 立体視

    def set_stereo(self, mode):
        self.stereo = mode or None
        self.update()

    def _stereo_params(self, eye, fwd, right):
        """左右の目の間（AU）と、見ている深さ（ここが画面の位置になる）。"""
        k = self.stereo_strength
        if self.ground:
            if self._et_mesh() is not None:
                hk = max(self.g_agl_km, 0.002)
                sep_km = float(np.clip(hk * 0.04, 0.0003, 3.0)) * k      # 高いところほど、目の間を広げて地形を立体に
                return sep_km / astro.AU_KM, None
            return 0.0, None
        conv = float(np.linalg.norm(self.display_pos(self.target) - eye)) if self.target else self.dist
        conv = max(conv, 1e-12)
        return conv / 30.0 * k, conv

    def _paint_stereo(self, f, eye, fwd, up0, w, h, dpr):
        right = np.cross(fwd, up0)
        right = right / max(np.linalg.norm(right), 1e-12)
        sep, conv = self._stereo_params(eye, fwd, right)
        mode = self.stereo
        W, H = int(w * dpr), int(h * dpr)
        eyes = (-1.0, 1.0)                      # 左、右
        if mode == "anaglyph":
            if self._stereo_fbos is None or self._stereo_fbos[0].size() != QSize(W, H):
                self._stereo_fbos = [QOpenGLFramebufferObject(QSize(W, H)) for _ in range(2)]
            ef = self.context().extraFunctions()
            for i, s in enumerate(eyes):
                self._draw_eye(f, eye, fwd, up0, right, s, sep, conv, w, h, w, (0, 0, W, H), 0.0)
                ef.glBindFramebuffer(0x8CA8, self.defaultFramebufferObject())     # 読む：画面
                ef.glBindFramebuffer(0x8CA9, self._stereo_fbos[i].handle())       # 書く：目の絵
                ef.glBlitFramebuffer(0, 0, W, H, 0, 0, W, H, GL_COLOR_BUFFER_BIT, 0x2600)
                f.glBindFramebuffer(GL_FRAMEBUFFER, self.defaultFramebufferObject())
            f.glViewport(0, 0, W, H)
            f.glDisable(GL_DEPTH_TEST)
            f.glDisable(GL_BLEND)
            p = self.p_anaglyph
            p.bind()
            for i, name in enumerate(("u_left", "u_right")):
                f.glActiveTexture(GL_TEXTURE0 + i)
                f.glBindTexture(GL_TEXTURE_2D, self._stereo_fbos[i].texture())
                p.setUniformValue1i(name, i)
            self.m_full.draw(f)
            p.release()
            f.glActiveTexture(GL_TEXTURE0)
            return
        # 左右に並べる：平行法は左の目の絵を左に、交差法は右に
        hw = w / 2.0
        HW = W // 2
        order = eyes if mode == "parallel" else eyes[::-1]
        f.glEnable(GL_SCISSOR_TEST)
        self._scissor = True
        try:
            for k_, s in enumerate(order):
                vp = (k_ * HW, 0, HW, H)
                self._draw_eye(f, eye, fwd, up0, right, s, sep, conv, hw, h, w, vp, k_ * hw)
        finally:
            f.glDisable(GL_SCISSOR_TEST)
            self._scissor = False

    def _draw_eye(self, f, eye, fwd, up0, right, s, sep, conv, w, h, full_w, vp, x0):
        """片方の目の絵を、vp の範囲に描く（文字や印も）。"""
        off = right * (s * sep / 2.0)
        P00 = 1.0 / math.tan(math.radians(self._fov) / 2) / (w / h)
        shift = 0.0 if conv is None else -s * (sep / 2.0) / conv * P00
        f.glBindFramebuffer(GL_FRAMEBUFFER, self.defaultFramebufferObject())
        self._target_fb = self.defaultFramebufferObject()
        f.glViewport(*vp)
        if self._scissor:
            f.glEnable(GL_SCISSOR_TEST)            # 文字を描いたあと（QPainter）は切れていることがあるので、毎回
        f.glScissor(*vp)
        self._vp = vp
        f.glClearColor(0.0, 0.0, 0.0, 1.0)
        f.glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)
        f.glEnable(GL_DEPTH_TEST)
        f.glDepthMask(True)
        f.glEnable(GL_BLEND)
        f.glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
        self._stereo = (off, shift)
        try:
            rel, viewproj = self._render_scene(f, eye + off, fwd, up0, w, h)
        finally:
            self._stereo = None
        self._opaque_alpha(f)
        self._draw_overlay(rel, viewproj, w, h, x0)

    def _to_screen(self, rel, viewproj, w, h):
        """位置（カメラから見た向き）の列を画面の位置にする。戻り値: (x, y, 奥行き, 見えるか)。"""
        rel = np.asarray(rel, float)
        if self._dome_on:
            right, up, c = self._basis
            cx, cy, R = self.dome_geometry()
            n = np.maximum(np.linalg.norm(rel, axis=1), 1e-300)
            d = rel / n[:, None]
            th = np.arccos(np.clip(d @ c, -1.0, 1.0))
            ph = np.arctan2(d @ up, d @ right)
            r = th / self.DOME_HALF * R
            return cx + r * np.cos(ph), cy - r * np.sin(ph), n, th <= self.DOME_HALF
        clip = np.column_stack([rel, np.ones(len(rel))]) @ viewproj.T
        ok = clip[:, 3] > 0
        cw = np.where(ok, clip[:, 3], 1.0)
        return (clip[:, 0] / cw * 0.5 + 0.5) * w, (0.5 - clip[:, 1] / cw * 0.5) * h, clip[:, 3], ok

    def screen_ray(self, x, y):
        """画面の点 (x, y) の方向（世界座標の単位ベクトル）。ドームの円の外なら None。"""
        right, up, fwd = self._basis
        if self._dome_on:
            cx, cy, R = self.dome_geometry()
            dx, dy = (x - cx) / R, (cy - y) / R
            r = math.hypot(dx, dy)
            if r > 1.0:
                return None
            th, ph = r * self.DOME_HALF, math.atan2(dy, dx)
            ray = math.cos(th) * fwd + math.sin(th) * (math.cos(ph) * right + math.sin(ph) * up)
        else:
            w, h = max(self.width(), 1), max(self.height(), 1)
            t = math.tan(math.radians(self._fov) / 2)
            nx, ny = (x / w) * 2 - 1, 1 - (y / h) * 2
            ray = fwd + nx * t * (w / h) * right + ny * t * up
        return ray / np.linalg.norm(ray)

    def grab_frame(self) -> QImage:
        """画像の保存・録画用の絵。ドーム表示のときは、円の入った正方形だけを切り出す。"""
        img = self.grabFramebuffer()
        # 録画の途中でドームにしたときは切り出さない（動画の大きさは録りはじめで決まっているので、
        # 正方形を横長に引きのばして、ドームがだ円になってしまう）
        if self.dome and not (self.recording and not getattr(self, "rec_square", False)):
            cx, cy, R = self.dome_geometry()
            k = img.width() / max(1, self.width())
            img = img.copy(int((cx - R) * k), int((cy - R) * k), int(2 * R * k), int(2 * R * k))
        return img

    def _render_scene(self, f, eye, fwd, up0, w, h):
        """宇宙の絵（文字や印を除く）を、いま選んでいる画面（ふつうの画面か、ドームの1面）に描く。"""
        self._rh = h
        right = np.cross(fwd, up0)
        if np.linalg.norm(right) < 1e-9:
            right = np.array([1.0, 0.0, 0.0])
        right /= np.linalg.norm(right)
        up = np.cross(right, fwd)
        view = np.eye(4)
        view[0, :3], view[1, :3], view[2, :3] = right, up, -fwd
        near = 1e-13 if (self.ground and (self.ground_body != "earth" or self._et_mesh())) else NEAR_AU   # 足もとの地面（数cm）まで描く
        proj = _perspective(self._fov, w / h, near, FAR_AU)
        if self._stereo is not None:
            proj[0, 2] += self._stereo[1]          # 左右の目で、見ている天体の深さがそろうように
        if self.ground and self.scope is not None:
            fx, fy = self._scope_flip()            # 望遠鏡の像の向き（倒立・左右反転）
            proj = np.diag([fx, fy, 1.0, 1.0]) @ proj
        viewproj = proj @ view
        self._set_atm_uniforms()
        self._viewproj = viewproj
        self._eye = eye
        _r = np.cross(fwd, up0)
        _r = _r / max(np.linalg.norm(_r), 1e-12)
        self._cam_basis = (fwd, _r, np.cross(_r, fwd))
        self._basis = (right, up, fwd)

        rel = {b.key: self.display_pos(b.key) - eye for b in BODIES}
        sun_rel = rel["sun"]
        sun_far = float(np.linalg.norm(sun_rel))       # 太陽からカメラまで [AU]
        self._sun_far = sun_far
        focal = h / (2 * math.tan(math.radians(self._fov) / 2))
        # 星座は太陽の近くから見たときだけ意味があるので、離れるほど薄くする
        self._con_fade = 1.0 - _smooth(2000.0, 0.8 * LY_AU, sun_far)

        # ---- 地上モードの空の色
        night = 1.0
        limit = self.limit_mag
        f.glDisable(GL_DEPTH_TEST)
        self._sunlight_sky = 1.0
        if self.ground:
            # 日食のときは、太陽がかくれた割合に応じて空を暗くする（9割以上欠けると目に見えて暗くなる）
            self._air_eff = self._air if self._lift else self._air_at(
                self.eye_height_km() if self._et_active() else 0.0)
            occ = {"earth": "moon", "moon": "earth"}.get(self.ground_body)
            self._sun_vis = 1.0
            if self.magnify <= 1.0001 and occ:
                light = eclipses.sun_light_fraction(eye, self.display_pos("sun"), self.display_radius("sun"),
                                                    self.display_pos(occ), self.display_radius(occ))
                self._sun_vis = light
                # 皆既中も、影の外から散ってくる光で空は深い夕暮れくらいの明るさが残る（明るい星と惑星だけ見える）
                self._sunlight_sky = 0.05 + 0.95 * _smooth(0.0, 0.08, light)
            zen = self._gframe[0]
            sun_dir = sun_rel / np.linalg.norm(sun_rel)
            self._sun_alt = math.degrees(math.asin(max(-1.0, min(1.0, float(np.dot(sun_dir, zen))))))
            if not self.airless:
                self._draw_sky(f, 0, w, h)
                # 空が明るいほど星は見えない（高く昇って空気がうすいほど、よく見える）
                # 皆既中は、明るい星と惑星だけが見えるくらい（深い夕暮れ）
                night = 1.0 - _smooth(-15.0, -1.0, self._sun_alt) * max(self._sunlight_sky, 0.45) * min(1.0, 3.0 * self._air_eff)
                limit = self.limit_mag - (1.0 - night) * 7.0
                # 光害: 暗い空（限界等級6.5）を基準に、見える星の限界を変える
                limit = min(limit, self.limit_mag - (6.5 - NELM[self._bort()]) * self._air_eff)
                if self.ground_body == "titan" and self._air_eff > 0.3 and self.scope is None:
                    night, limit = 0.0, -30.0          # 厚いもやで、地面からは星も土星も見えない
        if self.ground and self.scope is not None:
            # 望遠鏡: 口径が大きいほど暗い星まで見える。倍率を上げると空の背景が暗くなるので、明るい空の影響は少し小さく
            sv = self.scope_view()
            limit = sv.limit
            if not self.airless:
                limit -= (1.0 - night) * 6.0 + (6.5 - NELM[self._bort()]) * self._air_eff * 0.7
        self._night = night

        # ---- 星空（いちばん奥なので最初に、奥行きなしで描く）
        f.glEnable(GL_BLEND)
        f.glBlendFunc(GL_ONE, GL_ONE)
        f.glEnable(GL_PROGRAM_POINT_SIZE)
        self._mw_w = self._mw_weight(sun_far)
        self._draw_mwsky(f, viewproj, self._mw_w)
        f.glBlendFunc(GL_ONE, GL_ONE)
        if not self.ground:
            self._draw_far_universe(f, viewproj, eye, sun_rel, sun_far)
        self._update_photo_weights(eye, focal)
        glow = self._glow_begin(f, w, h)
        if self.show_galaxies and not self.ground:
            self._draw_galaxies(f, viewproj, eye, focal, h)
        self._draw_nebulae(f, viewproj, h)
        f.glBlendFunc(GL_ONE, GL_ONE)
        if glow:
            self._glow_end(f)
        self._draw_photos(f, viewproj, eye, focal)
        f.glEnable(GL_DEPTH_TEST)
        if self.show_galaxies and not self.ground:
            p = self.p_gcat
            p.bind()
            p.setUniformValue("u_viewproj", _qmat(viewproj))
            p.setUniformValue("u_eye", QVector3D(*eye))
            p.setUniformValue("u_right", QVector3D(*right))
            p.setUniformValue("u_up", QVector3D(*up))
            p.setUniformValue1f("u_focal", float(focal))
            # 太陽系の中から見るときは、遠くの銀河は暗すぎて見えないので出さない
            crowd = min(1.0, 1.5e9 * LY_AU / max(sun_far, 1.0))
            gain = 0.7 * _smooth(30 * LY_AU, 3000 * LY_AU, sun_far) * crowd
            p.setUniformValue1f("u_gain", float(gain))
            p.setUniformValue1f("u_web", float(_smooth(3e7 * LY_AU, 3e8 * LY_AU, sun_far)))
            if gain > 0.005:
                self.m_gcat.draw(f)
            p.release()
        if self.show_con_art and self._con_fade > 0.01:
            self._draw_conart(f, viewproj, self._con_fade * (night if self.ground else 1.0))
        if self.show_con_lines and self._con_fade > 0.01:
            p = self.p_line
            p.bind()
            self._common(p, viewproj)
            p.setUniformValue("u_offset", QVector3D(0, 0, 0))
            p.setUniformValue1f("u_scale", 1000.0)
            k = self._con_fade * (night if self.ground else 1.0)
            # 夕方は線を黒くせず、透明にしていく（明るい空に黒い線が出ないように）
            f.glEnable(GL_BLEND)
            f.glBlendFunc(GL_SRC_ALPHA, GL_ONE)
            p.setUniformValue("u_color", QVector4D(0.10, 0.18, 0.34, k))
            self.m_conlines.draw(f)
            f.glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
            if self.selected_con >= 0:
                if self._con_sel_i != self.selected_con:
                    segs = self.stars.segments_at_epoch(self.selected_con).reshape(-1, 3).astype(np.float32)
                    if self.m_con_sel is None:
                        self.m_con_sel = _Mesh(segs, [(0, 3)], GL_LINES)
                    else:
                        self.m_con_sel.update(segs)
                    self._con_sel_i = self.selected_con
                kk = max(k, 0.6)
                p.setUniformValue("u_color", QVector4D(0.35, 0.65, 1.0, kk))
                self.m_con_sel.draw(f)
            p.release()
        if self.diurnal and self.ground and self.ground_body == "earth":
            self._draw_diurnal(f, viewproj, night)
        if self.show_star_trails and self.m_trails is not None and self.stars.epoch != 0.0:
            p = self.p_line
            p.bind()
            self._common(p, viewproj)
            p.setUniformValue("u_offset", QVector3D(0, 0, 0))
            p.setUniformValue1f("u_scale", 1000.0)
            k = self._con_fade * (night if self.ground else 1.0)
            p.setUniformValue("u_color", QVector4D(0.45 * k, 0.3 * k, 0.12 * k, 1.0))
            self.m_trails.draw(f)
            p.release()
        if self.show_stars:
            f.glEnable(GL_PROGRAM_POINT_SIZE)
            p = self.p_star
            p.bind()
            p.setUniformValue("u_viewproj", _qmat(viewproj))
            p.setUniformValue("u_eye", QVector3D(*eye))
            p.setUniformValue1f("u_limit", float(limit))
            p.setUniformValue1f("u_px", float(self.devicePixelRatioF()))
            p.setUniformValue1f("u_gain", float(0.3 + 0.7 * night))
            p.setUniformValue1i("u_hide_unknown", int(sun_far > 3000.0))
            # よその惑星系のそばでは、カタログの星の位置の誤差（数AU）が目立つので、すぐ近くの星は描かない
            p.setUniformValue1f("u_near", float(30000.0 if (self.is_exo(self.target) and sun_far > 1e5) else 0.0))
            self.m_stars.draw(f)
            p.release()
        f.glDisable(GL_BLEND)
        f.glEnable(GL_DEPTH_TEST)

        # ---- 天体（球）
        p = self.p_sphere
        p.bind()
        self._common(p, viewproj)
        p.setUniformValue1i("u_tex", 0)
        p.setUniformValue1i("u_night", 1)
        p.setUniformValue1i("u_clouds", 2)
        p.setUniformValue("u_sun", QVector3D(*sun_rel))
        sat = BY_KEY["saturn"]
        sat_r = self.display_radius("saturn")
        sat_rot = body_orientation(sat, self.jd)
        for b in BODIES:
            if self.ground and b.key == self.ground_body:
                continue          # 地上モードでは自分の立っている天体は描かない
            if self._is_small(b.key) and (self.ground or not self.show_small or self._unfocused(b.key)):
                continue
            if self.sat_hidden(b.key):
                continue
            r = self.display_radius(b.key)
            pos = rel[b.key]
            d = np.linalg.norm(pos)
            # 画面上で 1 ピクセルより小さいものは球を描かない（点とラベルで表す）
            if r / d * h / (2 * math.tan(math.radians(self._fov) / 2)) < 0.5:
                continue
            rot = body_orientation(b, self.jd)
            model = np.eye(4)
            model[:3, :3] = rot * r
            model[:3, 3] = pos
            p.setUniformValue("u_model", _qmat(model))
            mode = 1 if b.key == "sun" else (2 if b.key == "earth" else 0)
            p.setUniformValue1i("u_mode", mode)
            has_night = "earth:night" in self.tex and mode == 2
            has_clouds = "earth:clouds" in self.tex and mode == 2
            p.setUniformValue1i("u_has_night", int(has_night))
            p.setUniformValue1i("u_has_clouds", int(has_clouds))
            p.setUniformValue1i("u_has_ring", int(b.key == "saturn"))
            # 日食（地球に落ちる月の影）と月食（月に落ちる地球の影）。拡大表示のときは位置関係が変わるので出さない
            occ = {"earth": "moon", "moon": "earth"}.get(b.key) if self.magnify <= 1.0001 else None
            if occ:
                occ_r = self.display_radius(occ) * (1.02 if occ == "earth" else 1.0)   # 地球は大気のぶん少し大きな影
                p.setUniformValue("u_occ", QVector4D(*rel[occ], occ_r))
                p.setUniformValue1f("u_sun_r", float(self.display_radius("sun")))
            else:
                p.setUniformValue("u_occ", QVector4D(0, 0, 0, 0))
            p.setUniformValue1i("u_occ_red", int(b.key == "moon"))
            if b.key == "saturn":
                p.setUniformValue("u_shadow_c", QVector3D(*pos))
                p.setUniformValue("u_ring_n", QVector3D(*sat_rot[:, 2]))
                p.setUniformValue("u_ring_r", QVector2D(sat.ring[0] / sat.radius_km * sat_r,
                                                        sat.ring[1] / sat.radius_km * sat_r))
            self.tex[b.key].bind(0)
            if has_night:
                self.tex["earth:night"].bind(1)
            if has_clouds:
                self.tex["earth:clouds"].bind(2)
            self.m_sphere.draw(f)
        p.release()

        # ---- 月・火星の地形
        if self.ground and self.ground_body != "earth" and not self.airless:
            self._draw_terrain(f, viewproj, rel)

        f.glEnable(GL_BLEND)
        f.glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
        f.glDepthMask(False)

        # ---- 環（土星・天王星・海王星）
        for rk in ("saturn", "uranus", "neptune"):
            rb = BY_KEY[rk]
            pos = rel[rk]
            pr_r = self.display_radius(rk)
            if pr_r / np.linalg.norm(pos) * h <= 0.3:
                continue
            rot = sat_rot if rk == "saturn" else body_orientation(rb, self.jd)
            p = self.p_ring
            p.bind()
            self._common(p, viewproj)
            model = np.eye(4)
            model[:3, :3] = rot * pr_r
            model[:3, 3] = pos
            p.setUniformValue("u_model", _qmat(model))
            p.setUniformValue("u_radii", QVector2D(rb.ring[0] / rb.radius_km, rb.ring[1] / rb.radius_km))
            p.setUniformValue("u_sun", QVector3D(*sun_rel))
            p.setUniformValue("u_center", QVector3D(*pos))
            p.setUniformValue1f("u_planet_r", float(pr_r))
            p.setUniformValue1i("u_tex", 0)
            self.tex[f"{rk}:ring"].bind(0)
            self.m_ring.draw(f)
            p.release()
            if rk == "saturn":
                self._draw_ring_particles(f, viewproj, rot, pos, pr_r, rb, sun_rel, h)

        # 宇宙に着いてから約3秒かけて、軌道・航路の線をふわっと出す
        line_fade = 0.0 if self._lift_cam is not None else _smooth(0.3, 3.3, self.now() - self._lift_done_at)
        self._line_fading = line_fade < 1.0

        # ---- 軌道
        if self.show_orbits and sun_far < 2e5 and not self.ground and self._lift_cam is None:
            p = self.p_line
            p.bind()
            self._common(p, viewproj)
            for key, mesh in self.m_orbits.items():
                b = BY_KEY[key]
                if self.orbit_moons_only and key != "moon" and key not in sats.BY_KEY:
                    continue          # 「軌道 月」では、惑星などの軌道は出さない
                if key == "moon":
                    offset, scale = rel["earth"], self.moon_scale()
                    # 遠くから見るときは月の軌道を描かない
                    if np.linalg.norm(offset) > 0.08 * scale:
                        continue
                    if (abs(self.jd - self._moon_orbit_jd) > 1.0
                            and time.monotonic() - self._moon_orbit_at > 0.2):
                        self._rebuild_moon_orbit()
                elif key in sbs.BY_KEY or key == "pluto":
                    if not self.show_small or (self.orbit_focus and key != self.orbit_focus):
                        continue
                    offset, scale = sun_rel, 1.0
                elif key in sats.BY_KEY:
                    st = sats.BY_KEY[key]
                    if self.sat_hidden(key):
                        continue
                    scale = self.sat_scale(st.parent)
                    offset = rel[st.parent]
                    # 惑星から遠いときは衛星の軌道を描かない（惑星の点に重なるだけなので）
                    if np.linalg.norm(offset) > st.a_km / astro.AU_KM * scale * 250:
                        continue
                    # 衛星の軌道は少しずつ変わるので、見えているときだけ時々作り直す
                    if (abs(self.jd - self._sat_orbit_jd) > 20
                            and time.monotonic() - self._sat_orbit_at > 2.0):
                        self._rebuild_sat_orbits()
                else:
                    offset, scale = sun_rel, 1.0
                alpha = 0.8 if key in (self.target, self.orbit_focus) or (
                    self.orbit_focus == "__planets__" and key in PLANET_ORBIT_A) else (0.35 if (key in sats.BY_KEY or key in sbs.BY_KEY)
                                                         else 0.5)
                if key != self.target and key in sats.BY_KEY and not sats.is_major(sats.BY_KEY[key]):
                    alpha *= 0.45          # 小さな衛星の軌道は控えめに
                # 天体のすぐ近くでは、その天体の軌道線が手前を横切って邪魔なので薄くする
                for k2 in ((key,) if key != "earth" else ("earth", "moon")):
                    near = np.linalg.norm(rel[k2]) / (self.display_radius(k2) * 300.0)
                    alpha *= min(1.0, near * near)
                alpha *= line_fade
                if alpha < 0.01:
                    continue
                p.setUniformValue("u_offset", QVector3D(*offset))
                p.setUniformValue("u_color", QVector4D(*b.color, alpha))
                for sc in self._orbit_band(key, scale, offset, h):
                    p.setUniformValue1f("u_scale", float(sc))
                    mesh.draw(f)
            p.release()

        # ---- たくさんの小惑星・彗星（「軌道 フェートン」などで1つに注目しているときは、ちりの帯が見えるよう出さない）
        if not self.orbit_focus:
            self._draw_minor(f, viewproj, sun_rel, sun_far)

        # ---- 探査機の航路
        if self.show_craft and not self.ground and self._lift_cam is None and sun_far < 2e5:
            p = self.p_line
            p.bind()
            self._common(p, viewproj)
            p.setUniformValue("u_offset", QVector3D(*sun_rel))
            p.setUniformValue1f("u_scale", 1.0)
            for sc in crafts.SPACECRAFT:
                # 航路が多いので、いま飛んでいる探査機（と選んでいる探査機）だけ描く
                t0, t1 = crafts.span(sc)
                if sc.key != self.target and not (t0 <= self.jd <= t1):
                    continue
                alpha = (0.95 if sc.key == self.target else (0.35 if crafts.BY_KEY.get(self.target) else 0.5)) * line_fade
                p.setUniformValue("u_color", QVector4D(*sc.color, alpha))
                self.m_craft[sc.key].draw(f)
            p.release()

        # ---- 太陽の光芒
        k = self._sunlight_sky        # 皆既日食のときは光芒を弱め、白っぽいコロナのように見せる
        sun_col = tuple(c * (0.25 + 0.75 * k) + 0.2 * (1 - k) for c in (1.0, 0.78, 0.45))
        self._draw_glow(f, viewproj, w, h, sun_rel, self.display_radius("sun"), 4.83, sun_col)

        # ---- よその惑星系（選んでいるとき）
        self._draw_exo_system(f, viewproj, w, h)

        f.glDepthMask(True)
        f.glDisable(GL_BLEND)
        f.glDisable(GL_DEPTH_TEST)

        if self.ground and not self.airless and self.ground_body == "earth":
            self._draw_sky(f, 1, w, h)
            # 自分で選んだ360°写真の風景があれば、地面に立っているときはそちらを出す
            own = self.landscape is not None and self.g_agl_km < 0.05 and self.eflight is None
            self._draw_aurora(f, rel)
            self._draw_corona(f, rel)
            above = self.eye_height_km() > self.cloud_km if self._et_active() else False
            if not above:
                self._draw_clouds(f, rel)
            if own or not self._draw_earth_terrain(f, viewproj, rel):
                self._draw_landscape(f, w, h)
            if above:
                self._draw_clouds(f, rel)
        return rel, viewproj

    # ---------------------------------------------------------- ラベル・点

    # ---------------------------------------------------------- 大気（地上モード）

    def _atm_on(self) -> bool:
        return (self.ground and self.show_atmosphere and not self.airless and self._air > 0.5
                and self.ground_body == "earth")

    def _atm_refract(self, rel):
        """大気差: 地平線近くの天体を少し浮き上がらせる（シェーダーの atmRefract と同じ計算）。"""
        L = float(np.linalg.norm(rel))
        if L <= 0:
            return rel
        zen = self._gframe[0]
        d = np.asarray(rel, float) / L
        sn = max(-1.0, min(1.0, float(np.dot(d, zen))))
        h = math.degrees(math.asin(sn))
        if h < -3.0:
            return rel
        hc = max(h, -1.5)
        R = min(max(1.02 / math.tan(math.radians(hc + 10.3 / (hc + 5.11))) / 60.0, 0.0), 0.75)
        perp = zen - d * sn
        pl = float(np.linalg.norm(perp))
        if pl < 1e-9:
            return rel
        r = math.radians(R)
        return (d * math.cos(r) + perp / pl * math.sin(r)) * L

    def _atm_transmit(self, rel):
        zen = self._gframe[0]
        sn = max(float(np.dot(np.asarray(rel, float) / max(np.linalg.norm(rel), 1e-30), zen)), 0.0)
        X = min(1.0 / (sn + 0.025 * math.exp(-11.0 * sn)), 30.0)
        t = np.exp(-(X - 1.0) * np.array([0.05, 0.08, 0.14]))
        m = max(float(t[0]), 1e-4)
        return t / m * m ** 0.2            # シェーダーの atmTransmit と同じ

    def _set_atm_uniforms(self):
        """大気の効果を使うシェーダーに、天頂の向きとオン・オフを渡す。"""
        on = self._atm_on()
        zen = self._gframe[0] if self.ground else np.array([0.0, 0.0, 1.0])
        for p in (self.p_sphere, self.p_line, self.p_star, self.p_mwsky):
            p.bind()
            p.setUniformValue("u_atm_zen", QVector3D(*zen))
            p.setUniformValue1f("u_atm", 1.0 if on else 0.0)
            p.release()

    def _project(self, v, viewproj, w, h):
        if self._atm_on() and getattr(self, "_gframe", None) is not None:
            v = self._atm_refract(v)
        if self._dome_on:
            x, y, d, ok = self._to_screen(np.asarray(v, float)[None, :], viewproj, w, h)
            return (float(x[0]), float(y[0]), float(d[0])) if ok[0] else None
        c = viewproj @ np.append(v, 1.0)
        if c[3] <= 0:
            return None
        x = (c[0] / c[3] * 0.5 + 0.5) * w
        y = (1 - (c[1] / c[3] * 0.5 + 0.5)) * h
        return x, y, c[3]

    # ---------------------------------------------------------- 空の線（黄道・天の赤道・子午線・方位高度の目盛り）

    def _project_many(self, dirs, viewproj, w, h):
        """たくさんの方向をまとめて画面の位置にする。見えない点は nan。"""
        d = np.asarray(dirs, float)
        if self.ground and self._atm_on():
            zen = self._gframe[0]
            sn = np.clip(d @ zen, -1.0, 1.0)
            hd = np.degrees(np.arcsin(sn))
            hc = np.maximum(hd, -1.5)
            R = np.clip(1.02 / np.tan(np.radians(hc + 10.3 / (hc + 5.11))) / 60.0, 0.0, 0.75)
            R = np.where(hd < -3.0, 0.0, R)
            perp = zen[None, :] - d * sn[:, None]
            pl = np.maximum(np.linalg.norm(perp, axis=1), 1e-9)
            r = np.radians(R)
            d = d * np.cos(r)[:, None] + perp / pl[:, None] * np.sin(r)[:, None]
        if self._dome_on:
            sx, sy, _, ok = self._to_screen(d, viewproj, w, h)
            nx, ny = sx / w * 2 - 1, 1 - sy / h * 2
        else:
            v = np.hstack([d * 1000.0, np.ones((len(d), 1))])
            c = v @ viewproj.T
            ok = c[:, 3] > 1e-9
            cw = np.where(ok, c[:, 3], 1.0)
            nx, ny = c[:, 0] / cw, c[:, 1] / cw
            ok &= (np.abs(nx) < 4) & (np.abs(ny) < 4)
        if self.ground and not self.airless:
            ok &= (d @ self._gframe[0]) > -0.002
        for u, cr in getattr(self, "_line_hiders", ()):
            ok &= (d @ u) < cr                 # 空の線は遠くの空にあるので、手前の惑星にかくれる
        x = np.where(ok, (nx * 0.5 + 0.5) * w, np.nan)
        y = np.where(ok, (1 - (ny * 0.5 + 0.5)) * h, np.nan)
        return x, y

    def _poly(self, painter, dirs, viewproj, w, h):
        """方向の列を線で描く。見えない所や、画面の端をまたぐ所で切る。戻り値: 画面の点の列。"""
        x, y = self._project_many(dirs, viewproj, w, h)
        jump = max(w, h) * 0.5
        path = QPainterPath()          # 1本の線として描く（半透明の線のつなぎ目が濃くならないように）
        pen_down = False
        px = py = 0.0
        for i in range(len(x)):
            if np.isnan(x[i]):
                pen_down = False
                continue
            xi, yi = float(x[i]), float(y[i])
            if pen_down and abs(xi - px) + abs(yi - py) <= jump:
                path.lineTo(xi, yi)
            else:
                path.moveTo(xi, yi)
            pen_down = True
            px, py = xi, yi
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(path)
        return x, y

    @staticmethod
    def _circle(a, b, n=720, t0=0.0, t1=2 * math.pi):
        t = np.linspace(t0, t1, n)
        return np.cos(t)[:, None] * a[None, :] + np.sin(t)[:, None] * b[None, :]

    def _label_on_line(self, painter, x, y, w, h, text, color):
        """線の上の、画面の左寄りの見える所に名前を書く。"""
        ok = ~np.isnan(x) & (x > 40) & (x < w - 120) & (y > 40) & (y < h - 60)
        if not ok.any():
            return
        idx = np.where(ok)[0]
        i = idx[np.argmin(np.abs(x[idx] - w * 0.18))]
        painter.setPen(color)
        painter.drawText(QPointF(float(x[i]) + 4, float(y[i]) - 5), text)

    def _mark(self, painter, direction, viewproj, w, h, text, color):
        x, y = self._project_many(direction[None, :], viewproj, w, h)
        if np.isnan(x[0]) or not (0 <= x[0] <= w and 0 <= y[0] <= h):
            return
        painter.setPen(QPen(color, 1.4))
        painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(QPointF(float(x[0]), float(y[0])), 4, 4)
        painter.drawText(QPointF(float(x[0]) + 7, float(y[0]) + 14), text)

    @staticmethod
    def _sun_lon_j2000(jd):
        """太陽の黄経 [rad]（J2000 の黄道座標、だいたいの式。誤差 0.01 度ほど）。"""
        d = jd - 2451545.0
        L = 280.460 + 0.9856474 * d
        g = math.radians(357.528 + 0.9856003 * d)
        lam = L + 1.915 * math.sin(g) + 0.020 * math.sin(2 * g)
        lam -= 1.3970 * d / 36525.0              # その日の春分点 → J2000
        return math.radians(lam % 360.0)

    def _draw_sky_lines(self, painter, viewproj, w, h):
        lines = self.show_ecliptic or self.show_equator or (self.ground and (self.show_meridian or self.show_altaz))
        if not lines or self._lift_cam is not None:
            return
        k = 1.0 if self.ground else getattr(self, "_con_fade", 1.0)
        if k < 0.02:
            return
        self._line_hiders = []
        if not self.ground:
            for b in BODIES:
                rel = self.display_pos(b.key) - self._eye
                L = float(np.linalg.norm(rel))
                r = self.display_radius(b.key)
                if L > r and r / L > 0.003:
                    self._line_hiders.append((rel / L, math.cos(math.asin(r / L))))
        font0 = painter.font()
        font = QFont(font0)
        font.setPointSizeF(9.5)
        painter.setFont(font)
        painter.setRenderHint(QPainter.Antialiasing)
        ex, ey, ez = np.array([1.0, 0, 0]), np.array([0, 1.0, 0]), np.array([0, 0, 1.0])
        pole = astro.equatorial_to_ecliptic(astro.precession_matrix(self.jd).T @ ez)    # その日の天の北極
        vernal = np.cross(pole, ez)              # 黄道と赤道の交わる点のうち、黄経0度の側
        vernal /= np.linalg.norm(vernal)

        if self.show_altaz and self.ground:
            zen, north, east = self._gframe
            col = QColor(110, 190, 190, int(95 * k))
            painter.setPen(QPen(col, 1.0))
            for alt in range(10, 90, 10):
                a = math.radians(alt)
                self._poly(painter, zen * math.sin(a) + self._circle(north, east) * math.cos(a), viewproj, w, h)
            for az in range(0, 360, 30):
                hd = north * math.cos(math.radians(az)) + east * math.sin(math.radians(az))
                self._poly(painter, self._circle(hd, zen, 60, 0.0, math.radians(80)), viewproj, w, h)
            # 高度の数字は、いま見ている方位にそって書く
            hd = north * math.cos(self.g_az) + east * math.sin(self.g_az)
            painter.setPen(QColor(150, 220, 220, int(200 * k)))
            for alt in range(10, 90, 10):
                a = math.radians(alt)
                x, y = self._project_many((hd * math.cos(a) + zen * math.sin(a))[None, :], viewproj, w, h)
                if not np.isnan(x[0]):
                    painter.drawText(QPointF(float(x[0]) + 3, float(y[0]) - 3), f"{alt}°")
            for az in range(0, 360, 30):
                if az % 90 == 0:
                    continue         # 東西南北は地平線に書いてある
                d = north * math.cos(math.radians(az)) + east * math.sin(math.radians(az))
                x, y = self._project_many((d * math.cos(0.035) + zen * math.sin(0.035))[None, :], viewproj, w, h)
                if not np.isnan(x[0]):
                    painter.drawText(QPointF(float(x[0]) + 3, float(y[0]) - 3), f"{az}°")

        if self.show_meridian and self.ground:
            zen, north, east = self._gframe
            col = QColor(130, 225, 140, int(200 * k))
            painter.setPen(QPen(col, 1.2))
            x, y = self._poly(painter, self._circle(north, zen), viewproj, w, h)
            self._label_on_line(painter, x, y, w, h, tr("子午線"), col)

        if self.show_equator:
            col = QColor(110, 165, 255, int(210 * k))
            painter.setPen(QPen(col, 1.3))
            b = np.cross(pole, vernal)
            x, y = self._poly(painter, self._circle(vernal, b), viewproj, w, h)
            self._label_on_line(painter, x, y, w, h, tr("天の赤道"), col)

        if self.show_ecliptic:
            col = QColor(255, 190, 80, int(220 * k))
            painter.setPen(QPen(col, 1.4))
            x, y = self._poly(painter, self._circle(ex, ey), viewproj, w, h)
            self._label_on_line(painter, x, y, w, h, tr("黄道"), col)
            # 太陽が黄道のどこにいるか（各月の1日）
            dt = astro.datetime_from_jd(self.jd)
            mcol = QColor(255, 215, 140, int(200 * k))
            for m in range(1, 13):
                try:
                    jd1 = astro.jd_from_datetime(dt.replace(month=m, day=1, hour=0, minute=0, second=0, microsecond=0))
                except ValueError:
                    continue
                lam = self._sun_lon_j2000(jd1)
                d = np.array([math.cos(lam), math.sin(lam), 0.0])
                xs, ys = self._project_many(np.array([d, d * math.cos(0.012) + ez * math.sin(0.012)]), viewproj, w, h)
                if np.isnan(xs).any() or not (0 <= xs[0] <= w and 0 <= ys[0] <= h):
                    continue
                painter.setPen(QPen(mcol, 1.2))
                vx, vy = xs[1] - xs[0], ys[1] - ys[0]
                n = math.hypot(vx, vy) or 1.0
                vx, vy = vx / n * 6, vy / n * 6
                painter.drawLine(QPointF(xs[0] - vx, ys[0] - vy), QPointF(xs[0] + vx, ys[0] + vy))
                painter.drawText(QPointF(float(xs[0] + vx * 1.6) - 8, float(ys[0] + vy * 1.6) - 2), _MONTHS_EN[m - 1] if EN_MODE else f"{m}月")

        if self.show_ecliptic or self.show_equator:
            pcol = QColor(255, 120, 200, int(230 * k))
            summer = np.cross(ez, vernal)            # 黄道にそって春分点から90度
            self._mark(painter, vernal, viewproj, w, h, tr("春分点"), pcol)
            self._mark(painter, -vernal, viewproj, w, h, tr("秋分点"), pcol)
            if self.show_ecliptic:
                self._mark(painter, summer, viewproj, w, h, tr("夏至点"), pcol)
                self._mark(painter, -summer, viewproj, w, h, tr("冬至点"), pcol)
        painter.setFont(font0)
        self._line_hiders = []

    def _draw_overlay(self, rel, viewproj, w, h, x0=0.0):
        painter = QPainter(self)
        if x0 or w < self.width() - 1:
            painter.setClipRect(QRectF(x0, 0, w, h))
            painter.translate(x0, 0)
        try:
            self._draw_overlay_body(painter, rel, viewproj, w, h)
        finally:
            if painter.isActive():          # 途中で失敗しても、描き終えておかないとアプリが落ちる
                painter.end()

    def _draw_overlay_body(self, painter, rel, viewproj, w, h):
        painter.setRenderHint(QPainter.Antialiasing)
        font = QFont()
        font.setPointSizeF(10.5)
        painter.setFont(font)
        focal = h / (2 * math.tan(math.radians(self._fov) / 2))

        self._screen = {}
        # 優先順：注目している天体 → 太陽 → 大きい順
        order = sorted(BODIES, key=lambda b: (b.key != self.target, b.key != "sun", -b.radius_km))
        placed = []
        fm = painter.fontMetrics()
        self._draw_sky_lines(painter, viewproj, w, h)
        far = getattr(self, "_sun_far", 0.0) > 3000.0
        # 大きく見えている天体の円（この後ろにある天体や星の名前は出さない）
        discs = []
        for b in BODIES:
            pr = self._project(rel[b.key], viewproj, w, h)
            if pr and not self.sat_hidden(b.key):
                r = self.display_radius(b.key) / pr[2] * focal
                if r > 6:
                    discs.append((b.key, pr[0], pr[1], r, pr[2]))
        hazy = self.hazy_sky()
        for b in order:
            if hazy:
                break             # タイタンの地面からは、もやで空の天体は見えない
            if far and b.key != "sun":
                continue          # 太陽系から遠く離れると惑星は太陽に重なるので出さない
            if self.ground and (b.key == self.ground_body or not self._above(rel[b.key], margin=0.01)):
                continue          # 地平線の下の天体は見えない
            if self._is_small(b.key) and (self.ground or not self.show_small or self._unfocused(b.key)):
                continue          # 小天体は暗いので、地上からは出さない
            if self.sat_hidden(b.key):
                continue
            if self.ground and b.key in sats.BY_KEY and not sats.is_major(sats.BY_KEY[b.key]) \
                    and b.parent in ("jupiter", "saturn"):
                continue          # 地上からは見えない小さな衛星の名前は出さない
            pr = self._project(rel[b.key], viewproj, w, h)
            if pr is None:
                continue
            x, y, depth = pr
            rad_px = self.display_radius(b.key) / depth * focal
            if any(k != b.key and dd < depth and math.hypot(x - dx, y - dy) < dr * 0.97
                   for k, dx, dy, dr, dd in discs):
                continue          # 手前の天体の後ろにかくれている
            self._screen[b.key] = (x, y, rad_px)
            if not (-50 < x < w + 50 and -50 < y < h + 50):
                continue
            col = QColor.fromRgbF(*b.color)
            if rad_px < 2.5 and b.key != "sun":
                # 小さすぎて見えない天体は点で示す。衛星が惑星に重なるときは省く
                if b.parent not in ("sun", "") and b.parent in self._screen:
                    ex, ey, er = self._screen[b.parent]
                    if math.hypot(ex - x, ey - y) < max(4.0, er):
                        continue
                sf = self.shadow_factor(b.key)
                if sf > 0.03:
                    c2 = QColor(col)
                    c2.setAlphaF(max(0.0, min(1.0, sf)))
                    painter.setPen(Qt.NoPen)
                    painter.setBrush(c2)
                    painter.drawEllipse(QPointF(x, y), 2.6, 2.6)
            if not self.show_labels:
                continue
            if self.shadow_factor(b.key) < 0.5:
                # 食：衛星が惑星の影に入って見えなくなっている
                nm = (f"{b.name} (in {tr(BY_KEY[b.parent].name)}'s shadow)" if EN_MODE
                      else f"{b.name}（{BY_KEY[b.parent].name}の影の中）")
                off = 8
                rect = fm.boundingRect(nm).translated(int(x + off), int(y - 2)).adjusted(-3, -2, 3, 2)
                if not any(rect.intersects(r) for r in placed):
                    placed.append(rect)
                    painter.setPen(QPen(QColor(170, 170, 190), 1.0, Qt.DotLine))
                    painter.setBrush(Qt.NoBrush)
                    painter.drawEllipse(QPointF(x, y), 4.0, 4.0)
                    painter.setPen(QColor(170, 170, 190))
                    painter.drawText(QPointF(x + off, y - 2), nm)
                continue
            off = max(rad_px * 0.75, 4.0) + 4
            rect = fm.boundingRect(b.name).translated(int(x + off), int(y - off * 0.3)).adjusted(-3, -2, 3, 2)
            if any(rect.intersects(r) for r in placed):
                continue
            placed.append(rect)
            painter.setPen(QPen(QColor(0, 0, 0, 180)))
            painter.drawText(QPointF(x + off + 1, y - off * 0.3 + 1), b.name)
            painter.setPen(QPen(col.lighter(130) if b.key == self.target else col))
            painter.drawText(QPointF(x + off, y - off * 0.3), b.name if not far else tr("太陽（太陽系）"))

        # 大きな天体の円の中には、ほかの名前（星・彗星など）を置かない
        for _k, dx, dy, dr, _dd in discs:
            if dr > 20 and not (self.ground and _k == self.ground_body):
                if not all(math.isfinite(v_) for v_ in (dx, dy, dr)):
                    continue
                a = min(dr * 0.7, 1e5)                   # とても近い天体は円が画面よりずっと大きい
                cx_, cy_ = max(-1e5, min(1e5, dx)), max(-1e5, min(1e5, dy))
                placed.append(QRect(int(cx_ - a), int(cy_ - a), int(2 * a), int(2 * a)))
        if self.ground:
            self._draw_trails(painter, viewproj, w, h)
            self._draw_compass(painter, viewproj, w, h, placed, fm)
            self._draw_peaks(painter, viewproj, w, h, placed)
        else:
            self._draw_neb_labels(painter, viewproj, w, h, placed, fm, focal)
            self._draw_galaxy_labels(painter, viewproj, w, h, placed, fm, focal)
        if self.show_cmb and getattr(self, "_sun_far", 0) > cosmos.CMB_AU * 1.05:
            top = rel["sun"] + self._basis[1] * cosmos.CMB_AU
            pr = self._project(top, viewproj, w, h)
            if pr:
                painter.setPen(QPen(QColor(255, 200, 150)))
                rect = fm.boundingRect(tr("宇宙マイクロ波背景放射（観測できる宇宙の果て・模式図）"))
                rect.moveCenter(QPointF(pr[0], pr[1] - 14).toPoint())
                painter.drawText(rect, Qt.AlignCenter, tr("宇宙マイクロ波背景放射（観測できる宇宙の果て・模式図）"))
                placed.append(rect)
        if self.show_small and not far:
            self._draw_comet_tails(painter, rel, viewproj, w, h)
        if self.show_craft and not self.ground and getattr(self, "_sun_far", 0) < 2e5:
            self._draw_craft(painter, viewproj, w, h, placed, fm)
        if self.is_minor(self.target):
            self._draw_minor_marker(painter, viewproj, w, h, placed, fm)
        self._draw_exo_planets(painter, viewproj, w, h, placed, fm)
        self._draw_exo_markers(painter, viewproj, w, h, placed, fm)
        self._draw_sky_labels(painter, viewproj, w, h, placed, fm)
        self._draw_meteors(painter, viewproj, w, h, placed, fm)
        self._draw_artsats(painter, viewproj, w, h, placed, fm)
        clean_dome = self.dome and self.recording          # ドームマスターの動画には、画面のすみの案内を入れない
        if not clean_dome:
            self._draw_scale(painter, w, h)
        self.draw_perigee_marks(painter, rel, viewproj, w, h)
        self.draw_dust_stream(painter, rel, viewproj, w, h)
        self.draw_sun_tool(painter, rel, viewproj, w, h)
        self._draw_scope_mask(painter, w, h)
        self.draw_compare(painter, w, h)          # 望遠鏡の丸い枠で文字が切れないよう、枠のあとに
        self._draw_lift_hud(painter, w, h)
        if not clean_dome:
            self._draw_eflight_hud(painter, w, h)
        self._draw_note(painter, w, h)
        if self.text_in_video:
            self._draw_telop(painter, w, h)
            self._draw_subtitle(painter, w, h)
        else:
            self._telop_follow()                     # 表は流し続ける（字幕ファイルに書くため）
        painter.end()

    def _draw_craft(self, painter, viewproj, w, h, placed, fm):
        """探査機の現在位置（ひし形の印と名前）。"""
        for sc in crafts.SPACECRAFT:
            p = crafts.position(sc, self.jd)
            if p is None:
                continue
            pr = self._project(p - self._eye, viewproj, w, h)
            if not pr or not (0 < pr[0] < w and 0 < pr[1] < h):
                continue
            x, y, _ = pr
            self._screen[sc.key] = (x, y, 6.0)
            col = QColor.fromRgbF(*sc.color)
            painter.setPen(QPen(col, 1.5))
            painter.setBrush(col.darker(150))
            painter.drawPolygon([QPointF(x, y - 5), QPointF(x + 5, y), QPointF(x, y + 5), QPointF(x - 5, y)])
            rect = fm.boundingRect(sc.name).translated(int(x + 9), int(y + 4))
            if any(rect.intersects(r) for r in placed):
                continue
            placed.append(rect)
            painter.drawText(QPointF(x + 9, y + 4), sc.name)

    def _draw_minor_marker(self, painter, viewproj, w, h, placed, fm):
        """選んでいる小惑星・彗星の印（丸と名前）。"""
        i = int(self.target[3:])
        pr = self._project(self.mp.position(i, self.jd) - self._eye, viewproj, w, h)
        if not pr or not (0 < pr[0] < w and 0 < pr[1] < h):
            return
        x, y, _ = pr
        col = QColor.fromRgbF(*mpl.KINDS[int(self.mp.kind[i])][2])
        painter.setPen(QPen(col, 1.5))
        painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(QPointF(x, y), 7, 7)
        name = self.mp.name(i)
        rect = fm.boundingRect(name).translated(int(x + 11), int(y + 4))
        if any(rect.intersects(r) for r in placed):
            return            # 同じ天体の名前がもう出ているとき（ハレー彗星など）
        placed.append(rect)
        painter.drawText(QPointF(x + 11, y + 4), name)

    @staticmethod
    def _is_small(key: str) -> bool:
        return key == "pluto" or key in sbs.BY_KEY

    def _draw_comet_tails(self, painter, rel, viewproj, w, h):
        """彗星の尾。まっすぐ太陽と反対へのびる青いイオンの尾と、軌道の後ろへ曲がる白っぽいちりの尾。
        太陽に近いほど長く明るい。"""
        from PySide6.QtGui import QLinearGradient
        for sb in sbs.SMALL_BODIES:
            if sb.kind != "comet":
                continue
            pos = self.positions[sb.key]
            r = float(np.linalg.norm(pos))
            if r > 4.0:
                continue
            if self.ground and not self._above(rel[sb.key]):
                continue                                    # 地平線の下の彗星は見えない
            k = min(1.0, (4.0 - r) / 3.0)
            if self.ground:
                k *= self._night                            # 地上からは、空が暗いときだけ
                if k < 0.02:
                    continue
            anti = pos / r
            vel = pos - sbs.position(sb, self.jd - 1.0)
            vel = vel / max(float(np.linalg.norm(vel)), 1e-12)
            length = min(0.6, 0.15 / max(r * r, 0.05)) * (0.4 + 0.6 * k)
            p0 = self._project(rel[sb.key], viewproj, w, h)
            if not p0:
                continue
            # ちりの尾：太陽と反対から、進む向きの後ろへ曲がっていく扇
            pts_l, pts_r = [], []
            ok = True
            for i_ in range(9):
                t_ = i_ / 8.0
                d_ = anti * (1.0 - 0.45 * t_ * t_) - vel * 0.45 * t_ * t_
                d_ /= np.linalg.norm(d_)
                side = np.cross(d_, np.cross(anti, vel) + 1e-12)
                side /= max(np.linalg.norm(side), 1e-12)
                c_ = rel[sb.key] + d_ * length * t_
                wdt = length * (0.02 + 0.16 * t_)
                a_ = self._project(c_ + side * wdt, viewproj, w, h)
                b_ = self._project(c_ - side * wdt, viewproj, w, h)
                if not a_ or not b_:
                    ok = False
                    break
                pts_l.append(QPointF(a_[0], a_[1]))
                pts_r.append(QPointF(b_[0], b_[1]))
            p1 = self._project(rel[sb.key] + anti * length * 1.3, viewproj, w, h)
            if ok and p1:
                end = QPointF((pts_l[-1].x() + pts_r[-1].x()) / 2, (pts_l[-1].y() + pts_r[-1].y()) / 2)
                grad = QLinearGradient(QPointF(p0[0], p0[1]), end)
                grad.setColorAt(0.0, QColor(255, 245, 225, int(170 * k)))
                grad.setColorAt(0.4, QColor(250, 235, 210, int(70 * k)))
                grad.setColorAt(1.0, QColor(240, 225, 200, 0))
                painter.setPen(Qt.NoPen)
                painter.setBrush(grad)
                painter.drawPolygon(QPolygonF(pts_l + pts_r[::-1]))
                # イオンの尾：細くまっすぐ、青く
                g2 = QLinearGradient(QPointF(p0[0], p0[1]), QPointF(p1[0], p1[1]))
                g2.setColorAt(0.0, QColor(150, 200, 255, int(200 * k)))
                g2.setColorAt(1.0, QColor(90, 150, 255, 0))
                painter.setPen(QPen(g2, 1.5 + 2.5 * k, Qt.SolidLine, Qt.RoundCap))
                painter.drawLine(QPointF(p0[0], p0[1]), QPointF(p1[0], p1[1]))
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(230, 240, 255, int(170 * k)))
            painter.drawEllipse(QPointF(p0[0], p0[1]), 3 + 2 * k, 3 + 2 * k)

    def _above(self, direction, margin=0.0) -> bool:
        """地上モードで、その方向が地平線（風景があれば、山や建物）より上か。"""
        if not self.ground or self.airless:
            return True                 # 大気なしでは地面がないので、地平線の下も見える
        d = np.asarray(direction, dtype=np.float64)
        d = d / max(float(np.linalg.norm(d)), 1e-30)
        sn = float(np.dot(d, self._gframe[0]))
        if self.ground_body != "earth":
            zen, north, east = self._gframe
            az = math.degrees(math.atan2(float(np.dot(d, east)), float(np.dot(d, north))))
            alt = math.degrees(math.asin(max(-1.0, min(1.0, sn))))
            hz = self.terrain_horizon(az)
            return alt > (hz if hz is not None else -math.degrees(margin)) - math.degrees(margin)
        if self.landscape is None:
            return sn > -margin
        zen, north, east = self._gframe
        az = math.degrees(math.atan2(float(np.dot(d, east)), float(np.dot(d, north))))
        alt = math.degrees(math.asin(max(-1.0, min(1.0, sn))))
        if self.show_atmosphere:
            alt += 1.02 / math.tan(math.radians(max(alt, -1.5) + 10.3 / (max(alt, -1.5) + 5.11))) / 60.0 if alt > -3 else 0.0
        return alt > max(self.landscape.height_at(az), -math.degrees(margin))

    TRAIL_KEYS = ("mercury", "venus", "mars", "jupiter", "saturn", "uranus", "neptune", "moon")

    def clear_trails(self):
        self._trails = {}
        self._trail_jd = None
        self.update()

    def _record_trails(self):
        """地球から見た惑星・月の方向を記録する（星座の中を動いていく通り道）。"""
        if not (self.ground and self.show_trails):
            return
        last = self._trail_jd
        if last is not None and (abs(self.jd - last) > 45 or self.jd < last - 0.5):
            # 日付を大きく変えた・時間を戻したら、跡を消してやり直す（戻った線が「くの字」に残らないように）
            self._trails = {}
            last = None
        if last is not None and abs(self.jd - last) < 0.5:
            return
        earth = self.positions[self.ground_body]
        keys = [k for k in self.TRAIL_KEYS if k != self.ground_body] + (["earth"] if self.ground_body != "earth" else [])
        for k in keys:
            d = self.display_pos(k) - earth
            pts = self._trails.setdefault(k, [])
            pts.append(d / np.linalg.norm(d))
            if len(pts) > 1500:
                del pts[0]
        self._trail_jd = self.jd

    def _draw_trails(self, painter, viewproj, w, h):
        if not (self.ground and self.show_trails and self._trails) or self.scope is not None:
            return                                   # 望遠鏡の中では出さない（拡大すると長い線になって邪魔）
        for k, pts in self._trails.items():
            if len(pts) < 2:
                continue
            col = QColor.fromRgbF(*BY_KEY[k].color)
            col.setAlpha(170)
            painter.setPen(QPen(col, 1.4))
            prev = None
            for d in pts:
                pr = self._sky_xy(d, viewproj, w, h) if self._above(d) else None
                if pr and prev and k != "moon" and abs(pr[0] - prev[0]) < w / 4 and abs(pr[1] - prev[1]) < h / 4:
                    painter.drawLine(QPointF(prev[0], prev[1]), QPointF(pr[0], pr[1]))
                elif pr and k == "moon":
                    painter.drawEllipse(QPointF(pr[0], pr[1]), 1.6, 1.6)
                prev = pr

    def set_peaks(self, peaks):
        self.peaks = list(peaks or [])
        self._peak_vis = ([], None, 0.0)
        self.update()

    def _visible_peaks(self):
        """見えている山（地形が読みこまれるにつれて変わるので、ときどき計算しなおす）。"""
        import time as _time
        if not (self.peaks and self.ground and self.ground_body == "earth" and not self.airless):
            return []
        et = self._et if self._et_active() else None
        patches = (et["near"], et["far"], et["coarse"]) if et else ()
        st = self.terrain_status() if et else None
        key = (round(self.lat, 4), round(self.lon, 4), round(self.eye_height_km(), 3),
               tuple(id(p) for p in patches), st and round(min(st[0], st[1]), 2))
        vis, old_key, when = self._peak_vis
        now = _time.monotonic()
        if key != old_key and (old_key is None or now - when > 1.0):
            try:
                vis = peaklabels.visible(self.peaks, self.lat, self.lon, self.eye_height_km(), patches)
            except Exception:  # noqa: BLE001  地形の読みこみ途中などで失敗しても、名前を出さないだけにする
                vis = []
            self._peak_vis = (vis, key, now)
        return vis

    def _draw_peaks(self, painter, viewproj, w, h, placed):
        """地平線の山の名前（高い山から順に、重ならないように）。"""
        vis = self._visible_peaks()
        if not vis:
            return
        font = painter.font()
        small = QFont(font)
        small.setPointSizeF(max(8.0, font.pointSizeF() * 0.95))
        painter.setFont(small)
        fmp = painter.fontMetrics()
        shown = 0
        for az, alt, name, ele, _km in vis:
            d = self._ground_dir(math.radians(az), math.radians(alt))
            pr = self._sky_xy(d, viewproj, w, h)
            if not pr or not (0 < pr[0] < w and 0 < pr[1] < h):
                continue
            label = f"{name} {int(round(ele))}m" if ele > 0 else name
            rect = fmp.boundingRect(label)
            rect.moveCenter(QPointF(pr[0], pr[1] - 26).toPoint())
            if any(rect.adjusted(-3, -2, 3, 2).intersects(r) for r in placed):
                continue
            painter.setPen(QPen(QColor(255, 255, 255, 150), 1.0))
            painter.drawLine(QPointF(pr[0], pr[1] - 3), QPointF(pr[0], pr[1] - 17))
            painter.setPen(QColor(0, 0, 0, 170))
            painter.drawText(rect.translated(1, 1), Qt.AlignCenter, label)
            painter.setPen(QColor(235, 245, 225))
            painter.drawText(rect, Qt.AlignCenter, label)
            placed.append(rect)
            shown += 1
            if shown >= 40:
                break
        painter.setFont(font)

    def _draw_compass(self, painter, viewproj, w, h, placed, fm):
        """地平線上の方角（北・東・南・西など）。"""
        zen, north, east = self._gframe
        if self.airless:
            # 地面がないので、地平線を細い線で引く
            painter.setPen(QPen(QColor(120, 160, 110, 170), 1.2))
            prev = None
            for k in range(0, 361, 2):
                a = math.radians(k)
                pr = self._sky_xy(math.cos(a) * north + math.sin(a) * east, viewproj, w, h)
                if pr and prev and abs(pr[0] - prev[0]) < w and abs(pr[1] - prev[1]) < h:
                    painter.drawLine(QPointF(prev[0], prev[1]), QPointF(pr[0], pr[1]))
                prev = pr
        font = painter.font()
        big = QFont(font)
        big.setPointSizeF(font.pointSizeF() * 1.4)
        big.setBold(True)
        names = [(tr("北"), 0), (tr("北東"), 45), (tr("東"), 90), (tr("南東"), 135), (tr("南"), 180), (tr("南西"), 225),
                 (tr("西"), 270), (tr("北西"), 315)]
        for name, az in names:
            a = math.radians(az)
            d = math.cos(a) * north + math.sin(a) * east
            if self._dome_on:
                d = d * math.cos(math.radians(6)) + zen * math.sin(math.radians(6))   # ドームの縁の少し内側に
            pr = self._sky_xy(d, viewproj, w, h)
            if not pr or not (0 < pr[0] < w and 0 < pr[1] < h + 40):
                continue
            main = len(name) == 1
            painter.setFont(big if main else font)
            painter.setPen(QPen(QColor(255, 120, 90) if name == tr("北") else QColor(230, 200, 140)))
            rect = painter.fontMetrics().boundingRect(name)
            rect.moveCenter(QPointF(pr[0], pr[1] if self._dome_on else min(pr[1] + 18, h - 12)).toPoint())
            painter.drawText(rect, Qt.AlignCenter, name)
            placed.append(rect)
        painter.setFont(font)

    def _draw_galaxy_labels(self, painter, viewproj, w, h, placed, fm, focal):
        if not self.show_galaxies or self._sun_far < 30 * LY_AU:
            return
        eye = self._eye
        self._draw_catalog_labels(painter, viewproj, w, h, placed, fm, focal)
        for g in gx.GALAXIES:
            c = g.center - eye
            d = float(np.linalg.norm(c))
            if d < g.radius_kpc * gx.KPC_AU * 0.6:
                continue          # 銀河の中にいるときは名前を出さない
            if g.kind == "milkyway" and self._sun_far < 300 * LY_AU:
                continue
            pr = self._project(c, viewproj, w, h)
            if not pr:
                continue
            x, y, _ = pr
            r_px = g.radius_kpc * gx.KPC_AU / d * focal
            self._screen[g.key] = (x, y, max(r_px, 6.0))
            if not (0 < x < w and 0 < y < h):
                continue
            rect = fm.boundingRect(g.name)
            ty = y + min(r_px, h * 0.4) * 0.55 + 14
            rect.moveCenter(QPointF(x, ty).toPoint())
            if any(rect.intersects(r) for r in placed):
                continue
            placed.append(rect)
            painter.setPen(QPen(QColor(0, 0, 0, 180)))
            painter.drawText(rect.translated(1, 1), Qt.AlignCenter, g.name)
            painter.setPen(QPen(QColor(235, 200, 255) if g.key == self.target else QColor(200, 170, 235)))
            painter.drawText(rect, Qt.AlignCenter, g.name)

    def _catalog_screen(self, viewproj, w, h):
        """カタログの銀河の画面上の位置 (x, y, 見かけの半径px, 見えているか)。"""
        rel = self.gcat.center - self._eye
        d = np.maximum(np.linalg.norm(rel, axis=1), 1.0)
        x, y, _, ok = self._to_screen(rel, viewproj, w, h)
        focal = h / (2 * math.tan(math.radians(self._fov) / 2))
        return x, y, self.gcat.radius / d * focal, ok & (x > 0) & (x < w) & (y > 0) & (y < h)

    def _draw_catalog_labels(self, painter, viewproj, w, h, placed, fm, focal):
        x, y, rpx, vis = self._catalog_screen(viewproj, w, h)
        # 見かけの大きい順に、メシエ番号か通称のある銀河・大きく見える銀河に名前を付ける
        cand = np.nonzero(vis & ((rpx > 25) | ((self.gcat.messier != "") & (rpx > 2))
                                 | ((self.gcat.common != "") & (rpx > 6))))[0]
        cand = cand[np.argsort(-rpx[cand])][:40]
        painter.setPen(QPen(QColor(185, 160, 220)))
        for i in cand:
            name = self.gcat.label(int(i))
            rect = fm.boundingRect(name)
            rect.moveCenter(QPointF(x[i], y[i] + min(rpx[i], h * 0.3) * 0.6 + 12).toPoint())
            if any(rect.intersects(r) for r in placed):
                continue
            placed.append(rect)
            painter.drawText(rect, Qt.AlignCenter, name)

    def pick_catalog_galaxy(self, px, py) -> int:
        if not self.show_galaxies or getattr(self, "_viewproj", None) is None:
            return -1
        x, y, rpx, vis = self._catalog_screen(self._viewproj, self.width(), self.height())
        dist = np.hypot(x - px, y - py)
        hit = np.nonzero(vis & (dist < np.maximum(rpx, 10.0)))[0]
        if len(hit) == 0:
            return -1
        return int(hit[np.argmax(rpx[hit])])

    def _draw_scale(self, painter, w, h):
        """画面の横幅がどれくらいの長さかを左下に出す。"""
        ep = self.stars.epoch
        if ep != 0.0:
            y = abs(ep)
            if EN_MODE:
                txt = f"Star positions: {y:,.0f} years {'from now' if ep > 0 else 'ago'}"
            else:
                txt = f"星の位置：{y:,.0f} 年{'後' if ep > 0 else '前'}"
            f0 = painter.font()
            f1 = QFont(f0)
            f1.setPointSizeF(f0.pointSizeF() * 1.4)
            f1.setBold(True)
            painter.setFont(f1)
            painter.setPen(QPen(QColor(255, 200, 120)))
            painter.drawText(QPointF(12, h - 40), txt)
            painter.setFont(f0)
        if self.ground:
            alt = math.degrees(self.g_alt)
            az = math.degrees(self.g_az) % 360
            dirs = [tr("北"), tr("北北東"), tr("北東"), tr("東北東"), tr("東"), tr("東南東"), tr("南東"), tr("南南東"),
                    tr("南"), tr("南南西"), tr("南西"), tr("西南西"), tr("西"), tr("西北西"), tr("北西"), tr("北北西")]
            fov = f"{self.g_fov:.0f}" if self.g_fov >= 10 else f"{self.g_fov:.2g}"
            txt = trx(f"{self.ground_place_name()}　見ている方向: {dirs[int((az + 11.25) // 22.5) % 16]}"
                      f"（方位 {az:.0f}°・高度 {alt:.0f}°）　視野 {fov}°")
            painter.setPen(QPen(QColor(200, 205, 215)))
            painter.drawText(QPointF(12, h - 12), txt)
            return
        width_au = 2 * self.dist * math.tan(math.radians(self._fov) / 2) * w / h
        painter.setPen(QPen(QColor(170, 180, 200)))
        painter.drawText(QPointF(12, h - 12), tr("画面の横幅 約 ") + format_length(width_au))

    def _draw_artsats(self, painter, viewproj, w, h, placed, fm):
        """人工衛星（宇宙から見るときは地球のまわりに、地上から見るときは空に）。"""
        if not self.artsats or not self.show_artsat or (self.ground and self.ground_body != "earth"):
            return
        earth = self.positions["earth"]
        eye = self._eye
        if self.ground:
            dark = self._night > 0.5
            off, zen, north, east = self._obs_frame()
            for i, s in enumerate(self.artsats):
                if not artsat.usable(s, self.jd):
                    continue
                try:
                    alt, az, lit = artsat.topo(s, self.jd, self.lat, self.lon)
                except ValueError:
                    continue
                if alt <= 0:
                    continue
                a, z = math.radians(alt), math.radians(az)
                d = zen * math.sin(a) + (north * math.cos(z) + east * math.sin(z)) * math.cos(a)
                pr = self._sky_xy(d, viewproj, w, h)
                if not pr or not (0 < pr[0] < w and 0 < pr[1] < h):
                    continue
                bright = lit and dark
                if not bright and not s.featured:
                    continue
                col = QColor(255, 255, 240) if bright else QColor(150, 150, 150, 160)
                painter.setPen(Qt.NoPen)
                painter.setBrush(col)
                rr = 3.2 if (bright and s.featured) else 2.0
                painter.drawEllipse(QPointF(pr[0], pr[1]), rr, rr)
                self._screen[f"s:{i}"] = (pr[0], pr[1], 8.0)
                if s.featured:
                    painter.setPen(QPen(QColor(150, 230, 255) if bright else QColor(140, 150, 160)))
                    txt = s.ja + ("" if bright else tr("（影の中・明るい空で見えない）"))
                    painter.drawText(QPointF(pr[0] + 8, pr[1] - 6), txt)
            return
        # 宇宙から：地球の近く（約60万km以内）にいるときだけ
        if np.linalg.norm(eye - earth) > 0.004:
            return
        er = self.display_radius("earth")
        tgt = int(self.target[2:]) if self.is_artsat(self.target) else -1
        if tgt >= 0:
            # 選んでいる衛星の軌道（1周ぶん）
            pts = artsat.orbit_path(self.artsats[tgt], self.jd, 90) if artsat.usable(self.artsats[tgt], self.jd) else []
            prev = None
            painter.setPen(QPen(QColor(120, 220, 255, 150), 1.2))
            for o in pts:
                q = self._project(earth + o - eye, viewproj, w, h)
                if q and prev and not self._behind_earth(earth + o, earth, er):
                    painter.drawLine(QPointF(prev[0], prev[1]), QPointF(q[0], q[1]))
                prev = q if (q and not self._behind_earth(earth + o, earth, er)) else None
        for i, s in enumerate(self.artsats):
            if not artsat.usable(s, self.jd):
                continue
            pos = earth + artsat.offset(s, self.jd)
            if self._behind_earth(pos, earth, er):
                continue
            pr = self._project(pos - eye, viewproj, w, h)
            if not pr or not (0 < pr[0] < w and 0 < pr[1] < h):
                continue
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(255, 255, 255) if s.featured else QColor(170, 170, 190))
            painter.drawEllipse(QPointF(pr[0], pr[1]), 3.0 if s.featured else 1.8, 3.0 if s.featured else 1.8)
            if s.featured:
                self._screen[f"s:{i}"] = (pr[0], pr[1], 8.0)
                painter.setPen(QPen(QColor(150, 230, 255)))
                painter.drawText(QPointF(pr[0] + 8, pr[1] - 6), s.ja)

    def _behind_earth(self, pos, earth, er) -> bool:
        """カメラから見て、その点が地球の向こう側にかくれているか。"""
        eye = self._eye
        d = pos - eye
        L = float(np.linalg.norm(d))
        if L <= 0:
            return False
        u = d / L
        t = float(np.dot(earth - eye, u))
        if t <= 0 or t >= L:
            return False
        return float(np.linalg.norm(eye + u * t - earth)) < er

    METEOR_BOOST = 10.0       # 流れる数は実際の何倍に増やして見せるか
    meteor_storm = False      # 流星の大出現（さらに30倍に）
    METEOR_LINGER = 8.0       # 大出現のとき、流れたあとの光跡を残す秒数

    def active_showers(self):
        """いま活動している流星群と、その強さ（極大=1）。"""
        p = self.positions["earth"]
        lam = math.degrees(math.atan2(-p[1], -p[0])) % 360.0
        out = []
        for sh in ev.SHOWERS:
            days = (((lam - sh.lam + 180.0) % 360.0) - 180.0) / 0.9856
            a = math.exp(-math.log(3) * (days / sh.width) ** 2)
            if a > 0.03:
                out.append((sh, a))
        return out

    def _draw_meteors(self, painter, viewproj, w, h, placed, fm):
        """地上モードで、活動中の流星群の放射点と、流れる流星。"""
        self._meteor_live = False
        if not self.ground or not self.show_meteors or self.ground_body != "earth":
            self._meteors = []
            return
        zen = self._gframe[0]
        now = time.monotonic()
        dt = min(0.2, now - getattr(self, "_meteor_t", now))
        self._meteor_t = now
        rng = self._meteor_rng
        dark = self._night
        for sh, act in self.active_showers():
            r = ev.radiant_vector(sh)
            alt = float(np.dot(r, zen))
            # 放射点の印
            if alt > 0:
                pr = self._sky_xy(r, viewproj, w, h)
                if pr and 0 < pr[0] < w and 0 < pr[1] < h:
                    painter.setPen(QPen(QColor(255, 210, 120, 200), 1.2))
                    x, y = pr[0], pr[1]
                    painter.drawLine(QPointF(x - 7, y), QPointF(x + 7, y))
                    painter.drawLine(QPointF(x, y - 7), QPointF(x, y + 7))
                    label = f"{sh.name} radiant" if EN_MODE else f"{sh.name}の放射点"
                    placed.append(fm.boundingRect(label).translated(int(x + 10), int(y - 6)))
                    painter.drawText(QPointF(x + 10, y - 6), label)
            if alt <= 0 or dark < 0.5:
                continue
            # 1秒あたりに流す数（実際の数 × METEOR_BOOST）
            rate = sh.zhr * act * alt * dark * self.METEOR_BOOST * (30.0 if self.meteor_storm else 1.0) / 3600.0
            self._meteor_live = True
            n = rng.poisson(rate * dt)
            for _ in range(n):
                # 放射点から 15〜80度はなれたところで光り、放射点から遠ざかる向きに流れる
                rho = math.radians(rng.uniform(15, 80))
                t = rng.normal(0, 1, 3)
                t -= np.dot(t, r) * r
                t /= np.linalg.norm(t)
                start = r * math.cos(rho) + t * math.sin(rho)
                if float(np.dot(start, zen)) < 0.05:
                    continue
                length = math.radians(rng.uniform(4, 18) * (0.6 + 0.4 * 66 / max(sh.speed, 20)))
                dur = rng.uniform(0.25, 0.8) * (60 / sh.speed) ** 0.5
                self._meteors.append({"r": r, "t": t, "rho": rho, "len": length, "t0": now, "dur": dur,
                                      "b": rng.uniform(0.4, 1.0)})
        if self._meteors:
            self._meteor_live = True
        keep = []
        linger = self.METEOR_LINGER if self.meteor_storm else 0.0
        for m in self._meteors:
            k = (now - m["t0"]) / m["dur"]
            if k > 1.0:
                # 大出現のときは、流れたあとも光跡をしばらく残す（ひと晩を重ねた写真のように）
                left = 1.0 - (now - m["t0"] - m["dur"]) / linger if linger > 0 else 0.0
                if left <= 0.0:
                    continue
                keep.append(m)
                d1 = m["r"] * math.cos(m["rho"] + m["len"]) + m["t"] * math.sin(m["rho"] + m["len"])
                d0 = m["r"] * math.cos(m["rho"]) + m["t"] * math.sin(m["rho"])
                p1, p0 = self._sky_xy(d1, viewproj, w, h), self._sky_xy(d0, viewproj, w, h)
                if p1 and p0:
                    painter.setPen(QPen(QColor(255, 250, 230, int(150 * left * m["b"])), 1.2))
                    painter.drawLine(QPointF(p0[0], p0[1]), QPointF(p1[0], p1[1]))
                continue
            keep.append(m)
            head = m["rho"] + m["len"] * k
            tail = m["rho"] + m["len"] * max(0.0, k - 0.45)
            d1 = m["r"] * math.cos(head) + m["t"] * math.sin(head)
            d0 = m["r"] * math.cos(tail) + m["t"] * math.sin(tail)
            p1, p0 = self._sky_xy(d1, viewproj, w, h), self._sky_xy(d0, viewproj, w, h)
            if not p1 or not p0:
                continue
            fade = math.sin(math.pi * min(1.0, k)) * m["b"]
            grad = QLinearGradient(QPointF(p0[0], p0[1]), QPointF(p1[0], p1[1]))
            grad.setColorAt(0.0, QColor(255, 255, 255, 0))
            grad.setColorAt(1.0, QColor(255, 250, 230, int(255 * fade)))
            painter.setPen(QPen(QBrush(grad), 1.6 + 1.2 * m["b"]))
            painter.drawLine(QPointF(p0[0], p0[1]), QPointF(p1[0], p1[1]))
        self._meteors = keep

    def _sky_xy(self, direction, viewproj, w, h):
        return self._project(direction * 1000.0, viewproj, w, h)

    def _draw_sky_labels(self, painter, viewproj, w, h, placed, fm):
        cat = self.stars
        eye = self._eye

        def star_dir(i):
            v = cat.pos_pc[i] * 206264.806 - eye
            return v / np.linalg.norm(v)

        def star_mag(i):
            v = cat.pos_pc[i] * 206264.806 - eye
            return cat.mag[i] + 5 * math.log10(max(np.linalg.norm(v), 1.0) / max(cat.dist_pc[i] * 206264.806, 1.0))

        # 選んだ星の印
        if self.selected_star >= 0 and self.show_stars and self._above(star_dir(self.selected_star)):
            pr = self._sky_xy(star_dir(self.selected_star), viewproj, w, h)
            if pr:
                if self.show_marker:
                    self._draw_reticle(painter, pr[0], pr[1], 13)
                else:
                    painter.setPen(QPen(QColor(120, 220, 255), 1.4))
                    painter.setBrush(Qt.NoBrush)
                    painter.drawEllipse(QPointF(pr[0], pr[1]), 9, 9)
        # 地上から見ている天体（「見る天体」・台本の「向く 木星」など）の印
        if (self.show_marker and self.ground and self.target in BY_KEY and self.target not in (self.ground_body, "sun")
                and self.scope is None):
            off, zen, north, east = self._obs_frame()
            d = self.display_pos(self.target) - (self.positions[self.ground_body] + off)
            dist = float(np.linalg.norm(d))
            if dist > 0 and self._above(d / dist):
                pr = self._sky_xy(d / dist, viewproj, w, h)
                if pr and 0 <= pr[0] <= w and 0 <= pr[1] <= h:
                    ang = math.atan(BY_KEY[self.target].radius_km / astro.AU_KM / dist)    # 見かけの半径
                    px = ang / math.radians(max(self._fov, 1e-3)) * h
                    if px < h * 0.03:              # 大きく見えているときは、印がなくても分かるので出さない（月食の月など）
                        self._draw_reticle(painter, pr[0], pr[1], max(13.0, px * 1.25 + 6))
        # 星座名
        con_k = self._con_fade * (self._night if self.ground else 1.0)
        self._con_screen = []
        if self.show_con_names and con_k > 0.05:
            font = painter.font()
            for ci, c in sorted(enumerate(cat.constellations), key=lambda t: t[0] != self.selected_con):
                if not self._above(c.center):
                    continue
                pr = self._sky_xy(c.center, viewproj, w, h)
                if not pr or not (0 < pr[0] < w and 0 < pr[1] < h):
                    continue
                sel = ci == self.selected_con
                if sel:                                  # 指し示している星座は、名前を大きく
                    big = QFont(font)
                    big.setPointSizeF(font.pointSizeF() * 1.7)
                    big.setBold(True)
                    painter.setFont(big)
                    rect = QFontMetrics(big).boundingRect(c.name)
                else:
                    painter.setFont(font)
                    rect = fm.boundingRect(c.name)
                rect.moveCenter(QPointF(pr[0], pr[1]).toPoint())
                if not sel and any(rect.intersects(r) for r in placed):
                    continue
                placed.append(rect)
                self._con_screen.append((rect.adjusted(-4, -4, 4, 4), ci))
                if sel:
                    painter.setPen(QPen(QColor(150, 210, 255, max(220, int(255 * con_k)))))
                else:
                    painter.setPen(QPen(QColor(80, 115, 180, int(190 * con_k))))
                painter.drawText(rect, Qt.AlignCenter, c.name)
            painter.setFont(font)
        # 星座絵の出典（地上の地形の出典を出すときは、そちらにまとめて書く）
        if self.show_con_art and con_k > 0.05 and not (self.ground and self.ground_body == "earth" and self._et_active()):
            fs = QFont(painter.font())
            fs.setPointSizeF(8.5)
            painter.save()
            painter.setFont(fs)
            painter.setPen(QColor(225, 232, 245, 170))
            painter.drawText(QRect(int(w * 0.3), h - 70, int(w * 0.7) - 12, 44),
                             int(Qt.AlignRight | Qt.AlignBottom), tr(CONART_CREDIT))
            painter.restore()
        # 星の名前（明るい順）
        if self.show_star_names and self.show_stars and self._sun_far < 40 * LY_AU:
            painter.setPen(QPen(QColor(200, 200, 170, 220)))
            far = self._sun_far > 3000.0
            for i in cat.labeled:
                if far and cat.dist_pc[i] > 99999:
                    continue
                if (star_mag(i) if far else cat.mag[i]) > self.limit_mag:
                    if far:
                        continue
                    break
                if self.ground and (self.hazy_sky() or not self._above(star_dir(i))
                                    or cat.mag[i] > self.limit_mag - (1.0 - self._night) * 7.0):
                    continue
                pr = self._sky_xy(star_dir(i), viewproj, w, h)
                if not pr or not (0 < pr[0] < w and 0 < pr[1] < h):
                    continue
                name = cat.short_name(i)
                behind = self._behind_disc(pr[0], pr[1])
                if behind:
                    # 星食：月の後ろにかくれている星。月が大きく見えているときだけ、うすく名前を出す
                    if behind != "moon" or self._screen["moon"][2] < 60:
                        continue
                    name = (f"{name} (behind the Moon)" if EN_MODE else f"{name}（月の後ろ）")
                    painter.save()
                    painter.setPen(QPen(QColor(255, 230, 170, 200), 1.0, Qt.DotLine))
                    painter.setBrush(Qt.NoBrush)
                    painter.drawEllipse(QPointF(pr[0], pr[1]), 4.5, 4.5)
                    painter.setPen(QColor(0, 0, 0, 170))
                    painter.drawText(QPointF(pr[0] + 7, pr[1] - 3), name)
                    painter.setPen(QColor(255, 230, 170, 220))
                    painter.drawText(QPointF(pr[0] + 6, pr[1] - 4), name)
                    painter.restore()
                    continue
                rect = fm.boundingRect(name).translated(int(pr[0] + 6), int(pr[1] - 4)).adjusted(-4, -2, 4, 2)
                if any(rect.intersects(r) for r in placed):
                    continue
                placed.append(rect)
                painter.drawText(QPointF(pr[0] + 6, pr[1] - 4), name)

    def _behind_disc(self, x, y):
        """画面のこの点が、月や惑星の円の内側（後ろ）なら、その天体の記号。地上から見ているときだけ。"""
        if not self.ground:
            return None
        for key, (dx, dy, dr) in self._screen.items():
            if key == self.ground_body or key == "sun" or dr < 3.0:
                continue
            if math.hypot(x - dx, y - dy) < dr * 0.995:
                return key
        return None

    def pick_star(self, x, y, radius=12.0) -> int:
        """画面上の位置に近い、いちばん明るい星を探す。"""
        vp = getattr(self, "_viewproj", None)
        if vp is None or not self.show_stars:
            return -1
        cat = self.stars
        rel = cat.pos_pc * 206264.806 - self._eye
        dist = np.maximum(np.linalg.norm(rel, axis=1), 1.0)
        app = cat.mag + 5 * np.log10(dist / np.maximum(cat.dist_pc * 206264.806, 1.0))
        vis = app <= self.limit_mag
        if self._sun_far > 3000.0:
            vis &= cat.dist_pc < 99999
        idx = np.nonzero(vis)[0]
        if len(idx) == 0:
            return -1
        d = rel[idx] / dist[idx, None] * 1000.0
        sx, sy, _, ok = self._to_screen(d, vp, self.width(), self.height())
        dist = np.hypot(sx - x, sy - y)
        dist[~ok] = 1e9
        near = np.nonzero(dist < radius)[0]
        if len(near) == 0:
            return -1
        return int(idx[near[np.argmin(app[idx[near]])]])   # 近くでいちばん明るい星

    # ---------------------------------------------------------- マウス・キー

    def mousePressEvent(self, e):
        if self._lift:
            self._finish_lift()
            return
        self.track_key = None            # 自分で向きを変えたら、追うのをやめる
        self._drag = (e.position(), e.button(), self.yaw, self.pitch, self.dist, self.g_az, self.g_alt,
                      self.g_fov)

    def mouseMoveEvent(self, e):
        if not self._drag:
            return
        p0, button, yaw0, pitch0, dist0, az0, alt0, fov0 = self._drag
        d = e.position() - p0
        if self.ground and self.dome:
            # ドーム：左右に動かすと、天頂を中心に空が回る（前にする方角が変わる）
            if button == Qt.LeftButton:
                self.g_az = az0 + d.x() * math.pi / max(self.height(), 1)
                self.update()
            return
        if self.ground and button in (Qt.RightButton, Qt.MiddleButton) and self._can_walk():
            # 右ボタン（中ボタン）でドラッグ：地面をつかんで動かすように、前後・左右へ移動する
            last = getattr(self, "_walk_last", None) or p0
            dd = e.position() - last
            self._walk_last = e.position()
            k = (self.g_agl_km + 0.03) * 2.0 * math.tan(math.radians(self.g_fov) / 2) / max(self.height(), 1) * 1.6
            self._walk(dd.y() * k, -dd.x() * k)
            return
        if self.ground:
            if button == Qt.LeftButton:
                # 画面をつかんで動かす感覚（視野が狭いほどゆっくり。望遠鏡の像が逆さなら、動かす向きも逆）
                k = math.radians(self.g_fov) / max(self.height(), 1)
                fx, fy = self._scope_flip()
                self.g_az = az0 - d.x() * k * fx
                self.g_alt = max(math.radians(-20), min(math.radians(90), alt0 + d.y() * k * fy))
            elif self.scope is not None:
                pass                  # 望遠鏡では、倍率は接眼レンズで決まる
            else:
                self.g_fov = max(0.1, min(120.0, fov0 * math.exp(d.y() * 0.01)))
            self.update()
            return
        if button == Qt.LeftButton:
            self.yaw = yaw0 - d.x() * 0.006
            self.pitch = max(-1.55, min(1.55, pitch0 + d.y() * 0.006))
        else:
            self._fly = None
            self.dist = min(MAX_DIST_AU, max(self._min_dist(self.target), dist0 * math.exp(d.y() * 0.01)))
        self.update()

    def mouseReleaseEvent(self, e):
        self._drag = None
        self._walk_last = None

    # ------------------------------------------------------------ 地上をマウスで動く（地形があるとき）
    def _can_walk(self) -> bool:
        return (self.ground and self.ground_body == "earth" and self._et_active() and not self.dome
                and self.scope is None and self.eflight is None)

    def _walk(self, fwd_km, right_km):
        """見ている向きを基準に、前へ fwd_km、右へ right_km 動く（高さは地面からの高さのまま）。"""
        az = self.g_az
        dn = fwd_km * math.cos(az) - right_km * math.sin(az)
        de = fwd_km * math.sin(az) + right_km * math.cos(az)
        self.lat = max(-89.9, min(89.9, self.lat + dn / 111.2))
        self.lon = (self.lon + de / (111.2 * max(math.cos(math.radians(self.lat)), 0.01)) + 180.0) % 360.0 - 180.0
        self._glide = None
        self.update()

    def tilt_to(self, deg, dur=2.5):
        """宇宙で、見下ろす角度（黄道の面からの高さ）を、なめらかに変える（台本の「傾ける」）。"""
        self._tilt = (self.pitch, math.radians(max(-89.0, min(89.0, deg))), self.now(), dur)

    def _tilt_step(self):
        g = getattr(self, "_tilt", None)
        if not g or self.ground or self._fly is not None:
            return
        p0, p1, t0, dur = g
        s = min(1.0, (self.now() - t0) / dur)
        self.pitch = p0 + (p1 - p0) * s * s * (3 - 2 * s)
        if s >= 1.0:
            self._tilt = None
        self.update()

    def _glide_step(self):
        """ダブルクリックした地面の上へ、すーっと移る。"""
        g = getattr(self, "_glide", None)
        if not g:
            return
        lat0, lon0, lat1, lon1, t0, dur = g
        s = min(1.0, (self.now() - t0) / dur)
        e = s * s * (3 - 2 * s)
        self.lat = lat0 + (lat1 - lat0) * e
        self.lon = lon0 + (lon1 - lon0) * e
        if s >= 1.0:
            self._glide = None
        self.update()

    def _ground_hit(self, x, y):
        """画面の点がさす地面の（緯度, 経度）。地平線より上や、遠すぎるときは None。"""
        ray = self.screen_ray(x, y)
        if ray is None:
            return None
        zen, north, east = self._gframe
        down = -float(np.dot(ray, zen))
        if down < 0.02:
            return None
        t = self.g_agl_km / down                     # 目の高さから、まっすぐ地面まで
        if t > 60.0:
            return None
        dn, de = t * float(np.dot(ray, north)), t * float(np.dot(ray, east))
        return self.lat + dn / 111.2, self.lon + de / (111.2 * max(math.cos(math.radians(self.lat)), 0.01))

    def wheelEvent(self, e):
        if self._lift:
            self._finish_lift()
            return
        steps = e.angleDelta().y() / 120.0
        if self.ground and (e.modifiers() & (Qt.ControlModifier | Qt.ShiftModifier)) and self._can_walk():
            # Ctrl（Shift）＋ホイール：高さを変える（上へ回すと高く）
            self.g_agl_km = max(0.002, min(300.0, self.g_agl_km * (1.0 / 0.85) ** steps))
            self.update()
            return
        if self.ground and self.scope is not None:
            if steps:
                self.scopeStep.emit(1 if steps > 0 else -1)
            return
        if self.ground:
            self.g_fov = max(0.1, min(120.0, self.g_fov * (0.88 ** steps)))
            self.update()
            return
        if self._fly:
            self._fly = None
        self.dist = min(MAX_DIST_AU, max(self._min_dist(self.target), self.dist * (0.85 ** steps)))
        self.update()

    def _surface_at(self, key, x, y):
        """画面の点 (x, y) から天体の表面をさした場所の（緯度, 東経）[度]。当たらなければ None。"""
        if not hasattr(self, "_basis") or self.ground:
            return None
        ray = self.screen_ray(x, y)
        if ray is None:
            return None
        c = self.display_pos(key) - self._eye
        r = self.display_radius(key)
        b = float(np.dot(ray, c))
        disc = b * b - (float(np.dot(c, c)) - r * r)
        if disc < 0 or b <= 0:
            return None
        p = ray * (b - math.sqrt(disc)) - c
        q = body_orientation(BY_KEY[key], self.jd).T @ (p / np.linalg.norm(p))
        return math.degrees(math.asin(max(-1.0, min(1.0, float(q[2]))))), math.degrees(math.atan2(q[1], q[0]))

    def mouseDoubleClickEvent(self, e):
        x, y = e.position().x(), e.position().y()
        if self._can_walk():
            hit = self._ground_hit(x, y)
            if hit is not None:                          # 地面をダブルクリック：そこの上へ、すーっと移る
                d = math.hypot(hit[0] - self.lat, (hit[1] - self.lon) * math.cos(math.radians(self.lat))) * 111.2
                self._glide = (self.lat, self.lon, hit[0], hit[1], self.now(), min(3.0, 0.8 + d * 0.15))
                self.update()
                return
        # すでに選んでいる月・火星を大きく見ているときは、その場所に降り立つ
        if not self.ground and self.target in terrain.LANDABLE and self.target in self._screen:
            sx, sy, sr = self._screen[self.target]
            if sr > 40 and math.hypot(sx - x, sy - y) < sr:
                hit = self._surface_at(self.target, x, y)
                if hit:
                    self.landRequest.emit(self.target, hit[0], hit[1])
                    return
        best, best_d = None, 1e9
        for key, (sx, sy, r) in self._screen.items():
            dd = math.hypot(sx - x, sy - y)
            if dd < max(r, 14) and dd < best_d:
                best, best_d = key, dd
        if best:
            self.set_target(best)
            return
        xi = self.pick_exo(x, y)
        if xi >= 0:
            self.set_target(f"x:{xi}")
            return
        mi = self.pick_minor(x, y)
        if mi >= 0:
            self.set_target(f"mp:{mi}")
            return
        for rect, ci in self._con_screen:
            if rect.contains(int(x), int(y)):
                self.select_con(ci)
                return
        star = self.pick_star(x, y)
        if star >= 0 and self.selected_con >= 0:
            self.selected_con = -1
        if self.ground:
            self.selected_star = star
            self.starSelected.emit(star)
            self.update()
            return
        if star < 0:
            gi = self.pick_catalog_galaxy(x, y)
            if gi >= 0:
                self.set_target(f"c:{gi}")
                return
        self.selected_star = star
        self.starSelected.emit(self.selected_star)
        self.update()

    def keyPressEvent(self, e):
        if self._lift:
            self._finish_lift()
            return
        k = e.key()
        if self._eflight_key(k):
            self.update()
            return
        if k == Qt.Key_Space:
            self.paused = not self.paused
            self.statusChanged.emit("")
        elif self.ground and self.scope is not None and k in (Qt.Key_Plus, Qt.Key_Equal, Qt.Key_Minus):
            self.scopeStep.emit(-1 if k == Qt.Key_Minus else 1)
        elif self.ground and k in (Qt.Key_Plus, Qt.Key_Equal, Qt.Key_Minus):
            self.g_fov = max(0.1, min(120.0, self.g_fov * (0.8 if k != Qt.Key_Minus else 1.25)))
        elif k in (Qt.Key_Plus, Qt.Key_Equal):
            self.dist = max(self._min_dist(self.target), self.dist * 0.8)
        elif k == Qt.Key_Minus:
            self.dist = min(MAX_DIST_AU, self.dist * 1.25)
        else:
            super().keyPressEvent(e)
        self.update()
