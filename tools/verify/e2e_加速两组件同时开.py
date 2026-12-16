import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
"""两个加速组件同时开分片转发：验证共享入口、按域名分流、互不影响。"""
import time
import tkinter as tk
import urllib.request

from modules import net_accel

HOSTS = net_accel.HOSTS_PATH
with open(HOSTS, "r", encoding="utf-8", errors="replace") as handle:
    ORIGINAL = handle.read()

root = tk.Tk()
root.withdraw()
code = 1


def pump(seconds):
    end = time.time() + seconds
    while time.time() < end:
        root.update()
        time.sleep(0.1)


def fetch(url, tries=3):
    """模拟浏览器行为：单次失败后重连，让转发器有机会换线路。"""
    last = None
    for attempt in range(1, tries + 1):
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                print("  第 %d 次尝试成功" % attempt)
                return resp.status, resp.read(600)
        except Exception as exc:  # noqa: BLE001
            last = exc
            print("  第 %d 次尝试失败：%s %s" % (attempt, type(exc).__name__, exc))
            time.sleep(0.6)
    raise last


github = net_accel.NetAccelManager(root, "github", net_accel.GITHUB_DOMAINS,
                                   pool=net_accel.GITHUB_IP_POOL)
steam = net_accel.NetAccelManager(root, "steam", net_accel.STEAM_DOMAINS,
                                  pool=net_accel.STEAM_IP_POOL)
try:
    # ---- 1. 两个都开转发 ----
    github.apply({"enabled": True, "mode": "relay", "refreshMinutes": 10})
    steam.apply({"enabled": True, "mode": "relay", "refreshMinutes": 10})
    pump(2.0)
    gh = github.relay_status()
    st = steam.relay_status()
    print("github relay =", gh.get("listening"), "errors =", gh.get("errors"))
    print("steam relay  =", st.get("listening"), "errors =", st.get("errors"))
    assert gh.get("listening") and st.get("listening"), "两者未同时监听"
    assert not gh.get("errors") and not st.get("errors"), "出现端口冲突错误"
    print("上游共享实例数 =", net_accel.relay_hub().relay_count())
    net_accel.relay_hub().log = lambda *a: print("[hub]", *a, flush=True)

    # 等两边排序完成
    for _ in range(200):
        pump(0.5)
        if not github._running and not steam._running and github.last_mapping \
                and steam.last_mapping:
            break

    hosts_block = net_accel.read_hosts()
    print("github 条目 =", len(net_accel.accel_status("github")),
          "steam 条目 =", len(net_accel.accel_status("steam")))

    status, body = fetch("https://github.com/")
    print("GET github ->", status, b"github" in body.lower() or b"GitHub" in body)
    assert status == 200

    status, body = fetch("https://store.steampowered.com/")
    print("GET steam store ->", status, b"Steam" in body)
    assert status == 200

    # ---- 2. 只关 steam，github 必须照常 ----
    steam.stop()
    pump(0.8)
    print("关掉 steam 后：steam listening =", steam.relay_status().get("listening"),
          "github listening =", github.relay_status().get("listening"))
    assert github.relay_status().get("listening") == [22, 80, 443, 9418], \
        "停掉 steam 影响了 github"
    status, _ = fetch("https://github.com/")
    print("关掉 steam 后 GET github ->", status)
    assert status == 200
    print("steam 条目已清 =", len(net_accel.accel_status("steam")) == 0)

    # ---- 3. steam 再开回来，共享入口复用、不报冲突 ----
    steam.apply({"enabled": True, "mode": "relay", "refreshMinutes": 10})
    pump(1.5)
    print("steam 重新开启 listening =", steam.relay_status().get("listening"),
          "errors =", steam.relay_status().get("errors"))
    assert steam.relay_status().get("listening") == [80, 443]
    status, _ = fetch("https://store.steampowered.com/")
    print("重开 steam 后 GET store ->", status)
    assert status == 200
    code = 0
finally:
    for manager in (github, steam):
        try:
            manager.stop()
        except Exception:  # noqa: BLE001
            pass
    pump(0.6)
    with open(HOSTS, "w", encoding="utf-8", newline="\r\n") as handle:
        handle.write(ORIGINAL)
    net_accel.flush_dns()
    print("停止后端口 =", net_accel.relay_hub().relay_count(),
          "hosts 残留 =", "WildCodeToolbox" in net_accel.read_hosts())
    root.destroy()

raise SystemExit(code)
