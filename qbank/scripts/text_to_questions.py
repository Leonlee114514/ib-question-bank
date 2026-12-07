"""PDF -> 逐题文本（不是图片）。第一档 972 个 IB 化学 PDF 的切分流水线。

方法（本机实测结论，见 CRAWL_REPORT.md / TEXT_PIPELINE.md）：
  1) 文本层优先：931/969 PDF 是 born-digital，pdftotext -layout 直接抽原生文本；
     只有 38 个纯图像 PDF（OCR_REQUIRED.csv，全是 2025 新考纲 M26 卷）需要 OCR。
     原生文本保留化学式上下标、« »、✔、±、cm³、×10²³，OCR 会毁掉这些。
  2) 去噪：IB 卷前 2 页是多语言版权声明 + 页眉页脚（– N – / N18/4/CHEMI/...
     / 2225 – 6207M / Turn over / Page N of N / www.SmashingScience.org），先按行剔除。
  3) 按来源分派题目锚点（各站版式不同，一条全局正则会误切）：
       iblaurel        ^Q(\\d+)[.)]                    实测 30/30
       ibdocs 真题卷   ^\\d{1,2}[.)]\\s+(?=[A-Z(])     实测 10 段
       ibdocs markscheme  ^\\d+\\.\\s*\\([a-z]\\)       表格体，tag is_markscheme
       smashing        ^Q\\s*#?\\s*(\\d+)\\b             合订本，需配合最小段长去噪
       crushchemistry  data booklet / guide，非题库，不切题
  4) 页溯源：pdftotext 用 \\f 分页，命中位置前的 \\f 数 +1 = 页码。
  5) 几何增强（可选）：pdfplumber 给每字符 size/fontname/x0/top，题头行可用
     「x0 一致 + size/bold」复核边界（iBLaurel 30 行全为 size=12.0 x0=77.2）。

产物：data/QUESTIONS.csv / QUESTIONS.jsonl / segment_stats.json
用法：
  .venv/Scripts/python.exe scripts/text_to_questions.py                    # 全量
  .venv/Scripts/python.exe scripts/text_to_questions.py --source iblaurel  # 单源
  .venv/Scripts/python.exe scripts/text_to_questions.py --sample 3         # 每源抽样
  .venv/Scripts/python.exe scripts/text_to_questions.py --limit 50
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
PDF_ROOT = DATA / "pdfs"

FIELDS = ("source", "file", "doc_type", "page", "qnum", "n_chars",
          "n_marks", "n_subparts", "text")

# 页眉/版权/导航噪声行
NOISE = re.compile(
    r"(?i)(all rights reserved|©|www\.|page \d+ of \d+|turn over|"
    r"^\s*[–-]\s*\d{1,3}\s*[–-]|international baccalaureate|"
    r"^[MN]\d{2}/4/CHEMI|^\s*\d{4}\s*[–-]\s*\d{4}[A-Z]?\s*$|"
    r"ib-publishing|licence|license|permission in the form|"
    r"^SmashingScience|Patrick Brannac| markscheme\s+may\s+\d|"
    r"^\s*(Candidates are required|Maximum total)\b)")

MARK = re.compile(r"\[\s*\d{1,2}\s*marks?\s*\]|\[\s*\d{1,2}\s*\]")
SUBQ = re.compile(r"\(\s*[a-z]\s*\)|\(\s*[ivx]{1,4}\s*\)")

# 每条规则：(正则, 分类)
RULES = {
    "iblaurel": (re.compile(r"(?m)^\s*Q(\d{1,3})[.)]\s+"), "practice"),
    "smashing_science": (re.compile(r"(?m)^\s*Q\s*#?\s*(\d{1,3})\b"), "compiled_book"),
}

QDOC = re.compile(r"(?m)^\s{0,4}(\d{1,2})[.)]\s+(?=[A-Z(\u00ab])")
MSDOC = re.compile(r"(?m)^\s{0,4}(\d{1,2})\.\s+\([a-z]\)")
# Paper 1 / 1A (MCQ) 的 markscheme 是「列式答案表」：一行多组 `1.  C  16.  B  31.  B`
# 与 Paper 2/3 的 `1. (b) (i) «...» ✔` 段落表格完全不同，必须单独识别。
MCQ_ANS = re.compile(r"(?m)(?:^|\s)(\d{1,2})\.\s+([A-D])(?=\s|$)")


def pdf_text(p: Path) -> str:
    r = subprocess.run(["pdftotext", "-enc", "UTF-8", "-layout", str(p), "-"],
                       capture_output=True, timeout=180)
    return r.stdout.decode("utf-8", "replace")


PAGE_TAG = "<<<QBANK_PAGE>>>"


def clean(t: str) -> str:
    """保留分页标记（str.splitlines 会把 \f 当行边界吃掉），逐行去噪。"""
    t = t.replace("\f", f"\n{PAGE_TAG}\n")
    kept = [l for l in t.splitlines() if l.strip() and not NOISE.search(l)]
    return "\n".join(kept)


def collapse(s: str) -> str:
    s = s.replace(PAGE_TAG, " ")
    return re.sub(r"\s+", " ", s).strip()


def segment(t: str, rx: re.Pattern, doc_type: str, source: str, fname: str) -> list[dict]:
    """在 cleaned 文本上按锚点切段；用分页标记计数做页溯源。"""
    c = clean(t)
    hits = list(rx.finditer(c))
    rows = []
    for i, m in enumerate(hits):
        end = hits[i + 1].start() if i + 1 < len(hits) else len(c)
        body = collapse(c[m.start():end])
        # 目录/残留噪声：太短或纯 "Mark Scheme Unavailable" 之类丢掉
        if len(body) < 30:
            continue
        # 合订本目录/残页噪声：只有题号 + "Mark Scheme Unavailable" 的短段丢掉
        if "Mark Scheme Unavailable" in body and len(body) < 120:
            continue
        if source == "smashing_science" and body.count("....") >= 2:
            continue
        page = c[:m.start()].count(PAGE_TAG) + 1
        rows.append({
            "source": source, "file": fname, "doc_type": doc_type, "page": page,
            "qnum": m.group(1), "n_chars": len(body),
            "n_marks": len(MARK.findall(body)), "n_subparts": len(SUBQ.findall(body)),
            "text": body[:4000],
        })
    return rows


def classify(r: dict) -> tuple[str, re.Pattern | None]:
    src, name = r["source"], r["name"].lower()
    if src in RULES:
        return RULES[src][1], RULES[src][0]
    if src == "ibdocs":
        if "mark" in name:
            return "markscheme", MSDOC
        return "question_paper", QDOC
    return "reference", None  # crushchemistry data booklet / guide


def mcq_answers(t: str, source: str, fname: str) -> list[dict]:
    """MCQ markscheme：把列式答案表拆成「题号 → 答案」逐题行。"""
    c = clean(t)
    rows = []
    for m in MCQ_ANS.finditer(c):
        q, ans = m.group(1), m.group(2)
        page = c[:m.start()].count(PAGE_TAG) + 1
        rows.append({
            "source": source, "file": fname, "doc_type": "mcq_answer_key",
            "page": page, "qnum": q, "n_chars": len(ans),
            "n_marks": 0, "n_subparts": 0, "text": ans,
        })
    # 去重（列式表里同一题号通常只出现一次；重复以首次为准）
    seen, uniq = set(), []
    for row in rows:
        if row["qnum"] in seen:
            continue
        seen.add(row["qnum"])
        uniq.append(row)
    return uniq


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="")
    ap.add_argument("--sample", type=int, default=0, help="每源最多处理 N 个 PDF")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()

    man = list(csv.DictReader((DATA / "PDF_MANIFEST.csv").open(encoding="utf-8-sig")))
    ocr = set()
    ocrf = DATA / "OCR_REQUIRED.csv"
    if ocrf.exists():
        ocr = {r["filename"] for r in csv.DictReader(ocrf.open(encoding="utf-8-sig"))}

    if a.source:
        man = [r for r in man if r["source"] == a.source]
    if a.sample:
        per, picked = defaultdict(int), []
        for r in man:
            if per[r["source"]] < a.sample:
                picked.append(r)
                per[r["source"]] += 1
        man = picked
    if a.limit:
        man = man[: a.limit]

    rows: list[dict] = []
    stats = defaultdict(lambda: defaultdict(int))
    for i, r in enumerate(man, 1):
        src, fn = r["source"], r["filename"]
        p = PDF_ROOT / src / fn
        if not p.exists():
            stats[src]["missing_file"] += 1
            continue
        stats[src]["pdf_total"] += 1
        if fn in ocr:
            stats[src]["needs_ocr"] += 1
            continue
        if p.suffix.lower() == ".zip":
            stats[src]["zip_skip"] += 1
            continue
        try:
            t = pdf_text(p)
        except Exception as e:
            stats[src]["extract_error"] += 1
            print(f"  ERR {fn[:40]}: {type(e).__name__}")
            continue
        if len(t.strip()) < 200:
            stats[src]["low_text"] += 1
            continue
        stats[src]["text_ok"] += 1
        doc_type, rx = classify(r)
        if rx is None:
            stats[src]["reference_skip"] += 1
            continue
        # MCQ markscheme 走列式答案表解析；其余按锚点切段
        seg = []
        if doc_type == "markscheme":
            seg = mcq_answers(t, src, fn)
            if seg:
                stats[src]["mcq_answer_keys"] += 1
            else:
                seg = segment(t, rx, doc_type, src, fn)
        else:
            seg = segment(t, rx, doc_type, src, fn)
        stats[src]["questions"] += len(seg)
        stats[src]["pdf_with_questions"] += (1 if seg else 0)
        rows.extend(seg)
        print(f"  [{i}/{len(man)}] {src:18s} {doc_type:15s} {len(seg):4d} q | {fn[:38]}")
        for s in seg[:1]:
            print("      Q" + str(s["qnum"]) + " | " + s["text"].encode("ascii", "backslashreplace").decode()[:80])

    with (DATA / "QUESTIONS.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        w.writeheader()
        for row in rows:
            # 公式注入 guard（Excel 打开时）
            g = dict(row)
            if isinstance(g["text"], str) and g["text"][:1] in ("=", "+", "-", "@"):
                g["text"] = "'" + g["text"]
            w.writerow(g)
    with (DATA / "QUESTIONS.jsonl").open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    (DATA / "segment_stats.json").write_text(
        json.dumps({"question_rows": len(rows), "per_source": {k: dict(v) for k, v in stats.items()}},
                   ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[segment] pdfs={len(man)} question_rows={len(rows)} -> QUESTIONS.csv / .jsonl / segment_stats.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
