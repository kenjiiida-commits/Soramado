"""YouTube のサムネイル（1280×720）を、いまの画面と大きな文字で作る。"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QBrush, QColor, QFont, QFontMetricsF, QImage, QLinearGradient, QPainter,
                           QPainterPath, QPen)

W, H = 1280, 720
COLORS = {                       # 名前 → (1行目, 2行目)
    "白と黄色": ("#ffffff", "#ffd400"),
    "黄色と白": ("#ffd400", "#ffffff"),
    "白と水色": ("#ffffff", "#5ad8ff"),
    "白と赤": ("#ffffff", "#ff4a4a"),
}


def cover(img: QImage, w: int = W, h: int = H) -> QImage:
    """画面の絵を、はみ出す分を切って 16:9 いっぱいに。"""
    if img.isNull():
        out = QImage(w, h, QImage.Format_RGB32)
        out.fill(QColor(0, 0, 0))
        return out
    s = img.scaled(w, h, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    x, y = (s.width() - w) // 2, (s.height() - h) // 2
    return s.copy(x, y, w, h).convertToFormat(QImage.Format_RGB32)


def _fit_font(text: str, max_w: float, size: int, family: str) -> QFont:
    f = QFont(family)
    f.setBold(True)
    f.setWeight(QFont.Black)
    while size > 24:
        f.setPixelSize(size)
        if QFontMetricsF(f).horizontalAdvance(text) <= max_w:
            break
        size -= 4
    f.setPixelSize(size)
    return f


def _outlined(p: QPainter, text: str, font: QFont, center_x: float, base_y: float, fill: str):
    path = QPainterPath()
    tw = QFontMetricsF(font).horizontalAdvance(text)
    path.addText(QPointF(center_x - tw / 2, base_y), font, text)
    px = font.pixelSize()
    p.setPen(QPen(QColor(0, 0, 0, 230), max(6.0, px * 0.16), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(QColor(fill)))
    p.drawPath(path)


def make(img: QImage, line1: str, line2: str = "", corner: str = "", place: str = "下",
         colors: str = "白と黄色", family: str = "Noto Sans CJK JP") -> QImage:
    """サムネイルを作る。place は文字の場所（"上" "真ん中" "下"）、corner は左上の小さな札（例：ずんだもん解説）。"""
    out = cover(img)
    c1, c2 = COLORS.get(colors, COLORS["白と黄色"])
    lines = [(t.strip(), c) for t, c in ((line1, c1), (line2, c2)) if t and t.strip()]
    p = QPainter(out)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)
    max_w = W * 0.92
    fonts = [_fit_font(t, max_w, 150 if i == 0 else 120, family) for i, (t, _) in enumerate(lines)]
    heights = [f.pixelSize() * 1.15 for f in fonts]
    total = sum(heights)
    if place == "上":
        top = 40.0
    elif place == "真ん中":
        top = (H - total) / 2
    else:
        top = H - total - 50.0
    # 文字の後ろを少し暗くして読みやすく
    if lines:
        g = QLinearGradient(0, top - 40, 0, top + total + 40)
        g.setColorAt(0.0, QColor(0, 0, 0, 0))
        g.setColorAt(0.25, QColor(0, 0, 0, 110))
        g.setColorAt(0.75, QColor(0, 0, 0, 110))
        g.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.fillRect(QRectF(0, top - 40, W, total + 80), QBrush(g))
    y = top
    for (t, col), f, hh in zip(lines, fonts, heights):
        asc = QFontMetricsF(f).ascent()
        _outlined(p, t, f, W / 2, y + asc + (hh - f.pixelSize() * 1.15) / 2, col)
        y += hh
    if corner.strip():
        f = QFont(family)
        f.setBold(True)
        f.setPixelSize(44)
        fm = QFontMetricsF(f)
        tw = fm.horizontalAdvance(corner.strip())
        r = QRectF(28, 28, tw + 44, 70)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(230, 30, 50, 235))
        p.drawRoundedRect(r, 14, 14)
        p.setPen(QColor("#ffffff"))
        p.setFont(f)
        p.drawText(r, Qt.AlignCenter, corner.strip())
    p.end()
    return out
