"""ユリウス暦の日付と、台本の「追う」「見下ろす」。"""
import os
import time

import pytest

from soramado import astro, script


@pytest.fixture
def tokyo():
    os.environ["TZ"] = "Asia/Tokyo"
    time.tzset()
    yield
    os.environ.pop("TZ", None)
    time.tzset()


def test_julian_prefix_matches_gregorian(tokyo):
    # 1715年のイギリスの暦（ユリウス暦）の4月22日 = グレゴリオ暦の5月3日
    a = script.parse_time("ユリウス暦 1715-04-22 18:07:20")
    b = script.parse_time("1715-05-03 18:07:20")
    assert abs(a - b) < 1e-9
    assert abs(script.parse_time("julian 1715-04-22 18:07:20") - b) < 1e-9


def test_before_1582_is_julian_and_round_trips(tokyo):
    # 1582年10月4日（ユリウス暦）の次の日が、10月15日（グレゴリオ暦）
    assert abs(script.parse_time("1582-10-04 12:00") + 1 - script.parse_time("1582-10-15 12:00")) < 1e-9
    jd = script.parse_time("628-04-10 10:00")
    lt = astro.local_from_jd(jd)
    assert (lt.year, lt.month, lt.day, lt.hour) == (628, 4, 10, 10)


def test_julian_bad_date():
    with pytest.raises(script.ScriptError):
        script.parse_time("ユリウス暦 1700-02-30")


def test_new_commands_parse():
    cmds = script.parse("追う 太陽\n追う なし\n見下ろす\n見下ろす 18.7 5.6 サハラ\n")
    assert [c.op for c in cmds] == ["追う", "追う", "見下ろす", "見下ろす"]
    with pytest.raises(script.ScriptError):
        script.parse("追う\n")


def test_sixteen_directions():
    assert script.look_direction(["東北東", "10"]) == (67.5, 10.0)
    assert script.look_direction(["wnw"]) == (292.5, 30.0)


def test_compare_and_moon_orbit_parse():
    cmds = script.parse("比べる 月 2026-05-31 17:45\n比べる なし\n軌道 月\n軌道 オフ\n")
    assert [c.op for c in cmds] == ["比べる", "比べる", "軌道", "軌道"]


def test_orbit_focus_small_body():
    from soramado import script as s, smallbodies as sb
    assert s.small_body_key("フェートン") == "phaethon"
    assert s.small_body_key("Phaethon") == "phaethon"
    assert s.small_body_key("オン") is None
    s.parse("軌道 フェートン\n軌道 エンケ彗星\n軌道 オン")
    b = sb.BY_KEY["phaethon"]
    assert abs(b.a * (1 - b.e) - 0.14) < 0.005          # 近日点距離 約0.14AU


def test_compare_planet_and_halley_returns():
    from datetime import datetime, timezone
    import numpy as np
    from soramado import astro, smallbodies as sb
    from soramado.view import SpaceView
    jd = astro.jd_from_datetime(datetime(2027, 2, 20, tzinfo=timezone.utc))
    d = SpaceView.geo_distance("mars", jd) * astro.AU_KM
    assert 1.00e8 < d < 1.03e8                        # 2027年2月の火星の接近は約1億km
    for y, m, dd, near in ((1986, 2, 9, 0.59), (1910, 4, 20, 0.59), (2061, 7, 28, 0.59)):
        jd = astro.jd_from_datetime(datetime(y, m, dd, tzinfo=timezone.utc))
        assert abs(np.linalg.norm(sb.position(sb.BY_KEY["halley"], jd)) - near) < 0.02


def test_unkai_and_rings_parse():
    from soramado import script as s, nebulae as N
    assert s.parse_unkai("800m") == 0.8 and s.parse_unkai("なし") == 0.0
    s.parse("雲海 2.4km\n雲海 なし\n環の中へ\n環の中へ 1km")
    i = N.sgra_index()
    assert N.NEBULAE[i].type == "bh" and abs(N.NEBULAE[i].ly - 26680) < 1


def test_kepler_converges_for_comets():
    import math
    from soramado import smallbodies as sb
    for b in sb.SMALL_BODIES:
        for k in range(4000):
            m = -math.pi + k * 2 * math.pi / 4000
            e = sb._kepler(m, b.e)
            assert abs(e - b.e * math.sin(e) - math.remainder(m, 2 * math.pi)) < 1e-9


def test_light_delay_parse():
    from soramado import script as s
    s.parse("光の遅れ オン\n光の遅れ オフ")
