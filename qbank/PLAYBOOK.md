# 题库工程 PLAYBOOK —— 可复用方法论与工作流

> 来源：IB 化学题库项目（`<项目目录>/qbank`，2026-11 完成）。
> 规模：`data/pdfs/` 977 份 PDF（manifest 980 行 = 977 pdf + 3 zip）→ 16 627 条题目边界 + 16 627 张裁图 → 11 557 行题库 → 2 179 张逐题答案块 → 3 个单文件 HTML 交付物。
> 这份文档写的不是"这个项目做了什么"，而是**下次遇到同类问题时该按什么顺序想、按什么顺序做**。
> 具体数字只作证据，不作结论——结论在每节的**规则**里。

---

## 0. 一句话总纲

**用最便宜的动作换最硬的信息：先证伪问题的定义，再选技术；先建可 red 的回路，再改内核；先独立重解析，再宣布正确。**

共同敌人是用昂贵的动作（猜、从零造、第四次重试）逃避便宜的动作（搜索、量测、独立复核）。

---

## 第一部分 · 方法论（10 条，跨项目可迁移）

### M1 先证伪"问题是什么"，再选技术路线

**这是本项目最贵的教训，出现四次。**

| 原始判断 | 实测真相 | 代价 |
| --- | --- | --- |
| "转录已完成 100%" | `finalize_qbank_v2.py --scope goal` 的分母是英语 needs_vlm 3748，全库实际受理 5371/11410 = 47.1% | 口径错，会让后续所有进度判断失真 |
| "1215 条 pdf_only 是扫描件，要 OCR" | ibdocs 官方卷 **100% 有文本层**。真因①：`main()` 从不读 `PDF_MANIFEST.csv` 做"题卷 + markscheme"配对（666 条）；真因②：锚点族太严，裸题号独占行 / `1 a` / 空格分隔 / `A1.` Option 前缀全漏（549 条） | 差点白跑一轮 OCR；实际改两处脚本，pdf_only 1215 → 137（剩下的全是本身没有答案卷的讲义），block 820 → 1898；后续讲义答案区再补 204 条 → 2179 |
| "38 份纯图像 PDF 必须 OCR" | 38/38 都能在公开源找到**未作答的干净原始卷**（`papers.xtremepape.rs`），映射表 `data/v2full/SCAN_TO_CLEAN.csv` 零 AMBIG | OCR 整条路线被消解，省 795 页 × 手写去噪 |
| "答案形态为'无'的还有 867 题，但实际已有答案" | UI 取的是上游 `QBANK_V2.csv` 的 `answer_type`（两文件配对血统），**看不见**下游 `STRUCTURED_ANSWER_BLOCKS.csv` 已有的精确答案块 | 717 条已有答案却显示"无" |

**规则**：
1. 任何"缺 X / 不全 / 100%"的判断，先问三件事：**X 的定义在哪一层？这个数字的分母是什么？下游是否已经有这个事实但上游看不见？**
2. 判断"要不要引入重型技术（OCR / VLM / 微调）"之前，先用**一条命令**验证对象性质（`pdftotext` 抽文本层长度 / `pdfplumber` 数 chars / `du` 看体积）。
3. 一个"缺"往往有**多个互不相同的成因**，必须先分桶计数再动手。1215 条 = 666 配对缺失 + 549 锚点过严，任何一个单独修都到不了 137。

---

### M2 真相源选几何，不选一维字符流

`pdftotext` 给出的是字符流：化学下标（H₂O）会散成独立行、两栏会串行、上下标丢失、`3.30 «%».` 里的数字会被误当题号。

`pdfplumber` 的每个 char 带 `(x0, top, size, fontname)`；`pypdfium2` 能按 `scale=2.0` 渲染位图。**版面结构只能从几何恢复**。

- v1（pdftotext）产物 `data/QUESTIONS.csv` 13 678 行，抽检 **44% 不是题**。
- v2（几何）产物 `data/v2full/BOUNDARIES.jsonl` 16 627 行，`anchor_family` 全部可解释。

