# -*- coding: utf-8 -*-
"""文件站组件：在工具箱进程内跑 HTTP 服务，配置与缩略图放 %APPDATA%\\WildCodeToolbox\\data\\file_station。"""

import base64
import copy
import importlib
import os
import sys
import threading
from pathlib import Path

_PLUGIN_DIR = Path(__file__).resolve().parent
_INSTANCE = None
_LOCK = threading.RLock()


def _fstation(name):
    if str(_PLUGIN_DIR) not in sys.path:
        sys.path.insert(0, str(_PLUGIN_DIR))
    return importlib.import_module("fstation." + name)


def _data_dir():
    from modules import settings
    path = os.path.join(settings.CONFIG_DIR, "data", "file_station")
    os.makedirs(path, exist_ok=True)
    return path


def _as_port(value, fallback=8898):
    try:
        port = int(value)
    except (TypeError, ValueError):
        return fallback
    return port if 1024 <= port <= 65535 else fallback


def _qr_data_url(text):
    try:
        qrcodegen = _fstation("qrcodegen")
        qr = qrcodegen.QrCode.encode_text(str(text), qrcodegen.QrCode.Ecc.MEDIUM)
        n = qr.get_size()
        cell = 4
        border = 2
        size = (n + border * 2) * cell
        parts = []
        for y in range(n):
            for x in range(n):
                if qr.get_module(x, y):
                    parts.append('M%d,%dh%dv%dh-%dz' % (
                        (x + border) * cell, (y + border) * cell, cell, cell, cell))
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" width="%d" height="%d">'
               '<rect width="100%%" height="100%%" fill="#ffffff"/>'
               '<path d="%s" fill="#101820"/></svg>' % (size, size, size, size, "".join(parts)))
        return "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii")
    except Exception:  # noqa: BLE001
        return ""


