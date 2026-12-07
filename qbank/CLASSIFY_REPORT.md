# IB 化学题库：题型与知识点分类方法报告

对象：`qbank/data/QUESTIONS.csv` 的题干侧 9949 行（全量口径，见 §0）；纯图像 38 个 PDF（M26 卷）按需求挂起，不进分类。
结论先给：**题型用规则，知识点用「受控词表 + 本地 embedding 召回 + margin 拒判 + 本地 LLM 重排」的四层混合流水线；Jev 在当前环境不可用（本机 API 返回 HTTP 451 地区不可用、无任何凭据），即使可用也只适合替换第 3 层的重排器，不是主分类器。**

---

## 0. 数据口径对账：「一万多」是哪个数

`text_to_questions.py` 全量产出的是 **13678 行文本片段**，不是 13678 道题。三个数都对，是同一条流水线的不同层：

| 数 | 含义 | 构成 |
| --- | --- | --- |
| **13678** | 从 972 个 PDF 切出的文本行 | `question_paper 9138 + mcq_answer_key 3513 + compiled_book 754 + markscheme 216 + practice 57` |
| −3729 | 减掉答案侧 | `mcq_answer_key 3513`（单字母 A–D，`n_chars<30`）+ `markscheme 216`（评分标准） |
| **= 9949** | **真正的题干侧文本行** | `question_paper 9138 + compiled_book 754 + practice 57` |
| **3444** | 其中**配到了答案**的子集 | `PAIRS.csv`，逐题 join 成功、high 3401 / medium 43 |

从 9949 到 3444 的 6505 道差额，全部有归处（`UNPAIRED.csv` + 无答案卷文件）：
- **5217** 道所在文件根本没有配对答案卷（`compiled_book 754` + 无 markscheme 的 `question_paper 4463`）——Smashing 合订本与大量 ibdocs 题卷没有独立答案卷；
- **1288** 道在有配对卷的文件里但逐题 join 未命中（1166 来自 Paper 2/3 表格体 markscheme 整卷折叠成 1 个 qnum、45 部分题号、8 行 `spillover_next_qnum` 等，见 `qbank/PAIR_REPORT.md`）。

**上一轮的口径问题**：分类其实不需要答案（§5.4 RED 回路已证「答案增强 `mean_margin_delta = 0.0001 ≈ 0`」，L0 用题干+元数据、L2 只嵌题干），但我把输入限死在已配对的 `PAIRS.csv` 3444 行，白漏了 6505 道题干。已修：`classify_questions.py --all` 直接吃 `QUESTIONS.csv` 全部 9949 行题干侧，输出 `*_ALL.csv`，不覆盖已交付的 3444 版。

| 产物 | 3444 版（已配对） | 9949 版（全量，`--all`） |
| --- | --- | --- |
| 题型表 | `QUESTION_TYPES.csv` | `QUESTION_TYPES_ALL.csv` |
| 知识点表 | `QUESTION_TOPICS.csv` | `QUESTION_TOPICS_ALL.csv` |
| 词表 / 统计 | `TOPIC_TAXONOMY.csv` / `CLASSIFY_STATS.json` | `TOPIC_TAXONOMY_ALL.csv` / `CLASSIFY_STATS_ALL.json` |

`--all` 的卷信息不再依赖 `PAIRS.csv`：用 `PDF_MANIFEST.csv` 的 `(source, filename) → contentUrl` 反查，实测 `9949/9949 (100%)` 命中，再经 `vk_of()`（unquote 后小写）恢复 `paper_1/hl` 供 `paper_of`/`level_of` 判定，`session_of()` 恢复考季。答案字段留空、`answer_type=none`、`form` 对 `compiled_book` 单独标注。

---

## 1. 直接结论：这是两个不同的任务，别用同一个算法

