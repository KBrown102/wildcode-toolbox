# -*- coding: utf-8 -*-
"""文件搜索组件（类 Everything 的本机文件名搜索）。

索引只收路径名、大小、修改时间、隐藏/目录属性，不读任何文件内容。
结构全部是紧凑的字节数组 + array，查询直接在 C 层跑正则，1M 条目也扛得住：
    _buf    原始大小写路径，UTF-8，每条一行（Windows 文件名不含 \\n）
    _lo_buf 小写路径，同样每条一行，查询只扫这一份
    _off / _loff  每条在 _buf / _lo_buf 里的起始偏移（末尾多一个哨兵）
    _sizes / _mtimes / _flags  大小、修改时间、标志位（1 目录 2 隐藏/系统 4 墓碑）

实时更新：每个固定盘根挂一个 ReadDirectoryChangesW 监听线程，新增/删除/改名
实时写进索引；修改事件不处理，查询结果落盘前对命中的前几百条现 stat 一次，
大小与时间永远是新的。缓冲区溢出或目录改名丢消息时整盘重建兜底。
"""
import array
import bisect
import collections
import ctypes
import json
import os
import re
import shutil
import stat as stat_mod
import struct
import subprocess
import threading
import time
from ctypes import wintypes

# ---------------------------------------------------------------- Windows API
_k32 = ctypes.WinDLL("kernel32", use_last_error=True)

_k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                             wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD,
                             wintypes.HANDLE]
_k32.CreateFileW.restype = wintypes.HANDLE
_k32.ReadDirectoryChangesW.argtypes = [wintypes.HANDLE, wintypes.LPVOID,
                                       wintypes.DWORD, wintypes.BOOL, wintypes.DWORD,
                                       ctypes.POINTER(wintypes.DWORD),
                                       wintypes.LPVOID, wintypes.LPVOID]
_k32.ReadDirectoryChangesW.restype = wintypes.BOOL
_k32.CancelIoEx.argtypes = [wintypes.HANDLE, wintypes.LPVOID]
_k32.CancelIoEx.restype = wintypes.BOOL
_k32.CloseHandle.argtypes = [wintypes.HANDLE]
_k32.CloseHandle.restype = wintypes.BOOL
_k32.GetLogicalDrives.argtypes = []
_k32.GetLogicalDrives.restype = wintypes.DWORD
_k32.GetDriveTypeW.argtypes = [wintypes.LPCWSTR]
_k32.GetDriveTypeW.restype = wintypes.UINT
_k32.GetVolumeInformationW.argtypes = [
    wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD,
    ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD),
    ctypes.POINTER(wintypes.DWORD), wintypes.LPWSTR, wintypes.DWORD,
]
_k32.GetVolumeInformationW.restype = wintypes.BOOL

DRIVE_FIXED = 3
FILE_ATTRIBUTE_HIDDEN = 0x2
FILE_ATTRIBUTE_SYSTEM = 0x4
FILE_ATTRIBUTE_REPARSE_POINT = 0x400
FILE_LIST_DIRECTORY = 0x1
FILE_SHARE_ALL = 0x7
OPEN_EXISTING = 3
FILE_FLAG_BACKUP_SEMANTICS = 0x02000000
NOTIFY_FILTER = 0x1 | 0x2 | 0x8 | 0x10  # 文件名 / 目录名 / 大小 / 修改时间
ERROR_OPERATION_ABORTED = 995
ERROR_INVALID_HANDLE = 6
ERROR_NOTIFY_ENUM_DIR = 1022

FLAG_DIR = 1
FLAG_HIDDEN = 2
FLAG_TOMB = 4

MAGIC = b"WCFS1\n"
MAX_CANDIDATES = 5000
DEFAULT_LIMIT = 200
STALE_SECONDS = 24 * 3600
# 5 个盘全扫实测 745 万条、占 2.1 GB：路径两份 + 偏移数组，单进程扛不住。
# 超过这个条目数直接停下并提示缩小范围，别把机器拖进换页。
MAX_ENTRIES = 3000000
# 小索引才在存盘前压掉墓碑；大索引重建一次要几十秒，不值得为省一点磁盘再复制一份完整缓冲。
COMPACT_ON_SAVE_MAX = 500000


def _read_exact(handle, buf):
    view = memoryview(buf)
    got = 0
    total = len(buf)
    while got < total:
        count = handle.readinto(view[got:])
        if not count:
            return False
        got += count
    return True

SKIP_NAMES_AT_ROOT = (r"$recycle.bin", r"system volume information", r"config.msi",
                      r"$winreagent")


def _valid_handle(handle):
    if not handle:
        return False
    invalid = ctypes.c_void_p(-1).value
    try:
        return int(handle) != int(invalid)
    except (TypeError, ValueError):
        return True


# ---------------------------------------------------------------- 磁盘与路径
def _norm_drive(value):
    text = str(value or "").strip().replace("/", "\\").rstrip("\\")
    if len(text) == 1 and text.isalpha():
        return text.upper() + ":\\"
    if len(text) == 2 and text[1] == ":" and text[0].isalpha():
        return text[0].upper() + ":\\"
    return ""


def fixed_drives():
    """固定硬盘的盘符列表，形如 ['C:\\\\', 'D:\\\\']。"""
    out = []
    mask = _k32.GetLogicalDrives()
    for index in range(26):
        if not (mask & (1 << index)):
            continue
        letter = chr(ord("A") + index)
        root = letter + ":\\"
        try:
            if _k32.GetDriveTypeW(root) != DRIVE_FIXED:
                continue
        except OSError:
            continue
        out.append(root)
    return out


def _drive_label(root):
    try:
        name = ctypes.create_unicode_buffer(128)
        if _k32.GetVolumeInformationW(root, name, 128, None, None, None, None, 0):
            return name.value or ""
    except OSError:
        pass
    return ""


def _norm_dir_key(path):
    text = str(path or "").strip().replace("/", "\\")
    if not text:
        return ""
    root = _norm_drive(text)
    if root:
        return root.lower()
    return text.rstrip("\\").lower()


def _join_root(root, relative):
    relative = str(relative or "").lstrip("\\/")
    if not relative:
        return root
    if root.endswith("\\"):
        return root + relative
    return root + "\\" + relative


def _set_clipboard(text):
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


def _config_dir():
    try:
        from modules import settings
        return settings.CONFIG_DIR
    except Exception:  # noqa: BLE001
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
        return os.path.join(base, "WildCodeToolbox")


