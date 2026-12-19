# -*- coding: utf-8 -*-
"""玻璃拟态控件：背景层、圆角卡片、侧边导航、图标缓存、右键菜单。

玻璃质感实现要点：
    - GlassScene 绘制窗口背景（深色渐变 + 弥散光斑），并保留一份 PIL 底图；
    - GlassFrame 从底图中裁出自身区域，再叠加"柔和投影 + 圆角高光描边"，
      因此卡片的圆角处会真实透出背景渐变，不使用任何透明窗口资源；
    - 所有绘制结果缓存为 PIL 图像，仅在尺寸变化时重绘，保证交互不卡顿。
"""

import os
import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageDraw, ImageFilter, ImageTk

from modules import icon_extract
from gui import theme
from gui.theme import C


# ---------------------------------------------------------------- 背景层
class GlassScene(tk.Canvas):
    """窗口背景层：负责绘制渐变底图并派发给其上的玻璃卡片。"""

    def __init__(self, master, radius=None, **kwargs):
        kwargs.setdefault("bg", theme.KEY_COLOR)
        kwargs.setdefault("highlightthickness", 0)
        kwargs.setdefault("bd", 0)
        super().__init__(master, **kwargs)
        self._radius = theme.px(theme.RADIUS + 4 if radius is None else radius)
        self._surface = None
        self._photo = None
        self._size = (0, 0)
        self._frames = []
        self._bg_frame = 0
        self._job = None
        self.bind("<Configure>", self._on_configure)

    # ---------------------------------------------------------- 对外接口
    def register(self, frame):
        if frame not in self._frames:
            self._frames.append(frame)

    def crop(self, x, y, width, height):
        """从当前底图中裁出指定区域（尺寸不符时返回 None）。"""
        if self._surface is None:
            return None
        width, height = int(width), int(height)
        if width <= 1 or height <= 1:
            return None
        left = max(0, min(self._surface.width - 1, int(x)))
        top = max(0, min(self._surface.height - 1, int(y)))
        if left + width > self._surface.width or top + height > self._surface.height:
            return None
        return self._surface.crop((left, top, left + width, top + height)).copy()

    # ---------------------------------------------------------- 绘制
    def _on_configure(self, event):
        size = (event.width, event.height)
        if size == self._size:
            return
        self._size = size
        if self._job:
            try:
                self.after_cancel(self._job)
            except tk.TclError:
                pass
        self._job = self.after(90, self.redraw)

    def redraw(self):
        width, height = self._size
        if width <= 1 or height <= 1:
            return
        image = theme.ambient_background((width, height), self._bg_frame)
        if self._radius > 0:
            mask = Image.new("L", (width, height), 0)
            ImageDraw.Draw(mask).rounded_rectangle(
                [0, 0, width - 1, height - 1], radius=self._radius, fill=255
            )
            image.putalpha(mask)
        self._surface = image
        self._photo = ImageTk.PhotoImage(image, master=self)
        self.delete("bg")
        self.create_image(0, 0, image=self._photo, anchor="nw", tags="bg")
        self.tag_lower("bg")
        for frame in list(self._frames):
            try:
                frame.refresh_backdrop()
            except tk.TclError:
                pass
        self._schedule_animation()

    def _schedule_animation(self):
        if self._job:
            try:
                self.after_cancel(self._job)
            except tk.TclError:
                pass
            self._job = None
        if theme.background_frames() <= 1:
            return
        if not self.winfo_ismapped():
            return
        self._job = self.after(theme.background_frame_ms(), self._next_frame)

    def _next_frame(self):
        self._job = None
        self._bg_frame += 1
        self.redraw()


