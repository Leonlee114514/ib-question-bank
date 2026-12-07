"""Forensic detector for m05962: answer-page pseudo questions and glued MCQ crops.

Baseline: m05768 all-bitmap HTML (IB_CHEM_EXPLORER_V2.html, 5553 shipped rows /
865 no-answer-image rows). Writes static, human-auditable CSV evidence consumed
by build_explorer_v2.py:

  data/v2full/ANSWER_PSEUDO_AUDIT.csv     all 865 no-answer rows + decision/evidence
  data/v2full/ANSWER_PSEUDO_EXCLUDE.csv   CONFIRMED answer/note pseudo questions
  data/v2full/GLUED_ANSWER_SPLITS.csv     10 Leak MCQs with Solution split offsets

HIGH-PRECISION design (m05962 "conserve real questions"): a row is excluded only
on one of three independent confirming signals; anything question-like (question
mark, command verb incl. compact no-space text, A-D options, exam-stem noun) is
hard-protected. The bare word "solution(s)" is NOT an answer-section header
(pdftotext audit: 504 plain-language hits vs 11 real "Answers & mark-scheme
notes"). Only line-anchored STRONG section headers count.

GLUED: the 10 "Chem SL Paper 1 Leak" crops contain "Solution:" inline. We do NOT
re-render: the existing crop PNG is the lossless ground truth, so we split it
vertically at the Solution line into stem (top) + answer (bottom). split_offset
is in the ORIGINAL crop's pixel space.
"""
from __future__ import annotations

import csv
import json
import re
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import unquote

import pdfplumber
from PIL import Image

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
csv.field_size_limit(10 ** 7)

ROOT = Path(__file__).resolve().parents[1]
V2 = ROOT / "data" / "v2full"
HTML = ROOT / "IB_CHEM_EXPLORER_V2.html"
BOUNDARIES = V2 / "BOUNDARIES.jsonl"

AUDIT = V2 / "ANSWER_PSEUDO_AUDIT.csv"
EXCLUDE = V2 / "ANSWER_PSEUDO_EXCLUDE.csv"
SPLITS = V2 / "GLUED_ANSWER_SPLITS.csv"

PAYLOAD_RX = re.compile(
    r'<script id="qbank-data" type="application/json">(.*?)</script>', re.S
)

# STRONG answer-section headers: LINE-ANCHORED, explicit phrases only. "solution"
# in a sentence ("The solution was heated...") never matches. Bare "solutions?"
# is deliberately EXCLUDED (it is normal chemistry prose, not a section divider).
STRONG_HEADER_RX = re.compile(
    r"(?im)^\s*\d{0,3}\s*[.)|:\-]?\s*"
    r"(?:"
    r"answers?\s*(?:&|and)?\s*mark.?scheme(?:\s*notes)?|"
    r"full\s+mark.?scheme(?:\s*with\s+reasoning)?|"
    r"mark.?scheme(?:\s*notes)?|"
    r"answers?\s*(?:&|and)?\s*explanations?|"
    r"answer\s*key(?:\s*with\s*explanations)?|"
    r"mcq\s+answer\s+key|"
    r"explanations?\s*[—–-]\s*including\s+why|"
    r"part\s+expected\s+answer|"
    r"worked\s+solutions?|"
    r"solutions?\s*(?:to|&|and)\s*(?:the\s+)?(?:practice\s+)?questions?"
    r")\b"
)

