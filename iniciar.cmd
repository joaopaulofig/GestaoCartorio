@echo off
chcp 65001 >nul
title Sistema Cartorario RN
cd /d "%~dp0"

if exist ".venv\Scripts\python.exe" goto iniciar

set "PY="
py -3 --version >nul 2>&1 && set "PY=py -3"
if not defined PY python --version >nul 2>&1 && set "PY=python"
if not defined PY (
  echo.
  echo  Python nao encontrado neste computador.
  echo  1. Baixe em https://www.python.org/downloads/
  echo  2. Na instalacao, marque "Add python.exe to PATH"
  echo  3. Depois, de dois cliques neste arquivo de novo.
  echo.
  start "" https://www.python.org/downloads/
  pause
  exit /b 1
)

echo Primeira execucao: preparando o sistema (pode levar alguns minutos)...
%PY% -m venv .venv || goto erro
".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto erro

:iniciar
REM Atualizacao: instala as bibliotecas novas quando o requirements.txt mudar.
fc /b requirements.txt ".venv\requisitos-instalados.txt" >nul 2>&1 || (
  echo Atualizando as bibliotecas do sistema...
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto erro
  copy /y requirements.txt ".venv\requisitos-instalados.txt" >nul
)
".venv\Scripts\python.exe" -m cartorio %*
if errorlevel 1 goto erro
pause
exit /b 0

:erro
echo.
echo  Ocorreu um erro. Copie a mensagem acima e envie para o suporte.
pause
exit /b 1
