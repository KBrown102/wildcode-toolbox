# -*- coding: utf-8 -*-
"""WildCode 工具箱的 WebView2 外壳：组件中心与六个功能页都在这里。

    python webui/app.py       只调试外壳
    python main.py            正式入口（单实例、自动启动、右键粉碎都在那边）

界面改动只动 webui/assets；数据一律走 modules/* 的公共接口。
"""

import ctypes
import functools
import http.server
import json
import mimetypes
import os
import re
import secrets
import shutil
import socket
import socketserver
import subprocess
import sys
import threading
import time
import urllib.parse
from ctypes import wintypes

WEBUI_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_DIR = os.path.dirname(WEBUI_DIR)
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

import psutil  # noqa: E402
import webview  # noqa: E402
from PIL import Image  # noqa: E402

from modules import (  # noqa: E402
    app_uninstaller, appinfo, autostart, common, disk_cleaner, icon_extract,
    main_window, memory_cleaner, net_accel, plugins_host, process_manager,
    settings, shell_menu, space_monitor, startup_manager, updater,
)


def _runtime_dir():
    """背景缓存、端口号、调试输出都写这里：装进 Program Files 也写得进。"""
    base = getattr(settings, "CONFIG_DIR", "") or os.path.join(
        os.environ.get("APPDATA", os.path.expanduser("~")), "WildCodeToolbox")
    path = os.path.join(base, "shell")
    try:
        os.makedirs(path, exist_ok=True)
        probe = os.path.join(path, "_w.tmp")
        with open(probe, "w", encoding="utf-8") as handle:
            handle.write("1")
        os.remove(probe)
        return path
    except OSError:
        pass
    fallback = os.path.join(os.environ.get("TEMP", base), "WildCodeToolboxShell")
    try:
        os.makedirs(fallback, exist_ok=True)
    except OSError:
        pass
    return fallback


RUNTIME_DIR = _runtime_dir()
BG_STAMP = os.path.join(RUNTIME_DIR, "_bg.stamp")
BG_EXTS = ("gif", "jpg", "html")                 # 落成的前端背景文件
BG_STALE_EXTS = ("gif", "jpg", "webp", "png", "html", "mp4", "webm")   # 清理时全扫，防早先版本留下的旧文件
BG_MIME = {"gif": "image/gif", "jpg": "image/jpeg", "html": "text/html; charset=utf-8",
           "mp4": "video/mp4", "webm": "video/webm"}
BG_PAGE_EXTS = ("html", "htm")                   # 当页面用，铺在 iframe 里
BG_VIDEO_EXTS = ("mp4", "webm")                  # 当视频用，不复制不转码，直接读源文件
BG_VIDEO_MIME = {"mp4": "video/mp4", "webm": "video/webm"}
BG_FIT = ("cover", "contain", "tile", "center")  # 铺满 / 完整 / 平铺 / 居中
BG_MAX_FRAMES = 90                              # 动图转 GIF 时最多保留的帧数

# 主题包：配色 + 配套背景 + 压暗成套绑定。点一个包，配色/背景/压暗一起换上。
# 五套取自 WildCode 壁纸的「岩灰 / 暮海 / 松风 / 砂野 / 墨笺」，base/panel 决定底色与面板层次。
THEME_PACKS = {
    "rock": {
        "label": "岩灰", "base": "#121316", "panel": "#17181c", "accent": "#8a95a6",
        "fit": "cover", "dim": 32,
    },
    "sea": {
        "label": "暮海", "base": "#0d1219", "panel": "#121821", "accent": "#6f93cd",
        "fit": "cover", "dim": 32,
    },
    "pine": {
        "label": "松风", "base": "#0e1413", "panel": "#131a18", "accent": "#68a089",
        "fit": "cover", "dim": 34,
    },
    "sand": {
        "label": "砂野", "base": "#141110", "panel": "#1a1614", "accent": "#bd875e",
        "fit": "cover", "dim": 36,
    },
    "paper": {
        "label": "墨笺", "base": "#161513", "panel": "#1b1a17", "accent": "#a9997a",
        "fit": "cover", "dim": 40,
    },
}
THEME_ORDER = ["rock", "sea", "pine", "sand", "paper"]
# 旧版主题 id 继续认，已有配置升级后自动落到对应的新主题
THEME_ALIASES = {"deep": "sea", "graphite": "rock", "clay": "sand"}


def normalize_theme_pack_id(pack_id):
    """把主题 id（含旧版别名）规整成当前主题包 id；不认识的回空串。"""
    pid = THEME_ALIASES.get(str(pack_id or "").strip(), str(pack_id or "").strip())
    return pid if pid in THEME_PACKS else ""


def theme_pack_list():
    """给前端的主题包清单（顺序固定，含配色/背景/压暗绑定值）。"""
    return [{"id": pid, **THEME_PACKS[pid]} for pid in THEME_ORDER]


def _theme_pack_file(pack_id):
    """主题包内置背景的绝对路径；包不存在或文件缺失回空串。"""
    pid = normalize_theme_pack_id(pack_id)
    if not pid:
        return ""
    path = os.path.join(BASE_DIR, "assets", "themes", pid, "bg.jpg")
    return path if os.path.isfile(path) else ""


def _theme_pack_id(source):
    """背景源若是内置主题包（theme://<id>），返回规整后的包 id，否则回空串。"""
    source = (source or "").strip()
    if source.startswith("theme://"):
        return normalize_theme_pack_id(source[len("theme://"):])
    return ""

MODE_LABELS = {"direct": "直连 IP", "relay": "分片转发", "ca": "证书模式"}
WINDOW_TITLE = appinfo.APP_TITLE  # 「WildCode 工具箱」，与模块里的 APP_TITLE 同源

u32 = ctypes.WinDLL("user32", use_last_error=True)


# ------------------------------------------------------------------ 背景图
def _bg_candidates():
    """静态图存 _bg.jpg，动图统一存 _bg.gif。"""
    return [os.path.join(RUNTIME_DIR, "_bg." + ext) for ext in BG_EXTS]


def _bg_current():
    for path in _bg_candidates():
        if os.path.isfile(path):
            return path
    return ""


def _clear_bg_files():
    for ext in BG_STALE_EXTS:
        path = os.path.join(RUNTIME_DIR, "_bg." + ext)
        try:
            if os.path.isfile(path):
                os.remove(path)
        except OSError:
            pass


def _bg_page_dir():
    """HTML 背景的源目录。页面里的相对资源（css/js/图）从 /_bgasset/ 取。"""
    source = (settings.load_config().get("app") or {}).get("bgImage") or ""
    ext = os.path.splitext(source)[1].lower().lstrip(".")
    folder = os.path.dirname(os.path.abspath(source)) if source else ""
    if ext not in BG_PAGE_EXTS or not os.path.isdir(folder):
        return ""
    return folder


def _bg_source():
    """配置里那份背景的绝对路径（不存在就回空串）。

    内置主题包用 `theme://<id>` 标识，映射到 assets/themes/<id>/bg.jpg。
    """
    source = ((settings.load_config().get("app") or {}).get("bgImage") or "").strip()
    pack_id = _theme_pack_id(source)
    if pack_id:
        return _theme_pack_file(pack_id)
    if source and os.path.isfile(source):
        return os.path.abspath(source)
    return ""


def _bg_video_source():
    """视频背景的源文件。视频不复制：几十 MB 的文件拷一份没必要，播放直接读原位置。"""
    source = _bg_source()
    if source and os.path.splitext(source)[1].lower().lstrip(".") in BG_VIDEO_EXTS:
        return source
    return ""


def bg_kind():
    """背景是哪一类：image / page / video / ''（没设）。"""
    raw = ((settings.load_config().get("app") or {}).get("bgImage") or "")
    if _theme_pack_id(raw):
        return "image"
    source = _bg_source() or raw
    ext = os.path.splitext(source)[1].lower().lstrip(".")
    if ext in BG_VIDEO_EXTS:
        return "video"
    if ext in BG_PAGE_EXTS:
        return "page"
    if ext:
        return "image"
    return ""


def _stage_bg_page(source):
    """拷一份 HTML 到运行期目录，并在 head 里插 <base>，相对路径才会落到 /_bgasset/。"""
    with open(source, "r", encoding="utf-8-sig", errors="replace") as handle:
        html = handle.read()
    if "<base" not in html.lower():
        tag = '<base href="/_bgasset/">'
        head = re.search(r"<head[^>]*>", html, re.I)
        html = html[:head.end()] + tag + html[head.end():] if head else tag + html
    with open(os.path.join(RUNTIME_DIR, "_bg.html"), "w", encoding="utf-8") as handle:
        handle.write(html)


def bg_url():
    """给前端的相对地址；带 mtime 当版本号，换图后 WebView2 不会拿旧的。

    视频没有落地文件，地址照样拼成 _bg.mp4 —— 后端按这个扩展名去读源文件。
    """
    video = _bg_video_source()
    if video:
        try:
            stamp = int(os.path.getmtime(video))
        except OSError:
            stamp = 0
        return "_bg.%s?v=%d" % (os.path.splitext(video)[1].lower().lstrip("."), stamp)
    path = _bg_current()
    if not path:
        return ""
    try:
        stamp = int(os.path.getmtime(path))
    except OSError:
        stamp = 0
    return "%s?v=%d" % (os.path.basename(path), stamp)


def _animated_to_gif(source, target):
    """把动 WebP / APNG 之类转成 GIF。

    实测 WebView2 的 CSS 背景用动 WebP 只出首帧（`_bg.webp` 正确落地、HTTP 200 image/webp，
    但窗口画面几乎不变），GIF 正常循环，所以动图统一落成 GIF。
    """
    with Image.open(source) as image:
        duration = int(image.info.get("duration") or 100)
        count = int(getattr(image, "n_frames", 1))
        frames = []
        for index in range(min(count, BG_MAX_FRAMES)):
            image.seek(index)
            frame = image.convert("RGBA")
            if frame.size[0] > 1920 or frame.size[1] > 1920:
                frame.thumbnail((1920, 1920), Image.LANCZOS)
            backdrop = Image.new("RGBA", frame.size, (11, 14, 19, 255))
            backdrop.alpha_composite(frame)
            frames.append(backdrop.convert("P", palette=Image.ADAPTIVE, colors=256))
    frames[0].save(target, save_all=True, append_images=frames[1:], duration=duration,
                   loop=0, disposal=2, optimize=False)


def ensure_background():
    """把配置里那张图准备成前端能直接用的文件。

    静态图缩到 1920 长边转 JPEG（体积小）；动图 GIF 原样复制，动 WebP / APNG 转成 GIF。
    之前这里一律 `convert("RGB")` 再存 JPEG，动图只剩第一帧，所以换了 gif / webp 看着"不动"。
    """
    app_conf = settings.load_config().get("app") or {}
    source = _bg_source()
    if not source or not os.path.isfile(source):
        _clear_bg_files()
        try:
            if os.path.isfile(BG_STAMP):
                os.remove(BG_STAMP)
        except OSError:
            pass
        return False
    try:
        stamp = "%s|%d|%d" % (os.path.abspath(source),
                              int(os.path.getmtime(source)),
                              int(os.path.getsize(source)))
        cached = ""
        if os.path.isfile(BG_STAMP):
            with open(BG_STAMP, "r", encoding="utf-8") as handle:
                cached = handle.read().strip()
        ext = os.path.splitext(source)[1].lower().lstrip(".")
        is_video = ext in BG_VIDEO_EXTS
        # 视频不落地文件，所以缓存命中时判 _bg_current() 会一直是空，得单独放行
        if cached == stamp and (is_video or _bg_current()):
            return True

        _clear_bg_files()
        if is_video:
            with open(source, "rb") as handle:     # 只验一下读得动，转码交给浏览器
                handle.read(1)
        elif ext in BG_PAGE_EXTS:
            _stage_bg_page(source)
        else:
            with Image.open(source) as probe:
                animated = bool(getattr(probe, "is_animated", False)) and int(getattr(probe, "n_frames", 1)) > 1
                fmt = (probe.format or "").upper()
            if animated:
                target = os.path.join(RUNTIME_DIR, "_bg.gif")
                if fmt == "GIF":
                    shutil.copyfile(source, target)
                else:
                    _animated_to_gif(source, target)
            else:
                with Image.open(source) as still:
                    try:
                        still.seek(0)
                    except Exception:  # noqa: BLE001
                        pass
                    still = still.convert("RGB")
                    still.thumbnail((1920, 1920), Image.LANCZOS)
                    still.save(os.path.join(RUNTIME_DIR, "_bg.jpg"), "JPEG", quality=84)
        with open(BG_STAMP, "w", encoding="utf-8") as handle:
            handle.write(stamp)
        return True
    except Exception:  # noqa: BLE001
        return False


