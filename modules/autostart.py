# -*- coding: utf-8 -*-
"""开机自启开关（用户级启动项）。

通过当前用户的 Run 键登记/移除本程序，不触碰系统级启动项：
    HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\Run
"""

import os
import sys
import winreg

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "WildCodeToolbox"


def launch_command():
    """开机自启时执行的命令行（打包运行时指向 exe，源码运行时指向解释器 + main.py）。"""
    if getattr(sys, "frozen", False):
        return '"%s"' % os.path.abspath(sys.executable)
    entry = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "main.py"
    )
    python = sys.executable
    pythonw = os.path.join(os.path.dirname(python), "pythonw.exe")
    if os.path.isfile(pythonw):
        python = pythonw
    return '"%s" "%s"' % (python, entry)


def current_command(key_path=RUN_KEY):
    """Run 键里现在登记的命令行；没登记返回空串。"""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            value, _kind = winreg.QueryValueEx(key, VALUE_NAME)
        return value or ""
    except OSError:
        return ""


def sync(key_path=RUN_KEY):
    """打包版启动时把登记项改指自己的 exe。

    源码运行时登记的 pythonw + main.py 在换机或删 Python 之后会变成一条死命令，
    这里只在已开自启、且路径确实不一致时改一次，返回值表示是否动过。
    """
    if not getattr(sys, "frozen", False) or not is_enabled(key_path):
        return False
    if current_command(key_path) == launch_command():
        return False
    return enable(key_path)


def is_enabled(key_path=RUN_KEY):
    """当前是否已登记开机自启。"""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            value, _kind = winreg.QueryValueEx(key, VALUE_NAME)
        return bool(value)
    except OSError:
        return False


def enable(key_path=RUN_KEY):
    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, launch_command())
    except OSError:
        return False
    return is_enabled(key_path)


def disable(key_path=RUN_KEY):
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE
        ) as key:
            winreg.DeleteValue(key, VALUE_NAME)
    except OSError:
        pass
    return not is_enabled(key_path)


def set_enabled(flag, key_path=RUN_KEY):
    return enable(key_path) if flag else disable(key_path)
