# QBANK V2 题库 · 使用说明

V2 是从 PDF 原文档重头构建的第二代题库。第一代（`QUESTIONS.csv` 13678 行）用
`pdftotext -layout` 把 PDF 当一维字符流 + 正则按 `^(\d+)[.)]` 切题，44% 的行根本不是题目、
化学式下标丢失、谱图/结构式变乱码——**不可逆**。V2 改为「页面位图 + 连续题号 Viterbi 全局解码
+ 按 (page, y) 裁图 + 视觉模型按阅读顺序忠实转录」，方法全文见 [SEGMENT_V2_PLAN.md](SEGMENT_V2_PLAN.md)。

> 状态：stage1 `--all-needs-vlm` 已收敛，`FINAL_DELIVERY.json` 已写（英语
> needs_vlm 3748/3748）；stage2 `--all-crops` 后台补转录 needs_vlm=False 的纯文字题。
> 当前口径见 `data/v2full/QBANK_V2_STATS.json` 与下方 §2；转录推进时
> `vlm` 行数会持续上升、`low_untranscribed` 持续下降。
> 用 `python -B scripts/finalize_qbank_v2.py --check` 随时看收敛进度。

> **m03570 · 非英语译本只从「本地转录任务」剔除，题库不删数据。**
> es/fr/de 是同一套英语卷的官方多语译本（[LANG_EQUIV_REPORT.md](LANG_EQUIV_REPORT.md)
> 五层证据：314/314 文件名标记一致、30/30 考季目录英语卷共址、313/314 有英语孪生、
> TZ 精确配对 98.06% 同题号、78.5% 共享 ≥2 个数值 token）。三层口径必须分清：
>
> | 层 | 状态 | 说明 |
> |---|---|---|
> | 展示层 `IB_CHEM_EXPLORER.html` | 早已剔除 | 默认只显示英语题 |
> | 数据层 `QBANK_V2.csv` | **保留全部 11557 行** | 每行打 `language=en/non-en`，`WHERE language='en'` 可过滤；译本是同题异译，不删数据 |
> | 本地转录任务 `transcribe_vlm.py` | **m03570 起剔除** | `--all-needs-vlm` / `--all-crops` 选图时读 `EXCLUDED_NON_ENGLISH.csv` 跳过 314 个译本文件的裁图，不再烧 GPU 重复转录同题；日志 `SKIP non-English official translations: 6995 -> 3760 paths`（剔掉 3235 张） |
>
> 同步把 `finalize_qbank_v2.py --scope goal` 的收敛分母从 `6983`（含 3235 译本）
> 改为 **3748 张英语 needs_vlm 裁图**——否则长跑跳过译本后守护进程永远等不齐、
> `FINAL_DELIVERY.json` 永不触发。`--scope all` 仍保留 11557 全真题双口径。
> 已完成的译本转录仍在 `VLM_TRANSCRIPTS.jsonl` 里留档，不回滚、不重跑。

> **跨项目方法论在 [PLAYBOOK.md](PLAYBOOK.md)。**
> 本文是「这个项目现在是什么、数字从哪来」的使用说明；`PLAYBOOK.md` 是「下次遇到同类
> 问题按什么顺序想、按什么顺序做」的复用手册（10 条方法论 + 七阶段工作流 + 按类别的
> 踩坑表 + 新项目起手 checklist）。两文分工：查现值看本文，照抄流程看 PLAYBOOK。

## 1. 文件在哪

主产物目录 `qbank/data/v2full/`：

| 文件 | 内容 |
|---|---|
| `QBANK_V2.csv` | 题库主表，11557 行 × 34 列（UTF-8 BOM，Excel 直接打开） |
| `QBANK_V2.jsonl` | 同数据逐行 JSON，供程序流式读取 |
| `QBANK_V2.db` | SQLite，`questions` 表 + 2 索引，供 SQL 查询 |
| `QBANK_V2_STATS.json` | 构建统计（分层、语言、答案来源、结构闸门） |
| `QBANK_V2_UNMATCHED.csv` | 没配到逐题答案的行（卷级兜底或空缺） |
| `BOUNDARIES.jsonl` / `BOUNDARIES.csv` | 16627 条逐题边界（含被排除的答案侧/参考行），带页码与 y 坐标 |
| `crops/<stem>/qNNN.png` | 逐题裁图，11557 道真题一一对应，0 缺失 |
| `VLM_TRANSCRIPTS.jsonl` | 视觉模型结构化转录（增量累积） |
| `REVIEW_QUEUE.jsonl` | 人工/低置信队列（低置信、碎片、schema/LaTeX 校验失败）：对应裁图的 **VLM 转录被拒**，边界行仍以 `native_fallback` 低质量题干保留在题库（不丢题）；答案侧裁图本就被排除，见 §5.1 |
| `FINAL_DELIVERY.json` | 收敛到阈值且 6 闸门全绿时才写，供最终验收 |
| `IMAGE_VIEWER.html`（工作区根） | **图像真相层查看器**：单文件离线网页，逐题位图 + 文字同屏、可筛选/搜索/溯源，浏览器直接打开，零网络零依赖 |

## 2. 数据口径（数字都有出处）

```
PDF 原文档                     977 份（ibdocs 907 / smashing 51 / iblaurel 17 / crush 2）
BOUNDARIES 逐题边界           16627 条 / 877 个文件 / perfect_chain 99.20%
  − 答案侧 PDF（markscheme/answer） 4972 条   ← 这些是评分标准，不是题目
  − 非真题文档（data book / guide / IA 表 / syllabus 条款） 98 条
= 真题库 QBANK_V2             11557 行
```

98 条来自 4 个 PDF（清单见 `data/EXCLUDED_NON_QUESTION.csv`）：
`Chemistry data book 2025_gdrive.pdf` 23、`IB Chem Guide 2025_gdrive.pdf` 10、
`same book but 2 pages per sheet (215 pages)_1c11aa28.pdf` 25（IA 个人规划表）、
`syllabus click here_fce512b4.pdf` 40（syllabus 安全条款）。前两个在旧路线已排除，
后两个 `source=smashing_science` 被 m04068 新发现并排除（旧 `source=="crushchemistry"` 判定漏掉 65 行）。

为什么排除答案侧：MCQ 列式答案表 `1. C  16. B  31. B` 会被 Viterbi 当成 1..N 题号切成伪题，
VLM 把裁图转录成 `stem='A'`/`'12. C'`。答案不丢——答案通过独立的
`PAIRS.csv` + `VOLUME_ANSWERS.csv` 按 `(question_file, qnum)` 精确 join 进来。

答案配对可靠性：`BOUNDARIES` 与 `PAIRS.csv` 按 `(file, qnum)` join 3432 组，题干 token-Jaccard
平均 0.826 / 中位 0.903，`>=0.30` 占 97.7%，`<0.05` 仅 13 组。Viterbi 真 1..N 题号与旧答案键对齐可靠。

## 3. 34 列字段

| 列 | 含义 |
|---|---|
| `qid` | `V2-<sha1(filename)[:12]>-<qnum 三位数>`，全局唯一、跨重建稳定 |
| `source` / `file` | 来源站点 / PDF 文件名 |
| `qnum` | Viterbi 解码出的真题号（连续 1..N） |
| `session` / `paper` / `level` | 考季 / 卷别（paper_1/1a/1b/2/3）/ HL·SL·unknown |
| `language` | `en` / `non-en`；非英语是同一套卷的官方译本，可按需过滤 |
| `stem` | 题干文本（VLM 忠实转录 或 原生文本兜底） |
| `options` / `formulas` / `chart` | 选项、化学式/方程、图表描述（JSON/文本）；`options` 在 m05089 后也从原生文本层回写（见 §10.9），`formulas` 仍只由 VLM 产出 |
| `structures` | **恒为 `[]`**（硬禁，见 §5）；`structure_captions` 为可读文字描述 |
| `structure_mode` / `structure_truth` | `unsupported_structure` / `crop_bitmap` 或 `none` / 空 |
| `marks` | 分值序列（如 `[1] [2] [1]`，一题多个小问就多段，**不是总分**）；原生文本层能抽到的只是「本页可见小问」的**下界**；卷面本身不印分值的 Paper 1/1A 留空，页脚页码一类脏值在 m05089 后置空 |
| `answer` / `answer_type` / `answer_source` / `answer_confidence` | 答案及来源（`pairs_exact` / `volume_letter` / `iblaurel_key` 等） |
| `stem_source` / `quality` | `vlm`/`high` 或 `native_fallback`/`low_untranscribed` |
| `has_visual` / `vlm_confidence` / `notes` | 是否含图形 / 转录自报置信度 / 备注 |
| `page_start` / `y_start` / `page_end` / `y_end` | 题目在 PDF 里的页码与纵坐标（可回溯） |
| `n_gfx_objects` / `crop` / `pdf` / `url` | 矢量对象数 / 裁图相对路径 / 本地 PDF / 原始 URL |

## 3.1 图片怎么保留（转录只出文字，图不丢）

**VLM 转录层输出纯文字 JSON，转录记录里没有任何图像或 base64 字段**
（实测 `VLM_TRANSCRIPTS.jsonl` 全量记录，图像字段 0）。图片另走一条**无损位图链路**保留，
文字只是它的可检索索引。三层各自独立、互相补齐：

| 层 | 载体 | 规模 | 说明 |
|---|---|---|---|
| L0 矢量原件 | `data/pdfs/<source>/*.pdf` | 977 份 / 1.4 G | 含全部谱图、结构式、表格矢量对象，`pdf` / `url` 逐题溯源 |
| L1 逐题裁图（**真相层**） | `data/v2full/crops/<stem>/qNNN.png` | 16627 张 / 2.0 G | 连续题号 Viterbi 解码出几何边界后，pypdfium2 从 PDF 渲染 1191px 宽 PNG，跨页题纵向拼接 |
| L2 VLM 文字（**索引层**） | `VLM_TRANSCRIPTS.jsonl` | 文本 | qwen2.5vl:7b 读位图产出题干/选项/化学式/图表描述/置信度 |
| L3 题库索引 | `QBANK_V2.csv` 34 列 | 11557 行 | 每行用 `crop` / `pdf` / `url` / bbox 把三层钉在一起 |

- **为什么必须保留位图**：化学题的谱图、结构式、能量曲线、数据表格是矢量图形，born-digital
  PDF 的原生文本层读不出（旧路线里变成 `109876543210`、`H3C CH3 C A. C Cl Br` 这种乱码）。
  几何裁图无损保留一切视觉信息；VLM 读位图产出可检索文字。要检索用文字，要核对图形用位图。
- **每行 100% 落实**：`crop` 11557/11557 非空且文件存在；`pdf` 11557/11557 存在；
  `page_start/y_start/page_end/y_end` bbox 全填充；`n_gfx_objects` 标含图量；
  `has_visual` / `structure_mode` / `structure_truth`（`crop_bitmap`）标视觉真相归属。
- **结构式不假装有 SMILES**：本机无 OCSR/RDKit 校验器，`RESPONSE_SCHEMA` 把 `structures`
  硬禁为 `maxItems:0`，含结构题标 `unsupported_structure` + `structure_truth=crop_bitmap`，
  **裁图即唯一结构真相**；VLM 只给可读文字 caption，不编机器可读化学记号。
- **看得到**：打开工作区根 `qbank/IMAGE_VIEWER.html`（`file://` 直接开，零网络）。左栏 11557
  题虚拟列表，默认筛「带图」6991 题；右栏同屏展示「① 位图真相层 / ② 文字索引层 / ③ 溯源」。
  「图像怎么保留」页有三层说明、字段对照表和 Q39 ¹H-NMR 的位图 vs 文字对照。
  重建命令见 §6：`python -B scripts/build_v2_viewer.py`。

## 4. 质量分层（round-6 历史快照；当前值见 `QBANK_V2_STATS.json`）

| 层 | 行数 | 说明 |
|---|---|---|
| T1 `vlm` / `high` | 366（round-9，持续涨） | 视觉模型忠实转录，带完整下标/选项/公式，最高可信 |
| T2 原生文本 + 有答案 | 4674 | 题干是 PDF 原生文本层（可能乱序/缺下标），但配到了答案 |
| T3 原生文本、无答案 | 6501 | 待 VLM 补齐 |
| T4 极短待转录 | 20 | 待 VLM 补齐 |

- `with_answer` 3681：`mcq_letter` 3611 / `markscheme_text` 43 / `iblaurel_key` 27（`answer_source`：`pairs_exact` 3584 + `volume_letter` 97，`volume_fallback` 已于 m03600 归零）
  （m02977 从两份 Paper 1A markscheme 答案表 + 两份 iBLaurel `Mark scheme — Section A` 表补了 140 条字母答案）。
- 已转录的 280 行里带答案的 102 行，**101/102 有 ≥3 个选项**，答案全部 `pairs_exact` 精确命中。
- 转录质量：置信度 `{1.0:268, 0.9:12}`，`_validation=pass` 全覆盖，`structures` 非空 0，
  `has_visual` 193（含谱图/结构式，裁图为唯一真相），空题干 0，裁图 0 缺失。
- 分布：`en 6208 / non-en 5349`（46.3% 官方译本，见 [LANG_EQUIV_REPORT.md](LANG_EQUIV_REPORT.md)）；
  `ibdocs 10736 / smashing_science 508 / iblaurel 313`；`HL 6308 / SL 4719 / unknown 530`。

