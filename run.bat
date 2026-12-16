@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

rem 优先使用 py -3.12（依赖已验证齐全），回退系统 python
set "PYCMD="
py -3.12 -c "import tkinter" >nul 2>nul
if not errorlevel 1 set "PYCMD=py -3.12"
if not defined PYCMD (
    python -c "import tkinter" >nul 2>nul
    if not errorlevel 1 set "PYCMD=python"
)
if not defined PYCMD (
    echo [错误] 未找到可用的 Python（需要 tkinter），请安装 Python 3.10 或 3.12。
    pause
    exit /b 1
)

echo ============================================
echo   WildCode 工具箱 启动脚本
echo ============================================
echo.

echo [1/3] 检查依赖 psutil ...
%PYCMD% -c "import psutil" >nul 2>nul
if errorlevel 1 (
    echo       未安装，正在执行依赖安装 ...
    %PYCMD% -m pip install psutil
    if errorlevel 1 (
        echo [错误] 依赖安装失败，请手动执行：%PYCMD% -m pip install -r requirements.txt
        pause
        exit /b 1
    )
) else (
    echo       已安装。
)

echo [2/3] 启动程序（部分功能建议以管理员身份运行）...
echo [3/3] 关闭程序窗口即可退出。
echo.
%PYCMD% "%~dp0main.py"
if errorlevel 1 (
    echo.
    echo [提示] 程序异常退出，错误码 %errorlevel%。
    pause
)
endlocal
