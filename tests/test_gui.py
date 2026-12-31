"""Drives the real window with mouse and keyboard events, without a display.

Set POKERFACE_SHOTS to a folder to keep screenshots.
"""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf
import pytest
from PySide6.QtCore import QEvent, QMimeData, QPoint, QPointF, QSettings, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QFontDatabase, QMouseEvent, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from pokerface import fonts, i18n
from pokerface.objects import ImageObj, MarkupObj, NoteObj, PathObj, ShapeObj, TextObj, WhiteoutObj
from pokerface.ui import main_window, thumbs
from pokerface.ui.app import App
from pokerface.ui.dialogs import AboutDialog, ExtractDialog, NoteDialog, SignatureDialog
from pokerface.ui.main_window import MainWindow, apply_theme
from sample import make_pdf, png


@pytest.fixture(scope="session")
def app():
    a = QApplication.instance() or App([])
    apply_theme(a)
    if a.platformName() == "offscreen":  # that platform does not look for system fonts
        ids = [QFontDatabase.addApplicationFont(fonts.font_key(family, bold))
               for family in ("Segoe UI", "Arial") for bold in (False, True)]
        font = a.font()
        font.setFamily(QFontDatabase.applicationFontFamilies(ids[0])[0])
        font.setPointSizeF(9)
        a.setFont(font)
    return a


@pytest.fixture(autouse=True)
def no_hidden_errors(capfd):
    """Qt prints exceptions raised inside event handlers instead of passing them on."""
    yield
    err = capfd.readouterr().err
    assert "Traceback" not in err and "Error calling Python" not in err, err


@pytest.fixture
def win(app, tmp_path, monkeypatch):
    QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, str(tmp_path / "settings"))
    monkeypatch.setattr(MainWindow, "show_error", lambda self, text, detail="": pytest.fail(f"{text} {detail}"))
    w = MainWindow()
    w.show()
    settle()
    yield w
    w.engine._saved = w.engine._id  # nothing to ask on closing
    w.close()
    i18n.set_language("en")
    w.retranslate()
    w.deleteLater()
    settle()


@pytest.fixture
def doc(win, tmp_path):
    assert win.open_path(make_pdf(tmp_path / "sample.pdf"))
    settle()
    return win


def settle():
    for _ in range(4):
        QTest.qWait(15)


def at(w, x, y, page=0):
    return w.view.mapFromScene(w.view.pages[page].mapToScene(x, y))


def click(w, x, y, page=0):
    QTest.mouseClick(w.view.viewport(), Qt.LeftButton, Qt.NoModifier, at(w, x, y, page))
    QTest.qWait(5)


def double(w, x, y, page=0):
    p = at(w, x, y, page)
    QTest.mouseClick(w.view.viewport(), Qt.LeftButton, Qt.NoModifier, p)
    QTest.mouseDClick(w.view.viewport(), Qt.LeftButton, Qt.NoModifier, p)
    QTest.qWait(5)


def drag(w, a, b, page=0, mod=Qt.NoModifier):
    vp = w.view.viewport()
    p, q = at(w, *a, page), at(w, *b, page)
    QTest.mousePress(vp, Qt.LeftButton, mod, p)
    for k in range(1, 6):
        QTest.mouseMove(vp, p + (q - p) * k / 5)
        QTest.qWait(2)
    QTest.mouseRelease(vp, Qt.LeftButton, mod, q)
    QTest.qWait(5)


def typed(w, text):
    ed = w.view.editor
    assert ed, "no inline editor is open"
    cur = ed.textCursor()
    cur.select(cur.SelectionType.Document)
    cur.insertText(text)
    QTest.qWait(5)


def objs(w, page=0):
    return w.engine.objects[page]


def shot(w, name):
    folder = os.environ.get("POKERFACE_SHOTS")
    if folder:
        settle()
        w.grab().save(os.path.join(folder, name + ".png"))


def test_welcome(win):
    assert win.stack.currentIndex() == 0 and not win.act["save"].isEnabled()
    shot(win, "welcome")
    win.toggle_language()
    shot(win, "welcome_ar")


