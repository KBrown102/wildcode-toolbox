# WildCode 工具箱 · 版本历史与开发札记

> 本文件保留原 README 全文（版本演进、实现细节、踩坑记录与各版本发版记录）。当前使用、构建与发版说明见根目录 [README.md](../README.md)。

# WildCode 工具箱 (WildCodeToolbox)

一个 **Python 3 内核 + WebView2 界面** 的 Windows 工具箱，功能对标「腾讯电脑管家」的核心子集：
内存清理、磁盘垃圾清理、进程管理、应用卸载、文件解锁与安全粉碎、开机启动项管理；
并内置 **八个组件**：后台低空间预警、项目便签（笺签 · 项目架）、GitHub 加速、Steam 商城加速、
文件站（手机与电脑互传）、文件夹（本机目录浏览与预览）、文件搜索（类 Everything 的本机文件名搜索）、
文件粉碎（走资源管理器右键，不占导航位）。
每个组件的能力、入口和独立窗口写法见 3.1「组件一览」。

## 官网

产品主页：<https://toolbox.wildcode.cn>

页面源码在 [`site/`](site/)，图片素材托管在阿里云 OSS（`wildcode-img/toolbox/`）。修改 `site/` 下的文件并推送到 `main` 后，GitHub Actions 会自动发布到 GitHub Pages。

> **改名说明（v3.5.0.0）**：本版由「WildCode 系统优化工具」更名为「WildCode 工具箱」（英文 WildCode Toolbox）。功能早已超出系统优化范围，图标也是工具箱造型，名称与图形对齐；仓库同步更名为 `KBrown102/wildcode-toolbox`。下文早期段落里的 `WinToolbox.exe`、`%APPDATA%\WinToolbox`、旧产品名属于历史记录，保留未改；当前版本可执行文件名为 `WildCodeToolbox.exe`，数据目录 `%APPDATA%\WildCodeToolbox`。

> **当前版本 v3.17.0.0**：设置页新增「WildCode 桌面系列」面板，可直接打开壁纸、桌面整理、获客雷达官网、WildCode 主页和 GitHub 仓库；安装包产物改名 `WildCode-Toolbox-Setup-<版本>.exe`；自动更新镜像改用阿里云下载专用 OSS 桶（`wildcode-downloads/toolbox/<文件名>`）。
> - v3.16.0.1：修自动更新下载中途超时失败。下载优先走阿里云 OSS 国内镜像（`downloads/toolbox/<文件名>`），镜像没有这个版本或连不上时自动回退 GitHub 原地址；单次读超时从 30 秒放宽到 60 秒，断流或超时会保留 `.part` 并从断点带 `Range` 自动续传，GitHub 最多尝试 5 段，镜像最多 2 次；下完仍核对总体积与 `sha256`，校验不符才删半截文件。检查更新的读取超时放宽到 15 秒并自动重试 3 次，连续超时直接提示「连接 GitHub 超时」，不再归类成「解析发布信息失败」。去掉下载失败文案里重复的「下载失败：」前缀；官网下载按钮改指向 OSS 镜像。
> - v3.16.0.0：系统托盘右键菜单按 WildCode 统一顺序补齐「开机自启 / 关闭窗口时收进托盘 / 检查更新」；托盘切换设置会同步刷新已打开的设置页，检查到新版会打开设置页更新区；WebView2 标题栏关闭按钮 hover 统一为 `#c42b1c`，窗口按钮图标线条向悬浮式规格靠拢；便携版产物改名为 `WildCode-Toolbox-3.16.0.0-portable.exe`。
> - v3.15.0.0：文件站手机端把顶部「上传」改成带文字的明确按钮，并移除手机端的「打包下载当前文件夹」图标，避免误触把整夹文件打包发回手机（手机端不再提供整夹 zip 下载，桌面端保留）；上传弹层明确选中「当前文件夹：星怡」并显示完整保存路径；上传分片 90 秒超时重试，成功后自动关闭弹层、刷新当前目录并提示保存位置。v3.14 及之前的文件搜索缓存、图标与查看壳更新一并包含。
> - v2.0：深色**玻璃拟态（毛玻璃 + 圆角卡片）**界面、导航与程序图标全面接入真实 .ico 图标、
>   列表项支持**右键菜单**、进程/应用列表显示**真实程序图标**、**PyInstaller 单文件 exe**；
> - v2.1：新增**右下角系统托盘**（CPU/内存占用显示、内存清理、开机自启、退出）、**无边框窗口**
>   （自绘标题栏按钮）、**单实例运行**（重复启动唤起已有窗口）、**组件中心页**（后台低空间预警 +
>   项目便签配置）、**项目便签（笺签 · 项目架）**——复刻 desk-shelf 的卡片式项目文件管理器，
>   支持多目录便签窗口、AI 介绍与完成度、JSON 导出、变化提醒、贴角/磁吸/折叠/置顶；
> - v2.4 / v2.5：**组件插件化**（`plugins/` 一套 manifest + 后台契约 + 界面契约，新增工具像装 app
>   一样丢目录进来，详情页交给插件自己的 `ui.py`），并支持 `WinToolbox.exe --app <id>` 只开一个组件；
> - v2.6：**进程管理页去掉切页卡顿**——不再逐进程取挂起状态、列表分两段上屏（先出列表再补 CPU）、
>   行对象池 + 增量刷新 + 图标按 exe 复用（实测切页 1.7 秒 → 0.2 秒，主线程停顿 511 ms → 54 ms，见 8.3）；
> - v2.7：**应用卸载页套用同一套做法**（`gui/row_pool.py` 抽成两页共用的行对象池）——切页不再重读
>   注册表、行 iid 改用注册表键（刷新后选中不丢）、图标改成第二段补、搜索合并 120 ms（见 8.4）；
> - v2.8：**内存页把口径摊开**——新增「已缓存待机 / 空闲内存」两栏；一键清理改成分别报「工作集摘除」和
>   「可用内存变化」；新增**清空待机列表（深度）**按钮，就是电脑管家「内存临时垃圾」对应的动作（见 8.5）；
> - v2.8.1：**修冻结版组件详情页加载失败**——插件此前从 `%TEMP%\_MEIxxxx` 里读，临时目录被清理
>   （管家清垃圾、父进程被强杀）之后就找不到 `ui.py`；现在插件同步到 `%APPDATA%\WinToolbox\plugins`
>   再加载；同时把 `modules\`、`gui\` 下所有模块都作为 hidden-import 打进包（插件里的 import
>   静态分析扫不到，`modules.space_monitor` 之前就漏了，冻结版详情页会 ImportError）。见 8.6。
> - v2.9：**版本号 + 自动更新 + 正式安装包**——版本号单点放在 `modules\appinfo.py`（标题、exe 资源、
>   安装包名都从这里取）；标题栏新增「检查更新」，启动后按间隔静默查 GitHub Releases，发现新版本
>   把按钮点亮成「有新版本 x.y.z」，点进去能看发布说明、下载、校准 sha256、静默安装；
>   打包拆成**便携单文件 / 目录版 / 安装包**三种（安装包走 Inno Setup，带开始菜单、桌面图标开关、
>   控制面板卸载项，用户配置留在 `%APPDATA%\WinToolbox` 不删）。见 8.7、8.8、10。
> - v2.9.2：**文件粉碎从导航页降级成右键组件**——主界面导航由七项砍到六项，资源管理器右键直接出
>   粉碎窗口（`--shred "%1"`），托盘和组件中心也能开；组件中心多一个开关，关掉即删注册表 verb，
>   卸载安装包也会清干净。见 8.9。
> - v3.1：**界面换壳**——Tk 主窗与七个标签页全部退役，改由 pywebview + WebView2 承载 HTML 界面，
>   六个功能页一页一个静态页面，数据走本机 HTTP RPC；背景图真能透到卡片底下（Tk 做不到的那条边界）。
>   同时补了单实例唤起、运行期可写目录、托盘与 `--app` 兼容。见 8.12。
> - v3.2：动图背景统一转 GIF、组件配置页搬进新壳、三产物加 WildCode 自签证书。见 8.13。
> - v3.3：背景支持 HTML 页面与四档展示方式（铺满 / 完整 / 平铺 / 居中）；垃圾清理扫描进后台，带进度、分组与状态色。见 8.14。
> - v3.4：视频背景（mp4 / webm，不转码）带静音、音量、暂停；垃圾清理有过程页与结果页。见 8.15。
> - v3.4.1：文件名补齐——便携版 exe、安装包、安装目录改叫 WildCodeToolbox。见 8.16。
> - v3.5：产品名统一「WildCode 工具箱」，内部代号统一 WildCodeToolbox，仓库改名 `wildcode-toolbox`，安装包换新 GUID。见首部改名说明。
> - v3.6：主题包（四套配色各配一张背景插画，选主题整套套用）、便签归位修复、Tk 独立配置窗对齐主程序样式。见 8.17。
> - v3.7：文件站组件——把「局域网同步」「文件站」合成一个组件：整机浏览 + 手机分片上传 + 共享文件夹 + Cloudflare Tunnel 外网入口。见 8.18。
> - v3.8：文件夹组件（多标签翻目录 + 原地预览，只读 + 新建文件夹，`--app folder` 可独立开窗）；修 Win11 影子窗导致最小化 / 最大化 / 关闭失灵；单例唤起带回执。见 8.19。
> - v3.9：第 8 个组件**文件搜索**（类 Everything 的本机索引 + 实时监听 + 通配符 / 扩展名 / 路径 / 范围筛选，`--app file_search` 可独立开窗）；托盘右键菜单新增**「小组件」**分组（常驻组件开/关与打开配置，文件夹 / 文件搜索直接开独立窗）；组件中心挪到导航第一位、仍是默认首页；界面按官网预览页改成一维贴边布局（52 px 标题栏 / 196 px 侧栏 / 30 px 状态栏、两列等宽组件卡、标题栏显示完整版本号）；文件搜索默认只索引系统盘并加 300 万条上限，缓存不再运行期高频整写、保存和加载不再复制整份路径缓冲。见 8.20。
- v3.10：主题包换成壁纸同款五套（岩灰 / 暮海 / 松风 / 砂野 / 墨笺），设置页外观改成通栏主题卡，卡片、面板、表头底色改轻并跟随主题；垃圾清理新增「回收站」分组，默认不勾选、清空走系统接口（见 8.21、8.22）。
- v3.11：文件站手机端给所有可预览文件套上固定顶栏的查看壳（返回 / 文件名 / 下载），图片和视频支持左右滑动切换同类文件，TXT 章节滚到底自动接下一章；章节文件夹顶部新增电子书卡片，可「开始阅读」或「转成电子书」下载 EPUB。见 8.23。
- v3.12：图标换成 WildCode 黑金代码框（深墨底板 + 金色花括号 + 白色工具箱 + 暖橙锁扣）；旧 `make_assets.py` 里的应用图标绘制已移除，`tools/make_app_icon.py` 只从 `assets/app_icon_1024.png` 生成 `app.ico` / `app_256.png`。
- v3.12.0.1：标题栏左上角 logo 从旧的内嵌线稿 SVG 换成 `assets/app_icon.png`（28px），不再和 exe 图标脱节。
- v3.13：文件搜索索引缓存不再写死 `%APPDATA%`，改跟全局「缓存目录」走，默认软件目录下的 `cache`；索引设置里能改目录、恢复默认、打开目录，旧索引自动搬迁；安装包卸载时清 `{app}\cache`。
- v3.14：文件站手机端上传弹层改为明确选中「当前文件夹：xxx」并显示完整保存路径；上传分片增加 90 秒超时重试，成功后自动关闭弹层、刷新当前文件夹并提示保存位置；手机端「打包下载当前文件夹」不再直接跳转系统 zip 预览页，改为壳内提示并支持复制下载链接。见 8.25。
- v3.15：文件站手机端顶部「上传」改为带文字按钮，并移除手机端的整夹「打包下载」图标，避免误触把共享文件夹打包发回手机；整夹 zip 只在桌面端保留。见 8.26。

- 除「检查更新」和组件里需要显式开启的联网功能（GitHub / Steam 加速、文件站及其外网隧道、便签 AI 汇总）外，
  其余功能都是本机离线实现，不上传数据；
- 依赖极少（`psutil` + `pillow` + `pystray` + `tkinterdnd2` + `pywebview` + `pythonnet`），开箱即用；
- 所有危险操作（结束进程、删除垃圾、粉碎文件）都有**保护名单 / 二次确认 / 明细日志**。

---

## 1. 环境要求

| 项目 | 要求 |
| --- | --- |
| 操作系统 | Windows 7 SP1 / 8 / 8.1 / 10 / 11（64 位或 32 位） |
| Python | 3.8 及以上（推荐 3.10 ~ 3.12），安装时务必勾选 **Add Python to PATH** |
| 系统组件 | **WebView2 Runtime**（Win10 1803 之后随 Edge 自带；Win10 早期与 Win7/8 需手动装 Evergreen 版，微软已停止 Win7 支持） |
| 图形库 | tkinter —— 只剩插件小窗（`--app <id>`、粉碎窗口）在用它，Python 官方安装包自带 |
| 第三方依赖 | `psutil`（核心）、`pillow`（图标/托盘绘制）、`pystray`（系统托盘）、`pywebview` + `pythonnet`（WebView2 外壳，会连带装 `bottle`、`proxy_tools`）、`tkinterdnd2`（文件粉碎窗拖拽） |
| 权限 | 普通用户可运行；**部分功能需要管理员权限**（见第 4 节） |

> 主界面起不来、只剩托盘图标时，先确认机器上有 WebView2 Runtime：命令行跑
> `reg query "HKLM\SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"`，
> 没有就去微软官网装 Evergreen Bootstrapper。若 `import tkinter` 报错，说明装 Python 时取消了 `tcl/tk`，
> 重装勾选 `tcl/tk and IDLE`；缺 `tkinterdnd2` 时仅粉碎窗拖拽不可用（主界面不受影响）。
> 建议执行 `pip install -r requirements.txt` 装齐。

## 2. 安装与启动

### 方式零：安装包（正式上线形态）

双击 `dist\WildCodeToolbox-Setup-<版本>.exe`，跟着向导走（简体中文）。装完开始菜单和桌面（可选）都有入口，
控制面板能卸载；默认装到 `Program Files\WildCodeToolbox`，需要管理员。详见 8.8、8.16。

### 方式一：一键启动脚本（推荐）

双击项目根目录下的 `run.bat`。脚本自动检查 Python 3.12（回退系统 python）、自动安装缺失依赖，然后启动程序。

### 方式二：命令行手动启动

```bat
cd /d <本目录>
python -m pip install -r requirements.txt
python main.py
```

### 方式三：以管理员身份运行（推荐用于垃圾清理/启动项管理）

右键 `run.bat`（或 `python.exe`）→「以管理员身份运行」；
也可先以普通权限启动，再点击界面右上角的「**以管理员身份重启**」按钮自动提权。

### 方式四：只开一个组件（独立窗口）

双击项目根目录的四个启动脚本之一，或者直接命令行：

```bat
启动_项目便签.bat           :: 只开项目便签
启动_后台低空间预警.bat     :: 只开后台上报预警
启动_GitHub加速.bat        :: 只开 GitHub 加速（自动申请管理员）
启动_Steam商城加速.bat      :: 只开 Steam 加速（自动申请管理员）

