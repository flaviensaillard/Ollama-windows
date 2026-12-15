@echo off
REM Lance MecaAssistant (interface graphique Tkinter).
cd /d "%~dp0"

if exist ".venv\Scripts\python.exe" goto lance
echo Environnement virtuel introuvable.
echo Lancez d'abord, dans ce dossier :
echo    .venv\Scripts\python.exe -m pip install -r requirements.txt
pause
exit /b 1

:lance
".venv\Scripts\python.exe" gui.py
if errorlevel 1 pause
