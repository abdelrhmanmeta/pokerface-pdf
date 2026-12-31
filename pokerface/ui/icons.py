"""Toolbar icons as inline SVG (24x24 outlines), and the application icon."""
import os
import sys

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

_SVG = {
    "open": '<path d="M3 18V6h6l2 2.5h9V11"/><path d="M3 18.5 6 11h16l-3 7.5z"/>',
    "save": '<path d="M4 4h13l3 3v13H4z"/><path d="M8 4v5h8V4M7.5 20v-7h9v7"/>',
    "save_as": '<path d="M12 20H4V4h13l3 3v4"/><path d="M8 4v5h8V4M7.5 20v-7H12"/><path d="m15 21 .6-2.6 4.4-4.4 2 2-4.4 4.4z"/>',
    "select": '<path d="M6 3.5 18.5 13l-5.8.9 3.2 5.9-2.4 1.2-3.1-6L6 19z"/>',
    "text": '<path d="M5 7V4.5h14V7M12 4.5v15M9 19.500h6"/>',
    "edit_text": '<path d="M3.500 7V5h11v2M9 5v13M7 18h4"/><path d="m13 20.500.8-3.300 5.700-5.700 2.500 2.500-5.700 5.700z"/>',
    "image": '<rect x="3.500" y="5" width="17" height="14" rx="2"/><circle cx="8.500" cy="10" r="1.600"/><path d="m4 17 5-4 3.500 3 3.500-3.500 4.500 4"/>',
    "draw": '<path d="M3 20c3-1 2.500-6 6-6s1.500 5 5 4 2.500-4 7-4"/><path d="m10 11 1-3 7-5.500 1.500 2-6.500 6z"/>',
    "rect": '<rect x="4" y="6" width="16" height="12"/>',
    "ellipse": '<ellipse cx="12" cy="12" rx="8.500" ry="6.500"/>',
    "line": '<path d="M5 19 19 5"/>',
    "arrow": '<path d="M5 19 18.500 5.500M10.500 5H19v8.500"/>',
    "highlight": '<path d="M4 20.500h16" stroke="#f5c400" stroke-width="3.500"/><path d="m8 13 7.500-9 4 3.500-7.500 9H8z"/>',
    "underline": '<path d="M7 4v7a5 5 0 0 0 10 0V4"/><path d="M5 20h14" stroke="#0e7a5f"/>',
    "strikeout": '<path d="M16.500 7.500C16 5.500 14.300 4.500 12 4.500c-2.600 0-4.500 1.300-4.500 3.500 0 4.500 9.500 3 9.500 7.500 0 2.500-2 4-5 4-2.700 0-4.700-1.200-5-3.500"/><path d="M3.500 12h17" stroke="#d32f2f"/>',
    "note": '<path d="M4 4.500h16v11l-4.500 4.500H4z"/><path d="M20 15.500h-4.500V20M8 9h8M8 12.500h5"/>',
    "signature": '<path d="M3 16c4-2 7-11 4.800-11.500C5 4 5 15 8 15.500c2 .3 2.500-4 4-4 1.300 0 .3 3.500 2 3.500 1.400 0 1.600-2 3-2 1.100 0 1 1.500 4 1.500"/><path d="M4 20h16"/>',
    "whiteout": '<path d="m8.500 19.500-5-5L13 5l7 7-7.500 7.500z"/><path d="m8.500 9.500 7 7M8 19.500h12"/>',
    "undo": '<path d="M8 5 4 9l4 4"/><path d="M4 9h10a5.500 5.500 0 0 1 0 11H9"/>',
    "redo": '<path d="m16 5 4 4-4 4"/><path d="M20 9H10a5.500 5.500 0 0 0 0 11h5"/>',
    "zoom_in": '<circle cx="10.500" cy="10.500" r="6.500"/><path d="m15.500 15.500 5 5M10.500 7.500v6M7.500 10.500h6"/>',
    "zoom_out": '<circle cx="10.500" cy="10.500" r="6.500"/><path d="m15.500 15.500 5 5M7.500 10.500h6"/>',
    "find": '<circle cx="10.500" cy="10.500" r="6.500"/><path d="m15.500 15.500 5 5"/>',
    "language": '<circle cx="12" cy="12" r="8.500"/><path d="M3.500 12h17M12 3.500c5 5 5 12 0 17M12 3.500c-5 5-5 12 0 17"/>',
    "about": '<circle cx="12" cy="12" r="8.500"/><path d="M12 11v5.500M12 7.500v.6"/>',
    "rotate_left": '<path d="M4.500 5v5h5"/><path d="M5 10a8 8 0 1 1-1 4"/>',
    "rotate_right": '<path d="M19.500 5v5h-5"/><path d="M19 10a8 8 0 1 0 1 4"/>',
    "delete": '<path d="M4.500 7h15M9.500 7V4.500h5V7M6.500 7l1 13h9l1-13M10 10.500v6M14 10.500v6"/>',
    "insert_blank": '<path d="M18 11V8l-4.500-4.500H5v17h7"/><path d="M13.500 3.500V8H18M17.500 14v7M14 17.500h7"/>',
    "merge": '<rect x="3.500" y="3.500" width="9" height="12"/><path d="M15.500 8.500h5v12h-9v-2.500"/>',
    "extract": '<path d="M12 20.500H4.500v-17H13l4.500 4.500v3"/><path d="M12 15.500h9M17.500 12l3.500 3.500-3.500 3.500"/>',
    "bold": '<path d="M7.500 5h5.500a3.300 3.300 0 0 1 0 7H7.500zM7.500 12H14a3.500 3.500 0 0 1 0 7H7.500z" stroke-width="2.400"/>',
    "italic": '<path d="M10 5h7M7 19h7M13.500 5l-3 14"/>',
    "align_auto": '<path d="M4 6h16M4 10.500h16M4 15h16M4 19.500h16"/>',
    "align_left": '<path d="M4 6h16M4 10.500h10M4 15h16M4 19.500h8"/>',
    "align_center": '<path d="M4 6h16M7 10.500h10M4 15h16M8 19.500h8"/>',
    "align_right": '<path d="M4 6h16M10 10.500h10M4 15h16M12 19.500h8"/>',
    "next": '<path d="m6 9 6 6 6-6"/>',
    "previous": '<path d="m6 15 6-6 6 6"/>',
    "close": '<path d="m6.500 6.500 11 11M17.500 6.500l-11 11"/>',
}


def _pixmap(name, size, color):
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
           f'stroke-width="1.700" stroke-linecap="round" stroke-linejoin="round">{_SVG[name]}</svg>')
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(0, 0, size, size))
    p.end()
    return pm


def icon(name):
    out = QIcon()
    for size in (24, 48):
        out.addPixmap(_pixmap(name, size, "#33414e"), QIcon.Normal)
        out.addPixmap(_pixmap(name, size, "#b4bcc4"), QIcon.Disabled)
    return out


def app_icon():
    base = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return QIcon(os.path.join(base, "assets", "icon.ico" if sys.platform == "win32" else "icon.png"))


def logo(size):
    """The app picture for use inside a window, sharp on high-DPI screens."""
    pm = app_icon().pixmap(QSize(256, 256), 1.0)
    pm = pm.scaled(size * 2, size * 2, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    pm.setDevicePixelRatio(2)
    return pm
