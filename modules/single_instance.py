# -*- coding: utf-8 -*-
"""单实例守卫。

同一用户会话内只允许运行一份工具箱；再次启动时不会开出第二个窗口，
而是通过命名事件唤起已在运行（可能已缩进托盘）的实例并立即退出。

跨权限说明：Windows 的强制性完整性控制（MIC）会拒绝“高完整性进程”
对“普通完整性进程”创建的命名对象申请写权限，CreateMutexW 会返回
ERROR_ACCESS_DENIED（而不是 ERROR_ALREADY_EXISTS）。
这种拒绝本身就等价于“同名对象已存在”，因此同样判定为已有实例——
这正是“普通权限运行时点以管理员身份重启会出现两个托盘图标”的根因。
"""

import ctypes
import os
import threading
import time
from ctypes import wintypes

_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

ERROR_ACCESS_DENIED = 5
ERROR_ALREADY_EXISTS = 183
EVENT_MODIFY_STATE = 0x0002
WAIT_OBJECT_0 = 0x00000000

_kernel32.CreateMutexW.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)
_kernel32.CreateMutexW.restype = wintypes.HANDLE
_kernel32.CreateEventW.argtypes = (
    wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR
)
_kernel32.CreateEventW.restype = wintypes.HANDLE
_kernel32.OpenEventW.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR)
_kernel32.OpenEventW.restype = wintypes.HANDLE
_kernel32.SetEvent.argtypes = (wintypes.HANDLE,)
_kernel32.SetEvent.restype = wintypes.BOOL
_kernel32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
_kernel32.WaitForSingleObject.restype = wintypes.DWORD
_kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
_kernel32.CloseHandle.restype = wintypes.BOOL


