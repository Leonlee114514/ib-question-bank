# IB 化学题库覆盖度与重复审计

> 调研日期：2026-11-08 · 口径：本地 `qbank/data/` 全部下载产物 + 一手网页核验
> 复现：`.venv/Scripts/python.exe -B scripts/audit_coverage.py`（只读，产 `data/COVERAGE_AUDIT.json`）

## 0. 结论先行

三问逐一回答：

| 问题 | 结论 |
|---|---|
| **题库全吗** | **对「ibdocs.re 这一套 2010–2026 化学清单」≈100% 抓全；对「所有公开可得官方真题」约 60%（区间 55–75%），不全。** |
| **是否已尽可能涵盖所有公开官方真题** | **否。** 最大单一缺口是 **1999–2009 共 11 年、约 250–400 份成套 QP + markscheme**，这些卷在 freeexampapers / markscheme.app / PapaCambridge 上明确公开可得，本地完全没有。 |
| **本地下载有重复吗** | **有，但极少：969 个 PDF 里只有 3 个多余文件（0.31%）逐字节重复**；另有 1 个 zip 内 5 份 PDF 与本地已有文件重复、5 份是独有的 1999–2013 老卷合订本（未展开）。 |

**一句话**：本地把「最新最全」的 ibdocs 分支吃干净了，但公开官方真题的年份下界是 **1999** 而不是 2010；`ibdocs.re` 自身按年目录只有 `2010 … 2026` 17 个考季、且不自称完整镜像（`Have Resources To Donate?` / `What should we add next?` 增量征集），所以不能判定为「已涵盖全网」。

---

## 1. 本地清单与逐字节重复（实测）

### 1.1 清单结构

`data/PDF_MANIFEST.csv` 共 **972 行**：

| source | 行数 | 说明 |
|---|---:|---|
| ibdocs | 899 | 历年官方卷主体（QP + markscheme + 多语译本 + 泄漏/补卷） |
| smashing_science | 54 | 按 Topic 重编的历年真题合订本（51 PDF + 3 zip） |
| iblaurel | 17 | 2025 新考纲原创练习题（非官方真题） |
| crushchemistry | 2 | `Chemistry data book 2025` / `IB Chem Guide 2025`（参考文档，非考题） |

`data/pdfs/` 实落 **969 个 PDF / 1.207 GB**，另有 **3 个 zip**。

### 1.2 逐字节 SHA256 重复（决定性）

对 969 个 PDF 逐个算 SHA256，按 hash 分组：

```
LOCAL pdf=969 unique_hashes=966 dup_groups=3 dup_extra_files=3 dup_pct=0.310%
```

| # | 逐字节相同的两个文件 | 大小 |
|---|---|---:|
| 1 | `data/pdfs/ibdocs/Chemistry paper 2 HL markscheme Spanish_93da5bdc.pdf` ≡ `Chemistry paper 2 TZ2 HL markscheme Spanish_a27ab7af.pdf` | 443,727 B |
| 2 | `data/pdfs/smashing_science/8 HL EQ Click Here;_b9cb8b3b.pdf` ≡ `unnamed_6d17f5c9.pdf` | 3,621,908 B |
| 3 | `data/pdfs/smashing_science/9 HL EQ Click Here_3141d716.pdf` ≡ `ALL Topic Paper 2 click here_6abc83be.pdf` | 4,207,326 B |

即：**3 个多余文件、约 8.3 MB 冗余，占总量 0.31%**。成因是同一份文档在站点上有两个不同锚点/别名，`build_bundle.py` 按 URL 去重而非按内容去重。清理价值不大，但如果要做「唯一文档数」统计应以 **966** 为准。

### 1.3 zip 内容

