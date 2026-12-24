# -*- coding: utf-8 -*-
"""视觉主题：配色、字体、圆角玻璃质感绘制、窗口亚克力模糊。

设计说明：
    Tk 控件本身不支持半透明，因此"玻璃拟态"质感通过三层叠加实现：
        1. 窗口背景：深色纵向渐变 + 弥散光斑（PIL 绘制）
        2. 卡片：圆角矩形 + 高光描边 + 柔和投影，内部由同色实心容器填充，
           视觉上形成"半透明玻璃卡片"
        3. 窗口级亚克力模糊：调用 DWM/User32 的 SetWindowCompositionAttribute，
           并配合 -transparentcolor 让窗口四角透出系统模糊背景；
           系统未启用透明效果时自动退化为纯色玻璃，不影响任何功能。
"""

import ctypes
import os
import tkinter as tk
from ctypes import wintypes
from tkinter import ttk

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageTk

from modules import paths
from modules import settings as app_settings

FONT = "Microsoft YaHei UI"
RADIUS = 16
EDGE = 6
KEY_COLOR = "#01030a"

SCALE = 1.0

# ---------------------------------------------------------------- 调色板
# 一套底色 + 一个强调色，其余层级由明度差推出来：卡片比页面亮 3~5%，
# 按钮再亮一点，描边只比卡片亮一点点。层级靠底色差，不靠黑框。
THEMES = {
    "rock": {"label": "岩灰", "base": "#121316", "accent": "#8a95a6", "tint": "#b6bcc6"},
    "sea": {"label": "暮海", "base": "#0d1219", "accent": "#6f93cd", "tint": "#9db4d6"},
    "pine": {"label": "松风", "base": "#0e1413", "accent": "#68a089", "tint": "#9dbfae"},
    "sand": {"label": "砂野", "base": "#141110", "accent": "#bd875e", "tint": "#c9a887"},
    "paper": {"label": "墨笺", "base": "#161513", "accent": "#a9997a", "tint": "#c4b89f"},
}
THEME_ORDER = ["rock", "sea", "pine", "sand", "paper"]
THEME_ALIASES = {"deep": "sea", "graphite": "rock", "clay": "sand"}


def _hex(value):
    value = value.lstrip("#")
    return "#%02x%02x%02x" % (int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16))


def mix(color_a, color_b, ratio):
    """把 color_b 按 ratio 混进 color_a（0 全是 a，1 全是 b）。"""
    a = rgb_plain(color_a)
    b = rgb_plain(color_b)
    ratio = max(0.0, min(1.0, ratio))
    return "#%02x%02x%02x" % tuple(int(round(a[i] + (b[i] - a[i]) * ratio)) for i in range(3))


def rgb_plain(value):
    value = value.lstrip("#")
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))


