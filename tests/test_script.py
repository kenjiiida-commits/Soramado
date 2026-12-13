import pytest

from soramado import script as S
from soramado.galaxies import LY_AU


def test_sample_parses():
    cmds = S.parse(S.SAMPLE)
    ops = {c.op for c in cmds}
    assert {"時刻", "地上", "宇宙へ", "飛ぶ", "引く", "着陸", "字幕", "待つ", "回る"} <= ops


def test_english_aliases_and_comments():
    cmds = S.parse("fly jupiter  # go\nwait 2\ncaption Hello # not a comment\nzoom 30au\n")
    assert [c.op for c in cmds] == ["飛ぶ", "待つ", "字幕", "引く"]
    assert cmds[2].text == "Hello # not a comment"


def test_errors_have_line_numbers():
    with pytest.raises(S.ScriptError) as e:
        S.parse("飛ぶ 月\nとぶ 火星\n待つ ながく\n線 虹 オン\n")
    msg = str(e.value)
    assert "2行目" in msg and "3行目" in msg and "4行目" in msg


def test_distances():
    assert abs(S.parse_distance("100億光年") - 1e10 * LY_AU) < 1
    assert S.parse_distance("30AU") == 30
    assert abs(S.parse_distance("1,000光年") - 1000 * LY_AU) < 1e-6
    with pytest.raises(S.ScriptError):
        S.parse_distance("とても遠く")


def test_time_and_look():
    assert S.parse_time("今") == "now"
    assert S.parse_time("日の入り") == "日の入り"
    jd = S.parse_time("2026/12/24 21:00")
    assert 2461398 < jd < 2461400
    assert S.look_direction(["南", "40"]) == (180.0, 40.0)
    assert S.look_direction(["土星"]) is None


def test_dome_command():
    cmds = S.parse("ドーム オン\ndome off\n")
    assert [c.op for c in cmds] == ["ドーム", "ドーム"]
    with pytest.raises(S.ScriptError):
        S.parse("ドーム たぶん")


def test_voice_commands():
    cmds = S.parse("声 ずんだもん あまあま\n声の速さ 1.2\n話す 土星へ行くのだ！ #1\n話しながら 見て\n話すテロップ オフ\n")
    assert [c.op for c in cmds] == ["声", "声の速さ", "話す", "話しながら", "話すテロップ"]
    assert cmds[2].text == "土星へ行くのだ！ #1"
    with pytest.raises(S.ScriptError):
        S.parse("声の速さ はやい")
    with pytest.raises(S.ScriptError):
        S.parse("話す")


def test_stereo_commands():
    cmds = S.parse("立体視 赤青\n立体の強さ 2\nstereo none\n")
    assert [c.op for c in cmds] == ["立体視", "立体の強さ", "立体視"]
    assert S.parse_stereo("平行") == "parallel" and S.parse_stereo("なし") is None
    with pytest.raises(S.ScriptError):
        S.parse("立体視 ななめ")


def test_sky_commands():
    cmds = S.parse("雲 半分\nオーロラ 磁気嵐\nclouds none\naurora none\n")
    assert [c.op for c in cmds] == ["雲", "オーロラ", "雲", "オーロラ"]
    assert S.parse_clouds("くもり") == 1.0 and S.parse_aurora("ふつう") == 1.0
    with pytest.raises(S.ScriptError):
        S.parse("雲 たくさん")


def test_estimate_and_fit():
    from soramado import script as s
    t = "時刻 2026-12-01 18:00\n待つ 9\n回る 10 5\n飛ぶ 月\n字幕 待つ 100\n待つ 3 # メモ\n"
    total, var = s.estimate(s.parse(t))
    assert total == 17.0 and var == {"飛ぶ": 1}
    out, d = s.fit_last_wait(t, 20)
    assert d == 3.0 and "待つ 6 # メモ" in out
    assert s.estimate(s.parse(out))[0] == 20.0
    import pytest
    with pytest.raises(s.ScriptError):
        s.fit_last_wait(t, 5)
    assert s.fmt_sec(117) == "1分57秒" and s.fmt_sec(9.5) == "9.5秒"