### 4.1 V2 相对旧路线的量化增益（408 对同一题的 native_text ↔ VLM 逐字配对）

把 `BOUNDARIES.jsonl` 的 `native_text`（旧 `pdftotext` 路线的产物）与同一裁图的 VLM `stem`
按 `(file, qnum)` 精确 join 408 对，逐对比对：

| 指标 | 旧原生文本 | V2 VLM | 结论 |
|---|---|---|---|
| 含 PUA 私有区 / U+FFFD 乱码 | 39 (9.6%) | **0** | 39/39 全被清理 |
| 含 ≥8 位坐标/页码数字串 | 15 | **0** | 谱图坐标/版权码消失 |
| 用真 Unicode 下标（₂₃…） | 无 | 120 (29.4%) | 化学式下标忠实还原 |
| 有 ≥3 个 A–D 选项 | — | 356 (87.3%) | 选项完整 |
| 题干含 `?`（是真问句） | — | 324 (79.4%) | 不再把导航头/答案键当题干 |

两条实证（旧 → 新）：

- `Was kann die Menge ... CS(g) ... 23. 2 Gleichgew`（题号插进化学式中段、下标丢失）
  → `23. Was kann die Menge an vorhandenem CS₂(g) ... im Gleichgewicht`（CS₂ 下标还原、语序归位）
- `Das System 2A (g) B (g) 3C (g) ...`（私有区箭头、缺 `+`）
  → `Das System 2A(g)⇌B(g)+3C(g) ...`（真平衡箭头与加号）

这正是 m01442「推倒重来」的核心验收：旧路线丢的是**版面/几何/符号**信息，V2 用位图 + 视觉模型
按阅读顺序把它补回来，不是换个正则能修的。

### 4.2 答案 ↔ 转录选项语义自洽（round-9 审计实测，366 条 VLM 行）

round-2 只证过「Viterbi 题号与旧答案键 qnum 对齐」（token-Jaccard 97.7%），没验**语义**。
round-9 补上最后一环：把 VLM 转录出的 A–D 选项集，与 join 进来的 MCQ 答案字母逐条比对：

| 指标 | 值 |
|---|---|
| VLM 转录行 / 其中 `mcq_letter` | 366 / 138 |
| 成功解析出 ≥3 个选项 | 136 |
| **答案字母落在该题选项集内** | **136/136 = 100.0%** |
| 答案字母越界（不在 A–D 选项里） | 0 |
| 答案不是单个 A–D 字母 | 0 |
| 选项字母数分布 | `{4:362, 1:3, 0:1}` |
| 转录自报置信度 | `{1.0:354, 0.9:12}` |
| 「题干长得像答案键」的 VLM 行 | 0 |

决定性结论：答案 join 不只是编号对齐，转录出的选项集与配到的答案字母**语义完全自洽**；
答案侧的伪题（§2 排除项）没有漏进 VLM 题干。`needs_vlm` 选择谓词 bug 亦经证伪——
`BOUNDARIES.jsonl` 里该字段是 Python **bool**（`{True:9876, False:6604}`，不是字符串），
`transcribe_vlm.py` 用真值判断 + `finalize_qbank_v2.py` 用 `str().lower()` 判断，两者一致，
与运行 job 的 `SKIP answer-side crops: 9876 -> 6995 paths` 完全对得上，无口径冲突。

### 4.3 非英语官方译本的 VLM 转录质量（round-12 审计实测，489 条有效转录）

round-5 决定「保留全部官方译本并打 `language` 标，不中断 60h 长跑」。round-12 用
`EXCLUDED_NON_ENGLISH.csv`（314 个译本文件）把已落地的 VLM 转录按 `(file,qnum)` 精确
分成 en / non-en 两组，逐条核对质量闸门指标：

| 指标 | en（247 条） | non-en（242 条） |
|---|---|---|
| 平均自报置信度 | 0.990 | **0.996** |
| 解析出 ≥3 个 A–D 选项 | 176（71.3%） | **226（93.4%）** |
| 空题干 / `structures` 非空 / 低置信(<0.2) / 碎片题干 | 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 |
| `has_visual` / 带 `formulas` | 151 / 97 | 161 / 148 |
| 平均题干长度 | 187 字符 | 190 字符 |

`unmatched = 0`（全部转录都能落到边界键），说明语言标记覆盖完整。译本组置信度、
选项完整率、公式还原率均不低于英语组（选项率更高是因为译本以 Paper 1 MCQ 为主，
英语组含更多 Paper 2 结构化题，不是质量差）。**结论：把 46.3% 官方译本继续转录并
保留在库里是正确决策**，消费侧按 `WHERE language='en'` 过滤即可，无需为口径再 kill 长跑。

同轮对 round-11 收敛守护做完成链验收（`watch_convergence.py` + `finalize_qbank_v2.py`
静态契约 + 真实运行痕迹），**10/10 PASS**：`parse_finished()` 认 driver 的 `WROTE` 收尾行、
已无裸 `TRANSCRIBE_EXIT=` tail 判据、`converged -> finalize` 子进程、`FINAL.exists()`
幂等短路、`LONG_RUN_ENDED` return 2 兜底、`converged and all_green` 才写
`FINAL_DELIVERY.json`、`--scope goal` 默认、daemon 已产生 ≥2 条轮询（04:48:20 /
04:51:22，间隔 182s 证明跨 tick 存活）、5.x% 时 `FINAL_DELIVERY.json` 与
`_WATCH_NOTE.txt` 均正确不存在。即最终交付落地已与 goal 轮次完全解耦。

## 5. 两道质量硬闸门（用户 m01910 / m02013 要求的落地）

1. **结构式不由模型编造**：`RESPONSE_SCHEMA` 把 `structures` 设 `maxItems:0` 硬禁；本机 win-arm64
   装不上 RDKit / MolScribe / DECIMER（无 win_arm64 轮子），所以 VLM 输出的 SMILES 无法校验 =
   下游会当真，宁可显式 `unsupported_structure` 也不让模型编。含图形的题以 `crop` 位图作唯一结构真相。
   Phase-2 路线（WSL2 aarch64 + OCSR + RDKit canonicalize）未做前，该字段不得当结构化数据用。
2. **temperature=0 不够，json mode 不保 schema**：改用 Ollama 0.40.13 的
   `format=RESPONSE_SCHEMA`（实测为真约束解码，对抗 prompt 也强类型）+ pydantic `Transcript(extra=forbid)`
   + `latex_lint()`（只查 `$` 奇偶与 `{}` 配平）+ **低置信/碎片闸门**（`confidence<0.2` 或导航头碎片）。
   校验失败重试 1–2 次后写 `REVIEW_QUEUE.jsonl`；被拒的是「这条 VLM 转录」，不是这道边界行——
   详见 §5.1。

### 5.1 REVIEW_QUEUE 不丢题（round-8 审计实测）

`REVIEW_QUEUE.jsonl` 在长跑期间**动态增长**（round-8 快照 68 行、round-10 快照 69 行），
拒因三类：①低置信/碎片（历史迁移，67 行）②`low confidence 0.00`（答案侧 markscheme，1 行）
③偶发 `HTTP Error 500`（真题裁图，重试 2 次后入队，1 行）。第 ③ 类是 Ollama/vision encoder
的偶发服务错误，不是系统性 aspect 缺陷（该裁图 1191×3268 经 `img_b64()` 缩放后尺寸正常），
占比极小、已进人工队列，后续重启如需重试可从队列取回。按 `(file,qnum)` 与
`BOUNDARIES.jsonl` / `QBANK_V2.csv` 三方对账（round-8 基线）：

- 68/68 裁图键都存在于 `BOUNDARIES`（边界没丢）。
- 65 个仍以 `native_fallback` 题干留在 11557 行题库里——**VLM 结果被拒，题目本身没被删**，
  只是 `quality=low_untranscribed`，待阶段 2 `--all-crops` 或人工复核补转录。
- 另外 3 个不在题库，全是答案侧 markscheme（如 `Chemistry paper 1A TZ1 HL markscheme_5769892f.pdf`
  q14 / `..._618b1643.pdf` q11 / `..._SL_markscheme_30f6c85f.pdf` q4），属 §2 已定义排除项，
  **不是真题丢失**。结论：`REAL question crops lost = 0`。

同时审计题库 `native_fallback` 极短题干（<25 字符）只有 5 行，全来自 Smashing 合订本
`Q# N/ IB Chem/...` 导航头与 1 行 iBLaurel 算式，均非答案侧/参考，量级极小且已由 VLM 队列覆盖。

## 6. 复现 / 增量推进

```bash
cd qbank
# 看收敛（几秒，只读）
.venv/Scripts/python.exe -B scripts/finalize_qbank_v2.py --check --scope goal   # goal③ 英语 needs_vlm 3748 张（译本已从队列剔除）
.venv/Scripts/python.exe -B scripts/finalize_qbank_v2.py --check --scope all    # 全真题 11557 张
# 增量重建题库 + 跑 6 闸门（不打断长跑）；收敛且全绿才写 FINAL_DELIVERY.json
.venv/Scripts/python.exe -B scripts/finalize_qbank_v2.py
# 长跑（已用代理装好 qwen2.5vl:7b 后在跑，断点续跑，可随时重启）
.venv/Scripts/python.exe -B scripts/transcribe_vlm.py --v2-dir data/v2full --all-needs-vlm --workers 4
# 阶段 1 收敛后，补齐 needs_vlm=False 的剩余裁图（同一断点续跑队列，自动跳过已完成）
.venv/Scripts/python.exe -B scripts/transcribe_vlm.py --v2-dir data/v2full --all-crops --workers 4
# 无人值守收敛守护（独立后台作业，与 goal 轮次/长跑完全解耦，纯 CPU/文件 IO、零 GPU）
.venv/Scripts/python.exe -B scripts/watch_convergence.py --self-test   # 几秒红/绿回路
.venv/Scripts/python.exe -B scripts/watch_convergence.py --once         # 单次只读轮询，零副作用
.venv/Scripts/python.exe -B scripts/watch_convergence.py --interval 180 # 守护循环（默认 180s）
.venv/Scripts/python.exe -B scripts/build_v2_viewer.py          # 重建图像真相层查看器 IMAGE_VIEWER.html
.venv/Scripts/python.exe -B scripts/verify_v2_viewer.py          # 查看器 22 项断言
# 实时进度仪表盘（纯只读，零 GPU 触碰）
.venv/Scripts/python.exe -B scripts/progress_dashboard.py --once                     # 终端一次性快照
.venv/Scripts/python.exe -B scripts/progress_dashboard.py --port 8767 --refresh 10   # HTTP 服务，浏览器打开 http://127.0.0.1:8767/
```

`watch_convergence.py` 解决一个真实缺口：③ 是 60h 级硬件受限作业，goal 轮次（12 轮）用完后
没人再调用 `finalize_qbank_v2.py`，即使长跑收敛也不会写 `FINAL_DELIVERY.json`、不会重建最终题库。
守护作业每 180s 跑一次 `finalize_qbank_v2.py --check --scope goal`（只读、不碰长跑、不占 GPU）：
- `--scope goal` 覆盖 ≥99% → 调一次 `finalize_qbank_v2.py`（重建题库 + 6 闸门 + 写
  `FINAL_DELIVERY.json`）后退出，`FINAL_DELIVERY.json` 存在即幂等空转（return 0）。
- 长跑日志出现 driver 自己写的 `WROTE ... records N ok ... elapsed` 收尾行、但收敛仍 False →
  finalize 一次 + 写 `data/_WATCH_NOTE.txt` + return 2 提示人工。
- 收尾判据只认重定向日志里的 `WROTE`/`TRANSCRIBE_EXIT=`，**不认**启动器 echo 到 job stdout 的
  `TRANSCRIBE_EXIT=`（实测 `grep -c` = 0，是 round-11 红回路抓到的 false-negative，已修）。

7 道验证闸门：`verify_core` / `verify_classify` / `verify_ui` / `verify_lang_equiv` /
`verify_segment_v2` / `verify_qbank_v2`（72 checks）/ `verify_v2_viewer`（22 checks），全绿。

## 7. 已知边界

- 38 个纯图像 PDF（2025 新考纲 M26 卷，`data/OCR_REQUIRED.csv`）挂起未 OCR。
- `needs_vlm=False` 的 4427 道真题当前仍是原生文本兜底（化学式可能破碎如 `2HO(l)`），
  待阶段 2 的 `--all-crops` 全量 VLM 补齐。
- 88.8%（旧口径）/ 79.2%（过滤后）老考纲卷套 2025 新考纲知识点标签，存在域差。
- Smashing 合订本题号不连续（`Q# N`），`ib_qhash` 族单独处理；少数非标准 aspect 裁图走
  `img_b64()` padding/缩放后仍可能进 REVIEW_QUEUE。
