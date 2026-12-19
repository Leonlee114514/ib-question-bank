"""D1: 独立重解析答案卷 PDF，核对 PAIRS.csv / QBANK_V2.csv 里的 MCQ 字母答案。

不复用 pair_questions.py 或 fill_paper1a_answers.py 的任何解析结果，
只读原始 PDF 与库里的 (qnum, answer) 对，逐题比对。

两个来源分两条路径：
  - ibdocs / smashing 的 Paper 1 markscheme: 4 列答案表 "NN. X"
  - iblaurel 讲义的 "Mark scheme — Section A": 三列表 Q | Ans | Reasoning，按 x0 取列

输出 data/v2full/AUDIT_ANSWER_KEY.csv（逐条）+ 控制台汇总。
"""
from __future__ import annotations

import argparse
import collections
import csv
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
V2 = DATA / "v2full"

# 4 列答案表：「1. B」「16. A」，题号后必须紧跟单个 A-D 字母
TXT_ROW = re.compile(r"(?<![\d.])(\d{1,3})\.\s*([A-D])(?![A-Za-z])")

# iblaurel 表格的列带（与 fill_paper1a_answers.py 实测一致）
QCOL = (52.0, 62.0)
ACOL = (96.0, 110.0)
ROW_TOL = 6.0


def rd(name: str) -> list[dict]:
    with (DATA / name).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def resolve(fname: str) -> Path | None:
    for sub in ("ibdocs", "iblaurel", "smashing_science"):
        p = DATA / "pdfs" / sub / fname
        if p.exists():
            return p
    # m-bio: 兜底全子树查找，新增来源目录时不用改这里
    for p in (DATA / "pdfs").rglob(fname):
        return p
    return None


def parse_text_table(pdf_path: Path) -> dict[int, str]:
    """4 列答案表：整页文本正则。"""
    import pdfplumber

    out: dict[int, str] = {}
    with pdfplumber.open(str(pdf_path)) as pdf:
        for pg in pdf.pages:
            for m in TXT_ROW.finditer(pg.extract_text() or ""):
                out.setdefault(int(m.group(1)), m.group(2))
    return out


def parse_coord_table(pdf_path: Path) -> dict[int, str]:
    """三列表格：题号列取 q，答案列同 top 附近取字母。"""
    import pdfplumber

    out: dict[int, str] = {}
    with pdfplumber.open(str(pdf_path)) as pdf:
        for pg in pdf.pages:
            words = pg.extract_words()
            qs, ans = [], []
            for w in words:
                x0, top, t = float(w["x0"]), float(w["top"]), w["text"]
                if QCOL[0] <= x0 <= QCOL[1] and re.fullmatch(r"\d{1,2}", t):
                    qs.append((top, int(t)))
                elif ACOL[0] <= x0 <= ACOL[1] and re.fullmatch(r"[A-D]", t):
                    ans.append((top, t))
            for tq, q in qs:
                best = None
                for ta, a in ans:
                    if abs(ta - tq) <= ROW_TOL:
                        if best is None or abs(ta - tq) < best[0]:
                            best = (abs(ta - tq), a)
                if best and q not in out:
                    out[q] = best[1]
    return out


def main() -> None:
    """生物版 D1 审计：独立重解析答案卷 PDF 的 MCQ 字母，与 QBANK_V2.csv
    里的 mcq_letter 答案逐条对账（不复用 build_volume_letters 的产物，
    只复用同一个 PDF 文本解析函数 parse_text_table）。"""
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(V2 / "AUDIT_ANSWER_KEY.csv"))
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()

    bank = [r for r in rd("v2full/QBANK_V2.csv")
            if (r.get("answer_type") or "") == "mcq_letter"]
    print("mcq_letter rows in bank:", len(bank))

    vols = {}
    for v in rd("VOLUME_ANSWERS.csv"):
        if v.get("question_file") and v.get("answer_file"):
            vols[v["question_file"]] = v["answer_file"]

    rows_out: list[dict] = []
    verdict_count: collections.Counter = collections.Counter()
    cache: dict[str, dict[int, str]] = {}
    for r in sorted(bank, key=lambda x: (x["file"], int(x["qnum"]))):
        af = vols.get(r["file"], "")
        pdf = resolve(af) if af else None
        if pdf is None:
            verdict_count["NO_PDF"] += 1
            rows_out.append({"qid": r["qid"], "question_file": r["file"],
                             "qnum": r["qnum"], "answer_file": af,
                             "answer_text": r["answer"], "reparsed": "",
                             "verdict": "NO_PDF", "parse_method": ""})
            continue
        if af not in cache:
            cache[af] = parse_text_table(pdf)
        got = cache[af]
        q = int(r["qnum"])
        want = r["answer"].strip().upper()
        have = got.get(q, "")
        verdict = "MATCH" if have == want else ("NOT_FOUND" if not have else "MISMATCH")
        verdict_count[verdict] += 1
        rows_out.append({"qid": r["qid"], "question_file": r["file"],
                         "qnum": r["qnum"], "answer_file": af,
                         "answer_text": r["answer"], "reparsed": have,
                         "verdict": verdict, "parse_method": "text_table"})

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    fields = ["qid", "question_file", "qnum", "answer_file", "answer_text",
              "reparsed", "verdict", "parse_method"]
    with out.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\r\n")
        w.writeheader()
        for r in sorted(rows_out, key=lambda x: (x["verdict"], x["answer_file"], int(x["qnum"]))):
            w.writerow({k: r.get(k, "") for k in fields})

    print("verdicts:", dict(verdict_count))
    print("wrote", out)
    for v in ("MISMATCH", "NOT_FOUND", "NO_PDF"):
        items = [r for r in rows_out if r["verdict"] == v]
        if items:
            print("\n--- %s (%d) ---" % (v, len(items)))
            seen = collections.Counter(r["answer_file"] for r in items)
            for f, n in seen.most_common(12):
                print("  %3d  %s" % (n, f))
            if v == "MISMATCH" or args.verbose:
                for r in items[:20]:
                    print("    q%-3s want=%s got=%s  %s" % (
                        r["qnum"], r["answer_text"], r["reparsed"], r["question_file"]))


def base(r: dict) -> dict:
    return {"pair_id": r["pair_id"], "question_file": r["question_file"],
            "qnum": r["qnum"], "answer_file": r["answer_file"],
            "answer_text": r["answer_text"].strip()}


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main()