"""配置读写：共享文件夹（含可上传权限）、端口、访问码、整机浏览与默认上传位置。"""

from __future__ import annotations

import copy
import json
import os
import re
import secrets
import threading
import time
import uuid
from pathlib import Path
from typing import Any

APP_NAME = "文件站"
DEFAULT_PORT = 8899
MIN_PORT = 1024
MAX_PORT = 65535


def app_root() -> Path:
    return Path(__file__).resolve().parent.parent


def default_data_dir() -> Path:
    return app_root() / "data"


def default_dest_dir() -> str:
    return str((Path.home() / "Pictures" / "手机相册").resolve())


def gen_access_code() -> str:
    return f"{secrets.randbelow(1000000):06d}"


class ConfigError(ValueError):
    pass


def _clean_code(code: str) -> str:
    return re.sub(r"\s+", "", str(code or ""))


class Config:
    """线程安全的本地配置。任何改动立刻落盘。"""

    def __init__(self, data_dir: str | os.PathLike[str] | None = None):
        self.data_dir = Path(data_dir).expanduser().resolve() if data_dir else default_data_dir()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.data_dir / "config.json"
        self.lock = threading.RLock()
        self.port: int = DEFAULT_PORT
        self.access_code: str = ""
        self.allow_root: bool = True
        self.default_dest: str = default_dest_dir()
        self.folders: list[dict[str, Any]] = []
        self.load()

    # ---------- 持久化 ----------

    def load(self) -> None:
        with self.lock:
            if not self.path.exists():
                self._normalize({})
                self.save()
                return
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if not isinstance(raw, dict):
                    raise ValueError("config root is not an object")
            except Exception:
                backup = self.path.with_name(f"config.corrupt-{int(time.time())}.json")
                try:
                    os.replace(self.path, backup)
                except OSError:
                    pass
                self._normalize({})
                self.save()
                return
            changed = self._normalize(raw)
            if changed:
                self.save()

    def _normalize(self, raw: dict[str, Any]) -> bool:
        changed = False
        port = raw.get("port", DEFAULT_PORT)
        try:
            port = int(port)
        except (TypeError, ValueError):
            port = DEFAULT_PORT
        self.port = port if MIN_PORT <= port <= MAX_PORT else DEFAULT_PORT

        code = _clean_code(raw.get("access_code", ""))
        self.access_code = code if self._valid_code(code) else ""

        allow_raw = raw.get("allow_root", True)
        self.allow_root = bool(allow_raw) if isinstance(allow_raw, (bool, int)) else True
        if "allow_root" not in raw:
            changed = True

        dest_raw = str(raw.get("default_dest", "") or "").strip()
        if dest_raw:
            self.default_dest = os.path.abspath(os.path.expanduser(dest_raw))
        else:
            self.default_dest = default_dest_dir()
            changed = True

        if self.allow_root and not self.access_code:
            self.access_code = gen_access_code()
            changed = True

        folders: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        seen_paths: set[str] = set()
        items = raw.get("folders", [])
        if isinstance(items, list):
            for item in items:
                if not isinstance(item, dict):
                    continue
                path = str(item.get("path", "") or "").strip()
                if not path:
                    continue
                norm = os.path.normcase(os.path.abspath(path))
                if norm in seen_paths:
                    continue
                fid = str(item.get("id", "") or "")
                if not fid or fid in seen_ids or not re.fullmatch(r"[A-Za-z0-9_-]{4,32}", fid):
                    fid = uuid.uuid4().hex[:10]
                name = str(item.get("name", "") or "").strip()[:60]
                if not name:
                    name = os.path.basename(path.rstrip("\\/")) or path
                seen_ids.add(fid)
                seen_paths.add(norm)
                folders.append(
                    {
                        "id": fid,
                        "name": name,
                        "path": path,
                        "added_at": int(item.get("added_at", 0) or time.time()),
                        "writable": bool(item.get("writable", False)),
                    }
                )
        self.folders = folders
        return changed

    def save(self) -> None:
        with self.lock:
            payload = {
                "version": 2,
                "port": self.port,
                "access_code": self.access_code,
                "allow_root": self.allow_root,
                "default_dest": self.default_dest,
                "folders": self.folders,
            }
            text = json.dumps(payload, ensure_ascii=False, indent=2)
            tmp = self.path.with_name(f".config-{os.getpid()}-{threading.get_ident()}.tmp")
            tmp.write_text(text, encoding="utf-8")
            os.replace(tmp, self.path)

    # ---------- 查询 ----------

    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            return {
                "port": self.port,
                "access_code": self.access_code,
                "allow_root": self.allow_root,
                "default_dest": self.default_dest,
                "folders": copy.deepcopy(self.folders),
            }

    def list_folders(self) -> list[dict[str, Any]]:
        with self.lock:
            return copy.deepcopy(self.folders)

    def get_folder(self, fid: str) -> dict[str, Any] | None:
        with self.lock:
            for folder in self.folders:
                if folder["id"] == fid:
                    return dict(folder)
        return None

    def upload_targets(self) -> list[dict[str, Any]]:
        """手机可上传的位置：默认位置（手机相册）+ 设为可上传的共享文件夹。"""
        with self.lock:
            targets: list[dict[str, Any]] = []
            dest = self.default_dest
            targets.append({
                "id": "dest",
                "name": os.path.basename(dest.rstrip("\\/")) or "手机相册",
                "path": dest,
                "exists": os.path.isdir(dest),
                "is_default": True,
            })
            for folder in self.folders:
                if folder.get("writable"):
                    targets.append({
                        "id": folder["id"],
                        "name": folder["name"],
                        "path": folder["path"],
                        "exists": os.path.isdir(folder["path"]),
                        "is_default": False,
                    })
            return targets

    def get_upload_target(self, target_id: str) -> dict[str, Any] | None:
        target_id = str(target_id or "dest")
        with self.lock:
            if target_id == "dest":
                return {"id": "dest", "name": os.path.basename(self.default_dest.rstrip("\\/")) or "手机相册",
                        "path": self.default_dest}
            folder = self.get_folder(target_id)
            if folder and folder.get("writable"):
                return {"id": folder["id"], "name": folder["name"], "path": folder["path"]}
        return None

    def match_upload_target(self, abs_path: str) -> dict[str, Any] | None:
        """给定目录，返回它命中的可上传根（取最深的那个）及相对子路径。"""
        try:
            target_real = os.path.normcase(os.path.realpath(os.path.abspath(abs_path)))
        except OSError:
            return None
        best = None
        for target in self.upload_targets():
            if not os.path.isdir(target["path"]):
                continue
            root_real = os.path.normcase(os.path.realpath(os.path.abspath(target["path"])))
            try:
                if os.path.commonpath([target_real, root_real]) != root_real:
                    continue
            except ValueError:
                continue
            score = len(root_real)
            if best is None or score > best[0]:
                rel = os.path.relpath(abs_path, target["path"])
                rel = "" if rel == "." else rel.replace("\\", "/")
                best = (score, {"target": target["id"], "path": rel, "name": target["name"]})
        return best[1] if best else None

    # ---------- 修改 ----------

    def add_folder(self, path: str, name: str | None = None, writable: bool = False) -> dict[str, Any]:
        raw = str(path or "").strip().strip('"')
        if not raw:
            raise ConfigError("没有选择文件夹")
        abs_path = os.path.realpath(os.path.abspath(os.path.expanduser(raw)))
        if not os.path.isdir(abs_path):
            raise ConfigError("这个文件夹不存在，或者不是一个目录")
        with self.lock:
            norm = os.path.normcase(abs_path)
            for existing in self.folders:
                if os.path.normcase(os.path.abspath(existing["path"])) == norm:
                    raise ConfigError("这个文件夹已经在列表里了")
            base = os.path.basename(abs_path.rstrip("\\/")) or abs_path
            display = (name or base).strip()[:60] or base
            used = {f["name"].casefold() for f in self.folders}
            if display.casefold() in used:
                i = 2
                while f"{display} ({i})".casefold() in used:
                    i += 1
                display = f"{display} ({i})"
            folder = {
                "id": uuid.uuid4().hex[:10],
                "name": display,
                "path": abs_path,
                "added_at": int(time.time()),
                "writable": bool(writable),
            }
            self.folders.append(folder)
            try:
                self.save()
            except Exception:
                self.folders.pop()
                raise
            return dict(folder)

    def remove_folder(self, fid: str) -> bool:
        with self.lock:
            before = len(self.folders)
            self.folders = [f for f in self.folders if f["id"] != fid]
            if len(self.folders) == before:
                return False
            self.save()
            return True

    def rename_folder(self, fid: str, name: str) -> dict[str, Any]:
        display = re.sub(r"\s+", " ", str(name or "")).strip()[:60]
        if not display:
            raise ConfigError("名称不能为空")
        with self.lock:
            target = None
            for folder in self.folders:
                if folder["id"] == fid:
                    target = folder
                elif folder["name"].casefold() == display.casefold():
                    raise ConfigError("已有同名文件夹，换一个名字")
            if target is None:
                raise ConfigError("文件夹不在列表里")
            old = target["name"]
            target["name"] = display
            try:
                self.save()
            except Exception:
                target["name"] = old
                raise
            return dict(target)

    def set_folder_writable(self, fid: str, writable: bool) -> dict[str, Any]:
        with self.lock:
            target = None
            for folder in self.folders:
                if folder["id"] == fid:
                    target = folder
                    break
            if target is None:
                raise ConfigError("文件夹不在列表里")
            old = bool(target.get("writable", False))
            target["writable"] = bool(writable)
            try:
                self.save()
            except Exception:
                target["writable"] = old
                raise
            return dict(target)

    def set_port(self, port: int) -> int:
        try:
            value = int(port)
        except (TypeError, ValueError):
            raise ConfigError("端口必须是数字")
        if not (MIN_PORT <= value <= MAX_PORT):
            raise ConfigError(f"端口范围是 {MIN_PORT}–{MAX_PORT}")
        with self.lock:
            self.port = value
            self.save()
            return value

    def set_access_code(self, code: str) -> str:
        cleaned = _clean_code(code)
        if cleaned and not self._valid_code(cleaned):
            raise ConfigError("访问码用 4–12 位字母或数字")
        with self.lock:
            if self.allow_root and not cleaned:
                raise ConfigError("开放电脑磁盘时访问码不能为空；先关闭整机浏览再清空")
            self.access_code = cleaned
            self.save()
            return cleaned

    def set_allow_root(self, enabled: bool) -> bool:
        with self.lock:
            on = bool(enabled)
            old = self.allow_root
            old_code = self.access_code
            self.allow_root = on
            if on and not self.access_code:
                self.access_code = gen_access_code()
            try:
                self.save()
            except Exception:
                self.allow_root = old
                self.access_code = old_code
                raise
            return on

    def set_default_dest(self, path: str) -> str:
        raw = str(path or "").strip().strip('"')
        if not raw:
            raise ConfigError("没有选择文件夹")
        abs_path = os.path.realpath(os.path.abspath(os.path.expanduser(raw)))
        if not os.path.isdir(abs_path):
            raise ConfigError("这个文件夹不存在，或者不是一个目录")
        with self.lock:
            old = self.default_dest
            self.default_dest = abs_path
            try:
                self.save()
            except Exception:
                self.default_dest = old
                raise
            return abs_path

    def update_options(self, *, access_code: str | None = None,
                       allow_root: bool | None = None,
                       default_dest: str | None = None) -> None:
        """一次性修改访问码 / 整机浏览 / 默认上传位置，先全部校验再落盘。"""
        with self.lock:
            old_code = self.access_code
            old_allow = self.allow_root
            old_dest = self.default_dest
            new_code = old_code if access_code is None else _clean_code(access_code)
            if new_code and not self._valid_code(new_code):
                raise ConfigError("访问码用 4–12 位字母或数字")
            new_allow = old_allow if allow_root is None else bool(allow_root)
            if new_allow and not new_code:
                if access_code is not None:
                    raise ConfigError("开放电脑磁盘时访问码不能为空（4–12 位字母或数字）")
                new_code = gen_access_code()
            new_dest = old_dest
            if default_dest is not None:
                raw = str(default_dest or "").strip().strip('"')
                if not raw:
                    raise ConfigError("默认上传位置不能为空")
                new_dest = os.path.realpath(os.path.abspath(os.path.expanduser(raw)))
                if not os.path.isdir(new_dest):
                    raise ConfigError("默认上传位置不存在，或者不是一个目录")
            self.access_code = new_code
            self.allow_root = new_allow
            self.default_dest = new_dest
            try:
                self.save()
            except Exception:
                self.access_code = old_code
                self.allow_root = old_allow
                self.default_dest = old_dest
                raise

    @staticmethod
    def _valid_code(code: str) -> bool:
        return bool(re.fullmatch(r"[A-Za-z0-9]{4,12}", code or ""))