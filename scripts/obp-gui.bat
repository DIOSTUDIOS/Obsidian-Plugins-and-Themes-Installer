@echo off
chcp 65001 >nul
rem obp-gui launcher (ASCII only - Chinese notes are in README.md)
rem Double-click: starts local server and opens browser. Close this window to stop.
cd /d "%~dp0.."
set "OBP_GUI_HOME=%USERPROFILE%\.obsidianplugins"
set "OBSIDIAN_PLUGINS_HOME=%OBP_GUI_HOME%"
python server.py
if errorlevel 9009 (
  echo.
  echo [!] python not found. Install Python 3.10+ first:
  echo     winget install -e --id Python.Python.3.12
)
pause
