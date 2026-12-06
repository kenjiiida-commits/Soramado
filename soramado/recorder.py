"""画面の画像保存と動画の録画。

動画は ffmpeg に1コマずつ画像を渡して MP4（H.264）にする。
録画中は「1コマ = 1/30秒」として時間やカメラの動きを進めるので、
パソコンの描画が遅くても、できあがる動画はなめらかになる。

BGM は録画中には鳴らさず、「何秒目からどの曲」を覚えておいて、
録画を終えたあとに ffmpeg で動画に重ねる（映像は作り直さない）。
"""

from __future__ import annotations

import shutil
import subprocess
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QStandardPaths
from PySide6.QtGui import QImage

FPS = 30


def _folder(kind) -> Path:
    base = QStandardPaths.writableLocation(kind) or str(Path.home())
    p = Path(base) / "Soramado"
    p.mkdir(parents=True, exist_ok=True)
    return p


def picture_path() -> Path:
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return _folder(QStandardPaths.PicturesLocation) / f"soramado_{stamp}.png"


def video_path() -> Path:
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return _folder(QStandardPaths.MoviesLocation) / f"soramado_{stamp}.mp4"


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None


class VideoRecorder:
    def __init__(self, path: Path, width: int, height: int):
        # H.264 は縦横が偶数である必要があるので、そろえておく
        self.w, self.h = width - width % 2, height - height % 2
        self.path = path
        self.frames = 0
        self.music: list[tuple[float, str | None]] = []   # (動画の何秒目から, 曲のファイル。None は止める)
        self.voices: list[tuple[float, str]] = []         # (動画の何秒目から, 声の wav)
        cmd = ["ffmpeg", "-y", "-loglevel", "error",
               "-f", "rawvideo", "-pix_fmt", "rgb0", "-s", f"{self.w}x{self.h}", "-r", str(FPS), "-i", "-",
               "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
               "-movflags", "+faststart", str(path)]
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)

    def add(self, img: QImage) -> bool:
        if self.proc.poll() is not None:
            return False
        if img.isNull():
            # 一瞬だけ絵が取れなかったとき（ウィンドウの大きさが変わる途中など）は、前のコマをくり返して時間をそろえる
            if getattr(self, "_last", None) is None:
                return True
            data = self._last
        else:
            data = None
        if data is not None:
            try:
                self.proc.stdin.write(data)
            except (BrokenPipeError, OSError):
                return False
            self.frames += 1
            return True
        img = img.convertToFormat(QImage.Format_RGBX8888)
        if img.width() != self.w or img.height() != self.h:
            # 録画中にウィンドウの大きさが変わっても、最初の大きさにそろえる
            img = img.scaled(self.w, self.h)
        data = bytes(img.constBits())[: self.w * self.h * 4]
        self._last = data
        try:
            self.proc.stdin.write(data)
        except (BrokenPipeError, OSError):
            return False
        self.frames += 1
        return True

    @property
    def seconds(self) -> float:
        return self.frames / FPS

    def add_voice(self, path: str):
        """いまの場面から声（wav）を鳴らす。"""
        self.voices.append((self.seconds, str(path)))

    def set_music(self, path: str | None):
        """いまの場面から流す曲を変える（None で止める）。"""
        t = self.seconds
        while self.music and self.music[-1][0] >= t - 1e-6:
            self.music.pop()           # 同じ瞬間に続けて変えたときは、最後のものだけ
        if (self.music[-1][1] if self.music else None) != path:
            self.music.append((t, path))

    def finish(self) -> tuple[bool, str]:
        try:
            self.proc.stdin.close()
        except OSError:
            pass
        self.proc.wait(timeout=120)
        err = self.proc.stderr.read().decode("utf-8", "replace") if self.proc.stderr else ""
        ok = self.proc.returncode == 0 and self.path.is_file() and self.frames > 0
        self.music_error = ""
        if ok and (any(f for _, f in self.music) or self.voices):
            self.music_error = add_music(self.path, self.music, self.seconds, self.voices)
        return ok, err


CHAPTER_MIN = 10.0   # YouTube のチャプターは、1つ10秒以上


def _clock(t: float) -> str:
    t = int(t)
    return f"{t // 3600}:{t // 60 % 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60}:{t % 60:02d}"


def chapters(rows, total: float) -> list[tuple[float, str]]:
    """テロップの記録 [(始まり秒, 文字, …)] → YouTube のチャプター [(秒, 題)]。
    同じ題が続くものはまとめ、10秒より短くなるものは落とす。最初は 0:00 から。3つ未満なら空。"""
    out: list[tuple[float, str]] = []
    for row in rows:
        t, text = float(row[0]), "　".join(x.strip() for x in str(row[1]).splitlines() if x.strip())
        text = " ".join(text.replace("／", "　").split())
        if not text or (out and out[-1][1] == text):
            continue
        if not out:
            out.append((0.0, text))
        elif t - out[-1][0] >= CHAPTER_MIN and total - t >= CHAPTER_MIN:
            out.append((t, text))
    return out if len(out) >= 3 else []


def chapters_text(rows, total: float) -> str:
    return "\n".join(f"{_clock(t)} {text}" for t, text in chapters(rows, total))


END_SNAP = 1.5      # 曲の切れ目から、これ以内で動画が終わるなら「曲の終わり」に合わせる（フェードしない）


