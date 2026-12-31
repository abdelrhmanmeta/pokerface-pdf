"""Font lookup, Arabic shaping and text layout. No GUI imports.

The same layout drives the on-screen preview and the saved PDF, so both use the
same font files, glyphs and advances.
"""
import os
import re
import sys
import unicodedata
from dataclasses import dataclass
from functools import lru_cache

import arabic_reshaper
import pymupdf
from bidi.algorithm import get_display

FONT_DIR = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")

# family -> (regular, bold, italic, bold italic)
_FILES = {
    "Arial": ("arial.ttf", "arialbd.ttf", "ariali.ttf", "arialbi.ttf"),
    "Times New Roman": ("times.ttf", "timesbd.ttf", "timesi.ttf", "timesbi.ttf"),
    "Courier New": ("cour.ttf", "courbd.ttf", "couri.ttf", "courbi.ttf"),
    "Tahoma": ("tahoma.ttf", "tahomabd.ttf", None, None),
    "Segoe UI": ("segoeui.ttf", "segoeuib.ttf", "segoeuii.ttf", "segoeuiz.ttf"),
    "Calibri": ("calibri.ttf", "calibrib.ttf", "calibrii.ttf", "calibriz.ttf"),
}
# Tried in order for characters the chosen font does not contain.
_FALLBACK = ("arial.ttf", "segoeui.ttf", "seguisym.ttf", "tahoma.ttf")
BUILTIN = "helv"  # used only when a font file is missing

MAC_FONT_DIRS = ("/System/Library/Fonts/Supplemental", "/System/Library/Fonts", "/Library/Fonts",
                 os.path.expanduser("~/Library/Fonts"))
_MAC_ARIAL = ("Arial.ttf", "Arial Bold.ttf", "Arial Italic.ttf", "Arial Bold Italic.ttf")
# Fonts macOS does not have -> the one used instead (sans-serif, with Arabic).
MAC_SUBSTITUTES = {"Segoe UI": "Arial", "Calibri": "Arial"}
# Single .ttf files only: saving embeds and reduces one font file, which a .ttc collection is not.
_MAC_FILES = {
    "Arial": _MAC_ARIAL,
    "Times New Roman": ("Times New Roman.ttf", "Times New Roman Bold.ttf", "Times New Roman Italic.ttf",
                        "Times New Roman Bold Italic.ttf"),
    "Courier New": ("Courier New.ttf", "Courier New Bold.ttf", "Courier New Italic.ttf",
                    "Courier New Bold Italic.ttf"),
    "Tahoma": ("Tahoma.ttf", "Tahoma Bold.ttf", None, None),
    "Segoe UI": _MAC_ARIAL,
    "Calibri": _MAC_ARIAL,
}
_MAC_FALLBACK = ("Arial.ttf", "Tahoma.ttf", "Apple Symbols.ttf", "Arial Unicode.ttf")


def _platform():
    """(folders, family table, fallback files) of the system we run on."""
    if sys.platform == "darwin":
        return MAC_FONT_DIRS, _MAC_FILES, _MAC_FALLBACK
    return (FONT_DIR,), _FILES, _FALLBACK


def _path(name):
    if not name:
        return None
    paths = (os.path.join(folder, name) for folder in _platform()[0])
    return next((p for p in paths if os.path.isfile(p)), None)


def families():
    found = [f for f, files in _platform()[1].items() if _path(files[0])]
    return found or ["Arial"]


def has_italic(family):
    files = _platform()[1].get(family)
    return bool(files and _path(files[2]))


def font_key(family, bold=False, italic=False):
    """Font file for a style, or BUILTIN if nothing suitable is installed."""
    table = _platform()[1]
    files = table.get(family) or table["Arial"]
    wanted = (3, 1, 2, 0) if bold and italic else (1, 0) if bold else (2, 0) if italic else (0,)
    for i in wanted:
        path = _path(files[i])
        if path:
            return path
    return BUILTIN


@lru_cache(maxsize=64)
def font(key):
    return pymupdf.Font(BUILTIN) if key == BUILTIN else pymupdf.Font(fontfile=key)


# --- right-to-left text ---------------------------------------------------

_reshape = arabic_reshaper.ArabicReshaper({"delete_harakat": False})
_reshape_marks = arabic_reshaper.ArabicReshaper(
    {"delete_harakat": False, "ARABIC LIGATURE ALLAH": False})


def _strong(ch):
    b = unicodedata.bidirectional(ch)
    return "R" if b in ("R", "AL") else "L" if b == "L" else ""


def has_rtl(text):
    return any(_strong(c) == "R" for c in text)


def is_rtl(text):
    """Base direction: that of the first strong character."""
    for ch in text:
        s = _strong(ch)
        if s:
            return s == "R"
    return False


def is_mark(ch):
    return unicodedata.category(ch) == "Mn"


