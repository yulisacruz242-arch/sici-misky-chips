@echo off
chcp 65001 >nul
title Simulador SICI - Misky Chips
cd /d "%~dp0"
echo ==================================================
echo    Simulador SICI - Misky Chips S.A.C.
echo    Costeo en dos fases - metodo directo
echo ==================================================
echo.

set "PY="
python --version >nul 2>nul && set "PY=python"
if not defined PY (py --version >nul 2>nul && set "PY=py")
if not defined PY (
  echo No se encontro Python en esta computadora.
  echo Instalalo desde https://www.python.org/downloads/
  echo y marca la casilla "Add Python to PATH". Luego vuelve a abrir este archivo.
  echo.
  pause
  exit /b
)

echo [1/2] Revisando las librerias. La primera vez puede tardar unos minutos...
%PY% -m pip install -r requirements.txt --quiet --disable-pip-version-check
if errorlevel 1 (
  echo.
  echo No se pudieron instalar las librerias. Revisa tu conexion a internet.
  pause
  exit /b
)

echo [2/2] Abriendo el simulador en el navegador...
echo.
echo   Si no se abre solo, entra a: http://localhost:8501
echo   Para cerrar el simulador, cierra esta ventana.
echo.
start "" cmd /c "timeout /t 5 >nul & start http://localhost:8501"
%PY% -m streamlit run sici_misky_chips.py
pause
