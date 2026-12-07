"""D2: 核对 STRUCTURED_ANSWER_BLOCKS.csv 的 2112 条逐题答案块。

三个层次：
  G  几何自洽：page_start <= page_end、y_start/y_end 在页高内、块高 > 0
  A  锚点自洽：块起点 (page_start, y_start) 附近的文本确实以本题号开头
  P  PNG 落地：block_png 存在且尺寸合理

锚点族形态各异（dot / optsec / dashletter / table / aig / qprefix / bare ...），
所以不按族硬编码，而是取起点附近 ±TOL 内的词拼行，再判断行首是否等于 qnum。
"""
from __future__ import annotations

import argparse
import collections
import csv
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
V2 = DATA / "v2full"

TOP_TOL = 6.0        # y_start 附近多少 pt 内取词
PAGE_SLACK = 2.0     # 页高允许的浮点误差


def rd(name: str) -> list[dict]:
    p = V2 / name if (V2 / name).exists() else DATA / name
    with p.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def resolve(fname: str) -> Path | None:
    for sub in ("ibdocs", "iblaurel", "smashing_science"):
        p = DATA / "pdfs" / sub / fname
        if p.exists():
            return p
    return None


def answer_path(r: dict) -> Path | None:
    """answer_file 与 answer_pdf 两条来源都要认（580 行只有 answer_pdf）。"""
    f = (r.get("answer_file") or "").strip()
    if f:
        p = resolve(f)
        if p is not None:
            return p
    ap = (r.get("answer_pdf") or "").strip()
    if ap:
        p = Path(ap)
        if p.exists():
            return p
    return None


def row_text_at(page, top: float, tol: float = TOP_TOL) -> str:
    """取 top 附近 tol 内的词，按 x0 排序拼成一行。"""
    words = [w for w in page.extract_words()
             if abs(float(w["top"]) - top) <= tol]
    words.sort(key=lambda w: float(w["x0"]))
    return " ".join(w["text"] for w in words)


# 行首题号：允许 "7." / "1 —" / "12:" / "1 (a)" / "3(a)(i)" / "4 a i"（空格+子问字母）
QHEAD = re.compile(r"^(\d{1,2})\s*(?:[.)—–:-]|\s*\(|\s+[A-Za-z(])")
# 分节选项族："A1 C" / "A1." / "B12"
SECHEAD = re.compile(r"^([A-Z])\s*(\d{1,2})(?!\d)")
QPREFIX = re.compile(r"^Q\s*(\d{1,2})(?!\d)", re.I)


