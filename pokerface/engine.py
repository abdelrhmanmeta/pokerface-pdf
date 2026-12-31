"""PDF engine: the open document, its overlay objects, page operations, undo,
search and saving. No GUI imports.

`Engine.doc` is the working document. Things the user adds live in
`Engine.objects` (one tuple of overlay objects per page) and are written into a
*copy* of the document when saving, so they stay editable for the whole session.
"""
import io
import os
import re
import tempfile
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, replace
from functools import lru_cache

import pymupdf
from PIL import Image, ImageOps

from . import fonts
from .objects import (ImageObj, MarkupObj, NoteObj, PathObj, ShapeObj, TextObj,
                      WhiteoutObj, arrow_head)

pymupdf.TOOLS.mupdf_display_errors(False)
pymupdf.TOOLS.mupdf_display_warnings(False)

A4 = (595, 842)
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tif", ".tiff", ".webp")


class PdfError(Exception):
    """An error with a message key the UI can translate."""
    def __init__(self, key, detail=""):
        super().__init__(f"{key}: {detail}" if detail else key)
        self.key, self.detail = key, detail


class PasswordNeeded(PdfError):
    """key is 'password_open' or 'password_owner'."""


class Snapshot:
    """The bytes of the document at one point in time; big ones go to disk."""
    LIMIT = 16 * 1024 * 1024

    def __init__(self, data):
        self._data, self._file = data, None
        if len(data) > self.LIMIT:
            self._file = tempfile.TemporaryFile(prefix="pokerface_")
            self._file.write(data)
            self._data = None

    def read(self):
        if self._file is None:
            return self._data
        self._file.seek(0)
        return self._file.read()


@dataclass(frozen=True)
class State:
    snap: Snapshot
    objects: tuple
    id: int
    label: str = ""


@dataclass(frozen=True)
class TextLine:
    """A line of text that is already in the PDF."""
    text: str
    bbox: tuple
    origin: tuple
    family: str
    size: float
    color: str
    bold: bool
    italic: bool
    rot: int


def rgb(hex_color):
    h = hex_color.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def load_image(source):
    """Path or bytes -> (PNG/JPEG bytes, width, height), upright."""
    try:
        if isinstance(source, bytes):
            raw = source
        else:
            with open(source, "rb") as fh:
                raw = fh.read()
        img = Image.open(io.BytesIO(raw))
        turned = img.getexif().get(0x0112, 1) not in (0, 1)
        if img.format in ("PNG", "JPEG") and not turned and img.mode in ("RGB", "RGBA", "L"):
            img.load()
            return raw, img.width, img.height
        img = ImageOps.exif_transpose(img)
        alpha = img.mode in ("RGBA", "LA", "PA") or "transparency" in img.info
        out = io.BytesIO()
        if turned and not alpha:
            img.convert("RGB").save(out, "JPEG", quality=93)
        else:
            img.convert("RGBA" if alpha else "RGB").save(out, "PNG")
        return out.getvalue(), img.width, img.height
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
        raise PdfError("err_image", str(exc)) from exc


def clear_background(source):
    """Make the paper of a photographed/scanned signature transparent and crop it."""
    raw, _, _ = load_image(source)
    img = Image.open(io.BytesIO(raw)).convert("RGBA")
    ink = img.convert("L").point(lambda v: 255 if v < 110 else 0 if v > 190 else int((190 - v) * 255 / 80))
    ink = Image.composite(ink, Image.new("L", img.size, 0), img.getchannel("A"))
    img.putalpha(ink)
    box = ink.getbbox()
    if box:
        img = img.crop(box)
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue(), img.width, img.height


def images_to_doc(paths):
    """One page per image, the page shaped like the image (long side = A4 height)."""
    doc = pymupdf.open()
    for path in paths:
        data, w, h = load_image(path)
        k = A4[1] / max(w, h)
        page = doc.new_page(width=max(w * k, 3), height=max(h * k, 3))
        page.insert_image(page.rect, stream=data, keep_proportion=False)
    return doc


