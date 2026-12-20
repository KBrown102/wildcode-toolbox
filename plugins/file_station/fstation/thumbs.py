"""图片缩略图，装了 Pillow 才启用；没装时服务端直接回原图。"""

from __future__ import annotations

import hashlib
import os
import tempfile
from pathlib import Path


def has_pillow() -> bool:
    try:
        import PIL  # noqa: F401

        return True
    except Exception:
        return False


def thumb_key(folder_id: str, rel_path: str, mtime_ns: int, size: int, max_side: int) -> str:
    raw = f"{folder_id}|{rel_path}|{mtime_ns}|{size}|{max_side}".encode("utf-8", "surrogatepass")
    return hashlib.sha1(raw).hexdigest() + ".jpg"


def make_thumbnail(src: Path, dest: Path, max_side: int) -> bool:
    """把 src 缩成最长边 max_side 的 JPEG。失败返回 False。"""
    try:
        from PIL import Image, ImageOps
    except Exception:
        return False
    try:
        Image.MAX_IMAGE_PIXELS = 120_000_000
        with Image.open(src) as im:
            # JPEG 可以先按目标尺寸草稿解码，省内存
            try:
                im.draft("RGB", (max_side, max_side))
            except Exception:
                pass
            try:
                im.seek(0)
            except Exception:
                pass
            im = ImageOps.exif_transpose(im)
            im.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
            has_alpha = im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info)
            if has_alpha:
                rgba = im.convert("RGBA")
                bg = Image.new("RGB", rgba.size, (255, 253, 248))
                bg.paste(rgba, mask=rgba.split()[-1])
                out = bg
            else:
                out = im.convert("RGB")
            dest.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp_name = tempfile.mkstemp(prefix=".thumb-", suffix=".jpg", dir=str(dest.parent))
            os.close(fd)
            try:
                out.save(tmp_name, "JPEG", quality=82, optimize=True, progressive=True)
                os.replace(tmp_name, dest)
            finally:
                try:
                    if os.path.exists(tmp_name):
                        os.remove(tmp_name)
                except OSError:
                    pass
        return True
    except Exception:
        return False


def prune_thumbs(thumb_dir: Path, keep: int = 800, max_age_days: int = 45) -> None:
    """缩略图缓存太多/太旧时顺手清一批，失败不影响主流程。"""
    try:
        files = [p for p in thumb_dir.glob("*.jpg") if p.is_file()]
        if len(files) <= keep:
            return
        now = __import__("time").time()
        files.sort(key=lambda p: p.stat().st_mtime)
        for p in files[: max(0, len(files) - keep)]:
            try:
                if now - p.stat().st_mtime > max_age_days * 86400 or len(files) > keep * 2:
                    p.unlink(missing_ok=True)
            except OSError:
                pass
    except Exception:
        pass