# ---------------------------------------------------------------- 玻璃卡片
class GlassFrame(tk.Frame):
    """圆角玻璃卡片容器；子控件请放入 self.inner。"""

    def __init__(
        self,
        master,
        fill=C.CARD,
        radius=theme.RADIUS,
        edge=theme.EDGE,
        gradient=None,
        border=None,
        highlight=True,
        shadow=True,
        scene=None,
        transparent_key=None,
        alpha=None,
        hairline=None,
        base_color=None,
    ):
        resolved_scene = scene if scene is not None else _find_scene(master)
        # 没有 GlassScene（独立配置窗）：圆角外沿露出的必须是父容器的页面底色，
        # 不能是卡片自己的填充色——否则圆角看不出来，四周只剩一圈同色块。
        base = None
        if resolved_scene is None and transparent_key is None:
            base = base_color or _resolve_bg(master) or fill
        super().__init__(master, bg=base or fill)
        self._scene = resolved_scene
        self._fill = fill
        self._alpha = alpha
        self._radius = theme.px(radius)
        self._edge = theme.px(edge)
        self._gradient = gradient
        self._border = border or _auto_border(fill, gradient)
        self._highlight = highlight
        self._shadow = shadow
        self._hairline = hairline
        self._base_color = base
        self._photo = None
        self._job = None

        # 透明色键：非 None 时圆角四角露出该颜色，由系统透明色键镂空（桌面小组件用）
        self._transparent_key = transparent_key
        if transparent_key is not None:
            canvas_bg = transparent_key
        else:
            canvas_bg = base or fill
        self.canvas = tk.Canvas(self, bg=canvas_bg, highlightthickness=0, bd=0)
        self.canvas.place(x=0, y=0, relwidth=1, relheight=1)
        self.inner = tk.Frame(self, bg=fill)
        self.inner.place(
            x=self._edge,
            y=self._edge,
            relwidth=1,
            width=-2 * self._edge,
            relheight=1,
            height=-2 * self._edge,
        )

        if self._scene is not None:
            self._scene.register(self)
        self.bind("<Configure>", lambda _e: self.refresh_backdrop(80))

    def refresh_backdrop(self, delay=60):
        if self._job:
            try:
                self.after_cancel(self._job)
            except tk.TclError:
                pass
        self._job = self.after(delay, self._render)

    def _render(self):
        if not self.winfo_exists():
            return
        width = self.winfo_width()
        height = self.winfo_height()
        if width <= theme.px(6) or height <= theme.px(6):
            return

        base = None
        if self._scene is not None:
            try:
                left = self.winfo_rootx() - self._scene.winfo_rootx()
                top = self.winfo_rooty() - self._scene.winfo_rooty()
            except tk.TclError:
                left, top = self.winfo_x(), self.winfo_y()
            base = self._scene.crop(left, top, width, height)
        if base is None:
            base = Image.new("RGBA", (width, height), theme.rgb(self._base_color or self._fill))

        if self._shadow:
            shadow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
            ImageDraw.Draw(shadow).rounded_rectangle(
                [theme.px(2), theme.px(3), width - 1 - theme.px(2), height - 1],
                radius=self._radius,
                fill=(0, 0, 0, 30),
            )
            base.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(theme.px(8))))

        alpha = self._alpha if self._alpha is not None else (
            theme.surface_alpha() if self._scene is not None else 255
        )
        body = theme.rounded_image(
            (width, height),
            radius=self._radius,
            fill=self._fill,
            gradient=self._gradient,
            border=None if self._border == self._fill else self._border,
            highlight=self._highlight and alpha >= 200,
            fill_alpha=alpha,
            hairline=self._hairline,
        )
        base.alpha_composite(body)
        self._photo = ImageTk.PhotoImage(base, master=self)
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, image=self._photo, anchor="nw")


def _auto_border(fill, gradient):
    """不描边：卡片只靠明度差和投影分层，避免一圈圈亮线压住背景图。"""
    return fill


def _find_scene(widget):
    parent = widget
    while parent is not None:
        if isinstance(parent, GlassScene):
            return parent
        parent = getattr(parent, "master", None)
    return None


def _resolve_bg(widget):
    """沿控件链往上找最近一个能读出 bg 的容器（ttk 控件没有 bg 选项，跳过）。"""
    node = widget
    while node is not None:
        try:
            value = node.cget("bg")
        except tk.TclError:
            value = ""
        if value:
            return value
        node = getattr(node, "master", None)
    return None


