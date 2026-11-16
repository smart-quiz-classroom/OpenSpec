@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Please run setup.cmd first.
  exit /b 1
)
if not defined GOOGLE_APPLICATION_CREDENTIALS if exist ".local\google-credentials-path.txt" set /p "GOOGLE_APPLICATION_CREDENTIALS="<".local\google-credentials-path.txt"
".venv\Scripts\python.exe" manage.py runserver 127.0.0.1:8000 --noreload
