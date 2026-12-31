"""The page area: continuous scrolling, lazy rendering, tools, selection."""
import math
from bisect import bisect_right
from collections import OrderedDict
from dataclasses import replace

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QFont, QImage, QPainter, QPen, QPixmap, QTextCursor)
from PySide6.QtWidgets import (QApplication, QGraphicsItem, QGraphicsScene, QGraphicsTextItem, QGraphicsView, QMenu, QStyle)
from shiboken6 import isValid

from .. import fonts
from ..i18n import tr
from ..objects import (ImageObj, MarkupObj, NoteObj, PathObj, ShapeObj, TextObj, WhiteoutObj, hit, new_id)
from .paint import layer, paint_object

GAP = 16               # points between pages
BASE = 96 / 72         # screen pixels per point at 100 %
ACCENT = QColor("#0e7a5f")
MAX_PIXELS = 24_000_000
CACHE_PIXELS = 90_000_000
SHAPES = ("rect", "ellipse", "line", "arrow")
MARKUPS = ("highlight", "underline", "strikeout")
_EDIT_PX = 100


def kind_of(obj):
    """Which set of properties applies to an object."""
    if isinstance(obj, TextObj):
        return "text"
    if isinstance(obj, PathObj):
        return "draw"
    if isinstance(obj, ShapeObj):
        return obj.shape
    if isinstance(obj, MarkupObj):
        return obj.style
    return "note" if isinstance(obj, NoteObj) else "whiteout" if isinstance(obj, WhiteoutObj) else "image"


def to_pixmap(pix, dpr=1.0):
    img = QImage(pix.samples_mv, pix.width, pix.height, pix.stride, QImage.Format_RGB888)
    out = QPixmap.fromImage(img)  # copies
    out.setDevicePixelRatio(dpr)
    return out


class PageItem(QGraphicsItem):
    def __init__(self, view, index, w, h):
        super().__init__()
        self.view, self.index, self.w, self.h = view, index, w, h
        self.setFlag(QGraphicsItem.ItemUsesExtendedStyleOption)

    def boundingRect(self):
        return QRectF(-2, -2, self.w + 6, self.h + 6)

    def paint(self, p, option, widget=None):
        page = QRectF(0, 0, self.w, self.h)
        p.fillRect(page.translated(2, 2), QColor(0, 0, 0, 38))
        p.fillRect(page, Qt.white)
        pm = self.view.page_pixmap(self.index)
        if pm:
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.drawPixmap(page, pm, QRectF(pm.rect()))


class ObjItem(QGraphicsItem):
    def __init__(self, obj, parent, z):
        super().__init__(parent)
        self.obj = obj
        self.setZValue(z + layer(obj) * 100000)

    def set_obj(self, obj):
        self.prepareGeometryChange()
        self.obj = obj
        self.update()

    def boundingRect(self):
        a, b, c, d = self.obj.bounds()
        pad = 4 + getattr(self.obj, "size", 0) * 0.3  # italics and accents overhang
        return QRectF(a - pad, b - pad, c - a + 2 * pad, d - b + 2 * pad)

    def paint(self, p, option, widget=None):
        paint_object(p, self.obj)


class Overlay(QGraphicsItem):
    """Selection frame, search hits and the outline of the line under the mouse."""
    def __init__(self, view):
        super().__init__()
        self.view = view
        self.area = QRectF()
        self.setZValue(1e9)

    def boundingRect(self):
        return self.area

    def paint(self, p, option, widget=None):
        v = self.view
        px = 1 / v.transform().m11()
        for n, (page, r) in enumerate(v.hits):
            if page < len(v.pages):
                rect = v.scene_rect(page, r)
                p.fillRect(rect, QColor(255, 140, 0, 130) if n == v.hit_index else QColor(255, 213, 0, 90))
        if v.hover:
            page, line = v.hover
            p.setPen(QPen(ACCENT, 1.2 * px, Qt.DashLine))
            p.setBrush(QColor(14, 122, 95, 28))
            p.drawRect(v.scene_rect(page, line.bbox).adjusted(-2, -1, 2, 1))
        if v.rubber:
            page, r = v.rubber
            p.setPen(QPen(ACCENT, 1.2 * px, Qt.DashLine))
            p.setBrush(QColor(14, 122, 95, 40))
            p.drawRect(v.scene_rect(page, r))
        item = v.selected_item
        if item and not v.editor:
            page = v.selected_page
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(ACCENT, 1.4 * px, Qt.DashLine))
            p.drawRect(v.scene_rect(page, item.obj.bounds()))
            p.setPen(QPen(ACCENT, 1.4 * px))
            p.setBrush(Qt.white)
            for _, x, y in v.handles():
                q = v.pages[page].mapToScene(x, y)
                p.drawEllipse(q, 4.5 * px, 4.5 * px)


