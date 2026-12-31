# obsidian-plugins-and-themes-installer devlog

## v20261231.002 —— 修复窗口定位 NameError（ctypes 未导入）

**日期**：2026-12-31

- ⚠️ **踩坑点**：v20261231.001 的 `_window_pid` 只写了 `from ctypes import wintypes`，没有 `import ctypes`。Paper-Note launcher.py 顶部有全局 `import ctypes` 所以同款代码在那边没事；opti 的 server.py 没有全局导入，`ctypes.windll` 直接 NameError → `_place_window` 整段被跳过 → 窗口落在 Windows 默认级联位置、尺寸退回兜底 1180×820（在 DIOMateBook 上看着接近半屏，容易误以为尺寸已生效）。gui.log 里的诊断行是「窗口定位失败：NameError(...)」+「（尺寸未设置）」
- 修复：`_window_pid` 内补 `import ctypes`；Linux 冒烟验证 ctypes 已绑定（只剩 Linux 无 windll 的 AttributeError，属预期）
- 未动：几何逻辑本身（Paper-Note 同款）不变

## v20261231.001 —— 窗口尺寸/启动位置与 Paper-Note 对齐（1/2 宽、2/3 高、居中）

**日期**：2026-12-31

- `server.py` 新增窗口几何段：`_fit_rect`（1/2 宽、2/3 高、两中心重合）+ `_window_handle`/`_window_pid`/`_wait_handle`/`_place_window`/`_primary_rect`，整套与 Paper-Note `launcher.py`/`papernote/geometry.py` 同款
- pywebview 路径：`create_window(hidden=True)` 先隐藏建窗 → `_place_window` 用 `MonitorFromWindow + GetMonitorInfoW` 读窗口所在屏的 `rcMonitor`，算完直接 `SetWindowPos` 摆好再 `show()`；坐标读写在同一坐标系，混合缩放的多屏不会偏
- Edge/Chrome app 模式：`_primary_rect()` 传 `--window-size` + `--window-position`（该路径无 DPI 感知，GetSystemMetrics 与 Chrome 参数同为逻辑像素）；读不到桌面时退回原 1180×820
- `min_size` 从 (900,600) 放宽到 (360,400)：小屏上 1/2 宽可能被最小尺寸顶回去，摆位就失效
- 保留 opti 原有 `resizable=True`（Paper-Note 是固定窗口，这里只对齐尺寸与启动位置，不禁缩放）；1180×820 降为兜底值（Linux/无窗口几何路径用）
- README「独立窗口」段落补窗口尺寸说明
- 校验：`py_compile` 通过；`_fit_rect` 手测 1920×1080→960×720@(480,180)、2560×1440→1280×960@(640,240)、副屏原点 (2560,0) 也正确居中；Win32 分支需在 DIOMateBook 上双击 exe/脚本实测（gui.log 会打「显示器 … → 窗口 … @ (x, y)」）

## v20261228.019 —— 移除对已删除 obsplugins 主项目的引用（核心改由 vendor/ 直接维护）

**日期**：2026-12-31

- 原独立 CLI 项目 `/storage/project/software/obsplugins` 已删除（其 CLI 入口退役，Windows 桌面版 opti.exe 接管）；本项目 `vendor/obsidian_plugins.py` 与删除前主项目文件逐字节相同，现为该核心的唯一源码，日后直接在此修改
- 删除 `scripts/sync_core.sh`（它从 obsplugins 主项目同步核心，源路径已不存在）
- README：首段改写为独立描述（不再称「obsplugins 的本地 Web 封装」）；目录节标明 vendor 为核心源码、scripts 去掉 sync_core.sh，删除「核心改动去主项目做再同步」的说明
- 未动：server.py、static/、GitHub Actions、exe 产物与版本号命名均不变

## v20261228.018 —— 项目改名 obsplugins-gui → obsidian-plugins-and-themes-installer

**日期**：2026-12-29

- 目录与 GitHub 仓库随改名：`obsplugins-gui` → `obsidian-plugins-and-themes-installer`，GitHub `DIOSTUDIOS/opti` → `DIOSTUDIOS/obsidian-plugins-and-themes-installer`（远端 origin 已指新库）
- 同步改名处：README 标题、devlog 标题、`/storage/project/software/readme.md` 账本第 8 条
- 未改：exe / Release 产物仍叫 `opti.exe` / `opti-windows.zip`，脚本 `scripts/obp-gui.*` 与配置目录 `~/.obsidianplugins` 保持原名（已分发给 DIOMateBook 的用法不受影响）

## v20261228.017 —— 许可证改用行业标准 PolyForm Noncommercial 1.0.0

**日期**：2026-12-29

- `LICENSE` 由自起草中文文本换成 **PolyForm Noncommercial License 1.0.0** 官方全文（SPDX `PolyForm-Noncommercial-1.0.0`，2019-07-09 发布，Software Freedom Conservancy 律师起草），并加 `Required Notice: Copyright 2026 Amos (DIOSTUDIOS)`。
- 效果：任何人可免费使用 / 修改 / 分发，但**只允许非商业目的**（个人学习研究娱乐、慈善/教育/科研/公共医疗/环保/政府机构）；商业使用一律禁止，需要商业授权须单独找开发者谈（`No Other Rights` 条款明确不阻止版权人另行授权）；违规有 32 天整改窗口；含专利授权与专利防御条款、无担保。
- ⚠️ **踩坑点**：GitHub 内置许可证列表（`GET /licenses` 只有 13 个：MIT/Apache/GPL/AGPL/MPL/BSD/CC0/Unlicense 等）**全部允许商用**——开源定义不允许歧视商用，所以 GitHub 里没有现成的「禁商用」可选项；许可证搜索 `license:PolyForm-Noncommercial-1.0.0` 返回 `An invalid license was specified`，即 GitHub 不给它徽章。仓库照常放 LICENSE 文件即可，法律效力不依赖 GitHub 徽章。
- README 许可证段落同步改写（中文摘要 + Required Notice + 上述说明）。

## v20261228.016 —— 增加非商业使用许可证（LICENSE）

**日期**：2026-12-29