python main.py --app shelf            :: 等价命令行写法
WildCodeToolbox.exe --app folder      :: 文件夹：走 WebView2 独立窗，标题「文件夹 · WildCode 工具箱」
WildCodeToolbox.exe --app file_search :: 文件搜索：走 WebView2 独立窗，标题「文件搜索 · WildCode 工具箱」
WildCodeToolbox.exe --app steam_accel :: 打包后的 exe 同样支持
```

组件 id 就是 `plugins/` 下的目录名；不带 `--app` 时仍是完整工具箱。
支持独立窗口的有 `space_watch`、`shelf`、`github_accel`、`steam_accel`、`shredder`（Tk 小窗）
和 `folder`、`file_search`（WebView2 独立窗，见 8.19、8.20）。`file_station` 没有声明 standalone，服务跑在主工具箱外壳进程里，
在组件中心启停。独立窗口有自己的单实例锁（`WildCodeToolbox.App.<id>`），可以和完整工具箱同时运行，
配置都读写同一份 `%APPDATA%\WildCodeToolbox\config.json`。

## 3. 功能一览

| 标签页 | 主要能力 | 关键实现 |
| --- | --- | --- |
| **内存清理** | 查看物理内存/使用率/已缓存待机/空闲内存/Top 内存进程；一键清空进程工作集（分别报「工作集摘除」与「可用内存变化」）；**清空待机列表（深度）**；释放系统文件缓存 | `psapi.EmptyWorkingSet` / `NtSetSystemInformation(MemoryPurgeStandbyList)` / `pdh.dll` 计数器 / `SetSystemFileCacheSize` |
| **垃圾清理** | 扫描 11 类系统与软件临时目录（用户临时文件、系统 Temp、Windows 更新缓存、日志、错误报告、崩溃转储、缩略图缓存、INetCache、Edge/Chrome 缓存等）和**回收站**；勾选后批量清理，回收站默认不勾选、确认框会单独提示永久删除 | 目录用 `os.walk` 统计 + 逐文件删除并保留目录结构；回收站走 `SHQueryRecycleBinW` / `SHEmptyRecycleBinW` |
| **进程管理** | 枚举全部进程（PID/名称/CPU/内存/状态/用户/路径），支持关键字过滤、查看详情、结束进程（优雅 terminate / 强制 kill）、挂起与恢复；列表用**行对象池 + 增量刷新**，切页不再卡顿（见 8.3） | `psutil` + 系统关键进程保护名单 |
| **应用卸载** | 读取 HKLM/HKLM32/HKCU 三条 Uninstall 注册表分支，列出已安装程序（名称/版本/发行商/大小/安装日期）；一键调起官方卸载程序、可选静默卸载、打开安装目录；列表同样用**行对象池 + 增量刷新**（见 8.4） | `winreg` + `MsiExec /I→/X` 自动改写 |
| **文件粉碎**（组件，不占导航位） | 在资源管理器里**选中文件 / 文件夹右键「用 WildCode 粉碎」**，弹一个小窗口：①**占用检查**：用 Windows 重启管理器（Restart Manager）查出占用文件的进程；②**解除占用**：RmShutdown 关闭占用程序；③**安全粉碎**：1~7 轮随机数据覆写 + 截断 + 随机改名 + 删除；窗口里也能把文件**直接拖进来**批量加列表 | `rstrtmgr.dll` + `secrets` 随机覆写 + `tkinterdnd2` + `shell_menu`（HKCU verb） |
| **启动项** | 枚举注册表 Run/RunOnce（HKCU/HKLM/32 位视图）与用户/公共启动文件夹；**可逆禁用**（原文备份）、启用、永久删除、新增启动项 | `winreg` + 本地备份目录 |
| **组件中心** | **卡片化组件列表**：八个组件（后台低空间预警、项目便签、GitHub 加速、Steam 商城加速、文件粉碎右键菜单、文件站、文件夹、文件搜索）以卡片展示；常驻组件带开关，**默认关闭**（文件粉碎默认开，关掉即删注册表），开启 / 关闭**即时保存生效**（写入 `%APPDATA%\WildCodeToolbox\config.json`）；文件夹、文件搜索卡片没有开关、按钮「打开」直达，其余卡片按钮是「打开配置」进详情页（文件站的服务启停也在详情页）；**详情页**在 WebView2 外壳里，可滚动，文件站、文件夹和文件搜索详情页右上角有「配置说明」入口。**导航顺序**：组件中心在第一位，也是启动后的默认首页（v3.9） | `plugins_host` + `plugins/`（manifest 驱动，见 3.1、8.2） |
| **设置**（v3.0） | **外观**：5 套配色主题（岩灰 / 暮海 / 松风 / 砂野 / 墨笺；取自 WildCode 壁纸的配色与背景，选主题整套套用）、自定义主色、背景支持图片（PNG/JPG/WEBP/GIF 动图）、视频（mp4 / webm，带静音 / 音量 / 暂停）与 HTML 页面、四档展示方式（铺满 / 完整 / 平铺 / 居中；视频与 HTML 按实际能力置灰部分档位）、背景压暗比例；**更新**：原独立检查更新窗口并进来，自动检查开关与间隔、立即检查、发布说明、下载/校验/安装、跳过版本；**常规**：开机自启、关闭窗口行为（收托盘 / 直接退出 / 每次询问）、首次收托盘提示、托盘 CPU/内存显示 | 配色在 `webui\assets\app.css` 里是一组 CSS 变量，五套主题与自定义主色由 `app.js` 写进 `:root`；背景图由 `app.py` 按窗口尺寸裁成 `_bg.jpg`（视频走后端流，HTML 直接读页面），页面铺底、卡片半透明 + `backdrop-filter`；主题包在 `assets\themes\`（见 8.12–8.15、8.17、8.21） |

系统托盘（右键图标）：显示主窗口 / 隐藏到托盘 / **显示 CPU/内存占用**（图标数值 + 底部内存条）/
开机自启开关 / 内存清理 / **小组件**（v3.9，见 8.20）/ 退出程序。关闭主窗口的行为由「设置 › 常规」决定，
默认收进托盘；Alt+F4 与标题栏关闭按钮走同一套规则。

### 3.1 组件一览

八个组件都在组件中心里点开；每个组件是一套 `plugins/<id>/` 目录（manifest + 后台 + 界面），细节见 8.2。

| 组件（id） | 能做什么 | 独立窗口 | 详细说明 |
| --- | --- | --- | --- |
| 后台低空间预警（`space_watch`） | 常驻检查各盘剩余空间，低于阈值时托盘提醒（6 小时冷却），阈值与间隔可配 | `--app space_watch`（`启动_后台低空间预警.bat`） | 8.2 |
| 项目便签（`shelf`） | 每个扫描目录一张便签窗，直接子文件夹成卡片；AI 介绍与完成度、JSON 导出、变化提醒、贴角 / 折叠 / 置顶 | `--app shelf`（`启动_项目便签.bat`） | 第 8 节 |
| GitHub 加速（`github_accel`） | 公共 DoH 解析 GitHub 域名真实 IP，测速后写 hosts；直连 IP / 分片转发 / 证书模式三选一，带线路自愈与 FastGithub 接管 | `--app github_accel`（`启动_GitHub加速.bat`） | 8.1 |
| Steam 商城加速（`steam_accel`） | 同原理加速 Steam 商城 / 社区 / CDN | `--app steam_accel`（`启动_Steam商城加速.bat`） | 8.1 |
| 文件粉碎（`shredder`） | 资源管理器右键「用 WildCode 粉碎」：占用检查、解除占用、1–7 轮随机覆写后删除；粉碎窗支持拖拽批量 | `--app shredder` 或 `--shred <路径>` | 8.9 |
| 文件站（`file_station`） | 一个本地服务（默认端口 8898）同时提供整机文件浏览和手机上传；共享文件夹可设只读 / 可上传；访问码登录；外网入口走 Cloudflare Tunnel；手机端壳内查看图片 / 视频 / 音频 / PDF / TXT，图片和视频可左右滑动切换，章节 TXT 自动续章并支持把章节文件夹转成 EPUB | 无独立窗，在主工具箱组件中心启停服务 | [plugins/file_station/CONFIG.md](plugins/file_station/CONFIG.md)、8.18、8.23 |
| 文件夹（`folder`） | 本机目录浏览：左栏盘符 / 常用位置 / 书签，中间多标签列表 + 筛选排序，右栏原地预览（图片、文本、PDF、音视频、压缩包列表、exe 图标）；只读 + 新建文件夹 + 复制路径 | `--app folder`（WebView2 独立窗，标题带 WildCode 品牌位） | [plugins/folder/README.md](plugins/folder/README.md)、8.19 |
| 文件搜索（`file_search`） | 类 Everything 的本机文件名 / 路径搜索：固定磁盘建索引缓存 + 实时监听增删改名；支持多词 AND、通配符 `*` `?`、`ext:`、`path:`、范围按盘筛、文件 / 文件夹分段、排序、显示隐藏；右键打开 / 在资源管理器中显示 / 复制路径；设置抽屉选盘、排除目录、看索引状态、重建索引 | `--app file_search`（WebView2 独立窗，标题带 WildCode 品牌位） | [plugins/file_search/README.md](plugins/file_search/README.md)、8.20 |

文件站和文件夹的分工：文件站面向手机与电脑之间传文件、远程访问，要开端口；文件夹只管本机，不开端口、不走网络，关掉窗口不留后台。
想只带部分组件发给别人时不用改代码：在 exe 旁边放一个只含所需组件的 `plugins/` 目录，会优先于包内那份（见第 10 节）。

## 4. 权限说明

| 功能 | 普通用户 | 管理员 |
| --- | --- | --- |
| 内存清理（工作集） | 可清理自己与部分其它进程 | 可清理更多进程 |
| 清空待机列表（深度） | 无效（NTSTATUS 报错） | 有效（需管理员令牌） |
| 释放系统文件缓存 | 无效 | 有效（需 `SeIncreaseQuotaPrivilege`） |
| 清理用户临时目录/浏览器缓存 | 可用 | 可用 |
| 清理系统 Temp / Windows 更新缓存 / 系统日志 | 大量文件被跳过 | 可用 |
| 进程管理 | 只能结束自己的进程 | 可结束更多进程（系统关键进程始终禁止） |
| 应用卸载 | 可卸载当前用户程序 | 可卸载全机器程序 |
| 文件解锁/粉碎 | 只能处理自己有权限的文件 | 可处理更多文件 |
| 启动项 HKCU | 可用 | 可用 |
| 启动项 HKLM / 公共启动文件夹 | 失败并给出提示 | 可用 |
| 项目便签扫描 / 低空间预警 | 可用 | 可用 |
| 文件夹（浏览 / 预览 / 新建文件夹） | 跟随当前账户的读写权限 | 可访问更多目录 |
| 文件站（局域网浏览 / 上传） | 可用（首次监听端口需允许 Windows 防火墙「专用网络」） | 可用 |
| 文件站外网入口（Cloudflare Tunnel） | 需本机有 `cloudflared.exe` 并配好隧道 | 同左 |

## 5. 安全设计

1. **系统关键进程保护**：`system`、`smss.exe`、`csrss.exe`、`winlogon.exe`、`services.exe`、
   `lsass.exe`、`svchost.exe`、`dwm.exe` 等以及 PID 0/4 一律禁止结束，界面会直接拒绝并提示。
2. **垃圾清理**：临时目录只删文件、不删目录结构，不碰文档/图片/下载等个人资料，被占用的文件自动跳过并计入「跳过」明细；**回收站**单独列一项，清空前确认框会单独警告「永久删除、无法恢复」，走系统 `SHEmptyRecycleBinW` 而不是直接删 `$Recycle.Bin`。
3. **粉碎不可逆**：界面以红色文字警示，执行前需二次确认，并在执行后输出成功/失败/释放空间明细。
4. **启动项禁用可逆**：注册表项被移入 `HKCU/HKLM\SOFTWARE\WinToolbox\DisabledStartup` 备份键，
   启动文件夹项移入 `%LOCALAPPDATA%\WinToolbox\DisabledStartup\`，随时可一键还原。
5. **界面不卡死**：所有耗时操作（扫描、清理、AI 汇总）都在后台线程执行，通过事件队列回传进度，
   主线程只做界面刷新。
6. **单实例运行**：重复启动不会开第二个窗口，而是唤起已有实例；跨权限（普通 vs 管理员）时提示
   从托盘图标打开。
7. **AI 汇总默认关闭**：只有显式填写 API Key 并启用后才会联网调用，失败自动回退本地启发式。
8. **文件站默认关闭，访问有码**：在详情页手动启动服务后才监听局域网端口；访问码局域网和外网共用，开了「整机浏览」时必填（留空自动生成 6 位数字码）；整机只读，写入只允许落到「默认上传位置」和设为「可上传」的共享文件夹（及其子目录），已有文件不能改、不能删。
9. **外网入口不带凭据**：Cloudflare Tunnel 的配置和凭据只放在本机 `%APPDATA%\WildCodeToolbox\data\tunnels\file_station\cloudflared`；仓库、安装包、便携版里都没有 `cloudflared.exe` 或隧道凭据，`publicUrl` 默认为空。
10. **文件夹只读**：不删除、不移动、不重命名、不覆盖，唯一写操作是「新建文件夹」；预览走 `/folder_raw`，带 token 校验与 Range 支持，`text/html`、`image/svg+xml` 响应加 CSP sandbox，避免在工具箱页面上下文里执行脚本。
11. **更新包要过校验**：自动更新只挑 GitHub Releases 里名字含 setup / installer 的资产，下载完成并校准 sha256 后才静默安装（见 8.7）。

## 6. 项目结构

```
WildCodeToolbox/（源码目录与仓库早期叫 WinToolbox，文件名沿用）
├─ main.py                      # 程序入口（单实例唤起 + 拉起 WebView2 外壳；--app <id> 单组件；--shred 走 Tk 粉碎小窗）
├─ run.bat                      # 一键启动脚本（自动检查/安装依赖）
├─ 启动_WebView2外壳.bat        # 开发用：直接跑 webui\app.py
├─ 启动_项目便签.bat            # 只开一个组件的启动脚本（四个 Tk 组件各一个，见 2. 方式四）
├─ 启动_后台低空间预警.bat
├─ 启动_GitHub加速.bat          # 加速器需要管理员，脚本会自己弹 UAC
├─ 启动_Steam商城加速.bat
├─ build.bat                    # 一键打包脚本（py -3.12 + PyInstaller，内部调 tools\build_exe.py，默认出便携版+目录版）
├─ requirements.txt             # 依赖清单（psutil / pillow / pystray / tkinterdnd2 / pywebview / pythonnet）
├─ selftest.py                  # 命令行自检（10 项功能验证，不弹窗）
├─ WinToolbox.spec              # PyInstaller 配置（可用 spec 替代命令行打包）
├─ README.md                    # 本文件
├─ assets/                      # app.ico、app_256.png、icons/nav_*.png、themes/{rock,sea,pine,sand,paper}/bg.jpg（主题包背景）、installer/
├─ plugins/                     # 组件插件（每个目录一个组件，见 8.2）
│  ├─ space_watch/              # manifest.json + component.py + ui.py（低空间预警）
│  ├─ shelf/                    # 项目便签（同样三件套）
│  ├─ github_accel/             # GitHub 加速（界面共用 gui/accel_ui.py）
│  ├─ steam_accel/              # Steam 加速（同上）
│  ├─ shredder/                 # 文件粉碎（component 管右键菜单注册 / 移除，ui.py 是配置页）
│  ├─ file_station/             # 文件站（fstation/ 服务端 + web/ 手机端页面 + CONFIG.md，见 8.18）
│  ├─ folder/                   # 文件夹（component.py + README.md，界面在 webui/assets/folder-view.js，见 8.19）
│  └─ file_search/              # 文件搜索（component.py 索引与监听 + README.md，界面在 webui/assets/search-view.js，见 8.20）
├─ modules/                     # 业务逻辑层（与界面完全解耦，可单独调用）
│  ├─ common.py                 # 权限判断、字节格式化、打开目录、提权
│  ├─ memory_cleaner.py         # 内存状态 / 内存明细计数器（待机·空闲·已修改页）/ 工作集清理 / 清空待机列表 / 文件缓存释放
│  ├─ disk_cleaner.py           # 清理目标枚举 / 扫描 / 清理
│  ├─ process_manager.py        # 进程枚举 / 详情 / 结束 / 挂起恢复
│  ├─ app_uninstaller.py        # 已安装程序枚举 / 卸载命令拼装 / 调起卸载
│  ├─ file_shredder.py          # 占用查询 / 解除占用 / 多轮覆写粉碎
│  ├─ startup_manager.py        # 启动项枚举 / 禁用 / 启用 / 删除 / 新增
│  ├─ icon_extract.py           # 真实程序图标提取与缓存
│  ├─ paths.py                  # 源码 / 冻结两种运行形态的路径定位
│  ├─ tray.py                   # 系统托盘（图标 + 菜单 + CPU/内存占用绘制）
│  ├─ single_instance.py        # 进程单例锁（命名事件，跨权限识别）+ 唤起监听 watch() / 回执 poke_existing()
│  ├─ main_window.py            # 找本进程主窗口 / 唤起（绕开 Win11 同名影子窗，见 8.19）
│  ├─ shell_menu.py             # 资源管理器右键「用 WildCode 粉碎」的注册 / 移除
│  ├─ tunnel_runner.py          # 文件站外网入口：生成 config.toolbox.yml、拉起 / 停止 cloudflared（见 8.18）
│  ├─ autostart.py              # 开机自启（注册表 Run 项读写）
│  ├─ space_monitor.py          # 后台低空间预警（轮询 + 冷却）
│  ├─ net_accel.py              # GitHub / Steam 加速（直连 IP / 分片转发 / 证书模式 三模式 + hosts 标记块 + 线路自愈 + FastGithub 接管）
│  ├─ project_scanner.py        # 项目扫描（desk-shelf 逻辑移植，多目录支持）
│  ├─ ai_summarize.py           # AI 汇总（OpenAI 兼容接口，失败抛错由调用方回退）
│  ├─ plugins_host.py           # 组件插件宿主：扫描 plugins/、校验 manifest、按契约创建后台对象
│  ├─ appinfo.py                # 版本号单点（__version__ / APP_VERSION / 产品名 / 发布方），别的文件都从这里取
│  ├─ updater.py                # 更新逻辑：查 GitHub Releases、挑安装包、断点写盘 + sha256 校验、静默安装、检查节奏配置
│  └─ settings.py               # 组件配置持久化（JSON，默认值合并 + 插件默认值注册）
├─ webui/                       # 新界面外壳（WebView2，见 8.12）
│  ├─ app.py                    # pywebview 窗口 + 本机 HTTP 服务 + RPC 派发 + 托盘 + 背景（裁图 / 视频流）+ 文件站路由 + solo 单组件模式
│  ├─ index.html                # 单页骨架：标题栏 / 导航 / 内容区 / 状态栏
│  ├─ assets/
│  │  ├─ app.css                # 玻璃质感样式与 CSS 变量（五套主题）
│  │  ├─ app.js                 # 导航、RPC 封装、主题应用、组件中心卡片、标题栏按钮
│  │  ├─ widget-detail.js       # 组件详情页（WebView2：加速器 / 便签 / 粉碎 / 文件站 / 文件夹）
│  │  ├─ folder-view.js         # 文件夹组件三栏界面（见 8.19）
│  │  └─ pages/                 # 六个功能页各一个 js：memory / disk / process / uninstall / startup / settings
│  └─ 说明.md                   # 换壳结构说明
├─ gui/                         # 残留的 Tk 部分（只服务插件小窗）
│  ├─ base.py                   # 后台任务调度 + 通用控件
│  ├─ theme.py                  # 插件界面配色（四套主题 → 分层色）
│  ├─ widgets.py                # 圆角卡片、玻璃面板、图标表格
│  ├─ frameless.py              # 小窗无边框（拖动 / 缩放 / 最大化）
│  ├─ window_controls.py        # 小窗标题栏按钮（最小化 / 最大化 / 关闭）
│  ├─ plugin_page.py            # 插件界面上下文 PageContext
│  ├─ toggle_switch.py          # 滑块开关
│  ├─ tab_widgets.py            # 组件中心卡片（manifest 驱动）
│  ├─ accel_ui.py               # GitHub / Steam 加速共用界面
│  ├─ single_app.py             # `--app <id>` 单组件独立窗口（Tk 配置页组件）
│  ├─ web_single.py             # 声明了 webApp 的组件独立窗（WebView2 外壳 solo 模式，当前是 folder）
│  ├─ check_box.py              # 自绘复选框（Tk 配置窗用，见 8.17）
│  ├─ form_ui.py                # Tk 表单骨架：卡片 / 字段行 / 按钮组（见 8.17）
│  ├─ tab_shredder.py           # 文件粉碎界面本体
│  ├─ shred_window.py           # 文件粉碎小窗（`--shred <路径>` 与托盘共用）
│  └─ shelf.py                  # 项目便签窗口（圆角玻璃卡、滚动、对齐吸附）
├─ tools/
│  ├─ build_exe.py              # 打包入口：--mode portable|onedir|both，自动为 modules\、gui\、webui\ 下所有模块补 --hidden-import，并带 --add-data webui（见 8.6、8.12、10）
│  ├─ build_installer.py        # 把目录版打成安装包：找 ISCC，调 tools\installer\WildCodeToolbox.iss（见 8.8、10）
│  ├─ bump_version.py           # 改版本号：同步 appinfo.py 与 version_info.txt（见 8.7）
│  ├─ make_app_icon.py          # 从 assets/app_icon_1024.png 生成 app.ico / app_256.png
│  ├─ make_assets.py            # 生成侧边栏导航图标（不再管应用图标）
│  ├─ make_theme_backgrounds.py # 生成四套主题包背景插画（见 8.17）
│  ├─ regress_theme_pack.py     # 主题包整套套用回归（见 8.17）
│  ├─ version_info.txt          # exe 版本资源（当前 3.13.0.0，无 BOM）
│  ├─ installer/                # WildCodeToolbox.iss（Inno Setup 脚本）+ ChineseSimplified.isl（官方中文语言包）
│  └─ verify/                   # 冒烟脚本与性能探头（smoke_*、probe_*、e2e_*，见 7. 与 8.3）
├─ dist/WildCodeToolbox.exe          # 便携版（单文件，直接跑）
├─ dist/WildCodeToolbox/             # 目录版（安装包的原料，启动快、不依赖 %TEMP% 解压）
├─ dist/WildCodeToolbox-Setup-*.exe  # 安装包（Inno Setup 产出）
└─ build/                       # PyInstaller 中间产物（可整目录删除）
```

## 7. 自检

```bat
python selftest.py
```

覆盖 10 项：通用工具函数、内存读取、磁盘垃圾扫描、进程枚举、已安装程序读取、启动项读取、
文件粉碎、文件占用查询与读写检查、证书模式基建（CA 与站点证书）、FastGithub 占用检测。
全部 PASS 说明核心功能正常。

界面与插件的冒烟脚本（可选，都在 `tools\verify\`）：

```bat
python tools\verify\smoke_插件骨架.py     :: manifest 扫描、契约字段、卡片生成、各详情页类型
python tools\verify\smoke_插件容错.py     :: manifest 缺失/坏 JSON/缺字段/id 重复
python tools\verify\smoke_组件详情页.py   :: 各插件 Tk 配置页按 manifest 的 ui 构建 + 状态刷新 + 不落盘
python tools\verify\smoke_单组件模式.py   :: `--app <id>` 每个组件都能独立起窗、关窗释放
python tools\verify\smoke_文件粉碎.py   :: `--shred` 解析、右键注册/读回/移除、开关装删、旧路径自动重写、真碎一个文件
python tools\verify\smoke_进程页刷新.py   :: 进程页行对象池：行复用、增量改值、筛选离场/搬回、图标按 exe 复用
python tools\verify\smoke_卸载页刷新.py   :: 卸载页行对象池：稳定 iid、选中不丢、图标第二段补、搜索合并
python tools\verify\smoke_内存页.py       :: 内存页：两段口径显示、计数器失败兜底、清理/待机日志文案
python tools\verify\smoke_内存口径.py     :: 内存口径核对：可用 = 待机 + 空闲、两个 API 数值一致
python tools\verify\smoke_插件缓存.py     :: 插件缓存在用户目录：删掉临时解压目录后仍能取到插件与 ui 模块
python tools\verify\smoke_更新检查.py     :: 更新逻辑 44 项：版本比较、挑安装包、本地假 API 解析、sha256/体积/取消/断点续传、检查节奏、配置落盘
python tools\verify\smoke_设置页.py     :: 设置页 17 项：四套调色板与自定义主色、三块面板成形、主题/关闭行为落盘、背景图缩略、更新结果态与按钮开关
```

主题包回归：`py -3.12 tools\regress_theme_pack.py`（下发主题清单、整套套用配色 + 背景、切换与非法包拒绝，见 8.17）。
文件站和文件夹（v3.7、v3.8）没有单独的冒烟脚本，当时的验证方式是接口探活、三宽度截图和独立窗实测，见 8.18、8.19。

## 8. 组件中心：项目便签使用说明

项目便签（笺签 · 项目架）复刻 desk-shelf 的卡片式项目文件管理器，并在其基础上扩展：

| 能力 | 说明 |
| --- | --- |
| 多目录便签 | 每个扫描根目录一个独立便签窗口，根目录的**直接子文件夹**视为一张项目卡片 |
| 完成度圆环 | 卡片左侧圆环显示启发式完成度（0-100）；启用 AI 后由 AI 估算并覆盖 |
| 卡片信息 | 项目名、一句话介绍、文件数/大小/最后修改时间、标志标签（README/.git/构建/测试/CI/资源/许可证） |
| 交互 | 单击选中（互斥高亮）、双击打开项目目录、hover 高亮（整卡统一响应，划过内部文字不再闪烁）、按下有即时高亮反馈、标题栏任意位置（含标题文字）都可拖拽、边缘/右下角缩放 |
| 窗口行为 | 折叠成标题栏、**默认不置顶**（点 📌 固定后置顶）、动作并入**主程序托盘**（显示/隐藏全部、立即刷新、导出清单 JSON，不再单独占一个右下角图标）、窗口间磁吸 |
| 背景样式 | **背景透明**（deskbox 桌面小组件同款）：圆角边框外不再是矩形色块，桌面壁纸直接透出 |
| 对齐吸附 | 拖拽时**上下左右/中心自动对齐**（x、y 方向独立吸附，阈值 24px）；靠近对齐位置时在两窗相邻边界显示**灰色半透明提示条**（跟随拖拽实时移动，松手消失） |
| 悬浮提示 | 标题超长截断时鼠标悬浮显示完整目录名，提示气泡**跟随鼠标位置**（不再固定左上角） |
| 列表滚动 | 项目卡片**全部显示**（不截断），超出窗口高度时右侧滚动条 + 鼠标滚轮滚动（鼠标在任意卡片/区域上都能滚） |
| 便签标题 | 标题显示**扫描目录名**（名称跟随目录，重命名目录即改名，无需单独重命名）；超长目录名自动截断，**鼠标悬停显示完整目录名** |
| 窗口尺寸 | 默认展开 **280×520**，点击标题栏或 **–** 按钮收起为 **280×52**（仅剩标题栏）；标题栏高度固定 52，可拖拽右下角/边缘自定义大小 |
| 自动扫描 | 按设定间隔自动刷新（默认 60 分钟）；每个窗口右上角 ↻ 可单独刷新 |
| AI 介绍与完成度 | OpenAI 兼容接口（endpoint/model/key/JSON 模式），失败自动回退启发式，不配置则完全离线 |
| 导出 | 手动导出项目清单 JSON（弹保存对话框）；可配置自动导出路径，每次扫描后写入 |
| 变化提醒 | 与上次扫描对比，新增/移走项目时托盘通知 + 状态栏提示 |
| 贴右下角 | 开启后扫描完成自动把便签窗口贴到屏幕右下角（多窗口逐级错开） |

配置入口：主窗口「组件中心」页 → 点击**项目便签卡片**进入详细配置页。组件开关**默认关闭**（首次安装不会自动启动后台组件），在卡片上开启后即保存并生效；**扫描路径在详情页添加 / 移除后即时保存生效**（无需再点保存）。未配置扫描路径时便签不会启动，
卡片与详情页都会明确提示。配置保存在 `%APPDATA%\WinToolbox\config.json`。

## 8.1 组件中心：GitHub / Steam 商城加速

两个加速组件（**GitHub 加速**、**Steam 商城加速**）用于解决「GitHub 打不开 / clone 慢 / 头像不显示」和
「Steam 商城打不开 / 社区与 CDN 加载慢」问题。原理对标开源工具 FastGithub，提供三种加速方式，
在组件详情页「加速方式」里选择并点「应用方式」即时生效：

| 方式 | 做法 | 适用 |
| --- | --- | --- |
| **直连 IP** | DoH 解析候选 IP → 真实 HTTPS 请求校验（状态码 ≥400 视为不可用）→ 取最快 2 个写 hosts（同域名多行，首个失效自动落到下一行） | 只想改 hosts、不想占端口 |
| **分片转发** | 域名指向 `127.0.0.1`，由本机把客户端 TLS 首包按实测有效的切法分段发送（1 字节切开 / 16 段 / 4 段 / SNI 前切 / 整包直发），按 SNI 匹配的封锁拿不到完整握手就放行 | 遇到 SNI 封锁期直连 IP 打不开时；证书仍是源站真实证书 |
| **证书模式** | 本机 CA 当场为该域名签发证书给客户端，向上游连接**不带 SNI**，真实域名不出本机 | 要 FastGithub 那种稳定度；需先装根证书 |

三种方式共用的校验规则：**只有能拿出正确内容、并且真取到 2xx/3xx 响应的线路才算可用**。
只验“握手能成”会把返回默认证书的 CDN 通用节点放进来，浏览器随即报证书不匹配——这正是“开着却打不开”的常见来源。
切法不写死：同一域名在不同时段要的切法不一样（实测同一 IP 早上 1 字节切分能过、下午必须切 16 段），
所以每种切法都会试、试通一个就记住（按域名 + 按线路各记一份），后续连接直接走对的组合。
证书模式的判据不同：不看切法，只看这条线路**不带 SNI 能否连上、证书域名对得上**。

### 证书模式是怎么做的

1. 首次启用时在 `%APPDATA%\WinToolbox\ca\` 生成一张 RSA-2048 的根证书（CN `WinToolbox Local CA`，10 年有效）；
2. 每个域名来访时当场签发一张只含该域名 SAN 的站点证书（365 天，签名方是本机 CA），存在 `ca\leaf\<域名>.pem`；
3. 客户端到本机是 TLS 1.2/1.3 正常握手（它看到的是本机签的证书），本机到上游则是**不带 SNI** 的连接——
   封锁侧看不到域名，也就无法按域名掐 TLS；
4. 上游证书判断不依赖链校：不带 SNI 时很多边缘只回叶子证书、不下发中间证书，链必然校不过，
   于是从证书里解出 SAN 与签发者，域名对得上、且不是自签名就认；对不上就关掉重连（二次尝试带 SNI）。

### 装 / 卸根证书

证书模式**必须**先把根证书装进「当前用户的受信任根证书颁发机构」，否则浏览器一律报证书无效。
详情页「根证书」一行显示当前状态与本机指纹，右侧两个按钮：

- **安装根证书**：等价于 `certutil -user -addstore Root %APPDATA%\WinToolbox\ca\WinToolbox-CA.pem`。
  Windows 会弹一次安全警告，必须点「是」。切换加速方式时如果还没装，会先弹确认框并代为安装。
- **卸载**：等价于 `certutil -user -delstore Root <指纹>`，卸掉后证书模式下的网页立即报证书错误，
  要先改回直连 IP 或分片转发。

> 代价说清楚：装了这张 CA，本机就成为这些域名的 HTTPS 中间人。签发用的根证书私钥就在
> `%APPDATA%\WinToolbox\ca\WinToolbox-CA.key`，只用于本机、只给 hosts 里指向 127.0.0.1 的这些域名签证书。
> 不用了就卸载，别把这套 CA 拷给别人。

### 443 被 FastGithub 占着怎么办

FastGithub 监听的也是 `127.0.0.1:443/80`，和分片转发、证书模式互斥。启动时拿不到 443 会先查占用进程：

- 占用者进程名含 `fastgithub` → 详情页直接写明「443 被 FastGithub（PID xxx）占用」，
  并弹出确认框「是否结束 FastGithub 的进程、由本工具接管」；点「是」后结束进程、等端口释放（最多 8 秒）再重试一次；
- 别的软件占着 → 写明占用进程名，hosts 保持原样，不会把域名指到死端口。

接管不会动 FastGithub 的安装目录和配置，只是结束它当前的进程；下次启动 FastGithub 仍会照常占用 443，
届时本工具同样会提示并再次接管（两者不要同时开）。

公共环节：

| 环节 | 做法 |
| --- | --- |
| 纯净 IP 解析 | **公共 DoH**（阿里 223.5.5.5 + 腾讯 doh.pub 双源）解析真实 IP，绕开被污染的系统 DNS（实测系统会把 GitHub 域名解析到 127.0.0.1） |
| 上游校验 | 分片转发按域名做「分片握手 + 真实 GET」，只有拿到 2xx/3xx 的 IP 才排进上游表；证书模式改为「不带 SNI 连上 + 证书 SAN 对得上 + 真实 GET 2xx/3xx」。`185.199.x`（raw/头像 CDN 边缘）只给 `*.githubusercontent.com` 用，给 `github.com` 会回 500 Domain Not Found，已按域名家族隔离 |
| 线路自愈 | 连接时按候选顺序尝试，**连不上就立刻换下一个**；首包发出后 2 秒无响应同样换线；线路半路断掉（只回半截握手）会被剔除并触发重排。转发了真实数据才留在表里 |
| 自动刷新 | 按可配置间隔（默认 **10 分钟**）重排上游，避免“刚开启可以、过一会儿连不上” |
| 健康探测 | 每 **60 秒**用真实 HTTPS 请求探一次主域名（GitHub 用 `github.com`、Steam 用 `store.steampowered.com`），连续 2 次失败自动换线路 |
| 还原 | 关闭开关或点「还原 hosts」即删除自己那一块，不动其它 hosts 条目；首次写入前备份到 `%APPDATA%\WinToolbox\hosts.backup.txt`；可用 IP 缓存在 `%APPDATA%\WinToolbox\ipcache.json` |

**两个加速器会不会互相影响？** 三种方式都不会：
- **直连 IP**：域名集合零交集、各自独立 hosts 标记块、hosts 读写加全局锁 → 可同时开启，互不干扰。
- **分片转发 / 证书模式**：占用的是 `127.0.0.1:443/80`（GitHub 另加 `22/9418`）。两个组件**不各自抢端口**，而是注册到
  **同一个转发入口**，一个端口只 bind 一次，连接进来后按 SNI/Host 分派到对应的上游表——GitHub 的域名走 GitHub 的 IP，
  Steam 的域名走 Steam 的 IP，停掉其中一个另一个照常工作。

> 已实测：两个同时开转发时端口监听为 GitHub `22/80/443/9418`、Steam `80/443`、无冲突报错；`github.com` 与
> `store.steampowered.com` 同时返回 200 且各自走自己的上游；停掉 Steam 后 GitHub 仍完整监听并返回 200；
> Steam 再开回来复用同一入口、无需重新抢端口。
>
> 唯一真正会冲突的是**别的软件已经占着 443**（典型就是 FastGithub 自己，它监听的也是 443/80）。此时会
> 启动失败并在详情页直接写明失败原因；若占用者就是 FastGithub，还会弹确认框问要不要结束它由本工具接管。
> 接管是「结束进程 + 等端口释放 + 重试一次」，不改 FastGithub 的安装文件。
>
> 已知边界：分片转发依赖「首包分包能绕开 SNI 检测」这个前提，而这个前提会随封锁侧的检测手段变化——
> 实测同一域名同一 IP，不同时段能通的切法不同，个别时段所有切法都不通（此时详情页会显示失败域名，
> 60 秒一次的健康探测与 10 分钟一次的重排会自动跟上）。直连 IP 方式则始终受 SNI 封锁影响。
>
> 证书模式把这一层彻底绕开：真实 SNI 从不出本机，封锁侧无从匹配，稳定度接近 FastGithub。
> 已实测（2026-11-11）：GitHub 侧 `github.com` / `api.github.com` / `raw.githubusercontent.com`
> 三处均返回 200，上游分别走 `140.82.113.3` / `20.205.243.168` / `185.199.111.133`，连接方式都是「不带 SNI」；
> Steam 侧 `store.steampowered.com`（`23.77.15.30`）与 `steamcommunity.com`（`23.15.140.216`）同样返回 200。
> 代价是要往系统根证书区装一张 CA。


## 8.2 组件插件化（P1 骨架 + P2 界面与单组件模式）

组件中心里的组件（最早五个：空间预警、项目便签、GitHub 加速、Steam 加速、文件粉碎；v3.7、v3.8 新增文件站与文件夹，现共七个）不是写死在界面里的分支，
而是 `plugins/` 下的插件目录：组件中心的卡片、开关、状态由 manifest 渲染，详情页按 manifest 的 `detail` 选渲染方式
（`generic` 走 `webui/assets/widget-detail.js`；`folder` 走 `folder-view.js`），Tk 版详情页
（`--app <id>` 与独立窗口用）按 manifest 指定的 ui 模块构建，代码里没有 `if key == "github_accel"` 这种判断。

```
plugins/
├─ space_watch/     manifest.json + component.py + ui.py
├─ shelf/           manifest.json + component.py + ui.py
├─ github_accel/    manifest.json + component.py        （界面共用 gui/accel_ui.py）
├─ steam_accel/     manifest.json + component.py        （同上）
├─ shredder/        manifest.json + component.py + ui.py（component 管右键菜单的注册/移除）
├─ file_station/    manifest.json + component.py + fstation/ + web/ + CONFIG.md（v3.7）
└─ folder/          manifest.json + component.py + README.md（界面是 webui/assets/folder-view.js，v3.8）
```

一个组件的标准三件套加上可选的图标和附属资源：

| 文件 | 作用 | 必需 |
| --- | --- | --- |
| `manifest.json` | 名称、图标、摘要、配置段、详情页、界面模块、权限与独占资源声明 | 是 |
| `component.py` | 后台逻辑；暴露 `create(root, hooks) -> manager` | 有后台对象时 |
| `ui.py` | 界面；暴露 `build(page)`，也可以用 manifest 的 `ui` 指向共享模块 | 有专属界面时 |
| `icon.png` | 卡片图标 | 否 |

插件目录还可以带自己的子包、页面和说明文档：`file_station/` 带 `fstation/`（服务端）、`web/`（手机端页面）、`CONFIG.md`；`folder/` 带 `README.md`。组件详情页的「配置说明」按钮打开的是 GitHub 仓库里的同名文档（见 8.18、8.19）。

manifest 常用字段：

| 字段 | 说明 |
| --- | --- |
| `id` / `name` / `summary` / `version` / `category` | 身份与展示信息，`id` 唯一，重复会被宿主剔除并报错 |
| `detailDesc` | 详情页顶部的长说明（不填就用 `summary`） |
| `order` | 卡片排序，小的在前 |
| `section` | 配置段名，默认等于 `id`；`%APPDATA%\WinToolbox\config.json` 里同名的段就是它的配置 |
| `detail` | 详情页归类：`space` / `shelf` / `accel` / `generic` / `folder`；Tk 独立窗按它决定默认尺寸，WebView2 组件详情页按 `id` 分流（`folder` 包一层 `folder-view.js`，其余走 `widget-detail.js` 的状态分支） |
| `statusKind` | 卡片状态文案的取法（`generic` / `space` / `share` / `folder` 等，见各 manifest） |
| `alwaysOn` | `true` 表示没有开关，卡片按钮直接写「打开」（文件夹）；不写或 `false` 则有开关，按钮是「打开配置」 |
| `webApp` | `true` 表示 `--app <id>` 走 WebView2 独立窗（`gui/web_single.py`）；否则走 Tk 单组件窗（`gui/single_app.py`） |
| `ui` | 界面模块：`"ui.py"` 是插件目录里的文件，`"gui.accel_ui"` 这类 dotted path 是宿主共享模块；不写则自动找目录里的 `ui.py` |
| `managerKey` | 上游管理器键（现有加速器是 `github` / `steam`），宿主据此拿到后台对象 |
| `hasManager` | 声明有没有后台对象；false 时宿主不创建任何东西 |
| `standalone` | 声明能不能 `--app <id>` 单开（当前除 `file_station` 外都是 true，实际运行不做硬性限制） |
| `isolate` | 预留给 P3：是否要隔离子进程 |
| `permissions` | `net` / `hosts` / `admin` 这类声明，`generic` 详情页会显示 |
| `exclusive` | 独占资源，如 `tcp:127.0.0.1:443`；写进契约是为了以后仲裁，现在仍靠原有的单例转发入口 |
| `defaults` | 该组件的默认配置，宿主启动时注册进 `settings` |

两个契约：

```python
# component.py —— 后台对象
def create(root, hooks):
    """hooks: low_space_alert / notify_shelf / accel_result"""
    return SomeManager(root)          # 必须支持 apply(section) 与 stop()

