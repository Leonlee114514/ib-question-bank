# qbank — profile 数据驱动的题库爬虫

一套可长期跑的题库采集骨架：**一个 spider 适配所有站点，新站点只写一个 JSON profile，不改代码**。
Scrapy 负责调度/限速/重试/断点，SQLite ledger 负责按题目内容幂等去重，CSV/JSONL 负责下游交付。

已在 `Windows 11 ARM64 / Python 3.12.10 / Scrapy 2.20.0` 上跑通 HTML 与 JSON 两条端到端链路。

---

## 1. 它解决什么问题

题库站点的共同特征：列表页翻页 → 详情页取题干/选项/答案/解析，且**同一道题常出现在多个页面/多个分类里**（还会有全半角标点、多余空格等变体）。
纯 `requests` 循环会遇到三个必炸点：中断后从头再来、重复题写爆库、改版后选择器全改在代码里。

对应设计：

| 问题 | 方案 |
| --- | --- |
| 中断 / 增量 | `JOBDIR` 请求级断点 + SQLite `INSERT OR IGNORE` 幂等，重跑 100 次不产生重复 |
| 重复题 | `qid = sha1(norm(stem) + norm(options) + source)[:20]`；`norm()` 做 NFKC + 去空白 + 去标点，变体渲染归一到同一 qid |
| 站点改版 / 多站点 | 选择器、dotted path、分页、限速全在 `qbank/profiles/*.json`，spider 里没有一行站点专用 CSS |
| 结构被压平 | 不用 crawl4ai/firecrawl（它们输出 Markdown 会丢选项与答案的结构），直接用 parsel/selectolax 抽字段 |
| JS 渲染页 | profile 设 `"playwright": true` 即启用 `scrapy-playwright`（默认关闭，因为慢 10 倍） |
| 改版后选择器失效 | `Scrapling` 自适应选择器作为兜底（可选依赖已装） |

---

## 2. 目录结构

```
qbank/
├── scrapy.cfg                      # [settings] default = qbank.settings
├── README.md                       # 本文件
├── .venv/                          # Python 3.12.10 venv（uv 建）
├── qbank/
│   ├── settings.py                 # 全局设置：限速/重试/pipeline/FEEDS/扩展开关
│   ├── items.py                    # QuestionItem（15 字段）
│   ├── normalizers.py              # 文本归一 / qid / 题型识别 / 答案归一
│   ├── extract.py                  # HTML(CSS) 与 JSON(dotted path) 两套抽字段
│   ├── pipelines.py                # NormalizePipeline(300) + LedgerPipeline(400)
│   ├── profiles.py                 # profile 加载与校验
│   ├── spiders/bank.py             # 唯一 spider：name = "bank"
│   └── profiles/
│       ├── demo_html.json          # HTML 站点模板（照抄改选择器）
│       └── demo_json.json          # JSON API 模板（照抄改 dotted path）
├── fixtures/site/server.py         # 离线题库 fixture（stdlib，含故意重复的题）
├── scripts/
│   ├── verify_core.py              # 9 项秒级快测（改代码后先跑这个）
│   └── export.py                   # SQLite → CSV / JSONL
├── data/                           # 产物：*.db / *.jsonl / *.csv
└── state/                          # JOBDIR 断点目录（每个 profile 一个）
```

---

## 3. 快速开始（本机已装好，直接跑）

```bash
cd <项目目录>/qbank

# ① 改完代码先跑秒级回路，9 项全绿才继续
.venv/Scripts/python.exe scripts/verify_core.py

# ② 起离线题库（另一个终端，保持运行）
.venv/Scripts/python.exe fixtures/site/server.py 8123

# ③ HTML 站点链路
.venv/Scripts/python.exe -m scrapy crawl bank \
    -s QBANK_PROFILE=demo_html -s JOBDIR=state/demo_html

# ④ JSON API 链路
.venv/Scripts/python.exe -m scrapy crawl bank \
    -s QBANK_PROFILE=demo_json -s JOBDIR=state/demo_json

# ⑤ 导出
.venv/Scripts/python.exe scripts/export.py --db data/demo_html.db --out data/demo_html.csv
.venv/Scripts/python.exe scripts/export.py --db data/demo_html.db --format jsonl \
    --out data/demo_html_export.jsonl --subject 数据结构
```