# ---------------------------------------------------------------- 图片缓存
class ImageCache:
    """PIL -> PhotoImage 缓存，避免重复转换导致闪烁与内存膨胀。"""

    def __init__(self, master):
        self.master = master
        self._items = {}

    def photo(self, key, image):
        if image is None:
            return None
        photo = self._items.get(key)
        if photo is None:
            photo = ImageTk.PhotoImage(image, master=self.master)
            self._items[key] = photo
        return photo

    def invalidate(self, prefix=None):
        if prefix is None:
            self._items.clear()
            return
        for key in [k for k in self._items if str(k).startswith(prefix)]:
            self._items.pop(key, None)


class IconStore:
    """程序/文件真实图标缓存，供列表控件使用。"""

    def __init__(self, master, size=16):
        self.master = master
        self.size = theme.px(size)
        self._photos = {}
        blank = Image.new("RGBA", (self.size, self.size), (0, 0, 0, 0))
        self._blank = ImageTk.PhotoImage(blank, master=master)
        self._fallback = None

    # ---------------------------------------------------------- 接口
    def blank(self):
        return self._blank

    def fallback(self):
        """通用程序图标（取系统 shell 的 exe 关联图标）。"""
        if self._fallback is None:
            image = icon_extract.extract_shell_icon("program.exe", self.size)
            if image is not None:
                self._fallback = ImageTk.PhotoImage(image, master=self.master)
        return self._fallback or self._blank

    def from_pil(self, key, image):
        """把后台线程中提取好的 PIL 图标登记为 PhotoImage。

        image 为 None 表示「这次还没取到图标」，只返回占位图、不写缓存——
        后续阶段补到图标时同一个 key 仍能登记进去。
        """
        if image is not None and key not in self._photos:
            self._photos[key] = ImageTk.PhotoImage(image, master=self.master)
        return self._photos.get(key) or self.fallback()

    def for_exe(self, path):
        if not path:
            return self.fallback()
        key = ("exe", os.path.normcase(path))
        if key not in self._photos:
            image = icon_extract.extract_exe_icon(path, self.size)
            if image is None:
                image = icon_extract.extract_shell_icon(path, self.size)
            self._photos[key] = ImageTk.PhotoImage(image, master=self.master) if image else None
        return self._photos[key] or self.fallback()

    def for_command(self, command):
        exe = icon_extract.parse_command_exe(command or "")
        if not exe:
            return self.fallback()
        return self.for_exe(exe)

    def for_app(self, app):
        key = ("app", os.path.normcase(app.get("name") or ""), app.get("display_icon") or "")
        if key not in self._photos:
            image = icon_extract.get_icon_for_app(app, self.size)
            self._photos[key] = ImageTk.PhotoImage(image, master=self.master) if image else None
        return self._photos[key] or self.fallback()

    def for_path(self, path):
        if not path:
            return self.fallback()
        if os.path.splitext(path)[1].lower() == ".exe":
            return self.for_exe(path)
        key = ("path", os.path.normcase(path))
        if key not in self._photos:
            image = icon_extract.get_icon_for_path(path, self.size)
            self._photos[key] = ImageTk.PhotoImage(image, master=self.master) if image else None
        return self._photos[key] or self.fallback()


