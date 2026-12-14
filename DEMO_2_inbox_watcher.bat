@echo off
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"
call .venv\Scripts\activate
set HS_CONFIG=config_demo.yaml
echo Drop files or folders into output_demo\Inbox
python watch.py
