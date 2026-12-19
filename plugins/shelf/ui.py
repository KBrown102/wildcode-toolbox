# -*- coding: utf-8 -*-
"""项目便签的组件界面：扫描路径、间隔、AI 介绍、导出与贴角。"""

import tkinter as tk
from tkinter import ttk, messagebox, filedialog

from gui import theme
from gui.theme import C
from gui.toggle_switch import ToggleSwitch
from gui.check_box import CheckBox
from gui import form_ui as F


def build(page):
    _header(page)
    _enable_section(page)
    _roots_section(page)
    _ai_section(page)
    _export_section(page)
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
             wraplength=560).pack(anchor="w", pady=(2, theme.px(10)))
    if not page.standalone and page.host is not None and hasattr(page.host, "_show_list"):
        F.Button(page.container, "← 返回组件列表",
                 command=page.host._show_list).pack(anchor="w", pady=(0, theme.px(10)))


def _enable_section(page):
    sec = F.Section(page.container)
    head = sec.add_frame()
    tk.Label(head, text="启用项目便签", bg=C.CARD, fg=C.TEXT,
             font=theme.font(9)).pack(side="left")
    switch = ToggleSwitch(head, bool(page.section_config().get("enabled", False)),
                          on_change=lambda value: _set_enabled(page, value))
    switch.pack(side="right")
    page.set_enabled_switch(switch)

    status = sec.add_frame(pady=(8, 0))
    var = page.var("status", "-")
    tk.Label(status, textvariable=var, bg=C.CARD, fg=C.TEXT_DIM,
             font=theme.font(9)).pack(side="left")

    page.hint = tk.Label(sec.body, text="", bg=C.CARD, foreground=C.WARN,
                         font=theme.font(9))
    page.hint.pack(anchor="w", pady=(6, 0))


def _roots_section(page):
    config = page.section_config()
    sec = F.Section(page.container, "扫描路径")
    row = sec.add_frame()

    list_frame = tk.Frame(row, bg=C.CARD)
    list_frame.pack(side="left", fill="both", expand=True)
    listbox = tk.Listbox(list_frame, height=5, selectmode="extended",
                         bg=C.INPUT, fg=C.TEXT, highlightthickness=0,
                         font=theme.font(9), activestyle="none")
    theme.style_listbox(listbox)
    scroll = ttk.Scrollbar(list_frame, orient="vertical", style="Card.Vertical.TScrollbar",
                           command=listbox.yview)
    listbox.configure(yscrollcommand=scroll.set)
    listbox.pack(side="left", fill="both", expand=True)
    scroll.pack(side="right", fill="y")
    for root in config.get("roots", []):
        listbox.insert("end", root)
    page.roots_list = listbox

    buttons = tk.Frame(row, bg=C.CARD)
    buttons.pack(side="left", padx=(8, 0))
    F.Button(buttons, "添加路径…", command=lambda: _add_root(page)).pack(fill="x", pady=2)
    F.Button(buttons, "移除所选", command=lambda: _remove_roots(page)).pack(fill="x", pady=2)


def _ai_section(page):
    config = page.section_config()
    sec = F.Section(page.container, "扫描间隔与 AI")

    interval = F.Field(sec.body, "扫描间隔")
    page.var("interval", str(config.get("intervalMinutes", 60)))
    ttk.Entry(interval.body, textvariable=page.get_var("interval"), width=8).pack(side="left")
    tk.Label(interval.body, text="分钟", bg=C.CARD, fg=C.TEXT_MUTED,
             font=theme.font(9)).pack(side="left", padx=(8, 0))

    ai_head = F.Field(sec.body, "AI 介绍")
    page.var("ai_enabled", bool(config.get("aiEnabled", False)), kind="bool")
    page.ai_switch = ToggleSwitch(
        ai_head.body, bool(config.get("aiEnabled", False)),
        on_change=lambda value: page.get_var("ai_enabled").set(value),
    )
    page.ai_switch.pack(side="left")
    tk.Label(ai_head.body, text="扫描时调接口写介绍和完成度，失败退回本地启发式",
             bg=C.CARD, fg=C.TEXT_MUTED, font=theme.font(9)).pack(side="left", padx=(10, 0))

    endpoint = F.Field(sec.body, "接口端点")
    page.var("ai_endpoint", config.get("aiEndpoint", ""))
    ttk.Entry(endpoint.body, textvariable=page.get_var("ai_endpoint")).pack(fill="x")

    model = F.Field(sec.body, "模型")
    page.var("ai_model", config.get("aiModel", ""))
    ttk.Entry(model.body, textvariable=page.get_var("ai_model")).pack(fill="x")

    key = F.Field(sec.body, "Key")
    page.var("ai_key", config.get("aiKey", ""))
    ttk.Entry(key.body, textvariable=page.get_var("ai_key"), show="*").pack(fill="x")

    json_row = F.Field(sec.body, "响应格式")
    page.var("ai_json", bool(config.get("aiJsonMode", True)), kind="bool")
    CheckBox(json_row.body, page.get_var("ai_json"),
             "JSON 响应模式（部分本地模型需关闭）").pack(side="left")


