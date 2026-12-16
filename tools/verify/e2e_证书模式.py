# -*- coding: utf-8 -*-
"""证书模式端到端：本机 CA 签域名证书 + 上游不带 SNI，看浏览器能不能真打开。

客户端侧用 CA 证书文件当信任根（等价于根证书已装进系统），
不改系统证书库，也不装根证书，所以能反复跑。
用法：python tools\\verify\\e2e_证书模式.py [github|steam]
"""
import os
import ssl
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from modules import net_accel  # noqa: E402

HOSTS = r"C:\Windows\System32\drivers\etc\hosts"

TARGETS = {
    "github": {
        "name": "github",
        "domains": net_accel.GITHUB_DOMAINS,
        "pool": net_accel.GITHUB_IP_POOL,
        "urls": ["https://github.com/",
                 "https://api.github.com/",
                 "https://raw.githubusercontent.com/github/gitignore/main/Python.gitignore"],
    },
    "steam": {
        "name": "steam",
        "domains": net_accel.STEAM_DOMAINS,
        "pool": net_accel.STEAM_IP_POOL,
        "urls": ["https://store.steampowered.com/",
                 "https://steamcommunity.com/"],
    },
}


def pump(root, seconds):
    end = time.time() + seconds
    while time.time() < end:
        root.update()
        time.sleep(0.1)


def fetch(url, cafile, tries=3):
    ctx = ssl.create_default_context(cafile=cafile)
    last = None
    for attempt in range(1, tries + 1):
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        try:
            with urllib.request.urlopen(req, timeout=20, context=ctx) as resp:
                body = resp.read(600)
                print("  第 %d 次尝试成功" % attempt)
                return resp.status, body
        except Exception as exc:  # noqa: BLE001
            last = exc
            print("  第 %d 次尝试失败：%s %s" % (attempt, type(exc).__name__, str(exc)[:90]))
            time.sleep(0.6)
    raise last


def main():
    import tkinter as tk

    target = (sys.argv[1] if len(sys.argv) > 1 else "github").lower()
    conf = TARGETS.get(target)
    if conf is None:
        print("未知目标：", target)
        return 2

    path, error = net_accel.ensure_ca()
    if error:
        print("生成 CA 失败：", error)
        return 2
    print("目标 =", target)
    print("CA 证书 =", path)
    print("CA 指纹 =", net_accel.ca_thumbprint())
    print("系统信任库已装 =", net_accel.ca_state()[1])

    root = tk.Tk()
    root.withdraw()
    with open(HOSTS, "r", encoding="utf-8") as handle:
        original = handle.read()

    manager = net_accel.NetAccelManager(root, conf["name"], conf["domains"],
                                        pool=conf["pool"])
    net_accel.relay_hub().log = lambda *a: print("[hub]", *a, flush=True)
    code = 1
    try:
        manager.apply({"enabled": True, "mode": "ca", "refreshMinutes": 10})
        pump(root, 2.0)
        status = manager.relay_status()
        print("relay listening =", status.get("listening"), "errors =", status.get("errors"))
        print("hosts 条目 =", len(net_accel.accel_status(conf["name"])))
        if not status.get("listening"):
            print("证书模式没起来：", manager.relay_error)
            return 1
        for _ in range(120):
            pump(root, 0.5)
            if not manager._running and manager.last_mapping:
                break
        codes = []
        for url in conf["urls"]:
            code_status, body = fetch(url, path)
            print("GET %s -> %s (%d 字节)" % (url, code_status, len(body)))
            codes.append(code_status)
        code = 0 if all(200 <= item < 400 for item in codes) else 1
    finally:
        manager.stop()
        pump(root, 0.6)
        with open(HOSTS, "w", encoding="utf-8", newline="\r\n") as handle:
            handle.write(original)
        net_accel.flush_dns()
        print("停止后端口 =", net_accel.relay_hub().relay_count(),
              "hosts 残留 =", "WildCodeToolbox" in net_accel.read_hosts())
        root.destroy()
    return code


if __name__ == "__main__":
    raise SystemExit(main())
