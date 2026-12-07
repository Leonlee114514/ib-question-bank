# 题库题目↔答案对应正确性审计报告

生成时间：2026-11-22 · 目标 `goal-eddda598-66d8-48fe-bbd0-2d7cfb26a4af`
复现入口：`.venv/Scripts/python.exe -u scripts/audit_all.py`

## 结论

| 审计 | 覆盖 | 结果 |
| --- | --- | --- |
| D1 MCQ 字母答案 ↔ 答案表重解析 | 3514 条 `pairs_exact` 字母答案 / 210 份答案卷 | **3514 MATCH，0 MISMATCH** |
| D2 逐题答案块锚点 | 2112 条 `exact_block` | geom 2112 ok · png 2112 ok · **anchor MATCH 2051 + SECTION_RENUM 61（口径差）· 0 真错链** |
| D3 全库字母答案 ↔ 答案表重解析 | 3611 条 `mcq_letter`（含 97 条 `volume_letter`） | **3611 MATCH，0 MISMATCH** |
| D4 库内一致性 | 11557 行 | 重复题答案冲突 **0** · 答案越界 **0** · 题号断链 **0** · 置信度无异常 |

没有任何一条已入库的答案被审计证明为错。审计过程中发现并修掉的三类**构建缺陷**（不是答案错）见下。

## D1：MCQ 字母答案独立重解析

`scripts/audit_answer_key.py` 不复用任何既有解析结果，直接从答案卷 PDF 重新解析答案表，再与 `data/PAIRS.csv` 的 `answer_text` 逐条比对。

- 4 列文本答案表用 `TXT_ROW = (\d{1,3})\.\s*([A-D])(?![A-Za-z])` + `setdefault` 首现优先。
- iBLaurel 讲义的三列表格用坐标列 `QCOL=(52,62)` / `ACOL=(96,110)` / `ROW_TOL=6`。

失败过的方向：最初统一用纯文本正则，报 7 处 MISMATCH，全部集中在两份 iBLaurel 讲义；实测是正则抓到了 `Reasoning` 列里的裸字母 `A`，改坐标法后全 MATCH。**这是审计器缺陷，不是库数据错误。**

## D2：逐题答案块锚点

`scripts/audit_answer_blocks.py` 核 `data/v2full/STRUCTURED_ANSWER_BLOCKS.csv` 的 2112 条：几何合法、PNG 在盘、起点页 `y_start` 处行首题号等于 `qnum`。

- `geom 2112 ok`、`png 2112 ok`。
- 锚点：`MATCH 2051`、`SECTION_RENUM 61`、`QNUM_DIFF 0`、`NO_QNUM 0`。
- 61 条 `SECTION_RENUM` 全部 `anchor_mode=optsec`，分布在 3 份 May 卷（`Chemistry paper 3 TZ2 HL_{e16d9239,4caa0600,b7a53639}.pdf`）。它们是同一份答案卷内按 Option 节重编号（`A1 A2 … B1 … G4`），与题卷侧 `segment_v2.section_chain()` 重编号到 `1..N` 的空间不同 —— **口径差，不是错链**。独立复核：按 qnum 排序后 `(节字母, 节内题号)` 严格单调递增。

审计器三轮修缺陷，每轮都是审计器自己错：
1. 580 行的 `answer_file` 为空、只有 `answer_pdf` 绝对路径 → 加回退。
2. `QHEAD` 只允许题号后接 `[A-Z(]`，匹配不到 `1 a Award [1]`（小写子问）→ 26 条误报。
3. `A 1 0 C T w o` 被 pdfplumber 按字符拆开，`A 1 0` 被读成题号 1 → 加 `(?!\d)` 并对「压掉空白版」再试一遍。

## D3：全库字母答案（含卷级兜底）

`scripts/audit_volume_letters.py` 把审计面从 `PAIRS.csv` 扩到整个 `QBANK_V2.csv` 的 3611 条 `mcq_letter`，包括 97 条来自卷级答案表的 `volume_letter`。答案卷定位按 `PAIRS`（题卷, 题号）优先、回退 `VOLUME_ANSWERS`（题卷）。

**3611/3611 MATCH。** 过程中确认：iBLaurel 讲义必须走坐标解析（文本正则会从 `Reasoning` 列捞字母，造成 7 MISMATCH + 60 NOT_IN_TABLE 的假警报）。

## D4：库内一致性

`scripts/audit_consistency.py` 查四类不依赖二次解析的自洽性：

