# 逐题切分 V2 —— 以「页面位图」为唯一真相源的题库重建方案

> **唯一目标**：把 `qbank/data/pdfs/` 下 969 份 IB 化学 PDF 里的每一道题逐个分出来，忠实还原成结构化题目（题干 / 选项 / 公式 / 化学结构 / 图表 / 答案），可回溯到页码与 bbox。无其他限制条件：本机 GPU、联网、装库、云 API、人工标注、多模型都允许。
>
> 本文是方案论证 + 已验证证据 + 可复现实现。旧 `QUESTIONS.csv`（13678 行）/ `PAIRS.csv` / `IB_CHEM_EXPLORER.html` 视为**质量不合格的旧路线产物**，不修补，推倒重来。

---

## 0. 结论先行

旧路线是 `pdftotext -layout` 把 PDF 压成一维字符流，再用 `^(\d+)[.)]` 正则切题。这条路**不可逆地**丢了三样东西：版面（分栏/跨页/表格体）、几何（题号只是普通数字行）、以及全部矢量图形（NMR 谱、分子结构式、坐标图）。丢了就再也补不回来，调正则只是把噪声换个形状。

新路线换真相源：

```
PDF 页面位图  ──(唯一真相源)──>  字体几何高召回候选
                                    │
                          连续题号 1..N 的 Viterbi 全局解码   ← 核心洞见
                                    │
                          按 (page, y0)-(page, y1) 裁图
                                    │
                          视觉语言模型按阅读顺序忠实转录成结构化 JSON
                                    │
                          校验 + 去重 + 带 bbox/页码入库
```

**决定性的可规模性证据**：对全库 784 个题目相关文件跑**单族锚点**的边界解码，473 份真题卷里 **470 份得到完美 `1..N` 连续链（99.37%）**，平均候选噪声率仅 0.043；这是下界——生产内核有三套锚点族（`12.` / `Q3.` / `Q# 194`）自动择优，且多版式 14/14 代表卷全中。边界问题在方案层面已经解决，剩下的 VLM 转录是成熟能力。

---

## 1. 为什么旧路线必须推倒（不可逆的四组证据）

### 1.1 44% 的行根本不是题目

对 `QUESTIONS.csv` 13678 行做形态分类：

| 类别 | 行数 | 占比 |
|---|---:|---:|
| `plausible_stem` | 7664 | 56.0% |
| `lt30_frag`（<30 字符碎片，多为单字母答案键） | 3513 | 25.7% |
| `replacement_char_soup`（U+FFFD / CMSY10 私有区符号汤） | 1581 | 11.6% |
| `short_lt80`（短噪声） | 901 | 6.6% |
| `running_headfoot` / `toc_dotted` | 19 | 0.1% |

即便在 56% 看似"合理"的行里，随机 20 个样本仍暴露四类致命伤：

1. **题干粘连下一题**：`Chemistry paper 1 HL_510610ff.pdf` q=35 把 35、36 两题塞进同一行 479 字符。
2. **结构题/谱图题散成乱码**：`H3C CH3 C A. C Cl Br H CH3...`（E/Z 异构体四个双键结构式）、`Which molecule produces this 1H-NMR spectrum? 10 9 8 7 6 5 4 3 2 1 0 ppm A. ...`（谱图坐标混进题干）。
3. **页眉页脚/目录点线/多语言版权声明**混入。
4. **CMSY10 符号字体**输出替换符，1581 行超过 30% 是不可读码位。

### 1.2 页面里真实存在的东西，字符流里没有

用 `pypdfium2` 把三个最坏页面 `scale=2.0` 渲染成 1191×1684 位图，`pdfplumber` 数矢量对象：

| 页面 | 矢量对象 | pdftotext 看到的 | 真实页面（已亲眼确认） |
|---|---|---|---|
| `Chemistry_paper_1_TZ1_HL_d55b1957.pdf` p19 | `n_curves=1, n_edges=30` | `10 9 8 7 6...` 坐标串 | 一根 2 ppm 单峰的 ¹H-NMR 谱 + A–D 四个分子式 |
| `Chemistry_paper_1_TZ1_HL_31a06067.pdf` p15 | `n_curves=16, n_edges=96, n_rects=8` | `H3C CH3 C A. C Cl Br H CH3...` | 4 个 C=C 双键结构式（Br/Cl/I/F/H/CH₃ 取代基矢量线） |
| `Chemistry_paper_1_HL_510610ff.pdf` p21 | `n_curves=25, n_edges=243` | 碎片 | 完整化学图示 |

三页题号行本身极规整：`Arial-BoldMT`、`size=11.0`、`x0=42.5`、`top=72.0`、bold。**题号是稳定的几何+字体信号；题干内容却大量是矢量图形，只有位图 + VLM 才能忠实恢复。**

### 1.3 即使边界画对了，文本层也救不回来

按 `(page, y0, y1)` 只取区间内原生字符（region-text proof），q39 NMR 题得到的仍是：

```
39. Which molecule produces this H-NMR spectrum?
109876543210 / ppm
A. CHCOOCH 33 / B. CHCOCH 33 / C. CHCHO 3 / D. CHCHCH 323
© 19 © 2223 © 6107
```

q38 甚至题号跑到题干之后；q40 尾部粘着 `Adenine (CHN) 555`。**下标丢失、对象乱序、页脚版权码掺杂**——这是 PDF 内部绘制顺序决定的，不是 `pdftotext` 参数能修的。这一条直接钉死了分工：**几何负责边界，VLM 看位图负责内容，原生文本层只配当弱交叉校验轨**。

### 1.4 根因

`pdftotext` 把二维排版压成一维序列 + 版式正则切题，等于先毁掉证据再破案。任何"更聪明的正则 / 更好的去噪 / 更全的停用词"都在这个不可逆损失之上打补丁。旧路线这四轮工作（`text_to_questions.py`、`QUESTIONS.csv`、配对、UI）的上限就在这里。

---

## 2. 无限制条件下的资源盘点（实测，非假设）

### 2.1 本机算力

