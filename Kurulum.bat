@echo off
title Finans Studio Kurulum
cd /d "%~dp0"

rem Once "py" baslaticisini dene, yoksa "python" komutunu
call :calistir && goto :eof

echo.
echo  Python bulunamadi. En yeni Python surumu bulunup kuruluyor (sadece bu kullanici icin)...
echo.
winget --version >nul 2>&1 || goto :elle
rem winget'teki Python.Python.3.X paketlerinin en yenisini bul (sabit surum yazili degil)
set "PYMINOR="
for /f "usebackq delims=" %%v in (`powershell -NoProfile -Command "$m = winget search --id Python.Python.3. --source winget --accept-source-agreements | Select-String -AllMatches 'Python\.Python\.3\.(\d+)' | ForEach-Object { $_.Matches } | ForEach-Object { [int]$_.Groups[1].Value } | Measure-Object -Maximum; $m.Maximum"`) do set "PYMINOR=%%v"
if not defined PYMINOR goto :elle
echo  Kurulacak surum: Python 3.%PYMINOR%
winget install -e --id Python.Python.3.%PYMINOR% --scope user --silent --accept-package-agreements --accept-source-agreements
rem Yeni kurulan Python bu pencerenin PATH'inde henuz yok, bilinen yerinden calistir
set "PYDIR=%LOCALAPPDATA%\Programs\Python\Python3%PYMINOR%"
if exist "%PYDIR%\python.exe" (
    set "PATH=%PYDIR%;%PYDIR%\Scripts;%PATH%"
    "%PYDIR%\python.exe" kurulum.py --python Python.Python.3.%PYMINOR%
    goto :eof
)
call :calistir && goto :eof

:elle
echo.
echo  Python otomatik kurulamadi.
echo.
echo  1) Acilan sayfadan en yeni Python'u indirip kur.
echo     Kurulumun ilk ekraninda "Add python.exe to PATH" kutusunu isaretle.
echo  2) Sonra bu Kurulum.bat dosyasini tekrar cift tikla.
echo.
start "" "https://www.python.org/downloads/windows/"
pause
goto :eof

:calistir
py -3 --version >nul 2>&1 && ( py -3 kurulum.py & exit /b 0 )
python --version >nul 2>&1 && ( python kurulum.py & exit /b 0 )
exit /b 1