**规则**：只要任务涉及"从版面切出结构单元"，第一步就是把页面几何化（`[(x0, top, size, bold)]` 按 `round(top)` 聚行），把字符流降级为**交叉校验轨道**，不当真相源。

---

### M3 序列先验取代规则枚举

题号是 `1..N` 的**严格递增整数序列**。这一条先验比任何正则都强。

实现（`scripts/segment_v2.py` 的 `decode()`）：
```
best[(n, j)] = min_i ( best[(n-1, i)] + |gap(i,j) - 120| / 1000 - score(j) )
gap = 页差 × 1000 + top 差        # (page, top) 严格递增
```
`score` 是候选行的先验加成（`bold +2.0`、`x0<55 +1.5`、裸题号 +1.0、`size≥10.5 +0.5`）。

效果：页码、版权码、分值标记、参考文献尾注这些"看起来也像题号"的噪声**自动被排除**，不需要为每种噪声写拦截规则。

**规则**：当目标对象存在天然的**单调/连续结构**（题号、页码、章节号、时间戳、序号），先把它写成序列解码问题（Viterbi / DP），而不是继续加正则。

---

### M4 分层，且每层有独立产物与独立验证

```
L0 几何化      页面 → 行几何 + 矢量图计数
L1 边界解码    行几何 → 题号链 → (page,y0)-(page,y1)
L2 裁图+文本轨  位图裁切 + 区域内原生文本（只作校验）
L3 忠实转录    VLM 读裁图 → STRICT JSON（可跳过）
L4 校验入库    硬闸门 + 隔离队列 → 题库行
```

每层落盘，每层有 verify：

| 层 | 产物 | 验证 |
| --- | --- | --- |
| L0/L1 | `data/v2full/BOUNDARIES.csv/.jsonl` | `verify_segment_v2.py`（28 checks） |
| L2 | `data/v2full/crops/`（877 目录 / 16 627 PNG） | 同上 + PNG 尺寸校验 |
| L3 | `data/v2full/VLM_TRANSCRIPTS.jsonl` | `verify_qbank_v2.py`（72 checks） |
| L4 | `data/v2full/QBANK_V2.csv/.db` | `verify_core` / `verify_qbank_v2` |

**跳过某层的合法姿势**：本项目后期明确"省掉 VLM 那步"（`m01639`），新入库的行一律 `stem_source=native_fallback` / `quality=low_untranscribed`——**降级要写在字段里**，不能静默。

**规则**：分层不是为了好看，是为了**当某层坏了，能定位到哪一层**，而不是"整条链重跑一遍看结果"。

---

### M5 硬闸门 + 隔离，而不是丢弃

- 硬闸门：`perfect_1_to_N`（链必须是完整 1..N 无缺号）、`gfx_in_region`（图元中心必须落在块内）、`(file, qnum)` 唯一、`qid` 唯一、`empty_stem == 0`。
- 不完美的一律进 `data/v2full/REVIEW_QUEUE.jsonl`（520 条），**不删、不静默改**。
- 答案侧同理：`ANSWER_PSEUDO_EXCLUDE.csv`（11 条）、`GLUED_ANSWER_SPLITS.csv`（10 条）、`SMASHING_ANSWER_ONLY.csv`（508 条）都是**显式名单文件**，谁被排除、为什么，一眼可查。

**规则**：所有"剔除"必须是**一份落盘的名单 + 一个可复算它的脚本**，不能是散在代码里的 `if`。

---

### M6 口径差 ≠ 数据错（必须能证明）

审计 D2 有 61 条 `SECTION_RENUM` 不是 `MATCH`。看起来像错链，实际上是**同一事实的两种编号空间**：

- 题卷侧：`segment_v2.section_chain()` 把 `A1..G5` 按节字母首现重编号成 `1..N`。
- 答案卷侧：`rebuild_structured_answer_blocks.py` 的 `optsec` 族按 `(sec, q)` 分节去重后重编号。

