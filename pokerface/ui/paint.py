"""Draws overlay objects on screen exactly as the engine writes them to the PDF."""
from functools import lru_cache

from PySide6.QtCore import QByteArray, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QGlyphRun, QImage, QPainter, QPainterPath, QPen, QPolygonF, QRawFont, QFont

from .. import fonts
from ..objects import (ImageObj, MarkupObj, NoteObj, PathObj, ShapeObj, TextObj, WhiteoutObj, arrow_head)

_EM = 100  # glyphs are laid out at this size and scaled


@lru_cache(maxsize=64)
def _raw_font(key):
    data = fonts.font(key).buffer
    raw = QRawFont()
    raw.loadFromData(QByteArray(data), _EM, QFont.PreferNoHinting)
    return raw


@lru_cache(maxsize=32)
def _image(data):
    return QImage.fromData(data)


def _text(p, obj):
    p.save()
    p.translate(obj.x, obj.y)
    p.rotate(obj.rot)
    p.setPen(QColor(obj.color))
    for run in obj.layout().runs:
        f = fonts.font(run.font)
        glyphs, points, x = [], [], 0.0
        for ch in run.text:
            glyphs.append(f.has_glyph(ord(ch)))
            points.append(QPointF(x, 0))
            x += f.text_length(ch, _EM)
        g = QGlyphRun()
        g.setRawFont(_raw_font(run.font))
        g.setGlyphIndexes(glyphs)
        g.setPositions(points)
        p.save()
        p.translate(run.x, run.y)
        p.scale(obj.size / _EM, obj.size / _EM)
        p.drawGlyphRun(QPointF(0, 0), g)
        p.restore()
    p.restore()


def _shape(p, obj):
    color = QColor(obj.color)
    a, b = QPointF(*obj.p1), QPointF(*obj.p2)
    if obj.shape in ("rect", "ellipse"):
        p.setPen(QPen(color, obj.width, Qt.SolidLine, Qt.FlatCap, Qt.MiterJoin))
        p.setBrush(QColor(obj.fill) if obj.fill else Qt.NoBrush)
        r = QRectF(a, b).normalized()
        p.drawRect(r) if obj.shape == "rect" else p.drawEllipse(r)
    elif obj.shape == "line":
        p.setPen(QPen(color, obj.width, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(a, b)
    else:
        base, head = arrow_head(obj)
        p.setPen(QPen(color, obj.width, Qt.SolidLine, Qt.FlatCap))
        p.drawLine(a, QPointF(*base))
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        p.drawPolygon(QPolygonF([QPointF(*q) for q in head]))


def _path(p, obj):
    for stroke in obj.strokes:
        if len(stroke) == 1:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(obj.color))
            p.drawEllipse(QPointF(*stroke[0]), obj.width / 2, obj.width / 2)
            continue
        path = QPainterPath(QPointF(*stroke[0]))
        for q in stroke[1:]:
            path.lineTo(*q)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(obj.color), obj.width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(path)


def _markup(p, obj):
    if obj.style == "highlight":
        p.setCompositionMode(QPainter.CompositionMode_Multiply)
        for r in obj.rects:
            p.fillRect(QRectF(QPointF(*r[:2]), QPointF(*r[2:])), QColor(obj.color))
        return
    at = 0.93 if obj.style == "underline" else 0.55
    for ul, ur, ll, lr in obj.quads():
        start = QPointF(ul[0] + (ll[0] - ul[0]) * at, ul[1] + (ll[1] - ul[1]) * at)
        end = QPointF(ur[0] + (lr[0] - ur[0]) * at, ur[1] + (lr[1] - ur[1]) * at)
        height = abs(ll[0] - ul[0]) + abs(ll[1] - ul[1])
        p.setPen(QPen(QColor(obj.color), max(0.7, height / 16), Qt.SolidLine, Qt.FlatCap))
        p.drawLine(start, end)


def _note(p, obj):
    r = QRectF(obj.x + 1, obj.y + 1, obj.SIZE - 2, obj.SIZE - 2)
    p.setPen(QPen(QColor("#5f4b00"), 0.8))
    p.setBrush(QColor(obj.color))
    p.drawRoundedRect(r, 2, 2)
    for k in (0.3, 0.52, 0.74):
        y = r.top() + r.height() * k
        p.drawLine(QPointF(r.left() + 4, y), QPointF(r.right() - 4, y))


def _picture(p, obj):
    w, h = obj.x1 - obj.x0, obj.y1 - obj.y0
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    p.translate((obj.x0 + obj.x1) / 2, (obj.y0 + obj.y1) / 2)
    p.rotate(obj.rot)
    if obj.rot % 180:
        w, h = h, w
    p.drawImage(QRectF(-w / 2, -h / 2, w, h), _image(obj.data))


def paint_object(p, obj):
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    if isinstance(obj, TextObj):
        _text(p, obj)
    elif isinstance(obj, ImageObj):
        _picture(p, obj)
    elif isinstance(obj, PathObj):
        _path(p, obj)
    elif isinstance(obj, ShapeObj):
        _shape(p, obj)
    elif isinstance(obj, MarkupObj):
        _markup(p, obj)
    elif isinstance(obj, NoteObj):
        _note(p, obj)
    elif isinstance(obj, WhiteoutObj):
        p.fillRect(QRectF(QPointF(obj.x0, obj.y0), QPointF(obj.x1, obj.y1)), QColor(obj.color))
    p.restore()


def layer(obj):
    """Markup and notes are PDF annotations: always above page content."""
    return 2 if isinstance(obj, NoteObj) else 1 if isinstance(obj, MarkupObj) else 0


def paint_page(p, objs):
    for obj in sorted(objs, key=layer):
        paint_object(p, obj)
