"""生物版卷级配对：直接由 PDF_MANIFEST.csv 生成 VOLUME_ANSWERS.csv / VOLUMES.csv。

化学项目的 VOLUME_ANSWERS.csv 来自旧 v1 文本管线（text_to_questions.py →
QUESTIONS.csv → pair_questions.py）。生物项目没有也不建旧管线（PLAYBOOK M1：
先证伪——V2 只需「题卷 ↔ 答案卷」的文件级映射，逐题答案由
build_volume_letters.py / rebuild_structured_answer_blocks.py 从答案卷 PDF
独立重解析），所以这里直接从 manifest 的 URL 目录配对。

配对键 = canon(url)：目录树归一化 + basename 去 markscheme/MS 后缀。
（与 pair_questions.py 同款规则，实测化学 226 套 0 歧义。）

输出：
  data/VOLUMES.csv          卷级配对清单
  data/VOLUME_ANSWERS.csv   一行一卷（answer_full_text 留空——V2 只用它取
                            question_file -> answer_file 的映射；全文没人读）
"""
from __future__ import annotations

import csv
import re
import sys
from collections import defaultdict
from pathlib import Path
from urllib.parse import unquote

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"

MS_WORDS = re.compile(r"(?:marks?\s*scheme|_?ms\b|answer\s*key|_M\b|answers?)", re.I)
NOISE_DIR = re.compile(r"[^a-z0-9]+")


def canon(url: str) -> str:
    u = unquote(url).split("?")[0]
    parts = u.rsplit("/", 1)
    d = parts[0].rstrip("/") if len(parts) > 1 else ""
    b = parts[-1]
    b = re.sub(r"\.(pdf|zip)$", "", b, flags=re.I)
    b = MS_WORDS.sub("", b).lower()
    b = NOISE_DIR.sub("", b)
    d = NOISE_DIR.sub("", d.lower())
    return d + "/" + b


def session(url: str) -> str:
    u = unquote(url)
    y = re.search(r"/(\d{4})\s*Examination\s*Session", u, re.I)
    s = re.search(r"/(May|November|More\s*Papers)\s*((?:M|N)?\d{2,4})", u, re.I)
    year = y.group(1) if y else ""
    label = (s.group(1)[:1].upper() + s.group(2)) if s else ""
    return year + ("/" + label if label else "")


def is_ms(name: str) -> bool:
    return bool(re.search(r"marks?\s*scheme|answers?\b|\bMS\b|_M\b", name, re.I))


def main() -> int:
    man = list(csv.DictReader((DATA / "PDF_MANIFEST.csv").open(
        encoding="utf-8-sig", newline="")))
    qp: dict[str, list[dict]] = defaultdict(list)
    ms: dict[str, list[dict]] = defaultdict(list)
    for r in man:
        if r["kind"] != "pdf":
            continue
        # ibdocs 的 <title> 长名字被截断成 "…"，is_ms(name) 会漏判
        # （实测 99 份 markscheme 只认出 14 份）；改用 URL 直链文件名判定。
        url_base = unquote(r["url"]).split("/")[-1]
        (ms if is_ms(url_base) else qp)[canon(r["url"])].append(r)

    paired = sorted(k for k in qp if k in ms)
    # 一对多/多对一必须可见：同一 canon 下多个 QP（如多语种译本）各自合法，
    # 但 MS 多份时才歧义——报告出来人工看。
    ambig = [k for k in paired if len(ms[k]) > 1]
    print("canon keys: qp=%d ms=%d paired=%d (ambiguous_ms=%d)"
          % (len(qp), len(ms), len(paired), len(ambig)))
    for k in ambig[:10]:
        print("  AMBIG:", k, "->", [r["name"] for r in ms[k]])

    volumes, volans = [], []
    for k in paired:
        m = ms[k][0]
        for q in qp[k]:  # 多语种 QP 共享同一份 MS
            volumes.append({
                "volume_key": k, "pair_method": "exact_url",
                "session": session(q["url"]), "source": q["source"],
                "question_file": q["filename"], "answer_file": m["filename"],
                "question_url": q["url"], "answer_url": m["url"],
            })
            volans.append({
                "volume_key": k, "pair_method": "exact_url",
                "session": session(q["url"]), "source": q["source"],
                "question_file": q["filename"], "answer_file": m["filename"],
                "answer_doc_type": "markscheme",
                "answer_qnum_count": "", "answer_qnums": "",
                "answer_char_count": "", "answer_full_text": "",
            })

    # 未被配对的卷也要可见（供后续排查）
    lone_qp = sorted(k for k in qp if k not in ms)
    lone_ms = sorted(k for k in ms if k not in qp)
    print("lone question papers: %d  lone markschemes: %d" % (len(lone_qp), len(lone_ms)))
    for k in lone_qp[:10]:
        print("  QP-only:", qp[k][0]["name"])

    for path, fields, rows in (
        (DATA / "VOLUMES.csv",
         ["volume_key", "pair_method", "session", "source",
          "question_file", "answer_file", "question_url", "answer_url"], volumes),
        (DATA / "VOLUME_ANSWERS.csv",
         ["volume_key", "pair_method", "session", "source",
          "question_file", "answer_file", "answer_doc_type",
          "answer_qnum_count", "answer_qnums", "answer_char_count",
          "answer_full_text"], volans),
    ):
        with path.open("w", encoding="utf-8-sig", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=fields)
            w.writeheader()
            w.writerows(rows)
        print("WROTE %s (%d rows)" % (path.name, len(rows)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
