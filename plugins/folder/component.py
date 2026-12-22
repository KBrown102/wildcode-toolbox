# -*- coding: utf-8 -*-
"""文件夹组件：本机目录浏览、预览、打开定位。

不常驻，也不启动任何后台服务：界面每次调用现算，关掉窗口就什么都不剩。
外壳侧入口：
    /rpc/plugin_detail("folder")                       取磁盘、常用位置、书签
    /rpc/plugin_action("folder", "folder_list", {...})  列目录
    /rpc/plugin_action("folder", "folder_preview", ...) 出预览数据
    /folder_raw?p=...&t=...                             原始字节（图片/PDF/音视频）

写文件的能力只有「新建文件夹」和「复制路径」；删除、移动、重命名一律不做，
真要动文件走资源管理器或文件粉碎组件。
"""

import base64
import ctypes
import io
import os
import shutil
import subprocess
import zipfile

MAX_ENTRIES = 3000        # 一次最多回给前端的条目数，再多让用户筛选
TEXT_LIMIT = 256 * 1024   # 文本预览最多读这么多字节
ARCHIVE_LIMIT = 400       # 压缩包清单最多列这么多条

IMAGE_EXTS = {"png", "jpg", "jpeg", "gif", "webp", "bmp", "ico", "svg", "avif", "jfif"}
VIDEO_EXTS = {"mp4", "webm", "m4v", "mov"}
AUDIO_EXTS = {"mp3", "wav", "m4a", "aac", "flac", "ogg", "opus"}
ARCHIVE_EXTS = {"zip", "tar", "gz", "tgz", "7z", "rar", "xz", "bz2", "cab", "iso"}
TEXT_EXTS = {
    "txt", "md", "markdown", "log", "csv", "tsv", "json", "jsonc", "yml", "yaml",
    "xml", "ini", "conf", "cfg", "toml", "properties", "env", "gitignore",
    "py", "pyw", "js", "mjs", "cjs", "ts", "jsx", "tsx", "vue", "svelte",
    "html", "htm", "css", "scss", "less", "sass",
    "bat", "cmd", "ps1", "psm1", "sh", "bash", "zsh", "fish",
    "c", "h", "cpp", "hpp", "cc", "cs", "java", "kt", "go", "rs", "php", "rb",
    "sql", "lua", "swift", "dart", "r", "m", "mm", "asm", "s", "gradle", "cmake",
    "spec", "vcxproj", "sln", "reg", "nsi", "iss", "ahk", "vbs",
}
ICON_EXTS = {"exe", "lnk", "ico", "msi", "bat", "cmd", "ps1", "url"}

# User Shell Folders 里的键名：key -> (显示名, 注册表值名, 兜底目录名)
KNOWN_PLACES = [
    ("desktop", "桌面", "Desktop", "Desktop"),
    ("downloads", "下载", "{374DE290-123F-4565-9164-39C4925E467B}", "Downloads"),
    ("documents", "文档", "Personal", "Documents"),
    ("pictures", "图片", "My Pictures", "Pictures"),
    ("music", "音乐", "My Music", "Music"),
    ("videos", "视频", "My Video", "Videos"),
    ("home", "主目录", "", ""),
]


def _np(path):
    """规范成系统认得的绝对路径（去尾部反斜杠，保留盘符根）。"""
    if not path:
        return ""
    path = os.path.abspath(os.path.expandvars(os.path.expanduser(path.strip().strip('"'))))
    if len(path) > 3 and path.endswith("\\"):
        path = path.rstrip("\\")
    return path


def _hidden(st, name):
    if name.startswith("."):
        return True
    return bool(getattr(st, "st_file_attributes", 0) & 0x2)


def _nat(name):
    """自然排序键：img2 排在 img10 前面。"""
    out = []
    digits = ""
    for ch in name.lower():
        if ch.isdigit():
            digits += ch
            continue
        if digits:
            out.append((1, int(digits), ""))
            digits = ""
        out.append((0, -1, ch))
    if digits:
        out.append((1, int(digits), ""))
    return out


def _fmt_ext(name):
    ext = os.path.splitext(name)[1]
    return ext[1:].lower() if ext else ""


def _user_shell_folders():
    """读注册表拿真实的桌面/下载/文档路径，读不到就按 %USERPROFILE% 猜。"""
    values = {}
    try:
        import winreg
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders",
        )
        for _, _, reg_name, _ in KNOWN_PLACES:
            if not reg_name:
                continue
            try:
                raw, _kind = winreg.QueryValueEx(key, reg_name)
            except OSError:
                continue
            values[reg_name] = os.path.expandvars(str(raw))
        key.Close()
    except Exception:  # noqa: BLE001
        pass
    return values


