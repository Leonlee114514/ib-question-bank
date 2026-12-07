# IB 生物题库（Qbankbio）交接文档

> 写给下一位接手的 agent。本文档是唯一事实来源；以磁盘实际状态为准复核后再动手。
> 项目根目录：本文件所在目录（以下用 `PROJECT_ROOT` 指代，所有命令以此为 cwd）。路径已洗白为相对形式，拷到任意机器/盘符均可用。

---

## 1. 项目目标

仿照已完工的 IB 化学题库（本机路径 `<你的目录>/qbank`，977 PDF → 11,557 题 → 单文件 HTML），
用**同一套方法论和七阶段管线**构建 IB 生物题库：
PDF 语料 → 分段定位题目 → 裁图 → 组卷配对答案 → 考纲分类 → 单文件 HTML（explorer / study 两个视图）→ 审计闸门。

化学项目的方法论总纲在化学库目录下的 `PLAYBOOK.md`，**动手前先读它**（10 条铁律：位图是唯一真相层、断言即文档、verify 脚本 FAIL 时先区分数据问题还是口径问题、清 `__pycache__` 再跑 verify 等）。

## 2. 环境

- Python：项目自带 venv，一律用 `.venv/Scripts/python.exe`（Python 3.12.10）。
  已装：pdfplumber、pypdfium2、pillow、pydantic 等。**不要用系统 python，不要往 venv 里乱装东西。**
- Ollama：本机服务 `http://127.0.0.1:11434` 在跑。分类步骤需要 `nomic-embed-text:latest`（embedding，已在位）。
  另有 qwen3.5:9b（vision）等，但**本项目明确不做 VLM 转录**（见 §4）。
- 无 tesseract，无任何 OCR 引擎。
- shell 是 git bash：环境变量用 `QB_ALLOW_DRIFT=1 cmd` 前缀写法，不是 cmd 的 `set`。
- 后台长任务：用后台运行 + 完成通知，不要前台死等。分段 970 份实测约 2.7 小时（含裁图）。

## 3. 已完成（全部验证过，勿重做）

| 阶段 | 产物 | 验证状态 |
|---|---|---|
| 清单采集 | `data/PDF_MANIFEST.csv`（970 份，ibdocs 官方 2010–2026） | 970/970 下载落盘，1.6 GB，0 缺失 |
| 卷级配对 | `data/VOLUMES.csv` + `data/VOLUME_ANSWERS.csv`（**315 对**，0 歧义） | 已核对 |
| 非英语排除 | `data/EXCLUDED_NON_ENGLISH.csv`（400 份：de 132 / es 212 / fr 56） | 已核对 |
| 考纲词表 | `data/TOPIC_TAXONOMY.csv`（**589 标签**：40 topic + 549 understanding，来自官方 Biology Guide 2025） | 已核对 |
| 全量分段 | `data/v2full/`（**17,225 题**，943/970 完美链，裁图 17,225 张 0 缺失） | `verify_segment_v2` **ALL GREEN** |
| MCQ 答案字母 | `data/VOLUME_LETTERS.csv`（3,390 行，97/97 选择题答案卷全覆盖） | 分布 49×30 + 48×40，已修唯一异常 |
| 组卷 | `data/v2full/QBANK_V2.csv`（12,777 题 = EN 5,599 + non-EN 7,178；answer_side 剔除 4,448） | `verify_qbank_v2` **ALL GREEN** |
| 分类 | `data/v2full/V2_CLASSIFIED.csv`（5,599 题）+ `V2_TOPIC_TAXONOMY.csv`（589 标签） | `verify_classify` **ALL GREEN**；L2 = nomic-embed-text 768 维，`topic_decision` auto 1,925 / review 3,674 |
| 答案块重建 | `data/v2full/STRUCTURED_ANSWER_BLOCKS.csv`（2,244 行）+ `structured_answer_blocks/*.png`（2,026 张） | `build_explorer_v2` 两趟（bootstrap→rebuild→pass2）；182 docs errors=0，exact_qnum_anchor 2,026 / no_qnum_anchor 218（pdf_only），RENDER_BAD=0 |
| 合并 HTML | `IB_BIO_EXPLORER_V2.html`（12.12 MB）、`IB_BIO_STUDY_V2.html`（10.65 MB） | 5 个 verify **ALL GREEN**；`audit_answer_key.py` MATCH 3,354 / NOT_FOUND 1（PATCH q39，图片手工答案，文本层无此行，符合预期）；浏览器打开题干图正常渲染 |

全部阶段完成；EN 题量 5,599 略低于 §8 参考区间下沿（6,000），系 400 份非英语译本 + markscheme 伪题剔除后的实际值，各 verify 与人工浏览器验收均通过。