# ui.py —— 界面，挂进组件中心详情页或独立窗口都用它
def build(page):
    """page 是 gui.plugin_page.PageContext；
    可用 page.container / section_config() / update_section() / manager() /
    apply() / set_status() / var(name) / refresh_status() / standalone"""
```

`PageContext` 是界面唯一需要认识的东西——它不认识主窗口、也不认识组件中心页。
所以同一份 `build(page)` 既能渲染在组件中心的详情页里，也能渲染在 `--app <id>` 的独立窗口里，
两处只差 `page.standalone`（独立窗口没有「返回组件列表」按钮）。

新增一个组件的最小步骤：建目录 → 写 `manifest.json` → 需要后台逻辑就加 `component.py` →
需要 Tk 版详情页（`--app <id>` 与独立窗口用）就加 `ui.py`。不需要改 `webui\app.py` 的
`RPC_METHODS`、`tab_widgets.py`、`settings.py`——新壳的组件中心卡片、开关、状态都是从 manifest 与
`plugins_host.describe()` 读出来的。

加载容错：manifest 缺失（目录里有 `component.py`）、JSON 写坏、缺 `id`/`name`、`id` 重复，
都不会让程序启动失败——该组件不进列表，组件中心顶部显示一行「组件 xxx 加载失败：原因」；
`ui.py` 加载或 `build(page)` 抛异常时，详情页就地显示错误信息，不会把整页带崩。
以 `.` `_` 开头以及 `__pycache__` 目录一律忽略。

三期进度：

| 阶段 | 内容 | 状态 |
| --- | --- | --- |
| P1 | 契约 + 宿主 + 现有四组件挂载 | 已完成 |
| P2 | 详情页交给插件（`plugins/<id>/ui.py` 或共享模块）+ `WinToolbox.exe --app <id>` 单组件窗口 | 已完成 |
| P3 | zip 安装/卸载、`isolate` 子进程 + IPC、本地组件商店 | 未开始 |

### 单组件模式的边界（P2 已知限制）

- 独立窗口只跑这一个组件的后台对象，没跑的部分（内存清理、垃圾清理、进程管理等）不在窗口里；
- 独立窗口不带托盘：关掉窗口即停止该组件，不会缩到托盘继续跑；
- 独立窗口与完整工具箱共用一份 `config.json`，同时改同一个组件的设置时**后写入的一方生效**
  （写入已改成临时文件 + `os.replace`，不会读到半截 JSON）；
- 两个加速器组件都要 443/80，完整工具箱里靠共用的转发入口互不抢端口；
  **如果在完整工具箱里开着 GitHub 加速，又单开 Steam 加速，两边各自抢 443 会有一个失败**——
  这种组合请只留一边。
- 声明了 `webApp` 的组件（目前是 `folder`）单开时走 `gui/web_single.py`：同一个 WebView2 外壳的 solo 模式，
  没有左侧导航、只有这一个组件，窗口标题和品牌位带 WildCode（见 8.19）。`file_station` 没声明
  `standalone`，不单开，服务在主工具箱外壳进程里启停。


## 8.3 进程管理页的性能（v2.6）

切到「进程管理」页时原来会顿一下，实测把原因拆开后发现是三件事叠在一起，v2.6 逐项改掉：

| 原来的写法 | 代价 | 改法 |
| --- | --- | --- |
| `psutil.process_iter([... "status" ...])` 逐进程取状态 | Windows 上 `status` 要枚举每个进程的线程判断是否挂起，300+ 进程多花 **1.39 秒**（冷启动 1.5 秒） | 不再索要 `status`，改用 `is_running()`（328 个进程 2 ms）。状态列改为「运行中 / 已退出」；精确状态仍在「查看详情」里 |
| 枚举 + CPU 采样 + 取图标全做完才填表 | 页面空白等 1.7 秒 | 拆两段：先枚举出**不含 CPU** 的行立刻上屏（约 0.1 秒），再采样 0.1 秒的 CPU 回填同一批行 |
| 每次刷新 `tree.delete(*全部)` 再逐行 `insert` | 330 行整表重建约 62 ms，刷新和每敲一个筛选字符都重来一次 | 行对象池：同 `iid` 的行只改变化的单元格；筛选离场的行 `detach` 进池（上限 240 条），再出现时 `move` 搬回；插入按每批 60 行分到多个事件循环 |
| 图标缓存键带 PID | 同一 exe 的多个进程各建一张 `PhotoImage` | 键改成 `("proc", normcase(exe))`，102 个 exe 共用 102 张图 |
| 每次切页都 `refresh()` | 来回切一次就多枚举一次进程 | 列表数据 10 秒内有效，切回直接用；超过才刷新。输入筛选合并成 120 ms 一次 |

实测（本机 347 个进程，整机主窗口内）：

| 指标 | 改前 | 改后 |
| --- | --- | --- |
| 切到进程页到出现第一行 | 1689 ms | 130 ~ 220 ms |
| 全部行到位 | 1689 ms | 210 ~ 410 ms |
| 主线程最长停顿 | 511 ms | ~54 ms |
| 切走再切回（10 秒内） | 重新枚举 1.5 秒 | 8.8 ms |
| 330 行整表填充 | 1616 ms | 24.7 ms |
| 同数据再刷一次 | 6.1 ms | 1.0 ms |
| 输入筛选 5 个字符 | 21.6 ms | 0.4 ms |

复测脚本在 `tools\verify\`，可以随时重跑复现上面的数字：

```bat
python tools\verify\probe_进程页整机.py         :: 真实主窗口切页：第一行/全部行/最长停顿/二次进入/CPU 采样结果
python tools\verify\probe_进程页切页.py         :: 单页探头，同样四项
python tools\verify\probe_进程页性能.py         :: 填充/刷新/筛选/排序的毫秒数
python tools\verify\probe_进程页性能_cprofile.py :: 首次填充的 cProfile 热点
python tools\verify\probe_进程枚举成本.py       :: 枚举里 status/username/exe/cpu 各自多贵（1.39 秒的来源）
python tools\verify\probe_进程页第一段.py       :: 冷启动时枚举 + 取图标的成本
python tools\verify\probe_进程页CPU采样.py      :: 两段式采样是否真的拿到占用值
python tools\verify\probe_进程页图标耗时.py     :: 每个 exe 取图标多贵、去重后总共多贵
python tools\verify\probe_进程页GIL停顿.py      :: 后台线程跑枚举时主线程会被卡多久（排除 GIL 因素）
```

已知取舍：

- 状态列不再区分「挂起」和「运行」——那是 1.39 秒开销的来源，精确值在详情弹窗里仍可看到；
- 进程数超过 240 个时，对象池会丢掉最早离场的行，这些行下次出现要重新建（可接受，重建一行约 0.2 ms）；
- 数据有效期 10 秒：在这 10 秒内进程退出/新增不会自动反映，点「刷新进程列表」或 F5 立刻重读。


## 8.4 应用卸载页的性能（v2.7）

卸载页原来是另一套写法：`iid` 用行号、每次切页都 `refresh()` 读一遍注册表、取完图标才整表重建。
套用 8.3 的思路后（行池抽到 `gui/row_pool.py`，进程页与卸载页共用同一个实现）：

| 原来的写法 | 代价 | 改法 |
| --- | --- | --- |
| 每次切页都 `list_installed_apps()` | 本机读三条注册表分支 **186 ms**（后台，但每次都来一遍） | 数据 10 秒内有效，切回直接沿用；不再在建页时就读 |
| 图标和枚举在一个任务里做完才上屏 | 取图标 **108 ms**（147/149 个有图标）又压在首屏前面 | 拆两段：注册表读完先出列表，图标取到再补进同一批行（`IconStore.from_pil` 不再缓存 `None`，图标可以后到） |
| 行 `iid` 用 `str(index)` | 筛选一改 iid 全部错位，只能删光重建；刷新后选中丢失、滚动跳顶 | `iid` 改用注册表键（`key_path`，重复时加 `#2` 后缀）；选中、滚动都不再丢 |
| `tree.delete(*全部)` 再逐行 `insert` | 149 行重建约 25 ms，每次刷新闪一下 | 行对象池：只改变化的单元格，离场的行 `detach` 进池，回来 `move` 搬回 |
| 搜索框每敲一个字就重排 | 每字符一趟全表 | 合并成 120 ms 一次 |

实测（本机 149 个已安装程序）：

| 指标 | 改前 | 改后 |
| --- | --- | --- |
| 切走再切回（10 秒内） | 重读注册表 186 ms + 取图标 108 ms + 重建 25 ms | 8 ms |
| 首次进入（列表出现） | 图标取完才出表 | 注册表读完即出表（约 0.25~0.33 秒，图标随后补） |
| 同数据再刷一次 | 全表重建 | 只改变化单元格（毫秒级，无闪烁） |
| 主线程最长停顿 | 37 ms | 43 ms（分 60 行一批上屏，单批更短） |
| 刷新后的选中 / 滚动位置 | 丢失 / 跳顶 | 保留 |

复测脚本：

```bat
python tools\verify\probe_卸载页整机.py       :: 真实主窗口切页：第一行/全部行/最长停顿/二次进入
python tools\verify\probe_卸载页性能.py       :: 单页探头，同样几项
python tools\verify\probe_卸载页两段成本.py   :: 枚举注册表与取图标各耗时多少
python tools\verify\smoke_卸载页刷新.py       :: 行为验证 18 项（稳定 iid、选中不丢、图标第二段、搜索合并）
```

已知取舍：

- 首次进入仍要读一次注册表（约 0.19 秒，在后台线程，列表会在读到后立刻出现）；
- 数据有效期 10 秒，期间新装/卸载的程序不会自动出现，点「刷新程序列表」或 F5 立刻重读；
- 图标取不到的程序统一用系统默认程序图标兜底，不再每轮重新尝试（`from_pil` 只在真的拿到图标时才登记）。


## 8.5 内存清理的真实边界（v2.8）


起因是拿本工具清过内存之后，腾讯电脑管家还是报「1 个进程存在异常 / 内存临时垃圾 建议清理」。
把两边的动作拆开测了一遍，结论是**它们动的不是同一批内存**：本工具清的是进程工作集，管家报的是待机列表。

动手前先确认本工具此前能做什么：`empty_working_sets` 走 `psapi.EmptyWorkingSet`，
`flush_system_cache` 走 `SetSystemFileCacheSize`，**没有任何清空待机列表的调用**。

实测（本机 31.8 GB，起一个吃 600 MB 私有内存的子进程做对照，脚本 `probe_内存清理口径.py`）：

| 时刻 | 可用 available | 空闲 free | 待机 standby | 已修改 modified | 子进程 RSS |
| --- | --- | --- | --- | --- | --- |
| 基线 | 24875 MB | 1768 MB | 23042 MB | 49 MB | — |
| 子进程吃满 600 MB | 24258 MB | 1159 MB | 23041 MB | 49 MB | 615 MB |
| 清完它的工作集 +1s | 24257 MB | 1158 MB | 23041 MB | **656 MB** | **0 MB** |
| +20s | 24269 MB | 1161 MB | 23044 MB | 656 MB | 0 MB |
| 子进程退出后 | 24871 MB | 1766 MB | 23043 MB | 48 MB | — |

三点结论：

- 工作集摘掉的那 600 MB，落在**已修改页**（49 → 656 MB）而不是待机列表，20 秒后还挂在那儿；
  可用内存从 24258 变成 24257，等于没涨。真正还回去是进程退出的时候。
- `available - (standby + free) = 0`，两个口径精确相等 —— **可用内存本来就把待机缓存算在内**，
  所以清待机不会让「可用内存」变大，只会让「已缓存」变成「空闲」。
- 管家那条「内存临时垃圾」的量级就是待机缓存（本机 23 GB），本工具此前从没碰过它。

清空待机列表补上之后（`NtSetSystemInformation` + `MemoryPurgeStandbyList`，需管理员）：

| 指标 | 清理前 | 清理后 |
| --- | --- | --- |
| 待机 standby | 24698 MB | 28 MB |
| 空闲 free | 4 MB | 25084 MB |
| 可用 available | 24702 MB | 25112 MB |

代价写进按钮的确认框里：文件缓存随之失效，常用程序下次打开要重新读盘；可用内存不变多，只是账面换了栏。

界面上的改动：

| 改动 | 说明 |
| --- | --- |
| 新增「已缓存待机（可回收）」「空闲内存」两栏 | 数据走 `pdh.dll` 的 `PdhAddEnglishCounterW`（英文计数器名，中文系统同样可用），读不到就给提示，不崩 |
| 一键清理日志拆成两行 | 「工作集摘除 X MB」+「可用内存变化 Y MB」，不再用一句「可用内存增加」把工作集缩水说成内存变多 |
| 新增「清空待机列表（深度）」按钮 | 打完前后待机/空闲对比；失败时把 NTSTATUS 打出来（多半是没有管理员权限） |
| 内存状态四行两列、日志与进程列表左右分栏 | 加了三个字段后原布局会把日志挤出可视区，改成两列字段 + 下半区左右分栏 |

