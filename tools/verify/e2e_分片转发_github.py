import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
"""分片转发模式端到端验证：真开 443 → 真发请求 → 真还原。"""
import ctypes
import os
import time
import tkinter as tk
import urllib.request

from modules import net_accel, settings

HOSTS = net_accel.HOSTS_PATH
with open(HOSTS, "r", encoding="utf-8", errors="replace") as handle:
    ORIGINAL_HOSTS = handle.read()

print("admin =", bool(ctypes.windll.shell32.IsUserAnAdmin()))

root = tk.Tk()
root.withdraw()
mgr = net_accel.NetAccelManager(root, "github", net_accel.GITHUB_DOMAINS,
                                pool=net_accel.GITHUB_IP_POOL)

code = 1
try:
    mgr.apply({"enabled": True, "mode": "relay", "refreshMinutes": 10})
    for _ in range(20):
        root.update()
        time.sleep(0.1)

    status = mgr.relay_status()
    print("relay listening =", status.get("listening"), "errors =", status.get("errors"))
    assert 443 in status.get("listening", []), "443 未监听"

    entries = net_accel.accel_status("github")
    print("hosts 条目数 =", len(entries), "首条 =", entries[0] if entries else None)
    assert entries and all(e.endswith("-> 127.0.0.1") for e in entries), "hosts 未指向本机"

    for _ in range(40):
        root.update()
        time.sleep(0.5)
        if mgr.last_mapping:
            break
    print("已排序域名 =", len(mgr.last_mapping), "失败域名 =", len(mgr.last_failed))
    sample = [(d, v[:2]) for d, v in list(mgr.last_mapping.items())[:3]]
    print("样例 =", sample)

    req = urllib.request.Request("https://github.com/",
                                 headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=12) as resp:
        body = resp.read(400)
        print("GET github.com ->", resp.status, body[:70])
        assert resp.status == 200

    req2 = urllib.request.Request(
        "https://raw.githubusercontent.com/github/gitignore/main/Python.gitignore",
        headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req2, timeout=12) as resp:
        data = resp.read(80)
        print("GET raw.githubusercontent ->", resp.status, data[:40])
        assert resp.status == 200
    code = 0
finally:
    try:
        mgr.stop()
    except Exception:  # noqa: BLE001
        pass
    for _ in range(10):
        root.update()
        time.sleep(0.05)
    print("停止后 listening =", mgr.relay_status().get("listening"),
          "hosts 条目 =", len(net_accel.accel_status("github")))
    with open(HOSTS, "w", encoding="utf-8", newline="\r\n") as handle:
        handle.write(ORIGINAL_HOSTS)
    net_accel.flush_dns()
    print("hosts 已还原，管理员块残留 =",
          "WildCodeToolbox" in open(HOSTS, encoding="utf-8", errors="replace").read())
    root.destroy()

raise SystemExit(code)
