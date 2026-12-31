"""Interface strings in English and Arabic. No GUI imports."""

STRINGS = {
    # key: (English, Arabic)
    "open": ("Open", "فتح"),
    "save": ("Save", "حفظ"),
    "save_as": ("Save As", "حفظ باسم"),
    "new_blank": ("New blank PDF", "ملف PDF فارغ"),
    "from_images": ("Images to PDF", "صور إلى PDF"),
    "quit": ("Exit", "خروج"),
    "select": ("Select", "تحديد"),
    "text": ("Text", "نص"),
    "edit_text": ("Edit Text", "تعديل النص"),
    "image": ("Image", "صورة"),
    "draw": ("Draw", "رسم"),
    "shapes": ("Shapes", "أشكال"),
    "rect": ("Rectangle", "مستطيل"),
    "ellipse": ("Ellipse", "دائرة / بيضاوي"),
    "line": ("Line", "خط"),
    "arrow": ("Arrow", "سهم"),
    "markup": ("Markup", "تمييز"),
    "highlight": ("Highlight", "تظليل"),
    "underline": ("Underline", "تسطير"),
    "strikeout": ("Strikeout", "شطب"),
    "note": ("Note", "ملاحظة"),
    "signature": ("Signature", "توقيع"),
    "whiteout": ("Whiteout", "مسح"),
    "undo": ("Undo", "تراجع"),
    "redo": ("Redo", "إعادة"),
    "zoom_in": ("Zoom in", "تكبير"),
    "zoom_out": ("Zoom out", "تصغير"),
    "fit_width": ("Fit width", "ملء العرض"),
    "fit_page": ("Fit page", "صفحة كاملة"),
    "find": ("Find", "بحث"),
    "language": ("عربي", "English"),
    "about": ("About", "حول البرنامج"),
    "menu_file": ("File", "ملف"),
    "menu_edit": ("Edit", "تحرير"),
    "menu_pages": ("Pages", "الصفحات"),
    "menu_view": ("View", "عرض"),
    "menu_help": ("Help", "مساعدة"),
    "panel_pages": ("Pages", "الصفحات"),
    "rotate_left": ("Rotate left", "تدوير لليسار"),
    "rotate_right": ("Rotate right", "تدوير لليمين"),
    "delete_pages": ("Delete pages", "حذف الصفحات"),
    "insert_blank": ("Insert blank page", "إضافة صفحة فارغة"),
    "merge": ("Merge PDFs or images…", "دمج ملفات PDF أو صور…"),
    "extract": ("Extract pages…", "استخراج صفحات…"),

    "tip_select": ("Select, move and resize what you added", "حدّد وحرّك وغيّر حجم ما أضفته"),
    "tip_text": ("Click on the page and type", "اضغط على الصفحة واكتب"),
    "tip_edit_text": ("Double-click a line of existing text to change it", "اضغط مرتين على سطر موجود لتعديله"),
    "tip_image": ("Add an image to the page", "أضف صورة إلى الصفحة"),
    "tip_draw": ("Draw freehand", "ارسم بحرية"),
    "tip_shapes": ("Drag to draw. Hold Shift for a square, circle or straight line",
                   "اسحب للرسم. اضغط Shift لمربع أو دائرة أو خط مستقيم"),
    "tip_markup": ("Drag over text to mark it", "اسحب فوق النص لتمييزه"),
    "tip_note": ("Click where the note should go", "اضغط في مكان الملاحظة"),
    "tip_signature": ("Draw a signature or use a picture of one", "ارسم توقيعك أو استخدم صورة له"),
    "tip_whiteout": ("Drag over an area to erase what is under it", "اسحب فوق أي منطقة لمسح ما تحتها"),

    "font": ("Font", "الخط"),
    "size": ("Size", "الحجم"),
    "bold": ("Bold", "عريض"),
    "italic": ("Italic", "مائل"),
    "no_italic": ("This font has no italic style", "هذا الخط ليس له شكل مائل"),
    "align": ("Alignment", "المحاذاة"),
    "align_auto": ("Automatic", "تلقائي"),
    "align_left": ("Left", "يسار"),
    "align_center": ("Centre", "وسط"),
    "align_right": ("Right", "يمين"),
    "color": ("Colour", "اللون"),
    "fill": ("Fill", "التعبئة"),
    "no_fill": ("No fill", "بدون تعبئة"),
    "more_colors": ("More colours…", "ألوان أخرى…"),
    "stroke": ("Width", "السُمك"),
    "to_front": ("Bring to front", "إحضار للأمام"),
    "to_back": ("Send to back", "إرسال للخلف"),
    "delete": ("Delete", "حذف"),
    "copy": ("Copy", "نسخ"),
    "paste": ("Paste", "لصق"),
    "duplicate": ("Duplicate", "تكرار"),
    "edit": ("Edit", "تعديل"),

    "find_hint": ("Find in document…", "ابحث في الملف…"),
    "find_none": ("No results", "لا توجد نتائج"),
    "next": ("Next", "التالي"),
    "previous": ("Previous", "السابق"),
    "close": ("Close", "إغلاق"),
    "page_of": ("Page {0} of {1}", "صفحة {0} من {1}"),
    "untitled": ("Untitled", "بدون اسم"),

    "welcome_sub": ("Free, portable PDF editor", "محرر PDF مجاني ومحمول"),
    "welcome_open": ("Open a PDF", "افتح ملف PDF"),
    "welcome_drop": ("or drop a file here", "أو اسحب ملفًا إلى هنا"),
    "by": ("Developed by {0}", "تطوير {0}"),
    "about_text": ("Free and open source software (AGPL-3.0).\nBuilt with PyMuPDF and Qt.",
                   "برنامج مجاني ومفتوح المصدر (AGPL-3.0).\nمبني باستخدام PyMuPDF و Qt."),
    "version": ("Version {0}", "الإصدار {0}"),

    "ok": ("OK", "موافق"),
    "cancel": ("Cancel", "إلغاء"),
    "unsaved_title": ("Unsaved changes", "تغييرات غير محفوظة"),
    "unsaved": ("Save your changes to “{0}” first?", "هل تريد حفظ التغييرات في «{0}» أولًا؟"),
    "dont_save": ("Don't save", "بدون حفظ"),
    "first_save": ("Keep the original file unchanged?", "هل تريد إبقاء الملف الأصلي كما هو؟"),
    "first_save_info": ("“Save as a copy” writes a new file. “Overwrite original” replaces “{0}”.",
                        "«حفظ كنسخة» ينشئ ملفًا جديدًا. «استبدال الأصل» يكتب فوق «{0}»."),
    "save_copy": ("Save as a copy…", "حفظ كنسخة…"),
    "overwrite": ("Overwrite original", "استبدال الأصل"),
    "saved": ("Saved: {0}", "تم الحفظ: {0}"),
    "edited_suffix": ("edited", "معدّل"),
    "extracted_suffix": ("pages", "صفحات"),
    "merged": ("{0} pages added at the end. Drag them in the page panel to reorder.",
               "تمت إضافة {0} صفحة في النهاية. اسحبها في لوحة الصفحات لإعادة الترتيب."),
    "extract_title": ("Extract pages", "استخراج صفحات"),
    "extract_label": ("Pages to put in a new PDF, e.g. 1-3, 5", "الصفحات المطلوبة في ملف جديد، مثال: 1-3, 5"),
    "note_title": ("Sticky note", "ملاحظة لاصقة"),
    "sig_title": ("Signature", "التوقيع"),
    "sig_hint": ("Sign here with the mouse or a pen", "وقّع هنا بالماوس أو القلم"),
    "sig_clear": ("Clear", "مسح"),
    "sig_image": ("Use an image…", "استخدم صورة…"),
    "sig_clean": ("Remove the paper background from the image", "إزالة خلفية الورقة من الصورة"),
    "sig_insert": ("Insert", "إدراج"),
    "password_title": ("Protected PDF", "ملف محمي"),
    "password_open": ("This PDF needs a password to open.\nThe copy you save will not be protected.",
                      "هذا الملف يحتاج كلمة مرور لفتحه.\nالنسخة التي ستحفظها لن تكون محمية."),
    "password_owner": ("The owner of this PDF does not allow changes.\n"
                       "Enter the owner password to edit it. The copy you save will not be protected.",
                       "صاحب هذا الملف لا يسمح بالتعديل.\n"
                       "أدخل كلمة مرور المالك لتعديله. النسخة التي ستحفظها لن تكون محمية."),
    "no_text_here": ("No editable text here. It may be part of an image: use Whiteout, then Text.",
                     "لا يوجد نص قابل للتعديل هنا. قد يكون جزءًا من صورة: استخدم «مسح» ثم «نص»."),

    "error": ("Something went wrong", "حدث خطأ"),
    "err_open": ("This file could not be opened.", "تعذّر فتح هذا الملف."),
    "err_save": ("The file could not be saved. It may be open in another program, or the folder is read-only.",
                 "تعذّر حفظ الملف. قد يكون مفتوحًا في برنامج آخر أو المجلد للقراءة فقط."),
    "err_image": ("This image could not be read.", "تعذّرت قراءة هذه الصورة."),
    "err_range": ("Check the page numbers.", "راجع أرقام الصفحات."),
    "err_last_page": ("A PDF needs at least one page.", "يجب أن يحتوي الملف على صفحة واحدة على الأقل."),

    "filter_pdf": ("PDF files", "ملفات PDF"),
    "filter_images": ("Images", "صور"),
    "filter_any": ("PDF files and images", "ملفات PDF وصور"),
}

_lang = "en"


def set_language(lang):
    global _lang
    _lang = "ar" if lang == "ar" else "en"


def language():
    return _lang


def rtl():
    return _lang == "ar"


def tr(key, *args):
    text = STRINGS[key][1 if _lang == "ar" else 0]
    return text.format(*args) if args else text
