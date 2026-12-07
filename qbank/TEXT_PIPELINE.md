# 逐题切分为文本（而非图片）· 方法与实测结论

问题：「如果我想对每道题进行切分并扫描为文本而非图片，用什么方法最好」

**一句话答案：不要 OCR。先抽 PDF 原生文本层，再按站点版式用锚点规则切分。** 本机全量实测：972 个 PDF 里 **931 个是 born-digital 原生文本**，只有 **38 个是纯图像**（全是 2025 新考纲 M26 卷）才需要 OCR。对已经有文本层的 PDF 做 OCR 是纯损失——既慢（CPU 上 5–90 s/page vs 文本层 0.35 s/page），又会毁掉化学式上下标、`« »`、`✔`、`±`、`cm³`、`×10²³` 这些关键符号。

---

## 1. 决定性证据：这不是扫描件

### 1.1 全量普查（`scripts/probe_textlayer.py`，969 PDF，errors=0）

对每个 PDF 跑 `pdftotext -f 1 -l 5 -enc UTF-8`，按字符数判定文本层：

| 来源 | PDF 数 | 有文本 (>200 字符) | 纯图像 (<50) | 前 5 页字符中位数 |
|------|-------:|-------------------:|-------------:|------------------:|
| ibdocs | 899 | 861 | **38** | 9023 |
| iblaurel | 17 | 17 | 0 | 12431 |
| smashing_science | 51 | 51 | 0 | 1769 |
| crushchemistry | 2 | 2 | 0 | 7251 |
| **合计** | **969** | **931** | **38** | — |

38 个低文本文件又逐个跑**全文档** `pdftotext`（不是前 5 页）复验：38/38 全文字符 ≤7，确认是纯图像 PDF，不是「前几页是图、后面有字」。确切清单已导出到 `data/OCR_REQUIRED.csv`，主要是 2025 新考纲 M26 卷：`Chem Paper 1A/1B/2 HL/SL TZA`、`Chemistry HL Paper 1A/1B TZA`、若干西语 Paper 1 TZ2 等。

**判定顺序必须是「先文本层普查 → 再分派切分规则」**。我踩过这个坑：一开始拿两个 ibdocs 样本试切分规则得 0 命中，以为规则写错了，实际是那两个样本恰好落在 38 个纯图像 PDF 上（全文 0 字符）。

### 1.2 外部基准（[docling.org/compare](https://docling.org/compare/)，2026-11-06 更新，Docling 2.148.0，4 vCPU 无 GPU）

同一份 9 页 born-digital 论文，逐页耗时（中位数）：

| 工具 | s/page | 许可 | 本地 OCR |
|------|-------:|------|----------|
| MarkItDown | 0.35 | MIT | 无 |
| Unstructured | 0.36 | Apache-2.0 | 靠 Tesseract |
| PyMuPDF4LLM | 0.69 | **AGPL-3.0** | 靠 Tesseract |
| Docling (OCR off) | 1.83 | MIT | 内建 |
| Docling (default) | 6.58 | MIT | 内建 |
| Unstructured hi_res | 10.01 | Apache-2.0 | 靠 Tesseract |
| Marker | 90.66 | 权重 <USD5M 免费 | 内建 Surya |

扫描件恢复率：Unstructured 99.7%、Marker 97.2%、Docling 94.2%、PyMuPDF4LLM+Tesseract 93.8%、**MarkItDown 0%**。表格结构：Marker 最完整但 CPU 90.7 s/page；MarkItDown 完全不建表且词粘连（`AppleM3Max`）。

**对本任务的推论**：931 个有文本层的 PDF 走文本层路径（≈0.35–1.8 s/page，且零精度损失）；只有 38 个扫描件值得动 OCR 引擎。把整批丢给 Docling default 或 Marker 会慢 10–250 倍且无收益。

---

## 2. 工具选型（本机实测，不是纸上谈兵）

本机 `qbank/.venv` = **Python 3.12.10 win32 ARM64**。可用性逐一验证：

