@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Instalador automatico de meet-notes

echo ========================================================
echo   Instalador automatico de meet-notes
echo ========================================================
echo.

where node >nul 2>&1
if errorlevel 1 (
  echo [!] No se encontro Node.js en esta computadora.
  echo     Descargalo e instalalo desde: https://nodejs.org/
  echo     Despues vuelve a abrir este archivo.
  pause
  exit /b 1
)

set "PY_CMD="
py -3.13 --version >nul 2>&1
if not errorlevel 1 (
  set "PY_CMD=py -3.13"
) else (
  python -c "import sys; raise SystemExit(0 if sys.version_info[:2]==(3,13) else 1)" >nul 2>&1
  if not errorlevel 1 set "PY_CMD=python"
)

if "%PY_CMD%"=="" (
  echo [!] No se encontro Python 3.13 en esta computadora.
  echo     Descargalo desde: https://www.python.org/downloads/
  echo     IMPORTANTE: marca la casilla "Add python.exe to PATH" al instalar.
  echo     Despues vuelve a abrir este archivo.
  pause
  exit /b 1
)

echo [1/4] Preparando entorno de Python...
if not exist ".venv-backend\Scripts\python.exe" (
  %PY_CMD% -m venv .venv-backend
  if errorlevel 1 (
    echo [X] No se pudo crear el entorno de Python.
    pause
    exit /b 1
  )
)

echo [2/4] Instalando dependencias del backend (puede tardar unos minutos)...
".venv-backend\Scripts\python.exe" -m pip install --upgrade pip
".venv-backend\Scripts\python.exe" -m pip install -r backend\requirements.txt
if errorlevel 1 (
  echo [X] Error al instalar las dependencias de Python.
  pause
  exit /b 1
)

echo [3/4] Instalando dependencias de la interfaz web...
call npm.cmd install
if errorlevel 1 (
  echo [X] Error al instalar las dependencias de Node.js.
  pause
  exit /b 1
)

echo [4/4] Descargando modelos locales de IA y hablantes (aprox. 1.2 GB)...
".venv-backend\Scripts\python.exe" -u scripts\setup_ai.py
if errorlevel 1 (
  echo [X] No se pudo completar la descarga de la IA local.
  pause
  exit /b 1
)

".venv-backend\Scripts\python.exe" -u scripts\setup_speakers.py
if errorlevel 1 (
  echo [X] No se pudieron instalar los modelos de hablantes.
  pause
  exit /b 1
)

echo.
echo ========================================================
echo   Instalacion completada con exito!
echo   Ya puedes abrir meet-notes con Iniciar-meet-notes.cmd
echo ========================================================
echo.
pause