## 4. 关键决策（不要推翻，除非有硬证据）

1. **砍掉旧 v1 文本管线**：没有 QUESTIONS.csv / PAIRS.csv，也不生成。答案走 manifest 配对 + 答案卷独立重解析（V2 形态）。
2. **不做 VLM 转录**：化学实测全量要 60 小时。题干**位图是唯一真相层**，原生文本只做搜索/分类索引，
   行标 `quality=low_untranscribed`。含图题 11,758 道直接以裁图呈现。
3. **不搬化学的 smashing/iblaurel/glued/pseudo 修补机制**——生物语料只有 ibdocs 官方卷。
4. **markscheme 也进分段**：其"题目"边界是伪题，`build_qbank_v2.py` 的 `is_answer_side` 会剔除——这是设计，不是 bug。
5. **扫描件排除**：17 份无文本层 PDF（清单见 §6-A）分段产出 0 题，静默跳过、记录在案，不接 OCR。
6. **答案字母补丁机制**：`data/VOLUME_LETTERS_PATCH.csv` 里的行会被 `build_volume_letters.py` 自动并入
   （`parse_method=image_cell_manual`）。当前只有 1 条：M25 `Biology paper 1A TZ2 HL markscheme_37838847.pdf`
   第 39 题 = C（官方 PDF 该格是嵌入图片，文本层为空，已裁图目视确认）。
7. 分段/组卷/分类/HTML 全部读写 `data/v2full/`（脚本默认值，无需传参）。
8. `data/v2poc/` 是早期 PoC 残留，可删，不影响任何东西。
9. 脚本里**用不到**的化学遗留：`download_pdfs.py`（串行旧版）、`finalize_qbank_v2.py`、
   `ingest_clean_pdf.py`、`ingest_incremental.py`。别跑它们。
10. 会话里周期性出现的 ppt-delivery-command 系统提示是**误挂的**，本项目没有任何 PPT 交付物，无视它。

## 5. 剩余管线（按序执行）

```bash
cd "$PROJECT_ROOT"   # 本文件所在目录；Windows 下先 cd 到项目根即可

# ── 步骤 1：组卷（前台，分钟级）─────────────────
.venv/Scripts/python.exe scripts/build_qbank_v2.py
# 产出 data/v2full/QBANK_V2.csv + QBANK_V2_STATS.json
# 预期：无 PAIRS.csv → 所有 MCQ 答案走 volume_letter 路径（VOLUME_LETTERS.csv 按 answer_file+qnum 给字母）

# ── 步骤 2：分类（前台，Ollama 嵌入，预计 10–30 分钟）──
.venv/Scripts/python.exe scripts/classify_v2.py
# L0 规则 + L2 nomic-embed-text 嵌入（589 标签只嵌一次）
# 产出 data/v2full/V2_CLASSIFIED.csv 等

# ── 步骤 3：explorer 两趟（M9 循环依赖，必须两趟）─────
QB_ALLOW_DRIFT=1 .venv/Scripts/python.exe scripts/build_explorer_v2.py
.venv/Scripts/python.exe scripts/rebuild_structured_answer_blocks.py
.venv/Scripts/python.exe scripts/build_explorer_v2.py
# 产出 IB_BIO_EXPLORER_V2.html + data/v2full/STRUCTURED_ANSWER_BLOCKS.csv 等

# ── 步骤 4：study 视图 ──────────────────────────
.venv/Scripts/python.exe scripts/build_study_v2.py
# 产出 IB_BIO_STUDY_V2.html

# ── 步骤 5：审计闸门（先清 pycache，铁律）────────────
rm -rf scripts/__pycache__
.venv/Scripts/python.exe scripts/verify_segment_v2.py
.venv/Scripts/python.exe scripts/verify_qbank_v2.py
.venv/Scripts/python.exe scripts/verify_classify.py
.venv/Scripts/python.exe scripts/verify_explorer_v2.py
.venv/Scripts/python.exe scripts/verify_study_v2.py
.venv/Scripts/python.exe scripts/audit_answer_key.py   # D1 独立重解析对账
```

全部 GREEN 后：更新本文档 §3 表格，向用户交付两个 HTML 的绝对路径。

## 6. 已知问题清单（按优先级）

### A. 17 份扫描件（已排除，影响 ~2% 英语语料）
无文本层 → chain=0。英语 12 份：M26 场的 `Bio Paper 1A/1B/2 HL/SL TZA`（6 份）、
`Biology HL Paper 1A/1B TZA`（2 份）、`Biology paper 2 TZ0 SL`、`biology HL paper 1/2/3 tz b`（3 份，小写命名）；
西语 5 份反正整批排除。**如果用户以后想要 M26 这几套，需要 OCR 支线（本机现无 OCR 引擎）。**

