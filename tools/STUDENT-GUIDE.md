# IB 题库 · 学生版使用说明

不用装 Python、不用装 Git、不用联网、不用手动解压。

## 怎么用（Windows）

双击 `launch-windows.bat`：

- **第一次**：自动解压题库（约 1.7 GB），窗口显示进度条（`解压中 [████░░] 50% ...`），不是卡住，跑到 100% 自动打开题库入口。
- **以后**：直接打开，不再解压。

入口页同时列出 **化学** 和 **生物**，点对应卡片进入。

## 怎么用（macOS / Linux）

双击 `launch-mac.command`（首次可能需要终端执行 `chmod +x launch-mac.command`），逻辑同上。

## 文件说明（不要删）

- `dist/`：两个数据包，首次解压用，之后留着可随时恢复。
- `_dev/`：解压程序，别删。
- `full-entry.html`：全科入口页。
- `launch-windows.bat` / `launch-mac.command`：启动器。

## 常见问题

- **图片显示不出来**：确认整个文件夹一起复制/移动，`index.html` 和 `qbank`/`Qbankbio` 的相对位置没变。
- **想重置**：删掉 `qbank`/`Qbankbio` 文件夹，再双击启动器，会重新解压。

## 许可证

本启动器与相关脚本采用 **MIT License**（见 `LICENSE` 文件）。题库内的题目、试卷与图片版权归原作者所有，本项目仅作整理与索引，不用于商业用途。
