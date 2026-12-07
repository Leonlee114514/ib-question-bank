# IB 化学第一档免费题库 · 爬取交付报告

生成时间：2026-11-07（Asia/Shanghai）
工作目录：`<项目目录>/qbank`
骨架：`qbank-crawler` skill 的 Scrapy 2.20 实例（`.venv/Scripts/python.exe`），**只新增 JSON profile 与交付脚本，零改 spider / pipeline / settings**。

---

## 1. 任务与范围

承接上一轮「全网查找是否有免费 IB 化学题库」的结论，本轮用 `qbank-crawler` 实爬答复中的**第一档（完全免费 / 门槛最低）**站点。目标站点 7 个：

| # | 站点 | 入口 | 性质 |
|---|------|------|------|
| 1 | iBLaurel | `https://www.iblaurel.com/ib-chemistry-topic-wise-questions/` | 2025 新考纲按 topic 的笔记/练习题/markscheme PDF，免费无注册 |
| 2 | Smashing Science | `https://www.smashingscience.org/ib-chemistry-hl-sl` | 老考纲按 Topic 拆分的历年真题合订本 PDF/zip，免费直链 |
| 3 | IB Documents (ibdocs.re) | `https://ibdocs.re/past-papers-by-subject/chemistry` | 899 份化学真题 + markscheme（2010–2026，含 M26/N25 与 2025 新考纲 Paper 1A/1B/2） |
| 4 | RevisionPrep | `https://revisionprep.com/dp-questions/chemistry-sl`、`.../chemistry-hl` | 全 DP 9,724 道 exam-style 题，免费层每 subtopic 12 题 |
| 5 | Crush Chemistry | `https://sites.google.com/view/crushchemistry/ib-chem` | 免费资源导航页 + 2 个内嵌 Google Drive PDF（data booklet 2025 / Chem Guide 2025） |
| 6 | IBMaster.cn | `https://ibmaster.cn/` | 中文站，10,000+ 按考纲分类题、近 15 年真题；需登录 + 微信激活 |
| 7 | pirateIB / ibdocs questionbanks | `https://ibdocs.re/questionbanks` | 社区镜像，5 个 edition（域名常变） |

考纲提示：**新考纲 first assessment 2025-05**，Structure 1–3 + Reactivity 1–3、Paper 1A/1B/2；老考纲（2016/2021）用 Topic 1–21 编号、含 Paper 3 与四个 options。iBLaurel 与 ibdocs 的 M26/N25 属新考纲，Smashing 属老考纲。

---

## 2. 关键探测结论（决定了整套架构）

**第一档几乎全部是 PDF / 二进制资源，而不是 HTML 里的结构化「题干 + 选项 + 答案」。** 逐站实测：

| 站点 | SSR 可抽到的东西 | 结构化题目？ |
|------|------------------|--------------|
| iBLaurel | 17 个 `a.wp-block-button__link[href*='.pdf']` 直链（WordPress + Astra），15 个 h2 topic 标题 | 否，题目在 PDF 内 |
| Smashing | 58 个 `.pdf`/`.zip` 锚点（54 唯一），4 个托管在 `*.filesusr.com` | 否，题目在 PDF 内 |
| ibdocs.re | 清单页 899 个 `a.file-row`（只有详情页 URL）；**详情页** `script[type='application/ld+json']` 里直接给 `contentUrl` 指向 PDF 直链、`fileSize`、`name` | 否，题目在 PDF 内 |
| RevisionPrep | Next.js App Router；科目页、免费 subtopic 页均 200，但 `radio_inputs=0`、`__NEXT_DATA__=0`、flight chunk 里 `question` 命中仅 1–5 次 | **否**，题目靠客户端交互，纯 HTML 抽不到；`/api/trpc` 试探 404 且被 robots 禁 |
| IBMaster.cn | Next.js Pages Router；`__NEXT_DATA__.pageProps` 只有 `__lang` / `__namespaces`（i18n 文案） | 否，需登录 + 微信激活 |
| Crush Chemistry | Google Sites；16 个外链；2 个 Drive PDF 的 `uc?id=...&export=download` 只存在于 HTML 文本而非 `<a href>` | 否，导航页 |
| pirateIB questionbanks | SSR FileBrowser 文件夹树（`/HTML/Chemistry` 下 25 行 = Option A–D + Topic 1–21 目录），无 `.pdf` 锚点、无题干、无 marks | 否 |

