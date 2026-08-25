@echo off
chcp 65001 >nul
setlocal

echo 正在移除开机自启项...
reg delete "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v MiRefresh /f >nul 2>&1

echo 正在停止运行中的程序...
taskkill /IM "MiRefresh.exe" /F >nul 2>&1

set "TARGET=%LOCALAPPDATA%\MiRefresh"
if exist "%TARGET%\MiRefresh.exe" del /q "%TARGET%\MiRefresh.exe"

echo.
echo 已卸载。开机自启项已移除。
echo.
pause
