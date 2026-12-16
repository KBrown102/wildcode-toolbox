# -*- coding: utf-8 -*-
"""生成 WildCodeToolbox 图标资源（4 倍超采样绘制，输出边缘平滑）。

产出：
    assets/app.ico                 多尺寸程序图标（16/24/32/48/64/128/256），接入窗口与 exe
    assets/app_256.png             程序图标 PNG 预览（用于文档与窗口图像）
    assets/icons/nav_*.png         侧边栏功能图标（白色描边，运行时按状态着色）

用法：
    python tools/make_assets.py
"""

import os
import sys

from PIL import Image, ImageDraw, ImageFilter

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS_DIR = os.path.join(BASE_DIR, "assets")
ICONS_DIR = os.path.join(ASSETS_DIR, "icons")

SS = 4  # 超采样倍数
WHITE = (255, 255, 255, 255)


# ------------------------------------------------------------------ 基础工具
def rounded_mask(size, radius):
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        [0, 0, size[0] - 1, size[1] - 1], radius=radius, fill=255
    )
    return mask


def glossy_panel(size, radius, top_color, bottom_color):
    """深色玻璃底板：竖向渐变 + 底部压暗 + 细描边。"""
    grad = Image.new("RGBA", size)
    draw = ImageDraw.Draw(grad)
    height = size[1]
    for y in range(height):
        ratio = y / max(1, height - 1)
        color = tuple(
            int(top_color[i] + (bottom_color[i] - top_color[i]) * ratio) for i in range(4)
        )
        draw.line([(0, y), (size[0], y)], fill=color)

    panel = Image.new("RGBA", size, (0, 0, 0, 0))
    panel.paste(grad, (0, 0), rounded_mask(size, radius))
    return panel


def _scaled_rect(size, x1, y1, x2, y2):
    unit = size / 256.0
    return [x1 * unit, y1 * unit, x2 * unit, y2 * unit]


# ------------------------------------------------------------------ 程序图标
def make_app_icon(size=256, supersample=SS):
    """工具箱造型的程序图标：深色玻璃底 + 白色工具箱 + 蓝色点缀。"""
    work = size * supersample
    unit = work / 256.0

    canvas = Image.new("RGBA", (work, work), (0, 0, 0, 0))

    # 底板
    panel = glossy_panel((work, work), int(58 * unit), (40, 60, 104, 255), (14, 20, 36, 255))
    canvas.alpha_composite(panel)

    # 顶部冷光
    halo = Image.new("RGBA", (work, work), (0, 0, 0, 0))
    ImageDraw.Draw(halo).ellipse(
        [int(34 * unit), int(-30 * unit), int(222 * unit), int(126 * unit)],
        fill=(88, 152, 255, 92),
    )
    canvas.alpha_composite(halo.filter(ImageFilter.GaussianBlur(int(30 * unit))))

    # 描边
    border = Image.new("RGBA", (work, work), (0, 0, 0, 0))
    ImageDraw.Draw(border).rounded_rectangle(
        [int(3 * unit), int(3 * unit), work - int(3 * unit), work - int(3 * unit)],
        radius=int(56 * unit),
        outline=(118, 172, 255, 190),
        width=max(2, int(3 * unit)),
    )
    canvas.alpha_composite(border)

    draw = ImageDraw.Draw(canvas)

    # 工具箱提手
    draw.arc(
        _scaled_rect(work, 92, 44, 164, 132),
        start=180,
        end=360,
        fill=(226, 236, 255, 255),
        width=max(3, int(15 * unit)),
    )
    # 箱体
    draw.rounded_rectangle(
        _scaled_rect(work, 44, 104, 212, 200),
        radius=int(22 * unit),
        fill=(238, 244, 255, 255),
    )
    # 箱盖分割线
    draw.line(
        [
            (int(52 * unit), int(134 * unit)),
            (int(204 * unit), int(134 * unit)),
        ],
        fill=(96, 132, 196, 255),
        width=max(2, int(9 * unit)),
    )
    # 蓝色锁扣
    draw.rounded_rectangle(
        _scaled_rect(work, 116, 122, 140, 148),
        radius=int(7 * unit),
        fill=(64, 130, 250, 255),
    )
    # 底部蓝色装饰条
    draw.rounded_rectangle(
        _scaled_rect(work, 96, 170, 160, 182),
        radius=int(6 * unit),
        fill=(64, 130, 250, 255),
    )

    return canvas.resize((size, size), Image.LANCZOS)


# ------------------------------------------------------------------ 侧边栏图标
def _glyph(draw_fn, size=96, supersample=SS):
    work = size * supersample
    unit = work / 64.0
    canvas = Image.new("RGBA", (work, work), (0, 0, 0, 0))
    draw_fn(ImageDraw.Draw(canvas), unit)
    return canvas.resize((size, size), Image.LANCZOS)


