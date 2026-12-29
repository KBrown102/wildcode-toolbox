# -*- coding: utf-8 -*-
"""右下角系统托盘小组件。

基于 pystray（Windows 走 win32 后端）实现托盘图标 + 右键菜单：
    显示主窗口 / 隐藏到托盘 / 显示 CPU 内存占用 / 开机自启 / 内存清理 / 退出程序
托盘菜单回调运行在托盘线程，统一经 root.after(0, ...) 切回 Tk 主线程执行；
若环境缺少 pystray 依赖，则自动退化为“无托盘”，不影响主程序运行。
"""

import os

from PIL import Image, ImageDraw, ImageFont

from modules import paths

try:
    import pystray
    from pystray import Menu, MenuItem

    HAS_PYSTRAY = True
except Exception:  # noqa: BLE001
    HAS_PYSTRAY = False


class TrayIcon:
    """系统托盘图标。"""

    def __init__(self, root=None, tooltip="WildCodeToolbox", actions=None,
                 checkers=None, extra_menus=None, dispatcher=None, sections=None,
                 menu_items=None):
        self.root = root
        self.tooltip = tooltip
        self.actions = actions or {}
        self.checkers = checkers or {}
        # extra_menus: [(label, action_name), ...] —— 追加到“退出程序”之前的菜单项
        self.extra_menus = list(extra_menus or [])
        # sections: 带子菜单的分组，形如
        #   {"label": "小组件", "items": [
        #       {"label": "GitHub 加速", "items": [
        #           {"label": "启用", "action": fn, "checked": fn},
        #           {"label": "打开配置…", "action": fn},
        #       ]},
        #       {"label": "文件夹", "action": fn},
        #   ]}
        self.sections = list(sections or [])
        # menu_items: 完整菜单描述，按 WildCode 统一顺序从上到下排列。
        #   动作项：{"label": "...", "action": "show", "checked": "metrics"}
        #   分组项：{"section": {"label": "小组件", "items": [...]}}
        #   分隔线：{"type": "separator"}
        self.menu_items = list(menu_items or [])
        # dispatcher: 回调怎么切回界面线程。Tk 版不传（走 root.after），
        # WebView2 外壳传一个直调（托盘动作里只碰 Win32 与后台模块）。
        self.dispatcher = dispatcher
        self.available = HAS_PYSTRAY
        self.icon = None
        self.last_error = ""
        self._default_image = self._load_image()
        self._image = self._default_image

    # ------------------------------------------------------------ 资源
    def _load_image(self):
        for relative in (paths.APP_ICON_PNG, paths.APP_ICON_ICO):
            path = paths.resource_path(*relative.split("/"))
            if not os.path.isfile(path):
                continue
            try:
                image = Image.open(path).convert("RGBA")
                return image.resize((64, 64), Image.LANCZOS)
            except Exception:  # noqa: BLE001
                continue
        return Image.new("RGBA", (64, 64), (76, 141, 255, 255))

    # ------------------------------------------------------------ 生命周期
    def start(self):
        if not self.available:
            return False
        try:
            if self.menu_items:
                items = [self._build_entry(entry) for entry in self.menu_items]
            else:
                items = [
                    MenuItem("显示主窗口", self._dispatch("show"), default=True),
                    MenuItem("隐藏到托盘", self._dispatch("hide")),
                    Menu.SEPARATOR,
                    MenuItem(
                        "显示 CPU/内存占用",
                        self._dispatch("metrics"),
                        checked=self._checker("metrics"),
                    ),
                    MenuItem(
                        "开机自启",
                        self._dispatch("autostart"),
                        checked=self._checker("autostart"),
                    ),
                    Menu.SEPARATOR,
                    MenuItem("内存清理", self._dispatch("memory")),
                ]
                for label, action_name in self.extra_menus:
                    items.append(MenuItem(label, self._dispatch(action_name)))
                for section in self.sections:
                    items.append(self._build_section(section))
                items.append(Menu.SEPARATOR)
                items.append(MenuItem("退出程序", self._dispatch("exit")))
            menu = Menu(*items)
            self.icon = pystray.Icon("WildCodeToolbox", self._image, self.tooltip, menu)
            self.icon.run_detached()
            return True
        except Exception:  # noqa: BLE001
            import traceback
            self.last_error = traceback.format_exc()
            self.icon = None
            return False

    def _build_entry(self, entry):
        if entry is Menu.SEPARATOR or entry.get("type") == "separator":
            return Menu.SEPARATOR
        if entry.get("section") is not None:
            return self._build_section(entry["section"])
        if entry.get("items") is not None:
            return self._build_section(entry)
        kwargs = {}
        if entry.get("checked"):
            kwargs["checked"] = self._checker(entry["checked"])
        if entry.get("default"):
            kwargs["default"] = True
        return MenuItem(entry.get("label") or "", self._dispatch(entry.get("action") or ""), **kwargs)

    def _build_section(self, spec):
        """把分组描述折成 pystray 的嵌套菜单（MenuItem 的 action 传 Menu 就是子菜单）。"""
        children = []
        for item in spec.get("items") or []:
            children.append(self._build_entry(item))
        return MenuItem(spec.get("label") or "", Menu(*children))

    def _dispatch(self, name):
        """把托盘线程回调送回界面线程执行。"""

        def handler(_icon=None, _item=None):
            callback = self.actions.get(name)
            if callback is None:
                return
            try:
                if self.dispatcher is not None:
                    self.dispatcher(callback)
                elif self.root is not None:
                    self.root.after(0, callback)
            except Exception:  # noqa: BLE001
                pass

        return handler

    def _checker(self, name):
        """菜单勾选状态回调（每次弹出菜单时重新求值）。"""
        checker = self.checkers.get(name)
        if checker is None:
            return None
        return lambda _item=None: bool(checker())

    # ------------------------------------------------------------ 图标更新
    def set_image(self, image):
        """替换托盘图标（传 None 恢复默认图标）。"""
        if self.icon is None:
            return
        self._image = image if image is not None else self._default_image
        try:
            self.icon.icon = self._image
        except Exception:  # noqa: BLE001
            pass

    def set_tooltip(self, text):
        if self.icon is None or not text:
            return
        try:
            self.icon.title = text
        except Exception:  # noqa: BLE001
            pass

    def update_metrics(self, cpu, mem, tooltip=None):
        """把 CPU / 内存占用画到托盘图标上。"""
        self.set_image(build_metrics_image(cpu, mem))
        if tooltip:
            self.set_tooltip(tooltip)

    def reset_image(self):
        self.set_image(None)

    def refresh_menu(self):
        if self.icon is None:
            return
        try:
            self.icon.update_menu()
        except Exception:  # noqa: BLE001
            pass

    def notify(self, message, title=None):
        if self.icon is None:
            return
        try:
            self.icon.notify(message, title or self.tooltip)
        except Exception:  # noqa: BLE001
            pass

    def stop(self):
        if self.icon is None:
            return
        try:
            self.icon.stop()
        except Exception:  # noqa: BLE001
            pass
        self.icon = None