- 单 GPU + 单 llama.cpp runner：稳态约 0.072 img/s、约 12 tok/s，加并发无增益，全量属 60h 级
  断点续跑作业（`VLM_TRANSCRIPTS.jsonl` 增量落盘、REVIEW_QUEUE 逐条即时落盘，中途崩溃零丢失）。
  round-10 硬件层只读观测：`nvidia-smi` 报 GPU-Util 92–96% 却锁在 **P8 / SM 669–734 MHz（max 3003）/
  4–9 W / 41°C**，`dmon` 6 采样一致，`-q -d PERFORMANCE` 里 HW/SW Thermal/Power Slowdown、
  SW Power Cap 全 `Not Active`、计数器 0；`ollama ps` 显示 runner `100% GPU`、CONTEXT 4096。
  即**非节流/非过热/非降频惩罚**，是 WDDM + 该 Spark 驱动的低 P-state 算力上限，属吞吐天花板而非故障；
  20s 内转录 +1 条、无 stall。按 stuck-gate「先测数字再判断」，不贸然改电源策略/重启 runner（会打断
  60h 长跑、收益不确定），仅记录为本机边界。
- 长跑操作守卫（round-8 实测）：C 盘余 533G / `crops` 2.0G / `VLM_TRANSCRIPTS.jsonl` 512K，
  转录增量是文本级、远小于裁图，无写满风险；`finalize_qbank_v2.py` 仅在 `--scope goal`
  覆盖 ≥99% 且 6 闸门全绿时才写 `FINAL_DELIVERY.json`，覆盖率 5% 时该文件正确不存在（PASS），
  不会提前误触发最终验收。round-10 对收敛计数正确性做红回路：`finalize_qbank_v2.py:94-96`
  的 `hit(r)` 用 `(stem, qNNN.png)` 子串匹配，理论上若两个 stem 互为子串会虚高——实测
  870 个文件 → 870 个唯一 `sname()[:56]`、**0 个目录碰撞、0 对子串 stem**；把 537 个
  done 路径解析成精确键后逐条比对，`--scope goal` 子串 388 / 精确 388、`--scope all`
  子串 454 / 精确 454，**两口径 DIFF 均为 0**，收敛守护不存在虚高计数。
- 译本冗余已知（round-5 决策保留）：goal③ 6983 张里 non-en 官方译本 3235 张（46.3%），
  与英语卷同题异译（[LANG_EQUIV_REPORT.md](LANG_EQUIV_REPORT.md) 证 98.06% 同题号）。按
  m01442「把题目逐个分出来」意图保留并打 `language` 标，可在消费侧 `WHERE language='en'` 过滤；
  不擅自中断 60h 长跑。


## 8. 实时进度仪表盘（m03756）

`progress_dashboard.py` 给长跑一个「打开就能看」的视图，纯只读、零 GPU 触碰、不写任何产物文件，
与 `bash-f57269f0c87b45fe`（转录长跑）、`bash-011c9bea3bdb4947`（收敛守护）完全解耦。

- 浏览器：启动后打开 **http://127.0.0.1:8767/**，默认每 10 秒自动刷新
  （`--port` / `--refresh` 可调）。大号百分比 + 进度条、6 张统计卡（剩余题数 / ETA / REVIEW
  人工队列 / GPU 利用率 / 显存 / 最终交付状态）、本轮队列光标、三道 SKIP 闸门日志、收敛曲线、
  最近转录样例、纸感/深色双主题、移动端单列无横向溢出。
  m03903 新增：**本轮累计 OK/REVIEW/ERR**（读全日志，不是 400 行尾部窗口）、
  **覆盖分解**（真 VLM 转录 vs 闸门拒收计入 covered）、**尾部样例误导提示**。
- 终端：`--once` 打印一次性快照（进度条 + 速率 + ETA + 进程/GPU 状态 + 本轮累计 +
  覆盖分解 + 最近 5 条样例），几秒返回；`--once --json` 出同一份 JSON。
- 数据口径：收敛分母取 `--scope goal`（英语 `needs_vlm` 目标 3748，与 `finalize_qbank_v2.py`
  同口径）；速率/ETA 用 `logs_watch_convergence.txt` 的守护轮询历史算，并做 **reset-aware**
  处理——m03570 把分母从全语言 6983 切成英语 3748 时 covered 会骤降，sparkline 只取最后一段
  单调递增区间，避免算出负速率/负 ETA。
- 数据源全部只读：`logs_transcribe_full.txt`（本轮 `[n/m] OK/REVIEW/ERR` 光标）、
  `logs_watch_convergence.txt`（每 ~185s 一条轮询）、`VLM_TRANSCRIPTS.jsonl` /
  `REVIEW_QUEUE.jsonl` 行数、`nvidia-smi` 瞬时状态、`EXCLUDED_NON_ENGLISH.csv`；
  `GET /api/progress` 返回同一份 JSON，便于自行接别的面板。
- 现场复核（15:56，`--once` 与 `/api/progress` 一致）：约 49% 覆盖、剩余约 1900 题、
  ETA 数小时、长跑进程/守护进程均「活跃」、`FINAL_DELIVERY.json` 正确未生成、
  GPU ~90% / ~9.4G / P0。仪表盘作业 `bash-dbd7bce018d4462d` 持续运行（m03903 补丁后重启）。

- **m03903 口径修正**：`validation/extraction failed after 2 tries` 集中在长跑尾部撞上
  Smashing 合订本/ESAT 题册的目录头、导航页、答案键碎片，被 `looks_fragment()` 与
  `LOW_CONF=0.2` 正确挡下；前 1800 条约 96% 是 OK。旧版只显示尾部 `samples[-5:]`，
  视觉上像「全部失败」。现在页面同时给出全日志累计与即时覆盖分解：
  `covered = 真 VLM + 闸门拒收(REVIEW 计入 covered)`，并注明上方大百分比取自守护轮询
  （约 2 分钟滞后），不与即时分解混算。被拒的是「这条 VLM 转录」，题目仍以
  `native_fallback` 留库且 crop 位图存在。


## 9. V2 刷题网页：数据源整体切换与重新归纳重算（m04373）

用户目标：把「题目 / 答案 / 搜索 / 分类」全部改由**新的 V2 英语题库**驱动，重新归纳重算，
使网页真正能用于刷题。旧的 `IB_CHEM_EXPLORER.html` 挂在 `QUESTIONS.csv → PAIRS.csv` 脏管线上、
`IMAGE_VIEWER.html` 只是查看器没有做题流程，两者都不再作为数据源。

### 9.1 唯一数据源与重算产物

| 文件 | 内容 |
| --- | --- |
| `data/v2full/QBANK_V2.csv` | 取 `language='en'` 的 **6208 行**（全库 11557 行），34 列，每题带 `crop/pdf/url/bbox` |
| `data/v2full/V2_CLASSIFIED.csv` | **6208 行 / 35 列**，以 `qid` 为主键重算出的题型 + 知识点 |
| `data/v2full/V2_TOPIC_TAXONOMY.csv` | 153 个 2025 考纲受控标签（`Structure 1–3 / Reactivity 1–3`） |
| `data/v2full/V2_CLASSIFY_STATS.json` | 全量分类统计 |
| `IB_CHEM_STUDY_V2.html` | 单文件离线刷题页，8.91 MB，内联 **5689** 题（EN 6208 − 11 条伪题 − 508 条 Smashing 答案区切片） |
| `scripts/classify_v2.py` / `scripts/build_study_v2.py` / `ui/study_v2.template.html` | 重算脚本、页面构建器、UI 模板 |
| `scripts/verify_study_v2.py` | 75 项断言 |

分类分两层重算，零云依赖、零新增第三方包：
- **L0 规则**（`classify_l0()`）：从 V2 的 `answer/stem/options/paper/level/marks` 直接判
  `form / cognitive / study_type / gradeable / rule_confidence`；选项解析
  `parse_choices()` 优先 VLM 结构化 JSON（≥3 项），退路是题干内联连续 `A. → B. → C. → D.` 切片。
  结果 `choices_src {none:2673, vlm:1629, inline:1906}`，高置信 5604 / 6208。
- **L2 语义**（本机 Ollama `nomic-embed-text`，768 维，`search_query: ` / `search_document: `
  非对称前缀）：6208 条题干对 153 个考纲标签余弦召回 top-3，
  `margin = top1 − top2`，`≥ 0.025` 标 `auto`，否则 `review`。
  结果 `topic_decision {auto:1730, review:4331}`、`margin_median=0.0124`、
  `strand {Structure:3085, Reactivity:2976}`。老卷套 2025 新考纲标签存在系统性域差，
  `review` 段诚实保留候选而非硬判。

### 9.2 判分口径（三态，不假装都能自动判）

| `study_type` | 行数 | 页面行为 |
| --- | ---: | --- |
| `graded` | 3611 | `answer` 是单个 A–D 字母（含 97 条从答案卷字母表重解析的 `volume_letter`），四选项 + 提交判分 + 即时对错反馈 + 写入答题卡 |
| `self_mark` | 2078 | 有 markscheme 文本、逐题答案块或连体重裁答案位图，但不是单字母，展开标准答案自评「答对了 / 需要复习」 |
| `reference` | 519 → 页面 0 | 519 是 `V2_CLASSIFIED.csv` 全库口径；study 页剔掉 11 条伪题与 508 条 Smashing 答案区切片后，剩下的每一道题都至少有字母答案、逐题答案块或答案位图 → 页面上 `reference` 归零，不再有「打开却无从核对」的题 |

答案可靠性由 `answer_source`（`pairs_exact` / `volume_letter` / 空）与 `quality` 徽标明示；
`volume_letter` 是从答案卷 PDF 按题号独立解析出的单题字母（`data/VOLUME_LETTERS.csv`，3360 条 / 96 份答案表），不再是整卷原文兜底。

**答案形态（m04050，与 explorer 的 `aform` 同口径）**：`QBANK_V2.csv` 的 `answer_type` 列只反映两文件配对血统，
看不见 `STRUCTURED_ANSWER_BLOCKS.csv` 与 `GLUED_ANSWER_SPLITS.csv`，曾导致 1974 条有逐题答案块的题在页面上显示「无」。现在 study 页的 `at` 由页面自身事实推导（`answer_form()`）：

| `at` | 页面题数 | 含义 |
| --- | ---: | --- |
| `mcq_letter` | 3611 | 有单字母答案文本（`pairs_exact` 3514 + `volume_letter` 97） |
| `exact_block` | 2041 | 有按题号精裁的逐题答案块位图（全库 2179 张块里 138 张所属题同时有字母答案，按 `answer_form()` 优先级归入 `mcq_letter` / `iblaurel_key`） |
| `iblaurel_key` | 27 | 答案来自 iBLaurel 讲义自带的练习答案键 |
| `glued_bitmap` | 10 | 题干与答案原本在同一张原图，答案部分已单独裁出 |

四种形态都可自评或判分；`none` 与 `reference` 自 m04820 起在页面上双双归零（剩下的 508 条 Smashing 合订本行本身是答案区切片，不是题，已被 `SMASHING_ANSWER_ONLY.csv` 剔除，详见 §10.8）。

### 9.3 页面功能

左栏：做题范围 chips、四个开关（只看错题 / 含图题 / 逐题配对 / VLM 高质量）、
7 个下拉（题型 / 认知层次 / 知识领域 / 知识主题 / HL·SL / 试卷 / 考季）、重置、
答题卡进度条与计数、分页题目列表（20/页）、153 标签考纲词表（点击即筛选）。
右栏：题头徽标、题干、**位图真相层**（`crop` PNG，带 loading/success/error 状态）、
化学式 / 结构描述 / 图表 / top-3 知识点候选折叠区、三态做题区、
溯源（PDF 原件 + crop + 原始 URL + 页码与 bbox）、上下题导航。
全文搜索覆盖题干 / 选项 / 化学式 / 图表描述 / 知识点 / 卷名，110ms 防抖；
快捷键 ←/→ 翻题、A–D 选项、Enter 提交；`localStorage` 存作答与错题本；
paper / bench 双主题、390px 移动端抽屉。

**题干页面 chrome 清洗**：`build_study_v2.py` 的 `display_stem()` 逐行剔除
Smashing 合订本 `Q# N / IB Chem/… / www.SmashingScience.org / Was not published` 页头、
内联 A–D 选项尾巴与孤立题号行；文字层只剩页头的 **467 行**诚实标注
「完整题目见下方裁图位图 / PDF 原件」，位图仍是唯一结构真相。
断言：空题干 0、页头零泄漏、内联 A 尾 0、这些行 crop 100% 在盘。

### 9.4 验证与复现

```bash
cd qbank
.venv/Scripts/python.exe -B scripts/classify_v2.py                      # L0 + L2 全量重算
.venv/Scripts/python.exe -B scripts/build_study_v2.py                   # 构建页面
.venv/Scripts/python.exe -B scripts/verify_study_v2.py                  # 75 checks
# 八道闸门
for s in verify_core verify_classify verify_ui verify_lang_equiv \
         verify_segment_v2 verify_qbank_v2 verify_v2_viewer verify_study_v2; do
  .venv/Scripts/python.exe -B "scripts/$s.py" || exit 1
done
```

`verify_study_v2.py` 75 项覆盖：EN 6208 / 装载 5689（剔除 11 条伪题 + 508 条 Smashing 答案区切片）/ qid 唯一、分类 35 字段 + top3 全填、三类 study_type 与五类答案形态分布、
`method` 以 `nomic-embed-text` 开头、三态计数、gradeable 3611、taxonomy 153、
内联 JSON 可 `json.loads`、5689 张 crop 全部在盘、零 image/base64 泄漏、答案形态四类分布（`none` 与 `reference` 归零）、
UI token、两脚本 `compile()` + main guard、题干清洗 5 项、C2 无一次性脚本。
真实 Chromium 复验：桌面 1256×808 与移动 390×844，`scrollWidth == clientWidth`（`over=0`）、
`rows=5689`、位图 `1191px` 加载成功、判分正确/错误路径、错题本筛选、
知识点筛选、三态视图、主题切换、关于页、重置，`localStorage` 交付前清空。

