@echo off
REM ============================================================
REM  Planillas de Movilidad - inicio en Windows (doble clic)
REM  Uso opcional: iniciar.bat 8080   (para usar otro puerto)
REM ============================================================
cd /d "%~dp0"
set "PUERTO=8001"
if not "%~1"=="" set "PUERTO=%~1"
title Planillas de Movilidad

REM --- Buscar Python
set "PY="
py -3 --version >nul 2>nul && set "PY=py -3"
if not defined PY python --version >nul 2>nul && set "PY=python"
if not defined PY (
  echo.
  echo  No se encontro Python.
  echo  Instalalo desde https://www.python.org/downloads/
  echo  y marca la casilla "Add python.exe to PATH" durante la instalacion.
  echo.
  pause
  exit /b 1
)

REM --- Entorno virtual (solo la primera vez)
if not exist ".venv\Scripts\python.exe" (
  echo Creando entorno de Python, espera un momento...
  %PY% -m venv .venv
  if errorlevel 1 goto :error
)

REM --- Dependencias (la primera vez tarda 1-2 minutos)
echo Verificando dependencias...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt
if errorlevel 1 goto :error

REM --- Configuracion
if not exist ".env" copy ".env.example" ".env" >nul

REM --- Abrir el navegador cuando el servidor este listo
start "" /min cmd /c "timeout /t 4 >nul & start http://127.0.0.1:%PUERTO%"

echo.
echo  ============================================================
echo   Planillas de Movilidad en http://127.0.0.1:%PUERTO%
echo.
echo   Otros usuarios de la oficina pueden entrar con la IP de esta PC:
for /f "tokens=2 delims=:" %%i in ('ipconfig ^| findstr /c:"IPv4"') do for /f %%j in ("%%i") do echo      http://%%j:%PUERTO%
echo   (si Windows pregunta por el Firewall, permite el acceso en "Redes privadas")
echo.
echo   Deja esta ventana abierta mientras la usen. Para detenerla: Ctrl+C.
echo  ============================================================
echo.
".venv\Scripts\python.exe" -m uvicorn planilla.main:app --host 0.0.0.0 --port %PUERTO%
pause
exit /b 0

:error
echo.
echo  Ocurrio un error. Revisa el mensaje de arriba.
pause
exit /b 1
