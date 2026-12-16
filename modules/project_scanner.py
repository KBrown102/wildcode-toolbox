# -*- coding: utf-8 -*-
"""项目扫描：把 desk-shelf 的扫描逻辑移植进 WildCode 工具箱（多目录支持）。

对每个根目录，把它的直接子文件夹当"项目"扫描：统计文件数/大小/修改时间/
扩展名，检测 readme/git/license/tests/pkg/ci/assets/lockfile 标志，
并给出启发式完成度（0-100）与一句话介绍。纯函数可单独测试。
"""

import os

# 项目结构标志
_CODE_EXTS = {
    "js", "ts", "jsx", "tsx", "py", "go", "rs", "java", "c", "cpp", "h", "hpp",
    "cs", "php", "rb", "vue", "svelte", "html", "css", "scss", "less", "json",
    "yaml", "yml", "toml", "sql", "sh", "bat", "kt", "swift", "r", "m", "lua",
    "dart", "ex", "exs", "clj", "scala", "groovy", "nim", "zig", "pl", "pm",
}
_IMG_EXTS = {"png", "jpg", "jpeg", "gif", "svg", "webp", "bmp", "ico", "avif"}
_DOC_EXTS = {"md", "txt", "rst", "pdf", "doc", "docx", "rtf", "adoc"}

_LOCKFILES = {
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "cargo.lock",
    "poetry.lock", "pipfile.lock", "gemfile.lock", "composer.lock", "go.sum",
}
_PKG_NAMES = {
    "package.json", "cargo.toml", "pyproject.toml", "requirements.txt",
    "setup.py", "pom.xml", "build.gradle", "go.mod", "cmakelists.txt",
    "makefile", "composer.json", "pubspec.yaml", "gemfile", "mix.exs", "project.clj",
}

# 跳过噪音目录，避免大项目卡死
_NOISE_DIRS = {"node_modules", "dist", "build", ".next", "target", "__pycache__", ".venv", "venv"}

MAX_FILES = 3000
MAX_DEPTH = 7


def _ext_of(name):
    index = name.rfind(".")
    return name[index + 1:].lower() if index >= 0 else ""


def walk_project(directory, name):
    """扫描单个项目目录，返回结构化结果。"""
    result = {
        "name": name,
        "path": directory,
        "fileCount": 0,
        "dirCount": 0,
        "totalBytes": 0,
        "lastModified": 0,
        "extCounts": {},
        "flags": {
            "readme": False, "git": False, "license": False, "tests": False,
            "pkg": False, "ci": False, "assets": False, "lockfile": False, "src": False,
        },
        "sampleFiles": [],
    }

    def walk(current, depth):
        try:
            entries = os.scandir(current)
        except OSError:
            return
        with entries:
            for entry in entries:
                if result["fileCount"] >= MAX_FILES:
                    return
                lower = entry.name.lower()
                if entry.is_dir(follow_symlinks=False):
                    if depth > 0 and lower in _NOISE_DIRS:
                        if lower == "node_modules":
                            continue
                        if lower in ("dist", "build", "__pycache__", ".venv", "venv"):
                            continue
                    result["dirCount"] += 1
                    if lower == ".git":
                        result["flags"]["git"] = True
                        continue
                    if lower in ("tests", "test", "__tests__"):
                        result["flags"]["tests"] = True
                    if depth < MAX_DEPTH:
                        walk(entry.path, depth + 1)
                elif entry.is_file(follow_symlinks=False):
                    result["fileCount"] += 1
                    ext = _ext_of(entry.name)
                    if ext:
                        result["extCounts"][ext] = result["extCounts"].get(ext, 0) + 1
                    if lower.startswith("readme") or lower in ("how.to", "intro"):
                        result["flags"]["readme"] = True
                    elif lower.startswith(("license", "licence", "copying")):
                        result["flags"]["license"] = True
                    elif lower in _LOCKFILES:
                        result["flags"]["lockfile"] = True
                    elif lower in _PKG_NAMES:
                        result["flags"]["pkg"] = True
                    elif ("test" in lower or "spec" in lower) and ext in ("js", "ts", "py", "go", "rs", "java", "rb"):
                        result["flags"]["tests"] = True
                    elif lower in (".gitlab-ci.yml", "travis.yml", ".circleci"):
                        result["flags"]["ci"] = True
                    elif ext in _IMG_EXTS:
                        result["flags"]["assets"] = True
                    try:
                        stat = entry.stat(follow_symlinks=False)
                        result["totalBytes"] += stat.st_size
                        if stat.st_mtime > result["lastModified"]:
                            result["lastModified"] = int(stat.st_mtime)
                    except OSError:
                        pass
                    if len(result["sampleFiles"]) < 30:
                        result["sampleFiles"].append(entry.name)

    walk(directory, 0)
    return _post_process(result)


