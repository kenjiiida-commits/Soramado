"""画面の言語（日本語・英語）。

言語は「表示」→「言語 / Language」で選び、次に起動したときから切り替わる。
tr() は画面の決まった文字（メニュー・ボタンなど）を、trx() は組み立てた文（下の欄の情報など）の
よく出る言い回しと単位を置きかえる。天体の解説・ツアーの字幕・説明書は、いまは日本語のみ。
"""

from __future__ import annotations

import re

try:
    from PySide6.QtCore import QSettings
    LANG = str(QSettings("Soramado", "Soramado").value("ui/lang", "ja"))
except Exception:  # noqa: BLE001
    LANG = "ja"

EN_MODE = LANG == "en"

EN = {
    # 時間の速さ
    "実時間": "Real time", "1分/秒": "1 min/s", "10分/秒": "10 min/s", "1時間/秒": "1 hour/s",
    "6時間/秒": "6 hours/s", "1日/秒": "1 day/s", "1週間/秒": "1 week/s", "1か月/秒": "1 month/s",
    "1年/秒": "1 year/s",
    # 観測地
    "札幌": "Sapporo", "仙台": "Sendai", "東京": "Tokyo", "三鷹（国立天文台）": "Mitaka (NAOJ)",
    "名古屋": "Nagoya", "大阪": "Osaka", "広島": "Hiroshima", "福岡": "Fukuoka", "那覇": "Naha",
    # ツールバー
    "操作": "Controls", " 見る天体 ": " Target ", "観測できる宇宙の果て": "Edge of the observable universe",
    "全体を見る": "Overview", "🔭 地上から見る": "🔭 View from ground", "緯度・経度を入力…": "Enter latitude/longitude…",
    "⏺ 録画": "⏺ Record", "画面を動画（MP4）に録画します": "Record the screen to a video (MP4)",
    "⏸ 停止": "⏸ Pause", "逆再生": "Reverse", "現在時刻": "Now", "惑星の大きさ": "Planet size",
    "×1（実寸）": "×1 (true size)", "星の数": "Stars", "▶ 再生": "▶ Play", "🚀 宇宙へ戻る": "🚀 Back to space",
    # メニュー
    "ファイル(&F)": "&File", "惑星の画像をダウンロード…": "Download planet images…",
    "画面を画像で保存": "Save screenshot", "録画の開始・停止": "Start/stop recording",
    "保存したフォルダを開く": "Open saved folder", "録った動画を小さくする（Claude に見せる用）…": "Shrink a recorded video (to show Claude)…",
    "動画を小さくする": "Shrink video", "ffmpeg が必要です。端末で次のコマンドを実行してください。": "ffmpeg is required. Run this command in a terminal.",
    "いま小さくしているところです。終わるまでお待ちください。": "Already shrinking. Please wait until it finishes.",
    "小さくする動画を選ぶ": "Choose videos to shrink", "動画": "Videos", "動画を小さくしています": "Shrinking video",
    "うまく小さくできませんでした。": "Could not shrink the video.",
    "できました。このフォルダの中身を Claude に送ってください。": "Done. Send the contents of this folder to Claude.",
    "小さい版の動画（横640・10コマ/秒）は、時刻が元の動画と同じです。10秒ごとの場面を並べた一覧画像と、字幕ファイルも入っています。":
        "The small video (640 wide, 10 fps) keeps the same timing as the original. A contact sheet (every 10 s) and subtitle files are included too.", "クエーサーのデータをダウンロード…": "Download quasar data…",
    "小惑星・彗星のデータをダウンロード…": "Download asteroid & comet data…",
    "小惑星・彗星のデータを手元のファイルから読み込む…": "Load asteroid & comet data from local files…",
    "人工衛星のデータ（ISS など）をダウンロード…": "Download satellite data (ISS etc.)…",
    "系外惑星のデータをダウンロード…": "Download exoplanet data…",
    "系外惑星のデータを手元のファイル（CSV）から読み込む…": "Load exoplanet data from a local file (CSV)…",
    "終了": "Quit", "表示(&V)": "&View", "軌道": "Orbits", "名前": "Labels", "恒星": "Stars",
    "星座線": "Constellation lines", "星座名": "Constellation names", "星の名前": "Star names",
    "星雲・星団": "Nebulae & clusters", "銀河": "Galaxies", "準惑星・小惑星・彗星": "Dwarf planets, asteroids & comets",
    "たくさんの小惑星・彗星（ダウンロードしたもの）": "Many asteroids & comets (downloaded)",
    "系外惑星を持つ恒星（ダウンロードしたもの）": "Stars with exoplanets (downloaded)",
    "天体を探す（星座・星雲・小惑星・系外惑星）…": "Find object (constellations, nebulae, asteroids, exoplanets)…",
    "天体を探す（星座・星雲・小惑星・系外惑星）": "Find object",
    "探査機の航路": "Spacecraft paths", "クエーサー": "Quasars", "宇宙マイクロ波背景放射": "Cosmic microwave background",
    "全画面表示": "Full screen", "天文現象(&E)": "&Events", "日食・月食…": "Eclipses…", "流星群…": "Meteor showers…",
    "人工衛星（ISS など）が見える時刻…": "Satellite passes (ISS etc.)…",
    "惑星・月の接近と見ごろ…": "Conjunctions & best views…", "地上モードで流星を流す": "Show meteors in ground view",
    "人工衛星を表示する": "Show satellites", "ツアー(&T)": "&Tours", "ツアーを動画にする": "Record a tour as video",
    "ツアーを終わる": "End tour", "ヘルプ(&H)": "&Help", "説明書": "Manual (Japanese)",
    "操作方法（早見表）": "Controls (quick reference)", "操作方法": "Controls", "そらみ窓について": "About Soramado",
    "そらみ窓": "Soramado", "そらみ窓 説明書": "Soramado manual", "説明書が見つかりません。": "Manual not found.",
    # ダイアログ
    "画像の保存": "Save image", "録画": "Recording", "⏹ 停止 0:00": "⏹ Stop 0:00", "フォルダを開く": "Open folder", "山の名前": "Mountain names", "山の名前の一覧を読めませんでした。": "Could not read the list of mountain names.", "山名：© OpenStreetMap contributors": "Peak names: © OpenStreetMap contributors", "地平線の山に名前を出します（": "Showing names of mountains on the horizon (", " 山）": " peaks)", "地図の地点（北緯": "Map point (lat ", "° 東経": "°, lon ", "✂ きりはり窓で仕上げる": "✂ Finish in KirihariMado", "きりはり窓を起動できませんでした。": "Could not start KirihariMado.",
    "動画を保存できませんでした。\n\n": "Could not save the video.\n\n", "クエーサーのデータ": "Quasar data",
    "クエーサーのデータをダウンロードしています…": "Downloading quasar data…", "キャンセル": "Cancel",
    "ダウンロードできませんでした。\n\n": "Download failed.\n\n", "ダウンロード": "Downloads",
    "JPL の軌道要素の表を選ぶ（ELEMENTS.NUMBR(.gz) と ELEMENTS.COMET）":
        "Choose JPL orbital element tables (ELEMENTS.NUMBR(.gz) and ELEMENTS.COMET)",
    "軌道要素の表 (ELEMENTS.* *.gz *.txt);;すべてのファイル (*)": "Element tables (ELEMENTS.* *.gz *.txt);;All files (*)",
    "小惑星・彗星のデータ": "Asteroid & comet data", "準備しています…": "Preparing…",
    "点をダブルクリックすると、その天体の名前と軌道がわかります。": "Double-click a dot to see its name and orbit.",
    "「表示」→「小惑星・彗星を探す」（Ctrl+F）で名前から探せます。": "Find objects by name with Ctrl+F.",
    "読み込めませんでした。\n\n": "Could not load.\n\n",
    "NASA Exoplanet Archive の表（CSV）を選ぶ": "Choose the NASA Exoplanet Archive table (CSV)",
    "CSV (*.csv);;すべてのファイル (*)": "CSV (*.csv);;All files (*)", "系外惑星のデータ": "Exoplanet data",
    "系外惑星のデータを読み込んでいます…": "Loading exoplanet data…", "そこへ行く": "Go there",
    "%Y年%-m月%-d日 %H:%M": "%Y-%m-%d %H:%M",
    "皆既": "Total", "金環": "Annular", "部分日食": "Partial eclipse", "・最大のときは地平線の下": " (below horizon at maximum)",
    "途中まで見える（食の途中で月が沈む）": "Partly visible (Moon sets during the eclipse)",
    "途中から見える（欠けたまま月が昇る）": "Partly visible (Moon rises eclipsed)", "一部が見える": "Partly visible",
    "日食・月食": "Eclipses", "日食・月食を探すには PyEphem（python3-ephem）が必要です。": "PyEphem (python3-ephem) is required.",
    "日時（最大）": "Date (maximum)", "種類": "Type", "食分": "Magnitude", "宇宙から見る": "View from space",
    "地上から見る": "View from ground", "閉じる": "Close", "流星群": "Meteor showers",
    "PyEphem（python3-ephem）が必要です。": "PyEphem (python3-ephem) is required.",
    "このとき放射点は地平線の下です。": "The radiant is below the horizon at this time. ",
    "極大": "Peak", "見やすい時刻": "Best time", "見える数の目安": "Expected rate", "月明かり": "Moonlight",
    "くわしく": "Details", "人工衛星のデータをダウンロードしています…": "Downloading satellite data…",
    "人工衛星のデータ": "Satellite data", "人工衛星": "Satellites",
    "北": "N", "北北東": "NNE", "北東": "NE", "東北東": "ENE", "東": "E", "東南東": "ESE", "南東": "SE",
    "南南東": "SSE", "南": "S", "南南西": "SSW", "南西": "SW", "西南西": "WSW", "西": "W", "西北西": "WNW",
    "北西": "NW", "北北西": "NNW",
    "見える（夜空で太陽の光を反射）": "Visible (sunlit in a dark sky)", "見えない（昼間か、地球の影の中）":
        "Not visible (daytime or in Earth's shadow)",
    "昇る時刻": "Rises", "衛星": "Satellite", "動き（方角）": "Path (direction)", "見え方": "Visibility",
    "惑星・月の接近": "Conjunctions", "見えにくい（低い・明るい空）": "Hard to see (low or bright sky)",
    "見えない": "Not visible", "（地球のどこかで月が惑星をかくす惑星食）": " (an occultation somewhere on Earth)",
    "このとき、観測地では地平線の下です": "Below the horizon at your location at this time",
    "日時": "Date", "できごと": "Event",
    "そのとき、観測地では地平線の下です（地面を消すと見えます）": "Below the horizon at your location at this time",
    "解説": "Information", "<h3>おもな星</h3><ul>": "<h3>Main stars</h3><ul>",
    "<h2>地上から見た空</h2>": "<h2>The sky from the ground</h2>", "前": "ago", "後": "ahead",
    "<h2>観測できる宇宙の果て</h2>": "<h2>Edge of the observable universe</h2>", "◀ 前": "◀ Back", "次 ▶": "Next ▶",
    "観測地": "Location", "°（北緯が＋）": "° (north +)", "°（東経が＋）": "° (east +)", "緯度": "Latitude",
    "経度": "Longitude", "探査機": "Spacecraft", "打ち上げ前": "Before launch",
    "この画面で表示する航路はここまで": "End of the path shown", "※ 航路はおおよそ": "* approximate path",
    "※ 形は模式図": "* schematic shape", "※ 位置はおおよそ": "* approximate position",
    "クエーサーのデータは未ダウンロード（ファイルメニュー）": "Quasar data not downloaded (File menu)",
    "夜": "Night", "地平線の下": "Below horizon", "　｜　視点の距離 ": "  |  Viewpoint ", "準惑星": "Dwarf planet",
    "（逆行）": " (retrograde)", "惑星の画像": "Planet images",
    "画像はすべてダウンロード済みです。もう一度ダウンロードしますか？": "All images are downloaded. Download again?",
    "画像をダウンロードしています…": "Downloading images…", "太陽（太陽系）": "Sun (Solar System)",
    "宇宙マイクロ波背景放射（観測できる宇宙の果て・模式図）":
        "Cosmic microwave background (edge of the observable universe, schematic)",
    "画面の横幅 約 ": "Screen width ≈ ", "（影の中・明るい空で見えない）": " (in shadow / bright sky)",
    "<p>太陽系から宇宙の果てまでを旅する、Ubuntu 用の宇宙シミュレーター。</p>":
        "<p>A space simulator for Ubuntu, from the Solar System to the edge of the universe.</p>",
    "<p>作者: 飯田顕治 ／ ライセンス: MIT</p>": "<p>Author: Kenji Iida / License: MIT</p>",
    "<p>このソフトは国立天文台の Mitaka とは関係のない独自のソフトです。</p>":
        "<p>This software is independent and not affiliated with NAOJ's Mitaka.</p>",
    "<p><b>使用しているデータ</b><br>": "<p><b>Data used</b><br>",
}

