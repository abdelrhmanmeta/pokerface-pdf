import io
import json
import os
import sys
from dataclasses import replace

import pymupdf
import pytest
from PIL import Image

from pokerface import fonts
from pokerface.engine import (Engine, PasswordNeeded, PdfError, clear_background, load_image,
                              parse_ranges)
from pokerface.objects import (ImageObj, MarkupObj, NoteObj, PathObj, ShapeObj, TextObj,
                               WhiteoutObj, from_dict, hit, to_dict)
from sample import make_pdf, png


@pytest.fixture
def pdf(tmp_path):
    return make_pdf(tmp_path / "sample.pdf")


@pytest.fixture
def eng(pdf):
    e = Engine()
    e.open(pdf)
    return e


def titles(source):
    if isinstance(source, Engine):
        return [p.get_text().split("\n")[0] for p in source.doc]
    with pymupdf.open(source) as d:
        return [p.get_text().split("\n")[0] for p in d]


def pixel(page, x, y):
    return page.get_pixmap(clip=pymupdf.Rect(x, y, x + 1, y + 1)).pixel(0, 0)


def reopen(e, tmp_path):
    out = str(tmp_path / "out.pdf")
    e.save(out)
    r = Engine()
    r.open(out)
    return r


# --- adding ---------------------------------------------------------------

@pytest.mark.parametrize("family", fonts.families())
def test_text_every_family(eng, tmp_path, family):
    for k, (b, i) in enumerate([(0, 0), (1, 0), (0, 1), (1, 1)]):
        eng.add_object(0, TextObj(60, 560 + 30 * k, f"Added {k} style", family, 14, "#ff0000", bool(b), bool(i)))
    r = reopen(eng, tmp_path)
    for k in range(4):
        assert f"Added {k} style" in r.doc[0].get_text()


@pytest.mark.parametrize("text", ["مرحبا بالعالم، السلام عليكم", "الاسم: Ahmed 123", "لا إله إلا الله"])
def test_arabic_text_is_shaped_and_readable(eng, tmp_path, text):
    eng.add_object(0, TextObj(60, 600, text))
    assert any("\ufe70" <= c <= "\ufeff" or c == "\ufdf2" for c in eng.objects[0][0].layout().runs[0].text)
    r = reopen(eng, tmp_path)
    assert text in [ln.text for ln in r.text_lines(0)]
    assert r.search(text.split()[-1])
    assert len(r.search(text)) == 1


def test_arabic_in_italic_falls_back_to_a_font_with_the_letters():
    lay = TextObj(0, 0, "مرحبا abc", italic=True, bold=True).layout()
    for run in lay.runs:
        assert all(fonts.font(run.font).has_glyph(ord(c)) for c in run.text)


def test_wrapped_text_stays_in_its_box():
    obj = TextObj(0, 0, "one two three four five six seven", wrap=60)
    lay = obj.layout()
    assert len({r.y for r in lay.runs}) > 2
    for r in lay.runs:
        assert r.x + fonts.font(r.font).text_length(r.text, obj.size) <= 60.01


def test_embedded_fonts_are_small(eng, pdf, tmp_path):
    eng.add_object(0, TextObj(60, 600, "Small"))
    eng.save(str(tmp_path / "o.pdf"))
    assert os.path.getsize(tmp_path / "o.pdf") - os.path.getsize(pdf) < 60_000


def test_second_session_text_not_broken_by_first_sessions_subset(eng, tmp_path):
    eng.add_object(0, TextObj(60, 560, "abc"))
    r = reopen(eng, tmp_path)
    r.add_object(0, TextObj(60, 600, "XYZ 789"))
    r.save()
    r2 = Engine()
    r2.open(r.path)
    assert "abc" in r2.doc[0].get_text() and "XYZ 789" in r2.doc[0].get_text()
    clip = pymupdf.Rect(r.objects[0][0].bounds())
    assert min(r2.doc[0].get_pixmap(clip=clip).samples) < 80  # glyphs really drawn