def _export_section(page):
    config = page.section_config()
    sec = F.Section(page.container, "导出与贴角")

    export = F.Field(sec.body, "自动导出")
    page.var("export", config.get("autoExportPath", ""))
    ttk.Entry(export.body, textvariable=page.get_var("export")).pack(fill="x")

    dock = F.Field(sec.body, "便签位置")
    page.var("dock", bool(config.get("dockCorner", False)), kind="bool")
    CheckBox(dock.body, page.get_var("dock"),
             "扫描后把便签窗口贴到屏幕右下角").pack(side="left")

    actions = sec.add_frame(pady=(8, 0))
    F.Button(actions, "保存并应用", accent=True,
             command=lambda: _save(page)).pack(side="left")
    F.Button(actions, "导出当前清单…",
             command=lambda: _export_now(page)).pack(side="left", padx=(8, 0))
    F.Button(actions, "立即刷新",
             command=lambda: _refresh_now(page)).pack(side="left", padx=(8, 0))
    tk.Label(actions, text="位置跑偏点标题栏归位按钮",
             bg=C.CARD, fg=C.TEXT_MUTED, font=theme.font(9)).pack(side="left", padx=(10, 0))


# ---------------------------------------------------------------- 状态
def refresh_status(page):
    var = page.get_var("status")
    if var is None:
        return
    manager = page.manager()
    if manager is not None and hasattr(manager, "windows"):
        try:
            tray = "托盘已挂载" if manager.tray.available else "无托盘（未装 pystray）"
            var.set("当前 %d 个目录窗口 · %s" % (len(manager.windows), tray))
        except Exception:  # noqa: BLE001
            var.set("当前 %d 个目录窗口" % len(getattr(manager, "windows", [])))
    else:
        var.set("未启动")
    hint = getattr(page, "hint", None)
    if hint is not None:
        roots = page.section_config().get("roots", [])
        if roots:
            hint.configure(foreground=C.TEXT_MUTED,
                           text="已配置 %d 个扫描路径，便签按间隔自动刷新。" % len(roots))
        else:
            hint.configure(foreground=C.WARN,
                           text="尚未配置扫描路径，项目便签不会启动。请先添加至少一个项目根目录。")


# ---------------------------------------------------------------- 操作
def _set_enabled(page, value):
    if not page.update_section({"enabled": bool(value)}):
        messagebox.showerror("保存失败", "无法写入配置文件", parent=page.container)
        return
    page.apply()
    page.refresh_list()
    page.set_status("%s 已%s" % (page.name, "启用" if value else "停用"))


def _add_root(page):
    selected = filedialog.askdirectory(parent=page.container,
                                       title="选择项目根目录（其子文件夹为项目）")
    if not selected:
        return
    existing = list(page.roots_list.get(0, "end"))
    if selected not in existing:
        page.roots_list.insert("end", selected)
    _persist_roots(page)


def _remove_roots(page):
    for index in reversed(page.roots_list.curselection()):
        page.roots_list.delete(index)
    _persist_roots(page)


def _persist_roots(page):
    roots = list(page.roots_list.get(0, "end"))
    if not page.update_section({"roots": roots}):
        messagebox.showerror("保存失败", "无法写入配置文件", parent=page.container)
        return
    page.apply()
    page.refresh_list()
    page.set_status("扫描路径已保存并应用（%d 个目录）" % len(roots))


def _refresh_now(page):
    manager = page.manager()
    if manager is not None:
        try:
            manager.refresh()
        except Exception as exc:  # noqa: BLE001
            page.set_status("刷新失败：%s" % exc)


def _export_now(page):
    manager = page.manager()
    if manager is not None:
        try:
            manager.export_json()
        except Exception as exc:  # noqa: BLE001
            page.set_status("导出失败：%s" % exc)


def _save(page):
    interval_var = page.get_var("interval")
    try:
        interval = max(1, int(interval_var.get()))
    except (TypeError, ValueError):
        messagebox.showwarning("无效输入", "便签扫描间隔必须是整数（分钟）", parent=page.container)
        return
    switch = getattr(page, "enabled_switch", None)
    enabled = bool(switch.get()) if switch is not None else bool(
        page.section_config().get("enabled", False))
    ai_switch = getattr(page, "ai_switch", None)
    values = {
        "enabled": enabled,
        "roots": list(page.roots_list.get(0, "end")),
        "intervalMinutes": interval,
        "aiEnabled": bool(ai_switch.get()) if ai_switch is not None else False,
        "aiEndpoint": page.get_var("ai_endpoint").get().strip(),
        "aiModel": page.get_var("ai_model").get().strip(),
        "aiKey": page.get_var("ai_key").get().strip(),
        "aiJsonMode": bool(page.get_var("ai_json").get()),
        "autoExportPath": page.get_var("export").get().strip(),
        "dockCorner": bool(page.get_var("dock").get()),
    }
    if not page.update_section(values):
        messagebox.showerror("保存失败", "无法写入配置文件", parent=page.container)
        return
    page.apply()
    page.refresh_list()
    page.set_status("项目便签配置已保存并应用")
