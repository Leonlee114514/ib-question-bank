@echo off
chcp 65001 >nul
cd /d "%~dp0"
start "IB Qbank Server" /min "%~dp0qbank\.venv\Scripts\python.exe" -m http.server 8899 --bind 127.0.0.1 --directory .
timeout /t 2 >nul
start "" "http://127.0.0.1:8899/"