EN_HELP = """<h3>Controls</h3>
<table cellpadding="3">
<tr><td><b>Left drag</b></td><td>Rotate the view</td></tr>
<tr><td><b>Wheel</b> / <b>Right drag</b></td><td>Zoom in / out</td></tr>
<tr><td><b>Double-click</b></td><td>Fly to a planet or galaxy / show star info / select a constellation (on its name)</td></tr>
<tr><td><b>Space</b></td><td>Pause / resume time</td></tr>
<tr><td><b>+ / −</b></td><td>Zoom in / out</td></tr>
<tr><td><b>F11</b></td><td>Full screen</td></tr>
<tr><td><b>Ctrl+S</b></td><td>Save a screenshot (Pictures/Soramado)</td></tr>
<tr><td><b>Ctrl+R</b></td><td>Start / stop recording (Videos/Soramado, needs ffmpeg)</td></tr>
<tr><td><b>Ctrl+E</b></td><td>List of eclipses</td></tr>
<tr><td><b>Ctrl+L</b></td><td>Show/hide the ecliptic line</td></tr>
<tr><td><b>Ctrl+D</b></td><td>Dome (fisheye) view on/off</td></tr>
<tr><td><b>Ctrl+3</b></td><td>Cycle stereo 3D mode</td></tr>
<tr><td><b>Ctrl+F</b></td><td>Find an object by name</td></tr>
</table>
<p><b>View from ground (planetarium)</b>: left drag to look around, wheel to change the field of view.</p>
<p><b>Tours</b>: choose one from the Tours menu (captions are in Japanese). Esc ends a tour.</p>
<p>Zoom out with the wheel to travel from nearby stars to the Milky Way, nearby galaxies, and the edge of the
observable universe.</p>"""


def tr(s: str) -> str:
    """決まった文字を、選んだ言語にする。"""
    if not EN_MODE:
        return s
    if s.startswith("<h3>操作方法</h3>"):
        return EN_HELP
    return EN.get(s, s)


