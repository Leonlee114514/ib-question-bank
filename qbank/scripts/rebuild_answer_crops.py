#!/usr/bin/env python
"""m05506: repair invalid / truncated / mispaired answer crops.

Why this exists
---------------
The old builder joined a question to an answer-side crop purely by
`(answer_file, qnum)` -> `qNNN.png`.  Table-style markschemes were segmented
by Viterbi on their page-3 "general marking instructions" numbered clauses
1..17, so `q010.png` was *clause 10 of the instructions*, not the answer to
question 10.  The real answer table lives on p23/p24.  Those crops are
1685x38 px strips of boilerplate.

This script relocates the real answer page by matching rare numeric/chemical
tokens from the question stem against the answer PDF's per-page text, then
renders that whole page as a trustworthy bitmap.  Whole-page is deliberate:
table-style markschemes cannot be re-segmented per question reliably, and a
complete page the user can scan beats a 38 px wrong strip.

Usage
-----
    .venv/Scripts/python.exe -B scripts/rebuild_answer_crops.py --dry-run
    .venv/Scripts/python.exe -B scripts/rebuild_answer_crops.py

Outputs `data/v2full/ANSWER_PAGES.csv` and
`data/v2full/answer_pages/<doc>/pNNN.png`.
"""
import argparse
import csv
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
V2 = ROOT / "data" / "v2full"
HTML = ROOT / "IB_CHEM_EXPLORER_V2.html"
OUT_CSV = V2 / "ANSWER_PAGES.csv"
OUT_DIR = V2 / "answer_pages"
PDFS = ROOT / "data" / "pdfs"

MIN_H = 160        # shorter than this = header / letter strip, not an answer
MAX_RATIO = 10.0   # wider-than-this relative to height = strip
RENDER_SCALE = 1.7

STOP = set(
    "question questions answer answers column notes total marks marking point "
    "points student following table data used show calculate deduce outline "
    "explain suggest determine given using section booklet value mass volume "
    "concentration solution reaction equation which what that with from this "
    "they their there where when have has been were are the and for not may "
    "can all one two each other same order unless stated otherwise correct "
    "accept either word words indicated means required relevant".split()
)


def load_payload():
    h = HTML.read_text(encoding="utf-8")
    m = re.search(r'<script id="qbank-data" type="application/json">(.*?)</script>', h, re.S)
    D = json.loads(m.group(1))
    C = {k: i for i, k in enumerate(D["cols"])}
    return D, C


def pdf_index():
    return {p.name: p for p in PDFS.rglob("*.pdf")}


def page_text(pdf: Path):
    """Per-page text from PDFium itself.

    pdftotext's stdout split on \\f produced 31 text entries for a 20-page PDF
    (form feeds inside content), so a locate() page number could exceed the real
    page count and render_page() raised `PdfiumError: Failed to load page.`
    Using PDFium's own page indexing keeps locate() and render_page() on the
    identical 1-based page space.
    """
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(str(pdf))
    out = []
    try:
        for i in range(len(doc)):
            pg = doc[i]
            tp = pg.get_textpage()
            out.append(tp.get_text_range() or "")
            tp.close()
            pg.close()
    finally:
        doc.close()
    return out


def tokens(q: str):
    xs = re.findall(r"\d+\.\d{1,4}|[a-z]{6,}", str(q).lower())
    return list(dict.fromkeys(x for x in xs if x not in STOP and len(x) >= 4))