def test_every_tool_with_the_mouse(doc, tmp_path):
    w = doc
    # Text: English, then Arabic, which grows to the left of the click
    w.act["text"].trigger()
    click(w, 330, 60)
    QTest.keyClicks(w.view.viewport(), "Typed text")
    assert w.view.editor.toPlainText() == "Typed text"
    click(w, 500, 300)
    assert w.view.editor is None and w.view.tool == "select"
    assert objs(w)[-1].text == "Typed text" and w.view.selected_id == objs(w)[-1].id
    w.act["text"].trigger()
    click(w, 540, 90)
    typed(w, "مرحبا بكم في البرنامج")
    shot(w, "typing")
    QTest.keyClick(w.view.viewport(), Qt.Key_Return, Qt.ControlModifier)
    ar = objs(w)[-1]
    assert ar.text.startswith("مرحبا") and abs(ar.bounds()[2] - 540) < 2

    # Edit Text: double-click an existing line
    w.act["edit_text"].trigger()
    p = QPointF(at(w, 120, 142))
    QApplication.sendEvent(w.view.viewport(), QMouseEvent(
        QEvent.MouseMove, p, w.view.viewport().mapToGlobal(p), Qt.NoButton, Qt.NoButton, Qt.NoModifier))
    assert w.view.hover
    double(w, 120, 142)
    assert w.view.editor.toPlainText().startswith("Line 2 on page 1")
    typed(w, "This line was changed")
    click(w, 560, 800)
    assert objs(w)[-1].text == "This line was changed"
    assert "Line 2 on page 1" not in w.engine.doc[0].get_text()
    # opening a line and leaving it alone changes nothing
    n = len(w.engine._undo)
    double(w, 120, 168)
    assert w.view.editor
    click(w, 560, 800)
    assert len(w.engine._undo) == n

    # Shapes
    for k, s in enumerate(("rect", "ellipse", "line", "arrow")):
        w.act[s].trigger()
        drag(w, (60 + k * 120, 560), (150 + k * 120, 620))
        assert isinstance(objs(w)[-1], ShapeObj) and objs(w)[-1].shape == s
        assert w.view.tool == "select"
    w.act["rect"].trigger()
    drag(w, (60, 640), (100, 660), mod=Qt.ShiftModifier)

    # Pen
    w.act["draw"].trigger()
    drag(w, (200, 650), (300, 690))
    assert isinstance(objs(w)[-1], PathObj) and len(objs(w)[-1].strokes[0]) > 3 and w.view.tool == "draw"

    # Markup snaps to words; the tool stays active
    for k, s in enumerate(("highlight", "underline", "strikeout")):
        w.act[s].trigger()
        y = 178 + k * 26
        drag(w, (150, y), (230, y + 1))
        o = objs(w)[-1]
        assert isinstance(o, MarkupObj) and o.style == s and len(o.rects) == 1 and w.view.tool == s

    # Whiteout
    w.act["whiteout"].trigger()
    drag(w, (65, 445), (180, 480))
    assert isinstance(objs(w)[-1], WhiteoutObj)

    # Image and signature
    (tmp_path / "pic.png").write_bytes(png())
    w.insert_image(str(tmp_path / "pic.png"))
    assert isinstance(objs(w, w.view.selected_page)[-1], ImageObj)
    dlg = SignatureDialog(w)
    dlg.show()
    assert not dlg.ok.isEnabled()
    QTest.mousePress(dlg.pad, Qt.LeftButton, Qt.NoModifier, QPoint(60, 120))
    for k in range(20):
        QTest.mouseMove(dlg.pad, QPoint(60 + k * 15, 120 - (k % 4) * 20))
    shot(dlg, "signature")
    # QTest moves carry no pressed button, so add the points directly as well
    dlg.pad.strokes = [[(60 + k * 15, 120 - (k % 4) * 20) for k in range(20)]]
    dlg.pad.on_change()
    assert dlg.ok.isEnabled()
    dlg.accept()
    w.place_signature(dlg)
    sig = w.view.selected_item.obj
    assert isinstance(sig, PathObj) and sig.bounds()[2] - sig.bounds()[0] <= 185

    # Note
    w.apply_note(0, NoteObj(555, 60, ""), "a note")
    assert isinstance(w.view.selected_item.obj, NoteObj)
    w.view.select(ar.id)
    w.view.go_to_page(0)
    shot(w, "tools")

    # Save As, and compare what was on screen with what is in the file
    out = str(tmp_path / "out.pdf")
    assert w.save_to(out) and not w.engine.dirty
    with pymupdf.open(out) as d:
        text = d[0].get_text()
        assert "Typed text" in text and "This line was changed" in text and "Secret" not in text
        assert {a.type[1] for a in d[0].annots()} == {"Highlight", "Underline", "StrikeOut", "Text"}
        if os.environ.get("POKERFACE_SHOTS"):
            d[0].get_pixmap(dpi=100).save(os.path.join(os.environ["POKERFACE_SHOTS"], "saved_page.png"))

    # Every step can be undone and redone
    steps = len(w.engine._undo)
    for _ in range(steps):
        w.act["undo"].trigger()
    assert not any(w.engine.objects) and "Line 2 on page 1" in w.engine.doc[0].get_text()
    for _ in range(steps):
        w.act["redo"].trigger()
    assert not w.engine.dirty