# 組み立てた文の言い回し（長いものから順に置きかえる）
_PHRASES = [
    ("天の川の写真をダウンロードしています…", "Downloading the Milky Way photo…"),
    ("星雲・銀河の写真をダウンロードしています…", "Downloading photos of nebulae & galaxies…"),
    ("個の天体の写真を用意しました。", " objects now have photos."),
    ("個はダウンロードできませんでした（もう一度実行すると、足りない分だけ取りに行きます）。",
     " could not be downloaded (run it again to fetch only the missing ones)."),
    ("観測できる宇宙の果て", "Edge of the observable universe"),
    ("（これから15年・観測地 ", " (next 15 years, "), ("（これから1年・観測地 ", " (next year, "),
    ("（これから10日・観測地 ", " (next 10 days, "), ("（これから1年あまり・観測地 ", " (next ~1 year, "),
    ("人工衛星が見える時刻", "Satellite passes"), ("惑星・月の接近と見ごろ", "Conjunctions & best views"),
    ("日食・月食", "Eclipses"), ("流星群", "Meteor showers"),
    ("で見えるものだけ", ": visible only"), ("での見え方", " visibility"), ("での見やすい時刻", " best time"),
    ("では見えない（月が地平線の下）", ": not visible (Moon below horizon)"), ("では見えない", ": not visible"),
    ("全部見える（最大のとき月の高度 ", "Fully visible (Moon altitude at maximum "),
    ("%がかくれる", "% covered"), ("太陽の", "Sun "), ("が見える", " visible"), ("最大 ", "max "),
    ("個/時", "/h"), ("放射点の高さ", "Radiant alt."), ("月 ", "Moon "), ("ごろ 高さ", " Alt"),
    ("から ", " from "), ("（星座）", " (constellation)"), ("（人工衛星）", " (satellite)"),
    ("（系外惑星 ", " (star with "), (" 個を持つ恒星）", " exoplanets)"),
    ("等まで（", " mag ("), ("個）", " stars)"),
    ("最近のできごと:", "Latest:"), ("地上から見た空", "Sky from ground"), ("北緯", "lat"), ("東経", "lon"),
    ("太陽の高度", "Sun altitude"), ("（昼）", " (day)"), ("（薄明）", " (twilight)"), ("（夜）", " (night)"),
    ("（共動距離）", " (comoving)"), ("個のクエーサーを表示中", " quasars shown"), ("クエーサー", "Quasars"),
    ("を表示中", " shown"), ("見ている方向:", "Looking:"), ("年の範囲外のため、惑星の位置は概算です", " – planet positions are approximate"),
    ("小惑星帯の小惑星", "Main-belt asteroid"), ("地球に近い小惑星", "Near-Earth asteroid"),
    ("木星のトロヤ群", "Jupiter trojan"), ("ヒルダ群", "Hilda"), ("ケンタウルス族", "Centaur"),
    ("太陽系外縁天体", "Trans-Neptunian object"), ("その他の小惑星", "Asteroid"), ("彗星", "Comet"),
    ("太陽からの距離", "Distance from Sun"), ("軌道傾斜角", "Inclination"), ("恒星から", "from star"),
    ("宇宙マイクロ波背景放射まで", "to the CMB"),
    ("視点の距離", "Viewpoint"), ("（表面から）", " (from surface)"), ("（恒星から）", " (from the star)"),
    ("太陽から", "from Sun"), ("地球から", "from Earth"), ("惑星から", "from planet"),
    ("半径 太陽の", "Radius ×Sun "), ("半径 地球の", "Radius ×Earth "), ("質量 地球の", "Mass ×Earth "),
    ("半径 約", "Radius ≈"), ("半径", "Radius"), ("直径 約", "Diameter ≈"), ("直径", "Diameter"),
    ("公転周期", "Orbital period"), ("自転周期", "Rotation"), ("見かけの大きさ", "Apparent size"),
    ("大きさ 約", "Size ≈"), ("距離 約", "Distance ≈"), ("距離", "Distance"), ("明るさ", "Magnitude"),
    ("表面温度", "Temperature"), ("スペクトル型", "Spectral type"), ("惑星 ", "Planets: "),
    ("高度 約", "Altitude ≈"), ("高度", "Altitude"), ("1周 約", "Orbit ≈"), ("見ごろ：", "Best season: "),
    ("の衛星", " moon"), ("推定", "est."), ("等", " mag"), ("個", ""),
    ("散開星団", "Open cluster"), ("球状星団", "Globular cluster"), ("散光星雲（輝線星雲）", "Emission nebula"),
    ("反射星雲", "Reflection nebula"), ("惑星状星雲", "Planetary nebula"), ("超新星残がい", "Supernova remnant"),
    ("渦巻銀河", "Spiral galaxy"), ("楕円銀河", "Elliptical galaxy"), ("不規則銀河", "Irregular galaxy"),
    ("写真（DSS2）と模式図", "Photo (DSS2) and model"), ("※ 形は模式図", "* schematic"), ("※ 位置はおおよそ", "* approximate"), ("※ 航路はおおよそ", "* approximate"),
    ("見ている方向", "Looking"), ("方位", "Az"), ("高度", "Alt"), ("視野", "FOV"),
    ("時間", " h"), ("日", " d"), ("年", " yr"), ("分", " min"),
    ("約", "≈"), ("｜", "|"), ("　", " "), ("、", ", "), ("（", " ("), ("）", ")"), ("・", "/"),
]


_SORTED = sorted(_PHRASES, key=lambda p: -len(p[0]))     # 長い言い回しから先に置きかえる


def _num(s):
    return float(s.replace(",", ""))


def _ly(v):
    if v >= 1e9:
        return f"{v / 1e9:,.1f} billion ly"
    if v >= 1e6:
        return f"{v / 1e6:,.1f} million ly"
    return f"{v:,.0f} ly"


def trx(s: str) -> str:
    """組み立てた文（数字と単位を含む）を英語にする。"""
    if not EN_MODE or not s:
        return s
    s = re.sub(r"([\d,]+(?:\.\d+)?) ?億光年", lambda m: _ly(_num(m.group(1)) * 1e8), s)
    s = re.sub(r"([\d,]+(?:\.\d+)?) ?万光年", lambda m: _ly(_num(m.group(1)) * 1e4), s)
    s = re.sub(r"([\d,]+(?:\.\d+)?) ?万km", lambda m: f"{_num(m.group(1)) * 1e4:,.0f} km", s)
    s = s.replace("光年", "ly")
    for ja, en in _SORTED:
        s = s.replace(ja, en)
    return s


# ---------------------------------------------------------------- 天体の英語の名前
NAMES_EN = {
    "sun": "Sun", "moon": "Moon", "mercury": "Mercury", "venus": "Venus", "earth": "Earth", "mars": "Mars",
    "jupiter": "Jupiter", "saturn": "Saturn", "uranus": "Uranus", "neptune": "Neptune", "pluto": "Pluto",
    "phaethon": "3200 Phaethon", "halley": "Halley's Comet", "encke": "Comet Encke", "67p": "67P/Churyumov–Gerasimenko",
    "sc:voyager1": "Voyager 1", "sc:voyager2": "Voyager 2", "sc:newhorizons": "New Horizons",
    "sc:hayabusa": "Hayabusa", "sc:hayabusa2": "Hayabusa2",
    "sc:pioneer10": "Pioneer 10", "sc:pioneer11": "Pioneer 11", "sc:galileo": "Galileo", "sc:cassini": "Cassini",
    "sc:juno": "Juno", "sc:parker": "Parker Solar Probe", "sc:messenger": "MESSENGER", "sc:bepicolombo": "BepiColombo",
    "sc:rosetta": "Rosetta", "sc:dawn": "Dawn", "sc:osirisrex": "OSIRIS-REx / APEX", "sc:europaclipper": "Europa Clipper",
    "sc:juice": "JUICE", "sc:lucy": "Lucy", "sc:psyche": "Psyche",
    "g:mw": "Milky Way", "g:lmc": "Large Magellanic Cloud", "g:smc": "Small Magellanic Cloud",
    "g:m31": "Andromeda Galaxy (M31)", "g:m32": "M32", "g:m110": "M110", "g:m33": "Triangulum Galaxy (M33)",
    "g:m81": "Bode's Galaxy (M81)", "g:m82": "Cigar Galaxy (M82)", "g:cena": "Centaurus A",
    "g:m101": "Pinwheel Galaxy (M101)", "g:m51": "Whirlpool Galaxy (M51)", "g:m104": "Sombrero Galaxy (M104)",
    "g:m87": "M87",
    "s:25544": "International Space Station (ISS)", "s:48274": "Tiangong space station",
    "s:20580": "Hubble Space Telescope",
}


JA_NAMES: dict[str, str] = {}     # 天体の記号 → 日本語の名前（英語表示でも、日本語の台本で探せるように）


def name_en(key: str, ja: str) -> str:
    """英語のときの天体の名前（わからないときは、キーから作る）。"""
    JA_NAMES.setdefault(key, ja)
    if not EN_MODE:
        return ja
    if key in NAMES_EN:
        return NAMES_EN[key]
    return key.split(":")[-1].replace("_", " ").title()


EN.update({
    "皆既月食": "Total lunar eclipse", "部分月食": "Partial lunar eclipse", "半影月食": "Penumbral lunar eclipse",
    "部分日食": "Partial solar eclipse", "皆既日食": "Total solar eclipse", "金環日食": "Annular solar eclipse", "金環皆既日食": "Hybrid solar eclipse",
    "太陽系めぐり": "Solar System", "宇宙の大きさ": "Scale of the universe", "今夜の星空": "Tonight's sky",
    "探査機の旅": "Journeys of spacecraft", "小惑星の世界": "World of asteroids", "系外惑星の世界": "Exoplanets",
    "星の一生": "Life of stars", "宇宙の歴史": "History of the universe",
    "月明かりがなく条件が良い": "No moonlight – good", "月明かりが少しじゃま": "Some moonlight",
    "月明かりで条件が悪い": "Bright moonlight – poor", "観測地では見えない（放射点が昇らない）": "Not visible (radiant does not rise)",
})

