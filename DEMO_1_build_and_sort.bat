@echo off
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"
call .venv\Scripts\activate
set HS_CONFIG=config_demo.yaml
if exist output_demo rmdir /s /q output_demo
python tests\make_test_archive.py
python run_bulk.py --source test_archive
start "" "output_demo\dashboard.html"
start "" "output_demo\Structure_Preview\index.html"
pause