复测脚本：

```bat
python tools\verify\probe_内存清理口径.py   :: 600 MB 子进程对照：RSS / 可用 / 待机 / 已修改页
python tools\verify\probe_内存清理后续.py   :: 清理后 1/5/10/20 秒与进程退出后的去向
python tools\verify\smoke_内存口径.py       :: 口径核对 + 清理接口字段 12 项
python tools\verify\smoke_内存页.py         :: 内存页行为 12 项（假数据驱动）
```

已知取舍：

- 「内存使用率」依旧是 `(总量 - 可用) / 总量`，可用含待机，所以清待机不会改善这个百分比，别拿它验收；
- 清空待机列表只在管理员下有效，普通权限会返回 `0xC0000061` 一类 NTSTATUS，界面直接写明；
- 清完之后系统会重新缓存常用文件，若紧接着看指标，待机会在几分钟内往回涨，这属正常。


## 8.6 冻结版的插件加载（v2.8.1）

症状：组件中心点开某个组件，详情页整页报
`ValueError: 界面模块不存在: <临时目录>\_MEI00005d102\plugins\space_watch\ui.py`。

原因是 onefile 包运行时会把 `plugins/` 解压到 `%TEMP%\_MEIxxxx`，插件界面按那个路径去读。
那个临时目录一旦被清掉（管家/清理软件扫垃圾、父进程被强杀），正在运行的程序就再也找不到 `ui.py`，
`plugins_host.ui_module()` 的 `os.path.isfile` 校验直接抛错。

v2.8.1 的两处改动：

| 改动 | 说明 |
| --- | --- |
| 插件同步到 `%APPDATA%\WinToolbox\plugins` | 冻结运行时先把包内插件复制到用户目录（`.bundle` 令牌记 exe 修改时间与体积，换版本自动重同步），再从那里加载；插件不再依赖临时解压目录。也可以把自定义插件直接丢进这个目录 |
| 打包补齐 hidden-import | `plugins/` 是数据打包，插件里的 `from modules import space_monitor`、`from gui.shelf import ShelfManager` 静态分析扫不到，之前 `modules.space_monitor`、`gui.shelf` 就没进包，详情页会报 `cannot import name 'space_monitor'`。现在 `tools\build_exe.py` 会把 `modules\`、`gui\` 下所有模块都加进 `--hidden-import` |

插件目录查找顺序（冻结）：exe 同级 `plugins\` → `%APPDATA%\WinToolbox\plugins` → 包内解压目录。

复测脚本：

```bat
python tools\verify\smoke_插件缓存.py   :: 删除临时解压目录后仍能取到插件、加载 ui 模块（16 项）
```

实测（v2.8.1 冻结包，真实鼠标点击）：

- 组件中心 → 后台低空间预警详情页：正常渲染（启用开关、C:\ 剩余 29.7 GB 15%、阈值 15 GB、间隔 30 分钟、立即检查、保存并应用）；
- 组件中心 → 项目便签详情页：正常渲染（扫描路径两条、间隔 60 分钟、AI 接口配置、导出）；
- `WinToolbox.exe --app space_watch` / `--app shelf` 单组件窗口：各自独立起窗，内容与详情页一致。

仍未解决的一点：静态资源（`assets\`）同样在 `_MEIxxxx` 里，只是启动时就加载进内存了，运行中被清掉不影响已有界面；
但如果清理发生在程序启动瞬间，进程会直接起不来。v2.9 的**安装包改用目录版**（onedir），整份程序解压到安装目录，
没有 `_MEIxxxx`，这类问题在安装版上不存在；**便携单文件版**还是这个老样子，介意的话用安装包，或把 exe 目录加进清理软件白名单。


## 8.7 版本号与自动更新（v2.9）

版本号只写一处：`modules\appinfo.py` 的 `__version__`（当时为 `2.9.2.0`，当前值见该文件或首部说明）。标题栏、托盘提示、
exe 文件属性、安装包文件名都从这里取，不再各写各的。

改版本用脚本同步（别手改两处）：

```bat
python tools\bump_version.py 2.9.1
```

它会把 `modules\appinfo.py` 的 `__version__` 和 `tools\version_info.txt` 的 `filevers/prodvers/FileVersion/ProductVersion`
一起改成 `2.9.1.0`（`version_info.txt` 写成无 BOM，PyInstaller 才不报错）。

更新源内置在 `modules\appinfo.py`，界面上没有填写框：

```python
DEFAULT_UPDATE_REPO = "KBrown102/wildcode-toolbox"      # 内置源，跟着程序版本走
UPDATE_URL = "https://github.com/%s/releases"     # 给人点的发布页
```

更新信息在「设置 › 更新」里，那一行是只读的：「更新源 KBrown102/wildcode-toolbox」。换仓库改 `appinfo.py` 这一处，
跟着下次发版生效，用户不用动手。

`%APPDATA%\WinToolbox\config.json` 的 `update` 段还能改行为：

| 键 | 作用 |
| --- | --- |
| `repo` | 覆盖内置源；平时留空，留空就走 `DEFAULT_UPDATE_REPO` |
| `auto` | 启动后是否静默检查，默认开 |
| `interval_hours` | 间隔小时数，夹在 1~720；默认 24 |
| `last_check` | 上次检查时间戳（unix 秒），用来判断够没够间隔 |
| `skipped` | 「跳过此版本」记下的版本号，自动检查不再提示 |

检查时机：启动 1.8 秒后静默查一次；主窗口之后每 30 分钟（`updater.TICK_SECONDS`）醒一次，距上次检查没满
`interval_hours` 就什么也不做，满了才真查。常驻托盘也不会漏更新，但不会每小时去打 GitHub。
有新版本只发状态栏提示和托盘通知，不再弹独立窗口；要看详情点「设置 › 更新」，里面有目标版本、
安装包名与体积、发布时间、完整发布说明和下载按钮。

下载走 `urllib` 流式写 `.part`，界面显示百分比和实时速度；速度低于 40 KB/s 且已过 15 秒，提示先去组件中心开
GitHub 加速再重试。中断后重试带 `Range` 从 `.part` 续着下，不必从头再来 25 MB。下完先核对 Content-Length，
再核对 release 资产里的 `sha256:` 摘要，两项都对才改名成正式文件，然后 `subprocess` 起安装包
（`/SILENT /NORESTART /CLOSEAPPLICATIONS`），本程序先退出。下载不完整、校验不符都会删掉半截文件并报错，可重试。

挑安装包靠文件名打分：含 `setup`/`installer`/`安装` 加 2 分，含 `wintoolbox` 加 1 分（改名后这 1 分拿不到了，
不影响：安装包 2 分、便携版 0 分），排除 `portable`/`onefile`/`.sha256`/`.sig`/`checksum`，只收 `.exe`。
所以发布时**安装包名字里必须带 `Setup`**（现在叫 `WildCodeToolbox-Setup-<版本>.exe`），
否则会提示「新版本里没找到安装包」。

复测：

```bat
python tools\verify\smoke_更新检查.py   :: 44 项（本地假 API + 假安装包 + 206 续传，不联网）
python tools\verify\smoke_设置页.py     :: 17 项（调色板 / 面板 / 外观落盘 / 背景图 / 更新结果态）
```

发布一个版本的顺序（仓库 `https://github.com/KBrown102/wildcode-toolbox`）：

1. `python tools\bump_version.py 2.9.1`（`appinfo.py` 与 `version_info.txt` 一起改）；
2. 先关掉在跑的 WildCodeToolbox（不然覆盖 dist 里的 exe 报 PermissionError），再 `python tools\build_exe.py --mode both`；
3. `python tools\build_installer.py`；
4. `git add -A` → `git commit -m "v2.9.1.0"` → `git tag -a v2.9.1.0 -m "v2.9.1.0"` → `git push origin main --tags`；
5. 在 Releases 里按 tag `v2.9.1.0` 发版：标题（name 字段）填 `WildCode 工具箱 v2.9.1.0`，别只留版本号；
   资产传 `dist\WildCodeToolbox-Setup-2.9.1.0.exe`（名字必须带 `Setup`），便携版再传一个 `dist\WildCodeToolbox.exe`；
   正文写更新说明（会原样显示在弹窗里）；
6. 装一次新版，点「立即检查」确认显示「已是最新」。

发版后 `https://api.github.com/repos/KBrown102/wildcode-toolbox/releases/latest` 就是客户端实际读的地址，
可以直接用浏览器验证：能返回 `tag_name: v2.9.1.0` 且 `assets` 里有安装包，客户端就能查到。
版本比较按四段数字逐段比：`v2.9.1`、`2.9.1.0`、`2.9` 都能解析，非数字段直接截断，不会因为 tag 写法不同误判。


## 8.8 安装包（v2.9）

`dist\WinToolbox-Setup-<版本>.exe` 是 Inno Setup 6 打的安装包，装的是目录版：

- 默认装到 `C:\Program Files\WinToolbox`（`PrivilegesRequired=admin`，需要管理员）；
- 开始菜单建「Windows 系统优化工具箱」和「卸载 Windows 系统优化工具箱」；
- 桌面图标是可选任务（默认不勾）；
- 控制面板 → 程序和功能里有一项「Windows 系统优化工具箱 2.9.1.0」；
- 卸载只删程序目录，`%APPDATA%\WinToolbox`（配置、插件缓存、便签数据）保留；
- 简体中文界面，语言文件是仓库里的 `tools\installer\ChineseSimplified.isl`（Inno 自带的语言目录里没有简体中文）。

静默安装的参数（更新流程用的就是这个）：

```bat
WinToolbox-Setup-2.9.0.0.exe /SILENT /NORESTART /CLOSEAPPLICATIONS
```

程序里靠「exe 同级有没有 `unins000.exe`」判断自己是安装版还是便携版，弹窗版本行会写明是哪种、装在哪。

实测（v2.9.0.0，本机）：

| 项 | 结果 |
| --- | --- |
| 静默安装到自定义目录 | 退出码 0，86.8 MB / 1077 个文件，`unins000.exe` 存在 |
| 卸载注册项 | `HKLM\...\Uninstall\{8F3C2B7A-…}_is1` → 「Windows 系统优化工具箱 2.9.1.0」 |
| 静默卸载 | 退出码 0，程序目录清空，注册项清空，`%APPDATA%\WinToolbox\config.json` 保留 |
| 安装版识别 | 弹窗版本行显示「当前版本 v2.9 · 安装版（安装路径）」 |
| 真实检查更新 | 内置源 `KBrown102/WinToolbox` → 拉到 tag `v2.9.0.0`、资产 `WinToolbox-Setup-2.9.0.0.exe` 25.2 MB、sha256 摘要对得上、发布说明完整显示 |


## 8.9 文件粉碎改走资源管理器右键（v2.9.2）

原来「文件粉碎」占着主界面一个导航位，可它一个月用一次，跟内存、垃圾这些天天点的东西并排，
主界面看着就像个杂物箱。这一版把它挪成组件：

| 入口 | 怎么用 |
| --- | --- |
| 资源管理器右键 | 选中文件或文件夹，右键「用 WinToolbox 粉碎」，直接弹粉碎窗口，路径已经带进去了 |
| 托盘菜单 | 主窗口收进托盘后，右键托盘图标 →「文件粉碎…」，开一个空窗口自己拖文件进来 |
| 组件中心 | 「文件粉碎」卡片点进去有开关、状态和「打开粉碎窗口」按钮；也能 `WinToolbox.exe --app shredder` 单独开 |
| 命令行 | `WinToolbox.exe --shred "路径"`，多个路径用空格分开（给脚本和批处理用） |

注册的是 HKCU 下的两条 verb，不需要管理员：

```
HKCU\Software\Classes\*\shell\WinToolboxShred            → 文件
HKCU\Software\Classes\Directory\shell\WinToolboxShred    → 文件夹
       command 默认值 = "…\WinToolbox.exe" --shred "%1"
```

组件中心的开关写进 `%APPDATA%\WinToolbox\config.json` 的 `shredder.enabled`（默认开）：
关掉就删掉上面两条 verb，连 `command` 子键一起删干净；卸载安装包时 Inno 的 `[Registry]` 段
（`uninsdeletekey dontcreatekey`）也会再清一遍，不留残骸。

多选的时候资源管理器是按项分别调用（Document 模型），选中三个文件会开三个窗口；要一次碎多个，
开一个窗口把文件拖进去，列表支持批量、也支持文件夹。

自检：`python tools\verify\smoke_文件粉碎.py`（25 项：命令行解析、注册与移除、换路径后自动重写命令、插件契约、真碎一个文件）。

## 8.10 设置页与扁平化配色（v3.0）

### 为什么这么改

旧界面每块面板一条 1px 亮描边，再加渐变和青蓝光斑，看着像三圈线叠在一起；卡片底色和页面底色的
差值到了 8%，暗色块一层压一层，重量感全在这些描边上。这版把层级换成**明度差**：页面 → 卡片 → 按钮，
每级只亮 2~3%，描边只比自身底色亮一档；背景只留一处主色柔光，去掉了青色光斑；卡片投影从 alpha 120
降到 42、模糊半径加大，变成很轻的浮起感。卡片圆角、控件位置都没动，改的是色和线。

第二轮再往下压了一档（参照 dsh / DeepSeek HARNESS 那种「导航和内容几乎透明、只靠标题和留白分区」的做法）：
分区不再用带边框的 `ttk.LabelFrame`（见下节「去框」），
页面与分区、按钮与导航项之间只剩明度差，背景图才有地方透出来。

### 调色板

`gui\theme.py` 不再手写一整套十六进制，而是 `build_palette(theme_id, accent)` 从两个输入推出来：

```
底色 base + 主色 accent
  ├ BG / BG_TOP / BG_MID     页面渐变（base 到 base+10% 白，顶上一层混 3% 主色）
  ├ HEADER / NAV / STATUS    骨架面（base+5% / +3% / +4% 白）
  ├ CARD / CARD_ALT          页面与卡片（base+4.5% / base+7.2% 白，各再混 5% 主色，带一点主题色温）
  ├ BUTTON / BUTTON_HOVER    按钮（base+11.5% / base+16% 白，混 5~6% 主色）
  ├ BORDER                   base+9% 白再混 6% 白，只做一丝轮廓
  └ ACCENT / LIGHT / DARK / SOFT  主色及其深浅档
```

五套预设：岩灰（默认，中性灰）、暮海（冷蓝）、松风（灰绿）、砂野（暖棕）、墨笺（米灰）。自定义主色只填一个
`accent`，深浅档、按钮按下色、悬停描边都由它混出来，所以换主色不会出现「按钮还是旧蓝」的割裂。

主题在模块导入时读 `config.json` 的 `app` 段并写进 `C`，控件都在那之后创建；运行中改主题要重启才
全面生效，设置页里存完会显示「立即重启生效」按钮，就是为了避免半套旧色。

### 去框（v3.0 第二轮）

「框框多」的根子是 ttk 自带的描边和每层各画一块底色。这轮按「只留明度差、不画线」处理：

| 位置 | 改法 |
| --- | --- |
| `ttk.LabelFrame`（各页的分区） | `relief="flat"`、`borderwidth=0`、底色改 `C.CARD`（与页面同色），标题从主色改成正文色 + 加粗，分区只剩一行标题 |
| `ttk.Treeview` | 底色与表头都改 `C.CARD`，`borderwidth=0`，表格不再是一块深色洞 |
| `ttk.Entry` / `Combobox` / `Scrollbar` | 边框、槽、箭头统一改成 `C.INPUT` / `C.CARD`，不再有对比强烈的槽线 |
| `RoundedButton` | 边框色等于填充色；普通/悬停/按下/强调只差明度，不再外面套一圈线 |
| `NavButton` | 未选中项不描边；选中项保留主色填充，悬停只提亮 |
| `tk.Text`（运行日志） | 底色从 `CARD_DEEP` 改成 `C.CARD`，去掉 1px 高亮边，日志直接浮在页面上 |
| `TProgressbar` | 槽从 `CARD_DEEP` 改 `C.INPUT`，不再是一条黑槽 |

### 背景图 / 动图

`ambient_background(size, frame)` 优先用 `app.bgImage`：按 cover 比例裁满窗口，再盖一层
`app.bgDim`（10~90%，默认 30%）的底色，保证上面的字还看得清。这个百分比是**压暗量**，
越大底图越暗，60 以上基本就把图盖住了，设置页滑杆旁写了这句。

卡片不再画一块死色：`GlassFrame` 从底图按自己的绝对坐标裁一块垫底，卡片本体再压上去，
不透明度由 `theme.surface_alpha()` 给：有背景图 118/255，没背景图 200/255。
所以背景有云、有渐变时，面板四周和分区间隙里能看到底图，边缘一圈仍是完整的底色。

这里有一条 Tk 的硬边界：Tk 没有逐控件 alpha，`Frame` / `LabelFrame` / `Treeview` / `Text`
都必须画实色背景，所以页面上那层 ttk 容器是压不透明的——底图只能从面板缝、侧栏边、状态栏
这些留白处透出来，做不到网页那种内容区整体透明。要更像「一张图打底」，得把页面拆成窄卡片 + 大留白，
那是另一轮布局重构。

GIF 逐帧播放，帧间隔取文件自带 duration（夹在 140~400ms），窗口最小化时不排下一帧。
视频背景做不到：Tk 只认静态位图和 GIF，硬塞 mp4 要外挂解码窗口，代价比收益大。

### 应用图标与署名

`assets\app_256.png` 与 `assets\app.ico` 由 `tools\make_app_icon.py` 生成（Pillow 画圆角箱体 +
主色提手/锁扣，透明底，1024 超采样后缩到 256 与 ico 的 7 个尺寸）。旧图标是深蓝方块 +「AI生成」
水印，压在深色标题栏上会多出一块方块。箱体外圈加了一道深藏青描边（宽度按 512 基准算），
所以在浅色任务栏上也能认出来，不会变成一块白。

标题栏副标题只显示版本号（`v3.0`），工具名是「WildCode 系统优化工具」；设置页底部留「出品：WildCode · wildcode.cn」。
改图标后重跑 `python tools\make_app_icon.py` 即可再生成两件。

### 设置页

第七个导航项「设置」，三块面板，整页可滚动：

| 面板 | 内容 |
| --- | --- |
| 外观 | 四套主题色块、自定义主色（取色器）、恢复跟随主题、背景图选择/清除、背景压暗滑杆（自绘，圆角轨道 + 拖柄，旁注「越大越暗」）、缩略图预览；改动即时生效，没有重启按钮 |
| 更新 | 当前版本与安装/便携标识、更新源、打开发布页、自动检查开关与间隔、上次检查时间、立即检查、发布说明、进度条、下载并安装、跳过此版本 |
| 常规 | 开机自启（HKCU Run 项，只显示登记状态，不再贴启动命令）、关闭窗口行为（收托盘 / 直接退出 / 每次询问）、首次收托盘气泡提示、托盘 CPU/内存显示、缓存目录（显示 / 更改 / 恢复默认 / 打开）、配置目录、出品署名 |

`app` 段新增字段（`modules\settings.py` 的 `_defaults()` 是白名单，不加进去会被 `load_config()` 丢掉）：

| 键 | 默认 | 作用 |
| --- | --- | --- |
| `theme` | `deep` | 主题 id：deep / graphite / pine / clay |
| `accent` | 空 | 自定义主色；空表示跟随主题 |
| `bgImage` | 空 | 背景图绝对路径；文件不存在按没设处理 |
| `bgDim` | 30 | 背景压暗百分比（越大越暗，60 以上基本盖住底图） |
| `closeAction` | `tray` | `tray` 收托盘 / `quit` 直接退出 / `ask` 每次询问 |
| `hideHint` | true | 第一次收托盘是否弹气泡 |
| `trayMetrics` | true | 托盘图标是否显示 CPU/内存 |
| `cacheDir` | 空 | 缓存根目录；空表示软件目录下的 `cache`（不可写时退回 `%LOCALAPPDATA%\WildCodeToolbox\cache`） |

关闭行为由 `webui\app.py` 的 `Api.close()` 统一处理：读 `app.closeAction`，`tray` 就 `ShowWindow(SW_HIDE)`
收进托盘并弹一句提示；`quit` 就发 `WM_CLOSE`，1 秒后 `os._exit(0)` 兜底——pywebview 有时把窗口关了
却不返回 `webview.start()`，进程会挂在后台（hwnd 已是 0、CPU 0）。`ask` 目前按 `tray` 处理，见 8.12「还没做的」。
原来的独立更新窗口 `gui\update_dialog.py` 已删除，逻辑并入设置页；标题栏只留「刷新 (F5)」。

### 组件卡的两个 bug（v3.0 一并修）

1. `_build_list` 里 `span` 只在主卡分支赋值，后续卡片沿用了上一轮的 `2`，项目便签和 Steam 加速被拉成整行，
   右半边压在右卡下面，开关跟着被盖掉。`else` 分支补 `span = 1` 后五张卡各就各位。
2. 卡片行高写死 150，`1020×660` 最小窗口下第三行被内容区裁掉。改为 `_fit_rows()` 跟着列表高度算行高
   （108~150 之间），矮窗自动压紧，不再需要滚动条。

自检：`python tools\verify\smoke_设置页.py`（调色板分层、三块面板成形、主题/关闭行为落盘、背景图缩略、
更新结果态与按钮开关；结束时还原 config.json）。

## 8.11 改名、即时换肤、缓存与安装包（v3.0 收尾）

### 名字

界面名统一为「WildCode 系统优化工具」：`modules\appinfo.py` 的 `APP_TITLE`、`tools\version_info.txt`
的 ProductName、`tools\installer\WinToolbox.iss` 的 `MyAppName` 都改了。标题栏副标题只剩版本号。

可执行文件名仍是 `WinToolbox.exe`：更新源资产名、安装包输出名 `WinToolbox-Setup-<版本>.exe`、
AppId 都挂在它上面，改文件名会连带改发布流程，这一轮没动。

### 换外观（v3.1 起）

新壳里换主题就是改 CSS 变量：`app.js` 的 `applyLook(theme, accent)` 把配色写进 `:root` 的
`--bg` / `--card` / `--accent` 这一组变量，页面当场变色，不重建 DOM，也不重启进程。
背景图与压暗走 `bg_set`：后端按当前窗口尺寸把图 cover 裁成 `_bg.jpg`，前端换一次 `url()`；
拖压暗滑杆只改 `--bg-dim` 一个变量。

v3.0 那套 Tk 版的「原地重建」（存 page key → dispose 各页 → 重搭标题栏/导航/内容区）随 `main_window.py`
一起删了；它的问题（窗口闪一下、滚动位置和筛选条件全丢）也跟着没了。

### 缓存

磁盘上的缓存有三类：更新包下载（`cache\updates`）、打包版插件解压副本（`cache\plugins`）、
加速器的 IP 缓存与 hosts 备份（`cache\accel`）。图标缓存只在内存里（`modules\icon_extract.py`，
上限 600 条，退出即清），不占盘。

