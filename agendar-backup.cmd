@echo off
chcp 65001 >nul
REM Agenda um backup diario as 19h (Agendador de Tarefas do Windows).
REM Uso: agendar-backup.cmd [pasta-de-copia-externa]   (ex.: agendar-backup.cmd D:\CopiaCartorio)
cd /d "%~dp0"
set "EXTRA="
if not "%~1"=="" set "EXTRA=--copia-para \"%~1\""
schtasks /Create /F /SC DAILY /ST 19:00 /TN "Sistema Cartorario - Backup" /TR "\"%~dp0.venv\Scripts\python.exe\" -m cartorio backup --manter 60 %EXTRA%"
if errorlevel 1 (echo Nao foi possivel agendar. Execute como Administrador. & pause & exit /b 1)
echo Backup diario agendado para 19h. Guarda os 60 mais recentes%EXTRA:~0,0%.
pause
