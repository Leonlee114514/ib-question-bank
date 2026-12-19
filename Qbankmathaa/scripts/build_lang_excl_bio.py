"""从 manifest 生成 EXCLUDED_NON_ENGLISH.csv（非英语官方译本名单）。

对应化学项目的 m03570 决策：es/fr/de 译本与英语卷同题异译，数据层保留但打
language=non-en 标，消费侧过滤。本脚本只按文件名/URL 语言标记识别：
  [German] / _German / German / Spanish / (Spanish) / French / _French

判定宁可保守：只有显式语言标记才进名单，避免误伤英语卷。
"""
from __future__ import annotations

import csv
import re
import sys
from pathlib import Path
from urllib.parse import unquote

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"

LANG_RX = [
    ("de", re.compile(r"\[german\]|_german| german\b", re.I)),
    ("es", re.compile(r"\[spanish\]|\(spanish\)|_spanish| spanish\b", re.I)),
    ("fr", re.compile(r"\[french\]|\(french\)|_french| french\b", re.I)),
]


def main() -> int:
    man = list(csv.DictReader((DATA / "PDF_MANIFEST.csv").open(
        encoding="utf-8-sig", newline="")))
    rows = []
    for r in man:
        hay = unquote(r["name"] + " " + r["url"])
        lang = ""
        for code, rx in LANG_RX:
            if rx.search(hay):
                lang = code
                break
        if lang:
            rows.append({
                "filename": r["filename"], "lang": lang, "source": r["source"],
                "url": r["url"], "question_rows": "",
                "note": "official translation of the English paper in the same exam folder",
            })
    out = DATA / "EXCLUDED_NON_ENGLISH.csv"
    with out.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["filename", "lang", "source", "url",
                                           "question_rows", "note"])
        w.writeheader()
        w.writerows(rows)
    from collections import Counter
    print("non-en files:", len(rows), dict(Counter(r["lang"] for r in rows)))
    print("WROTE", out.name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