def test_shapes_paths_images(eng, tmp_path):
    page = 1
    eng.add_object(page, ShapeObj("rect", (60, 600), (120, 640), "#ff0000", 3, "#00ff00"))
    eng.add_object(page, ShapeObj("ellipse", (140, 600), (200, 640), "#ff0000", 3, "#0000ff"))
    eng.add_object(page, ShapeObj("line", (220, 620), (280, 620), "#ff0000", 4))
    eng.add_object(page, ShapeObj("arrow", (300, 620), (360, 620), "#ff0000", 4))
    eng.add_object(page, PathObj((((400, 600), (450, 600)), ((420, 640),)), "#ff00ff", 6))
    eng.add_object(page, ImageObj(60, 700, 160, 750, data=png()))
    r = reopen(eng, tmp_path)
    p = r.doc[page]
    assert pixel(p, 90, 620) == (0, 255, 0)
    assert pixel(p, 170, 620) == (0, 0, 255)
    assert pixel(p, 250, 619.5) == (255, 0, 0)
    assert pixel(p, 352, 619.5) == (255, 0, 0)
    assert pixel(p, 425, 599.5) == (255, 0, 255)
    assert pixel(p, 419.5, 639.5) == (255, 0, 255)
    assert pixel(p, 62, 702) == (255, 255, 0)
    assert pixel(p, 150, 740) == (0x33, 0x66, 0xcc)
    assert "Page number 2" in p.get_text()


def test_markup_and_note(eng, tmp_path):
    for style in ("highlight", "underline", "strikeout"):
        obj = eng.add_object(0, eng.markup(0, (100, 112, 200, 135), style, "#00ff00"))
        assert len(obj.rects) == 2  # two lines under the drag, snapped to whole words
    assert eng.markup(0, (400, 700, 450, 720), "highlight", "#00ff00").rects == ((400, 700, 450, 720),)
    eng.add_object(0, NoteObj(500, 60, "ملاحظة note"))
    r = reopen(eng, tmp_path)
    got = {a.type[1]: a.info["content"] for a in r.doc[0].annots()}
    assert set(got) == {"Highlight", "Underline", "StrikeOut", "Text"}
    assert got["Text"] == "ملاحظة note"


# --- existing text --------------------------------------------------------

def test_replace_existing_line(eng, tmp_path):
    line = eng.line_at(0, 100, 116)
    assert line.text.startswith("Line 0 on page 1") and line.family == "Times New Roman"
    assert line.size == 11 and line.color == "#1a1a66"
    before = eng.doc[0].get_text().split("\n")
    obj = eng.replace_line(0, line, "Brand new words")
    assert obj.size == 11 and abs(obj.y + obj.layout().ascent - line.origin[1]) < 0.01
    r = reopen(eng, tmp_path)
    after = r.doc[0].get_text().split("\n")
    assert line.text not in after and "Brand new words" in after
    assert [t for t in before if t != line.text] == [t for t in after if t != "Brand new words"]
    eng.undo()
    assert line.text in eng.doc[0].get_text()


def test_remove_line_with_empty_text(eng):
    line = eng.line_at(0, 100, 116)
    assert eng.replace_line(0, line, "  ") is None
    assert line.text not in eng.doc[0].get_text() and not eng.objects[0]


def test_replace_vertical_line(tmp_path):
    d = pymupdf.open()
    d.new_page().insert_text((200, 400), "Vertical", fontsize=20, rotate=90)
    d.save(tmp_path / "v.pdf")
    e = Engine()
    e.open(str(tmp_path / "v.pdf"))
    line = e.line_at(0, 193, 380)
    assert line.rot == 270
    e.replace_line(0, line, "Changed")
    r = reopen(e, tmp_path)
    new = r.text_lines(0)
    assert [ln.text for ln in new] == ["Changed"] and new[0].rot == 270
    assert new[0].origin == pytest.approx(line.origin, abs=0.1)


def test_whiteout_removes_content_but_not_neighbours(eng, tmp_path):
    eng.add_object(0, TextObj(70, 480, "under"))
    # covers "Secret 12345", the added text and half of the image
    eng.add_object(0, WhiteoutObj(65, 440, 420, 500))
    eng.add_object(0, TextObj(70, 450, "above"))
    r = reopen(eng, tmp_path)
    text = r.doc[0].get_text()
    assert "Secret" not in text and "under" not in text and "above" in text
    assert text.count("quick brown fox") == 20
    assert pixel(r.doc[0], 400, 490) == (255, 255, 255)
    assert pixel(r.doc[0], 500, 490) == (0x33, 0x66, 0xcc)