| 工具 | 本机状态 | 结论 |
|------|----------|------|
| `pdftotext`（poppler，`/ucrt64/bin/pdftotext`） | ✅ 已装、命令行直接可用 | **主力**。`-layout` 保留列对齐与缩进，是切分锚点的基础 |
| `pdfplumber 0.11.10` | ✅ `uv pip install` 秒装（纯 Python：+ pdfminer-six / pypdfium2 / pillow） | **几何增强**：给每字符 `size` / `fontname` / `x0` / `top` |
| `PyMuPDF 2.1` / `pymupdf4llm 2.1` | ❌ **装不上** | win-arm64 无预编译轮子，退到 sdist 编译，报 `pipcl.wdev.windows_vs_multiple` 调 `vswhere.exe -format json` 返回非零（要装 Visual Studio）。`uv pip install --dry-run` 会列出 pymupdf==2.1 是**假象**，dry-run 不代表能装 |
| `tesseract` / `pdfinfo` / `mutool` / `qpdf` | ❌ 命令行缺失 | 38 个扫描件要 OCR 时需另装 |
| `docling 2.148.0` | 未装（依赖重：onnxruntime / torch 系） | 仅 38 个扫描件的备选，不值得为 4% 数据装整套模型 |

**最优组合（本机、零编译、MIT/宽松许可）**：

```
pdftotext -layout   →   原生文本主干（931 个）
pdfplumber          →   题目行的 bbox / 字号 / 加粗复核（可选增强）
正则锚点分派        →   逐题切分（按站点版式）
OCR 引擎（仅 38 个）→   Tesseract 或 Docling OCR，单独一批
```

避免 PyMuPDF4LLM 的另一个理由是 AGPL-3.0；`pdftotext`（poppler）+ `pdfplumber`（MIT）+ 自写规则全都是宽松许可。

### 2.1 pdfplumber 几何验证实跑结果

```
iblaurel 练习题：30 个题目起始行全部 size=12.0、x0=77.2（统一左边距）
                 字号分布 {8.0: 34, 10.0: 3, 12.0: 874, 17.2: 19, 24.8: 5}
                 字体含 CMR12 / CMMI12 / CMSY10（LaTeX 生成的数学符号）
smashing 合订本：12 种字号 {7.0 … 70.0}，字体含 Calibri-Bold 294 次
                 → 题头/章节/正文可用 size + bold 区分，纯正则切不干净时靠它兜底
```

iBLaurel 的 LaTeX 字体（`CMMI12` 斜体、`CMSY10` 符号）正是 OCR 最容易毁的部分——这进一步坐实「文本层优先」。

---

## 3. 逐题切分：按站点版式分派锚点

**一条全局正则必然失败**，因为四个来源的版式完全不同。实测锚点与样本：

| 来源 | 版式 | 锚点正则 | 实测 |
|------|------|----------|------|
| iBLaurel 练习题 | `Q1. ...` 行首，30 题 | `^\s*Q(\d{1,3})[.)]\s+` | **30/30 完美**，中位段长 122 字符 |
| ibdocs 真题卷 Paper 1/1A | `1. ...` 选择题干 | `^\s{0,4}(\d{1,2})[.)]\s+(?=[A-Z(«])` | `Chemistry paper 1A TZ1 HL` → 39 命中；`Chem SL Paper 1 Leak` → 10 段 |
| ibdocs Paper 2/3 markscheme | 表格体 `1. (b) (i) «...» ✔` | `^\s{0,4}(\d{1,2})\.\s+\([a-z]\)` | 506/899 有 `[N]` 分值、593 有子项 |
| ibdocs **MCQ markscheme** | **列式答案表** `1. C  16. B  31. B  46. –` | `(\d{1,2})\.\s+([A-D])(?=\s|$)` | `Paper 1A TZ1 HL markscheme` → **40 个「题号→答案」** |
| Smashing 合订本 | `Q# 194/` + 目录 `Topic IB Chem 1 Q# 1...` | `^\s*Q\s*#?\s*(\d{1,3})\b` | 纯正则只 3–4 命中且多为 `Mark Scheme Unavailable` 噪声 → **必须靠几何/版面复核** |
| crushchemistry | data booklet / syllabus guide | 不切题 | 非题库，参考文档 |

### 3.1 必须先去的噪声

真实 IB 卷**前 2 页是多语言版权声明**（英/法/西），不是题目。实跑样本 `Chemistry paper 1A TZ1 HL markscheme_5769892f.pdf`：

```
2225 – 6207M
Markscheme / May 2025 / Chemistry / Higher level / Paper 1a / 3 pages
–2–  2225 – 6207M
© International Baccalaureate Organization 2025
All rights reserved. No part of this product may be reproduced ...
© Organisation du Baccalauréat International 2025 ...
© Organización del Bachillerato Internacional, 2025 ...
<<<PAGE 3>>>   ← 答案表才从这里开始
1.   C  16.  B  31.  B  46.  –
```

