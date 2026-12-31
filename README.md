# Pokerface PDF

A free, portable PDF editor for Windows. One file, `PokerfacePDF.exe`: no installation, no account, works offline.

Developed by **Abdelrhman Samy**. Open source under the AGPL-3.0 (see `LICENSE`).

## What it does

- **Add** text (Arabic and English), images, signatures, freehand drawing, shapes, arrows, highlight / underline /
  strikeout and sticky notes. Everything you add can be moved, resized, restyled and deleted until you close the file.
- **Edit existing text**: choose *Edit Text* and double-click a line.
- **Whiteout** any area. When you save, the text and image pixels under it are really removed from the file.
- **Pages**: drag to reorder, rotate, delete, insert blank, merge PDFs or images, extract pages, images to PDF.
- Undo/redo for everything, search, English and Arabic interface.

Your original file is only replaced if you choose *Overwrite original*.

### Limits

- Editing replaces one line at a time; it does not re-flow paragraphs. Text inside scanned pages is a picture: use
  *Whiteout* and then *Text*. Diagonal text cannot be edited, horizontal and vertical text can.
- After you save, close and open a file again, what you added earlier is part of the page.
- Whiteout covers vector drawings that are only partly inside the area; it does not cut them.
- No OCR, form filling or password protection. A password-protected PDF can be opened with its password; the saved
  copy is not protected.

## Shortcuts

| Keys | Action |
|---|---|
| Ctrl+O / Ctrl+S / Ctrl+Shift+S | Open / Save / Save As |
| Ctrl+Z / Ctrl+Y | Undo / Redo |
| Ctrl+F | Find |
| Ctrl+wheel, Ctrl+0, Ctrl+9 | Zoom, fit width, fit page |
| Delete, arrows, Ctrl+C / V / D | Delete, nudge, copy / paste / duplicate the selected object |
| Ctrl+Enter / Esc | Finish / cancel typing |

## Run from source

Python 3.12 on Windows:

    python -m pip install -r requirements.txt
    python main.py [file.pdf]

Tests: `python -m pytest tests`

## Build the exe

Run `build.bat`; the result is `dist\PokerfacePDF.exe`.

If you give the exe to other people, the AGPL requires that they can also get this source code.

## بالعربي

**Pokerface PDF** برنامج مجاني ومفتوح المصدر لتعديل ملفات PDF على ويندوز، ملف واحد `PokerfacePDF.exe` يعمل بدون تثبيت
وبدون إنترنت. تطوير **Abdelrhman Samy**.

- أضف نصوصًا عربية وإنجليزية وصورًا وتوقيعًا ورسمًا وأشكالًا وتظليلًا وملاحظات.
- لتعديل نص موجود: اختر «تعديل النص» ثم اضغط مرتين على السطر.
- «مسح» يزيل ما تحت المنطقة من الملف نفسه عند الحفظ.
- رتّب الصفحات بالسحب، ودوّرها واحذفها وادمج ملفات واستخرج صفحات وحوّل الصور إلى PDF.
- لتغيير لغة الواجهة اضغط زر «عربي» في شريط الأدوات.

للتشغيل من المصدر: `python main.py`، ولبناء ملف exe شغّل `build.bat`.
