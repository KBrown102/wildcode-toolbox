# -*- coding: utf-8 -*-
"""生成应用图标（png + ico）。

源图：assets/app_icon_1024.png（WildCode 黑金代码框 + 白色工具箱，透明底）。
产出：assets/app_256.png（托盘/窗口用）、assets/app.ico（exe/安装包/托盘共用）。
运行：py -3.12 tools/make_app_icon.py
"""

import os
import sys

from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "assets", "app_icon_1024.png")
OUT_PNG = os.path.join(ROOT, "assets", "app_256.png")
OUT_ICO = os.path.join(ROOT, "assets", "app.ico")
SIZES = [(16, 16), (20, 20), (24, 24), (32, 32), (40, 40), (48, 48), (64, 64), (128, 128), (256, 256)]


def main():
    if not os.path.isfile(SRC):
        print("缺少源图：%s" % SRC)
        return 1
    image = Image.open(SRC).convert("RGBA")
    if image.width != image.height:
        print("源图不是正方形：%d×%d" % image.size)
        return 1
    image.resize((256, 256), Image.LANCZOS).save(OUT_PNG, format="PNG", optimize=True)
    image.save(OUT_ICO, format="ICO", sizes=SIZES)
    print("已生成", OUT_PNG)
    print("已生成", OUT_ICO)
    return 0


if __name__ == "__main__":
    sys.exit(main())
