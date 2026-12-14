@echo off
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"
call .venv\Scripts\activate
python fix_unknown_districts.py
echo.
set /p A=Move these sites now? (y/n): 
if /i "%A"=="y" python fix_unknown_districts.py --apply
pause
