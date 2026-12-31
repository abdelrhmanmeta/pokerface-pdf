"""Small dialogs: signature, note, page range, about."""
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (QCheckBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit,
                               QPushButton, QVBoxLayout, QWidget)

from .. import APP_NAME, AUTHOR, VERSION
from ..engine import IMAGE_EXT, PdfError, clear_background, load_image, parse_ranges
from ..i18n import tr
from ..objects import PathObj
from . import icons
from .paint import paint_object

INKS = ("#14213d", "#1a4fa3", "#111111", "#b3261e")


def image_filter():
    return f"{tr('filter_images')} ({' '.join('*' + e for e in IMAGE_EXT)})"


def buttons(dialog, ok_key="ok"):
    ok, cancel = QPushButton(tr(ok_key)), QPushButton(tr("cancel"))
    ok.setObjectName("primary")
    ok.setDefault(True)
    ok.clicked.connect(dialog.accept)
    cancel.clicked.connect(dialog.reject)
    row = QHBoxLayout()
    row.addStretch()
    row.addWidget(cancel)
    row.addWidget(ok)
    return row, ok


class SignaturePad(QWidget):
    def __init__(self, on_change):
        super().__init__()
        self.setFixedSize(460, 190)
        self.setCursor(Qt.CrossCursor)
        self.strokes, self.color, self.width_, self.on_change = [], INKS[0], 2.6, on_change

    def clear(self):
        self.strokes = []
        self.update()
        self.on_change()

    def mousePressEvent(self, e):
        self.strokes.append([(e.position().x(), e.position().y())])
        self.update()
        self.on_change()

    def mouseMoveEvent(self, e):
        if self.strokes and e.buttons() & Qt.LeftButton:
            self.strokes[-1].append((e.position().x(), e.position().y()))
            self.update()

    def result(self):
        return tuple(tuple(s) for s in self.strokes)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor("#b9c2ca"), 1))
        p.setBrush(Qt.white)
        p.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 8, 8)
        p.setPen(QPen(QColor("#c9d1d8"), 1, Qt.DashLine))
        p.drawLine(QPointF(30, 145), QPointF(430, 145))
        if self.strokes:
            paint_object(p, PathObj(self.result(), self.color, self.width_))
        else:
            p.setPen(QColor("#8a96a1"))
            p.drawText(self.rect().adjusted(0, 150, 0, 0), Qt.AlignCenter, tr("sig_hint"))


class SignatureDialog(QDialog):
    """After accept: .image = (bytes, w, h) or None; otherwise use .pad."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("sig_title"))
        self.image = None
        self.pad = SignaturePad(self._refresh)
        self.clean = QCheckBox(tr("sig_clean"))
        self.clean.setChecked(True)
        inks = QHBoxLayout()
        for c in INKS:
            b = QPushButton()
            b.setFixedSize(26, 26)
            b.setStyleSheet(f"background:{c};border-radius:13px;border:2px solid white;min-width:0;padding:0")
            b.setAccessibleName(c)
            b.clicked.connect(lambda _=False, c=c: self._ink(c))
            inks.addWidget(b)
        inks.addStretch()
        clear, pick = QPushButton(tr("sig_clear")), QPushButton(tr("sig_image"))
        clear.setAutoDefault(False)
        pick.setAutoDefault(False)
        clear.clicked.connect(self.pad.clear)
        pick.clicked.connect(self._pick)
        inks.addWidget(clear)
        inks.addWidget(pick)
        self.error = QLabel()
        self.error.setObjectName("error")
        self.error.hide()
        row, self.ok = buttons(self, "sig_insert")
        box = QVBoxLayout(self)
        box.addWidget(self.pad)
        box.addLayout(inks)
        box.addWidget(self.clean)
        box.addWidget(self.error)
        box.addLayout(row)
        self._refresh()

    def _refresh(self):
        self.ok.setEnabled(bool(self.pad.strokes))

    def _ink(self, color):
        self.pad.color = color
        self.pad.update()

    def _pick(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("sig_title"), "", image_filter())
        if path:
            self.use_image(path)

    def use_image(self, path):
        try:
            self.image = clear_background(path) if self.clean.isChecked() else load_image(path)
        except PdfError as exc:
            self.error.setText(tr(exc.key))
            self.error.show()
            return
        self.accept()


class NoteDialog(QDialog):
    def __init__(self, text="", parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("note_title"))
        self.edit = QPlainTextEdit(text)
        self.edit.setMinimumSize(320, 140)
        row, _ = buttons(self)
        box = QVBoxLayout(self)
        box.addWidget(self.edit)
        box.addLayout(row)

    def text(self):
        return self.edit.toPlainText().strip()


class ExtractDialog(QDialog):
    def __init__(self, count, initial, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("extract_title"))
        self.count = count
        self.edit = QLineEdit(initial)
        self.edit.setMinimumWidth(320)
        self.error = QLabel()
        self.error.setObjectName("error")
        row, _ = buttons(self)
        box = QVBoxLayout(self)
        box.addWidget(QLabel(tr("extract_label")))
        box.addWidget(self.edit)
        box.addWidget(self.error)
        box.addLayout(row)

    def accept(self):
        try:
            self.pages = parse_ranges(self.edit.text(), self.count)
        except PdfError as exc:
            self.error.setText(f"{tr(exc.key)} (1–{self.count})")
            return
        super().accept()


class AboutDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("about"))
        box = QVBoxLayout(self)
        box.setContentsMargins(36, 26, 36, 22)
        box.setSpacing(8)
        logo = QLabel()
        logo.setPixmap(icons.logo(88))
        rows = [logo, QLabel(APP_NAME), QLabel(tr("version", VERSION)), QLabel(tr("by", AUTHOR)), QLabel(tr("about_text"))]
        rows[1].setObjectName("title")
        rows[3].setObjectName("strong")
        for w in rows:
            w.setAlignment(Qt.AlignCenter)
            box.addWidget(w)
        ok = QPushButton(tr("ok"))
        ok.setObjectName("primary")
        ok.clicked.connect(self.accept)
        box.addSpacing(6)
        box.addWidget(ok, 0, Qt.AlignCenter)