def build_palette(theme_id="rock", accent=None):
    theme_id = THEME_ALIASES.get(theme_id, theme_id)
    conf = THEMES.get(theme_id) or THEMES["rock"]
    base = conf["base"]
    main = _hex(accent) if accent else conf["accent"]
    white = "#ffffff"
    palette = {
        "BG": base,
        "BG_TOP": mix(mix(base, white, 0.10), main, 0.03),
        "BG_MID": mix(base, white, 0.035),
        "HEADER": mix(base, white, 0.05),
        "NAV": mix(base, white, 0.03),
        "NAV_ITEM": mix(base, white, 0.06),
        "NAV_ITEM_HOVER": mix(base, white, 0.11),
        "CARD": mix(mix(base, white, 0.045), main, 0.05),
        "CARD_ALT": mix(mix(base, white, 0.072), main, 0.05),
        "CARD_DEEP": mix(base, white, 0.028),
        "STATUS": mix(base, white, 0.04),
        "INPUT": mix(mix(base, white, 0.05), main, 0.04),
        "INPUT_FOCUS": mix(mix(base, white, 0.09), main, 0.04),
        "BUTTON": mix(mix(base, white, 0.115), main, 0.05),
        "BUTTON_HOVER": mix(mix(base, white, 0.16), main, 0.06),
        "ACCENT": main,
        "ACCENT_DARK": mix(main, "#000000", 0.22),
        "ACCENT_LIGHT": mix(main, white, 0.24),
        "ACCENT_SOFT": mix(main, base, 0.74),
        "TEXT": mix(white, conf["tint"], 0.10),
        "TEXT_DIM": mix("#bac3d1", conf["tint"], 0.12),
        "TEXT_MUTED": mix("#8b96a6", conf["tint"], 0.10),
        "OK": "#7cc7a8",
        "WARN": "#d8b877",
        "DANGER": "#d78d97",
        "BORDER": mix(mix(base, white, 0.09), white, 0.06),
    }
    palette["ACCENT_BORDER"] = mix(main, white, 0.12)

    # 输入类控件：对齐主程序 .input（rgba(255,255,255,.085) 叠在卡片上），
    # 比卡片亮一档才看得出输入区；聚焦时再亮到 .13，不另加描边。
    palette["INPUT"] = mix(palette["CARD"], white, 0.085)
    palette["INPUT_FOCUS"] = mix(palette["CARD"], white, 0.13)
    # 复选框底（主程序 .check 的 .14 白）与开关轨道关闭态（.18 白）
    palette["CHECK_BG"] = mix(palette["CARD"], white, 0.14)
    palette["SWITCH_OFF"] = mix(palette["CARD"], white, 0.18)

    # 有背景图时，把面积色的面板按底图的平均色调往回收一档：
    # 面板不再是和照片无关的冷灰块，而是照片的「同色系磨砂」，边缘缝隙里的照片才不突兀。
    tone = _photo_tone(base)
    if tone:
        # 只借底图的色相与一点饱和度，明度仍按主题系数走：
        # 否则换成一张亮照片，面板会跟着变白，浅灰字直接读不出来。
        for key in ("HEADER", "NAV", "NAV_ITEM", "NAV_ITEM_HOVER", "CARD", "CARD_ALT",
                    "CARD_DEEP", "STATUS", "INPUT", "INPUT_FOCUS", "BUTTON", "BUTTON_HOVER",
                    "CHECK_BG", "SWITCH_OFF"):
            palette[key] = _photo_tint(palette[key], tone, 0.35)
        palette["BORDER"] = palette["CARD"]
    return palette


def _photo_tint(color_hex, tone_hex, strength=0.55):
    """把底图的色相/饱和度混进主题色，明度保持主题原值。

    直接用 mix 混 RGB 会让面板明度跟着照片走：照片亮，面板就变浅，
    C.TEXT 的浅灰压在浅底上会糊。这里只动 H/S，V 原样保留。
    """
    import colorsys

    r, g, b = (v / 255 for v in rgb(color_hex)[:3])
    tr, tg, tb = (v / 255 for v in rgb(tone_hex)[:3])
    h, s, v = colorsys.rgb_to_hsv(r, g, b)
    th, ts, _tv = colorsys.rgb_to_hsv(tr, tg, tb)
    # 色相按最短弧混
    delta = (th - h + 0.5) % 1.0 - 0.5
    h = (h + delta * strength) % 1.0
    s = min(0.16, min(1.0, s * (1 - strength) + ts * strength))
    r, g, b = colorsys.hsv_to_rgb(h, s, v)
    return "#%02x%02x%02x" % (int(r * 255 + 0.5), int(g * 255 + 0.5), int(b * 255 + 0.5))


def _photo_tone(base_hex):
    """底图压暗后的平均色；没设背景图返回 None。按「路径 + 修改时间 + 压暗值」缓存。"""
    path = background_image()
    if not path:
        return None
    try:
        stamp = os.path.getmtime(path)
    except OSError:
        return None
    key = (path, stamp, background_dim(), base_hex)
    if key in _PHOTO_TONE_CACHE:
        return _PHOTO_TONE_CACHE[key]
    try:
        image = Image.open(path).convert("RGB")
        image.thumbnail((32, 32))
        veil = Image.new("RGB", image.size, rgb(base_hex)[:3])
        image = Image.blend(image, veil, max(0, min(0.9, background_dim() / 100.0)))
        pixel = image.resize((1, 1), Image.LANCZOS).getpixel((0, 0))
        tone = "#%02x%02x%02x" % pixel
    except Exception:  # noqa: BLE001
        tone = None
    _PHOTO_TONE_CACHE[key] = tone
    return tone


def apply_palette(theme_id=None, accent=None):
    """把调色板写进 C；在创建任何控件之前调用。"""
    if theme_id is None or accent is None:
        conf = app_settings.load_config().get("app") or {}
        theme_id = theme_id or conf.get("theme") or "rock"
        accent = accent if accent is not None else (conf.get("accent") or "")
    theme_id = THEME_ALIASES.get(theme_id, theme_id)
    palette = build_palette(theme_id, accent or None)
    for key, value in palette.items():
        setattr(C, key, value)
    C.THEME_ID = theme_id
    return palette