- 项目根目录新增 `LICENSE`（源代码可查 / 非商业使用许可证 v1.0）：开发者（Amos / DIOSTUDIOS）保留全部权利包括无限制商用；其他人可免费非商业使用、修改、分发源代码，严禁任何形式的商业使用；违反即授权自动终止并保留追究权。
- README 增加「许可证」章节，简述上述条款并注明本许可证未经律师审核，如有商业授权需求请联系开发者。

## v20261228.015 —— 排序下拉改成与筛选同款的自定义面板

**日期**：2026-12-29

- 插件页工具条的「按下载量」从原生 `<select>` 换成与「筛选」一致的按钮 + 自定义面板（`.filter-menu` 结构）：按钮显示当前排序，面板三项 按下载量 / 按名称 / 按作者，选中项高亮；选完自动收起，点页面其他区域或按 Esc 也收起（与筛选共享同一套全局关闭逻辑）。
- 实测：按钮文本随选择切换（按下载量→按名称）、面板开/收正常、无残留原生 select。

## v20261228.014 —— 检查更新按实际发布版判定、索引缓存指纹加强、筛选面板/通知/设置细节

**日期**：2026-12-29

### 完成项
- **检查更新不再被假版本号卡住**：obsidian-dataview 0.5.70 的发布资源里 manifest.json 仍写 0.5.68（作者漏改），导致点“更新全部”其实装了最新文件，界面却永远显示“可更新”。新增 `cache/gui_installed.json` 台账：记下我们实际装进去的那个 release 版本（tag + manifest 版本），从任务日志里解析 `✅ … [pid]` 行写入。build_index 里若台账 tag 与远端一致，显示“已是最新”不再重复下载；若用户用 Obsidian 自己重装插件导致 manifest 版本变了，台账自动失效，重新提示更新。
- **更新全部按实际需要**：前端把“可升级”集合按台账判定后再喂给 /api/update；没有需要更新的时直接返回 `{"nothing": true}`，提示“已经是最新，没有需要更新的插件”；有更新时先顶部通知“开始更新 N 个插件…”，再等任务完成。
- **索引缓存指纹加强**：`index_stamp()` 逐个已装插件的 manifest mtime/大小 + 启用列表 + gui_latest/gui_installed，不再只看插件目录目录本身的 mtime（更新只改文件，不动目录）；任何任务结束后都丢掉索引缓存，跟新/安装/检查更新后界面必刷新。
- **筛选面板点外面自动收回**（以前 `{once:true}` 的监听器第一次点击就消耗了），再按 Esc 也能收。
- **设置弹窗**：去掉“给别人用时改成他自己的库路径。”那句。
- node --check 两段脚本全 pass。

### 验证记录
- ad-hoc 脚本：台账命中→tag_ok 且不显示 latest；manifest 版本被改后台账失效→重新显示 latest；无台账→老逻辑；文件改写后指纹必变。
- 浏览器实测（http://127.0.0.1:8899）：设置提示句正确；筛选面板开/点外收起正常；检查更新弹窗显示 * 标记 + 足注 + “更新全部”按钮正确置灰。

## v20261228.013 —— 界面六项调整：标题、顶栏、列表滚动、安装入口、通知位置

**日期**：2026-12-28

### 完成项
- **名称**：`<title>` 与 `WINDOW_TITLE` 改为 `Obsidian Plugins & Themes Installer`（Theme → Themes）。
- **顶栏**：删掉页面里的文字标题（连 `.logo` CSS 一起），顶栏只剩 当前仓库 / tab / 三个按钮。程序名只在窗口标题和浏览器标签上。
- **列表滚动**：搜索/排序/筛选从滚动区里挪出来——`main` 改成纵向 flex，工具条 `#toolbarHost` 固定不滚动，`section.content` 自己滚动（`overflow-y:auto` + `min-height:0`）。原来 `position:sticky` 让卡片从搜索框底下穿过，看着像被遮盖。
  - JS 骨架重建相应拆成两处：`#toolbarHost`（工具条）+ `#content`（计数行 + 卡片），判断条件从 `#cards` 缺失改成 `#q` / `#tq` 缺失。
- **安装入口**：插件卡片、主题卡片上的安装/更新/已安装按钮全部去掉，只保留状态徽章（`已安装 v…` / `可更新 v…` / `已下架`）。安装只能在详情弹窗里做。
- **通知**：`.toast` 从右下角改到顶部（`top:14px` 居中）。任务运行期间**完全静默**——不再弹右下角任务框、不刷日志；完成时在顶部弹 `✅ 安装 XXX 完成`，失败才弹任务框并摊开日志。`startJob(path, body, label)` 带人类可读标签（`安装 Excalidraw`、`安装主题 Amethyst`、`检查更新`、`更新插件`），通知不再显示内部 kind 串。
- **弹窗按钮状态**：`doInstall(id, this)` / `installTheme(i, this)` 点后立刻 disabled + `安装中…`，防重复点击；任务结束 `afterJob()` 按 `modalKind`/`modalArg` 重新拉一次详情，弹窗按钮自己变成 `已安装`（meta 里出现 `已安装 v2.30.2`）。
- **favicon**：页面加 `<link rel="icon" href="/favicon.ico">`，`server.py` 新增 `/favicon.ico` 路由（读 `assets/app.ico`）。打包相应加 `--add-data=assets:assets`，否则 exe 里取不到。

### 验证记录（实机浏览器，非推断）
- 布局：`#toolbarHost` 占 51–106px，`section.content` 从 106px 起、`overflowY=auto`；`scrollTop=1200` 后卡片 layout top 到 -1056 但全部被 overflow 裁在 content 盒内，搜索框位置不变（top 61）。截图确认顶栏无标题文字、卡片无安装按钮、无右下角任务框。
- 弹窗安装：点安装 → 按钮 `安装中…|disabled=true`；运行中 `jobbox` 未出现；约 20s 后顶部通知 `✅ 安装 Excalidraw 完成`（toast top=14），弹窗自动刷新为 `已安装|disabled=true` + meta `已安装 v2.30.2`；列表出现徽章 `已安装 v2.30.2`。
- 失败路径：装不存在的 id → 顶部 `❌ 安装 __bogus_id__ 失败`（top=14）+ 任务框展开，日志首行 `❌ 官方清单里没有 __bogus_id__（拼错？用 search 找）`。
- 主题页：工具条只剩搜索框、卡片 0 个按钮；`node --check` 两段 script 全 exit=0。