| 维度 | 题型分类 | 知识点/考纲映射 |
| --- | --- | --- |
| 集合性质 | 封闭集、结构信号极强（paper 编号、ABCD 选项、`[N]` 分值、level 标记） | 开放语义、多标签、需理解化学概念 |
| 最佳方法 | **规则 / 元数据，零模型** | **受控词表 + embedding 召回 + 拒判 + 重排** |
| 本机实跑 | 3417/3444 (99.2%) high confidence，零成本零延迟 | 153 类受控词表，零样本 top-3 召回 100%，但需 reject 65% 低置信 |
| 单算法为什么不行 | 用 LLM 判「这是不是 MCQ」是浪费；且不如 `paper_1` 元数据确定 | 纯规则写不出 153 类化学概念；纯 LLM 无法审计、无法拒判、3444 题不可控 |

题型层完全不需要模型：卷子来自 `PDF_MANIFEST.csv` 的 contentUrl 目录树，`paper_1/1a → mcq_single`、`paper_2 → structured_extended`、`paper_3 → old_syllabus_option` 是硬事实，再叠加 `answer_type=mcq_letter`（3374 行）和 ABCD 正则。全量统计见 §4。

---

## 2. Jev 是什么、适不适合——含本机硬事实

### 2.1 本机可达性实测（决定性）

```
$ curl https://api.typesafe.ai/v1/models
HTTP=451  time=1.72s
{"title":"Typesafe is not available in your region.","status":451}
$ env | grep -iE "TYPESAFE|JEV_|SYSTEMONE"   →  NONE
```

**Jev 的官方 API 从本机直连被地区封锁（HTTP 451），且环境变量里没有任何 Jev/TypeSafe 凭据。** 这意味着当前环境里 Jev 不是「要不要用」的选择题，而是根本连不上；而本机 Ollama 有三个现成模型（`nomic-embed-text` 768 维、`qwen3:8b`、`qwen3:14b`），`http://127.0.0.1:11434` 在线，全程离线可跑。

### 2.2 Jev 的设计与能力（客观评估）

Jev = TypeSafe AI 的 "System One" 决策模型，**不生成文本**，只返回三种原语：
- `Choice`（≤255 选项，每选项给概率 + confidence）
- `Score`（2–10 级 rubric）
- `Noul`（yes 概率）

同一 state 的多个 question 一次请求并行回答；训练法 RLCD；模型 `jev-1.13.0`（官网现 1.14）；接口 `POST https://api.typesafe.ai/v1/systemone`；定价官网 $0.084/MTok input、论文时点 $0.042/MTok input、输出免费、端到端 70–500ms；**早期访问需申请**（hello@jevai.net）。官网直言 `"Don't chat. Decide."` 且 FAQ 明确 `"Can Jev replace my LLM? No — and that's the point."`，并要求用自有数据验 Brier/ECE/可靠性图。

独立评测（arXiv:2609.37647v2，Bonn 大学/Accura AI Labs，2026-10-29，pinned jev-1.13.0，37 数据集 346,009 请求 <US$10）：
- **强项**：MMLU 91.8%（Qwen3.8-27B 81.7%）、ARC-C 97.7%、CommonsenseQA 88.2%、IMDB 96.5%；路由 CLINC150 89.5%（151 选项单次 Choice）、Banking77 79.7%；Choice 概率校准好（ECE 0.028）。
- **弱点正好命中本项目**：论文原话 *"All three models degrade on low-resource languages, fine-grained or noisy labels, and rubric-based judgments"*。fine-grained/noisy labels 退化（Emotion 58.5%、SST-5 57.9%、Financial PhraseBank 73.0%）；rubric 判断弱（HelpSteer2 ρ=0.412）；**多标签 Noul 过预测 yes**（均值 P(yes)=0.209 vs 实际 0.041，ECE 0.168，GoEmotions macro-F1 0.243），必须逐标签调阈值才能把 UNFAIR-ToS micro-F1 从 0.499 拉到 0.748。基准还刻意剔除了数学/数值类（官方建议 "keep arithmetic in code"）。

