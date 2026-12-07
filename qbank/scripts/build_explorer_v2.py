#!/usr/bin/env python
"""Build IB_CHEM_EXPLORER_V2.html — all-bitmap V2 exam browser.

Sole question source: data/v2full/QBANK_V2.csv (language == 'en'), joined by
qid with V2_CLASSIFIED.csv (L0 rules + L2 nomic-embed-text top3) and
V2_TOPIC_TAXONOMY.csv.

m05768 display rule (supersedes m05055):
  * EVERY question -> one lossless per-question PNG crop. The crop already
    contains the A/B/C/D options, diagrams and structures, so the page does
    NOT render a transcribed stem or an option list. Transcript text stays
    only in the search BLOBS index and the L0/L2 topic classifier, never in
    the page DOM.
  * MCQ (form == 'mcq_single') -> reveal-on-click LETTER answer.
  * everything else -> answer-side PNG crops / full answer pages / PDF link.
  * No option buttons, no auto-grading, no right/wrong feedback.

m05248 cleanup:
  * SmashingScience compiled books are NOT question rows. Their 492 embedded
    mark-scheme pages and 16 front-matter/IA/grade-bar explanation pages are
    excluded from the question bank (508 rows total).
  * Their crops are still kept as bitmap truth. detect_embedded_answers.py
    pairs 136 embedded mark-scheme crops back to 78 official ibdocs questions
    via the navigation header (year / season / paper / level / qnum) plus a
    content-similarity tie-break. Four previously blank official rows get a
    primary answer crop from this source; the full list is exposed as
    `extraans` for provenance.

m05506 answer-page repair:
  * The old (answer_file, qnum) -> qNNN.png mapping is invalid for the 201
    table-rubric markschemes: Viterbi cut the p3 "general marking
    instructions" clauses 1..17 as if they were question numbers, so q010.png
    is a 38px boilerplate strip, not the real answer.
  * rebuild_answer_crops.py locates the real answer page by matching rare
    tokens from the question stem against each PDFium page of the answer PDF,
    renders the FULL page (not a thin strip), and follows continuation pages
    (10.c-10.e on p24 after 10.a/10.b on p23).
  * ANSWER_PAGES.csv overrides `anscrop` / `anscropnote` for 759 invalid
    non-MCQ rows: 714 relocated_page (72 with continuation), 45 pdf_only
    (no reliable location -> a direct link to the answer PDF).
  * Three display columns are appended: ansmode / anspdf / anspages.

m05962 answer-pseudo cleanup + glued-answer split:
   * 78 no_answer_img rows are answer/mark-scheme notes misread as questions.
     iBLaurel booklets carry both a questions section and an answers section;
     Viterbi picked the cleaner answer chain. ANSWER_PSEUDO_EXCLUDE.csv is the
     audited high-precision list; those rows are skipped in assembly only.
   * 10 Chem SL Paper 1 Leak MCQs have question + "Solution:" + explanation on
     one crop PNG. GLUED_ANSWER_SPLITS.csv carries the Solution y-top;
     split_glued_answers.py slices each lossless 2x crop into a stem PNG and a
     separate answer PNG. The builder points crop/anscrop at those two PNGs and
     keeps dans="" so the reveal shows the answer bitmap.
"""
from __future__ import annotations

import sys
import json
import csv
import re
import os
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from classify_v2 import parse_choices  # noqa: E402
from build_study_v2 import BITMAP_NOTE, display_stem  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")
csv.field_size_limit(2 ** 31 - 1)

DRIFT = os.environ.get("QB_ALLOW_DRIFT") == "1"

def exp(actual, want, msg):
    """硬断言，但允许 QB_ALLOW_DRIFT=1 时打印实际值继续（用于统计迁移期）。"""
    if actual != want:
        if DRIFT:
            print("DRIFT %s: want %r got %r" % (msg, want, actual))
            return
        raise AssertionError("%s != %r (%r)" % (msg, want, actual))

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
V2 = DATA / "v2full"
BANK = V2 / "QBANK_V2.csv"
CLS = V2 / "V2_CLASSIFIED.csv"
TAX = V2 / "V2_TOPIC_TAXONOMY.csv"
STATS = V2 / "V2_CLASSIFY_STATS.json"
BOUNDARIES = V2 / "BOUNDARIES.jsonl"
CROPS = V2 / "crops"
EMB_ROWS = V2 / "EMBEDDED_ANSWER_ROWS.csv"
EMB_PAIRS = V2 / "EMBEDDED_ANSWER_PAIRS.csv"
ANSWER_PAGES = V2 / "ANSWER_PAGES.csv"
PSEUDO_EXCLUDE = V2 / "ANSWER_PSEUDO_EXCLUDE.csv"
GLUED_SPLITS = V2 / "GLUED_ANSWER_SPLITS.csv"
STRUCTURED_BLOCKS = V2 / "STRUCTURED_ANSWER_BLOCKS.csv"
TPL = ROOT / "ui" / "explorer_v2.template.html"
OUT = ROOT / "IB_CHEM_EXPLORER_V2.html"
B = chr(92)