def test_whiteout_touching_next_line_keeps_it(eng, tmp_path):
    a, b = eng.line_at(0, 100, 116), eng.line_at(0, 100, 129)
    assert a.bbox[3] > b.bbox[1]  # the boxes overlap
    eng.add_object(0, WhiteoutObj(*a.bbox))
    r = reopen(eng, tmp_path)
    assert a.text not in r.doc[0].get_text() and b.text in r.doc[0].get_text()


def test_whiteout_removes_covered_annotation(eng, tmp_path):
    eng.add_object(0, NoteObj(300, 600, "old note"))
    r = reopen(eng, tmp_path)
    r.add_object(0, WhiteoutObj(290, 590, 340, 640))
    r.save()
    assert not list(pymupdf.open(r.path)[0].annots())


# --- pages ----------------------------------------------------------------

def test_reorder_keeps_objects_with_their_page(eng, tmp_path):
    eng.add_object(0, TextObj(60, 600, "belongs to 1"))
    eng.reorder([2, 0, 3, 1])
    assert titles(eng) == [f"Page number {n}" for n in (3, 1, 4, 2)]
    assert eng.objects[1][0].text == "belongs to 1"
    r = reopen(eng, tmp_path)
    assert "belongs to 1" in r.doc[1].get_text()
    assert [t[1:] for t in r.doc.get_toc()] == [["Chapter 1", 2], ["Chapter 2", 4], ["Chapter 3", 1], ["Chapter 4", 3]]


def test_delete_insert(eng):
    eng.add_object(3, NoteObj(10, 10, "n"))
    eng.delete_pages([0, 2])
    assert titles(eng) == ["Page number 2", "Page number 4"] and len(eng.objects[1]) == 1
    eng.insert_blank(1)
    eng.insert_blank(3)
    assert titles(eng) == ["Page number 2", "", "Page number 4", ""]
    assert [len(o) for o in eng.objects] == [0, 0, 1, 0]
    with pytest.raises(PdfError):
        eng.delete_pages(range(4))


@pytest.mark.parametrize("degrees", [90, 180, 270])
def test_rotate_turns_added_objects_with_the_page(eng, tmp_path, degrees):
    objs = [TextObj(60, 600, "Turn me", size=20), ImageObj(300, 600, 400, 650, data=png()),
            ShapeObj("arrow", (60, 700), (160, 720)), PathObj((((200, 700), (250, 750)),)),
            WhiteoutObj(60, 760, 90, 780, color="#ff0000"),
            eng.markup(0, (60, 112, 200, 120), "highlight", "#ffe14d"),
            eng.markup(0, (60, 170, 200, 172), "underline", "#ff0000")]
    for o in objs:
        eng.add_object(0, o)
    flat = eng.baked()
    flat[0].set_rotation(degrees)
    want = flat[0].get_pixmap()
    eng.rotate_pages([0], degrees)
    assert eng.page_size(0) == ((595, 842) if degrees == 180 else (842, 595))
    assert eng.doc[0].rotation == 0
    got = reopen(eng, tmp_path).doc[0].get_pixmap()
    assert (got.width, got.height) == (want.width, want.height)
    diff = sum(abs(a - b) > 90 for a, b in zip(got.samples, want.samples))
    assert diff / len(got.samples) < 0.002


def test_rotated_file_is_flattened_and_editable(tmp_path):
    d = pymupdf.open()
    p = d.new_page(width=300, height=500)
    p.insert_text((50, 100), "Sideways")
    p.set_rotation(90)
    d.save(tmp_path / "rot.pdf")
    want = d[0].get_pixmap()
    e = Engine()
    e.open(str(tmp_path / "rot.pdf"))
    assert e.page_size(0) == (500, 300) and not e.dirty
    got = e.render(0, 1)
    assert sum(abs(a - b) > 90 for a, b in zip(got.samples, want.samples)) < 40
    x0, y0, x1, y1 = e.text_lines(0)[0].bbox
    assert e.line_at(0, (x0 + x1) / 2, (y0 + y1) / 2).rot == 90