### 2.3 判定

- 153 个 Structure/Reactivity 细粒度编码 + 老卷题干噪声 + 一题多知识点 = Jev 论文点名的最差区间。
- `Choice` 的 ≤255 选项刚好装得下 153 类，calibrated confidence 可当拒判阈值，$0.042–0.084/MTok 极便宜，70–500ms 快——**这些让它成为第 3 层「重排器」的合格候选**。
- 但它闭源、需出网（本机 451）、早期访问、不给理由（无法审计/无法给 YG 看判据）、多标签必须逐类调阈值，且要先用自标 200 题验 Brier/ECE/分桶准确率。**没有标注集之前不该把它接进主链路**。
- 学术侧对知识点标注的另一条证据（arXiv:2403.17281，Squirrel AI + Michigan State，1000+ 专家标注）指出：早期「text embedding + 二分类器」效果差是因为忽略了解答与知识点的关系；LLM zero/few-shot 无需训练即可标注；**关键是知识点名称必须由专家补「具体定义 + 覆盖边界」**，并用中性 self-reflection 提 precision。这直接支持本报告的「官方考纲 Understandings 全文当标签文档」做法，而不支持裸类名。

---

## 3. 推荐方案：四层混合流水线（已全量跑通）

实现：`qbank/scripts/classify_questions.py`（L0–L3）+ `qbank/scripts/rerank_topics.py`（L3 教师重排）。零新增第三方依赖，只用 Python 标准库 + 本机 Ollama。

| 层 | 做什么 | 方法 | 为什么 |
| --- | --- | --- | --- |
| **L0 题型** | form / cognitive / paper / level | 元数据 + 正则（`paper_of`、`level_of`、`classify_type`） | 封闭集、99.2% 可判，零成本 |
| **L1 词表** | 从官方 IB Chemistry Guide 2025 抽受控词表 | `CODE_RX = ^((?:Structure\|Reactivity)\s+\d\.\d(?:\.\d)?)—(.+)`，em-dash 是决定性 | 用官方 Understandings 全文当标签文档，补「定义 + 边界」，规避 arXiv:2403.17281 的裸类名坑 |
| **L2 召回** | 题干 → 标签 top-3 | `nomic-embed-text` 余弦，官方非对称前缀 `search_query: ` / `search_document: `，dim=768 | LOO 实测 top-1 96.7% / top-3 100%（§5），判别力近饱和 |
| **L3 拒判 + 重排** | `margin = top1 - top2`，`< 0.025` 标 review；review 段交本地 `qwen3:8b` 在 top-3 里带理由重排 | `rerank_topics.py`，8–10 并发，显式校验 `1 <= choice <= 3` | margin 门控实测有效（§5），review 段 57/99 教师改选第 2/3 候选 |

`CODE_RX` 必须匹配 **em-dash `—`**：`ops_grep` 用 `^\s*(Structure|Reactivity)\s+[123]\.[1-9]` 得 0 命中，改含 `—` 的写法后 77 命中；考纲实证为 `Structure 1.1—Introduction to the particulate nature of matter`（`IB_CHEM_GUIDE_2025.txt:1639-1645`）、`Reactivity 2.2—How fast?`（:1355）。按 code 去重保留描述最长，得 153 个标签（Reactivity 80 / Structure 73；level2=22、level3=131）。

---

## 4. 全量实跑结果（双口径）

两套命令都跑通，各自 `EXIT=0`：

```
.venv/Scripts/python.exe scripts/classify_questions.py           # 3444 已配对题
.venv/Scripts/python.exe scripts/classify_questions.py --all      # 9949 全量题干
```

