"""Editable overlay objects. Immutable dataclasses in page coordinates
(points, origin top-left); every change makes a new object. No GUI imports."""
import base64
import math
import uuid
from dataclasses import dataclass, field, fields, replace

from .fonts import layout


def new_id():
    return uuid.uuid4().hex


def _turn(p, h):
    """Where a point lands when a page of height h is turned 90 degrees clockwise."""
    return (h - p[1], p[0])


def _norm(a, b):
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]))


def _box(points, pad=0.0):
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return (min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad)


@dataclass(frozen=True)
class Obj:
    id: str = field(default_factory=new_id, kw_only=True)
    resizable = True
    movable = True


@dataclass(frozen=True)
class RectObj(Obj):
    """Shared geometry for objects that are simply a rectangle."""
    x0: float
    y0: float
    x1: float
    y1: float

    def bounds(self):
        return (self.x0, self.y0, self.x1, self.y1)

    def moved(self, dx, dy):
        return replace(self, x0=self.x0 + dx, y0=self.y0 + dy, x1=self.x1 + dx, y1=self.y1 + dy)

    def fitted(self, rect):
        return replace(self, x0=rect[0], y0=rect[1], x1=rect[2], y1=rect[3])

    def turned(self, h):
        return self.fitted(_norm(_turn((self.x0, self.y0), h), _turn((self.x1, self.y1), h)))


@dataclass(frozen=True)
class TextObj(Obj):
    x: float
    y: float
    text: str
    family: str = "Arial"
    size: float = 14.0
    color: str = "#000000"
    bold: bool = False
    italic: bool = False
    align: str = "auto"  # auto | left | center | right
    wrap: float = 0      # box width; 0 = as wide as the text
    rot: int = 0         # clockwise, about (x, y)

    def layout(self):
        return layout(self.text, self.family, self.bold, self.italic, self.size, self.align, self.wrap)

    def bounds(self):
        lay = self.layout()
        c, s = {0: (1, 0), 90: (0, 1), 180: (-1, 0), 270: (0, -1)}[self.rot]
        w, h = lay.width, lay.height
        return _norm((self.x, self.y), (self.x + c * w - s * h, self.y + s * w + c * h))

    def moved(self, dx, dy):
        return replace(self, x=self.x + dx, y=self.y + dy)

    def turned(self, h):
        x, y = _turn((self.x, self.y), h)
        return replace(self, x=x, y=y, rot=(self.rot + 90) % 360)

    def scaled(self, factor):
        size = min(400.0, max(4.0, self.size * factor))
        return replace(self, size=round(size, 1), wrap=self.wrap * size / self.size)


@dataclass(frozen=True)
class ImageObj(RectObj):
    data: bytes = b""
    rot: int = 0

    def turned(self, h):
        return replace(super().turned(h), rot=(self.rot + 90) % 360)


@dataclass(frozen=True)
class PathObj(Obj):
    """Freehand pen strokes; also used for a drawn signature."""
    strokes: tuple
    color: str = "#1a1a1a"
    width: float = 2.0

    def _points(self):
        return [p for s in self.strokes for p in s]

    def _map(self, fn):
        return replace(self, strokes=tuple(tuple(fn(p) for p in s) for s in self.strokes))

    def bounds(self):
        return _box(self._points(), self.width / 2 + 1)

    def moved(self, dx, dy):
        return self._map(lambda p: (p[0] + dx, p[1] + dy))

    def fitted(self, rect):
        pad = self.width / 2 + 1
        old = _box(self._points())
        new = (rect[0] + pad, rect[1] + pad, rect[2] - pad, rect[3] - pad)
        return self._map(lambda p: _remap(p, old, new))

    def turned(self, h):
        return self._map(lambda p: _turn(p, h))


@dataclass(frozen=True)
class ShapeObj(Obj):
    shape: str  # rect | ellipse | line | arrow
    p1: tuple
    p2: tuple
    color: str = "#d32f2f"
    width: float = 2.0
    fill: str = ""

    def bounds(self):
        pts = [self.p1, self.p2]
        if self.shape == "arrow":
            pts += arrow_head(self)[1]
        return _box(pts, self.width / 2)

    def moved(self, dx, dy):
        return replace(self, p1=(self.p1[0] + dx, self.p1[1] + dy), p2=(self.p2[0] + dx, self.p2[1] + dy))

    def fitted(self, rect):
        pad = self.width / 2
        return replace(self, p1=(rect[0] + pad, rect[1] + pad), p2=(rect[2] - pad, rect[3] - pad))

    def turned(self, h):
        return replace(self, p1=_turn(self.p1, h), p2=_turn(self.p2, h))