def parse_ranges(text, count):
    """'1-3, 5' -> [0, 1, 2, 4]. Raises PdfError on anything invalid."""
    out = []
    for part in re.split(r"[,،;\s]+", re.sub(r"\s*-\s*", "-", text.strip())):
        m = re.fullmatch(r"(\d+)(?:-(\d+))?", part)
        if not m:
            raise PdfError("err_range", part)
        a, b = int(m[1]), int(m[2] or m[1])
        if not 1 <= a <= b <= count:
            raise PdfError("err_range", part)
        out += [i for i in range(a - 1, b) if i not in out]
    return out


def _read_pdf(path, password=None):
    try:
        with open(path, "rb") as fh:
            data = fh.read()
    except OSError as exc:
        raise PdfError("err_open", str(exc)) from exc
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise PdfError("err_open", str(exc)) from exc
    # Respect protection: a file needs its password, and a file whose owner
    # forbids changes needs the owner password.
    level = doc.authenticate(password) if password else 0
    if doc.needs_pass and not level:
        raise PasswordNeeded("password_open")
    if not doc.permissions & pymupdf.PDF_PERM_MODIFY and not level & 4:
        raise PasswordNeeded("password_owner")
    if doc.page_count == 0:
        raise PdfError("err_open", "no pages")
    return doc


def _flatten_rotation(doc, pages=None):
    for i in pages if pages is not None else range(doc.page_count):
        page = doc[i]
        if page.rotation:
            page.remove_rotation()