EN.update({
    "日時は地球全体で食がいちばん大きくなるとき（このパソコンの時刻帯）。時刻は数分ずれることがあります。\n"
    "「宇宙から見る」は影の様子を宇宙から、「地上から見る」は観測地から空を見上げます（▶ 再生で食が進みます）。\n"
    "※ 太陽を直接見ると目を傷めます。本物の日食は、必ず日食グラスなどで観察してください。":
    "Times are the moment of greatest eclipse (in this computer's time zone) and may be off by a few minutes.\n"
    "\"View from space\" shows the shadow from space; \"View from ground\" shows the sky at your location (press ▶ Play to advance).\n"
    "* Never look directly at the Sun. Always use proper eclipse glasses for a real solar eclipse.",
    "見える数の目安は、空の暗い場所で放射点が高いときの1時間あたりの数です（町なかではもっと少なくなります）。"
    "流星は放射点から四方へ飛ぶので、放射点だけでなく空全体を広く見るのがこつです。\n"
    "「地上から見る」で、見やすい時刻の空に流星が流れます（流れる数は実際の約10倍に増やしています）。":
    "Expected rate is per hour under a dark sky with the radiant high (fewer in towns). "
    "Meteors fly out in all directions from the radiant, so watch the whole sky.\n"
    "\"View from ground\" shows meteors in the sky at the best time (about 10× more than real).",
    "高度10°より高く昇るときの一覧です（これから10日）。「見える」は、空が暗く、衛星に太陽の光が当たっているときで、"
    "明るい星のような光がゆっくり空を横切ります。「地上から見る」で、そのときの空を実時間で見られます。":
    "Passes higher than 10° (next 10 days). \"Visible\" means the sky is dark and the satellite is sunlit: "
    "it slowly crosses the sky like a bright star. \"View from ground\" shows that sky in real time.",
    "日時は、いちばん近づくとき（地球の中心から見た計算）です。月は地球に近いので、見る場所によって近づき方が"
    "少し変わります。「地上から見る」は、観測地で日の入り後・日の出前の、いちばん高く見える時刻の空を出します。":
    "Times are the closest approach (seen from Earth's centre). The Moon is close to Earth, so the approach "
    "varies a little by location. \"View from ground\" shows the sky when the objects are highest after sunset or before sunrise.",
    "名前か番号を入れてください。\n例: オリオン、すばる、M42、Itokawa、Ryugu、433、Halley、TRAPPIST-1\n"
    "（小惑星・系外惑星はダウンロードしたときだけ、英語の名前で探せます）":
    "Enter a name or number.\nExamples: Orion, Pleiades, M42, Itokawa, Ryugu, 433, Halley, TRAPPIST-1\n"
    "(Asteroids and exoplanets can be found only after downloading them.)",
})
EN.update({
    "星雲・銀河を写真で表示（ダウンロードしたもの）": "Show nebulae && galaxies as photos (downloaded)",
    "星雲・銀河の写真をダウンロード…": "Download photos of nebulae && galaxies…",
    "星雲・銀河の写真": "Photos of nebulae & galaxies",
    "写真はすべてダウンロード済みです。": "All photos have already been downloaded.",
    "星雲・星団・銀河の本物の写真（DSS2 color）をダウンロードします。\n"
    "ESA（ESASky）が配信している全天の写真から、天体ごとに切り出して保存します。\n\n"
    "通信量は約80MB、時間は回線によって数分〜十数分です。よろしいですか？":
    "Download real photos (DSS2 color) of nebulae, clusters and galaxies.\n"
    "Each object is cut out of the all-sky survey served by ESA (ESASky) and saved.\n\n"
    "About 80 MB will be downloaded (several minutes or more). Continue?",
    "星雲・銀河の写真をダウンロードしています…": "Downloading photos of nebulae & galaxies…",
    "星雲・銀河を地球の側から見ると、本物の写真で表示されます。横や裏に回ると、粒の模式図に切り替わります。\n"
    "「表示」→「星雲・銀河を写真で表示」で、写真を出さないようにもできます。":
    "Seen from Earth's side, nebulae and galaxies are shown as real photos; from the side or behind they switch to particle models.\n"
    "You can turn photos off in View → Show nebulae & galaxies as photos.",
    "ダウンロードできませんでした。\n\n": "Download failed.\n\n",
    "写真（DSS2）と模式図": "Photo (DSS2) and model",
    "天の川の写真（Gaia）をダウンロード…": "Download the Milky Way photo (Gaia)…",
    "天の川を写真で表示（ダウンロードしたもの）": "Show the Milky Way photo (downloaded)",
    "天の川の写真": "Milky Way photo",
    "星座の形の変化（星の動き）…": "Changing constellations (star motions)…", "星座の形の変化": "Changing constellations",
    "星は1つ1つが、それぞれの向きと速さで宇宙を動いています。近くの星ほど、空の上で大きく動きます。\n"
    "時代を変えると、星の位置だけが動いて、星座の形が変わっていくのを見られます（惑星や時計は変わりません）。":
    "Every star moves through space in its own direction and speed; nearby stars move most across the sky.\n"
    "Change the era to move only the stars and watch the constellations change shape (planets and the clock stay as they are).",
    "20万年前": "200,000 years ago", "今": "Now", "20万年後": "200,000 years ahead",
    "◀ 過去へ動かす": "◀ Into the past", "止める": "Stop", "未来へ動かす ▶": "Into the future ▶", "今に戻す": "Back to now",
    "見る星座:": "Constellation:", "明るい星の動いた跡を線で出す": "Show the paths of bright stars", "今の星の位置": "Star positions today",
    "🌏 地球": "🌏 Earth",
    "🌕 月": "🌕 Moon",
    "🔴 火星": "🔴 Mars",
    "地上モードで立つ天体（月や火星にも降り立てます）": "Where to stand in ground mode (you can land on the Moon or Mars)",
    "降り立つ": "Land",
    "地形": "Terrain",
    "静かの海（アポロ11号）": "Sea of Tranquility (Apollo 11)",
    "木星が空高く見える場所": "Where Jupiter stands high in the sky",
    "木星が低く見える場所": "Where Jupiter hangs low in the sky",
    "木星が地平線に見える場所": "Where Jupiter sits on the horizon",
    "木星が見えない裏側": "Far side (Jupiter never seen)",
    "ホイヘンスの着陸地点": "Huygens landing site",
    "土星の真下（もやで見えない）": "Below Saturn (hidden by the haze)",
    "土星が空高く見える場所": "Where Saturn stands high in the sky",
    "南極の「虎の縞模様」": "South pole \"tiger stripes\"",
    "土星が見えない裏側": "Far side (Saturn never seen)",
    "🟠 イオ": "🟠 Io",
    "⚪ エウロパ": "⚪ Europa",
    "🟤 ガニメデ": "🟤 Ganymede",
    "⚫ カリスト": "⚫ Callisto",
    "🟠 タイタン": "🟠 Titan",
    "⚪ エンケラドゥス": "⚪ Enceladus",
    "タイタンの厚い大気（オレンジのもや）": "Titan's thick atmosphere (orange haze)",
    "ハドリー谷（アポロ15号）": "Hadley Rille (Apollo 15)",
    "タウルス・リットロウ谷（アポロ17号）": "Taurus–Littrow valley (Apollo 17)",
    "神酒の海のそば（SLIM）": "Near Mare Nectaris (SLIM)",
    "コペルニクス・クレーターの中": "Inside Copernicus crater",
    "ティコ・クレーターの中央の山": "Central peak of Tycho crater",
    "フォン・カルマン・クレーター（嫦娥4号・月の裏側）": "Von Kármán crater (Chang'e 4, far side)",
    "月の南極（シャクルトン・クレーターのふち）": "Lunar south pole (rim of Shackleton crater)",
    "ジェゼロ・クレーター（パーサヴィアランス）": "Jezero crater (Perseverance)",
    "ゲール・クレーター（キュリオシティ）": "Gale crater (Curiosity)",
    "メリディアニ平原（オポチュニティ）": "Meridiani Planum (Opportunity)",
    "オリンポス山の山頂": "Summit of Olympus Mons",
    "マリネリス峡谷の底（メラス谷）": "Floor of Valles Marineris (Melas Chasma)",
    "ヘラス盆地（火星でいちばん低い所）": "Hellas basin (lowest place on Mars)",
    "北極冠": "North polar cap",
    "月の地形: NASA / LRO / LOLA（LDEM）": "Lunar terrain: NASA / LRO / LOLA (LDEM)",
    "火星の地形: NASA / MGS / MOLA（MEGDR）": "Martian terrain: NASA / MGS / MOLA (MEGDR)",
    "火星の大気（ちりで空が色づく）": "Martian atmosphere (dust colors the sky)",
    "台本を再生…": "Play a script…",
    "台本エディタ…": "Script editor…",
    "星座絵：Stellarium（Johan Meuris ほか、Free Art License）": "Constellation art: Stellarium (Johan Meuris et al., Free Art License)",
    "星座絵": "Constellation art",
    "今夜の星座めぐり（声で案内・VOICEVOX）": "Tonight's constellations (voice guide, VOICEVOX)",
    "選んだ天体の印（回るマーク）": "Marker around the selected object",
    "ドームマスター（プラネタリウムのドーム用）で録画…": "Record as domemaster (for planetarium domes)…",
    "ドームマスター": "Domemaster",
    "🌌 プラネタリウム": "🌌 Planetarium", "プラネタリウム・モード": "Planetarium mode",
    "今夜の星座めぐり（ひとつずつ紹介）": "Tonight's constellations (one by one)",
    "今夜の星座めぐり": "Tonight's constellations",
    "星の光跡（日周運動・地上モード）": "Star trails (diurnal motion, ground mode)",
    "プラネタリウム・モード：いまいる場所の夕焼けから始めて、暗い空に星座と天の川を映します。もう一度押すと元にもどります":
        "Planetarium mode: starts at sunset where you are, then shows constellations and the Milky Way in a dark sky. Click again to go back",
    "オンにした時刻から、星が空を回って動いた跡を線で残します（長い時間シャッターを開けた写真のように）":
        "Leaves the paths of the stars from the moment you turn it on, like a long-exposure photo",
    "プラネタリウム・モード ― 日が沈み、空が暗くなると星が見えてきます": "Planetarium mode — as the sun sets and the sky darkens, the stars come out",
    "衛星の写真（探査機）をダウンロード…": "Download moon photos (spacecraft)…",
    "衛星の写真": "Moon photos",
    "衛星の写真をダウンロードしています…": "Downloading moon photos…",
    "木星・土星の衛星（イオ・エウロパ・カリスト・ミマス・エンケラドゥス・レア・イアペトゥスなど）の表面を、ボイジャー・ガリレオ・カッシーニが撮った写真をつないだ地図に差しかえます。\n（NASA / JPL / USGS などが公開している全球モザイク）\n\n":
        "Replaces the surfaces of Jupiter's and Saturn's moons (Io, Europa, Callisto, Mimas, Enceladus, Rhea, Iapetus and more) with global maps made from Voyager, Galileo and Cassini images.\n(Global mosaics published by NASA / JPL / USGS)\n\n",
    "文字：あり": "Text: on", "文字：なし": "Text: off",
    "テロップ・字幕を画面に出して、動画にも入れます。押すと「なし」になります":
        "Shows captions and subtitles on screen and in the video. Click to turn off",
    "テロップ・字幕を動画に入れません（きりはり窓などで、あとから自分で入れるとき）。録画のあと、出るはずだった文字と時間を字幕ファイル（.srt）に書き出します":
        "Leaves captions and subtitles out of the video (to add them later in an editor). After recording, the text and timings are saved as subtitle files (.srt)",
    "テロップ・字幕は動画に入れず、字幕ファイルに書き出しました：": "Captions were left out of the video and saved as subtitle files:",
    "テロップから、YouTube のチャプターを書き出しました（説明文に貼れます）：": "YouTube chapters were written from the captions (paste them into the description):",
    "台本エディタ": "Script editor",
    "新しく": "New", "開く…": "Open…", "保存": "Save", "名前をつけて保存…": "Save as…",
    "いまの空を入れる": "Insert current sky",
    "画面に見えている時刻・場所・向き・視野を、命令にしてカーソルの下に入れます":
        "Inserts the current time, place, direction and field of view as commands below the cursor",
    "▶ 再生": "▶ Play", "▶ カーソルの行から": "▶ From cursor line",
    "前の行の時刻・場所・向きなどは一気に済ませて、カーソルの行から見せます":
        "Applies time, place, direction etc. from earlier lines instantly, then plays from the cursor line",
    "⏩ 4倍速で試す": "⏩ Try at 4× speed",
    "「待つ」「回る」を4倍速にして、流れを手早く確かめます（声は出さず、セリフをテロップで見せます）":
        "Runs waits and orbits 4× faster to check the flow (no voice; lines shown as captions)",
    "● 再生して録画": "● Play and record", "■ 止める": "■ Stop",
    "命令をさがす（例：時刻、望遠鏡）": "Search commands (e.g. time, scope)",
    "命令をダブルクリックすると、カーソルの下の行に入ります": "Double-click a command to insert it below the cursor",
    "目標の長さ": "Target length", " 秒": " s",
    "最後の「待つ」で合わせる": "Fit with the last wait",
    "新しい台本": "New script", "書きかえた台本を保存しますか？": "Save changes to the script?",
    "台本を保存": "Save script", "ぴったり": "exact",
    "台本を再生して録画…": "Play a script and record a video…",
    "台本の見本を保存…": "Save the sample script…",
    "台本の見本をそのまま再生": "Play the sample script",
    "台本の見本を保存": "Save the sample script",
    "台本を開く": "Open a script",
    "台本 (*.txt)": "Script (*.txt)",
    "台本 (*.txt *.soramado);;すべてのファイル (*)": "Script (*.txt *.soramado);;All files (*)",
    "台本": "Script",
    "台本の見本": "Sample script",
    "台本を読めませんでした。\n\n": "Could not read the script.\n\n",
    "台本に書き方の間違いがあります。\n\n": "The script has mistakes.\n\n",
    "「時刻 日の入り」は地上にいるときに使えます": "\"time sunset\" works only on the ground",
    "「向く」は地上にいるときに使えます": "\"look\" works only on the ground",
    "太陽が出入りする時刻が見つかりません（極地では、ずっと昼や夜のことがあります）": "No sunrise or sunset found (near the poles it can be day or night all the time)",
    "◎ 望遠鏡": "◎ Telescope",
    "◓ ドーム": "◓ Dome",
    "空の現象（雲・オーロラ）": "Sky phenomena (clouds, aurora)",
    "雲：なし": "Clouds: none",
    "雲：少し": "Clouds: few",
    "雲：半分": "Clouds: half",
    "雲：多い": "Clouds: many",
    "雲：くもり": "Clouds: overcast",
    "オーロラ：なし": "Aurora: none",
    "オーロラ：ふつう（北の国で）": "Aurora: normal (high latitudes)",
    "オーロラ：磁気嵐（日本でも赤く）": "Aurora: geomagnetic storm (red even in Japan)",
    "オーロラは、地上から見ていて、空が暗いときに見えます（北の空）": "The aurora appears in the dark northern sky when viewing from the ground",
    "「日本・世界の地形と写真を表示する」をオンにしてください": "Turn on \"Show Japan & world terrain and photos\"",
    "行き先へ飛ぶ（日本）": "Fly to (Japan)",
    "世界へ": "World",
    "日本・世界の地形と写真を表示する": "Show Japan & world terrain and photos",
    "「日本・世界の地形と写真を表示する」がオフになっています": "\"Show Japan & world terrain and photos\" is off",
    "日本や世界の本物の地形と写真の上を飛びます（地上から見ているときだけ）": "Fly over real terrain and photos of Japan and the world (when viewing from the ground)",
    "はじめての場所は、地形と写真を取ってくるまで少し待ちます": "New places need a moment to download terrain and photos",
    "エベレスト": "Mt. Everest",
    "グランドキャニオン": "Grand Canyon",
    "ヨセミテ": "Yosemite",
    "マッターホルン": "Matterhorn",
    "キリマンジャロ": "Kilimanjaro",
    "ウユニ塩湖": "Salar de Uyuni",
    "イグアスの滝": "Iguazu Falls",
    "ハワイ・マウナケア": "Mauna Kea, Hawaii",
    "アイスランド・シンクヴェトリル": "Þingvellir, Iceland",
    "ナイアガラの滝": "Niagara Falls",
    "ノルウェー・ガイランゲルフィヨルド": "Geirangerfjord, Norway",
    "パタゴニア・フィッツロイ": "Fitz Roy, Patagonia",
    "立体視": "Stereo 3D",
    "なし": "None",
    "赤青メガネ": "Red/cyan glasses",
    "左右に並べる（平行法）": "Side by side (parallel)",
    "左右に並べる（交差法）": "Side by side (cross-eyed)",
    "立体の強さ：弱い": "Depth: weak",
    "立体の強さ：ふつう": "Depth: normal",
    "立体の強さ：強い": "Depth: strong",
    "立体視を切りかえる": "Cycle stereo mode",
    "立体視：赤青メガネ（左目が赤）で見てください": "Stereo: use red/cyan glasses (red on the left eye)",
    "立体視：左右の絵を、平行法（左目で左、右目で右）で見てください": "Stereo: view with the parallel method (left eye on the left image)",
    "立体視：左右の絵を、交差法（寄り目で、左目で右、右目で左）で見てください": "Stereo: view cross-eyed (left eye on the right image)",
    "VOICEVOX でセリフを声にしています…": "Turning lines into speech with VOICEVOX…",
    "やめる": "Cancel",
    "セリフを声にできませんでした。\n\n": "Could not synthesize the lines.\n\n",
    "この台本には「話す」があります。VOICEVOX のアプリを起動してから、もう一度再生してください。\n\nVOICEVOX は無料のソフトです（https://voicevox.hiroshiba.jp/）。": "This script has \"say\" lines. Start the VOICEVOX app and play the script again.\n\nVOICEVOX is free software (https://voicevox.hiroshiba.jp/).",
    "動画の説明に、使った声のクレジットを書いてください：": "Please credit the voices in your video description:",
    "日本全体の地形をまとめて保存…": "Save terrain for all of Japan…",
    "日本の地形": "Japan terrain",
    "日本全体の地形は、もう保存してあります。": "Terrain for all of Japan is already saved.",
    "日本全体の地形を保存しました": "Saved terrain for all of Japan",
    "道すじの地形を先読み中": "Prefetching terrain along the route",
    "字 テロップ": "T Telops",
    "テロップの表を選ぶ…": "Choose telop table…",
    "テロップの表なし": "No telop table",
    "テロップの表の見本を保存…": "Save sample telop table…",
    "テロップ": "Telops",
    "テロップの表を読めませんでした。\n\n": "Could not read the telop table.\n\n",
    "テロップの表を選ぶ": "Choose telop table",
    "テロップの表 (*.csv *.txt);;すべてのファイル (*)": "Telop table (*.csv *.txt);;All files (*)",
    "テロップの表 (*.csv *.txt)": "Telop table (*.csv *.txt)",
    "録画するとき、この表のとおりにテロップを出します: ": "Telops shown while recording, from: ",
    "録画するとき、「秒,テロップ」の表のとおりに、画面の下へ大きな文字を出します（動画に写ります）": "While recording, show large captions at the bottom from a \"seconds,text\" table (burned into the video)",
    "テロップの表の見本を保存": "Save sample telop table",
    "✈ 飛ぶ": "✈ Fly",
    "日本の上を、国土地理院の地形と写真の上で飛びます（地上から見ているときだけ）": "Fly over Japan on GSI terrain and aerial photos (only when viewing from the ground)",
    '地球の地上から見ているときに使えます（「🔭 地上から見る」）': 'Available when viewing from the ground on Earth ("🔭 View from ground")',
    "地形と写真があるのは日本のまわりだけです。日本の場所を選んでください": "Terrain and photos are available only around Japan. Choose a place in Japan",
    "行き先へ飛ぶ": "Fly to",
    "街へ": "Cities",
    "自由に飛ぶ（キーボード）": "Free flight (keyboard)",
    "飛ぶのをやめて地面に降りる": "Stop flying and land",
    "日本の地形と写真を表示する": "Show Japan terrain and photos",
    "地形と写真：国土地理院。はじめての場所は、タイルを取ってくるまで少しぼやけます": "Terrain and photos: GSI Japan. New areas look blurry until the tiles arrive",
    "自由に飛ぶ：W/S で速さ、←→ で向き、↑↓ で上下、X で止まる、Esc でやめる。マウスで見回すと、その向きへ進みます": "Free flight: W/S speed, ←→ turn, ↑↓ up/down, X stop, Esc quit. You fly toward where you look",
    "地形があるのは日本のまわりだけです。向きを変えてください": "Terrain is available only around Japan. Please turn around",
    "地面から": "above ground",
    "速さ": "Speed",
    "マッハ": "Mach",
    "W/S：速さ\u3000←→：向き\u3000↑↓：上下\u3000X：止まる\u3000Esc：やめる": "W/S: speed   ←→: turn   ↑↓: up/down   X: stop   Esc: quit",
    "地形・写真：国土地理院": "Terrain & photos: GSI Japan",
    "地形のタイルを取ってこられません（ネットにつながっていますか）": "Cannot download terrain tiles (are you online?)",
    "地形を読み込み中": "Loading terrain",
    '「空を飛ぶ」は、地球の地上にいるときに使えます': '"skyfly" works only on the ground on Earth',
    "地形があるのは日本のまわりだけです": "Terrain is available only around Japan",
    "富士山": "Mt. Fuji",
    "立山・黒部": "Tateyama & Kurobe",
    "槍ヶ岳": "Mt. Yari",
    "阿蘇山": "Mt. Aso",
    "桜島": "Sakurajima",
    "屋久島": "Yakushima",
    "六甲山": "Mt. Rokko",
    "琵琶湖": "Lake Biwa",
    "瀬戸大橋": "Great Seto Bridge",
    "知床": "Shiretoko",
    "十和田湖": "Lake Towada",
    "宮古島": "Miyakojima",
    "♪ BGM": "♪ BGM", "曲を選ぶ…": "Choose music…", "BGMなし": "No music", "BGMの曲を選ぶ": "Choose background music",
    "録画した動画に入れる曲（BGM）を選びます。録画中は鳴らさず、保存した動画にだけ入ります":
        "Choose background music for recordings. It is not played while recording; it is added to the saved video",
    "録画した動画に入れる曲: ": "Music added to recordings: ",
    "音楽 (*.mp3 *.ogg *.oga *.wav *.flac *.m4a *.aac *.opus);;すべてのファイル (*)":
        "Music (*.mp3 *.ogg *.oga *.wav *.flac *.m4a *.aac *.opus);;All files (*)",
    "動画にBGMを入れています…": "Adding music to the video…",
    "動画は保存しましたが、BGMを入れられませんでした。\n\n": "The video was saved, but the music could not be added.\n\n",
    "ドーム（魚眼）表示": "Dome (fisheye) view",
    "ドーム（魚眼）表示：空や宇宙を、プラネタリウムのように円の中にまるごと映します（Ctrl+D）":
        "Dome (fisheye) view: shows the whole sky or space inside a circle, like a planetarium (Ctrl+D)",
    "ドーム表示：地上では天頂が真ん中、見ている方角が下になります。左右にドラッグすると回ります。宇宙では見ている向きが真ん中です。画像や動画は円の入った正方形で保存されます":
        "Dome view: on the ground the zenith is at the center and the direction you face is at the bottom; drag left/right to turn. "
        "In space the view direction is at the center. Pictures and videos are saved as a square containing the circle",
    "地上から、天体望遠鏡や双眼鏡でのぞいたように見ます": "View from the ground as if through a telescope or binoculars",
    "望遠鏡": "Telescope",
    " 望遠鏡 ": " Telescope ",
    "  接眼レンズ ": "  Eyepiece ",
    "  像の向き ": "  Image ",
    "焦点距離の短い接眼レンズほど、倍率が上がります（マウスのホイールや＋−キーでも変えられます）": "Shorter eyepieces give higher magnification (also with the mouse wheel or +/- keys)",
    "自動追尾": "Tracking",
    "地球が回っても、天体が視野から逃げないように望遠鏡を動かします": "Moves the telescope so objects stay in view as the Earth turns",
    "望遠鏡でのぞいています。ドラッグで向きを変え、ホイールで接眼レンズ（倍率）を変えます": "Looking through the telescope. Drag to aim, use the wheel to change eyepiece (magnification)",
    "自動追尾中": "Tracking",
    "双眼鏡 7×50": "Binoculars 7×50",
    "双眼鏡 10×50": "Binoculars 10×50",
    "屈折望遠鏡 口径80mm（焦点距離900mm）": "Refractor 80 mm (focal length 900 mm)",
    "屈折望遠鏡 口径102mm（焦点距離660mm）": "Refractor 102 mm (focal length 660 mm)",
    "反射望遠鏡 口径150mm（焦点距離750mm）": "Newtonian 150 mm (focal length 750 mm)",
    "ドブソニアン 口径200mm（焦点距離1200mm）": "Dobsonian 200 mm (focal length 1200 mm)",
    "シュミットカセグレン 口径203mm（焦点距離2032mm）": "Schmidt-Cassegrain 203 mm (focal length 2032 mm)",
    "ドブソニアン 口径300mm（焦点距離1500mm）": "Dobsonian 300 mm (focal length 1500 mm)",
    "正立（見たままの向き）": "Erect (as seen by eye)",
    "倒立（上下左右が逆）": "Inverted (rotated 180°)",
    "左右反転（天頂プリズムを使ったとき）": "Mirrored (with a star diagonal)",
    "{m:.0f}倍": "{m:.0f}×",
    "実視野 {f}": "true field {f}",
    "見える星 {l:.1f}等まで": "stars to mag {l:.1f}",
    "分解能 {d:.1f}″": "resolution {d:.1f}″",
    "⚠ 倍率が高すぎて、ぼやけます（口径mmの2倍まで）": "⚠ Too much magnification, the image gets blurry (max about 2× aperture in mm)",
    "⚠ 倍率が低すぎて、光がむだになります": "⚠ Too little magnification, some light is wasted",
    "{f:g}mm（見かけ視野 {a:g}°）": "{f:g} mm (apparent field {a:g}°)",
    "〰 黄道": "〰 Ecliptic",
    "黄道（太陽の通り道）を表示します。惑星はこの線の近くを動きます": "Show the ecliptic (the Sun's path). Planets move near this line",
    "空の線": "Sky lines",
    "黄道（太陽の通り道・各月の太陽の位置）": "Ecliptic (Sun's path, with the Sun's position each month)",
    "天の赤道": "Celestial equator",
    "子午線（地上モード）": "Meridian (ground mode)",
    "方位・高度の目盛り（地上モード）": "Azimuth/altitude grid (ground mode)",
    "子午線": "Meridian",
    "黄道": "Ecliptic",
    "春分点": "March equinox",
    "秋分点": "September equinox",
    "夏至点": "June solstice",
    "冬至点": "December solstice",
    "地上と宇宙を行き来するとき、飛び立つ・着陸する様子を見せる": "Animate take-off and landing between ground and space",
    "対流圏（雲や雨ができるところ）": "Troposphere (where clouds and rain form)",
    "成層圏（オゾン層があるところ）": "Stratosphere (home of the ozone layer)",
    "中間圏（流れ星が光るところ）": "Mesosphere (where meteors glow)",
    "熱圏": "Thermosphere",
    "カーマン・ライン（ここから宇宙・高度100 km）": "Kármán line (space begins, 100 km)",
    "熱圏（オーロラが光るところ）": "Thermosphere (where auroras glow)",
    "国際宇宙ステーション（ISS）の高さ（約400 km）": "Altitude of the ISS (about 400 km)",
    "静止衛星の高さ（約3万6千 km）": "Geostationary orbit (about 36,000 km)",
    "宇宙空間": "Outer space",
    "高度": "Altitude",
    "クリックかキーで、すぐに着きます": "Click or press a key to arrive immediately",
    "大気の効果（地上モード：浮き上がり・減光・空の色）": "Atmosphere (ground mode: refraction, extinction, sky colour)",
    "いまの日付では、この探査機は飛んでいません。": "The spacecraft is not flying on the current date.",
    "できごとを押すと、その日へ移ります。": "Click an event to jump to that date.",
    "1恒星日ずつ（星を止める）": "1 sidereal day per step (stars fixed)",
    "1太陽日ずつ（太陽を止める）": "1 solar day per step (Sun fixed)",
    "🌑 大気なし": "🌑 No air",
    "地上から見るとき、空気も地面もないものとして見ます（昼でも星が見え、地平線の下も見える）":
    "In ground view, show the sky as if there were no air and no ground (stars in daytime, sky below the horizon)",
    "大気なし：空気も地面もないものとして見ています（昼でも星が見え、地平線の下も見えます）":
    "No air: viewing as if there were no air and no ground (stars in daytime, sky below the horizon)",
    "1秒に ": "", " 日": " days/s", "コマ送りで、1秒に何日分進めるか": "Days advanced per second when stepping",
    "惑星と月の通った跡（地上モード）": "Paths of planets && the Moon (ground view)", "通った跡を消す": "Clear paths",
    "空の暗さ（光害）": "Sky darkness (light pollution)",
    "地上の風景": "Landscape", "自分の360°写真を読み込む…": "Load my own 360° photo…",
    "風景は「地上から見る」のときに出ます": "The landscape appears in \"View from ground\"",
    "360°写真（正距円筒図）を選ぶ": "Choose a 360° photo (equirectangular)", "画像 (*.png *.jpg *.jpeg *.webp)": "Images (*.png *.jpg *.jpeg *.webp)",
    "画像を読めませんでした。": "Could not read the image.",
    "写真の左はしは、どの方位ですか？（北 = 0、東 = 90、南 = 180、西 = 270）\n"
    "空のところが透明な PNG にすると、星空が見えます。":
    "Which azimuth is the left edge of the photo? (N = 0, E = 90, S = 180, W = 270)\n"
    "Use a PNG with a transparent sky to see the stars.",
    "今夜の空ガイド…": "Tonight's sky guide…", "今夜の空ガイド": "Tonight's sky guide",
    "◀ 前の夜": "◀ Previous night", "今夜": "Tonight", "次の夜 ▶": "Next night ▶",
    "そらみ窓を起動したときに、今夜の空ガイドを出す": "Show tonight's sky guide when Soramado starts",
    "天の川の明るさ": "Milky Way brightness", "控えめ（暗い山の上の見え方）": "Subtle (as from a dark mountain site)",
    "ふつう": "Normal", "明るめ": "Bright", "とても明るい": "Very bright",
    "天の川の写真はダウンロード済みです。もう一度作り直しますか？\n\n": "The Milky Way photo is already downloaded. Make it again?\n\n",
    "ESA の Gaia 衛星が測った約17億個の星の光から作られた、全天の地図（CDS が配信）をダウンロードして、"
    "太陽系から見た空に天の川を表示します。\n\n通信量は約3MB です。よろしいですか？":
    "Download an all-sky map made from the light of about 1.7 billion stars measured by ESA's Gaia satellite "
    "(served by CDS), and show the Milky Way in the sky seen from the solar system.\n\nAbout 3 MB. Continue?",
    "天の川の写真をダウンロードしています…": "Downloading the Milky Way photo…",
    "全天の画像に並べ直しています…": "Building the all-sky image…",
    "天の川の写真を用意しました。\n\n太陽系の近くから見た空と、「地上から見る」の夜空に天の川が出ます。\n"
    "「表示」→「天の川を写真で表示」で、出さないようにもできます。":
    "The Milky Way photo is ready.\n\nIt appears in the sky seen from near the solar system and in the night sky of \"View from ground\".\n"
    "You can turn it off in View → Show the Milky Way photo.",
})
SHOWER_PARENTS_EN = {"qua": "Asteroid 2003 EH1", "lyr": "Comet Thatcher (C/1861 G1)", "eta": "Comet Halley",
                     "sda": "Comet 96P/Machholz", "per": "Comet 109P/Swift–Tuttle", "dra": "Comet 21P/Giacobini–Zinner",
                     "ori": "Comet Halley", "nta": "Comet 2P/Encke", "leo": "Comet 55P/Tempel–Tuttle",
                     "gem": "Asteroid 3200 Phaethon", "urs": "Comet 8P/Tuttle"}