def test_merge_and_extract(eng, tmp_path):
    other = make_pdf(tmp_path / "b.pdf", 2)
    (tmp_path / "i.png").write_bytes(png())
    eng.add_object(3, TextObj(60, 600, "on four"))
    assert eng.merge([other, str(tmp_path / "i.png")], 2) == 3
    assert titles(eng) == [f"Page number {n}" for n in (1, 2, 1, 2)] + [""] + ["Page number 3", "Page number 4"]
    assert len(eng.objects) == 7 and eng.objects[6]
    out = str(tmp_path / "x.pdf")
    eng.extract([6, 0], out)
    assert titles(out) == ["Page number 4", "Page number 1"]
    assert "on four" in pymupdf.open(out)[0].get_text()
    with pytest.raises(PdfError):
        eng.merge([str(tmp_path / "missing.pdf")])
    assert eng.page_count == 7


def test_images_to_pdf(tmp_path):
    paths = []
    for name, size in (("a.png", (200, 100)), ("b.bmp", (100, 300)), ("c.webp", (50, 50))):
        Image.new("RGB", size, "red").save(tmp_path / name)
        paths.append(str(tmp_path / name))
    phone = Image.new("RGB", (200, 100), "red")
    exif = Image.Exif()
    exif[0x0112] = 6  # stored sideways, as phone cameras do
    phone.save(tmp_path / "d.jpg", exif=exif)
    e = Engine()
    e.new_from_images(paths + [str(tmp_path / "d.jpg")])
    assert [e.page_size(i) for i in range(4)] == [(842, 421), pytest.approx((280.67, 842), abs=.1), (842, 842), (421, 842)]
    assert e.dirty and e.path is None
    assert pixel(e.doc[3], 200, 400)[0] > 240


def test_bad_inputs(tmp_path):
    (tmp_path / "bad.pdf").write_bytes(b"not a pdf at all")
    (tmp_path / "bad.png").write_bytes(b"nope")
    for fn in (lambda: Engine().open(str(tmp_path / "bad.pdf")), lambda: load_image(str(tmp_path / "bad.png"))):
        with pytest.raises(PdfError):
            fn()


def test_passwords(tmp_path):
    d = pymupdf.open()
    d.new_page().insert_text((50, 50), "hi")
    kw = dict(encryption=pymupdf.PDF_ENCRYPT_AES_256, permissions=pymupdf.PDF_PERM_PRINT)
    d.save(tmp_path / "user.pdf", user_pw="u", owner_pw="o", **kw)
    d.save(tmp_path / "owner.pdf", owner_pw="o", **kw)
    for name, wrong, key in (("user.pdf", None, "password_open"), ("user.pdf", "x", "password_open"),
                             ("user.pdf", "u", "password_owner"), ("owner.pdf", None, "password_owner")):
        with pytest.raises(PasswordNeeded) as err:
            Engine().open(str(tmp_path / name), wrong)
        assert err.value.key == key
    for name in ("user.pdf", "owner.pdf"):
        e = Engine()
        e.open(str(tmp_path / name), "o")
        e.add_object(0, TextObj(50, 100, "ok"))
        e.save()


# --- search, save, history --------------------------------------------------

def test_search(eng):
    assert len(eng.search("quick BROWN")) == 80
    assert [p for p, _ in eng.search("page number 3")] == [2]
    eng.add_object(1, TextObj(60, 600, "Zebra كلمة"))
    assert [p for p, _ in eng.search("zebra")] == [1] and len(eng.search("كلمة")) == 1
    assert eng.search("  ") == [] and eng.search("nothing-here") == []


def test_save_over_same_file_repeatedly(eng, pdf):
    obj = eng.add_object(0, TextObj(60, 600, "first"))
    assert eng.dirty
    eng.save(pdf)
    assert not eng.dirty
    assert eng.objects[0], "objects stay editable after saving"
    eng.update_object(0, replace(obj, text="second"))
    eng.save(pdf)
    text = pymupdf.open(pdf)[0].get_text()
    assert "second" in text and "first" not in text
    assert os.listdir(os.path.dirname(pdf)) == ["sample.pdf"]


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows locks a file that is open elsewhere")
def test_failed_save_leaves_file_and_no_temp(eng, pdf, tmp_path):
    held = open(pdf, "rb")  # another program has the file open
    eng.add_object(0, TextObj(60, 600, "x"))
    try:
        with pytest.raises(PdfError):
            eng.save(pdf)
    finally:
        held.close()
    assert eng.dirty and os.listdir(tmp_path) == ["sample.pdf"]
    assert titles(pdf)[0] == "Page number 1"


