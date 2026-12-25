#!/usr/bin/env bash
# obp-gui —— Linux 启动器（测试/自用）
cd "$(dirname "$0")/.."
export OBP_GUI_HOME="${OBP_GUI_HOME:-$HOME/.obsidianplugins}"
export OBSIDIAN_PLUGINS_HOME="$OBP_GUI_HOME"
exec python3 server.py
