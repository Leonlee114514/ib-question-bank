"""The one schema every source site is normalized into.

Adding a new question-bank site means writing a new profile JSON, never a new
Item. Downstream (SQLite ledger, CSV export, OCR) only ever sees this shape.
"""
from __future__ import annotations

import scrapy


class QuestionItem(scrapy.Item):
    qid = scrapy.Field()          # sha1 prefix of normalized stem+options+source; global PK
    source_id = scrapy.Field()    # site's own id, kept for traceability
    source = scrapy.Field()       # profile name / domain
    source_url = scrapy.Field()
    subject = scrapy.Field()      # 科目 / 分类
    qtype = scrapy.Field()        # single|multiple|judge|blank|essay
    stem = scrapy.Field()         # 题干纯文本
    stem_html = scrapy.Field()    # 题干原始 HTML（保留上下标 / MathJax / <img> 公式）
    options = scrapy.Field()      # list[str]，形如 ["A. 甲", "B. 乙"]
    answer = scrapy.Field()       # "A" / "ABD" / "对" / 文本
    explanation = scrapy.Field()
    images = scrapy.Field()       # list[str] 绝对 URL
    tags = scrapy.Field()         # list[str]
    raw_html = scrapy.Field()     # 详情页快照，改版后可离线重解析
    crawled_at = scrapy.Field()   # ISO-8601 本地时间