class C:
    """配色表（深色玻璃拟态 · 柔和版）。

    与旧版差异：强调色与状态色全面降饱和、整体低对比、边框更细更柔，
    保留深色玻璃骨架，去掉电光蓝/荧光绿等高冲击色，符合现代 UI 柔和美学。
    """

    BG = "#0b101c"
    BG_TOP = "#1a2238"
    BG_MID = "#0f1526"
    HEADER = "#161e30"
    NAV = "#121827"
    NAV_ITEM = "#1e2940"
    NAV_ITEM_HOVER = "#2b3b5e"
    CARD = "#1a2340"
    CARD_ALT = "#202c4a"
    CARD_DEEP = "#151e30"
    STATUS = "#151d2e"
    INPUT = "#131b2c"
    INPUT_FOCUS = "#1c2840"
    CHECK_BG = "#26334f"
    SWITCH_OFF = "#31405f"
    BUTTON = "#283349"
    BUTTON_HOVER = "#344565"
    ACCENT = "#5f8ce6"
    ACCENT_DARK = "#3f6fc4"
    ACCENT_LIGHT = "#7fa6ea"
    ACCENT_SOFT = "#243c66"
    TEXT = "#e9edf6"
    TEXT_DIM = "#9aa9c6"
    TEXT_MUTED = "#7685a3"
    OK = "#4ecfa2"
    WARN = "#f2c979"
    DANGER = "#e98ba0"
    BORDER = "#33435f"


def rgb(hex_color: str, alpha: int = 255):
    """十六进制颜色 -> RGBA 元组。"""
    value = hex_color.lstrip("#")
    return (
        int(value[0:2], 16),
        int(value[2:4], 16),
        int(value[4:6], 16),
        alpha,
    )


def px(value):
    """按屏幕 DPI 缩放像素值。"""
    return max(1, int(round(value * SCALE)))


def font(size=9, bold=False, italic=False):
    return (FONT, size, ("bold" if bold else "normal") if not italic else "italic")


# ---------------------------------------------------------------- DPI / 样式
def enable_dpi_awareness():
    """在创建 Tk 窗口前调用，避免系统位图拉伸导致发虚。"""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
        return True
    except Exception:  # noqa: BLE001
        try:
            ctypes.windll.user32.SetProcessDPIAware()
            return True
        except Exception:  # noqa: BLE001
            return False


def refresh_styles(root):
    """只重配 ttk 样式（换主题后重建界面时用，不动 DPI）。"""
    _init_style(root)


def init(root):
    """初始化 DPI 缩放与 ttk 主题。"""
    global SCALE
    try:
        dpi = float(root.winfo_fpixels("1i"))
        SCALE = max(1.0, min(2.0, dpi / 96.0))
    except Exception:  # noqa: BLE001
        SCALE = 1.0
    _init_style(root)


