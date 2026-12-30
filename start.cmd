@echo off
cd /d "%~dp0"
python crawler.py --oeffnen
if errorlevel 1 pause
