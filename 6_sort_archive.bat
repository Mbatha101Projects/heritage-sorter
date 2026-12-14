@echo off
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"
call .venv\Scripts\activate
set /p SRC=Folder to sort (a COPY of the archive): 
python run_bulk.py --source "%SRC%"
pause