| 项 | 实测 |
|---|---|
| GPU 0 | `NVIDIA RTX Spark N1X`，6144-core Blackwell，**14848 MiB**，driver 621.14 |
| GPU 1 | `NVIDIA NPU` |
| CUDA | `/c/Windows/System32/nvcuda.dll` 存在（17,082,600 B） |
| 磁盘 | C: 952G 总 / 543G 可用 |
| Python | `qbank/.venv` 3.12.10 win32 ARM64 |
| 已装 | `pypdfium2`、`pdfplumber`、`PIL`、`requests` |
| 未装 | `fitz/cv2/numpy/torch/onnxruntime/transformers/ultralytics/docling/marker`（无 pip，用 `uv`；PyMuPDF 2.1 在 win-arm64 无轮子，退 sdist 编译找 VS 失败） |
| Ollama | 0.40.13 在线，`nomic-embed-text 0.27GB` / `qwen3:14b 9.3GB` / `qwen3:8b 5.2GB`，**均无 vision** |
| 云 key | `env` 里 `OPENAI/ANTHROPIC/GEMINI/MISTRAL/.../API_KEY` 全空 |

**关键**：`pypdfium2` 能渲染页面位图，`pdfplumber` 能给出每个字符的 `(x0, top, size, fontname)` 和每页 `curves/edges/rects/images`。这两件已装的东西就够跑 Layer 0–2 全库，无需任何新依赖、无需 GPU、无需联网。

### 2.2 语料

`PDF_MANIFEST.csv` 972 份资源，其中 **969 个 PDF**（`ibdocs 899` / `smashing 54` / `iblaurel 17` / `crush 2` + 3 个 zip）。survey 覆盖的 738 份有文本层文件合计 **14,933 页**、解出 **13,794** 个连续题号、候选总数 **18,355**。另有 38 份纯图像 PDF（`OCR_REQUIRED.csv`，全是 2025 新考纲 M26 卷）不在这 738 里，见 §9。

### 2.3 网络与模型可得性

| 端点 | 实测 |
|---|---|
| `ollama.com` | HTTP 200, 3.0s |
| `huggingface.co` | HTTP 200, 0.57s |
| `pypi.org` | HTTP 200 但 12s 仅收 483904/508292 B（慢） |
| `registry.ollama.ai` | HTTP 000, 12s 超时 |

`ollama.com/library/qwen2.5vl/tags`：5.8M 下载、17 尺寸、125K ctx、Text+Image。`qwen2.5vl:7b` = 6.0GB（q4，本机 14.5GB 显存可直接跑），`7b-q8_0` 9.4GB、`3b` 3.2GB、`3b-fp16` 7.5GB、`32b` 21GB（需 CPU offload）、`72b` 49GB。直连 `ollama pull` 实测 CDN 只有 **469–620 KB/s，6GB 需 3h+**；已改用 §8 的代理 + 12 并发 Range 下载器（实测 **6.3MB/s / 918s** 下完 5.96GB 并 sha256 校验装配）。

### 2.4 五篇一手 SOTA（选型依据，均为 web_fetch 全文核对）