def test_changing_style_while_typing(doc):
    w = doc
    w.act["text"].trigger()
    click(w, 100, 650)
    w.p_size.setFocus(Qt.MouseFocusReason)  # as when clicking into the size box
    assert w.view.editor, "typing goes on"
    w.p_size.setValue(30)
    w.p_bold.click()
    w.p_color._pick("#1a4fa3")
    QTest.keyClicks(w.view.viewport(), "Styled")
    click(w, 500, 400)
    o = objs(w)[-1]
    assert (o.text, o.size, o.bold, o.color) == ("Styled", 30, True, "#1a4fa3")

    double(w, 120, 116)  # existing line: restyle only, same words
    assert w.p_size.value() == 11 and w.p_family.currentText() == "Times New Roman"
    w.p_size.setValue(13)
    click(w, 500, 400)
    o = objs(w)[-1]
    assert o.text.startswith("Line 0") and o.size == 13
    assert "Line 0" not in w.engine.doc[0].get_text()
    n = len(w.engine._undo)
    double(w, *[v + 6 for v in o.bounds()[:2]])
    w.p_bold.click()
    QTest.keyClick(w.view.viewport(), Qt.Key_Escape)
    assert not objs(w)[-1].bold and len(w.engine._undo) == n


def test_note_tool_opens_dialog(doc, monkeypatch):
    monkeypatch.setattr(NoteDialog, "exec", lambda self: (self.edit.setPlainText("hello"), 1)[1])
    doc.act["note"].trigger()
    click(doc, 300, 600)
    settle()
    assert objs(doc)[0].text == "hello" and doc.view.tool == "select"


def test_move_resize_restyle_delete(doc):
    w = doc
    w.engine.add_object(0, ShapeObj("rect", (100, 600), (200, 650), fill="#ffffff"))
    w.engine.add_object(0, TextObj(300, 600, "Resize me", size=20))
    w.refresh()
    w.view.go_to_page(0)
    click(w, 150, 625)
    rect = w.view.selected_item.obj
    drag(w, (150, 625), (170, 645))
    assert objs(w)[0].p1 == pytest.approx((120, 620), abs=1.5)
    x0, y0, x1, y1 = objs(w)[0].bounds()
    drag(w, (x1, y1), (x1 + 40, y1 + 30))
    assert objs(w)[0].bounds() == pytest.approx((x0, y0, x1 + 40, y1 + 30), abs=2)
    w.set_prop("color", "#0000ff")
    w.set_prop("fill", "")
    w.p_width.setValue(5)
    assert (objs(w)[0].color, objs(w)[0].fill, objs(w)[0].width) == ("#0000ff", "", 5)
    assert objs(w)[0].id == rect.id

    click(w, 330, 612)
    text = w.view.selected_item.obj
    x0, y0, x1, y1 = text.bounds()
    drag(w, (x1, y1), (x1 + (x1 - x0), y1 + (y1 - y0)))
    assert objs(w)[1].size == pytest.approx(40, abs=1) and objs(w)[1].bounds()[:2] == pytest.approx((x0, y0), abs=.5)
    x1, mid = objs(w)[1].bounds()[2], sum(objs(w)[1].bounds()[1::2]) / 2
    drag(w, (x1, mid), (x1 - 70, mid))
    assert objs(w)[1].wrap and len({r.y for r in objs(w)[1].layout().runs}) == 2
    w.p_family.setCurrentText("Tahoma")
    w.p_family.activated.emit(0)
    w.p_size.setValue(18)
    w.p_bold.click()
    assert (objs(w)[1].family, objs(w)[1].size, objs(w)[1].bold) == ("Tahoma", 18, True)
    assert not w.p_italic.isEnabled()

    QTest.keyClick(w.view, Qt.Key_Right)
    QTest.keyClick(w.view, Qt.Key_D, Qt.ControlModifier)
    assert len(objs(w)) == 3
    QTest.keyClick(w.view, Qt.Key_Delete)
    assert len(objs(w)) == 2
    double(w, *[v + 8 for v in objs(w)[1].bounds()[:2]])
    typed(w, "edited again")
    w.act["undo"].trigger()  # finishes typing first, then undoes it
    assert objs(w)[1].text == "Resize me"


