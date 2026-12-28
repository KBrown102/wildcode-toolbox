# -*- coding: utf-8 -*-
"""组件配置持久化：后台预警 + 项目便签的设置读写（JSON）。"""

import json
import os
import shutil
import threading
import time

_SAVE_LOCK = threading.Lock()

APP_DIR_NAME = "WildCodeToolbox"
OLD_DIR_NAME = "WinToolbox"
APPDATA = os.environ.get("APPDATA", os.path.expanduser("~"))
LOCALAPPDATA = os.environ.get("LOCALAPPDATA", os.path.expanduser("~"))

CONFIG_DIR = os.path.join(APPDATA, APP_DIR_NAME)
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.json")
FALLBACK_CACHE_DIR = os.path.join(LOCALAPPDATA, APP_DIR_NAME, "cache")
DEFAULT_CACHE_DIR = FALLBACK_CACHE_DIR

# 组件插件注册进来的默认值：插件自带 defaults，宿主不再为每个组件写死
_EXTRA_DEFAULTS = {}


def _migrate_old_config():
    """旧版配置目录（%APPDATA%\\WinToolbox）一次性搬到新目录。

    只搬 config.json：组件开关、便签根目录、加速模式都在里面，搬完旧目录保留不删。
    """
    legacy = os.path.join(APPDATA, OLD_DIR_NAME, "config.json")
    if os.path.isfile(CONFIG_PATH) or not os.path.isfile(legacy):
        return
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        shutil.copy2(legacy, CONFIG_PATH)
    except OSError:
        pass


def _dir_writable(path):
    """目录存在（或能创建）且能落一个临时文件。Program Files 这类目录非管理员时会失败。"""
    if not path:
        return False
    try:
        os.makedirs(path, exist_ok=True)
        probe = os.path.join(path, ".write-test-%s" % os.getpid())
        with open(probe, "w", encoding="utf-8") as handle:
            handle.write("")
        os.remove(probe)
        return True
    except OSError:
        return False


def default_cache_dir():
    """默认缓存目录：优先放软件目录下的 cache；目录不可写时退回 %LOCALAPPDATA%。"""
    software = ""
    try:
        from modules import paths
        software = os.path.join(paths.project_dir(), "cache")
    except Exception:  # noqa: BLE001
        try:
            software = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "cache")
        except Exception:  # noqa: BLE001
            software = ""
    if _dir_writable(software):
        return software
    try:
        os.makedirs(FALLBACK_CACHE_DIR, exist_ok=True)
    except OSError:
        pass
    return FALLBACK_CACHE_DIR


def cache_dir():
    """缓存目录：默认软件目录下的 cache，可在设置里改；不可写时退回 %LOCALAPPDATA%。"""
    try:
        path = (load_config().get("app") or {}).get("cacheDir") or ""
    except Exception:  # noqa: BLE001
        path = ""
    path = path.strip()
    if path and _dir_writable(path):
        return path
    # 没配置或配置的目录不可写（磁盘拔了、权限不够）时回到默认：软件目录 cache → %LOCALAPPDATA%。
    return default_cache_dir()


_migrate_old_config()


def register_defaults(section, defaults):
    """组件插件声明自己的配置默认值（幂等，重复注册按后者覆盖同名字段）。"""
    if not section or not isinstance(defaults, dict):
        return
    current = _EXTRA_DEFAULTS.setdefault(section, {})
    current.update(defaults)


def _defaults():
    base = {
        "app": {
            "theme": "rock",
            "themePack": "",
            "accent": "",
            "bgImage": "",
            "bgFit": "cover",
            "bgDim": 30,
            "bgMuted": True,
            "bgVolume": 40,
            "bgPaused": False,
            "closeAction": "tray",
            "hideHint": True,
            "trayMetrics": True,
            "cacheDir": "",
        },
        "space_watch": {
            "enabled": False,
            "thresholdGB": 15,
            "intervalMinutes": 30,
            "lastAlertAt": 0,
        },
        "shelf": {
            "enabled": False,
            "roots": [],
            "intervalMinutes": 60,
            "aiEnabled": False,
            "aiEndpoint": "",
            "aiModel": "",
            "aiKey": "",
            "aiJsonMode": True,
            "autoExportPath": "",
            "dockCorner": False,
        },
        "github_accel": {
            "enabled": False,
            "refreshMinutes": 10,
            "mode": "direct",
        },
        "steam_accel": {
            "enabled": False,
            "refreshMinutes": 10,
            "mode": "direct",
        },
        "update": {
            "repo": "",
            "auto": True,
            "interval_hours": 24,
            "last_check": 0,
            "skipped": "",
        },
    }
    for section, defaults in _EXTRA_DEFAULTS.items():
        merged = dict(defaults)
        merged.update(base.get(section, {}))
        base[section] = merged
    return base


def load_config() -> dict:
    """读取组件配置；文件缺失或损坏时回退默认值（不抛异常）。"""
    config = _defaults()
    try:
        if os.path.isfile(CONFIG_PATH):
            with open(CONFIG_PATH, "r", encoding="utf-8") as handle:
                loaded = json.load(handle)
            if isinstance(loaded, dict):
                # 已知段逐键合并（过滤掉默认里没有的脏键）
                for key, value in _defaults().items():
                    if key in loaded and isinstance(loaded[key], dict):
                        merged = dict(value)
                        merged.update({k: v for k, v in loaded[key].items() if k in value})
                        config[key] = merged
                    elif key in loaded:
                        config[key] = loaded[key]
                # 老版本写进去、但默认表里没声明的段（比如 shredder）也得认，
                # 否则文件里开着、界面上永远显示关
                for key, value in loaded.items():
                    if key not in config:
                        config[key] = value
    except (OSError, ValueError, TypeError):
        pass
    return config


def save_config(config: dict) -> bool:
    """保存组件配置；父目录不存在时先创建。

    先写临时文件再 os.replace。临时文件名带上线程标识，两个线程同时保存时
    不会互踩同一个 .tmp（写坏的 JSON 会让下次启动整份配置回退默认值）。
    """
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        with _SAVE_LOCK:
            temp_path = "%s.%s.tmp" % (CONFIG_PATH, threading.get_ident())
            with open(temp_path, "w", encoding="utf-8") as handle:
                json.dump(config, handle, ensure_ascii=False, indent=2)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_path, CONFIG_PATH)
        return True
    except OSError:
        return False


def save_app(**changes) -> bool:
    """写 app 段（外观、关闭行为等），只覆盖传进来的字段。"""
    config = load_config()
    section = config.setdefault("app", {})
    for key, value in changes.items():
        if key in section:
            section[key] = value
    return save_config(config)


def mark_alerted(config: dict) -> None:
    """记录一次低空间提醒的时间（冷却用）。"""
    try:
        config["space_watch"]["lastAlertAt"] = int(time.time())
        save_config(config)
    except (KeyError, TypeError):
        pass