def visual(line):
    """Logical text -> shaped glyph characters in left-to-right drawing order."""
    if not has_rtl(line):
        return line
    shaper = _reshape_marks if any(is_mark(c) for c in line) else _reshape
    out = get_display(shaper.reshape(line), base_dir="R" if is_rtl(line) else "L")
    # Zero-width Arabic marks are drawn over the glyph that follows the pen, so
    # in left-to-right drawing order they have to come before their base letter.
    return re.sub(r"([\u0590-\u08ff\ufb1d-\ufefc])([\u064b-\u065f\u0670]+)", r"\2\1", out)


def plain_char(ch):
    """Presentation form -> ordinary letters; odd spaces -> space."""
    if "\ufb50" <= ch <= "\ufdff" or "\ufe80" <= ch <= "\ufefc":
        return unicodedata.normalize("NFKC", ch)
    return " " if ch in "\xa0\u2002\u2003\u2009\u202f" else ch


def logical(chars):
    """Characters in visual (left-to-right) order -> editable logical text."""
    text = "".join(chars)
    if has_rtl(text):
        rtl = sum(_strong(c) == "R" for c in text)
        ltr = sum(_strong(c) == "L" for c in text)
        text = get_display(text, base_dir="R" if rtl >= ltr else "L")
    return "".join(plain_char(c) for c in text)


def search_forms(query):
    """The ways a PDF may store the same Arabic words: plain letters, lam-alef
    and Allah ligatures read back to front, and presentation forms."""
    swapped = re.sub("(\u0644)([\u0622\u0623\u0625\u0627])", r"\2\1", query)
    swapped = swapped.replace("\u0627\u0644\u0644\u0647", "\u0647\u0644\u0644\u0627")
    return {query, swapped, _reshape.reshape(query)}


# --- layout ---------------------------------------------------------------

@dataclass(frozen=True)
class Run:
    font: str
    text: str
    x: float
    y: float  # baseline


@dataclass(frozen=True)
class Layout:
    runs: tuple
    width: float
    height: float
    ascent: float


def _runs(key, line):
    """Split a visual line into [font key, text] by glyph availability."""
    _, table, fallback = _platform()
    keys = [key] + [p for p in map(_path, fallback) if p and p != key]
    regular = next((_path(f[0]) for f in table.values() if key in map(_path, f)), None)
    if regular and regular != key:
        keys.insert(1, regular)
    out = []
    for ch in line:
        k = next((k for k in keys if font(k).has_glyph(ord(ch))), key)
        if out and out[-1][0] == k:
            out[-1][1] += ch
        else:
            out.append([k, ch])
    return out


def _width(key, logical_line, size):
    return sum(font(k).text_length(t, size) for k, t in _runs(key, visual(logical_line)))


def _wrap(key, line, size, limit):
    if _width(key, line, size) <= limit:
        return [line]
    out, cur = [], ""
    for word in re.findall(r"\S+\s*|\s+", line):
        if cur and _width(key, (cur + word).rstrip(), size) > limit:
            out.append(cur.rstrip())
            cur = ""
        while _width(key, word.rstrip(), size) > limit and len(word.rstrip()) > 1:
            n = 1
            while n < len(word) and _width(key, word[:n + 1], size) <= limit:
                n += 1
            out.append(word[:n])
            word = word[n:]
        cur += word
    out.append(cur.rstrip())
    return out


@lru_cache(maxsize=512)
def layout(text, family, bold, italic, size, align="auto", wrap=0):
    key = font_key(family, bold, italic)
    f = font(key)
    ascent = f.ascender * size
    line_h = max(1.2, f.ascender - f.descender) * size
    lines = []
    for raw in text.replace("\t", "    ").split("\n"):
        raw = "".join(c for c in raw if c >= " ")
        lines += _wrap(key, raw, size, wrap) if wrap else [raw]
    widths = [_width(key, ln, size) for ln in lines]
    total = wrap or max(max(widths), size * 0.5)
    runs = []
    for i, (ln, w) in enumerate(zip(lines, widths)):
        side = align if align != "auto" else "right" if is_rtl(ln) else "left"
        x = {"left": 0, "center": (total - w) / 2, "right": total - w}[side]
        for k, part in _runs(key, visual(ln)):
            runs.append(Run(k, part, x, ascent + i * line_h))
            x += font(k).text_length(part, size)
    return Layout(tuple(runs), total, line_h * len(lines), ascent)


def match(name, flags):
    """Closest offered (family, bold, italic) for a font found in a PDF."""
    n = name.lower()
    bold = bool(flags & 16) or any(w in n for w in ("bold", "black", "heavy", "demi"))
    italic = bool(flags & 2) or "italic" in n or "oblique" in n
    if "cour" in n or "mono" in n or "consol" in n or flags & 8:
        family = "Courier New"
    elif "tahoma" in n or "verdana" in n:
        family = "Tahoma"
    elif "segoe" in n:
        family = "Segoe UI"
    elif "calibri" in n or "carlito" in n:
        family = "Calibri"
    elif any(w in n for w in ("arial", "helv", "sans")):
        family = "Arial"
    elif any(w in n for w in ("times", "serif", "roman", "georgia", "garamond", "cambria")) or flags & 4:
        family = "Times New Roman"
    else:
        family = "Arial"
    return (family if family in families() else families()[0]), bold, italic
