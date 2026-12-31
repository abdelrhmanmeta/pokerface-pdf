# PyInstaller recipe for "Pokerface PDF.app"; used by build_mac.sh.
# Keep the module lists in step with build.bat.
import sys

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

sys.path.insert(0, SPECPATH)
from pokerface import APP_NAME, AUTHOR, VERSION

a = Analysis(
    ["main.py"],
    pathex=[SPECPATH],
    datas=[("assets/icon.png", "assets"), ("LICENSE", "."), *collect_data_files("arabic_reshaper")],
    hiddenimports=collect_submodules("fontTools.ttLib.tables") + collect_submodules("fontTools.subset"),
    excludes=["tkinter", "numpy", "onnxruntime", "networkx", "pymupdf4llm", "yaml", "psutil", "tabulate",
              "PySide6.QtNetwork", "PIL._avif"],
)
exe = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name=APP_NAME, console=False, upx=False,
          icon="assets/icon.icns")
folder = COLLECT(exe, a.binaries, a.datas, name=APP_NAME, upx=False)
app = BUNDLE(
    folder,
    name=APP_NAME + ".app",
    icon="assets/icon.icns",
    bundle_identifier="com.abdelrhmansamy.pokerfacepdf",
    version=VERSION,
    info_plist={
        "CFBundleDisplayName": APP_NAME,
        "CFBundleVersion": VERSION,
        "LSMinimumSystemVersion": "14.0",  # what the PySide6 packages are built for
        "LSApplicationCategoryType": "public.app-category.productivity",
        "NSHumanReadableCopyright": f"Developed by {AUTHOR}. AGPL-3.0.",
        "NSHighResolutionCapable": True,
        "CFBundleDocumentTypes": [{
            "CFBundleTypeName": "PDF document",
            "CFBundleTypeRole": "Editor",
            "LSItemContentTypes": ["com.adobe.pdf"],
            "LSHandlerRank": "Alternate",  # offered in "Open With", does not take over PDFs
        }],
    },
)