SHOWERS_EN = {"qua": "Quadrantids", "lyr": "April Lyrids", "eta": "Eta Aquariids", "sda": "Southern Delta Aquariids",
              "per": "Perseids", "dra": "October Draconids", "ori": "Orionids", "nta": "Northern Taurids",
              "leo": "Leonids", "gem": "Geminids", "urs": "Ursids"}

# 日食めぐり・絶景（v2.27）
EN.update({
    "10秒/秒（日食をじっくり）": "10 s/s (for eclipses)",
    "いちばんの場所で見る": "Watch from the best place",
    "いちばん長く見える場所": "Longest duration at",
    "その日の日食が見つかりません": "No eclipse found on that date",
    "アイスランド": "Iceland",
    "ルクソール": "Luxor",
    "オーロラ：冬のアイスランド": "Aurora: winter in Iceland",
    "雲海とご来光：富士山の山頂": "Sea of clouds and sunrise: summit of Mt. Fuji",
    "海に映る月の道：犬吠埼の満月": "Moon road on the sea: full moon at Cape Inubo",
    "ダイヤモンド富士：山中湖の冬の夕日": "Diamond Fuji: winter sunset at Lake Yamanaka",
    "南十字星と天の川：石垣島の春の夜": "Southern Cross and Milky Way: spring night on Ishigaki Island",
    "金星の日面通過：2012年6月6日 大阪": "Transit of Venus: June 6, 2012, Osaka",
    "絶景へ行くとき、映画のように空を飛んでいく": "Fly to spectacles like a movie",
    "太陽を見る道具": "Solar viewing",
    "なし（ふつうの見え方）": "None (normal view)",
    "日食グラス": "Eclipse glasses",
    "投影板（科学館の太陽望遠鏡）": "Projection screen (solar telescope)",
    "日食グラスで見ています": "Viewing through eclipse glasses",
    "投影板（太陽望遠鏡の像。上下左右が逆さに映ります）": "Projection screen (the telescope image is upside down and reversed)",
    "太陽が見えていません（太陽の方を向くか、昼の時刻にしてください）": "The Sun is not visible (face the Sun or set a daytime hour)",
    "太陽は画面の外です（太陽の方を向いてください）": "The Sun is off screen (face the Sun)",
    "最初の場所の地形を読みこんでから、録画を始めます…": "Loading the terrain of the first place before recording starts…",
    "夕日が、富士山の頂上にぴったり重なります（ダイヤモンド富士）": "The setting Sun sits exactly on the summit of Mt. Fuji (Diamond Fuji)",
    "南の低い空に、南十字星。その上を天の川が通ります": "The Southern Cross low in the south, with the Milky Way above it",
    "太陽の左のふちから、金星が黒い点になって入ってきます": "Venus enters the Sun's left edge as a black dot",
    "いま太陽は地平線の下です。昼の時刻にすると見えます": "The Sun is below the horizon now. Set a daytime hour to see it",
    "ブラックホールの重力レンズ：いて座A*": "Gravitational lensing of a black hole: Sagittarius A*",
    "土星の環の中を飛ぶ": "Fly through Saturn's rings",
    "雲海の上に、朝日がのぼります（ご来光）。高い山だけが雲から頭を出します": "The sun rises over a sea of clouds. Only the highest peaks rise above it.",
    "海に映る月の光が、まっすぐな道になります（月の道）": "Moonlight reflected on the sea makes a straight road of light.",
    "ブラックホールの重力で、うしろの星空の光が曲がって見えます（重力レンズ）": "The black hole's gravity bends the light of the stars behind it (gravitational lensing).",
    "土星の環は、氷の粒の集まり。マウスのホイールで土星へ近づくと、環の中を進みます": "Saturn's rings are made of countless pieces of ice. Zoom toward Saturn with the mouse wheel to travel through them.",
    "富士山 山頂": "Summit of Mt. Fuji",
    "犬吠埼": "Cape Inubo",
    "グリーンフラッシュ：五島列島・大瀬崎の夕日": "Green flash: sunset at Cape Osezaki, Goto Islands",
    "五島列島・大瀬崎": "Cape Osezaki (Goto Islands)",
    "ハレー彗星：2061年の夏の空": "Halley's Comet: summer sky of 2061",
    "太陽が沈みきる直前、上の縁が一瞬緑に光ります（グリーンフラッシュ）":
        "Just before the sun disappears, its upper rim flashes green for a moment (the green flash)",
    "日本では": "From Japan",
    "日本で見る": "Watch from Japan",
    "日本の皆既日食：2035年9月2日": "Total eclipse in Japan: 2 Sep 2035",
    "日食めぐり": "Eclipse tour",
    "日食めぐり（これから25年の皆既日食・金環日食）": "Eclipse tour (total and annular eclipses in the next 25 years)",
    "日食めぐり（皆既・金環のいちばんの場所へ）…": "Eclipse tour (go to the best place)…",
    "日食を探すには PyEphem（python3-ephem）が必要です。": "PyEphem (python3-ephem) is needed to search for eclipses.",
    "月の影を空から見る：2027年8月2日": "The Moon's shadow from the air: 2 Aug 2027",
    "流星の大出現（いつもの30倍）": "Meteor storm (30× the usual)",
    "流星の大出現：ふたご座流星群": "Meteor storm: Geminids",
    "皆既日食：2027年8月2日 エジプト・ルクソール（6分半）": "Total eclipse: 2 Aug 2027, Luxor, Egypt (6.5 min)",
    "空から影を見る": "Shadow from the air",
    "絶景": "Spectacles",
    "金環日食：2030年6月1日 北海道": "Annular eclipse: 1 Jun 2030, Hokkaido",
    "金環皆既": "Hybrid",
    "長さ": "Duration",
    "「いちばんの場所で見る」で、その場所に立って、皆既（金環）の少し前から10秒/秒で進みます。"
    "コロナ、ダイヤモンドリング、地平線ぐるりの夕焼けを見てください。"
    "「空から影を見る」は、高さ100kmから月の影が地面を走るのを見ます。\n"
    "※ 太陽を直接見ると目を傷めます。本物の日食は、必ず日食グラスなどで観察してください。":
        "\"Watch from the best place\" puts you there shortly before totality (or annularity) at 10 s/s. "
        "Look for the corona, the diamond ring and the sunset glow all around the horizon. "
        "\"Shadow from the air\" shows the Moon's shadow racing across the ground from 100 km up.\n"
        "* Never look at the Sun directly. Always use eclipse glasses for a real eclipse.",
})