**robots.txt 检查**（`User-agent: *`）：iBLaurel 只禁 `/wp-admin/` 与查询串；Smashing `Allow: /`；ibdocs `Allow: /`（附带 `Content-Signal: search=yes,ai-train=no,use=reference`）；RevisionPrep 明确 `Allow: /dp-questions`；Crush（Google Sites）禁 `/feeds` 与 `/*/_/` 但允许内容页；IBMaster 无 Disallow。**所有目标路径均允许抓取**，profile 统一保留 `ROBOTSTXT_OBEY=true` 与限速。

**架构决策**：qbank 的 `QuestionItem` 是「题干/选项/答案」结构，PDF 无法直接进 `questions` 表。因此采用三层：

1. **清单层** — 用 `list.inline + list.item_sel + list.fields` 把「资源 URL + 锚点 HTML + 链接文字」抽成 QuestionItem，走 Normalize → Ledger（`INSERT OR IGNORE` 幂等去重）→ export，零改 spider。
2. **详情页层** — ibdocs 单独一个 profile 跟进 899 个详情页，把 ld+json 整串存进 `stem_html`，再由合并脚本正则提 `contentUrl`。
3. **二进制层** — 分离式下载脚本按 manifest 落盘到 `data/pdfs/<source>/`，先写 `.part` 再 `os.replace`，文件头校验 `%PDF` / `PK`，HTML 拦截页判为 skipped。

---

## 3. 实跑结果

### 3.1 七个 profile（`qbank/profiles/ib_*.json`）

全部 `mode=html`、`subject="IB Chemistry"`、`store_raw=false`、`playwright=false`，`settings` 统一 Chrome 131 UA、`ROBOTSTXT_OBEY=true`、`AUTOTHROTTLE_ENABLED=true`、`CONCURRENT_REQUESTS_PER_DOMAIN=2`、`DOWNLOAD_DELAY` 0.5–1.0。inline-only 的 6 个 profile 用哨兵选择器 `a[data-qbank-detail]` 满足 `list.links.sel` 必填但不产生 detail 请求；通用 FIELDS 用 `sel: ":scope"` + `extract: "attr"` 读节点自身 `href`（parsel 实测 `::attr(href)` 伪节点没有 `.attrib`）。

| profile | source | 抽取选择器 | ledger 结果 |
|---------|--------|-----------|-------------|
| `ib_iblaurel.json` | `iblaurel` | `a.wp-block-button__link[href*='.pdf']` | seen=17 inserted=17 dup=0 |
| `ib_smashing.json` | `smashing_science` | `a[href*='.pdf'], a[href*='.zip']` | seen=58 inserted=54 dup=4 |
| `ib_ibdocs.json` | `ibdocs` | `a.file-row` | seen=899 inserted=899 dup=0 |
| `ib_revisionprep.json` | `revisionprep` | `a[href^='/dp-questions/chemistry']`（2 个 start） | seen=26 inserted=24 dup=2 |
| `ib_crushchem.json` | `crushchemistry` | `a[href^='http']` | seen=17 inserted=17 dup=0 |
| `ib_ibmaster.json` | `ibmaster` | `a[href]` | seen=11 inserted=10 dup=1 |
| `ib_ibdocs_detail.json` | `ibdocs_detail` | 跟进 `a.file-row::attr(href)` → detail 页 ld+json | seen=899 inserted=899 dup=0 |