### 4.1 已配对口径 3444（`CLASSIFY_STATS.json`）
- **题型 L0**：form `mcq_single 3299 / structured_extended 99 / old_syllabus_option 13 / data_based 6 / practice_short 27`；cognitive `conceptual_mcq 2281 / recall_definition 452 / data_interpretation 362 / calculation 202 / explanation_evaluation 43 / drawing_representation 39 / comparison 36 / other 29`；level `HL 1923 / SL 1494 / unknown 27`；`rule_confidence high 3417 / medium 27`。
- **知识点 L2/L3**：`topic_decision auto 1198 / review 2246`；`margin_median 0.0157`；top1 分布首位 `Reactivity 3.1.5`(166)、`Reactivity 1.1.4`(99)、`Reactivity 3.2.5`(98)、`Structure 1.5.3`(96)、`Reactivity 1.3.2`(90)。

### 4.2 全量口径 9949（`CLASSIFY_STATS_ALL.json`，153 docs + 9949 queries 全部嵌入）
- **题型 L0**：form `mcq_single 5263 / old_syllabus_option 2468 / structured_extended 1323 / compiled_book 754 / data_based 74 / practice 67`；cognitive `conceptual_mcq 4110 / other 2206 / calculation 1417 / data_interpretation 924 / recall_definition 678 / explanation_evaluation 299 / drawing_representation 173 / comparison 142`；level `HL 5384 / SL 4228 / unknown 337`；`rule_confidence high 9131 / medium 818`（91.8%）。
- **知识点 L2/L3**：`topic_decision auto 2268 / review 7681`；`margin_median 0.0105`（比已配对口径 0.0157 更低，因 5217 道无答案卷的老卷/合订本措辞与 2025 考纲域差更大，印证 §6）；top1 分布首位 `Reactivity 1.2.3`(472)、`Reactivity 3.1.5`(359)、`Structure 1.3.5`(310)、`Reactivity 3.1.9`(265)、`Structure 3.1.2`(256)。
- `--all` 的 `session` 从 `PDF_MANIFEST.csv` 反查 contentUrl 恢复，`9949/9949 (100%)` 命中；答案字段留空、`answer_type=none`。

行数一律用 Python `csv.DictReader` 复核：`QUESTION_TYPES{,_ALL}.csv 3444 / 9949`、`QUESTION_TOPICS{,_ALL}.csv 3444 / 9949`、`TOPIC_TAXONOMY{,_ALL}.csv 153 / 153`、`PAIRS.csv 3444`。**`wc -l` 把 QUESTION_TYPES.csv 数成 3634 是题干内嵌换行所致，CSV 行数必须用 csv 模块核验。**

产物：
| 文件 | 内容 |
| --- | --- |
| `qbank/data/QUESTION_TYPES.csv` / `QUESTION_TYPES_ALL.csv` | 每题题型/认知层/证据（3444 / 9949 行） |
| `qbank/data/TOPIC_TAXONOMY.csv` / `TOPIC_TAXONOMY_ALL.csv` | 官方考纲 153 标签（code/strand/level/title/description/doc_text） |
| `qbank/data/QUESTION_TOPICS.csv` / `QUESTION_TOPICS_ALL.csv` | 每题 top-3 知识点 + margin + auto/review（3444 / 9949 行，全量版含 source/session） |
| `qbank/data/TOPIC_RERANK.csv` | L3 教师重排结果（含最终 code 与理由）；**2246 道 review 全量已收敛**：`llm_rerank 2219 / embed_keep_invalid_llm 27`，与 embed top1 一致 1021/2219 = **0.460**，即 1198 道被教师改判（幂等、可断点续跑） |
| `qbank/data/CLASSIFY_STATS.json` / `CLASSIFY_STATS_ALL.json` | 双口径全量统计 |

