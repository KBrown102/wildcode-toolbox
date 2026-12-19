# -*- coding: utf-8 -*-
"""独立配置页统一表单件：圆角卡片、圆角按钮、窄标签字段行。

对齐主程序 WebView2 详情页的视觉层级：卡片分组、半透明感按钮、窄标签列。
Tk 没有半透明填充，卡片与按钮底色用 theme 调色板的明度差推出来，不靠描边分层。

供 plugins/<id>/ui.py 复用，避免各页面各写一套 ttk 原生样式。
"""

import tkinter as tk

from gui import theme
from gui.theme import C
from gui.widgets import GlassFrame, RoundedButton


def Section(parent, title=None, gap=12):
    """圆角卡片分组；返回卡片对象，往里放控件用 .body。

    gap: 与下一张卡片之间的纵向间距（px）。

    卡片外层不再画顶部高光带（独立窗没有背景图时那层亮带只会在卡片四周
    留下半截「框线」），改成一条 1px 顶边发丝亮线，对应主程序 .panel 的
    inset 0 1px 0 rgba(255,255,255,.055)。圆角外沿露出父容器页面底色。
    """
    frame = GlassFrame(
        parent, fill=C.CARD, radius=14, edge=10,
        shadow=True, highlight=False, hairline=14,
    )
    frame.pack(fill="x", pady=(0, theme.px(gap)))
    # GlassFrame 自带的 inner 用 place，不参与父框尺寸计算；这里单独 pack 一个
    # body 容器，让卡片高度跟随内部控件撑开（滚动堆叠场景必需）。
    body = tk.Frame(frame, bg=C.CARD)
    body.pack(fill="x", padx=theme.px(16), pady=theme.px(14))

    title_label = None
    if title:
        title_label = tk.Label(
            body, text=title, bg=C.CARD, fg=C.TEXT_DIM,
            font=theme.font(11, True),
        )
        title_label.pack(anchor="w", pady=(0, theme.px(10)))

    section = _Section(frame, body, title_label)
    return section


class _Section:
    """卡片句柄：body 为内容容器，frame 为外层 GlassFrame。"""

    def __init__(self, frame, body, title_label):
        self.frame = frame
        self.body = body
        self.title_label = title_label

    def add_frame(self, **pack):
        f = tk.Frame(self.body, bg=C.CARD)
        f.pack(fill="x", **pack)
        return f


def Button(parent, text, command=None, accent=False, disabled=False, **kw):
    """圆角按钮：普通半透明底；accent 为主操作强调底。"""
    return RoundedButton(
        parent, text, command=command, accent=accent,
        radius=9, padding=(15, 7), disabled=disabled, **kw
    )


class Field:
    """字段行：左侧窄标签，右侧内容容器。标签固定字符宽，形成一条对齐线。"""

    def __init__(self, parent, label, label_width=10, gap=10):
        self.row = tk.Frame(parent, bg=C.CARD)
        self.row.pack(fill="x", pady=(0, theme.px(6)))
        self.label = tk.Label(
            self.row, text=label, bg=C.CARD, fg=C.TEXT_MUTED,
            font=theme.font(9), width=label_width, anchor="w",
        )
        self.label.pack(side="left", padx=(0, theme.px(gap)))
        self.body = tk.Frame(self.row, bg=C.CARD)
        self.body.pack(side="left", fill="x", expand=True)


def Text(parent, text, kind="body"):
    """统一文字标签。kind: body / dim / muted / title。"""
    colors = {
        "body": C.TEXT,
        "dim": C.TEXT_DIM,
        "muted": C.TEXT_MUTED,
        "title": C.TEXT,
    }
    sizes = {"body": 9, "dim": 9, "muted": 9, "title": 10}
    bold = kind == "title"
    return tk.Label(
        parent, text=text, bg=C.CARD, fg=colors.get(kind, C.TEXT),
        font=theme.font(sizes.get(kind, 9), bold), justify="left",
        wraplength=520,
    )
