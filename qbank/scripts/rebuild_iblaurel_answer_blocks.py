# -*- coding: utf-8 -*-
"""Rebuild the answer blocks of the 137 iBLaurel ``pdf_only`` rows.

The 137 rows were never missing an answer: every one of those handouts carries
its own answer section further down the same PDF (``9 Answers & mark-scheme
notes``, ``PART F — MARK SCHEMES``, ``Part I — Mark schemes``, ``11 Mark
scheme``), and one handout (Uncertainties) keeps its key in a sibling file.
``manifest_pairs()`` cannot help here because there is no separate markscheme
document to pair with, so this script anchors inside the same document.

Five answer layouts are in play, each with its own anchor family:

  dotmark    ``7. [3] Proton: +1, mass 1. [1]``          structured answer
  mcqdot     ``1. C - electron: charge -1``              MCQ answer line
  dashletter ``1 — C. Count atoms per formula unit``     MCQ with reasoning
  aig        ``A1 C``                                    compressed table row
  qprefix    ``Q5. Mean = ...``                          sibling answer key
  table      ``Q | Ans | Why`` three-column answer table

Layout notes that cost real debugging time:
  * The ``A1 C`` style is space-collapsed by the source (``Theaxisismass-to-
    chargeratio,m/z``), so only ``^A(\\d+)\\s+[A-D]`` survives; ``Answer:`` does
    not exist in that file.
  * In the three-column tables the numeral and the answer letter sit at
    different x0 but the same visual row, and their ``top`` values differ by
    ~0.05pt, so keying rows on ``round(top, 1)`` splits them -- cluster with a
    tolerance instead. Answer letters also appear inside the explanation
    column (``A — the model says nothing about mass``), so the letter must be
    read only from the narrow ``Ans`` column band.
  * A handout's cover page often contains the words "Mark schemes" (a summary
    of contents line), so the answer-section start cannot be the first regex
    hit; it is the head page that keeps the most anchors after it, tie-broken
    towards the later page.
"""
from __future__ import annotations

import csv
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pdfplumber
import pypdfium2 as pdfium

import rebuild_structured_answer_blocks as R

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
V2 = DATA / "v2full"
CSV_IN = V2 / "STRUCTURED_ANSWER_BLOCKS.csv"
OUT_DIR = V2 / "structured_answer_blocks"
IBL = DATA / "pdfs" / "iblaurel"

ANS_HEAD = re.compile(
    r"answers?\s*(?:&|and)\s*mark[-\s]?scheme"
    r"|\bmark\s*schemes?\b"
    r"|answer\s*key",
    re.I)

# Lines that end the answer section (a later handout section, or a footer).
STOP_RX = re.compile(
    r"^final\s+(?:examiner\s+)?check"
    r"|^final\s+checklist"
    r"|^self-?assessment"
    r"|^exam\s+strategy"
    # a later mark-scheme section of the same handout starts a new answer table
    r"|^mark\s*schemes?\s+[A-Z]?\d"
    r"|^part\s+[a-z]\s*[\u2014\u2013-]\s*mark",
    re.I)

FAMS = [
    ("dotmark", re.compile(r"^(\d{1,2})\.\s*\[\s*\d")),
    ("mcqdot", re.compile(r"^(\d{1,2})\.\s*[A-D]\b")),
    ("dashletter", re.compile(r"^(\d{1,2})\s*[—–]\s*[A-D]\b")),
    ("aig", re.compile(r"^A\s*(\d{1,2})\s+[A-D]\b")),
    ("qprefix", re.compile(r"^Q\s*(\d{1,2})\s*[.)]", re.I)),
]

CROSS = {
    "IB-Chemistry-Uncertainties-Notes_15d71a40.pdf":
        "IB-Chemistry-Uncertainties-Answers_f6c0e887.pdf",
}

# Three-column answer table geometry, measured on the two table handouts.
QCOL = (55.0, 95.0)
ACOL = (100.0, 145.0)
ROW_TOL = 1.2


def lines(page):
    """(top, x0, text) per visual line, ordering words left to right."""
    words = page.extract_words(extra_attrs=["size"])
    words.sort(key=lambda w: (float(w["top"]), float(w["x0"])))
    groups = []
    for w in words:
        top = float(w["top"])
        for g in groups:
            if abs(g["top"] - top) <= 1.6:
                g["ws"].append(w)
                break
        else:
            groups.append({"top": top, "ws": [w]})
    groups.sort(key=lambda g: g["top"])
    out = []
    for g in groups:
        ws = sorted(g["ws"], key=lambda w: float(w["x0"]))
        out.append((g["top"], min(float(w["x0"]) for w in ws),
                    " ".join(str(w["text"]) for w in ws)))
    return out


