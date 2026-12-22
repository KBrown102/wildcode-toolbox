# -*- coding: utf-8 -*-
"""WildCode 工具箱 —— 程序入口。

运行方式:
    python main.py                 主界面（WebView2 外壳，七个页面）
    python main.py --app shelf     只运行一个组件（独立窗口）
    python main.py --shred 路径     资源管理器右键进来的文件粉碎
"""

import ctypes
import os
import sys
import traceback

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

WINDOW_TITLE = "WildCode 工具箱"  # 与 modules/appinfo.py 的 APP_TITLE 保持一致

# windowed 冻结模式下 sys.stdout / sys.stderr 为 None，
# 先做流守卫并把异常写入 exe 同目录日志，方便无控制台排查。
_CRASH_LOG = None


class _LazyLogStream:
    """延迟创建的日志流：只有真正写入时才生成日志文件，避免空日志。"""

    def __init__(self, path):
        self._path = path
        self._handle = None

    def _ensure(self):
        if self._handle is None:
            try:
                self._handle = open(self._path, "a", encoding="utf-8")
            except OSError:
                self._handle = False
        return self._handle

    def write(self, text):
        handle = self._ensure()
        if handle:
            try:
                handle.write(text)
                handle.flush()
            except OSError:
                pass
        return len(text)

    def flush(self):
        handle = self._ensure()
        if handle:
            try:
                handle.flush()
            except OSError:
                pass

    def isatty(self):
        return False


def _guard_streams():
    global _CRASH_LOG
    if not getattr(sys, "frozen", False):
        return
    _CRASH_LOG = os.path.join(
        os.path.dirname(os.path.abspath(sys.executable)), "wildcodetoolbox.log"
    )
    stream = _LazyLogStream(_CRASH_LOG)
    if sys.stdout is None:
        sys.stdout = stream
    if sys.stderr is None:
        sys.stderr = stream


def _write_crash(detail: str):
    if not _CRASH_LOG:
        return
    try:
        with open(_CRASH_LOG, "a", encoding="utf-8") as handle:
            handle.write(detail + "\n")
    except OSError:
        pass


def _enable_dpi_awareness():
    """让界面在高分屏下保持清晰（失败不影响运行）。"""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def _message(title, text, flags=0x10):
    """系统消息框：外壳没有 Tk，报错时只能走这个。"""
    try:
        ctypes.windll.user32.MessageBoxW(None, text, title, flags)
    except Exception:  # noqa: BLE001
        pass


def _activate_existing():
    """把已经在跑的窗口提到前面；找不到窗口返回 False。"""
    from modules import main_window
    hwnd = main_window.find_window_by_title(WINDOW_TITLE)
    if not hwnd:
        return False
    try:
        return main_window.show_window(hwnd)
    except Exception:  # noqa: BLE001
        return False


def _notify_already_running(foreign: bool):
    """已有实例在运行时给出可见反馈，避免“双击没反应”。

    同权限实例会被命名事件唤起；只有跨权限（普通 vs 管理员）无法唤起时
    才需要这一句提示。
    """
    lines = ["%s 已在运行。" % WINDOW_TITLE]
    if foreign:
        lines.append("已有一个以不同权限（可能是管理员）运行的实例。")
    lines.append("请从任务栏或窗口里找到它。")
    _message(WINDOW_TITLE, "\n".join(lines), 0x40)


def _parse_app_arg(argv):
    """解析 `--app <id>`；没有该参数返回 None。"""
    items = list(argv[1:])
    for index, item in enumerate(items):
        if item in ("--app", "-a"):
            if index + 1 < len(items):
                return items[index + 1]
            return ""
        if item.startswith("--app="):
            return item.split("=", 1)[1]
    return None


def _parse_shred_arg(argv):
    """解析 `--shred <路径...>`；没有该参数返回 None。

    资源管理器右键（verb 的 command 里写的是 `--shred "%1"`）走这条，
    没有路径时也认（等于空窗口，跟托盘菜单点开一样）。
    """
    items = list(argv[1:])
    for index, item in enumerate(items):
        if item == "--shred":
            return [part for part in items[index + 1:] if not part.startswith("--")]
        if item.startswith("--shred="):
            return [item.split("=", 1)[1]]
    return None


def _run():
    _enable_dpi_awareness()

    shred_paths = _parse_shred_arg(sys.argv)
    if shred_paths is not None:
        from gui import shred_window
        return shred_window.run([path.strip('"') for path in shred_paths])

    app_id = _parse_app_arg(sys.argv)
    if app_id is not None:
        # 单组件模式：一个进程只跑一个组件，自己一套单实例锁
        if not app_id.strip():
            _message("缺少组件 id", "用法：WildCodeToolbox.exe --app <组件 id>", 0x30)
            return 2
        from modules import plugins_host
        plugin = plugins_host.get(app_id.strip())
        if plugin is not None and getattr(plugin, "web_app", False):
            from gui.web_single import run as run_web_single
            return run_web_single(plugin.id)
        from gui.single_app import run as run_single
        return run_single(app_id.strip())

    # 进程单例锁：已有实例在运行时，唤起它并直接退出，不再开第二个窗口。
    # 先唤起并等对面回执（毫秒级）；等不到回执说明对面正在退出交接
    # （重启自己、刚点了退出），再按老办法等它让出互斥体——旧实例退出、
    # 单例锁尚未释放，此时不能把自己的前任当成重复实例而退出。
    from modules.single_instance import SingleInstance

    instance = SingleInstance()
    if not instance.acquire(timeout=0.0):
        if instance.poke_existing():
            return 0
        if not instance.acquire(timeout=8.0):
            if not instance.notify_existing() and not _activate_existing():
                _notify_already_running(instance.foreign)
            return 0

    try:
        from modules import autostart
        autostart.sync()
    except Exception:  # noqa: BLE001
        pass

    try:
        from webui import app as shell
    except Exception as exc:  # noqa: BLE001
        instance.release()
        _message(
            "启动失败",
            "加载界面模块失败：\n%s\n\n请确认已安装依赖：pip install -r requirements.txt" % exc,
        )
        return 1

    try:
        shell.main()
    finally:
        instance.release()
    return 0


def main():
    _guard_streams()
    try:
        return _run()
    except Exception:  # noqa: BLE001
        detail = traceback.format_exc()
        _write_crash(detail)
        _message("程序异常", detail[-1500:])
        return 1


if __name__ == "__main__":
    import multiprocessing

    multiprocessing.freeze_support()
    sys.exit(main())
