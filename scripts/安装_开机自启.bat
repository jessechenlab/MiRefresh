@echo off
chcp 65001 >nul
setlocal

:: 目标目录
set "TARGET=%LOCALAPPDATA%\MiRefresh"
if not exist "%TARGET%" mkdir "%TARGET%"

:: 复制主程序（本脚本所在目录下的 MiRefresh.exe）
set "SRC=%~dp0MiRefresh.exe"
if not exist "%SRC%" (
    echo [错误] 未找到 MiRefresh.exe，请把它和本脚本放在同一文件夹。
    pause
    exit /b 1
)
copy /y "%SRC%" "%TARGET%\MiRefresh.exe" >nul

:: 写入开机自启注册表（当前用户）
reg add "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v MiRefresh /t REG_SZ /d "\"%TARGET%\MiRefresh.exe\"" /f >nul

echo.
echo ============================================
echo   MiRefresh  安装完成
echo ============================================
echo   已复制到: %TARGET%
echo   已设置开机自启（登录后自动后台运行）
echo.
echo   功能: 插电自动切 120Hz，离电自动切 60Hz
echo   右下角托盘中可看到图标，右键可退出
echo.
echo   现在立即启动...
start "" "%TARGET%\MiRefresh.exe"
echo   启动完成。
echo.
pause
