@echo off
chcp 65001 >nul
REM Restaura um backup. FECHE o sistema antes. Uso: restaurar-backup.cmd dados\backups\cartorio-AAAAMMDD-HHMMSS.db
cd /d "%~dp0"
if "%~1"=="" (echo Informe o arquivo do backup. Ex.: restaurar-backup.cmd dados\backups\cartorio-20261212-190000.db & pause & exit /b 1)
".venv\Scripts\python.exe" -m cartorio restaurar "%~1"
pause