QUESTION_VERB_RX = re.compile(
    r"(?i)\b(?:what|which|why|how|when|where|calculate|state|explain|deduce|"
    r"express|determine|suggest|describe|identify|define|outline|compare|"
    r"predict|draw|write|show|find|name|give|list|sketch|annotate|comment|"
    r"justify|assess|evaluate|discuss|construct|plot|label|complete|estimate|"
    r"compute|formulate|consider|select|choose|indicate|derive|convert|balance)\b"
)
# Compact (space-stripped) command verb at the very start, e.g. native_fallback
# "Q3.Calculatethepercentageuncertainty..." -> "q3.calculate...". Protects the
# real 56px short questions that pdftotext flattened into one token.
COMPACT_VERB_RX = re.compile(
    r"^(?:q?\d{1,2}[.)]\s*)?"
    r"(?:what|which|why|how|when|where|calculate|state|explain|deduce|express|"
    r"determine|suggest|describe|identify|define|outline|compare|predict|draw|"
    r"write|show|find|name|give|list|sketch|annotate|comment|justify|assess|"
    r"evaluate|discuss|construct|plot|label|complete|estimate|compute|formulate|"
    r"consider|select|choose|indicate|derive|convert|balance)",
    re.I,
)
PROTECT_NOUN_RX = re.compile(
    r"(?i)\b(?:a\s+student|a\s+sample|the\s+following|the\s+graph|the\s+diagram|"
    r"the\s+table|consists\s+of|is\s+shown|are\s+shown|has\s+the\s+following|"
    r"according\s+to|a\s+mixture|a\s+solution|an?\s+atom|an?\s+element)\b"
)
ABCD_RX = re.compile(
    r"(?is)\bA[.)]\s*.{0,500}?\bB[.)]\s*.{0,500}?\bC[.)]\s*.{0,500}?\bD[.)]"
)
# Only DASH-delimited "N. C — ..." answer-key notes. "21. A fuel cell..." is a
# real question and must NOT match (no dash right after the letter).
LETTER_ANSWER_RX = re.compile(r"^\s*\d{1,2}\.\s*([A-Da-d])\s*[—–-]\s+")
# Answer-book item: "11. [3] (a) ...", "15.[2] • ...", or a bare "B — ..."
# explanation that continues the previous item. Real exam questions put marks at
# the END ("Calculate A_r. [3]"), never immediately after the number.
ANSWER_ITEM_RX = re.compile(r"^\s*(?:\d{1,2}\s*[.)]?\s*\[\s*\d+\s*\]|[A-D]\s*[—–-]\s+)")
# Two genuine short questions that pdftotext flattened; verified visually from
# their stem text. Everything else in the <120px non-question bin is a note.
THIN_KEEP_QIDS = {
    "V2-ca4a62a8a31d-022",  # "Q22. A cube has side ... cm. Calculate surface area with uncertainty. [HL]"
    "V2-0ef59a2e6150-015",  # "15. Equal volumes of H2, He and CO2 ... contain equal:"
}
MARK_LANG_RX = re.compile(
    r"(?i)\baward\b|«|»|✔|√|\baccept\b|\breject\b|do\s+not\s+allow|"
    r"\bmax\s*\d*\s*marks?\b|\[\s*\d+\s*\]"
)
SOLUTION_WORD_RX = re.compile(r"(?i)^solution[:：]?$")


def guard(s: object) -> str:
    """CSV formula-injection guard; keep evidence readable."""
    t = "" if s is None else str(s)
    return "'" + t if t[:1] in {"=", "+", "-", "@"} else t


def jload_payload() -> tuple[list[str], list[list], dict]:
    h = HTML.read_text(encoding="utf-8")
    m = PAYLOAD_RX.search(h)
    if not m:
        raise SystemExit("FATAL: qbank-data payload not found in " + str(HTML))
    d = json.loads(m.group(1))
    return list(d["cols"]), list(d["rows"]), d


def pdfpath(p: object) -> Path:
    s = unquote(str(p or ""))
    s = re.sub(r"^file:/+", "", s)
    return Path(s)


def boundary_index() -> dict[tuple[str, int], dict]:
    idx: dict[tuple[str, int], dict] = {}
    for line in BOUNDARIES.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        b = json.loads(line)
        try:
            idx[(str(b.get("file", "")), int(b.get("qnum", 0)))] = b
        except (TypeError, ValueError):
            continue
    return idx


def is_glued(file_name: str) -> bool:
    return "leak" in file_name.lower()


def answer_section_start(heads: list[int]) -> int:
    """First page of the LAST contiguous header cluster = real answer section.

    iBLaurel booklets mention "MARK-SCHEME" / "Answers" in the front matter or
    table of contents (e.g. p4 of the isotopes booklet, p2 of the moles booklet)
    while the genuine answer section is a cluster of header pages at the END
    (p12,p13 / p29..p34). Using min(heads) would classify every practice question
    after the TOC as answer prose. Clusters allow a 2-page gap because a long
    answer section repeats the header only on some pages.
    """
    if not heads:
        return 0
    hs = sorted({int(h) for h in heads if h})
    if not hs:
        return 0
    start = hs[-1]
    for i in range(len(hs) - 2, -1, -1):
        if hs[i + 1] - hs[i] <= 2:
            start = hs[i]
        else:
            break
    return start