class FileStationManager(object):
    def __init__(self):
        self.section = {}
        self.config = None
        self.state = None
        self.controller = None
        self.tunnel = {"running": False, "pid": 0, "publicUrl": ""}
        self.last_error = ""

    @property
    def data_dir(self):
        return Path(_data_dir())

    @property
    def tunnel_pid_file(self):
        return self.data_dir / "run" / "tunnel.pid"

    def _ensure(self, port=None):
        if self.config is None:
            cfg_mod = _fstation("config")
            self.config = cfg_mod.Config(str(self.data_dir))
            if port is not None:
                try:
                    self.config.set_port(_as_port(port))
                except Exception:  # noqa: BLE001
                    pass
        if self.state is None:
            srv = _fstation("server")
            self.state = srv.AppState(self.config)
            self.controller = srv.ServerController(self.state)
        return self.config

    def _refresh_tunnel(self):
        from modules import tunnel_runner
        section = self.section or {}
        self.tunnel = tunnel_runner.status(self.tunnel_pid_file, section.get("publicUrl", ""))

    def _start_tunnel_if_needed(self):
        section = self.section or {}
        if not section.get("remoteEnabled"):
            return
        if not self.controller or not self.controller.is_running:
            return
        from modules import tunnel_runner
        ok, msg = tunnel_runner.start(
            section.get("tunnelExe", ""), section.get("tunnelConfigDir", ""),
            section.get("tunnelName", "fstation"), self.config.port,
            self.data_dir / "logs", self.tunnel_pid_file,
        )
        if not ok:
            self.last_error = "外网隧道启动失败：%s" % msg

    # ---- 生命周期 ----
    def apply(self, section):
        with _LOCK:
            self.section = copy.deepcopy(dict(section or {}))
            port = _as_port(self.section.get("port"))
            self._ensure(port)
            enabled = bool(self.section.get("enabled"))
            running = bool(self.controller is not None and self.controller.is_running)
            if enabled:
                if not running or self.config.port != port:
                    if self.tunnel_pid_file.is_file():
                        from modules import tunnel_runner
                        tunnel_runner.stop(self.tunnel_pid_file)
                    self.start(port)
                if bool(self.section.get("remoteEnabled")) and self.controller.is_running:
                    self._start_tunnel_if_needed()
            elif running:
                self.stop()
            if not bool(self.section.get("remoteEnabled")) and self.tunnel_pid_file.is_file():
                from modules import tunnel_runner
                tunnel_runner.stop(self.tunnel_pid_file)
            self._refresh_tunnel()
            return self.status_line()

    def start(self, port=None):
        with _LOCK:
            port = _as_port(port if port is not None else (self.section or {}).get("port"))
            self._ensure(port)
            was_running = bool(self.controller.is_running)
            old_port = self.config.port
            if was_running and old_port == port:
                return True, "服务已在运行"
            if was_running:
                self.controller.stop()
            try:
                self.config.set_port(port)
            except Exception as exc:  # noqa: BLE001
                self.last_error = str(exc)
                return False, self.last_error
            try:
                self.state.thumb_dir.mkdir(parents=True, exist_ok=True)
            except OSError:
                pass
            try:
                chosen = self.controller.start()
            except Exception as exc:  # noqa: BLE001
                self.last_error = str(exc)
                return False, self.last_error
            self.last_error = ""
            self._start_tunnel_if_needed()
            self._refresh_tunnel()
            return True, "服务已启动，端口 %d" % chosen

    def stop(self):
        with _LOCK:
            if self.controller is not None:
                try:
                    self.controller.stop()
                except Exception:  # noqa: BLE001
                    pass
            if self.tunnel_pid_file.is_file():
                from modules import tunnel_runner
                tunnel_runner.stop(self.tunnel_pid_file)
            self.tunnel = {"running": False, "pid": 0, "publicUrl": (self.section or {}).get("publicUrl", "")}
            return True

    # ---- 配置 ----
    def add_folder(self, path, name=None, writable=False):
        with _LOCK:
            self._ensure()
            folder = self.config.add_folder(path, name, writable=writable)
            return folder

    def remove_folder(self, fid):
        with _LOCK:
            self._ensure()
            return self.config.remove_folder(fid)

    def rename_folder(self, fid, name):
        with _LOCK:
            self._ensure()
            return self.config.rename_folder(fid, name)

    def set_folder_writable(self, fid, writable):
        with _LOCK:
            self._ensure()
            return self.config.set_folder_writable(fid, bool(writable))

    def set_access_code(self, code):
        with _LOCK:
            self._ensure()
            return self.config.set_access_code(code)

    def set_allow_root(self, enabled):
        with _LOCK:
            self._ensure()
            return self.config.set_allow_root(bool(enabled))

    def set_default_dest(self, path):
        with _LOCK:
            self._ensure()
            return self.config.set_default_dest(path)

    def update_options(self, access_code=None, allow_root=None, default_dest=None):
        with _LOCK:
            self._ensure()
            old_code = self.config.access_code
            self.config.update_options(access_code=access_code, allow_root=allow_root,
                                       default_dest=default_dest)
            if self.config.access_code != old_code and self.state is not None:
                try:
                    self.state.clear_sessions()
                except Exception:  # noqa: BLE001
                    pass
            return self.config.snapshot()

    def status_line(self):
        section = self.section or {}
        if not section.get("enabled"):
            return "已停用（开关已关闭）"
        port = self.config.port if self.config is not None else _as_port(section.get("port"))
        running = bool(self.controller is not None and self.controller.is_running)
        count = len(self.config.list_folders()) if self.config is not None else 0
        if not running:
            return "已启用 · 服务未启动"
        scope = "整机可浏览" if (self.config is not None and self.config.allow_root) else "仅共享文件夹"
        if not count:
            return "运行中 · 端口 %d · %s · 还没添加共享文件夹" % (port, scope)
        return "运行中 · 端口 %d · %s · %d 个共享文件夹" % (port, scope, count)

    def snapshot(self):
        with _LOCK:
            section = self.section or {}
            try:
                self._ensure()
            except Exception as exc:  # noqa: BLE001
                return {"ok": False, "reason": str(exc), "running": False}
            self._refresh_tunnel()
            port = self.config.port
            running = bool(self.controller is not None and self.controller.is_running)
            urls = _fstation("server").lan_urls(port) if running else []
            local_url = "http://127.0.0.1:%d/" % port
            current = urls[0] if urls else local_url
            folders = []
            try:
                packed = {item["id"]: item for item in self.config.list_folders()}
                if running:
                    for item in self.state.all_folder_summaries():
                        base = packed.get(item["id"], {})
                        folders.append({
                            "id": item["id"], "name": item["name"],
                            "path": base.get("path", ""), "exists": item.get("exists"),
                            "count": item.get("count"),
                            "writable": bool(base.get("writable", False)),
                        })
                else:
                    for fid, base in packed.items():
                        folders.append({
                            "id": fid, "name": base.get("name", ""),
                            "path": base.get("path", ""),
                            "exists": os.path.isdir(base.get("path", "")),
                            "count": None,
                            "writable": bool(base.get("writable", False)),
                        })
            except Exception:  # noqa: BLE001
                folders = []
            history = []
            try:
                for row in self.state.db.history(12):
                    history.append({
                        "id": row["id"],
                        "name": row["saved_name"] or row["original_name"],
                        "originalName": row["original_name"],
                        "size": row["size"],
                        "status": row["status"],
                        "path": row["saved_path"] or "",
                        "time": row["completed_at"] or row["created_at"],
                        "device": row["device_name"] or "",
                    })
            except Exception:  # noqa: BLE001
                history = []
            qr = _qr_data_url(current) if (running and urls) else ""
            return {
                "ok": True,
                "running": running,
                "port": port,
                "localUrl": local_url,
                "urls": urls,
                "currentUrl": current,
                "qr": qr,
                "folders": folders,
                "accessCode": self.config.access_code,
                "publicUrl": str(section.get("publicUrl") or ""),
                "allowRoot": bool(self.config.allow_root),
                "defaultDest": self.config.default_dest,
                "defaultDestExists": os.path.isdir(self.config.default_dest),
                "uploadTargets": self.config.upload_targets(),
                "history": history,
                "error": self.last_error,
                "tunnel": dict(self.tunnel),
            }

    def request_firewall(self):
        with _LOCK:
            self._ensure()
            netinfo = _fstation("netinfo")
            port = int(self.config.port)
            ok, msg = netinfo.add_firewall_rule(port)
            return {"ok": bool(ok), "reason": msg, "snapshot": self.snapshot()}

    def tunnel_action(self, action):
        from modules import tunnel_runner
        with _LOCK:
            section = self.section or {}
            if action == "stop":
                tunnel_runner.stop(self.tunnel_pid_file)
                self._refresh_tunnel()
                return {"ok": True, "reason": "外网隧道已停止", "snapshot": self.snapshot()}
            if action == "start":
                if not section.get("remoteEnabled"):
                    return {"ok": False, "reason": "先在「外网访问」里开启外网访问开关并保存", "snapshot": self.snapshot()}
                if not self.controller or not self.controller.is_running:
                    return {"ok": False, "reason": "先启动本地服务，再开外网隧道", "snapshot": self.snapshot()}
                if not section.get("tunnelExe") or not section.get("tunnelConfigDir"):
                    return {"ok": False, "reason": "还没有导入外网配置（cloudflared 与隧道凭据）", "snapshot": self.snapshot()}
                ok, msg = tunnel_runner.start(
                    section.get("tunnelExe", ""), section.get("tunnelConfigDir", ""),
                    section.get("tunnelName", "fstation"), self.config.port,
                    self.data_dir / "logs", self.tunnel_pid_file,
                )
                self._refresh_tunnel()
                return {"ok": bool(ok), "reason": msg, "snapshot": self.snapshot()}
            self._refresh_tunnel()
            return {"ok": True, "snapshot": self.snapshot()}


def create(root, hooks):
    global _INSTANCE
    if _INSTANCE is None:
        _INSTANCE = FileStationManager()
    return _INSTANCE