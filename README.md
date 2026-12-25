# obsplugins-gui

obsplugins 的本地 Web 封装：复刻 Obsidian「第三方插件」市场界面，可在 Windows / Linux 上用浏览器操作插件的安装、更新、主题安装。

## 快速开始

### Windows（DIOMateBook）

1. 确保已装 Python 3.10+（`python --version`；没有就 `winget install -e --id Python.Python.3.12`）
2. 双击 `scripts\obp-gui.bat` → 自动打开浏览器 `http://127.0.0.1:8765`
3. 第一次打开先进「设置」，把 **vault 路径**填成你的 Obsidian 库：
   - 映射盘：`X:\`
   - 或 UNC：`\\192.168.3.102\diobsidian`
4. 回「社区插件」，搜索 → 安装 → 重启 Obsidian 生效

### Linux

```bash
scripts/obp-gui.sh
```

## 界面

左侧导航：社区插件 / 主题 / 已安装 / 设置。
顶栏：刷新清单、检查更新、全部更新。
插件卡片：图标、名称、作者、下载量、简介、右侧按钮（安装 / 已安装 / 可更新）；点卡片看详情与版本下载趋势。

## 配置

配置与缓存目录由环境变量 `OBSIDIAN_PLUGINS_HOME` 决定（默认 `~/.obsidianplugins`，Windows 为 `%USERPROFILE%\.obsidianplugins`）。包含插件清单缓存、下载哈希记录、备份。

vault 路径、Obsidian 兼容版本、代理前缀、缓存天数都在「设置」页改，存到 `config.json`。

端口默认 8765，冲突时设 `OBP_GUI_PORT=8888`。

## 目录

- `server.py` — 本地 API + 静态服务（标准库）
- `static/index.html` — 单文件 UI
- `vendor/obsidian_plugins.py` — obsplugins 核心副本
- `scripts/` — `obp-gui.bat` / `obp-gui.sh` / `sync_core.sh`

核心改动永远在 `/storage/project/software/obsplugins` 主项目做，改完用 `scripts/sync_core.sh` 同步过来。

## 状态

- **P1 已完成**：Linux + Windows 运行时、搜索、安装落盘、更新、主题接口全部验证通过。
- **待 P2**：PyInstaller 打包单文件 `obp.exe` + pywebview 独立窗口。
- 详见 `devlog.md`。
