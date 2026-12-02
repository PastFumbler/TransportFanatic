@echo off
rem Double-click this to open TransportFanatic: the settings window, with its Save and start button.
rem If the program in this folder differs from the installed one (a newer download),
rem or nothing is installed yet, it is installed first, so the settings are always the new ones.
rem (No labels or goto: they break if the download arrives with other line endings.)
set "TF=%LOCALAPPDATA%\TransportFanatic\app"
set "TF_READY="
if exist "%TF%\venv\Scripts\pythonw.exe" fc /b "%~dp0transport_fanatic.py" "%TF%\transport_fanatic.py" >nul 2>&1 && set "TF_READY=1"
if not exist "%~dp0transport_fanatic.py" if exist "%TF%\venv\Scripts\pythonw.exe" set "TF_READY=1"
if defined TF_READY start "" "%TF%\venv\Scripts\pythonw.exe" "%TF%\transport_fanatic.py" --settings
if defined TF_READY exit /b 0
echo Installing the TransportFanatic in this folder, then opening its settings...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1"
echo.
pause
