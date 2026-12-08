@echo off
chcp 65001 >nul 2>&1
setlocal EnableExtensions
title IB 题库 · 启动器

cd /d "%~dp0"

set "PS1=%~dp0unzip-qbank.ps1"
set "ZIP1=%~dp0dist\ib-chem-student.zip"
set "ZIP2=%~dp0dist\ib-bio-student.zip"

echo.
echo   IB 题库 启动器
echo   ========================================
echo.

if not exist "%~dp0index.html" (
    if not exist "%ZIP1%" if not exist "%ZIP2%" goto NOZIP
    echo   首次启动，正在解压题库（约 1.7GB），会显示进度，请稍候...
    echo.
    if exist "%ZIP1%" powershell -NoProfile -ExecutionPolicy Bypass -File "%PS1%" -ZipPath "%ZIP1%" -DestDir "%~dp0."
    if errorlevel 1 goto FAIL
    if exist "%ZIP2%" powershell -NoProfile -ExecutionPolicy Bypass -File "%PS1%" -ZipPath "%ZIP2%" -DestDir "%~dp0."
    if errorlevel 1 goto FAIL
    echo.
    echo   解压完成。
copy /Y "%~dp0full-entry.html" "%~dp0index.html" >nul
) else (
    echo   题库已就绪，直接启动。
)

echo   正在打开题库入口页...
start "" "%~dp0index.html"
endlocal
exit /b 0

:NOZIP
echo   [错误] 在 dist\ 里找不到题库压缩包。
pause
endlocal
exit /b 1

:FAIL
echo.
echo   [错误] 解压失败，请确认压缩包完整。
pause
endlocal
exit /b 1
