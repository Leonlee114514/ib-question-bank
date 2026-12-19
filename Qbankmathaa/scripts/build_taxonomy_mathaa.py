"""从官方《Mathematics: analysis and approaches guide》提取受控知识点词表。

考纲 = 5 大主题 (1-5) × 若干 SL/AHL 小节 (SL1.1 … AHL5.x)。
主题名：Number and algebra / Functions / Geometry and trigonometry /
Statistics and probability / Calculus。
每个小节下的 "Content Guidance" 正文与 bullet 作为描述。
输出 data/TOPIC_TAXONOMY.csv，列与生物/化学版完全一致：
  code,strand,level,title,description,doc_text

用法：
  .venv/Scripts/python.exe scripts/build_taxonomy_mathaa.py
"""
from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

import pdfplumber

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[1]
GUIDE = ROOT / "data" / "IB_MATHAA_GUIDE_2025.pdf"
OUT = ROOT / "data" / "TOPIC_TAXONOMY.csv"

STRANDS = {
    1: "Number and algebra",
    2: "Functions",
    3: "Geometry and trigonometry",
    4: "Statistics and probability",
    5: "Calculus",
}
TOPIC_RX = re.compile(r"^Topic\s+(\d+):\s*(.+?)\s*$")
SUB_RX = re.compile(r"^(SL|AHL)\s+(\d+)\.(\d+)\s*$")
NOISE_RX = re.compile(
    r"^(Syllabus content|Syllabus|Content Guidance, clarification and syllabus links|"
    r"Mathematics: analysis and approaches guide|"
    r"\d+\s+Mathematics: analysis and approaches guide|"
    r"Mathematics: analysis and approaches guide\s+\d+)$")


def iter_lines():
    with pdfplumber.open(str(GUIDE)) as pdf:
        for p in pdf.pages:
            for ln in (p.extract_text() or "").splitlines():
                ln = re.sub(r"\s+", " ", ln).strip()
                if ln and not NOISE_RX.match(ln):
                    yield ln


def main() -> int:
    lines = list(iter_lines())
    # 正文起点：Topic 1: Number and algebra 第一次出现
    start = next((i for i, l in enumerate(lines) if TOPIC_RX.match(l)), 0)
    lines = lines[start:]

    rows: list[dict] = []
    i = 0
    n = len(lines)
    cur_topic = 0
    while i < n:
        mt = TOPIC_RX.match(lines[i])
        if mt:
            cur_topic = int(mt.group(1))
            i += 1
            continue
        m = SUB_RX.match(lines[i])
        if not m:
            i += 1
            continue
        level, topic, num = m.group(1), m.group(2), m.group(3)
        code = "%s%s.%s" % (level, topic, num)
        strand = STRANDS.get(int(topic), "")
        desc_parts: list[str] = []
        i += 1
        while i < n:
            l2 = lines[i]
            if SUB_RX.match(l2) or TOPIC_RX.match(l2):
                break
            if (l2.startswith(("•", "◦", "·")) or re.match(r"^[a-z]", l2)
                    or re.match(r"^\d+\.\d", l2)):
                t = l2.lstrip("•◦· ").strip()
                if t and t not in desc_parts:
                    desc_parts.append(t)
                    if len(desc_parts) >= 12:
                        break
            i += 1
        desc = " ".join(desc_parts).strip()
        rows.append({
            "code": code, "strand": strand, "level": "2",
            "title": "Topic %s section %s.%s (%s)" % (topic, topic, num, level),
            "description": desc,
            "doc_text": "%s — Topic %s section %s.%s. %s" % (code, topic, topic, num, desc),
        })

    best = {}
    for r in rows:
        k = r["code"]
        if k not in best or len(r["doc_text"]) > len(best[k]["doc_text"]):
            best[k] = r
    rows = [best[k] for k in sorted(best)]
    empties = [r["code"] for r in rows if not r["description"]]
    print("sections=%d empty_desc=%s" % (len(rows), empties or "none"))

    with OUT.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["code", "strand", "level", "title",
                                           "description", "doc_text"])
        w.writeheader()
        w.writerows(rows)
    print("WROTE %s (%d rows)" % (OUT.name, len(rows)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
