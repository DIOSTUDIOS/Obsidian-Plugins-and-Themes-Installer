# obsidian-plugins-and-themes-installer（opti）

Obsidian 插件/主题本地安装器：复刻 Obsidian「第三方插件」市场界面，可在 Windows / Linux 上用浏览器操作插件的安装、更新、主题安装。原独立 CLI 项目 obsplugins（2026-12-31 已删除）的核心已并入本项目 `vendor/`。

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

**独立窗口**：优先用 pywebview 原生窗口（装了才用），没装就用本机 Edge / Chrome 的 `--app` 模式开一个专属窗口（`--user-data-dir` 指到 `~/.obsidianplugins/webprofile`，不复用你正在用的浏览器，也不加载扩展）。窗口起来后黑色控制台会自动隐藏，日志改看 `~/.obsidianplugins/gui.log`。两者都没有才退回普通浏览器。窗口尺寸与 Paper-Note 一致：取窗口所在显示器的 1/2 宽、2/3 高，启动时居中（多屏/混合缩放按窗口实际落的那块屏算）。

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
- `vendor/obsidian_plugins.py` — 核心（原 obsplugins 项目的唯一源码，2026-12-31 起直接在此修改）
- `scripts/` — `obp-gui.bat` / `obp-gui.sh`
- `.github/workflows/build-windows.yml` — GitHub Actions 自动打包 Windows exe

核心 `vendor/obsidian_plugins.py` 由本项目直接维护（原 obsplugins 主项目已于 2026-12-31 删除，`sync_core.sh` 随之移除）。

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

本项目采用 **PolyForm Noncommercial License 1.0.0**（SPDX: `PolyForm-Noncommercial-1.0.0`，全文见 `LICENSE`），**非开源许可证**。

- **任何人**都可以免费使用、修改、分发本软件，但**仅限非商业目的**：个人学习、研究、测试、娱乐、爱好项目，以及慈善机构、学校、公共科研、公共医疗、环保组织、政府机构的使用。
- **禁止任何商业使用**：出售 / 出租 / 集成进商业产品或付费服务 / 提供托管、SaaS、咨询等有偿服务 / 公司及商业机构的内部生产、运营、办公使用，都不允许。需要商业授权请直接联系开发者（许可证明确允许版权人另行授予其他许可）。
- 首次收到书面违规通知后 32 天内完成整改可保留授权，否则授权立即终止。
- 软件按「原样」提供，不提供任何担保与责任承担。

Required Notice: Copyright 2026 Amos (DIOSTUDIOS)

> 说明：GitHub 内置的许可证列表（MIT / Apache / GPL 等）全部允许商用——开源定义本身不允许歧视商用，所以「禁止商用」只能走非开源的标准许可证。PolyForm 系列由 Software Freedom Conservancy 的律师起草，是 SPDX 正式收录、专为软件设计的选择。GitHub 不会给它显示许可证徽章，但许可证文本本身完全有效。
