# 题干 ↔ 答案配对报告

承接 `TEXT_PIPELINE.md` 的 13678 行逐题文本，本轮把它们和对应的官方
markscheme / answer key 配对成可直接用于刷题、RAG、微调的数据表。

全量命令：

```bash
cd qbank
.venv/Scripts/python.exe scripts/pair_questions.py              # 全量
.venv/Scripts/python.exe scripts/pair_questions.py --sample 5   # 每卷抽 5 题
.venv/Scripts/python.exe scripts/pair_questions.py --limit 200  # 输出上限
```

---

## 1. 配对键：contentUrl 的目录树，不是正文卷号

最直觉的做法是抽 IB 卷号（上一轮答复末尾的提议），实测**不成立**：

| 卷 | 题卷抬头 | 答案卷抬头 |
|---|---|---|
| N10 HL Paper 1 | `N10/4/CHEMI/HPM/ENG/TZ0/XX` | `8824 – 9540M` |
| M10 HL Paper 1 TZ1 | `M10/4/CHEMI/HPM/ENG/TZ1/XX` | `2224 – 6201M` |
| 2025 N25 Paper 1A TZ1 HL | `2225 – 6207` | `8825 – 6207M` |

QP 与 MS 是**两套不同源的编号**，只有后 4 位碰巧共享，无法做 join key。
同理，纯文件名也不行：同一 `Chemistry paper 1 HL markscheme` 在 2010–2023
出现 15 次，必须带上考季。

真正稳定的是 `PDF_MANIFEST.csv` 里的 `contentUrl`（上一轮爬取时从
ibdocs.re 的 `ld+json.contentUrl` 拿到的原始直链），它自带完整目录树：

```
https://ibdocs.re/p/IB PAST PAPERS - YEAR/2010 Examination Session/
    May 2010 Examination Session/Group 4 - Sciences/
    chemistry_paper_1_tz1_hl.pdf
https://ibdocs.re/p/IB PAST PAPERS - YEAR/2010 Examination Session/
    May 2010 Examination Session/Group 4 - Sciences/
    chemistry_paper_1_tz1_hl_markscheme.pdf
```

`canon(url)` = 目录树归一化（小写 + 去空格/下划线/连字符）+ basename
去掉 `markscheme|MS|_M|answer key` 后缀 + 去非字母数字。两者相等即同卷。

实测：**226 套卷精确配对、0 歧义**（`pair_probe4/5/6.json` 的探测结论，已清理）。
另外 iBLaurel 的 `Questions.pdf` 与 `Answers.pdf` 是两个独立文件，按 topic
显式配 1 套，合计 **227 套卷**，覆盖 **32 个考季**（2010/M2010 → 2026/M26）。

### 为什么必须 `unquote()`

第一版正则直接对原始 URL 跑，`session_hit = 0/972`——因为路径里全是
`%20`。`unquote()` 后 899/899 个 ibdocs URL 都能抽出
`year + May/November/More Papers 标签`。

### 一个真实踩坑：`\bHL\b`

`chemistry_paper_1_tz1_hl` 里 HL 前面是下划线，`\bHL\b` 不匹配 →
HL/SL 被折叠成同一个键，出现 117 个 2:2 歧义。改成
`(?:^|[^a-z])(HL|SL)(?:[^a-z]|$)` 后归零。

---

## 2. 全量结果

输入 `QUESTIONS.csv` 13678 行 / `PDF_MANIFEST.csv` 972 行。

| 指标 | 值 |
|---|---:|
| 卷级配对 | **227**（exact_url 226 + iblaurel_topic 1） |
| QP `(volume,qnum)` 单元 | 4666 |
| MS `(volume,qnum)` 单元 | 3556 |
| **逐题配对成功** | **3444** |
| 贡献了配对的卷 | 214 / 227 |

`PAIRS.csv` 3444 行按可信度与答案形态分布：

| confidence | 行 | 说明 |
|---|---:|---|
| `high` | 3401 | MCQ 字母答案键 / iBLaurel 详解，1:1 精确 |
| `medium` | 43 | Paper 2/3 表格体 markscheme，题干与答案同 qnum 但含多子项 |

| answer_type | 行 | 样例 |
|---|---:|---|
| `mcq_letter` | 3374 | `1. What is the approximate molar mass... A.120 B.130 C.138 D.246` → `D` |
| `markscheme_text` | 43 | 西语 Paper 2 的 `1. (a) «%N = ...» ✔` 得分点 |
| `iblaurel_key` | 27 | `Q2. A digital balance reads 4.56 g...` → `Q2. ±0.01 g (last significant digit)` |

质量标记 `quality_flag`：3436 行干净，8 行标 `spillover_next_qnum`
（上游切分器把下一题题号吞进了当前段，例如 Q2 段里出现 `3. 12 molecules...`），
可直接 `WHERE quality_flag = ''` 过滤。