# ------------------------------------------------------------------ 状态文案
def status_text(plugin, section):
    """卡片状态行。只写这个外壳能保证的事实：配置值 + hosts / 注册表里的真实痕迹。

    新外壳不建组件后台实例（space_watch / shelf / 加速器监听都挂在 Tk 主循环上），
    所以这里不写"运行中"。
    """
    enabled = bool(section.get("enabled", False))
    if plugin.get("statusKind") == "folder":
        # 这个组件没有后台、也没有开关，别用"已停用"误导人
        return "随手打开，不常驻后台"
    if plugin.get("statusKind") == "search":
        return "随手打开，不常驻后台"
    if not enabled:
        return "已停用（开关已关闭）"
    kind = plugin.get("statusKind") or "generic"
    if kind == "space":
        return "已启用 · 阈值 %s GB / 每 %s 分钟" % (
            section.get("thresholdGB", 15), section.get("intervalMinutes", 30))
    if kind == "shelf":
        roots = section.get("roots") or []
        if not roots:
            return "未配置扫描路径 —— 点卡片进配置加路径"
        return "已启用 · %d 个扫描目录" % len(roots)
    if kind == "accel":
        key = plugin.get("managerKey") or plugin.get("id") or ""
        mode = MODE_LABELS.get(str(section.get("mode", "direct")), "直连 IP")
        try:
            entries = net_accel.accel_status(key)
        except Exception:  # noqa: BLE001
            entries = []
        if entries:
            return "%s · hosts 已写入 %d 个域名" % (mode, len(entries))
        return "%s · 尚未测速" % mode
    if kind == "share":
        manager = _share_manager(plugin.get("id") or "")
        if manager is not None and getattr(manager, "section", None):
            try:
                return manager.status_line()
            except Exception:  # noqa: BLE001
                pass
        return "已启用 · 端口 %s" % section.get("port", "-")
    return "已启用"


def snapshot():
    """一次给前端的花括号：插件列表 + 每段的开关状态 + 状态文案 + 计数。"""
    config = settings.load_config()
    plugins = plugins_host.describe()
    cards = []
    enabled_count = 0
    for plugin in plugins:
        section = config.get(plugin["section"]) or {}
        enabled = bool(section.get("enabled", False))
        status = status_text(plugin, section)
        if plugin.get("alwaysOn"):
            enabled = True
        if plugin["id"] == "shredder":
            # 粉碎组件的开关就是注册表里那条右键菜单，以真实状态为准
            installed = _shredder_state()["installed"]
            enabled = installed
            status = "右键菜单已注册" if installed else "右键菜单未注册"
        enabled_count += 1 if enabled else 0
        cards.append({
            "id": plugin["id"],
            "name": plugin["name"],
            "icon": plugin["icon"] or "▣",
            "category": plugin["category"],
            "summary": plugin["summary"] or "（没有声明简介）",
            "detail": plugin["detail"],
            "enabled": enabled,
            "alwaysOn": bool(plugin.get("alwaysOn")),
            "status": status,
        })
    app_conf = config.get("app") or {}
    try:
        is_admin = bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:  # noqa: BLE001
        is_admin = False
    active_theme = normalize_theme_pack_id(app_conf.get("themePack") or app_conf.get("theme")) or "rock"
    return {
        "cards": cards,
        "count": "%d / %d 已启用" % (enabled_count, len(cards)),
        "isAdmin": is_admin,
        "version": appinfo.APP_VERSION,
        "fullVersion": appinfo.version_text(),
        "theme": normalize_theme_pack_id(app_conf.get("theme")) or active_theme,
        "themePack": active_theme,
        "accent": app_conf.get("accent") or "",
        "bgDim": app_conf.get("bgDim", THEME_PACKS[active_theme]["dim"]),
        "bgFit": app_conf.get("bgFit") or "cover",
        "bgKind": bg_kind(),
        "bgMuted": bool(app_conf.get("bgMuted", True)),
        "bgVolume": int(app_conf.get("bgVolume", 40) or 0),
        "bgPaused": bool(app_conf.get("bgPaused", False)),
        "bgUrl": bg_url(),
        "themes": theme_pack_list(),
        "errors": ["%s：%s" % (pid, msg) for pid, msg in plugins_host.errors()],
    }


# ------------------------------------------------------------------ 组件详情
_ACCEL_TEST = {"running": False, "key": "", "error": "", "mapping": 0,
               "failed": [], "finishedAt": 0.0}
_ACCEL_LOCK = threading.Lock()

# 垃圾扫描跑在后台线程里，前端轮询读数；同一时刻只留一个任务
_DISK_JOB = None
_DISK_JOB_LOCK = threading.Lock()
# 清理也走后台：删除过程要能画进度、能取消
_DISK_CLEAN = None
_DISK_CLEAN_LOCK = threading.Lock()


def _space_state():
    """最低剩余磁盘的实时读数，组件详情页的状态条用。"""
    try:
        path, free = space_monitor.lowest_free_bytes()
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "reason": str(exc)}
    if not path:
        return {"ok": False, "reason": "读不到磁盘信息"}
    try:
        total = int(psutil.disk_usage(path).total)
    except Exception:  # noqa: BLE001
        total = 0
    percent = (float(free) / total * 100) if total else 0.0
    return {
        "ok": True, "path": path, "free": int(free), "total": total,
        "freeText": common.format_bytes(free), "totalText": common.format_bytes(total),
        "percent": round(percent, 1),
    }


def _shelf_state(section):
    roots = [str(item) for item in (section.get("roots") or []) if item]
    return {"roots": roots, "count": len(roots)}


def _ca_state_dict():
    try:
        made, trusted, thumb = net_accel.ca_state()
    except Exception:  # noqa: BLE001
        made, trusted, thumb = False, False, ""
    return {"made": bool(made), "trusted": bool(trusted), "thumb": thumb or ""}


def _accel_state(plugin, section):
    key = plugin.manager_key or plugin.id
    names = "GITHUB_DOMAINS" if key == "github" else "STEAM_DOMAINS"
    try:
        entries = net_accel.accel_status(key)
    except Exception:  # noqa: BLE001
        entries = []
    mode = str(section.get("mode") or "direct")
    return {
        "key": key, "mode": mode, "modeLabel": MODE_LABELS.get(mode, mode),
        "entries": entries, "domainCount": len(getattr(net_accel, names, []) or []),
        "ca": _ca_state_dict(),
    }


def _shredder_state():
    try:
        installed = bool(shell_menu.is_installed())
        command = shell_menu.current_command() if installed else ""
    except Exception as exc:  # noqa: BLE001
        return {"installed": False, "command": "", "reason": str(exc)}
    return {"installed": installed, "command": command or ""}


def _clean_values(plugin, values):
    """按组件白名单收字段并转类型；返回 (clean, problems)。"""
    problems = []
    clean = {}
    pid = plugin.id
    if "enabled" in values:
        clean["enabled"] = bool(values.get("enabled"))
    if pid == "space_watch":
        if "thresholdGB" in values:
            try:
                clean["thresholdGB"] = round(max(1.0, float(values.get("thresholdGB"))), 1)
            except (TypeError, ValueError):
                problems.append("阈值要填数字（GB）")
        if "intervalMinutes" in values:
            try:
                clean["intervalMinutes"] = max(1, int(values.get("intervalMinutes")))
            except (TypeError, ValueError):
                problems.append("检查间隔要填整数分钟")
    elif pid == "shelf":
        if "roots" in values:
            roots = []
            for item in list(values.get("roots") or []):
                text = str(item or "").strip()
                if not text or text in roots:
                    continue
                if not os.path.isdir(text):
                    problems.append("路径不存在：%s" % text)
                    continue
                roots.append(text)
            clean["roots"] = roots
        if "intervalMinutes" in values:
            try:
                clean["intervalMinutes"] = max(1, int(values.get("intervalMinutes")))
            except (TypeError, ValueError):
                problems.append("扫描间隔要填整数分钟")
        for key in ("aiEndpoint", "aiModel", "aiKey", "autoExportPath"):
            if key in values:
                clean[key] = str(values.get(key) or "").strip()
        for key in ("aiEnabled", "aiJsonMode", "dockCorner"):
            if key in values:
                clean[key] = bool(values.get(key))
    elif plugin.status_kind == "accel":
        if "mode" in values:
            mode = str(values.get("mode") or "direct").lower()
            if mode not in MODE_LABELS:
                problems.append("加速方式只能是 direct / relay / ca")
            else:
                clean["mode"] = mode
        if "refreshMinutes" in values:
            try:
                clean["refreshMinutes"] = min(720, max(1, int(values.get("refreshMinutes"))))
            except (TypeError, ValueError):
                problems.append("刷新间隔要填 1~720 的整数分钟")
    elif pid == "file_station":
        if "port" in values:
            try:
                port = int(values.get("port"))
            except (TypeError, ValueError):
                port = -1
            if not (1024 <= port <= 65535):
                problems.append("端口要填 1024~65535 的整数")
            else:
                clean["port"] = port
        if "remoteEnabled" in values:
            clean["remoteEnabled"] = bool(values.get("remoteEnabled"))
        for key in ("tunnelExe", "tunnelConfigDir", "tunnelName", "publicUrl"):
            if key in values:
                clean[key] = str(values.get(key) or "").strip()
        if "accessCode" in values:
            code = "".join(str(values.get("accessCode") or "").split())
            if code and not re.fullmatch(r"[A-Za-z0-9]{4,12}", code):
                problems.append("访问码用 4–12 位字母或数字")
            clean["accessCode"] = code
        if "allowRoot" in values:
            clean["allowRoot"] = bool(values.get("allowRoot"))
        if "defaultDest" in values:
            dest = str(values.get("defaultDest") or "").strip()
            if not dest:
                problems.append("默认上传位置不能为空")
            elif not os.path.isdir(dest):
                problems.append("默认上传位置不存在：%s" % dest)
            else:
                clean["defaultDest"] = dest
    return clean, problems


def _accel_test_worker(plugin):
    """直连模式测速并写 hosts；结果记进 _ACCEL_TEST 给前端轮询。"""
    key = plugin.manager_key or plugin.id
    if key == "github":
        domains = list(getattr(net_accel, "GITHUB_DOMAINS", []) or [])
        pool = list(getattr(net_accel, "GITHUB_IP_POOL", []) or [])
    else:
        domains = list(getattr(net_accel, "STEAM_DOMAINS", []) or [])
        pool = list(getattr(net_accel, "STEAM_IP_POOL", []) or [])
    mapping, failed, error = {}, [], ""
    try:
        mapping, failed = net_accel.direct_mapping(key, domains, pool)
    except Exception as exc:  # noqa: BLE001
        error = "%s: %s" % (type(exc).__name__, exc)
    if mapping:
        plain = {domain: [ip for ip, _ms in rows] for domain, rows in mapping.items()}
        try:
            net_accel.apply_accel(key, plain)
            net_accel.save_ipcache(key, plain)
        except Exception as exc:  # noqa: BLE001
            error = "%s: %s" % (type(exc).__name__, exc)
    elif not error:
        error = "全部域名校验失败，hosts 保持原样"
    with _ACCEL_LOCK:
        _ACCEL_TEST.update({"running": False, "key": key, "error": error,
                            "mapping": len(mapping), "failed": list(failed),
                            "finishedAt": time.time()})


def _apply_shredder():
    """启动时让右键菜单与配置对齐。粉碎组件不依赖 Tk，在这个进程里就能应用。"""
    try:
        plugin = plugins_host.get("shredder")
        if plugin is None:
            return
        section = settings.load_config().get(plugin.section) or {}
        manager = plugins_host.create_manager(plugin, None, {})
        if manager is not None:
            manager.apply(section)
    except Exception:  # noqa: BLE001
        pass


def _open_shred_window():
    """调起一个粉碎窗口（独立进程，走 main.py --shred）。"""
    if getattr(sys, "frozen", False):
        argv = [sys.executable, "--shred"]
    else:
        argv = [sys.executable, os.path.join(BASE_DIR, "main.py"), "--shred"]
    subprocess.Popen(argv, cwd=BASE_DIR, close_fds=True)


def _open_shelf_window():
    """调起项目便签独立进程（main.py --app shelf）。

    主外壳不承载 shelf 后台，便签浮窗跑在这个独立进程里；详情页按钮从这里拉起。
    """
    if getattr(sys, "frozen", False):
        argv = [sys.executable, "--app", "shelf"]
    else:
        argv = [sys.executable, os.path.join(BASE_DIR, "main.py"), "--app", "shelf"]
    subprocess.Popen(argv, cwd=BASE_DIR, close_fds=True)


_SHARE_IDS = ("file_station",)
FILE_STATION_DOC_URL = "https://github.com/KBrown102/wildcode-toolbox/blob/main/plugins/file_station/CONFIG.md"


def _share_manager(plugin_id):
    plugin = plugins_host.get(plugin_id)
    if plugin is None or plugin.id not in _SHARE_IDS:
        return None
    return plugins_host.create_manager(plugin, None, {})


def _apply_share_section(plugin_id, section):
    manager = _share_manager(plugin_id)
    if manager is None:
        return None
    try:
        manager.apply(section)
    except Exception as exc:  # noqa: BLE001
        manager.last_error = "%s: %s" % (type(exc).__name__, exc)
    return manager


def _apply_share_plugins():
    config = settings.load_config()
    for pid in _SHARE_IDS:
        plugin = plugins_host.get(pid)
        if plugin is None:
            continue
        _apply_share_section(pid, config.get(plugin.section) or {})


def _stop_share_plugins():
    for pid in _SHARE_IDS:
        try:
            manager = _share_manager(pid)
            if manager is not None:
                manager.stop()
        except Exception:  # noqa: BLE001
            pass


