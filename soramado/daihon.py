"""そらみ窓に入っている「お手本の台本」（YouTube 動画に使った台本）。"""
from __future__ import annotations

import re
from pathlib import Path

DIR = Path(__file__).resolve().parent / "data" / "daihon"


def title_of(path: Path) -> str:
    """1行目の「# そらみ窓 台本N「題」（説明）」から、メニューに出す名前を作る。"""
    try:
        first = path.read_text(encoding="utf-8").splitlines()[0]
    except (OSError, IndexError, UnicodeDecodeError):
        return path.stem
    m = re.search(r"「(.+?)」(?:（(.+?)）)?", first)
    if not m:
        return path.stem
    t = m.group(1)
    note = m.group(2) or ""
    for k, v in (("掛け合い", "掛け合い"), ("テロップ", "テロップ"), ("English", "English"), ("Español", "Español"),
                 ("Français", "Français"), ("العربية", "العربية")):
        if k in note:
            t += f"（{v}）"
            break
    return t


def scripts():
    """[(番号, 名前, 場所)]（番号の順）"""
    out = []
    for p in sorted(DIR.glob("*.txt")):
        num = p.name.split("_", 1)[0]
        out.append((num, title_of(p), p))
    return out
