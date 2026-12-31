#!/usr/bin/env python3
"""obp-gui server —— obsplugins 的本地 Web 封装（P1）。

纯标准库：http.server + 后台线程跑 vendor/obsidian_plugins.py 的核心函数。
前端 index.html 复刻 Obsidian「第三方插件」设置页。
只监听 127.0.0.1，数据/缓存/配置全部沿用 obsplugins 的 OBSIDIAN_PLUGINS_HOME。
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import base64
import threading
import time
import webbrowser
from pathlib import Path
from types import SimpleNamespace
import urllib.request
from urllib.parse import urlparse, parse_qs, quote

# PyInstaller 打包后（exe 运行）资源在 sys._MEIPASS 里；源码运行时在项目目录。
if getattr(sys, "frozen", False):
    HERE = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    APP_DIR = Path(sys.executable).resolve().parent
else:
    HERE = Path(__file__).resolve().parent
    APP_DIR = HERE
sys.path.insert(0, str(HERE / "vendor"))

import obsidian_plugins as core  # noqa: E402

VERSION = "0.1.0"
PORT = int(os.environ.get("OBP_GUI_PORT", "8899"))
APP_MARK = "obsidian-plugin-installer"   # /api/state 里的身份标记，用来认出「已经是本程序在跑」
PORT_TRIES = 12                          # 8899 被占时最多往后试多少个端口
AUTO_OPEN = os.environ.get("OBP_GUI_NO_OPEN", "") == ""

# 写死的运行参数（不给用户在界面上改，填错反而容易坏）
CACHE_DAYS = 7                                   # 插件清单 / README 缓存天数
PROXIES = list(core.DEFAULT_PROXIES)             # gh-proxy.com → ghproxy.net → 直连
OBSIDIAN_PROBE_TTL = 600                         # Obsidian 版本探测缓存（秒）

# --------------------------------------------------------------------------- #
# 全局状态
# --------------------------------------------------------------------------- #
STATE_LOCK = threading.Lock()
JOBS: dict[str, dict] = {}          # job_id -> {kind, status, log[], done_at}
JOB_SEQ = 0
CURRENT_JOB: threading.local = threading.local()

_cfg: dict | None = None
_cfg_lock = threading.Lock()

_INDEX_CACHE: dict = {"stamp": None, "plugins": [], "themes": []}


# --------------------------------------------------------------------------- #
# Obsidian 版本自动探测（GUI 侧；不动核心）
#   vault 目录本身不记录 Obsidian 版本，所以去「同一台机器上的 Obsidian 安装」里找：
#   1) 自动更新包 %APPDATA%\obsidian\obsidian-<ver>.asar（这是实际运行的版本）
#   2) 注册表登记的 Obsidian.exe 文件版本
#   取版本号最大的一个；都找不到就返回 None，核心回落到官方最新 release。
# --------------------------------------------------------------------------- #
ASAR_RE = re.compile(r"^obsidian-(\d+(?:\.\d+)+)\.asar$")


def _ver_tuple(v: str) -> tuple[int, ...]:
    parts = [int(x) for x in re.findall(r"\d+", v)]
    return tuple(parts or [0])


def _win_exe_path() -> str | None:
    """从注册表的 obsidian 关联里取 Obsidian.exe 路径。"""
    try:
        import winreg
    except ImportError:
        return None
    for hive, key in (
        (winreg.HKEY_CURRENT_USER, r"Software\Classes\obsidian\shell\open\command"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Classes\obsidian\shell\open\command"),
    ):
        try:
            with winreg.OpenKey(hive, key) as k:
                cmd = (winreg.QueryValueEx(k, "")[0] or "").strip()
        except OSError:
            continue
        m = re.search(r'"([^"]+\.exe)"', cmd) or re.search(r"(\S+\.exe)", cmd)
        if m and Path(m.group(1)).is_file():
            return m.group(1)
    return None


def _win_file_version(path: str) -> str | None:
    """读 PE 文件的 VS_FIXEDFILEINFO（ctypes，无第三方依赖）。"""
    try:
        import ctypes
        from ctypes import wintypes

        class Info(ctypes.Structure):
            _fields_ = [(n, wintypes.DWORD) for n in (
                "dwSignature", "dwStrucVersion", "dwFileVersionMS", "dwFileVersionLS",
                "dwProductVersionMS", "dwProductVersionLS")]

        def fmt(ms: int, ls: int) -> str:
            parts = [ms >> 16, ms & 0xFFFF, ls >> 16, ls & 0xFFFF]
            while parts and parts[-1] == 0:
                parts.pop()
            return ".".join(str(p) for p in parts)

        version = ctypes.WinDLL("version")
        size = version.GetFileVersionInfoSizeW(path, None)
        if not size:
            return None
        buf = ctypes.create_string_buffer(size)
        if not version.GetFileVersionInfoW(path, 0, size, buf):
            return None
        ptr, ln = ctypes.c_void_p(), wintypes.UINT()
        if not version.VerQueryValueW(buf, "\\", ctypes.byref(ptr), ctypes.byref(ln)):
            return None
        info = ctypes.cast(ptr, ctypes.POINTER(Info)).contents
        if info.dwSignature != 0xFEEF04BD:
            return None
        return fmt(info.dwFileVersionMS, info.dwFileVersionLS) or \
            fmt(info.dwProductVersionMS, info.dwProductVersionLS) or None
    except Exception:  # noqa: BLE001
        return None


_OBS_PROBE: dict = {"ver": None, "src": "", "at": 0.0}


def detect_obsidian_version() -> tuple[str | None, str]:
    """返回 (版本, 来源说明)；探不到返回 (None, "")。结果缓存 OBSIDIAN_PROBE_TTL 秒。"""
    if _OBS_PROBE["at"] and time.time() - _OBS_PROBE["at"] < OBSIDIAN_PROBE_TTL:
        return _OBS_PROBE["ver"], _OBS_PROBE["src"]

    cands: list[tuple[tuple[int, ...], str]] = []
    data_dirs = [Path(appdata) / "obsidian" for appdata in
                 (os.environ.get("APPDATA"), str(Path.home() / ".config"),
                  str(Path.home() / "Library/Application Support")) if appdata]
    for d in data_dirs:
        if d.is_dir():
            for f in d.glob("obsidian-*.asar"):
                m = ASAR_RE.match(f.name)
                if m:
                    cands.append((_ver_tuple(m.group(1)), f"本机自动更新包 {f.name}"))
    if os.name == "nt":
        exe = _win_exe_path()
        if exe:
            v = _win_file_version(exe)
            if v:
                cands.append((_ver_tuple(v), f"本机 {exe}"))

    ver, src = None, ""
    if cands:
        cands.sort(key=lambda x: x[0], reverse=True)
        ver, src = ".".join(str(p) for p in cands[0][0]), cands[0][1]
    _OBS_PROBE.update({"ver": ver, "src": src, "at": time.time()})
    return ver, src


def cfg() -> dict:
    global _cfg
    with _cfg_lock:
        if _cfg is None:
            _cfg = core.load_config()
            _cfg["proxies"] = list(PROXIES)                 # 写死：不给用户改
            _cfg["cache_days"] = CACHE_DAYS
        _cfg["obsidian_version"] = detect_obsidian_version()[0]
        return _cfg


def save_cfg() -> None:
    with _cfg_lock:
        core.save_config({"vault": _cfg.get("vault", "")})   # 用户只需配 vault


# --- 把核心里所有 print 汇进当前 job 的日志 --------------------------------- #
# Windows 控制台默认 GBK，强制 UTF-8 避免 emoji/中文打印崩溃
for _s in (sys.__stdout__, sys.__stderr__):
    if hasattr(_s, "reconfigure"):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass


class _NullWriter:
    """PyInstaller --noconsole 时 sys.__stdout__ 是 None，得有东西兜底。"""

    def write(self, text):
        return None

    def flush(self):
        return None


class _Tee:
    def __init__(self, fallback):
        self.fallback = fallback

    def write(self, text):
        if text:
            _log_file(text)
        job = getattr(CURRENT_JOB, "job", None)
        if job is not None:
            with STATE_LOCK:
                job["log"].append(text.rstrip("\n"))
        self.fallback.write(text)

    def flush(self):
        self.fallback.flush()


# 控制台被隐藏（独立窗口模式）后，日志只能落文件，用来事后诊断
GUI_LOG = core.HOME / "gui.log"
_log_lock = threading.Lock()
try:
    core.HOME.mkdir(parents=True, exist_ok=True)  # 启动早期就要能写日志
except OSError:
    pass


def _log_file(text: str):
    try:
        with _log_lock:
            if GUI_LOG.exists() and GUI_LOG.stat().st_size > 400_000:
                GUI_LOG.write_text("", encoding="utf-8")
            with GUI_LOG.open("a", encoding="utf-8") as f:
                f.write(text)
    except OSError:
        pass


sys.stdout = _Tee(sys.__stdout__ or _NullWriter())
sys.stderr = _Tee(sys.__stderr__ or _NullWriter())


# --------------------------------------------------------------------------- #
# 任务（install / update / refresh 等耗时操作在后台线程跑）
# --------------------------------------------------------------------------- #
def start_job(kind: str, fn) -> str:
    global JOB_SEQ
    with STATE_LOCK:
        for j in JOBS.values():
            if j["status"] == "running":
                return None  # 一次只跑一个写任务
        JOB_SEQ += 1
        job_id = f"j{JOB_SEQ}"
        JOBS[job_id] = {"id": job_id, "kind": kind, "status": "running", "log": [], "result": None}

    def runner():
        CURRENT_JOB.job = JOBS[job_id]
        try:
            ok = fn()
            JOBS[job_id]["status"] = "done" if ok else "failed"
        except SystemExit as exc:  # 核心里的 sys.exit 转成任务失败
            JOBS[job_id]["status"] = "failed"
            code = exc.code
            msg = code if isinstance(code, str) else f"exit {code}"
            if msg:
                JOBS[job_id]["log"].append(str(msg))
        except Exception as exc:  # noqa: BLE001
            JOBS[job_id]["status"] = "failed"
            JOBS[job_id]["log"].append(f"❌ {type(exc).__name__}: {exc}")
        JOBS[job_id]["done_at"] = time.time()
        if JOBS[job_id]["status"] == "done" and kind.startswith(("install", "update", "theme")):
            try:
                mark_installed(JOBS[job_id]["log"])
            except Exception as exc:  # noqa: BLE001
                JOBS[job_id]["log"].append(f"⚠️ 台账写入失败：{exc}")
        # 任何任务结束都丢掉索引缓存：文件已被改写，指纹未必看得出来
        _INDEX_CACHE["stamp"] = None

    threading.Thread(target=runner, daemon=True).start()
    return job_id


def install_args(**over) -> SimpleNamespace:
    ns = SimpleNamespace(refresh=False, obsidian=None, force=False,
                         no_enable=False, no_overwrite=False, verify=True)
    for k, v in over.items():
        setattr(ns, k, v)
    return ns


def vault_ok() -> tuple[bool, str]:
    v = cfg().get("vault") or ""
    if not v:
        return False, "尚未配置 vault（先在设置里填 vault 路径）"
    try:
        p = Path(v).expanduser()
        if not p.is_dir():
            return False, f"vault 不存在或不可访问：{v}"
        return True, str(p)
    except Exception as exc:  # noqa: BLE001
        return False, f"vault 路径无效：{v}（{exc}）"


# --------------------------------------------------------------------------- #
# 索引（registry + stats + 已装状态），带内存缓存
# --------------------------------------------------------------------------- #
def latest_cache_path() -> Path:
    return core.CACHE_DIR / "gui_latest.json"


def load_latest() -> dict:
    try:
        return json.loads(latest_cache_path().read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def save_latest(d: dict) -> None:
    core.CACHE_DIR.mkdir(parents=True, exist_ok=True)
    latest_cache_path().write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")


# --------------------------------------------------------------------------- #
# 已装发布版台账（gui_installed.json）
#   有些作者发新版时忘了改 manifest.json 的版本号——obsidian-dataview 就是活例：
#   release 0.5.70 的 main.js 是新的（2,377,634B），但 manifest 里仍写 0.5.68。
#   只比 manifest 版本会永远显示"可更新"，点一次就重下一遍同样的文件。
#   所以记下"我们实际装进去的那个发布版"：台账里的 tag 与远端一致就不再提示更新。
#   manifest 版本一变（例如你用 Obsidian 自己重装了别的版本），台账自动失效。
# --------------------------------------------------------------------------- #
def installed_ledger_path() -> Path:
    return core.CACHE_DIR / "gui_installed.json"


def load_installed() -> dict:
    try:
        return json.loads(installed_ledger_path().read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def save_installed(d: dict) -> None:
    core.CACHE_DIR.mkdir(parents=True, exist_ok=True)
    installed_ledger_path().write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")


def manifest_version(pid: str) -> str:
    ok, vault = vault_ok()
    if not ok:
        return ""
    m = core.local_manifest(Path(vault) / ".obsidian" / "plugins", pid)
    return str((m or {}).get("version", ""))


# 核心成功行：✅ Dataview  v0.5.68 → v0.5.70   [dataview]（来源 gh-proxy）
OK_LINE_RE = re.compile(r"^✅\s+(?P<name>.+?)\s+v(?P<old>\S+)\s*→\s*v(?P<ver>\S+)\s+\[(?P<pid>[^\]]+)\]")


def mark_installed(lines: list[str]) -> int:
    """从任务日志挑出真正装成功的插件，记下它装的发布版 + 当时的 manifest 版本。"""
    rec = load_installed()
    n = 0
    for line in lines or []:
        m = OK_LINE_RE.match(line.strip())
        if not m:
            continue
        pid = m.group("pid")
        rec[pid] = {"tag": m.group("ver"), "iv": manifest_version(pid), "at": time.time()}
        n += 1
    if n:
        save_installed(rec)
    return n


def held_tag(pid: str, iv: str | None) -> str | None:
    """这个插件我们已经装过的发布版；manifest 版本对不上就作废。"""
    rec = load_installed().get(pid)
    if not rec:
        return None
    if (rec.get("iv") or "") != (iv or ""):
        return None
    return rec.get("tag")


def index_stamp() -> tuple:
    c = cfg()
    ok, vault = vault_ok()
    files = {}
    for name in ("community-plugins", "community-plugin-stats", "community-css-themes"):
        f = core.CACHE_DIR / f"{name}.json"
        files[name] = (f.stat().st_mtime_ns, f.stat().st_size) if f.exists() else (0, 0)
    for name in ("gui_latest", "gui_installed"):
        f = core.CACHE_DIR / f"{name}.json"
        files[name] = (f.stat().st_mtime_ns, f.stat().st_size) if f.exists() else (0, 0)
    vault_m: list = []
    if ok:
        pdir = Path(vault) / ".obsidian" / "plugins"
        if pdir.is_dir():
            vault_m.append(pdir.stat().st_mtime_ns)
            # 更新只改写插件目录里的文件，不动父目录的 mtime，所以逐个已装插件的
            # manifest 也要进指纹，否则更新完界面还显示旧版本（v013 的 bug）
            for d in pdir.iterdir():
                if not d.is_dir() or d.name.startswith("."):
                    continue
                try:
                    st = (d / "manifest.json").stat()
                    vault_m.append((d.name, st.st_mtime_ns, st.st_size))
                except OSError:
                    vault_m.append((d.name, 0, 0))
        try:
            st = (Path(vault) / ".obsidian" / "community-plugins.json").stat()
            vault_m.append(("启用列表", st.st_mtime_ns, st.st_size))
        except OSError:
            vault_m.append(("启用列表", 0, 0))
    return (files, vault_m, c.get("vault"))


MANIFESTS = ("community-plugins", "community-plugin-stats",
             "community-plugins-removed", "community-css-themes")


def cache_report() -> list[tuple[str, float | None]]:
    """4 份清单的磁盘缓存状态：None = 缺失（下次请求会联网抓）。"""
    out = []
    for name in MANIFESTS:
        f = core.CACHE_DIR / f"{name}.json"
        out.append((name, (time.time() - f.stat().st_mtime) / 86400 if f.exists() else None))
    return out


def build_index(force: bool = False) -> dict:
    stamp = index_stamp()
    if not force and _INDEX_CACHE["stamp"] == stamp:
        return _INDEX_CACHE
    t0 = time.time()
    c = cfg()
    reg = core.registry(c)
    st = core.stats(c)
    th = core.themes_list(c)
    rm = core.removed_map(c)
    latest = load_latest()

    ok, vault = vault_ok()
    plugins_dir = Path(vault) / ".obsidian" / "plugins" if ok else None
    themes_dir = Path(vault) / ".obsidian" / "themes" if ok else None
    enabled = set(core.read_enabled(plugins_dir)) if plugins_dir else set()

    # 只枚举一次已安装目录，避免对注册表里每个插件都去（网络盘）上 stat 一次
    local = {}
    if plugins_dir and plugins_dir.is_dir():
        for d in plugins_dir.iterdir():
            if not d.is_dir():
                continue
            mf = d / "manifest.json"
            if not mf.exists():
                continue
            try:
                local[d.name] = json.loads(mf.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                local[d.name] = {}
    local_themes = set()
    if themes_dir and themes_dir.is_dir():
        local_themes = {d.name for d in themes_dir.iterdir()
                        if d.is_dir() and (d / "theme.css").exists()}

    out = []
    for e in reg:
        pid = str(e.get("id", ""))
        s = st.get(pid, {})
        old = local.get(pid)
        iv = str(old.get("version", "")) if old else None
        lv = latest.get(pid)
        tag = held_tag(pid, iv) if old else None
        entry = {
            "id": pid,
            "name": e.get("name", pid),
            "author": e.get("author", ""),
            "desc": e.get("description", ""),
            "repo": e.get("repo", ""),
            "downloads": int(s.get("downloads", 0) or 0),
            "installed": iv,
            "enabled": pid in enabled,
            "removed": rm.get(pid.lower(), {}).get("reason") if pid.lower() in rm else None,
        }
        if lv:
            entry["remote_version"] = lv
        if iv and lv and core.newer(lv, iv):
            if tag == lv:
                # 我们已经装了这个发布版，只是作者的 manifest 没改版本号
                entry["tag_ok"] = lv
            else:
                entry["latest"] = lv
        out.append(entry)

    t_out = []
    for t in th:
        name = str(t.get("name", ""))
        installed = name in local_themes
        t_out.append({"name": name, "author": t.get("author", ""),
                      "repo": t.get("repo") or (t.get("url") or "").replace("https://github.com/", ""),
                      "installed": installed})

    _INDEX_CACHE.update({"stamp": stamp, "plugins": out, "themes": t_out})
    n_inst = sum(1 for r in out if r["installed"])
    print(f"[索引] 重建 {time.time() - t0:.2f}s：插件 {len(out)} · 主题 {len(t_out)} · 已装 {n_inst}"
          f" · vault {'可访问' if ok else '不可访问'}", flush=True)
    return _INDEX_CACHE


def refresh_latest(ids: list[str]) -> None:
    """按需解析这些插件的最新版并写入 gui_latest.json（update-check 用）。"""
    c = cfg()
    reg = core.registry(c)
    target = core.obsidian_version(c, None)
    latest = load_latest()
    changed = False
    for pid in ids:
        e = core.find_entry(pid, reg)
        if not e:
            continue
        try:
            res = core.resolve_release(e, c, target)
        except Exception:  # noqa: BLE001
            res = None
        if res:
            latest[pid] = res[0]
            changed = True
    if changed:
        save_latest(latest)
        _INDEX_CACHE["stamp"] = None


# --------------------------------------------------------------------------- #
# README（GitHub）
# --------------------------------------------------------------------------- #
REPO_RE = re.compile(r"^[A-Za-z0-9_.\-]+/[A-Za-z0-9_.\-]+$")
GH_HOSTS = ("raw.githubusercontent.com", "github.com", "objects.githubusercontent.com",
            "media.githubusercontent.com", "user-images.githubusercontent.com")


def readme_cache_dir() -> Path:
    d = core.CACHE_DIR / "readme"
    d.mkdir(parents=True, exist_ok=True)
    return d


def rewrite_md_images(md: str, repo: str, proxies: list[str]) -> str:
    """README 里的图片多为仓库相对路径，浏览器直连必裂；统一改成 raw + 可用代理前缀。"""
    prefix = next((p for p in proxies if p), "")

    def one(m: re.Match) -> str:
        alt, url = m.group(1), m.group(2).strip().strip('"').strip("'")
        if not url or url.startswith("data:"):
            return m.group(0)
        if re.match(r"^[a-z][a-z0-9+.-]*://", url, re.I):
            host = urlparse(url).netloc.lower()
            if host in GH_HOSTS and prefix:
                return f"![{alt}]({prefix}{url})"
            return m.group(0)
        raw = "https://raw.githubusercontent.com/" + repo + "/HEAD/" + url.lstrip("./")
        raw = quote(raw, safe=":/?=&%")  # 路径里带空格的图片，浏览器会截断
        return f"![{alt}]({(prefix + raw) if prefix else raw})"

    return re.sub(r"!\[([^\]]*)\]\(([^)\n]+)\)", one, md)


def rewrite_md_links(md: str, repo: str) -> str:
    """README 里的相对链接（指向仓库内其它 md）改成 GitHub blob 绝对链接，浏览器里才可点。"""
    # 个别 README（如 obsidian-minimal）把链接写成 [text]([url](https://…))，先解包成正常形式
    md = re.sub(r"\[([^\]\n]+)\]\(\[url\]\((https?://[^)\s]+)\)\)", r"[\1](\2)", md)

    def one(m: re.Match) -> str:
        txt, url = m.group(1), m.group(2).strip()
        angled = url.startswith("<") and url.endswith(">")
        u = url[1:-1] if angled else url
        # 个别 README（如 obsidian-minimal）用 [url](https://…) 包装链接，解包回真 URL
        wrap = re.match(r"^\[url\]\((https?://[^)\s]+)\)$", u)
        if wrap:
            return f"[{txt}]({wrap.group(1)})"
        if not u or u.startswith(("#", "mailto:")) or re.match(r"^[a-z][a-z0-9+.-]*://", u, re.I):
            return m.group(0)
        if angled:
            target, rest = u, ""
        else:
            target, _, rest = u.partition(" ")  # 尾部可能是 "标题"
        full = "https://github.com/" + repo + "/blob/HEAD/" + target.lstrip("./")
        return f"[{txt}](<{full}>{rest})"

    return re.sub(r"(?<!!)\[([^\]\n]+)\]\(([^)\n]+)\)", one, md)


def fetch_readme(repo: str) -> tuple[str, str]:
    """返回 (markdown, 来源)。优先 GitHub API，失败回落 raw + gh-proxy 前缀链；磁盘缓存 cache_days 天。"""
    c = cfg()
    f = readme_cache_dir() / (repo.replace("/", "__") + ".md")
    days = float(c.get("cache_days") or 7)
    if f.exists() and (time.time() - f.stat().st_mtime) < days * 86400:
        return f.read_text(encoding="utf-8", errors="replace"), "缓存"
    md, src = None, None
    raw = core.fetch(f"https://api.github.com/repos/{repo}/readme", proxies=[""],
                     timeout=15, tries=1, quiet=True, optional=True)
    if raw:
        try:
            j = json.loads(raw.decode("utf-8", "replace"))
            if isinstance(j, dict) and j.get("content"):
                md = base64.b64decode(j["content"]).decode("utf-8", "replace")
                src = "GitHub API"
        except Exception:  # noqa: BLE001
            md = None
    if md is None:
        for name in ("README.md", "readme.md", "README", "Readme.md"):
            b = core.fetch(f"https://raw.githubusercontent.com/{repo}/HEAD/{name}",
                           proxies=core.proxy_order(c), timeout=20, tries=2,
                           quiet=True, optional=True)
            if b:
                md = b.decode("utf-8", "replace")
                src = "raw/" + name
                break
    if not md:
        raise RuntimeError(f"取不到 {repo} 的 README（仓库可能没有 README，或 GitHub 不通）")
    if len(md) > 200000:
        md = md[:200000] + "\n\n> ⚠️ README 过长已截断，全文见 GitHub 仓库。\n"
    md = rewrite_md_links(rewrite_md_images(md, repo, core.proxy_order(c)), repo)
    try:
        f.write_text(md, encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    return md, src


# --------------------------------------------------------------------------- #
# HTTP
# --------------------------------------------------------------------------- #
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer  # noqa: E402


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):  # 静音访问日志
        pass

    # -- helpers ------------------------------------------------------------
    def send_json(self, obj, status=200):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def read_body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        if not n:
            return {}
        try:
            return json.loads(self.rfile.read(n).decode("utf-8"))
        except Exception:  # noqa: BLE001
            return {}

    # -- routes --------------------------------------------------------------
    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        p = u.path

        if p in ("/", "/index.html"):
            return self.serve_static("index.html")
        if p.startswith("/static/"):
            return self.serve_static(p[len("/static/"):])

        if p == "/api/state":
            ok, vault = vault_ok()
            idx = build_index()
            return self.send_json({
                "app": APP_MARK,
                "version": VERSION,
                "core_version": core.VERSION,
                "vault": vault,
                "vault_ok": ok,
                "config": public_cfg(),
                "cache_ready": bool(idx["plugins"]),
                "counts": {"plugins": len(idx["plugins"]), "themes": len(idx["themes"])},
            })

        if p == "/api/plugins":
            idx = build_index()
            if not idx["plugins"]:
                return self.send_json({"error": "尚未拉取清单（点右上角刷新清单）"})
            kw = [k.lower() for k in (q.get("q", "").split()) if k]
            flt = q.get("filter", "all")
            sort = q.get("sort", "downloads")
            limit = min(int(q.get("limit", "60")), 500)
            off = int(q.get("offset", "0"))
            rows = idx["plugins"]
            if kw:
                rows = [r for r in rows if all(
                    k in " ".join((r["id"], r["name"], r["author"], r["desc"])).lower() for k in kw)]
            if flt == "installed":
                rows = [r for r in rows if r["installed"]]
            elif flt == "updatable":
                rows = [r for r in rows if r.get("latest")]
            elif flt == "uninstalled":
                rows = [r for r in rows if not r["installed"] and not r["removed"]]
            key = {"downloads": lambda r: -r["downloads"],
                   "name": lambda r: r["name"].lower(),
                   "author": lambda r: (r["author"] or "zzz").lower()}[sort]
            rows = sorted(rows, key=key)
            return self.send_json({"total": len(rows), "offset": off,
                                   "items": rows[off:off + limit]})

        if p.startswith("/api/plugins/"):
            pid = p.split("/")[3]
            idx = build_index()
            r = next((x for x in idx["plugins"] if x["id"] == pid), None)
            if not r:
                return self.send_json({"error": f"清单里没有 {pid}"}, 404)
            st = core.stats(cfg()).get(pid, {})
            vers = st.get("versions") or {}
            return self.send_json({**r, "stats_versions": vers,
                                   "stats_updated": st.get("updated")})

        if p == "/api/readme":
            repo = (q.get("repo") or "").strip()
            pid = (q.get("id") or "").strip()
            if not repo and pid:
                idx = build_index()
                row = next((r for r in idx["plugins"] if r["id"].lower() == pid.lower()), None)
                repo = (row or {}).get("repo") or ""
            if not REPO_RE.match(repo):
                return self.send_json({"error": "仓库名不合法或缺失"}, 400)
            try:
                md, src = fetch_readme(repo)
            except Exception as e:  # noqa: BLE001
                return self.send_json({"error": str(e)}, 502)
            return self.send_json({"repo": repo, "source": src, "markdown": md})

        if p == "/api/themes":
            idx = build_index(force=True if q.get("refresh") else False)
            kw = (q.get("q", "") or "").lower()
            rows = idx["themes"]
            if kw:
                rows = [r for r in rows if kw in " ".join((r["name"], r["author"])).lower()]
            return self.send_json({"total": len(rows), "items": rows})

        if p == "/api/installed":
            ok, vault = vault_ok()
            if not ok:
                return self.send_json({"error": vault})
            idx = build_index()
            rows = [r for r in idx["plugins"] if r["installed"]]
            return self.send_json({"items": rows})

        if p == "/api/job":
            with STATE_LOCK:
                run = [j for j in JOBS.values() if j["status"] == "running"]
                recent = sorted((j for j in JOBS.values() if j["status"] != "running"),
                                key=lambda j: j.get("done_at", 0), reverse=True)[:5]
            return self.send_json({"running": run, "recent": recent})

        if p.startswith("/api/job/"):
            jid = p.split("/")[3]
            since = int(q.get("since", "0"))
            with STATE_LOCK:
                j = JOBS.get(jid)
                if not j:
                    return self.send_json({"error": "no such job"}, 404)
                lines = j["log"][since:]
                return self.send_json({**{k: j[k] for k in ("id", "kind", "status")},
                                       "lines": lines, "next": since + len(lines)})

        if p == "/favicon.ico":
            f = HERE / "assets" / "app.ico"
            if not f.is_file():
                return self.send_json({"error": "not found"}, 404)
            data = f.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "image/x-icon")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return

        return self.send_json({"error": "not found"}, 404)

    def do_POST(self):
        p = urlparse(self.path).path

        if p == "/api/install":
            b = self.read_body()
            pid = (b.get("id") or "").strip()
            if not re.fullmatch(r"[\w.-]+", pid):
                return self.send_json({"error": "非法插件 id"})
            ok, msg = vault_ok()
            if not ok:
                return self.send_json({"error": msg})
            verify = bool(b.get("verify", True))
            jid = start_job(f"install:{pid}",
                            lambda: core.install_plugin(pid, cfg(), install_args(verify=verify)))
            if jid is None:
                return self.send_json({"error": "已有任务在跑，稍后再试"})
            return self.send_json({"job": jid})

        if p == "/api/update":
            b = self.read_body()
            ok, msg = vault_ok()
            if not ok:
                return self.send_json({"error": msg})
            ids = b.get("ids") or []
            all_ = bool(b.get("all"))
            if all_ and not ids:
                ids = [r["id"] for r in build_index()["plugins"] if r.get("latest")]
                if not ids:
                    return self.send_json({"nothing": True})
            jid = start_job("update:all" if all_ else f"update:{','.join(ids)[:80]}",
                            lambda: core.cmd_update(cfg(), install_args(
                                refresh=False, all=all_, plugin_ids=ids)) == 0)
            if jid is None:
                return self.send_json({"error": "已有任务在跑，稍后再试"})
            return self.send_json({"job": jid})

        if p == "/api/refresh":
            jid = start_job("refresh", lambda: core.cmd_refresh(cfg(), install_args()) == 0)
            if jid is None:
                return self.send_json({"error": "已有任务在跑，稍后再试"})
            return self.send_json({"job": jid})

        if p == "/api/check-updates":
            ok, msg = vault_ok()
            if not ok:
                return self.send_json({"error": msg})
            idx = build_index()
            ids = [r["id"] for r in idx["plugins"] if r["installed"]]
            jid = start_job("check-updates",
                            lambda: (refresh_latest(ids), True)[1])
            if jid is None:
                return self.send_json({"error": "已有任务在跑，稍后再试"})
            return self.send_json({"job": jid, "count": len(ids)})

        if p == "/api/theme/install":
            b = self.read_body()
            name = (b.get("name") or "").strip()
            if not name:
                return self.send_json({"error": "缺主题名"})
            ok, msg = vault_ok()
            if not ok:
                return self.send_json({"error": msg})
            jid = start_job(f"theme:{name}",
                            lambda: core.cmd_theme_install(cfg(), SimpleNamespace(theme=name)) == 0)
            if jid is None:
                return self.send_json({"error": "已有任务在跑，稍后再试"})
            return self.send_json({"job": jid})

        if p == "/api/enable":
            b = self.read_body()
            ok, vault = vault_ok()
            if not ok:
                return self.send_json({"error": vault})
            pid = (b.get("id") or "").strip()
            pdir = Path(vault) / ".obsidian" / "plugins"
            ids = core.read_enabled(pdir)
            if b.get("enabled"):
                if pid not in ids:
                    ids.append(pid)
            else:
                ids = [i for i in ids if i != pid]
            core.write_enabled(pdir, ids)
            _INDEX_CACHE["stamp"] = None
            return self.send_json({"ok": True})

        if p == "/api/config":
            b = self.read_body()
            c = cfg()
            if "vault" in b:
                v = str(b["vault"]).strip().strip('"')
                if v:
                    c["vault"] = v
            save_cfg()
            _INDEX_CACHE["stamp"] = None
            ok, vault = vault_ok()
            return self.send_json({"ok": True, "vault_ok": ok, "vault": vault,
                                   "config": public_cfg()})

        return self.send_json({"error": "not found"}, 404)

    def serve_static(self, name: str):
        name = name.replace("..", "")
        f = HERE / "static" / name
        if not f.is_file():
            return self.send_json({"error": "not found"}, 404)
        ext = f.suffix
        mime = {".html": "text/html", ".css": "text/css", ".js": "application/javascript",
                ".svg": "image/svg+xml"}.get(ext, "application/octet-stream")
        data = f.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", f"{mime}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def public_cfg() -> dict:
    c = cfg()
    ver, src = detect_obsidian_version()
    return {"vault": c.get("vault"), "cache_days": CACHE_DAYS,
            "obsidian_version": ver, "obsidian_version_src": src,
            "proxies": [p for p in PROXIES if p]}


# --------------------------------------------------------------------------- #
# 启动
# --------------------------------------------------------------------------- #

HEADLESS = not AUTO_OPEN or "--no-window" in sys.argv
WINDOW_TITLE = "Obsidian Plugins & Themes Installer"


def _hide_console():
    """独立窗口起来后把控制台藏掉，看着就是个应用；日志改看 gui.log。"""
    if os.name != "nt":
        return
    try:
        import ctypes

        hwnd = ctypes.windll.kernel32.GetConsoleWindow()
        if hwnd:
            ctypes.windll.user32.ShowWindow(hwnd, 0)  # SW_HIDE
    except Exception:
        pass


def _app_browsers():
    """找本机 Edge / Chrome 可执行文件。"""
    out = []
    for env in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        base = os.environ.get(env)
        if not base:
            continue
        for rel in (
            os.path.join("Microsoft", "Edge", "Application", "msedge.exe"),
            os.path.join("Google", "Chrome", "Application", "chrome.exe"),
        ):
            p = Path(base) / rel
            if p.exists():
                out.append(p)
    return out


# --------------------------------------------------------------------------- #
# 窗口几何：与 Paper-Note（hardware/Paper-Note/papernote/geometry.py + launcher.py）
# 对齐 —— 窗口取显示器 1/2 宽、2/3 高，启动时中心与显示器中心重合。
#
# 只做纯矩形运算、不在这里做 DPI 换算（同一套经过验证的做法）：pywebview 的
# winforms 后端会把 create_window 的 width/height 再按 GetDpiForWindow/96 乘一次，
# 外部再换算一次就会双重缩放（Paper-Note 实测 1920×1080@125% 被摆成 768×576）。
# Windows 上读窗口所在屏的 rcMonitor、写 SetWindowPos，两边同一坐标系，混合缩放也对得上。
# --------------------------------------------------------------------------- #

def _fit_rect(mon_x: int, mon_y: int, mon_w: int, mon_h: int) -> tuple[int, int, int, int]:
    """在矩形 (mon_x, mon_y, mon_w, mon_h) 里放一个 1/2 宽、2/3 高、居中的窗口。

    返回 (width, height, x, y)，与传入矩形同一坐标系。
    """
    if mon_w <= 0 or mon_h <= 0:
        raise ValueError(f"显示器尺寸无效：{mon_w}×{mon_h}")
    w = mon_w // 2
    h = mon_h * 2 // 3
    return w, h, mon_x + (mon_w - w) // 2, mon_y + (mon_h - h) // 2


def _window_handle(win) -> int:
    """窗口句柄：只认 pywebview 自己的 Form（win.native）。

    ⚠️ 不要按标题 FindWindow 兜底：FindWindowW 不区分大小写，标题撞上别的窗口
    就会把别人的窗口改了（Paper-Note v015 误改过同名 Explorer 文件夹窗口）。
    拿不到 native 就返回 0（_wait_handle 会等），不猜。
    """
    try:
        return int(win.native.Handle.ToInt64())
    except Exception:
        return 0


def _window_pid(hwnd: int) -> int:
    """这个窗口属于哪个进程——自检我们改的是不是自己的窗口。

    ⚠️ 必须显式 `import ctypes`：Paper-Note 的 launcher.py 顶部有全局 import ctypes，
    opti 的 server.py 没有（只有 _hide_console 里局部导入）。漏了这行时
    _window_pid 里的 ctypes.windll 抛 NameError，整个窗口定位被跳过、
    退回 create_window 的兜底尺寸（v20261231.001 实测踩坑）。
    """
    import ctypes
    from ctypes import wintypes

    pid = ctypes.wintypes.DWORD(0)
    ctypes.windll.user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
    return int(pid.value)


def _wait_handle(win, timeout: float = 5.0) -> int:
    """等窗口真的建好再取句柄（_window_up 可能比建窗线程先跑）。"""
    t0 = time.time()
    while True:
        hwnd = _window_handle(win)
        if hwnd:
            return hwnd
        if time.time() - t0 > timeout:
            print(f"等了 {timeout}s 仍拿不到窗口句柄")
            return 0
        time.sleep(0.05)


def _place_window(win) -> tuple[int, int, int, int] | None:
    """把窗口摆到它所在显示器的正中，尺寸取该屏 1/2 宽、2/3 高（Win32 直摆）。"""
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        hwnd = _wait_handle(win)
        if not hwnd:
            print("拿不到窗口句柄，跳过尺寸设置")
            return None
        if _window_pid(hwnd) != os.getpid():
            print(f"句柄 {hwnd} 属于别的进程 pid={_window_pid(hwnd)}，不动它")
            return None

        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD),
                        ("rcMonitor", wintypes.RECT),
                        ("rcWork", wintypes.RECT),
                        ("dwFlags", wintypes.DWORD)]

        hmon = user32.MonitorFromWindow(wintypes.HWND(hwnd), 2)      # MONITOR_DEFAULTTONEAREST
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        if not user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
            print("GetMonitorInfoW 失败，跳过尺寸设置")
            return None
        rc = mi.rcMonitor
        mon_w, mon_h = rc.right - rc.left, rc.bottom - rc.top
        w, h, x, y = _fit_rect(rc.left, rc.top, mon_w, mon_h)
        user32.SetWindowPos(wintypes.HWND(hwnd), 0, x, y, w, h,
                            0x0004 | 0x0010 | 0x0020)   # SWP_NOZORDER|SWP_NOACTIVATE|SWP_FRAMECHANGED
        print(f"显示器 {mon_w}×{mon_h} → 窗口 {w}×{h} @ ({x}, {y})")
        return w, h, x, y
    except Exception as exc:
        print(f"窗口定位失败：{exc!r}")
        return None


def _primary_rect() -> tuple[int, int, int, int] | None:
    """主屏 1/2 宽、2/3 高、居中 —— 浏览器 app 模式用。

    这条路径进程没声明 DPI 感知，GetSystemMetrics 给的本来就是逻辑像素，
    和 Chrome 的 --window-size/--window-position 同一套单位。
    """
    if os.name != "nt":
        return None
    try:
        import ctypes

        user32 = ctypes.windll.user32
        w = user32.GetSystemMetrics(0)      # SM_CXSCREEN
        h = user32.GetSystemMetrics(1)
        vw = user32.GetSystemMetrics(7)     # SM_CXVIRTUALSCREEN：整个桌面
        vh = user32.GetSystemMetrics(8)
        if vw < 640 or vh < 480:
            # 没有交互桌面（SSH/服务会话里实测虚拟屏幕是 3×3）→ 数值不可信
            print(f"桌面不可用（虚拟屏幕 {vw}×{vh}），不给浏览器窗口传尺寸")
            return None
        return _fit_rect(0, 0, w, h)
    except Exception as exc:
        print(f"读不到屏幕分辨率：{exc}")
        return None


def _open_app_window(url: str) -> bool:
    """Edge/Chrome 的 app 模式：没有地址栏和标签页的独立窗口。

    --user-data-dir 指到自己的目录，强制起一个专属进程（不复用用户正在用的
    浏览器），进程会阻塞到窗口关闭，关窗口即退出，不留孤儿服务。
    """
    cands = _app_browsers()
    if not cands:
        return False
    profile = core.HOME / "webprofile"
    profile.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(cands[0]),
        f"--app={url}",
        f"--user-data-dir={profile}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-extensions",
    ]
    geo = _primary_rect()         # 浏览器 app 模式：与 pywebview 路径同一套尺寸/位置
    if geo:
        cmd += [f"--window-size={geo[0]},{geo[1]}", f"--window-position={geo[2]},{geo[3]}"]
    else:
        cmd += ["--window-size=1180,820"]
    print(f"独立窗口：{cands[0].name}（app 模式）")
    try:
        subprocess.run(cmd)
        return True
    except Exception as exc:
        print(f"app 窗口失败：{exc}")
        return False


def _open_pywebview(url: str) -> bool:
    """pywebview 原生窗口；没装或起不来就返回 False。"""
    try:
        import webview
    except Exception:
        return False

    win = None

    def _window_up():
        _hide_console()
        # 先按窗口实际所在显示器摆尺寸/位置，再显示，避免先闪一个默认窗口再跳
        geo = _place_window(win)
        if win is not None:
            win.show()
        print(f"独立窗口已打开 · 日志：{GUI_LOG}"
              + (f"  窗口 {geo[0]}×{geo[1]} @ ({geo[2]}, {geo[3]})" if geo else "  （尺寸未设置）"))

    try:
        win = webview.create_window(
            WINDOW_TITLE, url,
            width=1180, height=820,     # 兜底值；Windows 上隐藏建窗后由 _place_window 实摆
            min_size=(360, 400),        # 放宽（原 900×600）：小屏的 1/2 宽不能被最小尺寸顶回去
            hidden=True,                # 摆好再 show
            resizable=True, text_select=True,
        )
        print("独立窗口：pywebview")
        webview.start(_window_up)  # 阻塞到窗口关闭
        return True
    except Exception as exc:
        print(f"pywebview 窗口失败：{exc}")
        return False


def open_window(url: str) -> bool:
    """优先原生窗口，退回浏览器 app 模式。返回 True 表示窗口已经关闭。"""
    return _open_pywebview(url) or _open_app_window(url)


def _probe_existing(port: int) -> bool:
    """这个端口上跑的是不是我们自己的界面（别的程序占着 8899 不算）。"""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/state", timeout=5) as r:
            if r.status != 200:
                return False
            data = json.loads(r.read().decode("utf-8", "replace"))
        return data.get("app") == APP_MARK
    except Exception:
        return False


def bind_server():
    """起服务。返回 (httpd, url, reuse)。

    reuse=True：8899 上已经有本程序在跑，这个进程只负责再开一个窗口；
    httpd=None 且 reuse=False：彻底起不动。
    exe 是 windowed 的，bind 失败不会有任何提示，所以这里必须自己兜住。
    """
    ports = [PORT] + [PORT + i for i in range(1, PORT_TRIES)]
    for port in ports:
        try:
            httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        except OSError as exc:
            if port == PORT and _probe_existing(port):
                print(f"端口 {port} 上已经有本程序在跑 → 复用那个实例，不再起第二个服务")
                return None, f"http://127.0.0.1:{port}", True
            print(f"端口 {port} 被别的程序占用：{exc}")
            continue
        if port != PORT:
            print(f"端口 {PORT} 不可用 → 改用 {port}")
        return httpd, f"http://127.0.0.1:{httpd.server_address[1]}", False

    # 常规端口全被占（极少）：让系统挑一个空闲端口，保证窗口一定打得开
    try:
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        port = httpd.server_address[1]
        print(f"{PORT_TRIES} 个常规端口全被占 → 用系统分配的空闲端口 {port}")
        return httpd, f"http://127.0.0.1:{port}", False
    except OSError as exc:
        print(f"没有任何可用端口：{exc}")
        return None, f"http://127.0.0.1:{PORT}", False


def main():
    print(f"obp-gui {VERSION} · 核心 obsplugins {core.VERSION}")
    print(f"配置目录：{core.HOME}")
    ok, vault = vault_ok()
    print(f"vault：{vault}{'' if ok else '  [!] 未配置或不可访问，打开页面后先设置'}")
    ver, src = detect_obsidian_version()
    print(f"Obsidian：{ver or '未探测到（按官方最新版兼容）'}{f'  [{src}]' if src else ''}")
    print(f"缓存：{CACHE_DAYS} 天 · 代理：{' → '.join(p or '直连' for p in PROXIES)}")
    ages = [a for _, a in cache_report()]
    if any(a is None for a in ages):
        miss = ", ".join(n for n, a in cache_report() if a is None)
        print(f"清单缓存：缺 {miss} → 打开页面后会联网抓取")
    else:
        oldest = max(ages)
        print(f"清单缓存：最旧一份 {oldest:.1f} 天前 · {CACHE_DAYS} 天内直接复用"
              f"{'（已超期，下次请求会重抓）' if oldest >= CACHE_DAYS else ''}")

    httpd, url, reuse = bind_server()

    if reuse:
        # 已有实例在服务：本进程只管再开一个窗口，关窗口就退出，绝不动别人的服务
        if HEADLESS:
            print("已有实例在服务，无窗口模式下本进程直接退出")
            return
        open_window(url)
        print("窗口已关闭（服务由之前那个实例继续提供）")
        return

    if httpd is None:
        print("启动失败：端口起不动，详见 gui.log")
        return

    if HEADLESS:
        print(f"界面：{url}   （无窗口模式，Ctrl+C 停止）")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass
        return

    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    if open_window(url):
        httpd.shutdown()
        print("窗口已关闭 → 服务停止")
        return

    print(f"界面：{url}   （Ctrl+C 停止）")
    try:
        # 走到第三层说明没有任何独立窗口；exe 是 windowed 的，没有控制台可 Ctrl+C，
        # 所以给页面带个标记，让页面自己告诉用户怎么停
        webbrowser.open(url + "?nowindow=1")
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
