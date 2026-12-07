"""Pipelines: validate -> normalize -> idempotent SQLite ledger.

Order is set in settings.py (300 validation, 400 ledger). The ledger uses
`INSERT OR IGNORE` on a sha1 qid, which makes every crawl replay idempotent:
re-running after an interruption / selector change never produces duplicates.
"""
from __future__ import annotations

import datetime
import json
import logging
import sqlite3
from pathlib import Path

from itemadapter import ItemAdapter
from scrapy.exceptions import DropItem

from .normalizers import (
    clean_text,
    detect_qtype,
    html_to_text,
    make_qid,
    normalize_answer,
    normalize_options,
)

# Scrapy 2.14+ deprecates a *required* `spider` argument on pipeline hooks and
# will stop passing it (see utils/deprecate.py:argument_is_required). An
# OPTIONAL param + a module logger keeps these hooks working on old AND new
# Scrapy, with zero deprecation warnings.
logger = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS questions (
  qid          TEXT PRIMARY KEY,
  source_id    TEXT,
  source       TEXT,
  source_url   TEXT,
  subject      TEXT,
  qtype        TEXT,
  stem         TEXT NOT NULL,
  stem_html    TEXT,
  options      TEXT,          -- JSON array
  answer       TEXT,
  explanation  TEXT,
  images       TEXT,          -- JSON array
  tags         TEXT,          -- JSON array
  raw_html     TEXT,
  crawled_at   TEXT
);
CREATE INDEX IF NOT EXISTS idx_source        ON questions(source);
CREATE INDEX IF NOT EXISTS idx_source_subject ON questions(source, subject);
CREATE INDEX IF NOT EXISTS idx_qtype          ON questions(qtype);
"""

ALL_FIELDS = (
    "qid", "source_id", "source", "source_url", "subject", "qtype", "stem",
    "stem_html", "options", "answer", "explanation", "images", "tags",
    "raw_html", "crawled_at",
)


class NormalizePipeline:
    """Fill derived fields; drop records whose stem is empty.

    Runs before the ledger so `qid` is always present and stable.
    """
    def __init__(self) -> None:
        self.dropped = 0

    def process_item(self, item, spider=None):
        d = ItemAdapter(item).asdict()
        source = clean_text(d.get("source"))

        stem = clean_text(d.get("stem"))
        if not stem and d.get("stem_html"):
            stem = html_to_text(d["stem_html"])
        if not stem:
            self.dropped += 1
            logger.warning(
                "[qbank] drop empty-stem item from %s (total dropped=%d)",
                d.get("source_url", "?"), self.dropped,
            )
            raise DropItem("empty stem")

        options = normalize_options(d.get("options"))
        answer = normalize_answer(d.get("answer"), options)
        qtype = clean_text(d.get("qtype")) or detect_qtype(stem, options, answer)
        stem_html = d.get("stem_html") or ""

        images = d.get("images") or []
        if isinstance(images, str):
            images = [images]
        tags = d.get("tags") or []
        if isinstance(tags, str):
            tags = [tags]

        payload = {
            "qid": clean_text(d.get("qid")) or make_qid(stem, options, source),
            "source_id": clean_text(d.get("source_id")),
            "source": source,
            "source_url": clean_text(d.get("source_url")),
            "subject": clean_text(d.get("subject")),
            "qtype": qtype,
            "stem": stem,
            "stem_html": stem_html if isinstance(stem_html, str) else str(stem_html),
            "options": options,
            "answer": answer,
            "explanation": clean_text(d.get("explanation")),
            "images": [clean_text(u) for u in images if clean_text(u)],
            "tags": [clean_text(t) for t in tags if clean_text(t)],
            "raw_html": d.get("raw_html") or "",
            "crawled_at": clean_text(d.get("crawled_at"))
            or datetime.datetime.now().isoformat(timespec="seconds"),
        }
        for k, v in payload.items():
            item[k] = v
        return item

    def close_spider(self, spider=None):
        logger.info("[qbank] normalize dropped=%d", self.dropped)


class LedgerPipeline:
    """SQLite ledger. One row per qid, forever. Safe to run 100 times."""
    def __init__(self, db_path: str, store_raw: bool = True) -> None:
        self.db_path = db_path
        self.store_raw = store_raw
        self.conn: sqlite3.Connection | None = None
        self.seen = 0
        self.inserted = 0

    @classmethod
    def from_crawler(cls, crawler):
        obj = cls(
            db_path=crawler.settings.get("QBANK_DB", "data/questions.db"),
            store_raw=crawler.settings.getbool("QBANK_STORE_RAW", True),
        )
        return obj

    def open_spider(self, spider=None):
        path = Path(self.db_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(path))
        self.conn.executescript(SCHEMA)
        self.conn.commit()
        logger.info("[qbank] ledger open: %s", path)

    def close_spider(self, spider=None):
        if self.conn is None:
            return
        total = self.conn.execute("SELECT COUNT(*) FROM questions").fetchone()[0]
        self.conn.close()
        logger.info(
            "[qbank] ledger: seen=%d inserted=%d duplicates=%d total_rows=%d",
            self.seen, self.inserted, self.seen - self.inserted, total,
        )

    def process_item(self, item, spider=None):
        d = ItemAdapter(item).asdict()
        self.seen += 1
        cur = self.conn.execute(
            "INSERT OR IGNORE INTO questions (qid,source_id,source,source_url,"
            "subject,qtype,stem,stem_html,options,answer,explanation,images,tags,"
            "raw_html,crawled_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            tuple(self._encode(k, d.get(k)) for k in ALL_FIELDS),
        )
        self.conn.commit()
        if cur.rowcount:
            self.inserted += 1
        return item

    def _encode(self, key: str, value):
        if key == "options" or key == "images" or key == "tags":
            return json.dumps(value or [], ensure_ascii=False)
        if key == "raw_html" and not self.store_raw:
            return ""
        return value if value is not None else ""