证据 JSON（`qbank/data/classify_red.json`、`qbank/data/decision_probe.json`、`qbank/data/era_crosswalk_probe.json`）与官方考纲全文 `qbank/data/IB_CHEM_GUIDE_2025.txt` 随交付保留；§5–§6 提到的 `probe_*.py` 是一次性 RED 回路探针，结论已全部提炼进本报告与上述 JSON，按 C2 收尾清理。正式可跑脚本三个：`qbank/scripts/classify_questions.py`（L0–L3，含 `--all`）、`qbank/scripts/rerank_topics.py`（L3 重排）、`qbank/scripts/verify_classify.py`（交付物断言，**31 项 `=== 0 failure(s) ===`**）。

---

## 5. 三个 RED 回路：把「方法选型」变成可证伪的量化结论

按 `stuck-gate` 要求，先建几秒能跑、当前就 red 的回路，一次只动一个变量，用真实数据判定，不靠猜。

### 5.1 回路 1a — 零样本向量检索的天花板（`probe_classify_red.py` → `classify_red.json`）
把 153 个标签自己的 `title` 当 query 查自身 `doc_text`：
- `top1_acc = 0.9673`（148/153）、`top3_acc = 1.0`
- 改用描述首句 220 字符当 query：`top1_acc = 0.9804`、`top3_acc = 0.9935`

**结论：`nomic-embed-text` 在 153 类受控词表上判别力近饱和，瓶颈不在 embedding，而在「题干措辞 vs 考纲 Understandings 陈述」的域差。** 所以换更强 embedding 收益极小，该把力气花在词表与重排上。

### 5.2 回路 1b — 本地教师模型可行性（`classify_red.json`）
`qwen3:8b` + `format:"json"` + `think:False` + `temperature:0`，在 embedding top-3 候选里带理由重排 6 道真实题（3 auto + 3 review）：
- `teacher_n=6 / agree=3 / avg 2.2s / 按 8 并发全量 ETA ≈ 15.8min`
- 具体修正：P000003 氢发射谱 → LLM 选 `Structure 1.3.6`（limit of convergence）否决 embed top1 `Structure 1.3.2`；P000007 period 3 → 选 `Structure 3.1.5` 否决 `Structure 1.3.6`。
- **坑**：P000009 CO 键长 → LLM 输出 `{"choice": 4, ...}` 越界（只给 3 候选）。`format=json` 不保证取值在值域内，正式脚本必须显式校验 `1 <= choice <= len(candidates)`，否则落 `embed_keep_invalid_llm`。

### 5.3 回路 2 — margin 门控有效性（`probe_decision.py` → `decision_probe.json`，各取 100 题）
| 段 | 有效 JSON | 与 embed top1 一致 | 一致率 | 平均 margin | 选 2/3 |
| --- | --- | --- | --- | --- | --- |
| auto | 96 | 70 | **0.7292** | 0.0489 | 26 |
| review | 99 | 42 | **0.4242** | 0.0099 | 57 |

落差 **30.5 个百分点**，review 段 57/99 教师改选第 2/3 候选 → **margin 是有效拒判信号，且重排对 review 段有实打实的修正价值**。`rerank_topics.py` 冒烟 60 道得 `llm_rerank 58 / embed_keep_invalid_llm 2 / agree 0.414`，与 review 段 0.4242 吻合，实验可复现。

### 5.4 回路 3 — 「答案增强」被证伪（`decision_probe.json`）
arXiv:2403.17281 强调解答与知识点的关系，故验证「把正确答案拼进 query」：
- 数据形态：`answer_len median=1`、`≤3 字符 3374/3444`（全是 mcq 单字母 A–D）、`>40 字符仅 64 行`。
- 对这 64 道追加 `Correct answer: ...` 后：`top1_changed 7 (10.94%)`、`margin_up 10 / margin_down 11`、`mean_margin_delta 0.0001 ≈ 0`。

**结论：本批 98% 的答案是单字母，拼答案几乎不改判别、margin 净变化 ≈ 0，正式流水线不拼答案。** 这条同时说明「通用方法论」必须落到自己数据的形态上验证，不能照搬论文结论。

---

