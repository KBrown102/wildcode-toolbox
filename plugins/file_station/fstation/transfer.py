"""上传任务：分片写入、整文件校验、重名保护、历史记录。

原「局域网同步」的上传引擎并进文件站后用同一套访问码登录；
临时分片放在数据目录 upload_tmp 下，完成后再挪到目标文件夹。
"""

from __future__ import annotations

import contextlib
import errno
import hashlib
import os
import re
import secrets
import sqlite3
import threading
import time
import shutil
from pathlib import Path
from typing import Any

CHUNK_SIZE = 4 * 1024 * 1024
MAX_CHUNK_BYTES = 16 * 1024 * 1024
MAX_HISTORY = 100

RESERVED_WINDOWS_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
    "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9",
}
INVALID_NAME_CHARS = set('<>:"/\\|?*')


def now_ts() -> int:
    return int(time.time())


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            block = fh.read(1024 * 1024)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


def sanitize_filename(name: Any, fallback: str = "未命名文件") -> str:
    if not isinstance(name, str):
        name = str(name or "")
    name = os.path.basename(name.replace("\\", "/"))
    cleaned = []
    for ch in name:
        if ord(ch) < 32 or ch in INVALID_NAME_CHARS:
            cleaned.append("_")
        else:
            cleaned.append(ch)
    name = "".join(cleaned).strip().rstrip(". ")
    if not name or name in (".", ".."):
        name = fallback
    if len(name) > 150:
        stem, ext = os.path.splitext(name)
        ext = ext[:20]
        name = stem[: max(1, 150 - len(ext))] + ext
    stem, ext = os.path.splitext(name)
    if stem.upper() in RESERVED_WINDOWS_NAMES:
        name = "_" + name
    return name


def sanitize_component(text: Any) -> str:
    text = str(text or "").strip().strip(".")
    if not text:
        return ""
    text = "".join("_" if (ord(ch) < 32 or ch in INVALID_NAME_CHARS) else ch for ch in text)
    text = text.strip().rstrip(". ")
    if text.upper() in RESERVED_WINDOWS_NAMES:
        text = "_" + text
    return text[:60]


def next_available_path(folder: Path, filename: str) -> Path:
    candidate = folder / filename
    if not candidate.exists():
        return candidate
    stem, ext = os.path.splitext(filename)
    for i in range(1, 10000):
        candidate = folder / f"{stem} ({i}){ext}"
        if not candidate.exists():
            return candidate
    raise OSError("同名文件过多，无法生成新文件名")


def remove_file_quietly(path: Path | None) -> None:
    if not path:
        return
    try:
        Path(path).unlink(missing_ok=True)
    except OSError:
        pass


def default_device_name(user_agent: str) -> str:
    ua = user_agent or ""
    if "iPhone" in ua:
        return "iPhone"
    if "iPad" in ua:
        return "iPad"
    if "Android" in ua:
        return "Android 手机"
    if "Macintosh" in ua:
        return "Mac"
    if "Windows" in ua:
        return "Windows 电脑"
    return "浏览器设备"


