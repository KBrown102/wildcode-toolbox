# -*- coding: utf-8 -*-
"""验证「443 被 FastGithub 占用 → 提示 → 强关 → 本工具接管」这条链路。

本机没装/没跑 FastGithub，所以用一个进程名叫 FastGithub.UI.exe 的替身去占 443，
跑完自动清掉替身，不动真实 FastGithub。

用法：python tools\\verify\\e2e_接管FastGithub.py
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from modules import net_accel  # noqa: E402

HOSTS = r"C:\Windows\System32\drivers\etc\hosts"
PYTHON = sys.executable
STANDIN_CODE = (
    "import socket, time\n"
    "s = socket.socket()\n"
    "s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)\n"
    "s.bind(('127.0.0.1', 443))\n"
    "s.listen(8)\n"
    "time.sleep(600)\n"
)


def main():
    import tkinter as tk

    workdir = os.path.join(tempfile.gettempdir(), "fastgithub_standin")
    if os.path.isdir(workdir):
        shutil.rmtree(workdir, ignore_errors=True)
    os.makedirs(workdir)
    standin = os.path.join(workdir, "FastGithub.UI.exe")
    shutil.copy2(PYTHON, standin)

    code = 1
    proc = None
    root = None
    try:
        proc = subprocess.Popen([standin, "-c", STANDIN_CODE],
                                cwd=workdir,
                                stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
        time.sleep(1.5)
        owner = net_accel.port_owner(443)
        print("替身进程 PID =", proc.pid)
        print("port_owner(443) =", owner)
        pids = net_accel.fastgithub_pids()
        print("fastgithub_pids() =", pids)
        assert owner[0] == proc.pid, "443 占用者识别错误：%s" % (owner,)
        assert any(item[0] == proc.pid for item in pids), "进程名没被认成 FastGithub"

        root = tk.Tk()
        root.withdraw()
        with open(HOSTS, "r", encoding="utf-8") as handle:
            original = handle.read()

        manager = net_accel.NetAccelManager(root, "github", net_accel.GITHUB_DOMAINS,
                                            pool=net_accel.GITHUB_IP_POOL)
        manager.apply({"enabled": True, "mode": "ca", "refreshMinutes": 10})
        time.sleep(1.0)
        print("接管前 relay_error =", manager.relay_error)
        assert manager.relay_error and "FastGithub" in manager.relay_error, \
            "占用 443 时没给出 FastGithub 提示：%s" % manager.relay_error

        ok, text = net_accel.take_over_fastgithub()
        print("take_over_fastgithub ->", ok, text)
        assert ok, "强关失败：%s" % text

        manager.apply({"enabled": True, "mode": "ca", "refreshMinutes": 10})
        time.sleep(1.0)
        status = manager.relay_status()
        print("接管后 listening =", status.get("listening"), "errors =", status.get("errors"))
        assert 443 in (status.get("listening") or []), "接管后仍没拿到 443"

        manager.stop()
        time.sleep(0.5)
        with open(HOSTS, "w", encoding="utf-8", newline="\r\n") as handle:
            handle.write(original)
        net_accel.flush_dns()
        print("收尾 hosts 残留 =", "WildCodeToolbox" in net_accel.read_hosts())
        code = 0
    finally:
        if proc is not None and proc.poll() is None:
            proc.kill()
        if root is not None:
            try:
                root.destroy()
            except tk.TclError:
                pass
        shutil.rmtree(workdir, ignore_errors=True)
        print("替身目录已清理 =", not os.path.isdir(workdir))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
