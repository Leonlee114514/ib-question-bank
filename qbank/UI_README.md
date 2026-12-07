# IB 化学题库 · 本地阅览台

单文件、零依赖、零网络的本地网页 UI：[IB_CHEM_EXPLORER.html](IB_CHEM_EXPLORER.html)。

**直接双击打开即可**（`file://` 协议），不需要起服务器、不装任何前端依赖、不联网。剔除 314 份西/法/德官方译本卷后，全部 5,970 道英语题干、3,401 个逐题答案、153 个考纲知识点、220 份卷级评分标准都内联在这一个 HTML 里（8.58 MB）。译文核验与剔除依据见 [LANG_EQUIV_REPORT.md](LANG_EQUIV_REPORT.md)。

## 界面

三栏布局，冷中性纸 / 实验台深色双主题（右上角按钮切换，localStorage 记住选择）。文本对比度全部通过 WCAG AA，正文无小于 12px 的字。

| 区域 | 内容 |
| --- | --- |
| 顶栏 | 三个视图切换、总量统计、主题切换、快捷键帮助 |
| 左栏 | 全文搜索框 + 4 个快捷筛选 + 8 组 facet（来源 / 考季 / 试卷 / 层次 / 题型 / 认知层 / 知识点判定 / 答案形态） |
| 中栏 | 虚拟滚动题目列表（5,970 行只渲染可视区 ±5 行），6 种排序 |
| 右栏 | 题干、答案（默认模糊、点击揭示）、卷级评分标准全文、题型元数据、top-3 知识点条 + margin、LLM 重排理由、本地 PDF / 原始 URL 溯源 |

三个视图：

1. **题目浏览** —— 主界面。列表行直接显示题号、题干、知识点编码、题型、答案预览、待复核标记、来源。
2. **考纲词表** —— 从官方 *Chemistry guide · First assessment 2025* 抽出的 153 个受控知识点，带界定文本与命中题数；点编码跳回题目浏览并按该知识点筛选。
3. **数据说明** —— 从 972 份 PDF 到题干/分类/答案的全链路口径对账（含译本剔除行）、按过滤后实际行重算的分布统计图、28 个挂起的纯图像 PDF、键盘快捷键表。

## 交互

- `/` 聚焦搜索，`j` / `k` 上下选题，`Enter` 揭示答案，`Esc` 清筛选，`?` 打开数据说明，`t` 切主题。
- 搜索覆盖题干 + 答案 + 文件名 + top-3 知识点编码（预建小写 blob，5,970 行即时过滤）。
- facet 多选为组内 OR、组间 AND；已选条件显示成可单个删除的 chip；「全部清除」一键复位。
- 快捷筛选：有逐题答案 / 待复核（知识点 margin < 0.025）/ LLM 改判 / 无逐题答案。
- 答案默认 `blur(7px)`，点「揭示答案」才显示；切换题目自动重新隐藏。
- 没有逐题答案时，详情页自动给出该卷的「卷级评分标准」全文（220 份，按题号查阅），不会显示空白。
- 溯源链接：`data/pdfs/<source>/<filename>` 相对路径指向已下载的本地 PDF，第二个链接是站点原始 URL。

## 数据口径

| 项 | 数量 | 说明 |
| --- | --- | --- |
| PDF 资源 | 972 | 7 个免费站点抓下的试卷、合订本与考纲（未删物理文件） |
| 文本切分行 | 13,678 | 含 3,513 行单字母答案键 + 216 行评分标准 |
| 题干侧（过滤前） | 9,949 | question_paper 9,138 + compiled_book 754 + practice 57 |
| 官方多语译本剔除 | −3,979 | es 1,450 + fr 1,630 + de 899，314 份文件，见 `data/EXCLUDED_NON_ENGLISH.csv` |
| **本页题干（过滤后）** | **5,970** | 纯英语卷；`--include-non-english` 可还原全部 9,949 行 |
| 逐题答案 | 3,401 | 原 3,444 减去落在外语文件上的 43 行 |
| LLM 重排 | 2,212 | 原 2,246 减去外语卷上的 34 行 |
| 卷级评分标准 | 220 | 原 227 减去 7 份外语卷；4,654 道题可回退查阅 |
| 考纲知识点 | 153 | Structure / Reactivity，2025 新考纲受控词表 |
| 挂起的纯图像 PDF | 28 | 原 38 减去 10 份西语纯图像卷，`data/OCR_REQUIRED.csv` 仍保留 38 行原始清单 |

`数据说明` 视图的分布统计按这 5,970 行重算：`topic_decision auto 1,623 / review 4,347`、`form mcq_single 3,279 / old_syllabus_option 1,183 / structured_extended 654 / compiled_book 754 / data_based 33 / practice 67`、`level HL 3,113 / SL 2,520 / unknown 337`、`margin_median 0.0115`。上游 `CLASSIFY_STATS_ALL.json` 未改动，仍是 9,949 口径。

## 答案配对怎么对齐的

`PAIRS.csv` 用的是 `P######` 键，`QUESTION_TYPES_ALL.csv` 用的是 `A######`（QUESTIONS.csv 原始行号），两者是不同键空间，必须按内容 join。

