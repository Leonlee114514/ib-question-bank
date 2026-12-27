# IB 商管 SL 题库 · Business Management Explorer

面向 IB Business Management **Standard Level (SL)** 的离线分主题题库。题目、评分标准页面和原始 PDF 都在本文件夹内，断网可用。

## 打开方式

- 从总入口 [index.html](../index.html) 点击最上方的 **商管 Business Management · SL** 卡片。
- 或直接双击本文件夹的 [IB_BM_EXPLORER_V2.html](IB_BM_EXPLORER_V2.html)。

## 已实现功能

- 按用户提供的 2022 牛津教材目录（ISBN 9781382016834）组织：Unit 1–5、37 个大小标题；其中 26 个 SL 小节可选择，11 个 HL-only 小节标为不可选。
- **整章选择**：点击 Unit 复选框或单元名称，如 Unit 4 会选中 4.1、4.2、4.4、4.5。
- **单小节选择**：如只选 4.1 Introduction to marketing。
- **跨章节范围**：在左侧选择起点和终点，例如 3.2 → 4.1；会自动选中 3.2、3.3、3.4、3.5、3.7、3.8、4.1，并跳过 HL-only 的 3.6、3.9。
- 题组按年份、考季、Paper、题号、标签显示；可按最新/最早/题号排序。
- 题干和评分标准关键词搜索（例如 `break-even`、`Maslow`、`liquidity`）。
- 点开题组后，左侧为**原卷页面**，右侧为**对应评分标准页面**，可点击放大，也可打开原始 PDF。
- 提供「并排对照 / 只看题目 / 只看评分标准」显示模式。
- 「整卷资料库」收录 185 份 PDF，可按试卷、评分标准、案例/考前材料筛选。
- 支持浅色/深色主题、已做题目标记（仅存于当前浏览器 localStorage）。

## 数据概况

| 项目 | 数量 |
|---|---:|
| 英文 SL 相关 PDF | 185 |
| 原始试卷 PDF | 76 |
| 原始评分标准 PDF | 76 |
| Paper 1 共用案例资料 | 30 |
| 考前材料 | 3 |
| 可用题组（2010–2025） | 403 |
| 有评分标准的题组 | 403 |
| 涉及的试卷（有评分标准） | 75 套 |
| 渲染的原卷/评分标准页面 | 1,373 张 WebP（约 130 MB） |

说明：76 份试卷中有 1 份为 2023 May「More Papers M23」加卷、未匹配到评分标准，因此不进入题组浏览，但保留在整卷资料库；另有 1 份孤立的 2025 November Paper 2 TZ1 SL 评分标准，同样保留在资料库。

## 数据来源

- 原始试卷、评分标准、案例与考前材料：**IBDocs.re** 公开存档  
  <https://ibdocs.re/past-papers-by-subject/business-management>
- 用户提到的 `ibdocuments.com` 在本机环境中无法解析域名；`ibdocs.re` 当前可访问的商管存档年份为 **2010–2025**（不是更早的 1991 年起）。因此本库包含当前公开存档的英文 SL 相关资料及更新到 2025 年的卷子。
- 原始 PDF 原样保存在 `source/pdfs/`；下载时逐个核对了 IBDocs 返回的文件大小。网页来源元数据保存在 `source/documents.json`。

## 题组如何切分、归类

- 按每份试卷顶层的题号切分为「题组」（如 Paper 2 的 Q1 可含 (a)–(e) 多个小问；新 2024 起 Paper 1 的每个短题为独立题组）。评分标准按题号对齐，原始页面保留。
- 标签是**自动推断的复习索引，不是 IB 官方分类**。分类参考 2022 教材目录并由本地加权术语规则生成；个别综合论述题可能包含其他相关章节，或存在不准确之处。
- 可在数据中查看每个题组的 `confidence` 与 `rationale`；页面也会显示自动归类置信度。
- 题目标签采用“匹配任一已选 SL 知识点”的方式合并结果；同一题组可同时属于多个单元/小节。

## 目录

```text
IB-Qbank-BusinessManagementSL/
├─ IB_BM_EXPLORER_V2.html      # 题库界面
├─ assets/
│  ├─ explorer.css / explorer.js
│  └─ pages/<doc-id>/pNNNN.webp # 题组与评分标准页面图
├─ data/
│  ├─ qbank-data.js             # 离线题库数据（页面直接加载）
│  ├─ qbank-data.json           # 同内容 JSON
│  └─ segmented.json            # 切分后的原始抽取文本（调试）
├─ source/
│  ├─ pdfs/                     # 185 份原始 PDF
│  ├─ metadata/                 # 每个文件的来源页面元数据
│  └─ documents.json
└─ README.md
```

## 版权与用途

历年试卷、评分标准及案例版权归 IB 或原作者所有；本项目只是个人学习用的本地索引与浏览界面，不用于商业用途。若需公开再分发，请先确认相关版权与许可。