**注意 profile 用 `-s QBANK_PROFILE=...` 传，不是 `-a profile=...`。**
原因见第 6 节：`Crawler.__init__` 在 spider 实例化**之前**就读 settings，`-a` 到达太晚。

产物：

- `data/demo_html.db` — SQLite 真相源（表 `questions`，主键 `qid`，3 个索引）
- `data/demo_html.jsonl` — 抓取流水审计（含被去重掉的重复项，方便排查）
- `data/demo_html.csv` — 交付用，utf-8-sig，选项摊成 `A. … | B. …`

---

## 4. 数据流

```
profile.json ──(类级 update_settings)──> Scrapy settings
                                          │
start_requests ─> list 页 ─> detail 链接 ─> detail 页
    │                 │                        │
    │        CSS / dotted path          CSS / dotted path
    │                 └──────────┬─────────────┘
    │                            ▼
    │                     QuestionItem（原始字段）
    │                            ▼
    │              NormalizePipeline(300)  ← qid / qtype / 答案归一 / 空题干丢弃
    │                            ▼
    │              LedgerPipeline(400)     ← INSERT OR IGNORE，幂等
    │                            ▼
    └──────────────────> FEEDS → data/<profile>.jsonl
```

`QuestionItem` 字段：
`qid, source_id, source, source_url, subject, qtype, stem, stem_html, options, answer, explanation, images, tags, raw_html, crawled_at`

`qtype` 自动识别为 `single | multiple | judge | blank | essay`；判断题既看题干（"判断/对错"）也看选项内容（"A. 对 / B. 错"），因为真实题库常只给后者。

---

## 5. 接一个新站点：只写 profile

复制 `qbank/profiles/demo_html.json`，改名 `mybank.json`，改这几处：

```jsonc
{
  "name": "mybank",
  "source": "mybank",                    // 落库来源标识，也参与 qid 隔离
  "mode": "html",                        // html | json
  "start_urls": ["https://example.com/questions?page=1"],
  "allowed_domains": ["example.com"],    // 省略则从 start_urls 推导
  "subject": "",                         // 站点无学科字段时的兜底
  "playwright": false,                   // 纯 JS 渲染页改 true
  "headers": {}, "cookies": {},
  "list": {
    "links": { "sel": ".list a.title", "detail_sel": ".list a.title::attr(href)" },
    "next":   { "sel": "a.next::attr(href)" }        // 省略则用 paging.param
  },
  "detail": {
    "source_id":  { "sel": ".q", "extract": "attr", "attr": "data-id" },
    "stem":       { "sel": ".q-stem", "extract": "text" },
    "stem_html":  { "sel": ".q-stem", "extract": "html" },
    "options":    { "sel": ".opts li", "extract": "text", "multi": true },
    "answer":     { "sel": ".answer", "extract": "text" },
    "explanation":{ "sel": ".analysis", "extract": "text" },
    "subject":    { "sel": ".crumb .current", "extract": "text" },
    "images":     { "sel": ".q-stem img", "extract": "attr", "attr": "src", "multi": true }
  },
  "paging": { "param": "page", "start": 1, "max": 50, "step": 1 },
  "settings": {
    "DOWNLOAD_DELAY": 1.0,               // 尊重站点，别把全局 0.8 当上限
    "CONCURRENT_REQUESTS_PER_DOMAIN": 2,
    "ROBOTSTXT_OBEY": true
  }
}
```

**HTML 字段抽取规则**（`extract.py:HTML_FIELD_DEFAULTS`，profile 里可覆盖）：
`extract: text | html | attr | raw`，`multi: true` 返回 list。`stem_html` 默认保留原始 HTML（公式/图片/MathML 不会丢），`stem` 是纯文本用于归一与去重。

**JSON 站点**照抄 `demo_json.json`：`list.items_path` 指向记录数组，`detail` 里每个字段写 dotted path（`data.q.stem`），`list.detail_url` 支持 `{dotted.path}` 模板：

