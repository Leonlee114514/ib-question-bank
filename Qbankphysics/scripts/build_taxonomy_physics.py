"""从官方《Physics guide (first assessment 2025)》提取受控知识点词表。

考纲 = 5 大主题 (A-E) × 32 个 subtopic (A.1 Kinematics … E.5 Fusion and stars)。
每个 subtopic 下的 Guiding questions + Understandings bullets 作为描述。
输出 data/TOPIC_TAXONOMY.csv，列与生物/化学版完全一致：
  code,strand,level,title,description,doc_text

用法：
  .venv/Scripts/python.exe scripts/build_taxonomy_physics.py
"""
from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

import pdfplumber

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[1]
GUIDE = ROOT / "data" / "IB_PHYSICS_GUIDE_2025.pdf"
OUT = ROOT / "data" / "TOPIC_TAXONOMY.csv"

STRANDS = {
    "A": "Space, time and motion",
    "B": "The particulate nature of matter",
    "C": "Wave behaviour",
    "D": "Fields",
    "E": "Nuclear and quantum physics",
}
THEME_RX = re.compile(r"^([A-E])\.\s+([A-Z].*)$")          # A. Space, time and motion
SUB_RX = re.compile(r"^([A-E])\.(\d+)\s+(.+?)\s*$")          # A.1 Kinematics
NOISE_RX = re.compile(
    r"^(Syllabus content|Syllabus|Understandings|Guiding questions|Linking questions|"
    r"Guidance|Additional higher level|Standard level and higher level:.*|"
    r"Students should understand:|The following examples|Physics guide|"
    r"\d+\s+Physics guide|Physics guide\s+\d+|NOS:.*)$")


def iter_lines():
    with pdfplumber.open(str(GUIDE)) as pdf:
        for p in pdf.pages:
            for ln in (p.extract_text() or "").splitlines():
                ln = re.sub(r"\s+", " ", ln).strip()
                if ln and not NOISE_RX.match(ln):
                    yield ln


def main() -> int:
    lines = list(iter_lines())
    # 正文起点：第一次出现 "A. Space, time and motion" 紧接 "A.1 Kinematics"
    start = 0
    for i in range(len(lines) - 1):
        if THEME_RX.match(lines[i]) and SUB_RX.match(lines[i + 1]):
            start = i + 1
            break
    lines = lines[start:]

    rows: list[dict] = []
    i = 0
    n = len(lines)
    while i < n:
        m = SUB_RX.match(lines[i])
        if not m:
            i += 1
            continue
        letter, num, title = m.group(1), m.group(2), m.group(3)
        code = "%s.%s" % (letter, num)
        strand = STRANDS.get(letter, "")
        desc_parts: list[str] = []
        i += 1
        while i < n:
            l2 = lines[i]
            if SUB_RX.match(l2) or THEME_RX.match(l2):
                break
            # 描述：bullet / 问句 / h2 续行
            if (l2.startswith(("•", "◦", "·")) or l2.endswith("?")
                    or re.match(r"^[a-z]", l2)):
                t = l2.lstrip("•◦· ").strip()
                if t and t not in desc_parts:
                    desc_parts.append(t)
                    if len(desc_parts) >= 14:
                        break
            i += 1
        desc = " ".join(desc_parts).strip()
        rows.append({
            "code": code, "strand": strand, "level": "2",
            "title": title, "description": desc,
            "doc_text": "%s — %s. %s" % (code, title, desc),
        })

    # 去重（同编号留描述最全的那条）
    best = {}
    for r in rows:
        k = r["code"]
        if k not in best or len(r["doc_text"]) > len(best[k]["doc_text"]):
            best[k] = r
    rows = [best[k] for k in sorted(best)]
    empties = [r["code"] for r in rows if not r["description"]]
    print("subtopics=%d empty_desc=%s" % (len(rows), empties or "none"))

    with OUT.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["code", "strand", "level", "title",
                                           "description", "doc_text"])
        w.writeheader()
        w.writerows(rows)
    print("WROTE %s (%d rows)" % (OUT.name, len(rows)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