| 论文 | 要点 | 本方案用在哪 |
|---|---|---|
| [DocLayout-YOLO, arXiv:2410.12628](https://arxiv.org/abs/2410.12628) | DocSynth-300K 合成 + Global-to-Local 感受野，纯视觉版面检测求速度；DocStructBench | §9 纯图像卷的兜底出题区检测 |
| [SmolDocling, arXiv:2503.11576](https://arxiv.org/abs/2503.11576) | IBM 256M VLM，整页 → DocTags（元素+内容+空间位置），性能比肩 27× 大模型，原生覆盖 table/equation/chart/code | L3 的轻量备选，CPU/小显存可跑 |
| [Qwen2.5-VL, arXiv:2502.13923](https://arxiv.org/abs/2502.13923) | bbox/point 精确定位、表单/表格结构化、图表版面细分析、原生动态分辨率 + Window Attention | L3 主选（本机 7b），§9 纯图像卷的 grounding |
| [GOT / OCR-2.0, arXiv:2409.01704](https://arxiv.org/abs/2409.01704) | 580M 端到端，把公式/表格/图谱/几何图统称"字符"，输出 markdown/tikz/**smiles**，支持 region 级交互 OCR | 化学结构式 → SMILES 的专用备选 |
| [olmOCR, arXiv:2502.18443](https://arxiv.org/abs/2502.18443) | Ai2 7B 微调 VLM，26 万页训练，自然阅读顺序线性化并保留 sections/tables/lists/equations；**$176/百万页 vs GPT-4o >$6240**；olmOCR-Bench 1400 PDF | L3 批量转录的性价比基准，vLLM/SGLang 全开源 |

另参考 [docling.org/compare](https://docling.org/compare/)（Docling 2.148.0，4 vCPU 无 GPU）：born-digital 逐页 MarkItDown 0.35s、PyMuPDF4LLM 0.69s、Docling(OCR off) 1.83s、Marker 90.66s；扫描件恢复率 Unstructured 99.7% / Marker 97.2% / Docling 94.2% / **MarkItDown 0%**。结论：对本项目 96% 已有文本层的语料，重 OCR 是纯浪费。

---

## 3. 方案本体：四层 + 一个序列先验

### 3.1 核心洞见：用「题号是连续整数 1..N」当全局约束

单看一行 `12.`、`28.`、`Q3.`、`Q# 194`，到处是假阳性：页码、`[12]` 分值、版权码 `© 2223 © 6107`、参考文献编号 `40. SDBS...`、目录点线。旧路线试图用规则逐个排除，必然漏。

但**一份考卷的题号必然是严格递增的连续整数 1,2,...,N，且在 `(page, top)` 上单调**。这是一个极强的序列先验：把"找题"变成"在所有高召回候选里，解码一条代价最优的 1..N 单调路径"，噪声自动被排在路径外。

- 候选**高召回**：行首 1–2 位数字 + 点（或 `Q3.` / `Q# 194`），`1≤n≤60`，`x0<90`，`8≤size≤14`；打分 `bold +2.0`、`x0<55 +1.5`、裸题号 +1.0、`size≥10.5 +0.5`。宁可多收，交给解码器删。
- **Viterbi**：`best[(n,j)] = min_i ( best[(n-1,i)] + |gap-120|/1000 - score_j )`，`gap = (页差×1000 + top差)`，要求 `(page,top)` 严格递增；终止态取 `N` 最大、代价最小者回溯。
- **锚点族分区**：`FAMILIES = {"ib_num": ^(\d{1,2})[.)], "ib_q": ^Q(\d{1,3})[.)], "ib_qhash": ^Q\s*#\s*(\d{1,3})\b}`，三族各跑一遍，取链最长 / 归一化代价最低者。自动适配 IB 真题、iBLaurel 练习、Smashing 合订本。

### 3.2 四层

**Layer 0 — 几何化**（`pypdfium2` + `pdfplumber`，纯 CPU）
每页渲染 `scale=2.0` 位图；抽全部字符的 `(x0, top, size, fontname)`，按 `round(top)` 聚成行；记录 `curves/edges/rects/images` 的对象中心，用于判定此题是否含图。

**Layer 1 — 边界解码**（`segment_v2.py: char_lines / candidates / decode / best_family`）
高召回候选 → 三族 Viterbi → 得到每题 `(page_start, y_start, page_end, y_end)`。输出 `perfect_1_to_N` 标志，作为自动质检闸门。

**Layer 2 — 裁图 + 弱校验轨**（`segment_v2.py: in_region_text / gfx_in_region` + 跨页拼接）
按 `(page,y0)-(page,y1)` 从位图裁出**这一题的连续图像**；跨页大题把 `[page_start..page_end]` 每页切片纵向 `paste` 成一张图（Paper 2 extended response 需要）。同时把区间内原生字符存成 `NATIVE_TEXT.jsonl` —— 只作交叉校验，绝不作为答案。`needs_vlm = 有矢量对象 or 有 U+FFFD or 文本<40`。

**Layer 3 — 忠实转录 + 校验闸门**（`transcribe_vlm.py`）
把裁图喂视觉模型，要求 STRICT JSON：`qnum, stem, options[], formulas[LaTeX], structures(恒空), structure_captions[], chart, marks, has_visual, confidence, notes`。提示词明确"图是唯一真相源、不许猜、不许合并下一题、保留下标、¹H-NMR 要报 ppm 方向与每个峰"。**`temperature:0` 不足以防幻觉**，因此四层校验：
- **guided decoding**：Ollama `/api/chat` 的 `format` 传完整 `RESPONSE_SCHEMA`（JSON Schema dict），本机 0.40.13 实测为真约束解码——对抗测试里 prompt 要求 `n="seven"` 字符串、schema 要求 integer，模型仍输出 `{"n":7}`；`structures.maxItems:0` 让 SMILES 根本无法生成。无需上 vLLM。
- **pydantic `Transcript`**（`extra=forbid`）：每条记录独立校验类型与多余键。
- **`latex_lint`**：查 formulas 的 `{}`/`[]`/`$` 配平（schema 只保类型、保不了 LaTeX 完整性）。
- **RDKit canonicalize 当前是 NO-OP**：`structures` 已硬禁，无 SMILES 可验；位图是唯一结构真相，每行标 `structure_mode=unsupported_structure` / `structure_truth=crop_bitmap`。接 OCSR（MolScribe/DECIMER，需 WSL2 aarch64 + torch）后才启用 RDKit 校验 valence/原子数。
- **失败重试 1–2 次后写 `REVIEW_QUEUE.jsonl`**（人工/低置信队列），绝不静默入库；`native_hint` 仅作弱提示。

**Layer 4 — 校验与入库**
- 硬闸门：`perfect_1_to_N`（不完美进人工队列）、`gfx_in_region` 计数对账、`pydantic + latex_lint + guided schema` 三检、`REVIEW_QUEUE` 隔离、`(file,qnum)` 唯一。
- 每题带 `源PDF / page_start / y_start / page_end / y_end / 裁图路径`，100% 可回溯。
- 答案配对沿用上一轮 `pair_questions.py` 的 `canon(url)` 卷键（226 套精确配对已验证），把 `question_paper` 与 `markscheme/mcq_answer_key` 在卷内按 qnum join。

### 3.3 为什么序列先验优于通用版面检测

DocLayout-YOLO / MinerU / Docling 解决的是"任意文档里有哪些区块"，泛但贵（要 GPU、要模型、要训练域）。考卷是**强结构文档**：题号连续、单调递增、跨版式稳定。用这个先验，纯 CPU 21 分钟跑完全库 784 卷（实测 1258.8s），99.37% 完美链，且失败可精确定位到具体卷。通用版面模型留作 §9 纯图像卷的兜底，不当主路径。

---

## 4. 工具选型矩阵（含本机可跑性）

| 层 | 首选 | 备选 | 不取 | 理由 |
|---|---|---|---|---|
| L0 渲染/几何 | `pypdfium2` + `pdfplumber`（已装） | PyMuPDF | — | PyMuPDF 2.1 在 win-arm64 无轮子；现有两件够用且零新依赖 |
| L1 边界 | 三族锚点 + Viterbi（自研 334 行） | DocLayout-YOLO 出题区 | 单纯正则 | 序列先验在考卷上更硬更省；实测 99.37% |
| L2 裁图 | `pypdfium2` 渲染 + PIL 纵向拼接 | — | — | 跨页题必须拼，否则题干被切断 |
| L3 转录（本机） | `qwen2.5vl:7b`（6.0GB q4，14.5GB 显存直接跑） | `qwen2.5vl:3b`(3.2GB) / `SmolDocling 256M` / `GOT 580M`（结构式→SMILES） | `qwen3:8b/14b`（无 vision） | 本机 Blackwell 足够；3b 可作快速基线 |
| L3 转录（批量/云） | `olmOCR 7B`（vLLM，$176/百万页） | Qwen2.5-VL 72B / GPT-4o | Mistral OCR / Marker | olmOCR 专精阅读顺序线性化且便宜 35×；Marker 在 CPU 上 90.66s/页 |
| 纯图像 38 卷 | Qwen2.5-VL 的 bbox grounding / DocLayout-YOLO | 人工框 38 卷边界 | 重跑 pdftotext | 无文本层，见 §9 |

**Jev / 分类模型不进这条链路**：本题是"从位图重建内容"，不是"给已有文本打标签"。上一轮的四层分类（规则题型 + 受控词表 + 余弦 + LLM 重排）在**新题库建成之后**仍可原样接在 Layer 4 后面，不冲突。

---

## 5. 已验证证据（不是 PPT）

### 5.1 全库边界普查（`survey_boundaries.py` → `data/BOUNDARY_SURVEY.json`，784 卷 / 1258.8s / 纯 CPU）

| doc_type | 文件 | 完美链 | 平均噪声率 | 说明 |
|---|---:|---:|---:|---|
| `question_paper` | 471 | **470** | 0.043 | 唯一非完美：`Chemistry paper 3 TZ2 HL_b7a53639.pdf` cands=0 |
| `mcq_answer_key` | 244 | 244 | 0.297 | 列式答案表也能被序列先验兜住 |
| `markscheme` | 7 | 7 | 0.649 | 表格体噪声最高，仍全部完美 |
| `compiled_book` | 14 | 6 | 0.336 | Smashing 合订本，题号不连续，见 §9 |
| `practice` | 2 | 0 | 0.0 | 用 `Q1.` 锚点，survey 单族跑不到；生产内核 `ib_q` 族已解决 |
| **合计** | **738** | **727** | — | `question_paper+practice` 473 里 470 完美 = **99.37%** |

**这是下界**：survey 只用 `ib_num` 一族；生产内核三族择优。14,933 页解出 13,794 题，从 18,355 个候选中删掉约 25% 噪声。

- 46 个 `not_found` 全是德语卷（`Chemistry paper 1 [German] HL_XXXX.pdf`），是 `QUESTIONS.csv` 里的**旧文件名 hash 与磁盘不符**（survey 按旧名 `rglob`）。生产内核 `segment_v2.py` 遍历的是 `PDF_MANIFEST.csv` 的真实文件名，不受影响；且 244 份德语/多语答案键卷全部命中，佐证不是内容问题。

### 5.2 多版式泛化（15 代表卷，14 命中全部 `perfect_1_to_N=True`）

覆盖：独立 bold 题头 / inline-tab `28.\tWhich...` / Paper 2 `(a)(b)` / Paper 3 option / 2025 新考纲 P1A(40 题)·P1B(4 题) / 法语 / 西语 / markscheme 表格体。逐例：

| 卷 | 候选 | 链 | 旧路线行数 |
|---|---:|---:|---:|
| `Chemistry paper 1 TZ1 HL_d55b1957.pdf` | 41 | 1..40 | 41（多 1 噪声） |
| `Chemistry paper 1 TZ2 HL_f3eed2bc.pdf`（inline） | 40 | 1..40 | 37（少 3 题） |
| `Chemistry paper 1 TZ2 SL_ffe60b7c.pdf` | 30 | 1..30 | — |
| `Chemistry paper 2 TZ1 SL_e70a9a47.pdf` | 10 | 1..7 | — |
| `Chemistry paper 3 TZ2 HL_562dec0c.pdf` | 27 | 1..27 | — |
| `Chemistry paper 1A TZ3 HL_9fe967f5.pdf`（2025） | 42 | 1..40 | — |
| `Chemistry paper 1B TZ3 SL_06ea4c30.pdf` | 4 | 1..4 | — |
| `Chemistry paper 1 HL French_80216846.pdf` | 40 | 1..40 | — |
| `Chemistry paper 1 SL Spanish_a8ad0d97.pdf` | 30 | 1..30 | 11（少 19 题） |
| `Chemistry paper 2 SL markscheme Spanish_1fb0f975.pdf` | 46 | 1..17 | — |

平均噪声率 0.094，Viterbi 全部剔除。西语卷旧路线只切出 11 题，新方案 30 题全中。

### 5.3 q39 裁图：旧路线永远做不到的东西

`segment_v2.py --crops` 在 `Chemistry paper 1 TZ1 HL_d55b1957.pdf` 上解出 40 题，其中 q38/q39/q40 的坐标链是 `p19 top=72 → p19 top=229 → p20 top=72`（跨页跳变正确）。裁出的 q39 图（1191×1235）：

![V2 裁图：q39 完整保留 ¹H-NMR 谱图与四个分子式](<data/v2/crops/Chemistry_paper_1_TZ1_HL_d55b1957.pdf/q039.png>)

² 单峰在 2 ppm、10→0 刻度方向、`A. CH₃COOCH₃ / B. CH₃COCH₃ / C. CH₃CHO / D. CH₃CH₂CH₃` 四个分子式的下标全部完整，无页眉页脚、无下一题粘连。对照 §1.3 同题的原生文本 `CHCOOCH 33` —— 差别就是"位图是真相源"。

### 5.4 生产内核 PoC（`segment_v2.py --crops`）

```
[1/2] Chemistry paper 1 TZ1 HL_d55b1957.pdf   fam=ib_num chain=40 perfect=True needsVLM=22 gfxQ=22 1.3s
[2/2] IB-Chemistry-Uncertainties-Questions...  fam=ib_q   chain=30 perfect=True needsVLM=5  gfxQ=4  0.5s
total_questions=70  perfect_files=2  needs_vlm=27  with_graphics=26  by_family={ib_num:1, ib_q:1}
```

两族锚点、跨页拼接、`needs_vlm` 判定、裁图落盘全部跑通。`qwen2.5vl:7b` 已装（代理+并发 Range），`transcribe_vlm.py --image .../q039.png` 端到端实跑：`GATED_EXIT=0 / elapsed 15.0s / eval_count=309 / _validation=pass`，输出带真实下标 `CH₃COOCH₃`、`structures=[]`、`structure_mode=unsupported_structure`、`structure_truth=crop_bitmap`。接口与校验闸门均已固化。

---

## 6. 验收指标（怎么算"做成了"）

| 指标 | 目标 | 测法 |
|---|---|---|
| 边界 precision / recall | ≥ 0.98 | 人工 gold 200 题（按 `question_paper / markscheme / compiled_book / 2025 新考纲 / 多语` 分层抽），对比 Viterbi 的 `(page,y0,y1)` |
| 图文完整率 | 100% | 对 `n_gfx_objects>0` 的题，裁图内对象数必须等于 `gfx_in_region` 计数；图谱/结构式人工抽检 50 题 |
| 转录 fidelity | 题干字符级 ≥ 0.97、选项 A–D 完整率 100%、结构题 `structures/formulas` 字段覆盖率 100% | VLM JSON 与 gold 200 题逐字段比对 |
| 可回溯 | 100% | 每题必须有 `源PDF + page_start/y_start/page_end/y_end + 裁图路径` |
| 去重 | `(file, qnum)` 唯一 | SQL `GROUP BY` 计数为 0 冲突 |
| 答案配对 | ≥ 3400 组 | 沿用 `pair_questions.py` 的 `canon(url)` 卷键，卷内按 qnum join |
| 自动闸门 | 不完美链 100% 进人工队列 | `perfect_1_to_N=False` 或 `confidence<0.7` 或 `gfx` 对账失败 |

**回归测试写在修复之前**：先把这 200 题 gold 固定成 `data/v2/GOLD.csv` 与 `verify_segment_v2.py` 断言，再动内核；任何改动跑一次 `python scripts/verify_segment_v2.py` 出红/绿。

---

## 7. 成本与工期（全库 969 PDF / ~14,933 页 / ~13,794 题）

| 层 | 实测/估算 | 成本 |
|---|---|---|
| L0+L1 边界层 | 784 卷 **1258.8s ≈ 21 分钟**（pdfplumber 纯 CPU，实测） | ¥0 |
| L2 裁图层 | PoC 1.3s/21 页含 40 裁图 → 全库约 **30–50 分钟** | ¥0（磁盘约 1–2 GB） |
| L3 转录（本机 GPU） | 全库实测 `needs_vlm=9876`（另有 6604 张也需 VLM，共 16480）；干净 A/B：单请求 ≈12 tok/s、`workers=4` 稳态 **0.072 img/s**（w=1 0.057 / w=8 零增益）→ 全量约 **60h+**，靠 `.jsonl` 断点续跑跨轮收敛 | ¥0（电费） |
| L3 转录（olmOCR 云/vLLM） | 14,933 页 × $176/百万页 ≈ **$2.6**；vLLM 批量可压到分钟级 | $2.6 |
| L3 转录（GPT-4o 对照） | 14,933 页 × >$6240/百万页 ≈ **$93** | $93 |
| 人工 gold 200 题 | 约 **2–3h** | 一次性 |
| 模型下载 | `qwen2.5vl:7b` 6.0GB 直连 470–620KB/s≈3h；实测走 `127.0.0.1:7890` 代理 + 12 并发 byte-range **6.3MB/s / 918s ≈ 15 分钟** | ¥0 |

**总计**：边界+裁图约 **1 小时**、模型下载经代理 **15 分钟**（918s）；L3 全量转录是 **60h 级断点续跑作业**（单 GPU 串行，加并发不能加速），零云费用。云路径（olmOCR/vLLM 批量）可把 L3 压到分钟级、$2.6。旧路线四轮工作（切分/配对/分类/UI）花的时间主要耗在补一个补不好的洞，这个对比本身就是结论。

---

## 8. 复现（命令序列，cwd = `qbank`）

```bash
# ① 全库边界可行性普查（纯 CPU，21 分钟，产出 data/BOUNDARY_SURVEY.json）
.venv/Scripts/python.exe scripts/survey_boundaries.py > data/logs_survey_full.txt 2>&1

# ② 两族锚点 + 裁图 PoC（产出 data/v2/BOUNDARIES.csv 与 crops/）
.venv/Scripts/python.exe scripts/segment_v2.py --crops

# ③ 单卷 / 分层抽样 / 全库
.venv/Scripts/python.exe scripts/segment_v2.py --file "Chemistry paper 1 TZ1 HL_d55b1957.pdf" --crops
.venv/Scripts/python.exe scripts/segment_v2.py --sample 12 --crops
.venv/Scripts/python.exe scripts/segment_v2.py --all --crops      # 全库正式产物

# ④ 视觉模型上线（已实测：直连 3h → 代理 6.3MB/s / 918s）
ollama pull qwen2.5vl:7b                 # 直连，3h（不推荐）
# 推荐：fetch_vlm_blob.py 走 127.0.0.1:7890 代理 + 12 并发 byte-range，
#   sha256 校验后直接装配进 $OLLAMA_MODELS/blobs + 写 manifest，无需重启 server
<Python 解释器> scripts/fetch_vlm_blob.py --model qwen2.5vl:7b \
    --proxy http://127.0.0.1:7890 --workers 12

# ⑤ L3 转录：单图 / 全部裁图（guide decoding + pydantic + latex_lint 闸门）
.venv/Scripts/python.exe scripts/transcribe_vlm.py --image "data/v2/crops/Chemistry_paper_1_TZ1_HL_d55b1957.pdf/q039.png"
.venv/Scripts/python.exe scripts/transcribe_vlm.py --v2-dir data/v2full --all-needs-vlm --workers 4   # 先跑 9876 确定性 needs_vlm
.venv/Scripts/python.exe scripts/transcribe_vlm.py --v2-dir data/v2full --all-crops     --workers 4   # 后续轮补齐剩余 6604（跳过已完成）
# 两命令共用同一 VLM_TRANSCRIPTS.jsonl 断点续跑队列，分批而非放弃。
# 干净 A/B 实测：单请求 ≈12 tok/s，w=1 0.057 / w=4 0.072 / w=8 零增益（单 GPU + 单 llama.cpp runner 排队）；
# 全量 16480 张约 60h+，靠 .jsonl 断点续跑 + goal 自动续跑跨轮收敛，中断后重跑同一命令即可。
# 校验失败重试后进 REVIEW_QUEUE.jsonl，不进题库。

# ⑥ 回归（正式建成后；verify_qbank_v2.py 内 V2 默认就是 data/v2full，无需额外参数）
.venv/Scripts/python.exe scripts/verify_segment_v2.py
.venv/Scripts/python.exe scripts/verify_qbank_v2.py
```

`temperature:0` 只降抖动、不防幻觉；`format:"json"` 也不保 schema。本机改用 `format:RESPONSE_SCHEMA`（Ollama 0.40.13 实测真约束解码）+ pydantic + latex_lint，失败记录隔离到 `REVIEW_QUEUE.jsonl`。

---

## 9. 诚实的边界与补丁

1. **38 份纯图像 PDF（`OCR_REQUIRED.csv`，全 2025 M26 卷）没有文本层** → pdfplumber 抽不到字符，`char_lines` 空，Viterbi 候选为 0，§5.1 的 99.37% 分母不含它们。补丁（无限制条件下完全可行）：用 Qwen2.5-VL 的 bbox grounding 或 DocLayout-YOLO 在整页位图上直接出题区 + 题号，或先跑 olmOCR 补出文本层再进 Viterbi，或直接人工框 38 卷边界。**这恰是位图路线的优势**——旧路线对这 38 卷直接产出 0 题，新路线换个候选生成器即可，其余层不动。
2. **Smashing 合订本 14 份只 6 份完美**（`compiled_book` mean_noise 0.336）：题号是 `Q# 194` 且**跨年份不连续**，不满足 1..N 先验。补丁：按册内年份/考季分组，每组独立跑 `ib_qhash` 族的局部连续序列；或按目录页的 `Topic IB Chem 1 Q# 1` 锚点分段。这是已知分区，不是失败。
3. **46 份德语卷 stale 文件名**（§5.1）：survey 用 `QUESTIONS.csv` 旧名 `rglob` 找不到；生产内核走 `PDF_MANIFEST.csv` 真实名，全量 `--all` 自然覆盖。
4. **`markscheme` 表格体噪声 0.649**：`« »` 可选答案、`✔` 得分点、`[N]` 分值、`1. (b) (i)` 子项全是候选噪声源。序列先验仍能兜住（7/7 完美），但逐题答案 join 需要按 qnum + 子项二次解析，沿用 `pair_questions.py` 的卷级兜底 `VOLUME_ANSWERS.csv`。
5. **L3 已端到端跑通，风险已量化并加闸门**：`qwen2.5vl:7b` 经代理+并发 Range 下载装配完成（918s），q039 单图真实 GPU 转录 `elapsed 15.0s / _validation=pass`。原始风险是「`temperature:0` 不防幻觉 + `format:json` 不保 schema」，已用 `format:RESPONSE_SCHEMA` 约束解码（对抗测试实证）、pydantic、latex_lint、失败重试进 `REVIEW_QUEUE.jsonl` 四层兜住。吞吐经干净 A/B 钉死（先 kill 长跑、GPU 空闲再测）：单请求三档图（normal/short-padded/tall-norm）均 ≈12 tok/s、总时长≈eval_count/12、与像素无关；受控 8 图并发 `workers=1 0.057 img/s`、`workers=4 0.072 img/s`（比 w=1 快 26%）、`workers=8` 零增益——**单 GPU + 单 llama.cpp runner 排队/反复 prefill，加并发不能真正并行 decode**，全量 16480 张约 60h+。曾观测长跑 0.04 img/s 的塌陷，根因是同一张 GPU 被并发探针争抢（短图被拖慢 46 倍），非图像问题。唯一可行路径是断点续跑 + goal 自动续跑跨轮收敛（而非扩 workers）。非标准 aspect 裁图（全库普查 5929/16480 = 36%：`h<160` 3700 / `h>2048` 2229 / `w*h>6M` 720）曾让 qwen2.5vl 的 vision encoder 对极矮条返 HTTP 500、对跨页高图返 HTTP 400；已在 `img_b64()` 加白底 padding 到 `MIN_H=160` + 强制缩放到 `h<=2048, w*h<=6M`，6 张真实 degraded 图复测全部合规，长跑重启后极点图 q002 从 500 转 OK。RDKit 校验待 Phase-2 接 OCSR 后启用。
6. **旧考纲/新考纲双词表**、题型分类、UI 展示都属 Layer 4 之后的事，上一轮产物可原样复用，不在本方案范围。
7. **参考文档被误切成题**：`Crush Chemistry` 贡献的 `Chemistry data book 2025.pdf` 与 `IB Chem Guide 2025.pdf` 是官方数据表/考纲，Viterbi 把带编号的表格行读成 33 道「题」（23+10）。已在 `build_qbank_v2.py` 按 `PDF_MANIFEST.csv` 的 `source=="crushchemistry"` 在装配层 `continue` 排除，`QBANK_V2_STATS.json` 记 `reference_excluded=33`，`verify_qbank_v2.py` 断言题库零 `crushchemistry` 行。全库边界 `16480` → 可用题库 `16447`。
8. **转录长跑是 60h 级断点续跑作业**：单 GPU 串行推理，`--all-needs-vlm`（9876 确定性需 VLM）与 `--all-crops`（补齐全 16480）共用同一 `VLM_TRANSCRIPTS.jsonl` 断点续跑队列，按 `_meta.image` 跳过已完成项，故**分批而非放弃**；`REVIEW_QUEUE.jsonl` 逐条即时落盘（中途崩溃不丢人工队列）。审计过 `NOT_needs_vlm` 的 6604 行 native_text 全是破碎化学式（`2HO(l)` / `2HC` / `CHOH`）、题号乱序与 markscheme 说明 → 化学题必须全部走 VLM，不能靠 native 兜底。收敛前 `QBANK_V2.csv` 以 `native_fallback` 为主、`vlm` 逐条增长；收敛后重跑 `build_qbank_v2.py` 即得全 VLM 题库。
9. **过 schema ≠ 是题目：低置信/碎片闸门（m02013 补丁）**：round 3 审计发现 `VLM_TRANSCRIPTS.jsonl` 累积出 67 条 `confidence=0.0` 或 Smashing 导航头/markscheme 碎片（如 `Q# 3/ IB Chem/2016/s/TZ1/Paper 2 Section A/Higher Level/...`）当题干，其中多条 `_validation=pass`——**guided decoding + pydantic + latex_lint 只保证格式合法，不保证语义是道题**，正如「temperature:0 只降抖动、不防幻觉」。补丁四管齐下：①`transcribe_vlm.py` 的 `validate_contract()` 加 `LOW_CONF=0.2` 拒判 + `looks_fragment()` 命中 `FRAG_MARKERS` 拒判，失败重试 2 次后标 `needs_review` 路由 `REVIEW_QUEUE.jsonl`（不进主转录）；②`build_qbank_v2.py` 的 `tx_by_img` 加 `low_quality_tx()` 防御纵深，拒收历史/新产生的低置信 VLM 行，`QBANK_V2_STATS.json` 记 `low_confidence_rejected`；③`verify_qbank_v2.py` 断言题库零低置信/碎片 VLM 行 + 源码含闸门；④resumable 重启把 `REVIEW_QUEUE` 里的图并入 `done`（已知坏图不重跑烧 GPU），且不再 truncate 人工队列（跨重启保留）。红回路 13/13 PASS（normal 通过 / conf=0 拒 / 高置信碎片拒 / build 侧三层 / verify 断言 / 主转录流净化 0 条 / 67 条迁入 REVIEW_QUEUE 全带 `needs_review`）。历史 67 条泄漏经一次性迁移脚本（C2 已清理）迁入队列，长跑以新代码重启后 `RESUME: 291 already transcribed/reviewed`，6 闸门复绿。

---

## 10. 交付物（本轮新增）

| 文件 | 作用 |
|---|---|
| `SEGMENT_V2_PLAN.md` | 本方案 |
| `scripts/segment_v2.py` | Layer 0–2 生产内核：三族锚点 + Viterbi + 跨页裁图 + 原生文本弱校验轨（334 行，零新依赖） |
| `scripts/survey_boundaries.py` | 全库边界可行性普查（784 卷 / 21 分钟） |
| `scripts/transcribe_vlm.py` | Layer 3 结构化转录接口（Ollama 视觉模型，STRICT JSON） |
| `data/BOUNDARY_SURVEY.json` | 全库普查数据（逐卷 candidates / chain / noise / perfect） |
| `data/v2/BOUNDARIES.csv` / `.jsonl` | 每题 `(page,y0,y1)` 边界（`data/v2/` 为 2 文件 70 题 PoC；`data/v2full/` 为全库 969 PDF / 16480 题） |
| `scripts/fetch_vlm_blob.py` | 代理 + 12 并发 byte-range 装配 `qwen2.5vl:7b`（918s / 6.3MB/s，绕开慢 CDN） |
| `scripts/build_qbank_v2.py` | Layer 4：边界 + VLM 转录 + `PAIRS` 精确 join → `QBANK_V2.csv/.jsonl/.db` |
| `scripts/verify_qbank_v2.py` | 60 项柔性闸门（边界/裁图/qid 唯一/校验闸门/参考排除/注入 guard） |
| `data/v2full/QBANK_V2.csv` | 全库题库（16447 题，排除 33 参考行；`vlm` 逐条增长中） |
| `data/v2/crops/**/qNNN.png` | 按题裁出的位图（含 q039 的 ¹H-NMR 完整谱图） |
| `data/v2/NATIVE_TEXT.jsonl` | 弱校验轨（不作答案） |
| `data/v2/SEGMENT_V2_STATS.json` / `SEGMENT_V2_FILES.json` | 内核运行统计 |

旧产物（`QUESTIONS.csv` / `PAIRS.csv` / `IB_CHEM_EXPLORER.html` / 各 `*_REPORT.md`）**一律保留不删**，作为对照基线与答案配对来源。

---

## 11. Round-4 补丁：答案侧伪题排除与 latex_lint 精度（goal round 4）

全库审计（只读 `_count_answerside.py` 口径）发现两类此前未识别的质量缺陷，均由「几秒可跑完、当前就红」的回归断言先行钉死，再逐假设修复：

| 缺陷 | 证据 | 修复 |
|---|---|---|
| 答案侧 PDF 被当成题目 | `PDF_MANIFEST.csv` 中 313 个 `markscheme`/`answer` 文档被 Viterbi 按 MCQ 列式答案表 `1. C  16. B  31. B` 或得分点切成 **4972 / 16480 = 30.2%** 伪题；其中 2881 条占 `needs_vlm` 队列 29.2%；最短 VLM 题干 `stem='A'`、`'12. C'`、`'2. _A_'` 全来自这些文件 | 装配层 `build_qbank_v2.py:is_answer_side()` 跳过；转录选择层按 `BOUNDARIES.jsonl` 精确 stem 集合同步跳过（长跑 `9876 -> 6995 paths`）；`QBANK_V2_STATS.answer_side_excluded=4972`。答案本身仍由 `PAIRS.csv` / `VOLUME_ANSWERS.csv` 精确 join，零损失 |
| `latex_lint()` 裸方括号误判 | `Chemistry_paper_1A_TZ1_HL_2d927548.pdf/q037.png` 真题 *Which correctly shows heterolytic bond fission?* 因公式 `Br \(\rightleftharpoons\) Br ...` 触发 `bracket imbalance` 被踢进 `REVIEW_QUEUE` | 删去 `s.count("[")` 规则，改查 `\left`/`\right` 配对（化学里 `[Cu(NH3)4]2+`、`[1]` 分值标注合法）；撤回该误判行，裁图重新转录 |

结果：`QBANK_V2.csv` **16447 → 11475 行**（16480 边界 − 33 参考 − 4972 答案侧），`verify_qbank_v2.py` 60 → **70 checks** 全绿，红回路 5/5 转绿，6 闸门全绿。长跑队列从 9876 缩到 6995（省约 29% GPU），`--all-crops` 后续补齐阶段同样自动跳过答案侧裁图。

被排除的假设：①「最短题干要单独加 `len(stem)<12` 闸门」——探针证明 8 条最短题干 100% 来自答案侧 PDF，排除即消失，无需新增规则；②「排除答案侧会丢答案」——答案 join 走独立的 PAIRS/卷级表，重建后 `with_answer=4780` 不变；③「裸方括号计数能抓截断 LaTeX」——它抓到的唯一一条是真化学公式，属假阳性而非真截断。

### 11.1 Round-4b 回归：换判据造出新假阳性（stuck-gate 红回路）

H3 把裸方括号计数换成 `\left`/`\right` 定界符计数后，长跑日志 `[5/6800] REVIEW q037.png ... latex_lint: left/...` 立刻暴露新假阳性：`\rightleftharpoons`、`\rightarrow` 都以 `\right` 子串开头，`s.count(BS+"right")` 把它们计成定界符，而 `\left` 计数为 0 → imbalance。按 stuck-gate 先建 4 条几秒可红回路（一次性 `_red_leftfix.py`）：A 真化学公式 `Br \(\rightleftharpoons\) Br \(\rightarrow\) 2Br` 必须过 lint（首跑 FAIL）、B 截断 LaTeX `E = mc^{2 + $x` 仍须被抓（首跑 PASS）、C `REVIEW_QUEUE` 零 latex_lint 误判（首跑 1 FAIL）、D 源码不再有 left/right 子串计数（首跑 FAIL）→ **3 红 / 4**，`RED_EXPECTED_NOW=True`。

一次只动一个变量：删掉 left/right 计数，保留 `$` 奇偶与 `{}` 配平（B 已证明这两条足够抓截断），并原子撤回 q037 误判行（`REVIEW_QUEUE 69 -> 68`）让它随断点续跑重转录。修复后红回路 **4/4 全绿**。最终判据：`latex_lint()` 只把 `$` 与 `{}` 当结构字符；化学里的方括号（配离子、分值标注）和箭头命令一律不参与计数。教训：换判据必须先用最小真样本验证，否则「修一个假阳性」会造出「另一个假阳性」。

## 12. m03570：非英语官方译本从本地 VLM 转录队列剔除

**问题**：`EXCLUDED_NON_ENGLISH.csv`（314 文件）早在视图层/数据层生效，但
`transcribe_vlm.py` 的选图层只有 Round-4 的 answer-side skip，仍把 3235 张
es/fr/de 译本裁图喂给单 GPU 的 qwen2.5vl；`finalize_qbank_v2.py --scope goal`
的收敛分母也仍含这 3235 张。用户要求「先做完当前已有的」，译本属同题异译，
重复转录是纯 GPU 浪费。

**修复前红回路**（`_red_lang_exclude.py`，几秒只读）：`R1/R2/R3` 三处 skip guard
与断言全 `False` → `ALL_RED_NOW=True`；`--check --scope goal` 打印
`goal③ needs_vlm target: 6993 / target lang {en:3758, non-en:3235} /
non-en share 46.3%`。4 条可证伪假设 H1 补丁锚点唯一 / H2 dry-run 打出 SKIP /
H3 分母 6993→3758 且 CONVERGED 不误触发 / H4 7 闸门全绿且题库仍含 non-en。

**一次只动一个变量**：kill 旧长跑（旧内存无新闸门）→ 11 处 `(old,new)` 计数断言
补丁（`PATCH_DONE 11 replacements across 3 files`）：
1. `transcribe_vlm.py` 加 `import csv` + 在 answer-side skip 之后、`dest=` 之前
   读 `EXCLUDED_NON_ENGLISH.csv` 建 `excl_stems={safe_stem(row["filename"])}`，
   `paths=[p for p in paths if p.parent.name not in excl_stems]`。
2. `finalize_qbank_v2.py` 的 `goal=[r for r in real if nvlm(r) and r["file"] not in excl]`
   （保留 `goal_all_langs` 供打印）；`FINAL_DELIVERY.json` 载荷加 `language_scope`；
   `stage2_pending` 同步排除译本。
3. `verify_qbank_v2.py` 加源码断言 `SKIP non-English official translations` 与
   题库断言 `non-en in langs`（防把「剔除转录」误做成「删数据」）。

**修复后证据**：
- 静态红回路 `ALL_GREEN_NOW=True`（三条守卫全在）。
- `--check --scope goal` → `3758 (ENGLISH only; translations skipped)`、
  `goal③ (all langs): 6993 (kept in bank, not in VLM work queue)`、
  `REMAINING 2395`、`target lang {'en': 3758}`、`non-en share 0.0%`、
  `CONVERGED False`（未误触发）；`--scope all` 仍 `11475 / {en:6126, non-en:5349}`。
- 全量 dry-run（零 GPU）：`SKIP answer-side crops: 9876 -> 6995 paths` 与
  `SKIP non-English official translations: 6995 -> 3760 paths` → 净剔除 **3235 张**，
  与红回路 `goal NON-EN 3235` 精确吻合；3760 = 3758 英语 + 2 参考文档裁图
  （参考文档已在 `build_qbank_v2.py` 装配层排除）。
- `build_qbank_v2.py --v2-dir data/v2full` → `QBANK_V2.csv (11475 rows)` 不变，
  `languages ['en','non-en']`、`with_answer 4780` 不变；7 闸门全 `0 failure(s)`。

**结论**：省下约 46% 的剩余 GPU 工作量（2039→0 张新增译本转录），长跑断点续跑
零损失重启；daemon `watch_convergence.py` 不必重启（每轮现读 finalize 文件）。
题库数据、答案配对、视图层过滤均不受影响。
