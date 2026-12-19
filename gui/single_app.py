# -*- coding: utf-8 -*-
"""单组件独立窗口：`WildCodeToolbox.exe --app <组件 id>`。

同一个 exe 跑一种角色：只加载这一个组件的后台对象，窗口里只放这一个组件的
配置界面（界面来自 manifest 声明的 ui 模块，与组件中心里那份是同一份代码）。
"""

import os
import sys
import tkinter as tk
from tkinter import ttk, messagebox

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from modules import paths, settings  # noqa: E402
from modules import plugins_host     # noqa: E402
from gui import theme                # noqa: E402
from gui.theme import C              # noqa: E402
from gui.frameless import FramelessWindow  # noqa: E402
from gui.window_controls import WindowControls  # noqa: E402
from gui import plugin_page          # noqa: E402

# 每个组件单独开窗时给一个合身的默认尺寸（宽, 高）
SIZES = {
    "accel": (620, 860),
    "space": (580, 460),
    "shelf": (720, 940),
    "generic": (560, 480),
}


class SingleApp:
    """只跑一个组件的迷你宿主，接口与主窗口对齐（apply_component_config / set_status）。"""

    def __init__(self, root, plugin, instance=None):
        self.root = root
        self.plugin = plugin
        self.instance = instance
        self.components = {}
        self.tray = None
        self.parent = None
        self.page = None
        self.plugin_errors = []
        self._after_jobs = []

        width, height = SIZES.get(plugin.detail, SIZES["generic"])
        root.title("%s · WildCode 工具箱" % plugin.name)
        root.geometry("%dx%d" % (width, height))
        root.minsize(min(width, 520), min(height, 380))

        theme.init(root)
        # 带 form_ui 卡片的页面用整页底色 C.BG 浮卡片；加速类还走 gui/accel_ui 的
        # 旧式 ttk 控件，直接铺在 C.CARD 上，保持原样不强行套底色。
        self._page_bg = C.CARD if plugin.detail == "accel" else C.BG
        self._page_style = "TFrame" if self._page_bg == C.CARD else "Page.TFrame"
        # 根窗口默认 SystemButtonFace（浅灰 #f0f0f0），任何没被控件盖住的缝都会露白边；
        # 先铺成页面底色，后面只在这层上放内容。
        root.configure(bg=self._page_bg)
        self._apply_icon()
        self.frameless = FramelessWindow(root, min_width=width, min_height=height)
        self.frameless.apply()

        self._build_header()
        self._build_content()
        self._build_status()
        self._bind_window()
        self._apply_backdrop()
        self.frameless.center()
        self.after(150, self.frameless.center)

        self._start_component()
        self._build_page()
        self._report_errors()

    # ------------------------------------------------------------ 外观
    def after(self, ms, callback):
        """登记 after 任务，关窗时统一取消，避免销毁后再回调报错。"""
        try:
            job = self.root.after(ms, callback)
        except tk.TclError:
            return None
        self._after_jobs.append(job)
        return job

    def _apply_icon(self):
        ico = paths.resource_path(*paths.APP_ICON_ICO.split("/"))
        png = paths.resource_path(*paths.APP_ICON_PNG.split("/"))
        try:
            if os.path.isfile(ico):
                self.root.iconbitmap(default=ico)
        except tk.TclError:
            pass
        try:
            if os.path.isfile(png):
                self._icon_photo = tk.PhotoImage(master=self.root, file=png)
                self.root.iconphoto(True, self._icon_photo)
        except tk.TclError:
            pass

    def _apply_backdrop(self):
        acrylic = theme.enable_acrylic(self.root)
        if acrylic:
            theme.enable_transparent_corners(self.root, True)

    def _build_header(self):
        self.header = tk.Frame(self.root, bg=C.HEADER, height=theme.px(48))
        self.header.pack(fill="x")
        self.header.pack_propagate(False)
        tk.Label(
            self.header,
            text="%s %s" % (self.plugin.icon or "🧩", self.plugin.name),
            bg=C.HEADER, fg=C.TEXT, font=theme.font(11, True),
        ).pack(side="left", padx=theme.px(10))
        tk.Label(
            self.header, text="独立组件 · WildCode 工具箱",
            bg=C.HEADER, fg=C.TEXT_MUTED, font=theme.font(8),
        ).pack(side="left")
        self.controls = WindowControls(
            self.header, bg_color=C.HEADER,
            on_minimize=self.frameless.minimize,
            on_toggle=None,
            on_close=self.close,
        )
        try:
            self.controls.maximize_button.pack_forget()
        except Exception:  # noqa: BLE001
            pass
        self.controls.pack(side="right")

    def _build_content(self):
        # 整页铺页面底色（对齐主程序壳层），卡片（C.CARD）才浮在页面上；
        # 四周不再留露出根窗口的缝隙。
        bg = self._page_bg
        holder = tk.Frame(self.root, bg=bg)
        holder.pack(fill="both", expand=True)
        self._canvas = tk.Canvas(holder, bg=bg, highlightthickness=0, bd=0)
        bar = ttk.Scrollbar(
            holder, orient="vertical", style="Page.Vertical.TScrollbar",
            command=self._canvas.yview,
        )
        self._canvas.configure(yscrollcommand=bar.set)
        self.container = ttk.Frame(
            self._canvas, style=self._page_style,
            padding=(theme.px(16), theme.px(14), theme.px(8), theme.px(14)),
        )
        self._window_item = self._canvas.create_window((0, 0), window=self.container, anchor="nw")
        self.container.bind(
            "<Configure>", lambda _e: self._canvas.configure(scrollregion=self._canvas.bbox("all"))
        )
        self._canvas.bind(
            "<Configure>",
            lambda e: self._canvas.itemconfigure(self._window_item, width=e.width),
        )
        self._canvas.pack(side="left", fill="both", expand=True)
        bar.pack(side="right", fill="y")
        self._bind_wheel()

    def _bind_wheel(self):
        def scroll(event):
            try:
                self._canvas.yview_scroll(int(-event.delta / 120), "units")
            except tk.TclError:
                pass

        self._canvas.bind("<MouseWheel>", scroll)

        def bind_all(widget):
            widget.bind("<MouseWheel>", scroll, add="+")
            for child in widget.winfo_children():
                bind_all(child)

        self.after(200, lambda: bind_all(self.container))
    def _build_status(self):
        bar = tk.Frame(self.root, bg=C.STATUS, height=theme.px(26))
        bar.pack(fill="x", side="bottom")
        bar.pack_propagate(False)
        self._status_var = tk.StringVar(value="%s 已就绪" % self.plugin.name)
        tk.Label(bar, textvariable=self._status_var, bg=C.STATUS, fg=C.TEXT_DIM,
                 font=theme.font(9), anchor="w").pack(fill="x", padx=theme.px(10))

    def _bind_window(self):
        draggable = [self.header]
        for child in self.header.winfo_children():
            if isinstance(child, tk.Label):
                draggable.append(child)
        self.frameless.bind_drag(*draggable)
        self.frameless.bind_resize(self.root)
        self.root.protocol("WM_DELETE_WINDOW", self.close)

    # ------------------------------------------------------------ 宿主接口
    def set_status(self, text):
        try:
            self._status_var.set(text)
        except tk.TclError:
            pass

    def apply_component_config(self):
        """页面保存后调用：只重应用本组件。"""
        manager = self.components.get(self.plugin.id)
        if manager is None:
            return
        section = settings.load_config().get(self.plugin.section) or {}
        try:
            manager.apply(section)
        except Exception as exc:  # noqa: BLE001
            self.set_status("应用失败：%s" % exc)
            return
        error = getattr(manager, "relay_error", None)
        if error and self.page is not None and self.plugin.detail == "accel":
            from gui import accel_ui
            if accel_ui.offer_takeover(self.page, error):
                try:
                    manager.apply(section)
                except Exception:  # noqa: BLE001
                    pass

    def _hooks(self):
        def low_space_alert(free_gb, threshold_gb, path):
            message = "%s 剩余空间不足：%.1f GB（阈值 %.1f GB）" % (
                path, free_gb, threshold_gb)
            messagebox.showwarning("磁盘空间不足", message, parent=self.root)

        def notify_shelf(title, message):
            self.set_status("%s：%s" % (title, message))

        def accel_result():
            if self.page is not None:
                self.page.refresh_status()

        return {
            "low_space_alert": low_space_alert,
            "notify_shelf": notify_shelf,
            "accel_result": accel_result,
        }

    # ------------------------------------------------------------ 启动
    def _start_component(self):
        if not self.plugin.has_manager:
            return
        try:
            manager = plugins_host.create_manager(self.plugin, self.root, self._hooks())
        except Exception as exc:  # noqa: BLE001
            self.plugin_errors.append((self.plugin.id, "创建失败：%s" % exc))
            return
        if manager is None:
            return
        self.components[self.plugin.id] = manager
        try:
            manager.apply(settings.load_config().get(self.plugin.section) or {})
        except Exception as exc:  # noqa: BLE001
            self.plugin_errors.append((self.plugin.id, "启动失败：%s" % exc))

    def _build_page(self):
        try:
            self.page = plugin_page.build_page(
                self.plugin, self.container, app=self, host=None, standalone=True
            )
        except Exception as exc:  # noqa: BLE001
            tk.Label(self.container, text="界面加载失败：%s" % exc,
                     bg=self._page_bg, fg=C.WARN, font=theme.font(9),
                     justify="left", wraplength=520).pack(anchor="w")
            return
        if self.page is None:
            tk.Label(
                self.container,
                text="%s 没有声明界面模块（manifest 缺 ui 字段），\n"
                     "只能用组件中心里的通用信息页查看它。" % self.plugin.name,
                bg=self._page_bg, fg=C.TEXT_DIM, font=theme.font(9), justify="left",
            ).pack(anchor="w")

    def _report_errors(self):
        if not self.plugin_errors:
            return
        text = "\n".join("%s：%s" % (pid, msg) for pid, msg in self.plugin_errors)
        self.set_status("启动异常：" + text.replace("\n", " / "))

    # ------------------------------------------------------------ 退出
    def close(self):
        for job in self._after_jobs:
            try:
                self.root.after_cancel(job)
            except tk.TclError:
                pass
        self._after_jobs = []
        for manager in list(self.components.values()):
            try:
                manager.stop()
            except Exception:  # noqa: BLE001
                pass
        if self.instance is not None:
            try:
                self.instance.release()
            except Exception:  # noqa: BLE001
                pass
        try:
            self.root.destroy()
        except tk.TclError:
            pass