CA 根证书和私钥不放在缓存目录，固定在 `%APPDATA%\WildCodeToolbox\ca`：证书已经装进系统信任区，
跟着缓存目录搬会导致卸载/重装对不上。

缓存根目录默认是软件目录下的 `cache`（安装目录不可写时退回 `%LOCALAPPDATA%\WildCodeToolbox\cache`），
配置项 `app.cacheDir`，设置页常规块能看路径、改目录、恢复默认、直接打开；文件搜索的「索引设置」里也能直接改缓存目录，
现有 `index.cache` 会跟着搬到新目录。改成别的盘只影响新下载与后续缓存，旧目录里的残留要自己清。

配置目录从 `%APPDATA%\WinToolbox` 迁到 `%APPDATA%\WildCodeToolbox`：模块导入时若新目录没有 config.json，
就从旧目录复制一份，旧目录保留不动。

### 安装包与签名

PyInstaller 打出来的 `WinToolbox.exe` 自带 Python 运行时，目标机器不用装 Python，也不用命令行启动；
源码运行时才会显示「pythonw + main.py」那种启动命令，那个显示已经从设置页去掉。

安装包由 `tools\build_installer.py` 调 Inno Setup 6 生成（本机 ISCC 在
`%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe`），产物 `dist\WinToolbox-Setup-<版本>.exe`。

签名用的是本机自签的开发证书（`CN=WildCode, O=WildCode, C=CN`，在 `Cert:\CurrentUser\My`，
公钥导出到 `dist\WildCode-Dev-CodeSigning.cer`），三个产物都盖了 SHA256 + DigiCert 时间戳。
自签证书不在受信任根里，`Get-AuthenticodeSignature` 返回 UnknownError，SmartScreen 照样会提示
「未知发布者」。要消掉提示只有买 OV/EV 代码签名证书，把 pfx 装进证书库后重签一遍，签名流程本身已验证可用。

## 8.12 换界面外壳：pywebview + WebView2（v3.1）

### 为什么换

8.10 末尾写的那个边界是真的挡路：Tk 的 `Frame` / `LabelFrame` / `Treeview` / `Text` 必须画实色背景，
没有逐控件 alpha，所以背景照片只能从面板缝里露一点，内容区永远是一块压上去的板子。试过把每层垫一张
从底图裁下来的 `PhotoImage`，连滚动、重排、切页都要重算，效果还是一层层色块。

这一版把界面整个搬到 WebView2：窗口、标题栏、页面都是 HTML/CSS，背景图直接铺在页面底层，
卡片用半透明底 + `backdrop-filter`，照片能真透上来。Python 只做数据和动作，界面不参与。

### 分工

| 层 | 是什么 | 在哪 |
| --- | --- | --- |
| 窗口 | pywebview 6.2.1（Windows 上走 WebView2 + pythonnet/clr） | `webui\app.py` 的 `main()` |
| 页面 | 静态 HTML/CSS/JS，无框架无构建 | `webui\index.html`、`webui\assets\` |
| 数据 | 本机 HTTP 服务，标准库 `ThreadingTCPServer` 子类 | `webui\app.py` 的 `_QuietHandler` / `serve_webui` |
| 业务 | 原有 `modules\` 原样复用，一行没改 | `modules\` |

页面和后端之间没有 `js_api`、没有 `evaluate_js`，只有一条 HTTP：

```
POST /rpc/<方法名>   body: JSON 数组（就是参数列表）
→ {"ok": true, "data": ...}  或  {"ok": false, "error": "..."}
```

`RPC_METHODS` 是白名单（约 40 个），`do_POST` 里按名字 `getattr` 派发，没在白名单里的一律 404。
服务只绑 `127.0.0.1`，端口默认 8765，被占就往后找，实际地址写在运行期目录的 `_port.txt`。

### 七个踩过的坑（都已在代码里修掉）

| 症状 | 根因 | 修法 |
| --- | --- | --- |
| 所有 RPC 30 秒超时，页面全空 | 用了 `js_api=api`：pywebview 会递归遍历 Api 对象生成 JS 代理，而 `Api.window` 指回 WebView，钻进 `window.native.*` 无限递归，线程攥着 GIL 不放，同进程的 HTTP 线程全被饿死 | 去掉 `js_api`，全部走 HTTP |
| 两个实例都"启动成功"但页面连不上 | Windows 的 `SO_REUSEADDR` 允许两个进程绑同一端口，先绑的那个收不到连接 | `_Bind` 里 `allow_reuse_address = os.name != "nt"`，绑之前用 `connect_ex` 预探测端口 |
| 表格横向溢出，右侧列被切 | `table-layout: auto` 下固定 px 列宽只会把表撑宽 | `table-layout: fixed` + 百分比列宽 + `.table-wrap` 隐藏横向滚动 |
| 设置页两块面板叠在一起 | `.page-body` 是 flex 容器，子项被 `flex-shrink` 压扁，高度塌成 0 后互相覆盖 | `.page-body > * { flex: 0 0 auto }`，只让 `.split` 吃剩余高度；设置页改两列 grid |
| 拖标题栏窗口不动 | `-webkit-app-region: drag` 在 WebView2 + pywebview 无边框窗口里不生效 | 自己算：按住标题栏时记下鼠标与窗口位置，`SetWindowPos` 跟随 |
| 托盘点了没反应 | `pystray` 的菜单回调在它自己的线程里，直接操作 Tk/窗口会跨线程 | `TrayIcon` 加可选 `dispatcher`，外壳传 `lambda cb: cb()`，源码 Tk 版仍走 `root.after` |
| 点关闭后窗口没了、进程还在 | 发 `WM_CLOSE` 后 pywebview 有时不返回 `webview.start()`，主线程停在收尾，`tray.stop()` 也等不到 | `close` 里加 1 秒兜底 `os._exit(0)`；实测 3.5 秒内退干净、退出码 0 |

### 运行期文件放哪

源码运行时文件在项目里，打包后程序目录是只读的（`Program Files`），所以这些东西统一挪到
`%APPDATA%\WildCodeToolbox\shell`：`_bg.jpg`（背景图裁好的副本）、`_bg.stamp`、`_port.txt`、
`_serve_err.txt`、`_tray.txt`。目录不可写时退到 `%TEMP%\WinToolboxShell`。

### 单实例与唤起

`main.py` 先 `SingleInstance().acquire(timeout=0)`（互斥量 `Local\WildCodeToolbox.SingleInstance.Mutex`）。
拿不到互斥体就 `poke_existing()`：置位命名事件 `…SingleInstance.Activate`，外壳里的 `watch()` 线程收到后
`show_window()` 把主窗（哪怕正藏在托盘）亮出来并提最前，再置位回执事件 `…SingleInstance.Ack`，
发起方拿到回执立刻退出；等不到回执（对面正在退出交接，比如设置页「重启」）才退回 `acquire(8.0)` 等互斥体释放。
实在找不到再弹 Win32 `MessageBoxW` 说"已经在运行"。

### 窗口按钮失灵：FindWindowW 撞上 Win11 的影子窗

Win11 的 Shell 会为任务栏 / Alt-Tab 的窗口标签建一个同名的 `Windows.Internal.Shell.TabProxyWindow`
（归 explorer.exe）。`FindWindowW(None, 标题)` 按 Z 序先撞上它，最小化 / 最大化 / 关闭 / 拖动 / 托盘显示
全发给了那层影子窗，主窗口一点反应没有（实测返回的 hwnd 属于 explorer.exe，136×39）。
统一改走 `modules/main_window.py`：本进程、顶层、类名 `WindowsForms10.` 的窗口才算数，不要求可见
（收进托盘 SW_HIDE 时也要能找到）；跨进程唤起才按标题找，同样只认 WindowsForms 窗体。

### 托盘

删掉 `gui\main_window.py` 之后，低空间预警原来靠主窗口 `after()` 弹的通知会静默。补的办法是
`webui\app.py` 里起一个 `TrayIcon`（复用 `modules\tray.py`），菜单四项：显示/隐藏、清内存、退出、
开机自启勾选。`pystray` 起不来时写 `_tray.txt` 记 `started=False`，不拦主流程。

### 删掉了什么

`gui\` 下只服务 Tk 主窗的十个文件已删：`main_window.py`、`tab_memory.py`、`tab_disk.py`、
`tab_process.py`、`tab_uninstall.py`、`tab_startup.py`、`tab_settings.py`、`frameless.py`、
`window_controls.py`、`row_pool.py`。备份在本地备份包 `WinToolbox_tk_20261203.zip`。

留在 `gui\` 的是插件小窗那一套：`theme.py`（插件界面配色）、`widgets.py`、`base.py`、
`toggle_switch.py`、`plugin_page.py`、`single_app.py`（`--app <id>`）、`shelf.py`、`shred_window.py`、
`tab_shredder.py`、`shelf` 相关。`WinToolbox.exe --app shelf` 这类单组件窗口仍是 Tk，还没搬。

### 还没做的

- 组件后台实例（`SpaceMonitor` / `ShelfManager` / `NetAccelManager`）都没搬进新壳：它们挂在 Tk 的
  `root.after` 上，新壳没有主循环，所以组件中心的"已启用"描述的是配置，不代表定时任务在跑。
  详情页里便签刷新/导出、证书模式的测速与监听都不可用，页面里直接写明；
- 页面是静态文件，换主题靠 `config.json` 的 `theme`/`accent` 生成 CSS 变量，改完要刷新页面才生效（不重启进程）；
- 打包体积涨了：目录版 87 MB、单文件 38 MB、安装包 28 MB（旧版分别是 82 / 35 / 25 MB），多出来的是 WebView2 的 Python 绑定和 bottle/proxy_tools。

### 改这部分代码前要知道的

改后端看 `webui\app.py` 里的 `Api`、`RPC_METHODS`、`_QuietHandler.do_GET/do_POST`、`TitleDrag`、`start_tray`；
改前端看 `webui\index.html`、`assets\app.js`、`assets\app.css`、`assets\pages\<页>.js`。
打包时 `tools\build_exe.py` 会带 `--add-data webui;webui` 和 pywebview 的 hidden-import，
并且显式排掉 PyQt/PySide/GTK/CEF——用 `--collect-submodules webview` 会把 Qt 拖进来，包直接涨到几百 MB。

## 8.13 动图背景、组件配置页、三产物签名（v3.2）

### 动图背景为什么只动一帧

`webui\app.py` 旧逻辑对所有背景图一律 `Image.open(src).convert("RGB")` → `thumbnail` → 存 `_bg.jpg`，
GIF / WebP 的多帧在这个过程中被压成第一帧，页面里拿到的是张静态 JPEG。前端只认 `url("_bg.jpg")`，
MIME 也写死 `image/jpeg`。

改成两条路：

| 源文件 | 落什么 | 怎么落 |
| --- | --- | --- |
| GIF | `_bg.gif` | `copyfile` 原样复制，帧和 duration 不动 |
| WebP / PNG / JPG 且多帧 | `_bg.gif` | `_animated_to_gif()`：RGBA 合成到 `#0b0e13` 底、长边缩到 1920、`Image.ADAPTIVE` 256 色、`disposal=2`，保留 duration 与 loop |
| 静态图 | `_bg.jpg` | 仍走原来的 thumbnail + JPEG 84 |

`BG_MAX_FRAMES=90` 是帧数上限，超了只取前 90 帧——一张背景图不值得为几百帧付出解码开销。
清理按 `BG_STALE_EXTS`（gif/jpg/webp/png）全扫，换图不会留下旧的 `_bg.webp`。

**动 WebP 在 WebView2 的 CSS 背景里只出首帧**，这条是实测出来的：`_bg.webp` 17208 字节、`GET` 返回
`image/webp`，连抓四帧差异只有 186~313 像素，等于静止。所以所有动图统一转 GIF，不赌 WebP。
实测数据：GIF 源落在 `_bg.gif` 6436 字节，四帧差异 `[771047, 0, 761411]`；WebP 源转出来的 `_bg.gif`
13912 字节，三帧抽样像素 `(190,57,43)` / `(41,128,184)` / `(38,173,96)` 与源红/蓝/绿一致，色板没有偏。

### 组件「打开配置」搬进新壳

卡片点进去是 `#widget-detail`（`webui\assets\widget-detail.js`），后端三个 RPC：
`plugin_detail`（组件 + 实时状态 + 配置值）、`plugin_save`（白名单字段、按类型转、非法值回原因）、
`plugin_action`（动作分发）。四套页面对应 `statusKind`：`space` / `shelf` / `accel` / `shredder`。

能做的：读配置、改配置、`space_check` 立刻读一次最低剩余盘、`shelf_add_root` 加扫描路径、
加速器 `direct_mapping` 测速写 hosts、证书安装/卸载、`shred_open` 开粉碎小窗、右键菜单注册/移除。

不能做的（页面里写明，不假装）：便签刷新与导出、证书模式的常驻监听、`relay` 模式的测速——
这些要组件进程活着，新壳只起 HTTP + WebView2 + 托盘。

粉碎组件的开关直接反映注册表里那条右键菜单（`shell_menu.is_installed()`），启动时按配置
`apply` 一次，所以"开关 = 注册表里有没有那条 verb"，不再是配置写着 enabled 却什么都没装。

### 三产物签名

证书 `CN=WildCode, O=WildCode, C=CN`（`Cert:\CurrentUser\My`，到期 2029-12-02），signtool 在
`C:\Program Files (x86)\Windows Kits\10\bin\10.0.26100.0\x64\signtool.exe`。签名命令：

```
signtool sign /sha1 38B00A3FA9F505D2F4A3D74E10A97F5F7D460F02 /fd SHA256 ^
  /tr http://timestamp.digicert.com /td SHA256 /v dist\WinToolbox.exe
```

顺序是 onedir 里的 `WinToolbox.exe` → 单文件 `WinToolbox.exe` → 打安装包 → 签
`WinToolbox-Setup-3.2.0.0.exe`。三个都盖上了 DigiCert 时间戳（`TimeStamperCertificate` 读得到），
`Get-AuthenticodeSignature` 的 `Status` 是 `UnknownError`：签名在，根不在受信任列表。
要让它在本机显示"有效"，可以把 `dist\WildCode-Dev-CodeSigning.cer` 装进
`Cert:\CurrentUser\Root`；别的机器还是"未知发布者"，除非换 OV/EV 证书。

## 8.14 HTML 背景页、展示方式、扫描进度（v3.3）

### 背景可以直接放一个 HTML 页面

`bg_pick` 的过滤条件放宽到 `html/htm`，后端按扩展名分两路：图片照旧转 `_bg.jpg` / `_bg.gif`，
页面走 `_stage_bg_page()`——读源文件（`utf-8-sig`，能吃掉记事本存的 BOM），若文中没有 `<base`
就在 `<head>` 后插一条 `<base href="/_bgasset/">`，写到 `RUNTIME_DIR\_bg.html`。

页面里的 css、js、图片是相对路径，靠这条 base 落到新的 `/_bgasset/<相对路径>` 路由：
`_bg_page_dir()` 从配置的源文件路径取所在目录，`urllib.parse.unquote` 解路径 → `realpath` →
必须以源目录为前缀，否则 404。实测 `/_bgasset/../config.json` 与 `/_bgasset/../../config.json`
都被挡在 404，`/_bgasset/bg.css` 正常 200。响应带 `Access-Control-Allow-Origin: *`，因为 iframe
用了 `sandbox="allow-scripts"`，是 opaque origin，不加这个头跨源拿不到资源。

前端是 `<iframe id="photo-html" sandbox="allow-scripts">` + `pointer-events: none`：

- 页面里的脚本能跑。实测让页面每 500ms `fetch` 一次计数接口，12 秒收到 20 次；同一份页面
  隔 0.7 秒连抓 6 帧，相邻帧差最大 30880363 像素——动画确实上屏了，不是只渲染首帧。
- 拿不到同源权限，读不到配置、碰不到外壳的 localStorage，也不会因为带了脚本就能改工具本身。
- `pointer-events: none` 让它完全不吃鼠标，卡片、按钮照常点。想做可交互的背景页得另开一个开关，
  现在没开：背景挡在最前面会把整窗交互吃掉。

`_bg.html` 与图片背景共用 `bg_url()` 的 `?v=<mtime>`，换页面不会读到旧文档。

### 展示方式：铺满 / 完整 / 平铺 / 居中

配置项 `app.bgFit`，取值 `cover` / `contain` / `tile` / `center`，`settings_set` 只认这四个。
前端 `#photo` 挂 `fit-cover` 之类的 class，四档对应：

| 档位 | background-size | repeat | 位置 |
| --- | --- | --- | --- |
| cover 铺满 | cover | no-repeat | center |
| contain 完整 | contain | no-repeat | center |
| tile 平铺 | auto | repeat | left top |
| center 居中 | auto | no-repeat | center |

同一张 200×200 的图在 1164×721 窗口里实测：cover 各采样点都是图案色，contain 左右两侧
`(16,15,14)` 是底色（图案缩到 721×721 居中），tile 整屏重复、右下角能采到白十字线，
center 只在正中一块，正好被组件卡片盖住。

选 HTML 页时这四档置灰，下面补一句"HTML 背景按页面自己铺满，这几档只对图片生效"——页面
有自己的布局，硬套 contain 会把它缩成中间一小块。

踩过一个坑：`applyBackground` 里先设 `backgroundImage` 再执行 `photo.style.background = ''`，
后者是 shorthand，会把刚设的图片清掉，表现是四档全黑。顺序改成先清 shorthand 再设 image。

### 垃圾清理：扫描进后台，带进度、分组和颜色

原来 `disk_scan` 是同步 RPC：11 个目录串行 `os.walk` + 每个文件一次 `os.path.getsize`，
前端 `await` 到底，整页只有一句"正在扫描"，按钮全部失灵。

改两层：

1. `modules\disk_cleaner.py` 新增 `ScanJob`：`ThreadPoolExecutor(max_workers=3)` 并发扫各目录，
   每个目标的 `status/files/size/error` 单独记，前端 300ms 轮询 `disk_scan_state`。
   `disk_scan_start` 起任务立即返回，同一时刻只留一个任务。
2. `scan_target` 换成 `os.scandir` + `DirEntry.stat(follow_symlinks=False)`：目录项的类型和大小
   在枚举时就带出来了，每个文件省一次系统调用。

本机实测（10 个目标、2297 个文件、211 MB）：

| 做法 | 耗时 |
| --- | --- |
| 旧：串行 os.walk + getsize | 6.6s |
| 新：串行 scandir | 4.4s |
| 新：三线程 scandir | 4.0s |

本机垃圾少，大头是用户临时目录 1979 个文件；缓存上万个文件的机器并发收益更明显。

界面按电脑管家的路子给：

- 顶部一条进度条 + 一行读数（`正在扫描 9/10 项 · 已累加 2297 个文件 · 211 MB · 2.8s`），
  扫完变绿，写"用时 3.4s"。
- 表格按类别分组：临时文件 / 系统更新缓存 / 日志与转储 / 浏览器缓存 / 缩略图缓存。
  组头写这类几项、已扫几项；扫完写"可清理 205 MB"（橙色）或"没有可清理的"（绿色）。
- 每行状态：排队中（灰点）、正在扫描（转圈）、有可清理项（橙点）、已干净（绿点）、读不了（红点）。
  只有"有可清理项"的行能勾。
- 扫完自动勾选有内容的项，日志里写一句"检查一遍再点清理"，避免误删。

`disk_targets` 多回一个 `category` 字段，归类在 `disk_cleaner.CATEGORY_ORDER` 里定，加新目标时
顺手填类别即可。

### 产物与发版

| 产物 | 大小 | SHA-256 |
| --- | --- | --- |
| `dist\WinToolbox.exe`（便携版） | 39949680 B | `73e0da2db54c901751dbb31eedd0fd29aeedd193bc18226235b77eea8f1ed702` |
| `dist\WinToolbox\WinToolbox.exe`（目录版） | 8809256 B | `a1fea674e2d5fd26c25a0a4a559b61a4dc3673773eaed39f3bb3b8d0acdec774` |
| `dist\WinToolbox-Setup-3.3.0.0.exe`（安装包） | 29495720 B | `ec64bcc8b8d56875c258b3f18197d54bbf426a89029ee57d27ca4c5e77caa921` |

三个产物都盖了 `CN=WildCode` 自签证书 + DigiCert 时间戳。发在
<https://github.com/KBrown102/WinToolbox/releases/tag/v3.3.0.0>，上传的是安装包与便携版，
GitHub 回读的 sha256 与本地一致。

## 8.15 视频背景带播放控制、清理过程页（v3.4）

### 背景放 mp4 / webm：不转码、不落地、走后端流

`BG_EXTS` 之外加了一组 `BG_VIDEO_EXTS = ("mp4", "webm")`。视频不复制、不转码：

- `bg_url()` 视频分支返回 `_bg.mp4?v=<源文件 mtime>`，只借文件名里的扩展名告诉后端去读源文件。
  每次启动重写一份几 MB 的视频既慢又白占盘。
- `ensure_background()` 里的缓存戳判定改成 `cached == stamp and (is_video or _bg_current())`。
  视频不做 `_bg_current()` 比对，否则 `_bg.mp4` 这个文件根本不存在，每次启动都当缓存失效重跑一遍。
  视频只做一件事：`open(source, "rb").read(1)` 确认读得到，读不到就退回无背景。
- `do_GET` 里 `_bg.mp4` / `_bg.webm` 走新加的 `_send_video()`：流式读源文件、`Accept-Ranges: bytes`、
  按 `bytes=` 的 Range 回 206 + `Content-Range`，越界回 416，64 KB 一块写。

Range 不是可选项。Chromium 播 `<video>` 几乎全走区间请求，服务端不认 Range 就只能整段下载，
拖动和续播都会卡住。

隔离实例实测（8 秒 960×540 测试片，`testsrc2` + 440 Hz 正弦音轨，1397831 B）：

| 请求 | 结果 |
| --- | --- |
| `GET /_bg.mp4` | 200，`Content-Type: video/mp4`，`Content-Length: 1397831`，`Accept-Ranges: bytes` |
| `Range: bytes=0-1023` | 206，`Content-Length: 1024`，`Content-Range: bytes 0-1023/1397831` |
| `Range: bytes=-200` | 206，`Content-Length: 200`，`Content-Range: bytes 1397631-1397830/1397831` |
| `GET /_bg.jpg`（没设图片背景时） | 404 |

### 播放控制：静音、音量、暂停存在 config 里

新增三个配置键，都放在 `settings.py` 的 `app` 默认块里——`save_app()` 只写 `if key in section`
的既有键，漏了默认值就会写不进去：

| 键 | 默认 | 含义 |
| --- | --- | --- |
| `app.bgMuted` | `True` | 首次切到视频背景时静音起播 |
| `app.bgVolume` | `40` | 0-100，越界由 `settings_set` 夹紧，非数字直接拒绝 |
| `app.bgPaused` | `False` | 记住上次是放还是停 |

起播顺序是有原因的：Chromium 的自动播放策略对带声音的 video 一律拦，对 muted 的放行。
所以 `applyVideoPrefs()` 先 `muted = true` 起播，`play()` 成功后再按用户设置去掉静音；
如果这时候 `paused` 又变成 true，说明被策略挡回来了，就退回静音继续播，并把 `bgMuted` 改回 true，
免得界面上写着"有声"实际没声。

