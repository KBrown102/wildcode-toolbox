"""本机局域网地址与 Windows 防火墙放行。"""

from __future__ import annotations

import ctypes
import ipaddress
import os
import socket
import subprocess
import sys


def _add_private(ip: str, out: list[str]) -> None:
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return
    if (
        addr.version == 4
        and addr.is_private
        and not addr.is_loopback
        and not addr.is_link_local
        and not addr.is_unspecified
    ):
        if ip not in out:
            out.append(ip)


def private_ipv4_addresses() -> list[str]:
    """返回本机可能可供手机访问的私有 IPv4，默认路由出口排最前。"""
    ips: list[str] = []
    for target in (("10.255.255.255", 1), ("192.168.1.1", 80), ("8.8.8.8", 80)):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.settimeout(0.2)
            sock.connect(target)
            _add_private(sock.getsockname()[0], ips)
        except OSError:
            pass
        finally:
            sock.close()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            _add_private(info[4][0], ips)
    except OSError:
        pass
    return ips


def firewall_rule_name(port: int) -> str:
    return f"文件站 TCP {int(port)}"


def firewall_add_command(port: int) -> str:
    """给 netsh 的参数（不含可执行文件）。"""
    name = firewall_rule_name(port)
    return (
        f'advfirewall firewall add rule name="{name}" dir=in action=allow '
        f"protocol=TCP localport={int(port)} profile=private,domain"
    )


def add_firewall_rule(port: int) -> tuple[bool, str]:
    """弹出 UAC 并添加 Windows 防火墙入站规则（仅专用/域网络）。"""
    if os.name != "nt":
        return False, "只有 Windows 需要放行防火墙"
    try:
        result = ctypes.windll.shell32.ShellExecuteW(
            None,
            "runas",
            "netsh",
            firewall_add_command(port),
            None,
            1,
        )
    except Exception as exc:  # pragma: no cover - 依赖桌面环境
        return False, f"没能发起放行：{exc}"
    if int(result) <= 32:
        return False, "已取消，或未能取得管理员权限"
    return True, f"已请求在 Windows 防火墙中放行 TCP {int(port)}（专用/域网络）。"


def add_firewall_rule_direct(port: int) -> tuple[bool, str]:
    """不弹 UAC，直接调用 netsh；已经有管理员权限时使用。"""
    try:
        proc = subprocess.run(
            ["netsh", *firewall_add_command(port).split(" ")],
            capture_output=True,
            text=True,
            encoding="mbcs",
            errors="replace",
            timeout=20,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception as exc:
        return False, str(exc)
    if proc.returncode == 0:
        return True, f"已放行 TCP {int(port)}"
    detail = (proc.stderr or proc.stdout or "").strip()
    return False, detail or f"netsh 返回 {proc.returncode}"


if __name__ == "__main__":  # pragma: no cover
    print("局域网地址：", private_ipv4_addresses())
    print("防火墙命令：netsh " + firewall_add_command(8899))
    if sys.platform == "win32":
        pass