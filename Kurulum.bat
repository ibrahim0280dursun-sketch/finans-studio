@echo off
title Finans Studio Kurulum
cd /d "%~dp0"

rem Zip'in icinden cift tiklaninca Windows yalnizca bu dosyayi cikarir: digerleri yanimizda olmaz
if not exist "kurulum.py" goto :zip
if not exist "app\__init__.py" goto :zip

rem Python yoksa kurulacak surum: kurulum.py icindeki EN_YENI ile ayni olmali (paketlerin destekledigi en yeni surum)
set "PYMINOR=15"
set "PYDIR=%LOCALAPPDATA%\Programs\Python\Python3%PYMINOR%"

rem Once "py" baslaticisini dene, yoksa "python" komutunu, yoksa bilinen yerini
call :calistir && goto :eof

echo.
echo  Uygun bir Python bulunamadi. Python 3.%PYMINOR% kuruluyor (sadece bu kullanici icin)...
echo.
winget --version >nul 2>&1 || goto :elle
winget install -e --id Python.Python.3.%PYMINOR% --scope user --silent --accept-package-agreements --accept-source-agreements
rem Yeni kurulan Python bu pencerenin PATH'inde henuz yok, bilinen yerinden calistir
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
echo  1) Acilan sayfadan Python 3.%PYMINOR% surumunu (64 bit) indirip kur.
echo     Kurulumun ilk ekraninda "Add python.exe to PATH" kutusunu isaretle.
echo  2) Sonra bu Kurulum.bat dosyasini tekrar cift tikla.
echo.
start "" "https://www.python.org/downloads/windows/"
pause
goto :eof

:zip
echo.
echo  Once zip'i bir klasore cikar:
echo.
echo  1) Indirdigin zip dosyasina sag tikla, "Tumunu ayikla" de.
echo  2) Acilan klasordeki Kurulum.bat dosyasina cift tikla.
echo.
pause
goto :eof

rem --uygun: bu Python kurulum icin uygun mu (surum, 64 bit)
:calistir
py -3 kurulum.py --uygun >nul 2>&1 && ( py -3 kurulum.py & exit /b 0 )
python kurulum.py --uygun >nul 2>&1 && ( python kurulum.py & exit /b 0 )
if exist "%PYDIR%\python.exe" "%PYDIR%\python.exe" kurulum.py --uygun >nul 2>&1 && ( "%PYDIR%\python.exe" kurulum.py & exit /b 0 )
exit /b 1
