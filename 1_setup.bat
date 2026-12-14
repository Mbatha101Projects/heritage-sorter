@echo off
setlocal enabledelayedexpansion
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"
echo ============================================================
echo   Heritage Sorter - one-time setup (needs internet, 20-40 min)
echo ============================================================
echo.

rem ---- 1. Python ----
set PY=python
py -3.12 --version >nul 2>&1 && set PY=py -3.12
%PY% --version >nul 2>&1
if errorlevel 1 (
  echo [X] Python is not installed. Install Python 3.12 from python.org
  echo     and TICK "Add python.exe to PATH" on the first screen. Then run this file again.
  pause & exit /b 1
)
echo [1/6] Python found:
%PY% --version

rem ---- 2. Program environment ----
echo [2/6] Creating the program environment...
if not exist .venv %PY% -m venv .venv
call .venv\Scripts\activate
python -m pip install --upgrade pip -q

rem ---- 3. Libraries ----
echo [3/6] Installing libraries (a few minutes)...
pip install -r requirements.txt -q
if errorlevel 1 ( echo [X] Library install failed - check the internet and run again. & pause & exit /b 1 )

rem ---- 4. OCR for scans ----
echo [4/6] Installing OCR for scanned documents (large download)...
python -c "import paddleocr" >nul 2>&1
if errorlevel 1 (
  python -m pip install paddlepaddle==3.2.0 -i https://www.paddlepaddle.org.cn/packages/stable/cpu/ -q
  python -m pip install paddleocr -q
)

rem ---- 5. Local AI model ----
echo [5/6] Local AI (Ollama)...
where ollama >nul 2>&1
if errorlevel 1 (
  echo [!] Ollama is not installed. Install it from ollama.com, then run this file again.
  echo     The program still works without it, but less accurately.
) else (
  for /f %%m in ('python tools_setup_helper.py model') do set MODEL=%%m
  echo     Downloading AI model !MODEL! for this computer, about 3-6 GB...
  ollama pull !MODEL!
)

rem ---- 6. Check ----
echo [6/6] Checking optional tools and running the self-test...
python tools_setup_helper.py check
python tests\run_tests.py
echo.
echo ============================================================
echo   Setup finished. If the last line says "44/44 checks passed",
echo   everything works. Then double-click Start_Heritage_Archive.bat
echo ============================================================
pause