| zip | 内容 | 与本地 PDF 重复 | 独有 |
|---|---|---:|---:|
| `Balancing Redox Equations Part 1 (SL)_c85f9835.zip` | 1 mp4 + 1 docx 教程 | 0 | 0 |
| `Balancing Redox Equations Part 2 (SL)_578ff50f.zip` | 1 mp4 + 1 docx 教程 | 0 | 0 |
| `in individual zipped files_4129c2c9.zip` | 10 个 PDF：`IB HL 1..10 EQ Paper 2 s1999 to s2013 including winter` | **5**（HL 1/7/8/9/10 与散装 PDF 逐字节相同） | **5**（HL 2 v2 / HL 3 / HL 4 / HL 5 / HL 6，各 2.5–4 MB） |

**注意**：这 5 份独有 PDF 是 **1999–2013 老卷按 topic 汇编**，属于「早期卷内容」在本地的唯一载体，但它们是「按主题摘录」而非成套 QP+MS，且被打包在 zip 里没展开、没进 V2 分割流水线。换句话说，本地对 1999–2009 的覆盖不是零，但只是**拆题残片**，不是成套原卷。

---

## 2. 覆盖度矩阵（ibdocs 899 份实测分桶）

### 2.1 年份

| 年 | 2010 | 2011 | 2012 | 2013 | 2014 | 2015 | 2016 | 2017 | 2018 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 份数 | 54 | 39 | 45 | 51 | 51 | 48 | 50 | 58 | 60 |

| 年 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 份数 | 58 | 18 | 45 | 48 | 86 | 74 | 110 | 4 |