61 条全部 `anchor_mode=optsec`，集中在 3 份 May 卷。**独立复核用一条与两套编号都无关的性质**：把块按 `qnum` 排序后，`(节字母, 节内题号)` 序列必须严格单调递增 → 成立 → 非错链。

同类：study 页 `aform` 里 `exact_block 2041` 与 `STRUCTURED_ANSWER_BLOCKS` 的 2179 差 138，是"同时有字母答案"的归并优先级（`glued → answer 文本 → block`），是**正确口径**不是漏算。

**规则**：遇到"数不对"，先分三类：① 真错；② 口径差（不同编号/去重/优先级空间）；③ 时点快照过期。**类别判定必须用一条独立性质来证，不能靠"我觉得应该是"**。证完把这条独立性质写进 verify，下一个人就不用重新怀疑。

---

### M7 审计器必须从源头重新解析

`scripts/audit_all.py` 的四个审计器，一律**不复用被测产物**：

- D1 `audit_answer_key.py`：直接从 210 份答案卷 PDF 重新解析 MCQ 字母，与 `data/PAIRS.csv` 逐条比 → **3514/3514 MATCH，零 MISMATCH**。
- D3 `audit_volume_letters.py`：从答案表 PDF 独立解析 → **3611/3611 MATCH**。
- D2 `audit_answer_blocks.py`：对 2179 条答案块重算几何与锚点。
- D4 `audit_consistency.py`：重复组冲突 / 选项越界 / 题号断链。

**审计器自己错了三轮**（这条比结论更值钱）：
1. 580 行 `answer_file` 空 → 必须回退 `answer_pdf` 绝对路径；
2. `QHEAD` 只允许 `[A-Z(]` → 匹配不到小写子问 `1 a Award [1]`，26 条误报；
3. `A 1 0 C` 被 pdfplumber 按字符拆开 → 要加 `(?!\d)`，并对"压掉全部空白版"再试一遍。

**规则**：审计器出错时，**第一反应是怀疑器**。写审计器的第一件事是把它的已知失效模式列成清单。

---

### M8 用 RED 回路把"选型"变成"可证伪结论"

不要写"我选择了向量检索"这种判断，要写成能被一次跑推翻的实验。

- P5 想"译本继承英文分类"，试了**七条配对判据**，逐条量测后全部不可用：

| 判据 | 结果 |
| --- | --- |
| `(url 目录, 去语言 basename) + qnum` | 命中 2641 / 5349，miss 2708 |
| 只用 `url 目录 + qnum` | miss 0 —— **假命中**（同目录 12 份同 paper 的 TZ 卷） |
| stem 数字多重集 Jaccard | unique 262 / numeric 2386 / weak 2701 |
| 结构指纹 `(n_gfx>0, has_visual, has_options, marks, stem_source)` | ambig 255 / unique 7，最高 0.725 |
| 页脚卷号 `M13/4/CHEMI/HPM/FRE/TZ0/XX` | en 52/298、non-en 45/262 可抽，miss 30 |
| 题号集合唯一性 | 多候选占 156/262 |
| `n_gfx` 向量余弦 | 出现 `0.98565 vs 0.98565` **完全并列** |

根因（决定性）：`Chemistry paper 1 TZ1 HL` 与 `TZ2 HL` **40 题里 31 题 stem 逐字相同**；SL 30 题里 26 题。→ 文件级唯一配对**在数学上不可行**，不是"再试试别的指纹"。

又：逐行继承钥匙 `(session, paper, level, qnum)` 能 miss 0，但同钥匙下 en 候选 1–5 个且主题常常不同（`topic_differs_3 3312` / `topic_differs_2 1272`），只有 342 行主题唯一 → **继承会给 5000+ 行错标签**。

结论变成可执行动作：放弃继承，`classify_v2.py` 加 `--all-langs` 自己跑一遍 L0 + L2（153 标签只嵌一次，5349 条 query 单独嵌）。

**规则**：每个"路线选择"都要配一个能算出数字的探针，并把**否定结果**写进文档（`QBANK_V2_README.md` §10.10 就是一张失败表）。否定结果比肯定结果更省后人时间。