def questionish(stem: str) -> tuple[bool, str]:
    if "?" in stem or "？" in stem:
        return True, "qmark"
    m = QUESTION_VERB_RX.search(stem[:200])
    if m:
        return True, "verb:" + m.group(0).lower()
    compact = re.sub(r"\s+", "", stem[:200]).lower()
    mc = COMPACT_VERB_RX.match(compact)
    if mc:
        return True, "compact_verb:" + mc.group(0)[:18]
    m = PROTECT_NOUN_RX.search(stem[:200])
    if m:
        return True, "noun:" + m.group(0).lower()
    if ABCD_RX.search(stem):
        return True, "abcd_options"
    return False, ""


def hard_question(stem: str) -> bool:
    """Strict protection for rows AFTER a genuine answer-section divider.

    A stray word match is not enough: "Electrons ... return to a lower state"
    matches verb:state but is declarative answer prose, not a question. Only
    an interrogative, a command verb at the very start (qnum-stripped,
    space-insensitive), A-D options, or a canonical exam-stem noun counts.
    """
    if "?" in stem or "？" in stem:
        return True
    if ABCD_RX.search(stem):
        return True
    if PROTECT_NOUN_RX.search(stem[:200]):
        return True
    s = re.sub(r"\s+", "", stem[:140]).lower()
    s = re.sub(r"^q?\d{1,2}[.)\]:]?\s*", "", s)
    return bool(re.match(
        r"^(?:what|which|why|how|when|where|calculate|state|explain|deduce|"
        r"express|determine|suggest|describe|identify|define|outline|compare|"
        r"predict|draw|write|show|find|name|give|list|sketch|annotate|comment|"
        r"justify|assess|evaluate|discuss|construct|plot|label|complete|estimate|"
        r"compute|formulate|consider|select|choose|indicate|derive|convert|balance)",
        s,
    ))


def answer_headers(pdf: Path) -> tuple[list[int], str]:
    """Explicit answer-section header pages via pdftotext (fast, line-anchored)."""
    heads: list[int] = []
    sample = ""
    if not pdf.is_file():
        return heads, sample
    r = subprocess.run(
        ["pdftotext", "-layout", "-enc", "UTF-8", str(pdf), "-"],
        capture_output=True,
    )
    pages = r.stdout.decode("utf-8", "replace").split("\f")
    for pno, txt in enumerate(pages, 1):
        m = STRONG_HEADER_RX.search(txt)
        if m:
            heads.append(pno)
            if not sample:
                sample = " ".join(m.group(0).split())[:120]
    return heads, sample


def solution_tops(pdf: Path) -> tuple[dict[int, list[float]], dict[int, float]]:
    """Solution word tops and page heights, both in PDF point space."""
    out: dict[int, list[float]] = defaultdict(list)
    heights: dict[int, float] = {}
    if not pdf.is_file():
        return out, heights
    with pdfplumber.open(str(pdf)) as doc:
        for pno, page in enumerate(doc.pages, 1):
            heights[pno] = float(page.height)
            try:
                words = page.extract_words() or []
            except Exception:
                words = []
            for w in words:
                if SOLUTION_WORD_RX.match(str(w.get("text", "")).strip()):
                    try:
                        out[pno].append(float(w.get("top", 0)))
                    except (TypeError, ValueError):
                        pass
    for pno in out:
        out[pno] = sorted(set(out[pno]))
    return out, heights


def choose_solution_top(
    q: int, b: dict, tops: dict[int, list[float]]
) -> tuple[int, float | None, str]:
    pno = int(b.get("page_start") or 0)
    y0 = float(b.get("y_start") or 0)
    y1 = float(b.get("y_end") or 0)
    pend = int(b.get("page_end") or pno)
    c = [t for t in tops.get(pno, []) if t > y0 + 3]
    if pend == pno and y1 > y0:
        c = [t for t in c if t < y1 - 3]
    if c:
        return pno, float(c[0]), "solution-word-after-qstart"
    fallback = [t for t in tops.get(pno, []) if t > y0]
    if fallback:
        return pno, float(fallback[0]), "solution-word-fallback"
    return pno, None, "no-solution-word"


def split_offset_px(b: dict, sol_top: float | None, page_h: float, crop_h: int) -> int:
    """Pixel row in the ORIGINAL stitched crop where the Solution line begins."""
    if sol_top is None:
        return 0
    H = round(page_h * 2.0)  # segment_v2.py --scale default=2.0
    y_start = float(b.get("y_start") or 0)
    crop_y0 = max(0, int(y_start / page_h * H) - 8)
    sol_y = int(sol_top / page_h * H) - 16
    off = sol_y - crop_y0
    return max(80, min(max(80, crop_h - 80), off))


