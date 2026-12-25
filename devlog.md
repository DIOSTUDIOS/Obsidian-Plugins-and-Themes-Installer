# obsplugins-gui devlog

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
