@echo off
rem obp-gui —— Obsidian 插件安装器（Windows 启动器，P1）
rem 双击运行：启动本地服务并自动打开浏览器。关掉这个窗口即停止。
cd /d "%~dp0.."
set "OBP_GUI_HOME=%USERPROFILE%\.obsidianplugins"
set "OBSIDIAN_PLUGINS_HOME=%OBP_GUI_HOME%"
python server.py
if errorlevel 9009 (
  echo.
  echo [!] 没有找到 python。请先安装 Python 3.10+：
  echo     winget install -e --id Python.Python.3.12
)
pause
