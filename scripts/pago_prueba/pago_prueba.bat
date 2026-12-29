@echo off
setlocal
title Prueba de pago - DM Agentic Hub
chcp 65001 >nul
cd /d "%~dp0"
set "PY="
py -3 -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>nul && set "PY=py -3"
if not defined PY python -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>nul && set "PY=python"
if not defined PY (
  echo Falta Python 3.10 o mas nuevo. Instalalo desde python.org y volve a abrir este archivo.
  pause
  exit /b 1
)
if not exist "pago_prueba.py" (
  echo Falta pago_prueba.py. Tiene que estar en la misma carpeta que este archivo.
  pause
  exit /b 1
)
if not exist "entorno\listo.txt" (
  echo Preparando el programa. Solo pasa la primera vez y puede tardar unos minutos.
  %PY% -m venv entorno
  if errorlevel 1 goto error
  entorno\Scripts\python.exe -m pip install --quiet --disable-pip-version-check "x402[evm,svm,httpx]==2.32.0"
  if errorlevel 1 goto error
  >"entorno\listo.txt" echo ok
)
entorno\Scripts\python.exe pago_prueba.py
echo.
pause
exit /b 0
:error
echo No se pudo preparar el programa. Mandale a Claude una captura de esta ventana.
pause
exit /b 1
