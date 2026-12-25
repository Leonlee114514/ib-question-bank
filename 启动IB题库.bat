@echo off
chcp 65001 >nul
setlocal
set "ROOT=%~dp0"
set "PORT=8931"
set "PY="
if exist "%USERPROFILE%\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe" set "PY=%USERPROFILE%\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"
if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
if not defined PY if exist "C:\Python312\python.exe" set "PY=C:\Python312\python.exe"
if not defined PY for %%P in (python.exe) do if not "%%~$PATH:P"=="" set "PY=%%~$PATH:P"
if not defined PY (
  echo.
  echo 未找到 Python 3 运行环境，无法启动错题本与题库服务。
  echo 请安装 Python 3.11+，或确认 DeepSeek Harness 的 Python 运行时仍在原位。
  echo.
  pause
  exit /b 1
)

powershell -NoProfile -Command "try { $r=Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:8931/api/health' -TimeoutSec 1; if($r.Content -match 'ib-wrongbook'){exit 0}else{exit 1} } catch { exit 1 }"
if errorlevel 1 (
  start "IB Qbank Service" /min "%PY%" "%ROOT%_wrongbook\server.py"
  timeout /t 2 /nobreak >nul
)

start "" "http://127.0.0.1:8931/index.html"
endlocal