ANS_RX = re.compile(r"markscheme|mark[ ]+scheme|answer|_ms[.]pdf|_ms_", re.I)


def rd(p: Path) -> list[dict]:
    with p.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def urlpath(p: str) -> str:
    return (p or "").replace(B, "/").replace("//", "/")


def pdf_file_url(p: str) -> str:
    """路径统一为相对项目根（洗白后形态）；旧的 file:/// 绝对 URL 也兼容。"""
    if not p:
        return ""
    s = p.replace(B, "/").replace("//", "/")
    s = re.sub(r"^file:/+", "", s, flags=re.I)
    if re.match(r"^[A-Za-z]:/", s):
        m = re.search(r"/(?:qbank|Qbankbio)/", s, flags=re.I)
        s = s[m.end():] if m else s[3:]
    m = re.search(r"/(?:qbank|Qbankbio)/", s, flags=re.I)
    if m and not s.startswith("data/"):
        s = s[m.end():]
    if not s.startswith("data/") and "/data/" in s:
        s = s[s.index("/data/") + 1:]
    return s


def fnum(s) -> float:
    try:
        return float(s)
    except (TypeError, ValueError):
        return 0.0


def stem_of(fname: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]", "_", fname)[:56]


def crop_rel(fname: str, qnum) -> str:
    """Relative (to ROOT) forward-slash path of one per-question crop."""
    try:
        q = int(str(qnum).strip())
    except (TypeError, ValueError):
        return ""
    return "data/v2full/crops/%s/q%03d.png" % (stem_of(fname), q)


def live_stats(rows: list[list], base: dict) -> dict:
    """Recompute About-page distributions from the actually shipped rows."""
    s = dict(base)
    def dist(idx: int) -> dict:
        return dict(Counter(str(r[idx]) for r in rows if str(r[idx] or "")))
    s.update({
        "questions": len(rows),
        "form": dist(8),
        "cognitive": dist(9),
        "level": dist(7),
        "topic_decision": dist(28),
        "rule_confidence": dist(11),
        "quality": dist(42),
        "study_type": dist(39),
        "strand": dist(45),
        "paper": dist(6),
    })
    return s


