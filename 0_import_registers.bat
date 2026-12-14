@echo off
setlocal enabledelayedexpansion
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"
call .venv\Scripts\activate
echo Importing every register file in the "registers" folder (Excel / CSV / PDF)...
set FIRST=--fresh
for %%f in ("registers\*.xlsx" "registers\*.xls" "registers\*.csv" "registers\*.pdf") do (
  echo.
  echo === %%~nxf ===
  python import_register.py "%%f" !FIRST!
  set FIRST=
)
echo.
echo Done. The register is in data\sites.csv
pause
