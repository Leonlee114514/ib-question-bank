#!/usr/bin/env python3
"""m08952: exact per-question answer blocks for ALL structured / bitmap rows.

User chose a hybrid repair: show a precise answer-block PNG only when the
answer PDF exposes a trustworthy qnum-anchor chain; otherwise drop the
whole-page / volume-fallback / answer-note bitmaps and give a direct
answer-volume PDF link. Scope is every ``dmode == 'bitmap'`` row shipped in
IB_CHEM_EXPLORER_V2.html (Paper 1B/2/3, data-based, iBLaurel practice,
old_syllabus_option, ...).

Outputs
  data/v2full/STRUCTURED_ANSWER_BLOCKS.csv           (one row per bitmap qid)
  data/v2full/structured_answer_blocks/<stem>/qNNN_<tag>.png

The question bank, transcripts and classification are untouched. Anchors come
from pdfplumber word ``top`` coordinates; rendering uses pypdfium2 on the same
1-based PDF page space (pdftotext's ``\\f`` splitting is NOT used here, because
it once produced 31 pseudo-pages for a 20-page PDF and caused
``PdfiumError: Failed to load page.``).

Two anchor families:
  * official IB markschemes: ``N. (a) ...`` / ``N. (i) ...`` / ``N. Award ...``
    on page >= 4. Pages 1-3 are cover / general marking instructions, whose
    numbered clauses are NOT questions.
  * iBLaurel practice answer keys: ``QNNN. ...`` on any page.

For a target qnum the block starts at the FIRST anchor of that qnum and ends
at the FIRST anchor of qnum+1 (or the bottom of its own page for the last
question). A mode is trusted only when qnums 1..qmax form a continuous chain
with qmax >= 2. ANSWER_PAGES.csv.answer_page is a weak hint: the chosen anchor
page must be within 2 pages of it; without a hint the Q-prefix key wins.
"""
from __future__ import annotations

import sys
import csv
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import unquote

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")
csv.field_size_limit(10 ** 9)

import pdfplumber
import pypdfium2 as pdfium
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
V2 = DATA / "v2full"
HTML = ROOT / "IB_CHEM_EXPLORER_V2.html"
OUT_CSV = V2 / "STRUCTURED_ANSWER_BLOCKS.csv"
OUT_DIR = V2 / "structured_answer_blocks"
PDFS = DATA / "pdfs"
ANSWER_PAGES = V2 / "ANSWER_PAGES.csv"
MANIFEST = DATA / "PDF_MANIFEST.csv"

RENDER_SCALE = 1.7
MIN_H = 160
MAX_RATIO = 10.0
BLOCK_MARGIN_PT = 4.0
MAX_PAGES = 16  # a full official q1 markscheme can legitimately span p4-p8
MAX_VOL_TAIL = 16  # last question may continue many pages; cap pathological tails

