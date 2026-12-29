# obsplugins-gui

obsplugins 的本地 Web 封装：复刻 Obsidian「第三方插件」市场界面，可在 Windows / Linux 上用浏览器操作插件的安装、更新、主题安装。

## 快速开始

### Windows（DIOMateBook）

1. 确保已装 Python 3.10+（`python --version`；没有就 `winget install -e --id Python.Python.3.12`）
2. 双击 `scripts\obp-gui.bat` → 弹出一个**独立应用窗口**（没有地址栏和标签页），关掉这个窗口程序就退出
3. 第一次打开先进「设置」，把 **vault 路径**填成你的 Obsidian 库：
   - 映射盘：`X:\`
   - 或 UNC：`\\192.168.3.102\diobsidian`
4. 回「插件」tab，搜索 → 安装 → 重启 Obsidian 生效

### Linux

```bash
scripts/obp-gui.sh
```

## 界面

顶栏：当前仓库路径 · tab（插件 / 主题）· 刷新清单、检查更新、设置（程序名只在窗口标题里：`Obsidian Plugins & Themes Installer`）。

搜索 / 排序 / 筛选固定在列表上方、不参与滚动；卡片上没有安装按钮，安装只在点开的插件 / 主题详情弹窗里做，进度在后台静默跑，完成或失败时在窗口顶部弹通知（失败才展开任务日志）。
工具条：搜索框 + 排序（下载量 / 名称 / 作者）+ 筛选。
插件卡片：图标、名称、作者、下载量、简介、右侧按钮（安装 / 已安装 / 可更新）；点卡片看 README 详情。
「检查更新」是弹窗：三列表格列出已安装插件（插件 / 当前版本 / 可升级版本），可升级的排前面并高亮；「更新全部」按钮就在这个弹窗里（没有可升级项时禁用）。
设置弹窗只有 vault 路径一个输入 + 保存 / 关闭两个按钮（其余自动处理，见「配置」）。

**独立窗口**：优先用 pywebview 原生窗口（装了才用），没装就用本机 Edge / Chrome 的 `--app` 模式开一个专属窗口（`--user-data-dir` 指到 `~/.obsidianplugins/webprofile`，不复用你正在用的浏览器，也不加载扩展）。窗口起来后黑色控制台会自动隐藏，日志改看 `~/.obsidianplugins/gui.log`。两者都没有才退回普通浏览器。

## 配置

配置与缓存目录由环境变量 `OBSIDIAN_PLUGINS_HOME` 决定（默认 `~/.obsidianplugins`，Windows 为 `%USERPROFILE%\.obsidianplugins`）。包含插件清单缓存、下载哈希记录、备份。

**设置页只需要填 vault 路径**，`config.json` 里也只存这一项。其余参数写死在 `server.py` 顶部，不给用户改：

- `PROXIES` = `core.DEFAULT_PROXIES`：`gh-proxy.com → ghproxy.net → 直连`
- `CACHE_DAYS` = 7：插件清单 / README 缓存天数
- Obsidian 版本自动探测本机安装（`%APPDATA%\obsidian\obsidian-<ver>.asar` 优先，其次注册表登记的 `Obsidian.exe` 文件版本）；探测不到才回落到官方最新 release 做兼容基准。vault 目录本身不记录 Obsidian 版本。
- 想临时覆盖版本可在设置里改配置文件的办法已取消；如需固定，直接改 `server.py` 的常量。

端口默认 8899（可用 `OBP_GUI_PORT` 覆盖）。双击第二次不会起第二个服务：认出 8899 上已经是本程序，就直接复用那个实例再开一个窗口；若 8899 是被别的程序占的，自动往后试 12 个端口，都不行就用系统分配的空闲端口，保证窗口一定打得开。

调试 / CI 用：`OBP_GUI_NO_OPEN=1`（或 `--no-window`）只起服务、不开任何窗口。

## 目录

- `server.py` — 本地 API + 静态服务（标准库）
- `static/index.html` — 单文件 UI
- `vendor/obsidian_plugins.py` — obsplugins 核心副本
- `scripts/` — `obp-gui.bat` / `obp-gui.sh` / `sync_core.sh`
- `.github/workflows/build-windows.yml` — GitHub Actions 自动打包 Windows exe

核心改动永远在 `/storage/project/software/obsplugins` 主项目做，改完用 `scripts/sync_core.sh` 同步过来。

## 打包成 Windows exe（分发给别人，对方不用装 Python）

仓库自带 GitHub Actions：推一个 `v*` tag（或在 Actions 页手动 Run workflow），会在 **windows-latest** 上用 PyInstaller 打包，跑一次冒烟测试（启动 exe → 请求 `/api/state`、`/api/plugins`、`/api/themes`，数量异常直接判失败），然后把 `opti-windows.zip` 挂到对应的 Release 上。

打包用 `assets/app.ico`（多尺寸 16–256，源图 `assets/app.svg`，图标本体取自开源图标库 Iconify 的 Material Design Icons / Lucide），exe、快捷方式、任务栏都用它。

产物是 `opti.exe` + 同目录的运行库和 `static/`，对方解压后双击 `opti.exe` 即可：只有一个独立窗口，**没有命令行窗口**（打包用 `--noconsole`；exe 里已打包 pywebview，那台机器 WebView2 不可用会自动退回 Edge app 窗口）。

exe 没有控制台，出问题看日志：`%USERPROFILE%\.obsidianplugins\gui.log`。停止程序就关窗口；万一没有任何窗口，在任务管理器里结束 `opti.exe`。

用 `scripts\obp-gui.bat` 源码运行则必然先有个 cmd 窗口（.bat 本身如此），窗口起来后会自动隐藏。

本地自己打一次（Windows，需 `pip install pyinstaller`）：

```powershell
pip install pyinstaller "pywebview[winforms]"
pyinstaller --noconfirm --clean --name opti --onedir --noconsole --paths vendor --add-data=static:static --add-data=assets:assets `
  --collect-all webview --collect-all pythonnet --collect-all clr_loader `
  --hidden-import=clr --hidden-import=proxy_tools --hidden-import=bottle server.py
```

`--collect-all webview` 那串不能省：pywebview 的平台后端是运行时动态导入的，PyInstaller 默认抓不到，"
"漏了就是「exe 双击没反应 / 报 No module named」。pywebview 装不上也没关系，代码会自动退回 Edge app 窗口。

注意：exe 必须在目标系统上打包（Linux 打不出 Windows exe）；PyInstaller 打的 exe 容易被 Windows Defender / 360 误报，分发前建议在 virustotal.com 查一次。

## 状态

- **P1 已完成**：Linux + Windows 运行时、搜索、安装落盘、更新、主题接口全部验证通过。
- **P2 已完成**：GitHub Actions 自动打包 `opti.exe`；独立窗口（pywebview → Edge/Chrome app 模式 → 普通浏览器三层降级）。
- 详见 `devlog.md`。

## 许可证

本项目采用《源代码可查 / 非商业使用许可证》（`LICENSE`），非开源许可。

- **开发者**（Amos / DIOSTUDIOS）保留全部权利，包括无限制商用权。
- **其他人**可免费下载、查看、修改和分发源代码，但仅限非商业用途，**禁止任何形式的商业使用**（包括出售、集成进商业产品/服务、企业内部生产运营使用等）。
- 违反禁止商用条款的，授权自动终止，开发者保留追究法律责任的权利。

本许可证由开发者自行起草，未经律师审核；如有商业授权需求或法律风险顾虑，请联系开发者或咨询专业律师。