---

### M9 循环依赖必须显式建模

两个真实约束，起初都表现为"跑完数字不对"：

1. **rebuild ↔ explorer**：`rebuild_structured_answer_blocks.py` 从 **HTML 的 `<script id="qbank-data">`** 取 rows（不是 CSV）→ 新增的行必须先出现在 HTML 里。解法是两趟：
   ```
   QB_ALLOW_DRIFT=1 build_explorer_v2.py   # pass1: 放松断言出 HTML
   rebuild_structured_answer_blocks.py     # 现在能看见新行
   rebuild_iblaurel_answer_blocks.py
   build_explorer_v2.py                    # pass2: 正式 HTML
   ```
2. **两个 rebuild 互相抢行**：`rebuild_structured_answer_blocks.py` 会把 iBLaurel 讲义的行按普通锚点抢走（把 `iblaurel_*` 改成 `optsec/qprefix`）。解法是**所有权前缀**：讲义脚本的目标条件是「讲义文件 **且** `anchor_mode` 不以 `iblaurel_` 开头」，结构化脚本接管后再由讲义脚本认领回来。

**规则**：一旦发现"必须先跑 A 才能跑 B，但 B 又改 A 的输入"，不要试图合成一个脚本；**显式写成两趟 + 一个逃生阀环境变量**（`QB_ALLOW_DRIFT`），并把顺序写进 README 的固定工序段。

---

### M10 确定性重建 + 断言即文档

- 全库任何数字都能从源 PDF **确定性重算**；中间产物全部落盘可 diff。
- **断言即文档**：`build_explorer_v2.py` / `verify_explorer_v2.py` 里几百条硬断言就是"当前真值的唯一记载"。真值变了必须同步，否则闸门退化成噪声（这就是 `SEGMENT_V2_STATS.json` 要手工重算的原因——`segment_v2.py --all` 会抹掉增量合并结果）。
- **时点快照必须标注**：`data/v2full/FINAL_DELIVERY.json` 里的 11410 / en 6061 是历史快照；现行真值是 `QBANK_V2_STATS.json` 的 11557 / en 6208。README §11.4 表格专门加了「现值」列来并置两者。

**规则**：
1. 每个交付数字都要能追到一条命令；
2. 断言失败时，先判断是"数据变了"还是"断言过期"，两者处理方式相反；
3. 文档里凡是会变的数字，要么标注时点，要么指向一个 stats 文件。

---

## 第二部分 · 工作流（七阶段，可照搬结构）

### 链路总览

```
采集 → 分段(L0-L2) → [转录 L3] → 配对答案 → 分类 → 交付物 → 审计 → 增量
```

### 阶段 0 · 采集与清单

- Spider 只写 **profile**（`qbank/profiles/*.json`），里面零站点专用 CSS/正则；接新站点只加 JSON。
- 幂等去重：`qid = sha1(norm(stem) + norm(options) + source)[:20]`，`norm()` = NFKC + 去空白 + 去标点；SQLite `INSERT OR IGNORE`。
- 断点续跑：Scrapy `JOBDIR`（请求级）+ 数据库唯一键（记录级），两层都要，只靠一层会重复抓或漏抓。
- **产物**：`data/PDF_MANIFEST.csv`（列 `source,kind,name,url,filename,note`）、`data/pdfs/<source>/*.pdf`。

### 阶段 1 · 分段

```bash
.venv/Scripts/python.exe scripts/segment_v2.py --all --crops    # 全量
.venv/Scripts/python.exe scripts/ingest_incremental.py A.pdf B.pdf   # 增量（推荐）
```

- 锚点族 `FAMILIES`：`ib_num`（`12.`）/ `ib_q`（`Q3.`）/ `ib_qhash`（`Q# 194`）/ `ib_section`（`A1.` 分节）。
- 讲义类文档要先用 `PRACTICE_RX` / `ANSWERS_RX` 划定题目区，否则 Viterbi 会落到答案区（`answer_zone()`）。
- 输出：`BOUNDARIES.csv/.jsonl`（16 627 行）、`crops/`（16 627 PNG）、`NATIVE_TEXT.jsonl`。