def locate(pages, toks):
    """Return (page_no, hits, n_rare) or None. Content-based, not qnum-based."""
    if not toks:
        return None
    n = max(1, len(pages))
    df = Counter()
    for pg in pages:
        s = pg.lower()
        for t in toks:
            if t in s:
                df[t] += 1
    rare = [t for t in toks if 0 < df[t] <= max(2, n // 3)]
    if len(rare) < 2:
        rare = [t for t in toks if 0 < df[t] <= max(3, n // 2)]
    if not rare:
        return None
    best = None
    for i, pg in enumerate(pages, 1):
        s = pg.lower()
        hit = sum(1 for t in rare if t in s)
        if hit >= 2 and (best is None or hit > best[1]):
            best = (i, hit, len(rare))
    return best


def continuation_pages(pages, pno, qnum, max_extra=2):
    """Markscheme tables continue onto following pages with the same question's
    sub-parts (``10. c``, ``10. d`` ...). Content-token locate() only finds the
    numeric-heavy first page (10.a/10.b); without this, 10.c-10.e on the next
    page stay missing -- exactly the user's "answer not fully captured" report.
    """
    q = str(qnum or "").strip()
    if not q.isdigit():
        return []
    sub = re.compile(r"(?m)^\s*%s\.\s*[a-z]\b" % re.escape(q))
    tbl = re.compile(r"Question\s+Answers|Answers\s+Notes|«|✔|Award", re.I)
    out = []
    j = pno + 1
    while j <= len(pages) and len(out) < max_extra:
        s = pages[j - 1]
        if sub.search(s) and tbl.search(s):
            out.append(j)
            j += 1
        else:
            break
    return out


def file_url(p: Path):
    """统一输出相对项目根的路径，HTML 里的链接随项目位置自适应。"""
    try:
        return p.resolve().relative_to(ROOT).as_posix()
    except (ValueError, OSError):
        return str(p).replace("\\", "/")


def render_page(pdf: Path, page_no: int, out: Path):
    import pypdfium2 as pdfium
    out.parent.mkdir(parents=True, exist_ok=True)
    doc = pdfium.PdfDocument(str(pdf))
    try:
        pg = doc[page_no - 1]
        img = pg.render(scale=RENDER_SCALE).to_pil().convert("RGB")
        img.save(out, "PNG")
        return [img.width, img.height]
    finally:
        doc.close()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    D, C = load_payload()
    R = D["rows"]

    def g(r, k):
        return r[C[k]] if k in C else ""

    byname = pdf_index()
    textcache = {}
    rendered = set()
    out_rows = []
    stat = Counter()
    target = None

    for r in R:
        if str(g(r, "dmode")) != "bitmap":
            continue  # MCQ uses a letter answer, never an answer bitmap
        old = str(g(r, "anscrop") or "")
        if not old:
            stat["no_crop_skip"] += 1
            continue
        p = ROOT / old.replace("\\", "/")
        try:
            with Image.open(p) as im:
                w, h = im.size
        except Exception:
            w, h = 0, 0
        if h >= MIN_H and w / max(h, 1) <= MAX_RATIO:
            stat["kept_valid"] += 1
            continue

        stat["invalid"] += 1
        qid = str(g(r, "id"))
        af = str(g(r, "ansfile") or "")
        q = str(g(r, "q") or "")
        pdf = byname.get(af)
        row = {
            "qid": qid, "old_anscrop": old, "new_anscrop": "", "ansmode": "",
            "answer_file": af, "answer_page": "", "n_token_hits": "",
            "evidence": "", "note": "", "answer_pdf_url": "",
            "extra_answer_pages": "",
        }
        if pdf is not None:
            row["answer_pdf_url"] = file_url(pdf)
        else:
            row["ansmode"] = "pdf_only"
            row["note"] = "逐题裁图无效且未定位到答案卷原件；请点本地 PDF 原件查答案"
            stat["no_pdf"] += 1
            out_rows.append(row)
            continue

        if pdf not in textcache:
            textcache[pdf] = page_text(pdf)
        pages = textcache[pdf]
        tk = tokens(q)
        loc = locate(pages, tk)
        if not loc:
            row["ansmode"] = "pdf_only"
            row["note"] = "逐题裁图无效且内容定位失败；请点答案卷 PDF 原件查答案"
            stat["locate_fail"] += 1
            out_rows.append(row)
            continue

        pno, hit, nrare = loc
        stem = re.sub(r"[^A-Za-z0-9_.-]", "_", af)[:56]
        rel = "data/v2full/answer_pages/%s/p%03d.png" % (stem, pno)
        cont = continuation_pages(pages, pno, str(g(r, "qnum") or ""))
        extras = ["data/v2full/answer_pages/%s/p%03d.png" % (stem, k) for k in cont]
        row.update(
            ansmode="relocated_page",
            answer_page=str(pno), n_token_hits=str(hit),
            evidence="|".join(tk[:10]),
            note="答案卷第 %d 页%s（按题干内容定位，含多题评分标准，请按题号核对）" % (
                pno, (" + 续页 " + ",".join(str(k) for k in cont)) if cont else ""),
            new_anscrop=rel,
            extra_answer_pages=json.dumps(extras, ensure_ascii=False),
        )
        stat["relocated"] += 1
        if cont:
            stat["with_continuation"] += 1
        out_rows.append(row)
        if qid == "V2-0d6b8202e9ea-010":
            target = dict(row)

        if not a.dry_run:
            for one in [rel] + extras:
                out = ROOT / one.replace(chr(92), "/")
                pno2 = int(re.search(r"p(\d{3})\.png$", one).group(1))
                key = (str(pdf), pno2)
                if key not in rendered:
                    if not out.is_file():
                        render_page(pdf, pno2, out)
                    rendered.add(key)

    if a.dry_run:
        try:
            import pypdfium2  # noqa: F401
            stat["pypdfium2"] = "OK"
        except Exception as e:
            stat["pypdfium2"] = "ERR:" + str(e)[:60]
        print("DRY " + json.dumps(dict(stat), ensure_ascii=False))
        print("TARGET=" + json.dumps(target, ensure_ascii=False))
        print("SAMPLE=" + json.dumps(
            [x for x in out_rows if x["ansmode"] == "relocated_page"][:4],
            ensure_ascii=False))
        return 0

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    fields = ["qid", "old_anscrop", "new_anscrop", "ansmode", "answer_file",
              "answer_page", "n_token_hits", "evidence", "note", "answer_pdf_url",
              "extra_answer_pages"]
    with OUT_CSV.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(out_rows)
    print("WROTE %s rows=%d %s" % (OUT_CSV.name, len(out_rows),
                                   json.dumps(dict(stat), ensure_ascii=False)))
    # verify every relocated page (main + continuation) is a real page image
    bad = []
    for x in out_rows:
        if x["ansmode"] != "relocated_page":
            continue
        allpages = [x["new_anscrop"]] + json.loads(x["extra_answer_pages"] or "[]")
        for one in allpages:
            p = ROOT / one.replace(chr(92), "/")
            if not p.is_file():
                bad.append(x["qid"] + ":missing:" + one[-12:])
                continue
            with Image.open(p) as im:
                if im.height < 500:
                    bad.append(x["qid"] + ":h%d" % im.height)
    print("RENDER_BAD=" + json.dumps(bad[:20]) + " n=%d" % len(bad))
    return 0 if not bad else 1


if __name__ == "__main__":
    raise SystemExit(main())
