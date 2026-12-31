"""Page thumbnails: lazy, multi-select, drag to reorder."""
import sys

from PySide6.QtCore import QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QDrag, QPainter, QPen
from PySide6.QtWidgets import (QAbstractItemView, QListWidget, QListWidgetItem, QStyle, QStyledItemDelegate)

from .paint import paint_page

W, H = 118, 150


class _Delegate(QStyledItemDelegate):
    def sizeHint(self, option, index):
        return QSize(W + 24, H + 36)

    def paint(self, p, option, index):
        thumbs = self.parent()
        row = index.row()
        cell = QRectF(option.rect).adjusted(5, 3, -5, -3)
        p.save()
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        if option.state & QStyle.State_Selected:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#cfe8df"))
            p.drawRoundedRect(cell, 6, 6)
        box = thumbs.page_box(row, cell)
        p.fillRect(box, Qt.white)
        pm = thumbs.pixmap(row)
        if pm:
            p.drawPixmap(box, pm, QRectF(pm.rect()))
        current = row == thumbs.current
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor("#0e7a5f" if current else "#aab4bd"), 2 if current else 1))
        p.drawRect(box)
        p.setPen(QColor("#0e7a5f" if current else "#52606c"))
        p.drawText(cell.adjusted(0, 0, 0, -3), Qt.AlignHCenter | Qt.AlignBottom, str(row + 1))
        p.restore()


class Thumbnails(QListWidget):
    page_clicked = Signal(int)
    reorder_wanted = Signal(list)
    delete_wanted = Signal()

    def __init__(self, engine, to_pixmap, parent=None):
        super().__init__(parent)
        self.engine, self.to_pixmap = engine, to_pixmap
        self.current = 0
        self._snap, self._shown, self._sizes = None, [], []
        self._cache, self._queue = {}, []
        self._timer = QTimer(self, interval=10, timeout=self._render_next)
        self.setItemDelegate(_Delegate(self))
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setUniformItemSizes(True)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QAbstractItemView.InternalMove)
        self.verticalScrollBar().setSingleStep(24)
        self.itemClicked.connect(lambda it: self.page_clicked.emit(self.row(it)))

    def page_box(self, row, cell):
        w, h = self._sizes[row]
        k = min(W / w, H / h)
        return QRectF(cell.center().x() - w * k / 2, cell.top() + 5 + (H - h * k) / 2, w * k, h * k)

    def pixmap(self, row):
        if row not in self._cache and row not in self._queue:
            self._queue.append(row)
            self._timer.start()
        return self._cache.get(row)

    def _render_next(self):
        while self._queue:
            row = self._queue.pop(0)
            if row >= self.count() or not self.visualItemRect(self.item(row)).intersects(self.viewport().rect()):
                continue
            w, h = self._sizes[row]
            scale = min(W / w, H / h) * self.devicePixelRatioF() * 1.5
            pm = self.to_pixmap(self.engine.render(row, scale))
            p = QPainter(pm)
            p.scale(pm.width() / w, pm.height() / h)
            paint_page(p, self.engine.objects[row])
            p.end()
            self._cache[row] = pm
            self.viewport().update()
            return
        self._timer.stop()

    def sync(self):
        e = self.engine
        if e.snap is not self._snap:
            self._snap = e.snap
            self._cache.clear()
            self._sizes = [e.page_size(i) for i in range(e.page_count)]
            while self.count() > e.page_count:
                self.takeItem(self.count() - 1)
            while self.count() < e.page_count:
                self.addItem(QListWidgetItem())
        else:
            for i, objs in enumerate(e.objects):
                if objs is not self._shown[i]:
                    self._cache.pop(i, None)
        self._shown = list(e.objects)
        self.viewport().update()

    def set_current(self, i):
        if i != self.current:
            self.current = i
            if i < self.count():
                self.scrollToItem(self.item(i))
            self.viewport().update()

    def selected_pages(self):
        """Selected rows, or the page being viewed when nothing is selected."""
        rows = sorted(self.row(it) for it in self.selectedItems())
        return rows or [min(self.current, max(self.count() - 1, 0))]

    def select_pages(self, rows):
        self.clearSelection()
        for r in rows:
            if 0 <= r < self.count():
                self.item(r).setSelected(True)

    # --- dragging -----------------------------------------------------------

    def startDrag(self, actions):
        # Our own drag: the list must not remove rows itself, the engine reorders.
        drag = QDrag(self)
        drag.setMimeData(self.model().mimeData(self.selectedIndexes()))
        pm = self._cache.get(self.currentRow())
        if pm:
            drag.setPixmap(pm.scaledToWidth(70, Qt.SmoothTransformation))
        drag.exec(Qt.MoveAction)

    def dragEnterEvent(self, e):
        super().dragEnterEvent(e) if e.source() is self else e.ignore()

    def dragMoveEvent(self, e):
        super().dragMoveEvent(e) if e.source() is self else e.ignore()

    def dropEvent(self, e):
        if e.source() is not self:
            e.ignore()
            return
        pos = e.position().toPoint()
        item = self.itemAt(pos)
        target = self.count()
        if item:
            target = self.row(item) + (pos.y() > self.visualItemRect(item).center().y())
        self.setState(QAbstractItemView.NoState)
        e.accept()
        self.viewport().update()
        QTimer.singleShot(0, lambda: self.move_pages(self.selected_pages(), target))

    def move_pages(self, rows, target):
        """Ask for `rows` to be placed before the page now at index `target`."""
        rest = [i for i in range(self.count()) if i not in rows]
        at = sum(i < target for i in rest)
        order = rest[:at] + list(rows) + rest[at:]
        if order != list(range(self.count())):
            self.reorder_wanted.emit(order)
            self.select_pages(range(at, at + len(rows)))

    def keyPressEvent(self, e):
        # The key labelled "delete" on a Mac keyboard is Backspace.
        delete = (Qt.Key_Delete, Qt.Key_Backspace) if sys.platform == "darwin" else (Qt.Key_Delete,)
        if e.key() in delete and self.selectedItems():
            self.delete_wanted.emit()
        else:
            super().keyPressEvent(e)
            if e.key() in (Qt.Key_Up, Qt.Key_Down, Qt.Key_Home, Qt.Key_End, Qt.Key_PageUp, Qt.Key_PageDown):
                self.page_clicked.emit(self.currentRow())