---

## 3. 未配对 1334 行的真实归因

不是配对逻辑漏了，是上游 `text_to_questions.py` 的切分边界问题：

| reason | 行 | 根因 |
|---|---:|---|
| `no_matching_answer_qnum`（question 侧） | 1222 | 其中 **1166** 来自 markscheme 表格体被整卷折叠成 1 个 qnum（全卷答案堆在 q1），q2..qN 拿不到独立答案行；45 是部分题号；8 是答案键本身有缺号；3 是 iBLaurel Q1/Q7/Q8 在 Answers PDF 里没被 `^Q(\d+)[.)]` 切出 |
| `no_matching_question_qnum`（answer 侧） | 112 | MCQ 答案键有 40 个题号，题卷只切出 29–38 个（题干跨页/图题导致锚点漏切） |

**兜底方案**：`VOLUME_ANSWERS.csv` 一卷一行，附该卷完整 markscheme 文本
（227 行、最大 20570 字符、无空文本）。按 `volume_key` 一查就能拿到整卷答案，
再手工或用二次版面解析定位到具体小题。按答案卷切分完整度：

| 切分形态 | 卷数 | 含义 |
|---|---:|---|
| `full_10plus` | 98 | 答案键有 ≥10 个独立题号，可直接逐题用 |
| `collapsed_1` | 120 | 表格体 markscheme 折叠成单 qnum，用卷级兜底 |
| `partial_2_9` | 9 | 部分题号 |

这也解释了 `UNPAIRED.csv` 里 1166 行题干为什么全指向 Paper 3（旧考纲
option 卷）与 Paper 1B（新考纲 data-based）：这两类正好是表格体 markscheme。

---

## 4. 产物

| 文件 | 内容 |
|---|---|
| `data/PAIRS.csv` | 3444 行「题干 + 答案 + 卷溯源 + 可信度 + 质量标记」，utf-8-sig + 公式注入 guard |
| `data/PAIRS.jsonl` | 同上，3444 行可直接 `json.loads` |
| `data/VOLUMES.csv` | 227 套卷的 QP/MS 文件名与 contentUrl |
| `data/VOLUME_ANSWERS.csv` | 227 行卷级完整 markscheme 兜底 |
| `data/UNPAIRED.csv` | 1334 行未逐题配对项，带 reason 与文本片段 |
| `data/PAIRS.db` | SQLite 四表：`pairs` / `volumes` / `unpaired` / `volume_answers` |
| `data/PAIR_STATS.json` | 全量统计 |

`PAIRS.csv` 主要字段：`pair_id, confidence, pair_method, answer_type,
quality_flag, source, session, volume_key, qnum, question_file,
question_doc_type, question_page, question_text, answer_file,
answer_doc_type, answer_text, n_marks, n_subparts`。

典型查询：

```sql
-- 只取高可信 MCQ 配对
SELECT qnum, question_text, answer_text FROM pairs
WHERE confidence='high' AND answer_type='mcq_letter' AND quality_flag='';

-- 某卷的所有答案（含折叠的表格体）
SELECT answer_full_text FROM volume_answers
WHERE volume_key LIKE '%chemistry_paper_2_tz1_hl%';
```

---

## 5. 已知边界 / 下一步

1. **38 个纯图像 PDF**（`OCR_REQUIRED.csv`，全是 2025 新考纲 M26 卷）
   没有文本层，本轮完全没进配对。要纳入需单独跑 OCR 批次。
2. **外语卷**的 markscheme（西/法/德）是表格体，逐题答案定位需要按
   `« »` / `✔` / `O` / `[N]` 做二次版面解析；卷级兜底表已保住全部文本。
3. **Smashing 合订本** 14 个出题 PDF 没有独立 markscheme，未参与配对；
   其 754 行 `compiled_book` 题干仍在 `QUESTIONS.csv` 里。
4. LaTeX 符号字体 `CMSY10` 的 `×` 偶发输出 `\ufffd`（码位映射，非 OCR 问题），
   可按 pdfplumber 的 `fontname` 定点映射回 Unicode。
5. 想把 `collapsed_1` 的 120 卷也做成逐题配对，最小改动是给
   `text_to_questions.py` 的 `QDOC` 规则加一条 markscheme 表格体的
   `^(\d+)\.\s+\([a-z]\)` 子项锚点，其余流水线不用动。

---

## 6. 回归

```
.venv/Scripts/python.exe scripts/verify_core.py   → === 0 failure(s) ===
```

本轮只新增 `scripts/pair_questions.py` 与数据产物，未改 qbank 骨架
（spider / pipeline / settings / 已交付的 `text_to_questions.py` 全部不动）。
