# -*- coding: utf-8 -*-
"""一键打包。

两种产物：
    --mode portable   dist\\WildCode-Toolbox-<版本>-portable.exe  单文件便携版（发给别人直接跑）
    --mode onedir     dist\\WildCodeToolbox\\WildCodeToolbox.exe  目录版（安装包的原料，启动快，不怕清理临时目录）
    --mode both       两种都打（默认）

为什么要 onedir：单文件包每次启动都解压到 %TEMP%\\_MEIxxxx，清理软件扫垃圾时会把正在用的
目录一起删；目录版没有这个临时目录，安装包就用它做原料。

v3.4.1 起 exe 名从 WinToolbox 改成 WildCodeToolbox。本版产品名改为「WildCode 工具箱」；
Inno 的 AppId 本版换了新 GUID，本机旧版需先卸载再覆盖装。

plugins/ 是数据打包，插件里的 import 静态分析扫不到，所以 modules/、gui/ 下所有模块都
显式补 --hidden-import（v2.8.1 就栽在这上面：modules.space_monitor 没进包）。
"""

import argparse
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def hidden_imports():
    """收集 modules/、gui/、webui/ 下所有模块名（含包本身）。"""
    names = []
    for package in ("modules", "gui", "webui"):
        directory = os.path.join(ROOT, package)
        if not os.path.isdir(directory):
            continue
        names.append(package)
        for entry in sorted(os.listdir(directory)):
            if entry.endswith(".py") and entry != "__init__.py":
                names.append("%s.%s" % (package, entry[:-3]))
    return names


def base_args():
    return [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean", "--windowed",
        "--name", "WildCodeToolbox",
        "--icon", os.path.join(ROOT, "assets", "app.ico"),
        "--version-file", os.path.join(ROOT, "tools", "version_info.txt"),
        "--add-data", "%s;assets" % os.path.join(ROOT, "assets"),
        "--add-data", "%s;plugins" % os.path.join(ROOT, "plugins"),
        # 界面全部在 webui 里：html/css/js 是数据，app.py 走 hidden-import
        "--add-data", "%s;webui" % os.path.join(ROOT, "webui"),
        # pywebview 的 edgechromium 平台是运行时按 gui 选的，静态分析看不到；
        # 它背后是 pythonnet（clr）与内置 bottle，都要显式带上。
        # 别用 --collect-submodules webview：那会把 qt/gtk/cef 平台一起收进来，
        # 反过来把 PyQt5 拖进包里（体积翻倍）。包里自带 hook-webview，
        # 负责 WebView2Loader.dll 与 js 资源。
        "--hidden-import", "webview.platforms.edgechromium",
        "--hidden-import", "clr",
        "--hidden-import", "clr_loader",
        "--hidden-import", "pythonnet",
        "--hidden-import", "bottle",
        # 插件是数据打包，代码在运行时按需加载，标准库依赖要手动点名：
        # lan_sync 的 server.py 用 sqlite3 存上传记录
        "--hidden-import", "sqlite3",
        # 只用 EdgeChromium，其余 GUI 后端一律挡在门外
        "--exclude-module", "PyQt5",
        "--exclude-module", "PyQt6",
        "--exclude-module", "PySide2",
        "--exclude-module", "PySide6",
        "--exclude-module", "qtpy",
        "--exclude-module", "gi",
        "--exclude-module", "cefpython3",
        "--exclude-module", "webview.platforms.qt",
        "--exclude-module", "webview.platforms.gtk",
        "--exclude-module", "webview.platforms.cef",
        "--exclude-module", "webview.platforms.android",
        "--distpath", os.path.join(ROOT, "dist"),
        "--workpath", os.path.join(ROOT, "build"),
        "--specpath", os.path.join(ROOT, "build"),
    ]


def build(mode):
    args = base_args()
    args.append("--onefile" if mode == "portable" else "--onedir")
    for name in hidden_imports():
        args.extend(["--hidden-import", name])
    args.append(os.path.join(ROOT, "main.py"))
    print("[打包] %s（hidden-import %d 个）" % (mode, len(hidden_imports())))
    code = subprocess.call(args, cwd=ROOT)
    if code != 0:
        print("[失败] %s 打包退出码 %d" % (mode, code))
        return code
    if mode == "portable":
        if ROOT not in sys.path:
            sys.path.insert(0, ROOT)
        from modules import appinfo
        built = os.path.join(ROOT, "dist", "WildCodeToolbox.exe")
        target = os.path.join(ROOT, "dist", "WildCode-Toolbox-%s-portable.exe" % appinfo.__version__)
        if not os.path.isfile(built):
            print("[失败] 没找到产物：%s" % built)
            return 1
        os.replace(built, target)
    else:
        target = os.path.join(ROOT, "dist", "WildCodeToolbox", "WildCodeToolbox.exe")
    if not os.path.isfile(target):
        print("[失败] 没找到产物：%s" % target)
        return 1
    size = os.path.getsize(target) / (1024 * 1024)
    print("[产物] %s  %.1f MB" % (target, size))
    return 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("portable", "onedir", "both"), default="both")
    options = parser.parse_args()
    modes = ["portable", "onedir"] if options.mode == "both" else [options.mode]
    for mode in modes:
        code = build(mode)
        if code:
            return code
    print("版本文件：%s" % os.path.join(ROOT, "tools", "version_info.txt"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
