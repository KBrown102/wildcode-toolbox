# -*- coding: utf-8 -*-
"""文件粉碎组件在组件中心的详情页。

页面上一件事：开 / 关「资源管理器右键菜单」，顺手能打开粉碎窗口。
开关写进配置段，component.py 收到后去注册或移除那两条 verb。
"""

import tkinter as tk
from tkinter import ttk

from gui import theme
from gui.theme import C
from gui.toggle_switch import ToggleSwitch
from gui import form_ui as F
from modules import shell_menu


def build(page):
    sec = F.Section(page.container, "右键菜单")

    tk.Label(sec.body,
             text="选中文件或文件夹 → 右键「用 WildCode 粉碎」→ 弹出粉碎窗口。",
             bg=C.CARD, fg=C.TEXT_DIM, font=theme.font(9),
             justify="left").pack(anchor="w")
    tk.Label(sec.body,
             text="粉碎用随机数据覆写1~7轮后删除，不可恢复；窗口里还能先查是哪个进程占着文件、"
                  "再决定要不要强制关掉它。",
             bg=C.CARD, fg=C.TEXT_DIM, font=theme.font(9),
             wraplength=462, justify="left").pack(anchor="w", pady=(6, 10))

    head = sec.add_frame()
    tk.Label(head, text="在资源管理器里加右键菜单", bg=C.CARD, fg=C.TEXT,
             font=theme.font(9)).pack(side="left")
    switch = ToggleSwitch(head, bool(page.section_config().get("enabled", True)),
                          on_change=lambda value: _set_enabled(page, value))
    switch.pack(side="right")
    page.set_enabled_switch(switch)

    status = tk.StringVar(value="")

    def refresh_status():
        if shell_menu.is_installed():
            status.set("右键菜单：已注册 · %s" % shell_menu.current_command())
        else:
            status.set("右键菜单：未注册（打开上面的开关即可装上）")

    tk.Label(sec.body, textvariable=status, bg=C.CARD, fg=C.TEXT_MUTED,
             font=theme.font(9), wraplength=450, justify="left").pack(anchor="w", pady=(8, 0))

    def open_window():
        from gui import shred_window
        shred_window.open_window(master=page.container.winfo_toplevel())

    def install_menu():
        ok, text = shell_menu.install()
        page.set_status(text)
        refresh_status()
        if ok:
            page.update_section({"enabled": True})
            page.refresh_list()

    def remove_menu():
        ok, text = shell_menu.uninstall()
        page.set_status(text)
        refresh_status()
        if ok:
            page.update_section({"enabled": False})
            page.refresh_list()

    actions = sec.add_frame(pady=(12, 0))
    F.Button(actions, "打开粉碎窗口", command=open_window).pack(side="left")
    F.Button(actions, "重新注册右键菜单", command=install_menu).pack(side="left", padx=(8, 0))
    F.Button(actions, "移除右键菜单", command=remove_menu).pack(side="left", padx=(8, 0))

    page.on_refresh(refresh_status)
    refresh_status()


def _set_enabled(page, value):
    page.update_section({"enabled": bool(value)})
    page.apply()
    page.refresh_list()
    page.set_status("右键菜单已开启" if value else "右键菜单已关闭，注册表项已清掉")