OFF_RX = re.compile(r"^\s*(\d{1,2})\s*[.)]\s*(?=\(?[a-z]\)|\(?[ivx]{1,4}\)|Award\b|«|✔|[A-Z][a-z])")
Q_RX = re.compile(r"^\s*Q(\d{1,3})\s*[.)]\s*(?=\S)")
SKIP_RX = re.compile(
    r"general\s+marking\s+instructions|each\s+marking\s+point\s+has\s+a\s+separate\s+line|"
    r"the\s+order\s+of\s+marking\s+points|this\s+markscheme\s+is\s+confidential|"
    r"subject\s+details:|this\s+product\s+includes|assessment\s+material|"
    # m00490: the numbered clauses of the general-marking block are NOT
    # question anchors. They sit on the same page as real q1 much of the
    # time (Paper 3 publishes 13..17 right above question 1), so a page
    # cutoff cannot remove them -- only the wording can.
    r"occasionally,?\s+a\s+part\s+of\s+a\s+question|do\s+not\s+penaliz|"
    r"if\s+a\s+question\s+(?:specifically\s+)?asks|ignore\s+missing\s+or\s+incorrect|"
    r"award\s+the\s+mark\s+for|unless\s+otherwise\s+stated|"
    r"accept\s+answers?\s+in\s+either\s+order|no\s+credit\s+is\s+given|"
    # m00740: the "Subject Details / Mark Allocation" page restates the same
    # rules as its own numbered list 1..7. Those clauses are typographically
    # identical to question anchors and sit BEFORE the first real q1, so the
    # earliest-anchor rule made q3..q5 point at this page and the chain broke
    # at 2 (Chemistry paper 2 TZ1 HL markscheme_84f2af60.pdf).
    r"a\s+markscheme\s+often\s+has\s+more\s+marking\s+points|"
    r"an\s+alternative\s+answer\s+or\s+wording\s+is\s+indicated|"
    r"words\s+in\s+brackets|words\s+that\s+are\s+underlined|"
    r"if\s+the\s+candidate.{0,3}s\s+answer\s+has\s+the\s+same|"
    r"remember\s+that\s+many\s+candidates|"
    r"mark\s+allocation|candidates\s+are\s+required\s+to\s+answer",
    re.I,
)
# m00490: official markschemes render a question anchor in more than one
# typographic shape. Paper 2 uses "N  a" (space, no punctuation, often in a
# separate column), Paper 3 uses a bare "N." line above an investigation
# table, and 2025-onwards keys use "N  (a)". Each family is matched on its
# own and must independently form a continuous 1..qmax chain, so a family
# that over-matches cannot borrow credibility from another.
OFF_FAMS = (
    ("dot", re.compile(r"^(\d{1,2})\s*[.)](?:\s|$)")),
    ("sub", re.compile(r"^(\d{1,2})\s*[.)]\s*\(?[a-h]\)")),
    ("paren", re.compile(r"^(\d{1,2})\s+\(?[a-h]\)(?:[\s(]|$)")),
    # m00490: 2023-onwards Paper 2/3 keys print the subpart as a bare letter
    # with no brackets at all ("1 a Award [1] for two of the following:").
    # Without this family those whole volumes yield zero anchors.
    ("bare", re.compile(r"^(\d{1,2})\s+[a-h](?:\s|$)")),
    # m00740: 2011-era Paper 3 keys prefix each Option section's question
    # number with the option letter ("A1.", "B1.", "C1." ...), so no
    # digit-initial family matches anything at all
    # (Chemistry paper 3 HL markscheme_5f5993a2.pdf: qmax 0, count 0).
    ("opt", re.compile(r"^[A-G](\d{1,2})\s*[.)](?:\s|$)")),
)
NONQ_RX = re.compile(r"^\d{1,2}\s*(?:[.)])?\s*(max|marks?|pages?|total|minutes?|hours?|ib\s|chem)\b", re.I)
# m00490: how long an anchor line may be. A strict anchor ("5. (a) 2Na (s) ...")
# can carry a whole one-line marked answer, so capping it at 120 characters
# silently deleted real questions (Chemistry paper 2 SL markscheme_15e29d44.pdf
# q5 sits on p8 at 128 chars). Only the loose space-separated families need a
# tight cap, because there any long line is a table row.
FAM_MAXLEN = {"dot": 400, "sub": 400, "paren": 120, "bare": 120, "opt": 400}
# m03313: an anchor's question number always starts the answer table's left
# column, so it must sit within a few points of that page's left-most line.
# A fixed absolute x0 ceiling cannot express this: the question column starts
# at x0 42.6 in some keys, 66.0 in others and 82.1 in others. Measured over
# the 1830 dot anchors that already produced good blocks, the offset from the
# page's left-most line is 0 pt for 1571 of them, 4-15 pt for 187, and only
# 2 outliers at 91/94 pt -- both worked values inside an answer
# ("3 . 3 0 «%»." at x0=145 on a page whose column starts at 51.4) that the
# dot family had stolen from the real "3." four pages later
# (Chemistry paper 2 TZ2 HL markscheme_79165bcd.pdf). 20 pt keeps every real
# anchor and drops the outliers.
FAM_DXMAX = {"dot": 20.0, "sub": 20.0, "paren": 20.0, "bare": 20.0, "opt": 20.0}
# m00490: the answer table header marks where markscheme content begins.
# Volume 1 is cover, volume 2 the copyright page, volume 3 the general marking
# instructions -- but the split is not fixed: Chemistry paper 3 TZ1 HL
# markscheme_009583da.pdf has no copyright page and its real q1 lands on p3,
# which a hard "pno >= 4" cutoff threw away. The header line is the reliable
# signal.
HDR_RX = re.compile(r"^Question\s+Answers\s+Notes\s+Total", re.I)
# m00740: some old keys carry no answer-table header at all
# (Chemistry paper 2 TZ1 HL markscheme_84f2af60.pdf has zero HDR_RX hits), so
# start_pno fell back to 4 and swallowed the nine numbered clauses of the
# general-marking block as q1..q8 -- seven blocks then spanned p4..p17. The
# reliable signal is density of examiner-instruction wording: the instruction
# pages score 4-9 hits, every real answer page scores 0.
INST_RX = re.compile(
    r"mark\s+only\s+in|markscheme\s+provided|scoris|mark\s+panel|"
    r"personal\s+codes|tick/check|additional\s+sheets|"
    r"highlighted\s+in\s+the\s+mark|be\s+returned\s+to\s+the\s+candidate|"
    r"enter\s+a\s+zero\s+in\s+the\s+mark|annotations\s+to\s+support|"
    r"re-marking\s+purposes|assistant\s+examiners|team\s+leader",
    re.I,
)
INST_MIN = 3  # hits per page that mark it as an instruction page
FIELDS = ["qid", "file", "qnum", "answer_file", "answer_pdf", "decision",
          "method", "anchor_mode", "chain_len", "page_start", "y_start",
          "page_end", "y_end", "pages", "hint", "block_png", "note",
          "answer_pdf_url", "reason"]


