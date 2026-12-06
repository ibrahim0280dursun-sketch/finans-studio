@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Once kur.bat dosyasini calistir.
  pause
  exit /b 1
)
rem Hata ayiklama icin konsollu baslatir; normal kullanimda masaustu kisayolunu kullan.
".venv\Scripts\python.exe" run.py
pause