class SingleInstance:
    """命名互斥体 + 命名事件实现的单实例守卫。"""

    def __init__(self, app_id=None):
        # WT_INSTANCE 只用于调试：起第二个窗口验证界面时，别去抢正式那份的互斥体
        app_id = app_id or os.environ.get("WT_INSTANCE") or "WildCodeToolbox"
        self._app_id = app_id
        self._mutex_name = "Local\\%s.SingleInstance.Mutex" % app_id
        self._event_name = "Local\\%s.SingleInstance.Activate" % app_id
        self._ack_name = "Local\\%s.SingleInstance.Ack" % app_id
        self._mutex = None
        self._pending = False
        self._stop = threading.Event()
        self._thread = None
        self._foreign = False

    @property
    def foreign(self):
        """已有实例存在，但以不同完整性级别（管理员/普通）运行，无法唤起。"""
        return self._foreign

    # ------------------------------------------------------------ 抢占
    def acquire(self, timeout=0.0, interval=0.2):
        """抢占互斥体。返回 True 表示本进程是唯一实例。

        timeout 用于“以管理员身份重启”的交接期：旧实例正在退出、单例锁
        尚未释放，给新实例一段重试时间，避免把自己的前任误判为重复实例。
        """
        deadline = time.monotonic() + max(0.0, timeout)
        while True:
            handle = _kernel32.CreateMutexW(None, False, self._mutex_name)
            if handle and ctypes.get_last_error() != ERROR_ALREADY_EXISTS:
                self._mutex = handle
                self._foreign = False
                return True
            if handle:
                _kernel32.CloseHandle(handle)
                self._foreign = False
            else:
                # 拿不到句柄：只有“同名对象已存在但拒绝访问”（跨完整性级别，
                # 例如普通实例已被管理员实例占用）才算已有实例；
                # 其它异常一律放行，避免策略问题导致程序打不开。
                if ctypes.get_last_error() != ERROR_ACCESS_DENIED:
                    return True
                self._foreign = True
            if time.monotonic() >= deadline:
                return False
            time.sleep(interval)

    # ------------------------------------------------------------ 通知已有实例
    def notify_existing(self, attempts=5, interval=0.2):
        """告知已在运行的实例把主窗口显示出来；失败返回 False。

        跨完整性级别时 OpenEventW 同样会被拒绝（等价于无法唤起），
        此时只能放弃唤起，由调用方给出可见提示。
        """
        for index in range(max(1, attempts)):
            handle = _kernel32.OpenEventW(EVENT_MODIFY_STATE, False, self._event_name)
            if handle:
                ok = bool(_kernel32.SetEvent(handle))
                _kernel32.CloseHandle(handle)
                if ok:
                    return True
            if index + 1 < attempts:
                time.sleep(interval)
        return False

    # ------------------------------------------------------------ 监听唤起
    def listen(self, root, callback):
        """等待唤起信号，并在 Tk 主线程中回调 callback。

        注意：Tk 只能在主线程访问，因此后台线程只负责置位 _pending，
        真正的回调由主线程 after 轮询触发。
        """
        handle = _kernel32.CreateEventW(None, False, False, self._event_name)
        if not handle:
            return False
        self._pending = False

        def waiter():
            while not self._stop.is_set():
                if _kernel32.WaitForSingleObject(handle, 300) == WAIT_OBJECT_0:
                    self._pending = True

        self._thread = threading.Thread(target=waiter, name="single-instance", daemon=True)
        self._thread.start()

        def poll():
            if self._stop.is_set():
                return
            if self._pending:
                self._pending = False
                try:
                    callback()
                except Exception:  # noqa: BLE001 界面已销毁
                    pass
            try:
                root.after(300, poll)
            except Exception:  # noqa: BLE001 主窗口已退出
                pass

        try:
            root.after(300, poll)
        except Exception:  # noqa: BLE001
            return False
        return True

    def watch(self, callback, poll=0.4):
        """后台线程等唤起事件，收到一次就调 callback()。

        WebView2 外壳没有 Tk 主循环可挂 after 轮询，用这条；
        第二个实例 notify_existing() 置位后，这边把藏在托盘的窗口叫回来。
        """
        handle = _kernel32.CreateEventW(None, False, False, self._event_name)
        if not handle:
            return False
        ack = _kernel32.CreateEventW(None, False, False, self._ack_name)

        def waiter():
            while not self._stop.is_set():
                if _kernel32.WaitForSingleObject(handle, int(poll * 1000)) == WAIT_OBJECT_0:
                    try:
                        callback()
                    except Exception:  # noqa: BLE001 界面已销毁
                        pass
                    if ack:
                        # 回执：告诉唤起方窗口已经亮了，不用再干等单例交接
                        _kernel32.SetEvent(ack)
            if ack:
                _kernel32.CloseHandle(ack)
            _kernel32.CloseHandle(handle)

        threading.Thread(target=waiter, name="single-instance-watch", daemon=True).start()
        return True

    def poke_existing(self, ack_timeout=1.2):
        """唤起已有实例并等它回执；返回 True 表示对面的界面已经响应。

        以前重复启动要在 acquire 里干等 8 秒（那是给「重启交接」留的），
        等完才去唤起。有回执之后，对面活着就是毫秒级返回；等不到回执
        说明对面正在退出，调用方再走 acquire(timeout) 的老路。
        """
        ack = _kernel32.CreateEventW(None, False, False, self._ack_name)
        if ack:
            _kernel32.WaitForSingleObject(ack, 0)      # 清掉上一次没人领的回执
        try:
            if not self.notify_existing(attempts=1):
                return False
            if not ack:
                return False
            deadline = time.monotonic() + max(0.0, ack_timeout)
            while time.monotonic() < deadline:
                if _kernel32.WaitForSingleObject(ack, 200) == WAIT_OBJECT_0:
                    return True
            return False
        finally:
            if ack:
                _kernel32.CloseHandle(ack)

    def release(self):
        self._stop.set()
        if self._mutex:
            _kernel32.CloseHandle(self._mutex)
            self._mutex = None