def rd(p: Path) -> list[dict]:
    with p.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def payload():
    h = HTML.read_text(encoding="utf-8")
    m = re.search(r'<script id="qbank-data" type="application/json">(.*?)</script>', h, re.S)
    d = json.loads(m.group(1))
    C = {k: i for i, k in enumerate(d["cols"])}
    return d, C, d["rows"]


def pdf_index() -> dict[str, Path]:
    return {p.name: p for p in PDFS.rglob("*.pdf")}


def path_from_url(s):
    if not s:
        return None
    s = unquote(str(s).strip())
    s = re.sub(r"^file:/+", "", s, flags=re.I)
    p = Path(s)
    if not p.is_absolute():       # 相对项目根（洗白后形态）
        p = ROOT / s
    return p if p.is_file() else None


def file_url(p: Path) -> str:
    """统一输出相对项目根的路径，HTML 里的链接随项目位置自适应。"""
    try:
        return p.resolve().relative_to(ROOT).as_posix()
    except (ValueError, OSError):
        return str(p).replace(chr(92), "/")


def stem_of(fname: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]", "_", str(fname))[:56]


def strip_hash(n: str) -> str:
    """Drop the download hash suffix: 'X markscheme_8887b381.pdf' -> 'X markscheme'."""
    return re.sub(r"_[0-9a-f]{8}\.pdf$", "", str(n or "").strip(), flags=re.I)


def manifest_pairs(pdfs: dict[str, Path]) -> dict[str, Path]:
    """question-paper filename -> markscheme Path, inferred from PDF_MANIFEST.

    m00490: 666 of the pdf_only rows have no answer document at all in the
    bank (``answer_file`` empty), yet ibdocs publishes the markscheme in the
    very same directory, named after the paper plus " markscheme". The DB
    never ingested those files, so no amount of anchor work reaches them --
    they need this pairing step first. Matching is per URL directory with the
    hash stripped, which keeps time zones and languages apart (a TZ1 paper can
    only pick up a TZ1 markscheme). iBLaurel practice handouts have no sibling
    markscheme and stay unpaired, as they should.
    """
    if not MANIFEST.is_file():
        return {}
    by_dir = defaultdict(list)
    for m in rd(MANIFEST):
        u, n = unquote(str(m.get("url") or "")), str(m.get("filename") or "").strip()
        if u and n:
            by_dir[u.rsplit("/", 1)[0]].append(n)
    pairs = {}
    for names in by_dir.values():
        ms_by_stem = {strip_hash(n): n for n in names if "markscheme" in n.lower()}
        for n in names:
            if "markscheme" in n.lower():
                continue
            ms = ms_by_stem.get(strip_hash(n) + " markscheme")
            if ms and ms in pdfs:
                pairs[n] = pdfs[ms]
    return pairs


