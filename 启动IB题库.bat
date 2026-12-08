@echo off
chcp 65001 >nul
cd /d "%~dp0"

if not exist "%~dp0index.html" (
  echo [错误] 没有找到 index.html。
  echo 请把整个「IB题库」文件夹完整解压后，再双击本文件。
  echo.
  pause
  exit /b 1
)

rem 纯离线网页，直接用系统默认浏览器打开入口页，无需 Python / 本地服务器 / 联网
start "" "%~dp0index.html"
