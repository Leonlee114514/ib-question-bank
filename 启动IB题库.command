#!/bin/bash
# IB 题库 - macOS 本地启动
# 纯离线网页，无需 Python、无需服务器、无需联网。

cd "$(dirname "$0")" || exit 1

if [ ! -f "index.html" ]; then
  echo "[错误] 没有找到 index.html。"
  echo "请把整个「IB题库」文件夹完整解压后，再双击本文件。"
  echo
  read -r -p "按回车键退出..."
  exit 1
fi

echo "正在打开题库入口页..."
open "index.html"

echo "完成。浏览器里应该已经出现题库入口。"
echo "如果没有自动打开，请手动双击同目录下的 index.html。"
echo "按任意键退出。"
read -r -n 1 -s