def guard(s) -> str:
    s = "" if s is None else str(s)
    return "'" + s if s[:1] in ("=", "+", "-", "@") else s


def line_groups(page):
    words = page.extract_words(x_tolerance=1.4, y_tolerance=2.2, keep_blank_chars=False)
    words = sorted(words, key=lambda w: (float(w["top"]), float(w["x0"])))
    groups, cur = [], []
    for w in words:
        if not cur or abs(float(w["top"]) - float(cur[0]["top"])) <= 4.0:
            cur.append(w)
        else:
            groups.append(cur)
            cur = [w]
    if cur:
        groups.append(cur)
    out = []
    for g in groups:
        g = sorted(g, key=lambda w: float(w["x0"]))
        text = " ".join(str(w["text"]) for w in g)
        out.append((text, min(float(w["x0"]) for w in g), min(float(w["top"]) for w in g)))
    return out


def scan_pdf(pdf: Path):
    """Return (index, heights, info).

    index[mode] = {"first": {q: anchor}, "qmax": n, "count": m}
    heights[pno] = page height in points (pdfplumber).

    m00490: every anchor family is accumulated separately. A family becomes
    usable only when qnums 1..qmax are present *and* their first-seen pages
    are non-decreasing (a question's first anchor can never sit before the
    previous question's). Both conditions are checked per family, so a loose
    pattern cannot inflate a chain by mixing in general-instruction clauses:
    those live on the pages before the first real ``1.`` anchor and get
    dropped by the q1-page cutoff below.
    """
    by = {name: [] for name in ("qprefix", "official") + tuple(n for n, _ in OFF_FAMS)}
    heights = {}
    info = {"pages": 0, "errors": []}
    try:
        with pdfplumber.open(str(pdf)) as doc:
            info["pages"] = len(doc.pages)
            raw, hdr_pages, inst_hits = [], [], Counter()
            page_left = {}
            for pno, page in enumerate(doc.pages, 1):
                heights[pno] = float(page.height)
                for text, x0, top in line_groups(page):
                    raw.append((pno, text, x0, top))
                    page_left[pno] = min(page_left.get(pno, 1e9), x0)
                    if HDR_RX.match(text.strip()):
                        hdr_pages.append(pno)
                    if INST_RX.search(text):
                        inst_hits[pno] += 1
            # m00490: answer content starts at the first page carrying the
            # "Question Answers Notes Total" header. A fixed "pno >= 4" floor
            # is wrong for volumes without a copyright page: in
            # Chemistry paper 3 TZ1 HL markscheme_009583da.pdf the header and
            # the real q1 both sit on p3, and the floor deleted them.
            # m00740: the header is not always present either, so also skip
            # any leading run of examiner-instruction pages.
            start_pno = min(hdr_pages) if hdr_pages else 4
            inst_pages = [p for p, n in inst_hits.items() if n >= INST_MIN]
            if inst_pages:
                start_pno = max(start_pno, max(inst_pages) + 1)
            for pno, text, x0, top in raw:
                if x0 > 230:
                    continue
                m = Q_RX.match(text)
                if m:
                    q = int(m.group(1))
                    if 1 <= q <= 60:
                        by["qprefix"].append({"q": q, "page": pno,
                                              "top": top, "x0": x0,
                                              "text": text[:180]})
                    continue
                if pno < start_pno:
                    # cover / copyright / general marking instructions clauses
                    continue
                if SKIP_RX.search(text) or NONQ_RX.match(text.strip()):
                    continue
                # m03313: this assignment was accidentally dropped while adding
                # the question-column guard; without it ``m`` still held the
                # Q_RX result (always None here) and the official family never
                # collected anything.
                m = OFF_RX.match(text)
                pleft = page_left.get(pno, 0.0)
                if m and len(text) <= FAM_MAXLEN["dot"] and (x0 - pleft) <= FAM_DXMAX["dot"]:
                    # m03313: same question-column guard as the OFF_FAMS loop
                    q = int(m.group(1))
                    if 1 <= q <= 60:
                        by["official"].append({"q": q, "page": pno,
                                               "top": top, "x0": x0,
                                               "text": text[:180]})
                for fam, rx in OFF_FAMS:
                    if len(text) > FAM_MAXLEN[fam]:
                        continue
                    if x0 - pleft > FAM_DXMAX[fam]:
                        # m03313: the question number always starts the
                        # left column; answered values live in the
                        # right-hand columns and must never anchor
                        continue
                    fm = rx.match(text)
                    if fm:
                        fq = int(fm.group(1))
                        if 1 <= fq <= 60:
                            by[fam].append({"q": fq, "page": pno,
                                            "top": top, "x0": x0,
                                            "text": text[:180],
                                            "sec": text[0].upper() if fam == "opt" else ""})
                        break
    except Exception as e:
        info["errors"].append("%s: %s" % (type(e).__name__, e))
    index = {}
    # m02020: 2011-era Paper 3 keys restart the question number inside every
    # Option section ("A1..A4", "B1..B4", ... "G1..G5"). Keying by q alone
    # collapsed all sections onto q1..q4, so 21 of 26 bitmap rows fell back to
    # pdf_only. Rebuild an "optsec" family that renumbers the (section, q)
    # series 1..N in section-first-appearance order -- exactly what
    # segment_v2.section_chain() does on the question paper, so the two sides
    # share the same qnum space.
    if by.get("opt"):
        by["optsec"] = []
        # stable renumbering: rank every (section, q) pair, then assign 1..N
        pairs = []
        seen_pairs = set()
        for a in sorted(by["opt"], key=lambda a: (a["page"], a["top"])):
            key = (a.get("sec", ""), a["q"])
            if key in seen_pairs:
                continue
            seen_pairs.add(key)
            pairs.append(key)
        rank = {k: i + 1 for i, k in enumerate(pairs)}
        for a in sorted(by["opt"], key=lambda a: (a["page"], a["top"])):
            key = (a.get("sec", ""), a["q"])
            if key not in rank:
                continue
            b = dict(a)
            b["q"] = rank[key]
            by["optsec"].append(b)
    for mode, arr in by.items():
        arr.sort(key=lambda a: (a["page"], a["top"], a["q"]))
        first = {}
        for a in arr:
            q = a["q"]
            key = (a["page"], a["top"])
            if q not in first or key < (first[q]["page"], first[q]["top"]):
                first[q] = a
        # m00490: official anchors may not start before the first real q1
        # anchor. Paper 3 keys print general-marking clauses 13..17 on the
        # same page as nothing else, and Paper 3's own questions start on the
        # following page; without this cutoff the chain reads 13..17 then 1.
        if mode != "qprefix" and 1 in first:
            p1 = first[1]["page"]
            first = {q: a for q, a in first.items() if a["page"] >= p1}
        qmax, prev = 0, 0
        while (qmax + 1) in first:
            pg = first[qmax + 1]["page"]
            if pg < prev:
                break
            prev = pg
            qmax += 1
        index[mode] = {"first": first, "qmax": qmax, "count": len(arr)}
    # m00740: a single volume can switch typographic family part-way through
    # (Chemistry paper 3 TZ2 SL markscheme_ffa3a8d6.pdf prints q1..q14 as
    # "N." and then q15 as bare "15 a"). Neither family alone reaches the end,
    # so build a merged chain that takes, for each q number, the most specific
    # family that has it. It ranks below every single family, because mixing
    # is weaker evidence than one consistent shape.
    # m02020: only iterate families that actually exist in this volume --
    # "optsec" is built conditionally, so a hard-coded list raised
    # KeyError: 'optsec' on every markscheme without option-style anchors.
    order = [n for n in ("qprefix", "official") + tuple(n for n, _ in OFF_FAMS) + ("optsec",)
             if n in index]
    merged = {}
    for mode in reversed(order):
        for q, a in index[mode]["first"].items():
            merged[q] = a
    if 1 in merged:
        p1 = merged[1]["page"]
        merged = {q: a for q, a in merged.items() if a["page"] >= p1}
    mq, mprev = 0, 0
    while (mq + 1) in merged:
        pg = merged[mq + 1]["page"]
        if pg < mprev:
            break
        mprev = pg
        mq += 1
    index["merged"] = {"first": merged, "qmax": mq, "count": len(merged)}
    return index, heights, info


