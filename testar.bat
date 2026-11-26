@echo off
REM Roda os testes automaticos (sem internet, sem baixar nada, sem abrir janela na tela). Instala o pytest se precisar.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" ( echo Rode o instalar.bat primeiro. & pause & exit /b 1 )
".venv\Scripts\python.exe" -m pip install -q pytest==9.1.1
".venv\Scripts\python.exe" -m pytest tests -v
pause