### 踩坑
- ⚠️ `patch` 的锚点如果只给多行表达式的**首行**，替换会把续行吃掉并按匹配处的缩进重排——`/favicon.ico` 第一次插进 `do_POST`、缩进全成 39 空格，`ast.parse` 才发现。插入整段路由时锚点要包含完整首尾行。
- 卡片 layout rect 会被 overflow 裁剪后仍然报出负数 top，判"有没有被工具条盖住"要看滚动容器的盒位置，不能看子元素 rect。

## v20261228.012 —— 端口占用与单实例 + exe 图标

**日期**：2026-12-28

### 起因
exe 现在是 windowed（无控制台），一旦端口起不动就是**静默失败**：双击后什么窗口都没有，用户只能以为"程序坏了"。另外图标还是 PyInstaller 默认那个。

### 完成项
- `/api/state` 增加身份标记 `"app": "obsidian-plugin-installer"`，用来区分"8899 上是我们自己"和"8899 被别的程序占着"。
- 新增 `bind_server()`：
  - 8899 上已有本程序 → `reuse=True`，本进程不再起服务，只开一个窗口指向已有实例；关窗口即退出，**不会 shutdown 别人的服务**。
  - 8899 被别的程序占用 → 往后试 12 个端口（8900…8910），用第一个能绑上的。
  - 全都失败（几乎不可能）→ `ThreadingHTTPServer(("127.0.0.1", 0))` 让系统挑空闲端口，保证窗口一定打得开。
  - 彻底起不动 → 打印"启动失败"到 `gui.log`。
- 图标：`assets/app.svg` → `assets/app.ico`（16/24/32/48/64/128/256 共 7 尺寸，32bpp，27,761 字节），Actions 打包加 `--icon=assets/app.ico`。构图是紫渐变圆角方块 + 白色拼图块；源图标取自 Iconify 的 `mdi:puzzle`（Apache-2.0），没用 Obsidian 官方 logo（商标问题）。备选 `B_gem`（`lucide:gem`）、`C_package`（`lucide:package`）留在 `/tmp/icons/`。

### 验证记录
- `/tmp/test_port.py` 三情形：A 干净端口 8981 → 正常起、`/api/state` 200、`app=obsidian-plugin-installer`、插件 12303；B 同端口再起 → `reuse=True`、不起第二个 httpd；C 8982 上跑一个外来的 `/api/state`（返回 `{"hello":"foreign"}`）→ 认出不是自己、改用 8983 并正常服务。`RESULT: PASS`。
- ICO 结构解析：`reserved=0 type=1 条目数=7`，16→256 全在。

### 踩坑
- ⚠️ windowed exe 没有任何 stdout 出口，**bind 失败必须自己兜住并给出替代方案**，否则故障表现为"双击没反应"，比原来有控制台时更难查。
- 判断"是不是自己"必须靠 API 里的身份标记，不能只看端口能否连通：`PhoneBoxAgent.exe` 这类程序也会占端口并且能应答。

## v20261228.011 —— exe 改为 windowed 打包，双击不再弹命令行窗口

**日期**：2026-12-28

### 起因
实机（DIOMateBook，`C:\Users\amos\Downloads\opti\opti.exe`）反馈：双击先弹一个命令行窗口，之后才看到真正界面。`gui.log` 证实走的是第一层 `独立窗口：pywebview`，关窗口也确实 `窗口已关闭 → 服务停止`；那个命令行窗口是 PyInstaller 默认给的 console 子系统窗口（我们的 `ShowWindow(SW_HIDE)` 是在窗口起来之后才隐藏，所以先看到它）。

### 完成项
- Actions 打包加 `--noconsole` → Windows 不再给 `opti.exe` 分配控制台，双击只有界面窗口。
- `server.py` 加 `_NullWriter`：`--noconsole` 下 `sys.__stdout__` / `sys.__stderr__` 是 `None`，`_Tee` 的 fallback 必须兜底，否则任何 `print()` 直接 `AttributeError`。
- `GUI_LOG` 定义处立刻 `core.HOME.mkdir(parents=True, exist_ok=True)`：原来 `HOME` 要等 `core.load_config()` 才创建，启动早期的报错写不进日志（日志文件压根不存在），现在启动横幅一开始就能落盘。
- 第三层降级（pywebview 和 Edge/Chrome 都没有）时打开 `?nowindow=1`，页面自己弹 toast 告诉用户怎么停：有控制台 Ctrl+C，没有就在任务管理器结束 `opti.exe` —— windowed 打包后这条路径否则没有任何出口。

### 验证记录
- `/tmp/test_noconsole.py` 模拟 `sys.__stdout__ = None` 后 import + 起服务（8997）：不崩，`fallback: _NullWriter`；`/api/state`、`/api/plugins?limit=1`（318 B）、`/api/themes`（132,526 B）、`/`（35,600 B）全 200；`gui.log` 166 字节，完整横幅 + `[索引] 重建 7.39s / 0.09s` 都在里面。
- `static/index.html` 两个 script 块 `node --check` 均 exit 0；`nowindow` toast 已进页面。

### 踩坑
- ⚠️ **`--noconsole` 之后 stdout/stderr 是 None**，任何直接依赖 `sys.__stdout__` 的日志层都要有 `_NullWriter` 兜底，且诊断日志必须另有文件（`gui.log`）。
- ⚠️ windowed 程序没有 Ctrl+C 出口：所有窗口层都失败时必须在界面里给出停止说明，否则只能任务管理器。
- 源码运行（`obp-gui.bat`）必然先有个 cmd 窗口，这是 .bat 本身的性质；要干净体验就用 exe。

## v20261228.010 —— 独立窗口（pywebview → Edge/Chrome app 模式 → 普通浏览器）

**日期**：2026-12-28