def choose(qnum, index, heights, hint, total_pages):
    q = int(qnum or 0)
    cands, rejects = [], []
    for mode in ("qprefix", "official") + tuple(n for n, _ in OFF_FAMS) + ("optsec", "merged"):
        info = index.get(mode, {})
        first, qmax = info.get("first", {}), info.get("qmax", 0)
        if qmax < 2:
            continue
        a = first.get(q)
        if not a:
            continue
        # m09361: end at the closest q-number anchor after this one in page
        # order (not just q+1, which breaks when a number is skipped), and
        # for the last question extend to the volume end instead of stopping
        # at the start page bottom (that dropped q7 p20-p24 of a 24p MS).
        later = [anc for anc in first.values()
                 if (anc["page"], anc["top"]) > (a["page"], a["top"])]
        if later:
            nxt = min(later, key=lambda x: (x["page"], x["top"]))
            end_page, end_top = nxt["page"], nxt["top"]
            method = "next-any-anchor"
        else:
            end_page = min(int(total_pages) if total_pages else a["page"],
                           a["page"] + MAX_VOL_TAIL - 1)
            end_top = float(heights.get(end_page, 792.0)) - 24.0
            method = "last-question-to-volume-end"
        # m05506 content-located answer_page is only a weak ranking hint;
        # a stale/wrong hint must not demote a valid q-number anchor chain.
        dist = abs(a["page"] - hint) if hint else None
        pages = end_page - a["page"] + 1
        # m00490: prefer the strict families. qprefix (iBLaurel "QNN.") and
        # the original OFF_RX shape are the most specific; the loose
        # space/paren families only exist to rescue markschemes whose qnum is
        # set in its own table column, and they over-match table rows, so they
        # must never outrank a strict family on the same file.
        # m02020: optsec is the section-renumbered view of the 2011-era Paper 3
        # key. Without it those volumes have no usable chain at all, so it
        # ranks with the strict families instead of below them.
        strong = 2 if mode in ("qprefix", "optsec") else 1 if mode in ("official", "dot", "opt") else 0
        score = (-strong, -qmax, dist if dist is not None else 99, -pages, mode)
        cands.append({
            "score": score, "decision": "block", "reason": "exact_qnum_anchor",
            "method": method, "anchor_mode": mode, "chain_len": qmax,
            "page_start": a["page"], "y_start": round(float(a["top"]), 3),
            "page_end": end_page, "y_end": round(float(end_top), 3),
            "pages": pages, "hint": hint, "anchor_text": a["text"][:160],
        })
    if not cands:
        return {"decision": "pdf_only",
                "reason": rejects[0] if rejects else "no_qnum_anchor"}
    best = min(cands, key=lambda x: x["score"])
    if best["pages"] > MAX_PAGES:
        return {"decision": "pdf_only", "reason": "block_spans_too_many_pages",
                "pages": best["pages"]}
    if best["page_end"] < best["page_start"]:
        return {"decision": "pdf_only", "reason": "inverted_page_range"}
    if best["page_end"] == best["page_start"] and best["y_end"] <= best["y_start"]:
        return {"decision": "pdf_only", "reason": "empty_vertical_span"}
    best.pop("score", None)
    return best


