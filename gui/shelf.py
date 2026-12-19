# -*- coding: utf-8 -*-
"""项目便签小组件（v4）：复刻 desk-shelf 卡片式结构 + 现代 UI 优化。

v4 相对 v3 的优化：
- 窗口圆角（transparentcolor 四角透出桌面，GlassFrame 自绘圆角玻璃卡）
- 可自定义拖动大小（右下角手柄 + 右边/底边热区拖拽，最小 340x180）
- 鼠标悬浮交互：卡片/按钮 hover 即时高亮
- 单击选中卡片（互斥高亮），双击打开项目目录
- 全局柔和配色（theme.C 柔化版自动生效）
"""

import os
import threading
import time
import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageDraw

from gui import theme
from gui.theme import C, KEY_COLOR
from gui.widgets import GlassFrame
from modules import common, project_scanner

SNAP = 24            # 磁吸阈值（像素）
CARD_H = 78          # 项目卡片高度
RING = 46            # 圆环尺寸
RESIZE_EDGE = 8      # 边缘拖拽热区宽度
RESIZE_CORNER = 16   # 右下角拖拽热区
DEF_W = 280          # 便签默认宽度
DEF_H = 520          # 便签默认展开高度
MIN_W = 260          # 便签最小宽度
MIN_H = 52           # 便签最小高度（= 标题栏收起高度）
GUIDE_COLOR = "#8a92a2"   # 对齐提示条颜色（灰色）
GUIDE_ALPHA = 0.45        # 对齐提示条透明度
GUIDE_THICK = 3           # 对齐提示条厚度（px）


def _completion_color(score):
    if score < 40:
        return C.WARN
    if score < 75:
        return C.ACCENT
    return C.OK


# flags 标签配色（深色主题下用亮色文字）
_CHIP_COLORS = {
    "README": C.OK,
    ".git": C.ACCENT,
    "构建": C.WARN,
    "测试": "#8fb6ff",
    "CI": C.TEXT_DIM,
    "资源": "#c2a6ff",
    "许可证": C.TEXT_MUTED,
}
_CHIP_BG = "#27314a"


