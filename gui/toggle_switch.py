# -*- coding: utf-8 -*-
"""滑块开关控件。

单独成模块是为了让插件界面（plugins/<id>/ui.py）也能用它，
而不用反过来 import 组件中心页（那会形成循环导入）。
"""

import tkinter as tk

from gui.theme import C


class ToggleSwitch(tk.Canvas):
    """滑块开关：点击切换，on 高亮 / off 暗色。"""

    W = 46
    H = 24

    def __init__(self, master, state=True, on_change=None, **kwargs):
        kwargs.setdefault("bg", C.CARD)
        super().__init__(master, width=self.W, height=self.H,
                         highlightthickness=0, **kwargs)
        self._on = bool(state)
        self._on_change = on_change
        self.bind("<Button-1>", self._click)
        self._redraw()

    def _click(self, _e):
        self._on = not self._on
        self._redraw()
        if self._on_change:
            self._on_change(self._on)
        return "break"

    def _redraw(self):
        self.delete("all")
        # 对齐主程序 .switch：关 = 18% 白轨道，开 = accent，圆点始终白色
        bg = C.ACCENT if self._on else C.SWITCH_OFF
        knob = "#ffffff"
        r = (self.H - 8) / 2
        y0, y1 = 2, self.H - 2
        x0, x1 = 2, self.W - 2
        self.create_oval(x0, y0, x0 + self.H - 4, y1, fill=bg, outline="")
        self.create_oval(x1 - self.H + 4, y0, x1, y1, fill=bg, outline="")
        self.create_rectangle(x0 + r + 2, y0, x1 - r - 2, y1, fill=bg, outline="")
        if self._on:
            kx = x1 - (self.H - 8) - 3
        else:
            kx = x0 + 3
        self.create_oval(kx, y0 + 2, kx + self.H - 8, y1 - 2, fill=knob, outline="")

    def get(self):
        return self._on

    def set(self, value):
        value = bool(value)
        if value != self._on:
            self._on = value
            self._redraw()
