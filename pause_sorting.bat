@echo off
cd /d "%~dp0"
if not exist output mkdir output
type nul > "output\PAUSE"
echo Sorting will PAUSE after the file it is working on now.
echo Run resume_sorting.bat to continue.
timeout /t 4 >nul
