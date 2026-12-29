# -*- coding: utf-8 -*-
"""版本检测与自动更新。

数据来源是 GitHub Releases 的 `latest` 接口，不需要 token（公开仓库够用）。

流程：
    1. `check(repo)`              读 releases/latest，挑出安装包资产
    2. `is_newer(latest, current)` 四段版本号逐段比大小
    3. `download(asset, dest)`     流式下载到缓存目录（默认 %LOCALAPPDATA%\\WildCodeToolbox\\cache\\updates），校验体积与 sha256
    4. `install(path)`             调起 Inno Setup 的安装包（/SILENT /NORESTART），装完由安装包重启程序

配置存在 %APPDATA%\\WildCodeToolbox\\config.json 的 update 段：
    repo             覆盖内置更新源（正常不用填，空着就用 appinfo.DEFAULT_UPDATE_REPO）
    auto             启动后自动检查 + 运行期定时检查
    interval_hours   自动检查间隔
    last_check       上次检查时间戳
    skipped          手动跳过的版本号（自动检查不再提示，手动检查仍会显示）
"""

import hashlib
import http.client
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

from modules import appinfo, settings

API_URL = "https://api.github.com/repos/%s/releases/latest"
RELEASE_PAGE = appinfo.UPDATE_URL
USER_AGENT = "%s-Updater/%s" % (appinfo.APP_ID, appinfo.version_text())
CHUNK = 64 * 1024

# 内置源；测试或不带内置源的环境可以置空
DEFAULT_REPO = appinfo.DEFAULT_UPDATE_REPO
# 运行期多久看一眼要不要检查（真查不查还要过 should_auto_check 的间隔）
TICK_SECONDS = 30 * 60
# 国内访问 GitHub 偶尔读超时/断流：读接口 15 秒 × 3 次，下载按断点续传最多 5 段
CHECK_TIMEOUT = 15
CHECK_RETRIES = 2
DOWNLOAD_TIMEOUT = 60
DOWNLOAD_RETRIES = 4
RETRY_BACKOFF = 0.8
# 国内下载镜像：安装包与便携版都按同名文件放 OSS downloads/toolbox/；404 时自动回退 GitHub
DOWNLOAD_MIRROR = "https://wildcode-downloads.oss-cn-chengdu.aliyuncs.com/toolbox/%s"


# ---------------------------------------------------------------- 版本
def parse_version(text):
    return appinfo.version_tuple(text)


def is_newer(latest, current=None):
    """latest 是否比 current 新。四段对齐后逐段比较，缺的补 0。"""
    left = list(parse_version(latest))
    right = list(parse_version(current or appinfo.__version__))
    width = max(len(left), len(right))
    left += [0] * (width - len(left))
    right += [0] * (width - len(right))
    return tuple(left) > tuple(right)


# ---------------------------------------------------------------- 配置
def _update_conf(config=None):
    config = settings.load_config() if config is None else config
    return config.setdefault("update", {})


def state():
    """当前更新配置（副本，改完用 save_state 落盘）。"""
    return dict(_update_conf())


def save_state(**changes):
    config = settings.load_config()
    section = config.setdefault("update", {})
    section.update(changes)
    return settings.save_config(config)


def repo_name():
    """配置里写了就用配置，否则用内置源。"""
    override = str(state().get("repo") or "").strip().strip("/")
    return override or str(DEFAULT_REPO or "").strip().strip("/")


def set_repo(repo):
    return save_state(repo=str(repo or "").strip().strip("/"))


def toggled_auto(enabled):
    return save_state(auto=bool(enabled))


def set_interval(hours):
    try:
        hours = max(1, min(720, int(hours)))
    except (TypeError, ValueError):
        return False
    return save_state(interval_hours=hours)


def skip_version(version):
    return save_state(skipped=str(version or ""))