# ---------------------------------------------------------------- 侧边导航
class NavButton(tk.Canvas):
    """圆角图标卡片式导航项（普通 / 悬停 / 选中 三态）。"""

    def __init__(self, master, text, icon, command=None, height=46, parent_fill=C.NAV, icon_size=18):
        super().__init__(
            master,
            height=theme.px(height),
            highlightthickness=0,
            bd=0,
            bg=parent_fill,
            cursor="hand2",
        )
        self._text = text
        self._icon = icon
        self._icon_size = theme.px(icon_size)
        self._command = command
        self._parent_fill = parent_fill
        self._state = "normal"
        self._active = False
        self._photo = None
        self._icon_photo = None
        self.bind("<Configure>", lambda _e: self._render())
        self.bind("<Enter>", lambda _e: self._set_state("hover"))
        self.bind("<Leave>", lambda _e: self._set_state("normal"))
        self.bind("<Button-1>", self._on_click)

    # ---------------------------------------------------------- 状态
    def set_active(self, active: bool):
        self._active = bool(active)
        self._render()

    def _set_state(self, state):
        if self._state != state:
            self._state = state
            self._render()

    def _on_click(self, _event):
        if callable(self._command):
            self._command()

    # ---------------------------------------------------------- 绘制
    def _render(self):
        width = self.winfo_width()
        height = self.winfo_height()
        if width <= theme.px(10) or height <= theme.px(6):
            return

        active = self._active
        hover = self._state == "hover"
        if active:
            fill = None
            gradient = (C.ACCENT, C.ACCENT_DARK)
            border = None
            text_color = "#ffffff"
        else:
            # 未选中的导航项不再描边，只用明度差和页面分开
            fill = C.NAV_ITEM_HOVER if hover else C.NAV_ITEM
            gradient = None
            border = fill
            text_color = C.TEXT if hover else C.TEXT_DIM

        # 行底与导航面板同色：未选中的导航项不再有独立底板，只有名字和图标
        base = Image.new("RGBA", (width, height), theme.rgb(self._parent_fill))

        body = theme.rounded_image(
            (width, height),
            radius=theme.px(11),
            fill=fill or C.NAV_ITEM,
            gradient=gradient,
            border=border,
            highlight=False,
            fill_alpha=205 if active else (58 if hover else 0),
        )
        base.alpha_composite(body)
        self._photo = ImageTk.PhotoImage(base, master=self)
        self.delete("all")
        self.create_image(0, 0, image=self._photo, anchor="nw")

        if self._icon is not None:
            icon = theme.tint(self._icon, text_color)
            icon = icon.resize((self._icon_size, self._icon_size), Image.LANCZOS)
            self._icon_photo = ImageTk.PhotoImage(icon, master=self)
            self.create_image(theme.px(13), height // 2, image=self._icon_photo, anchor="w")
        self.create_text(
            theme.px(13 + self._icon_size + theme.px(10)) if self._icon is not None else theme.px(16),
            height // 2,
            text=self._text,
            anchor="w",
            fill=text_color,
            font=theme.font(10, active),
        )


# ---------------------------------------------------------------- 圆角按钮
class RoundedButton(tk.Label):
    """圆角按钮（Label + PIL 圆角背景图，普通/悬停/强调/禁用 多态）。

    替代方角 tk.Button：只有可点的东西才是圆的；悬停与按下即时反馈。
    """

    def __init__(self, master, text, command=None, accent=False,
                 radius=9, padding=(14, 7), disabled=False, **kwargs):
        self._text = text
        self._command = command
        self._accent = accent
        self._radius = theme.px(radius)
        self._pad_x, self._pad_y = theme.px(padding[0]), theme.px(padding[1])
        self._state = "normal"
        self._photo = None
        import tkinter.font as tkfont
        self._tk_font = tkfont.Font(font=theme.font(9, accent))
        if "bg" not in kwargs:
            try:
                kwargs["bg"] = master.cget("bg")
            except tk.TclError:
                pass
        super().__init__(
            master,
            text=text,
            cursor="hand2",
            bd=0,
            font=self._tk_font,
            **kwargs,
        )
        if disabled:
            self.disable()
        self.bind("<Enter>", lambda _e: self._set_state("hover"))
        self.bind("<Leave>", lambda _e: self._set_state("normal"))
        self.bind("<Button-1>", self._on_click)
        self.bind("<ButtonRelease-1>", lambda _e: self._set_state("hover"))
        self._render()

    # ---------------------------------------------------------- 状态
    def disable(self):
        self._state = "disabled"
        self.configure(cursor="arrow")
        self._render()

    def enable(self):
        self._state = "normal"
        self.configure(cursor="hand2")
        self._render()

    def set_text(self, text):
        """换文案（比如标题栏在发现新版本后把「检查更新」改成「有新版本」）。"""
        if text == self._text:
            return
        self._text = str(text)
        self.configure(text=self._text)
        self._render()

    def set_accent(self, accent: bool):
        self._accent = bool(accent)
        self._render()

    def _set_state(self, state):
        if self._state == "disabled":
            return
        if self._state != state:
            self._state = state
            self._render()

    def _on_click(self, _event):
        if self._state == "disabled":
            return
        self._state = "pressed"
        self._render()
        if callable(self._command):
            self._command()

    # ---------------------------------------------------------- 绘制
    def _render(self):
        font = self._tk_font
        width = font.measure(self._text) + 2 * self._pad_x + 2
        height = self._pad_y * 2 + theme.px(20)
        gradient = None

        # 边框与填充同色：按钮只靠明度区分，不再外面套一圈线，也不加顶部高光带；
        # 强调态对齐主程序 .btn.primary——纯 accent 底 + 深色字，悬停提亮。
        if self._state == "disabled":
            fill, border, fg = C.CARD_DEEP, C.CARD_DEEP, C.TEXT_MUTED
        elif self._accent:
            if self._state == "hover":
                fill = C.ACCENT_LIGHT
            elif self._state == "pressed":
                fill = C.ACCENT_DARK
            else:
                fill = C.ACCENT
            border, fg = fill, "#06120d"
        elif self._state == "hover":
            fill, border, fg = C.BUTTON_HOVER, C.BUTTON_HOVER, C.TEXT
        elif self._state == "pressed":
            fill, border, fg = C.ACCENT_DARK, C.ACCENT_DARK, "#ffffff"
        else:
            fill, border, fg = C.BUTTON, C.BUTTON, C.TEXT

        image = theme.rounded_image(
            (width, height),
            radius=self._radius,
            fill=fill,
            gradient=gradient,
            border=border,
            highlight=False,
        )
        self._photo = ImageTk.PhotoImage(image, master=self)
        self.configure(image=self._photo, fg=fg, compound="center")


# ---------------------------------------------------------------- 右键菜单
def build_menu(widget, items):
    menu = tk.Menu(
        widget,
        tearoff=0,
        bg=C.CARD_ALT,
        fg=C.TEXT,
        activebackground=C.ACCENT_DARK,
        activeforeground="#ffffff",
        disabledforeground=C.TEXT_MUTED,
        bd=0,
        relief="flat",
        font=theme.font(9),
    )
    for item in items:
        if item is None:
            menu.add_separator()
            continue
        label, command = item
        if command is None:
            menu.add_command(label=label, state="disabled")
        else:
            menu.add_command(label=label, command=command)
    return menu


def attach_tree_menu(tree, provider):
    """给 Treeview 绑定右键菜单；provider 返回菜单项列表。"""

    def show(event):
        row = tree.identify_row(event.y)
        if row:
            if row not in tree.selection():
                tree.selection_set(row)
            tree.focus(row)
        elif not tree.selection():
            return
        items = provider()
        if not items:
            return
        menu = build_menu(tree, items)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    tree.bind("<Button-3>", show, add="+")
    return show


def attach_listbox_menu(listbox, provider):
    """给 Listbox 绑定右键菜单。"""

    def show(event):
        index = listbox.nearest(event.y)
        if index is not None and index >= 0:
            if index not in listbox.curselection():
                listbox.selection_clear(0, "end")
                listbox.selection_set(index)
        if not listbox.curselection():
            return
        items = provider()
        if not items:
            return
        menu = build_menu(listbox, items)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    listbox.bind("<Button-3>", show, add="+")
    return show


def copy_text(widget, text: str) -> bool:
    """把文本写入剪贴板。"""
    try:
        widget.clipboard_clear()
        widget.clipboard_append(text)
        return True
    except tk.TclError:
        return False
