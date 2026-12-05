@echo off
setlocal
cd /d "%~dp0" || goto error

if not exist ".venv\Scripts\python.exe" (
    echo Preparando el entorno de Python 3.12...
    py -3.12 -m venv .venv
    if errorlevel 1 python -m venv .venv
    if errorlevel 1 goto error
)

".venv\Scripts\python.exe" -c "import aiohttp, numpy, scipy, matplotlib" >nul 2>&1
if errorlevel 1 (
    echo Instalando las dependencias del afinador...
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 goto error
)

".venv\Scripts\python.exe" -m afinador --abrir
if errorlevel 1 goto error
exit /b 0

:error
echo No se pudo iniciar el afinador. Revisa el mensaje anterior y la guia README.md.
pause
exit /b 1
