@echo off
cd /d "%~dp0"
if exist "output\PAUSE" del "output\PAUSE"
echo Sorting continues.
timeout /t 3 >nul
