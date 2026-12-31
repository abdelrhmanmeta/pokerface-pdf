"""Paints assets/icon.ico, icon.icns and icon.png: a playing card with a poker face."""
import io
import os
import sys

from PIL import Image
from PySide6.QtCore import QBuffer, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QLinearGradient, QPainter, QPainterPath, QPen


def spade(p, x, y, s, color):
    path = QPainterPath(QPointF(x, y - s))
    path.cubicTo(x + s * .3, y - s * .5, x + s, y - s * .1, x + s * .85, y + s * .35)
    path.cubicTo(x + s * .7, y + s * .75, x + s * .2, y + s * .7, x + s * .08, y + s * .4)
    path.lineTo(x + s * .3, y + s)
    path.lineTo(x - s * .3, y + s)
    path.lineTo(x - s * .08, y + s * .4)
    path.cubicTo(x - s * .2, y + s * .7, x - s * .7, y + s * .75, x - s * .85, y + s * .35)
    path.cubicTo(x - s, y - s * .1, x - s * .3, y - s * .5, x, y - s)
    p.fillPath(path, QColor(color))


def paint(size, part=1.0):
    """`part`: how much of the picture the icon fills; the rest is an even margin."""
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.translate(size * (1 - part) / 2, size * (1 - part) / 2)
    p.scale(size * part / 256, size * part / 256)
    g = QLinearGradient(0, 0, 0, 256)
    g.setColorAt(0, QColor("#14936f"))
    g.setColorAt(1, QColor("#0a5a47"))
    p.setPen(Qt.NoPen)
    p.setBrush(g)
    p.drawRoundedRect(QRectF(4, 4, 248, 248), 54, 54)
    p.translate(128, 128)
    p.rotate(-6)
    p.setBrush(QColor(0, 0, 0, 60))
    p.drawRoundedRect(QRectF(-68, -90, 144, 192), 20, 20)
    p.setBrush(QColor("#ffffff"))
    p.drawRoundedRect(QRectF(-72, -96, 144, 192), 20, 20)
    ink = "#17212b"
    if size >= 32:
        spade(p, -48, -68, 15, ink)
        p.save()
        p.rotate(180)
        spade(p, -48, -68, 15, ink)
        p.restore()
    p.setBrush(QColor(ink))
    p.drawEllipse(QPointF(-27, -12), 12, 12)
    p.drawEllipse(QPointF(27, -12), 12, 12)
    p.setPen(QPen(QColor("#c62828"), 12, Qt.SolidLine, Qt.RoundCap))
    p.drawLine(QPointF(-30, 36), QPointF(30, 36))
    p.end()
    buf = QBuffer()
    buf.open(QBuffer.WriteOnly)
    img.save(buf, "PNG")
    return Image.open(io.BytesIO(bytes(buf.data())))


if __name__ == "__main__":
    app = QGuiApplication(sys.argv)
    out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "icon")
    sizes = (16, 24, 32, 48, 64, 128, 256)
    images = [paint(s) for s in sizes]
    images[-1].save(out + ".ico", sizes=[(s, s) for s in sizes], append_images=images[:-1])
    paint(512).save(out + ".png")
    # macOS icons keep a margin around the picture.
    images = [paint(s, 0.83) for s in (32, 64, 128, 256, 512, 1024)]
    images[-1].save(out + ".icns", append_images=images[:-1])
