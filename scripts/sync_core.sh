#!/usr/bin/env bash
# 从主项目同步核心代码到 vendor（保持两项目一致；改核心永远改 obsplugins 主项目）
set -euo pipefail
SRC="${1:-/storage/project/software/obsplugins/obsidian_plugins.py}"
DST="$(dirname "$0")/../vendor/obsidian_plugins.py"
cp -v "$SRC" "$DST"
grep -m1 '^VERSION' "$DST"