# ------------------------------------------------------------------ 文件搜索组件
_SEARCH_ID = "file_search"
SEARCH_DOC_URL = "https://github.com/KBrown102/wildcode-toolbox/blob/main/plugins/file_search/README.md"
SEARCH_SAVE_KEYS = ("drives", "excludeDirs", "includeHidden", "sortBy", "sortDesc", "kind")
SEARCH_SORT_KEYS = ("name", "path", "size", "mtime")
SEARCH_KINDS = ("all", "file", "dir")


def _search_manager():
    plugin = plugins_host.get(_SEARCH_ID)
    if plugin is None:
        return None
    try:
        return plugins_host.create_manager(plugin, None, {})
    except Exception:  # noqa: BLE001
        return None


def _search_values(section):
    """配置里的搜索选项过一遍：坏值退回默认，前端不用再防。"""
    section = section if isinstance(section, dict) else {}
    drives = []
    for item in section.get("drives") or []:
        text = str(item or "").strip().replace("/", "\\").rstrip("\\")
        if len(text) == 1 and text.isalpha():
            text += ":"
        if len(text) == 2 and text[1] == ":" and text[0].isalpha():
            root = text[0].upper() + ":\\"
            if root not in drives:
                drives.append(root)
    excludes = []
    for item in section.get("excludeDirs") or []:
        text = str(item or "").strip().replace("/", "\\")
        if text and text not in excludes:
            excludes.append(text)
    sort_by = str(section.get("sortBy") or "name").lower()
    if sort_by not in SEARCH_SORT_KEYS:
        sort_by = "name"
    kind = str(section.get("kind") or "all").lower()
    if kind not in SEARCH_KINDS:
        kind = "all"
    return {
        "drives": drives,
        "excludeDirs": excludes,
        "includeHidden": bool(section.get("includeHidden", False)),
        "sortBy": sort_by,
        "sortDesc": bool(section.get("sortDesc", False)),
        "kind": kind,
    }


def _stop_search_plugins():
    try:
        manager = _search_manager()
        if manager is not None:
            manager.stop()
    except Exception:  # noqa: BLE001
        pass


def _open_widget_window(plugin_id):
    """给 webApp 组件（文件夹 / 文件搜索）单独开一个窗口进程。"""
    plugin = plugins_host.get(plugin_id)
    if plugin is None:
        return False
    if getattr(sys, "frozen", False):
        argv = [sys.executable, "--app", plugin.id]
    else:
        argv = [sys.executable, os.path.join(BASE_DIR, "main.py"), "--app", plugin.id]
    try:
        subprocess.Popen(argv, cwd=BASE_DIR, close_fds=True)
        return True
    except OSError:
        return False


# ------------------------------------------------------------------ 文件夹组件
_FOLDER_ID = "folder"
# 原始字节的读取令牌：页面里的 URL 里带着它，别的网页猜不到
FOLDER_RAW_TOKEN = secrets.token_hex(16)
FOLDER_DOC_URL = "https://github.com/KBrown102/wildcode-toolbox/blob/main/plugins/folder/README.md"
FOLDER_SAVE_KEYS = ("bookmarks", "places", "tabs", "activeTab", "previewOpen",
                    "sortBy", "sortDesc", "showHidden")
FOLDER_PLACE_KEYS = ("desktop", "downloads", "documents", "pictures", "music",
                     "videos", "home")


def _folder_manager():
    plugin = plugins_host.get(_FOLDER_ID)
    if plugin is None:
        return None
    try:
        return plugins_host.create_manager(plugin, None, {})
    except Exception:  # noqa: BLE001
        return None


def _folder_raw_url(path):
    return "/folder_raw?p=%s&t=%s" % (urllib.parse.quote(path, safe=""), FOLDER_RAW_TOKEN)


def _folder_values(section):
    """把配置里的值过一遍，坏值退回默认，前端不用再防。"""
    bookmarks = []
    for item in section.get("bookmarks") or []:
        if not isinstance(item, dict):
            continue
        path = str(item.get("path") or "").strip()
        if not path:
            continue
        name = str(item.get("name") or "").strip() or os.path.basename(path.rstrip("\\")) or path
        bookmarks.append({"name": name, "path": path})
    tabs = [str(item) for item in (section.get("tabs") or []) if str(item or "").strip()]
    places = []
    for item in section.get("places") or []:
        if isinstance(item, str) and item in FOLDER_PLACE_KEYS:
            places.append(item)
        elif isinstance(item, dict) and str(item.get("path") or "").strip():
            places.append({
                "name": str(item.get("name") or "").strip(),
                "path": str(item.get("path") or "").strip(),
            })
    active = section.get("activeTab", 0)
    try:
        active = max(0, int(active))
    except (TypeError, ValueError):
        active = 0
    sort_by = str(section.get("sortBy") or "name")
    if sort_by not in ("name", "mtime", "size"):
        sort_by = "name"
    return {
        "bookmarks": bookmarks,
        "places": places,
        "tabs": tabs,
        "activeTab": active,
        "previewOpen": bool(section.get("previewOpen", True)),
        "sortBy": sort_by,
        "sortDesc": bool(section.get("sortDesc", False)),
        "showHidden": bool(section.get("showHidden", False)),
    }


