"""1900年より前の時刻が、昔の地方時（東京 +9:18:59）でずれないこと。"""
import os
import time

from soramado import astro, script


def test_1715_london_eclipse_uses_standard_offset(monkeypatch):
    monkeypatch.setenv("TZ", "Asia/Tokyo")
    time.tzset()
    try:
        jd = script.parse_time("1715-05-03 18:07:20")
        utc = astro.datetime_from_jd(jd)
        assert (utc.hour, utc.minute) == (9, 7)
        local = astro.local_from_jd(jd)
        assert local.utcoffset().total_seconds() == 9 * 3600
        assert (local.hour, local.minute) == (18, 7)
        # いまの日時は、これまでどおり
        jd2 = script.parse_time("2027-08-02 19:06")
        assert astro.datetime_from_jd(jd2).hour == 10
    finally:
        os.environ.pop("TZ", None)
        time.tzset()
