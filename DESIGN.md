# Pokerface PDF — Design (approved 2026-12-31)

**What:** a free, portable (no install, single `PokerfacePDF.exe`) Windows desktop PDF editor.
**Author shown in the app:** Abdelrhman Samy. **License:** AGPL-3.0 (open source, because PyMuPDF is AGPL).

## Approaches considered
1. **Python + PySide6 + PyMuPDF, packaged with PyInstaller (chosen).** Real editing of existing PDF content (redact + rewrite), ~60 MB exe. Requires open source (AGPL).
2. Electron + pdf.js + pdf-lib. Permissive licenses, but cannot really edit existing text; ~150 MB.
3. C#/WPF + PDFium. .NET SDK is not on this machine; free libraries for content editing are weak.

## What the user sees
One window: toolbar on top, page thumbnails on the left, current page(s) in the centre, status bar.

Toolbar: Open, Save, Save As | Select, Text, Edit Text, Image, Draw, Shapes (rect/ellipse/line/arrow),
Highlight/Underline/Strikeout, Note, Signature, Whiteout/Erase | Undo, Redo | Zoom | Find | Language | About.

## Features
- **Add:** text (font, size, colour, bold/italic; Arabic + English), images, signature (drawn or from image),
  freehand pen, rectangle/ellipse/line/arrow (stroke colour, width, optional fill), highlight/underline/strikeout
  over existing text, sticky notes.
- **Edit existing:** double-click a line of existing text to change it (old line is removed from the PDF, new
  text is placed at the same spot with the closest font/size/colour and stays movable); whiteout/erase any area;
  move, resize, restyle, delete any added object.
- **Pages:** reorder by drag in the thumbnail panel, delete, rotate, insert blank page, merge other PDFs,
  extract pages to a new PDF, images → PDF.
- **General:** undo/redo for everything, text search, Save never touches the original unless the user chooses
  Save (Save As is the default suggestion on first save), unsaved-changes prompt, About dialog with app name and
  author, UI in English with an Arabic toggle (RTL layout), drag-and-drop a PDF onto the window, open a PDF
  passed on the command line.

## Not in this version
OCR, form filling, password protection.

## Known limit
Editing existing text replaces a line; it does not reflow whole paragraphs (a limit of the PDF format).

## Deliverables
`workspace/dev/pokerface-pdf/` — source, `requirements.txt`, `build.bat`, `README.md`, `LICENSE`,
tests, and `dist/PokerfacePDF.exe`.