def _rel_time(timestamp):
    seconds = max(0, int(time.time()) - timestamp)
    minutes = seconds // 60
    if minutes < 1:
        return "刚刚"
    if minutes < 60:
        return "%d 分钟前" % minutes
    hours = minutes // 60
    if hours < 24:
        return "%d 小时前" % hours
    days = hours // 24
    if days < 30:
        return "%d 天前" % days
    return "%d 个月前" % (days // 30)


class ToolTip:
    """轻量悬浮提示：鼠标悬停显示完整文本，移开/点击即消失。"""

    def __init__(self, widget, text):
        self.widget = widget
        self.text = text
        self.tip = None
        widget.bind("<Enter>", self._enter)
        widget.bind("<Leave>", self._leave)
        widget.bind("<ButtonPress-1>", self._leave)

    def _enter(self, event=None):
        if self.tip is not None:
            return
        # 跟随鼠标位置（event.x_root / y_root 为屏幕坐标），右缘贴近屏幕时左移
        x = (event.x_root if event is not None else self.widget.winfo_rootx()) + 14
        y = (event.y_root if event is not None else self.widget.winfo_rooty()) + 18
        self.tip = tk.Toplevel(self.widget)
        self.tip.wm_overrideredirect(True)
        label = tk.Label(
            self.tip, text=self.text, justify="left",
            bg="#2a2a3d", fg="#e6e6e6",
            font=theme.font(8), padx=8, pady=4,
        )
        label.pack()
        self.tip.update_idletasks()
        screen_w = self.tip.winfo_screenwidth()
        width = self.tip.winfo_reqwidth()
        height = self.tip.winfo_reqheight()
        if x + width > screen_w:
            x = screen_w - width - 8
        self.tip.wm_geometry("+%d+%d" % (x, y))
        self.tip.attributes("-topmost", True)

    def _leave(self, _event=None):
        if self.tip is not None:
            self.tip.destroy()
            self.tip = None


class ShelfWindow(tk.Toplevel):
    """单个扫描目录的便签窗口（圆角玻璃卡 + 可缩放 + hover + 选中/双击）。"""

    HEADER_H = 52      # 标题栏固定高度（收起后窗口 = 52）
    PATHBAR_H = 46

    def __init__(self, manager, group):
        super().__init__(manager.root)
        self.manager = manager
        self.group = group
        self._projects = group.get("projects", [])
        self._drag = None
        self._moved = False
        self._resize_zone = None
        self._resize = None
        self._pinned = False
        self._collapsed = False
        self._expanded_height = 0
        self._selected = None  # 当前选中的卡片 Frame
        self._guides = []      # 对齐提示条（半透明灰条 Toplevel 列表）

        root = group.get("root", "?")
        # 便签名 = 目录名（名称跟随目录，无需单独重命名）
        base = os.path.basename(os.path.normpath(root)) if root else ""
        self._title_full = base if base else (root if root else "项目便签")
        self._title = self._title_full
        if len(self._title) > 12:
            self._title = self._title[:11] + "…"
        # 默认展开规格 280x520（项目多时滚动查看），默认贴屏幕右上角
        height = DEF_H
        margin = 12
        init_x = max(0, self.winfo_screenwidth() - manager.last_width - margin)

        self.overrideredirect(True)
        # 默认不置顶（避免遮挡其他窗口），可点 📌 固定
        self.attributes("-topmost", False)
        # 圆角：窗口四角填 KEY_COLOR，由系统透明色键镂空，露出桌面
        self.configure(bg=KEY_COLOR)
        try:
            self.attributes("-transparentcolor", KEY_COLOR)
        except tk.TclError:
            pass
        self.geometry("%dx%d+%d+%d" % (manager.last_width, height, init_x, margin))
        self._expanded_height = height

        # 圆角玻璃容器：内容全部放进 inner；transparent_key 让圆角四角镂空透明，
        # 背景不再是矩形（deskbox 桌面小组件同款效果）
        self.glass = GlassFrame(
            self, fill=C.BG, radius=16, border=C.BORDER,
            highlight=True, shadow=False, transparent_key=KEY_COLOR,
        )
        self.glass.pack(fill="both", expand=True)
        self._build(self.glass.inner, root)
        self._bind_events()

    # ------------------------------------------------------------ 界面
    def _build(self, parent, root):
        # 标题栏
        header = tk.Frame(parent, bg=C.CARD, height=self.HEADER_H, cursor="fleur")
        header.pack(fill="x")
        header.pack_propagate(False)

        title_label = tk.Label(
            header, text=self._title, bg=C.CARD, fg=C.TEXT,
            font=theme.font(10, True), cursor="fleur",
        )
        title_label.pack(side="left", padx=(12, 6), pady=13)
        # 标题被截断时，悬停显示完整目录名
        if self._title_full != self._title:
            ToolTip(title_label, self._title_full)

        self._btn_close = self._header_button(header, "×", 13, self.hide_to_tray)
        self._btn_close.pack(side="right", padx=(0, 10), pady=13)

        self._btn_collapse = self._header_button(header, "–", 13, self.toggle_collapse)
        self._btn_collapse.pack(side="right", padx=6, pady=13)

        self._btn_refresh = self._header_button(header, "↻", 12, lambda: self.manager.refresh_root(self))
        self._btn_refresh.pack(side="right", padx=6, pady=13)

        self._pin_label = self._header_button(header, "📌", 11, self.toggle_pin)
        self._pin_label.pack(side="right", padx=6, pady=13)

        self._btn_reset = self._header_button(header, "⌂", 12, self.reset_position)
        self._btn_reset.pack(side="right", padx=6, pady=13)
        ToolTip(self._btn_reset, "恢复默认位置（右上角）")

        # 路径栏
        pathbar = tk.Frame(parent, bg=C.CARD, height=self.PATHBAR_H)
        pathbar.pack(fill="x", padx=10, pady=(8, 0))
        pathbar.pack_propagate(False)

        self._path_label = tk.Label(
            pathbar, text=root, bg=C.CARD, fg=C.ACCENT,
            font=theme.font(8), anchor="w", cursor="hand2",
        )
        self._path_label.pack(fill="x", padx=(8, 4), pady=(6, 0))
        self._path_label.bind("<Button-1>", lambda _e: self._open_root())
        self._path_label.bind("<Enter>", lambda _e: self._path_label.configure(fg=C.ACCENT_LIGHT))
        self._path_label.bind("<Leave>", lambda _e: self._path_label.configure(fg=C.ACCENT))

        meta = tk.Frame(pathbar, bg=C.CARD)
        meta.pack(fill="x", padx=8, pady=(0, 4))
        self._meta_label = tk.Label(
            meta, text="%d 个项目 · 扫描于 %s" % (len(self._projects), _rel_time(self.group.get("scannedAt", 0))),
            bg=C.CARD, fg=C.TEXT_DIM, font=theme.font(8), anchor="w",
        )
        self._meta_label.pack(side="left")

        # 卡片流（可滚动）
        body = tk.Frame(parent, bg=C.BG)
        body.pack(fill="both", expand=True, padx=10, pady=(8, 0))

        self._canvas = tk.Canvas(body, bg=C.BG, highlightthickness=0, bd=0)
        scroll = ttk.Scrollbar(body, orient="vertical", command=self._canvas.yview)
        self._canvas.configure(yscrollcommand=scroll.set)
        self._canvas.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

        self._cards_frame = tk.Frame(self._canvas, bg=C.BG)
        self._canvas_window = self._canvas.create_window((0, 0), window=self._cards_frame, anchor="nw")
        self._cards_frame.bind("<Configure>", self._on_frame_config)
        self._canvas.bind("<Configure>", self._on_canvas_config)

        self._build_cards()

    def _header_button(self, parent, text, size, command):
        label = tk.Label(parent, text=text, bg=C.CARD, fg=C.TEXT_MUTED,
                         font=theme.font(size, True), cursor="hand2")
        label.bind("<Button-1>", lambda _e: command())
        label.bind("<Enter>", lambda _e: label.configure(fg=C.ACCENT))
        label.bind("<Leave>", lambda _e: label.configure(fg=C.ACCENT if label is self._pin_label and self._pinned else C.TEXT_MUTED))
        return label

    def _build_cards(self):
        for child in self._cards_frame.winfo_children():
            child.destroy()
        self._selected = None
        # 显示全部项目（不再截断到 MAX_LIST_ROWS），超长时靠滚动查看
        for project in self._projects:
            card = self._build_card(project)
            card.pack(fill="x", pady=(0, 6))
        if not self._projects:
            tk.Label(self._cards_frame, text="该目录下没有项目文件夹", bg=C.BG,
                     fg=C.TEXT_DIM, font=theme.font(9)).pack(pady=20)

    def _build_card(self, project):
        card = tk.Frame(self._cards_frame, bg=C.CARD, highlightthickness=1,
                        highlightbackground=C.BORDER, cursor="hand2")
        score = project.get("heuristicCompletion", 0)
        color = _completion_color(score)

        ring = tk.Canvas(card, width=RING, height=RING, bg=C.CARD, highlightthickness=0)
        ring.pack(side="left", padx=(12, 8), pady=10)
        r = RING // 2 - 4
        ring.create_oval(RING // 2 - r, RING // 2 - r, RING // 2 + r, RING // 2 + r,
                         outline=C.BORDER, width=4)
        if score > 0:
            ring.create_arc(RING // 2 - r, RING // 2 - r, RING // 2 + r, RING // 2 + r,
                            start=90, extent=-(360 * min(100, score) / 100.0),
                            style="arc", outline=color, width=4)
        ring.create_text(RING // 2, RING // 2, text=str(score), fill=color,
                         font=theme.font(10, True))

        main = tk.Frame(card, bg=C.CARD)
        main.pack(side="left", fill="both", expand=True, padx=(0, 10), pady=8)

        tk.Label(main, text=project.get("name", "?"), bg=C.CARD, fg=C.TEXT,
                 font=theme.font(10, True), anchor="w").pack(fill="x")

        intro = project.get("heuristicIntro", "") or ""
        tk.Label(main, text=intro, bg=C.CARD, fg=C.TEXT_DIM,
                 font=theme.font(8), anchor="w", justify="left").pack(fill="x")

        meta_row = tk.Frame(main, bg=C.CARD)
        meta_row.pack(fill="x", pady=(2, 2))
        last = project.get("lastModified", 0)
        meta_text = "%d 文件 · %s · %s" % (
            project.get("fileCount", 0),
            common.format_bytes(project.get("totalBytes", 0)),
            _rel_time(last) if last else "未知",
        )
        tk.Label(meta_row, text=meta_text, bg=C.CARD, fg=C.TEXT_MUTED,
                 font=theme.font(7), anchor="w").pack(side="left")

        chips_row = tk.Frame(main, bg=C.CARD)
        chips_row.pack(fill="x")
        flags = project.get("flags", {})
        names = []
        if flags.get("readme"):
            names.append("README")
        if flags.get("git"):
            names.append(".git")
        if flags.get("pkg"):
            names.append("构建")
        if flags.get("tests"):
            names.append("测试")
        if flags.get("ci"):
            names.append("CI")
        if flags.get("assets"):
            names.append("资源")
        if flags.get("license"):
            names.append("许可证")
        chip_widgets = []
        for name in names[:6]:
            chip = tk.Label(chips_row, text=name, bg=_CHIP_BG, fg=_CHIP_COLORS.get(name, C.TEXT_DIM),
                            font=theme.font(7), padx=5, pady=1)
            chip.pack(side="left", padx=(0, 4))
            chip_widgets.append(chip)

        # 整卡点击 → 单击选中 / 双击打开目录；全部子控件统一绑定，
        # 避免鼠标划过卡片内部（标题/简介/标签）时 Enter/Leave 反复触发导致高亮闪烁
        path = project.get("path")
        card._shelf_widgets = (ring, main, chips_row)
        card._shelf_path = path
        interactive = [card, ring, main, chips_row, *chip_widgets]
        for child in main.winfo_children():
            interactive.append(child)
        for widget in interactive:
            widget.bind("<Button-1>", lambda _e, c=card: self._select_card(c))
            widget.bind("<Double-Button-1>", lambda _e, p=path: self._open_project(p))
            widget.bind("<Enter>", lambda _e, c=card: self._set_card_hover(c, True))
            widget.bind("<Leave>", lambda _e, c=card: self._set_card_hover(c, False))
            widget.bind("<ButtonPress-1>", lambda _e, c=card: self._set_card_pressed(c, True))
            widget.bind("<ButtonRelease-1>", lambda _e, c=card: self._set_card_pressed(c, False))
        return card

    # ------------------------------------------------------------ 卡片状态
    def _select_card(self, card):
        if self._selected is not None and self._selected is not card:
            self._apply_card_style(self._selected, hover=False)
        self._selected = card
        self._apply_card_style(card, hover=True)
        self.lift()

    def _set_card_hover(self, card, hover):
        if self._selected is card:
            return  # 选中态优先，hover 不覆盖
        self._apply_card_style(card, hover)

    def _apply_card_style(self, card, hover):
        selected = card is self._selected
        if selected:
            bg, border = C.CARD_ALT, C.ACCENT
        elif hover:
            bg, border = C.CARD_ALT, C.ACCENT_SOFT
        else:
            bg, border = C.CARD, C.BORDER
        self._style_card(card, bg, border)

    def _style_card(self, card, bg, border):
        if card is None or not card.winfo_exists():
            return
        ring, main, chips_row = card._shelf_widgets
        card.configure(bg=bg, highlightbackground=border)
        ring.configure(bg=bg)
        main.configure(bg=bg)
        chips_row.configure(bg=bg)
        for child in main.winfo_children():
            if isinstance(child, (tk.Label, tk.Frame)):
                child.configure(bg=bg)

    def _set_card_pressed(self, card, pressed):
        """按下即时反馈：按下高亮边框，松开恢复（选中态优先）。"""
        if card is None or not card.winfo_exists():
            return
        if pressed:
            if card is self._selected:
                return
            self._style_card(card, C.CARD_ALT, C.ACCENT)
        else:
            self._apply_card_style(card, hover=(card is not self._selected))

    # ------------------------------------------------------------ 滚动
    def _on_frame_config(self, _e):
        self._canvas.configure(scrollregion=self._canvas.bbox("all"))

    def _on_canvas_config(self, e):
        self._canvas.itemconfigure(self._canvas_window, width=e.width)

    def _bind_wheel(self):
        """滚轮滚动卡片流：canvas 与卡片区所有子控件统一响应（鼠标在任意位置都能滚）。"""

        def on_wheel(event):
            self._canvas.yview_scroll(int(-event.delta / 120), "units")
            return "break"

        def bind_recursive(widget):
            widget.bind("<MouseWheel>", on_wheel)
            for child in widget.winfo_children():
                bind_recursive(child)

        self._canvas.bind("<MouseWheel>", on_wheel)
        bind_recursive(self._cards_frame)

    # ------------------------------------------------------------ 拖拽 / 缩放
    def _bind_events(self):
        header = self.glass.inner.winfo_children()[0]
        header.bind("<Button-1>", self._on_drag_start)
        header.bind("<B1-Motion>", self._on_drag_move)
        header.bind("<ButtonRelease-1>", self._on_drag_end)
        header.bind("<ButtonRelease-1>", self._on_header_release, add="+")
        # 标题栏内的子控件（标题文字等）会拦截鼠标事件，需逐个补绑拖拽；
        # 右上角功能按钮（×/–/↻/📌）保留自己的点击命令，不绑。
        buttons = (self._btn_close, self._btn_collapse, self._btn_refresh, self._pin_label)
        for child in header.winfo_children():
            if child in buttons:
                continue
            child.bind("<Button-1>", self._on_drag_start)
            child.bind("<B1-Motion>", self._on_drag_move)
            child.bind("<ButtonRelease-1>", self._on_drag_end)
        # 卡片流滚轮滚动
        self._bind_wheel()
        # 窗口级：右下角/右边/底边 拖拽缩放
        self.bind("<Motion>", self._on_motion)
        self.bind("<B1-Motion>", self._on_resize_move)
        self.bind("<ButtonRelease-1>", self._on_resize_end, add="+")

    def _on_motion(self, event):
        """检测边缘热区，切换光标。"""
        if self._drag is not None:
            return
        width = self.winfo_width()
        height = self.winfo_height()
        x, y = event.x, event.y
        zone = None
        if x >= width - RESIZE_CORNER and y >= height - RESIZE_CORNER:
            zone = "se"
        elif x >= width - RESIZE_EDGE:
            zone = "e"
        elif y >= height - RESIZE_EDGE:
            zone = "s"
        self._resize_zone = zone
        if zone == "se":
            self.configure(cursor="size_nw_se")
        elif zone == "e":
            self.configure(cursor="sb_h_double_arrow")
        elif zone == "s":
            self.configure(cursor="sb_v_double_arrow")
        elif zone is None and self._resize is None:
            self.configure(cursor="arrow")

    def _on_resize_move(self, event):
        if self._resize_zone is None:
            return
        if self._resize is None:
            self._resize = (
                self._resize_zone,
                event.x_root, event.y_root,
                self.winfo_width(), self.winfo_height(),
                self.winfo_x(), self.winfo_y(),
            )
        zone, sx, sy, start_w, start_h, win_x, win_y = self._resize
        dx = event.x_root - sx
        dy = event.y_root - sy
        if zone in ("e", "se"):
            new_w = max(MIN_W, start_w + dx)
        else:
            new_w = start_w
        if zone in ("s", "se"):
            new_h = max(MIN_H, start_h + dy)
        else:
            new_h = start_h
        self.geometry("%dx%d+%d+%d" % (new_w, new_h, win_x, win_y))
        if self._collapsed:
            self._expanded_height = new_h

    def _on_resize_end(self, _event):
        self._resize = None

    def _on_header_release(self, event):
        if event.widget is not self.glass.inner.winfo_children()[0]:
            return
        if getattr(self, "_moved", False):
            return
        self.toggle_collapse()

    def _on_drag_start(self, event):
        self._drag = (event.x_root, event.y_root, self.winfo_x(), self.winfo_y())
        self._moved = False
        self.attributes("-topmost", True)
        self.lift()

    def _on_drag_move(self, event):
        if self._drag is None:
            return
        start_x, start_y, win_x, win_y = self._drag
        if abs(event.x_root - start_x) > 6 or abs(event.y_root - start_y) > 6:
            self._moved = True
        x = win_x + (event.x_root - start_x)
        y = win_y + (event.y_root - start_y)
        x, y, guides = self.manager.snap(
            self, x, y, self.winfo_width(), self.winfo_height()
        )
        self.geometry("+%d+%d" % (x, y))
        self._show_guides(guides)

    def _on_drag_end(self, _event):
        self._drag = None
        self._hide_guides()
        # 拖拽时临时置顶，松手后恢复固定状态（默认不置顶）
        self.attributes("-topmost", self._pinned)

    # ------------------------------------------------------------ 对齐提示条
    def _show_guides(self, rects):
        """显示半透明灰色条（即将对齐的位置）；rects 为空时全部隐藏。"""
        while len(self._guides) < len(rects):
            g = tk.Toplevel(self)
            g.overrideredirect(True)
            g.configure(bg=GUIDE_COLOR)
            g.attributes("-topmost", True)
            try:
                g.attributes("-alpha", GUIDE_ALPHA)
            except tk.TclError:
                pass
            self._guides.append(g)
        for g in self._guides[len(rects):]:
            try:
                g.destroy()
            except tk.TclError:
                pass
        del self._guides[len(rects):]
        for g, rect in zip(self._guides, rects):
            gx, gy, gw, gh = rect
            g.geometry("%dx%d+%d+%d" % (max(1, int(gw)), max(1, int(gh)),
                                        int(gx), int(gy)))
            g.lift()

    def _hide_guides(self):
        for g in self._guides:
            try:
                g.destroy()
            except tk.TclError:
                pass
        self._guides = []

    def _height(self):
        return int(self.geometry().split("x")[1].split("+")[0])

    # ------------------------------------------------------------ 功能按钮
    def toggle_pin(self):
        self._pinned = not self._pinned
        self.attributes("-topmost", self._pinned)
        self._pin_label.configure(fg=C.ACCENT if self._pinned else C.TEXT_MUTED)

    def toggle_collapse(self):
        if self._collapsed:
            self.geometry("%dx%d+%d+%d" % (self.manager.last_width, self._expanded_height, self.winfo_x(), self.winfo_y()))
            self._collapsed = False
        else:
            self._expanded_height = self._height()
            self.geometry("%dx%d+%d+%d" % (self.manager.last_width, self.HEADER_H, self.winfo_x(), self.winfo_y()))
            self._collapsed = True

    def hide_to_tray(self):
        self.withdraw()

    def show_again(self):
        self.deiconify()
        self.attributes("-topmost", self._pinned)
        self.lift()

    def _open_root(self):
        root = self.group.get("root")
        if root and os.path.isdir(root):
            try:
                common.open_in_explorer(root)
            except Exception:  # noqa: BLE001
                pass

    def _open_project(self, path):
        if path and os.path.isdir(path):
            try:
                common.open_in_explorer(path)
            except Exception:  # noqa: BLE001
                pass

    def dock_to_corner(self, offset_x=0, offset_y=0):
        """把本窗口贴到屏幕右下角（可选向左/上偏移，用于多窗口错开）。"""
        try:
            width = self.manager.last_width
            height = self._expanded_height or self.winfo_height()
            screen_w = self.winfo_screenwidth()
            screen_h = self.winfo_screenheight()
            margin = 12
            x = screen_w - width - margin - offset_x
            y = screen_h - height - margin - offset_y
            self.geometry("+%d+%d" % (max(0, x), max(0, y)))
        except Exception:  # noqa: BLE001
            pass

    def reset_position(self):
        """把窗口移回默认位置：屏幕右上角，留边距。"""
        try:
            width = self.manager.last_width
            height = self._expanded_height or self.winfo_height()
            screen_w = self.winfo_screenwidth()
            margin = 12
            x = screen_w - width - margin
            y = margin
            self.geometry("%dx%d+%d+%d" % (width, height, max(0, x), max(0, y)))
        except Exception:  # noqa: BLE001
            pass


class ShelfTray:
    """项目便签的独立托盘图标：显示/隐藏全部、刷新、退出。"""

    def __init__(self, manager):
        self.manager = manager
        self.icon = None
        self.available = False
        try:
            import pystray
            from pystray import Menu, MenuItem
            self._pystray = pystray
            self._MenuItem = MenuItem
            self._Menu = Menu
            self.available = True
        except Exception:  # noqa: BLE001
            self.available = False

    def _build_image(self):
        image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle((2, 2, 62, 62), radius=14, fill=(24, 34, 56, 255))
        draw.rounded_rectangle((10, 10, 54, 54), radius=8, fill=(40, 52, 82, 255))
        draw.ellipse((20, 20, 44, 44), outline=(95, 140, 230, 255), width=5)
        draw.text((28, 25), "P", fill=(255, 255, 255, 255))
        return image

    def start(self):
        if not self.available:
            return False
        try:
            menu = self._Menu(
                self._MenuItem("显示 / 隐藏全部便签", self._dispatch("toggle")),
                self._MenuItem("立即刷新", self._dispatch("refresh")),
                self._MenuItem("导出项目清单 JSON", self._dispatch("export")),
                self._Menu.SEPARATOR,
                self._MenuItem("退出项目便签", self._dispatch("exit")),
            )
            self.icon = self._pystray.Icon("WildCodeToolboxShelf", self._build_image(), "项目便签", menu)
            self.icon.run_detached()
            return True
        except Exception:  # noqa: BLE001
            self.icon = None
            return False

    def _dispatch(self, name):
        def handler(_icon=None, _item=None):
            try:
                self.manager.root.after(0, getattr(self.manager, name))
            except Exception:  # noqa: BLE001
                pass
        return handler

    def stop(self):
        if self.icon is not None:
            try:
                self.icon.stop()
            except Exception:  # noqa: BLE001
                pass
            self.icon = None


class ShelfManager:
    """项目便签管理器：每个扫描目录一个窗口 + 独立托盘。"""

    def __init__(self, root):
        self.root = root
        self.windows = []
        self.tray = ShelfTray(self)
        self._enabled = False
        self._roots = []
        self._interval_ms = 60 * 60 * 1000
        self._job = None
        self._scanning = False
        self._last_result = None
        self._visible = True
        self.last_width = DEF_W  # 新窗口默认宽度 280，resize 后记住
        self._ai_cfg = {}          # AI 汇总配置（aiEnabled / aiEndpoint / aiModel / aiKey / aiJsonMode）
        self._auto_export_path = ""  # 自动导出 JSON 路径（空 = 不自动导出）
        self._dock_corner = False    # 启动时把便签窗口贴到屏幕右下角
        self._known = {}          # 上次扫描结果 root -> 项目名集合，用于变化提醒
        self._on_notify = None    # 变化/导出提醒回调（签名 on_notify(title, message)）

    # ------------------------------------------------------------ 配置
    def apply(self, section):
        try:
            enabled = bool(section.get("enabled", False))
        except (TypeError, ValueError):
            enabled = False
        try:
            roots = [str(r).strip() for r in section.get("roots", []) if str(r).strip()]
        except (TypeError, ValueError):
            roots = []
        try:
            interval_minutes = max(1, int(section.get("intervalMinutes", 60)))
        except (TypeError, ValueError):
            interval_minutes = 60
        self._enabled = enabled
        self._roots = roots
        self._interval_ms = max(60 * 1000, interval_minutes * 60 * 1000)

        # AI 汇总配置
        self._ai_cfg = {
            "aiEnabled": bool(section.get("aiEnabled", False)),
            "aiEndpoint": str(section.get("aiEndpoint", "") or "").strip(),
            "aiModel": str(section.get("aiModel", "") or "").strip(),
            "aiKey": str(section.get("aiKey", "") or "").strip(),
            "aiJsonMode": section.get("aiJsonMode", True) is not False,
        }
        try:
            self._auto_export_path = str(section.get("autoExportPath", "") or "").strip()
        except (TypeError, ValueError):
            self._auto_export_path = ""
        self._dock_corner = bool(section.get("dockCorner", False))
        if not self._enabled or not self._roots:
            self.stop()
            return
        if self._job is None:
            self._start_loop()
        # 便签不再建独立托盘图标：动作并入主程序托盘（避免右下角图标过多）

    def start(self):
        if self._enabled and self._roots and self._job is None:
            self._start_loop()
        # 便签不再建独立托盘图标：动作并入主程序托盘（避免右下角图标过多）

    def stop(self):
        if self._job is not None:
            try:
                self.root.after_cancel(self._job)
            except Exception:  # noqa: BLE001
                pass
            self._job = None
        self._destroy_windows()
        self.tray.stop()

    def _start_loop(self):
        self._scan()
        self._job = self.root.after(self._interval_ms, self._start_loop)

    # ------------------------------------------------------------ 扫描
    def _scan(self):
        if self._scanning or not self._roots:
            return
        self._scanning = True
        roots = list(self._roots)

        def worker():
            try:
                result = project_scanner.scan_roots(roots)
                # AI 汇总（可选）：失败只记录错误，不阻断便签显示
                if self._ai_cfg.get("aiEnabled") and self._ai_cfg.get("aiKey"):
                    try:
                        from modules import ai_summarize
                        for group in result["groups"]:
                            summary = ai_summarize.summarize(group["projects"], self._ai_cfg)
                            ai_summarize.apply_to_projects(group["projects"], summary)
                    except Exception as exc:  # noqa: BLE001
                        result["aiError"] = str(exc)
                # 自动导出（可选）：每次扫描后把完整清单写 JSON
                if self._auto_export_path:
                    try:
                        self._write_export(result, self._auto_export_path)
                        result["exportPath"] = self._auto_export_path
                    except Exception as exc:  # noqa: BLE001
                        result["exportError"] = str(exc)
                self._last_result = result
            except Exception:  # noqa: BLE001
                self._last_result = None
            finally:
                self._scanning = False

        threading.Thread(target=worker, daemon=True).start()
        self._poll()

    def _poll(self, attempt=0):
        if attempt >= 200:
            return
        if self._scanning:
            self.root.after(100, lambda: self._poll(attempt + 1))
        else:
            result = self._last_result
            self._last_result = None
            if result is not None:
                self._notify_changes(result)
                self._rebuild(result)

    # ------------------------------------------------------------ 变化提醒
    def _notify_changes(self, result):
        """与上次扫描对比，新增/移走项目时提醒（首次扫描不提醒）。"""
        if self._on_notify is None:
            return
        for group in result["groups"]:
            root = group["root"]
            names = {p["name"] for p in group["projects"]}
            previous = self._known.get(root)
            self._known[root] = names
            if previous is None:
                continue
            added = sorted(names - previous)
            removed = sorted(previous - names)
            messages = []
            if added:
                messages.append("新增项目：" + "、".join(added))
            if removed:
                messages.append("移走项目：" + "、".join(removed))
            if messages:
                self._notify("笺签 · 项目架", "\n".join(messages))

    def _notify(self, title, message):
        """把提醒回调调度回 Tk 主线程执行。"""
        if self._on_notify is None:
            return
        try:
            self.root.after(0, lambda: self._on_notify(title, message))
        except Exception:  # noqa: BLE001
            pass

    # ------------------------------------------------------------ 导出
    def _write_export(self, result, path=None):
        """把扫描结果写成 JSON；path 为空时弹保存对话框。返回写到的路径。"""
        import json

        target = path
        if not target:
            from tkinter import filedialog

            target = filedialog.asksaveasfilename(
                parent=self.root,
                title="导出项目清单",
                defaultextension=".json",
                initialfile="desk-shelf-projects.json",
                filetypes=[("JSON", "*.json")],
            )
            if not target:
                return None
        with open(target, "w", encoding="utf-8") as handle:
            json.dump(result, handle, ensure_ascii=False, indent=2)
        return target

    def export_json(self):
        """手动导出最近一次扫描结果（弹保存对话框，托盘/组件中心入口）。"""
        if self._last_result is None:
            self._notify("笺签 · 项目架", "还没有扫描结果可导出")
            return
        try:
            path = self._write_export(self._last_result)
            if path:
                self._notify("笺签 · 项目架", "已导出：" + path)
        except Exception as exc:  # noqa: BLE001
            self._notify("笺签 · 项目架", "导出失败：%s" % exc)

    def _rebuild(self, result):
        self._destroy_windows()
        margin = 12
        base_x = max(0, self.root.winfo_screenwidth() - DEF_W - margin)
        base_y = margin
        step = 28
        scanned_at = result.get("scannedAt") or int(time.time())
        index = 0
        for group in result["groups"]:
            if not group["projects"]:
                continue
            group["scannedAt"] = scanned_at
            window = ShelfWindow(self, group)
            off = step * index
            window.geometry("+%d+%d" % (max(0, base_x - off), base_y + off))
            self.windows.append(window)
            index += 1
        if self._dock_corner and self.windows:
            self._dock_windows_to_corner()

    def _dock_windows_to_corner(self):
        """把全部便签窗口贴到屏幕右下角，多窗口时向左上逐级错开。"""
        step = 28
        for index, window in enumerate(self.windows):
            try:
                window.dock_to_corner(offset_x=step * index, offset_y=step * index)
            except Exception:  # noqa: BLE001
                pass

    def _destroy_windows(self):
        for window in self.windows:
            try:
                window.destroy()
            except Exception:  # noqa: BLE001
                pass
        self.windows = []

    # ------------------------------------------------------------ 托盘动作
    def toggle(self):
        self._visible = not self._visible
        for window in self.windows:
            if self._visible:
                window.show_again()
            else:
                window.withdraw()

    def refresh(self):
        self._scan()

    def refresh_root(self, window):
        """单独刷新某一个目录窗口。"""
        root = window.group.get("root")

        def worker():
            try:
                return project_scanner.scan_roots([root])
            except Exception:  # noqa: BLE001
                return None

        def run():
            result = worker()
            self.root.after(0, lambda: self._apply_single(window, result))

        threading.Thread(target=run, daemon=True).start()

    def _apply_single(self, window, result):
        if result is not None and result["groups"]:
            window.group = result["groups"][0]
            window._projects = window.group.get("projects", [])
            window._build_cards()

    def exit(self):
        """托盘「退出项目便签」：停掉整个便签组件（不退出 WildCodeToolbox 主程序）。"""
        self.stop()

    # ------------------------------------------------------------ 磁吸 / 对齐
    def snap(self, window, x, y, width, height):
        """磁吸 + 上下左右/中心对齐（x、y 方向独立吸附）。

        返回 (x, y, guides)：guides 为正在逼近的对齐提示条矩形列表
        [(gx, gy, gw, gh), ...]（最多 2 个：x 向竖条 + y 向横条），
        无逼近候选时为空列表。提示条随拖拽实时跟随。
        """
        best_x, best_dx, best_x_guide = x, SNAP, None
        best_y, best_dy, best_y_guide = y, SNAP, None

        def _try_x(cx, dist, guide):
            nonlocal best_x, best_dx, best_x_guide
            if dist <= best_dx:
                best_dx, best_x, best_x_guide = dist, cx, guide

        def _try_y(cy, dist, guide):
            nonlocal best_y, best_dy, best_y_guide
            if dist <= best_dy:
                best_dy, best_y, best_y_guide = dist, cy, guide

        for other in self.windows:
            if other is window:
                continue
            try:
                ox, oy = other.winfo_x(), other.winfo_y()
                ow, oh = other.winfo_width(), other.winfo_height()
            except Exception:  # noqa: BLE001
                continue

            # ---- x 方向候选（只改变 x）----
            if _overlap(y, height, oy, oh):
                _try_x(ox + ow, abs(x - (ox + ow)),
                       _v_guide(ox + ow, y, height, oy, oh))
                _try_x(ox - width, abs(x - (ox - width)),
                       _v_guide(ox, y, height, oy, oh))
            if abs(y - oy) < SNAP:
                _try_x(ox, abs(x - ox),
                       _v_guide(ox, y, height, oy, oh))
                _try_x(ox + ow - width, abs(x - (ox + ow - width)),
                       _v_guide(ox + ow, y, height, oy, oh))
            if abs((x + width / 2.0) - (ox + ow / 2.0)) < SNAP:
                _try_x(ox + ow // 2 - width // 2,
                       abs((x + width / 2.0) - (ox + ow / 2.0)),
                       _v_guide(ox + ow // 2, y, height, oy, oh))

            # ---- y 方向候选（只改变 y）----
            if _overlap(x, width, ox, ow):
                _try_y(oy + oh, abs(y - (oy + oh)),
                       _h_guide(oy + oh, x, width, ox, ow))
                _try_y(oy - height, abs(y - (oy - height)),
                       _h_guide(oy, x, width, ox, ow))
            if abs(x - ox) < SNAP:
                _try_y(oy, abs(y - oy),
                       _h_guide(oy, x, width, ox, ow))
                _try_y(oy + oh - height, abs(y - (oy + oh - height)),
                       _h_guide(oy + oh, x, width, ox, ow))
            if abs((y + height / 2.0) - (oy + oh / 2.0)) < SNAP:
                _try_y(oy + oh // 2 - height // 2,
                       abs((y + height / 2.0) - (oy + oh / 2.0)),
                       _h_guide(oy + oh // 2, x, width, ox, ow))

        guides = []
        if best_x_guide is not None and best_dx > 0:
            guides.append(best_x_guide)
        if best_y_guide is not None and best_dy > 0:
            guides.append(best_y_guide)
        return best_x, best_y, guides


def _overlap(a, a_len, b, b_len):
    return a < b + b_len and b < a + a_len


def _v_guide(x_line, y, height, oy, oh):
    """竖直对齐提示条：对齐线 x_line，覆盖两窗口垂直交集。"""
    top = max(y, oy)
    bottom = min(y + height, oy + oh)
    gh = max(bottom - top, 24)
    return (x_line - GUIDE_THICK // 2, top, GUIDE_THICK, gh)


def _h_guide(y_line, x, width, ox, ow):
    """水平对齐提示条：对齐线 y_line，覆盖两窗口水平交集。"""
    left = max(x, ox)
    right = min(x + width, ox + ow)
    gw = max(right - left, 24)
    return (left, y_line - GUIDE_THICK // 2, gw, GUIDE_THICK)