6 个基础库合计 **1021 行**；重复项来自同一 URL 在列表页多次出现，`INSERT OR IGNORE` 正确生效。ibdocs 详情页全量约 120 pages/min、7 分钟跑完，`SELECT COUNT(*) WHERE stem_html LIKE '%contentUrl%'` = **899/899**。

### 3.2 合并产物（`scripts/build_bundle.py`）

| 产物 | 行数 | 说明 |
|------|------|------|
| `data/IB_CHEM_RESOURCES.csv` | **1922** | 统一资源/入口清单，字段 `source,site,kind,title,url,binary_url,qid`；utf-8-sig BOM + 公式注入 guard |
| `data/PDF_MANIFEST.csv` | **972** | 仅可下载二进制，字段 `source,kind,name,url,filename,note`；按 `(source,url)` 去重 |
| `data/ib_chem_all.db` | **1922** | 合并 SQLite，表 `resources` + 2 索引，1921 个 distinct qid |
| `data/bundle_stats.json` | — | 逐源计数 |

分布：
- 按 kind：`pdf` 969、`zip` 3、`doc_page` 899、`entry` 34、`external_link` 17
- 按 source：`iblaurel` 17、`smashing_science` 54、`ibdocs` 1798（899 文档页 + 899 PDF）、`revisionprep` 24、`crushchemistry` 19（17 外链 + 2 Drive PDF）、`ibmaster` 10
- manifest 按 source：`ibdocs` 899、`smashing_science` 54、`iblaurel` 17、`crushchemistry` 2

文件名规则 `make_filename()`：标题 + qid 前 8 位 + 冲突计数，去掉标题尾部 `.pdf`/`.zip` 防双扩展名，并过滤所有 Unicode category `C*` 的不可见字符（零宽空格等）；972/972 文件名唯一。

### 3.3 二进制下载（`scripts/download_pdfs.py`）

`MAX_BYTES=200MB`、`DELAY=0.6`、Chrome 131 UA、`gzip` 解压、`is_binary()` 认 `%PDF`/`PK`/content-type，HTML 拦截页标 `html-interstitial`。已存在非空文件直接 `exists` 跳过（断点续跑幂等）。

**最终结果**（`data/download_report.json`，落盘目录 `data/pdfs/<source>/`）：

| 指标 | 值 |
|------|-----|
| 计划 / 完成 | 972 / **972** |
| 状态 | `downloaded=951`、`exists=21`（断点续跑命中）、`error=0`、`skipped=0`、`too-large=0` |
| 逐源 | `ibdocs` 899 downloaded、`smashing_science` 50 downloaded + 4 exists、`iblaurel` 17 exists、`crushchemistry` 2 downloaded |
| 落盘体积 | **1357.0 MB**（最小文件 31,089 B） |
| 文件头校验 | `%PDF` 969 + `PK` 3 = **972 全部有效**，0 个 HTML 拦截页误存 |
| manifest 覆盖率 | **972/972**，孤儿 0、缺失 0 |

### 3.4 回归验证

`.venv/Scripts/python.exe scripts/verify_core.py` → `=== 0 failure(s) ===`（9 项：版本、normalize+qid、options、qtype、json/html extraction、profile validation、SQLite ledger 幂等）。证明只加 profile/脚本、骨架未被改坏。

---

## 4. 交付物清单

| 文件 | 用途 |
|------|------|
| `data/IB_CHEM_RESOURCES.csv` | **主清单**：1922 行，含全部资源与绝对 URL |
| `data/PDF_MANIFEST.csv` | **下载清单**：972 个 PDF/zip 直链 |
| `data/ib_chem_all.db` | 合并库，可直接 SQL 查询 |
| `data/pdfs/<source>/` | 实际下载的 PDF / zip |
| `data/download_report.json` | 每个文件的下载状态 / 字节数 / 校验结果 |
| `data/bundle_stats.json` | 逐源计数 |
| `qbank/profiles/ib_*.json` | 7 个可复跑的站点 profile |
| `scripts/build_bundle.py` | 合并流水线 |
| `scripts/download_pdfs.py` | 下载流水线 |
| `data/ib_*.db`、`data/ib_*.jsonl` | 每个 profile 的原始 ledger / FEEDS 产物 |
| `data/logs_*.txt` | 每次实跑的 Scrapy 日志（含 ledger 与 logstats） |
| `CRAWL_REPORT.md` | 本报告 |

