@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Instalador automatico de meet-notes

echo ========================================================
echo   Instalador automatico de meet-notes
echo ========================================================
echo.

where winget >nul 2>&1
set "HAS_WINGET=%ERRORLEVEL%"

where node >nul 2>&1
if errorlevel 1 (
  if "%HAS_WINGET%"=="0" (
    echo [0/4] Instalando Node.js LTS automaticamente...
    winget install --id OpenJS.NodeJS.LTS -e --accept-source-agreements --accept-package-agreements
    call :refresh_path
  )
)

where node >nul 2>&1
if errorlevel 1 (
  if exist "%ProgramFiles%\nodejs\node.exe" set "PATH=%ProgramFiles%\nodejs;%PATH%"
)
where node >nul 2>&1
if errorlevel 1 (
  echo [!] No se pudo instalar Node.js automaticamente.
  echo     Descargalo e instalalo desde: https://nodejs.org/
  echo     Despues vuelve a abrir este archivo.
  pause
  exit /b 1
)

call :find_python
if "%PY_CMD%"=="" (
  if "%HAS_WINGET%"=="0" (
    echo [0/4] Instalando Python 3.13 automaticamente...
    winget install --id Python.Python.3.13 -e --accept-source-agreements --accept-package-agreements
    call :refresh_path
    call :find_python
  )
)

if "%PY_CMD%"=="" (
  echo [!] No se pudo instalar Python 3.13 automaticamente.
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
exit /b 0

:find_python
set "PY_CMD="
py -3.13 --version >nul 2>&1
if not errorlevel 1 (
  set "PY_CMD=py -3.13"
  goto :eof
)
python -c "import sys; raise SystemExit(0 if sys.version_info[:2]==(3,13) else 1)" >nul 2>&1
if not errorlevel 1 (
  set "PY_CMD=python"
  goto :eof
)
if exist "%LocalAppData%\Programs\Python\Python313\python.exe" (
  set "PY_CMD="%LocalAppData%\Programs\Python\Python313\python.exe""
  goto :eof
)
if exist "%ProgramFiles%\Python313\python.exe" (
  set "PY_CMD="%ProgramFiles%\Python313\python.exe""
  goto :eof
)
goto :eof

:refresh_path
for /f "usebackq delims=" %%P in (`powershell -NoProfile -Command "[Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User')"`) do set "PATH=%%P"
goto :eof
