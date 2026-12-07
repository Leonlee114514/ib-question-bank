"""从官方《Biology guide (first assessment 2025)》提取受控知识点词表。

对应化学项目的 data/TOPIC_TAXONOMY.csv（153 标签，由 IB_CHEM_GUIDE_2025.txt 提取）。
生物考纲 = 4 主题 × 4 组织层级，topic 形如 ``A1.1 Water``，每个 topic 下挂
若干 ``A1.1.1—理解点`` 编号的 understanding。

输出 data/TOPIC_TAXONOMY.csv，列与化学版完全一致：
  code,strand,level,title,description,doc_text
  - code:   官方编号（A1.1 / A1.1.1）
  - strand: 主题名（Unity and diversity / Form and function /
            Interaction and interdependence / Continuity and change）
  - level:  2 = topic，3 = understanding（与化学版口径一致）
  - doc_text: code — title. description（嵌入用文档）

用法：
  .venv/Scripts/python.exe scripts/build_taxonomy_bio.py
"""
from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

import pdfplumber

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[1]
GUIDE = ROOT / "data" / "IB_BIO_GUIDE_2025.pdf"
OUT = ROOT / "data" / "TOPIC_TAXONOMY.csv"

THEMES = {
    "A": "Unity and diversity",
    "B": "Form and function",
    "C": "Interaction and interdependence",
    "D": "Continuity and change",
}
THEME_LINE_RX = re.compile(
    r"^(Unity and diversity|Form and function|Interaction and interdependence|"
    r"Continuity and change)—")
TOPIC_RX = re.compile(r"^([A-D])(\d)\.(\d)\s+(.+?)\s*$")
UNDER_RX = re.compile(r"^([A-D]\d\.\d\.\d+)—\s*(.+?)\s*$")
# 描述句的常见开头（标题续行以小写字母开头，与描述句区分）
DESC_START_RX = re.compile(
    r"^(Students|Include|Emphasize|Represent|Use|Limit|Note|Apply|Deduce|"
    r"Describe|Explain|State|Outline|Define|Draw|Sketch|Annotate|Calculate|"
    r"NOS:|The |A |An |At |For |Reference|Examples?|Consider|Compare|"
    r"Understanding|Appreciate)")
NOISE_RX = re.compile(r"^(Syllabus|Syllabus content|Biology guide|\d+ Biology guide)$")


def iter_lines():
    # 正文从第 40 页（A1.1 Water 详情页）开始；第 33 页是「Syllabus format」
    # 示例，里面的 A1.1.1 是假数据（"The content statement indicates ..."）。
    with pdfplumber.open(str(GUIDE)) as pdf:
        for pi, p in enumerate(pdf.pages, start=1):
            if pi < 40:
                continue
            for ln in (p.extract_text() or "").splitlines():
                ln = re.sub(r"\s+", " ", ln).strip()
                if ln and not NOISE_RX.match(ln):
                    yield ln


def main() -> int:
    lines = list(iter_lines())
    topics: list[dict] = []
    unders: list[dict] = []
    cur_theme = ""
    i = 0
    n = len(lines)
    while i < n:
        ln = lines[i]
        mt = THEME_LINE_RX.match(ln)
        if mt:
            cur_theme = mt.group(1)
        m = UNDER_RX.match(ln)
        if m:
            code, title = m.group(1), m.group(2)
            desc_parts: list[str] = []
            i += 1
            # 标题续行（小写开头）并入标题，其后收集描述直到下一个编号/主题
            while i < n:
                l2 = lines[i]
                if UNDER_RX.match(l2) or THEME_LINE_RX.match(l2):
                    break
                tm = TOPIC_RX.match(l2)
                if tm and i + 1 < n and THEME_LINE_RX.match(lines[i + 1]):
                    break
                if not desc_parts and title and not title.endswith(".") \
                        and l2[:1].islower():
                    title += " " + l2
                    i += 1
                    continue
                desc_parts.append(l2)
                i += 1
            desc = " ".join(desc_parts).strip()
            unders.append({
                "code": code,
                "strand": THEMES.get(code[0], ""),
                "level": "3",
                "title": title,
                "description": desc,
                "doc_text": "%s — %s. %s" % (code, title, desc),
            })
            continue
        m = TOPIC_RX.match(ln)
        if m and i + 1 < n and THEME_LINE_RX.match(lines[i + 1]):
            code = "%s%s.%s" % (m.group(1), m.group(2), m.group(3))
            title = m.group(4)
            theme = THEME_LINE_RX.match(lines[i + 1]).group(1)
            # 收集 guiding questions 作为描述
            desc_parts = []
            j = i + 2
            while j < n and len(desc_parts) < 12:
                l2 = lines[j]
                if UNDER_RX.match(l2) or (TOPIC_RX.match(l2)
                                          and j + 1 < n
                                          and THEME_LINE_RX.match(lines[j + 1])):
                    break
                if l2.startswith(("•", "·")) or l2.endswith("?"):
                    desc_parts.append(l2.lstrip("•· "))
                j += 1
            desc = " ".join(desc_parts).strip()
            topics.append({
                "code": code, "strand": theme or cur_theme, "level": "2",
                "title": title, "description": desc,
                "doc_text": "%s — %s. %s" % (code, title, desc),
            })
            i += 1
            continue
        i += 1

    # 去重（同一编号可能在 roadmap 与正文各出现一次；只留正文版，即带描述的）
    def dedup(rows):
        best = {}
        for r in rows:
            k = r["code"]
            if k not in best or len(r["doc_text"]) > len(best[k]["doc_text"]):
                best[k] = r
        return [best[k] for k in sorted(best)]

    topics = dedup(topics)
    unders = dedup(unders)
    rows = topics + unders
    print("topics=%d understandings=%d total=%d" % (len(topics), len(unders), len(rows)))
    empties = [r["code"] for r in rows if not r["doc_text"].strip("— .")]
    print("empty doc_text:", empties or "none")

    with OUT.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["code", "strand", "level", "title",
                                           "description", "doc_text"])
        w.writeheader()
        w.writerows(rows)
    print("WROTE %s (%d rows)" % (OUT.name, len(rows)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