def test_editor_helpers():
    from soramado import script_editor as e
    t = "待つ 4\nあいう\n回る 5 2\n待つ x\n"
    bad, msgs = e.check(t)
    assert bad == {2, 4} and msgs[0].startswith("2行目")
    assert e.command_at(t, 3) == 4.0 and e.command_at(t, 5) == 6.0


def test_write_srt(tmp_path):
    from soramado.app import MainWindow
    p = tmp_path / "a.srt"
    MainWindow.write_srt(p, [(0.0, "大阪の空\n\n今月", 9.0), (61.5, "流星", 3723.25)])
    t = p.read_text(encoding="utf-8")
    assert "1\n00:00:00,000 --> 00:00:09,000\n大阪の空\n今月\n" in t
    assert "2\n00:01:01,500 --> 01:02:03,250\n流星\n" in t


def test_moonpack_extract(tmp_path, monkeypatch):
    import io, zipfile
    from soramado import moonpack
    monkeypatch.setattr(moonpack, "texture_dir", lambda: tmp_path)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("sat_io.jpg", b"x"); z.writestr("../evil.jpg", b"y"); z.writestr("readme.txt", b"z")
    assert moonpack.extract(buf.getvalue()) == ["io"]
    assert (tmp_path / "sat_io.jpg").exists() and not (tmp_path.parent / "evil.jpg").exists()
    assert moonpack.installed() == ["io"]


def test_synchronous_moon_faces_planet():
    import numpy as np
    from soramado.view import body_orientation
    from soramado.bodies import BY_KEY
    from soramado import satellites as sats
    jd = 2461376.0
    for key in ("io", "rhea", "iapetus"):
        R = body_orientation(BY_KEY[key], jd)
        r = sats.offset(sats.BY_KEY[key], jd)
        x = R[:, 0]
        assert np.dot(x, -r / np.linalg.norm(r)) > 0.95          # 経度0度が惑星の方
        r2 = sats.offset(sats.BY_KEY[key], jd + 0.01)
        v = (r2 - r) / np.linalg.norm(r2 - r)
        assert np.dot(-R[:, 1], v) > 0.9                          # 西経90度が進む方


def test_conart_geometry_hits_anchor_stars():
    import json
    import numpy as np
    from soramado.stars import StarCatalog, DATA_DIR
    from soramado.view import _conart_geometry
    cat = StarCatalog()
    art = json.load(open(DATA_DIR / "conart" / "conart.json", encoding="utf-8"))["art"]
    hip = {int(h): i for i, h in enumerate(cat.hip) if int(h) > 0}
    for cid in ("Ori", "UMa", "Sco", "Cas"):
        it = art[cid][0]
        pts = [(a[0], a[1], cat.dir[hip[a[2]]]) for a in it["anchors"]]
        o, u, v = _conart_geometry(pts, it["size"])
        for x, y, d in pts:
            p = o + x / it["size"][0] * u + y / it["size"][1] * v
            assert np.dot(p / np.linalg.norm(p), d) > np.cos(np.radians(0.05))


def test_diurnal_trail_rotates_about_pole():
    import numpy as np
    from soramado import astro
    axis = astro.equatorial_to_ecliptic(np.array([0.0, 0.0, 1.0]))
    # 光跡の点は、どれも天の北極からの角度が同じ（円を描く）
    from soramado.view import SpaceView
    class Fake:
        DIU_STEPS = 72
        class stars:
            count = 2
            mag = np.array([0.0, 1.0])
            dir = np.array([[1.0, 0, 0], [0, 0.6, 0.8]])
    pts = SpaceView._diurnal_points(Fake, -2, 2, 0.5)
    pts = pts.reshape(-1, 2, 3).reshape(-1, 3)
    ang = pts @ axis
    assert len(set(np.round(ang, 5))) == 2


def test_meteor_command():
    from soramado import script as s
    c = s.parse("流星 多め\nmeteors ふつう\n")
    assert [x.op for x in c] == ["流星", "流星"]
    import pytest
    with pytest.raises(s.ScriptError):
        s.parse("流星 すごく\n")