噪声行规则：`all rights reserved` / `©` / `www.` / `Page N of N` / `Turn over` / `– N –` 页码 / `N18/4/CHEMI/HPM/ENG/TZ0/XX/M` 卷号 / `2225 – 6207M` / IB licensing 文案 / `www.SmashingScience.org  Patrick Brannac`。分页符 `\f` 要**保留成标记**（`<<<QBANK_PAGE>>>`）才能既去噪又做页溯源——`str.splitlines()` 会把 `\f` 当行边界吃掉。

### 3.2 分值 / 子项信号（用于题目元数据）

- `[N]` / `[N marks]` → 分值（831/899 ibdocs 有行首题号、506 有 `[N]`、593 有 `(a)` 子项）
- markscheme 表格约定：`« »` 括非必答内容、`✔` 表得分点、`/` 或 `OR` 表替代答案、下划线表必答词、`[N]` 表该题总分
- 实跑：`1. (b) (i) «(7.75/30.97) × 6.02 x10^23» = 1.51 ×10^23 ✔`

### 3.3 Smashing 合订本为什么必须几何增强

```
目录页： Topic IB Chem 1 Q# 1...... / Section 1 Questions........
正文：   Q# 194/  Section 2 Mark Scheme ... Mark Scheme Unavailable
```

`^Q#\s*(\d+)` 在 `ESAT revision book`（371 页）上 hits=12、questions=4，其中几个是目录残留或 `Mark Scheme Unavailable` 空段。纯文本正则会把目录点线、页脚 `Page 3 of 371`、跨题粘连混进来。正确做法：用 pdfplumber 取每个 `Q#` 命中行的 `size/fontname/x0`，只保留「正文字号 + Calibri-Bold 题头 + 左边界对齐」的行，再按 `top` 排序切段；目录页（字号体系不同）整页丢弃。

---

## 4. 落地流水线（`scripts/text_to_questions.py`）

已写成可跑脚本，产物 `data/QUESTIONS.csv` / `QUESTIONS.jsonl` / `segment_stats.json`：

```
PDF_MANIFEST.csv (972)
   │
   ├─ OCR_REQUIRED.csv 命中？ ── 是 → 跳过（单独走 OCR 批次，38 个）
   │                       └─ 否 ↓
   ├─ pdftotext -enc UTF-8 -layout        原生文本（931 个）
   ├─ clean()：逐行去版权/页眉/页脚，\f → 分页标记
   ├─ classify() 按来源分派 doc_type + 锚点规则
   │    iblaurel          → practice        ^Q(\d+)[.)]
   │    ibdocs 真题卷     → question_paper  ^\d{1,2}[.)]\s+(?=[A-Z(«])
   │    ibdocs markscheme → mcq_answer_key  (\d+)\.\s+([A-D])  列式答案表
   │                      或 markscheme     ^\d+\.\s+\([a-z]\)  表格体
   │    smashing          → compiled_book   ^Q\s*#?\s*(\d+)\b  + 最小段长去噪
   │    crushchemistry    → reference      不切题
   ├─ segment()：锚点命中 → 到下个锚点前为一段，记 qnum / page / n_marks / n_subparts
   └─ CSV（utf-8-sig + 公式注入 guard）/ JSONL / stats
```

字段：`source, file, doc_type, page, qnum, n_chars, n_marks, n_subparts, text`。

### 4.0 全量实跑结果（972 个 PDF → **13678 行逐题文本**）

`data/segment_stats.json` / `data/QUESTIONS.csv` / `data/QUESTIONS.jsonl`：

| 来源 | PDF | 有文本 | 需 OCR | 出题 PDF | 逐题行数 |
|------|----:|------:|-------:|---------:|---------:|
| ibdocs | 899 | 861 | 38 | 768 | **12867** |
| smashing_science | 54 | 51 | 0 | 14 | 754 |
| iblaurel | 17 | 17 | 0 | 2 | 57 |
| crushchemistry | 2 | 2 | 0 | 0（参考文档） | 0 |
| **合计** | **972** | **931** | **38** | **784** | **13678** |

按 `doc_type`：`question_paper` 9138、`mcq_answer_key` 3513（单字母答案，短属正常）、`compiled_book` 754、`markscheme` 216、`practice` 57。中位段长 208 字符，3822 行带分值标记，空文本 0 行；244 份 MCQ markscheme 被识别为列式答案表 → 3513 个「题号→答案」。

`n_chars<30` 的 3513 行**全部是 mcq_answer_key 的单字母答案**（A–D），不是噪声。iBLaurel 的 Notes/Answers PDF 也会被 `^Q\d+` 切到短公式段（如 `Q3. (0.5/250.0) × 100% = 0.20%`），若要严格区分题干/答案，按文件名含 `Questions` / `Answers` 再打子类型即可。

