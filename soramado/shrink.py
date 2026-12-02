"""録った動画を、Claude に見せる用に小さくする。

大きな録画（数百MB）はそのままでは送れないので、
・横640・10コマ/秒・音はモノラルの「小さい版」（長さ・時刻は元と同じ）
・10秒ごとの場面を時刻つきで並べた「一覧画像」
・同じ名前の字幕ファイル（.srt）
を1つのフォルダ「〇〇_Claude用」にまとめる。きりはり窓の「相談用 zip」と同じ考え方。
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

SMALL_ARGS = ["-vf", "scale=640:-2,fps=10", "-c:v", "libx264", "-preset", "veryfast", "-crf", "32",
              "-pix_fmt", "yuv420p", "-c:a", "aac", "-ac", "1", "-b:a", "32k", "-movflags", "+faststart"]


def out_dir(src: Path) -> Path:
    return src.with_name(src.stem + "_Claude用")


def small_cmd(src: Path, dst: Path) -> list[str]:
    return ["ffmpeg", "-v", "error", "-y", "-nostdin", "-i", str(src)] + SMALL_ARGS + [str(dst)]


def duration(src: Path) -> float:
    try:
        o = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(src)],
                           capture_output=True, text=True, timeout=60).stdout
        return float(o.strip())
    except (ValueError, OSError, subprocess.SubprocessError):
        return 0.0


def sheet_times(dur: float, step: float = 10.0) -> list[float]:
    """一覧画像に並べる時刻（10秒ごと。長い動画は間をあける）"""
    if dur <= 0:
        return []
    while dur / step > 72:
        step *= 2
    n = int(dur // step) + 1
    return [min(k * step, max(0.0, dur - 0.2)) for k in range(n)]


def contact_sheets(src: Path, dst_dir: Path, dur: float, per_sheet: int = 24, cols: int = 4) -> list[Path]:
    from PySide6.QtGui import QColor, QFont, QImage, QPainter
    times = sheet_times(dur)
    tmp = Path(tempfile.mkdtemp(prefix="soramado_sheet_"))
    frames = []
    try:
        for k, t in enumerate(times):
            f = tmp / f"{k:03d}.jpg"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-nostdin", "-ss", f"{t:.2f}", "-i", str(src),
                            "-frames:v", "1", "-vf", "scale=400:-2", str(f)], capture_output=True, timeout=120)
            if f.exists():
                frames.append((t, QImage(str(f))))
        outs = []
        font = QFont()
        font.setPixelSize(20)
        font.setBold(True)
        for s in range(0, len(frames), per_sheet):
            chunk = frames[s:s + per_sheet]
            tw, th = 400, chunk[0][1].height() or 225
            rows = (len(chunk) + cols - 1) // cols
            sheet = QImage(cols * tw, rows * th, QImage.Format.Format_RGB32)
            sheet.fill(QColor("#000"))
            p = QPainter(sheet)
            p.setFont(font)
            for i, (t, img) in enumerate(chunk):
                x, y = (i % cols) * tw, (i // cols) * th
                p.drawImage(x, y, img)
                m, sec = divmod(int(round(t)), 60)
                p.fillRect(x, y, 78, 30, QColor(0, 0, 0, 190))
                p.setPen(QColor("#ffeb3b"))
                p.drawText(x + 8, y + 22, f"{m}:{sec:02d}")
            p.end()
            out = dst_dir / f"{src.stem}_一覧_{s // per_sheet + 1}.jpg"
            sheet.save(str(out), "JPG", 80)
            outs.append(out)
        return outs
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def make(src: Path, progress=lambda s: None) -> Path:
    """フォルダ「〇〇_Claude用」を作って返す。失敗したら RuntimeError。"""
    src = Path(src)
    d = out_dir(src)
    d.mkdir(parents=True, exist_ok=True)
    progress("動画を小さくしています…")
    small = d / f"{src.stem}_小さい版.mp4"
    r = subprocess.run(small_cmd(src, small), capture_output=True, text=True)
    if r.returncode != 0 or not small.exists():
        raise RuntimeError((r.stderr or "ffmpeg が動きませんでした")[-400:])
    progress("場面の一覧画像を作っています…")
    contact_sheets(src, d, duration(src))
    for srt in src.parent.glob(src.stem + "*.srt"):    # 録画と同じ名前の字幕（〇〇_テロップ.srt など）
        shutil.copy2(srt, d / srt.name)
    return d