def test_constellation_speech():
    from soramado.constellation_speech import SPEECH
    from soramado.constellation_info import INFO
    for k, t in SPEECH.items():
        assert k in INFO
        assert t.endswith("。") and "である" not in t
    visible = [k for k, (s, _t) in INFO.items() if "見えない" not in s]
    assert all(k in SPEECH for k in visible)


def test_shrink(tmp_path):
    import shutil
    import subprocess
    import pytest
    from pathlib import Path
    from soramado import shrink
    from PySide6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])  # noqa: F841
    assert shrink.sheet_times(0) == []
    assert len(shrink.sheet_times(590)) == 60
    assert len(shrink.sheet_times(3600)) <= 72
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg がない")
    src = tmp_path / "soramado_test.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=1280x720:rate=30:duration=12",
                    "-f", "lavfi", "-i", "sine=duration=12", "-shortest", "-c:v", "libx264", "-c:a", "aac", str(src)],
                   check=True)
    (tmp_path / "soramado_test_テロップ.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nあ\n", encoding="utf-8")
    d = shrink.make(src)
    names = sorted(p.name for p in Path(d).iterdir())
    assert "soramado_test_小さい版.mp4" in names and "soramado_test_テロップ.srt" in names
    assert any(n.startswith("soramado_test_一覧_") for n in names)
    assert abs(shrink.duration(Path(d) / "soramado_test_小さい版.mp4") - 12) < 0.5


def test_nyc_buildings():
    import io
    import json
    from soramado import nycbldg, plateau
    lat, lon = 40.7484, -73.9857                      # エンパイア・ステート・ビル
    assert plateau.has_buildings(lat, lon) and not plateau.in_japan(lat, lon)
    cells = plateau.meshes_around_any(lat, lon, 1.5)
    assert cells and all(nycbldg.is_cell(c) for c in cells)
    c = nycbldg.cell(lat, lon)
    assert cells[0] == c
    la, lo = plateau.center_any(c)
    assert abs(la - lat) < 0.01 and abs(lo - lon) < 0.02
    assert "within_box" in nycbldg.url_for(c)
    d = 0.0002
    sq = [[lon - d, lat - d], [lon + d, lat - d], [lon + d, lat + d], [lon - d, lat + d], [lon - d, lat - d]]
    gj = {"features": [
        {"properties": {"height_roof": "1250", "ground_elevation": "50", "feature_code": "2100"},
         "geometry": {"type": "MultiPolygon", "coordinates": [[sq]]}},
        {"properties": {"height_roof": "30", "ground_elevation": "50", "feature_code": "2110"},
         "geometry": {"type": "Polygon", "coordinates": [sq]}},
    ]}
    b = nycbldg.parse_geojson(io.BytesIO(json.dumps(gj).encode()), c)
    assert len(b) == 1
    ring, zb, zt, u = b[0]
    assert abs(zt - zb - 381.0) < 0.1 and u == 1 and ring.shape == (4, 2)
    v = plateau.build_vertices(b, la, lo)
    assert len(v) > 0
    assert nycbldg.parse_geojson(io.BytesIO(json.dumps(gj).encode()), nycbldg.cell(lat + 0.02, lon)) == []


def test_thumbnail():
    from PySide6.QtGui import QColor, QImage
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from soramado import thumbnail
    src = QImage(1600, 1000, QImage.Format_RGB32)
    src.fill(QColor(10, 20, 60))
    out = thumbnail.make(src, "マンハッタン上空を飛ぶ", "そらみ窓", "ずんだもん解説", "下", "白と黄色")
    assert (out.width(), out.height()) == (1280, 720)
    assert out.pixelColor(640, 650) != QColor(10, 20, 60) or out.pixelColor(640, 600) != QColor(10, 20, 60)