一个文本层固有局限：LaTeX 数学字体（`CMSY10`）里的 `×` 等符号在 `pdftotext -enc UTF-8` 下偶发输出为替换符 `\ufffd`。这是字符集映射问题而非 OCR 问题，`pdfplumber` 按 char 取 `fontname` 后可针对性修复（把 `CMSY10` 的码位映射回 Unicode），比整页 OCR 精确得多。

复现：

```bash
# 全量
.venv/Scripts/python.exe scripts/text_to_questions.py
# 抽样/单源
.venv/Scripts/python.exe scripts/text_to_questions.py --sample 2
.venv/Scripts/python.exe scripts/text_to_questions.py --source iblaurel
```

接新站点只加一条 `RULES` 正则；纯文本层路径零第三方依赖（只用系统 `pdftotext`）。

### 4.1 那 38 个扫描件怎么补

单独一批，不要混进主流水线：

```bash
# 方案 A（本机最快补齐）：装 Tesseract 后
tesseract <page.png> stdout -l eng --psm 6
# 先用 pdfplumber/pypdfium2 把 PDF 页渲染成 300 DPI 图，再 OCR

# 方案 B（版面/表格更准，重）：Docling（MIT，内建 RapidOCR，关掉不必要模型）
# docling --ocr-engine rapidocr ...  或 Docling HybridChunker 直接出 RAG 块
```

按 docling.org 基准，扫描件恢复率 Unstructured(Tesseract) 99.7% > Marker 97.2% > Docling 94.2%；但 Marker CPU 90.7 s/page。**38 个文件用 Tesseract 或 Docling 足够，不值得上 Marker/MinerU 的模型栈。**

### 4.2 如果目标是 RAG / 题库检索，而不是「每道题一行」

要语义分块而不是版式切分时，Docling 的 `HybridChunker` / `HierarchicalChunker` 内建页 provenance，MIT 许可，比自写正则省事；代价是 1.83 s/page（OCR off）与整套依赖。对本批 931 个 born-digital PDF，自写锚点规则更快且能精确对齐「题号→题干→答案」。

---

## 5. 踩过的坑（本机第三次撞同一个）

| 坑 | 现象 | 解法 |
|----|------|------|
| GBK 控制台 + Unicode | `UnicodeEncodeError: 'gbk' codec can't encode character '\xab'`（markscheme 的 `« »`）；上一轮是 `\u200b` 零宽空格 | 脚本 `sys.stdout.reconfigure(encoding="utf-8", errors="replace")`；正文写 UTF-8 文件、控制台只打 ASCII / `backslashreplace` |
| dry-run 假象 | `uv pip install --dry-run pymupdf` 列出 15 个包，实际装时报 `vswhere.exe` 失败 | dry-run 只证明能解析依赖，不证明有轮子；**分离变量** `--no-deps pymupdf` 单独试才定位到是 PyMuPDF 本身在 win-arm64 要编译 |
| 样本落在扫描件上 | 切分规则 0 命中，误判规则错 | 先跑文本层普查，`OCR_REQUIRED.csv` 白名单排除后再验证规则 |
| `\f` 被 splitlines 吃掉 | 页溯源永远 =1 | `t.replace("\f", "\n<<<QBANK_PAGE>>>\n")` 再去噪 |
| 列式答案表 | Paper 1A markscheme 用 `MSDOC` 表格体正则 0 命中 | 单独识别 `1. C  16. B` 列式表 → `mcq_answer_key`（40 个题号→答案） |

---

## 6. 结论（按优先级）

1. **主力 = `pdftotext -layout` 抽原生文本 + 按站点版式分派正则锚点切题**。931/969 直接可用，零 OCR、零精度损失、≈0.35 s/page、宽松许可。
2. **几何增强 = `pdfplumber`**（本机唯一能装的版面库，MIT）：给 `size/fontname/x0/top`，专治 Smashing 合订本这类纯正则切不干净的场景，也能复核 iBLaurel 的 30 个题头（全为 `size=12.0, x0=77.2`）。
3. **OCR 只对 38 个纯图像 PDF**（`data/OCR_REQUIRED.csv`），Tesseract 或 Docling 单独一批；别对整批开 OCR。
4. **别用 PyMuPDF4LLM**：本机 win-arm64 装不上（要 Visual Studio 编译），且 AGPL-3.0。**别用 MarkItDown**：对 PDF 无 OCR、不建表、词粘连。**别用 Marker/MinerU**：CPU 90 s/page 的模型栈，对 96% 已有文本层的数据是浪费。
5. 要 RAG 语义块而非逐题表时，才考虑 Docling（MIT + HybridChunker + 页 provenance）。
