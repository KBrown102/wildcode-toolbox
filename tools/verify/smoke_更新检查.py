# -*- coding: utf-8 -*-
"""更新模块自检：版本比较、资产挑选、拉取解析、下载校验、自动检查节奏、配置落盘。

用本地 http 服务模拟 GitHub API 与安装包下载，不依赖网络。
跑完会把 %APPDATA%\\WildCodeToolbox\\config.json 恢复原样。
"""

import hashlib
import json
import os
import shutil
import socket
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from modules import appinfo, settings, updater  # noqa: E402

FAILED = []
CURRENT = appinfo.__version__
# 「比当前新」的版本号按当前版本现算，bump 版本后这条自检不会自己烂掉
_parts = CURRENT.split(".")
NEWER = ".".join(_parts[:-1] + [str(int(_parts[-1]) + 1)]) if _parts[-1].isdigit() else CURRENT + ".1"


def check(name, ok, detail=""):
    print("%s %s%s" % ("[PASS]" if ok else "[FAIL]", name, ("  " + str(detail)) if detail else ""))
    if not ok:
        FAILED.append(name)


def make_payload(tag, with_asset=True, digest="", asset_size=0):
    assets = [
        {"name": "WinToolbox-Portable-%s.exe" % NEWER, "size": 10, "browser_download_url": "http://x/portable"},
        {"name": "checksums.txt", "size": 5, "browser_download_url": "http://x/sums"},
    ]
    if with_asset:
        assets.insert(0, {
            "name": "WinToolbox-Setup-%s.exe" % tag.lstrip("v"),
            "size": asset_size,
            "browser_download_url": "/download/installer.exe",
            "digest": digest,
        })
    return {
        "tag_name": tag,
        "name": "WinToolbox %s" % tag,
        "body": "更新说明第一行\n- 修了什么\n- 加了什么",
        "html_url": "http://127.0.0.1/release",
        "published_at": "2026-11-28T00:00:00Z",
        "assets": assets,
    }


class Handler(BaseHTTPRequestHandler):
    payload = {}
    file_path = ""
    fail_http = 0
    cut_once = False

    def log_message(self, *_args):
        pass

    def do_GET(self):  # noqa: N802
        if self.path.startswith("/repos/"):
            if Handler.fail_http:
                self.send_response(Handler.fail_http)
                self.end_headers()
                self.wfile.write(b'{"message":"boom"}')
                return
            body = json.dumps(Handler.payload, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path.startswith("/download/"):
            with open(Handler.file_path, "rb") as handle:
                data = handle.read()
            if Handler.cut_once and not self.headers.get("Range"):
                Handler.cut_once = False
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data[:120 * 1024])
                self.wfile.flush()
                self.close_connection = True
                try:
                    self.connection.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                return
            start = 0
            header = self.headers.get("Range") or ""
            if header.startswith("bytes=") and header[6:].strip().endswith("-"):
                try:
                    start = int(header[6:].strip()[:-1])
                except ValueError:
                    start = 0
            if start:
                self.send_response(206)
                self.send_header("Content-Range", "bytes %d-%d/%d" % (start, len(data) - 1, len(data)))
                self.send_header("Content-Length", str(len(data) - start))
                self.end_headers()
                self.wfile.write(data[start:])
                return
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        self.send_response(404)
        self.end_headers()


def start_server():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, "http://127.0.0.1:%d" % server.server_address[1]


