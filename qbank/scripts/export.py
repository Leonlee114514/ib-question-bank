"""Export the SQLite question ledger to CSV or JSONL for downstream use.

    python scripts/export.py --db data/demo_html.db --out data/demo_html.csv
    python scripts/export.py --db data/demo_html.db --format jsonl --out data/export.jsonl
    python scripts/export.py --db data/demo_html.db --subject 数据结构

CSV is RFC 4180 (utf-8-sig so Excel opens CJK correctly) with a formula-
injection guard: any cell starting with = + - @ is prefixed with a single
quote. JSON-list columns (options/images/tags) are flattened for readability.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sqlite3
import sys
from pathlib import Path

FIELDS = (
    "qid", "source_id", "source", "source_url", "subject", "qtype", "stem",
    "options", "answer", "explanation", "images", "tags", "crawled_at",
)
_LIST_FIELDS = {"options", "images", "tags"}
# normalize_options() already writes "A. 正确" into the ledger; the exporter
# must NOT label an option that already carries one (that produced "A. A. 正确").
_LABELED_RE = re.compile(r"^\s*(?:[A-Z]|\d+)\s*[.、．:：]")


def _flatten(value, field: str) -> str:
    if value is None or value == "":
        return ""
    if field in _LIST_FIELDS:
        try:
            seq = json.loads(value) if isinstance(value, str) else list(value)
        except (ValueError, TypeError):
            seq = [value]
        if field == "options":
            letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
            parts = []
            for i, v in enumerate(seq):
                s = str(v)
                # Only add a label when the stored option has none.
                parts.append(s if _LABELED_RE.match(s)
                             else (f"{letters[i]}. {s}" if i < len(letters)
                                   else f"{i+1}. {s}"))
            return " | ".join(parts)
        return " | ".join(str(v) for v in seq)
    return str(value)


def _guard(v: str) -> str:
    """Prefix a leading = + - @ (or tab/CR) so spreadsheets never execute it."""
    if v and v[0] in "=+-@\t\r":
        return "'" + v
    return v


def rows(db_path: str, subject: str | None, source: str | None) -> list[dict]:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    sql = f"SELECT {','.join(FIELDS)} FROM questions"
    where, args = [], []
    if subject:
        where.append("subject = ?")
        args.append(subject)
    if source:
        where.append("source = ?")
        args.append(source)
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY source, subject, source_id, qid"
    out = []
    for r in conn.execute(sql, args):
        d = dict(r)
        for f in FIELDS:
            d[f] = _flatten(d.get(f), f)
        out.append(d)
    conn.close()
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Export qbank SQLite ledger")
    ap.add_argument("--db", default="data/questions.db", help="SQLite ledger path")
    ap.add_argument("--out", default="", help="Output file (default: <db>.csv/.jsonl)")
    ap.add_argument("--format", choices=("csv", "jsonl"), default="csv")
    ap.add_argument("--subject", default=None, help="Filter by subject")
    ap.add_argument("--source", default=None, help="Filter by source")
    a = ap.parse_args(argv)

    db = Path(a.db)
    if not db.exists():
        print(f"[export] DB not found: {db}", file=sys.stderr)
        return 2
    data = rows(str(db), a.subject, a.source)
    out = Path(a.out) if a.out else db.with_suffix("." + a.format)
    out.parent.mkdir(parents=True, exist_ok=True)

    if a.format == "csv":
        with out.open("w", encoding="utf-8-sig", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=FIELDS, extrasaction="ignore")
            w.writeheader()
            for d in data:
                w.writerow({k: _guard(v) for k, v in d.items()})
    else:
        with out.open("w", encoding="utf-8") as fh:
            for d in data:
                fh.write(json.dumps(d, ensure_ascii=False) + "\n")

    print(f"[export] {len(data)} rows -> {out} ({a.format})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
