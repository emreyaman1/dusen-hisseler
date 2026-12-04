@echo off
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"
title Dusen Hisseler

where python >nul 2>nul
if errorlevel 1 (
  echo Python bulunamadi. https://www.python.org/downloads/ adresinden kurun
  echo ve kurulumda "Add python.exe to PATH" kutusunu isaretleyin.
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo Ilk kurulum yapiliyor, birkac dakika surebilir...
  python -m venv .venv
  if errorlevel 1 goto hata
)

.venv\Scripts\python.exe -m pip install --quiet --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto hata

.venv\Scripts\python.exe sunucu.py
pause
exit /b 0

:hata
echo.
echo Kurulum tamamlanamadi. Internet baglantinizi kontrol edip tekrar deneyin.
pause
exit /b 1