# ---------------------------------------------------------------- 查询解析
def _tokenize(text):
    """按空格分词，双引号里的空格不拆（引号本身去掉）。"""
    tokens = []
    current = []
    quoted = False
    for ch in text:
        if ch == '"':
            quoted = not quoted
            continue
        if ch.isspace() and not quoted:
            if current:
                tokens.append("".join(current))
                current = []
            continue
        current.append(ch)
    if current:
        tokens.append("".join(current))
    return tokens


def _wildcard_fragment(literal):
    """把含 * ? 的词转成正则片段（不含外层 lookahead）。"""
    parts = []
    for ch in literal:
        if ch == "*":
            parts.append("[^\n]*")
        elif ch == "?":
            parts.append("[^\n]")
        else:
            parts.append(re.escape(ch.encode("utf-8", "replace")))
    return b"".join(parts)


def _parse_query(raw, scope=""):
    """解析搜索词，返回一个描述对象：

    plain 模式（没有通配符）：plain_terms 是必含的小写片段列表，用 bytes.find 在 C 层扫；
    含 * ? 的词退回正则模式，regex 是整行匹配的字节正则。
    """
    tokens = _tokenize(raw)
    if not tokens:
        raise ValueError("empty")
    lookaheads = []
    exts = []
    highlights = []
    plain_terms = []
    has_wildcard = False
    plain = 0
    for token in tokens:
        low = token.strip().lower()
        if not low:
            continue
        if low.startswith("ext:"):
            value = low[4:].lstrip(".").strip("*")
            if value:
                exts.append(value)
                highlights.append("." + value)
                lookaheads.append(b"(?=[^\\n]*\\." + re.escape(value.encode("utf-8", "replace"))
                                  + b"\\n)")
            continue
        if low.startswith("path:"):
            value = low[5:]
            if not value:
                continue
            encoded = value.encode("utf-8", "replace")
            plain_terms.append(encoded)
            lookaheads.append(b"(?=[^\\n]*" + re.escape(encoded) + b")")
            highlights.append(value)
            plain += 1
            continue
        if "*" in low or "?" in low:
            has_wildcard = True
            if low.startswith("*") and "*" not in low[1:] and "?" not in low[1:]:
                rest = low[1:]
                if rest:
                    encoded = rest.encode("utf-8", "replace")
                    plain_terms.append(encoded)
                    lookaheads.append(b"(?=[^\\n]*" + re.escape(encoded) + b"\\n)")
                    highlights.append(rest)
                    plain += 1
                    continue
            frag = _wildcard_fragment(low)
            lookaheads.append(b"(?=[^\\n]*" + frag + b")")
            cleaned = low.replace("*", "").replace("?", "")
            if len(cleaned) >= 2:
                highlights.append(cleaned)
            plain += 1
            continue
        encoded = low.encode("utf-8", "replace")
        plain_terms.append(encoded)
        lookaheads.append(b"(?=[^\\n]*" + re.escape(encoded) + b")")
        highlights.append(low)
        plain += 1
    if plain == 0 and not exts:
        raise ValueError("empty")
    root = _norm_drive(scope)
    spec = {"exts": exts, "highlights": highlights, "plain_terms": plain_terms,
            "scope_root": root.lower().encode("utf-8", "replace") if root else b"",
            "regex": None}
    if has_wildcard:
        prefix = b""
        if root:
            prefix = re.escape(root.lower().encode("utf-8", "replace"))
        pattern = b"(?m)^" + prefix + b"".join(lookaheads) + b"[^\\n]*"
        try:
            spec["regex"] = re.compile(pattern)
        except re.error as exc:
            raise ValueError("搜索词里有不认识的写法：%s" % exc)
    return spec


# ---------------------------------------------------------------- 目录监听
class _DriveWatcher(threading.Thread):
    """一个固定盘根一个线程，阻塞在 ReadDirectoryChangesW 上。"""

    def __init__(self, manager, root, generation):
        super().__init__(daemon=True, name="wt-search-watch-%s" % root[:2])
        self.manager = manager
        self.root = root
        self.generation = generation
        self._stop = threading.Event()
        self.handle = None
        self.error = ""

    def run(self):
        handle = _k32.CreateFileW(self.root, FILE_LIST_DIRECTORY, FILE_SHARE_ALL, None,
                                  OPEN_EXISTING, FILE_FLAG_BACKUP_SEMANTICS, None)
        if not _valid_handle(handle):
            self.error = "无法监听 %s（错误码 %s）" % (self.root, ctypes.get_last_error())
            self.manager._note_watch_error(self.root, self.error)
            return
        self.handle = handle
        buf = ctypes.create_string_buffer(64 * 1024)
        returned = wintypes.DWORD(0)
        try:
            while not self._stop.is_set():
                ok = _k32.ReadDirectoryChangesW(handle, buf, len(buf), True, NOTIFY_FILTER,
                                                ctypes.byref(returned), None, None)
                if self._stop.is_set():
                    break
                if not ok:
                    err = ctypes.get_last_error()
                    if err in (ERROR_OPERATION_ABORTED, ERROR_INVALID_HANDLE):
                        break
                    if err == ERROR_NOTIFY_ENUM_DIR:
                        self.manager._request_rescan(self.root, "监听缓冲区溢出")
                        time.sleep(0.4)
                        continue
                    self.manager._note_watch_error(self.root, "监听中断：错误码 %s" % err)
                    break
                total = returned.value
                if total == 0:
                    self.manager._request_rescan(self.root, "监听缓冲区溢出")
                    continue
                self._parse(buf.raw[:total])
        except OSError:
            pass
        finally:
            try:
                _k32.CloseHandle(handle)
            except Exception:  # noqa: BLE001
                pass
            self.handle = None

    def _parse(self, data):
        offset = 0
        events = []
        size = len(data)
        while offset + 12 <= size:
            next_off, action, name_len = struct.unpack_from("<III", data, offset)
            raw = data[offset + 12: offset + 12 + name_len]
            try:
                name = raw.decode("utf-16-le", "surrogatepass")
                name.encode("utf-8")
            except (UnicodeDecodeError, UnicodeEncodeError):
                name = raw.decode("utf-16-le", "replace")
            events.append((action, name))
            if not next_off:
                break
            offset += next_off
        if events:
            self.manager._on_watch_events(self.root, events, self.generation)

    def stop(self):
        self._stop.set()
        handle = self.handle
        if handle:
            try:
                _k32.CancelIoEx(handle, None)
            except Exception:  # noqa: BLE001
                pass