def should_auto_check(now=None):
    config = state()
    if not config.get("auto", True):
        return False, "自动检查已关闭"
    if not repo_name():
        return False, "没有可用的更新源"
    last = int(config.get("last_check") or 0)
    interval = max(1, int(config.get("interval_hours") or 24)) * 3600
    now = int(now or time.time())
    if last and now - last < interval:
        return False, "距上次检查不到 %d 小时" % (interval // 3600)
    return True, ""


def needs_attention(info):
    """自动检查时，这个结果值不值得打扰用户。"""
    if not info or not info.get("ok") or not info.get("has_update"):
        return False
    if str(state().get("skipped") or "") == str(info.get("version") or ""):
        return False
    return True


# ---------------------------------------------------------------- 网络
def _opener():
    return urllib.request.build_opener()


def _fetch_latest(repo, timeout):
    request = urllib.request.Request(
        API_URL % repo,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/vnd.github+json",
        },
    )
    with _opener().open(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def check(repo=None, timeout=CHECK_TIMEOUT, retries=CHECK_RETRIES):
    """读 GitHub 最新 release。

    读超时/连接抖动/GitHub 5xx 自动重试（默认最多 3 次），避免网络稍抖就误报失败。

    返回 dict：
        ok / error           是否成功、失败原因
        version / tag / name 版本号与标题
        notes / html_url     发布说明、发布页地址
        published_at         发布时间
        has_update           是否比本机新
        asset                {name, size, url, digest}，挑不到安装包时为 None
    """
    repo = (repo or repo_name()).strip().strip("/")
    if not repo:
        return {"ok": False, "error": "没有可用的更新源（内置源为空且配置里也没写）"}
    if not re.match(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$", repo):
        return {"ok": False, "error": "更新源格式不对，应该是 账号/仓库"}

    attempts = max(1, int(retries) + 1)
    payload = None
    last_timeout = ""
    last_connect = ""
    last_parse = ""
    for attempt in range(attempts):
        try:
            payload = _fetch_latest(repo, timeout)
            break
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return {"ok": False, "error": "仓库或 release 不存在：%s" % repo}
            if exc.code == 403:
                return {"ok": False, "error": "GitHub 限流了（未登录每小时 60 次），过一会儿再试"}
            if (exc.code == 429 or 500 <= exc.code < 600) and attempt < attempts - 1:
                time.sleep(RETRY_BACKOFF * (attempt + 1))
                continue
            return {"ok": False, "error": "GitHub 返回 HTTP %s" % exc.code}
        except urllib.error.URLError as exc:
            reason = exc.reason
            if isinstance(reason, TimeoutError) or "timed out" in str(reason).lower():
                last_timeout = str(reason) or "timed out"
            else:
                last_connect = str(reason) or "未知网络错误"
        except TimeoutError as exc:
            last_timeout = str(exc) or "timed out"
        except OSError as exc:
            if isinstance(exc, TimeoutError) or "timed out" in str(exc).lower():
                last_timeout = str(exc) or "timed out"
            else:
                last_connect = str(exc) or "未知网络错误"
        except ValueError as exc:
            last_parse = str(exc)
        if attempt < attempts - 1:
            time.sleep(RETRY_BACKOFF * (attempt + 1))

    if payload is None:
        if last_timeout:
            return {"ok": False,
                    "error": "连接 GitHub 超时（单次 %s 秒，已尝试 %d 次），请检查网络或代理后再试"
                             % (timeout, attempts)}
        if last_parse:
            return {"ok": False, "error": "解析发布信息失败：%s" % last_parse}
        return {"ok": False,
                "error": "连不上 GitHub：%s（已尝试 %d 次）" % (last_connect or "网络异常", attempts)}

    tag = str(payload.get("tag_name") or "").strip()
    version = ".".join(str(part) for part in parse_version(tag))
    assets = payload.get("assets") or []
    asset = pick_installer(assets)
    info = {
        "ok": True,
        "error": "",
        "repo": repo,
        "tag": tag,
        "version": version,
        "name": str(payload.get("name") or tag),
        "notes": str(payload.get("body") or "").strip(),
        "html_url": str(payload.get("html_url") or (RELEASE_PAGE % repo)),
        "published_at": str(payload.get("published_at") or ""),
        "asset": asset,
        "assets": [
            {"name": str(item.get("name") or ""), "size": int(item.get("size") or 0),
             "url": str(item.get("browser_download_url") or "")}
            for item in assets
        ],
        "has_update": is_newer(tag),
    }
    if info["has_update"] and asset is None:
        info["error"] = "新版本里没找到安装包（要上传 *-Setup-*.exe）"
        info["ok"] = False
    return info


def pick_installer(assets):
    """从资产列表里挑安装包：优先 Setup，排除便携版、校验文件、签名文件。"""
    candidates = []
    for item in assets or []:
        name = str(item.get("name") or "")
        url = str(item.get("browser_download_url") or item.get("url") or "")
        lower = name.lower()
        if not url or not lower.endswith(".exe"):
            continue
        if any(bad in lower for bad in ("portable", "onefile", "sha256", ".sig", "checksum")):
            continue
        score = 0
        if "setup" in lower or "installer" in lower or "安装" in name:
            score += 2
        if appinfo.APP_ID.lower() in lower:
            score += 1
        candidates.append((score, name, item))
    if not candidates:
        return None
    candidates.sort(key=lambda row: (-row[0], row[1]))
    best = candidates[0][2]
    return {
        "name": str(best.get("name") or ""),
        "size": int(best.get("size") or 0),
        "url": str(best.get("browser_download_url") or best.get("url") or ""),
        "digest": str(best.get("digest") or ""),
    }


def download_dir():
    """安装包下载目录，落在用户在设置里指定的缓存目录下。"""
    path = os.path.join(settings.cache_dir(), "updates")
    try:
        os.makedirs(path, exist_ok=True)
    except OSError:
        pass
    return path


def partial_size(asset, dest_dir=None):
    """已经下过一半的文件有多大（续传起点），没有就是 0。"""
    if not asset or not asset.get("name"):
        return 0
    path = os.path.join(dest_dir or download_dir(),
                        os.path.basename(asset["name"]) + ".part")
    try:
        return os.path.getsize(path) if os.path.isfile(path) else 0
    except OSError:
        return 0


def download_urls(asset):
    """下载候选地址：GitHub 资产先走国内 OSS 镜像，镜像没有或挂了再回退 GitHub。"""
    primary = str((asset or {}).get("url") or "").strip()
    name = os.path.basename(str((asset or {}).get("name") or ""))
    urls = []
    host = (urllib.parse.urlparse(primary).hostname or "").lower()
    is_github = host == "github.com" or host.endswith(".github.com") or host.endswith(".githubusercontent.com")
    if DOWNLOAD_MIRROR and name and is_github:
        urls.append(DOWNLOAD_MIRROR % urllib.parse.quote(name))
    if primary and primary not in urls:
        urls.append(primary)
    return urls


def download(asset, dest_dir=None, progress=None, cancel=None,
             timeout=DOWNLOAD_TIMEOUT, retries=DOWNLOAD_RETRIES):
    """下载安装包；progress(已下载, 总大小)，cancel() 返回 True 就中断。

    先尝试国内 OSS 镜像，镜像没传或连不上再回退 GitHub 原地址；单次中断会保留
    .part 并从断点带 Range 自动续传，每个地址最多重试到总次数；取消才删半截文件。
    返回 (ok, path_or_error, error_text)。
    """
    urls = download_urls(asset)
    if not urls:
        return False, "", "没有可下载的安装包"
    dest_dir = dest_dir or download_dir()
    os.makedirs(dest_dir, exist_ok=True)
    name = os.path.basename(asset.get("name") or "Setup.exe")
    target = os.path.join(dest_dir, name)
    part = target + ".part"
    total = int(asset.get("size") or 0)
    digest = str(asset.get("digest") or "")
    attempts = max(1, int(retries) + 1)
    last_error = ""
    last_timeout = ""
    missing_asset = False
    completed = False
    total_attempts = 0

    for index, url in enumerate(urls):
        is_primary = index == len(urls) - 1
        # 镜像最多试 2 次，别在镜像上耗太久；GitHub 原地址允许试满
        url_attempts = attempts if is_primary else min(2, attempts)
        for attempt in range(url_attempts):
            total_attempts += 1
            if cancel is not None and cancel():
                if os.path.isfile(part):
                    os.remove(part)
                return False, "", "已取消下载"

            base = os.path.getsize(part) if os.path.isfile(part) else 0
            if total and base > total:
                base = 0
                os.remove(part)
            if total and base == total:
                completed = True
                break

            headers = {"User-Agent": USER_AGENT, "Accept": "application/octet-stream"}
            if base:
                headers["Range"] = "bytes=%d-" % base
            request = urllib.request.Request(url, headers=headers)
            skip_url = False
            try:
                with _opener().open(request, timeout=timeout) as response:
                    status = getattr(response, "status", 200)
                    resumed = bool(base and status == 206)
                    mode = "ab" if resumed else "wb"
                    if not resumed:
                        base = 0
                    done = base
                    with open(part, mode) as handle:
                        while True:
                            if cancel is not None and cancel():
                                handle.close()
                                os.remove(part)
                                return False, "", "已取消下载"
                            chunk = response.read(CHUNK)
                            if not chunk:
                                break
                            handle.write(chunk)
                            done += len(chunk)
                            if progress is not None:
                                progress(done, total or done)
                actual = os.path.getsize(part) if os.path.isfile(part) else 0
                if total and actual < total:
                    last_error = "下载不完整（%d / %d 字节）" % (actual, total)
                else:
                    completed = True
                    break
            except urllib.error.HTTPError as exc:
                if exc.code in (403, 404):
                    if is_primary and exc.code == 404:
                        missing_asset = True
                        last_error = "安装包不存在（HTTP 404），可能这个 Release 的资产被删了"
                    else:
                        last_error = "下载源返回 HTTP %s" % exc.code
                    skip_url = True
                elif exc.code == 416:
                    if os.path.isfile(part):
                        os.remove(part)
                    last_error = "下载断点失效，已从头重下"
                    if attempt < url_attempts - 1:
                        time.sleep(RETRY_BACKOFF * (attempt + 1))
                        continue
                elif (exc.code == 429 or 500 <= exc.code < 600) and attempt < url_attempts - 1:
                    last_error = "HTTP %s" % exc.code
                    time.sleep(RETRY_BACKOFF * (attempt + 1))
                    continue
                elif is_primary:
                    return False, "", "HTTP %s" % exc.code
                else:
                    last_error = "下载源返回 HTTP %s" % exc.code
                    skip_url = True
            except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as exc:
                reason = getattr(exc, "reason", exc)
                if isinstance(exc, TimeoutError) or isinstance(reason, TimeoutError) \
                        or "timed out" in str(exc).lower() or "timed out" in str(reason).lower():
                    last_timeout = str(reason) or "timed out"
                    last_error = "连接下载源超时"
                else:
                    last_error = "连接中断：%s" % (reason,)

            if skip_url:
                break
            if attempt < url_attempts - 1:
                time.sleep(RETRY_BACKOFF * (attempt + 1))

        if completed:
            break

    actual = os.path.getsize(part) if os.path.isfile(part) else 0
    if not completed:
        keep_hint = "，已保留断点，可再点「下载并安装」继续续传" if actual else ""
        if missing_asset:
            return False, "", last_error
        if last_timeout:
            return False, "", "下载超时（已尝试 %d 次）%s" % (total_attempts, keep_hint)
        if last_error:
            return False, "", "%s（已尝试 %d 次）%s" % (last_error, total_attempts, keep_hint)
        return False, "", "下载不完整（%d / %d 字节）%s" % (actual, total, keep_hint)

    if digest:
        actual_hash = sha256_file(part)
        expected = digest.split(":", 1)[-1].lower()
        if actual_hash and actual_hash != expected:
            os.remove(part)
            return False, "", "校验和不一致，已删除下载文件"
    os.replace(part, target)
    return True, target, ""


def sha256_file(path):
    try:
        hasher = hashlib.sha256()
        with open(path, "rb") as handle:
            for chunk in iter(lambda: handle.read(CHUNK), b""):
                hasher.update(chunk)
        return hasher.hexdigest()
    except OSError:
        return ""


def install(path, silent=True):
    """调起安装包。装完由安装包按 Run 段重新拉起程序。

    Inno Setup 参数：/SILENT 只显示进度条，/NORESTART 不重启系统，
    /CLOSEAPPLICATIONS 遇到占用自动关闭旧实例。
    """
    if not path or not os.path.isfile(path):
        return False, "安装包不存在：%s" % path
    args = [path]
    if silent:
        args += ["/SILENT", "/NORESTART", "/CLOSEAPPLICATIONS"]
    try:
        subprocess.Popen(args, close_fds=True)
        return True, ""
    except OSError as exc:
        return False, "启动安装包失败：%s" % exc


def last_check_text():
    stamp = int(state().get("last_check") or 0)
    if not stamp:
        return "从未检查"
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(stamp))


def mark_checked():
    return save_state(last_check=int(time.time()))


def installed_by_setup():
    """判断是不是安装包装的（安装包会在 exe 同级放 unins000.exe）。"""
    if not getattr(sys, "frozen", False):
        return False
    folder = os.path.dirname(os.path.abspath(sys.executable))
    return os.path.isfile(os.path.join(folder, "unins000.exe"))