### 9.5 边界

- `image/base64` 不进页面内联数据，图片走 `crop` 相对路径的四层链路；结构式不转 SMILES。
- `native_fallback` 2814 行的文字层质量低于 VLM 转录，页面靠位图兜底并标 `quality`。
- 「2025 考纲标签」对 2010–2024 老卷存在域差，`review` 段只给候选不硬判。
- 仍按用户指示挂起：1999–2009 公开真题补齐 (m03443)、外语译本补跑
  (m03570 / m03737)、38 份纯图像 PDF 的 OCR、stage2 纯文字补转录断点
  （`logs_transcribe_full.txt` + `VLM_TRANSCRIPTS.jsonl` 保留可续）。

## 10. 位图阅览台 V2：全题位图、转录仅作索引、结构化答案精裁（m04855 / m04864 / m05055 / m05248 / m05506 / m05768 / m05962 / m08952 / m09361）

最终交付页：[IB_CHEM_EXPLORER_V2.html](IB_CHEM_EXPLORER_V2.html)。它复刻第一版 `IB_CHEM_EXPLORER.html` 的纸感双主题、三栏、facet、虚拟列表、揭示答案与数据说明，但数据源、分类、题目显示、答案裁图全部按 V2 重新归纳重算。旧 `IB_CHEM_STUDY_V2.html` 和 `IMAGE_VIEWER.html` 保留作可复现历史产物，不再是最终浏览形态。

### 10.1 显示规则与数据口径

| 项目 | 值 | 规则 |
| --- | ---: | --- |
| 源真题库 `QBANK_V2.csv` | 11,557 | 全语言 |
| 英语题（V2 分类源） | 6,208 | `language == 'en'` |
| SmashingScience 伪题 / 说明页剔除 | −508 | 492 内嵌评分标准页 + 16 书前说明/导航页 |
| 答案/笔记伪题剔除 | −11 | iBLaurel 同册答案段 + 评分笔记；m04500 重分段后原 78 条名单里 67 条变回真题，名单裁到 11 条 |
| 本页实际题目 | **5,689** | `6,208 英语 − 508 Smashing − 11 答案伪题`，逐题裁图 5,689/5,689 在盘 |
| 所有题目 · 位图显示 | **5,689** | 题干裁图已含选项 / 图谱 / 结构式；转录文字不进 DOM，只做搜索与分类 |
| 选择题 · 字母答案 | 3,510 | 严格 `form == 'mcq_single'`：点一下揭示一个标准答案字母，不列选项文字 |
| 内联数组列 | 54 | 在 51 列基础上新增 `ansmode` / `anspdf` / `anspages` |

User said (m05768): 选择题转录文字仍有 `3+−2+Ö` / `(cid:30)` 一类化学符号乱码，且题干图片本身已包含 A/B/C/D 选项，于是全部题目统一回到逐题裁图，删掉文字题干与选项列表。转录文字只保留在 `q` / `ans` 字段供 `BLOBS` 搜索与 L0/L2 知识点分类，不再写进页面 DOM。MCQ 判据仍是严格 `form == 'mcq_single'`（3,510 道），只用来决定答案区是否显示字母；另外 1,319 道带字母答案的非选择题是 Paper 2/3 卷级 `volume_markscheme` 兜底值，继续用答案位图。页面没有选项按钮、没有自动判分、没有对错反馈；只有「揭示答案」和「手动标记已做」。

### 10.2 合订本内嵌评分标准页剔除与题↔答案配对（m05248）

`award` 字面几乎不在旧 `pdftotext` 文本层：答案表是矢量图形/位图，目标截图 `V2-877545645863-002` 的 `2020w to 2023w_969d63dd.pdf` p9 只有 `Mark Scheme` 页眉和 `Q# N/ Chem 1 IB Chem/YYYY/(w|s)/TZx/Paper N/Higher Level/Qm` 导航头。`qbank/scripts/detect_embedded_answers.py` 用三层证据替代单一 `award` 匹配：

1. 整页 `pdftotext` 找最后一个 `Mark Scheme` 段起点 `S`，文件判据 `S >= first_row_page - 1`，行判据 `page_start >= S - 1`；只看本页页眉会漏 p10/p11 续页。
2. 用 `(裁图目录, 文件名)` 复合键从 `VLM_TRANSCRIPTS.jsonl` / `REVIEW_QUEUE.jsonl` 取转录 notes，识别 `Award [N]`、`«»`、`✔`、`ALTERNATIVE`、计算式等评分标准签名；只用 basename 会被别处同名 `q002.png` 覆盖。
3. 从导航头解析 `(year, w→November / s→May, paper_N, HL/SL, qnum)`，在官方 ibdocs 卷里按考季过滤并用题干词 Jaccard 相似度 tie-break。

产物：`qbank/data/v2full/EMBEDDED_ANSWER_ROWS.csv` 492 行 / 13 文件；`EMBEDDED_ANSWER_PAIRS.csv` 136 行 / 78 道官方题。截图伪题 `V2-877545645863-002` 不再当题目，其 `q002.png` 挂回 `V2-10585a6ae974-003`（甲酸→甲酸甲酯产率题）。装配层补过 4 道空白主答案图，其中 2 道后来被 m05506 质量闸门降级为 PDF 原件，最终仍保留 2 张；`meta.embedded_fill_demoted = 2` 记录这个降级。

### 10.3 结构化长答答案精确块 / PDF 降级（m08952 / m09361；m05506 整页方案已 supersede）

User said (m08952): 「有很多结构化长答的题目答案对应都有问题」。随后两轮确认把范围钉死为「混合：精裁给图，其余降级 PDF」+「全部结构化/位图题」：`dmode == 'bitmap'` 的 2,035 行全部纳入，涵盖 Paper 1B/data-based、iBLaurel practice/uncertainties、old_syllabus_option 等；10 道 `Chem SL Paper 1 Leak` glued MCQ 保持 `_stem.png` / `_answer.png` 与 reveal 不变；分割、转录、分类、`qbank/data/v2full/QBANK_V2.csv` 11,557 行保持原状。

旧链路的污染来源已逐一定位：`qbank/scripts/build_explorer_v2.py` 曾用 `sorted(d.glob('q*.png'))[:1]` 把答案卷首张裁图当卷级兜底；`qbank/data/v2full/ANSWER_PAGES.csv` 的 m05506 `relocated_page` 把 714 行改显示整页答案图；`extraans` 合订本主图被当主答案；`A/B/C/D/A\nB/A\nA` 一类卷级文字答案混入 `ans` 搜索字段。m05506 的整页方案只是把 38px 通用说明条替换成整页图，整页里仍含多题评分标准，仍要解决「到底哪一段属于本题」。历史产物 `ANSWER_PAGES.csv` 与 `answer_pages/` 保留作 provenance，最终页面已撤掉整页/续页显示。

`qbank/scripts/rebuild_structured_answer_blocks.py` 用两套 qnum 锚点链做精确切块：官方 markscheme 的 `N. (a)` 连续链（跳过 p1–p3 general marking instructions，`x0 <= 230`）与 iBLaurel `QNNN.` 连续链。`pypdfium2` 统一 1-based 页码空间渲染整块，`pdfplumber` 提供 `top` 坐标。m09361 后 `ANSWER_PAGES.csv.answer_page` 只作弱排序 hint，不再因 `dist > 2` 或 hint 页晚于锚点页而硬拒；结束边界取页序上最近的后继任意 qnum 锚点（`next-any-anchor`），最后一题没有后继锚点时延伸到答案卷末页（`last-question-to-volume-end`），`MAX_PAGES = MAX_VOL_TAIL = 16` 放行合法长答案。`render_block()` 结束边距改为 `y_end - 1.5`，避免下一题 Q3 泄漏；单行答案白底 padding 到 `MIN_H=160`；移除 `png_ok()` 幂等短路，避免合法尺寸旧 PNG 编码旧几何。

产物 `qbank/data/v2full/STRUCTURED_ANSWER_BLOCKS.csv` 2,112 行，字段 `qid,file,qnum,answer_file,answer_pdf,decision,method,anchor_mode,chain_len,page_start,y_start,page_end,y_end,pages,hint,block_png,note,answer_pdf_url,reason`；`qbank/data/v2full/structured_answer_blocks/` 2,112 张逐题答案块 PNG（`decision` 全部为 `block`）。

`qbank/scripts/rebuild_iblaurel_answer_blocks.py`（m02570）负责第三条锚点链：iBLaurel 讲义的答案**与题目在同一个 PDF 内**（题目区在前、`Answers & mark-scheme notes` 节在后），不能走「题卷↔markscheme 两文件配对」。它用 `ANS_HEAD` 定位答案节页（`start_page()` 取「其后 6 页内不同题号数最多」的候选页，避开封面目录里的 `Mark schemes … 28` 行），再用五族锚点并集 `dotmark ^(\d{1,2})\.\s*\[\s*\d` / `mcqdot ^(\d{1,2})\.\s*[A-D]\b` / `dashletter ^(\d{1,2})\s*[—–]\s*[A-D]\b` / `aig ^A(\d{1,2})\s+[A-D]\b` / `qprefix ^Q(\d{1,2})[.)]` 加 `table` 族（三列表格按 `QCOL=55–95 / ACOL=100–145` 分列取编号与答案字母）逐题取 `(page, top)`；`anchors()` 保留每族每问**全部命中**而非 first-seen（练习题页面同样有 `5. B` 这类选项行，first-seen 会锁到题目页）；`STOP_RX` 用 `^final check` / `^mark schemes? [A-Z]?\d` / `^part [a-z] [—–-] mark` 提前截断，避免最后一题块吃到下一张答案表；`CROSS` 处理唯一一份跨文件配对 `IB-Chemistry-Uncertainties-Notes_15d71a40.pdf → IB-Chemistry-Uncertainties-Answers_f6c0e887.pdf`。

| 结果 | 行数 | 含义 |
| --- | ---: | --- |
| `block` / `exact_qnum_anchor` | **1,975** | 按题号锚点精裁本题评分标准块（官方 markscheme 与题卷两文件配对），页面显示逐题答案位图 |
| `block` / `iblaurel_answer_section` | **137** | m02570 新增：iBLaurel 讲义自身的 `Answers & mark-scheme notes` / `MARK SCHEME` 答案区按题号锚点精裁，答案与题目同在一个 PDF 的不同页 |
| `pdf_only` | **0** | m02570 后归零；此前 137 条降级全部升级为精确块 |
| `no_answer_doc` | 0 | m02570 前为 137（11 个 iBLaurel 讲义被误判为「无答案卷」，实际答案就在同一文件后半部分） |
| `no_qnum_anchor` | 0 | m02069 新增 `optsec` 族（老卷 Paper 3 按 `A1./B2.` 分节重编号）后归零 |
| `anchor_far_from_content_hint` | 0 | m09361 已取消旧 content hint 硬拒，不再产生 |
| `last_answer_may_continue` | 0 | m09361 已改为延伸到答案卷末页，不再产生 |
| `block_spans_too_many_pages` | 0 | `MAX_PAGES=16` 后仅异常超长卷才会产生 |
| `answer_pdf_url` 非空 | 2,112 | 全部 2,112 行都挂答案 PDF 原件链接（`pdf_only` 已归零） |
| `RENDER_BAD` | 0 | 2,112 张 PNG 全部渲染成功 |

代表性验证：

- `qbank/data/v2full/structured_answer_blocks/IB-Chemistry-Uncertainties-Answers_f6c0e887.pdf/q002_ca4a62a8a31d.png`：`1012×160 px / 5314 bytes`，只含 `Q2. ±0.01 g (last significant digit)`，先前的 Q3 泄漏由 `y_end - 1.5` 修掉。
- `qbank/data/v2full/structured_answer_blocks/Chemistry_paper_1B_TZ3_HL_markscheme_b15cefe7.pdf/q001_2c238547da62.png`：p4 `y=110.231` → p5 `y=227.089`。
- `qbank/data/v2full/structured_answer_blocks/Chemistry_paper_1B_TZ1_HL_markscheme_a89e07be.pdf/q001_9649c6736ed9.png`：p4→p8 长答案块，`MAX_PAGES=16` 放行。
- 铀题 `V2-0d6b8202e9ea-010`：m00740 在 `Chemistry paper 3 SL markscheme_888551fd.pdf` 里找到 qmax=14 的完整锚点链（q10 锚点 p23 `10. a Award [1] max for omitting mass`），现为 `block / exact_qnum_anchor / dot`。m05506 的 `p023.png + p024.png` 只留历史 provenance，最终页面不再显示含多题评分标准的整页图。

### 10.4 页面交互与载荷