### 阶段 2 · 转录（可选）

```bash
.venv/Scripts/python.exe scripts/transcribe_vlm.py --all-needs-vlm --workers 4
```

- 只在 `needs_vlm`（有矢量图 / 有 U+FFFD / 文本 < 40 字符）时跑。
- STRICT JSON + guided decoding + pydantic `extra=forbid` + latex 配平；失败进 `REVIEW_QUEUE.jsonl`。
- **长作业要配守护**：`watch_convergence.py --interval 180`，覆盖 ≥99% 就 finalize 一次后退出；收尾判据只认日志里的 `WROTE` / `TRANSCRIBE_EXIT=`，不认启动器 echo。

### 阶段 3 · 答案侧

```bash
.venv/Scripts/python.exe scripts/rebuild_structured_answer_blocks.py
.venv/Scripts/python.exe scripts/rebuild_iblaurel_answer_blocks.py
```

- 题卷 ↔ markscheme 靠 **manifest 同目录配对**（名字严格差 ` markscheme`），不靠正文卷号。
- 长答题答案块按题号锚点精确裁切；合订本要先用 `Q# 1/` 二次出现 / `mark scheme` 独占行定出题目区/答案区边界。
- 输出：`STRUCTURED_ANSWER_BLOCKS.csv`（2 179 行）+ `structured_answer_blocks/`（2 179 PNG）。

### 阶段 4 · 分类

```bash
.venv/Scripts/python.exe scripts/classify_v2.py --all-langs
```

- L0 规则（题型 / 用途 / 认知 / 选项来源）+ L1 分类法（153 标签）+ L2 零样本嵌入（`nomic-embed-text`，dim 768）。
- `--all-langs` 给译本单独跑一遍；**不继承**（见 M8）。
- 输出：`V2_CLASSIFIED.csv`（6 208 行 en）、`V2_CLASSIFIED_ALL.csv`（11 557 行）。

### 阶段 5 · 交付物

```bash
.venv/Scripts/python.exe scripts/build_explorer_v2.py   # IB_CHEM_EXPLORER_V2.html 9.19 MB
.venv/Scripts/python.exe scripts/build_study_v2.py      # IB_CHEM_STUDY_V2.html   8.91 MB
.venv/Scripts/python.exe scripts/build_v2_viewer.py     # IMAGE_VIEWER.html     15.69 MB
```

- 三个**单文件 HTML**，数据内联在 `<script id="qbank-data">` / `qdata` 里，双开即用、无服务端。
- 位图 + 文本双轨：题面用裁图（保真），索引/搜索用文本（可检索）。
- 页面口径必须**由页面自身事实推导**，不要照抄上游列（见 M1 第四条）。

### 阶段 6 · 审计（九闸门）

```bash
rm -rf scripts/__pycache__          # 铁律：verify_explorer_v2 / verify_segment_v2 把 pycache 当失败
for s in core segment_v2 qbank_v2 classify explorer_v2 study_v2 v2_viewer ui lang_equiv; do
  .venv/Scripts/python.exe scripts/verify_$s.py
done
.venv/Scripts/python.exe scripts/audit_all.py   # 退出码 = 失败数
```

当前九闸门真值：`core 0 / segment_v2 28 / qbank_v2 72 / classify 31 / explorer_v2 364 / study_v2 75 / v2_viewer 22 / ui PASS / lang_equiv 0`。

`audit_all.py` 是**独立重解析**轨道，与上面九个 verify 不同源，**慢得多**（2026-11-25 复跑：D1 176 s + D2 127 s + D3 322 s + D4 1 s ≈ 10.5 分钟，因为要从 210 份答案卷 / 3 611 行 / 2 179 个块重读 PDF）。它的结论：`D1 3514/3514 MATCH`、`D2 blocks 2179 全 ok（anchor MATCH 2051 + SECTION_RENUM 61，均 optsec）`、`D3 3611/3611 MATCH`、`D4 重复组 465 冲突 0 / 越界 0 / 断链 0`，退出码 `=== 0 audit(s) failed ===`。**跑它要放后台**（前台 300 s 必超时）。