_FONT_CACHE = {}


def _load_font(size):
    if size in _FONT_CACHE:
        return _FONT_CACHE[size]
    font = None
    for name in ("segoeuib.ttf", "arialbd.ttf", "segoeui.ttf"):
        try:
            font = ImageFont.truetype(name, size)
            break
        except Exception:  # noqa: BLE001
            continue
    if font is None:
        font = ImageFont.load_default()
    _FONT_CACHE[size] = font
    return font


def _load_percent_color(cpu):
    if cpu >= 85:
        return (229, 72, 77, 255)
    if cpu >= 60:
        return (245, 166, 35, 255)
    return (76, 141, 255, 255)


def build_metrics_image(cpu, mem, size=64):
    """绘制占用图标：数值为 CPU 百分比，底部细条为内存占用比例。"""
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle(
        (2, 2, size - 3, size - 3), radius=14, fill=_load_percent_color(cpu)
    )

    text = "%d" % int(round(cpu))
    font = _load_font(30 if len(text) < 3 else 24)
    box = draw.textbbox((0, 0), text, font=font)
    width = box[2] - box[0]
    height = box[3] - box[1]
    draw.text(
        ((size - width) / 2 - box[0], 13 - box[1]),
        text,
        font=font,
        fill=(255, 255, 255, 255),
    )

    bar_left, bar_right = 11, size - 11
    bar_top = size - 15
    draw.rounded_rectangle(
        (bar_left, bar_top, bar_right, bar_top + 6), radius=3, fill=(255, 255, 255, 80)
    )
    filled = int((bar_right - bar_left) * max(0.0, min(100.0, mem)) / 100.0)
    if filled > 0:
        draw.rounded_rectangle(
            (bar_left, bar_top, bar_left + filled, bar_top + 6),
            radius=3,
            fill=(255, 255, 255, 235),
        )
    return image
