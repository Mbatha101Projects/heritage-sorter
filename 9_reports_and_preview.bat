@echo off
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"
call .venv\Scripts\activate
python generate_report.py
python structure_preview.py
python sites_export.py
start "" "output\dashboard.html"
start "" "output\Structure_Preview\index.html"
pause
