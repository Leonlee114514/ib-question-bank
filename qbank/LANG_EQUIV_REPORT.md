# 外语卷核验：官方译本，不是新题

> 结论：`ibdocs.re` 里的西班牙语 / 法语 / 德语 IB 化学卷是**同一套英语考卷的官方多语译本**，题目逐题对应、数值与公式跨语言不变，剔除它们不会损失任何独有题目。

核验脚本：[scripts/verify_lang_equiv.py](scripts/verify_lang_equiv.py) · 机器可读证据：[data/LANG_EQUIV.json](data/LANG_EQUIV.json) · 剔除审计清单：[data/EXCLUDED_NON_ENGLISH.csv](data/EXCLUDED_NON_ENGLISH.csv)

```bash
cd qbank
.venv/Scripts/python.exe scripts/verify_lang_equiv.py   # 10 项断言，写 LANG_EQUIV.json
```

## 1. 判定对象

`data/PDF_MANIFEST.csv` 共 972 份 PDF，其中 314 份在文件名与 contentUrl 上同时带语言标记：

| 语言 | 文件数 | 题干行数 (`QUESTION_TYPES_ALL.csv`) | 逐题答案 (`PAIRS.csv`) |
| --- | --- | --- | --- |
| 西班牙语 es | 184 | 1,450 | 43 |
| 法语 fr | 84 | 1,630 | 0 |
| 德语 de | 46 | 899 | 0 |
| **合计** | **314** | **3,979** | **43** |

标记样本：`Chemistry paper 1A TZ3 HL Spanish_dcc2efd7.pdf`、`Chemistry paper 1 HL French_3b6638f2.pdf`、`Chemistry paper 1A TZ3 [German] HL_fd44d65f.pdf`、`Chemistry SL (Spanish) Paper 2_1a852efa.pdf`。

文件名与 contentUrl 的语言标记在 **314/314** 份上完全一致（`disagreements=0`）；对其余 658 份英语卷做收紧后的西/法/德停用词扫描，未标记外语命中 **0** 行。初版正则含 `\bder \b|\bdie \b` 曾误报 9 行，全是 `van der Waals' forces` / `dipole-dipole` 英语题，已剔除该特征。

## 2. 五层证据

判据按强度递增，最强的在最后。**数字、化学式、单位、方程式在翻译中不变**，是决定性信号；共享 A/B/C/D 选项字母不作判据（所有 MCQ 都有）。

### ① 考季目录共址

`folders_with_foreign = 30`，`folders_with_english_and_foreign = 30`，覆盖率 **1.0000**。每一份外语卷所在的内容目录里都同时放着英语卷——译本与母卷本来就是同一个考季、同一个 paper 的文件组。

### ② 同目录严格孪生

去掉语言标记与 8 位哈希后缀后比对 basename：

- `exact_same_folder_and_basename = 166`（同目录、同规范化文件名）
- `fuzzy_same_folder = 147`（同目录、LCP ≥ 10 的近似孪生，多为 markscheme / 合订本命名差异）
- `no_twin = 1`：`Chemistry SL (Spanish) Paper 2_1a852efa.pdf`，位于 `.../2025 Examination Session/More Papers N25`，该目录另有 6 份英语 P1A/P1B/P2 HL/SL TZA 卷。

**313/314** 外语 PDF 能在同一目录找到英语孪生。

### ③ TZ 精确分组的逐题核验（决定性）

分组键为 `(folder, paper, level, timezone)`。第一版探针用 `(folder, paper, level)` 漏掉 TZ，把 TZ3 西语卷错配到 TZ1 英语卷（西语 q20 的 ∆H 方程组对上英语 "potential energy profile"），已修正。

| 指标 | 值 |
| --- | --- |
| 同时含英语与外语的分组 | 35 |
| 外语题干行 | 1,698 |
| 英语孪生卷存在同题号 | 1,665 → **98.06%** |
| 同题号且共享 ≥2 个数值 token | 1,307 → **78.50%** |
| 同题号且共享 ≥3 个数值 token | 1,034 → 62.10% |

按语种：es 949/972 同题号、758 共享 ≥2 数值；fr 382/389、300；de 334/337、249。三者都在 0.98 以上，没有任何一个语种呈现「独立题库」特征。

未对齐的 33 行是同题号缺失（图表题的题干与数字都在图里、pdftotext 小数逗号 `2,5` vs `2.5`、以及 38 个纯图像 PDF 中的 10 份西语卷没有文本层），不是新题。

