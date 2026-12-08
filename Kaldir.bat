@echo off
title Finans Studio Kaldir
cd /d "%~dp0"

py -3 --version >nul 2>&1 && ( py -3 kaldirma.py %* & goto :eof )
python --version >nul 2>&1 && ( python kaldirma.py %* & goto :eof )
if exist ".venv\Scripts\python.exe" ( ".venv\Scripts\python.exe" kaldirma.py %* & goto :eof )
echo.
echo  Python bulunamadi. Kisayollari ve program klasorunu elle silebilirsin.
pause