class Engine:
    UNDO_LIMIT = 100

    def __init__(self):
        self.doc = None
        self.path = None
        self.objects = []
        self._undo, self._redo = [], []
        self._ids = 0
        self._id = self._saved = 0
        self._merge = (None, 0.0)
        self.snap = None
        self._lines = (None, {})

    # --- opening ----------------------------------------------------------

    def _start(self, doc, path, dirty=False):
        _flatten_rotation(doc)
        snap = Snapshot(doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_NONE))
        if self.doc is not None:
            self.doc.close()
        doc.close()
        self.snap = snap
        self.doc = pymupdf.open(stream=snap.read(), filetype="pdf")
        self.path = path
        self.objects = [()] * self.doc.page_count
        self._undo, self._redo = [], []
        self._ids += 1
        self._id = self._ids
        self._saved = -1 if dirty else self._id
        self._merge = (None, 0.0)

    def open(self, path, password=None):
        self._start(_read_pdf(path, password), os.path.abspath(path))

    def new_blank(self):
        doc = pymupdf.open()
        doc.new_page(width=A4[0], height=A4[1])
        self._start(doc, None)

    def new_from_images(self, paths):
        self._start(images_to_doc(paths), None, dirty=True)

    @property
    def page_count(self):
        return self.doc.page_count if self.doc is not None else 0

    def page_size(self, i):
        r = self.doc[i].rect
        return r.width, r.height

    def render(self, i, scale):
        return self.doc[i].get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)

    # --- history ----------------------------------------------------------

    @property
    def dirty(self):
        return self.doc is not None and self._id != self._saved

    @property
    def can_undo(self):
        return bool(self._undo)

    @property
    def can_redo(self):
        return bool(self._redo)

    def _state(self, label=""):
        return State(self.snap, tuple(self.objects), self._id, label)

    def _restore(self, state):
        if state.snap is not self.snap:
            self.doc.close()
            self.snap = state.snap
            self.doc = pymupdf.open(stream=self.snap.read(), filetype="pdf")
        self.objects = list(state.objects)
        self._id = state.id

    @contextmanager
    def _edit(self, label, document=False, merge=None):
        """One undo step. merge: repeated quick edits with the same key are one step."""
        before = self._state(label)
        try:
            yield
            if document:
                self.snap = Snapshot(self.doc.tobytes())
        except Exception:
            if document:
                self.snap = None  # force a reload of the untouched document
            self._restore(before)
            raise
        key, at = self._merge
        now = time.monotonic()
        if not (merge and merge == key and now - at < 1.0 and self._undo):
            self._undo.append(before)
            del self._undo[:-self.UNDO_LIMIT]
        self._merge = (merge, now)
        self._redo.clear()
        self._ids += 1
        self._id = self._ids

    def undo(self):
        if self._undo:
            state = self._undo.pop()
            self._redo.append(self._state(state.label))
            self._restore(state)
            self._merge = (None, 0.0)

    def redo(self):
        if self._redo:
            state = self._redo.pop()
            self._undo.append(self._state(state.label))
            self._restore(state)
            self._merge = (None, 0.0)

    # --- overlay objects --------------------------------------------------

    def find(self, obj_id):
        """(page index, object) or (None, None)."""
        for i, objs in enumerate(self.objects):
            for o in objs:
                if o.id == obj_id:
                    return i, o
        return None, None

    def add_object(self, page, obj):
        with self._edit("add"):
            self.objects[page] += (obj,)
        return obj

    def update_object(self, page, obj, merge=None):
        with self._edit("change", merge=merge):
            self.objects[page] = tuple(obj if o.id == obj.id else o for o in self.objects[page])

    def delete_object(self, page, obj_id):
        with self._edit("delete"):
            self.objects[page] = tuple(o for o in self.objects[page] if o.id != obj_id)

    def move_to_page(self, src, dst, obj):
        """Take the object off page src and put `obj` (new position) on page dst."""
        with self._edit("move"):
            self.objects[src] = tuple(o for o in self.objects[src] if o.id != obj.id)
            self.objects[dst] += (obj,)

    def restack(self, page, obj_id, to_front):
        with self._edit("order"):
            objs = self.objects[page]
            one = tuple(o for o in objs if o.id == obj_id)
            rest = tuple(o for o in objs if o.id != obj_id)
            self.objects[page] = rest + one if to_front else one + rest

    # --- page operations --------------------------------------------------

    def reorder(self, order):
        """order[k] = old index of the page that becomes page k."""
        if sorted(order) != list(range(self.page_count)):
            raise ValueError("order must list every page once")
        with self._edit("reorder", document=True):
            self.doc.select(list(order))
            self.objects = [self.objects[i] for i in order]

    def delete_pages(self, pages):
        drop = set(pages)
        keep = [i for i in range(self.page_count) if i not in drop]
        if not keep:
            raise PdfError("err_last_page")
        with self._edit("delete pages", document=True):
            self.doc.select(keep)
            self.objects = [self.objects[i] for i in keep]

    def rotate_pages(self, pages, degrees):
        turns = degrees // 90 % 4
        if not turns:
            return
        with self._edit("rotate", document=True):
            for i in pages:
                page = self.doc[i]
                w, h = page.rect.width, page.rect.height
                page.set_rotation(turns * 90)
                page.remove_rotation()
                objs = self.objects[i]
                for _ in range(turns):
                    objs = tuple(o.turned(h) for o in objs)
                    w, h = h, w
                self.objects[i] = objs

    def insert_blank(self, at):
        """New empty page at index `at`, the size of its neighbour."""
        w, h = self.page_size(min(max(at - 1, 0), self.page_count - 1))
        with self._edit("insert page", document=True):
            self.doc.new_page(pno=at if at < self.page_count else -1, width=w, height=h)
            self.objects.insert(at, ())

    def merge(self, paths, at=None):
        """Insert all pages of other PDFs (or images). Returns how many pages came in."""
        at = self.page_count if at is None else at
        total = 0
        with self._edit("merge", document=True):
            for path in paths:
                src = images_to_doc([path]) if path.lower().endswith(IMAGE_EXT) else _read_pdf(path)
                n = src.page_count
                pos = at + total
                self.doc.insert_pdf(src, start_at=pos if pos < self.page_count else -1)
                src.close()
                _flatten_rotation(self.doc, range(pos, pos + n))
                self.objects[pos:pos] = [()] * n
                total += n
        return total

    def extract(self, pages, path):
        doc = self.baked()
        doc.select(list(pages))
        self._write(doc, path)

    # --- text that is already in the PDF ------------------------------------

    def text_lines(self, i):
        if self._lines[0] is not self.snap:
            self._lines = (self.snap, {})
        cache = self._lines[1]
        if i not in cache:
            cache[i] = self._read_lines(i)
        return cache[i]

    def _read_lines(self, i):
        out = []
        raw = self.doc[i].get_text("rawdict", flags=pymupdf.TEXT_PRESERVE_WHITESPACE)
        for block in raw["blocks"]:
            for line in block.get("lines", ()):
                got = self._text_line(line)
                if got:
                    out.append(got)
        return out

    @staticmethod
    def _text_line(line):
        dx, dy = line["dir"]
        rot = next((r for r, (c, s) in {0: (1, 0), 90: (0, 1), 180: (-1, 0), 270: (0, -1)}.items()
                    if abs(dx - c) < 0.02 and abs(dy - s) < 0.02), None)
        spans = [s for s in line["spans"] if s["chars"]]
        if rot is None or not spans:
            return None
        axis, sign = (0, 1) if rot in (0, 180) else (1, 1)
        if rot in (180, 270):
            sign = -1
        chars = [[sign * c["origin"][axis], n, c] for n, c in
                 enumerate(c for s in spans for c in s["chars"])]
        if fonts.has_rtl("".join(c["c"] for _, _, c in chars)):
            # Read by position on the line. The further letters of a ligature
            # (lam-alef) are reported with no width at the far end of the first:
            # put them back just before it in visual order. Marks follow their base.
            base = None
            for item in reversed(chars):
                box, ch = item[2]["bbox"], item[2]["c"]
                if fonts.is_mark(ch):
                    item[0] += 0.01
                elif base and fonts.has_rtl(ch) and box[axis + 2] - box[axis] < 0.01:
                    item[0] = base[0] = base[0] - 0.01
                else:
                    base = [item[0]]
            chars.sort(key=lambda t: (t[0], -t[1]))
        text = fonts.logical(c["c"] for _, _, c in chars).replace("\0", "")
        if not text.strip():
            return None
        main = max(spans, key=lambda s: len("".join(c["c"] for c in s["chars"]).strip()))
        family, bold, italic = fonts.match(main["font"], main["flags"])
        first = min(chars, key=lambda t: t[0])[2]
        return TextLine(text.rstrip(), tuple(line["bbox"]), tuple(first["origin"]), family,
                        round(main["size"], 1), f"#{main['color']:06x}", bold, italic, rot)

    def line_at(self, i, x, y):
        """The existing line of text under a point, or None."""
        best = None
        for ln in self.text_lines(i):
            a, b, c, d = ln.bbox
            if a - 2 <= x <= c + 2 and b <= y <= d:
                mid = abs(y - (b + d) / 2) if ln.rot in (0, 180) else abs(x - (a + c) / 2)
                if best is None or mid < best[0]:
                    best = (mid, ln)
        return best and best[1]

    @staticmethod
    def line_object(line, text=None, style=None):
        """The overlay text object that takes the place of an existing line.
        style: text properties that differ from the original."""
        obj = TextObj(0, 0, line.text if text is None else text, line.family, line.size,
                      line.color, line.bold, line.italic, rot=line.rot)
        obj = replace(obj, **(style or {}))
        asc = obj.layout().ascent
        dx, dy = {0: (0, -asc), 90: (asc, 0), 180: (0, asc), 270: (-asc, 0)}[line.rot]
        obj = replace(obj, x=line.origin[0] + dx, y=line.origin[1] + dy)
        if fonts.is_rtl(obj.text) and line.rot == 0:
            obj = obj.moved(line.bbox[2] - obj.bounds()[2], 0)  # keep the right edge
        return obj

    def replace_line(self, i, line, text, style=None):
        """Remove an existing line and put editable text there. Empty text = just remove."""
        obj = self.line_object(line, text, style) if text.strip() else None
        with self._edit("edit text", document=True):
            page = self.doc[i]
            _erase_text(page, [_core(line.bbox, line.rot)])
            if obj:
                self.objects[i] += (obj,)
        return obj

    def markup(self, i, rect, style, color):
        """Markup for a dragged area, snapped to the words under it (one rectangle
        per line). Where there is no text, e.g. on a scan, the area itself."""
        area = pymupdf.Rect(rect).normalize()
        upright = [ln for ln in self.text_lines(i) if ln.rot in (90, 270)]
        rows, rot = {}, 0
        for x0, y0, x1, y1, _w, block, line, _n in self.doc[i].get_text("words"):
            word = pymupdf.Rect(x0, y0, x1, y1)
            mid = pymupdf.Point((x0 + x1) / 2, (y0 + y1) / 2)
            turned = next((ln.rot for ln in upright if mid in pymupdf.Rect(ln.bbox)), 0)
            k = 0 if turned else 1  # the axis across the lines
            across = area[k] <= mid[k] <= area[k + 2] or word[k] <= area[k] <= area[k + 2] <= word[k + 2]
            if across and word[1 - k] < area[3 - k] and word[3 - k] > area[1 - k]:
                rows[block, line] = rows.get((block, line), word) | word
                rot = turned
        rects = [tuple(r) for r in rows.values()]
        return MarkupObj(style, tuple(rects or [tuple(area)]), color, rot)

    def search(self, query):
        """[(page, (x0, y0, x1, y1)), ...] in reading order, added text included."""
        query = query.strip()
        if not query:
            return []
        rtl = fonts.has_rtl(query)
        mixed = rtl and any(c.isalnum() and not fonts.has_rtl(c) for c in query)
        out = []
        for i in range(self.page_count):
            page = self.doc[i]
            if rtl:
                hits = _join({tuple(r) for q in fonts.search_forms(query) for r in page.search_for(q)})
                if not hits and mixed:  # both directions in one query: look line by line
                    hits = [ln.bbox for ln in self.text_lines(i) if query.casefold() in ln.text.casefold()]
            else:
                hits = page.search_for(query)
            found = [tuple(r) for r in hits]
            found += [o.bounds() for o in self.objects[i]
                      if isinstance(o, (TextObj, NoteObj)) and query.casefold() in o.text.casefold()]
            out += [(i, r) for r in sorted(found, key=lambda r: (round(r[1]), r[0]))]
        return out

    # --- saving -----------------------------------------------------------

    def baked(self):
        """A copy of the document with every overlay object written into it."""
        doc = pymupdf.open(stream=self.snap.read(), filetype="pdf")
        used = _Fonts()
        for i, objs in enumerate(self.objects):
            if objs:
                bake_page(doc[i], objs, used)
        used.finish(doc)
        return doc

    @staticmethod
    def _write(doc, path):
        """Write next to the target, then swap in, so a failed save loses nothing."""
        tmp = f"{path}.{uuid.uuid4().hex[:8]}.tmp"
        try:
            doc.save(tmp, garbage=3, deflate=True)
            doc.close()
            os.replace(tmp, path)
        except Exception as exc:
            raise PdfError("err_save", str(exc)) from exc
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)

    def save(self, path=None):
        path = os.path.abspath(path or self.path)
        self._write(self.baked(), path)
        self.path = path
        self._saved = self._id
        self._merge = (None, 0.0)


