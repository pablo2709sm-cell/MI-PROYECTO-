@echo off
REM ============================================================
REM  Plataforma de Facturas - inicio en Windows (doble clic)
REM ============================================================
cd /d "%~dp0"
REM Puerto: si 8000 esta bloqueado prueba 5000, 8080 u 8501
set "PUERTO=8000"
if not "%~1"=="" set "PUERTO=%~1"
title Plataforma de Facturas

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
if not exist ".env" (
  copy ".env.example" ".env" >nul
  echo.
  echo  Se creo el archivo .env. Se abrira en el Bloc de notas:
  echo  revisa LOCAL_FOLDER y MI_RUC, guarda y cierra el Bloc de notas.
  echo.
  notepad ".env"
)

REM --- Abrir el navegador cuando el servidor este listo
start "" /min cmd /c "timeout /t 4 >nul & start http://127.0.0.1:%PUERTO%"

echo.
echo  Plataforma en http://127.0.0.1:%PUERTO%
echo  Deja esta ventana abierta mientras la uses. Para detenerla: Ctrl+C o cierra la ventana.
echo.
".venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port %PUERTO%
pause
exit /b 0

:error
echo.
echo  Ocurrio un error. Revisa el mensaje de arriba.
pause
exit /b 1
