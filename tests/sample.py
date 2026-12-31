"""Builds the sample files the tests use."""
import io

import pymupdf
from PIL import Image, ImageDraw


def png(size=(200, 100), color="#3366cc"):
    img = Image.new("RGB", size, color)
    ImageDraw.Draw(img).polygon([(0, 0), (60, 0), (0, 60)], fill="yellow")
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


def make_pdf(path, pages=4):
    doc = pymupdf.open()
    for n in range(1, pages + 1):
        page = doc.new_page(width=595, height=842)
        page.insert_text((60, 80), f"Page number {n}", fontsize=24, fontname="hebo")
        for k in range(20):
            page.insert_text((60, 120 + k * 13), f"Line {k} on page {n}: the quick brown fox jumps over the lazy dog.",
                             fontsize=11, fontname="tiro", color=(0.1, 0.1, 0.4))
        page.draw_rect((60, 420, 300, 520), color=(0, 0.5, 0.3), fill=(0.9, 1, 0.9))
        page.insert_text((70, 470), "Secret 12345", fontsize=16)
        page.insert_image((320, 420, 520, 520), stream=png())
    doc.set_toc([[1, f"Chapter {n}", n] for n in range(1, pages + 1)])
    doc.save(path)
    doc.close()
    return str(path)