def test_plateau_lod2():
    import io
    from soramado import plateau
    la, lo = 34.6459, 135.5135
    d = 0.0001

    def pl(pts):
        flat = " ".join(f"{a} {b} {c}" for a, b, c in pts + [pts[0]])
        return (f"<gml:Polygon><gml:exterior><gml:LinearRing><gml:posList>{flat}</gml:posList>"
                f"</gml:LinearRing></gml:exterior></gml:Polygon>")

    def surf(kind, polys):
        mem = "".join(f"<gml:surfaceMember>{pl(p)}</gml:surfaceMember>" for p in polys)
        return (f"<bldg:boundedBy><bldg:{kind}><bldg:lod2MultiSurface><gml:MultiSurface>{mem}"
                f"</gml:MultiSurface></bldg:lod2MultiSurface></bldg:{kind}></bldg:boundedBy>")

    A, B, C, D = (la, lo, 0), (la, lo + d, 0), (la + d, lo + d, 0), (la + d, lo, 0)
    top = lambda p, z: (p[0], p[1], z)
    walls = [[A, B, top(B, 30), top(A, 30)], [B, C, top(C, 30), top(B, 30)],
             [C, D, top(D, 30), top(C, 30)], [D, A, top(A, 30), top(D, 30)]]
    roof = [[top(A, 30), top(B, 30), (la + d / 2, lo + d, 40), (la + d / 2, lo, 40)],
            [top(C, 30), top(D, 30), (la + d / 2, lo, 40), (la + d / 2, lo + d, 40)]]
    gable = [[top(B, 30), top(C, 30), (la + d / 2, lo + d, 40)], [top(D, 30), top(A, 30), (la + d / 2, lo, 40)]]
    lod1 = ("<bldg:lod1Solid><gml:Solid><gml:exterior><gml:CompositeSurface>"
            + "".join(f"<gml:surfaceMember>{pl(p)}</gml:surfaceMember>" for p in [[A, D, C, B], [top(A, 35), top(B, 35), top(C, 35), top(D, 35)]] + walls)
            + "</gml:CompositeSurface></gml:exterior></gml:Solid></bldg:lod1Solid>")
    xml = ('<core:CityModel xmlns:core="http://www.opengis.net/citygml/2.0" xmlns:gml="http://www.opengis.net/gml" '
           'xmlns:bldg="http://www.opengis.net/citygml/building/2.0"><core:cityObjectMember><bldg:Building>'
           '<bldg:usage>401</bldg:usage>' + lod1 + surf("WallSurface", walls + gable) + surf("RoofSurface", roof)
           + surf("GroundSurface", [[A, D, C, B]]) + '</bldg:Building></core:cityObjectMember>'
           '<core:cityObjectMember><bldg:Building>' + lod1 + '</bldg:Building></core:cityObjectMember></core:CityModel>')
    b = plateau.parse_citygml(io.BytesIO(xml.encode()))
    assert len(b) == 2 and b[0][0] == "lod2" and not isinstance(b[1][0], str)
    assert b[0][2] == 0 and b[0][3] == 40 and b[0][4] == 1
    v = plateau.build_vertices(b, la, lo)
    roofv = v[v[:, 4] < -50]
    assert len(roofv) > 0 and len(v) > len(roofv)
    wallv = v[v[:, 4] > -50]
    assert wallv[:, 4].min() < -1 and abs(wallv[:, 4].max() - 40) < 1e-3


def test_plateau_tri3_orientation():
    import numpy as np
    from soramado import plateau
    L = np.array([[0, 0, 0], [10, 0, 0], [10, 0, 5], [4, 0, 5], [4, 0, 20], [0, 0, 20]], float)
    for pts in (L, L[::-1].copy(), L[:, [1, 0, 2]].copy()):
        tris = plateau._tri3(pts)
        area = sum(0.5 * np.linalg.norm(np.cross(pts[b] - pts[a], pts[c] - pts[a])) for a, b, c in tris)
        assert abs(area - (10 * 5 + 4 * 15)) < 1e-6


