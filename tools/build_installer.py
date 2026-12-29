# -*- coding: utf-8 -*-
"""把目录版打成正式安装包（Inno Setup）。

前置：先 `python tools\\build_exe.py --mode onedir` 产出 dist\\WildCodeToolbox\\
    python tools\\build_installer.py

产物：dist\\WildCode-Toolbox-Setup-<版本>.exe（默认装到 Program Files，带开始菜单、
可选桌面图标、控制面板卸载项；用户配置在 %APPDATA%\\WildCodeToolbox，卸载不删）。

需要 Inno Setup 6 的 ISCC.exe：脚本会依次找
    %INNO_SETUP_ISCC%
    %LOCALAPPDATA%\\Programs\\Inno Setup 6\\ISCC.exe
    C:\\Program Files (x86)\\Inno Setup 6\\ISCC.exe
    C:\\Program Files\\Inno Setup 6\\ISCC.exe
    PATH 里的 iscc
"""

import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from modules import appinfo  # noqa: E402

SCRIPT = os.path.join(ROOT, "tools", "installer", "WildCodeToolbox.iss")
ONEDIR_EXE = os.path.join(ROOT, "dist", "WildCodeToolbox", "WildCodeToolbox.exe")


def find_iscc():
    candidates = [
        os.environ.get("INNO_SETUP_ISCC"),
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Inno Setup 6", "ISCC.exe"),
        r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
        r"C:\Program Files\Inno Setup 6\ISCC.exe",
    ]
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    for root in (os.environ.get("PATH", "") or "").split(";"):
        root = root.strip()
        if not root:
            continue
        for name in ("ISCC.exe", "iscc.exe"):
            path = os.path.join(root, name)
            if os.path.isfile(path):
                return path
    return ""


def main():
    if not os.path.isfile(ONEDIR_EXE):
        print("缺少目录版产物：%s" % ONEDIR_EXE)
        print("先执行：python tools\\build_exe.py --mode onedir")
        return 1
    iscc = find_iscc()
    if not iscc:
        print("没找到 ISCC.exe（Inno Setup 6）。安装方式：winget install --id JRSoftware.InnoSetup -e")
        return 1

    version = appinfo.version_text()
    command = [
        iscc,
        "/DMyAppVersion=%s" % version,
        "/DMyAppDir=%s" % os.path.join(ROOT, "dist", "WildCodeToolbox"),
        "/DMySourceRoot=%s" % ROOT,
        SCRIPT,
    ]
    print("版本 %s，ISCC：%s" % (version, iscc))
    code = subprocess.call(command, cwd=os.path.join(ROOT, "tools", "installer"))
    if code != 0:
        print("打包安装包失败，退出码 %d" % code)
        return code

    target = os.path.join(ROOT, "dist", "WildCode-Toolbox-Setup-%s.exe" % version)
    if not os.path.isfile(target):
        print("没找到安装包：%s" % target)
        return 1
    size = os.path.getsize(target) / (1024 * 1024)
    print("产物：%s  %.1f MB" % (target, size))
    return 0


if __name__ == "__main__":
    sys.exit(main())