# ------------------------------------------------------------------ JS API
class Api(object):
    def __init__(self):
        self.window = None
        self._maximized = False
        self._restore = None
        # 列表页的缓存：前端用下标操作行，这里记住上次列出来的对象
        self._apps = []
        self._startup = []
        self._update_info = None
        self._dl = {"busy": False, "percent": 0, "done": 0, "total": 0,
                    "rate": 0, "path": "", "error": "", "started": 0.0}
        self._dl_lock = threading.Lock()

    # ---- 数据
    def bootstrap(self):
        return snapshot()

    def toggle(self, plugin_id, value):
        config = settings.load_config()
        plugin = plugins_host.get(plugin_id)
        if plugin is None:
            return {"ok": False, "message": "没有这个组件：%s" % plugin_id}
        section = config.get(plugin.section)
        if section is None:
            return {"ok": False, "message": "配置里没有 %s 这一段" % plugin.section}
        section["enabled"] = bool(value)
        note = ""
        if plugin_id in _SHARE_IDS:
            manager = _apply_share_section(plugin_id, section)
            if manager is not None and value:
                running = getattr(getattr(manager, "controller", None), "is_running", False)
                if not running:
                    section["enabled"] = False
                    settings.save_config(config)
                    data = snapshot()
                    card = next((c for c in data["cards"] if c["id"] == plugin_id), None)
                    return {"ok": False, "card": card, "count": data["count"],
                            "message": "启动失败：%s" % (getattr(manager, "last_error", "") or "端口可能被占用")}
                note = " · " + manager.status_line()
        if not settings.save_config(config):
            return {"ok": False, "message": "无法写入配置文件"}
        data = snapshot()
        card = next((c for c in data["cards"] if c["id"] == plugin_id), None)
        return {"ok": True, "card": card, "count": data["count"],
                "message": "%s 已%s%s" % (plugin.name, "启用" if value else "停用", note)}

    # ---- 组件详情
    def _plugin_card(self, plugin_id):
        for card in snapshot()["cards"]:
            if card["id"] == plugin_id:
                return card
        return None

    def _plugin_detail(self, plugin_id):
        plugin = plugins_host.get(plugin_id)
        if plugin is None:
            return {"ok": False, "reason": "没有这个组件：%s" % plugin_id}
        config = settings.load_config()
        section = dict(config.get(plugin.section) or {})
        meta = {"id": plugin.id, "statusKind": plugin.status_kind,
                "managerKey": plugin.manager_key}
        data = {
            "ok": True, "id": plugin.id, "name": plugin.name,
            "icon": plugin.icon or "▣", "category": plugin.category,
            "version": plugin.version, "summary": plugin.summary,
            "detailDesc": plugin.detail_desc or plugin.summary,
            "section": plugin.section, "detail": plugin.detail,
            "statusKind": plugin.status_kind, "managerKey": plugin.manager_key,
            "enabled": bool(section.get("enabled", False)),
            "status": status_text(meta, section),
            "values": section,
        }
        if plugin.id == "file_station":
            data["docUrl"] = FILE_STATION_DOC_URL
        if plugin.id == _FOLDER_ID:
            manager = _folder_manager()
            values = _folder_values(section)
            data["docUrl"] = FOLDER_DOC_URL
            data["values"] = values
            data["token"] = FOLDER_RAW_TOKEN
            data["alwaysOn"] = True
            data["status"] = "随手打开，不常驻后台"
            try:
                data["folder"] = (manager.state(values) if manager is not None
                                  else {"ok": False, "reason": "文件夹组件没装上"})
            except Exception as exc:  # noqa: BLE001
                data["folder"] = {"ok": False, "reason": "%s: %s" % (type(exc).__name__, exc)}
        if plugin.id == _SEARCH_ID:
            manager = _search_manager()
            values = _search_values(section)
            data["docUrl"] = SEARCH_DOC_URL
            data["values"] = values
            data["alwaysOn"] = True
            data["status"] = "随手打开，不常驻后台"
            try:
                data["search"] = (manager.state(values) if manager is not None
                                  else {"ok": False, "reason": "文件搜索组件没装上"})
            except Exception as exc:  # noqa: BLE001
                data["search"] = {"ok": False, "reason": "%s: %s" % (type(exc).__name__, exc)}
        if plugin.id == "space_watch":
            data["space"] = _space_state()
        elif plugin.id == "shelf":
            data["shelf"] = _shelf_state(section)
        elif plugin.status_kind == "accel":
            data["accel"] = _accel_state(plugin, section)
            with _ACCEL_LOCK:
                data["test"] = dict(_ACCEL_TEST)
        elif plugin.id == "shredder":
            state = _shredder_state()
            data["shredder"] = state
            data["status"] = ("右键菜单已注册" if state["installed"]
                             else "右键菜单未注册")
        elif plugin.id in _SHARE_IDS:
            manager = _apply_share_section(plugin.id, section)
            if manager is not None:
                try:
                    data["share"] = manager.snapshot()
                except Exception as exc:  # noqa: BLE001
                    data["share"] = {"ok": False, "reason": "%s: %s" % (type(exc).__name__, exc)}
                data["status"] = manager.status_line()
                err = data["share"].get("error")
                if err and not data["share"].get("running"):
                    data["status"] = err
        return data

    def plugin_detail(self, plugin_id):
        return self._plugin_detail(plugin_id)

    def plugin_save(self, plugin_id, values):
        plugin = plugins_host.get(plugin_id)
        if plugin is None:
            return {"ok": False, "reason": "没有这个组件：%s" % plugin_id}
        if not isinstance(values, dict):
            return {"ok": False, "reason": "参数不是对象"}
        clean, problems = _clean_values(plugin, values)
        if problems:
            return {"ok": False, "reason": "；".join(problems)}
        config = settings.load_config()
        section = config.get(plugin.section)
        if not isinstance(section, dict):
            section = {}
        config[plugin.section] = section
        if plugin.id == "file_station":
            manager = _share_manager(plugin.id)
            if manager is not None:
                try:
                    manager.update_options(
                        access_code=clean["accessCode"] if "accessCode" in clean else None,
                        allow_root=clean["allowRoot"] if "allowRoot" in clean else None,
                        default_dest=clean["defaultDest"] if "defaultDest" in clean else None,
                    )
                except Exception as exc:  # noqa: BLE001
                    message = getattr(exc, "message", "") or str(exc)
                    return {"ok": False, "reason": message}
        section.update(clean)
        if not settings.save_config(config):
            return {"ok": False, "reason": "无法写入配置文件"}
        note = ""
        if plugin.id == "shredder":
            manager = plugins_host.create_manager(plugin, None, {})
            if manager is not None:
                try:
                    manager.apply(section)
                    note = getattr(manager, "message", "") or ""
                except Exception as exc:  # noqa: BLE001
                    note = "右键菜单更新失败：%s" % exc
        elif plugin.id in _SHARE_IDS:
            manager = _apply_share_section(plugin.id, section)
            if manager is not None:
                if section.get("enabled") and not getattr(getattr(manager, "controller", None), "is_running", False):
                    note = "服务启动失败：%s" % (getattr(manager, "last_error", "") or "端口可能被占用")
                else:
                    note = manager.status_line() if section.get("enabled") else ""
        data = self._plugin_detail(plugin_id)
        data["card"] = self._plugin_card(plugin_id)
        data["note"] = note
        data["message"] = "%s 配置已保存%s" % (plugin.name, ("（%s）" % note) if note else "")
        return data

    def plugin_action(self, plugin_id, action, payload=None):
        plugin = plugins_host.get(plugin_id)
        if plugin is None:
            return {"ok": False, "reason": "没有这个组件：%s" % plugin_id}
        action = str(action or "")
        payload = payload or {}
        if plugin.id == _FOLDER_ID:
            return self._folder_action(plugin, action, payload)
        if plugin.id == _SEARCH_ID:
            return self._search_action(plugin, action, payload)
        if action == "space_check":
            return {"ok": True, "space": _space_state()}
        if action == "shelf_add_root":
            return self._pick_folder()
        if action in ("shelf_refresh", "shelf_export"):
            return {"ok": False,
                    "reason": "便签窗口跑在组件自己的进程里，这个外壳只负责改配置"}
        if action == "accel_test":
            with _ACCEL_LOCK:
                if _ACCEL_TEST.get("running"):
                    return {"ok": False, "reason": "正在测速，等这一轮结束"}
                _ACCEL_TEST.update({"running": True, "key": plugin.manager_key or plugin.id,
                                    "error": "", "mapping": 0, "failed": [],
                                    "finishedAt": 0.0})
            threading.Thread(target=_accel_test_worker, args=(plugin,),
                             daemon=True).start()
            return {"ok": True, "reason": "已开始测速（约 10~30 秒）"}
        if action == "accel_status":
            with _ACCEL_LOCK:
                state = dict(_ACCEL_TEST)
            section = settings.load_config().get(plugin.section) or {}
            return {"ok": True, "test": state, "accel": _accel_state(plugin, section)}
        if action == "accel_clear":
            key = plugin.manager_key or plugin.id
            try:
                net_accel.clear_accel(key)
            except Exception as exc:  # noqa: BLE001
                return {"ok": False, "reason": "移除 hosts 条目失败：%s" % exc}
            return {"ok": True, "accel": _accel_state(plugin, {}),
                    "reason": "hosts 里的加速条目已移除"}
        if action == "ca_install":
            ok, error = net_accel.install_ca()
            return {"ok": bool(ok), "ca": _ca_state_dict(),
                    "reason": error or "根证书已装进当前用户的受信任根证书库"}
        if action == "ca_uninstall":
            ok, error = net_accel.uninstall_ca()
            return {"ok": bool(ok), "ca": _ca_state_dict(),
                    "reason": error or "根证书已从系统信任库移除"}
        if action == "shred_open":
            _open_shred_window()
            return {"ok": True, "reason": "已打开粉碎窗口"}
        if action == "shelf_open":
            _open_shelf_window()
            return {"ok": True, "reason": "已打开便签窗口"}
        if action in ("menu_install", "menu_remove"):
            want = action == "menu_install"
            config = settings.load_config()
            section = config.get(plugin.section)
            if not isinstance(section, dict):
                section = {}
            config[plugin.section] = section
            section["enabled"] = want
            settings.save_config(config)
            note = ""
            manager = plugins_host.create_manager(plugin, None, {})
            if manager is not None:
                try:
                    manager.apply(section)
                    note = getattr(manager, "message", "") or ""
                except Exception as exc:  # noqa: BLE001
                    note = "右键菜单操作失败：%s" % exc
            return {"ok": True, "shredder": _shredder_state(), "reason": note,
                    "card": self._plugin_card(plugin.id)}
        if plugin.id in _SHARE_IDS:
            return self._share_action(plugin, action, payload)
        return {"ok": False, "reason": "不认识的动作：%s" % action}

    def _folder_action(self, plugin, action, payload):
        manager = _folder_manager()
        if manager is None:
            return {"ok": False, "reason": "文件夹组件没装上"}
        path = str(payload.get("path") or "")
        if action == "folder_state":
            section = settings.load_config().get(plugin.section) or {}
            values = _folder_values(section)
            return {"ok": True, "folder": manager.state(values), "values": values,
                    "token": FOLDER_RAW_TOKEN}
        if action == "folder_list":
            try:
                return manager.list_dir(
                    path,
                    show_hidden=bool(payload.get("showHidden")),
                    sort_by=str(payload.get("sortBy") or "name"),
                    sort_desc=bool(payload.get("sortDesc")),
                )
            except Exception as exc:  # noqa: BLE001
                return {"ok": False, "reason": "%s: %s" % (type(exc).__name__, exc), "path": path}
        if action == "folder_preview":
            try:
                result = manager.preview(path)
            except Exception as exc:  # noqa: BLE001
                return {"ok": False, "reason": "%s: %s" % (type(exc).__name__, exc)}
            if result.get("ok") and result.pop("raw", False):
                target = (result.get("info") or {}).get("path") or path
                result["url"] = _folder_raw_url(target)
            return result
        if action == "folder_open":
            return manager.open_path(path)
        if action == "folder_reveal":
            return manager.reveal(path)
        if action == "folder_copy":
            result = manager.copy_path(path)
            result["reason"] = "路径已复制" if result.get("ok") else "写剪贴板失败"
            return result
        if action == "folder_mkdir":
            result = manager.mkdir(path, str(payload.get("name") or ""))
            if result.get("ok"):
                result["reason"] = "文件夹建好了"
            return result
        if action == "folder_info":
            return manager.info(path)
        if action == "folder_save":
            return self._folder_save(plugin, payload)
        if action == "folder_pick":
            return self._pick_folder()
        return {"ok": False, "reason": "不认识的动作：%s" % action}

    def _folder_save(self, plugin, payload):
        """只收白名单里的字段，写进配置就当恢复现场用。"""
        config = settings.load_config()
        section = config.get(plugin.section)
        if not isinstance(section, dict):
            section = {}
        config[plugin.section] = section
        incoming = {key: payload[key] for key in FOLDER_SAVE_KEYS if key in payload}
        values = _folder_values(dict(section, **incoming))
        section.update(values)
        section["enabled"] = True
        if not settings.save_config(config):
            return {"ok": False, "reason": "无法写入配置文件"}
        return {"ok": True, "values": values}

    def _search_action(self, plugin, action, payload):
        manager = _search_manager()
        if manager is None:
            return {"ok": False, "reason": "文件搜索组件没装上"}
        payload = payload if isinstance(payload, dict) else {}

        def current_values():
            section = settings.load_config().get(plugin.section) or {}
            return _search_values(section)

        if action == "search_state":
            values = current_values()
            try:
                return {"ok": True, "search": manager.state(values), "values": values}
            except Exception as exc:  # noqa: BLE001
                return {"ok": False, "reason": "%s: %s" % (type(exc).__name__, exc)}
        if action == "search_query":
            try:
                return manager.query(payload)
            except Exception as exc:  # noqa: BLE001
                return {"ok": False, "reason": "%s: %s" % (type(exc).__name__, exc)}
        if action == "search_open":
            return manager.open_path(payload.get("path"))
        if action == "search_reveal":
            return manager.reveal(payload.get("path"))
        if action == "search_copy":
            return manager.copy_path(payload.get("path"))
        if action == "search_rebuild":
            values = current_values()
            manager.rebuild(values)
            return {"ok": True, "search": manager.state(values),
                    "reason": "已清空旧索引，开始重新扫描"}
        if action == "search_save":
            config = settings.load_config()
            section = config.get(plugin.section)
            if not isinstance(section, dict):
                section = {}
            config[plugin.section] = section
            incoming = {key: payload[key] for key in SEARCH_SAVE_KEYS if key in payload}
            values = _search_values(dict(section, **incoming))
            section.update(values)
            section["enabled"] = True
            if not settings.save_config(config):
                return {"ok": False, "reason": "无法写入配置文件"}
            state = manager.state(values)
            note = "索引范围已更新，正在重建索引" if state.get("building") else "搜索设置已保存"
            return {"ok": True, "values": values, "search": state, "message": note}
        if action == "search_pick":
            return self._pick_folder()
        if action == "search_cache_pick":
            picked = self.pick_dir()
            if not picked.get("ok"):
                return picked
            if not picked.get("path"):
                return {"ok": True, "canceled": True}
            manager.sync_cache_location()
            values = current_values()
            return {"ok": True, "path": picked.get("path"), "search": manager.state(values),
                    "message": "缓存目录已改为：%s" % picked.get("path")}
        if action == "search_cache_reset":
            if not settings.save_app(cacheDir=""):
                return {"ok": False, "reason": "配置写不进去"}
            manager.sync_cache_location()
            values = current_values()
            path = settings.cache_dir()
            return {"ok": True, "path": path, "search": manager.state(values),
                    "message": "缓存目录已恢复默认：%s" % path}
        if action == "search_cache_open":
            root = manager.cache_root()
            try:
                os.makedirs(root, exist_ok=True)
                os.startfile(root)  # noqa: S606 - 用户自己的缓存目录
            except OSError as exc:
                return {"ok": False, "reason": "打不开缓存目录：%s" % exc}
            return {"ok": True, "path": root}
        return {"ok": False, "reason": "不认识的动作：%s" % action}

    def _share_snapshot(self, manager):
        try:
            return manager.snapshot() if manager is not None else {"ok": False, "reason": "组件不可用"}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "reason": "%s: %s" % (type(exc).__name__, exc)}

    def _share_action(self, plugin, action, payload):
        manager = _share_manager(plugin.id)
        if manager is None:
            return {"ok": False, "reason": "组件管理器不可用"}
        if action in ("share_refresh", "share_tunnel_status"):
            return {"ok": True, "share": self._share_snapshot(manager)}
        if action in ("share_start", "share_stop"):
            want = action == "share_start"
            config = settings.load_config()
            section = config.get(plugin.section)
            if not isinstance(section, dict):
                section = {}
                config[plugin.section] = section
            section["enabled"] = want
            settings.save_config(config)
            manager = _apply_share_section(plugin.id, section) or manager
            snap = self._share_snapshot(manager)
            if want and not snap.get("running"):
                section["enabled"] = False
                settings.save_config(config)
                manager.stop()
                return {"ok": False, "reason": "启动失败：%s" % (snap.get("error") or "端口可能被占用"),
                        "share": self._share_snapshot(manager), "card": self._plugin_card(plugin.id)}
            reason = ("服务已启动 · 端口 %s" % snap.get("port")) if want else "服务已停止"
            return {"ok": True, "reason": reason, "share": snap, "card": self._plugin_card(plugin.id)}
        if action == "share_choose_dest":
            picked = self._pick_folder()
            if not picked.get("ok"):
                return picked
            path = picked.get("path") or ""
            if not path:
                return {"ok": True, "reason": ""}
            try:
                manager.set_default_dest(path)
            except Exception as exc:  # noqa: BLE001
                return {"ok": False, "reason": getattr(exc, "message", "") or str(exc)}
            return {"ok": True, "reason": "默认上传位置已更新", "path": path,
                    "share": self._share_snapshot(manager)}
        if action == "share_open_dest":
            snap = manager.snapshot()
            path = snap.get("defaultDest") or ""
            if not path or not os.path.isdir(path):
                return {"ok": False, "reason": "默认上传位置不存在，先更换一个文件夹"}
            try:
                os.startfile(path)
            except Exception as exc:  # noqa: BLE001
                return {"ok": False, "reason": str(exc)}
            return {"ok": True, "reason": "已在资源管理器打开默认上传位置"}
        if action == "share_open_page":
            import webbrowser
            snap = manager.snapshot()
            local = snap.get("localUrl") or ""
            if not local:
                return {"ok": False, "reason": "服务还没启动"}
            url = local.rstrip("/") + "/"
            try:
                webbrowser.open(url)
            except Exception as exc:  # noqa: BLE001
                return {"ok": False, "reason": str(exc)}
            return {"ok": True, "reason": "已在浏览器打开本机页面"}
        if action == "share_firewall":
            result = manager.request_firewall()
            return {"ok": bool(result.get("ok")), "reason": result.get("reason", ""),
                    "share": self._share_snapshot(manager)}
        if action in ("share_tunnel_start", "share_tunnel_stop"):
            result = manager.tunnel_action("start" if action.endswith("start") else "stop")
            return {"ok": bool(result.get("ok")), "reason": result.get("reason", ""),
                    "share": self._share_snapshot(manager), "card": self._plugin_card(plugin.id)}
        if action == "share_import_remote":
            picked = self._pick_folder()
            if not picked.get("ok"):
                return picked
            source = picked.get("path") or ""
            if not source:
                return {"ok": True, "reason": ""}
            from modules import tunnel_runner
            config = settings.load_config()
            section = config.get(plugin.section)
            if not isinstance(section, dict):
                section = {}
                config[plugin.section] = section
            dest_dir = os.path.join(settings.CONFIG_DIR, "data", "tunnels", plugin.id)
            try:
                fields = tunnel_runner.import_remote(
                    source, dest_dir,
                    public_url=str(section.get("publicUrl") or ""),
                    tunnel_name=str(section.get("tunnelName") or ""),
                )
            except Exception as exc:  # noqa: BLE001
                return {"ok": False, "reason": str(exc)}
            section.update({k: v for k, v in fields.items() if v})
            settings.save_config(config)
            manager = _apply_share_section(plugin.id, section) or manager
            return {"ok": True, "reason": "已导入外网隧道配置（凭据已复制到工具箱数据目录）",
                    "share": self._share_snapshot(manager)}
        if action == "folder_add":
            picked = self._pick_folder()
            if not picked.get("ok"):
                return picked
            path = picked.get("path") or ""
            if not path:
                return {"ok": True, "reason": ""}
            try:
                manager.add_folder(path, writable=bool(payload.get("writable")))
            except Exception as exc:  # noqa: BLE001
                return {"ok": False, "reason": getattr(exc, "message", "") or str(exc)}
            return {"ok": True, "reason": "已添加共享文件夹", "share": self._share_snapshot(manager),
                    "card": self._plugin_card(plugin.id)}
        if action == "folder_remove":
            try:
                removed = manager.remove_folder(str(payload.get("id") or ""))
            except Exception as exc:  # noqa: BLE001
                return {"ok": False, "reason": str(exc)}
            return {"ok": bool(removed), "reason": "已移除共享文件夹" if removed else "文件夹不在列表里",
                    "share": self._share_snapshot(manager), "card": self._plugin_card(plugin.id)}
        if action == "folder_rename":
            try:
                manager.rename_folder(str(payload.get("id") or ""), str(payload.get("name") or ""))
            except Exception as exc:  # noqa: BLE001
                return {"ok": False, "reason": getattr(exc, "message", "") or str(exc)}
            return {"ok": True, "reason": "文件夹名称已更新", "share": self._share_snapshot(manager)}
        if action == "folder_toggle_write":
            writable = bool(payload.get("writable"))
            try:
                manager.set_folder_writable(str(payload.get("id") or ""), writable)
            except Exception as exc:  # noqa: BLE001
                return {"ok": False, "reason": getattr(exc, "message", "") or str(exc)}
            return {"ok": True, "reason": "已设为可上传" if writable else "已改为只读",
                    "share": self._share_snapshot(manager), "card": self._plugin_card(plugin.id)}
        return {"ok": False, "reason": "不认识的动作：%s" % action}

    def _pick_folder(self):
        """只弹目录选择框，不写任何配置。"""
        try:
            picked = self.window.create_file_dialog(webview.FOLDER_DIALOG)
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "path": "", "reason": "%s: %s" % (type(exc).__name__, exc)}
        path = picked[0] if picked else ""
        if not path:
            return {"ok": True, "path": ""}
        return {"ok": True, "path": os.path.abspath(path)}

    def refresh(self):
        return snapshot()

    # ---- 内存
    def memory_status(self):
        info = memory_cleaner.get_memory_info()
        details = memory_cleaner.get_memory_details()
        tops = memory_cleaner.get_top_processes(8)
        for row in tops:
            exe = icon_extract.exe_from_pid(row["pid"])
            row["exe"] = exe or ""
        return {
            "total": info["total"],
            "used": info["used"],
            "available": info["available"],
            "percent": info["percent"],
            "commitUsed": info["page_total"] - info["page_available"],
            "commitTotal": info["page_total"],
            "standby": details.get("standby") if details.get("ok") else None,
            "free": details.get("free_zero") if details.get("ok") else None,
            "detailsOk": bool(details.get("ok")),
            "tops": [{"name": r["name"], "pid": r["pid"], "memory": r["memory"],
                      "exe": r.get("exe", "")} for r in tops],
        }

    def memory_clean(self):
        result = memory_cleaner.empty_working_sets()
        flushed = memory_cleaner.flush_system_cache()
        return {
            "success": result.get("success", 0),
            "failed": result.get("failed", 0),
            "trimmed": result.get("trimmed", 0),
            "freed": result.get("freed", 0),
            "cacheFlushed": bool(flushed),
        }

    def memory_purge(self):
        before = memory_cleaner.get_memory_details()
        result = memory_cleaner.purge_standby()
        after = memory_cleaner.get_memory_details()
        return {
            "ok": bool(result.get("ok")),
            "error": result.get("error", ""),
            "before": {"standby": before.get("standby"), "free": before.get("free_zero")}
            if before.get("ok") else None,
            "after": {"standby": after.get("standby"), "free": after.get("free_zero")}
            if after.get("ok") else None,
        }

    def memory_flush(self):
        return bool(memory_cleaner.flush_system_cache())

    # ---- 垃圾清理
    def disk_targets(self):
        return [{"name": t["name"], "path": t["path"], "desc": t["desc"],
                 "category": t.get("category") or "临时文件",
                 "kind": t.get("kind") or disk_cleaner.DIR_KIND,
                 "needAdmin": bool(t.get("need_admin")),
                 "exists": True if t.get("kind") == disk_cleaner.RECYCLE_KIND
                           else os.path.isdir(t["path"])}
                for t in disk_cleaner.get_targets()]

    def disk_scan_start(self):
        """起一次后台扫描，立即返回。前端靠 disk_scan_state 轮询画进度。"""
        global _DISK_JOB
        targets = disk_cleaner.get_targets()
        if not targets:
            return {"running": False, "finished": True, "total": 0, "done": 0,
                    "files": 0, "size": 0, "elapsed": 0, "items": []}
        with _DISK_JOB_LOCK:
            if _DISK_JOB is not None and _DISK_JOB.running:
                return _DISK_JOB.state()
            _DISK_JOB = disk_cleaner.ScanJob(targets)
        return _DISK_JOB.start()

    def disk_scan_state(self):
        job = _DISK_JOB
        if job is None:
            return {"running": False, "finished": False, "total": 0, "done": 0,
                    "files": 0, "size": 0, "elapsed": 0, "items": []}
        return job.state()

    def disk_scan(self):
        rows = []
        for target in disk_cleaner.get_targets():
            stats = disk_cleaner.scan_target(
                target["path"], kind=target.get("kind") or disk_cleaner.DIR_KIND)
            rows.append({"path": target["path"], "name": target["name"],
                         "size": stats["size"], "files": stats["files"]})
        return rows

    def disk_clean(self, paths):
        targets = [t for t in disk_cleaner.get_targets() if t["path"] in set(paths or [])]
        if not targets:
            return {"error": "没有选中可清理的位置"}
        summary = disk_cleaner.clean_targets(targets)
        return {
            "deleted": summary["deleted"],
            "failed": summary["failed"],
            "freed": summary["freed"],
            "results": [{"name": r["name"], "deleted": r["deleted"],
                         "failed": r["failed"], "freed": r["freed"],
                         "errors": r["errors"][:5]} for r in summary["results"]],
        }

    def disk_clean_start(self, paths):
        """起一次后台清理，立即返回。前端轮询 disk_clean_state 画进度页。"""
        global _DISK_CLEAN
        targets = [t for t in disk_cleaner.get_targets() if t["path"] in set(paths or [])]
        if not targets:
            return {"running": False, "finished": True, "cancelled": False, "total": 0,
                    "done": 0, "filesTotal": 0, "filesDone": 0, "deleted": 0, "failed": 0,
                    "freed": 0, "elapsed": 0, "items": []}
        with _DISK_CLEAN_LOCK:
            if _DISK_CLEAN is not None and _DISK_CLEAN.running:
                return _DISK_CLEAN.state()
            _DISK_CLEAN = disk_cleaner.CleanJob(targets)
        return _DISK_CLEAN.start()

    def disk_clean_state(self):
        job = _DISK_CLEAN
        if job is None:
            return {"running": False, "finished": False, "cancelled": False, "total": 0,
                    "done": 0, "filesTotal": 0, "filesDone": 0, "deleted": 0, "failed": 0,
                    "freed": 0, "elapsed": 0, "items": []}
        return job.state()

    def disk_clean_cancel(self):
        job = _DISK_CLEAN
        if job is None or not job.running:
            return {"running": False, "cancelled": True, "finished": True}
        return job.cancel()

    def open_path(self, path):
        if path == disk_cleaner.RECYCLE_PATH:
            subprocess.Popen(["explorer.exe", "shell:RecycleBinFolder"])
            return True
        common.open_path(path)
        return True

    def open_folder(self, path):
        return common.open_containing_folder(path)

    # ---- 进程管理
    def process_list(self):
        rows = process_manager.list_processes(with_cpu=False)
        try:
            process_manager.sample_cpu(rows)
        except Exception:  # noqa: BLE001
            pass
        return [{
            "pid": row["pid"],
            "name": row["name"],
            "cpu": round(float(row.get("cpu") or 0.0), 1),
            "memory": row.get("memory") or 0,
            "status": row.get("status") or "",
            "user": row.get("user") or "",
            "exe": row.get("exe") or "",
            "protected": bool(row.get("protected")),
        } for row in rows]

    def process_detail(self, pid):
        detail = process_manager.get_process_detail(int(pid))
        created = detail.get("create_time")
        if created:
            detail["create_text"] = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(created))
        else:
            detail["create_text"] = ""
        return detail

    def process_kill(self, pid, force=False):
        return process_manager.kill_process(int(pid), force=bool(force))

    def process_suspend(self, pid):
        return process_manager.suspend_process(int(pid))

    def process_resume(self, pid):
        return process_manager.resume_process(int(pid))

    # ---- 应用卸载
    def apps_list(self):
        apps = app_uninstaller.list_installed_apps()
        self._apps = apps
        return [{
            "name": app.get("name") or "",
            "version": app.get("version") or "",
            "publisher": app.get("publisher") or "",
            "installDate": app.get("install_date") or "",
            "sizeKb": app.get("size_kb") or 0,
            "location": (app.get("install_location") or "").strip().strip('"'),
            "keyPath": app.get("key_path") or "",
            "uninstallString": app.get("uninstall_string") or "",
        } for app in apps]

    def app_action(self, index, action, silent=False):
        try:
            app = self._apps[int(index)]
        except (IndexError, ValueError):
            return {"ok": False, "reason": "程序列表已变化，请刷新后重试"}
        if action == "open":
            result = app_uninstaller.open_install_location(app)
            return {"ok": bool(result.get("ok")), "reason": result.get("reason", "")}
        result = app_uninstaller.uninstall_app(app, silent=bool(silent))
        return {"ok": bool(result.get("ok")), "reason": result.get("reason", ""),
                "command": result.get("command", "")}

    def app_command(self, index, silent=False):
        try:
            app = self._apps[int(index)]
        except (IndexError, ValueError):
            return ""
        try:
            return app_uninstaller.build_uninstall_command(app, silent=bool(silent))
        except Exception:  # noqa: BLE001
            return app.get("uninstall_string") or ""

    # ---- 启动项
    def startup_list(self):
        items = startup_manager.list_items()
        self._startup = items
        return [{
            "name": item.get("name") or "",
            "command": item.get("command") or "",
            "label": item.get("label") or "",
            "enabled": bool(item.get("enabled")),
        } for item in items]

    def startup_action(self, index, action):
        try:
            item = self._startup[int(index)]
        except (IndexError, ValueError):
            return {"ok": False, "reason": "启动项列表已变化，请刷新后重试"}
        if action == "enable":
            result = startup_manager.enable_item(item)
        elif action == "disable":
            result = startup_manager.disable_item(item)
        else:
            result = startup_manager.delete_item(item)
        return {"ok": bool(result.get("ok")), "reason": result.get("reason", "")}

    def startup_add(self, name, command, hive="HKCU"):
        result = startup_manager.add_item(str(name or ""), str(command or ""), str(hive or "HKCU"))
        return {"ok": bool(result.get("ok")), "reason": result.get("reason", "")}

    def pick_file(self):
        """选一个可执行文件（添加启动项时用）。"""
        try:
            picked = self.window.create_file_dialog(
                webview.OPEN_DIALOG, allow_multiple=False,
                file_types=("程序 (*.exe)", "所有文件 (*.*)"))
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "path": "", "reason": "%s: %s" % (type(exc).__name__, exc)}
        path = picked[0] if picked else ""
        return {"ok": True, "path": path}

    # ---- 设置
    def settings_get(self):
        config = settings.load_config()
        app_conf = config.get("app") or {}
        update_conf = config.get("update") or {}
        try:
            autostart_on = bool(autostart.is_enabled())
        except Exception:  # noqa: BLE001
            autostart_on = False
        active_theme = normalize_theme_pack_id(app_conf.get("themePack") or app_conf.get("theme")) or "rock"
        return {
            "version": appinfo.APP_VERSION,
            "portable": not updater.installed_by_setup(),
            "theme": normalize_theme_pack_id(app_conf.get("theme")) or active_theme,
            "themePack": active_theme,
            "accent": app_conf.get("accent") or "",
            "bgImage": app_conf.get("bgImage") or "",
            "bgUrl": bg_url(),
            "themes": theme_pack_list(),
            "bgFit": app_conf.get("bgFit") or "cover",
            "bgKind": bg_kind(),
            "bgMuted": bool(app_conf.get("bgMuted", True)),
            "bgVolume": int(app_conf.get("bgVolume", 40) or 0),
            "bgPaused": bool(app_conf.get("bgPaused", False)),
            "bgDim": int(app_conf.get("bgDim", THEME_PACKS[active_theme]["dim"]) or 0),
            "closeAction": app_conf.get("closeAction") or "tray",
            "hideHint": bool(app_conf.get("hideHint", True)),
            "trayMetrics": bool(app_conf.get("trayMetrics", True)),
            "cacheDir": settings.cache_dir(),
            "configDir": settings.CONFIG_DIR,
            "updateAuto": bool(update_conf.get("auto", True)),
            "updateInterval": int(update_conf.get("interval_hours") or 24),
            "updateSkipped": update_conf.get("skipped") or "",
            "updateRepo": updater.repo_name() or "",
            "updateLast": updater.last_check_text(),
            "autostart": autostart_on,
        }

    def settings_set(self, key, value):
        allowed = {"theme", "themePack", "accent", "bgImage", "bgFit", "bgDim", "closeAction",
                   "hideHint", "trayMetrics", "cacheDir",
                   "bgMuted", "bgVolume", "bgPaused",
                   "updateAuto", "updateInterval"}
        if key not in allowed:
            return {"ok": False, "reason": "不认识的设置项：%s" % key}
        if key == "themePack":
            pack_id = normalize_theme_pack_id(value)
            if not pack_id:
                return {"ok": False, "reason": "没有这个主题包：%s" % value}
            value = pack_id
        if key == "bgFit" and str(value) not in BG_FIT:
            return {"ok": False, "reason": "展示方式只有 cover / contain / tile / center"}
        if key == "bgVolume":
            try:
                value = max(0, min(100, int(value)))
            except (TypeError, ValueError):
                return {"ok": False, "reason": "音量要是 0-100 的整数"}
        if key == "bgDim":
            try:
                value = max(0, min(100, int(value)))
            except (TypeError, ValueError):
                return {"ok": False, "reason": "暗度要是 0-100 的整数"}
        if key == "updateAuto":
            updater.toggled_auto(bool(value))
            return {"ok": True, "reason": ""}
        if key == "updateInterval":
            if not updater.set_interval(value):
                return {"ok": False, "reason": "间隔填 1~720 之间的整数小时"}
            return {"ok": True, "reason": ""}
        ok = settings.save_app(**{key: value})
        if key == "bgImage":
            ensure_background()
        return {"ok": bool(ok), "reason": "" if ok else "无法写入配置文件"}

    def apply_theme_pack(self, pack_id):
        """整套套用主题包：配色 + 内置背景 + 压暗一次落盘，避免多次往返中途不一致。"""
        raw_id = str(pack_id or "").strip()
        pack_id = normalize_theme_pack_id(raw_id)
        if not pack_id:
            return {"ok": False, "reason": "没有这个主题包：%s" % raw_id}
        pack = THEME_PACKS[pack_id]
        ok = settings.save_app(
            theme=pack_id, themePack=pack_id,
            bgImage="theme://%s" % pack_id,
            bgFit=pack["fit"], bgDim=pack["dim"],
        )
        if not ok:
            return {"ok": False, "reason": "配置写不进去"}
        ensure_background()
        app_conf = settings.load_config().get("app") or {}
        return {
            "ok": True,
            "theme": pack_id,
            "themePack": pack_id,
            "accent": app_conf.get("accent") or "",
            "bgFit": pack["fit"],
            "bgDim": pack["dim"],
            "bgKind": bg_kind(),
            "bgUrl": bg_url(),
            "themes": theme_pack_list(),
        }

    def bg_pick(self):
        """弹系统文件选择框挑背景，返回新路径（取消返回空串）。图片、动图、html 页面、视频都行。"""
        try:
            picked = self.window.create_file_dialog(
                webview.OPEN_DIALOG, allow_multiple=False,
                file_types=("背景 (*.jpg;*.jpeg;*.png;*.webp;*.gif;*.html;*.htm;*.mp4;*.webm)",
                            "图片 (*.jpg;*.jpeg;*.png;*.webp;*.gif)",
                            "视频 (*.mp4;*.webm)",
                            "HTML 页面 (*.html;*.htm)", "所有文件 (*.*)"))
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "path": "", "reason": "%s: %s" % (type(exc).__name__, exc)}
        path = picked[0] if picked else ""
        if not path:
            return {"ok": True, "path": ""}
        ext = os.path.splitext(path)[1].lower().lstrip(".")
        if ext not in ("jpg", "jpeg", "png", "webp", "gif") and \
                ext not in BG_PAGE_EXTS and ext not in BG_VIDEO_EXTS:
            return {"ok": False, "path": "", "reason": "这个扩展名用不了：.%s" % ext}
        if not settings.save_app(bgImage=path):
            return {"ok": False, "path": "", "reason": "配置写不进去"}
        ensure_background()
        return {"ok": True, "path": path, "bgUrl": bg_url()}

    def bg_clear(self):
        settings.save_app(bgImage="")
        ensure_background()
        return {"ok": True, "bgUrl": ""}

    def pick_dir(self):
        """选缓存目录。"""
        try:
            picked = self.window.create_file_dialog(webview.FOLDER_DIALOG)
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "path": "", "reason": "%s: %s" % (type(exc).__name__, exc)}
        path = picked[0] if picked else ""
        if not path:
            return {"ok": True, "path": ""}
        if not settings.save_app(cacheDir=os.path.abspath(path)):
            return {"ok": False, "path": "", "reason": "配置写不进去"}
        return {"ok": True, "path": settings.cache_dir()}

    def autostart_set(self, enabled):
        try:
            ok = autostart.set_enabled(bool(enabled))
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "reason": str(exc)}
        return {"ok": bool(ok), "enabled": bool(autostart.is_enabled()),
                "reason": "" if ok else "注册表 Run 项不可写（可能需要管理员）"}

    def cache_dir_open(self):
        path = settings.cache_dir()
        os.startfile(path)  # noqa: S606 - 用户自己指定的目录
        return path

    def open_url(self, url):
        import webbrowser
        webbrowser.open(str(url))
        return True

    def restart_app(self):
        import subprocess
        if getattr(sys, "frozen", False):
            # 打包后由 exe 自己重启自己（main.py 的默认路径就是这套外壳）
            cmd = [sys.executable]
            cwd = os.path.dirname(os.path.abspath(sys.executable))
        else:
            cmd = [sys.executable, os.path.join(WEBUI_DIR, "app.py")]
            cwd = BASE_DIR
        threading.Timer(1.0, lambda: subprocess.Popen(
            cmd, cwd=cwd, creationflags=0x00000008)).start()
        hwnd = main_window.find_main_window() or 0
        if hwnd:
            threading.Timer(1.4, lambda: u32.PostMessageW(wintypes.HWND(hwnd), 0x0010, 0, 0)).start()
        return True

    # ---- 更新
    def update_state(self):
        info = self._update_info or {}
        return {
            "auto": bool(updater.state().get("auto", True)),
            "headline": info.get("headline", "还没检查"),
            "detail": info.get("detail", ""),
            "notes": info.get("notes", ""),
            "hasUpdate": bool(info.get("has_update")),
            "version": info.get("version", ""),
            "skippable": bool(info.get("has_update")),
            "downloadable": bool(info.get("has_update") and info.get("asset")),
            "last": updater.last_check_text(),
        }

    def update_check(self):
        repo = updater.repo_name()
        info = updater.check(repo) if repo else {"ok": False, "error": "内置更新源是空的"}
        try:
            updater.mark_checked()
        except Exception:  # noqa: BLE001
            pass
        if not info.get("ok"):
            self._update_info = {"headline": "检查失败", "detail": str(info.get("error") or "未知错误"),
                                 "notes": "", "has_update": False}
            return self.update_state()
        self._update_info = info
        asset = info.get("asset") or {}
        if info.get("has_update"):
            size_mb = float(asset.get("size") or 0) / (1024 * 1024)
            headline = "发现新版本 %s（当前 %s）" % (info.get("version"), appinfo.APP_VERSION)
            detail = "安装包 %s · %.1f MB · 发布于 %s" % (
                asset.get("name") or "-", size_mb, (info.get("published_at") or "")[:10])
        else:
            headline = "已是最新版本（%s）" % appinfo.APP_VERSION
            detail = "GitHub 上最新的 release 是 %s" % (info.get("version") or "-")
        self._update_info["headline"] = headline
        self._update_info["detail"] = detail
        self._update_info["notes"] = info.get("notes") or "（这个版本没有写发布说明）"
        return self.update_state()

    def update_skip(self, version):
        updater.skip_version(str(version or ""))
        return self.update_state()

    def update_download(self):
        if self._dl.get("busy"):
            return {"ok": False, "reason": "已经在下载了"}
        asset = (self._update_info or {}).get("asset") or {}
        if not asset:
            return {"ok": False, "reason": "没有可下载的安装包"}
        with self._dl_lock:
            self._dl = {"busy": True, "percent": 0, "done": 0,
                        "total": float(asset.get("size") or 0), "rate": 0,
                        "path": "", "error": "", "started": time.time()}

        def on_progress(done, total):
            with self._dl_lock:
                elapsed = max(0.1, time.time() - self._dl["started"])
                self._dl["done"] = done
                self._dl["total"] = total or done
                self._dl["percent"] = int(done * 100 / total) if total else 0
                self._dl["rate"] = done / elapsed / 1024

        def work():
            ok, path, error = updater.download(asset, progress=on_progress)
            with self._dl_lock:
                self._dl["busy"] = False
                self._dl["path"] = path if ok else ""
                self._dl["error"] = "" if ok else str(error)

        threading.Thread(target=work, daemon=True).start()
        return {"ok": True}

    def update_progress(self):
        with self._dl_lock:
            return dict(self._dl)

    def update_install(self):
        with self._dl_lock:
            path = self._dl.get("path") or ""
        if not path or not os.path.isfile(path):
            return {"ok": False, "reason": "安装包还没下载好"}
        started, message = updater.install(path)
        if not started:
            return {"ok": False, "reason": message}
        hwnd = main_window.find_main_window() or 0
        if hwnd:
            threading.Timer(0.6, lambda: u32.PostMessageW(wintypes.HWND(hwnd), 0x0010, 0, 0)).start()
        return {"ok": True, "reason": ""}

    # ---- 窗口
    def start_drag(self):
        """兼容旧调用：拖动由 TitleDrag 原生线程接管，页面不需要参与。"""
        return True

    def _hwnd(self):
        return main_window.find_main_window() or 0

    # ---- 调试
    def log(self, text):
        self._log("js: %s" % text)
        return True

    def _log(self, text):
        try:
            path = os.path.join(RUNTIME_DIR, "_drag.log")
            with open(path, "a", encoding="utf-8") as handle:
                handle.write("%.2f %s\n" % (time.time(), text))
        except OSError:
            pass

    def minimize(self):
        """最小化走 WM_SYSCOMMAND/SC_MINIMIZE。

        frameless 窗没有 WS_MINIMIZEBOX，ShowWindow(SW_MINIMIZE) 会被系统忽略；
        PostMessage 这条能过，任务栏点图标可恢复。
        """
        hwnd = self._hwnd()
        if not hwnd:
            return False
        return bool(u32.PostMessageW(wintypes.HWND(hwnd), 0x0112, 0xF020, 0))

    def close(self):
        """关闭按钮：按设置里的 closeAction 决定收托盘还是真退出。

        收托盘走 Win32 ShowWindow(SW_HIDE)，不碰 pywebview 对象，所以可以在
        HTTP 线程里调；恢复靠托盘菜单的「显示」。返回实际动作，前端据此提示。
        """
        try:
            action = (settings.load_config().get("app") or {}).get("closeAction") or "tray"
        except Exception:  # noqa: BLE001
            action = "tray"
        if action != "quit" and not _TRAY_OK:
            # 托盘没起来时把窗口藏了就再也找不回来，这种情况直接退
            action = "quit"
        hwnd = self._hwnd()
        if not hwnd:
            return False
        handle = wintypes.HWND(hwnd)
        if action == "quit":
            # 只发 WM_CLOSE 时 pywebview 有时关掉窗口却不返回 start()，进程留在后台
            # （4 个线程、0 CPU、hwnd 已 0）。1 秒后兜底硬退，托盘图标由 explorer 回收。
            def _quit():
                try:
                    _stop_share_plugins()
                except Exception:  # noqa: BLE001
                    pass
                try:
                    u32.PostMessageW(handle, 0x0010, 0, 0)
                except Exception:  # noqa: BLE001
                    pass
                time.sleep(1.0)
                os._exit(0)

            threading.Timer(0.2, _quit).start()
            return "quit"
        threading.Timer(0.2, lambda: u32.ShowWindow(handle, 0)).start()
        return "tray"

    def toggle_max(self):
        """最大化 / 还原：铺到工作区，不用 SW_MAXIMIZE。

        frameless 的 WinForms 窗用 SW_MAXIMIZE 会连任务栏一起盖住，
        这里自己算工作区矩形（SPI_GETWORKAREA），并记住还原前的尺寸。
        """
        hwnd = self._hwnd()
        if not hwnd:
            return False
        try:
            handle = wintypes.HWND(hwnd)
            if self._maximized and self._restore:
                left, top, width, height = self._restore
                u32.SetWindowPos(handle, wintypes.HWND(0), left, top, width, height, 0x0004)
                self._maximized = False
                return True
            rect = wintypes.RECT()
            if not u32.GetWindowRect(handle, ctypes.byref(rect)):
                return False
            self._restore = (rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top)
            area = wintypes.RECT()
            u32.SystemParametersInfoW(0x0030, 0, ctypes.byref(area), 0)   # SPI_GETWORKAREA
            if area.right - area.left <= 0:
                return False
            u32.SetWindowPos(handle, wintypes.HWND(0), area.left, area.top,
                             area.right - area.left, area.bottom - area.top, 0x0004)
            self._maximized = True
            return True
        except Exception:  # noqa: BLE001
            return False