def _u(unit, *values):
    return [value * unit for value in values]


def nav_memory(draw, unit):
    """内存：芯片。"""
    draw.rounded_rectangle(_u(unit, 15, 15, 49, 49), radius=7 * unit, outline=WHITE, width=int(4 * unit))
    draw.rounded_rectangle(_u(unit, 26, 26, 38, 38), radius=3 * unit, fill=WHITE)
    for offset in (22, 32, 42):
        draw.line(_u(unit, offset, 7, offset, 15), fill=WHITE, width=int(4 * unit))
        draw.line(_u(unit, offset, 49, offset, 57), fill=WHITE, width=int(4 * unit))
        draw.line(_u(unit, 7, offset, 15, offset), fill=WHITE, width=int(4 * unit))
        draw.line(_u(unit, 49, offset, 57, offset), fill=WHITE, width=int(4 * unit))


def nav_disk(draw, unit):
    """磁盘：驱动器。"""
    draw.rounded_rectangle(_u(unit, 8, 15, 56, 49), radius=7 * unit, outline=WHITE, width=int(4 * unit))
    draw.line(_u(unit, 8, 34, 56, 34), fill=WHITE, width=int(4 * unit))
    draw.ellipse(_u(unit, 44, 39, 52, 47), fill=WHITE)
    draw.rounded_rectangle(_u(unit, 16, 21, 42, 29), radius=3 * unit, fill=WHITE)


def nav_process(draw, unit):
    """进程：活动脉冲。"""
    points = [(7, 33), (19, 33), (25, 15), (33, 49), (39, 27), (45, 33), (57, 33)]
    draw.line(
        [value * unit for pair in points for value in pair],
        fill=WHITE,
        width=int(5 * unit),
        joint="curve",
    )
    for pair in (points[0], points[-1]):
        x, y = pair[0] * unit, pair[1] * unit
        draw.ellipse([x - 3 * unit, y - 3 * unit, x + 3 * unit, y + 3 * unit], fill=WHITE)


def nav_uninstall(draw, unit):
    """应用卸载：箱子 + 减号。"""
    draw.rounded_rectangle(_u(unit, 8, 22, 56, 55), radius=7 * unit, outline=WHITE, width=int(4 * unit))
    draw.line(_u(unit, 8, 34, 56, 34), fill=WHITE, width=int(4 * unit))
    draw.line(_u(unit, 25, 11, 39, 11), fill=WHITE, width=int(4 * unit))
    draw.line(_u(unit, 25, 44, 39, 44), fill=WHITE, width=int(5 * unit))


def nav_shredder(draw, unit):
    """文件粉碎：纸张 + 切碎线。"""
    draw.rounded_rectangle(_u(unit, 20, 7, 44, 28), radius=5 * unit, outline=WHITE, width=int(4 * unit))
    draw.line(_u(unit, 26, 15, 38, 15), fill=WHITE, width=int(3 * unit))
    draw.line(_u(unit, 26, 21, 34, 21), fill=WHITE, width=int(3 * unit))
    draw.rounded_rectangle(_u(unit, 7, 33, 57, 57), radius=7 * unit, outline=WHITE, width=int(4 * unit))
    for offset in (17, 27, 37, 47):
        draw.rounded_rectangle(
            _u(unit, offset - 2, 40, offset + 2, 51), radius=1.6 * unit, fill=WHITE
        )


def nav_startup(draw, unit):
    """开机启动：电源符号。"""
    draw.arc(
        _u(unit, 11, 15, 53, 57), start=205, end=335, fill=WHITE, width=int(5 * unit)
    )
    draw.line(_u(unit, 32, 7, 32, 34), fill=WHITE, width=int(5 * unit))


NAV_ICONS = {
    "nav_memory": nav_memory,
    "nav_disk": nav_disk,
    "nav_process": nav_process,
    "nav_uninstall": nav_uninstall,
    "nav_shredder": nav_shredder,
    "nav_startup": nav_startup,
}


# ------------------------------------------------------------------ 入口
def main():
    os.makedirs(ICONS_DIR, exist_ok=True)

    icon = make_app_icon(256)
    ico_path = os.path.join(ASSETS_DIR, "app.ico")
    icon.save(
        ico_path,
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    icon.save(os.path.join(ASSETS_DIR, "app_256.png"), format="PNG")
    print("[OK] %s" % ico_path)
    print("[OK] %s" % os.path.join(ASSETS_DIR, "app_256.png"))

    for name, factory in NAV_ICONS.items():
        path = os.path.join(ICONS_DIR, name + ".png")
        _glyph(factory).save(path, format="PNG")
        print("[OK] %s" % path)

    return 0


if __name__ == "__main__":
    sys.exit(main())