# 3D都市モデル（PLATEAU）（v2.28）
EN.update({
    "あべのハルカス": "Abeno Harukas",
    "梅田": "Umeda",
    "大阪城": "Osaka Castle",
    "東京駅・丸の内": "Tokyo Station & Marunouchi",
    "新宿の高層ビル": "Shinjuku skyscrapers",
    "東京スカイツリー": "Tokyo Skytree",
    "東京タワー": "Tokyo Tower",
    "渋谷": "Shibuya",
    "六本木ヒルズ": "Roppongi Hills",
    "虎ノ門ヒルズ": "Toranomon Hills",
    "お台場・レインボーブリッジ": "Odaiba & Rainbow Bridge",
    "池袋サンシャイン60": "Ikebukuro Sunshine 60",
    "横浜みなとみらい": "Yokohama Minato Mirai",
    "名古屋駅": "Nagoya Station",
    "札幌": "Sapporo",
    "福岡・天神": "Fukuoka Tenjin",
    "ビルの街へ（3D都市モデル）": "City skylines (3D city models)",
    "日本の街の建物を立てる（3D都市モデル PLATEAU）": "Show buildings in Japanese cities (PLATEAU 3D city models)",
    "建物を読み込み中": "Loading buildings",
    "建物：国土交通省 Project PLATEAU（3D都市モデル）": "Buildings: MLIT Project PLATEAU (3D city models)",
    "街の建物を立てる（日本：PLATEAU、ニューヨーク：NYC Open Data）": "Show city buildings (Japan: PLATEAU, New York: NYC Open Data)",
    "建物：NYC Open Data（Building Footprints）": "Buildings: NYC Open Data (Building Footprints)",
    "ニューヨーク（マンハッタン）": "New York (Manhattan)",
})

