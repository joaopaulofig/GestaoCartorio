@echo off
REM Inicia com usuarios e dados ficticios para treinamento (banco separado).
set "CARTORIO_BANCO=%~dp0dados\treinamento.db"
call "%~dp0iniciar.cmd" --demo %*