class InlineEditor(QGraphicsTextItem):
    """Types straight onto the page. Click elsewhere or Ctrl+Enter to finish, Esc to cancel."""
    def __init__(self, view, obj, parent, room):
        super().__init__(parent)
        self.view, self.room = view, room
        self.changes = {}  # style changed while typing
        doc = self.document()
        doc.setDocumentMargin(0)
        self._show_style(obj)
        self.setPlainText(obj.text)
        self.setTextInteractionFlags(Qt.TextEditorInteraction)
        self.setRotation(obj.rot)
        self.setZValue(9e8)
        x0, _, x1, _ = obj.bounds() if obj.text else (obj.x, 0, obj.x, 0)
        self.at, self.right, self.turned = QPointF(obj.x, obj.y), x1, obj.rot != 0
        self.wrap = obj.wrap
        doc.contentsChanged.connect(self._fit)
        self._fit()

    def _show_style(self, obj):
        self.obj = obj
        self.k = obj.size / _EDIT_PX
        font = QFont(obj.family)
        font.setPixelSize(_EDIT_PX)
        font.setBold(obj.bold)
        font.setItalic(obj.italic)
        self.setFont(font)
        self.setDefaultTextColor(QColor(obj.color))
        self.document().documentLayout().setProperty("cursorWidth", max(2, round(1.3 / self.k)))
        self.setScale(self.k)

    def restyle(self, **values):
        self.changes.update(values)
        self._show_style(replace(self.obj, **values))
        self._fit()

    def _fit(self):
        rtl = fonts.is_rtl(self.toPlainText())
        room = self.wrap or (self.right - 8 if rtl and not self.turned else self.room)
        self.setTextWidth(-1)
        width = self.wrap or min(max(self.document().idealWidth() * self.k, 6), max(room, 40))
        self.setTextWidth(width / self.k + 1)
        shift = self.right - width if rtl and not self.turned and not self.wrap else self.at.x()
        self.setPos(shift, self.at.y())

    def paint(self, p, option, widget=None):
        dark = self.defaultTextColor().lightnessF() > 0.75
        p.setPen(QPen(ACCENT, 1.2 / self.k / self.view.transform().m11()))
        p.setBrush(QColor("#37424d") if dark else QColor(255, 255, 255, 245))
        p.drawRect(super().boundingRect().adjusted(-12, -4, 12, 4))
        option.state &= ~(QStyle.State_HasFocus | QStyle.State_Selected)
        super().paint(p, option, widget)

    def boundingRect(self):
        return super().boundingRect().adjusted(-20, -12, 20, 12)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.view.finish_editing(cancel=True)
        elif e.key() in (Qt.Key_Return, Qt.Key_Enter) and e.modifiers() & Qt.ControlModifier:
            self.view.finish_editing()
        else:
            super().keyPressEvent(e)

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        to = QApplication.focusWidget()
        keep = self.view.style_bar and to and self.view.style_bar.isAncestorOf(to)
        if not keep and e.reason() not in (Qt.PopupFocusReason, Qt.ActiveWindowFocusReason):
            self.view.finish_editing()