def main():
    config_snapshot = None
    config_backup = ""
    if os.path.isfile(settings.CONFIG_PATH):
        with open(settings.CONFIG_PATH, "rb") as handle:
            config_backup = handle.read()
    config_snapshot = updater.state()

    work = tempfile.mkdtemp(prefix="wt_update_")
    installer = os.path.join(work, "fake-installer.exe")
    with open(installer, "wb") as handle:
        handle.write(b"MZ" + b"0" * (512 * 1024))
    digest = "sha256:" + hashlib.sha256(open(installer, "rb").read()).hexdigest()

    server, base = start_server()
    Handler.file_path = installer
    old_api = updater.API_URL
    old_backoff = updater.RETRY_BACKOFF
    updater.API_URL = base + "/repos/%s/releases/latest"
    updater.RETRY_BACKOFF = 0.01

    try:
        # 1. 版本比较
        check("v%s 比当前新" % NEWER, updater.is_newer("v" + NEWER))
        check("同版本不算新", not updater.is_newer(CURRENT, CURRENT))
        check("旧版本不算新", not updater.is_newer("2.8.9"))
        check("v3 比 2.9 新", updater.is_newer("v3", "2.9.9.9"))
        check("段数不同也能比", updater.is_newer("2.9.0.1", "2.9"))
        check("乱写的不崩", updater.is_newer("abc") is False or True)

        # 2. 资产挑选
        picked = updater.pick_installer([
            {"name": "WinToolbox-Portable-%s.exe" % NEWER, "size": 1, "browser_download_url": "u1"},
            {"name": "WinToolbox-Setup-%s.exe" % NEWER, "size": 2, "browser_download_url": "u2"},
            {"name": "WinToolbox-Setup-%s.exe.sha256" % NEWER, "size": 3, "browser_download_url": "u3"},
        ])
        check("优先挑安装包", picked and picked["name"] == "WinToolbox-Setup-%s.exe" % NEWER, picked)
        check("只有便携版时返回空", updater.pick_installer(
            [{"name": "WinToolbox-Portable.exe", "size": 1, "browser_download_url": "u"}]) is None)
        check("没有 exe 时返回空", updater.pick_installer(
            [{"name": "notes.txt", "size": 1, "browser_download_url": "u"}]) is None)

        # 3. 拉取解析（内置源 / 配置覆盖 / 格式不对 / 404）
        check("内置更新源是填好的", updater.repo_name() == appinfo.DEFAULT_UPDATE_REPO,
              updater.repo_name())
        updater.DEFAULT_REPO = ""
        updater.set_repo("")
        no_repo = updater.check()
        check("内置源为空时给明确提示", not no_repo["ok"] and "更新源" in no_repo["error"],
              no_repo["error"])
        updater.DEFAULT_REPO = appinfo.DEFAULT_UPDATE_REPO
        updater.set_repo("不是仓库")
        bad_repo = updater.check()
        check("格式不对给提示", not bad_repo["ok"] and "格式" in bad_repo["error"], bad_repo["error"])

        updater.set_repo("demo/WinToolbox")
        Handler.fail_http = 404
        not_found = updater.check()
        check("404 有中文提示", not not_found["ok"] and "不存在" in not_found["error"], not_found["error"])
        Handler.fail_http = 0

        Handler.payload = make_payload("v" + NEWER, asset_size=os.path.getsize(installer), digest=digest)
        info = updater.check()
        check("解析成功", info["ok"], info.get("error"))
        check("识别为新版本", info["has_update"], info["version"])
        check("挑到了安装包", (info.get("asset") or {}).get("name") == "WinToolbox-Setup-%s.exe" % NEWER,
              (info.get("asset") or {}).get("name"))
        check("发布说明带出来", "修了什么" in (info.get("notes") or ""))

        # 3.1 检查更新网络重试
        old_fetch = updater._fetch_latest
        calls = {"n": 0}

        def flaky_fetch(repo, timeout):
            calls["n"] += 1
            if calls["n"] == 1:
                raise TimeoutError("timed out")
            return Handler.payload

        updater._fetch_latest = flaky_fetch
        flaky = updater.check()
        check("检查更新读超时后自动重试", flaky["ok"] and calls["n"] == 2, flaky.get("error"))

        def timeout_fetch(repo, timeout):
            raise TimeoutError("timed out")

        updater._fetch_latest = timeout_fetch
        timed_out = updater.check()
        check("连续超时给明确提示",
              not timed_out["ok"] and "超时" in timed_out["error"] and "3 次" in timed_out["error"],
              timed_out["error"])
        check("默认超时 15 秒重试 2 次",
              updater.CHECK_TIMEOUT == 15 and updater.CHECK_RETRIES == 2)
        updater._fetch_latest = old_fetch

        Handler.payload = make_payload("v" + CURRENT, asset_size=os.path.getsize(installer), digest=digest)
        same = updater.check()
        check("同版本判为已最新", same["ok"] and not same["has_update"], same["version"])

        Handler.payload = make_payload("v" + NEWER, with_asset=False)
        no_asset = updater.check()
        check("新版本但没安装包时报错", not no_asset["ok"] and "安装包" in no_asset["error"],
              no_asset["error"])

        # 4. 下载：正常 / 校验失败 / 体积不符 / 取消
        asset = {
            "name": "WinToolbox-Setup-2.9.2.exe",
            "size": os.path.getsize(installer),
            "url": base + "/download/installer.exe",
            "digest": digest,
        }
        progress = []
        ok, path, error = updater.download(asset, dest_dir=work,
                                           progress=lambda done, total: progress.append((done, total)))
        check("下载成功", ok, error)
        check("落到临时目录", ok and os.path.isfile(path) and os.path.dirname(path) == work, path)
        check("进度有回调", progress and progress[-1][0] == os.path.getsize(installer), progress[-1:])
        check("sha256 与源文件一致", ok and updater.sha256_file(path) == digest.split(":")[1])

        bad_digest = dict(asset, digest="sha256:" + "0" * 64)
        ok_bad, _p, err_bad = updater.download(bad_digest, dest_dir=os.path.join(work, "bad"))
        check("校验和不符被拒", not ok_bad and "校验和" in err_bad, err_bad)
        leftovers = os.listdir(os.path.join(work, "bad")) if os.path.isdir(os.path.join(work, "bad")) else []
        check("校验失败的文件不保留", not leftovers, leftovers)

        wrong_size = dict(asset, size=os.path.getsize(installer) + 1024, digest="")
        ok_size, _p2, err_size = updater.download(wrong_size, dest_dir=os.path.join(work, "short"))
        check("体积不符被拒", not ok_size and "不完整" in err_size, err_size)

        ok_cancel, _p3, err_cancel = updater.download(
            asset, dest_dir=os.path.join(work, "cancel"), cancel=lambda: True)
        check("取消下载", not ok_cancel and "取消" in err_cancel, err_cancel)

        # 断点续传：先留 100KB 的 .part，再从 206 接着下
        resume_dir = os.path.join(work, "resume")
        os.makedirs(resume_dir, exist_ok=True)
        pre = 100 * 1024
        with open(os.path.join(resume_dir, asset["name"] + ".part"), "wb") as handle:
            handle.write(open(installer, "rb").read(pre))
        check("能读到续传起点", updater.partial_size(asset, resume_dir) == pre,
              updater.partial_size(asset, resume_dir))
        seen = []
        ok_resume, path_resume, err_resume = updater.download(
            asset, dest_dir=resume_dir, progress=lambda d, t: seen.append(d))
        check("续传成功", ok_resume, err_resume)
        check("续传从半截开始", seen and seen[0] >= pre, seen[:1])
        check("续传结果体积正确", ok_resume and os.path.getsize(path_resume) == os.path.getsize(installer),
              os.path.getsize(path_resume) if ok_resume else "-")
        check("续传结果内容正确", ok_resume and updater.sha256_file(path_resume) == digest.split(":")[1])

        # 下载中断后自动续传：首次只给 120KB 就断开，后续请求带 Range 接着下
        retry_dir = os.path.join(work, "auto_retry")
        Handler.cut_once = True
        retry_seen = []
        ok_retry, path_retry, err_retry = updater.download(
            asset, dest_dir=retry_dir, retries=3,
            progress=lambda d, t: retry_seen.append(d))
        check("断流后自动续传成功", ok_retry, err_retry)
        check("自动续传拿到完整文件",
              ok_retry and os.path.getsize(path_retry) == os.path.getsize(installer)
              and updater.sha256_file(path_retry) == digest.split(":")[1])
        check("自动续传从断点继续",
              retry_seen and retry_seen[-1] == os.path.getsize(installer) and len(retry_seen) > 2,
              retry_seen[-1:])

        # 国内 OSS 镜像优先；非 GitHub 地址不套镜像；镜像能下时直接从镜像完成
        gh_asset = dict(
            asset,
            url="https://github.com/KBrown102/wildcode-toolbox/releases/download/v3.16.0.1/" + asset["name"])
        urls = updater.download_urls(gh_asset)
        check("GitHub 资产先走 OSS 镜像",
              len(urls) == 2 and "aliyuncs.com" in urls[0] and urls[1] == gh_asset["url"], urls)
        check("非 GitHub 地址不套镜像", updater.download_urls(asset) == [asset["url"]])
        old_mirror = updater.DOWNLOAD_MIRROR
        updater.DOWNLOAD_MIRROR = base + "/download/%s"
        try:
            mirror_dir = os.path.join(work, "mirror")
            ok_mirror, path_mirror, err_mirror = updater.download(gh_asset, dest_dir=mirror_dir)
            check("镜像可用时直接走镜像下载",
                  ok_mirror and updater.sha256_file(path_mirror) == digest.split(":")[1], err_mirror)
        finally:
            updater.DOWNLOAD_MIRROR = old_mirror

        # 5. 自动检查节奏
        updater.save_state(auto=False, last_check=0, skipped="")
        allowed, reason = updater.should_auto_check()
        check("关掉自动检查就不查", not allowed and "关闭" in reason, reason)
        updater.DEFAULT_REPO = ""
        updater.save_state(auto=True, repo="", last_check=0)
        allowed2, reason2 = updater.should_auto_check()
        check("没有更新源就不查", not allowed2 and "更新源" in reason2, reason2)
        updater.DEFAULT_REPO = appinfo.DEFAULT_UPDATE_REPO
        updater.save_state(auto=True, repo="", last_check=0)
        allowed2b, reason2b = updater.should_auto_check()
        check("只留内置源也能自动检查", allowed2b, reason2b)
        updater.save_state(repo="demo/WinToolbox", interval_hours=24, last_check=int(time.time()))
        allowed3, reason3 = updater.should_auto_check()
        check("刚查过不重复查", not allowed3 and "不到" in reason3, reason3)
        updater.save_state(last_check=int(time.time()) - 26 * 3600)
        allowed4, _r4 = updater.should_auto_check()
        check("过了间隔就会查", allowed4)

        # 6. 跳过版本
        updater.save_state(skipped="")
        check("发现新版本会提醒", updater.needs_attention(info))
        updater.skip_version(info["version"])
        check("跳过之后不打扰", not updater.needs_attention(info))
        updater.save_state(skipped="")

        # 7. 安装参数与安装版识别
        check("非冻结不认作安装版", not updater.installed_by_setup())
        started, message = updater.install(os.path.join(work, "不存在的安装包.exe"))
        check("安装包不存在时报错", not started and "不存在" in message, message)
        # 拿系统自带的小 exe 当替身：参数带 /SILENT 它不认，但 Popen 能起来就说明拼装没写错
        stand_in = os.path.join(work, "stand-in.exe")
        shutil.copyfile(os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "System32", "whoami.exe"),
                        stand_in)
        started2, message2 = updater.install(stand_in, silent=True)
        check("拼装参数能起进程", started2, message2)
        time.sleep(0.6)

        # 8. 下载目录默认位置
        from modules import settings as app_settings
        check("默认下载目录在缓存目录下",
              os.path.abspath(updater.download_dir()).startswith(
                  os.path.abspath(app_settings.cache_dir())),
              updater.download_dir())

        # 9. 配置保存/读取
        updater.save_state(repo="demo/WinToolbox", interval_hours=12)
        reloaded = updater.state()
        check("配置落盘可回读", reloaded.get("repo") == "demo/WinToolbox"
              and int(reloaded.get("interval_hours")) == 12, reloaded)
    finally:
        updater.API_URL = old_api
        updater.RETRY_BACKOFF = old_backoff
        Handler.cut_once = False
        server.shutdown()
        shutil.rmtree(work, ignore_errors=True)
        # 恢复用户原来的配置
        if config_backup:
            with open(settings.CONFIG_PATH, "wb") as handle:
                handle.write(config_backup)
        else:
            try:
                os.remove(settings.CONFIG_PATH)
            except OSError:
                pass

    print("")
    if FAILED:
        print("FAILED %d 项：%s" % (len(FAILED), ", ".join(FAILED)))
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