def _known_places(keys):
    """把配置里的 ['desktop', 'home', {...}] 解析成 [{key, name, path}]。"""
    registry = _user_shell_folders()
    profile = os.environ.get("USERPROFILE") or os.path.expanduser("~")
    table = {}
    for key, label, reg_name, fallback in KNOWN_PLACES:
        if key == "home":
            path = profile
        else:
            path = registry.get(reg_name) or os.path.join(profile, fallback)
        table[key] = (label, _np(path))

    out = []
    seen = set()
    for item in keys or []:
        if isinstance(item, dict):
            path = _np(item.get("path") or "")
            name = str(item.get("name") or "").strip() or os.path.basename(path) or path
            key = "custom"
        else:
            entry = table.get(str(item))
            if not entry:
                continue
            name, path = entry
            key = str(item)
        if not path or not os.path.isdir(path):
            continue
        low = path.lower()
        if low in seen:
            continue
        seen.add(low)
        out.append({"key": key, "name": name, "path": path})
    return out


def _set_clipboard(text):
    """把文本塞进剪贴板（不经过命令行，中文和长路径都不会被拆坏）。"""
    u32 = ctypes.windll.user32
    k32 = ctypes.windll.kernel32
    CF_UNICODETEXT = 13
    GMEM_MOVEABLE = 0x0002
    k32.GlobalAlloc.restype = ctypes.c_void_p
    k32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
    k32.GlobalLock.restype = ctypes.c_void_p
    k32.GlobalLock.argtypes = [ctypes.c_void_p]
    k32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    k32.GlobalFree.argtypes = [ctypes.c_void_p]
    u32.SetClipboardData.restype = ctypes.c_void_p
    u32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]

    if not u32.OpenClipboard(None):
        return False
    try:
        u32.EmptyClipboard()
        buf = ctypes.create_unicode_buffer(text)
        size = ctypes.sizeof(buf)
        handle = k32.GlobalAlloc(GMEM_MOVEABLE, size)
        if not handle:
            return False
        ptr = k32.GlobalLock(handle)
        if not ptr:
            k32.GlobalFree(handle)
            return False
        ctypes.memmove(ptr, buf, size)
        k32.GlobalUnlock(handle)
        if not u32.SetClipboardData(CF_UNICODETEXT, handle):
            k32.GlobalFree(handle)
            return False
        return True
    finally:
        u32.CloseClipboard()


