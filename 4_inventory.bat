@echo off
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"
call .venv\Scripts\activate
set /p SRC=Folder of the archive COPY to list: 
python inventory.py --folder "%SRC%"
pause
