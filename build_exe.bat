@echo off
rem Builds FontFetch.exe (a normal Windows program) into the "dist\FontFetch" folder.
setlocal
cd /d "%~dp0"
call make_env.bat
if errorlevel 1 (
  pause
  exit /b 1
)
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -r requirements.txt pyinstaller
.venv\Scripts\python.exe -m PyInstaller --noconfirm --windowed --name FontFetch --exclude-module pkg_resources --add-data "fontfetch\data;fontfetch\data" run.py
echo Done. Open dist\FontFetch\FontFetch.exe
pause
