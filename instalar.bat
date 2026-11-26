@echo off
REM Cria o ambiente (.venv) e instala os pacotes Python (~280 MB). Rode UMA vez. Quem faz o trabalho e o main.py.
cd /d "%~dp0"
py -3 main.py --instalar || python main.py --instalar
if errorlevel 1 ( echo. & echo FALHOU. Leia a mensagem acima e veja "Erros comuns" no LEIA-ME. & pause & exit /b 1 )
echo.
echo Pronto. Agora de dois cliques em iniciar.bat (ou rode: python main.py)
pause
