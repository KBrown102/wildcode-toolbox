# -*- coding: utf-8 -*-
"""资源管理器右键菜单：选中文件 / 文件夹后「用 WildCode 粉碎」。

只写 HKCU（当前用户），不需要管理员，也不改系统全局设置。
组件中心那开关控制的就是这里的两条 verb：关掉就删干净，不留残留。

菜单文字是「用 WildCode 粉碎」，注册表键名 WildCodeShred：
键名要和 iss 里的 uninsdeletekey 对得上，两边必须同步改，漏一处就留一条删不掉的菜单项。
"""

import os
import sys
import winreg

FILE_KEY = r"Software\Classes\*\shell\WildCodeShred"
FOLDER_KEY = r"Software\Classes\Directory\shell\WildCodeShred"
VERB_LABEL = "用 WildCode 粉碎"
VERB_HINT = "用随机数据覆写后删除，不可恢复"


def _script_main():
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "main.py")


def _python_for_scripts():
    """开发态用 pythonw，避免每次右键闪一个控制台窗口。"""
    pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return pythonw if os.path.isfile(pythonw) else sys.executable


def command_line():
    """右键点下去实际执行的命令行；%1 是资源管理器传进来的路径。"""
    if getattr(sys, "frozen", False):
        return '"%s" --shred "%%1"' % os.path.abspath(sys.executable)
    return '"%s" "%s" --shred "%%1"' % (_python_for_scripts(), _script_main())


def icon_value():
    """右键菜单项左边的图标；开发态用仓库里的 assets/app.ico。"""
    if getattr(sys, "frozen", False):
        return '"%s",0' % os.path.abspath(sys.executable)
    base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    icon = os.path.join(base, "assets", "app.ico")
    return ('"%s",0' % icon) if os.path.isfile(icon) else ""


def _write_verb(key_path):
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_WRITE) as key:
        winreg.SetValueEx(key, "", 0, winreg.REG_SZ, VERB_LABEL)
        winreg.SetValueEx(key, "MUIVerb", 0, winreg.REG_SZ, VERB_LABEL)
        winreg.SetValueEx(key, "Icon", 0, winreg.REG_EXPAND_SZ, icon_value())
        # 不写 Extended：写了就变成"按住 Shift 才出现"的老式菜单
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key_path + r"\command", 0,
                            winreg.KEY_WRITE) as key:
        winreg.SetValueEx(key, "", 0, winreg.REG_SZ, command_line())


def install():
    """注册两条 verb（文件、文件夹）。返回 (ok, 说明)。"""
    try:
        _write_verb(FILE_KEY)
        _write_verb(FOLDER_KEY)
    except OSError as exc:
        return False, "写注册表失败：%s" % exc
    return True, "已注册右键菜单"


def _delete_key_tree(path):
    """递归删一条 verb；键不存在不算错。"""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0,
                            winreg.KEY_READ | winreg.KEY_WRITE) as key:
            while True:
                try:
                    child = winreg.EnumKey(key, 0)
                except OSError:
                    break
                _delete_key_tree(path + "\\" + child)
    except FileNotFoundError:
        return
    except OSError:
        return
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path)
    except OSError:
        pass


def uninstall():
    """删掉两条 verb 及其 command 子键。返回 (ok, 说明)。"""
    try:
        _delete_key_tree(FILE_KEY + r"\command")
        _delete_key_tree(FILE_KEY)
        _delete_key_tree(FOLDER_KEY + r"\command")
        _delete_key_tree(FOLDER_KEY)
    except OSError as exc:
        return False, "清理注册表失败：%s" % exc
    return True, "已移除右键菜单"


def is_installed():
    """文件 verb 的 command 存在就算装了。"""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, FILE_KEY + r"\command", 0,
                            winreg.KEY_READ) as key:
            value, _kind = winreg.QueryValueEx(key, "")
        return bool(value)
    except OSError:
        return False


def current_command():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, FILE_KEY + r"\command", 0,
                            winreg.KEY_READ) as key:
            value, _kind = winreg.QueryValueEx(key, "")
        return value
    except OSError:
        return ""