54 列内联数组行由 `qbank/scripts/build_explorer_v2.py` 装配：搜索索引仍用 `q` / `ans` / 题号 / top1-3 拼接成 `BLOBS`，`dstem` / `dopt` 保留在载荷里作为分类历史字段，但 `renderDetail()` 对所有行都只输出 `<img data-img="q">` 题目裁图，不再渲染转录题干或 A/B/C/D 选项；`dmode=="mcq"` 只驱动答案区是否显示 `dans` 字母。结构化/位图行的 `ansmode` 只有两种最终态：`exact_block` 显示按 qnum 锚点精裁的本题答案块；`pdf_only` 显示答案卷 PDF 原件链接或明确无答案卷。m05506 的主答案页 + 续页不再进入页面；`anspages` 对 bitmap 行恒为空，模板保留 `a2` 槽位只为兼容结构，不承载 shipped 行。`bindImages()` 给主图显示「位图已加载 · W×Hpx」或错误态，`#revealBtn` 仍控制揭示/隐藏，`#doneBtn` 只写本地「已做」标记。

最终装载：`rows=5689 crop_ok=5689 anscrop=5619 no_answer_img=70`、`excluded=508`、`pseudo_answer_excluded=11`、`glued_answer_split=10`、`pairs=136 officials=78`；`structured answers: exact_block=2179 pdf_only=0 pdf_links=2179 pdf_only_with_link=0 wholepage_removed=714 volume_removed=13 junk_ans_removed=111`；显示口径 `all_bitmap=5689 / mcq_letter_answer=3510 / nonmcq_bitmap_answer=2179`；`out=IB_CHEM_EXPLORER_V2.html 9.19 MB`。

**答案形态 facet 口径（m02874 / m02977）**：`answer_type` 这一列早期直接取 `QBANK_V2.csv` 的 `answer_type`，它只描述「两文件配对（`PAIRS.csv`）出来的答案」，完全看不见 `STRUCTURED_ANSWER_BLOCKS.csv` 的逐题精确块——于是 717 道已经有精确答案块的题在 facet 里仍显示「无」。现在改由页面自身事实推导（`build_explorer_v2.py` 的 `aform`）：有字母答案 → `mcq_letter`；无字母但 `ansmode=exact_block` → `exact_block`；无字母但有其他答案图 → `answer_bitmap`；三者皆无 → `none`。当前 `facets.answer_type = mcq_letter 3500 / exact_block 2179 / answer_bitmap 10`，**`none` 已归零**（`verify_explorer_v2.py` 新增 3 条断言防回归）。`QBANK_V2.csv` 的 `answer_type` 列本身未改，仍反映配对血统，两者口径分立。

### 10.4.1 答案伪题剔除与题答连体重裁（m05962）

User said (m05962): 标为「无答案图」的 865 行里大量本身就是答案被当题目，还有一些选择题题干与答案连在同一张裁图。用户选定「清洗＋重裁」「揭示时显示另存答案图」，不重跑分割、不碰 `QBANK_V2.csv` 11557 行、不动转录与分类。

`qbank/scripts/detect_answer_pseudo.py` 对 865 行做三重证据判定，产 `qbank/data/v2full/ANSWER_PSEUDO_EXCLUDE.csv`（78 行）、`ANSWER_PSEUDO_AUDIT.csv`（865 行全量审计）、`GLUED_ANSWER_SPLITS.csv`（10 行）：

- **78 条答案/笔记伪题**：iBLaurel 小册同册含「题目段 + 答案段」，Viterbi 连续题号挑了更规整的答案链（`1. C — deposition is gas → solid…`、`8. [3] - Arrangement…`、`1. calcium blood`）。判据=强章节头簇起点（取最后一簇，避开 TOC 前置页误命中）+ 明确字母答案 `N. C —` + 答案条目 `N. [3]` / 裸 `B —` + 裁图几何；`hard_question()` 用「? / ABCD / 句首命令动词 / exam-stem noun」保护真题。裸 `solution(s)` 作章节词会误删 42 道真题（化学散文 `The solution was heated…`，81 文件里 `solution` 命中 458 次），已剔除该判据。`<80px 一刀切` 会误删 56px 的 `Q2.A digital balance… What is…?`，改用文本形态 + 白名单保护。78 条全部肉眼复核为答案，仅装配层排除，源库与位图保留。
- **10 道连体 MCQ**：`Chem SL Paper 1 Leak_9ebe6c5a.pdf` 每页一题，题干 + `Solution: A` + 整段解析同页。旧诊断说 9 道，漏了 q002 的 `Solution` 无冒号。`pdfplumber` 定位每题 Solution 的 `top`（p1 363.1 / p2 446.4 / p3 254.6+548.1 …），`qbank/scripts/split_glued_answers.py` 按 `split_offset` 把现有 2× 无损裁图 PNG 纵向切成 `glued_questions/…/qNNN_stem.png` 与 `glued_answers/…/qNNN_answer.png`（20 张，不重新渲染 PDF，避开 `pdftotext` `\f` 与 PDFium 页码空间不一致的 `Failed to load page.`）。q001 亲眼验证：题干图 `1191×404` 含 A–D 选项、无 `Solution:`；答案图 `1191×1122` 顶部即 `Solution: A`。

构建器对 78 个 qid `continue`，对 10 个 qid 覆盖 `crop=stem_crop` / `anscrop=answer_crop` / `anscropnote` 并保持 `dans=""`，使 `renderDetail()` 走 `else if(aimg)` 位图答案分支——点「揭示答案」才显示另存答案图。m08952 当时口径为 `5553 − 78 = 5475` 行、`3370 + 820 = 4190` 张主答案图、`5475 − 4190 = 1285` 行走 PDF 降级或无答案卷提示（**时点快照**；后续 m01820 增量入库 7 卷、m02570 讲义答案区接入、m04500 四份讲义重分段、m04820 Smashing 剔除，现值见 §10.1：**5689 行 / 5619 张主答案图 / 70 行降级**）。

### 10.7 四份 iBLaurel 讲义按练习题区重分段（m04210 / m04500）

`scripts/segment_v2.py` 的 Viterbi 连续题号链原先在这四份讲义上选中了**答案区**——练习题区与答案区都用 `NN.` 开头（`1. Which change of state is exothermic?` vs `1. C — deposition is gas → solid`），而答案区候选更多、链更长，于是 `page_start` 落在答案页、`stem` 里装的其实是答案，题目本身从未入库（`answer` 为空、`quality=low_untranscribed`、`session`/`paper` 均空）。

修法是给 `segment_v2.py` 加 `answer_zone()`：从首个 `^NN Practice questions` 标题页起，到首个 `^NN Answers & mark-scheme` 标题页及其后所有页为止，整段从候选池剔除（`PRACTICE_RX` / `ANSWERS_RX` 都必须带 `^\s*\d{1,2}\s+` 前缀，否则教材导语里的 `…practice questions & full answers…` 会误命中并把整份讲义的候选清空）。影响面经全库 `pdftotext` 扫描确认：**只有 7 份文件同时具备这两个标题**，其中 4 份链发生变化、3 份不变，其余 970 份候选池完全不受影响。

| 文件 | 旧链页 | 新链页 | 题数 |
| --- | --- | --- | ---: |
| `ib-chemistry-1-1-2-kinetic-molecular-theory_b934897f.pdf` | 12–13 | 10–11 | 20 |
| `ib-chemistry-electron-configurations_f7b660c9.pdf` | 12–13 | 10–11 | 20 |
| `ib-chemistry-elements-compounds-mixtures_ea35ba76.pdf` | 11–12 | 9–10 | 13 |
| `ib-chemistry-emission-spectra-hydrogen-atom_ac0b898b.pdf` | 10–11 | 8–9 | 17 |

重切用 `scripts/ingest_incremental.py --replace`（新增开关：遇已分段文件时整批替换旧行，并 `rmtree` 对应 crops 目录，避免题数变少时残留旧 PNG）。共 +70 道真题，`BOUNDARIES.jsonl` 仍 16627 行 / 877 文件（替换而非新增）。

两个连带影响已处理：

1. **18 条 VLM 转录失效**：旧转录是按答案区裁图做的（`stem` 是 `B — at the same temperature…`），而 crop 已换成真题图。转录记录的图片路径在 `_meta.image` 而非顶层 `image`，按父目录名筛出这 18 条并从 `VLM_TRANSCRIPTS.jsonl` 删除，重跑 `build_qbank_v2.py` 后 70 行全部回到 `native_fallback` / `low_untranscribed`。
2. **伪题名单从 78 条缩到 11 条**：78 条里有 **67 条正是这四份讲义重切后的 qid**——它们以前被当成「答案是题干」的伪题排除，现在已经是真题，必须放回页面。剩余 11 条为 `Chemistry paper 3 HL_30270d24.pdf` 2、`IB-Chemistry-Structure-1.2.3-Mass-Spectra-HL-iBLaurel_74b1cf06.pdf` 5、`IB-Chemistry-Uncertainties-Notes_15d71a40.pdf` 4。

`detect_answer_pseudo.py` 已不再能重现 78 条（它的基线是 HTML 的 `no_answer_img` 行），直接重跑会把名单清空——本轮从 `data/tmp/bak-m04300/` 恢复；10 条 glued 表在备份中已缺失，按 `detect_answer_pseudo.py` 的 `solution_tops()` / `split_offset_px()` 逻辑从盘上 PNG 尺寸反推重建，10 行的 `(w, offset)` 与既有 `qNNN_stem.png` / `qNNN_answer.png` 尺寸逐字节吻合。

### 10.8 Smashing 合订本里 508 条「题」其实是答案区切片（m04804 / m04820）

`smashing_science` 那 19 份都是**复习合订本**：同一份 PDF 前半是题目汇编、后半是 markscheme 汇编，两边都用 `Q# N/ <出处标签> / Paper N / Higher Level / Qm` 同样的页眉（`Q# 1/ IB Chem/2016/w/TZ0/Paper 2 Section A/Higher Level/`）。`segment_v2.py` 的 `ib_qhash` 族 `^Q\s*#\s*(\d{1,3})` 不区分前半后半，Viterbi 链于是落在**答案区**，切出来的 508 条「题目」的 crop 实际是 `Question | Answers | Notes | Total` 评分表，或讲义蓝色 `Solution` 面板（`The answer is C₃H₈.`）。这些行 `answer` 永远为空 —— 因为它们本身就是答案。

分区界判据（`scripts/detect_smashing_answer_only.py`）：文件内 `Q# 1/` **第二次**出现的页为答案区首页；该文件没有二次重启时回退到第一行满足 `mark scheme` 子串 + `size ≥ 9` + 长度 < 90 + 页号 > 2 的页。判据经 19 份逐份人工核对：`6 HL EQ` 分界 p60（题目区 48 个题号头 / 答案区 48 个，题目区走 `Q#1`…`Q#48` 后答案区从 `Q#1` 重新开始）、`IB 2 SL` p17、`ESAT revision book` p13（`Section 1 Mark Scheme`）、`IB HL Paper 2 …` p155、`IB topics …` p226 等。

| 类别 | 行数 | 判据 | 实物 |
| --- | ---: | --- | --- |
| `answer_zone_slice` | 492 | `page_start ≥ divider` | markscheme 评分表 / Solution 面板 |
| `intro_junk` | 16 | `page_start < divider` 或无 divider | 书前说明页：`1.Your IA is the single most important part…`、`2.The Option is the most important topic…`、`The dark blue bars are where your final IB grade will be…`（crop 高 25–62px 的页眉残片，或 460–501px 的无关图表） |

产物 `data/v2full/SMASHING_ANSWER_ONLY.csv`（508 行，列 `qid / file / qnum / page_start / divider / kind / crop_h / stem0`）。`scripts/build_study_v2.py` 在装载时按该名单剔除 → 刷题页 6197 → **5689 行**（m05089 回写 options 后体积 8.91 MB），`meta.aform` 变成 `{mcq_letter 3611, exact_block 2041, iblaurel_key 27, glued_bitmap 10}`，`none` 与 `reference` **双双归零**：页面上不再有「点开却无从核对」的题。

**为什么不动 explorer**：`scripts/build_explorer_v2.py` 早就对 `source == "smashing_science"` 整片 `continue`（§10.1 的 `−508`），这 508 行从来进不了位图阅览台；所以 P3 只影响 study 页。`QBANK_V2.csv` 11557 行、`BOUNDARIES.jsonl` 16627 行与逐题位图全部保留 —— 合订本本身仍可溯源，只是不再冒充「可刷的题」。

**为什么不用「重建题目区 + 配对答案区」**：19 份里只有 `6 HL EQ`（题目区 48 题）与 `IB 2 SL`（32 题）的题目区有文本层题号头，其余 17 份题目区整页是图片、`Q#` 只印在答案区 —— 要重建必须先对题目区跑 VLM 取题干，与「跳过 VLM」的既定口径冲突（m01639），且收益只有 80 道题。故本轮取剔除，不做重建。

### 10.4.2 m08952 / m09361 装配层接入与 RED→GREEN

`qbank/scripts/build_explorer_v2.py` 读 `STRUCTURED_ANSWER_BLOCKS.csv`，对 `dmode == 'bitmap'` 且非 glued 的行统一覆盖 `anscrop / ansmode / anspdf / anspages / anscropnote`：