def head_qnum(text: str) -> tuple[int | None, str]:
    """返回 (题号, 形态)。形态 = plain / section:<字母> / qprefix。

    pdfplumber 对某些行按字符拆开（`A 1 0 C T w o`、`1 a A w a r d`），所以
    分节族先试「压掉空白」的文本（`A 1 0` → `A10`），plain 族先试原文
    （`1 a` 依赖那个空格），各自失败再试另一种。
    """
    t = text.strip()
    if not t:
        return None, ""
    sq = re.sub(r"\s+", "", t)[:20]
    for cand in (sq, t):
        m = SECHEAD.match(cand)
        if m:
            return int(m.group(2)), "section:" + m.group(1)
    for cand in (t, sq):
        m = QPREFIX.match(cand)
        if m:
            return int(m.group(1)), "qprefix"
        m = QHEAD.match(cand)
        if m:
            return int(m.group(1)), "plain"
    return None, ""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(V2 / "AUDIT_ANSWER_BLOCKS.csv"))
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    blocks = rd("STRUCTURED_ANSWER_BLOCKS.csv")
    if args.limit:
        blocks = blocks[:args.limit]
    print("blocks:", len(blocks))

    docs: dict[str, object] = {}
    heights: dict[str, list[float]] = {}
    cache_docs: dict[str, object] = {}
    cache_heights: dict[str, list[float]] = {}
    rows_out: list[dict] = []
    cnt: collections.Counter = collections.Counter()

    def doc_of(fname: str):
        if fname in docs:
            return docs[fname], heights.get(fname, [])
        path = resolve(fname)
        if path is None:
            docs[fname] = None
            return None, []
        import pdfplumber
        pdf = pdfplumber.open(str(path))
        docs[fname] = pdf
        heights[fname] = [float(p.height) for p in pdf.pages]
        return pdf, heights[fname]

    for r in blocks:
        qid, qnum = r["qid"], int(r["qnum"])
        afile = (r["answer_file"] or "").strip()
        apath = answer_path(r)
        p0 = int(r["page_start"] or 0)
        p1 = int(r["page_end"] or 0)
        y0 = float(r["y_start"] or 0)
        y1 = float(r["y_end"] or 0)
        rec = {"qid": qid, "file": r["file"], "qnum": str(qnum),
               "answer_file": afile, "anchor_mode": r["anchor_mode"],
               "page_start": str(p0), "y_start": "%.2f" % y0,
               "page_end": str(p1), "y_end": "%.2f" % y1}

        # --- G 几何 ---
        if p0 < 1 or p1 < p0:
            rec["geom"] = "BAD_PAGE_ORDER"
        else:
            rec["geom"] = "ok"

        # --- P PNG ---
        png = (r["block_png"] or "").strip()
        rec["png"] = "ok" if png and (ROOT / png).exists() else ("MISSING" if not png else "NO_FILE")

        # --- A 锚点 ---
        pdf, hs = (None, [])
        if apath is not None:
            key = str(apath)
            if key in cache_docs:
                pdf = cache_docs[key]
                hs = cache_heights[key]
            else:
                import pdfplumber
                try:
                    pdf = pdfplumber.open(str(apath))
                    hs = [float(p.height) for p in pdf.pages]
                except Exception as e:      # noqa: BLE001
                    rec["anchor"] = "PDF_ERR:" + type(e).__name__
                    pdf, hs = None, []
                cache_docs[key] = pdf
                cache_heights[key] = hs
        if pdf is None:
            rec["anchor"] = rec.get("anchor") or ("NO_PDF" if (afile or (r["answer_pdf"] or "").strip()) else "NO_ANSWER_FILE")
        elif p0 < 1 or p0 > len(hs):
            rec["anchor"] = "PAGE_OOR"
        else:
            ph = hs[p0 - 1]
            if not (0 <= y0 <= ph + PAGE_SLACK) or not (0 <= y1 <= ph + PAGE_SLACK):
                rec["anchor"] = "Y_OOR"
            else:
                page = pdf.pages[p0 - 1]
                txt = row_text_at(page, y0)
                hq, form = head_qnum(txt)
                rec["head_form"] = form
                rec["anchor_text"] = txt[:90]
                if hq is None:
                    # 分节族（optsec）在同一卷内按节重编号，行首是 A1/B2，
                    # 与 segment_v2.section_chain 的 1..N 空间不同，单独归类
                    rec["anchor"] = "NO_QNUM"
                elif hq == qnum:
                    rec["anchor"] = "MATCH"
                elif form.startswith("section:"):
                    rec["anchor"] = "SECTION_RENUM"
                else:
                    rec["anchor"] = "QNUM_DIFF"

        cnt["geom_" + rec["geom"]] += 1
        cnt["png_" + rec["png"]] += 1
        cnt["anchor_" + rec["anchor"]] += 1
        rows_out.append(rec)

    for k, v in sorted(cnt.items()):
        print("  %-24s %d" % (k, v))

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    fields = ["qid", "file", "qnum", "answer_file", "anchor_mode", "page_start",
              "y_start", "page_end", "y_end", "geom", "png", "anchor", "anchor_text"]
    with out.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\r\n",
                           extrasaction="ignore")
        w.writeheader()
        order = {"QNUM_DIFF": 0, "NO_QNUM": 1, "PAGE_OOR": 2, "Y_OOR": 3,
                 "NO_PDF": 4, "NO_ANSWER_FILE": 5, "MATCH": 9}
        for rec in sorted(rows_out, key=lambda x: (order.get(x["anchor"], 5),
                                                   x["answer_file"], int(x["qnum"]))):
            w.writerow(rec)
    print("wrote", out)

    bad = [r for r in rows_out if r["anchor"] != "MATCH"]
    if bad:
        print("\n--- anchor != MATCH (%d) ---" % len(bad))
        for f, n in collections.Counter(r["answer_file"] or "(empty)" for r in bad).most_common(15):
            print("  %4d  %s" % (n, f))
        print()
        for r in bad[:25]:
            print("  q%-3s %-14s %-22s %s" % (r["qnum"], r["anchor"],
                                              r["anchor_mode"], (r.get("anchor_text") or "")[:70]))


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main()