"""文件站的 HTTP 服务：列表、搜索、预览、下载、访问码。"""

from __future__ import annotations

import collections
import hashlib
import hmac
import io
import json
import mimetypes
import os
import re
import secrets
import shutil
import sys
import threading
import time
import traceback
import urllib.parse
import zipfile
from collections import deque
from email.utils import formatdate
from http import HTTPStatus
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from . import __version__, ebook, transfer
from .config import APP_NAME, Config, ConfigError, app_root
from .netinfo import private_ipv4_addresses
from .thumbs import has_pillow, make_thumbnail, prune_thumbs, thumb_key

ROOT_ID = "@root"
ROOT_NAME = "电脑磁盘"
SESSION_COOKIE = "fstation_session"
SESSION_TTL = 30 * 86400
LOGIN_WINDOW = 60.0
LOGIN_MAX_FAILS = 6
CHUNK = 256 * 1024
TEXT_PREVIEW_BYTES = 160 * 1024
SEARCH_MAX_RESULTS = 300
SEARCH_MAX_SECONDS = 6.0
SEARCH_MAX_ENTRIES = 60000

SKIP_NAMES = {
    "desktop.ini",
    "thumbs.db",
    "$recycle.bin",
    "system volume information",
    ".ds_store",
}

IMAGE_EXTS = {"jpg", "jpeg", "png", "gif", "webp", "bmp", "svg", "avif", "heic", "heif", "jfif", "ico"}
VIDEO_EXTS = {"mp4", "m4v", "webm", "mov", "ogv", "mkv", "avi", "flv", "wmv", "ts"}
AUDIO_EXTS = {"mp3", "wav", "m4a", "aac", "flac", "ogg", "oga", "opus", "wma"}
PDF_EXTS = {"pdf"}
TEXT_EXTS = {
    "txt", "md", "markdown", "json", "js", "mjs", "cjs", "ts", "tsx", "jsx", "html", "htm",
    "css", "scss", "less", "py", "java", "c", "h", "cpp", "hpp", "cc", "cs", "go", "rs", "rb",
    "php", "sh", "bash", "zsh", "bat", "cmd", "ps1", "sql", "yml", "yaml", "xml", "csv", "log",
    "ini", "conf", "toml", "env", "srt", "ass", "lrc", "vue", "svelte", "tex", "properties",
    "gradle", "kt", "kts", "swift", "dart", "lua", "r", "pl", "proto", "graphql", "gql",
}
TEXT_NAMES = {"makefile", "dockerfile", "license", "readme", "changelog", "notice", "authors"}
ARCHIVE_EXTS = {"zip", "rar", "7z", "tar", "gz", "bz2", "xz", "iso"}
DOC_EXTS = {"doc", "docx", "xls", "xlsx", "ppt", "pptx", "wps", "et", "dps", "rtf", "odt", "ods", "odp", "epub"}
COMPRESSIBLE_EXTS = TEXT_EXTS | {"svg", "bmp", "ico", "eml", "vcf"}

MIME: dict[str, str] = {
    # 图片
    "jpg": "image/jpeg", "jpeg": "image/jpeg", "jfif": "image/jpeg", "png": "image/png",
    "gif": "image/gif", "webp": "image/webp", "bmp": "image/bmp", "svg": "image/svg+xml",
    "avif": "image/avif", "heic": "image/heic", "heif": "image/heif", "ico": "image/x-icon",
    # 视频 / 音频
    "mp4": "video/mp4", "m4v": "video/mp4", "webm": "video/webm", "mov": "video/quicktime",
    "ogv": "video/ogg", "mkv": "video/x-matroska", "avi": "video/x-msvideo", "ts": "video/mp2t",
    "mp3": "audio/mpeg", "wav": "audio/wav", "m4a": "audio/mp4", "aac": "audio/aac",
    "flac": "audio/flac", "ogg": "audio/ogg", "oga": "audio/ogg", "opus": "audio/ogg",
    "wma": "audio/x-ms-wma",
    # 文档
    "pdf": "application/pdf", "zip": "application/zip", "rar": "application/vnd.rar",
    "7z": "application/x-7z-compressed", "gz": "application/gzip", "tar": "application/x-tar",
    "json": "application/json; charset=utf-8", "xml": "application/xml; charset=utf-8",
    "csv": "text/csv; charset=utf-8", "txt": "text/plain; charset=utf-8",
    "md": "text/plain; charset=utf-8", "markdown": "text/plain; charset=utf-8",
}
for _ext in TEXT_EXTS:
    MIME.setdefault(_ext, "text/plain; charset=utf-8")

STATIC_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".webmanifest": "application/manifest+json; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".ico": "image/x-icon",
}

CSP_APP = (
    "default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; "
    "style-src 'self' 'unsafe-inline'; script-src 'self'; frame-src 'self'; "
    "connect-src 'self'; manifest-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
)
ACTIVE_INLINE_DOWNLOAD = {"html", "htm", "xhtml", "mhtml", "mht"}


# ---------------------------------------------------------------------------
# 路径与文件名工具
# ---------------------------------------------------------------------------

class BadPath(Exception):
    """请求的相对路径不合法，或跑出了共享目录。"""


def file_ext(name: str) -> str:
    return os.path.splitext(name)[1].lower().lstrip(".")


def kind_for(name: str, is_dir: bool = False) -> str:
    if is_dir:
        return "folder"
    ext = file_ext(name)
    low = name.casefold()
    if ext in IMAGE_EXTS:
        return "image"
    if ext in VIDEO_EXTS:
        return "video"
    if ext in AUDIO_EXTS:
        return "audio"
    if ext in PDF_EXTS:
        return "pdf"
    if ext in ARCHIVE_EXTS:
        return "archive"
    if ext in DOC_EXTS:
        return "doc"
    if ext in TEXT_EXTS or low in TEXT_NAMES:
        return "text"
    return "other"


def join_rel(prefix: str, name: str) -> str:
    return f"{prefix}/{name}" if prefix else name


def resolve_inside(root: str, rel: str) -> Path:
    """把相对路径解析到 root 内；越界、盘符、ADS、.. 一律拒绝。"""
    if not isinstance(rel, str) or "\x00" in rel:
        raise BadPath("非法路径")
    norm = rel.replace("\\", "/")
    parts: list[str] = []
    for part in norm.split("/"):
        if part in ("", "."):
            continue
        if part == ".." or ":" in part:
            raise BadPath("非法路径")
        parts.append(part)
    root_real = os.path.realpath(root)
    target = os.path.realpath(os.path.join(root_real, *parts))
    try:
        common = os.path.commonpath([root_real, target])
    except ValueError as exc:
        raise BadPath("非法路径") from exc
    if os.path.normcase(common) != os.path.normcase(root_real):
        raise BadPath("非法路径")
    return Path(target)


def list_drive_roots() -> list[str]:
    """本机可进入的磁盘根，格式 ["C:", "D:"]。"""
    if os.name != "nt":
        return []
    try:
        import ctypes
        mask = ctypes.windll.kernel32.GetLogicalDrives()
    except Exception:
        return []
    roots: list[str] = []
    for i in range(26):
        if not (mask & (1 << i)):
            continue
        letter = chr(ord("A") + i)
        root = f"{letter}:"
        try:
            dtype = ctypes.windll.kernel32.GetDriveTypeW(ctypes.c_wchar_p(root + "\\"))
        except Exception:
            dtype = 3
        if dtype == 4:  # 网络映射盘不自动列
            continue
        if not os.path.isdir(root + "\\"):
            continue
        roots.append(root)
    return roots


def drive_label(root: str) -> str:
    letter = (root or "")[:2].upper()
    label = ""
    if os.name == "nt":
        try:
            import ctypes
            buf = ctypes.create_unicode_buffer(261)
            ok = ctypes.windll.kernel32.GetVolumeInformationW(
                ctypes.c_wchar_p(letter + "\\"), buf, 261, None, None, None, None, 0
            )
            if ok:
                label = buf.value.strip()
        except Exception:
            label = ""
    if label:
        return f"{label} ({letter})"
    return f"本地磁盘 ({letter})"