def _init_style(root):
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass

    style.configure(".", background=C.CARD, foreground=C.TEXT, font=font(9), focuscolor=C.ACCENT)
    style.configure("TFrame", background=C.CARD)
    # 独立配置窗的页面底（single_app）：整页铺主题底色，卡片才浮得出来
    style.configure("Page.TFrame", background=C.BG)
    style.configure("TLabel", background=C.CARD, foreground=C.TEXT)
    style.configure("Card.TLabel", background=C.CARD, foreground=C.TEXT)
    style.configure("Dim.TLabel", background=C.CARD, foreground=C.TEXT_DIM)
    style.configure("Head.TLabel", background=C.HEADER, foreground=C.TEXT, font=font(14, True))
    style.configure("Sub.TLabel", background=C.HEADER, foreground=C.TEXT_DIM, font=font(9))
    style.configure("Status.TLabel", background=C.STATUS, foreground=C.TEXT_DIM, font=font(9))
    style.configure("StatusStrong.TLabel", background=C.STATUS, foreground=C.TEXT, font=font(9, True))
    style.configure("Ok.TLabel", background=C.HEADER, foreground=C.OK, font=font(9, True))
    style.configure("Warn.TLabel", background=C.HEADER, foreground=C.WARN, font=font(9, True))

    style.configure(
        "TButton",
        background=C.BUTTON,
        foreground=C.TEXT,
        bordercolor=C.BORDER,
        lightcolor=C.BUTTON,
        darkcolor=C.BUTTON,
        focuscolor=C.BUTTON,
        relief="flat",
        padding=(px(12), px(5)),
    )
    style.map(
        "TButton",
        background=[("pressed", C.ACCENT_DARK), ("active", C.BUTTON_HOVER), ("disabled", C.CARD_DEEP)],
        foreground=[("disabled", C.TEXT_MUTED)],
        bordercolor=[("focus", C.ACCENT)],
    )
    style.configure(
        "Accent.TButton",
        background=C.ACCENT,
        foreground="#ffffff",
        bordercolor=C.ACCENT,
        lightcolor=C.ACCENT,
        darkcolor=C.ACCENT,
        focuscolor=C.ACCENT,
        relief="flat",
        padding=(px(12), px(5)),
    )
    style.map(
        "Accent.TButton",
        background=[("pressed", C.ACCENT_DARK), ("active", C.ACCENT_LIGHT)],
        foreground=[("disabled", C.TEXT_MUTED)],
    )

    style.configure(
        "Danger.TButton",
        background=C.BUTTON,
        foreground=C.DANGER,
        bordercolor=C.DANGER,
        lightcolor=C.BUTTON,
        darkcolor=C.BUTTON,
        focuscolor=C.BUTTON,
        relief="flat",
        padding=(px(12), px(5)),
    )
    style.map(
        "Danger.TButton",
        background=[("pressed", C.CARD_DEEP), ("active", C.CARD_DEEP), ("disabled", C.CARD_DEEP)],
        foreground=[("disabled", C.TEXT_MUTED), ("active", C.DANGER)],
        bordercolor=[("disabled", C.BUTTON), ("active", C.DANGER)],
    )

    style.configure(
        "TLabelframe",
        background=C.CARD,
        bordercolor=C.CARD,
        lightcolor=C.CARD,
        darkcolor=C.CARD,
        relief="flat",
        borderwidth=0,
    )
    style.configure(
        "TLabelframe.Label",
        background=C.CARD,
        foreground=C.TEXT,
        font=font(9, True),
        padding=(0, px(2), 0, px(4)),
    )

    style.configure(
        "TEntry",
        fieldbackground=C.INPUT,
        foreground=C.TEXT,
        insertcolor=C.TEXT,
        bordercolor=C.INPUT,
        lightcolor=C.INPUT,
        darkcolor=C.INPUT,
        relief="flat",
        borderwidth=0,
        borderradius=8,
        padding=(px(11), px(6)),
    )
    style.map("TEntry", bordercolor=[("focus", C.INPUT_FOCUS)],
              fieldbackground=[("disabled", C.CARD_DEEP), ("focus", C.INPUT_FOCUS)])

    style.configure(
        "TCombobox",
        fieldbackground=C.INPUT,
        background=C.INPUT,
        foreground=C.TEXT,
        arrowcolor=C.TEXT_DIM,
        bordercolor=C.INPUT,
        lightcolor=C.INPUT,
        darkcolor=C.INPUT,
        padding=px(3),
    )
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", C.INPUT), ("disabled", C.CARD_DEEP)],
        foreground=[("disabled", C.TEXT_MUTED)],
        arrowcolor=[("active", C.ACCENT)],
    )
    root.option_add("*TCombobox*Listbox.background", C.INPUT)
    root.option_add("*TCombobox*Listbox.foreground", C.TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", C.ACCENT)
    root.option_add("*TCombobox*Listbox.selectForeground", "#ffffff")

    style.configure(
        "TSpinbox",
        fieldbackground=C.INPUT,
        background=C.BUTTON,
        foreground=C.TEXT,
        arrowcolor=C.TEXT_DIM,
        bordercolor=C.INPUT,
        padding=px(3),
    )

    style.configure("TCheckbutton", background=C.CARD, foreground=C.TEXT, focuscolor=C.CARD,
                    indicatorbackground=C.CHECK_BG, indicatorbordercolor=C.CHECK_BG)
    style.map(
        "TCheckbutton",
        background=[("active", C.CARD)],
        foreground=[("disabled", C.TEXT_MUTED)],
        indicatorcolor=[("selected", C.ACCENT), ("!selected", C.CHECK_BG)],
        indicatorbordercolor=[("selected", C.ACCENT), ("!selected", C.CHECK_BG)],
    )
    style.configure("TRadiobutton", background=C.CARD, foreground=C.TEXT, focuscolor=C.CARD)
    style.map("TRadiobutton", background=[("active", C.CARD)], indicatorcolor=[("selected", C.ACCENT)])

    style.configure(
        "Treeview",
        background=C.CARD,
        fieldbackground=C.CARD,
        foreground=C.TEXT,
        bordercolor=C.CARD,
        lightcolor=C.CARD,
        darkcolor=C.CARD,
        borderwidth=0,
        relief="flat",
        rowheight=px(26),
        font=font(9),
    )
    style.map(
        "Treeview",
        background=[("selected", C.ACCENT_DARK)],
        foreground=[("selected", "#ffffff")],
    )
    style.configure(
        "Treeview.Heading",
        background=C.CARD,
        foreground=C.TEXT_DIM,
        relief="flat",
        borderwidth=0,
        padding=(px(6), px(5)),
        font=font(9, True),
    )
    style.map("Treeview.Heading", background=[("active", C.CARD)], foreground=[("active", C.TEXT)])

    style.configure(
        "TScrollbar",
        background=C.CARD_ALT,
        troughcolor=C.CARD,
        bordercolor=C.CARD,
        arrowcolor=C.TEXT_MUTED,
        relief="flat",
    )
    style.map("TScrollbar", background=[("active", C.ACCENT)])

    style.configure(
        "TProgressbar",
        background=C.ACCENT,
        troughcolor=C.INPUT,
        bordercolor=C.INPUT,
        lightcolor=C.ACCENT,
        darkcolor=C.ACCENT,
        thickness=px(10),
    )

    for orient in ("Vertical", "Horizontal"):
        name = "%s.TScrollbar" % orient
        style.configure(
            name,
            background=C.BUTTON,
            troughcolor=C.CARD,
            bordercolor=C.CARD,
            lightcolor=C.BUTTON,
            darkcolor=C.BUTTON,
            arrowcolor=C.TEXT_MUTED,
            relief="flat",
            arrowsize=px(10),
        )
        style.map(name, background=[("active", C.BUTTON_HOVER)], arrowcolor=[("active", C.TEXT)])

    # 独立配置窗的滚动条：铺在页面底（C.BG）上，轨道和箭头都隐进底色，只留一根滑块
    # （对应主程序 ::-webkit-scrollbar-thumb rgba(255,255,255,.16)，宽 8，无轨道）。
    _thumb = mix(C.BG, "#ffffff", 0.16)
    _thumb_hover = mix(C.BG, "#ffffff", 0.26)
    style.configure(
        "Page.Vertical.TScrollbar",
        background=_thumb,
        troughcolor=C.BG,
        bordercolor=C.BG,
        lightcolor=_thumb,
        darkcolor=_thumb,
        arrowcolor=C.BG,
        relief="flat",
        borderwidth=0,
        arrowsize=px(8),
        gripcount=0,
    )
    style.map(
        "Page.Vertical.TScrollbar",
        background=[("active", _thumb_hover), ("pressed", _thumb_hover)],
        arrowcolor=[("active", C.BG), ("pressed", C.BG)],
    )
    # 卡片内部的滚动条（比如扫描路径列表）：同一套做法，轨道贴卡片底色
    _card_thumb = mix(C.CARD, "#ffffff", 0.16)
    _card_thumb_hover = mix(C.CARD, "#ffffff", 0.26)
    style.configure(
        "Card.Vertical.TScrollbar",
        background=_card_thumb,
        troughcolor=C.CARD,
        bordercolor=C.CARD,
        lightcolor=_card_thumb,
        darkcolor=_card_thumb,
        arrowcolor=C.CARD,
        relief="flat",
        borderwidth=0,
        arrowsize=px(8),
        gripcount=0,
    )
    style.map(
        "Card.Vertical.TScrollbar",
        background=[("active", _card_thumb_hover), ("pressed", _card_thumb_hover)],
        arrowcolor=[("active", C.CARD), ("pressed", C.CARD)],
    )

    style.configure(
        "Horizontal.TScale",
        background=C.CARD_ALT,
        troughcolor=C.INPUT,
        bordercolor=C.CARD_ALT,
        lightcolor=C.BUTTON_HOVER,
        darkcolor=C.BUTTON,
        sliderlength=px(14),
    )
    style.map("Horizontal.TScale", background=[("active", C.CARD_ALT)])


def style_listbox(listbox):
    """统一下拉/列表控件配色（tk 原生控件不走 ttk 样式）。"""
    listbox.configure(
        background=C.INPUT,
        foreground=C.TEXT,
        selectbackground=C.ACCENT_DARK,
        selectforeground="#ffffff",
        highlightthickness=0,
        highlightbackground=C.INPUT,
        highlightcolor=C.INPUT,
        borderwidth=0,
        font=font(9),
        activestyle="none",
    )


def style_text(text_widget):
    text_widget.configure(
        background=C.CARD_DEEP,
        foreground=C.TEXT,
        insertbackground=C.TEXT,
        selectbackground=C.ACCENT_DARK,
        selectforeground="#ffffff",
        highlightthickness=0,
        borderwidth=0,
        font=(FONT, 9),
        padx=px(8),
        pady=px(6),
    )


# ---------------------------------------------------------------- 圆角玻璃绘制
def rounded_image(
    size,
    radius=RADIUS,
    fill=None,
    gradient=None,
    border=None,
    border_width=1,
    highlight=True,
    fill_alpha=255,
    hairline=None,
):
    """绘制圆角玻璃卡片图像。

    fill: 纯色十六进制；gradient: (top_hex, bottom_hex) 纵向渐变；
    border: 描边颜色；highlight: 是否加顶部高光带；
    hairline: 顶部 1px 发丝亮线的 alpha（0~255），对齐 CSS inset 0 1px 0。
    """
    width, height = max(1, size[0]), max(1, size[1])
    radius = max(1, min(radius, min(width, height) // 2))
    image = Image.new("RGBA", (width, height), (0, 0, 0, 0))

    if gradient:
        top, bottom = gradient
        for y in range(height):
            ratio = y / max(1, height - 1)
            color = tuple(
                int(rgb(top)[i] + (rgb(bottom)[i] - rgb(top)[i]) * ratio) for i in range(4)
            )
            ImageDraw.Draw(image).line([(0, y), (width, y)], fill=color)
        mask = Image.new("L", (width, height), 0)
        ImageDraw.Draw(mask).rounded_rectangle(
            [0, 0, width - 1, height - 1], radius=radius, fill=255
        )
        image.putalpha(mask)
    else:
        solid = rgb(fill or C.CARD)
        ImageDraw.Draw(image).rounded_rectangle(
            [0, 0, width - 1, height - 1], radius=radius,
            fill=(solid[0], solid[1], solid[2], max(0, min(255, int(fill_alpha)))),
        )

    if highlight and height > 8:
        sheen = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        ImageDraw.Draw(sheen).rounded_rectangle(
            [0, 0, width - 1, height - 1],
            radius=radius,
            fill=(255, 255, 255, 16),
        )
        top_half = Image.new("L", (width, height), 0)
        ImageDraw.Draw(top_half).rectangle([0, 0, width, max(1, height // 3)], fill=255)
        image.alpha_composite(Image.composite(sheen, Image.new("RGBA", (width, height), (0, 0, 0, 0)), top_half))

    if hairline:
        # 只画最顶上一行，再按圆角形状裁掉两头：卡片顶边一条淡亮线，不是一层半透明膜。
        line = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        ImageDraw.Draw(line).line(
            [(0, 0), (width - 1, 0)],
            fill=(255, 255, 255, max(0, min(255, int(hairline)))),
            width=1,
        )
        shape = Image.new("L", (width, height), 0)
        ImageDraw.Draw(shape).rounded_rectangle(
            [0, 0, width - 1, height - 1], radius=radius, fill=255
        )
        line.putalpha(ImageChops.multiply(line.getchannel("A"), shape))
        image.alpha_composite(line)

    if border:
        ImageDraw.Draw(image).rounded_rectangle(
            [0, 0, width - 1, height - 1],
            radius=radius,
            outline=rgb(border),
            width=max(1, border_width),
        )
    return image


def veil(image, fill_hex, alpha):
    """在底图上薄涂一层色：alpha 越大越接近实色，越小越透出照片。"""
    if image is None:
        return None
    base = image.convert("RGBA")
    color = rgb(fill_hex)[:3] + (max(0, min(255, int(alpha))),)
    layer = Image.new("RGBA", base.size, color)
    return Image.alpha_composite(base, layer)


def avg_color(image):
    """一块图（或其中一小片）的平均色，用来让同色控件贴着底图。"""
    if image is None:
        return None
    pixel = image.convert("RGB").resize((1, 1), Image.LANCZOS).getpixel((0, 0))
    return "#%02x%02x%02x" % pixel


def _app_conf():
    try:
        return app_settings.load_config().get("app") or {}
    except Exception:  # noqa: BLE001
        return {}


def background_image():
    """设置页里选的背景图；文件不存在就当没设。"""
    path = (_app_conf().get("bgImage") or "").strip()
    if path and os.path.isfile(path):
        return path
    return ""


def background_dim():
    try:
        value = int(_app_conf().get("bgDim", 30))
    except (TypeError, ValueError):
        value = 30
    return max(0, min(90, value))


def surface_alpha():
    """玻璃面板的薄涂厚度。

    没有背景图时按 200，让页面渐变透一点；设了背景图就降到 132——
    照片还看得见，但面板区域已经被压到足以托住浅色文字。
    再往下压（比如 96）照片会更清楚，可亮处的文字就读不出来了。
    """
    return 118 if background_image() else 200


def _cover(image, width, height):
    ratio = max(width / image.width, height / image.height)
    size = (max(width, int(image.width * ratio + 1)), max(height, int(image.height * ratio + 1)))
    image = image.resize(size, Image.LANCZOS)
    left = (image.width - width) // 2
    top = (image.height - height) // 2
    return image.crop((left, top, left + width, top + height))


_bg_cache = {"path": None, "frame": None}
_PHOTO_TONE_CACHE = {}


def _background_photo(size, frame):
    path = background_image()
    if not path:
        return None
    if _bg_cache["path"] != path:
        _bg_cache["path"] = path
        _bg_cache["frame"] = Image.open(path)
        _bg_cache["frame"].seek(0)
    image = _bg_cache["frame"]
    frames = getattr(image, "n_frames", 1)
    if frames > 1 and frame:
        image.seek(frame % frames)
    image = image.convert("RGBA")
    width, height = max(1, size[0]), max(1, size[1])
    image = _cover(image, width, height)
    veil = Image.new("RGBA", (width, height), rgb(C.BG, int(255 * background_dim() / 100)))
    image.alpha_composite(veil)
    return image


def background_frames():
    if not background_image():
        return 1
    try:
        return max(1, int(getattr(_bg_cache["frame"], "n_frames", 1)))
    except Exception:  # noqa: BLE001
        return 1


def background_frame_ms():
    try:
        return max(140, min(400, int(_bg_cache["frame"].info.get("duration", 0) or 180)))
    except Exception:  # noqa: BLE001
        return 180


def ambient_background(size, frame=0):
    """窗口底色：有自定义背景图就用图（压暗后交给卡片裁剪），否则渐变 + 柔和光斑。"""
    width, height = max(1, size[0]), max(1, size[1])
    photo = _background_photo(size, frame)
    if photo is not None:
        base = photo
    else:
        base = Image.new("RGBA", (width, height), rgb(C.BG))
        draw = ImageDraw.Draw(base)
        for y in range(height):
            ratio = y / max(1, height - 1)
            color = tuple(
                int(rgb(C.BG_TOP)[i] + (rgb(C.BG_MID)[i] - rgb(C.BG_TOP)[i]) * ratio)
                for i in range(4)
            )
            draw.line([(0, y), (width, y)], fill=color)

        for center_x, center_y, radius, color in (
            (0.14, 0.02, 0.62, rgb(C.ACCENT, 30)),
            (0.9, 0.96, 0.5, rgb(C.ACCENT_LIGHT, 14)),
        ):
            blob = int(min(width, height) * radius)
            layer = Image.new("RGBA", (blob, blob), (0, 0, 0, 0))
            ImageDraw.Draw(layer).ellipse([0, 0, blob - 1, blob - 1], fill=color)
            layer = layer.filter(ImageFilter.GaussianBlur(max(2, blob // 4)))
            base.alpha_composite(
                layer,
                (
                    max(0, min(width - blob, int(width * center_x) - blob // 2)),
                    max(0, min(height - blob, int(height * center_y) - blob // 2)),
                ),
            )

    # 顶部一层极淡的底色调，让标题带与内容区之间有层次，又不出现明显分界线
    veil_height = max(1, int(height * 0.3))
    veil = Image.new("RGBA", (width, veil_height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(veil)
    top = rgb(C.BG_TOP, 22)
    for y in range(veil_height):
        alpha = int(top[3] * (1 - y / veil_height))
        draw.line([(0, y), (width, y)], fill=(top[0], top[1], top[2], alpha))
    base.alpha_composite(veil, (0, 0))
    return base



def tint(image, color_hex):
    """给白色描边图标着色。"""
    if image is None:
        return None
    red, green, blue, alpha = image.split()
    base = Image.merge("RGB", (red, green, blue))
    solid = Image.new("RGB", image.size, rgb(color_hex)[:3])
    colored = ImageChops.multiply(base, solid)
    return Image.merge("RGBA", (*colored.split(), alpha))


def load_asset(relative_path, size=None, tint_color=None):
    """读取随程序分发的图片资源。"""
    path = paths.resource_path(*relative_path.split("/"))
    if not os.path.isfile(path):
        return None
    try:
        image = Image.open(path).convert("RGBA")
    except Exception:  # noqa: BLE001
        return None
    if size:
        image = image.resize((size, size), Image.LANCZOS)
    if tint_color:
        image = tint(image, tint_color)
    return image


# ---------------------------------------------------------------- 亚克力模糊
class _AccentPolicy(ctypes.Structure):
    _fields_ = [
        ("AccentState", ctypes.c_int),
        ("AccentFlags", ctypes.c_int),
        ("GradientColor", ctypes.c_uint),
        ("AnimationId", ctypes.c_int),
    ]


class _WinCompAttrData(ctypes.Structure):
    _fields_ = [
        ("Attribute", ctypes.c_int),
        ("Data", ctypes.c_void_p),
        ("SizeOfData", ctypes.c_size_t),
    ]


ACCENT_ENABLE_BLURBEHIND = 3
ACCENT_ENABLE_ACRYLICBLURBEHIND = 4
WCA_ACCENT_POLICY = 19
DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_WINDOW_CORNER_PREFERENCE = 33


def _toplevel_handle(root):
    handle = ctypes.windll.user32.GetParent(root.winfo_id())
    return handle or root.winfo_id()


def enable_acrylic(root, tint_color=None):
    """启用窗口级亚克力模糊；返回是否成功下发。

    注意：Win10 1803+ 需系统开启"透明效果"，否则 DWM 会忽略该请求。
    """
    color = tint_color or C.BG
    red, green, blue, alpha = rgb(color, 190)
    gradient = (alpha << 24) | (blue << 16) | (green << 8) | red

    user32 = ctypes.windll.user32
    try:
        user32.SetWindowCompositionAttribute.argtypes = [wintypes.HWND, ctypes.c_void_p]
        user32.SetWindowCompositionAttribute.restype = wintypes.BOOL
    except Exception:  # noqa: BLE001
        return False

    handle = _toplevel_handle(root)
    ok = False
    for state, flags in ((ACCENT_ENABLE_ACRYLICBLURBEHIND, 2), (ACCENT_ENABLE_BLURBEHIND, 0)):
        policy = _AccentPolicy(state, flags, gradient, 0)
        data = _WinCompAttrData(
            WCA_ACCENT_POLICY, ctypes.cast(ctypes.pointer(policy), ctypes.c_void_p), ctypes.sizeof(policy)
        )
        try:
            if user32.SetWindowCompositionAttribute(handle, ctypes.byref(data)):
                ok = True
                break
        except Exception:  # noqa: BLE001
            break
    _enable_dark_titlebar(handle)
    _enable_round_corners(handle)
    return ok


def _enable_dark_titlebar(handle):
    try:
        value = ctypes.c_int(1)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            handle,
            DWMWA_USE_IMMERSIVE_DARK_MODE,
            ctypes.byref(value),
            ctypes.sizeof(value),
        )
    except Exception:  # noqa: BLE001
        pass


def _enable_round_corners(handle):
    try:
        value = ctypes.c_int(2)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            handle,
            DWMWA_WINDOW_CORNER_PREFERENCE,
            ctypes.byref(value),
            ctypes.sizeof(value),
        )
    except Exception:  # noqa: BLE001
        pass


def enable_transparent_corners(root, enabled=True):
    """让窗口圆角区域透出系统模糊背景（亚克力启用时才生效）。"""
    if not enabled:
        return False
    try:
        root.attributes("-transparentcolor", KEY_COLOR)
        return True
    except tk.TclError:
        return False


# 模块导入即按 config.json 里的 app 段定调色板（控件都在此之后创建）
apply_palette()