- `exact_block`：主答案图只指向 `structured_answer_blocks/*.png`，note 带卷页与 `next-any-anchor` / `last-question-to-volume-end`；
- `pdf_only`：`anscrop` 清空，`anspdf` 来自 CSV 的 `answer_pdf_url`，note 写具体 reason；
- `anspages=[]`，整页/续页图全部撤掉；`extraans` 仅作折叠溯源链接；
- bitmap 行的 `A/B/C/D`、`A\nB`、`12. C`、`A and D` 一类卷级字母垃圾从 `ans` 字段清掉，MCQ 的 `dans` 字母答案保留；
- MCQ 行 `ansmode=''`，10 道 glued MCQ 继续用 `_stem.png` / `_answer.png`。

RED 回路旧 HTML（m08952 时点）：`rows=5475 bitmap=2035 wholepage_answer_images=714 letter_garbage_ans_text=1339 exact_csv=False exact_pngs=0`。m08952 接入后同一回路：`rows=5475 cols=54 bitmap=2035 wholepage_answer_images=0 letter_garbage_ans_text=0 exact_csv=True exact_pngs=716`，`ANSMODE {'':3440,'exact_block':716,'pdf_only':1319}`。m09361 又用用户截图样本建立第二条 RED 回路：q6 因旧 hint=5 被误降、q7 只截 p19 一页 1201px；修后 `GREEN: q6 restored and q7 continuation pages are present`，q6 `exact_block / p16→p19 / 1012×4348`，q7 `exact_block / p19→p24 / 1012×8361`，m09361 收敛至 `exact_pngs=820`、`ANSMODE {'':3440,'exact_block':820,'pdf_only':1215}`，`PDFONLY_WITH_LINK=549`，`EXACT_QNUM_MISMATCH=0`（历史快照）。当前值：`exact_block=2112 / pdf_only=0 / pdf_links=2112 / pdf_only_with_link=0`（m02570 把 137 条 iBLaurel 讲义降级全部升级为精确块）。

### 10.5 复现命令与验证

```bash
cd qbank
.venv/Scripts/python.exe -B scripts/detect_embedded_answers.py
.venv/Scripts/python.exe -B scripts/rebuild_answer_crops.py
.venv/Scripts/python.exe -B scripts/detect_answer_pseudo.py
.venv/Scripts/python.exe -B scripts/split_glued_answers.py
.venv/Scripts/python.exe -B scripts/rebuild_structured_answer_blocks.py
.venv/Scripts/python.exe -B scripts/build_explorer_v2.py
.venv/Scripts/python.exe -B scripts/verify_explorer_v2.py
```

`qbank/scripts/verify_explorer_v2.py` = **0 failure(s) / 364 checks / OVERALL=PASS**：源 11557 / EN 6208 / minus Smashing 5700 / 再剔除 11 伪题 = 5689 装载；54 列不参差；`STRUCTURED_ANSWER_BLOCKS.csv` 2179 行、2179 张精确块 PNG 逐文件在盘、2179 条 PDF 链接、0 条 `pdf_only_with_link`；shipped HTML 中整页答案图 0、卷级首图兜底 0、bitmap 字母垃圾 `ans` 0、精确块 qnum 错位 0；目标铀题 `exact_block`；iBLaurel q002 `exact_block`；11 条伪题 qid 全部不在页面、10 道连体题 crop/anscrop 指向 `*_stem.png` / `*_answer.png` 且 `dans=""`、20 张重裁 PNG 逐文件在盘；Pillow 扫全部 `bitmap` 行，`hh<160 or w/h>10` 为 0；508/136/11/2179/0/714/111/11/10 计数；内联 JS `node --check`；m09361 目标 q6/q7 已断言为 shipped HTML 的 `exact_block`，CSV `page_end` 与 PNG 高度跨页续页齐备，三类旧硬拒 reason 为 0；C2 无一次性脚本、探针 JSON 与 `_smoke` 目录。

九闸门 fresh 全绿：`verify_core 0 / verify_classify 31 / verify_ui PASS / verify_lang_equiv 0 / verify_segment_v2 28 / verify_qbank_v2 PASS / verify_v2_viewer PASS / verify_study_v2 PASS / verify_explorer_v2 PASS`；`impeccable detect --json`（需本机安装对应 skill） 对 HTML、模板、构建器、验证器、结构化答案块脚本返回 `[]`。

真实 Chromium 桌面 1256×808 与移动 390×844 复验同一离线文件：`rows 5689 / cols 54 / tax 153`、`resultN 5,689`、`mTotal 5,689 / mPaired 5,619`；iBLaurel q002 显示 1012×160 的逐题答案块；铀题显示逐题精确答案块；MCQ 仍点按钮揭示字母答案；搜索、揭示、已做、主题、facet、虚拟列表、桌面/移动无横向溢出全部复验通过。

### 10.6 边界

- 2,179 张 `exact_block` 是答案卷内按 qnum 锚点精裁的本题块；长答案可能跨最多 16 页，页面按位图完整拼出。其中 1,975 张来自「题卷↔markscheme」两文件配对（`exact_qnum_anchor`），204 张来自 iBLaurel 讲义**同一文件内**的答案区（`iblaurel_answer_section`，137 条旧 + m04500 重分段后新增 67 条）。
- `pdf_only` 已归零：此前 137 条被误判为「缺配对答案卷」的 iBLaurel 讲义，实际答案就在同一 PDF 的 `Answers & mark-scheme notes` / `MARK SCHEME` 节里，m02570 后全部改为精确块；这 137 行的块 `pages` 分布为 1 页 126 张 / 2 页 11 张，无跨 3 页以上。
- 136 张合订本配对裁图只覆盖 78 道官方题，全部链接在折叠区，只作溯源，不再充当主答案图。35 道官方题有多张配对裁图（最多 6 张）。
- 91 道 MCQ `dopt<3`、188 道 MCQ 无字母答案、23 道 MCQ 文字层只剩页头：这些只影响搜索索引与分类元数据，页面统一显示题目裁图；无字母答案的 MCQ 给提示与本地 PDF / 裁图溯源链接。
- 答案/笔记伪题仅在装配层排除，`QBANK_V2.csv` 11557 行、`BOUNDARIES.jsonl` 与逐题位图均不删；`ANSWER_PSEUDO_AUDIT.csv` 逐条留 reason/evidence 可回溯。名单原为 78 条，m04500 重分段后降到 **11 条**（见 §10.7）。
- 10 道连体题以现有 2× crop 为唯一无损真相，只纵向切成两张 PNG，不重新渲染 PDF；原始 `qNNN.png` 仍留盘。
- m05506 `ANSWER_PAGES.csv` 759 行与 `answer_pages/` 679 张整页 PNG 仅留 provenance；最终页面对全部 bitmap 行改走 m08952 精确块 / PDF 降级。
- 老卷套 2025 考纲标签的域差、1999–2009 补齐、外语译本补跑、stage2 断点续跑，全部沿用 §9.5 的挂起口径；38 份纯图像扫描卷已由 xtremepape.rs 干净文本层卷替代（§11），其中真新增 7 卷已入库。

### 10.9 原生文本层回写 options / marks，formulas 明确不做（m05089 / m05193）

`QBANK_V2.csv` 的 `options` / `marks` 两列在 m05089 之前只有 VLM 转录过的行才有值，`native_fallback` 行一律为空。但这两项信息本来就印在卷面上、也已经在原生文本层里 —— 只是没人把它回写进 CSV。**注意：`options` 的功能从来没有缺失**，`classify_v2.parse_choices()` 早在装配层做同一件事（`INLINE_OPT_RX` 按 A→B→C→D 贪心），study / explorer 都靠它渲染；缺的只是 CSV 自身这一列，导致外部消费（分析、导出、第三方脚本）看到的是空值。

| 列 | m05089 前 | m05089 后 | 全库覆盖率 | en 覆盖率 | 来源 |
| --- | ---: | ---: | ---: | ---: | --- |
| `options` | 3,083 | **7,045** | 26.7% → **61.0%** | 3,690 / 6,208 | native 分支复用 `classify_v2.parse_choices(stem, "")`，`_csrc == "inline"` 时按 `"%s. %s" % (ltr, txt)` 回写，形状与 VLM 的 `["A. xxx", "B. xxx"]` 完全一致 |
| `marks` | 2,065 | **4,002** | 17.9% → **34.6%** | 2,008 / 6,208 | ① native `paper_2` / `paper_3` 行从 stem 抽 `[n]` 序列（`MARK_SEQ_RX`，2,056 行，`notes=marks_from_native_stem_lower_bound`）；② 清掉 119 条页脚脏值（`notes=marks_dropped_page_footer_or_garbage`） |
| `formulas` | 2,374 | 2,374 | 20.5%（不变） | 1,725 / 6,208 | 仍只由 VLM 产出，**本轮刻意不做**（见下） |

`marks` 的语义必须说清：它**不是总分**，而是「本题各小问的分值序列」（`[1] [2] [1]`），与 VLM 既有口径一致。从原生 stem 抽出来的是**下界** —— Viterbi 切出的一行只含本页可见的小问，跨页题的后续小问落在下一行的 stem 里；用 1,775 条 VLM 已标注的行反证：完全一致 285、不一致 258（差别都是「stem 少了几段」）、stem 里根本没有 `[n]` 的 1,232，**没有一条是 stem 多出 VLM 没有的分值**，所以下界语义成立。语料里 1,940 条非空 `marks` 只有 576 条是单段 `^\[\d{1,2}\]$`，其余 1,489 条是 `[2] or '[2]'`、`[1] [2]`、`[1] or '[2]' etc, or empty` 这类复合形式（521 个 distinct），因此清洗规则只能是「不以 `[` 开头就判脏、置空」，**不能**把复合值规范化成单值。另外 Paper 1 / 1A 的选择题卷面上本来就不印分值，那 1,651 + 282 行留空是正确的，不伪造 `[1]`。

脏值实测 **119 条**（不是按 en 子集估的 72 条），全部是 `stem_source = vlm` 的行，形态为页脚页码被模型当成分值：`'B'`、`"'- 15 -"`、`"'- 13 - M16/4/CHEMI/HPM/FRE/TZ0/XX"`、`"[N]"`、`"[HL]"`。清洗后 `dirty marks left: 0`。

**`formulas` 为什么不做**：原生文本层里的反应式下标/电荷会被拆成独立行，从 904 条含箭头的行一路收紧到「≥2 个元素符 token + 长度 12–200 + 只在 A–D 之前的头部」只剩 **21 行**，且样例全是 `Cu(aq)+Zn(s)→Cu(s)+Zn(aq)`、`Cr(aq)+3e→Cr(s)E=−0,74V` 这种丢了下标与电荷的残形。既有 2,374 行 VLM `formulas` 是 `["Na₂SO₄ + 2AgNO₃ → Ag₂SO₄ + 2NaNO₃"]` 这种完整式子，把 21 行残形混进去只会污染数据，故明确不做。

**配套改动（必须同时改，否则页面会退化）**：`options` 回写后 `parse_choices` 改走 JSON 分支、`choices_src` 从 `inline` 变 `vlm`，而 `build_study_v2.display_stem()` 原来只在 `ch_src == "inline"` 时才裁题干里的 A–D 尾巴 —— 不一起改，题干会与选项按钮**重复两遍**。所以 `display_stem()` 改为无条件扫描完整 A→B→C→D 串，并加 `MIN_STEM_HEAD = 40` 下限：法/西语卷有「题干全在选项里」的极端行（head 仅 2–3 字符），此时宁可尾部重复也不把题干裁空。`verify_study_v2.py` 的对应检查从「只看 `chs == "inline"` 的行」换成跨行序列正则（`A…B…C…D` 四段齐备且 head ≥ 40 才算泄漏），该断言在 5,689 行上 0 命中。

回写后重跑全链，交付物与九闸门同时刷到新值：`IB_CHEM_STUDY_V2.html` 8.95 → **8.91 MB**（题干尾巴裁得更彻底，字节变少）、`IB_CHEM_EXPLORER_V2.html` **9.19 MB**、`IMAGE_VIEWER.html` **14.72 MB**（P5 后 15.69 MB，见 §10.10）；`verify_core / verify_segment_v2 28 / verify_qbank_v2 72 / verify_classify 31 / verify_explorer_v2 364 / verify_study_v2 75 / verify_v2_viewer 22 / verify_ui / verify_lang_equiv` 全部 0 failure。

### 10.10 译本（non-en）也跑分类，但**不继承**英语卷主题（m05390 / m05450）

`classify_v2.py` 原来只有一道语言闸门 —— `load_bank()` 的 `return [r for r in rows if (r["language"] or "").strip() == "en"]` —— 所以 5,349 条官方译本（西/法/德）从来没有 `form` / `study_type` / `top1..3`，`IMAGE_VIEWER.html` 里它们全是「未归类」。

**先试过继承，被数据否掉。** 目标是让译本每一行直接抄同题英语行的标签，省掉一次嵌入。逐条试过的配对判据全部不可用：

| 判据 | 结果 |
| --- | --- |
| `(strip_lang(url 目录), 去语言 basename)` + qnum | 命中 2,641 / 5,349，miss 2,708 |
| 只用 `strip_lang(url 目录)` + qnum | miss 0，**假命中**：同目录下并列 12 个 TZ 卷、255 行 |
| stem 数字多重集 Jaccard | `unique 262 / numeric 2,386 / weak 2,701`，弱项 top≈second |
| 整卷结构指纹（`n_gfx>0 / has_visual / has_options / qnum / stem_source`） | `ambig 255 / unique_cand 7`，最高 0.725 |
| 页脚卷号 `[MN]\d{2}/…/TZ\d/XX` | en 52/298 文件、non-en 45/262 文件可抽，`miss 30` |
| 题号集合桶内唯一性 | 多候选 156/262 |
| `n_gfx_objects` 向量余弦 | `ok_strict 195 / ok99 35 / low 25`，低分档并列（0.98565 vs 0.98565） |

