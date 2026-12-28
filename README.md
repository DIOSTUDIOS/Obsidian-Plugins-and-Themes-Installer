# obsplugins-gui

obsplugins 的本地 Web 封装：复刻 Obsidian「第三方插件」市场界面，可在 Windows / Linux 上用浏览器操作插件的安装、更新、主题安装。

## 快速开始

### Windows（DIOMateBook）

1. 确保已装 Python 3.10+（`python --version`；没有就 `winget install -e --id Python.Python.3.12`）
2. 双击 `scripts\obp-gui.bat` → 自动打开浏览器 `http://127.0.0.1:8899`
3. 第一次打开先进「设置」，把 **vault 路径**填成你的 Obsidian 库：
   - 映射盘：`X:\`
   - 或 UNC：`\\192.168.3.102\diobsidian`
4. 回「插件」tab，搜索 → 安装 → 重启 Obsidian 生效

### Linux

```bash
scripts/obp-gui.sh
```

## 界面

顶栏：`Obsidian Plugins & Theme Installer` · 当前仓库路径 · tab（插件 / 主题）· 刷新清单、检查更新、设置。
工具条：搜索框 + 排序（下载量 / 名称 / 作者）+ 筛选。
插件卡片：图标、名称、作者、下载量、简介、右侧按钮（安装 / 已安装 / 可更新）；点卡片看 README 详情。
「检查更新」是弹窗：三列表格列出已安装插件（插件 / 当前版本 / 可升级版本），可升级的排前面并高亮；「更新全部」按钮就在这个弹窗里（没有可升级项时禁用）。
设置弹窗只有 vault 路径一个输入 + 保存 / 关闭两个按钮（其余自动处理，见「配置」）。

## 配置

配置与缓存目录由环境变量 `OBSIDIAN_PLUGINS_HOME` 决定（默认 `~/.obsidianplugins`，Windows 为 `%USERPROFILE%\.obsidianplugins`）。包含插件清单缓存、下载哈希记录、备份。

**设置页只需要填 vault 路径**，`config.json` 里也只存这一项。其余参数写死在 `server.py` 顶部，不给用户改：

- `PROXIES` = `core.DEFAULT_PROXIES`：`gh-proxy.com → ghproxy.net → 直连`
- `CACHE_DAYS` = 7：插件清单 / README 缓存天数
- Obsidian 版本自动探测本机安装（`%APPDATA%\obsidian\obsidian-<ver>.asar` 优先，其次注册表登记的 `Obsidian.exe` 文件版本）；探测不到才回落到官方最新 release 做兼容基准。vault 目录本身不记录 Obsidian 版本。
- 想临时覆盖版本可在设置里改配置文件的办法已取消；如需固定，直接改 `server.py` 的常量。

端口默认 8899，冲突时设 `OBP_GUI_PORT=8888`。

## 目录

- `server.py` — 本地 API + 静态服务（标准库）
- `static/index.html` — 单文件 UI
- `vendor/obsidian_plugins.py` — obsplugins 核心副本
- `scripts/` — `obp-gui.bat` / `obp-gui.sh` / `sync_core.sh`
- `.github/workflows/build-windows.yml` — GitHub Actions 自动打包 Windows exe

核心改动永远在 `/storage/project/software/obsplugins` 主项目做，改完用 `scripts/sync_core.sh` 同步过来。

## 打包成 Windows exe（分发给别人，对方不用装 Python）

仓库自带 GitHub Actions：推一个 `v*` tag（或在 Actions 页手动 Run workflow），会在 **windows-latest** 上用 PyInstaller 打包，跑一次冒烟测试（启动 exe → 请求 `/api/state`、`/api/plugins`、`/api/themes`，数量异常直接判失败），然后把 `opti-windows.zip` 挂到对应的 Release 上。

产物是 `opti.exe` + 同目录的运行库和 `static/`，对方解压后双击 `opti.exe` 即可，浏览器自动打开 `http://127.0.0.1:8899`。

本地自己打一次（Windows，需 `pip install pyinstaller`）：

```powershell
pyinstaller --noconfirm --clean --name opti --onedir --paths vendor --add-data=static:static server.py
```

注意：exe 必须在目标系统上打包（Linux 打不出 Windows exe）；PyInstaller 打的 exe 容易被 Windows Defender / 360 误报，分发前建议在 virustotal.com 查一次。

## 状态

- **P1 已完成**：Linux + Windows 运行时、搜索、安装落盘、更新、主题接口全部验证通过。
- **P2 进行中**：GitHub Actions 自动打包 `opti.exe`（本文件已在仓库）；pywebview 独立窗口待做。
- 详见 `devlog.md`。
