@echo off
chcp 65001 >nul
title Finans Studio Kurulum
cd /d "%~dp0"

set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (where python >nul 2>nul && set "PY=python")
if not defined PY (
  echo Python bulunamadi. https://www.python.org/downloads/ adresinden Python 3.11 veya ustunu kur.
  echo Kurulumda "Add python.exe to PATH" kutusunu isaretle, sonra bu dosyayi tekrar calistir.
  pause
  exit /b 1
)

echo [1/4] Sanal ortam hazirlaniyor...
if not exist ".venv\Scripts\python.exe" %PY% -m venv .venv || goto :hata

echo [2/4] Paketler yukleniyor (ilk seferde birkac dakika surebilir)...
".venv\Scripts\python.exe" -m pip install --upgrade pip -q
".venv\Scripts\python.exe" -m pip install -r requirements.txt -q || goto :hata

echo [3/4] Masaustu kisayolu olusturuluyor...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\Finans Studio.lnk');$s.TargetPath='%~dp0.venv\Scripts\pythonw.exe';$s.Arguments='\"%~dp0run.py\"';$s.WorkingDirectory='%~dp0';$s.Save()"

echo [4/4] Baslatiliyor...
start "" ".venv\Scripts\pythonw.exe" "%~dp0run.py"
echo.
echo Kurulum tamam. Bundan sonra masaustundeki "Finans Studio" kisayolunu kullan.
pause
exit /b 0

:hata
echo.
echo Bir hata oldu. Ekrandaki mesajin fotografini Claude'a gonder.
pause
exit /b 1
