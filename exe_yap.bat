@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Once kur.bat dosyasini calistir.
  pause
  exit /b 1
)
echo Tek klasorluk .exe surumu hazirlaniyor (Python kurulu olmayan arkadaslar icin)...
".venv\Scripts\python.exe" -m pip install pyinstaller -q || goto :hata
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --windowed --name FinansStudio ^
  --collect-submodules keyring --hidden-import win32ctypes.core run.py || goto :hata
powershell -NoProfile -Command "Compress-Archive -Force -Path 'dist\FinansStudio\*' -DestinationPath 'dist\FinansStudio-windows.zip'"
echo.
echo Hazir: dist\FinansStudio-windows.zip  (icindeki FinansStudio.exe ile calisir)
pause
exit /b 0
:hata
echo Bir hata oldu.
pause
exit /b 1
