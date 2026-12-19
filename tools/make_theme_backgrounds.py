# -*- coding: utf-8 -*-
"""生成 P1 主题包内置背景氛围底。

产出（assets/themes/<id>/bg.jpg，1920x1080）：
    deep 深海 / graphite 石墨 / pine 松林 / clay 陶土

P1 先做程序化氛围底：同色系渐变 + 柔光晕 + 细噪点 + 暗角，低对比不抢前景文字。
后续 P3 可把这套底换成成套插画，目录与文件名保持不变即可。

用法：
    py -3.12 tools/make_theme_backgrounds.py
"""

import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
THEMES_DIR = os.path.join(BASE_DIR, "assets", "themes")

W, H = 1920, 1080

# top/bot 竖向渐变；glow 主色柔光，glow2 右下反光
PACKS = {
    "deep": {
        "top": (19, 29, 46), "bot": (10, 16, 24),
        "glow": (111, 147, 205), "glow2": (46, 72, 110),
    },
    "graphite": {
        "top": (23, 25, 29), "bot": (11, 12, 14),
        "glow": (138, 149, 166), "glow2": (60, 64, 72),
    },
    "pine": {
        "top": (18, 27, 24), "bot": (9, 15, 13),
        "glow": (104, 160, 137), "glow2": (44, 78, 64),
    },
    "clay": {
        "top": (26, 21, 18), "bot": (14, 11, 9),
        "glow": (189, 135, 94), "glow2": (84, 58, 40),
    },
}


def vertical_gradient(top, bot):
    """左上偏亮、右下偏暗的斜向渐变，numpy 一次成型。"""
    ty, tx = np.mgrid[0:H, 0:W]
    # 竖向权重为主，横向叠一点斜向
    t = (ty / H) * 0.72 + (tx / W) * 0.28
    t = np.clip(t, 0, 1)[..., None]
    arr = np.array(top, dtype=float) * (1 - t) + np.array(bot, dtype=float) * t
    return Image.fromarray(arr.astype(np.uint8), "RGB")


def add_glow(base, color, box, alpha, blur):
    """在 RGBA 层画一团柔光晕，再合到底图上。"""
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    draw.ellipse(box, fill=color + (alpha,))
    layer = layer.filter(ImageFilter.GaussianBlur(blur))
    base.alpha_composite(layer)


def add_noise(base, sigma=7, alpha=7):
    """细噪点肌理，alpha 压得很低，只增加质感不花。"""
    noise = Image.effect_noise((W, H), sigma).convert("L")
    noise = noise.point(lambda v: int(alpha * (v / 255)))
    layer = Image.new("RGBA", (W, H), (255, 255, 255, 0))
    layer.putalpha(noise)
    base.alpha_composite(layer)


def add_vignette(base, floor=0.72):
    """四周径向压暗，保证卡片/文字落在中间可读。"""
    cy, cx = H / 2, W / 2
    yy, xx = np.mgrid[0:H, 0:W]
    dist = np.sqrt(((xx - cx) / cx) ** 2 + ((yy - cy) / cy) ** 2)
    dist = np.clip(dist, 0, 1)
    factor = 1 - (1 - floor) * (dist ** 1.8)
    arr = np.asarray(base.convert("RGB"), dtype=float)
    arr = np.clip(arr * factor[..., None], 0, 255).astype(np.uint8)
    return Image.fromarray(arr, "RGB")


def render(spec):
    base = vertical_gradient(spec["top"], spec["bot"]).convert("RGBA")
    # 左上主柔光
    add_glow(base, spec["glow"], [-W * 0.18, -H * 0.34, W * 0.5, H * 0.5], 46, 150)
    # 右下同色反光
    add_glow(base, spec["glow2"], [W * 0.55, H * 0.5, W * 1.15, H * 1.25], 52, 170)
    add_noise(base)
    out = add_vignette(base)
    return out


def main():
    for pack_id, spec in PACKS.items():
        out_dir = os.path.join(THEMES_DIR, pack_id)
        os.makedirs(out_dir, exist_ok=True)
        image = render(spec)
        path = os.path.join(out_dir, "bg.jpg")
        image.save(path, "JPEG", quality=82)
        print("[OK] %s" % path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