def audio_length(path) -> float | None:
    """曲の長さ（秒）。わからなければ None。"""
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                            "-of", "default=nw=1:nk=1", str(path)], capture_output=True, timeout=30)
        v = float(r.stdout.decode().strip())
        return v if v > 0.5 else None
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def end_plan(dur: float, length: float | None, fade_end: float = 3.0):
    """最後の曲の終わり方を決める。戻り値: (鳴らす長さ, フェードアウトの秒数)。

    動画が、曲を何回かくり返したちょうど終わり（前後 END_SNAP 秒）で終わるなら、
    曲の終わりでピタッと止める（少し長いときは、あとは無音。少し短いときは、0.2秒だけでつなぐ）。
    半端なところで終わるなら、fade_end 秒かけて小さくして、動画の終わりに合わせる。
    """
    if length and dur >= length - END_SNAP:
        n = round(dur / length)
        end = n * length
        if n >= 1 and abs(dur - end) <= END_SNAP:
            if end <= dur:
                return end, 0.0
            return dur, min(0.2, dur / 2)
    return dur, min(fade_end, dur / 2)


def music_filter(segments, total: float, fade_end: float = 3.0, voices=(), lengths=None):
    """BGM の区切り [(開始秒, ファイル)] と声 [(開始秒, wav)] から、ffmpeg の入力と filter_complex を作る。
    BGM は短ければくり返し、最後は fade_end 秒かけて小さくする。曲を変えるところは短くつなぐ。
    声があるときは、しゃべっている間だけ BGM を小さくする（サイドチェーン）。
    戻り値: (BGM のファイル, 声のファイル, filter_complex)。何もなければ ([], [], "")"""
    files, parts = [], []
    segs = [(t, f) for t, f in segments if t < total - 0.05]
    for k, (t0, f) in enumerate(segs):
        if not f:
            continue
        t1 = segs[k + 1][0] if k + 1 < len(segs) else total
        dur = t1 - t0
        if dur <= 0.05:
            continue
        last = k + 1 >= len(segs)
        fi = 0.0 if t0 < 0.05 else min(0.3, dur / 4)
        if last:
            dur, fo = end_plan(dur, (lengths or {}).get(f), fade_end)
        else:
            fo = min(0.8, dur / 2)
        j = len(files) + 1                  # 0 番は動画
        files.append(f)
        ms = int(round(t0 * 1000))
        chain = (f"[{j}:a]aresample=48000,aformat=channel_layouts=stereo,atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,"
                 + (f"afade=t=in:d={fi:.3f}," if fi > 0 else "")
                 + (f"afade=t=out:st={max(0.0, dur - fo):.3f}:d={fo:.3f}," if fo > 0 else "")
                 + f"adelay={ms}:all=1[a{len(parts)}]")
        parts.append(chain)
    vfiles, vparts = [], []
    for t0, f in voices:
        if t0 >= total - 0.05:
            continue
        j = len(files) + len(vfiles) + 1
        vfiles.append(f)
        ms = int(round(t0 * 1000))
        vparts.append(f"[{j}:a]aresample=48000,aformat=channel_layouts=stereo,adelay={ms}:all=1[v{len(vparts)}]")
    if not parts and not vparts:
        return [], [], ""
    chains = parts + vparts
    if parts:
        n = len(parts)
        chains.append("".join(f"[a{i}]" for i in range(n))
                      + (f"amix=inputs={n}:normalize=0:dropout_transition=0[mus]" if n > 1 else "anull[mus]"))
    if vparts:
        n = len(vparts)
        chains.append("".join(f"[v{i}]" for i in range(n))
                      + (f"amix=inputs={n}:normalize=0:dropout_transition=0[vox]" if n > 1 else "anull[vox]"))
    if parts and vparts:
        chains.append("[vox]apad,asplit=2[vox1][vox2]")      # 声が終わっても BGM を止めないように
        chains.append("[mus][vox1]sidechaincompress=threshold=0.015:ratio=6:attack=30:release=500[duck]")
        chains.append("[duck][vox2]amix=inputs=2:normalize=0:dropout_transition=0,apad[out]")
    else:
        chains.append(("[mus]" if parts else "[vox]") + "apad[out]")
    return files, vfiles, ";".join(chains)


def add_music(path: Path, segments, total: float, voices=()) -> str:
    """録画した動画に BGM と声を重ねる。うまくいけば ""、だめなら理由（動画は音なしのまま残す）。"""
    last = next((f for _t, f in reversed([sg for sg in segments if sg[0] < total - 0.05])), None)
    lengths = {last: audio_length(last)} if last and Path(last).is_file() else {}
    files, vfiles, graph = music_filter(segments, total, voices=voices, lengths=lengths)
    if not files and not vfiles:
        return ""
    for f in files + vfiles:
        if not Path(f).is_file():
            return f"音のファイルが見つかりません: {f}"
    tmp = path.with_name(path.stem + "_bgm.mp4")
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(path)]
    for f in files:
        cmd += ["-stream_loop", "-1", "-i", str(f)]
    for f in vfiles:
        cmd += ["-i", str(f)]
    cmd += ["-filter_complex", graph, "-map", "0:v", "-map", "[out]", "-c:v", "copy",
            "-c:a", "aac", "-b:a", "192k", "-t", f"{total:.3f}", "-movflags", "+faststart", str(tmp)]
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=600)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return str(exc)
    if r.returncode != 0 or not tmp.is_file():
        tmp.unlink(missing_ok=True)
        return r.stderr.decode("utf-8", "replace")[-600:]
    tmp.replace(path)
    return ""
