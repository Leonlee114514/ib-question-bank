# IB 题库 · 化学 + 生物 + Math AA + 物理

[English](README.md) · **中文**

面向 IB 学生的**离线题库浏览器**：5,689 化学 + 5,599 生物 + 1,510 Math AA + 5,413 物理 = **18,211 题**。按知识点、试卷、难度层级、认知维度筛选，题目与答案裁图对照。无需联网、无需安装。

## 你需要哪个版本？

本仓库是**开发者源码**（四科齐全）。学生直接用 Releases 页面上的四个 zip。

| 如果你想…… | 那么…… |
|---|---|
| **使用题库**（学生） | 从 [GitHub Releases](https://github.com/Leonlee114514/ib-question-bank/releases) 下载需要的科目 zip，解压后双击 `index.html`。**后面都不用看。** |
| **修改或重建题库**（开发者） | clone 本仓库，继续往下读——以下内容都是给你准备的。 |

---

# 学生版

学生包**不需要 Python、不需要 Git、不需要联网，也不改系统设置**。解压 → 双击 `index.html` → 点卡片，就这三步。

按需下载科目——每个 zip 自包含，只装一科：

| Zip | 科目 | 题数 | 压缩包 | 解压后 |
|---|---|---|---|---|
| `ib-chem-student.zip` | 化学 Chemistry | 5,689 | 约 0.68 GiB（735 MB） | 约 0.69 GiB |
| `ib-bio-student.zip` | 生物 Biology | 5,599 | 约 0.99 GiB（1.06 GB） | 约 0.99 GiB |
| `ib-mathaa-student.zip` | Math AA（HL + SL） | 1,510 | 约 0.16 GiB（176 MB） | 约 0.17 GiB |
| `ib-physics-student.zip` | 物理 Physics | 5,413 | 约 0.55 GiB（593 MB） | 约 0.56 GiB |

1. 从 [Releases](https://github.com/Leonlee114514/ib-question-bank/releases) 下载需要的 zip。
2. 解压到任意文件夹。每个 zip 顶层已经是一个文件夹（`IB-Qbank-Chemistry`、`IB-Qbank-Biology`、`IB-Qbank-MathAA`、`IB-Qbank-Physics`），里面有 `index.html`、`STUDENT-GUIDE.md`、`LICENSE`、该科目录及其 `data/`。
3. 双击 `index.html` 打开入口页，点卡片进入题库。

不需要 Python、Git、服务器、网络或改系统设置。图片已是无损 WebP，所以解压后的体积和 zip 差不多。四个 zip 加四个解压目录全留约需 5 GiB 空闲；一次只弄一科，约需该科 zip 两倍的空间。

如果浏览器询问本地文件访问权限，允许即可。`index.html` 要和科目文件夹放在一起，图片才能加载。每个 zip 是单科的，不需要合并。

---

# 开发者版

## 仓库结构

```
.
├─ index.html                      ← 全科入口页（四张科目卡片，无刷题模式）
├─ 启动IB题库.bat / .command        ← 开发用启动器（只打开入口页）
├─ README.md / README_ZH.md / LICENSE
├─ tools/                          ← 学生版构建与打包源码
│  ├─ build_student_edition.py     ← PNG → 无损 WebP + 复制数据到 student-edition/
│  ├─ package_student.py           ← 打包四个自包含、各 <2 GB 的 zip 与单科入口
│  └─ full-entry.html              ← 四科全量入口页模板
├─ qbank/                          ← 化学（浏览器 + 数据 + 脚本）
│  ├─ IB_CHEM_EXPLORER_V2.html
│  ├─ data/ · scripts/ · ui/
├─ Qbankbio/                       ← 生物
│  ├─ IB_BIO_EXPLORER_V2.html      ← 打进学生 zip
│  ├─ IB_BIO_STUDY_V2.html         ← 刷题模式，仅源码（不打包）
│  └─ data/ · scripts/ · ui/
├─ Qbankmathaa/                    ← Math AA
│  ├─ IB_MATHAA_EXPLORER_V2.html   ← 打进学生 zip
│  ├─ IB_MATHAA_STUDY_V2.html      ← 刷题模式，仅源码（不打包）
│  └─ data/ · scripts/ · ui/
└─ Qbankphysics/                   ← 物理
   ├─ IB_PHYSICS_EXPLORER_V2.html  ← 打进学生 zip
   ├─ IB_PHYSICS_STUDY_V2.html     ← 刷题模式，仅源码（不打包）
   └─ data/ · scripts/ · ui/
```

`student-edition/` 是构建产物，不进仓库（已忽略）。目录名是历史遗留：化学在 `qbank/` 里。

**本地浏览（开发）**：双击 `index.html` 即可——通过 `file://` 离线工作，不需要 Python 或本地服务器。一行式启动器 `启动IB题库.bat` / `.command` 作用相同。

**重建学生包**（需要 Python 3.11+ 和 Pillow）：

```bash
python tools/build_student_edition.py    # 四科转换并复制到 student-edition/
python tools/package_student.py          # 打包 ib-{chem,bio,mathaa,physics}-student.zip
```

- `build_student_edition.py` 复制四科的 explorer HTML，把 `data/v2full` 里的 PNG 裁图转成无损 WebP，但保留 `.png` 文件名（浏览器按文件头识别真实格式，HTML 无需改动）；非图片文件原样复制。支持断点续跑：目标已存在且非空就跳过。
- `package_student.py` 读取 `tools/full-entry.html`，删掉其它卡片生成单科 `index.html`，写入使用说明和 `LICENSE`，再打出 `student-edition/ib-<科目>-student.zip`。图片数据不压缩存储（本身已压缩），HTML/JSON/CSV/MD 走 deflate。
- 两个脚本都从 `__file__` 定位仓库根目录，只往 `student-edition/` 里写。不要把脚本挪出 `tools/`。

**数据管线**：只有扩充题库时才需要——Python 3.11+，爬虫/PDF 依赖见各科 `scripts/`。图片、PDF 等大文件走 Git LFS（见 `.gitattributes`），clone 后要跑 `git lfs pull`，否则拿到的是指针文件、看不到图。单纯浏览完全用不到这些。

---

# 浏览器里怎么用

- 搜索：题干、知识点、试卷名；按 `/` 快速聚焦搜索框。
- 筛选：知识点 / 章节、来源、考季、试卷、HL/SL、题型、认知层。
- 题目与参考答案裁图左右对照。
- 主题：右上角按钮或按 `T` 切换浅色/深色。
- 做题进度：「已做 / 未做」存在浏览器 localStorage 里，不会上传。

---

# 常见问题

**需要联网 / Python / Git 吗？** 浏览和使用学生包都不需要。只有重新生成数据才需要 Python。

**为什么是四个 zip 而不是一个？** GitHub 单个 release 资产上限 2 GB；每个 zip 按单科自包含构建。四个合计压缩后约 2.4 GiB。

**为什么 zip 这么大，解压后也没变小？** zip 里是几千张题目/答案裁图，本身已存成无损 WebP，打包时不再二次压缩，所以解压后的目录和 zip 差不多大。

**哪个 zip 带刷题模式？** 都不带。学生 zip 只装 explorer 浏览模式。`IB_BIO_STUDY_V2.html`、`IB_MATHAA_STUDY_V2.html`、`IB_PHYSICS_STUDY_V2.html` 留在开发者源码的各科目录里，不打包。

**有图片显示不出来？** 少数题目本来就没有答案裁图（标注"无答案图"）。如果整页图片都裂开，多半是只拷了 HTML、没带 `data/` 目录。

**进度会同步吗？** 不会——存在当前浏览器本地，清缓存会丢失。

**手机 / iPad 能用吗？** 能打开，但界面为桌面设计，小屏上筛选栏会很挤。

**题干是中文吗？** 保留 IB 原版英文题干，知识点标签是中文。

---

## 数据来源

题目与试卷来自公开的 IB 学习资源网站，经自动化管线采集整理，仅供个人学习与研究使用。

## 许可

MIT（见 [LICENSE](LICENSE)；每个学生 zip 内附一份）。题库内容版权归原作者所有，本项目仅做索引，不用于商业用途。