def _join(rects):
    """Merge touching pieces on one line (Arabic matches come back letter by letter)."""
    out = []
    for r in sorted(rects, key=lambda r: (round(r[1]), r[0])):
        if out and abs(out[-1][1] - r[1]) < 1 and r[0] - out[-1][2] < 0.5:
            out[-1] = (out[-1][0], min(out[-1][1], r[1]), max(out[-1][2], r[2]), max(out[-1][3], r[3]))
        else:
            out.append(tuple(r))
    return out


# --- writing objects into a page ----------------------------------------------

def _core(bbox, rot=0):
    """Thin strip through the middle of a line, so that removing it cannot touch
    neighbouring lines whose boxes overlap it."""
    x0, y0, x1, y1 = bbox
    if rot in (0, 180):
        k = (y1 - y0) * 0.45
        return pymupdf.Rect(x0 + 0.2, y0 + k, x1 - 0.2, y1 - k)
    k = (x1 - x0) * 0.45
    return pymupdf.Rect(x0 + k, y0 + 0.2, x1 - k, y1 - 0.2)


def _erase_text(page, strips):
    if not strips:
        return
    for r in strips:
        page.add_redact_annot(r, fill=False)
    page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE,
                          graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                          text=pymupdf.PDF_REDACT_TEXT_REMOVE)


