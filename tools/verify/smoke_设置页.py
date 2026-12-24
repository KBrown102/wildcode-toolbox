# -*- coding: utf-8 -*-
"""设置页自检：三块面板、配色主题、关闭行为、背景图、更新结果态。

不联网、不改真实配置（结束时原样还原 config.json）。
用法：python tools\\verify\\smoke_设置页.py
"""

import os
import sys
import tempfile
import tkinter as tk

from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from gui import tab_settings, theme  # noqa: E402
from modules import settings  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print("[%s] %s %s" % ("PASS" if ok else "FAIL", name, detail))
    if not ok:
        failures.append(name)


raw = None
if os.path.isfile(settings.CONFIG_PATH):
    with open(settings.CONFIG_PATH, "rb") as handle:
        raw = handle.read()


class DummyApp(object):
    scene = None

    def set_status(self, text):
        print("  status:", text)

    def quit_app(self):
        print("  quit_app")


try:
    # ---------------------------------------------------------------- 调色板
    palette = theme.build_palette("rock")
    check("调色板字段齐全", all(key in palette for key in
                                ("BG", "CARD", "CARD_ALT", "BORDER", "ACCENT", "TEXT")),
          str(sorted(palette))[:120])
    check("卡片比页面亮", theme.rgb_plain(palette["CARD_ALT"])[2]
          > theme.rgb_plain(palette["CARD"])[2] + 4,
          "%s vs %s" % (palette["CARD"], palette["CARD_ALT"]))
    pine = theme.build_palette("pine")
    check("松风主题是另一套底色", pine["BG"] != palette["BG"], pine["BG"])
    custom = theme.build_palette("rock", "#c05a5a")
    check("自定义主色生效", custom["ACCENT"] == "#c05a5a", custom["ACCENT"])
    check("自定义主色带出深浅档",
          custom["ACCENT_DARK"] != custom["ACCENT"] and custom["ACCENT_LIGHT"] != custom["ACCENT"],
          "%s / %s" % (custom["ACCENT_DARK"], custom["ACCENT_LIGHT"]))

    # ---------------------------------------------------------------- 页面结构
    root = tk.Tk()
    root.geometry("980x720")
    theme.init(root)
    app = DummyApp()
    tab = tab_settings.SettingsTab(root, app)
    tab.pack(fill="both", expand=True)
    root.update()
    tab._fit_panels()
    root.update()
    check("三块面板", len(tab._panels) == 3, len(tab._panels))
    heights = [panel.winfo_height() for panel, _body in tab._panels]
    check("面板有实际高度", all(h > 100 for h in heights), heights)

    # ---------------------------------------------------------------- 外观
    tab._pick_theme("pine")
    check("主题写入配置", (settings.load_config().get("app") or {}).get("theme") == "pine",
          (settings.load_config().get("app") or {}).get("theme"))
    check("主题选中态跟着走",
          tab._swatches["pine"][1].cget("fg") == theme.C.TEXT,
          tab._swatches["pine"][1].cget("fg"))

    with tempfile.TemporaryDirectory() as folder:
        image_path = os.path.join(folder, "bg.png")
        Image.new("RGB", (160, 90), (40, 80, 120)).save(image_path)
        settings.save_app(bgImage=image_path)
        tab._refresh_background(image_path)
        root.update()
        check("背景图显示路径", image_path in tab._bg_label.cget("text"),
              tab._bg_label.cget("text"))
        check("生成缩略图", tab._thumb is not None
              and tab._thumb_label.winfo_manager() == "pack")
        settings.save_app(bgImage="")
        tab._refresh_background("")
        root.update()
        check("清除后缩略图收回", not tab._thumb_label.winfo_ismapped())

    tab._close_var.set("quit")
    tab._save_close_action()
    check("关闭行为落盘", (settings.load_config().get("app") or {}).get("closeAction") == "quit",
          (settings.load_config().get("app") or {}).get("closeAction"))
    tab._close_var.set("tray")
    tab._save_close_action()

    # ---------------------------------------------------------------- 更新
    info = {
        "ok": True, "has_update": True, "version": "9.9.9", "published_at": "2026-11-30T10:00:00Z",
        "notes": "测试发布说明", "asset": {"name": "WinToolbox-Setup-9.9.9.exe", "size": 1024 * 1024},
    }
    tab._on_checked(info)
    root.update()
    check("发现新版本标题", "9.9.9" in tab._headline.cget("text"), tab._headline.cget("text"))
    check("安装按钮可用", tab._install_button._state == "normal", tab._install_button._state)
    check("发布说明填进只读框", "测试发布说明" in tab._notes.get("1.0", "end"),
          tab._notes.get("1.0", "end")[:20])

    tab._on_checked({"ok": True, "has_update": False, "version": "2.9.2.0"})
    root.update()
    check("已最新时禁用安装", tab._install_button._state == "disabled",
          tab._install_button._state)

    root.destroy()
finally:
    if raw is not None:
        with open(settings.CONFIG_PATH, "wb") as handle:
            handle.write(raw)
    elif os.path.isfile(settings.CONFIG_PATH):
        os.remove(settings.CONFIG_PATH)

print("=" * 60)
print("结果：%d 项未通过" % len(failures))
if failures:
    for name in failures:
        print(" -", name)
sys.exit(1 if failures else 0)
