# -*- coding: utf-8 -*-
"""自绘复选框：对齐主程序 `.check` 的观感。

ttk 的 TCheckbutton 在 clam 主题下没法定制勾的颜色（选中时画出来是黑勾 + 方框边），
样式项也改不动它。这里用 PIL 圆角方块 + 深色折线勾自己画：
    未选  底 rgba(白, .14) 叠在卡片上（C.CHECK_BG）
    选中  底 C.ACCENT，勾用 #06120d（与 .btn.primary 字色一致）
"""

import tkinter as tk

from PIL import ImageDraw, ImageTk

from gui import theme
from gui.theme import C


class CheckBox(tk.Frame):
    """方框 + 文字，整行可点；绑定一个 tk.BooleanVar。"""

    BOX = 17

    def __init__(self, master, variable, text="", bg=None, command=None):
        if bg is None:
            try:
                bg = master.cget("bg")
            except tk.TclError:
                bg = C.CARD
        super().__init__(master, bg=bg)
        self._var = variable
        self._command = command
        self._bg = bg
        self._hover = False
        self._photo = None
        self._trace = None

        side = theme.px(self.BOX)
        self.box = tk.Canvas(self, width=side, height=side, bg=bg,
                             highlightthickness=0, bd=0, cursor="hand2")
        self.box.pack(side="left")
        self.label = tk.Label(self, text=text, bg=bg, fg=C.TEXT,
                              font=theme.font(9), cursor="hand2", anchor="w")
        if text:
            self.label.pack(side="left", padx=(theme.px(8), 0))
        for widget in (self.box, self.label):
            widget.bind("<Button-1>", self._toggle)
            widget.bind("<Enter>", lambda _e: self._set_hover(True))
            widget.bind("<Leave>", lambda _e: self._set_hover(False))
        try:
            self._trace = variable.trace_add("write", lambda *_: self._draw())
        except Exception:  # noqa: BLE001
            self._trace = None
        self._draw()

    # ------------------------------------------------------------ 对外
    def get(self):
        try:
            return bool(self._var.get())
        except tk.TclError:
            return False

    def set(self, value):
        try:
            self._var.set(bool(value))
        except tk.TclError:
            pass

    # ------------------------------------------------------------ 交互
    def _set_hover(self, value):
        if self._hover != value:
            self._hover = value
            self._draw()

    def _toggle(self, _event=None):
        try:
            self._var.set(not bool(self._var.get()))
        except tk.TclError:
            return
        if callable(self._command):
            self._command()

    # ------------------------------------------------------------ 绘制
    def _draw(self):
        if not self.winfo_exists():
            return
        try:
            checked = bool(self._var.get())
        except tk.TclError:
            return
        size = theme.px(self.BOX)
        radius = max(2, theme.px(5))
        if checked:
            fill = C.ACCENT_LIGHT if self._hover else C.ACCENT
        else:
            fill = theme.mix(C.CHECK_BG, "#ffffff", 0.08 if self._hover else 0.0)
        image = theme.rounded_image((size, size), radius=radius, fill=fill, highlight=False)
        if checked:
            draw = ImageDraw.Draw(image)
            s = float(size)
            draw.line(
                [(s * 0.24, s * 0.52), (s * 0.43, s * 0.71), (s * 0.77, s * 0.31)],
                fill=(6, 18, 13, 255),
                width=max(2, int(round(s * 0.13))),
                joint="curve",
            )
        self._photo = ImageTk.PhotoImage(image, master=self)
        self.box.delete("all")
        self.box.create_image(0, 0, image=self._photo, anchor="nw")