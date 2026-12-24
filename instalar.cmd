@echo off
cd /d "%~dp0"
set PYTHONUTF8=1
if not exist .venv\Scripts\python.exe py -3.14 -m venv .venv || goto erro
.venv\Scripts\python.exe -m pip install --disable-pip-version-check -q --require-hashes -r requisitos\base.txt || goto erro
.venv\Scripts\python.exe scripts\atualizar.py %1 || goto erro
pause
exit /b 0
:erro
echo A instalacao parou. Nada foi apagado.
pause
exit /b 1
