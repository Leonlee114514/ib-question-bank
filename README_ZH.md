# IB 题库 · 化学 + 生物

面向 IB 学生的**离线题库浏览器**：化学 5,689 题 + 生物 5,599 题 = **11,288 题**。按知识点、题型、认知层筛选，题目与答案裁图对照。无需联网、无需安装。

[English](README.md) · **中文**

## 你需要哪个版本？

本仓库是**开发者源码**。学生用的是单独打包好的版本。

| 如果你想…… | 那么…… |
|---|---|
| **使用题库**（学生） | 从 [GitHub Releases](https://github.com/Leonlee114514/ib-question-bank/releases) 下载 `IB-Qbank-Student-v1.0.0.zip`，解压后双击启动器。**后面都不用看。** |
| **修改或重建题库**（开发者） | clone 本仓库，继续往下读——以下内容都是给你准备的。 |

---

# 学生版

学生版**不需要 Python、不需要 Git、不需要联网，也不改系统设置**。"安装"只有三步：解压 → 双击启动器 → 等一次性的解压（约 5–10 分钟）。之后就是秒开。

| 要求 | 说明 |
|---|---|
| 系统 | Windows 7+（10/11）、macOS 或 Linux |
| 磁盘 | **至少 7 GB 空闲**（1.7 GB 压缩包 + 4.9 GB 解压后） |
| 附加软件 | 无（Windows 自带 PowerShell；macOS/Linux 自带 `unzip`） |

1. 从 [Releases](https://github.com/Leonlee114514/ib-question-bank/releases) 下载 `IB-Qbank-Student-v1.0.0.zip`，**整个文件夹**一起解压。
2. **Windows**：双击 `launch-windows.bat`。**macOS / Linux**：先 `chmod +x launch-mac.command`，再双击（或运行 `./launch-mac.command`）。
3. 首次运行会显示进度条，把 1.7 GB 解压成 4.9 GB；到 100% 时自动打开全科入口页。以后再开就是秒开。

入口页有三张卡片：化学浏览 / 生物浏览 / 生物刷题。如果 Windows SmartScreen 弹出警告，点 **更多信息 → 仍要运行**。

整个文件夹要放在一起——HTML 用的是相对 `data/` 路径。想重置：删掉解压出来的 `qbank/` 和 `Qbankbio/` 文件夹，再运行一次启动器。想卸载：直接删文件夹（不写注册表）。包内的简短说明是 `STUDENT-GUIDE.md`。

---

# 开发者版

## 仓库结构

```
.
├─ index.html                      ← 全科入口页（化学 + 生物 + 刷题）
├─ 启动IB题库.bat / .command        ← 开发用启动器（只打开入口页）
├─ README.md / README_ZH.md / LICENSE
├─ tools/                          ← 学生版打包与启动器源码
│  ├─ build_student_edition.py     ← PNG → 无损 WebP 转换（构建数据）
│  ├─ package_student.py           ← 打包 chem/bio 两个 zip 与单科入口
│  ├─ unzip-qbank.ps1              ← 带进度条的解压脚本
│  ├─ launch-windows.bat / launch-mac.command
│  ├─ full-entry.html              ← 全科入口页模板
│  └─ STUDENT-GUIDE.md             ← 随包发布的学生说明
├─ qbank/                          ← 化学（浏览器 + 数据 + 脚本）
│  ├─ IB_CHEM_EXPLORER_V2.html
│  ├─ data/
│  └─ scripts/
└─ Qbankbio/                       ← 生物
   ├─ IB_BIO_EXPLORER_V2.html
   ├─ IB_BIO_STUDY_V2.html         ← 刷题模式
   ├─ data/
   └─ scripts/
```

**本地浏览（开发）**：双击 `index.html` 即可——通过 `file://` 离线工作，不需要 Python 或本地服务器。一行式启动器 `启动IB题库.bat` / `.command` 作用相同。

**重建学生包**（需要 Python 3.11+ 和 Pillow）：

```bash
python tools/build_student_edition.py    # 转换并复制数据到 ../IB题库-发行版
python tools/package_student.py          # 打包 ib-chem-student.zip / ib-bio-student.zip
```

`tools/` 里的启动器和最终学生包全程使用英文文件名，无需改名。

**数据管线**：只有扩充题库时才需要——Python 3.11+，爬虫/PDF 依赖见各子目录脚本。图片存放在 Git LFS 中，clone 后要跑 `git lfs pull`，否则拿到的是指针文件、看不到图。单纯浏览完全用不到这些。

---

# 浏览器里怎么用

- 搜索：题干、知识点、试卷名；按 `/` 快速聚焦搜索框。
- 左侧筛选：来源站点、考季、试卷、HL/SL、题型、认知层、知识点判定、答案形态、strand。
- 主题：右上角按钮或按 `T` 切换浅色/深色。
- 做题进度：「已做 / 未做」存在浏览器 localStorage 里，不会上传。

---

# 常见问题

**需要联网 / Python / Git 吗？** 浏览和使用学生包都不需要。只有重新生成数据才需要 Python。

**为什么包有 1.7 GB？** 38,875 张题目/答案 PNG 裁图（原始约 4.9 GB）压到约 1.7 GB，只解压一次。

**有图片显示不出来？** 少数题目本来就没有答案裁图（标注"无答案图"）。如果整页图片都裂开，多半是只拷了 HTML、没带 `data/` 目录。

**进度会同步吗？** 不会——存在当前浏览器本地，清缓存会丢失。

**手机 / iPad 能用吗？** 能打开，但界面为桌面设计，小屏上筛选栏会很挤。

**题干是中文吗？** 保留 IB 原版英文题干，知识点标签是中文。

---

## 数据来源

题目与试卷来自公开的 IB 学习资源网站，经自动化管线采集整理，仅供个人学习与研究使用。

## 许可

MIT（见 [LICENSE](LICENSE)；学生包内附一份）。题库内容版权归原作者所有，本项目仅做索引，不用于商业用途。
