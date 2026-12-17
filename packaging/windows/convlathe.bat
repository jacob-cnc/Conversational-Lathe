@echo off
rem Launch the desktop workspace installed by install.ps1 (passes a job path through).
rem The Start menu shortcut does the same without a console window.
start "" "%LOCALAPPDATA%\ConversationalLathe\venv\Scripts\convlathe-gui.exe" %*
