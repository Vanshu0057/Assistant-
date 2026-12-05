@echo off
title Chehak Voice Assistant
cd /d "%~dp0"
echo Starting Chehak Voice Assistant + Control Center...
"%~dp0.venv\Scripts\python.exe" main.py --ui %*
pause