# 軽いモード・メモリの見張り（v2.29）
EN.update({
    "軽いモード（メモリが少ないパソコン向け）": "Light mode (for PCs with little memory)",
    "軽いモードにしました。地形の写真と建物の範囲を小さくします（ふちのなめらかさは、次に起動したときから）":
        "Light mode on: smaller terrain photos and building range (edge smoothing changes after restart)",
    "軽いモードをやめました（ふちのなめらかさは、次に起動したときから）": "Light mode off (edge smoothing changes after restart)",
    "パソコンの空きメモリが少なくなったので、建物や写真を減らしました": "Free memory is low, so buildings and photos were reduced",
})
EN.update({
    "星と星座": "Stars & constellations",
    "太陽系の小さな天体・探査機": "Small bodies & spacecraft",
    "星雲・銀河・宇宙": "Nebulae, galaxies & cosmos",
    "写真": "Photos",
    "地上モード": "Ground mode",
    "追加のデータをダウンロード": "Download extra data",
    "保存したデータの大きさと削除…": "Saved data (size & delete)…",
    "保存したデータ": "Saved data",
    "日本の地形と写真（国土地理院）": "Japan terrain & photos (GSI)",
    "世界の地形と写真": "World terrain & photos",
    "日本の街の建物（PLATEAU）": "Japanese city buildings (PLATEAU)",
    "しゃべった声（VOICEVOX）": "Spoken voices (VOICEVOX)",
    "消す": "Delete",
    "ダウンロードした写真・カタログなど": "Downloaded photos, catalogs, etc.",
    "地形・建物・声は、使った場所や言葉の分だけたまっていきます。消しても、使うときにまた自動で取ってきます。":
        "Terrain, buildings and voices pile up as you use them. If deleted, they are fetched again automatically when needed.",
})
EN.update({
    "時刻と表示": "Time & display",
    "地形を読み込み終えてから飛ぶ（録画では待ち時間を録らない）": "Wait until terrain is loaded before flying (the wait is not recorded)",
})
EN.update({
    "秒": " s",
    "取れないタイルを取り直しています": "Retrying tiles that could not be fetched",
    "秒で出発": " s until departure",
    "取れなかったタイル": "Tiles that could not be fetched",
})
EN.update({
    "ツアー・台本を録画するときは全画面にする（Esc でやめる）": "Go fullscreen when recording tours and scripts (Esc to stop)",
})
EN.update({"ツアー・台本の字幕を動画にも入れる（画面の下に）": "Also put tour/script subtitles into the video (at the bottom)"})
EN.update({
    "皆既月食：2029年1月1日 大阪の真夜中": "Total lunar eclipse: 1 Jan 2029, midnight in Osaka",
    "2029年の元日、真夜中の皆既月食。月が地球の影に入り、赤銅色になります": "A total lunar eclipse just after midnight on New Year's Day 2029: the Moon turns copper-red in Earth's shadow",
})
EN.update({"宇宙から見た月の影：2027年8月2日": "The Moon's shadow seen from space: 2 Aug 2027"})