def table_rows(page):
    """{q: (top, letter)} from a ``Q | Ans | ...`` table on this page."""
    nums, lets = [], []
    for w in page.extract_words():
        x0, top = float(w["x0"]), float(w["top"])
        t = str(w["text"]).strip()
        if QCOL[0] <= x0 <= QCOL[1] and t.isdigit() and len(t) <= 2:
            nums.append((top, int(t)))
        elif ACOL[0] <= x0 <= ACOL[1] and len(t) == 1 and t in "ABCD":
            lets.append((top, t))
    out = {}
    for top, q in sorted(nums):
        cand = sorted((abs(lt - top), lt_letter)
                      for lt, lt_letter in lets if abs(lt - top) <= ROW_TOL)
        if cand and q not in out:
            out[q] = (top, cand[0][1])
    return out


def anchors(pdf: Path):
    """(by_family, heads, stops, heights, pages) for one answer document.

    Every hit is kept, not just the first per question: the practice-question
    pages reuse the same ``5. B`` shape for the question's own options, so a
    first-seen-wins index records the *question* page and then loses the real
    answer further down. Which occurrence counts is decided by ``pick()``,
    once the answer-section start page is known.
    """
    by = {name: defaultdict(list) for name, _ in FAMS}
    by["table"] = defaultdict(list)
    heads, stops, heights = [], defaultdict(list), {}
    with pdfplumber.open(str(pdf)) as doc:
        pages = len(doc.pages)
        for pno, page in enumerate(doc.pages, 1):
            heights[pno] = float(page.height)
            for top, x0, text in lines(page):
                s = text.strip()
                if ANS_HEAD.search(s):
                    heads.append((pno, top))
                if STOP_RX.match(s):
                    stops[pno].append(top)
                for name, rx in FAMS:
                    m = rx.match(s)
                    if not m:
                        continue
                    q = int(m.group(1))
                    if 1 <= q <= 60:
                        by[name][q].append((pno, top))
                    break
            for q, (top, _ltr) in table_rows(page).items():
                by["table"][q].append((pno, top))
    return by, heads, dict(stops), heights, pages


HEAD_WINDOW = 6


def start_page(by, heads):
    """Answer-section start: the head page opening the densest anchor window.

    Counting every later anchor instead would let a cover-page contents entry
    (``PART F — MARK SCHEMES .... 28``) win by inheriting the real section, and
    an early start then admits practice-question look-alikes as answers. So
    score each candidate by how many distinct questions start inside a short
    window after it, and pick the richest, earliest window.
    """
    if not heads:
        return 1
    best = None
    for pno, _top in heads:
        qs = set()
        for fam in by.values():
            for q, occ in fam.items():
                if any(pno <= p <= pno + HEAD_WINDOW for p, _t in occ):
                    qs.add(q)
        key = (len(qs), -pno)
        if best is None or key > best[0]:
            best = (key, pno)
    return best[1]


def pick(by, start):
    """{q: (page, top, family)} — union of families, earliest answer-page hit.

    Hits before the answer-section start are practice-question look-alikes and
    are skipped here rather than at scan time, so a question whose only real
    anchor sits after such a decoy still resolves.
    """
    chosen = {}
    for name in [n for n, _ in FAMS] + ["table"]:
        for q, occ in by[name].items():
            for pno, top in sorted(occ):
                if pno < start:
                    continue
                cur = chosen.get(q)
                if cur is None or (pno, top) < (cur[0], cur[1]):
                    chosen[q] = (pno, top, name)
                break
    return chosen


def bounds(chosen, stops, heights, pages):
    """{q: decision dict} — block from the anchor down to the next anchor."""
    order = sorted(chosen.items(), key=lambda kv: (kv[1][0], kv[1][1]))
    out = {}
    for i, (q, (pno, top, fam)) in enumerate(order):
        nxt = None
        if i + 1 < len(order):
            nxt = order[i + 1][1][:2]
        # a stop heading before the next anchor shortens the last block
        stop = None
        for sp in sorted(stops):
            if sp < pno:
                continue
            for st in sorted(stops[sp]):
                if sp == pno and st <= top:
                    continue
                if nxt is not None and (sp, st) >= nxt:
                    continue
                stop = (sp, st)
                break
            if stop:
                break
        end = nxt or stop
        if end is None:
            pe, ye = pno, heights.get(pno, 800.0)
        else:
            pe, ye = end
        if pe < pno:
            pe, ye = pno, heights.get(pno, 800.0)
        if pe - pno + 1 > R.MAX_PAGES:
            pe, ye = pno + R.MAX_PAGES - 1, heights.get(pno + R.MAX_PAGES - 1, 800.0)
        if pe == pno and ye <= top + 2:
            ye = heights.get(pno, 800.0)
        out[q] = {"page_start": pno, "y_start": top,
                  "page_end": pe, "y_end": ye,
                  "pages": pe - pno + 1, "anchor_mode": "iblaurel_" + fam}
    return out