### 完成项
- `server.py` 新增窗口层 `open_window()`，三层降级，任何一层失败都不影响「界面能用」：
  1. `_open_pywebview()` —— 装了 pywebview 就用原生窗口（`webview.start(_window_up)` 阻塞到窗口关闭）；
  2. `_open_app_window()` —— 本机 Edge / Chrome 的 `--app` 模式，专属 `--user-data-dir`；
  3. 都没有 → `webbrowser.open()` + 控制台 Ctrl+C（原行为）。
- 窗口起来后 `_hide_console()` 用 `GetConsoleWindow()` + `ShowWindow(SW_HIDE)` 把黑色控制台藏掉，看着就是个应用；日志改落 `~/.obsidianplugins/gui.log`（`_Tee` 现在无条件同时写控制台 + gui.log，超过 400 KB 自动截断重来）。
- 关掉窗口即退出：窗口层阻塞返回后 `httpd.shutdown()`，服务不再留后台。
- 新增 `HEADLESS`：`OBP_GUI_NO_OPEN=1` 或 `--no-window` 只起服务不开窗口（CI 用），HTTP 服务改在 daemon 线程里跑。
- `scripts/obp-gui.bat`：末尾的无条件 `pause` 改成只在 `errorlevel` 非 0 时 pause，并在报错时提示 gui.log 路径。
- Actions：`pip install "pywebview[winforms]"`，打包加 `--collect-all webview --collect-all pythonnet --collect-all clr_loader --hidden-import=clr --hidden-import=proxy_tools --hidden-import=bottle`；新增「Window check」步骤（起 exe 后读 `MainWindowTitle`，`continue-on-error: true`，先拿证据不挡发布）。

### 验证记录
- Linux 双模式实测（`/tmp/test_window_mode.py`，脚本自己起 `server.py` 再用 urllib 打自己）：
  - 无窗口模式（8995）：`/api/state` 200（全新缓存目录，首次 9.9s，索引重建 8.90s 含联网抓 4 份清单）、`/api/plugins` 0.1s、`/api/themes` 132,526 字节、`/` 35,399 字节。
  - 窗口模式（8996，Linux 上 pywebview 与 Edge 都没有 → 自动退回第三层）：四个端点同样正常，缓存已存在时索引 0.10s。
  - `gui.log` 生成（604 字节）→ 隐藏控制台后日志有地方看。
- Windows 上的 pywebview / Edge app 窗口由 Actions 的 Window check + 实机下载验证。

### 踩坑
- ⚠️ **bat 末尾的 `pause`**：独立窗口模式会隐藏控制台，若无条件 pause，会留下一个看不见、卡在「请按任意键」的 cmd 进程。只在出错时 pause。
- ⚠️ **Edge app 模式必须带自己的 `--user-data-dir`**：否则会复用用户已经开着的浏览器实例，`subprocess.run` 立刻返回 → 关掉窗口服务还在跑，变成孤儿进程。带专属 profile 后 Chromium 起独立进程，阻塞到窗口关闭。
- ⚠️ **pywebview 的 Windows 后端是运行时动态导入的**，PyInstaller 默认抓不到，必须 `--collect-all webview` 并显式 hidden-import `clr / proxy_tools / bottle`，漏了就是「双击 exe 没反应」或 `No module named`。
- ⚠️ 原来 `_Tee` 在任务运行期间把 stdout 全部吞进任务日志、控制台什么都看不到；现在两边都写。

## v20261228.009 —— 上 GitHub 仓库 `DIOSTUDIOS/opti` + Actions 自动打包 Windows exe

**日期**：2026-12-28

### 完成项
- `server.py`：`HERE` 改成兼容 PyInstaller 冻结环境——打包后走 `sys._MEIPASS`（静态资源在其中），源码运行仍走脚本目录；另存 `APP_DIR`（exe 自身所在目录）。
- 新增 `.github/workflows/build-windows.yml`：推 `v*` tag 或手动 Run → `windows-latest` 上 `pyinstaller --name opti --onedir --paths vendor --add-data=static:static server.py` → 冒烟测试（启 exe、打 `/api/state`、`/api/plugins`、`/api/themes`，数量低于阈值直接 fail）→ `Compress-Archive` 成 `opti-windows.zip` → 上传 artifact 并挂到 Release。
- README 增加「打包成 Windows exe」章节；`.gitignore` 补 `build/`、`dist/`、`*.spec`。

### 验证记录
- Linux 端先用 PyInstaller 6.22.3 打了一遍（只验证打包参数与冻结路径逻辑；Windows exe 必须在 Windows 上打）：`dist/opti/` 含 `opti`、`_internal/`、`static/`；直接跑 `dist/opti/opti` → `/api/state` 正常（counts 12303 / 1214）、`/` 返回 index.html 35,399 字节、`/api/plugins?limit=2` 正常 → `sys._MEIPASS` 与 `--add-data` 的静态资源定位是对的。
- 同一套断言会在 Actions 的真 Windows runner 上重跑一遍。

### 踩坑
- ⚠️ PyInstaller 6 的 `--add-data` 分隔符：Linux 只能用 `:`（`--add-data=static:static`），`;` 仅 Windows 有效；写成 `--add-data "static;static"` 在 Linux 直接报 `Wrong syntax, should be --add-data=SOURCE:DEST`。workflow 里统一用 `:`，Windows 也认。
- ⚠️ 未经代码签名的 PyInstaller exe 常被 Windows Defender / 360 误报，分发前建议过 virustotal。
- ⚠️ 私有仓库匿名 API 查不到（`api.github.com/repos/DIOSTUDIOS/opti` 返回 Not Found 属正常）。推送用仓库专用 deploy key，不碰 dioserver 的全局 `insteadOf`（SSH 地址不被改写）。

## v20261228.008 —— 「刷新清单」改成弹窗

**日期**：2026-12-28

### 完成项
- `doRefresh()` 不再走右下角任务框：点开即弹窗（标题「刷新清单」+ 说明 + `pre.reflog` 日志区 + 「关闭」按钮），直接 `POST /api/refresh` 拿 job id，自己轮询 `/api/job/<id>?since=N` 把后端日志实时塞进弹窗，结束弹 toast。
- `pollJob()` 遇到 `refOpen && kind==='refresh'` 直接跳过，右下角任务框不再闪现；`closeModal()` 顺带 `refOpen=false`。

