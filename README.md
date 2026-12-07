# IB 题库（化学 + 生物）

IB Chemistry 与 IB Biology 的题库数据和离线浏览器，由爬取、PDF 解析、题目切分、答案配对、学科分类等自动化管线生成。

## 数据规模

| 学科 | 题目数 | 浏览器 |
| --- | --- | --- |
| 化学 Chemistry | 5,689 | `qbank/IB_CHEM_EXPLORER_V2.html` |
| 生物 Biology | 5,599 | `Qbankbio/IB_BIO_EXPLORER_V2.html` |
| **合计** | **11,288** | |

## 本地启动

Windows 下双击 `启动IB题库.bat`，脚本会启动本地静态服务器并打开浏览器首页。

也可手动启动：

```bash
python -m http.server 8899 --bind 127.0.0.1
```

然后访问 `http://127.0.0.1:8899/`。

> 直接用 `file://` 打开 HTML 会因浏览器跨域限制导致图片加载失败，请走本地 HTTP 服务。

## 目录结构

```
.
├── index.html / IB_题库入口.html   # 入口页，链接到化学与生物两个浏览器
├── 启动IB题库.bat                   # Windows 一键启动脚本
├── qbank/                           # 化学题库
│   ├── IB_CHEM_EXPLORER_V2.html     # 化学题库浏览器
│   ├── data/                        # 题库数据（PDF、题目裁图、答案块、结构化数据）
│   ├── scripts/                     # 数据处理与校验脚本
│   └── qbank/                       # 爬虫与管线包
└── Qbankbio/                        # 生物题库
    ├── IB_BIO_EXPLORER_V2.html      # 生物题库浏览器
    ├── data/                        # 题库数据
    └── scripts/                     # 数据处理与校验脚本
```

## Git LFS

图片（PNG/JPG）、PDF、ZIP 通过 Git LFS 存储（约 4 万个二进制文件、9GB+）。clone 后请先安装 Git LFS：

```bash
git lfs install
git clone <repo-url>
cd ib-question-bank
git lfs pull
```

未安装 LFS 直接 clone 只能拿到指针文件，图片和 PDF 无法显示。

## 数据来源

题目与试卷来自公开的 IB 学习资源网站，经自动化管线采集、解析与整理，仅供个人学习与研究使用。

## 环境

- Git LFS 3.8+
- Python 3.11+（仅重新跑数据管线时需要；纯浏览不需要）
