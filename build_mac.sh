#!/bin/bash
# Builds "dist/Pokerface PDF.app" and dist/PokerfacePDF-macos-<arch>.zip for the
# kind of Mac it runs on (arm64 = Apple Silicon, x86_64 = Intel).
# Uses its own clean environment. Needs macOS 14+ and Python 3.12; the first run
# downloads packages. To use another Python: PYTHON=/path/to/python3 bash build_mac.sh
set -euo pipefail
cd "$(dirname "$0")"

if [ "$(uname -s)" != "Darwin" ]; then
  echo "This script only works on a Mac. On Windows use build.bat." >&2
  exit 1
fi

VENV=build/venv-mac
PY="$VENV/bin/python"
APP="dist/Pokerface PDF.app"
RUN="$APP/Contents/MacOS/Pokerface PDF"

[ -x "$PY" ] || "${PYTHON:-python3.12}" -m venv "$VENV"
"$PY" -m pip install --quiet --disable-pip-version-check -r requirements.txt
# PyMuPDF ships AI page-layout models (about 40 MB) that this program never uses.
rm -rf "$VENV"/lib/python3*/site-packages/pymupdf/layout

rm -rf "$APP" "dist/Pokerface PDF"
"$PY" -m PyInstaller --noconfirm --clean pokerface_mac.spec
rm -rf "dist/Pokerface PDF"  # the loose folder the .app was made from

echo "Checking the app..."
codesign --verify --deep "$APP"
TMP="$(mktemp -d)"
APP_PID=""
cleanup() {
  if [ -n "$APP_PID" ]; then kill "$APP_PID" 2>/dev/null || true; fi
  rm -rf "$TMP"
}
trap cleanup EXIT
"$PY" -c 'import sys, pymupdf; d = pymupdf.open(); d.new_page(width=595, height=842); d.save(sys.argv[1])' "$TMP/in.pdf"
if ! "$RUN" --self-test "$TMP/in.pdf" "$TMP/out.pdf"; then
  echo "FAILED: the app could not edit and save a PDF." >&2
  exit 1
fi
# The self-test has no window, so also check that the window starts and stays up.
"$RUN" &
APP_PID=$!
sleep 10
if ! kill -0 "$APP_PID" 2>/dev/null; then
  echo "FAILED: the app closed right after starting." >&2
  exit 1
fi

ARCH="$("$PY" -c 'import platform; print(platform.machine())')"
ZIP="dist/PokerfacePDF-macos-$ARCH.zip"
rm -f "$ZIP"
ditto -c -k --keepParent "$APP" "$ZIP"
echo
echo "Done: $APP"
echo "      $ZIP"