### 验证记录
- 两段 `<script>` `node --check` 均 exit 0；`grep startJob('/api/refresh')` 无残留。
- 远端 `findstr` 确认笔记本 `index.html` 已含 `reflog`（:123）、`<pre class="reflog">`（:580）、`async function doRefresh()`（:585）。

## v20261228.007 —— 冷启动索引重建诊断 + 优化，修复「每次重开列表加载很慢」

**日期**：2026-12-28

### 原因定位
- **不是清单在每次重建**：磁盘缓存（`C:\Users\amos\.obsidianplugins\cache\community-plugins.json` 等 4 份，总 6 MB）默认缓存 7 天，每次打开直接复用，只有超 7 天或点「刷新清单」才会重新下载（约 60–180s，这才是真正的慢）。
- **真正的原因**：服务进程一关（关 bat / 关网页），内存索引 `_INDEX_CACHE` 就没了；下次打开第一次请求要重建，而重建时会对注册表里全部 **12,012 个插件**逐个 `Path.exists()` 去 vault 里找 `manifest.json`。你的 vault 是网络盘 `X:\`（映射 `\\192.168.3.102\diobsidian`），每次 stat 是一次 SMB 网络往返，12,012 次下来就是数秒到十几秒。页面内刷新（服务还在跑）不慢，因为索引已在内存。
- 辅佐嫌疑：浏览器冷启动 + 首页渲染（129 KB 主题列表），但次于索引重建。

### 完成项
- `server.py build_index()`：改成**先 `iterdir()` 枚举一次已安装插件目录 + 字典匹配**，不再对每个注册表条目逐个 stat；已安装主题同理（1,141 个主题）。文件系统调用从 ~12,000 次降到 1 次枚举 + 读已安装的几个 manifest。
- 新增启动/首次重建诊断：启动时打印「清单缓存：最旧一份 X 天前 · 7 天内直接复用」；首次重建时打印 `[索引] 重建 0.10s：插件 12012 · 主题 1141 · 已装 2`，下次如果还有慢的，直接把这两行发给我即可定位。

### 验证记录
- dioserver 本地测：旧代码对 12,012 个条目逐 stat，0.074s（纯 stat 环节，本地缓存盘）；改后 1 次枚举 + 读 2 个已安装 manifest，0.001s；端到端 cold rebuild 0.10s。SMB 网络盘上每次 stat 是一个往返，差距会放大到秒级，新代码把这段完全去掉。
- `ast.parse` OK；`/api/plugins?filter=installed` 仍正确返回 `hi-note 0.6.2`、`obsidian-image-auto-upload-plugin 4.1.0`；`/api/themes` 已装标识（9 个）与之前一致。
- 残留检查：`core.local_manifest` 在 server.py 中只剩注释/无调用（theme 路径已改）。

### 踩坑
- ⚠️ 你笔记本上正在运行的 GUI（PID 8844，旧代码）里有一个任务卡在「已有任务在跑」，POST /api/check-updates 被拒绝 9 次均未影响任何业务——**任务状态只在内存里，重启 GUI 会自动清掉**。

## v20261228.006 —— 顶栏改名 + 检查更新改成弹窗

**日期**：2026-12-28

### 完成项

- 顶栏标题 `obp · Obsidian 插件安装器` → **`Obsidian Plugins & Theme Installer`**（`<title>` 同步改掉，原来是「社区插件 — obp」）
- tab `社区插件` → **`插件`**
- 仓库路径块从右侧挪到 **标题与 tab 之间**，文案 `vault：…` → **`当前仓库：…`**；去掉点击行为（原来点了会弹设置窗）和 `cursor:pointer`/hover，只留 hover title 显示完整路径；未配置时仍是红色 `⚠ 未配置 vault`
- 「检查更新」改成弹窗：三列表格（插件 / 当前版本 / 可升级版本），可升级的排最前并整行高亮；弹窗内按钮 **更新全部** + 关闭，顶栏的「全部更新」按钮删除
- 弹窗先用已有数据立即渲染，再后台跑 `/api/check-updates`；任务结束由 `afterJob()` 重读并刷新表格，**点「更新全部」不会再拉一遍可更新列表**，直接 `/api/update {all:true}`
- `server.py` `build_index()`：新增 `remote_version` 字段（已解析到的远端版本，无论是否有更新）。原来只有更新时才写 `latest`，界面无法区分「已核对过、确实最新」和「还没核对」，第三列会误显示
- `startJob()` 现在返回布尔；`closeModal()` 会顺带置 `updOpen=false`（Esc / 点遮罩关闭后不会被后台任务重新弹出）

### 验证记录

- `ast.parse` OK；两段 `<script>` `node --check` exit 0
- dioserver 端到端：`POST /api/check-updates` → job `done` → `GET /api/plugins?filter=installed` 两行都拿到 `remote_version`（HiNote 0.6.2 / Image auto upload 4.1.0，`latest` 为空＝已是最新）
- 把 `renderUpdateModal` / `esc` / 排序式从 index.html 里抽出来在 node 里跑四种场景：有可升级（可升级在前、按钮可用、1 行高亮）/ 全最新（按钮 disabled、显示「已是最新」）/ 空仓库（占位行）/ 弹窗已关（不重渲染）——全部符合预期
- 残留检查：`社区插件` / `btnUpdateAll` / `vaultChip').onclick` / `obp · ` 全为 0

### 踩坑

- ⚠️ 判断「已核对过且最新」不能只看 `latest` 有没有值：`latest` 只在真的更新时才被填，空值同时意味着「最新」和「没查过」。必须另存一个 `remote_version`。

## v20261228.005 —— 按钮文案微调

**日期**：2026-12-28

- 设置弹窗主按钮「保存设置」→「保存」。全文件只有这一处「保存设置」，另一处 `closeModal()` 按钮本来就是「关闭」，两个弹窗的按钮文案保持一致（插件详情弹窗也是「关闭」）
- 验证：两段 `<script>` `node --check` exit 0

## v20261228.004 —— 设置弹窗再精简：只剩 vault 栏 + 保存/关闭

**日期**：2026-12-28

### 完成项

