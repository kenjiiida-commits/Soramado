"""台本で自動上映する。

台本はふつうのテキストファイル（UTF-8）で、1行に1つの命令を書く。# から後ろはメモ。
命令は日本語でも英語でも書ける。例:

    時刻 2026-12-24 21:00
    地上 大阪
    字幕 大阪の夜空です
    待つ 4
    宇宙へ
    飛ぶ 月
    飛ぶ 土星 0.5
    回る 15 6
    引く 100億光年
    着陸 月 静かの海（アポロ11号）
    録画 終了

命令の一覧は COMMANDS（説明書の「台本で自動上映」にも同じ表がある）。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime

from . import astro
from .galaxies import LY_AU

# 命令: (日本語, 英語, 書き方, 説明)
COMMANDS = [
    ("時刻", "time", "時刻 2026-12-24 21:00　／　時刻 ユリウス暦 1715-04-22 18:07", "日時を変える（パソコンの時刻帯で）。「時刻 今」で現在時刻、"
     "「時刻 日の入り」「時刻 日の出」で、いま立っている場所の夕方・明け方へ。"
     "1582年10月15日より前の日付はユリウス暦で読む。「ユリウス暦」を前につけると、そのあとの時代でもユリウス暦で書ける（1715年のイギリスなど）"),
    ("速さ", "speed", "速さ 1時間/秒", "時間の進む速さ（ツールバーの速さの表示と同じ書き方）。時間も動き出す"),
    ("止める", "pause", "止める", "時間を止める"),
    ("動かす", "play", "動かす", "時間を動かす"),
    ("場所", "place", "場所 大阪　／　場所 35.36 138.73", "地球の上の観測地（都市名か、緯度 経度）"),
    ("地上", "ground", "地上　／　地上 大阪", "すぐに地上から見る（場所も変えられる）"),
    ("宇宙へ", "launch", "宇宙へ", "地上から宇宙へ飛び立つ（着くまで待つ）"),
    ("着陸", "land", "着陸　／　着陸 月 静かの海（アポロ11号）　／　着陸 イオ 木星が低く見える場所",
     "地上へ降りる（地球・月・火星・イオ・エウロパ・ガニメデ・カリスト・タイタン・エンケラドゥス）。場所も書ける。"
     "行き先がなければ、いま見ている天体へ（着くまで待つ）"),
    ("飛ぶ", "fly", "飛ぶ 木星　／　飛ぶ 土星 0.5", "その天体へ飛ぶ。数字はふつうの距離の何倍か（0.5 なら半分まで近づく。着くまで待つ）"),
    ("引く", "zoom", "引く 100億光年　／　引く 30AU", "見ている天体からの距離を変える（km・AU・光年・万光年・億光年）"),
    ("回る", "orbit", "回る 15 6", "天体のまわりを回る（1秒に15度で6秒）"),
    ("向く", "look", "向く 土星　／　向く 南 30　／　向く 東北東 5", "地上で、天体か方位・高度の方を向く（方位は16方位か、北を0とした角度）"),
    ("追う", "track", "追う 太陽　／　追う なし", "地上で、その天体の方を向いたまま、時間が進んでも画面のまん中に置きつづける。"
     "「向く」か「追う なし」でやめる"),
    ("比べる", "compare", "比べる 月 2026-05-31 12:00　／　比べる 火星 2025-01-16　／　比べる なし",
     "地上で月や惑星を見ているとき、その日時の見かけの大きさを点線の円で重ね、距離と大きさのちがいを出す"
     "（スーパームーン比べ・火星の接近比べ。惑星は望遠鏡で大きくして使う）"),
    ("環の中へ", "into_rings", "環の中へ　／　環の中へ 1km",
     "土星の環の面すれすれ（A環の外側の部分、土星の中心から13万1000km。高さはふつう300m）へ飛ぶ。環は氷の粒の集まりとして見える。"
     "続けて「引く 110000km」などで、環の中を土星へ向かって進む（着くまで待つ）"),
    ("見下ろす", "overlook", "見下ろす　／　見下ろす 大阪　／　見下ろす 18.7 5.6 サハラ",
     "宇宙から、その場所の真上の方から地球を見る（場所を省くと、いまの場所）。地上を通らないので、空の色がちらつかない（着くまで待つ）"),
    ("視野", "fov", "視野 60", "地上で見る範囲 [度]"),
    ("待つ", "wait", "待つ 3", "秒数だけ待つ"),
    ("字幕", "caption", "字幕 大阪の夜空です", "画面の下に字幕を出す（「字幕」だけで消す）"),
    ("望遠鏡", "scope", "望遠鏡 dob200 9　／　望遠鏡 なし", "望遠鏡でのぞく（望遠鏡の記号と接眼レンズの mm）"),
    ("大気なし", "airless", "大気なし オン", "大気なしの見え方（オン／オフ）"),
    ("話す", "say", "話す 土星へ行くのだ！", "VOICEVOX（ずんだもん など）がセリフをしゃべる。しゃべり終わるまで待つ。録画すると動画に声が入る"),
    ("話しながら", "sayon", "話しながら 見て、土星の環なのだ", "しゃべりはじめて、待たずに次へ進む（しゃべりながら飛ぶときに）"),
    ("声", "voice", "声 ずんだもん　／　声 四国めたん あまあま", "しゃべる声を変える（VOICEVOX のキャラとスタイル）"),
    ("声の速さ", "voicespeed", "声の速さ 1.2", "しゃべる速さ（0.5〜2、ふつうは 1）"),
    ("話すテロップ", "saytelop", "話すテロップ オフ", "しゃべるとき、セリフをテロップにも出す（オン／オフ、はじめはオン）"),
    ("テロップ", "telop", "テロップ 宇宙の果てへ　／　テロップ なし", "画面の下に大きな文字を出す（動画にも写る）。「／」で改行。「テロップ なし」で消す"),
    ("テロップ表", "telops", "テロップ表 宣伝.csv", "「秒,テロップ」の表を、ここを0秒として流す（台本と同じフォルダか、ミュージックに置く）"),
    ("音楽", "music", "音楽 宇宙.mp3　／　音楽 なし", "録画している動画に、ここから流す曲（BGM）を変える。"
     "曲は台本と同じフォルダかミュージックに置く。短い曲はくり返す。動画が曲の切れ目（前後1.5秒）で終わるならピタッと止め、半端なところならふわっと消して動画に合わせる"),
    ("空を飛ぶ", "skyfly", "空を飛ぶ 富士山", "日本の上を、地形と写真の上で飛んでいく（着くまで待つ）。"
     "行き先：富士山・立山・黒部・槍ヶ岳・阿蘇山・桜島・屋久島・六甲山・琵琶湖・瀬戸大橋・知床・十和田湖・宮古島、"
     "世界の絶景（エベレストなど）、ビルの街（あべのハルカス・梅田・大阪城・東京駅・丸の内・新宿の高層ビル・東京スカイツリー・東京タワー・渋谷・六本木ヒルズ・虎ノ門ヒルズ・お台場・レインボーブリッジ・池袋サンシャイン60・"
     "横浜みなとみらい・名古屋駅・札幌・福岡・天神）と、場所の一覧の街"),
    ("高さ", "height", "高さ 2km", "地上で、目の高さ（地面から）を変える。「高さ 0」で地面に立つ"),
    ("雲海", "sea_of_clouds", "雲海 800m　／　雲海 なし",
     "雲の海を出す（てっぺんの海面からの高さ）。山の上など、それより高い所から見下ろすと、高い山だけが雲から頭を出す。"
     "300mくらいにすると、谷にたまる朝もや"),
    ("絶景", "spectacle", "絶景 ルクソール　／　絶景 グリーンフラッシュ",
     "「天文現象」→「絶景」と同じ場所・時刻へ行く（ルクソール・2035・2030・月の影・宇宙から月の影・皆既月食・ハレー彗星・流星の大出現・グリーンフラッシュ・オーロラ・"
     "ご来光・月の道・ダイヤモンド富士・南十字星・金星の日面通過）"),
    ("旅", "journey", "旅 ダイヤモンド富士",
     "絶景へ、映画のように飛んでいく（いまの場所から空へ上がり、地形の上を飛び、時刻もなめらかに変えながら降りる。着くまで待つ）。"
     "宇宙にいるときは「絶景」と同じ"),
    ("太陽の道具", "suntool", "太陽の道具 日食グラス　／　太陽の道具 投影板　／　太陽の道具 なし",
     "太陽を見る道具。日食グラス（まわりはまっ暗で太陽だけが見える）、投影板（太陽望遠鏡が白い板に映す大きな像）"),
    ("建物", "buildings", "建物 オン　／　建物 オフ", "日本の街の建物（3D都市モデル PLATEAU）を立てる・消す"),
    ("軌道", "orbits", "軌道 オフ　／　軌道 オン　／　軌道 月　／　軌道 フェートン", "惑星などの軌道と、探査機の航路の線を出す・消す。"
     "「軌道 月」は月と衛星の軌道だけを出し、月の近地点・遠地点に印をつける。「軌道 惑星」は惑星の軌道だけ。"
     "「軌道 フェートン」のように小天体の名前を書くと、小天体はその軌道だけを出す（フェートン・エンケ彗星・ハレー彗星は、流星群のもとになるちりの帯も）"),
    ("名前", "labels", "名前 オフ　／　名前 オン", "天体の名前を出す・消す"),
    ("雲", "clouds", "雲 半分　／　雲 なし", "空に雲を出す（なし・少し・半分・多い・くもり）"),
    ("オーロラ", "aurora", "オーロラ ふつう　／　オーロラ 磁気嵐", "オーロラを出す（なし・ふつう・磁気嵐）。暗い空で、北の方に見える"),
    ("立体視", "stereo", "立体視 赤青　／　立体視 平行　／　立体視 なし", "立体視にする（赤青・平行・交差・なし）"),
    ("立体の強さ", "depth", "立体の強さ 2", "立体の強さ（ふつうは 1）"),
    ("ドーム", "dome", "ドーム オン", "ドーム（魚眼）表示にする・やめる（オン／オフ）。プラネタリウム用の動画に"),
    ("プラネタリウム", "planetarium", "プラネタリウム オン　／　プラネタリウム オフ",
     "プラネタリウム・モード（いまの場所の夕焼けから、暗い空・ドーム・星座線と名前・明るい天の川）にする・やめる"),
    ("傾ける", "tilt", "傾ける 60",
     "宇宙で、見下ろす角度を変える（黄道の面から何度上から見るか。90 で真上、0 で真横）。2秒半かけてなめらかに"),
    ("光の遅れ", "lighttime", "光の遅れ オン　／　光の遅れ オフ",
     "天体を、いま地球にとどいている光が出たときの位置で見せる（光の速さは有限。木星は約35〜50分前の姿）。"
     "オフにもどすと、光が一瞬でとどくとしたときの位置（ふだんのそらみ窓）"),
    ("星座絵", "constellationart", "星座絵 オン　／　星座絵 オフ", "星座の絵（Stellarium の星座絵）を重ねる・消す"),
    ("流星", "meteors", "流星 多め　／　流星 ふつう",
     "流れ星の数を多めにする（いつもの30倍）・ふつうにもどす。その日に活動している流星群の放射点から流れる"),
    ("光跡", "startrails", "光跡 オン　／　光跡 オフ",
     "星の光跡（日周運動）を、いまの時刻から描きはじめる・やめる。「速さ 10分/秒」などで時間を進めると、星が円を描く"),
    ("星座", "constellation", "星座 オリオン座　／　星座 なし",
     "その星座の線を光らせ、そちらを向いて、名前と解説を字幕に出す（「星座 なし」でやめる）"),
    ("線", "lines", "線 黄道 オン", "空の線（黄道・赤道・子午線・目盛り）を出す・消す"),
    ("録画", "record", "録画 開始　／　録画 終了", "録画を始める・終える（ffmpeg が必要）"),
]
COMMAND_EN = {ja: en for ja, en, _u, _d in COMMANDS}
ALIASES = {}
for _ja, _en, _u, _d in COMMANDS:
    ALIASES[_ja] = _ja
    ALIASES[_en] = _ja
ALIASES.update({"待機": "待つ", "降りる": "着陸", "移動": "飛ぶ", "距離": "引く"})

ON_WORDS = {"オン", "on", "はい", "出す", "true", "1"}
OFF_WORDS = {"オフ", "off", "いいえ", "消す", "false", "0"}
DIRECTIONS = {"北": 0, "北東": 45, "東": 90, "南東": 135, "南": 180, "南西": 225, "西": 270, "北西": 315,
              "北北東": 22.5, "東北東": 67.5, "東南東": 112.5, "南南東": 157.5, "南南西": 202.5, "西南西": 247.5,
              "西北西": 292.5, "北北西": 337.5,
              "n": 0, "ne": 45, "e": 90, "se": 135, "s": 180, "sw": 225, "w": 270, "nw": 315,
              "nne": 22.5, "ene": 67.5, "ese": 112.5, "sse": 157.5, "ssw": 202.5, "wsw": 247.5, "wnw": 292.5,
              "nnw": 337.5}
LINES = {"黄道": "show_ecliptic", "ecliptic": "show_ecliptic", "赤道": "show_equator", "天の赤道": "show_equator",
         "equator": "show_equator", "子午線": "show_meridian", "meridian": "show_meridian", "目盛り": "show_altaz",
         "grid": "show_altaz"}
UNITS = [("億光年", 1e8 * LY_AU), ("万光年", 1e4 * LY_AU), ("光年", LY_AU), ("ly", LY_AU), ("au", 1.0),
         ("万km", 1e4 / astro.AU_KM), ("km", 1.0 / astro.AU_KM)]


@dataclass
class Command:
    line: int
    op: str            # 日本語の命令名
    args: list
    text: str          # 命令の後ろの文（字幕などはそのまま使う）


class ScriptError(Exception):
    pass


def small_body_key(name: str):
    """小天体の名前（日本語・英語・記号）から記号を探す（「軌道 フェートン」など）。見つからなければ None。"""
    from . import smallbodies as sbs
    from .i18n import NAMES_EN
    n = name.strip().lower()
    if not n:
        return None
    for b in sbs.SMALL_BODIES:
        en = str(NAMES_EN.get(b.key, "")).lower()
        if n in (b.key, b.name.lower(), en) or (len(n) > 2 and n in en):
            return b.key
    return None


def parse_distance(s: str) -> float:
    t = s.replace(",", "").replace(" ", "").lower()
    for unit, au in UNITS:
        if t.endswith(unit):
            num = t[: -len(unit)]
            try:
                return float(num) * au
            except ValueError:
                break
    raise ScriptError(f"距離が読めません: {s}（例: 100億光年、30AU、40万km）")


CLOUDS = {"なし": 0.0, "少し": 0.3, "半分": 0.55, "多い": 0.8, "くもり": 1.0,
          "none": 0.0, "few": 0.3, "half": 0.55, "many": 0.8, "overcast": 1.0}
AURORA = {"なし": 0.0, "ふつう": 1.0, "磁気嵐": 2.0, "none": 0.0, "normal": 1.0, "storm": 2.0}


SPECTACLES = {"ルクソール": "luxor", "皆既日食": "luxor", "2027": "luxor",
              "2035": "japan2035", "日本の皆既日食": "japan2035",
              "2030": "annular2030", "金環日食": "annular2030",
              "月の影": "shadow", "ハレー彗星": "halley", "ハレー": "halley",
              "流星の大出現": "storm", "流星雨": "storm",
              "グリーンフラッシュ": "greenflash", "オーロラ": "aurora",
              "皆既月食": "lunar2029", "月食": "lunar2029", "2029": "lunar2029",
              "宇宙から月の影": "shadow_space", "宇宙から見た月の影": "shadow_space",
              "ダイヤモンド富士": "diamondfuji", "南十字星": "crux",
              "金星の日面通過": "transit2012", "日面通過": "transit2012",
              "ご来光": "unkai", "雲海とご来光": "unkai", "月の道": "moonroad"}

SUN_TOOLS = {"日食グラス": "glasses", "グラス": "glasses", "投影板": "projection", "太陽望遠鏡": "projection",
             "なし": "", "glasses": "glasses", "projection": "projection", "none": ""}


def parse_sun_tool(s: str) -> str:
    t = s.strip()
    if t not in SUN_TOOLS:
        raise ScriptError(f"太陽の道具は「日食グラス」「投影板」「なし」のどれかです: {s}")
    return SUN_TOOLS[t]


def parse_spectacle(s: str) -> str:
    t = s.strip()
    if t not in SPECTACLES:
        raise ScriptError("絶景は「ルクソール」「2035」「2030」「月の影」「宇宙から月の影」「皆既月食」「ハレー彗星」「流星の大出現」"
                          "「グリーンフラッシュ」「オーロラ」「ご来光」「月の道」「ダイヤモンド富士」「南十字星」「金星の日面通過」"
                          f"のどれかです: {s}")
    return SPECTACLES[t]


def parse_clouds(s: str) -> float:
    t = s.strip().lower()
    if t not in CLOUDS:
        raise ScriptError(f"雲は「なし」「少し」「半分」「多い」「くもり」のどれかです: {s}")
    return CLOUDS[t]


def parse_aurora(s: str) -> float:
    t = s.strip().lower()
    if t not in AURORA:
        raise ScriptError(f"オーロラは「なし」「ふつう」「磁気嵐」のどれかです: {s}")
    return AURORA[t]


def parse_stereo(s: str):
    t = s.strip().lower()
    table = {"赤青": "anaglyph", "赤青メガネ": "anaglyph", "anaglyph": "anaglyph", "平行": "parallel", "平行法": "parallel",
             "parallel": "parallel", "交差": "cross", "交差法": "cross", "cross": "cross",
             "なし": None, "オフ": None, "off": None, "none": None}
    if t not in table:
        raise ScriptError(f"立体視は「赤青」「平行」「交差」「なし」のどれかです: {s}")
    return table[t]


def parse_unkai(s: str) -> float:
    """雲海のてっぺんの高さ [km]。「なし」は 0。"""
    if s.strip().lower() in ("なし", "オフ", "off", "none", "0"):
        return 0.0
    km = parse_height(s)
    if not 0.05 <= km <= 5.0:
        raise ScriptError(f"雲海の高さは 50m〜5km で書きます: {s}")
    return km


def parse_height(s: str) -> float:
    """高さ [km]。「2km」「500m」「0」など。"""
    t = s.replace(",", "").replace(" ", "").lower()
    try:
        if t.endswith("km"):
            return float(t[:-2])
        if t.endswith("m"):
            return float(t[:-1]) / 1000.0
        return float(t) / 1000.0 if t not in ("0",) else 0.0
    except ValueError:
        raise ScriptError(f"高さが読めません: {s}（例: 2km、500m、0）") from None


def parse_onoff(s: str) -> bool:
    t = s.strip().lower()
    if t in ON_WORDS:
        return True
    if t in OFF_WORDS:
        return False
    raise ScriptError(f"「オン」か「オフ」で書いてください: {s}")


def parse_time(s: str):
    t = s.strip()
    if t in ("今", "now", "現在"):
        return "now"
    if t in ("日の入り", "sunset", "日の出", "sunrise"):
        return t
    t = t.replace("/", "-").replace("　", " ")
    julian = False
    for w in ("ユリウス暦", "ユリウス", "julian"):
        if t.lower().startswith(w):
            julian, t = True, t[len(w):].strip()
            break
    import re
    m = re.fullmatch(r"(\d{1,4})-(\d{1,2})-(\d{1,2})(?:\s+(\d{1,2}):(\d{2})(?::(\d{2}))?)?", t)
    if not m:
        raise ScriptError(f"日時が読めません: {s}（例: 2026-12-24 21:00）")
    y, mo, d = int(m[1]), int(m[2]), int(m[3])
    h, mi, sec = int(m[4] or 0), int(m[5] or 0), int(m[6] or 0)
    if julian or (y, mo, d) < astro.GREGORIAN_START:
        # ユリウス暦（1582年10月15日より前は、「ユリウス暦」と書かなくてもユリウス暦）
        days = [31, 29 if y % 4 == 0 else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
        if not (y >= 1 and 1 <= mo <= 12 and 1 <= d <= days[mo - 1] and h < 24 and mi < 60 and sec < 60):
            raise ScriptError(f"日時が読めません: {s}（ユリウス暦にない日付です）")
        return astro.jd_from_local_julian(y, mo, d, h, mi, sec)
    try:
        return astro.jd_from_local(datetime(y, mo, d, h, mi, sec))
    except ValueError:
        raise ScriptError(f"日時が読めません: {s}（例: 2026-12-24 21:00）") from None


def parse(text: str) -> list[Command]:
    """台本の文を命令の列にする。書き方の間違いは、行番号つきでまとめて ScriptError にする。"""
    cmds, errors = [], []
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.split("#", 1)[0].strip() if not raw.lstrip().startswith(("字幕", "caption", "テロップ", "telop", "話す", "話しながら", "say")) else raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.replace("　", " ").split(None, 1)
        head = parts[0]
        op = ALIASES.get(head) or ALIASES.get(head.lower())
        if op is None:
            errors.append(f"{n}行目: 「{head}」という命令はありません")
            continue
        rest = parts[1].strip() if len(parts) > 1 else ""
        args = rest.split()
        try:
            _check(op, args, rest)
        except ScriptError as exc:
            errors.append(f"{n}行目: {exc}")
            continue
        cmds.append(Command(n, op, args, rest))
    if errors:
        raise ScriptError("\n".join(errors[:20]))
    if not cmds:
        raise ScriptError("命令が1つもありません")
    return cmds


def _check(op, args, rest):
    """命令ごとの書き方を、実行する前に確かめる。"""
    def need(k):
        if len(args) < k:
            raise ScriptError(f"「{op}」の後ろに書くことが足りません")

    if op == "時刻":
        need(1)
        parse_time(rest)
    elif op == "速さ":
        need(1)
    elif op in ("待つ", "視野"):
        need(1)
        try:
            float(args[0])
        except ValueError:
            raise ScriptError(f"数字で書いてください: {args[0]}")
    elif op == "回る":
        need(2)
        try:
            float(args[0]), float(args[1])
        except ValueError:
            raise ScriptError("「回る 速さ[度/秒] 秒数」と数字で書いてください")
    elif op == "引く":
        need(1)
        parse_distance(rest)
    elif op == "高さ":
        need(1)
        parse_height(rest)
    elif op == "傾ける":
        need(1)
        try:
            float(args[0])
        except ValueError:
            raise ScriptError(f"「傾ける」は角度（度）を書きます: {rest}")
    elif op == "雲海":
        need(1)
        parse_unkai(rest)
    elif op == "環の中へ":
        if rest:
            parse_height(rest)
    elif op in ("飛ぶ", "場所", "向く", "追う", "比べる", "音楽", "空を飛ぶ", "テロップ表", "星座"):
        need(1)
    elif op in ("話す", "話しながら", "声"):
        need(1)
    elif op == "立体視":
        need(1)
        parse_stereo(args[0])
    elif op == "雲":
        need(1)
        parse_clouds(rest)
    elif op in ("絶景", "旅"):
        need(1)
        parse_spectacle(rest)
    elif op == "太陽の道具":
        need(1)
        parse_sun_tool(rest)
    elif op == "オーロラ":
        need(1)
        parse_aurora(rest)
    elif op == "立体の強さ":
        need(1)
        try:
            float(args[0])
        except ValueError:
            raise ScriptError(f"強さは数字で書いてください（例: 2）: {args[0]}") from None
    elif op == "声の速さ":
        need(1)
        try:
            float(args[0])
        except ValueError:
            raise ScriptError(f"速さは数字で書いてください（例: 1.2）: {args[0]}") from None
    elif op == "流星":
        need(1)
        if args[0] not in ("多め", "ふつう", "on", "off", "オン", "オフ"):
            raise ScriptError("「流星 多め」か「流星 ふつう」と書いてください")
    elif op in ("大気なし", "ドーム", "話すテロップ", "建物", "軌道", "名前", "プラネタリウム", "光跡", "星座絵"):
        need(1)
        if not (op == "軌道" and (args[0] in ("月", "衛星", "moon", "moons", "惑星", "planets") or small_body_key(rest))):
            parse_onoff(args[0])
    elif op == "線":
        need(2)
        if args[0].lower() not in LINES:
            raise ScriptError(f"線の名前は 黄道・赤道・子午線・目盛り のどれかです: {args[0]}")
        parse_onoff(args[1])
    elif op == "録画":
        need(1)
        if args[0] not in ("開始", "終了", "start", "stop"):
            raise ScriptError("「録画 開始」か「録画 終了」と書いてください")


def look_direction(args):
    """「向く 南 30」→ (方位, 高度) [度]。天体名なら None。"""
    a = args[0].lower()
    az = DIRECTIONS.get(a)
    if az is None:
        try:
            az = float(a)
        except ValueError:
            return None
    alt = 30.0
    if len(args) > 1:
        try:
            alt = float(args[1])
        except ValueError:
            pass
    return az % 360.0, max(-20.0, min(90.0, alt))


def ease_angle(rate_deg, dt):
    return math.radians(rate_deg) * dt


# 見本の台本（YouTube の紹介動画の流れ）
SAMPLE = """# そらみ窓の台本の見本：「Ubuntu で宇宙を旅する」紹介動画（約3分）
# 「ツアー」→「台本を再生」で動きます。「台本を再生して録画」なら、そのまま動画になります。
# 1行に1つの命令。# から後ろはメモです。命令の一覧は説明書の「台本で自動上映」にあります。

