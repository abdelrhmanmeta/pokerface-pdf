"""Pokerface PDF - free portable PDF editor. Developed by Abdelrhman Samy. AGPL-3.0."""
import os
import sys
import traceback

# A windowed program has no console; libraries still expect something to print to.
for _name in ("stdout", "stderr"):
    if getattr(sys, _name) is None:
        setattr(sys, _name, open(os.devnull, "w", encoding="utf-8"))


def self_test(source, target):
    """`PokerfacePDF.exe --self-test in.pdf out.pdf`: check that the packaged
    program can really edit and save. The exit code says whether it worked."""
    from pokerface.engine import Engine
    from pokerface.objects import TextObj
    e = Engine()
    e.open(source)
    e.add_object(0, TextObj(60, 700, "Self test اختبار ذاتي"))
    e.save(target)
    e.open(target)
    size = os.path.getsize(target) - os.path.getsize(source)
    return 0 if e.search("Self test") and e.search("اختبار") and size < 200_000 else 1


def main():
    if len(sys.argv) == 4 and sys.argv[1] == "--self-test":
        try:
            return self_test(*sys.argv[2:])
        except Exception:
            traceback.print_exc()
            return 2

    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QMessageBox

    from pokerface import APP_NAME, VERSION
    from pokerface.i18n import tr
    from pokerface.ui.app import App, prepare_mac
    from pokerface.ui.main_window import MainWindow, apply_theme

    if sys.platform == "win32":  # own taskbar icon when run from source
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("PokerfacePDF")
    elif sys.platform == "darwin":
        prepare_mac()
    app = App(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(VERSION)
    apply_theme(app)
    window = MainWindow()

    def crashed(kind, value, tb):
        """Keep running, so the user can still save, and say what happened."""
        traceback.print_exception(kind, value, tb)
        QMessageBox.critical(window, APP_NAME, f"{tr('error')}\n\n{kind.__name__}: {value}")
    sys.excepthook = crashed

    window.show()
    app.window = window
    if len(sys.argv) > 1:
        QTimer.singleShot(0, lambda: window.take_files([os.path.abspath(sys.argv[1])]))
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