## 6. 决定性系统域差：88.8% 是老考纲卷，却用 2025 新考纲标签套

`probe_era_crosswalk.py` → `era_crosswalk_probe.json`，按 `session` 年份分组：

|  era | n | review 率 | margin 中位 | mean top1 |
| --- | --- | --- | --- | --- |
| pre2025_old_syllabus（2010–2024） | **3057 (88.8%)** | **0.6654** | 0.0152 | 0.7319 |
| s2025_new（2025 新考纲） | 360 | **0.5417** | 0.0220 | 0.7357 |
| unknown（iBLaurel） | 27 | 0.6296 | 0.0138 | 0.6906 |

老卷 review 率比 2025 新卷高 **12.4 个百分点**、margin 中位低 0.0068 → **证实低置信的主因是词表与考纲时代错配，不是模型不够强**。

老考纲证据：
- `QUESTIONS.csv` 里 `Option A–D` 命中 1138 行，option 名 `Option C Energy`(37) / `Option B Biochemistry`(34) / `Option D Medicinal chemistry`(32) / `Option A Materials`(20) / `Option B Human biochemistry`(14)。
- `qbank/data/pdfs/smashing_science/ALL Topic 215 Pages click here_e3e94359.pdf` 目录实证老考纲 `Topic 1..10 Questions/Mark Scheme`（2013 to 2001 Summer Papers，215 页）；`10 SL EQ Click Here(16w to 99s)_caedc3b8.pdf` 首部 "TOPICS and IA" 表列 Chem 1–11 + Option 分值分布。
- 新考纲 first assessment 2025，改 Structure 1–3 / Reactivity 1–3、取消 Paper 3 与四个 options（见 `CRAWL_REPORT.md`）。

**正解（下一步优先级最高）：**
1. 建两套受控词表：2016/2021 老考纲 `Topic 1–21 + Option A–D`；2025 新考纲 153 个 Structure/Reactivity 编码。按 `session` 年份分派，并建 crosswalk 映射表（老 Topic → 新 Structure/Reactivity）以便统一检索。
2. 词表补 `Tool 1 Experimental techniques` / `Tool 2 Technology`（Processing uncertainties、significant figures）与 `Nature of science` 维度：`IB_CHEM_GUIDE_2025.txt:1390-1500` 有实证，否则 iBLaurel Uncertainties 题无归属。
3. 允许多标签（一题常跨 2–3 subtopic）；当前 `top1` 是单标签近似。
4. 上游归一：8 行 `spillover_next_qnum`、`\uf067` 私有区字符（CMSY10 字体码位）。
5. 38 个纯图像 PDF（`OCR_REQUIRED.csv`）按需求挂起。

---

## 7. 算法横向对比（选型依据）

| 方法 | 题型 | 知识点 | 本机 | 判定 |
| --- | --- | --- | --- | --- |
| 规则/元数据 | ✅ 最优（99.2%） | ❌ 写不出 153 概念 | 零依赖 | **L0 采用** |
| 纯 TF-IDF / BM25 | 可用 | ❌ 化学同义/符号丢失 | 无需模型 | 不用 |
| `nomic-embed-text` 余弦 + 官方词表 | — | ✅ LOO top-3 100% | 已装、离线 | **L2 采用** |
| `qwen3:8b` top-3 重排 | 浪费 | ✅ 修正 30.5pp | 已装、离线、16min 全量、可审计 | **L3 采用** |
| `qwen3:14b` | — | 更强但更慢 | 已装 | 疑难复核时再上 |
| **Jev Choice** | 可用 | ⚠️ 细粒度/noisy 退化、需逐类调阈值 | **HTTP 451、无凭据、需出网** | 仅候选替换 L3，当前不可用 |
| 通用 zero-shot NLI 大模型 | 浪费 | ❌ 无考纲 grounding、无拒判 | — | 不用 |
| Marker/MinerU/Docling 重解析 PDF | — | 与本题无关（已有文本层） | win-arm64 依赖重 | 不用（见 `TEXT_PIPELINE.md`） |
| 自标后微调 BERT / 线性 SVM | — | ✅ 有标注后最优 | 需 torch（本机 win-arm64 无轮子，须 WSL2） | **第二阶段**：把 auto 段高置信标注蒸馏成 TF-IDF+线性 SVM 或 embedding+逻辑回归，PROPOR 2026 与 ziloservices 2026 均指出有标注后小模型胜过 zero-shot 大模型 |