### 阶段 7 · 增量入库（六步，可直接照搬）

1. 干净副本落 `data/pdfs/<source>/`，命名 `Name_<sha1前8>.pdf`。**必须是 `data/pdfs` 子树**（`segment_v2.find()` 与 `rebuild_structured_answer_blocks.pdf_index()` 只认这里）。
2. `data/PDF_MANIFEST.csv` 追加行；`url` 必须含 `<YEAR> Examination Session`（`session_of()` 靠它）；题卷与 markscheme 同 url 目录、名字严格差 ` markscheme`。
   → 这两步用 `scripts/ingest_clean_pdf.py --dry-run` 一次做完，幂等。
3. 备份 `data/v2full/{BOUNDARIES.csv,BOUNDARIES.jsonl,NATIVE_TEXT.jsonl,SEGMENT_V2_STATS.json}` 与 `data/PDF_MANIFEST.csv`。
4. 逐卷隔离目录 + 合并，**别直接 `--all`**（`ingest_incremental.py`，已分段会 `REFUSE: already segmented`）。
5. `build_qbank_v2` → `classify_v2` → `rebuild_structured_answer_blocks` → `rebuild_iblaurel_answer_blocks` → 三个 build。
6. 断言同步新真值 → 清 pycache → 九闸门。

---

## 第三部分 · 踩坑清单（按类别，遇事先查这张表）

### 文件与编码

| 坑 | 症状 | 解 |
| --- | --- | --- |
| **换行符混用** | `io.open(newline="")` 替换静默 count=0 | 本项目 `build_explorer_v2.py` / `verify_explorer_v2.py` / `build_study_v2.py` / `verify_study_v2.py` / `segment_v2.py` / `QBANK_V2_README.md` 是 **CRLF**（替换串必须带 `\r\n`）；`classify_v2.py` / `ingest_incremental.py` / `build_v2_viewer.py` 是 **LF**。改前先 `grep -c $'\r' file` |
| 控制台 GBK 乱码 | 以为文件编码错 | 文件本身没坏，是 stdout：`sys.stdout.reconfigure(encoding="utf-8", errors="replace")` |
| BOM | `csv.DictReader` 首列带 `\ufeff` | 一律 `encoding="utf-8-sig"` 读；写用 `utf-8-sig`（Excel 友好） |
| Excel 公式注入 | 值以 `=` `+` `-` `@` 开头 | `guard(v)` 前置单引号 `'` |

### 正则与版式

| 坑 | 症状 | 解 |
| --- | --- | --- |
| 绝对 x 阈值 | `FAM_XMAX=62` 掐掉合法题号列，52 条退化 | 改**相对**判据 `x0 - page_left[pno] <= 20`（阈值由旧备份 1830 条成功锚点回测得出） |
| 前缀太宽 | `\bpractice\s+questions\b` 命中导语 `…practice questions & full answers…`，清空候选池 | 必须带行首编号前缀 `^\s*\d{1,2}\s+` |
| first-seen-wins | 锚点被练习题页的 `5. B` 选项行骗走 | 每族每问**保留全部命中**，再按结构性条件筛 |
| 答案列混进锚点 | 算式 `3 . 3 0 «%».`（x0=145.1）冒充题号 | 加列位置约束 + 在答案表里只从窄带取字母 |
| 页眉/页脚当数据 | `marks = "'- 15 - N15/4/CHEMI/HPM/ENG/TZ0/XX'"` | 判据"不以 `[` 开头即判脏置空"，脏值实测 119 条全来自 VLM |
| 下划线骗解析 | `paper_1B` / `_SL` 全失配 | `paper[\s_]*([0-9][ab]?)` + `(?:^|[^a-z])(hl|sl)(?:[^a-z]|$)` |
| 首字符类太窄 | `QHEAD` 只允许 `[A-Z(]` → 漏小写子问 `1 a Award [1]` | 放宽到 `\s+[A-Za-z(]` |
| 字符被拆开 | `A 1 0 C` 被 pdfplumber 按字符拆 | 加 `(?!\d)`，并对"压掉全部空白版"再试一遍 |

