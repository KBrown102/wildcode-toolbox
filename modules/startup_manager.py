# -*- coding: utf-8 -*-
"""开机启动项管理模块。

覆盖范围：
    1. 注册表 Run / RunOnce（HKCU、HKLM、HKLM 32 位视图）
    2. 用户启动文件夹、公共启动文件夹

禁用机制（可逆）：
    注册表项 -> 从 Run 键删除，同时把原文写入工具箱自己的备份键
               HKCU\\Software\\WildCodeToolbox\\DisabledStartup（HKLM 项写入 HKLM 同名路径）
    启动文件夹文件 -> 移动到 %LOCALAPPDATA%\\WildCodeToolbox\\DisabledStartup\\
    再次启用时原样还原。
"""

import json
import os
import shutil
import winreg

DISABLED_SUBKEY = r"SOFTWARE\WildCodeToolbox\DisabledStartup"
BACKUP_DIR = os.path.join(
    os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "WildCodeToolbox", "DisabledStartup"
)

RUN_KEYS = [
    ("HKCU", winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Run", 0, "注册表 Run (当前用户)"),
    ("HKCU", winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\RunOnce", 0, "注册表 RunOnce (当前用户)"),
    ("HKLM", winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Run", winreg.KEY_WOW64_64KEY, "注册表 Run (所有用户)"),
    ("HKLM32", winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Run", winreg.KEY_WOW64_64KEY, "注册表 Run (32 位程序)"),
]

HIVES = {
    "HKCU": winreg.HKEY_CURRENT_USER,
    "HKLM": winreg.HKEY_LOCAL_MACHINE,
    "HKLM32": winreg.HKEY_LOCAL_MACHINE,
}


def _startup_folders() -> list:
    folders = []
    appdata = os.environ.get("APPDATA")
    program_data = os.environ.get("ProgramData")
    if appdata:
        folders.append(
            (
                "USERSTARTUP",
                os.path.join(appdata, r"Microsoft\Windows\Start Menu\Programs\Startup"),
                "启动文件夹 (当前用户)",
            )
        )
    if program_data:
        folders.append(
            (
                "COMMONSTARTUP",
                os.path.join(program_data, r"Microsoft\Windows\Start Menu\Programs\Startup"),
                "启动文件夹 (所有用户)",
            )
        )
    return folders


def _make_id(source: str, name: str) -> str:
    return "%s::%s" % (source, name)


# ---------------------------------------------------------------- 枚举
def list_items() -> list:
    """枚举全部开机启动项。"""
    items = []

    # 1. 注册表
    for hive_name, hive, subkey, flags, label in RUN_KEYS:
        try:
            key = winreg.OpenKey(hive, subkey, 0, winreg.KEY_READ | flags)
        except OSError:
            continue
        try:
            try:
                value_count = winreg.QueryInfoKey(key)[1]
            except OSError:
                value_count = 0
            for index in range(value_count):
                try:
                    name, data, _type = winreg.EnumValue(key, index)
                except OSError:
                    continue
                if not name or name.startswith("__"):
                    continue
                items.append(
                    {
                        "id": _make_id(hive_name + "|" + subkey, name),
                        "name": name,
                        "command": str(data),
                        "source": "registry",
                        "hive": hive_name,
                        "key_path": subkey,
                        "label": label,
                        "location": "%s\\%s" % (hive_name, subkey),
                        "enabled": True,
                        "file_path": "",
                    }
                )
        finally:
            try:
                winreg.CloseKey(key)
            except OSError:
                pass

    # 2. 启动文件夹
    for source, folder, label in _startup_folders():
        if not os.path.isdir(folder):
            continue
        try:
            entries = os.listdir(folder)
        except OSError:
            continue
        for entry in entries:
            full = os.path.join(folder, entry)
            if not os.path.isfile(full):
                continue
            if entry.lower() == "desktop.ini":
                continue
            items.append(
                {
                    "id": _make_id(source, entry),
                    "name": entry,
                    "command": full,
                    "source": "startup_folder",
                    "hive": "",
                    "key_path": folder,
                    "label": label,
                    "location": folder,
                    "enabled": True,
                    "file_path": full,
                }
            )

    # 3. 已禁用的备份项
    for disabled in _list_disabled():
        disabled["enabled"] = False
        disabled["label"] = disabled.get("label", "") + " · 已禁用"
        items.append(disabled)

    items.sort(key=lambda i: (i["enabled"] is False, i["name"].lower()))
    return items


def _disabled_key(hive, create: bool = False):
    try:
        if create:
            return winreg.CreateKeyEx(hive, DISABLED_SUBKEY, 0, winreg.KEY_READ | winreg.KEY_WRITE)
        return winreg.OpenKey(hive, DISABLED_SUBKEY, 0, winreg.KEY_READ | winreg.KEY_WRITE)
    except OSError:
        return None


def _list_disabled() -> list:
    items = []
    for hive_name, hive in (("HKCU", winreg.HKEY_CURRENT_USER), ("HKLM", winreg.HKEY_LOCAL_MACHINE)):
        key = _disabled_key(hive, create=False)
        if key is None:
            continue
        try:
            try:
                value_count = winreg.QueryInfoKey(key)[1]
            except OSError:
                value_count = 0
            for index in range(value_count):
                try:
                    value_name, data, _type = winreg.EnumValue(key, index)
                except OSError:
                    continue
                try:
                    record = json.loads(data)
                except (ValueError, TypeError):
                    continue
                items.append(
                    {
                        "id": "DISABLED|%s|%s" % (hive_name, value_name),
                        "name": record.get("name", value_name),
                        "command": record.get("command", ""),
                        "source": record.get("source", "registry"),
                        "hive": hive_name,
                        "key_path": record.get("key_path", ""),
                        "label": "已禁用（备份于 %s）" % hive_name,
                        "location": record.get("key_path", ""),
                        "enabled": False,
                        "file_path": record.get("file_path", ""),
                        "disabled_name": value_name,
                    }
                )
        finally:
            try:
                winreg.CloseKey(key)
            except OSError:
                pass

    # 备份目录中的启动文件夹项
    if os.path.isdir(BACKUP_DIR):
        for entry in os.listdir(BACKUP_DIR):
            full = os.path.join(BACKUP_DIR, entry)
            if not os.path.isfile(full):
                continue
            meta_path = full + ".json"
            record = {}
            if os.path.isfile(meta_path):
                try:
                    with open(meta_path, "r", encoding="utf-8") as handle:
                        record = json.load(handle)
                except (OSError, ValueError):
                    record = {}
            items.append(
                {
                    "id": _make_id("USERSTARTUP", entry),
                    "name": entry,
                    "command": record.get("original_path", full),
                    "source": "startup_folder",
                    "hive": "",
                    "key_path": record.get("folder", ""),
                    "label": "已禁用（备份于本地工具箱目录）",
                    "location": record.get("folder", ""),
                    "enabled": False,
                    "file_path": record.get("original_path", full),
                }
            )
    return items


# ---------------------------------------------------------------- 禁用 / 启用
def disable_item(item: dict) -> dict:
    """禁用一个启动项（可逆：原文会被备份）。"""
    if item.get("source") == "registry":
        return _disable_registry(item)
    return _disable_folder_item(item)


def _disable_registry(item: dict) -> dict:
    hive = HIVES.get(item.get("hive"))
    if hive is None:
        return {"ok": False, "reason": "无法识别的注册表根键"}

    try:
        key = winreg.OpenKey(hive, item["key_path"], 0, winreg.KEY_READ | winreg.KEY_WRITE)
    except OSError as exc:
        return {"ok": False, "reason": "打开注册表项失败：%s（涉及 HKLM 时请以管理员运行）" % exc}

    try:
        try:
            data, _type = winreg.QueryValueEx(key, item["name"])
        except OSError as exc:
            winreg.CloseKey(key)
            return {"ok": False, "reason": "读取启动项失败：%s" % exc}

        backup = _disabled_key(hive, create=True)
        if backup is None:
            winreg.CloseKey(key)
            return {"ok": False, "reason": "创建备份键失败（涉及 HKLM 时请以管理员运行）"}
        try:
            record = json.dumps(
                {
                    "name": item["name"],
                    "command": str(data),
                    "source": "registry",
                    "key_path": item["key_path"],
                    "hive": item.get("hive", ""),
                },
                ensure_ascii=False,
            )
            winreg.SetValueEx(backup, item["name"], 0, winreg.REG_SZ, record)
        finally:
            winreg.CloseKey(backup)

        try:
            winreg.DeleteValue(key, item["name"])
        except OSError as exc:
            winreg.CloseKey(key)
            return {"ok": False, "reason": "删除启动项失败：%s" % exc}
        winreg.CloseKey(key)
        return {"ok": True, "reason": ""}
    except Exception as exc:  # noqa: BLE001
        try:
            winreg.CloseKey(key)
        except OSError:
            pass
        return {"ok": False, "reason": str(exc)}


def _disable_folder_item(item: dict) -> dict:
    source = item.get("file_path")
    if not source or not os.path.isfile(source):
        return {"ok": False, "reason": "启动文件夹中的该文件不存在"}
    os.makedirs(BACKUP_DIR, exist_ok=True)
    target = os.path.join(BACKUP_DIR, os.path.basename(source))
    base, ext = os.path.splitext(target)
    counter = 1
    while os.path.exists(target):
        target = "%s_%d%s" % (base, counter, ext)
        counter += 1
    try:
        shutil.move(source, target)
    except OSError as exc:
        return {"ok": False, "reason": "移动启动文件夹项失败：%s" % exc}
    try:
        with open(target + ".json", "w", encoding="utf-8") as handle:
            json.dump(
                {"original_path": source, "folder": os.path.dirname(source)},
                handle,
                ensure_ascii=False,
            )
    except OSError:
        pass
    return {"ok": True, "reason": ""}


def enable_item(item: dict) -> dict:
    """恢复一个被禁用的启动项。"""
    if item.get("source") == "registry":
        return _enable_registry(item)
    return _enable_folder_item(item)


def _enable_registry(item: dict) -> dict:
    hive = HIVES.get(item.get("hive"))
    if hive is None:
        return {"ok": False, "reason": "无法识别的注册表根键"}

    backup = _disabled_key(hive, create=False)
    if backup is None:
        return {"ok": False, "reason": "找不到禁用备份键"}

    value_name = item.get("disabled_name") or item["name"]
    try:
        record_raw, _type = winreg.QueryValueEx(backup, value_name)
    except OSError as exc:
        winreg.CloseKey(backup)
        return {"ok": False, "reason": "读取备份失败：%s" % exc}
    finally:
        try:
            winreg.CloseKey(backup)
        except OSError:
            pass

    try:
        record = json.loads(record_raw)
    except (ValueError, TypeError):
        return {"ok": False, "reason": "备份数据已损坏"}

    key_path = record.get("key_path") or item.get("key_path")
    name = record.get("name") or item["name"]
    command = record.get("command") or item.get("command") or ""

    try:
        key = winreg.OpenKey(hive, key_path, 0, winreg.KEY_READ | winreg.KEY_WRITE)
    except OSError as exc:
        return {"ok": False, "reason": "打开注册表项失败：%s（涉及 HKLM 时请以管理员运行）" % exc}
    try:
        winreg.SetValueEx(key, name, 0, winreg.REG_SZ, command)
    finally:
        winreg.CloseKey(key)

    backup = _disabled_key(hive, create=False)
    if backup is not None:
        try:
            winreg.DeleteValue(backup, value_name)
        except OSError:
            pass
        finally:
            try:
                winreg.CloseKey(backup)
            except OSError:
                pass
    return {"ok": True, "reason": ""}


def _enable_folder_item(item: dict) -> dict:
    backup_dir = BACKUP_DIR
    if not os.path.isdir(backup_dir):
        return {"ok": False, "reason": "找不到禁用备份目录"}

    candidate = None
    for entry in os.listdir(backup_dir):
        if entry.endswith(".json"):
            continue
        if entry == item["name"]:
            candidate = os.path.join(backup_dir, entry)
            break
    if candidate is None:
        return {"ok": False, "reason": "备份文件中找不到该项"}

    target = item.get("file_path") or os.path.join(item.get("location") or "", item["name"])
    if not target:
        return {"ok": False, "reason": "无法确定原始位置"}
    os.makedirs(os.path.dirname(target), exist_ok=True)
    try:
        shutil.move(candidate, target)
    except OSError as exc:
        return {"ok": False, "reason": "还原启动文件夹项失败：%s" % exc}
    meta = candidate + ".json"
    if os.path.isfile(meta):
        try:
            os.remove(meta)
        except OSError:
            pass
    return {"ok": True, "reason": ""}


def delete_item(item: dict) -> dict:
    """永久删除一个启动项（注册表项直接删除；启动文件夹项移入回收站由调用方处理）。"""
    if item.get("source") == "registry":
        hive = HIVES.get(item.get("hive"))
        if hive is None:
            return {"ok": False, "reason": "无法识别的注册表根键"}
        try:
            key = winreg.OpenKey(hive, item["key_path"], 0, winreg.KEY_READ | winreg.KEY_WRITE)
        except OSError as exc:
            return {"ok": False, "reason": "打开注册表项失败：%s" % exc}
        try:
            winreg.DeleteValue(key, item["name"])
            return {"ok": True, "reason": ""}
        except OSError as exc:
            return {"ok": False, "reason": "删除失败：%s" % exc}
        finally:
            try:
                winreg.CloseKey(key)
            except OSError:
                pass

    path = item.get("file_path")
    if path and os.path.isfile(path) and os.path.dirname(path) != BACKUP_DIR:
        try:
            os.remove(path)
            return {"ok": True, "reason": "", "deleted_path": path}
        except OSError as exc:
            return {"ok": False, "reason": "删除失败：%s" % exc}
    return {"ok": False, "reason": "该启动项无法直接删除"}


def add_item(name: str, command: str, hive_name: str = "HKCU") -> dict:
    """新增一个注册表启动项（默认写入当前用户 Run 键，无需管理员权限）。"""
    name = (name or "").strip()
    command = (command or "").strip()
    if not name or not command:
        return {"ok": False, "reason": "名称与命令不能为空"}
    hive = HIVES.get(hive_name)
    if hive is None:
        return {"ok": False, "reason": "无法识别的注册表根键"}
    subkey = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Run"
    try:
        key = winreg.CreateKeyEx(hive, subkey, 0, winreg.KEY_SET_VALUE)
    except OSError as exc:
        return {"ok": False, "reason": "打开注册表项失败：%s（涉及 HKLM 时请以管理员运行）" % exc}
    try:
        winreg.SetValueEx(key, name, 0, winreg.REG_SZ, command)
        return {"ok": True, "reason": ""}
    except OSError as exc:
        return {"ok": False, "reason": "写入失败：%s" % exc}
    finally:
        try:
            winreg.CloseKey(key)
        except OSError:
            pass