# ---------------------------------------------------------------- 组件主体
class FileSearchManager(object):
    def __init__(self):
        self._lock = threading.RLock()
        self._save_lock = threading.Lock()
        self._build_lock = threading.Lock()
        self._buf = bytearray()
        self._lo_buf = bytearray()
        self._off = array.array("I", [0])
        self._loff = array.array("I", [0])
        self._sizes = array.array("q")
        self._mtimes = array.array("q")
        self._flags = bytearray()
        self._files = 0
        self._dirs = 0
        self._change_seq = 0
        self._saved_seq = -1
        self._dirty = False
        self._last_change_at = 0.0
        self._updated_at = 0.0
        self._ready = False
        self._loaded_from_cache = False
        self._building = False
        self._generation = 0
        self._progress = {"drive": "", "done": 0, "total": 0, "entries": 0}
        self._pending = []
        self._rescan_reason = ""
        self._last_error = ""
        self._watch_errors = []
        self._values = {}
        self._fingerprint = ""
        self._roots = []
        self._skip_prefixes = []
        self._exclude_prefixes = []
        self._watchers = []
        self._started = False
        self._stop_all = threading.Event()
        self._maintenance = None
        self._build_thread = None
        self._walks = collections.deque()
        self._walk_queued = set()
        self._walk_event = threading.Event()
        self._last_save_at = 0.0
        self._cache_path = ""

    # ------------------------------------------------------------ 配置
    def cache_root(self):
        """索引目录跟着全局「缓存目录」走；默认是软件目录下的 cache\\file_search。"""
        try:
            from modules import settings
            return os.path.join(settings.cache_dir(), "file_search")
        except Exception:  # noqa: BLE001
            return os.path.join(_config_dir(), "data", "file_search")

    def cache_path(self):
        return os.path.join(self.cache_root(), "index.cache")

    def _relocate_cache_file(self, src, dest):
        tmp = dest + ".relocate"
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
            shutil.move(src, tmp)
            os.replace(tmp, dest)
            return True
        except (OSError, shutil.Error):
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
            except OSError:
                pass
        try:
            shutil.copy2(src, tmp)
            os.replace(tmp, dest)
            try:
                os.remove(src)
            except OSError:
                pass
            return True
        except (OSError, shutil.Error):
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
            except OSError:
                pass
            return False

    def sync_cache_location(self):
        """缓存目录变了就把现有 index.cache 搬到新目录；旧版 AppData 缓存也一并迁走。"""
        new_path = os.path.abspath(self.cache_path())
        with self._save_lock:
            old_path = self._cache_path
            if old_path == new_path:
                return False
            self._cache_path = new_path
            try:
                os.makedirs(os.path.dirname(new_path), exist_ok=True)
            except OSError:
                return False
            candidates = []
            if old_path and old_path != new_path:
                candidates.append(old_path)
            legacy = os.path.abspath(os.path.join(_config_dir(), "data", "file_search", "index.cache"))
            if legacy != new_path and legacy not in candidates:
                candidates.append(legacy)
            for src in candidates:
                if os.path.isfile(src) and not os.path.isfile(new_path):
                    self._relocate_cache_file(src, new_path)
                if src != new_path and os.path.isfile(src) and os.path.isfile(new_path):
                    try:
                        os.remove(src)
                    except OSError:
                        pass
            return True

    def _normalize_values(self, values):
        values = values if isinstance(values, dict) else {}
        drives = []
        for item in values.get("drives") or []:
            root = _norm_drive(item)
            if root and root not in drives:
                drives.append(root)
        if not drives:
            # 默认只索引系统盘。空列表以前等于“五六个盘全扫”，7 百万条能吃掉 2 GB 内存。
            sysroot = _norm_drive(os.environ.get("SystemDrive") or "C:")
            if sysroot:
                drives.append(sysroot)
        excludes = []
        seen = set()
        for item in values.get("excludeDirs") or []:
            raw = str(item or "").strip()
            if not raw:
                continue
            key = _norm_dir_key(raw)
            if not key or key in seen:
                continue
            seen.add(key)
            excludes.append(raw.replace("/", "\\").rstrip("\\") if not _norm_drive(raw)
                            else raw.replace("/", "\\"))
        return {
            "drives": drives,
            "excludeDirs": excludes,
            "includeHidden": bool(values.get("includeHidden", False)),
        }

    def _resolve_roots(self, values):
        fixed = fixed_drives()
        wanted = values.get("drives") or []
        if not wanted:
            sysroot = _norm_drive(os.environ.get("SystemDrive") or "C:")
            roots = [root for root in fixed if root.upper() == sysroot.upper()]
            if roots:
                return roots
            return fixed[:1]
        return [root for root in wanted if root in fixed]

    def _fingerprint_for(self, roots, excludes):
        payload = {
            "drives": sorted(root.lower() for root in roots),
            "excludes": sorted(_norm_dir_key(item) for item in excludes),
        }
        return json.dumps(payload, sort_keys=True)

    def _rebuild_skip_lists(self, roots, excludes):
        prefixes = []
        for root in roots:
            base = root.lower().rstrip("\\")
            for name in SKIP_NAMES_AT_ROOT:
                prefixes.append(base + "\\" + name)
        sysroot = (os.environ.get("SystemRoot") or r"C:\Windows").lower().rstrip("\\")
        prefixes.append(sysroot + "\\winsxs")
        self._skip_prefixes = prefixes
        self._exclude_prefixes = [key for key in (_norm_dir_key(item) for item in excludes) if key]

    def apply(self, values):
        """外壳每次打开详情页/独立窗都会进来一次；只有范围变了才重建。"""
        clean = self._normalize_values(values)
        roots = self._resolve_roots(clean)
        fingerprint = self._fingerprint_for(roots, clean["excludeDirs"])
        with self._lock:
            first = not self._started
            self._values = clean
            if first:
                self._started = True
                self._stop_all.clear()
                self._start_maintenance_locked()
        self.sync_cache_location()
        if first:
            # 第一次进来走 _boot：有匹配的缓存就直接读，没有再建索引
            self._fingerprint = fingerprint
            with self._lock:
                self._roots = roots
                self._rebuild_skip_lists(roots, clean["excludeDirs"])
            self._boot()
            return {"ok": True}
        if fingerprint != self._fingerprint:
            self._fingerprint = fingerprint
            with self._lock:
                self._roots = roots
                self._rebuild_skip_lists(roots, clean["excludeDirs"])
            self._start_build("索引范围已更新")
        elif not self._ready and not self._building:
            self._boot()
        return {"ok": True}

    def _boot(self):
        """第一次启动：能读缓存就先读缓存，过期或没有就重建。"""
        with self._lock:
            roots = list(self._roots)
            fingerprint = self._fingerprint
        if self._load_cache(fingerprint):
            with self._lock:
                gen = self._generation
            self._start_watchers(gen)
            try:
                age = time.time() - os.path.getmtime(self.cache_path())
            except OSError:
                age = STALE_SECONDS + 1
            if age > STALE_SECONDS:
                self._start_build("缓存超过 24 小时，后台重建")
        else:
            self._start_build("首次建索引")

    # ------------------------------------------------------------ 生命周期
    def _start_maintenance_locked(self):
        if self._maintenance is not None and self._maintenance.is_alive():
            return
        thread = threading.Thread(target=self._maintenance_loop, daemon=True,
                                  name="wt-search-maint")
        self._maintenance = thread
        thread.start()

    def _maintenance_loop(self):
        while not self._stop_all.is_set():
            try:
                self._walk_event.wait(0.8)
                self._walk_event.clear()
            except Exception:  # noqa: BLE001
                time.sleep(0.8)
            if self._stop_all.is_set():
                break
            self._drain_walks()
            with self._lock:
                reason = self._rescan_reason
                if reason and not self._building and self._ready:
                    self._rescan_reason = ""
                dirty = self._dirty
                quiet = time.time() - self._last_change_at
                since_save = time.time() - self._last_save_at
            if reason and self._ready:
                self._start_build(reason)
            # 不在运行期定期整份重写缓存：几百万条时每写一次就是几百 MB 到 2 GB 的磁盘写入，
            # 还会在序列化时多占一份内存。运行中的增删先留在内存里，建完和正常退出时各存一次。

    def stop(self):
        self._stop_all.set()
        self._walk_event.set()
        self._stop_watchers()
        with self._lock:
            ready = self._ready and not self._building
            dirty = self._dirty
        if ready and dirty:
            try:
                self._save_cache()
            except Exception:  # noqa: BLE001
                pass
        with self._lock:
            self._started = False

    def _stop_watchers(self):
        with self._lock:
            watchers = list(self._watchers)
            self._watchers = []
        for watcher in watchers:
            try:
                watcher.stop()
            except Exception:  # noqa: BLE001
                pass
        deadline = time.time() + 1.2
        for watcher in watchers:
            remain = deadline - time.time()
            if remain <= 0:
                break
            try:
                watcher.join(remain)
            except Exception:  # noqa: BLE001
                pass

    def _start_watchers(self, generation):
        with self._lock:
            roots = list(self._roots)
            old = list(self._watchers)
            self._watchers = []
            self._watch_errors = []
        for watcher in old:
            try:
                watcher.stop()
            except Exception:  # noqa: BLE001
                pass
        for root in roots:
            watcher = _DriveWatcher(self, root, generation)
            watcher.start()
            with self._lock:
                self._watchers.append(watcher)

    def _note_watch_error(self, root, text):
        with self._lock:
            if text not in self._watch_errors:
                self._watch_errors.append(text)

    def _request_rescan(self, root, reason):
        with self._lock:
            if not self._rescan_reason:
                self._rescan_reason = reason or "需要重建索引"
            if self._building:
                # 正在建的时候溢出：建完再补一轮
                self._rescan_reason = self._rescan_reason or reason

    # ------------------------------------------------------------ 建索引
    def _clear_index_locked(self):
        self._buf = bytearray()
        self._lo_buf = bytearray()
        self._off = array.array("I", [0])
        self._loff = array.array("I", [0])
        self._sizes = array.array("q")
        self._mtimes = array.array("q")
        self._flags = bytearray()
        self._files = 0
        self._dirs = 0
        self._ready = False
        self._change_seq += 1

    def _start_build(self, reason=""):
        with self._lock:
            if self._stop_all.is_set():
                return
            if self._building:
                self._rescan_reason = reason or self._rescan_reason or "需要重建索引"
                return
            self._building = True
            self._generation += 1
            generation = self._generation
            self._pending = []
            self._clear_index_locked()
            roots = list(self._roots)
            self._progress = {"drive": roots[0] if roots else "", "done": 0,
                              "total": len(roots), "entries": 0}
            self._last_error = ""
        thread = threading.Thread(target=self._build_worker, args=(generation, roots),
                                  daemon=True, name="wt-search-build")
        self._build_thread = thread
        thread.start()

    def _is_excluded(self, path_low):
        for prefix in self._skip_prefixes:
            if path_low == prefix or path_low.startswith(prefix + "\\"):
                return True
        for prefix in self._exclude_prefixes:
            if path_low == prefix or path_low.startswith(prefix + "\\"):
                return True
        return False

    def _scan_root(self, root, generation):
        stack = [root]
        batch = []

        def flush():
            if not batch:
                return True
            with self._lock:
                if self._generation != generation:
                    batch.clear()
                    return True
                if self._files + self._dirs + len(batch) > MAX_ENTRIES:
                    batch.clear()
                    return False
                for item in batch:
                    self._append_locked(*item)
                self._progress["entries"] = self._files + self._dirs
            batch.clear()
            return True

        while stack:
            if self._stop_all.is_set():
                return None
            with self._lock:
                if self._generation != generation:
                    return None
            current = stack.pop()
            try:
                iterator = os.scandir(current)
            except OSError:
                continue
            try:
                with iterator as entries:
                    for entry in entries:
                        try:
                            st = entry.stat(follow_symlinks=False)
                            is_dir = stat_mod.S_ISDIR(st.st_mode)
                        except OSError:
                            continue
                        attrs = getattr(st, "st_file_attributes", 0)
                        if attrs & FILE_ATTRIBUTE_REPARSE_POINT:
                            continue
                        path = entry.path
                        low = path.lower()
                        if is_dir and self._is_excluded(low):
                            continue
                        hidden = bool(attrs & (FILE_ATTRIBUTE_HIDDEN | FILE_ATTRIBUTE_SYSTEM))
                        size = 0 if is_dir else int(st.st_size)
                        mtime = int(st.st_mtime)
                        batch.append((path, is_dir, size, mtime, hidden))
                        if is_dir:
                            stack.append(path)
                        if len(batch) >= 1000:
                            if not flush():
                                return "limit"
                            if self._stop_all.is_set():
                                return None
            except OSError:
                continue
        if not flush():
            return "limit"
        return True

    def _append_locked(self, path, is_dir, size, mtime, hidden):
        try:
            path_bytes = path.encode("utf-8", "surrogatepass")
            low = path.lower()
            low_bytes = low.encode("utf-8", "surrogatepass")
        except UnicodeEncodeError:
            path_bytes = path.encode("utf-8", "replace")
            low_bytes = path.lower().encode("utf-8", "replace")
        self._buf += path_bytes
        self._buf.append(10)
        self._off.append(len(self._buf))
        self._lo_buf += low_bytes
        self._lo_buf.append(10)
        self._loff.append(len(self._lo_buf))
        self._sizes.append(0 if is_dir else max(0, int(size)))
        self._mtimes.append(int(mtime))
        flag = (FLAG_DIR if is_dir else 0) | (FLAG_HIDDEN if hidden else 0)
        self._flags.append(flag)
        if is_dir:
            self._dirs += 1
        else:
            self._files += 1
        self._change_seq += 1

    def _build_worker(self, generation, roots):
        try:
            self._stop_watchers()
            if self._stop_all.is_set():
                return
            self._start_watchers(generation)
            total = len(roots)
            aborted = False
            for index, root in enumerate(roots):
                if self._stop_all.is_set():
                    return
                with self._lock:
                    if self._generation != generation:
                        return
                    self._progress.update({"drive": root, "done": index, "total": total})
                status = self._scan_root(root, generation)
                if status == "limit":
                    aborted = True
                    break
            if aborted:
                with self._lock:
                    if self._generation != generation:
                        return
                    self._clear_index_locked()
                    self._building = False
                    self._last_error = ("索引超过 %s 万条，已停止。请在「索引范围」里只勾选常用磁盘，"
                                        "或添加排除目录后再试。" % (MAX_ENTRIES // 10000))
                    self._progress.update({"drive": "", "done": 0, "total": total, "entries": 0})
                self._stop_watchers()
                return
            with self._lock:
                if self._generation != generation:
                    return
                self._building = False
                self._ready = True
                self._updated_at = time.time()
                self._last_error = ""
                self._progress.update({"drive": "", "done": total, "total": total,
                                       "entries": self._files + self._dirs})
                pending = self._pending
                self._pending = []
            self._apply_pending(pending, generation)
            self._dirty = True
            self._save_cache()
        except Exception as exc:  # noqa: BLE001
            with self._lock:
                if self._generation == generation:
                    self._building = False
                    self._last_error = "%s: %s" % (type(exc).__name__, exc)
            try:
                err_dir = os.path.dirname(self.cache_path())
                os.makedirs(err_dir, exist_ok=True)
                with open(os.path.join(err_dir, "last_error.txt"),
                          "w", encoding="utf-8") as handle:
                    handle.write("%s: %s" % (type(exc).__name__, exc))
            except OSError:
                pass

    # ------------------------------------------------------------ 监听事件
    def _on_watch_events(self, root, events, generation):
        with self._lock:
            if generation != self._generation:
                return
            if self._building:
                self._pending.extend((root, action, name) for action, name in events)
                return
        self._apply_events(root, events, generation)

    def _apply_pending(self, pending, generation):
        root = None
        buffer = []
        for item_root, action, name in pending:
            if root is not None and item_root != root:
                self._apply_events(root, buffer, generation)
                buffer = []
            root = item_root
            buffer.append((action, name))
        if root is not None and buffer:
            self._apply_events(root, buffer, generation)

    def _apply_events(self, root, events, generation):
        payload = []
        old = None
        for action, name in events:
            path = _join_root(root, name)
            if action == 4:  # RENAMED_OLD_NAME
                old = path
                continue
            if action == 5:  # RENAMED_NEW_NAME
                if old is not None:
                    payload.append(("rename", old, path))
                    old = None
                else:
                    payload.append(("add", path, ""))
                continue
            if old is not None:
                payload.append(("remove", old, ""))
                old = None
            if action == 1:
                payload.append(("add", path, ""))
            elif action == 2:
                payload.append(("remove", path, ""))
        if old is not None:
            payload.append(("remove", old, ""))
        if not payload:
            return
        if len(payload) > 400:
            self._request_rescan(root, "文件变动太多，后台重建索引")
            return
        with self._lock:
            if generation != self._generation:
                return
            if self._building:
                for action, name in events:
                    self._pending.append((root, action, name))
                return
            removes = [left for kind, left, _right in payload if kind == "remove"]
            touched = False
            try:
                if removes:
                    self._batch_remove_locked(removes)
                    touched = True
                for kind, left, right in payload:
                    if kind == "add":
                        self._event_add_locked(left)
                        touched = True
                    elif kind == "rename":
                        self._event_rename_locked(left, right)
                        touched = True
            except OSError:
                pass
            if touched:
                self._dirty = True
                self._last_change_at = time.time()
                self._updated_at = self._last_change_at

    def _stat_entry(self, path):
        st = os.stat(path, follow_symlinks=False)
        attrs = getattr(st, "st_file_attributes", 0)
        is_dir = stat_mod.S_ISDIR(st.st_mode)
        hidden = bool(attrs & (FILE_ATTRIBUTE_HIDDEN | FILE_ATTRIBUTE_SYSTEM))
        return st, attrs, is_dir, hidden

    def _event_add_locked(self, path):
        low = path.lower()
        if self._is_excluded(low):
            return
        try:
            st, attrs, is_dir, hidden = self._stat_entry(path)
        except OSError:
            return
        if attrs & FILE_ATTRIBUTE_REPARSE_POINT:
            return
        self._append_locked(path, is_dir, 0 if is_dir else int(st.st_size),
                            int(st.st_mtime), hidden)
        if is_dir:
            self._queue_walk(path)

    def _queue_walk(self, path):
        if path in self._walk_queued:
            return
        self._walk_queued.add(path)
        self._walks.append(path)
        self._walk_event.set()

    def _drain_walks(self):
        for _ in range(8):
            with self._lock:
                if not self._walks:
                    return
                path = self._walks.popleft()
                if self._building:
                    continue
            try:
                self._walk_dir(path)
            except Exception:  # noqa: BLE001
                pass
            finally:
                with self._lock:
                    self._walk_queued.discard(path)

    def _walk_dir(self, top):
        """把新冒出来的目录树补进索引（目录整体移进来时系统只报目录本身）。"""
        stack = [top]
        batch = []
        while stack:
            if self._stop_all.is_set():
                return
            current = stack.pop()
            try:
                iterator = os.scandir(current)
            except OSError:
                continue
            try:
                with iterator as entries:
                    for entry in entries:
                        try:
                            st = entry.stat(follow_symlinks=False)
                            is_dir = stat_mod.S_ISDIR(st.st_mode)
                        except OSError:
                            continue
                        attrs = getattr(st, "st_file_attributes", 0)
                        if attrs & FILE_ATTRIBUTE_REPARSE_POINT:
                            continue
                        path = entry.path
                        if is_dir and self._is_excluded(path.lower()):
                            continue
                        hidden = bool(attrs & (FILE_ATTRIBUTE_HIDDEN | FILE_ATTRIBUTE_SYSTEM))
                        batch.append((path, is_dir, 0 if is_dir else int(st.st_size),
                                      int(st.st_mtime), hidden))
                        if is_dir:
                            stack.append(path)
                        if len(batch) >= 500:
                            self._flush_walk_batch(batch)
            except OSError:
                continue
        if batch:
            self._flush_walk_batch(batch)

    def _flush_walk_batch(self, batch):
        with self._lock:
            if self._building or not self._ready:
                batch.clear()
                return
            for item in batch:
                self._append_locked(*item)
            self._dirty = True
            self._last_change_at = time.time()
        batch.clear()

    def _kill_locked(self, idx):
        n = len(self._flags)
        if idx < 0 or idx >= n:
            return
        flag = self._flags[idx]
        if flag & FLAG_TOMB:
            return
        self._flags[idx] = flag | FLAG_TOMB
        if flag & FLAG_DIR:
            self._dirs = max(0, self._dirs - 1)
        else:
            self._files = max(0, self._files - 1)
        self._change_seq += 1

    def _find_line_indexes_locked(self, pattern):
        out = []
        for match in pattern.finditer(self._lo_buf):
            idx = bisect.bisect_right(self._loff, match.start()) - 1
            if 0 <= idx < len(self._flags):
                out.append(idx)
        return out

    def _find_exact_indexes_locked(self, low_bytes):
        """按整行精确找条目：bytes.find 在 C 层扫，比正则跑 300MB 快得多。"""
        buf = self._lo_buf
        out = []
        if buf.startswith(low_bytes + b"\n"):
            out.append(bisect.bisect_right(self._loff, 0) - 1)
        needle = b"\n" + low_bytes + b"\n"
        pos = 0
        while True:
            hit = buf.find(needle, pos)
            if hit < 0:
                break
            out.append(bisect.bisect_right(self._loff, hit + 1) - 1)
            pos = hit + 1
        return [idx for idx in out if 0 <= idx < len(self._flags)]

    def _kill_subtree_locked(self, prefix_low):
        pattern = re.compile(b"(?m)^" + re.escape(prefix_low) + b"(?:\\\\|\n)")
        for idx in self._find_line_indexes_locked(pattern):
            self._kill_locked(idx)

    def _batch_remove_locked(self, paths):
        lows = []
        seen = set()
        for path in paths:
            low = path.lower().encode("utf-8", "replace")
            if low not in seen:
                seen.add(low)
                lows.append(low)
        if not lows:
            return
        if len(lows) == 1:
            self._remove_exact_locked(lows[0])
            return
        # 一批删除一次性过一遍：单条正则交替，命中谁就墓碑谁
        alternation = b"|".join(re.escape(low) for low in lows)
        pattern = re.compile(b"(?m)^(?:" + alternation + b")\n")
        dir_prefixes = []
        for idx in self._find_line_indexes_locked(pattern):
            flag = self._flags[idx]
            if flag & FLAG_TOMB:
                continue
            if flag & FLAG_DIR:
                start = self._loff[idx]
                end = self._loff[idx + 1] - 1
                dir_prefixes.append(bytes(self._lo_buf[start:end]))
            self._kill_locked(idx)
        for prefix in dir_prefixes:
            self._kill_subtree_locked(prefix)

    def _remove_exact_locked(self, low_bytes):
        indexes = self._find_exact_indexes_locked(low_bytes)
        if not indexes:
            return
        is_dir = False
        for idx in indexes:
            if self._flags[idx] & FLAG_DIR:
                is_dir = True
            self._kill_locked(idx)
        if is_dir:
            self._kill_subtree_locked(low_bytes)

    def _event_remove_locked(self, path):
        self._remove_exact_locked(path.lower().encode("utf-8", "replace"))

    def _event_rename_locked(self, old, new):
        new_low = new.lower()
        if self._is_excluded(new_low):
            self._event_remove_locked(old)
            return
        try:
            st, attrs, is_dir, hidden = self._stat_entry(new)
        except OSError:
            self._event_remove_locked(old)
            return
        if attrs & FILE_ATTRIBUTE_REPARSE_POINT:
            self._event_remove_locked(old)
            return
        old_low = old.lower().encode("utf-8", "replace")
        indexes = self._find_exact_indexes_locked(old_low)
        old_is_dir = any(self._flags[idx] & FLAG_DIR for idx in indexes)
        for idx in indexes:
            self._kill_locked(idx)
        if old_is_dir:
            self._kill_subtree_locked(old_low)
        self._append_locked(new, is_dir, 0 if is_dir else int(st.st_size),
                            int(st.st_mtime), hidden)
        if is_dir:
            self._walk_dir(new)

    # ------------------------------------------------------------ 缓存
    def _compact_locked(self):
        n = len(self._flags)
        if n == 0:
            self._buf = bytearray()
            self._lo_buf = bytearray()
            self._off = array.array("I", [0])
            self._loff = array.array("I", [0])
            self._sizes = array.array("q")
            self._mtimes = array.array("q")
            self._flags = bytearray()
            self._files = 0
            self._dirs = 0
            return
        if not any(flag & FLAG_TOMB for flag in self._flags):
            return
        buf = bytearray()
        lo_buf = bytearray()
        off = array.array("I", [0])
        loff = array.array("I", [0])
        sizes = array.array("q")
        mtimes = array.array("q")
        flags = bytearray()
        files = 0
        dirs = 0
        for idx in range(n):
            flag = self._flags[idx]
            if flag & FLAG_TOMB:
                continue
            start = self._off[idx]
            end = self._off[idx + 1] - 1
            buf += self._buf[start:end]
            buf.append(10)
            off.append(len(buf))
            lstart = self._loff[idx]
            lend = self._loff[idx + 1] - 1
            lo_buf += self._lo_buf[lstart:lend]
            lo_buf.append(10)
            loff.append(len(lo_buf))
            sizes.append(self._sizes[idx])
            mtimes.append(self._mtimes[idx])
            flags.append(flag)
            if flag & FLAG_DIR:
                dirs += 1
            else:
                files += 1
        self._buf = buf
        self._lo_buf = lo_buf
        self._off = off
        self._loff = loff
        self._sizes = sizes
        self._mtimes = mtimes
        self._flags = flags
        self._files = files
        self._dirs = dirs

    def _save_cache(self):
        with self._save_lock:
            with self._lock:
                if not self._ready:
                    return False
                if len(self._flags) <= COMPACT_ON_SAVE_MAX:
                    self._compact_locked()
                n = len(self._flags)
                seq = self._change_seq
                header = {
                    "version": 1,
                    "fingerprint": self._fingerprint,
                    "updatedAt": self._updated_at or time.time(),
                    "entries": n,
                    "files": self._files,
                    "dirs": self._dirs,
                    "bytes": len(self._buf),
                    "lbytes": len(self._lo_buf),
                }
                path = self.cache_path()
                tmp = path + ".tmp"
                header_bytes = json.dumps(header, ensure_ascii=False).encode("utf-8")
                try:
                    os.makedirs(os.path.dirname(path), exist_ok=True)
                    # 直接写 bytearray / array，不另拷两份完整路径缓冲（以前 2 GB 缓存再复制一次，峰值能到 4 GB）。
                    with open(tmp, "wb") as handle:
                        handle.write(MAGIC)
                        handle.write(struct.pack("<I", len(header_bytes)))
                        handle.write(header_bytes)
                        for part in (self._off, self._loff, self._sizes, self._mtimes,
                                     self._flags, self._buf, self._lo_buf):
                            handle.write(memoryview(part))
                    os.replace(tmp, path)
                except OSError as exc:
                    self._last_error = "写缓存失败：%s" % exc
                    try:
                        os.remove(tmp)
                    except OSError:
                        pass
                    return False
                self._saved_seq = seq
                self._last_save_at = time.time()
                if self._change_seq == seq:
                    self._dirty = False
                return True

    def _load_cache(self, fingerprint):
        path = self.cache_path()
        if not os.path.isfile(path):
            return False
        try:
            with open(path, "rb") as handle:
                if handle.read(len(MAGIC)) != MAGIC:
                    return False
                raw_len = handle.read(4)
                if len(raw_len) != 4:
                    return False
                header_len = struct.unpack("<I", raw_len)[0]
                if not (0 < header_len < (1 << 20)):
                    return False
                header = json.loads(handle.read(header_len).decode("utf-8"))
                if header.get("fingerprint") != fingerprint:
                    return False
                n = int(header.get("entries") or 0)
                if n <= 0:
                    return False
                off = array.array("I")
                loff = array.array("I")
                sizes = array.array("q")
                mtimes = array.array("q")
                off.fromfile(handle, n + 1)
                loff.fromfile(handle, n + 1)
                sizes.fromfile(handle, n)
                mtimes.fromfile(handle, n)
                flags = bytearray(n)
                if not _read_exact(handle, flags):
                    return False
                buf_len = int(header.get("bytes") or 0)
                lo_len = int(header.get("lbytes") or 0)
                if buf_len <= 0 or lo_len <= 0:
                    return False
                buf = bytearray(buf_len)
                if not _read_exact(handle, buf):
                    return False
                lo_buf = bytearray(lo_len)
                if not _read_exact(handle, lo_buf):
                    return False
                if off[n] != len(buf) or loff[n] != len(lo_buf):
                    return False
            with self._lock:
                self._buf = buf
                self._lo_buf = lo_buf
                self._off = off
                self._loff = loff
                self._sizes = sizes
                self._mtimes = mtimes
                self._flags = flags
                self._files = int(header.get("files") or 0)
                self._dirs = int(header.get("dirs") or 0)
                self._updated_at = float(header.get("updatedAt") or 0)
                self._ready = True
                self._loaded_from_cache = True
                self._change_seq += 1
                self._saved_seq = self._change_seq
                self._dirty = False
            return True
        except Exception:  # noqa: BLE001
            return False

    # ------------------------------------------------------------ 查询
    def query(self, payload):
        payload = payload if isinstance(payload, dict) else {}
        raw = str(payload.get("query") or "").strip()
        kind = str(payload.get("kind") or "all").lower()
        if kind not in ("all", "file", "dir"):
            kind = "all"
        sort_by = str(payload.get("sortBy") or "name").lower()
        if sort_by not in ("name", "path", "size", "mtime"):
            sort_by = "name"
        sort_desc = bool(payload.get("sortDesc"))
        show_hidden = bool(payload.get("showHidden"))
        try:
            limit = max(1, min(500, int(payload.get("limit") or DEFAULT_LIMIT)))
        except (TypeError, ValueError):
            limit = DEFAULT_LIMIT
        extra_ext = str(payload.get("ext") or "").strip().lower().lstrip(".")
        if not raw:
            return {"ok": True, "results": [], "total": 0, "truncated": False,
                    "ms": 0, "highlights": [], "empty": True}
        started = time.perf_counter()
        try:
            spec = _parse_query(raw, str(payload.get("scope") or ""))
        except ValueError as exc:
            return {"ok": False, "reason": str(exc)}
        exts = spec["exts"]
        highlights = spec["highlights"]
        if extra_ext:
            if extra_ext not in exts:
                exts.append(extra_ext)
            if "." + extra_ext not in highlights:
                highlights.append("." + extra_ext)
        ext_set = set(exts)
        with self._lock:
            n = len(self._flags)
            building = self._building
            indexed = self._files + self._dirs
            if n == 0:
                ms = int((time.perf_counter() - started) * 1000)
                return {"ok": True, "results": [], "total": 0, "truncated": False,
                        "ms": ms, "highlights": highlights, "indexed": indexed,
                        "building": building}
            loff = self._loff
            flags = self._flags
            buf = self._lo_buf
            candidates = []
            truncated = False

            def consider(line_start):
                nonlocal truncated
                idx = bisect.bisect_right(loff, line_start) - 1
                if idx < 0 or idx >= n:
                    return
                flag = flags[idx]
                if flag & FLAG_TOMB:
                    return
                is_dir = bool(flag & FLAG_DIR)
                if kind == "file" and is_dir:
                    return
                if kind == "dir" and not is_dir:
                    return
                if (flag & FLAG_HIDDEN) and not show_hidden:
                    return
                if ext_set and is_dir:
                    return
                path = self._buf[self._off[idx]:self._off[idx + 1] - 1].decode("utf-8", "replace")
                name = path.rsplit("\\", 1)[-1]
                ext = ""
                if not is_dir and "." in name:
                    ext = name.rsplit(".", 1)[-1].lower()
                if ext_set and ext not in ext_set:
                    return
                candidates.append((name, path, is_dir, int(self._sizes[idx]),
                                   int(self._mtimes[idx]), ext, bool(flag & FLAG_HIDDEN)))
                if len(candidates) >= MAX_CANDIDATES:
                    truncated = True

            regex = spec["regex"]
            if regex is not None:
                for match in regex.finditer(buf):
                    consider(match.start())
                    if truncated:
                        break
            else:
                plain = list(spec["plain_terms"])
                if plain:
                    driver = max(plain, key=len)
                    others = list(plain)
                    others.remove(driver)
                else:
                    # 只有 ext: 词：直接找后缀行尾
                    driver = b"." + exts[0].encode("utf-8", "replace") + b"\n"
                    others = []
                scope_root = spec["scope_root"]
                size_total = len(buf)
                last_start = -1
                pos = 0
                while True:
                    hit = buf.find(driver, pos)
                    if hit < 0:
                        break
                    pos = hit + 1
                    line_start = buf.rfind(b"\n", 0, hit) + 1
                    if line_start == last_start:
                        continue
                    last_start = line_start
                    if scope_root and not buf.startswith(scope_root, line_start):
                        continue
                    if others:
                        line_end = buf.find(b"\n", line_start)
                        if line_end < 0:
                            line_end = size_total
                        ok = True
                        for term in others:
                            if buf.find(term, line_start, line_end) < 0:
                                ok = False
                                break
                        if not ok:
                            continue
                    consider(line_start)
                    if truncated:
                        break
        if sort_by == "name":
            candidates.sort(key=lambda item: (item[0].lower(), item[1].lower()), reverse=sort_desc)
        elif sort_by == "path":
            candidates.sort(key=lambda item: item[1].lower(), reverse=sort_desc)
        elif sort_by == "size":
            candidates.sort(key=lambda item: item[3], reverse=sort_desc)
        else:
            candidates.sort(key=lambda item: item[4], reverse=sort_desc)

        results = []
        seen = set()
        for item in candidates:
            if len(results) >= limit:
                break
            name, path, is_dir, size, mtime, ext, hidden = item
            key = path.lower()
            if key in seen:
                continue
            seen.add(key)
            # 落盘前现 stat 一次：拿最新的大小与修改时间，顺手清掉已经不在的
            try:
                st = os.stat(path, follow_symlinks=False)
            except OSError:
                continue
            attrs = getattr(st, "st_file_attributes", 0)
            now_hidden = bool(attrs & (FILE_ATTRIBUTE_HIDDEN | FILE_ATTRIBUTE_SYSTEM))
            if now_hidden and not show_hidden:
                continue
            results.append({
                "name": name,
                "path": path,
                "dir": is_dir,
                "size": 0 if is_dir else int(st.st_size),
                "mtime": int(st.st_mtime),
                "ext": ext,
                "hidden": now_hidden,
                "parent": path.rsplit("\\", 1)[0] if "\\" in path else path,
            })
        ms = int((time.perf_counter() - started) * 1000)
        return {"ok": True, "results": results, "total": len(candidates),
                "truncated": truncated, "ms": ms, "highlights": highlights,
                "indexed": indexed, "building": building}

    # ------------------------------------------------------------ 状态 / 动作
    def state(self, values=None):
        if values is not None:
            self.apply(values)
        with self._lock:
            clean = dict(self._values)
            building = self._building
            progress = dict(self._progress)
            payload = {
                "ok": True,
                "ready": self._ready,
                "building": building,
                "progress": progress,
                "entries": self._files + self._dirs,
                "files": self._files,
                "dirs": self._dirs,
                "updatedAt": self._updated_at,
                "watchers": sum(1 for item in self._watchers if item.is_alive()),
                "watchErrors": list(self._watch_errors),
                "lastError": self._last_error,
                "roots": list(self._roots),
                "fromCache": self._loaded_from_cache,
                "cachePath": self.cache_path(),
            }
        try:
            payload["cacheSize"] = os.path.getsize(payload["cachePath"])
        except OSError:
            payload["cacheSize"] = 0
        drives = []
        fixed = fixed_drives()
        selected = [root.lower() for root in clean.get("drives") or []]
        for root in fixed:
            info = {"path": root, "letter": root[:2], "label": _drive_label(root),
                    "selected": (not selected) or (root.lower() in selected)}
            try:
                usage = shutil.disk_usage(root)
                info["free"] = int(usage.free)
                info["total"] = int(usage.total)
            except OSError:
                pass
            drives.append(info)
        payload["drives"] = drives
        payload["values"] = {
            "drives": clean.get("drives") or [],
            "excludeDirs": clean.get("excludeDirs") or [],
            "includeHidden": bool(clean.get("includeHidden", False)),
        }
        return payload

    def rebuild(self, values=None):
        if values is not None:
            clean = self._normalize_values(values)
            roots = self._resolve_roots(clean)
            fingerprint = self._fingerprint_for(roots, clean["excludeDirs"])
            with self._lock:
                self._values = clean
                self._fingerprint = fingerprint
                self._roots = roots
                self._rebuild_skip_lists(roots, clean["excludeDirs"])
        self._start_build("手动重建")
        return {"ok": True}

    def open_path(self, path):
        path = str(path or "").strip()
        if not path or not os.path.exists(path):
            return {"ok": False, "reason": "文件不在了"}
        try:
            os.startfile(path)  # noqa: S606
        except OSError as exc:
            return {"ok": False, "reason": str(exc)}
        return {"ok": True}

    def reveal(self, path):
        path = str(path or "").strip()
        if not path or not os.path.exists(path):
            return {"ok": False, "reason": "文件不在了"}
        try:
            target = os.path.normpath(path)
            if os.path.isdir(target):
                subprocess.Popen(["explorer.exe", target])
            else:
                subprocess.Popen(["explorer.exe", "/select,%s" % target])
        except OSError as exc:
            return {"ok": False, "reason": str(exc)}
        return {"ok": True}

    def copy_path(self, path):
        path = str(path or "").strip()
        if not path:
            return {"ok": False, "reason": "路径是空的"}
        ok = _set_clipboard(path)
        return {"ok": ok, "path": path, "reason": "路径已复制" if ok else "写剪贴板失败"}


_INSTANCE = None


def create(root, hooks):  # noqa: ARG001 - 外壳统一按这个签名造对象
    global _INSTANCE
    if _INSTANCE is None:
        _INSTANCE = FileSearchManager()
    return _INSTANCE