def main() -> int:
    dry = "--dry-run" in sys.argv or "-n" in sys.argv
    rows = list(csv.DictReader(CSV_IN.open(encoding="utf-8-sig", newline="")))
    fields = list(rows[0].keys())
    want = defaultdict(list)
    for r in rows:
        # m03313: rebuild_structured_answer_blocks.py runs first and, on these
        # handouts, anchors the *question* section (its dot family finds the
        # practice questions inside the same PDF). So this pass must re-take
        # every row on a handout unless that row already carries one of our
        # own answer-section anchors. Keying only on decision=="pdf_only" made
        # the two scripts order-dependent: after a rebuild this pass found
        # zero targets and silently left 137 rows pointing at the questions.
        if r["file"] not in (set(CROSS) | {p.name for p in IBL.glob("*.pdf")}):
            continue
        if r["anchor_mode"].startswith("iblaurel_"):
            continue
        if r["answer_file"] and r["answer_file"] != r["file"] and r["file"] not in CROSS:
            # Already resolved to a different file by an earlier pass (e.g. the
            # 30 rows of IB-Chemistry-Uncertainties-Questions_75f673f8.pdf whose
            # answers were paired to ...-Answers_f6c0e887.pdf). Left alone.
            continue
        want[r["file"]].append(r)

    fixed, left = 0, 0
    total = sum(len(v) for v in want.values())
    print("pdf_only rows targeted: %d across %d handouts" % (total, len(want)))
    for fname in sorted(want):
        src = CROSS.get(fname, fname)
        pdf = (IBL / src) if src != fname else (IBL / fname)
        if not pdf.is_file():
            print("  MISSING %s" % pdf)
            left += len(want[fname])
            continue
        by, heads, stops, heights, pages = anchors(pdf)
        if not heads:
            # m03313: a question-only handout (e.g. IB-Chemistry-Uncertainties-
            # Questions_75f673f8.pdf) carries no answer section of its own; its
            # answers live in a sibling file reached through CROSS. Nothing to
            # re-take here, and these rows are not this pass's misses.
            print("  SKIP %-64s no answer section in this file" % fname)
            continue
        start = start_page(by, heads)
        chosen = pick(by, start)
        dec = bounds(chosen, stops, heights, pages)
        need = sorted(int(r["qnum"]) for r in want[fname])
        got = sorted(q for q in need if q in dec)
        miss = sorted(set(need) - set(got))
        fams = defaultdict(int)
        for q in got:
            fams[dec[q]["anchor_mode"]] += 1
        print("  %-72s pages=%-3d start=%-3d want=%-3d got=%-3d %s%s"
              % (fname, pages, start, len(need), len(got),
                 dict(fams), ("  MISS %s" % miss) if miss else ""))
        left += len(miss)
        if dry:
            continue
        doc = pdfium.PdfDocument(str(pdf))
        for r in want[fname]:
            q = int(r["qnum"])
            d = dec.get(q)
            if d is None:
                continue
            tag = r["qid"].replace("V2-", "").replace("-", "")[:12]
            out_png = OUT_DIR / R.stem_of(src) / ("q%03d_%s.png" % (q, tag))
            size, err = R.render_block(doc, heights, d, out_png)
            if size is None:
                print("     RENDER-BAD q%d %s" % (q, err))
                continue
            r["answer_file"] = src
            r["answer_pdf"] = str(pdf)
            r["decision"] = "block"
            r["method"] = "iblaurel_answer_section"
            r["anchor_mode"] = d["anchor_mode"]
            r["chain_len"] = str(len(chosen))
            r["page_start"] = str(d["page_start"])
            r["y_start"] = "%.1f" % d["y_start"]
            r["page_end"] = str(d["page_end"])
            r["y_end"] = "%.1f" % d["y_end"]
            r["pages"] = str(d["pages"])
            r["hint"] = str(d["page_start"])
            r["block_png"] = str(out_png.relative_to(ROOT))
            r["answer_pdf_url"] = R.file_url(pdf)
            r["reason"] = "iblaurel_answer_section"
            r["note"] = ("本题答案块 · 讲义答案区第 %d 页（按题号锚点精裁，%s）"
                         % (d["page_start"], d["anchor_mode"].split("_", 1)[1]))
            fixed += 1
    print("-" * 84)
    if dry:
        print("DRY-RUN: %d rows would become block, %d remain pdf_only"
              % (total - left, left))
        return 0
    with CSV_IN.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow(r)
    print("WROTE %s  block=%d pdf_only=%d"
          % (CSV_IN.name, sum(1 for r in rows if r["decision"] == "block"),
             sum(1 for r in rows if r["decision"] == "pdf_only")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