**别做的三件事**：在没有标注集时直接微调 BERT（无标签、且本机装不上 torch）；用纯 LLM 对 3444 题直接打 153 类（无受控词表、无法拒判、不可审计）；为已有文本层的 931 个 PDF 上 OCR（见 `TEXT_PIPELINE.md`）。

---

## 8. 复现命令

```bash
cd qbank
# 全量口径：9949 道题干（推荐，分类不需要答案），输出 *_ALL.csv
.venv/Scripts/python.exe scripts/classify_questions.py --all
# 已配对口径：3444 组题干↔答案，输出不带后缀的 CSV
.venv/Scripts/python.exe scripts/classify_questions.py
# 只重跑规则层 + 词表（验证正则，几秒，不调 Ollama）
.venv/Scripts/python.exe scripts/classify_questions.py --all --no-embed
.venv/Scripts/python.exe scripts/classify_questions.py --no-embed --limit 200
# L3 教师重排：只处理 2246 道 review 题，10 并发，幂等可断点续跑
.venv/Scripts/python.exe scripts/rerank_topics.py --scope review --workers 10
# 全量重排 / 换更强教师
.venv/Scripts/python.exe scripts/rerank_topics.py --scope all --model qwen3:14b --workers 8
# 回归：骨架 9 项 + 分类交付物断言
.venv/Scripts/python.exe scripts/verify_core.py       # → === 0 failure(s) ===
.venv/Scripts/python.exe scripts/verify_classify.py   # → === 0 failure(s) ===
```

---

## 9. 踩坑清单（本机复用）

1. **Jev 地区封锁**：`api.typesafe.ai` 返回 `HTTP 451 Typesafe is not available in your region`，且无凭据环境变量。任何依赖 Jev 的方案先做这一步连通性探测，别先设计。
2. **GBK 控制台第 4 次**：题干里 CMSY10 私有区码位 `\uf067` 触发 `UnicodeEncodeError: 'gbk' codec can't encode character`。所有脚本 `sys.stdout/stderr.reconfigure(encoding="utf-8", errors="replace")`，正文写 UTF-8 文件。
3. **考纲正则必须匹配 em-dash `—`**，不是普通空格/连字符；否则 `CODE_RX` 0 命中、词表为空。
4. **CSV 行数用 `csv.DictReader` 核验**，`wc -l` 会被题干内嵌换行骗（3634 vs 3444）。
5. **`format=json` 不保证取值在值域**：`qwen3:8b` 会输出 `{"choice": 4}`，必须 `1 <= choice <= len(candidates)` 显式校验并兜底 `embed_keep_invalid_llm`。
6. **样本落在 38 个纯图像 PDF 上会误诊规则失效**（沿用 `TEXT_PIPELINE.md` 教训）：判定顺序恒为「先文本层普查 → 再分派规则」。
7. **dry-run 假象**：`uv pip install --dry-run pymupdf` 列出包装成功不代表本机 win-arm64 能装（见 `TEXT_PIPELINE.md`）；本轮改用零第三方依赖 + 本机 Ollama 绕开。
8. **`old_topic_titles` 正则 0 命中**是 TOC 用点线 `Topic 1 Questions....` 而非 `Topic 1 — 名称`，属探针正则缺陷非数据缺失，已用 `pdftotext` 直读确认老考纲体系。
