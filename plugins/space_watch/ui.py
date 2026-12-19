# -*- coding: utf-8 -*-
"""后台低空间预警的组件界面。"""

import tkinter as tk
from tkinter import ttk, messagebox

from gui import theme
from gui.theme import C
from gui.toggle_switch import ToggleSwitch
from gui import form_ui as F
from modules import common, space_monitor


def build(page):
    _header(page)
    _enable_section(page)
    _params_section(page)
    page.on_refresh(lambda: refresh_status(page))
    refresh_status(page)


def _header(page):
    plugin = page.plugin
    bg = C.BG if page.standalone else C.CARD
    tk.Label(page.container, text="%s %s" % (plugin.icon or "🧩", plugin.name),
             bg=bg, fg=C.TEXT, font=theme.font(12, True)).pack(anchor="w")
    tk.Label(page.container,
             text=plugin.detail_desc or plugin.summary or "",
             bg=bg, fg=C.TEXT_DIM, font=theme.font(9), justify="left",
             wraplength=520).pack(anchor="w", pady=(2, theme.px(10)))
    if not page.standalone and page.host is not None and hasattr(page.host, "_show_list"):
        F.Button(page.container, "← 返回组件列表",
                 command=page.host._show_list).pack(anchor="w", pady=(0, theme.px(10)))


def _enable_section(page):
    sec = F.Section(page.container)
    head = sec.add_frame()
    tk.Label(head, text="启用低空间预警", bg=C.CARD, fg=C.TEXT,
             font=theme.font(9)).pack(side="left")
    switch = ToggleSwitch(head, bool(page.section_config().get("enabled", False)),
                          on_change=lambda value: _set_enabled(page, value))
    switch.pack(side="right")
    page.set_enabled_switch(switch)

    status = sec.add_frame(pady=(8, 0))
    var = page.var("status", "-")
    ttk.Label(status, textvariable=var, background=C.CARD, foreground=C.TEXT_DIM,
              font=theme.font(9)).pack(side="left")
    bar_row = sec.add_frame(pady=(6, 0))
    bar = ttk.Progressbar(bar_row, maximum=100, mode="determinate")
    bar.pack(fill="x")
    page.bar = bar


def _params_section(page):
    config = page.section_config()
    sec = F.Section(page.container, "预警参数")

    threshold = F.Field(sec.body, "阈值（GB）")
    page.var("threshold", str(config.get("thresholdGB", 15)))
    ttk.Entry(threshold.body, textvariable=page.get_var("threshold"), width=8).pack(side="left")

    interval = F.Field(sec.body, "检查间隔")
    page.var("interval", str(config.get("intervalMinutes", 30)))
    ttk.Entry(interval.body, textvariable=page.get_var("interval"), width=8).pack(side="left")
    tk.Label(interval.body, text="分钟", bg=C.CARD, fg=C.TEXT_MUTED,
             font=theme.font(9)).pack(side="left", padx=(8, 0))

    actions = sec.add_frame(pady=(4, 0))
    F.Button(actions, "保存并应用", accent=True,
             command=lambda: _save(page)).pack(side="left")
    F.Button(actions, "立即检查", command=lambda: _check_now(page)).pack(side="left", padx=(8, 0))


def refresh_status(page):
    var = page.get_var("status")
    if var is None:
        return
    bar = getattr(page, "bar", None)
    try:
        path, free = space_monitor.lowest_free_bytes()
    except Exception as exc:  # noqa: BLE001
        var.set("读取磁盘信息失败：%s" % exc)
        return
    if path is None:
        var.set("无法读取磁盘信息")
        if bar is not None:
            bar["value"] = 0
        return
    try:
        total = space_monitor.disk_free_bytes(path) + _used_bytes(path)
        ratio = free / total * 100 if total else 0
    except Exception:  # noqa: BLE001
        ratio = 0
    if bar is not None:
        try:
            bar["value"] = max(0, min(100, ratio))
        except tk.TclError:
            pass
    var.set("%s 剩余 %s（%.0f%%）" % (path, common.format_bytes(free), ratio))


def _used_bytes(path):
    try:
        import psutil
        return psutil.disk_usage(path).used
    except Exception:  # noqa: BLE001
        return 0


def _set_enabled(page, value):
    if not page.update_section({"enabled": bool(value)}):
        messagebox.showerror("保存失败", "无法写入配置文件", parent=page.container)
        return
    page.apply()
    page.refresh_list()
    page.set_status("%s 已%s" % (page.name, "启用" if value else "停用"))


def _check_now(page):
    refresh_status(page)
    page.set_status("已完成磁盘剩余空间检查")


def _save(page):
    threshold_var = page.get_var("threshold")
    interval_var = page.get_var("interval")
    try:
        threshold = max(1.0, float(threshold_var.get()))
    except (TypeError, ValueError):
        messagebox.showwarning("无效输入", "预警阈值必须是数字（GB）", parent=page.container)
        return
    try:
        interval = max(1, int(interval_var.get()))
    except (TypeError, ValueError):
        messagebox.showwarning("无效输入", "检查间隔必须是整数（分钟）", parent=page.container)
        return
    switch = getattr(page, "enabled_switch", None)
    enabled = bool(switch.get()) if switch is not None else bool(
        page.section_config().get("enabled", False))
    if not page.update_section({"enabled": enabled, "thresholdGB": threshold,
                                "intervalMinutes": interval}):
        messagebox.showerror("保存失败", "无法写入配置文件", parent=page.container)
        return
    page.apply()
    page.refresh_list()
    page.set_status("低空间预警配置已保存并应用")
