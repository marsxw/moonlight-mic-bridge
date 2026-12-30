@echo off
setlocal
cd /d "%~dp0"
py -3.14 -m venv .venv || exit /b 1
.venv\Scripts\python.exe -m pip install -r requirements-windows.txt || exit /b 1
.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --windowed --onefile --name MoonlightMicBridge --additional-hooks-dir hooks windows.py || exit /b 1
echo Built dist\MoonlightMicBridge.exe
