"""The main window: menus, toolbar, property bar, page panel, file handling."""
import os
import sys
from dataclasses import replace

from PySide6.QtCore import QLibraryInfo, QSettings, QSize, Qt, QTimer, QTranslator
from PySide6.QtGui import QAction, QActionGroup, QColor, QIcon, QKeySequence, QPainter, QPalette, QPixmap
from PySide6.QtWidgets import (QApplication, QColorDialog, QComboBox, QDialog, QDoubleSpinBox, QFileDialog,
                               QGridLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMainWindow, QMenu,
                               QMessageBox, QPushButton, QSplitter, QStackedWidget, QToolBar, QToolButton,
                               QVBoxLayout, QWidget, QWidgetAction)

from .. import APP_NAME, AUTHOR, fonts, i18n
from ..engine import IMAGE_EXT, Engine, PasswordNeeded, PdfError, load_image
from ..i18n import tr
from . import icons
from .dialogs import AboutDialog, ExtractDialog, NoteDialog, SignatureDialog, image_filter
from .thumbs import Thumbnails
from .view import MARKUPS, SHAPES, PdfView, kind_of, to_pixmap

STYLE = """
QMainWindow, QDialog { background: #f7f9fa; }
QWidget { color: #26323d; }
QMenuBar { background: #ffffff; padding: 2px 6px; }
QMenuBar::item { padding: 4px 9px; border-radius: 4px; background: transparent; }
QMenuBar::item:selected { background: #e3efeb; }
QMenu { background: #ffffff; border: 1px solid #cfd6dc; padding: 4px; }
QMenu::item { padding: 6px 26px 6px 26px; border-radius: 4px; }
QMenu::item:selected { background: #e3efeb; }
QMenu::item:disabled { color: #a3adb6; }
QMenu::separator { height: 1px; background: #e3e8ec; margin: 4px 8px; }
QToolBar { background: #ffffff; border: none; border-bottom: 1px solid #dde3e8; padding: 3px 6px; spacing: 1px; }
QToolBar::separator { background: #dde3e8; width: 1px; margin: 7px 4px; }
QToolButton { border: 1px solid transparent; border-radius: 6px; padding: 3px 5px; }
QToolButton:hover { background: #edf2f4; }
QToolButton:pressed, QToolButton:checked { background: #d5eae3; border-color: #9fcfbf; }
QToolButton:disabled { color: #a3adb6; }
QToolButton[popupMode="1"] { padding-right: 15px; }
QToolButton::menu-button { border: none; width: 13px; }
QPushButton { background: #ffffff; border: 1px solid #c5ced6; border-radius: 6px; padding: 6px 16px; min-width: 56px; }
QPushButton:hover { background: #eef3f5; }
QPushButton:disabled { color: #a3adb6; }
QPushButton#primary { background: #0e7a5f; color: white; border-color: #0e7a5f; font-weight: 600; }
QPushButton#primary:hover { background: #0b6850; }
QPushButton#primary:disabled { background: #a9cdc2; border-color: #a9cdc2; }
QLineEdit, QPlainTextEdit {
  background: white; border: 1px solid #c5ced6; border-radius: 5px; padding: 3px 6px; selection-background-color: #0e7a5f; }
QLineEdit:focus, QPlainTextEdit:focus { border-color: #0e7a5f; }
QListWidget { background: #eef1f4; border: none; outline: none; }
#panel { background: #eef1f4; border: none; }
#panelTitle { font-weight: 600; padding: 7px 10px 3px 10px; }
#props { background: #f7f9fa; }
#hint { color: #5b6873; padding: 0 6px; }
#findbar { background: #ffffff; border-bottom: 1px solid #dde3e8; }
#welcome { background: #eef1f4; }
#title { font-size: 26px; font-weight: 700; }
#sub { font-size: 15px; color: #52606c; }
#strong { font-weight: 600; }
#error { color: #b3261e; }
QStatusBar { background: #ffffff; border-top: 1px solid #dde3e8; }
QStatusBar::item { border: none; }
QSplitter::handle { background: #dde3e8; }
QToolTip { background: #26323d; color: white; border: none; padding: 4px; }
"""



def apply_theme(app):
    """Light look with our accent colour, whatever the system theme is."""
    app.styleHints().setColorScheme(Qt.ColorScheme.Light)
    app.setStyle("Fusion")
    pal = app.palette()
    for role, color in ((QPalette.Highlight, "#0e7a5f"), (QPalette.HighlightedText, "#ffffff"),
                        (QPalette.Accent, "#0e7a5f"), (QPalette.Button, "#ffffff"), (QPalette.Window, "#f7f9fa")):
        pal.setColor(role, QColor(color))
    app.setPalette(pal)
    app.setStyleSheet(STYLE)