def test_drag_object_to_next_page(doc):
    w = doc
    obj = w.engine.add_object(0, ShapeObj("rect", (100, 780), (160, 820), fill="#ff0000"))
    w.refresh()
    w.view.set_zoom(0.6)
    w.view.centerOn(w.view.pages[0].mapToScene(130, 842))
    settle()
    drag(w, (130, 800), (130, 960))
    page, moved = w.engine.find(obj.id)
    assert page == 1 and moved.p1[1] == pytest.approx(780 + 160 - 842 - 16, abs=2)


def test_pages_panel(doc, tmp_path):
    w = doc
    first = lambda: [p.get_text().split("\n")[0][-1:] for p in w.engine.doc]
    w.engine.add_object(0, TextObj(60, 700, "on one"))
    w.refresh()
    w.thumbs.move_pages([0], 3)
    assert first() == ["2", "3", "1", "4"] and w.engine.objects[2]
    w.thumbs.move_pages([1, 3], 0)
    assert first() == ["3", "4", "2", "1"] and w.thumbs.selected_pages() == [0, 1]
    w.act["rotate_right"].trigger()
    assert [w.engine.page_size(i)[0] for i in range(4)] == [842, 842, 595, 595]
    w.act["rotate_left"].trigger()
    w.thumbs.select_pages([1])
    w.act["insert_blank"].trigger()
    assert first() == ["3", "4", "", "2", "1"]
    w.act["delete_pages"].trigger()
    assert first() == ["3", "4", "2", "1"]
    w.merge([make_pdf(tmp_path / "more.pdf", 2)])
    assert first() == ["3", "4", "2", "1", "1", "2"] and w.thumbs.count() == 6
    settle()
    shot(w, "pages")
    dlg = ExtractDialog(6, "2, 4-5", w)
    dlg.accept()
    w.extract(dlg.pages, str(tmp_path / "part.pdf"))
    assert len(pymupdf.open(tmp_path / "part.pdf")) == 3
    bad = ExtractDialog(6, "9", w)
    bad.accept()
    assert bad.error.text() and not bad.result()


def test_dragging_thumbnails(doc, monkeypatch):
    """The drag loop itself belongs to Windows; everything around it runs here."""
    w = doc
    started = []
    monkeypatch.setattr(thumbs.QDrag, "exec", lambda self, *a: started.append(self.mimeData().formats()))
    w.thumbs.select_pages([0])
    w.thumbs.startDrag(Qt.MoveAction)
    assert started and w.thumbs.count() == 4

    class Drop:
        def __init__(self, y):
            self.y = y

        def source(self):
            return w.thumbs

        def position(self):
            return QPointF(60, self.y)

        def accept(self):
            pass
    r = w.thumbs.visualItemRect(w.thumbs.item(1))
    w.thumbs.dropEvent(Drop(r.bottom() - 10))  # below the middle of page 2
    settle()
    assert [p.get_text()[12] for p in w.engine.doc] == ["2", "1", "3", "4"]
    assert w.thumbs.selected_pages() == [1]


def test_find(doc):
    w = doc
    w.act["find"].trigger()
    w.find_edit.setText("quick")
    w.run_find()
    assert len(w.view.hits) == 80 and w.find_count.text() == "1 / 80"
    w.find_step(-1)
    settle()
    assert w.find_count.text() == "80 / 80" and w.view.current_page >= 2
    shot(w, "find")
    w.hide_find()
    assert not w.view.hits


