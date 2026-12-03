@echo off
rem Yayinci - Windows baslatici. Ilk calistirmada sanal ortam kurar.
chcp 65001 >nul
cd /d "%~dp0"
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (
  where python >nul 2>nul && set "PY=python"
)
if not defined PY (
  echo Python bulunamadi. https://www.python.org/downloads/ adresinden Python 3.10 veya ustunu kurun.
  echo Kurulumda "Add python.exe to PATH" kutusunu isaretlemeyi unutmayin.
  pause
  exit /b 1
)
%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)"
if errorlevel 1 (
  echo Python 3.10 veya ustu gerekli. https://www.python.org/downloads/
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  echo Ilk kurulum yapiliyor - bir kez, birkac dakika surebilir...
  %PY% -m venv .venv
  if errorlevel 1 (
    echo Sanal ortam kurulamadi.
    pause
    exit /b 1
  )
  ".venv\Scripts\python.exe" -m pip install --upgrade pip
)
if not exist ".venv\kurulum_tamam.txt" (
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt
  if errorlevel 1 (
    echo Paketler kurulamadi. Internet baglantinizi kontrol edin.
    pause
    exit /b 1
  )
  echo tamam> ".venv\kurulum_tamam.txt"
)
".venv\Scripts\python.exe" yayinci.py %*
pause