### 缓存与依赖

| 坑 | 症状 | 解 |
| --- | --- | --- |
| `<script>` id 记错 | study 页是 `qdata`，explorer 是 `qbank-data` | 读模板前先 `grep -o 'id="[a-z-]*"'` |
| 缓存不失效 | 重切同名文件后旧转录仍被用 | `stem_source` 键是 `<crop 文件名>|<crop 父目录名>`；转录记录图片路径在 `_meta.image`，不在顶层 `image` |
| pycache 当失败 | `verify_explorer_v2` / `verify_segment_v2` 报错 | 每次 verify 前 `rm -rf scripts/__pycache__` |
| `s.index()` 切片替换 | 命中文件开头 docstring 里的同名文本，整段被替换成垃圾 | 一律先 `assert s.count(old) == 1` 再 replace |
| `KeyError: 'optsec'` | `order` 列表硬编码了条件构建的键 | `order = [n for n in (...) + ("optsec",) if n in index]` |
| `TypeError: cannot unpack non-iterable int` | `merge()` 某分支 `return 0` | 先跑 `--dry-run`，检查返回值形状 |
| 探针自身笔误 | `TypeError: 'int' object is not subscriptable` | 先修探针再怀疑数据（`fp(x)` 里 `x["qnum"]` 已是 int） |

### 成本与性能

| 坑 | 量级 | 解 |
| --- | --- | --- |
| PDF 重复打开 | 3514 条逐条开 210 个 PDF，超 600 s | **按文件缓存**解析结果 |
| `pdftotext` A2 大页 | 单次可超 240 s | `subprocess.run(timeout=)` + 降窗口重试（`last=6 → 4 → 2`） |
| VLM 吞吐 | `workers=4` 稳态 0.072 img/s；`w=1` 0.057；`w=8` **零增益** | 全量 16 480 张 ≈ 60 h，先算清再决定要不要跑 |
| 嵌入 | 153 标签只嵌一次，复用给所有 query | 别在循环里重嵌 docs |

### 数据语义

| 坑 | 真相 | 解 |
| --- | --- | --- |
| `marks` 不是总分 | 是**各小问分值序列**（`"[1] [2] [1] [2]"`，也有 `"[11]"` 当总分）；521 个 distinct 值 | 只清洗不规范化；从原生文本抽出来的是**下界**（跨页题后续小问在下一行） |
| `PAIRS.n_marks` 全是 0 | 3290/3584 是 `'0'`（MCQ 无分值） | 别用它填空 marks |
| Paper 1 没有 marks | 选择题卷面本身不印分值 | 低覆盖 ≠ 缺失，不要伪造 `[1]` |
| `formulas` 抽不出来 | 宽松正则 904 行 → 加过滤 31 行 → 头部限定 21 行，且下标/电荷全丢 | 明确**不做**，只在文档里写理由 |
| 译本 = 同题异译 | 313/314 同目录严格孪生，TZ 分组逐题同题号 98.06% | 不删数据，只剔本地转录队列 |

---

## 第四部分 · 新项目起手 checklist

拿到一个"从半结构化文档里抽数据 + 建索引 + 出界面"的活，按这个顺序走：

**第 0 小时 · 只读不改**
- [ ] 用一条命令验证对象性质（文本层？扫描件？页数？体积？重复率？）
- [ ] 数一遍"我以为是问题"的东西**实际有多少、怎么分桶**
- [ ] 找现有产物里的**分母定义**（哪个脚本、哪个 scope、排除名单在哪）
- [ ] `grep` 一遍已有 verify 的断言，确认"真值"记在哪

**第 1 小时 · 建回路**
- [ ] 一条 5 秒内能跑完、当前输出 red 的命令（`pyright <file>` / 最小脚本 / 一条断言）
- [ ] 一个能算出数字的探针（不写"我认为"，写"跑出来是"）

