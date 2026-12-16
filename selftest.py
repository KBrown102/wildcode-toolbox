# -*- coding: utf-8 -*-
"""WildCodeToolbox 自检脚本：不打开 GUI，直接验证六个功能模块的核心能力。

用法:
    python selftest.py
"""

import os
import sys
import tempfile

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from modules import (  # noqa: E402
    app_uninstaller,
    common,
    disk_cleaner,
    file_shredder,
    memory_cleaner,
    process_manager,
    startup_manager,
)

PASS = "PASS"
FAIL = "FAIL"
results = []


def check(name, func):
    try:
        detail = func()
    except Exception as exc:  # noqa: BLE001
        results.append((FAIL, name, str(exc)))
        print("[FAIL] %s -> %s" % (name, exc))
    else:
        results.append((PASS, name, detail or ""))
        print("[PASS] %s -> %s" % (name, detail or ""))


def test_common():
    assert common.format_bytes(1536) == "1.5 KB", common.format_bytes(1536)
    assert common.format_bytes(0) == "0 B"
    return "format_bytes 正常"


def test_memory():
    info = memory_cleaner.get_memory_info()
    assert info["total"] > 0
    tops = memory_cleaner.get_top_processes(5)
    assert len(tops) > 0
    return "内存 %s，使用率 %.1f%%，Top 进程 %d 个" % (
        common.format_bytes(info["total"]), info["percent"], len(tops)
    )


def test_disk_scan():
    targets = disk_cleaner.get_targets()
    assert len(targets) >= 3, "可清理目标过少"
    stats = disk_cleaner.scan_target(targets[0]["path"])
    return "%d 个可清理目标；首个目标 %d 个文件 / %s" % (
        len(targets), stats["files"], common.format_bytes(stats["size"])
    )


def test_process():
    rows = process_manager.list_processes(with_cpu=True)
    assert len(rows) > 3
    detail = process_manager.get_process_detail(os.getpid())
    return "%d 个进程；当前进程内存 %s" % (len(rows), common.format_bytes(detail["memory"]))


def test_uninstall_list():
    apps = app_uninstaller.list_installed_apps()
    assert len(apps) > 0, "未读取到任何已安装程序"
    command = app_uninstaller.build_uninstall_command(apps[0])
    assert command
    return "读取到 %d 个已安装程序；示例：%s" % (len(apps), apps[0]["name"])


def test_startup():
    items = startup_manager.list_items()
    for item in items:
        assert item["id"] and item["name"]
    return "读取到 %d 个启动项" % len(items)


def test_shredder():
    handle, path = tempfile.mkstemp(prefix="wildcodetoolbox_selftest_", suffix=".bin")
    os.close(handle)
    with open(path, "wb") as fp:
        fp.write(os.urandom(256 * 1024))
    size = os.path.getsize(path)
    result = file_shredder.shred_file(path, passes=2)
    assert result["ok"] and not os.path.exists(path)
    return "粉碎临时文件 %s 成功" % common.format_bytes(size)


def test_unlock_api():
    handle, path = tempfile.mkstemp(prefix="wildcodetoolbox_lock_", suffix=".bin")
    os.close(handle)
    try:
        lockers = file_shredder.get_file_lockers([path])
        access = file_shredder.check_file_access(path)
        assert access["readable"] and access["writable"]
        return "占用查询正常（占用者 %d 个）；读写检查正常" % len(lockers)
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def test_ca_mode():
    """证书模式基建：CA 可生成、能按域名签出含该域名 SAN 的站点证书。"""
    from modules import net_accel

    path, error = net_accel.ensure_ca()
    assert not error, error
    assert os.path.exists(path)
    made, _trusted, thumb = net_accel.ca_state()
    assert made and thumb
    ctx = net_accel.leaf_context("github.com")
    leaf = os.path.join(net_accel.LEAF_DIR, "github.com.pem")
    assert os.path.exists(leaf), "站点证书文件未生成"
    from cryptography import x509

    with open(leaf, "r", encoding="utf-8") as fp:
        pem = fp.read()
    first = pem.split("-----END CERTIFICATE-----")[0] + "-----END CERTIFICATE-----\n"
    cert = x509.load_pem_x509_certificate(first.encode("ascii"))
    names = [item.value for item in cert.extensions.get_extension_for_class(
        x509.SubjectAlternativeName).value]
    assert "github.com" in names, "SAN 不含 github.com：%s" % names
    return "CA 指纹 %s，github.com 站点证书 SAN=%s（SSLContext=%s）" % (
        thumb[:12], "/".join(names), type(ctx).__name__
    )


def test_fastgithub_detect():
    from modules import net_accel

    pids = net_accel.fastgithub_pids()
    owner = net_accel.port_owner(443)
    return "FastGithub 进程 %d 个；443 占用者 %s" % (
        len(pids), ("%s(PID %s)" % (owner[1], owner[0])) if owner[1] else "无"
    )


def main():
    print("=" * 60)
    print("WildCodeToolbox 自检开始（管理员权限：%s）" % ("是" if common.is_admin() else "否"))
    print("=" * 60)
    check("common 工具函数", test_common)
    check("内存清理模块", test_memory)
    check("磁盘垃圾扫描模块", test_disk_scan)
    check("进程管理模块", test_process)
    check("应用卸载模块", test_uninstall_list)
    check("启动项管理模块", test_startup)
    check("文件安全粉碎模块", test_shredder)
    check("文件占用查询/解锁接口", test_unlock_api)
    check("证书模式基建（CA + 站点证书）", test_ca_mode)
    check("FastGithub 占用检测", test_fastgithub_detect)

    print("=" * 60)
    passed = sum(1 for status, _n, _d in results if status == PASS)
    print("自检结果：%d / %d 项通过" % (passed, len(results)))
    for status, name, detail in results:
        if status == FAIL:
            print("  未通过：%s -> %s" % (name, detail))
    print("=" * 60)
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
