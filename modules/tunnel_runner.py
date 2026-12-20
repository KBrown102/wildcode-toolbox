# -*- coding: utf-8 -*-
"""Cloudflare Tunnel 通用控制器：给「局域网同步」「文件站」这类本机 HTTP 服务挂外网入口。

只管 cloudflared 这个外部进程的启停与状态，业务服务本身跑在 toolbox 进程里。
隧道凭据不放进程序目录：导入时复制到 %APPDATA%\\WildCodeToolbox\\data\\tunnels\\<id>\\cloudflared。
"""

import ctypes
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

_WIN = os.name == "nt"


def _pid_alive(pid):
    if pid <= 0:
        return False
    if not _WIN:
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    handle = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not handle:
        return False
    try:
        buf = ctypes.create_unicode_buffer(520)
        size = ctypes.c_ulong(len(buf))
        if ctypes.windll.kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return Path(buf.value).name.lower() in ("cloudflared.exe", "cloudflared")
        return False
    except Exception:  # noqa: BLE001
        return False
    finally:
        ctypes.windll.kernel32.CloseHandle(handle)


def _read_pid(pid_file):
    try:
        return int(Path(pid_file).read_text(encoding="utf-8").strip().split()[0])
    except (OSError, ValueError, IndexError):
        return 0


def _alive_pid(pid_file):
    pid = _read_pid(pid_file)
    if pid and _pid_alive(pid):
        return pid
    if pid:
        try:
            Path(pid_file).unlink()
        except OSError:
            pass
    return 0


def _tail(path, limit=400):
    try:
        data = Path(path).read_bytes()
    except OSError:
        return ""
    text = data[-limit:].decode("utf-8", errors="replace").strip()
    return text.replace("\r", " ").replace("\n", " ")


def status(pid_file, public_url=""):
    pid = _alive_pid(pid_file)
    return {"running": bool(pid), "pid": pid or 0, "publicUrl": public_url or ""}


def stop(pid_file):
    pid = _alive_pid(pid_file)
    if not pid:
        return False
    if _WIN:
        try:
            subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW, check=False, timeout=10,
            )
        except Exception:  # noqa: BLE001
            pass
    else:
        try:
            os.kill(pid, 15)
        except OSError:
            pass
    for _ in range(20):
        if not _pid_alive(pid):
            break
        time.sleep(0.1)
    try:
        Path(pid_file).unlink()
    except OSError:
        pass
    return True


def _runtime_config(config_dir, port):
    """复制一份 config.yml，把回源端口改成本机服务实际端口，凭据路径改成绝对路径。"""
    cfg_dir = Path(config_dir)
    source = cfg_dir / "config.yml"
    if not source.is_file():
        # 导入时可能把 config.yml 放在上一级
        alt = cfg_dir.parent / "config.yml"
        if alt.is_file():
            source = alt
        else:
            raise RuntimeError("找不到隧道配置 config.yml：%s" % source)
    text = source.read_text(encoding="utf-8")

    def _abs_cred(match):
        raw = match.group(2).strip().strip("\"'")
        p = Path(raw)
        if not p.is_absolute():
            p = (source.parent / p)
        if not p.is_file():
            cand = source.parent / Path(raw).name
            if cand.is_file():
                p = cand
        return match.group(1) + str(p).replace("\\", "/")

    text = re.sub(r"(?m)^(\s*credentials-file:\s*)(.+)$", _abs_cred, text)
    text = re.sub(r"service:\s*https?://(?:127\.0\.0\.1|localhost):\d+",
                  "service: http://127.0.0.1:%d" % int(port), text)
    runtime = cfg_dir / "config.toolbox.yml"
    runtime.write_text(text, encoding="utf-8", newline="\n")
    return runtime


