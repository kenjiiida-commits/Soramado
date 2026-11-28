import pytest

from soramado import telop as T


def test_parse_table():
    rows = T.parse("秒,テロップ\n0,はじめ\n1:40,チャンネル登録　／　いいだけんじ\n8, まんなか, カンマ入り\n")
    assert rows[0] == (0.0, "はじめ") and rows[1] == (8.0, "まんなか, カンマ入り")
    assert rows[2] == (100.0, "チャンネル登録\nいいだけんじ")
    assert T.at(rows, 9) == ("まんなか, カンマ入り", 8.0) and T.at(rows, -1) == ("", 0.0)


def test_errors():
    with pytest.raises(T.TelopError):
        T.parse("秒,テロップ\n")
    with pytest.raises(T.TelopError):
        T.parse("0,a\nx,b\n")
