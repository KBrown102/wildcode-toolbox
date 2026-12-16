# -*- coding: utf-8 -*-
"""文件粉碎组件自检：右键菜单注册 / 移除、命令行解析、插件契约、真实粉碎。

会真写一次 HKCU 的两条 verb，跑完删掉，不留给系统。
用法：python tools\\verify\\smoke_文件粉碎.py
"""

import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

import main as entry                      # noqa: E402
from modules import file_shredder, plugins_host, shell_menu  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print("[%s] %s %s" % ("PASS" if ok else "FAIL", name, detail))
    if not ok:
        failures.append(name)


# ---------------------------------------------------------------- 命令行
check("能解析 --shred 路径",
      entry._parse_shred_arg(["main.py", "--shred", r"C:\a\b.txt"]) == [r"C:\a\b.txt"],
      str(entry._parse_shred_arg(["main.py", "--shred", r"C:\a\b.txt"])))
check("能解析多个路径",
      entry._parse_shred_arg(["main.py", "--shred", "a", "b"]) == ["a", "b"])
check("没写 --shred 返回 None", entry._parse_shred_arg(["main.py"]) is None)
check("--shred= 写法也认", entry._parse_shred_arg(["main.py", "--shred=x.txt"]) == ["x.txt"])

# ---------------------------------------------------------------- 右键菜单
started = shell_menu.is_installed()
cmd = shell_menu.command_line()
check("命令里带 --shred 和 %1", "--shred" in cmd and "%1" in cmd, cmd)
ok, msg = shell_menu.install()
check("注册右键菜单", ok and shell_menu.is_installed(), msg)
reg_cmd = shell_menu.current_command()
check("注册表里的命令与实际一致", reg_cmd == cmd, reg_cmd)
check("菜单文案", shell_menu.VERB_LABEL == "用 WildCode 粉碎", shell_menu.VERB_LABEL)
ok, msg = shell_menu.install()
check("重复注册不报错", ok, msg)
ok, msg = shell_menu.uninstall()
check("移除右键菜单", ok and not shell_menu.is_installed(), msg)
check("移除后注册表读不到命令", not shell_menu.current_command(), shell_menu.current_command())

# ---------------------------------------------------------------- 插件契约
plugin = plugins_host.get("shredder")
check("组件中心里有 shredder", plugin is not None)
check("shredder 有后台对象", plugin.has_manager if plugin else False)
check("shredder 默认开着", bool(plugin.defaults.get("enabled")) if plugin else False,
      str(plugin.defaults) if plugin else "")
manager = plugin.factory()(None, {}) if plugin else None

if manager is not None:
    check("默认配置装上右键菜单", manager.apply({}) and shell_menu.is_installed(),
          manager.message)
    check("关掉开关就移除", manager.apply({"enabled": False}) is False
          and not shell_menu.is_installed(), manager.message)
    check("再打开又装回来", manager.apply({"enabled": True}) is True
          and shell_menu.is_installed(), manager.message)
    # 换版本 / 便携版与安装版互相顶掉之后，注册命令会指向旧路径，apply 要能改成新路径
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, shell_menu.FILE_KEY + r"\command", 0,
                        winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, None, 0, winreg.REG_SZ, r'"C:\old\WinToolbox.exe" --shred "%1"')
    stale = shell_menu.current_command()
    manager.apply({"enabled": True})
    check("旧路径会被改写成当前程序", len(sys.argv) > 0 and shell_menu.current_command() == shell_menu.command_line(),
          shell_menu.current_command())
    check("读到的是旧路径（前置确认）", stale != shell_menu.command_line(), stale)
    manager.stop()
    check("退出程序不删右键菜单", shell_menu.is_installed())

# ---------------------------------------------------------------- 真粉碎
work = tempfile.mkdtemp(prefix="wt_shred_")
target = os.path.join(work, "要碎的文件.txt")
with open(target, "w", encoding="utf-8") as handle:
    handle.write("粉碎测试\n" * 200)
progress = []
result = file_shredder.shred_paths([target], passes=1, progress_cb=lambda p: progress.append(p))
check("粉碎返回成功", result.get("success") == 1 and result.get("failed") == 0, str(result)[:100])
check("文件已不存在", not os.path.exists(target))
check("有进度回调", len(progress) > 0, str(len(progress)))
check("记录释放体积", (result.get("freed") or 0) > 0, str(result.get("freed")))

os.rmdir(work) if os.path.isdir(work) else None

# 收尾：按最开始的状态还原，别把用户系统的右键菜单改掉
if started:
    shell_menu.install()
else:
    shell_menu.uninstall()
check("收尾还原到开始时的状态", shell_menu.is_installed() == started,
      "now=%s start=%s" % (shell_menu.is_installed(), started))

print("=" * 60)
print("结果：%d 项未通过" % len(failures))
sys.exit(0 if not failures else 1)
