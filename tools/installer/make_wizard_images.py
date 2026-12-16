# -*- coding: utf-8 -*-
"""生成 Inno 安装向导画板素材。

产物（assets/installer/）：
  wizard_back.png   994x720  整页宽幅品牌背景（modern 风格）
  wizard_small.bmp  58x58    右上角小图（工具箱图标）

复跑：py -3.12 tools\\installer\\make_wizard_images.py
配色跟主界面深色底 + 松绿主色（webui/assets/app.css）走。
说明：左侧竖条大图（WizardImageFile）是 classic 布局元素，modern 风格不渲染，故不生成。
"""

import os
from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ASSETS = os.path.join(ROOT, "assets", "installer")
ICON = os.path.join(ROOT, "assets", "app_256.png")

W_SMALL, H_SMALL = 58, 58
# 整页背景：帮助建议比例 497:360，150% DPI 对应 994x720
W_BACK, H_BACK = 994, 720

BG_TOP = (14, 19, 21)
BG_BOT = (24, 34, 29)
ACCENT = (104, 160, 137)
ACCENT_DEEP = (74, 122, 102)


def vgradient(w, h, top, bot):
    img = Image.new("RGB", (w, h), top)
    px = img.load()
    for y in range(h):
        t = y / max(1, h - 1)
        row = tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3))
        for x in range(w):
            px[x, y] = row
    return img


def load_icon(size):
    ic = Image.open(ICON).convert("RGBA")
    return ic.resize((size, size), Image.LANCZOS)


def paste_icon(bg, icon, cx, cy):
    x = cx - icon.width // 2
    y = cy - icon.height // 2
    bg.paste(icon, (x, y), icon)


def make_small():
    img = Image.new("RGB", (W_SMALL, H_SMALL), BG_TOP)
    ic = load_icon(40)
    paste_icon(img, ic, W_SMALL // 2, H_SMALL // 2)
    img.save(os.path.join(ASSETS, "wizard_small.bmp"), "BMP")


def make_back():
    """整页宽幅背景：深底 + 右下角松绿圆环与图标水印，中央留暗净给文字。"""
    base = vgradient(W_BACK, H_BACK, BG_TOP, BG_BOT).convert("RGBA")
    overlay = Image.new("RGBA", (W_BACK, H_BACK), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)

    # 右下角圆环 + 图标水印
    cx, cy, rr = W_BACK - 150, H_BACK - 138, 148
    od.ellipse([cx - rr, cy - rr, cx + rr, cy + rr],
               outline=(ACCENT[0], ACCENT[1], ACCENT[2], 46), width=6)
    ic = load_icon(148)
    overlay.paste(ic, (cx - 74, cy - 74), ic)

    # 左上角淡松绿光晕
    for i, a in enumerate((26, 18, 10)):
        r = 190 - i * 46
        od.ellipse([-r, -r, r, r], fill=(ACCENT_DEEP[0], ACCENT_DEEP[1], ACCENT_DEEP[2], a))

    img = Image.alpha_composite(base, overlay)
    img.save(os.path.join(ASSETS, "wizard_back.png"), "PNG")


if __name__ == "__main__":
    os.makedirs(ASSETS, exist_ok=True)
    make_small()
    make_back()
    print("done:", ASSETS)