- **重复题答案冲突 0**。465 组重复题（stem + options 归一后相同）。
  - 判据演进两次：先只按 stem 分组 → 3 组冲突，查证是 MCQ 干题被反复使用（"What is the name of the following compound"），区分信息在结构图与选项里；改 stem + options 后降到 1 组。再查那 1 组发现两份卷选项顺序不同（同一正确内容 `(+,+)` 在 A 卷是 D、B 卷是 C）→ 改为比对**答案指向的选项内容**而非字母，归零。
- **答案越界 0**。1574 条同时有 `mcq_letter` 答案与可解析选项的行：字母均在选项范围内。
  - 另有 2 条选项只有 2 项（`V2-98317ba2d123-029`、`V2-2423ef51f558-023`），是上游选项提取截断（选项文本换行后被丢），归入 `short_options` 单独报告，不算答案错。
- **题号断链 0**。560 个文件全部是 `1..N` 连续无缺号。
- 置信度分布：`pairs_exact/high 3541`、`volume_letter/high 97`、`pairs_exact/medium 43`、其余无答案。

## 审计发现并修掉的构建缺陷

### 1. 卷级兜底答案整卷原文塞进每一行（已修）

`scripts/build_qbank_v2.py` 的 `volume_fallback` 分支把 `VOLUME_ANSWERS.answer_full_text` 整段塞给该文件的每一行，共 1362 行 / 187 文件：

- 1208 行是残渣字母 `A`（上游只切出一行）。
- 108 行是整卷 40 行字母表（`D\nC\nD\nC…`），且**列序被读成行序**——4 列答案表被上游切分读成列优先。

修法：新增 `scripts/build_volume_letters.py`，直接从答案表 PDF 独立解析 `(answer_file, qnum, letter)` → `data/VOLUME_LETTERS.csv`（3360 条 / 96 文件，`MIN_QNUMS=20` 过滤非答案表）。`build_qbank_v2.py` 改为按题号取单字母、`answer_source="volume_letter"`，`volume_fallback` 归零。

- 97 条原本是整表 blob 的行全部纠正（97/97 与真值不一致）。
- 1265 条定性为**答案卷本身没有字母表**（Paper 1B 是 data-based 长题，答案卷正文是评分细则表格），它们的答案被清空而不是留着错的。

### 2. 有答案块却被判为「仅参考」（已修）

`scripts/classify_v2.py` 的 `study_type` 只看 `answer` 文本列，导致 **1974 条已经有逐题答案块 PNG 的题被标成 `reference`（不可刷）**。改为 `elif ans or r["qid"] in BLOCK_QIDS:`，`BLOCK_QIDS` 从 `STRUCTURED_ANSWER_BLOCKS.csv` 的 `decision=block` 行加载（2112 条）。结果 `study_type {graded 3611, self_mark 2001, reference 596}`。

### 3. 答案块锚点可被答案列数值冒充（已修）

答案列里的数值（`3 . 3 0 «%».`，x0=145.1）能命中 `dot` 族正则，造成 2 条真错链。首版用绝对阈值 `x0 <= 62` 修补，结果**掐掉 52 条合法锚点**（各卷题号列 x0 从 42.6 到 82.1 不等）。改为相对判据 `x0 - page_left[pno] <= 20`，阈值由 1830 条已成功锚点回测得出（真实偏移 ≤15pt，仅 2 个异常在 91/94pt）。修后 `dot` 1830→1963，零退化。

## 70 条「无答案图」的定性

上一轮遗留的 70 条 `no_answer_img` 全部是 `source=ibdocs`、`answer_type=mcq_letter`、`form=mcq_single`、`dans` 非空、`anspdf` 空，分布正好是 m26 两份 Paper 1A（40+30）。UI 走 `mcq && r[C.dans]` 分支渲染「标准答案 · 选择题字母」，不读答案图。**它们有答案可揭示，`no_answer_img` 只是计数口径**，不需要找源。

## 剩余不可判定项

无。所有已入库答案均经二次独立解析确认；未确认的 1265 条卷级答案已清空并标记为无答案，而不是留着可能错的值。

## 复现

```bash
rm -rf scripts/__pycache__
.venv/Scripts/python.exe -u scripts/audit_all.py        # D1..D4
.venv/Scripts/python.exe -u scripts/audit_all.py d3     # 单跑一项
```

产出：
- `data/v2full/AUDIT_ANSWER_KEY.csv`（D1）
- `data/v2full/AUDIT_ANSWER_BLOCKS.csv`（D2）
- `data/v2full/AUDIT_VOLUME_LETTERS.csv`（D3）
- `data/v2full/AUDIT_CONSISTENCY.json`（D4）