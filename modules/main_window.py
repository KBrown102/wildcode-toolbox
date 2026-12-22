# -*- coding: utf-8 -*-
"""定位工具箱自己的主窗口句柄。

不要再用 FindWindowW(None, 标题)：Win11 的 Shell 会为一个窗口在任务栏 /
Alt-Tab 那层建一个同名的 Windows.Internal.Shell.TabProxyWindow（归 explorer.exe），
FindWindow 按 Z 序先撞上它。把最小化、最大化、关闭、拖动发给那层影子窗，
主窗口一点反应都没有，看起来就是右上角三个按钮全失灵。

这里按「本进程 + WindowsForms 顶层可见窗」认人；跨进程唤起（第二个实例
找第一个实例）才按标题找，但仍然只认 WindowsForms 窗体，把影子窗排掉。
"""

import ctypes
import os
from ctypes import wintypes

_u32 = ctypes.windll.user32
_EnumProc = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
_FORM_CLASS_PREFIX = "WindowsForms10."


def _top_windows():
    found = []

    def _collect(hwnd, _lparam):
        found.append(int(hwnd))
        return True

    _u32.EnumWindows(_EnumProc(_collect), 0)
    return found


def _class_of(hwnd):
    buf = ctypes.create_unicode_buffer(256)
    _u32.GetClassNameW(wintypes.HWND(hwnd), buf, 256)
    return buf.value


def _title_of(hwnd):
    buf = ctypes.create_unicode_buffer(512)
    _u32.GetWindowTextW(wintypes.HWND(hwnd), buf, 512)
    return buf.value


def _owner_pid(hwnd):
    pid = wintypes.DWORD()
    _u32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
    return pid.value


def find_main_window(title=None):
    """本进程的主窗句柄（顶层、WindowsForms 窗体）；找不到返回 0。

    title 给了就优先取标题一致的那个，没给或没对上就取第一个对上的窗体。
    不传 title 是为了独立窗（「文件夹 · WildCode 工具箱」）也能找到。
    不要求窗口可见：收进托盘后窗口是 SW_HIDE 状态，托盘「显示主窗口」
    和二次启动唤起都得靠这个句柄把它叫回来。
    """
    pid = os.getpid()
    first_any = 0
    first_visible = 0
    for hwnd in _top_windows():
        if _owner_pid(hwnd) != pid:
            continue
        if not _class_of(hwnd).startswith(_FORM_CLASS_PREFIX):
            continue
        visible = bool(_u32.IsWindowVisible(wintypes.HWND(hwnd)))
        if title and visible and _title_of(hwnd) == title:
            return hwnd
        if visible and not first_visible:
            first_visible = hwnd
        if not first_any:
            first_any = hwnd
    return first_visible or first_any


def find_window_by_title(title):
    """按标题找别的进程里的工具箱主窗（第二个实例唤起第一个实例用）。"""
    for hwnd in _top_windows():
        if not _class_of(hwnd).startswith(_FORM_CLASS_PREFIX):
            continue
        if _title_of(hwnd) == title:
            return hwnd
    return 0


def show_window(hwnd):
    """把窗口从托盘 / 最小化里叫回来并提到最前。"""
    if not hwnd:
        return False
    handle = wintypes.HWND(hwnd)
    if _u32.IsIconic(handle):
        _u32.ShowWindow(handle, 9)      # SW_RESTORE
    else:
        _u32.ShowWindow(handle, 5)      # SW_SHOW
    _u32.SetForegroundWindow(handle)
    return True