#!/bin/bash
# IB 题库 - macOS / Linux 本地启动
# 无 Python 时直接以 file:// 打开离线题库；有 Python3 + Pillow 时顺带启动错题本服务。

cd "$(dirname "$0")" || exit 1

if [ ! -f "index.html" ]; then
  echo "[错误] 没有找到 index.html。"
  echo "请把整个「IB题库」文件夹完整解压后，再双击本文件。"
  echo
  read -r -p "按回车键退出..."
  exit 1
fi

URL="index.html"
if command -v python3 >/dev/null 2>&1 && python3 -c 'import PIL' >/dev/null 2>&1; then
  if curl -fsS --max-time 1 http://127.0.0.1:8931/api/health 2>/dev/null | grep -q 'ib-wrongbook'; then
    URL="http://127.0.0.1:8931/index.html"
  else
    nohup python3 "_wrongbook/server.py" >/dev/null 2>&1 &
    sleep 1
    URL="http://127.0.0.1:8931/index.html"
  fi
fi

echo "正在打开题库入口页..."
open "$URL"

echo "完成。浏览器里应该已经出现题库入口。"
echo "如果没有自动打开，请手动双击同目录下的 index.html。"
echo "按任意键退出。"
read -r -n 1 -s
