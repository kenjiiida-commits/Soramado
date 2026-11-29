"""台本のナレーション：VOICEVOX（ずんだもん など）にしゃべってもらう。

VOICEVOX のアプリを起動しておくと、パソコンの中（http://127.0.0.1:50021）で声を作ってくれる。
作った声は ~/.cache/soramado/voice/ に残すので、同じセリフは2回目からすぐ出る。
動画に入れるときは「VOICEVOX:ずんだもん」のように、使った声のクレジットを書くこと（VOICEVOX の利用規約）。
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import urllib.error
import urllib.parse
import urllib.request
import wave
from pathlib import Path

ENGINE = "http://127.0.0.1:50021"
DEFAULT_SPEAKER = 3          # ずんだもん（ノーマル）
DEFAULT_NAME = "ずんだもん"


class VoiceError(RuntimeError):
    pass


def cache_dir() -> Path:
    from PySide6.QtCore import QStandardPaths
    base = QStandardPaths.writableLocation(QStandardPaths.GenericCacheLocation) or str(Path.home() / ".cache")
    d = Path(base) / "soramado" / "voice"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _get(path: str, timeout=3.0):
    with urllib.request.urlopen(ENGINE + path, timeout=timeout) as r:
        return r.read()


def _post(path: str, body: bytes | None = None, timeout=60.0):
    req = urllib.request.Request(ENGINE + path, data=body if body is not None else b"", method="POST",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def available() -> bool:
    try:
        _get("/version", timeout=1.5)
        return True
    except Exception:
        return False


_SPEAKERS = None


def speakers():
    """[(キャラの名前, スタイルの名前, id)]"""
    global _SPEAKERS
    if _SPEAKERS is None:
        data = json.loads(_get("/speakers", timeout=5.0))
        _SPEAKERS = [(sp["name"], st["name"], int(st["id"])) for sp in data for st in sp.get("styles", [])]
    return _SPEAKERS


def resolve(spec: str) -> tuple[int, str]:
    """「ずんだもん」「ずんだもん あまあま」「3」→ (id, クレジットに書く名前)。"""
    t = spec.strip()
    if t.isdigit():
        sid = int(t)
        for name, _style, i in speakers():
            if i == sid:
                return sid, name
        return sid, DEFAULT_NAME
    parts = t.replace("　", " ").split()
    name = parts[0]
    style = parts[1] if len(parts) > 1 else None
    cands = [(n, s, i) for n, s, i in speakers() if n == name or n.startswith(name)]
    if not cands:
        raise VoiceError(f"VOICEVOX に「{name}」という声が見つかりません")
    if style:
        for n, s, i in cands:
            if s == style or s.startswith(style):
                return i, n
        raise VoiceError(f"「{name}」に「{style}」というスタイルがありません（{'・'.join(s for _, s, _ in cands)}）")
    return cands[0][2], cands[0][0]


def wav_seconds(path: str | Path) -> float:
    with wave.open(str(path), "rb") as w:
        return w.getnframes() / float(w.getframerate())


def synth(text: str, speaker: int = DEFAULT_SPEAKER, speed: float = 1.0) -> Path:
    """セリフを声にする（できたら wav のパス）。前に作ったものがあればそれを使う。"""
    key = hashlib.sha1(f"{speaker}|{speed:.3f}|{text}".encode("utf-8")).hexdigest()[:20]
    out = cache_dir() / f"{key}.wav"
    if out.exists() and out.stat().st_size > 44:
        return out
    try:
        q = json.loads(_post(f"/audio_query?speaker={speaker}&text={urllib.parse.quote(text)}", timeout=30.0))
        q["speedScale"] = float(speed)
        q["postPhonemeLength"] = max(float(q.get("postPhonemeLength", 0.1)), 0.15)
        wav = _post(f"/synthesis?speaker={speaker}", json.dumps(q).encode("utf-8"), timeout=120.0)
    except urllib.error.URLError as e:
        raise VoiceError("VOICEVOX につながりません。VOICEVOX のアプリを起動してから、もう一度やってください") from e
    tmp = out.with_suffix(".part")
    tmp.write_bytes(wav)
    tmp.replace(out)
    return out


_player = None


def play(path: str | Path):
    """録画していないとき、その場で声を鳴らす（鳴らせなければ何もしない）。"""
    global _player
    for cmd in ("pw-play", "paplay", "aplay"):
        exe = shutil.which(cmd)
        if exe:
            try:
                _player = subprocess.Popen([exe, str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError:
                continue
            return


def stop():
    global _player
    if _player is not None and _player.poll() is None:
        _player.terminate()
    _player = None
