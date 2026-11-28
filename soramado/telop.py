"""テロップ（動画に焼き込む大きな文字）。

テロップの表は、1行に「秒,テロップ」と書いたテキスト（CSV）。
  秒,テロップ
  0,この宇宙のソフト、プログラミング未経験の私が作りました
  8,コードは一行も自分で書いていません
  1:40,チャンネル登録をお願いします　／　いいだけんじ
- 秒は「8」「8.5」「1:40」（1分40秒）のどれでもよい
- 最初の行が見出し（「秒,テロップ」など）なら飛ばす
- テロップの中の「／」（前後の空白ごと）や「\\n」は改行になる
- テロップを空にすると、その秒からテロップを消す
"""

from __future__ import annotations

import re
from pathlib import Path


class TelopError(ValueError):
    pass


def parse_seconds(s: str) -> float:
    t = s.strip().replace("：", ":").replace("秒", "")
    if ":" in t:
        m, sec = t.split(":", 1)
        return int(m) * 60 + float(sec)
    return float(t)


def tidy(text: str) -> str:
    """表に書いた文字を、画面に出す形にする（「／」は改行）。"""
    t = text.strip().strip('"').replace("\\n", "\n")
    t = re.sub(r"\s*[／]\s*", "\n", t)
    return t.strip()


def parse(text: str) -> list[tuple[float, str]]:
    rows: list[tuple[float, str]] = []
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        line = line.replace("，", ",").replace("\t", ",")
        if "," not in line:
            raise TelopError(f"{n}行目：「秒,テロップ」の形で書いてください: {line.strip()}")
        a, b = line.split(",", 1)
        try:
            sec = parse_seconds(a)
        except ValueError:
            if not rows:
                continue                      # 見出しの行
            raise TelopError(f"{n}行目：秒が読めません: {a.strip()}") from None
        rows.append((sec, tidy(b)))
    if not rows:
        raise TelopError("テロップが1行もありません")
    rows.sort(key=lambda r: r[0])
    return rows


def load(path: str | Path) -> list[tuple[float, str]]:
    raw = Path(path).read_bytes()
    for enc in ("utf-8-sig", "cp932"):
        try:
            return parse(raw.decode(enc))
        except UnicodeDecodeError:
            continue
    raise TelopError("文字コードが読めません（UTF-8 で保存してください）")


def at(track, sec: float) -> tuple[str, float]:
    """その秒に出ているテロップと、出はじめた秒。"""
    cur, since = "", 0.0
    for t, text in track:
        if t <= sec + 1e-9:
            cur, since = text, t
        else:
            break
    return cur, since