時刻 2026-12-14 21:00
地上 大阪
大気なし オフ
向く 南 35
視野 100
止める
字幕 大阪の夜空。今夜はふたご座流星群の夜です
待つ 5

字幕 さあ、宇宙へ飛び立ちましょう
宇宙へ
待つ 2

字幕 月へ
飛ぶ 月
回る 12 3
字幕 赤い惑星、火星
飛ぶ 火星
待つ 2
字幕 太陽系最大の惑星、木星と4つの衛星
飛ぶ 木星
回る 10 3
字幕 環をもつ土星
飛ぶ 土星 0.6
回る 15 4
字幕 太陽系の果て、冥王星
飛ぶ 冥王星
待つ 2

字幕 どんどん引いていくと……
引く 100AU
待つ 1
引く 5万光年
待つ 2
字幕 天の川銀河を抜けて
引く 1000万光年
待つ 2
字幕 宇宙の果てまで
引く 900億光年
待つ 3

字幕 ソンブレロ銀河
飛ぶ ソンブレロ銀河
待つ 3
字幕 アンドロメダ銀河
飛ぶ アンドロメダ銀河
回る 8 3

字幕 地球へ帰って、大阪に着陸します
飛ぶ 地球
着陸
待つ 2

字幕 今度は月に降り立ちます。アポロ11号が着陸した、静かの海です
宇宙へ
着陸 月 静かの海（アポロ11号）
向く 地球
視野 70
待つ 3
字幕 月から見た地球は、空のほぼ同じ場所で満ち欠けします
視野 8
速さ 1日/秒
待つ 10
止める

