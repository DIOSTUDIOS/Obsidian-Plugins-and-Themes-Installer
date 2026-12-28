@echo off
chcp 65001 >nul
rem obp-gui launcher (ASCII only - Chinese notes are in README.md)
rem Double-click: starts local server and opens a standalone app window
rem (Edge/Chrome app mode, or pywebview if installed). Close that window to stop.
rem Console is hidden once the window is up; logs go to gui.log in the config dir.
cd /d "%~dp0.."
set "OBP_GUI_HOME=%USERPROFILE%\.obsidianplugins"
set "OBSIDIAN_PLUGINS_HOME=%OBP_GUI_HOME%"
python server.py
if errorlevel 9009 (
  echo.
  echo [!] python not found. Install Python 3.10+ first:
  echo     winget install -e --id Python.Python.3.12
  pause
  exit /b 9009
)
if errorlevel 1 (
  echo.
  echo [!] server exited with an error. Log: %OBP_GUI_HOME%\gui.log
  pause
)
