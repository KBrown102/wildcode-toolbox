# -*- coding: utf-8 -*-
"""声明了 webApp 的组件：独立窗直接跑 WebView2 外壳，不开 Tk 配置页。

和 main.py --app 的关系：
    manifest.webApp = false  ->  gui/single_app.py（Tk 的 plugin_page）
    manifest.webApp = true   ->  这里（同一个外壳，solo 模式）

窗口标题、页头品牌位都由 webui/app.py 的 solo 模式写成「组件名 · WildCode 工具箱」，
拆出去单独发也有来路。
"""

import ctypes
import os
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from modules import plugins_host  # noqa: E402
from modules.single_instance import SingleInstance  # noqa: E402


def _message(title, text):
    try:
        ctypes.windll.user32.MessageBoxW(None, text, title, 0x10)
    except Exception:  # noqa: BLE001
        pass


def run(plugin_id):
    plugin_id = (plugin_id or "").strip()
    plugin = plugins_host.get(plugin_id)
    if plugin is None:
        _message("找不到组件", "没有这个组件：%s" % plugin_id)
        return 2

    # 每个组件自己一套单实例锁：文件夹开着，主外壳照样能开
    instance = SingleInstance(app_id="WildCodeToolbox.App.%s" % plugin.id)
    if not instance.acquire(timeout=0.0):
        if instance.poke_existing():
            return 0
        if not instance.acquire(timeout=3.0):
            _message("%s 已经在跑" % plugin.name,
                     "同一个组件只留一个窗口，去任务栏找找它。")
            return 0

    try:
        from webui import app as shell
        return shell.main(solo_app=plugin.id)
    finally:
        instance.release()