def resolve_pc_path(rel: str) -> Path | None:
    """整机浏览模式下的路径解析："" 表示磁盘列表，其余必须从盘符开始且不许越出该盘。"""
    if not isinstance(rel, str) or "\x00" in rel:
        raise BadPath("非法路径")
    norm = rel.replace("\\", "/").strip("/")
    if not norm:
        return None
    parts = [p for p in norm.split("/") if p not in ("", ".")]
    if not parts or not re.fullmatch(r"[A-Za-z]:", parts[0]):
        raise BadPath("路径要从盘符开始")
    drive = parts[0][0].upper() + ":"
    if drive not in list_drive_roots():
        raise FileNotFoundError(drive)
    for part in parts[1:]:
        if part in (".", "..") or ":" in part:
            raise BadPath("非法路径")
    base = os.path.realpath(drive + "\\")
    target = os.path.realpath(os.path.join(base, *parts[1:])) if len(parts) > 1 else base
    try:
        common = os.path.commonpath([os.path.normcase(base), os.path.normcase(target)])
    except ValueError as exc:
        raise BadPath("非法路径") from exc
    if common != os.path.normcase(base):
        raise BadPath("非法路径")
    return Path(target)


def canonical_pc_rel(rel: str) -> str:
    norm = (rel or "").replace("\\", "/").strip("/")
    if not norm:
        return ""
    parts = [p for p in norm.split("/") if p]
    if parts and re.fullmatch(r"[A-Za-z]:", parts[0]):
        parts[0] = parts[0].upper()
    return "/".join(parts)


def is_drive_only_rel(rel: str) -> bool:
    clean = canonical_pc_rel(rel)
    return bool(clean) and "/" not in clean and bool(re.fullmatch(r"[A-Za-z]:", clean))


def is_skipped_entry(entry: os.DirEntry[str]) -> bool:
    name = entry.name
    if name.startswith(".") or name.casefold() in SKIP_NAMES:
        return True
    try:
        if entry.is_symlink():
            return True
        is_junction = getattr(entry, "is_junction", None)
        if callable(is_junction) and is_junction():
            return True
    except OSError:
        return True
    try:
        st = entry.stat(follow_symlinks=False)
        attrs = getattr(st, "st_file_attributes", 0)
        if (attrs & 0x2) and (attrs & 0x4):  # 隐藏 + 系统
            return True
    except OSError:
        return True
    return False


def content_disposition(disposition: str, filename: str) -> str:
    fallback = re.sub(r"[^A-Za-z0-9._-]+", "_", filename).strip("._") or ""
    if not any(ch.isalnum() for ch in fallback):
        ext = os.path.splitext(filename)[1].lower()
        fallback = "download" + (ext if re.fullmatch(r"\.[a-z0-9]{1,8}", ext) else "")
    fallback = fallback[:80]
    quoted = urllib.parse.quote(filename, safe="")
    return f"{disposition}; filename=\"{fallback}\"; filename*=UTF-8''{quoted}"


def guess_mime(path: Path) -> str:
    ext = path.suffix.lower().lstrip(".")
    if ext in MIME:
        return MIME[ext]
    guessed, _ = mimetypes.guess_type(path.name)
    return guessed or "application/octet-stream"


def parse_range(header: str, size: int):
    """返回 (start, end) / None(没有 Range) / 'invalid'。只处理单段 Range。"""
    unit, sep, value = header.partition("=")
    if not sep or unit.strip().lower() != "bytes":
        return "invalid"
    spec = value.split(",", 1)[0].strip()
    if "-" not in spec or size <= 0:
        return "invalid"
    start_s, end_s = spec.split("-", 1)
    start_s, end_s = start_s.strip(), end_s.strip()
    try:
        if start_s == "":
            suffix = int(end_s)
            if suffix <= 0:
                return "invalid"
            start = max(0, size - suffix)
            end = size - 1
        else:
            start = int(start_s)
            if start < 0 or start >= size:
                return "invalid"
            end = int(end_s) if end_s else size - 1
            if end < start:
                return "invalid"
            end = min(end, size - 1)
    except ValueError:
        return "invalid"
    return start, end


def _safe_arc_name(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|]+', "_", name).strip(" .")
    return cleaned or "files"


class _Unseekable(io.BufferedIOBase):
    """zipfile 往不可 seek 的 HTTP 流里写，靠 data descriptor 收尾。"""

    def __init__(self, stream: Any):
        self.stream = stream

    def writable(self) -> bool:
        return True

    def write(self, data: Any) -> int:
        return self.stream.write(data)

    def flush(self) -> None:
        self.stream.flush()


# ---------------------------------------------------------------------------
# 应用状态
# ---------------------------------------------------------------------------

class AppState:
    def __init__(self, config: Config):
        self.config = config
        self.web_dir = app_root() / "web"
        self.thumb_dir = config.data_dir / "thumbs"
        self.debug = bool(os.environ.get("FSTATION_DEBUG"))
        self.upload_tmp_dir = config.data_dir / "upload_tmp"
        self.upload_tmp_dir.mkdir(parents=True, exist_ok=True)
        self.move_lock = threading.Lock()
        self._job_locks: dict[str, threading.Lock] = {}
        self._job_locks_lock = threading.Lock()
        self.db = transfer.Database(config.data_dir / "uploads.db")
        try:
            transfer.cleanup_old_jobs(self.db, int(time.time()) - 7 * 86400)
        except Exception:
            pass
        self._sessions: dict[str, float] = {}
        self._sessions_lock = threading.Lock()
        self._failures: dict[str, list[float]] = {}
        self._failures_lock = threading.Lock()
        self._pruned = False

    def job_lock(self, job_id: str) -> threading.Lock:
        with self._job_locks_lock:
            lock = self._job_locks.get(job_id)
            if lock is None:
                lock = threading.Lock()
                self._job_locks[job_id] = lock
            return lock

    # ---- 访问控制 ----

    @property
    def auth_required(self) -> bool:
        return bool(self.config.access_code)

    @property
    def code_mode(self) -> str:
        code = self.config.access_code
        if not code:
            return "none"
        return "pin" if code.isdigit() else "code"

    def is_authed(self, token: str | None) -> bool:
        if not self.auth_required:
            return True
        if not token:
            return False
        now = time.time()
        with self._sessions_lock:
            expires = self._sessions.get(token)
            if expires is None:
                return False
            if expires <= now:
                self._sessions.pop(token, None)
                return False
            return True

    def create_session(self) -> str:
        token = secrets.token_urlsafe(32)
        expires = time.time() + SESSION_TTL
        with self._sessions_lock:
            # 清过期
            now = time.time()
            for key in [k for k, v in self._sessions.items() if v <= now]:
                self._sessions.pop(key, None)
            self._sessions[token] = expires
        return token

    def revoke_session(self, token: str | None) -> None:
        if token:
            with self._sessions_lock:
                self._sessions.pop(token, None)

    def clear_sessions(self) -> None:
        with self._sessions_lock:
            self._sessions.clear()

    def code_matches(self, candidate: str) -> bool:
        expected = self.config.access_code
        if not expected:
            return True
        return hmac.compare_digest(str(candidate or ""), expected)

    def login_allowed(self, ip: str) -> bool:
        now = time.time()
        with self._failures_lock:
            entries = [t for t in self._failures.get(ip, []) if now - t < LOGIN_WINDOW]
            self._failures[ip] = entries
            return len(entries) < LOGIN_MAX_FAILS

    def record_login_failure(self, ip: str) -> None:
        now = time.time()
        with self._failures_lock:
            entries = [t for t in self._failures.get(ip, []) if now - t < LOGIN_WINDOW]
            entries.append(now)
            self._failures[ip] = entries

    def clear_login_failures(self, ip: str) -> None:
        with self._failures_lock:
            self._failures.pop(ip, None)

    # ---- 文件夹摘要 ----

    def folder_summary(self, folder: dict[str, Any]) -> dict[str, Any]:
        path = folder["path"]
        exists = os.path.isdir(path)
        count: int | None = None
        mtime: float | None = None
        if exists:
            try:
                mtime = os.stat(path).st_mtime
                with os.scandir(path) as it:
                    count = sum(1 for entry in it if not is_skipped_entry(entry))
            except OSError:
                exists = False
        return {
            "id": folder["id"],
            "name": folder["name"],
            "exists": exists,
            "count": count,
            "mtime": mtime,
            "writable": bool(folder.get("writable", False)),
        }

    def all_folder_summaries(self) -> list[dict[str, Any]]:
        return [self.folder_summary(f) for f in self.config.list_folders()]

    def prepare_thumbs(self) -> None:
        if self._pruned:
            return
        self._pruned = True
        prune_thumbs(self.thumb_dir)