def _post_process(result):
    """补充分类与启发式完成度。"""
    cats = {"code": 0, "img": 0, "doc": 0, "other": 0}
    for ext, count in result["extCounts"].items():
        if ext in _CODE_EXTS:
            cats["code"] += count
        elif ext in _IMG_EXTS:
            cats["img"] += count
        elif ext in _DOC_EXTS:
            cats["doc"] += count
        else:
            cats["other"] += count
    result["cats"] = cats
    result["topTypes"] = [
        ext for ext, _count in sorted(result["extCounts"].items(), key=lambda item: item[1], reverse=True)[:3]
    ]
    result["flags"]["src"] = cats["code"] > 0

    score = 0
    reasons = []
    if result["flags"]["readme"]:
        score += 18
        reasons.append("有说明文档")
    if result["flags"]["src"]:
        score += 28
        reasons.append("有源码")
    if result["flags"]["git"]:
        score += 12
        reasons.append("已纳入版本管理")
    if result["flags"]["pkg"]:
        score += 12
        reasons.append("有依赖/构建配置")
    if result["flags"]["tests"]:
        score += 10
        reasons.append("有测试")
    if result["flags"]["ci"]:
        score += 6
        reasons.append("有 CI")
    if result["flags"]["license"]:
        score += 4
        reasons.append("有许可证")
    if result["flags"]["assets"]:
        score += 4
        reasons.append("有资源/截图")
    if result["fileCount"] >= 50:
        score += 6
    elif result["fileCount"] >= 20:
        score += 4
    elif result["fileCount"] >= 8:
        score += 2
    result["heuristicCompletion"] = max(0, min(100, score))
    result["heuristicReasons"] = reasons

    markers = []
    if result["flags"]["readme"]:
        markers.append("README")
    if result["flags"]["git"]:
        markers.append(".git")
    if result["flags"]["pkg"]:
        markers.append("构建配置")
    if result["flags"]["tests"]:
        markers.append("测试")
    if result["flags"]["ci"]:
        markers.append("CI")
    if result["flags"]["assets"]:
        markers.append("资源")
    type_text = "/".join(result["topTypes"]) if result["topTypes"] else "未知类型"
    result["heuristicIntro"] = "%d 个文件 · 主要为 %s" % (result["fileCount"], type_text)
    if markers:
        result["heuristicIntro"] += " · 含 " + "/".join(markers)
    return result


def scan_roots(roots):
    """扫描多个根目录；每个根目录的直接子文件夹视为一个项目。

    返回 {"scannedAt": int, "groups": [{"root": str, "projects": [project, ...]}]}
    按最后修改时间倒序排列每个组内的项目。
    """
    groups = []
    for root in roots:
        root = os.path.abspath(root)
        if not os.path.isdir(root):
            continue
        projects = []
        try:
            names = os.listdir(root)
        except OSError:
            names = []
        for name in names:
            full = os.path.join(root, name)
            if os.path.isdir(full) and not os.path.islink(full):
                projects.append(walk_project(full, name))
        projects.sort(key=lambda p: p["lastModified"], reverse=True)
        groups.append({"root": root, "projects": projects})
    import time
    return {"scannedAt": int(time.time()), "groups": groups}