def test_history(eng):
    def snap():
        return titles(eng), [tuple(o) for o in eng.objects]
    states = [snap()]
    steps = [lambda: eng.add_object(0, TextObj(1, 1, "a")),
             lambda: eng.reorder([3, 2, 1, 0]),
             lambda: eng.update_object(3, eng.objects[3][0].moved(5, 5)),
             lambda: eng.delete_pages([0]),
             lambda: eng.rotate_pages([0], 90),
             lambda: eng.replace_line(1, eng.line_at(1, 100, 116), "changed"),
             lambda: eng.insert_blank(0),
             lambda: eng.delete_object(3, eng.objects[3][0].id)]
    for step in steps:
        step()
        states.append(snap())
    for want in reversed(states[:-1]):
        eng.undo()
        assert snap() == want
    assert not eng.can_undo and not eng.dirty
    for want in states[1:]:
        eng.redo()
        assert snap() == want
    assert not eng.can_redo and eng.dirty


def test_quick_edits_merge_into_one_undo_step(eng):
    obj = eng.add_object(0, TextObj(1, 1, "a"))
    for size in range(20, 30):
        obj = replace(obj, size=size)
        eng.update_object(0, obj, merge=(obj.id, "size"))
    eng.undo()
    assert eng.objects[0][0].size == 14
    eng.undo()
    assert not eng.objects[0]


def test_failed_operation_rolls_back(eng, tmp_path):
    good = make_pdf(tmp_path / "good.pdf", 2)
    with pytest.raises(PdfError):
        eng.merge([good, str(tmp_path / "none.pdf")])
    assert eng.page_count == 4 and len(eng.objects) == 4 and not eng.dirty and not eng.can_undo


def test_stacking_and_moving_between_pages(eng):
    a = eng.add_object(0, ShapeObj("rect", (0, 0), (9, 9)))
    b = eng.add_object(0, ShapeObj("rect", (0, 0), (9, 9)))
    eng.restack(0, b.id, to_front=False)
    assert eng.objects[0] == (b, a)
    eng.move_to_page(0, 2, a.moved(5, 5))
    assert eng.objects[0] == (b,) and eng.find(a.id)[0] == 2


# --- small pieces ---------------------------------------------------------

def test_ranges():
    assert parse_ranges("1-3, 5", 6) == [0, 1, 2, 4]
    assert parse_ranges(" 2 - 3 ، 3", 6) == [1, 2]
    for bad in ("", "0", "7", "3-1", "a"):
        with pytest.raises(PdfError):
            parse_ranges(bad, 6)


def test_objects_serialise():
    objs = [TextObj(1, 2, "نص", wrap=40, rot=90), ImageObj(0, 0, 5, 5, data=b"\x00\x01"),
            PathObj((((1, 2), (3, 4)), ((5, 6),))), ShapeObj("arrow", (1, 2), (3, 4), fill="#fff000"),
            MarkupObj("underline", ((1, 2, 3, 4),)), NoteObj(1, 2, "n"), WhiteoutObj(1, 2, 3, 4)]
    for o in objs:
        assert from_dict(json.loads(json.dumps(to_dict(o)))) == o


def test_hit_only_on_outline_of_hollow_shapes():
    r = ShapeObj("rect", (0, 0), (100, 100))
    assert hit(r, 0, 50) and not hit(r, 50, 50) and hit(replace(r, fill="#ffffff"), 50, 50)
    assert hit(ShapeObj("line", (0, 0), (100, 100)), 50, 51) and not hit(ShapeObj("line", (0, 0), (100, 100)), 80, 20)


def test_signature_background_is_removed():
    img = Image.new("RGB", (300, 200), "#eeeeee")
    img.paste((20, 20, 90), (100, 80, 200, 90))
    out = io.BytesIO()
    img.save(out, "JPEG")
    data, w, h = clear_background(out.getvalue())
    assert abs(w - 100) < 12 and abs(h - 10) < 12
    assert Image.open(io.BytesIO(data)).mode == "RGBA"