# ---------------------------------------------------------------------------
# HTTP 服务
# ---------------------------------------------------------------------------

class FileStationServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 64

    def __init__(self, server_address: tuple[str, int], state: AppState):
        self.state = state
        super().__init__(server_address, Handler)

    def handle_error(self, request: Any, client_address: Any) -> None:  # 不把断开连接当错误刷屏
        exc = traceback.format_exc()
        if "BrokenPipeError" in exc or "ConnectionResetError" in exc or "ConnectionAbortedError" in exc:
            return
        if getattr(self.state, "debug", False):
            super().handle_error(request, client_address)


class ServerController:
    def __init__(self, state: AppState):
        self.state = state
        self._lock = threading.RLock()
        self.httpd: FileStationServer | None = None
        self.thread: threading.Thread | None = None
        self.last_error: str = ""

    @property
    def is_running(self) -> bool:
        with self._lock:
            return bool(self.httpd is not None and self.thread is not None and self.thread.is_alive())

    @property
    def port(self) -> int:
        return self.state.config.port

    def start(self) -> int:
        with self._lock:
            if self.httpd is not None and self.thread is not None and self.thread.is_alive():
                return self.state.config.port
            port = int(self.state.config.port)
            try:
                httpd = FileStationServer(("0.0.0.0", port), self.state)
            except OSError as exc:
                self.last_error = f"端口 {port} 无法监听：{exc}"
                raise RuntimeError(self.last_error) from exc
            thread = threading.Thread(
                target=httpd.serve_forever,
                kwargs={"poll_interval": 0.15},
                name="fstation-http",
                daemon=True,
            )
            thread.start()
            self.httpd = httpd
            self.thread = thread
            self.last_error = ""
            return port

    def stop(self) -> None:
        with self._lock:
            httpd, thread = self.httpd, self.thread
            self.httpd, self.thread = None, None
        if httpd is None:
            return
        try:
            httpd.shutdown()
        except Exception:
            pass
        try:
            httpd.server_close()
        except Exception:
            pass
        if thread is not None:
            thread.join(timeout=2.0)

    def restart(self, port: int | None = None) -> int:
        self.stop()
        if port is not None:
            self.state.config.set_port(port)
        return self.start()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = f"FileStation/{__version__}"
    sys_version = ""
    server: FileStationServer

    # ---------- 基础输出 ----------

    def log_message(self, fmt: str, *args: Any) -> None:
        if getattr(self.server.state, "debug", False):
            super().log_message(fmt, *args)

    @property
    def state(self) -> AppState:
        return self.server.state

    def _headers(self, status: int, ctype: str, length: int | None, extra: dict[str, str] | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        if length is not None:
            self.send_header("Content-Length", str(length))
        self.send_header("X-Content-Type-Options", "nosniff")
        if extra:
            for key, value in extra.items():
                self.send_header(key, value)
        self.end_headers()

    def _send_bytes(
        self,
        data: bytes,
        status: int = 200,
        ctype: str = "application/json; charset=utf-8",
        extra: dict[str, str] | None = None,
        cache: str = "no-store",
    ) -> None:
        headers = {"Cache-Control": cache}
        if extra:
            headers.update(extra)
        self._headers(status, ctype, len(data), headers)
        if self.command != "HEAD" and data:
            try:
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                self.close_connection = True

    def _json(self, payload: Any, status: int = 200, extra: dict[str, str] | None = None) -> None:
        data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self._send_bytes(data, status=status, extra=extra)

    def _error(self, message: str, status: int = 400, code: str | None = None) -> None:
        payload: dict[str, Any] = {"error": code or "error", "message": message}
        self._json(payload, status=status)

    # ---------- 请求解析 ----------

    def _url(self) -> tuple[str, dict[str, list[str]]]:
        parsed = urllib.parse.urlsplit(self.path)
        path = urllib.parse.unquote(parsed.path)
        query = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
        return path, query

    @staticmethod
    def _q(query: dict[str, list[str]], name: str, default: str = "") -> str:
        values = query.get(name)
        return values[0] if values else default

    def _via_local_proxy(self) -> bool:
        peer = self.client_address[0] if self.client_address else ""
        return peer in ("127.0.0.1", "::1", "::ffff:127.0.0.1")

    def _client_ip(self) -> str:
        """登录限流按真实客户端 IP 计数；只有本机反代（Caddy）的转发头才可信。"""
        peer = self.client_address[0] if self.client_address else "unknown"
        if self._via_local_proxy():
            forwarded = self.headers.get("X-Forwarded-For", "")
            first = forwarded.split(",")[0].strip() if forwarded else ""
            if first:
                return first
        return peer

    def _is_https(self) -> bool:
        if not self._via_local_proxy():
            return False
        proto = self.headers.get("X-Forwarded-Proto", "")
        return proto.split(",")[0].strip().lower() == "https"

    def _session_token(self) -> str | None:
        raw = self.headers.get("Cookie")
        if not raw:
            return None
        try:
            jar = SimpleCookie()
            jar.load(raw)
        except CookieError:
            return None
        morsel = jar.get(SESSION_COOKIE)
        return morsel.value if morsel else None

    def _require_auth(self) -> bool:
        if self.state.is_authed(self._session_token()):
            return True
        self._error("需要输入访问码", HTTPStatus.UNAUTHORIZED, "auth_required")
        return False

    def _folder_or_error(self, query: dict[str, list[str]]) -> dict[str, Any] | None:
        fid = self._q(query, "folder")
        if not fid:
            self._error("缺少文件夹编号", HTTPStatus.BAD_REQUEST, "bad_request")
            return None
        return self._get_folder_or_error(fid)

    def _get_folder_or_error(self, fid: str) -> dict[str, Any] | None:
        if fid == ROOT_ID:
            if not self.state.config.allow_root:
                self._error("整机浏览已关闭，只能查看共享文件夹", HTTPStatus.FORBIDDEN, "root_disabled")
                return None
            return {"id": ROOT_ID, "name": ROOT_NAME, "path": "", "virtual": True, "writable": False}
        folder = self.state.config.get_folder(fid)
        if folder is None:
            self._error("没有这个共享文件夹", HTTPStatus.NOT_FOUND, "folder_not_found")
            return None
        if not os.path.isdir(folder["path"]):
            self._error("这个文件夹当前不可用，可能被移动或删除了", HTTPStatus.NOT_FOUND, "folder_missing")
            return None
        return folder

    def _resolve_request_path(self, folder: dict[str, Any], rel: str) -> Path | None:
        if folder.get("virtual"):
            if not canonical_pc_rel(rel):
                self._error("请先进入一个磁盘或文件夹", HTTPStatus.BAD_REQUEST, "bad_path")
                return None
            try:
                target = resolve_pc_path(rel)
            except BadPath:
                self._error("路径不合法", HTTPStatus.BAD_REQUEST, "bad_path")
                return None
            except FileNotFoundError:
                self._error("这个磁盘或文件夹不存在", HTTPStatus.NOT_FOUND, "not_found")
                return None
            if target is None:
                self._error("请先进入一个磁盘或文件夹", HTTPStatus.BAD_REQUEST, "bad_path")
                return None
            return target
        try:
            return resolve_inside(folder["path"], rel)
        except BadPath:
            self._error("路径不合法", HTTPStatus.BAD_REQUEST, "bad_path")
            return None

    # ---------- 分发 ----------

    def do_GET(self) -> None:  # noqa: N802
        self._dispatch()

    def do_HEAD(self) -> None:  # noqa: N802
        self._dispatch()

    def do_POST(self) -> None:  # noqa: N802
        self._body_consumed = False
        try:
            path, query = self._url()
            if path == "/api/login":
                self._handle_login()
            elif path == "/api/logout":
                self._handle_logout()
            else:
                if not self._require_auth():
                    return
                self._dispatch_post(path, query)
        except BadPath:
            self._error("路径不合法", HTTPStatus.BAD_REQUEST, "bad_path")
        except PermissionError as exc:
            self._error(str(exc) or "没有权限进行这个操作", HTTPStatus.FORBIDDEN, "forbidden")
        except FileNotFoundError as exc:
            self._error(str(exc) or "文件或文件夹不存在", HTTPStatus.NOT_FOUND, "not_found")
        except ConfigError as exc:
            self._error(str(exc), HTTPStatus.BAD_REQUEST, "bad_request")
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self.close_connection = True
        except Exception:
            self._internal_error()
        finally:
            self._drain_unread_body()

    def do_PUT(self) -> None:  # noqa: N802
        self._body_consumed = False
        try:
            path, query = self._url()
            if not self._require_auth():
                return
            if path == "/api/upload/chunk":
                self._handle_upload_chunk(query)
            else:
                self._error("接口不存在", HTTPStatus.NOT_FOUND, "not_found")
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self.close_connection = True
        except Exception:
            self._internal_error()
        finally:
            self._drain_unread_body()

    def _dispatch_post(self, path: str, query: dict[str, list[str]]) -> None:
        if path == "/api/mkdir":
            self._handle_mkdir()
        elif path == "/api/upload/init":
            self._handle_upload_init()
        elif path == "/api/upload/complete":
            self._handle_upload_complete(query)
        elif path == "/api/upload/cancel":
            self._handle_upload_cancel(query)
        else:
            self._error("接口不存在", HTTPStatus.NOT_FOUND, "not_found")

    def _dispatch(self) -> None:
        try:
            path, query = self._url()
            if path.startswith("/api/"):
                self._dispatch_api(path, query)
            else:
                self._serve_static(path)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self.close_connection = True
        except BadPath:
            self._error("路径不合法", HTTPStatus.BAD_REQUEST, "bad_path")
        except PermissionError:
            self._error("没有权限读取这个位置", HTTPStatus.FORBIDDEN, "forbidden")
        except FileNotFoundError:
            self._error("文件或文件夹不存在", HTTPStatus.NOT_FOUND, "not_found")
        except Exception:
            self._internal_error()

    def _internal_error(self) -> None:
        detail = traceback.format_exc()
        if self.state.debug:
            traceback.print_exc()
        else:
            sys.stderr.write(detail)
        try:
            self._error("服务出错了，请稍后再试", HTTPStatus.INTERNAL_SERVER_ERROR, "server_error")
        except Exception:
            self.close_connection = True

    def _dispatch_api(self, path: str, query: dict[str, list[str]]) -> None:
        if path == "/api/state":
            self._handle_state()
            return
        if path == "/api/login":
            if self.command != "POST":
                self._error("请用 POST 登录", HTTPStatus.METHOD_NOT_ALLOWED, "method")
            else:
                self._handle_login()
            return
        if path == "/api/logout":
            if self.command != "POST":
                self._error("请用 POST 退出", HTTPStatus.METHOD_NOT_ALLOWED, "method")
            else:
                self._handle_logout()
            return

        if not self._require_auth():
            return

        if path == "/api/list":
            self._handle_list(query)
        elif path == "/api/search":
            self._handle_search(query)
        elif path == "/api/text":
            self._handle_text(query)
        elif path == "/api/book":
            self._handle_book(query)
        elif path == "/api/ebook":
            self._handle_ebook(query)
        elif path == "/api/file":
            self._handle_file(query)
        elif path == "/api/thumb":
            self._handle_thumb(query)
        elif path == "/api/zip":
            self._handle_zip(query)
        elif path == "/api/upload/targets":
            self._handle_upload_targets()
        elif path == "/api/upload/status":
            self._handle_upload_status(query)
        elif path == "/api/history":
            self._handle_history(query)
        else:
            self._error("接口不存在", HTTPStatus.NOT_FOUND, "not_found")

    # ---------- 状态与登录 ----------

    def _handle_state(self) -> None:
        authed = self.state.is_authed(self._session_token())
        payload: dict[str, Any] = {
            "app": APP_NAME,
            "version": __version__,
            "auth_required": self.state.auth_required,
            "auth_mode": self.state.code_mode,
            "authed": authed,
        }
        if authed:
            payload["folders"] = self.state.all_folder_summaries()
            payload["allow_root"] = self.state.config.allow_root
            payload["default_dest"] = self.state.config.default_dest
            payload["upload_targets"] = self.state.config.upload_targets()
        self._json(payload)

    def _read_json(self) -> dict[str, Any]:
        self._body_consumed = True
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        if length <= 0:
            return {}
        if length > 8192:
            self.close_connection = True
            return {}
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _drain_unread_body(self) -> None:
        if getattr(self, "_body_consumed", True):
            return
        self._body_consumed = True
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        if length <= 0:
            return
        if length > 65536:
            self.close_connection = True
            return
        try:
            self.rfile.read(length)
        except Exception:
            self.close_connection = True

    def _handle_login(self) -> None:
        data = self._read_json()
        if not self.state.auth_required:
            self._json({"ok": True})
            return
        ip = self._client_ip()
        if not self.state.login_allowed(ip):
            self._json(
                {"error": "too_many", "message": "试错次数太多，请一分钟后再试"},
                status=HTTPStatus.TOO_MANY_REQUESTS,
            )
            return
        code = re.sub(r"\s+", "", str(data.get("code", "")))
        if not self.state.code_matches(code):
            self.state.record_login_failure(ip)
            self._json(
                {"error": "bad_code", "message": "访问码不对，再试一次"},
                status=HTTPStatus.UNAUTHORIZED,
            )
            return
        self.state.clear_login_failures(ip)
        token = self.state.create_session()
        secure = "; Secure" if self._is_https() else ""
        cookie = (
            f"{SESSION_COOKIE}={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age={SESSION_TTL}{secure}"
        )
        self._json({"ok": True}, extra={"Set-Cookie": cookie})

    def _handle_logout(self) -> None:
        self._read_json()
        self.state.revoke_session(self._session_token())
        secure = "; Secure" if self._is_https() else ""
        expired = f"{SESSION_COOKIE}=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0{secure}"
        self._json({"ok": True}, extra={"Set-Cookie": expired})

    # ---------- 列表 ----------

    @staticmethod
    def _entry_payload(entry: os.DirEntry[str], rel: str) -> dict[str, Any] | None:
        try:
            if entry.is_dir(follow_symlinks=False):
                st = entry.stat(follow_symlinks=False)
                return {
                    "name": entry.name,
                    "path": rel,
                    "is_dir": True,
                    "kind": "folder",
                    "size": 0,
                    "mtime": st.st_mtime,
                    "ext": "",
                }
            if entry.is_file(follow_symlinks=False):
                st = entry.stat(follow_symlinks=False)
                return {
                    "name": entry.name,
                    "path": rel,
                    "is_dir": False,
                    "kind": kind_for(entry.name),
                    "size": st.st_size,
                    "mtime": st.st_mtime,
                    "ext": file_ext(entry.name),
                }
        except OSError:
            return None
        return None

    def _handle_list(self, query: dict[str, list[str]]) -> None:
        folder = self._folder_or_error(query)
        if folder is None:
            return
        virtual = bool(folder.get("virtual"))
        rel = self._q(query, "path").replace("\\", "/").strip("/")
        rel_clean = canonical_pc_rel(rel) if virtual else "/".join(p for p in rel.split("/") if p)

        if virtual and not rel_clean:
            entries: list[dict[str, Any]] = []
            for drive in list_drive_roots():
                try:
                    root_path = Path(drive + "\\")
                    st = root_path.stat()
                    usage = shutil.disk_usage(str(root_path))
                except OSError:
                    continue
                entries.append({
                    "name": drive_label(drive),
                    "path": drive,
                    "is_dir": True,
                    "kind": "folder",
                    "size": 0,
                    "mtime": st.st_mtime,
                    "ext": "",
                    "free": usage.free,
                    "total": usage.total,
                })
            self._json({
                "folder": {"id": folder["id"], "name": folder["name"]},
                "path": "",
                "breadcrumbs": [{"name": ROOT_NAME, "path": ""}],
                "parent": "",
                "entries": entries,
                "upload_hint": None,
                "can_mkdir": False,
                "can_zip": False,
                "writable": False,
                "book": None,
            })
            return

        target = self._resolve_request_path(folder, rel_clean)
        if target is None:
            return
        if not target.exists():
            self._error("这个文件夹不存在了", HTTPStatus.NOT_FOUND, "not_found")
            return
        if not target.is_dir():
            self._error("这不是一个文件夹", HTTPStatus.BAD_REQUEST, "not_dir")
            return
        entries = []
        try:
            with os.scandir(target) as it:
                for entry in it:
                    if is_skipped_entry(entry):
                        continue
                    item_rel = join_rel(rel_clean, entry.name)
                    payload = self._entry_payload(entry, item_rel)
                    if payload is not None:
                        entries.append(payload)
        except PermissionError:
            raise
        book_chapters: list[dict[str, Any]] = []
        if rel_clean:
            try:
                book_chapters = ebook.scan_chapters(target, rel_clean)
            except ebook.EbookError:
                book_chapters = []
        if len(book_chapters) >= 2:
            # 章节文件夹按阅读顺序展示：文件夹 → 章节 → 其他文件
            chapter_order = {item["name"]: idx for idx, item in enumerate(book_chapters)}
            def _book_entry_key(item: dict[str, Any]) -> tuple[Any, ...]:
                if item["is_dir"]:
                    return (0, item["name"].casefold(), 0)
                if item["name"] in chapter_order:
                    return (1, "", chapter_order[item["name"]])
                return (2, item["name"].casefold(), 0)
            entries.sort(key=_book_entry_key)
        else:
            entries.sort(key=lambda item: (not item["is_dir"], item["name"].casefold()))

        if virtual:
            crumbs = [{"name": ROOT_NAME, "path": ""}]
            acc: list[str] = []
            for idx, part in enumerate(rel_clean.split("/")):
                acc.append(part)
                label = drive_label(part) if idx == 0 and re.fullmatch(r"[A-Za-z]:", part) else part
                crumbs.append({"name": label, "path": "/".join(acc)})
            parts = rel_clean.split("/")
            parent = "" if len(parts) <= 1 else "/".join(parts[:-1])
            can_zip = not is_drive_only_rel(rel_clean)
            can_mkdir = bool(rel_clean)
        else:
            crumbs = [{"name": folder["name"], "path": ""}]
            acc = []
            for part in rel_clean.split("/") if rel_clean else []:
                acc.append(part)
                crumbs.append({"name": part, "path": "/".join(acc)})
            parent = "" if not rel_clean else "/".join(rel_clean.split("/")[:-1])
            can_zip = True
            can_mkdir = False

        upload_hint = None
        try:
            upload_hint = self.state.config.match_upload_target(str(target))
        except OSError:
            upload_hint = None
        book = None
        if len(book_chapters) >= 2:
            book = {
                "title": target.name,
                "count": len(book_chapters),
                "first_path": book_chapters[0]["path"],
                "first_name": book_chapters[0]["name"],
            }
        self._json(
            {
                "folder": {"id": folder["id"], "name": folder["name"]},
                "path": rel_clean,
                "breadcrumbs": crumbs,
                "parent": parent,
                "entries": entries,
                "upload_hint": upload_hint,
                "can_mkdir": can_mkdir,
                "can_zip": can_zip,
                "writable": bool(folder.get("writable", False) or upload_hint),
                "book": book,
            }
        )

    # ---------- 搜索 ----------

    def _handle_search(self, query: dict[str, list[str]]) -> None:
        needle = self._q(query, "q").strip()[:80]
        if not needle:
            self._json({"query": "", "results": [], "truncated": False})
            return
        needle_cf = needle.casefold()
        fid = self._q(query, "folder")
        rel = self._q(query, "path").replace("\\", "/").strip("/")
        rel = "/".join(p for p in rel.split("/") if p)

        roots: list[tuple[dict[str, Any], Path, str]] = []
        if fid:
            folder = self._get_folder_or_error(fid)
            if folder is None:
                return
            if folder.get("virtual"):
                rel = canonical_pc_rel(rel)
                if not rel:
                    self._error("请先进入一个磁盘或文件夹再搜索", HTTPStatus.BAD_REQUEST, "bad_path")
                    return
            base = self._resolve_request_path(folder, rel)
            if base is None:
                return
            if not base.is_dir():
                self._error("搜索位置不是一个文件夹", HTTPStatus.BAD_REQUEST, "not_dir")
                return
            roots.append((folder, base, rel))
        else:
            for folder in self.state.config.list_folders():
                path = folder["path"]
                if not os.path.isdir(path):
                    continue
                roots.append((folder, Path(os.path.realpath(path)), ""))

        results: list[dict[str, Any]] = []
        deadline = time.monotonic() + SEARCH_MAX_SECONDS
        scanned = 0
        truncated = False
        queue: deque[tuple[dict[str, Any], Path, str]] = deque(roots)

        while queue and len(results) < SEARCH_MAX_RESULTS:
            if time.monotonic() > deadline or scanned >= SEARCH_MAX_ENTRIES:
                truncated = True
                break
            folder, cur_abs, cur_rel = queue.popleft()
            try:
                with os.scandir(cur_abs) as it:
                    for entry in it:
                        scanned += 1
                        if scanned >= SEARCH_MAX_ENTRIES:
                            truncated = True
                            break
                        if is_skipped_entry(entry):
                            continue
                        item_rel = join_rel(cur_rel, entry.name)
                        try:
                            is_dir = entry.is_dir(follow_symlinks=False)
                            is_file = (not is_dir) and entry.is_file(follow_symlinks=False)
                        except OSError:
                            continue
                        if needle_cf in entry.name.casefold():
                            try:
                                st = entry.stat(follow_symlinks=False)
                            except OSError:
                                st = None
                            if st is not None:
                                results.append(
                                    {
                                        "folder_id": folder["id"],
                                        "folder_name": folder["name"],
                                        "name": entry.name,
                                        "path": item_rel,
                                        "parent": cur_rel,
                                        "is_dir": is_dir,
                                        "kind": "folder" if is_dir else kind_for(entry.name),
                                        "size": 0 if is_dir else st.st_size,
                                        "mtime": st.st_mtime,
                                        "ext": "" if is_dir else file_ext(entry.name),
                                    }
                                )
                                if len(results) >= SEARCH_MAX_RESULTS:
                                    truncated = True
                                    break
                        if is_dir:
                            queue.append((folder, Path(entry.path), item_rel))
            except OSError:
                continue
            if time.monotonic() > deadline:
                truncated = True
                break

        self._json(
            {
                "query": needle,
                "results": results,
                "truncated": truncated,
                "scope": {"folder": fid or None, "path": rel},
            }
        )

    # ---------- 文本预览 ----------

    def _handle_text(self, query: dict[str, list[str]]) -> None:
        folder = self._folder_or_error(query)
        if folder is None:
            return
        rel = self._q(query, "path").replace("\\", "/").strip("/")
        target = self._resolve_request_path(folder, rel)
        if target is None:
            return
        if not target.is_file():
            self._error("文件不存在", HTTPStatus.NOT_FOUND, "not_found")
            return
        with target.open("rb") as fh:
            head = fh.read(4096)
            if b"\x00" in head:
                self._error("这个文件看起来不是文本", HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "not_text")
                return
            fh.seek(0)
            raw = fh.read(TEXT_PREVIEW_BYTES + 1)
        truncated = len(raw) > TEXT_PREVIEW_BYTES
        raw = raw[:TEXT_PREVIEW_BYTES]
        encoding = "utf-8"
        if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
            text = raw.decode("utf-16", errors="replace")
            encoding = "utf-16"
        else:
            try:
                text = raw.decode("utf-8-sig")
            except UnicodeDecodeError:
                text = raw.decode("gb18030", errors="replace")
                encoding = "gb18030"
        self._json(
            {
                "name": target.name,
                "content": text,
                "truncated": truncated,
                "size": target.stat().st_size,
                "encoding": encoding,
            }
        )

    # ---------- TXT 章节与 EPUB 电子书 ----------

    def _book_locator(self, query: dict[str, list[str]]) -> tuple[dict[str, Any], str, Path] | None:
        folder = self._folder_or_error(query)
        if folder is None:
            return None
        virtual = bool(folder.get("virtual"))
        raw_rel = self._q(query, "path").replace("\\", "/").strip("/")
        rel = canonical_pc_rel(raw_rel) if virtual else "/".join(p for p in raw_rel.split("/") if p)
        if not rel:
            self._error("请先进入存放章节的文件夹", HTTPStatus.BAD_REQUEST, "bad_path")
            return None
        target = self._resolve_request_path(folder, rel)
        if target is None:
            return None
        if not target.exists():
            self._error("这个文件夹或文件不存在了", HTTPStatus.NOT_FOUND, "not_found")
            return None
        return folder, rel, target

    def _handle_book(self, query: dict[str, list[str]]) -> None:
        located = self._book_locator(query)
        if located is None:
            return
        folder, rel, target = located
        if target.is_dir():
            abs_dir = target
            rel_dir = rel
            book_title = target.name
            is_file = False
        else:
            abs_dir = target.parent
            rel_dir = rel.rsplit("/", 1)[0] if "/" in rel else ""
            book_title = abs_dir.name
            is_file = True
        try:
            chapters = ebook.scan_chapters(abs_dir, rel_dir)
        except ebook.EbookError as exc:
            self._error(str(exc), HTTPStatus.BAD_REQUEST, "bad_book")
            return
        current = -1
        if is_file:
            for idx, item in enumerate(chapters):
                if item["path"] == rel:
                    current = idx
                    break
        self._json({
            "title": book_title,
            "folder_path": rel_dir,
            "eligible": len(chapters) >= 2,
            "count": len(chapters),
            "current": current,
            "chapters": ebook.chapter_meta(chapters),
        })

    def _handle_ebook(self, query: dict[str, list[str]]) -> None:
        located = self._book_locator(query)
        if located is None:
            return
        folder, rel, target = located
        if not target.is_dir():
            self._error("请选择一个存放 txt 章节的文件夹", HTTPStatus.BAD_REQUEST, "not_dir")
            return
        try:
            chapters = ebook.scan_chapters(target, rel)
            data = ebook.build_epub(target.name, chapters)
        except ebook.EbookError as exc:
            self._error(str(exc), HTTPStatus.BAD_REQUEST, "bad_book")
            return
        safe_name = re.sub(r'[\\/:*?"<>|\r\n]+', "_", target.name).strip(" .") or "book"
        filename = safe_name + ".epub"
        ascii_fallback = re.sub(r"[^A-Za-z0-9._-]+", "_", safe_name).strip("._") or "book"
        if not any(ch.isalnum() for ch in ascii_fallback):
            ascii_fallback = "book"
        extra = {
            "Content-Disposition": (
                f"attachment; filename=\"{ascii_fallback}.epub\"; "
                f"filename*=UTF-8''{urllib.parse.quote(filename, safe='')}"
            ),
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
        }
        self._headers(HTTPStatus.OK, "application/epub+zip", len(data), extra)
        if self.command == "HEAD":
            return
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, ConnectionError):
            self.close_connection = True

    # ---------- 整机新建文件夹 ----------

    def _handle_mkdir(self) -> None:
        data = self._read_json()
        fid = str(data.get("folder") or "")
        if fid != ROOT_ID:
            self._error("只有在「电脑磁盘」里才能新建文件夹", HTTPStatus.FORBIDDEN, "read_only")
            return
        if not self.state.config.allow_root:
            self._error("整机浏览已关闭", HTTPStatus.FORBIDDEN, "root_disabled")
            return
        rel = canonical_pc_rel(str(data.get("path") or ""))
        if not rel:
            self._error("请先进入一个磁盘或文件夹", HTTPStatus.BAD_REQUEST, "bad_path")
            return
        folder = {"id": ROOT_ID, "name": ROOT_NAME, "path": "", "virtual": True}
        target = self._resolve_request_path(folder, rel)
        if target is None:
            return
        if not target.is_dir():
            self._error("当前不是一个文件夹", HTTPStatus.BAD_REQUEST, "not_dir")
            return
        raw_name = str(data.get("name") or "").strip()
        if (not raw_name or raw_name in (".", "..")
                or any(ord(ch) < 32 or ch in '\\/:*?"<>|' for ch in raw_name)):
            self._error("文件夹名不能为空，也不能包含 \\ / : * ? \" < > |", HTTPStatus.BAD_REQUEST, "bad_name")
            return
        name = transfer.sanitize_component(raw_name)
        if not name:
            self._error("文件夹名不能为空，也不能包含 \\ / : * ? \" < > |", HTTPStatus.BAD_REQUEST, "bad_name")
            return
        dest = target / name
        if dest.exists():
            self._error("同名文件或文件夹已经存在", HTTPStatus.CONFLICT, "exists")
            return
        try:
            dest.mkdir()
        except PermissionError:
            raise
        except FileExistsError:
            self._error("同名文件或文件夹已经存在", HTTPStatus.CONFLICT, "exists")
            return
        except OSError as exc:
            self._error(f"新建文件夹失败：{exc}", HTTPStatus.INTERNAL_SERVER_ERROR, "mkdir_failed")
            return
        self._json({"ok": True, "name": name, "path": join_rel(rel, name), "folder": {"id": ROOT_ID, "name": ROOT_NAME}})

    # ---------- 上传（手机 -> 电脑） ----------

    def _upload_target_dir(self, target_id: str, rel: str) -> Path:
        target = self.state.config.get_upload_target(target_id)
        if not target:
            raise PermissionError("这个位置不允许上传")
        root = target["path"]
        if not os.path.isdir(root):
            if target["id"] == "dest":
                try:
                    os.makedirs(root, exist_ok=True)
                except OSError as exc:
                    raise PermissionError("无法创建默认上传文件夹") from exc
            else:
                raise FileNotFoundError("目标文件夹不存在，可能被移动或删除了")
        clean_rel = str(rel or "").replace("\\", "/").strip("/")
        dest = resolve_inside(root, clean_rel)
        if not dest.is_dir():
            raise FileNotFoundError("目标子文件夹不存在")
        return dest

    def _handle_upload_targets(self) -> None:
        self._json({"targets": self.state.config.upload_targets()})

    def _read_chunk_body(self) -> bytes:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = -1
        if length < 0 or length > transfer.MAX_CHUNK_BYTES:
            self._body_consumed = True
            raise BadPath("分片大小不合法")
        self._body_consumed = True
        chunks: list[bytes] = []
        remaining = length
        while remaining > 0:
            block = self.rfile.read(min(1024 * 1024, remaining))
            if not block:
                raise ConnectionError("连接中断")
            chunks.append(block)
            remaining -= len(block)
        return b"".join(chunks)

    def _handle_upload_init(self) -> None:
        data = self._read_json()
        filename = transfer.sanitize_filename(data.get("filename") or "未命名文件")
        try:
            size = int(data.get("size", -1))
        except (TypeError, ValueError):
            size = -1
        if size < 0 or size > 2 * 1024 ** 4:
            self._error("文件大小不合法", HTTPStatus.BAD_REQUEST, "bad_size")
            return
        target_id = str(data.get("target") or "dest")
        rel = str(data.get("path") or "").replace("\\", "/").strip("/")
        try:
            target_dir = self._upload_target_dir(target_id, rel)
        except PermissionError as exc:
            self._error(str(exc), HTTPStatus.FORBIDDEN, "not_writable")
            return
        except FileNotFoundError as exc:
            self._error(str(exc), HTTPStatus.NOT_FOUND, "not_found")
            return
        try:
            mtime = int(data.get("last_modified") or 0)
        except (TypeError, ValueError):
            mtime = 0
        if mtime > 10 ** 12:
            mtime //= 1000
        upload_id = transfer.new_upload_id()
        part = self.state.upload_tmp_dir / f"{upload_id}.part"
        try:
            part.touch()
        except OSError as exc:
            self._error(f"无法创建临时文件：{exc}", HTTPStatus.INTERNAL_SERVER_ERROR, "tmp_failed")
            return
        now = transfer.now_ts()
        job = {
            "id": upload_id,
            "device_name": transfer.default_device_name(self.headers.get("User-Agent", "")),
            "original_name": filename,
            "saved_name": None,
            "dest_dir": str(target_dir),
            "final_dir": str(target_dir.resolve()),
            "temp_path": str(part),
            "size": size,
            "received": 0,
            "chunk_size": transfer.CHUNK_SIZE,
            "client_mtime": mtime,
            "sha256": None,
            "status": "uploading",
            "error": None,
            "saved_path": None,
            "created_at": now,
            "updated_at": now,
            "completed_at": None,
        }
        self.state.db.create_upload(job)
        self._json({
            "upload_id": upload_id,
            "chunk_size": transfer.CHUNK_SIZE,
            "received": 0,
            "size": size,
            "status": "uploading",
            "name": filename,
            "target": target_id,
            "path": rel,
        })

    def _handle_upload_chunk(self, query: dict[str, list[str]]) -> None:
        upload_id = self._q(query, "id")
        if not upload_id:
            self._error("缺少上传编号", HTTPStatus.BAD_REQUEST, "bad_request")
            return
        try:
            offset = int(self._q(query, "offset", "-1"))
        except ValueError:
            offset = -1
        job = self.state.db.get_upload(upload_id)
        if not job:
            self._error("上传任务不存在", HTTPStatus.NOT_FOUND, "not_found")
            return
        if job["status"] in ("done", "duplicate"):
            self._json(transfer.public_job(job))
            return
        if job["status"] != "uploading":
            self._error("上传任务已经结束", HTTPStatus.CONFLICT, "upload_closed")
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = -1
        if length < 0 or length > transfer.MAX_CHUNK_BYTES:
            self.close_connection = True
            self._body_consumed = True
            self._error("分片太大", HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "chunk_too_large")
            return
        if offset < 0 or offset > job["received"] or offset + length > job["size"]:
            self._json({
                "error": "offset_mismatch",
                "message": "分片位置和已接收的进度对不上",
                "received": job["received"],
                "size": job["size"],
            }, status=HTTPStatus.CONFLICT)
            return
        data = self._read_chunk_body()
        if len(data) != length:
            self.close_connection = True
            return
        with self.state.job_lock(upload_id):
            job = self.state.db.get_upload(upload_id)
            if not job:
                self._error("上传任务不存在", HTTPStatus.NOT_FOUND, "not_found")
                return
            if job["status"] != "uploading":
                self._error("上传任务已经结束", HTTPStatus.CONFLICT, "upload_closed")
                return
            received = int(job["received"])
            if offset > received:
                self._json({
                    "error": "offset_mismatch", "message": "分片不连续",
                    "received": received, "size": job["size"],
                }, status=HTTPStatus.CONFLICT)
                return
            part = Path(job["temp_path"])
            if not part.exists():
                if received > 0:
                    self._error("临时文件丢失，请重新上传", HTTPStatus.CONFLICT, "temp_lost")
                    return
                part.parent.mkdir(parents=True, exist_ok=True)
                part.touch()
            if offset < received:
                overlap = min(received - offset, len(data))
                try:
                    with part.open("rb") as fh:
                        fh.seek(offset)
                        existing = fh.read(overlap)
                except OSError:
                    self._error("读取临时文件失败，请重试", HTTPStatus.CONFLICT, "temp_lost")
                    return
                if existing != data[:overlap]:
                    self._json({
                        "error": "chunk_mismatch",
                        "message": "重传的分片和已接收内容不一致，请重新开始",
                        "received": received, "size": job["size"],
                    }, status=HTTPStatus.CONFLICT)
                    return
            if offset + len(data) > received:
                try:
                    with part.open("r+b") as fh:
                        fh.seek(offset)
                        fh.write(data)
                        fh.flush()
                except OSError as exc:
                    self._error(f"写入临时文件失败：{exc}", HTTPStatus.INTERNAL_SERVER_ERROR, "write_failed")
                    return
                received = max(received, offset + len(data))
                self.state.db.update_upload(upload_id, received=received)
            self._json({
                "upload_id": upload_id,
                "status": "uploading",
                "received": received,
                "size": job["size"],
                "chunk_size": job["chunk_size"],
            })

    def _handle_upload_complete(self, query: dict[str, list[str]]) -> None:
        data = self._read_json()
        upload_id = str(data.get("id") or self._q(query, "id"))
        if not upload_id:
            self._error("缺少上传编号", HTTPStatus.BAD_REQUEST, "bad_request")
            return
        job = self.state.db.get_upload(upload_id)
        if not job:
            self._error("上传任务不存在", HTTPStatus.NOT_FOUND, "not_found")
            return
        if job["status"] == "uploading" and job["received"] < job["size"]:
            self._json({
                "error": "incomplete", "message": "文件还没有传完",
                "received": job["received"], "size": job["size"],
            }, status=HTTPStatus.CONFLICT)
            return
        try:
            result = transfer.finalize_job(self.state, upload_id)
        except (ValueError, RuntimeError) as exc:
            self._error(str(exc), HTTPStatus.CONFLICT, "finalize_failed")
            return
        self._json(result)

    def _handle_upload_cancel(self, query: dict[str, list[str]]) -> None:
        data = self._read_json()
        upload_id = str(data.get("id") or self._q(query, "id"))
        if not upload_id:
            self._error("缺少上传编号", HTTPStatus.BAD_REQUEST, "bad_request")
            return
        with self.state.job_lock(upload_id):
            job = self.state.db.get_upload(upload_id)
            if not job:
                self._error("上传任务不存在", HTTPStatus.NOT_FOUND, "not_found")
                return
            if job["status"] in ("done", "duplicate"):
                self._error("文件已经上传完成，不能取消", HTTPStatus.CONFLICT, "upload_closed")
                return
            transfer.remove_file_quietly(Path(job["temp_path"]))
            self.state.db.update_upload(upload_id, status="canceled", error="已取消", completed_at=transfer.now_ts())
            self._json(transfer.public_job(self.state.db.get_upload(upload_id)))

    def _handle_upload_status(self, query: dict[str, list[str]]) -> None:
        upload_id = self._q(query, "id")
        job = self.state.db.get_upload(upload_id) if upload_id else None
        if not job:
            self._error("上传任务不存在", HTTPStatus.NOT_FOUND, "not_found")
            return
        self._json(transfer.public_job(job))

    def _handle_history(self, query: dict[str, list[str]]) -> None:
        try:
            limit = int(self._q(query, "limit", "50"))
        except ValueError:
            limit = 50
        limit = max(1, min(limit, transfer.MAX_HISTORY))
        self._json({"items": self.state.db.history(limit)})

    # ---------- 静态页面 ----------

    def _serve_static(self, path: str) -> None:
        if path == "/":
            name = "index.html"
        elif path == "/manifest.webmanifest":
            name = "manifest.webmanifest"
        elif path == "/favicon.ico":
            name = "icon-192.png"
        elif path.startswith("/static/"):
            name = path[len("/static/"):]
            if not name or "/" in name or "\\" in name or name.startswith(".") or ".." in name:
                self._error("页面不存在", HTTPStatus.NOT_FOUND, "not_found")
                return
        else:
            self._error("页面不存在", HTTPStatus.NOT_FOUND, "not_found")
            return
        file_path = self.state.web_dir / name
        if not file_path.is_file():
            self._error("页面不存在", HTTPStatus.NOT_FOUND, "not_found")
            return
        data = file_path.read_bytes()
        ctype = STATIC_TYPES.get(file_path.suffix.lower(), "application/octet-stream")
        extra: dict[str, str] = {
            "Cache-Control": "no-cache",
            "Referrer-Policy": "no-referrer",
        }
        if file_path.suffix.lower() in (".html", ".webmanifest"):
            extra["Content-Security-Policy"] = CSP_APP
        self._send_bytes(data, status=200, ctype=ctype, extra=extra)

    # ---------- 文件与媒体 ----------

    def _handle_file(self, query: dict[str, list[str]]) -> None:
        folder = self._folder_or_error(query)
        if folder is None:
            return
        rel = self._q(query, "path").replace("\\", "/").strip("/")
        target = self._resolve_request_path(folder, rel)
        if target is None:
            return
        if not target.is_file():
            self._error("文件不存在", HTTPStatus.NOT_FOUND, "not_found")
            return
        download = self._q(query, "download").lower() in ("1", "true", "yes")
        self._serve_file(target, download=download)

    def _serve_file(self, target: Path, download: bool = False, mime: str | None = None) -> None:
        try:
            st = target.stat()
        except OSError:
            self._error("文件不存在", HTTPStatus.NOT_FOUND, "not_found")
            return
        size = st.st_size
        filename = target.name
        ext = file_ext(filename)
        if not download and ext in ACTIVE_INLINE_DOWNLOAD:
            download = True
        disposition = "attachment" if download else "inline"
        ctype = mime or guess_mime(target)
        etag = f'"{st.st_mtime_ns:x}-{size:x}"'
        last_mod = formatdate(st.st_mtime, usegmt=True)
        cache = "private, max-age=3600"
        base_extra: dict[str, str] = {
            "Accept-Ranges": "bytes",
            "Cache-Control": cache,
            "ETag": etag,
            "Last-Modified": last_mod,
            "Content-Disposition": content_disposition(disposition, filename),
            "Referrer-Policy": "no-referrer",
        }
        if ext in ("svg", "xml"):
            base_extra["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'"

        range_header = self.headers.get("Range")
        if_range = (self.headers.get("If-Range") or "").strip()
        if range_header and if_range and if_range not in (etag, last_mod):
            range_header = None

        if not range_header and self.headers.get("If-None-Match") == etag:
            self._headers(HTTPStatus.NOT_MODIFIED, ctype, None, base_extra)
            return

        parsed_range = parse_range(range_header, size) if range_header else None
        if parsed_range == "invalid":
            extra = dict(base_extra)
            extra["Content-Range"] = f"bytes */{size}"
            self._headers(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE, ctype, 0, extra)
            return

        if parsed_range is None:
            start, end = 0, size - 1
            status = HTTPStatus.OK
            length = size
            headers = base_extra
        else:
            start, end = parsed_range
            status = HTTPStatus.PARTIAL_CONTENT
            length = end - start + 1
            headers = dict(base_extra)
            headers["Content-Range"] = f"bytes {start}-{end}/{size}"

        self._headers(status, ctype, length, headers)
        if self.command == "HEAD" or length <= 0:
            return
        try:
            with target.open("rb") as fh:
                fh.seek(start)
                remaining = length
                while remaining > 0:
                    chunk = fh.read(min(CHUNK, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, ConnectionError):
            self.close_connection = True
        except OSError:
            self.close_connection = True

    # ---------- 缩略图 ----------

    def _handle_thumb(self, query: dict[str, list[str]]) -> None:
        folder = self._folder_or_error(query)
        if folder is None:
            return
        rel = self._q(query, "path").replace("\\", "/").strip("/")
        target = self._resolve_request_path(folder, rel)
        if target is None:
            return
        if not target.is_file():
            self._error("图片不存在", HTTPStatus.NOT_FOUND, "not_found")
            return
        ext = file_ext(target.name)
        if ext not in IMAGE_EXTS:
            self._error("不是图片", HTTPStatus.BAD_REQUEST, "not_image")
            return
        size_mode = self._q(query, "size", "grid")
        max_side = 1800 if size_mode == "view" else 480
        # 动图与矢量图直接给原图，保住动画和清晰度
        if ext in {"gif", "webp", "avif", "svg", "ico"} and size_mode == "view":
            self._serve_file(target, download=False)
            return
        if ext == "svg" or not has_pillow():
            self._serve_file(target, download=False)
            return
        try:
            st = target.stat()
        except OSError:
            self._error("图片不存在", HTTPStatus.NOT_FOUND, "not_found")
            return
        self.state.prepare_thumbs()
        name = thumb_key(folder["id"], rel, st.st_mtime_ns, st.st_size, max_side)
        dest = self.state.thumb_dir / name
        if not dest.exists():
            ok = make_thumbnail(target, dest, max_side)
            if not ok:
                # 解码失败（比如 HEIC 缺插件）就退回原文件
                self._serve_file(target, download=False)
                return
        try:
            data = dest.read_bytes()
        except OSError:
            self._serve_file(target, download=False)
            return
        self._send_bytes(
            data,
            status=200,
            ctype="image/jpeg",
            extra={"Cache-Control": "private, max-age=604800"},
        )

    # ---------- 整夹打包下载 ----------

    def _handle_zip(self, query: dict[str, list[str]]) -> None:
        folder = self._folder_or_error(query)
        if folder is None:
            return
        rel = self._q(query, "path").replace("\\", "/").strip("/")
        rel = "/".join(p for p in rel.split("/") if p)
        if folder.get("virtual"):
            rel = canonical_pc_rel(rel)
            if not rel or is_drive_only_rel(rel):
                self._error("整盘不能打包，请进入具体文件夹后再打包", HTTPStatus.BAD_REQUEST, "too_broad")
                return
        target = self._resolve_request_path(folder, rel)
        if target is None:
            return
        if not target.is_dir():
            self._error("只能打包文件夹", HTTPStatus.BAD_REQUEST, "not_dir")
            return

        root_name = folder["name"] if not rel else os.path.basename(str(target))
        arc_root = _safe_arc_name(root_name)

        files: list[tuple[Path, str, os.stat_result]] = []
        empty_dirs: list[str] = []
        stack: list[tuple[Path, str]] = [(target, arc_root)]
        while stack:
            cur_abs, cur_arc = stack.pop()
            try:
                with os.scandir(cur_abs) as it:
                    items = [e for e in it if not is_skipped_entry(e)]
            except OSError:
                if cur_abs == target:
                    raise
                continue
            items.sort(key=lambda e: e.name.casefold())
            if not items:
                empty_dirs.append(cur_arc + "/")
            for entry in items:
                child_abs = Path(entry.path)
                child_arc = f"{cur_arc}/{entry.name}"
                try:
                    if entry.is_dir(follow_symlinks=False):
                        stack.append((child_abs, child_arc))
                    elif entry.is_file(follow_symlinks=False):
                        st = entry.stat(follow_symlinks=False)
                        files.append((child_abs, child_arc, st))
                except OSError:
                    continue

        files.sort(key=lambda item: item[1].casefold())
        total_bytes = sum(st.st_size for _, _, st in files)
        zip_name = f"{_safe_arc_name(os.path.basename(str(target)) if rel else folder['name'])}.zip"

        headers = {
            "Content-Type": "application/zip",
            "Content-Disposition": content_disposition("attachment", zip_name),
            "Cache-Control": "no-store",
            "Connection": "close",
            "X-File-Count": str(len(files)),
            "X-Total-Bytes": str(total_bytes),
        }
        self.send_response(HTTPStatus.OK)
        for key, value in headers.items():
            self.send_header(key, value)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.close_connection = True
        if self.command == "HEAD":
            return

        sink = _Unseekable(self.wfile)
        try:
            with zipfile.ZipFile(
                sink,
                mode="w",
                compression=zipfile.ZIP_DEFLATED,
                allowZip64=True,
                strict_timestamps=False,
            ) as zf:
                for path in empty_dirs:
                    try:
                        info = zipfile.ZipInfo(path, date_time=time.localtime()[:6])
                        info.external_attr = (0o40775 << 16) | 0x10
                        zf.writestr(info, b"")
                    except Exception:
                        continue
                for abs_path, arcname, st in files:
                    ext = file_ext(abs_path.name)
                    method = zipfile.ZIP_DEFLATED if ext in COMPRESSIBLE_EXTS or ext == "" else zipfile.ZIP_STORED
                    try:
                        zf.write(abs_path, arcname=arcname, compress_type=method)
                    except (OSError, ValueError):
                        continue
            sink.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, ConnectionError):
            pass
        except Exception:
            if self.state.debug:
                traceback.print_exc()


def lan_urls(port: int) -> list[str]:
    return [f"http://{ip}:{port}/" for ip in private_ipv4_addresses()]