def run(plugin_id):
    """进程入口：跑一个组件并等窗口关闭；返回退出码。"""
    plugin = plugins_host.get(plugin_id)
    if plugin is None:
        known = ", ".join(p.id for p in plugins_host.plugins()) or "（没扫到任何组件）"
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(
            "找不到组件",
            "没有 id 为 %s 的组件。\n\n当前可用的组件：\n%s" % (plugin_id, known),
        )
        root.destroy()
        return 2

    from modules.single_instance import SingleInstance

    instance = SingleInstance(app_id="WildCodeToolbox.App.%s" % plugin.id)
    if not instance.acquire(timeout=3.0):
        if not instance.notify_existing():
            root = tk.Tk()
            root.withdraw()
            messagebox.showinfo(
                "已经开着",
                "%s 已经在一个独立窗口里运行（或正在以管理员身份运行）。" % plugin.name,
            )
            root.destroy()
        return 0

    try:
        from tkinterdnd2 import TkinterDnD
        root = TkinterDnD.Tk()
    except Exception:  # noqa: BLE001
        root = tk.Tk()

    app = SingleApp(root, plugin, instance)
    if not plugin.standalone:
        app.set_status("这个组件没有声明 standalone，仍可这样运行，只是不保证会话独立")
    root.mainloop()
    instance.release()
    return 0
