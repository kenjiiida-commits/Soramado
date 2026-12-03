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
