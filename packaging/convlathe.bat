@echo off
rem Offline CAM launcher for Windows. Install once with:
rem   py -3.13 -m venv %LOCALAPPDATA%\convlathe-venv
rem   %LOCALAPPDATA%\convlathe-venv\Scripts\pip install -e "<repo>[gui]"
"%LOCALAPPDATA%\convlathe-venv\Scripts\python.exe" -m convlathe.gui.app %*