# ------------------------------------------------------------------ 标题栏拖动
class TitleDrag(object):
    """原生标题栏拖动：轮询物理左键，按下点在窗口顶栏就搬窗口。

    frameless 窗口丢了 WS_CAPTION，页面里的 -webkit-app-region:drag 和
    WM_NCLBUTTONDOWN 都不启动系统移动；这里绕开页面事件，直接看鼠标按键，
    位移超过阈值才搬窗口，所以点按钮不会连带拖动。
    """

    def __init__(self, slot=76):
        self.slot = slot
        self._stop = False
        self._was_iconic = False

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def stop(self):
        self._stop = True

    def _watch_iconic(self):
        """从最小化恢复时逼 WebView2 重绘。

        WebView2 恢复后只剩窗口底色、页面整块不画（实测），
        把宽度顶 1px 再撤回，Form 收到 resize 就会重绘。
        """
        hwnd = main_window.find_main_window() or 0
        if not hwnd:
            return
        iconic = bool(u32.IsIconic(wintypes.HWND(hwnd)))
        if self._was_iconic and not iconic:
            rect = wintypes.RECT()
            u32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(rect))
            width = rect.right - rect.left
            height = rect.bottom - rect.top
            if width > 100 and rect.left > -1000:
                handle = wintypes.HWND(hwnd)
                u32.SetWindowPos(handle, wintypes.HWND(0), rect.left, rect.top,
                                 width + 1, height, 0x0004)
                time.sleep(0.08)
                u32.SetWindowPos(handle, wintypes.HWND(0), rect.left, rect.top,
                                 width, height, 0x0004)
        self._was_iconic = iconic

    def _run(self):
        point = wintypes.POINT()
        rect = wintypes.RECT()
        holding = False
        hwnd = 0
        press = (0, 0)
        origin = (0, 0)
        tick = 0
        while not self._stop:
            time.sleep(0.014)
            tick += 1
            if not (u32.GetAsyncKeyState(0x01) & 0x8000):
                holding = False
                if tick % 20 == 0:
                    self._watch_iconic()
                continue
            if not u32.GetCursorPos(ctypes.byref(point)):
                continue
            if not holding:
                hwnd = main_window.find_main_window() or 0
                if not hwnd:
                    continue
                # 鼠标压在别的窗口上时，那条带子也可能落在我们头顶，
                # 所以只认"窗口自己是前台"的那一下
                if u32.GetForegroundWindow() != hwnd:
                    continue
                u32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(rect))
                # 最小化时窗口被塞到 -32000，最大化时铺满工作区，这两种都不拖
                if rect.left < -1000:
                    continue
                area = wintypes.RECT()
                u32.SystemParametersInfoW(0x0030, 0, ctypes.byref(area), 0)
                if rect.right - rect.left >= area.right - area.left - 4:
                    continue
                if (rect.left <= point.x < rect.right
                        and rect.top <= point.y < rect.top + self.slot):
                    holding = True
                    press = (point.x, point.y)
                    origin = (rect.left, rect.top)
                continue
            dx = point.x - press[0]
            dy = point.y - press[1]
            if abs(dx) + abs(dy) > 3:
                u32.SetWindowPos(wintypes.HWND(hwnd), wintypes.HWND(0),
                                 origin[0] + dx, origin[1] + dy, 0, 0, 0x0001 | 0x0004)


