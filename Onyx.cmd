@echo off
rem Run Onyx with a console window (to see what it hears and type commands).
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (".venv\Scripts\python.exe" main.py %*) else (python main.py %*)