**并列的根因是硬的**：同一考季的 TZ1/TZ2 卷大量同题 —— `Chemistry paper 1 TZ1 HL_8e8e8812.pdf` 与 `… TZ2 HL_60e29b73.pdf` 的 **40 题里 31 题 stem 逐字相同**，SL 是 30 题里 26 题相同。任何内容指纹都必然并列，文件级唯一配对在数学上做不到。再退一步按 `(session, paper, level, qnum)` 逐行继承，5,349 行 miss 0，但同一钥匙下英语侧有 1–5 个候选且**主题常常不同**（`topic_differs_3` 3,312 行、`topic_differs_2` 1,272 行），只有 342 行拿到唯一主题 —— 继承等于给 5,000+ 行贴错标签，**放弃继承**。

**最终做法：译本走自己的 L0 + L2。** `classify_v2.py` 加 `--all-langs`：`load_bank(all_langs=True)` 取全表，`en` 与 `ne` 分别 `classify_l0`，L2 只嵌一次 153 条标签文档（`dv`），然后 `l2_score()` 对 en、ne 各算一遍，分别写 `V2_CLASSIFIED.csv`（6,208 行，口径不变）与 `V2_CLASSIFIED_ALL.csv`（11,557 行 = 6,208 EN + 5,349 non-EN，35 列）。`V2_CLASSIFY_STATS.json` 新增 `non_en` 段。

译本侧实测分布：`form {mcq_single 3,390, old_syllabus_option 1,272, structured_extended 652, data_based 35}`、`study_type {reference 5,306, self_mark 43}`、`topic_decision {review 4,514, auto 835}`。全库 `topic_decision` 变成 `review 8,980 / auto 2,577`。回归已核：`V2_CLASSIFIED.csv` 6,208 行与改动前逐行 diff 为 0（qid 顺序 + `form / study_type / top1_code / top1_score / topic_decision / margin` 六字段），英文侧结果没有被这次改造动到。

`IMAGE_VIEWER.html` 随之上到 **15.69 MB**：行宽 25 → 30（新增 `fm / stp / tp / tps / tpd`），`meta` 多 `tax_title`（153 条标签标题）与 `classify`，facet 多「已分类」chip，详情页多一段「分类 · L0 + L2 嵌入」，About 页多一段「分类覆盖到什么语言」把上面这段否定性结论写在页面里。`verify_v2_viewer.py` 从 16 checks 增到 22，新增断言：每行都有 `tp/fm/stp`、`meta.classify.rows == 总行数`、`meta.classify.non_en` 与非英语已分类行数一致、`tax_title` 恰好 153 条、`top1_code` 全在 taxonomy 内、non-en 全有 `tp`（P5 回归闸）。

探索页与刷题页**仍按英语口径**：`build_explorer_v2.py` 断言 `{qid of en} == set(cls)`、`build_study_v2.py` 断言 `{qid of bank} <= set(cls)`，两者只读 `V2_CLASSIFIED.csv`。译本不进这两页是既有设计（它们只承载 6,208 条英语行、剔伪题与 Smashing 后 5,689 条），本轮不扩大其口径。

### 10.11 本轮（P3–P6）留下的回滚点与清场口径

改动集中在 7 个文件，每个都在改动前存了一份 `*.bak-m*`，**同一文件只留最新一代**。这一批 `.bak` 已在 m05803 清理时**移出工作区**（不是删除），落在 `<系统临时目录>/qbank-trash-20261208/moved/`，保留原相对路径 —— 把对应文件挪回原位即等于回滚（本项目不是 git 仓库，暂存区就是唯一的回滚通道）：

| 回滚点 | 对应改动 |
| --- | --- |
| `scripts/build_qbank_v2.py.bak-m05089` | options/marks 回写、脏值清洗（§10.9） |
| `scripts/build_study_v2.py.bak-m05089` | `display_stem` 无条件裁尾 + `MIN_STEM_HEAD=40`（§10.9） |
| `scripts/verify_study_v2.py.bak-m05089` | 跨行 A→D 序列断言（§10.9） |
| `scripts/classify_v2.py.bak-m05344` | `--all-langs` 双语言分类（§10.10） |
| `scripts/build_v2_viewer.py.bak-m05450` | 分类字段进 viewer payload（§10.10） |
| `scripts/verify_v2_viewer.py.bak-m05450` | 16 → 22 checks（§10.10） |
| `ui/v2_viewer.template.html.bak-m05450` | 分类 chip / 徽章 / 详情段 / About 段（§10.10） |

同批移出的更早中间代：`build_study_v2.py.bak-m04550` / `.bak-m04820`、`verify_study_v2.py.bak-m04580` / `.bak-m04840`、`classify_v2.py.bak-m04180`、`ingest_incremental.py.bak-m04320`、`segment_v2.py.bak-m04210`、`build_explorer_v2.py.bak-m04540`、`verify_explorer_v2.py.bak-m04560`、`ui/study_v2.template.html.bak-m04050`、`ui/explorer_v2.template.html.bak-m02874`、`QBANK_V2_README.md.bak-m04600`、数据级快照 `data/v2full/STRUCTURED_ANSWER_BLOCKS.csv.bak-m00481`。`data/tmp/V2_CLASSIFIED.csv.bak-m05390` 在更早一轮已删，其回归比对结论写在 §10.10。

**78 条伪题原样已就地抢救**：`data/tmp/bak-m04300/` 整目录移出前，把里面的 `ANSWER_PSEUDO_EXCLUDE.csv`（79 行 = 78 条 + 表头，33,227 B）复制成了 `data/v2full/ANSWER_PSEUDO_EXCLUDE.m04300-orig78.csv`。这是 `detect_answer_pseudo.py` 已不可重跑之后，m04300 时点那 78 条原样的唯一留存；现盘 `data/v2full/ANSWER_PSEUDO_EXCLUDE.csv` 是裁过后的 11 条（12 行含表头，见 §10.7）。`data/tmp/` 下其余内容（`xp/`、`ibdocs/`、`bak-m04300/`）已整批移入暂存区。

## 11. 38 份纯图像扫描卷 → 干净文本层卷替代与增量入库（m01092 / m01639 / m01820 / m02069 / m02190）

§10.6 曾把「38 份纯图像 OCR」列为挂起项。实际解法不是 OCR，而是**把这些扫描件换成官方同卷的干净文本层副本**：ibdocs 上的那 38 份本身就是别人做过笔记的已作答件（红笔手写），OCR 只会把手写标注一起读进来。换源之后 7 卷真新增直接进了主库，全程没跑 VLM（`m01639`「按照原来的工作流处理这些新的源文件，不过VLM那步可以省掉了」）。

### 11.1 换源：从 38 份到 38 个干净副本

- **源**：`papers.xtremepape.rs` 的目录列表器（`index.php?dirpath=`，须带浏览器 UA 才 200）。文件行正则 `<a href="([^"]+)"[^>]*class="file[^"]*"[^>]*>([^<]{1,160})</a>`；目录名随年份变（2022+ `Experimental sciences`，2011–2013 `Group 4 - Sciences`）。
- **落盘**：`data/pdfs_clean/` 曾是 **277 份 / 258,260,786 B**（277/277 文本层 >3000 字符；前缀 `m25__` 58 / `n25__` 38 / `m26__` 57 / `n24__` 26 / `m23__` 38 / `n23__` 37 / `n22__` 15）。m05803 清理时已缩到 **6 份 / 3.9 MB**：其中 23 份与 `data/pdfs/` 里的卷**字节完全相同**、`SCAN_TO_CLEAN.csv` 已改指后者；其余 271 份（含全部重复抓取）移入暂存区。留在盘上的 6 份是 `SCAN_TO_CLEAN.csv` 里 6 条 `OK` 的 `clean` 目标，在 `data/pdfs/` 中**没有任何同内容或同名的替代**（`m23__Chemistry_paper_1__TZ2_SL`、`m23__Chemistry_paper_2__TZ2_SL`、`n22__Chemistry_paper_1__HL/SL`、`n22__Chemistry_paper_2__HL/SL`）—— 删了这 6 条换源记录就断链。
- **匹配**（`scripts/match_by_text.py` + `scripts/build_scan_map.py` —— 这两个脚本与同族 `fetch_clean_*.py` / `find_clean_papers.py` / `map_*.py` 已在 m05803 移入暂存区，要重跑本节流程需先取回；它们产物的**结论**已固化在 `data/v2full/SCAN_TO_CLEAN.csv`，日常重建不需要它们）：封面 OCR 只命中 3/38（6 份 1920×1080 截屏卷没有印刷卷号），改用正文 5-gram 词袋，`OK_THRESHOLD=0.35`、`OK_MARGIN=0.08`；候选池必须**按语言过滤**（否则西语扫描卷只能跟英语池比，得分被人为压低）。
- **产物 `data/v2full/SCAN_TO_CLEAN.csv`**：38 行，`Counter({'OK': 29, 'LOCAL-TWIN': 9})`，零 AMBIG / 零 WEAK；`clean_root` = `data/pdfs_clean` 29 + `data/pdfs` 9。

四个踩过的坑：

1. **`TZA` 就是 `TZ1`**：2025 M25 的 TZA 卷封面卷号 `8825-6211` 与 TZ1 逐字相同，而 TZ1 ≠ TZ3；N25 无 TZ2 卷。按页数匹配不可靠（干净件多版权/空白页），必须用**封面印刷卷号 + 印刷页数**。
2. **`pkey()` 会被下划线骗**：`paper_1B` / `_SL` 全失配 → 必须 `paper[\s_]*([0-9][ab]?)` 与 `(?:^|[^a-z])(hl|sl)(?:[^a-z]|$)`。
3. **LOCAL-TWIN 分支曾是死代码**：路径写成 `TMP/"ibdocs"` 而孪生表在 `data/tmp/ibdocs/twins.json`，分支静默失效；修好后 9 份 2011–13 西语卷走本地英语孪生。
4. **N23 的 TZ1 与 TZ2 是同一份内容**：`sha256` 不同，但全文 `diff` 只有 34 行差异、全部是页脚卷号（`8823 – 6107` vs `8823 – 6113`），题干逐字相同 → 任取其一都对，不算歧义（`SAME_CONTENT` 表里登记）。

### 11.2 查重：38 份里只有 7 卷是真新增

按 URL basename 归一（`_[0-9a-f]{8}.pdf` → `.pdf`，去掉 `^[a-z][0-9]{2}__` 前缀）与库内已入库文件对齐，再对同 basename 候选做 5-gram 正文相似度（`sim = |A∩B| / min(|A|,|B|)`）：

- **25 份 DUP**：`sim = 1.000` 或 `0.998`，全文档 `difflib` charRatio 抽查 1.0000 / 1.0000 / 0.9986 → 同一份卷的另一次抓取，**不入库**。
- **6 份 LOCAL-TWIN**：本来就已入库。
- **7 份真新增**：`m26__Chemistry_paper_{1A,1B}_TZ1_{HL,SL}.pdf`（2026 May，19/17/13/13 页）+ `Chemistry paper 3 TZ2 HL_{b7a53639,e16d9239,4caa0600}.pdf`（**May** 2011/2012/2013；库里同卷只有 November 版本，属不同考季）。7 卷互相最高相似度 0.984 是 `1B_HL` vs `1B_SL`，但卷号 `2226–4217` vs `2226–4220`、13 vs 11 页、2h vs 1h30、max 35/75 vs 25/55 → 不同卷。

### 11.3 入库：两个新锚点族 + 增量合并

投入 8 个文件（4 份 m26 题卷 + 4 份配对 markscheme）到 `data/pdfs/ibdocs/`，manifest 972 → 980 行；`manifest_pairs()` 自动配上 4 对，`session_of` 得 `2026/2026`，`paper_level` 得 `paper_1a`/`paper_1b`。

两个老版式必须先补锚点族，否则切不出题：

- **`segment_v2.section_chain()`（族名 `ib_section`）**：2011–13 Paper 3 的题号是分节选项制 `A1. A2. … B1. … G5.`，`FAMILIES` 原有三族全部 0 命中。新族按**节字母首现顺序**排序、每个 `(sec,n)` 只留首现、保持单调递增，再**重编号为 1..N**。结果 2011/2012/2013 = 26/23/24 题。
- **`rebuild_structured_answer_blocks` 的 `optsec` 族**：老卷答案卷的题号在同一卷内按 Option 节重启（`A1. (a) radio(wave); [1]`），旧代码只按 q 单键聚合，`A1/B1/C1…` 全塌到 q1、qmax 只有 5。新族用与 `section_chain()` **完全相同**的重编号口径生成 `by["optsec"]`，两边共享同一 qnum 空间。

`segment_v2.py` 是覆盖写（`BOUNDARIES.*`、`NATIVE_TEXT.jsonl`），全量跑会抹掉合并结果 → 用 `data/tmp/run_inc.py`：每份卷先 `--out-dir data/tmp/v2inc` 跑隔离目录，再「读旧 + 拒冲突（`REFUSE: already segmented`）+ 追加」并复制 crops。