def render_block(doc, heights, dec, out_png: Path):
    p0, p1 = int(dec["page_start"]), int(dec["page_end"])
    last = len(doc)
    p1 = min(p1, last)
    if p1 < p0:
        return None, "page_out_of_range"
    ims = {}
    crops = []
    for pno in range(p0, p1 + 1):
        if pno not in ims:
            ims[pno] = doc[pno - 1].render(scale=RENDER_SCALE).to_pil().convert("RGB")
        im = ims[pno]
        ph = float(heights.get(pno, im.height / RENDER_SCALE))
        sy = im.height / max(ph, 1.0)
        y0, y1 = 0, im.height
        if pno == p0:
            y0 = max(0, int((float(dec["y_start"]) - BLOCK_MARGIN_PT) * sy))
        if pno == p1:
            # y_end is the next qnum anchor's top (or the page bottom).
            # Never include a positive margin there: it leaks the first line
            # of the next answer into an exact one-line qprefix block.
            y1 = min(im.height, int((float(dec["y_end"]) - 1.5) * sy))
        if y1 <= y0:
            return None, "empty_page_crop"
        crops.append(im.crop((0, y0, im.width, y1)))
    W = max(c.width for c in crops)
    H = sum(c.height for c in crops)
    # A qprefix answer key can legitimately be one line (e.g. "Q2. ±0.01 g").
    # Pad such exact blocks with white space instead of rejecting them as the
    # 38px boilerplate strips from m05506. The anchor chain itself is the
    # validity gate; this padding only makes the image render stably.
    H2 = max(H, MIN_H, int(W / MAX_RATIO) + 1)
    canvas = Image.new("RGB", (W, H2), "white")
    y = 0
    for c in crops:
        canvas.paste(c, (0, y))
        y += c.height
    out_png.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_png)
    return (W, H2), ""


