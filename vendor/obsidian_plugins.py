#!/usr/bin/env python3
"""obsidian-plugins —— 国内网络下搜索/安装/更新 Obsidian 社区插件与主题。

思路：Obsidian 官方插件市场的后端只是 obsidianmd/obsidian-releases 仓库里的几个
全量 JSON（community-plugins.json ≈3.8MB、community-plugin-stats.json ≈3.5MB），
插件安装包走 github.com/<repo>/releases/download/。国内直连这两条链路都很慢，
所以本工具把全部 GitHub 请求走可配置的反向代理前缀（默认 gh-proxy.com），
本地缓存清单，直接把文件写进 vault 的 .obsidian/plugins/，绕开官方 Browse UI。

只依赖 Python 标准库。所有写入都被限制在 <vault>/.obsidian/plugins|themes 之内。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

VERSION = "1.0.0"
HOME = Path(os.environ.get("OBSIDIAN_PLUGINS_HOME", "~/.obsidianplugins")).expanduser()
CONFIG_PATH = HOME / "config.json"
CACHE_DIR = HOME / "cache"
BACKUP_DIR = HOME / "backups"
HASHES_PATH = HOME / "hashes.json"

RELEASES_REPO = "obsidianmd/obsidian-releases"
REGISTRY_URL = f"https://raw.githubusercontent.com/{RELEASES_REPO}/master/community-plugins.json"
STATS_URL = f"https://raw.githubusercontent.com/{RELEASES_REPO}/master/community-plugin-stats.json"
REMOVED_URL = f"https://raw.githubusercontent.com/{RELEASES_REPO}/master/community-plugins-removed.json"
THEMES_URL = f"https://raw.githubusercontent.com/{RELEASES_REPO}/master/community-css-themes.json"
OBSIDIAN_LATEST_URL = "https://api.github.com/repos/obsidianmd/obsidian-releases/releases/latest"

DEFAULT_PROXIES = [
    "https://gh-proxy.com/",
    "https://ghproxy.net/",
    "",  # 最后尝试直连
]
DEFAULT_VAULT = "/storage/diobsidian"
PLUGIN_FILES = ("main.js", "manifest.json", "styles.css")
VERIFY_SAMPLE_LIMIT = 3_000_000  # 超过这个大小的 main.js，install --verify 不做全量交叉校验
CROSS_CHECK_BUDGET = 25            # install --verify 时备用代理的最长等待
CROSS_CHECK_BUDGET_FORCE = 300     # verify --cross（显式要求）允许更久

HTML_SNIFF = re.compile(rb"^\s*<!DOCTYPE|^\s*<html", re.IGNORECASE)


# --------------------------------------------------------------------------- #
# 配置 / 缓存
# --------------------------------------------------------------------------- #
def load_config() -> dict:
    cfg = {"vault": DEFAULT_VAULT, "obsidian_version": None, "proxies": DEFAULT_PROXIES, "cache_days": 7}
    if CONFIG_PATH.exists():
        try:
            cfg.update(json.loads(CONFIG_PATH.read_text(encoding="utf-8")))
        except Exception as exc:  # noqa: BLE001
            print(f"⚠️  配置文件损坏，使用默认值（{CONFIG_PATH}: {exc}）", file=sys.stderr)
    env_vault = os.environ.get("OBSIDIAN_VAULT")
    if env_vault:
        cfg["vault"] = env_vault
    cfg["proxies"] = cfg["proxies"] or DEFAULT_PROXIES
    return cfg


def save_config(cfg: dict) -> None:
    HOME.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


# --------------------------------------------------------------------------- #
# 网络
# --------------------------------------------------------------------------- #
def _looks_like_html(data: bytes) -> bool:
    return bool(HTML_SNIFF.match(data[:256]))


def fetch(url: str, *, proxies: list[str], timeout: int = 25, tries: int = 2,
          quiet: bool = False, optional: bool = False) -> bytes:
    """抓取 url，依次尝试各代理前缀，失败后退避重试。返回原始字节（空=失败）。

    optional=True 用于 versions.json / styles.css 这类可有可无的文件：
    最多试 2 个前缀、不重试，避免为一个不存在的文件白等几十秒。
    """
    errors: list[str] = []
    if optional:
        proxies = proxies[:2]
    for prefix in proxies:
        target = prefix + url if prefix else url
        # 没有前缀 = 直连海外，在国内基本是超时，给它一个短超时
        to = timeout if prefix else 8
        attempts = 1 if optional else tries
        for attempt in range(attempts):
            try:
                req = urllib.request.Request(
                    target,
                    headers={
                        "User-Agent": f"obsidian-plugins/{VERSION} (self-hosted installer)",
                        "Accept": "*/*",
                    },
                )
                with urllib.request.urlopen(req, timeout=to) as resp:
                    if resp.status != 200:
                        errors.append(f"{resp.status} {target}")
                        break
                    data = resp.read()
                if not data:
                    errors.append(f"空响应 {target}")
                    continue
                if _looks_like_html(data):
                    errors.append(f"代理返回 HTML（拦截页/错误页） {target}")
                    continue
                if prefix:
                    note_proxy(prefix)
                return data
            except urllib.error.HTTPError as exc:
                body = b""
                try:
                    body = exc.read(256)
                except Exception:  # noqa: BLE001
                    pass
                errors.append(f"HTTP {exc.code} {target}")
                # 代理会把上游的 404 原样透传（正文是 "404: Not Found"），
                # 这种情况下换代理也没意义，直接结束。
                if exc.code in (404, 451) and (b"404" in body or b"ot Found" in body or b"ot found" in body):
                    if not quiet:
                        print(f"· 上游无此文件（{url}）", file=sys.stderr)
                    return b""
                break
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{type(exc).__name__} {target}: {exc}")
                if attempt + 1 < attempts:
                    time.sleep(1.5 * (attempt + 1))
    if not quiet:
        print(f"❌ 抓取失败 {url}\n   " + "\n   ".join(errors[-6:]), file=sys.stderr)
    return b""


def proxy_order(cfg: dict) -> list[str]:
    """把上次成功的代理前缀排到最前面。"""
    proxies = list(cfg["proxies"])
    try:
        pref = json.loads((CACHE_DIR / "proxy_pref.json").read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        pref = ""
    if isinstance(pref, str) and pref in proxies:
        proxies = [pref] + [p for p in proxies if p != pref]
    return proxies


def note_proxy(prefix: str) -> None:
    path = CACHE_DIR / "proxy_pref.json"
    try:
        if path.exists() and json.loads(path.read_text(encoding="utf-8")) == prefix:
            return
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(prefix), encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass


def fetch_json(url: str, *, proxies: list[str], quiet: bool = False, optional: bool = False) -> object | None:
    data = fetch(url, proxies=proxies, quiet=quiet, optional=optional)
    if not data:
        return None
    try:
        return json.loads(data.decode("utf-8", errors="replace"))
    except json.JSONDecodeError as exc:
        if not quiet:
            print(f"❌ JSON 解析失败 {url}: {exc}", file=sys.stderr)
        return None


def raw_sources(file_name: str):
    """清单文件的取源顺序（返回 cfg -> [(url, prefixes)]）。

    jsDelivr 实测 1.6MB/s，比 GitHub 代理前缀（~0.2MB/s）快一个数量级；
    但它缓存较久（可能滞后几天），所以只用于变化很慢的清单文件。
    """
    def build(cfg: dict):
        return [
            (f"https://gcore.jsdelivr.net/gh/{RELEASES_REPO}@master/{file_name}", [""]),
            (f"https://raw.githubusercontent.com/{RELEASES_REPO}/master/{file_name}",
             [p for p in proxy_order(cfg) if p]),
            (f"https://raw.githubusercontent.com/{RELEASES_REPO}/master/{file_name}", [""]),
        ]
    return build


def cached_json(name: str, url, cfg: dict, *, force: bool = False, max_age_days: float | None = None) -> object | None:
    """带磁盘缓存的 JSON 抓取（清单文件变化很慢，默认缓存 7 天）。"""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = CACHE_DIR / f"{name}.json"
    max_age = (cfg.get("cache_days", 7) if max_age_days is None else max_age_days)

    def unwrap(obj):
        # 落盘时包了一层 {fetched_at, data}，读回时要解包
        if isinstance(obj, dict) and "fetched_at" in obj and "data" in obj:
            return obj["data"]
        return obj

    if not force and path.exists():
        age = time.time() - path.stat().st_mtime
        if age < max_age * 86400:
            try:
                return unwrap(json.loads(path.read_text(encoding="utf-8")))
            except Exception:  # noqa: BLE001
                pass
    sources = url(cfg) if callable(url) else [(u, proxy_order(cfg)) for u in (url if isinstance(url, list) else [url])]
    data = None
    for u, prefixes in sources:
        data = fetch_json(u, proxies=prefixes, quiet=True)
        if data is not None:
            break
    if data is None:
        if path.exists():  # 网络失败但有过期缓存，用旧的
            print(f"⚠️  在线抓取失败，使用 {int((time.time() - path.stat().st_mtime) / 86400)} 天前的缓存", file=sys.stderr)
            try:
                return unwrap(json.loads(path.read_text(encoding="utf-8")))
            except Exception:  # noqa: BLE001
                return None
        return None
    path.write_text(json.dumps({"fetched_at": int(time.time()), "data": data}, ensure_ascii=False), encoding="utf-8")
    return data


# --------------------------------------------------------------------------- #
# 版本工具
# --------------------------------------------------------------------------- #
def parse_ver(v: str) -> tuple[int, ...]:
    nums = re.findall(r"\d+", str(v or ""))
    return tuple(int(n) for n in nums[:4]) or (0,)


def newer(a: str, b: str) -> bool:
    """a 是否比 b 新（补齐长度后逐位比较）。"""
    pa, pb = parse_ver(a), parse_ver(b)
    n = max(len(pa), len(pb))
    pa += (0,) * (n - len(pa))
    pb += (0,) * (n - len(pb))
    return pa > pb


def obsidian_version(cfg: dict, args_obsidian: str | None) -> str:
    """目标 Obsidian 版本：命令行 > 配置 > 自动查询官方最新 release。"""
    if args_obsidian:
        return args_obsidian
    if cfg.get("obsidian_version"):
        return str(cfg["obsidian_version"])
    latest = CACHE_DIR / "obsidian_latest.json"
    if latest.exists() and time.time() - latest.stat().st_mtime < 86400:
        try:
            return json.loads(latest.read_text(encoding="utf-8"))["data"]["tag_name"].lstrip("v")
        except Exception:  # noqa: BLE001
            pass
    data = fetch_json(OBSIDIAN_LATEST_URL, proxies=[""], quiet=True, optional=True) or fetch_json(
        OBSIDIAN_LATEST_URL, proxies=proxy_order(cfg), quiet=True, optional=True
    )
    tag = (data or {}).get("tag_name", "") if isinstance(data, dict) else ""
    ver = tag.lstrip("v") or "1.12.0"
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    latest.write_text(json.dumps({"fetched_at": int(time.time()), "data": {"tag_name": tag}}, ensure_ascii=False), encoding="utf-8")
    return ver


# --------------------------------------------------------------------------- #
# vault 读写
# --------------------------------------------------------------------------- #
def vault_paths(cfg: dict) -> tuple[Path, Path, Path]:
    vault = Path(cfg["vault"]).expanduser().resolve()
    if not vault.is_dir():
        sys.exit(f"❌ vault 不存在：{vault}\n   用 `init --vault <路径>` 或环境变量 OBSIDIAN_VAULT 指定。")
    ob = vault / ".obsidian"
    plugins = ob / "plugins"
    themes = ob / "themes"
    plugins.mkdir(parents=True, exist_ok=True)
    themes.mkdir(parents=True, exist_ok=True)
    return vault, plugins, themes


def read_enabled(plugins_dir: Path) -> list[str]:
    f = plugins_dir.parent / "community-plugins.json"
    if not f.exists():
        return []
    try:
        ids = json.loads(f.read_text(encoding="utf-8"))
        return ids if isinstance(ids, list) else []
    except Exception:  # noqa: BLE001
        return []


def write_enabled(plugins_dir: Path, ids: list[str]) -> None:
    f = plugins_dir.parent / "community-plugins.json"
    f.write_text(json.dumps(ids, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def enable_plugin(plugins_dir: Path, plugin_id: str) -> bool:
    ids = read_enabled(plugins_dir)
    if plugin_id in ids:
        return False
    ids.append(plugin_id)
    write_enabled(plugins_dir, ids)
    return True


def local_manifest(plugins_dir: Path, plugin_id: str) -> dict | None:
    f = plugins_dir / plugin_id / "manifest.json"
    if not f.exists():
        return None
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None


# --------------------------------------------------------------------------- #
# 清单
# --------------------------------------------------------------------------- #
def registry(cfg: dict, *, force: bool = False) -> list[dict]:
    data = cached_json("community-plugins", raw_sources("community-plugins.json"), cfg, force=force)
    return data if isinstance(data, list) else []


def stats(cfg: dict, *, force: bool = False) -> dict:
    data = cached_json("community-plugin-stats", raw_sources("community-plugin-stats.json"), cfg, force=force)
    return data if isinstance(data, dict) else {}


def removed_map(cfg: dict, *, force: bool = False) -> dict:
    data = cached_json("community-plugins-removed", raw_sources("community-plugins-removed.json"), cfg, force=force)
    if not isinstance(data, list):
        return {}
    return {e.get("id"): e for e in data if isinstance(e, dict)}


def themes_list(cfg: dict, *, force: bool = False) -> list[dict]:
    data = cached_json("community-css-themes", raw_sources("community-css-themes.json"), cfg, force=force)
    return data if isinstance(data, list) else []


def find_entry(plugin_id: str, entries: list[dict]) -> dict | None:
    pid = plugin_id.lower()
    for e in entries:
        if str(e.get("id", "")).lower() == pid:
            return e
    return None


# --------------------------------------------------------------------------- #
# 选版本（复刻 Obsidian 的兼容选择逻辑）
# --------------------------------------------------------------------------- #
def resolve_release(entry: dict, cfg: dict, target_obsidian: str) -> tuple[str, dict] | None:
    """返回 (插件版本, manifest dict)；None 表示拉不到。

    Obsidian 逻辑：读 repo HEAD 的 manifest.json 拿最新版本；若 repo 有 versions.json
    （pluginVersion -> 最低 Obsidian 版本），则从中挑「<= 当前 Obsidian 版本」里最新的那个。
    """
    repo = entry.get("repo") or ""
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        print(f"❌ registry 里 repo 字段异常：{repo!r}", file=sys.stderr)
        return None

    head_manifest = fetch_json(
        f"https://raw.githubusercontent.com/{repo}/HEAD/manifest.json", proxies=proxy_order(cfg)
    )
    if not isinstance(head_manifest, dict) or not head_manifest.get("version"):
        print(f"❌ 取不到 {repo} 的 manifest.json（仓库被删/改名？）", file=sys.stderr)
        return None

    version = str(head_manifest["version"])
    manifest = head_manifest

    versions_json = fetch_json(
        f"https://raw.githubusercontent.com/{repo}/HEAD/versions.json",
        proxies=proxy_order(cfg),
        quiet=True,
        optional=True,
    )
    if isinstance(versions_json, dict) and versions_json:
        ok = []
        for pv, minobs in versions_json.items():
            if parse_ver(minobs) <= parse_ver(target_obsidian):
                ok.append(str(pv))
        if str(head_manifest["version"]) in ok or parse_ver(head_manifest.get("minAppVersion", "0")) <= parse_ver(target_obsidian):
            ok.append(str(head_manifest["version"]))
        if ok:
            best = sorted(ok, key=parse_ver)[-1]
            if best != version:
                rel_manifest = fetch_json(
                    f"https://github.com/{repo}/releases/download/{best}/manifest.json",
                    proxies=proxy_order(cfg),
                    quiet=True,
                    optional=True,
                )
                if isinstance(rel_manifest, dict) and rel_manifest.get("version"):
                    manifest, version = rel_manifest, best
                else:
                    # 该版本 release 里没有 manifest.json，退回 HEAD 版本
                    best = version
            return best, manifest
        print(f"⚠️  {repo} 所有版本都要求 Obsidian > {target_obsidian}，仍尝试最新版本", file=sys.stderr)

    if parse_ver(manifest.get("minAppVersion", "0")) > parse_ver(target_obsidian):
        print(
            f"⚠️  {manifest.get('id')} 要求 Obsidian ≥ {manifest.get('minAppVersion')}，"
            f"当前按 {target_obsidian} 安装，可能无法启用",
            file=sys.stderr,
        )
    return version, manifest


# --------------------------------------------------------------------------- #
# 安装
# --------------------------------------------------------------------------- #
def download_release_files(repo: str, version: str, cfg: dict) -> tuple[dict[str, bytes], str] | None:
    """下载 main.js / manifest.json / styles.css，返回 (文件, 来源)。

    先试 jsDelivr 上该 tag 的仓库文件（实测 1.6MB/s，比 GitHub 代理前缀快一个数量级）；
    manifest.json 里的 version 必须与请求的 tag 一致，否则不采信，退回 GitHub release 代理。
    """
    proxies = [p for p in proxy_order(cfg) if p] or proxy_order(cfg)

    def grab(base: str, prefixes: list[str], quiet_all: bool) -> dict[str, bytes]:
        out: dict[str, bytes] = {}
        with ThreadPoolExecutor(max_workers=3) as pool:
            futs = {pool.submit(fetch, base + name, proxies=prefixes,
                                quiet=quiet_all or name == "styles.css",
                                optional=name == "styles.css"): name for name in PLUGIN_FILES}
            for fut in as_completed(futs):
                out[futs[fut]] = fut.result()
        return out

    def usable(files: dict[str, bytes]) -> bool:
        if not files.get("manifest.json") or not files.get("main.js"):
            return False
        if len(files["main.js"]) < 200:
            return False
        try:
            m = json.loads(files["manifest.json"].decode("utf-8"))
        except Exception:  # noqa: BLE001
            return False
        return str(m.get("version", "")) == version

    out = grab(f"https://gcore.jsdelivr.net/gh/{repo}@{version}/", [""], False)
    if usable(out):
        source = "jsdelivr"
    else:
        out = grab(f"https://github.com/{repo}/releases/download/{version}/", proxies, True)
        source = "gh-proxy"

    for name in ("manifest.json", "main.js"):
        if not out.get(name):
            print(f"❌ 下载 {name} 失败（{repo} v{version}）", file=sys.stderr)
            return None
    if len(out["main.js"]) < 200:
        print(f"❌ main.js 只有 {len(out['main.js'])}B，可疑，中止", file=sys.stderr)
        return None
    return {k: v for k, v in out.items() if v}, source


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_hashes() -> dict:
    try:
        return json.loads(HASHES_PATH.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def save_hashes(h: dict) -> None:
    HOME.mkdir(parents=True, exist_ok=True)
    HASHES_PATH.write_text(json.dumps(h, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def current_pref(cfg: dict) -> str:
    try:
        p = json.loads((CACHE_DIR / "proxy_pref.json").read_text(encoding="utf-8"))
        return p if isinstance(p, str) else ""
    except Exception:  # noqa: BLE001
        return cfg["proxies"][0] if cfg["proxies"] else ""


def fetch_timeboxed(url: str, *, proxies: list[str], seconds: int) -> bytes:
    """带硬预算的抓取：备用代理可能很慢，不能让它把安装拖到几分钟。"""
    out: dict = {}

    def run() -> None:
        try:
            out["d"] = fetch(url, proxies=proxies, quiet=True, optional=True)
        except Exception as exc:  # noqa: BLE001
            out["d"] = b""
            out["e"] = str(exc)

    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(seconds)
    if t.is_alive():
        return b""
    return out.get("d") or b""


def cross_check(repo: str, version: str, expect: str, cfg: dict,
                size_hint: int = 0, force: bool = False) -> bool | None:
    """用「不是当前首选」的代理重新下载 main.js 比对 sha256。

    None = 没做校验（没有第二个可用代理，或文件太大留给显式 verify --cross）。
    """
    pref = current_pref(cfg)
    alts = [p for p in cfg["proxies"] if p and p != pref] or [p for p in cfg["proxies"] if p != pref]
    if not alts:
        print(f"· 跳过交叉校验（没有第二个可用代理；当前只用 {pref or '直连'}）", file=sys.stderr)
        return None
    if not force and size_hint > VERIFY_SAMPLE_LIMIT:
        print(f"· main.js {size_hint:,}B > {VERIFY_SAMPLE_LIMIT:,}B，安装时不做交叉校验"
              f"（备用代理只有 {', '.join(alts)}，太慢）。要查：verify --cross", file=sys.stderr)
        return None
    url = f"https://github.com/{repo}/releases/download/{version}/main.js"
    budget = CROSS_CHECK_BUDGET_FORCE if force else CROSS_CHECK_BUDGET
    for p in alts:
        data = fetch_timeboxed(url, proxies=[p], seconds=budget)
        if not data:
            print(f"· {p or '直连'} 在 {budget}s 内取不到 main.js，跳过", file=sys.stderr)
            continue
        got = sha256(data)
        if got == expect:
            print(f"🔒 交叉校验通过（{p or '直连'}，sha256 {got[:12]}…）")
            return True
        print(f"❌ 交叉校验不一致！{pref or '直连'} 给的是 {expect[:12]}…，"
              f"{p or '直连'} 给的是 {got[:12]}… —— 有链路上被改过，中止写入", file=sys.stderr)
        return False
    print("· 备用代理都取不到 main.js，未做交叉校验", file=sys.stderr)
    return None


def install_plugin(plugin_id: str, cfg: dict, args) -> bool:
    _, plugins_dir, _ = vault_paths(cfg)
    entries = registry(cfg, force=args.refresh)
    entry = find_entry(plugin_id, entries)
    if entry is None:
        rm = removed_map(cfg).get(plugin_id.lower())
        if rm:
            print(f"🚫 {plugin_id} 已被官方下架：{rm.get('reason', '原因未给出')}（已从清单中移除，无法安装）", file=sys.stderr)
        else:
            print(f"❌ 官方清单里没有 {plugin_id}（拼错？用 search 找）", file=sys.stderr)
        return False

    rm = removed_map(cfg).get(plugin_id.lower()) or removed_map(cfg).get(entry.get("id", ""))
    if rm and not args.force:
        print(f"🚫 {plugin_id} 已被官方下架：{rm.get('reason', '原因未给出')}\n   确认要装请加 --force", file=sys.stderr)
        return False

    target = obsidian_version(cfg, args.obsidian)
    resolved = resolve_release(entry, cfg, target)
    if resolved is None:
        return False
    version, manifest = resolved
    manifest_id = str(manifest.get("id", ""))
    if manifest_id.lower() != plugin_id.lower():
        print(f"❌ manifest.id={manifest_id} 与请求的 {plugin_id} 不一致，中止", file=sys.stderr)
        return False

    got = download_release_files(entry["repo"], version, cfg)
    if got is None:
        return False
    files, source = got

    main_hash = sha256(files["main.js"])
    if getattr(args, "verify", False) and cross_check(
            entry["repo"], version, main_hash, cfg, size_hint=len(files["main.js"])) is False:
        return False

    dest = plugins_dir / manifest_id
    old = local_manifest(plugins_dir, manifest_id)
    if old and args.no_overwrite and old.get("version"):
        print(f"⏭  {manifest_id} 已存在 v{old['version']}，--no-overwrite 跳过", file=sys.stderr)
        return True

    if dest.exists():
        stamp = time.strftime("%Y%m%d-%H%M%S")
        bdir = BACKUP_DIR / Path(cfg["vault"]).name / f"{manifest_id}-{stamp}"
        bdir.mkdir(parents=True, exist_ok=True)
        shutil.copytree(dest, bdir / "plugins", dirs_exist_ok=True)
        print(f"🗂  旧版本已备份 → {bdir/'plugins'}")

    dest.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        (dest / name).write_bytes(data)
        print(f"   ✓ {name:<14} {len(data):,} B")

    enabled_now = False
    if not args.no_enable:
        enabled_now = enable_plugin(plugins_dir, manifest_id)

    hashes = load_hashes()
    hashes[manifest_id] = {
        "version": version,
        "repo": entry["repo"],
        "mainjs_sha256": main_hash,
        "mainjs_bytes": len(files["main.js"]),
        "source": source,
        "installed_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    save_hashes(hashes)

    print(
        f"✅ {entry.get('name', manifest_id)}  v{(old or {}).get('version', '—') or '—'} → v{version}"
        f"   [{manifest_id}]（来源 {source}）"
    )
    if manifest.get("isDesktopOnly"):
        print("   ℹ️  isDesktopOnly=true：手机端 Obsidian 不会加载它")
    if enabled_now:
        print(f"   已写入启用列表 .obsidian/community-plugins.json")
    print(f"   写入位置：{dest}")
    return True


# --------------------------------------------------------------------------- #
# 子命令
# --------------------------------------------------------------------------- #
def cmd_init(cfg: dict, args) -> int:
    if args.vault:
        cfg["vault"] = str(Path(args.vault).expanduser())
    if args.obsidian:
        cfg["obsidian_version"] = args.obsidian
    if args.proxy is not None:
        cfg["proxies"] = args.proxy + [""]
    _, plugins_dir, themes_dir = vault_paths(cfg)
    save_config(cfg)
    print(f"配置文件：{CONFIG_PATH}")
    print(f"vault    ：{cfg['vault']}")
    print(f"插件目录 ：{plugins_dir}")
    print(f"主题目录 ：{themes_dir}")
    print(f"Obsidian ：{cfg.get('obsidian_version') or '自动（官方最新 release）'}")
    print(f"代理前缀 ：{', '.join(p or '直连' for p in cfg['proxies'])}")
    return 0


def cmd_refresh(cfg: dict, args) -> int:
    before = {p: (CACHE_DIR / p).stat().st_size if (CACHE_DIR / p).exists() else 0 for p in
              ("community-plugins.json", "community-plugin-stats.json", "community-plugins-removed.json", "community-css-themes.json")}
    t0 = time.time()
    # 串行：gh-proxy 这类镜像对同时几个大文件会限速，并发反而更慢（实测 181s vs 70s）
    reg = registry(cfg, force=True)
    st = stats(cfg, force=True)
    th = themes_list(cfg, force=True)
    rm = removed_map(cfg, force=True)
    obs = obsidian_version(cfg, None)
    print(f"· 4 份清单 + Obsidian 版本，{time.time() - t0:.1f}s；当前代理 "
          f"{current_pref(cfg) or '直连'}；Obsidian 目标 {obs}")
    for k, v in before.items():
        n = (CACHE_DIR / k).stat().st_size if (CACHE_DIR / k).exists() else 0
        print(f"{'✓' if n else '✗'} {k:<34} {n:,} B" + (f"（原 {v:,} B）" if v else ""))
    print(f"清单 {len(reg)} 个插件 / 主题 {len(th)} 个 / 已下架 {len(rm)} 个 / 下载量统计 {len(st)} 个 / 缓存目录 {CACHE_DIR}")
    if not reg:
        print("❌ 清单拉取失败，检查代理前缀（--proxy 或配置文件 proxies）", file=sys.stderr)
        return 1
    return 0


def cmd_search(cfg: dict, args) -> int:
    entries = registry(cfg, force=args.refresh)
    if not entries:
        return 1
    st = stats(cfg)
    kw = [k.lower() for k in args.keywords]
    rows = []
    for e in entries:
        hay = " ".join(str(e.get(f, "")) for f in ("id", "name", "author", "description")).lower()
        if all(k in hay for k in kw):
            s = st.get(e.get("id", ""), {})
            rows.append((int(s.get("downloads", 0) or 0), e.get("id", ""), e.get("name", ""), e.get("author", ""), e.get("repo", "")))
    rows.sort(key=lambda r: -r[0])
    limit = args.limit
    shown = rows[:limit]
    print(f"匹配 {len(rows)} 个（按下载量排序，显示前 {len(shown)}）\n")
    for dl, pid, name, author, repo in shown:
        print(f"{dl:>9,}  {name}")
        print(f"           id: {pid}   author: {author}")
        print(f"           repo: {repo}")
        print()
    if len(rows) > limit:
        print(f"… 另有 {len(rows) - limit} 个匹配，用 --limit 提高上限或加关键词")
    return 0


def cmd_list(cfg: dict, args) -> int:
    _, plugins_dir, _ = vault_paths(cfg)
    entries = registry(cfg)
    enabled = set(read_enabled(plugins_dir))
    dirs = sorted(p.name for p in plugins_dir.iterdir() if p.is_dir() and not p.name.startswith("."))
    if not dirs:
        print("vault 里没有任何第三方插件。")
        return 0
    outdated = 0
    for d in dirs:
        m = local_manifest(plugins_dir, d)
        if not m:
            print(f"⚠️  {d}：缺 manifest.json（安装不完整）")
            continue
        state = "启用" if d in enabled else "未启用"
        line = f"{d:<38} v{m.get('version','?'):<10} {state}"
        entry = find_entry(d, entries)
        if entry:
            rm = removed_map(cfg).get(d)
            if rm:
                line += f"  🚫 已下架（{rm.get('reason','-')}）"
            else:
                resolved = resolve_release(entry, cfg, obsidian_version(cfg, args.obsidian))
                if resolved and newer(resolved[0], str(m.get("version", "0"))):
                    line += f"  ⬆ 可更新 v{resolved[0]}"
                    outdated += 1
        print(line)
    missing = [i for i in enabled if not local_manifest(plugins_dir, i)]
    for i in missing:
        print(f"⚠️  {i}：在启用列表里但插件目录不存在（多半是市场下载失败）")
    print(f"\n共 {len(dirs)} 个插件；{outdated} 个有更新；{len(missing)} 个启用但缺文件。")
    if outdated:
        print("更新：obsidian-plugins update --all")
    return 0


def cmd_info(cfg: dict, args) -> int:
    entries = registry(cfg, force=args.refresh)
    entry = find_entry(args.plugin_id, entries)
    if not entry:
        print(f"❌ 官方清单里没有 {args.plugin_id}", file=sys.stderr)
        return 1
    _, plugins_dir, _ = vault_paths(cfg)
    target = obsidian_version(cfg, args.obsidian)
    resolved = resolve_release(entry, cfg, target)
    version, manifest = resolved or ("?", {})
    s = stats(cfg).get(entry.get("id", ""), {})
    old = local_manifest(plugins_dir, entry["id"])
    print(f"{entry.get('name')}  ({entry.get('id')})")
    print(f"  作者      : {entry.get('author')}")
    print(f"  仓库      : {entry.get('repo')}")
    print(f"  下载量    : {int(s.get('downloads', 0) or 0):,}（最后统计 {s.get('updated','-')}）")
    print(f"  说明      : {entry.get('description')}")
    print(f"  可选版本  : v{version}（目标 Obsidian {target}；要求 ≥ {manifest.get('minAppVersion','-')}）")
    print(f"  仅桌面端  : {manifest.get('isDesktopOnly', False)}")
    print(f"  vault 现状: v{old['version']}" if old and old.get("version") else "  vault 现状: 未安装")
    if old and old.get("version") and newer(version, old["version"]):
        print("  → 有更新，运行：obsidian-plugins install " + entry["id"])
    rm = removed_map(cfg).get(entry.get("id", ""))
    if rm:
        print(f"  🚫 已下架：{rm.get('reason')}")
    return 0


def cmd_install(cfg: dict, args) -> int:
    ok = 0
    for pid in args.plugin_ids:
        print(f"\n=== 安装 {pid} ===")
        if install_plugin(pid, cfg, args):
            ok += 1
    print(f"\n完成 {ok}/{len(args.plugin_ids)}。Obsidian 里「设置 → 第三方插件」刷新即可看到（已启用则重启 Obsidian）。")
    return 0 if ok == len(args.plugin_ids) else 1


def cmd_update(cfg: dict, args) -> int:
    _, plugins_dir, _ = vault_paths(cfg)
    entries = registry(cfg, force=args.refresh)
    if not entries:
        return 1
    if args.all:
        targets = [p.name for p in plugins_dir.iterdir() if p.is_dir() and not p.name.startswith(".")]
    else:
        targets = args.plugin_ids
    if not targets:
        print("用法：update <插件id ...> 或 update --all")
        return 1
    target_ver = obsidian_version(cfg, args.obsidian)
    updated = 0
    for d in targets:
        m = local_manifest(plugins_dir, d)
        if not m:
            print(f"⚠️  {d} 未安装或缺 manifest.json，跳过")
            continue
        entry = find_entry(d, entries)
        if not entry:
            print(f"⚠️  {d} 不在官方清单里（BRAT beta 插件？），跳过")
            continue
        resolved = resolve_release(entry, cfg, target_ver)
        if not resolved:
            print(f"⚠️  {d} 取不到远端版本，跳过")
            continue
        remote, _ = resolved
        if not newer(remote, str(m.get("version", "0"))):
            print(f"= {d:<38} v{m.get('version')} 已是最新")
            continue
        print(f"\n=== 更新 {d}  v{m.get('version')} → v{remote} ===")
        if install_plugin(d, cfg, args):
            updated += 1
    print(f"\n更新了 {updated} 个插件。")
    return 0


def cmd_verify(cfg: dict, args) -> int:
    """比对本地 main.js 与安装时记录的 sha256；--cross 再用另一个代理重新下载比对。"""
    _, plugins_dir, _ = vault_paths(cfg)
    hashes = load_hashes()
    ids = args.plugin_ids or sorted(hashes)
    if not ids:
        print("还没有校验记录（install 时加 --verify 才会有 hash 台账）。")
        return 0
    bad = 0
    for pid in ids:
        path = plugins_dir / pid / "main.js"
        if not path.exists():
            print(f"⚠️  {pid:<36} 本地没有 main.js")
            bad += 1
            continue
        local = sha256(path.read_bytes())
        rec = hashes.get(pid)
        if rec is None:
            print(f"·  {pid:<36} 无安装记录；本地 sha256 {local[:16]}…")
            continue
        same = local == rec["mainjs_sha256"]
        print(("✅ " if same else "❌ ") + f"{pid:<36} v{rec['version']:<10} 本地 {local[:16]}… "
              f"{'==' if same else '!='} 记录 {rec['mainjs_sha256'][:16]}…")
        if not same:
            bad += 1
        if args.cross and rec.get("repo"):
            cross_check(rec["repo"], rec["version"], local, cfg,
                        size_hint=rec.get("mainjs_bytes", 0), force=True)
    return 1 if bad else 0


def cmd_theme_search(cfg: dict, args) -> int:
    themes = themes_list(cfg, force=args.refresh)
    kw = [k.lower() for k in args.keywords]
    rows = [t for t in themes if all(k in " ".join(str(t.get(f, "")) for f in ("name", "author")).lower() for k in kw)]
    for t in rows[: args.limit]:
        print(f"{t.get('name'):<28} 作者 {t.get('author','-'):<20} repo {t.get('repo') or t.get('url','-')}")
    print(f"\n共 {len(rows)} 个匹配。")
    return 0


def cmd_theme_install(cfg: dict, args) -> int:
    themes = themes_list(cfg, force=args.refresh)
    hit = next((t for t in themes if str(t.get("name", "")).lower() == args.theme.lower()), None)
    if not hit:
        print(f"❌ 官方主题清单里没有 {args.theme}（用 theme-search 找）", file=sys.stderr)
        return 1
    repo = hit.get("repo") or (hit.get("url", "") or "").replace("https://github.com/", "")
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo or ""):
        print(f"❌ 主题 repo 字段异常：{repo!r}", file=sys.stderr)
        return 1
    proxies = proxy_order(cfg)
    css = fetch(f"https://raw.githubusercontent.com/{repo}/HEAD/theme.css", proxies=proxies, quiet=True, optional=True)
    if not css:
        info = fetch_json(f"https://api.github.com/repos/{repo}/releases/latest", proxies=proxies, quiet=True, optional=True) or {}
        tag = str(info.get("tag_name", ""))
        if tag:
            css = fetch(f"https://github.com/{repo}/releases/download/{tag}/theme.css",
                        proxies=proxies, quiet=True, optional=True)
    if not css:
        print(f"❌ 取不到 {repo} 的 theme.css", file=sys.stderr)
        return 1
    if len(css) < 500:
        print(f"❌ theme.css 只有 {len(css)}B，可疑，中止", file=sys.stderr)
        return 1
    _, _, themes_dir = vault_paths(cfg)
    dest = themes_dir / hit["name"]
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "theme.css").write_bytes(css)
    print(f"✅ 主题 {hit['name']}  →  {dest/'theme.css'}（{len(css):,} B）")
    print("   Obsidian：设置 → 外观 → CSS 主题 里选择它")
    return 0


# --------------------------------------------------------------------------- #
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="obsidian-plugins",
        description="国内加速安装/更新 Obsidian 社区插件与主题（GitHub 请求走反向代理，直接写入 vault）",
    )
    p.add_argument("--vault", help=f"vault 路径（默认 {DEFAULT_VAULT}）")
    p.add_argument("--obsidian", help="目标 Obsidian 版本，用于挑兼容版本（默认自动查官方最新）")
    p.add_argument("--proxy", nargs="*", metavar="PREFIX", help="GitHub 代理前缀列表，按顺序尝试（默认 gh-proxy.com）")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("init", help="写入配置（vault / Obsidian 版本 / 代理）")
    s.add_argument("--vault", help="vault 路径")
    s.add_argument("--obsidian", help="Obsidian 版本，如 1.12.7")
    s.add_argument("--proxy", nargs="*", help="代理前缀，如 https://gh-proxy.com/")

    s = sub.add_parser("refresh", help="强制重新拉取插件/主题/下架清单到本地缓存")
    s.add_argument("--refresh", action="store_true", help="（等价于强制刷新）")

    s = sub.add_parser("search", help="搜索插件（本地缓存，秒出）")
    s.add_argument("keywords", nargs="+")
    s.add_argument("--limit", type=int, default=15)
    s.add_argument("--refresh", action="store_true")

    s = sub.add_parser("info", help="看某个插件详情与可装版本")
    s.add_argument("plugin_id")
    s.add_argument("--refresh", action="store_true")

    s = sub.add_parser("list", help="列出 vault 已安装插件 + 是否有更新")

    s = sub.add_parser("install", help="安装/覆盖插件")
    s.add_argument("plugin_ids", nargs="+")
    s.add_argument("--refresh", action="store_true")
    s.add_argument("--force", action="store_true", help="允许安装已下架插件")
    s.add_argument("--no-enable", action="store_true", help="只下载文件，不加入启用列表")
    s.add_argument("--no-overwrite", action="store_true", help="已存在则跳过")
    s.add_argument("--verify", action="store_true", help="写入前用另一个代理交叉比对 main.js 的 sha256")

    s = sub.add_parser("update", help="升级已安装插件")
    s.add_argument("plugin_ids", nargs="*")
    s.add_argument("--all", action="store_true")
    s.add_argument("--refresh", action="store_true")
    s.add_argument("--force", action="store_true", help="允许升级到已下架版本")
    s.add_argument("--no-enable", action="store_true")
    s.add_argument("--no-overwrite", action="store_true")
    s.add_argument("--verify", action="store_true", help="写入前用另一个代理交叉比对 main.js 的 sha256")

    s = sub.add_parser("theme-search", help="搜索 CSS 主题")
    s.add_argument("keywords", nargs="*")
    s.add_argument("--limit", type=int, default=20)
    s.add_argument("--refresh", action="store_true")

    s = sub.add_parser("theme-install", help="安装 CSS 主题")
    s.add_argument("theme")
    s.add_argument("--refresh", action="store_true")

    s = sub.add_parser("verify", help="校验已装插件的 main.js hash")
    s.add_argument("plugin_ids", nargs="*")
    s.add_argument("--cross", action="store_true", help="再用另一个代理重新下载比对（查镜像是否篡改）")
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    cfg = load_config()
    if args.vault:
        cfg["vault"] = str(Path(args.vault).expanduser())
    if getattr(args, "proxy", None) is not None:
        cfg["proxies"] = args.proxy + [""]

    handlers = {
        "init": cmd_init,
        "refresh": cmd_refresh,
        "search": cmd_search,
        "info": cmd_info,
        "list": cmd_list,
        "install": cmd_install,
        "update": cmd_update,
        "theme-search": cmd_theme_search,
        "theme-install": cmd_theme_install,
        "verify": cmd_verify,
    }
    return handlers[args.cmd](cfg, args)


if __name__ == "__main__":
    sys.exit(main())
