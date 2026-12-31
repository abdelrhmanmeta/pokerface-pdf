"""The macOS branches, run on any system with a pretend font folder and home folder."""
import os
import shutil
import sys

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QAction, QFileOpenEvent, QFont, QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog

from pokerface import fonts
from pokerface.engine import Engine
from pokerface.objects import TextObj
from pokerface.ui.app import prepare_mac
from pokerface.ui.main_window import MainWindow
from sample import make_pdf
from test_gui import app, no_hidden_errors, settle, win  # noqa: F401 (fixtures)

REAL = {bold: fonts.font_key("Arial", bold) for bold in (False, True)}


@pytest.fixture
def mac(tmp_path, monkeypatch):
    """Pretend to be macOS with two font folders holding copies of a real Arial."""
    system, extra = tmp_path / "Supplemental", tmp_path / "Library Fonts"
    system.mkdir()
    extra.mkdir()
    for name, bold in (("Arial.ttf", False), ("Arial Bold.ttf", True), ("Times New Roman.ttf", False)):
        shutil.copy(REAL[bold], system / name)
    shutil.copy(REAL[False], extra / "Tahoma.ttf")
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(fonts, "MAC_FONT_DIRS", (str(system), str(extra)))
    fonts.layout.cache_clear()
    yield system, extra
    fonts.layout.cache_clear()  # its paths belong to this test only


def test_mac_fonts_are_found_in_every_folder(mac):
    system, extra = mac
    assert fonts.font_key("Arial") == str(system / "Arial.ttf")
    assert fonts.font_key("Arial", bold=True) == str(system / "Arial Bold.ttf")
    assert fonts.font_key("Tahoma") == str(extra / "Tahoma.ttf")
    assert fonts.families() == ["Arial", "Times New Roman", "Tahoma", "Segoe UI", "Calibri"]  # no Courier New


def test_mac_substitutes_and_missing_styles(mac):
    system, _ = mac
    for family, real in fonts.MAC_SUBSTITUTES.items():
        assert fonts.font_key(family, bold=True) == fonts.font_key(real, bold=True) != fonts.BUILTIN
    assert fonts.font_key("Times New Roman", bold=True, italic=True) == str(system / "Times New Roman.ttf")
    assert not fonts.has_italic("Arial")
    (system / "Arial Italic.ttf").write_bytes(b"")
    assert fonts.has_italic("Arial") and not fonts.has_italic("Tahoma")


def test_mac_without_fonts_uses_the_builtin_one(mac, monkeypatch):
    monkeypatch.setattr(fonts, "MAC_FONT_DIRS", ("/nowhere",))
    assert fonts.font_key("Arial") == fonts.BUILTIN
    assert fonts.families() == ["Arial"]
    assert TextObj(0, 0, "plain").layout().runs[0].font == fonts.BUILTIN


def test_mac_table_offers_the_same_names_as_windows():
    assert list(fonts._MAC_FILES) == list(fonts._FILES)
    names = [n for files in fonts._MAC_FILES.values() for n in files if n] + list(fonts._MAC_FALLBACK)
    assert all(n.endswith(".ttf") for n in names)


def test_mac_text_is_saved_and_found_again(mac, tmp_path):
    e = Engine()
    e.open(make_pdf(tmp_path / "in.pdf", 1))
    e.add_object(0, TextObj(60, 700, "Mac اختبار", "Segoe UI"))
    e.save(tmp_path / "out.pdf")
    e.open(tmp_path / "out.pdf")
    assert e.search("Mac") and e.search("اختبار")


@pytest.mark.skipif(os.name != "nt", reason="Windows font table")
def test_windows_fonts_are_unchanged(monkeypatch):
    assert fonts._platform() == ((fonts.FONT_DIR,), fonts._FILES, fonts._FALLBACK)
    assert fonts.font_key("Arial") == os.path.join(os.environ["WINDIR"], "Fonts", "arial.ttf")


def test_mac_settings_folder(app, mac, tmp_path, monkeypatch):  # noqa: F811
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(tmp_path))
    try:
        prepare_mac()
        w = MainWindow()
        w.settings.setValue("language", "en")
        w.settings.sync()
        assert (tmp_path / "Library/Application Support/PokerfacePDF/PokerfacePDF.ini").is_file()
        assert w.windowIcon().cacheKey() == app.windowIcon().cacheKey()  # none of its own
        w.deleteLater()
        settle()
    finally:
        QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, str(tmp_path / "settings"))
        for family in fonts.MAC_SUBSTITUTES:
            QFont.removeSubstitutions(family)


def test_menu_roles_and_shortcuts(win):  # noqa: F811
    roles = {k: a.menuRole() for k, a in win.act.items() if a.menuRole() != QAction.NoRole}
    assert roles == {"about": QAction.AboutRole, "quit": QAction.QuitRole}
    expected = {"open": "Ctrl+O", "new_blank": "Ctrl+N", "save": "Ctrl+S", "save_as": "Ctrl+Shift+S", "quit": "Ctrl+Q",
                "undo": "Ctrl+Z", "zoom_in": "Ctrl++|Ctrl+=", "zoom_out": "Ctrl+-", "find": "Ctrl+F", "about": "F1",
                "fit_width": "Ctrl+0", "fit_page": "Ctrl+9", "from_images": "", "select": ""}
    if os.name == "nt":
        expected["redo"] = "Ctrl+Y|Ctrl+Shift+Z"
    for key, keys in expected.items():
        assert "|".join(s.toString() for s in win.act[key].shortcuts()) == keys, key
    assert QKeySequence("Ctrl+Shift+Z") in win.act["redo"].shortcuts()


def test_mac_delete_key_in_the_page_list(win, tmp_path, monkeypatch):  # noqa: F811
    win.open_path(make_pdf(tmp_path / "x.pdf"))
    win.thumbs.select_pages([1])
    monkeypatch.setattr(sys, "platform", "win32")
    QTest.keyClick(win.thumbs, Qt.Key_Backspace)
    assert win.engine.page_count == 4
    monkeypatch.setattr(sys, "platform", "darwin")
    QTest.keyClick(win.thumbs, Qt.Key_Backspace)
    assert win.engine.page_count == 3


def test_file_opened_from_finder(app, win, tmp_path, monkeypatch):  # noqa: F811
    """The event may come before the window exists, or while a dialog is open."""
    monkeypatch.setattr(app, "window", None)
    QApplication.sendEvent(app, QFileOpenEvent(make_pdf(tmp_path / "first.pdf", 2)))
    QApplication.sendEvent(app, QFileOpenEvent(str(tmp_path / "ignored.txt")))
    settle()
    assert not win.has_doc
    app.window = win
    QTest.qWait(400)
    assert win.engine.page_count == 2

    dlg = QDialog(win)
    dlg.setModal(True)
    dlg.show()
    QApplication.sendEvent(app, QFileOpenEvent(make_pdf(tmp_path / "second.pdf", 3)))
    QTest.qWait(400)
    assert win.engine.page_count == 2
    dlg.close()
    QTest.qWait(400)
    assert win.engine.page_count == 3