# ------------------------------------------------------------------ 静态服务
_API = None
RPC_METHODS = {
    "bootstrap", "refresh", "toggle", "minimize", "toggle_max", "close", "log",
    "plugin_detail", "plugin_save", "plugin_action",
    "memory_status", "memory_clean", "memory_purge", "memory_flush",
    "disk_targets", "disk_scan", "disk_scan_start", "disk_scan_state", "disk_clean",
    "disk_clean_start", "disk_clean_state", "disk_clean_cancel",
    "open_path", "open_folder",
    "process_list", "process_detail", "process_kill", "process_suspend", "process_resume",
    "apps_list", "app_action", "app_command",
    "startup_list", "startup_action", "startup_add", "pick_file",
    "settings_get", "settings_set", "apply_theme_pack", "bg_pick", "bg_clear", "pick_dir",
    "autostart_set", "cache_dir_open", "open_url", "restart_app",
    "update_state", "update_check", "update_skip", "update_download",
    "update_progress", "update_install",
}


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    """本地只读静态服务 + /rpc/<方法> 的后门。

    不打印访问日志，禁缓存，重载改动立刻可见。前端直接 fetch 调这里，
    不依赖 WebView2 注入的 js_api（那个偶尔整段不注入，页面永远等不到）。
    """

    def log_message(self, fmt, *args):  # noqa: A003
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_GET(self):
        # 背景文件在配置目录里，不在静态目录里，单独接一下（图片、gif、html 页面或视频）
        base = self.path.split("?")[0].rstrip("/").rsplit("/", 1)[-1]
        if base.startswith("_bg.") and (base[4:] in BG_EXTS or base[4:] in BG_VIDEO_EXTS):
            if base[4:] in BG_VIDEO_EXTS:
                self._send_video(base[4:])
            else:
                self._send_bg(base)
            return
        # 设置页主题卡的背景缩略图：直接用内置主题包里的 bg.jpg
        raw_path = self.path.split("?")[0]
        if raw_path.startswith("/theme/"):
            parts = raw_path[len("/theme/"):].split("/")
            if len(parts) == 2 and parts[1] == "bg.jpg":
                self._send_theme_image(parts[0])
                return
        # HTML 背景里引用的 css/js/图片，从用户那个 html 所在目录读
        if raw_path.startswith("/_bgasset/"):
            self._send_asset()
            return
        # 文件夹组件的预览：图片 / PDF / 音视频按原文件流出去
        if raw_path.startswith("/folder_raw"):
            self._send_raw()
            return
        super().do_GET()

    def _send_theme_image(self, pack_id):
        path = _theme_pack_file(pack_id)
        if not path:
            self.send_error(404)
            return
        try:
            with open(path, "rb") as handle:
                body = handle.read()
        except OSError:
            self.send_error(404)
            return
        try:
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "public, max-age=86400")
            self.end_headers()
            self.wfile.write(body)
        except OSError:
            pass

    def _send_asset(self):
        folder = _bg_page_dir()
        rel = urllib.parse.unquote(self.path.split("?")[0][len("/_bgasset/"):])
        if not folder or not rel:
            self.send_error(404)
            return
        try:
            root = os.path.realpath(folder)
            target = os.path.realpath(os.path.join(root, rel.replace("/", os.sep)))
        except OSError:
            self.send_error(404)
            return
        if target != root and not target.startswith(root + os.sep):
            self.send_error(404)          # 路径穿越，挡掉
            return
        if not os.path.isfile(target):
            self.send_error(404)
            return
        try:
            with open(target, "rb") as handle:
                body = handle.read()
        except OSError:
            self.send_error(404)
            return
        try:
            self.send_response(200)
            self.send_header("Content-Type", mimetypes.guess_type(target)[0] or "application/octet-stream")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(body)
        except OSError:
            pass

    def _send_bg(self, name):
        path = os.path.join(RUNTIME_DIR, name)
        if not os.path.isfile(path):
            self.send_error(404)
            return
        try:
            with open(path, "rb") as handle:
                body = handle.read()
        except OSError:
            self.send_error(404)
            return
        try:
            self.send_response(200)
            self.send_header("Content-Type", BG_MIME.get(name[4:], "application/octet-stream"))
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Last-Modified", self.date_time_string(
                os.path.getmtime(path)))
            self.end_headers()
            self.wfile.write(body)
        except OSError:
            pass

    def _send_video(self, ext):
        """视频背景：直接从源文件流式读，带 Range 支持。

        Chromium 播本地 http 上的 mp4，不给 Range 也能从头播；但拖进度条、
        浏览器自己续缓存都会发 Range，必须回 206，否则可能播两秒就停。
        """
        path = _bg_video_source()
        if not path or ext not in BG_VIDEO_EXTS:
            self.send_error(404)
            return
        try:
            size = os.path.getsize(path)
        except OSError:
            self.send_error(404)
            return
        if size <= 0:
            self.send_error(404)
            return
        ctype = BG_VIDEO_MIME.get(ext, "application/octet-stream")
        start, end, partial = 0, size - 1, False
        match = re.match(r"bytes=(\d*)-(\d*)", (self.headers.get("Range") or "").strip())
        if match:
            first, last = match.group(1), match.group(2)
            if first:
                start = int(first)
                end = int(last) if last else size - 1
            elif last:
                start = max(0, size - int(last))
            if start >= size or start > end:
                self.send_response(416)
                self.send_header("Content-Range", "bytes */%d" % size)
                self.end_headers()
                return
            end = min(end, size - 1)
            partial = True
        try:
            with open(path, "rb") as handle:
                handle.seek(start)
                remain = end - start + 1
                self.send_response(206 if partial else 200)
                self.send_header("Content-Type", ctype)
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Length", str(remain))
                if partial:
                    self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
                self.end_headers()
                while remain > 0:
                    chunk = handle.read(min(65536, remain))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remain -= len(chunk)
        except OSError:
            pass

    def _send_raw(self):
        """文件夹组件的原始字节流（预览用）。

        路径和令牌都从 query 里拿：令牌是本进程随机生成的，页面里的 URL 带着它，
        别的网页猜不到，也不会因为开着本地端口就被外面顺手读文件。
        """
        query = urllib.parse.parse_qs(self.path.split("?", 1)[1] if "?" in self.path else "")
        if (query.get("t") or [""])[0] != FOLDER_RAW_TOKEN:
            self.send_error(403)
            return
        raw = (query.get("p") or [""])[0]
        if not raw:
            self.send_error(404)
            return
        path = os.path.abspath(raw)
        if not os.path.isfile(path):
            self.send_error(404)
            return
        try:
            size = os.path.getsize(path)
        except OSError:
            self.send_error(404)
            return
        if size <= 0:
            self.send_error(404)
            return

        ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
        start, end, partial = 0, size - 1, False
        match = re.match(r"bytes=(\d*)-(\d*)", (self.headers.get("Range") or "").strip())
        if match:
            first, last = match.group(1), match.group(2)
            if first:
                start = int(first)
                end = int(last) if last else size - 1
            elif last:
                start = max(0, size - int(last))
            if start >= size or start > end:
                self.send_response(416)
                self.send_header("Content-Range", "bytes */%d" % size)
                self.end_headers()
                return
            end = min(end, size - 1)
            partial = True
        try:
            with open(path, "rb") as handle:
                handle.seek(start)
                remain = end - start + 1
                self.send_response(206 if partial else 200)
                self.send_header("Content-Type", ctype)
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Length", str(remain))
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Disposition", "inline")
                if ctype in ("text/html", "image/svg+xml"):
                    # 本地文件不在这里执行脚本，只当图看
                    self.send_header("Content-Security-Policy", "sandbox; default-src 'none'")
                if partial:
                    self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
                self.end_headers()
                while remain > 0:
                    chunk = handle.read(min(65536, remain))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remain -= len(chunk)
        except OSError:
            pass

    def do_POST(self):
        if not self.path.startswith("/rpc/"):
            self.send_error(404)
            return
        name = self.path[len("/rpc/"):]
        length = int(self.headers.get("Content-Length") or 0)
        try:
            args = json.loads((self.rfile.read(length) or b"[]").decode("utf-8") or "[]")
        except (ValueError, OSError):
            args = []
        if not isinstance(args, list):
            args = [args]
        if _API is None or name not in RPC_METHODS:
            payload = {"ok": False, "error": "没有这个方法：%s" % name}
        else:
            try:
                payload = {"ok": True, "data": getattr(_API, name)(*args)}
            except Exception as exc:  # noqa: BLE001
                payload = {"ok": False, "error": "%s: %s" % (type(exc).__name__, exc)}
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        try:
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except OSError:
            pass