def write_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: guard(r.get(k, "")) for k in fields})


def main() -> int:
    cols, R, _ = jload_payload()
    C = {k: i for i, k in enumerate(cols)}
    b_index = boundary_index()
    noans = [r for r in R if not str(r[C["anscrop"]]).strip()]
    print("BASELINE rows=%d no_answer_img=%d cols=%d" % (len(R), len(noans), len(cols)))

    by_pdf: dict[str, list[list]] = defaultdict(list)
    for r in noans:
        by_pdf[str(pdfpath(r[C["pdf"]]))].append(r)
    headers_by_pdf: dict[str, tuple[list[int], str]] = {}
    for p in sorted(by_pdf):
        headers_by_pdf[p] = answer_headers(Path(p))
    print("HEADER_SCAN done files=%d with_headers=%d" % (
        len(by_pdf), sum(1 for h, _ in headers_by_pdf.values() if h)
    ))

    leak_rows = [r for r in noans if is_glued(str(r[C["file"]]))]
    leak_pdf = pdfpath(leak_rows[0][C["pdf"]]) if leak_rows else None
    sol_tops, page_heights = solution_tops(leak_pdf) if leak_pdf else ({}, {})
    print("LEAK rows=%d pdf=%s solution_pages=%s" % (
        len(leak_rows), leak_pdf.name if leak_pdf else "",
        {k: len(v) for k, v in sol_tops.items()},
    ))

    audit: list[dict] = []
    exclude: list[dict] = []
    splits: list[dict] = []

    for r in noans:
        qid = str(r[C["id"]])
        file_name = str(r[C["file"]])
        try:
            qnum = int(r[C["qnum"]])
        except (TypeError, ValueError):
            qnum = 0
        stem = str(r[C["q"]] or "")
        crop_rel = str(r[C["crop"]] or "")
        crop = ROOT / crop_rel
        try:
            w, h = Image.open(crop).size
        except Exception:
            w, h = 0, 0
        b = b_index.get((file_name, qnum), {})
        pstart = int(b.get("page_start") or r[C["page"]] or 0)
        y_start = float(b.get("y_start") or 0)
        y_end = float(b.get("y_end") or 0)
        pend = int(b.get("page_end") or pstart)
        pdfp = str(pdfpath(r[C["pdf"]]))
        heads, hsample = headers_by_pdf.get(pdfp, ([], ""))
        first_header = answer_section_start(heads)
        after_header = bool(first_header and pstart >= first_header)

        qq, qwhy = questionish(stem)
        has_opts = bool(ABCD_RX.search(stem))
        letter = bool(LETTER_ANSWER_RX.search(stem))
        mark_lang = bool(MARK_LANG_RX.search(stem))
        thin = bool(0 < h < 120)

        decision, reason, evidence = "KEEP", "", ""
        if is_glued(file_name):
            decision = "GLUED"
            sol_page, sol_top, sol_method = choose_solution_top(qnum, b, sol_tops)
            page_h = float(page_heights.get(sol_page, 841.9))
            off = split_offset_px(b, sol_top, page_h, h)
            stem_crop = str(Path("data/v2full/glued_questions") / crop.parent.name / ("q%03d_stem.png" % qnum)).replace("\\", "/")
            answer_crop = str(Path("data/v2full/glued_answers") / crop.parent.name / ("q%03d_answer.png" % qnum)).replace("\\", "/")
            reason = "solution-anchor-split"
            evidence = json.dumps({
                "solution_page": sol_page, "solution_top": sol_top,
                "solution_method": sol_method, "split_offset": off,
                "crop_h": h,
                "boundary": {"page_start": pstart, "y_start": y_start, "page_end": pend, "y_end": y_end},
            }, ensure_ascii=False)
            splits.append({
                "qid": qid, "file": file_name, "qnum": qnum,
                "page_start": pstart, "y_start": y_start,
                "page_end": pend, "y_end": y_end,
                "pdf": pdfp, "crop_original": crop_rel,
                "solution_page": sol_page, "solution_top": sol_top or "",
                "solution_method": sol_method, "split_offset": off,
                "crop_w": w, "crop_h": h,
                "stem_crop": stem_crop, "answer_crop": answer_crop,
                "note": "题干图只含 Solution 之前；答案图从 Solution 起，揭示答案时显示",
            })
        elif letter:
            # S1: explicit "N. C — ..." answer-key note. Checked BEFORE
            # questionish, because answer explanations may contain verbs.
            decision, reason = "PSEUDO", "letter_answer"
            evidence = "explicit N. X — explanatory answer note (dash-delimited)"
        elif after_header and ANSWER_ITEM_RX.search(stem):
            # S2: after a genuine answer-section divider, a marks-first item
            # "11. [3] (a) ..." / "15.[2] • ..." / bare "B — ...". Real exam
            # questions put [N] at the END, never right after the number.
            # Checked before questionish: answer prose contains which/name/etc.
            decision, reason = "PSEUDO", "answer_item"
            evidence = "after strong header p%d; marks-first answer note; header=%s" % (first_header, hsample)
        elif after_header and not hard_question(stem) and 0 < h < 400:
            # S3: after a genuine answer-section divider, short answer prose that
            # is NOT a hard question. "Electrons absorb energy..." matches a verb
            # anywhere but is declarative, so the loose questionish() is not
            # enough here; hard_question() requires an interrogative / leading
            # command verb / A-D options / exam-stem noun.
            decision, reason = "PSEUDO", "answer_section"
            evidence = "page>=strong-header page %d; short non-hard-question answer prose; header=%s" % (first_header, hsample)
        elif thin and not qq and not has_opts and qid not in THIN_KEEP_QIDS:
            # S4: thin non-question note/fragment ("1. calcium blood",
            # "xx 1.Settinguptwo...", common-mistake bullet). Two verified
            # real compact questions are whitelisted above.
            decision, reason = "PSEUDO", "thin_note"
            evidence = "height<120px; no ?/verb/ABCD%s; not a whitelisted compact real question" % (
                " + markscheme language" if mark_lang else ""
            )
        else:
            keep_why = []
            if qq:
                keep_why.append("questionish=" + qwhy)
            if has_opts:
                keep_why.append("abcd_options")
            if not after_header and first_header:
                keep_why.append("before_answer_header")
            if h >= 400:
                keep_why.append("tall_crop")
            if letter:
                keep_why.append("letter_but_questionish")
            evidence = ";".join(keep_why) or "no strong pseudo-answer signal"

        row = {
            "qid": qid, "file": file_name, "qnum": qnum,
            "page_start": pstart, "page_end": pend,
            "y_start": y_start, "y_end": y_end,
            "crop": crop_rel, "crop_w": w, "crop_h": h,
            "pdf": pdfp, "answer_header_pages": ",".join(map(str, heads)),
            "first_answer_header": first_header, "answer_header_sample": hsample,
            "after_answer_header": int(after_header),
            "questionish": int(qq), "questionish_reason": qwhy,
            "abcd_options": int(has_opts), "letter_answer": int(letter),
            "mark_lang": int(mark_lang), "stem0": " ".join(stem[:220].split()),
            "decision": decision, "reason": reason, "evidence": evidence,
        }
        audit.append(row)
        if decision == "PSEUDO":
            exclude.append(row)

    write_csv(AUDIT, audit, [
        "qid", "file", "qnum", "page_start", "page_end", "y_start", "y_end",
        "crop", "crop_w", "crop_h", "pdf", "answer_header_pages",
        "first_answer_header", "answer_header_sample", "after_answer_header",
        "questionish", "questionish_reason", "abcd_options", "letter_answer",
        "mark_lang", "stem0", "decision", "reason", "evidence",
    ])
    write_csv(EXCLUDE, exclude, [
        "qid", "file", "qnum", "page_start", "crop", "crop_h", "reason",
        "answer_header_pages", "first_answer_header", "questionish_reason",
        "stem0", "evidence",
    ])
    write_csv(SPLITS, splits, [
        "qid", "file", "qnum", "page_start", "y_start", "page_end", "y_end",
        "pdf", "crop_original", "solution_page", "solution_top",
        "solution_method", "split_offset", "crop_w", "crop_h",
        "stem_crop", "answer_crop", "note",
    ])

    cnt = Counter(x["decision"] for x in audit)
    print("DECISIONS", dict(cnt))
    print("EXCLUDE", len(exclude), "by_reason", dict(Counter(x["reason"] for x in exclude)))
    print("EXCLUDE by_src_file", Counter(x["file"] for x in exclude).most_common(12))
    print("SPLITS", len(splits), "missing_solution", sum(1 for x in splits if not x["solution_top"]))
    print("WROTE", AUDIT.relative_to(ROOT), len(audit), "rows")
    print("WROTE", EXCLUDE.relative_to(ROOT), len(exclude), "rows")
    print("WROTE", SPLITS.relative_to(ROOT), len(splits), "rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