- 设置弹窗删掉「自动处理（无需设置）」只读说明块、顶部那句副标题、底部 `#cfgResult` 结果行；现在只有 vault 输入框 + 「保存设置」「关闭」两个按钮
- `saveSettings()` 去掉 `rEl` 相关代码，保存结果改用 toast 提示（成功 / vault 不可访问 / 失败原因）
- 后端不动：Obsidian 版本、代理链、缓存天数仍由 `server.py` 决定并自动探测，只是界面上不再展示

### 验证记录

- 两段 `<script>` `node --check` 均 exit 0
- `grep cfgResult|rEl|自动处理` 全文件 0 残留（`cache_days` 仅剩 README 弹窗那句「README 来源：…（缓存 7 天）」，属于详情弹窗，不在设置弹窗内）

## v20261228.003 —— 设置只留 vault，其余写死 / 自动探测

**日期**：2026-12-28
**范围**：按用户要求「设置里只留 vault 路径，代理前缀、缓存天数写死在代码里」。

### 完成项

- `server.py`
  - 顶部常量 `CACHE_DAYS = 7`、`PROXIES = core.DEFAULT_PROXIES`、`OBSIDIAN_PROBE_TTL = 600`
  - `cfg()`：加载后强制覆盖 `proxies` / `cache_days`；`obsidian_version` 改为自动探测结果
  - 新增 `detect_obsidian_version()`：`%APPDATA%\obsidian\obsidian-<ver>.asar`（Obsidian 自动更新后真正运行的版本）+ 注册表 `obsidian\shell\open\command` 定位 `Obsidian.exe`，再用 ctypes 读 PE 的 `VS_FIXEDFILEINFO`；取版本号最大者，结果缓存 600 秒；都探不到返回 None，核心回落到官方最新 release
  - `POST /api/config` 只接受 `vault`，其他键直接忽略；`save_cfg()` 只写 `{"vault": ...}`，`config.json` 瘦身
  - 启动横幅多打两行：探测到的 Obsidian 版本 / 缓存与代理
- `static/index.html`：设置弹窗删掉 Obsidian 版本、代理前缀、缓存天数三个输入，改成一栏只读「自动处理（无需设置）」说明；`saveSettings()` 只提交 vault
- `README.md`：「配置」与「界面」两节按新行为重写

### 验证记录

- `ast.parse` OK；`index.html` 两段 `<script>` `node --check` 均 exit 0；`sObs` / `sProxy` / `sCache` 残留引用 0
- dioserver 冒烟：`POST /api/config` 带 `proxies/cache_days/obsidian_version` 全被忽略，`config.json` 只剩 `{"vault": ...}`；`/api/state` 返回 `cache_days:7`、`obsidian_version:null`（Linux 无 Obsidian，符合预期）
- DIOMateBook 端到端（脚本内置起服务 + urllib 打 API）：junk 键全忽略；`obsidian_version=1.16.2`，来源 `本机自动更新包 obsidian-1.16.2.asar`；`cfg()` 实际使用 1.16.2 / 7 天 / 内置三行代理；落盘 `config.json` 只有 vault
- 笔记本 `C:\Users\amos\.obsidianplugins\config.json` 已精简为 `{"vault": "X:\\"}`；测试临时目录与脚本已删除

### 踩坑

- ⚠️ Obsidian 的 vault 目录（`.obsidian/*.json`）**不记录 app 版本**，别指望从 vault 推版本；同机安装才可靠。
- ⚠️ `C:\Obsidian\Obsidian.exe` 的文件版本是 1.15.1（安装器基线），而真正在跑的是自动更新后的 `obsidian-1.16.2.asar`。只读 exe 会拿到旧版本，所以 asar 优先、取最大值。
- ⚠️ 从 Linux 经 ssh 驱动 Windows 时，`cmd /c "set VAR=x && cmd"` 会把 `&&` 前的空格吃进变量值（`obp_t \cache` → WinError 3）。用 `set "VAR=x"&&` 或干脆 scp 一个 .py 脚本跑，比在 shell 里转义省事得多。

## v20261228.002 —— 代理前缀回落修复 + 文案澄清

**日期**：2026-12-28
**范围**：用户问「设置里的代理前缀怎么没了」。查明字段一直在，是笔记本上 `config.json` 存成了 `proxies: [""]`（旧版保存遗留），文本框显示为空。

### 完成项

- `server.py` `POST /api/config`：`proxies` 每项先 `strip()`；若全空/仅空白行，回落 `core.DEFAULT_PROXIES`（gh-proxy.com → ghproxy.net → 直连），避免存下只剩直连的配置
- `static/index.html`：代理字段提示改为「每行一个、按顺序试；留空自动用内置默认链…国内保持默认即可，无需填写」
- 笔记本 `C:\Users\amos\.obsidianplugins\config.json`：`proxies` 从 `[""]` 修回默认三行链

### 验证记录

- `ast.parse` server.py OK；index.html 两个 `<script>` 块 `node --check` 均 exit 0
- `/api/config` 三例实测：`[]` → 默认三行链；`["","  ",""]` → 默认三行链；`["https://gh-proxy.com/","https://my.proxy/"]` → 原样保留（不误伤自定义）

### 踩坑

- ⚠️ 判断"全空"不能用 `any(list)` 直接判原始值：`["  "]` 里 `"  "` 是真值，会被当成有效前缀。必须先 strip 再判。

## v20261228.001 —— 默认端口 8765→8899

**日期**：2026-12-28
**范围**：端口 8765 在 DIOMateBook 被 PhoneBoxAgent 占用（WinError 10013），改默认端口为 8899。

### 完成项

- `server.py`：`OBP_GUI_PORT` 默认值 8765 → 8899（仍可用环境变量覆盖）
- `README.md`：两处 8765 说明同步改为 8899

### 验证记录

- `python3 -c ast.parse` server.py 语法 OK；改动仅 PORT 默认值一行，无逻辑影响
- 已 commit `093d050`，tag `v20261228.001`

## v20261225.009 —— 布局重构（顶栏 tab / 设置弹窗 / README 弹窗）

**日期**：2026-12-25
**范围**：按用户 4 点要求重排界面，并为每个插件/主题加「点开看 README」能力。

