@echo off
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"
if not exist .venv (
  echo The program is not set up yet. Double-click 1_setup.bat first.
  pause
  exit /b 1
)
call .venv\Scripts\activate
echo Starting Heritage Archive... a browser window will open.
echo Keep THIS window open while you work. Close it to stop everything.
python server.py
pause
