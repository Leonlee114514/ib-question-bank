#!/bin/bash
# IB 题库启动器（macOS / Linux）—— 双击即可，自动解压 + 启动全科入口
cd "$(dirname "$0")" || exit 1

ZIP_DIR="./dist"
ERR=0

echo ""
echo "  IB 题库 启动器 (macOS / Linux)"
echo "  ========================================"
echo ""

if [ -f "qbank/IB_CHEM_EXPLORER_V2.html" ] && [ -f "Qbankbio/IB_BIO_EXPLORER_V2.html" ]; then
  echo "  题库已就绪，直接启动。"
else
  echo "  首次启动，正在解压题库（约 1.7GB），会显示进度，请稍候..."
  echo ""
  for zip in "ib-chem-student.zip" "ib-bio-student.zip"; do
    if [ -f "$ZIP_DIR/$zip" ]; then
      src="$ZIP_DIR/$zip"
    else
      echo "  [错误] 找不到 $ZIP_DIR/$zip"
      ERR=1
      continue
    fi
    echo "  正在解压: $zip"
    unzip -o "$src" | awk '/ inflating:/ {n++; if (n%500==0) printf "    已解压 %d 个文件...\n", n} END {printf "    完成，共 %d 个文件\n", n}' \
      || { echo "  [错误] 解压失败: $zip"; ERR=1; }
  done
  # 用全科入口覆盖 zip 里的单科入口
  [ -f "full-entry.html" ] && cp -f "full-entry.html" "index.html"
fi

if [ "$ERR" -eq 0 ] && [ -f "index.html" ]; then
  echo "  正在打开题库入口..."
  if command -v open >/dev/null 2>&1; then
    open "index.html"
  elif command -v xdg-open >/dev/null 2>&1; then
    xdg-open "index.html"
  else
    echo "  [提示] 请手动双击打开: index.html"
  fi
else
  echo "  启动失败，请检查上面的错误信息。"
fi

echo ""
read -r -p "  按回车键关闭窗口..." || true