# サムネイル・ニューヨークの建物（v2.40）
EN.update({
    "サムネイルを作る（YouTube用）…": "Make a thumbnail (for YouTube)…",
    "サムネイルを作る": "Make a thumbnail",
    "そらみ窓で宇宙へ": "Into space with Soramado",
    "下": "Bottom", "真ん中": "Middle", "上": "Top",
    "白と黄色": "White and yellow", "黄色と白": "Yellow and white", "白と水色": "White and cyan", "白と赤": "White and red",
    "大きな文字（1行目）": "Big text (line 1)",
    "2行目": "Line 2",
    "左上の札（なくてもよい）": "Corner badge (optional)",
    "文字の場所": "Text position",
    "文字の色": "Text colors",
    "いまの画面を使います。先に見せたい場面にしてから開いてください。": "Uses the current view. Set up the scene you want before opening this.",
    "サムネイルを保存しました: ": "Saved the thumbnail: ",
    "保存できませんでした: ": "Could not save: ",
})

# お手本の台本（v2.43）
EN.update({
    "お手本の台本（YouTube 動画の台本）": "Example scripts (from the YouTube videos)",
    "再生する": "Play",
    "再生して録画する": "Play and record",
    "コピーを保存して書きかえる…": "Save a copy to edit…",
    "台本のコピーを保存": "Save a copy of the script",
    "みんなの台本を見る・投稿する（GitHub の掲示板）": "Browse and share scripts (GitHub Discussions)",
})