### 完成项

- `static/index.html`（重写，587 行）
  - 左侧 nav 删除，改成顶栏两个 tab：`社区插件` / `主题`；操作按钮（刷新清单 / 检查更新 / 全部更新 / 设置）集中到顶栏右侧
  - 工具条只留搜索框 + `按下载量/按名称/按作者` + `筛选`
  - 设置从常驻视图改成页面居中弹窗（保存后同窗显示 vault 校验结果）
  - 卡片点击 → 打开 README 弹窗（`#modalMask`，点遮罩或 Esc 关闭）
  - 插件与主题各记自己的搜索词（`query` / `tquery`）
  - 新增自写 mini markdown 渲染器（`md2html()`）：围栏逐行扫描（支持 ``` / ~~~ / 4 反引号 / ~~~  包 ``` 嵌套）、标题、粗斜体、行内码、列表（含续行与多级缩进）、表格、引用、分隔线、图片/链接（含 `<path with space>` 形式）、自动链接；先 `esc()` 转义再解析，不引任何第三方库
- `server.py`
  - 新增 `GET /api/readme?repo=owner/name` 或 `?id=<插件id>` → `{repo, source, markdown}`
  - `fetch_readme()`：GitHub API 优先，回落 raw + gh-proxy 前缀链；按 `cache_days` 落盘缓存（`~/.obsidian-plugins/cache/readme/<owner>__<name>.md`）；超 20 万字符追加截断提示
  - `rewrite_md_images()`：README 相对图片路径 → gh-proxy + raw.githubusercontent 绝对地址；路径含空格做 URL 编码（`quote`）
  - `rewrite_md_links()`：指向仓库内文件的相对链接 → `https://github.com/<repo>/blob/HEAD/<target>`；顺带解包个别 README 的 `[text]([url](https://…))` 怪写法

### 验证记录

- `node --check` 两个 `<script>` 块均 exit 0；旧符号（nav-item / renderInstalled / updateBadge / toggleEnable / iconColor / view-title / renderSettings / stats_versions）残留计数 0
- 抽取 23 个真实 README（19 个插件 + 4 个主题，含 dataview / Templater / Tasks / Excalidraw / Minimal / Hearth / annotator）跑渲染器单测：**23/23 无残留**（粗体、列表、围栏、占位符、尖括号链接全部通过），表格渲染生效（Hearth 15 张、Minimal 7 张）
- `/api/readme` 实测：四个插件 id 全部命中（GitHub API / 缓存两种来源），主题 `kepano/obsidian-minimal` 也命中；图片改写 8/8、相对链接转 blob 6 处
- 未做：真实浏览器 DOM 验收（本轮由后台进程通知触发，`browser_exec` 被审批策略拦下，需用户在场时补一次 Ctrl+F5 目视）

### 踩坑

- ⚠️ 尖括号链接正则用 `([^>]+)` 贪婪匹配时，转义后的 `&gt;` 不含字面 `>`，导致一行里两个链接被吃成一个（`[CLI reference](<…>) and [portable agent skill](<…>)` 渲染错位）。改成非贪婪 `([^>]+?)` 并加尾部 `\s*\)` 容错。
- ⚠️ 4 反引号 / `~~~` 外层围栏不被识别时，占位符 `\u0000N\u0000` 会泄漏进正文。围栏必须逐行扫描并检查「闭合长度 ≥ 开围栏长度 + 同字符」。
- ⚠️ 嵌套列表缩进到 12 空格时被当成上一条的续行（`- ` 原样留在 `<li>` 里）。`isList/isHead/isRule` 的缩进容差放到 0–12 空格。
- ⚠️ 段落内跨行粗体（`**Fold\nannotation data**`）修好后，段落需先 join 再 inline，再把 `\n` 换 `<br>`；列表项同理要吸收续行。
- ⚠️ demo 服务换代码重启时，若旧进程还占着端口，新进程会静默绑定失败而 curl 仍打到旧代码（表现为「改了没生效」）。重启前必须 `ss -ltnp | grep <port>` 确认端口已释放。
- ⚠️ 给常驻 HTTP 服务设 `notify_on_complete=true` 会让用户误以为进程卡住不动；常驻服务一律不设。

## v20261225.001 —— P1 完成：本地 Web 封装 + Windows 端到端验证

**日期**：2026-12-25
**范围**：把 obsplugins 核心封装成本地 Web GUI，复刻 Obsidian「第三方插件」市场界面，可在 Windows 上双击运行。

### 完成项

- `server.py`：标准库 http.server + ThreadingHTTPServer，把核心函数包成 HTTP API（/api/state、/api/plugins、/api/install、/api/update、/api/refresh、/api/check-updates、/api/themes、/api/enable、/api/config、/api/job），耗时操作走后台线程 + 日志流
- `static/index.html`：深色主题复刻 Obsidian 插件市场 UI（搜索、按下载量/名称/作者排序、筛选、卡片详情弹窗、已安装/主题/设置视图、任务日志面板）
- `scripts/obp-gui.bat`：Windows 双击入口（设 OBSIDIAN_PLUGINS_HOME + 启动 server + 自动开浏览器）
- `scripts/obp-gui.sh`：Linux 测试入口
- `scripts/sync_core.sh`：从 obsplugins 主项目同步核心到 vendor/
- `vendor/obsidian_plugins.py`：核心副本（v1.0.0）

### 验证记录

- Linux（dioserver）：refresh → search → install obsidian-mind-map → 文件落盘，installed 接口反映
- Windows（DIOMateBook, Python 3.14.11）：server 启动 HTTP 200；config 设 vault=C:\Users\amos\obp_vault；install obsidian-outliner 从 gh-proxy 下载（main.js/styles.css/manifest.json）落盘到 vault\.obsidian\plugins\obsidian-outliner；community-plugins.json 写入；installed/search 接口正常

### 踩坑

