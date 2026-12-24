# -*- coding: utf-8 -*-
"""程序标识：标题、版本号、更新源。

版本号只在这里写一处，标题栏、托盘提示、更新检查、安装包都从
`__version__` 取；打包时的 exe 文件版本仍由 tools/version_info.txt 决定，
两者要一起改（tools/bump_version.py 会同时改）。
"""

APP_TITLE = "WildCode 工具箱"
__version__ = "3.10.0.0"
APP_VERSION = "v%s" % ".".join(__version__.split(".")[:2])  # v2.9
APP_ID = "WildCodeToolbox"
PUBLISHER = "WildCode"
APP_URL = "https://github.com/"
# 内置更新源，界面上不再让人填；换仓库只改这一行
DEFAULT_UPDATE_REPO = "KBrown102/wildcode-toolbox"
UPDATE_URL = "https://github.com/%s/releases"


def version_tuple(text=None):
    """把 "2.9.0.0" / "v2.9.1" 解析成元组，解析不了的段按 0 处理。"""
    source = (text or __version__).strip().lstrip("vV")
    parts = []
    for chunk in source.replace("-", ".").replace("_", ".").split("."):
        digits = ""
        for char in chunk:
            if char.isdigit():
                digits += char
            else:
                break
        parts.append(int(digits) if digits else 0)
    return tuple(parts) if parts else (0,)


def version_text():
    """展示用版本（四段）。"""
    return ".".join(str(part) for part in version_tuple(__version__))
