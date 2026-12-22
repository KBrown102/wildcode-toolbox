# -*- coding: utf-8 -*-
"""组件插件宿主：发现 plugins 目录、校验 manifest、按契约创建组件。

一个组件就是一个目录：

    plugins/<id>/
        manifest.json     描述信息（名称、图标、配置段、详情页类型、权限声明）
        component.py      可选；有后台对象时提供 create(root, hooks) -> 管理器
        icon.png          可选

宿主只关心 manifest 里的契约，不知道任何具体组件类；新增组件只要放一个目录。
"""

import importlib.util
import json
import os
import shutil
import sys

REQUIRED_KEYS = ("id", "name")
MANIFEST_NAME = "manifest.json"
COMPONENT_NAME = "component.py"
UI_NAME = "ui.py"

_plugins = None
_errors = None


def _bundle_token() -> str:
    """用 exe 的修改时间 + 体积当版本标记，换版本后重新同步插件。"""
    try:
        stat = os.stat(os.path.abspath(sys.executable))
        return "%d|%d" % (int(stat.st_mtime), stat.st_size)
    except OSError:
        return ""


def _has_manifest(directory: str) -> bool:
    if not os.path.isdir(directory):
        return False
    for name in os.listdir(directory):
        if os.path.isfile(os.path.join(directory, name, MANIFEST_NAME)):
            return True
    return False


def _cache_bundled_plugins(source: str) -> str:
    """把打包里的插件同步到缓存目录的 plugins（默认 %LOCALAPPDATA%\\WildCodeToolbox\\cache\\plugins）。

    onefile 包运行时会解压到 %TEMP%\\_MEIxxxx，那个目录被清理（管家清垃圾、
    父进程被强杀）之后，界面模块就找不到了。同步一份到用户目录，插件不再
    依赖临时解压目录；用户也可以往这个目录里自己丢插件。
    同步失败就退回源目录，不影响启动。
    """
    from modules import settings
    dest = os.path.join(settings.cache_dir(), "plugins")
    token = _bundle_token()
    token_file = os.path.join(dest, ".bundle")
    try:
        cached = ""
        if os.path.isfile(token_file):
            with open(token_file, "r", encoding="utf-8") as handle:
                cached = handle.read().strip()
        if cached == token and _has_manifest(dest):
            return dest
        os.makedirs(dest, exist_ok=True)
        for name in os.listdir(source):
            src = os.path.join(source, name)
            dst = os.path.join(dest, name)
            if os.path.isdir(src):
                shutil.copytree(src, dst, dirs_exist_ok=True)
            else:
                shutil.copy2(src, dst)
        with open(token_file, "w", encoding="utf-8") as handle:
            handle.write(token)
        return dest if _has_manifest(dest) else source
    except (OSError, shutil.Error):
        return source


def plugin_root():
    """插件目录：优先 exe 同级的 plugins（便于用户自己往里丢），其次缓存目录，最后临时解压目录。"""
    candidates = []
    if getattr(sys, "frozen", False):
        candidates.append(os.path.join(os.path.dirname(os.path.abspath(sys.executable)),
                                      "plugins"))
        meipass = getattr(sys, "_MEIPASS", None)
        bundled = os.path.join(meipass, "plugins") if meipass else ""
        from modules import settings
        cached = os.path.join(settings.cache_dir(), "plugins")
        if bundled and os.path.isdir(bundled):
            candidates.append(_cache_bundled_plugins(bundled))
            candidates.append(bundled)
        elif os.path.isdir(cached):
            candidates.append(cached)
    else:
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        candidates.append(os.path.join(base, "plugins"))
    for path in candidates:
        if os.path.isdir(path):
            return path
    return candidates[0] if candidates else ""