def _bake_whiteout(page, obj):
    """Really remove what is under the area, then cover it."""
    area = pymupdf.Rect(obj.bounds()).normalize()
    strips = []
    for block in page.get_text("rawdict", flags=pymupdf.TEXT_PRESERVE_WHITESPACE)["blocks"]:
        for line in block.get("lines", ()):
            for span in line["spans"]:
                for ch in span["chars"]:
                    r = pymupdf.Rect(ch["bbox"])
                    c = pymupdf.Point((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2)
                    if c in area and not r.is_empty:
                        dx, dy = r.width * 0.4, r.height * 0.4
                        strips.append(pymupdf.Rect(r.x0 + dx, r.y0 + dy, r.x1 - dx, r.y1 - dy))
    _erase_text(page, strips)
    # Annotations and form fields draw above page content: drop those mostly covered.
    for a in list(page.annots()):
        if abs(a.rect & area) > abs(a.rect) / 2:
            page.delete_annot(a)
    for w in list(page.widgets()):
        if abs(w.rect & area) > abs(w.rect) / 2:
            page.delete_widget(w)
    page.add_redact_annot(area, fill=rgb(obj.color))
    page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_PIXELS,
                          graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED,
                          text=pymupdf.PDF_REDACT_TEXT_NONE)


