@echo off
REM Gera uma nova senha provisoria (padrao: admin). Ex.: redefinir-senha.cmd escrevente
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (echo Rode o iniciar.cmd primeiro. & pause & exit /b 1)
set "U=%~1"
if "%U%"=="" set "U=admin"
".venv\Scripts\python.exe" -m cartorio redefinir-senha %U%
pause