控制入口有两个：右下角一个小浮条（只在视频背景时出现，默认 `opacity: .38`，鼠标移上去变全亮），
和设置页里的一行「视频」控件（同样是选了视频背景才出现）。两处共用 `WT.video.set()`。

浮条位置踩过一版：先放在 `bottom: 40px`，正好压在状态栏那条 `F5 刷新 · Alt+1~6 切页` 上，
两层半透明叠在一起，字糊成一团。改成 `bottom: 76px`，落在卡片区右下角，跟状态栏分开。

展示方式对视频只有「铺满」「完整」两档，平铺和居中置灰并写明原因——video 元素没有 repeat 可言。

切回图片或页面背景时，`applyBackground()` 会把 video `hidden`、`pause()`、清掉 `src`，
不让它在后台继续解码。

实测（同一台机器，窗口 1164×721）：

- 正常播放时连抓两帧，差 3 万级像素；点「暂停」后差 `[0, 0]`，画面完全不动；再点「继续」恢复播放。
- 点「取消静音」后 `settings_get` 回读 `bgMuted: False`；点滑块右端，`bgVolume` 从 40 变成 92 并落盘。
- 换成图片背景后回读：`video.hidden = true`、`paused = true`、`src = null`、浮条 `hidden = true`。
- 空跑截图对比：视频背景有浮条，图片背景没有。

### 清理也有过程页和结果页

v3.3 只给扫描做了进度。清理是同步 `disk_clean`，点下去整页卡住，完事直接弹个 toast。
v3.4 补成跟扫描同一套的做法：

- `modules\disk_cleaner.py` 新增 `CleanJob`，逐项串行删（同盘多线程删只会让磁头来回跳，
  进度也不好看），`state()` 回 `running/finished/cancelled/total/done/filesTotal/filesDone/
  deleted/failed/freed/elapsed/items`，每 50 个文件刷一次进度。
- `clean_target()` 多收一个 `cancel`（`threading.Event`）：收集文件列表每层目录查一次，
  删除循环每删一个文件前查一次，中断就 `cancelled = True` 收手，已经删掉的照实记数。
- 新 RPC `disk_clean_start` / `disk_clean_state` / `disk_clean_cancel`，同一时刻只留一个任务。
- 前端：一个全屏覆盖层两态。进行中是「正在清理，请稍候…」+ 进度条 + `已清理 x/y 项 · n 个文件 ·
  释放 · 秒` + 每项一行（排队灰点 / 清理中转圈加项内文件数 / 完成绿点 / 中断橙点 / 出错红点）+ 取消；
  完成是「完成 N 项清理，释放 X」+ 按类别分组的卡片（文件数 / 清理几项 / 释放 / 跳过）+ 完成按钮。

本机（隔离实例，假垃圾目录，扫描到 10724 个文件 / 27.4 MB）实测：

| 场景 | 结果 |
| --- | --- |
| 全量清理 | 3.9 秒，删 10665 个，跳过 59 个（占用），释放 23.6 MB |
| 中途点取消 | 1.5 秒时中断，删掉 4105 个文件 |
| 几百个文件 | 一秒内结束，过程页一闪而过 |

几百个文件时过程页确实看不到什么——这是真的快，不做假进度条拖延。上万文件时全程可见、
进度条按文件数推进、列表里那个转圈的项右边会实时写 `4451/10724 个文件`。

跳过 59 个是实测出来的真实情况：那个隔离实例的 `TEMP` 就是清理目标本身，WebView2 正占着
里面几个临时文件，删不动就计入跳过。

取消态的文案单独写过一遍。第一版取消后卡片写着「清理 0 项」、底部写着「没有跳过的文件」，
读着像失败。现在取消时卡片写「中断 1 项」，副行写 `已处理 x / 共 y 个文件`，
底部提示改成「清理已中断，删掉的文件不会回来；剩下的下次再清」。

结果卡片原来固定三列，只有一类垃圾时左边留一大片空。改成
`repeat(auto-fit, minmax(120px, 1fr))`：一类铺满整行，五类正好五列。

### 顺带修的：设置页两排面板压在一起

加「视频」这一行之后设置页露了一个 v3.3 就埋着的布局问题：`.page-body` 是固定高度的 grid，
两排面板的行高被均分成 `226.5px`，而第一排「外观」（原来叫「配色主题」）内容实际高 302px，
多出来的部分压到第二排「常规」身上——两排文字叠成一坨。

`#page-settings .page-body` 加 `grid-auto-rows: max-content`，行高按内容走，页面整体改为滚动。
实测两排行高变成 `302px / 269px`，「外观」下的视频行和「常规」的「开机自启」不再重叠。

顺手把面板标题从「配色主题」改成「外观」：里面早就不只放配色了，还有背景、展示方式、压暗、视频。

### 调试用的三个环境变量

验证界面时本机常常已经开着一份 WinToolbox，单实例互斥会让第二份直接退出、
抓到的还是旧窗口。为此加了三根调试用的环境变量，只在调试时设，正式运行不受影响：

| 变量 | 作用 |
| --- | --- |
| `WT_INSTANCE` | 换掉单实例互斥体名字，允许并行开第二份 |
| `WT_TITLE` | 换窗口标题，好让截图脚本按标题精确抓到自己那一份 |
| `WT_DIAG_JS` | 页面加载 4 秒后在这份窗口里执行一段 JS，结果写到运行目录的 `_dom.txt` |

`WT_DIAG_JS` 是这轮验证的主力：点勾选、点清理、点取消、读浮条文案，全在页面里直接调 DOM，
不再靠算窗口坐标去点。配 `%TEMP%` 指向假目录、`APPDATA` 指向隔离目录，清理测试就只删自己造的文件。

### 产物与发版

| 产物 | 大小 | SHA-256 |
| --- | --- | --- |
| `dist\WinToolbox.exe`（便携版） | 39964304 B | `7efa9f3ed219b2bf26d44efc105ab9fd1d6424f3ae62200fef786cd4ebf2b07e` |
| `dist\WinToolbox\WinToolbox.exe`（目录版） | 8815200 B | `4319f61011bc08e421b11d1de579a1b0f97c51a38b0b1d7f734d1d0c1628700b` |
| `dist\WinToolbox-Setup-3.4.0.0.exe`（安装包） | 29507944 B | `974d2f9c4659f576329fd321fe43f4047be155fafc8d330110b3bceff8821565` |

三个产物都盖了 `CN=WildCode` 自签证书 + DigiCert 时间戳，`FileVersion` 均为 `3.4.0.0`。发在
<https://github.com/KBrown102/WinToolbox/releases/tag/v3.4.0.0>，上传的是安装包与便携版。

打包版（目录版 exe）冒烟实测：`FileVersion 3.4.0.0`，`settings_get` 回 `bgKind: video` 并读到
`bgMuted/bgVolume/bgPaused`，`GET /_bg.mp4` 200 `video/mp4` 1397831 B，`Range: bytes=0-1023` 回
206 / `bytes 0-1023/1397831`，`bootstrap` 与 `disk_targets`（5 项）正常，
包内 `assets/pages/disk.js` 带 `disk-done` 与 `disk_clean_cancel`、`assets/app.js` 带 `bindBgBar`。
截图 `docs\界面审视_20261203\v34_pkg_video.png`。

## 8.16 改名为 WildCodeToolbox（v3.4.1）

产品名从 v3.0 起就是「WildCode 系统优化工具」，窗口标题、exe 产品名、开始菜单与桌面快捷方式、
控制面板卸载项都早改了，只剩文件名这一层还叫 WinToolbox。这版把文件名补齐：

| 位置 | v3.4.0.0 | v3.4.1.0 |
| --- | --- | --- |
| 便携版 | `dist\WinToolbox.exe` | `dist\WildCodeToolbox.exe` |
| 目录版 | `dist\WinToolbox\WinToolbox.exe` | `dist\WildCodeToolbox\WildCodeToolbox.exe` |
| 安装包 | `WinToolbox-Setup-3.4.0.0.exe` | `WildCodeToolbox-Setup-3.4.1.0.exe` |
| 安装目录（新装） | `Program Files\WinToolbox` | `Program Files\WildCodeToolbox` |
| 文件属性描述 | `WildCode Windows Toolbox` | `WildCode 系统优化工具` |
| 窗口标题 | `系统优化工具` | `WildCode 系统优化工具`（取 `appinfo.APP_TITLE`） |
| 右键菜单文案 | 用 WinToolbox 粉碎 | 用 WildCode 粉碎 |

**内部标识一个都没跟着改**，改了会留脏数据或断功能：

| 保留的字符串 | 改了的后果 |
| --- | --- |
| 自启注册值名 `WinToolbox` | 旧值留在 Run 键里指向不存在的 exe，每次开机弹报错 |
| 右键菜单键 `WinToolboxShred`（含 iss 里的卸载删键） | 老机器上那条菜单删不掉 |
| `Software\WinToolbox\DisabledStartup` 与被禁用启动项的搬家目录 | 用户禁用过的启动项会重新复活 |
| CA 文件名 `WinToolbox-CA.pem/.key` 与证书 CN | 等于换根证书，装过加速功能的机器要重装证书 |
| 单实例互斥体 `Local\WinToolbox.SingleInstance.Mutex` | 新旧两版能同时开，各自抢端口 |
| 更新源 `KBrown102/WinToolbox` | GitHub 仓库改名，所有下载链接跟着变 |

Inno 的 `AppId` 也没动，老安装升级时认得是同一个应用。

### 升级路径实测（本机真装了一遍）

本机原来装的是 `3.1.0.0`，装在旧安装目录。静默装
`WildCodeToolbox-Setup-3.4.1.0.exe` 之后：

- 装到**原来那个目录**（Inno 记着旧安装路径，老用户不搬家；新装用户才落到 `Program Files\WildCodeToolbox`）；
- 卸载项变成 `WildCode 系统优化工具 3.4.1.0`；
- 桌面与开始菜单快捷方式都改指新安装目录下的 `WildCodeToolbox.exe`；
- RestartManager 报告「没有正在使用我们文件的程序」，没去关别人正在跑的实例；
- 装完能起：`bootstrap` 正常、`disk_targets` 5 项、首页 `<title>` 是「WildCode 系统优化工具」。

第一次装的时候发现两个残留：改名前的 `WinToolbox.exe`（8.7 MB）和 `wintoolbox.log` 一直躺在安装目录里——
Inno 升级只按新清单覆盖，不会主动删掉改名前留下的旧文件。iss 里补了 [InstallDelete] 点名清掉这两样，
重装一遍确认目录只剩 `_internal`、`cache`、`unins000.*`、`WildCodeToolbox.exe`。

另外看到的 `is-XXXX.tmp`（4 MB）是 Inno 替换卸载程序时的临时改名文件，安装进程退出后自己删掉，
不是残留，别手删。

### 更新链路没断

`updater.pick_installer` 不是按死前缀匹配，而是给名字打分：含 `setup`/`installer` 加 2 分、
含 `wintoolbox` 加 1 分，再排掉 `portable`/`onefile`/`sha256`。改名后安装包仍拿 2 分、便携版 0 分，
所以**已经装了 3.4.0.0 的人照样能自动更新到 3.4.1.0**。提示文案里写死的 `WinToolbox-Setup-*.exe`
也改成了 `*-Setup-*.exe`。

### 产物与发版

| 产物 | 大小 | SHA-256 |
| --- | --- | --- |
| `dist\WildCodeToolbox.exe`（便携版） | 39964192 B | `b487f2e5d7d5479bad7e29dcb8305a799d5a5dfbdbd99e549407da2b9e7b3264` |
| `dist\WildCodeToolbox\WildCodeToolbox.exe`（目录版） | 8815432 B | `4ef4e2463e638ce2c3751883c206350ed8590d6d508d2e7cdb275d4334f0d217` |
| `dist\WildCodeToolbox-Setup-3.4.1.0.exe`（安装包） | 29506880 B | `a5486c7f92f80fcebe56949e7e4b1f4176f662718059b0ed6e57b9db3f206fed` |

三个都盖了 `CN=WildCode` 自签证书 + DigiCert 时间戳，`FileVersion` 3.4.1.0。发在
<https://github.com/KBrown102/WinToolbox/releases/tag/v3.4.1.0>。

> 读 8.x 早期段落时注意：那些段落里的 `WinToolbox.exe`、`dist\WinToolbox.exe`、`%APPDATA%\WinToolbox`
> 都是当时的状态。现在 exe 叫 `WildCodeToolbox.exe`，配置在 `%APPDATA%\WildCodeToolbox`（v3.0 就迁过去了）。

## 8.17 主题包、便签归位、独立配置窗对齐（v3.6）

- 主题包：`assets/themes/{clay,deep,graphite,pine}/bg.jpg` 四套配套背景插画，设置页选主题时整套套用（配色 + 背景）；生成脚本 `tools/make_theme_backgrounds.py`，回归脚本 `tools/regress_theme_pack.py`。
- 便签：修开启开关后便签不显示、贴角位置不对的问题；配置页右上角与组件页加恢复默认位置入口。
- 独立配置窗（`shelf` / `space_watch` / `shredder`）：页面底与卡片底分层，去掉半截亮框与根窗口白边；输入框、按钮、开关、滚动条明度对齐主程序；新增自绘 `gui/check_box.py` 与 `gui/form_ui.py` 卡片骨架。细节见 `docs/Tk配置窗美化对齐_20261219.md`。

### 产物与发版

| 产物 | 大小 | SHA-256 |
| --- | --- | --- |
| `dist\WildCodeToolbox.exe`（便携版） | 40086392 B | `de906e9c0d09006209d91532c7182248bd9f86a121864ff9524909d19aec3b2e` |
| `dist\WildCodeToolbox\WildCodeToolbox.exe`（目录版） | 8826728 B | `350821747c40f0a408de11ad2c0fa0da3919401d4f0f7337a0ee405360a65463` |
| `dist\WildCodeToolbox-Setup-3.6.0.0.exe`（安装包） | 29602840 B | `ca17999b5f216c6324e18d8846c8423aca6d4eeb658298404770cd62e4d69683` |

三个都盖了 `CN=WildCode` 自签证书 + DigiCert 时间戳，`FileVersion` 3.6.0.0。发在
<https://github.com/KBrown102/wildcode-toolbox/releases/tag/v3.6.0.0>。

## 8.18 文件站组件（v3.7，合并局域网同步）

使用与配置说明：[plugins/file_station/CONFIG.md](plugins/file_station/CONFIG.md)（组件详情页顶部「配置说明」按钮也指向这里）。

把 `工作台\局域网同步`、`工作台\文件站` 两套独立程序合进工具箱组件中心，只保留一张「文件站」卡（副标题口径：手机与电脑互传），
不再依赖外部目录和 Tk 面板。

- 插件：`plugins\file_station`（fstation 包 + web）。一个 HTTP 服务同时提供整机文件浏览和手机上传。
  服务跑在 WebView2 外壳进程里（守护线程），设置项存 `config.json` 的 `file_station` 段，
  数据库、缩略图、上传临时分片和日志放 `%APPDATA%\WildCodeToolbox\data\file_station`，不写程序安装目录。
- 默认端口 **8898**（沿用旧文件站端口，避开旧程序占着的 8787 / 8899）；数据目录独立，不动旧目录里的文件。
  旧的 `lan_sync` / `file_station` 配置和上传历史会在首次加载时迁移到统一配置（v2）。
- 访问口径：
  - 打开「整机浏览」后，手机首页可直接进入「电脑磁盘」浏览各盘文件：预览、下载、新建文件夹；
    共享文件夹作为快捷入口保留，可逐个设为「只读」或「可上传」。
  - 写入只允许「默认上传位置」和设为「可上传」的共享文件夹（及其子目录）；
    整机只读，新建文件夹仅限整机模式下已有目录。
  - 访问码局域网和外网共用（4–12 位字母或数字）；开启整机浏览时访问码必填，留空会自动生成 6 位数字码。
- 手机上传：首页「上传到电脑」或多选文件后按 4MB 分片 PUT，支持断点重试、SHA-256 校验、
  相同内容自动跳过、同名不覆盖（生成 ` (1)`）、上传历史；默认保存到「图片\手机相册」。
- 详情页（WebView2）：
  - 顶部状态条 + 本机/局域网地址、浏览范围、外网入口、二维码（按当前局域网 IP 实时生成）；
  - 服务与访问：监听端口、访问码、整机浏览开关、防火墙按钮、启动/停止、在浏览器打开手机端页面；
  - 共享文件夹：增删（带缩略图和项目数）、「只读 / 可上传」切换；
  - 默认上传位置：更换文件夹、打开文件夹；最近上传记录；
  - 外网访问：`remoteEnabled` 开关、对外地址、隧道名、cloudflared 路径、配置目录；
    「导入现有外网配置…」选旧程序的 `remote` 目录后，只把 cloudflared 配置与凭据复制到
    `%APPDATA%\WildCodeToolbox\data\tunnels\file_station\cloudflared`，cloudflared.exe 记录原路径，不把凭据或 56MB 二进制放进仓库/安装包。
- 隧道由 `modules\tunnel_runner.py` 管理：启动时生成 `config.toolbox.yml` 把回源端口改成本组件当前端口，
  轮询日志出现 `Registered tunnel connection` 才报成功；退出工具箱时一并停掉隧道。
- 已知限制：旧文件站（8899）和它的守护任务还在跑时，同一条 Cloudflare 隧道不要两边同时启动（同一隧道指两个端口会互相打架）；本地验证没问题后，停用旧守护任务再在工具箱里启动隧道。

### 产物

| 产物 | 大小 | SHA-256 |
| --- | --- | --- |
| `dist\WildCodeToolbox.exe`（便携版） | 41273856 B | `208b7112a162baacac120490abdb25990759aeaece33991086c5e2fd51878969` |
| `dist\WildCodeToolbox\WildCodeToolbox.exe`（目录版） | 8849544 B | `19f3a7f1d3445664d0ca27af5fc234d9df5b5d098bba749ba09d8913ea979d6f` |
| `dist\WildCodeToolbox-Setup-3.7.0.0.exe`（安装包） | 30494432 B | `2a623d48d74b8aed587adc4fecc323b1ff25f24279f8bca152bf5bed9cc75a55` |

三个都盖了 `CN=WildCode` 签名，`FileVersion` 3.7.0.0。

发布前已做隐私清理：产物与源码不含本机路径、个人域名和运行期配置；文件站 manifest 的默认 `publicUrl` 为空，外网地址由用户填写或从旧配置导入。组件详情页顶部「配置说明」按钮指向 `plugins/file_station/CONFIG.md`。

## 8.19 文件夹组件与窗口按钮修复（v3.8）

使用说明：[plugins/folder/README.md](plugins/folder/README.md)（组件详情页顶部「配置说明」按钮也指向这里）。

- 文件夹组件：`plugins\folder`，组件中心第 7 张卡，无开关（`alwaysOn`、`webApp`），按钮「打开」直达文件夹页。
  三栏：左边盘符 / 常用位置 / 书签，中间多标签目录列表（排序、筛选、后退前进、面包屑、`Ctrl+L` 路径输入），
  右边原地预览（图片、文本、PDF、音视频、zip/tar/tar.gz 前 400 条、exe/dll 图标、二进制卡片）。
  只读 + 新建文件夹 + 复制路径；「打开」「在资源管理器中显示」交回系统。预览走 `/folder_raw` 回源地址，
  token 校验、Range/206、`text/html`/`image/svg+xml` 加 CSP sandbox。
- 独立窗口：`WildCodeToolbox.exe --app folder`（`gui\web_single.py` + `webui\app.py` 的 `solo_app`），
  标题「文件夹 · WildCode 工具箱」，品牌位「WildCode 文件夹」，底部「文件夹 · 独立组件 · WildCode 工具箱」。
- 窗口按钮失灵修复：Win11 的 Shell 会为窗口标签建一个与主窗同名的 `Windows.Internal.Shell.TabProxyWindow`（归 explorer.exe）。
  原来按标题 `FindWindowW(None, 标题)` 取句柄会撞上它，最小化 / 最大化 / 关闭 / 拖动 / 托盘显示全部发给影子窗。
  统一改走 `modules\main_window.py`（本进程 + 顶层 + `WindowsForms10.` 类名，不要求可见）。
- 单例唤起：外壳增加 `watch()` 监听唤起事件并回执，`poke_existing()` 等到回执立刻退出；
  重复启动约 0.5 秒把托盘里的窗口叫回来，原来要干等 8 秒且没人接。

### 产物

| 产物 | 大小 | SHA-256 |
| --- | --- | --- |
| `dist\WildCodeToolbox.exe`（便携版） | 41311440 B | `aed740d22f921298ae7c19ea6bd4d80e267c81921da8f7fcee735a565495ecb2` |
| `dist\WildCodeToolbox\WildCodeToolbox.exe`（目录版） | 8861304 B | `d267043d1683bc2447e4c8da79f7a0de2e885c69dbb2869f8d891599ac93ba65` |
| `dist\WildCodeToolbox-Setup-3.8.0.0.exe`（安装包） | 30527896 B | `e3b52ecb2e5dff33c4c1004d636a7bb5367cc387cd4051b93e4dc13e6de10f5a` |

三个都盖了 `CN=WildCode` 签名，`FileVersion` 3.8.0.0。发布前检查过源码与产物：不含本机路径、个人域名、运行期配置和调试截图（`_tmp/`、`docs/` 已在 `.gitignore`）。

发布地址：<https://github.com/KBrown102/wildcode-toolbox/releases/tag/v3.8.0.0>。

## 8.20 文件搜索组件、托盘小组件菜单、首页顺序与界面重排（v3.9）

使用说明：[plugins/file_search/README.md](plugins/file_search/README.md)（搜索页右上角「配置说明」按钮指向 GitHub 上的这份文档）。

