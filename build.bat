@echo off
chcp 936 >nul
setlocal
cd /d "%~dp0"

rem WildCode 系统优化工具 打包脚本：锁定 Python 3.12（依赖都在该解释器下验证过）
set "PY=py -3.12"
%PY% -c "import tkinter" >nul 2>nul
if errorlevel 1 (
    echo [错误] 没找到 Python 3.12，需要 py -3.12
    pause
    exit /b 1
)

echo [1/5] 检查依赖 ...
%PY% -c "import psutil, PIL" >nul 2>nul
if errorlevel 1 (
    %PY% -m pip install psutil pillow
    if errorlevel 1 (
        echo [错误] 基础依赖安装失败
        pause
        exit /b 1
    )
)
%PY% -c "import pystray" >nul 2>nul
if errorlevel 1 (
    %PY% -m pip install pystray
    if errorlevel 1 (
        echo [错误] pystray 安装失败，托盘功能需要它
        pause
        exit /b 1
    )
)
%PY% -c "import tkinterdnd2" >nul 2>nul
if errorlevel 1 (
    %PY% -m pip install tkinterdnd2
    if errorlevel 1 (
        echo [错误] tkinterdnd2 安装失败，文件拖拽功能需要它
        pause
        exit /b 1
    )
)
%PY% -c "import webview" >nul 2>nul
if errorlevel 1 (
    %PY% -m pip install pywebview
    if errorlevel 1 (
        echo [错误] pywebview 安装失败，界面外壳需要它
        pause
        exit /b 1
    )
)
%PY% -m PyInstaller --version >nul 2>nul
if errorlevel 1 (
    %PY% -m pip install pyinstaller
    if errorlevel 1 (
        echo [错误] PyInstaller 安装失败
        pause
        exit /b 1
    )
)

echo [2/5] 清理旧实例和旧产物 ...
taskkill /f /im WildCodeToolbox.exe >nul 2>nul
if exist build rmdir /s /q build

rem 拦外部 PYTHONPATH，避免无关包干扰 PyInstaller 的依赖分析
set "PYTHONPATH="

if not exist "plugins\space_watch\manifest.json" (
    echo [错误] plugins 目录不完整，打出来组件中心会是空的
    pause
    exit /b 1
)

echo [3/5] 打包 便携版 + 目录版 ...
rem 走 tools\build_exe.py：它会自动把 modules\、gui\ 下所有模块加进 --hidden-import。
rem plugins 是数据打包，插件里的 import 静态分析扫不到，漏了冻结版会 ImportError
%PY% "tools\build_exe.py" --mode both
if errorlevel 1 (
    echo [错误] 打包失败
    pause
    exit /b 1
)

echo [4/5] 打包安装包（需要 Inno Setup 6）...
%PY% "tools\build_installer.py"
if errorlevel 1 (
    echo [提示] 安装包没打成功，多半是没装 Inno Setup 6
    echo        winget install --id JRSoftware.InnoSetup -e
    echo        便携版与目录版已经打好，上面两个 exe 可直接用
) else (
    echo [完成] 安装包在 dist 目录，名字是 WildCode-Toolbox-Setup-版本号.exe
)

echo [5/5] 打包结束
echo   便携版：dist\WildCodeToolbox.exe
echo   目录版：dist\WildCodeToolbox\WildCodeToolbox.exe
echo   配置与插件缓存：%%APPDATA%%\WildCodeToolbox
pause
endlocal