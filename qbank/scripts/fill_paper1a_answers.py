"""补 140 条 Paper 1A 选择题的字母答案（m02980）。

背景
----
explorer 的「答案形态」facet 在 m02874 改为按 payload 自身事实推导后，
仍有 140 条 `none`。这 140 条不是真的没有答案，而是：

  * 4 份 Paper 1A 题卷从未进过 data/PAIRS.csv（pair_questions.py 只认
    data/QUESTIONS.csv 的行，而这 4 份是 V2 直接切分的卷，没有 QUESTIONS.csv 行）；
  * 它们的答案在标记卷的答案表里，从来没人读过。

  file                                                  q    来源
  Chemistry paper 1A TZ1 HL_658d3f50.pdf                40   markscheme_96c379f8 p3（NN. X 文本网格）
  Chemistry paper 1A TZ1 SL_77be2060.pdf                30   markscheme_656a0fd2 p3
  ib-chemistry-Paper1A-Structure-1-full-section_*       40   讲义 p12 'Mark scheme — Section A'（坐标取列）
  ib-chemistry-Paper1A-Structure-1.2-to-1-3_*           30   讲义 p10 同节

做法
----
只往 data/PAIRS.csv / PAIRS.jsonl / PAIRS.db 追加 (question_file, qnum)
-> answer_text=字母, answer_type='mcq_letter', pair_method='answer_table'，
然后照原来的链路重跑 build_qbank_v2 -> classify_v2 -> build_explorer_v2，
`answer` 列有值 -> classify 的 answer_letter 有值 -> explorer 的 dans 有值。

用法：
  .venv/Scripts/python.exe scripts/fill_paper1a_answers.py --dry-run
  .venv/Scripts/python.exe scripts/fill_paper1a_answers.py
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sqlite3
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import pdfplumber

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

PAIRS_CSV = DATA / "PAIRS.csv"
PAIRS_JSONL = DATA / "PAIRS.jsonl"
PAIRS_DB = DATA / "PAIRS.db"

# 题卷 -> 答案来源
#   text  : 答案表是纯文本 "NN. X" 网格（pdfplumber extract_text + 正则）
#   coord : 答案表是 Q|Ans|Reasoning 三列（按 x0 取列，题号行与答字母行 top 差 ~1）
JOBS = [
    {
        "question_file": "Chemistry paper 1A TZ1 HL_658d3f50.pdf",
        "answer_file": "Chemistry paper 1A TZ1 HL markscheme_96c379f8.pdf",
        "answer_path": DATA / "pdfs" / "ibdocs" / "Chemistry paper 1A TZ1 HL markscheme_96c379f8.pdf",
        "mode": "text",
        "source": "ibdocs",
        "session": "2026/2026",
        "volume_key": "answer_table/chemistrypaper1atz1hl",
        "expect": 40,
    },
    {
        "question_file": "Chemistry paper 1A TZ1 SL_77be2060.pdf",
        "answer_file": "Chemistry paper 1A TZ1 SL markscheme_656a0fd2.pdf",
        "answer_path": DATA / "pdfs" / "ibdocs" / "Chemistry paper 1A TZ1 SL markscheme_656a0fd2.pdf",
        "mode": "text",
        "source": "ibdocs",
        "session": "2026/2026",
        "volume_key": "answer_table/chemistrypaper1atz1sl",
        "expect": 30,
    },
    {
        "question_file": "ib-chemistry-Paper1A-Structure-1-full-section_2235f3ad.pdf",
        "answer_file": "ib-chemistry-Paper1A-Structure-1-full-section_2235f3ad.pdf",
        "answer_path": DATA / "pdfs" / "iblaurel" / "ib-chemistry-Paper1A-Structure-1-full-section_2235f3ad.pdf",
        "mode": "coord",
        "pages": (12, 19),
        "source": "iblaurel",
        "session": "",
        "volume_key": "answer_table/iblaurel-paper1a-full-section",
        "expect": 40,
    },
    {
        "question_file": "ib-chemistry-Paper1A-Structure-1.2-to-1-3_2d58c34d.pdf",
        "answer_file": "ib-chemistry-Paper1A-Structure-1.2-to-1-3_2d58c34d.pdf",
        "answer_path": DATA / "pdfs" / "iblaurel" / "ib-chemistry-Paper1A-Structure-1.2-to-1-3_2d58c34d.pdf",
        "mode": "coord",
        "pages": (10, 14),
        "source": "iblaurel",
        "session": "",
        "volume_key": "answer_table/iblaurel-paper1a-1.2-to-1.3",
        "expect": 30,
    },
]

NN_X = re.compile(r"(\d{1,2})\.\s+([A-D])\b")
QCOL = (52.0, 62.0)
ACOL = (96.0, 110.0)
ROW_TOL = 6.0


def extract_text_table(pdf: Path) -> dict[int, str]:
    """答案表是纯文本 NN. X 网格：全文正则，首现优先。"""
    out: dict[int, str] = {}
    with pdfplumber.open(str(pdf)) as doc:
        for pg in doc.pages:
            for m in NN_X.finditer(pg.extract_text() or ""):
                q, a = int(m.group(1)), m.group(2)
                if 1 <= q <= 60 and q not in out:
                    out[q] = a
    return out


def extract_coord_table(pdf: Path, pages: tuple[int, int]) -> dict[int, str]:
    """答案表是 Q | Ans | Reasoning 三列：题号列 x0≈56、答案列 x0≈102。

    不能靠 extract_tables()：它只返回表头一行。也不能靠纯文本正则：
    三列被 pdftotext 拉平成 "1 C Count atoms per formula unit ..."，而
    Reasoning 列里也散落裸字母 A-D，必须按 x0 窄带取。
    """
    out: dict[int, str] = {}
    lo, hi = pages
    with pdfplumber.open(str(pdf)) as doc:
        for pno in range(lo, min(hi, len(doc.pages)) + 1):
            ws = doc.pages[pno - 1].extract_words(extra_attrs=["size"])
            qs = [w for w in ws if QCOL[0] <= w["x0"] <= QCOL[1]
                  and re.fullmatch(r"\d{1,2}", w["text"])]
            for qw in qs:
                q = int(qw["text"])
                if q in out:
                    continue
                cand = [w for w in ws if ACOL[0] <= w["x0"] <= ACOL[1]
                        and re.fullmatch(r"[A-D]", w["text"])
                        and abs(w["top"] - qw["top"]) <= ROW_TOL]
                if cand:
                    out[q] = cand[0]["text"]
    return out


def read_csv(p: Path) -> tuple[list[str], list[dict]]:
    with open(p, encoding="utf-8-sig", newline="") as fh:
        rd = csv.DictReader(fh)
        return list(rd.fieldnames or []), list(rd)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    fields, pairs = read_csv(PAIRS_CSV)
    have = {(r["question_file"], str(r["qnum"])) for r in pairs}
    next_id = 1 + max(int(r["pair_id"][1:]) for r in pairs if r["pair_id"].startswith("P"))

    new_rows: list[dict] = []
    for job in JOBS:
        if not job["answer_path"].exists():
            print("MISSING answer pdf:", job["answer_path"])
            continue
        keys = (extract_text_table(job["answer_path"]) if job["mode"] == "text"
                else extract_coord_table(job["answer_path"], job["pages"]))
        want = job["expect"]
        missing = [q for q in range(1, want + 1) if q not in keys]
        print("%-58s %s parsed=%d want=%d missing=%s"
              % (job["question_file"], job["mode"], len(keys), want,
                 missing if missing else "[]"))
        if missing:
            raise SystemExit("answer table incomplete for %s" % job["question_file"])
        for q in range(1, want + 1):
            if (job["question_file"], str(q)) in have:
                continue
            new_rows.append({
                "pair_id": "P%06d" % next_id,
                "confidence": "high",
                "pair_method": "answer_table",
                "answer_type": "mcq_letter",
                "quality_flag": "",
                "source": job["source"],
                "session": job["session"],
                "volume_key": job["volume_key"],
                "qnum": str(q),
                "question_file": job["question_file"],
                "question_doc_type": "question_paper",
                "question_page": "",
                "question_text": "",
                "answer_file": job["answer_file"],
                "answer_doc_type": "mcq_answer_key",
                "answer_text": keys[q],
                "n_marks": "1",
                "n_subparts": "0",
                "n_question_lines": "0",
                "n_answer_lines": "1",
            })
            next_id += 1

    print("new pair rows: %d (existing pairs %d)" % (len(new_rows), len(pairs)))
    if a.dry_run:
        print("DRY-RUN: nothing written")
        return

    # ---- PAIRS.csv（utf-8-sig，与 pair_questions.py 同口径） ----
    with open(PAIRS_CSV, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, lineterminator="\r\n")
        w.writeheader()
        for r in pairs:
            w.writerow(r)
        for r in new_rows:
            w.writerow(r)

    # ---- PAIRS.jsonl ----
    with open(PAIRS_JSONL, "a", encoding="utf-8") as fh:
        for r in new_rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")

    # ---- PAIRS.db ----
    con = sqlite3.connect(PAIRS_DB)
    cols = [c[1] for c in con.execute("pragma table_info(pairs)")]
    sql = "INSERT INTO pairs (%s) VALUES (%s)" % (
        ",".join(cols), ",".join("?" * len(cols)))
    con.executemany(sql, [tuple(r.get(c, "") for c in cols) for r in new_rows])
    con.commit()
    total = con.execute("select count(*) from pairs").fetchone()[0]
    con.close()

    print("WROTE PAIRS.csv / PAIRS.jsonl / PAIRS.db  (+%d -> %d rows)"
          % (len(new_rows), total))


if __name__ == "__main__":
    main()