结果：`BOUNDARIES.jsonl` 16480 → **16627** 行（+74 m26 / +73 paper 3），`anchor_family {ib_num 16002, ib_qhash 492, ib_section 73, ib_q 60}`。

- **1B 只有 2 题是正确结果**：1B 是 data-based 长题（每题跨 5+ 页，页脚 `(Question 1 continued)`），全文裸题号只有 `1.` 与 `2.`；库里既有 1B 卷同样 2–4 题，只有 markscheme 是 16 题。
- **跳过 VLM ⇒ 新题一律 `native_fallback` / `low_untranscribed`**（`stem_source {native_fallback 6703, vlm 4854}`），这是 `m01639` 的直接后果，不是缺漏。
- `qid` 由**文件全名 sha1 前 12 位 + qnum** 决定，换源即换 qid：`2026/2026` 新增 74 行。

### 11.4 全链重建与当前真值（m02069 时点快照；P2 重分段与 P3 剔除后的现值见 §10.1 / §10.8）

`QBANK_V2.csv` 11410 → **11557** 行 → `classify_v2` 6208 EN 行 → `rebuild_structured_answer_blocks`（bitmap 2035 → 2112；`optsec` 把三份 paper 3 的 60 条 `pdf_only` 全部升级为精确块）→ `build_explorer_v2`（rows 5475 → **5622**）→ `build_study_v2` / `build_v2_viewer`。

| 项 | 换源前 | m02069 时点 | 现值（§10.1 / §10.8） |
| --- | ---: | ---: | ---: |
| `QBANK_V2.csv` 行 | 11410 | **11557** | 11557 |
| EN 行 / 分类行 | 6061 | **6208** | 6208 |
| explorer 装载行 | 5475 | **5622** | 5689 |
| bitmap 行（结构化答案范围） | 2035 | **2112** | 2179 |
| `exact_block` / `pdf_only` | 820 / 1215 | **2112 / 0** | 2179 / 0 |
| 逐题答案块 PNG | 820 | **2112** | 2179 |
| `no_qnum_anchor` | 549 | **0** | 0 |
| 主答案图 / 无答案图 | 4190 / 1285 | **5552 / 70** | 5619 / 70 |
| PDF 原件 | 969 | **977** | 977 |

九闸门全绿（现值 364 + 75 + 72 + 31 + 28 + 22 checks 及其余零失败）：`verify_core / verify_segment_v2 / verify_qbank_v2 / verify_classify / verify_explorer_v2 / verify_study_v2 / verify_v2_viewer / verify_ui / verify_lang_equiv` = `0 failure(s)`。**跑 verify 前必须 `rm -rf scripts/__pycache__`**（`verify_explorer_v2` / `verify_segment_v2` 把残留 `__pycache__` 当失败）。

`data/v2full/SEGMENT_V2_STATS.json` 由手工重算（`segment_v2` 只在全量跑时重写它，全量跑会抹掉增量合并），带 `note` 记录血统。

### 11.5 增量入库的可复用姿势

接下一批卷时照这条走，`scripts/` 零改动（除新锚点族）：

1. 干净副本落进 `data/pdfs/<source>/`（**必须是 `data/pdfs` 子树**：`segment_v2.find()` 与 `rebuild_structured_answer_blocks.pdf_index()` 都只认这里），命名 `Name_<8hex>.pdf`。
2. `data/PDF_MANIFEST.csv` 追加行，`url` 必须是真链且带 `<YEAR> Examination Session` 段（`session_of()` 靠它取年份与季）；题卷与 markscheme 必须**同 url 目录、名字严格差 ` markscheme`** 才能配对上。

   第 1、2 步由 `scripts/ingest_clean_pdf.py` 一次做完（默认 dry-run，`<8hex>` 取内容 sha1 前 8 位，重跑幂等）：

   ```bash
   .venv/Scripts/python.exe -B scripts/ingest_clean_pdf.py --dry-run \
       --src data/pdfs_clean/m26__Chemistry_paper_1A_TZ1_HL.pdf \
       --name "Chemistry paper 1A TZ1 HL" \
       --url "https://ibdocs.re/p/IB PAST PAPERS - YEAR/2026 Examination Session/May 2026 Examination Session/Experimental sciences/Chemistry_paper_1A_TZ1_HL.pdf"
   ```

3. 备份 `data/v2full/{BOUNDARIES.csv,BOUNDARIES.jsonl,NATIVE_TEXT.jsonl,SEGMENT_V2_STATS.json}` 与 `data/PDF_MANIFEST.csv`。
4. 逐卷跑隔离目录 + 合并，别直接 `--all`：`scripts/ingest_incremental.py`（接受任意多个文件名，`--dry-run` 先看会切出几题；已分段则 `REFUSE: already segmented`）。
5. `build_qbank_v2` → `classify_v2` → `rebuild_structured_answer_blocks`（`bitmap` 行数下限断言是 2035，新增只会更多）→ `build_explorer_v2` → `build_study_v2` → `build_v2_viewer`。
6. 所有硬断言按新真值同步，再 `rm -rf scripts/__pycache__` 后跑九闸门。
---

## §12 题目 ↔ 答案对应正确性审计（D1–D4）

背景：题库的答案来自四条互不相同的链路 —— `data/PAIRS.csv` 的两文件配对（`pairs_exact`）、卷级答案表独立解析（`volume_letter`）、iBLaurel 讲义自带答案区（`iblaurel_key`）、以及逐题答案块 PNG（`exact_block`）。任何一条链路的一个解析偏移都会让「答案看起来有、其实答的是另一题」。所以在 2026-11 做了一次全量审计，原则是**所有审计器都不复用既有解析结果，直接从源 PDF 重新解析再比对**。

完整报告见 [`AUDIT_REPORT.md`](./AUDIT_REPORT.md)。复现：`.venv/Scripts/python.exe -u scripts/audit_all.py`。

### §12.1 四个审计与结论

| 审计 | 脚本 | 覆盖 | 结果 |
| --- | --- | --- | --- |
| D1 | `scripts/audit_answer_key.py` | 3514 条 `pairs_exact` 字母答案 / 210 份答案卷 | 3514 MATCH，0 MISMATCH |
| D2 | `scripts/audit_answer_blocks.py` | 2112 条 `exact_block` 的几何 / PNG / 锚点 | geom 2112 ok · png 2112 ok · MATCH 2051 + SECTION_RENUM 61 · 0 真错链 |
| D3 | `scripts/audit_volume_letters.py` | 3611 条 `mcq_letter`（含 97 条 `volume_letter`） | 3611 MATCH，0 MISMATCH |
| D4 | `scripts/audit_consistency.py` | 11557 行的库内自洽 | 重复题冲突 0 · 答案越界 0 · 题号断链 0 |

`scripts/audit_all.py` 是统一入口，`audit_all.py d3` 可单跑一项，退出码 = 失败项数。四个产出：`data/v2full/AUDIT_ANSWER_KEY.csv`、`AUDIT_ANSWER_BLOCKS.csv`、`AUDIT_VOLUME_LETTERS.csv`、`AUDIT_CONSISTENCY.json`。

### §12.2 审计器自己修过的缺陷（都不是数据错）

这类误报如果不逐条查证，会直接变成「修数据」的错误动作：

- **`answer_file` 为空的 580 行**：`STRUCTURED_ANSWER_BLOCKS.csv` 里约四分之一的行只有 `answer_pdf` 绝对路径、`answer_file` 是空串。审计器必须先从 `answer_file` 经 `resolve()`、再回退 `answer_pdf`，否则 580 条报 `NO_ANSWER_FILE`。
- **小写子问字母**：答案块起点行是 `1 a Award [1] …` / `4 a i «Σ f …`（2010 年代 Paper 2/3 markscheme），行首题号后接的是小写 `a`。`QHEAD` 只允许 `[A-Z(]` 时 26 条误报 `NO_QNUM`，改成 `\s+[A-Za-z(]` 后归零。
- **字符被 pdfplumber 拆开**：`A 1 0 C T w o` 这种行里 `A 1 0` 会被读成题号 1 而不是 10。需要 `(?!\d)` 负向断言，并对「压掉空白版」再试一遍 —— 这一步让 `MATCH` 从 2047 涨到 2051、`SECTION_RENUM` 从 63 降到 61。
- **文本正则从解释列捞字母**：iBLaurel 讲义的三列答案表（`Q | Ans | Reasoning`）里，`Reasoning` 列本身含裸字母 `A`–`D`。统一用文本正则会报 7 条 MISMATCH + 60 条 NOT_IN_TABLE，全部集中在两份讲义；改为按目录选坐标解析（`QCOL=(52,62)` / `ACOL=(96,110)` / `ROW_TOL=6`）后全 MATCH。**`extract_tables()` 也不行** —— 它在这两份 PDF 上只返回表头。
- **helper 返回值形状**：`audit_answer_key.parse_text_table` / `parse_coord_table` 只返回裸 `dict`（qnum→letter），不返回元组。写成 `table, how = A.parse_text_table(p)` 会在 210 份 PDF 上全部 `PARSE-ERR`，并伪装成 `{'NOT_IN_TABLE': 3611}` 的完整结论。

### §12.3 审计查出并修掉的三类构建缺陷

**① 卷级兜底答案把整卷原文塞进每一行**（`volume_fallback`，1362 行 / 187 文件）

`scripts/build_qbank_v2.py` 原先是 `ans = v["answer_full_text"]`，而 `answer_full_text` 来自上游 `QUESTIONS.csv` 对该答案卷的切分行 —— 对 4 列答案表（`1. D 16. C 31. D 46. –`）切分把**列序读成了行序**，于是 108 行是 `D\nC\nD\nC…` 的整表 blob，另 1208 行只切出一行、残留单字母 `A`。

修法：新增 `scripts/build_volume_letters.py`，直接从答案表 PDF 独立解析 `(answer_file, qnum, letter)` → `data/VOLUME_LETTERS.csv`（3360 条 / 96 份答案表，`MIN_QNUMS=20` 用来把 Paper 2/3 的文本 markscheme 判为非答案表）。`build_qbank_v2.py` 改为按题号取单字母、`answer_source="volume_letter"`。

- 97 条整表 blob 全部纠正（97/97 与真值不一致，证明旧值全错）。
- 1265 条定性为**答案卷本身没有字母表**（Paper 1B 是 data-based 长题，答案卷正文是逐题评分细则表格而非 4 列字母表）→ 答案清空，而不是留着可能错的值。

**② 有答案块却被判「仅参考」**（1974 条）

`scripts/classify_v2.py` 的 `study_type` 只看 `answer` 文本列，看不见 `STRUCTURED_ANSWER_BLOCKS.csv` 的逐题答案块 → 1974 条已经有答案块 PNG 的题被标成 `reference`（不可刷）。修法：从 CSV 加载 `BLOCK_QIDS`（`decision=="block"` 且 `block_png` 非空），判定改为 `elif ans or r["qid"] in BLOCK_QIDS:`。结果 `study_type {graded 3611, self_mark 2001, reference 596}`；随后 m04180 把 10 条连体重裁答案位图也算进自评，变为 `{graded 3611, self_mark 2011, reference 586}`。

**③ 答案块锚点被答案列的数值冒充**（2 条真错链 → 修后零）

答案列里的算式值（`3 . 3 0 «%».`，x0=145.1）能命中 `dot` 族正则，造成 `V2-0c99b184a8b3-003` 与 `V2-99408176ebc6-003` 两条真错链。首版用绝对阈值 `x0 <= 62` 修补，结果**掐掉 52 条合法锚点**（各卷题号列 x0 从 42.6 到 82.1 不等）→ 改为相对判据 `x0 - page_left[pno] <= 20`，阈值由 1830 条已成功锚点回测得出（真实偏移 ≤15pt，仅 2 个异常在 91/94pt）。修后 `dot` 1830→1963，零退化。

### §12.4 61 条 SECTION_RENUM 为什么不是错链

2011-era Paper 3 的答案卷题号在同一卷内**按 Option 节重启**（`A1 A2 … B1 … G4`），而题卷侧 `segment_v2.section_chain()` 把它重编号成 `1..N`。两侧空间不同，锚点行首自然不等于 `qnum`。独立复核判据：按 `qnum` 排序后取锚点行首 `(节字母, 节内题号)`，序列必须严格单调递增 —— 四份卷（含 `Chemistry paper 3 HL_30270d24.pdf` 1 条）全部通过。

### §12.5 70 条 no_answer_img 只是计数口径

全部是 `source=ibdocs`、`answer_type=mcq_letter`、`form=mcq_single`、`dans` 非空、`anspdf` 空，分布正好是 m26 两份 Paper 1A（40+30）。UI 走 `mcq && r[C.dans]` 分支渲染「标准答案 · 选择题字母」，不读答案图 —— **有答案可揭示**。不需要找源。

### §12.6 增量入库后必须重跑审计

新增卷会带来新的答案卷、新的锚点族、新的 `VOLUME_LETTERS` 行。任何一次 §11.5 的入库动作之后，重跑 `audit_all.py` 是唯一能确认「新数据的答案没有错位」的手段；九闸门 verify 只保证结构自洽，不保证答案语义正确。