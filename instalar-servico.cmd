@echo off
chcp 65001 >nul
REM Instala o sistema como servico do Windows (tarefa agendada "ao iniciar o computador", como SYSTEM).
REM Uso (como Administrador):  instalar-servico.cmd [porta] [certificado.crt chave.key]
REM Sem certificado o sistema sobe em HTTP na propria maquina (use proxy HTTPS); com certificado sobe em HTTPS.
REM Remover: instalar-servico.cmd remover
cd /d "%~dp0"
net session >nul 2>&1 || (echo Execute como Administrador ^(botao direito - Executar como administrador^). & pause & exit /b 1)
if /i "%~1"=="remover" (
  schtasks /End /TN "SistemaCartorioRN" >nul 2>&1
  schtasks /Delete /TN "SistemaCartorioRN" /F
  echo Servico removido. & pause & exit /b 0
)
if not exist ".venv\Scripts\python.exe" (echo Rode iniciar.cmd uma vez antes, para preparar o sistema. & pause & exit /b 1)
set "PORTA=%~1"
if "%PORTA%"=="" set "PORTA=8000"
set "ARGS=--sem-navegador --porta %PORTA%"
if not "%~2"=="" set "ARGS=%ARGS% --host 0.0.0.0 --tls-cert \"%~f2\" --tls-chave \"%~f3\""
schtasks /Create /TN "SistemaCartorioRN" /SC ONSTART /RU SYSTEM /RL HIGHEST /F ^
  /TR "cmd /c cd /d \"%~dp0\" && \".venv\Scripts\python.exe\" -m cartorio %ARGS% >> dados\servico.log 2>&1"
if errorlevel 1 (echo Falha ao criar a tarefa. & pause & exit /b 1)
schtasks /Run /TN "SistemaCartorioRN"
echo Servico instalado: sobe sozinho com o Windows. Log em dados\servico.log.
echo Pare com: schtasks /End /TN "SistemaCartorioRN"
pause
