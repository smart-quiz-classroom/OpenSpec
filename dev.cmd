@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Please run setup.cmd first.
  exit /b 1
)
".venv\Scripts\python.exe" manage.py runserver 127.0.0.1:8000 --noreload