- **2020 只有 18 份且全在 November**：不是漏收。IB 官方 [May 2020 examinations will no longer be held](https://www.ibo.org/news/news-about-the-ib/may-2020-examinations-will-no-longer-be-held/) 明确取消该考季、以 coursework 评等，M20 不存在官方真题。
- 2023–2025 数量上升是因为含大量 `More Papers M23/N24/M25/N25/M26` 泄漏/捐赠补卷与多语变体。2026 的 4 份是 `More Papers M26` 的 HL/SL Paper 1A/1B TZA（纯图像、无 markscheme，即 `OCR_REQUIRED.csv` 里的 10 个 es 卷同类）。

### 2.2 语言 / 卷型 / 层级 / QP-MS

| 维度 | 分布 |
|---|---|
| 语言 | `en 585`、`es 184`、`fr 84`、`de 46` → **314 份是官方多语译本**（同题异译，已被 V2 打 `language=non-en` 标；V2 UI 视图层剔除，见 `LANG_EQUIV_REPORT.md`） |
| 卷型 | `Paper 1: 267 / 1A: 37 / 1B: 39 / 2: 323 / 3: 233` |
| 层级 | `HL 438 / SL 461` |
| QP / MS | `QP 587 / MS 312` |

英语核心 585 份里，QP 305 / MS 280。按年英语 QP/MS：

| 年 | 2010–2015 | 2016 | 2017–2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---|---|---|---|---|---|---|---|---|---|
| QP/MS | 各 `18/18` 完整 | `12/16` | 各 `18/18` | `6/6` | `12/12` | `16/12` | `28/24` | `22/18` | `43/30` | `4/0` |

- **2016 May 已知缺口**：4 份 `Chemistry paper 2/3 TZ2 HL/SL markscheme` 有答案无题卷（ibdocs 自身缺 QP）。
- **2026 M26**：只有 QP、无 markscheme，且是纯图像 PDF。
- 其余 `only_qp` 绝大多数是法语/西语译本 QP（IB 的答案卷通常只出英语 MS，多语 QP 共用英语 MS），不是漏配。

### 2.3 成套配对（以已交付产物为准）

`pair_questions.py` 的交付物 `data/VOLUMES.csv` = **227 套卷**、`data/PAIRS.csv` = **3444 组逐题答案**、`data/PAIR_STATS.json` 记 `volume_pairs_total=227 / pairs_written=3444 / joined_cells=3444`。审计脚本直接读这些数字，不重算 canon，避免与已验证口径漂移。

---

## 3. 「公开官方真题」的边界（一手网页核验）

### 3.1 IBO 官方：免费部分极小，历年真题全在付费墙

- [questionbank.ibo.org](https://questionbank.ibo.org/) 原文：`Created by the International Baccalaureate® (IB) and available exclusively on Titlewave®`，三步是 `Sign up for demo / Purchase a licence / Activate licence`，demo 是 `time-limited, full-featured ... on a limited set of questions`。科目表并列 `DP Chemistry (last assessment 2024)` 与 `DP Chemistry (first assessment 2025)`，官方自己确认新旧考纲分界。
- [Follett IB Store · Exams and Markschemes](https://www.follettibstore.com/go/node/260832)：`Showing 1–30 of 2500 items`，M26/N25/M25 pack 各 USD 219.99，单卷 USD 1.99–7.99，`FREE Resources` 仅 **2** 项。语言过滤计数 `English 1970 / Spanish 1232 / French 654 / German 376 / Chinese 205 / Japanese 158 …` → 官方非英语材料体量极大，本地只有 es/fr/de 三种。
- IBO 免费样本只有 [2025 化学 specimen 1A/1B/2](https://ibo.org/globalassets/new-structure/programmes/dp/pdfs/chemistry-hl-sl-specimen-papers-1a-2b-2-en.pdf)（`For first examinations in 2025`）。

**结论**：「官方免费公开」是一个极小的集合；本题该用的分母是**社区公开流传的官方原卷**（捐赠/泄露镜像）。`IB Prepared` 那类 `exam-style questions and practice papers` 是仿真题，**不应计入真题分母**。

### 3.2 ibdocs.re：2010–2026，自报 899，不声称完整

- 一手页 [ibdocs.re/past-papers-by-subject/chemistry](https://ibdocs.re/past-papers-by-subject/chemistry) 原文：`Browse 899 Chemistry IB past papers, markschemes, and exam materials from 2010–2026, organized by May and November examination session.`
- 按年目录 [ibdocs.re/past-papers](https://ibdocs.re/past-papers) 只有 `2010 … 2026` 共 17 个 Examination Session，**无 2009 及更早** → 年份硬下界 = 2010。
- 站点首页带 `Have Resources To Donate? Email Us` 与 `What should we add next?`，是**增量征集**模型；[team 页](https://ibdocs.re/team) 自述含 M24 泄露卷；[N25 Exam Pack](https://repo.pirateib.sh/IB%20PAST%20PAPERS%20-%20YEAR/2025%20Examination%20Session/November%202025%20Examination%20Session/index.html) 明写 `certain papers and markschemes ... are not included in this pack`。即**连最新考季都有已知缺口**。

**本地 ibdocs 899 = 该页标称 899，完全一致** → 这一支来源 100% 抓全，可以判定「已把 ibdocs 吃干净」。

### 3.3 决定性反证：1999–2009 成套官方卷公开可得

| 来源 | 一手证据 |
|---|---|
| [freeexampapers.com · IB Chemistry Standard](https://freeexampapers.com/exam-papers/IB/Chemistry/Standard/) / [Higher](https://freeexampapers.com/exam-papers/IB/Chemistry/Higher/) | SL/HL 双线都列 `1999-May, 1999-Nov, … 2009-Nov, 2010-May … 2017-May`，另有 `Specimen/`、`databooknew.pdf`。实例 [2009 May HL P3 TZ2](https://freeexampapers.com/exam-papers/IB/Chemistry/Higher/2009-May/Chemistry-HL-paper-3-TZ2.pdf) |
| [markscheme.app/ib/past-papers](https://markscheme.app/ib/past-papers) | 全站 `10,555 documents across 28 subjects, 1983–2026`；**Chemistry HL `1999–2025 · 197 papers`、Chemistry SL `1999–2026 · 201 papers`**，QP 与 MS 并列配对。实例 [HL May 1999 P1](https://markscheme.app/ib/past-papers/chemistry-hl/may-1999/paper-1) |
| [PapaCambridge](https://pastpapers.papacambridge.com/viewer/ib/group-4-sciences-chemistry-sl-2002-may-examination-session-chemistry-paper-2-sl-pdf) | [2002 May SL P2]、[2009 May TZ1 SL P1](https://pastpapers.papacambridge.com/viewer/ib/group-4-sciences-chemistry-sl-2009-may-examination-session-chemistry-paper-1-tz1-sl-pdf) 同页并列法语卷 + markscheme |
| [Dorje Gurung](https://www.dorjegurung.com/sciblog/ib-past-papers-questions-by-topic/) | HL Nov 2002 / May 2003 / Nov 2003 P1/P2/P3 全套 + 2001/2002 P3 |
| [Smashing Science](https://www.smashingscience.org/ib-chemistry-hl-sl) | `13s to 99s`、`16w to 99s Paper 2 A&B`（按主题摘录，非成套） |

**化学公开成套卷的实用下界 = 1999**；1970s–1998 只有零星稀缺扫描（[r/IBO 求 1995–1998](https://www.reddit.com/r/IBO/comments/5g38pq/does_anyone_have_chemistry_past_papers_from/)），[ThinkIB TZ0](https://thinkib.net/chemistry/blog/20973/time-zone-zero-tz0) 说明 2007 前只有一套 TZ0 May 卷、无 TZ1/TZ2 分裂。考纲分界：2009 考纲 = 2009–2015（末考季 N15，[Wikibooks](https://en.wikibooks.org/wiki/IB_Chemistry)）；2016 考纲 = M16–N24；[2023 新版首考 2025-05](https://www.savemyexams.com/learning-hub/exam-guides/ib-chemistry-syllabus-update/) 取消 Paper 3 与四个 Options，改 Paper 1A/1B/2。

---

## 4. 覆盖度：四个口径

| 口径 | 数字 | 说明 |
|---|---|---|
| **A｜相对 ibdocs.re 化学清单（899 份，2010–2026）** | **≈100%** | 本地 969 PDF = 899 官方 + 70 份第三方（iBLaurel/Smashing/Crush）。这是「已把这一支来源吃干净」的准确表述 |
| **B｜年份维度** | **17 / 28 ≈ 61%** | 本地 2010–2026；公开可得 1999–2026 |
| **C｜文档量（仅成套 QP+MS 原卷）** | **899 / (899 + 250~400) ≈ 69–78%，中心约 72%** | 早期无 TZ 分裂、多语少，密度低于近代（PapersDaddy N23 单季 38 files），不按等比放大 |
| **D｜所有公开官方 Chem 相关材料**（含多语全谱、subject reports、grade boundaries、specimen、QuestionBanks、donated-only、1970s–1998 残片） | **约 50–60%，中心约 55%** | 整层缺口 |

**综合约 60%（合理区间 55–75%）**，即缺约 40%。缺的不是零散几份，而是**整整 1999–2009 十一年、两套旧考纲的成套原卷 + Paper 3/Options 全体系 + 早期 TZ0 单卷**。

### 不是缺口的项（避免误判）

- **M20**：官方取消，不存在真题，不算漏收。
- **N26 及以后**：尚未发生。
- **Language B**：另一个科目，不属于化学单科题库。
- **questionbank.ibo.org 题目级内容**：付费墙内，不计入「公开可得」目标。
- **多语译本**：本地 314 份 es/fr/de 是**同题异译**（`LANG_EQUIV_REPORT.md` 五层证据），已打标可过滤，不是重复题目、也不是覆盖增益。
- **2010–2026 段内 TZ / 卷型**：ibdocs 覆盖较全，主要 TZ 缺口在 1999–2009 的 TZ0 单卷。

---

## 5. 缺口清单与补齐路线（若要真正做到「尽可能全」）

| 优先级 | 缺口 | 规模 | 补齐目标 |
|---|---|---|---|
| 1 | **1999–2009 成套 QP + MS** | 21 个 session × 12–18 份 ≈ **250–400 份** | [freeexampapers SL](https://freeexampapers.com/exam-papers/IB/Chemistry/Standard/) / [HL](https://freeexampapers.com/exam-papers/IB/Chemistry/Higher/) 的 `1999-May … 2009-Nov` 全部目录 |
| 2 | QP↔MS 配对校验 | 197 + 201 papers | [markscheme.app Chemistry HL](https://markscheme.app/ib/past-papers/chemistry-hl) / [SL](https://markscheme.app/ib/past-papers/chemistry-sl)，补 freeexampapers 缺的 markscheme |
| 3 | 2009 specimen + 多语变体 + 2025 官方 specimen | 数十份 | [PapaCambridge syllabus](https://syllabus.papacambridge.com/syllabus/ib/group-4-scienceschemistry)、[2025 specimen](https://ibo.org/globalassets/new-structure/programmes/dp/pdfs/chemistry-hl-sl-specimen-papers-1a-2b-2-en.pdf) |
| 4 | 2001–2003 早期 P1/P2/P3 旁证 | 十余份 | [Dorje Gurung](https://www.dorjegurung.com/sciblog/ib-past-papers-questions-by-topic/)；本地 zip 内 5 份独有合订本也应展开进 V2 流水线 |
| 5 | 多语全谱 | Follett 计 Spanish 1232 / French 654 / German 376 / 中/日/韩… | [Follett 2500 items](https://www.follettibstore.com/go/node/260832) 语言计数作上界；[PapersDaddy](https://www.papersdaddy.com/ib/past-papers/sciences/chemistry/2024-november) donated 标签做交集核对 |
| 6 | 官方配套层 | 整层 | [ibdocs subject reports](https://ibdocs.re/subject-reports/sciences/chemistry)、grade boundaries、[QuestionBanks V5](https://dl.ibdocs.re/IB%20QUESTIONBANKS/5.%20Fifth%20Edition%20-%20TOPIC/index.html)、data booklets |
| 7 | 最新季 donated-only 洞 | N25 若干 QP/MS、M26 仅 4 份 | [DONATED PAPERS N25](https://repo.pirateib.sh/?p=IB+PAST+PAPERS+-+YEAR%2F2025+Examination+Session%2FDONATED+PAPERS+N25) / M26 |

**补齐后对 V2 流水线的影响**：新增 PDF 走 `segment_v2.py --all --crops --out-dir ...` → `transcribe_vlm.py` → `build_qbank_v2.py` 即可，现有 11557 行题库与 16627 张裁图是独立命名空间，不受影响；但 1999–2015 老卷的 `Paper 3 / Options` 版式需要给 `FAMILIES` 增加锚点族（现有 `ib_num/ib_q/ib_qhash` 是在 2010+ 卷上调的）。

---

## 6. 复现命令与产物

```bash
cd qbank
.venv/Scripts/python.exe -B scripts/audit_coverage.py     # 只读，重算全部数字
.venv/Scripts/python.exe -B scripts/finalize_qbank_v2.py --check --scope goal
```

- `data/COVERAGE_AUDIT.json`：本报告的机器可读版（manifest / 重复清单 / zip / 年份·语言·卷型·层级分桶 / 成套配对）。
- `scripts/audit_coverage.py`：可复跑，纯标准库、零网络、零 GPU，不打断长跑。
- 一手页：`questionbank.ibo.org`、`follettibstore.com`、`ibdocs.re`、`freeexampapers.com`、`markscheme.app`、`ibo.org/news/.../may-2020...` 均为本次直接抓取成功；`ibo.org` 正文页有 Cloudflare 拦截，靠 Exa 索引 + PDF 直链交叉印证。

## 7. 最终判词

> 本地 969 份 PDF 对「ibdocs.re 2010–2026 化学清单」是**完整覆盖**（899/899），且逐字节重复仅 0.31%，可以判定「这一支来源已吃干净、下载没浪费」；但「所有公开可得官方真题」的年份下界是 **1999**，本地缺 **1999–2009 十一年成套原卷（约 250–400 份）**、Paper 3/Options 全体系、多语全谱与官方配套层，综合覆盖约 **60%**。因此**不能判定为「已尽可能涵盖所有公开官方真题」**——要达标必须按 §5 增补 1999–2009 三档早期档案。