def _bake_text(page, obj, used):
    anchor = pymupdf.Point(obj.x, obj.y)
    morph = (anchor, pymupdf.Matrix((360 - obj.rot) % 360)) if obj.rot else None
    for run in obj.layout().runs:
        if run.text.strip():
            page.insert_text((obj.x + run.x, obj.y + run.y), run.text, fontsize=obj.size,
                             color=rgb(obj.color), morph=morph, **used.use(page, run))


def _bake_path(page, obj):
    shape = page.new_shape()
    for stroke in obj.strokes:
        pts = [pymupdf.Point(p) for p in stroke]
        if len(pts) == 1:
            shape.draw_circle(pts[0], obj.width / 2)
            shape.finish(color=None, fill=rgb(obj.color))
        else:
            shape.draw_polyline(pts)
            shape.finish(color=rgb(obj.color), width=obj.width, lineCap=1, lineJoin=1, closePath=False)
    shape.commit()


def _bake_shape(page, obj):
    color, fill = rgb(obj.color), rgb(obj.fill) if obj.fill else None
    shape = page.new_shape()
    p1, p2 = pymupdf.Point(obj.p1), pymupdf.Point(obj.p2)
    if obj.shape in ("rect", "ellipse"):
        r = pymupdf.Rect(p1, p2).normalize()
        (shape.draw_rect if obj.shape == "rect" else shape.draw_oval)(r)
        shape.finish(color=color, fill=fill, width=obj.width)
    elif obj.shape == "line":
        shape.draw_line(p1, p2)
        shape.finish(color=color, width=obj.width, lineCap=1)
    else:
        base, head = arrow_head(obj)
        shape.draw_line(p1, pymupdf.Point(base))
        shape.finish(color=color, width=obj.width, lineCap=0)
        shape.draw_polyline([pymupdf.Point(p) for p in head])
        shape.finish(color=color, fill=color, width=0.1, closePath=True)
    shape.commit()


def _bake_annotation(page, obj):
    if isinstance(obj, NoteObj):
        annot = page.add_text_annot((obj.x, obj.y), obj.text, icon="Note")
    else:
        add = {"highlight": page.add_highlight_annot, "underline": page.add_underline_annot,
               "strikeout": page.add_strikeout_annot}[obj.style]
        annot = add(quads=[pymupdf.Quad(*q) for q in obj.quads()])
    annot.set_colors(stroke=rgb(obj.color))
    annot.update()