---

## 5. 复现命令

所有命令 cwd = `qbank`。注意 `-s QBANK_PROFILE=<name>` 是**必须**的：`BankSpider.update_settings` 是类方法（priority spider=30），`-a profile=` 到达太晚会被忽略并打 WARNING。

```bash
# 1) 骨架自检
.venv/Scripts/python.exe scripts/verify_core.py

# 2) 六个基础站点清单
for p in ib_iblaurel ib_smashing ib_ibdocs ib_revisionprep ib_crushchem ib_ibmaster; do
  .venv/Scripts/python.exe -m scrapy crawl bank -s QBANK_PROFILE=$p -s JOBDIR=state/$p > data/logs_$p.txt 2>&1
done

# 3) ibdocs 899 个详情页（取 contentUrl）
.venv/Scripts/python.exe -m scrapy crawl bank -s QBANK_PROFILE=ib_ibdocs_detail -s JOBDIR=state/ib_ibdocs_detail > data/logs_ib_ibdocs_detail.txt 2>&1

# 4) 合并
.venv/Scripts/python.exe scripts/build_bundle.py

# 5) 下载（幂等，可反复跑；--dry-run / --sample N / --source X / --limit N 可控规模）
.venv/Scripts/python.exe scripts/download_pdfs.py
```

接新站点只改 JSON profile（skill `qbank-crawler` 的核心约定），不改 spider。

---

## 6. 已知边界与踩过的坑

1. **不是逐题结构化题库**：第一档站点把题目放在 PDF 里，且 RevisionPrep / IBMaster 需登录 + 客户端渲染，没有公开的结构化题目接口。本交付物是「资源清单 + 二进制文件」，不是「题干/选项/答案」逐题表。要逐题结构需对 PDF 做 OCR / 版面解析（另开一轮）。
2. **GBK 控制台 + 零宽空格**：网页标题里的 `\u200b` 被带进文件名，print 到 GBK 控制台触发 `UnicodeEncodeError: 'gbk' codec can't encode character '\u200b'`，曾中断一次全量下载。修复 = `sanitize()` 过滤所有 Unicode category `C*` 字符 + `sys.stdout.reconfigure(encoding="utf-8", errors="replace")`。下载逻辑本身无损，幂等续跑直接补齐。
3. **真相源是 SQLite ledger，不是临时 JSONL**：小样本验证时用命令行 `-s FEEDS=...` 覆盖，序列化出的 `stem_html`/`tags` 是 `None`，一度误判失败；直接查 `data/_validate_ibdocs_detail.db` 得到 `stem_html` 长 1759 且 19/19 含 `contentUrl`。覆盖 FEEDS 缺 `mode` 还会触发 `ScrapyDeprecationWarning: The default value of the FEED_MODE setting will change from None to 'create'`，正式 profile 自带 `mode: overwrite` 不受影响。
4. **官方题库不免费**：`questionbank.ibo.org` 须在 Follett IB Store 购买 licence，仅提供限时 full-featured demo account，因此不在本轮爬取范围。
5. **社区镜像域名常变**：pirateIB 的 `repo.pirateib.sh` / `smearchive.pirateib.su` 实测 403；`dl.ibdocs.re/IB QUESTIONBANKS/` 302 跳到 `ibdocs.re/questionbanks`。已把稳定的 5 个 edition 入口记入清单。
6. **限速与礼貌**：全程 `ROBOTSTXT_OBEY=true`、0.4–1.0s 下载间隔、AUTOTHROTTLE、每域 2–4 并发。