**第 2 小时 · 定型**
- [ ] 真相源选定（几何 / DOM / API / 源文件），并写清退路
- [ ] 分层切分，每层产物 + verify 名先定
- [ ] 硬闸门与隔离队列先定，再写解析
- [ ] 命名规范先定（id 生成规则、文件名 `<name>_<sha1前8>`）

**实施期**
- [ ] 每改一处，回头同步断言（否则闸门变噪声）
- [ ] 每个"路线选择"配一次可推翻它的量测
- [ ] 长作业配守护进程 + 只认日志哨兵
- [ ] 每次跑 verify 前清缓存

**收尾**
- [ ] 九闸门全绿（含审计器独立重解析）
- [ ] 清场：删本轮中间代 `.bak`，留可回滚点并写进文档
- [ ] 文档补三节：**否定结论表**（试过什么、为什么不行）、**时点快照 vs 现值**、**回滚点清单**

---

## 第五部分 · 本项目现值的定位入口

| 想知道 | 看这里 |
| --- | --- |
| 现行权威数字 | `data/v2full/QBANK_V2_STATS.json` / `SEGMENT_V2_STATS.json` / `V2_CLASSIFY_STATS.json` |
| 全链真值对照表 | `QBANK_V2_README.md` §11.4（含「现值」列） |
| 字段语义 | `QBANK_V2_README.md` §3（34 列） |
| 各类剔除名单的判定依据 | §10.4.1（伪题）、§10.8（smashing 508）、§10.10（译本）、§12.1–12.5（审计） |
| 增量入库姿势 | §11.5（六步） |
| 审计结论与失效模式 | `AUDIT_REPORT.md` |
| 分段方案与成本 | `SEGMENT_V2_PLAN.md` §3 / §6 / §7 |
| 分类选型与 RED 回路 | `CLASSIFY_REPORT.md` §5 |
| 语言卷等价性五层证据 | `LANG_EQUIV_REPORT.md` §2 |
| 覆盖度与公开边界 | `COVERAGE_AUDIT.md` |

**回滚点**（7 个 `.bak`，均在本轮脚本升级前；m05803 清理时已整批移出工作区到 `%TEMP%\qbank-trash-20261208\moved\`，路径与下表相同，挪回原位即回滚）：

| 路径 | 覆盖哪次改动 |
| --- | --- |
| `scripts/build_qbank_v2.py.bak-m05089` | native 回写 options / marks（§10.9） |
| `scripts/build_study_v2.py.bak-m05089` | `display_stem` 无条件裁选项尾巴 + `MIN_STEM_HEAD` |
| `scripts/verify_study_v2.py.bak-m05089` | 跨行 A–D 序列正则检查 |
| `scripts/classify_v2.py.bak-m05344` | `--all-langs` 双语言分类（§10.10） |
| `scripts/build_v2_viewer.py.bak-m05450` | 分类字段进 viewer payload |
| `scripts/verify_v2_viewer.py.bak-m05450` | 16 → 22 checks |
| `ui/v2_viewer.template.html.bak-m05450` | 分类 chip / 徽章 / 详情段 / About 段 |

另有一个**数据级**快照 `data/v2full/STRUCTURED_ANSWER_BLOCKS.csv.bak-m00481`（block 820 时代的旧答案块表，963 KB），现同样在暂存区。它比现行 2 179 行版本落后三代，只在需要回溯「讲义答案区接管之前长什么样」时有用。

**`data/tmp/` 在 m05803 已整批移入暂存区**：`bak-m04300/`（整库快照）、`xp/*.json`（扫描件 probe 缓存）、`ibdocs/twins.json`（`match_by_text.py:134` 的孪生表）。其中 78 条伪题原样已另存为 `data/v2full/ANSWER_PSEUDO_EXCLUDE.m04300-orig78.csv`，留在盘上；要把 §11 的换源流程当模板复用到新项目，从暂存区取回 `data/tmp/` 与同族脚本即可。