```jsonc
{
  "mode": "json",
  "start_urls": ["https://api.example.com/questions?page=1"],
  "list": {
    "items_path": "data.items",
    "detail_url": "/api/q/{id}?v={pg}",   // 省略则直接用列表记录里的字段
    "fields": { "source_id": "id" }
  },
  "detail": {
    "stem": "data.q.stem", "options": "data.q.options",
    "answer": "data.q.answer", "explanation": "data.q.explanation",
    "subject": "data.q.subject", "images": "data.q.images"
  },
  "paging": { "param": "page", "start": 1, "max": 3, "step": 1,
              "lazy": true, "has_more_path": "data.has_more" }
}
```

`lazy: true` 时只发第一页，之后按响应的 `has_more_path` 逐页跟——适合页数未知的站点；`lazy` 省略时按 `max` 一次性生成全部列表 URL（JOBDIR 更可预测）。

跑：

```bash
.venv/Scripts/python.exe -m scrapy crawl bank -s QBANK_PROFILE=mybank -s JOBDIR=state/mybank
```

校验 profile 写错会立刻报 `ProfileError`（缺 `name/source/mode/start_urls/list/detail` 等）。

---

## 6. 断点续跑与增量

```bash
# 第一次：跑到一半 Ctrl-C
scrapy crawl bank -s QBANK_PROFILE=mybank -s JOBDIR=state/mybank

# 之后：同一条命令再跑，只补未完成的请求
scrapy crawl bank -s QBANK_PROFILE=mybank -s JOBDIR=state/mybank
```

两层保险：

1. `JOBDIR` 持久化请求队列与请求指纹（Scrapy 自带），中断不丢进度；
2. **即使 JOBDIR 丢了、或站点改了 URL 让同一题换个地址**，SQLite 的 `qid` 主键 + `INSERT OR IGNORE` 仍保证不重复。

想强制重扫某个区间：`-a start_page=20 -a max_pages=10`；想连 `data/*.db` 一起重置就删掉 db 再跑。

`-s QBANK_DB=...` / `-s FEEDS='{...}'` 优先级（cmdline=40）高于 profile 的设置（spider=30），随时可改产物位置。

---

## 7. 环境重装（换机器时）

本机是 **Windows 11 ARM64**，踩过一个硬坑：`scrapy 2.20.0` 依赖 `cryptography>=49`，而 `cryptography` 从 47 起不再发布 `win_arm64` wheel，本机又没有 MSVC/Rust 链接器 → `maturin pep517 build-wheel` 直接 `link.exe failed`。

**可用版本组合**（`--only-binary :all:` 强制只用预编译 wheel）：

```bash
uv venv .venv --python 3.12
uv pip install --python .venv/Scripts/python.exe --only-binary :all: \
    cryptography==46.0.3 scrapy==2.20.0
uv pip install --python .venv/Scripts/python.exe --only-binary :all: \
    selectolax==1.0.2 playwright==1.64.1 scrapy-playwright
uv pip install --python .venv/Scripts/python.exe scrapling==0.5.1
# 浏览器内核（playwright 模式才需要）
.venv/Scripts/python.exe -m playwright install chromium
```

- `cryptography-46.0.3-cp38-abi3-win_arm64.whl` 是最后一个带 win_arm64 的稳定版，abi3 兼容 py3.12；`49.0.0 / 50.0.2` 只有 macos/manylinux 的 aarch64。
- `lxml 6.1.3` 有 `cp312-cp312-win_arm64.whl`，`scrapling 0.5.1` 走 sdist（纯 Python）没问题。
- 换机器/换版本时查 win_arm64 资产：直接读 PyPI JSON `https://pypi.org/pypi/<pkg>/<version>/json`，看 `urls[].filename` 是否含 `win_arm64`（结论已写在本节，无需常驻脚本）。
- 查这类事实走 PyPI JSON / GitHub REST API，`web_search` 对「win-arm64 wheel」这类查询返回的全是无关中文博客。

落地版本：scrapy 2.20.0、cryptography 46.0.3、lxml 6.1.3、parsel 1.12.1、twisted 26.10.0、pyopenssl 26.2.0、scrapy-playwright 0.0.48、playwright 1.64.1、selectolax 1.0.2、scrapling 0.5.1。

---

## 8. 本机 Scrapy 2.20 踩过的坑（已全部修在代码里）