- ⚠️ Windows 控制台默认代码页 GBK，server 启动打印 `⚠️` emoji 时 `UnicodeEncodeError` 崩溃。修复：启动前对 sys.__stdout__/sys.__stderr__ 调用 `reconfigure(encoding='utf-8', errors='replace')`，并把打印里的 ⚠️ 改成 ASCII `[!]`。
- ⚠️ Windows 非交互 SSH 会话看不到映射盘 X:（mapped drives 显示"不可用"）且 UNC 直连被拒绝（无 SMB 凭据）。因此 SMB vault 路径的最终验收必须在用户交互会话（双击 bat）下完成；SSH 侧只能验证本地 vault 路径。bat 在交互会话下 X: 可用，不改代码。
- ⚠️ 端口 8765 在测试过程中被残留 python 进程占用导致 `WinError 10013`；杀掉残留进程后恢复。 bat 默认 8765，用户遇到端口冲突时可设 `OBP_GUI_PORT`。

### 待办（P2）

- PyInstaller 打包为单文件 `obp.exe`
- pywebview 独立窗口（不弹浏览器标签页）
- SMB vault 路径的交互会话验收
- 更新 vault 默认值 / 首次运行引导

## v20261225.002 —— 修 bat 编码 bug（Windows 双击报错）

- ⚠️ 现象：双击 `obp-gui.bat` 吐乱码 `'昏繍琛岋細…?cd' 不是内部或外部命令`，`set`/`if` 整行崩。
- 根因：bat 存成 UTF-8（含中文注释），但中文版 cmd.exe 按 GBK 读 .bat；UTF-8 中文被错读成 GBK，乱码字节里带 `"` 打乱引号配对 → 解析全崩。bat 启动器不能是 UTF-8 带中文。
- 修复：`obp-gui.bat` 改纯 ASCII + CRLF（`file` 确认 "DOS batch file, ASCII text, with CRLF"），加 `chcp 65001 >nul` 让 server 的 UTF-8 输出正常显示；中文说明移到 README.md。

## v20261225.003 —— 修前端 JS 语法错误（页面打开但按钮全无响应）

- 现象：页面能开，但点任何按钮/导航都没反应。
- 根因：`esc()` 一行 `'}[c]);}` 少一个右括号，`.replace(...)` 未闭合 → 整段主 `<script>` 语法错误 → 浏览器拒绝执行 → 所有按钮/导航事件根本没绑上。
- ⚠️ 教训：P1 之前只在 Linux 验证了 API + 落盘，从未真跑浏览器，JS 语法错误漏网。此后改 HTML/JS 必须 `node --check`（把 `<script>` 块抠出逐个检查）+ 真浏览器点一遍。
- 顺带修：主题安装按钮 `JSON.stringify(t.name)` 塞进双引号 onclick，主题名含引号会截断属性 → 改 `installTheme(i)` 下标查表；页面顶部加 `window.onerror` 红条，脚本再崩可见。

## v20261225.004 —— 修 esc() 收到数字崩溃（进设置页红条）

- 现象：刷新后顶部红条 `Promise: (s || "").replace is not a function`。
- 根因：`renderSettings` 里 `esc(cfg.cache_days||7)`，`cache_days` 是数字（默认 7），`(7).replace` 报错；该 async 无 catch → unhandledrejection。
- 修复：`esc()` 改为 `String(s==null?'':s).replace(...)`，数字/布尔/null 一律安全。
- 教训：`esc()` 只该接字符串，接数字必炸；以后渲染配置值统一先 String 化。

## v20261225.005 —— 修异步竞态：视图切走后写 null 元素

- 现象：红条 `Promise: Cannot set properties of null (setting 'innerHTML')`。
- 根因：`renderPluginList`/主题 `draw()` 在 `await api(...)` 后无守卫地写 `#cards`/`#tcards`；用户 await 期间切到别的视图，元素已随 innerHTML 重建消失 → 写 null 崩溃（catch 分支同样裸奔）。
- 修复：await 后先 `if(!document.getElementById('cards'))return;`；catch 分支与 `#countLine` 写入全部判空；主题 `draw()` 包 try/catch。

## v20261225.006 —— 修 document 级关闭筛选面板监听器踩空

- 现象：红条 `Uncaught TypeError: Cannot read properties of null (reading 'classList') @ 行271`。
- 根因：`renderPluginList` 每次渲染注册 `document.addEventListener('click',()=>$('#filterPanel').classList.remove('open'),{once:true})`；点「设置」导航时视图先切走（filterPanel 随 innerHTML 销毁），click 冒泡到 document 后该监听器读 null.classList → 崩。
- 修复：监听器内加 `const fp=$('#filterPanel'); if(fp)...` 守卫。
- 全量复查：其余 `$('#...')` 直读直写均安全（常驻元素或元素自触发事件）。

## v20261225.007 —— 修搜索框输入空格页面滚动（输入框被反复重建失焦）

- 现象：搜索框敲空格页面就往上滚。
- 根因：每敲一键（防抖250ms后）`renderPluginList(true)` 整体重绘 `#content`，搜索框被销毁重建 → 失焦；继续敲空格就落到页面滚动。
- 修复：拆成「骨架只建一次」+「refreshCards() 只刷 #cards/#countLine」；输入/排序/筛选只调 refreshCards，搜索框永不重建；加 searchSeq 序号防旧响应覆盖新结果；切回插件视图 renderPluginList(true) 重置分页，加载更多仍走 (false)。

## v20261225.008 —— 样式对齐 Obsidian 官方浅色主题；移除「已安装」视图

- 对照用户 Obsidian 1.16.2 插件市场截图重做样式：
  - CSS 变量换 Obsidian light 官方值（#fff/#f2f3f5/#ddd/#1e1e1e/#878787/#705dcf）
  - 卡片改网格（grid auto-fill minmax 260px），去掉彩色图标和标签行；卡片=名称+作者：xxx+⬇下载量+描述，安装按钮在卡片右上
  - 下载量格式 9.4M / 3M / 587K；计数行文案「当前显示了 12,150 个插件.」
  - 搜索框带放大镜图标；排序/筛选改为无边框文字控件「按下载量 / 筛选」
  - 任务日志面板改浅色（原黑底）
- 移除「已安装」导航/视图/启用开关/角标与筛选项（Obsidian 内已可见）；主题视图同步网格化。
- 注意：核心清单数据无「更新时间」字段，卡片不显示"更新于 X 天前"。