def bake_page(page, objs, used):
    page.wrap_contents()  # isolate from leftover graphics state in the original
    for obj in objs:
        if isinstance(obj, TextObj):
            _bake_text(page, obj, used)
        elif isinstance(obj, ImageObj):
            page.insert_image(pymupdf.Rect(obj.bounds()), stream=obj.data,
                              keep_proportion=False, rotate=(360 - obj.rot) % 360)
        elif isinstance(obj, PathObj):
            _bake_path(page, obj)
        elif isinstance(obj, ShapeObj):
            _bake_shape(page, obj)
        elif isinstance(obj, WhiteoutObj):
            _bake_whiteout(page, obj)
    # Annotations are always on top, on screen as well.
    for obj in objs:
        if isinstance(obj, (MarkupObj, NoteObj)):
            _bake_annotation(page, obj)


# --- embedded fonts -----------------------------------------------------------

@lru_cache(maxsize=32)
def _subset(path, gids):
    """The font file reduced to these glyphs, numbering unchanged."""
    from fontTools import subset
    opts = subset.Options()
    opts.retain_gids = True
    opts.notdef_outline = True
    opts.hinting = False
    opts.layout_features = []
    opts.drop_tables += ["GSUB", "GPOS", "GDEF", "BASE", "JSTF", "DSIG", "meta", "MERG"]
    ttf = subset.load_font(path, opts, dontLoadGlyphNames=True)
    sub = subset.Subsetter(opts)
    sub.populate(gids=list(gids))
    sub.subset(ttf)
    out = io.BytesIO()
    ttf.save(out)
    return out.getvalue()


class _Fonts:
    """Fonts this save adds: tracks used characters, then shrinks each embedded
    file and makes its text searchable/copyable (Arabic as ordinary letters)."""

    def __init__(self):
        # Fresh names: a file saved earlier already holds reduced fonts.
        self.tag = "Pk" + uuid.uuid4().hex[:6]
        self.fonts = {}

    def use(self, page, run):
        if run.font == fonts.BUILTIN:
            return {"fontname": "helv"}
        name, xrefs, chars = self.fonts.setdefault(run.font, (f"{self.tag}x{len(self.fonts)}", set(), set()))
        xrefs.add(page.insert_font(fontname=name, fontfile=run.font))
        chars.update(run.text)
        return {"fontname": name, "fontfile": run.font}

    def finish(self, doc):
        for path, (_, xrefs, chars) in self.fonts.items():
            glyphs = {fonts.font(path).has_glyph(ord(c)): fonts.plain_char(c) for c in sorted(chars)}
            glyphs.pop(0, None)
            data = _subset(path, tuple(sorted(glyphs)))
            for xref in xrefs:
                self._finish_one(doc, xref, glyphs, data)

    @staticmethod
    def _finish_one(doc, xref, glyphs, data):
        def ref(x, key):
            return int(re.search(r"(\d+) 0 R", doc.xref_get_key(x, key)[1])[1])
        rows = [f"<{g:04x}> <{t.encode('utf-16-be').hex()}>" for g, t in sorted(glyphs.items())]
        blocks = "".join(f"{len(rows[i:i + 100])} beginbfchar\n" + "\n".join(rows[i:i + 100]) + "\nendbfchar\n"
                         for i in range(0, len(rows), 100))
        doc.update_stream(ref(xref, "ToUnicode"), (
            "/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n"
            "/CIDSystemInfo <</Registry(Adobe)/Ordering(UCS)/Supplement 0>> def\n"
            "/CMapName /Adobe-Identity-UCS def\n/CMapType 2 def\n"
            "1 begincodespacerange\n<0000> <FFFF>\nendcodespacerange\n" + blocks +
            "endcmap\nCMapName currentdict /CMap defineresource pop\nend\nend\n").encode())
        desc = ref(ref(xref, "DescendantFonts"), "FontDescriptor")
        file_xref = ref(desc, "FontFile2")
        doc.update_stream(file_xref, data)
        doc.xref_set_key(file_xref, "Length1", str(len(data)))
