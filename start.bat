@echo off
rem Double-click this to open TransportFanatic: the settings window, with its Save and start button.
set "TF=%LOCALAPPDATA%\TransportFanatic\app"
if exist "%TF%\venv\Scripts\pythonw.exe" start "" "%TF%\venv\Scripts\pythonw.exe" "%TF%\transport_fanatic.py" --settings
if exist "%TF%\venv\Scripts\pythonw.exe" exit /b 0
echo TransportFanatic is not installed yet.
echo Double-click install.bat first, then open this again.
echo.
pause