def _port_free(port):
    """端口上已经有人应答就算被占，别赌 bind 会不会报错。"""
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    probe.settimeout(0.25)
    try:
        return probe.connect_ex(("127.0.0.1", port)) != 0
    finally:
        probe.close()


def serve_webui():
    """把 webui 目录挂到 127.0.0.1，返回 base url。

    pywebview 自带的那套（传本地路径时它临时起服务）偶发资源取不到，
    页面 JS 整段不执行；自己起一个，进程活着服务就在。
    端口优先用 8765，占了就让系统挑，并把地址写进配置目录的 _port.txt 方便排查。
    """
    handler = functools.partial(_QuietHandler, directory=WEBUI_DIR)

    class _Bind(socketserver.ThreadingTCPServer):
        # Windows 的 SO_REUSEADDR 允许两个进程绑同一个端口，先绑的那个会一直
        # 收不到新连接（请求全超时）。NT 上关掉它，端口被占就老实报错。
        allow_reuse_address = os.name != "nt"
        daemon_threads = True

    httpd = None
    for port in (8765, 0):
        if port and not _port_free(port):
            continue
        try:
            httpd = _Bind(("127.0.0.1", port), handler)
            break
        except OSError:
            continue

    def _serve_loop():
        try:
            httpd.serve_forever(poll_interval=0.2)
        except BaseException:
            import traceback
            with open(os.path.join(RUNTIME_DIR, "_serve_err.txt"), "a",
                      encoding="utf-8") as handle:
                handle.write("----\n" + traceback.format_exc() + "\n")

    threading.Thread(target=_serve_loop, daemon=True).start()
    base = "http://127.0.0.1:%d" % httpd.server_address[1]
    try:
        with open(os.path.join(RUNTIME_DIR, "_port.txt"), "w", encoding="utf-8") as handle:
            handle.write(base)
    except OSError:
        pass
    return base


def _window_hwnd():
    try:
        return main_window.find_main_window() or 0
    except Exception:  # noqa: BLE001
        return 0


_TRAY_OK = False