- 文件搜索（`plugins\file_search`，第 8 张卡，`alwaysOn` + `webApp` + `standalone`）：
  - 索引：**默认只索引系统盘**，其余固定盘在设置抽屉里按需勾选（五个盘全扫实测 745 万条、约 2.1 GB 内存，所以不再默认全扫）；条目超过 300 万条会停止并提示缩小范围。扫固定磁盘（`GetDriveTypeW == DRIVE_FIXED`），默认跳过每个盘根下的 `$Recycle.Bin`、`System Volume Information`、`Config.Msi`、`$WinREAgent`、`Windows\WinSxS` 和用户在设置抽屉里排除的目录；默认不显示带隐藏 / 系统属性的条目。
    内存里存两份路径缓冲（原始大小写 + 小写，查询直接扫小写那份），外加偏移 / 大小 / 修改时间 / 标志数组。实测 `C:\` 全盘 125 万条首次扫描 44 秒、进程峰值 361 MB、缓存 340 MB；子目录量少的盘快得多。扫描在后台线程进行，期间查询照常返回已索引部分，界面底部每 0.8 秒轮询一次进度，建完自动重跑当前查询。
  - 实时更新：每个盘根一个监听线程阻塞在 `ReadDirectoryChangesW`（递归、64 KB 缓冲），新增 / 删除 / 改名即时写索引（改名整目录走旧前缀墓碑 + 新子树补扫）；`MODIFIED` 不处理，结果落盘前对候选前 200 条现 `os.stat` 刷新大小和修改时间并剔除已经不存在的；事件溢出或一次变动过大（>400 条）改为整盘后台重建。
  - 缓存：跟随全局「缓存目录」设置，放在 `<缓存目录>\file_search\index.cache`，默认是软件目录下的 `cache\file_search\`（不可写时退回 `%LOCALAPPDATA%\WildCodeToolbox\cache\file_search\`）；「索引设置」里可直接更改目录、恢复默认或打开目录，改目录时现有索引文件会搬过去（首次启动也会从旧版 `%APPDATA%\WildCodeToolbox\data\file_search\index.cache` 迁移）。格式为 magic `WCFS1\n` + JSON 头 + 数组 + 路径字节，原子写入；启动时按「盘符 + 排除目录」指纹校验，匹配则直接读缓存并起监听（实测 340 MB 缓存加载约 0.1 秒），缓存文件 mtime 超过 24 小时在后台重建。只在扫描完成和正常退出时落盘，运行期不再定时整份重写；保存直接写 bytearray / array（不另拷两份路径缓冲），加载用 `readinto` 读入预分配缓冲区。
  - 查询：无通配符时用 `bytes.find` 在 C 层扫小写缓冲（按最长词驱动，其余词在行内复核），带 `*` `?` 退回字节正则；空格分词（双引号算整词）全部 AND，`*.ext` 锚定行尾，`ext:` 排除目录，`path:` 只匹配路径，`scope` 按盘符前缀锚定。候选上限 5000 条，返回前按名称 / 路径 / 大小 / 时间排序后取前 200（最大 500）。
  - 界面（`webui/assets/search-view.js` + `app.css` 末尾 `search-mode` 段）：顶部搜索框（160 ms 防抖、Enter 即搜、Esc 清空、↓ 进列表、`Ctrl+F`/`F3` 聚焦）→ 筛选条（全部 / 文件 / 文件夹、扩展名、范围下拉、排序 + 正倒序、显示隐藏）→ 四列表格（名称 / 所在位置 / 大小 / 修改时间，命中词高亮）→ 底部结果统计与索引状态 → 右侧设置抽屉（盘多选、排除目录增删、索引信息与缓存大小、重建索引）。右键菜单：打开、在资源管理器中显示、复制路径；`kind` / 排序 / 显示隐藏改动即时写回配置。样式沿用文件夹组件的无外框深色块，不额外套卡片边。
  - 独立窗：`WildCodeToolbox.exe --app file_search` 走与文件夹相同的 `gui\web_single.py` + `webui\app.py` solo 外壳，标题「文件搜索 · WildCode 工具箱」，品牌位「WildCode 文件搜索」，底部「文件搜索 · 独立组件 · WildCode 工具箱」。
  - 单测：`_tmp\test_file_search.py`（临时目录充当根，不依赖真实盘符）覆盖建立索引、多词 / 通配符 / `ext:` / `path:` / 隐藏 / 分类 / 排序、监听新增·改名·修改现读·删除·目录改名子树·新目录补扫、缓存读写与指纹拒绝、排除目录。
- 托盘「小组件」分组（`webui\app.py start_tray` 里的 `build_widget_section` + `modules\tray.py` 的 `sections` / `_build_section`）：
  - 按 manifest `order` 排序（`plugins_host.plugins()` 已排好；`describe()` 不带 order 字段，别拿它排）。
  - `alwaysOn` 组件（文件夹、文件搜索）是直接项，点了调 `_open_widget_window(id)` 开独立窗口（冻结版 `exe --app <id>`，源码版 `python main.py --app <id>`）。
  - 常驻组件是子菜单：`后台低空间预警 / GitHub 加速 / Steam 商城加速 / 文件站` 提供「启用」（勾选状态即配置里的 `enabled`，点了切反）和「打开配置…」；`项目便签` 多一项「打开便签窗口」；`文件粉碎` 提供「打开粉碎窗口」和「打开配置…」（开关就是右键菜单注册）。
  - 「打开配置…」把主窗口叫出来，再用 `window.evaluate_js` 调 `window.WT.openWidget(id)`：`switchPage('widgets')` 后交给 `WTDetail.open(id)`。`app.js` 里 `openWidget` 已挂到 `window.WT`。
  - 坑：pystray 的 `MenuItem` 会数回调的位置参数个数（`co_argcount`），超过 2 个直接 `ValueError`。托盘动作统一包成 0 或 2 参函数（`safe_call` 或绑定好参数的闭包），不要写 `lambda _icon=None, _item=None, _pid=pid: ...`。
  - 排错：`modules\tray.py` 的 `TrayIcon` 现在把 `start()` 的异常记进 `last_error`，`start_tray()` 写进运行期目录的 `_tray.txt`（`started=... available=...`，失败时附 traceback）。
- 首页与导航顺序：`webui\index.html` 里「组件中心」`nav-item` 挪到导航第一位并保持默认 `on`，状态栏提示改成「Alt+1~7 切页」。为什么以组件中心做首页：主窗口里真正天天点的功能（文件站 / 文件夹 / 搜索 / 加速 / 便签）都是组件卡，卡片上进详情页或独立窗，比先点系统功能标签再找入口短一层；内存 / 垃圾 / 进程 / 卸载 / 启动项 / 设置仍在左侧按原顺序排，Alt+数字照旧对应。
- 实测记录（源码版、隔离 APPDATA）：主窗 `WT.openWidget('file_search')` 进入搜索页，`setup` 命中 686 条 / 21 ms；扩展名 `exe` 15 条；文件夹分段 83 条；设置抽屉 342 px；右键菜单三项；Esc 清空（输入框聚焦）与菜单关闭正常；1440 / 1180 / 960 三宽度无横向溢出；`--app file_search` 与 `--app folder` 独立窗无导航、品牌位带 WildCode；托盘菜单构建通过，`_tray.txt` 为 `started=True available=True`。用 120 万条合成路径基准：`notepad.exe` 查询 27 ms、常见词约 60–90 ms（优化前正则版本约 1 秒）。

- 界面重排：整窗改成一维贴边布局（52 px 标题栏 / 196 px 侧栏 / 主区 / 30 px 状态栏，去掉四块玻璃面板缝隙）；标题栏改成品牌图标 +「WildCode 工具箱」+ 完整版本号 + 管理员胶囊 + 刷新 + 窗口按钮；侧栏拆「功能导航 / 系统」两组；组件中心改两列等宽卡片，分类改小胶囊；开关、卡片、面板、按钮、输入框、指标卡、toast 全部对齐官网预览样式。文件搜索和文件夹独立窗继承同一外壳。实测 1440×900 / 1180×760 / 960×640 七个页面和两个 solo 窗无溢出、无 console 报错。

### v3.9.0.0 发版记录

| 产物 | 字节 | sha256 |
| --- | --- | --- |
| `dist\WildCodeToolbox-Setup-3.9.0.0.exe`（安装包） | 30588664 | `ecd3b006919e2dd4137a929aedccba56809278c779d4dc551ecb5bc5d5521a48` |
| `dist\WildCodeToolbox.exe`（便携版） | 41404688 | `41afa8dfb781e47598143e001bea6e9a436ebad584d4c278d4cd26ee800684dd` |
| `dist\WildCodeToolbox\WildCodeToolbox.exe`（目录版） | 8866704 | `25148a7beda6c0b4c2a9f8c2c0ab510f00da3d14003ad23a4284b08ee349d9f7` |

三个都盖了 `CN=WildCode` 签名，`FileVersion` 3.9.0.0。发布地址：<https://github.com/KBrown102/wildcode-toolbox/releases/tag/v3.9.0.0>。

## 8.21 主题配色与背景对齐壁纸（v3.10）

- 主题包由旧四套换成 WildCode 壁纸的五套：`rock` 岩灰、`sea` 暮海、`pine` 松风、`sand` 砂野、`paper` 墨笺；背景图直接取壁纸 `src/renderer/themes/assets/*.jpg`，落到 `assets/themes/<id>/bg.jpg`，旧 `deep` / `graphite` / `clay` 目录移除。
- 配色与层次对齐壁纸：补充 `panel` 面板底色，侧栏 / 标题栏 / 状态栏用面板色半透明叠加；正文改成中性灰 `#ecedef` 与 62% / 38% 二级三级文字；卡片与面板改成 3.2% / 3% 白底 + 5% 细边 + 顶部 1px 内高光；导航选中态、卡片描边、开关等强调色统一由 `--accent-rgb` 派生；主区加一层 base 36%→24% 的纵向压底，亮色背景上字仍能读清。
- 旧配置兼容：`deep → sea`、`graphite → rock`、`clay → sand`，`pine` 保留；`theme` / `themePack` / `theme://` 背景在 bootstrap、设置读取、主题套用与 Tk 插件配色里都先规整再查表，旧配置打开后自动落到对应新主题，不丢选择。
- 设置页外观区改成壁纸同款排版：外观面板通栏，五张主题卡直接用各自 `bg.jpg` 作封面（`/theme/<id>/bg.jpg`），左下角标主题名，选中描边 + 右上角圆点；强调色行改成色块 + 跟随/自定义提示；更新与常规降到下方两栏，窄窗（≤1040）自动改单列。
- 层次再压轻：卡片底 5%→3.2%、面板 4%→3%、指标卡 2.2%，边框降到 5% / 7.5%，输入框底 40%→30%，嵌套日志块从黑色半透明改成 2.2% 白；侧栏 / 标题栏 / 状态栏面板占比降到 64% / 58%，主区压底 46–34%→36–24%，背景图透出更多。
- 列表表头与选中行跟随主题：`.table thead th` 由固定深灰 `rgba(20, 23, 26, .86)` 改为 `color-mix(in srgb, var(--panel) 70%, transparent)` + 12px 模糊 + 1px 底部分隔线（比原来更轻、透出背景），`.table tbody tr.on` 由固定松风绿改为 `color-mix(in srgb, var(--accent) 16%, transparent)`；进程 / 内存 / 应用卸载 / 启动项等共用表格的列表页同步生效，五套主题实测表头底色随 `--panel` 变化。
- 验证：`tools/regress_theme_pack.py` 覆盖五套清单、`pine` / `paper` 套用、旧 `clay → sand` 兼容与非法包拒绝；源码客户端 1168×720 逐套点击截图、960×640 复测无横向溢出、无 console 报错；旧配置（视频背景 + `themePack=clay`）重启后正确显示为 `sand` 且视频背景保留。

## 8.22 垃圾清理支持回收站（v3.10）

- 垃圾清理列表新增「回收站」分组（排在第一位），`modules\disk_cleaner.py` 通过 `SHQueryRecycleBinW` 查项目数与占用大小，清空走 `SHEmptyRecycleBinW`（不弹系统确认、不显示系统进度窗、无音效），不直接遍历删除 `$Recycle.Bin`，避免留下 `$I/$R` 残元数据。
- 回收站是个人数据且清空后无法恢复，**默认不勾选**；用户在列表里手动勾选后，确认框标题改为「确认清理（含回收站）」、按钮改为「清空并清理」，正文单独增加第 4 条永久删除警告；扫描日志也会提示回收站默认未勾选。
- `disk_targets` / `ScanJob` / `CleanJob` 都带 `kind` 字段（`recycle_bin` / `dir`），`open_path("回收站")` 改走 `explorer.exe shell:RecycleBinFolder` 打开回收站。
- 验证：造一个 9 KB 测试文件送进回收站 → 扫描显示 1 项 8.8 KB 且默认未勾选 → 手动勾选只有回收站 → 确认框出现回收站警告 → 清空完成后统计归零，全程 console 无报错；测试前后回收站为空，未触碰其他真实回收站内容。

### v3.10.0.0 发版记录

| 产物 | 字节 | sha256 |
| --- | --- | --- |
| `dist\WildCodeToolbox-Setup-3.10.0.0.exe`（安装包） | 30767752 | `2e8b4be63c9c0f9e1cfd326fcbc445d44c90d7bcff0979f1fa871f90b0a119bd` |
| `dist\WildCodeToolbox.exe`（便携版） | 41573632 | `b4b0c9428cb2a6d8487ac03fff00990a08f1f37aa344afb6f9096f35491d3c75` |
| `dist\WildCodeToolbox\WildCodeToolbox.exe`（目录版） | 8871184 | `c347bac4b6d9fc66042000f149a14354cd1e3ae70234442e527b86ebbab3523d` |

三个都盖了 `CN=WildCode` 签名，`FileVersion` 3.10.0.0。目录版实测启动后 `bootstrap` 返回 `v3.10 / 3.10.0.0`，`disk_targets` 首项为「回收站」`recycle_bin`，五张主题背景 `/theme/<id>/bg.jpg` 全部 200；1168×720 垃圾清理页加载无 console 报错。发布地址：<https://github.com/KBrown102/wildcode-toolbox/releases/tag/v3.10.0.0>。

## 8.23 文件站手机端：查看壳、滑动切换与电子书（v3.11）

- **壳内查看**：手机端把原来的新页面 / 系统预览改成固定高度 `100dvh` 的查看壳：顶栏固定「← 返回 / 文件名 / 下载」，内容区在壳内滚动；图片、视频、音频、PDF（壳内 iframe）、TXT 都留在壳里，zip / docx 等浏览器不能直接预览的类型显示不支持卡片，带「下载文件」和「返回文件夹」。返回始终回到进入前的文件列表位置。
- **图片 / 视频滑动切换**：进入查看器时列出同目录同类型媒体（按文件名数字自然排序），左右两侧半透明圆形按钮和触摸左右滑动都能切换（滑动阈值 56px，横向为主且 950ms 内），底部显示 `1 / 3 · 大小 · 时间 · 左右滑动切换`；视频底部 78px 原生控制区不参与翻页，避免拖进度条误触；切走前会暂停当前视频。失败页同样带下载和返回。
- **TXT 自动续章**：对 `.txt` 同时请求 `/api/text` 与 `/api/book`。所在文件夹第一层有至少 2 个章节 TXT 时进入章节模式：工具栏显示 `第 X / N 章` 和「上一章 / 下一章」，滚动到距底部 140px 自动追加下一章，底部提示「本章完 · 继续向下看会自动接『…』」/「正在接下一章…」/「已到全书最后一章」。阅读正文用衬线字体、默认自动换行，去掉正文首行与章节标题重复的一行。非章节 TXT 仍是普通文本视图，保留等宽字体与换行开关。
- **章节排序**：`plugins/file_station/fstation/ebook.py` 的 `scan_chapters` 扫描第一层 `.txt`，排除 `readme.txt`、`说明.txt`、隐藏文件和符号链接；`chapter_sort_key` 按「楔子 / 序 / 前言 → 第 N 章（含中文数字）→ 普通文件 → 番外 / 后记」排序。`/api/list` 对章节文件夹返回同样的阅读顺序，并把 `book: {title, count, first_path, first_name}` 带回前端，前端在按名称排序时直接保留服务端顺序。
- **文件夹转 EPUB**：章节文件夹顶部显示「书名 · N 章」卡片，两个按钮：「开始阅读」直达排序后的第一章，「转成电子书」下载 `/api/ebook` 生成的标准 EPUB（`application/epub+zip`，含 EPUB3 nav 与 NCX 目录、`mimetype` 作为首个未压缩条目、正文 XML 转义与 UTF-8 / GB18030 / UTF-16 自动解码）。中文文件名用 `filename*` 下发，手机下载名如 `神雕侠侣.epub`。限制最多 1000 章、总计 64 MB、单章读取上限 8 MB。
- **接口**：`GET /api/book?folder=<id>&path=<txt或文件夹路径>` 返回章节列表与当前章索引；`GET /api/ebook?folder=<id>&path=<文件夹路径>` 生成并下载电子书；`/api/list` 响应增加 `book` 字段。
- **验证**：后端 `_tmp/test_fstation_book.py` 覆盖章节排序（楔子→第一章→第二章→第十章→第二十章→后记）、中文数字解析、`/api/list` 阅读顺序与 `book` 元数据、EPUB 解压 / XML 合法性 / `mimetype` 未压缩且第一项 / 转义 / 排除 readme / 空目录 400 / 路径穿越 400；手机视口 Playwright（390×844 触屏）覆盖电子书卡片、EPUB 下载名与 6 章目录、自动追加第二章、上 / 下一章、返回列表、图片左滑 / 右滑、视频底部控制区不误触、视频上半区左滑切换、PDF 壳内 iframe、zip 不支持卡片、普通 TXT 无章节按钮、1180 宽桌面阅读器，全部通过且 console 无报错。人工看截图后修了三处：章节文件夹按阅读顺序展示、章节正文换行并去重标题、视频左右箭头移到顶部角落避开原生控制条。

## 8.24 文件搜索缓存目录跟随全局设置（v3.13）

- **根因**：全局「缓存目录」设置（`modules/settings.py` 的 `cache_dir()`）早就存在，加速、插件、更新包都跟着走；但 `plugins/file_search/component.py` 的 `cache_path()` 把路径写死在 `%APPDATA%\WildCodeToolbox\data\file_search\index.cache`，所以在设置里把缓存目录改到软件目录后，文件搜索仍继续写 C 盘 AppData。
- **默认与跟随**：`settings.default_cache_dir()` 优先用软件目录下的 `cache`（安装目录或 `D:\Program Files\...` 不可写时自动退回 `%LOCALAPPDATA%\WildCodeToolbox\cache`）；文件搜索缓存放 `<缓存目录>\file_search\index.cache`，`last_error.txt` 也放在同一目录。`app.cacheDir` 已有显式配置时优先用配置，不可写再回默认。
- **自动迁移**：`FileSearchManager.sync_cache_location()` 在组件首次启动和每次 `apply()` 时对比缓存路径，把旧 `index.cache` 搬到新目录（跨盘用临时文件 + 原子替换，失败退回复制）；目标目录已有索引时不覆盖，只清旧文件。首次启动会把旧版 `%APPDATA%\WildCodeToolbox\data\file_search\index.cache` 一并迁走。
- **索引设置入口**：文件搜索设置抽屉「索引状态」下新增「更改目录… / 恢复默认 / 打开目录」三个按钮，继续复用全局 `app.cacheDir`；`webui/app.py` 新增 `search_cache_pick`、`search_cache_reset`、`search_cache_open` 三个动作，返回最新 `search` 状态刷新抽屉里的路径与占用。
- **卸载与忽略**：`.gitignore` 加 `/cache/`，避免源码运行生成的默认缓存进仓库；安装器 `[UninstallDelete]` 增加 `{app}\cache`，卸载时清掉默认缓存目录（用户改到别处的缓存不碰）。
- **验证**：`_tmp/test_file_search_cache_dir.py` 覆盖旧 AppData 缓存迁到新目录、换目录后现有索引跟着搬、目标已有新索引时不覆盖；临时配置下验证 `settings.cache_dir()` 默认返回仓库 `cache`、显式配置优先、清空配置回默认。源码运行 Playwright（1168×720）打开 `?widget=file_search`：抽屉显示 `缓存位置：D:\Program Files\WildCodeToolbox\cache\file_search\index.cache`、占用 387 MB，三个按钮齐全，无横向溢出、无 console 报错；本机实测旧 `%APPDATA%\WildCodeToolbox\data\file_search\index.cache`（405,486,324 字节）已迁到 D 盘软件目录缓存并删除旧文件。安装 3.13.0.0 后再次打开文件搜索：标题显示 v3.13.0.0，状态为已索引 1,387,715 项、缓存位置仍在 `D:\Program Files\WildCodeToolbox\cache\file_search\index.cache`、占用 387 MB。

## 8.25 文件站手机端上传目标与打包下载修复（v3.14）

- **上传目标**：从电脑文件夹进入上传时，前端原本通过 `upload_hint` 拿到了正确的 `target + path`，但下拉框只显示根目录名「局域网共享文件夹（默认位置）」，导致看起来像没选中当前文件夹。现在弹层标题改为「上传到当前文件夹」，下拉首项显示「当前文件夹：星怡」并默认选中，提示写明「将保存到当前文件夹：局域网共享文件夹 / 星怡」；切到其他根目录时路径清空，再切回可恢复。
- **上传完成反馈与卡住处理**：分片 PUT 加 90 秒超时 `AbortController`，超时/5xx/408/429 自动重试最多 3 次（4xx 业务错误不重试）；成功完成后自动关闭上传弹层、清空队列、刷新当前文件夹，并 toast 提示「已上传 N 个到「文件夹名」」。有失败时保留弹层显示重试按钮。
- **打包下载不离开壳**：原工具栏「打包下载当前文件夹」是裸 `<a href="/api/zip?...">`，在手机端 WorkBuddy WebView 里会直接导航到 zip 响应，进入系统黑底预览页且没有返回按钮。现在改为按钮：触屏/窄屏下点击只弹壳内对话框「打包下载「文件夹」」，说明手机直接打开压缩包会进入系统预览页，提供「复制下载链接」（粘贴到手机浏览器或电脑下载）和「取消」；桌面端仍直接触发浏览器下载。
- **验证**：`_tmp/test_fstation_upload_fix.py` 在临时共享目录 `局域网共享文件夹/星怡` 下实测：手机视口打开上传弹层标题为「上传到当前文件夹」、下拉选中「当前文件夹：星怡」、提示路径正确；通过界面选择 9 MB 文件走 4 MB 分片上传，落盘到 `星怡/测试视频.mp4` 且大小一致，弹层自动关闭、列表出现该文件、toast 为「已上传 1 个到「星怡」」；点打包按钮只出现壳内提示，不导航、不触发下载；桌面视口仍下载 `星怡.zip` 且 zip 校验通过。原有 `_tmp/test_fstation_mobile.py` 手机查看壳 / 滑动 / 阅读器 / EPUB 回归全部通过。

## 8.26 文件站手机端移除整夹打包入口（v3.15）

- **原因**：手机文件夹顶栏里「上传」只是向上的箭头图标，紧挨着的「打包下载当前文件夹」是盒子图标，两者都没有文字标签，很容易把盒子图标当成上传入口点到；点中后会当场把整个共享文件夹（约 858 MB / 507 个文件）打包推给手机，与「手机上传到电脑」的意图正好相反，还占手机内存。
- **改法**：`browseShellHtml` 在触屏/手机壳（`isTouchShell()`）下不再渲染 `#browse-zip` 打包按钮，手机端文件站顶部只剩「上传」「新建文件夹」「搜索」「刷新」；「上传」改成带文字按钮（图标 + 上传），不再靠箭头图标猜。桌面端保留整夹打包按钮，仍直接下载 zip。
- **验证**：`_tmp/test_fstation_upload_fix.py` 手机视口确认 `#browse-zip` 数量为 0、`#browse-upload` 文案为「上传」，9 MB 文件上传落盘 `星怡` 且列表刷新，弹层标题 / 当前文件夹下拉 / 保存提示正确，无下载触发；桌面视口仍能点 `#browse-zip` 下载 `星怡.zip` 且 zip 校验通过。

### v3.15.0.0 发版记录

| 产物 | 字节 | sha256 |
| --- | --- | --- |
| `dist\WildCodeToolbox-Setup-3.15.0.0.exe`（安装包） | 31582344 | `d5ab8612672245397b0a6d9835a337bf5e5cfb732c296513848197f3628ee46a` |
| `dist\WildCodeToolbox.exe`（便携版） | 42253568 | `ba3243cc49248e494c9bbf4ed8e02cd4207e416f681c63df42bc3d6aea977578` |
| `dist\WildCodeToolbox\WildCodeToolbox.exe`（目录版） | 8935536 | `1fff05ad84035a10a9bd4a03895b570d8ac74291c8fb0f5124c96c790f6d4928` |

三个都盖了 `CN=WildCode` 签名，`FileVersion` 3.15.0.0。已静默覆盖安装到 `D:\Program Files\WildCodeToolbox`。发布地址：<https://github.com/KBrown102/wildcode-toolbox/releases/tag/v3.15.0.0>。

### v3.14.0.0 发版记录

| 产物 | 字节 | sha256 |
| --- | --- | --- |
| `dist\WildCodeToolbox-Setup-3.14.0.0.exe`（安装包） | 31579896 | `8b13610a6db3d312fe2e585218158c8f8bc819d94da1b685b6dc170c6c1072b4` |
| `dist\WildCodeToolbox.exe`（便携版） | 42252312 | `27c1ca5bb6fa9aa5ee0e6cd63654b925be8f576b11cde96a8e8e385c103dbca0` |
| `dist\WildCodeToolbox\WildCodeToolbox.exe`（目录版） | 8935536 | `eb7bf8906e75dfa0ecb78c8a04559e05ecfb8745a6c035b83f0417c67906b76c` |

三个都盖了 `CN=WildCode` 签名，`FileVersion` 3.14.0.0。已静默覆盖安装到 `D:\Program Files\WildCodeToolbox`。发布地址：<https://github.com/KBrown102/wildcode-toolbox/releases/tag/v3.14.0.0>。

### v3.13.0.0 发版记录

| 产物 | 字节 | sha256 |
| --- | --- | --- |
| `dist\WildCodeToolbox-Setup-3.13.0.0.exe`（安装包） | 31580696 | `55d3d6112cadba13151e208cbfcafa45e3b2b9dcc34321bc3d9fe8797113c325` |
| `dist\WildCodeToolbox.exe`（便携版） | 42251576 | `33035d0882b7105e5ab40a2587f5630aace3b653927ffdb22c8a2d3e037d44e2` |
| `dist\WildCodeToolbox\WildCodeToolbox.exe`（目录版） | 8935536 | `5d8765f1379053a730d013ff4a3d8681f68954f58cba4e770b94531885493ac7` |

这三个都盖了 `CN=WildCode` 签名，`FileVersion` 3.13.0.0。文件搜索索引缓存改为跟随全局缓存目录，默认软件目录下的 `cache\file_search\`，旧 AppData 缓存自动迁移，索引设置里可选目录 / 恢复默认 / 打开目录。已静默覆盖安装到 `D:\Program Files\WildCodeToolbox`。发布地址：<https://github.com/KBrown102/wildcode-toolbox/releases/tag/v3.13.0.0>。

### v3.12.0.1 发版记录

| 产物 | 字节 | sha256 |
| --- | --- | --- |
| `dist\WildCodeToolbox-Setup-3.12.0.1.exe`（安装包） | 31566971 | `468c4b1ba2a747c25fb83103ab0058de539cb732f78c320904322901387dc63e` |
| `dist\WildCodeToolbox.exe`（便携版） | 42241249 | `cdfc57cd947f7547fbf8b06accfc210507345be55c238ad28c509a99ff8ea369` |
| `dist\WildCodeToolbox\WildCodeToolbox.exe`（目录版） | 8926669 | `a172bc95b4c23f493235828b31bf09b640d737510ccd0e968524be5b76f86269` |

这三个都盖了 `CN=WildCode` 签名，`FileVersion` 3.12.0.1。修复窗口左上角标题栏仍显示旧工具箱线稿的问题，标题栏改为加载 `webui/assets/app_icon.png`（与 `assets/app_256.png` 同源），和 exe 图标统一为 WildCode 黑金代码框。发布地址：<https://github.com/KBrown102/wildcode-toolbox/releases/tag/v3.12.0.1>。

### v3.11.0.0 发版记录

| 产物 | 字节 | sha256 |
| --- | --- | --- |
| `dist\WildCodeToolbox-Setup-3.11.0.0.exe`（安装包） | 30767832 | `412095902ce2ac286c94f46438ff4fb41d4300894ab2078f4cbcf840b1119fb3` |
| `dist\WildCodeToolbox.exe`（便携版） | 41584688 | `7d3f2033a7f6f55a18122765bb8504c9906979b5d70851afb3eb83ebeceb8d61` |
| `dist\WildCodeToolbox\WildCodeToolbox.exe`（目录版） | 8871184 | `9215f9c8838eff41e71cfb5eba05ba62983d4d9d4673701663b32e80e622dab2` |

三个都盖了 `CN=WildCode` 签名，`FileVersion` 3.11.0.0。目录版与安装版实测：`bootstrap` 版本 3.11.0.0，`http://127.0.0.1:8898/static/app.js` 含新的 `cleanChapterContent`，样式含视频顶部切换按钮规则；安装版覆盖安装到本机已安装目录并启动后，本机 8898 与公网入口的静态资源均返回 200 且已是新前端。发布地址：<https://github.com/KBrown102/wildcode-toolbox/releases/tag/v3.11.0.0>。

## 9. 常见问题


| 现象 | 原因与处理 |
| --- | --- |
| 双击 `run.bat` 一闪而过 | 未安装 Python 或未加入 PATH。安装 Python 时勾选 Add to PATH 后重试 |
| `ModuleNotFoundError: psutil` | 执行 `python -m pip install -r requirements.txt` |
| 提示「未生效，请以管理员身份运行」 | 该操作需要管理员权限，右键以管理员身份运行或点击右上角提权按钮 |
| 垃圾清理大量「跳过」 | 目标目录中存在正被程序占用的文件，或权限不足；关闭相关程序 / 提权后重试 |
| 无法结束某进程 | 该进程属于系统关键进程（受保护）或权限不足 |
| 卸载按钮无效 | 个别程序未在注册表登记卸载命令，可点「打开安装目录」手动处理 |
| 启动项禁用后想恢复 | 在列表中选中显示为「已禁用」的项，点击「启用/恢复」即可 |
| 双击程序没反应 | 程序已在运行（单实例）。从右下角托盘图标打开；跨权限实例请先关闭另一权限的实例 |
| 托盘图标不出现 | 未安装 `pystray`。执行 `pip install pystray` 后重启程序；程序仍可正常使用窗口模式 |
| 便签 AI 不生效 | 需在组件中心勾选「AI 介绍与完成度」并填写 API Key；接口失败会自动回退启发式并在状态栏提示 |
| 便签窗口不见了 / 打不开 | 便签只在**配置了扫描路径**后启动：组件中心 → 项目便签卡片 → 详情页添加至少一个扫描路径并保存；从主程序托盘菜单可显示/隐藏全部便签 |
| 组件中心详情页报「界面模块不存在 …\_MEIxxxx…\ui.py」 | v2.8.1 已修：插件改从 `%APPDATA%\WinToolbox\plugins` 加载，不再读临时解压目录。还看到这条说明跑的是旧版 exe；新版里该文案会补一句「关闭所有 WinToolbox 进程后重新打开即可恢复」 |
| 主窗口被桌面图标遮挡点不到 | 从托盘双击图标或重复启动即可唤起，程序会自动把窗口提到最上层；若仍被遮挡，可能是桌面图标所在的 Explorer 异常，重启资源管理器（任务管理器 → Windows 资源管理器 → 重新启动）即可恢复 |
| GitHub 加速开了一会儿还是打不开 | **直连 IP 模式**下这是 **GFW 对直连 IP 的 SNI 渐进封锁**（IP 没变，TCP 通但 TLS 被掐）：每 10 分钟自动重测换 IP，也可把刷新间隔调短或点「测速并应用」。**分片转发模式**下已加线路自愈：连不上立刻换下一个 IP、首包 2 秒无响应换线、只回半截握手的线路会被剔除，60 秒一次真实 HTTPS 探测兜底。**证书模式**下真实域名不出本机，稳定性最好——若还打不开，先确认根证书已装（详情页「根证书」一行显示「已信任」）。若仍持续失败，看详情页状态行写的失败原因（端口占用 / 上游全挂） |
| 证书模式下网页报「证书无效 / NET::ERR_CERT_AUTHORITY_INVALID」 | 根证书没装进系统信任库，或装了但没生效。点详情页「安装根证书」，在弹出的 Windows 安全警告上点「是」；装完刷新页面，个别浏览器需重启 |
| 证书模式点开就提示 443 被 FastGithub 占用 | 两者都要监听 127.0.0.1:443。按提示点「是」结束 FastGithub 进程即由本工具接管；也可以先手动退出 FastGithub 再点「应用方式」 |
| Steam 加速后社区能开、商店图片仍慢 | CDN 域名（cdn.akamai.steamstatic.com 等）解析到的 IP 可能因地区差异延迟较高，重跑「测速并应用」换更快的 IP；图片已缓存的旧标签页需刷新 |
| 提示「无法占用 127.0.0.1:443」 | 分片转发 / 证书模式都要占 443/80，通常是 FastGithub 或其它本地代理正占着这两个端口。占用者是 FastGithub 时详情页会直接点明并给接管入口；别的软件则写明占用进程名，先退出它再点「应用方式」；组件不会把域名指到死端口，hosts 保持原样 |
| 加速后想完全还原 | 在对应组件详情页点「还原 hosts（移除条目）」；或删除 hosts 中以 `# === WinToolbox:github 加速` / `# === WinToolbox:steam 加速` 开头的标记块（含 END 行），再用系统解析即可 |
| 点「检查更新」提示「没有可用的更新源」 | 正常不会出现，更新源内置在 `modules\appinfo.py` 的 `DEFAULT_UPDATE_REPO`。出现说明那份代码被改过或 profile 里的 `repo` 被写成空字符串 |
| 检查更新提示 403 / 限流 | GitHub 未登录接口限流 60 次/小时，等几分钟或换网络；填错仓库名会报 404 |
| 提示「新版本里没找到安装包」 | Release 资产里要有一份 `.exe`，名字含 `setup`/`installer`，现在叫 `WildCodeToolbox-Setup-<版本>.exe`；只有便携版时程序不知道该装哪个 |
| 点「下载并安装」后程序消失了 | 正常流程：校验通过后先退出本程序，再起安装包（`/SILENT /NORESTART /CLOSEAPPLICATIONS`），装完安装程序会把新版拉起来 |
| 改了版本号，弹窗里还是旧的 | 用 `python tools\bump_version.py x.y.z` 同步 `appinfo.py` 与 `version_info.txt`，再重新打包；只改一处不算改 |
| 装安装包提示要管理员 | 默认装到 `Program Files`，右键安装包「以管理员身份运行」；或安装时把目录改到用户可写的位置 |
| 资源管理器右键没有「用 WinToolbox 粉碎」 | 先看组件中心「文件粉碎」的开关是不是被关了（关掉会删注册表条目）；开关打开后仍没有，就点该组件详情页的「重新注册右键菜单」，或退出程序重开一次。安装版要确认装的是 2.9.2 以后 |
| 选中好几个文件右键，弹出一堆粉碎窗口 | 资源管理器对多选项是一条一条调命令。想一次碎多个，开一个窗口把文件拖进去（列表支持文件夹和批量） |
| 手机打不开文件站 / 连不上电脑 | 组件中心 → 文件站 → 详情页点「启动服务」；确认手机和电脑在同一 Wi-Fi，扫详情页二维码或输入「局域网」地址；Windows 防火墙弹窗要允许「专用网络」（或点详情页「防火墙放行」）；访问码见详情页 |
| 文件站外网入口怎么配 / 能导入旧配置吗 | 详情页「外网访问」填 `cloudflared.exe` 路径、配置目录、隧道名和对外地址；或点「导入现有外网配置…」选旧程序的 `remote` 目录，只复制隧道配置和凭据到 `%APPDATA%\WildCodeToolbox\data\tunnels\file_station\cloudflared`。同一条隧道不要让旧文件站和工具箱同时跑（见 8.18） |
| 文件夹和文件站是不是重复 | 不重复：文件夹只管本机目录浏览与预览，不开端口；文件站管手机与电脑互传和远程访问，会起本地服务 |
| 3.7 及以前右上角最小化 / 最大化 / 关闭全没反应，托盘也退不掉 | 根因是 Win11 会建一个与主窗同名的影子窗，旧版把窗口消息发给了它。3.8.0.0 已修，装新版覆盖即可（见 8.19） |
| 已经开着工具箱，再双击没反应 | 正常是单实例：3.8 起第二次启动会通过事件唤起已有窗口（包括藏在托盘里的）并提到最前；跨权限（一个普通、一个管理员）时仍按提示从托盘打开 |
| 装新版要卸载旧版吗 | 不用，直接跑新安装包覆盖即可，配置目录 `%APPDATA%\WildCodeToolbox` 保留不动 |
| 卸载后配置和便签数据还在 | 设计如此：只删程序目录，`%APPDATA%\WildCodeToolbox`（配置、插件缓存、便签、文件站数据；v3.5 前是 `%APPDATA%\WinToolbox`，首次启动自动迁移）保留。要彻底清就手动删这个目录 |

## 10. 打包：便携版 / 目录版 / 安装包

`build.bat` 锁定 Python 3.12，内部调 `tools\build_exe.py`（默认 `--mode both`），产出便携版与目录版两份。
安装包要再跑一步 `tools\build_installer.py`。

```bat
cd /d <项目目录>
python -m pip install pyinstaller
python tools\build_exe.py --mode both        :: 便携版 + 目录版
python tools\build_installer.py              :: 目录版 → 安装包（需要 Inno Setup 6）
```

| 模式 | 产物 | 用途 |
| --- | --- | --- |
| `--mode portable` | `dist\WildCodeToolbox.exe`（约 39 MB） | 单文件，发给别人直接双击跑；每次启动解压到 `%TEMP%\_MEIxxxx` |
| `--mode onedir` | `dist\WildCodeToolbox\WildCodeToolbox.exe`（目录约 87 MB） | 安装包的原料；没有临时解压目录，启动快，不怕清理软件 |
| `--mode both` | 上面两个 | 默认 |
| `tools\build_installer.py` | `dist\WildCodeToolbox-Setup-<版本>.exe`（约 29 MB） | 正式安装包，见 8.8 |

`build_installer.py` 会依次找 `%INNO_SETUP_ISCC%`、`%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe`、
`C:\Program Files (x86)\Inno Setup 6\ISCC.exe`、`C:\Program Files\Inno Setup 6\ISCC.exe`、PATH 里的 `iscc`；
没装就 `winget install --id JRSoftware.InnoSetup -e`。

打包前先关掉所有 `WildCodeToolbox` 进程，否则 PyInstaller 覆盖 `dist\WildCodeToolbox.exe` 会报
`PermissionError: [WinError 5] 拒绝访问`（托盘常驻进程不会自己退）：

```powershell
Get-Process WildCodeToolbox -ErrorAction SilentlyContinue | Stop-Process -Force
```

`--add-data "plugins;plugins"` 必须带上，否则 exe 里没有组件插件目录，组件中心会是空的。
外壳的静态页面同理：`--add-data "webui;webui"` 少一行，起窗口后页面就是白的（服务起来了但找不到 `index.html`）。
pywebview 的 Windows 后端还要补 hidden-import：`webview.platforms.edgechromium`、`clr`、`clr_loader`、
`pythonnet`、`bottle`（这几条 `tools\build_exe.py` 里已经写死），并且显式 `--exclude-module`
掉 PyQt5/PyQt6/PySide2/PySide6/qtpy/gi/cefpython3——`--collect-submodules webview` 会顺着 hook 把整套 Qt 拖进包，
体积从 87 MB 涨到几百 MB，还容易在客户机上崩。
插件目录在打包后按这个顺序找：**exe 同级的 `plugins/`（优先）** → `%APPDATA%\WinToolbox\plugins`（包内那份的缓存）→ 包内解压目录。
所以想把 exe 发给别人、只带自选组件时，在 exe 旁边放一个 `plugins` 目录即可覆盖；平时往 `%APPDATA%\WinToolbox\plugins` 丢插件也行。

**别手写 `python -m PyInstaller ...` 跳过 `tools\build_exe.py`**：插件目录是数据打包，插件里的
`from modules import space_monitor`、`from gui.shelf import ...` 静态分析扫不到，漏掉就只在冻结版报 ImportError（v2.8.1 修过一次）。

打包后的 exe 同样支持单组件模式：`WildCodeToolbox.exe --app shelf`（同一个 exe，只是窗口里只放这一个组件）。

便携版的图标等静态资源通过 `modules\paths.py` 的 `resource_path()` 定位（冻结后指向 `sys._MEIPASS` 解压目录），
日志写入 exe 同级目录，因此可放在任意路径直接运行。
也可使用仓库内的 `WinToolbox.spec`：`py -3.12 -m PyInstaller --noconfirm WinToolbox.spec`（只出便携版）。

## 11. v2.1 增强说明（相对 v2.0）

| 分类 | 内容 |
| --- | --- |
| 系统托盘 | `modules/tray.py`：图标 + 右键菜单（显示/隐藏主窗口、CPU/内存占用显示、开机自启、内存清理、退出）；托盘图标数值显示 CPU%，底部细条显示内存占用 |
| 无边框窗口 | `gui/frameless.py` + `gui/window_controls.py`：自绘标题栏按钮，接管拖动 / 最大化 / 最小化 / 边缘缩放 |
| 单实例 | `modules/single_instance.py`：命名事件互斥；重复启动唤起已有窗口；跨权限实例给出可见提示 |
| 开机自启 | `modules/autostart.py`：托盘菜单一键开关（写入/移除当前用户 Run 项） |
| 组件中心页 | 第六个标签页「组件中心」：**卡片化组件列表 + 卡片内嵌滑块开关**，开关默认关闭、开启/关闭即时保存；点击卡片进入对应组件详细配置页（页面可滚动，配置项完整可见可操作） |
| 后台低空间预警 | `modules/space_monitor.py`：常驻轮询最低剩余盘，低于阈值托盘提醒（6 小时冷却），可配置阈值与间隔 |
| 项目便签 | `gui/shelf.py` + `modules/project_scanner.py` + `modules/ai_summarize.py`：复刻 desk-shelf 卡片式项目架，见第 8 节 |
| 文件粉碎拖拽 | `gui/tab_shredder.py` + `tkinterdnd2`：支持把文件 / 文件夹直接拖进粉碎窗口添加到列表（含空格路径自动解析） |
| 窗口层级修复 | `gui/frameless.py`：启动与从托盘唤起时自动提升窗口到普通窗口最前，避免被桌面图标层遮挡 |
| GitHub 加速 | `modules/net_accel.py`：公共 DoH 双源 + 候选 IP 池 → 按域名做真实 HTTPS 请求校验 → 写入 hosts 标记块（同域名多行、首个失效落到下一行）；见 8.1 节 |
| Steam 商城加速 | `modules/net_accel.py`：同原理加速 Steam 商城 / 社区 / CDN；DoH 给空的域名（steamcommunity / steamstatic / akamaihd）用种子池 + 借用本轮已验证 IP 的第二轮兜底补齐；见 8.1 节 |
| 分片转发模式 | `net_accel.py`：域名指向 127.0.0.1，进程内**单一 RelayHub** 一次 bind 443/80（GitHub 另加 22/9418），按 SNI/Host 分派到各组件上游表；TLS 首包拆成 1 字节 + 30ms + 其余，不装证书、不做中间人 |
| 加速线路自愈 | `net_accel.py`：候选顺序重试、首包 2 秒无响应换线、半截握手剔除、成功线路提队首、全挂触发重排；60 秒真实 HTTPS 健康探测 + 10 分钟定期重排 |
| 证书模式 | `net_accel.py`：本机 CA（`%APPDATA%\WinToolbox\ca`）按域名当场签发站点证书，向上游连接不带 SNI；首包用 `MSG_PEEK` 看一眼定路由、不消费字节，服务端 TLS 直接在原 socket 上握手；详情页提供根证书安装/卸载与状态显示 |
| FastGithub 接管 | `net_accel.py`：启动时检测 443 占用进程，占用者是 FastGithub 就弹出确认框，确认后结束其进程、轮询等端口释放（≤8 秒）再重试一次 |
| 加速自动刷新 | `net_accel.py`：开启后按可配置间隔（默认 10 分钟）周期重测并轮换 hosts / 上游表；hosts 读写加全局锁，两加速器并发刷新互不覆盖 |
| 便签滚动修复 | `shelf.py`：去掉 14 条截断，项目卡片全部渲染；卡片区绑定鼠标滚轮（含全部子控件），项目再多也能滑到底 |
| 便签交互优化 | `shelf.py`：hover/按下反馈统一绑定到卡片全部子控件（划过内部不再闪烁），按下即时高亮、松开恢复 |
| 托盘合并 | `shelf.py` + `modules/tray.py`：便签不再单独占一个托盘图标，显示/隐藏、刷新、导出并入主程序托盘菜单 |
| 便签透明背景 | `gui/widgets.py` GlassFrame 增 `transparent_key`：便签圆角四角镂空透明（deskbox 同款），不再有矩形背景 |
| 便签对齐吸附 | `shelf.py` snap 重构为 x/y 独立吸附（上下左右/中心对齐），拖拽逼近时在两窗边界显示灰色半透明提示条（跟随鼠标实时移动） |
| 便签拖拽修复 | `shelf.py`：标题栏内子控件（标题文字）补绑拖拽，按在标题任意位置都能拖动窗口 |
| 悬浮提示跟随鼠标 | `shelf.py` ToolTip 改用事件屏幕坐标定位，随鼠标出现，不再固定屏幕左上角 |
| 组件插件化 | `modules/plugins_host.py` + `plugins/`：组件以插件目录挂载（v2.4 时五个，现为七个，见 3.1）；P1 由 manifest 驱动卡片与详情，P2 把界面交给插件（`ui.py` 或共享模块）并支持 `WinToolbox.exe --app <id>` 单组件独立窗口；见 8.2 节 |
| 版本资源 | `tools/version_info.txt` 升级到 2.5.0.0（v2.2 加切法自适应与真实校验；v2.3 加证书模式与 FastGithub 接管；v2.4 加组件插件化骨架；v2.5 加插件界面与单组件模式），`build.bat` 打包时写入 exe 文件版本 |

## 12. 免责声明

本工具直接操作系统内存、临时文件、进程与注册表，请在使用前确认操作对象。
「文件粉碎」不可恢复，请务必确认目标文件不再需要。因误操作造成的数据丢失需自行承担。

## 许可

本仓库源码公开可见，仅供查看、学习与评估；未经 WildCode 书面许可，不得商用、二次分发或修改后发布。详见 [LICENSE](LICENSE)。第三方组件按其自身许可证执行。
