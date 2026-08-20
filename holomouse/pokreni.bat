@echo off
cd /d "%~dp0"
python holomouse.py
if errorlevel 1 pause