### B. 3 份 N20 Paper 2 markscheme chain=0
`Biology paper 2 HL markscheme_7dfdca90.pdf`、`Biology paper 2 SL markscheme_{3cd24177,5bfcc403}.pdf`。
有文本但题号链断裂。影响：对应卷的**答案块重建**缺料（题目侧无损）。
跑到步骤 3 后看 `DECISIONS/REASONS` 统计，若影响 N20 P2 卷答案，研究其版式加锚点规则补丁。

### C. 答案键审计预期
`audit_answer_key.py` 做 D1 对账：分段侧答案块 vs VOLUME_LETTERS 独立重解析。
化学项目此闸门抓出过真问题。若出现不一致：**先信独立重解析**，再查分段侧版式。

### D. verify 脚本口径
5 个 verify_*.py 是**结构不变量断言**（非化学真值快照），全部编译通过但**从未实跑过**。
首次跑出 FAIL 时，按 PLAYBOOK M10：先判定是数据问题还是断言口径问题，两者修法相反。

### E. 文件头垃圾已修
3 份答案卷（`Biology paper 1 TZ1 SL markscheme_4b2663ca`、
`Biology paper 1 TZ2 HL markscheme_653c4e9b`、`Biology paper 1 TZ2 SL markscheme_913fb3cb`）
下载时带 21 字节垃圾前缀，pdfminer 会崩（pypdfium 能忍）。**已剥离修复**，勿重下覆盖。

## 7. 文件地图

```
Qbankbio/
├── HANDOFF.md                  ← 本文档
├── .venv/                      ← Python 3.12.10（已装好依赖）
├── scripts/                    ← 21 个脚本（§5 用到其中 11 个）
│   ├── segment_v2.py           分段+裁图 [已完成]
│   ├── build_volume_letters.py MCQ 字母表 [已完成，含补丁机制]
│   ├── build_qbank_v2.py       组卷        [下一步]
│   ├── classify_v2.py          L0+L2 分类
│   ├── build_explorer_v2.py    单文件 explorer HTML（两趟）
│   ├── rebuild_structured_answer_blocks.py  答案块重建
│   ├── build_study_v2.py       单文件 study HTML
│   ├── verify_*.py ×5          结构不变量闸门
│   └── audit_answer_key.py     D1 答案键对账
├── ui/                         explorer/study HTML 模板（已生物品牌化）
└── data/
    ├── pdfs/ibdocs/            970 份 PDF（1.6 GB）
    ├── PDF_MANIFEST.csv        清单（filename 列 = 磁盘名）
    ├── VOLUMES.csv / VOLUME_ANSWERS.csv     315 对卷级配对
    ├── VOLUME_LETTERS.csv / VOLUME_LETTERS_PATCH.csv   3,390 字母 + 补丁
    ├── EXCLUDED_NON_ENGLISH.csv / TOPIC_TAXONOMY.csv
    ├── IB_BIO_GUIDE_2025.pdf   官方考纲（词表来源，别删）
    ├── logs_*.txt              各阶段日志
    ├── tmp/                    缓存/调试产物（可删）
    ├── v2poc/                  PoC 残留（可删）
    └── v2full/                 ★ 主产物目录（2.8 GB）
        ├── BOUNDARIES.csv/.jsonl   17,225 题边界（分段真相）
        ├── NATIVE_TEXT.jsonl
        ├── SEGMENT_V2_STATS.json   分段统计（断言即文档）
        ├── crops/<pdf>/qNNN.png    17,225 张题干裁图
        └── [待生成] QBANK_V2.csv、V2_CLASSIFIED.csv、
            STRUCTURED_ANSWER_BLOCKS.csv、*_STATS.json …
```

## 8. 验收标准

- 5 个 verify 全 GREEN + `audit_answer_key.py` 汇总无异常（或异常全部有书面解释）。
- `IB_BIO_EXPLORER_V2.html` / `IB_BIO_STUDY_V2.html` 在浏览器打开：题目图正常渲染、
  筛选器（strand/topic/年份/卷型）工作、答案块可展开。
- 题量量级参考：英语题应在 6,000–9,000 道区间（17,225 总题含 400 份译本 + markscheme 伪题，
  剔除后落此区间属正常；**显著偏离就要查**，不要硬交付）。

## 9. 协作规则

- 用户指令优先于本文档；用户习惯分段放行（"继续"才推进），每阶段跑完主动汇报并停下。
- 改脚本前先读 PLAYBOOK.md 对应铁律；改任何真值数字必须同步改 `*_STATS.json` 断言（断言即文档）。
- 不要删 `data/pdfs/`、`data/v2full/`；任何破坏性操作先问用户。
- 用 TodoList 跟踪进度；长任务一律后台。