def test_zoom_scroll_and_lazy_rendering(win, tmp_path):
    w = win
    w.open_path(make_pdf(tmp_path / "big.pdf", 300))
    settle()
    assert len(w.view._cache) < 5
    z = w.view.zoom
    vp = w.view.viewport()
    e = QWheelEvent(QPointF(200, 200), vp.mapToGlobal(QPointF(200, 200)), QPoint(), QPoint(0, 120), Qt.NoButton,
                    Qt.ControlModifier, Qt.NoScrollPhase, False)
    QApplication.sendEvent(vp, e)
    assert w.view.zoom > z
    w.view.go_to_page(250)
    settle()
    assert w.view.current_page == 250 and 250 in w.view._cache and len(w.view._cache) < 12
    w.view.set_zoom(8)
    settle()
    w.view.fit(True)
    assert w.view.zoom < 1.2


def test_arabic_interface(doc):
    w = doc
    w.engine.add_object(0, TextObj(330, 60, "عنوان عربي", size=20, color="#0e7a5f"))
    w.refresh()
    w.act["language"].trigger()
    assert i18n.language() == "ar" and QApplication.layoutDirection() == Qt.RightToLeft
    assert w.act["open"].text() == "فتح"
    settle()
    shot(w, "arabic")
    w.act["text"].trigger()
    click(w, 400, 700)
    typed(w, "نص")
    click(w, 100, 400)
    assert objs(w)[-1].text == "نص"
    w.act["language"].trigger()
    assert w.act["open"].text() == "Open" and QApplication.layoutDirection() == Qt.LeftToRight


def test_first_save_asks_and_unsaved_prompt(doc, tmp_path, monkeypatch):
    w = doc
    original = (tmp_path / "sample.pdf").read_bytes()
    w.engine.add_object(0, TextObj(60, 700, "new"))
    w.refresh()
    asked = []
    monkeypatch.setattr(w, "ask_first_save", lambda: asked.append(1) or "copy")
    monkeypatch.setattr(w, "_ask_save_path", lambda s: asked.append(s) or str(tmp_path / "copy.pdf"))
    w.act["save"].trigger()
    assert asked[0] == 1 and asked[1].endswith("sample (edited).pdf")
    assert (tmp_path / "sample.pdf").read_bytes() == original and (tmp_path / "copy.pdf").exists()
    w.act["save"].trigger()  # now it knows where to save
    assert len(asked) == 2

    w.engine.add_object(0, TextObj(60, 720, "more"))
    w.refresh()
    assert w.isWindowModified()
    for answer, leaves in ((None, False), ("discard", True), ("save", True)):
        monkeypatch.setattr(w, "ask_unsaved", lambda answer=answer: answer)
        assert w.confirm_discard() is leaves
    assert not w.engine.dirty

    w.open_path(str(tmp_path / "sample.pdf"))
    w.engine.add_object(0, TextObj(60, 700, "over"))
    monkeypatch.setattr(w, "ask_first_save", lambda: "overwrite")
    assert w.save()
    assert "over" in pymupdf.open(tmp_path / "sample.pdf")[0].get_text()


def test_file_dropped_on_the_window(win, tmp_path):
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(make_pdf(tmp_path / "drop.pdf"))])
    args = (Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
    enter = QDragEnterEvent(QPoint(300, 300), *args)
    QApplication.sendEvent(win, enter)
    assert enter.isAccepted()
    QApplication.sendEvent(win, QDropEvent(QPointF(300, 300), *args))
    settle()
    assert win.engine.page_count == 4 and win.stack.currentIndex() == 1


def test_dropped_files(win, tmp_path):
    (tmp_path / "a.png").write_bytes(png())
    win.take_files([str(tmp_path / "a.png")])
    assert win.engine.page_count == 1 and win.engine.dirty
    win.engine._saved = win.engine._id
    win.take_files([make_pdf(tmp_path / "x.pdf")])
    assert win.engine.page_count == 4
    win.take_files([str(tmp_path / "a.png")])
    assert isinstance(objs(win)[0], ImageObj)


def test_about(win):
    dlg = AboutDialog(win)
    dlg.show()
    text = " ".join(x.text() for x in dlg.findChildren(main_window.QLabel))
    assert "Pokerface PDF" in text and "1.0.0" in text and "Developed by Abdelrhman Samy" in text and "AGPL-3.0" in text
    shot(dlg, "about")