class FolderManager:
    """组件主体。方法都无状态，可被 RPC 线程随意调用。"""

    # ---------------------------------------------------------------- 位置
    def drives(self):
        out = []
        try:
            mask = ctypes.windll.kernel32.GetLogicalDrives()
        except Exception:  # noqa: BLE001
            mask = 0
        for index in range(26):
            if not mask & (1 << index):
                continue
            root = "%s:\\" % chr(65 + index)
            try:
                kind = ctypes.windll.kernel32.GetDriveTypeW(ctypes.c_wchar_p(root))
            except Exception:  # noqa: BLE001
                kind = 3
            label = ""
            try:
                name_buf = ctypes.create_unicode_buffer(261)
                fs_buf = ctypes.create_unicode_buffer(261)
                ok = ctypes.windll.kernel32.GetVolumeInformationW(
                    ctypes.c_wchar_p(root), name_buf, 261, None, None, None, fs_buf, 261)
                if ok:
                    label = name_buf.value.strip()
            except Exception:  # noqa: BLE001
                pass
            total = 0
            free = 0
            try:
                usage = shutil.disk_usage(root)
                total, free = int(usage.total), int(usage.free)
            except OSError:
                pass
            out.append({
                "path": root,
                "name": "%s %s" % (label, root[0] + ":") if label else root[0] + ":",
                "label": label,
                "kind": {2: "可移动", 3: "本地磁盘", 4: "网络", 5: "光驱", 6: "内存盘"}.get(kind, "磁盘"),
                "total": total,
                "free": free,
                "ready": bool(total),
            })
        return out

    def state(self, values=None):
        values = values or {}
        return {
            "ok": True,
            "home": _np(os.environ.get("USERPROFILE") or os.path.expanduser("~")),
            "drives": self.drives(),
            "places": _known_places(values.get("places")),
            "sep": os.sep,
        }

    # ---------------------------------------------------------------- 列表
    def list_dir(self, path, show_hidden=False, sort_by="name", sort_desc=False):
        path = _np(path)
        if not path:
            return {"ok": False, "reason": "路径是空的", "path": ""}
        if not os.path.exists(path):
            return {"ok": False, "reason": "这个位置不在了：%s" % path, "path": path}
        if not os.path.isdir(path):
            return {"ok": False, "reason": "这不是文件夹：%s" % path, "path": path}
        try:
            it = os.scandir(path)
        except PermissionError:
            return {"ok": False, "reason": "没有权限读这个文件夹", "path": path}
        except OSError as exc:
            return {"ok": False, "reason": str(exc), "path": path}

        entries = []
        truncated = False
        try:
            with it:
                for item in it:
                    try:
                        st = item.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    hidden = _hidden(st, item.name)
                    if hidden and not show_hidden:
                        continue
                    is_dir = item.is_dir(follow_symlinks=False)
                    try:
                        link = item.is_symlink() or bool(
                            getattr(st, "st_reparse_tag", 0))
                    except OSError:
                        link = False
                    entries.append({
                        "name": item.name,
                        "path": os.path.join(path, item.name),
                        "dir": is_dir,
                        "size": 0 if is_dir else int(getattr(st, "st_size", 0) or 0),
                        "mtime": float(getattr(st, "st_mtime", 0) or 0),
                        "ext": "" if is_dir else _fmt_ext(item.name),
                        "hidden": hidden,
                        "link": link,
                    })
                    if len(entries) > MAX_ENTRIES:
                        truncated = True
                        entries = entries[:MAX_ENTRIES]
                        break
        except OSError as exc:
            return {"ok": False, "reason": str(exc), "path": path}

        reverse = bool(sort_desc)
        if sort_by == "mtime":
            entries.sort(key=lambda e: e["mtime"], reverse=not reverse)
        elif sort_by == "size":
            entries.sort(key=lambda e: e["size"], reverse=not reverse)
        else:
            entries.sort(key=lambda e: _nat(e["name"]), reverse=reverse)
        entries.sort(key=lambda e: not e["dir"])  # 文件夹永远在前

        parent = os.path.dirname(path.rstrip("\\")) or ""
        if len(path) <= 3:
            parent = ""
        total_size = sum(e["size"] for e in entries if not e["dir"])
        return {
            "ok": True,
            "path": path,
            "parent": parent,
            "entries": entries,
            "truncated": truncated,
            "total": len(entries),
            "totalSize": total_size,
            "dirCount": sum(1 for e in entries if e["dir"]),
            "fileCount": sum(1 for e in entries if not e["dir"]),
        }

    # ---------------------------------------------------------------- 预览
    def _info(self, path):
        st = os.stat(path)
        return {
            "path": path,
            "name": os.path.basename(path.rstrip("\\")) or path,
            "dir": os.path.isdir(path),
            "size": 0 if os.path.isdir(path) else int(st.st_size),
            "mtime": float(st.st_mtime),
            "ext": "" if os.path.isdir(path) else _fmt_ext(path),
        }

    def preview(self, path):
        path = _np(path)
        if not path or not os.path.exists(path):
            return {"ok": False, "reason": "文件不在了：%s" % path}
        try:
            info = self._info(path)
        except OSError as exc:
            return {"ok": False, "reason": str(exc)}

        if info["dir"]:
            return {"ok": True, "kind": "dir", "info": info}

        ext = info["ext"]
        if ext in IMAGE_EXTS:
            return {"ok": True, "kind": "image", "info": info, "raw": True}
        if ext in VIDEO_EXTS:
            return {"ok": True, "kind": "video", "info": info, "raw": True}
        if ext in AUDIO_EXTS:
            return {"ok": True, "kind": "audio", "info": info, "raw": True}
        if ext == "pdf":
            return {"ok": True, "kind": "pdf", "info": info, "raw": True}
        if ext in TEXT_EXTS:
            return self._preview_text(path, info)
        if ext in ARCHIVE_EXTS:
            return self._preview_archive(path, info)
        if ext in ICON_EXTS:
            return self._preview_icon(path, info)
        return {
            "ok": True,
            "kind": "binary",
            "info": info,
            "hint": "这个格式不在这里展开，点「用默认程序打开」看。",
        }

    def _preview_text(self, path, info):
        try:
            with open(path, "rb") as handle:
                chunk = handle.read(TEXT_LIMIT + 1)
        except OSError as exc:
            return {"ok": False, "reason": str(exc), "info": info}
        truncated = len(chunk) > TEXT_LIMIT
        chunk = chunk[:TEXT_LIMIT]
        if b"\x00" in chunk[:8192]:
            return {
                "ok": True,
                "kind": "binary",
                "info": info,
                "hint": "文件里是二进制内容，按文本显示没有意义。",
            }
        text = ""
        encoding = ""
        for codec in ("utf-8-sig", "gbk", "utf-16"):
            try:
                text = chunk.decode(codec, "strict")
                encoding = codec.replace("-sig", "").upper()
                break
            except (UnicodeDecodeError, LookupError):
                continue
        if not encoding:
            text = chunk.decode("utf-8", "replace")
            encoding = "带损 UTF-8"
        return {
            "ok": True,
            "kind": "text",
            "info": info,
            "text": text,
            "encoding": encoding,
            "truncated": truncated,
            "limit": TEXT_LIMIT,
            "lines": text.count("\n") + (0 if text.endswith("\n") else 1),
        }

    def _preview_archive(self, path, info):
        ext = info["ext"]
        entries = []
        note = ""
        error = ""
        truncated = False
        try:
            if ext == "zip":
                with zipfile.ZipFile(path) as archive:
                    for item in archive.infolist():
                        entries.append({
                            "name": item.filename,
                            "dir": item.is_dir(),
                            "size": int(item.file_size),
                        })
                        if len(entries) >= ARCHIVE_LIMIT:
                            truncated = True
                            break
            elif ext in ("tar", "tgz") or (ext == "gz" and path.lower().endswith(".tar.gz")):
                import tarfile
                with tarfile.open(path) as archive:
                    for item in archive:
                        entries.append({
                            "name": item.name,
                            "dir": item.isdir(),
                            "size": int(item.size),
                        })
                        if len(entries) >= ARCHIVE_LIMIT:
                            truncated = True
                            break
            else:
                note = "这个压缩格式系统自带的库读不了清单，双击用压缩软件打开看。"
        except Exception as exc:  # noqa: BLE001
            error = "%s: %s" % (type(exc).__name__, exc)
        return {
            "ok": True,
            "kind": "archive",
            "info": info,
            "entries": entries,
            "truncated": truncated,
            "note": note,
            "error": error,
        }

    def _preview_icon(self, path, info):
        data = ""
        try:
            from modules.icon_extract import get_icon_for_path
            image = get_icon_for_path(path, 96)
            if image is not None:
                buffer = io.BytesIO()
                image.convert("RGBA").save(buffer, "PNG")
                data = "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()
        except Exception:  # noqa: BLE001
            data = ""
        return {"ok": True, "kind": "icon", "info": info, "icon": data}

    # ---------------------------------------------------------------- 动作
    def open_path(self, path):
        path = _np(path)
        if not path or not os.path.exists(path):
            return {"ok": False, "reason": "文件不在了"}
        try:
            os.startfile(path)  # noqa: S606 - 交给系统默认程序
        except OSError as exc:
            return {"ok": False, "reason": str(exc)}
        return {"ok": True}

    def reveal(self, path):
        path = _np(path)
        if not path or not os.path.exists(path):
            return {"ok": False, "reason": "文件不在了"}
        try:
            subprocess.Popen(["explorer.exe", "/select,%s" % os.path.normpath(path)])
        except OSError as exc:
            return {"ok": False, "reason": str(exc)}
        return {"ok": True}

    def copy_path(self, path):
        path = _np(path)
        if not path:
            return {"ok": False, "reason": "路径是空的"}
        return {"ok": _set_clipboard(path), "path": path}

    def mkdir(self, parent, name):
        parent = _np(parent)
        name = (name or "").strip().strip(".")
        if not parent or not os.path.isdir(parent):
            return {"ok": False, "reason": "父目录不在了"}
        if not name or any(ch in name for ch in '\\/:*?"<>|'):
            return {"ok": False, "reason": "名字里有不能用的字符"}
        target = os.path.join(parent, name)
        if os.path.exists(target):
            return {"ok": False, "reason": "这里已经有同名文件或文件夹"}
        try:
            os.makedirs(target)
        except OSError as exc:
            return {"ok": False, "reason": str(exc)}
        return {"ok": True, "path": target}

    def info(self, path):
        path = _np(path)
        if not path or not os.path.exists(path):
            return {"ok": False, "reason": "文件不在了"}
        try:
            return {"ok": True, "info": self._info(path)}
        except OSError as exc:
            return {"ok": False, "reason": str(exc)}


def create(root, hooks):  # noqa: ARG001 - 外壳统一按这个签名造对象
    return FolderManager()
