# -*- coding: utf-8 -*-
"""P1 主题包整套套用回归脚本（离线实例化 Api，不弹窗口）。

校验：
    1. settings_get 下发 themes 清单与 themePack
    2. apply_theme_pack 整套套配色 + 内置背景 + 压暗，bgImage 落 theme://<id>
    3. 切换到另一套；非法包被拒
    4. 内置背景落地 _bg.jpg
跑完自动还原测试前的 app 配置。

用法：
    py -3.12 tools/regress_theme_pack.py
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "webui"))
sys.path.insert(0, ROOT)

import app  # noqa: E402

settings = app.settings


def main():
    # 备份配置文件原始文本，跑完原样还原（避免补默认值带来的残留键）
    cfg_path = settings.CONFIG_PATH
    backup = None
    if os.path.isfile(cfg_path):
        with open(cfg_path, "r", encoding="utf-8") as handle:
            backup = handle.read()

    api = app.Api()

    # 1. 读取设置
    g = api.settings_get()
    print("[1] themes:", [t["id"] for t in g["themes"]])
    print("[1] themePack:", g["themePack"], "| theme:", g["theme"],
          "| bgKind:", g["bgKind"], "| bgUrl:", g["bgUrl"])
    assert [t["id"] for t in g["themes"]] == ["rock", "sea", "pine", "sand", "paper"], "主题清单不符"

    # 2. 套 pine
    r = api.apply_theme_pack("pine")
    cur = settings.load_config().get("app", {})
    jpg = os.path.join(app.RUNTIME_DIR, "_bg.jpg")
    print("[2] apply pine:", r["ok"], "| pack:", r.get("themePack"),
          "| kind:", r.get("bgKind"), "| url:", r.get("bgUrl"))
    print("[2] cfg bgImage:", cur.get("bgImage"), "| bgFit:", cur.get("bgFit"),
          "| bgDim:", cur.get("bgDim"), "| _bg.jpg:", os.path.isfile(jpg))
    assert r["ok"] is True
    assert cur.get("bgImage") == "theme://pine"
    assert os.path.isfile(jpg), "内置背景未落地"

    # 3. 切 paper
    r2 = api.apply_theme_pack("paper")
    cur2 = settings.load_config().get("app", {})
    print("[3] apply paper:", r2["ok"], "| pack:", r2.get("themePack"),
          "| kind:", r2.get("bgKind"), "| url:", r2.get("bgUrl"))
    assert r2["ok"] is True
    assert cur2.get("bgImage") == "theme://paper"

    # 3b. 旧版 id 兼容：clay 自动落到 sand
    r_old = api.apply_theme_pack("clay")
    cur_old = settings.load_config().get("app", {})
    print("[3b] apply legacy clay:", r_old["ok"], "| pack:", r_old.get("themePack"))
    assert r_old["ok"] is True and r_old.get("themePack") == "sand"
    assert cur_old.get("bgImage") == "theme://sand"

    # 4. 非法包
    r3 = api.apply_theme_pack("nope")
    print("[4] apply nope:", r3["ok"], "| reason:", r3.get("reason"))
    assert r3["ok"] is False

    # 还原原始配置文件
    if backup is not None:
        with open(cfg_path, "w", encoding="utf-8") as handle:
            handle.write(backup)
    elif os.path.isfile(cfg_path):
        os.remove(cfg_path)
    app.ensure_background()
    restored = settings.load_config().get("app", {})
    print("[restore] bgImage:", restored.get("bgImage"),
          "| theme:", restored.get("theme"), "| themePack:", restored.get("themePack"))
    print("ALL OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