@dataclass(frozen=True)
class MarkupObj(Obj):
    style: str  # highlight | underline | strikeout
    rects: tuple
    color: str = "#ffe14d"
    rot: int = 0  # reading direction of the text underneath, clockwise
    resizable = False
    movable = False

    def bounds(self):
        return _box([p for r in self.rects for p in (r[:2], r[2:])])

    def moved(self, dx, dy):
        return replace(self, rects=tuple((a + dx, b + dy, c + dx, d + dy) for a, b, c, d in self.rects))

    def turned(self, h):
        return replace(self, rot=(self.rot + 90) % 360,
                       rects=tuple(_norm(_turn(r[:2], h), _turn(r[2:], h)) for r in self.rects))

    def quads(self):
        """Per rectangle its corners as the reader of the text sees them:
        upper left, upper right, lower left, lower right."""
        order = {0: (0, 1, 2, 3), 90: (1, 3, 0, 2), 180: (3, 2, 1, 0), 270: (2, 0, 3, 1)}[self.rot]
        out = []
        for x0, y0, x1, y1 in self.rects:
            corners = ((x0, y0), (x1, y0), (x0, y1), (x1, y1))
            out.append(tuple(corners[k] for k in order))
        return out


@dataclass(frozen=True)
class NoteObj(Obj):
    x: float
    y: float
    text: str
    color: str = "#ffd54f"
    resizable = False
    SIZE = 20

    def bounds(self):
        return (self.x, self.y, self.x + self.SIZE, self.y + self.SIZE)

    def moved(self, dx, dy):
        return replace(self, x=self.x + dx, y=self.y + dy)

    def turned(self, h):
        x, y = _turn((self.x, self.y), h)
        return replace(self, x=x - self.SIZE, y=y)


@dataclass(frozen=True)
class WhiteoutObj(RectObj):
    color: str = "#ffffff"


def _remap(p, old, new):
    def axis(v, a, b, c, d):
        return c if b - a < 1e-6 else c + (v - a) * (d - c) / (b - a)
    return (axis(p[0], old[0], old[2], new[0], new[2]), axis(p[1], old[1], old[3], new[1], new[3]))


def arrow_head(obj):
    """(end of the shaft, [three corners of the head])."""
    (x1, y1), (x2, y2) = obj.p1, obj.p2
    length = math.hypot(x2 - x1, y2 - y1) or 1e-6
    ux, uy = (x2 - x1) / length, (y2 - y1) / length
    size = min(max(9.0, obj.width * 4), length)
    bx, by = x2 - ux * size, y2 - uy * size
    half = size * 0.45
    return (bx, by), [(x2, y2), (bx - uy * half, by + ux * half), (bx + uy * half, by - ux * half)]


def _near(x, y, pts, tol):
    for (ax, ay), (bx, by) in zip(pts, pts[1:] or pts):
        dx, dy = bx - ax, by - ay
        d2 = dx * dx + dy * dy
        t = 0 if d2 == 0 else min(1, max(0, ((x - ax) * dx + (y - ay) * dy) / d2))
        if math.hypot(x - ax - t * dx, y - ay - t * dy) <= tol:
            return True
    return False


def hit(obj, x, y, tol=3.0):
    """Is the point on the object? Hollow things only react on their outline."""
    a, b, c, d = obj.bounds()
    if not (a - tol <= x <= c + tol and b - tol <= y <= d + tol):
        return False
    if isinstance(obj, PathObj):
        return any(_near(x, y, s, tol + obj.width / 2) for s in obj.strokes)
    if isinstance(obj, MarkupObj):
        return any(r[0] <= x <= r[2] and r[1] <= y <= r[3] for r in obj.rects)
    if isinstance(obj, ShapeObj) and not (obj.fill and obj.shape in ("rect", "ellipse")):
        x0, y0, x1, y1 = _norm(obj.p1, obj.p2)
        if obj.shape == "rect":
            pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]
        elif obj.shape == "ellipse":
            pts = [((x0 + x1) / 2 + (x1 - x0) / 2 * math.cos(k * math.pi / 24),
                    (y0 + y1) / 2 + (y1 - y0) / 2 * math.sin(k * math.pi / 24)) for k in range(49)]
        else:
            pts = [obj.p1, obj.p2]
        return _near(x, y, pts, tol + obj.width / 2)
    return True


KINDS = {c.__name__: c for c in (TextObj, ImageObj, PathObj, ShapeObj, MarkupObj, NoteObj, WhiteoutObj)}


def to_dict(obj):
    """JSON-ready dict."""
    d = {f.name: getattr(obj, f.name) for f in fields(obj)}
    if "data" in d:
        d["data"] = base64.b64encode(d["data"]).decode("ascii")
    return {"kind": type(obj).__name__, **d}


def from_dict(d):
    def tup(v):
        return tuple(map(tup, v)) if isinstance(v, (list, tuple)) else v
    d = {k: tup(v) for k, v in d.items()}
    cls = KINDS[d.pop("kind")]
    if "data" in d:
        d["data"] = base64.b64decode(d["data"])
    return cls(**d)