### ④ 逐题 side-by-side 实证

证据文件 `LANG_EQUIV.json` 的 `gold_side_by_side` 保存 6 条（每语种 2 条，均要求共享 ≥3 个数值 token 且含 ABCD 选项）。例：

**西班牙语 q5**（`Chemistry paper 1A TZ3 HL Spanish_dcc2efd7.pdf` ↔ `Chemistry paper 1A TZ3 HL_47223afa.pdf`）

> FO: `5. Un volumen fijo de un gas ideal, inicialmente a 30 °C y con una presión de P Pa, se calentó a 60 °C. ¿Cuál es la presión resultante en Pa?`
> EN: `5. A fixed volume of an ideal gas, initially at 30 °C and with a pressure of P Pa, was heated to 60 °C. What is the resulting pressure in Pa?`

**法语 q1**

> FO: `1. Combien d'atomes d'oxygène sont présents dans 0,0200 mol de CuSO4• 5H2O ? A. 1,20 × 10^22 ...`
> EN: `1. How many oxygen atoms are present in 0.0200 mol CuSO4• 5H2O? A. 1.20 × 10^22 ...`

**德语 q3**

> FO: `3. Wie viele Ionen sind in 0,20 mol (NH4)2SO4 enthalten? A. 0,20 × 1 × ...`
> EN: `3. How many ions are present in 0.20 mol of (NH4)2SO4? A. 0.20 × 1 × 6 ...`

其余 gold：西语 q20（S/SO2/SO3 的 ∆HÀ 方程组，共享 x / y / mol⁻¹）、q30（K = 2,5 ↔ 2.5 平衡）、法语 q2（Mr = 58 求实验式）、德语 q31（OH⁻ 浓度）。

### ⑤ 答案侧贡献几乎为零

`PAIRS.csv` 3,444 行里，只有 **43** 行的答案落在外语文件上，其余 3,401 行都在英语卷。外语卷几乎不提供独有答案；它们主要增加了重复的题干文本（3,979 行，占题干侧 9,949 的 40%）。

## 3. 结论与处置

**这些是译本，删掉是去重，不是丢题。** 处置落在 [scripts/build_ui.py](scripts/build_ui.py) 的默认语言闸门：

- 按 `PDF_MANIFEST.csv` 的 `lang_of(filename)` 识别 es/fr/de，默认剔除；`--include-non-english` 可一键还原全部 9,949 行对照。
- 同步过滤 `QUESTION_TYPES_ALL`/`QUESTION_TOPICS_ALL`/`PAIRS`/`VOLUME_ANSWERS`/`VOLUMES`/`OCR_REQUIRED`/`TOPIC_RERANK`（用保留的 `P######` pair_id 集合）。
- 上游原始 CSV **一律不改**，只写审计清单 `data/EXCLUDED_NON_ENGLISH.csv`（314 行，字段 `filename,lang,source,url,question_rows,note`，带公式注入 guard），可回溯、可回滚。
- UI 规模从 9,949 → **5,970** 题干、3,444 → **3,401** 逐题答案、227 → **220** 卷级评分标准、38 → **28** 挂起纯图像 PDF；HTML 从 14.91 MB 降到 **8.58 MB**。
- `数据说明` 视图的分布统计按过滤后的实际行重算，不再复用 `CLASSIFY_STATS_ALL.json` 的旧总量。

## 4. 踩过的坑

1. **分组键必须带 TZ**：`(folder, paper, level)` 会把 TZ3 西语卷配到 TZ1 英语卷，gold 样例直接暴露错配。
2. **ABCD 选项字母不能当判据**：所有 MCQ 都有，信号恒为真。改用跨语言不变的数字 token 集合（`numset()` 先把 `2,5` 归一成 `2.5` 并剔除卷号 `22xx/88xx/9540/6207`）。
3. **西语对齐率偏低不是「新题」**：es 每文件仅 7.88 行（fr 19.4、de 19.5），因为 es 含 10 个 2025 纯图像卷（无文本层）、大量 markscheme 与切分不完整的 Paper 3。用 TZ-exact 孪生复核后 es 同题号率 0.9763。
4. **英语题里的 `van der Waals` 会骗过德语停用词**：`\bder \b` / `\bdie \b` 误报 9 行，停用词表必须收紧到 `¿|¡|Quel|Combien|Cuál|Welche|Wie lautet|Qu'est|...`。