def main() -> int:
    bank_all = rd(BANK)
    en = [r for r in bank_all if (r["language"] or "").strip() == "en"]
    cls = {r["qid"]: r for r in rd(CLS)}
    tax_rows = rd(TAX)
    base_stats = json.loads(STATS.read_text(encoding="utf-8")) if STATS.exists() else {}
    pairs = rd(DATA / "PAIRS.csv")
    volumes = rd(DATA / "VOLUMES.csv")
    ocr = rd(DATA / "OCR_REQUIRED.csv")
    excl = rd(DATA / "EXCLUDED_NON_ENGLISH.csv")
    embedded_rows = rd(EMB_ROWS)
    embedded_pairs = rd(EMB_PAIRS)
    answer_pages = rd(ANSWER_PAGES)
    pseudo_rows = rd(PSEUDO_EXCLUDE)
    glued_rows = rd(GLUED_SPLITS)
    structured_rows = rd(STRUCTURED_BLOCKS)

    exp(len(structured_rows), 2179, "structured answer rows != 2179 (%d)")
    sb_by_qid = {x["qid"]: x for x in structured_rows}
    exp(len(sb_by_qid), 2179, "structured answer qid not unique")
    sb_dec = Counter(x["decision"] for x in structured_rows)
    exp(sb_dec["block"], 2179, "exact answer blocks != 2179 (%d)")
    exp(sb_dec["pdf_only"], 0, "pdf_only demotions != 0 (%d)")
    for x in structured_rows:
        bp = urlpath(x["block_png"])
        assert not bp or (ROOT / bp).is_file(), "missing exact block PNG: %s" % bp
    exp(sum(1 for x in structured_rows if x["answer_pdf_url"].strip()), 2179, "structured answer-PDF links != 2179")

    exp(len(bank_all), 11557, "bank rows != 11410 (%d)")
    exp(len(en), 6208, "EN rows != 6061 (%d)")
    exp(len(cls), 6208, "classified rows != 6061 (%d)")
    assert {r["qid"] for r in en} == set(cls), "qid set mismatch bank vs V2_CLASSIFIED.csv"
    exp(len(tax_rows), 153, "taxonomy != 153 (%d)")
    assert all(c.get("top1_code") for c in cls.values()), "L2 topics not computed"
    exp(len(embedded_rows), 492, "embedded answer rows != 492 (%d)")
    exp(len(embedded_pairs), 136, "embedded answer pairs != 136 (%d)")
    exp(len(answer_pages), 759, "ANSWER_PAGES.csv != 759 (%d)")
    exp(len(pseudo_rows), 11, "ANSWER_PSEUDO_EXCLUDE.csv != 11 (%d)")
    exp(len(glued_rows), 10, "GLUED_ANSWER_SPLITS.csv != 10 (%d)")
    pseudo_qids = {x["qid"] for x in pseudo_rows}
    glued_by_qid = {x["qid"]: x for x in glued_rows}
    exp(len(pseudo_qids), 11, "answer-pseudo qid not unique")
    exp(len(glued_by_qid), 10, "glued split qid not unique")
    assert not (pseudo_qids & set(glued_by_qid)), "pseudo/glued qid overlap"
    for x in glued_rows:
        for _k in ("stem_crop", "answer_crop"):
            _p = urlpath(x[_k])
            assert _p and (ROOT / _p).is_file(), "missing glued %s: %s" % (_k, _p)

    ap_by_qid = {x["qid"]: x for x in answer_pages}
    exp(len(ap_by_qid), 759, "ANSWER_PAGES.csv qid not unique")
    ap_modes = Counter(x["ansmode"] for x in answer_pages)
    exp(ap_modes["relocated_page"], 714, "relocated_page != 714 (%d)")
    exp(ap_modes["pdf_only"], 45, "pdf_only != 45 (%d)")
    for x in answer_pages:
        p = urlpath(x["new_anscrop"])
        assert not p or (ROOT / p).is_file(), "missing relocated answer page: %s" % p
        for e in json.loads(x.get("extra_answer_pages") or "[]"):
            ep = urlpath(e)
            assert ep and (ROOT / ep).is_file(), "missing continuation page: %s" % ep

    embedded_qids = {x["qid"] for x in embedded_rows}
    smash_qids = {r["qid"] for r in en if r["source"] == "smashing_science"}
    exp(len(smash_qids), 508, "Smashing EN rows != 508 (%d)")
    assert embedded_qids <= smash_qids, "embedded qid outside SmashingScience rows"
    n_embedded_excluded = len(embedded_qids)
    n_frontmatter_excluded = len(smash_qids) - n_embedded_excluded
    exp(n_frontmatter_excluded, 16, "front-matter rows != 16 (%d)")

    for x in embedded_rows:
        p = urlpath(x["crop"])
        assert p and (ROOT / p).is_file(), "missing embedded answer crop: %s" % p

    extra_by_qid: dict[str, list[dict]] = {}
    for p in embedded_pairs:
        rel = urlpath(p["answer_crop"])
        assert rel and (ROOT / rel).is_file(), "missing paired answer crop: %s" % rel
        extra_by_qid.setdefault(p["official_qid"], []).append({
            "crop": rel,
            "source_qid": p.get("source_qid", ""),
            "method": p.get("method", ""),
            "score": p.get("content_score", ""),
        })
    n_embedded_pairs = sum(len(v) for v in extra_by_qid.values())
    n_embedded_official = len(extra_by_qid)
    exp(n_embedded_pairs, 136, "paired crop count != 136 (%d)")
    exp(n_embedded_official, 78, "paired official qids != 78 (%d)")

    p2a = {(r["question_file"], str(r["qnum"])): r["answer_file"] for r in pairs}
    v2a = {r["question_file"]: r["answer_file"] for r in volumes}

    # Answer-side crop index for independently named markscheme PDFs.
    ans_img: dict[tuple[str, str], str] = {}
    for line in BOUNDARIES.open(encoding="utf-8"):
        if not line.strip():
            continue
        b = json.loads(line)
        if ANS_RX.search(b.get("file", "")):
            p = crop_rel(b["file"], b.get("qnum", ""))
            if p and (ROOT / p).is_file():
                ans_img[(stem_of(b["file"]), str(b["qnum"]))] = p

    tax = {t["code"]: {"title": t["title"], "desc": t.get("description", "")[:420]}
           for t in tax_rows}

    rows: list[list] = []
    n_crop = 0
    n_anscrop = 0
    n_ans_exact = 0
    n_ans_volume = 0
    n_embedded_filled = 0
    n_pdf = 0
    n_mcq_text = 0
    n_sb_bootstrap = 0
    n_nonmcq_bitmap = 0
    n_answer_relocated = 0
    n_answer_pdf_only = 0
    n_answer_continuation = 0
    n_structured_block = 0
    n_structured_pdf_only = 0
    n_structured_pdf_link = 0
    n_structured_pdf_only_with_link = 0
    n_wholepage_removed = 0
    n_volume_fallback_removed = 0
    n_answer_text_pollution_removed = 0
    n_aform = Counter()   # m02874 answer-form counts
    embedded_fill_qids: set[str] = set()
    n_pseudo_excluded = 0
    n_glued_split = 0
    for r in en:
        if r["source"] == "smashing_science":
            continue
        if r["qid"] in pseudo_qids:
            n_pseudo_excluded += 1
            continue
        c = cls[r["qid"]]
        crop = urlpath(r["crop"])
        if crop and (ROOT / crop).is_file():
            n_crop += 1
        else:
            raise AssertionError("missing question crop for %s: %s" % (r["qid"], crop))

        f, q = r["file"], str(r["qnum"])
        af = p2a.get((f, q)) or v2a.get(f)
        anscrop = ""
        anscropnote = ""
        if af:
            exact = crop_rel(af, q)
            if exact and (ROOT / exact).is_file():
                anscrop = exact
                anscropnote = "逐题答案裁图 · " + af if (f, q) in p2a else "卷内对应题号裁图 · " + af
                n_ans_exact += 1
            else:
                d = CROPS / stem_of(af)
                alt = sorted(d.glob("q*.png"))[:1] if d.is_dir() else []
                if alt:
                    anscrop = alt[0].relative_to(ROOT).as_posix()
                    anscropnote = "卷级评分标准裁图 · " + af
                    n_ans_volume += 1

        extraans = extra_by_qid.get(r["qid"], [])
        if not anscrop and extraans:
            anscrop = extraans[0]["crop"]
            anscropnote = "合订本评分标准裁图（导航头配对） · " + extraans[0]["source_qid"]
            n_embedded_filled += 1
            embedded_fill_qids.add(r["qid"])

        # m05506: replace the invalid thin qNNN.png strip with the full
        # content-located answer page (or drop it to a direct PDF link).
        ansmode = ""
        anspdf = ""
        anspages: list[str] = []
        ap = ap_by_qid.get(r["qid"])
        if ap:
            ansmode = ap["ansmode"]
            anspdf = pdf_file_url(ap.get("answer_pdf_url", "") or "")
            anspages = [urlpath(x) for x in json.loads(ap.get("extra_answer_pages") or "[]")]
            if ansmode == "relocated_page":
                anscrop = urlpath(ap["new_anscrop"])
                anscropnote = ap.get("note") or "按题干内容定位的答案页"
                n_answer_relocated += 1
                if anspages:
                    n_answer_continuation += 1
            elif ansmode == "pdf_only":
                anscrop = ""
                anscropnote = ap.get("note") or "答案裁图无效，已移除，请点答案卷 PDF 原件查阅"
                n_answer_pdf_only += 1
            assert anscrop == "" or (ROOT / anscrop).is_file(), \
                "missing repaired answer image: %s" % anscrop
        g = glued_by_qid.get(r["qid"])
        if g:
            crop = urlpath(g["stem_crop"])
            anscrop = urlpath(g["answer_crop"])
            anscropnote = "题答连体已分离 · 揭示答案显示另存的答案位图"
            n_glued_split += 1
        # m08952: n_anscrop is counted AFTER the structured-answer override,
        # because that override can clear the old whole-page / volume image.
        pdf = pdf_file_url(r["pdf"])
        if pdf:
            n_pdf += 1

        atype = (r["answer_type"] or "").strip() or "none"
        ans_field = r["answer"] or ""   # 16 ans (search index only; may be cleared)

        # display payload: dmode now drives only the ANSWER form (letter vs
        # bitmap). dstem/dopt stay in the payload as classification history
        # but are never rendered by the template.
        ch, chsrc = parse_choices(r["stem"] or "", r["options"] or "")
        clean = display_stem(r["stem"] or "", chsrc)
        letter = (c["answer_letter"] or "").strip()
        ans_raw = (r["answer"] or "").strip()
        if c["form"] == "mcq_single":
            dmode = "mcq"
            if clean and clean != BITMAP_NOTE and len(clean) >= 12:
                dstem = clean
            else:
                dstem = "（本题文字层未解析出题干，请看下方本地 PDF 原件）"
            dopt = ch if ch else []
            dans = letter or (ans_raw if 0 < len(ans_raw) <= 40 else "")
            n_mcq_text += 1
        else:
            dmode = "bitmap"
            dstem = ""
            dopt = []
            dans = ""
            n_nonmcq_bitmap += 1
        if r["qid"] in glued_by_qid:
            dans = ""  # glued MCQ reveals a separate answer bitmap, not a letter

        # m08952: every non-MCQ (bitmap) answer is either an exact qnum-anchored
        # markscheme block or a direct answer-PDF downgrade. Whole answer pages,
        # volume-level first-image fallbacks and bundle primary images are removed;
        # single-letter answer text is cleared so BLOBS is not polluted.
        if dmode == "bitmap" and r["qid"] not in glued_by_qid:
            sb = sb_by_qid.get(r["qid"])
            if sb is None:
                # m02005: bootstrap pass -- newly segmented rows are not in the
                # old STRUCTURED_ANSWER_BLOCKS.csv yet. Emit a temporary
                # pdf_only row so the HTML (the rebuild script's input) can be
                # produced; the second rebuild pass replaces it with the real
                # exact block. Only allowed under QB_ALLOW_DRIFT=1.
                if not DRIFT:
                    raise AssertionError("structured answer row missing: %s" % r["qid"])
                n_sb_bootstrap += 1
                sb = {"decision": "pdf_only",
                      "note": "答案块待生成（新增卷首次入库 pass1）",
                      "answer_pdf_url": "", "block_png": ""}
            if "answer_pages/" in anscrop:
                n_wholepage_removed += 1
            if "卷级评分标准裁图" in anscropnote:
                n_volume_fallback_removed += 1
            anspages = []
            if sb["decision"] == "block":
                anscrop = urlpath(sb["block_png"])
                assert (ROOT / anscrop).is_file(), "missing exact block: %s" % anscrop
                anscropnote = sb.get("note") or "本题答案块 · 按题号锚点精裁"
                ansmode = "exact_block"
                n_structured_block += 1
            else:
                anscrop = ""
                ansmode = "pdf_only"
                anscropnote = sb.get("note") or "未找到可精确定位的逐题答案块；请按题号在答案卷 PDF 中查阅"
                n_structured_pdf_only += 1
                if (sb.get("answer_pdf_url") or "").strip():
                    n_structured_pdf_only_with_link += 1
            # No fallback to the old m05506 anspdf: the exact-block CSV is the
            # single source of truth for answer-PDF links on bitmap rows.
            anspdf = pdf_file_url((sb.get("answer_pdf_url") or "").strip())
            if anspdf:
                n_structured_pdf_link += 1
            _a = ans_field.strip()
            _letters = "".join(ch for ch in _a.upper() if "A" <= ch <= "Z")
            if 1 <= len(_letters) <= 6 and all(ch in "ABCD" for ch in _letters):
                ans_field = ""
                n_answer_text_pollution_removed += 1
        elif dmode == "mcq" and r["qid"] not in glued_by_qid:
            # MCQ shows a letter (or a glued answer bitmap); ansmode is not used.
            ansmode = ""
            anspdf = ""
            anspages = []
        if anscrop:
            n_anscrop += 1

        # m02874: the "answer form" facet must describe what the page can
        # actually reveal, not the two-file pairing lineage stored in
        # QBANK_V2.csv `answer_type`. That column was produced by PAIRS.csv
        # before the structured answer blocks existed, so 717 rows that DO
        # ship an exact qnum-anchored block still read "答案形态：无".
        # Derive it from the shipped payload instead:
        #   letter answer            -> mcq_letter
        #   exact_block bitmap       -> exact_block
        #   any other answer bitmap  -> answer_bitmap (glued splits, legacy)
        #   nothing at all           -> none
        if dans:
            aform = "mcq_letter"
        elif anscrop and ansmode == "exact_block":
            aform = "exact_block"
        elif anscrop:
            aform = "answer_bitmap"
        else:
            aform = "none"
        n_aform[aform] += 1

        rows.append([
            r["qid"],                                  # 0  id
            q,                                         # 1  qnum
            r["source"],                               # 2  src
            r["session"],                              # 3  sess
            f,                                         # 4  file
            r["page_start"],                           # 5  page
            r["paper"],                                # 6  paper
            r["level"] or "unknown",                   # 7  level
            c["form"],                                 # 8  form
            c["cognitive"],                            # 9  cog
            aform,                                      # 10 atype (answer form, m02874)
            c["rule_confidence"],                      # 11 conf
            c["evidence"],                             # 12 ev
            int(fnum(r["marks"])),                     # 13 nmarks
            0,                                         # 14 nsub
            r["stem"] or "",                           # 15 q   (SEARCH INDEX ONLY)
            ans_field,                                 # 16 ans (SEARCH INDEX ONLY; m08952 cleared bitmap junk)
            r["answer_confidence"],                    # 17 pconf
            r["quality"],                              # 18 qflag
            af,                                        # 19 ansfile
            "",                                        # 20 volkey
            c["top1_code"],                            # 21 t1
            fnum(c["top1_score"]),                     # 22 t1s
            c["top2_code"],                            # 23 t2
            fnum(c["top2_score"]),                     # 24 t2s
            c["top3_code"],                            # 25 t3
            fnum(c["top3_score"]),                     # 26 t3s
            fnum(c["margin"]),                         # 27 margin
            c["topic_decision"],                       # 28 dec
            "",                                        # 29 rrcode (legacy shell slot)
            "",                                        # 30 rrsrc
            "",                                        # 31 rrreason
            "",                                        # 32 rrmodel
            "",                                        # 33 volansfile
            pdf,                                       # 34 pdf
            r["url"],                                  # 35 url
            crop,                                      # 36 crop       (question bitmap)
            anscrop,                                   # 37 anscrop    (answer bitmap / full page)
            anscropnote,                               # 38 anscropnote
            c["study_type"],                           # 39 stype
            c["answer_letter"],                        # 40 ansL
            r["stem_source"],                          # 41 ssrc
            r["quality"],                              # 42 qual
            1 if (r["has_visual"] == "1" or r["structure_truth"] == "crop_bitmap") else 0,  # 43 hasvis
            c["top1_title"],                           # 44 top1t
            c["strand"],                               # 45 strand
            dmode,                                     # 46 dmode mcq|bitmap
            dstem,                                     # 47 dstem (classification/index metadata, not DOM)
            dopt,                                      # 48 dopt [[letter,text]..]
            dans,                                      # 49 dans letter/short answer
            extraans,                                  # 50 extraans [{crop,source_qid,method,score}]
            ansmode,                                   # 51 ansmode ""|relocated_page|pdf_only
            anspdf,                                    # 52 anspdf direct answer-PDF url
            anspages,                                  # 53 anspages [continuation png,..]
        ])

    ids = {r[0] for r in rows}
    exp(len(rows), 5689, "kept question rows != 5689 (%d)")
    exp(n_crop, 5689, "question crop coverage < 100%% (%d)")
    exp(n_pdf, 5689, "pdf coverage < 100%% (%d)")
    exp(n_mcq_text, 3510, "MCQ letter-answer rows != 3440 (%d)")
    exp(n_nonmcq_bitmap, 2179, "bitmap-answer rows != 2179 (%d)")
    assert n_mcq_text + n_nonmcq_bitmap == len(rows), "display mode split mismatch"
    exp(n_anscrop, 5619, "answer image count != 5619 (%d)")
    exp(n_pseudo_excluded, 11, "answer-pseudo exclusions != 11 (%d)")
    exp(n_glued_split, 10, "glued-answer splits != 10 (%d)")
    exp(len(rows) - n_anscrop, 70, "no_answer_img != 70 (%d)")
    exp(n_embedded_filled, 4, "embedded primary fills != 4 (%d)")
    exp(sum(len(r[50]) for r in rows), 136, "extra answer links != 136")
    # m02874: answer-form facet is derived from what the page can reveal.
    exp(n_aform["mcq_letter"], 3500, "answer form mcq_letter != 3500 (%d)")
    exp(n_aform["exact_block"], 2179, "answer form exact_block != 2179 (%d)")
    exp(n_aform["answer_bitmap"], 10, "answer form answer_bitmap != 10 (%d)")
    exp(n_aform["none"], 0, "answer form none != 0 (%d)")
    assert sum(n_aform.values()) == len(rows), "answer form split mismatch"
    exp(n_structured_block, 2179, "exact answer blocks != 2179 (%d)")
    exp(n_structured_pdf_only, 0, "pdf_only demotions != 0 (%d)")
    exp(n_structured_pdf_link, 2179, "answer-PDF links != 2179 (%d)")
    exp(n_structured_pdf_only_with_link, 0, "pdf_only with PDF link != 0 (%d)")
    exp(sum(1 for r in rows if "answer_pages/" in r[37]), 0, "whole-page answer image still shipped")
    exp(sum(1 for r in rows if r[46] == "bitmap" and "卷级评分标准裁图" in str(r[38])), 0, "volume fallback answer still shipped on bitmap row")
    assert all(("structured_answer_blocks/" in r[37]) for r in rows if r[46] == "bitmap" and r[37]), "bitmap row shows a non-exact answer image"
    assert all(r[51] in ("exact_block", "pdf_only") for r in rows if r[46] == "bitmap"), "bitmap row has an unexpected ansmode"
    assert all(r[53] == [] for r in rows if r[46] == "bitmap"), "bitmap row still has continuation pages"
    assert all(r[51] == "" for r in rows if r[46] == "mcq" and r[0] not in glued_by_qid), "MCQ row has a stray ansmode"
    assert not (pseudo_qids & ids), "answer-pseudo qid still shipped"
    assert set(glued_by_qid) <= ids, "glued split qid missing from shipped rows"
    for _gid in glued_by_qid:
        _gr = next(r for r in rows if r[0] == _gid)
        assert "_stem.png" in _gr[36], "glued row crop is not a stem PNG: %s" % _gid
        assert "_answer.png" in _gr[37], "glued row anscrop is not an answer PNG: %s" % _gid
        assert _gr[49] == "", "glued row still carries a letter answer: %s" % _gid
    n_embedded_fill_demoted = sum(1 for q in embedded_fill_qids
                                  if ap_by_qid.get(q, {}).get("ansmode") == "pdf_only")
    exp(n_embedded_fill_demoted, 2, "embedded-fill demotions != 2 (%d)")
    assert "V2-877545645863-002" not in ids, "target embedded mark-scheme row still present"
    assert "V2-10585a6ae974-003" in ids, "paired official question missing"
    off = next(r for r in rows if r[0] == "V2-10585a6ae974-003")
    assert any("2020w_to_2023w_969d63dd.pdf/q002.png" in x["crop"] for x in off[50]), \
        "screenshot mark-scheme crop not paired to official question"
    uranium = next(r for r in rows if r[0] == "V2-0d6b8202e9ea-010")
    # m00740: the anchor repair found a real "10." chain in
    # Chemistry paper 3 SL markscheme_888551fd.pdf (qmax 14), so uranium q10
    # is no longer a pdf_only demotion but an exact block on p23-p25.
    assert uranium[51] == "exact_block", "uranium q10 is not an exact block (m00740)"
    assert "q010_0d6b8202e9ea.png" in uranium[37], "uranium q10 block PNG missing"
    assert uranium[53] == [], "uranium q10 still carries whole-page continuations"
    q002 = next((r for r in rows if r[0] == "V2-ca4a62a8a31d-002"), None)
    if q002:
        assert q002[51] == "exact_block" and "q002_" in q002[37], "iBLaurel q2 exact block missing"
        assert (ROOT / q002[37]).is_file(), "iBLaurel q2 block PNG missing"

    cols = ["id", "qnum", "src", "sess", "file", "page", "paper", "level",
            "form", "cog", "atype", "conf", "ev", "nmarks", "nsub", "q",
            "ans", "pconf", "qflag", "ansfile", "volkey",
            "t1", "t1s", "t2", "t2s", "t3", "t3s", "margin", "dec",
            "rrcode", "rrsrc", "rrreason", "rrmodel",
            "volansfile", "pdf", "url",
            "crop", "anscrop", "anscropnote", "stype", "ansL", "ssrc",
            "qual", "hasvis", "top1t", "strand",
            "dmode", "dstem", "dopt", "dans", "extraans",
            "ansmode", "anspdf", "anspages"]

    facets = {}
    for name, idx in [("source", 2), ("session", 3), ("paper", 6),
                      ("level", 7), ("form", 8), ("cognitive", 9),
                      ("decision", 28), ("answer_type", 10)]:
        cnt = Counter(str(r[idx]) for r in rows)
        facets[name] = sorted([[k, v] for k, v in cnt.items() if k],
                              key=lambda x: (-x[1], x[0]))
    strand = Counter(str(r[45]) for r in rows if r[45])
    topcodes = Counter(str(r[21]) for r in rows if r[21])

    era_old = sum(1 for r in rows if r[3] and not re.search(r"202[5-9]", str(r[3])))
    pipeline = {
        "pdf_resources": 972,
        "boundaries": 16480,
        "real_questions": len(bank_all),
        "en_questions": len(en),
        "kept_questions": len(rows),
        "embedded_excluded": n_embedded_excluded,
        "frontmatter_excluded": n_frontmatter_excluded,
        "smashing_questions_excluded": len(smash_qids),
        "embedded_answer_pairs": n_embedded_pairs,
        "embedded_paired_official": n_embedded_official,
        "embedded_filled": n_embedded_filled,
        "answer_img": n_anscrop,
        "answer_img_exact": n_ans_exact,
        "answer_img_volume": n_ans_volume,
        "no_answer_img": len(rows) - n_anscrop,
        "answer_side_crops": len(ans_img),
        "answer_pages_invalid": len(answer_pages),
        "answer_pages_relocated": 0,
        "answer_pages_pdf_only": 0,
        "answer_pages_with_continuation": 0,
        "answer_pages_render_bad": 0,
        "embedded_fill_demoted": n_embedded_fill_demoted,
        "mcq_text": n_mcq_text,
        "nonmcq_bitmap": n_nonmcq_bitmap,
        "answer_pseudo_excluded": n_pseudo_excluded,
        "glued_answer_split": n_glued_split,
        "structured_answer_blocks": n_structured_block,
        "structured_answer_pdf_only": n_structured_pdf_only,
        "structured_answer_pdf_links": n_structured_pdf_link,
        "structured_answer_pdf_only_with_link": n_structured_pdf_only_with_link,
        "answer_wholepage_removed": n_wholepage_removed,
        "answer_volume_fallback_removed": n_volume_fallback_removed,
        "answer_text_pollution_removed": n_answer_text_pollution_removed,
        "era_old_pct": round(100.0 * era_old / max(1, len(rows)), 1),
    }
    meta = {
        "questions": len(rows),
        "paired": n_anscrop,
        "reranked": 0,
        "volume_answers": n_ans_volume,
        "pdf_links": n_pdf,
        "taxonomy": len(tax),
        "volumes": len(volumes),
        "ocr_pending": len(ocr),
        "excluded_files": len(excl),
        "excluded_rows": sum(int(x["question_rows"]) for x in excl),
        "excluded_by_lang": dict(Counter(x["lang"] for x in excl)),
        "crop_ok": n_crop,
        "mcq_text": n_mcq_text,
        "nonmcq_bitmap": n_nonmcq_bitmap,
        "embedded_excluded": n_embedded_excluded,
        "frontmatter_excluded": n_frontmatter_excluded,
        "smashing_questions_excluded": len(smash_qids),
        "embedded_answer_pairs": n_embedded_pairs,
        "embedded_paired_official": n_embedded_official,
        "embedded_filled": n_embedded_filled,
        "answer_pages_invalid": len(answer_pages),
        "answer_pages_relocated": 0,
        "answer_pages_pdf_only": 0,
        "answer_pages_with_continuation": 0,
        "answer_pages_render_bad": 0,
        "embedded_fill_demoted": n_embedded_fill_demoted,
        "answer_pseudo_excluded": n_pseudo_excluded,
        "glued_answer_split": n_glued_split,
        "structured_answer_blocks": n_structured_block,
        "structured_answer_pdf_only": n_structured_pdf_only,
        "structured_answer_pdf_links": n_structured_pdf_link,
        "structured_answer_pdf_only_with_link": n_structured_pdf_only_with_link,
        "answer_wholepage_removed": n_wholepage_removed,
        "answer_volume_fallback_removed": n_volume_fallback_removed,
        "answer_text_pollution_removed": n_answer_text_pollution_removed,
        "source": "data/v2full/QBANK_V2.csv (language=='en') + V2_CLASSIFIED.csv; 508 Smashing rows and 78 answer-pseudo rows excluded; 10 glued MCQ split; m08952 + m09361 exact answer blocks / full-tail repair / PDF downgrade",
        "classifier": "classify_v2.py L0 rules + nomic-embed-text cosine top3 / 2025 syllabus",
    }

    payload = {
        "cols": cols,
        "rows": rows,
        "tax": tax,
        "facets": facets,
        "volansMap": {},
        "stats": live_stats(rows, base_stats),
        "strand": [[k, v] for k, v in strand.items() if k],
        "topcodes": [[k, v] for k, v in topcodes.most_common(40)],
        "ocr": [x["filename"] for x in ocr],
        "pipeline": pipeline,
        "meta": meta,
    }

    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    # Keep a literal closing script tag out of the inline JSON while still
    # letting JSON.parse restore the exact characters for the search index.
    raw = (raw.replace("<", B + "u003c").replace(">", B + "u003e")
              .replace("&", B + "u0026")
              .replace(chr(0x2028), B + "u2028")
              .replace(chr(0x2029), B + "u2029"))
    tpl = TPL.read_text(encoding="utf-8")
    assert "__QBANK_DATA__" in tpl, "template placeholder missing"
    OUT.write_text(tpl.replace("__QBANK_DATA__", raw), encoding="utf-8")

    print("rows=%d crop_ok=%d anscrop=%d (exact=%d volume=%d embedded_fill=%d) no_answer_img=%d"
          % (len(rows), n_crop, n_anscrop, n_ans_exact, n_ans_volume,
             n_embedded_filled, len(rows) - n_anscrop))
    print("embedded: excluded=%d (answer_pages=%d frontmatter=%d) pairs=%d officials=%d extra_links=%d"
          % (len(smash_qids), n_embedded_excluded, n_frontmatter_excluded,
             n_embedded_pairs, n_embedded_official, sum(len(r[50]) for r in rows)))
    print("structured answers: exact_block=%d pdf_only=%d pdf_links=%d pdf_only_with_link=%d wholepage_removed=%d volume_removed=%d junk_ans_removed=%d"
          % (n_structured_block, n_structured_pdf_only, n_structured_pdf_link,
             n_structured_pdf_only_with_link, n_wholepage_removed,
             n_volume_fallback_removed, n_answer_text_pollution_removed))
    print("display: mcq_text=%d nonmcq_bitmap=%d" % (n_mcq_text, n_nonmcq_bitmap))
    print("answer_pseudo_clean: excluded=%d glued_split=%d no_answer_img=%d"
          % (n_pseudo_excluded, n_glued_split, len(rows) - n_anscrop))
    print("pdf=%d taxonomy=%d volumes=%d ocr=%d excluded=%d"
          % (n_pdf, len(tax), len(volumes), len(ocr), len(excl)))
    print("out=%s %.2f MB" % (OUT.name, OUT.stat().st_size / 1024 / 1024))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