PALETTE = ("#000000", "#4a5560", "#9aa5af", "#ffffff", "#d32f2f", "#e8710a", "#ffd54f", "#ffe14d",
           "#0e7a5f", "#43a047", "#a5e06e", "#7fdcf5", "#1a4fa3", "#1e88e5", "#8e24aa", "#f48fb1")
ZOOMS = (50, 75, 100, 125, 150, 200, 300, 400)
TOOLS = ("select", "text", "edit_text", "draw", *SHAPES, *MARKUPS, "note", "whiteout")

# property -> tool/object kinds it applies to
PROPS = {
    "family": ("text",), "size": ("text",), "bold": ("text",), "italic": ("text",), "align": ("text",),
    "color": ("text", "draw", *SHAPES, *MARKUPS, "note", "whiteout"),
    "fill": ("rect", "ellipse"),
    "width": ("draw", *SHAPES),
}


def swatch(color):
    pm = QPixmap(36, 36)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QColor("#8a96a1"))
    p.setBrush(QColor(color) if color else Qt.white)
    p.drawRoundedRect(3, 3, 30, 30, 6, 6)
    if not color:
        p.setPen(QColor("#d32f2f"))
        p.drawLine(6, 30, 30, 6)
    p.end()
    return QIcon(pm)


class ColorButton(QToolButton):
    """Shows a colour; opens a small palette. on_pick(hex or '')."""
    def __init__(self, on_pick, can_be_empty=False):
        super().__init__()
        self.on_pick, self.can_be_empty, self.color = on_pick, can_be_empty, "#000000"
        self.setPopupMode(QToolButton.InstantPopup)
        self.setIconSize(QSize(20, 20))
        self.setMenu(QMenu(self))
        self.menu().aboutToShow.connect(self._fill_menu)

    def show_color(self, color):
        self.color = color
        self.setIcon(swatch(color))

    def _pick(self, color):
        self.menu().close()
        self.show_color(color)
        self.on_pick(color)

    def _fill_menu(self):
        menu = self.menu()
        menu.clear()
        host = QWidget()
        grid = QGridLayout(host)
        grid.setContentsMargins(6, 6, 6, 6)
        grid.setSpacing(2)
        for n, c in enumerate(PALETTE):
            b = QToolButton()
            b.setIcon(swatch(c))
            b.setIconSize(QSize(22, 22))
            b.setToolTip(c)
            b.clicked.connect(lambda _=False, c=c: self._pick(c))
            grid.addWidget(b, n // 4, n % 4)
        act = QWidgetAction(menu)
        act.setDefaultWidget(host)
        menu.addAction(act)
        if self.can_be_empty:
            menu.addAction(tr("no_fill"), lambda: self._pick(""))
        menu.addAction(tr("more_colors"), self._more)

    def _more(self):
        c = QColorDialog.getColor(QColor(self.color or "#ffffff"), self.window(), tr("color"))
        if c.isValid():
            self._pick(c.name())


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.engine = Engine()
        self.settings = QSettings(QSettings.IniFormat, QSettings.UserScope, "PokerfacePDF", "PokerfacePDF")
        i18n.set_language(self.settings.value("language", "en"))
        self._untouched = None  # the opened file, until the user decides where Save goes
        self._loading_props = False
        self._qt_texts = QTranslator(self)
        self.act = {}
        if sys.platform != "darwin":  # there the icon belongs to the .app, not to windows
            self.setWindowIcon(icons.app_icon())
        self.setAcceptDrops(True)
        room = self.screen().availableSize()
        self.resize(min(1320, room.width() - 20), min(840, room.height() - 50))
        self._build_actions()
        self._build_central()
        self._build_toolbars()
        self._build_menus()
        self._build_status()
        self.retranslate()
        self.refresh()

    # --- construction -------------------------------------------------------

    def _action(self, key, slot, *shortcuts, needs_doc=True, checkable=False):
        """`shortcuts`: Qt standard keys or strings; Qt turns "Ctrl" into Cmd on macOS."""
        a = QAction(self)
        if key in icons._SVG:
            a.setIcon(icons.icon(key))
        a.setShortcuts(list(dict.fromkeys(QKeySequence(s) for s in shortcuts)))
        # Only About and Quit move to the macOS app menu; Qt would otherwise guess from the texts.
        a.setMenuRole({"about": QAction.AboutRole, "quit": QAction.QuitRole}.get(key, QAction.NoRole))
        a.setCheckable(checkable)
        a.setProperty("needs_doc", needs_doc)
        a.triggered.connect(lambda *_: slot())
        self.act[key] = a
        self.addAction(a)
        return a

    def _build_actions(self):
        A = self._action
        A("open", self.open_dialog, QKeySequence.Open, needs_doc=False)
        A("new_blank", self.new_blank, QKeySequence.New, needs_doc=False)
        A("from_images", self.images_dialog, needs_doc=False)
        A("save", self.save, QKeySequence.Save)
        A("save_as", self.save_as, "Ctrl+Shift+S")
        A("quit", self.close, "Ctrl+Q", needs_doc=False)
        self.tools = QActionGroup(self)
        for t in TOOLS:
            a = A(t, lambda t=t: self.set_tool(t), checkable=True)
            self.tools.addAction(a)
        self.act["select"].setChecked(True)
        A("image", self.image_dialog)
        A("signature", self.signature_dialog)
        A("undo", self.undo, QKeySequence.Undo)
        A("redo", self.redo, QKeySequence.Redo, "Ctrl+Shift+Z")
        A("zoom_in", lambda: self.view.set_zoom(self.view.zoom * 1.2), QKeySequence.ZoomIn, "Ctrl+=")
        A("zoom_out", lambda: self.view.set_zoom(self.view.zoom / 1.2), QKeySequence.ZoomOut)
        A("fit_width", lambda: self.view.fit(), "Ctrl+0")
        A("fit_page", lambda: self.view.fit(True), "Ctrl+9")
        A("find", self.show_find, QKeySequence.Find)
        A("language", self.toggle_language, needs_doc=False)
        A("about", lambda: AboutDialog(self).exec(), "F1", needs_doc=False)
        A("rotate_left", lambda: self.rotate_pages(-90), "Ctrl+Shift+Left")
        A("rotate_right", lambda: self.rotate_pages(90), "Ctrl+Shift+Right")
        A("insert_blank", self.insert_blank)
        A("delete_pages", self.delete_pages).setIcon(icons.icon("delete"))
        A("merge", self.merge_dialog)
        A("extract", self.extract_dialog)

    def _build_central(self):
        self.view = PdfView(self.engine)
        self.thumbs = Thumbnails(self.engine, to_pixmap)
        v = self.view
        v.changed.connect(self.refresh)
        v.selection_changed.connect(self.refresh_props)
        v.tool_done.connect(lambda: self.set_tool("select"))
        v.page_changed.connect(self.thumbs.set_current)
        v.page_changed.connect(lambda *_: self.refresh_status())
        v.zoom_changed.connect(lambda *_: self.refresh_status())
        v.message.connect(lambda m: self.statusBar().showMessage(m, 7000))
        v.note_wanted.connect(self.edit_note, Qt.QueuedConnection)
        self.thumbs.page_clicked.connect(v.go_to_page)
        self.thumbs.reorder_wanted.connect(lambda order: self.page_op(self.engine.reorder, order))
        self.thumbs.delete_wanted.connect(self.delete_pages)

        panel = QWidget(objectName="panel")
        box = QVBoxLayout(panel)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        self.panel_title = QLabel(objectName="panelTitle")
        box.addWidget(self.panel_title)
        box.addWidget(self.thumbs, 1)
        row = QHBoxLayout()
        row.setContentsMargins(6, 4, 6, 6)
        for key in ("rotate_left", "rotate_right", "insert_blank", "merge", "extract", "delete_pages"):
            b = QToolButton()
            b.setDefaultAction(self.act[key])
            b.setIconSize(QSize(20, 20))
            row.addWidget(b)
        box.addLayout(row)
        panel.setMinimumWidth(188)
        panel.setMaximumWidth(260)
        self.thumbs.setContextMenuPolicy(Qt.CustomContextMenu)
        self.thumbs.customContextMenuRequested.connect(
            lambda pos: self.pages_menu.exec(self.thumbs.viewport().mapToGlobal(pos)))

        self.findbar = QWidget(objectName="findbar")
        row = QHBoxLayout(self.findbar)
        row.setContentsMargins(10, 5, 10, 5)
        self.find_edit = QLineEdit()
        self.find_edit.setClearButtonEnabled(True)
        self.find_edit.setMaximumWidth(360)
        self.find_edit.returnPressed.connect(lambda: self.find_step(1))
        self.find_edit.textChanged.connect(lambda *_: self._find_timer.start())
        self._find_timer = QTimer(self, interval=350, singleShot=True, timeout=self.run_find)
        self.find_count = QLabel(objectName="hint")
        row.addWidget(self.find_edit, 1)
        self.find_buttons = {}
        for key, fn in (("previous", lambda: self.find_step(-1)), ("next", lambda: self.find_step(1)),
                        ("close", self.hide_find)):
            b = QToolButton()
            b.setIcon(icons.icon(key))
            b.clicked.connect(lambda _=False, fn=fn: fn())
            self.find_buttons[key] = b
            row.addWidget(b)
        row.insertWidget(row.count() - 1, self.find_count)
        row.addStretch(1)
        self.findbar.hide()

        right = QWidget()
        box = QVBoxLayout(right)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        box.addWidget(self.findbar)
        box.addWidget(self.view, 1)
        split = QSplitter()
        split.setHandleWidth(1)
        split.addWidget(panel)
        split.addWidget(right)
        split.setStretchFactor(1, 1)
        split.setCollapsible(1, False)
        split.setSizes([200, 1100])

        self.stack = QStackedWidget()
        self.stack.addWidget(self._welcome())
        self.stack.addWidget(split)
        self.setCentralWidget(self.stack)

    def _welcome(self):
        page = QWidget(objectName="welcome")
        box = QVBoxLayout(page)
        box.setSpacing(10)
        box.addStretch(2)
        logo = QLabel()
        logo.setPixmap(icons.logo(120))
        self.w_title, self.w_sub = QLabel(APP_NAME, objectName="title"), QLabel(objectName="sub")
        self.w_drop, self.w_by = QLabel(objectName="hint"), QLabel(objectName="hint")
        for w in (logo, self.w_title, self.w_sub):
            w.setAlignment(Qt.AlignCenter)
            box.addWidget(w)
        box.addSpacing(12)
        row = QHBoxLayout()
        row.addStretch()
        self.w_buttons = {}
        for key, name in (("welcome_open", "open"), ("new_blank", "new_blank"), ("from_images", "from_images")):
            b = QPushButton()
            b.setMinimumHeight(38)
            b.clicked.connect(self.act[name].trigger)
            row.addWidget(b)
            self.w_buttons[key] = b
        self.w_buttons["welcome_open"].setObjectName("primary")
        row.addStretch()
        box.addLayout(row)
        for w in (self.w_drop, self.w_by):
            w.setAlignment(Qt.AlignCenter)
        box.addWidget(self.w_drop)
        box.addStretch(3)
        box.addWidget(self.w_by)
        box.addSpacing(8)
        return page

    def _build_toolbars(self):
        bar = self.bar = QToolBar()
        bar.setMovable(False)
        bar.setContextMenuPolicy(Qt.PreventContextMenu)
        bar.setIconSize(QSize(24, 24))
        bar.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        a = self.act
        bar.addActions([a["open"], a["save"], a["save_as"]])
        bar.addSeparator()
        bar.addActions([a["select"], a["text"], a["edit_text"], a["image"], a["draw"]])
        self.shape_button = self._group_button(SHAPES)
        self.markup_button = self._group_button(MARKUPS)
        bar.addWidget(self.shape_button)
        bar.addWidget(self.markup_button)
        bar.addActions([a["note"], a["signature"], a["whiteout"]])
        bar.addSeparator()
        bar.addActions([a["undo"], a["redo"]])
        bar.addSeparator()
        bar.addAction(a["zoom_out"])
        self.zoom_box = QComboBox()
        self.zoom_box.setMinimumWidth(92)
        self.zoom_box.activated.connect(self._zoom_picked)
        bar.addWidget(self.zoom_box)
        bar.addAction(a["zoom_in"])
        bar.addSeparator()
        bar.addActions([a["find"], a["language"], a["about"]])
        self.addToolBar(bar)
        self.addToolBarBreak()

        props = self.props = QToolBar(objectName="props")
        props.setMovable(False)
        props.setContextMenuPolicy(Qt.PreventContextMenu)
        props.setFixedHeight(46)
        self.addToolBar(props)
        self.view.style_bar = props
        self.p_family = QComboBox()
        self.p_family.addItems(fonts.families())
        self.p_family.activated.connect(lambda *_: self.set_prop("family", self.p_family.currentText()))
        self.p_size, self.p_width = QDoubleSpinBox(), QDoubleSpinBox()
        for box, lo, hi, step, key in ((self.p_size, 4, 400, 1, "size"), (self.p_width, 0.5, 40, 0.5, "width")):
            box.setRange(lo, hi)
            box.setSingleStep(step)
            box.setDecimals(1)
            box.setMinimumWidth(78)
            box.setKeyboardTracking(False)
            box.valueChanged.connect(lambda v, key=key: self.set_prop(key, round(v, 1)))
        self.p_bold, self.p_italic = QToolButton(), QToolButton()
        for b, key in ((self.p_bold, "bold"), (self.p_italic, "italic")):
            b.setIcon(icons.icon(key))
            b.setIconSize(QSize(20, 20))
            b.setCheckable(True)
            b.clicked.connect(lambda on, key=key: self.set_prop(key, on))
        self.p_align = QToolButton()
        self.p_align.setIconSize(QSize(20, 20))
        self.p_align.setPopupMode(QToolButton.InstantPopup)
        self.p_align.setMenu(QMenu(self))
        self.p_color = ColorButton(lambda c: self.set_prop("color", c))
        self.p_fill = ColorButton(lambda c: self.set_prop("fill", c), can_be_empty=True)
        self.prop_actions, self.prop_labels = {}, {}
        for key, widget, label in (("family", self.p_family, "font"), ("size", self.p_size, "size"),
                                   ("bold", self.p_bold, None), ("italic", self.p_italic, None),
                                   ("align", self.p_align, None), ("color", self.p_color, "color"),
                                   ("fill", self.p_fill, "fill"), ("width", self.p_width, "stroke")):
            acts = []
            if label:
                lab = QLabel(objectName="hint")
                self.prop_labels[label] = lab
                acts.append(props.addWidget(lab))
            acts.append(props.addWidget(widget))
            self.prop_actions[key] = acts
        self.hint = QLabel(objectName="hint")
        props.addWidget(self.hint)

    def _group_button(self, names):
        b = QToolButton()
        b.setPopupMode(QToolButton.MenuButtonPopup)
        b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        b.setCheckable(True)
        menu = QMenu(b)
        for n in names:
            menu.addAction(self.act[n])
        b.setMenu(menu)
        b.last = names[0]
        b.setIcon(icons.icon(names[0]))
        b.clicked.connect(lambda *_: self.set_tool(b.last))
        return b

    def _build_menus(self):
        self.menus = {}

        def menu(key, *names):
            m = self.menuBar().addMenu("")
            self.menus[key] = m
            for n in names:
                m.addAction(self.act[n]) if n else m.addSeparator()
            return m
        menu("menu_file", "open", "new_blank", "from_images", None, "save", "save_as", None, "quit")
        menu("menu_edit", "undo", "redo", None, "find")
        self.pages_menu = menu("menu_pages", "rotate_left", "rotate_right", None, "insert_blank", "merge", "extract",
                               None, "delete_pages")
        menu("menu_view", "zoom_in", "zoom_out", "fit_width", "fit_page", None, "language")
        menu("menu_help", "about")

    def _build_status(self):
        self.s_page, self.s_zoom = QLabel(objectName="hint"), QLabel(objectName="hint")
        self.statusBar().addPermanentWidget(self.s_page)
        self.statusBar().addPermanentWidget(self.s_zoom)

    # --- language -----------------------------------------------------------

    def toggle_language(self):
        i18n.set_language("en" if i18n.rtl() else "ar")
        self.settings.setValue("language", i18n.language())
        self.retranslate()

    def retranslate(self):
        app = QApplication.instance()
        # Qt's own texts (colour picker, password box, context menus of text fields).
        app.removeTranslator(self._qt_texts)
        if self._qt_texts.load(f"qtbase_{i18n.language()}", QLibraryInfo.path(QLibraryInfo.TranslationsPath)):
            app.installTranslator(self._qt_texts)
        app.setLayoutDirection(Qt.RightToLeft if i18n.rtl() else Qt.LeftToRight)
        for key, a in self.act.items():
            a.setText(tr(key))
            tip = "tip_" + key if "tip_" + key in i18n.STRINGS else \
                "tip_shapes" if key in SHAPES else "tip_markup" if key in MARKUPS else None
            tip = tr(tip) if tip else tr(key)
            keys = a.shortcut().toString(
                QKeySequence.NativeText if sys.platform == "darwin" else QKeySequence.PortableText)
            a.setToolTip(f"{tip} ({keys})" if keys else tip)
        for key, m in self.menus.items():
            m.setTitle(tr(key))
        for b, key in ((self.shape_button, "shapes"), (self.markup_button, "markup")):
            b.setText(tr(key))
            b.setToolTip(tr("tip_" + key))
        self.panel_title.setText(tr("panel_pages"))
        self.w_sub.setText(tr("welcome_sub"))
        self.w_drop.setText(tr("welcome_drop"))
        self.w_by.setText(tr("by", AUTHOR))
        for key, b in self.w_buttons.items():
            b.setText(tr(key))
        self.find_edit.setPlaceholderText(tr("find_hint"))
        for key, b in self.find_buttons.items():
            b.setToolTip(tr(key))
        for key, lab in self.prop_labels.items():
            lab.setText(tr(key))
        for w, key in ((self.p_family, "font"), (self.p_size, "size"), (self.p_bold, "bold"), (self.p_align, "align"),
                       (self.p_color, "color"), (self.p_fill, "fill"), (self.p_width, "stroke")):
            w.setToolTip(tr(key))
            w.setAccessibleName(tr(key))
        self.p_align.menu().clear()
        for side in ("auto", "left", "center", "right"):
            self.p_align.menu().addAction(icons.icon("align_" + side), tr("align_" + side),
                                          lambda side=side: self.set_prop("align", side))
        self.zoom_box.clear()
        for z in ZOOMS:
            self.zoom_box.addItem(f"{z}%", z / 100)
        self.zoom_box.addItem(tr("fit_width"), "width")
        self.zoom_box.addItem(tr("fit_page"), "page")
        self.refresh_props()
        self.refresh_status()
        self._refresh_find_count()

    # --- refreshing ---------------------------------------------------------

    @property
    def has_doc(self):
        return self.engine.doc is not None

    def refresh(self):
        """Bring every widget in line with the engine."""
        for a in self.act.values():
            a.setEnabled(self.has_doc or not a.property("needs_doc"))
        for w in (self.shape_button, self.markup_button, self.zoom_box):
            w.setEnabled(self.has_doc)
        self.act["undo"].setEnabled(self.engine.can_undo)
        self.act["redo"].setEnabled(self.engine.can_redo)
        self.stack.setCurrentIndex(1 if self.has_doc else 0)
        self.props.setVisible(self.has_doc)
        if self.has_doc:
            self.view.sync()
            self.thumbs.sync()
            if self.view.hits or self.findbar.isVisible():
                self._find_timer.start()
        self.refresh_status()

    def refresh_status(self):
        if not self.has_doc:
            self.setWindowTitle(APP_NAME)
            self.s_page.clear()
            self.s_zoom.clear()
            return
        name = os.path.basename(self.engine.path) if self.engine.path else tr("untitled")
        self.setWindowTitle(f"{name}[*] — {APP_NAME}")
        self.setWindowModified(self.engine.dirty)
        self.s_page.setText(tr("page_of", self.view.current_page + 1, self.engine.page_count))
        zoom = f"{self.view.zoom * 100:.0f}%"
        self.s_zoom.setText(zoom)
        i = self.zoom_box.findText(zoom)
        self.zoom_box.setCurrentIndex(i)
        self.zoom_box.setPlaceholderText(zoom)

    def refresh_props(self):
        """Show the properties of the selected object, or of the active tool."""
        item = self.view.editor or self.view.selected_item
        kind = kind_of(item.obj) if item else self.view.tool
        style = {k: getattr(item.obj, k, None) for k in PROPS} if item else self.view.style_of.get(kind, {})
        for key, acts in self.prop_actions.items():
            for a in acts:
                a.setVisible(kind in PROPS[key])
        self._loading_props = True
        if kind == "text":
            self.p_family.setCurrentText(style["family"])
            self.p_size.setValue(style["size"])
            self.p_bold.setChecked(style["bold"])
            can = fonts.has_italic(style["family"])
            self.p_italic.setEnabled(can)
            self.p_italic.setChecked(can and style["italic"])
            self.p_italic.setToolTip(tr("italic" if can else "no_italic"))
            self.p_align.setIcon(icons.icon("align_" + style["align"]))
        if kind in PROPS["color"]:
            self.p_color.show_color(style["color"])
        if kind in PROPS["fill"]:
            self.p_fill.show_color(style["fill"])
        if kind in PROPS["width"]:
            self.p_width.setValue(style["width"])
        self._loading_props = False
        t = self.view.tool
        key = "shapes" if t in SHAPES else "markup" if t in MARKUPS else t
        self.hint.setText("" if item else tr("tip_" + key))

    def set_prop(self, key, value):
        if self._loading_props or not self.has_doc:
            return
        if self.view.editor:  # typing goes on in the new style
            self.view.editor.restyle(**{key: value})
            self.view.style_of["text"][key] = value
            self.view.setFocus()
            self.view.editor.setFocus(Qt.OtherFocusReason)
            self.refresh_props()
            return
        item = self.view.selected_item
        if item:
            if getattr(item.obj, key) != value:
                self.view.restyle(**{key: value})
        kind = kind_of(item.obj) if item else self.view.tool
        # A restyled signature or whiteout says nothing about the next pen stroke.
        if kind in self.view.style_of and not (item and kind in ("draw", "whiteout")):
            self.view.style_of[kind][key] = value
        self.refresh_props()

    # --- tools ----------------------------------------------------------------

    def set_tool(self, tool):
        self.act[tool].setChecked(True)
        for b, names in ((self.shape_button, SHAPES), (self.markup_button, MARKUPS)):
            b.setChecked(tool in names)
            if tool in names:
                b.last = tool
                b.setIcon(icons.icon(tool))
        self.view.set_tool(tool)
        self.refresh_props()

    def _zoom_picked(self, i):
        z = self.zoom_box.itemData(i)
        self.view.fit(z == "page") if isinstance(z, str) else self.view.set_zoom(z)

    def edit_note(self, page, note):
        dlg = NoteDialog(note.text, self)
        accepted = dlg.exec() == QDialog.Accepted
        if accepted:
            self.apply_note(page, note, dlg.text())
        self.set_tool("select")

    def apply_note(self, page, note, text):
        exists = self.engine.find(note.id)[1]
        if text and not exists:
            self.view.add(page, replace(note, text=text))
        elif text and text != note.text:
            self.engine.update_object(page, replace(note, text=text))
            self.refresh()
        elif not text and exists:
            self.engine.delete_object(page, note.id)
            self.refresh()

    def image_dialog(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("image"), self._dir(), image_filter())
        if path:
            self.insert_image(path)

    def insert_image(self, path):
        def go():
            self.view.finish_editing()
            self.view.place_image(*load_image(path))
        self.guard(go)

    def signature_dialog(self):
        dlg = SignatureDialog(self)
        if dlg.exec() == QDialog.Accepted:
            self.place_signature(dlg)

    def place_signature(self, dlg):
        self.view.finish_editing()
        if dlg.image:
            self.view.place_image(*dlg.image, max_part=0.3)
        else:
            self.view.place_strokes(dlg.pad.result(), dlg.pad.color, dlg.pad.width_)

    # --- history and pages ------------------------------------------------------

    def undo(self):
        self.view.finish_editing()
        self.guard(self.engine.undo)
        self.refresh()

    def redo(self):
        self.view.finish_editing()
        self.guard(self.engine.redo)
        self.refresh()

    def page_op(self, fn, *args):
        self.view.finish_editing()
        out = self.guard(fn, *args)
        self.refresh()
        return out

    def rotate_pages(self, degrees):
        pages = self.thumbs.selected_pages()
        self.page_op(self.engine.rotate_pages, pages, degrees)

    def delete_pages(self):
        self.page_op(self.engine.delete_pages, self.thumbs.selected_pages())
        self.thumbs.clearSelection()

    def insert_blank(self):
        at = self.thumbs.selected_pages()[-1] + 1
        self.page_op(self.engine.insert_blank, at)
        self.thumbs.select_pages([at])
        self.view.go_to_page(at)

    def merge_dialog(self):
        pats = " ".join("*" + e for e in (".pdf", *IMAGE_EXT))
        paths, _ = QFileDialog.getOpenFileNames(self, tr("merge"), self._dir(), f"{tr('filter_any')} ({pats})")
        if paths:
            self.merge(paths)

    def merge(self, paths):
        first = self.engine.page_count
        n = self.page_op(self.engine.merge, paths)
        if n:
            self.thumbs.select_pages(range(first, first + n))
            self.view.go_to_page(first)
            self.statusBar().showMessage(tr("merged", n), 9000)

    def extract_dialog(self):
        self.view.finish_editing()
        initial = ", ".join(str(p + 1) for p in self.thumbs.selected_pages())
        dlg = ExtractDialog(self.engine.page_count, initial, self)
        if dlg.exec() != QDialog.Accepted:
            return
        path = self._ask_save_path(self._suggest(tr("extracted_suffix")))
        if path:
            self.extract(dlg.pages, path)

    def extract(self, pages, path):
        if self.guard(lambda: self.engine.extract(pages, path) or True):
            self.statusBar().showMessage(tr("saved", path), 7000)

    # --- find -------------------------------------------------------------------

    def show_find(self):
        self.findbar.show()
        self.find_edit.setFocus()
        self.find_edit.selectAll()

    def hide_find(self):
        self._find_timer.stop()
        self.findbar.hide()
        self.view.hits = []
        self.view.show_hit(-1)
        self.view.setFocus()

    def run_find(self):
        """Search again; keep the position in the results when they are the same."""
        self._find_timer.stop()
        if not self.has_doc:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            hits = self.engine.search(self.find_edit.text())
        finally:
            QApplication.restoreOverrideCursor()
        if hits != self.view.hits:
            self.view.hits = hits
            here = self.view.current_page
            self.view.show_hit(next((n for n, h in enumerate(hits) if h[0] >= here), 0) if hits else -1)
        self._refresh_find_count()

    def find_step(self, step):
        if self._find_timer.isActive():
            self.run_find()
        elif self.view.hits:
            self.view.show_hit((self.view.hit_index + step) % len(self.view.hits))
        self._refresh_find_count()

    def _refresh_find_count(self):
        n = len(self.view.hits)
        self.find_count.setText(f"{self.view.hit_index + 1} / {n}" if n else
                                tr("find_none") if self.find_edit.text().strip() else "")

    # --- files --------------------------------------------------------------------

    def _dir(self):
        return self.settings.value("dir", "") or ""

    def _remember(self, path):
        self.settings.setValue("dir", os.path.dirname(os.path.abspath(path)))

    def guard(self, fn, *args):
        """Run something that can fail for reasons the user should hear about."""
        try:
            return fn(*args)
        except PdfError as exc:
            self.show_error(tr(exc.key), exc.detail)

    def show_error(self, text, detail=""):
        box = QMessageBox(QMessageBox.Warning, APP_NAME, text, parent=self)
        box.setInformativeText(detail[:400])
        box.addButton(tr("ok"), QMessageBox.AcceptRole)
        box.exec()

    def open_dialog(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("open"), self._dir(), f"{tr('filter_pdf')} (*.pdf)")
        if path and self.confirm_discard():
            self.open_path(path)

    def open_path(self, path):
        """Open a PDF (asking for a password if needed). True on success."""
        password = None
        while True:
            try:
                self.engine.open(path, password)
                break
            except PasswordNeeded as exc:
                password, ok = QInputDialog.getText(self, tr("password_title"), tr(exc.key), QLineEdit.Password)
                if not ok:
                    return False
            except PdfError as exc:
                self.show_error(tr(exc.key), exc.detail)
                return False
        self._remember(path)
        self._untouched = self.engine.path
        self._show_new_document()
        return True

    def new_blank(self):
        if self.confirm_discard():
            self.engine.new_blank()
            self._untouched = None
            self._show_new_document()

    def images_dialog(self):
        paths, _ = QFileDialog.getOpenFileNames(self, tr("from_images"), self._dir(), image_filter())
        if paths and self.confirm_discard():
            self.open_images(paths)

    def open_images(self, paths):
        if self.guard(lambda: self.engine.new_from_images(paths) or True):
            self._remember(paths[0])
            self._untouched = None
            self._show_new_document()

    def _show_new_document(self):
        self.view.reset()
        self.thumbs.current = 0
        self.find_edit.clear()
        self.hide_find()
        self.refresh()
        self.set_tool("select")
        QApplication.processEvents()  # let the page area take its size before fitting
        self.view.fit()
        if self.view.zoom > 1.25:
            self.view.set_zoom(1.25)
        self.view.go_to_page(0)
        self.thumbs.clearSelection()

    def _suggest(self, suffix=None):
        base = self.engine.path or os.path.join(self._dir(), tr("untitled") + ".pdf")
        stem, _ = os.path.splitext(base)
        return f"{stem} ({suffix}).pdf" if suffix else f"{stem}.pdf"

    def _ask_save_path(self, suggestion):
        path, _ = QFileDialog.getSaveFileName(self, tr("save_as"), suggestion, f"{tr('filter_pdf')} (*.pdf)")
        if path and not path.lower().endswith(".pdf"):
            path += ".pdf"
        return path

    def save(self):
        """True if the document was saved."""
        self.view.finish_editing()
        if not self.engine.path:
            return self.save_as()
        if self._untouched:
            choice = self.ask_first_save()
            if choice == "copy":
                return self.save_as()
            if choice != "overwrite":
                return False
        return self.save_to(self.engine.path)

    def ask_first_save(self):
        """'copy' (default), 'overwrite' or None: the original is only replaced on purpose."""
        box = QMessageBox(QMessageBox.Question, APP_NAME, tr("first_save"), parent=self)
        box.setInformativeText(tr("first_save_info", os.path.basename(self.engine.path)))
        copy = box.addButton(tr("save_copy"), QMessageBox.AcceptRole)
        over = box.addButton(tr("overwrite"), QMessageBox.DestructiveRole)
        cancel = box.addButton(tr("cancel"), QMessageBox.RejectRole)
        box.setDefaultButton(copy)
        box.setEscapeButton(cancel)
        box.exec()
        return {copy: "copy", over: "overwrite"}.get(box.clickedButton())

    def save_as(self):
        self.view.finish_editing()
        path = self._ask_save_path(self._suggest(tr("edited_suffix") if self._untouched else None))
        return bool(path) and self.save_to(path)

    def save_to(self, path):
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.engine.save(path)
            error = None
        except PdfError as exc:
            error = exc
        finally:
            QApplication.restoreOverrideCursor()
        if error:
            self.show_error(tr(error.key), error.detail)
            return False
        self._untouched = None
        self._remember(path)
        self.refresh_status()
        self.statusBar().showMessage(tr("saved", path), 7000)
        return True

    def confirm_discard(self):
        """True when it is fine to leave the current document."""
        self.view.finish_editing()
        if not self.engine.dirty:
            return True
        choice = self.ask_unsaved()
        return self.save() if choice == "save" else choice == "discard"

    def ask_unsaved(self):
        name = os.path.basename(self.engine.path) if self.engine.path else tr("untitled")
        box = QMessageBox(QMessageBox.Question, tr("unsaved_title"), tr("unsaved", name), parent=self)
        save = box.addButton(tr("save"), QMessageBox.AcceptRole)
        drop = box.addButton(tr("dont_save"), QMessageBox.DestructiveRole)
        cancel = box.addButton(tr("cancel"), QMessageBox.RejectRole)
        box.setDefaultButton(save)
        box.setEscapeButton(cancel)
        box.exec()
        return {save: "save", drop: "discard"}.get(box.clickedButton())

    def closeEvent(self, e):
        e.accept() if self.confirm_discard() else e.ignore()

    # --- dropped files ----------------------------------------------------------------

    @staticmethod
    def _dropped(e):
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        return [p for p in paths if p.lower().endswith((".pdf", *IMAGE_EXT))]

    def dragEnterEvent(self, e):
        if self._dropped(e):
            e.acceptProposedAction()

    def dropEvent(self, e):
        paths = self._dropped(e)
        e.acceptProposedAction()
        # After the drop has finished: dialogs must not block the program it came from.
        QTimer.singleShot(0, lambda: self.take_files(paths))

    def take_files(self, paths):
        """A PDF opens; images go onto the page, or become a new PDF if nothing is open."""
        pdf = next((p for p in paths if p.lower().endswith(".pdf")), None)
        if pdf:
            if self.confirm_discard():
                self.open_path(pdf)
        elif self.has_doc:
            for p in paths:
                self.insert_image(p)
        else:
            self.open_images(paths)