class PdfView(QGraphicsView):
    changed = Signal()                # the engine recorded a new state
    selection_changed = Signal()
    tool_done = Signal()              # back to the Select tool, please
    page_changed = Signal(int)
    zoom_changed = Signal(float)
    message = Signal(str)
    note_wanted = Signal(int, object)  # page, NoteObj to create or edit

    def __init__(self, engine, parent=None):
        super().__init__(parent)
        self.engine = engine
        self.setScene(QGraphicsScene(self))
        self.setLayoutDirection(Qt.LeftToRight)  # page coordinates never mirror
        self.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        self.setViewportUpdateMode(QGraphicsView.SmartViewportUpdate)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setBackgroundBrush(QColor("#dfe4e8"))
        self.setFrameShape(QGraphicsView.NoFrame)
        self.setMouseTracking(True)
        self.setAcceptDrops(False)  # the window handles dropped files
        self.pages, self.tops, self.sizes = [], [], []
        self.items_by_id = {}
        self._shown = []
        self._snap = None
        self._cache = OrderedDict()
        self._queue = []
        self._timer = QTimer(self, interval=0, timeout=self._render_next)
        self.tool = "select"
        self.selected_id = None
        self.editor = None
        self.style_bar = None  # focus may go there without ending the typing
        self._edit_done = None
        self.hits, self.hit_index = [], -1
        self.hover = self.rubber = None
        self._drag = None
        self._draft = None
        self._clip = None
        self._page = -1
        self.style_of = {
            "text": dict(family=fonts.families()[0], size=14.0, bold=False, italic=False, align="auto", color="#000000"),
            "draw": dict(color="#1a1a1a", width=2.0),
            **{s: dict(color="#d32f2f", width=2.0, fill="") for s in ("rect", "ellipse")},
            **{s: dict(color="#d32f2f", width=2.0) for s in ("line", "arrow")},
            "highlight": dict(color="#ffe14d"), "underline": dict(color="#0e7a5f"),
            "strikeout": dict(color="#d32f2f"), "note": dict(color="#ffd54f"), "whiteout": dict(color="#ffffff"),
        }
        self.overlay = Overlay(self)
        self.scene().addItem(self.overlay)
        self.verticalScrollBar().valueChanged.connect(self._track_page)
        self.scale(BASE, BASE)

    # --- keeping up with the engine ---------------------------------------

    def sync(self):
        """Show the engine's current state, rebuilding only what differs."""
        e = self.engine
        sizes = [e.page_size(i) for i in range(e.page_count)] if e.snap is not self._snap else self.sizes
        if sizes != self.sizes or len(self.pages) != len(sizes):
            self._build(sizes)
        if e.snap is not self._snap:
            self._snap = e.snap
            self._cache.clear()
            self.hover = None
            self.viewport().update()
        for i, objs in enumerate(e.objects):
            if self._shown[i] is not objs:
                for o in self._shown[i] or ():
                    item = self.items_by_id.pop(o.id, None)
                    if item:
                        self.scene().removeItem(item)
        for i, objs in enumerate(e.objects):
            if self._shown[i] is not objs:
                for z, o in enumerate(objs):
                    self.items_by_id[o.id] = ObjItem(o, self.pages[i], z)
                self._shown[i] = objs
        if self.selected_id and self.selected_id not in self.items_by_id:
            self.selected_id = None
        self.selection_changed.emit()
        self.overlay.update()
        self._track_page()

    def _build(self, sizes):
        at = self.verticalScrollBar().value()
        for item in self.pages:
            self.scene().removeItem(item)
        self.pages, self.tops, self.items_by_id = [], [], {}
        self._shown = [None] * len(sizes)
        self.sizes = sizes
        y, widest = 0.0, max((w for w, _ in sizes), default=1)
        for i, (w, h) in enumerate(sizes):
            item = PageItem(self, i, w, h)
            item.setPos((widest - w) / 2, y)
            self.scene().addItem(item)
            self.pages.append(item)
            self.tops.append(y)
            y += h + GAP
        self.overlay.prepareGeometryChange()
        self.overlay.area = QRectF(-GAP, -GAP, widest + 2 * GAP, y + GAP)
        self.setSceneRect(self.overlay.area)
        self.verticalScrollBar().setValue(at)

    def reset(self):
        """Forget everything about the previous document."""
        self.finish_editing(cancel=True)
        self.selected_id, self.hits, self.hit_index = None, [], -1
        self.hover = self.rubber = self._drag = self._draft = None
        self.sizes, self._snap, self._page = [], None, -1
        self.verticalScrollBar().setValue(0)

    # --- lazy page rendering ----------------------------------------------

    def _scale_for(self, i):
        w, h = self.sizes[i]
        return min(self.transform().m11() * self.devicePixelRatioF(), math.sqrt(MAX_PIXELS / (w * h)))

    def page_pixmap(self, i):
        got = self._cache.get(i)
        if not got or abs(got[0] - self._scale_for(i)) > 0.01:
            if i not in self._queue:
                self._queue.append(i)
                self._timer.start()
        if got:
            self._cache.move_to_end(i)
        return got and got[1]

    def visible_pages(self):
        if not self.pages:
            return range(0)
        r = self.mapToScene(self.viewport().rect()).boundingRect()
        first = max(0, bisect_right(self.tops, r.top()) - 1)
        return range(first, max(first + 1, bisect_right(self.tops, r.bottom())))

    def _render_next(self):
        while self._queue:
            i = self._queue.pop()
            if i in self.visible_pages():
                scale = self._scale_for(i)
                self._cache[i] = (scale, to_pixmap(self.engine.render(i, scale)))
                self._cache.move_to_end(i)
                total = sum(pm.width() * pm.height() for _, pm in self._cache.values())
                while total > CACHE_PIXELS and len(self._cache) > 1:
                    _, (_, old) = self._cache.popitem(last=False)
                    total -= old.width() * old.height()
                self.pages[i].update()
                break
        if not self._queue:
            self._timer.stop()

    # --- geometry, zoom, scrolling ------------------------------------------

    def scene_rect(self, page, r):
        o = self.pages[page].pos()
        return QRectF(QPointF(r[0], r[1]) + o, QPointF(r[2], r[3]) + o)

    def locate(self, scene_pos):
        """Scene point -> (page index, x, y) of the nearest page."""
        i = max(0, bisect_right(self.tops, scene_pos.y() + GAP / 2) - 1)
        q = scene_pos - self.pages[i].pos()
        return i, q.x(), q.y()

    def _on_page(self, page, x, y):
        w, h = self.sizes[page]
        return min(max(x, 0), w), min(max(y, 0), h)

    def visible_center(self):
        i, x, y = self.locate(self.mapToScene(self.viewport().rect().center()))
        return (i, *self._on_page(i, x, y))

    @property
    def zoom(self):
        return self.transform().m11() / BASE

    def set_zoom(self, z, under_mouse=False):
        z = min(8.0, max(0.1, z))
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse if under_mouse else QGraphicsView.AnchorViewCenter)
        k = z / self.zoom
        self.scale(k, k)
        self.zoom_changed.emit(self.zoom)
        self._track_page()

    def fit(self, whole_page=False):
        if not self.pages:
            return
        i = max(self._page, 0)
        w = max(s[0] for s in self.sizes) + 2 * GAP
        z = (self.viewport().width() - 4) / w / BASE
        if whole_page:
            z = min(z, (self.viewport().height() - 4) / (self.sizes[i][1] + 2 * GAP) / BASE)
        self.set_zoom(z)
        self.go_to_page(i)

    def go_to_page(self, i):
        if 0 <= i < len(self.pages):
            top = self.mapFromScene(0, self.tops[i] - GAP / 2).y()
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() + top)
            self._track_page()

    def _track_page(self, *_):
        if self.pages:
            r = self.viewport().rect()
            i = self.locate(self.mapToScene(r.center().x(), r.height() // 3))[0]
            if i != self._page:
                self._page = i
                self.page_changed.emit(i)

    @property
    def current_page(self):
        return min(max(self._page, 0), max(len(self.pages) - 1, 0))

    def show_hit(self, n):
        self.hit_index = n
        if 0 <= n < len(self.hits):
            page, r = self.hits[n]
            self.centerOn(self.scene_rect(page, r).center())
        self.overlay.update()

    def wheelEvent(self, e):
        if e.modifiers() & Qt.ControlModifier:
            self.set_zoom(self.zoom * 1.0015 ** e.angleDelta().y(), under_mouse=True)
            e.accept()
        else:
            super().wheelEvent(e)

    # --- tools and selection ------------------------------------------------

    def set_tool(self, tool):
        self.finish_editing()
        self.tool = tool
        self.hover = None
        if tool != "select":
            self.select(None)
        self.viewport().setCursor({"select": Qt.ArrowCursor, "text": Qt.IBeamCursor, "edit_text": Qt.IBeamCursor}
                                  .get(tool, Qt.CrossCursor))
        self.overlay.update()

    @property
    def selected_item(self):
        return self.items_by_id.get(self.selected_id)

    @property
    def selected_page(self):
        return self.selected_item.parentItem().index

    def select(self, obj_id):
        if obj_id != self.selected_id:
            self.selected_id = obj_id
            self.selection_changed.emit()
        self.overlay.update()

    def object_at(self, page, x, y):
        tol = 5 / self.transform().m11()
        for obj in sorted(reversed(self.engine.objects[page]), key=lambda o: -layer(o)):
            if hit(obj, x, y, tol):
                return obj
        return None

    def handles(self):
        obj = self.selected_item.obj
        if not obj.resizable:
            return []
        if isinstance(obj, ShapeObj) and obj.shape in ("line", "arrow"):
            return [("p1", *obj.p1), ("p2", *obj.p2)]
        x0, y0, x1, y1 = obj.bounds()
        mx, my = (x0 + x1) / 2, (y0 + y1) / 2
        out = [("nw", x0, y0), ("ne", x1, y0), ("se", x1, y1), ("sw", x0, y1)]
        if isinstance(obj, TextObj):
            return out + ([("w", x0, my), ("e", x1, my)] if obj.rot == 0 else [])
        return out + [("n", mx, y0), ("s", mx, y1), ("w", x0, my), ("e", x1, my)]

    def _handle_at(self, page, x, y):
        if not self.selected_item or page != self.selected_page:
            return None
        tol = 8 / self.transform().m11()
        near = [(math.hypot(x - hx, y - hy), name) for name, hx, hy in self.handles()]
        best = min(near, default=(tol + 1, None))
        return best[1] if best[0] <= tol else None

    def _commit(self, fn, *args, **kw):
        out = fn(*args, **kw)
        self.changed.emit()
        return out

    def add(self, page, obj, select=True):
        self._commit(self.engine.add_object, page, obj)
        if select:
            self.tool_done.emit()
            self.select(obj.id)
        return obj

    def restyle(self, **values):
        item = self.selected_item
        if item:
            obj = item.obj
            new = replace(obj, **values)
            if isinstance(obj, TextObj) and obj.rot == 0 and not obj.wrap and fonts.is_rtl(obj.text):
                new = new.moved(obj.bounds()[2] - new.bounds()[2], 0)
            self._commit(self.engine.update_object, self.selected_page, new, merge=(obj.id, *sorted(values)))

    def delete_selected(self):
        if self.selected_item:
            self._commit(self.engine.delete_object, self.selected_page, self.selected_id)

    def restack_selected(self, to_front):
        if self.selected_item:
            self._commit(self.engine.restack, self.selected_page, self.selected_id, to_front)

    def copy_selected(self):
        if self.selected_item:
            self._clip = self.selected_item.obj

    def paste(self):
        if self._clip and self.pages:
            self._clip = self._clip.moved(12, 12)
            page, cx, cy = self.visible_center()
            obj = replace(self._clip, id=new_id())
            x0, y0, x1, y1 = obj.bounds()
            w, h = self.sizes[page]
            if not (0 <= (x0 + x1) / 2 <= w and 0 <= (y0 + y1) / 2 <= h):
                obj = obj.moved(cx - (x0 + x1) / 2, cy - (y0 + y1) / 2)
            self.add(page, obj)

    def duplicate_selected(self):
        self.copy_selected()
        if self.selected_item:
            self.add(self.selected_page, replace(self._clip.moved(12, 12), id=new_id()))

    def place_image(self, data, w, h, max_part=0.6):
        """Put a picture in the middle of what is visible, at a sensible size."""
        page, cx, cy = self.visible_center()
        pw, ph = self.sizes[page]
        k = min(0.75, pw * max_part / w, ph * max_part / h)
        w, h = w * k, h * k
        x = min(max(cx - w / 2, 0), pw - w)
        y = min(max(cy - h / 2, 0), ph - h)
        return self.add(page, ImageObj(x, y, x + w, y + h, data=data))

    def place_strokes(self, strokes, color, width, target=180):
        """Put a drawn signature in the middle of what is visible."""
        page, cx, cy = self.visible_center()
        raw = PathObj(strokes, color, width)
        x0, y0, x1, y1 = raw.bounds()
        k = min(1.0, target / (x1 - x0), target / (y1 - y0))
        mid = ((x0 + x1) / 2, (y0 + y1) / 2)
        obj = PathObj(tuple(tuple(((x - mid[0]) * k + cx, (y - mid[1]) * k + cy) for x, y in s) for s in strokes),
                      color, max(0.8, width * k))
        return self.add(page, obj)

    # --- typing on the page -------------------------------------------------

    def _open_editor(self, page, obj, done):
        """done(text, style changes) runs once when editing ends; text is None if cancelled."""
        self.finish_editing()
        room = self.sizes[page][0] - obj.x - 8 if obj.rot == 0 else 2000
        self.select(None)
        self.editor = InlineEditor(self, obj, self.pages[page], room)
        self._edit_done = done
        self.setFocus()
        self.editor.setFocus(Qt.OtherFocusReason)
        cursor = self.editor.textCursor()
        cursor.movePosition(QTextCursor.End)
        self.editor.setTextCursor(cursor)
        self.selection_changed.emit()

    def finish_editing(self, cancel=False):
        editor, done = self.editor, self._edit_done
        if not editor:
            return
        self.editor = self._edit_done = None
        text = None if cancel else editor.toPlainText()
        editor.hide()
        # Not removed right here: this may run inside the editor's own event handler.
        QTimer.singleShot(0, lambda: self._drop(editor))
        done(text, editor.changes)
        self.selection_changed.emit()
        self.overlay.update()

    def _drop(self, item):
        if isValid(item) and item.scene():
            item.scene().removeItem(item)

    def start_text(self, page, x, y):
        style = self.style_of["text"]
        obj = TextObj(x, max(y - style["size"] * 0.75, 0), "", **style)

        def done(text, style):
            if text and text.strip():
                self._place_text(page, replace(obj, text=text.rstrip(), **style), x)
            else:
                self.tool_done.emit()
        self._open_editor(page, obj, done)

    def _place_text(self, page, obj, x):
        """Right-to-left text grows leftwards from the click; long text wraps inside the page."""
        rtl = fonts.is_rtl(obj.text)
        room = max(x - 8 if rtl else self.sizes[page][0] - x - 8, 40)
        if obj.layout().width > room:
            obj = replace(obj, wrap=room)
        if rtl:
            obj = obj.moved(max(x - obj.layout().width, 0) - obj.x, 0)
        self.add(page, obj)

    def edit_object(self, page, obj):
        if isinstance(obj, NoteObj):
            self.note_wanted.emit(page, obj)
        elif isinstance(obj, TextObj):
            item = self.items_by_id[obj.id]
            item.hide()

            def done(text, style):
                item.show()
                if text is not None and not text.strip():
                    self._commit(self.engine.delete_object, page, obj.id)
                    return
                new = obj if text is None else replace(obj, text=text, **style)
                if new != obj:
                    if fonts.is_rtl(text) and obj.rot == 0 and not obj.wrap:
                        new = new.moved(obj.bounds()[2] - new.bounds()[2], 0)
                    self._commit(self.engine.update_object, page, new)
                self.tool_done.emit()
                self.select(obj.id)
            self._open_editor(page, obj, done)

    def edit_line_at(self, page, x, y):
        """Start changing the existing line of text under a point."""
        line = self.engine.line_at(page, x, y)
        if not line:
            return False
        self.hover = None

        def done(text, style):
            if text is not None and (style or text.rstrip() != line.text):
                obj = self._commit(self.engine.replace_line, page, line, text.rstrip(), style)
                self.tool_done.emit()
                self.select(obj.id if obj else None)
        self._open_editor(page, self.engine.line_object(line), done)
        return True

    # --- mouse ----------------------------------------------------------------

    def mousePressEvent(self, e):
        if not self.pages:
            return
        pos = self.mapToScene(e.position().toPoint())
        if self.editor:
            if self.editor.contains(self.editor.mapFromScene(pos)):
                super().mousePressEvent(e)
            else:
                self.finish_editing()
            return
        if e.button() == Qt.MiddleButton:
            self._start_pan(e)
            return
        if e.button() != Qt.LeftButton:
            return
        self.setFocus()
        page, x, y = self.locate(pos)
        if self.tool == "select":
            handle = self._handle_at(page, x, y)
            obj = None if handle else self.object_at(page, x, y)
            if handle:
                self._drag = ("resize", page, x, y, self.selected_item.obj, handle)
            elif obj:
                self.select(obj.id)
                if obj.movable:
                    self._drag = ("move", page, x, y, obj)
            else:
                self.select(None)
                self._start_pan(e)
            return
        w, h = self.sizes[page]
        if not (0 <= x <= w and 0 <= y <= h):
            return
        if self.tool == "text":
            obj = self.object_at(page, x, y)
            if isinstance(obj, TextObj):
                self.edit_object(page, obj)
            else:
                self.start_text(page, x, y)
        elif self.tool == "note":
            self.note_wanted.emit(page, NoteObj(min(x, w - 20), min(y, h - 20), "", **self.style_of["note"]))
        elif self.tool != "edit_text":
            self._drag = ("draw", page, x, y)
            self._points = [(x, y)]

    def _start_pan(self, e):
        self._drag = ("pan", e.position(), self.horizontalScrollBar().value(), self.verticalScrollBar().value())
        self.viewport().setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, e):
        if not self.pages:
            return
        if self.editor:
            super().mouseMoveEvent(e)
            return
        pos = self.mapToScene(e.position().toPoint())
        if not self._drag:
            self._hover_at(pos)
            return
        kind = self._drag[0]
        if kind == "pan":
            d = e.position() - self._drag[1]
            self.horizontalScrollBar().setValue(int(self._drag[2] - d.x()))
            self.verticalScrollBar().setValue(int(self._drag[3] - d.y()))
            return
        page, x0, y0 = self._drag[1:4]
        q = pos - self.pages[page].pos()
        x, y = q.x(), q.y()
        shift = bool(e.modifiers() & Qt.ShiftModifier)
        if kind == "move":
            if math.hypot(x - x0, y - y0) * self.transform().m11() > 3 or self._moving():
                self.selected_item.set_obj(self._drag[4].moved(x - x0, y - y0))
        elif kind == "resize":
            self.selected_item.set_obj(self.resized(self._drag[4], self._drag[5], x, y, shift))
        else:
            self._draw_to(page, x0, y0, *self._on_page(page, x, y), shift)
        self.overlay.update()

    def _moving(self):
        return self.selected_item.obj is not self._drag[4]

    def _hover_at(self, pos):
        page, x, y = self.locate(pos)
        if self.tool == "edit_text":
            line = self.engine.line_at(page, x, y)
            self.hover = (page, line) if line else None
            self.overlay.update()
        elif self.tool == "select":
            handle = self._handle_at(page, x, y)
            shape = {"nw": Qt.SizeFDiagCursor, "se": Qt.SizeFDiagCursor, "ne": Qt.SizeBDiagCursor,
                     "sw": Qt.SizeBDiagCursor, "n": Qt.SizeVerCursor, "s": Qt.SizeVerCursor,
                     "e": Qt.SizeHorCursor, "w": Qt.SizeHorCursor, "p1": Qt.CrossCursor, "p2": Qt.CrossCursor}.get(handle)
            if shape is None:
                obj = self.object_at(page, x, y)
                shape = Qt.ArrowCursor if not obj else Qt.SizeAllCursor if obj.movable else Qt.PointingHandCursor
            self.viewport().setCursor(shape)

    def _draw_to(self, page, x0, y0, x, y, shift):
        tool = self.tool
        if tool in SHAPES:
            if shift:
                dx, dy = x - x0, y - y0
                if tool in ("rect", "ellipse"):
                    side = max(abs(dx), abs(dy))
                    x, y = x0 + math.copysign(side, dx), y0 + math.copysign(side, dy)
                elif abs(dx) > 2 * abs(dy):
                    y = y0
                elif abs(dy) > 2 * abs(dx):
                    x = x0
                else:
                    side = max(abs(dx), abs(dy))
                    x, y = x0 + math.copysign(side, dx), y0 + math.copysign(side, dy)
            draft = ShapeObj(tool, (x0, y0), (x, y), **self.style_of[tool])
        elif tool == "draw":
            lx, ly = self._points[-1]
            if math.hypot(x - lx, y - ly) * self.transform().m11() < 2:
                return
            self._points.append((x, y))
            draft = PathObj((tuple(self._points),), **self.style_of["draw"])
        elif tool == "whiteout":
            draft = WhiteoutObj(min(x0, x), min(y0, y), max(x0, x), max(y0, y), **self.style_of["whiteout"])
            self.rubber = (page, draft.bounds())
        else:  # markup
            self.rubber = (page, (min(x0, x), min(y0, y), max(x0, x), max(y0, y)))
            return
        if self._draft:
            self._draft.set_obj(draft)
        else:
            self._draft = ObjItem(draft, self.pages[page], 50000)

    def resized(self, obj, handle, x, y, shift=False):
        """The object after dragging one of its handles to (x, y)."""
        if handle in ("p1", "p2"):
            return replace(obj, **{handle: (x, y)})
        x0, y0, x1, y1 = obj.bounds()
        least = 6
        if isinstance(obj, TextObj):
            if handle in ("e", "w"):
                width = max(x - x0 if handle == "e" else x1 - x, obj.size * 1.5)
                new = replace(obj, wrap=width)
            else:
                height = y1 - y if "n" in handle else y - y0
                width = x1 - x if "w" in handle else x - x0
                new = obj.scaled(max(height / (y1 - y0), width / (x1 - x0), 0.05))
            a, b, c, d = new.bounds()
            return new.moved(x1 - c if "w" in handle else x0 - a, y1 - d if "n" in handle else y0 - b)
        nx0, ny0, nx1, ny1 = x0, y0, x1, y1
        if "w" in handle:
            nx0 = min(x, x1 - least)
        if "e" in handle:
            nx1 = max(x, x0 + least)
        if "n" in handle:
            ny0 = min(y, y1 - least)
        if "s" in handle:
            ny1 = max(y, y0 + least)
        # Pictures and signatures keep their proportions unless Shift is held; shapes the reverse.
        keep = isinstance(obj, (ImageObj, PathObj)) != shift
        if len(handle) == 2 and keep:
            k = max((nx1 - nx0) / (x1 - x0), (ny1 - ny0) / (y1 - y0))
            w, h = (x1 - x0) * k, (y1 - y0) * k
            nx0, nx1 = (x1 - w, x1) if "w" in handle else (x0, x0 + w)
            ny0, ny1 = (y1 - h, y1) if "n" in handle else (y0, y0 + h)
        return obj.fitted((nx0, ny0, nx1, ny1))

    def mouseReleaseEvent(self, e):
        if self.editor:
            super().mouseReleaseEvent(e)
            return
        drag, self._drag = self._drag, None
        if not drag:
            return
        kind = drag[0]
        if kind == "pan":
            self.set_cursor_for_tool()
        elif kind in ("move", "resize"):
            self._finish_move(drag)
        else:
            self._finish_draw(drag[1], drag[2], drag[3])

    def set_cursor_for_tool(self):
        self.viewport().setCursor(Qt.ArrowCursor if self.tool == "select" else Qt.CrossCursor)

    def _finish_move(self, drag):
        page, obj = drag[1], self.selected_item.obj
        if obj is drag[4]:
            return
        target = page
        if drag[0] == "move":
            x0, y0, x1, y1 = obj.bounds()
            mid = self.pages[page].mapToScene((x0 + x1) / 2, (y0 + y1) / 2)
            target = self.locate(mid)[0]
        if target != page:
            d = self.pages[page].pos() - self.pages[target].pos()
            self._commit(self.engine.move_to_page, page, target, obj.moved(d.x(), d.y()))
        else:
            self._commit(self.engine.update_object, page, obj)

    def _finish_draw(self, page, x0, y0):
        draft, self._draft = self._draft, None
        rubber, self.rubber = self.rubber, None
        if draft:
            self.scene().removeItem(draft)
        self.overlay.update()
        if self.tool in MARKUPS:
            r = rubber[1] if rubber else (x0, y0, x0, y0)  # a click marks the word
            obj = self.engine.markup(page, r, self.tool, self.style_of[self.tool]["color"])
            a, b, c, d = obj.bounds()
            if c - a > 1 and d - b > 1:
                self.add(page, obj, select=False)
        elif self.tool == "draw":
            obj = draft.obj if draft else PathObj((((x0, y0),),), **self.style_of["draw"])
            self.add(page, obj, select=False)
        elif draft:
            a, b, c, d = draft.obj.bounds()
            if max(c - a, d - b) > 4:
                self.add(page, draft.obj, select=self.tool in SHAPES)

    def mouseDoubleClickEvent(self, e):
        if self.editor:
            super().mouseDoubleClickEvent(e)
            return
        if not self.pages or e.button() != Qt.LeftButton:
            return
        page, x, y = self.locate(self.mapToScene(e.position().toPoint()))
        if self.tool not in ("select", "edit_text"):
            self.mousePressEvent(e)
            return
        self._drag = None
        obj = self.object_at(page, x, y)
        if isinstance(obj, (TextObj, NoteObj)):
            self.edit_object(page, obj)
        elif not obj or isinstance(obj, MarkupObj) or self.tool == "edit_text":
            if not self.edit_line_at(page, x, y) and self.tool == "edit_text":
                self.message.emit(tr("no_text_here"))

    def leaveEvent(self, e):
        if self.hover:
            self.hover = None
            self.overlay.update()
        super().leaveEvent(e)

    # --- keyboard and context menu -------------------------------------------

    def keyPressEvent(self, e):
        if self.editor:
            super().keyPressEvent(e)
            return
        ctrl = bool(e.modifiers() & Qt.ControlModifier)
        step = 10 if e.modifiers() & Qt.ShiftModifier else 1
        arrows = {Qt.Key_Left: (-step, 0), Qt.Key_Right: (step, 0), Qt.Key_Up: (0, -step), Qt.Key_Down: (0, step)}
        item = self.selected_item
        if e.key() in (Qt.Key_Delete, Qt.Key_Backspace) and item:
            self.delete_selected()
        elif e.key() == Qt.Key_Escape:
            self.select(None)
            self.tool_done.emit()
        elif ctrl and e.key() == Qt.Key_C and item:
            self.copy_selected()
        elif ctrl and e.key() == Qt.Key_X and item:
            self.copy_selected()
            self.delete_selected()
        elif ctrl and e.key() == Qt.Key_V:
            self.paste()
        elif ctrl and e.key() == Qt.Key_D and item:
            self.duplicate_selected()
        elif e.key() in arrows and item and item.obj.movable:
            obj = item.obj.moved(*arrows[e.key()])
            self._commit(self.engine.update_object, self.selected_page, obj, merge=(obj.id, "nudge"))
        elif e.key() in (Qt.Key_Return, Qt.Key_Enter) and item:
            self.edit_object(self.selected_page, item.obj)
        else:
            super().keyPressEvent(e)

    def contextMenuEvent(self, e):
        if not self.pages or self.editor:
            return
        page, x, y = self.locate(self.mapToScene(e.pos()))
        obj = self.object_at(page, x, y)
        menu = QMenu(self)
        if obj:
            self.tool_done.emit()
            self.select(obj.id)
            if isinstance(obj, (TextObj, NoteObj)):
                menu.addAction(tr("edit"), lambda: self.edit_object(page, obj))
            menu.addAction(tr("copy"), self.copy_selected)
            menu.addAction(tr("duplicate"), self.duplicate_selected)
            menu.addAction(tr("to_front"), lambda: self.restack_selected(True))
            menu.addAction(tr("to_back"), lambda: self.restack_selected(False))
            menu.addSeparator()
            menu.addAction(tr("delete"), self.delete_selected)
        else:
            if self.engine.line_at(page, x, y):
                menu.addAction(tr("edit_text"), lambda: self.edit_line_at(page, x, y))
            if self._clip:
                menu.addAction(tr("paste"), self.paste)
        if not menu.isEmpty():
            menu.exec(e.globalPos())