def start(tunnel_exe, config_dir, tunnel_name, port, log_dir, pid_file, wait_seconds=22.0):
    if not tunnel_exe or not Path(tunnel_exe).is_file():
        return False, "缺少 cloudflared.exe，请先导入外网配置或填写路径"
    if not config_dir or not Path(config_dir).is_dir():
        return False, "缺少隧道配置目录，请先导入外网配置或填写目录"
    existing = _alive_pid(pid_file)
    if existing:
        return True, "外网隧道已经在运行（PID %d）" % existing
    try:
        runtime = _runtime_config(config_dir, port)
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)
    log_dir = Path(log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)
    out_log = log_dir / "tunnel.out.log"
    err_log = log_dir / "tunnel.err.log"
    offset = err_log.stat().st_size if err_log.is_file() else 0
    cmd = [str(tunnel_exe), "--no-autoupdate", "--config", str(runtime),
           "tunnel", "run", str(tunnel_name or "")]
    kwargs = {
        "cwd": str(Path(config_dir)),
        "stdin": subprocess.DEVNULL,
        "stdout": open(out_log, "ab", buffering=0),
        "stderr": open(err_log, "ab", buffering=0),
        "close_fds": True,
    }
    if _WIN:
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
    try:
        proc = subprocess.Popen(cmd, **kwargs)
    except Exception as exc:  # noqa: BLE001
        return False, "启动 cloudflared 失败：%s" % exc
    finally:
        try:
            kwargs["stdout"].close()
        except Exception:  # noqa: BLE001
            pass
        try:
            kwargs["stderr"].close()
        except Exception:  # noqa: BLE001
            pass
    pid_file = Path(pid_file)
    pid_file.parent.mkdir(parents=True, exist_ok=True)
    pid_file.write_text(str(proc.pid), encoding="utf-8")
    deadline = time.time() + wait_seconds
    while time.time() < deadline:
        if proc.poll() is not None:
            break
        try:
            with open(err_log, "rb") as handle:
                handle.seek(offset)
                chunk = handle.read().decode("utf-8", errors="replace")
            if "Registered tunnel connection" in chunk:
                return True, "外网隧道已连接"
        except OSError:
            pass
        time.sleep(0.4)
    tail = _tail(err_log)
    if proc.poll() is not None:
        try:
            pid_file.unlink()
        except OSError:
            pass
        return False, "cloudflared 已退出" + ("：%s" % tail[-200:] if tail else "")
    stop(pid_file)
    return False, "等待 Cloudflare 隧道连接超时" + ("：%s" % tail[-160:] if tail else "")


def import_remote(source_remote_dir, dest_dir, public_url="", tunnel_name=""):
    """从旧版独立程序的 remote 目录导入隧道凭据与配置。

    只复制 cloudflared 配置/凭据到工具箱数据目录；cloudflared.exe 记录原路径，
    不复制 56MB 二进制。返回写入插件配置的字段。
    """
    src = Path(source_remote_dir)
    if not (src / "cloudflared" / "config.yml").is_file():
        raise RuntimeError("这个目录里没有 cloudflared\\config.yml：%s" % src)
    dst = Path(dest_dir) / "cloudflared"
    if dst.exists():
        shutil.rmtree(dst, ignore_errors=True)
    shutil.copytree(src / "cloudflared", dst)
    # config.yml 里的 credentials-file 改成本地副本路径
    cfg_path = dst / "config.yml"
    text = cfg_path.read_text(encoding="utf-8")
    raw_cred = ""
    match = re.search(r"(?m)^\s*credentials-file:\s*(.+)$", text)
    if match:
        raw_cred = match.group(1).strip().strip("\"'")
    cred_name = Path(raw_cred).name if raw_cred else ""
    if cred_name and not (dst / cred_name).is_file():
        # 凭据文件不在 cloudflared 目录时，从旧目录原位置补一份
        old_cred = Path(raw_cred)
        if old_cred.is_absolute() and old_cred.is_file():
            shutil.copy2(old_cred, dst / old_cred.name)
    if cred_name and (dst / cred_name).is_file():
        target = str((dst / cred_name).resolve()).replace("\\", "/")
        text = re.sub(r"(?m)^(\s*credentials-file:\s*).+$",
                      lambda m: m.group(1) + target, text)
    # 统一成 Unix 换行，避免 cloudflared 在某些版本里读错
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    cfg_path.write_text(text, encoding="utf-8", newline="\n")

    exe = src / "bin" / "cloudflared.exe"
    url = public_url
    name = tunnel_name
    try:
        import json
        meta = json.loads((src / "config.json").read_text(encoding="utf-8"))
        url = url or str(meta.get("public_url") or "")
        name = name or str(meta.get("tunnel_name") or "")
    except (OSError, ValueError, TypeError):
        pass
    if url and not url.endswith("/"):
        url += "/"
    return {
        "tunnelExe": str(exe) if exe.is_file() else "",
        "tunnelConfigDir": str(dst),
        "tunnelName": name,
        "publicUrl": url,
    }