def png_ok(p: Path) -> bool:
    if not p.is_file():
        return False
    try:
        with Image.open(p) as im:
            w, h = im.size
        return h >= MIN_H and w / max(h, 1) <= MAX_RATIO
    except Exception:
        return False


def main() -> int:
    d, C, rows = payload()
    bm = [r for r in rows if r[C["dmode"]] == "bitmap"]
    # m02010: 7 newly ingested papers (m26 x4 + May 2011/12/13 paper 3) raised the
    # fresh-segmentation bitmap row count. Keep a floor so a broken HTML payload
    # still fails loudly, but let new rows through.
    if len(bm) < 2035:
        raise AssertionError("bitmap rows < 2035 (%d)" % len(bm))
    print("bitmap rows=%d" % len(bm))
    answer_pages = {x["qid"]: x for x in rd(ANSWER_PAGES)}
    pdfs = pdf_index()
    pairs = manifest_pairs(pdfs)

    facts = []
    paired = 0
    for r in bm:
        qid = r[C["id"]]
        af = (r[C["ansfile"]] or "").strip()
        ap = answer_pages.get(qid, {})
        if not af:
            af = (ap.get("answer_file") or "").strip()
        pdf = pdfs.get(af)
        if pdf is None:
            pdf = path_from_url(r[C["anspdf"]] or ap.get("answer_pdf_url") or "")
        if pdf is None:
            # m00490: last resort -- sibling markscheme of the question paper.
            pdf = pairs.get(str(r[C["file"]] or "").strip())
            if pdf is not None:
                af = pdf.name
                paired += 1
        try:
            hint = int(float(ap.get("answer_page") or 0))
        except (TypeError, ValueError):
            hint = 0
        pdf_url = file_url(pdf) if pdf else (ap.get("answer_pdf_url") or "")
        facts.append({
            "qid": qid, "file": r[C["file"]], "qnum": str(r[C["qnum"]]),
            "answer_file": af, "answer_pdf": str(pdf) if pdf else "",
            "answer_pdf_url": pdf_url, "hint": hint,
        })

    doc_rows = defaultdict(list)
    for x in facts:
        if x["answer_pdf"]:
            doc_rows[x["answer_pdf"]].append(x)
    cache = {}
    for i, pdf in enumerate(sorted(doc_rows), 1):
        try:
            cache[pdf] = scan_pdf(Path(pdf))
        except Exception as e:
            empty = {n: {"first": {}, "qmax": 0, "count": 0}
                     for n in ("qprefix", "official") + tuple(n for n, _ in OFF_FAMS) + ("optsec", "merged")}
            cache[pdf] = (empty, {}, {"pages": 0,
                                      "errors": ["%s: %s" % (type(e).__name__, e)]})
        if i % 20 == 0:
            print("SCANNED %d/%d docs" % (i, len(doc_rows)), flush=True)

    decisions = []
    for x in facts:
        row = dict(x)
        if not x["answer_pdf"]:
            row.update({"decision": "pdf_only", "reason": "no_answer_doc"})
        else:
            index, heights, info = cache[x["answer_pdf"]]
            dec = choose(x["qnum"], index, heights, x["hint"], info["pages"])
            row.update({k: v for k, v in dec.items() if k != "anchor_text"})
        if row["decision"] == "block":
            row["note"] = "本题答案块 · 答案卷第 %s 页%s（按题号锚点精裁，%s）" % (
                row["page_start"],
                "至第 %s 页" % row["page_end"] if row["page_end"] != row["page_start"] else "",
                row["method"])
        else:
            row["note"] = "本题未找到可精确定位的逐题答案图，请按题号在答案卷 PDF 中查阅（%s）" % row["reason"]
        row["block_png"] = ""
        decisions.append(row)

    # Render exact blocks, grouped by PDF so the PDFium document is reused.
    by_pdf = defaultdict(list)
    for dec in decisions:
        if dec["decision"] == "block":
            by_pdf[dec["answer_pdf"]].append(dec)
    n_png = 0
    render_bad = []
    for pdf, items in sorted(by_pdf.items()):
        try:
            doc = pdfium.PdfDocument(pdf)
        except Exception as e:
            for dec in items:
                dec["decision"] = "pdf_only"
                dec["reason"] = "pdfium_open_failed"
                dec["note"] = "答案卷 PDF 无法打开，请直接查阅原件（%s）" % type(e).__name__
                render_bad.append(dec["qid"])
            continue
        heights = cache[pdf][1]
        try:
            for dec in items:
                tag = dec["qid"].replace("V2-", "").replace("-", "")[:12]
                stem = stem_of(dec["answer_file"] or Path(pdf).name)
                rel = "data/v2full/structured_answer_blocks/%s/q%03d_%s.png" % (
                    stem, int(dec["qnum"]), tag)
                out_png = ROOT / rel
                # Always re-render: a previously generated PNG can encode an
                # older cut geometry (e.g. next-answer leakage), so a valid
                # size check is not proof that the pixels are current.
                size, err = render_block(doc, heights, dec, out_png)
                if not size or not png_ok(out_png):
                    dec["decision"] = "pdf_only"
                    dec["reason"] = "render_failed_" + (err or "unknown")
                    dec["note"] = "逐题答案块渲染失败，请按题号在答案卷 PDF 中查阅"
                    dec["block_png"] = ""
                    render_bad.append(dec["qid"])
                else:
                    dec["block_png"] = rel
                    n_png += 1
        finally:
            doc.close()

    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    with OUT_CSV.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        w.writeheader()
        for dec in decisions:
            w.writerow({k: guard(dec.get(k, "")) for k in FIELDS})

    print("BASELINE rows=%d bitmap=%d" % (len(rows), len(bm)))
    print("MANIFEST paired=%d of bitmap (papers with no answer_file)" % paired)
    print("DOCS scanned=%d errors=%d" % (
        len(doc_rows), sum(len(cache[p][2]["errors"]) for p in cache)))
    print("DECISIONS %s" % dict(Counter(x["decision"] for x in decisions)))
    print("REASONS %s" % dict(Counter(x["reason"] for x in decisions)))
    print("MODES %s" % dict(Counter(x.get("anchor_mode", "") for x in decisions
                                    if x["decision"] == "block")))
    print("BLOCK_PNGS %d RENDER_BAD %d" % (n_png, len(render_bad)))
    for tq in ("V2-0d6b8202e9ea-010", "V2-ca0eaceb5d88-001"):
        t = next((x for x in decisions if x["qid"] == tq), None)
        print("TARGET %s -> %s" % (tq, json.dumps({
            k: t.get(k) for k in ("decision", "reason", "method", "page_start",
                                  "page_end", "block_png")
        } if t else {}, ensure_ascii=False)))
    q30 = next((x for x in decisions if x["qnum"] == "30"
                and "Uncertainties-Answers" in x["answer_file"]), None)
    print("Q30_iBLaurel -> %s" % json.dumps({
        k: q30.get(k) for k in ("decision", "reason", "method", "page_start",
                                "page_end", "block_png")
    } if q30 else {}, ensure_ascii=False))
    print("WROTE %s (%d rows)" % (OUT_CSV.name, len(decisions)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
