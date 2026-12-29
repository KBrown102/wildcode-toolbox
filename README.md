# WildCode 工具箱 (WildCodeToolbox)

一个 **Python 3 内核 + WebView2 界面** 的 Windows 桌面工具箱：内存清理、磁盘垃圾清理、进程管理、应用卸载、开机启动项管理、右键文件粉碎，外加八个组件插件（后台低空间预警、项目便签、GitHub / Steam 加速、文件站、文件夹、文件搜索、文件粉碎）。

- 官网与下载：<https://toolbox.wildcode.cn>
- 当前版本：**v3.17.0.0**（Windows 10 / 11 x64 为主；安装版、便携版、目录版）
- 许可：源码公开可见，商用与二次分发需 WildCode 书面许可，见 [LICENSE](LICENSE)
- 完整版本演进、实现细节与历史踩坑记录见 [docs/CHANGELOG.md](docs/CHANGELOG.md)

## 快速开始

### 安装版（推荐）

下载 [最新 Release](https://github.com/KBrown102/wildcode-toolbox/releases/latest) 或官网里的安装包（官网与自动更新优先走国内 OSS 镜像），按向导安装。默认装在 `Program Files\WildCodeToolbox`，支持开始菜单 / 桌面快捷方式和控制面板卸载；配置与便签数据留在 `%APPDATA%\WildCodeToolbox`，覆盖安装不丢。安装版内置自动更新，启动后会按间隔静默检查 GitHub Releases。

### 源码运行

要求 Python 3.8+（推荐 3.10–3.12）、WebView2 Runtime（Win10 1803 之后通常随 Edge 自带）。首次运行会自动安装 `requirements.txt` 里的依赖：

```bat
run.bat            :: 一键启动（自动检查 Python、补依赖）
python main.py     :: 手动启动
```

需要管理员的功能（清空待机列表、系统 Temp / 更新缓存、HKLM 启动项等）可以在界面右上角点「以管理员身份重启」。

### 只开一个组件

```bat
python main.py --app shelf            :: 项目便签
python main.py --app space_watch      :: 后台低空间预警
python main.py --app github_accel     :: GitHub 加速
python main.py --app steam_accel      :: Steam 商城加速
WildCodeToolbox.exe --app folder      :: 文件夹（WebView2 独立窗）
WildCodeToolbox.exe --app file_search :: 文件搜索（WebView2 独立窗）
WildCodeToolbox.exe --shred <路径>    :: 文件粉碎小窗
```

## 功能一览

| 页面 | 能做什么 |
| --- | --- |
| 内存清理 | 查看物理内存 / 已缓存待机 / 空闲内存 / Top 进程；一键清空工作集、清空待机列表（深度，需管理员）、释放系统文件缓存 |
| 垃圾清理 | 扫描 11 类系统与软件临时目录和回收站；回收站默认不勾选，清空前单独确认 |
| 进程管理 | 枚举进程、过滤、查看详情、结束 / 挂起 / 恢复；系统关键进程保护，行对象池增量刷新 |
| 应用卸载 | 读取三处 Uninstall 注册表分支，调起官方卸载程序，支持静默卸载与打开安装目录 |
| 启动项 | 枚举 Run / RunOnce 与启动文件夹，可逆禁用（原项备份）、启用、删除、新增 |
| 组件中心 | 八个组件卡片与配置页；常驻组件带开关，默认关闭（文件粉碎默认开启），修改即时保存；可进独立小窗 |
| 设置 | 五套主题包（岩灰 / 暮海 / 松风 / 砂野 / 墨笺）与自定义主色，图片 / 动图 / 视频 / HTML 背景；更新检查、开机自启、关窗行为、托盘显示 |

系统托盘右键菜单按 WildCode 统一顺序提供：显示主窗口、CPU / 内存占用显示、内存清理、小组件、开机自启、关闭窗口时收进托盘、检查更新、退出。关闭主窗口默认收进托盘，可在「设置 › 常规」改成直接退出或每次询问。

## 组件一览

| 组件（id） | 能力 | 独立入口 |
| --- | --- | --- |
| 后台低空间预警（`space_watch`） | 轮询各盘剩余空间，低于阈值托盘提醒（6 小时冷却） | `--app space_watch` |
| 项目便签（`shelf`） | 每个扫描目录一张卡片式便签窗，支持 AI 介绍与完成度、JSON 导出、变化提醒、折叠 / 置顶 / 磁吸 | `--app shelf` |
| GitHub 加速（`github_accel`） | DoH 解析真实 IP 后写入 hosts；直连 IP / 分片转发 / 证书模式三选一，带线路自愈与 FastGithub 接管 | `--app github_accel` |
| Steam 商城加速（`steam_accel`） | 同原理加速 Steam 商城 / 社区 / CDN | `--app steam_accel` |
| 文件粉碎（`shredder`） | 资源管理器右键「用 WildCode 粉碎」：占用检查、解除占用、1–7 轮随机覆写后删除；支持拖拽批量 | `--shred <路径>` |
| 文件站（`file_station`） | 本地服务（默认 8898）：整机只读浏览 + 手机分片上传 + 共享文件夹 + Cloudflare Tunnel 外网入口；手机端壳内查看图片 / 视频 / 音频 / PDF / TXT / EPUB | 在主界面启停服务 |
| 文件夹（`folder`） | 本机目录三栏浏览、多标签、原地预览；只读 + 新建文件夹，不开端口 | `--app folder` |
| 文件搜索（`file_search`） | 类 Everything 的本机文件名 / 路径搜索，多词 AND、通配符、扩展名 / 路径 / 范围筛选、实时监听 | `--app file_search` |

组件的详细配置见 [`plugins/file_station/CONFIG.md`](plugins/file_station/CONFIG.md)、[`plugins/folder/README.md`](plugins/folder/README.md)、[`plugins/file_search/README.md`](plugins/file_search/README.md)。

## 权限与安全

- 普通权限即可使用大部分功能；清空待机列表、清理系统目录、管理 HKLM 启动项、结束其他用户进程需要管理员权限。
- 危险操作都有保护：系统关键进程禁止结束；垃圾清理只删文件不动目录结构；文件粉碎前二次确认并明示不可逆；启动项禁用会先备份原项。
- 「检查更新」之外的联网功能（GitHub / Steam 加速、文件站与隧道、便签 AI 汇总）都需要用户显式开启；便签 AI 未配置 Key 时自动回退本地启发式。
- 文件站默认关闭，开启后访问码局域网与外网共用；Cloudflare Tunnel 配置和凭据只存本机 `%APPDATA%\WildCodeToolbox\data\tunnels\file_station\cloudflared`，不进仓库和安装包。
- 文件站的数据、插件缓存、配置都放在 `%APPDATA%\WildCodeToolbox`，卸载程序不清用户数据；旧版 `%APPDATA%\WinToolbox` 会在首次启动时自动迁移。

完整的安全边界见 [docs/CHANGELOG.md](docs/CHANGELOG.md) 第 5 节。

## 项目结构（简版）

```
main.py                 入口：单实例、WebView2 外壳、--app 单组件、--shred 粉碎小窗
modules/                业务逻辑：内存 / 磁盘 / 进程 / 卸载 / 粉碎 / 启动项 / 网络加速 / 更新 / 插件宿主
plugins/                组件插件：每个组件一个目录（manifest.json + component.py + ui.py 或 Web 界面）
webui/                  WebView2 界面：index.html + assets/app.css / app.js / pages/ 各功能页
gui/                    残留 Tk 界面：单组件配置窗、文件粉碎小窗、项目便签窗、主题与公共控件
assets/                 应用图标、导航图标、五套主题背景、安装包脚本
tools/                  打包（build_exe.py / build_installer.py / bump_version.py）、资源生成与冒烟脚本
site/                   官网页源码（push 到 main 后由 GitHub Actions 发布到 GitHub Pages）
docs/CHANGELOG.md       版本历史、设计取舍与踩坑记录
```

完整的文件职责与模块清单见 [docs/CHANGELOG.md](docs/CHANGELOG.md) 第 6 节。

## 构建与发版

打包前先退出所有 `WildCodeToolbox` 进程，并安装 PyInstaller 与 Inno Setup 6：

```powershell
Get-Process WildCodeToolbox -ErrorAction SilentlyContinue | Stop-Process -Force
py -3.12 -m pip install pyinstaller
py -3.12 tools\build_exe.py --mode both       # 便携版 dist\WildCodeToolbox.exe + 目录版 dist\WildCodeToolbox\
py -3.12 tools\build_installer.py             # 安装包 dist\WildCode-Toolbox-Setup-<版本>.exe
```

- 版本号单点在 `modules/appinfo.py`，改版本用 `py -3.12 tools\bump_version.py x.y.z`（同步 `tools/version_info.txt`）。
- 不要绕过 `tools\build_exe.py` 手敲 PyInstaller：插件目录、`webui` 静态资源与 pywebview 的 hidden-import 都必须由打包脚本带入。
- 发版后四处保持同版：Git 标签 / Release 资产（Setup、便携版、`SHA256SUMS-<版本>.txt`）→ 官网页版本与下载链接 → 主页卡片 → README / 发布说明。官网与本仓库通过 `site/index.html` 的版本号和工作流 `check-site-release.yml` 互相校验。
- 国内 OSS 镜像：每次发版把安装包、便携版和 `SHA256SUMS-<版本>.txt` 同名上传到 `wildcode-downloads` 桶的 `toolbox/` 并设公共读；自动更新会先走镜像，镜像没有这个版本时自动回退 GitHub。
- 自检：`py -3.12 selftest.py`；界面与更新等冒烟脚本在 `tools\verify\`。

## 免责声明

本工具会直接操作系统内存、临时文件、进程与注册表，请确认操作对象后再执行。「文件粉碎」不可恢复，因误操作造成的数据丢失需自行承担。
