@echo off
rem Double-click this to open the TransportFanatic settings window.
set "TF=%LOCALAPPDATA%\TransportFanatic\app"
if not exist "%TF%\venv\Scripts\pythonw.exe" goto missing
start "" "%TF%\venv\Scripts\pythonw.exe" "%TF%\transport_fanatic.py" --settings
exit /b 0

:missing
echo TransportFanatic is not installed yet.
echo Double-click install.bat first, then open this again.
echo.
pause
