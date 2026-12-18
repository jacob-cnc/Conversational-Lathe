"""Regenerate convlathe/gui/resources/convlathe.{png,ico} (UX22).

Drawn with Qt (no external art): a charcoal rounded tile, a blue turned part
in section with its mirrored half, and a white insert at the cut.
Run: QT_QPA_PLATFORM=offscreen python3 tools/icon/make_icon.py
"""
import sys
from pathlib import Path

from PyQt5.QtCore import QPointF, QRectF, Qt
from PyQt5.QtGui import QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF
from PyQt5.QtWidgets import QApplication

OUT = Path(__file__).resolve().parents[2] / "convlathe" / "gui" / "resources"


def draw(size: int) -> QImage:
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    s = size / 256.0
    p.scale(s, s)
    g = QLinearGradient(0, 0, 0, 256)
    g.setColorAt(0, QColor("#262a33"))
    g.setColorAt(1, QColor("#111318"))
    p.setPen(Qt.NoPen)
    p.setBrush(g)
    p.drawRoundedRect(QRectF(8, 8, 240, 240), 48, 48)
    # centre line
    p.setPen(QPen(QColor("#64748b"), 4, Qt.DashLine))
    p.drawLine(QPointF(30, 128), QPointF(226, 128))
    # turned part: stepped profile, upper half solid, lower half faint
    prof = [(40, 0), (40, 52), (96, 52), (96, 76), (150, 76), (164, 62), (216, 62), (216, 0)]
    for sign, col in ((-1, QColor("#3b82f6")), (1, QColor(59, 130, 246, 90))):
        path = QPainterPath(QPointF(prof[0][0], 128))
        for x, r in prof:
            path.lineTo(QPointF(x, 128 + sign * r))
        path.closeSubpath()
        p.setPen(Qt.NoPen)
        p.setBrush(col)
        p.drawPath(path)
    # insert (80 degree diamond) at the shoulder
    tip = QPointF(166, 128 - 64)
    poly = QPolygonF([tip, QPointF(180, 128 - 104), QPointF(214, 128 - 108), QPointF(204, 128 - 72)])
    p.setBrush(QColor("#e6e9ef"))
    p.setPen(QPen(QColor("#111318"), 3))
    p.drawPolygon(poly)
    p.end()
    return img


def main() -> int:
    app = QApplication(sys.argv)
    OUT.mkdir(parents=True, exist_ok=True)
    big = draw(256)
    big.save(str(OUT / "convlathe.png"))
    from PIL import Image
    tmp = OUT / "_tmp.png"
    big.save(str(tmp))
    Image.open(tmp).save(OUT / "convlathe.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    tmp.unlink()
    del app
    return 0


if __name__ == "__main__":
    sys.exit(main())