字幕 火星のジェゼロ・クレーター。夕方の空は青くなります
宇宙へ
着陸 火星 ジェゼロ・クレーター（パーサヴィアランス）
時刻 日の入り
向く 西 10
視野 90
速さ 10分/秒
待つ 8
止める

字幕 そらみ窓 ― Ubuntu で動く、無料の宇宙シミュレーター
待つ 4
字幕
"""


# 長さが場面しだいの命令（飛ぶのにかかる時間・しゃべる長さなど）
VARIABLE_OPS = ("飛ぶ", "宇宙へ", "着陸", "空を飛ぶ", "引く", "話す")


def estimate(cmds) -> tuple[float, dict]:
    """台本の長さの見こみ。（「待つ」「回る」の合計秒, {長さが場面しだいの命令: 回数}）"""
    total, var = 0.0, {}
    for c in cmds:
        if c.op == "待つ":
            total += max(0.0, float(c.args[0]))
        elif c.op == "回る":
            total += max(0.0, float(c.args[1]))
        elif c.op in VARIABLE_OPS:
            var[c.op] = var.get(c.op, 0) + 1
    return total, var


def fmt_sec(s: float) -> str:
    """117 → 1分57秒、9.5 → 9.5秒"""
    s = round(s, 1)
    m, r = divmod(s, 60)
    rs = f"{r:g}" if r != int(r) else f"{int(r)}"
    return f"{int(m)}分{rs}秒" if m else f"{rs}秒"


def fit_last_wait(text: str, target: float) -> tuple[str, float]:
    """最後の「待つ」の秒数を変えて、待つ・回るの合計を target 秒にする。（新しい文, 変えた量）

    最後の「待つ」が 0.5 秒より短くなってしまうときは ScriptError。"""
    cmds = parse(text)
    total, _ = estimate(cmds)
    waits = [c for c in cmds if c.op == "待つ"]
    if not waits:
        raise ScriptError("「待つ」が1つもないので、長さを合わせられません")
    last = waits[-1]
    new = float(last.args[0]) + (target - total)
    if new < 0.5:
        raise ScriptError(f"最後の「待つ」だけでは縮めきれません（{fmt_sec(total - target)} 長すぎます）")
    lines = text.splitlines()
    raw = lines[last.line - 1]
    head, num = raw.split(None, 1)[0], last.args[0]
    i = raw.index(head) + len(head)
    tail = raw[i:]
    j = tail.index(num)
    newnum = f"{new:g}" if abs(new - round(new, 1)) < 1e-9 else f"{round(new, 1):g}"
    lines[last.line - 1] = raw[:i] + tail[:j] + newnum + tail[j + len(num):]
    out = "\n".join(lines) + ("\n" if text.endswith("\n") else "")
    return out, new - float(num)
