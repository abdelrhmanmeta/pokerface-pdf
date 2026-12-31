@echo off
rem Builds dist\PokerfacePDF.exe (one portable file).
rem Uses its own clean environment, so nothing else installed on this computer
rem ends up inside the program. Needs Python 3.12; the first run downloads packages.
cd /d "%~dp0"
if not exist build\venv\Scripts\python.exe python -m venv build\venv
if errorlevel 1 exit /b 1
build\venv\Scripts\python.exe -m pip install --quiet --disable-pip-version-check -r requirements.txt
if errorlevel 1 exit /b 1
rem PyMuPDF ships AI page-layout models (about 40 MB) that this program never uses.
if exist build\venv\Lib\site-packages\pymupdf\layout rmdir /s /q build\venv\Lib\site-packages\pymupdf\layout
build\venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --onefile --windowed ^
  --name PokerfacePDF ^
  --icon assets\icon.ico ^
  --add-data "assets\icon.ico;assets" ^
  --add-data "LICENSE;." ^
  --collect-submodules fontTools.ttLib.tables ^
  --collect-submodules fontTools.subset ^
  --collect-data arabic_reshaper ^
  --exclude-module tkinter ^
  --exclude-module numpy ^
  --exclude-module onnxruntime ^
  --exclude-module networkx ^
  --exclude-module pymupdf4llm ^
  --exclude-module yaml ^
  --exclude-module psutil ^
  --exclude-module tabulate ^
  --exclude-module PySide6.QtNetwork ^
  --exclude-module PIL._avif ^
  main.py
if errorlevel 1 exit /b 1
echo.
echo Done: dist\PokerfacePDF.exe