def start_tray():
    """托盘只留四个真用得上的动作：显示、隐藏、清内存、退出。

    pystray 缺了或者托盘起不了都不影响主程序；托盘线程直接调 Win32 与
    后台模块，不碰界面，所以不需要再切回主线程。
    """
    try:
        from modules.tray import TrayIcon
    except Exception:  # noqa: BLE001
        return None

    def show():
        main_window.show_window(_window_hwnd())

    def hide():
        hwnd = _window_hwnd()
        if hwnd:
            u32.ShowWindow(hwnd, 0)

    def quit_app():
        hwnd = _window_hwnd()
        if hwnd:
            u32.PostMessageW(wintypes.HWND(hwnd), 0x0010, 0, 0)

    def clean_memory():
        try:
            memory_cleaner.empty_working_sets()
            memory_cleaner.flush_system_cache()
        except Exception:  # noqa: BLE001
            pass

    def close_action():
        try:
            return (settings.load_config().get("app") or {}).get("closeAction") or "tray"
        except Exception:  # noqa: BLE001
            return "tray"

    def tray_metrics_on():
        try:
            return bool((settings.load_config().get("app") or {}).get("trayMetrics", True))
        except Exception:  # noqa: BLE001
            return True

    def refresh_settings_ui(message=""):
        """托盘改了设置后，让已打开的设置页同步刷新并提示一句。"""
        win = getattr(_API, "window", None) if _API is not None else None
        if win is None:
            return
        script = ["(function(){try{if(window.WT){"]
        script.append("if(window.WT.reloadSettings)window.WT.reloadSettings();")
        if message:
            script.append("if(window.WT.toast)window.WT.toast(%s);" % json.dumps(message))
        script.append("}}catch(e){}})()")
        try:
            win.evaluate_js("".join(script))
        except Exception:  # noqa: BLE001
            pass

    def toggle_metrics():
        next_on = not tray_metrics_on()
        try:
            settings.save_app(trayMetrics=next_on)
        except Exception:  # noqa: BLE001
            pass
        refresh_settings_ui("托盘 CPU/内存显示已%s" % ("开启" if next_on else "关闭"))

    def toggle_autostart():
        try:
            next_on = not autostart.is_enabled()
            ok = autostart.set_enabled(next_on)
            if ok:
                refresh_settings_ui("开机自启已%s" % ("开启" if next_on else "关闭"))
        except Exception:  # noqa: BLE001
            pass

    def toggle_close_to_tray():
        next_action = "quit" if close_action() == "tray" else "tray"
        try:
            settings.save_app(closeAction=next_action)
        except Exception:  # noqa: BLE001
            pass
        refresh_settings_ui("关闭窗口时收进托盘已%s" % ("开启" if next_action == "tray" else "关闭"))

    def check_update():
        tray_ref = tray

        def work():
            try:
                if tray_ref is not None:
                    tray_ref.notify("正在检查更新…", WINDOW_TITLE)
                if _API is None:
                    return
                state = _API.update_check()
                if state.get("hasUpdate"):
                    if tray_ref is not None:
                        tray_ref.notify("发现新版本 %s" % (state.get("version") or ""), WINDOW_TITLE)
                    try:
                        main_window.show_window(_window_hwnd())
                    except Exception:  # noqa: BLE001
                        pass
                    win = getattr(_API, "window", None)
                    if win is not None:
                        win.evaluate_js(
                            "(function(){try{if(window.WT&&window.WT.openSettings)"
                            "window.WT.openSettings('update');}catch(e){}})()"
                        )
                else:
                    headline = state.get("headline") or "已经是最新版本"
                    detail = state.get("detail") or ""
                    if tray_ref is not None:
                        tray_ref.notify(detail or headline, WINDOW_TITLE)
            except Exception as exc:  # noqa: BLE001
                if tray_ref is not None:
                    tray_ref.notify("检查更新失败：%s" % exc, WINDOW_TITLE)

        threading.Thread(target=work, daemon=True).start()

    # ---- 托盘里的「小组件」子菜单
    def safe_call(fn):
        def handler(_icon=None, _item=None):
            try:
                fn()
            except Exception:  # noqa: BLE001
                pass
        return handler

    def widget_enabled(plugin_id):
        plugin = plugins_host.get(plugin_id)
        if plugin is None:
            return False
        config = settings.load_config()
        section = config.get(plugin.section) or {}
        if plugin_id == "shredder":
            return bool(_shredder_state()["installed"])
        return bool(section.get("enabled", False))

    def toggle_widget(plugin_id):
        api = _API
        if api is None:
            return
        api.toggle(plugin_id, not widget_enabled(plugin_id))

    def open_widget_detail(plugin_id):
        try:
            main_window.show_window(_window_hwnd())
        except Exception:  # noqa: BLE001
            pass
        win = getattr(_API, "window", None) if _API is not None else None
        if win is None:
            return
        script = ("(function(){try{if(window.WT&&window.WT.openWidget){"
                  "window.WT.openWidget(%s);return true;}}catch(e){}return false;})()"
                  % json.dumps(plugin_id))
        try:
            win.evaluate_js(script)
        except Exception:  # noqa: BLE001
            pass

    def build_widget_section():
        items = []
        try:
            # plugins() 已经按 manifest 的 order 排好序（describe() 不带 order 字段）
            cards = plugins_host.plugins()
        except Exception:  # noqa: BLE001
            cards = []
        for card in cards:
            pid = getattr(card, "id", "") or ""
            name = getattr(card, "name", "") or pid
            if getattr(card, "always_on", False):
                # 随手打开就能用的组件：直接开独立窗口
                items.append({
                    "label": name,
                    "action": safe_call(lambda _pid=pid: _open_widget_window(_pid)),
                })
                continue
            sub = []
            if pid == "shredder":
                # 粉碎的开关就是注册表右键菜单，托盘里只放打开窗口和配置
                sub.append({
                    "label": "打开粉碎窗口",
                    "action": safe_call(lambda: _API.plugin_action("shredder", "shred_open", {})
                                        if _API is not None else None),
                })
            else:
                sub.append({
                    "label": "启用",
                    "action": safe_call(lambda _pid=pid: toggle_widget(_pid)),
                    "checked": (lambda _item=None, _pid=pid: widget_enabled(_pid)),
                })
                if pid == "shelf":
                    sub.append({
                        "label": "打开便签窗口",
                        "action": safe_call(lambda: _API.plugin_action("shelf", "shelf_open", {})
                                            if _API is not None else None),
                    })
            sub.append({"label": "打开配置…",
                        "action": safe_call(lambda _pid=pid: open_widget_detail(_pid))})
            items.append({"label": name, "items": sub})
        if not items:
            items.append({"label": "（没有可用组件）", "action": safe_call(lambda: None)})
        return {"label": "小组件", "items": items}

    widget_section = build_widget_section()
    menu_items = [
        {"label": "显示主窗口", "action": "show", "default": True},
        {"type": "separator"},
        {"label": "显示 CPU/内存占用", "action": "metrics", "checked": "metrics"},
        {"label": "内存清理", "action": "memory"},
        {"section": widget_section},
        {"type": "separator"},
        {"label": "开机自启", "action": "autostart", "checked": "autostart"},
        {"label": "关闭窗口时收进托盘", "action": "close_to_tray", "checked": "close_to_tray"},
        {"label": "检查更新", "action": "update"},
        {"type": "separator"},
        {"label": "退出程序", "action": "exit"},
    ]
    try:
        tray = TrayIcon(
            tooltip=WINDOW_TITLE,
            actions={"show": show, "hide": hide, "exit": quit_app,
                     "memory": clean_memory, "metrics": toggle_metrics,
                     "autostart": toggle_autostart,
                     "close_to_tray": toggle_close_to_tray,
                     "update": check_update},
            checkers={"autostart": autostart.is_enabled,
                      "metrics": tray_metrics_on,
                      "close_to_tray": lambda: close_action() == "tray"},
            menu_items=menu_items,
            dispatcher=lambda callback: callback(),
        )
        tray.start()
        global _TRAY_OK
        _TRAY_OK = bool(getattr(tray, "available", False)) and getattr(tray, "icon", None) is not None
        try:
            with open(os.path.join(RUNTIME_DIR, "_tray.txt"), "w", encoding="utf-8") as handle:
                handle.write("started=%s available=%s" % (tray.icon is not None, tray.available))
                if getattr(tray, "last_error", ""):
                    handle.write("\nerror=%s" % tray.last_error)
        except OSError:
            pass
        return tray
    except Exception:  # noqa: BLE001
        return None


def _message(title, text):
    """独立窗启动失败时的兜底提示（没有主窗可以挂 toast）。"""
    try:
        ctypes.windll.user32.MessageBoxW(None, str(text), str(title), 0x40)
    except Exception:  # noqa: BLE001
        pass


def main(solo_app=None):
    """主窗；solo_app 有值时只跑那一个组件的独立窗（--app <id> 且 manifest 写了 webApp）。

    独立窗照样是这一套外壳：同一个页面、同一批 RPC，只是藏掉导航、钉死在组件页，
    品牌位写清「WildCode」，拆出去用也不会变成个来路不明的程序。
    """
    global _API
    if os.environ.get("WT_DUMP"):
        import faulthandler
        _dump = open(os.path.join(RUNTIME_DIR, "_dump.txt"), "w", encoding="utf-8")
        faulthandler.dump_traceback_later(8, repeat=True, file=_dump)
    solo = (solo_app or "").strip()
    plugin = plugins_host.get(solo) if solo else None
    if solo and plugin is None:
        _message("找不到组件", "没有这个组件：%s" % solo)
        return 2

    ensure_background()
    if not solo:
        _apply_shredder()
        _apply_share_plugins()
    api = Api()
    _API = api
    base = serve_webui()
    start_page = (os.environ.get("WT_PAGE") or "").strip()
    if solo:
        page_url = base + "/index.html?solo=" + urllib.parse.quote(plugin.id)
        title = "%s · %s" % (plugin.name, WINDOW_TITLE)
        width, height, min_size = 1240, 800, (1000, 640)
    else:
        page_url = base + "/index.html" + ("?page=" + start_page if start_page else "")
        title = os.environ.get("WT_TITLE") or WINDOW_TITLE
        width, height, min_size = 1180, 760, (960, 620)
    window = webview.create_window(
        title,
        url=page_url,
        width=width,
        height=height,
        min_size=min_size,
        frameless=True,
        easy_drag=False,
        background_color="#0b0e11",
        text_select=False,
    )
    api.window = window
    drag = TitleDrag(slot=76)
    drag.start()
    # 独立窗不进托盘：关掉就是关掉，免得用户找不到藏在托盘里的第二个自己
    tray = None if solo else start_tray()

    # 第二个实例被单例锁挡下时会置位唤起事件，这里接住把窗口叫回来
    try:
        from modules.single_instance import SingleInstance
        watcher = SingleInstance(
            app_id=("WildCodeToolbox.App.%s" % plugin.id) if solo else None)
        watcher.watch(lambda: main_window.show_window(main_window.find_main_window()))
    except Exception:  # noqa: BLE001 唤起监听起不来不影响主窗口
        watcher = None

    def _diag():
        if os.environ.get("WT_TEST"):
            time.sleep(6)
            report = []
            try:
                report.append("start=" + str(window.evaluate_js(
                    "document.querySelector('.nav-item.on') ? "
                    "document.querySelector('.nav-item.on').dataset.page : 'none'")))
                window.evaluate_js("document.querySelector('.nav-item[data-page=\"disk\"]').click()")
                time.sleep(2.5)
                report.append(str(window.evaluate_js(
                    "JSON.stringify({diskHidden: document.querySelector('#page-disk').hidden,"
                    " rows: document.querySelectorAll('#disk-table tbody tr').length,"
                    " status: document.querySelector('#status-text').textContent})")))
                window.evaluate_js("document.querySelector('.nav-item[data-page=\"process\"]').click()")
                time.sleep(2.5)
                report.append(str(window.evaluate_js(
                    "JSON.stringify({procHidden: document.querySelector('#page-process').hidden,"
                    " rows: document.querySelectorAll('#proc-table tbody tr').length,"
                    " count: document.querySelector('#proc-count').textContent})")))
            except Exception as exc:  # noqa: BLE001
                report.append("ERR %r" % (exc,))
            with open(os.path.join(RUNTIME_DIR, "_navtest.txt"), "w", encoding="utf-8") as handle:
                handle.write("\n".join(report))
        if not os.environ.get("WT_DIAG"):
            return
        time.sleep(4)
        probe = os.environ.get("WT_DIAG_JS") or """JSON.stringify((function(){
            var p = document.querySelector('#photo');
            var r = p ? p.getBoundingClientRect() : null;
            return {
                bg: p ? getComputedStyle(p).backgroundImage : 'no #photo',
                rect: r ? [r.left, r.top, r.width, r.height] : null,
                z: p ? getComputedStyle(p).zIndex : null,
                dim: getComputedStyle(document.documentElement).getPropertyValue('--dim'),
                cards: document.querySelectorAll('#cards .card').length,
                size: [innerWidth, innerHeight]
            };
        })())"""
        try:
            window.evaluate_js(probe)
            answer = None
            for _ in range(12):
                time.sleep(1.5)
                val = window.evaluate_js("window.__wt !== undefined ? window.__wt : null")
                if val:
                    answer = val
                    break
            if answer is None:
                answer = window.evaluate_js(probe)
        except Exception as exc:  # noqa: BLE001
            answer = "ERR %r" % (exc,)
        with open(os.path.join(RUNTIME_DIR, "_dom.txt"), "w", encoding="utf-8") as handle:
            handle.write(str(answer))

    try:
        webview.start(func=_diag, gui="edgechromium")
    finally:
        _stop_share_plugins()
        _stop_search_plugins()
        if tray is not None:
            tray.stop()


if __name__ == "__main__":
    main()
