"""The application object, and what macOS needs before it starts."""
import os

from PySide6.QtCore import QEvent, QSettings, Qt, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from .. import fonts
from ..engine import IMAGE_EXT


def prepare_mac():
    """Settings in ~/Library/Application Support/PokerfacePDF; typing shows the font that is saved."""
    QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, os.path.expanduser("~/Library/Application Support"))
    for family, real in fonts.MAC_SUBSTITUTES.items():
        QFont.insertSubstitution(family, real)


class App(QApplication):
    """Opens files macOS hands over (double-click, "Open With", dropped on the Dock icon).

    They arrive as events, also before the window exists, instead of on the command line."""

    def __init__(self, argv):
        super().__init__(argv)
        self.window = None
        self._waiting = []
        self._timer = QTimer(self, singleShot=True, timeout=self._open_waiting)

    def event(self, e):
        if e.type() == QEvent.FileOpen:
            if e.file().lower().endswith((".pdf", *IMAGE_EXT)):
                self._waiting.append(e.file())
                self._timer.start(0)
            return True
        return super().event(e)

    def _open_waiting(self):
        if self.window is None or self.activeModalWidget():  # never swap the document under a dialog
            self._timer.start(300)
            return
        paths, self._waiting = self._waiting, []
        self.window.setWindowState(self.window.windowState() & ~Qt.WindowMinimized)
        self.window.raise_()
        self.window.activateWindow()
        self.window.take_files(paths)