def test_castle_like_roofs():
    import numpy as np
    from soramado import plateau
    la, lo = 34.6873, 135.5259
    surfs = []
    for t in range(5):                                  # 5段の屋根（四方に傾いた面）
        w, z0 = 0.00015 - t * 0.00002, 20 + t * 8
        c = [(la - w, lo - w), (la - w, lo + w), (la + w, lo + w), (la + w, lo - w)]
        for k in range(4):
            a, b = c[k], c[(k + 1) % 4]
            surfs.append((1, np.array([[a[0], a[1], z0], [b[0], b[1], z0], [la, lo, z0 + 4]])))
    assert plateau._castle_like(surfs)
    assert not plateau._castle_like(surfs[:4])
    v = plateau.build_vertices([("lod2", surfs, 0.0, 60.0, 0)], la, lo)
    assert int(v[0, 5]) == plateau.CASTLE and (v[:, 3] == -200).all()


def test_bundled_daihon():
    from soramado import daihon, script
    items = daihon.scripts()
    assert len(items) >= 30
    for num, title, path in items:
        assert title and not title.startswith(num + "_")
        script.parse(path.read_text(encoding="utf-8"))


def test_planet_orbit_band_thickens_only_in_planets_mode():
    import math
    from soramado import view as V

    class Stub:
        orbit_focus = "__planets__"
        _fov = 60.0
    cls = next(c for c in vars(V).values() if isinstance(c, type) and hasattr(c, "_orbit_band"))
    s = Stub()
    b = cls._orbit_band(s, "venus", 1.0, (2.5, 0.0, 0.0), 1000)
    assert len(b) == 3 and b[0] < 1.0 < b[2] and b[2] - b[0] < 0.05
    s.orbit_focus = None
    assert cls._orbit_band(s, "venus", 1.0, (2.5, 0.0, 0.0), 1000) == (1.0,)
    s.orbit_focus = "__planets__"
    assert cls._orbit_band(s, "halley", 1.0, (2.5, 0.0, 0.0), 1000) == (1.0,)


def test_bundled_venus_transit_script_parses():
    from pathlib import Path
    from soramado import script
    p = next(Path(__file__).resolve().parent.parent.joinpath("soramado/data/daihon").glob("24_*.txt"))
    cmds = script.parse(p.read_text(encoding="utf-8"))
    ops = {c.op for c in cmds}
    assert "テロップ" in ops and "場所" in ops
    speeds = [c.text.strip() for c in cmds if c.op == "速さ"]
    assert set(speeds) <= {"実時間", "1分/秒", "10分/秒", "1時間/秒"}


def test_journey_start_time_keeps_local_hour():
    from soramado.view import journey_start_jd
    # 大阪の昼（UT 4:00）から、2か月後の山中湖の夕方（UT 7:00）へ：出発時の時刻は、行き先の日の「土地の昼」
    jd0 = 2461387.6667          # 2026-12-13 4:00 UT
    jd1 = 2461438.7917          # 2027-02-02 7:00 UT
    js = journey_start_jd(jd0, 135.5, jd1, 138.86)
    assert jd1 - 0.5 < js < jd1
    h0 = ((jd0 + 0.5) % 1) * 24 + 135.5 / 15
    hs = ((js + 0.5) % 1) * 24 + 138.86 / 15
    assert abs((hs - h0 + 12) % 24 - 12) < 0.01
    assert journey_start_jd(jd0, 135.5, jd0 + 0.2, 135.5) == jd0     # 同じ日のうちなら、そのまま


def test_new_spectacles_and_sun_tool_parse():
    from soramado import script
    assert script.parse_spectacle("ダイヤモンド富士") == "diamondfuji"
    assert script.parse_spectacle("南十字星") == "crux"
    assert script.parse_spectacle("金星の日面通過") == "transit2012"
    assert script.parse_sun_tool("日食グラス") == "glasses"
    assert script.parse_sun_tool("投影板") == "projection"
    assert script.parse_sun_tool("なし") == ""
    cmds = script.parse("旅 ダイヤモンド富士\n太陽の道具 投影板\n")
    assert [c.op for c in cmds] == ["旅", "太陽の道具"]
    import pytest
    with pytest.raises(script.ScriptError):
        script.parse("太陽の道具 サングラス\n")


def test_every_journey_spectacle_has_a_note():
    from soramado.app import MainWindow
    for k in MainWindow.JOURNEY_KEYS:
        assert k in MainWindow.SPECTACLE_NOTES