class Plugin(object):
    """一个组件的元信息 + 按需加载的工厂函数。"""

    def __init__(self, directory, data):
        self.dir = directory
        self.id = str(data.get("id") or "")
        self.name = str(data.get("name") or self.id)
        self.icon = str(data.get("icon") or "")
        self.summary = str(data.get("summary") or "")
        self.detail_desc = str(data.get("detailDesc") or "")
        self.version = str(data.get("version") or "")
        self.category = str(data.get("category") or "")
        self.order = int(data.get("order") or 100)
        self.section = str(data.get("section") or self.id)
        self.detail = str(data.get("detail") or "generic")
        self.manager_key = str(data.get("managerKey") or "")
        self.status_kind = str(data.get("statusKind") or "generic")
        self.has_manager = bool(data.get("hasManager", False))
        self.standalone = bool(data.get("standalone", False))
        self.isolate = bool(data.get("isolate", False))
        # webApp: 独立窗走 WebView2（组件自己的界面），否则走 Tk 的 plugin_page
        self.web_app = bool(data.get("webApp", False))
        # alwaysOn: 没有开关的组件（随手打开就有用，不占后台）
        self.always_on = bool(data.get("alwaysOn", False))
        self.permissions = list(data.get("permissions") or [])
        self.exclusive = list(data.get("exclusive") or [])
        defaults = data.get("defaults")
        self.defaults = defaults if isinstance(defaults, dict) else {}
        self.ui = str(data.get("ui") or "")
        self._factory = None
        self._ui_module = None

    def component_path(self):
        return os.path.join(self.dir, COMPONENT_NAME)

    def factory(self):
        """加载 component.py 里的 create(root, hooks)；没有该文件返回 None。"""
        if self._factory is not None:
            return self._factory
        path = self.component_path()
        if not os.path.isfile(path):
            return None
        name = "wildcodetoolbox_plugin_%s" % self.id.replace("-", "_")
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        factory = getattr(module, "create", None)
        if not callable(factory):
            raise ValueError("%s 里没有定义 create(root, hooks)" % path)
        self._factory = factory
        return factory

    def ui_spec(self):
        """界面模块声明：manifest 的 ui 字段，缺省时看目录里有没有 ui.py。"""
        if self.ui:
            return self.ui
        if os.path.isfile(os.path.join(self.dir, UI_NAME)):
            return UI_NAME
        return ""

    def ui_module(self):
        """加载插件界面模块（带 build(page) 的模块）；没有声明返回 None。

        ui 字段两种写法：
            "ui.py"            插件目录里的文件（随插件一起分发）
            "gui.accel_ui"     宿主模块的 dotted path（多个插件共用同一套界面）
        """
        if self._ui_module is not None:
            return self._ui_module
        spec = self.ui_spec()
        if not spec:
            return None
        if spec.endswith(".py"):
            path = spec if os.path.isabs(spec) else os.path.join(self.dir, spec)
            if not os.path.isfile(path):
                raise ValueError("界面模块不存在：%s（关闭所有 WildCode 工具箱进程后重新打开即可恢复）" % path)
            name = "wildcodetoolbox_ui_%s" % self.id.replace("-", "_")
            loader = importlib.util.spec_from_file_location(name, path)
            module = importlib.util.module_from_spec(loader)
            loader.loader.exec_module(module)
        else:
            module = importlib.import_module(spec)
        if not callable(getattr(module, "build", None)):
            raise ValueError("%s 里没有定义 build(page)" % spec)
        self._ui_module = module
        return module

    def __repr__(self):
        return "<Plugin %s v%s>" % (self.id, self.version)


def _read_manifest(directory):
    path = os.path.join(directory, MANIFEST_NAME)
    with open(path, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError("manifest 不是对象")
    for key in REQUIRED_KEYS:
        if not str(data.get(key) or "").strip():
            raise ValueError("manifest 缺少字段 %s" % key)
    return data


def load_plugins(force=False):
    """扫描 plugins 目录，返回按 order 排序的 Plugin 列表；坏 manifest 记进 errors。"""
    global _plugins, _errors
    if _plugins is not None and not force:
        return _plugins
    root = plugin_root()
    found = []
    errors = []
    if os.path.isdir(root):
        for entry in sorted(os.listdir(root)):
            directory = os.path.join(root, entry)
            if not os.path.isdir(directory):
                continue
            if entry.startswith((".", "_")) or entry == "__pycache__":
                continue
            manifest = os.path.join(directory, MANIFEST_NAME)
            if not os.path.isfile(manifest):
                # 只有真像组件的目录（带 component.py）才报错，杂项目录直接忽略
                if os.path.isfile(os.path.join(directory, COMPONENT_NAME)):
                    errors.append((entry, "ValueError: 缺少 manifest.json"))
                continue
            try:
                plugin = Plugin(directory, _read_manifest(directory))
            except Exception as exc:  # noqa: BLE001
                errors.append((entry, "%s: %s" % (type(exc).__name__, exc)))
                continue
            found.append(plugin)
    found.sort(key=lambda item: (item.order, item.id))
    ids = [item.id for item in found]
    duplicated = {item for item in ids if ids.count(item) > 1}
    if duplicated:
        errors.append(("*", "组件 id 重复：%s" % ", ".join(sorted(duplicated))))
        found = [item for item in found if item.id not in duplicated]
    _plugins = found
    _errors = errors
    _register_defaults(found)
    return _plugins


def _register_defaults(plugins):
    try:
        from modules import settings
    except Exception:  # noqa: BLE001
        return
    for plugin in plugins:
        if plugin.defaults:
            settings.register_defaults(plugin.section, plugin.defaults)


def plugins(force=False):
    return load_plugins(force=force)


def errors(force=False):
    load_plugins(force=force)
    return list(_errors or [])


def get(plugin_id):
    for plugin in plugins():
        if plugin.id == plugin_id:
            return plugin
    return None


def sections():
    return [plugin.section for plugin in plugins()]


def create_manager(plugin, root, hooks=None):
    """按插件契约创建后台对象；插件没有 component.py 时返回 None。"""
    factory = plugin.factory()
    if factory is None:
        return None
    return factory(root, hooks or {})


def describe(force=False):
    """给组件中心用的纯数据快照（不创建任何对象）。"""
    return [
        {
            "id": item.id,
            "name": item.name,
            "icon": item.icon,
            "summary": item.summary,
            "version": item.version,
            "category": item.category,
            "section": item.section,
            "detail": item.detail,
            "statusKind": item.status_kind,
            "managerKey": item.manager_key,
            "standalone": item.standalone,
            "isolate": item.isolate,
            "webApp": item.web_app,
            "alwaysOn": item.always_on,
            "permissions": item.permissions,
            "exclusive": item.exclusive,
        }
        for item in plugins(force=force)
    ]
