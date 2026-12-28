# -*- coding: utf-8 -*-
"""改版本号：一处命令同步三个地方。

    python tools\\bump_version.py 2.9.1        # 四段版本，写成 2.9.1.0
    python tools\\bump_version.py 3.0.0.0

会改：
    modules\\appinfo.py         __version__（界面标题、更新比较都用它）
    tools\\version_info.txt     exe 文件版本（必须无 BOM）
"""

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APPINFO = os.path.join(ROOT, "modules", "appinfo.py")
VERSION_INFO = os.path.join(ROOT, "tools", "version_info.txt")


def normalize(text):
    parts = [chunk for chunk in str(text).strip().lstrip("vV").split(".") if chunk != ""]
    if not parts or not all(part.isdigit() for part in parts):
        raise ValueError("版本号只能是数字点段，例如 2.9.1 或 3.0.0.0")
    while len(parts) < 4:
        parts.append("0")
    return parts[:4]


def main():
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    try:
        parts = normalize(sys.argv[1])
    except ValueError as exc:
        print(exc)
        return 2
    version = ".".join(parts)
    tuple_literal = "(%s)" % ", ".join(parts)

    with open(APPINFO, "r", encoding="utf-8", newline="") as handle:
        source = handle.read()
    updated, count = re.subn(r'__version__ = "[^"]*"', '__version__ = "%s"' % version, source)
    if count != 1:
        print("appinfo.py 里没找到唯一的 __version__ 赋值")
        return 1
    with open(APPINFO, "w", encoding="utf-8", newline="") as handle:
        handle.write(updated)

    with open(VERSION_INFO, "r", encoding="utf-8", newline="") as handle:
        source = handle.read()
    source = re.sub(r"filevers=\([^)]*\)", "filevers=%s" % tuple_literal, source)
    source = re.sub(r"prodvers=\([^)]*\)", "prodvers=%s" % tuple_literal, source)
    source = re.sub(r"StringStruct\('FileVersion', '[^']*'\)",
                    "StringStruct('FileVersion', '%s')" % version, source)
    source = re.sub(r"StringStruct\('ProductVersion', '[^']*'\)",
                    "StringStruct('ProductVersion', '%s')" % version, source)
    with open(VERSION_INFO, "w", encoding="utf-8", newline="") as handle:
        handle.write(source)

    print("版本已改为 %s（appinfo.py + version_info.txt）" % version)
    return 0


if __name__ == "__main__":
    sys.exit(main())