上游 `text_to_questions.py` 把少数题切成「题干行 + `References:/SDBS` 文献尾巴行」两行，`(file, qnum)` 因此有 321 个重复键。单纯按 `(file, qnum)` 兜底会把答案挂到文献尾巴甚至不相干的 Paper 2 子项上（实测 22 行错配）。

`scripts/build_ui.py` 的处理：先按 `(question_file, qnum, 清洗后题干前 160 字符)` 精确匹配（过滤后 3,396 行），对未命中的 5 组在同一 `(file, qnum)` 候选里取**最长公共前缀（LCP）最大**的那一行，并强制 1:1 分配 → 3,401 行全部命中、零重复分配。清洗对两侧统一跑，消除 pdftotext 私有区字形差异。

## 语言闸门

`PDF_MANIFEST.csv` 的 `lang_of(filename)` 识别 `spanish / french / german`（含 `esp / spa / fra / fr / ger / deutsch` 等变体），默认从 `QUESTION_TYPES_ALL` / `QUESTION_TOPICS_ALL` / `PAIRS` / `VOLUME_ANSWERS` / `VOLUMES` / `OCR_REQUIRED` / `TOPIC_RERANK` 同步剔除，并写出审计清单 `data/EXCLUDED_NON_ENGLISH.csv`。上游 CSV 一律不改动，随时可回滚：

```bash
cd qbank
.venv/Scripts/python.exe scripts/build_ui.py                        # 默认：纯英语 5,970 行
.venv/Scripts/python.exe scripts/build_ui.py --include-non-english  # 还原：9,949 行
.venv/Scripts/python.exe scripts/verify_lang_equiv.py               # 译本判定 10 项断言
```

## 重建

上游任何流水线重跑后，一条命令重建 HTML：

```bash
cd qbank
.venv/Scripts/python.exe scripts/build_ui.py
```

脚本读 `data/` 下 10 个 CSV + `CLASSIFY_STATS_ALL.json`，套 `ui/index.template.html`，把 `__QBANK_DATA__` 换成内联 JSON 后写出 `IB_CHEM_EXPLORER.html`。

内联数据的三个安全/体积处理：

1. `<` `>` `&` 编成 JSON `\u003c` / `\u003e` / `\u0026`（外加 U+2028/U+2029），HTML 解析器不会在数据块里看到 `</script>`，`JSON.parse` 又能完整还原。
2. pdftotext 的 CMSY10 私有区字形归一成可读符号（×、–、−），U+FFFD 连跑（单题最多 876 个）折叠成一个 `·`，删掉 `\x08` 等 C0 控制符。配合剔除译本，体积从 14.91 MB 降到 8.58 MB。
3. 220 份卷级评分标准只存一次（`volansMap`），不重复塞进共享同一试卷的每一行。

## 验证

```bash
cd qbank
.venv/Scripts/python.exe scripts/verify_ui.py          # 51 项，含语言闸门 / 脚本逃逸 / 1:1 join / PDF 落盘 / grid 回归
.venv/Scripts/python.exe scripts/verify_core.py        # 9 项，Scrapy 骨架
.venv/Scripts/python.exe scripts/verify_classify.py    # 31 项，分类产物（仍按 9,949 上游口径）
.venv/Scripts/python.exe scripts/verify_lang_equiv.py  # 10 项，译本判定
```

`verify_ui.py` 关键断言：恰好 2 个 `</script>`、数据块里零字面 `</script>`、JSON 可解析、5,970×36 行、3,401 答案、2,212 重排、153 词表、220 卷级、28 挂起、外语文件名零残留、`EXCLUDED_NON_ENGLISH.csv` 314 行合计 3,979、pipeline `9,949 − 5,970 = 3,979`、上游 13,678 / 972 不变、无 U+FFFD/控制符、所有本地 PDF 链接真实存在、无重复答案分配、`.page` 钉在全宽第 2 行、6 个一次性探针已清理。

真实浏览器（ego-browser / Chromium）已验证：桌面 1256×808 三视图、搜索 "molar mass"、快捷筛选 → 3,401 题、答案揭示 blur 解除、知识点 `Reactivity 1.1` 跳回筛选、明暗主题、390px 移动端列表 + 筛选抽屉、本地 PDF 与原始 URL 链接解析、剔除后「数据说明」表格与统计图正常。预览图见 `ui/preview-desktop.png` 与 `ui/preview-mobile.png`。

## 已知边界

- 28 个纯图像 PDF 未 OCR，不计入 5,970 题干；原始清单 `data/OCR_REQUIRED.csv` 仍为 38 行。
- 79.2% 的卷是 2010–2024 老考纲，知识点标签套的是 2025 新考纲 153 个编码，存在系统性域差；`decision=review`（4,347 行）应保持人工判断，别当定论。
- Paper 2/3 表格体 markscheme 常整卷折叠成单个 qnum，逐题答案缺失时用卷级全文兜底；要逐题定位需给 `text_to_questions.py` 的 QDOC 加 `^(\d+)\.\s+\([a-z]\)` 子项锚点。
- LaTeX 符号字体个别字形（如 CMSY10 的 ×）在 `pdftotext -enc UTF-8` 下可能输出替换符，已在 UI 层折叠为 `·` 显示；这是码位映射，不是 OCR 问题。
- 「卷级答案 4,654」指 4,654 道题所在文件有卷级兜底，不是 4,654 份答案卷；实际答案卷 220 份。