| 现象 | 根因 | 修法 |
| --- | --- | --- |
| profile 的限速 / robots / FEEDS / QBANK_DB 全不生效，产物仍写到 `data/questions.jsonl` | `Crawler.__init__:155` 调的是**类方法** `spidercls.update_settings()`，读 `cls.custom_settings`（`spiders/__init__.py:313`），发生在 `from_crawler → cls(*args)` 实例化**之前**；在 `__init__` 里赋 `self.custom_settings` 永远读不到 | 改成类级 `update_settings()`，profile 由 `-s QBANK_PROFILE` 在 settings 层传入 |
| `PermissionError: [WinError 5] 拒绝访问: '%LOCALAPPDATA%\scrapy'` | Scrapy 2.20 新增 `RemoteControl` 扩展，每次爬取往 `%LOCALAPPDATA%\scrapy` 写 job file，本机非管理员不可写 | `EXTENSIONS["scrapy.extensions.remote_control.RemoteControl"] = None` |
| `ScrapyDeprecationWarning: LedgerPipeline.close_spider() requires a spider argument` | 2.14+ 起 pipeline 钩子的 `spider` 参数废弃（`utils/deprecate.py:argument_is_required` 只对无默认值的参数报警） | 钩子签名改 `spider=None`，改用模块 logger |
| `The overwrite feed option is deprecated` | FEEDS 的 `overwrite` 改名 `mode` | `mode: "overwrite"` / `"append"` |
| `Disabled MemoryUsage: 'resource' module not available on Windows` | Windows 无 stdlib `resource`，又没装 psutil | `EXTENSIONS["...MemoryUsage"] = None` |
| Telnet 端口 6023 占用 | 连续跑两个 crawl 时控制台未释放 | `TELNETCONSOLE_ENABLED = False` |

调试纪律：任何改动先跑 `scripts/verify_core.py`（9 项、秒级），再跑 E2E；E2E 用 `fixtures/site/server.py` 离线站点，页面 3 故意重复且用全半角标点变体渲染，逼 `qid` 去重真正生效，而不是被 Scrapy 请求 dupefilter 提前挡掉（`?v=page` 让重复题走不同 URL）。

---

## 9. 命令速查

| 目的 | 命令 |
| --- | --- |
| 快测（9 项） | `.venv/Scripts/python.exe scripts/verify_core.py` |
| 列 profile | `.venv/Scripts/python.exe -c "from qbank.profiles import list_profiles; print(list_profiles())"` |
| 跑 HTML/JSON | `scrapy crawl bank -s QBANK_PROFILE=demo_html -s JOBDIR=state/demo_html` |
| 重定向到本机镜像 | 加 `-s QBANK_BASE_URL=http://127.0.0.1:8123` |
| 限页 / 起页 | `-a max_pages=3` `-a start_page=20` |
| 只看某学科导出 | `scripts/export.py --db data/demo_html.db --subject 数据结构` |
| 查库 | `.venv/Scripts/python.exe -c "import sqlite3;c=sqlite3.connect('data/demo_html.db');print(c.execute('select qtype,count(*) from questions group by qtype').fetchall())"` |

---

## 10. 真实站点上的工程要点

- **先看接口**：浏览器 DevTools 里若有 JSON 列表/详情接口，优先 `mode: json`，比解析 HTML 稳定一个数量级。
- **限速**：全局 `DOWNLOAD_DELAY=0.8` + AUTOTHROTTLE 只是底线；每个 profile 的 `settings` 里按站点再调，`429/403` 已进 `RETRY_HTTP_CODES`。
- **登录态**：profile 的 `headers` / `cookies` 直接透传给每个 `Request`；需要滑块/验证码时人工过一次再把 cookie 写进 profile。
- **图片与公式**：`stem_html` 保留原始 HTML，`images` 自动绝对化 URL（`response.urljoin`）；需要落地图片时再加 `ImagesPipeline`，MathML/LaTeX 建议存 `stem_html` 自己渲染。
- **改版兜底**：`scrapling` 已装，站点改结构时可在 `extract.py` 里把 `selector.css(...)` 换成自适应选择器，profile 里只需标 `"adaptive": true`。
- **去重边界**：`source` 参与 qid，不同来源的同题视为不同记录；若想跨站合并，把多个 profile 的 `source` 设成同一个值即可。
