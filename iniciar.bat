@echo off
rem Demeter en Windows, de un solo golpe: crea el entorno, instala las dependencias, prepara el .env y arranca.
rem Haz doble clic en este archivo (la primera vez tarda unos minutos; las siguientes arranca en segundos).
setlocal
cd /d "%~dp0"
title Demeter

rem Python 3.12 (la version con la que se ha probado): primero el lanzador "py", despues "python".
set "PY="
py -3.12 -c "import sys" >nul 2>nul
if not errorlevel 1 set "PY=py -3.12"
if not defined PY (
  python -c "import sys; sys.exit(0 if sys.version_info[:2]==(3,12) else 1)" >nul 2>nul
  if not errorlevel 1 set "PY=python"
)
if not defined PY goto :sin_python

rem Node.js: Reflex lo necesita en Windows para compilar la interfaz.
node --version >nul 2>nul
if errorlevel 1 goto :sin_node

if not exist ".venv\Scripts\python.exe" (
  echo =^> Creando el entorno virtual ^(.venv^)
  %PY% -m venv .venv
  if errorlevel 1 goto :error
)

echo =^> Instalando las dependencias
".venv\Scripts\python.exe" -m pip install -q -r requirements.txt
if errorlevel 1 goto :error

if not exist ".env" (
  echo =^> Creando .env a partir de .env.example
  copy ".env.example" ".env" >nul
)

echo =^> Arrancando Demeter: http://localhost:3000  ^(usuario admin, contrasena demo1234^)
call ".venv\Scripts\activate.bat"
reflex run
goto :fin

:sin_python
echo.
echo Falta Python 3.12. Instalalo con:  winget install Python.Python.3.12
echo Despues cierra esta ventana, abre otra y vuelve a hacer doble clic en iniciar.bat
goto :fin

:sin_node
echo.
echo Falta Node.js. Instalalo con:  winget install OpenJS.NodeJS.LTS
echo Despues cierra esta ventana, abre otra y vuelve a hacer doble clic en iniciar.bat
goto :fin

:error
echo.
echo Algo ha fallado. Revisa el mensaje de arriba y el apartado Instalacion paso a paso del README.

:fin
pause
