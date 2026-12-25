@echo off
chcp 65001 >nul
cd /d "%~dp0"
title FPV Sound
if exist ".venv\pret.txt" goto lancer

echo.
echo  Premiere fois : j'installe ce qu'il faut. Internet est necessaire, juste cette fois.
echo  Ca prend quelques minutes. Ne ferme pas cette fenetre.
echo.
set "PY="
py -3 --version >nul 2>nul && set "PY=py -3"
if not defined PY python --version >nul 2>nul && set "PY=python"
if not defined PY goto pas_python
%PY% -m venv .venv || goto rate
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check --only-binary=:all: -r requirements.txt || goto rate
echo ok> ".venv\pret.txt"

:lancer
start "" ".venv\Scripts\pythonw.exe" app.py %1
exit /b 0

:pas_python
echo  Il manque Python. Installe-le depuis https://www.python.org/downloads/
echo  puis double-clique a nouveau sur LANCER.bat
pause
exit /b 1

:rate
echo.
echo  L'installation a rate. Verifie ta connexion internet, puis reessaie.
pause
exit /b 1