class Database:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.path), timeout=20)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=20000")
        return conn

    @contextlib.contextmanager
    def tx(self):
        conn = self.connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self.tx() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS uploads (
                    id TEXT PRIMARY KEY,
                    device_name TEXT,
                    original_name TEXT NOT NULL,
                    saved_name TEXT,
                    dest_dir TEXT NOT NULL,
                    final_dir TEXT,
                    temp_path TEXT NOT NULL,
                    size INTEGER NOT NULL,
                    received INTEGER NOT NULL DEFAULT 0,
                    chunk_size INTEGER NOT NULL,
                    client_mtime INTEGER DEFAULT 0,
                    sha256 TEXT,
                    status TEXT NOT NULL,
                    error TEXT,
                    saved_path TEXT,
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL,
                    completed_at INTEGER
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_uploads_created ON uploads(created_at DESC)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_uploads_hash ON uploads(sha256, final_dir, status)")

    def create_upload(self, job: dict) -> None:
        cols = (
            "id", "device_name", "original_name", "saved_name", "dest_dir", "final_dir",
            "temp_path", "size", "received", "chunk_size", "client_mtime", "sha256",
            "status", "error", "saved_path", "created_at", "updated_at", "completed_at",
        )
        values = [job.get(c) for c in cols]
        with self.tx() as conn:
            conn.execute(
                f"INSERT INTO uploads({','.join(cols)}) VALUES({','.join('?' for _ in cols)})",
                values,
            )

    def get_upload(self, upload_id: str):
        with self.tx() as conn:
            return conn.execute("SELECT * FROM uploads WHERE id=?", (upload_id,)).fetchone()

    def update_upload(self, upload_id: str, **fields: Any) -> None:
        allowed = {
            "saved_name", "final_dir", "received", "sha256", "status", "error",
            "saved_path", "completed_at", "updated_at", "temp_path", "dest_dir",
        }
        updates = {k: v for k, v in fields.items() if k in allowed}
        if not updates:
            return
        updates.setdefault("updated_at", now_ts())
        sql = "UPDATE uploads SET " + ", ".join(f"{k}=?" for k in updates) + " WHERE id=?"
        with self.tx() as conn:
            conn.execute(sql, [*updates.values(), upload_id])

    def find_done_by_hash(self, final_dir: str, sha256: str, size: int):
        with self.tx() as conn:
            return conn.execute(
                "SELECT * FROM uploads WHERE status='done' AND final_dir=? AND sha256=? AND size=? "
                "ORDER BY completed_at DESC LIMIT 1",
                (final_dir, sha256, size),
            ).fetchone()

    def history(self, limit: int = 60) -> list[dict]:
        limit = max(1, min(limit, MAX_HISTORY))
        with self.tx() as conn:
            rows = conn.execute(
                "SELECT id, original_name, saved_name, dest_dir, final_dir, size, sha256, status, error, "
                "saved_path, created_at, completed_at, device_name "
                "FROM uploads WHERE status IN ('done','duplicate','error') "
                "ORDER BY COALESCE(completed_at, updated_at) DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def jobs_to_cleanup(self, older_than: int):
        with self.tx() as conn:
            return conn.execute(
                "SELECT * FROM uploads WHERE status IN ('uploading','finalizing','error','canceled') AND updated_at<?",
                (older_than,),
            ).fetchall()


def public_job(job) -> dict[str, Any]:
    return {
        "upload_id": job["id"],
        "status": job["status"],
        "received": job["received"],
        "size": job["size"],
        "chunk_size": job["chunk_size"],
        "original_name": job["original_name"],
        "saved_name": job["saved_name"],
        "saved_path": job["saved_path"],
        "sha256": job["sha256"],
        "error": job["error"],
    }


def new_upload_id() -> str:
    return secrets.token_hex(16)


def cleanup_old_jobs(db: Database, cutoff: int) -> None:
    try:
        rows = db.jobs_to_cleanup(cutoff)
    except sqlite3.Error:
        return
    for row in rows:
        remove_file_quietly(Path(row["temp_path"]) if row["temp_path"] else None)
        if row["status"] in ("uploading", "finalizing"):
            db.update_upload(row["id"], status="canceled", updated_at=now_ts(), error="超时清理")


def finalize_job(state: Any, job_id: str) -> dict[str, Any]:
    lock = state.job_lock(job_id)
    with lock:
        job = state.db.get_upload(job_id)
        if not job:
            raise ValueError("上传任务不存在")
        if job["status"] in ("done", "duplicate", "error", "canceled"):
            return public_job(job)
        if job["received"] < job["size"]:
            raise RuntimeError("文件还没有传完")
        part = Path(job["temp_path"])
        if not part.is_file():
            state.db.update_upload(job_id, status="error", error="临时文件已丢失，请重新上传", completed_at=now_ts())
            return public_job(state.db.get_upload(job_id))

        state.db.update_upload(job_id, status="finalizing", updated_at=now_ts())
        try:
            part_size = part.stat().st_size
            if part_size != job["size"]:
                raise OSError(f"文件大小不一致（{part_size} != {job['size']}）")
            digest = sha256_file(part)
            base_dir = Path(job["dest_dir"])
            try:
                base_dir.mkdir(parents=True, exist_ok=True)
            except OSError:
                raise PermissionError("无法访问目标文件夹")
            final_dir = base_dir.resolve()
            final_dir_str = str(final_dir)

            existing = state.db.find_done_by_hash(final_dir_str, digest, job["size"])
            if existing and existing["saved_path"] and Path(existing["saved_path"]).is_file():
                remove_file_quietly(part)
                state.db.update_upload(
                    job_id, status="duplicate", sha256=digest,
                    saved_path=existing["saved_path"], saved_name=existing["saved_name"],
                    final_dir=final_dir_str, completed_at=now_ts(), error=None,
                )
                return public_job(state.db.get_upload(job_id))

            safe_name = sanitize_filename(job["original_name"])
            with state.move_lock:
                candidate = final_dir / safe_name
                if candidate.exists():
                    if candidate.is_file() and candidate.stat().st_size == job["size"] and sha256_file(candidate) == digest:
                        remove_file_quietly(part)
                        state.db.update_upload(
                            job_id, status="duplicate", sha256=digest,
                            saved_path=str(candidate), saved_name=candidate.name,
                            final_dir=final_dir_str, completed_at=now_ts(), error=None,
                        )
                        return public_job(state.db.get_upload(job_id))
                    candidate = next_available_path(final_dir, safe_name)
                try:
                    os.replace(part, candidate)
                except OSError as exc:
                    if getattr(exc, "winerror", None) == 17 or getattr(exc, "errno", None) == errno.EXDEV:
                        shutil.move(str(part), str(candidate))
                    else:
                        raise
            state.db.update_upload(
                job_id, status="done", sha256=digest,
                saved_path=str(candidate), saved_name=candidate.name,
                final_dir=final_dir_str, completed_at=now_ts(), error=None,
            )
            return public_job(state.db.get_upload(job_id))
        except Exception as exc:  # noqa: BLE001
            remove_file_quietly(part)
            msg = str(exc) or type(exc).__name__
            state.db.update_upload(job_id, status="error", error=msg, completed_at=now_ts())
            return public_job(state.db.get_upload(job_id))